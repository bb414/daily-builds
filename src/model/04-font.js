// The typeface used for page numbers, headers, contents pages and title sheets. It is put inside
// the finished PDF, cut down to the letters used, so accents such as the e in "Eliska" survive.

class TypeFace {
  constructor(bytes, name) {
    this.bytes = bytes; this.name = name; this.used = new Map([[0, 0]]); this.lost = new Set(); this.lostCount = 0;
    const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), n = v.getUint16(4);
    this.tables = {};
    for (let i = 0; i < n; i++) {
      const p = 12 + i * 16;
      this.tables[Core.str(bytes, p, p + 4)] = { off: v.getUint32(p + 8), len: v.getUint32(p + 12) };
    }
    this.v = v;
    const t = this.tables;
    this.em = v.getUint16(t.head.off + 18);
    this.box = [0, 2, 4, 6].map((o) => v.getInt16(t.head.off + 36 + o));
    this.longLoca = v.getInt16(t.head.off + 50) === 1;
    this.ascent = v.getInt16(t.hhea.off + 4); this.descent = v.getInt16(t.hhea.off + 6);
    this.metrics = v.getUint16(t.hhea.off + 34);
    this.glyphs = v.getUint16(t.maxp.off + 4);
    this.map = new Map();
    const cm = t.cmap.off, subs = v.getUint16(cm + 2);
    for (let i = 0; i < subs; i++) {
      const s = cm + v.getUint32(cm + 4 + i * 8 + 4);
      if (v.getUint16(s) !== 4) continue;
      const segs = v.getUint16(s + 6) / 2;
      for (let k = 0; k < segs; k++) {
        const end = v.getUint16(s + 14 + k * 2), start = v.getUint16(s + 16 + segs * 2 + k * 2);
        const delta = v.getUint16(s + 16 + segs * 4 + k * 2), ro = s + 16 + segs * 6 + k * 2, range = v.getUint16(ro);
        for (let c = start; c <= end && c < 0xffff; c++) {
          let g = range ? v.getUint16(ro + range + (c - start) * 2) : c;
          if (range && g === 0) continue;
          g = (g + delta) & 0xffff;
          if (g) this.map.set(c, g);
        }
      }
      break;
    }
  }

  has(ch) { return this.map.has(ch.codePointAt(0)); }
  advance(g) { return this.v.getUint16(this.tables.hmtx.off + Math.min(g, this.metrics - 1) * 4); }
  clean(text) {                                           // letters this face cannot draw become "?"
    return Array.from(text.normalize('NFC')).map((c) => { if (/^[\u00a0\u2009\u202f]$/.test(c)) return ' '; if (this.has(c)) return c; if (c.trim()) { this.lost.add(c); this.lostCount++; } return '?'; }).join('');
  }
  width(text, size) {
    let w = 0;
    for (const c of this.clean(text)) w += this.advance(this.map.get(c.codePointAt(0)));
    return w * size / this.em;
  }
  fit(text, size, room) {                                 // shorten with an ellipsis until it fits
    if (this.width(text, size) <= room) return text;
    let t = Array.from(text);
    while (t.length > 1 && this.width(`${t.join('').trimEnd()}…`, size) > room) t = t.slice(0, -1);
    return `${t.join('').trimEnd()}…`;
  }
  chop(word, size, room) {                                // a web address longer than the line has to break somewhere
    if (this.width(word, size) <= room) return [word];
    const out = [];
    let part = '';
    for (const c of word) { if (part && this.width(part + c, size) > room) { out.push(part); part = c; } else part += c; }
    return [...out, part];
  }
  wrap(text, size, room) {
    const lines = [];
    let line = '';
    for (const word of text.split(/\s+/).filter(Boolean).flatMap((w) => this.chop(w, size, room))) {
      const next = line ? `${line} ${word}` : word;
      if (line && this.width(next, size) > room) { lines.push(line); line = word; } else line = next;
    }
    if (line) lines.push(line);
    return lines;
  }
  hex(text) {
    let out = '';
    for (const c of this.clean(text)) {
      const g = this.map.get(c.codePointAt(0));
      this.used.set(g, c.codePointAt(0));
      out += g.toString(16).padStart(4, '0');
    }
    return `<${out}>`;
  }

  // Keep the glyph numbers but empty every outline that is not used.
  subset() {
    const { v, bytes, tables: t } = this, at = (g) => (this.longLoca ? v.getUint32(t.loca.off + g * 4) : v.getUint16(t.loca.off + g * 2) * 2);
    const keep = new Set(this.used.keys()), queue = [...keep];
    while (queue.length) {                                // accented letters are built from parts
      const g = queue.pop(), o = t.glyf.off + at(g);
      if (at(g + 1) === at(g) || v.getInt16(o) >= 0) continue;
      for (let p = o + 10, flags = 0x20; flags & 0x20;) {
        flags = v.getUint16(p);
        const part = v.getUint16(p + 2);
        if (!keep.has(part)) { keep.add(part); queue.push(part); }
        p += 4 + (flags & 1 ? 4 : 2) + (flags & 8 ? 2 : flags & 0x40 ? 4 : flags & 0x80 ? 8 : 0);
      }
    }
    const parts = [], loca = new DataView(new ArrayBuffer((this.glyphs + 1) * 4));
    let n = 0;
    for (let g = 0; g < this.glyphs; g++) {
      loca.setUint32(g * 4, n);
      if (!keep.has(g)) continue;
      const a = at(g), b = at(g + 1), pad = (4 - ((b - a) & 3)) & 3;
      parts.push(bytes.subarray(t.glyf.off + a, t.glyf.off + b), new Uint8Array(pad));
      n += b - a + pad;
    }
    loca.setUint32(this.glyphs * 4, n);
    const head = bytes.slice(t.head.off, t.head.off + t.head.len);
    new DataView(head.buffer).setInt16(50, 1);
    const want = { cmap: null, glyf: Core.concat(parts), head, hhea: null, hmtx: null, loca: new Uint8Array(loca.buffer), maxp: null };
    const names = Object.keys(want), dir = new DataView(new ArrayBuffer(12 + names.length * 16)), body = [];
    dir.setUint32(0, 0x00010000); dir.setUint16(4, names.length); dir.setUint16(6, 64); dir.setUint16(8, 2); dir.setUint16(10, names.length * 16 - 64);
    let off = dir.byteLength;
    names.forEach((name, i) => {
      const d = want[name] || bytes.subarray(t[name].off, t[name].off + t[name].len), pad = (4 - (d.length & 3)) & 3;
      let sum = 0;
      for (let j = 0; j < d.length; j++) sum = (sum + d[j] * 2 ** (24 - 8 * (j & 3))) % 4294967296;
      for (let j = 0; j < 4; j++) dir.setUint8(12 + i * 16 + j, name.charCodeAt(j));
      dir.setUint32(12 + i * 16 + 4, sum); dir.setUint32(12 + i * 16 + 8, off); dir.setUint32(12 + i * 16 + 12, d.length);
      body.push(d, new Uint8Array(pad));
      off += d.length + pad;
    });
    return Core.concat([new Uint8Array(dir.buffer), ...body]);
  }

  // Write the font into a PDF being built and return a reference to it.
  embed(out) {
    const k = 1000 / this.em, used = [...this.used].sort((a, b) => a[0] - b[0]);
    const file = out.add(out.packed(this.subset(), new Map()));
    const tag = 'OPPFAC+' + this.name;
    const desc = out.add(new Map([['Type', N('FontDescriptor')], ['FontName', N(tag)], ['Flags', 32], ['FontBBox', this.box.map((b) => Math.round(b * k))],
      ['ItalicAngle', 0], ['Ascent', Math.round(this.ascent * k)], ['Descent', Math.round(this.descent * k)], ['CapHeight', 700], ['StemV', 90], ['FontFile2', file]]));
    const widths = [];
    for (const [g] of used) widths.push(g, [Math.round(this.advance(g) * k)]);
    const cid = out.add(new Map([['Type', N('Font')], ['Subtype', N('CIDFontType2')], ['BaseFont', N(tag)],
      ['CIDSystemInfo', new Map([['Registry', new Str('Adobe')], ['Ordering', new Str('Identity')], ['Supplement', 0]])],
      ['FontDescriptor', desc], ['DW', 500], ['W', widths], ['CIDToGIDMap', N('Identity')]]));
    const rows = used.filter(([g]) => g).map(([g, c]) => `<${g.toString(16).padStart(4, '0')}> <${c.toString(16).padStart(4, '0')}>`);
    const blocks = [];
    for (let i = 0; i < rows.length; i += 100) blocks.push(`${Math.min(100, rows.length - i)} beginbfchar\n${rows.slice(i, i + 100).join('\n')}\nendbfchar`);
    const cmap = `/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n${blocks.join('\n')}\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend`;
    return out.add(new Map([['Type', N('Font')], ['Subtype', N('Type0')], ['BaseFont', N(tag)], ['Encoding', N('Identity-H')],
      ['DescendantFonts', [cid]], ['ToUnicode', out.add(out.packed(Core.bin(cmap), new Map()))]]));
  }
}
