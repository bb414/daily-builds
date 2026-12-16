/* ------------------------------------------------------------------
   Writing a QR code (ISO/IEC 18004): text in, a grid of dark and light
   modules out. Versions 1 to 40, all four repair levels, mixed number,
   capital and byte segments chosen to give the smallest code.
   ------------------------------------------------------------------ */

const LEVELS = ['L', 'M', 'Q', 'H'];
const LEVEL_BITS = { L: 1, M: 0, Q: 3, H: 2 };
const LEVEL_FROM_BITS = { 1: 'L', 0: 'M', 3: 'Q', 2: 'H' };
const ALNUM = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:';

// Repair codewords in each block, then the number of blocks, by version.
const ECC_PER_BLOCK = {
  L: [0, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
  M: [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28],
  Q: [0, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
  H: [0, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30]
};
const ECC_BLOCKS = {
  L: [0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25],
  M: [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49],
  Q: [0, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68],
  H: [0, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81]
};

/* ---- arithmetic in GF(256), shared by the writer and the reader ---- */
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(function () {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
})();
function gfMul(a, b) { return a && b ? GF_EXP[GF_LOG[a] + GF_LOG[b]] : 0; }

const GENERATORS = {};
function rsGenerator(degree) {
  if (GENERATORS[degree]) return GENERATORS[degree];
  let g = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array(g.length + 1).fill(0);
    for (let j = 0; j < g.length; j++) {
      next[j] ^= g[j];
      next[j + 1] ^= gfMul(g[j], GF_EXP[i]);
    }
    g = next;
  }
  return (GENERATORS[degree] = g);
}
function rsRemainder(data, degree) {
  const g = rsGenerator(degree);
  const out = new Array(degree).fill(0);
  for (const b of data) {
    const f = b ^ out.shift();
    out.push(0);
    if (f) for (let i = 0; i < degree; i++) out[i] ^= gfMul(g[i + 1], f);
  }
  return out;
}

/* ---- the shape of each version ---- */
function rawModules(v) {
  let n = (16 * v + 128) * v + 64;
  if (v >= 2) {
    const a = Math.floor(v / 7) + 2;
    n -= (25 * a - 10) * a - 55;
    if (v >= 7) n -= 36;
  }
  return n;
}
function totalCodewords(v) { return rawModules(v) >> 3; }
function dataCodewords(v, level) { return totalCodewords(v) - ECC_PER_BLOCK[level][v] * ECC_BLOCKS[level][v]; }
function alignmentCentres(v) {
  if (v === 1) return [];
  const n = Math.floor(v / 7) + 2;
  const step = v === 32 ? 26 : Math.ceil((v * 4 + 4) / (n * 2 - 2)) * 2;
  const out = [6];
  for (let pos = v * 4 + 10; out.length < n; pos -= step) out.splice(1, 0, pos);
  return out;
}

/* ---- splitting the text into number, capital and byte runs ---- */
function utf8(text) { return new TextEncoder().encode(text); }
function countBits(mode, v) {
  const g = v <= 9 ? 0 : v <= 26 ? 1 : 2;
  return { N: [10, 12, 14], A: [9, 11, 13], B: [8, 16, 16], K: [8, 10, 12] }[mode][g];
}
// Finds the cheapest split with a small table, working in sixths of a bit so
// that three digits in ten bits and two capitals in eleven come out exact.
function segmentText(text, v) {
  const chars = Array.from(text);
  if (!chars.length) return [];
  const modes = ['B', 'A', 'N'];
  const head = modes.map(m => (4 + countBits(m, v)) * 6);
  let cost = head.slice();
  const from = [];
  for (const ch of chars) {
    const next = [cost[0] + utf8(ch).length * 48, Infinity, Infinity];
    if (ALNUM.includes(ch)) next[1] = cost[1] + 33;
    if (ch >= '0' && ch <= '9') next[2] = cost[2] + 20;
    // Change mode after this character where that is cheaper.
    const at = next.slice();
    const was = [0, 1, 2];
    for (let j = 0; j < 3; j++) for (let k = 0; k < 3; k++) {
      const c = Math.ceil(at[k] / 6) * 6 + head[j];
      if (at[k] < Infinity && c < next[j]) { next[j] = c; was[j] = 10 + k; }
    }
    from.push(was);
    cost = next;
  }
  let mode = cost.indexOf(Math.min(...cost));
  const tags = new Array(chars.length);
  for (let i = chars.length - 1; i >= 0; i--) {
    const how = from[i][mode];
    if (how >= 10) mode = how - 10;
    tags[i] = modes[mode];
  }
  const out = [];
  for (let i = 0; i < chars.length; i++) {
    const last = out[out.length - 1];
    if (last && last.mode === tags[i]) last.text += chars[i];
    else out.push({ mode: tags[i], text: chars[i] });
  }
  return out;
}
function segmentLength(seg) { return seg.mode === 'B' ? utf8(seg.text).length : seg.text.length; }
function segmentBits(seg, v) {
  const n = segmentLength(seg);
  const body = seg.mode === 'N' ? Math.floor(n / 3) * 10 + [0, 4, 7][n % 3]
    : seg.mode === 'A' ? Math.floor(n / 2) * 11 + (n % 2) * 6 : n * 8;
  return 4 + countBits(seg.mode, v) + body;
}
function writeBits(bits, value, n) { for (let i = n - 1; i >= 0; i--) bits.push((value >>> i) & 1); }
function segmentsToBits(segments, v) {
  const bits = [];
  for (const s of segments) {
    writeBits(bits, { N: 1, A: 2, B: 4 }[s.mode], 4);
    writeBits(bits, segmentLength(s), countBits(s.mode, v));
    if (s.mode === 'N') {
      for (let i = 0; i < s.text.length; i += 3) {
        const d = s.text.slice(i, i + 3);
        writeBits(bits, parseInt(d, 10), [0, 4, 7, 10][d.length]);
      }
    } else if (s.mode === 'A') {
      for (let i = 0; i < s.text.length; i += 2) {
        if (i + 1 < s.text.length) writeBits(bits, ALNUM.indexOf(s.text[i]) * 45 + ALNUM.indexOf(s.text[i + 1]), 11);
        else writeBits(bits, ALNUM.indexOf(s.text[i]), 6);
      }
    } else for (const b of utf8(s.text)) writeBits(bits, b, 8);
  }
  return bits;
}

/* ---- the grid ---- */
function blankGrid(n) { return Array.from({ length: n }, () => new Uint8Array(n)); }

// Which modules are fixed furniture (corner squares, timing lines, format).
const FUNCTION_CACHE = {};
function functionModules(v) {
  if (FUNCTION_CACHE[v]) return FUNCTION_CACHE[v];
  const n = v * 4 + 17;
  const f = blankGrid(n);
  const fill = (x, y, w, h) => { for (let j = y; j < y + h; j++) for (let i = x; i < x + w; i++) f[j][i] = 1; };
  fill(0, 0, 9, 9); fill(n - 8, 0, 8, 9); fill(0, n - 8, 9, 8);
  for (let i = 0; i < n; i++) { f[6][i] = 1; f[i][6] = 1; }
  const c = alignmentCentres(v);
  const last = c.length - 1;
  c.forEach((y, j) => c.forEach((x, i) => {
    if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) return;
    fill(x - 2, y - 2, 5, 5);
  }));
  if (v >= 7) { fill(n - 11, 0, 3, 6); fill(0, n - 11, 6, 3); }
  return (FUNCTION_CACHE[v] = f);
}
// The order codeword bits are laid down: two columns at a time, up then down.
const PATH_CACHE = {};
function dataPath(v) {
  if (PATH_CACHE[v]) return PATH_CACHE[v];
  const n = v * 4 + 17;
  const f = functionModules(v);
  const out = [];
  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < n; vert++) for (let j = 0; j < 2; j++) {
      const x = right - j;
      const up = ((right + 1) & 2) === 0;
      const y = up ? n - 1 - vert : vert;
      if (!f[y][x]) out.push(y * n + x);
    }
  }
  return (PATH_CACHE[v] = out);
}
function maskBit(mask, x, y) {
  switch (mask) {
    case 0: return (x + y) % 2 === 0;
    case 1: return y % 2 === 0;
    case 2: return x % 3 === 0;
    case 3: return (x + y) % 3 === 0;
    case 4: return (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0;
    case 5: return (x * y) % 2 + (x * y) % 3 === 0;
    case 6: return ((x * y) % 2 + (x * y) % 3) % 2 === 0;
    default: return ((x + y) % 2 + (x * y) % 3) % 2 === 0;
  }
}
function formatWord(level, mask) {
  const data = (LEVEL_BITS[level] << 3) | mask;
  let rem = data;
  for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
  return ((data << 10) | rem) ^ 0x5412;
}
function versionWord(v) {
  let rem = v;
  for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
  return (v << 12) | rem;
}
function formatPlaces(n) {
  const a = [];
  const b = [];
  for (let i = 0; i <= 5; i++) a.push([8, i]);
  a.push([8, 7], [8, 8], [7, 8]);
  for (let i = 9; i < 15; i++) a.push([14 - i, 8]);
  for (let i = 0; i < 8; i++) b.push([n - 1 - i, 8]);
  for (let i = 8; i < 15; i++) b.push([8, n - 15 + i]);
  return [a, b];
}
function drawFurniture(g, v) {
  const n = g.length;
  for (let i = 0; i < n; i++) { g[6][i] = i % 2 === 0 ? 1 : 0; g[i][6] = i % 2 === 0 ? 1 : 0; }
  for (const [cx, cy] of [[3, 3], [n - 4, 3], [3, n - 4]]) {
    for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
      const x = cx + dx;
      const y = cy + dy;
      if (x < 0 || y < 0 || x >= n || y >= n) continue;
      const d = Math.max(Math.abs(dx), Math.abs(dy));
      g[y][x] = d !== 2 && d !== 4 ? 1 : 0;
    }
  }
  const c = alignmentCentres(v);
  const last = c.length - 1;
  c.forEach((y, j) => c.forEach((x, i) => {
    if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) return;
    for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
      g[y + dy][x + dx] = Math.max(Math.abs(dx), Math.abs(dy)) !== 1 ? 1 : 0;
    }
  }));
  if (v >= 7) {
    const bits = versionWord(v);
    for (let i = 0; i < 18; i++) {
      const bit = (bits >>> i) & 1;
      const a = n - 11 + (i % 3);
      const b = Math.floor(i / 3);
      g[b][a] = bit;
      g[a][b] = bit;
    }
  }
}
function drawFormat(g, level, mask) {
  const n = g.length;
  const w = formatWord(level, mask);
  for (const places of formatPlaces(n)) places.forEach(([x, y], i) => { g[y][x] = (w >>> i) & 1; });
  g[n - 8][8] = 1;
}
// The four penalty rules from the standard: long runs, 2x2 blocks,
// shapes that look like a corner square, and too much of one colour.
function penalty(g) {
  const n = g.length;
  let score = 0;
  let dark = 0;
  const line = new Uint8Array(n);
  const scan = () => {
    let run = 1;
    for (let i = 1; i <= n; i++) {
      if (i < n && line[i] === line[i - 1]) run++;
      else { if (run >= 5) score += run - 2; run = 1; }
    }
    for (let i = 0; i + 7 <= n; i++) {
      if (!(line[i] && !line[i + 1] && line[i + 2] && line[i + 3] && line[i + 4] && !line[i + 5] && line[i + 6])) continue;
      let before = true;
      let after = true;
      for (let k = 1; k <= 4; k++) {
        if (i - k >= 0 && line[i - k]) before = false;
        if (i + 6 + k < n && line[i + 6 + k]) after = false;
      }
      if (before) score += 40;
      if (after) score += 40;
    }
  };
  for (let y = 0; y < n; y++) { for (let x = 0; x < n; x++) { line[x] = g[y][x]; dark += g[y][x]; } scan(); }
  for (let x = 0; x < n; x++) { for (let y = 0; y < n; y++) line[y] = g[y][x]; scan(); }
  for (let y = 0; y < n - 1; y++) for (let x = 0; x < n - 1; x++) {
    const c = g[y][x];
    if (c === g[y][x + 1] && c === g[y + 1][x] && c === g[y + 1][x + 1]) score += 3;
  }
  score += Math.floor(Math.abs(dark * 20 - n * n * 10) / (n * n)) * 10;
  return score;
}

/* ---- blocks: how codewords are dealt out, so damage can be traced ---- */
function blockLayout(v, level) {
  const blocks = ECC_BLOCKS[level][v];
  const ecc = ECC_PER_BLOCK[level][v];
  const total = totalCodewords(v);
  const short = blocks - (total % blocks);
  const shortLen = Math.floor(total / blocks) - ecc;
  const sizes = [];
  for (let b = 0; b < blocks; b++) sizes.push(shortLen + (b < short ? 0 : 1));
  // owner[i] is [block, position in that block] for the i-th codeword laid down.
  const owner = [];
  for (let i = 0; i <= shortLen; i++) for (let b = 0; b < blocks; b++) if (i < sizes[b]) owner.push([b, i]);
  for (let i = 0; i < ecc; i++) for (let b = 0; b < blocks; b++) owner.push([b, sizes[b] + i]);
  return { blocks, ecc, sizes, owner, repairs: Math.floor(ecc / 2) };
}
function interleave(data, v, level) {
  const lay = blockLayout(v, level);
  const all = [];
  let at = 0;
  for (const size of lay.sizes) {
    const d = data.slice(at, at + size);
    at += size;
    all.push(d.concat(rsRemainder(d, lay.ecc)));
  }
  return lay.owner.map(([b, i]) => all[b][i]);
}
function gridFromCodewords(codewords, v, level, mask) {
  const n = v * 4 + 17;
  const g = blankGrid(n);
  drawFurniture(g, v);
  const path = dataPath(v);
  for (let i = 0; i < path.length; i++) {
    const x = path[i] % n;
    const y = (path[i] - x) / n;
    const bit = i < codewords.length * 8 ? (codewords[i >> 3] >>> (7 - (i & 7))) & 1 : 0;
    g[y][x] = bit ^ (maskBit(mask, x, y) ? 1 : 0);
  }
  drawFormat(g, level, mask);
  return g;
}
function gridFromData(data, v, level, forcedMask) {
  const codewords = interleave(data, v, level);
  if (forcedMask != null && forcedMask >= 0) return { grid: gridFromCodewords(codewords, v, level, forcedMask), mask: forcedMask };
  let best = null;
  for (let mask = 0; mask < 8; mask++) {
    const g = gridFromCodewords(codewords, v, level, mask);
    const p = penalty(g);
    if (!best || p < best.p) best = { grid: g, mask, p };
  }
  return best;
}

/* Make a code. opts: level (the least repair wanted), minVersion, boost
   (raise the repair level when it costs no extra size), mask. */
function makeCode(text, opts) {
  const o = Object.assign({ level: 'M', minVersion: 1, boost: true, mask: -1 }, opts || {});
  if (!text) throw new Error('There is nothing to put in the code yet.');
  let version = 0;
  let segments = null;
  let used = 0;
  for (let v = Math.max(1, o.minVersion); v <= 40; v++) {
    if (!segments || v === 10 || v === 27) segments = segmentText(text, v);
    used = segments.reduce((s, g) => s + segmentBits(g, v), 0);
    const fits = segments.every(g => segmentLength(g) < (1 << countBits(g.mode, v)));
    if (fits && used <= dataCodewords(v, o.level) * 8) { version = v; break; }
  }
  if (!version) {
    const e = new Error('That is too much for one QR code: ' + utf8(text).length.toLocaleString('en-GB') +
      ' characters, when the limit at this repair level is about ' + (dataCodewords(40, o.level) - 3).toLocaleString('en-GB') + '.');
    e.code = 'too-long';
    throw e;
  }
  let level = o.level;
  if (o.boost) for (const up of LEVELS.slice(LEVELS.indexOf(o.level) + 1)) if (used <= dataCodewords(version, up) * 8) level = up;
  const room = dataCodewords(version, level) * 8;
  const bits = segmentsToBits(segments, version);
  for (let i = 0; i < 4 && bits.length < room; i++) bits.push(0);
  while (bits.length % 8) bits.push(0);
  const data = [];
  for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2));
  for (let pad = 0xec; data.length < room / 8; pad ^= 0xec ^ 0x11) data.push(pad);
  const made = gridFromData(data, version, level, o.mask);
  return { text, version, level, mask: made.mask, size: version * 4 + 17, grid: made.grid, segments, bitsUsed: used, bitsRoom: room };
}
