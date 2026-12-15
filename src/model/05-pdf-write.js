// Writing PDFs: copy what is needed out of the originals, merge anything that appears twice, and
// save it all in the compact form (object streams) that every reader since 2003 understands.

const deflate = (bytes, level = 6) => fflate.zlibSync(bytes, { level });

function formatNumber(n) {
  if (Number.isInteger(n)) return String(n);
  if (!Number.isFinite(n)) return '0';
  if (Math.abs(n) < 0.01) return n.toFixed(10).replace(/0+$/, '').replace(/\.$/, '').replace(/^-0$/, '0');
  return n.toFixed(5).replace(/0+$/, '').replace(/\.$/, '').replace(/^-0$/, '0');
}
function formatName(name) {
  return '/' + name.replace(/[^!-~]|[()<>[\]{}/%#]/g, (c) => `#${(c.charCodeAt(0) & 255).toString(16).padStart(2, '0')}`);
}
function formatString(s) {
  if (/^[\x20-\x7e\n]*$/.test(s)) return `(${s.replace(/[\\()]/g, '\\$&')})`;
  let h = '';
  for (let i = 0; i < s.length; i++) h += (s.charCodeAt(i) & 255).toString(16).padStart(2, '0');
  return `<${h}>`;
}

class Builder {
  constructor() { this.objs = []; this.own = new Set(); this.memo = new Map(); this.pageOf = new Map(); this.notes = []; }

  add(v, own = false) { this.objs.push(v); if (own) this.own.add(this.objs.length); return new Ref(this.objs.length, 0); }
  at(ref) { return this.objs[ref.num - 1]; }
  packed(bytes, dict) {
    const raw = deflate(bytes, 9);
    if (raw.length < bytes.length) { dict.set('Filter', N('FlateDecode')); return new Stream(dict, raw); }
    return new Stream(dict, bytes);
  }

  // Copy a value out of a source document. Links back to pages are cut (pages are copied on purpose,
  // one at a time), otherwise one page would drag its whole document along.
  take(doc, v) {
    let memo = this.memo.get(doc);
    if (!memo) { memo = new Map(); this.memo.set(doc, memo); }
    const queue = [];
    const copy = (x) => {
      if (x instanceof Ref) {
        if (memo.has(x.num)) return memo.get(x.num);
        const target = doc.get(x);
        if (target === null) return null;
        if (target instanceof Map && (isName(target.get('Type'), 'Page') || isName(target.get('Type'), 'Pages') || isName(target.get('Type'), 'Catalog'))) return null;
        const ref = this.add(null);
        memo.set(x.num, ref);
        queue.push([ref, target]);
        return ref;
      }
      if (Array.isArray(x)) return x.map(copy);
      if (x instanceof Map) {
        const m = new Map();
        for (const [k, y] of x) if (!SKIP_KEYS.has(k)) m.set(k, copy(y));
        return m;
      }
      if (x instanceof Stream) {
        const m = new Map();
        for (const [k, y] of x.dict) if (!SKIP_KEYS.has(k) && k !== 'Length') m.set(k, copy(y));
        const s = new Stream(m, null);
        s.from = x;
        return s;
      }
      return x;
    };
    const out = copy(v);
    while (queue.length) { const [ref, target] = queue.pop(); this.objs[ref.num - 1] = copy(target); }
    return out;
  }

  static rawOf(s) { return s.raw === null && s.from ? s.from.raw : s.raw; }

  text(v, refs) {
    if (v === null || v === undefined) return 'null';
    if (v === true) return 'true';
    if (v === false) return 'false';
    if (typeof v === 'number') return formatNumber(v);
    if (v instanceof Name) return formatName(v.name);
    if (v instanceof Str) return formatString(v.s);
    if (v instanceof Ref) { const r = refs(v.num); return r ? `${r} 0 R` : 'null'; }
    if (Array.isArray(v)) return `[${v.map((x) => this.text(x, refs)).join(' ')}]`;
    if (v instanceof Map) {
      let out = '<<';
      for (const [k, x] of v) if (x !== null && x !== undefined) out += `${formatName(k)} ${this.text(x, refs)}`;
      return `${out}>>`;
    }
    return 'null';
  }

  // Objects that say exactly the same thing become one object: the same font in six files, the same
  // letterhead on forty pages.
  mergeTwins() {
    const rep = this.objs.map((_, i) => i + 1), find = (n) => { while (rep[n - 1] !== n) n = rep[n - 1]; return n; };
    let saved = 0;
    const hashes = new Map();
    for (let pass = 0; pass < 6; pass++) {
      const seen = new Map();
      let changed = 0;
      for (let i = 0; i < this.objs.length; i++) {
        const n = i + 1, v = this.objs[i];
        if (rep[i] !== n || this.own.has(n) || v === null || typeof v !== 'object' || (v instanceof Map && isName(v.get('Type'), 'OCG'))) continue;   // two layers with one name stay two
        let key;
        if (v instanceof Stream) {
          const raw = Builder.rawOf(v);
          if (!hashes.has(n)) hashes.set(n, `${raw.length}.${Core.quickHash(raw)}`);
          key = `s${hashes.get(n)}${this.text(v.dict, find)}`;
        } else key = this.text(v, find);
        if (seen.has(key)) {
          rep[i] = seen.get(key); changed++;
          if (v instanceof Stream) saved += Builder.rawOf(v).length;
        } else seen.set(key, n);
      }
      if (!changed) break;
    }
    this.find = find;
    return saved;
  }

  finish(rootRef, info) {
    const find = this.find || ((n) => n);
    const order = [], number = new Map(), stack = [rootRef.num, info ? info.num : 0].filter(Boolean).reverse();
    const visit = (v) => {
      if (v instanceof Ref) { const n = find(v.num); if (!number.has(n) && this.objs[n - 1] !== null) { number.set(n, 0); stack.push(n); } }
      else if (Array.isArray(v)) v.forEach(visit);
      else if (v instanceof Map) v.forEach(visit);
      else if (v instanceof Stream) v.dict.forEach(visit);
    };
    while (stack.length) { const n = find(stack.pop()); if (!number.get(n)) { number.set(n, order.length + 1); order.push(n); visit(this.objs[n - 1]); } }
    const refs = (n) => number.get(find(n)) || 0;
    const parts = [Core.bin('%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')];
    let off = parts[0].length;
    const put = (bytes) => { parts.push(bytes); off += bytes.length; };
    const rows = new Array(order.length + 1).fill(null), loose = [];
    for (const n of order) {
      const v = this.objs[n - 1], num = number.get(n);
      if (!(v instanceof Stream)) { loose.push([num, this.text(v, refs)]); continue; }
      const raw = Builder.rawOf(v);
      rows[num] = [1, off, 0];
      const d = new Map(v.dict); d.set('Length', raw.length);
      put(Core.bin(`${num} 0 obj\n${this.text(d, refs)}\nstream\n`)); put(raw); put(Core.bin('\nendstream\nendobj\n'));
    }
    let next = order.length + 1;
    for (let i = 0; i < loose.length; i += 150) {
      const group = loose.slice(i, i + 150), num = next++;
      let head = '', body = '';
      group.forEach(([n, text], idx) => { head += `${n} ${body.length} `; body += `${text}\n`; rows[n] = [2, num, idx]; });
      const raw = deflate(Core.bin(head + body), 9);
      rows[num] = [1, off, 0];
      put(Core.bin(`${num} 0 obj\n<</Type/ObjStm/N ${group.length}/First ${head.length}/Filter/FlateDecode/Length ${raw.length}>>\nstream\n`)); put(raw); put(Core.bin('\nendstream\nendobj\n'));
    }
    const xnum = next++, start = off;
    rows[xnum] = [1, off, 0];
    const wide = new Uint8Array(next * 7);
    for (let n = 0; n < next; n++) {
      const r = rows[n] || [0, 0, n === 0 ? 65535 : 0], p = n * 7;
      wide[p] = r[0];
      wide[p + 1] = (r[1] / 16777216) & 255; wide[p + 2] = (r[1] >>> 16) & 255; wide[p + 3] = (r[1] >>> 8) & 255; wide[p + 4] = r[1] & 255;
      wide[p + 5] = (r[2] >> 8) & 255; wide[p + 6] = r[2] & 255;
    }
    const id = Core.str(Core.md5(Core.concat(parts.slice(0, 400).map((p) => p.subarray(0, 4096)))));
    const raw = deflate(wide, 9);
    put(Core.bin(`${xnum} 0 obj\n<</Type/XRef/Size ${next}/W[1 4 2]/Root ${refs(rootRef.num)} 0 R${info ? `/Info ${refs(info.num)} 0 R` : ''}/ID[${formatString(id)}${formatString(id)}]/Filter/FlateDecode/Length ${raw.length}>>\nstream\n`));
    put(raw); put(Core.bin(`\nendstream\nendobj\nstartxref\n${start}\n%%EOF\n`));
    return Core.concat(parts);
  }
}
// Things that only make sense inside the original file, or that carry private editing data.
const SKIP_KEYS = new Set(['Parent', 'StructParent', 'StructParents', 'PieceInfo', 'LastModified', 'Thumb', 'Metadata', 'OPI', 'IRT', 'Popup', 'Prev', 'Next']);

// ---- putting pages together --------------------------------------------------------------------

function turnMatrix(box, turn) {                          // page box to an upright box at the origin
  const w = box[2] - box[0], h = box[3] - box[1];
  const m = turn === 90 ? [0, -1, 1, 0, 0, w] : turn === 180 ? [-1, 0, 0, -1, w, h] : turn === 270 ? [0, 1, -1, 0, h, 0] : Mat.id;
  return { m: Mat.mul([1, 0, 0, 1, -box[0], -box[1]], m), w: turn % 180 ? h : w, h: turn % 180 ? w : h };
}

// A cut is given as fractions of the page as it is read, from the top left; pages think otherwise.
function cropBox(src, [x0, y0, x1, y1]) {
  const t = turnMatrix(src.box, src.rotate), m = t.m, det = m[0] * m[3] - m[1] * m[2];
  const back = [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det];
  return Mat.box(back, [x0 * t.w, (1 - y1) * t.h, x1 * t.w, (1 - y0) * t.h]);
}

// Where an annotation's drawing lands on the page (PDF 32000-1, 12.5.5).
function appearance(doc, annot) {
  const ap = doc.get(annot.get('AP'));
  let nRef = ap instanceof Map ? ap.get('N') : null, n = doc.get(nRef);
  if (n instanceof Map) {
    const as = doc.get(annot.get('AS'));
    nRef = as instanceof Name ? n.get(as.name) : null; n = doc.get(nRef);
  }
  const r = doc.get(annot.get('Rect'));
  if (!(n instanceof Stream) || !Array.isArray(r)) return null;
  const rect = r.map((x) => doc.get(x)), R = [Math.min(rect[0], rect[2]), Math.min(rect[1], rect[3]), Math.max(rect[0], rect[2]), Math.max(rect[1], rect[3])];
  const bb = (doc.get(n.dict.get('BBox')) || []).map((x) => doc.get(x)), mt = (doc.get(n.dict.get('Matrix')) || Mat.id).map((x) => doc.get(x));
  if (bb.length < 4) return null;
  const b = Mat.box(mt, bb), sx = (R[2] - R[0]) / ((b[2] - b[0]) || 1), sy = (R[3] - R[1]) / ((b[3] - b[1]) || 1);
  return { ref: nRef, stream: n, m: [sx, 0, 0, sy, R[0] - b[0] * sx, R[1] - b[1] * sy] };
}

const HIDDEN = 2, NOVIEW = 32;

// Build the finished file. `pages` is the layout from Plan.layout; `docs` maps file ids to PdfDocs.
function assemble(docs, pages, opts) {
  const out = new Builder(), fonts = { text: new TypeFace(opts.fonts.text, 'HankenGrotesk-Medium'), bold: new TypeFace(opts.fonts.bold, 'HankenGrotesk-Bold') };
  const refs = pages.map(() => out.add(null, true)), tree = out.add(null, true), usedFonts = new Set();
  const where = new Map();                                // which output page shows this source page
  pages.forEach((p, i) => { if (p.kind === 'page') { const k = `${p.file}/${p.index}`; if (!where.has(k)) where.set(k, i); } });
  const layers = [], off = [], usedDocs = new Set();
  const num = formatNumber, mat = (m) => m.map(num).join(' ');

  const destPage = (doc, fileId, d) => {
    d = doc.get(d);
    if (d instanceof Name || d instanceof Str) d = namedDest(doc, d instanceof Name ? d.name : d.s);
    if (d instanceof Map) d = doc.get(d.get('D'));
    if (!Array.isArray(d)) return -1;
    const target = d[0] instanceof Ref ? doc.pages().findIndex((p) => p.ref && p.ref.num === d[0].num) : isNum(d[0]) ? d[0] : -1;
    const i = where.get(`${fileId}/${target}`);
    return i === undefined ? -1 : i;
  };

  const stampText = (list) => {
    let s = '';
    for (let t of list) {
      if (t.rule) { s += `q ${num(t.weight || 0.6)} w ${num(t.ink ? 0.1 : 0.65)} G ${num(t.x)} ${num(t.y)} m ${num(t.x + t.rule)} ${num(t.y)} l S Q\n`; continue; }
      const face = t.bold ? 'bold' : 'text', f = fonts[face];
      usedFonts.add(face);
      if (t.wrap) { f.wrap(t.text, t.size, t.wrap).slice(0, 8).forEach((line, k) => { s += `BT 0.1 g /OPP${face} ${num(t.size)} Tf ${num(t.x)} ${num(t.y - k * t.size * 1.2)} Td ${f.hex(line)} Tj ET\n`; }); continue; }
      if (t.room) t = { ...t, text: f.fit(t.text, t.size, t.room) };
      const w = f.width(t.text, t.size), x = t.align === 'right' ? t.x - w : t.align === 'centre' ? t.x - w / 2 : t.x;
      s += `BT 0.1 g /OPP${face} ${num(t.size)} Tf ${num(x)} ${num(t.y)} Td ${f.hex(t.text)} Tj ET\n`;
    }
    return s;
  };
  // "NeedAppearances" means the drawings kept in the form may be out of date.
  const unsure = (doc) => { const f = doc.get(doc.get(doc.trailer.get('Root')).get('AcroForm')); return f instanceof Map && doc.get(f.get('NeedAppearances')) === true; };
  // Some programs fill in a form without drawing the answer, leaving that to whoever opens it.
  const fieldText = (doc, an) => {
    const up = (k) => { for (let d = an, n = 0; d instanceof Map && n < 8; d = doc.get(d.get('Parent')), n++) if (d.has(k)) return doc.get(d.get(k)); return null; };
    const v = up('V'), r = (doc.get(an.get('Rect')) || []).map((x) => doc.get(x));
    if (!(isName(up('FT'), 'Tx') || isName(up('FT'), 'Ch')) || !(v instanceof Str) || !textString(v).trim() || r.length < 4) return '';
    const lines = textString(v).split(/\r\n?|\n/), h = Math.abs(r[3] - r[1]), size = Math.max(6, Math.min(11, h * 0.62 / (h < 30 ? 1 : 2)));
    usedFonts.add('text');
    return lines.slice(0, 40).map((line, i) => `q BT 0.1 g /OPPtext ${num(size)} Tf ${num(Math.min(r[0], r[2]) + 2)} ${num(h < 30 ? Math.min(r[1], r[3]) + (h - size) / 2 + size * 0.18 : Math.max(r[1], r[3]) - size * 1.2 * (i + 1))} Td ${fonts.text.hex(line)} Tj ET Q\n`).join('');
  };
  const fontRefs = { text: out.add(null), bold: out.add(null) };
  const fontMaps = [], fontRes = () => { const m = new Map([['OPPtext', fontRefs.text], ['OPPbold', fontRefs.bold]]); fontMaps.push(m); return m; };

  pages.forEach((p, i) => {
    const dict = new Map([['Type', N('Page')], ['Parent', tree]]), annots = [];
    const link = (rect, target) => annots.push(new Map([['Type', N('Annot')], ['Subtype', N('Link')], ['Rect', rect.map((v) => Core.round(v, 2))], ['Border', [0, 0, 0]], ['Dest', [refs[target], N('XYZ'), null, null, null]]]));
    if (p.kind !== 'page') {
      dict.set('MediaBox', [0, 0, ...p.size]);
      dict.set('Resources', new Map([['Font', fontRes()]]));
      dict.set('Contents', out.add(out.packed(Core.bin(stampText(p.stamps)), new Map()), true));
      for (const l of p.links || []) link(l.rect, l.to);
    } else {
      const doc = docs.get(p.file), src = doc.pages()[p.index], turn = (src.rotate + p.turn) % 360;
      usedDocs.add(doc);
      const keepLinks = [], draw = [];
      let typed = '';
      for (const a of [].concat(doc.get(src.dict.get('Annots')) || [])) {
        const an = doc.get(a);
        if (!(an instanceof Map)) continue;
        const sub = doc.get(an.get('Subtype')), kind = sub instanceof Name ? sub.name : '', flags = doc.get(an.get('F')) || 0;
        if (kind === 'Popup' || (flags & (HIDDEN | NOVIEW))) continue;
        if (kind === 'Link') { keepLinks.push(an); continue; }
        if (kind !== 'Widget' && opts.comments === 'drop') continue;
        const redraw = kind === 'Widget' && unsure(doc) ? fieldText(doc, an) : '';
        if (redraw) { typed += redraw; continue; }
        const ap = appearance(doc, an);
        if (ap) draw.push(ap); else if (kind === 'Widget') typed += fieldText(doc, an);
      }
      const box = p.crop ? cropBox(src, p.crop) : src.box, t = turnMatrix(box, turn);
      const xo = new Map();
      let after = '';
      draw.forEach((d, k) => { xo.set(`OPPa${k}`, out.take(doc, d.ref instanceof Ref ? d.ref : d.stream)); after += `q ${mat(d.m)} cm /OPPa${k} Do Q\n`; });
      after += typed;
      let m;
      if (p.place) {
        m = Mat.mul(t.m, [p.place.scale * src.unit, 0, 0, p.place.scale * src.unit, p.place.x, p.place.y]);
        const streams = [].concat(doc.get(src.dict.get('Contents')) || []).map((c) => doc.get(c)).filter((c) => c instanceof Stream);
        const form = new Map([['Type', N('XObject')], ['Subtype', N('Form')], ['BBox', box.map((v) => Core.round(v, 4))], ['Resources', out.take(doc, src.resources)]]);
        if (src.dict.has('Group')) form.set('Group', out.take(doc, src.dict.get('Group')));
        let body;
        if (streams.length === 1) {
          const copy = out.take(doc, streams[0]);         // the original bytes, untouched
          for (const k of ['Filter', 'DecodeParms']) if (copy.dict.has(k)) form.set(k, copy.dict.get(k));
          body = new Stream(form, null); body.from = copy.from;
        } else body = out.packed(doc.contents(src), form);
        xo.set('OPPpage', out.add(body));
        const clip = p.crop ? `${mat([box[0], box[1], box[2] - box[0], box[3] - box[1]])} re W n ` : '', content = `q ${mat(m)} cm ${clip}/OPPpage Do ${after}Q\n${stampText(p.stamps || [])}`;
        dict.set('MediaBox', [0, 0, ...p.size]);
        dict.set('Resources', new Map([['XObject', xo], ['Font', fontRes()]]));
        dict.set('Contents', out.add(out.packed(Core.bin(content), new Map()), true));
      } else {
        m = Mat.id;
        dict.set('MediaBox', box.map((v) => Core.round(v, 4)));
        if (turn) dict.set('Rotate', turn);
        if (src.unit !== 1) dict.set('UserUnit', src.unit);
        const res = out.take(doc, src.resources), contents = [].concat(doc.get(src.dict.get('Contents')) || []).map((c) => out.take(doc, c)).filter((c) => c !== null);
        for (let k = 0; k < contents.length; k++) if (contents[k] instanceof Stream) contents[k] = out.add(contents[k]);
        if (after) {
          const own = new Map(res), part = (k) => (own.get(k) instanceof Ref ? out.at(own.get(k)) : own.get(k)) || [];
          own.set('XObject', new Map([...part('XObject'), ...xo]));
          if (typed) { const mine = fontRes(); for (const [k, v] of part('Font')) mine.set(k, v); own.set('Font', mine); }
          dict.set('Resources', own);
          dict.set('Contents', [out.add(new Stream(new Map(), Core.bin('q\n'))), ...contents, out.add(out.packed(Core.bin(`\n${'Q\n'.repeat(1 + Look.unclosed(doc.contents(src)))}${after}`), new Map()))]);
        } else { dict.set('Resources', res); if (contents.length) dict.set('Contents', contents.length === 1 ? contents[0] : contents); }
        if (src.dict.has('Group')) dict.set('Group', out.take(doc, src.dict.get('Group')));
      }
      for (const an of keepLinks) {
        const rect = (doc.get(an.get('Rect')) || []).map((v) => doc.get(v)), act = doc.get(an.get('A'));
        if (rect.length < 4 || !rect.every(isNum)) continue;
        const r = Mat.box(m, rect);
        const uri = act instanceof Map && isName(doc.get(act.get('S')), 'URI') ? doc.get(act.get('URI')) : null;
        if (uri instanceof Str) annots.push(new Map([['Type', N('Annot')], ['Subtype', N('Link')], ['Rect', r.map((v) => Core.round(v, 2))], ['Border', [0, 0, 0]], ['A', new Map([['S', N('URI')], ['URI', uri]])]]));
        else {
          const to = destPage(doc, p.file, an.get('Dest') || (act instanceof Map && isName(doc.get(act.get('S')), 'GoTo') ? act.get('D') : null));
          if (to >= 0) link(r, to);
        }
      }
    }
    if (annots.length) dict.set('Annots', annots);
    out.objs[refs[i].num - 1] = dict;
  });
  for (const face of ['text', 'bold']) {
    if (usedFonts.has(face)) out.objs[fontRefs[face].num - 1] = out.at(fonts[face].embed(out)); else for (const m of fontMaps) m.delete(`OPP${face}`);
  }
  out.objs[tree.num - 1] = new Map([['Type', N('Pages')], ['Kids', refs], ['Count', refs.length]]);

  for (const doc of usedDocs) {                           // layers that were switched off stay switched off
    const oc = doc.get(doc.get(doc.trailer.get('Root')).get('OCProperties'));
    if (!(oc instanceof Map)) continue;
    const memo = out.memo.get(doc) || new Map(), mine = (a) => (doc.get(a) || []).filter((r) => r instanceof Ref && memo.has(r.num)).map((r) => memo.get(r.num));
    const d = doc.get(oc.get('D')), all = mine(oc.get('OCGs'));
    layers.push(...all);
    if (d instanceof Map) {
      if (isName(doc.get(d.get('BaseState')), 'OFF')) { const on = new Set(mine(d.get('ON')).map((r) => r.num)); off.push(...all.filter((r) => !on.has(r.num))); } else off.push(...mine(d.get('OFF')));
    }
  }

  const root = new Map([['Type', N('Catalog')], ['Pages', tree]]);
  if (layers.length) root.set('OCProperties', new Map([['OCGs', layers], ['D', new Map([['Order', []], ['OFF', off]])]]));
  const kept = (fileId) => {                              // bookmarks already in a source file
    const doc = docs.get(fileId);
    return doc ? sourceOutline(doc).map(function keep(o) { return { title: o.title, page: where.get(`${fileId}/${o.page}`), kids: o.kids.map(keep) }; }) : [];
  };
  if (opts.outline && opts.outline.length) {
    const write = (items, parent) => {
      const list = items.filter((o) => o.page !== undefined && o.page >= 0), r = list.map(() => out.add(null, true));
      let total = 0;
      list.forEach((o, i) => {
        const d = new Map([['Title', toTextString(o.title)], ['Parent', parent], ['Dest', [refs[o.page], N('XYZ'), null, null, null]]]);
        if (i) d.set('Prev', r[i - 1]);
        if (i < list.length - 1) d.set('Next', r[i + 1]);
        const kids = write(o.kids || [], r[i]);
        if (kids.refs.length) { d.set('First', kids.refs[0]); d.set('Last', kids.refs[kids.refs.length - 1]); d.set('Count', -kids.refs.length); }
        out.objs[r[i].num - 1] = d; total++;
      });
      return { refs: r, total };
    };
    const top = out.add(null, true);
    const items = opts.outline.map((s) => ({ title: s.title, page: s.page, kids: s.files.flatMap(kept) }));
    const w = write(items, top);
    out.objs[top.num - 1] = new Map([['Type', N('Outlines')], ['First', w.refs[0]], ['Last', w.refs[w.refs.length - 1]], ['Count', w.total]]);
    if (w.refs.length) { root.set('Outlines', top); if (w.refs.length > 1) root.set('PageMode', N('UseOutlines')); }
  }
  if (opts.labels && opts.labels.length) root.set('PageLabels', new Map([['Nums', opts.labels.flatMap((l) => [l.from, l.style ? new Map([['S', N(l.style)], ...(l.prefix ? [['P', toTextString(l.prefix)]] : []), ['St', l.start]]) : new Map([['P', toTextString(l.prefix || '')]])])]]));
  root.set('ViewerPreferences', new Map([['DisplayDocTitle', true]]));
  const info = out.add(new Map([['Title', toTextString(opts.title || '')], ['Producer', new Str('One PDF, please')]]));
  return { out, root: out.add(root, true), info, lost: [...new Set([...fonts.text.lost, ...fonts.bold.lost])] };
}

function namedDest(doc, name) {
  const root = doc.get(doc.trailer.get('Root')), old = doc.get(root.get('Dests'));
  if (old instanceof Map && old.has(name)) return doc.get(old.get(name));
  const names = doc.get(root.get('Names')), tree = names instanceof Map ? doc.get(names.get('Dests')) : null;
  const search = (node, depth) => {
    node = doc.get(node);
    if (!(node instanceof Map) || depth > 20) return null;
    const list = doc.get(node.get('Names'));
    if (Array.isArray(list)) for (let i = 0; i + 1 < list.length; i += 2) { const k = doc.get(list[i]); if (k instanceof Str && k.s === name) return doc.get(list[i + 1]); }
    for (const kid of doc.get(node.get('Kids')) || []) { const hit = search(kid, depth + 1); if (hit) return hit; }
    return null;
  };
  return search(tree, 0);
}

function sourceOutline(doc) {
  const root = doc.get(doc.trailer.get('Root')), seen = new Set();
  const pageIndex = (d) => {
    d = doc.get(d);
    if (d instanceof Name || d instanceof Str) d = namedDest(doc, d instanceof Name ? d.name : d.s);
    if (d instanceof Map) d = doc.get(d.get('D'));
    if (!Array.isArray(d)) return -1;
    return d[0] instanceof Ref ? doc.pages().findIndex((p) => p.ref && p.ref.num === d[0].num) : isNum(d[0]) ? d[0] : -1;
  };
  const read = (node, depth) => {
    const items = [];
    for (let o = doc.get(node); o instanceof Map && !seen.has(o) && items.length < 400; o = doc.get(o.get('Next'))) {
      seen.add(o);
      const a = doc.get(o.get('A'));
      const page = pageIndex(o.get('Dest') || (a instanceof Map ? a.get('D') : null));
      const kids = depth < 2 ? read(o.get('First'), depth + 1) : [];
      items.push({ title: textString(doc.get(o.get('Title'))).trim(), page: page < 0 && kids.length ? kids[0].page : page, kids });
    }
    return items.filter((o) => o.title && o.page >= 0);
  };
  const top = doc.get(root.get('Outlines'));
  return top instanceof Map ? read(top.get('First'), 0) : [];
}
