// ---------------------------------------------------------------- drawing sheets from the plan
const PREVIEW_INK = { k: '#0f1317', g: '#7a848d', m: '#df0079', c: '#12a3dc', w: '#ffffff' };

function recForPage(page) { return page && page.file >= 0 ? S.files[page.file] : null; }

// Draw one printed side onto a canvas cssWidth pixels wide.
async function drawSide(canvas, plan, side, cssWidth, opts) {
  opts = opts || {};
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const W = plan.sheet.w; const H = plan.sheet.h;
  const k = (cssWidth * dpr) / W;
  const pw = Math.max(1, Math.round(W * k)); const ph = Math.max(1, Math.round(H * k));
  // draw off screen, then copy, so a slow page never leaves a half-drawn sheet showing
  const work = document.createElement('canvas');
  work.width = pw; work.height = ph;
  const ctx = work.getContext('2d');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, pw, ph);
  const P = [k, 0, 0, -k, 0, H * k];
  const token = opts.token;
  if (side) {
    const pages = opts.pages || S.pages;
    const jobs = side.items.map(async (it) => {
      if (it.page < 0) return null;
      const page = pages[it.page];
      const rec = recForPage(page);
      if (!rec) return null;
      const shown = M.shownSize(page);
      const need = Math.max(shown.w, shown.h) * it.scale * k;
      const src = await renderSource(rec, page.index, Math.min(2400, need * 1.05));
      return { it, page, src };
    });
    const ready = await Promise.all(jobs);
    if (token && token.stale) return false;
    ready.forEach((r) => {
      if (!r || !r.src) return;
      const { it, page, src } = r;
      // only the page itself, and never past its own clip (a poster tile, a booklet half)
      let box = it.placed;
      if (it.clip) {
        const [ax, ay, aw, ah] = it.placed; const [bx, by, bw, bh] = it.clip;
        const x0 = Math.max(ax, bx); const y0 = Math.max(ay, by);
        box = [x0, y0, Math.max(0, Math.min(ax + aw, bx + bw) - x0), Math.max(0, Math.min(ay + ah, by + bh) - y0)];
      }
      ctx.save();
      ctx.beginPath();
      ctx.rect(box[0] * k, (H - box[1] - box[3]) * k, box[2] * k, box[3] * k);
      ctx.clip();
      let C;
      if (src.map.space === 'pdf') C = M.compose(P, it.m, M.translate(-page.box[0], -page.box[1]), src.map.m);
      else if (src.map.space === 'raw') C = M.compose(P, it.m, src.map.m);
      else C = M.compose(P, it.md, src.map.m);
      ctx.setTransform(C[0], C[1], C[2], C[3], C[4], C[5]);
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(src.canvas, 0, 0);
      ctx.restore();
    });
    // marks
    side.marks.forEach((mk) => drawMark(ctx, mk, k, H));
    if (opts.nums) {
      side.items.forEach((it) => {
        if (!it.num && it.page >= 0 && !it.tile) return;
        const [x, y, w, h] = it.placed;
        const cx = (x + w / 2) * k; const cy = (H - y - h / 2) * k;
        const label = it.tile ? it.tile : (it.ticket !== undefined ? String(it.ticket) : (it.page < 0 ? (it.empty ? '' : String(it.num || '')) : String(it.num)));
        if (!label) return;
        const r = Math.max(9, Math.min(26, Math.min(w, h) * k * 0.13));
        if (it.page < 0) {
          ctx.save();
          ctx.setLineDash([4 * dpr, 3 * dpr]);
          ctx.strokeStyle = '#9aa4ac';
          ctx.lineWidth = dpr;
          ctx.strokeRect(x * k + 4, (H - y - h) * k + 4, w * k - 8, h * k - 8);
          ctx.restore();
        }
        ctx.save();
        ctx.fillStyle = it.page < 0 ? 'rgba(255,255,255,.92)' : 'rgba(223,0,121,.9)';
        ctx.strokeStyle = '#df0079';
        ctx.lineWidth = 1.5 * dpr;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = it.page < 0 ? '#df0079' : '#fff';
        ctx.font = '600 ' + Math.round(r * (label.length > 3 ? 0.55 : (label.length > 2 ? 0.72 : 0.95))) + "px 'Azeret Mono', monospace";
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, cx, cy + r * 0.04);
        if (it.page < 0 && !it.empty) {
          ctx.font = '400 ' + Math.round(Math.max(9, r * 0.6)) + "px 'Schibsted Grotesk', sans-serif";
          ctx.fillStyle = '#7a848d';
          ctx.fillText('blank', cx, cy + r * 1.7);
        }
        ctx.restore();
      });
    }
  }
  if (token && token.stale) return false;
  canvas.width = pw; canvas.height = ph;
  canvas.getContext('2d').drawImage(work, 0, 0);
  work.width = 1; work.height = 1;
  return true;
}

function drawMark(ctx, mk, k, H) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  ctx.save();
  ctx.strokeStyle = PREVIEW_INK[mk.c] || PREVIEW_INK.k;
  ctx.fillStyle = PREVIEW_INK[mk.c] || PREVIEW_INK.k;
  if (mk.t === 'line') {
    ctx.lineWidth = Math.max(0.6 * dpr, mk.w * k);
    if (mk.dash) ctx.setLineDash(mk.dash.map((d) => Math.max(1.5, d * k)));
    ctx.beginPath();
    ctx.moveTo(mk.x1 * k, (H - mk.y1) * k);
    ctx.lineTo(mk.x2 * k, (H - mk.y2) * k);
    ctx.stroke();
  } else if (mk.t === 'rect') {
    ctx.lineWidth = Math.max(0.5 * dpr, mk.lw * k);
    if (mk.fill) { ctx.fillStyle = PREVIEW_INK[mk.fill]; ctx.fillRect(mk.x * k, (H - mk.y - mk.h) * k, mk.w * k, mk.h * k); }
    ctx.strokeRect(mk.x * k, (H - mk.y - mk.h) * k, mk.w * k, mk.h * k);
  } else if (mk.t === 'text') {
    const size = mk.s * k;
    if (size < 2.2) { ctx.restore(); return; }
    ctx.translate(mk.x * k, (H - mk.y) * k);
    ctx.rotate((-mk.r * Math.PI) / 180);
    ctx.font = (mk.b ? '700 ' : '400 ') + size + 'px Helvetica, Arial, sans-serif';
    ctx.textAlign = mk.a === 'center' ? 'center' : (mk.a === 'right' ? 'right' : 'left');
    ctx.textBaseline = 'alphabetic';
    ctx.fillText(M.safeText(mk.text), 0, 0);
  }
  ctx.restore();
}

// The finished poster as it will look on the wall: the page at its full size, with the joins
// between the trimmed sheets marked where they will fall.
async function drawPosterAssembled(canvas, plan, cssWidth) {
  const tiles = plan.sides.filter((s) => s.part === 'tile');
  const first = tiles[0].items[0];
  const page = S.pages[first.page];
  const Wp = M.mmToPt(plan.counts.widthMm); const Hp = M.mmToPt(plan.counts.heightMm);
  const e = first.clip[0];
  const H = plan.sheet.h;
  // tile A1 puts poster point (0, top) at (e, H - e): undo that to get poster coordinates
  const toPoster = M.translate(-e, -(H - e - Hp));
  const md = M.compose(toPoster, first.md);
  const m = M.multiply(md, M.displayMatrix(page.w, page.h, page.rotate || 0));
  const o = M.mmToPt(Number(plan.settings.overlap) || 0);
  const marks = [];
  const xs = new Set(); const ys = new Set();
  tiles.forEach((side) => {
    const it = side.items[0];
    const x0 = it.clip[0] - it.md[4];
    const yTop = it.md[5] - H + it.clip[0] + Hp;
    if (x0 > 0.5) xs.add(M.round(x0 + o, 2));
    if (yTop > 0.5) ys.add(M.round(yTop + o, 2));
  });
  xs.forEach((x) => marks.push({ t: 'line', x1: x, y1: 0, x2: x, y2: Hp, w: 0, c: 'm', dash: [9, 6] }));
  ys.forEach((y) => marks.push({ t: 'line', x1: 0, y1: Hp - y, x2: Wp, y2: Hp - y, w: 0, c: 'm', dash: [9, 6] }));
  const fake = { sheet: { w: Wp, h: Hp }, job: 'poster' };
  const side = { items: [{ page: first.page, m, md, scale: first.scale, placed: [0, 0, Wp, Hp], clip: null }], marks };
  await drawSide(canvas, fake, side, cssWidth, {});
  return Wp / Hp;
}

// A poster's tiles laid out together with a little space between, as if taped up.
async function drawPosterMosaic(canvas, plan, cssWidth) {
  const tiles = plan.sides.filter((s) => s.part === 'tile');
  const { rows, cols } = plan.counts;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const gap = 10 * dpr;
  const tw = (cssWidth * dpr - gap * (cols + 1)) / cols;
  const th = tw * (plan.sheet.h / plan.sheet.w);
  const c = canvas;
  const work = document.createElement('canvas');
  work.width = Math.round(cssWidth * dpr); work.height = Math.round(th * rows + gap * (rows + 1));
  const ctx = work.getContext('2d');
  const parts = await Promise.all(tiles.map(async (side) => {
    const t = document.createElement('canvas');
    await drawSide(t, plan, side, tw / dpr, {});
    return t;
  }));
  parts.forEach((t, i) => {
    const r = Math.floor(i / cols); const cc = i % cols;
    const x = gap + cc * (tw + gap); const y = gap + r * (th + gap);
    ctx.fillStyle = 'rgba(3,52,77,.25)';
    ctx.fillRect(x + 3 * dpr, y + 4 * dpr, tw, th);
    ctx.drawImage(t, x, y, tw, th);
  });
  c.width = work.width; c.height = work.height;
  c.getContext('2d').drawImage(work, 0, 0);
  return work.width / work.height;
}

// The folded sheets seen from the side, with the page numbers on each leaf.
function nestDiagram(plan, width) {
  if (plan.job !== 'booklet') return null;
  const first = plan.sides.filter((s) => s.section === 1);
  const sheets = first.length / 2;
  if (sheets < 1 || sheets > 8) return null;
  // drawn at the width it is shown, so the numbers stay readable on a phone
  const W = Math.max(330, Math.min(520, Math.round(width || 520)));
  const rowH = 13; const H = 26 + sheets * rowH * 2 + 14;
  const svg = svgEl('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'How the sheets sit inside each other once folded, with the page numbers on each leaf' });
  const cy = 18 + (H - 18) / 2;
  const num = (it) => (it.page < 0 ? 'blank' : String(it.num));
  const rtl = plan.settings.rtl;
  for (let i = 0; i < sheets; i += 1) {
    const front = first[i * 2]; const back = first[i * 2 + 1];
    const spread = (sheets - i) * rowH;
    const vertex = 40 + i * 6;
    const x2 = W - 140 + i * 4;
    svg.appendChild(svgEl('path', { d: 'M' + x2 + ' ' + (cy - spread) + ' L' + vertex + ' ' + cy + ' L' + x2 + ' ' + (cy + spread), fill: 'none', stroke: i === 0 ? '#0f1317' : '#55606a', 'stroke-width': i === 0 ? 2 : 1.3 }));
    // the top leaf carries the front's right-hand page outside and the back's left-hand page inside
    const topOut = rtl ? front.items[0] : front.items[1]; const topIn = rtl ? back.items[1] : back.items[0];
    const botIn = rtl ? back.items[0] : back.items[1]; const botOut = rtl ? front.items[1] : front.items[0];
    const t1 = svgEl('text', { x: x2 + 8, y: cy - spread + 4 }); t1.textContent = num(topOut) + ' and ' + num(topIn);
    const t2 = svgEl('text', { x: x2 + 8, y: cy + spread + 4 }); t2.textContent = num(botIn) + ' and ' + num(botOut);
    svg.appendChild(t1); svg.appendChild(t2);
  }
  const lab = svgEl('text', { x: 0, y: cy + 4, class: 'lab' }); lab.textContent = 'fold';
  svg.appendChild(lab);
  const cap = svgEl('text', { x: 0, y: 11, class: 'lab' }); cap.textContent = W < 420 ? 'Folded, seen from the end: sheet 1 outermost' : 'Seen from the end once folded: sheet 1 is outermost. Each leaf shows its pages.';
  svg.appendChild(cap);
  return svg;
}
