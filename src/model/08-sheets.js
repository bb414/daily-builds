/* ------------------------------------------------------------------
   Putting codes on things you can print: label sheets, table cards,
   wall signs and business cards. Everything is laid out in millimetres
   as a list of simple marks, which the preview and the PDF both follow.
   ------------------------------------------------------------------ */

// Sizes as LibreOffice's own label list gives them. x and y are the first
// label's corner; dx and dy the distance from one label to the next.
const LABELS = {
  L7160: { w: 63.5, h: 38.1, cols: 3, rows: 7, x: 7.2, y: 15.15, dx: 66.04, dy: 38.1, name: '21 to a sheet, 63.5 × 38.1 mm' },
  L7159: { w: 64, h: 33.86, cols: 3, rows: 8, x: 6.46, y: 13.06, dx: 66.54, dy: 33.86, name: '24 to a sheet, 64 × 33.9 mm' },
  L7161: { w: 63.5, h: 46.56, cols: 3, rows: 6, x: 7.21, y: 8.82, dx: 66.04, dy: 46.56, name: '18 to a sheet, 63.5 × 46.6 mm' },
  L7163: { w: 99.06, h: 38.1, cols: 2, rows: 7, x: 4.67, y: 15.15, dx: 101.6, dy: 38.1, name: '14 to a sheet, 99.1 × 38.1 mm' },
  L7162: { w: 99.06, h: 33.87, cols: 2, rows: 8, x: 4.67, y: 13.02, dx: 101.6, dy: 33.87, name: '16 to a sheet, 99.1 × 33.9 mm' },
  L7164: { w: 63.5, h: 71.97, cols: 3, rows: 4, x: 7.21, y: 4.57, dx: 66.04, dy: 71.97, name: '12 to a sheet, 63.5 × 72 mm' },
  L7165: { w: 99.06, h: 67.73, cols: 2, rows: 4, x: 4.67, y: 13.04, dx: 101.6, dy: 67.73, name: '8 to a sheet, 99.1 × 67.7 mm' },
  L7651: { w: 38.1, h: 21.17, cols: 5, rows: 13, x: 4.67, y: 10.9, dx: 40.64, dy: 21.17, name: '65 to a sheet, 38.1 × 21.2 mm' }
};
// Things to cut out of plain A4. Widths and heights of one piece.
const PIECES = {
  stickers: { name: 'Square stickers to cut out', w: 60, h: 60, gap: 0, cut: true },
  cards: { name: 'Business cards', w: 85, h: 55, gap: 0, cut: true },
  tags: { name: 'Shelf tags', w: 90, h: 38, gap: 0, cut: true },
  tent: { name: 'Table cards, folded', w: 95, h: 210, gap: 0, cut: true, fold: true },
  a5: { name: 'A5 signs, two to a sheet', w: 148.5, h: 210, gap: 0, landscape: true, cut: true },
  sign: { name: 'A4 wall signs', w: 210, h: 297, gap: 0, full: true }
};

// Splits words over lines, then shrinks until they fit the box.
function fitText(font, text, box, start, smallest, maxLines) {
  const words = text.split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  for (let size = start; size >= smallest; size *= 0.94) {
    const lines = [];
    let line = '';
    let ok = true;
    for (const w of words) {
      const next = line ? line + ' ' + w : w;
      if (font.measure(next, size) <= box.w) { line = next; continue; }
      if (!line || font.measure(w, size) > box.w) { ok = false; break; }
      lines.push(line);
      line = w;
    }
    if (!ok) continue;
    lines.push(line);
    if (lines.length <= maxLines && lines.length * size * 1.16 <= box.h) return { size, lines };
  }
  // Nothing fits whole: cut the text short and say so with an ellipsis.
  let t = text.replace(/\s+/g, ' ');
  while (t.length > 1 && font.measure(t + '…', smallest) > box.w) t = t.slice(0, -1);
  return { size: smallest, lines: [t.trim() + '…'], cut: true };
}

const tall = fit => (fit ? fit.lines.length * fit.size * 1.16 : 0);
// Fits one item's words, and says how much room that leaves its code.
// caps holds the largest letters the rest of the sheet can manage.
function fitWords(item, box, fonts, most, caps) {
  const pad = Math.min(most, box.w * 0.07, box.h * 0.1);
  const inner = { x: box.x + pad, y: box.y + pad, w: box.w - pad * 2, h: box.h - pad * 2 };
  const title = (item.title || '').trim();
  const line = (item.line || '').trim();
  const cap = caps || { title: Infinity, line: Infinity };
  if (box.w / box.h > 1.3 && (title || line)) {
    const side = Math.min(inner.h, inner.w * 0.56);
    const gap = Math.max(1, side * 0.02);
    const w = inner.w - side - gap;
    const a = title ? fitText(fonts[700], title, { w, h: inner.h * (line ? 0.62 : 0.94) }, Math.min(inner.h * 0.3, 12, cap.title), 1.7, 3) : null;
    const b = line ? fitText(fonts[500], line, { w, h: (inner.h - tall(a)) * 0.94 }, Math.min(a ? a.size * 0.72 : 6, 7, cap.line), 1.5, 4) : null;
    return { inner, wide: true, a, b, side, left: inner.x + side + gap, w };
  }
  const head = inner.h * (line ? 0.2 : 0.22);
  const foot = inner.h * (title ? 0.11 : 0.18);
  const a = title ? fitText(fonts[700], title, { w: inner.w, h: head }, Math.min(head * 0.8, inner.w * 0.16, cap.title), 1.8, 3) : null;
  const b = line ? fitText(fonts[500], line, { w: inner.w, h: foot }, Math.min(foot * 0.6, inner.w * 0.075, cap.line), 1.6, 3) : null;
  return { inner, wide: false, a, b, side: Math.min(inner.w, inner.h - tall(a) - tall(b)), left: inner.x, w: inner.w };
}
// Labels side by side look wrong in different sizes of type, so a sheet uses
// the size that four in five of its names can manage. Longer ones shrink.
function wordCaps(items, box, fonts, pad) {
  const caps = { title: Infinity, line: Infinity };
  for (const [part, key] of [['a', 'title'], ['b', 'line']]) {
    const sizes = items.map(it => fitWords(it, box, fonts, pad, caps)[part]).filter(Boolean).map(f => f.size).sort((x, y) => x - y);
    if (sizes.length) caps[key] = sizes[Math.floor((sizes.length - 1) * 0.2)];
  }
  return caps;
}

/* One code and its words inside a box. Returns marks in mm. */
function layoutPiece(item, box, fonts, opts) {
  const o = Object.assign({ pad: 3 }, opts || {});
  const marks = [];
  // The drawing already carries its blank margin, so it can sit hard against
  // the words or the edge and still scan.
  const put = (m) => {
    if (o.turned) marks.push(Object.assign({}, m, { turned: true, x: 2 * box.x + box.w - m.x, y: 2 * box.y + box.h - m.y }));
    else marks.push(m);
  };
  const f = fitWords(item, box, fonts, o.pad, o.caps);
  const write = (fit, font, top) => fit.lines.forEach((t, i) => {
    const tw = fonts[font].measure(t, fit.size);
    put({ type: 'text', font, size: fit.size, text: t, x: f.wide ? f.left : f.left + (f.w - tw) / 2, y: top + fit.size * (0.86 + i * 1.16), fill: item.ink, width: tw });
  });
  const { inner, a, b, side } = f;
  if (f.wide) {
    put({ type: 'code', drawing: item.drawing, x: inner.x, y: inner.y + (inner.h - side) / 2, side });
    const top = inner.y + (inner.h - tall(a) - (b ? tall(b) + b.size * 0.35 : 0)) / 2;
    if (a) write(a, 700, top);
    if (b) write(b, 500, top + tall(a) + b.size * 0.35);
  } else {
    const top = inner.y + (inner.h - tall(a) - side - tall(b)) / 2;
    if (a) write(a, 700, top);
    put({ type: 'code', drawing: item.drawing, x: inner.x + (inner.w - side) / 2, y: top + tall(a), side });
    if (b) write(b, 500, top + tall(a) + side);
  }
  return { marks, codeMm: side / item.drawing.span * item.drawing.modules };
}

/* Lays items out over as many pages as they need. Each item: { drawing,
   title, line, ink, paper, copies }. start skips labels already used, and all
   is the whole list, when items is only the part of it to be shown. */
function layoutSheets(items, job, fonts) {
  const label = LABELS[job.sheet];
  const custom = job.sheet === 'custom' ? job.custom : null;
  const grid = label || custom;
  const piece = grid ? null : PIECES[job.sheet];
  if (!grid && !piece) throw new Error('Unknown sheet: ' + job.sheet);
  const pageW = piece && piece.landscape ? 297 : 210;
  const pageH = piece && piece.landscape ? 210 : 297;
  const cells = [];
  let shape;
  if (grid) {
    for (let r = 0; r < grid.rows; r++) for (let c = 0; c < grid.cols; c++) cells.push({ x: grid.x + c * grid.dx, y: grid.y + r * grid.dy, w: grid.w, h: grid.h });
    shape = grid;
  } else {
    const margin = piece.full || piece.landscape ? 0 : 8;
    const cols = Math.max(1, Math.floor((pageW - margin * 2 + 0.01) / piece.w));
    const rows = Math.max(1, Math.floor((pageH - margin * 2 + 0.01) / piece.h));
    const left = (pageW - cols * piece.w) / 2;
    const top = (pageH - rows * piece.h) / 2;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) cells.push({ x: left + c * piece.w, y: top + r * piece.h, w: piece.w, h: piece.h });
    shape = { cols, rows, x: left, y: top, w: piece.w, h: piece.h };
  }
  const pages = [];
  let page = null;
  let at = Math.min(cells.length - 1, Math.max(0, (job.start || 1) - 1));
  let smallest = Infinity;
  const pad = piece && piece.full ? 16 : piece && piece.fold ? 5 : 3;
  const caps = wordCaps(job.all || items, { x: 0, y: 0, w: shape.w, h: piece && piece.fold ? shape.h / 2 : shape.h }, fonts, pad);
  const queue = [];
  for (const it of items) for (let k = 0; k < (it.copies || 1); k++) queue.push(it);
  for (const it of queue) {
    if (!page || at >= cells.length) {
      if (page) at = 0;
      page = { w: pageW, h: pageH, marks: [], cells, used: [] };
      pages.push(page);
    }
    const cell = cells[at];
    if (it.paper && it.paper !== 'none' && it.paper.toLowerCase() !== '#ffffff' && !grid) page.marks.push({ type: 'rect', x: cell.x, y: cell.y, w: cell.w, h: cell.h, fill: it.paper });
    if (piece && piece.fold) {
      const half = { x: cell.x, y: cell.y + cell.h / 2, w: cell.w, h: cell.h / 2 };
      const other = { x: cell.x, y: cell.y, w: cell.w, h: cell.h / 2 };
      const a = layoutPiece(it, half, fonts, { pad, caps });
      page.marks.push(...a.marks, ...layoutPiece(it, other, fonts, { pad, caps, turned: true }).marks);
      page.marks.push({ type: 'line', x1: cell.x, y1: cell.y + cell.h / 2, x2: cell.x + cell.w, y2: cell.y + cell.h / 2, dash: true });
      smallest = Math.min(smallest, a.codeMm);
    } else {
      // A label sheet keeps its own white, so light words would vanish on it.
      const words = grid && it.paper && it.paper !== 'none' && lightOf(it.ink) > lightOf(it.paper) ? it.paper : it.ink;
      const a = layoutPiece(Object.assign({}, it, { ink: words }), cell, fonts, { pad, caps });
      page.marks.push(...a.marks);
      smallest = Math.min(smallest, a.codeMm);
    }
    page.used.push(at);
    at++;
  }
  if (piece && piece.cut) for (const p of pages) p.marks.push(...cutMarks(shape, pageW, pageH));
  if (job.outlines && grid) for (const p of pages) for (const c of cells) p.marks.push({ type: 'box', x: c.x, y: c.y, w: c.w, h: c.h });
  return { pages, perPage: cells.length, codeMm: smallest === Infinity ? 0 : smallest, pieces: queue.length };
}
// Short ticks in the margins, so nothing prints across the pieces.
function cutMarks(s, W, H) {
  const out = [];
  const tick = (x1, y1, x2, y2) => out.push({ type: 'line', x1, y1, x2, y2 });
  const x1 = s.x + s.cols * s.w;
  const y1 = s.y + s.rows * s.h;
  for (let c = 0; c <= s.cols; c++) { const x = s.x + c * s.w; if (x > 0.5 && x < W - 0.5) { tick(x, Math.max(2, s.y - 6), x, Math.max(s.y - 1.5, 5)); tick(x, Math.min(H - 2, y1 + 6), x, Math.min(y1 + 1.5, H - 5)); } }
  for (let r = 0; r <= s.rows; r++) { const y = s.y + r * s.h; if (y > 0.5 && y < H - 0.5) { tick(Math.max(2, s.x - 6), y, Math.max(s.x - 1.5, 5), y); tick(Math.min(W - 2, x1 + 6), y, Math.min(x1 + 1.5, W - 5), y); } }
  return out;
}

/* A page of marks as an SVG string, for the preview. */
function pageSvg(page, opts) {
  const o = opts || {};
  const out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + page.w + ' ' + page.h + '" role="img" aria-label="' + escapeXml(o.label || 'Page preview') + '"><rect width="' + page.w + '" height="' + page.h + '" fill="#fff"/>'];
  if (o.cells) for (const c of page.cells) out.push('<rect x="' + short(c.x) + '" y="' + short(c.y) + '" width="' + short(c.w) + '" height="' + short(c.h) + '" rx="1.5" fill="none" stroke="#b9cfd3" stroke-width="0.3"/>');
  for (const m of page.marks) {
    if (m.type === 'rect') out.push('<rect x="' + short(m.x) + '" y="' + short(m.y) + '" width="' + short(m.w) + '" height="' + short(m.h) + '" fill="' + m.fill + '"/>');
    else if (m.type === 'box') out.push('<rect x="' + short(m.x) + '" y="' + short(m.y) + '" width="' + short(m.w) + '" height="' + short(m.h) + '" fill="none" stroke="#8a9aa0" stroke-width="0.2"/>');
    else if (m.type === 'line') out.push('<path d="M' + [m.x1, m.y1].map(short).join(' ') + 'L' + [m.x2, m.y2].map(short).join(' ') + '" stroke="#7d8f96" stroke-width="0.2"' + (m.dash ? ' stroke-dasharray="1.5 1.5"' : '') + '/>');
    else if (m.type === 'text') out.push('<text transform="translate(' + short(m.x) + ' ' + short(m.y) + ')' + (m.turned ? ' rotate(180)' : '') + '" font-family="Jost" font-weight="' + m.font + '" font-size="' + short(m.size) + '" fill="' + m.fill + '">' + escapeXml(m.text) + '</text>');
    else {
      const d = m.drawing;
      const k = m.side / d.span;
      const l = d.logo && fitInside(d.logo, d.logo.ratio);
      out.push('<g transform="translate(' + short(m.x) + ' ' + short(m.y) + ') scale(' + (m.turned ? '-' : '') + k.toFixed(5) + ')">' + (d.paper === 'none' ? '' : '<rect width="' + d.span + '" height="' + d.span + '" fill="' + d.paper + '"/>') + d.shapes.map(s => '<path fill="' + s.fill + '" fill-rule="evenodd" d="' + pathData(s.cmds) + '"/>').join('') + (l ? '<image x="' + short(l.x) + '" y="' + short(l.y) + '" width="' + short(l.w) + '" height="' + short(l.h) + '" href="' + escapeXml(o.logoSrc || d.logo.src) + '"/>' : '') + '</g>');
    }
  }
  out.push('</svg>');
  return out.join('');
}

/* Pages of marks as a PDF. pictures turns things the PDF cannot draw itself
   (a logo, or words in a script the typeface lacks) into pixels. */
async function pagesPdf(pages, fonts, opts) {
  const o = opts || {};
  const pdf = new PdfWriter(fonts, { title: o.title });
  for (const p of pages) {
    if (o.pause) await o.pause();
    const page = pdf.addPage(p.w, p.h);
    for (const m of p.marks) {
      if (m.type === 'rect') pdf.rect(page, m.x, m.y, m.w, m.h, m.fill);
      else if (m.type === 'line') pdf.line(page, m.x1, m.y1, m.x2, m.y2, 0.15, '#7d8f96', m.dash ? [1.5, 1.5] : null);
      else if (m.type === 'box') { for (const [a, b, c, d] of [[0, 0, 1, 0], [1, 0, 1, 1], [1, 1, 0, 1], [0, 1, 0, 0]]) pdf.line(page, m.x + a * m.w, m.y + b * m.h, m.x + c * m.w, m.y + d * m.h, 0.15, '#8a9aa0'); }
      else if (m.type === 'text') {
        if (fonts[m.font].has(m.text) || !o.drawText) pdf.text(page, m.font, m.size, m.text, m.x, m.y, m.fill, m.turned);
        else {
          const t = await o.drawText(m.text, m.font, m.fill);
          const s = m.turned ? -1 : 1;
          const k = m.size / t.size;
          pdf.image(page, 'text:' + m.font + m.fill + m.text, t, m.x, m.y - t.ascent * k * s, t.w * k, t.h * k, m.turned);
        }
      } else {
        const d = m.drawing;
        const k = m.side / d.span;
        if (d.paper !== 'none') pdf.rect(page, m.turned ? m.x - m.side : m.x, m.turned ? m.y - m.side : m.y, m.side, m.side, d.paper);
        for (const s of d.shapes) pdf.path(page, s.cmds, s.fill, m.x, m.y, k, m.turned);
        if (d.logo && o.logoPixels) {
          const px = await o.logoPixels(d.logo.src);
          const l = fitInside(d.logo, px.w / px.h);
          const s = m.turned ? -1 : 1;
          pdf.image(page, 'logo:' + d.logo.src.length + d.logo.src.slice(-40), px, m.x + l.x * k * s, m.y + l.y * k * s, l.w * k, l.h * k, m.turned);
        }
      }
    }
  }
  const canPack = typeof CompressionStream !== 'undefined';
  return pdf.finish(canPack ? squash : null);
}
