// ------------------------------------------------------------------ marks drawn on sheets
// colours: 'k' black, 'g' grey, 'm' magenta, 'c' cyan
function line(x1, y1, x2, y2, o) {
  o = o || {};
  return { t: 'line', x1: round(x1, 3), y1: round(y1, 3), x2: round(x2, 3), y2: round(y2, 3), w: o.w || 0.4, c: o.c || 'k', dash: o.dash || null };
}
function text(x, y, size, str, o) {
  o = o || {};
  return { t: 'text', x: round(x, 3), y: round(y, 3), s: size, text: str, a: o.a || 'left', c: o.c || 'k', r: o.r || 0, b: !!o.b };
}
function rect(x, y, w, h, o) {
  o = o || {};
  return { t: 'rect', x: round(x, 3), y: round(y, 3), w: round(w, 3), h: round(h, 3), lw: o.w || 0.4, c: o.c || 'g', fill: o.fill || null };
}
function placeItem(pageIndex, page, cell, opts, extra) {
  const fit = fitPage(page, cell, opts);
  return Object.assign({
    page: pageIndex, m: roundMatrix(fit.m), md: roundMatrix(fit.md), scale: round(fit.scale, 4),
    turned: fit.turned, placed: fit.placed.map((v) => round(v, 3)), cell: cell.map((v) => round(v, 3)), clip: null,
  }, extra || {});
}
function blankItem(cell, extra) {
  return Object.assign({ page: -1, m: null, md: null, scale: 0, turned: false, placed: cell.map((v) => round(v, 3)), cell: cell.map((v) => round(v, 3)), clip: null }, extra || {});
}
// Turn a whole side of a sheet half way round (for printers that only flip on the long edge).
function halfTurnSide(side, W, H) {
  const T = halfTurnMatrix(W, H);
  side.items = side.items.map((it) => {
    const out = Object.assign({}, it);
    if (it.m) { out.m = roundMatrix(multiply(T, it.m)); out.md = roundMatrix(multiply(T, it.md)); }
    const [x, y, w, h] = it.placed;
    out.placed = [round(W - x - w, 3), round(H - y - h, 3), w, h];
    const [cx, cy, cw, ch] = it.cell;
    out.cell = [round(W - cx - cw, 3), round(H - cy - ch, 3), cw, ch];
    if (it.clip) { const [kx, ky, kw, kh] = it.clip; out.clip = [round(W - kx - kw, 3), round(H - ky - kh, 3), kw, kh]; }
    return out;
  });
  side.marks = side.marks.map((mk) => {
    if (mk.t === 'line') return Object.assign({}, mk, { x1: round(W - mk.x1, 3), y1: round(H - mk.y1, 3), x2: round(W - mk.x2, 3), y2: round(H - mk.y2, 3) });
    if (mk.t === 'rect') return Object.assign({}, mk, { x: round(W - mk.x - mk.w, 3), y: round(H - mk.y - mk.h, 3) });
    if (mk.t === 'text') return Object.assign({}, mk, { x: round(W - mk.x, 3), y: round(H - mk.y, 3), r: (mk.r + 180) % 360 });
    return mk;
  });
  side.turnedHalf = true;
  return side;
}

function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
// "4, 7 and 9", or for a long list "4, 7, 9, 12, 15, 20 and 19 more", always in page order.
function listNums(nums) {
  nums = nums.slice().sort((a, b) => a - b);
  if (nums.length > 8) return nums.slice(0, 6).join(', ') + ' and ' + (nums.length - 6) + ' more';
  if (nums.length <= 1) return nums.join('');
  return nums.slice(0, -1).join(', ') + ' and ' + nums[nums.length - 1];
}
function pct(x) { return Math.round(x * 100) + '%'; }

// ------------------------------------------------------------------ booklets
const BOOKLET_DEFAULTS = {
  paper: 'A4', blanks: 'auto', rtl: false, section: 0, cover: 'same', marks: true,
  edge: 4, fit: 'fit', turn: 'auto', creep: false, thickness: 0.1, longEdgeOnly: false,
};

// The order pages sit in, with blank pages added to reach a multiple of four.
function bookletSequence(n, where) {
  const N = Math.max(4, Math.ceil(n / 4) * 4);
  const b = N - n;
  const blanks = [];
  for (let i = 0; i < b; i += 1) blanks.push(-1);
  const all = [];
  for (let i = 0; i < n; i += 1) all.push(i);
  let w = where;
  if (w === 'auto') w = n >= 6 ? 'before-back' : 'end';
  if (b === 0) return { seq: all, N, b, where: w };
  if (w === 'before-back' && n >= 2) return { seq: all.slice(0, n - 1).concat(blanks, [n - 1]), N, b, where: w };
  if (w === 'after-cover' && n >= 2) return { seq: [0].concat(blanks, all.slice(1)), N, b, where: w };
  return { seq: all.concat(blanks), N, b, where: 'end' };
}

// Which booklet pages sit on sheet j of a section of L pages (0-based positions).
function bookletSheetPositions(L, j, rtl) {
  let front = [L - 1 - 2 * j, 2 * j];
  let back = [2 * j + 1, L - 2 - 2 * j];
  if (rtl) { front = [front[1], front[0]]; back = [back[1], back[0]]; }
  return { front, back };
}

function bookletPlan(pages, settings) {
  const s = Object.assign({}, BOOKLET_DEFAULTS, settings || {});
  if (!PAPER[s.paper]) s.paper = 'A4';
  const n = pages.length;
  const sheet = sheetSize(s.paper, true);
  const W = sheet.w; const H = sheet.h;
  const e = mmToPt(Math.max(0, Number(s.edge) || 0));
  const decisions = []; const warnings = [];
  const { seq, N, b, where } = bookletSequence(n, s.blanks);
  const totalSheets = N / 4;
  const per = Number(s.section) > 0 ? Math.max(1, Math.min(Math.floor(Number(s.section)), totalSheets)) : totalSheets;
  const sections = [];
  for (let start = 0; start < N; start += per * 4) sections.push(seq.slice(start, Math.min(N, start + per * 4)));
  const leftCell = [e, e, W / 2 - e, H - 2 * e];
  const rightCell = [W / 2, e, W / 2 - e, H - 2 * e];
  const creepStep = s.creep ? mmToPt(Number(s.thickness) || 0.1) : 0;
  const sides = [];
  let sheetNo = 0;
  let maxCreep = 0;
  sections.forEach((chunk, k) => {
    const L = chunk.length;
    const m = L / 4;
    const offset = k * per * 4;
    for (let j = 0; j < m; j += 1) {
      sheetNo += 1;
      const pos = bookletSheetPositions(L, j, s.rtl);
      const shift = creepStep * j;
      if (shift > maxCreep) maxCreep = shift;
      const part = (s.cover === 'separate' && sections.length === 1 && totalSheets > 1) ? (j === 0 ? 'cover' : 'inside') : 'all';
      ['front', 'back'].forEach((face) => {
        const pair = pos[face];
        const items = pair.map((p, lr) => {
          // creep pushes inner pages towards the fold, into their own inner margin, which is
          // clipped at the fold so nothing reaches the facing page
          const cell = lr === 0
            ? [leftCell[0] + shift, leftCell[1], leftCell[2], leftCell[3]]
            : [rightCell[0] - shift, rightCell[1], rightCell[2], rightCell[3]];
          const half = lr === 0 ? [0, 0, W / 2, H] : [W / 2, 0, W / 2, H];
          const src = chunk[p];
          const num = offset + p + 1;
          if (src < 0 || pages[src].kind === 'blank') return blankItem(cell, { num, side: lr === 0 ? 'left' : 'right' });
          // pages sit against the fold, as in any bound book, and never spill onto the other half
          const it = placeItem(src, pages[src], cell, { turn: s.turn, fit: s.fit, align: lr === 0 ? 'right' : 'left' }, { num, side: lr === 0 ? 'left' : 'right' });
          if (s.fit === 'actual' || shift > 0) it.clip = half.map((v) => round(v, 3));
          return it;
        });
        const marks = [];
        if (s.marks && face === 'front') {
          const len = mmToPt(4);
          marks.push(line(W / 2, H - e, W / 2, H - e - len, { c: 'g', w: 0.5 }));
          marks.push(line(W / 2, e, W / 2, e + len, { c: 'g', w: 0.5 }));
        }
        let side = { sheet: sheetNo, section: k + 1, face, part, items, marks, title: 'Sheet ' + sheetNo + ', ' + face };
        if (face === 'back' && s.longEdgeOnly) side = halfTurnSide(side, W, H);
        sides.push(side);
      });
    }
  });

  // what was decided
  const realItems = [];
  sides.forEach((sd) => sd.items.forEach((it) => { if (it.page >= 0) realItems.push(it); }));
  const scales = realItems.map((it) => it.scale);
  const minScale = scales.length ? Math.min.apply(null, scales) : 1;
  const maxScale = scales.length ? Math.max.apply(null, scales) : 1;
  const typical = typicalSize(pages);
  const half = { w: W / 2, h: H };
  decisions.push({ code: 'fit', text: 'Each ' + nameSize(typical.w, typical.h).replace(/ portrait| landscape/, '') + ' page is printed at ' + pct(minScale) +
    (Math.abs(maxScale - minScale) > 0.02 ? ' to ' + pct(maxScale) : '') + ' to fill half a sheet (' + nameSize(half.w, half.h).replace(/ portrait| landscape/, '') + ').' });
  if (b > 0) {
    const whereText = where === 'before-back' ? 'before the back cover' : (where === 'after-cover' ? 'inside the front cover' : 'at the end');
    decisions.push({ code: 'blanks', text: plural(n, 'page') + (n === 1 ? ' makes a ' : ' make a ') + N + '-page booklet, so ' + (b === 1 ? 'a blank page goes ' : b + ' blank pages go ') + whereText + '.' });
  } else {
    decisions.push({ code: 'blanks', text: plural(n, 'page') + ' is a multiple of four, so no blank pages are needed.' });
  }
  const turned = [];
  sides.forEach((sd) => sd.items.forEach((it) => { if (it.turned) turned.push(it.page + 1); }));
  turned.sort((a, b) => a - b);
  if (turned.length) {
    decisions.push({ code: 'turned', pages: turned, text: (turned.length === 1 ? 'Page ' + turned[0] + ' is' : 'Pages ' + listNums(turned) + ' are') +
      ' landscape, so ' + (turned.length === 1 ? 'it is' : 'they are') + ' turned a quarter turn to fill ' + (turned.length === 1 ? 'its' : 'their') + ' half of the sheet. Readers turn the booklet to read ' + (turned.length === 1 ? 'it' : 'them') + '.' });
  }
  if (maxScale - minScale > 0.06) {
    warnings.push({ level: 'look', code: 'mixed-scale', text: 'The pages are not all the same size, so they print at different scales (' + pct(minScale) + ' to ' + pct(maxScale) + '). Text on the smaller-scaled pages will look smaller.' });
  }
  if (sections.length > 1) {
    decisions.push({ code: 'sections', text: 'Printed in ' + sections.length + ' sections of up to ' + plural(per, 'sheet') + '. Fold each section on its own, stack them in order and bind them along the spine.' });
  }
  if (per > 12 && sections.length === 1) {
    warnings.push({ level: per > 20 ? 'fix' : 'look', code: 'thick', text: plural(per, 'sheet') + ' folded together is thick: ordinary 80 gsm paper folds neatly up to about 12 sheets, and a long-arm stapler reaches through about 20.' +
      ' Printing it in sections of 4 to 8 sheets lets you bind it like a paperback, or print it as two booklets.' });
  }
  if (s.creep) {
    decisions.push({ code: 'creep', text: 'Pages on inner sheets move up to ' + round(ptToMm(maxCreep), 1) + ' mm towards the fold (into their inner margin), so the outer margins match once the edges are trimmed.' });
  } else if (per >= 8) {
    warnings.push({ level: 'note', code: 'creep-hint', text: 'With ' + per + ' sheets folded together, the inner pages stick out a little at the open edge. If you will trim that edge, allow for the paper\'s thickness (creep).' });
  }
  const coverSeparate = sides.some((sd) => sd.part === 'cover');
  if (coverSeparate) decisions.push({ code: 'cover', text: 'The cover sheet (pages 1, 2, ' + (N - 1) + ' and ' + N + ') is saved as its own file so you can print it on card.' });
  if (s.rtl) decisions.push({ code: 'rtl', text: 'Laid out to open from the right, for right-to-left reading.' });
  if (e === 0) warnings.push({ level: 'look', code: 'no-edge', text: 'Most home printers cannot print the last 3 to 5 mm at the edge of the paper, so anything that close to the edge may be lost.' });

  const flip = s.longEdgeOnly ? 'long' : 'short';
  const steps = [
    'Print at actual size (100%), not "Fit" or "Shrink to page".',
    'Paper: ' + PAPER[s.paper].label + '. The sheets are laid out landscape; most printers turn them for you.',
    'Print on both sides and flip on the ' + flip + ' edge' + (s.longEdgeOnly ? ' (the backs are already turned round to suit).' : '.'),
    sections.length > 1
      ? 'Keep each section together in order. Fold each one in half so its lowest page number is on the outside.'
      : 'Keep the sheets in the order they come out, and fold the stack in half so page 1 is on the outside.',
    sections.length > 1
      ? 'Stack the folded sections in order, clamp them, and glue, sew or clip along the spine.'
      : (per <= 20
        ? 'Staple twice through the fold, about a quarter of the way in from each end. No long-arm stapler? Open an ordinary one flat, push the staples through from the outside into an eraser, then bend the legs flat.'
        : 'This is too thick to staple through the fold: use a binding clip or sew it, or print it in sections.'),
  ];
  return {
    job: 'booklet', settings: s, sheet: { w: round(W, 2), h: round(H, 2), paper: s.paper, landscape: true },
    flip, duplex: true, sides, decisions, warnings, steps,
    counts: { pages: n, bookletPages: N, blanks: b, sheets: totalSheets, sections: sections.length, sides: sides.length },
    headline: plural(n, 'page') + (n === 1 ? ' folds' : ' fold') + ' into ' + plural(totalSheets, 'sheet') + '.',
    finished: nameSize(W / 2, H),
  };
}
