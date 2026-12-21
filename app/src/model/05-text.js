/* ---------------------------------------------------------------------------
   Running a page's drawing instructions to find where every letter lands, the
   way a PDF viewer would place it, then gathering letters into words and words
   into lines. Pictures are noted too, so a scanned page can be recognised.
   Positions are in points from the top left of the page as it is shown, after
   any page turn.
--------------------------------------------------------------------------- */

function mul(m, n) {
  return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
    m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
    m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]];
}
function apply(m, x, y) { return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }

/* Reads one operand or operator from a content stream with no look-ahead,
   so the binary data of inline pictures is never read as tokens. */
function contentObj(lx, t) {
  if (t === '[') {
    const arr = [];
    for (;;) {
      const u = lx.next();
      if (u === undefined || u === ']') break;
      arr.push(contentObj(lx, u));
    }
    return arr;
  }
  if (t === '<<') {
    const d = Object.create(null);
    for (;;) {
      const k = lx.next();
      if (k === undefined || k === '>>') break;
      if (k instanceof PName) d[k.name] = contentObj(lx, lx.next());
    }
    return d;
  }
  if (t instanceof POp) {
    if (t.op === 'true') return true;
    if (t.op === 'false') return false;
    if (t.op === 'null') return null;
  }
  return t;
}

/* Skips an inline picture's data after ID; returns the position after EI. */
function skipInlineImage(b, pos, end, dict) {
  if (WS[b[pos]]) pos++;
  const len = num(dict.L, num(dict.Length, -1));
  if (len > 0 && pos + len <= end) {
    let p = pos + len;
    while (p < end && WS[b[p]]) p++;
    if (b[p] === 69 && b[p + 1] === 73) return p + 2;
  }
  for (let p = pos; p + 1 < end; p++) {
    if (b[p] === 69 && b[p + 1] === 73 && (p === pos || WS[b[p - 1]]) && (p + 2 >= end || WS[b[p + 2]] || DELIM[b[p + 2]])) return p + 2;
  }
  return end;
}

/* Maps user space to the shown page: points from the top left. */
function pageTransform(page) {
  const [x0, y0, x1, y1] = page.box;
  const W = x1 - x0, H = y1 - y0;
  switch (page.rotate) {
    case 90: return { w: H, h: W, m: [0, 1, 1, 0, -y0, -x0] };
    case 180: return { w: W, h: H, m: [-1, 0, 0, 1, x1, -y0] };
    case 270: return { w: H, h: W, m: [0, -1, -1, 0, y1, x1] };
    default: return { w: W, h: H, m: [1, 0, 0, -1, -x0, y1] };
  }
}
CF.pageTransform = pageTransform;

/* Runs a page and returns its glyphs and pictures. */
CF.readPage = function (doc, page) {
  const pt = pageTransform(page);
  const out = { glyphs: [], images: [], width: pt.w, height: pt.h, notes: [], unknownGlyphs: 0, fontFileGlyphs: 0, rotatedGlyphs: 0, complete: true, forms: 0 };
  const content = doc.pageContent(page);
  if (!content.complete || content.missing) out.complete = false;
  const fontCache = new Map();
  const getFont = function (resources, name) {
    const fonts = doc.r(resources && resources.Font) || {};
    const ref = fonts[name];
    const key = ref instanceof PRef ? 'r' + ref.num : null;
    if (key && fontCache.has(key)) return fontCache.get(key);
    let f;
    try { f = ref ? CF.loadFont(doc, ref) : CF.fallbackFont(); } catch (e) { f = CF.fallbackFont(); }
    if (key) fontCache.set(key, f);
    return f;
  };
  const self = { doc, out, getFont, pm: pt.m, depth: 0, budget: 4000000 };
  runContent(self, content.data, page.Resources, [1, 0, 0, 1, 0, 0]);
  return out;
};

function runContent(ctx, data, resources, ctm0) {
  if (ctx.depth > 12) return;
  const lx = new Lexer(data);
  const b = data;
  let gs = { ctm: ctm0.slice(), font: null, fs: 0, Tc: 0, Tw: 0, Th: 1, TL: 0, Ts: 0, Tr: 0 };
  const stack = [];
  let Tm = [1, 0, 0, 1, 0, 0], Tlm = [1, 0, 0, 1, 0, 0];
  let ops = [];
  const doc = ctx.doc;
  const showText = function (str) {
    if (!gs.font || !(str instanceof PStr)) return;
    const glyphs = gs.font.decode(str.bytes);
    const fs = gs.fs, Th = gs.Th;
    for (const g of glyphs) {
      const M = mul(Tm, gs.ctm);
      const tx = ((g.w / 1000) * fs + gs.Tc + (g.space ? gs.Tw : 0)) * Th;
      const trm = mul([fs * Th, 0, 0, fs, 0, gs.Ts], M);
      const s = apply(ctx.pm, trm[4], trm[5]);
      const e0 = apply(M, tx, gs.Ts);
      const e = apply(ctx.pm, e0[0], e0[1]);
      const up = apply(ctx.pm, trm[2] + trm[4], trm[3] + trm[5]);
      const size = Math.hypot(up[0] - s[0], up[1] - s[1]);
      const dx = e[0] - s[0], dy = e[1] - s[1];
      let dir = 'h';
      if (Math.abs(dx) + Math.abs(dy) > 1e-6) {
        if (!(dx > 0 && Math.abs(dy) <= 0.15 * Math.abs(dx))) dir = 'r';
      } else {
        const vx = trm[0], vy = trm[1];
        const a = apply(ctx.pm, vx + trm[4], vy + trm[5]);
        const ddx = a[0] - s[0], ddy = a[1] - s[1];
        if (!(ddx > 0 && Math.abs(ddy) <= 0.15 * Math.abs(ddx))) dir = 'r';
      }
      Tm = [Tm[0], Tm[1], Tm[2], Tm[3], Tm[4] + tx * Tm[0], Tm[5] + tx * Tm[1]];
      if (ctx.out.glyphs.length > 400000) continue;
      if (g.uni === null) ctx.out.unknownGlyphs++;
      else if (gs.font.fromFontFile) ctx.out.fontFileGlyphs++;
      if (dir !== 'h') { ctx.out.rotatedGlyphs++; continue; }
      if (size < 0.5) continue;
      ctx.out.glyphs.push({
        c: g.uni === null ? '\ufffd' : g.uni, x0: s[0], x1: e[0], y: s[1], size,
        bold: gs.font.bold || gs.Tr === 2, hidden: gs.Tr === 3 || gs.Tr === 7
      });
    }
  };
  const paintImage = function (m) {
    const corners = [apply(m, 0, 0), apply(m, 1, 0), apply(m, 0, 1), apply(m, 1, 1)].map(function (p) { return apply(ctx.pm, p[0], p[1]); });
    const xs = corners.map(function (p) { return p[0]; }), ys = corners.map(function (p) { return p[1]; });
    ctx.out.images.push({ x0: Math.min.apply(null, xs), x1: Math.max.apply(null, xs), y0: Math.min.apply(null, ys), y1: Math.max.apply(null, ys) });
  };
  for (;;) {
    if (--ctx.budget < 0) { ctx.out.notes.push('stopped early: too many drawing steps'); break; }
    const t = lx.next();
    if (t === undefined) break;
    if (!(t instanceof POp)) { ops.push(contentObj(lx, t)); if (ops.length > 64) ops.shift(); continue; }
    const op = t.op;
    const a = ops;
    ops = [];
    switch (op) {
      case 'q': stack.push(Object.assign({}, gs, { ctm: gs.ctm.slice() })); if (stack.length > 256) stack.shift(); break;
      case 'Q': if (stack.length) gs = stack.pop(); break;
      case 'cm':
        if (a.length >= 6) gs.ctm = mul(a.slice(-6).map(function (v) { return num(v, 0); }), gs.ctm);
        break;
      case 'BT': Tm = [1, 0, 0, 1, 0, 0]; Tlm = [1, 0, 0, 1, 0, 0]; break;
      case 'ET': break;
      case 'Tf':
        if (a.length >= 2 && a[a.length - 2] instanceof PName) {
          gs.font = ctx.getFont(resources, a[a.length - 2].name);
          gs.fs = num(a[a.length - 1], 0);
        }
        break;
      case 'Tc': gs.Tc = num(a[a.length - 1], 0); break;
      case 'Tw': gs.Tw = num(a[a.length - 1], 0); break;
      case 'Tz': gs.Th = num(a[a.length - 1], 100) / 100; break;
      case 'TL': gs.TL = num(a[a.length - 1], 0); break;
      case 'Ts': gs.Ts = num(a[a.length - 1], 0); break;
      case 'Tr': gs.Tr = num(a[a.length - 1], 0); break;
      case 'Td':
      case 'TD': {
        const tx = num(a[a.length - 2], 0), ty = num(a[a.length - 1], 0);
        if (op === 'TD') gs.TL = -ty;
        Tlm = mul([1, 0, 0, 1, tx, ty], Tlm);
        Tm = Tlm.slice();
        break;
      }
      case 'Tm':
        if (a.length >= 6) { Tlm = a.slice(-6).map(function (v) { return num(v, 0); }); Tm = Tlm.slice(); }
        break;
      case 'T*': Tlm = mul([1, 0, 0, 1, 0, -gs.TL], Tlm); Tm = Tlm.slice(); break;
      case 'Tj': showText(a[a.length - 1]); break;
      case "'":
        Tlm = mul([1, 0, 0, 1, 0, -gs.TL], Tlm); Tm = Tlm.slice();
        showText(a[a.length - 1]);
        break;
      case '"':
        gs.Tw = num(a[0], gs.Tw); gs.Tc = num(a[1], gs.Tc);
        Tlm = mul([1, 0, 0, 1, 0, -gs.TL], Tlm); Tm = Tlm.slice();
        showText(a[a.length - 1]);
        break;
      case 'TJ': {
        const arr = a[a.length - 1];
        if (!Array.isArray(arr)) break;
        for (const item of arr) {
          if (item instanceof PStr) showText(item);
          else if (typeof item === 'number') {
            const tx = -(item / 1000) * gs.fs * gs.Th;
            Tm = [Tm[0], Tm[1], Tm[2], Tm[3], Tm[4] + tx * Tm[0], Tm[5] + tx * Tm[1]];
          }
        }
        break;
      }
      case 'gs': {
        const eg = doc.r((doc.r(resources && resources.ExtGState) || {})[a[a.length - 1] && a[a.length - 1].name]);
        if (eg && Array.isArray(eg.Font)) {
          const fr = eg.Font;
          try { gs.font = CF.loadFont(doc, fr[0]); gs.fs = num(fr[1], gs.fs); } catch (e) { /* keep */ }
        }
        break;
      }
      case 'Do': {
        const name = a[a.length - 1];
        if (!(name instanceof PName)) break;
        const xo = doc.r((doc.r(resources && resources.XObject) || {})[name.name]);
        if (!(xo instanceof PStream)) break;
        const st = xo.dict.Subtype instanceof PName ? xo.dict.Subtype.name : '';
        if (st === 'Image') paintImage(gs.ctm);
        else if (st === 'Form') {
          let fm = doc.r(xo.dict.Matrix);
          fm = Array.isArray(fm) && fm.length === 6 ? fm.map(function (v) { return num(doc.r(v), 0); }) : [1, 0, 0, 1, 0, 0];
          const res = doc.r(xo.dict.Resources) || resources;
          const dec = doc.decodeStream(xo);
          ctx.out.forms++;
          ctx.depth++;
          runContent(ctx, dec.data, res, mul(fm, gs.ctm));
          ctx.depth--;
        }
        break;
      }
      case 'BI': {
        const d = Object.create(null);
        for (;;) {
          const k = lx.next();
          if (k === undefined) break;
          if (k instanceof POp && k.op === 'ID') break;
          if (k instanceof PName) d[k.name] = contentObj(lx, lx.next());
        }
        lx.pos = skipInlineImage(b, lx.pos, lx.end, d);
        paintImage(gs.ctm);
        break;
      }
      default: break;
    }
  }
}

/* Groups glyphs into lines of words. Each word: { text, x0, x1, y, size,
   bold, hidden }; each line: { y, size, words, text }. */
CF.buildLines = function (glyphs) {
  const gl = glyphs.slice().sort(function (p, q) { return p.y - q.y || p.x0 - q.x0; });
  const lines = [];
  let cur = null;
  for (const g of gl) {
    const tol = Math.max(1, 0.35 * g.size);
    if (cur && Math.abs(g.y - cur.y) <= tol) cur.glyphs.push(g);
    else { cur = { y: g.y, glyphs: [g] }; lines.push(cur); }
  }
  const out = [];
  for (const ln of lines) {
    const gs = ln.glyphs.sort(function (p, q) { return p.x0 - q.x0; });
    const words = [];
    let w = null;
    let prev = null;
    for (const g of gs) {
      if (prev && g.c === prev.c && Math.abs(g.x0 - prev.x0) < 0.15 * g.size && Math.abs(g.y - prev.y) < 0.15 * g.size) continue;
      const isSpace = /^\s+$/.test(g.c) || g.c === '\u00a0';
      if (isSpace) { w = null; prev = g; continue; }
      const gap = prev ? g.x0 - prev.x1 : 0;
      if (!w || gap > 0.2 * g.size || gap < -0.6 * g.size) {
        w = { chars: [], x0: g.x0, x1: g.x1, ys: 0, n: 0, size: g.size, boldN: 0, hiddenN: 0 };
        words.push(w);
      }
      w.chars.push(g.c);
      w.x0 = Math.min(w.x0, g.x0);
      w.x1 = Math.max(w.x1, g.x1);
      w.ys += g.y;
      w.n++;
      w.size = Math.max(w.size, g.size);
      if (g.bold) w.boldN++;
      if (g.hidden) w.hiddenN++;
      prev = g;
    }
    const ws = words.map(function (x) {
      return { text: x.chars.join(''), x0: x.x0, x1: x.x1, y: x.ys / x.n, size: x.size, bold: x.boldN * 2 > x.n, hidden: x.hiddenN * 2 > x.n };
    });
    if (!ws.length) continue;
    let ysum = 0, size = 0;
    for (const x of ws) { ysum += x.y; size = Math.max(size, x.size); }
    out.push({ y: ysum / ws.length, size, words: ws, text: ws.map(function (x) { return x.text; }).join(' ') });
  }
  return out;
};

/* Opens a PDF and reads every page's lines. Returns a document summary. */
CF.readPdf = function (bytes, password, onPage) {
  const doc = new PdfDoc(bytes, password);
  const pages = doc.pages();
  const out = { pages: [], notes: doc.notes.slice(), cutShort: doc.cutShort, rebuilt: doc.rebuilt, locked: doc.locked || null, version: doc.version };
  pages.forEach(function (p, i) {
    if (onPage) onPage(i + 1, pages.length);
    let r;
    try { r = CF.readPage(doc, p); } catch (e) { r = { glyphs: [], images: [], width: 595, height: 842, notes: ['could not be read'], unknownGlyphs: 0, rotatedGlyphs: 0, complete: false }; }
    const lines = CF.buildLines(r.glyphs);
    const area = r.width * r.height;
    let cover = 0;
    for (const im of r.images) cover = Math.max(cover, Math.max(0, Math.min(im.x1, r.width) - Math.max(im.x0, 0)) * Math.max(0, Math.min(im.y1, r.height) - Math.max(im.y0, 0)) / area);
    const visible = r.glyphs.filter(function (g) { return !g.hidden; }).length;
    const hidden = r.glyphs.length - visible;
    let kind = 'text';
    if (cover > 0.5 && r.glyphs.length < 15) kind = 'picture';
    else if (cover > 0.5 && hidden > visible) kind = 'scan-text';
    else if (!r.glyphs.length) kind = r.complete ? 'empty' : 'missing';
    out.pages.push({
      n: i + 1, width: r.width, height: r.height, rotate: p.rotate, lines, kind,
      complete: r.complete, unknownGlyphs: r.unknownGlyphs, fontFileGlyphs: r.fontFileGlyphs || 0, glyphs: r.glyphs.length, rotatedGlyphs: r.rotatedGlyphs
    });
  });
  for (const n of doc.notes) if (out.notes.indexOf(n) < 0) out.notes.push(n);
  return out;
};
