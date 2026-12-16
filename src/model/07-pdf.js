/* ------------------------------------------------------------------
   A small PDF writer: exact millimetres, shapes as real outlines, and
   the typeface embedded so labels print the same everywhere.
   ------------------------------------------------------------------ */

function bytesOf(s) { const out = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i) & 255; return out; }
function joinBytes(list) {
  const parts = list.map(p => (typeof p === 'string' ? bytesOf(p) : p));
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

/* Just enough of a TrueType font to measure and place its letters. */
function readFont(bytes) {
  const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const tables = {};
  for (let i = 0; i < d.getUint16(4); i++) {
    const at = 12 + i * 16;
    tables[String.fromCharCode(bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3])] = d.getUint32(at + 8);
  }
  const em = d.getUint16(tables.head + 18);
  const box = [36, 38, 40, 42].map(o => d.getInt16(tables.head + o));
  const ascent = d.getInt16(tables.hhea + 4);
  const descent = d.getInt16(tables.hhea + 6);
  const metrics = d.getUint16(tables.hhea + 34);
  const glyphs = d.getUint16(tables.maxp + 4);
  const widths = [];
  for (let g = 0; g < glyphs; g++) widths.push(d.getUint16(tables.hmtx + Math.min(g, metrics - 1) * 4));
  const map = new Map();
  for (let i = 0; i < d.getUint16(tables.cmap + 2); i++) {
    const sub = tables.cmap + d.getUint32(tables.cmap + 4 + i * 8 + 4);
    if (d.getUint16(sub) !== 4) continue;
    const n = d.getUint16(sub + 6) / 2;
    for (let s = 0; s < n; s++) {
      const end = d.getUint16(sub + 14 + s * 2);
      const start = d.getUint16(sub + 16 + n * 2 + s * 2);
      const delta = d.getUint16(sub + 16 + n * 4 + s * 2);
      const offAt = sub + 16 + n * 6 + s * 2;
      const off = d.getUint16(offAt);
      for (let c = start; c <= end && c < 0xffff; c++) {
        const g = off ? d.getUint16(offAt + off + (c - start) * 2) : c;
        if (g || !off) map.set(c, off ? (g + delta) & 0xffff : (c + delta) & 0xffff);
      }
    }
  }
  return {
    bytes, em, box, ascent, descent, widths, map,
    has: text => Array.from(text).every(ch => map.has(ch.codePointAt(0))),
    measure: (text, size) => Array.from(text).reduce((w, ch) => w + (map.has(ch.codePointAt(0)) ? widths[map.get(ch.codePointAt(0))] : em * (ch >= '\u1100' ? 1 : 0.6)), 0) / em * size
  };
}

const MM = 72 / 25.4;
function pdfNumber(v) { return String(Math.round(v * 10000) / 10000); }
function pdfColour(hex) { return rgbOf(hex).map(v => pdfNumber(v / 255)).join(' '); }

class PdfWriter {
  constructor(fonts, info) {
    this.objects = [];
    this.pages = [];
    this.fonts = fonts;
    this.usedFonts = {};
    this.images = [];
    this.info = info || {};
  }
  object(body) { this.objects.push(body); return this.objects.length; }
  stream(dict, bytes) { return this.object([ '<<' + dict + '/Length ' + bytes.length + '>>stream\n', bytes, '\nendstream']); }
  addPage(w, h) {
    const page = { w, h, ops: ['q ' + [MM, 0, 0, -MM, 0, h * MM].map(pdfNumber).join(' ') + ' cm'], images: [] };
    this.pages.push(page);
    return page;
  }
  rect(page, x, y, w, h, fill) { page.ops.push(pdfColour(fill) + ' rg ' + [x, y, w, h].map(pdfNumber).join(' ') + ' re f'); }
  line(page, x1, y1, x2, y2, width, colour, dash) {
    page.ops.push('q ' + pdfColour(colour) + ' RG ' + pdfNumber(width) + ' w ' + (dash ? '[' + dash.map(pdfNumber).join(' ') + '] 0 d ' : '') + pdfNumber(x1) + ' ' + pdfNumber(y1) + ' m ' + pdfNumber(x2) + ' ' + pdfNumber(y2) + ' l S Q');
  }
  path(page, cmds, fill, x, y, k, turned) {
    const s = turned ? -1 : 1;
    const out = ['q ' + [k * s, 0, 0, k * s, x, y].map(pdfNumber).join(' ') + ' cm ' + pdfColour(fill) + ' rg'];
    for (const c of cmds) out.push(c.slice(1).map(pdfNumber).join(' ') + ' ' + { M: 'm', L: 'l', C: 'c', Z: 'h' }[c[0]]);
    out.push('f* Q');
    page.ops.push(out.join('\n'));
  }
  text(page, weight, size, text, x, y, fill, turned) {
    const font = this.fonts[weight];
    const used = this.usedFonts[weight] || (this.usedFonts[weight] = new Map());
    let hex = '';
    for (const ch of Array.from(text)) {
      const cp = ch.codePointAt(0);
      const g = font.map.get(cp) || 0;
      used.set(g, cp);
      hex += g.toString(16).padStart(4, '0');
    }
    const s = turned ? -1 : 1;
    page.ops.push('BT ' + pdfColour(fill) + ' rg /F' + weight + ' ' + pdfNumber(size) + ' Tf ' + [s, 0, 0, -s, x, y].map(pdfNumber).join(' ') + ' Tm <' + hex + '> Tj ET');
  }
  // pixels: { w, h, rgb, alpha } with three bytes and one byte per pixel.
  image(page, key, pixels, x, y, w, h, turned) {
    let im = this.images.find(i => i.key === key);
    if (!im) { im = { key, pixels, name: 'I' + this.images.length }; this.images.push(im); }
    if (!page.images.includes(im)) page.images.push(im);
    const s = turned ? -1 : 1;
    page.ops.push('q ' + [w * s, 0, 0, -h * s, x, y + h * s].map(pdfNumber).join(' ') + ' cm /' + im.name + ' Do Q');
  }
  async finish(deflate) {
    const pack = async bytes => (deflate ? [await deflate(bytes), '/Filter/FlateDecode'] : [bytes, '']);
    const put = async (dict, bytes) => { const [b, f] = await pack(bytes); return this.stream(dict + f, b); };
    const fontRefs = {};
    for (const weight of Object.keys(this.usedFonts)) {
      const f = this.fonts[weight];
      const k = 1000 / f.em;
      const name = '/QZ' + (weight === '700' ? 'BOLD' : 'BODY') + '+Jost';
      const file = await put('/Length1 ' + f.bytes.length, f.bytes);
      const desc = this.object('<</Type/FontDescriptor/FontName' + name + '/Flags 32/FontBBox[' + f.box.map(v => Math.round(v * k)).join(' ') + ']/ItalicAngle 0/Ascent ' + Math.round(f.ascent * k) + '/Descent ' + Math.round(f.descent * k) + '/CapHeight 700/StemV 90/FontFile2 ' + file + ' 0 R>>');
      const ids = Array.from(this.usedFonts[weight].keys()).sort((a, b) => a - b);
      const cid = this.object('<</Type/Font/Subtype/CIDFontType2/BaseFont' + name + '/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor ' + desc + ' 0 R/CIDToGIDMap/Identity/W[' + ids.map(g => g + '[' + Math.round(f.widths[g] * k) + ']').join('') + ']>>');
      const chunks = [];
      for (let i = 0; i < ids.length; i += 100) {
        const part = ids.slice(i, i + 100);
        chunks.push(part.length + ' beginbfchar\n' + part.map(g => '<' + g.toString(16).padStart(4, '0') + '><' + this.usedFonts[weight].get(g).toString(16).padStart(4, '0') + '>').join('\n') + '\nendbfchar');
      }
      const uni = await put('', bytesOf('/CIDInit/ProcSet findresource begin 12 dict begin begincmap/CMapType 2 def/CMapName/QZ def 1 begincodespacerange<0000><ffff>endcodespacerange\n' + chunks.join('\n') + '\nendcmap end end'));
      fontRefs[weight] = this.object('<</Type/Font/Subtype/Type0/BaseFont' + name + '/Encoding/Identity-H/DescendantFonts[' + cid + ' 0 R]/ToUnicode ' + uni + ' 0 R>>');
    }
    for (const im of this.images) {
      const { w, h, rgb, alpha } = im.pixels;
      const size = '/Type/XObject/Subtype/Image/Width ' + w + '/Height ' + h + '/BitsPerComponent 8';
      const mask = alpha ? await put(size + '/ColorSpace/DeviceGray', alpha) : 0;
      im.ref = await put(size + '/ColorSpace/DeviceRGB' + (mask ? '/SMask ' + mask + ' 0 R' : ''), rgb);
    }
    const tree = this.objects.length + this.pages.length * 2 + 1;
    const kids = [];
    for (const p of this.pages) {
      const body = await put('', bytesOf(p.ops.concat('Q').join('\n')));
      const fonts = Object.keys(fontRefs).map(w => '/F' + w + ' ' + fontRefs[w] + ' 0 R').join('');
      const images = p.images.map(i => '/' + i.name + ' ' + i.ref + ' 0 R').join('');
      kids.push(this.object('<</Type/Page/Parent ' + tree + ' 0 R/MediaBox[0 0 ' + pdfNumber(p.w * MM) + ' ' + pdfNumber(p.h * MM) + ']/Contents ' + body + ' 0 R/Resources<</Font<<' + fonts + '>>/XObject<<' + images + '>>>>>>'));
    }
    this.object('<</Type/Pages/Count ' + kids.length + '/Kids[' + kids.map(k => k + ' 0 R').join(' ') + ']>>');
    // Printing at actual size matters for labels, so say so in the file.
    const root = this.object('<</Type/Catalog/Pages ' + tree + ' 0 R/ViewerPreferences<</PrintScaling/None>>>>');
    const hex = s => '<feff' + Array.from(s).map(c => Array.from({ length: c.length }, (_, i) => c.charCodeAt(i).toString(16).padStart(4, '0')).join('')).join('') + '>';
    const info = this.object('<</Title ' + hex(this.info.title || 'QR code') + '/Producer ' + hex('Quiet zone') + '>>');
    const parts = ['%PDF-1.7\n%âãÏÓ\n'];
    const starts = [];
    let at = parts[0].length;
    this.objects.forEach((o, i) => {
      starts.push(at);
      const bytes = joinBytes([(i + 1) + ' 0 obj\n'].concat(o, '\nendobj\n'));
      parts.push(bytes);
      at += bytes.length;
    });
    parts.push('xref\n0 ' + (this.objects.length + 1) + '\n0000000000 65535 f \n' + starts.map(s => String(s).padStart(10, '0') + ' 00000 n \n').join('') +
      'trailer<</Size ' + (this.objects.length + 1) + '/Root ' + root + ' 0 R/Info ' + info + ' 0 R>>\nstartxref\n' + at + '\n%%EOF\n');
    return joinBytes(parts);
  }
}
async function squash(bytes) {
  if (typeof CompressionStream === 'undefined') return null;
  return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer());
}
