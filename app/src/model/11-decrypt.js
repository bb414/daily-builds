// ------------------------------------------------------------------ opening PDFs locked against changes
// Many PDFs open without a password but are "locked": encrypted so that editing or copying is
// refused while reading and printing are allowed. pdf-lib cannot read their pages, so this
// works out the file key (PDF standard security handler: RC4 40 and 128 bit, AES-128 and
// AES-256, revisions 2 to 6), decrypts every string and stream, and hands back plain bytes.
// Only files whose own permissions allow printing are opened.

// ---- MD5 (needed by revisions 2 to 4; browsers' crypto has no MD5)
function md5(bytes) {
  const K = new Int32Array(64); const R = [7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21];
  for (let i = 0; i < 64; i += 1) K[i] = Math.floor(Math.abs(Math.sin(i + 1)) * 4294967296) | 0;
  const n = bytes.length;
  const words = new Int32Array(((n + 8) >>> 6) * 16 + 16);
  for (let i = 0; i < n; i += 1) words[i >> 2] |= bytes[i] << ((i % 4) * 8);
  words[n >> 2] |= 0x80 << ((n % 4) * 8);
  words[words.length - 2] = (n * 8) | 0;
  words[words.length - 1] = Math.floor(n / 536870912) | 0;
  let a0 = 0x67452301; let b0 = 0xefcdab89 | 0; let c0 = 0x98badcfe | 0; let d0 = 0x10325476;
  for (let off = 0; off < words.length; off += 16) {
    let a = a0; let b = b0; let c = c0; let d = d0;
    for (let i = 0; i < 64; i += 1) {
      let f; let g;
      if (i < 16) { f = (b & c) | (~b & d); g = i; } else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) % 16; } else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) % 16; } else { f = c ^ (b | ~d); g = (7 * i) % 16; }
      const s = R[(i >> 4) * 4 + (i % 4)];
      const t = (a + f + K[i] + words[off + g]) | 0;
      a = d; d = c; c = b; b = (b + ((t << s) | (t >>> (32 - s)))) | 0;
    }
    a0 = (a0 + a) | 0; b0 = (b0 + b) | 0; c0 = (c0 + c) | 0; d0 = (d0 + d) | 0;
  }
  const out = new Uint8Array(16);
  [a0, b0, c0, d0].forEach((v, i) => { for (let k = 0; k < 4; k += 1) out[i * 4 + k] = (v >>> (k * 8)) & 0xff; });
  return out;
}

function rc4(key, data) {
  const S = new Uint8Array(256);
  for (let i = 0; i < 256; i += 1) S[i] = i;
  for (let i = 0, j = 0; i < 256; i += 1) { j = (j + S[i] + key[i % key.length]) & 0xff; const t = S[i]; S[i] = S[j]; S[j] = t; }
  const out = new Uint8Array(data.length);
  for (let k = 0, i = 0, j = 0; k < data.length; k += 1) {
    i = (i + 1) & 0xff; j = (j + S[i]) & 0xff;
    const t = S[i]; S[i] = S[j]; S[j] = t;
    out[k] = data[k] ^ S[(S[i] + S[j]) & 0xff];
  }
  return out;
}

// ---- AES (128 and 256 bit keys), written out so no padding rules get in the way
const AES = (() => {
  const sbox = new Uint8Array(256); const inv = new Uint8Array(256);
  let p = 1; let q = 1;
  do {
    p = p ^ ((p << 1) & 0xff) ^ (p & 0x80 ? 0x1b : 0);
    q ^= q << 1; q ^= q << 2; q ^= q << 4; q &= 0xff; if (q & 0x80) q ^= 0x09;
    const x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4));
    sbox[p] = (x ^ 0x63) & 0xff;
  } while (p !== 1);
  sbox[0] = 0x63;
  for (let i = 0; i < 256; i += 1) inv[sbox[i]] = i;
  const xt = (b) => ((b << 1) ^ (b & 0x80 ? 0x1b : 0)) & 0xff;
  const mul = (a, b) => { let r = 0; while (b) { if (b & 1) r ^= a; a = xt(a); b >>= 1; } return r; };
  function expand(key) {
    const nk = key.length / 4; const nr = nk + 6; const w = new Uint8Array(16 * (nr + 1));
    w.set(key);
    let rcon = 1;
    for (let i = nk; i < 4 * (nr + 1); i += 1) {
      let t = w.slice((i - 1) * 4, i * 4);
      if (i % nk === 0) { t = Uint8Array.from([sbox[t[1]] ^ rcon, sbox[t[2]], sbox[t[3]], sbox[t[0]]]); rcon = xt(rcon); }
      else if (nk > 6 && i % nk === 4) t = t.map((v) => sbox[v]);
      for (let k = 0; k < 4; k += 1) w[i * 4 + k] = w[(i - nk) * 4 + k] ^ t[k];
    }
    return { w, nr };
  }
  function encryptBlock(ks, b) {
    const s = b.slice(); const { w, nr } = ks;
    for (let i = 0; i < 16; i += 1) s[i] ^= w[i];
    for (let r = 1; r <= nr; r += 1) {
      for (let i = 0; i < 16; i += 1) s[i] = sbox[s[i]];
      const t = s.slice();
      for (let c = 0; c < 4; c += 1) for (let rr = 0; rr < 4; rr += 1) s[c * 4 + rr] = t[((c + rr) % 4) * 4 + rr];
      if (r !== nr) {
        for (let c = 0; c < 4; c += 1) {
          const a0 = s[c * 4]; const a1 = s[c * 4 + 1]; const a2 = s[c * 4 + 2]; const a3 = s[c * 4 + 3];
          s[c * 4] = xt(a0) ^ xt(a1) ^ a1 ^ a2 ^ a3; s[c * 4 + 1] = a0 ^ xt(a1) ^ xt(a2) ^ a2 ^ a3;
          s[c * 4 + 2] = a0 ^ a1 ^ xt(a2) ^ xt(a3) ^ a3; s[c * 4 + 3] = xt(a0) ^ a0 ^ a1 ^ a2 ^ xt(a3);
        }
      }
      for (let i = 0; i < 16; i += 1) s[i] ^= w[r * 16 + i];
    }
    return s;
  }
  function decryptBlock(ks, b) {
    const s = b.slice(); const { w, nr } = ks;
    for (let i = 0; i < 16; i += 1) s[i] ^= w[nr * 16 + i];
    for (let r = nr - 1; r >= 0; r -= 1) {
      const t = s.slice();
      for (let c = 0; c < 4; c += 1) for (let rr = 0; rr < 4; rr += 1) s[((c + rr) % 4) * 4 + rr] = t[c * 4 + rr];
      for (let i = 0; i < 16; i += 1) s[i] = inv[s[i]];
      for (let i = 0; i < 16; i += 1) s[i] ^= w[r * 16 + i];
      if (r !== 0) {
        for (let c = 0; c < 4; c += 1) {
          const a0 = s[c * 4]; const a1 = s[c * 4 + 1]; const a2 = s[c * 4 + 2]; const a3 = s[c * 4 + 3];
          s[c * 4] = mul(a0, 14) ^ mul(a1, 11) ^ mul(a2, 13) ^ mul(a3, 9); s[c * 4 + 1] = mul(a0, 9) ^ mul(a1, 14) ^ mul(a2, 11) ^ mul(a3, 13);
          s[c * 4 + 2] = mul(a0, 13) ^ mul(a1, 9) ^ mul(a2, 14) ^ mul(a3, 11); s[c * 4 + 3] = mul(a0, 11) ^ mul(a1, 13) ^ mul(a2, 9) ^ mul(a3, 14);
        }
      }
    }
    return s;
  }
  // CBC with an explicit IV; strip PKCS#7 padding when asked and when it is valid
  function cbcDecrypt(key, iv, data, unpad) {
    const ks = expand(key); const out = new Uint8Array(data.length - (data.length % 16));
    let prev = iv;
    for (let o = 0; o + 16 <= data.length; o += 16) {
      const block = data.subarray(o, o + 16);
      const plain = decryptBlock(ks, block);
      for (let i = 0; i < 16; i += 1) out[o + i] = plain[i] ^ prev[i];
      prev = block;
    }
    if (unpad && out.length) { const k = out[out.length - 1]; if (k >= 1 && k <= 16) return out.subarray(0, out.length - k); }
    return out;
  }
  function cbcEncrypt(key, iv, data) {
    const ks = expand(key); const out = new Uint8Array(data.length);
    let prev = iv;
    for (let o = 0; o < data.length; o += 16) {
      const block = new Uint8Array(16);
      for (let i = 0; i < 16; i += 1) block[i] = data[o + i] ^ prev[i];
      prev = encryptBlock(ks, block);
      out.set(prev, o);
    }
    return out;
  }
  return { cbcDecrypt, cbcEncrypt, encryptBlock: (key, b) => encryptBlock(expand(key), b) };
})();

const PAD = Uint8Array.from([0x28, 0xbf, 0x4e, 0x5e, 0x4e, 0x75, 0x8a, 0x41, 0x64, 0x00, 0x4e, 0x56, 0xff, 0xfa, 0x01, 0x08,
  0x2e, 0x2e, 0x00, 0xb6, 0xd0, 0x68, 0x3e, 0x80, 0x2f, 0x0c, 0xa9, 0xfe, 0x64, 0x53, 0x69, 0x7a]);
function cat() { let n = 0; for (const a of arguments) n += a.length; const o = new Uint8Array(n); let k = 0; for (const a of arguments) { o.set(a, k); k += a.length; } return o; }
function same(a, b, n) { for (let i = 0; i < n; i += 1) if (a[i] !== b[i]) return false; return true; }
function padPassword(pw) { const b = new Uint8Array(32); const s = latin1Bytes(pw).subarray(0, 32); b.set(s); b.set(PAD.subarray(0, 32 - s.length), s.length); return b; }
function latin1Bytes(s) { const o = new Uint8Array(s.length); for (let i = 0; i < s.length; i += 1) o[i] = s.charCodeAt(i) & 0xff; return o; }
function utf8Bytes(s) { return new TextEncoder().encode(s).subarray(0, 127); }
async function sha(bits, data) {
  if (typeof crypto === 'undefined' || !crypto.subtle) throw new Error('unsupported');
  return new Uint8Array(await crypto.subtle.digest('SHA-' + bits, data));
}
// revision 6's hash (ISO 32000-2, algorithm 2.B); revision 5 is a single SHA-256
async function hash6(pw, salt, udata, rev) {
  let K = await sha(256, cat(pw, salt, udata));
  if (rev < 6) return K;
  for (let i = 0; ; i += 1) {
    const unit = cat(pw, K, udata);
    const K1 = new Uint8Array(unit.length * 64);
    for (let r = 0; r < 64; r += 1) K1.set(unit, r * unit.length);
    const E = AES.cbcEncrypt(K.subarray(0, 16), K.subarray(16, 32), K1);
    let sum = 0;
    for (let k = 0; k < 16; k += 1) sum += E[k];
    K = await sha([256, 384, 512][sum % 3], E);
    if (i >= 63 && E[E.length - 1] <= i - 31) break;
  }
  return K.subarray(0, 32);
}

// Work out the key from the /Encrypt dictionary (as plain values) and the first file ID.
async function fileKey(enc, id0, password) {
  const R = enc.R; const V = enc.V;
  const O = enc.O; const U = enc.U;
  if (R >= 5) {
    for (const owner of [false, true]) {
      const pw = utf8Bytes(password || '');
      const udata = owner ? U.subarray(0, 48) : new Uint8Array(0);
      const src = owner ? O : U;
      const check = await hash6(pw, src.subarray(32, 40), udata, R);
      if (!same(check, src, 32)) continue;
      const k = await hash6(pw, src.subarray(40, 48), udata, R);
      return { key: AES.cbcDecrypt(k, new Uint8Array(16), owner ? enc.OE : enc.UE, false), owner };
    }
    return null;
  }
  const n = R === 2 ? 5 : Math.max(5, Math.min(16, (enc.Length || 40) / 8));
  const P = Uint8Array.from([enc.P & 0xff, (enc.P >>> 8) & 0xff, (enc.P >>> 16) & 0xff, (enc.P >>> 24) & 0xff]);
  const keyFrom = (padded) => {
    let h = md5(cat(padded, O.subarray(0, 32), P, id0, R >= 4 && enc.EncryptMetadata === false ? Uint8Array.from([255, 255, 255, 255]) : new Uint8Array(0)));
    if (R >= 3) for (let i = 0; i < 50; i += 1) h = md5(h.subarray(0, n));
    return h.subarray(0, n);
  };
  const userOk = (key) => {
    if (R === 2) return same(rc4(key, PAD), U, 32);
    let x = rc4(key, md5(cat(PAD, id0)));
    for (let i = 1; i <= 19; i += 1) x = rc4(key.map((b) => b ^ i), x);
    return same(x, U, 16);
  };
  let key = keyFrom(padPassword(password || ''));
  if (userOk(key)) return { key, owner: false };
  // the password may be the owner's: it unlocks the user password inside /O
  let h = md5(padPassword(password || ''));
  if (R >= 3) for (let i = 0; i < 50; i += 1) h = md5(h);
  const ok = h.subarray(0, n);
  let up = O.subarray(0, 32);
  if (R === 2) up = rc4(ok, up);
  else for (let i = 19; i >= 0; i -= 1) up = rc4(ok.map((b) => b ^ i), up);
  key = keyFrom(up);
  if (userOk(key)) return { key, owner: true };
  void V;
  return null;
}

// ---- reading the few values needed from the raw file
function readEncryptInfo(b) {
  const s = latin1(b, 0, b.length);
  const trailerRef = /\/Encrypt\s+(\d+)\s+(\d+)\s+R/g;
  let m; let last = null;
  while ((m = trailerRef.exec(s))) last = m;
  if (!last) return null;
  const num = Number(last[1]); const gen = Number(last[2]);
  const objRe = new RegExp('(?:^|[^0-9])' + num + '\\s+' + gen + '\\s+obj\\b', 'g');
  let om; let at = -1;
  while ((om = objRe.exec(s))) at = om.index;
  if (at < 0) return null;
  const body = s.slice(at, s.indexOf('endobj', at));
  const num_ = (k) => { const r = new RegExp('/' + k + '\\s+(-?\\d+)').exec(body); return r ? Number(r[1]) : null; };
  const str = (k) => {
    const r = new RegExp('/' + k + '\\s*(<[0-9A-Fa-f\\s]*>|\\()').exec(body);
    if (!r) return null;
    return r[1][0] === '<' ? hexBytes(r[1]) : literalBytes(body, r.index + r[0].length - 1).bytes;
  };
  const cfm = /\/CFM\s*\/(\w+)/.exec(body);
  const stmf = /\/StmF\s*\/(\w+)/.exec(body); const strf = /\/StrF\s*\/(\w+)/.exec(body);
  const filter = /\/Filter\s*\/(\w+)/.exec(body);
  const idm = /\/ID\s*\[\s*(<[0-9A-Fa-f\s]*>|\()/.exec(s.slice(s.lastIndexOf('/ID')));
  let id0 = new Uint8Array(0);
  if (idm) {
    const idText = s.slice(s.lastIndexOf('/ID'));
    id0 = idm[1][0] === '<' ? hexBytes(idm[1]) : literalBytes(idText, idm.index + idm[0].length - 1).bytes;
  }
  const P = num_('P');
  // the key length in bits; a crypt filter may also state one, sometimes in bytes (16 for AES-128)
  const lengths = []; const lr = /\/Length\s+(\d+)/g; let lm;
  while ((lm = lr.exec(body))) lengths.push(Number(lm[1]));
  const bits = lengths.find((v) => v >= 40 && v % 8 === 0) || ((num_('V') || 0) >= 4 ? 128 : 40);
  return {
    ref: [num, gen], filter: filter ? filter[1] : null, V: num_('V') || 0, R: num_('R') || 2, Length: bits, P: P === null ? -1 : P,
    O: str('O'), U: str('U'), OE: str('OE'), UE: str('UE'), id0,
    EncryptMetadata: !/\/EncryptMetadata\s+false/.test(body),
    method: cfm ? cfm[1] : null, stmf: stmf ? stmf[1] : null, strf: strf ? strf[1] : null,
  };
}
function hexBytes(t) {
  const h = t.replace(/[<>\s]/g, '');
  const o = new Uint8Array(Math.ceil(h.length / 2));
  for (let i = 0; i < o.length; i += 1) o[i] = parseInt((h.substr(i * 2, 2) + '0').slice(0, 2), 16);
  return o;
}
// A literal string starting at s[i] === '(': its bytes and where it ends.
function literalBytes(s, i) {
  const out = []; let depth = 0; let k = i;
  for (; k < s.length; k += 1) {
    const c = s[k];
    if (c === '\\') {
      const n = s[k + 1];
      const map = { n: 10, r: 13, t: 9, b: 8, f: 12, '(': 40, ')': 41, '\\': 92 };
      if (n in map) { out.push(map[n]); k += 1; } else if (/[0-7]/.test(n)) {
        let oct = ''; while (oct.length < 3 && /[0-7]/.test(s[k + 1])) { oct += s[k + 1]; k += 1; }
        out.push(parseInt(oct, 8) & 0xff);
      } else if (n === '\r') { k += s[k + 2] === '\n' ? 2 : 1; } else if (n === '\n') { k += 1; } else { out.push(n.charCodeAt(0)); k += 1; }
      continue;
    }
    if (c === '(') { depth += 1; if (depth === 1) continue; }
    if (c === ')') { depth -= 1; if (depth === 0) break; }
    out.push(c.charCodeAt(0) & 0xff);
  }
  return { bytes: Uint8Array.from(out), end: k + 1 };
}

// Decrypt a PDF and return plain bytes, or { error } in plain words.
async function decryptPdf(bytes, password) {
  const info = readEncryptInfo(bytes);
  if (!info) return { error: 'The file says it is locked, but its lock could not be read.' };
  if (info.filter && info.filter !== 'Standard') return { error: 'This PDF is locked with a certificate or a company rights system, not a password, so only the program it was made for can open it.' };
  if (!info.O || !info.U || (info.R >= 5 && (!info.OE || !info.UE))) return { error: 'The lock on this PDF is damaged.' };
  let found;
  try { found = await fileKey(info, info.id0, password || ''); } catch (e) { return { error: 'This browser cannot open this kind of lock (AES-256). Try a current Chrome, Edge, Firefox or Safari.' }; }
  if (!found) return { needsPassword: true, error: password ? 'That password did not open it.' : 'This PDF needs a password to open.' };
  // bit 3 of /P: printing allowed (the owner's password overrides it)
  if (!found.owner && !(info.P & 4)) return { error: 'Whoever made this PDF turned printing off, so Fold here will not lay it out for printing. Ask them for a copy that can be printed.' };
  const aes = info.R >= 5 ? 'AESV3' : (info.V >= 4 ? (info.method === 'AESV2' ? 'AESV2' : (info.method === 'AESV3' ? 'AESV3' : 'V2')) : 'V2');
  const keyFor = (num, gen) => {
    if (aes === 'AESV3') return found.key;
    const salt = aes === 'AESV2' ? Uint8Array.from([0x73, 0x41, 0x6c, 0x54]) : new Uint8Array(0);
    const k = md5(cat(found.key, Uint8Array.from([num & 0xff, (num >> 8) & 0xff, (num >> 16) & 0xff, gen & 0xff, (gen >> 8) & 0xff]), salt));
    return k.subarray(0, Math.min(16, found.key.length + 5));
  };
  const dec = (data, key) => {
    if (aes === 'V2') return rc4(key, data);
    if (data.length < 32 || data.length % 16 !== 0) return data.length < 16 ? new Uint8Array(0) : AES.cbcDecrypt(key, data.subarray(0, 16), data.subarray(16, 16 + Math.floor((data.length - 16) / 16) * 16), true);
    return AES.cbcDecrypt(key, data.subarray(0, 16), data.subarray(16), true);
  };
  const strIdentity = info.V >= 4 && info.strf === 'Identity';
  const stmIdentity = info.V >= 4 && info.stmf === 'Identity';
  const out = rewriteObjects(bytes, info, (num, gen, kind, data, dictText) => {
    if (num === info.ref[0] && gen === info.ref[1]) return data;
    if (kind === 'string') return strIdentity ? data : dec(data, keyFor(num, gen));
    if (/\/Type\s*\/XRef/.test(dictText) || stmIdentity) return data;
    if (!info.EncryptMetadata && /\/Type\s*\/Metadata/.test(dictText)) return data;
    return dec(data, keyFor(num, gen));
  });
  return { bytes: out, owner: found.owner, method: aes === 'V2' ? 'RC4' : (aes === 'AESV2' ? 'AES-128' : 'AES-256'), revision: info.R };
}

// Copy a PDF object by object, passing every string and stream through fn, and take the
// /Encrypt entry out of the trailer. Offsets change; pdf-lib reads objects in order, so that is fine.
function rewriteObjects(b, info, fn) {
  const s = latin1(b, 0, b.length);
  const parts = [];
  const head = /(\d+)\s+(\d+)\s+obj\b/g;
  let pos = 0;
  const blankEncrypt = (t) => t.replace(/\/Encrypt\s+\d+\s+\d+\s+R/g, (m) => ' '.repeat(m.length));
  let m;
  while ((m = head.exec(s))) {
    if (m.index < pos) continue;
    if (m.index > 0 && /[0-9]/.test(s[m.index - 1])) continue;
    parts.push(blankEncrypt(s.slice(pos, m.index)));
    const num = Number(m[1]); const gen = Number(m[2]);
    let i = m.index + m[0].length;
    const body = [];
    let depth = 0; let dictStart = i;
    let ended = false;
    while (i < s.length) {
      const c = s[i];
      if (c === '%') { const e = s.indexOf('\n', i); const stop = e < 0 ? s.length : e + 1; body.push(s.slice(i, stop)); i = stop; continue; }
      if (c === '(') {
        const lit = literalBytes(s, i);
        body.push('<' + toHex(fn(num, gen, 'string', lit.bytes, '')) + '>');
        i = lit.end; continue;
      }
      if (c === '<' && s[i + 1] === '<') { depth += 1; body.push('<<'); i += 2; continue; }
      if (c === '>' && s[i + 1] === '>') { depth -= 1; body.push('>>'); i += 2; continue; }
      if (c === '<') {
        const e = s.indexOf('>', i);
        body.push('<' + toHex(fn(num, gen, 'string', hexBytes(s.slice(i, e + 1)), '')) + '>');
        i = e + 1; continue;
      }
      if (depth === 0 && s.startsWith('stream', i) && !/[A-Za-z]/.test(s[i + 6] || '')) {
        const dictText = body.join('').slice(Math.max(0, 0));
        let start = i + 6;
        if (s[start] === '\r') start += 1;
        if (s[start] === '\n') start += 1;
        const lenM = /\/Length\s+(\d+)(\s+\d+\s+R)?/.exec(dictText);
        let end = -1;
        if (lenM && !lenM[2]) {
          const L = Number(lenM[1]);
          if (/^\s*endstream/.test(s.slice(start + L, start + L + 20))) end = start + L;
        }
        if (end < 0) {
          end = s.indexOf('endstream', start);
          if (end < 0) end = s.length;
          let k = end;
          if (s[k - 1] === '\n') k -= 1;
          if (s[k - 1] === '\r') k -= 1;
          end = k;
        }
        const data = b.subarray(start, end);
        const plain = fn(num, gen, 'stream', data, dictText);
        let newDict = dictText;
        if (lenM && !lenM[2]) newDict = dictText.replace(/\/Length\s+\d+/, '/Length ' + plain.length);
        else if (lenM) newDict = dictText.replace(/\/Length\s+\d+\s+\d+\s+R/, '/Length ' + plain.length);
        if (/\/Type\s*\/XRef/.test(newDict)) newDict = blankEncrypt(newDict);
        body.length = 0;
        body.push(newDict, 'stream\n', latin1FromBytes(plain), '\nendstream');
        const after = s.indexOf('endstream', end);
        i = after < 0 ? s.length : after + 9;
        continue;
      }
      if (depth === 0 && s.startsWith('endobj', i)) { body.push('endobj'); i += 6; ended = true; break; }
      body.push(c); i += 1;
      void dictStart;
    }
    parts.push(m[0] + body.join(''));
    pos = i;
    head.lastIndex = i;
    if (!ended) break;
  }
  parts.push(blankEncrypt(s.slice(pos)));
  const text = parts.join('');
  const out = new Uint8Array(text.length);
  for (let k = 0; k < text.length; k += 1) out[k] = text.charCodeAt(k) & 0xff;
  return out;
}
function toHex(bytes) { let h = ''; for (let i = 0; i < bytes.length; i += 1) h += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16); return h; }
function latin1FromBytes(bytes) { let s = ''; const step = 8192; for (let i = 0; i < bytes.length; i += step) s += String.fromCharCode.apply(null, bytes.subarray(i, i + step)); return s; }
