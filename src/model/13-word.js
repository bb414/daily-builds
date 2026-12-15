// Word documents: read the words, headings, lists, tables and pictures out of a .docx and lay them
// out on A4. It is an honest copy of the content, not of every last detail of the layout, and the
// notes say so.

const Word = (() => {
  const unescape = (s) => s.replace(/&(?:lt|gt|quot|apos|amp|#x[0-9a-f]+|#\d+);/gi, (e) => ({ '&lt;': '<', '&gt;': '>', '&quot;': '"', '&apos;': "'", '&amp;': '&' }[e.toLowerCase()] || String.fromCodePoint(e[2] === 'x' || e[2] === 'X' ? parseInt(e.slice(3), 16) : parseInt(e.slice(2), 10))));

  // A very small XML reader: enough for the tidy XML that Word, Google Docs and LibreOffice write.
  function parse(xml) {
    const root = { tag: '', at: {}, kids: [] }, stack = [root], re = /<(\/?)([\w:.-]+)((?:\s+[\w:.-]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*(\/?)>|<[?!][^>]*>|([^<]+)/g;
    for (let m = re.exec(xml); m; m = re.exec(xml)) {
      const top = stack[stack.length - 1];
      if (m[5] !== undefined) { if (top.tag === 'w:t' || top.tag === 'm:t') top.text = (top.text || '') + unescape(m[5]); continue; }
      if (!m[2]) continue;
      if (m[1]) { if (stack.length > 1) stack.pop(); continue; }
      const node = { tag: m[2], at: {}, kids: [] };
      for (const a of (m[3] || '').matchAll(/([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) node.at[a[1]] = unescape(a[2] !== undefined ? a[2] : a[3]);
      top.kids.push(node);
      if (!m[4]) stack.push(node);
    }
    return root;
  }
  const kid = (n, tag) => (n ? n.kids.find((k) => k.tag === tag) : undefined);
  const all = (n, tag, out = []) => { for (const k of n.kids) { if (k.tag === tag) out.push(k); all(k, tag, out); } return out; };
  const val = (n, tag) => { const k = kid(n, tag); return k ? k.at['w:val'] : undefined; };
  const on = (n, tag) => { const k = kid(n, tag); return k ? !/^(?:0|false|none|off)$/.test(k.at['w:val'] || '') : undefined; };

  function read(bytes) {
    const entries = Zip.list(bytes), get = (name) => { const e = entries.find((x) => x.name === name); return e ? Zip.read(bytes, e) : null; };
    const xml = (name) => { const b = get(name); return b ? parse(new TextDecoder().decode(b)) : null; };
    const doc = xml('word/document.xml'), body = doc && all(doc, 'w:body')[0];
    if (!body) throw new PdfProblem('damaged', 'This Word document is damaged: its text could not be found. Ask for it again, or open and re-save it in Word.');
    const styles = new Map(), st = xml('word/styles.xml');
    let base = {};
    if (st) {
      const dflt = all(st, 'w:rPrDefault')[0];
      base = look(dflt ? kid(dflt, 'w:rPr') : null, null);
      const raw = new Map(all(st, 'w:style').map((s) => [s.at['w:styleId'], s]));
      const build = (id, depth) => {
        if (styles.has(id)) return styles.get(id);
        const s = raw.get(id);
        if (!s || depth > 12) return {};
        const parent = val(s, 'w:basedOn') ? build(val(s, 'w:basedOn'), depth + 1) : {};
        const out = { ...parent, ...look(kid(s, 'w:rPr'), kid(s, 'w:pPr')), name: (val(s, 'w:name') || '').toLowerCase() };
        styles.set(id, out);
        return out;
      };
      for (const [id, s] of raw) { build(id, 0); if (s.at['w:default'] && s.at['w:type'] === 'paragraph') base = { ...base, ...styles.get(id) }; }
    }
    const kinds = new Map(), num = xml('word/numbering.xml');
    if (num) {
      const abs = new Map(all(num, 'w:abstractNum').map((a) => [a.at['w:abstractNumId'], a]));
      for (const n of all(num, 'w:num')) {
        const a = abs.get(val(n, 'w:abstractNumId'));
        if (a) kinds.set(n.at['w:numId'], a.kids.filter((k) => k.tag === 'w:lvl').map((l) => ({ format: val(l, 'w:numFmt'), text: val(l, 'w:lvlText') || '', start: Number(val(l, 'w:start') || 1) })));
      }
    }
    const rels = new Map(), rx = xml('word/_rels/document.xml.rels');
    if (rx) for (const r of all(rx, 'Relationship')) rels.set(r.at.Id, r.at.Target);
    // Footnotes and endnotes: their words, by number.
    const notes = new Map();
    for (const kind of ['footnote', 'endnote']) { const x = xml(`word/${kind}s.xml`); if (x) for (const n of all(x, `w:${kind}`)) notes.set(`${kind}${n.at['w:id']}`, all(n, 'w:t').map((t) => t.text || '').join('')); }
    return { body, styles, base, kinds, notes, picture: (id) => { const t = rels.get(id); return t ? get(t.startsWith('/') ? t.slice(1) : `word/${t}`) : null; }, all: entries.map((e) => e.name) };
  }

  function look(r, p) {
    const out = {};
    if (r) {
      const b = on(r, 'w:b'), sz = val(r, 'w:sz');
      if (b !== undefined) out.bold = b;
      if (sz) out.size = Number(sz) / 2;
      if (on(r, 'w:caps')) out.caps = true;
      if (on(r, 'w:vanish')) out.hidden = true;
    }
    if (p) {
      const jc = val(p, 'w:jc'), sp = kid(p, 'w:spacing'), ind = kid(p, 'w:ind');
      if (jc) out.align = { center: 'centre', right: 'right', end: 'right' }[jc] || 'left';
      if (sp && sp.at['w:before']) out.before = Number(sp.at['w:before']) / 20;
      if (sp && sp.at['w:after']) out.after = Number(sp.at['w:after']) / 20;
      if (ind && (ind.at['w:left'] || ind.at['w:start'])) out.left = Number(ind.at['w:left'] || ind.at['w:start']) / 20;
      if (on(p, 'w:pageBreakBefore')) out.breakBefore = true;
      const np = kid(p, 'w:numPr');
      if (np) { if (val(np, 'w:numId') !== undefined) out.list = val(np, 'w:numId'); if (val(np, 'w:ilvl') !== undefined) out.level = Number(val(np, 'w:ilvl')); }
    }
    return out;
  }

  const roman = (n) => { let o = ''; for (const [v, s] of [[10, 'x'], [9, 'ix'], [5, 'v'], [4, 'iv'], [1, 'i']]) while (n >= v) { o += s; n -= v; } return o; };
  function counter(format, n) {
    if (format === 'lowerLetter') return String.fromCharCode(96 + ((n - 1) % 26) + 1);
    if (format === 'upperLetter') return String.fromCharCode(64 + ((n - 1) % 26) + 1);
    if (format === 'lowerRoman') return roman(n);
    if (format === 'upperRoman') return roman(n).toUpperCase();
    return String(n);
  }

  // Turn the document into blocks for the typesetter.
  function blocks(d) {
    const out = [], counts = new Map(), left = { changes: 0, pictures: 0, sums: 0 }, cited = [];
    const paragraph = (p, extra = {}) => {
      const pr = kid(p, 'w:pPr'), style = { ...d.base, ...(pr && d.styles.get(val(pr, 'w:pStyle'))) };
      const own = { ...style, ...look(pr ? kid(pr, 'w:rPr') : null, pr) };
      delete own.hidden;
      const block = { runs: [], size: style.size || d.base.size || 11, align: own.align, gap: own.before || 0, after: own.after === undefined ? 0 : own.after, indent: Math.min(200, own.left || 0), breakBefore: own.breakBefore, ...extra };
      let biggest = 0;
      const push = (b) => { out.push(b); };
      const walk = (n) => {
        for (const k of n.kids) {
          if (k.tag === 'w:del' || k.tag === 'w:moveFrom') { left.changes++; continue; }
          if (k.tag === 'w:ins') left.changes++;
          if (k.tag === 'w:r') {
            const rp = kid(k, 'w:rPr'), cs = rp && d.styles.get(val(rp, 'w:rStyle')), s = { ...style, ...cs, ...look(rp, null) };
            if (s.hidden) continue;
            for (const c of k.kids) {
              if (c.tag === 'w:t' && c.text) { block.runs.push({ text: s.caps ? c.text.toUpperCase() : c.text, bold: Boolean(s.bold) }); biggest = Math.max(biggest, s.size || 0); }
              else if (c.tag === 'w:tab') block.runs.push({ text: '    ', bold: false });
              else if (c.tag === 'w:noBreakHyphen') block.runs.push({ text: '-', bold: Boolean(s.bold) });
              else if (c.tag === 'w:br') { if (c.at['w:type'] === 'page') { if (block.runs.length) push({ ...block, runs: block.runs.splice(0), after: 0 }); block.breakBefore = true; block.gap = 0; } else block.runs.push({ text: '\n' }); }
              else if (c.tag === 'w:drawing' || c.tag === 'w:pict' || c.tag === 'mc:AlternateContent') {
                const blip = all(c, 'a:blip')[0] || all(c, 'v:imagedata')[0], ext = all(c, 'wp:extent')[0];
                const img = blip ? d.picture(blip.at['r:embed'] || blip.at['r:id']) : null;
                if (img) {                                // words, picture, words: each keeps its place
                  if (block.runs.length) push({ ...block, runs: block.runs.splice(0), after: 0 });
                  push({ ...block, runs: [], after: 0, picture: { bytes: img, w: ext ? Number(ext.at.cx) / 12700 : 300 } });
                  block.gap = 0; block.shown = true;
                } else if (all(c, 'w:txbxContent').length) content(all(c, 'w:txbxContent')[0]);
                else left.pictures++;
              } else if (c.tag === 'w:footnoteReference' || c.tag === 'w:endnoteReference') {
                const note = d.notes.get(`${c.tag === 'w:footnoteReference' ? 'footnote' : 'endnote'}${c.at['w:id']}`);
                if (note) { cited.push(note); block.runs.push({ text: ` [${cited.length}]`, bold: false }); }
              }
            }
          } else if (k.tag === 'm:oMath' || k.tag === 'm:oMathPara') { left.sums++; block.runs.push({ text: ` ${all(k, 'm:t').map((t) => t.text || '').join('')} `, bold: false }); }
          else if (['w:hyperlink', 'w:ins', 'w:smartTag', 'w:sdt', 'w:sdtContent', 'w:moveTo', 'w:fldSimple'].includes(k.tag)) walk(k);
        }
      };
      walk(p);
      if (biggest) block.size = biggest;
      if (own.list && block.runs.length) {
        const id = own.list, lvl = own.level || 0, kind = (d.kinds.get(id) || [])[lvl];
        if (kind && id !== '0') {
          const key = `${id}/${lvl}`;
          let mark = '•';
          if (kind.format && kind.format !== 'bullet' && kind.format !== 'none') {
            counts.set(key, (counts.has(key) ? counts.get(key) : kind.start - 1) + 1);
            for (const k of counts.keys()) if (k.startsWith(`${id}/`) && Number(k.split('/')[1]) > lvl) counts.delete(k);
            mark = kind.text.replace(/%(\d)/g, (_, n) => counter((d.kinds.get(id)[n - 1] || kind).format, counts.get(`${id}/${n - 1}`) || 1));
          }
          block.mark = mark; block.indent = 18 + lvl * 18;
        }
      }
      if (block.runs.length || !block.shown) push(block);
    };
    const content = (n) => {
      for (const k of n.kids) {
        if (k.tag === 'w:p') paragraph(k);
        else if (k.tag === 'w:tbl') {
          const rows = k.kids.filter((r) => r.tag === 'w:tr').map((r) => r.kids.filter((c) => c.tag === 'w:tc').map((c) => {
            const from = out.length;
            content(c);
            const inner = out.splice(from);
            return { blocks: inner, span: Number(val(kid(c, 'w:tcPr') || { kids: [] }, 'w:gridSpan') || 1) };
          }));
          const grid = (kid(k, 'w:tblGrid') || { kids: [] }).kids.map((g) => Number(g.at['w:w'] || 0));
          out.push({ table: rows, grid, runs: [] });
        } else if (k.tag === 'w:sdt' || k.tag === 'w:sdtContent') content(k);
      }
    };
    content(d.body);
    if (cited.length) {
      out.push({ runs: [{ text: 'Notes', bold: true }], size: 11, gap: 16, after: 4 });
      cited.forEach((t, i) => out.push({ runs: [{ text: `[${i + 1}] ${t.trim()}` }], size: 9, after: 2 }));
    }
    return { out, left };
  }

  function toPdf(bytes, faces) {
    const d = read(bytes), { out, left } = blocks(d), { pdf, notes, pictures } = Setter.lay(out, faces);
    left.pictures += pictures;
    notes.unshift('Laid out again from the Word file, so line and page breaks may differ. If the exact look matters, save it as a PDF from Word and use that.');
    if (left.changes) notes.push('It had tracked changes. They are shown as accepted.');
    if (left.pictures) notes.push(`${Core.plural(left.pictures, 'drawing or picture', 'drawings or pictures')} in it could not be carried over. Save it as a PDF from Word if ${left.pictures === 1 ? 'it matters' : 'they matter'}.`);
    if (left.sums) notes.push('Its equations are written out as plain text, so check they still read properly.');
    if (d.all.some((n) => /^word\/(?:header|footer)\d/.test(n))) notes.push('Its headers and footers are left out.');
    return { pdf, notes };
  }

  return { toPdf, read, blocks };
})();

// Lays blocks of words, tables and pictures onto A4 pages.
const Setter = (() => {
  const W = 595.28, H = 841.89, L = 64, R = 64, T = 62, B = 62;

  function lay(blocks, faces) {
    const out = new Builder(), f = { text: new TypeFace(faces.text, 'HankenGrotesk-Medium'), bold: new TypeFace(faces.bold, 'HankenGrotesk-Bold') };
    const sheets = [{ s: [], xo: new Map() }], num = formatNumber;
    let y = H - T, pics = 0;
    const page = () => sheets[sheets.length - 1], fresh = () => { sheets.push({ s: [], xo: new Map() }); y = H - T; };

    let missed = 0;
    const toLines = (b, room) => {                        // break runs into lines of [{text, bold, width}]
      const lines = [];
      let line = [], width = 0;
      const close = () => { while (line.length && !line[line.length - 1].text.trim()) width -= line.pop().width; lines.push({ words: line, width }); line = []; width = 0; };
      for (const r of b.runs) for (const part of r.text.split(/(\n)/)) {
        if (part === '\n') { close(); continue; }
        const face = f[r.bold ? 'bold' : 'text'];
        for (const word of part.split(/(?<=\s)/).flatMap((x) => (x.length > 24 ? face.chop(x, b.size, room) : [x]))) {
          if (!word) continue;
          const w = face.width(word, b.size), bare = face.width(word.trimEnd(), b.size);
          if (line.length && width + bare > room) close();
          line.push({ text: word, bold: r.bold, width: w }); width += w;
        }
      }
      if (line.length || !lines.length) close();
      return lines;
    };
    const drawLine = (line, b, x, room, at) => {
      let cx = x + (b.align === 'centre' ? (room - line.width) / 2 : b.align === 'right' ? room - line.width : 0);
      for (let i = 0; i < line.words.length;) {           // words in the same face go down as one string
        const w = line.words[i];
        let text = '', width = 0, j = i;
        for (; j < line.words.length && line.words[j].bold === w.bold; j++) { text += line.words[j].text; width += line.words[j].width; }
        if (text.trim()) page().s.push(`BT /${w.bold ? 'B' : 'T'} ${num(b.size)} Tf ${num(cx)} ${num(at)} Td ${f[w.bold ? 'bold' : 'text'].hex(text)} Tj ET`);
        cx += width; i = j;
      }
    };
    const open = (p) => {                                 // put a picture in the file once: { ref, w, h }, or null
      if (p.open !== undefined) return p.open;
      p.open = null;
      const info = Pictures.jpegInfo(p.bytes);
      let w, h, ref;
      if (info && info.n !== 4) { const d = BringIn.imageDict(info.w, info.h, info.n); d.set('Filter', N('DCTDecode')); ref = out.add(new Stream(d, BringIn.plainJpeg(p.bytes))); ({ w, h } = info); }
      else if (Core.str(p.bytes, 0, 4) === '\x89PNG') {
        const img = BringIn.readPng(p.bytes);
        if (!img) { missed++; return null; }
        let { data } = img;
        if (img.n === 4) { data = new Uint8Array(img.w * img.h * 3); for (let i = 0, o = 0; i < img.data.length; i += 4) { const a = img.data[i + 3] / 255; for (let c = 0; c < 3; c++) data[o++] = img.data[i + c] * a + 255 * (1 - a) + 0.5; } }
        ref = out.add(new Stream(...BringIn.packPixels(data, img.w, img.h, img.n === 4 ? 3 : 1))); ({ w, h } = img);
      } else { missed++; return null; }
      p.open = { ref, w, h };
      return p.open;
    };
    const fitted = (p, room) => { const o = open(p); if (!o) return null; const w = Math.min(room, p.w), h = w * o.h / o.w, most = H - T - B; return h > most ? [most * o.w / o.h, most] : [w, h]; };
    const place = (p, x, at, w, h) => { const name = `P${pics++}`; page().xo.set(name, open(p).ref); page().s.push(`q ${num(w)} 0 0 ${num(h)} ${num(x)} ${num(at)} cm /${name} Do Q`); };
    const picture = (b, x, room) => {
      const size = fitted(b.picture, room);
      if (!size) return;
      const [pw, ph] = size;
      if (y - ph < B) fresh();
      y -= ph;
      place(b.picture, b.align === 'centre' ? x + (room - pw) / 2 : x, y, pw, ph);
      y -= 6;
    };
    const block = (b, x, room) => {
      if (b.breakBefore && page().s.length) fresh();
      if (b.table) { table(b, x, room); return; }
      const ind = Math.min(b.indent || 0, room * 0.4), lead = b.size * 1.34, lines = b.runs.length || !b.picture ? toLines(b, room - ind) : [];
      if (y < H - T) y -= b.gap || 0;
      if (b.picture) picture(b, x + ind, room - ind);
      lines.forEach((line, i) => {
        if (y - lead < B) fresh();
        y -= lead;
        if (b.mark && !i) page().s.push(`BT /T ${num(b.size)} Tf ${num(x + ind - Math.min(ind, f.text.width(`${b.mark} `, b.size) + 4))} ${num(y)} Td ${f.text.hex(b.mark)} Tj ET`);
        drawLine(line, b, x + ind, room - ind, y);
      });
      y -= b.after || 0;
    };
    const table = (b, x, room) => {
      const cols = Math.max(1, b.grid.length || Math.max(...b.table.map((r) => r.reduce((n, c) => n + c.span, 0)))), sum = b.grid.reduce((n, v) => n + v, 0);
      const widths = Array.from({ length: cols }, (_, i) => (sum ? b.grid[i] / sum : 1 / cols) * room);
      // What a cell holds, as a list of things with heights: lines of words, pictures, and a table
      // inside the cell as one line for each of its rows.
      const inside = (blocks, w) => blocks.flatMap((q) => {
        if (q.table) return q.table.flatMap((r) => inside([{ ...r.map((c) => c.blocks).flat().find((z) => z.size) || { size: 10 }, table: null, picture: null, mark: null, runs: r.flatMap((c, i) => [...(i ? [{ text: '   ' }] : []), ...c.blocks.flatMap((z) => z.runs)]) }], w));
        if (q.picture) { const size = fitted(q.picture, w); return size ? [{ p: q.picture, pw: size[0], tall: Math.min(size[1], H - T - B - 8) + 4 }] : []; }
        return toLines({ ...q, runs: q.mark ? [{ text: `${q.mark} ` }, ...q.runs] : q.runs }, w).map((l) => ({ l, b: q, tall: q.size * 1.3 }));
      });
      for (const row of b.table) {
        let col = 0;
        const cells = row.map((c) => {
          const w = widths.slice(col, col + c.span).reduce((n, v) => n + v, 0), left = x + widths.slice(0, col).reduce((n, v) => n + v, 0);
          col += c.span;
          return { left, w, rest: inside(c.blocks, Math.max(20, w - 10)) };
        });
        const height = (c) => c.rest.reduce((n, q) => n + q.tall, 0) + 8, whole = Math.max(16, ...cells.map(height));
        if (y - whole < B && (whole < H - T - B || y - B < 90)) fresh();
        do {                                              // a row longer than the page carries on overleaf
          const space = y - B, parts = cells.map((c) => { const take = []; let used = 8; while (c.rest.length && (used + c.rest[0].tall <= space || (!take.length && used === 8 && y === H - T))) { used += c.rest[0].tall; take.push(c.rest.shift()); } return { take, used }; });
          const tall = Math.max(16, ...parts.map((p) => p.used)), top = y;
          parts.forEach(({ take }, i) => {
            const c = cells[i];
            let cy = top - 2;
            for (const q of take) { cy -= q.tall; if (q.p) place(q.p, c.left + 5, cy + 2, q.pw, q.tall - 4); else drawLine(q.l, q.b, c.left + 5, c.w - 10, cy + 2); }
            page().s.push(`q 0.5 w 0.6 G ${num(c.left)} ${num(top - tall)} ${num(c.w)} ${num(tall)} re S Q`);
          });
          y = top - tall;
          if (cells.some((c) => c.rest.length)) fresh(); else break;
        } while (true);
      }
      y -= 8;
    };
    for (const b of blocks) block(b, L, W - L - R);
    const fonts = new Map();
    const pages = sheets.map(({ s, xo }) => new Map([['Type', N('Page')], ['MediaBox', [0, 0, W, H]], ['Resources', new Map([['Font', fonts], ...(xo.size ? [['XObject', xo]] : [])])], ['Contents', out.add(out.packed(Core.bin(s.join('\n')), new Map()))]]));
    fonts.set('T', f.text.embed(out)); fonts.set('B', f.bold.embed(out));
    const letters = blocks.reduce((n, b) => n + b.runs.reduce((k, r) => k + r.text.replace(/\s/g, '').length, 0), 0), gone = new Set([...f.text.lost, ...f.bold.lost]), notes = [];
    const unprinted = blocks.reduce((n, b) => n + b.runs.reduce((k, r) => k + Array.from(r.text).filter((c) => gone.has(c)).length, 0), 0);
    if (gone.size) {
      const some = [...gone].slice(0, 4).join(' ');
      if (unprinted > letters * 0.4) throw new PdfProblem('letters', `This is written in letters the tool has no typeface for (such as ${some}), so it would come out as question marks. Save it as a PDF from the program it was written in, and add that.`);
      notes.push(`It uses some letters the tool has no typeface for (such as ${some}), which show as question marks. If they matter, save it as a PDF from the program it was written in and use that.`);
    }
    return { pdf: BringIn.finish(out, pages), notes, pictures: missed };
  }

  return { lay };
})();
