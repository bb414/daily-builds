// ---------------------------------------------------------------- the book every format is read into

const LEVELS = {
  stop: 'Would be turned away',
  shows: 'Shows wrong',
  tidy: 'Fights your reader',
  note: 'Done on the way in',
};
const FORMAT_NAMES = {
  epub: 'EPUB', mobi: 'Mobipocket (.mobi)', azw3: 'Kindle AZW3', prc: 'Mobipocket (.prc)', pdb: 'Palm text (.pdb)', fb2: 'FictionBook (.fb2)', docx: 'Word (.docx)', odt: 'OpenDocument text (.odt)',
  html: 'Web page', mhtml: 'Web archive (.mhtml)', txt: 'Plain text', md: 'Markdown', pdf: 'PDF', rtf: 'Rich text (.rtf)', zip: 'Zip',
};

function newBook(fileName, format, size) {
  return {
    fileName, format, size: size || 0,
    meta: { title: '', authors: [], language: '', publisher: '', date: '', description: '', series: '', seriesIndex: '', identifier: '', subjects: [], rights: '' },
    suggestions: { title: [], authors: [], language: [] },
    chapters: [], resources: {}, styles: [], cover: null, toc: null,
    issues: [], locked: null, unreadable: null, fixedLayout: false, rtl: false,
    keepLook: false, encoding: null,
  };
}
function addIssue(book, code, level, title, detail, extra) {
  const existing = book.issues.find((x) => x.code === code);
  if (existing) { existing.count = (existing.count || 1) + 1; return existing; }
  const issue = Object.assign({ code, level, title, detail: detail || '', fixed: level === 'note' ? undefined : true, count: 1 }, extra || {});
  book.issues.push(issue);
  return issue;
}
function suggest(book, field, value, from) {
  value = squash(value);
  if (!value) return;
  const list = book.suggestions[field];
  if (!list.some((s) => s.value.toLowerCase() === value.toLowerCase())) list.push({ value, from });
}
function own(obj, key) { return Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : undefined; }
function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
function are(n) { return n === 1 ? 'is' : 'are'; }
function were(n) { return n === 1 ? 'was' : 'were'; }
function sizeText(n) { return n < 1024 ? n + ' bytes' : n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }

// ---------------------------------------------------------------- language

const LANG_NAMES = { en: 'English', cs: 'Czech', sk: 'Slovak', de: 'German', fr: 'French', es: 'Spanish', it: 'Italian', pl: 'Polish', nl: 'Dutch', pt: 'Portuguese', hu: 'Hungarian', ru: 'Russian', uk: 'Ukrainian', sv: 'Swedish', da: 'Danish', ro: 'Romanian', hr: 'Croatian', zh: 'Chinese', ja: 'Japanese' };
const STOPWORDS = {
  en: 'the of and to in is that it was for on with as he she you they at be this have from but not by had his her are we which were',
  cs: 'se na je že to jsem ale jak tak byl jako už jen pro které když po co si mi jsou není něco také protože by bylo jsme',
  sk: 'sa na je že to som ale ako tak bol už len pre ktoré keď po čo si mi sú nie niečo tiež pretože by bolo sme aj',
  de: 'der die und das ist nicht zu den von mit sich des auf für im dem ein eine er sie es auch als wird',
  fr: 'le la les de des et est un une que qui dans pour pas sur au ce il elle ne se du en plus',
  es: 'el la los las de que y en un una es por con para no se del lo al su como más pero',
  it: 'il la le di che e un una per non con del della in è si sono al lo gli anche',
  pl: 'i w się na nie z że to do jest jak ale co tak po od jego za dla już',
  nl: 'de het een en van is dat in op te zijn niet met voor er die aan ook',
  pt: 'o a os as de que e do da em um uma para com não se por mais na no',
  hu: 'a az és hogy nem egy is van meg de csak már mint el ki',
  ru: 'и в не на что с он я как это по но она они его так все было',
};
let STOPSETS = null;
function guessLanguage(text) {
  if (!STOPSETS) { STOPSETS = {}; for (const [k, v] of Object.entries(STOPWORDS)) STOPSETS[k] = new Set(v.split(' ')); }
  const words = String(text || '').toLowerCase().slice(0, 40000).match(/[\p{L}]+/gu) || [];
  if (words.length < 8) return null;
  const score = {};
  for (const w of words) for (const [k, s] of Object.entries(STOPSETS)) if (s.has(w)) score[k] = (score[k] || 0) + 1;
  const ranked = Object.entries(score).sort((a, b) => b[1] - a[1]);
  if (!ranked.length || ranked[0][1] < 3) return null;
  return { code: ranked[0][0], share: ranked[0][1] / words.length };
}
function langBase(code) { return String(code || '').toLowerCase().split(/[-_]/)[0]; }

// ---------------------------------------------------------------- typography: straight quotes to the quotes each language uses

const QUOTES = {
  en: ['\u201c', '\u201d', '\u2018', '\u2019'], nl: ['\u201c', '\u201d', '\u2018', '\u2019'], cs: ['\u201e', '\u201c', '\u201a', '\u2018'], sk: ['\u201e', '\u201c', '\u201a', '\u2018'],
  de: ['\u201e', '\u201c', '\u201a', '\u2018'], pl: ['\u201e', '\u201d', '\u201a', '\u2019'], hu: ['\u201e', '\u201d', '\u201a', '\u2019'], ro: ['\u201e', '\u201d', '\u201a', '\u2019'],
  hr: ['\u201e', '\u201c', '\u201a', '\u2018'], fr: ['\u00ab', '\u00bb', '\u2039', '\u203a'], es: ['\u00ab', '\u00bb', '\u201c', '\u201d'], it: ['\u00ab', '\u00bb', '\u201c', '\u201d'],
  pt: ['\u00ab', '\u00bb', '\u201c', '\u201d'], ru: ['\u00ab', '\u00bb', '\u201e', '\u201c'], uk: ['\u00ab', '\u00bb', '\u201e', '\u201c'], sv: ['\u201d', '\u201d', '\u2019', '\u2019'], da: ['\u00bb', '\u00ab', '\u203a', '\u2039'],
};
const BLOCKISH = new Set(['p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'td', 'th', 'dt', 'dd', 'figcaption', 'caption', 'blockquote', 'div', 'pre']);
// returns the number of quote marks changed
function smartQuotes(nodes, lang) {
  const q = own(QUOTES, langBase(lang)) || QUOTES.en;
  let changed = 0;
  const doBlock = (block) => {
    const texts = [];
    const collect = (n) => { for (const k of n.c) { if (k.t === 3) texts.push(k); else if (k.t === 1 && !BLOCKISH.has(k.n) && k.n !== 'code' && k.n !== 'pre') collect(k); } };
    collect(block);
    if (!texts.length) return;
    const all = texts.map((t) => t.v).join('');
    if (!/["']/.test(all)) return;
    let out = '';
    let openDouble = false;
    for (let i = 0; i < all.length; i++) {
      const ch = all[i];
      const prev = i ? all[i - 1] : ' ';
      const next = all[i + 1] || ' ';
      if (ch === '"') {
        const opening = /[\s(\[{\u2014\u2013\u00a0/-]/.test(prev) || i === 0;
        const use = opening && !(openDouble && /[\s.,;:!?)]/.test(next)) ? q[0] : q[1];
        openDouble = use === q[0];
        out += use; changed++;
      } else if (ch === "'") {
        if (/[\p{L}\p{N}]/u.test(prev) && /[\p{L}]/u.test(next)) out += '\u2019';
        else if (/[\s(\[{\u2014\u2013\u00a0"\u201c\u201e\u00ab]/.test(prev) || i === 0) out += q[2];
        else out += q[3] === '\u2018' ? '\u2019' : q[3];
        changed++;
      } else out += ch;
    }
    let p = 0;
    for (const t of texts) { const len = t.v.length; t.v = out.slice(p, p + len); p += len; }
  };
  const visit = (list) => {
    for (const n of list) {
      if (n.t !== 1) continue;
      if (n.n === 'pre' || n.n === 'code') continue;
      const hasBlockKids = n.c.some((k) => k.t === 1 && BLOCKISH.has(k.n));
      if (BLOCKISH.has(n.n) && !hasBlockKids) doBlock(n); else visit(n.c);
    }
  };
  visit(nodes);
  return changed;
}

// ---------------------------------------------------------------- titles and names

const SMALL_WORDS = new Set('a an and as at but by for from in into nor of on or over the to up with via'.split(' '));
function isShouting(s) { const letters = s.replace(/[^\p{L}]/gu, ''); return letters.length > 3 && letters === letters.toUpperCase() && letters !== letters.toLowerCase(); }
// proper nouns: words the text writes with a capital in the middle of a sentence and never in lower case
function properNouns(text) {
  const caps = new Set(), low = new Set();
  const re = /([.!?\u2026"\u201c\u201e\u00bb]\s*|^\s*)?(\p{L}[\p{L}'\u2019-]*)/gu;
  let m;
  while ((m = re.exec(String(text || '').slice(0, 60000)))) {
    const w = m[2];
    const key = w.toLocaleLowerCase();
    if (w[0] !== w[0].toLocaleLowerCase() && w.slice(1) === w.slice(1).toLocaleLowerCase()) { if (m[1] === undefined) caps.add(key); }
    else if (w === key) low.add(key);
  }
  return new Set(Array.from(caps).filter((k) => !low.has(k)));
}
function niceCase(s, lang, proper) {
  s = squash(s);
  if (!isShouting(s)) return s;
  const lower = s.toLocaleLowerCase(lang || 'en');
  const cap = (w) => w.charAt(0).toLocaleUpperCase(lang || 'en') + w.slice(1);
  const words = lower.split(' ');
  if (langBase(lang) && langBase(lang) !== 'en') return words.map((w, i) => (i === 0 || (proper && proper.has(w.replace(/[^\p{L}'\u2019-]/gu, ''))) ? cap(w) : w)).join(' ');
  return words.map((w, i) => (i && SMALL_WORDS.has(w) ? w : cap(w))).join(' ');
}
function looksLikeFileName(t) {
  t = String(t || '').trim();
  if (!t) return true;
  return /_|\.(docx?|epub|pdf|txt|html?|mobi|azw3?|fb2|rtf|odt)$/i.test(t) || /\b(final|draft|copy|v\d+|version \d+)\b/i.test(t) || /^(untitled|document\d*|microsoft word|book\d*|new document|unknown)$/i.test(t);
}
function titleFromFileName(name) {
  let t = String(name || '').replace(/\.[A-Za-z0-9]{1,5}$/, '').replace(/\.fb2$/i, '');
  t = t.replace(/[_]+/g, ' ').replace(/\s*[-(]?\b(final|draft|copy|v\d+)\b\)?/gi, '').replace(/(\S)-(?=\S)/g, '$1 ');
  t = squash(t);
  if (!t) return '';
  return t.charAt(0).toUpperCase() + t.slice(1);
}
const ORG_WORDS = /\b(society|union|club|ltd|limited|plc|university|college|press|council|committee|association|team|group|department|school|trust|inc|llc|gmbh)\b|\bs\.\s?r\.\s?o\./i;
const PARTICLES = new Set(['van', 'von', 'de', 'der', 'den', 'da', 'di', 'du', 'la', 'le', 'del', 'della', 'ter', 'ten', 'af', 'al', 'bin', 'ibn']);
function authorSort(name) {
  name = squash(name);
  if (!name || ORG_WORDS.test(name) || name.includes(',')) return name;
  const parts = name.split(' ');
  if (parts.length < 2) return name;
  let suffix = '';
  if (/^(jr\.?|sr\.?|ii|iii|iv|phd|obe|mbe)$/i.test(parts[parts.length - 1])) suffix = ', ' + parts.pop();
  if (parts.length < 2) return name;
  // the surname is the last word; particles such as van der or de follow the given names, as library catalogues file them
  const surname = parts[parts.length - 1];
  let k = parts.length - 1;
  while (k > 1 && PARTICLES.has(parts[k - 1].toLowerCase())) k--;
  return surname + ', ' + parts.slice(0, k).concat(parts.slice(k, parts.length - 1)).join(' ') + suffix;
}
function splitAuthors(s) {
  return String(s || '').split(/\s*(?:;|&|\band\b|\ba\b(?=\s+[A-ZČŠŽŘ]))\s*/).map(squash).filter((x) => x && !/^(unknown|anonymous|neznámý|author)$/i.test(x));
}

// ---------------------------------------------------------------- chapters

function chapterTitleFrom(nodes) {
  const h = findIn(nodes, (x) => /^h[1-4]$/.test(x.n));
  if (h) return squash(textOf(h).trim().replace(/\s*\n\s*/g, ': '));
  return '';
}
function findIn(nodes, pred) { for (const n of nodes) { if (n.t !== 1) continue; if (pred(n)) return n; const f = find(n, pred); if (f) return f; } return null; }
function nodesText(nodes) { return nodes.map(textOf).join(' '); }
function countWords(s) { const m = String(s).match(/[\p{L}\p{N}]+(?:['\u2019-][\p{L}\p{N}]+)*/gu); return m ? m.length : 0; }
function chapterWords(ch) { if (ch._words === undefined) ch._words = countWords(nodesText(ch.nodes)); return ch._words; }
function makeChapter(title, nodes, extra) { return Object.assign({ title: squash(title) || '', nodes: nodes || [] }, extra || {}); }
function hasContent(nodes) {
  return nodes.some((n) => (n.t === 3 && n.v.trim()) || (n.t === 1 && (n.n === 'img' || n.n === 'hr' || n.n === 'table' || hasContent(n.c))));
}
function serializedSize(ch) { return utf8Encode(serialize(ch.nodes)).length; }

function bookStats(book) {
  let words = 0, images = 0;
  for (const ch of book.chapters) {
    words += chapterWords(ch);
    walk(el('#', {}, ch.nodes), (x) => { if (x.t === 1 && x.n === 'img') images++; });
  }
  return { words, chapters: book.chapters.length, images, minutes: Math.max(1, Math.round(words / 230)) };
}

// splitting: at headings inside a chapter, or between paragraphs when one file is too big for older readers
// wrapper divs and sections are opened up, so headings inside them can start new chapters
function topLevel(nodes) {
  let top = nodes;
  for (let d = 0; d < 4; d++) {
    const els = top.filter((n) => n.t === 1);
    if (!els.length || !els.every((n) => (n.n === 'div' || n.n === 'section') && !/poem|stanza|epigraph/.test(n.a.class || ''))) break;
    if (top.some((n) => n.t === 3 && n.v.trim())) break;
    top = els.flatMap((n) => n.c);
  }
  return top;
}
function splitAtHeadings(ch) {
  const parts = [];
  let cur = [];
  const top = topLevel(ch.nodes);
  for (const n of top) {
    if (n.t === 1 && /^h[12]$/.test(n.n) && cur.some((x) => x.t === 1)) { parts.push(cur); cur = []; }
    cur.push(n);
  }
  if (cur.length) parts.push(cur);
  if (parts.length < 2) return null;
  return parts.map((p, i) => makeChapter(chapterTitleFrom(p) || (i ? ch.title + ' (' + (i + 1) + ')' : ch.title), p));
}
function splitBySize(ch, maxBytes) {
  if (serializedSize(ch) <= maxBytes) return [ch];
  const viaHeadings = splitAtHeadings(ch);
  if (viaHeadings && viaHeadings.every((c) => serializedSize(c) <= maxBytes)) return viaHeadings;
  const top = ch.nodes.length === 1 && ch.nodes[0].t === 1 && ch.nodes[0].n === 'div' && ch.nodes[0].c.length > 4 ? ch.nodes[0].c : ch.nodes;
  const parts = [];
  let cur = [], size = 0;
  for (const n of top) {
    const s = utf8Encode(serialize(n)).length;
    if (cur.length && size + s > maxBytes * 0.9) { parts.push(cur); cur = []; size = 0; }
    cur.push(n); size += s;
  }
  if (cur.length) parts.push(cur);
  return parts.map((p, i) => makeChapter(i ? ch.title + ' (continued)' : ch.title, p, { continued: i > 0 }));
}

// ---------------------------------------------------------------- editing the reading order

function moveChapter(book, i, by) {
  const j = i + by;
  if (j < 0 || j >= book.chapters.length) return false;
  const [c] = book.chapters.splice(i, 1);
  book.chapters.splice(j, 0, c);
  book.toc = null;
  return true;
}
function dropChapter(book, i) { const [c] = book.chapters.splice(i, 1); book.toc = null; return c; }
function mergeWithNext(book, i) {
  if (i + 1 >= book.chapters.length) return false;
  const a = book.chapters[i], b = book.chapters[i + 1];
  a.nodes = a.nodes.concat(b.nodes);
  a._words = undefined;
  book.chapters.splice(i + 1, 1);
  book.toc = null;
  return true;
}
function splitChapter(book, i) {
  const parts = splitAtHeadings(book.chapters[i]);
  if (!parts) return false;
  book.chapters.splice(i, 1, ...parts);
  book.toc = null;
  return true;
}

// several books, or reading-list pieces, bound into one volume
function bindBooks(books, meta) {
  const out = newBook((meta && meta.title ? meta.title : 'Reading pack') + '.epub', 'bound', 0);
  out.meta = Object.assign(out.meta, { title: 'Reading pack', authors: [], language: '' }, meta || {});
  const langs = {};
  books.forEach((b, bi) => {
    const prefix = 'b' + (bi + 1) + '-';
    const remap = (href) => (href && b.resources[href] ? prefix + href : href);
    for (const [href, r] of Object.entries(b.resources)) out.resources[prefix + href] = r;
    const retarget = (nodes) => { for (const n of nodes) walk(n, (x) => { if (x.t === 1 && x.n === 'img' && x.a.src) x.a.src = remap(x.a.src); }); };
    b.chapters.forEach((ch, ci) => {
      const nodes = JSON.parse(JSON.stringify(ch.nodes));
      retarget(nodes);
      const c = makeChapter(ch.title, nodes, { part: b.meta.title || b.fileName, partIndex: bi, chapterInPart: ci, key: prefix + (ch.key || ci) });
      if (ci === 0 && b.chapters.length > 1) c.partStart = true;
      if (b.chapters.length === 1) { c.part = null; c.title = b.meta.title || ch.title; }
      // ids and links get the book's prefix so two books' "chapter1" anchors never collide
      walk(el('#', {}, c.nodes), (x) => {
        if (x.t !== 1) return;
        if (x.a.id) x.a.id = prefix + x.a.id;
        if (x.n === 'a' && x.a.href) {
          const h = x.a.href;
          if (h.startsWith('#')) x.a.href = '#' + prefix + h.slice(1);
          else if (h.startsWith('@')) { const k = h.indexOf('#'); x.a.href = '@' + prefix + (k < 0 ? h.slice(1) : h.slice(1, k) + '#' + prefix + h.slice(k + 1)); }
        }
      });
      out.chapters.push(c);
    });
    for (const s of b.styles) out.styles.push(s);
    const l = langBase(b.meta.language);
    if (l) langs[l] = (langs[l] || 0) + bookStats(b).words;
    if (!out.cover && b.cover && bi === 0) out.cover = prefix + b.cover;
  });
  if (!out.meta.authors.length) {
    const seen = new Set();
    for (const b of books) for (const a of b.meta.authors) if (!seen.has(a.name.toLowerCase())) { seen.add(a.name.toLowerCase()); out.meta.authors.push({ name: a.name, sort: a.sort }); }
  }
  const topLang = Object.entries(langs).sort((a, b) => b[1] - a[1])[0];
  if (!out.meta.language && topLang) out.meta.language = topLang[0];
  out.bound = books.map((b) => b.fileName);
  addIssue(out, 'bound', 'note', `Bound ${plural(books.length, 'file')} into one book`, books.map((b) => b.meta.title || b.fileName).join('; '));
  return out;
}

// ---------------------------------------------------------------- contents

function ensureId(node, want) { if (!node.a.id) node.a.id = want; return node.a.id; }
function buildToc(book) {
  if (book.toc && book.toc.length) return book.toc;
  const toc = [];
  let lastPart = null;
  book.chapters.forEach((ch, i) => {
    if (ch.part && ch.part !== lastPart && ch.partStart) { toc.push({ title: ch.part, ch: i, anchor: null, level: 1, part: true }); lastPart = ch.part; }
    if (ch.continued) return;
    if (ch.part && ch.partStart && squash(ch.title).toLowerCase() === squash(ch.part).toLowerCase()) return;
    toc.push({ title: ch.title || 'Section ' + (i + 1), ch: i, anchor: null, level: ch.part ? 2 : 1 });
    // a long chapter with several subheadings gets them listed too
    const subs = [];
    for (const n of ch.nodes) walk(n, (x) => { if (x.t === 1 && /^h[23]$/.test(x.n)) subs.push(x); });
    if (subs.length >= 2 && chapterWords(ch) > 600) subs.forEach((h, k) => toc.push({ title: squash(textOf(h)), ch: i, anchor: ensureId(h, 'sec' + (i + 1) + '-' + (k + 1)), level: (ch.part ? 3 : 2) }));
  });
  return toc;
}
