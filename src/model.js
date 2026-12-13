/* MODEL START */
/*
 * Dotted line: the model. Everything here is plain JavaScript with no
 * access to the page, so the same code runs in the browser app and in
 * Node.js for the tests. Functions that write PDFs take the pdf-lib
 * library as an argument rather than reaching for a global.
 *
 * Coordinates. A page is described by its visible box (the CropBox,
 * clipped to the MediaBox) as [x0, y0, x1, y1] in PDF user space, and
 * its /Rotate value. Marks and spots live in "display space": points
 * measured from the top-left corner of the page as a reader sees it,
 * after rotation, with y going down. Only the PDF writer converts back.
 */
var DL = (function () {
  'use strict';

  var VERSION = '1.0';

  // ------------------------------------------------------------------
  // Small helpers
  // ------------------------------------------------------------------

  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
  function round(v, dp) { var f = Math.pow(10, dp || 0); return Math.round(v * f) / f; }
  function pad(n, w) { var s = String(n); while (s.length < w) s = '0' + s; return s; }

  function latin1(bytes, start, end) {
    var s = '', i, n = Math.min(end == null ? bytes.length : end, bytes.length);
    for (i = start || 0; i < n; i += 8192) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, Math.min(n, i + 8192)));
    }
    return s;
  }

  function asciiBytes(s) {
    var out = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i) & 0xff;
    return out;
  }

  function utf8Bytes(s) {
    var out = [], i, c;
    for (i = 0; i < s.length; i++) {
      c = s.codePointAt(i);
      if (c > 0xffff) i++;
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | c >> 6, 0x80 | c & 63);
      else if (c < 0x10000) out.push(0xe0 | c >> 12, 0x80 | c >> 6 & 63, 0x80 | c & 63);
      else out.push(0xf0 | c >> 18, 0x80 | c >> 12 & 63, 0x80 | c >> 6 & 63, 0x80 | c & 63);
    }
    return new Uint8Array(out);
  }

  function concatBytes(parts) {
    var n = 0, i, off = 0;
    for (i = 0; i < parts.length; i++) n += parts[i].length;
    var out = new Uint8Array(n);
    for (i = 0; i < parts.length; i++) { out.set(parts[i], off); off += parts[i].length; }
    return out;
  }

  function startsWithBytes(big, small) {
    if (!small || small.length > big.length) return false;
    for (var i = 0; i < small.length; i++) if (big[i] !== small[i]) return false;
    return true;
  }

  var B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  function toBase64(bytes) {
    var out = '', i, n;
    for (i = 0; i + 2 < bytes.length; i += 3) {
      n = bytes[i] << 16 | bytes[i + 1] << 8 | bytes[i + 2];
      out += B64[n >> 18 & 63] + B64[n >> 12 & 63] + B64[n >> 6 & 63] + B64[n & 63];
    }
    if (bytes.length - i === 1) { n = bytes[i] << 16; out += B64[n >> 18 & 63] + B64[n >> 12 & 63] + '=='; }
    else if (bytes.length - i === 2) { n = bytes[i] << 16 | bytes[i + 1] << 8; out += B64[n >> 18 & 63] + B64[n >> 12 & 63] + B64[n >> 6 & 63] + '='; }
    return out;
  }
  function fromBase64(s) {
    s = String(s).replace(/^data:[^,]*,/, '').replace(/[^A-Za-z0-9+/]/g, '');
    var out = new Uint8Array(Math.floor(s.length * 3 / 4)), o = 0, buf = 0, bits = 0;
    for (var i = 0; i < s.length; i++) {
      buf = buf << 6 | B64.indexOf(s[i]); bits += 6;
      if (bits >= 8) { bits -= 8; out[o++] = buf >> bits & 255; }
    }
    return out.subarray(0, o);
  }

  // ------------------------------------------------------------------
  // SHA-256 (written out so it works everywhere, including file:// pages
  // where the browser's crypto API may be unavailable)
  // ------------------------------------------------------------------

  var K256 = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];

  function sha256(bytes) {
    var h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var len = bytes.length, total = ((len + 9 + 63) >> 6) << 6;
    var block = new Uint8Array(64), w = new Int32Array(64), off, i, j;
    for (off = 0; off < total; off += 64) {
      for (i = 0; i < 64; i++) {
        j = off + i;
        block[i] = j < len ? bytes[j] : j === len ? 0x80 : 0;
      }
      if (off + 64 === total) {
        var bitsHi = Math.floor(len / 0x20000000), bitsLo = (len * 8) >>> 0;
        block[56] = bitsHi >>> 24; block[57] = bitsHi >>> 16 & 255; block[58] = bitsHi >>> 8 & 255; block[59] = bitsHi & 255;
        block[60] = bitsLo >>> 24; block[61] = bitsLo >>> 16 & 255; block[62] = bitsLo >>> 8 & 255; block[63] = bitsLo & 255;
      }
      for (i = 0; i < 16; i++) w[i] = block[i * 4] << 24 | block[i * 4 + 1] << 16 | block[i * 4 + 2] << 8 | block[i * 4 + 3];
      for (i = 16; i < 64; i++) {
        var a0 = w[i - 15], a1 = w[i - 2];
        var s0 = (a0 >>> 7 | a0 << 25) ^ (a0 >>> 18 | a0 << 14) ^ a0 >>> 3;
        var s1 = (a1 >>> 17 | a1 << 15) ^ (a1 >>> 19 | a1 << 13) ^ a1 >>> 10;
        w[i] = w[i - 16] + s0 + w[i - 7] + s1 | 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (i = 0; i < 64; i++) {
        var S1 = (e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7);
        var ch = e & f ^ ~e & g;
        var t1 = hh + S1 + ch + K256[i] + w[i] | 0;
        var S0 = (a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10);
        var maj = a & b ^ a & c ^ b & c;
        var t2 = S0 + maj | 0;
        hh = g; g = f; f = e; e = d + t1 | 0; d = c; c = b; b = a; a = t1 + t2 | 0;
      }
      h[0] = h[0] + a | 0; h[1] = h[1] + b | 0; h[2] = h[2] + c | 0; h[3] = h[3] + d | 0;
      h[4] = h[4] + e | 0; h[5] = h[5] + f | 0; h[6] = h[6] + g | 0; h[7] = h[7] + hh | 0;
    }
    return h.map(function (v) { return pad((v >>> 0).toString(16), 8); }).join('');
  }

  // ------------------------------------------------------------------
  // CRC-32 and a zip writer (stored entries: PDFs are already compressed)
  // ------------------------------------------------------------------

  var CRC_TABLE = (function () {
    var t = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ c >>> 1 : c >>> 1;
      t[n] = c >>> 0;
    }
    return t;
  })();

  function crc32(bytes) {
    var c = 0xffffffff;
    for (var i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 255] ^ c >>> 8;
    return (c ^ 0xffffffff) >>> 0;
  }

  function dosTime(d) {
    return {
      time: d.getHours() << 11 | d.getMinutes() << 5 | Math.floor(d.getSeconds() / 2),
      date: (Math.max(1980, d.getFullYear()) - 1980) << 9 | (d.getMonth() + 1) << 5 | d.getDate()
    };
  }

  /** files: [{name, bytes}] -> Uint8Array of a .zip with UTF-8 names. */
  function makeZip(files, when) {
    var parts = [], central = [], offset = 0, dt = dosTime(when || new Date()), used = {};
    files.forEach(function (f) {
      var name = uniqueName(f.name, used);
      var nameBytes = utf8Bytes(name), crc = crc32(f.bytes), size = f.bytes.length;
      var local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true); local.setUint16(4, 20, true); local.setUint16(6, 0x0800, true);
      local.setUint16(8, 0, true); local.setUint16(10, dt.time, true); local.setUint16(12, dt.date, true);
      local.setUint32(14, crc, true); local.setUint32(18, size, true); local.setUint32(22, size, true);
      local.setUint16(26, nameBytes.length, true); local.setUint16(28, 0, true);
      parts.push(new Uint8Array(local.buffer), nameBytes, f.bytes);
      var cen = new DataView(new ArrayBuffer(46));
      cen.setUint32(0, 0x02014b50, true); cen.setUint16(4, 20, true); cen.setUint16(6, 20, true);
      cen.setUint16(8, 0x0800, true); cen.setUint16(10, 0, true); cen.setUint16(12, dt.time, true);
      cen.setUint16(14, dt.date, true); cen.setUint32(16, crc, true); cen.setUint32(20, size, true);
      cen.setUint32(24, size, true); cen.setUint16(28, nameBytes.length, true);
      cen.setUint32(42, offset, true);
      central.push(new Uint8Array(cen.buffer), nameBytes);
      offset += 30 + nameBytes.length + size;
    });
    var cenBytes = concatBytes(central);
    var end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
    end.setUint32(12, cenBytes.length, true); end.setUint32(16, offset, true);
    return concatBytes(parts.concat([cenBytes, new Uint8Array(end.buffer)]));
  }

  function uniqueName(name, used) {
    var base = name, n = 2, m = /^(.*?)(\.[^.]*)?$/.exec(name);
    while (used[name.toLowerCase()]) name = m[1] + ' ' + n++ + (m[2] || '');
    used[name.toLowerCase()] = true;
    return base === name ? base : name;
  }

  // ------------------------------------------------------------------
  // Reading what a file is, before any library touches it
  // ------------------------------------------------------------------

  /** Guess a file's real type from its first bytes, whatever its name says. */
  function sniff(bytes) {
    if (!bytes || !bytes.length) return 'empty';
    var head = latin1(bytes, 0, Math.min(bytes.length, 1024));
    if (head.indexOf('%PDF-') >= 0) return 'pdf';
    if (bytes[0] === 0xff && bytes[1] === 0xd8) return 'jpeg';
    if (bytes[0] === 0x89 && head.substr(1, 3) === 'PNG') return 'png';
    if (head.substr(0, 4) === 'RIFF' && head.substr(8, 4) === 'WEBP') return 'webp';
    if (head.substr(4, 4) === 'ftyp' && /heic|heix|mif1|msf1|hevc/.test(head.substr(8, 16))) return 'heic';
    if (head.substr(0, 3) === 'GIF') return 'gif';
    if (head.substr(0, 2) === 'PK') return 'zip';
    if (head.charAt(0) === '{') return 'json';
    if (/^\s*<svg|<\?xml[\s\S]*<svg/.test(head)) return 'svg';
    return 'unknown';
  }

  function pdfDateToISO(s) {
    var m = /D:(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?/.exec(s || '');
    if (!m) return null;
    return m[1] + '-' + (m[2] || '01') + '-' + (m[3] || '01') + (m[4] ? 'T' + m[4] + ':' + (m[5] || '00') : '');
  }

  function unescapePdfString(s) {
    return s.replace(/\\([nrtbf()\\]|[0-7]{1,3})/g, function (_, e) {
      if (/^[0-7]+$/.test(e)) return String.fromCharCode(parseInt(e, 8));
      return { n: '\n', r: '\r', t: '\t', b: '\b', f: '\f' }[e] || e;
    });
  }

  /**
   * Look through a PDF's raw bytes for the things that change how it can be
   * signed: encryption, existing digital signatures, damage, and the kind of
   * cross-reference index it ends with.
   */
  function inspectPdfBytes(bytes) {
    var info = { isPdf: false, version: null, hasEOF: false, encrypted: false, signatures: [],
      startxref: null, xrefKind: 'unknown', revisions: 0, size: bytes.length, problems: [] };
    var s = latin1(bytes);
    var hp = s.indexOf('%PDF-');
    if (hp < 0) { info.problems.push('not-pdf'); return info; }
    info.isPdf = true;
    info.version = (/%PDF-(\d\.\d)/.exec(s.substr(hp, 12)) || [])[1] || null;
    if (hp > 0) info.problems.push('junk-before-header');
    var tail = s.slice(-2048);
    info.hasEOF = /%%EOF\s*$/.test(tail) || tail.indexOf('%%EOF') >= 0;
    info.revisions = (s.match(/%%EOF/g) || []).length;
    var sx = /startxref\s+(\d+)\s+%%EOF\s*$/.exec(s.slice(-512));
    if (sx) {
      info.startxref = parseInt(sx[1], 10);
      var at = s.substr(info.startxref, 40);
      if (/^\s*xref/.test(at)) info.xrefKind = 'table';
      else if (/^\s*\d+\s+\d+\s+obj[\s\S]*\/XRef/.test(s.substr(info.startxref, 600))) info.xrefKind = 'stream';
      else info.problems.push('bad-startxref');
    } else {
      info.problems.push(info.hasEOF ? 'bad-startxref' : 'truncated');
    }
    if (/\/Encrypt\s*(\d+\s+\d+\s+R|<<)/.test(s)) info.encrypted = true;
    var re = /\/ByteRange\s*\[([\d\s]+)\]/g, m;
    while ((m = re.exec(s))) {
      var around = s.substring(Math.max(0, m.index - 3000), Math.min(s.length, m.index + 4000));
      // The signature dictionary is the one the /ByteRange sits in: look at
      // the text between the nearest "<<" before it and the "endobj" after.
      var start = s.lastIndexOf('obj', m.index), end = s.indexOf('endobj', m.index);
      var dict = start >= 0 && end > 0 ? s.substring(start, end) : around;
      dict = dict.replace(/\/Contents\s*<[0-9a-fA-F\s]*>/, '/Contents <>');
      var name = /\/Name\s*\(((?:\\.|[^\\)])*)\)/.exec(dict);
      var when = /\/M\s*\((D:[^)]*)\)/.exec(dict);
      var reason = /\/Reason\s*\(((?:\\.|[^\\)])*)\)/.exec(dict);
      var sub = /\/SubFilter\s*\/([\w.]+)/.exec(dict);
      var range = m[1].trim().split(/\s+/).map(Number);
      info.signatures.push({
        name: name ? unescapePdfString(name[1]) : null,
        date: when ? pdfDateToISO(when[1]) : null,
        reason: reason ? unescapePdfString(reason[1]) : null,
        subFilter: sub ? sub[1] : null,
        coversWholeFile: range.length === 4 && range[2] + range[3] === bytes.length,
        certifies: /\/Reference\s*\[[\s\S]*?\/DocMDP/.test(dict)
      });
    }
    return info;
  }

  /** Names of form signature fields that already hold a signature value (/V). */
  function signedFieldNames(bytes) {
    var s = latin1(bytes), names = [], re = /\bobj\b([\s\S]*?)\bendobj\b/g, m;
    while ((m = re.exec(s))) {
      var body = m[1];
      if (!/\/FT\s*\/Sig\b/.test(body) || !/\/V\s+\d+\s+\d+\s+R|\/V\s*<</.test(body)) continue;
      var t = /\/T\s*\(((?:\\.|[^\\)])*)\)/.exec(body);
      if (t) names.push(unescapePdfString(t[1]));
    }
    return names;
  }

  /**
   * Rebuild a PDF whose end is missing or whose index is broken: gather every
   * complete object, find the catalogue, and write a fresh index and trailer.
   * Returns {bytes, objects, dropped} or null when nothing can be saved.
   */
  function repairPdf(bytes) {
    var s = latin1(bytes), re = /(\d+)\s+(\d+)\s+obj\b/g, m, heads = [];
    while ((m = re.exec(s))) heads.push({ num: +m[1], gen: +m[2], at: m.index, body: m.index + m[0].length });
    if (!heads.length) return null;
    var objs = {}, dropped = 0;
    heads.forEach(function (h, i) {
      var limit = i + 1 < heads.length ? heads[i + 1].at : s.length;
      var end = s.indexOf('endobj', h.body);
      if (end < 0 || end > limit) { dropped++; return; }
      objs[h.num] = { gen: h.gen, text: s.substring(h.body, end) };
    });
    var nums = Object.keys(objs).map(Number).sort(function (a, b) { return a - b; });
    var root = null, info = null;
    nums.forEach(function (n) {
      if (/\/Type\s*\/Catalog\b/.test(objs[n].text)) root = n;
      else if (/\/Producer|\/CreationDate|\/Title/.test(objs[n].text) && !/\/Type\s*\//.test(objs[n].text)) info = n;
    });
    if (root == null) {
      var pages = nums.filter(function (n) { return /\/Type\s*\/Pages\b/.test(objs[n].text) && !/\/Parent\s+\d/.test(objs[n].text); })[0];
      if (pages == null) return null;
      root = nums.length ? nums[nums.length - 1] + 1 : 1;
      objs[root] = { gen: 0, text: '\n<< /Type /Catalog /Pages ' + pages + ' 0 R >>\n' };
      nums.push(root);
    }
    var out = '%PDF-1.7\n%\xe2\xe3\xcf\xd3\n', offsets = {};
    nums.forEach(function (n) { offsets[n] = out.length; out += n + ' ' + objs[n].gen + ' obj' + objs[n].text + 'endobj\n'; });
    var size = nums[nums.length - 1] + 1, xref = out.length, lines = ['xref', '0 ' + size, '0000000000 65535 f\r'];
    for (var n = 1; n < size; n++) lines.push(offsets[n] != null ? pad(offsets[n], 10) + ' ' + pad(objs[n].gen, 5) + ' n\r' : '0000000000 65535 f\r');
    out += lines.join('\n') + '\ntrailer\n<< /Size ' + size + ' /Root ' + root + ' 0 R' + (info != null ? ' /Info ' + info + ' 0 R' : '') + ' >>\nstartxref\n' + xref + '\n%%EOF\n';
    return { bytes: asciiBytes(out), objects: nums.length, dropped: dropped };
  }

  /** Read the EXIF orientation (1 to 8) of a JPEG, or 1 when it has none. */
  function jpegOrientation(bytes) {
    if (!bytes || bytes[0] !== 0xff || bytes[1] !== 0xd8) return 1;
    var i = 2;
    while (i + 4 < bytes.length) {
      if (bytes[i] !== 0xff) return 1;
      var marker = bytes[i + 1], len = bytes[i + 2] << 8 | bytes[i + 3];
      if (marker === 0xe1 && latin1(bytes, i + 4, i + 10) === 'Exif\0\0') {
        var t = i + 10, little = bytes[t] === 0x49;
        var u16 = function (o) { return little ? bytes[t + o] | bytes[t + o + 1] << 8 : bytes[t + o] << 8 | bytes[t + o + 1]; };
        var u32 = function (o) { return little ? (bytes[t + o] | bytes[t + o + 1] << 8 | bytes[t + o + 2] << 16 | bytes[t + o + 3] << 24) >>> 0 : (bytes[t + o] << 24 | bytes[t + o + 1] << 16 | bytes[t + o + 2] << 8 | bytes[t + o + 3]) >>> 0; };
        var ifd = u32(4), count = u16(ifd);
        for (var k = 0; k < count; k++) {
          var e = ifd + 2 + k * 12;
          if (u16(e) === 0x0112) { var v = u16(e + 8); return v >= 1 && v <= 8 ? v : 1; }
        }
        return 1;
      }
      if (marker === 0xda) return 1;
      i += 2 + len;
    }
    return 1;
  }

  var ORIENTATION_WORDS = {
    1: null, 2: 'mirrored', 3: 'upside down', 4: 'upside down and mirrored',
    5: 'on its side and mirrored', 6: 'on its side (turned a quarter right to fix)',
    7: 'on its side and mirrored', 8: 'on its side (turned a quarter left to fix)'
  };

  // ------------------------------------------------------------------
  // Page geometry
  // ------------------------------------------------------------------

  function normRotate(r) { r = Math.round((r || 0) / 90) * 90 % 360; return r < 0 ? r + 360 : r; }

  /** g = {view: [x0, y0, x1, y1], rotate} -> adds W and H as the reader sees them. */
  function pageGeom(view, rotate) {
    var x0 = Math.min(view[0], view[2]), x1 = Math.max(view[0], view[2]);
    var y0 = Math.min(view[1], view[3]), y1 = Math.max(view[1], view[3]);
    var r = normRotate(rotate), cw = x1 - x0, ch = y1 - y0;
    return { x0: x0, y0: y0, x1: x1, y1: y1, rotate: r, W: r % 180 ? ch : cw, H: r % 180 ? cw : ch };
  }

  function displayToUser(dx, dy, g) {
    switch (g.rotate) {
      case 90: return [g.x0 + dy, g.y0 + dx];
      case 180: return [g.x1 - dx, g.y0 + dy];
      case 270: return [g.x1 - dy, g.y1 - dx];
      default: return [g.x0 + dx, g.y1 - dy];
    }
  }

  function userToDisplay(ux, uy, g) {
    switch (g.rotate) {
      case 90: return [uy - g.y0, ux - g.x0];
      case 180: return [g.x1 - ux, uy - g.y0];
      case 270: return [g.y1 - uy, g.x1 - ux];
      default: return [ux - g.x0, g.y1 - uy];
    }
  }

  /** A user-space rectangle [x1, y1, x2, y2] (as in annotations) to a display box. */
  function userRectToDisplay(rect, g) {
    var a = userToDisplay(rect[0], rect[1], g), b = userToDisplay(rect[2], rect[3], g);
    return { x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), w: Math.abs(a[0] - b[0]), h: Math.abs(a[1] - b[1]) };
  }

  /**
   * Where to draw an image so that it fills the display box (x, y, w, h)
   * upright: pdf-lib's drawImage takes the image's own bottom-left corner
   * and a rotation about it.
   */
  function imagePlacement(box, g) {
    var p = displayToUser(box.x, box.y + box.h, g);
    return { x: p[0], y: p[1], width: box.w, height: box.h, rotate: g.rotate };
  }

  /** The same for text: the start of the baseline, and the rotation. */
  function textPlacement(dx, baselineY, g) {
    var p = displayToUser(dx, baselineY, g);
    return { x: p[0], y: p[1], rotate: g.rotate };
  }

  // ------------------------------------------------------------------
  // Text that PDF's built-in Helvetica can show, and its widths
  // ------------------------------------------------------------------

  // Windows-1252 characters in the 0x80 to 0x9F range, which pdf-lib's
  // standard fonts can draw (given as code points to keep this file ASCII).
  var CP1252_EXTRA = [0x20ac, 0x201a, 0x192, 0x201e, 0x2026, 0x2020, 0x2021, 0x2c6, 0x2030, 0x160,
    0x2039, 0x152, 0x17d, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x2dc, 0x2122,
    0x161, 0x203a, 0x153, 0x17e, 0x178];

  function winAnsiOk(text) {
    for (var i = 0; i < text.length; i++) {
      var c = text.charCodeAt(i);
      if ((c >= 32 && c <= 126) || (c >= 0xa0 && c <= 0xff)) continue;
      if (CP1252_EXTRA.indexOf(c) >= 0) continue;
      return false;
    }
    return true;
  }

  // Helvetica advance widths (per 1000 units) for printable ASCII, from the
  // standard font metrics. Other characters use an average width.
  var HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556,
    556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611,
    778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
    278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556,
    556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584];

  function helveticaWidth(text, size) {
    var w = 0;
    for (var i = 0; i < text.length; i++) {
      var c = text.charCodeAt(i);
      w += c >= 32 && c <= 126 ? HELV[c - 32] : c === 0xa3 ? 556 : 560;
    }
    return w * size / 1000;
  }

  /** The font size that fits text into a box: as large as the box allows. */
  function fitTextSize(text, box) {
    var byHeight = box.h * 0.78, w1 = helveticaWidth(text || ' ', 1);
    return round(clamp(Math.min(byHeight, (box.w - 1) / Math.max(w1, 0.01)), 5, 40), 2);
  }

  // ------------------------------------------------------------------
  // Dates
  // ------------------------------------------------------------------

  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
    'October', 'November', 'December'];
  var DATE_FORMATS = {
    'dd/mm/yyyy': '13/12/2026',
    'd mmmm yyyy': '13 December 2026',
    'yyyy-mm-dd': '2026-12-13',
    'dd.mm.yyyy': '13.12.2026',
    'mm/dd/yyyy': '12/13/2026'
  };

  function formatDate(d, fmt) {
    var dd = pad(d.getDate(), 2), mm = pad(d.getMonth() + 1, 2), y = d.getFullYear();
    switch (fmt) {
      case 'd mmmm yyyy': return d.getDate() + ' ' + MONTHS[d.getMonth()] + ' ' + y;
      case 'yyyy-mm-dd': return y + '-' + mm + '-' + dd;
      case 'dd.mm.yyyy': return dd + '.' + mm + '.' + y;
      case 'mm/dd/yyyy': return mm + '/' + dd + '/' + y;
      default: return dd + '/' + mm + '/' + y;
    }
  }

  /** An ISO 8601 time with the local offset, e.g. 2026-12-13T10:04:00+00:00 */
  function localISO(d) {
    var off = -d.getTimezoneOffset(), sign = off >= 0 ? '+' : '-';
    off = Math.abs(off);
    return d.getFullYear() + '-' + pad(d.getMonth() + 1, 2) + '-' + pad(d.getDate(), 2) + 'T' +
      pad(d.getHours(), 2) + ':' + pad(d.getMinutes(), 2) + ':' + pad(d.getSeconds(), 2) +
      sign + pad(Math.floor(off / 60), 2) + ':' + pad(off % 60, 2);
  }

  // ------------------------------------------------------------------
  // Finding the places to sign
  // ------------------------------------------------------------------

  var KIND_WORDS = [
    ['initials', /\binitial(l?ed|s)?\b/i],
    ['signature', /\bsign(ed|ature|atures|ing)?\b(?!\s+up)/i],
    ['date', /\bdated?\b/i],
    ['name', /\b(print(ed)?\s+name|full\s+name|name(\s+in\s+capitals)?)\b/i],
    ['text', /\b(position|job\s+title|title|role|capacity)\b/i]
  ];

  var ROLE_STOP = /^(print|printed|full|your|the|this|office|use|please|date|signature|signed|sign|name|initials|here|position|title|witness's|and|or|to|then|with|below|above)$/i;

  var DEFAULT_SIZE = {
    signature: { w: 150, h: 36 }, initials: { w: 46, h: 18 }, date: { w: 80, h: 14 },
    name: { w: 140, h: 14 }, text: { w: 140, h: 14 }, tick: { w: 12, h: 12 }
  };

  // Dates and names that are not yours to fill in when signing.
  var NOT_SIGNING_DATE = /\bdate\s+of\s+(?!sign)|\b(birth|born|start|starting|end|ending|expiry|expires|expiration|issue|issued|arrival|departure|joining|joined|leaving|move|moving|delivery|due|event|appointment)\b/i;
  var NOT_YOUR_NAME = /\b(company|club|bank|account|contact|emergency|kin|business|property|street|road|town|city|file|user|pet|doctor|gp|school|college|university|course|team|event|venue|insurer|policy|product|item|trading|maiden|previous|former)\s+name\b|\bname\s+of\s+(?!signatory|signer|person\s+signing)/i;

  /** What goes in a place, from its label: the earliest keyword wins ("Date signed" is a date). */
  function kindOfLabel(label) {
    label = String(label || '');
    if (/^\s*[xX]\s*$/.test(label)) return 'signature';
    var best = null, at = Infinity;
    for (var i = 0; i < KIND_WORDS.length; i++) {
      var kind = KIND_WORDS[i][0];
      if (kind === 'date' && NOT_SIGNING_DATE.test(label)) continue;
      if (kind === 'name' && NOT_YOUR_NAME.test(label)) continue;
      var m = KIND_WORDS[i][1].exec(label);
      if (m && m.index < at) { best = kind; at = m.index; }
    }
    return best;
  }

  /** "Signed by the Tenant" -> "Tenant"; "Landlord's initials" -> "Landlord". */
  function roleOfLabel(label) {
    var m = /\b(?:[Bb]y|[Ff]or|[Oo]f)\s+(?:the\s+|a\s+)?([A-Z][A-Za-z'-]+(?:\s+(?:or\s+)?[A-Z]?[a-z]+)?)/.exec(label);
    if (m && !ROLE_STOP.test(m[1].split(/\s+/)[0])) return tidyRole(m[1]);
    m = /\b([A-Z][A-Za-z-]+)(?:'s|\u2019s)?\s+(?:initials|signature|sign|name|date|print)/i.exec(label);
    if (m && !ROLE_STOP.test(m[1])) return tidyRole(m[1]);
    return null;
  }

  function tidyRole(r) {
    r = r.replace(/['\u2019]s$/, '').replace(/\s+(signature|initials|name|date)$/i, '').trim();
    return r.charAt(0).toUpperCase() + r.slice(1).toLowerCase();
  }

  var BLANK_RE = /_{2,}\s*\/\s*_{2,}(?:\s*\/\s*_{2,})?|_{4,}|\.{6,}|\u2026{3,}|-{8,}/g;
  var TICK_RE = /\[\s{0,2}\]|[\u2610\u25a1\u25a2]/g;

  /** Group text items {str, x, base, size, w} into lines, left to right. */
  function textLines(items) {
    var sorted = items.filter(function (it) { return it.str && it.str.trim(); })
      .slice().sort(function (a, b) { return a.base - b.base || a.x - b.x; });
    var lines = [];
    sorted.forEach(function (it) {
      var line = null;
      for (var i = lines.length - 1; i >= 0 && i >= lines.length - 4; i--) {
        if (Math.abs(lines[i].base - it.base) <= Math.max(2, 0.4 * Math.min(lines[i].size, it.size))) { line = lines[i]; break; }
      }
      if (!line) { line = { base: it.base, size: it.size, items: [] }; lines.push(line); }
      line.items.push(it);
      line.size = Math.max(line.size, it.size);
    });
    lines.forEach(function (l) {
      l.items.sort(function (a, b) { return a.x - b.x; });
      l.x = l.items[0].x;
      var last = l.items[l.items.length - 1];
      l.x2 = last.x + last.w;
      // Pieces with their own x positions so a blank can be located precisely.
      l.text = l.items.map(function (it) { return it.str; }).join(' ');
    });
    lines.sort(function (a, b) { return a.base - b.base; });
    return lines;
  }

  /** Split a line into labelled blanks: [{label, x1, x2}] in display space. */
  /**
   * Where character i of a text item starts, in points: measured with
   * Helvetica's widths (a dot is narrower than a letter), scaled to the
   * item's real width.
   */
  function charX(it, i) {
    var total = helveticaWidth(it.str, 1);
    return it.x + (total > 0 ? it.w * helveticaWidth(it.str.slice(0, i), 1) / total : 0);
  }

  function blanksInLine(line) {
    var out = [], labelSoFar = '';
    line.items.forEach(function (it) {
      var str = it.str, last = 0, m;
      BLANK_RE.lastIndex = 0;
      while ((m = BLANK_RE.exec(str))) {
        labelSoFar += ' ' + str.slice(last, m.index);
        var b = { label: labelSoFar.trim(), x1: charX(it, m.index), x2: charX(it, m.index + m[0].length) };
        if (m[0].indexOf('/') >= 0) {
          // A date written __/__/____: remember each part so the date goes between the slashes.
          var parts = [], re = /_+/g, q;
          while ((q = re.exec(m[0]))) parts.push([charX(it, m.index + q.index), charX(it, m.index + q.index + q[0].length)]);
          b.parts = parts;
        }
        out.push(b);
        labelSoFar = '';
        last = m.index + m[0].length;
      }
      labelSoFar += ' ' + str.slice(last);
    });
    return { blanks: out, rest: labelSoFar.trim() };
  }

  /**
   * Find signing places on one page.
   * page = {W, H, items: [{str, x, base, size, w}], lines: [{x1, x2, y}],
   *         fields: [{type: 'Sig'|'Tx'|'Btn', name, box: {x, y, w, h}, signed}]}
   */
  function findSpots(page, pageIndex) {
    var spots = [], lines = textLines(page.items || []);
    var heading = null;   // nearest heading above that names a role

    function push(spot) {
      var d = DEFAULT_SIZE[spot.kind] || DEFAULT_SIZE.text;
      spot.page = pageIndex;
      spot.w = round(clamp(spot.w || d.w, 8, page.W), 2);
      spot.h = round(spot.h || d.h, 2);
      spot.x = round(clamp(spot.x, 0, page.W - spot.w), 2);
      spot.y = round(clamp(spot.y, 0, page.H - spot.h), 2);
      spots.push(spot);
    }

    function boxOnBlank(kind, x1, x2, base, room) {
      var width = x2 - x1, d = DEFAULT_SIZE[kind] || DEFAULT_SIZE.text;
      if (kind === 'signature') {
        // A signature may reach up past the line, but stops just under the line of text above.
        var h = clamp(Math.min(width * 0.26, (room || 1e9) + 1), 16, 40);
        return { x: x1 + 2, w: Math.min(width - 2, h * 4.2), y: base - h + 5, h: h };
      }
      if (kind === 'initials') return { x: x1 + 2, w: Math.min(width - 2, 52), y: base - 17, h: 19 };
      return { x: x1 + 3, w: Math.min(width - 3, Math.max(d.w, width - 6)), y: base - 12.5, h: 14 };
    }

    /** Words printed just under a blank, as in "______ / Signature". */
    function labelBelow(li, x1, x2) {
      var line = lines[li];
      for (var k = li + 1; k < lines.length && lines[k].base - line.base <= 24; k++) {
        if (lines[k].base - line.base < 3) continue;
        var words = lines[k].items.filter(function (it) { return it.x < x2 && it.x + it.w > x1; })
          .map(function (it) { return it.str; }).join(' ').trim();
        if (words) return words.length <= 40 && !/_{4,}/.test(words) ? words : null;
      }
      return null;
    }

    var table = tableSpots(lines, page.W);
    table.spots.forEach(function (t) {
      var box = boxOnBlank(t.kind, t.x1, t.x2, t.base, t.room);
      var spot = { kind: t.kind, role: t.role, label: t.label, source: 'table', confidence: 'likely', why: t.why,
        x: box.x, y: box.y, w: box.w, h: box.h, base: round(t.base, 2) };
      if (t.parts && t.kind === 'date') {
        spot.x = t.x1; spot.w = t.x2 - t.x1;
        spot.parts = t.parts.map(function (q) { return [round((q[0] - t.x1) / (t.x2 - t.x1), 4), round((q[1] - t.x1) / (t.x2 - t.x1), 4)]; });
      }
      push(spot);
    });

    lines.forEach(function (line, li) {
      if (table.used[li]) return;
      var whole = line.text, parts = blanksInLine(line);
      var room = li > 0 ? line.base - lines[li - 1].base : 1e9;
      var lineRole = roleOfLabel(whole);
      if (/\bin\s+the\s+presence\s+of\b/i.test(whole)) { lineRole = 'Witness'; }
      var isHeading = !parts.blanks.length && whole.length < 90 && (/\b(signed|for)\b/i.test(whole) || lineRole);
      if (isHeading && lineRole) heading = { role: lineRole, base: line.base };
      if (heading && line.base - heading.base > 160) heading = null;

      parts.blanks.forEach(function (b) {
        var label = b.label, kind = kindOfLabel(label), why;
        if (kind) why = 'the words \u201c' + label + '\u201d next to a blank line';
        if (/^\s*[xX]\s*$/.test(label)) {
          // "X ______" means sign here; the words underneath may say whose.
          var under = labelBelow(li, b.x1, b.x2);
          if (under && kindOfLabel(under)) { label = under; kind = kindOfLabel(under); }
          why = 'an \u201cX\u201d before a blank line' + (under && label === under ? ' and the words \u201c' + under + '\u201d under it' : '');
        }
        if (!kind) {
          var below = labelBelow(li, b.x1, b.x2);
          if (below && (kind = kindOfLabel(below))) { label = below; why = 'the words \u201c' + below + '\u201d under a blank line'; }
        }
        if (!kind) {
          // A blank with no label of its own on a line that does have one.
          kind = kindOfLabel(whole);
          if (!kind) return;
          why = 'a blank line on the line \u201c' + whole.slice(0, 50) + '\u201d';
        }
        var role = roleOfLabel(label) || (kind === 'initials' ? null : heading && heading.role) || null;
        var box = boxOnBlank(kind, b.x1, b.x2, line.base, room);
        var spot = { kind: kind, role: role, label: label || whole, source: 'text', confidence: 'likely', why: why,
          x: box.x, y: box.y, w: box.w, h: box.h, base: round(line.base, 2) };
        if (b.parts && kind === 'date') {
          spot.x = b.x1; spot.w = b.x2 - b.x1;
          spot.parts = b.parts.map(function (q) { return [round((q[0] - b.x1) / (b.x2 - b.x1), 4), round((q[1] - b.x1) / (b.x2 - b.x1), 4)]; });
        }
        push(spot);
      });

      // Tick boxes typed as [ ] or a box character: never ticked for you.
      line.items.forEach(function (it) {
        var m;
        TICK_RE.lastIndex = 0;
        while ((m = TICK_RE.exec(it.str))) {
          var after = (it.str.slice(m.index + m[0].length) + ' ' + whole.slice(whole.indexOf(it.str) + it.str.length)).replace(/\[\s{0,2}\]|[\u2610\u25a1\u25a2]/g, '').trim().slice(0, 60);
          var bw = Math.max(charX(it, m.index + m[0].length) - charX(it, m.index), line.size * 0.7);
          push({ kind: 'tick', role: null, label: after || 'a tick box', source: 'text', confidence: 'possible',
            why: 'a tick box' + (after ? ': \u201c' + after + '\u201d' : ''),
            x: charX(it, m.index), y: line.base - line.size * 0.82, w: bw, h: line.size * 0.95, base: round(line.base, 2) });
        }
      });
    });

    // Drawn lines (from the page picture) with a label just to their left, or just under them.
    (page.lines || []).forEach(function (ln) {
      var covered = spots.some(function (s) { return Math.abs(s.base - ln.y) < 6 && s.x < ln.x2 && s.x + s.w > ln.x1; });
      if (covered) return;
      // The ruled lines of a signing table are its grid, not blanks of their own.
      var inTable = table.areas.some(function (a) { return ln.y >= a.y1 && ln.y <= a.y2 && ln.x1 < a.x2 && ln.x2 > a.x1; });
      if (inTable) return;
      var label = null, best = 1e9, under = false;
      lines.forEach(function (line) {
        if (Math.abs(line.base - ln.y) > 9) return;
        line.items.forEach(function (it) {
          var gap = ln.x1 - (it.x + it.w);
          if (gap > -4 && gap < 90 && gap < best) { best = gap; label = it.str; }
        });
      });
      if (!label || !kindOfLabel(label)) {
        for (var k = 0; k < lines.length; k++) {
          var dy = lines[k].base - ln.y;
          if (dy < 4 || dy > 22) continue;
          var words = lines[k].items.filter(function (it) { return it.x < ln.x2 && it.x + it.w > ln.x1; }).map(function (it) { return it.str; }).join(' ').trim();
          if (words && words.length <= 40 && kindOfLabel(words)) { label = words; under = true; }
          break;
        }
      }
      var kind = label ? kindOfLabel(label) : null;
      if (label && !kind) return;          // a line next to some other words: a table rule, not a blank
      if (!label && page.hasText) return;  // on a page with real text, an unlabelled line is a rule
      var len = ln.x2 - ln.x1;
      if (!kind && len < 40) return;
      var guess = kind || 'signature';
      var above = lines.filter(function (l2) { return l2.base < ln.y - 3; }).pop();
      var box = boxOnBlank(guess, ln.x1, ln.x2, ln.y, above ? ln.y - above.base : 1e9);
      push({ kind: kind || 'unknown', guess: guess, role: label ? roleOfLabel(label) : null,
        label: label || 'a drawn line', source: label ? 'line+text' : 'line',
        why: label ? 'the words \u201c' + label + '\u201d ' + (under ? 'under' : 'next to') + ' a line drawn on the page' : 'a line drawn on a scanned page',
        confidence: label ? 'likely' : 'possible', x: box.x, y: box.y, w: box.w, h: box.h, base: round(ln.y, 2) });
    });

    // Form fields are the surest sign of all.
    (page.fields || []).forEach(function (f) {
      var nameWords = String(f.name || '').replace(/[_.\-]+/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2');
      if (f.type === 'Btn' && f.checkBox) {
        var cb = f.box;
        push({ kind: 'tick', role: null, label: f.name, source: 'field', confidence: 'possible', field: f.name,
          why: 'a tick box in the form called \u201c' + f.name + '\u201d', x: cb.x, y: cb.y, w: cb.w, h: cb.h, base: round(cb.y + cb.h, 2) });
        return;
      }
      var kind = f.type === 'Sig' ? 'signature' : kindOfLabel(nameWords);
      if (!kind) return;
      if (f.type === 'Sig' && f.signed) return;
      var role = null, words = nameWords.split(/\s+/).filter(function (w) { return w && !kindOfLabel(w) && !ROLE_STOP.test(w) && !/^\d+$/.test(w); });
      if (words.length) role = tidyRole(words[0]);
      var b = f.box;
      var spot = kind === 'signature'
        ? { x: b.x + 2, y: b.y + 1, w: Math.max(20, b.w - 4), h: Math.max(14, b.h - 2) }
        : { x: b.x + 2, y: b.y + Math.max(0, (b.h - 14) / 2), w: Math.max(20, b.w - 4), h: Math.min(14, b.h) };
      // A field replaces any text-based spot it overlaps.
      for (var i = spots.length - 1; i >= 0; i--) if (spots[i].kind !== 'tick' && overlap(spots[i], spot) > 0.25) spots.splice(i, 1);
      var fieldSpot = { kind: kind, role: role, label: f.name, source: 'field', confidence: 'sure', field: f.name,
        why: 'a ' + (f.type === 'Sig' ? 'signature field' : 'form field') + ' called \u201c' + f.name + '\u201d',
        x: spot.x, y: spot.y, w: spot.w, h: spot.h, base: round(b.y + b.h, 2) };
      if (f.filled) fieldSpot.prefilled = 'text';   // someone has typed into this box already
      push(fieldSpot);
    });

    spots.forEach(function (s) { if (s.kind !== 'tick' && writtenIn(s, page.items || [])) s.prefilled = 'text'; });
    spots.sort(function (a, b) { return a.y - b.y || a.x - b.x; });
    spots.forEach(function (s, i) { s.id = 'p' + pageIndex + 's' + i; delete s.base; });
    return spots;
  }

  /** The strip just above a place's line, where a name, date or signature would be written. */
  function writingZone(s) {
    return { x: s.x + 1, y: s.y + s.h - Math.min(s.h, 16), w: Math.max(1, s.w - 2), h: Math.min(s.h, 16) };
  }

  /** Is there already text in a place (someone typed or signed there)? Only real words count, not the blank itself or its label. */
  function writtenIn(s, items) {
    var z = writingZone(s);
    return items.some(function (it) {
      var re = /[^\s_.\u2026\-\/|:]+/g, m;
      while ((m = re.exec(it.str || ''))) {
        var x1 = charX(it, m.index), x2 = charX(it, m.index + m[0].length);
        var box = { x: x1, y: it.base - it.size * 0.75, w: x2 - x1, h: it.size * 0.8 };
        var w = Math.min(box.x + box.w, z.x + z.w) - Math.max(box.x, z.x), h = Math.min(box.y + box.h, z.y + z.h) - Math.max(box.y, z.y);
        if (w > 2 && h > 1 && w > Math.min(box.w, z.w) * 0.5) return true;
      }
      return false;
    });
  }

  /** Share of dark pixels in a place's writing strip (greyscale picture at scale pixels per point). */
  function inkInSpot(grey, w, h, scale, s, items) {
    var z = writingZone(s), dark = 0, total = 0;
    // Printed words (labels, or a name typed in) are judged from the text
    // layer by writtenIn, so their pixels are left out here.
    var boxes = [];
    (items || []).forEach(function (it) {
      // Only the printed characters of words are hidden; underscores and dots
      // (the blank itself) stay, so a signature drawn over them still counts.
      var re = /[^\s_.\u2026]+/g, m;
      while ((m = re.exec(it.str || ''))) {
        var bx = [(charX(it, m.index) - 1) * scale, (it.base - it.size * 0.85) * scale, (charX(it, m.index + m[0].length) + 1) * scale, (it.base + it.size * 0.25) * scale];
        if (bx[2] > z.x * scale && bx[0] < (z.x + z.w) * scale && bx[3] > z.y * scale && bx[1] < (z.y + z.h) * scale) boxes.push(bx);
      }
    });
    var y0 = Math.max(0, Math.floor(z.y * scale)), y1 = Math.min(h, Math.floor((z.y + z.h) * scale));
    var x0 = Math.max(0, Math.floor(z.x * scale)), x1 = Math.min(w, Math.floor((z.x + z.w) * scale));
    if (y1 <= y0 || x1 <= x0) return 0;
    // The blank line itself (drawn, dotted or a row of underscores, sometimes
    // a little above the place's bottom on a scan) is any row that is mostly dark.
    var rowDark = [], y, x;
    for (y = y0; y < y1; y++) {
      var n = 0;
      for (x = x0; x < x1; x++) if (grey[y * w + x] < 140) n++;
      rowDark.push(n / (x1 - x0));
    }
    var pad = Math.ceil(scale * 1.5), skip = [];
    rowDark.forEach(function (v, i) { if (v > 0.3) for (var k = i - pad; k <= i + pad; k++) skip[k] = true; });
    for (y = y0; y < y1; y++) {
      if (skip[y - y0] || y >= Math.floor((z.y + z.h - 2) * scale)) continue;
      for (x = x0; x < x1; x++) {
        var hidden = false;
        for (var b = 0; b < boxes.length && !hidden; b++) hidden = x >= boxes[b][0] && x <= boxes[b][2] && y >= boxes[b][1] && y <= boxes[b][3];
        if (hidden) continue;
        total++; if (grey[y * w + x] < 140) dark++;
      }
    }
    return total ? dark / total : 0;
  }

  /**
   * Signing blocks laid out as a table: a header row naming the columns
   * (Name, Signature, Date) and a row under it for each person, labelled in
   * the first column ("Society president"). Returns {spots, used}.
   */
  function tableSpots(lines, pageW) {
    var out = [], used = {}, areas = [], right = (pageW || 595) - 24;
    lines.forEach(function (line, li) {
      if (used[li] || blanksInLine(line).blanks.length) return;
      var cols = [];
      line.items.forEach(function (it) {
        var t = it.str.trim();
        if (t.length > 22 || /_{3,}|:/.test(t)) return;
        var k = kindOfLabel(t);
        if (k && k !== 'initials' || /^role$/i.test(t)) cols.push({ kind: /^role$/i.test(t) ? null : k, x: it.x, w: it.w, label: t });
      });
      cols.sort(function (a, b) { return a.x - b.x; });
      // A first column headed "Position" or "Title" names whose row it is, like "Role".
      if (cols.length && cols[0].kind === 'text') cols[0].kind = null;
      var kinds = cols.filter(function (c) { return c.kind; });
      if (kinds.length < 2 || !kinds.some(function (c) { return c.kind === 'signature' || c.kind === 'name'; })) return;
      var first = kinds[0].x, rows = 0, lastBase = line.base;
      for (var k = li + 1; k < lines.length && rows < 8; k++) {
        var row = lines[k];
        if (row.base - (k === li + 1 ? line.base : lines[k - 1].base) > 60) break;
        var left = row.items.filter(function (it) { return it.x + it.w <= first - 2; });
        if (!left.length) break;
        var label = left.map(function (it) { return it.str; }).join(' ').trim();
        if (label.length > 40) break;
        var room = row.base - (k === li + 1 ? line.base : lines[k - 1].base);
        var role = tidyRole(label.split(/\s+/).slice(0, 3).join(' '));
        cols.forEach(function (c, ci) {
          if (!c.kind) return;
          var next = cols[ci + 1], x1 = c.x - 2, x2 = Math.min(next ? next.x - 6 : c.x + Math.max(110, c.w * 1.6), right);
          var t = { kind: c.kind, role: role, label: label + ': ' + c.label, base: row.base + 1, x1: x1, x2: x2, room: room,
            why: 'the \u201c' + c.label + '\u201d column of a table, in the row for \u201c' + label + '\u201d' };
          // A blank printed in the cell (a date written __/__/____) is where the mark goes.
          var inCell = row.items.filter(function (it) { return it.x < x2 && it.x + it.w > x1 + 2; });
          var blank = inCell.length ? blanksInLine({ items: inCell }).blanks[0] : null;
          if (blank) { t.x1 = blank.x1; t.x2 = blank.x2; if (blank.parts) t.parts = blank.parts; }
          out.push(t);
        });
        used[k] = true;
        rows++;
        lastBase = row.base;
      }
      if (rows) {
        used[li] = true;
        areas.push({ y1: line.base - line.size - 10, y2: lastBase + 12, x1: cols[0].x - 12, x2: right + 24 });
      }
    });
    return { spots: out, used: used, areas: areas };
  }

  /** Share of the smaller box that two boxes have in common (0 to 1). */
  function overlap(a, b) {
    var w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
    var h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    if (w <= 0 || h <= 0) return 0;
    return w * h / Math.min(a.w * a.h, b.w * b.h);
  }

  /**
   * Find horizontal drawn lines in a greyscale picture of a page (one byte
   * per pixel, 0 is black). scale = pixels per point. Returns lines in points.
   */
  function detectLines(grey, w, h, scale, opts) {
    opts = opts || {};
    var minLen = (opts.minLen || 50) * scale, maxThick = Math.max(2, Math.round((opts.maxThick || 3.2) * scale));
    var dark = opts.dark || 150, gapAllow = Math.max(2, Math.round(1.5 * scale));
    var runs = [];
    for (var y = 0; y < h; y++) {
      var row = y * w, start = -1, gaps = 0, lastDark = -1;
      for (var x = 0; x <= w; x++) {
        var isDark = x < w && grey[row + x] < dark;
        if (isDark) {
          if (start < 0) start = x;
          lastDark = x; gaps = 0;
        } else if (start >= 0) {
          gaps++;
          if (gaps > gapAllow || x === w) {
            if (lastDark - start + 1 >= minLen) runs.push({ y: y, x1: start, x2: lastDark });
            start = -1; gaps = 0;
          }
        }
      }
    }
    // Merge runs on neighbouring rows into one stroke; reject thick bars.
    runs.sort(function (a, b) { return a.x1 - b.x1 || a.y - b.y; });
    var groups = [];
    runs.forEach(function (r) {
      var g = null;
      for (var i = 0; i < groups.length; i++) {
        var q = groups[i];
        if (r.y - q.y2 <= 2 && r.y >= q.y1 && Math.abs(r.x1 - q.x1) < 6 * scale && Math.abs(r.x2 - q.x2) < 6 * scale) { g = q; break; }
      }
      if (g) { g.y2 = Math.max(g.y2, r.y); g.x1 = Math.min(g.x1, r.x1); g.x2 = Math.max(g.x2, r.x2); }
      else groups.push({ y1: r.y, y2: r.y, x1: r.x1, x2: r.x2 });
    });
    groups = groups.filter(function (g) { return g.y2 - g.y1 + 1 <= maxThick; });
    // A line on a slightly skewed scan breaks into a staircase of pieces that
    // overlap end to end: chain those back into one line.
    groups.sort(function (a, b) { return a.x1 - b.x1; });
    var lines = [];
    groups.forEach(function (g) {
      var mid = (g.y1 + g.y2) / 2, hit = null;
      for (var i = 0; i < lines.length; i++) {
        var L = lines[i], endY = L.x2 >= g.x2 ? null : L.yEnd;
        var near = Math.abs((endY == null ? (L.y1 + L.y2) / 2 : endY) - mid) <= 1.6 * scale;
        if (near && g.x1 <= L.x2 + 3 * scale) { hit = L; break; }
      }
      if (hit) {
        if (g.x2 > hit.x2) { hit.x2 = g.x2; hit.yEnd = mid; }
        hit.y1 = Math.min(hit.y1, g.y1); hit.y2 = Math.max(hit.y2, g.y2);
      } else {
        lines.push({ x1: g.x1, x2: g.x2, y1: g.y1, y2: g.y2, yEnd: mid });
      }
    });
    var out = [];
    lines.forEach(function (g) {
      if (g.x2 - g.x1 + 1 < minLen) return;
      if (g.y2 - g.y1 + 1 > Math.max(maxThick, (g.x2 - g.x1) * 0.035)) return;   // steeper than about 2 degrees: not a blank
      // A real blank has empty space just above it (room to sign).
      var probe = Math.round(8 * scale), inkAbove = 0, total = 0;
      for (var yy = Math.max(0, g.y1 - probe); yy < g.y1 - 1; yy++) {
        for (var xx = g.x1; xx <= g.x2; xx += 2) { total++; if (grey[yy * w + xx] < dark) inkAbove++; }
      }
      if (total && inkAbove / total > 0.08) return;
      out.push({ x1: round(g.x1 / scale, 1), x2: round((g.x2 + 1) / scale, 1), y: round((g.y1 + g.y2 + 1) / 2 / scale, 1) });
    });
    return out.sort(function (a, b) { return a.y - b.y || a.x1 - b.x1; });
  }

  /** Every role named across a document's spots, most frequent first. */
  function rolesIn(spots) {
    var counts = {};
    spots.forEach(function (s) { if (s.role) counts[s.role] = (counts[s.role] || 0) + 1; });
    return Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a] || a.localeCompare(b); })
      .map(function (r) { return { role: r, count: counts[r] }; });
  }

  /**
   * Guess which role the signer is: the role printed next to their own name
   * (e.g. "Tenant   Alex Morgan" on page 1), otherwise the most common one.
   */
  function guessRole(pagesText, signerName, roles) {
    if (!roles.length) return null;
    var name = String(signerName || '').trim().toLowerCase();
    if (name) {
      for (var p = 0; p < pagesText.length; p++) {
        var lines = pagesText[p];
        for (var i = 0; i < lines.length; i++) {
          var t = lines[i].toLowerCase();
          if (t.indexOf(name) < 0) continue;
          for (var r = 0; r < roles.length; r++) {
            if (t.indexOf(roles[r].role.toLowerCase()) >= 0) return roles[r].role;
          }
        }
      }
    }
    // A witness or the office is never the main signer unless chosen.
    var main = roles.filter(function (r) { return !/^(witness|office)$/i.test(r.role); });
    return (main[0] || roles[0]).role;
  }

  // ------------------------------------------------------------------
  // Marks: what goes where
  // ------------------------------------------------------------------

  var markSeq = 0;
  function newMark(kind, page, box, extra) {
    var m = { id: 'm' + (++markSeq) + '-' + Math.random().toString(36).slice(2, 6), kind: kind, page: page,
      x: round(box.x, 2), y: round(box.y, 2), w: round(box.w, 2), h: round(box.h, 2) };
    if (extra) for (var k in extra) m[k] = extra[k];
    return m;
  }

  /** The text a mark shows (for date, name and text marks). */
  /**
   * The person a mark belongs to: you (the kit itself) when mark.who is empty,
   * otherwise one of the other people in the kit (kit.others).
   */
  function personOf(kit, who) {
    if (!who || !kit) return kit || {};
    var p = (kit.others || []).filter(function (o) { return o.id === who; })[0];
    return p || kit;
  }

  function artOf(person, kind) {
    if (kind === 'signature') return person.signature || null;
    return person.initialsMark || (person.initials || person.name ? { type: 'typed', text: person.initials || initialsOf(person.name), font: 'hand' } : null);
  }

  function markText(mark, kit, when) {
    if (mark.kind === 'date') return mark.text || formatDate(when || new Date(), kit.dateFormat);
    if (mark.kind === 'name') return mark.text || personOf(kit, mark.who).name || '';
    if (mark.kind === 'text') return mark.text || '';
    if (mark.kind === 'tick') return '';
    return '';
  }

  /**
   * Marks for every spot that belongs to the chosen role (or to no role).
   * opts.who gives them to another person in the kit; opts.strict leaves out
   * places that name no role (those are yours).
   */
  function marksForSpots(spots, role, kit, opts) {
    opts = opts || {};
    var marks = [], person = personOf(kit, opts.who);
    spots.forEach(function (s) {
      if (s.role && role && s.role !== role) return;
      if (opts.strict && s.role !== role) return;
      if (s.kind === 'unknown' || s.kind === 'tick' || s.prefilled || s.skip) return;
      if (s.kind === 'text' && !person.position) return;
      var extra = { spot: s.id };
      if (s.parts) extra.parts = s.parts;
      if (s.kind === 'text') extra.text = person.position;
      if (opts.who) extra.who = opts.who;
      marks.push(newMark(s.kind, s.page, s, extra));
    });
    return marks;
  }

  /**
   * Marks for you and for everyone given a role: assignments maps a role to
   * a person's id in kit.others.
   */
  function marksForPeople(spots, role, kit, assignments) {
    var marks = marksForSpots(spots, role, kit);
    Object.keys(assignments || {}).forEach(function (r) {
      var who = assignments[r];
      if (!who || r === role || personOf(kit, who) === kit) return;
      marks = marks.concat(marksForSpots(spots, r, kit, { who: who, strict: true }));
    });
    return marks;
  }

  /**
   * Initials in the same corner of every page that has none yet. corner is
   * 'bottom-right' or 'bottom-left'; margin in points.
   */
  function initialsEveryPage(pages, marks, corner, margin) {
    margin = margin == null ? 28 : margin;
    var out = [];
    pages.forEach(function (pg, i) {
      var has = marks.some(function (m) { return m.page === i && m.kind === 'initials'; });
      if (has) return;
      var w = 46, h = 19;
      var x = corner === 'bottom-left' ? margin : pg.W - margin - w;
      out.push(newMark('initials', i, { x: x, y: pg.H - margin - h, w: w, h: h }, { auto: true }));
    });
    return out;
  }

  /** How far through a document the signer is: spots for them (one role, or several) and spots filled. */
  function progress(spots, marks, role) {
    var roles = Array.isArray(role) ? role : [role];
    var mine = spots.filter(function (s) {
      return (!s.role || !roles[0] || roles.indexOf(s.role) >= 0) && s.kind !== 'unknown' && s.kind !== 'tick' && !s.prefilled && !s.skip;
    });
    var done = mine.filter(function (s) {
      return marks.some(function (m) { return m.page === s.page && overlap(m, s) > 0.4; });
    });
    return { needed: mine.length, done: done.length, left: mine.length - done.length,
      pagesLeft: unique(mine.filter(function (s) { return done.indexOf(s) < 0; }).map(function (s) { return s.page; })) };
  }

  function unique(a) { return a.filter(function (v, i) { return a.indexOf(v) === i; }); }

  // ------------------------------------------------------------------
  // Drawn signatures: smoothing and pen width
  // ------------------------------------------------------------------

  /**
   * Turn raw pointer points [x, y, t, pressure?] into smooth segments with a
   * width each, like a fountain pen: thinner when the pen moves fast.
   * Returns [{x1, y1, x2, y2, w}] in the stroke's own units.
   */
  function strokeSegments(stroke, baseWidth) {
    baseWidth = baseWidth || 5;
    if (!stroke || !stroke.length) return [];
    if (stroke.length === 1) {
      var p = stroke[0];
      return [{ x1: p[0], y1: p[1], x2: p[0] + 0.01, y2: p[1], w: baseWidth }];
    }
    // Catmull-Rom spline through the points, four steps between each pair.
    var pts = [], i, j;
    for (i = 0; i < stroke.length - 1; i++) {
      var p0 = stroke[Math.max(0, i - 1)], p1 = stroke[i], p2 = stroke[i + 1], p3 = stroke[Math.min(stroke.length - 1, i + 2)];
      for (j = 0; j < 4; j++) {
        var t = j / 4, t2 = t * t, t3 = t2 * t;
        var x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3);
        var y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3);
        var tt = (p1[2] || 0) + ((p2[2] || 0) - (p1[2] || 0)) * t;
        var pr = p1[3] != null && p2[3] != null ? p1[3] + (p2[3] - p1[3]) * t : null;
        pts.push([x, y, tt, pr]);
      }
    }
    var lastP = stroke[stroke.length - 1];
    pts.push([lastP[0], lastP[1], lastP[2] || 0, lastP[3] != null ? lastP[3] : null]);
    var segs = [], wPrev = baseWidth;
    for (i = 1; i < pts.length; i++) {
      var a = pts[i - 1], b = pts[i];
      var dist = Math.hypot(b[0] - a[0], b[1] - a[1]), dt = Math.max(1, b[2] - a[2]);
      var target;
      if (b[3] != null && b[3] > 0 && b[3] !== 0.5) target = baseWidth * (0.45 + b[3] * 0.9);
      else target = baseWidth * clamp(1.25 - (dist / dt) * 0.18, 0.45, 1.25);
      var wNow = wPrev * 0.7 + target * 0.3;
      segs.push({ x1: round(a[0], 2), y1: round(a[1], 2), x2: round(b[0], 2), y2: round(b[1], 2), w: round(wNow, 3) });
      wPrev = wNow;
    }
    return segs;
  }

  /** The box the ink actually covers: [minX, minY, maxX, maxY]. */
  function strokesBounds(strokes) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    strokes.forEach(function (s) { s.forEach(function (p) {
      b[0] = Math.min(b[0], p[0]); b[1] = Math.min(b[1], p[1]); b[2] = Math.max(b[2], p[0]); b[3] = Math.max(b[3], p[1]);
    }); });
    return isFinite(b[0]) ? b : [0, 0, 1, 1];
  }

  /**
   * Segments for a drawn mark fitted into a display box, keeping the ink's
   * proportions and centring it. Width scales with the drawing.
   */
  function fitStrokes(strokes, box, baseWidth) {
    // Bounds of the smoothed curve, not just the raw points: a spline can
    // swing a little past the points it passes through.
    var all = [], bb = [Infinity, Infinity, -Infinity, -Infinity], pad0 = (baseWidth || 5) * 0.8;
    strokes.forEach(function (s) { strokeSegments(s, baseWidth).forEach(function (g) {
      all.push(g);
      bb[0] = Math.min(bb[0], g.x1, g.x2); bb[1] = Math.min(bb[1], g.y1, g.y2);
      bb[2] = Math.max(bb[2], g.x1, g.x2); bb[3] = Math.max(bb[3], g.y1, g.y2);
    }); });
    if (!all.length) return [];
    var sw = bb[2] - bb[0] + 2 * pad0, sh = bb[3] - bb[1] + 2 * pad0;
    var k = Math.min(box.w / sw, box.h / sh);
    var ox = box.x + (box.w - sw * k) / 2 - (bb[0] - pad0) * k, oy = box.y + (box.h - sh * k) / 2 - (bb[1] - pad0) * k;
    return all.map(function (g) {
      return { x1: ox + g.x1 * k, y1: oy + g.y1 * k, x2: ox + g.x2 * k, y2: oy + g.y2 * k, w: Math.max(0.35, g.w * k) };
    });
  }

  /** The proportions of a mark's artwork, so a placed box can match them. */
  function markAspect(art) {
    if (!art) return 3;
    if (art.type === 'drawn') { var b = strokesBounds(art.strokes); return clamp((b[2] - b[0] + 10) / (b[3] - b[1] + 10), 0.6, 8); }
    if (art.w && art.h) return clamp(art.w / art.h, 0.6, 8);
    return 3;
  }

  // ------------------------------------------------------------------
  // A photographed signature: lifting the ink off the paper
  // ------------------------------------------------------------------

  /**
   * rgba: pixels (4 bytes each), w by h. Returns the ink as an alpha mask
   * with the paper removed, specks dropped and the ink cropped tight.
   * opts.strength (0 to 1): how dark something must be to count as ink.
   */
  function liftInk(rgba, w, h, opts) {
    opts = opts || {};
    var strength = opts.strength == null ? 0.5 : opts.strength;
    var n = w * h, lum = new Float32Array(n), i, x, y;
    for (i = 0; i < n; i++) lum[i] = 0.299 * rgba[i * 4] + 0.587 * rgba[i * 4 + 1] + 0.114 * rgba[i * 4 + 2];
    // Local paper brightness: a wide box blur via a summed-area table, so
    // shadows and uneven light do not turn into ink.
    var r = Math.max(8, Math.round(Math.min(w, h) / 12));
    var sat = new Float64Array((w + 1) * (h + 1));
    for (y = 0; y < h; y++) {
      var rowSum = 0;
      for (x = 0; x < w; x++) {
        rowSum += lum[y * w + x];
        sat[(y + 1) * (w + 1) + x + 1] = sat[y * (w + 1) + x + 1] + rowSum;
      }
    }
    var alpha = new Uint8Array(n), drop = 0.10 + strength * 0.22, soft = 0.08;
    for (y = 0; y < h; y++) {
      var ya = Math.max(0, y - r), yb = Math.min(h, y + r + 1);
      for (x = 0; x < w; x++) {
        var xa = Math.max(0, x - r), xb = Math.min(w, x + r + 1);
        var area = (yb - ya) * (xb - xa);
        var mean = (sat[yb * (w + 1) + xb] - sat[ya * (w + 1) + xb] - sat[yb * (w + 1) + xa] + sat[ya * (w + 1) + xa]) / area;
        var paper = Math.max(mean, 1);
        var depth = 1 - lum[y * w + x] / paper;            // 0 = paper, 1 = black
        var a = (depth - drop) / soft;
        alpha[y * w + x] = a <= 0 ? 0 : a >= 1 ? 255 : Math.round(a * 255);
      }
    }
    // Drop specks: small connected blobs of ink.
    var minArea = Math.max(6, Math.round(n * (opts.speck == null ? 0.00004 : opts.speck)));
    var seen = new Uint8Array(n), stack = new Int32Array(n), kept = 0, removed = 0;
    for (i = 0; i < n; i++) {
      if (!alpha[i] || seen[i]) continue;
      var top = 0, comp = [];
      stack[top++] = i; seen[i] = 1;
      while (top) {
        var p = stack[--top]; comp.push(p);
        var px = p % w, py = (p - px) / w;
        for (var dy = -1; dy <= 1; dy++) for (var dx = -1; dx <= 1; dx++) {
          var qx = px + dx, qy = py + dy;
          if (qx < 0 || qy < 0 || qx >= w || qy >= h) continue;
          var q = qy * w + qx;
          if (alpha[q] && !seen[q]) { seen[q] = 1; stack[top++] = q; }
        }
      }
      if (comp.length < minArea) { comp.forEach(function (c) { alpha[c] = 0; }); removed++; }
      else kept++;
    }
    // Crop to the ink with a small margin.
    var minX = w, minY = h, maxX = -1, maxY = -1;
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) if (alpha[y * w + x] > 60) {
      if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
    if (maxX < 0) return { found: false, w: 0, h: 0, alpha: new Uint8Array(0), blobs: 0, specks: removed, coverage: 0 };
    var m = Math.round(Math.max(maxX - minX, maxY - minY) * 0.03) + 2;
    minX = Math.max(0, minX - m); minY = Math.max(0, minY - m); maxX = Math.min(w - 1, maxX + m); maxY = Math.min(h - 1, maxY + m);
    var cw = maxX - minX + 1, chh = maxY - minY + 1, out = new Uint8Array(cw * chh), inkPx = 0;
    for (y = 0; y < chh; y++) for (x = 0; x < cw; x++) {
      var v = alpha[(y + minY) * w + x + minX];
      out[y * cw + x] = v;
      if (v > 127) inkPx++;
    }
    return { found: true, w: cw, h: chh, alpha: out, crop: [minX, minY, cw, chh], blobs: kept, specks: removed,
      coverage: round(inkPx / (cw * chh), 4) };
  }

  /** Plain-English checks on a lifted signature, so a bad photo is caught. */
  function inkWarnings(res, srcW, srcH) {
    var w = [];
    if (!res.found) return ['No ink was found. Try a photo with the signature filling more of the frame, or raise the ink strength.'];
    if (res.coverage > 0.35) w.push('A lot of the picture counted as ink, so shadows or paper texture may have come through. Lower the ink strength or crop closer.');
    if (res.blobs > 60) w.push('The ink is in many separate pieces; the photo may be grainy. Try lowering the ink strength.');
    if (res.w < 120 || res.h < 30) w.push('The signature is small in this photo (' + res.w + ' by ' + res.h + ' pixels), so it may look soft when printed. A closer photo will be sharper.');
    if (res.crop && (res.crop[2] > srcW * 0.97 && res.crop[3] > srcH * 0.97)) w.push('The ink reaches every edge of the photo, which usually means the edges of the paper or a shadow were picked up.');
    return w;
  }

  // ------------------------------------------------------------------
  // The signing kit: your signature, initials and details, saved as JSON
  // ------------------------------------------------------------------

  var HEX_COLOUR = /^#[0-9a-fA-F]{6}$/;

  function validArt(a, label, problems) {
    if (!a) return null;
    if (a.type === 'drawn') {
      if (!Array.isArray(a.strokes) || !a.strokes.length) { problems.push(label + ' has no strokes.'); return null; }
      var strokes = a.strokes.filter(Array.isArray).map(function (s) {
        return s.filter(function (p) { return Array.isArray(p) && isFinite(p[0]) && isFinite(p[1]); })
          .map(function (p) { return p.slice(0, 4).map(Number); });
      }).filter(function (s) { return s.length; });
      if (!strokes.length) { problems.push(label + ' has no usable points.'); return null; }
      return { type: 'drawn', strokes: strokes, width: isFinite(a.width) ? clamp(Number(a.width), 1, 20) : 5 };
    }
    if (a.type === 'typed') {
      if (!a.text) { problems.push(label + ' is typed but has no text.'); return null; }
      var typed = { type: 'typed', text: String(a.text).slice(0, 80), font: a.font || 'flowing' };
      if (/^data:image\/png;base64,/.test(a.png || '')) { typed.png = a.png; typed.w = Number(a.w) || 0; typed.h = Number(a.h) || 0; }
      return typed;
    }
    if (a.type === 'image') {
      if (!/^data:image\/png;base64,/.test(a.png || '')) { problems.push(label + ' should be a PNG picture.'); return null; }
      return { type: 'image', png: a.png, w: Number(a.w) || 0, h: Number(a.h) || 0, source: a.source || 'photo' };
    }
    problems.push(label + ' is of an unknown type (' + a.type + ').');
    return null;
  }

  function validateKit(obj) {
    var problems = [];
    if (!obj || typeof obj !== 'object') return { kit: null, problems: ['This is not a signing kit file.'] };
    if (obj.format !== 'dotted-line-kit') problems.push('The file does not say it is a Dotted line signing kit; reading it anyway.');
    var kit = {
      format: 'dotted-line-kit', version: 1,
      name: String(obj.name || '').slice(0, 120),
      initials: String(obj.initials || '').slice(0, 8),
      position: String(obj.position || '').slice(0, 120),
      dateFormat: DATE_FORMATS[obj.dateFormat] ? obj.dateFormat : 'dd/mm/yyyy',
      ink: HEX_COLOUR.test(obj.ink || '') ? obj.ink : '#1f2f9e',
      signature: validArt(obj.signature, 'The signature', problems),
      initialsMark: validArt(obj.initialsMark, 'The initials', problems),
      templates: validTemplates(obj.templates, problems),
      others: validOthers(obj.others, problems)
    };
    if (!kit.signature) problems.push('There is no signature in this kit yet.');
    if (!kit.initials && kit.name) kit.initials = initialsOf(kit.name);
    return { kit: kit, problems: problems };
  }

  /** Other people who sign on this device: each with a name and their own marks. */
  function validOthers(list, problems) {
    var out = [], ids = {};
    (Array.isArray(list) ? list : []).slice(0, 12).forEach(function (o, i) {
      if (!o || typeof o !== 'object' || !String(o.name || '').trim()) { problems.push('Someone in the kit has no name and was left out.'); return; }
      var id = String(o.id || 'p' + (i + 1)).slice(0, 40);
      while (ids[id]) id += '+';
      ids[id] = true;
      var name = String(o.name).trim().slice(0, 120);
      out.push({ id: id, name: name, initials: String(o.initials || initialsOf(name)).slice(0, 8), position: String(o.position || '').slice(0, 120),
        signature: validArt(o.signature, name + '\u2019s signature', problems), initialsMark: validArt(o.initialsMark, name + '\u2019s initials', problems) });
    });
    return out;
  }

  function initialsOf(name) {
    return String(name || '').split(/[\s-]+/).filter(Boolean).map(function (p) { return p.charAt(0).toUpperCase(); }).join('').slice(0, 4);
  }

  function hexToRgb01(hex) {
    var n = parseInt(String(hex || '#1f2f9e').slice(1), 16);
    return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
  }

  // ------------------------------------------------------------------
  // Forms you sign again and again: remembering where the marks go
  // ------------------------------------------------------------------

  /** A file name with its numbers taken out: "timesheet-week-49.pdf" -> "timesheet week #". */
  function nameStem(name) {
    return String(name || '').toLowerCase().replace(/\.pdf$/, '').replace(/\d+/g, '#').replace(/[^a-z#]+/g, ' ').replace(/(# ?)+/g, '# ').trim();
  }

  /** What a form looks like, for recognising it next time (no document text is kept beyond its common words). */
  function formFingerprint(pages, name) {
    var words = [];
    pages.slice(0, 2).forEach(function (p) {
      textLines(p.items || []).forEach(function (l) {
        l.text.toLowerCase().split(/[^a-zÀ-ɏ]+/).forEach(function (w) {
          if (w.length > 2 && words.length < 160 && words.indexOf(w) < 0) words.push(w);
        });
      });
    });
    return {
      pages: pages.length,
      sizes: pages.map(function (p) { return [Math.round(p.W), Math.round(p.H)]; }),
      words: words,
      lines: pages.slice(0, 3).map(function (p) { return (p.lines || []).map(function (l) { return Math.round(l.y); }); }),
      stem: nameStem(name)
    };
  }

  function shareMatched(a, b, tol) {
    if (!a.length || !b.length) return 0;
    var used = {}, hits = 0;
    a.forEach(function (v) {
      for (var i = 0; i < b.length; i++) if (!used[i] && Math.abs(b[i] - v) <= tol) { used[i] = true; hits++; return; }
    });
    return hits / Math.max(a.length, b.length);
  }

  /** How well a new document matches a saved form: {score (0 to 1), why}. */
  function matchTemplate(fp, tpl) {
    var t = tpl.fp, need = 0;
    tpl.marks.forEach(function (m) { need = Math.max(need, m.page); });
    if (fp.pages <= need) return { score: 0, why: 'it has fewer pages' };
    for (var i = 0; i <= need; i++) {
      var a = fp.sizes[i], b = t.sizes[i];
      if (!a || !b || Math.abs(a[0] - b[0]) > 3 || Math.abs(a[1] - b[1]) > 3) return { score: 0, why: 'its pages are a different size' };
    }
    var why = [], score = 0;
    if (fp.words.length >= 8 && t.words.length >= 8) {
      var common = fp.words.filter(function (w) { return t.words.indexOf(w) >= 0; }).length;
      score = common / (fp.words.length + t.words.length - common);
      why.push(Math.round(score * 100) + '% of its words match');
    } else if ((fp.lines[0] || []).length >= 2 && (t.lines[0] || []).length >= 2) {
      var shares = [];
      for (var k = 0; k < Math.min(fp.lines.length, t.lines.length); k++) if ((t.lines[k] || []).length) shares.push(shareMatched(t.lines[k], fp.lines[k] || [], 4));
      score = shares.reduce(function (x, y) { return x + y; }, 0) / Math.max(1, shares.length);
      why.push(Math.round(score * 100) + '% of its drawn lines are in the same places');
    }
    if (fp.stem && fp.stem === t.stem) { score = Math.max(score, 0.45) + 0.2; why.push('the file name follows the same pattern'); }
    if (fp.pages === t.pages) score += 0.05;
    return { score: round(clamp(score, 0, 1), 3), why: why.join(' and ') || 'nothing in common' };
  }

  /** The saved form that best matches, if any is close enough. */
  function bestTemplate(fp, templates) {
    var best = null;
    (templates || []).forEach(function (tpl) {
      var m = matchTemplate(fp, tpl);
      if (m.score >= 0.6 && (!best || m.score > best.score)) best = { template: tpl, score: m.score, why: m.why };
    });
    return best;
  }

  function makeTemplate(pages, name, marks, role, label, when) {
    return {
      id: 't' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5),
      label: String(label || nameStem(name) || 'Saved form').slice(0, 80), role: role || null,
      created: when ? when.getFullYear() + '-' + pad(when.getMonth() + 1, 2) + '-' + pad(when.getDate(), 2) : null,
      fp: formFingerprint(pages, name),
      marks: marks.map(function (m) {
        var out = { kind: m.kind, page: m.page, x: round(m.x, 2), y: round(m.y, 2), w: round(m.w, 2), h: round(m.h, 2) };
        if (m.text && m.kind === 'text') out.text = m.text;
        return out;
      })
    };
  }

  /** Marks from a saved form, kept inside each page. */
  function applyTemplate(tpl, pages) {
    return tpl.marks.filter(function (m) { return pages[m.page]; }).map(function (m) {
      var p = pages[m.page], w = Math.min(m.w, p.W), h = Math.min(m.h, p.H);
      return newMark(m.kind, m.page, { x: clamp(m.x, 0, p.W - w), y: clamp(m.y, 0, p.H - h), w: w, h: h },
        m.text ? { text: m.text, template: tpl.id } : { template: tpl.id });
    });
  }

  var MARK_KINDS = ['signature', 'initials', 'date', 'name', 'text', 'tick'];

  function validMarks(list) {
    return (Array.isArray(list) ? list : []).filter(function (m) {
      return m && MARK_KINDS.indexOf(m.kind) >= 0 && m.page === Math.floor(m.page) && m.page >= 0 &&
        [m.x, m.y, m.w, m.h].every(function (v) { return typeof v === 'number' && isFinite(v); }) && m.w > 0 && m.h > 0;
    }).map(function (m) {
      var out = { kind: m.kind, page: m.page, x: m.x, y: m.y, w: m.w, h: m.h };
      if (typeof m.text === 'string' && m.text) out.text = m.text.slice(0, 120);
      if (typeof m.who === 'string' && m.who) out.who = m.who.slice(0, 40);
      return out;
    });
  }

  function validTemplates(list, problems) {
    var out = [];
    (Array.isArray(list) ? list : []).slice(0, 50).forEach(function (t) {
      var fp = t && t.fp;
      var ok = fp && typeof fp.pages === 'number' && Array.isArray(fp.sizes) && Array.isArray(fp.words) && Array.isArray(fp.lines);
      var marks = ok ? validMarks(t.marks) : [];
      if (!ok || !marks.length) { problems.push('A saved form in the kit could not be read and was left out.'); return; }
      out.push({ id: String(t.id || 't' + out.length), label: String(t.label || 'Saved form').slice(0, 80), role: t.role ? String(t.role) : null,
        created: t.created ? String(t.created).slice(0, 10) : null,
        fp: { pages: fp.pages, sizes: fp.sizes.map(function (s) { return [Number(s[0]) || 0, Number(s[1]) || 0]; }),
          words: fp.words.map(String).slice(0, 160), lines: fp.lines.map(function (l) { return (Array.isArray(l) ? l : []).map(Number); }),
          stem: String(fp.stem || '') },
        marks: marks });
    });
    return out;
  }

  // ------------------------------------------------------------------
  // Saving a signing session to finish later (or on another device)
  // ------------------------------------------------------------------

  function makeProject(docs, kit, settings, when) {
    return {
      format: 'dotted-line-project', version: 1, saved: localISO(when || new Date()),
      docs: docs.map(function (d) {
        var out = { name: d.name, pdf: toBase64(d.bytes), role: d.role || null, marks: validMarks(d.marks) };
        var skipped = (d.spots || []).filter(function (sp) { return sp.skip; }).map(function (sp) { return sp.id; });
        if (skipped.length) out.skipped = skipped;
        return out;
      }),
      kit: kit || null, settings: settings || null
    };
  }

  /** Read a saved session: {docs: [{name, bytes, role, marks}], kit, settings, problems}. */
  function readProject(obj) {
    var problems = [];
    if (!obj || obj.format !== 'dotted-line-project') return { docs: [], problems: ['This is not a saved Dotted line session.'] };
    var docs = (Array.isArray(obj.docs) ? obj.docs : []).map(function (d, i) {
      var bytes = typeof d.pdf === 'string' ? fromBase64(d.pdf) : new Uint8Array(0);
      if (sniff(bytes) !== 'pdf') { problems.push('Document ' + (i + 1) + ' in the session is not a readable PDF and was skipped.'); return null; }
      return { name: String(d.name || 'document-' + (i + 1) + '.pdf'), bytes: bytes, role: d.role ? String(d.role) : null, marks: validMarks(d.marks),
        skipped: Array.isArray(d.skipped) ? d.skipped.filter(function (x) { return typeof x === 'string'; }) : [] };
    }).filter(Boolean);
    var kit = obj.kit ? validateKit(obj.kit) : null;
    if (kit) problems = problems.concat(kit.problems.filter(function (p) { return !/no signature in this kit/.test(p); }));
    var settings = obj.settings && typeof obj.settings === 'object' ? obj.settings : null;
    return { docs: docs, kit: kit ? kit.kit : null, settings: settings, problems: problems };
  }

  // ------------------------------------------------------------------
  // The signing record
  // ------------------------------------------------------------------

  var SIMPLE_NOTE = 'Simple electronic signature placed with Dotted line. This is not a certificate-based digital signature.';

  function buildRecord(doc, marks, kit, when, saveMode, previous) {
    var others = unique(marks.filter(function (m) { return m.who; }).map(function (m) { return personOf(kit, m.who).name; })).filter(Boolean);
    var record = {
      format: 'dotted-line-record', version: 1,
      signer: kit.name || null,
      signedAt: localISO(when),
      document: { name: doc.name, sha256: doc.sha256, pages: doc.pageCount, bytes: doc.size },
      saveMode: saveMode,
      marks: marks.map(function (m) {
        var out = { page: m.page + 1, kind: m.kind, box: [round(m.x, 1), round(m.y, 1), round(m.w, 1), round(m.h, 1)] };
        if (m.who) out.by = personOf(kit, m.who).name;
        return out;
      }),
      note: SIMPLE_NOTE
    };
    if (others.length) record.alsoSignedBy = others;
    if (previous && previous.format === 'dotted-line-record') record.previous = trimChain(previous, 6);
    return record;
  }

  function trimChain(rec, depth) {
    var copy = JSON.parse(JSON.stringify(rec));
    var r = copy;
    for (var i = 1; r && i < depth; i++) r = r.previous;
    if (r) delete r.previous;
    return copy;
  }

  /** Every signing in a record, newest first. */
  function recordChain(rec) {
    var out = [];
    for (var r = rec; r && out.length < 20; r = r.previous) out.push(r);
    return out;
  }

  /** Everyone who has signed, oldest first, from a record and the ones before it. */
  function signersOf(rec) {
    var names = [];
    recordChain(rec).reverse().forEach(function (r) {
      [r.signer].concat(r.alsoSignedBy || []).forEach(function (n) { if (n && names.indexOf(n) < 0) names.push(n); });
    });
    return names;
  }

  function describeMarks(marks) {
    var byKind = {};
    marks.forEach(function (m) { (byKind[m.kind] = byKind[m.kind] || []).push(m.page + 1); });
    var words = { signature: 'Signature', initials: 'Initials', date: 'Date', name: 'Name', text: 'Text', tick: 'Tick' };
    return Object.keys(byKind).map(function (k) {
      var pages = unique(byKind[k]).sort(function (a, b) { return a - b; });
      return words[k] + ' on ' + (pages.length === 1 ? 'page ' : 'pages ') + rangeText(pages);
    });
  }

  function rangeText(nums) {
    var out = [], i = 0;
    while (i < nums.length) {
      var j = i;
      while (j + 1 < nums.length && nums[j + 1] === nums[j] + 1) j++;
      out.push(j > i + 1 ? nums[i] + ' to ' + nums[j] : j === i + 1 ? nums[i] + ', ' + nums[j] : String(nums[i]));
      i = j + 1;
    }
    return out.join(', ');
  }

  /** Lines for the optional record page at the end of the signed copy. */
  function recordPageLines(record) {
    var when = new Date(record.signedAt);
    var lines = [
      { text: 'Signing record', size: 18, bold: true },
      { text: record.note, size: 9.5 },
      { gap: 10 },
      { text: 'Document', size: 10, bold: true }, { text: record.document.name, size: 10 },
      { text: record.document.pages + ' pages, ' + record.document.bytes + ' bytes before signing', size: 10 },
      { gap: 6 },
      { text: 'Fingerprint of the document before signing (SHA-256)', size: 10, bold: true },
      { text: record.document.sha256.slice(0, 32), size: 10, mono: true },
      { text: record.document.sha256.slice(32), size: 10, mono: true },
      { gap: 6 },
      { text: 'Signed by', size: 10, bold: true },
      { text: [record.signer || '(no name given)'].concat(record.alsoSignedBy || []).join(', '), size: 10, name: true },
      { text: 'Signed on', size: 10, bold: true },
      { text: isNaN(when) ? record.signedAt : record.signedAt.replace('T', ' at ').replace(/([+-]\d\d:\d\d)$/, ' (UTC$1)'), size: 10 },
      { gap: 6 },
      { text: 'What was added', size: 10, bold: true }
    ];
    describeMarks(record.marks.map(function (m) { return { kind: m.kind, page: m.page - 1 }; })).forEach(function (t) {
      lines.push({ text: t, size: 10 });
    });
    lines.push({ gap: 6 }, { text: 'How it was saved', size: 10, bold: true },
      { text: record.saveMode === 'append' ? 'Added to the end of the original file, which is kept byte for byte.'
        : record.saveMode === 'picture' ? 'Rebuilt from pictures of each page, because the original could not be edited.'
          : 'Rewritten as a new file.', size: 10 });
    return lines;
  }

  // ------------------------------------------------------------------
  // Writing the signed PDF with pdf-lib
  // ------------------------------------------------------------------

  /** Flatten form fields one at a time, so one odd field cannot stop the rest. */
  function flattenForm(PDFLib, doc, keep) {
    var report = { flattened: 0, removed: 0, kept: 0, failed: [] };
    var form;
    try { form = doc.getForm(); } catch (e) { report.failed.push('the form itself (' + e.message + ')'); return report; }
    var fields = form.getFields();
    if (!fields.length) return report;
    try { form.updateFieldAppearances(); } catch (e) { /* fields keep the look they had */ }
    fields.forEach(function (field) {
      var name = field.getName();
      if (keep && keep(form, field)) { report.kept++; return; }
      try {
        field.acroField.getWidgets().forEach(function (widget) {
          var page = form.findWidgetPage(widget);
          var ref;
          try { ref = form.findWidgetAppearanceRef(field, widget); } catch (e) { ref = null; }
          if (!ref) return;      // nothing visible to keep
          var key = page.node.newXObject('FlatWidget', ref);
          var r = widget.getRectangle();
          page.pushOperators(PDFLib.pushGraphicsState(), PDFLib.translate(r.x, r.y), PDFLib.drawObject(key), PDFLib.popGraphicsState());
        });
        form.removeField(field);
        report.flattened++;
      } catch (e) {
        try { form.removeField(field); report.removed++; } catch (e2) { report.failed.push(name); }
      }
    });
    return report;
  }

  /**
   * Draw pen segments as compact stroked paths: neighbouring segments of
   * the same width are joined into one path, which keeps a signature to a
   * few kilobytes.
   */
  function drawSegments(PDFLib, page, segs, g, rgb) {
    var ops = [PDFLib.pushGraphicsState(), PDFLib.setStrokingRgbColor(rgb[0], rgb[1], rgb[2]),
      PDFLib.setLineCap(PDFLib.LineCapStyle.Round), PDFLib.setLineJoin(PDFLib.LineJoinStyle.Round)];
    var cur = null;
    segs.forEach(function (sg) {
      var w = Math.max(0.1, Math.round(sg.w * 10) / 10);
      var a = displayToUser(sg.x1, sg.y1, g), b = displayToUser(sg.x2, sg.y2, g);
      var joined = cur && cur.w === w && Math.abs(cur.x - a[0]) < 0.02 && Math.abs(cur.y - a[1]) < 0.02;
      if (!joined) {
        if (cur) ops.push(PDFLib.stroke());
        ops.push(PDFLib.setLineWidth(w), PDFLib.moveTo(round(a[0], 2), round(a[1], 2)));
      }
      ops.push(PDFLib.lineTo(round(b[0], 2), round(b[1], 2)));
      cur = { w: w, x: b[0], y: b[1] };
    });
    if (cur) ops.push(PDFLib.stroke());
    ops.push(PDFLib.popGraphicsState());
    page.pushOperators.apply(page, ops);
  }

  /**
   * Draw every mark onto its page. helpers.imageFor(mark, art) must return a
   * Promise of PNG bytes for typed and photo artwork (and for text that
   * Helvetica cannot show, with art = {type: 'text', text}).
   */
  async function drawMarks(PDFLib, doc, geoms, marks, kit, when, helpers) {
    var pages = doc.getPages(), font = null, notes = [];
    var rgb = hexToRgb01(kit.ink), imgCache = {};
    for (var i = 0; i < marks.length; i++) {
      var m = marks[i], page = pages[m.page], g = geoms[m.page];
      if (!page || !g) { notes.push('A mark for page ' + (m.page + 1) + ' was skipped: the page does not exist.'); continue; }
      if (m.kind === 'signature' || m.kind === 'initials') {
        var person = personOf(kit, m.who), art = artOf(person, m.kind);
        if (!art) { notes.push('No ' + m.kind + (m.who ? ' for ' + person.name : '') + ' in the kit, so a mark on page ' + (m.page + 1) + ' was skipped.'); continue; }
        if (art.type === 'drawn') {
          drawSegments(PDFLib, page, fitStrokes(art.strokes, m, (art.width || 5)), g, rgb);
        } else {
          var key = (m.who || '') + ':' + m.kind + ':' + (art.png ? art.png.length : art.text + art.font) + ':' + kit.ink;
          if (!imgCache[key]) imgCache[key] = doc.embedPng(await helpers.imageFor(m, art, kit));
          var img = await imgCache[key];
          var fit = fitBox(img.width / img.height, m);
          page.drawImage(img, pdfLibPlacement(PDFLib, imagePlacement(fit, g)));
        }
      } else if (m.kind === 'tick') {
        drawSegments(PDFLib, page, tickSegments(m), g, rgb);
      } else if (m.kind === 'date' && m.parts && !m.text) {
        if (!font) font = await doc.embedFont(PDFLib.StandardFonts.Helvetica);
        datePieces(m, kit, when).forEach(function (pc) {
          var tpp = textPlacement(pc.x, pc.base, g);
          page.drawText(pc.text, { x: tpp.x, y: tpp.y, size: pc.size, font: font, color: PDFLib.rgb(rgb[0], rgb[1], rgb[2]), rotate: PDFLib.degrees(tpp.rotate) });
        });
      } else {
        var text = markText(m, kit, when);
        if (!text) continue;
        var size = m.size || fitTextSize(text, m);
        var base = m.y + m.h - Math.max(1.5, (m.h - size * 0.72) / 2) - size * 0.05;
        if (winAnsiOk(text)) {
          if (!font) font = await doc.embedFont(PDFLib.StandardFonts.Helvetica);
          var tp = textPlacement(m.x, base, g);
          page.drawText(text, { x: tp.x, y: tp.y, size: size, font: font, color: PDFLib.rgb(rgb[0], rgb[1], rgb[2]), rotate: PDFLib.degrees(tp.rotate) });
        } else {
          var png = await helpers.imageFor(m, { type: 'text', text: text, size: size }, kit);
          var timg = await doc.embedPng(png);
          var tbox = fitBox(timg.width / timg.height, { x: m.x, y: m.y, w: m.w, h: m.h }, 'left');
          page.drawImage(timg, pdfLibPlacement(PDFLib, imagePlacement(tbox, g)));
          notes.push('"' + text + '" on page ' + (m.page + 1) + ' has letters the standard PDF font lacks, so it was drawn as a picture.');
        }
      }
    }
    return notes;
  }

  function pdfLibPlacement(PDFLib, p) {
    return { x: p.x, y: p.y, width: p.width, height: p.height, rotate: PDFLib.degrees(p.rotate) };
  }

  /** A date split into day, month and year, each centred between a form's slashes. */
  function datePieces(m, kit, when) {
    var d = when || new Date(), dd = pad(d.getDate(), 2), mm = pad(d.getMonth() + 1, 2), yy = String(d.getFullYear());
    var order = kit.dateFormat === 'mm/dd/yyyy' ? [mm, dd, yy] : [dd, mm, yy];
    var parts = m.parts.slice(0, 3);
    if (parts.length === 2) order = [order[0] + '/' + order[1], yy];
    return parts.map(function (q, i) {
      var x1 = m.x + q[0] * m.w, x2 = m.x + q[1] * m.w, t = order[i] || '';
      if (i === parts.length - 1 && helveticaWidth(t, 9) > x2 - x1 + 4) t = t.slice(-2);
      var size = round(clamp(Math.min(m.h * 0.78, (x2 - x1) / Math.max(helveticaWidth(t, 1), 0.01)), 5, 12), 2);
      var tw = helveticaWidth(t, size);
      return { text: t, x: x1 + (x2 - x1 - tw) / 2, base: m.y + m.h - Math.max(1.5, (m.h - size * 0.72) / 2) - size * 0.05, size: size };
    });
  }

  function tickSegments(m) {
    var w = Math.max(0.8, m.h * 0.12);
    return [
      { x1: m.x + m.w * 0.12, y1: m.y + m.h * 0.55, x2: m.x + m.w * 0.4, y2: m.y + m.h * 0.85, w: w },
      { x1: m.x + m.w * 0.4, y1: m.y + m.h * 0.85, x2: m.x + m.w * 0.9, y2: m.y + m.h * 0.12, w: w }
    ];
  }

  /** The largest box of a given aspect ratio inside box, centred (or left-aligned). */
  function fitBox(aspect, box, align) {
    var w = box.w, h = w / aspect;
    if (h > box.h) { h = box.h; w = h * aspect; }
    var x = align === 'left' ? box.x : box.x + (box.w - w) / 2;
    return { x: x, y: box.y + (box.h - h) / 2, w: w, h: h };
  }

  async function addRecordPage(PDFLib, doc, record, helpers) {
    var page = doc.addPage([595.28, 841.89]);
    var font = await doc.embedFont(PDFLib.StandardFonts.Helvetica);
    var bold = await doc.embedFont(PDFLib.StandardFonts.HelveticaBold);
    var mono = await doc.embedFont(PDFLib.StandardFonts.Courier);
    var y = 780, x = 64;
    var lines = recordPageLines(record);
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i];
      if (ln.gap) { y -= ln.gap; continue; }
      var f = ln.bold ? bold : ln.mono ? mono : font;
      if (winAnsiOk(ln.text)) {
        page.drawText(ln.text, { x: x, y: y, size: ln.size, font: f, color: PDFLib.rgb(0.1, 0.1, 0.12), maxWidth: 470 });
      } else if (helpers && helpers.imageFor) {
        var png = await helpers.imageFor({ kind: 'text' }, { type: 'text', text: ln.text, size: ln.size, colour: '#1a1a1f' }, { ink: '#1a1a1f' });
        var img = await doc.embedPng(png);
        var hh = ln.size * 1.3, ww = hh * img.width / img.height;
        page.drawImage(img, { x: x, y: y - ln.size * 0.3, width: ww, height: hh });
      }
      y -= ln.size * 1.45;
    }
    return page;
  }

  /** Bytes of one pdf-lib object as written in a file. */
  function objectBytes(obj) {
    var size = obj.sizeInBytes(), buf = new Uint8Array(size);
    obj.copyBytesInto(buf, 0);
    return buf;
  }

  function fnv(bytes) {
    var h = 0x811c9dc5;
    for (var i = 0; i < bytes.length; i++) { h ^= bytes[i]; h = Math.imul(h, 0x01000193); }
    return (h >>> 0).toString(16) + ':' + bytes.length;
  }

  function snapshot(doc) {
    var map = new Map();
    doc.context.enumerateIndirectObjects().forEach(function (pair) {
      map.set(pair[0].objectNumber + ' ' + pair[0].generationNumber, fnv(objectBytes(pair[1])));
    });
    return map;
  }

  /**
   * Write only what changed, after the original bytes, as a PDF incremental
   * update. The original file stays inside the new one byte for byte.
   */
  function incrementalSave(PDFLib, doc, original, before, info) {
    var changed = [];
    doc.context.enumerateIndirectObjects().forEach(function (pair) {
      var key = pair[0].objectNumber + ' ' + pair[0].generationNumber;
      var bytes = objectBytes(pair[1]);
      if (before.get(key) !== fnv(bytes)) changed.push({ ref: pair[0], bytes: bytes });
    });
    changed.sort(function (a, b) { return a.ref.objectNumber - b.ref.objectNumber; });
    var parts = [original], offset = original.length;
    if (original[original.length - 1] !== 10) { parts.push(asciiBytes('\n')); offset++; }
    var entries = [];
    changed.forEach(function (c) {
      var head = asciiBytes(c.ref.objectNumber + ' ' + c.ref.generationNumber + ' obj\n');
      var tail = asciiBytes('\nendobj\n');
      entries.push({ num: c.ref.objectNumber, gen: c.ref.generationNumber, off: offset });
      parts.push(head, c.bytes, tail);
      offset += head.length + c.bytes.length + tail.length;
    });
    var t = doc.context.trailerInfo;
    var highest = 0;
    doc.context.enumerateIndirectObjects().forEach(function (pair) { highest = Math.max(highest, pair[0].objectNumber); });
    var size = Math.max(highest + 1, info.trailerSize || 0);
    var root = t.Root.toString(), infoRef = t.Info ? t.Info.toString() : null;
    var oldId = t.ID && t.ID.get ? t.ID.get(0).toString() : null;
    var newIdHex = sha256(concatBytes([asciiBytes(String(original.length)), asciiBytes(String(Date.now()))])).slice(0, 32);
    var idText = '[' + (oldId || '<' + newIdHex + '>') + ' <' + newIdHex + '>]';
    var xrefAt = offset;
    if (info.xrefKind === 'stream') {
      // The original ends with a cross-reference stream, so this update uses one too.
      var xnum = size;
      entries.push({ num: xnum, gen: 0, off: xrefAt });
      var runs = xrefRuns(entries), rows = [];
      runs.forEach(function (run) { run.items.forEach(function (e) {
        rows.push(1, e.off >>> 24 & 255, e.off >>> 16 & 255, e.off >>> 8 & 255, e.off & 255, e.gen >> 8 & 255, e.gen & 255);
      }); });
      var data = new Uint8Array(rows);
      var dict = '<< /Type /XRef /Size ' + (xnum + 1) + ' /W [1 4 2] /Index [' +
        runs.map(function (r) { return r.start + ' ' + r.items.length; }).join(' ') + '] /Root ' + root +
        (infoRef ? ' /Info ' + infoRef : '') + ' /ID ' + idText + ' /Prev ' + info.startxref + ' /Length ' + data.length + ' >>';
      parts.push(asciiBytes(xnum + ' 0 obj\n' + dict + '\nstream\n'), data,
        asciiBytes('\nendstream\nendobj\nstartxref\n' + xrefAt + '\n%%EOF\n'));
    } else {
      var lines = ['xref'];
      xrefRuns(entries).forEach(function (run) {
        lines.push(run.start + ' ' + run.items.length);
        run.items.forEach(function (e) { lines.push(pad(e.off, 10) + ' ' + pad(e.gen, 5) + ' n\r'); });
      });
      var trailer = 'trailer\n<< /Size ' + size + ' /Root ' + root + (infoRef ? ' /Info ' + infoRef : '') +
        ' /ID ' + idText + ' /Prev ' + info.startxref + ' >>\nstartxref\n' + xrefAt + '\n%%EOF\n';
      parts.push(asciiBytes(lines.join('\n') + '\n' + trailer));
    }
    return { bytes: concatBytes(parts), changedObjects: changed.length };
  }

  function xrefRuns(entries) {
    var sorted = entries.slice().sort(function (a, b) { return a.num - b.num; }), runs = [];
    sorted.forEach(function (e) {
      var last = runs[runs.length - 1];
      if (last && e.num === last.start + last.items.length) last.items.push(e);
      else runs.push({ start: e.num, items: [e] });
    });
    return runs;
  }

  function highestObjectNumber(bytes) {
    var s = latin1(bytes), re = /(?:^|[\r\n\s])(\d+)\s+\d+\s+obj\b/g, m, hi = 0;
    while ((m = re.exec(s))) hi = Math.max(hi, +m[1]);
    return hi;
  }

  function trailerSize(bytes) {
    var s = latin1(bytes, Math.max(0, bytes.length - 4096));
    var all = s.match(/\/Size\s+(\d+)/g);
    return all ? parseInt(/(\d+)/.exec(all[all.length - 1])[1], 10) : 0;
  }

  /**
   * Sign a PDF. plan = {doc: {name, sha256, size, pageCount}, geoms: [pageGeom],
   * marks, kit, when (Date), settings: {saveMode: 'append'|'rewrite',
   * flattenForms, recordPage, embedRecord}}
   * Returns {bytes, saveMode, notes, record, flatten, changedObjects}.
   */
  async function signPdf(PDFLib, bytes, plan, helpers) {
    var s = plan.settings || {}, notes = [];
    var meta = inspectPdfBytes(bytes);
    if (meta.encrypted) throw new Error('encrypted');
    var doc = await PDFLib.PDFDocument.load(bytes, { updateMetadata: false, throwOnInvalidObject: false });
    // pdf-lib does not count the original's object streams and index streams
    // as objects, so new objects could reuse their numbers. Start above them.
    doc.context.largestObjectNumber = Math.max(doc.context.largestObjectNumber, highestObjectNumber(bytes), trailerSize(bytes) - 1);
    var mode = s.saveMode === 'rewrite' ? 'rewrite' : 'append';
    if (mode === 'append' && (meta.xrefKind === 'unknown' || meta.problems.length || meta.startxref == null)) {
      mode = 'rewrite';
      notes.push('The original file\'s index is damaged, so the signed copy was written as a new, repaired file instead of being added to the end.');
    }
    var before = mode === 'append' ? snapshot(doc) : null;
    var flatten = null;
    if (s.flattenForms !== false && meta.signatures.length) {
      notes.push('Form fields were left as they are, because flattening them would remove the existing digital signature.');
    } else if (s.flattenForms !== false) {
      // Only the boxes that are filled in (by you now, or by someone before) are fixed in place;
      // empty ones are left working for whoever signs next.
      var pagesList = doc.getPages();
      flatten = flattenForm(PDFLib, doc, function (form, field) {
        var filled = false;
        try {
          if (field.getText) filled = !!String(field.getText() || '').trim();
          else if (field.isChecked) filled = field.isChecked();
          else if (field.getSelected) filled = [].concat(field.getSelected() || []).length > 0;
        } catch (e) { filled = false; }
        if (filled) return false;
        var marked = field.acroField.getWidgets().some(function (widget) {
          var pg = pagesList.indexOf(form.findWidgetPage(widget)), g = plan.geoms[pg];
          if (pg < 0 || !g) return false;
          var r = widget.getRectangle(), box = userRectToDisplay([r.x, r.y, r.x + r.width, r.y + r.height], g);
          return plan.marks.some(function (m) { return m.page === pg && overlap(m, box) > 0.25; });
        });
        return !marked;
      });
      if (flatten.failed.length) notes.push('Some form fields could not be flattened: ' + flatten.failed.join(', ') + '.');
    }
    var pageCount = doc.getPageCount();
    if (pageCount !== plan.geoms.length) notes.push('This file has ' + pageCount + ' pages, but ' + plan.geoms.length + ' were read for placing marks.');
    notes = notes.concat(await drawMarks(PDFLib, doc, plan.geoms, plan.marks, plan.kit, plan.when, helpers));
    var record = buildRecord(plan.doc, plan.marks, plan.kit, plan.when, mode, readRecord(bytes));
    if (s.embedRecord !== false) {
      doc.getInfoDict().set(PDFLib.PDFName.of('DottedLineRecord'), PDFLib.PDFHexString.fromText(JSON.stringify(record)));
      doc.setModificationDate(plan.when);
    }
    if (s.recordPage) await addRecordPage(PDFLib, doc, record, helpers);
    var out, changedObjects = null;
    if (mode === 'append') {
      await doc.flush();   // fonts and pictures are only written into the file here
      var res = incrementalSave(PDFLib, doc, bytes, before, { xrefKind: meta.xrefKind, startxref: meta.startxref, trailerSize: trailerSize(bytes) });
      out = res.bytes; changedObjects = res.changedObjects;
    } else {
      out = await doc.save({ useObjectStreams: false, updateFieldAppearances: false });
    }
    return { bytes: out, saveMode: mode, notes: notes, record: record, flatten: flatten, changedObjects: changedObjects };
  }

  /**
   * Build a signed copy from pictures of the pages, for files that cannot be
   * edited (password-protected or too damaged). pages: [{jpeg, W, H}].
   */
  async function signFromPictures(PDFLib, pages, plan, helpers) {
    var doc = await PDFLib.PDFDocument.create();
    var geoms = [];
    for (var i = 0; i < pages.length; i++) {
      var pg = pages[i], page = doc.addPage([pg.W, pg.H]);
      var img = await doc.embedJpg(pg.jpeg);
      page.drawImage(img, { x: 0, y: 0, width: pg.W, height: pg.H });
      geoms.push(pageGeom([0, 0, pg.W, pg.H], 0));
    }
    var notes = await drawMarks(PDFLib, doc, geoms, plan.marks, plan.kit, plan.when, helpers);
    var record = buildRecord(plan.doc, plan.marks, plan.kit, plan.when, 'picture');
    var s = plan.settings || {};
    if (s.embedRecord !== false) {
      doc.getInfoDict().set(PDFLib.PDFName.of('DottedLineRecord'), PDFLib.PDFHexString.fromText(JSON.stringify(record)));
    }
    doc.setTitle(plan.doc.name.replace(/\.pdf$/i, ''));
    doc.setProducer('Dotted line ' + VERSION + ' (pdf-lib)');
    doc.setCreationDate(plan.when); doc.setModificationDate(plan.when);
    if (s.recordPage) await addRecordPage(PDFLib, doc, record, helpers);
    var out = await doc.save({ useObjectStreams: false });
    return { bytes: out, saveMode: 'picture', notes: notes, record: record };
  }

  /** Read back a record written by signPdf from a PDF's raw bytes (no library needed). */
  function readRecord(bytes) {
    var s = latin1(bytes), m, last = null, re = /\/DottedLineRecord\s*<([0-9A-Fa-f\s]+)>/g;
    while ((m = re.exec(s))) last = m[1];
    if (!last) return null;
    var hex = last.replace(/\s+/g, ''), units = [];
    for (var i = 0; i + 1 < hex.length; i += 2) units.push(parseInt(hex.substr(i, 2), 16));
    var text = '';
    if (units[0] === 0xfe && units[1] === 0xff) {
      for (var j = 2; j + 1 < units.length; j += 2) text += String.fromCharCode(units[j] << 8 | units[j + 1]);
    } else {
      text = String.fromCharCode.apply(null, units);
    }
    try { return JSON.parse(text); } catch (e) { return null; }
  }

  /** The bytes of the file before its last n updates (n = 1 for the most recent). */
  function earlierRevision(bytes, keepRevisions) {
    var s = latin1(bytes), re = /%%EOF[\r\n]*/g, m, ends = [];
    while ((m = re.exec(s))) ends.push(m.index + m[0].length);
    if (keepRevisions < 1 || keepRevisions > ends.length) return null;
    return bytes.subarray(0, ends[keepRevisions - 1]);
  }

  // ------------------------------------------------------------------
  // Checking a copy that came back
  // ------------------------------------------------------------------

  /** Compare two same-sized RGBA pictures; returns a 0/1 mask of changed pixels. */
  function diffMask(a, b, w, h, tol) {
    tol = tol == null ? 48 : tol;
    var mask = new Uint8Array(w * h), changed = 0;
    for (var i = 0; i < w * h; i++) {
      var o = i * 4;
      var d = Math.abs(a[o] - b[o]) + Math.abs(a[o + 1] - b[o + 1]) + Math.abs(a[o + 2] - b[o + 2]);
      if (d > tol) { mask[i] = 1; changed++; }
    }
    return { mask: mask, changed: changed };
  }

  /** Group changed pixels into boxes (in pixels), joining near neighbours. */
  function changeRegions(mask, w, h, cell, minPixels) {
    cell = cell || 6; minPixels = minPixels || 6;
    var gw = Math.ceil(w / cell), gh = Math.ceil(h / cell), grid = new Uint16Array(gw * gh), x, y;
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) if (mask[y * w + x]) grid[Math.floor(y / cell) * gw + Math.floor(x / cell)]++;
    var seen = new Uint8Array(gw * gh), regions = [];
    for (var i = 0; i < gw * gh; i++) {
      if (!grid[i] || seen[i]) continue;
      var stack = [i], minX = gw, minY = gh, maxX = 0, maxY = 0, count = 0;
      seen[i] = 1;
      while (stack.length) {
        var p = stack.pop(), px = p % gw, py = (p - px) / gw;
        count += grid[p];
        minX = Math.min(minX, px); maxX = Math.max(maxX, px); minY = Math.min(minY, py); maxY = Math.max(maxY, py);
        for (var dy = -2; dy <= 2; dy++) for (var dx = -2; dx <= 2; dx++) {
          var qx = px + dx, qy = py + dy;
          if (qx < 0 || qy < 0 || qx >= gw || qy >= gh) continue;
          var q = qy * gw + qx;
          if (grid[q] && !seen[q]) { seen[q] = 1; stack.push(q); }
        }
      }
      if (count >= minPixels) regions.push({ x: minX * cell, y: minY * cell, w: Math.min(w, (maxX + 1) * cell) - minX * cell, h: Math.min(h, (maxY + 1) * cell) - minY * cell, pixels: count });
    }
    return regions.sort(function (a, b) { return a.y - b.y || a.x - b.x; });
  }

  /** Words with positions from text items {str, x, base, size, w}. */
  function wordsOf(items) {
    var words = [];
    textLines(items).forEach(function (line) {
      line.items.forEach(function (it) {
        var re = /\S+/g, m;
        while ((m = re.exec(it.str))) {
          var x1 = charX(it, m.index);
          words.push({ t: m[0], x: x1, y: line.base - line.size * 0.8, w: charX(it, m.index + m[0].length) - x1, h: line.size });
        }
      });
    });
    return words;
  }

  /**
   * Word-level differences between two lists of words (longest common
   * subsequence). Returns [{type: 'same'|'removed'|'added', a?, b?}].
   */
  function diffWords(a, b) {
    var n = a.length, m = b.length;
    // Trim the shared start and end first: most pages are mostly the same.
    var s = 0;
    while (s < n && s < m && a[s].t === b[s].t) s++;
    var e = 0;
    while (e < n - s && e < m - s && a[n - 1 - e].t === b[m - 1 - e].t) e++;
    var A = a.slice(s, n - e), B = b.slice(s, m - e), ops = [], i, j;
    for (i = 0; i < s; i++) ops.push({ type: 'same', a: a[i], b: b[i] });
    if (A.length * B.length > 4e6) {
      A.forEach(function (w) { ops.push({ type: 'removed', a: w }); });
      B.forEach(function (w) { ops.push({ type: 'added', b: w }); });
    } else {
      var L = [];
      for (i = 0; i <= A.length; i++) L.push(new Uint16Array(B.length + 1));
      for (i = A.length - 1; i >= 0; i--) for (j = B.length - 1; j >= 0; j--) {
        L[i][j] = A[i].t === B[j].t ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
      }
      i = 0; j = 0;
      while (i < A.length || j < B.length) {
        if (i < A.length && j < B.length && A[i].t === B[j].t) { ops.push({ type: 'same', a: A[i++], b: B[j++] }); }
        else if (j < B.length && (i === A.length || L[i][j + 1] >= L[i + 1][j])) ops.push({ type: 'added', b: B[j++] });
        else ops.push({ type: 'removed', a: A[i++] });
      }
    }
    for (i = n - e; i < n; i++) ops.push({ type: 'same', a: a[i], b: b[i - n + m] });
    return ops;
  }

  /**
   * Join neighbouring edits into readable changes ("\u00a3725" became
   * "\u00a3775"), each with a few unchanged words either side for context.
   */
  function groupChanges(ops) {
    var out = [], cur = null;
    ops.forEach(function (op, i) {
      if (op.type === 'same') { if (cur) { cur.end = i; out.push(cur); cur = null; } return; }
      if (!cur) cur = { removed: [], added: [], start: i };
      if (op.type === 'removed') cur.removed.push(op.a); else cur.added.push(op.b);
    });
    if (cur) { cur.end = ops.length; out.push(cur); }
    function words(from, to) {
      var w = [];
      for (var k = Math.max(0, from); k < Math.min(ops.length, to); k++) if (ops[k].type === 'same') w.push(ops[k].b.t);
      return w;
    }
    return out.map(function (c) {
      var words2 = c.added.length ? c.added : c.removed;
      var box = words2.reduce(function (acc, w) {
        return { x1: Math.min(acc.x1, w.x), y1: Math.min(acc.y1, w.y), x2: Math.max(acc.x2, w.x + w.w), y2: Math.max(acc.y2, w.y + w.h) };
      }, { x1: Infinity, y1: Infinity, x2: -Infinity, y2: -Infinity });
      return {
        type: c.removed.length && c.added.length ? 'changed' : c.added.length ? 'added' : 'removed',
        before: c.removed.map(function (w) { return w.t; }).join(' '),
        after: c.added.map(function (w) { return w.t; }).join(' '),
        lead: words(c.start - 4, c.start).slice(-4).join(' '),
        tail: words(c.end, c.end + 4).slice(0, 4).join(' '),
        box: { x: box.x1, y: box.y1, w: box.x2 - box.x1, h: box.y2 - box.y1 }
      };
    });
  }

  // ------------------------------------------------------------------
  // Pairing pages, and lining up a copy that was printed and scanned
  // ------------------------------------------------------------------

  /** The words of a page as a set-like list, for telling pages apart. */
  function pageWords(items) {
    var seen = {}, out = [];
    (items || []).forEach(function (it) {
      String(it.str).toLowerCase().split(/[^a-z0-9À-ɏ£$€]+/).forEach(function (w) {
        if (w.length > 1 && !seen[w]) { seen[w] = true; out.push(w); }
      });
    });
    return out;
  }

  function wordSimilarity(a, b) {
    if (!a.length || !b.length) return null;
    var setB = {}, common = 0;
    b.forEach(function (w) { setB[w] = true; });
    a.forEach(function (w) { if (setB[w]) common++; });
    return common / (a.length + b.length - common);
  }

  /**
   * Pair the pages of two copies by their wording, so a page added or taken
   * out in the middle does not throw off every page after it.
   * Returns [{a, b, sim}] where a or b is null for a page only one copy has.
   */
  function alignPages(wordsA, wordsB) {
    var n = wordsA.length, m = wordsB.length, i, j;
    var sim = [], score = [], move = [];
    for (i = 0; i < n; i++) { sim.push([]); for (j = 0; j < m; j++) {
      var s = wordSimilarity(wordsA[i], wordsB[j]);
      // Pages with no words (scans) pair up by position.
      sim[i].push(s == null ? (i === j || (n === m) ? 0.5 : 0.3) : s);
    } }
    for (i = 0; i <= n; i++) { score.push(new Float64Array(m + 1)); move.push(new Uint8Array(m + 1)); }
    for (i = 1; i <= n; i++) move[i][0] = 1;
    for (j = 1; j <= m; j++) move[0][j] = 2;
    for (i = 1; i <= n; i++) for (j = 1; j <= m; j++) {
      var best = score[i - 1][j], mv = 1;
      if (score[i][j - 1] > best) { best = score[i][j - 1]; mv = 2; }
      var sij = sim[i - 1][j - 1];
      if (sij >= 0.3 && score[i - 1][j - 1] + sij >= best) { best = score[i - 1][j - 1] + sij; mv = 3; }
      score[i][j] = best; move[i][j] = mv;
    }
    var out = [];
    i = n; j = m;
    while (i > 0 || j > 0) {
      var mvv = move[i][j];
      if (mvv === 3) { out.push({ a: i - 1, b: j - 1, sim: round(sim[i - 1][j - 1], 3) }); i--; j--; }
      else if (mvv === 1) { out.push({ a: i - 1, b: null, sim: 0 }); i--; }
      else { out.push({ a: null, b: j - 1, sim: 0 }); j--; }
    }
    return out.reverse();
  }

  /** Dark pixels of a greyscale picture (one byte per pixel). */
  function inkMask(grey, w, h, cut) {
    cut = cut || 128;
    var m = new Uint8Array(w * h);
    for (var i = 0; i < w * h; i++) if (grey[i] < cut) m[i] = 1;
    return m;
  }

  function inkPoints(mask, w, h, limit) {
    var total = 0, i;
    for (i = 0; i < mask.length; i++) total += mask[i];
    var step = Math.max(1, Math.floor(total / (limit || 40000))), pts = [], k = 0;
    for (i = 0; i < mask.length; i++) if (mask[i] && (k++ % step === 0)) pts.push(i % w, Math.floor(i / w));
    return pts;
  }

  /**
   * How far a scanned page is turned, in degrees: the angle at which its rows
   * of ink line up best (the rows' totals vary most when text lines are level).
   */
  function skewAngle(mask, w, h) {
    var pts = inkPoints(mask, w, h, 30000), best = 0, bestVar = -1;
    if (pts.length < 40) return 0;
    var cx = w / 2, cy = h / 2;
    for (var t = -30; t <= 30; t++) {
      var a = t / 10 * Math.PI / 180, sn = Math.sin(a), cs = Math.cos(a);
      var rows = new Float64Array(h + 2 * w), off = w;
      for (var i = 0; i < pts.length; i += 2) {
        var x = pts[i] - cx, y = pts[i + 1] - cy;
        var r = Math.round(x * sn + y * cs + cy) + off;
        if (r >= 0 && r < rows.length) rows[r]++;
      }
      var sum = 0, sq = 0;
      for (var k = 0; k < rows.length; k++) { sum += rows[k]; sq += rows[k] * rows[k]; }
      var v = sq / rows.length - Math.pow(sum / rows.length, 2);
      if (v > bestVar + 1e-9) { bestVar = v; best = t / 10; }
    }
    return best;
  }

  function levelPoints(mask, w, h, angle) {
    // Turning by the skew angle is what levels the rows in skewAngle.
    var pts = inkPoints(mask, w, h, 40000), out = [];
    var a = angle * Math.PI / 180, sn = Math.sin(a), cs = Math.cos(a), cx = w / 2, cy = h / 2;
    for (var i = 0; i < pts.length; i += 2) {
      var x = pts[i] - cx, y = pts[i + 1] - cy;
      out.push(x * cs - y * sn + cx, x * sn + y * cs + cy);
    }
    return out;
  }

  function profile(pts, axis, scale, n) {
    var p = new Float64Array(n);
    for (var i = axis; i < pts.length; i += 2) {
      var k = Math.round(pts[i] * scale);
      if (k >= 1 && k < n - 1) { p[k - 1] += 0.5; p[k] += 1; p[k + 1] += 0.5; }
    }
    return p;
  }

  /** The shift of b against a that lines up their ink best, and how well (0 to 1). */
  function bestShift(a, b, range) {
    var na = 0, nb = 0, i, best = -1, at = 0;
    for (i = 0; i < a.length; i++) na += a[i] * a[i];
    for (i = 0; i < b.length; i++) nb += b[i] * b[i];
    var norm = Math.sqrt(na * nb) || 1;
    for (var d = -range; d <= range; d++) {
      var sum = 0;
      for (i = Math.max(0, d); i < Math.min(a.length, b.length + d); i++) sum += a[i] * b[i - d];
      if (sum > best) { best = sum; at = d; }
    }
    return { shift: at, score: best / norm };
  }

  /**
   * Line up page B (a scan) with page A: B's turn, its size against A's and
   * its shift. Each page is first turned level; then the rows and columns of
   * ink are matched at sizes from 80% to 125%, which is not thrown by a
   * signature added at the edge. Returns a mapping from A's pixels to B's.
   */
  function alignScan(maskA, wA, hA, maskB, wB, hB) {
    var angA = skewAngle(maskA, wA, hA), angB = skewAngle(maskB, wB, hB);
    var pa = levelPoints(maskA, wA, hA, angA), pb = levelPoints(maskB, wB, hB, angB);
    if (pa.length < 80 || pb.length < 80) return null;
    var rowsA = profile(pa, 1, 1, hA), colsA = profile(pa, 0, 1, wA);
    var range = Math.round(Math.max(wA, hA) * 0.15), best = null;
    for (var k = 0; k <= 45; k++) {
      var sc = 0.8 + k * 0.01;
      var ry = bestShift(rowsA, profile(pb, 1, sc, hA), range), rx = bestShift(colsA, profile(pb, 0, sc, wA), range);
      var score = ry.score + rx.score;
      if (!best || score > best.score) best = { score: score, scale: sc, dx: rx.shift, dy: ry.shift };
    }
    var map = { angA: angA, angB: angB, scale: best.scale, dx: best.dx, dy: best.dy, wA: wA, hA: hA, wB: wB, hB: hB };
    // Fine-tune the shift by a pixel or two where the most ink overlaps.
    var top = -1, bdx = 0, bdy = 0, probe = inkPoints(maskA, wA, hA, 6000);
    for (var ox = -3; ox <= 3; ox++) for (var oy = -3; oy <= 3; oy++) {
      var t = { angA: angA, angB: angB, scale: best.scale, dx: map.dx + ox, dy: map.dy + oy, wA: wA, hA: hA, wB: wB, hB: hB }, hit = 0;
      for (var i = 0; i < probe.length; i += 2) {
        var b = mapAtoB(t, probe[i], probe[i + 1]);
        var bx = Math.round(b[0]), by = Math.round(b[1]);
        if (bx >= 0 && by >= 0 && bx < wB && by < hB && maskB[by * wB + bx]) hit++;
      }
      if (hit > top) { top = hit; bdx = ox; bdy = oy; }
    }
    map.dx += bdx; map.dy += bdy;
    map.overlap = round(top / Math.max(1, probe.length / 2), 3);
    return map;
  }

  /** Where pixel (x, y) of page A falls on page B, given an alignment. */
  function mapAtoB(t, x, y) {
    // A pixel to A levelled.
    var a = t.angA * Math.PI / 180, cxA = t.wA / 2, cyA = t.hA / 2;
    var ux = (x - cxA) * Math.cos(a) - (y - cyA) * Math.sin(a) + cxA, uy = (x - cxA) * Math.sin(a) + (y - cyA) * Math.cos(a) + cyA;
    // Levelled A to levelled B.
    var vx = (ux - t.dx) / t.scale, vy = (uy - t.dy) / t.scale;
    // Levelled B back to B's own (turned) pixels.
    var b = -t.angB * Math.PI / 180, cxB = t.wB / 2, cyB = t.hB / 2;
    return [(vx - cxB) * Math.cos(b) - (vy - cyB) * Math.sin(b) + cxB, (vx - cxB) * Math.sin(b) + (vy - cyB) * Math.cos(b) + cyB];
  }

  function grow(mask, w, h, r) {
    var tmp = new Uint8Array(w * h), out = new Uint8Array(w * h), x, y, k;
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) {
      if (!mask[y * w + x]) continue;
      for (k = Math.max(0, x - r); k <= Math.min(w - 1, x + r); k++) tmp[y * w + k] = 1;
    }
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) {
      if (!tmp[y * w + x]) continue;
      for (k = Math.max(0, y - r); k <= Math.min(h - 1, y + r); k++) out[k * w + x] = 1;
    }
    return out;
  }

  /**
   * Compare a scanned copy (B) with the original (A) ink for ink, once lined
   * up: what B adds and what of A is missing from B, as boxes in A's pixels.
   */
  function scanDifferences(maskA, wA, hA, maskB, wB, hB, t, opts) {
    opts = opts || {};
    var r = opts.grow == null ? 2 : opts.grow, warped = new Uint8Array(wA * hA);
    for (var y = 0; y < hA; y++) for (var x = 0; x < wA; x++) {
      var b = mapAtoB(t, x, y), bx = Math.round(b[0]), by = Math.round(b[1]);
      if (bx >= 0 && by >= 0 && bx < wB && by < hB && maskB[by * wB + bx]) warped[y * wA + x] = 1;
    }
    var nearA = grow(maskA, wA, hA, r), nearB = grow(warped, wA, hA, r);
    var added = new Uint8Array(wA * hA), missing = new Uint8Array(wA * hA);
    for (var i = 0; i < wA * hA; i++) {
      if (warped[i] && !nearA[i]) added[i] = 1;
      if (maskA[i] && !nearB[i]) missing[i] = 1;
    }
    var min = opts.minPixels || 30;
    return {
      added: changeRegions(added, wA, hA, 6, min),
      missing: changeRegions(missing, wA, hA, 6, min)
    };
  }

  /** Is a box inside (or mostly over) one of the signing places? */
  function inSpots(box, spots, slack) {
    slack = slack == null ? 6 : slack;
    var area = Math.max(1e-6, box.w * box.h);
    return spots.some(function (s) {
      var gx = s.x - slack, gy = s.y - slack * 2, gw = s.w + slack * 2, gh = s.h + slack * 3;
      var w = Math.min(box.x + box.w, gx + gw) - Math.max(box.x, gx);
      var h = Math.min(box.y + box.h, gy + gh) - Math.max(box.y, gy);
      // Most of the change must lie inside the place: a big change that merely covers it does not count.
      return w > 0 && h > 0 && w * h / area > 0.5;
    });
  }

  /**
   * Put together the verdict for a returned copy.
   * pages: [{index, textChanges: [...], regions: [{x, y, w, h} in points], spots}]
   */
  function checkVerdict(input) {
    var out = { level: 'ok', headline: '', points: [], filled: 0, flagged: [] };
    if (input.different) {
      out.level = 'alert';
      out.headline = 'These look like two different documents: most of the wording does not match.';
      out.points.push('Check you picked the right files. Only ' + Math.round(input.different * 100) + '% of the words line up.');
      return out;
    }
    if (input.pagesA !== input.pagesB) {
      out.level = 'alert';
      out.points.push('The copy has ' + input.pagesB + ' pages; the original has ' + input.pagesA + '.' +
        (input.extraPages || input.missingPages ? ' Pages were paired up by their wording before comparing.' : ''));
    }
    (input.extraPages || []).forEach(function (n) { out.flagged.push({ page: n, kind: 'new-page' }); });
    (input.missingPages || []).forEach(function (n) { out.flagged.push({ page: n, kind: 'lost-page' }); });
    input.pages.forEach(function (p) {
      (p.missing || []).forEach(function (r) { out.flagged.push({ page: p.index, kind: 'missing', region: r }); });
      p.textChanges.forEach(function (c) {
        var expected = c.type === 'added' && inSpots(c.box, p.spots);
        if (expected) { out.filled++; return; }
        out.flagged.push({ page: p.index, kind: 'text', change: c });
      });
      p.regions.forEach(function (r) {
        if (inSpots(r, p.spots)) { out.filled++; return; }
        var explained = p.textChanges.some(function (c) { return overlap(c.box, r) > 0.2; });
        // On a scan, new ink outside the places may be changed wording, so it counts for more.
        if (!explained) out.flagged.push({ page: p.index, kind: p.scan ? 'added-ink' : 'drawing', region: r });
      });
    });
    var textFlags = out.flagged.filter(function (f) { return f.kind === 'text'; });
    var drawFlags = out.flagged.filter(function (f) { return f.kind === 'drawing'; });
    var pageFlags = out.flagged.filter(function (f) { return f.kind === 'new-page' || f.kind === 'lost-page'; });
    var missFlags = out.flagged.filter(function (f) { return f.kind === 'missing'; });
    var inkFlags = out.flagged.filter(function (f) { return f.kind === 'added-ink'; });
    if (textFlags.length || pageFlags.length || missFlags.length || inkFlags.length) out.level = 'alert';
    else if (drawFlags.length && out.level === 'ok') out.level = 'look';
    if (input.prefix) out.points.push('Your original is inside this copy byte for byte; the copy adds ' + input.prefix.updates + ' update' + (input.prefix.updates === 1 ? '' : 's') + ' on top.');
    if (out.level === 'alert' && textFlags.length) {
      var f = textFlags[0], c = f.change;
      out.headline = c.type === 'changed' ? 'Page ' + (f.page + 1) + ' says \u201c' + clip(c.after) + '\u201d where your original said \u201c' + clip(c.before) + '\u201d.'
        : c.type === 'added' ? 'Words were added on page ' + (f.page + 1) + ': \u201c' + clip(c.after) + '\u201d.'
          : 'Words were removed on page ' + (f.page + 1) + ': \u201c' + clip(c.before) + '\u201d.';
      if (textFlags.length > 1) out.headline += ' There ' + (textFlags.length === 2 ? 'is 1 more change' : 'are ' + (textFlags.length - 1) + ' more changes') + ' to the wording.';
    } else if (pageFlags.length) {
      var pf = pageFlags[0];
      out.headline = pf.kind === 'new-page' ? 'Page ' + (pf.page + 1) + ' of the copy is not in your original.' : 'Page ' + (pf.page + 1) + ' of your original is missing from the copy.';
      if (pageFlags.length > 1) out.headline += ' ' + (pageFlags.length - 1) + ' more page' + (pageFlags.length === 2 ? '' : 's') + ' differ too.';
    } else if (missFlags.length || inkFlags.length) {
      var both = missFlags.concat(inkFlags);
      out.headline = (missFlags.length ? 'Part of your original is missing from' : 'Something was added outside the signing places on') + ' ' +
        pagesText(unique(both.map(function (f3) { return f3.page + 1; }))) + ' of the scanned copy. Read the marked ' + (both.length === 1 ? 'area' : 'areas') +
        ': on a scan, changed wording shows up this way.';
    } else if (missFlags.length) {
      out.headline = 'Part of ' + pagesText(unique(missFlags.map(function (f2) { return f2.page + 1; }))) + ' of your original is missing from the copy. Look closely at the marked ' + (missFlags.length === 1 ? 'area' : 'areas') + '.';
    } else if (out.level === 'alert') {
      out.headline = 'The number of pages has changed.';
    } else if (out.level === 'look') {
      out.headline = 'The wording is the same, but something was drawn outside the signing places on ' +
        pagesText(unique(drawFlags.map(function (f2) { return f2.page + 1; }))) + '.';
    } else {
      out.headline = out.filled ? 'Only the signing places changed: the wording matches your original.' : 'This copy matches your original, and nothing has been filled in yet.';
    }
    return out;
  }

  function clip(t) { return t.length > 60 ? t.slice(0, 57).replace(/\s+\S*$/, '') + '...' : t; }

  /** Share of words two pages have in common (0 to 1), from a word diff. */
  function sameShare(ops) {
    var same = 0, a = 0, b = 0;
    ops.forEach(function (o) { if (o.type === 'same') { same++; a++; b++; } else if (o.type === 'removed') a++; else b++; });
    return Math.max(a, b) ? same / Math.max(a, b) : 1;
  }

  function pagesText(nums) { return (nums.length === 1 ? 'page ' : 'pages ') + rangeText(nums.sort(function (a, b) { return a - b; })); }

  // ------------------------------------------------------------------
  // File names
  // ------------------------------------------------------------------

  function outputName(original, pattern, when) {
    // Signing a signed copy again (a countersignature) keeps its name rather than adding "-signed" twice.
    var base = String(original || 'document').replace(/\.pdf$/i, '').replace(/[-_ ]signed$/i, '');
    var date = when ? when.getFullYear() + '-' + pad(when.getMonth() + 1, 2) + '-' + pad(when.getDate(), 2) : '';
    var name = String(pattern || '{name}-signed').replace(/\{name\}/g, function () { return base; }).replace(/\{date\}/g, function () { return date; });
    name = name.replace(/[\\/:*?"<>|#&'\u0000-\u001f]+/g, '-').replace(/\s+/g, ' ').replace(/^[\s.-]+|[\s.]+$/g, '');
    return (name || 'signed') + '.pdf';
  }

  function humanBytes(n) {
    if (n < 1024) return n + ' bytes';
    if (n < 1024 * 1024) return round(n / 1024, n < 10240 ? 1 : 0) + ' KB';
    return round(n / 1048576, 1) + ' MB';
  }

  /** Plain words for what inspectPdfBytes found. */
  function describeIssues(meta, extra) {
    var out = [];
    extra = extra || {};
    if (!meta.isPdf) { out.push({ level: 'stop', text: 'This is not a PDF.' }); return out; }
    if (meta.encrypted) out.push({ level: 'warn', text: extra.needsPassword ? 'It is protected by a password; it opened with the one you gave.' : 'It is locked against changes (it has an owner password).' });
    if (meta.problems.indexOf('truncated') >= 0) out.push({ level: 'warn', text: 'It ends early, as if the download was cut off. What could be read has been repaired.' });
    else if (meta.problems.indexOf('bad-startxref') >= 0) out.push({ level: 'warn', text: 'Its index of contents is damaged. It was repaired while reading.' });
    meta.signatures.forEach(function (sg) {
      out.push({ level: 'warn', text: 'It already carries a certificate-based digital signature' + (sg.name ? ' from ' + sg.name : '') +
        (sg.date ? ' (' + sg.date.slice(0, 10) + ')' : '') + '. Adding anything will show as a change made after it was signed.' });
    });
    return out;
  }

  return {
    VERSION: VERSION, SIMPLE_NOTE: SIMPLE_NOTE, DATE_FORMATS: DATE_FORMATS, DEFAULT_SIZE: DEFAULT_SIZE,
    ORIENTATION_WORDS: ORIENTATION_WORDS,
    clamp: clamp, round: round, latin1: latin1, utf8Bytes: utf8Bytes, concatBytes: concatBytes,
    startsWithBytes: startsWithBytes, toBase64: toBase64, fromBase64: fromBase64,
    sha256: sha256, crc32: crc32, makeZip: makeZip,
    sniff: sniff, inspectPdfBytes: inspectPdfBytes, jpegOrientation: jpegOrientation, describeIssues: describeIssues,
    signedFieldNames: signedFieldNames, repairPdf: repairPdf,
    pageGeom: pageGeom, displayToUser: displayToUser, userToDisplay: userToDisplay, userRectToDisplay: userRectToDisplay,
    imagePlacement: imagePlacement, textPlacement: textPlacement,
    winAnsiOk: winAnsiOk, helveticaWidth: helveticaWidth, fitTextSize: fitTextSize,
    formatDate: formatDate, localISO: localISO,
    kindOfLabel: kindOfLabel, roleOfLabel: roleOfLabel, textLines: textLines, findSpots: findSpots, detectLines: detectLines,
    overlap: overlap, rolesIn: rolesIn, guessRole: guessRole,
    newMark: newMark, markText: markText, marksForSpots: marksForSpots, initialsEveryPage: initialsEveryPage, progress: progress,
    strokeSegments: strokeSegments, strokesBounds: strokesBounds, fitStrokes: fitStrokes, markAspect: markAspect, fitBox: fitBox,
    tickSegments: tickSegments,
    liftInk: liftInk, inkWarnings: inkWarnings,
    validateKit: validateKit, initialsOf: initialsOf, hexToRgb01: hexToRgb01, personOf: personOf, artOf: artOf, marksForPeople: marksForPeople,
    nameStem: nameStem, formFingerprint: formFingerprint, matchTemplate: matchTemplate, bestTemplate: bestTemplate,
    makeTemplate: makeTemplate, applyTemplate: applyTemplate, validMarks: validMarks,
    makeProject: makeProject, readProject: readProject,
    buildRecord: buildRecord, describeMarks: describeMarks, rangeText: rangeText, recordPageLines: recordPageLines,
    flattenForm: flattenForm, signPdf: signPdf, signFromPictures: signFromPictures, readRecord: readRecord,
    earlierRevision: earlierRevision, incrementalSave: incrementalSave,
    diffMask: diffMask, changeRegions: changeRegions, wordsOf: wordsOf, diffWords: diffWords, groupChanges: groupChanges,
    inSpots: inSpots, checkVerdict: checkVerdict, sameShare: sameShare, writtenIn: writtenIn, inkInSpot: inkInSpot,
    datePieces: datePieces, recordChain: recordChain, signersOf: signersOf, charX: charX,
    pageWords: pageWords, wordSimilarity: wordSimilarity, alignPages: alignPages,
    inkMask: inkMask, skewAngle: skewAngle, alignScan: alignScan, mapAtoB: mapAtoB, scanDifferences: scanDifferences,
    outputName: outputName, humanBytes: humanBytes
  };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = DL;
/* MODEL END */
