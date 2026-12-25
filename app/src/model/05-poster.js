// ------------------------------------------------------------------ posters across several sheets
const POSTER_DEFAULTS = {
  page: 0, size: 'A2', widthMm: 0, paper: 'A4', orientation: 'auto',
  overlap: 10, edge: 5, marks: true, labels: true, key: true,
};

function tileName(r, c) {
  let letters = '';
  let x = r;
  do { letters = String.fromCharCode(65 + (x % 26)) + letters; x = Math.floor(x / 26) - 1; } while (x >= 0);
  return letters + (c + 1);
}

// How many sheets across and down for a finished size, with overlaps.
function tileCount(len, printable, overlap) {
  if (len <= printable + 0.01) return 1;
  return Math.ceil((len - overlap) / (printable - overlap) - 1e-9);
}

function posterSize(page, s) {
  const shown = shownSize(page);
  if (Number(s.widthMm) > 0) {
    const k = mmToPt(Number(s.widthMm)) / shown.w;
    return { k, w: shown.w * k, h: shown.h * k, shown };
  }
  let [sw, sh] = POSTER_SIZES[s.size] || POSTER_SIZES.A2;
  if (shown.w > shown.h) { const t = sw; sw = sh; sh = t; }
  const k = Math.min(sw / shown.w, sh / shown.h);
  return { k, w: shown.w * k, h: shown.h * k, shown };
}

function posterPlan(pages, settings) {
  const s = Object.assign({}, POSTER_DEFAULTS, settings || {});
  if (!PAPER[s.paper]) s.paper = 'A4';
  const decisions = []; const warnings = [];
  const real = pages.filter((p) => p.kind !== 'blank');
  let idx = Math.max(0, Math.min(pages.length - 1, Math.floor(Number(s.page) || 0)));
  if (pages[idx] && pages[idx].kind === 'blank' && real.length) idx = pages.indexOf(real[0]);
  const page = pages[idx];
  const size = posterSize(page, s);
  const e = mmToPt(Math.max(0, Number(s.edge) || 0));
  let o = mmToPt(Math.max(0, Number(s.overlap) || 0));
  const orientations = s.orientation === 'portrait' ? [false] : (s.orientation === 'landscape' ? [true] : [false, true]);
  let best = null;
  orientations.forEach((landscape) => {
    const { w: W, h: H } = sheetSize(s.paper, landscape);
    const pw = W - 2 * e; const ph = H - 2 * e;
    if (pw <= o || ph <= o) return;
    const cols = tileCount(size.w, pw, o);
    const rows = tileCount(size.h, ph, o);
    if (!best || cols * rows < best.cols * best.rows) best = { landscape, W, H, pw, ph, cols, rows };
  });
  if (!best) {
    // the overlap leaves no room on the sheet: print without one rather than fail
    warnings.push({ level: 'look', code: 'overlap-too-big', text: 'An overlap of ' + Math.round(ptToMm(o)) + ' mm leaves no room on the sheet, so the sheets are printed edge to edge with no overlap.' });
    o = 0;
    orientations.forEach((landscape) => {
      const { w: W, h: H } = sheetSize(s.paper, landscape);
      const pw = W - 2 * e; const ph = H - 2 * e;
      if (pw <= 1 || ph <= 1) return;
      const cols = tileCount(size.w, pw, o); const rows = tileCount(size.h, ph, o);
      if (!best || cols * rows < best.cols * best.rows) best = { landscape, W, H, pw, ph, cols, rows };
    });
  }
  if (!best) throw new Error("The printer's blank edge is bigger than the paper.");
  const { landscape, W, H, pw, ph, cols, rows } = best;
  // a poster only a little bigger than the printable part of one sheet is shrunk to fit it
  if (cols * rows > 1) {
    let one = null;
    orientations.forEach((ls) => {
      const { w: W1, h: H1 } = sheetSize(s.paper, ls);
      const k1 = Math.min((W1 - 2 * e) / size.w, (H1 - 2 * e) / size.h);
      if (k1 >= 0.94 && (!one || k1 > one.k1)) one = { ls, k1 };
    });
    if (one) {
      decisions.push({ code: 'shrunk-to-one', text: 'At full size it would just miss one sheet, so it is printed at ' + pct(one.k1) + ' to fit on one with nothing to glue.' });
      size.k *= one.k1; size.w *= one.k1; size.h *= one.k1;
      const { w: W1, h: H1 } = sheetSize(s.paper, one.ls);
      Object.assign(best, { landscape: one.ls, W: W1, H: H1, pw: W1 - 2 * e, ph: H1 - 2 * e, cols: 1, rows: 1 });
    }
  }
  return posterSheets(page, idx, s, size, best, e, o, real, decisions, warnings);
}

function posterSheets(page, idx, s, size, best, e, o, real, decisions, warnings) {
  const { landscape, W, H, pw, ph, cols, rows } = best;
  const sides = [];
  let sheetNo = 0;
  const tiles = rows * cols;
  if (s.key && tiles > 1) {
    sheetNo += 1;
    const keyMarks = [];
    const kx = mmToPt(15); const ky = mmToPt(70);
    const area = [kx, ky, W - 2 * kx, H - ky - mmToPt(40)];
    const fit = fitPage(page, area, { turn: 'never', fit: 'fit' });
    const kscale = fit.scale / size.k; // sheet points per poster point
    const [px, py] = fit.placed;
    const tilesW = cols * pw - (cols - 1) * o; const tilesH = rows * ph - (rows - 1) * o;
    // tile outlines over the miniature
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        const x0 = c * (pw - o); const yTop = r * (ph - o);
        const rw = Math.min(pw, size.w - x0); const rh = Math.min(ph, size.h - yTop);
        const bx = px + x0 * kscale; const by = py + (size.h - yTop - rh) * kscale;
        keyMarks.push(rect(bx, by, rw * kscale, rh * kscale, { c: 'm', w: 0.8 }));
        keyMarks.push(text(bx + (rw * kscale) / 2, by + (rh * kscale) / 2 - 5, 14, tileName(r, c), { a: 'center', c: 'm', b: true }));
      }
    }
    keyMarks.push(text(kx, H - mmToPt(20), 16, 'Poster key', { b: true }));
    keyMarks.push(text(kx, H - mmToPt(27), 10, plural(rows, 'row') + ' of ' + plural(cols, 'sheet') + ', ' + Math.round(ptToMm(size.w)) + ' x ' + Math.round(ptToMm(size.h)) + ' mm when put together.', { c: 'g' }));
    const keySteps = [
      '1  Trim each sheet along its dashed line (left and top edges only; the first column and top row keep theirs).',
      '2  Lay the sheets out by their letters and numbers, as above.',
      '3  Slide each trimmed edge over its neighbour until the pictures meet, then tape it from the back.',
    ];
    keySteps.forEach((t, i) => keyMarks.push(text(kx, mmToPt(55) - i * mmToPt(7), 9.5, t)));
    if (tilesW < size.w - 0.5 || tilesH < size.h - 0.5) keyMarks.push(text(kx, mmToPt(28), 8, 'Some of the poster falls outside the sheets.', { c: 'm' }));
    sides.push({ sheet: sheetNo, section: 1, face: 'front', part: 'key', title: 'Key sheet',
      items: [Object.assign(placeItem(idx, page, area, { turn: 'never', fit: 'fit' }), { key: true })], marks: keyMarks });
  }
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      sheetNo += 1;
      const x0 = c * (pw - o); const yTop = r * (ph - o);
      const rw = Math.min(pw, size.w - x0); const rh = Math.min(ph, size.h - yTop);
      const md = compose(translate(e - x0, H - e - size.h + yTop), scaleBy(size.k));
      const m = multiply(md, displayMatrix(page.w, page.h, page.rotate || 0));
      const clip = [e, H - e - rh, rw, rh];
      const item = { page: idx, m: roundMatrix(m), md: roundMatrix(md), scale: round(size.k, 4), turned: false,
        placed: clip.map((v) => round(v, 3)), cell: clip.map((v) => round(v, 3)), clip: clip.map((v) => round(v, 3)), tile: tileName(r, c) };
      const marks = [];
      const name = tileName(r, c);
      if (s.marks) {
        if (c > 0) marks.push(line(e + o, H - e, e + o, H - e - rh, { c: 'm', w: 0.6, dash: [4, 3] }));
        if (r > 0) marks.push(line(e, H - e - o, e + rw, H - e - o, { c: 'm', w: 0.6, dash: [4, 3] }));
        // corner ticks where the neighbour's edge will sit
        const t = mmToPt(3);
        if (c < cols - 1) { marks.push(line(e + rw - o, H - e, e + rw - o, H - e - t, { c: 'g' })); marks.push(line(e + rw - o, H - e - rh, e + rw - o, H - e - rh + t, { c: 'g' })); }
        if (r < rows - 1) { marks.push(line(e, H - e - rh + o, e + t, H - e - rh + o, { c: 'g' })); marks.push(line(e + rw, H - e - rh + o, e + rw - t, H - e - rh + o, { c: 'g' })); }
      }
      if (s.labels && tiles > 1) {
        // the label goes in a strip that is cut off or hidden under the next sheet
        const lbl = name + '  (row ' + (r + 1) + ', column ' + (c + 1) + ')';
        if (c > 0) marks.push(text(e + o / 2 + 3, H - e - mmToPt(6), 7, lbl, { c: 'm', r: 270 }));
        else if (r > 0) marks.push(text(e + mmToPt(4), H - e - o / 2 - 2.5, 7, lbl, { c: 'm' }));
        else if (cols > 1) marks.push(text(e + rw - o / 2 + 3, H - e - mmToPt(6), 7, lbl, { c: 'm', r: 270 }));
        else marks.push(text(e + mmToPt(4), H - e - rh + o / 2 - 2.5, 7, lbl, { c: 'm' }));
      }
      sides.push({ sheet: sheetNo, section: 1, face: 'front', part: 'tile', items: [item], marks, title: 'Sheet ' + name });
    }
  }
  // resolution of the picture once enlarged
  const facts = page.facts || {};
  let dpi = null;
  if (facts.imgPx && facts.imgPx[0] > 0) {
    const share = facts.imgShare > 0 ? facts.imgShare : 1;
    dpi = facts.imgPx[0] / ((size.w * share) / 72);
    if (dpi < 60) warnings.push({ level: 'fix', code: 'low-res', text: 'The picture is ' + facts.imgPx[0] + ' pixels wide, which is only about ' + Math.round(dpi) + ' dots per inch at this size: it will look blocky even from a few steps back. A smaller poster, or a bigger original, will look better.' });
    else if (dpi < 110) warnings.push({ level: 'look', code: 'soft', text: 'The picture works out at about ' + Math.round(dpi) + ' dots per inch at this size: fine from a couple of metres, a little soft up close.' });
    else decisions.push({ code: 'res', text: 'The picture has enough detail for this size (about ' + Math.round(dpi) + ' dots per inch).' });
  } else if (page.kind === 'pdf') {
    decisions.push({ code: 'vector', text: 'This page is made of text and shapes, which stay sharp at any size.' });
  }
  decisions.push({ code: 'poster', text: 'Page ' + (idx + 1) + ' is enlarged ' + round(size.k, 2) + ' times to ' + Math.round(ptToMm(size.w)) + ' x ' + Math.round(ptToMm(size.h)) + ' mm, on ' +
    plural(tiles, 'sheet') + ' of ' + PAPER[s.paper].label + ' (' + rows + ' down, ' + cols + ' across, ' + (landscape ? 'landscape' : 'portrait') + ') with ' + Math.round(ptToMm(o)) + ' mm overlaps to glue.' });
  if (real.length > 1) decisions.push({ code: 'one-page', text: 'A poster is made from one page; the other ' + (real.length - 1) + ' are left out. Choose which page to enlarge if it is not the first.' });
  // a last column or row holding only a thin strip: a slightly smaller poster saves those sheets
  const stripW = cols > 1 ? size.w - ((cols - 1) * (pw - o) + o) : null;
  const stripH = rows > 1 ? size.h - ((rows - 1) * (ph - o) + o) : null;
  let kFit = 1;
  if (stripW !== null && stripW < mmToPt(30)) kFit = Math.min(kFit, ((cols - 1) * (pw - o) + o) / size.w);
  if (stripH !== null && stripH < mmToPt(30)) kFit = Math.min(kFit, ((rows - 1) * (ph - o) + o) / size.h);
  if (kFit < 1 && kFit >= 0.85) {
    const nw = size.w * kFit * 0.999; const nh = size.h * kFit * 0.999;
    const fewer = tileCount(nw, pw, o) * tileCount(nh, ph, o);
    const thin = stripW !== null && stripW < mmToPt(30) ? stripW : stripH;
    if (fewer < tiles) warnings.push({ level: 'note', code: 'sliver', text: 'The last ' + (thin === stripW ? 'column' : 'row') + ' of sheets carries only a ' + Math.round(ptToMm(thin)) + ' mm strip. A poster ' + Math.ceil((1 - kFit) * 100) + '% smaller (' +
      Math.floor(ptToMm(nw)) + ' mm wide) would need ' + fewer + ' sheets instead of ' + tiles + '.' });
  }
  if (tiles > 24) warnings.push({ level: 'look', code: 'many-sheets', text: tiles + ' sheets is a lot to line up. A3 paper, or a smaller size, would need fewer.' });
  const steps = [
    'Print at actual size (100%) on one side only.',
    'Paper: ' + PAPER[s.paper].label + ', ' + (landscape ? 'landscape' : 'portrait') + '.',
    tiles > 1 ? 'Use the key sheet to lay the sheets out by their labels (A1 is the top left).' : 'It fits on one sheet: no trimming needed.',
    tiles > 1 ? 'Trim along each dashed magenta line, slide that edge over its neighbour until the picture lines up, and tape it from the back.' : '',
  ].filter(Boolean);
  return {
    job: 'poster', settings: s, sheet: { w: round(W, 2), h: round(H, 2), paper: s.paper, landscape },
    flip: null, duplex: false, sides, decisions, warnings, steps,
    counts: { pages: 1, sheets: sides.length, tiles, rows, cols, widthMm: round(ptToMm(size.w), 1), heightMm: round(ptToMm(size.h), 1), dpi: dpi ? Math.round(dpi) : null },
    headline: Math.round(ptToMm(size.w)) + ' x ' + Math.round(ptToMm(size.h)) + ' mm on ' + plural(tiles, 'sheet') + '.',
    finished: Math.round(ptToMm(size.w)) + ' x ' + Math.round(ptToMm(size.h)) + ' mm',
  };
}
