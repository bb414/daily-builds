// ------------------------------------------------------------------ cards, tickets and flyers to cut out
const CARD_DEFAULTS = {
  paper: 'A4', size: 'auto', widthMm: 0, heightMm: 0, backs: 'auto', mode: 'auto', copies: 1,
  gap: 0, marks: true, edge: 5, cutStack: false,
};

function cardSize(pages, s) {
  const typical = typicalSize(pages);
  const tmm = { w: ptToMm(typical.w), h: ptToMm(typical.h) };
  let w; let h; let why;
  if (Number(s.widthMm) > 0 && Number(s.heightMm) > 0) { w = Number(s.widthMm); h = Number(s.heightMm); why = 'custom'; }
  else if (s.size === 'page' || (s.size === 'auto' && Math.max(tmm.w, tmm.h) <= 160)) { w = tmm.w; h = tmm.h; why = 'page'; }
  else {
    const key = s.size === 'auto' ? 'A6' : s.size;
    const preset = CARD_SIZES[key] || CARD_SIZES.A6;
    w = preset.w; h = preset.h; why = key;
    // keep the card the same way round as the page
    if ((w > h) !== (tmm.w > tmm.h) && Math.abs(w - h) > 0.5) { const t = w; w = h; h = t; }
  }
  return { w: mmToPt(w), h: mmToPt(h), why };
}

// The most cards of this size that fit on a sheet, trying both ways round.
function cardGrid(cw, ch, s) {
  const e = mmToPt(Math.max(0, Number(s.edge) || 0));
  const markSpace = s.marks ? mmToPt(5) : 0;
  const gap = mmToPt(Math.max(0, Number(s.gap) || 0));
  let best = null;
  [false, true].forEach((landscape) => {
    const { w: W, h: H } = sheetSize(s.paper, landscape);
    const uw = W - 2 * e - 2 * markSpace; const uh = H - 2 * e - 2 * markSpace;
    [false, true].forEach((turn) => {
      const w = turn ? ch : cw; const h = turn ? cw : ch;
      const cols = Math.max(0, Math.floor((uw + gap) / (w + gap) + 1e-9));
      const rows = Math.max(0, Math.floor((uh + gap) / (h + gap) + 1e-9));
      const count = cols * rows;
      const better = (n) => !best || n > best.count || (n === best.count && n > 0 && !turn && best.turn);
      if (better(count)) best = { landscape, turn, W, H, w, h, cols, rows, count, gap, flush: false };
      // cards that divide the sheet exactly (A6, A5, A7 or DL on A4) use the whole sheet: the cuts
      // run through the middle and the printer's blank edge falls in each card's outer margin
      if (gap === 0) {
        const fc = Math.round(W / w); const fr = Math.round(H / h);
        if (fc >= 1 && fr >= 1 && Math.abs(fc * w - W) <= mmToPt(1.5) && Math.abs(fr * h - H) <= mmToPt(1.5) && (fc * fr > best.count || !best.flush || (fc * fr === best.count && !turn && best.turn))) {
          best = { landscape, turn, W, H, w, h, cols: fc, rows: fr, count: fc * fr, gap: 0, flush: true };
        }
      }
    });
  });
  return best;
}

function cardsPlan(pages, settings) {
  const s = Object.assign({}, CARD_DEFAULTS, settings || {});
  if (!PAPER[s.paper]) s.paper = 'A4';
  const decisions = []; const warnings = [];
  const real = [];
  pages.forEach((p, i) => { if (p.kind !== 'blank') real.push(i); });
  const size = cardSize(pages, s);
  let grid = cardGrid(size.w, size.h, s);
  let shrunk = false;
  if (grid.count === 0) {
    // too big for the paper: one to a sheet, shrunk to fit
    const { w: W, h: H } = sheetSize(s.paper, size.w > size.h);
    const e = mmToPt(Math.max(0, Number(s.edge) || 0)) + (s.marks ? mmToPt(5) : 0);
    const k = Math.min((W - 2 * e) / size.w, (H - 2 * e) / size.h);
    grid = { landscape: size.w > size.h, turn: false, W, H, w: size.w * k, h: size.h * k, cols: 1, rows: 1, count: 1, gap: 0 };
    shrunk = true;
    warnings.push({ level: 'look', code: 'card-too-big', text: 'A card this size does not fit on ' + PAPER[s.paper].label + ', so it is printed one to a sheet at ' + pct(k) + '.' });
  }
  const { W, H, w, h, cols, rows, count, gap, flush } = grid;
  const backs = s.backs === 'auto' ? (real.length === 2 ? 'pairs' : 'none') : s.backs;
  const designs = [];
  if (backs === 'pairs') { for (let i = 0; i < real.length; i += 2) designs.push({ front: real[i], back: i + 1 < real.length ? real[i + 1] : -1 }); }
  else real.forEach((i) => designs.push({ front: i, back: -1 }));
  const mode = s.mode === 'auto' ? (designs.length === 1 ? 'repeat' : 'sequence') : s.mode;
  const copies = Math.max(1, Math.floor(Number(s.copies) || 1));
  const gridW = cols * w + (cols - 1) * gap; const gridH = rows * h + (rows - 1) * gap;
  const x0 = (W - gridW) / 2; const y0 = (H - gridH) / 2;
  const cellAt = (r, c) => [x0 + c * (w + gap), y0 + gridH - (r + 1) * h - r * gap, w, h];
  // sheets: each is a list of design indices by cell (or -1 for empty)
  const sheets = [];
  if (mode === 'repeat') {
    designs.forEach((d, di) => { for (let k = 0; k < copies; k += 1) { const cells = []; for (let i = 0; i < count; i += 1) cells.push(di); sheets.push(cells); } });
  } else {
    const slots = [];
    designs.forEach((d, di) => { for (let k = 0; k < copies; k += 1) slots.push(di); });
    const S = Math.max(1, Math.ceil(slots.length / count));
    for (let i = 0; i < S; i += 1) { const cells = []; for (let j = 0; j < count; j += 1) cells.push(-1); sheets.push(cells); }
    slots.forEach((di, i) => {
      if (s.cutStack) sheets[i % S][Math.floor(i / S)] = di;
      else sheets[Math.floor(i / count)][i % count] = di;
    });
  }
  const twoSided = designs.some((d) => d.back >= 0);
  const sides = [];
  const cutMarks = [];
  if (s.marks && flush) {
    const e = mmToPt(Math.max(0, Number(s.edge) || 0)); const len = mmToPt(4);
    for (let c = 1; c < cols; c += 1) { const x = x0 + c * w; cutMarks.push(line(x, H - e, x, H - e - len, { w: 0.3 })); cutMarks.push(line(x, e, x, e + len, { w: 0.3 })); }
    for (let r = 1; r < rows; r += 1) { const y = y0 + r * h; cutMarks.push(line(e, y, e + len, y, { w: 0.3 })); cutMarks.push(line(W - e, y, W - e - len, y, { w: 0.3 })); }
  } else if (s.marks) {
    const len = mmToPt(4); const off = mmToPt(1);
    const xs = []; const ys = [];
    for (let c = 0; c < cols; c += 1) { const [cx] = cellAt(0, c); xs.push(cx, cx + w); }
    for (let r = 0; r < rows; r += 1) { const [, cy] = cellAt(r, 0); ys.push(cy, cy + h); }
    const ux = []; xs.forEach((x) => { if (!ux.some((v) => Math.abs(v - x) < 0.01)) ux.push(x); });
    const uy = []; ys.forEach((y) => { if (!uy.some((v) => Math.abs(v - y) < 0.01)) uy.push(y); });
    ux.forEach((x) => { cutMarks.push(line(x, y0 + gridH + off, x, y0 + gridH + off + len, { w: 0.3 })); cutMarks.push(line(x, y0 - off, x, y0 - off - len, { w: 0.3 })); });
    uy.forEach((y) => { cutMarks.push(line(x0 - off, y, x0 - off - len, y, { w: 0.3 })); cutMarks.push(line(x0 + gridW + off, y, x0 + gridW + off + len, y, { w: 0.3 })); });
  }
  let pagesUsed = 0;
  sheets.forEach((cells, si) => {
    const front = { sheet: si + 1, section: 1, face: 'front', part: 'all', items: [], marks: cutMarks.slice(), title: 'Sheet ' + (si + 1) + (twoSided ? ', front' : '') };
    const back = { sheet: si + 1, section: 1, face: 'back', part: 'all', items: [], marks: [], title: 'Sheet ' + (si + 1) + ', back' };
    cells.forEach((di, i) => {
      const r = Math.floor(i / cols); const c = i % cols;
      const cell = cellAt(r, c);
      if (di < 0) { front.items.push(blankItem(cell, { empty: true })); return; }
      const d = designs[di];
      pagesUsed += 1;
      front.items.push(placeItem(d.front, pages[d.front], cell, { turn: 'auto', fit: 'fit' }, { num: d.front + 1 }));
      if (twoSided) {
        // flipping a sheet like a book page swaps left and right, so backs sit in mirrored columns
        const bcell = cellAt(r, cols - 1 - c);
        if (d.back >= 0) back.items.push(placeItem(d.back, pages[d.back], bcell, { turn: 'auto', fit: 'fit' }, { num: d.back + 1 }));
        else back.items.push(blankItem(bcell, { empty: true }));
      }
    });
    sides.push(front);
    if (twoSided) sides.push(back);
  });
  const filled = sheets.reduce((acc, cells) => acc + cells.filter((v) => v >= 0).length, 0);
  const sizeText = Math.round(ptToMm(w) * 10) / 10 + ' x ' + Math.round(ptToMm(h) * 10) / 10 + ' mm';
  const named = size.why === 'page' ? 'the size of the page, ' + sizeText : (size.why === 'custom' ? sizeText : (CARD_SIZES[size.why] ? CARD_SIZES[size.why].label : sizeText));
  if (!shrunk) decisions.push({ code: 'card-grid', text: count + ' cards to a sheet (' + rows + ' down, ' + cols + ' across on ' + (grid.landscape ? 'landscape' : 'portrait') + ' ' + PAPER[s.paper].label + '), each ' + named + (grid.turn ? ', turned to fit more' : '') + '.' });
  if (flush) {
    decisions.push({ code: 'flush', text: 'These fill the sheet edge to edge, so the cuts run through the middle. The ' + Math.round(Number(s.edge) || 0) + ' mm the printer leaves blank at the paper\'s edge falls in each card\'s outer margin.' });
    const edgeInk = real.some((i) => { const ink = (pages[i].facts || {}).ink; const m = mmToPt(Math.max(0, Number(s.edge) || 0)) / Math.max(w, h); return ink && (ink[0] < m || ink[1] < m || ink[2] > 1 - m || ink[3] > 1 - m); });
    if (edgeInk) warnings.push({ level: 'look', code: 'flush-edge', text: 'The design has something within ' + Math.round(Number(s.edge) || 0) + ' mm of its edge, which the printer may leave off on the outer cards. Add a 2 mm gap under "More settings" to keep every card whole.' });
  }
  if (!shrunk && Number(s.gap) > 0) {
    const tight = cardGrid(size.w, size.h, Object.assign({}, s, { gap: 0 }));
    if (tight.count > count) warnings.push({ level: 'look', code: 'gap-costs', text: 'With no gap between cards, ' + tight.count + ' would fit on each sheet instead of ' + count + (tight.flush ? ', edge to edge' : '') + '.' });
  }
  if (twoSided) decisions.push({ code: 'backs', text: 'Every second page is the back of the card before it. The backs are placed in mirrored columns so they line up when the sheet is turned over.' });
  if (mode === 'repeat') decisions.push({ code: 'repeat', text: designs.length === 1 ? 'The card is repeated to fill the sheet.' : 'Each design fills its own sheet.' });
  else decisions.push({ code: 'sequence', text: plural(designs.length * copies, 'card') + ' in order across ' + plural(sheets.length, 'sheet') + (filled < sheets.length * count ? ', with ' + (sheets.length * count - filled) + ' spaces left empty' : '') + '.' });
  if (mode === 'sequence' && s.cutStack) decisions.push({ code: 'cut-stack', text: 'Cut-and-stack order: cut the whole pile at once and each stack comes out in order, ready to put one on top of the next.' });
  const bleedy = !flush && real.some((i) => { const ink = (pages[i].facts || {}).ink; return ink && (ink[0] < 0.004 || ink[1] < 0.004 || ink[2] > 0.996 || ink[3] > 0.996); });
  if (bleedy && Number(s.gap) === 0) warnings.push({ level: 'look', code: 'bleed-gap', text: 'The design has colour right up to its edge. With no gap between cards, a cut a hair off shows a sliver of the next card: a 2 mm gap and trimming each card is safer.' });
  if (backs === 'pairs' && real.length % 2 === 1) warnings.push({ level: 'look', code: 'odd-backs', text: 'There is an odd number of pages, so the last card has no back.' });
  const flip = twoSided ? (grid.landscape ? 'short' : 'long') : null;
  const steps = [
    'Print at actual size (100%), not "Fit".',
    'Paper: ' + PAPER[s.paper].label + ', ' + (grid.landscape ? 'landscape' : 'portrait') + (twoSided ? ', card or heavy paper if your printer takes it.' : '.'),
    twoSided ? 'Print on both sides and flip on the ' + flip + ' edge. Print the test sheet first: backs only line up if the printer feeds straight.' : 'Print on one side.',
    s.marks ? 'Cut along the marks at the edges with a guillotine, or a craft knife and metal ruler: all the cuts one way first, then the other.' : 'Cut along the card edges.',
  ];
  return {
    job: 'cards', settings: s, sheet: { w: round(W, 2), h: round(H, 2), paper: s.paper, landscape: grid.landscape },
    flip, duplex: twoSided, sides, decisions, warnings, steps,
    counts: { pages: real.length, perSheet: count, sheets: sheets.length, cards: filled, rows, cols, designs: designs.length, widthMm: round(ptToMm(w), 1), heightMm: round(ptToMm(h), 1) },
    headline: count + (count === 1 ? ' card' : ' cards') + ' to a sheet, ' + plural(sheets.length, 'sheet') + '.',
    finished: sizeText,
  };
}
