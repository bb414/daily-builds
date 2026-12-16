/* ------------------------------------------------------------------
   Reading a QR code out of a picture: find the three corner squares,
   work out the tilt, sample every module, repair the damage and turn
   the bits back into text. Works on photos, screenshots and scans.
   ------------------------------------------------------------------ */

// An image here is { w, h, px } with px one grey byte per pixel.
function greyFromRgba(data, w, h) {
  const px = new Uint8Array(w * h);
  for (let i = 0, j = 0; j < px.length; i += 4, j++) {
    const a = data[i + 3];
    const g = (data[i] * 77 + data[i + 1] * 151 + data[i + 2] * 28) >> 8;
    px[j] = a === 255 ? g : (g * a + 255 * (255 - a)) / 255;
  }
  return { w, h, px };
}
// Shrinks by averaging, so fine modules blur rather than alias.
function shrink(img, scale) {
  const w = Math.max(1, Math.round(img.w * scale));
  const h = Math.max(1, Math.round(img.h * scale));
  const out = new Uint8Array(w * h);
  const sx = img.w / w;
  const sy = img.h / h;
  for (let y = 0; y < h; y++) {
    const y0 = Math.floor(y * sy);
    const y1 = Math.max(y0 + 1, Math.min(img.h, Math.floor((y + 1) * sy)));
    for (let x = 0; x < w; x++) {
      const x0 = Math.floor(x * sx);
      const x1 = Math.max(x0 + 1, Math.min(img.w, Math.floor((x + 1) * sx)));
      let s = 0;
      for (let j = y0; j < y1; j++) for (let i = x0; i < x1; i++) s += img.px[j * img.w + i];
      out[y * w + x] = s / ((y1 - y0) * (x1 - x0));
    }
  }
  return { w, h, px: out };
}
// Grows with smooth in-between values, which helps very small codes.
function enlarge(img, k) {
  const w = Math.round(img.w * k);
  const h = Math.round(img.h * k);
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    out[y * w + x] = sampleGrey(img, (x + 0.5) / k - 0.5, (y + 0.5) / k - 0.5);
  }
  return { w, h, px: out };
}
function sampleGrey(img, x, y) {
  x = x < 0 ? 0 : x > img.w - 1 ? img.w - 1 : x;
  y = y < 0 ? 0 : y > img.h - 1 ? img.h - 1 : y;
  const x0 = x | 0;
  const y0 = y | 0;
  const x1 = x0 + 1 < img.w ? x0 + 1 : x0;
  const y1 = y0 + 1 < img.h ? y0 + 1 : y0;
  const fx = x - x0;
  const fy = y - y0;
  const a = img.px[y0 * img.w + x0] * (1 - fx) + img.px[y0 * img.w + x1] * fx;
  const b = img.px[y1 * img.w + x0] * (1 - fx) + img.px[y1 * img.w + x1] * fx;
  return a * (1 - fy) + b * fy;
}
function inverted(img) {
  const px = new Uint8Array(img.px.length);
  for (let i = 0; i < px.length; i++) px[i] = 255 - img.px[i];
  return { w: img.w, h: img.h, px };
}

/* ---- dark or light: two ways of deciding ---- */
// Each pixel against the average of its neighbourhood: copes with shadows.
function localThreshold(img, windowSize, bias) {
  const { w, h, px } = img;
  const sum = new Float64Array((w + 1) * (h + 1));
  for (let y = 0; y < h; y++) {
    let row = 0;
    for (let x = 0; x < w; x++) {
      row += px[y * w + x];
      sum[(y + 1) * (w + 1) + x + 1] = sum[y * (w + 1) + x + 1] + row;
    }
  }
  const r = Math.max(2, windowSize >> 1);
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    const y0 = Math.max(0, y - r);
    const y1 = Math.min(h, y + r + 1);
    for (let x = 0; x < w; x++) {
      const x0 = Math.max(0, x - r);
      const x1 = Math.min(w, x + r + 1);
      const s = sum[y1 * (w + 1) + x1] - sum[y0 * (w + 1) + x1] - sum[y1 * (w + 1) + x0] + sum[y0 * (w + 1) + x0];
      out[y * w + x] = px[y * w + x] * (y1 - y0) * (x1 - x0) < s * bias ? 1 : 0;
    }
  }
  return { w, h, px: out };
}
// One level for the whole picture, at the best gap in its histogram.
function globalThreshold(img) {
  const hist = new Array(256).fill(0);
  for (const p of img.px) hist[p]++;
  const total = img.px.length;
  let sum = 0;
  for (let i = 0; i < 256; i++) sum += i * hist[i];
  let below = 0;
  let sumBelow = 0;
  let best = -1;
  let cut = 128;
  for (let i = 0; i < 256; i++) {
    below += hist[i];
    if (!below || below === total) continue;
    sumBelow += i * hist[i];
    const gap = sumBelow / below - (sum - sumBelow) / (total - below);
    const spread = below * (total - below) * gap * gap;
    if (spread > best) { best = spread; cut = i; }
  }
  const out = new Uint8Array(total);
  for (let i = 0; i < total; i++) out[i] = img.px[i] <= cut ? 1 : 0;
  return { w: img.w, h: img.h, px: out };
}

/* ---- corner squares: dark 1, light 1, dark 3, light 1, dark 1 ---- */
function ratioOk(c, loose) {
  const total = c[0] + c[1] + c[2] + c[3] + c[4];
  if (total < 7 || !c[0] || !c[1] || !c[2] || !c[3] || !c[4]) return false;
  const m = total / 7;
  const t = m * (loose || 0.5);
  return Math.abs(c[0] - m) < t && Math.abs(c[1] - m) < t && Math.abs(c[2] - 3 * m) < 3 * t &&
    Math.abs(c[3] - m) < t && Math.abs(c[4] - m) < t;
}
// Measures the five runs through a point along one direction.
function crossRuns(bin, cx, cy, dx, dy, limit) {
  const { w, h, px } = bin;
  const at = (x, y) => (x < 0 || y < 0 || x >= w || y >= h ? -1 : px[y * w + x]);
  if (at(cx, cy) !== 1) return null;
  const c = [0, 0, 0, 0, 0];
  let back = 0;
  let x = cx;
  let y = cy;
  for (const [slot, want] of [[2, 1], [1, 0], [0, 1]]) {
    while (at(x, y) === want) { c[slot]++; x -= dx; y -= dy; if (c[slot] > limit) return null; }
    if (slot === 2) back = c[2];
    if (!c[slot]) return null;
  }
  x = cx + dx;
  y = cy + dy;
  for (const [slot, want] of [[2, 1], [3, 0], [4, 1]]) {
    let n = 0;
    while (at(x, y) === want) { n++; x += dx; y += dy; if (n > limit) return null; }
    c[slot] += n;
    if (slot !== 2 && !n) return null;
  }
  // How far the middle of the centre run is from where we started.
  return { c, shift: c[2] / 2 - back + 0.5, total: c[0] + c[1] + c[2] + c[3] + c[4] };
}
function findCorners(bin) {
  const { w, h, px } = bin;
  const found = [];
  const step = h > 900 ? 2 : 1;
  for (let y = 0; y < h; y += step) {
    const row = y * w;
    const c = [0, 0, 0, 0, 0];
    let state = 0;
    for (let x = 0; x <= w; x++) {
      const p = x < w ? px[row + x] : -1;
      if (p === (state % 2 === 0 ? 1 : 0)) { c[state]++; continue; }
      if (state === 0 && !c[0]) continue;
      if (state < 4) { state++; c[state] = p === -1 ? 0 : 1; continue; }
      if (ratioOk(c, 0.62)) noteCorner(bin, found, c, x, y);
      c[0] = c[2]; c[1] = c[3]; c[2] = c[4]; c[3] = p === -1 ? 0 : 1; c[4] = 0;
      state = 3;
    }
  }
  const worth = f => f.shape + Math.min(1, f.hits * step / f.unit / 3);
  return found.filter(f => f.hits >= 2 || f.unit < 2.2).sort((a, b) => worth(b) - worth(a));
}
function noteCorner(bin, found, c, endX, y) {
  const total = c[0] + c[1] + c[2] + c[3] + c[4];
  let cx = Math.floor(endX - c[4] - c[3] - c[2] / 2);
  for (const f of found) {
    if (Math.abs(f.x - cx) <= f.unit && Math.abs(f.y - y) <= f.unit && Math.abs(f.unit - total / 7) < f.unit * 0.6) {
      f.hits++;
      return;
    }
  }
  const limit = total;
  const v = crossRuns(bin, cx, y, 0, 1, limit);
  if (!v || !ratioOk(v.c, 0.7) || v.total > total * 2.2 || v.total < total / 2.2) return;
  const cy = Math.round(y + v.shift - 0.5);
  const hRun = crossRuns(bin, cx, cy, 1, 0, limit);
  if (!hRun || !ratioOk(hRun.c, 0.7)) return;
  cx = cx + hRun.shift - 0.5;
  const d = crossRuns(bin, Math.round(cx), cy, 1, 1, limit * 2);
  if (!d || !ratioOk(d.c, 0.85)) return;
  // A square turned by 45 degrees is 1.4 times as wide along the rows, so the
  // shorter of the straight and slanted measurements is the true one.
  const turn = Math.min(1, (d.total * Math.SQRT2) / ((hRun.total + v.total) / 2));
  const unit = (hRun.total + v.total) / 14 * turn;
  const fy = y + v.shift - 0.5;
  const shape = cornerShape(bin, cx, fy, hRun.total / 7 * turn, v.total / 7 * turn);
  if (shape < (unit < 2 ? 0.66 : 0.78)) return;
  for (const f of found) {
    if (Math.abs(f.x - cx) <= f.unit * 1.5 && Math.abs(f.y - fy) <= f.unit * 1.5) {
      f.x = (f.x * f.hits + cx) / (f.hits + 1);
      f.y = (f.y * f.hits + fy) / (f.hits + 1);
      f.unit = (f.unit * f.hits + unit) / (f.hits + 1);
      f.hits++;
      return;
    }
  }
  found.push({ x: cx, y: fy, unit, shape, hits: 1 });
}
// A real corner square has an unbroken light ring round a solid dark middle,
// whichever way it is turned. Patches of data that pass the ratio test do not.
function cornerShape(bin, cx, cy, ux, uy) {
  let ok = 0;
  let all = 0;
  for (const [r, want] of [[1, 1], [2.3, 0]]) for (let k = 0; k < 16; k++) {
    const x = Math.round(cx + Math.cos(k * Math.PI / 8) * r * ux);
    const y = Math.round(cy + Math.sin(k * Math.PI / 8) * r * uy);
    all++;
    if (x >= 0 && y >= 0 && x < bin.w && y < bin.h && bin.px[y * bin.w + x] === want) ok++;
  }
  return ok / all;
}

/* ---- which three corners belong together ---- */
function pickTriples(corners) {
  const list = corners.slice(0, 36);
  const trios = [];
  for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) for (let k = j + 1; k < list.length; k++) trios.push([list[i], list[j], list[k]]);
  return squareOnes(trios, 2.1, 0.5, 0.62, 60);
}
// For a crowded sheet of labels, where the best 36 corners may not hold one
// whole code: each corner with pairs of its near neighbours, judged strictly.
function pickNeighbours(corners) {
  const list = corners.slice(0, 600);
  const trios = new Map();
  list.forEach((c, i) => {
    const near = list.map((o, j) => [Math.hypot(o.x - c.x, o.y - c.y), j]).filter(o => o[1] !== i).sort((a, b) => a[0] - b[0]).slice(0, 12);
    for (let a = 0; a < near.length; a++) for (let b = a + 1; b < near.length; b++) {
      const t = [i, near[a][1], near[b][1]].sort((p, q) => p - q);
      trios.set((t[0] * 600 + t[1]) * 600 + t[2], t.map(k => list[k]));
    }
  });
  return squareOnes(Array.from(trios.keys()).sort((a, b) => a - b).map(k => trios.get(k)), 1.25, 0.2, 0.25, list.length * 8);
}
function squareOnes(trios, mostBig, mostSkew, mostLean, most) {
  const out = [];
  for (const p of trios) {
    const units = p.map(q => q.unit);
    const big = Math.max(...units);
    const small = Math.min(...units);
    if (big > small * mostBig) continue;
    const d = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    const sides = [[d(p[1], p[2]), 0], [d(p[0], p[2]), 1], [d(p[0], p[1]), 2]].sort((a, b) => b[0] - a[0]);
    const tl = p[sides[0][1]];
    let tr = p[sides[1][1]];
    let bl = p[sides[2][1]];
    const legA = d(tl, tr);
    const legB = d(tl, bl);
    const unit = (units[0] + units[1] + units[2]) / 3;
    if (Math.min(legA, legB) < unit * 9) continue;
    const skew = Math.abs(legA - legB) / Math.max(legA, legB);
    const right = Math.abs(sides[0][0] ** 2 - legA ** 2 - legB ** 2) / (2 * legA * legB);
    if (skew > mostSkew || right > mostLean) continue;
    if ((tr.x - tl.x) * (bl.y - tl.y) - (tr.y - tl.y) * (bl.x - tl.x) < 0) { const t = tr; tr = bl; bl = t; }
    out.push({ tl, tr, bl, score: skew + right + (big / small - 1) * 0.6 - (p[0].shape + p[1].shape + p[2].shape) * 0.4 });
  }
  return out.sort((a, b) => a.score - b.score).slice(0, most);
}

/* ---- tilt: a perspective map from module positions to pixels ---- */
function solve(m, v) {
  const n = v.length;
  const a = m.map((row, i) => row.concat(v[i]));
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(a[r][c]) > Math.abs(a[p][c])) p = r;
    if (Math.abs(a[p][c]) < 1e-12) return null;
    const t = a[c]; a[c] = a[p]; a[p] = t;
    for (let r = 0; r < n; r++) if (r !== c) {
      const f = a[r][c] / a[c][c];
      if (f) for (let k = c; k <= n; k++) a[r][k] -= f * a[c][k];
    }
  }
  return a.map((row, i) => row[n] / row[i]);
}
// Best perspective map through four or more pairs [x, y, toX, toY].
function fitPerspective(pairs) {
  const rows = [];
  const vals = [];
  for (const [x, y, X, Y] of pairs) {
    rows.push([x, y, 1, 0, 0, 0, -X * x, -X * y]); vals.push(X);
    rows.push([0, 0, 0, x, y, 1, -Y * x, -Y * y]); vals.push(Y);
  }
  let h;
  if (pairs.length === 4) h = solve(rows, vals);
  else {
    const m = Array.from({ length: 8 }, () => new Array(8).fill(0));
    const v = new Array(8).fill(0);
    rows.forEach((r, k) => { for (let i = 0; i < 8; i++) { v[i] += r[i] * vals[k]; for (let j = 0; j < 8; j++) m[i][j] += r[i] * r[j]; } });
    h = solve(m, v);
  }
  return h;
}
function project(h, x, y) {
  const w = h[6] * x + h[7] * y + 1;
  return [(h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w];
}

// Module size along the line from one corner to another: the dark-light-dark
// run out of the corner's centre is three and a half modules each way.
function unitAlong(bin, from, to) {
  const len = Math.hypot(to.x - from.x, to.y - from.y);
  const ux = (to.x - from.x) / len;
  const uy = (to.y - from.y) / len;
  const reach = dir => {
    let state = 0;
    for (let t = 0; t < len; t += 0.25) {
      const x = Math.round(from.x + dir * ux * t);
      const y = Math.round(from.y + dir * uy * t);
      if (x < 0 || y < 0 || x >= bin.w || y >= bin.h) return state === 2 ? t : 0;
      const p = bin.px[y * bin.w + x];
      if (p === (state % 2 === 0 ? 0 : 1)) { state++; if (state === 3) return t; }
    }
    return 0;
  };
  const a = reach(1);
  const b = reach(-1);
  if (a && b && Math.abs(a - b) < (a + b) * 0.3) return (a + b) / 7;
  return a || b ? Math.max(a, b) / 3.5 : 0;
}

// Looks for the small alignment square near where it should be: dark dot,
// light ring, dark ring, matched against the greys.
function findAlignment(img, h, mx, my, reach) {
  const ring = [];
  for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
    const d = Math.max(Math.abs(dx), Math.abs(dy));
    ring.push([dx, dy, d === 1 ? 1 / 8 : -1 / 17]);
  }
  const score = (ox, oy) => {
    let s = 0;
    for (const [dx, dy, k] of ring) {
      const [x, y] = project(h, mx + ox + dx, my + oy + dy);
      s += k * sampleGrey(img, x, y);
    }
    return s;
  };
  let best = { s: -Infinity, ox: 0, oy: 0 };
  for (let oy = -reach; oy <= reach; oy += 0.5) for (let ox = -reach; ox <= reach; ox += 0.5) {
    const s = score(ox, oy) - (Math.abs(ox) + Math.abs(oy)) * 0.8;
    if (s > best.s) best = { s, ox, oy };
  }
  for (const step of [0.25, 0.12]) {
    const { ox, oy } = best;
    for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) {
      const s = score(ox + i * step, oy + j * step);
      if (s > best.s) best = { s, ox: ox + i * step, oy: oy + j * step };
    }
  }
  const [x, y] = project(h, mx + best.ox, my + best.oy);
  return { x, y, strength: best.s };
}

/* ---- sampling ---- */
// Reads a grey for every module, then decides each one against the greys
// around it, so shadows and low contrast do not tip the balance.
function sampleGrid(img, h, n, warp) {
  const g = new Float64Array(n * n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    let mx = x + 0.5;
    let my = y + 0.5;
    if (warp) { const d = warp(mx, my); mx += d[0]; my += d[1]; }
    let s = 0;
    for (const [dx, dy, k] of [[0, 0, 0.4], [-0.22, 0, 0.15], [0.22, 0, 0.15], [0, -0.22, 0.15], [0, 0.22, 0.15]]) {
      const [px, py] = project(h, mx + dx, my + dy);
      if (px < -2 || py < -2 || px > img.w + 1 || py > img.h + 1) return null;
      s += k * sampleGrey(img, px, py);
    }
    g[y * n + x] = s;
  }
  return g;
}
function decideGrid(g, n, r) {
  const out = blankGrid(n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    let lo = 255;
    let hi = 0;
    let sum = 0;
    let count = 0;
    for (let j = Math.max(0, y - r); j <= Math.min(n - 1, y + r); j++) for (let i = Math.max(0, x - r); i <= Math.min(n - 1, x + r); i++) {
      const v = g[j * n + i];
      if (v < lo) lo = v;
      if (v > hi) hi = v;
      sum += v;
      count++;
    }
    out[y][x] = g[y * n + x] < (lo + hi) / 4 + sum / count / 2 ? 1 : 0;
  }
  return out;
}

/* ---- repair ---- */
// Reed-Solomon: returns the corrected block and how many bytes were wrong.
function rsRepair(block, ecc) {
  const n = block.length;
  const syn = [];
  let bad = false;
  for (let i = 0; i < ecc; i++) {
    let s = 0;
    for (const b of block) s = gfMul(s, GF_EXP[i]) ^ b;
    syn.push(s);
    if (s) bad = true;
  }
  if (!bad) return { block, errors: [] };
  // Berlekamp-Massey.
  let c = [1];
  let b = [1];
  let L = 0;
  let m = 1;
  let bb = 1;
  for (let i = 0; i < ecc; i++) {
    let d = syn[i];
    for (let j = 1; j <= L; j++) d ^= gfMul(c[j] || 0, syn[i - j]);
    if (!d) { m++; continue; }
    const t = c.slice();
    const f = gfMul(d, GF_EXP[255 - GF_LOG[bb]]);
    for (let j = 0; j < b.length; j++) c[j + m] = (c[j + m] || 0) ^ gfMul(f, b[j]);
    if (2 * L <= i) { L = i + 1 - L; b = t; bb = d; m = 1; } else m++;
  }
  for (let j = 0; j < c.length; j++) c[j] = c[j] || 0;
  if (L > ecc / 2) return null;
  const where = [];
  for (let i = 0; i < n; i++) {
    const inv = GF_EXP[(255 - i) % 255];
    let v = 0;
    for (let j = c.length - 1; j >= 0; j--) v = gfMul(v, inv) ^ c[j];
    if (!v) where.push(i);
  }
  if (where.length !== L) return null;
  // Solve for the size of each error from the first L syndromes.
  const rows = [];
  for (let i = 0; i < L; i++) rows.push(where.map(p => GF_EXP[(p * i) % 255]));
  const val = gfSolve(rows, syn.slice(0, L));
  if (!val) return null;
  const out = Array.from(block);
  where.forEach((p, i) => { out[n - 1 - p] ^= val[i]; });
  for (let i = 0; i < ecc; i++) {
    let s = 0;
    for (const x of out) s = gfMul(s, GF_EXP[i]) ^ x;
    if (s) return null;
  }
  return { block: out, errors: where.map(p => n - 1 - p) };
}
function gfSolve(m, v) {
  const n = v.length;
  const a = m.map((r, i) => r.concat(v[i]));
  for (let c = 0; c < n; c++) {
    let p = c;
    while (p < n && !a[p][c]) p++;
    if (p === n) return null;
    const t = a[c]; a[c] = a[p]; a[p] = t;
    const inv = GF_EXP[255 - GF_LOG[a[c][c]]];
    for (let k = c; k <= n; k++) a[c][k] = gfMul(a[c][k], inv);
    for (let r = 0; r < n; r++) if (r !== c && a[r][c]) {
      const f = a[r][c];
      for (let k = c; k <= n; k++) a[r][k] ^= gfMul(f, a[c][k]);
    }
  }
  return a.map(r => r[n]);
}

function bitCount(x) { let n = 0; while (x) { x &= x - 1; n++; } return n; }
function readFormat(g) {
  let best = { dist: 99 };
  for (const places of formatPlaces(g.length)) {
    let w = 0;
    places.forEach(([x, y], i) => { w |= g[y][x] << i; });
    for (const level of LEVELS) for (let mask = 0; mask < 8; mask++) {
      const dist = bitCount(formatWord(level, mask) ^ w);
      if (dist < best.dist) best = { dist, level, mask };
    }
  }
  return best.dist <= 3 ? best : null;
}
function furnitureAgrees(g, v) {
  // The timing lines alternate in a real code; noise rarely does.
  const n = g.length;
  let ok = 0;
  let all = 0;
  for (let i = 8; i < n - 8; i++) {
    all += 2;
    if (g[6][i] === (i % 2 === 0 ? 1 : 0)) ok++;
    if (g[i][6] === (i % 2 === 0 ? 1 : 0)) ok++;
  }
  return ok / all;
}

/* ---- bits back into text ---- */
const ECI_NAMES = { 3: 'iso-8859-1', 4: 'iso-8859-2', 5: 'iso-8859-3', 6: 'iso-8859-4', 7: 'iso-8859-5', 8: 'iso-8859-6', 9: 'iso-8859-7', 10: 'iso-8859-8', 11: 'iso-8859-9', 13: 'iso-8859-11', 15: 'iso-8859-13', 16: 'iso-8859-14', 17: 'iso-8859-15', 20: 'shift_jis', 21: 'windows-1250', 22: 'windows-1251', 23: 'windows-1252', 24: 'windows-1256', 26: 'utf-8', 28: 'big5', 29: 'gb18030', 30: 'euc-kr' };
function decodeBytes(bytes, name) {
  const u = Uint8Array.from(bytes);
  if (name) { try { return new TextDecoder(name).decode(u); } catch (e) { /* fall through to guessing */ } }
  try { return new TextDecoder('utf-8', { fatal: true }).decode(u); } catch (e) { /* not UTF-8 */ }
  const sjis = bytes.some((b, i) => ((b >= 0x81 && b <= 0x9f) || (b >= 0xe0 && b <= 0xef)) && bytes[i + 1] >= 0x40);
  if (sjis) { try { return new TextDecoder('shift_jis', { fatal: true }).decode(u); } catch (e) { /* not that either */ } }
  return new TextDecoder('windows-1252').decode(u);
}
function readBits(data, v) {
  let at = 0;
  const left = () => data.length * 8 - at;
  const take = n => {
    if (n > left()) throw new Error('The code ends before its message does.');
    let x = 0;
    for (let i = 0; i < n; i++, at++) x = (x << 1) | ((data[at >> 3] >>> (7 - (at & 7))) & 1);
    return x >>> 0;
  };
  let text = '';
  let eci = null;
  let pending = [];
  let series = null;
  let gs1 = false;
  const modes = [];
  const flush = () => { if (pending.length) { text += decodeBytes(pending, eci); pending = []; } };
  while (left() >= 4) {
    const mode = take(4);
    if (mode === 0) break;
    if (mode === 7) {
      flush();
      let id = take(8);
      if ((id & 0x80) === 0) id &= 0x7f;
      else if ((id & 0xc0) === 0x80) id = ((id & 0x3f) << 8) | take(8);
      else id = ((id & 0x1f) << 16) | take(16);
      eci = ECI_NAMES[id] || null;
      continue;
    }
    if (mode === 3) { series = { part: take(4) + 1, of: take(4) + 1, check: take(8) }; continue; }
    if (mode === 5) { gs1 = true; continue; }
    if (mode === 9) { take(8); gs1 = true; continue; }
    const kind = { 1: 'N', 2: 'A', 4: 'B', 8: 'K' }[mode];
    if (!kind) throw new Error('The code uses a kind of data this reader does not know.');
    const n = take(countBits(kind, v));
    modes.push(kind);
    if (kind !== 'B') flush();
    if (kind === 'N') {
      let k = n;
      while (k >= 3) { const d = take(10); if (d > 999) throw new Error('Bad number.'); text += String(d).padStart(3, '0'); k -= 3; }
      if (k === 2) text += String(take(7)).padStart(2, '0');
      if (k === 1) text += String(take(4));
    } else if (kind === 'A') {
      let k = n;
      let s = '';
      while (k >= 2) { const d = take(11); if (d >= 2025) throw new Error('Bad letter.'); s += ALNUM[Math.floor(d / 45)] + ALNUM[d % 45]; k -= 2; }
      if (k) { const d = take(6); if (d > 44) throw new Error('Bad letter.'); s += ALNUM[d]; }
      text += gs1 ? s.replace(/%%|%/g, m => (m === '%%' ? '%' : '\u001d')) : s;
    } else if (kind === 'B') for (let i = 0; i < n; i++) pending.push(take(8));
    else {
      const b = [];
      for (let i = 0; i < n; i++) {
        const d = take(13);
        let c = (Math.floor(d / 0xc0) << 8) | (d % 0xc0);
        c += c < 0x1f00 ? 0x8140 : 0xc140;
        b.push(c >> 8, c & 255);
      }
      text += decodeBytes(b, 'shift_jis');
    }
  }
  flush();
  return { text, eci, series, gs1, modes };
}

// Takes a sampled grid and returns the message, or null.
function decodeGrid(g) {
  const n = g.length;
  const v = (n - 17) / 4;
  if (v < 1 || v > 40 || v !== Math.floor(v)) return null;
  const f = readFormat(g);
  if (!f) return null;
  const path = dataPath(v);
  const total = totalCodewords(v);
  const words = new Array(total).fill(0);
  for (let i = 0; i < total * 8; i++) {
    const x = path[i] % n;
    const y = (path[i] - x) / n;
    words[i >> 3] |= (g[y][x] ^ (maskBit(f.mask, x, y) ? 1 : 0)) << (7 - (i & 7));
  }
  const lay = blockLayout(v, f.level);
  const blocks = lay.sizes.map(s => new Array(s + lay.ecc).fill(0));
  lay.owner.forEach(([b, i], k) => { blocks[b][i] = words[k]; });
  const data = [];
  const damage = [];
  for (let b = 0; b < lay.blocks; b++) {
    const fixed = rsRepair(blocks[b], lay.ecc);
    if (!fixed) return null;
    damage.push(fixed.errors.length);
    for (let i = 0; i < lay.sizes[b]; i++) data.push(fixed.block[i]);
  }
  let out;
  try { out = readBits(data, v); } catch (e) { return null; }
  const perfect = gridFromData(data, v, f.level, f.mask).grid;
  return Object.assign(out, { version: v, level: f.level, mask: f.mask, size: n, grid: perfect, damage, repairs: lay.repairs, seen: g });
}

/* ---- putting it together ---- */
function transpose(g) { return g.map((row, y) => Uint8Array.from(row, (_, x) => g[x][y])); }

// How well the dotted timing lines alternate under a given map: a quick test
// of both the tilt and the size before doing any slower work.
function timingScore(img, h, n) {
  let ok = 0;
  let all = 0;
  for (const flip of [false, true]) {
    let a = 0;
    let b = 0;
    for (let i = 7; i <= n - 8; i++) {
      const [x, y] = flip ? project(h, 6.5, i + 0.5) : project(h, i + 0.5, 6.5);
      const c = sampleGrey(img, x, y);
      if (i >= 9) {
        all++;
        // b is module i-1; it should be darker than its neighbours when even.
        if (((i - 1) % 2 === 0) === (b < (a + c) / 2)) ok++;
      }
      a = b;
      b = c;
    }
  }
  return ok / all;
}
function tryTriple(img, bin, t) {
  const fall = (t.tl.unit + t.tr.unit + t.bl.unit) / 3;
  const uA = unitAlong(bin, t.tl, t.tr) || fall;
  const uB = unitAlong(bin, t.tl, t.bl) || fall;
  const uC = unitAlong(bin, t.tr, t.tl) || fall;
  const uD = unitAlong(bin, t.bl, t.tl) || fall;
  const across = Math.hypot(t.tr.x - t.tl.x, t.tr.y - t.tl.y) / ((uA + uC) / 2);
  const down = Math.hypot(t.bl.x - t.tl.x, t.bl.y - t.tl.y) / ((uB + uD) / 2);
  const near = Math.round(((across + down) / 2 - 10) / 4);
  const spread = 2 + Math.ceil(Math.max(near, 1) / 7);
  // The far corner, first as if square on, then from how much the corner
  // squares shrink with distance.
  const fourth = [[t.tr.x + t.bl.x - t.tl.x, t.tr.y + t.bl.y - t.tl.y]];
  const wR = Math.sqrt(uA / uC);
  const wB = Math.sqrt(uB / uD);
  const wF = wR + wB - 1;
  if (wF > 0.3) fourth.push([(wR * t.tr.x + wB * t.bl.x - t.tl.x) / wF, (wR * t.tr.y + wB * t.bl.y - t.tl.y) / wF]);
  const options = [];
  for (let v = Math.max(1, near - spread); v <= Math.min(40, near + spread); v++) {
    const n = v * 4 + 17;
    const base = [[3.5, 3.5, t.tl.x, t.tl.y], [n - 3.5, 3.5, t.tr.x, t.tr.y], [3.5, n - 3.5, t.bl.x, t.bl.y]];
    for (const [x, y] of fourth) {
      const h = fitPerspective(base.concat([[n - 3.5, n - 3.5, x, y]]));
      if (h) options.push({ v, h, base, timing: timingScore(img, h, n) - Math.abs(v - near) * 0.01 });
    }
  }
  options.sort((a, b) => b.timing - a.timing);
  let best = null;
  for (const o of options.slice(0, 4)) {
    if (o.timing < 0.64) break;
    const r = tryVersion(img, o);
    if (r.text != null) return r;
    if (!best || r.timing > best.timing) best = r;
  }
  return best;
}
function tryVersion(img, o) {
  const { v, h: flat, base } = o;
  const n = v * 4 + 17;
  const maps = [];
  if (v >= 2) {
    const a = n - 6.5;
    for (const reach of v > 8 ? [3, 7] : [3.5, 8]) {
      const hit = findAlignment(img, flat, a, a, reach);
      const h = fitPerspective(base.concat([[a, a, hit.x, hit.y]]));
      if (h) maps.push(h);
      if (hit.strength > 60) break;
    }
  }
  maps.push(flat);
  let timing = 0;
  for (const h0 of maps) {
    let h = h0;
    let warp = null;
    if (v >= 7) { const r = refine(img, h0, v, base); h = r.h; warp = r.warp; }
    const grey = sampleGrid(img, h, n, warp);
    if (!grey) continue;
    for (const r of [3, Math.max(5, n >> 2)]) {
      const g = decideGrid(grey, n, r);
      const agree = furnitureAgrees(g, v);
      timing = Math.max(timing, agree);
      if (agree < 0.62) continue;
      let out = decodeGrid(g);
      let mirrored = false;
      if (!out) { out = decodeGrid(transpose(g)); mirrored = !!out; }
      if (out) {
        out.mirrored = mirrored;
        out.map = h;
        out.warp = warp;
        out.timing = agree;
        return out;
      }
    }
  }
  return { timing, version: v, map: maps[0] };
}
// Bigger codes carry many alignment squares. Find them all, refit, then bend
// the grid to the leftovers, which straightens creased or curved paper.
function refine(img, h, v, base) {
  const c = alignmentCentres(v);
  const last = c.length - 1;
  const pairs = base.slice();
  const marks = [];
  for (let j = 0; j <= last; j++) for (let i = 0; i <= last; i++) {
    if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) continue;
    const hit = findAlignment(img, h, c[i] + 0.5, c[j] + 0.5, 2);
    if (hit.strength > 12) { pairs.push([c[i] + 0.5, c[j] + 0.5, hit.x, hit.y]); marks.push(hit); }
  }
  if (pairs.length < 5) return { h, warp: null };
  const fit = fitPerspective(pairs) || h;
  const back = invert(fit);
  if (!back) return { h: fit, warp: null };
  const pull = pairs.map(([mx, my, X, Y]) => { const [x, y] = project(back, X, Y); return [mx, my, x - mx, y - my]; });
  const worst = Math.max(...pull.map(p => Math.hypot(p[2], p[3])));
  if (worst < 0.12) return { h: fit, warp: null };
  const warp = (x, y) => {
    let sx = 0; let sy = 0; let sw = 0;
    for (const [mx, my, dx, dy] of pull) {
      const w = 1 / (((x - mx) ** 2 + (y - my) ** 2) ** 1.5 + 4);
      sx += dx * w; sy += dy * w; sw += w;
    }
    return [sx / sw, sy / sw];
  };
  return { h: fit, warp };
}
function invert(h) {
  const [a, b, c, d, e, f, g, i] = h;
  const A = e - f * i; const B = c * i - b; const C = b * f - c * e;
  const D = f * g - d; const E = a - c * g; const F = c * d - a * f;
  const G = d * i - e * g; const H = b * g - a * i; const I = a * e - b * d;
  if (Math.abs(I) < 1e-12) return null;
  return [A / I, B / I, C / I, D / I, E / I, F / I, G / I, H / I];
}

// The four outer corners of the code, in pixels.
function outline(r) {
  const n = r.size;
  return [[0, 0], [n, 0], [n, n], [0, n]].map(([x, y]) => project(r.map, x, y));
}
function inside(poly, x, y) {
  let hit = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

// Squares the map up with the code once its modules are known. The search for
// the small squares is content anywhere within half a module, which is plenty
// for reading but would put the edges, and so the margin, out of place. Each
// corner is nudged until the sides of the modules near it line up.
function settle(img, h, grid) {
  const n = grid.length;
  const spots = [[3.5, 3.5], [3.5, n - 3.5], [n - 3.5, 3.5], [n - 3.5, n - 3.5]];
  let to = spots.map(([x, y]) => project(h, x, y));
  for (const step of [0.5, 0.5, 0.25, 0.12, 0.06]) spots.forEach(([sx, sy], i) => {
    const left = sx < 4 ? 0 : n - 9;
    const top = sy < 4 ? 0 : n - 9;
    let dark = 0;
    for (let y = top; y < top + 9; y++) for (let x = left; x < left + 9; x++) dark += grid[y][x];
    const score = m => {
      let s = 0;
      for (let y = top; y < top + 9; y++) for (let x = left; x < left + 9; x++) for (const [dx, dy] of [[-0.4, 0], [0.4, 0], [0, -0.4], [0, 0.4]]) {
        const [a, b] = project(m, x + 0.5 + dx, y + 0.5 + dy);
        s += sampleGrey(img, a, b) * (grid[y][x] ? -1 / dark : 1 / (81 - dark));
      }
      return s;
    };
    let best = { s: score(h), h, to };
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      if (!dx && !dy) continue;
      const t = to.slice();
      t[i] = project(h, sx + dx * step, sy + dy * step);
      const m = fitPerspective(spots.map((p, k) => [p[0], p[1], t[k][0], t[k][1]]));
      const s = m ? score(m) : -Infinity;
      if (s > best.s) best = { s, h: m, to: t };
    }
    h = best.h;
    to = best.to;
  });
  return h;
}

function scanOnce(img, bin, found, spare, quick) {
  const corners = findCorners(bin).filter(c => !found.some(f => inside(f.grown, c.x, c.y)));
  const used = new Set();
  const likely = pickTriples(corners);
  const crowd = corners.length > 36 ? pickNeighbours(corners) : [];
  for (const [i, t] of likely.concat(crowd).entries()) {
    if (used.has(t.tl) || used.has(t.tr) || used.has(t.bl)) continue;
    const r = tryTriple(img, bin, t);
    if (!r) continue;
    if (r.text == null) {
      if (r.timing > 0.72 && i < likely.length) spare.push({ x: t.tl.x, y: t.tl.y, timing: r.timing, version: r.version, corners: [t.tl, t.tr, t.bl].map(c => [c.x, c.y]) });
      continue;
    }
    used.add(t.tl); used.add(t.tr); used.add(t.bl);
    if (!quick) r.map = settle(img, r.map, r.mirrored ? transpose(r.grid) : r.grid);
    r.outline = outline(r);
    const mid = project(r.map, r.size / 2, r.size / 2);
    r.grown = r.outline.map(([x, y]) => [mid[0] + (x - mid[0]) * 1.04, mid[1] + (y - mid[1]) * 1.04]);
    found.push(r);
  }
}

// Top to bottom in rows, left to right in each row. Codes share a row when
// their middles are less than half a code apart in height.
function inReadingOrder(found) {
  const key = new Map(found.map(f => {
    const mid = [0, 1].map(k => f.outline.reduce((s, p) => s + p[k], 0) / 4);
    return [f, { x: mid[0], y: mid[1], tall: Math.hypot(f.outline[3][0] - f.outline[0][0], f.outline[3][1] - f.outline[0][1]) }];
  }));
  found.sort((a, b) => key.get(a).y - key.get(b).y);
  let row = 0;
  let last = null;
  for (const f of found) {
    const k = key.get(f);
    if (last && k.y - last.y > last.tall / 2) row++;
    if (!last || k.y - last.y > last.tall / 2) last = k;
    k.row = row;
  }
  found.sort((a, b) => key.get(a).row - key.get(b).row || key.get(a).x - key.get(b).x);
}

/* Read every code in a picture. opts.quick stops at the first one.
   Returns { codes, nearly }: "nearly" is a code that was seen but not read. */
function readPicture(img, opts) {
  const o = Object.assign({ quick: false, small: true, invert: true }, opts || {});
  const longest = Math.max(img.w, img.h);
  const plans = [];
  if (longest > 1500) plans.push(1100 / longest);
  if (longest > 2600) plans.push(2200 / longest);
  if (longest <= 2600 || !o.quick) plans.push(1);
  if (longest < 700 && o.small) plans.push(2, 3);
  // Codes made of dots or separate tiles only join up when seen smaller.
  if (longest > 400) plans.push(0.5, 0.3);
  const joining = longest > 400 ? plans.length - 2 : plans.length;
  const found = [];
  const spare = [];
  const pass = (source, flip) => {
    for (const [step, scale] of plans.entries()) {
      if (step >= joining && found.length) return;
      const im = scale < 1 ? shrink(source, scale) : scale > 1 ? enlarge(source, scale) : source;
      const before = found.length;
      const local = found.map(f => ({ grown: f.grown.map(([x, y]) => [x * scale, y * scale]) }));
      const kept = local.length;
      const near = [];
      const span = Math.max(im.w, im.h);
      const tries = [() => localThreshold(im, Math.max(16, span >> 4), 0.93), () => globalThreshold(im), () => localThreshold(im, Math.max(16, span >> 6), 0.97)];
      for (const make of tries) {
        scanOnce(im, make(), local, near, o.quick);
        if (o.quick && local.length > kept) break;
      }
      for (const r of local.slice(kept)) {
        r.flipped = flip;
        r.outline = r.outline.map(([x, y]) => [x / scale, y / scale]);
        r.grown = r.grown.map(([x, y]) => [x / scale, y / scale]);
        r.map = r.map.map((m, i) => (i < 6 ? m / scale : m));
        found.push(r);
      }
      for (const s of near) spare.push({ timing: s.timing, version: s.version, corners: s.corners.map(([x, y]) => [x / scale, y / scale]) });
      if (o.quick && found.length) return;
      // A second look at another size is only worth it when nothing turned up.
      if (found.length && found.length === before && scale >= 1) return;
    }
  };
  pass(img, false);
  if (o.invert && !found.length) pass(inverted(img), true);
  const nearly = [];
  for (const s of spare.sort((a, b) => b.timing - a.timing)) {
    const mid = [0, 1].map(k => (s.corners[1][k] + s.corners[2][k]) / 2);
    if (found.some(f => inside(f.grown, mid[0], mid[1]))) continue;
    const size = Math.hypot(s.corners[1][0] - s.corners[2][0], s.corners[1][1] - s.corners[2][1]);
    if (nearly.some(q => Math.hypot(q.mid[0] - mid[0], q.mid[1] - mid[1]) < size / 2)) continue;
    nearly.push({ mid, version: s.version, corners: s.corners, timing: s.timing });
  }
  inReadingOrder(found);
  return { codes: found, nearly: nearly.slice(0, 6) };
}
