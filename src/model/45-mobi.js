// ---------------------------------------------------------------- old Kindle and Palm books: .mobi, .prc, .pdb

function palmdocDecompress(src) {
  let out = new Uint8Array(Math.max(4096, src.length * 2));
  let o = 0, i = 0;
  const grow = (n) => { if (o + n > out.length) { const nn = new Uint8Array((o + n) * 2); nn.set(out.subarray(0, o)); out = nn; } };
  while (i < src.length) {
    const c = src[i++];
    if (c === 0 || (c >= 9 && c <= 0x7F)) { grow(1); out[o++] = c; }
    else if (c >= 1 && c <= 8) { grow(c); for (let k = 0; k < c && i < src.length; k++) out[o++] = src[i++]; }
    else if (c >= 0xC0) { grow(2); out[o++] = 0x20; out[o++] = c ^ 0x80; }
    else {
      if (i >= src.length) break;
      const m = ((c << 8) | src[i++]) & 0x3FFF;
      const dist = m >> 3, len = (m & 7) + 3;
      if (!dist || dist > o) continue;
      grow(len);
      for (let k = 0; k < len; k++) { out[o] = out[o - dist]; o++; }
    }
  }
  return out.subarray(0, o);
}
// the bytes Mobipocket hangs off the end of each text record
function trimTrailing(data, flags) {
  let end = data.length;
  let f = flags >> 1;
  while (f) {
    if (f & 1) {
      let num = 0;
      for (let k = Math.max(0, end - 4); k < end; k++) { const v = data[k]; if (v & 0x80) num = 0; num = (num << 7) | (v & 0x7F); }
      end -= Math.min(num, end);
    }
    f >>= 1;
  }
  if (flags & 1 && end > 0) end -= (data[end - 1] & 3) + 1;
  return data.subarray(0, Math.max(0, end));
}
const MOBI_LOCALES = { 9: 'en', 5: 'cs', 0x1b: 'sk', 7: 'de', 0xc: 'fr', 0xa: 'es', 0x10: 'it', 0x15: 'pl', 0x13: 'nl', 0x16: 'pt', 0x19: 'ru', 0xe: 'hu', 0x1d: 'sv', 6: 'da' };

function readMobi(bytes, fileName) {
  const ext = (fileName.match(/\.(\w+)$/) || [])[1] || 'mobi';
  const book = newBook(fileName, /azw3/i.test(ext) ? 'azw3' : /prc/i.test(ext) ? 'prc' : /pdb/i.test(ext) ? 'pdb' : 'mobi', bytes.length);
  if (bytes.length < 86) { book.unreadable = 'The file is too short to be a book.'; return book; }
  const type = latin1(bytes, 60, 68);
  const numRecs = u16be(bytes, 76);
  const offs = [];
  for (let i = 0; i < numRecs; i++) offs.push(u32be(bytes, 78 + 8 * i));
  const rec = (i) => (i < numRecs ? bytes.subarray(offs[i], i + 1 < numRecs ? offs[i + 1] : bytes.length) : new Uint8Array(0));
  const r0 = rec(0);
  const compression = u16be(r0, 0), textLength = u32be(r0, 4), textRecords = u16be(r0, 8), encryption = u16be(r0, 12);
  if (type === 'TEXtREAd') {
    const parts = [];
    for (let i = 1; i <= textRecords; i++) parts.push(compression === 2 ? palmdocDecompress(rec(i)) : rec(i));
    const tb = readText(concatBytes(parts).subarray(0, textLength || undefined), fileName.replace(/\.\w+$/, '.txt'));
    tb.format = 'pdb'; tb.fileName = fileName; tb.size = bytes.length;
    addIssue(tb, 'palmdoc', 'note', 'A Palm e-text', 'An early e-book format: plain text without chapters or styling. Chapters were found from the headings.');
    return tb;
  }
  if (type !== 'BOOKMOBI' || latin1(r0, 16, 20) !== 'MOBI') { book.unreadable = 'This is not a Mobipocket or Kindle book inside, whatever its name says.'; return book; }
  const headerLen = u32be(r0, 20), encoding = u32be(r0, 28), version = u32be(r0, 36);
  const firstImage = u32be(r0, 108);
  const exth = new Map();
  if (u32be(r0, 128) & 0x40) {
    const p = 16 + headerLen;
    if (latin1(r0, p, p + 4) === 'EXTH') {
      const count = u32be(r0, p + 8);
      let q = p + 12;
      for (let k = 0; k < count && q + 8 <= r0.length; k++) {
        const t = u32be(r0, q), len = u32be(r0, q + 4);
        if (len < 8) break;
        const data = r0.subarray(q + 8, q + len);
        if (!exth.has(t)) exth.set(t, []);
        exth.get(t).push(data);
        q += len;
      }
    }
  }
  const ex = (t) => (exth.has(t) ? decodeAs(exth.get(t)[0], encoding === 65001 ? 'utf-8' : 'windows-1252').replace(/\0+$/, '') : '');
  const exNum = (t) => (exth.has(t) && exth.get(t)[0].length >= 4 ? u32be(exth.get(t)[0], 0) : null);
  if (encryption !== 0 || exth.has(208) && encryption) {
    book.locked = 'Amazon';
    book.unreadable = 'This book is locked with Amazon\u2019s copy protection (DRM). Only a Kindle or the Kindle app registered to the account that bought it can open it. Pocket edition does not remove locks.';
    addIssue(book, 'locked', 'stop', 'Locked by the shop that sold it', book.unreadable, { fixed: false });
    return book;
  }
  if (compression === 17480) { book.unreadable = 'This file uses the Huffman compression Amazon keeps for its own dictionaries and magazines, which nothing outside Amazon\u2019s software reads. Send it to your Kindle as it is.'; return book; }
  const fullName = decodeAs(r0.subarray(u32be(r0, 84), u32be(r0, 84) + u32be(r0, 88)), encoding === 65001 ? 'utf-8' : 'windows-1252');
  const kf8Boundary = exNum(121);
  if (version >= 8 && !(kf8Boundary && kf8Boundary !== 0xFFFFFFFF) && typeof readKf8 === 'function') return readKf8(bytes, fileName, { rec, r0, exth, ex, exNum, encoding, numRecs, book });
  if (version >= 8 && !(kf8Boundary && kf8Boundary !== 0xFFFFFFFF)) { book.unreadable = 'This is a newer Kindle book (AZW3, also called KF8) with no copy of the text in the older format inside, and Pocket edition only reads the older one. The free program calibre converts AZW3 files to EPUB; open that here to mend and send it.'; return book; }
  const extraFlags = headerLen >= 0xE4 ? u16be(r0, 0xF2) : 0;
  const parts = [];
  for (let i = 1; i <= textRecords; i++) {
    const raw = trimTrailing(rec(i), extraFlags);
    parts.push(compression === 2 ? palmdocDecompress(raw) : raw);
  }
  let text = concatBytes(parts);
  if (textLength && text.length > textLength) text = text.subarray(0, textLength);
  // put a target at every byte position a link points to
  let s = latin1(text, 0, text.length);
  const targets = new Set();
  s.replace(/filepos\s*=\s*['"]?0*(\d+)/gi, (m, n) => { targets.add(+n); return m; });
  const sorted = Array.from(targets).filter((n) => n <= s.length).sort((a, b) => b - a);
  for (const target of sorted) {
    let pos = target;
    const lt = s.lastIndexOf('<', pos), gt = s.lastIndexOf('>', pos - 1);
    if (lt > gt) pos = lt;
    // a target on a page break belongs to the page after it
    const pb = /^\s*<mbp:pagebreak\s*\/?>/i.exec(s.slice(pos, pos + 40));
    if (pb) pos += pb[0].length;
    s = s.slice(0, pos) + '<a id="filepos' + target + '"></a>' + s.slice(pos);
  }
  // record the position change for targets moved to before a tag
  const fixed = Uint8Array.from(s, (c) => c.charCodeAt(0));
  const html = decodeAs(fixed, encoding === 65001 ? 'utf-8' : 'windows-1252');
  const imageKeys = new Map();
  const imageKey = (n) => {
    if (imageKeys.has(n)) return imageKeys.get(n);
    const data = rec(firstImage + n - 1);
    const kind = sniffImage(data);
    const key = kind ? 'mobi-image-' + String(n).padStart(4, '0') + '.' + kind.ext : null;
    if (key) book.resources[key] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height };
    imageKeys.set(n, key);
    return key;
  };
  // metadata
  book.meta.title = ex(503) || squash(fullName);
  for (const t of exth.get(100) || []) { const a = squash(decodeAs(t, encoding === 65001 ? 'utf-8' : 'windows-1252')); for (const n of splitAuthors(a)) book.meta.authors.push({ name: n, sort: authorSort(n) }); }
  book.meta.publisher = ex(101);
  book.meta.description = squash(textOf(parseMarkup(ex(103), { html: true }).root));
  if (ex(104)) book.meta.identifier = 'urn:isbn:' + ex(104).replace(/[^\dXx]/g, '');
  if (ex(105)) book.meta.subjects = ex(105).split(/;\s*/).filter(Boolean);
  book.meta.date = ex(106).slice(0, 10);
  book.meta.language = ex(524) || own(MOBI_LOCALES, u32be(r0, 92) & 0xFF) || '';
  const coverIdx = exNum(201);
  if (coverIdx !== null && coverIdx !== 0xFFFFFFFF) book.cover = imageKey(coverIdx + 1);
  // split at page breaks, as the Kindle did
  const segments = html.replace(/^[\s\S]*?<body[^>]*>/i, '').replace(/<\/body>[\s\S]*$/i, '').split(/<mbp:pagebreak\s*\/?>/i);
  const tocLinks = [];
  const carry = [];
  const ctx = {
    keepClass: false,
    src: (s, a) => { const n = parseInt((a && (a.recindex || a.hirecindex || a.lorecindex)) || s, 10); return n ? imageKey(n) : null; },
    href: (h) => (/^(https?:|mailto:)/i.test(h) ? h : h.startsWith('#') ? h : null),
  };
  segments.forEach((seg, i) => {
    const root = parseMarkup(seg, { html: true }).root;
    for (const a of findAll(root, (x) => x.n === 'a' && x.a.filepos)) tocLinks.push({ text: squash(textOf(a)), target: 'filepos' + parseInt(a.a.filepos, 10) });
    const nodes = sanitizeNodes(root.c, ctx);
    if (!hasContent(nodes)) {
      // an empty page that only carries link targets: keep the targets with the next page
      const ids = findAll(el('#', {}, nodes), (x) => x.a && x.a.id);
      if (ids.length) carry.push(...ids.map((x) => el('a', { id: x.a.id })));
      return;
    }
    if (carry.length) { nodes.unshift(...carry); carry.length = 0; }
    const title = chapterTitleFrom(nodes);
    const prev = book.chapters[book.chapters.length - 1];
    if (!title && prev && countWords(nodesText(nodes)) < 25 && !findIn(nodes, (x) => x.n === 'img')) { prev.nodes.push(...nodes); prev._words = undefined; return; }
    book.chapters.push(makeChapter(title, nodes, { key: 'mobi' + i }));
  });
  // titles for chapters without a heading, from the book's own contents page
  for (const l of tocLinks) {
    const ch = book.chapters.find((c) => findIn(c.nodes, (x) => x.a && x.a.id === l.target));
    if (ch && !ch.title && l.text) ch.title = l.text;
  }
  // the opening page that only shows the cover
  if (book.cover && book.chapters.length && isCoverOnly(book.chapters[0], book.cover)) book.chapters.shift();
  addIssue(book, 'mobi-old', 'note', 'An old Kindle format', 'Send to Kindle\u2019s list of accepted files no longer includes .mobi, and Kobo, Apple Books and most other readers never opened it. The text, pictures, links and details are carried over into an EPUB.');
  if (exth.has(121)) addIssue(book, 'mobi-joint', 'note', 'Two copies of the book inside', 'Newer Kindle files carry an old and a new copy of the text. The old copy was read; it holds the same words.');
  const hadCover = !!book.cover;
  finishPlain(book, false);
  if (hadCover) book.issues = book.issues.filter((x) => x.code !== 'no-cover');
  return book;
}
