// ---------------------------------------------------------------- fonts and fitting text in a box

function be16(b, p) { return (b[p] << 8) | b[p + 1]; }
function be32(b, p) { return ((b[p] << 24) | (b[p + 1] << 16) | (b[p + 2] << 8) | b[p + 3]) >>> 0; }

// Read the measurements of a TrueType or OpenType font: which characters it
// has and how wide each one is. Enough to decide whether a name fits a box.
function fontMetrics(bytes) {
  if (bytes.length < 12) throw userError('That font file is empty or cut short.');
  const tag = String.fromCharCode(bytes[0], bytes[1], bytes[2], bytes[3]);
  if (tag === 'wOFF' || tag === 'wOF2') throw userError('That is a web font (.woff). Use the .ttf or .otf version of the font.');
  if (!(be32(bytes, 0) === 0x00010000 || tag === 'OTTO' || tag === 'true')) throw userError('That file is not a TrueType or OpenType font (.ttf or .otf).');
  const num = be16(bytes, 4);
  const tables = {};
  for (let i = 0; i < num; i++) {
    const p = 12 + i * 16;
    tables[String.fromCharCode(bytes[p], bytes[p + 1], bytes[p + 2], bytes[p + 3])] = be32(bytes, p + 8);
  }
  for (const t of ['head', 'hhea', 'hmtx', 'cmap']) if (tables[t] === undefined) throw userError(`That font has no ${t} table, so its letters cannot be measured.`);
  const unitsPerEm = be16(bytes, tables.head + 18);
  const numH = be16(bytes, tables.hhea + 34);
  const ascent = (be16(bytes, tables.hhea + 4) << 16) >> 16;
  const descent = (be16(bytes, tables.hhea + 6) << 16) >> 16;
  const advances = [];
  for (let i = 0; i < numH; i++) advances.push(be16(bytes, tables.hmtx + i * 4));
  const cmapAt = tables.cmap;
  const n = be16(bytes, cmapAt + 2);
  let best = null, bestRank = -1;
  for (let i = 0; i < n; i++) {
    const p = cmapAt + 4 + i * 8;
    const plat = be16(bytes, p), encId = be16(bytes, p + 2), off = be32(bytes, p + 4);
    const fmt = be16(bytes, cmapAt + off);
    const rank = fmt === 12 && plat === 3 && encId === 10 ? 4 : fmt === 4 && plat === 3 && encId === 1 ? 3 : fmt === 12 && plat === 0 ? 2 : fmt === 4 && plat === 0 ? 1 : -1;
    if (rank > bestRank) { bestRank = rank; best = { at: cmapAt + off, fmt }; }
  }
  if (!best) throw userError('That font has no Unicode character map, so it cannot be used for names.');
  const map = new Map();
  if (best.fmt === 4) {
    const segX2 = be16(bytes, best.at + 6);
    const ends = best.at + 14, starts = ends + segX2 + 2, deltas = starts + segX2, ranges = deltas + segX2;
    for (let s = 0; s < segX2 / 2; s++) {
      const end = be16(bytes, ends + s * 2), start = be16(bytes, starts + s * 2);
      const delta = be16(bytes, deltas + s * 2), rangeOff = be16(bytes, ranges + s * 2);
      for (let c = start; c <= end && c !== 0xFFFF; c++) {
        let g;
        if (rangeOff === 0) g = (c + delta) & 0xFFFF;
        else {
          const gp = ranges + s * 2 + rangeOff + (c - start) * 2;
          g = be16(bytes, gp);
          if (g) g = (g + delta) & 0xFFFF;
        }
        if (g) map.set(c, g);
      }
    }
  } else {
    const groups = be32(bytes, best.at + 12);
    for (let i = 0; i < groups; i++) {
      const p = best.at + 16 + i * 12;
      const s = be32(bytes, p), e = be32(bytes, p + 4), g0 = be32(bytes, p + 8);
      for (let c = s; c <= e && c - s < 65536; c++) map.set(c, g0 + (c - s));
    }
  }
  return {
    // a variable font prints at its lightest or default setting in a PDF
    variable: tables.fvar !== undefined,
    unitsPerEm, ascent: ascent / unitsPerEm, descent: descent / unitsPerEm,
    has: (cp) => map.has(cp),
    width: (cp) => { const g = map.get(cp) || 0; return advances[Math.min(g, numH - 1)] / unitsPerEm; },
  };
}

// Helvetica, the font every PDF reader has, only covers Western European
// letters (Windows-1252); its widths come from Adobe's published metrics.
const HELV_REG = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584];
const HELV_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584];
const HELV_EXTRA = { 'ß': [611, 611], 'æ': [889, 889], 'Æ': [1000, 1000], 'ø': [611, 611], 'Ø': [778, 778], 'œ': [944, 944], 'Œ': [1000, 1000],
  '€': [556, 556], '‘': [222, 278], '’': [222, 278], '“': [333, 500], '”': [333, 500], '–': [556, 556], '\u2014': [1000, 1000], '•': [350, 350],
  '…': [1000, 1000], '£': [556, 556], '©': [737, 737], '®': [737, 737], '°': [400, 400], '·': [278, 278], '«': [556, 556], '»': [556, 556], 'ð': [556, 611], 'Ð': [722, 722], 'þ': [556, 611], 'Þ': [667, 667] };
function helveticaMetrics(bold) {
  const table = bold ? HELV_BOLD : HELV_REG;
  const inWinAnsi = (cp) => (cp >= 32 && cp < 127) || (cp >= 160 && cp <= 255) || (cp !== 0xFFFD && CP1252_HIGH.includes(cp));
  const width = (cp) => {
    if (cp >= 32 && cp < 127) return table[cp - 32] / 1000;
    const ch = String.fromCodePoint(cp);
    if (HELV_EXTRA[ch]) return HELV_EXTRA[ch][bold ? 1 : 0] / 1000;
    const base = ch.normalize('NFD')[0];
    const bc = base.codePointAt(0);
    if (bc >= 32 && bc < 127) return table[bc - 32] / 1000;
    return 0.556;
  };
  return { unitsPerEm: 1000, ascent: 0.718, descent: -0.207, has: inWinAnsi, width };
}

function textWidth(metrics, text, size) {
  let w = 0;
  for (const ch of Array.from(text)) w += metrics.width(ch.codePointAt(0));
  return w * size;
}
function missingChars(metrics, text) {
  const out = [];
  for (const ch of Array.from(text)) {
    if (/\s/.test(ch)) continue;
    if (!metrics.has(ch.codePointAt(0)) && !out.includes(ch)) out.push(ch);
  }
  return out;
}

function wrapLines(metrics, text, size, width) {
  const lines = [];
  for (const para of String(text).split('\n')) {
    const words = para.split(/\s+/).filter(Boolean);
    let line = '';
    for (const w of words) {
      const trial = line ? line + ' ' + w : w;
      if (line && textWidth(metrics, trial, size) > width) { lines.push(line); line = w; } else line = trial;
    }
    lines.push(line);
  }
  return lines;
}

// Fit text into a box on a page: keep the chosen size if it fits, otherwise
// shrink it in half-point steps down to the smallest size allowed.
function layoutText(text, box, metrics) {
  const start = box.size || 12;
  const min = Math.min(start, box.minSize || Math.max(6, Math.round(start * 0.5 * 2) / 2));
  const lh = box.lineHeight || 1.2;
  const clean = box.wrap ? String(text) : String(text).replace(/\s*\n\s*/g, box.multiline ? '\n' : ' ');
  let size = start, result = null;
  for (; size >= min - 1e-9; size = Math.round((size - 0.5) * 2) / 2) {
    const lines = box.wrap ? wrapLines(metrics, clean, size, box.w) : clean.split('\n');
    const widths = lines.map((l) => textWidth(metrics, l, size));
    const height = lines.length * size * lh;
    result = { size, lines: lines.map((t, i) => ({ text: t, width: widths[i] })), fits: Math.max(0, ...widths) <= box.w + 0.01 && (lines.length === 1 || height <= box.h + 0.01) };
    if (result.fits) break;
  }
  result.shrunk = result.size < start;
  result.missing = missingChars(metrics, clean);
  return result;
}
