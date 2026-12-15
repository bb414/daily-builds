// Pictures: reading what is inside a PDF, shrinking it, and writing JPEG and fax-style (G4) data.
// The JPEG writer is our own so that a black and white scan is stored as true greyscale, and so
// the same file gives the same result in every browser.

const Pictures = (() => {
  // ---- JPEG headers --------------------------------------------------------------------------
  function jpegInfo(b) {
    if (b[0] !== 0xff || b[1] !== 0xd8) return null;
    const out = { w: 0, h: 0, n: 0, orientation: 1, dpi: 0, adobe: -1, sound: false };
    for (let p = 2; p + 4 < b.length;) {
      if (b[p] !== 0xff) { p++; continue; }
      const m = b[p + 1];
      if (m === 0xff) { p++; continue; }
      if (m === 0xd9 || m === 0xda) break;
      if (m === 0x01 || (m >= 0xd0 && m <= 0xd8)) { p += 2; continue; }
      const len = (b[p + 2] << 8) | b[p + 3], s = p + 4;
      if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) { out.h = (b[s + 1] << 8) | b[s + 2]; out.w = (b[s + 3] << 8) | b[s + 4]; out.n = b[s + 5]; out.bits = b[s]; }
      else if (m === 0xe0 && Core.str(b, s, s + 4) === 'JFIF' && b[s + 7] === 1) out.dpi = (b[s + 8] << 8) | b[s + 9];
      else if (m === 0xe1 && Core.str(b, s, s + 4) === 'Exif') out.orientation = exifOrientation(b.subarray(s + 6, p + 2 + len));
      else if (m === 0xee && Core.str(b, s, s + 5) === 'Adobe') out.adobe = b[s + 11];
      p += 2 + len;
    }
    out.sound = Core.lastIndexOf(b, '\xff\xd9') > 0;
    return out.w && out.h ? out : null;
  }

  function exifOrientation(t) {
    if (t.length < 14) return 1;
    const le = t[0] === 0x49, u16 = (p) => (le ? t[p] | (t[p + 1] << 8) : (t[p] << 8) | t[p + 1]);
    const u32 = (p) => (le ? u16(p) + u16(p + 2) * 65536 : u16(p) * 65536 + u16(p + 2));
    const ifd = u32(4), n = u16(ifd);
    for (let i = 0; i < n && ifd + 2 + i * 12 + 12 <= t.length; i++) {
      const e = ifd + 2 + i * 12;
      if (u16(e) === 0x0112) { const v = u16(e + 8); return v >= 1 && v <= 8 ? v : 1; }
    }
    return 1;
  }

  // ---- JPEG writer (baseline, with Huffman tables fitted to the picture) ----------------------
  const ZIG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63];
  const LUMA = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99];
  const CHROMA = [17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99, 24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99, 99, 99, 99, 99];
  while (CHROMA.length < 64) CHROMA.push(99);
  const AAN = [1, 1.387039845, 1.306562965, 1.175875602, 1, 0.785694958, 0.5411961, 0.275899379];

  function tableFor(base, quality) {
    const s = quality < 50 ? 5000 / quality : 200 - quality * 2;
    return base.map((v) => Math.max(1, Math.min(255, Math.floor((v * s + 50) / 100))));
  }

  function fdct(d) {                                      // Arai, Agui and Nakajima, 8 x 8, in place
    for (let pass = 0; pass < 2; pass++) {
      const a = pass ? 8 : 1, step = pass ? 1 : 8;
      for (let i = 0; i < 8; i++) {
        const o = i * step;
        const t0 = d[o] + d[o + 7 * a], t7 = d[o] - d[o + 7 * a], t1 = d[o + a] + d[o + 6 * a], t6 = d[o + a] - d[o + 6 * a];
        const t2 = d[o + 2 * a] + d[o + 5 * a], t5 = d[o + 2 * a] - d[o + 5 * a], t3 = d[o + 3 * a] + d[o + 4 * a], t4 = d[o + 3 * a] - d[o + 4 * a];
        const e0 = t0 + t3, e3 = t0 - t3, e1 = t1 + t2, e2 = t1 - t2;
        d[o] = e0 + e1; d[o + 4 * a] = e0 - e1;
        const z1 = (e2 + e3) * 0.707106781;
        d[o + 2 * a] = e3 + z1; d[o + 6 * a] = e3 - z1;
        const f0 = t4 + t5, f1 = t5 + t6, f2 = t6 + t7, z5 = (f0 - f2) * 0.382683433;
        const z2 = 0.5411961 * f0 + z5, z4 = 1.306562965 * f2 + z5, z3 = f1 * 0.707106781, z11 = t7 + z3, z13 = t7 - z3;
        d[o + 5 * a] = z13 + z2; d[o + 3 * a] = z13 - z2; d[o + a] = z11 + z4; d[o + 7 * a] = z11 - z4;
      }
    }
  }

  // Work out code lengths (at most 16 bits) for the symbols that really occur: JPEG Annex K.2.
  function huffman(freq) {
    const f = Float64Array.from(freq), size = new Uint8Array(257), other = new Int16Array(257).fill(-1);
    f[256] = 1;
    for (;;) {
      let a = -1, b = -1;
      for (let i = 0; i <= 256; i++) if (f[i] && (a < 0 || f[i] <= f[a])) a = i;
      for (let i = 0; i <= 256; i++) if (f[i] && i !== a && (b < 0 || f[i] <= f[b])) b = i;
      if (b < 0) break;
      f[a] += f[b]; f[b] = 0;
      for (size[a]++; other[a] >= 0;) { a = other[a]; size[a]++; }
      other[a] = b;
      for (size[b]++; other[b] >= 0;) { b = other[b]; size[b]++; }
    }
    const bits = new Uint8Array(64);
    for (let i = 0; i <= 256; i++) if (size[i]) bits[size[i]]++;
    for (let i = 63; i > 16; i--) while (bits[i] > 0) {
      let j = i - 2;
      while (!bits[j]) j--;
      bits[i] -= 2; bits[i - 1]++; bits[j + 1] += 2; bits[j]--;
    }
    let last = 16;
    while (!bits[last]) last--;
    bits[last]--;
    const vals = [];
    for (let s = 1; s <= 63; s++) for (let i = 0; i < 256; i++) if (size[i] === s) vals.push(i);
    const code = new Uint32Array(256), len = new Uint8Array(256);
    for (let l = 1, c = 0, k = 0; l <= 16; l++, c <<= 1) for (let i = 0; i < bits[l]; i++) { code[vals[k]] = c++; len[vals[k++]] = l; }
    return { bits: bits.subarray(1, 17), vals, code, len };
  }

  const magnitude = (v) => 32 - Math.clz32(v < 0 ? -v : v);

  // img.n is 1 (grey) or 3 (RGB). Colour is stored at half resolution, as phones and scanners do.
  function encodeJpeg(img, quality, dpi = 0) {
    const { w, h, data, n } = img, colour = n === 3, unit = colour ? 16 : 8;
    const mw = Math.ceil(w / unit), mh = Math.ceil(h / unit), per = colour ? 6 : 1;
    const q = [tableFor(LUMA, quality), tableFor(CHROMA, quality)];
    const div = q.map((t) => Float32Array.from(t, (v, i) => 1 / (v * AAN[i >> 3] * AAN[i & 7] * 8)));
    const coef = new Int16Array(mw * mh * per * 64), block = new Float32Array(64);
    let at = 0;
    const store = (t) => {
      fdct(block);
      const dv = div[t];
      for (let i = 0; i < 64; i++) { const z = ZIG[i], v = block[z] * dv[z]; coef[at + i] = v < 0 ? -((0.5 - v) | 0) : (v + 0.5) | 0; }
      at += 64;
    };
    if (!colour) {
      for (let my = 0; my < mh; my++) for (let mx = 0; mx < mw; mx++) {
        for (let y = 0; y < 8; y++) { const r = Math.min(h - 1, my * 8 + y) * w; for (let x = 0; x < 8; x++) block[y * 8 + x] = data[r + Math.min(w - 1, mx * 8 + x)] - 128; }
        store(0);
      }
    } else {
      const Y = new Float32Array(256), U = new Float32Array(64), V = new Float32Array(64);
      for (let my = 0; my < mh; my++) for (let mx = 0; mx < mw; mx++) {
        U.fill(0); V.fill(0);
        for (let y = 0; y < 16; y++) {
          const r = Math.min(h - 1, my * 16 + y) * w;
          for (let x = 0; x < 16; x++) {
            const p = (r + Math.min(w - 1, mx * 16 + x)) * 3, R = data[p], G = data[p + 1], B = data[p + 2], c = (y >> 1) * 8 + (x >> 1);
            Y[y * 16 + x] = 0.299 * R + 0.587 * G + 0.114 * B - 128;
            U[c] += -0.168736 * R - 0.331264 * G + 0.5 * B; V[c] += 0.5 * R - 0.418688 * G - 0.081312 * B;
          }
        }
        for (let b = 0; b < 4; b++) { const oy = (b >> 1) * 8, ox = (b & 1) * 8; for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) block[y * 8 + x] = Y[(oy + y) * 16 + ox + x]; store(0); }
        for (let i = 0; i < 64; i++) block[i] = U[i] / 4; store(1);
        for (let i = 0; i < 64; i++) block[i] = V[i] / 4; store(1);
      }
    }
    // Two passes: count the symbols, then write them.
    const comp = colour ? [0, 0, 0, 0, 1, 2] : [0], freq = [new Float64Array(257), new Float64Array(257), new Float64Array(257), new Float64Array(257)];
    const run = (emitDC, emitAC) => {
      const prev = [0, 0, 0];
      for (let b = 0, o = 0; o < coef.length; b++, o += 64) {
        const c = comp[b % per], t = c ? 1 : 0, d = coef[o] - prev[c];
        prev[c] = coef[o];
        emitDC(t, magnitude(d), d);
        let end = 63;
        while (end > 0 && coef[o + end] === 0) end--;
        for (let k = 1, zeros = 0; k <= end; k++) {
          const v = coef[o + k];
          if (v === 0) { zeros++; continue; }
          while (zeros > 15) { emitAC(t, 0xf0, 0, 0); zeros -= 16; }
          const m = magnitude(v);
          emitAC(t, (zeros << 4) | m, m, v); zeros = 0;
        }
        if (end < 63) emitAC(t, 0, 0, 0);
      }
    };
    run((t, m) => { freq[t][m]++; }, (t, s) => { freq[2 + t][s]++; });
    const huff = freq.map((f, i) => (i % 2 && !colour ? null : huffman(f)));
    let buf = new Uint8Array(Math.max(4096, (w * h * n) >> 2)), len = 0, acc = 0, have = 0;
    const byte = (v) => { if (len === buf.length) { const b = new Uint8Array(buf.length * 2); b.set(buf); buf = b; } buf[len++] = v; };
    const bits = (v, count) => {
      acc = (acc << count) | v; have += count;
      while (have >= 8) { const o = (acc >>> (have - 8)) & 255; byte(o); if (o === 255) byte(0); have -= 8; }
      acc &= (1 << have) - 1;
    };
    const word = (v) => { byte(v >> 8); byte(v & 255); };
    const d = Math.round(dpi) || 72;
    for (const v of [0xff, 0xd8, 0xff, 0xe0, 0, 16, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 1, d >> 8, d & 255, d >> 8, d & 255, 0, 0]) byte(v);
    for (let t = 0; t < (colour ? 2 : 1); t++) { word(0xffdb); word(67); byte(t); for (let i = 0; i < 64; i++) byte(q[t][ZIG[i]]); }
    word(0xffc0); word(8 + 3 * n); byte(8); word(h); word(w); byte(n);
    for (let c = 0; c < n; c++) { byte(c + 1); byte(c === 0 && colour ? 0x22 : 0x11); byte(c ? 1 : 0); }
    huff.forEach((t, i) => { if (!t) return; word(0xffc4); word(19 + t.vals.length); byte(((i >> 1) << 4) | (i & 1)); t.bits.forEach(byte); t.vals.forEach(byte); });
    word(0xffda); word(6 + 2 * n); byte(n);
    for (let c = 0; c < n; c++) { byte(c + 1); byte(c ? 0x11 : 0); }
    byte(0); byte(63); byte(0);
    const value = (m, v) => { if (m) bits(v < 0 ? v + (1 << m) - 1 : v, m); };
    run((t, m, v) => { bits(huff[t].code[m], huff[t].len[m]); value(m, v); }, (t, s, m, v) => { const k = huff[2 + t]; bits(k.code[s], k.len[s]); value(m, v); });
    if (have) bits((1 << (8 - have)) - 1, 8 - have);
    word(0xffd9);
    return buf.slice(0, len);
  }

  // ---- resizing and looking ------------------------------------------------------------------
  // Each new pixel is the average of the old ones under it, part pixels counted in proportion, so
  // small print stays even. RGBA or RGB goes in; RGB or grey comes out.
  function resize(img, w, h, grey) {
    const { data, n } = img, c = grey || n === 1 ? 1 : 3, W = img.w, H = img.h;
    const plan = (from, to) => {
      const k = from / to, first = new Int32Array(to), count = new Int32Array(to), weight = [];
      for (let i = 0; i < to; i++) {
        const a = i * k, b = Math.min(from, (i + 1) * k), i0 = Math.floor(a), i1 = Math.max(i0 + 1, Math.min(from, Math.ceil(b - 1e-9)));
        first[i] = i0; count[i] = i1 - i0;
        for (let j = i0; j < i1; j++) weight.push((Math.min(b, j + 1) - Math.max(a, j)) / (b - a));
      }
      return { first, count, weight: Float32Array.from(weight) };
    };
    const px = plan(W, w), py = plan(H, h), out = new Uint8Array(w * h * (grey ? 1 : 3));
    const line = new Float32Array(W * c), row = new Float32Array(w * c), sum = new Float32Array(w * c);
    let at = -1, wy = 0;
    const load = (y) => {                                 // read one old row and squeeze it sideways
      if (at === y) return;
      at = y;
      let p = y * W * n;
      if (c === 1) { for (let x = 0; x < W; x++, p += n) line[x] = n === 1 ? data[p] : data[p] * 0.299 + data[p + 1] * 0.587 + data[p + 2] * 0.114; }
      else for (let x = 0, o = 0; x < W; x++, p += n) { line[o++] = data[p]; line[o++] = data[p + 1]; line[o++] = data[p + 2]; }
      for (let x = 0, k = 0; x < w; x++) {
        let r = 0, g = 0, b = 0;
        for (let j = 0, q = px.first[x] * c; j < px.count[x]; j++, q += c, k++) { const f = px.weight[k]; r += line[q] * f; if (c === 3) { g += line[q + 1] * f; b += line[q + 2] * f; } }
        row[x * c] = r; if (c === 3) { row[x * c + 1] = g; row[x * c + 2] = b; }
      }
    };
    for (let y = 0, o = 0; y < h; y++) {
      sum.fill(0);
      for (let j = 0; j < py.count[y]; j++) { load(py.first[y] + j); const f = py.weight[wy++]; for (let i = 0; i < sum.length; i++) sum[i] += row[i] * f; }
      if (c === 1 && !grey) for (let i = 0; i < w; i++) { const v = sum[i] + 0.5; out[o++] = v; out[o++] = v; out[o++] = v; }
      else for (let i = 0; i < sum.length; i++) out[o++] = sum[i] + 0.5;
    }
    return { w, h, n: grey ? 1 : 3, data: out };
  }

  // Is this really a colour picture, or a black and white page the scanner saved in colour?
  function hasColour(img) {
    if (img.n === 1) return false;
    const { data, n } = img, step = Math.max(1, Math.floor(img.w * img.h / 60000)) * n;
    let strong = 0, seen = 0;
    for (let p = 0; p < data.length; p += step, seen++) {
      const a = data[p], b = data[p + 1], c = data[p + 2];
      if (Math.max(a, b, c) - Math.min(a, b, c) > 34) strong++;
    }
    return strong / seen > 0.0015;
  }

  // Plain text on paper has few in-between greys; photographs are full of them.
  function looksLikeText(img) {
    const g = Look.shrinkGrey(img, 700), hist = new Uint32Array(16);
    for (const v of g.data) hist[Math.min(15, v >> 4)]++;
    let peak = 0;
    for (let i = 1; i < 16; i++) if (hist[i] > hist[peak]) peak = i;
    const n = g.data.length, paper = (hist[peak] + (hist[peak - 1] || 0) + (hist[peak + 1] || 0)) / n;
    return peak >= 9 && paper > 0.72;
  }

  // Black or white by comparing each pixel with the average of its neighbourhood.
  function threshold(grey) {
    const { w, h, data } = grey, sum = new Float64Array((w + 1) * (h + 1));
    for (let y = 0; y < h; y++) for (let x = 0, r = 0; x < w; x++) { r += data[y * w + x]; sum[(y + 1) * (w + 1) + x + 1] = sum[y * (w + 1) + x + 1] + r; }
    const R = Math.max(8, Math.round(w / 60)), row = (w + 7) >> 3, out = new Uint8Array(row * h);
    for (let y = 0; y < h; y++) {
      const y0 = Math.max(0, y - R), y1 = Math.min(h, y + R + 1);
      for (let x = 0; x < w; x++) {
        const x0 = Math.max(0, x - R), x1 = Math.min(w, x + R + 1);
        const mean = (sum[y1 * (w + 1) + x1] - sum[y0 * (w + 1) + x1] - sum[y1 * (w + 1) + x0] + sum[y0 * (w + 1) + x0]) / ((y1 - y0) * (x1 - x0));
        if (data[y * w + x] < mean * 0.82 - 2) out[y * row + (x >> 3)] |= 128 >> (x & 7);   // 1 = black
      }
    }
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {       // drop lone specks
      const p = y * row + (x >> 3), b = 128 >> (x & 7);
      if (!(out[p] & b)) continue;
      let near = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) if ((dx || dy) && out[(y + dy) * row + ((x + dx) >> 3)] & (128 >> ((x + dx) & 7))) near++;
      if (!near) out[p] &= ~b;
    }
    return { w, h, row, bits: out };
  }

  // ---- fax group 4 writer (ITU-T T.6): tiny files for black and white pages --------------------
  const WHITE = '00110101 000111 0111 1000 1011 1100 1110 1111 10011 10100 00111 01000 001000 000011 110100 110101 101010 101011 0100111 0001100 0001000 0010111 0000011 0000100 0101000 0101011 0010011 0100100 0011000 00000010 00000011 00011010 00011011 00010010 00010011 00010100 00010101 00010110 00010111 00101000 00101001 00101010 00101011 00101100 00101101 00000100 00000101 00001010 00001011 01010010 01010011 01010100 01010101 00100100 00100101 01011000 01011001 01011010 01011011 01001010 01001011 00110010 00110011 00110100'.split(' ');
  const BLACK = '0000110111 010 11 10 011 0011 0010 00011 000101 000100 0000100 0000101 0000111 00000100 00000111 000011000 0000010111 0000011000 0000001000 00001100111 00001101000 00001101100 00000110111 00000101000 00000010111 00000011000 000011001010 000011001011 000011001100 000011001101 000001101000 000001101001 000001101010 000001101011 000011010010 000011010011 000011010100 000011010101 000011010110 000011010111 000001101100 000001101101 000011011010 000011011011 000001010100 000001010101 000001010110 000001010111 000001100100 000001100101 000001010010 000001010011 000000100100 000000110111 000000111000 000000100111 000000101000 000001011000 000001011001 000000101011 000000101100 000001011010 000001100110 000001100111'.split(' ');
  const WHITE64 = '11011 10010 010111 0110111 00110110 00110111 01100100 01100101 01101000 01100111 011001100 011001101 011010010 011010011 011010100 011010101 011010110 011010111 011011000 011011001 011011010 011011011 010011000 010011001 010011010 011000 010011011'.split(' ');
  const BLACK64 = '0000001111 000011001000 000011001001 000001011011 000000110011 000000110100 000000110101 0000001101100 0000001101101 0000001001010 0000001001011 0000001001100 0000001001101 0000001110010 0000001110011 0000001110100 0000001110101 0000001110110 0000001110111 0000001010010 0000001010011 0000001010100 0000001010101 0000001011010 0000001011011 0000001100100 0000001100101'.split(' ');
  const LONG = '00000001000 00000001100 00000001101 000000010010 000000010011 000000010100 000000010101 000000010110 000000010111 000000011100 000000011101 000000011110 000000011111'.split(' ');

  function encodeG4({ w, h, row, bits }) {
    let buf = new Uint8Array(Math.max(1024, (row * h) >> 2)), len = 0, acc = 0, have = 0;
    const put = (code) => {
      for (let i = 0; i < code.length; i++) {
        acc = (acc << 1) | (code.charCodeAt(i) & 1);
        if (++have === 8) { if (len === buf.length) { const b = new Uint8Array(buf.length * 2); b.set(buf); buf = b; } buf[len++] = acc; acc = 0; have = 0; }
      }
    };
    const runOf = (n, black) => {
      while (n >= 2560) { put(LONG[12]); n -= 2560; }
      if (n >= 1792) { const k = Math.floor((n - 1792) / 64); put(LONG[k]); n -= 1792 + k * 64; }
      else if (n >= 64) { const k = n >> 6; put((black ? BLACK64 : WHITE64)[k - 1]); n -= k * 64; }
      put((black ? BLACK : WHITE)[n]);
    };
    const changes = (y) => {                              // positions where the colour flips, from white
      const out = [];
      let prev = 0;
      for (let i = 0, o = y * row; i < row; i++) {
        const v = bits[o + i];
        if (v === (prev ? 255 : 0)) continue;
        for (let k = 0; k < 8 && i * 8 + k < w; k++) { const c = (v >> (7 - k)) & 1; if (c !== prev) { out.push(i * 8 + k); prev = c; } }
      }
      return out;
    };
    const V = { 0: '1', 1: '011', 2: '000011', 3: '0000011', '-1': '010', '-2': '000010', '-3': '0000010' };
    let ref = [];
    for (let y = 0; y < h; y++) {
      const cur = changes(y);
      let a0 = -1, black = 0, ci = 0, ri = 0;
      while (a0 < w) {
        while (ci < cur.length && (cur[ci] <= a0 || (ci & 1) !== black)) ci++;
        const a1 = ci < cur.length ? cur[ci] : w;
        while (ri > 0 && ref[ri - 1] > a0) ri--;
        while (ri < ref.length && (ref[ri] <= a0 || (ri & 1) !== black)) ri++;
        const b1 = ri < ref.length ? ref[ri] : w, b2 = ri + 1 < ref.length ? ref[ri + 1] : w;
        if (b2 < a1) { put('0001'); a0 = b2; continue; }
        const d = a1 - b1;
        if (d >= -3 && d <= 3) { put(V[d]); a0 = a1; black ^= 1; if (a0 >= w) break; continue; }
        const a2 = ci + 1 < cur.length ? cur[ci + 1] : w;
        put('001'); runOf(a1 - Math.max(a0, 0), black); runOf(a2 - a1, black ^ 1);
        a0 = a2;
        if (a0 >= w) break;
      }
      ref = cur;
    }
    put('000000000001000000000001');
    while (have) put('0');
    return buf.slice(0, len);
  }

  // And the reader, for scanner files that cut a page into strips and for judging fax-coded scans.
  let codes = null;
  function decodeG4(data, w, h) {
    if (!codes) {
      codes = [new Map(), new Map()];
      [[WHITE, WHITE64], [BLACK, BLACK64]].forEach(([short, long], c) => {
        short.forEach((s, i) => codes[c].set(s, i)); long.forEach((s, i) => codes[c].set(s, (i + 1) * 64)); LONG.forEach((s, i) => codes[c].set(s, 1792 + i * 64));
      });
      codes = codes.map((m) => { const t = new Map(); for (const [s, v] of m) t.set((s.length << 13) | parseInt(s, 2), v); return t; });
    }
    const row = (w + 7) >> 3, bits = new Uint8Array(row * h), end = data.length * 8;
    let p = 0, ref = [], y = 0;
    const bit = () => { const b = p < end ? (data[p >> 3] >> (7 - (p & 7))) & 1 : 0; p++; return b; };
    const run = (c) => {
      for (let total = 0; ;) {
        let v = 0, n = 0, hit;
        do { v = (v << 1) | bit(); hit = codes[c].get((++n << 13) | v); } while (hit === undefined && n < 14);
        if (hit === undefined) return -1;
        total += hit;
        if (hit < 64) return total;
      }
    };
    for (; y < h && p < end; y++) {
      const cur = [];
      let a0 = -1, c = 0, ri = 0, bad = false;
      while (a0 < w) {
        while (ri > 0 && ref[ri - 1] > a0) ri--;
        while (ri < ref.length && (ref[ri] <= a0 || (ri & 1) !== c)) ri++;
        const b1 = ri < ref.length ? ref[ri] : w, b2 = ri + 1 < ref.length ? ref[ri + 1] : w;
        let zeros = 0;
        while (zeros < 8 && !bit()) zeros++;
        if (zeros > 6) { bad = true; break; }             // end of the picture, or something unreadable
        if (zeros === 3) { a0 = b2; continue; }           // pass
        if (zeros === 2) {                                // two runs spelled out
          const r1 = run(c), r2 = run(c ^ 1);
          if (r1 < 0 || r2 < 0) { bad = true; break; }
          const a1 = Math.max(a0, 0) + r1;
          cur.push(Math.min(w, a1), Math.min(w, a1 + r2)); a0 = a1 + r2;
          continue;
        }
        const shift = zeros === 0 ? 0 : (bit() ? 1 : -1) * { 1: 1, 4: 2, 5: 3 }[zeros];
        a0 = b1 + shift; cur.push(Math.max(0, Math.min(w, a0))); c ^= 1;
      }
      if (bad) break;
      for (let i = 0; i < cur.length; i += 2) for (let x = cur[i], to = i + 1 < cur.length ? cur[i + 1] : w; x < to;) { if (!(x & 7) && to - x >= 8) { bits[y * row + (x >> 3)] = 255; x += 8; } else { bits[y * row + (x >> 3)] |= 128 >> (x & 7); x++; } }
      ref = cur;
    }
    return { w, h, row, bits, rows: y };
  }

  // ---- pictures already inside a PDF ----------------------------------------------------------
  function colourSpace(doc, v, depth = 0) {
    v = doc.get(v);
    if (v instanceof Name) {
      const n = { DeviceGray: 1, G: 1, CalGray: 1, DeviceRGB: 3, RGB: 3, CalRGB: 3 }[v.name];
      return n ? { n } : null;
    }
    if (!Array.isArray(v) || depth > 3) return null;
    const kind = doc.get(v[0]);
    if (isName(kind, 'CalGray')) return { n: 1 };
    if (isName(kind, 'CalRGB')) return { n: 3 };
    if (isName(kind, 'ICCBased')) { const s = doc.get(v[1]), n = s instanceof Stream ? doc.get(s.dict.get('N')) : 0; return n === 1 || n === 3 ? { n } : null; }
    if (isName(kind, 'Indexed') || isName(kind, 'I')) {
      const base = colourSpace(doc, v[1], depth + 1), t = doc.get(v[3]);
      if (!base || base.palette) return null;
      return { n: 1, base: base.n, palette: t instanceof Stream ? doc.decode(t) : t instanceof Str ? Core.bin(t.s) : new Uint8Array(0) };
    }
    return null;
  }

  // Unpack a picture that is not a JPEG. Null means "a kind best left exactly as it is".
  function unpackRaw(doc, stream, data) {
    const d = stream.dict, w = doc.get(d.get('Width')), h = doc.get(d.get('Height')), bpc = doc.get(d.get('BitsPerComponent')) || 8;
    const cs = colourSpace(doc, d.get('ColorSpace'));
    if (!cs || !w || !h || w * h > 120e6) return null;
    const row = (w * cs.n * bpc + 7) >> 3;
    if (data.length < row * h * 0.5) return null;
    const n = cs.palette ? cs.base : cs.n, out = new Uint8Array(w * h * n), max = (1 << bpc) - 1;
    for (let y = 0, o = 0; y < h; y++) {
      const r = y * row;
      for (let i = 0; i < w * cs.n; i++) {
        let v = bpc === 8 ? data[r + i] : bpc === 16 ? data[r + i * 2] : (data[r + ((i * bpc) >> 3)] >> (8 - bpc - ((i * bpc) & 7))) & max;
        if (cs.palette) { for (let k = 0; k < n; k++) out[o++] = cs.palette[v * n + k] || 0; continue; }
        if (bpc < 8) v = v * 255 / max;
        out[o++] = v;
      }
    }
    return { w, h, n, data: out, bpc };
  }

  return { jpegInfo, encodeJpeg, encodeG4, decodeG4, resize, hasColour, looksLikeText, threshold, unpackRaw, colourSpace };
})();
