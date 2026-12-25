// ------------------------------------------------------------------ units, paper and matrices
// Everything is measured in PDF points (1/72 inch). Matrices are PDF style
// [a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f.

const PT_PER_MM = 72 / 25.4;
const mmToPt = (mm) => mm * PT_PER_MM;
const ptToMm = (pt) => pt / PT_PER_MM;

// Rounding that behaves the same in JavaScript and Python (no banker's rounding, no -0).
function round(x, places) {
  const k = Math.pow(10, places === undefined ? 3 : places);
  const r = Math.floor(x * k + 0.5) / k;
  return r === 0 ? 0 : r;
}

// Paper the printer is loaded with, portrait way up.
const PAPER = {
  A3: { w: 841.89, h: 1190.55, label: 'A3' },
  A4: { w: 595.28, h: 841.89, label: 'A4' },
  A5: { w: 419.53, h: 595.28, label: 'A5' },
  Letter: { w: 612, h: 792, label: 'US Letter' },
  Legal: { w: 612, h: 1008, label: 'US Legal' },
  Tabloid: { w: 792, h: 1224, label: 'Tabloid (11 x 17 in)' },
};
const PAPER_ORDER = ['A4', 'A3', 'Letter', 'Legal', 'Tabloid', 'A5'];

// Sizes a page might already be, to name what came in.
const KNOWN_SIZES = [
  ['A0', 2383.94, 3370.39], ['A1', 1683.78, 2383.94], ['A2', 1190.55, 1683.78],
  ['A3', 841.89, 1190.55], ['A4', 595.28, 841.89], ['A5', 419.53, 595.28],
  ['A6', 297.64, 419.53], ['A7', 209.76, 297.64], ['DL', 280.63, 595.28],
  ['US Letter', 612, 792], ['US Legal', 612, 1008], ['Tabloid', 792, 1224],
  ['half Letter', 396, 612], ['business card', 240.94, 155.91], ['credit card', 242.65, 153.07],
  ['postcard', 419.53, 297.64],
];

// Finished poster sizes (portrait).
const POSTER_SIZES = {
  A3: [841.89, 1190.55], A2: [1190.55, 1683.78], A1: [1683.78, 2383.94], A0: [2383.94, 3370.39],
};

// Card and flyer sizes for cutting out, in millimetres (width, height as usually printed).
const CARD_SIZES = {
  business: { w: 85, h: 55, label: 'business card, 85 x 55 mm' },
  credit: { w: 85.6, h: 54, label: 'credit card, 85.6 x 54 mm' },
  A7: { w: 74, h: 105, label: 'A7, 74 x 105 mm' },
  A6: { w: 105, h: 148, label: 'A6, 105 x 148 mm' },
  A5: { w: 148, h: 210, label: 'A5, 148 x 210 mm' },
  DL: { w: 99, h: 210, label: 'DL leaflet, 99 x 210 mm' },
  ticket: { w: 148, h: 52.5, label: 'ticket, 148 x 52.5 mm' },
  square: { w: 100, h: 100, label: 'square, 100 x 100 mm' },
  postcard: { w: 148, h: 105, label: 'postcard, 148 x 105 mm' },
};

function near(a, b, tol) { return Math.abs(a - b) <= tol; }

// Name a size in words: "A4 portrait", "16:9 slide", or millimetres.
function nameSize(w, h) {
  const tol = 3.5; // about a millimetre and a quarter
  for (const [name, sw, sh] of KNOWN_SIZES) {
    if (near(w, sw, tol) && near(h, sh, tol)) return name + (sw < sh ? ' portrait' : '');
    if (near(w, sh, tol) && near(h, sw, tol)) return name + (sw < sh ? ' landscape' : '');
  }
  const ratio = w / h;
  // slides are made at screen sizes; a photo of the same shape fitted to A4 is not a slide
  if (h > 600) return Math.round(ptToMm(w)) + ' x ' + Math.round(ptToMm(h)) + ' mm';
  if (w > h && near(ratio, 16 / 9, 0.012)) return '16:9 slide';
  if (w > h && near(ratio, 16 / 10, 0.012)) return '16:10 slide';
  if (w > h && near(ratio, 4 / 3, 0.012)) return '4:3 slide';
  return Math.round(ptToMm(w)) + ' x ' + Math.round(ptToMm(h)) + ' mm';
}

function sheetSize(paper, landscape) {
  const p = PAPER[paper] || PAPER.A4;
  return landscape ? { w: p.h, h: p.w } : { w: p.w, h: p.h };
}

// ---- matrices
const IDENTITY = [1, 0, 0, 1, 0, 0];
// multiply(m1, m2): apply m2 first, then m1.
function multiply(m1, m2) {
  const [a1, b1, c1, d1, e1, f1] = m1;
  const [a2, b2, c2, d2, e2, f2] = m2;
  return [
    a1 * a2 + c1 * b2,
    b1 * a2 + d1 * b2,
    a1 * c2 + c1 * d2,
    b1 * c2 + d1 * d2,
    a1 * e2 + c1 * f2 + e1,
    b1 * e2 + d1 * f2 + f1,
  ];
}
function compose() {
  // compose(A, B, C) applies C first, then B, then A.
  let m = IDENTITY;
  for (let i = 0; i < arguments.length; i += 1) m = multiply(m, arguments[i]);
  return m;
}
const translate = (x, y) => [1, 0, 0, 1, x, y];
const scaleBy = (s) => [s, 0, 0, s, 0, 0];
function applyTo(m, x, y) { return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }
function roundMatrix(m) { return m.map((v) => round(v, 4)); }

// The page's own /Rotate turns it clockwise for display. This maps the page's box
// (origin moved to the box's lower left corner, width w, height h) to the page as shown.
function displayMatrix(w, h, rotate) {
  const r = ((rotate % 360) + 360) % 360;
  if (r === 90) return [0, -1, 1, 0, 0, w];
  if (r === 180) return [-1, 0, 0, -1, w, h];
  if (r === 270) return [0, 1, -1, 0, h, 0];
  return IDENTITY;
}
// Turn a shown page (dw x dh) a quarter turn anticlockwise: its top ends up on the left,
// so it reads when the booklet or sheet is turned a quarter turn clockwise.
function quarterTurn(dw, dh) { return [0, 1, -1, 0, dh, 0]; }

// Width and height of the page as shown.
function shownSize(page) {
  const r = ((page.rotate || 0) % 360 + 360) % 360;
  return (r === 90 || r === 270) ? { w: page.h, h: page.w } : { w: page.w, h: page.h };
}

// Fit a shown page into a cell. Returns the matrix from shown-page coordinates to the sheet,
// the matrix from the page's own box, the scale and whether it was turned.
//   opts.turn: 'auto' | 'never' | 'always'; opts.fit: 'fit' | 'actual' | 'fill'
//   opts.align: 'center' | 'left' | 'right' (horizontal anchoring inside the cell)
function fitPage(page, cell, opts) {
  opts = opts || {};
  const shown = shownSize(page);
  const [cx, cy, cw, ch] = cell;
  const upright = Math.min(cw / shown.w, ch / shown.h);
  const sideways = Math.min(cw / shown.h, ch / shown.w);
  let turned = false;
  if (opts.turn === 'always') turned = true;
  else if (opts.turn === 'auto' && sideways > upright * 1.15) turned = true;
  const W = turned ? shown.h : shown.w;
  const H = turned ? shown.w : shown.h;
  let s;
  if (opts.fit === 'actual') s = 1;
  else if (opts.fit === 'fill') s = Math.max(cw / W, ch / H);
  else s = Math.min(cw / W, ch / H);
  if (opts.maxScale && s > opts.maxScale) s = opts.maxScale;
  let tx = cx + (cw - s * W) / 2;
  if (opts.align === 'left') tx = cx;
  if (opts.align === 'right') tx = cx + cw - s * W;
  const ty = cy + (ch - s * H) / 2;
  const turn = turned ? quarterTurn(shown.w, shown.h) : IDENTITY;
  const md = compose(translate(tx, ty), scaleBy(s), turn);
  const m = multiply(md, displayMatrix(page.w, page.h, page.rotate || 0));
  return { md, m, scale: s, turned, placed: [tx, ty, s * W, s * H] };
}

// Mirror a whole side of a sheet through its centre (a half turn), for printers that
// only flip on the long edge.
function halfTurnMatrix(W, H) { return [-1, 0, 0, -1, W, H]; }
