// ---------------------------------------------------------------- named entities (the ones e-books and saved pages actually use)

const ENTITIES = (() => {
  const e = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
  const a0 = 'nbsp iexcl cent pound curren yen brvbar sect uml copy ordf laquo not shy reg macr deg plusmn sup2 sup3 acute micro para middot cedil sup1 ordm raquo frac14 frac12 frac34 iquest'.split(' ');
  a0.forEach((n, i) => { e[n] = String.fromCharCode(0xA0 + i); });
  const c0 = 'Agrave Aacute Acirc Atilde Auml Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml ETH Ntilde Ograve Oacute Ocirc Otilde Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN szlig agrave aacute acirc atilde auml aring aelig ccedil egrave eacute ecirc euml igrave iacute icirc iuml eth ntilde ograve oacute ocirc otilde ouml divide oslash ugrave uacute ucirc uuml yacute thorn yuml'.split(' ');
  c0.forEach((n, i) => { e[n] = String.fromCharCode(0xC0 + i); });
  const more = {
    OElig: 0x152, oelig: 0x153, Scaron: 0x160, scaron: 0x161, Yuml: 0x178, fnof: 0x192, circ: 0x2C6, tilde: 0x2DC, ensp: 0x2002, emsp: 0x2003, thinsp: 0x2009,
    zwnj: 0x200C, zwj: 0x200D, lrm: 0x200E, rlm: 0x200F, ndash: 0x2013, mdash: 0x2014, lsquo: 0x2018, rsquo: 0x2019, sbquo: 0x201A, ldquo: 0x201C,
    rdquo: 0x201D, bdquo: 0x201E, dagger: 0x2020, Dagger: 0x2021, bull: 0x2022, hellip: 0x2026, permil: 0x2030, prime: 0x2032, Prime: 0x2033,
    lsaquo: 0x2039, rsaquo: 0x203A, oline: 0x203E, euro: 0x20AC, trade: 0x2122, larr: 0x2190, uarr: 0x2191, rarr: 0x2192, darr: 0x2193, harr: 0x2194,
    minus: 0x2212, infin: 0x221E, ne: 0x2260, le: 0x2264, ge: 0x2265, asymp: 0x2248, hearts: 0x2665, diams: 0x2666, spades: 0x2660, clubs: 0x2663,
    Ccaron: 0x10C, ccaron: 0x10D, Dcaron: 0x10E, dcaron: 0x10F, Ecaron: 0x11A, ecaron: 0x11B, Lacute: 0x139, lacute: 0x13A, Lcaron: 0x13D, lcaron: 0x13E,
    Ncaron: 0x147, ncaron: 0x148, Racute: 0x154, racute: 0x155, Rcaron: 0x158, rcaron: 0x159, Tcaron: 0x164, tcaron: 0x165, Uring: 0x16E, uring: 0x16F,
    Zcaron: 0x17D, zcaron: 0x17E, Lstrok: 0x141, lstrok: 0x142, Zdot: 0x17B, zdot: 0x17C, Sacute: 0x15A, sacute: 0x15B, Zacute: 0x179, zacute: 0x17A,
    Aogon: 0x104, aogon: 0x105, Eogon: 0x118, eogon: 0x119, Cacute: 0x106, cacute: 0x107, Nacute: 0x143, nacute: 0x144, Odblac: 0x150, odblac: 0x151,
    Udblac: 0x170, udblac: 0x171, alpha: 0x3B1, beta: 0x3B2, gamma: 0x3B3, delta: 0x3B4, pi: 0x3C0, sigma: 0x3C3, mu: 0x3BC, Omega: 0x3A9,
    check: 0x2713, star: 0x2606, starf: 0x2605, half: 0xBD, nbhy: 0x2011, hyphen: 0x2010, numsp: 0x2007, puncsp: 0x2008, hairsp: 0x200A,
  };
  for (const [k, v] of Object.entries(more)) e[k] = String.fromCodePoint(v);
  return e;
})();
const XML_ENTITIES = new Set(['amp', 'lt', 'gt', 'quot', 'apos']);
const WIN1252_C1 = [0x20AC, 0x81, 0x201A, 0x192, 0x201E, 0x2026, 0x2020, 0x2021, 0x2C6, 0x2030, 0x160, 0x2039, 0x152, 0x8D, 0x17D, 0x8F, 0x90, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014, 0x2DC, 0x2122, 0x161, 0x203A, 0x153, 0x9D, 0x17E, 0x178];

function decodeEntities(s, stats) {
  if (s.indexOf('&') < 0) return s;
  return s.replace(/&(#[xX][0-9a-fA-F]+|#\d+|[A-Za-z][A-Za-z0-9]*);?/g, (m, body) => {
    if (body[0] === '#') {
      let cp = body[1] === 'x' || body[1] === 'X' ? parseInt(body.slice(2), 16) : parseInt(body.slice(1), 10);
      if (cp >= 0x80 && cp <= 0x9F) { cp = WIN1252_C1[cp - 0x80]; if (stats) stats.c1 = (stats.c1 || 0) + 1; }
      if (!cp || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return '\uFFFD';
      return String.fromCodePoint(cp);
    }
    if (Object.prototype.hasOwnProperty.call(ENTITIES, body)) {
      if (stats && !XML_ENTITIES.has(body)) stats.named.set(body, (stats.named.get(body) || 0) + 1);
      return ENTITIES[body];
    }
    if (stats) stats.unknown.set(body, (stats.unknown.get(body) || 0) + 1);
    return m;
  });
}

// ---------------------------------------------------------------- a forgiving parser for XML, XHTML and the HTML people actually save

const VOID = new Set(['br', 'img', 'hr', 'meta', 'link', 'input', 'col', 'area', 'base', 'wbr', 'source', 'param', 'embed', 'track', 'keygen', 'basefont', 'frame', 'mbp:pagebreak']);
const RAW = new Set(['script', 'style']);
const BLOCKS = new Set(['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'dl', 'table', 'blockquote', 'pre', 'section', 'article', 'aside', 'header', 'footer', 'nav', 'figure', 'hr', 'address', 'fieldset', 'form', 'main', 'center']);
const IMPLIED = { li: ['li'], dt: ['dt', 'dd'], dd: ['dt', 'dd'], tr: ['tr', 'td', 'th'], td: ['td', 'th'], th: ['td', 'th'], option: ['option'], thead: ['tbody', 'tfoot'], tbody: ['thead', 'tbody'], tfoot: ['thead', 'tbody'] };

function el(name, attrs, kids) { return { t: 1, n: name, a: attrs || {}, c: kids || [] }; }
function tx(v) { return { t: 3, v }; }

// returns { root, issues: { unclosed, mismatched, strayEnd, voidOpen, named (Map), unknown (Map), c1 }, decl }
function parseMarkup(src, opts) {
  opts = opts || {};
  const html = !!opts.html;
  const issues = { unclosed: 0, strayEnd: 0, voidOpen: 0, named: new Map(), unknown: new Map(), c1: 0 };
  const root = el('#root');
  const stack = [root];
  let decl = null;
  const top = () => stack[stack.length - 1];
  const lname = (n) => html ? n.toLowerCase() : n;
  const plain = (n) => n.toLowerCase().replace(/^[a-z0-9]+:(?=[a-z])/, (p) => (p === 'mbp:' ? p : ''));
  const closeTo = (i) => { for (let k = stack.length - 1; k > i; k--) issues.unclosed++; stack.length = i; };
  const openIdx = (pred) => { for (let i = stack.length - 1; i > 0; i--) if (pred(stack[i])) return i; return -1; };
  let i = 0;
  const n = src.length;
  let textStart = 0;
  const flushText = (end) => {
    if (end > textStart) {
      const raw = src.slice(textStart, end);
      const v = decodeEntities(raw, issues);
      const kids = top().c;
      const last = kids[kids.length - 1];
      if (last && last.t === 3) last.v += v; else kids.push(tx(v));
    }
  };
  while (i < n) {
    const lt = src.indexOf('<', i);
    if (lt < 0) break;
    const c = src[lt + 1];
    if (c === '!') {
      flushText(lt);
      if (src.startsWith('<!--', lt)) { const e = src.indexOf('-->', lt + 4); i = e < 0 ? n : e + 3; }
      else if (src.startsWith('<![CDATA[', lt)) {
        const e = src.indexOf(']]>', lt + 9);
        const v = src.slice(lt + 9, e < 0 ? n : e);
        top().c.push(tx(v));
        i = e < 0 ? n : e + 3;
      } else { const e = src.indexOf('>', lt); i = e < 0 ? n : e + 1; }
      textStart = i; continue;
    }
    if (c === '?') {
      flushText(lt);
      const e = src.indexOf('?>', lt);
      const body = src.slice(lt + 2, e < 0 ? n : e);
      if (/^xml\s/i.test(body)) decl = body;
      i = e < 0 ? n : e + 2; textStart = i; continue;
    }
    if (c === '/') {
      const m = /^<\/\s*([A-Za-z_][\w:.-]*)\s*>/.exec(src.slice(lt, lt + 200));
      if (!m) { i = lt + 1; continue; }
      flushText(lt);
      const name = lname(m[1]);
      const idx = openIdx((x) => x.n === name || (!html && plain(x.n) === plain(name)));
      if (idx > 0) closeTo(idx);
      else if (!VOID.has(plain(name))) issues.strayEnd++;
      i = lt + m[0].length; textStart = i; continue;
    }
    if (!/[A-Za-z_]/.test(c || '')) { i = lt + 1; continue; }
    // start tag
    let j = lt + 1;
    while (j < n && !/[\s/>]/.test(src[j])) j++;
    const name = lname(src.slice(lt + 1, j));
    const attrs = Object.create(null);
    let selfClose = false;
    for (;;) {
      while (j < n && /\s/.test(src[j])) j++;
      if (j >= n) break;
      if (src[j] === '>') { j++; break; }
      if (src[j] === '/' && src[j + 1] === '>') { selfClose = true; j += 2; break; }
      if (src[j] === '/' || src[j] === '"' || src[j] === "'" || src[j] === '=') { j++; continue; }
      let k = j;
      while (k < n && !/[\s=/>]/.test(src[k])) k++;
      const an = html ? src.slice(j, k).toLowerCase() : src.slice(j, k);
      j = k;
      while (j < n && /\s/.test(src[j])) j++;
      let val = '';
      if (src[j] === '=') {
        j++;
        while (j < n && /\s/.test(src[j])) j++;
        const q = src[j];
        if (q === '"' || q === "'") { const e = src.indexOf(q, j + 1); val = src.slice(j + 1, e < 0 ? n : e); j = e < 0 ? n : e + 1; }
        else { let e = j; while (e < n && !/[\s>]/.test(src[e])) e++; val = src.slice(j, e); j = e; }
      }
      if (an && !Object.prototype.hasOwnProperty.call(attrs, an)) attrs[an] = decodeEntities(val, issues);
    }
    flushText(lt);
    const pn = plain(name);
    if (html || opts.xhtml) {
      // implied closes, as browsers do; broken XHTML gets the same help
      if (BLOCKS.has(pn)) { const p = openIdx((x) => plain(x.n) === 'p'); if (p > 0 && openIdx((x) => ['table', 'li', 'blockquote', 'div', 'td'].includes(plain(x.n))) < p) { if (!html) issues.unclosed++; closeTo(p); } }
      if (Object.prototype.hasOwnProperty.call(IMPLIED, pn)) {
        const stopAt = pn === 'li' ? ['ul', 'ol'] : pn === 'tr' || pn === 'thead' || pn === 'tbody' || pn === 'tfoot' ? ['table'] : pn === 'td' || pn === 'th' ? ['tr'] : ['dl', 'select'];
        const boundary = openIdx((x) => stopAt.includes(plain(x.n)));
        const same = openIdx((x) => IMPLIED[pn].includes(plain(x.n)));
        if (same > boundary && same > 0) { if (!html) issues.unclosed++; closeTo(same); }
      }
    }
    const node = el(name, attrs);
    top().c.push(node);
    const isVoid = VOID.has(pn) && (html || opts.xhtml || pn === 'mbp:pagebreak');
    if (selfClose || isVoid) {
      if (isVoid && !selfClose && !html) {
        // <br></br> is fine in XHTML; a lone <br> is not
        const closer = new RegExp('^\\s*</' + name.replace(/[.:]/g, '\\$&') + '\\s*>');
        const m = closer.exec(src.slice(j, j + 60));
        if (m) j += m[0].length; else issues.voidOpen++;
      }
    } else if (RAW.has(pn) && (html || opts.xhtml)) {
      const re = new RegExp('</' + name + '\\s*>', 'i');
      const rest = src.slice(j);
      const m = re.exec(rest);
      const body = rest.slice(0, m ? m.index : rest.length);
      if (body) node.c.push(tx(body.replace(/^\s*<!\[CDATA\[|\]\]>\s*$/g, '')));
      j = m ? j + m.index + m[0].length : n;
    } else stack.push(node);
    i = j; textStart = i;
  }
  flushText(n);
  if (stack.length > 1) issues.unclosed += stack.length - 1;
  return { root, issues, decl };
}

// ---------------------------------------------------------------- walking the tree

function local(name) { const k = name.lastIndexOf(':'); return (k >= 0 ? name.slice(k + 1) : name).toLowerCase(); }
function kids(node, name) { return node.c.filter((k) => k.t === 1 && (!name || local(k.n) === name)); }
function kid(node, name) { return node.c.find((k) => k.t === 1 && local(k.n) === name) || null; }
function walk(node, fn, depth) {
  depth = depth || 0;
  if (fn(node, depth) === false) return;
  if (node.c) for (const k of node.c.slice()) walk(k, fn, depth + 1);
}
function findAll(node, pred) { const out = []; walk(node, (x) => { if (x !== node && x.t === 1 && pred(x)) out.push(x); }); return out; }
function find(node, pred) {
  let hit = null;
  walk(node, (x) => { if (hit) return false; if (x !== node && x.t === 1 && pred(x)) { hit = x; return false; } return true; });
  return hit;
}
function byName(node, name) { return find(node, (x) => local(x.n) === name); }
function allByName(node, name) { return findAll(node, (x) => local(x.n) === name); }
function attr(node, name) {
  if (!node || !node.a) return null;
  if (Object.prototype.hasOwnProperty.call(node.a, name)) return node.a[name];
  const ln = name.toLowerCase();
  for (const k of Object.keys(node.a)) if (local(k) === ln) return node.a[k];
  return null;
}
function textOf(node) {
  if (!node) return '';
  if (node.t === 3) return node.v;
  if (node.t !== 1) return '';
  const nm = local(node.n);
  if (nm === 'script' || nm === 'style') return '';
  let s = '';
  for (const k of node.c) s += textOf(k);
  if (nm === 'br') s += '\n';
  return s;
}
function squash(s) { return String(s || '').replace(/[\s\u00a0]+/g, ' ').trim(); }

// ---------------------------------------------------------------- writing XHTML back out, always well formed

function escText(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
function escAttr(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
const XHTML_VOID = new Set(['br', 'img', 'hr', 'col', 'meta', 'link', 'wbr', 'source']);
function serialize(node) {
  if (Array.isArray(node)) return node.map(serialize).join('');
  if (node.t === 3) return escText(node.v.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, ''));
  if (node.t !== 1) return '';
  if (node.n === '#root') return serialize(node.c);
  let s = '<' + node.n;
  for (const [k, v] of Object.entries(node.a)) if (v !== null && v !== undefined) s += ' ' + k + '="' + escAttr(v) + '"';
  if (XHTML_VOID.has(node.n)) return s + '/>';
  return s + '>' + serialize(node.c) + '</' + node.n + '>';
}

// ---------------------------------------------------------------- turning anyone's HTML into the small, safe set of tags a reader needs

const KEEP_TAGS = new Set(['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'ul', 'ol', 'li', 'dl', 'dt', 'dd', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'caption',
  'img', 'a', 'em', 'strong', 'i', 'b', 'u', 's', 'sub', 'sup', 'br', 'hr', 'span', 'figure', 'figcaption', 'pre', 'code', 'small', 'cite', 'q', 'abbr', 'section', 'aside', 'kbd', 'var', 'mark', 'del', 'ins', 'colgroup', 'col', 'dfn', 'samp', 'bdi', 'bdo', 'ruby', 'rt', 'rp', 'time', 'address', 'nav', 'header', 'footer', 'article', 'main']);
const DROP_TAGS = new Set(['script', 'style', 'noscript', 'iframe', 'object', 'embed', 'form', 'input', 'button', 'select', 'textarea', 'canvas', 'video', 'audio', 'head', 'meta', 'link', 'title', 'base', 'template', 'map', 'area', 'applet', 'frameset', 'frame', 'math', 'svg', 'dialog', 'label', 'option', 'datalist', 'output', 'progress', 'meter', 'guide']);
const RENAME = { center: 'div', tt: 'code', strike: 's', listing: 'pre', xmp: 'pre', plaintext: 'pre', acronym: 'abbr', big: 'span', main: 'div', article: 'div', header: 'div', footer: 'div', nav: 'div', address: 'p', time: 'span' };
const KEEP_EPUB_TYPES = /^(noteref|footnote|endnote|rearnote|note|footnotes|endnotes|pagebreak|bridgehead|epigraph|toc|landmarks)$/;

// ctx: { src(url) -> href|null, href(url) -> href|null, keepClass, notes: Map(kind -> count), idPrefix }
function sanitizeNodes(nodes, ctx) {
  const out = [];
  const bump = (k) => { if (ctx.notes) ctx.notes.set(k, (ctx.notes.get(k) || 0) + 1); };
  for (const node of nodes) {
    if (node.t === 3) { out.push(tx(node.v)); continue; }
    if (node.t !== 1) continue;
    let name = node.n.toLowerCase();
    if (name.startsWith('mbp:')) { if (name !== 'mbp:pagebreak') out.push(...sanitizeNodes(node.c, ctx)); continue; }
    if (name.includes(':') && name !== 'epub:switch') { out.push(...sanitizeNodes(node.c, ctx)); continue; }
    if (name === 'epub:switch') { const def = kid(node, 'default'); if (def) out.push(...sanitizeNodes(def.c, ctx)); continue; }
    if (name === 'svg') {
      // the usual cover wrapper: <svg><image xlink:href="..."/></svg>
      const im = byName(node, 'image');
      const href = im && (attr(im, 'xlink:href') || attr(im, 'href'));
      const s = href && ctx.src ? ctx.src(href) : null;
      if (s) { out.push(el('img', { src: s, alt: '' })); continue; }
      bump('drawing'); continue;
    }
    if (DROP_TAGS.has(name)) { if (name === 'script') bump('script'); else if (name === 'iframe' || name === 'video' || name === 'audio' || name === 'object' || name === 'embed') bump('media'); else if (name === 'form' || name === 'input' || name === 'button') bump('form'); else if (name === 'math') bump('formula'); continue; }
    if (Object.prototype.hasOwnProperty.call(RENAME, name)) {
      const was = name;
      name = RENAME[name];
      if (was === 'center') node.a = Object.assign({}, node.a, { class: ((node.a && node.a.class) || '') + ' centred' });
    }
    if (name === 'font' || name === 'blink' || name === 'marquee' || name === 'nobr' || name === 'body' || name === 'html' || (!KEEP_TAGS.has(name) && name !== 'image')) { out.push(...sanitizeNodes(node.c, ctx)); continue; }
    if (name === 'image') name = 'img';
    const a = {};
    const src = node.a || {};
    const id = src.id || (name === 'a' ? src.name : null);
    if (id) a.id = String(id).replace(/[^\w.-]/g, '_').replace(/^(?=[^A-Za-z_])/, 'x');
    const lang = src.lang || src['xml:lang'];
    if (lang && /^[A-Za-z]{2,3}(-[A-Za-z0-9]+)*$/.test(lang)) a['xml:lang'] = lang;
    if (src.dir === 'rtl' || src.dir === 'ltr') a.dir = src.dir;
    const et = src['epub:type'];
    if (et) { const kept = et.split(/\s+/).filter((t) => KEEP_EPUB_TYPES.test(t)).join(' '); if (kept) a['epub:type'] = kept; }
    let cls = [];
    if (ctx.keepClass && src.class) cls = String(src.class).split(/\s+/).filter((c) => /^[A-Za-z_][\w-]*$/.test(c));
    if (src.class && /\bcentred\b/.test(src.class)) cls.push('centred');
    if ((src.align || '').toLowerCase() === 'center') cls.push('centred');
    if ((src.align || '').toLowerCase() === 'right') cls.push('right');
    let wrapEm = false, wrapStrong = false;
    let style = '';
    if (src.style) {
      const st = String(src.style).toLowerCase();
      if (/text-align\s*:\s*center/.test(st)) cls.push('centred');
      if (/text-align\s*:\s*right/.test(st)) cls.push('right');
      if (/font-style\s*:\s*italic/.test(st)) wrapEm = true;
      if (/font-weight\s*:\s*(bold|[6-9]00)/.test(st)) wrapStrong = true;
      if (/font-variant\s*:\s*small-caps/.test(st)) cls.push('smallcaps');
      if (/display\s*:\s*none/.test(st)) { bump('hidden'); continue; }
      if (ctx.keepClass) { const cleaned = cleanCssDeclarations(src.style); if (cleaned.text) style = cleaned.text; }
    }
    if (name === 'img') {
      const s = src.src || src['xlink:href'] || src.href || src.recindex;
      const r = s && ctx.src ? ctx.src(s, src) : null;
      if (!r) { bump('missing-picture'); continue; }
      a.src = r;
      a.alt = squash(src.alt || '');
    }
    if (name === 'a') {
      const h = src.href || (src.filepos ? '#filepos' + parseInt(src.filepos, 10) : null);
      if (h) {
        const r = ctx.href ? ctx.href(h) : h;
        if (r) a.href = r; else if (!id) { out.push(...sanitizeNodes(node.c, ctx)); continue; }
      }
    }
    if ((name === 'td' || name === 'th')) { if (src.colspan && /^\d+$/.test(src.colspan)) a.colspan = src.colspan; if (src.rowspan && /^\d+$/.test(src.rowspan)) a.rowspan = src.rowspan; }
    if (name === 'ol' && src.start && /^\d+$/.test(src.start)) a.start = src.start;
    if ((name === 'abbr' || name === 'span' || name === 'a') && src.title) a.title = src.title;
    if (cls.length) a.class = Array.from(new Set(cls)).join(' ');
    if (style) a.style = style;
    if (name === 'span' && !a.class && !a.id && !a.style && !a['xml:lang'] && !wrapEm && !wrapStrong) { out.push(...sanitizeNodes(node.c, ctx)); continue; }
    let inner = name === 'img' || name === 'br' || name === 'hr' || name === 'col' ? [] : sanitizeNodes(node.c, ctx);
    if (wrapStrong) inner = [el('strong', {}, inner)];
    if (wrapEm) inner = [el('em', {}, inner)];
    if (name === 'span' && !a.class && !a.id && !a.style && !a['xml:lang']) { out.push(...inner); continue; }
    out.push(el(name, a, inner));
  }
  return out;
}

// ---------------------------------------------------------------- stylesheets: keep the book's look, take out what fights the reader

const CSS_FIGHTS = [
  { re: /^font-family$/, why: 'forced typefaces' },
  { re: /^font-size$/, test: (v) => /\d\s*(px|pt|pc|cm|mm|in)\b/.test(v), why: 'fixed text sizes' },
  { re: /^line-height$/, test: (v) => /\d\s*(px|pt|pc|cm|mm|in)\b/.test(v), why: 'fixed line spacing' },
  { re: /^(color|background|background-color|background-image)$/, test: (v) => !/^(inherit|transparent|none|initial)$/i.test(v.trim()), why: 'text and background colours that vanish on a black-and-white screen' },
  { re: /^position$/, test: (v) => /absolute|fixed/.test(v), why: 'pinned positions' },
  { re: /^(top|left|right|bottom|z-index)$/, why: 'pinned positions' },
  { re: /^(width|min-width)$/, test: (v) => /\d\s*(px|pt|cm|mm|in)\b/.test(v) && parseFloat(v) > 300, why: 'widths wider than a small screen' },
  { re: /^(height|min-height)$/, test: (v) => /\d\s*(px|pt|cm|mm|in)\b/.test(v) && parseFloat(v) > 300, why: 'fixed heights' },
  { re: /^margin(-left|-right)?$/, test: (v) => (v.match(/(\d+(\.\d+)?)\s*px/g) || []).some((x) => parseFloat(x) >= 30) || /(\d+(\.\d+)?)\s*(pt)/.test(v) && parseFloat(v) >= 24, why: 'wide fixed margins' },
  { re: /^padding(-left|-right)?$/, test: (v) => (v.match(/(\d+(\.\d+)?)\s*px/g) || []).some((x) => parseFloat(x) >= 30), why: 'wide fixed margins' },
  { re: /^-webkit-|^-moz-|^-ms-|^-o-/, test: () => false, why: '' },
];
function cleanCssDeclarations(block, removed) {
  const keep = [];
  for (const decl of String(block).split(';')) {
    const k = decl.indexOf(':');
    if (k < 0) continue;
    const prop = decl.slice(0, k).trim().toLowerCase();
    const val = decl.slice(k + 1).trim();
    if (!prop || !val) continue;
    if (/url\s*\(\s*['"]?\s*(https?:|\/\/)/i.test(val)) { if (removed) removed.add('pictures fetched from the internet'); continue; }
    const fight = CSS_FIGHTS.find((f) => f.re.test(prop) && (!f.test || f.test(val.toLowerCase())));
    if (fight && fight.why) { if (removed) removed.add(fight.why); continue; }
    keep.push(prop + ': ' + val);
  }
  return { text: keep.join('; ') };
}
// returns { css, removed: [reasons], fonts: [urls] }
function cleanCss(css, opts) {
  opts = opts || {};
  const removed = new Set();
  const fonts = [];
  let src = String(css || '').replace(/\/\*[\s\S]*?\*\//g, '');
  src = src.replace(/@import[^;]*;/gi, () => { removed.add('stylesheets fetched from elsewhere'); return ''; });
  src = src.replace(/@charset[^;]*;/gi, '');
  const out = [];
  // split into top-level rules, keeping @media and @font-face blocks whole
  let i = 0;
  while (i < src.length) {
    const open = src.indexOf('{', i);
    if (open < 0) break;
    const sel = src.slice(i, open).trim();
    let depth = 1, j = open + 1;
    while (j < src.length && depth) { if (src[j] === '{') depth++; else if (src[j] === '}') depth--; j++; }
    const body = src.slice(open + 1, j - 1);
    i = j;
    if (/^@font-face/i.test(sel)) {
      if (opts.keepFonts) { const u = body.match(/url\s*\(\s*['"]?([^'")]+)/i); if (u && !/^(https?:|\/\/)/i.test(u[1])) { fonts.push(u[1]); out.push(sel + ' {' + body + '}'); continue; } }
      removed.add('embedded typefaces');
      continue;
    }
    if (/^@media/i.test(sel)) {
      if (/amzn-kf8|amzn-mobi|print|screen and \(min-width/i.test(sel)) { continue; }
      const inner = cleanCss(body, opts);
      inner.removed.forEach((r) => removed.add(r));
      if (inner.css.trim()) out.push(sel + ' {\n' + inner.css + '}');
      continue;
    }
    if (/^@/.test(sel)) continue;
    const decls = cleanCssDeclarations(body, removed).text;
    if (decls) out.push(sel + ' { ' + decls + '; }');
  }
  return { css: out.join('\n') + (out.length ? '\n' : ''), removed: Array.from(removed), fonts };
}
