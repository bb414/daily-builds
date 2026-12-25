// ------------------------------------------------------------------ handouts (several pages to a side)
const HANDOUT_DEFAULTS = {
  paper: 'A4', perSheet: 6, lines: false, order: 'across', orientation: 'auto', frame: true,
  numbers: true, header: true, gap: 6, margin: 10, sides: 'both', rtl: false, turn: 'never',
};
const HANDOUT_COUNTS = [1, 2, 3, 4, 6, 8, 9, 12, 16];
const LINES_COUNTS = [1, 2, 3, 4];

function gridsFor(k) {
  const out = [];
  for (let r = 1; r <= k; r += 1) if (k % r === 0) out.push([r, k / r]);
  return out;
}

// Work out the area each page gets for a sheet, grid and options.
function handoutCells(W, H, rows, cols, s) {
  const m = mmToPt(s.margin);
  const gap = mmToPt(s.gap);
  const headerH = s.header ? mmToPt(7) : 0;
  const numH = s.numbers ? mmToPt(4.5) : 0;
  const x0 = m; const y0 = m;
  const aw = W - 2 * m; const ah = H - 2 * m - headerH;
  const cw = (aw - (cols - 1) * gap) / cols;
  const ch = (ah - (rows - 1) * gap) / rows;
  const cells = [];
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      const x = x0 + c * (cw + gap);
      const y = y0 + ah - (r + 1) * ch - r * gap;
      const cell = [x, y, cw, ch];
      let pageCell = [x, y + numH, cw, ch - numH];
      let linesBox = null;
      if (s.lines) {
        const pw = cw * 0.52;
        pageCell = [x, y + numH, pw, ch - numH];
        linesBox = [x + pw + gap, y, cw - pw - gap, ch];
      }
      cells.push({ r, c, cell, pageCell, linesBox });
    }
  }
  return cells;
}

function handoutLayout(pages, s) {
  const typical = typicalSize(pages);
  const k = s.lines ? Math.min(4, s.perSheet) : s.perSheet;
  const orientations = s.orientation === 'portrait' ? [false] : (s.orientation === 'landscape' ? [true] : [false, true]);
  let best = null;
  orientations.forEach((landscape) => {
    const { w: W, h: H } = sheetSize(s.paper, landscape);
    const grids = s.lines ? [[k, 1]] : gridsFor(k);
    grids.forEach(([rows, cols]) => {
      const cells = handoutCells(W, H, rows, cols, s);
      const pc = cells[0].pageCell;
      const scale = Math.min(pc[2] / typical.w, pc[3] / typical.h);
      // portrait is the usual way for handouts, so landscape has to be clearly bigger to win
      const bar = best && landscape && !best.landscape ? best.scale * 1.03 : (best ? best.scale : 0);
      if (!best || scale > bar + 1e-6) best = { landscape, rows, cols, W, H, scale, cells, k };
    });
  });
  return best;
}

function handoutPlan(pages, settings, meta) {
  const s = Object.assign({}, HANDOUT_DEFAULTS, settings || {});
  if (!PAPER[s.paper]) s.paper = 'A4';
  if (HANDOUT_COUNTS.indexOf(Number(s.perSheet)) < 0) s.perSheet = 6;
  s.perSheet = Number(s.perSheet);
  const decisions = []; const warnings = [];
  if (s.lines && s.perSheet > 4) {
    decisions.push({ code: 'lines-limit', text: 'Note lines fit beside at most four pages, so this is laid out four to a side.' });
  }
  const lay = handoutLayout(pages, s);
  const { W, H, rows, cols, k, landscape } = lay;
  const n = pages.length;
  const sidesCount = Math.max(1, Math.ceil(n / k));
  const both = s.sides === 'both';
  const title = (meta && meta.title) || '';
  const sides = [];
  for (let sd = 0; sd < sidesCount; sd += 1) {
    const sheetNo = both ? Math.floor(sd / 2) + 1 : sd + 1;
    const face = both ? (sd % 2 === 0 ? 'front' : 'back') : 'front';
    const items = []; const marks = [];
    for (let i = 0; i < k; i += 1) {
      const idx = sd * k + i;
      if (idx >= n) break;
      let r; let c;
      if (s.order === 'down') { c = Math.floor(i / rows); r = i % rows; } else { r = Math.floor(i / cols); c = i % cols; }
      if (s.rtl) c = cols - 1 - c;
      const cellInfo = lay.cells[r * cols + c];
      const page = pages[idx];
      if (page.kind === 'blank') { items.push(blankItem(cellInfo.pageCell, { num: idx + 1 })); continue; }
      const it = placeItem(idx, page, cellInfo.pageCell, { turn: s.turn, fit: 'fit' }, { num: idx + 1 });
      items.push(it);
      const [px, py, pw, ph] = it.placed;
      if (s.frame) marks.push(rect(px, py, pw, ph, { c: 'g', w: 0.5 }));
      if (s.numbers) marks.push(text(px + pw / 2, py - mmToPt(3.4), 7.5, String(idx + 1), { a: 'center', c: 'g' }));
      if (s.lines && cellInfo.linesBox) {
        const [lx, ly, lw, lh] = cellInfo.linesBox;
        const step = mmToPt(7.5);
        for (let y = ly + lh - step; y > ly + step * 0.4; y -= step) marks.push(line(lx, y, lx + lw, y, { c: 'g', w: 0.4 }));
      }
    }
    if (s.header) {
      const hy = H - mmToPt(s.margin) - mmToPt(4);
      if (title) marks.push(text(mmToPt(s.margin), hy, 8, title, { c: 'g' }));
      marks.push(text(W - mmToPt(s.margin), hy, 8, 'side ' + (sd + 1) + ' of ' + sidesCount, { a: 'right', c: 'g' }));
    }
    sides.push({ sheet: sheetNo, section: 1, face, part: 'all', items, marks, title: 'Sheet ' + sheetNo + (both ? ', ' + face : '') });
  }
  const sheets = both ? Math.ceil(sidesCount / 2) : sidesCount;
  const typical = typicalSize(pages);
  decisions.push({ code: 'grid', text: k + (k === 1 ? ' page' : ' pages') + ' to a side, ' + rows + (rows === 1 ? ' row' : ' rows') + ' of ' + cols + ', on ' +
    (landscape ? 'landscape' : 'portrait') + ' ' + PAPER[s.paper].label + ' (the way round that prints them biggest, at ' + pct(lay.scale) + ').' });
  if (s.lines) decisions.push({ code: 'lines', text: 'Each page has ruled lines beside it for notes.' });
  if (both && sidesCount % 2 === 1 && sidesCount > 1) decisions.push({ code: 'odd-sides', text: 'The back of the last sheet is left blank.' });
  const flip = both ? (landscape ? 'short' : 'long') : null;
  const steps = [
    'Print at actual size (100%), not "Fit".',
    'Paper: ' + PAPER[s.paper].label + ', ' + (landscape ? 'landscape' : 'portrait') + '.',
    both ? 'Print on both sides and flip on the ' + flip + ' edge, so the backs read like a book.' : 'Print on one side only.',
    'Staple or hole-punch the top left corner' + (s.lines ? ', and leave room to write.' : '.'),
  ];
  const saving = n > sheets ? n - sheets : 0;
  return {
    job: 'handout', settings: s, sheet: { w: round(W, 2), h: round(H, 2), paper: s.paper, landscape },
    flip, duplex: both, sides, decisions, warnings, steps,
    counts: { pages: n, perSide: k, sides: sidesCount, sheets, saved: saving, rows, cols },
    headline: plural(n, typical.w > typical.h * 1.25 ? 'slide' : 'page') + ' on ' + plural(sheets, 'sheet') + '.',
    finished: nameSize(W, H),
  };
}
