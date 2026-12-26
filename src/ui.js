'use strict';
const M = PocketModel;
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k === 'text') n.textContent = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (k === 'style' && typeof v === 'object') { for (const [sk, sv] of Object.entries(v)) { if (sk.startsWith('--')) n.style.setProperty(sk, sv); else n.style[sk] = sv; } }
    else n.setAttribute(k, v === true ? '' : v);
  }
  const add = (k) => { if (k === null || k === undefined || k === false) return; if (Array.isArray(k)) k.forEach(add); else n.append(k instanceof Node ? k : document.createTextNode(String(k))); };
  kids.forEach(add);
  return n;
}
const WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen', 'Twenty'];
const say = (n) => WORDS[n] || String(n);
function store(k, v) { try { localStorage.setItem('pocket-edition:' + k, JSON.stringify(v)); } catch (e) { /* storage is often off inside a frame */ } }
function recall(k, d) { try { const v = localStorage.getItem('pocket-edition:' + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } }
let toastTimer = null;
function toast(msg, ms) {
  const t = $('#toast');
  t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, ms || 4200);
}
function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type: type || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r()));
const pause = (ms) => new Promise((r) => setTimeout(r, ms || 0));

// ---------------------------------------------------------------- state
const CLOTHS = ['#6d2a33', '#26365a', '#24504a', '#5b4a26', '#4a2f4f', '#4f5d66', '#3b5a2c', '#2b4466', '#6a3247'];
const SIZES = [13, 15, 17, 19, 22];
const S = {
  books: [], sel: 0, uid: 0, samples: true,
  shape: recall('shape', 'kindle'), size: recall('size', 2), device: recall('device', 'kindle'), pictures: recall('pictures', 'reader'), conv: new Map(),
  chapter: 0, page: 0, pages: 1, blobUrls: new Map(), built: new Map(), made: new Set(), originals: [],
};
const book = () => S.books[S.sel] || null;
function clothOf(b) { if (!b.cloth) b.cloth = CLOTHS[(b.coverStyle !== undefined ? b.coverStyle : hashStr(b.meta.title || b.fileName)) % CLOTHS.length]; return b.cloth; }
function hashStr(s) { let x = 0; for (let i = 0; i < s.length; i++) x = (x * 31 + s.charCodeAt(i)) >>> 0; return x; }
function touched(b) { b.rev = (b.rev || 0) + 1; S.built.delete(b.uid); }

// ---------------------------------------------------------------- reading files onto the pile
async function addFiles(list, opts) {
  opts = opts || {};
  const files = Array.from(list || []);
  if (!files.length) return;
  if (!opts.sample && S.samples) { S.books = []; S.samples = false; S.made.clear(); $('#pile-note').firstChild.textContent = 'Your files are read here, in this browser, and are never uploaded anywhere. '; $('#clear-samples').hidden = true; }
  const added = [];
  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    if (!opts.sample) $('#strip-status').textContent = `Reading ${f.name} (${i + 1} of ${files.length})\u2026`;
    await pause(0);
    let bytes;
    try { bytes = f.bytes instanceof Uint8Array ? f.bytes : new Uint8Array(await f.arrayBuffer()); } catch (e) { const b = M.openFile(new Uint8Array(0), f.name)[0]; b.unreadable = 'The browser could not read this file from your disk.'; added.push(b); continue; }
    const pile = M.readPile(bytes);
    if (pile) { added.push(...await reopenPile(pile)); continue; }
    const out = await openBooks(bytes, f.name);
    S.originals.push({ name: f.name, bytes });
    out.forEach((b, k) => { b.source = { file: S.originals.length - 1, part: k }; prepare(b); added.push(b); });
  }
  S.books = added.concat(S.books);
  S.sel = 0; S.chapter = firstTextChapter(S.books[0]); S.page = 0;
  renderAll({ fresh: added.length, sample: opts.sample });
  if (!opts.sample) {
    const cannot = added.filter((b) => b.unreadable).length;
    if (cannot === added.length) toast(added.length === 1 ? 'That file could not be made into an e-book. Errata says why.' : `None of those ${added.length} files could be made into an e-book. Errata says why for each.`, 6000);
    else toast(`${M.plural(added.length - cannot, 'book')} on the pile${cannot ? `; ${cannot} could not be made into ${cannot === 1 ? 'an e-book' : 'e-books'} (Errata says why)` : ''}.`);
  }
}
async function openBooks(bytes, name) {
  const out = [];
  for (const b of M.openFile(bytes, name)) {
    if (b.needsPdf) {
      // a PDF inside a zip is read from its own bytes
      const inner = b.fromZip ? zipMember(bytes, b.fileName) : bytes;
      const p = await readPdf(inner || bytes, b.fileName);
      if (b.fromZip) p.fromZip = b.fromZip;
      out.push(p);
    } else out.push(b);
  }
  return out;
}
function zipMember(bytes, name) {
  try { const e = M.readZip(bytes).entries.find((x) => x.name.split('/').pop() === name); return e ? e.read().data : null; } catch (e) { return null; }
}
// a pile saved earlier: the originals are opened again and every choice put back
async function reopenPile(pile) {
  const m = pile.manifest;
  const opened = [];
  for (let i = 0; i < pile.originals.length; i++) {
    const o = pile.originals[i];
    S.originals.push({ name: o.name, bytes: o.bytes });
    opened.push({ index: S.originals.length - 1, books: await openBooks(o.bytes, o.name) });
  }
  const restored = [];
  for (const e of m.books || []) {
    if (e.bound) { restored.push({ entry: e, book: null }); continue; }
    const src = e.source && opened[e.source.file];
    const b = src && src.books[e.source.part];
    if (!b) { restored.push({ entry: e, book: null }); continue; }
    b.source = { file: src.index, part: e.source.part };
    prepare(b);
    M.restoreBook(b, e, pile.covers);
    restored.push({ entry: e, book: b });
  }
  restored.forEach((r) => {
    if (!r.entry.bound) return;
    const parts = r.entry.bound.map((i) => restored[i] && restored[i].book).filter(Boolean);
    if (parts.length < 2) return;
    const bound = M.bindBooks(parts, { title: r.entry.meta.title });
    prepare(bound);
    bound.boundUids = parts.map((p) => p.uid);
    for (const p of parts) p.inBound = bound.uid;
    M.restoreBook(bound, r.entry, pile.covers);
    r.book = bound;
  });
  if (m.device && M.DEVICES[m.device]) { S.device = m.device; store('device', m.device); }
  const books = restored.map((r) => r.book).filter(Boolean);
  toast(`Opened the pile saved on ${String(m.saved || '').slice(0, 10)}: ${M.plural(books.length, 'book')}, with your changes.`);
  return books;
}
function prepare(b) {
  if (b.uid) return;
  b.uid = ++S.uid;
  b.coverStyle = hashStr(b.meta.title || b.fileName) % CLOTHS.length;
  b.shrink = true;
  if (!b.unreadable && !b.cover) {
    b.makeCover = true;
    const i = b.issues.find((x) => x.code === 'no-cover');
    if (i) { i.fixed = true; i.detail = 'Your library would have shown a grey placeholder. A plain cover with the title and author is made for it; choose its colour or use a picture of your own on the Title page.'; }
  }
  const big = b.issues.find((x) => x.code === 'huge-pictures');
  if (big) big.fixed = S.pictures !== 'keep';
  const odd = b.issues.find((x) => x.code === 'odd-pictures');
  if (odd) { odd.fixed = true; odd.detail = odd.detail.replace('when the book is made in a browser that can open them.', 'when the book is made, if this browser can open them.'); }
}
function firstTextChapter(b) {
  if (!b || !b.chapters) return 0;
  const i = b.chapters.findIndex((c) => M.chapterWords(c) > 40);
  return i < 0 ? 0 : i;
}

// PDFs: the text is read off each page with pdf.js, then reflowed by the model
async function gunzipLib(id) {
  const node = document.getElementById(id);
  if (!node) throw new Error('missing ' + id);
  const bin = M.b64decode(node.textContent.trim());
  if (typeof DecompressionStream !== 'undefined') {
    const stream = new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }
  return M.gunzip(bin);
}
function runScript(code) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
    const s = document.createElement('script');
    s.src = url;
    s.onload = () => { URL.revokeObjectURL(url); resolve(); };
    s.onerror = () => reject(new Error('The PDF reader would not start in this browser.'));
    document.head.append(s);
  });
}
let pdfjsReady = null;
function pdfjs() {
  if (!pdfjsReady) pdfjsReady = (async () => {
    // the worker runs on the page itself, so it also works inside a frame and offline
    await runScript(new TextDecoder().decode(await gunzipLib('lib-pdfworker')));
    await runScript(new TextDecoder().decode(await gunzipLib('lib-pdfjs')));
    return window.pdfjsLib;
  })();
  return pdfjsReady;
}
async function readPdf(bytes, name, password) {
  const fail = (msg, extra) => { const b = M.openFile(new Uint8Array(0), name)[0]; b.format = 'pdf'; b.size = bytes.length; b.unreadable = msg; b.issues = []; Object.assign(b, extra || {}); return b; };
  if (!document.getElementById('lib-pdfjs')) return fail('PDFs need the page reader, which is not in this copy of the page.');
  let lib;
  try { lib = await pdfjs(); } catch (e) { return fail('This browser could not start the PDF reader. Try a current Chrome, Edge, Firefox or Safari.'); }
  let doc;
  try {
    doc = await lib.getDocument({ data: bytes.slice(), password: password || undefined, isEvalSupported: false, disableFontFace: true, verbosity: 0 }).promise;
  } catch (e) {
    if (e && e.name === 'PasswordException') return fail(password ? 'That password did not open it. Try again with the password you were given for this PDF.' : 'This PDF is locked with a password. Type the password below to open it; it is only used here, to unlock the file.', { needsPassword: true, pdfBytes: bytes });
    return fail('This PDF is damaged and the reader could not open it (' + String(e && e.message || e).slice(0, 80) + '). If it opens in another program, print it to a new PDF from there and open that.');
  }
  const pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    if (i % 5 === 1 && doc.numPages > 8) { $('#strip-status').textContent = `Reading ${name}: page ${i} of ${doc.numPages}\u2026`; await pause(0); }
    const p = await doc.getPage(i);
    const vp = p.getViewport({ scale: 1 });
    let pictures = 0;
    try {
      const ops = await p.getOperatorList();
      for (const f of ops.fnArray) if (f === lib.OPS.paintImageXObject || f === lib.OPS.paintInlineImageXObject || f === lib.OPS.paintJpegXObject) pictures++;
    } catch (e) { /* fonts and pictures are only needed for bold, italic and the picture count */ }
    const tc = await p.getTextContent();
    const items = [];
    for (const it of tc.items) {
      if (!('str' in it)) continue;
      let fname = '';
      try { const f = p.commonObjs.get(it.fontName); fname = (f && f.name) || ''; } catch (e) { fname = ''; }
      // text turned on its side is left alone
      if (Math.abs(it.transform[1]) > Math.abs(it.transform[0]) * 0.2) continue;
      items.push({ str: it.str, x: it.transform[4], y: it.transform[5], w: it.width, size: Math.hypot(it.transform[2], it.transform[3]) || it.height, bold: /bold|black|heavy|semibold|demi/i.test(fname), italic: /italic|oblique/i.test(fname) });
    }
    pages.push({ width: vp.width, height: vp.height, items, pictures });
    p.cleanup();
  }
  let info = {};
  try { const meta = await doc.getMetadata(); info = { title: meta.info.Title, author: meta.info.Author, subject: meta.info.Subject, lang: meta.info.Language }; } catch (e) { /* no details */ }
  const outline = [];
  try {
    const o = await doc.getOutline();
    for (const entry of o || []) {
      let dest = entry.dest;
      if (typeof dest === 'string') dest = await doc.getDestination(dest);
      if (Array.isArray(dest) && dest[0]) outline.push({ title: entry.title, level: 1, page: await doc.getPageIndex(dest[0]) });
    }
  } catch (e) { /* bookmarks are optional */ }
  doc.destroy();
  const b = M.readPdfPages(pages, name, { info, outline, size: bytes.length });
  if (password && !b.unreadable) b.issues.unshift({ code: 'pdf-password', level: 'note', title: 'Opened with its password', detail: 'The password was used here to unlock the file and was not kept. The e-book made from it has no password.', count: 1 });
  return b;
}

// ---------------------------------------------------------------- the strip and the verdict
const onPile = () => S.books.filter((b) => !b.inBound);
function renderStrip() {
  const s = M.pileSummary(onPile());
  const parts = [`<b>${s.files}</b> ${s.files === 1 ? 'file' : 'files'} on the pile`, `<b>${s.ready}</b> ready`];
  if (s.mended) parts.push(`<b>${s.mended}</b> ${s.mended === 1 ? 'fault' : 'faults'} mended`);
  if (s.needs) parts.push(`<b>${s.needs}</b> ${s.needs === 1 ? 'thing needs' : 'things need'} you`);
  if (s.cannot) parts.push(`<b>${s.cannot}</b> cannot be made`);
  $('#strip-status').innerHTML = parts.join(' \u00b7 ');
  $('#pile-count').textContent = s.files ? `${s.ready} of ${s.files} ready` : '';
}
function renderVerdict() {
  const b = book();
  const big = $('#verdict-big'), line = $('#verdict-line');
  if (!b) { big.textContent = 'The pile is empty.'; line.textContent = 'Put a file on it: an EPUB, an old Kindle book, a Word document, a saved web page, a text file or a PDF.'; return; }
  if (b.unreadable) { big.textContent = b.locked ? 'Locked by the shop.' : 'This one cannot be made.'; line.textContent = b.unreadable; return; }
  const mended = b.issues.filter((i) => i.level !== 'note' && i.fixed !== false).length;
  const stops = b.issues.filter((i) => i.level === 'stop').length;
  const st = M.bookStats(b);
  const from = M.FORMAT_NAMES[b.format] || b.format;
  line.textContent = '';
  if (b.format === 'epub' && stops) { big.textContent = `${say(mended)} ${mended === 1 ? 'fault' : 'faults'} mended.`; line.append('Send to Kindle and Apple Books would have turned ', h('b', { text: b.fileName }), ' away. It now opens, and this is how it reads.'); }
  else if (b.format === 'epub') { big.textContent = mended ? `${say(mended)} ${mended === 1 ? 'fault' : 'faults'} mended.` : 'Nothing to mend.'; line.append(h('b', { text: b.fileName }), mended ? ' opened, but not properly. Mended, and this is how it reads.' : ' was already sound. Tidied and ready to send.'); }
  else if (b.format === 'bound') { big.textContent = `${say(b.bound.length)} files, one book.`; line.append(`${M.plural(st.chapters, 'chapter')} and ${st.words.toLocaleString('en-GB')} words, with one contents list, ready to read in one go.`); }
  else {
    const has = (code) => b.issues.some((i) => i.code === code);
    const words = `${st.words.toLocaleString('en-GB')} words, about ${M.plural(st.minutes, 'minute')} of reading`;
    const name = h('b', { text: b.fileName });
    const chaps = st.chapters === 1 ? 'one chapter' : `${say(st.chapters).toLowerCase()} chapters`;
    if (b.format === 'pdf') { big.textContent = 'Reflowed to fit any screen.'; line.append(name, ` was laid out for printed pages${has('pdf-reflow') && b.issues.find((i) => i.code === 'pdf-reflow').detail.includes('two columns') ? ', in two columns' : ''}. Its ${words}, now flow at any text size${has('pdf-heads') ? ', with the running heads and page numbers taken out' : ''}.`); }
    else if (b.format === 'mobi' || b.format === 'prc') { big.textContent = 'Out of the old Kindle format.'; line.append(name, ` is a kind of file Send to Kindle no longer takes and Kobo never did. It is now an EPUB of ${chaps}: ${words}.`); }
    else if (b.format === 'html' || b.format === 'mhtml') { big.textContent = 'Just the article.'; line.append(name, ` was a whole web page. The article is kept${has('web-clutter') ? ' and the menus, banners, adverts and comments are left out' : ''}: ${words}.`); }
    else if (b.format === 'txt' || b.format === 'pdb') { big.textContent = `${say(st.chapters)} ${st.chapters === 1 ? 'chapter' : 'chapters'}, found in plain text.`; line.append(name, `${b.encoding && b.encoding !== 'utf-8' ? ' was saved in an old character set' : ' was plain text'}${has('joined-lines') ? ' with a line break every few words' : ''}. It now reads properly, with paragraphs that flow: ${words}.`); }
    else if (b.format === 'docx' || b.format === 'odt' || b.format === 'rtf') { big.textContent = `${say(st.chapters)} ${st.chapters === 1 ? 'chapter' : 'chapters'}${b.issues.some((i) => /headings$/.test(i.code) && i.level === 'note') ? ', from its headings' : ''}.`; line.append(name, ` was a document laid out for printing. It is now an e-book with a contents list: ${words}.`); }
    else { big.textContent = `${say(st.chapters)} ${st.chapters === 1 ? 'chapter' : 'chapters'}, ready to read.`; line.append(name, ` was ${/^[aeiou]/i.test(from) ? 'an' : 'a'} ${from.replace(/\s*\(.*\)/, '')} file. It is now an e-book: ${words}.`); }
  }
}

// ---------------------------------------------------------------- the pile of spines
function renderPile(opts) {
  opts = opts || {};
  const ol = $('#pile');
  ol.textContent = '';
  S.books.forEach((b, i) => {
    if (b.inBound) return;
    const st = b.unreadable ? { words: 0 } : M.bookStats(b);
    const ht = 34 + Math.min(24, Math.round(Math.log2(1 + st.words / 120) * 5));
    const jitter = ((hashStr(b.fileName + b.uid) % 17) - 8);
    const a = b.meta.authors[0];
    const surname = a ? (a.sort || a.name).split(',')[0] : '';
    const fmt = (b.fromZip ? 'zip \u203a ' : '') + (b.format === 'bound' ? 'bound' : (b.fileName.match(/\.([^.]+)$/) || ['', b.format])[1].toLowerCase());
    const btn = h('button', {
      type: 'button', class: 'spine' + (b.unreadable ? ' cannot' : '') + (i < (opts.fresh || 0) ? ' new' : ''),
      style: { '--c': clothOf(b), '--o': jitter + 'px', '--h': ht + 'px', '--d': (i * 45) + 'ms' },
      'aria-current': i === S.sel ? 'true' : 'false',
      'aria-label': `${b.meta.title || b.fileName}${surname ? ' by ' + surname : ''}, ${b.unreadable ? 'cannot be made' : M.plural(st.words, 'word')}`,
      onclick: () => select(i),
    }, h('span', { class: 'spine-inner' },
      h('span', { class: 'spine-title', text: b.meta.title || b.fileName }),
      surname ? h('span', { class: 'spine-author', text: surname }) : null,
      h('span', { class: 'spine-fmt', text: fmt })),
    S.made.has(b.uid) ? h('span', { class: 'spine-stamp', text: 'made' }) : null);
    ol.append(h('li', {}, btn));
  });
}
function select(i) {
  if (i === S.sel) return;
  S.sel = i; S.chapter = firstTextChapter(book()); S.page = 0;
  renderAll({});
}

// ---------------------------------------------------------------- the reader: real pages, as the device would lay them out
let shadow = null, flow = null;
const PREVIEW_CSS = `
:host { display: block; height: 100%; }
.flow { height: 100%; column-fill: auto; font-family: var(--sans); color: #1b1c1a; line-height: 1.5; text-align: justify; -webkit-hyphens: auto; hyphens: auto; overflow-wrap: break-word; will-change: transform; }
.flow img { max-height: 92%; break-inside: avoid; display: block; margin: 0 auto; }
.flow h1, .flow h2, .flow h3 { text-align: left; }
.flow a { color: inherit; }
.flow a[data-jump] { cursor: pointer; }
.flow table { font-size: .9em; }
.flow > section:first-child > :first-child { margin-top: 0; }
.cover-page { height: 100%; display: flex; align-items: center; justify-content: center; }
.cover-page img, .cover-page canvas { max-width: 100%; max-height: 100%; }
.note-page { font-family: var(--sans); text-align: left; hyphens: none; }
.note-page h2 { font-size: 1.3em; margin: 1.5em 0 .5em; }
`;
function blobUrl(b, key) {
  const k = b.uid + '|' + key;
  if (S.blobUrls.has(k)) return S.blobUrls.get(k);
  const r = b.resources[key];
  if (!r) return null;
  const url = URL.createObjectURL(new Blob([r.bytes], { type: r.mime }));
  S.blobUrls.set(k, url);
  return url;
}
// the model's tree to DOM nodes, building only safe elements
function toDom(b, nodes, parent) {
  for (const n of nodes) {
    if (n.t === 3) { parent.append(document.createTextNode(n.v)); continue; }
    if (n.t !== 1 || !/^[a-z][a-z0-9]*$/.test(n.n)) continue;
    const e = document.createElement(n.n);
    for (const [k, v] of Object.entries(n.a)) {
      if (k === 'src') { const u = blobUrl(b, v); if (u) e.setAttribute('src', u); continue; }
      if (k === 'href') {
        if (/^[#@]/.test(v)) e.setAttribute('data-jump', v);
        else e.setAttribute('title', v);
        continue;
      }
      if (k === 'style') continue;
      if (/^(id|class|alt|title|colspan|rowspan|start|lang|dir)$/.test(k)) e.setAttribute(k, v);
      if (k === 'xml:lang') e.setAttribute('lang', v);
    }
    toDom(b, n.c, e);
    parent.append(e);
  }
}
function previewCss(b) {
  let css = PREVIEW_CSS + M.BASE_CSS;
  if (b && b.keepLook) css += '\n' + b.styles.map((s) => s.clean || '').join('\n').replace(/url\s*\([^)]*\)/gi, 'none').replace(/@import[^;]*;/gi, '');
  return css;
}
function renderScreen() {
  const host = $('#screen-body');
  if (!shadow) shadow = host.attachShadow({ mode: 'open' });
  const b = book();
  $('#reader').setAttribute('data-shape', S.shape);
  $('#shape').value = S.shape;
  shadow.textContent = '';
  shadow.append(h('style', { text: previewCss(b) }));
  flow = h('div', { class: 'flow' });
  shadow.append(flow);
  const W = host.clientWidth, G = 40;
  flow.style.columnWidth = W + 'px';
  flow.style.columnGap = G + 'px';
  flow.style.fontSize = SIZES[S.size] + 'px';
  $('#screen-title').textContent = b ? (b.meta.title || b.fileName) : '';
  if (!b) { flow.append(h('div', { class: 'note-page' }, h('h2', { text: 'Nothing on the pile' }), h('p', { text: 'Put a file on the pile and it appears here, laid out as your reader would show it.' }))); finishScreen(W, G, null); return; }
  if (b.unreadable) {
    flow.append(h('div', { class: 'note-page' }, h('h2', { text: b.locked ? 'Locked' : 'Cannot be opened' }), h('p', { text: b.unreadable })));
    finishScreen(W, G, null); return;
  }
  const ch = b.chapters[Math.min(S.chapter, b.chapters.length - 1)];
  flow.setAttribute('lang', b.meta.language || 'en');
  const sec = h('section', { class: 'chapter' });
  toDom(b, ch.nodes, sec);
  flow.append(sec);
  flow.addEventListener('click', (e) => {
    const a = e.target.closest('[data-jump]');
    if (a) { e.preventDefault(); jump(a.getAttribute('data-jump')); return; }
    // a tap on either half turns the page, as on a reader
    const r = host.getBoundingClientRect();
    turn(e.clientX - r.left < r.width / 3 ? -1 : 1);
  });
  finishScreen(W, G, ch);
}
function finishScreen(W, G, ch) {
  const b = book();
  // measure once laid out
  const measure = () => {
    const step = W + G;
    S.pages = Math.max(1, Math.round((flow.scrollWidth + G) / step));
    if (S.page === -1) S.page = S.pages - 1;
    S.page = Math.max(0, Math.min(S.page, S.pages - 1));
    flow.style.transform = `translateX(${-S.page * step}px)`;
    const total = b && !b.unreadable ? b.chapters.length : 0;
    const chName = ch && ch.title !== (b && b.meta.title) ? ch.title : '';
    $('#screen-chapter').textContent = chName.length > 34 ? chName.slice(0, 33) + '\u2026' : chName;
    if (ch) {
      const words = M.chapterWords(ch);
      const left = Math.round(words * (1 - (S.page + 1) / S.pages) / 230);
      $('#screen-loc').textContent = `Chapter ${S.chapter + 1} of ${total} \u00b7 page ${S.page + 1} of ${S.pages}`;
      $('#screen-left').textContent = left > 0 ? `${left} min left in chapter` : (S.chapter + 1 < total ? 'Next chapter \u203a' : 'The end');
      $('#page-count').textContent = `Page ${S.page + 1} of ${S.pages}`;
    } else { $('#screen-loc').textContent = ''; $('#screen-left').textContent = ''; $('#page-count').textContent = ''; }
  };
  if (document.fonts && document.fonts.status !== 'loaded') document.fonts.ready.then(measure);
  measure();
}
function turn(by) {
  const b = book();
  if (!b || b.unreadable) return;
  let p = S.page + by;
  if (p >= S.pages) { if (S.chapter + 1 < b.chapters.length) { S.chapter++; S.page = 0; renderScreen(); flash(); } return; }
  if (p < 0) { if (S.chapter > 0) { S.chapter--; S.page = -1; renderScreen(); flash(); } return; }
  S.page = p;
  const W = $('#screen-body').clientWidth;
  flow.style.transform = `translateX(${-S.page * (W + 40)}px)`;
  finishScreen(W, 40, b.chapters[S.chapter]);
  flash();
}
function flash() {
  if (REDUCED) return;
  const s = $('#screen');
  s.classList.remove('flash'); void s.offsetWidth; s.classList.add('flash');
}
function jump(href) {
  const b = book();
  let key = null, frag = '';
  if (href.startsWith('@')) { const k = href.indexOf('#'); key = k < 0 ? href.slice(1) : href.slice(1, k); frag = k < 0 ? '' : href.slice(k + 1); }
  else frag = href.slice(1);
  let target = -1;
  if (frag) target = b.chapters.findIndex((c) => M.find(M.el('#', {}, c.nodes), (x) => x.a && x.a.id === frag));
  if (target < 0 && key) target = b.chapters.findIndex((c) => c.key === key);
  if (target < 0) return;
  S.chapter = target; S.page = 0;
  renderScreen();
  if (frag) {
    const node = shadow.getElementById(frag);
    if (node) { const W = $('#screen-body').clientWidth; S.page = Math.floor(node.offsetLeft / (W + 40)); turn(0); }
  }
  flash();
}

// ---------------------------------------------------------------- errata
const LEVEL_ORDER = ['stop', 'shows', 'tidy', 'note'];
function renderErrata() {
  const body = $('#errata-body');
  body.textContent = '';
  const b = book();
  if (!b) { body.append(h('p', { class: 'intro', text: 'Nothing on the pile yet. Put a file on it, and everything wrong with it, and what was done about it, is listed here.' })); return; }
  const parts = b.boundUids ? S.books.filter((x) => b.boundUids.includes(x.uid)) : [];
  const off = h('button', { type: 'button', class: 'link-btn', onclick: () => takeOff(b), text: parts.length ? 'Take it apart again' : 'Take it off the pile' });
  body.append(h('div', { class: 'whose-row' }, parts.length
    ? h('p', { class: 'whose' }, `Bound from ${M.plural(parts.length, 'file')}: `, parts.map((x, k) => [k ? ', ' : '', h('b', { text: x.fileName })]))
    : h('p', { class: 'whose' }, 'In ', h('b', { text: b.fileName }), ` \u00b7 ${M.FORMAT_NAMES[b.format] || b.format} \u00b7 ${M.sizeText(b.size || 0)}${b.fromZip ? ' \u00b7 from ' + b.fromZip : ''}`), off));
  if (b.unreadable) {
    const box = h('div', { class: 'cannot-box' }, h('h3', { text: b.locked ? 'Locked by the shop that sold it' : b.needsPassword ? 'Locked with a password' : 'This file cannot be made into an e-book' }), h('p', { text: b.unreadable }));
    if (b.needsPassword) {
      const pw = h('input', { type: 'password', id: 'pdf-password', autocomplete: 'off', 'aria-label': 'Password for ' + b.fileName });
      const go = async () => {
        const nb = await readPdf(b.pdfBytes, b.fileName, pw.value);
        prepare(nb);
        S.books[S.sel] = nb; S.chapter = firstTextChapter(nb); S.page = 0;
        renderAll({});
        if (!nb.unreadable) toast(`Unlocked ${nb.fileName}.`);
      };
      pw.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
      box.append(h('div', { class: 'bind-row' }, h('label', { class: 'field' }, 'Password', pw), h('button', { type: 'button', class: 'lead-btn', onclick: go, text: 'Open it' })));
    }
    body.append(box);
  } else {
    for (const level of LEVEL_ORDER) {
      const list = b.issues.filter((i) => i.level === level);
      if (!list.length) continue;
      const group = h('div', { class: 'errata-group lv-' + level });
      group.append(h('h3', {}, h('span', { class: 'key', 'aria-hidden': 'true' }), `${M.LEVELS[level]} (${list.length})`));
      const ul = h('ul', { class: 'errata-list' });
      list.forEach((i, k) => {
        const needs = i.fixed === false;
        const li = h('li', { class: 'erratum' + (needs ? ' needs' : ''), style: { '--i': k } },
          h('span', { class: 'tick', 'aria-label': needs ? 'Needs you' : level === 'note' ? 'Done' : 'Mended' }, needs ? '!' : level === 'note' ? '\u00b7' : '\u2713'),
          h('div', {}, h('h4', { text: i.title }), h('p', { text: i.detail }), erratumActions(b, i)));
        ul.append(li);
      });
      group.append(ul);
      body.append(group);
    }
    if (!b.issues.length) body.append(h('p', { class: 'intro', text: 'Nothing was wrong with this file.' }));
  }
  // the whole pile at a glance
  if (S.books.length > 1) {
    const det = h('details', { class: 'all-files' }, h('summary', { text: `Every file on the pile (${S.books.length})` }));
    const table = h('table', { class: 'ledger' }, h('thead', {}, h('tr', {}, h('th', { text: 'File' }), h('th', { text: 'Became' }), h('th', { class: 'num', text: 'Mended' }), h('th', { class: 'num', text: 'Needs you' }))));
    const tb = h('tbody');
    S.books.forEach((x, i) => {
      const mended = x.issues.filter((k) => k.level !== 'note' && k.fixed !== false).length;
      const needs = x.issues.filter((k) => k.level !== 'note' && k.fixed === false).length;
      tb.append(h('tr', {}, h('td', {}, h('button', { type: 'button', onclick: () => { select(i); $('#errata').scrollIntoView(); }, text: x.fileName })), h('td', { text: x.unreadable ? (x.locked ? 'Locked: cannot be made' : 'Cannot be made') : x.meta.title }), h('td', { class: 'num', text: x.unreadable ? '' : String(mended) }), h('td', { class: 'num', text: x.unreadable ? '' : String(needs) })));
    });
    table.append(tb);
    det.append(table);
    body.append(det);
  }
}
function takeOff(b) {
  const i = S.books.indexOf(b);
  if (i < 0) return;
  S.books.splice(i, 1);
  let msg = `${b.meta.title || b.fileName} is off the pile.`;
  if (b.boundUids) { for (const x of S.books) if (x.inBound === b.uid) x.inBound = null; msg = `${b.meta.title} is taken apart: its ${M.plural(b.boundUids.length, 'file')} are back on the pile.`; }
  const visible = S.books.map((x, k) => [x, k]).filter(([x]) => !x.inBound);
  S.sel = visible.length ? visible[Math.min(visible.length - 1, Math.max(0, visible.findIndex(([, k]) => k >= i)))][1] : 0;
  S.chapter = firstTextChapter(book()); S.page = 0;
  renderAll({});
  $('#top').scrollIntoView();
  toast(msg);
}
function erratumActions(b, i) {
  const box = h('div', { class: 'act' });
  if ((i.code === 'title-file-name' || i.code === 'no-title') && b.suggestions.title.length) {
    for (const s of b.suggestions.title) box.append(h('button', { type: 'button', class: 'pick', 'aria-pressed': String(b.meta.title === s.value), onclick: () => { M.applyMeta(b, { title: s.value }); touched(b); renderAll({ keepScroll: true }); } }, s.value, h('small', { text: 'from ' + s.from })));
  }
  if (i.code === 'no-language' || i.code === 'language-mismatch') {
    const opts = new Set([b.meta.language].concat(b.suggestions.language.map((s) => s.value)).filter(Boolean));
    if (opts.size > 1) for (const v of opts) if (v) box.append(h('button', { type: 'button', class: 'pick', 'aria-pressed': String(b.meta.language === v), onclick: () => { M.applyMeta(b, { language: v }); i.fixed = true; touched(b); renderAll({ keepScroll: true }); } }, M.LANG_NAMES[v.split('-')[0]] || v, h('small', { text: v })));
  }
  if (i.code === 'no-author' && i.fixed === false) box.append(h('button', { type: 'button', class: 'plain-btn', onclick: () => { $('#title-page').scrollIntoView(); setTimeout(() => $('#tp-author') && $('#tp-author').focus(), 300); }, text: 'Add the author on the title page' }));
  return box.childNodes.length ? box : null;
}

// ---------------------------------------------------------------- the title page
const LANG_CHOICES = ['en', 'en-GB', 'en-US', 'cs', 'sk', 'de', 'fr', 'es', 'it', 'pl', 'nl', 'pt', 'hu', 'ru', 'uk', 'sv', 'da', 'ro', 'hr', 'zh', 'ja'];
function renderTitle() {
  const body = $('#title-body');
  body.textContent = '';
  const b = book();
  if (!b || b.unreadable) { body.append(h('p', { class: 'intro', text: b ? 'There are no details to set for a file that cannot be made into an e-book.' : 'The title, author, language, series and cover of the book you pick on the pile are set here.' })); return; }
  const m = b.meta;
  const update = (edits) => { M.applyMeta(b, edits); touched(b); renderStrip(); renderPile(); renderVerdict(); renderErrata(); $('#screen-title').textContent = m.title; renderLibLine(); drawCoverPreview(); renderCounts(); };
  const title = h('textarea', { class: 'tp-title', id: 'tp-title', rows: '1', 'aria-label': 'Title', spellcheck: 'false' });
  title.value = m.title;
  // the box grows with the title, as a title page would
  const fit = () => { title.style.height = 'auto'; title.style.height = title.scrollHeight + 'px'; };
  title.addEventListener('input', () => { update({ title: title.value.replace(/\n/g, ' ') }); fit(); });
  title.addEventListener('keydown', (e) => { if (e.key === 'Enter') e.preventDefault(); });
  requestAnimationFrame(fit);
  const author = h('input', { class: 'tp-author', id: 'tp-author', 'aria-label': 'Author, or several separated by semicolons', placeholder: 'Who wrote it', value: m.authors.map((a) => a.name).join('; ') });
  const sortLine = h('p', { class: 'tp-sort' });
  const showSort = () => { sortLine.textContent = m.authors.length ? 'Filed under ' + m.authors.map((a) => a.sort).join('; ') : 'Not filed under anyone yet'; };
  author.addEventListener('input', () => { update({ authors: author.value }); showSort(); });
  showSort();
  const sugg = h('div', { class: 'tp-sugg' });
  for (const s of b.suggestions.title) if (s.value !== m.title) sugg.append(h('button', { type: 'button', class: 'pick', onclick: () => { title.value = s.value; update({ title: s.value }); sugg.remove(); } }, s.value, h('small', { text: 'from ' + s.from })));
  for (const s of b.suggestions.authors) if (!m.authors.some((a) => a.name === s.value)) sugg.append(h('button', { type: 'button', class: 'pick', onclick: () => { author.value = s.value; update({ authors: s.value }); showSort(); } }, 'by ' + s.value, h('small', { text: 'from ' + s.from })));
  const lang = h('select', { id: 'tp-lang' });
  const langs = new Set([m.language].concat(b.suggestions.language.map((x) => x.value), LANG_CHOICES).filter(Boolean));
  for (const l of langs) lang.append(h('option', { value: l, text: `${M.LANG_NAMES[l.split('-')[0]] || l} (${l})` }));
  lang.value = m.language;
  lang.addEventListener('change', () => { update({ language: lang.value }); const i = b.issues.find((x) => x.code === 'language-mismatch'); if (i) i.fixed = true; });
  const field = (label, key, attrs) => { const inp = h(attrs && attrs.tag || 'input', Object.assign({ id: 'tp-' + key }, attrs || {})); inp.value = m[key] || ''; inp.addEventListener('input', () => update({ [key]: inp.value })); return h('label', { class: 'field' + (attrs && attrs.wide ? ' wide' : '') }, label, inp); };
  const sheet = h('div', { class: 'tp-sheet' },
    title,
    h('div', { class: 'tp-by' }, h('span', { text: 'by' }), author),
    sortLine,
    sugg.childNodes.length ? sugg : null,
    h('div', { class: 'tp-grid' },
      h('label', { class: 'field' }, 'Language, for the dictionary and hyphenation', lang),
      field('Series', 'series', { placeholder: 'If it is part of one' }),
      field('Number in the series', 'seriesIndex', { inputmode: 'decimal', placeholder: 'For example 2' }),
      field('Publisher or source', 'publisher'),
      field('Date', 'date', { placeholder: 'YYYY-MM-DD' }),
      field('Description, shown in your library', 'description', { tag: 'textarea', wide: true })));
  // cover
  const frame = h('div', { class: 'cover-frame', id: 'cover-frame' });
  const styles = h('div', { class: 'cover-styles', role: 'group', 'aria-label': 'Cover colour' });
  CLOTHS.slice(0, 6).forEach((c, k) => styles.append(h('button', { type: 'button', style: { background: c }, 'aria-label': 'Cover colour ' + (k + 1), 'aria-pressed': String(b.makeCover && b.coverStyle === k), onclick: () => { b.coverStyle = k; b.cloth = null; b.makeCover = true; b.ownCover = null; touched(b); renderTitle(); renderPile(); } })));
  const pick = h('input', { type: 'file', accept: 'image/*', 'aria-label': 'Use a picture of your own as the cover' });
  pick.addEventListener('change', async () => {
    const f = pick.files[0]; if (!f) return;
    const bytes = new Uint8Array(await f.arrayBuffer());
    const kind = M.sniffImage(bytes);
    if (!kind) { toast('That file is not a picture this page can read.'); return; }
    const conv = /jpeg|png/.test(kind.mime) && bytes.length < 2e6 ? { bytes, mime: kind.mime } : await convertImage(bytes, kind.mime, 1600);
    if (!conv) { toast('This browser cannot open that kind of picture. Try a JPEG or PNG.'); return; }
    b.ownCover = conv; b.makeCover = false; touched(b); renderTitle();
  });
  const coverCol = h('div', { class: 'cover-col' }, h('h3', { text: 'Cover' }), frame,
    h('p', { class: 'whose', text: b.ownCover ? 'Your picture.' : b.cover && !b.makeCover ? 'The book\u2019s own cover.' : 'A plain cover, made from the title and author.' }),
    styles,
    h('div', { class: 'extras' },
      h('label', { class: 'plain-btn file-btn' }, 'Use a picture', pick),
      b.cover && (b.makeCover || b.ownCover) ? h('button', { type: 'button', class: 'plain-btn', onclick: () => { b.makeCover = false; b.ownCover = null; touched(b); renderTitle(); }, text: 'Its own cover' }) : null),
    h('div', { class: 'libline', id: 'libline' }));
  body.append(h('div', { class: 'tp' }, sheet, coverCol));
  drawCoverPreview();
  renderLibLine();
}
function renderLibLine() {
  const b = book(); const box = $('#libline');
  if (!box || !b) return;
  box.textContent = '';
  const img = h('img', { alt: '' });
  coverBlob(b).then((bl) => { if (bl) img.src = URL.createObjectURL(bl); });
  box.append(img, h('span', {}, h('b', { text: b.meta.title || 'Untitled' }), (b.meta.authors[0] ? b.meta.authors[0].name : 'Unknown author') + (b.meta.series ? ` \u00b7 ${b.meta.series}${b.meta.seriesIndex ? ' ' + b.meta.seriesIndex : ''}` : '')));
}
// covers made from the title and author, drawn in the page
function drawCover(b, w, hgt, forFile) {
  const c = h('canvas', { width: w, height: hgt });
  const g = c.getContext('2d');
  const cloth = CLOTHS[b.coverStyle % CLOTHS.length];
  g.fillStyle = cloth; g.fillRect(0, 0, w, hgt);
  // cloth weave and a lit edge from the top left
  // the weave only on screen: in the file it would triple the size of the picture
  if (!forFile) { g.globalAlpha = 0.05; g.fillStyle = '#fff'; for (let x = 0; x < w; x += 3) g.fillRect(x, 0, 1, hgt); }
  g.globalAlpha = 0.12;
  const grad = g.createLinearGradient(0, 0, w, hgt); grad.addColorStop(0, '#fff'); grad.addColorStop(0.5, 'rgba(255,255,255,0)'); grad.addColorStop(1, 'rgba(0,0,0,.6)');
  g.fillStyle = grad; g.fillRect(0, 0, w, hgt);
  g.globalAlpha = 1;
  const u = w / 100;
  g.strokeStyle = '#d8c68e'; g.lineWidth = u * 0.5;
  g.strokeRect(u * 6, u * 6, w - u * 12, hgt - u * 12);
  g.fillStyle = '#d8c68e';
  g.textBaseline = 'top';
  // the title, as large as fits
  const title = b.meta.title || 'Untitled';
  let size = u * 13, lines;
  const wrap = (text, px) => { g.font = `800 ${px}px "Atkinson Hyperlegible Next", sans-serif`; const words = text.split(/\s+/); const out = []; let cur = ''; for (const wd of words) { const t = cur ? cur + ' ' + wd : wd; if (g.measureText(t).width > w - u * 24 && cur) { out.push(cur); cur = wd; } else cur = t; } if (cur) out.push(cur); return out; };
  do { lines = wrap(title, size); size *= 0.92; } while ((lines.length * size * 1.12 > hgt * 0.5 || lines.some((l) => g.measureText(l).width > w - u * 24)) && size > u * 4);
  let y = hgt * 0.16;
  for (const l of lines) { g.fillText(l, u * 12, y); y += size * 1.15; }
  g.fillRect(u * 12, y + u * 3, u * 16, u * 0.8);
  if (b.meta.series) { g.font = `400 ${u * 4.2}px "Atkinson Hyperlegible Next", sans-serif`; g.fillText(`${b.meta.series}${b.meta.seriesIndex ? ', ' + b.meta.seriesIndex : ''}`, u * 12, y + u * 7); }
  const who = b.meta.authors.map((a) => a.name).join(', ');
  if (who) { g.font = `700 ${u * 5.6}px "Atkinson Hyperlegible Next", sans-serif`; g.fillText(who, u * 12, hgt - u * 20); }
  return c;
}
function drawCoverPreview() {
  const b = book(); const frame = $('#cover-frame');
  if (!frame || !b) return;
  frame.textContent = '';
  if (b.ownCover) frame.append(h('img', { alt: 'Cover', src: URL.createObjectURL(new Blob([b.ownCover.bytes], { type: b.ownCover.mime })) }));
  else if (b.cover && !b.makeCover) frame.append(h('img', { alt: 'Cover', src: blobUrl(b, b.cover) }));
  else frame.append(drawCover(b, 500, 800));
}
function coverBlob(b) {
  if (b.ownCover) return Promise.resolve(new Blob([b.ownCover.bytes], { type: b.ownCover.mime }));
  if (b.cover && !b.makeCover && b.resources[b.cover]) return Promise.resolve(new Blob([b.resources[b.cover].bytes], { type: b.resources[b.cover].mime }));
  return new Promise((res) => drawCover(b, 1000, 1600, true).toBlob(res, 'image/jpeg', 0.85));
}

// ---------------------------------------------------------------- chapters
const ICONS = {
  up: 'M12 5 6 11h4v8h4v-8h4z', down: 'M12 19l6-6h-4V5h-4v8H6z', merge: 'M5 5h14v3H5zm0 11h14v3H5zm5-6h4v2h-4z', split: 'M5 6h14v3H5zm0 9h14v3H5z', drop: 'M7 6l10 12M17 6L7 18',
};
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', '18'); svg.setAttribute('height', '18'); svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', ICONS[name]);
  if (name === 'drop') { p.setAttribute('stroke', 'currentColor'); p.setAttribute('stroke-width', '2.2'); p.setAttribute('fill', 'none'); p.setAttribute('stroke-linecap', 'round'); } else p.setAttribute('fill', 'currentColor');
  svg.append(p);
  return svg;
}
function renderChapters() {
  const body = $('#chapters-body');
  body.textContent = '';
  const b = book();
  if (b && !b.unreadable) {
    body.append(h('p', { class: 'intro', text: 'Type over a name to rename the chapter and its heading. The order here is the order of the book and its contents; tap a number to show that chapter on the reader. The tools on each line move it up or down, join it to the next chapter, split it at its own headings or leave it out.' }));
    const ol = h('ol', { class: 'toc-list' });
    const redo = () => { touched(b); renderChapters(); renderScreen(); renderCounts(); renderPile(); renderStrip(); };
    b.chapters.forEach((c, i) => {
      const name = h('input', { value: c.title, 'aria-label': `Name of chapter ${i + 1}` });
      name.addEventListener('input', () => { M.editChapters(b, { do: 'rename', i, title: name.value }); touched(b); if (i === S.chapter) $('#screen-chapter').textContent = c.title; });
      const canSplit = c.nodes.some((n) => n.t === 1 && /^h[12]$/.test(n.n)) && c.nodes.filter((n) => n.t === 1 && /^h[12]$/.test(n.n)).length > 1;
      ol.append(h('li', { class: 'toc-row', style: { '--i': Math.min(i, 12) } },
        h('button', { type: 'button', class: 'icon-btn no', 'aria-label': `Show chapter ${i + 1} on the reader`, onclick: () => { S.chapter = i; S.page = 0; renderScreen(); $('#top').scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth' }); }, text: String(i + 1) }),
        h('div', { class: 'toc-name' }, name, h('i', { 'aria-hidden': 'true' }), h('span', { class: 'w', text: M.chapterWords(c).toLocaleString('en-GB') + ' words' })),
        h('div', { class: 'toc-tools' },
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Move chapter ${i + 1} up`, title: `Move chapter ${i + 1} up`, disabled: i === 0, onclick: () => { M.editChapters(b, { do: 'move', i, by: -1 }); redo(); } }, icon('up')),
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Move chapter ${i + 1} down`, title: `Move chapter ${i + 1} down`, disabled: i === b.chapters.length - 1, onclick: () => { M.editChapters(b, { do: 'move', i, by: 1 }); redo(); } }, icon('down')),
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Join chapter ${i + 1} with the next one`, title: `Join chapter ${i + 1} with the next one`, disabled: i === b.chapters.length - 1, onclick: () => { M.editChapters(b, { do: 'merge', i }); redo(); } }, icon('merge')),
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Split chapter ${i + 1} at its headings`, title: `Split chapter ${i + 1} at its headings`, disabled: !canSplit, onclick: () => { M.editChapters(b, { do: 'split', i }); redo(); } }, icon('split')),
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Leave chapter ${i + 1} out`, title: `Leave chapter ${i + 1} out`, disabled: b.chapters.length < 2, onclick: () => { M.editChapters(b, { do: 'drop', i }); if (S.chapter >= b.chapters.length) S.chapter = b.chapters.length - 1; redo(); toast(`Chapter ${i + 1} left out of the book.`); } }, icon('drop')))));
    });
    body.append(ol);
  } else body.append(h('p', { class: 'intro', text: b ? 'A file that cannot be made into an e-book has no chapters to arrange.' : 'The chapters of the book you pick on the pile are listed here, to rename, reorder, join or split.' }));
  // binding several into one
  const usable = S.books.map((x, i) => [x, i]).filter(([x]) => !x.unreadable && x.format !== 'bound' && !x.inBound);
  if (usable.length >= 2) {
    const list = h('ul', { class: 'bind-list' });
    for (const [x, i] of usable) list.append(h('li', {}, h('label', {}, h('input', { type: 'checkbox', value: String(i), checked: S.bindPick ? S.bindPick.has(x.uid) : ['docx', 'html', 'md', 'mhtml', 'pdf'].includes(x.format) }), h('span', { text: x.meta.title || x.fileName }))));
    const name = h('input', { id: 'bind-name', value: recall('bind-name', 'Reading pack') });
    body.append(h('div', { class: 'bind' },
      h('h3', { text: 'Bind several into one book' }),
      h('p', { class: 'intro', text: 'For a week\u2019s reading: notes, articles and chapters in one book with one contents list, so it is one thing to send and one thing to open on the train.' }),
      list,
      h('div', { class: 'bind-row' }, h('label', { class: 'field' }, 'Call it', name), h('button', { type: 'button', class: 'lead-btn', onclick: () => {
        const picked = $$('input[type=checkbox]', list).filter((x) => x.checked).map((x) => S.books[+x.value]);
        if (picked.length < 2) { toast('Tick at least two files to bind together.'); return; }
        store('bind-name', name.value);
        const bound = M.bindBooks(picked, { title: name.value || 'Reading pack' });
        prepare(bound);
        bound.boundUids = picked.map((p) => p.uid);
        // the parts go inside the bound book, so they are not made twice
        for (const p of picked) p.inBound = bound.uid;
        S.books.unshift(bound); S.sel = 0; S.chapter = 0; S.page = 0;
        renderAll({ fresh: 1 });
        $('#top').scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth' });
        toast(`Bound ${M.plural(picked.length, 'file')} into "${bound.meta.title}". It is on top of the pile.`);
      }, text: 'Bind them into one book' }))));
  }
}

// ---------------------------------------------------------------- take away
// plan: { width, height, mime, quality, grey } from the model, or a number for the longest side
async function convertImage(bytes, mime, plan) {
  try {
    const bmp = await createImageBitmap(new Blob([bytes], { type: mime }));
    if (typeof plan === 'number') plan = { width: plan, height: plan, mime: mime === 'image/png' ? 'image/png' : 'image/jpeg', quality: 0.86 };
    // the browser has already turned a phone photo upright, so the size is worked out from the picture as drawn
    const longest = Math.max(plan.width || 0, plan.height || 0) || Infinity;
    const s = Math.min(1, longest / Math.max(bmp.width, bmp.height));
    const c = h('canvas', { width: Math.max(1, Math.round(bmp.width * s)), height: Math.max(1, Math.round(bmp.height * s)) });
    const g = c.getContext('2d');
    if (plan.mime === 'image/jpeg') { g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); }
    g.imageSmoothingQuality = 'high';
    g.drawImage(bmp, 0, 0, c.width, c.height);
    if (plan.grey) {
      const img = g.getImageData(0, 0, c.width, c.height);
      const d = img.data;
      for (let i = 0; i < d.length; i += 4) { const y = Math.round(0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]); d[i] = d[i + 1] = d[i + 2] = y; }
      g.putImageData(img, 0, 0);
    }
    const blob = await new Promise((r) => c.toBlob(r, plan.mime, plan.quality));
    if (!blob) return null;
    return { bytes: new Uint8Array(await blob.arrayBuffer()), mime: plan.mime, width: c.width, height: c.height };
  } catch (e) { return null; }
}
async function pictureFor(b, key, preset) {
  const r = b.resources[key];
  const plan = M.picturePlan(r, preset, key === b.cover);
  if (!plan.convert) return null;
  const ck = b.uid + '|' + key + '|' + preset;
  if (S.conv.has(ck)) return S.conv.get(ck);
  let c = await convertImage(r.bytes, r.mime, plan);
  // flat graphics often come out smaller as PNG than as JPEG: try both and keep the smaller
  if (r.mime === 'image/png' && plan.mime === 'image/jpeg') { const alt = await convertImage(r.bytes, r.mime, Object.assign({}, plan, { mime: 'image/png' })); if (alt && (!c || alt.bytes.length < c.bytes.length)) c = alt; }
  // a conversion is used when the reader needs it, when it is smaller, or when it is a much smaller picture for not many more bytes
  const smaller = plan.width && r.width && plan.width < r.width;
  if (c && READER_OK.has(r.mime) && c.bytes.length >= r.bytes.length && !(smaller && c.bytes.length < r.bytes.length * 1.5)) c = null;
  S.conv.set(ck, c);
  return c;
}
const READER_OK = new Set(['image/jpeg', 'image/png', 'image/gif', 'image/svg+xml']);
async function makeOne(b, device) {
  const cacheKey = b.rev + '|' + device + '|' + S.pictures;
  const cached = S.built.get(b.uid);
  if (cached && cached.key === cacheKey) return cached.out;
  const images = {};
  let before = 0, after = 0;
  for (const k of Object.keys(b.resources)) {
    if (k === b.cover && (b.makeCover || b.ownCover)) continue;
    const c = await pictureFor(b, k, S.pictures);
    before += b.resources[k].bytes.length;
    after += c ? c.bytes.length : b.resources[k].bytes.length;
    if (c) images[k] = c;
  }
  let cover = null;
  if (b.ownCover) cover = b.ownCover;
  else if (b.makeCover || !b.cover) { const bl = await coverBlob(b); if (bl) cover = { bytes: new Uint8Array(await bl.arrayBuffer()), mime: 'image/jpeg' }; }
  const out = M.buildEpub(b, { kepub: device === 'kobo', images, cover, when: new Date() });
  out.pictures = { before, after };
  S.built.set(b.uid, { key: cacheKey, out });
  return out;
}
let takeToken = 0;
async function renderTake() {
  const body = $('#take-body');
  const token = ++takeToken;
  body.textContent = '';
  const devices = h('div', { class: 'devices', role: 'radiogroup', 'aria-label': 'Which reader are these for?' });
  for (const [key, d] of Object.entries(M.DEVICES)) {
    const inp = h('input', { type: 'radio', name: 'device', value: key, checked: S.device === key });
    inp.addEventListener('change', () => { S.device = key; store('device', key); renderTake(); renderCounts(); });
    devices.append(h('label', { class: 'device' }, inp, h('b', { text: d.name }), h('span', { text: key === 'kindle' ? 'by Send to Kindle' : key === 'kobo' ? 'as .kepub.epub, by cable' : key === 'apple' ? 'in the Books app' : 'PocketBook, Tolino, phones' })));
  }
  body.append(h('p', { class: 'intro', text: 'Which reader are these for? It decides the kind of file and how it gets there.' }), devices);
  const usable = onPile().filter((b) => !b.unreadable);
  const list = h('ul', { class: 'outputs', 'aria-live': 'polite' });
  const plan = h('div', {}, h('p', { class: 'send-plan', text: usable.length ? 'Working out the sizes\u2026' : 'Nothing on the pile can be made into an e-book yet.' }));
  body.append(plan);
  const progress = h('p', { class: 'progress', 'aria-live': 'polite' });
  const make = h('button', { type: 'button', class: 'make-btn', disabled: !usable.length, text: usable.length > 1 ? `Make ${say(usable.length).toLowerCase()} e-books` : 'Make the e-book' });
  const extras = h('div', { class: 'extras' },
    h('button', { type: 'button', class: 'plain-btn', disabled: !book() || book().unreadable, onclick: () => { const b = book(); download(fileBase(b) + '.txt', '\ufeff' + M.bookToText(b), 'text/plain;charset=utf-8'); toast('Saved the plain text of this book.'); }, text: 'This book as plain text' }),
    h('button', { type: 'button', class: 'plain-btn', disabled: !book(), onclick: () => { const b = book(); download(fileBase(b) + ' - what was mended.txt', '\ufeff' + M.mendReport(b), 'text/plain;charset=utf-8'); toast('Saved the record of what was found and mended.'); }, text: 'What was mended (.txt)' }),
    h('button', { type: 'button', class: 'plain-btn', onclick: () => { download('pocket-edition-pile.csv', M.pileCsv(S.books), 'text/csv;charset=utf-8'); toast('Saved a list of the pile for a spreadsheet.'); }, text: 'List of the pile (.csv)' }),
    h('button', { type: 'button', class: 'plain-btn', disabled: !S.books.length, onclick: savePileNow, text: 'Save the pile to carry on later' }));
  body.append(h('div', { class: 'make-row' }, make, progress));
  const done = h('div', { id: 'done-box' });
  body.append(done);
  const mail = h('div');
  body.append(mail);
  const preset = M.PICTURE_PRESETS[S.pictures] || M.PICTURE_PRESETS.reader;
  body.append(h('details', { class: 'more' }, h('summary', {}, 'Pictures: ', h('b', { text: preset.label })), renderPictures()));
  body.append(h('details', { class: 'more', open: true }, h('summary', {}, 'What will be made: ', h('b', { text: M.plural(usable.length, 'file') })), list));
  body.append(extras);
  for (const b of onPile()) list.append(h('li', { class: 'output' + (b.unreadable ? ' skip' : ''), 'data-uid': b.uid }, h('span', { class: 'nm', text: b.unreadable ? b.fileName : M.outputName(b, S.device === 'kobo') }), h('span', { class: 'sz', text: b.unreadable ? 'cannot be made' : '\u2026' }), h('span')));
  make.addEventListener('click', () => makeAll(make, progress, done));
  // sizes and the send plan, worked out a book at a time so the page stays responsive
  const outs = [];
  for (const b of usable) {
    await pause(0);
    if (token !== takeToken) return;
    const out = await makeOne(b, S.device);
    if (token !== takeToken) return;
    outs.push({ name: out.name, size: out.bytes.length });
    const row = list.querySelector(`[data-uid="${b.uid}"]`);
    if (row) { row.children[1].textContent = M.sizeText(out.bytes.length) + (out.pictures && out.pictures.after < out.pictures.before * 0.95 ? ` \u00b7 pictures ${M.sizeText(out.pictures.before)} \u2192 ${M.sizeText(out.pictures.after)}` : ''); row.children[2].replaceWith(h('button', { type: 'button', class: 'link-btn', 'aria-label': 'Save just ' + out.name, onclick: () => { download(out.name, out.bytes, 'application/epub+zip'); S.made.add(b.uid); renderPile(); toast(`Saved ${out.name}. ${M.DEVICES[S.device].steps[0]}`, 6000); }, text: 'Save' })); }
  }
  renderPlan(plan, outs);
  renderMail(mail, outs);
}
// the picture setting, with the largest picture of the open book before and after
function renderPictures() {
  const box = h('div', { class: 'pictures' });
  const group = h('div', { class: 'presets', role: 'radiogroup', 'aria-label': 'Pictures' });
  for (const [key, p] of Object.entries(M.PICTURE_PRESETS)) {
    const inp = h('input', { type: 'radio', name: 'pictures', value: key, checked: S.pictures === key });
    inp.addEventListener('change', () => { S.pictures = key; store('pictures', key); for (const b of S.books) { const i = b.issues.find((x) => x.code === 'huge-pictures'); if (i) i.fixed = key !== 'keep'; } renderTake(); renderErrata(); renderCounts(); });
    group.append(h('label', { class: 'preset' }, inp, h('b', { text: p.label }), h('span', { text: p.note })));
  }
  box.append(group);
  const b = book();
  const list = b && !b.unreadable ? M.pictureList(b).filter((p) => !(p.cover && (b.makeCover || b.ownCover))) : [];
  const cmp = h('div', { class: 'compare', 'aria-live': 'polite' });
  box.append(cmp);
  if (!list.length) { cmp.append(h('p', { class: 'whose', text: b ? `${b.meta.title || b.fileName} has no pictures of its own.` : '' })); return box; }
  const big = list[0];
  const r = b.resources[big.key];
  const plan = M.picturePlan(r, S.pictures, big.cover);
  const kind = (m) => m.replace('image/', '').replace('jpeg', 'JPEG').replace('png', 'PNG').replace('gif', 'GIF').replace('svg+xml', 'SVG').replace('webp', 'WebP');
  const side = (label, url, text) => h('figure', {}, h('div', { class: 'pic' }, url ? h('img', { src: url, alt: label + ': ' + (big.key.split('/').pop()) }) : null), h('figcaption', {}, h('b', { text: label }), ' ' + text));
  const total = list.reduce((s, p) => s + p.size, 0);
  cmp.append(h('p', { class: 'whose' }, `${M.plural(list.length, 'picture')} in `, h('b', { text: b.meta.title || b.fileName }), `, ${M.sizeText(total)} in all. The largest, before and after:`));
  const row = h('div', { class: 'pair' }, side('Before', blobUrl(b, big.key), `${big.width} \u00d7 ${big.height} ${kind(big.mime)}, ${M.sizeText(big.size)}`));
  cmp.append(row);
  if (!plan.convert) { row.append(h('p', { class: 'same', text: `Left as it is: ${plan.why}.` })); return box; }
  const slot = h('figure', {}, h('div', { class: 'pic' }), h('figcaption', { text: 'Working it out\u2026' }));
  row.append(slot);
  pictureFor(b, big.key, S.pictures).then((c) => {
    if (!c) { slot.replaceWith(h('p', { class: 'same', text: 'Left as it is: making it smaller would not save anything.' })); return; }
    const saved = Math.round((1 - c.bytes.length / big.size) * 100);
    slot.replaceWith(side('After', URL.createObjectURL(new Blob([c.bytes], { type: c.mime })), `${c.width} \u00d7 ${c.height} ${kind(c.mime)}, ${M.sizeText(c.bytes.length)}${saved > 0 ? `, ${saved}% smaller` : ''}`));
  });
  return box;
}
function renderMail(box, outs) {
  box.textContent = '';
  if (!outs.length) return;
  if (S.device === 'kindle') {
    const addr = h('input', { type: 'email', id: 'kindle-address', placeholder: 'yourname_abc123@kindle.com', value: recall('kindle-address', ''), autocomplete: 'off', spellcheck: 'false' });
    const go = h('button', { type: 'button', class: 'plain-btn', text: 'Make the email (.eml)' });
    go.addEventListener('click', () => {
      const v = addr.value.trim();
      if (!/^[^@\s]+@(free\.)?kindle\.(com|cn)$/i.test(v)) { toast('That does not look like a Send to Kindle address: it ends in @kindle.com. Find it on your Kindle under Settings, Your Account.'); addr.focus(); return; }
      store('kindle-address', v);
      kindleEmails(v);
    });
    box.append(h('div', { class: 'bind-row kindle-mail' },
      h('label', { class: 'field' }, 'Your Kindle’s email address (kept in this browser only)', addr), go,
      h('p', { class: 'whose', text: 'Or let your mail program send them: this makes an email with the books attached. Open it in Outlook, Thunderbird or Windows Mail and press Send (in Apple Mail: Message, Send Again), from an address you have approved for your Kindle. This page sends nothing itself.' })));
  }
}
function renderPlan(box, outs) {
  box.textContent = '';
  if (!outs.length) return;
  const p = M.sendPlan(outs, S.device);
  const total = outs.reduce((s, o) => s + o.size, 0);
  const panel = h('div', { class: 'send-plan' + (p.tooBig.length ? ' warn' : '') });
  if (S.device === 'kindle') {
    if (p.emails.length === 1 && !p.web.length && !p.tooBig.length) panel.append(h('p', {}, h('b', { text: `All ${M.plural(outs.length, 'book')} fit in one email to your Kindle address` }), ` (${M.sizeText(total)} of the 50 MB and ${outs.length} of the 25 files an email may carry).`));
    else {
      if (p.emails.length) panel.append(h('p', {}, h('b', { text: `Send them in ${M.plural(p.emails.length, 'email')}.` }), ' Each email to your Kindle address can carry 25 files and 50 MB in all: ' + p.emails.map((m, i) => `email ${i + 1} takes ${M.plural(m.files.length, 'book')} (${M.sizeText(m.bytes)})`).join('; ') + '.'));
      if (p.web.length) panel.append(h('p', { text: `${p.web.map((o) => o.name).join(', ')} ${p.web.length === 1 ? 'is' : 'are'} over 50 MB, too big for email: drag ${p.web.length === 1 ? 'it' : 'them'} onto the Send to Kindle web page, which takes files up to 200 MB.` }));
      if (p.tooBig.length) panel.append(h('p', { text: `${p.tooBig.map((o) => o.name).join(', ')} ${p.tooBig.length === 1 ? 'is' : 'are'} over 200 MB, more than Send to Kindle takes at all. Copy it over with a cable instead.` }));
    }
  } else panel.append(h('p', {}, h('b', { text: `${M.plural(outs.length, 'book')}, ${M.sizeText(total)} in all.` }), ' ' + p.steps[0]));
  box.append(panel);
}
function savePileNow() {
  const used = new Set(S.books.filter((b) => b.source).map((b) => b.source.file));
  const keep = [], remap = new Map();
  S.originals.forEach((o, i) => { if (used.has(i)) { remap.set(i, keep.length); keep.push(o); } });
  const books = S.books.map((b) => Object.assign(Object.create(Object.getPrototypeOf(b)), b, {
    source: b.source ? { file: remap.get(b.source.file), part: b.source.part } : null,
    boundFrom: b.boundUids ? b.boundUids.map((u) => S.books.findIndex((x) => x.uid === u)).filter((i) => i >= 0) : undefined,
  }));
  const bytes = M.savePile(books, keep, { device: S.device, when: new Date() });
  const name = `pocket-edition-pile-${new Date().toISOString().slice(0, 10)}.zip`;
  download(name, bytes, 'application/zip');
  toast(`Saved ${name} (${M.sizeText(bytes.length)}): your files and every change. Put it back on the pile to carry on.`, 6000);
}
async function kindleEmails(addr) {
  const usable = onPile().filter((b) => !b.unreadable);
  const outs = [];
  for (const b of usable) { const out = await makeOne(b, 'kindle'); outs.push({ name: out.name, size: out.bytes.length, bytes: out.bytes }); }
  const plan = M.sendPlan(outs, 'kindle');
  const emls = plan.emails.map((mail, k) => ({
    name: `to-kindle${plan.emails.length > 1 ? '-' + (k + 1) : ''}.eml`,
    data: M.emlDraft({ to: addr, subject: plan.emails.length > 1 ? `Books for my Kindle (${k + 1} of ${plan.emails.length})` : 'Books for my Kindle', text: `${M.plural(mail.files.length, 'book')} for my Kindle:\r\n` + mail.files.map((f) => '- ' + f.name).join('\r\n') + '\r\n', files: mail.files.map((f) => ({ name: f.name, bytes: f.bytes, mime: 'application/epub+zip' })), when: new Date() }),
  }));
  if (!emls.length) { toast('None of the books fits in an email; use the Send to Kindle web page instead.'); return; }
  if (emls.length === 1) download(emls[0].name, emls[0].data, 'message/rfc822');
  else download('to-kindle-emails.zip', M.writeZip(emls.map((e) => ({ name: e.name, data: e.data })), new Date()), 'application/zip');
  toast(`Made ${M.plural(emls.length, 'email')} to ${addr}. Open ${emls.length === 1 ? 'it' : 'each one'} in your mail program and press Send.`, 7000);
}
function fileBase(b) { return (b.meta.title || b.fileName.replace(/\.[^.]+$/, '')).replace(/[\\/:*?"<>|]+/g, ' ').trim().slice(0, 80) || 'book'; }
async function makeAll(btn, progress, done) {
  const usable = onPile().filter((b) => !b.unreadable);
  if (!usable.length) return;
  btn.disabled = true;
  const outs = [];
  for (let i = 0; i < usable.length; i++) {
    progress.textContent = `Making ${i + 1} of ${usable.length}: ${usable[i].meta.title}`;
    await pause(0);
    outs.push({ b: usable[i], out: await makeOne(usable[i], S.device) });
  }
  // read every finished book back to prove it opens cleanly
  let clean = 0;
  for (const { out } of outs) { const back = M.readEpub(out.bytes, out.name); if (!back.issues.some((x) => x.level === 'stop')) clean++; }
  let name, size;
  if (outs.length === 1) { name = outs[0].out.name; size = outs[0].out.bytes.length; download(name, outs[0].out.bytes, 'application/epub+zip'); }
  else {
    const zip = M.writeZip(outs.map((o) => ({ name: o.out.name, data: o.out.bytes, store: true })), new Date());
    name = S.device === 'kobo' ? 'pocket-edition-for-kobo.zip' : 'pocket-edition-books.zip'; size = zip.length;
    download(name, zip, 'application/zip');
  }
  for (const o of outs) S.made.add(o.b.uid);
  btn.disabled = false;
  progress.textContent = '';
  renderPile();
  const d = M.DEVICES[S.device];
  done.textContent = '';
  const box = h('div', { class: 'done' + (REDUCED ? '' : ' show') },
    h('h3', { text: `${say(outs.length)} ${outs.length === 1 ? 'e-book' : 'e-books'} made.` }),
    h('p', {}, `Saved as `, h('b', { text: name }), ` (${M.sizeText(size)}). Each one was read back after it was made: ${clean === outs.length ? 'every one opens cleanly' : `${clean} of ${outs.length} open cleanly`}.${outs.length > 1 ? ' Unzip it to get the separate books.' : ''}`),
    h('p', { text: `Next, for ${d.name}:` }),
    h('ol', {}, d.steps.map((s) => h('li', { text: s }))));
  done.append(box);
  box.setAttribute('tabindex', '-1');
  $('#toast').hidden = true;
  box.focus({ preventScroll: true });
  box.scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block: 'start' });
}

// ---------------------------------------------------------------- the contents line
function renderCounts() {
  const b = book();
  const ok = b && !b.unreadable;
  const mended = ok ? b.issues.filter((i) => i.level !== 'note' && i.fixed !== false).length : 0;
  const needs = ok ? b.issues.filter((i) => i.level !== 'note' && i.fixed === false).length : 0;
  $('#n-errata').textContent = !b ? '' : b.unreadable ? (b.locked ? 'locked' : 'cannot') : needs ? `${mended} mended \u00b7 ${needs} for you` : `${mended} mended`;
  $('#n-title').textContent = ok ? (b.meta.title && b.meta.authors.length ? '\u2713' : 'to do') : '';
  $('#n-chapters').textContent = ok ? String(b.chapters.length) : '';
  const usable = onPile().filter((x) => !x.unreadable).length;
  $('#n-take').textContent = `${usable} ${usable === 1 ? 'book' : 'books'}`;
}
function renderAll(opts) {
  opts = opts || {};
  renderStrip(); renderVerdict(); renderPile(opts); renderScreen(); renderErrata(); renderTitle(); renderChapters(); renderCounts(); renderTake();
}

// ---------------------------------------------------------------- wiring
function wire() {
  $('#file-input').addEventListener('change', (e) => { addFiles(e.target.files); e.target.value = ''; });
  $('#clear-samples').addEventListener('click', () => { S.books = []; S.samples = false; S.sel = 0; $('#clear-samples').hidden = true; renderAll(); $('#top').scrollIntoView(); $('#slot input').focus({ preventScroll: true }); toast('The samples are off the pile. Put your own files on it.'); });
  $('#prev').addEventListener('click', () => turn(-1));
  $('#next').addEventListener('click', () => turn(1));
  $('#smaller').addEventListener('click', () => { if (S.size > 0) { S.size--; store('size', S.size); S.page = 0; renderScreen(); } });
  $('#bigger').addEventListener('click', () => { if (S.size < SIZES.length - 1) { S.size++; store('size', S.size); S.page = 0; renderScreen(); } });
  $('#shape').addEventListener('change', (e) => { S.shape = e.target.value; store('shape', S.shape); S.page = 0; renderScreen(); });
  $('#screen').addEventListener('keydown', (e) => {
    if (['ArrowRight', 'PageDown', ' '].includes(e.key)) { e.preventDefault(); turn(1); }
    if (['ArrowLeft', 'PageUp'].includes(e.key)) { e.preventDefault(); turn(-1); }
  });
  // drop anywhere on the page
  let depth = 0;
  const veil = $('#dropveil');
  window.addEventListener('dragenter', (e) => { if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return; depth++; veil.classList.add('on'); $('#slot').classList.add('over'); });
  window.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) { veil.classList.remove('on'); $('#slot').classList.remove('over'); } });
  window.addEventListener('dragover', (e) => { e.preventDefault(); });
  window.addEventListener('drop', (e) => { e.preventDefault(); depth = 0; veil.classList.remove('on'); $('#slot').classList.remove('over'); if (e.dataTransfer && e.dataTransfer.files.length) addFiles(e.dataTransfer.files); });
  let resizeTimer = null;
  window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { S.page = Math.min(S.page, S.pages - 1); renderScreen(); }, 150); });
  // which part of the job is on screen
  if ('IntersectionObserver' in window) {
    const links = $$('#contents a');
    const io = new IntersectionObserver((entries) => {
      for (const en of entries) if (en.isIntersecting) links.forEach((a) => a.setAttribute('aria-current', String(a.dataset.sec === en.target.id)));
    }, { rootMargin: '-40% 0px -55% 0px' });
    $$('.leaf').forEach((s) => io.observe(s));
    if (!REDUCED) {
      const vh = window.innerHeight;
      const show = new IntersectionObserver((entries) => { for (const en of entries) if (en.isIntersecting) { en.target.classList.add('show'); en.target.classList.remove('pre'); show.unobserve(en.target); } }, { rootMargin: '0px 0px -12% 0px' });
      $$('.leaf').forEach((s) => { if (s.getBoundingClientRect().top > vh) { s.classList.add('pre'); show.observe(s); } });
    }
  }
}
async function start() {
  wire();
  const samples = (typeof SAMPLE_FILES !== 'undefined' ? SAMPLE_FILES : []).map((s) => ({ name: s.name, bytes: M.b64decode(s.b64) }));
  await addFiles(samples, { sample: true });
  S.sel = Math.max(0, S.books.findIndex((b) => b.fileName === 'kindle-said-no.epub'));
  S.chapter = firstTextChapter(book()); S.page = 0;
  renderAll({ fresh: REDUCED ? 0 : S.books.length });
}
start();
