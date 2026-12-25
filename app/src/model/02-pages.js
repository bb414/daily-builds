// ------------------------------------------------------------------ the pages that came in
// A file, as read by the app (pdf-lib and pdf.js) or by the companion (pypdf):
//   { name, kind: 'pdf' | 'image', pages: [ { media, crop, trim, bleed, rotate, facts } ] }
// boxes are [x0, y0, x1, y1] in points or null. facts are optional measurements:
//   blank (bool), ink ([l, b, r, t] fractions of the shown page that hold anything),
//   body and smallest (text sizes in points), imgPx ([w, h] of the largest picture) and
//   imgShare (the share of the shown page's width that picture covers).

function boxSize(b) { return [b[2] - b[0], b[3] - b[1]]; }
function normBox(b) {
  if (!b || b.length !== 4) return null;
  const x0 = Math.min(b[0], b[2]); const x1 = Math.max(b[0], b[2]);
  const y0 = Math.min(b[1], b[3]); const y1 = Math.max(b[1], b[3]);
  if (x1 - x0 < 1 || y1 - y0 < 1) return null;
  return [x0, y0, x1, y1];
}
function intersect(a, b) {
  const r = [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
  return (r[2] - r[0] >= 1 && r[3] - r[1] >= 1) ? r : null;
}

// Which part of a page to print. Viewers show the crop box; a file exported "with bleed and
// crop marks" also says where it will be trimmed, and that is the page the reader should get.
function chooseBox(p, useTrim) {
  const media = normBox(p.media) || [0, 0, 595.28, 841.89];
  let box = media; let why = 'media';
  const crop = normBox(p.crop);
  if (crop) { const c = intersect(crop, media); if (c) { box = c; why = 'crop'; } }
  const trim = normBox(p.trim);
  if (useTrim !== false && trim) {
    const t = intersect(trim, box);
    if (t && ((box[2] - box[0]) - (t[2] - t[0]) > 2 || (box[3] - box[1]) - (t[3] - t[1]) > 2)) {
      box = t; why = 'trim';
    }
  }
  return { box, why };
}

// Was this file exported as spreads (two pages side by side on one wide page)?
// The tell: a single cover, then wide pages exactly twice its width, then maybe a single back.
function looksLikeSpreads(pages, name) {
  if (!pages || pages.length < 2) return false;
  // only pages stored the right way up (or upside down) can be cut down the middle
  if (pages.some((p) => (p.rotate || 0) % 180 !== 0)) return false;
  const shown = pages.map((p) => {
    const [w, h] = boxSize(p.box);
    const r = ((p.rotate || 0) % 360 + 360) % 360;
    return (r === 90 || r === 270) ? [h, w] : [w, h];
  });
  const [w0, h0] = shown[0];
  const n = shown.length;
  const isSpread = (s) => Math.abs(s[0] - 2 * w0) <= 0.02 * 2 * w0 && Math.abs(s[1] - h0) <= 0.02 * h0;
  if (w0 < h0 && n >= 3) {
    let middle = true;
    for (let i = 1; i < n - 1; i += 1) if (!isSpread(shown[i])) middle = false;
    const lastOk = isSpread(shown[n - 1]) || (Math.abs(shown[n - 1][0] - w0) <= 0.02 * w0 && Math.abs(shown[n - 1][1] - h0) <= 0.02 * h0);
    if (middle && lastOk) return true;
  }
  if (/spread/i.test(name || '') && shown.every((s) => s[0] > s[1] * 1.2)) return true;
  return false;
}

// Split a wide page into its left and right halves (rotation 0 or 180 only; a half turn
// swaps which half comes first).
function splitSpread(page) {
  const [x0, y0, x1, y1] = page.box;
  const mid = (x0 + x1) / 2;
  const left = [x0, y0, mid, y1];
  const right = [mid, y0, x1, y1];
  const r = ((page.rotate || 0) % 360 + 360) % 360;
  const halves = r === 180 ? [right, left] : [left, right];
  return halves.map((box, i) => Object.assign({}, page, {
    id: page.id + (i === 0 ? ':L' : ':R'), half: i, box,
    w: box[2] - box[0], h: box[3] - box[1],
    facts: Object.assign({}, page.facts || {}, { ink: null, blank: null }),
  }));
}

// Make the list of pages in reading order, with the decisions made on the way.
//   opts.useTrim (default true), opts.split ('auto' | 'yes' | 'no'), opts.dropBlank (false)
function pageList(files, opts) {
  opts = opts || {};
  const pages = [];
  const decisions = [];
  (files || []).forEach((file, f) => {
    if (!file || !file.pages || !file.pages.length) return;
    const own = file.pages.map((p, i) => {
      const { box, why } = chooseBox(p, opts.useTrim);
      return {
        id: f + ':' + i, file: f, index: i, half: null, kind: file.kind === 'image' ? 'image' : 'pdf',
        box, w: box[2] - box[0], h: box[3] - box[1], rotate: ((p.rotate || 0) % 360 + 360) % 360,
        boxWhy: why, facts: p.facts || {}, name: file.name,
      };
    });
    const trimmed = own.filter((p) => p.boxWhy === 'trim').length;
    if (trimmed) {
      decisions.push({ code: 'trim', file: f, text: file.name + ' was saved with bleed and crop marks, so ' +
        (trimmed === own.length ? 'every page' : trimmed + ' pages') + ' will be printed at the trimmed size the designer marked.' });
    }
    const spreads = looksLikeSpreads(own, file.name);
    const split = opts.split === 'yes' || (opts.split !== 'no' && spreads);
    if (spreads) {
      decisions.push({ code: split ? 'spreads-split' : 'spreads-kept', file: f, text: split
        ? file.name + ' was saved as spreads (two pages side by side). Each spread has been cut back into its two pages so they can be put in booklet order.'
        : file.name + ' looks like it was saved as spreads, but they have been kept whole as you asked.' });
    }
    own.forEach((p) => {
      const wide = p.w > p.h * 1.2;
      if (split && wide && (p.rotate === 0 || p.rotate === 180)) splitSpread(p).forEach((h) => pages.push(h));
      else pages.push(p);
    });
  });
  if (opts.dropBlank) {
    const keep = pages.filter((p) => !(p.facts && p.facts.blank));
    if (keep.length !== pages.length && keep.length) {
      decisions.push({ code: 'blank-dropped', text: plural(pages.length - keep.length, 'blank page') + ' in your files ' + (pages.length - keep.length === 1 ? 'was' : 'were') + ' left out.' });
      return { pages: keep, decisions };
    }
  }
  return { pages, decisions };
}

// Put the pages in the order the person chose. order is a list of page ids, or 'blank'
// for an inserted blank page; turns maps page id to an extra clockwise turn in degrees.
function applyOrder(pages, order, turns) {
  if (!order) order = pages.map((p) => p.id);
  const byId = {};
  pages.forEach((p) => { byId[p.id] = p; });
  const out = [];
  let blanks = 0;
  order.forEach((id) => {
    if (id === 'blank' || /^blank/.test(id)) {
      const like = out.length ? out[out.length - 1] : pages[0];
      const w = like ? shownSize(like).w : 595.28;
      const h = like ? shownSize(like).h : 841.89;
      blanks += 1;
      out.push({ id: id === 'blank' ? 'blank-' + blanks : id, kind: 'blank', file: -1, index: -1, half: null, box: [0, 0, w, h], w, h, rotate: 0, facts: { blank: true }, name: '' });
      return;
    }
    const p = byId[id];
    if (!p) return;
    const extra = turns && turns[id] ? (Number(turns[id]) || 0) : 0;
    out.push(extra ? Object.assign({}, p, { rotate: ((p.rotate + extra) % 360 + 360) % 360 }) : p);
  });
  return out;
}

// The most common shown size among the pages, which decides the layout.
function typicalSize(pages) {
  const counts = {};
  let best = null; let bestN = 0;
  pages.forEach((p) => {
    if (p.kind === 'blank') return;
    const s = shownSize(p);
    const key = Math.round(s.w) + 'x' + Math.round(s.h);
    counts[key] = (counts[key] || 0) + 1;
    if (counts[key] > bestN) { bestN = counts[key]; best = s; }
  });
  return best || (pages.length ? shownSize(pages[0]) : { w: 595.28, h: 841.89 });
}

// Short description of a page list: "14 pages, A4 portrait (one A4 landscape)".
function describePages(pages) {
  const real = pages.filter((p) => p.kind !== 'blank');
  const names = {};
  real.forEach((p) => { const s = shownSize(p); const n = nameSize(s.w, s.h); names[n] = (names[n] || 0) + 1; });
  const keys = Object.keys(names).sort((a, b) => names[b] - names[a]);
  let text = real.length + (real.length === 1 ? ' page' : ' pages');
  if (keys.length) {
    text += ', ' + keys[0];
    const rest = keys.slice(1).map((k) => (names[k] === 1 ? 'one ' : names[k] + ' ') + k);
    if (rest.length) text += ' (' + rest.join(', ') + ')';
  }
  return text;
}
