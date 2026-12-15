// Looking at a page without drawing it: which pictures it shows and how large they end up, whether
// there is any writing, which way the writing runs, and whether the page is blank.

const Mat = {
  id: [1, 0, 0, 1, 0, 0],
  mul: (m, n) => [                                        // m first, then n
    m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
    m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
    m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]],
  at: (m, x, y) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]],
  box: (m, b) => {
    const p = [Mat.at(m, b[0], b[1]), Mat.at(m, b[2], b[1]), Mat.at(m, b[0], b[3]), Mat.at(m, b[2], b[3])];
    const xs = p.map((q) => q[0]), ys = p.map((q) => q[1]);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  },
};

const Look = (() => {
  const reach = (out, b) => {                             // the box everything on the page falls inside
    const e = out.extent;
    out.extent = e ? [Math.min(e[0], b[0]), Math.min(e[1], b[1]), Math.max(e[2], b[2]), Math.max(e[3], b[3])] : b;
  };
  const numbers = (a, n) => a.length >= n && a.slice(-n).every(isNum);

  function walk(doc, data, resources, ctm, out, depth) {
    const lx = new Lexer(data), res = (kind, name) => {
      const d = doc.get(resources.get(kind));
      return d instanceof Map ? d.get(name) : undefined;
    };
    const stack = [], spaces = doc.get(resources.get('ColorSpace'));
    let args = [], white = false, tm = Mat.id, tlm = Mat.id, hidden = false, size = 0, space = 'grey', path = null;
    // What kind of colours `sc` and `scn` are choosing from: plain ones, inks by name, or something else.
    const spaceOf = (v, depth = 0) => {
      v = doc.get(v);
      if (v instanceof Name) return { DeviceGray: 'grey', G: 'grey', CalGray: 'grey', DeviceRGB: 'rgb', RGB: 'rgb', DeviceCMYK: 'cmyk', CMYK: 'cmyk' }[v.name] || (spaces instanceof Map && spaces.has(v.name) && depth < 3 ? spaceOf(spaces.get(v.name), depth + 1) : 'other');
      const kind = Array.isArray(v) ? doc.get(v[0]) : null, name = kind instanceof Name ? kind.name : '';
      if (name === 'ICCBased') { const s = doc.get(v[1]); return { 1: 'grey', 3: 'rgb', 4: 'cmyk' }[s instanceof Stream ? doc.get(s.dict.get('N')) : 0] || 'other'; }
      if (name === 'CalRGB' || name === 'CalGray') return name === 'CalRGB' ? 'rgb' : 'grey';
      if (name === 'Separation') { const ink = doc.get(v[1]); return ink instanceof Name && /^(?:Black|All|None)$/.test(ink.name) ? 'black-ink' : 'ink'; }
      return name === 'DeviceN' ? 'ink' : 'other';
    };
    const tinted = (kind, n) => (kind === 'rgb' ? n.length > 2 && Math.max(...n) - Math.min(...n) > 0.03 : kind === 'cmyk' ? n.length > 3 && Math.max(...n.slice(0, 3)) - Math.min(...n.slice(0, 3)) > 0.03 : kind === 'ink' ? n.some((v) => v > 0) : kind === 'other');
    const touch = (x, y) => { const [a, b] = Mat.at(ctm, x, y); path = path ? [Math.min(path[0], a), Math.min(path[1], b), Math.max(path[2], a), Math.max(path[3], b)] : [a, b, a, b]; };
    const painted = () => { out.paints++; if (path) reach(out, path); };
    for (;;) {
      const t = lx.next(false);
      if (t === undefined) break;
      if (!(t instanceof Op)) { args.push(t); if (args.length > 400) args.shift(); continue; }
      const op = t.op;
      if (op === 'q') stack.push([ctm, white, space]);
      else if (op === 'Q') { if (stack.length) [ctm, white, space] = stack.pop(); }
      else if (op === 'm' || op === 'l') { if (numbers(args, 2)) touch(...args.slice(-2)); }
      else if (op === 'c' || op === 'v' || op === 'y') { for (let k = 0; k + 1 < args.length; k += 2) if (isNum(args[k]) && isNum(args[k + 1])) touch(args[k], args[k + 1]); }
      else if (op === 're') { if (numbers(args, 4)) { const [x, y, w, h] = args.slice(-4); touch(x, y); touch(x + w, y + h); } }
      else if (op === 'Tf') size = isNum(args[args.length - 1]) ? args[args.length - 1] : size;
      else if (op === 'cm') { if (numbers(args, 6)) ctm = Mat.mul(args.slice(-6), ctm); }
      else if (op === 'BT') { tm = Mat.id; tlm = Mat.id; }
      else if (op === 'Tm') { if (numbers(args, 6)) { tm = args.slice(-6); tlm = tm; } }
      else if (op === 'Tr') hidden = args[args.length - 1] === 3;
      else if (op === 'Td' || op === 'TD') { if (numbers(args, 2)) { tlm = Mat.mul([1, 0, 0, 1, ...args.slice(-2)], tlm); tm = tlm; } }
      else if (op === 'Tj' || op === 'TJ' || op === "'" || op === '"') {
        const a = args[args.length - 1];
        const n = a instanceof Str ? a.s.trim().length : Array.isArray(a) ? a.reduce((s, x) => s + (x instanceof Str ? x.s.trim().length : 0), 0) : 0;
        if (n) {
          const m = Mat.mul(tm, ctm), turn = ((Math.round(Math.atan2(m[1], m[0]) / (Math.PI / 2)) * 90) + 360) % 360;
          out.angles[turn] = (out.angles[turn] || 0) + n;
          if (hidden) out.hiddenText += n; else { out.text += n; const [tx, ty] = Mat.at(m, 0, size * 0.75); reach(out, [Math.min(m[4], tx), Math.min(m[5], ty), Math.max(m[4], tx), Math.max(m[5], ty)]); }
        }
      } else if (op === 'cs' || op === 'CS') { if (op === 'cs') { space = spaceOf(args[args.length - 1]); white = false; } else out.line = spaceOf(args[args.length - 1]); }
      else if (op === 'g' || op === 'rg' || op === 'k' || op === 'sc' || op === 'scn') {
        const n = args.filter(isNum), kind = { g: 'grey', rg: 'rgb', k: 'cmyk' }[op] || space;
        if (op.length < 3 && op !== 'sc') space = kind;
        white = n.length > 0 && (kind === 'grey' || kind === 'rgb' ? n.every((v) => v >= 0.99) : kind !== 'other' && n.every((v) => v === 0));
        if (tinted(kind, n)) out.colour = true;
      } else if (op === 'G' || op === 'RG' || op === 'K' || op === 'SC' || op === 'SCN') { if (tinted({ G: 'grey', RG: 'rgb', K: 'cmyk' }[op] || out.line || 'grey', args.filter(isNum))) out.colour = true; }
      else if (op === 'f' || op === 'F' || op === 'f*') { if (!white) painted(); path = null; }
      else if (op === 'S' || op === 's' || op === 'B' || op === 'B*' || op === 'b' || op === 'b*') { painted(); path = null; } else if (op === 'n') path = null;
      else if (op === 'sh') { out.paints++; out.colour = true; }
      else if (op === 'BI') {
        skipInline(lx);
        out.paints++; out.inline++; out.colour = true;
        reach(out, Mat.box(ctm, [0, 0, 1, 1]));
      } else if (op === 'Do' && args[args.length - 1] instanceof Name) {
        const ref = res('XObject', args[args.length - 1].name), x = doc.get(ref);
        if (x instanceof Stream) {
          const sub = doc.get(x.dict.get('Subtype'));
          if (isName(sub, 'Image')) {
            const w = Math.hypot(ctm[0], ctm[1]), h = Math.hypot(ctm[2], ctm[3]);
            out.images.push({ num: ref instanceof Ref ? ref.num : -1, stream: x, w, h, ctm });
            reach(out, Mat.box(ctm, [0, 0, 1, 1]));
          } else if (isName(sub, 'Form') && depth < 10) {
            const m = doc.get(x.dict.get('Matrix')), r = doc.get(x.dict.get('Resources'));
            walk(doc, doc.decode(x), r instanceof Map ? r : resources, Array.isArray(m) && numbers(m, 6) ? Mat.mul(m, ctm) : ctm, out, depth + 1);
          }
        }
      }
      args = [];
    }
  }

  function skipInline(lx) {                               // BI ... ID <bytes> EI
    for (;;) {
      const t = lx.next(false);
      if (t === undefined) return;
      if (t instanceof Op && t.op === 'ID') break;
    }
    const { b } = lx;
    for (let p = lx.p + 1; p < lx.end - 1; p++) {
      if (b[p] === 69 && b[p + 1] === 73 && WS[b[p - 1]] && (p + 2 >= lx.end || WS[b[p + 2]])) { lx.p = p + 2; return; }
    }
    lx.p = lx.end;
  }

  // How many times a page saves its state without putting it back.
  function unclosed(data) {
    const lx = new Lexer(data);
    let n = 0;
    for (let t = lx.next(false); t !== undefined; t = lx.next(false)) { if (!(t instanceof Op)) continue; if (t.op === 'q') n++; else if (t.op === 'Q') n = Math.max(0, n - 1); else if (t.op === 'BI') skipInline(lx); }
    return n;
  }

  function page(doc, pg) {
    const out = { images: [], text: 0, hiddenText: 0, paints: 0, inline: 0, angles: {}, extent: null, huge: false, colour: false };
    const data = doc.contents(pg);
    if (data.length > 24e6) { out.huge = true; out.paints = 1; return out; }
    try { walk(doc, data, pg.resources, Mat.id, out, 0); } catch (e) { out.paints++; out.broken = true; }
    for (const im of out.images) {
      const w = doc.get(im.stream.dict.get('Width') || im.stream.dict.get('W')) || 1, h = doc.get(im.stream.dict.get('Height') || im.stream.dict.get('H')) || 1;
      im.pw = w; im.ph = h;
      im.dpi = Math.max(w / Math.max(im.w, 0.1), h / Math.max(im.h, 0.1)) * 72 / pg.unit;
      im.cover = (im.w * im.h) / ((pg.box[2] - pg.box[0]) * (pg.box[3] - pg.box[1]));
    }
    return out;
  }

  // Clear space between the paper's edge and whatever is printed: top, right, bottom, left as read.
  function clear(look, pg) {
    const b = pg.box, e = look.extent;
    if (!e) return look.paints ? [0, 0, 0, 0] : [b[3] - b[1], b[2] - b[0], b[3] - b[1], b[2] - b[0]].map((v) => Math.round(v / 2));
    const gap = [b[3] - e[3], b[2] - e[2], e[1] - b[1], e[0] - b[0]].map((v) => Math.max(0, Math.round(v)));
    const k = pg.rotate / 90;
    return gap.map((_, i) => Math.round(gap[(i - k + 4) % 4] * pg.unit));
  }

  // How far the writing on a page must be turned (clockwise, as the reader sees it) to stand upright.
  function textTurn(look, rotate) {
    let best = 0, most = 0, total = 0;
    for (const [a, n] of Object.entries(look.angles)) { total += n; if (n > most) { most = n; best = Number(a); } }
    if (total < 40 || most / total < 0.8) return 0;
    return ((best - rotate) % 360 + 360) % 360;
  }

  // ---- scans: plain arithmetic on a small greyscale copy -------------------------------------

  // Average a greyscale or RGB picture down to at most `side` pixels on its long edge.
  function shrinkGrey(img, side = 480) {
    const k = Math.max(1, Math.max(img.w, img.h) / side);
    const w = Math.max(1, Math.round(img.w / k)), h = Math.max(1, Math.round(img.h / k)), out = new Float32Array(w * h);
    const { data, n } = img;
    for (let y = 0; y < h; y++) {
      const y0 = Math.floor(y * img.h / h), y1 = Math.max(y0 + 1, Math.floor((y + 1) * img.h / h));
      for (let x = 0; x < w; x++) {
        const x0 = Math.floor(x * img.w / w), x1 = Math.max(x0 + 1, Math.floor((x + 1) * img.w / w));
        let s = 0;
        for (let yy = y0; yy < y1; yy++) for (let xx = x0, p = (yy * img.w + x0) * n; xx < x1; xx++, p += n) s += n === 1 ? data[p] : data[p] * 0.299 + data[p + 1] * 0.587 + data[p + 2] * 0.114;
        out[y * w + x] = s / ((y1 - y0) * (x1 - x0));
      }
    }
    return { w, h, data: out };
  }

  // Ink: pixels clearly darker than the paper around them. The outer edge is ignored, because
  // scanner lids and punched holes leave shadows there.
  function ink(grey) {
    const { w, h, data } = grey, mark = new Uint8Array(w * h);
    const cell = 24, gw = Math.ceil(w / cell), gh = Math.ceil(h / cell), paper = new Float32Array(gw * gh);
    for (let gy = 0; gy < gh; gy++) for (let gx = 0; gx < gw; gx++) {
      const hist = new Uint32Array(256);
      let count = 0;
      for (let y = gy * cell; y < Math.min(h, (gy + 1) * cell); y++) for (let x = gx * cell; x < Math.min(w, (gx + 1) * cell); x++) { hist[Math.min(255, data[y * w + x] | 0)]++; count++; }
      let acc = 0, v = 255;
      for (; v > 0; v--) { acc += hist[v]; if (acc >= count * 0.35) break; }
      paper[gy * gw + gx] = v;
    }
    const mx = Math.round(w * 0.05), my = Math.round(h * 0.05);
    let total = 0;
    for (let y = my; y < h - my; y++) for (let x = mx; x < w - mx; x++) {
      const p = paper[Math.floor(y / cell) * gw + Math.floor(x / cell)];
      if (data[y * w + x] < p - 28) { mark[y * w + x] = 1; total++; }
    }
    // The box nearly all the ink falls in, as fractions, with a little room to breathe.
    const rows = new Uint32Array(h), cols = new Uint32Array(w);
    for (let y = my; y < h - my; y++) for (let x = mx; x < w - mx; x++) if (mark[y * w + x]) { rows[y]++; cols[x]++; }
    const span = (a) => { let s = 0, from = 0, to = a.length - 1; for (; from < to && s + a[from] <= total * 0.002; from++) s += a[from]; for (s = 0; to > from && s + a[to] <= total * 0.002; to--) s += a[to]; return [from, to + 1]; };
    const [x0, x1] = span(cols), [y0, y1] = span(rows), pad = 0.03;
    const box = total > 40 ? [x0 / w - pad, y0 / h - pad, x1 / w + pad, y1 / h + pad].map((v) => Core.round(Math.max(0, Math.min(1, v)), 3)) : null;
    return { mark, total, share: total / Math.max(1, (w - 2 * mx) * (h - 2 * my)), mx, my, box, cols };
  }

  // Two book pages scanned side by side: a landscape sheet with writing left and right and, between
  // them, a gutter that is either clean paper or one solid shadow from top to bottom.
  function isSpread({ w, h }, { cols, total, share }) {
    if (w < h * 1.2 || w > h * 1.75 || share < 0.01) return false;
    const from = Math.round(w * 0.4), to = Math.round(w * 0.6);
    let run = 0, best = 0, mid = 0, dark = 0;
    for (let x = from; x < to; x++) {
      const solid = cols[x] > h * 0.6;
      if (solid) dark += cols[x];
      if (solid || cols[x] < h * 0.012) { run++; if (run > best) { best = run; mid = x - run / 2; } } else run = 0;
    }
    if (best < w * 0.02) return false;
    let left = 0, right = 0;
    for (let x = 0; x < w; x++) if (cols[x] <= h * 0.6) { if (x < mid) left += cols[x]; else right += cols[x]; }
    return left > (total - dark) * 0.3 && right > (total - dark) * 0.3;
  }

  // A blank page still has paper grain, so ask for a little real ink before calling it used.
  const isBlankInk = (i) => i.share < 0.0006;

  // Lines of writing make the row totals jump up and down; turned pages do the same by column.
  // The straight left edge of writing then says which way is up.
  function scanTurn(grey, found) {
    const { w, h } = grey, { mark, mx, my, share } = found;
    if (share < 0.004 || share > 0.45) return { turn: 0, sure: false };
    const rows = new Float32Array(h), cols = new Float32Array(w);
    for (let y = my; y < h - my; y++) for (let x = mx; x < w - mx; x++) if (mark[y * w + x]) { rows[y]++; cols[x]++; }
    const jump = (a, from, to, span) => {
      let s = 0, t = 0;
      for (let i = from + 1; i < to; i++) { const d = (a[i] - a[i - 1]) / span; s += d * d; t += a[i] / span; }
      return t ? s / t : 0;
    };
    const r = jump(rows, my, h - my, w), c = jump(cols, mx, w - mx, h);
    if (c < r * 1.8) return { turn: 0, sure: r > c * 1.3 };
    // Sideways. Read the columns as lines: how ragged is each end?
    const ends = [[], []];
    for (let x = mx; x < w - mx; x++) {
      if (cols[x] < h * 0.02) continue;
      let a = -1, b = -1;
      for (let y = my; y < h - my; y++) if (mark[y * w + x]) { if (a < 0) a = y; b = y; }
      ends[0].push(a); ends[1].push(h - 1 - b);
    }
    const ragged = (a) => { const s = a.slice().sort((x, y) => x - y), lo = s[Math.floor(s.length * 0.1)]; return a.reduce((t, v) => t + Math.min(60, Math.abs(v - lo)), 0) / Math.max(1, a.length); };
    const top = ragged(ends[0]), bottom = ragged(ends[1]);
    // Straight edge at the top: lines run downwards, so the page needs turning anticlockwise (270).
    return { turn: top < bottom ? 270 : 90, sure: Math.abs(top - bottom) > 3 };
  }

  return { page, unclosed, clear, textTurn, shrinkGrey, ink, isBlankInk, isSpread, scanTurn };
})();
