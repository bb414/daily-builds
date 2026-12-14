// ---------------------------------------------------------------------------
// JPEG: walk the segments, find the frame, the scans, the end and anything after it.
// ---------------------------------------------------------------------------

const STD_LUMA = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99];
const ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63];

function segmentType(b, seg) {
  const m = seg.marker, s = seg.start;
  if (m === 0xE0) return startsWithAscii(b, s, 'JFIF\0') ? 'jfif' : startsWithAscii(b, s, 'JFXX\0') ? 'jfxx' : 'app0';
  if (m === 0xE1) {
    if (startsWithAscii(b, s, 'Exif\0')) return 'exif';
    if (startsWithAscii(b, s, 'http://ns.adobe.com/xap/1.0/\0')) return 'xmp';
    if (startsWithAscii(b, s, 'http://ns.adobe.com/xmp/extension/\0')) return 'xmpext';
    return 'app1';
  }
  if (m === 0xE2) {
    if (startsWithAscii(b, s, 'ICC_PROFILE\0')) return 'icc';
    if (startsWithAscii(b, s, 'MPF\0')) return 'mpf';
    return 'app2';
  }
  if (m === 0xEB && startsWithAscii(b, s, 'JP')) return 'jumbf';
  if (m === 0xED) return startsWithAscii(b, s, 'Photoshop 3.0\0') ? 'photoshop' : 'app13';
  if (m === 0xEE) return startsWithAscii(b, s, 'Adobe') ? 'adobe' : 'app14';
  if (m === 0xFE) return 'comment';
  if (m >= 0xE0 && m <= 0xEF) return 'app' + (m - 0xE0);
  if (m === 0xDB) return 'dqt';
  if (m === 0xC4) return 'dht';
  if (m === 0xDD) return 'dri';
  if (m === 0xDA) return 'sos';
  if (isSof(m)) return 'sof';
  return 'other';
}

function parseJpeg(bytes) {
  const b = toBytes(bytes);
  const r = { segments: [], frame: null, eoi: -1, truncated: false, damaged: '', trailing: 0, trailingKind: '', quality: null, scans: 0 };
  if (b.length < 4 || b[0] !== 0xFF || b[1] !== 0xD8) { r.damaged = 'It does not start like a JPEG.'; return r; }
  let o = 2;
  const n = b.length;
  while (o < n) {
    if (b[o] !== 0xFF) {
      r.damaged = 'The file has stray data at byte ' + o + '.';
      break;
    }
    let m = b[o + 1];
    while (m === 0xFF && o + 2 < n) { o++; m = b[o + 1]; }
    if (o + 1 >= n) { r.truncated = true; break; }
    if (m === 0xD8 || m === 0x01 || (m >= 0xD0 && m <= 0xD7)) { o += 2; continue; }
    if (m === 0xD9) { r.eoi = o; break; }
    if (o + 4 > n) { r.truncated = true; break; }
    const len = rd16(b, o + 2);
    if (len < 2) { r.damaged = 'A segment has an impossible length.'; break; }
    const seg = { marker: m, offset: o, start: o + 4, end: o + 2 + len, type: '' };
    if (seg.end > n) { r.truncated = true; seg.end = n; seg.type = segmentType(b, seg); r.segments.push(seg); break; }
    seg.type = segmentType(b, seg);
    if (seg.type === 'sof' && !r.frame && len >= 8) {
      r.frame = {
        precision: b[o + 4], height: rd16(b, o + 5), width: rd16(b, o + 7), components: b[o + 9],
        progressive: m === 0xC2 || m === 0xC6 || m === 0xCA || m === 0xCE,
        lossless: m === 0xC3 || m === 0xC7 || m === 0xCB || m === 0xCF,
        arithmetic: m >= 0xC9
      };
    }
    if (seg.type === 'dqt' && r.quality === null) r.quality = estimateQuality(b, seg.start, seg.end);
    if (seg.type === 'sos') {
      r.scans++;
      let p = seg.end;
      let found = false;
      while (p < n) {
        p = b.indexOf(0xFF, p);
        if (p < 0 || p + 1 >= n) { p = n; break; }
        const nx = b[p + 1];
        if (nx === 0x00 || (nx >= 0xD0 && nx <= 0xD7) || nx === 0xFF) { p += (nx === 0xFF ? 1 : 2); continue; }
        found = true;
        break;
      }
      seg.scanEnd = p;
      r.segments.push(seg);
      if (!found) { r.truncated = true; break; }
      o = p;
      continue;
    }
    r.segments.push(seg);
    o = seg.end;
  }
  if (r.eoi >= 0) {
    r.trailing = n - (r.eoi + 2);
    if (r.trailing > 0) r.trailingKind = trailingKind(b, r.eoi + 2);
  } else if (!r.damaged) {
    r.truncated = true;
  }
  return r;
}

function trailingKind(b, at) {
  const n = b.length;
  // Look in the first 64 bytes after the end marker for known starts.
  const lim = Math.min(n, at + 64);
  for (let i = at; i < lim; i++) {
    if (startsWithAscii(b, i, 'ftyp') && i >= 4) return 'video';
    if (b[i] === 0xFF && b[i + 1] === 0xD8 && b[i + 2] === 0xFF) return 'image';
  }
  if (n - at >= 4 && startsWithAscii(b, n - 4, 'SEFT')) return 'samsung';
  let zeros = true;
  for (let i = at; i < lim; i++) if (b[i] !== 0 && b[i] !== 0xFF) { zeros = false; break; }
  return zeros ? 'padding' : 'data';
}

function estimateQuality(b, s, e) {
  // Compares the brightness table with the standard one to estimate the quality setting
  // (the same idea as libjpeg's scaling, run backwards).
  let o = s;
  while (o < e) {
    const pq = b[o] >> 4, tq = b[o] & 15;
    const size = pq ? 128 : 64;
    if (o + 1 + size > e) return null;
    if (tq === 0) {
      let sum = 0;
      for (let i = 0; i < 64; i++) {
        const q = pq ? rd16(b, o + 1 + i * 2) : b[o + 1 + i];
        sum += q * 100 / STD_LUMA[ZIGZAG[i]];
      }
      const scale = sum / 64;
      if (scale <= 0) return null;
      let qual = scale <= 100 ? (200 - scale) / 2 : 5000 / scale;
      qual = Math.max(1, Math.min(100, Math.round(qual)));
      return qual;
    }
    o += 1 + size;
  }
  return null;
}

function inspectJpeg(b, rec) {
  const j = parseJpeg(b);
  rec.jpeg = j;
  if (j.frame) {
    rec.storedWidth = j.frame.width; rec.storedHeight = j.frame.height;
    rec.progressive = j.frame.progressive;
    rec.cmyk = j.frame.components === 4;
    if (j.frame.lossless || j.frame.arithmetic) rec.problems.push({ level: 'stop', code: 'jpeg-unusual', text: 'This JPEG uses a rare kind of compression (' + (j.frame.lossless ? 'lossless' : 'arithmetic') + ') that most browsers cannot open.' });
  } else {
    rec.problems.push({ level: 'stop', code: 'no-frame', text: 'No picture data was found in this JPEG; it may be damaged or cut off very early.' });
  }
  rec.quality = j.quality;
  if (j.truncated) rec.problems.push({ level: 'warn', code: 'truncated', text: 'The file is cut short (it may not have finished downloading or copying). The bottom of the picture may be grey or missing.' });
  if (j.damaged) rec.problems.push({ level: 'warn', code: 'damaged', text: j.damaged });
  const iccParts = [];
  for (const seg of j.segments) {
    const t = seg.type;
    rec.metaBytes += (t === 'sof' || t === 'sos' || t === 'dqt' || t === 'dht' || t === 'dri') ? 0 : (seg.end - seg.offset);
    if (t === 'exif') {
      rec.exifRaw = parseTiff(b.subarray(0, seg.end), seg.start + 6);
      rec.exif = rec.exifRaw.summary;
    } else if (t === 'xmp') {
      const hdr = 'http://ns.adobe.com/xap/1.0/\0'.length;
      rec.xmpText += utf8(b, seg.start + hdr, seg.end);
    } else if (t === 'xmpext') {
      rec.xmpExtended += seg.end - seg.start;
    } else if (t === 'icc') {
      iccParts.push({ seq: b[seg.start + 12], data: b.subarray(seg.start + 14, seg.end) });
    } else if (t === 'photoshop') {
      const irb = parsePhotoshopIrb(b, seg.start + 14, seg.end);
      if (irb.iptc) rec.iptc = irb.iptc;
    } else if (t === 'comment') {
      const c = decodeMaybeUtf8(b, seg.start, seg.end).replace(/\0+$/, '').trim();
      if (c) rec.comments.push(c);
    } else if (t === 'jumbf') {
      rec.contentCredentials = true;
    } else if (t === 'mpf') {
      rec.mpf = true;
    } else if (/^app\d+$|^app1$|^app2$|^app13$|^app14$|^app0$/.test(t)) {
      rec.otherAppBytes += seg.end - seg.offset;
    }
  }
  if (iccParts.length) {
    iccParts.sort((a, c) => a.seq - c.seq);
    rec.iccName = iccName(concatBytes(iccParts.map(p => p.data))) || 'embedded profile';
  }
  if (j.trailing > 0) {
    rec.trailing = { bytes: j.trailing, kind: j.trailingKind };
  }
}

// ---------------------------------------------------------------------------
// PNG: chunks.
// ---------------------------------------------------------------------------

function parsePng(bytes) {
  const b = toBytes(bytes);
  const r = { chunks: [], ihdr: null, truncated: false, badCrc: 0, iend: false };
  let o = 8;
  while (o + 8 <= b.length) {
    const len = rd32(b, o);
    const type = ascii(b, o + 4, o + 8);
    if (!/^[A-Za-z]{4}$/.test(type)) { r.truncated = true; break; }
    const start = o + 8, end = start + len;
    if (end + 4 > b.length) { r.truncated = true; r.chunks.push({ type, offset: o, start, end: Math.min(end, b.length), len, cut: true }); break; }
    const crcOk = crc32(b, o + 4, end) === rd32(b, end);
    if (!crcOk) r.badCrc++;
    r.chunks.push({ type, offset: o, start, end, len, crcOk });
    if (type === 'IHDR' && len >= 13) {
      r.ihdr = { width: rd32(b, start), height: rd32(b, start + 4), depth: b[start + 8], colourType: b[start + 9], interlace: b[start + 12] };
    }
    o = end + 4;
    if (type === 'IEND') { r.iend = true; break; }
  }
  if (!r.iend) r.truncated = true;
  r.trailing = r.iend ? b.length - o : 0;
  return r;
}

function pngText(b, ch) {
  const z = b.indexOf(0, ch.start);
  if (z < 0 || z >= ch.end) return null;
  const key = latin1(b, ch.start, z);
  if (ch.type === 'tEXt') return { key, text: latin1(b, z + 1, ch.end) };
  if (ch.type === 'zTXt') {
    try { const d = zlibInflate(b.subarray(z + 2, ch.end), 4 * 1024 * 1024); return { key, text: latin1(d, 0, d.length) }; }
    catch (e) { return { key, text: '', error: e.message }; }
  }
  if (ch.type === 'iTXt') {
    const comp = b[z + 1];
    let p = z + 3;
    const l1 = b.indexOf(0, p); if (l1 < 0 || l1 >= ch.end) return { key, text: '' };
    const l2 = b.indexOf(0, l1 + 1); if (l2 < 0 || l2 >= ch.end) return { key, text: '' };
    p = l2 + 1;
    if (comp) {
      try { const d = zlibInflate(b.subarray(p, ch.end), 4 * 1024 * 1024); return { key, text: utf8(d, 0, d.length) }; }
      catch (e) { return { key, text: '', error: e.message }; }
    }
    return { key, text: utf8(b, p, ch.end) };
  }
  return null;
}

function inspectPng(b, rec) {
  const p = parsePng(b);
  rec.png = p;
  if (p.ihdr) {
    rec.storedWidth = p.ihdr.width; rec.storedHeight = p.ihdr.height;
    rec.hasAlpha = p.ihdr.colourType === 4 || p.ihdr.colourType === 6 ? true : false;
    rec.bitDepth = p.ihdr.depth;
  } else {
    rec.problems.push({ level: 'stop', code: 'no-frame', text: 'This PNG has no header chunk; it is damaged.' });
  }
  if (p.truncated) rec.problems.push({ level: 'warn', code: 'truncated', text: 'The file is cut short. Part of the picture may be missing.' });
  if (p.badCrc) rec.problems.push({ level: 'warn', code: 'damaged', text: p.badCrc + ' part' + (p.badCrc === 1 ? '' : 's') + ' of this PNG fail their checksum; the file has been damaged.' });
  for (const ch of p.chunks) {
    const t = ch.type;
    if (t === 'tRNS') rec.hasAlpha = true;
    if (t === 'acTL') { rec.animated = true; rec.frames = rd32(b, ch.start); }
    if (t === 'tEXt' || t === 'zTXt' || t === 'iTXt') {
      rec.metaBytes += ch.len + 12;
      const tx = pngText(b, ch);
      if (!tx) continue;
      if (tx.key === 'XML:com.adobe.xmp') rec.xmpText += tx.text;
      else if (/^Raw profile type (exif|APP1)$/i.test(tx.key)) {
        const hex = tx.text.replace(/^[\s\S]*?\n\s*\d+\s*\n/, '').replace(/[^0-9a-f]/gi, '');
        const raw = new Uint8Array(hex.length >> 1);
        for (let i = 0; i < raw.length; i++) raw[i] = parseInt(hex.substr(i * 2, 2), 16);
        const at = startsWithAscii(raw, 0, 'Exif\0\0') ? 6 : 0;
        const t2 = parseTiff(raw, at);
        if (t2.ok && !rec.exif) { rec.exifRaw = t2; rec.exif = t2.summary; }
      } else rec.texts.push(tx);
    }
    if (t === 'eXIf') {
      rec.metaBytes += ch.len + 12;
      const at = startsWithAscii(b, ch.start, 'Exif\0\0') ? ch.start + 6 : ch.start;
      rec.exifRaw = parseTiff(b.subarray(0, ch.end), at);
      rec.exif = rec.exifRaw.summary;
    }
    if (t === 'iCCP') {
      const z = b.indexOf(0, ch.start);
      rec.iccName = z > ch.start && z < ch.end ? latin1(b, ch.start, z) : 'embedded profile';
    }
    if (t === 'tIME') rec.pngTime = rd16(b, ch.start) + '-' + pad2(b[ch.start + 2]) + '-' + pad2(b[ch.start + 3]) + ' ' + pad2(b[ch.start + 4]) + ':' + pad2(b[ch.start + 5]);
    if (t === 'caBX') { rec.contentCredentials = true; rec.metaBytes += ch.len + 12; }
  }
}

function pad2(n) { return (n < 10 ? '0' : '') + n; }

// ---------------------------------------------------------------------------
// WebP: RIFF chunks.
// ---------------------------------------------------------------------------

function parseWebp(bytes) {
  const b = toBytes(bytes);
  const r = { chunks: [], width: 0, height: 0, flags: 0, truncated: false, riffSize: rd32(b, 4, true) };
  let o = 12;
  while (o + 8 <= b.length) {
    const type = ascii(b, o, o + 4);
    const len = rd32(b, o + 4, true);
    const start = o + 8, end = start + len;
    if (end > b.length) { r.truncated = true; r.chunks.push({ type, offset: o, start, end: b.length, len, cut: true }); break; }
    r.chunks.push({ type, offset: o, start, end, len });
    if (type === 'VP8X' && len >= 10) {
      r.flags = b[start];
      r.width = rd24le(b, start + 4) + 1; r.height = rd24le(b, start + 7) + 1;
    } else if (type === 'VP8 ' && len >= 10 && !r.width) {
      r.width = rd16(b, start + 6, true) & 0x3FFF; r.height = rd16(b, start + 8, true) & 0x3FFF;
    } else if (type === 'VP8L' && len >= 5 && !r.width) {
      const v = rd32(b, start + 1, true);
      r.width = (v & 0x3FFF) + 1; r.height = ((v >>> 14) & 0x3FFF) + 1;
    }
    o = end + (len & 1);
  }
  if (r.riffSize + 8 > b.length) r.truncated = true;
  return r;
}

function inspectWebp(b, rec) {
  const w = parseWebp(b);
  rec.webp = w;
  rec.storedWidth = w.width; rec.storedHeight = w.height;
  if (!w.width) rec.problems.push({ level: 'stop', code: 'no-frame', text: 'No picture data was found in this WebP; it is damaged.' });
  if (w.truncated) rec.problems.push({ level: 'warn', code: 'truncated', text: 'The file is cut short. Part of the picture may be missing.' });
  rec.hasAlpha = !!(w.flags & 0x10) || w.chunks.some(c => c.type === 'ALPH');
  const frames = w.chunks.filter(c => c.type === 'ANMF').length;
  if (frames) rec.frames = frames;
  for (const ch of w.chunks) {
    if (ch.type === 'ANIM') rec.animated = true;
    if (ch.type === 'EXIF') {
      rec.metaBytes += ch.len + 8;
      const at = startsWithAscii(b, ch.start, 'Exif\0\0') ? ch.start + 6 : ch.start;
      rec.exifRaw = parseTiff(b.subarray(0, ch.end), at);
      rec.exif = rec.exifRaw.summary;
    }
    if (ch.type === 'XMP ') { rec.metaBytes += ch.len + 8; rec.xmpText += utf8(b, ch.start, ch.end); }
    if (ch.type === 'ICCP') rec.iccName = iccName(b.subarray(ch.start, ch.end)) || 'embedded profile';
  }
}

// ---------------------------------------------------------------------------
// GIF: blocks.
// ---------------------------------------------------------------------------

function skipSubBlocks(b, o) {
  while (o < b.length) {
    const n = b[o];
    if (n === 0) return o + 1;
    o += n + 1;
  }
  return -1;
}

function parseGif(bytes) {
  const b = toBytes(bytes);
  const r = { width: rd16(b, 6, true), height: rd16(b, 8, true), frames: 0, comments: [], blocks: [], truncated: false, xmp: false, trailer: false };
  let o = 13;
  if (b[10] & 0x80) o += 3 * (1 << ((b[10] & 7) + 1));
  while (o < b.length) {
    const c = b[o];
    if (c === 0x3B) { r.trailer = true; r.blocks.push({ kind: 'trailer', start: o, end: o + 1 }); break; }
    if (c === 0x21) {
      const label = b[o + 1];
      let kind = 'ext';
      if (label === 0xFE) kind = 'comment';
      else if (label === 0xF9) kind = 'gce';
      else if (label === 0xFF) {
        const id = ascii(b, o + 3, o + 14);
        kind = id.indexOf('XMP Data') === 0 ? 'xmp' : id.indexOf('NETSCAPE') === 0 || id.indexOf('ANIMEXTS') === 0 ? 'loop' : 'app';
      }
      const end = skipSubBlocks(b, o + 2);
      if (end < 0) { r.truncated = true; break; }
      if (kind === 'comment') {
        const parts = [];
        let p = o + 2;
        while (p < end - 1) { const n = b[p]; parts.push(latin1(b, p + 1, p + 1 + n)); p += n + 1; }
        r.comments.push(parts.join('').trim());
      }
      if (kind === 'xmp') r.xmp = true;
      r.blocks.push({ kind, start: o, end });
      o = end;
    } else if (c === 0x2C) {
      let p = o + 10;
      if (b[o + 9] & 0x80) p += 3 * (1 << ((b[o + 9] & 7) + 1));
      p += 1;
      const end = skipSubBlocks(b, p);
      if (end < 0) { r.truncated = true; break; }
      r.frames++;
      r.blocks.push({ kind: 'image', start: o, end });
      o = end;
    } else {
      r.truncated = true;
      break;
    }
  }
  if (!r.trailer) r.truncated = true;
  return r;
}

function inspectGif(b, rec) {
  const g = parseGif(b);
  rec.gif = g;
  rec.storedWidth = g.width; rec.storedHeight = g.height;
  rec.frames = g.frames;
  rec.animated = g.frames > 1;
  rec.hasAlpha = 'maybe';
  for (const c of g.comments) if (c) rec.comments.push(c);
  for (const bl of g.blocks) if (bl.kind === 'comment' || bl.kind === 'xmp') rec.metaBytes += bl.end - bl.start;
  if (g.xmp) rec.xmpPresentNoText = true;
  if (g.truncated) rec.problems.push({ level: 'warn', code: 'truncated', text: 'The file is cut short. Some frames may be missing.' });
}

// ---------------------------------------------------------------------------
// HEIC and AVIF: ISO boxes. The pictures inside need a decoder most browsers lack,
// but the metadata can still be read.
// ---------------------------------------------------------------------------

function boxes(b, s, e) {
  const out = [];
  let o = s;
  while (o + 8 <= e) {
    let size = rd32(b, o);
    const type = ascii(b, o + 4, o + 8);
    let hdr = 8;
    if (size === 1) { if (o + 16 > e) break; size = rd32(b, o + 8) * 4294967296 + rd32(b, o + 12); hdr = 16; }
    else if (size === 0) size = e - o;
    if (size < hdr || o + size > e) { out.push({ type, start: o + hdr, end: e, offset: o, cut: true }); break; }
    out.push({ type, start: o + hdr, end: o + size, offset: o });
    o += size;
  }
  return out;
}

function readUintN(b, o, n) {
  if (n === 0) return 0;
  if (n === 4) return rd32(b, o);
  if (n === 8) return rd32(b, o) * 4294967296 + rd32(b, o + 4);
  if (n === 2) return rd16(b, o);
  return b[o];
}

function parseHeif(bytes) {
  const b = toBytes(bytes);
  const r = { brand: '', width: 0, height: 0, rotation: 0, exif: null, xmp: '', items: 0, truncated: false };
  const top = boxes(b, 0, b.length);
  const ftyp = top.find(x => x.type === 'ftyp');
  if (ftyp) r.brand = ascii(b, ftyp.start, ftyp.start + 4).trim();
  if (top.some(x => x.cut)) r.truncated = true;
  const meta = top.find(x => x.type === 'meta');
  if (!meta) return r;
  const kids = boxes(b, meta.start + 4, meta.end);
  const pitm = kids.find(x => x.type === 'pitm');
  let primary = 0;
  if (pitm) primary = b[pitm.start] === 0 ? rd16(b, pitm.start + 4) : rd32(b, pitm.start + 4);
  const items = {};
  const iinf = kids.find(x => x.type === 'iinf');
  if (iinf) {
    const v = b[iinf.start];
    const cnt = v === 0 ? rd16(b, iinf.start + 4) : rd32(b, iinf.start + 4);
    const entries = boxes(b, iinf.start + 4 + (v === 0 ? 2 : 4), iinf.end).filter(x => x.type === 'infe');
    r.items = cnt;
    for (const infe of entries) {
      const iv = b[infe.start];
      if (iv < 2) continue;
      const id = iv === 2 ? rd16(b, infe.start + 4) : rd32(b, infe.start + 4);
      const at = infe.start + 4 + (iv === 2 ? 2 : 4) + 2;
      const itype = ascii(b, at, at + 4);
      let content = '';
      if (itype === 'mime') {
        const z = b.indexOf(0, at + 4);
        if (z > 0 && z < infe.end) { const z2 = b.indexOf(0, z + 1); content = ascii(b, z + 1, z2 > 0 && z2 < infe.end ? z2 : infe.end); }
      }
      items[id] = { type: itype, content, extents: [] };
    }
  }
  const iloc = kids.find(x => x.type === 'iloc');
  if (iloc) {
    const v = b[iloc.start];
    let p = iloc.start + 4;
    const offSize = b[p] >> 4, lenSize = b[p] & 15, baseSize = b[p + 1] >> 4, idxSize = v === 1 || v === 2 ? b[p + 1] & 15 : 0;
    p += 2;
    const cnt = v < 2 ? rd16(b, p) : rd32(b, p); p += v < 2 ? 2 : 4;
    for (let i = 0; i < cnt && p < iloc.end; i++) {
      const id = v < 2 ? rd16(b, p) : rd32(b, p); p += v < 2 ? 2 : 4;
      let method = 0;
      if (v === 1 || v === 2) { method = rd16(b, p) & 15; p += 2; }
      p += 2;
      const baseOff = readUintN(b, p, baseSize); p += baseSize;
      const ext = rd16(b, p); p += 2;
      const exts = [];
      for (let k = 0; k < ext; k++) {
        p += idxSize;
        const eo = readUintN(b, p, offSize); p += offSize;
        const el = readUintN(b, p, lenSize); p += lenSize;
        exts.push({ offset: baseOff + eo, length: el });
      }
      if (items[id] && method === 0) items[id].extents = exts;
    }
  }
  const iprp = kids.find(x => x.type === 'iprp');
  if (iprp) {
    const ip = boxes(b, iprp.start, iprp.end);
    const ipco = ip.find(x => x.type === 'ipco');
    const ipma = ip.find(x => x.type === 'ipma');
    const props = ipco ? boxes(b, ipco.start, ipco.end) : [];
    if (ipma) {
      const v = b[ipma.start], flags = b[ipma.start + 3];
      let p = ipma.start + 4;
      const cnt = rd32(b, p); p += 4;
      for (let i = 0; i < cnt && p < ipma.end; i++) {
        const id = v < 1 ? rd16(b, p) : rd32(b, p); p += v < 1 ? 2 : 4;
        const n = b[p++];
        for (let k = 0; k < n; k++) {
          let idx;
          if (flags & 1) { idx = rd16(b, p) & 0x7FFF; p += 2; } else { idx = b[p] & 0x7F; p += 1; }
          if (id !== primary || !idx) continue;
          const pr = props[idx - 1];
          if (!pr) continue;
          if (pr.type === 'ispe') { r.width = rd32(b, pr.start + 4); r.height = rd32(b, pr.start + 8); }
          if (pr.type === 'irot') r.rotation = (b[pr.start] & 3) * 90;
        }
      }
    }
  }
  for (const id in items) {
    const it = items[id];
    if (!it.extents.length) continue;
    const ex = it.extents[0];
    if (ex.offset + ex.length > b.length) { r.truncated = true; continue; }
    if (it.type === 'Exif') {
      const skip = rd32(b, ex.offset);
      const at = ex.offset + 4 + skip;
      if (at < ex.offset + ex.length) r.exif = parseTiff(b.subarray(0, ex.offset + ex.length), at);
    } else if (it.type === 'mime' && /rdf\+xml/.test(it.content)) {
      r.xmp = utf8(b, ex.offset, ex.offset + ex.length);
    }
  }
  return r;
}

function inspectHeif(b, rec) {
  const h = parseHeif(b);
  rec.heif = h;
  rec.storedWidth = h.width; rec.storedHeight = h.height;
  rec.heifRotation = h.rotation;
  if (h.exif && h.exif.ok) { rec.exifRaw = h.exif; rec.exif = h.exif.summary; rec.metaBytes += 0; }
  if (h.xmp) rec.xmpText += h.xmp;
  if (h.truncated) rec.problems.push({ level: 'warn', code: 'truncated', text: 'The file is cut short.' });
}

function inspectBmp(b, rec) {
  rec.storedWidth = Math.abs(rd32(b, 18, true) | 0);
  rec.storedHeight = Math.abs(rd32(b, 22, true) | 0);
  rec.hasAlpha = rd16(b, 28, true) === 32 ? 'maybe' : false;
}

// Camera RAW files cannot be developed in a browser, but cameras save a JPEG preview
// inside them (often the full size). This finds the largest one, never the RAW data
// itself (which is often stored as a lossless JPEG that browsers cannot open).
function rawPreview(bytes) {
  const b = toBytes(bytes);
  const found = [];
  const add = (off, len) => {
    if (!(len > 0) || off < 8 || off + len > b.length || b[off] !== 0xFF || b[off + 1] !== 0xD8) return;
    const f = jpegFrameSize(b.subarray(off, off + len));
    if (!f || f.lossless || !f.width || !f.height) return;
    if (found.some(c => c.offset === off)) return;
    found.push({ offset: off, length: len, width: f.width, height: f.height });
  };
  const tiff = (b[0] === 0x49 && b[1] === 0x49) || (b[0] === 0x4D && b[1] === 0x4D);
  if (tiff && b.length >= 8) {
    const le = b[0] === 0x49;
    const seen = {};
    const visit = (off, depth) => {
      if (!off || seen[off] || depth > 5 || off + 2 > b.length) return;
      seen[off] = true;
      const ifd = readIfd(b, 0, off, le, []);
      if (!ifd) return;
      const v = t => tagValue(ifd, t);
      const jo = v(0x0201), jl = v(0x0202), comp = v(0x0103), so = v(0x0111), sc = v(0x0117);
      if (Array.isArray(jo) && Array.isArray(jl)) add(jo[0], jl[0]);
      if (Array.isArray(so) && Array.isArray(sc) && so.length === 1 && Array.isArray(comp) && (comp[0] === 6 || comp[0] === 7)) add(so[0], sc[0]);
      const jfr = tagEntry(ifd, 0x002E);
      if (jfr && jfr.size > 4) add(jfr.valAt, jfr.count);
      const subs = v(0x014A);
      if (Array.isArray(subs)) subs.forEach(s => visit(s, depth + 1));
      if (ifd.next) visit(ifd.next, depth + 1);
    };
    visit(rd32(b, 4, le), 0);
  } else if (startsWithAscii(b, 4, 'ftyp')) {
    // Canon CR3 keeps its preview in a box marked PRVW.
    const lim = Math.min(b.length, 4 * 1024 * 1024);
    for (let i = 0; i + 4 <= lim; i++) {
      if (b[i] !== 0x50 || !startsWithAscii(b, i, 'PRVW')) continue;
      for (let k = i + 4; k < Math.min(i + 64, b.length - 2); k++) {
        if (b[k] === 0xFF && b[k + 1] === 0xD8 && b[k + 2] === 0xFF) {
          const j = parseJpeg(b.subarray(k));
          if (j.eoi > 0) add(k, j.eoi + 2);
          break;
        }
      }
      break;
    }
  }
  found.sort((a, c) => c.width * c.height - a.width * a.height || a.offset - c.offset);
  return found[0] || null;
}

function inspectTiffFile(b, rec) {
  const t = parseTiff(b, 0);
  if (t.ok) {
    rec.exifRaw = t; rec.exif = t.summary;
    rec.storedWidth = t.summary.width; rec.storedHeight = t.summary.height;
  }
}
