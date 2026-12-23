// ---------------------------------------------------------------- XML
//
// A small, forgiving XML reader and writer for the parts of Word, Excel and
// OpenDocument files. Elements are { n: name, a: [[attr, value], ...], c: [...] },
// text is a plain string, and anything else (declarations, comments, CDATA)
// is kept verbatim as { raw: '...' } so it is written back unchanged.

function decodeEntities(s) {
  if (s.indexOf('&') < 0) return s;
  return s.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|amp|lt|gt|quot|apos);/g, (m, e) => {
    if (e === 'amp') return '&';
    if (e === 'lt') return '<';
    if (e === 'gt') return '>';
    if (e === 'quot') return '"';
    if (e === 'apos') return "'";
    const code = e[1] === 'x' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return String.fromCodePoint(code);
  });
}

function parseXml(text) {
  const root = { n: '#document', a: [], c: [] };
  const stack = [root];
  let i = 0;
  const len = text.length;
  if (text.charCodeAt(0) === 0xFEFF) i = 1;
  while (i < len) {
    const lt = text.indexOf('<', i);
    if (lt < 0) { stack[stack.length - 1].c.push(decodeEntities(text.slice(i))); break; }
    if (lt > i) stack[stack.length - 1].c.push(decodeEntities(text.slice(i, lt)));
    if (text.startsWith('<!--', lt)) {
      const end = text.indexOf('-->', lt);
      const stop = end < 0 ? len : end + 3;
      stack[stack.length - 1].c.push({ raw: text.slice(lt, stop) });
      i = stop;
    } else if (text.startsWith('<![CDATA[', lt)) {
      const end = text.indexOf(']]>', lt);
      const stop = end < 0 ? len : end + 3;
      stack[stack.length - 1].c.push({ raw: text.slice(lt, stop) });
      i = stop;
    } else if (text[lt + 1] === '?' || text[lt + 1] === '!') {
      const end = text.indexOf('>', lt);
      const stop = end < 0 ? len : end + 1;
      stack[stack.length - 1].c.push({ raw: text.slice(lt, stop) });
      i = stop;
    } else if (text[lt + 1] === '/') {
      const end = text.indexOf('>', lt);
      const name = text.slice(lt + 2, end).trim();
      // close the matching element (and any left open inside it)
      for (let k = stack.length - 1; k > 0; k--) {
        if (stack[k].n === name) { stack.length = k; break; }
      }
      i = end < 0 ? len : end + 1;
    } else {
      // start tag: read the name and attributes, respecting quotes
      let j = lt + 1;
      while (j < len && !/[\s/>]/.test(text[j])) j++;
      const el = { n: text.slice(lt + 1, j), a: [], c: [] };
      let selfClose = false;
      for (;;) {
        while (j < len && /\s/.test(text[j])) j++;
        if (j >= len) break;
        if (text[j] === '>') { j++; break; }
        if (text[j] === '/' && text[j + 1] === '>') { selfClose = true; j += 2; break; }
        let k = j;
        while (k < len && !/[\s=/>]/.test(text[k])) k++;
        const an = text.slice(j, k);
        while (k < len && /\s/.test(text[k])) k++;
        let value = '';
        if (text[k] === '=') {
          k++;
          while (k < len && /\s/.test(text[k])) k++;
          const q = text[k];
          if (q === '"' || q === "'") {
            const end = text.indexOf(q, k + 1);
            value = decodeEntities(text.slice(k + 1, end < 0 ? len : end));
            k = end < 0 ? len : end + 1;
          } else {
            let e = k;
            while (e < len && !/[\s>]/.test(text[e])) e++;
            value = decodeEntities(text.slice(k, e));
            k = e;
          }
        }
        if (an) el.a.push([an, value]);
        else if (k === j) k++;
        j = k;
      }
      stack[stack.length - 1].c.push(el);
      if (!selfClose) stack.push(el);
      i = j;
    }
  }
  return root;
}

// XML 1.0 has no way to write most control characters
const NOT_XML = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g;
function escText(s) { return s.replace(NOT_XML, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
function escAttr(s) { return s.replace(NOT_XML, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;').replace(/\n/g, '&#10;').replace(/\r/g, '&#13;').replace(/\t/g, '&#9;'); }

function serializeXml(node) {
  const out = [];
  (function walk(n) {
    if (typeof n === 'string') { out.push(escText(n)); return; }
    if (n.raw !== undefined) { out.push(n.raw); return; }
    if (n.n === '#document') { n.c.forEach(walk); return; }
    out.push('<', n.n);
    for (const [k, v] of n.a) out.push(' ', k, '="', escAttr(v), '"');
    if (!n.c.length) { out.push('/>'); return; }
    out.push('>');
    n.c.forEach(walk);
    out.push('</', n.n, '>');
  })(node);
  return out.join('');
}

function el(name, attrs, children) { return { n: name, a: attrs || [], c: children || [] }; }
function isEl(n, name) { return n && typeof n === 'object' && n.n !== undefined && (name === undefined || n.n === name); }
function attr(n, name) {
  if (!n || !n.a) return null;
  for (const [k, v] of n.a) if (k === name) return v;
  return null;
}
function setAttr(n, name, value) {
  for (const pair of n.a) if (pair[0] === name) { pair[1] = value; return; }
  n.a.push([name, value]);
}
function removeAttr(n, name) { n.a = n.a.filter((p) => p[0] !== name); }
function child(n, name) { return n && n.c ? n.c.find((x) => isEl(x, name)) || null : null; }
function children(n, name) { return n && n.c ? n.c.filter((x) => isEl(x, name)) : []; }
// every element with this name, depth first, in document order
function findAll(n, name, out) {
  out = out || [];
  if (!n || !n.c) return out;
  for (const x of n.c) {
    if (isEl(x)) {
      if (x.n === name) out.push(x);
      findAll(x, name, out);
    }
  }
  return out;
}
function textOf(n) {
  if (typeof n === 'string') return n;
  if (!n || !n.c) return '';
  return n.c.map(textOf).join('');
}
function clone(n) {
  if (typeof n === 'string') return n;
  if (n.raw !== undefined) return { raw: n.raw };
  return { n: n.n, a: n.a.map((p) => [p[0], p[1]]), c: n.c.map(clone) };
}
