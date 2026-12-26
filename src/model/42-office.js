// ---------------------------------------------------------------- OpenDocument text (.odt): LibreOffice, Google Docs downloads, Pages exports

function readOdt(bytes, fileName, zipIn) {
  const book = newBook(fileName, 'odt', bytes.length);
  const zip = zipIn || readZip(bytes);
  const files = new Map(zip.entries.map((e) => [e.name.replace(/\\/g, '/'), e]));
  const getText = (p) => { const e = files.get(p); return e ? decodeAs(e.read().data, 'utf-8') : null; };
  if (files.has('META-INF/manifest.xml') && /encryption-data/.test(getText('META-INF/manifest.xml') || '')) { book.unreadable = 'This OpenDocument file is locked with a password. Open it in LibreOffice, use File, Save As, untick "Save with password", and open the new copy.'; return book; }
  const content = getText('content.xml');
  if (!content) { book.unreadable = 'There is no text inside this OpenDocument file (content.xml is missing).'; return book; }
  const doc = parseMarkup(content).root;
  // styles: which paragraph styles are headings or the title, which text styles are bold or italic
  const styleInfo = new Map();
  const has = (node, name) => !!node && attr(node, name) !== null;
  const readStyles = (root) => {
    for (const s of findAll(root, (x) => local(x.n) === 'style' && x.n.startsWith('style:'))) {
      const name = attr(s, 'style:name');
      const tp = kid(s, 'text-properties');
      const pp = kid(s, 'paragraph-properties');
      styleInfo.set(name, {
        parent: attr(s, 'style:parent-style-name'), display: (attr(s, 'style:display-name') || name || '').toLowerCase(),
        // a property the style does not set is null, so the parent style's value shows through
        bold: has(tp, 'fo:font-weight') ? /bold|[6-9]00/.test(attr(tp, 'fo:font-weight')) : null, italic: has(tp, 'fo:font-style') ? /italic|oblique/.test(attr(tp, 'fo:font-style')) : null,
        under: has(tp, 'style:text-underline-style') ? attr(tp, 'style:text-underline-style') !== 'none' : null,
        sup: has(tp, 'style:text-position') ? /^super/.test(attr(tp, 'style:text-position')) : null, sub: has(tp, 'style:text-position') ? /^sub/.test(attr(tp, 'style:text-position')) : null,
        centre: has(pp, 'fo:text-align') ? attr(pp, 'fo:text-align') === 'center' : null, level: attr(s, 'style:default-outline-level'),
      });
    }
  };
  readStyles(parseMarkup(getText('styles.xml') || '').root);
  readStyles(doc);
  const resolve = (name, key) => { let s = styleInfo.get(name), d = 0; while (s && d++ < 10) { if (s[key] !== null && s[key] !== undefined) return s[key]; s = styleInfo.get(s.parent); } return null; };
  const styleName = (name) => { let s = styleInfo.get(name), d = 0; const names = []; while (s && d++ < 10) { names.push(s.display); s = styleInfo.get(s.parent); } return names.join(' '); };
  const listKinds = new Map();
  for (const ls of findAll(doc, (x) => local(x.n) === 'list-style')) listKinds.set(attr(ls, 'style:name'), kid(ls, 'list-level-style-number') ? 'ol' : 'ul');
  const counts = { notes: 0, comments: 0, changes: 0, images: 0 };
  const pending = [];
  const inline = (nodes) => {
    const out = [];
    for (const n of nodes) {
      if (n.t === 3) { out.push(tx(n.v.replace(/\s+/g, ' '))); continue; }
      if (n.t !== 1) continue;
      const ln = local(n.n);
      if (ln === 's') { out.push(tx(' '.repeat(Math.max(1, Math.min(20, parseInt(attr(n, 'text:c') || '1', 10) || 1))))); continue; }
      if (ln === 'tab') { out.push(tx(' ')); continue; }
      if (ln === 'line-break') { out.push(el('br')); continue; }
      if (ln === 'span') {
        const st = attr(n, 'text:style-name');
        let inner = inline(n.c);
        if (resolve(st, 'sup')) inner = [el('sup', {}, inner)]; else if (resolve(st, 'sub')) inner = [el('sub', {}, inner)];
        if (resolve(st, 'under')) inner = [el('u', {}, inner)];
        if (resolve(st, 'italic')) inner = [el('em', {}, inner)];
        if (resolve(st, 'bold')) inner = [el('strong', {}, inner)];
        out.push(...inner); continue;
      }
      if (ln === 'a') { const h = attr(n, 'xlink:href') || ''; out.push(/^(https?:|mailto:|#)/.test(h) ? el('a', { href: h }, inline(n.c)) : el('span', {}, inline(n.c))); continue; }
      if (ln === 'note') {
        counts.notes++;
        const id = 'note' + counts.notes;
        const cite = squash(textOf(kid(n, 'note-citation'))) || String(counts.notes);
        out.push(el('a', { 'epub:type': 'noteref', href: '#' + id, id: id + '-ref', class: 'noteref' }, [el('sup', {}, [tx(cite)])]));
        const paras = kids(kid(n, 'note-body') || el('x'), 'p').map((p) => inline(p.c));
        const first = paras.shift() || [];
        pending.push(el('aside', { 'epub:type': 'footnote', id, class: 'footnote' }, [el('p', {}, [el('a', { href: '#' + id + '-ref', class: 'noteback' }, [tx(cite)]), tx(' ')].concat(first))].concat(paras.map((p) => el('p', {}, p)))));
        continue;
      }
      if (ln === 'annotation') { counts.comments++; continue; }
      if (ln === 'frame') { const im = byName(n, 'image'); const src = im && attr(im, 'xlink:href'); const data = src && files.get(src) && files.get(src).read().data; const kind = data && sniffImage(data); if (kind && !/emf|wmf/.test(kind.mime)) { book.resources[src] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height }; counts.images++; out.push(el('img', { src, alt: squash(textOf(kid(n, 'desc')) || attr(n, 'draw:name') || '') })); } continue; }
      if (ln === 'change' || ln === 'change-start' || ln === 'change-end' || ln === 'bookmark' || ln === 'bookmark-start' || ln === 'bookmark-end' || ln === 'soft-page-break' || ln === 'sequence-decls') continue;
      out.push(...inline(n.c));
    }
    return out;
  };
  const blocks = [];
  let titleText = '';
  const block = (nodes, listDepth) => {
    for (const n of nodes) {
      if (n.t !== 1) continue;
      const ln = local(n.n);
      if (ln === 'h') {
        const lvl = Math.min(6, parseInt(attr(n, 'text:outline-level') || '1', 10) || 1);
        blocks.push(el('h' + lvl, {}, inline(n.c)));
      } else if (ln === 'p') {
        const st = attr(n, 'text:style-name');
        const sname = styleName(st);
        const inner = inline(n.c);
        if (/(^|\s)title(\s|$)/.test(sname) && !titleText) { titleText = squash(nodesText(inner)); continue; }
        const lvl = resolve(st, 'level') || ((sname.match(/heading (\d)/) || [])[1]);
        if (lvl) { blocks.push(el('h' + Math.min(6, +lvl), {}, inner)); continue; }
        if (!hasContent(inner)) continue;
        if (/subtitle/.test(sname)) blocks.push(el('p', { class: 'subtitle' }, inner));
        else if (/quot/.test(sname)) blocks.push(el('blockquote', {}, [el('p', {}, inner)]));
        else blocks.push(el('p', resolve(st, 'centre') ? { class: 'centred' } : {}, inner));
      } else if (ln === 'list') {
        const kind = listKinds.get(attr(n, 'text:style-name')) || 'ul';
        const list = el(kind);
        for (const item of kids(n, 'list-item')) {
          const li = el('li');
          for (const k of item.c) {
            if (k.t !== 1) continue;
            if (local(k.n) === 'p' || local(k.n) === 'h') li.c.push(...inline(k.c));
            else if (local(k.n) === 'list') { const sub = []; const save = blocks.length; block([k], (listDepth || 0) + 1); sub.push(...blocks.splice(save)); li.c.push(...sub); }
          }
          list.c.push(li);
        }
        blocks.push(list);
      } else if (ln === 'table') {
        const table = el('table');
        for (const row of findAll(n, (x) => local(x.n) === 'table-row')) table.c.push(el('tr', {}, kids(row, 'table-cell').map((c) => el('td', attr(c, 'table:number-columns-spanned') ? { colspan: attr(c, 'table:number-columns-spanned') } : {}, kids(c, 'p').flatMap((p, i) => (i ? [el('br')] : []).concat(inline(p.c)))))));
        blocks.push(table);
      } else if (ln === 'section' || ln === 'index-body' || ln === 'table-of-content') { if (ln === 'section') block(n.c, listDepth); }
      else if (ln === 'tracked-changes') counts.changes += kids(n, 'changed-region').length;
      if (pending.length) blocks.push(...pending.splice(0));
    }
  };
  const textEl = find(doc, (x) => local(x.n) === 'text' && x.n.startsWith('office:'));
  if (textEl) block(textEl.c, 0);
  // chapters at the top heading level used
  const levels = blocks.filter((b) => /^h[1-6]$/.test(b.n)).map((b) => +b.n[1]);
  const top = levels.length ? Math.min(...levels) : 0;
  const chapters = [];
  let cur = null, notes = [];
  for (const b of blocks) {
    if (b.n === 'aside') { notes.push(b); continue; }
    if (top && b.n === 'h' + top) { if (cur) { cur.nodes.push(...notes); notes = []; if (hasContent(cur.nodes)) chapters.push(cur); } cur = makeChapter(squash(textOf(b)), [b]); continue; }
    if (!cur) cur = makeChapter('', []);
    cur.nodes.push(b);
  }
  if (cur) { cur.nodes.push(...notes); if (hasContent(cur.nodes)) chapters.push(cur); }
  book.chapters = chapters;
  const meta = parseMarkup(getText('meta.xml') || '').root;
  const mt = squash(textOf(byName(meta, 'title')));
  const creator = squash(textOf(byName(meta, 'creator')) || textOf(byName(meta, 'initial-creator')));
  const lang = squash(textOf(byName(meta, 'language')));
  if (titleText) suggest(book, 'title', titleText, 'the Title line in the document');
  if (mt && !looksLikeFileName(mt)) suggest(book, 'title', mt, 'the document properties');
  if (chapters[0] && chapters[0].title && !titleText) suggest(book, 'title', chapters[0].title, 'the first heading');
  if (creator && !PLACEHOLDER_PEOPLE.test(creator)) suggest(book, 'authors', creator, 'the document properties');
  if (lang) book.meta.language = lang;
  if (counts.notes) addIssue(book, 'odt-notes', 'note', `${plural(counts.notes, 'footnote')} kept`, 'Each is linked from its number and sits at the end of its chapter.');
  if (counts.comments) addIssue(book, 'comments', 'note', `${plural(counts.comments, 'comment')} left out`, 'Comments in the margin are not part of the text.');
  if (counts.changes) addIssue(book, 'tracked', 'note', 'Tracked changes', `${plural(counts.changes, 'tracked change')} recorded in the file; the text is taken as it now reads. Check the original if some were still being discussed.`);
  if (top) addIssue(book, 'odt-headings', 'note', `Found ${plural(chapters.filter((c) => c.title).length, 'chapter')} from headings`, `Paragraphs in the Heading ${top} style start chapters; smaller headings stay inside them.`);
  else addIssue(book, 'docx-no-headings', 'shows', 'No headings in the document', 'Without headings the whole document is one chapter. Give chapter titles the Heading 1 style and open it again to get chapters and contents.', { fixed: false });
  finishPlain(book, true);
  return book;
}

// ---------------------------------------------------------------- Rich Text Format (.rtf): TextEdit, WordPad and older Word files

const RTF_SYMBOLS = { emdash: '\u2014', endash: '\u2013', lquote: '\u2018', rquote: '\u2019', ldblquote: '\u201c', rdblquote: '\u201d', bullet: '\u2022', tab: ' ', line: '\n' };
const RTF_SKIP = new Set(['fonttbl', 'colortbl', 'stylesheet', 'info', 'header', 'headerl', 'headerr', 'headerf', 'footer', 'footerl', 'footerr', 'footerf', 'object', 'themedata', 'colorschememapping', 'datastore', 'latentstyles', 'listtable', 'listoverridetable', 'rsidtbl', 'generator', 'xmlnstbl', 'mmathPr', 'fldinst', 'listtext', 'pntext', 'pntxta', 'pntxtb', 'filetbl', 'revtbl', 'userprops', 'docvar', 'bkmkstart', 'bkmkend', 'annotation', 'atnid', 'atnauthor', 'atrfstart', 'atrfend', 'nonshppict', 'shpinst', 'xe', 'tc', 'falt', 'panose', 'blipuid', 'pgdsctbl', 'protusertbl', 'wgrffmtfilter', 'expandedcolortbl']);
function readRtf(bytes, fileName) {
  const book = newBook(fileName, 'rtf', bytes.length);
  const src = latin1(bytes, 0, bytes.length);
  if (!/^\{\\rtf/.test(src)) { book.unreadable = 'This is not a Rich Text file inside.'; return book; }
  const cpm = src.match(/\\ansicpg(\d+)/);
  const codepage = cpm ? normaliseEncodingName('windows-' + cpm[1]) || 'windows-1252' : 'windows-1252';
  // the style sheet: which numbered styles are headings
  const headingStyles = new Map();
  const ss = src.indexOf('{\\stylesheet');
  if (ss >= 0) {
    let depth = 0, k = ss;
    for (; k < src.length; k++) { if (src[k] === '{') depth++; else if (src[k] === '}' && --depth === 0) break; }
    for (const m of src.slice(ss + 1, k).matchAll(/\{([^{}]*)\}/g)) {
      const num = m[1].match(/\\s(\d+)(?![a-z\d])/i);
      if (!num) continue;
      const name = m[1].replace(/\\[a-z]+-?\d* ?/gi, '').replace(/;\s*$/, '').trim().toLowerCase();
      const h = name.match(/^heading (\d)/) || name.match(/^(nadpis|berschrift|titre) (\d)/);
      if (h) headingStyles.set(+num[1], +(h[2] || h[1]));
      else if (name === 'title') headingStyles.set(+num[1], 0);
    }
  }
  let title = '', author = '';
  const ti = src.match(/\{\\title\s+([^}]*)\}/), au = src.match(/\{\\author\s+([^}]*)\}/);
  // state
  const stack = [];
  let st = { skip: false, b: false, i: false, u: false, sup: false, sub: false, uc: 1, dest: '' };
  const paras = [];
  let runs = [], para = { style: null, level: null, centre: false, list: null, intbl: false };
  let row = null, table = null, cell = [];
  let byteBuf = [];
  let refs = 0, tableEntry = null, notePara = null;
  let pict = null;
  const notes = [];
  let noteDepth = -1, noteRuns = null;
  const flushBytes = () => { if (byteBuf.length) { addText(decodeAs(Uint8Array.from(byteBuf), codepage)); byteBuf = []; } };
  const addText = (t) => {
    if (!t) return;
    const target = noteRuns || runs;
    const last = target[target.length - 1];
    const fmt = (st.b ? 'b' : '') + (st.i ? 'i' : '') + (st.u ? 'u' : '') + (st.sup ? '^' : '') + (st.sub ? '_' : '');
    if (last && last.fmt === fmt && !last.img && !last.ref) last.text += t; else target.push({ text: t, fmt });
  };
  const runNodes = (list) => {
    const out = [];
    for (const r of list) {
      if (r.img) { out.push(el('img', { src: r.img, alt: '' })); continue; }
      if (r.ref) { out.push(el('a', { 'epub:type': 'noteref', href: '#rtfnote' + r.ref, id: 'rtfnote' + r.ref + '-ref', class: 'noteref' }, [el('sup', {}, [tx(String(r.ref))])])); continue; }
      const parts = r.text.split('\n');
      let n = [];
      parts.forEach((p, k) => { if (k) n.push(el('br')); if (p) n.push(tx(p)); });
      if (r.fmt.includes('^')) n = [el('sup', {}, n)]; if (r.fmt.includes('_')) n = [el('sub', {}, n)];
      if (r.fmt.includes('u')) n = [el('u', {}, n)]; if (r.fmt.includes('i')) n = [el('em', {}, n)]; if (r.fmt.includes('b')) n = [el('strong', {}, n)];
      out.push(...n);
    }
    return out;
  };
  const endPara = () => {
    flushBytes();
    if (noteRuns) { if (noteRuns.length) addText('\n'); return; }
    const nodes = runNodes(runs);
    runs = [];
    if (para.intbl) { cell.push(nodes); return; }
    if (!hasContent(nodes)) return;
    paras.push({ nodes, level: para.level, centre: para.centre, list: para.list });
  };
  let i = 0;
  const n = src.length;
  let groupDepth = 0;
  while (i < n) {
    const c = src[i];
    if (c === '{') { flushBytes(); stack.push(Object.assign({}, st)); groupDepth++; i++; continue; }
    if (c === '}') {
      flushBytes();
      if (pict && groupDepth === pict.depth) { const data = new Uint8Array((pict.hex.match(/[0-9a-fA-F]{2}/g) || []).map((x) => parseInt(x, 16))); const kind = sniffImage(data); if (kind && READER_IMAGES.has(kind.mime)) { const key = 'rtf-picture-' + (Object.keys(book.resources).length + 1) + '.' + kind.ext; book.resources[key] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height }; (noteRuns || runs).push({ img: key }); } pict = null; }
      if (noteRuns && groupDepth === noteDepth) { notes.push(runNodes(noteRuns)); noteRuns = null; noteDepth = -1; para = notePara || para; }
      st = stack.pop() || st; groupDepth--; i++; continue;
    }
    if (c === '\\') {
      const m = /^\\([a-zA-Z]+)(-?\d+)? ?|^\\'([0-9a-fA-F]{2})|^\\([^a-zA-Z])/.exec(src.slice(i, i + 40));
      if (!m) { i++; continue; }
      i += m[0].length;
      if (m[3]) { if (!st.skip) byteBuf.push(parseInt(m[3], 16)); continue; }
      if (m[4]) {
        if (m[4] === '*') { st.star = true; continue; }
        if (st.skip) continue;
        flushBytes();
        if (m[4] === '~') addText('\u00a0'); else if (m[4] === '_') addText('\u2011'); else if (m[4] === '-') { /* soft hyphen */ } else if (m[4] === '{' || m[4] === '}' || m[4] === '\\') addText(m[4]); else if (m[4] === '\n' || m[4] === '\r') endPara();
        continue;
      }
      const word = m[1], arg = m[2] === undefined ? null : parseInt(m[2], 10);
      if (RTF_SKIP.has(word) || (st.star && !['footnote', 'shppict', 'pict'].includes(word))) { st.skip = true; st.star = false; continue; }
      st.star = false;
      if (word === 'pict') { if (!st.skip) { pict = { hex: '', depth: groupDepth }; st.inPict = true; } continue; }
      if (st.inPict) { if (word === 'bin') { i += Math.max(0, arg || 0); } continue; }
      if (st.skip) continue;
      flushBytes();
      if (word === 'footnote') { noteRuns = []; noteDepth = groupDepth; notePara = para; continue; }
      if (word === 'chftn') { if (!noteRuns) { refs++; runs.push({ ref: refs }); } continue; }
      if (word === 'u') { let cp = arg; if (cp < 0) cp += 65536; addText(String.fromCharCode(cp)); let skip = st.uc; while (skip > 0 && i < n) { if (src[i] === '\\' && src[i + 1] === "'") { i += 4; } else if (src[i] === '\\' || src[i] === '{' || src[i] === '}') break; else i++; skip--; } continue; }
      if (word === 'uc') { st.uc = arg || 0; continue; }
      if (word === 'par' || word === 'sect') { endPara(); continue; }
      if (word === 'pard') { if (!noteRuns) para = { style: null, level: null, centre: false, list: null, intbl: false }; continue; }
      if (word === 'plain') { st.b = st.i = st.u = st.sup = st.sub = false; continue; }
      if (word === 'b') { st.b = arg !== 0; continue; }
      if (word === 'i') { st.i = arg !== 0; continue; }
      if (word === 'ul') { st.u = arg !== 0; continue; }
      if (word === 'ulnone') { st.u = false; continue; }
      if (word === 'super') { st.sup = true; continue; }
      if (word === 'sub') { st.sub = true; continue; }
      if (word === 'nosupersub') { st.sup = st.sub = false; continue; }
      if (word === 's') { para.style = arg; if (headingStyles.has(arg)) para.level = headingStyles.get(arg); continue; }
      if (word === 'outlinelevel') { para.level = (arg || 0) + 1; continue; }
      if (word === 'qc') { para.centre = true; continue; }
      if (word === 'ls' || word === 'ilvl') { para.list = para.list || 'ul'; continue; }
      if (word === 'intbl') { para.intbl = true; continue; }
      if (word === 'cell') { endPara(); if (!row) row = []; row.push(cell); cell = []; continue; }
      if (word === 'row') { if (!tableEntry || paras[paras.length - 1] !== tableEntry) { table = el('table'); tableEntry = { table }; paras.push(tableEntry); } table.c.push(el('tr', {}, (row || []).map((cl) => el('td', {}, cl.flatMap((p, k) => (k ? [el('br')] : []).concat(p)))))); row = null; continue; }
      if (word === 'page') { endPara(); continue; }
      if (RTF_SYMBOLS[word] !== undefined && Object.prototype.hasOwnProperty.call(RTF_SYMBOLS, word)) { addText(RTF_SYMBOLS[word]); continue; }
      continue;
    }
    if (c === '\r' || c === '\n') { i++; continue; }
    if (pict && !st.skip) { let k = i; while (k < n && /[0-9a-fA-F\s]/.test(src[k])) k++; pict.hex += src.slice(i, k); i = Math.max(k, i + 1); continue; }
    if (st.skip) { i++; continue; }
    // plain text up to the next control character
    let k = i;
    while (k < n && src[k] !== '\\' && src[k] !== '{' && src[k] !== '}' && src[k] !== '\r' && src[k] !== '\n') k++;
    for (let q = i; q < k; q++) byteBuf.push(src.charCodeAt(q) & 255);
    i = k;
  }
  endPara();
  // tables end when a normal paragraph follows them
  const infoText = (s) => squash(decodeAs(Uint8Array.from(s.replace(/\\'([0-9a-fA-F]{2})/g, (m, hx) => String.fromCharCode(parseInt(hx, 16))).replace(/\\[a-z]+-?\d* ?/gi, ''), (ch) => ch.charCodeAt(0) & 255), codepage));
  if (ti) title = infoText(ti[1]); if (au) author = infoText(au[1]);
  // footnote markers sit where the \footnote group was; number them in order
  // blocks, lists and chapters
  const blocks = [];
  let list = null;
  for (const p of paras) {
    if (p.table) { list = null; blocks.push(p.table); continue; }
    if (p.list) {
      const first = p.nodes[0];
      if (first && first.t === 3) first.v = first.v.replace(/^[\u2022\u00b7*\-]\s*/, '');
      if (!list) { list = el('ul'); blocks.push(list); }
      list.c.push(el('li', {}, p.nodes)); continue;
    }
    list = null;
    if (p.level === 0) { if (!title) title = squash(nodesText(p.nodes)); continue; }
    if (p.level) blocks.push(el('h' + Math.min(6, p.level), {}, p.nodes));
    else blocks.push(el('p', p.centre ? { class: 'centred' } : {}, p.nodes));
  }
  if (notes.length) {
    blocks.push(el('h2', {}, [tx('Notes')]));
    notes.forEach((nd, k) => blocks.push(el('aside', { 'epub:type': 'footnote', id: 'rtfnote' + (k + 1), class: 'footnote' }, [el('p', {}, [el('a', { href: '#rtfnote' + (k + 1) + '-ref', class: 'noteback' }, [tx(String(k + 1))]), tx(' ')].concat(nd))])));
    addIssue(book, 'rtf-notes', 'note', `${plural(notes.length, 'footnote')} gathered at the end`, 'Rich Text keeps footnotes inside the text; they are collected under Notes at the end.');
  }
  const levels = blocks.filter((b) => /^h[1-6]$/.test(b.n)).map((b) => +b.n[1]);
  const top = levels.length ? Math.min(...levels) : 0;
  const chapters = [];
  let cur = null;
  for (const b of blocks) {
    if (top && b.n === 'h' + top) { if (cur && hasContent(cur.nodes)) chapters.push(cur); cur = makeChapter(squash(textOf(b)), [b]); continue; }
    if (!cur) cur = makeChapter('', []);
    cur.nodes.push(b);
  }
  if (cur && hasContent(cur.nodes)) chapters.push(cur);
  book.chapters = chapters;
  if (title) suggest(book, 'title', title, 'the document details');
  if (author && !PLACEHOLDER_PEOPLE.test(author)) suggest(book, 'authors', author, 'the document details');
  if (codepage !== 'windows-1252') addIssue(book, 'rtf-codepage', 'note', `Read in the ${codepage.replace('windows-', 'Windows-')} character set`, 'The file says which character set its accented letters use, and they are read that way.');
  if (Object.keys(book.resources).length) addIssue(book, 'rtf-pictures', 'note', `${plural(Object.keys(book.resources).length, 'picture')} kept`, 'Pictures stored inside the Rich Text file are carried over.');
  if (!top) addIssue(book, 'docx-no-headings', 'shows', 'No headings in the document', 'Without headings the whole document is one chapter. Give chapter titles a Heading style in your word processor and save it again to get chapters and contents.', { fixed: false });
  finishPlain(book, true);
  return book;
}
