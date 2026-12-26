// ---------------------------------------------------------------- making the EPUB

const BASE_CSS = `/* Pocket edition: a light stylesheet that leaves type, size and margins to your reader */
body { margin: 0; padding: 0; widows: 2; orphans: 2; }
p { margin: 0; text-indent: 1.2em; }
h1 + p, h2 + p, h3 + p, h4 + p, h5 + p, h6 + p, hr + p, blockquote + p, table + p, ul + p, ol + p, figure + p, div + p, aside + p, .byline + p, .subtitle + p { text-indent: 0; }
h1, h2, h3, h4, h5, h6 { margin: 1.5em 0 0.7em; line-height: 1.25; page-break-after: avoid; break-after: avoid; -webkit-hyphens: none; hyphens: none; }
h1 { font-size: 1.6em; } h2 { font-size: 1.35em; } h3 { font-size: 1.15em; } h4, h5, h6 { font-size: 1em; }
.centred { text-align: center; text-indent: 0; }
.right { text-align: right; text-indent: 0; }
hr { border: 0; border-top: 1px solid; width: 25%; margin: 1.2em auto; }
blockquote { margin: 1em 1.5em; }
blockquote p, li p, td p { text-indent: 0; }
.epigraph { font-style: italic; }
.attribution { text-align: right; font-style: normal; text-indent: 0; }
.poem { margin: 1em 0 1em 1.5em; }
.stanza, .verse, .poem-title { text-indent: 0; margin: 0 0 1em; }
.poem-title { font-weight: bold; }
.byline, .subtitle { text-indent: 0; font-style: italic; margin: 0 0 1em; }
.blank { text-indent: 0; }
img { max-width: 100%; height: auto; }
figure { margin: 1em 0; text-align: center; }
figcaption { font-size: 0.9em; font-style: italic; }
table { border-collapse: collapse; margin: 1em 0; }
td, th { border: 1px solid; padding: 0.2em 0.4em; vertical-align: top; text-indent: 0; }
ul, ol { margin: 0.8em 0 0.8em 1.5em; padding: 0; }
li { margin: 0.2em 0; }
pre { white-space: pre-wrap; font-size: 0.85em; }
aside.footnote { font-size: 0.9em; margin: 0.6em 0; }
aside.footnote p { text-indent: 0; }
a.noteref { text-decoration: none; }
sup { line-height: 0; }
.smallcaps { font-variant: small-caps; }
.cover { margin: 0; padding: 0; text-align: center; text-indent: 0; }
.cover img { height: 100%; max-width: 100%; }
.title-page { text-align: center; text-indent: 0; margin-top: 30%; }
`;

function safeFilePart(s, max) {
  return squash(String(s || '').normalize('NFC').replace(/[\u2018\u2019]/g, "'").replace(/[\\/:*?"<>|#%&{}$!@+=`^~[\]]+/g, ' ')).slice(0, max || 80).replace(/[ .]+$/, '');
}
function outputName(book, kepub) {
  const a = book.meta.authors[0];
  const who = a ? (a.sort || a.name).split(',')[0] : '';
  const base = safeFilePart((who ? who + ' - ' : '') + (book.meta.title || 'Book'), 90) || 'Book';
  return base + (kepub ? '.kepub.epub' : '.epub');
}
function isoNow(d) { return (d || new Date()).toISOString().replace(/\.\d{3}Z$/, 'Z'); }

// Kobo's own flavour: every sentence wrapped so its reader can keep your place and show page counts
function koboSpans(nodes) {
  let para = 0;
  const wrapBlock = (block) => {
    para++;
    let seg = 0;
    const visit = (list) => {
      const out = [];
      for (const n of list) {
        if (n.t === 3) {
          if (!n.v.trim()) { out.push(n); continue; }
          const parts = n.v.match(/[^.!?\u2026]*[.!?\u2026]+["'\u201d\u2019\u00bb\u201c)]*\s*|[^.!?\u2026]+$/g) || [n.v];
          for (const p of parts) { seg++; out.push(el('span', { class: 'koboSpan', id: 'kobo.' + para + '.' + seg }, [tx(p)])); }
        } else if (n.t === 1 && n.n === 'img') { seg++; out.push(el('span', { class: 'koboSpan', id: 'kobo.' + para + '.' + seg }, [n])); }
        else if (n.t === 1) { n.c = visit(n.c); out.push(n); }
        else out.push(n);
      }
      return out;
    };
    block.c = visit(block.c);
  };
  const walkBlocks = (list) => {
    for (const n of list) {
      if (n.t !== 1) continue;
      const blockKids = n.c.some((k) => k.t === 1 && (BLOCKISH.has(k.n) || ['ul', 'ol', 'table', 'tr', 'tbody', 'thead', 'section', 'aside', 'figure'].includes(k.n)));
      if (blockKids) walkBlocks(n.c);
      else if (BLOCKISH.has(n.n) || n.n === 'figure' || n.n === 'aside') wrapBlock(n);
    }
  };
  walkBlocks(nodes);
  return nodes;
}

function xhtmlPage(title, lang, bodyNodes, css, opts) {
  opts = opts || {};
  const links = css.map((c) => `<link rel="stylesheet" type="text/css" href="${c}"/>`).join('');
  let body = serialize(bodyNodes);
  if (opts.kepub) body = '<div id="book-columns"><div id="book-inner">' + body + '</div></div>';
  return `<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="${escAttr(lang)}" lang="${escAttr(lang)}">\n<head>\n<meta charset="utf-8"/>\n<title>${escText(title)}</title>\n${links}\n</head>\n<body${opts.bodyClass ? ' class="' + opts.bodyClass + '"' : ''}${opts.epubType ? ' epub:type="' + opts.epubType + '"' : ''}>\n${body}\n</body>\n</html>\n`;
}

// opts: { device, kepub, when (Date), cover: {bytes, mime}, images: {key: {bytes, mime, width, height}}, maxChapterBytes }
function buildEpub(book, opts) {
  opts = opts || {};
  const when = opts.when || new Date();
  const lang = book.meta.language || 'en';
  const kepub = !!opts.kepub;
  const maxBytes = opts.maxChapterBytes || 260000;
  const tocEntries = buildToc(book);
  // chapters, split if too large for older readers
  const chapters = [];
  for (const ch of book.chapters) {
    const copy = makeChapter(ch.title, JSON.parse(JSON.stringify(ch.nodes)), { key: ch.key, part: ch.part, partStart: ch.partStart, continued: ch.continued });
    for (const part of splitBySize(copy, maxBytes)) { part.key = ch.key; part.part = ch.part; chapters.push(part); }
  }
  // pictures
  const images = new Map();
  let imgNo = 0;
  const usedNames = new Set();
  const imageFor = (key) => {
    if (images.has(key)) return images.get(key);
    const r = (opts.images && opts.images[key]) || book.resources[key];
    if (!r || !READER_IMAGES.has(r.mime)) { images.set(key, null); return null; }
    const ext = r.mime === 'image/jpeg' ? 'jpg' : r.mime === 'image/svg+xml' ? 'svg' : r.mime.split('/')[1];
    let base = safeFilePart(String(key).split('/').pop().replace(/\.[^.]+$/, ''), 40).replace(/\s+/g, '-').toLowerCase() || 'image';
    base = base.replace(/[^a-z0-9._-]/g, '') || 'image';
    let name = base + '.' + ext;
    while (usedNames.has(name)) name = base + '-' + (++imgNo) + '.' + ext;
    usedNames.add(name);
    const info = { href: 'Images/' + name, mime: r.mime, bytes: r.bytes, id: 'img' + (images.size + 1) };
    images.set(key, info);
    return info;
  };
  // cover
  let cover = null;
  if (opts.cover && opts.cover.bytes) cover = { href: 'Images/cover.' + (opts.cover.mime === 'image/png' ? 'png' : 'jpg'), mime: opts.cover.mime, bytes: opts.cover.bytes, id: 'cover-image' };
  else if (book.cover) { const r = (opts.images && opts.images[book.cover]) || book.resources[book.cover]; if (r && READER_IMAGES.has(r.mime) && r.mime !== 'image/svg+xml') cover = { href: 'Images/cover.' + (r.mime === 'image/jpeg' ? 'jpg' : r.mime.split('/')[1]), mime: r.mime, bytes: r.bytes, id: 'cover-image' }; }
  if (cover) usedNames.add(cover.href.split('/').pop());
  // file names and where every id lives
  const fileOf = chapters.map((c, i) => 'Text/ch' + String(i + 1).padStart(3, '0') + '.xhtml');
  const idHome = new Map();
  const keyHome = new Map();
  chapters.forEach((c, i) => {
    if (!keyHome.has(c.key)) keyHome.set(c.key, i);
    const seen = new Set();
    for (const n of c.nodes) walk(n, (x) => {
      if (x.t !== 1 || !x.a.id) return;
      if (seen.has(x.a.id)) { x.a.id = x.a.id + '-' + i; }
      seen.add(x.a.id);
      if (!idHome.has(x.a.id)) idHome.set(x.a.id, []);
      idHome.get(x.a.id).push(i);
    });
  });
  let brokenLinks = 0, droppedImages = 0;
  const resolveHref = (h, i) => {
    if (/^(https?:|mailto:)/i.test(h)) return h;
    let key = null, frag = '';
    if (h.startsWith('@')) { const k = h.indexOf('#'); key = k < 0 ? h.slice(1) : h.slice(1, k); frag = k < 0 ? '' : h.slice(k + 1); }
    else if (h.startsWith('#')) frag = h.slice(1);
    else return null;
    if (frag && idHome.has(frag)) {
      const homes = idHome.get(frag);
      const pick = homes.includes(i) && !key ? i : (key !== null ? (homes.find((x) => chapters[x].key === key) ?? homes[0]) : homes[0]);
      return (pick === i ? '' : fileOf[pick].replace('Text/', '')) + '#' + frag;
    }
    if (key !== null && keyHome.has(key)) return fileOf[keyHome.get(key)].replace('Text/', '');
    return null;
  };
  const css = ['../Styles/pocket.css'];
  const bookCss = book.keepLook ? book.styles.map((s) => s.clean || '').join('\n').trim() : '';
  if (bookCss) css.push('../Styles/book.css');
  const files = [];
  const chapterFiles = chapters.map((c, i) => {
    const nodes = c.nodes;
    const root = el('#', {}, nodes);
    // links and pictures pointed at their new homes
    walk(root, (x) => {
      if (x.t !== 1) return;
      x.c = x.c.filter((k) => {
        if (k.t !== 1) return true;
        if (k.n === 'img') { const im = imageFor(k.a.src); if (!im) { droppedImages++; return false; } k.a.src = '../' + im.href; if (k.a.alt === undefined) k.a.alt = ''; }
        if (k.n === 'a' && k.a.href !== undefined) { const r = resolveHref(k.a.href, i); if (r === null) { brokenLinks++; delete k.a.href; } else k.a.href = r; }
        return true;
      });
    });
    if (kepub) koboSpans(root.c);
    const wrapped = [el('section', { 'epub:type': c.partStart ? 'part' : 'chapter', class: 'chapter' }, root.c)];
    return { name: fileOf[i], data: xhtmlPage(c.title || book.meta.title, lang, wrapped, css, { kepub }) };
  });
  const coverPage = cover ? { name: 'Text/cover.xhtml', data: xhtmlPage('Cover', lang, [el('div', { class: 'cover' }, [el('img', { src: '../' + cover.href, alt: book.meta.title || 'Cover' })])], css, { epubType: 'cover' }) } : null;
  // contents: chapter entries, mapped to the split files
  const srcIndex = new Map();
  book.chapters.forEach((ch, i) => srcIndex.set(i, chapters.findIndex((c) => c.key === ch.key && !c.continued)));
  let toc = tocEntries.map((e) => {
    let target = srcIndex.get(e.ch);
    if (target === undefined || target < 0) target = 0;
    if (e.anchor && idHome.has(e.anchor)) { const homes = idHome.get(e.anchor); target = homes.find((h) => chapters[h].key === chapters[target].key) ?? homes[0]; }
    return { title: e.title || 'Section', href: fileOf[target] + (e.anchor && idHome.has(e.anchor) ? '#' + e.anchor : ''), level: Math.max(1, e.level || 1) };
  });
  if (!toc.length && chapters.length) toc = [{ title: book.meta.title || 'Start', href: fileOf[0], level: 1 }];
  // nest the contents properly for nav and NCX
  const nested = [];
  const stack = [{ level: 0, kids: nested }];
  for (const e of toc) {
    while (stack.length > 1 && stack[stack.length - 1].level >= e.level) stack.pop();
    const node = { title: e.title, href: e.href, kids: [] };
    stack[stack.length - 1].kids.push(node);
    stack.push({ level: e.level, kids: node.kids });
  }
  const navList = (list) => '<ol>' + list.map((n) => `<li><a href="${escAttr(n.href)}">${escText(n.title)}</a>${n.kids.length ? navList(n.kids) : ''}</li>`).join('') + '</ol>';
  const landmarks = `<nav epub:type="landmarks" hidden=""><ol>${cover ? '<li><a epub:type="cover" href="Text/cover.xhtml">Cover</a></li>' : ''}<li><a epub:type="toc" href="nav.xhtml">Contents</a></li>${chapters.length ? `<li><a epub:type="bodymatter" href="${fileOf[0]}">Start</a></li>` : ''}</ol></nav>`;
  const nav = `<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="${escAttr(lang)}" lang="${escAttr(lang)}">\n<head><meta charset="utf-8"/><title>Contents</title><link rel="stylesheet" type="text/css" href="Styles/pocket.css"/></head>\n<body>\n<nav epub:type="toc" id="toc"><h1>Contents</h1>${navList(nested)}</nav>\n${landmarks}\n</body>\n</html>\n`;
  // entries that lead to the same place share a play order, as the NCX rules require
  let play = 0, npId = 0;
  const orderOf = new Map();
  const ncxPoints = (list, depth) => list.map((n) => { npId++; if (!orderOf.has(n.href)) orderOf.set(n.href, ++play); return `${'  '.repeat(depth)}<navPoint id="np${npId}" playOrder="${orderOf.get(n.href)}"><navLabel><text>${escText(n.title)}</text></navLabel><content src="${escAttr(n.href)}"/>${n.kids.length ? '\n' + ncxPoints(n.kids, depth + 1) + '\n' + '  '.repeat(depth) : ''}</navPoint>`; }).join('\n');
  const depthOf = (list) => list.reduce((m, n) => Math.max(m, 1 + depthOf(n.kids)), 0);
  const uid = book.meta.identifier || 'urn:uuid:' + stableUuid(book.meta.title + '|' + book.fileName);
  const ncx = `<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="${escAttr(lang)}">\n<head><meta name="dtb:uid" content="${escAttr(uid)}"/><meta name="dtb:depth" content="${Math.max(1, depthOf(nested))}"/><meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head>\n<docTitle><text>${escText(book.meta.title || 'Book')}</text></docTitle>\n<navMap>\n${ncxPoints(nested, 1)}\n</navMap>\n</ncx>\n`;
  // the package
  const m = book.meta;
  const md = [];
  md.push(`<dc:identifier id="bookid">${escText(uid)}</dc:identifier>`);
  md.push(`<dc:title id="title">${escText(m.title || 'Untitled')}</dc:title>`);
  m.authors.forEach((a, i) => {
    md.push(`<dc:creator id="creator${i + 1}">${escText(a.name)}</dc:creator>`);
    md.push(`<meta refines="#creator${i + 1}" property="role" scheme="marc:relators">aut</meta>`);
    md.push(`<meta refines="#creator${i + 1}" property="file-as">${escText(a.sort || authorSort(a.name))}</meta>`);
  });
  md.push(`<dc:language>${escText(lang)}</dc:language>`);
  if (m.publisher) md.push(`<dc:publisher>${escText(m.publisher)}</dc:publisher>`);
  if (m.date && /^\d{4}(-\d{2}(-\d{2})?)?$/.test(m.date)) md.push(`<dc:date>${escText(m.date)}</dc:date>`);
  if (m.description) md.push(`<dc:description>${escText(m.description)}</dc:description>`);
  for (const s of m.subjects || []) md.push(`<dc:subject>${escText(s)}</dc:subject>`);
  if (m.rights) md.push(`<dc:rights>${escText(m.rights)}</dc:rights>`);
  md.push(`<meta property="dcterms:modified">${isoNow(when)}</meta>`);
  if (m.series) {
    md.push(`<meta property="belongs-to-collection" id="series">${escText(m.series)}</meta>`);
    md.push('<meta refines="#series" property="collection-type">series</meta>');
    if (m.seriesIndex) md.push(`<meta refines="#series" property="group-position">${escText(m.seriesIndex)}</meta>`);
    md.push(`<meta name="calibre:series" content="${escAttr(m.series)}"/>`);
    if (m.seriesIndex) md.push(`<meta name="calibre:series_index" content="${escAttr(m.seriesIndex)}"/>`);
  }
  if (cover) md.push('<meta name="cover" content="cover-image"/>');
  if (book.fixedLayout) md.push('<meta property="rendition:layout">pre-paginated</meta>');
  const man = [];
  man.push('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>');
  man.push('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>');
  man.push('<item id="css" href="Styles/pocket.css" media-type="text/css"/>');
  if (bookCss) man.push('<item id="css2" href="Styles/book.css" media-type="text/css"/>');
  if (cover) { man.push(`<item id="cover-image" href="${cover.href}" media-type="${cover.mime}" properties="cover-image"/>`); man.push('<item id="cover" href="Text/cover.xhtml" media-type="application/xhtml+xml"/>'); }
  chapterFiles.forEach((f, i) => man.push(`<item id="ch${i + 1}" href="${f.name}" media-type="application/xhtml+xml"/>`));
  for (const im of images.values()) if (im) man.push(`<item id="${im.id}" href="${im.href}" media-type="${im.mime}"${im.mime === 'image/svg+xml' ? '' : ''}/>`);
  const spine = (cover ? ['<itemref idref="cover" linear="yes"/>'] : []).concat(chapterFiles.map((f, i) => `<itemref idref="ch${i + 1}"/>`), ['<itemref idref="nav" linear="no"/>']);
  const guide = `<guide>${cover ? '<reference type="cover" title="Cover" href="Text/cover.xhtml"/>' : ''}<reference type="toc" title="Contents" href="nav.xhtml"/>${chapterFiles.length ? `<reference type="text" title="Start" href="${chapterFiles[0].name}"/>` : ''}</guide>`;
  const opf = `<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="${escAttr(lang)}"${book.fixedLayout ? ' prefix="rendition: http://www.idpf.org/vocab/rendition/#"' : ''}>\n<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">\n${md.join('\n')}\n</metadata>\n<manifest>\n${man.join('\n')}\n</manifest>\n<spine toc="ncx"${book.rtl ? ' page-progression-direction="rtl"' : ''}>\n${spine.join('\n')}\n</spine>\n${guide}\n</package>\n`;
  const container = '<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>\n</container>\n';
  files.push({ name: 'mimetype', data: 'application/epub+zip', store: true });
  files.push({ name: 'META-INF/container.xml', data: container });
  files.push({ name: 'OEBPS/content.opf', data: opf });
  files.push({ name: 'OEBPS/nav.xhtml', data: nav });
  files.push({ name: 'OEBPS/toc.ncx', data: ncx });
  files.push({ name: 'OEBPS/Styles/pocket.css', data: BASE_CSS });
  if (bookCss) files.push({ name: 'OEBPS/Styles/book.css', data: bookCss + '\n' });
  if (coverPage) files.push({ name: 'OEBPS/' + coverPage.name, data: coverPage.data });
  if (cover) files.push({ name: 'OEBPS/' + cover.href, data: cover.bytes, store: true });
  for (const f of chapterFiles) files.push({ name: 'OEBPS/' + f.name, data: f.data });
  for (const im of images.values()) if (im) files.push({ name: 'OEBPS/' + im.href, data: im.bytes, store: im.mime !== 'image/svg+xml' });
  const bytes = writeZip(files, when);
  return { bytes, name: outputName(book, kepub), chapters: chapters.length, images: Array.from(images.values()).filter(Boolean).length + (cover ? 1 : 0), brokenLinks, droppedImages, kepub };
}

// ---------------------------------------------------------------- other things to take away

function bookToText(book) {
  const lines = [];
  lines.push(book.meta.title || 'Untitled');
  if (book.meta.authors.length) lines.push(book.meta.authors.map((a) => a.name).join(', '));
  lines.push('');
  const block = (n, out) => {
    if (n.t === 3) { out.push(n.v); return; }
    if (n.t !== 1) return;
    if (n.n === 'br') { out.push('\n'); return; }
    if (n.n === 'img') { if (n.a.alt) out.push('[Picture: ' + n.a.alt + ']'); return; }
    for (const k of n.c) block(k, out);
  };
  for (const ch of book.chapters) {
    lines.push('');
    const paras = [];
    const visit = (list) => {
      for (const n of list) {
        if (n.t !== 1) { if (n.t === 3 && n.v.trim()) paras.push(n.v.trim()); continue; }
        const hasBlock = n.c.some((k) => k.t === 1 && (BLOCKISH.has(k.n) || ['ul', 'ol', 'table', 'tr', 'section', 'aside', 'figure'].includes(k.n)));
        if (n.n === 'hr') { paras.push('* * *'); continue; }
        if (n.n === 'li') { const o = []; block(n, o); paras.push('- ' + squash(o.join(''))); continue; }
        if (n.n === 'tr') { paras.push(n.c.filter((c) => c.t === 1).map((c) => { const o = []; block(c, o); return squash(o.join('')); }).join(' | ')); continue; }
        if (hasBlock || ['ul', 'ol', 'table', 'tbody', 'thead', 'section', 'aside', 'figure', 'div'].includes(n.n) && hasBlock) { visit(n.c); continue; }
        if (['ul', 'ol', 'table', 'tbody', 'thead'].includes(n.n)) { visit(n.c); continue; }
        const o = [];
        block(n, o);
        const t = o.join('').replace(/[ \t\u00a0]+/g, ' ').replace(/ *\n */g, '\n').trim();
        if (!t) continue;
        paras.push(/^h[1-6]$/.test(n.n) ? t.toUpperCase() : t);
      }
    };
    visit(ch.nodes);
    lines.push(paras.join('\n\n'));
  }
  return lines.join('\n').replace(/\n{3,}/g, '\n\n') + '\n';
}

// a plain record of what was found and done, for keeping with the book
function mendReport(book) {
  const out = [];
  out.push(`${book.meta.title || book.fileName}`);
  out.push(`From: ${book.fileName} (${own(FORMAT_NAMES, book.format) || book.format}, ${sizeText(book.size)})`);
  if (book.unreadable) { out.push(''); out.push('Could not be made into an e-book: ' + book.unreadable); return out.join('\n') + '\n'; }
  const st = bookStats(book);
  out.push(`Author: ${book.meta.authors.map((a) => a.name).join(', ') || 'not given'}`);
  out.push(`Language: ${own(LANG_NAMES, langBase(book.meta.language)) || book.meta.language}`);
  out.push(`${plural(st.chapters, 'chapter')}, ${st.words.toLocaleString('en-GB')} words, about ${plural(st.minutes, 'minute')} to read`);
  for (const level of ['stop', 'shows', 'tidy', 'note']) {
    const list = book.issues.filter((i) => i.level === level);
    if (!list.length) continue;
    out.push('');
    out.push(LEVELS[level].toUpperCase());
    for (const i of list) out.push(`- ${i.title}${i.fixed === false ? ' (not fixed: needs you)' : ''}. ${i.detail}`);
  }
  return out.join('\n') + '\n';
}

function csvCell(v) { const s = String(v === undefined || v === null ? '' : v); return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }
function pileCsv(books) {
  const rows = [['File', 'Format', 'Title', 'Author', 'Author sort', 'Series', 'Number', 'Language', 'Words', 'Chapters', 'Would be turned away', 'Shows wrong', 'Fights your reader', 'Still needs you', 'Status', 'Made as']];
  for (const b of books) {
    const st = b.unreadable ? { words: '', chapters: '' } : bookStats(b);
    const n = (lv) => b.issues.filter((i) => i.level === lv).length;
    rows.push([b.fileName, own(FORMAT_NAMES, b.format) || b.format, b.meta.title, b.meta.authors.map((a) => a.name).join('; '), b.meta.authors.map((a) => a.sort).join('; '), b.meta.series, b.meta.seriesIndex,
      b.meta.language, st.words, st.chapters, n('stop'), n('shows'), n('tidy'), b.issues.filter((i) => i.fixed === false && i.level !== 'note').length, b.unreadable ? 'cannot be made: ' + b.unreadable : 'ready', b.unreadable ? '' : outputName(b)]);
  }
  return '\ufeff' + rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

// ---------------------------------------------------------------- getting books onto a device

const DEVICES = {
  kindle: { name: 'Kindle', how: 'Send to Kindle', ext: '.epub', emailFiles: 25, emailBytes: 50 * 1048576, webBytes: 200 * 1048576,
    steps: ['Email the files to your Kindle address (it ends in @kindle.com) from an address you have approved, or drag them onto the Send to Kindle web page.', 'Each email can carry 25 files and 50 MB in all; the web page takes files up to 200 MB.', 'They appear in your library a few minutes later, converted by Amazon for your Kindle.'] },
  kobo: { name: 'Kobo', how: 'a USB cable', ext: '.kepub.epub', kepub: true,
    steps: ['Plug the Kobo into your computer with its cable and tap Connect on its screen.', 'Copy the .kepub.epub files onto the Kobo drive (any folder).', 'Eject the drive. The Kobo files the books and shows reading time and page counts for them.'] },
  apple: { name: 'Apple Books', how: 'the Books app', ext: '.epub',
    steps: ['On a Mac, double-click the EPUB or drag it into Books.', 'On an iPhone or iPad, open the file from Files or an email and choose Books.', 'Books syncs it to your other Apple devices if iCloud for Books is on.'] },
  other: { name: 'Another e-reader or app', how: 'a cable or the app\u2019s own import', ext: '.epub',
    steps: ['PocketBook, Tolino, Boox, Google Play Books and most reading apps take EPUB.', 'Copy it over with a cable, or use the app\u2019s Add or Import button.'] },
};
// outputs: [{ name, size }]
function sendPlan(outputs, device) {
  const d = DEVICES[device] || DEVICES.other;
  const plan = { device: d.name, steps: d.steps, emails: [], web: [], tooBig: [] };
  if (device !== 'kindle') return plan;
  const sorted = outputs.slice().sort((a, b) => b.size - a.size);
  for (const o of sorted) {
    if (o.size > d.webBytes) { plan.tooBig.push(o); continue; }
    if (o.size > d.emailBytes) { plan.web.push(o); continue; }
    let mail = plan.emails.find((m) => m.files.length < d.emailFiles && m.bytes + o.size <= d.emailBytes);
    if (!mail) { mail = { files: [], bytes: 0 }; plan.emails.push(mail); }
    mail.files.push(o); mail.bytes += o.size;
  }
  return plan;
}
