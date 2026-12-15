// Bringing files in: work out what each one really is (whatever its name says), turn photos, scans
// and plain text into PDF pages, and explain plainly what cannot be used and what to do instead.

const BringIn = (() => {
  const starts = (b, s, at = 0) => Core.str(b, at, at + s.length) === s;

  function kindOf(b, name = '') {
    const ext = (/\.([a-z0-9]{1,6})$/i.exec(name) || [])[1] || '';
    if (!b.length) return { kind: 'empty' };
    if (!starts(b, 'PK\x03\x04') && Core.indexOf(b, '%PDF-', 0, Math.min(b.length, 4096)) >= 0) return { kind: 'pdf' };
    if (b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return { kind: 'jpeg' };
    if (starts(b, '\x89PNG')) return { kind: 'png' };
    if (starts(b, 'GIF8') || starts(b, 'BM') || (starts(b, 'RIFF') && starts(b, 'WEBP', 8))) return { kind: 'image', label: starts(b, 'GIF8') ? 'GIF' : starts(b, 'BM') ? 'BMP' : 'WebP' };
    if (starts(b, 'II*\0') || starts(b, 'MM\0*')) return { kind: 'tiff' };
    if (starts(b, 'ftyp', 4)) {
      const brand = Core.str(b, 8, 12);
      if (/^(?:heic|heix|hevc|heim|heis|mif1|msf1)$/.test(brand)) return { kind: 'heic' };
      if (/^avi[fs]$/.test(brand)) return { kind: 'image', label: 'AVIF' };
      return { kind: 'no', why: 'This is a video or sound file, which cannot go into a PDF.' };
    }
    if (starts(b, 'PK\x03\x04')) {
      const names = Zip.list(b).map((e) => e.name);
      if (names.includes('word/document.xml')) return { kind: 'docx' };
      if (names.some((n) => n.startsWith('xl/'))) return { kind: 'office', label: 'an Excel workbook', how: 'In Excel choose File, Save As, PDF (or Export on a Mac), then add that PDF here.' };
      if (names.some((n) => n.startsWith('ppt/'))) return { kind: 'office', label: 'a PowerPoint deck', how: 'In PowerPoint choose File, Save As, PDF, then add that PDF here.' };
      if (names.includes('mimetype') && names.includes('content.xml')) return { kind: 'office', label: 'a LibreOffice document', how: 'In LibreOffice choose File, Export As, Export as PDF, then add that PDF here.' };
      if (names.some((n) => n.startsWith('Index/'))) return { kind: 'office', label: 'a Pages, Numbers or Keynote file', how: 'In the app it was made in choose File, Export To, PDF, then add that PDF here.' };
      return { kind: 'zip' };
    }
    if (b[0] === 0xd0 && b[1] === 0xcf && b[2] === 0x11 && b[3] === 0xe0) {
      return ext.toLowerCase() === 'msg' ? { kind: 'office', label: 'an Outlook message', how: 'Open it in Outlook and print it to PDF, then add that PDF here.' }
        : { kind: 'office', label: 'an older Office file', how: 'Open it in Word, Excel or LibreOffice and save it as a PDF, then add that PDF here.' };
    }
    if (starts(b, '{\\rtf')) return { kind: 'office', label: 'a rich text file', how: 'Open it in Word or TextEdit and save it as a PDF, then add that PDF here.' };
    if (starts(b, '<!DOCTYPE html') || starts(b, '<!doctype html') || starts(b, '<html')) return { kind: 'office', label: 'a saved web page', how: 'Open it in your browser and choose Print, Save as PDF, then add that PDF here.' };
    const text = asText(b);
    if (text !== null) return { kind: 'text', text };
    return { kind: 'no', why: 'This is not a kind of file it recognises, so it has been left out.' };
  }

  function asText(b) {
    let t = null;
    if (b[0] === 0xff && b[1] === 0xfe) t = new TextDecoder('utf-16le').decode(b.subarray(2));
    else if (b[0] === 0xfe && b[1] === 0xff) t = new TextDecoder('utf-16be').decode(b.subarray(2));
    else {
      try { t = new TextDecoder('utf-8', { fatal: true }).decode(b); } catch (e) { t = new TextDecoder('windows-1252').decode(b); }
    }
    let odd = 0;
    const n = Math.min(t.length, 4000);
    for (let i = 0; i < n; i++) { const c = t.charCodeAt(i); if (c === 0xfffd || (c < 32 && c !== 9 && c !== 10 && c !== 13 && c !== 12)) odd++; }
    return odd > n * 0.01 ? null : t.replace(/^﻿/, '').replace(/\r\n?/g, '\n');
  }

  // ---- pictures --------------------------------------------------------------------------------
  // Keep only what is needed to draw a JPEG: no location, camera details or hidden previews.
  function plainJpeg(b) {
    const keep = [b.subarray(0, 2)];
    let p = 2;
    while (p + 4 < b.length && b[p] === 0xff) {
      const m = b[p + 1];
      if (m === 0xff) { p++; continue; }
      if (m === 0xda) { keep.push(b.subarray(p)); return Core.concat(keep); }
      if (m >= 0xd0 && m <= 0xd9) { p += 2; continue; }
      const len = (b[p + 2] << 8) | b[p + 3];
      const private_ = (m >= 0xe1 && m <= 0xef && m !== 0xee && !(m === 0xe2 && starts(b, 'ICC_PROFILE', p + 4))) || m === 0xfe;
      if (!private_) keep.push(b.subarray(p, p + 2 + len));
      p += 2 + len;
    }
    return b;
  }

  // EXIF's eight orientations: an optional mirror, then a clockwise turn.
  const TURN = { 1: [0, 0], 2: [1, 0], 3: [0, 180], 4: [1, 180], 5: [1, 270], 6: [0, 90], 7: [1, 90], 8: [0, 270] };

  function sheet(out, strips, w, h, orientation, dpi, tall = 1) {    // tall: faxes have flat dots, so their rows are stretched   // one page showing one picture, A4 at most
    const [mirror, turn] = TURN[orientation] || TURN[1], long = Math.max(w, h * tall), short = Math.min(w, h * tall);
    let k = Math.min(841.89 / long, 595.28 / short);
    if (dpi >= 100 && 72 / dpi < k) k = 72 / dpi;         // a scanner that says how big the paper was
    const W = Core.round(w * k, 2), H = Core.round(h * k * tall, 2), xo = new Map();
    let s = mirror ? `q -1 0 0 1 ${W} 0 cm\n` : 'q\n';
    strips.forEach((st, i) => {
      xo.set(`P${i}`, st.ref);
      s += `q ${formatNumber(W)} 0 0 ${formatNumber(st.h * k * tall)} 0 ${formatNumber(H - (st.y + st.h) * k * tall)} cm /P${i} Do Q\n`;
    });
    const page = new Map([['Type', N('Page')], ['MediaBox', [0, 0, W, H]], ['Resources', new Map([['XObject', xo]])], ['Contents', out.add(new Stream(new Map(), Core.bin(`${s}Q\n`)))]]);
    if (turn) page.set('Rotate', turn);
    return page;
  }

  function finish(out, pages) {
    const tree = out.add(null, true), kids = pages.map((p) => { p.set('Parent', tree); return out.add(p, true); });
    out.objs[tree.num - 1] = new Map([['Type', N('Pages')], ['Kids', kids], ['Count', kids.length]]);
    return out.finish(out.add(new Map([['Type', N('Catalog')], ['Pages', tree]]), true), null);
  }

  const imageDict = (w, h, n, bpc = 8) => new Map([['Type', N('XObject')], ['Subtype', N('Image')], ['Width', w], ['Height', h], ['ColorSpace', N(n === 1 ? 'DeviceGray' : n === 4 ? 'DeviceCMYK' : 'DeviceRGB')], ['BitsPerComponent', bpc]]);

  function jpegPdf(bytes) {
    const info = Pictures.jpegInfo(bytes);
    if (!info) throw new PdfProblem('damaged', 'This photo is too damaged to read. Ask for it to be sent again, or export it again from the phone.');
    if (info.bits !== 8) throw new PdfProblem('format', 'This is an unusual kind of JPEG that PDFs cannot hold. Open it in any photo app and save it again as a JPEG.');
    const out = new Builder(), d = imageDict(info.w, info.h, info.n);
    d.set('Filter', N('DCTDecode'));
    if (info.n === 4 && info.adobe >= 0) d.set('Decode', [1, 0, 1, 0, 1, 0, 1, 0]);
    const ref = out.add(new Stream(d, plainJpeg(bytes)));
    return { pdf: finish(out, [sheet(out, [{ ref, y: 0, h: info.h }], info.w, info.h, info.orientation, 0)]), cut: !info.sound, info };
  }

  // Pixels that are already unpacked (PNG, WebP and so on) go in losslessly.
  function pixelsPdf(img) {
    const n = img.n === 4 ? 3 : img.n, { w, h } = img;
    let { data } = img;
    if (img.n === 4) {                                    // see-through parts become white paper
      data = new Uint8Array(w * h * 3);
      for (let i = 0, p = 0; i < img.data.length; i += 4) { const a = img.data[i + 3] / 255; for (let c = 0; c < 3; c++) data[p++] = img.data[i + c] * a + 255 * (1 - a) + 0.5; }
    }
    const out = new Builder(), ref = out.add(new Stream(...packPixels(data, w, h, n)));
    return finish(out, [sheet(out, [{ ref, y: 0, h }], w, h, 1, 0)]);
  }

  function packPixels(data, w, h, n) {                    // PNG-style row filters, then Flate
    const row = w * n, buf = new Uint8Array((row + 1) * h), line = [new Uint8Array(row), new Uint8Array(row), new Uint8Array(row)];
    for (let y = 0; y < h; y++) {
      const o = y * row;
      const sums = [0, 0, 0];
      for (let i = 0; i < row; i++) {
        const v = data[o + i], a = i >= n ? data[o + i - n] : 0, b = y ? data[o + i - row] : 0;
        line[0][i] = v; line[1][i] = v - a; line[2][i] = v - b;
        for (let t = 0; t < 3; t++) { const x = line[t][i]; sums[t] += x < 128 ? x : 256 - x; }
      }
      const t = sums[1] <= sums[2] && sums[1] <= sums[0] ? 1 : sums[2] <= sums[0] ? 2 : 0;
      buf[y * (row + 1)] = t;
      buf.set(line[t], y * (row + 1) + 1);
    }
    const d = imageDict(w, h, n);
    d.set('Filter', N('FlateDecode'));
    d.set('DecodeParms', new Map([['Predictor', 15], ['Colors', n], ['Columns', w]]));
    return [d, deflate(buf, 7)];
  }

  function readPng(b) {                                   // null means "let the browser do it"
    const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
    const w = v.getUint32(16), h = v.getUint32(20), bits = b[24], type = b[25], lace = b[28];
    const n = { 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 }[type];
    if (lace || !n || w * h > 120e6) return null;
    const idat = [];
    let palette = null, clear = null;
    for (let p = 8; p + 12 <= b.length;) {
      const len = v.getUint32(p), name = Core.str(b, p + 4, p + 8), d = b.subarray(p + 8, p + 8 + len);
      if (name === 'IDAT') idat.push(d); else if (name === 'PLTE') palette = d; else if (name === 'tRNS') clear = d; else if (name === 'IEND') break;
      p += 12 + len;
    }
    if (!idat.length) return null;
    const raw = unpredict(inflate(Core.concat(idat)), new Map([['Predictor', 15], ['Colors', n], ['BitsPerComponent', bits], ['Columns', w]]));
    const row = (w * n * bits + 7) >> 3, out = new Uint8Array(w * h * 4), max = (1 << Math.min(bits, 8)) - 1;
    const at = (y, i) => (bits === 8 ? raw[y * row + i] : bits === 16 ? raw[y * row + i * 2] : (raw[y * row + ((i * bits) >> 3)] >> (8 - bits - ((i * bits) & 7))) & max);
    const key = clear && type === 0 ? [(clear[0] << 8) | clear[1]] : clear && type === 2 ? [0, 2, 4].map((k) => (clear[k] << 8) | clear[k + 1]) : null;   // one colour that stands for "see-through"
    const full = (y, i) => (bits === 16 ? (raw[y * row + i * 2] << 8) | raw[y * row + i * 2 + 1] : at(y, i));
    let coloured = false;
    for (let y = 0, o = 0; y < h; y++) for (let x = 0; x < w; x++, o += 4) {
      let r, g, bl, a = 255;
      if (type === 3) { const i = at(y, x); r = palette[i * 3]; g = palette[i * 3 + 1]; bl = palette[i * 3 + 2]; if (clear && i < clear.length) a = clear[i]; }
      else if (n <= 2) { r = g = bl = bits < 8 ? at(y, x * n) * 255 / max : at(y, x * n); if (n === 2) a = at(y, x * 2 + 1); }
      else { r = at(y, x * n); g = at(y, x * n + 1); bl = at(y, x * n + 2); if (n === 4) a = at(y, x * 4 + 3); }
      if (key && key.every((v, c) => v === full(y, x * n + c))) a = 0;
      if (r !== g || g !== bl) coloured = true;
      out[o] = r; out[o + 1] = g; out[o + 2] = bl; out[o + 3] = a;
    }
    if (coloured) return { w, h, n: 4, data: out };
    const grey = new Uint8Array(w * h);
    for (let i = 0; i < grey.length; i++) { const a = out[i * 4 + 3] / 255; grey[i] = out[i * 4] * a + 255 * (1 - a) + 0.5; }
    return { w, h, n: 1, data: grey };
  }

  // ---- TIFF, the usual output of office scanners and fax servers -------------------------------
  function tiffPdf(b) {
    const le = b[0] === 0x49, v = new DataView(b.buffer, b.byteOffset, b.byteLength);
    const u16 = (p) => v.getUint16(p, le), u32 = (p) => v.getUint32(p, le);
    const out = new Builder(), pages = [], skipped = [];
    for (let ifd = u32(4), guard = 0; ifd && ifd + 2 < b.length && guard < 2000; guard++) {
      const tags = new Map(), n = u16(ifd);
      for (let i = 0; i < n; i++) {
        const e = ifd + 2 + i * 12, type = u16(e + 2), count = u32(e + 4), size = { 1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1 }[type] || 1;
        const at = count * size <= 4 ? e + 8 : u32(e + 8);
        const val = [];
        for (let k = 0; k < Math.min(count, 100000) && at + k * size + size <= b.length; k++) val.push(type === 3 ? u16(at + k * 2) : type === 4 ? u32(at + k * 4) : type === 5 ? u32(at + k * 8) / (u32(at + k * 8 + 4) || 1) : b[at + k]);
        tags.set(u16(e), val);
      }
      const get = (t, d) => (tags.has(t) && tags.get(t).length ? tags.get(t)[0] : d);
      const w = get(256, 0), h = get(257, 0), bits = get(258, 1), comp = get(259, 1), photo = get(262, 0), spp = get(277, 1), rps = Math.min(h, get(278, h));
      const offs = tags.get(273), lens = tags.get(279);
      if (!w || !h || !offs || !lens || get(284, 1) !== 1 || (bits !== 1 && bits !== 8) || ![1, 3, 4].includes(spp)) { skipped.push(pages.length + skipped.length + 1); ifd = u32(ifd + 2 + n * 12); continue; }
      const rows = [];                                    // strips that can simply be joined up
      let strips = offs.map((o, i) => {
        let raw = b.subarray(o, o + lens[i]);
        const y = i * rps, sh = Math.min(rps, h - y), row = (w * spp * bits + 7) >> 3;
        if (get(266, 1) === 2) raw = raw.map((x) => { let r = 0; for (let k = 0; k < 8; k++) r |= ((x >> k) & 1) << (7 - k); return r; });
        const d = imageDict(w, sh, spp, bits);
        if (comp === 4 && offs.length > 1) {              // join the strips, or their edges show as faint seams
          const s = Pictures.decodeG4(raw, w, sh);
          if (s.rows === sh) { rows.push(s.bits); return { fax: true, y, h: sh }; }
        }
        if (comp === 4 || comp === 3 || comp === 2) {
          d.set('Filter', N('CCITTFaxDecode'));
          d.set('DecodeParms', new Map([['K', comp === 4 ? -1 : comp === 3 && get(292, 0) & 1 ? 1 : 0], ['Columns', w], ['Rows', sh], ['BlackIs1', photo === 1], ...(comp === 2 ? [['EncodedByteAlign', true]] : [])]));
          return { ref: out.add(new Stream(d, raw)), y, h: sh };
        }
        if (comp === 7) {
          const t = tags.get(347), tables = t ? Uint8Array.from(t) : null;
          d.set('Filter', N('DCTDecode'));
          return { ref: out.add(new Stream(d, tables ? Core.concat([tables.subarray(0, tables.length - 2), raw.subarray(2)]) : raw)), y, h: sh };
        }
        let data = comp === 5 ? lzw(raw) : comp === 8 || comp === 32946 ? inflate(raw) : comp === 32773 ? runLength(raw) : comp === 1 ? raw : null;
        if (!data) return null;
        if (get(317, 1) === 2) data = unpredict(data, new Map([['Predictor', 2], ['Colors', spp], ['BitsPerComponent', bits], ['Columns', w]]));
        data = data.slice(0, row * sh);
        if (photo === 0) data = data.map((x) => 255 - x);
        if (spp === 4 && photo !== 5) {                   // red, green, blue and a see-through channel: what shows through is white paper
          const rgb = new Uint8Array(w * sh * 3), kind = get(338, 0);
          for (let p = 0, o = 0; o < rgb.length; p += 4) for (let c = 0; c < 3; c++) { const a = kind ? data[p + 3] : 255; rgb[o++] = (kind === 2 ? data[p + c] * a / 255 : data[p + c]) + 255 - a + 0.5; }
          data = rgb; d.set('ColorSpace', N('DeviceRGB'));
        }
        if (photo === 3 && tags.has(320)) {
          const map = tags.get(320), k = map.length / 3, pal = new Uint8Array(k * 3);
          for (let c = 0; c < k; c++) for (let j = 0; j < 3; j++) pal[c * 3 + j] = map[j * k + c] >> 8;
          d.set('ColorSpace', [N('Indexed'), N('DeviceRGB'), k - 1, new Str(Core.str(pal))]);
        }
        rows.push(data);
        return { dict: d, y, h: sh };
      });
      if (rows.length === strips.length && strips[0].fax) {
        const d = Engine.faxDict(w, h);
        d.get('DecodeParms').set('BlackIs1', photo === 1);
        strips = [{ ref: out.add(new Stream(d, Pictures.encodeG4({ w, h, row: (w + 7) >> 3, bits: Core.concat(rows) }))), y: 0, h }];
      } else if (rows.length === strips.length) {
        const [{ dict }] = strips;
        dict.set('Height', h); dict.set('Filter', N('FlateDecode'));
        strips = [{ ref: out.add(new Stream(dict, deflate(Core.concat(rows), 7))), y: 0, h }];
      }
      if (strips.some((s) => !s || !s.ref)) skipped.push(pages.length + skipped.length + 1);
      else {
        const per = get(296, 2) === 3 ? 2.54 : 1;
        pages.push(sheet(out, strips, w, h, get(274, 1), Math.round(get(282, 0) * per), get(282, 0) > 0 && get(283, 0) > 0 ? Math.max(0.25, Math.min(4, get(282, 0) / get(283, 0))) : 1));
      }
      ifd = u32(ifd + 2 + n * 12);
    }
    if (!pages.length) throw new PdfProblem('format', 'This TIFF is stored in a way it cannot read. Open it in Preview or Photos and save it as a PDF or JPEG.');
    return { pdf: finish(out, pages), skipped };
  }

  // Plain text keeps its own line breaks and its indents.
  // Returns { pdf, notes }.
  const textPdf = (text, faces) => Setter.lay(text.replace(/\t/g, '    ').replace(/\f/g, '').split('\n').map((line) => ({ runs: line.trim() ? [{ text: line.trim() }] : [], size: 10.5, indent: Math.min(160, (line.length - line.trimStart().length) * 4) })), faces);

  return { kindOf, jpegPdf, pixelsPdf, packPixels, readPng, tiffPdf, textPdf, plainJpeg, imageDict, finish };
})();
