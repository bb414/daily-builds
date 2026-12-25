// ------------------------------------------------------------------ what kind of file is this?
function bytesStartWith(b, sig, at) {
  at = at || 0;
  if (!b || b.length < at + sig.length) return false;
  for (let i = 0; i < sig.length; i += 1) if (b[at + i] !== sig[i]) return false;
  return true;
}
function latin1(b, start, end) {
  let s = '';
  const stop = Math.min(b.length, end === undefined ? b.length : end);
  for (let i = Math.max(0, start || 0); i < stop; i += 1) s += String.fromCharCode(b[i]);
  return s;
}
function indexOfAscii(b, str, from) {
  const first = str.charCodeAt(0);
  outer: for (let i = from || 0; i <= b.length - str.length; i += 1) {
    if (b[i] !== first) continue;
    for (let j = 1; j < str.length; j += 1) if (b[i + j] !== str.charCodeAt(j)) continue outer;
    return i;
  }
  return -1;
}
function lastIndexOfAscii(b, str, from) {
  const start = Math.min(from === undefined ? b.length - str.length : from, b.length - str.length);
  outer: for (let i = start; i >= 0; i -= 1) {
    for (let j = 0; j < str.length; j += 1) if (b[i + j] !== str.charCodeAt(j)) continue outer;
    return i;
  }
  return -1;
}

// Identify a file from its first bytes, whatever it is called.
function sniff(bytes, name) {
  const b = bytes;
  const lower = String(name || '').toLowerCase();
  if (!b || b.length === 0) return { type: 'empty', why: 'The file is empty (0 bytes). It may not have finished downloading.' };
  const head = latin1(b, 0, Math.min(b.length, 1024));
  if (head.indexOf('%PDF-') >= 0) return { type: 'pdf' };
  // text files may start with a UTF-8 byte order mark
  const bom = bytesStartWith(b, [0xef, 0xbb, 0xbf]) ? 3 : 0;
  if (bytesStartWith(b, [0xff, 0xd8, 0xff])) return { type: 'jpeg' };
  if (bytesStartWith(b, [0x89, 0x50, 0x4e, 0x47])) return { type: 'png' };
  if (bytesStartWith(b, [0x47, 0x49, 0x46, 0x38])) return { type: 'gif' };
  if (bytesStartWith(b, [0x52, 0x49, 0x46, 0x46]) && latin1(b, 8, 12) === 'WEBP') return { type: 'webp' };
  if (latin1(b, 4, 8) === 'ftyp') {
    const brand = latin1(b, 8, 12);
    if (/heic|heix|mif1|msf1|hevc/.test(brand)) return { type: 'heic', why: 'This is an iPhone HEIC photo, which browsers cannot open yet. On the iPhone, choose Settings, Camera, Formats, Most Compatible, or share the photo as JPEG first.' };
    if (/avif/.test(brand)) return { type: 'avif' };
    return { type: 'video', why: 'This looks like a video, not a document or a photo.' };
  }
  if (bytesStartWith(b, [0x50, 0x4b, 0x03, 0x04])) {
    const listing = latin1(b, 0, Math.min(b.length, 4000));
    if (/word\//.test(listing) || /\.docx$/.test(lower)) return { type: 'docx', why: 'This is a Word document. In Word or Google Docs, choose File, Save as (or Download) PDF, then bring in the PDF.' };
    if (/ppt\//.test(listing) || /\.pptx$/.test(lower)) return { type: 'pptx', why: 'This is a PowerPoint file. Choose File, Export (or Save as) PDF in PowerPoint, Keynote or Google Slides, then bring in the PDF.' };
    if (/xl\//.test(listing)) return { type: 'xlsx', why: 'This is a spreadsheet. Save it as PDF from Excel or Google Sheets first.' };
    return { type: 'zip', why: 'This is a zip. Open it and bring in the PDFs inside.' };
  }
  if (bytesStartWith(b, [0xd0, 0xcf, 0x11, 0xe0])) return { type: 'ole', why: 'This is an old-style Office file (.doc or .ppt). Save it as PDF from Word or PowerPoint first.' };
  const text = latin1(b, bom, Math.min(b.length, 1024)).trim().slice(0, 200).toLowerCase();
  if (/^<!doctype html|^<html|<head|<body/.test(text)) {
    return { type: 'html', why: 'This is a web page saved with a .pdf name, which often happens when a download link has expired or needs a sign-in. Open the link again and download the real PDF.' };
  }
  if (/^\{\s*"/.test(text) && /fold here/.test(text)) return { type: 'job' };
  if (/\.pdf$/.test(lower)) return { type: 'not-pdf', why: 'This is called a PDF but does not start like one, so it is probably damaged or a different kind of file.' };
  return { type: 'unknown', why: 'This is not a PDF or a photo Fold here can read.' };
}

// Facts that can be read from a PDF's raw bytes before opening it properly.
function pdfQuickFacts(b) {
  const size = b.length;
  const headAt = indexOfAscii(b, '%PDF-', 0);
  const version = headAt >= 0 ? latin1(b, headAt + 5, headAt + 8).replace(/[^0-9.]/g, '') : null;
  const tail = latin1(b, Math.max(0, size - 2048), size);
  const hasEOF = tail.indexOf('%%EOF') >= 0;
  const encryptAt = lastIndexOfAscii(b, '/Encrypt', size - 8);
  let encrypted = false;
  if (encryptAt >= 0) {
    // ignore the word inside a document's text: it must be followed by a reference or a dictionary
    const after = latin1(b, encryptAt + 8, encryptAt + 40);
    encrypted = /^\s*(\d+\s+\d+\s+R|<<)/.test(after);
  }
  const startxref = lastIndexOfAscii(b, 'startxref', size - 9);
  let xrefOk = false;
  if (startxref >= 0) {
    const m = /startxref\s+(\d+)/.exec(latin1(b, startxref, Math.min(size, startxref + 40)));
    if (m) {
      const at = Number(m[1]);
      const there = latin1(b, at, Math.min(size, at + 20));
      xrefOk = at < size && (/^\s*xref/.test(there) || /^\s*\d+\s+\d+\s+obj/.test(there));
    }
  }
  return { size, headAt, version, hasEOF, encrypted, xrefOk, cutShort: !hasEOF };
}

// A file that stops part way gets the ending it lacks, so what survived can be found again:
// the half-written object at the end is dropped, then a trailer names the document's catalog
// and points readers at a cross-reference they must rebuild (the companion does the same).
function repairCutShort(b) {
  const s = latin1(b, 0, b.length);
  const end = s.lastIndexOf('endobj');
  if (end < 0) return null;
  const whole = s.slice(0, end + 6);
  const objs = /(\d+)\s+(\d+)\s+obj\b/g;
  let m; let max = -1; let root = '';
  while ((m = objs.exec(whole))) {
    max = Math.max(max, Number(m[1]));
    const stop = whole.indexOf('endobj', m.index);
    if (/\/Type\s*\/Catalog\b/.test(whole.slice(m.index, stop < 0 ? whole.length : stop))) root = ' /Root ' + m[1] + ' ' + m[2] + ' R';
  }
  if (max < 0) return null;
  const tail = '\ntrailer\n<< /Size ' + (max + 1) + root + ' >>\nstartxref\n0\n%%EOF\n';
  const out = new Uint8Array(end + 6 + tail.length);
  out.set(b.subarray(0, end + 6));
  for (let i = 0; i < tail.length; i += 1) out[end + 6 + i] = tail.charCodeAt(i);
  return out;
}

// ---- JPEG: size, the camera's turning note (EXIF orientation) and resolution
function jpegInfo(b) {
  const info = { width: 0, height: 0, orientation: 1, dpi: null, progressive: false, cmyk: false };
  let i = 2;
  while (i + 4 <= b.length) {
    if (b[i] !== 0xff) { i += 1; continue; }
    const marker = b[i + 1];
    if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) { i += 2; continue; }
    if (marker === 0xd9 || marker === 0xda) break;
    const len = (b[i + 2] << 8) | b[i + 3];
    const seg = i + 4;
    if (marker === 0xe0 && latin1(b, seg, seg + 5) === 'JFIF\u0000') {
      const units = b[seg + 7]; const xd = (b[seg + 8] << 8) | b[seg + 9];
      if (units === 1 && xd > 0) info.dpi = xd;
      if (units === 2 && xd > 0) info.dpi = Math.round(xd * 2.54);
    }
    if (marker === 0xe1 && latin1(b, seg, seg + 6) === 'Exif\u0000\u0000') {
      const t = seg + 6;
      const le = b[t] === 0x49;
      const u16 = (o) => (le ? b[o] | (b[o + 1] << 8) : (b[o] << 8) | b[o + 1]);
      const u32 = (o) => (le ? (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0 : ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0);
      const ifd = t + u32(t + 4);
      if (ifd + 2 <= b.length) {
        const count = u16(ifd);
        for (let k = 0; k < count; k += 1) {
          const e = ifd + 2 + k * 12;
          if (e + 12 > b.length) break;
          if (u16(e) === 0x0112) info.orientation = u16(e + 8) || 1;
        }
      }
    }
    if ((marker >= 0xc0 && marker <= 0xcf) && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
      info.height = (b[seg + 1] << 8) | b[seg + 2];
      info.width = (b[seg + 3] << 8) | b[seg + 4];
      info.cmyk = b[seg + 5] === 4;
      info.progressive = marker === 0xc2;
    }
    i = seg + len - 2;
  }
  return info;
}

// ---- PNG: size and resolution
function pngInfo(b) {
  const info = { width: 0, height: 0, dpi: null, colorType: 0, interlaced: false };
  if (b.length < 33) return info;
  const u32 = (o) => ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0;
  info.width = u32(16); info.height = u32(20); info.colorType = b[25]; info.interlaced = b[28] === 1;
  let i = 8;
  while (i + 12 <= b.length) {
    const len = u32(i); const type = latin1(b, i + 4, i + 8);
    if (type === 'pHYs' && b[i + 16] === 1) { const ppm = u32(i + 8); if (ppm > 0) info.dpi = Math.round(ppm * 0.0254); }
    if (type === 'IDAT' || type === 'IEND') break;
    i += 12 + len;
  }
  return info;
}

// EXIF orientation as a clockwise turn (mirrored photos are read as their turn alone).
function orientationTurn(o) {
  return { 1: 0, 2: 0, 3: 180, 4: 180, 5: 90, 6: 90, 7: 270, 8: 270 }[o] || 0;
}

// A photo becomes a page the size it would print at: its own resolution when it says one
// that is believable, otherwise scaled to fit A4 the way round it is.
function imagePage(width, height, orientation, dpi) {
  const turn = orientationTurn(orientation || 1);
  let w; let h;
  if (dpi && dpi >= 72 && dpi <= 1200 && (width / dpi) * 72 <= 1684 && (height / dpi) * 72 <= 1684 && (width / dpi) >= 1.5) {
    w = (width / dpi) * 72; h = (height / dpi) * 72;
  } else {
    const sw = turn % 180 ? height : width; const sh = turn % 180 ? width : height;
    const box = sw > sh ? [841.89, 595.28] : [595.28, 841.89];
    const k = Math.min(box[0] / sw, box[1] / sh);
    w = width * k; h = height * k;
  }
  return { media: [0, 0, round(w, 3), round(h, 3)], crop: null, trim: null, rotate: turn,
    facts: { imgPx: [turn % 180 ? height : width, turn % 180 ? width : height], imgShare: 1, ink: [0, 0, 1, 1], blank: false } };
}

// Text that only uses characters the built-in PDF fonts can draw.
function safeText(s) {
  return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/[\u2013\u2014]/g, '-')
    .replace(/[^\x20-\x7e]/g, '?');
}
