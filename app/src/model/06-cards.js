// ------------------------------------------------------------------ cards, tickets and flyers to cut out
const CARD_DEFAULTS = {
  paper: 'A4', size: 'auto', widthMm: 0, heightMm: 0, backs: 'auto', mode: 'auto', copies: 1,
  gap: 0, marks: true, edge: 5, cutStack: false,
  numbered: false, numberFrom: 1, numberCount: 0, numberDigits: 3, numberPrefix: 'No. ', numberAt: 'bottom-right', numberSize: 11, numberPanel: true,
};
const NUMBER_PLACES = ['bottom-right', 'bottom-left', 'top-right', 'top-left', 'both-ends'];

// A ticket number as printed: 'No. 007'.
function ticketNumber(n, s) {
  const digits = Math.max(0, Math.min(8, Math.floor(Number(s.numberDigits) || 0)));
  let t = String(n);
  while (t.length < digits) t = '0' + t;
  return String(s.numberPrefix || '') + t;
}

// Roughly how wide a number prints in Helvetica Bold (for the white panel behind it).
const BOLD_WIDTHS = { ' ': 278, '.': 278, ',': 278, '-': 333, '#': 556, ':': 333, '/': 278, N: 722, o: 611 };
function numberWidth(str, size) {
  let w = 0;
  for (const ch of str) w += /[0-9]/.test(ch) ? 556 : (BOLD_WIDTHS[ch] || 667);
  return (w * size) / 1000;
}
// The white panel behind a number, on the sheet, for upright or quarter-turned text.
function numberPanel(px, py, width, size, align, turned) {
  const pad = mmToPt(1);
  const along0 = align === 'right' ? -width : 0;
  if (!turned) return rect(px + along0 - pad, py - size * 0.22 - pad, width + 2 * pad, size * 0.95 + 2 * pad, { c: 'g', w: 0.3, fill: 'w' });
  return rect(px - size * 0.73 - pad, py + along0 - pad, size * 0.95 + 2 * pad, width + 2 * pad, { c: 'g', w: 0.3, fill: 'w' });
}

function invert(m) {
  const det = m[0] * m[3] - m[1] * m[2];
  return [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det];
}

// Where a number goes: a corner (or both ends) of the ticket's whole slot, the way up the
// design reads, inset far enough to miss the printer's blank edge. Points are in the
// design's own (shown page) coordinates, so they turn with a turned design.
function numberAnchors(page, it, s, insetMm) {
  const inv = invert(it.md);
  const [cx, cy, cw, ch] = it.cell;
  const corners = [[cx, cy], [cx + cw, cy], [cx, cy + ch], [cx + cw, cy + ch]].map(([x, y]) => applyTo(inv, x, y));
  const x0 = Math.min.apply(null, corners.map((c) => c[0])); const x1 = Math.max.apply(null, corners.map((c) => c[0]));
  const y0 = Math.min.apply(null, corners.map((c) => c[1])); const y1 = Math.max.apply(null, corners.map((c) => c[1]));
  const inset = mmToPt(insetMm || 3) / it.scale;
  const size = (Number(s.numberSize) || 11) / it.scale;
  const top = y1 - inset - size * 0.75;
  const at = NUMBER_PLACES.indexOf(s.numberAt) >= 0 ? s.numberAt : 'bottom-right';
  if (at === 'both-ends') return [[x0 + inset, y0 + inset, 'left'], [x1 - inset, y0 + inset, 'right']];
  const x = /right/.test(at) ? x1 - inset : x0 + inset;
  const y = /top/.test(at) ? top : y0 + inset;
  return [[x, y, /right/.test(at) ? 'right' : 'left']];
}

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
  const numbered = !!s.numbered;
  const mode = numbered ? 'sequence' : (s.mode === 'auto' ? (designs.length === 1 ? 'repeat' : 'sequence') : s.mode);
  const copies = Math.max(1, Math.floor(Number(s.copies) || 1));
  const first = Math.floor(Number(s.numberFrom) || 0);
  const gridW = cols * w + (cols - 1) * gap; const gridH = rows * h + (rows - 1) * gap;
  const x0 = (W - gridW) / 2; const y0 = (H - gridH) / 2;
  const cellAt = (r, c) => [x0 + c * (w + gap), y0 + gridH - (r + 1) * h - r * gap, w, h];
  // sheets: each is a list of design indices by cell (or -1 for empty)
  const sheets = [];
  const numbers = [];
  if (numbered) {
    // numbered tickets: one slot per ticket, designs taken in turn
    const total = Number(s.numberCount) > 0 ? Math.min(5000, Math.floor(Number(s.numberCount))) : count * copies;
    const S = Math.max(1, Math.ceil(total / count));
    for (let i = 0; i < S; i += 1) { const cells = []; const nums = []; for (let j = 0; j < count; j += 1) { cells.push(-1); nums.push(null); } sheets.push(cells); numbers.push(nums); }
    for (let i = 0; i < total; i += 1) {
      const si = s.cutStack ? i % S : Math.floor(i / count);
      const ci = s.cutStack ? Math.floor(i / S) : i % count;
      sheets[si][ci] = i % designs.length;
      numbers[si][ci] = first + i;
    }
  } else if (mode === 'repeat') {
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
      const it = placeItem(d.front, pages[d.front], cell, { turn: 'auto', fit: 'fit' }, { num: d.front + 1 });
      front.items.push(it);
      if (numbered && numbers[si][i] !== null) {
        it.ticket = numbers[si][i];
        // on sheets filled edge to edge, keep numbers clear of the printer's blank edge
        const insetMm = flush ? Math.max(3, (Number(s.edge) || 0) + 1.5) : 3;
        numberAnchors(pages[d.front], it, s, insetMm).forEach(([ax, ay, align]) => {
          const [px, py] = applyTo(it.md, ax, ay);
          const size = Number(s.numberSize) || 11;
          if (s.numberPanel) front.marks.push(numberPanel(px, py, numberWidth(ticketNumber(numbers[si][i], s), size), size, align, it.turned));
          front.marks.push(text(px, py, Number(s.numberSize) || 11, ticketNumber(numbers[si][i], s), { a: align, r: it.turned ? 90 : 0, b: true }));
        });
        // a ticket and its stub: where the design leaves room at the ends, a dashed line shows where to tear or cut
        if (s.numberAt === 'both-ends') {
          const [px, py, pw, ph] = it.placed; const [cx, cy, cw, ch] = it.cell;
          if (!it.turned && px - cx >= mmToPt(12)) { front.marks.push(line(px, cy, px, cy + ch, { c: 'g', w: 0.4, dash: [2, 2] })); front.marks.push(line(px + pw, cy, px + pw, cy + ch, { c: 'g', w: 0.4, dash: [2, 2] })); }
          if (it.turned && py - cy >= mmToPt(12)) { front.marks.push(line(cx, py, cx + cw, py, { c: 'g', w: 0.4, dash: [2, 2] })); front.marks.push(line(cx, py + ph, cx + cw, py + ph, { c: 'g', w: 0.4, dash: [2, 2] })); }
        }
      }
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
    decisions.push({ code: 'flush', text: 'These fill the sheet edge to edge, so the cuts run through the middle. The ' + Math.round(Number(s.edge) || 0) + ' mm the printer leaves blank at the paper\'s edge falls on the outer edge of the cards round the outside, so keep anything important that far in from a card\'s edge.' });
    const edgeInk = real.some((i) => { const ink = (pages[i].facts || {}).ink; const m = mmToPt(Math.max(0, Number(s.edge) || 0)) / Math.max(w, h); return ink && (ink[0] < m || ink[1] < m || ink[2] > 1 - m || ink[3] > 1 - m); });
    if (edgeInk) warnings.push({ level: 'look', code: 'flush-edge', text: 'The design has something within ' + Math.round(Number(s.edge) || 0) + ' mm of its edge, which the printer may leave off on the outer cards. A gap of 2 mm or more between cards keeps every card whole, at the cost of fewer to a sheet.' });
  }
  if (!shrunk && Number(s.gap) > 0) {
    const tight = cardGrid(size.w, size.h, Object.assign({}, s, { gap: 0 }));
    if (tight.count > count) {
      const lose = tight.flush && real.some((i) => { const ink = (pages[i].facts || {}).ink; const m = mmToPt(Math.max(0, Number(s.edge) || 0)) / Math.max(tight.w, tight.h); return ink && (ink[0] < m || ink[1] < m || ink[2] > 1 - m || ink[3] > 1 - m); });
      warnings.push({ level: lose ? 'note' : 'look', code: 'gap-costs', text: 'With no gap between cards, ' + tight.count + ' would fit on each sheet instead of ' + count + (tight.flush ? ', edge to edge' : '') +
        (lose ? ', but the printer\'s blank edge would cut into the design of the outer cards.' : '.') });
    }
  }
  if (twoSided) decisions.push({ code: 'backs', text: 'Every second page is the back of the card before it. The backs are placed in mirrored columns so they line up when the sheet is turned over.' });
  if (mode === 'repeat') decisions.push({ code: 'repeat', text: designs.length === 1 ? 'The card is repeated to fill the sheet.' : 'Each design fills its own sheet.' });
  else if (!numbered) decisions.push({ code: 'sequence', text: plural(designs.length * copies, 'card') + ' in order across ' + plural(sheets.length, 'sheet') + (filled < sheets.length * count ? ', with ' + (sheets.length * count - filled) + ' spaces left empty' : '') + '.' });
  if (numbered && filled) {
    const last = first + filled - 1;
    decisions.push({ code: 'numbered', text: 'Numbered ' + ticketNumber(first, s) + ' to ' + ticketNumber(last, s) + ', ' + (s.numberAt === 'both-ends' ? 'at both ends of each ticket (the ticket and its stub)' : 'at the ' + String(NUMBER_PLACES.indexOf(s.numberAt) >= 0 ? s.numberAt : 'bottom-right').replace('-', ' ') + ' of each ticket') + '.' });
    if (!s.cutStack && sheets.length > 1) warnings.push({ level: 'note', code: 'number-order', text: 'Turn on cut-and-stack order and, once the stack is cut, each pile runs in number order.' });
  }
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
    headline: numbered ? plural(filled, 'numbered ticket') + ' on ' + plural(sheets.length, 'sheet') + '.' : count + (count === 1 ? ' card' : ' cards') + ' to a sheet, ' + plural(sheets.length, 'sheet') + '.',
    finished: sizeText,
  };
}
