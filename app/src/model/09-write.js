// ------------------------------------------------------------------ writing the print file
// Uses pdf-lib (passed in, so the same code runs in the page and in Node tests). Each source
// page becomes a form XObject clipped to its box, placed with the plan's matrix. Nothing is
// redrawn or turned into pictures, so text stays sharp and searchable.
const INK = { k: [0, 0, 0], g: [0.42, 0.44, 0.47], m: [0.894, 0, 0.486], c: [0, 0.624, 0.89], w: [1, 1, 1] };

async function writePlan(PDFLib, plan, pages, sources, opts) {
  opts = opts || {};
  const { PDFDocument, StandardFonts, rgb, degrees } = PDFLib;
  const ops = PDFLib;
  const out = await PDFDocument.create();
  const font = await out.embedFont(StandardFonts.Helvetica);
  const bold = await out.embedFont(StandardFonts.HelveticaBold);
  const W = plan.sheet.w; const H = plan.sheet.h;
  const sideList = (opts.sides || plan.sides.map((s, i) => i)).map((i) => (i >= 0 ? plan.sides[i] : null));

  // embed each page once, file by file
  const needed = {};
  sideList.forEach((side) => { if (side) side.items.forEach((it) => { if (it.page >= 0) needed[it.page] = true; }); });
  const embeds = {};
  const byFile = {};
  Object.keys(needed).map(Number).forEach((pi) => {
    const p = pages[pi];
    (byFile[p.file] = byFile[p.file] || []).push(pi);
  });
  for (const f of Object.keys(byFile).map(Number)) {
    const list = byFile[f];
    const src = sources[f];
    if (!src) throw new Error('The file for page ' + (list[0] + 1) + ' is not open any more.');
    if (src.kind === 'raster') {
      // a locked or damaged file, printed from pictures of its pages
      for (const pi of list) {
        const pic = src.images && src.images[pages[pi].index];
        if (!pic) throw new Error('Page ' + (pi + 1) + ' could not be turned into a picture.');
        const img = await out.embedJpg(pic);
        embeds[pi] = { ref: img.ref, image: true };
      }
      continue;
    }
    if (src.kind === 'image') {
      const img = src.type === 'png' ? await out.embedPng(src.bytes) : await out.embedJpg(src.bytes);
      list.forEach((pi) => { embeds[pi] = { ref: img.ref, image: true }; });
      continue;
    }
    const srcPages = list.map((pi) => src.doc.getPage(pages[pi].index));
    const boxes = list.map((pi) => { const b = pages[pi].box; return { left: b[0], bottom: b[1], right: b[2], top: b[3] }; });
    let embedded;
    try {
      embedded = await out.embedPages(srcPages, boxes);
    } catch (err) {
      // a page with no content at all cannot be embedded: it prints as blank
      embedded = [];
      for (let k = 0; k < srcPages.length; k += 1) {
        try { embedded.push((await out.embedPages([srcPages[k]], [boxes[k]]))[0]); } catch (e2) { embedded.push(null); }
      }
    }
    list.forEach((pi, k) => { embeds[pi] = embedded[k] ? { ref: embedded[k].ref, image: false } : null; });
  }

  for (const side of sideList) {
    const pg = out.addPage([W, H]);
    if (!side) continue;
    const turn = opts.turnSides ? halfTurnMatrix(W, H) : null;
    const T = (m) => (turn ? multiply(turn, m) : m);
    for (const it of side.items) {
      if (it.page < 0 || !embeds[it.page]) continue;
      const em = embeds[it.page];
      const name = pg.node.newXObject(em.image ? 'Im' : 'Fm', em.ref);
      const list = [ops.pushGraphicsState()];
      if (it.clip) {
        let [x, y, w, h] = it.clip;
        if (turn) { x = W - x - w; y = H - y - h; }
        list.push(ops.rectangle(x, y, w, h), ops.clip(), ops.endPath());
      }
      const m = T(it.m);
      list.push(ops.concatTransformationMatrix(m[0], m[1], m[2], m[3], m[4], m[5]));
      if (em.image) { const p = pages[it.page]; list.push(ops.concatTransformationMatrix(p.w, 0, 0, p.h, 0, 0)); }
      list.push(ops.drawObject(name), ops.popGraphicsState());
      pg.pushOperators.apply(pg, list);
    }
    for (const mk of side.marks) {
      const col = rgb.apply(null, INK[mk.c] || INK.k);
      const P = (x, y) => (turn ? [W - x, H - y] : [x, y]);
      if (mk.t === 'line') {
        const [x1, y1] = P(mk.x1, mk.y1); const [x2, y2] = P(mk.x2, mk.y2);
        pg.drawLine({ start: { x: x1, y: y1 }, end: { x: x2, y: y2 }, thickness: mk.w, color: col, dashArray: mk.dash || undefined });
      } else if (mk.t === 'rect') {
        let x = mk.x; let y = mk.y;
        if (turn) { x = W - mk.x - mk.w; y = H - mk.y - mk.h; }
        pg.drawRectangle({ x, y, width: mk.w, height: mk.h, borderWidth: mk.lw, borderColor: col, color: mk.fill ? rgb.apply(null, INK[mk.fill]) : undefined });
      } else if (mk.t === 'text') {
        const f = mk.b ? bold : font;
        const str = safeText(mk.text);
        const width = f.widthOfTextAtSize(str, mk.s);
        const r = ((mk.r + (turn ? 180 : 0)) % 360 + 360) % 360;
        const shift = mk.a === 'center' ? width / 2 : (mk.a === 'right' ? width : 0);
        const rad = (r * Math.PI) / 180;
        const [ax, ay] = P(mk.x, mk.y);
        pg.drawText(str, { x: ax - shift * Math.cos(rad), y: ay - shift * Math.sin(rad), size: mk.s, font: f, color: col, rotate: degrees(r) });
      }
    }
  }
  out.setTitle(safeText(opts.title || 'Print file'));
  out.setCreator('Fold here');
  out.setProducer('Fold here with pdf-lib');
  out.setCreationDate(opts.date || new Date());
  out.setModificationDate(opts.date || new Date());
  return out.save({ useObjectStreams: false });
}
