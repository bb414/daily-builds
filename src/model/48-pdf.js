// ---------------------------------------------------------------- PDFs: the words read off each page, put back into flowing paragraphs
//
// The page reads the text with pdf.js and hands over, for every page:
//   { width, height, items: [{ str, x, y, w, size, bold, italic }], pictures }
// where x, y are the start and baseline of each piece of text in PDF units (y counts up from the bottom).
// Everything after that happens here, so it can be tested without a browser.

const LIGATURES = { '\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi', '\ufb04': 'ffl', '\ufb05': 'st', '\ufb06': 'st' };
const SUPERSCRIPT_DIGITS = { '\u00b9': '1', '\u00b2': '2', '\u00b3': '3', '\u2070': '0', '\u2074': '4', '\u2075': '5', '\u2076': '6', '\u2077': '7', '\u2078': '8', '\u2079': '9' };
const PLACEHOLDER_PEOPLE = /^(user|owner|admin|administrator|author|unknown|microsoft office user|pc|windows user)$/i;

function median(arr) { if (!arr.length) return 0; const s = arr.slice().sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; }
function percentile(arr, p) { if (!arr.length) return 0; const s = arr.slice().sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(s.length * p))]; }
function cleanPdfText(s) { return String(s || '').replace(/[\ufb00-\ufb06]/g, (c) => LIGATURES[c]).replace(/\u0000/g, ''); }

// the columns on a page: one gutter found from where no text sits
function findGutter(items, width, height) {
  const bins = new Float64Array(Math.ceil(width / 2) + 2);
  let chars = 0;
  for (const it of items) {
    if (it.top < height * 0.09 || it.top > height * 0.91 || it.w > width * 0.6) continue;
    const a = Math.max(0, Math.floor(it.x / 2)), b = Math.min(bins.length - 1, Math.ceil((it.x + it.w) / 2));
    for (let k = a; k <= b; k++) bins[k] += 1;
    chars += it.str.length;
  }
  let max = 0;
  for (const v of bins) if (v > max) max = v;
  if (max < 8) return null;
  const limit = Math.max(1, max * 0.03);
  const lo = Math.floor(width * 0.28 / 2), hi = Math.ceil(width * 0.72 / 2);
  let best = null, runStart = -1;
  for (let k = lo; k <= hi + 1; k++) {
    const empty = k <= hi && bins[k] <= limit;
    if (empty && runStart < 0) runStart = k;
    if (!empty && runStart >= 0) { const len = k - runStart; if (!best || len > best.len) best = { len, a: runStart * 2, b: k * 2 }; runStart = -1; }
  }
  if (!best || best.len * 2 < 8) return null;
  // both sides must carry real text
  let left = 0, right = 0;
  for (const it of items) { if (it.top < height * 0.09 || it.top > height * 0.91) continue; if (it.x + it.w <= best.a + 2) left += it.str.length; else if (it.x >= best.b - 2) right += it.str.length; }
  if (left < chars * 0.2 || right < chars * 0.2) return null;
  return { a: best.a, b: best.b };
}

function linesOfPage(pg, pageNo) {
  const H = pg.height || 842, W = pg.width || 595;
  const items = [];
  for (const raw of pg.items || []) {
    const str = cleanPdfText(raw.str);
    if (!str.trim()) continue;
    const size = Math.abs(raw.size) || 10;
    items.push({ str, x: raw.x, w: Math.max(raw.w || 0, 0.1), top: H - raw.y, size, bold: !!raw.bold, italic: !!raw.italic });
  }
  const gutter = findGutter(items, W, H);
  const edgeItem = (it) => it.top < H * 0.09 || it.top > H * 0.92;
  for (const it of items) {
    if (!gutter) it.col = 0;
    else if (edgeItem(it) || (it.x < gutter.a - 2 && it.x + it.w > gutter.b + 2)) it.col = -1;
    else it.col = it.x + it.w / 2 < (gutter.a + gutter.b) / 2 ? 0 : 1;
  }
  const groups = gutter ? [-1, 0, 1] : [0];
  const lines = [];
  for (const g of groups) {
    const its = items.filter((it) => it.col === g).sort((a, b) => a.top - b.top || a.x - b.x);
    const glines = [];
    for (const it of its) {
      // items sharing a baseline make a line; a smaller, raised item (a note number) joins the line it sits on
      let line = null;
      for (let k = glines.length - 1; k >= 0 && k >= glines.length - 3; k--) {
        const L = glines[k];
        if (Math.abs(L.top - it.top) <= 0.5 * Math.max(L.size, it.size, 4) || (it.size < L.size * 0.8 && it.top < L.top && L.top - it.top < L.size * 0.75)) { line = L; break; }
      }
      if (!line) { line = { items: [], top: it.top, size: it.size, page: pageNo, col: g }; glines.push(line); }
      line.items.push(it);
      if (it.size >= line.size * 0.8) { if (it.size > line.size) line.size = it.size; line.top = Math.max(line.top, it.top); }
    }
    for (const L of glines) {
      L.items.sort((a, b) => a.x - b.x);
      const main = L.items.filter((x) => x.size >= L.size * 0.8);
      L.size = main.length ? Math.max(...main.map((x) => x.size)) : L.size;
      L.x0 = Math.min(...L.items.map((x) => x.x));
      L.x1 = Math.max(...L.items.map((x) => x.x + x.w));
      L.bold = main.length > 0 && main.every((x) => x.bold);
      L.italic = main.length > 0 && main.every((x) => x.italic);
      // the text, in segments so raised note numbers stay apart
      L.segs = [];
      let prev = null;
      for (const it of L.items) {
        const sup = it.size < L.size * 0.8 && it.top < L.top - L.size * 0.15;
        let s = it.str;
        if (prev) {
          const gap = it.x - (prev.x + prev.w);
          if (!sup && gap > L.size * 0.12 && !/\s$/.test(prev.str) && !/^\s/.test(s)) s = ' ' + s;
        }
        const last = L.segs[L.segs.length - 1];
        if (last && last.sup === sup) last.text += s; else L.segs.push({ text: s, sup });
        prev = it;
      }
      for (const sg of L.segs) sg.text = sg.text.replace(/\s+/g, ' ');
      L.text = L.segs.map((sg) => sg.text).join('').trim();
      lines.push(L);
    }
  }
  // reading order: what spans the page above the columns, then each column, then what spans below
  let order;
  if (gutter) {
    // the columns start where the right-hand one does; anything higher (a title, an abstract) is read first
    const right = lines.filter((l) => l.col === 1);
    const zoneTop = right.length ? Math.min(...right.map((l) => l.top)) - Math.max(...right.map((l) => l.size)) * 0.5 : 0;
    const byTop = (a, b) => a.top - b.top;
    const head = lines.filter((l) => l.top < H * 0.09).sort(byTop);
    const foot = lines.filter((l) => l.top > H * 0.92 && !head.includes(l)).sort(byTop);
    const rest = lines.filter((l) => !head.includes(l) && !foot.includes(l));
    const above = rest.filter((l) => l.top < zoneTop).sort(byTop);
    const inZone = rest.filter((l) => l.top >= zoneTop);
    order = head.concat(above, inZone.filter((l) => l.col === 0).sort(byTop), inZone.filter((l) => l.col === 1).sort(byTop), inZone.filter((l) => l.col === -1).sort(byTop), foot);
  } else order = lines.sort((a, b) => a.top - b.top);
  return { lines: order, gutter, width: W, height: H };
}

function readPdfPages(pages, fileName, opts) {
  opts = opts || {};
  const book = newBook(fileName, 'pdf', opts.size || 0);
  const info = opts.info || {};
  const laid = pages.map((pg, i) => linesOfPage(pg, i));
  const textPages = laid.filter((p) => p.lines.length).length;
  if (!textPages) {
    book.unreadable = pages.length ? `This PDF is ${pages.length === 1 ? 'a picture of a page' : 'pictures of pages'} with no words inside, as scans and phone photos are. Pocket edition cannot read words off a picture. Run it through text recognition (OCR) first: many scanner apps, Adobe Scan, or "Make searchable" in a PDF tool do this, and then open the new PDF here.` : 'This PDF has no pages.';
    return book;
  }
  const allLines = [];
  laid.forEach((p) => p.lines.forEach((l) => { l.H = p.height; l.W = p.width; allLines.push(l); }));
  // running heads and page numbers: lines near the top or bottom that repeat from page to page
  const edge = (l) => l.top < l.H * 0.09 || l.top > l.H * 0.92;
  const keyOf = (l) => l.text.toLowerCase().replace(/\d+/g, '#').replace(/\s+/g, ' ').trim();
  const seen = new Map();
  for (const l of allLines) if (edge(l)) { const k = keyOf(l); if (!seen.has(k)) seen.set(k, new Set()); seen.get(k).add(l.page); }
  let heads = 0, numbers = 0;
  const kept = allLines.filter((l) => {
    if (!edge(l)) return true;
    const k = keyOf(l);
    if (/^(page\s*)?(#|(?=[ivxlcdm])m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3}))(\s*(of|\/)\s*#)?$/i.test(k) || /^[-\u2013\s]*#[-\u2013\s]*$/.test(k)) { numbers++; return false; }
    if (seen.get(k).size >= Math.max(2, Math.ceil(textPages * 0.4))) { heads++; return false; }
    return true;
  });
  if (!kept.length) { book.unreadable = 'Every line in this PDF is a page number or a heading repeated on each page; there is no text to make a book from.'; return book; }
  // the size most of the text is set in
  const sizeChars = new Map();
  for (const l of kept) { const s = Math.round(l.size * 2) / 2; sizeChars.set(s, (sizeChars.get(s) || 0) + l.text.length); }
  const body = Array.from(sizeChars.entries()).sort((a, b) => b[1] - a[1])[0][0];
  // footnotes: small lines at the foot of a column, after the last full-size line
  const notes = [];
  const noteLines = new Set();
  const byCol = new Map();
  for (const l of kept) { const k = l.page + ':' + l.col; if (!byCol.has(k)) byCol.set(k, []); byCol.get(k).push(l); }
  for (const list of byCol.values()) {
    let lastBody = -1;
    list.forEach((l, i) => { if (l.size >= body * 0.9) lastBody = i; });
    let cur = null;
    for (let i = lastBody + 1; i < list.length; i++) {
      const l = list[i];
      if (l.size > body * 0.88 || l.top < l.H * 0.55) { cur = null; continue; }
      const first = l.segs[0];
      let m = null;
      if (first && first.sup && /^\s*\d+\s*$/.test(first.text)) m = [null, first.text.trim(), l.segs.slice(1).map((s) => s.text).join('')];
      else m = l.text.match(/^([\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+|\d{1,3}[.)]?|\*)\s+(.*)$/);
      if (m) { const num = String(m[1]).replace(/[\u00b9\u00b2\u00b3\u2070\u2074-\u2079]/g, (c) => SUPERSCRIPT_DIGITS[c]).replace(/[.)]$/, ''); cur = { num, text: m[2].trim(), page: l.page }; notes.push(cur); noteLines.add(l); }
      else if (cur) { cur.text = joinLineText(cur.text, l.text, null).text; noteLines.add(l); }
    }
  }
  const flowLines = kept.filter((l) => !noteLines.has(l));
  // the margins of each column, to tell a short last line or an indent
  const geo = new Map();
  for (const [k, list] of byCol) {
    const bodyLines = list.filter((l) => Math.abs(l.size - body) < 0.6 && !noteLines.has(l));
    if (!bodyLines.length) continue;
    const lefts = bodyLines.map((l) => Math.round(l.x0));
    const counts = new Map(); for (const x of lefts) counts.set(x, (counts.get(x) || 0) + 1);
    const left = Array.from(counts.entries()).sort((a, b) => b[1] - a[1] || a[0] - b[0])[0][0];
    geo.set(k, { left, right: percentile(bodyLines.map((l) => l.x1), 0.85) });
  }
  const gaps = [];
  for (let i = 1; i < flowLines.length; i++) { const a = flowLines[i - 1], b = flowLines[i]; if (a.page === b.page && a.col === b.col && Math.abs(a.size - body) < 0.6 && Math.abs(b.size - body) < 0.6) { const g = b.top - a.top; if (g > 0 && g < body * 3) gaps.push(g); } }
  const leading = median(gaps) || body * 1.25;
  // hyphenated words that really have a hyphen, seen whole on a line somewhere
  const realHyphens = new Set();
  for (const l of flowLines) for (const m of l.text.matchAll(/(\p{L}+)-(\p{L}+)/gu)) realHyphens.add((m[1] + '-' + m[2]).toLowerCase());
  const stats = { hyphens: 0, carried: 0 };
  // headings by size: the larger, the higher
  const isHeadingLine = (l) => l.size >= body * 1.12 || (l.bold && l.text.length < 90 && !/[.,;]$/.test(l.text));
  const blocks = [];
  let cur = null, prev = null;
  for (const l of flowLines) {
    const head = isHeadingLine(l);
    let fresh = !cur;
    if (cur) {
      const g = geo.get(l.page + ':' + l.col) || { left: l.x0, right: l.x1 };
      const pg = geo.get(prev.page + ':' + prev.col) || { left: prev.x0, right: prev.x1 };
      const samePlace = l.page === prev.page && l.col === prev.col;
      const endsSentence = /[.!?:\u201d"\u2019)]$/.test(prev.text);
      const prevShort = prev.x1 < pg.right - prev.size * 2.5;
      const indented = l.x0 - g.left > l.size * 0.6 && l.x0 - g.left < l.size * 6;
      if (head !== cur.head || Math.abs(l.size - prev.size) > 0.6 || l.bold !== prev.bold && !head) fresh = true;
      else if (head) fresh = !samePlace || l.top - prev.top > l.size * 1.8;
      else if (samePlace) fresh = l.top - prev.top > leading * 1.35 || indented || (prevShort && endsSentence);
      else { fresh = indented || (prevShort && endsSentence) || (endsSentence && l.x0 - g.left > 2); if (!fresh) stats.carried++; }
    }
    if (fresh) { cur = { head, lines: [], size: l.size, bold: l.bold, italic: l.italic, page: l.page, top: l.top, segs: [] }; blocks.push(cur); }
    cur.lines.push(l);
    if (cur.lines.length === 1) cur.segs = l.segs.map((s) => ({ text: s.text.trim() ? s.text.replace(/^\s+/, '') : s.text, sup: s.sup }));
    else {
      const last = cur.segs[cur.segs.length - 1];
      const joined = joinLineText(last.text, l.segs[0] ? l.segs[0].text : '', realHyphens);
      if (joined.hyphen) stats.hyphens++;
      last.text = joined.text;
      for (const s of l.segs.slice(1)) cur.segs.push({ text: s.text, sup: s.sup });
      cur.italic = cur.italic && l.italic;
    }
    prev = l;
  }
  // the title and byline at the top of the first page
  const firstPageBlocks = blocks.filter((b) => b.page === 0 && b.top < (laid[0].height || 842) * 0.45);
  const biggest = firstPageBlocks.slice().sort((a, b) => b.size - a.size)[0];
  let titleBlock = null, bylineBlock = null;
  if (biggest && biggest.size >= body * 1.4) {
    titleBlock = biggest;
    suggest(book, 'title', squash(biggest.segs.map((s) => s.text).join('')), 'the largest words on the first page');
    const after = blocks[blocks.indexOf(biggest) + 1];
    const t = after ? squash(after.segs.map((s) => s.text).join('')) : '';
    if (after && after.page === 0 && t.length < 120 && !/[.:]$/.test(t) && /^(by\s+)?(\p{Lu}[\p{L}'.-]*\s?){2,}((,|and|&)\s*(\p{Lu}[\p{L}'.-]*\s?){2,})*$/u.test(t)) { bylineBlock = after; suggest(book, 'authors', t.replace(/^by\s+/i, '').replace(/\s+and\s+/g, '; ').replace(/\s*,\s*/g, '; '), 'the line under the title'); }
  }
  const headSizes = Array.from(new Set(blocks.filter((b) => b.head && b !== titleBlock).map((b) => Math.round(b.size * 2) / 2))).sort((a, b) => b - a);
  const levelOf = (b) => { const r = headSizes.indexOf(Math.round(b.size * 2) / 2); return Math.min(4, 2 + Math.max(0, r)); };
  // notes, linked from their numbers
  const noteIds = new Map();
  notes.forEach((n, i) => noteIds.set(n.page + ':' + n.num, 'pdfnote' + (i + 1)));
  const segNodes = (b) => {
    const out = [];
    for (const s of b.segs) {
      if (!s.text) continue;
      if (s.sup) {
        const num = s.text.trim();
        const id = noteIds.get(b.page + ':' + num) || noteIds.get((b.page + 1) + ':' + num);
        out.push(id ? el('a', { 'epub:type': 'noteref', href: '#' + id, class: 'noteref', id: id + '-ref' }, [el('sup', {}, [tx(num)])]) : el('sup', {}, [tx(num)]));
      } else {
        // superscript digits typed as characters, linked when a note has that number
        const parts = s.text.split(/([\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+)/);
        parts.forEach((p, k) => {
          if (!p) return;
          if (k % 2) { const num = p.replace(/./g, (c) => SUPERSCRIPT_DIGITS[c]); const id = noteIds.get(b.page + ':' + num); out.push(id ? el('a', { 'epub:type': 'noteref', href: '#' + id, class: 'noteref', id: id + '-ref' }, [el('sup', {}, [tx(num)])]) : el('sup', {}, [tx(num)])); }
          else out.push(tx(p));
        });
      }
    }
    if (out.length && out[0].t === 3) out[0].v = out[0].v.replace(/^\s+/, '');
    const last = out[out.length - 1];
    if (last && last.t === 3) last.v = last.v.replace(/\s+$/, '');
    return out;
  };
  const nodes = [];
  const pageOfNode = [];
  for (const b of blocks) {
    let n;
    if (b === titleBlock) n = el('h1', {}, segNodes(b));
    else if (b === bylineBlock) n = el('p', { class: 'byline' }, segNodes(b));
    else if (b.head) n = el('h' + levelOf(b), {}, segNodes(b));
    else { const inner = segNodes(b); n = el('p', {}, b.italic && b.lines.length > 1 ? [el('em', {}, inner)] : inner); }
    nodes.push(n); pageOfNode.push(b.page);
  }
  // chapters: by the PDF's bookmarks if it has them, else by its headings when it is long
  const words = countWords(nodesText(nodes));
  const outline = (opts.outline || []).filter((o) => o.level === 1 && o.page >= 0).sort((a, b) => a.page - b.page);
  let chapters = [];
  if (outline.length >= 2) {
    let start = 0;
    const cuts = outline.map((o) => { const idx = pageOfNode.findIndex((p) => p >= o.page); return { idx: idx < 0 ? nodes.length : idx, title: o.title }; });
    if (cuts[0].idx > 0) chapters.push(makeChapter(book.suggestions.title[0] ? book.suggestions.title[0].value : '', nodes.slice(0, cuts[0].idx)));
    cuts.forEach((c, i) => { const end = i + 1 < cuts.length ? cuts[i + 1].idx : nodes.length; if (end > c.idx) chapters.push(makeChapter(c.title, nodes.slice(Math.max(c.idx, start), end))); start = end; });
    addIssue(book, 'pdf-bookmarks', 'note', `Chapters from the PDF\u2019s ${plural(outline.length, 'bookmark')}`, 'Each top-level bookmark starts a chapter and becomes an entry in the contents.');
  } else if (words > 9000) {
    const top = headSizes.length ? 'h2' : null;
    let cur2 = null;
    for (const n of nodes) {
      if (top && n.n === top && cur2 && countWords(nodesText(cur2.nodes)) > 300) { chapters.push(cur2); cur2 = null; }
      if (!cur2) cur2 = makeChapter(n.n === top ? squash(textOf(n)) : '', []);
      cur2.nodes.push(n);
    }
    if (cur2) chapters.push(cur2);
  } else chapters = [makeChapter('', nodes)];
  // the notes go at the end of the chapter that refers to them
  for (const n of notes) {
    const id = noteIds.get(n.page + ':' + n.num);
    const holder = chapters.find((c) => findIn(c.nodes, (x) => x.a && x.a.id === id + '-ref')) || chapters[chapters.length - 1];
    holder.nodes.push(el('aside', { 'epub:type': 'footnote', id, class: 'footnote' }, [el('p', {}, [el('a', { href: '#' + id + '-ref', class: 'noteback' }, [tx(n.num)]), tx(' ' + n.text)])]));
  }
  book.chapters = chapters.filter((c) => hasContent(c.nodes));
  // details
  const infoTitle = squash(info.title || '');
  if (infoTitle && !looksLikeFileName(infoTitle) && !/^microsoft (word|powerpoint)/i.test(infoTitle)) suggest(book, 'title', infoTitle, 'the PDF\u2019s own details');
  else if (infoTitle) addIssue(book, 'pdf-junk-title', 'note', `The PDF calls itself "${infoTitle}"`, 'That is the name of the file it was made from, not a title, so it is not used.');
  const infoAuthor = squash(info.author || '');
  if (infoAuthor && !PLACEHOLDER_PEOPLE.test(infoAuthor)) suggest(book, 'authors', infoAuthor, 'the PDF\u2019s own details');
  if (info.lang) book.meta.language = info.lang;
  if (info.subject) book.meta.description = squash(info.subject);
  // what was done
  const pagesWithCols = laid.filter((p) => p.gutter).length;
  const parts = [`Read the words off ${plural(textPages, 'page')} and put them back together as ${plural(blocks.filter((b) => !b.head).length, 'paragraph')} that reflow to any screen and text size.`];
  if (pagesWithCols) parts.push(`${plural(pagesWithCols, 'page')} ${pagesWithCols === 1 ? 'was' : 'were'} set in two columns; each column is read in turn, as you would read it.`);
  addIssue(book, 'pdf-reflow', 'note', 'A PDF made to flow', parts.join(' '));
  if (heads || numbers) addIssue(book, 'pdf-heads', 'note', 'Running heads and page numbers taken out', `${plural(heads + numbers, 'line')} that repeat at the top or foot of every page (${heads ? plural(heads, 'running head') : ''}${heads && numbers ? ' and ' : ''}${numbers ? plural(numbers, 'page number') : ''}) would otherwise land in the middle of sentences.`);
  if (stats.hyphens) addIssue(book, 'pdf-hyphens', 'note', `${plural(stats.hyphens, 'word')} split at line ends made whole`, 'Words broken with a hyphen to fit a printed line are joined again; real hyphens, like those in words written with one elsewhere in the text, are kept.');
  if (stats.carried) addIssue(book, 'pdf-carried', 'note', `${plural(stats.carried, 'paragraph')} carried across columns and pages joined`, 'A paragraph that ran on to the next column or page is one paragraph again rather than two halves.');
  if (notes.length) addIssue(book, 'pdf-notes', 'note', `${plural(notes.length, 'footnote')} moved to the end of the chapter`, 'Each is linked from its number in the text and links back.');
  const pics = pages.reduce((s, p) => s + (p.pictures || 0), 0);
  if (pics) addIssue(book, 'pdf-pictures', 'shows', `${plural(pics, 'picture')} not carried over`, 'Pictures, charts and diagrams stay in the PDF; only the words come across. Keep the PDF for them.', { fixed: false });
  const blank = pages.length - textPages;
  if (blank) addIssue(book, 'pdf-blank', 'shows', `${plural(blank, 'page')} with no words`, `${blank === 1 ? 'It is a picture of a page' : 'They are pictures of pages'} (a scan or a full-page image), so nothing could be read from ${blank === 1 ? 'it' : 'them'}.`, { fixed: false });
  finishPlain(book, false);
  return book;
}
// join the end of one printed line to the start of the next
function joinLineText(a, b, realHyphens) {
  const m = /(\p{L}+)-\s*$/u.exec(a);
  if (m && /^\s*\p{Ll}/u.test(b)) {
    const next = (/^\s*(\p{L}+)/u.exec(b) || [, ''])[1];
    if (realHyphens && realHyphens.has((m[1] + '-' + next).toLowerCase())) return { text: a.replace(/\s+$/, '') + b.replace(/^\s+/, ''), hyphen: false };
    return { text: a.replace(/-\s*$/, '') + b.replace(/^\s+/, ''), hyphen: true };
  }
  if (/\u00ad\s*$/.test(a)) return { text: a.replace(/\u00ad\s*$/, '') + b.replace(/^\s+/, ''), hyphen: true };
  return { text: a.replace(/\s+$/, '') + ' ' + b.replace(/^\s+/, ''), hyphen: false };
}
