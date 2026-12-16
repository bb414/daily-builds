/* ------------------------------------------------------------------
   Drawing the code: one list of shapes, measured in modules, that the
   screen, the SVG and the PDF all share, so every copy is the same.
   ------------------------------------------------------------------ */

const PLAIN_STYLE = { ink: '#0b2e4a', paper: '#ffffff', shape: 'square', corner: 'square', quiet: 4, logo: null, logoSize: 0.22 };

// The outline of a set of cells as closed loops, so there are no hairline
// gaps between squares in print. Cells touching at a corner stay separate.
function traceCells(on, n) {
  const at = (x, y) => x >= 0 && y >= 0 && x < n && y < n && on(x, y);
  const out = new Map();
  const add = (x0, y0, x1, y1) => {
    const k = y0 * (n + 1) + x0;
    if (!out.has(k)) out.set(k, []);
    out.get(k).push([x1, y1, x1 - x0, y1 - y0]);
  };
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    if (!at(x, y)) continue;
    if (!at(x, y - 1)) add(x, y, x + 1, y);
    if (!at(x + 1, y)) add(x + 1, y, x + 1, y + 1);
    if (!at(x, y + 1)) add(x + 1, y + 1, x, y + 1);
    if (!at(x - 1, y)) add(x, y + 1, x, y);
  }
  const loops = [];
  for (const [k, edges] of out) while (edges.length) {
    const sx = k % (n + 1);
    const sy = (k - sx) / (n + 1);
    let [x, y, dx, dy] = edges.pop();
    const pts = [[sx, sy]];
    while (x !== sx || y !== sy) {
      const list = out.get(y * (n + 1) + x);
      // At a crossing turn right, which keeps diagonal neighbours apart.
      let pick = 0;
      if (list.length > 1) pick = Math.max(0, list.findIndex(e => dx * e[3] - dy * e[2] > 0));
      const e = list.splice(pick, 1)[0];
      if (e[2] !== dx || e[3] !== dy) pts.push([x, y]);
      [x, y, dx, dy] = e;
    }
    const a = pts[pts.length - 1];
    const b = pts[1];
    if (pts.length > 2 && ((a[0] === sx && b[0] === sx) || (a[1] === sy && b[1] === sy))) pts.shift();
    loops.push(pts);
  }
  return loops;
}
function loopPath(cmds, pts, r, ox, oy) {
  const n = pts.length;
  if (!r) {
    pts.forEach(([x, y], i) => cmds.push([i ? 'L' : 'M', x + ox, y + oy]));
    cmds.push(['Z']);
    return;
  }
  const k = r * 0.45;
  pts.forEach(([x, y], i) => {
    const [px, py] = pts[(i + n - 1) % n];
    const [nx, ny] = pts[(i + 1) % n];
    const ax = Math.sign(px - x); const ay = Math.sign(py - y);
    const bx = Math.sign(nx - x); const by = Math.sign(ny - y);
    cmds.push([i ? 'L' : 'M', x + ax * r + ox, y + ay * r + oy]);
    cmds.push(['C', x + ax * k + ox, y + ay * k + oy, x + bx * k + ox, y + by * k + oy, x + bx * r + ox, y + by * r + oy]);
  });
  cmds.push(['Z']);
}
function roundRect(cmds, x, y, w, h, r) {
  if (!r) { cmds.push(['M', x, y], ['L', x + w, y], ['L', x + w, y + h], ['L', x, y + h], ['Z']); return; }
  const k = r * 0.4477;
  cmds.push(['M', x + r, y], ['L', x + w - r, y], ['C', x + w - k, y, x + w, y + k, x + w, y + r],
    ['L', x + w, y + h - r], ['C', x + w, y + h - k, x + w - k, y + h, x + w - r, y + h],
    ['L', x + r, y + h], ['C', x + k, y + h, x, y + h - k, x, y + h - r],
    ['L', x, y + r], ['C', x, y + k, x + k, y, x + r, y], ['Z']);
}

// The patch of modules a logo sits on: an odd number, centred, clear of the
// corner squares.
function logoPatch(code, share) {
  const n = code.size;
  let k = Math.round(n * share);
  if (k % 2 === 0) k++;
  k = Math.max(3, Math.min(k, n - 18 > 3 ? n - 18 : 3));
  const at = (n - k) / 2;
  return { x: at, y: at, w: k, h: k };
}
function inPatch(p, x, y) { return !!p && x >= p.x && y >= p.y && x < p.x + p.w && y < p.y + p.h; }

/* shapes: [{ fill, cmds }], in modules, with the quiet margin included. */
function drawCode(code, style, lost) {
  const s = Object.assign({}, PLAIN_STYLE, style || {});
  const n = code.size;
  const q = s.quiet;
  const g = code.grid;
  const patch = s.logo ? logoPatch(code, s.logoSize) : null;
  const gone = (x, y) => inPatch(patch, x, y) || (lost && lost.has(y * n + x));
  const isCorner = (x, y) => (x < 7 && y < 7) || (x >= n - 7 && y < 7) || (x < 7 && y >= n - 7);
  const special = s.corner !== 'square';
  const cmds = [];
  const want = (x, y) => g[y][x] === 1 && !gone(x, y) && !(special && isCorner(x, y));
  if (s.shape === 'dot' || s.shape === 'tile') {
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      if (!want(x, y)) continue;
      if (isCorner(x, y)) continue;
      if (s.shape === 'tile') roundRect(cmds, x + q + 0.06, y + q + 0.06, 0.88, 0.88, 0.14);
      else roundRect(cmds, x + q + 0.06, y + q + 0.06, 0.88, 0.88, 0.44);
    }
    for (const loop of traceCells((x, y) => want(x, y) && isCorner(x, y), n)) loopPath(cmds, loop, 0, q, q);
  } else for (const loop of traceCells(want, n)) loopPath(cmds, loop, s.shape === 'soft' ? 0.36 : 0, q, q);
  if (special) for (const [cx, cy] of [[0, 0], [n - 7, 0], [0, n - 7]]) {
    const [a, b, c] = s.corner === 'round' ? [3.5, 2.5, 1.5] : [2, 1.3, 0.8];
    roundRect(cmds, cx + q, cy + q, 7, 7, a);
    roundRect(cmds, cx + q + 1, cy + q + 1, 5, 5, b);
    roundRect(cmds, cx + q + 2, cy + q + 2, 3, 3, c);
  }
  return {
    span: n + 2 * q, modules: n, quiet: q, paper: s.paper, shapes: [{ fill: s.ink, cmds }],
    logo: patch ? { src: s.logo, ratio: s.logoRatio || 1, x: patch.x + q + 0.4, y: patch.y + q + 0.4, w: patch.w - 0.8, h: patch.h - 0.8 } : null
  };
}
function fitInside(box, ratio) {
  const w = ratio >= box.w / box.h ? box.w : box.h * ratio;
  const h = w / ratio;
  return { x: box.x + (box.w - w) / 2, y: box.y + (box.h - h) / 2, w, h };
}
function short(v) { return String(Math.round(v * 1000) / 1000); }
function pathData(cmds) { return cmds.map(c => c[0] + c.slice(1).map(short).join(' ')).join(''); }
function escapeXml(s) { return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

/* A stand-alone SVG. mm is the printed width of the code itself, edge of one
   corner square to edge of the next, not counting the margin. */
function codeSvg(drawing, opts) {
  const o = opts || {};
  const d = drawing;
  const size = o.mm ? short(o.mm / d.modules * d.span) + 'mm' : null;
  const l = d.logo && fitInside(d.logo, d.logo.ratio);
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + d.span + ' ' + d.span + '"' + (size ? ' width="' + size + '" height="' + size + '"' : '') + '>' +
    (o.title ? '<title>' + escapeXml(o.title) + '</title>' : '') +
    (d.paper === 'none' ? '' : '<rect width="' + d.span + '" height="' + d.span + '" fill="' + d.paper + '"/>') +
    d.shapes.map(s => '<path fill="' + s.fill + '" fill-rule="evenodd" d="' + pathData(s.cmds) + '"/>').join('') +
    (l ? '<image x="' + short(l.x) + '" y="' + short(l.y) + '" width="' + short(l.w) + '" height="' + short(l.h) + '" href="' + escapeXml(o.logoSrc || d.logo.src) + '"/>' : '') + '</svg>';
}

/* ---- how much of the repair allowance something uses ---- */
// lost: a Set of y*n+x modules that can no longer be seen. Each is counted
// as it would be read: light, as bare paper is.
function damageOf(code, lost) {
  const n = code.size;
  const lay = blockLayout(code.version, code.level);
  const path = dataPath(code.version);
  const wrong = new Set();
  for (let i = 0; i < lay.owner.length * 8; i++) if (lost.has(path[i])) {
    const x = path[i] % n;
    if (code.grid[(path[i] - x) / n][x]) wrong.add(i >> 3);
  }
  const per = new Array(lay.blocks).fill(0);
  for (const w of wrong) per[lay.owner[w][0]]++;
  const worst = Math.max(...per);
  return { per, worst, repairs: lay.repairs, ok: worst <= lay.repairs, share: worst / lay.repairs };
}
function patchModules(code, patch) {
  const out = new Set();
  for (let y = patch.y; y < patch.y + patch.h; y++) for (let x = patch.x; x < patch.x + patch.w; x++) out.add(y * code.size + x);
  return out;
}
// The largest logo that leaves at least half the repair allowance spare.
function bestLogoShare(code) {
  let best = 0;
  for (let k = 3; k <= code.size - 18 && k / code.size <= 0.34; k += 2) {
    const d = damageOf(code, patchModules(code, logoPatch(code, k / code.size)));
    if (d.share <= 0.5) best = k / code.size;
  }
  return best;
}

/* ---- colours ---- */
function rgbOf(hex) {
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(hex || '');
  if (!m) return [255, 255, 255];
  const h = m[1].length === 3 ? m[1].replace(/./g, c => c + c) : m[1];
  return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16));
}
function reflectance(v) { const c = v / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }
function lightOf(hex) { const [r, g, b] = rgbOf(hex); return 0.2126 * reflectance(r) + 0.7152 * reflectance(g) + 0.0722 * reflectance(b); }
// Contrast as scanners grade it: how much more light comes off the light
// parts than the dark ones. 0.7 and over is excellent, under 0.4 is risky.
function judgeColours(ink, paper) {
  const a = lightOf(ink);
  const b = lightOf(paper === 'none' ? '#ffffff' : paper);
  const gap = b - a;
  if (gap < -0.2) return { gap, grade: 'flipped', say: 'This is a light code on a dark background. Most phones cope, but some scanners and older apps do not. Dark on light is safer.' };
  if (gap < 0.2) return { gap, grade: 'stop', say: 'These two colours are too alike for a camera to tell apart.' };
  if (gap < 0.4) return { gap, grade: 'weak', say: 'This contrast is weak. It may read on screen but fail on paper or in dim light.' };
  return { gap, grade: gap >= 0.7 ? 'strong' : 'fair', say: '' };
}
