/* ---------- Pages: text with positions, boxes, ink and earlier versions ---------- */

// Turn pdf.js text items (or any items with the same shape) into one string per
// page, with a box for every character in PDF points (origin bottom left).
// Items on one baseline become one line, read left to right; lines run top to
// bottom. Characters added between items (spaces, line ends) have no box.
function buildPageText(items, opts) {
  opts = opts || {};
  const mono = opts.monoFonts || {};
  const prepared = [];
  items.forEach((it, idx) => {
    if (!it || typeof it.str !== 'string' || !it.str.length) return;
    const [a, b, c, d, e, f] = it.transform;
    const size = Math.hypot(c, d) || Math.hypot(a, b) || it.height || 10;
    const len = Math.hypot(a, b) || 1;
    const ux = a / len, uy = b / len;
    const width = it.width > 0 ? it.width : it.str.length * size * 0.5;
    const isMono = !!mono[it.fontName];
    const ws = Array.from(it.str).map(ch => isMono ? 600 : charWidth(ch));
    const total = ws.reduce((s, x) => s + x, 0) || 1;
    const chars = [];
    let off = 0;
    const desc = size * 0.24, asc = size * 0.92;
    const nx = -uy, ny = ux;
    Array.from(it.str).forEach((ch, k) => {
      const w0 = off / total * width, w1 = (off + ws[k]) / total * width;
      off += ws[k];
      const px = [e + ux * w0 - nx * desc, e + ux * w1 - nx * desc, e + ux * w1 + nx * asc, e + ux * w0 + nx * asc];
      const py = [f + uy * w0 - ny * desc, f + uy * w1 - ny * desc, f + uy * w1 + ny * asc, f + uy * w0 + ny * asc];
      chars.push({ ch, box: [Math.min(...px), Math.min(...py), Math.max(...px), Math.max(...py)] });
    });
    prepared.push({ idx, x: e, y: f, ux, uy, size, width, chars, str: it.str, eol: !!it.hasEOL, rotated: Math.abs(uy) > 0.2 });
  });
  // Horizontal text is grouped into lines by baseline; rotated text keeps its own order.
  const flat = prepared.filter(p => !p.rotated);
  const rot = prepared.filter(p => p.rotated);
  flat.sort((p, q) => q.y - p.y || p.x - q.x);
  const lines = [];
  for (const p of flat) {
    const line = lines.find(L => Math.abs(L.y - p.y) < Math.max(1.5, Math.min(L.size, p.size) * 0.45));
    if (line) { line.items.push(p); line.size = Math.max(line.size, p.size); }
    else lines.push({ y: p.y, size: p.size, items: [p] });
  }
  lines.sort((L, M) => M.y - L.y);
  for (const r of rot) lines.push({ y: r.y, size: r.size, items: [r], rotated: true });
  let text = '';
  const boxes = [];
  const lineInfo = [];
  lines.forEach((L, li) => {
    if (!L.rotated) L.items.sort((p, q) => p.x - q.x);
    const lineStart = text.length;
    let lastEnd = null;
    L.items.forEach(p => {
      if (lastEnd != null) {
        const gap = p.x - lastEnd;
        const lastCh = text[text.length - 1];
        // Two pieces of text that touch, or overlap a little, where the
        // second starts a new word ("Our member" + "Tomasz"): a space was
        // meant, even though the writing program measured the gap wrongly.
        const touching = gap > -p.size * 0.4 && /[a-z0-9.,:;)]/.test(lastCh || '') && /^[A-Z0-9(]/.test(p.str);
        if ((gap > p.size * 0.12 || touching) && lastCh !== ' ' && p.str[0] !== ' ') {
          // A wide gap is a column break: keep it visible as a run of spaces.
          const n = gap > p.size * 2.5 ? 3 : 1;
          for (let s = 0; s < n; s++) { text += ' '; boxes.push(null); }
        }
      }
      for (const c of p.chars) { text += c.ch; boxes.push(c.box); if (c.ch.length > 1) boxes.push(c.box); }
      lastEnd = p.x + p.width;
    });
    lineInfo.push({ start: lineStart, end: text.length, y: L.y, size: L.size });
    if (li < lines.length - 1) { text += '\n'; boxes.push(null); }
  });
  return { text, boxes, lines: lineInfo };
}

function unionBox(a, b) {
  if (!a) return b ? b.slice() : null;
  if (!b) return a.slice();
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
}

function boxOverlap(a, b) {
  const w = Math.min(a[2], b[2]) - Math.max(a[0], b[0]);
  const h = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
  return w > 0 && h > 0 ? w * h : 0;
}

function boxArea(a) { return Math.max(0, a[2] - a[0]) * Math.max(0, a[3] - a[1]); }

// The boxes that cover characters start..end of a page, one per line, padded
// so no edge of a letter shows.
function boxesForRange(page, start, end, padPt) {
  const pad = padPt == null ? 1.2 : padPt;
  const out = [];
  let cur = null, curLine = -1;
  for (let i = start; i < end; i++) {
    const b = page.boxes[i];
    if (!b) continue;
    const li = page.lines ? page.lines.findIndex(L => i >= L.start && i < L.end) : 0;
    if (cur && li === curLine) cur = unionBox(cur, b);
    else { if (cur) out.push(cur); cur = b.slice(); curLine = li; }
  }
  if (cur) out.push(cur);
  return out.map(b => [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]);
}

// Which characters of a page fall under any of the boxes (more than 30% of a
// character's area covered counts).
function charsCovered(page, rects) {
  const hit = new Array(page.boxes.length).fill(false);
  page.boxes.forEach((b, i) => {
    if (!b) return;
    const a = boxArea(b) || 1;
    for (const r of rects) if (boxOverlap(b, r) > a * 0.3) { hit[i] = true; break; }
  });
  return hit;
}

// The text left readable once some characters are removed, word by word,
// each with its box, ready to be written back as invisible text exactly where
// it shows on the page.
function keptRuns(page, covered, inkOk) {
  const runs = [];
  let cur = null;
  page.boxes.forEach((b, i) => {
    const ch = page.text[i];
    const keep = b && !covered[i] && (!inkOk || inkOk[i] !== false) && !/\s/.test(ch);
    if (keep) {
      if (cur && b[0] >= cur.box[2] - (b[3] - b[1]) * 0.6 && b[0] - cur.box[2] < (b[3] - b[1]) * 0.3) { cur.text += ch; cur.box = unionBox(cur.box, b); cur.last = i; }
      else { if (cur) runs.push(cur); cur = { text: ch, box: b.slice(), first: i, last: i }; }
    } else if (cur) { runs.push(cur); cur = null; }
  });
  if (cur) runs.push(cur);
  const sizeAt = i => { const L = (page.lines || []).find(L => i >= L.start && i < L.end); return L ? L.size : null; };
  return runs.map(r => ({ ...r, size: sizeAt(r.first) }));
}

// Boxes that someone drew as fractions of the page, so the same place can be
// covered on every page of a statement.
function templateRect(t, pageW, pageH) {
  return [t.x * pageW, pageH - (t.y + t.h) * pageH, (t.x + t.w) * pageW, pageH - t.y * pageH];
}

function rectToTemplate(r, pageW, pageH) {
  return { x: r[0] / pageW, y: (pageH - r[3]) / pageH, w: (r[2] - r[0]) / pageW, h: (r[3] - r[1]) / pageH };
}

function parsePageList(spec, count) {
  const s = String(spec || 'all').trim().toLowerCase();
  const all = Array.from({ length: count }, (_, i) => i + 1);
  if (s === 'all' || s === '') return all;
  if (s === 'odd') return all.filter(p => p % 2 === 1);
  if (s === 'even') return all.filter(p => p % 2 === 0);
  if (s === 'first') return count ? [1] : [];
  if (s === 'last') return count ? [count] : [];
  const out = new Set();
  for (const part of s.split(/[,;\s]+/).filter(Boolean)) {
    const m = /^(\d+)(?:-(\d+|end))?$/.exec(part);
    if (!m) continue;
    const a = parseInt(m[1], 10), b = m[2] ? (m[2] === 'end' ? count : parseInt(m[2], 10)) : a;
    for (let p = Math.max(1, a); p <= Math.min(count, b); p++) out.add(p);
  }
  return [...out].sort((x, y) => x - y);
}

/* Ink: what the reader can actually see where each word sits. A sample is the
   brightness of the page picture under a word: mean and spread on a 0..1 scale,
   and the share of dark and light pixels. */
const INK = { darkLum: 0.25, lightLum: 0.93, solidShare: 0.94, flatSpread: 0.06 };

// Visible writing always shows as a mix of light and dark. A patch of one
// flat colour where text should be means the text is covered (dark or
// coloured box) or invisible (white on white, or not drawn at all).
function classifyInk(st) {
  if (!st || !st.n) return 'unknown';
  if (st.spread > INK.flatSpread) return 'visible';
  return st.mean < 0.85 ? 'covered' : 'blank';
}

function inkStats(lums) {
  const n = lums.length;
  if (!n) return { n: 0 };
  let s = 0, dark = 0, light = 0;
  for (const v of lums) { s += v; if (v < INK.darkLum) dark++; if (v > INK.lightLum) light++; }
  const mean = s / n;
  let v2 = 0;
  for (const v of lums) v2 += (v - mean) * (v - mean);
  return { n, mean, spread: Math.sqrt(v2 / n), darkShare: dark / n, lightShare: light / n };
}

// Characters of a page with their boxes, for ink checks.
function pageChars(page) {
  const out = [];
  for (let i = 0; i < page.text.length; i++) {
    const b = page.boxes[i];
    if (b && !/\s/.test(page.text[i])) out.push({ start: i, end: i + 1, box: b });
  }
  return out;
}

// From each character's ink, decide what each word is: covered if most of
// its letters are under a box; blank if every letter of a real word shows
// nothing (single dots and dashes are too small to judge).
function wordClasses(page, chars, charClasses) {
  const byIndex = new Map(chars.map((c, k) => [c.start, charClasses[k]]));
  return pageWords(page).map(w => {
    let cov = 0, blank = 0, n = 0, alnum = 0;
    for (let i = w.start; i < w.end; i++) {
      const c = byIndex.get(i);
      if (!c) continue;
      n++;
      if (/[A-Za-z0-9]/.test(page.text[i])) alnum++;
      if (c === 'covered') cov++;
      else if (c === 'blank') blank++;
    }
    if (n && cov / n >= 0.5) return 'covered';
    if (n && blank === n && alnum >= 2) return 'blank';
    return 'visible';
  });
}

// Words of a page, each with its character range and box, for ink checks.
function pageWords(page) {
  const words = [];
  let cur = null;
  for (let i = 0; i <= page.text.length; i++) {
    const ch = page.text[i];
    const b = page.boxes[i];
    if (i < page.text.length && b && !/\s/.test(ch)) {
      if (cur) { cur.end = i + 1; cur.box = unionBox(cur.box, b); }
      else cur = { start: i, end: i + 1, box: b.slice() };
    } else if (cur) { cur.text = page.text.slice(cur.start, cur.end); words.push(cur); cur = null; }
  }
  return words;
}

// Group words whose ink says "covered" or "blank" into readable findings.
function inkFindings(page, words, classes, pageBox) {
  const groups = [];
  let cur = null;
  words.forEach((w, k) => {
    let cls = classes[k];
    if (pageBox && (w.box[2] < pageBox[0] || w.box[0] > pageBox[2] || w.box[3] < pageBox[1] || w.box[1] > pageBox[3])) cls = 'offpage';
    else if ((w.box[3] - w.box[1]) < 2.2 && cls !== 'covered') cls = 'tiny';
    if (cls === 'covered' || cls === 'blank' || cls === 'offpage' || cls === 'tiny') {
      const hgt = w.box[3] - w.box[1];
      const sameLine = cur && cur.cls === cls && Math.abs(cur.box[1] - w.box[1]) < hgt && w.start - cur.end < 6 && w.box[0] - cur.box[2] < hgt * 2.5 && w.box[0] >= cur.box[0];
      if (sameLine) { cur.end = w.end; cur.box = unionBox(cur.box, w.box); }
      else { if (cur) groups.push(cur); cur = { cls, start: w.start, end: w.end, box: w.box.slice() }; }
    } else if (cur) { groups.push(cur); cur = null; }
  });
  if (cur) groups.push(cur);
  return groups.map(g => ({ ...g, text: page.text.slice(g.start, g.end).replace(/\s+/g, ' ').trim() }));
}

const INK_WORDS = {
  covered: 'Still in the file under a dark box',
  blank: 'In the file but not visible (white or hidden text)',
  offpage: 'In the file but outside the visible page',
  tiny: 'In the file in writing too small to see'
};

/* Earlier versions. A PDF edited and saved again often keeps the old version
   in the same file, followed by the changes. Each %%EOF marks the end of one
   saved version. A "linearised" (fast web view) file has one extra marker near
   the start that is not a version. */
function pdfVersionEnds(bytes) {
  const ends = [];
  const n = bytes.length;
  for (let i = 0; i + 5 <= n; i++) {
    if (bytes[i] === 0x25 && bytes[i + 1] === 0x25 && bytes[i + 2] === 0x45 && bytes[i + 3] === 0x4f && bytes[i + 4] === 0x46) {
      let e = i + 5;
      while (e < n && (bytes[e] === 0x0d || bytes[e] === 0x0a)) e++;
      ends.push(e);
    }
  }
  const head = latin1(bytes.subarray(0, Math.min(n, 1200)));
  const linear = /\/Linearized/.test(head);
  let list = ends;
  if (linear && ends.length > 1) list = ends.slice(1);
  // Anything after the last marker that is only whitespace is not a version.
  return { ends: list, linearised: linear, versions: list.length };
}

/* Rescue a PDF that is cut short or has a broken table of contents: keep
   every object that is complete, find the catalogue (or, failing that, the
   pages) and write a fresh table of contents after them. Returns null when
   nothing usable is left. */
function rescuePdf(bytes) {
  const s = latin1(bytes);
  if (!/%PDF-/.test(s.slice(0, 1024))) return null;
  const objs = new Map();
  const re = /(\d+)\s+(\d+)\s+obj\b/g;
  let m;
  while ((m = re.exec(s))) {
    const end = s.indexOf('endobj', m.index);
    if (end < 0) break;
    const next = s.slice(m.index + m[0].length, end);
    if (/\b\d+\s+\d+\s+obj\b/.test(next)) continue;
    if (/\bstream\b/.test(next) && !/\bendstream\b/.test(next)) continue;
    objs.set(parseInt(m[1], 10), { offset: m.index, gen: parseInt(m[2], 10), body: next, end: end + 6 });
  }
  if (!objs.size) return null;
  let root = null;
  const pages = [];
  for (const [n, o] of objs) {
    if (/\/Type\s*\/Catalog\b/.test(o.body)) root = n;
    if (/\/Type\s*\/Page\b(?!s)/.test(o.body)) pages.push(n);
  }
  if (!pages.length) return null;
  const cut = Math.max(...[...objs.values()].map(o => o.end));
  let extra = '';
  let maxNum = Math.max(...objs.keys());
  const offsets = new Map([...objs].map(([n, o]) => [n, o.offset]));
  // Check the catalogue's page tree still exists; otherwise make a new one.
  let rootOk = false;
  if (root != null) {
    const pm = /\/Pages\s+(\d+)\s+\d+\s+R/.exec(objs.get(root).body);
    rootOk = !!(pm && objs.has(parseInt(pm[1], 10)));
    if (rootOk) {
      const tree = objs.get(parseInt(pm[1], 10)).body;
      const kids = /\/Kids\s*\[([^\]]*)\]/.exec(tree);
      if (kids && (kids[1].match(/(\d+)\s+\d+\s+R/g) || []).some(r => !objs.has(parseInt(r, 10)))) rootOk = false;
    }
  }
  if (!rootOk) {
    const pagesNum = ++maxNum, catNum = ++maxNum;
    let pos = cut + 1;
    const pagesObj = pagesNum + ' 0 obj\n<< /Type /Pages /Kids [' + pages.map(n => n + ' 0 R').join(' ') + '] /Count ' + pages.length + ' >>\nendobj\n';
    offsets.set(pagesNum, pos); extra += pagesObj; pos += pagesObj.length;
    const catObj = catNum + ' 0 obj\n<< /Type /Catalog /Pages ' + pagesNum + ' 0 R >>\nendobj\n';
    offsets.set(catNum, pos); extra += catObj;
    root = catNum;
  }
  const size = maxNum + 1;
  let xref = 'xref\n0 ' + size + '\n0000000000 65535 f \n';
  for (let n = 1; n < size; n++) xref += offsets.has(n) ? String(offsets.get(n)).padStart(10, '0') + ' 00000 n \n' : '0000000000 65535 f \n';
  const head = '\n' + extra;
  const xrefAt = cut + head.length;
  const tail = head + xref + 'trailer\n<< /Size ' + size + ' /Root ' + root + ' 0 R >>\nstartxref\n' + xrefAt + '\n%%EOF\n';
  const out = new Uint8Array(cut + tail.length);
  out.set(bytes.subarray(0, cut), 0);
  for (let i = 0; i < tail.length; i++) out[cut + i] = tail.charCodeAt(i) & 0xff;
  return { bytes: out, pages: pages.length, kept: objs.size, rebuiltTree: !rootOk };
}

function latin1(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
  return s;
}

function wordKey(w) { return String(w).toLowerCase().replace(/[^a-z0-9£@.\-]+/g, '').replace(/^[.\-]+|[.\-]+$/g, ''); }

function wordSet(text) {
  return new Set(String(text).split(/\s+/).map(wordKey).filter(w => w.length >= 2));
}

// Words in an earlier version that the latest version no longer has, in the
// order they appeared.
function wordsDropped(earlierText, laterText) {
  const later = wordSet(laterText);
  const seen = new Set();
  const out = [];
  for (const w of String(earlierText).split(/\s+/)) {
    const k = wordKey(w);
    if (k.length < 2 || later.has(k) || seen.has(k)) continue;
    seen.add(k); out.push(w.replace(/[,;:]+$/, ''));
  }
  return out;
}

/* ---------- Proof: nothing removed is left in the finished file ---------- */

function squash(s) { return String(s).toLowerCase().replace(/[\s\u00a0\-\u2013.,()\/]+/g, ''); }

// Text as a run of whole words with single spaces, ready for a whole-word search.
function spaced(s) { return ' ' + String(s).toLowerCase().replace(/[\s\u00a0\-\u2013.,()\/:;'"\u2019]+/g, ' ').trim() + ' '; }

// The numbers in some text, each with its separators taken out. A number
// written in short groups ("3192 6604", "52 41 08") is also tried joined up.
function numberCandidates(text) {
  const toks = String(text).split(/[\s\u00a0]+/).map(t => t.replace(/^[^\d]+|[^\d]+$/g, '')).filter(t => /^\d[\d\-.\/]*$/.test(t));
  const out = new Set();
  toks.forEach((t, i) => {
    out.add(digitsOnly(t));
    let joined = digitsOnly(t);
    for (let k = i + 1; k < Math.min(toks.length, i + 4) && /^\d{2,4}$/.test(toks[k - 1]) && /^\d{2,4}$/.test(toks[k]); k++) { joined += toks[k]; out.add(joined); }
  });
  return out;
}

// Search the text read back out of a finished file for everything that was
// meant to go. Words are compared as whole words, ignoring spacing and
// punctuation (so "A Okafor" is not found in "Mira Okafor"); numbers are
// compared as whole numbers, so "40-12-77" is caught as "401277" but a card
// ending is not "found" inside two neighbouring amounts.
function proveGone(removed, finishedText) {
  const hay = spaced(finishedText);
  const numbers = numberCandidates(finishedText);
  const results = [];
  const seen = new Set();
  for (const r of removed) {
    const key = squash(r.text);
    if (!key || key.length < 3 || seen.has(key)) continue;
    seen.add(key);
    const d = digitsOnly(r.text);
    const numeric = d.length >= 3 && d.length >= key.length * 0.6;
    let found;
    if (numeric) {
      found = numbers.has(d);
      if (!found && d.length >= 6) for (const n of numbers) if (n.length > d.length && n.includes(d)) { found = true; break; }
      if (!found && d.length < key.length) found = hay.includes(spaced(r.text));
    } else found = hay.includes(spaced(r.text));
    results.push({ text: r.text, kind: r.kind, found });
  }
  return { checked: results.length, left: results.filter(r => r.found), results };
}

/* ---------- Statement columns ---------- */

// Read the column headings of a statement page ("Paid out", "Paid in",
// "Balance") and return a function that says which column an amount sits in,
// by lining up its right-hand edge with the headings'.
function columnFinder(page, fallback) {
  const cols = [];
  const re = /\b(paid\s+out|money\s+out|withdrawals?|debits?|out|paid\s+in|money\s+in|deposits?|credits?|in|balance)\b/gi;
  for (const L of page.lines || []) {
    const t = page.text.slice(L.start, L.end);
    if (!/balance/i.test(t) || !/(out|debit|withdraw)/i.test(t) || !/\b(date|description|details|transaction)/i.test(t)) continue;
    allMatches(re, t, m => {
      const w = m[1].toLowerCase();
      const col = /balance/.test(w) ? 'balance' : (/out|withdraw|debit/.test(w) ? 'out' : 'in');
      let box = null;
      for (let i = L.start + m.index; i < L.start + m.index + m[0].length; i++) box = unionBox(box, page.boxes[i]);
      if (box) cols.push({ col, left: box[0], right: box[2] });
    });
    if (cols.length) break;
  }
  const use = cols.length >= 2 ? cols : (fallback || []);
  const fn = (s, e) => {
    if (!use.length) return null;
    let box = null;
    for (let i = s; i < e; i++) box = unionBox(box, page.boxes[i]);
    if (!box) return null;
    let best = null, bestD = 1e9;
    for (const c of use) {
      const d = Math.min(Math.abs(c.right - box[2]), Math.abs((c.left + c.right) / 2 - (box[0] + box[2]) / 2));
      if (d < bestD) { bestD = d; best = c; }
    }
    return bestD < 70 ? best.col : null;
  };
  fn.columns = use;
  return fn;
}

/* ---------- What a PDF carries besides its pages ---------- */

const MARKUP = ['Text', 'FreeText', 'Popup', 'Highlight', 'Underline', 'StrikeOut', 'Squiggly', 'Ink', 'Square', 'Circle', 'Line', 'Polygon', 'PolyLine', 'Stamp', 'Caret', 'Sound'];

// `facts` are gathered by whoever reads the file (pdf.js in the browser,
// pypdf in the companion). The list it returns is the same in both.
function pdfInventoryItems(facts) {
  const items = [];
  const add = (id, label, detail, risk, samples, count, extra) => items.push(Object.assign({ id, label, detail, risk, samples: (samples || []).filter(Boolean).slice(0, 6), count: count == null ? 1 : count }, extra || {}));
  const ann = facts.annots || [];
  const redact = ann.filter(a => a.subtype === 'Redact');
  if (redact.length) add('redactmarks', 'Marked for redaction but never applied', redact.length + ' area' + (redact.length === 1 ? ' was' : 's were') + ' marked for redaction in another program, but the redaction was never applied, so everything under ' + (redact.length === 1 ? 'it' : 'them') + ' is still there.', 'high', redact.map(a => 'page ' + a.page), redact.length);
  const hidden = facts.hiddenText || [];
  const covered = hidden.filter(h => h.cls === 'covered');
  const blank = hidden.filter(h => h.cls !== 'covered');
  if (covered.length) add('undercover', 'Words under black boxes', 'These words are covered by a box on the page but still in the file. Anyone can copy them out.', 'high', covered.map(h => h.text), covered.length);
  if (blank.length) add('invisible', 'Words you cannot see', 'Text in the file that does not show on the page: white on white, behind a picture, off the edge or too small to read.', 'high', blank.map(h => h.text), blank.length);
  if (facts.versions > 1) {
    const dropped = facts.droppedWords || [];
    add('earlier', 'Earlier versions inside the file', 'This file was edited and saved ' + (facts.versions === 2 ? 'once' : (facts.versions - 1) + ' times') + ' on top of itself, and the earlier version' + (facts.versions === 2 ? ' is' : 's are') + ' still inside it.' + (dropped.length ? ' Words that only the earlier version has:' : ' The earlier version has the same words.'), dropped.length ? 'high' : 'low', dropped, facts.versions - 1);
  }
  const comments = ann.filter(a => MARKUP.includes(a.subtype) && a.subtype !== 'Popup');
  if (comments.length) {
    const authors = [...new Set(comments.map(a => a.author).filter(Boolean))];
    add('comments', 'Comments and markup', comments.length + ' note' + (comments.length === 1 ? '' : 's') + ', highlight' + (comments.length === 1 ? '' : 's') + ' or drawing' + (comments.length === 1 ? '' : 's') + (authors.length ? ' by ' + authors.join(', ') : '') + '.', comments.some(a => a.contents) ? 'high' : 'medium', comments.map(a => a.contents ? '"' + a.contents + '"' : a.subtype + ' on page ' + a.page), comments.length);
  }
  const fields = facts.forms || [];
  const filled = fields.filter(f => f.value != null && String(f.value).trim() !== '' && String(f.value) !== 'Off');
  if (fields.length) add('forms', 'Form fields', fields.length + ' fillable field' + (fields.length === 1 ? '' : 's') + (filled.length ? ', ' + filled.length + ' filled in' : '') + '. Filled-in answers are written onto the page and the form itself is removed, so nothing can be typed over or read back.', filled.length ? 'medium' : 'low', filled.map(f => (f.name ? f.name + ': ' : '') + f.value), fields.length);
  const files = facts.attachments || [];
  if (files.length) add('attachments', 'Attached files', 'Files tucked inside the PDF. They do not show on any page but come with it.', 'high', files, files.length);
  const info = facts.info || {};
  const meta = ['Author', 'Title', 'Subject', 'Keywords', 'Creator', 'Producer'].filter(k => info[k]).map(k => ({ Author: 'Author', Title: 'Title', Subject: 'Subject', Keywords: 'Keywords', Creator: 'Made with', Producer: 'Saved with' }[k] + ': ' + info[k]));
  if (meta.length || facts.xmp) add('metadata', 'Document properties', 'Details saved with the file, not on the page' + (facts.xmp ? ', including a second copy in XML form' : '') + '.', info.Author || info.Title ? 'medium' : 'low', meta, meta.length || 1);
  const outline = facts.outline || [];
  if (outline.length) add('bookmarks', 'Bookmarks', outline.length + ' bookmark' + (outline.length === 1 ? '' : 's') + '. Their titles can name what the pages are about.', 'low', outline, outline.length);
  if (facts.js) add('scripts', 'Scripts', 'Code that runs when the file is opened in some readers.', 'medium', [], facts.js);
  const layers = facts.hiddenLayers || [];
  if (layers.length) add('layers', 'Hidden layers', 'Layers switched off, so they do not show, but they are still in the file.', 'high', layers, layers.length);
  const links = ann.filter(a => a.subtype === 'Link' && a.url);
  if (links.length) add('links', 'Links', links.length + ' link' + (links.length === 1 ? '' : 's') + ' to web addresses. They stay clickable unless they hold something you are taking out.', 'low', links.map(a => a.url), links.length);
  if (facts.encrypted) add('locked', 'Password', 'The file was locked. The sealed copy is not; add a password again if you need one.', 'low', [], 1);
  return items;
}
