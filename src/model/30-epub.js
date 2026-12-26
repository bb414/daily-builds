// ---------------------------------------------------------------- paths inside a book

function safeDecode(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }
function dirOf(p) { const k = p.lastIndexOf('/'); return k < 0 ? '' : p.slice(0, k + 1); }
function joinPath(base, rel) {
  rel = safeDecode(String(rel || '').split('#')[0].split('?')[0]).replace(/\\/g, '/');
  if (/^[a-z][a-z0-9+.-]*:/i.test(rel)) return null;
  const parts = (rel.startsWith('/') ? rel.slice(1) : base + rel).split('/');
  const out = [];
  for (const p of parts) { if (p === '..') out.pop(); else if (p !== '.' && p !== '') out.push(p); }
  return out.join('/');
}
function fragmentOf(href) { const k = String(href).indexOf('#'); return k < 0 ? '' : safeDecode(String(href).slice(k + 1)); }

const FONT_OBFUSCATION = new Set(['http://www.idpf.org/2008/embedding', 'http://ns.adobe.com/pdf/enc#RC']);

// ---------------------------------------------------------------- reading an EPUB, noting everything a reader would choke on

function readEpub(bytes, fileName, zipIn) {
  const book = newBook(fileName, 'epub', bytes.length);
  book.keepLook = true;
  const zip = zipIn || readZip(bytes);
  if (!zip.entries.length) { book.unreadable = 'There is nothing inside that can be read: it is not a zip file, which every EPUB is underneath.'; return book; }
  // a map of every file inside, by its tidied path, and a case-blind one for books made on Windows
  const files = new Map(), lower = new Map();
  let backslashes = 0, dupes = 0, lost = [];
  for (const e of zip.entries) {
    let name = e.name;
    if (name.includes('\\')) { backslashes++; name = name.replace(/\\/g, '/'); }
    name = name.replace(/^\/+/, '');
    if (name.endsWith('/')) continue;
    if (files.has(name)) { dupes++; continue; }
    files.set(name, e);
    lower.set(name.toLowerCase(), name);
  }
  const read = (path) => {
    const e = files.get(path);
    if (!e) return null;
    const r = e.read();
    if (!r.complete) lost.push(path);
    return r.complete || r.data.length ? r.data : null;
  };
  const caseFixes = [];
  const resolve = (path) => {
    if (path === null || path === undefined) return null;
    if (files.has(path)) return path;
    const alt = lower.get(path.toLowerCase());
    if (alt) { caseFixes.push(path); return alt; }
    return null;
  };
  if (zip.damaged) addIssue(book, 'cut-short', 'stop', 'The file stops part way through', 'The download or copy was interrupted before the end, so the list of contents a zip keeps at its end is missing. Everything that survived was read from the front of the file.');
  if (backslashes) addIssue(book, 'backslashes', 'stop', 'Folder names written the Windows way', `${plural(backslashes, 'file')} inside ${backslashes === 1 ? 'uses backslashes in its path' : 'use backslashes in their paths'}, which readers on phones, Macs and Kindles cannot follow. Rewritten with forward slashes.`);
  if (dupes) addIssue(book, 'duplicates', 'stop', 'The same file twice', `${plural(dupes, 'file')} ${dupes === 1 ? 'appears' : 'appear'} twice inside the zip. The first copy of each was kept.`);
  // the mimetype file
  const first = zip.entries[0];
  const mt = files.get('mimetype');
  if (!mt) addIssue(book, 'mimetype', 'stop', 'The label that says "this is an EPUB" is missing', 'Every EPUB starts with a small file called mimetype. Without it, Apple Books, Kobo and Send to Kindle refuse the book. A new one is written first.');
  else {
    const txt = decodeAs(mt.read().data, 'utf-8').trim();
    const why = [];
    if (first !== mt && first.name !== 'mimetype') why.push('it is not the first file in the zip');
    if (mt.method !== 0) why.push('it is compressed');
    if (txt !== 'application/epub+zip') why.push(`it says "${txt.slice(0, 40)}" instead of application/epub+zip`);
    if (why.length) addIssue(book, 'mimetype', 'stop', 'The "this is an EPUB" label is in the wrong place', `The mimetype file has to come first and be stored uncompressed, so a reader can recognise the book from its first bytes. Here ${why.join(' and ')}. It is rewritten properly.`);
  }
  // locked books: DRM is not ours to remove
  const encXml = read('META-INF/encryption.xml');
  const droppedFonts = new Set();
  if (files.has('META-INF/rights.xml') || files.has('META-INF/sinf.xml') || files.has('rights.xml')) {
    book.locked = files.has('META-INF/sinf.xml') ? 'Apple Books' : 'Adobe Digital Editions (the lock most shops and libraries use)';
  }
  if (encXml) {
    const enc = parseMarkup(decodeAs(encXml, 'utf-8')).root;
    for (const ed of allByName(enc, 'encrypteddata')) {
      const alg = attr(byName(ed, 'encryptionmethod'), 'Algorithm') || '';
      const ref = attr(byName(ed, 'cipherreference'), 'URI') || '';
      if (FONT_OBFUSCATION.has(alg)) droppedFonts.add(safeDecode(ref));
      else if (!book.locked) book.locked = /adobe|adept/i.test(decodeAs(encXml, 'utf-8')) ? 'Adobe Digital Editions' : 'the shop that sold it';
    }
  }
  if (book.locked) {
    book.unreadable = `This book is locked with copy protection (DRM) by ${book.locked}. Its words are scrambled and only the shop's or library's own app can unscramble them. Pocket edition does not remove locks: read it in that app, or ask the seller for a DRM-free copy.`;
    addIssue(book, 'locked', 'stop', 'Locked by the shop that sold it', book.unreadable, { fixed: false });
    return book;
  }
  // container.xml points at the package file
  let opfPath = null;
  const containerBytes = read('META-INF/container.xml');
  if (containerBytes) {
    const c = parseMarkup(decodeAs(containerBytes, 'utf-8')).root;
    const rf = byName(c, 'rootfile');
    opfPath = rf ? resolve(joinPath('', attr(rf, 'full-path') || '')) : null;
  }
  if (!opfPath) {
    const found = Array.from(files.keys()).find((n) => /\.opf$/i.test(n));
    if (found) { opfPath = found; addIssue(book, 'container', 'stop', 'The pointer to the book\u2019s contents list is missing or wrong', `META-INF/container.xml ${containerBytes ? 'points at a file that is not there' : 'is missing'}. The contents list was found at ${found} and a correct pointer is written.`); }
  }
  if (!opfPath) {
    // no package at all: read whatever chapters are there, in name order
    return rescueLoose(book, files, read, zip);
  }
  const opfDir = dirOf(opfPath);
  const opfBytes = read(opfPath);
  const opfText = decodeUnknown(opfBytes || new Uint8Array(0)).text;
  const opf = parseMarkup(opfText).root;
  const pkg = byName(opf, 'package') || opf;
  const version = attr(pkg, 'version') || '2.0';
  book.epubVersion = version;
  const metaEl = byName(pkg, 'metadata') || el('metadata');
  readOpfMetadata(book, metaEl, pkg);
  // manifest
  const manifest = new Map();
  const wrongTypes = [], missing = [];
  for (const it of allByName(byName(pkg, 'manifest') || el('m'), 'item')) {
    const id = attr(it, 'id');
    const href = attr(it, 'href') || '';
    const path = joinPath(opfDir, href);
    const real = resolve(path);
    const item = { id, href, path: real || path, exists: !!real, type: (attr(it, 'media-type') || '').toLowerCase(), props: attr(it, 'properties') || '' };
    if (!real && path) missing.push(item);
    manifest.set(id, item);
  }
  // pictures, checked against what they really are
  const usedImages = new Set();
  const addImage = (path) => {
    if (book.resources[path]) return path;
    const data = read(path);
    if (!data) return null;
    const kind = sniffImage(data);
    if (!kind) return null;
    book.resources[path] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height };
    return path;
  };
  for (const item of manifest.values()) {
    if (!item.exists) continue;
    const isImg = /^image\//.test(item.type) || /\.(jpe?g|png|gif|webp|svg|bmp|tiff?)$/i.test(item.path);
    if (isImg && !/svg/.test(item.type)) {
      const got = addImage(item.path);
      if (got && book.resources[got].mime !== item.type) wrongTypes.push(`${item.href} is labelled ${item.type || 'nothing'} but is really ${book.resources[got].mime}`);
    }
    if (/\.x?html?$/i.test(item.path) && item.type !== 'application/xhtml+xml') wrongTypes.push(`${item.href} is labelled ${item.type || 'nothing'} instead of application/xhtml+xml`);
  }
  if (wrongTypes.length) addIssue(book, 'media-types', 'stop', 'Files labelled as the wrong kind', `Apple Books and Kobo go by the label, so a picture labelled as the wrong type does not show and a chapter labelled text/html can stop the book opening. ${wrongTypes.join('; ')}. Every label is now written from what the file really is.`, { list: wrongTypes });
  // the cover
  let coverPath = null, coverHow = '';
  const coverMeta = findAll(metaEl, (x) => local(x.n) === 'meta' && attr(x, 'name') === 'cover')[0];
  if (coverMeta) { const it = manifest.get(attr(coverMeta, 'content')) || Array.from(manifest.values()).find((m) => m.href === attr(coverMeta, 'content')); if (it && it.exists) { coverPath = addImage(it.path); coverHow = 'declared'; } }
  if (!coverPath) { const it = Array.from(manifest.values()).find((m) => /\bcover-image\b/.test(m.props)); if (it && it.exists) { coverPath = addImage(it.path); coverHow = 'declared'; } }
  const guideCover = findAll(pkg, (x) => local(x.n) === 'reference' && /cover/i.test(attr(x, 'type') || ''))[0];
  if (!coverPath) {
    const it = Array.from(manifest.values()).find((m) => m.exists && /^image\//.test(m.type || 'image/') && /cover/i.test(m.id + ' ' + m.href) && book.resources[m.path]);
    if (it) { coverPath = it.path; coverHow = 'found'; }
  }
  // the reading order
  const spineEl = byName(pkg, 'spine') || el('spine');
  if ((attr(spineEl, 'page-progression-direction') || '') === 'rtl') book.rtl = true;
  const spine = [];
  const spineMissing = [];
  for (const ir of allByName(spineEl, 'itemref')) {
    const it = manifest.get(attr(ir, 'idref'));
    if (!it) { spineMissing.push(attr(ir, 'idref') + ' (not in the list of files)'); continue; }
    if (!it.exists) { spineMissing.push(it.href); continue; }
    spine.push(it);
  }
  if (!spine.length) {
    // some broken books have chapters but no reading order: take the listed pages in order
    for (const it of manifest.values()) if (it.exists && /\.x?html?$/i.test(it.path) && !/\bnav\b/.test(it.props)) spine.push(it);
    if (spine.length) addIssue(book, 'no-spine', 'stop', 'No reading order', 'The book never says which page comes after which. Its pages were put in the order they are listed.');
  }
  if (spineMissing.length) addIssue(book, 'missing-chapter', 'shows', `${plural(spineMissing.length, 'page')} listed but not in the file`, `The reading order names ${spineMissing.join(', ')}, which is not inside the EPUB. Send to Kindle and Kobo stop on a missing page; it has been left out of the reading order so the rest of the book opens. Whatever was on it is lost, so check the original if it mattered.`, { fixed: true, list: spineMissing });
  const otherMissing = missing.filter((m) => !spine.includes(m) && !spineMissing.includes(m.href) && /^image|css/.test(m.type || 'image'));
  // chapters
  const stats = { named: new Map(), unknown: new Map(), unclosed: 0, voidOpen: 0, strayEnd: 0, encodings: new Set(), notes: new Map(), cssRemoved: new Set(), dropped: 0, hidden: 0 };
  const chapterPaths = new Set(spine.map((s) => s.path));
  const cssPaths = [];
  const missingPics = new Set();
  for (const it of spine) {
    const raw = read(it.path);
    if (!raw) continue;
    const head = latin1(raw, 0, Math.min(raw.length, 300));
    const declared = (head.match(/encoding\s*=\s*["']([^"']+)/i) || head.match(/charset\s*=\s*["']?([\w-]+)/i) || [])[1];
    const dec = decodeUnknown(raw, declared && !/utf-?8/i.test(declared) ? declared : null);
    if (dec.encoding !== 'utf-8') stats.encodings.add(dec.encoding);
    const parsed = parseMarkup(dec.text, { xhtml: true });
    for (const [k, v] of parsed.issues.named) stats.named.set(k, (stats.named.get(k) || 0) + v);
    for (const [k, v] of parsed.issues.unknown) stats.unknown.set(k, (stats.unknown.get(k) || 0) + v);
    stats.unclosed += parsed.issues.unclosed; stats.voidOpen += parsed.issues.voidOpen; stats.strayEnd += parsed.issues.strayEnd;
    const root = parsed.root;
    const chDir = dirOf(it.path);
    for (const lk of findAll(root, (x) => local(x.n) === 'link' && /stylesheet/i.test(attr(x, 'rel') || ''))) {
      const p = resolve(joinPath(chDir, attr(lk, 'href')));
      if (p && !cssPaths.includes(p)) cssPaths.push(p);
    }
    for (const st of findAll(root, (x) => local(x.n) === 'style')) book.styles.push({ from: it.href, css: st.c.map((k) => (k.t === 3 ? k.v : '')).join('') });
    const body = byName(root, 'body') || root;
    const ctx = {
      keepClass: true, notes: stats.notes,
      src: (s) => {
        const p = resolve(joinPath(chDir, s));
        if (!p) { if (!/^(https?:|data:)/i.test(s)) missingPics.add(joinPath(chDir, s)); else missingPics.add(s); return null; }
        const got = addImage(p);
        if (got) usedImages.add(got);
        return got;
      },
      href: (h) => {
        if (/^(https?:|mailto:)/i.test(h)) return h;
        if (/^[a-z]+:/i.test(h)) return null;
        if (h.startsWith('#')) return h;
        const p = resolve(joinPath(chDir, h));
        if (!p || !chapterPaths.has(p)) return null;
        const frag = fragmentOf(h);
        return '@' + p + (frag ? '#' + frag : '');
      },
    };
    const nodes = sanitizeNodes(body.c, ctx);
    const title = chapterTitleFrom(nodes) || squash(textOf(byName(root, 'title')));
    if (!hasContent(nodes)) { stats.dropped++; continue; }
    book.chapters.push(makeChapter(title, nodes, { key: it.path, href: it.href }));
  }
  // stylesheets
  for (const p of cssPaths) {
    const data = read(p);
    if (!data) continue;
    book.styles.push({ from: p, css: decodeUnknown(data).text });
  }
  for (const s of book.styles) { const c = cleanCss(s.css); s.clean = c.css; c.removed.forEach((r) => stats.cssRemoved.add(r)); }
  // issues found inside the pages
  if (stats.named.size) {
    const list = Array.from(stats.named.entries()).map(([k, v]) => `&${k}; \u00d7${v}`).join(', ');
    addIssue(book, 'entities', 'stop', 'Web-page codes that EPUB readers do not know', `The pages use names such as &nbsp; and &rsquo; for characters. Browsers know them, but an EPUB page is strict XML: Apple Books shows an error page and Send to Kindle can refuse the book. Found ${list}. Each is now the character itself.`);
  }
  if (stats.unclosed + stats.voidOpen + stats.strayEnd > 0) {
    const parts = [];
    if (stats.voidOpen) parts.push(`${plural(stats.voidOpen, 'line break or picture', 'line breaks or pictures')} written the web-page way`);
    if (stats.unclosed) parts.push(`${stats.unclosed} left open`);
    if (stats.strayEnd) parts.push(`${plural(stats.strayEnd, 'stray closing tag')}`);
    addIssue(book, 'malformed', 'stop', 'Pages with tags left open', `${plural(stats.unclosed + stats.voidOpen + stats.strayEnd, 'tag')} ${stats.unclosed + stats.voidOpen + stats.strayEnd === 1 ? 'was' : 'were'} not closed properly (${parts.join(', ')}). Strict readers stop at the first one. Every page is rebuilt as well-formed XHTML.`);
  }
  if (stats.unknown.size) addIssue(book, 'unknown-entities', 'note', 'Codes nobody knows', `${Array.from(stats.unknown.keys()).map((k) => '&' + k + ';').join(', ')} are not real character names, so they are kept as plain text.`);
  if (stats.encodings.size) addIssue(book, 'encoding', 'stop', 'Pages not saved as UTF-8', `Some pages were saved as ${Array.from(stats.encodings).join(', ')}. EPUB requires UTF-8, and readers that assume it show accented letters as junk. Converted to UTF-8.`);
  if (stats.cssRemoved.size) addIssue(book, 'css', 'tidy', 'Styles that override your reader\u2019s settings', `The book\u2019s stylesheet sets ${Array.from(stats.cssRemoved).join(', ')}, which stop your own text size, font and margins from working. Those rules are taken out; italics, centred lines, indents and the rest of the look are kept.`);
  if (stats.notes.get('script')) addIssue(book, 'scripts', 'tidy', 'Scripts inside the pages', `${plural(stats.notes.get('script'), 'script')} taken out. E-readers do not run them and some refuse a book that has them.`);
  for (const m of otherMissing) if (/^image/.test(m.type)) missingPics.add(m.path);
  if (missingPics.size) addIssue(book, 'missing-pictures', 'shows', 'Pictures that are not in the file', `${plural(missingPics.size, 'picture')} ${are(missingPics.size)} named in the pages but missing from the EPUB, so readers show an empty box or a broken-picture icon. They are taken out of the pages.`);
  if (stats.notes.get('media')) addIssue(book, 'media', 'tidy', 'Video, sound or embedded pages', `${plural(stats.notes.get('media'), 'item')} taken out: e-ink readers cannot play them.`);
  if (stats.notes.get('hidden')) addIssue(book, 'hidden-text', 'note', 'Hidden text', `${plural(stats.notes.get('hidden'), 'block')} of text set to be invisible ${were(stats.notes.get('hidden'))} left out.`);
  if (stats.dropped) addIssue(book, 'blank-pages', 'note', 'Blank pages', `${plural(stats.dropped, 'page')} with nothing on ${stats.dropped === 1 ? 'it was' : 'them were'} left out.`);
  if (caseFixes.length) addIssue(book, 'case', 'stop', 'File names that differ only in capital letters', `The book asks for ${Array.from(new Set(caseFixes)).slice(0, 4).join(', ')}, but the file is spelt with different capitals. Windows does not mind; phones, Macs and Kindles cannot find it. The names now match.`);
  if (lost.length) {
    const kept = Array.from(new Set(lost)).filter((p) => book.chapters.some((c) => c.key === p));
    const gone = Array.from(new Set(lost)).filter((p) => !kept.includes(p));
    addIssue(book, 'rescued', 'stop', 'Some pages only partly survived', [kept.length ? `${kept.join(', ')} ${were(kept.length)} cut off part way; the part that survived is kept and the rest is lost.` : '', gone.length ? `Nothing of ${gone.join(', ')} could be read.` : ''].filter(Boolean).join(' '));
  }
  if (droppedFonts.size) addIssue(book, 'obfuscated-fonts', 'note', 'Scrambled typefaces', `${plural(droppedFonts.size, 'embedded typeface')} ${were(droppedFonts.size)} scrambled for copy protection and are left out; your reader\u2019s own fonts are used.`);
  // cover: a page that only shows the cover picture is replaced by a proper cover page later
  if (coverPath) {
    if (coverHow === 'found') addIssue(book, 'cover-undeclared', 'shows', 'The cover is not marked as the cover', `The picture ${coverPath.split('/').pop()} is clearly the cover, but the book never says so, so Kindles and Kobos show a grey placeholder in your library. It is now declared in both the old and new ways.`);
    const ci = book.chapters.findIndex((ch, i) => i < 2 && isCoverOnly(ch, coverPath));
    if (ci >= 0) book.chapters.splice(ci, 1);
  } else if (guideCover) {
    // a cover page with an image that was not listed: use its first picture
    const it = resolve(joinPath(opfDir, attr(guideCover, 'href')));
    if (it) { const first = book.chapters.find((ch) => ch.key === it); const img = first && findIn(first.nodes, (x) => x.n === 'img'); if (img) { coverPath = img.a.src; book.chapters.splice(book.chapters.indexOf(first), 1); } }
  }
  book.cover = coverPath;
  if (!coverPath) addIssue(book, 'no-cover', 'shows', 'No cover', 'Your library will show a grey placeholder. A plain cover with the title and author can be made on the Title page.', { fixed: false });
  // the fixed-layout case
  if (findAll(metaEl, (x) => local(x.n) === 'meta' && (attr(x, 'property') === 'rendition:layout') && /pre-paginated/.test(textOf(x))).length) {
    book.fixedLayout = true;
    addIssue(book, 'fixed-layout', 'note', 'A fixed-layout book', 'Every page is laid out like a picture (comics, children\u2019s books, cookbooks). Its text cannot reflow to your text size on any device; it is kept as it was designed.');
  }
  // contents
  readEpubToc(book, pkg, manifest, read, resolve, opfDir);
  readEpubFinish(book, opfText);
  return book;
}
function isCoverOnly(ch, coverPath) {
  const imgs = [];
  for (const n of ch.nodes) walk(n, (x) => { if (x.t === 1 && x.n === 'img') imgs.push(x); });
  return imgs.length === 1 && imgs[0].a.src === coverPath && countWords(nodesText(ch.nodes)) < 8;
}
function rescueLoose(book, files, read, zip) {
  const pages = Array.from(files.keys()).filter((n) => /\.x?html?$/i.test(n)).sort();
  for (const p of pages) {
    const dec = decodeUnknown(read(p) || new Uint8Array(0));
    const body = byName(parseMarkup(dec.text, { xhtml: true }).root, 'body');
    if (!body) continue;
    const nodes = sanitizeNodes(body.c, { keepClass: false, src: () => null, href: (h) => (/^https?:/.test(h) ? h : null) });
    if (hasContent(nodes)) book.chapters.push(makeChapter(chapterTitleFrom(nodes), nodes, { key: p }));
  }
  if (!book.chapters.length) { book.unreadable = 'This file is too damaged to rescue: it has no list of contents and no pages that could be read. If you downloaded it, download it again; if someone sent it, ask them for a fresh copy.'; return book; }
  addIssue(book, 'no-package', 'stop', 'No contents list at all', `The book\u2019s package file is missing, so nothing says what is in it or in what order. ${plural(book.chapters.length, 'page')} were found and put in name order.`);
  readEpubFinish(book, '');
  return book;
}

function readOpfMetadata(book, metaEl, pkg) {
  const dc = (name) => findAll(metaEl, (x) => local(x.n) === name);
  const refines = new Map();
  for (const m of findAll(metaEl, (x) => local(x.n) === 'meta' && attr(x, 'refines'))) {
    const id = String(attr(m, 'refines')).replace(/^#/, '');
    if (!refines.has(id)) refines.set(id, []);
    refines.get(id).push({ prop: attr(m, 'property'), value: squash(textOf(m)) });
  }
  const ref = (elx, prop) => { const id = attr(elx, 'id'); const r = id && refines.get(id); const hit = r && r.find((x) => x.prop === prop); return hit ? hit.value : null; };
  const titles = dc('title');
  const main = titles.find((t) => ref(t, 'title-type') === 'main') || titles[0];
  book.meta.title = main ? squash(textOf(main)) : '';
  for (const c of dc('creator')) {
    const role = attr(c, 'opf:role') || attr(c, 'role') || ref(c, 'role');
    if (role && !/^aut$/i.test(role)) continue;
    const name = squash(textOf(c));
    if (!name || /^(unknown|anonymous)$/i.test(name)) continue;
    book.meta.authors.push({ name, sort: attr(c, 'opf:file-as') || attr(c, 'file-as') || ref(c, 'file-as') || authorSort(name) });
  }
  const lang = dc('language')[0];
  book.meta.language = lang ? squash(textOf(lang)) : '';
  const uid = attr(pkg, 'unique-identifier');
  const ids = dc('identifier');
  const idEl = ids.find((x) => attr(x, 'id') === uid) || ids[0];
  book.meta.identifier = idEl ? squash(textOf(idEl)) : '';
  book.meta.uidMismatch = !!(uid && ids.length && !ids.some((x) => attr(x, 'id') === uid));
  const pub = dc('publisher')[0]; if (pub) book.meta.publisher = squash(textOf(pub));
  const date = dc('date')[0]; if (date) book.meta.date = squash(textOf(date)).slice(0, 10);
  const desc = dc('description')[0]; if (desc) book.meta.description = squash(textOf(parseMarkup(textOf(desc), { html: true }).root));
  book.meta.subjects = dc('subject').map((s) => squash(textOf(s))).filter(Boolean);
  const rights = dc('rights')[0]; if (rights) book.meta.rights = squash(textOf(rights));
  for (const m of findAll(metaEl, (x) => local(x.n) === 'meta')) {
    const name = attr(m, 'name'), prop = attr(m, 'property');
    if (name === 'calibre:series') book.meta.series = attr(m, 'content') || '';
    if (name === 'calibre:series_index') book.meta.seriesIndex = String(parseFloat(attr(m, 'content')) || '').replace(/\.0$/, '');
    if (prop === 'belongs-to-collection' && !book.meta.series) {
      book.meta.series = squash(textOf(m));
      const r = refines.get(attr(m, 'id')) || [];
      const pos = r.find((x) => x.prop === 'group-position');
      if (pos) book.meta.seriesIndex = pos.value;
    }
  }
}

function readEpubToc(book, pkg, manifest, read, resolve, opfDir) {
  const byKey = new Map();
  book.chapters.forEach((ch, i) => { if (!byKey.has(ch.key)) byKey.set(ch.key, i); });
  const entries = [];
  let broken = 0;
  const add = (label, href, base, level) => {
    const p = resolve(joinPath(base, href));
    const i = p !== null ? byKey.get(p) : undefined;
    if (i === undefined) { broken++; return; }
    const frag = fragmentOf(href);
    let anchor = null;
    if (frag) {
      const hit = findIn(book.chapters[i].nodes, (x) => x.a && x.a.id === frag);
      if (hit) anchor = frag; else broken++;
    }
    entries.push({ title: squash(label) || book.chapters[i].title, ch: i, anchor, level });
  };
  const navItem = Array.from(manifest.values()).find((m) => /\bnav\b/.test(m.props) && m.exists);
  let source = '';
  if (navItem) {
    const doc = parseMarkup(decodeUnknown(read(navItem.path) || new Uint8Array(0)).text, { xhtml: true }).root;
    const nav = findAll(doc, (x) => local(x.n) === 'nav').find((n) => /toc/.test(attr(n, 'epub:type') || attr(n, 'type') || 'toc'));
    if (nav) {
      const ol = byName(nav, 'ol');
      const visit = (list, level) => { for (const li of kids(list, 'li')) { const a = kid(li, 'a') || byName(li, 'a'); if (a && attr(a, 'href')) add(textOf(a), attr(a, 'href'), dirOf(navItem.path), level); const sub = kid(li, 'ol'); if (sub) visit(sub, level + 1); } };
      if (ol) { visit(ol, 1); source = 'nav'; }
    }
    // the nav page is not a chapter
    const ni = book.chapters.findIndex((c) => c.key === navItem.path);
    if (ni >= 0 && !source) { /* keep it */ } else if (ni >= 0) { book.chapters.splice(ni, 1); return readEpubToc(book, pkg, manifest, read, resolve, opfDir); }
  }
  if (!entries.length) {
    const spineEl = byName(pkg, 'spine');
    const ncxId = spineEl && attr(spineEl, 'toc');
    const ncxItem = (ncxId && manifest.get(ncxId)) || Array.from(manifest.values()).find((m) => m.type === 'application/x-dtbncx+xml');
    if (ncxItem && ncxItem.exists) {
      const doc = parseMarkup(decodeUnknown(read(ncxItem.path) || new Uint8Array(0)).text).root;
      const navMap = byName(doc, 'navmap');
      const visit = (node, level) => { for (const np of kids(node, 'navpoint')) { const lab = byName(np, 'text'); const con = kid(np, 'content'); if (con) add(textOf(lab), attr(con, 'src'), dirOf(ncxItem.path), level); visit(np, level + 1); } };
      if (navMap) { visit(navMap, 1); source = 'ncx'; }
    }
  }
  if (entries.length) {
    book.toc = entries;
    // chapter titles from the contents when a page has no heading of its own
    for (const e of entries) if (e.level === 1 && !e.anchor && e.title) book.chapters[e.ch].title = e.title;
    if (broken) addIssue(book, 'toc-broken', 'shows', 'Contents entries that lead nowhere', `${plural(broken, 'entry', 'entries')} in the contents ${broken === 1 ? 'points' : 'point'} at pages or places that do not exist, so tapping them does nothing or shows an error. They now go to the start of the nearest chapter or are taken out.`);
    if (source === 'ncx' && book.epubVersion && book.epubVersion.startsWith('3')) addIssue(book, 'no-nav', 'note', 'Only the old kind of contents', 'An EPUB 3 should have a contents page as well as the older NCX file. Both are written.');
  } else {
    book.toc = null;
    addIssue(book, 'no-contents', 'shows', 'No contents', 'The book has no table of contents, so the Go to menu on a reader is empty and you cannot jump to a chapter. One is made from the chapter headings.');
  }
}

function readEpubFinish(book, opfText) {
  const text = book.chapters.slice(0, 6).map((c) => nodesText(c.nodes)).join(' ');
  const guess = guessLanguage(text);
  // the language
  const lang = book.meta.language;
  if (!lang || !/^[a-z]{2,3}(-[A-Za-z0-9]{1,8})*$/i.test(lang) || /^(und|mul|xx)$/i.test(lang)) {
    const named = Object.entries(LANG_NAMES).find(([, v]) => v.toLowerCase() === String(lang).toLowerCase());
    book.meta.language = named ? named[0] : guess ? guess.code : 'en';
    addIssue(book, 'no-language', 'stop', lang ? `The language is written as "${lang}"` : 'No language given', `Send to Kindle needs to know the language to choose a dictionary and hyphenation, and some readers refuse a book without one. ${guess ? 'The words are ' + own(LANG_NAMES, guess.code) + ', so it is set to ' + book.meta.language + '.' : 'It is set to ' + book.meta.language + '; change it on the Title page if that is wrong.'}`);
  } else if (guess && langBase(lang) !== guess.code && guess.share > 0.08) {
    addIssue(book, 'language-mismatch', 'shows', `Marked as ${own(LANG_NAMES, langBase(lang)) || lang} but written in ${own(LANG_NAMES, guess.code)}`, 'Your reader will use the wrong dictionary and hyphenation. Change the language on the Title page if the text is right.', { fixed: false });
  }
  if (guess) suggest(book, 'language', guess.code, 'the words in the book');
  // the title
  const t = book.meta.title;
  const firstH1 = book.chapters.slice(0, 3).map((c) => findIn(c.nodes, (x) => (x.a && /\btitle\b/.test(x.a.class || '')) || (x.n === 'h1' && chapterWords(c) < 60))).find(Boolean);
  if (firstH1) { const v = squash(textOf(firstH1)); if (v && v.length < 120 && !/^(chapter|part|contents|kapitola)\b/i.test(v)) suggest(book, 'title', niceCase(v, book.meta.language), 'the title page'); }
  if (t && !looksLikeFileName(t)) suggest(book, 'title', t, 'the book\u2019s own details');
  const fromName = titleFromFileName(t || book.fileName);
  if (!t || looksLikeFileName(t)) {
    const best = book.suggestions.title[0];
    if (fromName) suggest(book, 'title', fromName, t ? 'its file-name style title' : 'the file name');
    book.meta.title = best ? best.value : fromName;
    const from = best ? best.from : 'the file name';
    addIssue(book, t ? 'title-file-name' : 'no-title', 'shows', t ? `The title is "${t}"` : 'No title', `That is what your library would show. ${book.meta.title ? `It is now "${book.meta.title}", made from ${from}; pick another below or type the real one on the Title page.` : 'Type the real one on the Title page.'}`, { fixed: !!book.meta.title });
  }
  if (!book.meta.authors.length) addIssue(book, 'no-author', 'shows', 'No author', 'Your library will file this under Unknown. Add the author on the Title page.', { fixed: false });
  if (!book.meta.identifier || book.meta.uidMismatch) {
    book.meta.identifier = 'urn:uuid:' + stableUuid((book.meta.title || '') + '|' + book.meta.authors.map((a) => a.name).join('|') + '|' + book.fileName);
    addIssue(book, 'no-identifier', book.meta.uidMismatch ? 'stop' : 'note', 'No book number', 'Every EPUB needs an identifier so readers can tell books apart and keep your place. A steady one is made from the title and author, so making the book again gives the same number.');
  }
  // very large chapter files slow older readers down or make them give up
  const big = book.chapters.filter((c) => serializedSize(c) > 260000);
  if (big.length) addIssue(book, 'big-chapters', 'tidy', 'Chapters too long for older readers', `${plural(big.length, 'chapter')} ${are(big.length)} over 260 KB of text in one file. Older Kobo, Sony and Adobe-based readers turn pages slowly or refuse files that size. They are split at headings or between paragraphs.`);
  checkPictures(book);
}

function checkPictures(book) {
  const used = new Set();
  for (const ch of book.chapters) for (const n of ch.nodes) walk(n, (x) => { if (x.t === 1 && x.n === 'img') used.add(x.a.src); });
  if (book.cover) used.add(book.cover);
  for (const k of Object.keys(book.resources)) if (!used.has(k)) delete book.resources[k];
  const odd = [], huge = [];
  for (const [k, r] of Object.entries(book.resources)) {
    if (!READER_IMAGES.has(r.mime)) odd.push(k.split('/').pop() + ' (' + r.mime.replace('image/', '').toUpperCase() + ')');
    else if ((r.width * r.height > 4.2e6) || r.bytes.length > 1.5e6) huge.push(k.split('/').pop());
  }
  if (odd.length) addIssue(book, 'odd-pictures', 'shows', 'Pictures in a format readers cannot show', `${odd.join(', ')}. Most e-readers only show JPEG, PNG and GIF. They are converted to JPEG or PNG when the book is made in a browser that can open them.`, { list: odd, fixed: false });
  if (huge.length) addIssue(book, 'huge-pictures', 'tidy', 'Pictures far bigger than the screen', `${plural(huge.length, 'picture')} (${huge.slice(0, 3).join(', ')}${huge.length > 3 ? '\u2026' : ''}) ${are(huge.length)} much larger than any e-reader screen, which makes the file big and page turns slow. Pictures under Take away shrinks them to reader size when the book is made.`, { list: huge, fixed: false });
}
