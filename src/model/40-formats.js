// ---------------------------------------------------------------- plain text: any encoding, hard line breaks, chapter headings found

const CHAPTER_RE = /^(chapter|chap\.|kapitola|kapitel|chapitre|cap[ií]tulo|capitolo|rozdzia[łl]|hoofdstuk|глава|part|část|časť|díl|book|kniha|section|prologue|prolog|epilogue|epilog|introduction|úvod|preface|předmluva|afterword|doslov|appendix|příloha)(?![\p{L}])/iu;
const SCENE_RE = /^\s*([*#~•·=_-]\s*){1,7}$/;
function textEncodingNote(book, dec) {
  const names = { 'windows-1250': 'Windows-1250', 'iso-8859-2': 'ISO-8859-2', 'windows-1252': 'Windows-1252', 'windows-1251': 'Windows-1251', 'koi8-r': 'KOI8-R', 'utf-16le': 'UTF-16', 'utf-16be': 'UTF-16' };
  if (dec.encoding !== 'utf-8') addIssue(book, 'text-encoding', 'note', `Read as ${names[dec.encoding] || dec.encoding}`, `The file is ${dec.why}. Opened the usual way, every accented letter and curly quote would have come out as junk; it is read correctly here, and the e-book stores the letters in the form every reader understands.`);
}
function readText(bytes, fileName) {
  const book = newBook(fileName, 'txt', bytes.length);
  const dec = decodeUnknown(bytes);
  book.encoding = dec.encoding;
  textEncodingNote(book, dec);
  let text = dec.text.replace(/\r\n?/g, '\n').replace(/^\ufeff/, '').replace(/\f/g, '\n\n');
  const pgStart = text.search(/\*{3}\s*START OF (THE|THIS) PROJECT GUTENBERG[^\n]*/i);
  if (pgStart >= 0) {
    const after = text.indexOf('\n', pgStart);
    const pgEnd = text.search(/\*{3}\s*END OF (THE|THIS) PROJECT GUTENBERG/i);
    const head = text.slice(0, pgStart);
    const t = head.match(/^Title:\s*(.+)$/m), a = head.match(/^Author:\s*(.+)$/m), l = head.match(/^Language:\s*(.+)$/m);
    if (t) suggest(book, 'title', t[1], 'the Project Gutenberg header');
    if (a) suggest(book, 'authors', a[1], 'the Project Gutenberg header');
    if (l) { const code = Object.entries(LANG_NAMES).find(([, v]) => v.toLowerCase() === l[1].trim().toLowerCase()); if (code) book.meta.language = code[0]; }
    text = text.slice(after + 1, pgEnd > 0 ? pgEnd : undefined);
    addIssue(book, 'gutenberg', 'note', 'Project Gutenberg header and licence set aside', 'The licence text at the start and end is not part of the book. Project Gutenberg asks that copies without it do not use its name.');
  }
  const early = guessLanguage(text);
  const lang0 = early ? early.code : '';
  const proper = properNouns(text);
  const lines = text.split('\n').map((l) => l.replace(/\s+$/, ''));
  const nonBlank = lines.filter((l) => l.trim());
  const blank = lines.length - nonBlank.length;
  const lens = nonBlank.map((l) => l.length).sort((a, b) => a - b);
  const p90 = lens[Math.floor(lens.length * 0.9)] || 0;
  const median = lens[Math.floor(lens.length / 2)] || 0;
  const hardWrapped = p90 >= 40 && p90 <= 100 && median >= p90 * 0.55 && blank >= nonBlank.length * 0.05;
  const indented = !hardWrapped && blank < nonBlank.length * 0.05 && nonBlank.filter((l) => /^(\t|\s{2,})\S/.test(l)).length > nonBlank.length * 0.2;
  // blocks of lines
  let blocks = [];
  if (hardWrapped || (!indented && blank >= nonBlank.length * 0.05)) {
    let cur = [];
    for (const l of lines) { if (!l.trim()) { if (cur.length) blocks.push(cur); cur = []; } else cur.push(l); }
    if (cur.length) blocks.push(cur);
  } else if (indented) {
    let cur = [];
    for (const l of lines) {
      if (!l.trim()) { if (cur.length) blocks.push(cur); cur = []; continue; }
      if (/^(\t|\s{2,})\S/.test(l) && cur.length) { blocks.push(cur); cur = []; }
      cur.push(l);
    }
    if (cur.length) blocks.push(cur);
  } else blocks = nonBlank.map((l) => [l]);
  let joined = 0;
  const parsed = blocks.map((b) => {
    const one = squash(b.join(' '));
    if (b.length === 1 && SCENE_RE.test(one)) return { kind: 'scene' };
    if (b.length === 1 && one.length <= 70 && !/[.,;:]$/.test(one) && (CHAPTER_RE.test(one) || /^[IVXLC]{1,7}\.?$/.test(one) || /^\d{1,3}\.?$/.test(one) || (isShouting(one) && one.split(' ').length <= 9))) return { kind: 'head', text: one };
    if (hardWrapped && b.length >= 2 && b.every((l) => l.trim().length < p90 * 0.6)) return { kind: 'verse', lines: b.map((l) => l.trim()) };
    if (b.length > 1) joined += b.length - 1;
    // a hyphen at the end of a wrapped line joins the halves of one word
    let s = b.map((l) => l.trim()).join('\n').replace(/(\p{Ll})-\n(\p{Ll})/gu, '$1-$2').replace(/\n/g, ' ');
    return { kind: 'p', text: squash(s) };
  });
  // a title and author at the top
  let startAt = 0;
  if (parsed[0] && (parsed[0].kind === 'head' || (parsed[0].kind === 'p' && parsed[0].text.length < 70)) && !CHAPTER_RE.test(parsed[0].text || '')) {
    suggest(book, 'title', niceCase(parsed[0].text, lang0, proper), 'the first line');
    startAt = 1;
    const nx = parsed[1];
    if (nx && nx.kind !== 'scene' && nx.text && nx.text.length < 50 && /^(by\s+)?(\p{Lu}[\p{L}'.-]+\s?){2,4}$/u.test(nx.text) && !CHAPTER_RE.test(nx.text)) { suggest(book, 'authors', nx.text.replace(/^by\s+/i, ''), 'the line under the title'); startAt = 2; }
  }
  const chapters = [];
  let cur = null;
  const flush = () => { if (cur && hasContent(cur.nodes)) chapters.push(cur); };
  for (let i = startAt; i < parsed.length; i++) {
    const b = parsed[i];
    if (b.kind === 'head') { flush(); const h = niceCase(b.text, lang0, proper); cur = makeChapter(h, [el('h2', {}, [tx(h)])]); continue; }
    if (!cur) cur = makeChapter('', []);
    if (b.kind === 'scene') cur.nodes.push(el('hr', { class: 'scene-break' }));
    else if (b.kind === 'verse') { const kidsArr = []; b.lines.forEach((l, k) => { if (k) kidsArr.push(el('br')); kidsArr.push(tx(l)); }); cur.nodes.push(el('p', { class: 'verse' }, kidsArr)); }
    else cur.nodes.push(el('p', {}, [tx(b.text)]));
  }
  flush();
  book.chapters = chapters;
  const heads = chapters.filter((c) => c.title).length;
  if (heads) addIssue(book, 'found-chapters', 'note', `Found ${plural(heads, 'chapter')}`, `From headings such as "${chapters.find((c) => c.title).title}". Each starts on a new page and is in the contents.`);
  if (joined > 4) addIssue(book, 'joined-lines', 'note', `Joined ${plural(joined, 'broken line')}`, 'The text was saved with a line break every few words, which on a small screen leaves ragged half-empty lines. Lines inside a paragraph are joined so the text flows; blank lines still start new paragraphs.');
  finishPlain(book, true);
  return book;
}

// ---------------------------------------------------------------- Markdown

function mdInline(s) {
  // code first so its contents are left alone
  const out = [];
  const re = /(`+)([^`]+?)\1|!\[([^\]]*)\]\(([^)\s]+)[^)]*\)|\[([^\]]+)\]\(([^)\s]+)[^)]*\)|(\*\*|__)(.+?)\7|(\*|_)(?=\S)(.+?)(?<=\S)\9|<(https?:\/\/[^>\s]+)>|  \n/g;
  let last = 0, m;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(tx(s.slice(last, m.index)));
    if (m[1]) out.push(el('code', {}, [tx(m[2])]));
    else if (m[4] !== undefined) out.push({ t: 1, n: 'img', a: { src: m[4], alt: m[3] || '' }, c: [] });
    else if (m[6]) out.push(el('a', { href: m[6] }, mdInline(m[5])));
    else if (m[7]) out.push(el('strong', {}, mdInline(m[8])));
    else if (m[9]) out.push(el('em', {}, mdInline(m[10])));
    else if (m[11]) out.push(el('a', { href: m[11] }, [tx(m[11])]));
    else out.push(el('br'));
    last = re.lastIndex;
  }
  if (last < s.length) out.push(tx(s.slice(last)));
  return out;
}
function readMarkdown(bytes, fileName) {
  const book = newBook(fileName, 'md', bytes.length);
  const dec = decodeUnknown(bytes);
  textEncodingNote(book, dec);
  let text = dec.text.replace(/\r\n?/g, '\n').replace(/^\ufeff/, '');
  // front matter
  const fm = text.match(/^---\n([\s\S]*?)\n---\n/);
  if (fm) {
    const t = fm[1].match(/^title:\s*["']?(.+?)["']?\s*$/m), a = fm[1].match(/^author:\s*["']?(.+?)["']?\s*$/m), l = fm[1].match(/^lang(uage)?:\s*(\S+)/m);
    if (t) suggest(book, 'title', t[1], 'the front matter');
    if (a) suggest(book, 'authors', a[1], 'the front matter');
    if (l) book.meta.language = l[2];
    text = text.slice(fm[0].length);
  }
  const lines = text.split('\n');
  const blocks = [];
  let i = 0;
  const isBlank = (l) => !l || !l.trim();
  while (i < lines.length) {
    const l = lines[i];
    if (isBlank(l)) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,6})\s+(.*?)\s*#*\s*$/))) { blocks.push(el('h' + m[1].length, {}, mdInline(m[2]))); i++; continue; }
    if (/^(```|~~~)/.test(l)) { const fence = l.slice(0, 3); const body = []; i++; while (i < lines.length && !lines[i].startsWith(fence)) body.push(lines[i++]); i++; blocks.push(el('pre', {}, [el('code', {}, [tx(body.join('\n'))])])); continue; }
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(l)) { blocks.push(el('hr', { class: 'scene-break' })); i++; continue; }
    if (/^>/.test(l)) { const body = []; while (i < lines.length && /^>/.test(lines[i])) body.push(lines[i++].replace(/^>\s?/, '')); blocks.push(el('blockquote', {}, [el('p', {}, mdInline(body.join(' ')))])); continue; }
    if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) {
      const ordered = /^\s*\d/.test(l);
      const list = el(ordered ? 'ol' : 'ul');
      while (i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) {
        let item = lines[i++].replace(/^\s*([-*+]|\d+[.)])\s+/, '');
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) item += ' ' + lines[i++].trim();
        list.c.push(el('li', {}, mdInline(item)));
      }
      blocks.push(list); continue;
    }
    if (/^\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\|?\s*:?-+/.test(lines[i + 1])) {
      const row = (s) => s.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
      const table = el('table');
      table.c.push(el('tr', {}, row(l).map((c) => el('th', {}, mdInline(c)))));
      i += 2;
      while (i < lines.length && /^\|/.test(lines[i])) table.c.push(el('tr', {}, row(lines[i++]).map((c) => el('td', {}, mdInline(c)))));
      blocks.push(table); continue;
    }
    // setext headings
    if (i + 1 < lines.length && /^(=+|-+)\s*$/.test(lines[i + 1]) && !isBlank(l)) { blocks.push(el(lines[i + 1][0] === '=' ? 'h1' : 'h2', {}, mdInline(l.trim()))); i += 2; continue; }
    const body = [];
    while (i < lines.length && !isBlank(lines[i]) && !/^(#{1,6}\s|```|~~~|>|\s*([-*+]|\d+[.)])\s+)/.test(lines[i])) body.push(lines[i++]);
    if (!body.length) body.push(lines[i++]);
    blocks.push(el('p', {}, mdInline(body.join('\n').replace(/([^ ])\n/g, '$1 ').replace(/ {2}\n/g, '  \n'))));
  }
  // pictures in a Markdown file live beside it, which a single file cannot carry
  let pics = 0;
  const prune = (nodes) => nodes.filter((n) => { if (n.t === 1 && n.n === 'img' && !/^data:/.test(n.a.src)) { pics++; return false; } if (n.c) n.c = prune(n.c); return true; });
  const kept = prune(blocks);
  if (pics) addIssue(book, 'md-pictures', 'shows', `${plural(pics, 'picture')} left behind`, 'A Markdown file only names its pictures; the pictures themselves sit next to it. Put the Markdown file and its pictures in a zip and open the zip to keep them.');
  // chapters at the top heading level used more than once
  const h1s = kept.filter((n) => n.n === 'h1');
  // short notes stay one chapter: a page per heading would leave most of each screen empty
  const short = countWords(nodesText(kept)) < 1200;
  const splitTag = short ? null : h1s.length >= 2 ? 'h1' : kept.filter((n) => n.n === 'h2').length >= 2 ? 'h2' : null;
  if (h1s.length === 1 && splitTag !== 'h1') suggest(book, 'title', squash(textOf(h1s[0])), 'the first heading');
  const chapters = [];
  let cur = null;
  for (const b of kept) {
    if (splitTag && b.n === splitTag) { if (cur && hasContent(cur.nodes)) chapters.push(cur); cur = makeChapter(squash(textOf(b)), [b]); continue; }
    if (!cur) cur = makeChapter(b.n === 'h1' ? squash(textOf(b)) : '', []);
    cur.nodes.push(b);
  }
  if (cur && hasContent(cur.nodes)) chapters.push(cur);
  book.chapters = chapters;
  finishPlain(book, true);
  return book;
}

// shared ending for formats that carry no details of their own
function finishPlain(book, quotes) {
  const text = book.chapters.slice(0, 8).map((c) => nodesText(c.nodes)).join(' ');
  const guess = guessLanguage(text);
  if (!book.meta.language) book.meta.language = guess ? guess.code : 'en';
  if (guess) suggest(book, 'language', guess.code, 'the words in the book');
  if (!book.meta.title) {
    const s = book.suggestions.title[0];
    suggest(book, 'title', titleFromFileName(book.fileName), 'the file name');
    book.meta.title = (s || book.suggestions.title[0] || { value: 'Untitled' }).value;
  }
  if (!book.meta.authors.length && book.suggestions.authors.length) {
    for (const a of splitAuthors(book.suggestions.authors[0].value)) book.meta.authors.push({ name: a, sort: authorSort(a) });
  }
  if (!book.meta.authors.length) addIssue(book, 'no-author', 'shows', 'No author', 'Your library will file this under Unknown. Add the author on the Title page.', { fixed: false });
  book.chapters.forEach((c, i) => { if (!c.title) c.title = i === 0 && book.chapters.length === 1 ? book.meta.title : (i === 0 ? 'Opening' : 'Section ' + (i + 1)); if (!c.key) c.key = 'part' + (i + 1); });
  if (quotes) {
    let n = 0;
    for (const c of book.chapters) n += smartQuotes(c.nodes, book.meta.language);
    if (n) { const q = own(QUOTES, langBase(book.meta.language)) || QUOTES.en; addIssue(book, 'quotes', 'note', `Straight quotes turned into ${own(LANG_NAMES, langBase(book.meta.language)) || 'English'} ones`, `${plural(n, 'mark')} changed to ${q[0]}\u2026${q[1]} and apostrophes, as printed books use.`); }
  }
  book.meta.identifier = book.meta.identifier || 'urn:uuid:' + stableUuid((book.meta.title || '') + '|' + book.meta.authors.map((a) => a.name).join('|') + '|' + book.fileName);
  addIssue(book, 'no-cover', 'shows', 'No cover', 'Your library will show a grey placeholder. A plain cover with the title and author can be made on the Title page.', { fixed: false });
  checkPictures(book);
}

// ---------------------------------------------------------------- saved web pages and web archives

const JUNK = [
  [/(^|[\s_-])(share|sharing|social|sharebar)([\s_-]|$)/i, 'share buttons'],
  [/(^|[\s_-])(advert|advertisement|ads?|promo|sponsor(ed)?|dfp|outbrain|taboola)([\s_-]|$)/i, 'adverts'],
  [/(^|[\s_-])(cookie|consent|gdpr)([\s_-]|$)/i, 'a cookie banner'],
  [/(^|[\s_-])(newsletter|signup|sign-up|subscribe|subscription)([\s_-]|$)/i, 'a newsletter sign-up'],
  [/(^|[\s_-])(related|recommended|more-stories|read-more|trending)([\s_-]|$)/i, 'related links'],
  [/(^|[\s_-])(comments?|disqus|replies)([\s_-]|$)/i, 'comments'],
  [/(^|[\s_-])(sidebar|widget|rail)([\s_-]|$)/i, 'a sidebar'],
  [/(^|[\s_-])(menu|navbar|navigation|breadcrumbs?|site-nav)([\s_-]|$)/i, 'the menu'],
  [/(^|[\s_-])(popup|modal|paywall|overlay)([\s_-]|$)/i, 'a pop-up'],
  [/(^|[\s_-])(site-footer|footer)([\s_-]|$)/i, 'the page footer'],
  [/(^|[\s_-])(site-header|masthead)([\s_-]|$)/i, 'the page header'],
];
const JUNK_TAGS = { nav: 'the menu', footer: 'the page footer', aside: 'a sidebar', form: 'a form' };
function readHtml(bytes, fileName, archive) {
  const book = newBook(fileName, archive ? 'mhtml' : 'html', bytes.length);
  let text;
  if (archive) text = archive.html;
  else {
    const head = latin1(bytes, 0, Math.min(bytes.length, 2048));
    const cs = (head.match(/<meta[^>]+charset\s*=\s*["']?([\w-]+)/i) || [])[1];
    const dec = decodeUnknown(bytes, cs && !/utf-?8/i.test(cs) ? cs : null);
    textEncodingNote(book, dec);
    text = dec.text;
  }
  const root = parseMarkup(text, { html: true }).root;
  const metaVal = (key) => { const m = find(root, (x) => x.n === 'meta' && ((x.a.property || x.a.name || '').toLowerCase() === key)); return m ? squash(m.a.content) : ''; };
  const htmlEl = byName(root, 'html');
  const lang = htmlEl && (htmlEl.a.lang || htmlEl.a['xml:lang']);
  if (lang) book.meta.language = lang;
  const site = metaVal('og:site_name') || metaVal('application-name');
  let title = metaVal('og:title') || metaVal('twitter:title') || metaVal('dc.title');
  const docTitle = squash(textOf(byName(root, 'title')));
  if (!title && docTitle) title = docTitle.replace(/\s+[|\u2013\u2014-]\s+[^|\u2013\u2014-]+$/, '');
  const author = metaVal('author') || metaVal('article:author') || metaVal('dc.creator') || metaVal('byl').replace(/^by\s+/i, '');
  const date = metaVal('article:published_time') || metaVal('date') || metaVal('dc.date') || ((find(root, (x) => x.n === 'time' && x.a.datetime) || { a: {} }).a.datetime || '');
  if (date) book.meta.date = date.slice(0, 10);
  if (site) book.meta.publisher = site;
  const body = byName(root, 'body') || root;
  const totalText = squash(textOf(body)).length || 1;
  const removed = new Map();
  const note = (k) => removed.set(k, (removed.get(k) || 0) + 1);
  // take out menus, banners, adverts and comments, but never the article itself
  const prune = (node, inArticle) => {
    node.c = node.c.filter((k) => {
      if (k.t !== 1) return true;
      const tag = k.n;
      if (tag === 'script' || tag === 'style' || tag === 'noscript' || tag === 'template') return false;
      const label = ((k.a.class || '') + ' ' + (k.a.id || '') + ' ' + (k.a.role || '')).trim();
      const big = squash(textOf(k)).length > totalText * 0.5;
      if (!big) {
        if (Object.prototype.hasOwnProperty.call(JUNK_TAGS, tag) && !(tag === 'aside' && inArticle && !/related|share|advert/i.test(label))) { note(JUNK_TAGS[tag]); return false; }
        if ((tag === 'header' && !inArticle) || k.a.role === 'banner') { note('the page header'); return false; }
        if (k.a.role === 'navigation') { note('the menu'); return false; }
        for (const [re, kind] of JUNK) if (label && re.test(label)) { note(kind); return false; }
        if (tag === 'button' || tag === 'input' || tag === 'select') return false;
      }
      prune(k, inArticle || tag === 'article' || tag === 'main');
      return true;
    });
  };
  prune(body, false);
  // the main text: an article, the main region, or whichever block holds the most paragraph text
  let main = null;
  const articles = allByName(body, 'article');
  if (articles.length) main = articles.sort((a, b) => textOf(b).length - textOf(a).length)[0];
  if (!main) main = byName(body, 'main');
  if (!main) {
    // the element with the most paragraph text directly inside it
    let best = null, bestScore = 0;
    walk(body, (x) => {
      if (x.t !== 1) return;
      let s = 0;
      for (const k of x.c) if (k.t === 1 && (k.n === 'p' || k.n === 'blockquote' || /^h[2-4]$/.test(k.n))) s += squash(textOf(k)).length;
      if (s > bestScore) { bestScore = s; best = x; }
    });
    main = best || body;
  }
  // pictures: kept when they are in the saved file, not when they were only on the web site
  const remote = new Set();
  const nodes = sanitizeNodes(main.c, {
    keepClass: false,
    src: (s) => {
      if (/^data:image\//i.test(s)) {
        const m = s.match(/^data:([^;,]+)(;base64)?,(.*)$/i);
        if (!m) return null;
        const data = m[2] ? b64decode(m[3]) : utf8Encode(safeDecode(m[3]));
        const kind = sniffImage(data);
        if (!kind) return null;
        const key = 'web-' + hex8(fnvBytes(data)) + '.' + kind.ext;
        book.resources[key] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height };
        return key;
      }
      if (archive) {
        const got = archive.find(s);
        if (got) { const kind = sniffImage(got); if (kind) { const key = 'web-' + hex8(fnvBytes(got)) + '.' + kind.ext; book.resources[key] = { mime: kind.mime, bytes: got, width: kind.width, height: kind.height }; return key; } }
      }
      remote.add(s);
      return null;
    },
    href: (h) => (/^(https?:|mailto:)/i.test(h) ? h : h.startsWith('#') ? h : null),
  });
  // the heading and a byline go at the top if the page did not keep them in the article
  const hasH1 = findIn(nodes, (x) => x.n === 'h1');
  const lead = [];
  if (title && !hasH1) lead.push(el('h1', {}, [tx(title)]));
  const top = squash(nodesText(nodes).slice(0, 400));
  if (author && !top.includes(author)) lead.push(el('p', { class: 'byline' }, [tx(['By ' + author, site, date ? date.slice(0, 10) : ''].filter(Boolean).join(', '))]));
  const chapterNodes = lead.concat(nodes);
  book.meta.title = title || (hasH1 ? squash(textOf(hasH1)) : '') || titleFromFileName(fileName);
  if (author) for (const a of splitAuthors(author)) book.meta.authors.push({ name: a, sort: authorSort(a) });
  else if (site) book.meta.authors.push({ name: site, sort: site });
  book.chapters = [makeChapter(book.meta.title, chapterNodes, { key: 'article' })];
  if (removed.size) {
    const list = Array.from(removed.entries()).map(([k, v]) => (v > 1 && !/s$/.test(k) && !k.startsWith('the ') ? `${v} ${k.replace(/^an? /, '')}s` : k));
    addIssue(book, 'web-clutter', 'note', 'Kept the article, left out the rest of the page', `Left out ${list.join(', ')}.`);
  }
  if (remote.size) addIssue(book, 'web-pictures', 'shows', `${plural(remote.size, 'picture')} stayed on the web site`, 'The page was saved without them (browsers often save the words only), and Pocket edition never fetches anything from the internet. To keep pictures, save the page as "Web page, complete" or a single-file web archive (.mhtml) and open that.');
  finishPlain(book, false);
  return book;
}

// MHTML: one page and its pictures in a single MIME file
function readMhtml(bytes, fileName) {
  const text = latin1(bytes, 0, bytes.length);
  const bm = text.match(/boundary="?([^"\r\n;]+)"?/i);
  const parts = [];
  if (bm) {
    const chunks = text.split('--' + bm[1]);
    for (const ch of chunks) {
      const split = ch.search(/\r?\n\r?\n/);
      if (split < 0) continue;
      const head = ch.slice(0, split), bodyRaw = ch.slice(split).replace(/^\r?\n\r?\n/, '');
      const h = (n) => { const m = head.match(new RegExp('^' + n + ':\\s*([^\\r\\n]+)', 'im')); return m ? m[1].trim() : ''; };
      const type = h('Content-Type').split(';')[0].toLowerCase();
      if (!type) continue;
      const enc = h('Content-Transfer-Encoding').toLowerCase();
      const charset = (h('Content-Type').match(/charset="?([\w-]+)/i) || [])[1];
      let data;
      if (enc === 'base64') data = b64decode(bodyRaw);
      else if (enc === 'quoted-printable') {
        const s = bodyRaw.replace(/=\r?\n/g, '');
        const arr = [];
        for (let i = 0; i < s.length; i++) { if (s[i] === '=' && /^[0-9A-Fa-f]{2}$/.test(s.substr(i + 1, 2))) { arr.push(parseInt(s.substr(i + 1, 2), 16)); i += 2; } else arr.push(s.charCodeAt(i) & 255); }
        data = Uint8Array.from(arr);
      } else data = Uint8Array.from(bodyRaw, (c) => c.charCodeAt(0) & 255);
      parts.push({ type, location: h('Content-Location'), cid: h('Content-ID').replace(/[<>]/g, ''), charset, data });
    }
  }
  const page = parts.find((p) => p.type === 'text/html');
  if (!page) { const b = newBook(fileName, 'mhtml', bytes.length); b.unreadable = 'This web archive has no web page inside it.'; return b; }
  const html = decodeUnknown(page.data, page.charset).text;
  const find = (src) => {
    const want = String(src).replace(/^cid:/i, '');
    const p = parts.find((x) => x !== page && (x.location === src || x.cid === want || (x.location && x.location.endsWith('/' + src.replace(/^\.?\//, '')))));
    return p ? p.data : null;
  };
  return readHtml(bytes, fileName, { html, find });
}

// ---------------------------------------------------------------- Word .docx

function readDocx(bytes, fileName, zipIn) {
  const book = newBook(fileName, 'docx', bytes.length);
  const zip = zipIn || readZip(bytes);
  const files = new Map(zip.entries.map((e) => [e.name.replace(/\\/g, '/'), e]));
  const getText = (p) => { const e = files.get(p); return e ? decodeAs(e.read().data, 'utf-8') : null; };
  const getBytes = (p) => { const e = files.get(p); return e ? e.read().data : null; };
  if (Array.from(files.values()).some((e) => e.encrypted) || files.has('EncryptionInfo')) { book.unreadable = 'This Word file is locked with a password. Open it in Word, remove the password (File, Info, Protect Document) and save a copy.'; return book; }
  const rootRels = parseMarkup(getText('_rels/.rels') || '').root;
  const main = (findAll(rootRels, (x) => local(x.n) === 'relationship' && /officeDocument$/.test(attr(x, 'Type') || ''))[0] || { a: { Target: 'word/document.xml' } });
  const docPath = joinPath('', attr(main, 'Target') || 'word/document.xml');
  const docText = getText(docPath);
  if (!docText) { book.unreadable = 'This does not look like a Word document inside (no document.xml). If it is an old .doc file, open it in Word or LibreOffice and save it as .docx.'; return book; }
  const wdir = dirOf(docPath);
  const rels = new Map();
  for (const r of allByName(parseMarkup(getText(wdir + '_rels/' + docPath.split('/').pop() + '.rels') || '').root, 'relationship')) rels.set(attr(r, 'Id'), { target: attr(r, 'Target'), external: attr(r, 'TargetMode') === 'External', type: attr(r, 'Type') || '' });
  // styles: which are headings, the title, quotes
  const styles = new Map();
  for (const s of allByName(parseMarkup(getText(wdir + 'styles.xml') || '').root, 'style')) {
    const ol = byName(s, 'outlinelvl');
    styles.set(attr(s, 'w:styleId'), { name: (attr(byName(s, 'name'), 'w:val') || '').toLowerCase(), outline: ol ? parseInt(attr(ol, 'w:val'), 10) : null, basedOn: attr(byName(s, 'basedon'), 'w:val') });
  }
  const styleInfo = (id) => {
    let s = styles.get(id), depth = 0;
    const name = s ? s.name : '';
    let outline = null;
    while (s && depth++ < 8) { if (s.outline !== null && s.outline !== undefined && !isNaN(s.outline)) { outline = s.outline; break; } s = styles.get(s.basedOn); }
    let level = outline !== null && outline < 9 ? outline + 1 : null;
    const m = name.match(/^heading\s*(\d)$/) || String(id || '').match(/^(?:heading|nadpis|berschrift|titre|t[ií]tulo|titolo|kop|nag[lł][oó]wek)\s*(\d)$/i);
    if (!level && m) level = parseInt(m[1], 10);
    const isTitle = name === 'title' || /^(title|nzev|n[áa]zev|titel|titre|t[íi]tulo|titolo)$/i.test(id || '');
    const isSubtitle = name === 'subtitle' || /^(subtitle|podtitul|untertitel)$/i.test(id || '');
    const isQuote = /quote|citace|zitat|citation/i.test(name + ' ' + (id || ''));
    return { level: isTitle ? null : level, isTitle, isSubtitle, isQuote };
  };
  // numbering: bullets or numbers
  const numFmt = new Map();
  const numDoc = parseMarkup(getText(wdir + 'numbering.xml') || '').root;
  const abs = new Map();
  for (const a of allByName(numDoc, 'abstractnum')) { const lv = new Map(); for (const l of allByName(a, 'lvl')) lv.set(attr(l, 'w:ilvl'), attr(byName(l, 'numfmt'), 'w:val') || 'bullet'); abs.set(attr(a, 'w:abstractNumId'), lv); }
  for (const n of allByName(numDoc, 'num')) numFmt.set(attr(n, 'w:numId'), abs.get(attr(byName(n, 'abstractnumid'), 'w:val')) || new Map());
  // footnotes and endnotes
  const noteBodies = new Map();
  for (const [file, kind] of [['footnotes.xml', 'footnote'], ['endnotes.xml', 'endnote']]) {
    const nd = parseMarkup(getText(wdir + file) || '').root;
    for (const fn of allByName(nd, kind)) { const t = attr(fn, 'w:type'); if (t && t !== 'normal') continue; noteBodies.set(kind + attr(fn, 'w:id'), fn); }
  }
  const counts = { ins: 0, del: 0, comments: 0, metafile: 0, images: 0, notes: 0 };
  let noteNo = 0;
  let pendingNotes = [];
  const image = (node) => {
    const blip = find(node, (x) => local(x.n) === 'blip') || find(node, (x) => local(x.n) === 'imagedata');
    const rid = blip && (attr(blip, 'r:embed') || attr(blip, 'r:id'));
    const rel = rid && rels.get(rid);
    if (!rel || rel.external) return null;
    const path = joinPath(wdir, rel.target);
    const data = getBytes(path);
    const kind = data && sniffImage(data);
    if (!kind) return null;
    if (/emf|wmf/.test(kind.mime)) { counts.metafile++; return null; }
    book.resources[path] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height };
    counts.images++;
    const doc = find(node, (x) => local(x.n) === 'docpr') || find(node, (x) => local(x.n) === 'cnvpr');
    return el('img', { src: path, alt: squash(doc ? (attr(doc, 'descr') || attr(doc, 'title') || '') : '') });
  };
  // runs inside a paragraph, merged when they share formatting
  const inlineOf = (p) => {
    const out = [];
    const fields = [];
    let lastKey = null, lastText = null, lastAt = -1;
    const push = (node, fmt) => {
      if (node.t === 3 && lastKey === fmt.key && lastAt === out.length - 1 && lastText) { lastText.v += node.v; return; }
      let n = node;
      if (fmt.sup) n = el('sup', {}, [n]); if (fmt.sub) n = el('sub', {}, [n]);
      if (fmt.s) n = el('s', {}, [n]); if (fmt.u) n = el('u', {}, [n]);
      if (fmt.i) n = el('em', {}, [n]); if (fmt.b) n = el('strong', {}, [n]);
      out.push(n);
      if (node.t === 3) { lastKey = fmt.key; lastText = node; lastAt = out.length - 1; } else lastKey = null;
    };
    const visit = (nodes, link) => {
      for (const k of nodes) {
        if (k.t !== 1) continue;
        const ln = local(k.n);
        if (ln === 'r') {
          const rpr = kid(k, 'rpr');
          const on = (name) => { const x = rpr && kid(rpr, name); return !!x && !/^(0|false|none)$/.test(attr(x, 'w:val') || ''); };
          const va = rpr && kid(rpr, 'vertalign');
          const fmt = { b: on('b'), i: on('i'), u: on('u'), s: on('strike') || on('dstrike'), sup: !!va && attr(va, 'w:val') === 'superscript', sub: !!va && attr(va, 'w:val') === 'subscript' };
          fmt.key = JSON.stringify(fmt) + (link || '');
          for (const c of k.c) {
            if (c.t !== 1) continue;
            const cn = local(c.n);
            if (cn === 'fldchar') { const t = attr(c, 'w:fldCharType'); if (t === 'begin') fields.push('code'); else if (t === 'separate' && fields.length) fields[fields.length - 1] = 'result'; else if (t === 'end') fields.pop(); }
            else if (fields.includes('code')) continue;
            else if (cn === 't') push(tx(textOf(c)), fmt);
            else if (cn === 'tab') push(tx(' '), fmt);
            else if (cn === 'nobreakhyphen') push(tx('\u2011'), fmt);
            else if (cn === 'br' || cn === 'cr') { if (attr(c, 'w:type') === 'page') { /* a page break inside text: nothing to show */ } else out.push(el('br')); }
            else if (cn === 'sym') { const ch = parseInt(attr(c, 'w:char') || '', 16); if (ch && ch < 0xF000) push(tx(String.fromCharCode(ch)), fmt); }
            else if (cn === 'drawing' || cn === 'pict' || cn === 'object') { const im = image(c); if (im) out.push(im); }
            else if (cn === 'footnotereference' || cn === 'endnotereference') {
              const kind = cn === 'footnotereference' ? 'footnote' : 'endnote';
              const body = noteBodies.get(kind + attr(c, 'w:id'));
              if (!body) continue;
              noteNo++; counts.notes++;
              const id = 'note' + noteNo;
              out.push(el('a', { 'epub:type': 'noteref', href: '#' + id, id: id + '-ref', class: 'noteref' }, [el('sup', {}, [tx(String(noteNo))])]));
              const paras = kids(body, 'p').map((np) => inlineOf(np)).filter((x) => x.length);
              const first = paras.shift() || [];
              const lead = el('a', { href: '#' + id + '-ref', class: 'noteback' }, [tx(String(noteNo))]);
              pendingNotes.push(el('aside', { 'epub:type': 'footnote', id, class: 'footnote' }, [el('p', {}, [lead, tx(' ')].concat(first))].concat(paras.map((x) => el('p', {}, x)))));
            }
            else if (cn === 'commentreference') counts.comments++;
          }
        } else if (ln === 'hyperlink') {
          const rel = rels.get(attr(k, 'r:id'));
          const anchor = attr(k, 'w:anchor');
          const href = rel && rel.external ? rel.target : anchor ? '#' + anchor.replace(/[^\w.-]/g, '_') : null;
          const start = out.length;
          visit(k.c, href || link);
          if (href && /^(https?:|mailto:|#)/.test(href)) { const inner = out.splice(start); out.push(el('a', { href }, inner)); }
        } else if (ln === 'ins' || ln === 'moveto') { counts.ins++; visit(k.c, link); }
        else if (ln === 'del' || ln === 'movefrom') counts.del++;
        else if (ln === 'bookmarkstart') { const nm = attr(k, 'w:name'); if (nm && !nm.startsWith('_GoBack')) out.push(el('span', { id: nm.replace(/[^\w.-]/g, '_') })); }
        else if (ln === 'smarttag' || ln === 'customxml' || ln === 'fldsimple' || ln === 'sdtcontent' || ln === 'sdt') visit(ln === 'sdt' ? (kid(k, 'sdtcontent') || k).c : k.c, link);
        else if (ln === 'oMath' || ln === 'omath' || ln === 'omathpara') push(tx(squash(textOf(k))), { key: 'math' });
      }
    };
    visit(p.c, null);
    return out;
  };
  const docRoot = parseMarkup(docText).root;
  const bodyEl = byName(docRoot, 'body');
  const blocks = [];
  let titleText = '';
  const listStack = [];
  const endLists = () => { listStack.length = 0; };
  const addPara = (p) => {
    const ppr = kid(p, 'ppr');
    const sid = ppr && attr(kid(ppr, 'pstyle'), 'w:val');
    const info = styleInfo(sid);
    const numPr = ppr && kid(ppr, 'numpr');
    const inline = inlineOf(p);
    const txt = squash(nodesText(inline));
    if (info.isTitle && txt) { if (!titleText) titleText = txt; endLists(); return; }
    if (numPr && !info.level) {
      const numId = attr(kid(numPr, 'numid'), 'w:val');
      const lvl = parseInt(attr(kid(numPr, 'ilvl'), 'w:val') || '0', 10);
      if (numId && numId !== '0') {
        const fmt = (numFmt.get(numId) || new Map()).get(String(lvl)) || 'bullet';
        const tag = fmt === 'bullet' || fmt === 'none' ? 'ul' : 'ol';
        while (listStack.length > lvl + 1) listStack.pop();
        let cur = listStack[lvl];
        if (!cur || cur.list.n !== tag || cur.numId !== numId && lvl === 0) {
          const list = el(tag);
          if (lvl === 0 || !listStack[lvl - 1]) { blocks.push(list); listStack.length = 0; listStack[0] = { list, numId }; }
          else { const parentItems = listStack[lvl - 1].list.c; const host = parentItems[parentItems.length - 1]; if (host) host.c.push(list); else blocks.push(list); listStack[lvl] = { list, numId }; }
          cur = listStack[lvl] || listStack[0];
        }
        cur.list.c.push(el('li', {}, inline));
        return;
      }
    }
    endLists();
    if (!inline.length && !txt) return;
    if (info.level) blocks.push(el('h' + Math.min(6, info.level), {}, inline));
    else if (info.isSubtitle) blocks.push(el('p', { class: 'subtitle' }, inline));
    else if (info.isQuote) blocks.push(el('blockquote', {}, [el('p', {}, inline)]));
    else {
      const jc = ppr && attr(kid(ppr, 'jc'), 'w:val');
      blocks.push(el('p', jc === 'center' ? { class: 'centred' } : jc === 'right' || jc === 'end' ? { class: 'right' } : {}, inline));
    }
  };
  const addTable = (tbl) => {
    endLists();
    const table = el('table');
    for (const tr of kids(tbl, 'tr')) {
      const row = el('tr');
      for (const tc of kids(tr, 'tc')) {
        const cellBlocks = kids(tc, 'p').map((p) => inlineOf(p)).filter((x) => x.length);
        const cell = el('td', {}, cellBlocks.length === 1 ? cellBlocks[0] : cellBlocks.map((b) => el('p', {}, b)));
        const span = attr(byName(tc, 'gridspan'), 'w:val');
        if (span && +span > 1) cell.a.colspan = span;
        row.c.push(cell);
      }
      table.c.push(row);
    }
    // a header row: bold first row
    const first = table.c[0];
    if (first && first.c.every((c) => c.c.length && c.c.every((k) => k.t === 1 && k.n === 'strong'))) first.c.forEach((c) => { c.n = 'th'; });
    blocks.push(table);
  };
  const visitBody = (nodes) => {
    for (const n of nodes) {
      if (n.t !== 1) continue;
      const ln = local(n.n);
      if (ln === 'p') addPara(n);
      else if (ln === 'tbl') addTable(n);
      else if (ln === 'sdt') visitBody((kid(n, 'sdtcontent') || n).c);
      else if (ln === 'customxml' || ln === 'ins') visitBody(n.c);
    }
    if (pendingNotes.length) { blocks.push(...pendingNotes); pendingNotes = []; }
  };
  if (bodyEl) for (const n of bodyEl.c) if (n.t === 1) visitBody([n]);
  const all = blocks;
  // chapters at the top heading level used
  const levels = all.filter((b) => /^h[1-6]$/.test(b.n)).map((b) => +b.n[1]);
  const top = levels.length ? Math.min(...levels) : 0;
  const chapters = [];
  let cur = null, notes = [];
  for (const b of all) {
    if (b.n === 'aside') { notes.push(b); continue; }
    if (top && b.n === 'h' + top) { if (cur) { cur.nodes.push(...notes); notes = []; if (hasContent(cur.nodes)) chapters.push(cur); } cur = makeChapter(squash(textOf(b)), [b]); continue; }
    if (!cur) cur = makeChapter('', []);
    // notes belong right after the block that referred to them, at the end of the chapter
    cur.nodes.push(b);
  }
  if (cur) { cur.nodes.push(...notes); if (hasContent(cur.nodes)) chapters.push(cur); }
  book.chapters = chapters;
  // details from the document properties
  const core = parseMarkup(getText('docProps/core.xml') || '').root;
  const coreTitle = squash(textOf(byName(core, 'title')));
  const creator = squash(textOf(byName(core, 'creator')));
  const clang = squash(textOf(byName(core, 'language')));
  const created = squash(textOf(byName(core, 'created')));
  if (titleText) suggest(book, 'title', titleText, 'the Title line in the document');
  if (coreTitle && !looksLikeFileName(coreTitle)) suggest(book, 'title', coreTitle, 'the document properties');
  if (chapters[0] && chapters[0].title && !titleText) suggest(book, 'title', chapters[0].title, 'the first heading');
  if (creator && !/^(owner|user|admin|administrator|microsoft office user|uživatel|windows user|author|unknown|pc)$/i.test(creator)) suggest(book, 'authors', creator, 'the document properties');
  else if (creator) addIssue(book, 'placeholder-author', 'note', `The document says its author is "${creator}"`, 'That is the name of the computer account, not a person, so it is not used.');
  if (created) book.meta.date = created.slice(0, 10);
  const textGuess = guessLanguage(nodesText(all.slice(0, 80)));
  if (clang && textGuess && langBase(clang) !== textGuess.code) addIssue(book, 'docx-language', 'note', `Word marked it as ${own(LANG_NAMES, langBase(clang)) || clang}, but the words are ${own(LANG_NAMES, textGuess.code)}`, 'Word marks text with the language of the computer it was typed on. The book uses the language of the words, so the right dictionary and hyphenation are used.');
  else if (clang) book.meta.language = clang;
  if (counts.ins || counts.del) addIssue(book, 'tracked', 'note', 'Tracked changes accepted', `${plural(counts.ins, 'addition')} kept and ${plural(counts.del, 'deletion')} taken out, as if every change had been accepted. Check the Word file if some were still being discussed.`);
  if (counts.comments) addIssue(book, 'comments', 'note', `${plural(counts.comments, 'comment')} left out`, 'Comments in the margin are not part of the text.');
  if (counts.metafile) addIssue(book, 'metafile', 'shows', `${plural(counts.metafile, 'drawing')} in Windows metafile format`, 'No e-reader can show EMF or WMF drawings. In Word, right-click each one, save it as a PNG picture and put that in instead.');
  if (counts.notes) addIssue(book, 'docx-notes', 'note', `${plural(counts.notes, 'footnote')} kept`, 'Each is linked from its number and sits at the end of its chapter; tap the number on a reader to see it.');
  const hs = chapters.filter((c) => c.title).length;
  if (top) addIssue(book, 'docx-headings', 'note', `Split into ${plural(chapters.length, 'chapter')} at its headings`, `Paragraphs in the "Heading ${top}" style${styles.size && /nadpis/i.test(Array.from(styles.keys()).join(' ')) ? ' (Nadpis ' + top + ' in a Czech copy of Word)' : ''} start chapters; smaller headings stay inside them.`);
  else addIssue(book, 'docx-no-headings', 'shows', 'No headings in the document', 'Without headings the whole document is one chapter. In Word, give chapter titles the Heading 1 style and open it again to get chapters and contents.', { fixed: false });
  finishPlain(book, true);
  return book;
}

// ---------------------------------------------------------------- FictionBook .fb2

function readFb2(bytes, fileName) {
  const book = newBook(fileName, 'fb2', bytes.length);
  const head = latin1(bytes, 0, Math.min(200, bytes.length));
  const decl = (head.match(/encoding\s*=\s*["']([^"']+)/i) || [])[1];
  const dec = decodeUnknown(bytes, decl && !/utf-?8/i.test(decl) ? decl : null);
  textEncodingNote(book, dec);
  const root = parseMarkup(dec.text).root;
  const fb = byName(root, 'fictionbook');
  if (!fb) { book.unreadable = 'This file does not contain a FictionBook book.'; return book; }
  const ti = byName(byName(fb, 'description') || fb, 'title-info') || el('x');
  const t = squash(textOf(kid(ti, 'book-title')));
  if (t) book.meta.title = t;
  for (const a of kids(ti, 'author')) {
    const name = squash(['first-name', 'middle-name', 'last-name'].map((k) => textOf(kid(a, k))).join(' ')) || squash(textOf(kid(a, 'nickname')));
    if (name) book.meta.authors.push({ name, sort: authorSort(name) });
  }
  const lang = squash(textOf(kid(ti, 'lang')));
  if (lang) book.meta.language = lang;
  const seq = kid(ti, 'sequence');
  if (seq) { book.meta.series = attr(seq, 'name') || ''; book.meta.seriesIndex = attr(seq, 'number') || ''; }
  const ann = kid(ti, 'annotation');
  if (ann) book.meta.description = squash(textOf(ann));
  const date = squash(textOf(kid(ti, 'date')));
  if (date) book.meta.date = date;
  book.meta.subjects = kids(ti, 'genre').map((g) => squash(textOf(g))).filter(Boolean);
  const pi = byName(fb, 'publish-info');
  if (pi) { const p = squash(textOf(kid(pi, 'publisher'))); if (p) book.meta.publisher = p; const isbn = squash(textOf(kid(pi, 'isbn'))); if (isbn) book.meta.identifier = 'urn:isbn:' + isbn.replace(/[^\dXx]/g, ''); }
  // pictures
  for (const b of kids(fb, 'binary')) {
    const data = b64decode(textOf(b));
    const kind = sniffImage(data);
    if (kind) book.resources['fb2-' + attr(b, 'id')] = { mime: kind.mime, bytes: data, width: kind.width, height: kind.height };
  }
  const imgRef = (node) => { const h = (attr(node, 'l:href') || attr(node, 'xlink:href') || attr(node, 'href') || '').replace(/^#/, ''); return book.resources['fb2-' + h] ? 'fb2-' + h : null; };
  const cp = byName(ti, 'coverpage');
  if (cp) { const im = byName(cp, 'image'); const r = im && imgRef(im); if (r) book.cover = r; }
  const bodies = kids(fb, 'body');
  const notesBody = bodies.find((b) => /notes|comments/i.test(attr(b, 'name') || ''));
  const mainBody = bodies.find((b) => b !== notesBody) || bodies[0];
  // inline content
  const inline = (nodes) => {
    const out = [];
    for (const n of nodes) {
      if (n.t === 3) { out.push(tx(n.v)); continue; }
      if (n.t !== 1) continue;
      const ln = local(n.n);
      const map = { emphasis: 'em', strong: 'strong', strikethrough: 's', sub: 'sub', sup: 'sup', code: 'code' };
      if (own(map, ln)) out.push(el(map[ln], {}, inline(n.c)));
      else if (ln === 'a') {
        const h = attr(n, 'l:href') || attr(n, 'xlink:href') || attr(n, 'href') || '';
        if (attr(n, 'type') === 'note' || (h.startsWith('#') && notesBody)) out.push(el('a', { href: '@fb2-notes#' + h.slice(1).replace(/[^\w.-]/g, '_'), 'epub:type': 'noteref', class: 'noteref' }, [el('sup', {}, [tx(squash(textOf(n)).replace(/[[\]]/g, '') || '*')])]));
        else if (/^https?:/.test(h)) out.push(el('a', { href: h }, inline(n.c)));
        else out.push(...inline(n.c));
      } else if (ln === 'image') { const r = imgRef(n); if (r) out.push(el('img', { src: r, alt: '' })); }
      else out.push(...inline(n.c));
    }
    return out;
  };
  const blocksOf = (nodes, depth) => {
    const out = [];
    for (const n of nodes) {
      if (n.t !== 1) continue;
      const ln = local(n.n);
      if (ln === 'p') out.push(el('p', {}, inline(n.c)));
      else if (ln === 'empty-line') out.push(el('p', { class: 'blank' }, [tx('\u00a0')]));
      else if (ln === 'subtitle') out.push(el('p', { class: 'subtitle' }, inline(n.c)));
      else if (ln === 'title') out.push(el('h' + Math.min(6, depth + 1), {}, kids(n, 'p').flatMap((p, i) => (i ? [el('br')] : []).concat(inline(p.c)))));
      else if (ln === 'epigraph') { const k = blocksOf(n.c.filter((x) => local(x.n || '') !== 'text-author'), depth); for (const ta of kids(n, 'text-author')) k.push(el('p', { class: 'attribution' }, inline(ta.c))); out.push(el('blockquote', { class: 'epigraph' }, k)); }
      else if (ln === 'cite') { const k = blocksOf(n.c.filter((x) => local(x.n || '') !== 'text-author'), depth); for (const ta of kids(n, 'text-author')) k.push(el('p', { class: 'attribution' }, inline(ta.c))); out.push(el('blockquote', {}, k)); }
      else if (ln === 'poem') {
        const poem = el('div', { class: 'poem' });
        for (const k of n.c) {
          if (k.t !== 1) continue;
          const kn = local(k.n);
          if (kn === 'title') poem.c.push(el('p', { class: 'poem-title' }, inline((kid(k, 'p') || k).c)));
          else if (kn === 'stanza') { const lines = []; kids(k, 'v').forEach((v, i) => { if (i) lines.push(el('br')); lines.push(...inline(v.c)); }); poem.c.push(el('p', { class: 'stanza' }, lines)); }
          else if (kn === 'text-author') poem.c.push(el('p', { class: 'attribution' }, inline(k.c)));
        }
        out.push(poem);
      } else if (ln === 'image') { const r = imgRef(n); if (r) out.push(el('div', { class: 'centred' }, [el('img', { src: r, alt: attr(n, 'alt') || '' })])); }
      else if (ln === 'table') {
        const table = el('table');
        for (const tr of kids(n, 'tr')) table.c.push(el('tr', {}, tr.c.filter((c) => c.t === 1).map((c) => el(local(c.n) === 'th' ? 'th' : 'td', {}, inline(c.c)))));
        out.push(table);
      } else if (ln === 'section') out.push(...blocksOf(n.c, depth + 1));
    }
    return out;
  };
  const chapters = [];
  if (mainBody) {
    const pre = [];
    const sections = kids(mainBody, 'section');
    for (const n of mainBody.c) {
      if (n.t !== 1 || local(n.n) === 'section') continue;
      if (local(n.n) === 'title' && squash(textOf(n)).toLowerCase() === (book.meta.title || '').toLowerCase()) continue;
      pre.push(...blocksOf([n], 0));
    }
    if (hasContent(pre)) chapters.push(makeChapter(book.meta.title, pre, { key: 'fb2-front' }));
    sections.forEach((s, i) => {
      const title = kid(s, 'title');
      const name = title ? kids(title, 'p').map((p) => squash(textOf(p))).join(': ') : '';
      chapters.push(makeChapter(name, blocksOf(s.c, 1), { key: 'fb2-s' + i }));
    });
  }
  if (notesBody) {
    const notes = [el('h2', {}, [tx(squash(textOf(kid(notesBody, 'title'))) || 'Notes')])];
    for (const s of kids(notesBody, 'section')) {
      const id = (attr(s, 'id') || '').replace(/[^\w.-]/g, '_');
      const label = squash(textOf(kid(s, 'title')));
      const paras = blocksOf(s.c.filter((x) => local(x.n || '') !== 'title'), 2);
      const first = paras[0];
      if (first && first.n === 'p') first.c.unshift(el('strong', {}, [tx(label + ' ')]));
      notes.push(el('aside', { 'epub:type': 'footnote', id, class: 'footnote' }, paras));
    }
    chapters.push(makeChapter('Notes', notes, { key: 'fb2-notes' }));
  }
  book.chapters = chapters.filter((c) => hasContent(c.nodes));
  if (book.meta.series) addIssue(book, 'fb2-series', 'note', `Part of a series: ${book.meta.series}${book.meta.seriesIndex ? ', book ' + book.meta.seriesIndex : ''}`, 'Kept in the details so Kobo, Apple Books and calibre list it with the rest of the series.');
  if (book.cover) addIssue(book, 'fb2-cover', 'note', 'Cover kept', 'FictionBook keeps its cover as coded text inside the file; it is now a picture readers recognise.');
  if (notesBody) addIssue(book, 'fb2-notes', 'note', 'Notes linked both ways', 'Each note number in the text leads to its note, and the note leads back.');
  const hadCover = !!book.cover;
  finishPlain(book, false);
  if (hadCover) book.issues = book.issues.filter((x) => x.code !== 'no-cover');
  return book;
}
