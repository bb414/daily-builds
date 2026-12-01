/* MODEL START */
/*
 * Ghost deck: the model. Everything that reads a deck, checks it and writes
 * the outputs lives in this block, so the same code runs in the browser and
 * in Node.js for the tests. The Python companion (companion/ghostdeck) mirrors
 * it and tests/test_parity.py proves the two agree.
 */
(function (root) {
  'use strict';

  var APP_ID = 'ghost-deck';
  var FILE_VERSION = 1;

  var DEFAULTS = {
    mode: 'live',          // 'live' (presented) or 'read' (sent round to read)
    minutes: 10,           // time slot for a presented deck
    wpm: 140,              // speaking rate for notes
    speakers: [],          // names, in speaking order
    appendixFrom: 'auto',  // 'auto', 'none' or a slide number
    includeHidden: false,
    brief: ''              // the case brief or the client's questions, pasted
  };

  // ------------------------------------------------------------------
  // Errors the interface can explain in plain words
  // ------------------------------------------------------------------
  function DeckError(code, message) {
    var e = new Error(message);
    e.code = code;
    e.deckError = true;
    return e;
  }

  // Lookup tables and maps have no prototype, so keys such as "constructor"
  // or "toString" are ordinary words rather than inherited functions.
  function dict() { return Object.create(null); }
  function own(obj, key) { return obj != null && Object.prototype.hasOwnProperty.call(obj, key); }

  // ------------------------------------------------------------------
  // Bytes and text
  // ------------------------------------------------------------------
  function toBytes(x) {
    if (x instanceof Uint8Array) return x;
    if (x instanceof ArrayBuffer) return new Uint8Array(x);
    if (x && ArrayBuffer.isView(x)) return new Uint8Array(x.buffer, x.byteOffset, x.byteLength);
    throw DeckError('bytes', 'Expected the bytes of a file.');
  }

  function decodeText(bytes) {
    var b = toBytes(bytes);
    if (b.length >= 2 && b[0] === 0xFF && b[1] === 0xFE) return new TextDecoder('utf-16le').decode(b.subarray(2));
    if (b.length >= 2 && b[0] === 0xFE && b[1] === 0xFF) return new TextDecoder('utf-16be').decode(b.subarray(2));
    if (b.length >= 3 && b[0] === 0xEF && b[1] === 0xBB && b[2] === 0xBF) b = b.subarray(3);
    try {
      return new TextDecoder('utf-8', { fatal: true }).decode(b);
    } catch (e) {
      // Excel's "CSV (Comma delimited)" on Windows writes Windows-1252.
      return new TextDecoder('windows-1252').decode(b);
    }
  }

  function encodeUtf8(str) {
    return new TextEncoder().encode(str);
  }

  function bytesToBase64(bytes) {
    var b = toBytes(bytes);
    var CH = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    var out = '';
    for (var i = 0; i < b.length; i += 3) {
      var n = (b[i] << 16) | ((i + 1 < b.length ? b[i + 1] : 0) << 8) | (i + 2 < b.length ? b[i + 2] : 0);
      out += CH[(n >> 18) & 63] + CH[(n >> 12) & 63] + (i + 1 < b.length ? CH[(n >> 6) & 63] : '=') + (i + 2 < b.length ? CH[n & 63] : '=');
    }
    return out;
  }

  function base64ToBytes(s) {
    var CH = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    var map = {};
    for (var k = 0; k < CH.length; k++) map[CH[k]] = k;
    var clean = String(s).replace(/[^A-Za-z0-9+/]/g, '');
    var out = new Uint8Array(Math.floor(clean.length * 3 / 4));
    var o = 0;
    for (var i = 0; i < clean.length; i += 4) {
      var a = map[clean[i]], b = map[clean[i + 1]];
      var c = i + 2 < clean.length ? map[clean[i + 2]] : 0;
      var d = i + 3 < clean.length ? map[clean[i + 3]] : 0;
      var n = (a << 18) | (b << 12) | (c << 6) | d;
      if (o < out.length) out[o++] = (n >> 16) & 255;
      if (i + 2 < clean.length && o < out.length) out[o++] = (n >> 8) & 255;
      if (i + 3 < clean.length && o < out.length) out[o++] = n & 255;
    }
    return out.subarray(0, o);
  }

  // What kind of file is this, from its first bytes?
  function sniff(bytes) {
    var b = toBytes(bytes);
    if (b.length === 0) return 'empty';
    if (b.length >= 4 && b[0] === 0x50 && b[1] === 0x4B && (b[2] === 3 || b[2] === 5) && (b[3] === 4 || b[3] === 6)) return 'zip';
    if (b.length >= 8 && b[0] === 0xD0 && b[1] === 0xCF && b[2] === 0x11 && b[3] === 0xE0) return 'ole';
    if (b.length >= 5 && b[0] === 0x25 && b[1] === 0x50 && b[2] === 0x44 && b[3] === 0x46) return 'pdf';
    if (b.length >= 5 && b[0] === 0x7B && b[1] === 0x5C && b[2] === 0x72 && b[3] === 0x74 && b[4] === 0x66) return 'rtf';
    var limit = Math.min(b.length, 2048), control = 0;
    for (var i = 0; i < limit; i++) {
      var c = b[i];
      if (c === 0 && !(i % 2 === 1 && (b[0] === 0xFF || b[0] === 0xFE))) control++;
    }
    return control > 0 ? 'binary' : 'text';
  }

  // ------------------------------------------------------------------
  // Inflate (RFC 1951), so .pptx files open with no outside library
  // ------------------------------------------------------------------
  var LBASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
  var LEXT = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
  var DBASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
  var DEXT = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
  var CLORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

  function huffman(lengths, n) {
    var count = new Uint16Array(16), offs = new Uint16Array(16), symbol = new Uint16Array(n);
    for (var i = 0; i < n; i++) count[lengths[i]]++;
    count[0] = 0;
    for (var j = 1; j < 16; j++) offs[j] = offs[j - 1] + count[j - 1];
    for (var k = 0; k < n; k++) if (lengths[k]) symbol[offs[lengths[k]]++] = k;
    return { count: count, symbol: symbol };
  }

  var FIXED = null;
  function fixedTables() {
    if (FIXED) return FIXED;
    var l = new Uint8Array(288);
    for (var i = 0; i < 144; i++) l[i] = 8;
    for (; i < 256; i++) l[i] = 9;
    for (; i < 280; i++) l[i] = 7;
    for (; i < 288; i++) l[i] = 8;
    var d = new Uint8Array(30);
    for (var j = 0; j < 30; j++) d[j] = 5;
    FIXED = { lit: huffman(l, 288), dist: huffman(d, 30) };
    return FIXED;
  }

  function inflateRaw(input, sizeHint) {
    var data = toBytes(input);
    var out = new Uint8Array(sizeHint > 0 ? sizeHint : Math.max(1024, data.length * 4));
    var op = 0, pos = 0, bitbuf = 0, bitcnt = 0;

    function need(n) {
      while (bitcnt < n) {
        if (pos >= data.length) throw DeckError('inflate', 'The compressed data ends too early.');
        bitbuf |= data[pos++] << bitcnt;
        bitcnt += 8;
      }
    }
    function bits(n) {
      need(n);
      var v = bitbuf & ((1 << n) - 1);
      bitbuf >>>= n;
      bitcnt -= n;
      return v;
    }
    function room(n) {
      if (op + n <= out.length) return;
      var len = out.length * 2;
      while (len < op + n) len *= 2;
      var grown = new Uint8Array(len);
      grown.set(out.subarray(0, op));
      out = grown;
    }
    function decode(h) {
      var code = 0, first = 0, index = 0;
      for (var len = 1; len < 16; len++) {
        code |= bits(1);
        var count = h.count[len];
        if (code - count < first) return h.symbol[index + (code - first)];
        index += count;
        first += count;
        first <<= 1;
        code <<= 1;
      }
      throw DeckError('inflate', 'The compressed data is damaged.');
    }
    function codes(lit, dist) {
      for (;;) {
        var sym = decode(lit);
        if (sym < 256) { room(1); out[op++] = sym; continue; }
        if (sym === 256) return;
        sym -= 257;
        if (sym >= 29) throw DeckError('inflate', 'The compressed data is damaged.');
        var len = LBASE[sym] + bits(LEXT[sym]);
        var ds = decode(dist);
        if (ds >= 30) throw DeckError('inflate', 'The compressed data is damaged.');
        var d = DBASE[ds] + bits(DEXT[ds]);
        if (d > op) throw DeckError('inflate', 'The compressed data is damaged.');
        room(len);
        for (var k = 0; k < len; k++) { out[op] = out[op - d]; op++; }
      }
    }

    var last = 0;
    do {
      last = bits(1);
      var type = bits(2);
      if (type === 0) {
        bitbuf = 0; bitcnt = 0;
        if (pos + 4 > data.length) throw DeckError('inflate', 'The compressed data ends too early.');
        var len = data[pos] | (data[pos + 1] << 8);
        var nlen = data[pos + 2] | (data[pos + 3] << 8);
        pos += 4;
        if (len !== (~nlen & 0xFFFF)) throw DeckError('inflate', 'The compressed data is damaged.');
        if (pos + len > data.length) throw DeckError('inflate', 'The compressed data ends too early.');
        room(len);
        out.set(data.subarray(pos, pos + len), op);
        op += len; pos += len;
      } else if (type === 1) {
        var f = fixedTables();
        codes(f.lit, f.dist);
      } else if (type === 2) {
        var nlit = bits(5) + 257, ndist = bits(5) + 1, ncode = bits(4) + 4;
        var lengths = new Uint8Array(320);
        for (var i = 0; i < ncode; i++) lengths[CLORDER[i]] = bits(3);
        var lencode = huffman(lengths, 19);
        var idx = 0;
        var all = new Uint8Array(nlit + ndist);
        while (idx < nlit + ndist) {
          var sym = decode(lencode);
          if (sym < 16) { all[idx++] = sym; continue; }
          var rep = 0, val = 0;
          if (sym === 16) {
            if (idx === 0) throw DeckError('inflate', 'The compressed data is damaged.');
            val = all[idx - 1]; rep = 3 + bits(2);
          } else if (sym === 17) rep = 3 + bits(3);
          else rep = 11 + bits(7);
          if (idx + rep > nlit + ndist) throw DeckError('inflate', 'The compressed data is damaged.');
          while (rep--) all[idx++] = val;
        }
        codes(huffman(all.subarray(0, nlit), nlit), huffman(all.subarray(nlit), ndist));
      } else {
        throw DeckError('inflate', 'The compressed data is damaged.');
      }
    } while (!last);
    return out.subarray(0, op);
  }

  // ------------------------------------------------------------------
  // Zip: read the central directory, and write a new zip that copies
  // untouched parts byte for byte
  // ------------------------------------------------------------------
  function u16(b, p) { return b[p] | (b[p + 1] << 8); }
  function u32(b, p) { return (b[p] | (b[p + 1] << 8) | (b[p + 2] << 16) | (b[p + 3] << 24)) >>> 0; }

  function readZip(bytes) {
    var b = toBytes(bytes);
    var eocd = -1;
    for (var i = b.length - 22; i >= Math.max(0, b.length - 22 - 65535); i--) {
      if (b[i] === 0x50 && b[i + 1] === 0x4B && b[i + 2] === 0x05 && b[i + 3] === 0x06) { eocd = i; break; }
    }
    if (eocd < 0) throw DeckError('zip', 'The file looks cut short: its table of contents is missing. Try downloading or exporting it again.');
    var count = u16(b, eocd + 10);
    var cdOff = u32(b, eocd + 16);
    if (count === 0xFFFF || cdOff === 0xFFFFFFFF) throw DeckError('zip64', 'This file is too large to open here (over 4 GB).');
    var entries = [], byName = dict(), p = cdOff;
    for (var k = 0; k < count; k++) {
      if (p + 46 > b.length || u32(b, p) !== 0x02014B50) throw DeckError('zip', 'The file is damaged: part of its table of contents is unreadable.');
      var flags = u16(b, p + 8), method = u16(b, p + 10);
      var nlen = u16(b, p + 28), elen = u16(b, p + 30), clen = u16(b, p + 32);
      var nameBytes = b.subarray(p + 46, p + 46 + nlen);
      var name = '';
      for (var c = 0; c < nameBytes.length; c++) name += String.fromCharCode(nameBytes[c]);
      if (flags & 0x800) { try { name = new TextDecoder('utf-8').decode(nameBytes); } catch (e) { /* keep latin-1 */ } }
      var entry = {
        name: name, flags: flags, method: method,
        crc: u32(b, p + 16), csize: u32(b, p + 20), usize: u32(b, p + 24),
        offset: u32(b, p + 42)
      };
      entries.push(entry);
      byName[name] = entry;
      p += 46 + nlen + elen + clen;
    }
    return { bytes: b, entries: entries, byName: byName };
  }

  function zipRaw(zip, entry) {
    var b = zip.bytes, p = entry.offset;
    if (p + 30 > b.length || u32(b, p) !== 0x04034B50) throw DeckError('zip', 'The file is damaged: ' + entry.name + ' cannot be found inside it.');
    var start = p + 30 + u16(b, p + 26) + u16(b, p + 28);
    if (start + entry.csize > b.length) throw DeckError('zip', 'The file looks cut short: ' + entry.name + ' is incomplete.');
    return b.subarray(start, start + entry.csize);
  }

  function zipData(zip, name) {
    var entry = zip.byName[name];
    if (!entry) return null;
    if (entry.flags & 1) throw DeckError('encrypted', 'This deck is password protected. Open it, remove the password (File, Info, Protect presentation) and save it again.');
    var raw = zipRaw(zip, entry);
    if (entry.method === 0) return raw;
    if (entry.method === 8) return inflateRaw(raw, entry.usize);
    throw DeckError('zip-method', entry.name + ' uses a compression method this tool cannot read.');
  }

  var CRC_TABLE = null;
  function crc32(bytes) {
    if (!CRC_TABLE) {
      CRC_TABLE = new Uint32Array(256);
      for (var n = 0; n < 256; n++) {
        var c = n;
        for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
        CRC_TABLE[n] = c >>> 0;
      }
    }
    var crc = 0xFFFFFFFF;
    for (var i = 0; i < bytes.length; i++) crc = CRC_TABLE[(crc ^ bytes[i]) & 255] ^ (crc >>> 8);
    return (crc ^ 0xFFFFFFFF) >>> 0;
  }

  // files: [{name, data}] for new or changed parts (stored), or
  // [{name, entry, zip}] to copy a part across still compressed.
  function writeZip(files) {
    var chunks = [], central = [], offset = 0;
    function w16(arr, v) { arr.push(v & 255, (v >>> 8) & 255); }
    function w32(arr, v) { arr.push(v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255); }
    files.forEach(function (f) {
      var nameBytes = encodeUtf8(f.name);
      var method, crc, csize, usize, payload;
      if (f.entry) {
        payload = zipRaw(f.zip, f.entry);
        method = f.entry.method; crc = f.entry.crc; csize = f.entry.csize; usize = f.entry.usize;
      } else {
        payload = toBytes(f.data);
        method = 0; crc = crc32(payload); csize = payload.length; usize = payload.length;
      }
      var flags = /[^\x00-\x7f]/.test(f.name) ? 0x800 : 0;
      var h = [];
      w32(h, 0x04034B50); w16(h, 20); w16(h, flags); w16(h, method); w16(h, 0); w16(h, 0x21);
      w32(h, crc); w32(h, csize); w32(h, usize); w16(h, nameBytes.length); w16(h, 0);
      chunks.push(new Uint8Array(h), nameBytes, payload);
      var c = [];
      w32(c, 0x02014B50); w16(c, 20); w16(c, 20); w16(c, flags); w16(c, method); w16(c, 0); w16(c, 0x21);
      w32(c, crc); w32(c, csize); w32(c, usize); w16(c, nameBytes.length); w16(c, 0); w16(c, 0);
      w16(c, 0); w16(c, 0); w32(c, 0); w32(c, offset);
      central.push(new Uint8Array(c), nameBytes);
      offset += h.length + nameBytes.length + payload.length;
    });
    var cdSize = 0;
    central.forEach(function (x) { cdSize += x.length; });
    var e = [];
    w32(e, 0x06054B50); w16(e, 0); w16(e, 0); w16(e, files.length); w16(e, files.length);
    w32(e, cdSize); w32(e, offset); w16(e, 0);
    var parts = chunks.concat(central, [new Uint8Array(e)]);
    var total = 0;
    parts.forEach(function (x) { total += x.length; });
    var out = new Uint8Array(total), o = 0;
    parts.forEach(function (x) { out.set(x, o); o += x.length; });
    return out;
  }

  // ------------------------------------------------------------------
  // A small XML reader that keeps each element's position in the source,
  // so a title can be rewritten in place without touching anything else
  // ------------------------------------------------------------------
  var ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
  function decodeEntities(s) {
    if (s.indexOf('&') < 0) return s;
    return s.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|[A-Za-z]+);/g, function (m, e) {
      if (e[0] === '#') {
        var cp = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
        return cp > 0 && cp <= 0x10FFFF ? String.fromCodePoint(cp) : m;
      }
      return Object.prototype.hasOwnProperty.call(ENTITIES, e) ? ENTITIES[e] : m;
    });
  }
  function escapeXml(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function parseXml(src) {
    var rootEl = { name: '#document', local: '#document', attrs: {}, children: [], parent: null, start: 0, openEnd: 0, closeStart: src.length, end: src.length };
    var cur = rootEl, i = 0, n = src.length;
    while (i < n) {
      var lt = src.indexOf('<', i);
      if (lt < 0) { cur.children.push({ text: decodeEntities(src.slice(i)) }); break; }
      if (lt > i) cur.children.push({ text: decodeEntities(src.slice(i, lt)) });
      var c1 = src.charCodeAt(lt + 1);
      var e;
      if (c1 === 33) {
        if (src.substr(lt, 4) === '<!--') { e = src.indexOf('-->', lt + 4); i = e < 0 ? n : e + 3; continue; }
        if (src.substr(lt, 9) === '<![CDATA[') {
          e = src.indexOf(']]>', lt + 9);
          cur.children.push({ text: src.slice(lt + 9, e < 0 ? n : e) });
          i = e < 0 ? n : e + 3; continue;
        }
        e = src.indexOf('>', lt); i = e < 0 ? n : e + 1; continue;
      }
      if (c1 === 63) { e = src.indexOf('?>', lt); i = e < 0 ? n : e + 2; continue; }
      if (c1 === 47) {
        var gt = src.indexOf('>', lt);
        var cname = src.slice(lt + 2, gt < 0 ? n : gt).trim();
        var node = cur;
        while (node !== rootEl && node.name !== cname) node = node.parent;
        if (node !== rootEl) {
          var x = cur;
          while (x !== node) { x.closeStart = lt; x.end = lt; x = x.parent; }
          node.closeStart = lt;
          node.end = gt < 0 ? n : gt + 1;
          cur = node.parent;
        }
        i = gt < 0 ? n : gt + 1;
        continue;
      }
      var j = lt + 1, q = 0;
      while (j < n) {
        var c = src.charCodeAt(j);
        if (q) { if (c === q) q = 0; } else if (c === 34 || c === 39) q = c; else if (c === 62) break;
        j++;
      }
      var selfClose = src.charCodeAt(j - 1) === 47;
      var body = src.slice(lt + 1, selfClose ? j - 1 : j);
      var sp = body.search(/\s/);
      var name = sp < 0 ? body : body.slice(0, sp);
      var attrs = dict();
      if (sp >= 0) {
        var re = /([^\s=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g, m;
        var rest = body.slice(sp);
        while ((m = re.exec(rest))) attrs[m[1]] = decodeEntities(m[2] !== undefined ? m[2] : m[3]);
      }
      var colon = name.indexOf(':');
      var el = {
        name: name, local: colon < 0 ? name : name.slice(colon + 1), attrs: attrs, children: [], parent: cur,
        start: lt, openEnd: j + 1, closeStart: selfClose ? j + 1 : -1, end: selfClose ? j + 1 : -1
      };
      cur.children.push(el);
      if (!selfClose) cur = el;
      i = j + 1;
    }
    var open = cur;
    while (open !== rootEl) { open.closeStart = n; open.end = n; open = open.parent; }
    return rootEl;
  }

  function isEl(x) { return x && x.local !== undefined; }
  function kids(el, local) {
    var out = [];
    if (!el) return out;
    for (var i = 0; i < el.children.length; i++) {
      var c = el.children[i];
      if (isEl(c) && (local === undefined || c.local === local)) out.push(c);
    }
    return out;
  }
  function kid(el, local) {
    if (!el) return null;
    for (var i = 0; i < el.children.length; i++) {
      var c = el.children[i];
      if (isEl(c) && c.local === local) return c;
    }
    return null;
  }
  function findAll(el, local, out) {
    out = out || [];
    if (!el) return out;
    for (var i = 0; i < el.children.length; i++) {
      var c = el.children[i];
      if (!isEl(c)) continue;
      if (c.local === local) out.push(c);
      findAll(c, local, out);
    }
    return out;
  }
  function findFirst(el, local) {
    if (!el) return null;
    for (var i = 0; i < el.children.length; i++) {
      var c = el.children[i];
      if (!isEl(c)) continue;
      if (c.local === local) return c;
      var d = findFirst(c, local);
      if (d) return d;
    }
    return null;
  }
  function textOf(el) {
    if (!el) return '';
    var s = '';
    for (var i = 0; i < el.children.length; i++) {
      var c = el.children[i];
      s += isEl(c) ? textOf(c) : c.text;
    }
    return s;
  }
  function firstElement(doc) { return kids(doc)[0] || null; }
  function attr(el, name) {
    if (!el) return undefined;
    if (el.attrs[name] !== undefined) return el.attrs[name];
    for (var k in el.attrs) {
      if (!Object.prototype.hasOwnProperty.call(el.attrs, k)) continue;
      var c = k.indexOf(':');
      if (c >= 0 && k.slice(c + 1) === name) return el.attrs[k];
    }
    return undefined;
  }

  // ------------------------------------------------------------------
  // Text clean-up shared by every reader
  // ------------------------------------------------------------------
  function norm(s) {
    return String(s == null ? '' : s)
      .replace(/[\u00a0\u2007\u202f\u2009\u200a\u2002\u2003\t\u000b\u000c]/g, ' ')
      .replace(/[\u200b\u200c\u200d\ufeff\u00ad]/g, '')
      .replace(/[\u2018\u2019\u201b\u2032]/g, "'")
      .replace(/[\u201c\u201d\u201f\u2033]/g, '"')
      .replace(/[\u2013\u2012\u2212]/g, '-')
      .replace(/\u2014|\u2015/g, ' - ')
      .replace(/\u2026/g, '...')
      .replace(/\u2022|\u25aa|\u25cf|\u2023|\u2043/g, '')
      .replace(/[ \r\n]+/g, ' ')
      .trim();
  }

  function relIdOf(el) {
    for (var k in el.attrs) {
      if (Object.prototype.hasOwnProperty.call(el.attrs, k) && /:id$/.test(k)) return el.attrs[k];
    }
    return undefined;
  }

  function dirOf(path) { var i = path.lastIndexOf('/'); return i < 0 ? '' : path.slice(0, i + 1); }
  function resolvePath(base, target) {
    if (target.charAt(0) === '/') return target.slice(1);
    var parts = (dirOf(base) + target).split('/'), out = [];
    for (var i = 0; i < parts.length; i++) {
      if (parts[i] === '..') out.pop();
      else if (parts[i] !== '.' && parts[i] !== '') out.push(parts[i]);
    }
    return out.join('/');
  }

  function xmlPart(zip, name) {
    var data = zipData(zip, name);
    if (!data) return null;
    var text = decodeText(data);
    return { src: text, doc: parseXml(text) };
  }

  function relsFor(zip, part) {
    var relPath = dirOf(part) + '_rels/' + part.slice(dirOf(part).length) + '.rels';
    var x = xmlPart(zip, relPath);
    var map = dict();
    if (!x) return map;
    findAll(x.doc, 'Relationship').forEach(function (r) {
      if (r.attrs.TargetMode === 'External') return;
      var type = (r.attrs.Type || '').split('/').pop();
      map[r.attrs.Id] = { type: type, target: resolvePath(part, r.attrs.Target || '') };
    });
    return map;
  }
  function relOfType(rels, type) {
    for (var k in rels) if (Object.prototype.hasOwnProperty.call(rels, k) && rels[k].type === type) return rels[k];
    return null;
  }

  // Paragraph text: runs, fields and line breaks, in document order
  function paragraphText(p) {
    var s = '';
    p.children.forEach(function (c) {
      if (!isEl(c)) return;
      if (c.local === 'r') s += textOf(kid(c, 't'));
      else if (c.local === 'br') s += ' ';
      else if (c.local === 'fld') {
        var t = (c.attrs.type || '').toLowerCase();
        if (t.indexOf('slidenum') !== 0 && t.indexOf('datetime') !== 0) s += textOf(kid(c, 't'));
      }
    });
    return norm(s);
  }
  function paragraphSize(p) {
    var r = kid(p, 'r');
    var rPr = r ? kid(r, 'rPr') : null;
    if (rPr && rPr.attrs.sz) return parseInt(rPr.attrs.sz, 10) || 0;
    var end = kid(p, 'endParaRPr');
    if (end && end.attrs.sz && !r) return parseInt(end.attrs.sz, 10) || 0;
    return 0;
  }
  function paragraphLevel(p) {
    var pPr = kid(p, 'pPr');
    var lvl = pPr && pPr.attrs.lvl ? parseInt(pPr.attrs.lvl, 10) : 0;
    return isNaN(lvl) ? 0 : Math.max(0, Math.min(8, lvl));
  }

  var SOURCE_RE = /^(sources?|data sources?|data|source data|based on|adapted from|note|notes|footnotes?)\s*[:\-]/i;
  var FOOT_RE = /^(\*+|\u2020|\u2021|\(\d+\)|\[\d+\])\s*\S/;
  function paraKind(text, kind) {
    if (SOURCE_RE.test(text)) return /^(note|notes|footnotes?)/i.test(text) ? 'note' : 'source';
    if (FOOT_RE.test(text)) return 'note';
    return kind;
  }

  // ------------------------------------------------------------------
  // .pptx reader (PowerPoint, Google Slides, Keynote and Canva exports)
  // ------------------------------------------------------------------
  function readPptx(bytes, fileName) {
    var kind = sniff(bytes);
    if (kind === 'empty') throw DeckError('empty', 'The file is empty.');
    if (kind === 'ole') throw DeckError('ole', 'This looks like an older .ppt file or a password-protected deck. Open it in PowerPoint and use Save As to save a .pptx with no password.');
    if (kind === 'pdf') throw DeckError('pdf', 'This is a PDF. PDFs keep the look of a deck but not which text is a title, so export the deck as .pptx (PowerPoint, Google Slides and Keynote can all do this), or paste the titles as an outline.');
    if (kind !== 'zip') throw DeckError('not-pptx', 'This file is not a .pptx deck. Load a .pptx, a ghost-deck CSV, or paste an outline.');
    var zip = readZip(bytes);
    if (!zip.byName['ppt/presentation.xml']) {
      if (zip.byName['content.xml'] && zip.byName['mimetype']) {
        var mime = decodeText(zipData(zip, 'mimetype')).trim();
        if (mime === 'application/vnd.oasis.opendocument.presentation') return readOdp(zip, fileName);
        throw DeckError('odf', 'This is an OpenDocument file but not a presentation. Load a deck (.pptx or .odp), a CSV or an outline.');
      }
      var keynote = zip.entries.some(function (e) { return e.name.indexOf('Index/') === 0 || e.name === 'index.apxl'; });
      if (keynote) throw DeckError('keynote', 'This is a Keynote file. In Keynote choose File, Export To, PowerPoint, and load the .pptx.');
      if (zip.byName['word/document.xml']) throw DeckError('docx', 'This is a Word document, not a deck. Paste its headings as an outline instead.');
      if (zip.byName['xl/workbook.xml']) throw DeckError('xlsx', 'This is a spreadsheet. Save it as CSV in the ghost-deck layout (download the template) and load that.');
      throw DeckError('not-pptx', 'This zip file does not contain a PowerPoint deck.');
    }
    var warnings = [];
    var presPart = 'ppt/presentation.xml';
    var pres = xmlPart(zip, presPart);
    var presEl = firstElement(pres.doc);
    var presRels = relsFor(zip, presPart);
    var sz = findFirst(presEl, 'sldSz');
    var width = sz ? parseInt(sz.attrs.cx, 10) || 12192000 : 12192000;
    var height = sz ? parseInt(sz.attrs.cy, 10) || 6858000 : 6858000;

    var sectionOf = dict();
    var sections = [];
    findAll(presEl, 'section').forEach(function (sec) {
      var nm = norm(sec.attrs.name || '');
      sections.push(nm);
      findAll(sec, 'sldId').forEach(function (s) { sectionOf[s.attrs.id] = nm; });
    });

    var title = '';
    var core = xmlPart(zip, 'docProps/core.xml');
    if (core) title = norm(textOf(findFirst(core.doc, 'title')));

    var list = kid(presEl, 'sldIdLst');
    var ids = kids(list, 'sldId');
    var slides = [];
    ids.forEach(function (s, i) {
      var rel = presRels[relIdOf(s)];
      var n = i + 1;
      if (!rel) { warnings.push({ slide: n, message: 'Slide ' + n + ' is listed but its file is missing, so it was skipped.' }); return; }
      var slide = readSlide(zip, rel.target, n, width, height, warnings);
      slide.section = sectionOf[s.attrs.id] || '';
      slides.push(slide);
    });
    if (!slides.length) throw DeckError('no-slides', 'The deck has no slides to read.');
    return {
      kind: 'pptx', name: fileName || 'deck.pptx', title: title, slides: slides,
      sectionSource: sections.length ? 'pptx' : 'none', warnings: warnings,
      size: { width: width, height: height }
    };
  }

  function newSlide(n) {
    return {
      n: n, hidden: false, layout: '', title: '', titleSource: 'none', ctrTitle: false,
      paras: [], tables: [], charts: [], notes: '', images: 0, smallText: 0, section: '', titleEdit: null
    };
  }

  function readSlide(zip, part, n, width, height, warnings) {
    var slide = newSlide(n);
    slide.part = part;
    var x;
    try { x = xmlPart(zip, part); } catch (e) { x = null; warnings.push({ slide: n, message: 'Slide ' + n + ' could not be read (' + e.message + ').' }); }
    if (!x) { slide.unreadable = true; return slide; }
    var sld = firstElement(x.doc);
    if (sld && (sld.attrs.show === '0' || sld.attrs.show === 'false')) slide.hidden = true;
    var rels = relsFor(zip, part);
    var lay = relOfType(rels, 'slideLayout');
    if (lay) {
      try {
        var lx = xmlPart(zip, lay.target);
        var csld = lx ? findFirst(lx.doc, 'cSld') : null;
        slide.layout = csld ? norm(csld.attrs.name || '') : '';
      } catch (e) { /* layout name is a hint only */ }
    }
    var notesRel = relOfType(rels, 'notesSlide');
    if (notesRel) {
      try { slide.notes = readNotes(zip, notesRel.target); } catch (e) { warnings.push({ slide: n, message: 'The speaker notes on slide ' + n + ' could not be read.' }); }
    }
    var shapes = [];
    var tree = findFirst(sld, 'spTree');
    walkShapes(tree, shapes, slide, zip, rels, part, warnings);

    var titleShape = null;
    shapes.forEach(function (sh) {
      if (!titleShape && (sh.ph === 'title' || sh.ph === 'ctrTitle')) titleShape = sh;
    });
    if (titleShape) {
      slide.ctrTitle = titleShape.ph === 'ctrTitle';
      slide.title = norm(titleShape.paras.map(function (p) { return p.text; }).join(' '));
      slide.titleSource = slide.title ? 'placeholder' : 'empty';
    } else {
      var cands = shapes.filter(function (sh) {
        if (sh.ph && sh.ph !== 'body' && sh.ph !== 'obj' && sh.ph !== 'other') return false;
        var words = countWords(sh.paras.map(function (p) { return p.text; }).join(' '));
        return words >= 1 && words <= 30;
      });
      var positioned = cands.filter(function (sh) { return sh.y !== null; });
      if (positioned.length) {
        var top = positioned.filter(function (sh) { return sh.y < height * 0.3; });
        top.sort(function (a, b) { return (b.size - a.size) || (a.y - b.y); });
        titleShape = top[0] || null;
      } else if (cands.length && countWords(cands[0].paras[0] ? cands[0].paras[0].text : '') <= 15) {
        titleShape = cands[0];
      }
      if (titleShape) {
        slide.title = norm(titleShape.paras.map(function (p) { return p.text; }).join(' '));
        slide.titleSource = 'guessed';
      }
    }
    if (titleShape && titleShape.txBody) {
      var ps = kids(titleShape.txBody, 'p');
      if (ps.length) {
        var firstR = findFirst(ps[0], 'r');
        var rPr = firstR ? kid(firstR, 'rPr') : null;
        var pPr = kid(ps[0], 'pPr');
        slide.titleEdit = {
          part: part, from: ps[0].start, to: ps[ps.length - 1].end,
          prefix: ps[0].name.indexOf(':') >= 0 ? ps[0].name.split(':')[0] : '',
          pPr: pPr ? x.src.slice(pPr.start, pPr.end) : '',
          rPr: rPr ? x.src.slice(rPr.start, rPr.end) : ''
        };
      }
    }
    shapes.forEach(function (sh) {
      if (sh === titleShape) return;
      var baseKind = sh.ph === 'subTitle' ? 'subtitle' : (sh.kind || 'body');
      sh.paras.forEach(function (p) {
        var k = paraKind(p.text, baseKind);
        slide.paras.push({ text: p.text, level: p.level, kind: k });
        if (k === 'body' && p.size > 0 && p.size < 1200) slide.smallText++;
      });
    });
    return slide;
  }

  var SKIP_PH = setOf('dt ftr sldNum hdr sldImg');

  function walkShapes(node, out, slide, zip, rels, part, warnings) {
    if (!node) return;
    node.children.forEach(function (c) {
      if (!isEl(c)) return;
      if (c.local === 'grpSp') { walkShapes(c, out, slide, zip, rels, part, warnings); return; }
      if (c.local === 'AlternateContent') {
        var pick = kid(c, 'Choice') || kid(c, 'Fallback');
        if (pick) walkShapes(pick, out, slide, zip, rels, part, warnings);
        return;
      }
      if (c.local === 'pic') { slide.images++; return; }
      if (c.local === 'sp') { readTextShape(c, out); return; }
      if (c.local === 'graphicFrame') { readFrame(c, out, slide, zip, rels, warnings); return; }
    });
  }

  function readTextShape(sp, out) {
    var nvPr = findFirst(kid(sp, 'nvSpPr'), 'nvPr');
    var ph = nvPr ? kid(nvPr, 'ph') : null;
    var phType = ph ? (ph.attrs.type || 'obj') : null;
    if (phType && SKIP_PH[phType]) return;
    var txBody = kid(sp, 'txBody');
    if (!txBody) return;
    var off = findFirst(kid(sp, 'spPr'), 'off');
    var paras = [];
    kids(txBody, 'p').forEach(function (p) {
      var t = paragraphText(p);
      if (t) paras.push({ text: t, level: paragraphLevel(p), size: paragraphSize(p) });
    });
    if (!paras.length && phType !== 'title' && phType !== 'ctrTitle') return;
    var size = 0;
    paras.forEach(function (p) { if (p.size > size) size = p.size; });
    out.push({
      ph: phType, paras: paras, txBody: txBody, size: size,
      y: off && off.attrs.y !== undefined ? parseInt(off.attrs.y, 10) : null
    });
  }

  function readFrame(frame, out, slide, zip, rels, warnings) {
    var gd = findFirst(frame, 'graphicData');
    if (!gd) return;
    var uri = gd.attrs.uri || '';
    if (/\/table$/.test(uri)) {
      var tbl = findFirst(gd, 'tbl');
      var rows = [];
      kids(tbl, 'tr').forEach(function (tr) {
        rows.push(kids(tr, 'tc').map(function (tc) {
          return norm(findAll(tc, 'p').map(paragraphText).join(' '));
        }));
      });
      if (rows.length) slide.tables.push({ rows: rows });
      return;
    }
    if (/\/chart$/.test(uri)) {
      var ch = findFirst(gd, 'chart');
      var rel = ch ? rels[relIdOf(ch)] : null;
      if (!rel) return;
      try {
        var chart = readChart(zip, rel.target);
        if (chart) slide.charts.push(chart);
      } catch (e) {
        warnings.push({ slide: slide.n, message: 'A chart on slide ' + slide.n + ' could not be read, so its numbers were not checked.' });
      }
      return;
    }
    if (/\/diagram$/.test(uri)) {
      var ids = findFirst(gd, 'relIds');
      var dmId = ids ? attr(ids, 'dm') : null;
      var drel = dmId ? rels[dmId] : null;
      if (!drel) return;
      try {
        var dx = xmlPart(zip, drel.target);
        var paras = [];
        findAll(dx.doc, 'pt').forEach(function (pt) {
          var type = pt.attrs.type || 'node';
          if (type !== 'node') return;
          var t = kid(pt, 't');
          kids(t, 'p').forEach(function (p) {
            var txt = paragraphText(p);
            if (txt) paras.push({ text: txt, level: 0, size: 0 });
          });
        });
        if (paras.length) out.push({ ph: null, kind: 'smartart', paras: paras, txBody: null, size: 0, y: null });
      } catch (e) {
        warnings.push({ slide: slide.n, message: 'A SmartArt graphic on slide ' + slide.n + ' could not be read.' });
      }
    }
  }

  function numFromString(s) {
    var t = String(s == null ? '' : s).trim();
    if (!/^-?\d+(\.\d+)?([eE][-+]?\d+)?$/.test(t)) return null;
    return Number(t);
  }

  function readChart(zip, part) {
    var x = xmlPart(zip, part);
    if (!x) return null;
    var plot = findFirst(x.doc, 'plotArea');
    if (!plot) return null;
    var typeEl = null;
    kids(plot).forEach(function (c) { if (!typeEl && /Chart$/.test(c.local)) typeEl = c; });
    if (!typeEl) return null;
    var chartEl = findFirst(x.doc, 'chart');
    var titleEl = chartEl ? kid(chartEl, 'title') : null;
    var title = titleEl ? norm(findAll(titleEl, 't').map(textOf).join(' ')) : '';
    var dir = kid(typeEl, 'barDir');
    function points(el) {
      if (!el) return [];
      var cache = findFirst(el, 'strCache') || findFirst(el, 'numCache') || findFirst(el, 'strLit') || findFirst(el, 'numLit');
      if (!cache) return [];
      var cnt = kid(cache, 'ptCount');
      var n = cnt ? parseInt(cnt.attrs.val, 10) || 0 : 0;
      var pts = kids(cache, 'pt');
      pts.forEach(function (p) { var idx = parseInt(p.attrs.idx, 10); if (idx + 1 > n) n = idx + 1; });
      var arr = [];
      for (var i = 0; i < n; i++) arr.push(null);
      pts.forEach(function (p) {
        var idx = parseInt(p.attrs.idx, 10);
        if (!isNaN(idx) && idx >= 0 && idx < n) arr[idx] = norm(textOf(kid(p, 'v')));
      });
      return arr;
    }
    var series = kids(typeEl, 'ser').map(function (ser) {
      var tx = kid(ser, 'tx');
      var name = '';
      if (tx) {
        var v = findFirst(tx, 'v');
        name = norm(v ? textOf(v) : textOf(tx));
      }
      var cats = points(kid(ser, 'cat') || kid(ser, 'xVal'));
      var vals = points(kid(ser, 'val') || kid(ser, 'yVal')).map(numFromString);
      return { name: name, cats: cats.map(function (c) { return c == null ? '' : c; }), vals: vals };
    });
    return { type: typeEl.local.replace(/Chart$/, '').replace(/3D$/, ''), dir: dir ? dir.attrs.val || '' : '', title: title, series: series };
  }

  function readNotes(zip, part) {
    var x = xmlPart(zip, part);
    if (!x) return '';
    var lines = [];
    findAll(x.doc, 'sp').forEach(function (sp) {
      var nvPr = findFirst(kid(sp, 'nvSpPr'), 'nvPr');
      var ph = nvPr ? kid(nvPr, 'ph') : null;
      var t = ph ? (ph.attrs.type || 'obj') : null;
      if (t !== 'body' && t !== 'obj') return;
      kids(kid(sp, 'txBody'), 'p').forEach(function (p) {
        var s = paragraphText(p);
        if (s) lines.push(s);
      });
    });
    return lines.join('\n');
  }

  // ------------------------------------------------------------------
  // .odp reader (LibreOffice Impress, and Google Slides' OpenDocument download)
  // ------------------------------------------------------------------
  function odfLengthCm(v) {
    var m = /^\s*(-?[\d.]+)\s*(cm|mm|in|pt|pc|px)?\s*$/.exec(String(v == null ? '' : v));
    if (!m) return null;
    var x = Number(m[1]);
    var per = { cm: 1, mm: 0.1, in: 2.54, pt: 2.54 / 72, pc: 2.54 / 6, px: 2.54 / 96 }[m[2] || 'cm'];
    return x * per;
  }

  // Text of a text:p or text:h, with spaces, tabs and line breaks
  function odfParaText(p) {
    var s = '';
    (function walk(el) {
      el.children.forEach(function (c) {
        if (!isEl(c)) { s += c.text; return; }
        if (c.local === 's') { var k = parseInt(c.attrs['text:c'], 10); s += new Array((isNaN(k) ? 1 : Math.max(1, Math.min(k, 50))) + 1).join(' '); return; }
        if (c.local === 'tab' || c.local === 'line-break') { s += ' '; return; }
        if (c.local === 'note' || c.local === 'page-number' || c.local === 'date' || c.local === 'time' || c.local === 'bookmark-ref') return;
        walk(c);
      });
    })(p);
    return norm(s);
  }

  // Paragraphs of a text box, with list depth as the bullet level
  function odfParas(box) {
    var out = [];
    (function walk(el, depth) {
      el.children.forEach(function (c) {
        if (!isEl(c)) return;
        if (c.local === 'p' || c.local === 'h') { var t = odfParaText(c); if (t) out.push({ text: t, level: Math.max(0, Math.min(8, depth)), size: 0 }); return; }
        if (c.local === 'list') { walk(c, depth + 1); return; }
        if (c.local === 'list-item' || c.local === 'list-header' || c.local === 'section') { walk(c, depth); return; }
      });
    })(box, -1);
    return out;
  }

  function odfChart(zip, href) {
    var dir = href.replace(/^\.\//, '').replace(/\/$/, '');
    var x = xmlPart(zip, dir + '/content.xml');
    if (!x) return null;
    var chart = findFirst(x.doc, 'chart');
    if (!chart || chart.name !== 'chart:chart') {
      chart = findAll(x.doc, 'chart').filter(function (c) { return c.name === 'chart:chart'; })[0] || null;
    }
    if (!chart) return null;
    var cls = String(chart.attrs['chart:class'] || '').replace(/^chart:/, '');
    var type = cls === 'circle' || cls === 'ring' ? 'pie' : cls === 'line' || cls === 'area' ? cls : cls === 'scatter' ? 'scatter' : 'bar';
    var titleEl = kid(chart, 'title');
    var table = findFirst(chart, 'table');
    var rows = [];
    findAll(table, 'table-row').forEach(function (tr) {
      var cells = [];
      kids(tr, 'table-cell').forEach(function (tc) {
        var rep = parseInt(tc.attrs['table:number-columns-repeated'], 10);
        var val = tc.attrs['office:value'] !== undefined ? numFromString(tc.attrs['office:value']) : null;
        var txt = norm(findAll(tc, 'p').map(odfParaText).join(' '));
        for (var r = 0; r < (isNaN(rep) ? 1 : Math.min(rep, 50)); r++) cells.push({ text: txt, value: val });
      });
      rows.push(cells);
    });
    if (rows.length < 2) return null;
    var head = rows[0], body = rows.slice(1);
    var series = [];
    for (var c = 1; c < head.length; c++) {
      series.push({
        name: head[c].text,
        cats: body.map(function (r) { return r[0] ? r[0].text : ''; }),
        vals: body.map(function (r) { return r[c] ? (r[c].value !== null ? r[c].value : numFromString(r[c].text)) : null; })
      });
    }
    return { type: type, dir: '', title: titleEl ? norm(findAll(titleEl, 'p').map(odfParaText).join(' ')) : '', series: series };
  }

  function readOdp(zip, fileName) {
    var warnings = [];
    var content = xmlPart(zip, 'content.xml');
    var hiddenStyle = dict();
    findAll(content.doc, 'style').forEach(function (st) {
      if (st.attrs['style:family'] !== 'drawing-page') return;
      var pr = kid(st, 'drawing-page-properties');
      if (pr && pr.attrs['presentation:visibility'] === 'hidden') hiddenStyle[st.attrs['style:name']] = true;
    });
    var pageH = 19.05;
    var stylesX = xmlPart(zip, 'styles.xml');
    var pl = stylesX ? findFirst(stylesX.doc, 'page-layout-properties') : null;
    if (pl && odfLengthCm(pl.attrs['fo:page-height'])) pageH = odfLengthCm(pl.attrs['fo:page-height']);
    var title = '';
    var meta = xmlPart(zip, 'meta.xml');
    if (meta) title = norm(textOf(findFirst(meta.doc, 'title')));
    var pres = findAll(content.doc, 'presentation').filter(function (e) { return e.name === 'office:presentation'; })[0];
    var pages = kids(pres, 'page');
    var slides = pages.map(function (pg, i) {
      var slide = newSlide(i + 1);
      slide.hidden = !!hiddenStyle[pg.attrs['draw:style-name']];
      slide.layout = norm(String(pg.attrs['draw:master-page-name'] || '').replace(/_20_/g, ' ').replace(/_([0-9a-f]{2})_/gi, function (m, hx) { return String.fromCharCode(parseInt(hx, 16)); }));
      var shapes = [];
      (function walk(el) {
        el.children.forEach(function (c) {
          if (!isEl(c)) return;
          if (c.local === 'notes') {
            slide.notes = findAll(c, 'frame').filter(function (f) { return f.attrs['presentation:class'] === 'notes'; })
              .map(function (f) { return odfParas(kid(f, 'text-box') || f).map(function (p) { return p.text; }).join('\n'); }).filter(Boolean).join('\n');
            return;
          }
          if (c.local === 'g') { walk(c); return; }
          var cls = c.attrs['presentation:class'] || null;
          if (cls === 'page-number' || cls === 'footer' || cls === 'date-time' || cls === 'header' || cls === 'page') return;
          var y = odfLengthCm(c.attrs['svg:y']);
          if (c.local === 'frame') {
            var obj = kid(c, 'object'), tbl = kid(c, 'table'), box = kid(c, 'text-box'), img = kid(c, 'image');
            if (obj) {
              try {
                var ch = odfChart(zip, obj.attrs['xlink:href'] || '');
                if (ch) slide.charts.push(ch);
              } catch (e) { warnings.push({ slide: slide.n, message: 'A chart on slide ' + slide.n + ' could not be read, so its numbers were not checked.' }); }
              return;
            }
            if (tbl) {
              var rows = kids(tbl, 'table-row').concat(findAll(kid(tbl, 'table-rows'), 'table-row')).map(function (tr) {
                return kids(tr, 'table-cell').map(function (tc) { return norm(findAll(tc, 'p').map(odfParaText).join(' ')); });
              });
              if (rows.length) slide.tables.push({ rows: rows });
              return;
            }
            if (box) { shapes.push({ cls: cls, paras: odfParas(box), y: y }); return; }
            if (img) { slide.images++; return; }
            return;
          }
          if (/^(custom-shape|rect|ellipse|polygon|path|text|caption)$/.test(c.local)) {
            var paras = odfParas(c);
            if (paras.length) shapes.push({ cls: cls, paras: paras, y: y });
          }
        });
      })(pg);
      var titleShape = null;
      shapes.forEach(function (sh) { if (!titleShape && sh.cls === 'title') titleShape = sh; });
      if (titleShape) {
        slide.title = norm(titleShape.paras.map(function (p) { return p.text; }).join(' '));
        slide.titleSource = slide.title ? 'placeholder' : 'empty';
      } else {
        var cands = shapes.filter(function (sh) {
          var w = countWords(sh.paras.map(function (p) { return p.text; }).join(' '));
          return (!sh.cls || sh.cls === 'outline' || sh.cls === 'text') && w >= 1 && w <= 30 && sh.y !== null && sh.y < pageH * 0.3;
        });
        cands.sort(function (a, b) { return a.y - b.y; });
        if (cands.length) { titleShape = cands[0]; slide.title = norm(titleShape.paras.map(function (p) { return p.text; }).join(' ')); slide.titleSource = 'guessed'; }
      }
      shapes.forEach(function (sh) {
        if (sh === titleShape) return;
        var base = sh.cls === 'subtitle' ? 'subtitle' : 'body';
        sh.paras.forEach(function (p) { slide.paras.push({ text: p.text, level: p.level, kind: paraKind(p.text, base) }); });
      });
      return slide;
    });
    if (!slides.length) throw DeckError('no-slides', 'The deck has no slides to read.');
    return { kind: 'odp', name: fileName || 'deck.odp', title: title, slides: slides, sectionSource: 'none', warnings: warnings, size: null };
  }

  // ------------------------------------------------------------------
  // Pasted outlines: Markdown, numbered lists, "Slide 3:" lines, --- breaks
  // ------------------------------------------------------------------
  function readOutline(text, name) {
    var raw = String(text == null ? '' : text).replace(/^\ufeff/, '').replace(/\r\n?/g, '\n');
    var lines = raw.split('\n');
    var warnings = [];
    if (!norm(raw)) throw DeckError('empty', 'There is no text to read. Paste your slide titles, one per line, or a Markdown outline.');
    var headLevels = dict();
    lines.forEach(function (l) {
      var m = /^\s{0,3}(#{1,6})\s+\S/.exec(l);
      if (m) headLevels[m[1].length] = (headLevels[m[1].length] || 0) + 1;
    });
    var levels = Object.keys(headLevels).map(Number).sort(function (a, b) { return a - b; });
    var slideLevel = 0, sectionLevel = 0, deckTitleLevel = 0;
    if (levels.length >= 2) {
      slideLevel = levels[1]; sectionLevel = levels[0];
      if (headLevels[levels[0]] === 1 && levels.length >= 3) { deckTitleLevel = levels[0]; sectionLevel = levels[1]; slideLevel = levels[2]; }
      else if (headLevels[levels[0]] === 1) { deckTitleLevel = levels[0]; sectionLevel = 0; }
    } else if (levels.length === 1) {
      slideLevel = levels[0];
    }
    var hasBreaks = lines.some(function (l) { return /^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(l); });
    var slides = [], cur = null, section = '', deckTitle = '', inNotes = false, sectionSeen = false;
    var bulletRe = /^(\s*)([-*+\u2022\u25aa\u25cf\u2013\u2023o]|\d+[.)]|[a-z][.)])\s+(.*)$/;
    var numberedTitle = /^\s*(?:slide\s*)?(\d+)\s*(?:[.):\-]|\s-)\s*(.+)$/i;
    function start(title) {
      cur = newSlide(slides.length + 1);
      cur.title = norm(title);
      cur.titleSource = cur.title ? 'outline' : 'empty';
      cur.section = section;
      slides.push(cur);
      inNotes = false;
    }
    var pendingBreak = true;
    lines.forEach(function (line, li) {
      var t = line.replace(/\s+$/, '');
      if (!norm(t)) { return; }
      if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(t)) { pendingBreak = true; cur = hasBreaks ? null : cur; return; }
      var h = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(t);
      if (h) {
        var lvl = h[1].length, txt = h[2].replace(/\s+#+\s*$/, '');
        if (deckTitleLevel && lvl === deckTitleLevel && !deckTitle) { deckTitle = norm(txt); return; }
        if (sectionLevel && lvl === sectionLevel) { section = norm(txt); sectionSeen = true; cur = null; return; }
        if (lvl === slideLevel || (!slideLevel)) { start(txt); pendingBreak = false; return; }
        if (cur) { cur.paras.push({ text: norm(txt), level: 0, kind: paraKind(norm(txt), 'body') }); }
        return;
      }
      var sec = /^\s*(?:section|part|chapter)\s*(?:\d+)?\s*[:\-]\s*(.+)$/i.exec(t);
      if (sec) { section = norm(sec[1]); sectionSeen = true; cur = null; return; }
      var nt = /^\s*(?:>\s*|(?:speaker\s+)?notes?\s*:\s*)(.*)$/i.exec(t);
      if (nt && cur && (/^\s*>/.test(t) || /notes?\s*:/i.test(t))) {
        cur.notes = cur.notes ? cur.notes + '\n' + norm(nt[1]) : norm(nt[1]);
        inNotes = /notes?\s*:/i.test(t);
        return;
      }
      if (/^\s*\|.*\|\s*$/.test(t) && cur) {
        if (/^\s*\|[\s:\-|]+\|\s*$/.test(t)) return;
        var cells = t.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(norm);
        if (!cur.tables.length || cur._tableEnded) { cur.tables.push({ rows: [] }); cur._tableEnded = false; }
        cur.tables[cur.tables.length - 1].rows.push(cells);
        return;
      }
      if (cur) cur._tableEnded = true;
      var b = bulletRe.exec(t);
      if (slideLevel || hasBreaks) {
        if (hasBreaks && pendingBreak && !slideLevel) { start(b ? b[3] : t); pendingBreak = false; return; }
        if (!cur) { start(b ? b[3] : t); pendingBreak = false; return; }
        if (inNotes && !b) { cur.notes += '\n' + norm(t); return; }
        var indent = b ? b[1].replace(/\t/g, '  ').length : 0;
        var txt2 = norm(b ? b[3] : t);
        cur.paras.push({ text: txt2, level: Math.min(8, Math.floor(indent / 2)), kind: paraKind(txt2, 'body') });
        return;
      }
      // No headings or breaks: each top-level line is a slide title, indented bullets are its body
      var indent2 = (/^(\s*)/.exec(t)[1] || '').replace(/\t/g, '  ').length;
      if (indent2 >= 2 && cur) {
        var bt = norm(b ? b[3] : t);
        cur.paras.push({ text: bt, level: Math.min(8, Math.floor(indent2 / 2) - 1), kind: paraKind(bt, 'body') });
        return;
      }
      var nm = numberedTitle.exec(t);
      if (nm) { start(nm[2]); return; }
      if (b && cur && /^\s*[-*+\u2022]/.test(t)) {
        var bt2 = norm(b[3]);
        cur.paras.push({ text: bt2, level: 0, kind: paraKind(bt2, 'body') });
        return;
      }
      start(b ? b[3] : t);
    });
    slides.forEach(function (s) { delete s._tableEnded; });
    slides = slides.filter(function (s) { return s.title || s.paras.length || s.notes; });
    slides.forEach(function (s, i) { s.n = i + 1; });
    if (!slides.length) throw DeckError('empty', 'No slide titles were found. Put each title on its own line, or use # headings.');
    return {
      kind: 'outline', name: name || 'outline.md', title: deckTitle, slides: slides,
      sectionSource: sectionSeen ? 'headings' : 'none', warnings: warnings, size: null
    };
  }

  // ------------------------------------------------------------------
  // CSV: a ghost deck kept in a spreadsheet, in any column order
  // ------------------------------------------------------------------
  function parseCsv(text) {
    var src = String(text == null ? '' : text).replace(/^\ufeff/, '');
    var firstLine = src.split(/\r?\n/)[0] || '';
    var counts = { ',': 0, ';': 0, '\t': 0 };
    var q = false;
    for (var i = 0; i < firstLine.length; i++) {
      var ch = firstLine[i];
      if (ch === '"') q = !q;
      else if (!q && counts[ch] !== undefined) counts[ch]++;
    }
    var delim = ',';
    if (counts['\t'] > counts[delim]) delim = '\t';
    if (counts[';'] > counts[delim]) delim = ';';
    var rows = [], row = [], field = '', inQ = false, j = 0, n = src.length;
    while (j < n) {
      var c = src[j];
      if (inQ) {
        if (c === '"') {
          if (src[j + 1] === '"') { field += '"'; j += 2; continue; }
          inQ = false; j++; continue;
        }
        field += c; j++; continue;
      }
      if (c === '"' && field.replace(/\s/g, '') === '') { inQ = true; field = ''; j++; continue; }
      if (c === delim) { row.push(field); field = ''; j++; continue; }
      if (c === '\r') { j++; continue; }
      if (c === '\n') { row.push(field); rows.push(row); row = []; field = ''; j++; continue; }
      field += c; j++;
    }
    if (field !== '' || row.length) { row.push(field); rows.push(row); }
    return { rows: rows, delimiter: delim, unclosedQuote: inQ };
  }

  var CSV_COLUMNS = {
    n: /^(slide|slide ?(no|number|#)|no\.?|number|#|order|page)$/,
    section: /^(section|part|chapter|act|module|block)$/,
    title: /^((action |slide |headline )?titles?|headlines?|heading|so what|key message|message|takeaway)$/,
    body: /^(body|content|contents|text|bullets?|bullet points|points?|key points|main points|details?|supporting points?|evidence|description)$/,
    notes: /^((speaker |presenter )?notes?|script|talk track|talking points|voiceover)$/,
    source: /^(sources?|data sources?|reference|references)$/,
    speaker: /^(speakers?|speaker\(s\)|presenters?|presenter\(s\)|presented by)$/,
    chart: /^(chart|visual|exhibit|graphic)$/
  };

  function readGhostCsv(text, name) {
    var parsed = parseCsv(text);
    // Keep each record's spreadsheet row number (blank rows count) for the warnings
    var rows = [], rowNumbers = [];
    parsed.rows.forEach(function (r, i) {
      if (r.some(function (c) { return norm(c) !== ''; })) { rows.push(r); rowNumbers.push(i + 1); }
    });
    if (!rows.length) throw DeckError('empty', 'The CSV file is empty.');
    var warnings = [];
    if (parsed.unclosedQuote) warnings.push({ slide: null, message: 'A quoted cell is never closed, so the last rows may have run together. Check the file in a spreadsheet.' });
    var head = rows[0].map(function (h) { return norm(h).toLowerCase().replace(/[_:]+/g, ' ').replace(/[.]+$/, '').replace(/\s+/g, ' ').trim(); });
    var col = {};
    head.forEach(function (h, i) {
      Object.keys(CSV_COLUMNS).forEach(function (k) {
        if (col[k] === undefined && CSV_COLUMNS[k].test(h)) col[k] = i;
      });
    });
    var mapped = Object.keys(col).length;
    if (col.title === undefined) {
      // No header row: assume Slide, Section, Title, Body like the template, or one title per row
      if (mapped === 0) {
        col = rows[0].length >= 3 ? { n: 0, section: 1, title: 2, body: 3, notes: 4 } : { title: rows[0].length - 1 };
        if (rows[0].length >= 3 && numFromString(rows[0][0]) === null) col = { title: 0, body: 1, notes: 2 };
        warnings.push({ slide: null, message: 'No header row was found, so the columns were read as ' + (col.n !== undefined ? 'Slide, Section, Title, Body, Notes' : col.body !== undefined ? 'Title, Body, Notes' : 'one title per row') + '.' });
      } else {
        throw DeckError('csv-no-title', 'The CSV has no Title column. Name one column "Title" (the template shows the layout).');
      }
    } else {
      rows = rows.slice(1);
      rowNumbers = rowNumbers.slice(1);
      var ignored = head.filter(function (h, i) {
        if (!h) return false;
        for (var k in col) if (col[k] === i) return false;
        return true;
      });
      if (ignored.length) warnings.push({ slide: null, message: 'Columns not used: ' + ignored.join(', ') + '. Columns are read when named Slide, Section, Title, Body, Notes, Source, Speaker or Chart.' });
    }
    function cell(r, k) { return col[k] === undefined ? '' : (r[col[k]] === undefined ? '' : r[col[k]]); }
    var items = [];
    rows.forEach(function (r, i) {
      var t = norm(cell(r, 'title'));
      var body = String(cell(r, 'body'));
      if (!t && !norm(body)) {
        warnings.push({ slide: null, message: 'Row ' + rowNumbers[i] + ' has no title or body, so it was skipped.' });
        return;
      }
      var num = numFromString(norm(cell(r, 'n')));
      items.push({ row: i, num: num, title: t, section: norm(cell(r, 'section')), body: body, notes: String(cell(r, 'notes')), source: norm(cell(r, 'source')), speaker: norm(cell(r, 'speaker')), chart: norm(cell(r, 'chart')) });
    });
    if (!items.length) throw DeckError('empty', 'No slides were found in the CSV.');
    var numbered = items.filter(function (it) { return it.num !== null; }).length === items.length;
    if (numbered) {
      var seen = dict();
      items.forEach(function (it) {
        if (seen[it.num]) warnings.push({ slide: null, message: 'Slide number ' + it.num + ' appears twice; both rows are kept in file order.' });
        seen[it.num] = true;
      });
      items.sort(function (a, b) { return (a.num - b.num) || (a.row - b.row); });
    }
    var sectionSeen = false;
    var slides = items.map(function (it, i) {
      var s = newSlide(i + 1);
      s.title = it.title;
      s.titleSource = it.title ? 'outline' : 'empty';
      s.section = it.section;
      if (it.section) sectionSeen = true;
      it.body.split(/\r\n|\r|\n|;\s+|\s+\|\s+/).forEach(function (line) {
        var b = /^(\s*)(?:[-*+\u2022]|\d+[.)])?\s*([\s\S]*)$/.exec(line);
        var txt = norm(b[2]);
        if (txt) s.paras.push({ text: txt, level: Math.min(8, Math.floor(b[1].length / 2)), kind: paraKind(txt, 'body') });
      });
      if (it.source) s.paras.push({ text: /^source/i.test(it.source) ? it.source : 'Source: ' + it.source, level: 0, kind: 'source' });
      if (it.chart) s.charts.push({ type: 'planned', dir: '', title: it.chart, series: [] });
      s.notes = norm(it.notes) ? it.notes.replace(/\r\n?/g, '\n').split('\n').map(norm).filter(Boolean).join('\n') : '';
      s.speaker = it.speaker;
      return s;
    });
    return {
      kind: 'csv', name: name || 'ghost-deck.csv', title: '', slides: slides,
      sectionSource: sectionSeen ? 'csv' : 'none', warnings: warnings, size: null
    };
  }

  // One entry point for any file or pasted text
  function readAny(input, name) {
    var nm = String(name || '');
    var lower = nm.toLowerCase();
    if (typeof input === 'string') {
      if (/\.(csv|tsv)$/.test(lower) || looksLikeCsv(input)) return readGhostCsv(input, nm || 'pasted.csv');
      return readOutline(input, nm || 'pasted outline');
    }
    var bytes = toBytes(input);
    var kind = sniff(bytes);
    if (kind === 'zip' || kind === 'ole' || kind === 'pdf' || kind === 'empty' || /\.(pptx|ppt|potx|ppsx|key|odp|pdf)$/.test(lower)) return readPptx(bytes, nm);
    if (kind === 'rtf') throw DeckError('rtf', 'This is an RTF outline. Copy its text and paste it into the outline box instead.');
    if (kind === 'binary') throw DeckError('binary', 'This file type cannot be read. Load a .pptx, a CSV or a Markdown or text outline.');
    var text = decodeText(bytes);
    if (/\.(csv|tsv)$/.test(lower) || looksLikeCsv(text)) return readGhostCsv(text, nm);
    return readOutline(text, nm);
  }

  function looksLikeCsv(text) {
    var first = String(text).replace(/^\ufeff/, '').split(/\r?\n/)[0] || '';
    var low = first.toLowerCase();
    return /(^|[,;\t])\s*"?(action )?title"?\s*([,;\t]|$)/.test(low) && /[,;\t]/.test(first);
  }

  // ------------------------------------------------------------------
  // Words, stems and the small grammar used to tell a point from a label
  // ------------------------------------------------------------------
  var WORD_RE = /[A-Za-z0-9À-ɏ][A-Za-z0-9À-ɏ'&\-]*/g;
  function words(s) {
    var m = String(s || '').match(WORD_RE);
    return m ? m.map(function (w) { return w.replace(/['\-]+$/, ''); }) : [];
  }
  function countWords(s) { return words(s).length; }

  function setOf(str) {
    var o = dict();
    str.split(/\s+/).forEach(function (w) { if (w) o[w] = true; });
    return o;
  }

  var STOP = setOf('a an the and or but nor of in on at to for from by with without into onto over under about above below ' +
    'as is are was were be been being am it its this that these those there their them they we our us you your he she his her ' +
    'i me my not no so than then too very can could should would will shall may might must do does did done has have had ' +
    'which who whom whose what when where why how all any each every both either neither more most less least much many few ' +
    'some such own same other another only just also yet still even per vs versus via across between within through during ' +
    'after before up down out off again further once here s if while because until against among upon one');

  function stem(w) {
    var s = String(w).toLowerCase().replace(/'s$/, '').replace(/'/g, '');
    if (s.length > 4 && /ies$/.test(s)) return s.slice(0, -3) + 'y';
    if (s.length > 4 && /(ches|shes|sses|xes|zes)$/.test(s)) return s.slice(0, -2);
    if (s.length > 3 && /s$/.test(s) && !/(ss|us|is)$/.test(s)) s = s.slice(0, -1);
    if (s.length > 5 && /ing$/.test(s)) return s.slice(0, -3);
    if (s.length > 4 && /ed$/.test(s)) return s.slice(0, -2);
    return s;
  }

  function contentStems(s) {
    var out = [];
    words(s).forEach(function (w) {
      var l = w.toLowerCase();
      if (STOP[l] || /^\d/.test(l) || l.length < 2) return;
      out.push(stem(l));
    });
    return out;
  }
  function uniq(arr) {
    var seen = dict(), out = [];
    arr.forEach(function (x) { if (!seen[x]) { seen[x] = true; out.push(x); } });
    return out;
  }
  function jaccard(a, b) {
    var A = uniq(a), B = uniq(b);
    if (!A.length || !B.length) return 0;
    var setB = dict();
    B.forEach(function (x) { setB[x] = true; });
    var inter = 0;
    A.forEach(function (x) { if (setB[x]) inter++; });
    return inter / (A.length + B.length - inter);
  }

  var AUX = setOf('is are was were be been am will would can could should must may might shall has have had does do did ' +
    "isn't aren't wasn't weren't won't wouldn't can't cannot couldn't shouldn't mustn't hasn't haven't hadn't doesn't don't didn't " +
    "it's we're they're there's that's we'll we've we'd needn't");

  var IRREGULAR_PAST = setOf('grew grown fell fallen rose risen made took taken gave given won lost saw seen came went gone ' +
    'brought bought sold drove driven led left kept met paid spent shrank shrunk found became began begun held stood thought ' +
    'told wrote written ran sent built felt meant knew known chose chosen showed shown outgrew undercut overtook overtaken');

  var VERBS_STRONG = ('outperform underperform exceed outweigh remain become deliver generate double triple quadruple halve reach beat lag trail ' +
    'overtake enable prevent require depend struggle account represent accelerate shrink expand widen narrow improve worsen ' +
    'reduce save unlock outpace dominate prefer want expect believe show suggest indicate prove confirm explain mean give make ' +
    'take keep win lose pay buy sell choose stay outsell capture convert attract retain recover peak plateau stall slip decline ' +
    'soar surge jump climb slump collapse rebound drag hurt boost lift raise lower ease tighten offset justify outlast ' +
    'undercut miss hit dwarf matter work fail succeed help allow let need cost rise fall grow increase decrease drop ' +
    'cut use offer lead drive support change launch pilot test fund risk spend return target focus serve recommend propose ' +
    'advise urge clash halt shift outgrow lag find get vary come say see seem tend agree earn belong continue begin favour enjoy avoid ignore rely like know join fit subscribe trust care back run open feel leave rank look start stop switch rent book visit').split(' ');

  // Verbs that are just as often nouns ("revenue forecast", "cost base", "trade show")
  var AMBIGUOUS = setOf('need cost rise fall increase decrease drop cut use offer lead drive support change launch pilot test fund ' +
    'risk spend return target focus serve help work matter plan forecast price share demand report review rate value trade ' +
    'design model process control impact budget mix split pay win hit miss save lift ease raise lower boost slip peak stall ' +
    'plateau decline surge jump slump drag show mean rebound climb lag shift halt clash double trust care back run open feel leave rank look start stop switch rent book visit favour find get see know join fit subscribe');
  // Nouns far more often than verbs in a title ("customer care", "store visits"): a verb only with a
  // subject before and an object after ("commuters care about price", "the council backs the scheme")
  var WEAK_VERBS = setOf('trust care back run open feel leave rank look start stop switch rent book visit favour know join fit subscribe');
  // irregular verbs whose regular past would be another word ("seed")
  var NO_ED = setOf('see come begin get find say feel leave run know');
  var CONJUNCTIONS = setOf('when as because if while unless since whenever so');

  var VERB_FORMS = dict();
  (function () {
    function add(w, base) { if (!VERB_FORMS[w]) VERB_FORMS[w] = base; }
    VERBS_STRONG.forEach(function (v) {
      add(v, v);
      if (/(s|sh|ch|x|z)$/.test(v)) add(v + 'es', v);
      else if (/[^aeiou]y$/.test(v)) add(v.slice(0, -1) + 'ies', v);
      else add(v + 's', v);
      if (NO_ED[v]) return;
      if (/e$/.test(v)) add(v + 'd', v);
      else if (/[^aeiou]y$/.test(v)) add(v.slice(0, -1) + 'ied', v);
      else if (/^(drop|slip|plan|stop|ship|step)$/.test(v)) add(v + v.slice(-1) + 'ed', v);
      else add(v + 'ed', v);
    });
    ['cut', 'hit', 'cost', 'let', 'set', 'put', 'spread', 'beat'].forEach(function (v) { add(v, v); });
  })();

  var ADJ_ED = setOf('proposed estimated projected expected required selected based related detailed limited united advanced ' +
    'dedicated integrated automated targeted planned combined fixed mixed added shared tailored blended preferred recommended ' +
    'given updated revised assumed implied adjusted indexed annualised annualized weighted forecasted budgeted committed ' +
    'unused untapped underserved unmet discounted bundled connected managed listed');

  var DETERMINERS = setOf('the a an our their its this that these those every each most more less fewer half twice');
  var PRONOUNS = setOf('we they you it i he she customers students users people');
  // words that open a noun phrase, so a participle after them describes the noun
  var NOUN_DETS = setOf('the a an our their its this these those every each my your his her');
  var PEOPLE = setOf('members staff parents residents visitors buyers shoppers riders commuters graduates employees voters fans ' +
    'attendees volunteers women men adults families children teachers students customers users people');
  var SINGULAR_PRONOUNS = setOf('it he she this that which who everyone everybody nobody');
  var LINKING = setOf('look feel');
  var ADVERBS = setOf('never always often still also only usually rarely seldom now just mostly mainly already');
  var COMPARATIVES = setOf('more less fewer faster slower further higher lower better worse cheaper dearer larger smaller bigger little much nothing sooner later earlier longer');

  function isNumberToken(w) { return /^[£$€]?\d/.test(w) || /^\d/.test(w); }

  function verbEvidence(title) {
    var raw = norm(title).replace(/[£$€]/g, ' $& ');
    var orig = words(raw);
    var toks = orig.map(function (w) { return w.toLowerCase(); });
    for (var i = 0; i < toks.length; i++) {
      var w = toks[i], prev = i > 0 ? toks[i - 1] : '', next = i + 1 < toks.length ? toks[i + 1] : '';
      var nextNext = i + 2 < toks.length ? toks[i + 2] : '';
      if (AUX[w]) return w;
      if (i > 0 && IRREGULAR_PAST[w]) return w;
      if (i > 0 && /^(we|they|you|i)$/.test(prev) && /^[a-z]+$/.test(w) && !STOP[w] && !/(ing|ly)$/.test(w)) return w;
      if (i > 0 && w.length > 4 && /ed$/.test(w) && !ADJ_ED[w] && !DETERMINERS[prev] && !/^(by|of|for|to|in|on|with|and)$/.test(prev)) return w;
      var base = VERB_FORMS[w];
      if (!base) continue;
      var thirdOrPast = w !== base;
      var followerOk = DETERMINERS[next] || isNumberToken(next) || /ly$/.test(next) || COMPARATIVES[next] || PRONOUNS[next] || CONJUNCTIONS[next] ||
        (/^(by|to|from|than|up|down|back|out|off|ahead|behind|almost|nearly|over|between|at|in|after|before|around|above|below|under)$/.test(next) && (isNumberToken(nextNext) || DETERMINERS[nextNext] || next === 'than' || /^(up|down|back|out|off|ahead|behind)$/.test(next)));
      var subjectOk = i > 0 && (PRONOUNS[prev] || (/s$/.test(prev) && !/(ss|us|is|sales|news|analysis|basis)$/.test(prev) && i + 1 < toks.length));
      // a past participle after "the", "our" or "a" describes a noun ("the agreed budget")
      if (thirdOrPast && /ed$/.test(w) && NOUN_DETS[prev]) continue;
      // "like" is as often a preposition ("brands like Lime"): only after people, with an object
      if (base === 'like') { if (i > 0 && (PRONOUNS[prev] || PEOPLE[prev] || SINGULAR_PRONOUNS[prev]) && followerOk) return w; continue; }
      if (WEAK_VERBS[base]) {
        if (i === 0) continue;
        if (thirdOrPast && /ed$/.test(w)) { if (!/^(by|of|for|to|in|on|with|and)$/.test(prev)) return w; continue; }
        var k = i - 1;
        while (k > 0 && ADVERBS[toks[k]]) k--;
        var subj = toks[k];
        var plural = PRONOUNS[subj] || PEOPLE[subj] || (/s$/.test(subj) && !/(ss|us|is|sales|news|analysis|basis)$/.test(subj));
        var objectNext = DETERMINERS[next] || PRONOUNS[next] || isNumberToken(next) || /ly$/.test(next) || COMPARATIVES[next] || /^(out|up|down|back|off|like)$/.test(next);
        var prepNext = /^(about|with|for|on|to|from|over|than|into|at|in|by|within|across|between|under|after|before|during|until)$/.test(next);
        // a name after a verb written in lower case ("graduates leave London")
        var nameNext = /^[a-z]/.test(orig[i]) && i + 1 < orig.length && /^[A-Z][a-z]/.test(orig[i + 1]);
        if (thirdOrPast) {
          // "it feels like a club", "the council backs the scheme", "the cafe runs at a loss", "cash runs out"
          if (!/s$/.test(w)) continue;
          var single = SINGULAR_PRONOUNS[subj] || (!plural && !DETERMINERS[subj]);
          var nounPhrase = SINGULAR_PRONOUNS[subj] || (k > 0 && NOUN_DETS[toks[k - 1]]);
          if (single && (objectNext || (nounPhrase && prepNext))) return w;
          continue;
        }
        // "students join for the socials", "prices look high", "young buyers trust reviews"
        if (plural && (objectNext || prepNext || nameNext || LINKING[base] || (/s$/.test(next) && !/ss$/.test(next)))) return w;
        continue;
      }
      if (!AMBIGUOUS[base]) {
        if (i === 0 && !thirdOrPast) return w;
        if (i > 0) return w;
        continue;
      }
      if (i === 0 && !thirdOrPast && (DETERMINERS[next] || PRONOUNS[next] || /^(in|on|with|now|first|early)$/.test(next))) return w;
      if (i > 0 && (followerOk || subjectOk)) return w;
    }
    return '';
  }

  var HEDGES = setOf('might maybe perhaps possibly potentially arguably somewhat seemingly likely unlikely could');
  var VAGUE = setOf('significant significantly substantial substantially considerable considerably various several numerous ' +
    'robust leverage leveraging synergy synergies holistic best-in-class world-class game-changing cutting-edge seamless ' +
    'impactful');

  function rx(source, flags) { return new RegExp(source, flags || ''); }
  var AGENDA_RE = rx("^(agenda|contents|table of contents|today'?s (agenda|discussion|session)|outline|structure|overview of (this|the|today'?s) (deck|presentation|session)|what we('ll| will) cover|plan for today|roadmap for today)\\b", 'i');
  var CLOSE_RE = rx("^(thank you|thanks|questions|q ?& ?a|any questions|contact( us| details)?|the end|appreciate your time)\\b", 'i');
  var REFERENCES_RE = /^(references|reference list|bibliography|works cited|sources)[:.]?$/i;
  var APPENDIX_RE = rx('^(appendix|appendices|annex|annexes|backup|back-up|back up|supporting (analysis|material|slides|data)|additional (analysis|material|slides))\\b|^(references|reference list|bibliography|works cited|sources)[:.]?$', 'i');
  var SUMMARY_RE = rx('^(executive summary|exec\\.? summary|summary|key (messages|findings|takeaways|points)|in brief|at a glance|the answer|bottom line|our answer|in short|overview and recommendation)\\b|executive summary', 'i');
  var REC_RE = rx('\\b(recommend|recommends|recommended|recommendation|recommendations|we propose|proposal|should|must)\\b', 'i');
  var NEXT_RE = rx("^(next steps|roadmap|implementation( plan| roadmap)?|timeline|action plan|the ask|our ask|decisions? (needed|required|for today)|how we get there|what happens next|road ?map)\\b|\\bnext steps\\b|\\bwe ask\\b|\\bdecision needed\\b", 'i');
  var DIVIDER_LAYOUT_RE = /section|divider/i;
  var TITLE_LAYOUT_RE = /^title slide$|^title$|cover/i;

  // ------------------------------------------------------------------
  // Figures: find every number with its currency, scale and unit
  // ------------------------------------------------------------------
  var NUM_RE_SRC = '(^|[^A-Za-z0-9_.\\u00a3$\\u20ac])((?:[\\u00a3$\\u20ac]|(?:GBP|USD|EUR|SGD|S\\$)\\s?)?)([+-]?)(\\d{1,3}(?:,\\d{3})+|\\d+)(?:\\.(\\d+))?(?:\\s?(k|m|mn|bn|b|tn|thousand|million|billion|trillion))?(?:\\s?(%|pp|bps|x|percent|per cent|percentage points))?(?![A-Za-z0-9_])';
  var SCALES = { k: 1e3, thousand: 1e3, m: 1e6, mn: 1e6, million: 1e6, b: 1e9, bn: 1e9, billion: 1e9, tn: 1e12, trillion: 1e12 };
  var CURRENCY = { '£': 'GBP', '$': 'USD', '€': 'EUR', 'gbp': 'GBP', 'usd': 'USD', 'eur': 'EUR', 'sgd': 'SGD', 's$': 'SGD' };

  function pow10(n) { var v = 1; for (var i = 0; i < n; i++) v *= 10; return v; }

  // A day of the month ("31 January", "March 31,") is a date, not a figure. Month names need
  // their capital ("30 may leave" is a figure), and a number before a noun stays a figure
  // ("since January 30 volunteers").
  var MONTHS_SRC = '(Jan(uary)?|Feb(ruary)?|Mar(ch)?|Apr(il)?|May|June?|July?|Aug(ust)?|Sept?(ember)?|Oct(ober)?|Nov(ember)?|Dec(ember)?|JAN(UARY)?|FEB(RUARY)?|MAR(CH)?|APR(IL)?|MAY|JUNE?|JULY?|AUG(UST)?|SEPT?(EMBER)?|OCT(OBER)?|NOV(EMBER)?|DEC(EMBER)?)';
  var DAY_THEN_MONTH_RE = new RegExp('^\\s+(of\\s+)?' + MONTHS_SRC + '\\b');
  var MONTH_THEN_DAY_RE = new RegExp('\\b' + MONTHS_SRC + '\\.?\\s+$');
  var THE_MONTH_RE = new RegExp('\\b[Tt]he\\s+' + MONTHS_SRC + '\\.?\\s+$');
  var DATE_END_RE = /^\s*($|[,.;:)!?]|\d{4}\b|(and|or|to|until|till|at|for|from|in|on|by|with|before|after)\b)/;

  function findNumbers(text) {
    var s = String(text || '');
    var re = new RegExp(NUM_RE_SRC, 'gi'), m, out = [];
    while ((m = re.exec(s))) {
      var start = m.index + m[1].length;
      var cur = m[2].replace(/\s/g, '').toLowerCase();
      var digits = m[4], dec = m[5] || '', scaleWord = (m[6] || '').toLowerCase(), unitWord = (m[7] || '').toLowerCase();
      var value = Number(digits.replace(/,/g, '') + (dec ? '.' + dec : ''));
      if (m[3] === '-') value = -value;
      var scale = scaleWord ? SCALES[scaleWord] : 1;
      var unit = 'num';
      if (cur) unit = CURRENCY[cur] || 'GBP';
      else if (unitWord === '%' || unitWord === 'percent' || unitWord === 'per cent') unit = 'pct';
      else if (unitWord === 'pp' || unitWord === 'percentage points') unit = 'pp';
      else if (unitWord === 'bps') unit = 'bps';
      else if (unitWord === 'x') unit = 'mult';
      var plain = digits.replace(/,/g, '');
      if (unit === 'num' && !scaleWord && !dec && digits.indexOf(',') < 0 && /^(19|20)\d\d$/.test(plain)) unit = 'year';
      if (unit === 'num' && !scaleWord && !dec && !unitWord && value >= 1 && value <= 31 &&
        (DAY_THEN_MONTH_RE.test(s.slice(m.index + m[0].length, m.index + m[0].length + 16)) ||
          (MONTH_THEN_DAY_RE.test(s.slice(Math.max(0, start - 16), start)) && (DATE_END_RE.test(s.slice(m.index + m[0].length, m.index + m[0].length + 16)) ||
            THE_MONTH_RE.test(s.slice(Math.max(0, start - 20), start)))))) continue;
      var tol;
      if (dec) tol = 0.5 / pow10(dec.length);
      else {
        var tz = /0*$/.exec(plain)[0].length;
        if (tz >= plain.length) tz = 0;
        tol = (plain.length >= 4 || (scaleWord && plain.length >= 3)) ? 0.5 * pow10(tz) : 0.5;
      }
      out.push({
        text: s.slice(start, m.index + m[0].length).trim(), start: start, end: m.index + m[0].length,
        value: value * scale, unit: unit, scale: scale, scaleWord: scaleWord, decimals: dec.length, tol: tol * scale,
        currencyText: m[2].trim(), range: false
      });
    }
    // "£3-4m", "10-15%" and "10 to 15%": the first figure takes the second's unit
    for (var i = 0; i + 1 < out.length; i++) {
      var a = out[i], b = out[i + 1];
      var between = s.slice(a.end, b.start);
      if (/^\s*(-|to)\s*$/i.test(between) && (a.unit === 'num' || a.unit === b.unit || (a.unit !== 'year' && b.unit === 'num'))) {
        if (a.unit === 'num' && b.unit !== 'num' && b.unit !== 'year') a.unit = b.unit;
        if (b.unit === 'num' && a.unit !== 'num' && a.unit !== 'year') b.unit = a.unit;
        if (!a.scaleWord && b.scaleWord) { a.value *= b.scale; a.tol *= b.scale; a.scale = b.scale; a.scaleWord = b.scaleWord; }
        a.range = true; b.range = true;
      }
    }
    return out;
  }

  var ANCHOR_WORDS = ('market revenue revenues sales profit profits margin margins cost costs price prices user users customer customers ' +
    'subscriber subscribers member members student students rider riders store stores outlet outlets shop shops share churn growth cagr ' +
    'budget investment saving savings payback npv irr roi ebitda headcount staff employee employees attendance attendees ticket tickets ' +
    'sponsor sponsorship fee fees rent wage wages salary conversion retention demand volume orders visitor visitors downloads valuation ' +
    'funding loss losses breakeven capex opex tam sam som fleet bike bikes subscription subscriptions uplift penetration adoption ' +
    'hire grant grants donation donations deposit prize balance balances cash reserve reserves surplus deficit debt debts overdraft ' +
    'utilisation utilization occupancy footfall basket aov ltv cac arpu income spend spending turnover').split(' ');
  var ANCHORS = dict();
  ANCHOR_WORDS.forEach(function (w) { ANCHORS[stem(w)] = true; });

  // Each figure with the metric it describes and any year beside it
  function figuresIn(text, where) {
    var s = String(text || '');
    var nums = findNumbers(s);
    if (!nums.length) return [];
    var toks = [], re = new RegExp(WORD_RE.source, 'g'), m;
    while ((m = re.exec(s))) toks.push({ w: m[0], start: m.index, end: m.index + m[0].length });
    var bounds = [], br = /[.!?;](\s|$)/g;
    while ((m = br.exec(s))) bounds.push(m.index);
    function sentenceOf(pos) {
      var k = 0;
      for (var i = 0; i < bounds.length; i++) if (bounds[i] < pos) k = i + 1;
      return k;
    }
    return nums.map(function (num, idx) {
      var sent = sentenceOf(num.start);
      var prevEnd = idx > 0 ? nums[idx - 1].end : -1;
      var nextStart = idx + 1 < nums.length ? nums[idx + 1].start : s.length + 1;
      var before = toks.filter(function (t) { return t.end <= num.start && t.start >= prevEnd && sentenceOf(t.start) === sent; });
      var after = toks.filter(function (t) { return t.start >= num.end && t.end <= nextStart && sentenceOf(t.start) === sent; });
      var anchor = '', anchorWord = '', best = 99;
      for (var i = before.length - 1, d = 1; i >= 0 && d <= 5; i--, d++) {
        var st = stem(before[i].w);
        if (ANCHORS[st] && d < best) { anchor = st; anchorWord = before[i].w.toLowerCase(); best = d; break; }
      }
      for (var j = 0, d2 = 1; j < after.length && d2 <= 5; j++, d2++) {
        var st2 = stem(after[j].w);
        if (ANCHORS[st2] && d2 < best) { anchor = st2; anchorWord = after[j].w.toLowerCase(); best = d2; break; }
      }
      var years = nums.filter(function (o) { return o.unit === 'year' && sentenceOf(o.start) === sent; }).map(function (o) { return o.value; });
      var ctx = uniq(toks.filter(function (t) { return sentenceOf(t.start) === sent && !/^\d/.test(t.w) && !STOP[t.w.toLowerCase()]; }).map(function (t) { return stem(t.w); }));
      return {
        text: num.text, value: num.value, unit: num.unit, tol: num.tol, decimals: num.decimals, scaleWord: num.scaleWord,
        range: num.range, anchor: anchor, anchorWord: anchorWord, years: years, ctx: ctx, where: where
      };
    });
  }

  function roundHalfUp(x) { return Math.floor(x + 0.5); }
  function fixed(x, d) {
    var p = pow10(d);
    return (roundHalfUp(x * p) / p).toFixed(d);
  }
  function fmtPct(x) { return fixed(x, Math.abs(x) < 10 ? 1 : 0).replace(/\.0$/, '') + '%'; }
  function fmtTime(sec) {
    var s = Math.max(0, roundHalfUp(sec));
    var m = Math.floor(s / 60), r = s % 60;
    return m + ':' + (r < 10 ? '0' : '') + r;
  }
  function aOrAn(text) { return /^(8|1[18](?!\d))/.test(String(text)) ? 'an' : 'a'; }
  function fmtDuration(sec) {
    var s = Math.max(0, roundHalfUp(sec));
    var m = Math.floor(s / 60), r = s % 60;
    if (!m) return r + ' s';
    return r ? m + ' min ' + r + ' s' : m + ' min';
  }

  // ------------------------------------------------------------------
  // The checks
  // ------------------------------------------------------------------
  var CHECKS = {
    'missing-title': { area: 'storyline', label: 'No title' },
    'label-title': { area: 'storyline', label: 'Title is a label, not a point' },
    'question-title': { area: 'storyline', label: 'Title asks instead of answers' },
    'long-title': { area: 'storyline', label: 'Title runs past two lines' },
    'vague-title': { area: 'storyline', label: 'Vague or hedged title' },
    'duplicate-title': { area: 'storyline', label: 'Two slides make the same point' },
    'title-style': { area: 'storyline', label: 'Titles mix styles' },
    'no-answer-first': { area: 'storyline', label: 'The answer comes late' },
    'no-close': { area: 'storyline', label: 'No next steps or ask at the end' },
    'agenda-mismatch': { area: 'storyline', label: 'Agenda and sections disagree' },
    'summary-unbacked': { area: 'storyline', label: 'Summary point no slide backs up' },
    'after-close': { area: 'storyline', label: 'Content after the closing slide' },
    'guessed-title': { area: 'storyline', label: 'Titles not in title boxes' },
    'placeholder': { area: 'slide', label: 'Placeholder text left in' },
    'chart-claim': { area: 'slide', label: 'Title and chart disagree' },
    'title-figure': { area: 'slide', label: 'Title figure not shown on the slide' },
    'dense': { area: 'slide', label: 'Too many words' },
    'no-source': { area: 'slide', label: 'Figures with no source' },
    'long-bullet': { area: 'slide', label: 'Bullets too long' },
    'deep-bullets': { area: 'slide', label: 'Bullets nested three deep' },
    'small-text': { area: 'slide', label: 'Text under 12 pt' },
    'figure-mismatch': { area: 'numbers', label: 'Same figure, different numbers' },
    'shares-total': { area: 'numbers', label: 'Shares do not add to 100%' },
    'currency-mix': { area: 'numbers', label: 'Two currencies' },
    'scale-style': { area: 'numbers', label: 'Millions or billions written different ways' },
    'acronym': { area: 'numbers', label: 'Acronym never spelt out' },
    'spelling': { area: 'numbers', label: 'Same word spelt two ways' },
    'over-time': { area: 'timing', label: 'Runs over the slot' },
    'under-time': { area: 'timing', label: 'Well under the slot' },
    'slide-hog': { area: 'timing', label: 'One slide takes a big share of the time' },
    'notes-gap': { area: 'timing', label: 'Some slides have no speaker notes' },
    'brief-missing': { area: 'storyline', label: 'A question in the brief goes unanswered' },
    'brief-buried': { area: 'storyline', label: 'An answer to the brief is buried' },
    'brief-number': { area: 'storyline', label: 'The brief asks for a number the slide does not give' }
  };
  var CHECK_ORDER = Object.keys(CHECKS);
  var SEV_RANK = { high: 0, medium: 1, low: 2 };
  var STRUCTURAL = setOf('title agenda divider close appendix summary nextsteps');
  var CONTENTISH = setOf('content recommendation summary nextsteps');

  function settingsFrom(x) {
    var s = {};
    Object.keys(DEFAULTS).forEach(function (k) { s[k] = DEFAULTS[k]; });
    if (x) Object.keys(DEFAULTS).forEach(function (k) { if (x[k] !== undefined && x[k] !== null) s[k] = x[k]; });
    s.mode = s.mode === 'read' ? 'read' : 'live';
    s.minutes = Math.max(1, Math.min(240, Number(s.minutes) || DEFAULTS.minutes));
    s.wpm = Math.max(60, Math.min(260, Number(s.wpm) || DEFAULTS.wpm));
    s.speakers = (Array.isArray(s.speakers) ? s.speakers : String(s.speakers || '').split(/[,\n]/)).map(norm).filter(Boolean).slice(0, 12);
    if (s.appendixFrom !== 'auto' && s.appendixFrom !== 'none') {
      var a = parseInt(s.appendixFrom, 10);
      s.appendixFrom = isNaN(a) || a < 1 ? 'auto' : a;
    }
    s.includeHidden = !!s.includeHidden;
    s.brief = String(s.brief == null ? '' : s.brief).slice(0, 8000);
    return s;
  }

  var WH_START_RE = /^(what|how|who|why|where|when|which)\s/i;
  var WH_POINT_RE = /\b(is|are|was|were|will|would|should|must|can|could)\b/i;
  function looksLikePoint(title) {
    var w = countWords(title);
    if (!w) return false;
    var t = norm(title);
    if (WH_START_RE.test(t) && t.indexOf(':') < 0 && t.indexOf(',') < 0 && !WH_POINT_RE.test(words(t).slice(2).join(' '))) return false;
    if (w >= 4 && verbEvidence(title)) return true;
    var figs = findNumbers(title).filter(function (f) { return f.unit !== 'year'; });
    return figs.length > 0 && w >= 6;
  }

  function slideInfo(sl) {
    var bodyParas = sl.paras.filter(function (p) { return p.kind === 'body' || p.kind === 'subtitle' || p.kind === 'smartart'; });
    var sources = sl.paras.filter(function (p) { return p.kind === 'source'; });
    var x = {
      n: sl.n, title: sl.title || '', titleSource: sl.titleSource, hidden: !!sl.hidden, layout: sl.layout || '',
      section: sl.section || '', bodyParas: bodyParas, sources: sources, notes: sl.notes || '',
      words: 0, notesWords: countWords(sl.notes), titleWords: countWords(sl.title),
      tables: sl.tables.length, charts: sl.charts.filter(function (c) { return c.type !== 'planned'; }).length,
      plannedCharts: sl.charts.filter(function (c) { return c.type === 'planned'; }).length,
      images: sl.images || 0, smallText: sl.smallText || 0, speaker: sl.speaker || '', ctrTitle: !!sl.ctrTitle,
      figTitle: figuresIn(sl.title, 'title'), figBody: [], figNotes: figuresIn(sl.notes, 'notes'), figTables: [],
      raw: sl
    };
    bodyParas.forEach(function (p) { x.words += countWords(p.text); });
    sl.paras.forEach(function (p) { x.figBody = x.figBody.concat(figuresIn(p.text, p.kind === 'source' || p.kind === 'note' ? 'source' : 'body')); });
    sl.tables.forEach(function (t) {
      t.rows.forEach(function (r) { r.forEach(function (c) { x.figTables = x.figTables.concat(figuresIn(c, 'table')); }); });
    });
    return x;
  }

  function markRoles(deck, info, s) {
    var firstVisible = -1;
    for (var i = 0; i < info.length; i++) if (!info[i].hidden) { firstVisible = i; break; }
    info.forEach(function (x, i) {
      var t = x.title;
      var role = 'content';
      if (x.ctrTitle && i === firstVisible) role = 'title';
      else if (APPENDIX_RE.test(t)) role = 'appendix';
      else if (AGENDA_RE.test(t)) role = 'agenda';
      else if (CLOSE_RE.test(t)) role = 'close';
      else if (SUMMARY_RE.test(t)) role = 'summary';
      else if (i === firstVisible && (TITLE_LAYOUT_RE.test(x.layout) || (x.words <= 15 && !x.tables && !x.charts && !looksLikePoint(t)))) role = 'title';
      else if (DIVIDER_LAYOUT_RE.test(x.layout) && x.words <= 20 && !x.tables && !x.charts) role = 'divider';
      else if (deck.kind === 'pptx' && x.words === 0 && !x.tables && !x.charts && !x.images && x.titleWords >= 1 && x.titleWords <= 6 && !looksLikePoint(t)) role = 'divider';
      else if (deck.kind !== 'pptx' && x.words === 0 && x.section && norm(x.section).toLowerCase() === norm(t).toLowerCase()) role = 'divider';
      else if (NEXT_RE.test(t)) role = 'nextsteps';
      else if (REC_RE.test(t)) role = 'recommendation';
      x.role = role;
    });
    // A references slide is back matter, unless the talk carries on after it to its ending (a
    // recommendation, next steps or the closing slide): then it is a slide like any other.
    var startsAt = info.length;
    for (var a = 1; a < info.length; a++) {
      if ((info[a].role === 'appendix' && !REFERENCES_RE.test(info[a].title)) || (info[a].section && APPENDIX_RE.test(info[a].section))) { startsAt = a; break; }
    }
    info.forEach(function (x, i) {
      if (x.role !== 'appendix' || !REFERENCES_RE.test(x.title)) return;
      for (var j = i + 1; j < startsAt; j++) if (!info[j].hidden && /^(close|recommendation|nextsteps|summary)$/.test(info[j].role)) { x.role = 'content'; return; }
    });
    var from = -1;
    if (s.appendixFrom === 'auto') {
      for (var k = 1; k < info.length; k++) {
        if (info[k].role === 'appendix' || (info[k].section && APPENDIX_RE.test(info[k].section))) { from = k; break; }
      }
    } else if (s.appendixFrom !== 'none') {
      for (var j = 0; j < info.length; j++) if (info[j].n >= s.appendixFrom) { from = j; break; }
    }
    info.forEach(function (x, i) {
      x.inAppendix = from >= 0 && i >= from;
      x.presented = (!x.hidden || s.includeHidden) && !x.inAppendix;
    });
  }

  var DEFAULT_SECTION_RE = /^(default section|untitled section|section \d+|)$/i;

  function buildSections(deck, info) {
    var sections = [];
    var useNamed = deck.sectionSource !== 'none';
    var current = null;
    info.forEach(function (x) {
      var name;
      if (useNamed) name = x.section || '';
      else if (x.role === 'divider' || x.role === 'appendix') name = x.title;
      else name = current ? current.name : '';
      if (!current || current.name !== name || (!useNamed && (x.role === 'divider' || x.role === 'appendix'))) {
        current = { name: name, slides: [], fromDivider: !useNamed && (x.role === 'divider' || x.role === 'appendix') };
        sections.push(current);
      }
      current.slides.push(x.n);
      x.sectionName = name;
    });
    return sections;
  }

  function titleKey(t) { return contentStems(t).slice(0, 8).join('-') || 'blank'; }

  function analyse(deck, settingsIn, opts) {
    var s = settingsFrom(settingsIn);
    var newTitles = opts && opts.newTitles ? opts.newTitles : {};
    var info = deck.slides.map(slideInfo);
    markRoles(deck, info, s);
    var sections = buildSections(deck, info);
    var byN = dict();
    info.forEach(function (x) { byN[x.n] = x; });
    var issues = [];
    var ids = dict();
    var keyCount = dict();
    info.forEach(function (x) { x.tkey = titleKey(x.title); keyCount[x.tkey] = (own(keyCount, x.tkey) ? keyCount[x.tkey] : 0) + 1; });
    info.forEach(function (x) { if (x.tkey === 'blank' || keyCount[x.tkey] > 1) x.tkey = x.tkey + '@' + x.n; });
    function add(check, severity, slide, key, message, fix, slides, detail) {
      var id = check + '|' + (slide ? byN[slide].tkey : 'deck') + '|' + (key || '');
      if (ids[id]) return;
      ids[id] = true;
      var issue = {
        id: id, check: check, area: CHECKS[check].area, label: CHECKS[check].label, severity: severity,
        slide: slide || null, slides: slides || (slide ? [slide] : []), message: message, fix: fix || ''
      };
      if (detail) issue.detail = detail;
      issues.push(issue);
    }
    var presented = info.filter(function (x) { return x.presented; });
    var flow = presented.filter(function (x) { return x.role !== 'title' && x.role !== 'agenda' && x.role !== 'divider' && x.role !== 'close' && x.role !== 'appendix'; });

    storylineChecks(deck, info, presented, flow, sections, s, add, byN);
    var brief = briefChecks(deck, info, s, add, newTitles);
    slideChecks(info, s, add);
    numberChecks(info, add);
    termChecks(info, add);
    var timing = planTiming(info, sections, s);
    timingChecks(info, timing, s, add);

    issues.sort(function (a, b) {
      return (SEV_RANK[a.severity] - SEV_RANK[b.severity]) || ((a.slide || 0) - (b.slide || 0)) ||
        (CHECK_ORDER.indexOf(a.check) - CHECK_ORDER.indexOf(b.check)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    });

    var counts = { high: 0, medium: 0, low: 0 };
    issues.forEach(function (it) { counts[it.severity]++; });
    var checked = info.filter(function (x) { return x.presented && (x.role === 'content' || x.role === 'recommendation'); });
    var actions = checked.filter(function (x) { return x.verdict === 'action'; }).length;
    var readAcross = flow.filter(function (x) { return x.title; }).map(function (x) {
      return /[.!?]$/.test(x.title) ? x.title : x.title + '.';
    }).join(' ');
    var verdict = counts.high ? 'not-yet' : counts.medium > 3 ? 'nearly' : 'ready';
    return {
      app: APP_ID, settings: s, deckName: deck.name, deckTitle: deck.title || (info[0] ? info[0].title : ''),
      slides: info.map(publicInfo), sections: sections, issues: issues, timing: timing,
      storyline: { readAcross: readAcross, flow: flow.map(function (x) { return x.n; }) },
      figures: figureLedger(info),
      brief: brief,
      summary: {
        slides: info.length, presented: presented.length,
        appendix: info.filter(function (x) { return x.inAppendix; }).length,
        hidden: info.filter(function (x) { return x.hidden; }).length,
        checkedTitles: checked.length, actionTitles: actions,
        labelTitles: checked.filter(function (x) { return x.verdict === 'label'; }).length,
        counts: counts, verdict: verdict
      },
      warnings: deck.warnings || []
    };
  }

  // Every figure that is not a year, for the ledger of what each figure measures
  function figureLedger(info) {
    var out = [];
    info.forEach(function (x) {
      if (x.hidden) return;
      x.figTitle.concat(x.figBody, x.figTables).forEach(function (f) {
        if (f.unit === 'year' || f.where === 'source') return;
        out.push({ n: x.n, text: f.text, value: f.value, unit: f.unit, anchor: f.anchor, anchorWord: f.anchorWord, where: f.where });
      });
    });
    return out;
  }

  function publicInfo(x) {
    return {
      n: x.n, title: x.title, titleSource: x.titleSource, role: x.role, verdict: x.verdict || 'structural',
      verdictWhy: x.verdictWhy || '', hidden: x.hidden, inAppendix: x.inAppendix, presented: x.presented,
      section: x.sectionName || '', layout: x.layout, words: x.words, notesWords: x.notesWords,
      tables: x.tables, charts: x.charts, plannedCharts: x.plannedCharts, images: x.images, sources: x.sources.length,
      backed: !!x.backed, speaker: x.speaker,
      body: x.bodyParas.map(function (p) { return { text: p.text, level: p.level }; }),
      sourceText: x.sources.map(function (p) { return p.text; }), notes: x.notes
    };
  }

  function storylineChecks(deck, info, presented, flow, sections, s, add, byN) {
    var guessed = [];
    info.forEach(function (x) {
      if (x.titleSource === 'guessed') guessed.push(x.n);
      if (!x.presented || STRUCTURAL[x.role]) { x.verdict = x.inAppendix ? 'appendix' : 'structural'; return; }
      var t = x.title;
      if (!t) {
        x.verdict = 'missing';
        x.verdictWhy = 'No title.';
        add('missing-title', 'high', x.n, '', 'Slide ' + x.n + ' has no title, so it drops out of the storyline when the deck is read title by title.',
          'Write the one sentence this slide proves, and put it in the title box.');
        return;
      }
      if (/\?\s*$/.test(t)) {
        x.verdict = 'question';
        x.verdictWhy = 'Asks a question.';
        add('question-title', 'low', x.n, '', 'The title asks "' + t + '" rather than giving the answer.',
          'Give the answer as the title and let the slide prove it. Keep questions for a hypothesis tree or a divider.');
      } else if (!looksLikePoint(t)) {
        x.verdict = 'label';
        x.verdictWhy = x.titleWords < 4 ? 'Only ' + x.titleWords + (x.titleWords === 1 ? ' word' : ' words') + ': names a topic.' : 'No verb: names a topic rather than saying what about it.';
        add('label-title', 'medium', x.n, '', '"' + t + '" names a topic but does not say what about it. Read title by title, this slide adds nothing to the story.',
          'Rewrite it as a full sentence with the so-what, ideally with the number that proves it.');
      } else {
        x.verdict = 'action';
        x.verdictWhy = 'Makes a point.';
      }
      if (x.titleWords > 25) add('long-title', 'medium', x.n, '', 'The title is ' + x.titleWords + ' words long, which runs to three or more lines on most slides.', 'Cut it to one sentence of 15 words or fewer; move the detail into the body.');
      else if (x.titleWords > 15 || t.length > 100) add('long-title', 'low', x.n, '', 'The title is ' + x.titleWords + ' words (' + t.length + ' characters), more than two lines on most slides.', 'Aim for 15 words or fewer: one clear claim.');
      var lw = words(t).map(function (w) { return w.toLowerCase(); });
      var hedges = uniq(lw.filter(function (w) { return HEDGES[w]; }));
      var hasFig = x.figTitle.some(function (f) { return f.unit !== 'year'; });
      var vague = hasFig ? [] : uniq(lw.filter(function (w) { return VAGUE[w]; }));
      if (hedges.length || vague.length) {
        var bits = [];
        if (hedges.length) bits.push('hedges (' + hedges.join(', ') + ')');
        if (vague.length) bits.push('uses vague words with no number to back them (' + vague.join(', ') + ')');
        if (x.verdict === 'action') add('vague-title', 'low', x.n, hedges.concat(vague).join('-'), 'The title ' + bits.join(' and ') + '.', 'Say how much or how sure: put the figure in, or commit to the claim.');
      }
    });
    if (guessed.length) {
      add('guessed-title', 'low', null, '', 'On ' + plural(guessed.length, 'slide') + ' (' + listSlides(guessed) + ') the title is ordinary text rather than a title box, so it was taken from the biggest text near the top.',
        'Put titles in the layout\'s title box: screen readers, PowerPoint\'s outline view and this tool all rely on it.', guessed);
    }

    // Two slides making the same point
    var titled = flow.filter(function (x) { return x.title && (x.role === 'content' || x.role === 'recommendation'); });
    var stemsOf = titled.map(function (x) { return contentStems(x.title); });
    var sizes = stemsOf.map(function (st) { return uniq(st).length; });
    for (var i = 0; i < titled.length; i++) {
      if (sizes[i] < 3) continue;
      for (var j = i + 1; j < titled.length; j++) {
        var a = stemsOf[i], b = stemsOf[j];
        if (sizes[j] >= 3 && jaccard(a, b) >= 0.8) {
          add('duplicate-title', 'medium', titled[j].n, String(titled[i].n), 'Slides ' + titled[i].n + ' and ' + titled[j].n + ' have almost the same title, so the story repeats itself.',
            'Merge them, or sharpen each title to the different thing it proves.', [titled[i].n, titled[j].n]);
        }
      }
    }

    // Title Case against sentence case, and full stops
    var styles = { title: [], sentence: [] }, stops = { yes: [], no: [] };
    titled.forEach(function (x) {
      if (x.titleWords < 4) return;
      var tc = 0, lc = 0;
      words(x.title).forEach(function (w, k) {
        if (k === 0 || w.length < 4 || !/^[A-Za-z]+$/.test(w) || /^[A-Z]+$/.test(w)) return;
        if (/^[A-Z]/.test(w)) tc++; else lc++;
      });
      if (tc + lc >= 2) {
        if (tc / (tc + lc) >= 0.7) styles.title.push(x.n);
        else if (tc / (tc + lc) <= 0.3) styles.sentence.push(x.n);
      }
      (/\.$/.test(x.title) ? stops.yes : stops.no).push(x.n);
    });
    if (styles.title.length >= 2 && styles.sentence.length >= 2) {
      var fewer = styles.title.length <= styles.sentence.length ? styles.title : styles.sentence;
      add('title-style', 'low', null, 'case', 'Titles mix Title Case (' + plural(styles.title.length, 'slide') + ') and sentence case (' + plural(styles.sentence.length, 'slide') + ').',
        'Pick one. Sentence case reads faster for action titles. Odd ones out: ' + listSlides(fewer) + '.', fewer);
    }
    if (stops.yes.length >= 2 && stops.no.length >= 2) {
      var odd = stops.yes.length <= stops.no.length ? stops.yes : stops.no;
      add('title-style', 'low', null, 'stops', 'Some titles end with a full stop (' + plural(stops.yes.length, 'slide') + ') and some do not (' + plural(stops.no.length, 'slide') + ').',
        'Choose one rule for the whole deck. Odd ones out: ' + listSlides(odd) + '.', odd);
    }

    // Answer first, and a close
    if (flow.length >= 6) {
      var opening = flow.slice(0, 3);
      var answered = opening.some(function (x) { return x.role === 'summary' || x.role === 'recommendation'; });
      if (!answered) {
        var firstRec = flow.filter(function (x) { return x.role === 'summary' || x.role === 'recommendation'; })[0];
        add('no-answer-first', 'high', null, '', firstRec ? 'The recommendation first appears on slide ' + firstRec.n + ', after ' + plural(flow.indexOf(firstRec), 'content slide') + '. A reader who stops early never hears the answer.' :
          'No slide gives the answer up front: there is no executive summary or recommendation slide.',
          'Open with the answer: an executive summary or recommendation slide straight after the title, then the slides that prove it.');
      }
      var ending = flow.slice(-3);
      var closes = ending.some(function (x) { return x.role === 'nextsteps' || x.role === 'recommendation'; });
      if (!closes) add('no-close', 'medium', null, '', 'The last content slides do not say what should happen next.', 'End with next steps or the decision you need, with owners and dates.');
    }
    var closeIdx = -1;
    presented.forEach(function (x, k) { if (closeIdx < 0 && x.role === 'close') closeIdx = k; });
    if (closeIdx >= 0) {
      var after = presented.slice(closeIdx + 1).filter(function (x) { return x.role !== 'close' && x.role !== 'appendix'; }).map(function (x) { return x.n; });
      if (after.length) add('after-close', 'low', null, '', plural(after.length, 'slide') + ' (' + listSlides(after) + ')' +
        (after.length === 1 ? ' comes after the closing slide but is not marked as an appendix, so it counts towards the time.'
          : ' come after the closing slide but are not marked as an appendix, so they count towards the time.'),
        'Add an "Appendix" divider before ' + (after.length === 1 ? 'it' : 'them') + ', or set where the appendix starts.', after);
    }

    // Agenda against sections
    var agenda = presented.filter(function (x) { return x.role === 'agenda'; })[0];
    var secNames = sections.filter(function (sc) { return agenda && sc.slides[0] > agenda.n; }).map(function (sc) { return sc.name; }).filter(function (nm) {
      return nm && !DEFAULT_SECTION_RE.test(nm) && !APPENDIX_RE.test(nm) && !CLOSE_RE.test(nm);
    });
    if (agenda && secNames.length < 2) {
      var listed = agenda.bodyParas.filter(function (p) { return p.level === 0 && countWords(p.text) >= 1; }).length;
      if (listed >= 3) add('agenda-mismatch', 'low', agenda.n, 'no-sections', 'The agenda lists ' + listed + ' parts, but the deck has ' + (secNames.length ? 'only one section divider' : 'no section dividers') + ' to show where each part starts.',
        'Add a divider (or a PowerPoint section) for each agenda item, or drop the agenda.');
    }
    if (agenda && secNames.length >= 2) {
      var items = agenda.bodyParas.filter(function (p) { return p.level === 0 && countWords(p.text) >= 1; }).map(function (p) { return p.text.replace(/^\d+[.)]\s*/, ''); });
      if (items.length >= 2) {
        var matchSec = items.map(function (it) {
          var best = -1, bestScore = 0;
          secNames.forEach(function (nm, k) {
            var sc = jaccard(contentStems(it), contentStems(nm));
            var li = it.toLowerCase(), ln = nm.toLowerCase();
            if (li.indexOf(ln) >= 0 || ln.indexOf(li) >= 0) sc = Math.max(sc, 0.9);
            if (sc > bestScore) { bestScore = sc; best = k; }
          });
          return bestScore >= 0.5 ? best : -1;
        });
        var missingItems = items.filter(function (it, k) { return matchSec[k] < 0; });
        var missingSecs = secNames.filter(function (nm, k) { return matchSec.indexOf(k) < 0; });
        var order = matchSec.filter(function (k) { return k >= 0; });
        var outOfOrder = order.some(function (k, q) { return q > 0 && k < order[q - 1]; });
        if (missingItems.length || missingSecs.length || outOfOrder) {
          var parts = [];
          if (missingItems.length) parts.push('on the agenda but with no section: ' + missingItems.map(quote).join(', '));
          if (missingSecs.length) parts.push('sections not on the agenda: ' + missingSecs.map(quote).join(', '));
          if (outOfOrder) parts.push('the sections run in a different order from the agenda');
          add('agenda-mismatch', 'medium', agenda.n, '', 'The agenda and the deck disagree: ' + parts.join('; ') + '.', 'Make the agenda list exactly the sections, in order, using the same words as the dividers.');
        }
      }
    }

    // Every executive summary point should be a later slide's title
    var summary = presented.filter(function (x) { return x.role === 'summary'; })[0];
    if (summary) {
      var later = flow.filter(function (x) { return x.n > summary.n && x.title && x.role !== 'summary'; });
      // points are numbered as the reader counts them, short ones included
      var tops = summary.bodyParas.filter(function (p) { return p.level === 0; });
      tops.forEach(function (b, k) {
        if (countWords(b.text) < 4) return;
        var bs = uniq(contentStems(b.text));
        var bf = figuresIn(b.text, 'body').filter(function (f) { return f.unit !== 'year'; });
        var best = null, bestScore = 0, bestShared = 0;
        later.forEach(function (x) {
          var ts = dict();
          contentStems(x.title).forEach(function (w) { ts[w] = true; });
          var shared = bs.filter(function (w) { return ts[w]; }).length;
          var score = bs.length ? shared / bs.length : 0;
          var figMatch = bf.some(function (f) { return x.figTitle.some(function (g) { return g.unit === f.unit && Math.abs(g.value - f.value) <= Math.max(g.tol, f.tol); }); });
          if (figMatch) score += 0.5;
          if (score > bestScore) { bestScore = score; best = x; bestShared = shared + (figMatch ? 2 : 0); }
        });
        if (best && bestScore >= 0.4 && bestShared >= 2) best.backed = true;
        else {
          add('summary-unbacked', 'medium', summary.n, bs.slice(0, 6).join('-') || String(k), 'Executive summary point ' + (k + 1) + ', "' + clip(b.text, 90) + '", is not the title of any later slide, so nothing in the deck visibly proves it.',
            'Give it a slide whose title makes the same claim, or cut it from the summary.');
        }
      });
    }
  }

  // ------------------------------------------------------------------
  // Against the brief: every question the brief asks should have a slide
  // whose title answers it
  // ------------------------------------------------------------------
  var ASK_START_RE = /^(recommend|assess|estimate|identify|propose|evaluate|outline|explain|describe|consider|advise|set out|analyse|analyze|determine|decide|calculate|suggest|develop|design|size|quantify|prioritise|prioritize|compare|plan|present|show)\b/i;
  var ASK_BULLET_RE = /^([-*+\u2022]|\(?\d+[.)]|\(?[a-h][.)])\s+/i;
  var ASK_GENERIC = setOf('what which how why when who whom should would could team please provide include presentation slide deck case ' +
    'recommend recommendation main key need consider assess identify explain describe outline discuss give make firm company client also each any ' +
    'answer question set out present show think best way now today currently');
  var NUMBER_CUE_RE = /\b(how (large|big|much|many|long)|size|sizing|estimate|forecast|cost|costs|price|pricing|charge|revenue|budget|payback|pay back|investment|invest|return|profit|margin|market share|break ?even|npv|roi)\b/i;

  function readBrief(text) {
    var asks = [];
    String(text == null ? '' : text).replace(/\r\n?/g, '\n').split('\n').forEach(function (line) {
      var raw = norm(line);
      if (!raw) return;
      var bullet = ASK_BULLET_RE.test(raw);
      var t = raw.replace(ASK_BULLET_RE, '');
      if (t.indexOf('?') >= 0) {
        (t.match(/[^?]*\?/g) || []).forEach(function (q) {
          q = norm(q.replace(/^[,;:.\s]+/, ''));
          if (countWords(q) >= 3) asks.push(q);
        });
        return;
      }
      if ((bullet || ASK_START_RE.test(t)) && countWords(t) >= 4) asks.push(t.replace(/[.;:]+$/, ''));
    });
    return asks.slice(0, 20);
  }

  // "a", "a" and "b", "a", "b" and "c"
  function quoteList(ws) {
    var q = ws.map(function (w) { return '"' + w + '"'; });
    return q.length < 2 ? q.join('') : q.slice(0, -1).join(', ') + ' and ' + q[q.length - 1];
  }

  function briefChecks(deck, info, s, add, newTitles) {
    var asks = readBrief(s.brief);
    if (!asks.length) return { asks: [] };
    var cands = info.filter(function (x) { return (x.presented || x.inAppendix) && !x.hidden && CONTENTISH[x.role]; });
    var sets = cands.map(function (x) {
      var t = dict(), b = dict();
      var nt = newTitles && own(newTitles, x.n) ? norm(newTitles[x.n]) : '';
      var title = nt || x.title;
      contentStems(title).forEach(function (w) { t[w] = true; });
      var body = x.raw.paras.map(function (p) { return p.text; });
      x.raw.tables.forEach(function (tb) { tb.rows.forEach(function (r) { body = body.concat(r); }); });
      x.raw.charts.forEach(function (c) { body.push(c.title); c.series.forEach(function (se) { body.push(se.name); }); });
      contentStems(body.join(' ')).forEach(function (w) { b[w] = true; });
      var figs = (nt ? figuresIn(nt, 'title') : x.figTitle).concat(x.figBody, x.figTables).filter(function (f) { return f.unit !== 'year'; }).length + x.charts;
      return { x: x, t: t, b: b, figs: figs };
    });
    var df = dict();
    sets.forEach(function (st) {
      var seen = dict();
      Object.keys(st.t).concat(Object.keys(st.b)).forEach(function (w) { if (!seen[w]) { seen[w] = true; df[w] = (own(df, w) ? df[w] : 0) + 1; } });
    });
    // a word on most slides (usually the company's name) says nothing about where an answer is
    var common = dict();
    Object.keys(df).forEach(function (w) { if (sets.length >= 3 && df[w] * 5 >= sets.length * 3) common[w] = true; });
    var out = [];
    asks.forEach(function (q, qi) {
      var stems = uniq(contentStems(q)).filter(function (w) { return !ASK_GENERIC[w] && !common[w]; });
      if (!stems.length) return;
      // words found on few slides say more about where the answer is than words found everywhere
      var best = null, bestScore = 0, bestT = 0, bestAll = 0;
      sets.forEach(function (st) {
        var tShared = 0, all = 0, score = 0;
        stems.forEach(function (w) {
          if (st.t[w]) { tShared++; all++; score += 2 / df[w]; }
          else if (st.b[w]) { all++; score += 1 / df[w]; }
        });
        if (st.x.inAppendix) score = score / 2;
        if (score > bestScore) { best = st; bestScore = score; bestT = tShared; bestAll = all; }
      });
      // the question's own words that the nearest slide shares, as the brief wrote them
      var said = dict();
      words(q).forEach(function (w) { var l = w.toLowerCase(); if (STOP[l] || /^\d/.test(l) || l.length < 2) return; var k = stem(l); if (!own(said, k)) said[k] = w; });
      var shared = best ? stems.filter(function (w) { return best.t[w] || best.b[w]; }).map(function (w) { return own(said, w) ? said[w] : w; }) : [];
      var n = stems.length, status = 'missing';
      if (best && !best.x.inAppendix && bestT * 2 >= n) status = 'answered';
      else if (best && (bestAll * 2 >= n || (bestT > 0 && bestAll * 3 >= n))) status = 'buried';
      var needsNumber = NUMBER_CUE_RE.test(q);
      var hasNumber = best ? best.figs > 0 : false;
      var item = {
        text: q, status: status, slide: status === 'missing' ? null : best.x.n, near: best ? best.x.n : null, nearWords: shared,
        needsNumber: needsNumber, hasNumber: hasNumber, appendix: !!(best && best.x.inAppendix)
      };
      out.push(item);
      var key = stems.slice(0, 6).join('-') || String(qi);
      if (status === 'missing') {
        add('brief-missing', 'high', null, key, 'The brief asks "' + clip(q, 120) + '", but no slide answers it' + (best ? ' (slide ' + best.x.n + ' mentions ' + quoteList(shared) + ').' : ': no slide uses its words. If one answers it in other words, mark this Fine as it is.'),
          'Add a slide whose title gives the answer, or say on the summary slide why it is out of scope.');
      } else if (status === 'buried') {
        add('brief-buried', 'medium', best.x.n, key, 'The brief asks "' + clip(q, 120) + '". Slide ' + best.x.n + (best.x.inAppendix ? ' answers it, but only in the appendix.' : ' touches on it only in its body, so a reader skimming the titles never sees the answer.'),
          'Give the answer its own title, for example on slide ' + best.x.n + '.');
      }
      if (status !== 'missing' && needsNumber && !hasNumber) {
        add('brief-number', 'medium', best.x.n, key, 'The brief asks "' + clip(q, 120) + '", which needs a figure, but slide ' + best.x.n + ' gives none.',
          'Put the number on the slide, with how it was worked out and its source.');
      }
    });
    return { asks: out };
  }

  function plural(n, w) { return n + ' ' + w + (n === 1 ? '' : 's'); }
  function quote(s) { return '"' + s + '"'; }
  function clip(s, n) { s = String(s); return s.length <= n ? s : s.slice(0, n - 3).replace(/\s+\S*$/, '') + '...'; }
  function listSlides(ns) {
    var a = ns.slice().sort(function (x, y) { return x - y; }), out = [], i = 0;
    while (i < a.length) {
      var j = i;
      while (j + 1 < a.length && a[j + 1] === a[j] + 1) j++;
      out.push(j - i >= 2 ? a[i] + '-' + a[j] : j > i ? a[i] + ', ' + a[j] : String(a[i]));
      i = j + 1;
    }
    return out.join(', ');
  }

  var PLACEHOLDER_RE = /\b(lorem ipsum|click to (add|edit)[a-z ]*|insert (text|chart|graph|image|picture|logo|number|figure|name|date|title) ?(here)?|placeholder|to be confirmed|to be decided|tbc|tbd)\b|\[(insert|add|tbc|tbd|xx|todo|to do)[^\]]*\]|\?{2,}|(^|[^A-Za-z])(xx+|XX+)([^A-Za-z]|$)/i;
  var GROWTH_UP = /\b(grow|grows|grew|grown|growing|growth|rise|rises|rose|risen|rising|increase|increases|increased|increasing|up|climb|climbs|climbed|jump|jumps|jumped|surge|surges|surged|soar|soars|soared|gain|gains|gained|expand|expands|expanded|doubl\w*|tripl\w*)\b/i;
  var GROWTH_DOWN = /\b(fall|falls|fell|fallen|falling|decline|declines|declined|declining|drop|drops|dropped|down|shrink|shrinks|shrank|shrunk|slump|slumps|slumped|halv\w*|reduce|reduces|reduced|cut|cuts|lower)\b/i;

  function chartSeriesChange(series) {
    var pts = [];
    series.vals.forEach(function (v, i) { if (v !== null && v !== undefined && !isNaN(v)) pts.push({ i: i, v: v }); });
    if (pts.length < 2 || pts[0].v === 0) return null;
    var first = pts[0], last = pts[pts.length - 1];
    var steps = last.i - first.i;
    var ratio = last.v / first.v;
    var change = (ratio - 1) * 100;
    var cagr = steps > 0 && ratio > 0 ? (Math.pow(ratio, 1 / steps) - 1) * 100 : null;
    var prev = pts.length > 2 ? pts[pts.length - 2].v : null;
    return { change: change, cagr: cagr, ratio: ratio, from: series.cats[first.i] || '', to: series.cats[last.i] || '', first: first.v, last: last.v, prev: prev, steps: steps };
  }

  function slideChecks(info, s, add) {
    info.forEach(function (x) {
      if (x.hidden && !s.includeHidden) return;
      var sl = x.raw;
      // Placeholder text anywhere a reader will see it
      var seen = [x.title].concat(sl.paras.map(function (p) { return p.text; }));
      sl.tables.forEach(function (t) { t.rows.forEach(function (r) { seen = seen.concat(r); }); });
      for (var i = 0; i < seen.length; i++) {
        var m = PLACEHOLDER_RE.exec(seen[i]);
        if (m) {
          var found = norm(m[0].replace(/^[^A-Za-z?\[]+|[^A-Za-z?\]]+$/g, ''));
          add('placeholder', 'high', x.n, found.toLowerCase(), 'Slide ' + x.n + ' still has placeholder text: "' + found + '" in "' + clip(seen[i], 80) + '".', 'Fill in the real figure or wording, or delete it.');
          break;
        }
      }
      if (STRUCTURAL[x.role] && x.role !== 'summary' && x.role !== 'nextsteps' && x.role !== 'appendix') return;
      if (x.role === 'appendix') return;
      var live = s.mode === 'live';
      if (x.presented) {
        var limit = live ? 75 : 170;
        if (x.words > limit) add('dense', x.words > limit * 1.6 ? 'medium' : 'low', x.n, '', 'Slide ' + x.n + ' has ' + x.words + ' words of body text' + (live ? ', a lot to read while someone is talking' : '') + ' (the guide for a ' + (live ? 'presented' : 'read') + ' deck is about ' + limit + ').',
          live ? 'Keep the claim and two or three supporting points; move the rest to the notes or the appendix.' : 'Cut repetition and split it across two slides if it makes two points.');
        var bulletLimit = live ? 30 : 45;
        var longOnes = x.bodyParas.filter(function (p) { return countWords(p.text) > bulletLimit; });
        if (longOnes.length) add('long-bullet', 'low', x.n, '', plural(longOnes.length, 'bullet') + ' on slide ' + x.n + (longOnes.length === 1 ? ' runs' : ' run') + ' past ' + bulletLimit + ' words, e.g. "' + clip(longOnes[0].text, 70) + '".', 'Make each bullet one idea in one line; lead with the point.');
        if (x.bodyParas.some(function (p) { return p.level >= 2; })) add('deep-bullets', 'low', x.n, '', 'Slide ' + x.n + ' has bullets three levels deep, which reads as an essay rather than a slide.', 'Flatten to two levels, or turn the sub-points into a table.');
        if (live && x.smallText > 0) add('small-text', 'low', x.n, '', plural(x.smallText, 'line') + ' of body text on slide ' + x.n + (x.smallText === 1 ? ' is' : ' are') + ' set below 12 pt, too small to read from the back of a room.', 'Use 14 pt or more for anything the audience must read, or move it to the notes.');
      }
      // Figures need a source
      var tableFigs = x.figTables.filter(function (f) { return f.unit !== 'year'; }).length;
      var bodyFigs = x.figBody.filter(function (f) { return f.unit !== 'year' && f.where === 'body'; }).length;
      var hasSource = x.sources.length > 0 || /\bsources?\b/i.test(x.notes) || x.role === 'summary' || x.inAppendix;
      if (!hasSource && (x.charts > 0 || tableFigs >= 2)) {
        add('no-source', 'medium', x.n, '', 'Slide ' + x.n + ' shows ' + (x.charts ? (x.charts === 1 ? 'a chart' : x.charts + ' charts') : 'a table of figures') + ' with no source line.', 'Add "Source: ..." under the exhibit: where the data came from and when.');
      } else if (!hasSource && bodyFigs >= 3 && x.role !== 'recommendation' && x.role !== 'nextsteps') {
        // a recommendation or a plan quotes figures proved elsewhere, or its own targets
        add('no-source', 'low', x.n, '', 'Slide ' + x.n + ' quotes ' + bodyFigs + ' figures but says nowhere where they come from.', 'Add a source line, even if it is "Team analysis of the 2026 survey".');
      }
      // The title and the chart should tell the same story
      var chartClaim = chartCheck(x);
      if (chartClaim) { x.chartClaim = true; add('chart-claim', 'high', x.n, chartClaim.key, chartClaim.message, chartClaim.fix); }
    });

    // Figures in a title should be visible on the slide
    var everywhere = [], inSummary = [];
    info.forEach(function (x) {
      x.figBody.concat(x.figTables).forEach(function (f) { (x.role === 'summary' ? inSummary : everywhere).push({ f: f, n: x.n }); });
    });
    info.forEach(function (x) {
      if (!x.presented || STRUCTURAL[x.role]) return;
      x.figTitle.forEach(function (f) {
        if (x.chartClaim && (f.unit === 'pct' || f.unit === 'mult')) return;
        if (f.unit === 'year' || f.unit === 'bps' || f.unit === 'pp') return;
        if (f.unit === 'num' && !f.scaleWord && Math.abs(f.value) <= 12 && !f.decimals) return;
        if (figureOnSlide(f, x)) return;
        var elsewhere = everywhere.filter(function (e) { return e.n !== x.n && sameFigure(f, e.f); }).map(function (e) { return e.n; });
        if (elsewhere.length) add('title-figure', 'low', x.n, f.text, 'The title figure ' + f.text + ' is not on slide ' + x.n + ' itself; it appears on ' + (elsewhere.length === 1 ? 'slide ' : 'slides ') + listSlides(uniq(elsewhere)) + '.', 'Show it on this slide too (a callout or the chart label), so the title is proved where it is claimed.');
        else {
          var summaryOnly = inSummary.some(function (e) { return e.n !== x.n && sameFigure(f, e.f); });
          add('title-figure', f.unit === 'num' && !f.scaleWord ? 'low' : 'medium', x.n, f.text, 'The title figure ' + figWord(f, x.title) + (summaryOnly ?
            ' appears only in the executive summary: no slide shows where it comes from.' :
            ' cannot be traced: it is not in the body, a table, a chart or the notes of any slide.'), 'Show where it comes from: put the number and its source on the slide.');
        }
      });
    });
  }

  // a plain number with the word after it in the title ("14 months"), so the message reads
  function figWord(f, title) {
    if (f.unit !== 'num' || f.scaleWord) return f.text;
    var i = title.indexOf(f.text);
    if (i < 0) return f.text;
    var m = /^[ \u00a0]+([A-Za-z][A-Za-z'-]*)/.exec(title.slice(i + f.text.length));
    return m && !STOP[m[1].toLowerCase()] ? f.text + ' ' + m[1] : f.text;
  }

  function sameFigure(a, b) {
    if (a.unit !== b.unit) return false;
    return Math.abs(a.value - b.value) <= Math.max(a.tol, b.tol) + 1e-9 * Math.abs(b.value);
  }

  function figureOnSlide(f, x) {
    var pool = x.figBody.concat(x.figTables, x.figNotes);
    for (var i = 0; i < pool.length; i++) {
      var g = pool[i];
      if (g.unit === f.unit || g.unit === 'num' || f.unit === 'num') {
        if (Math.abs(g.value - f.value) <= Math.max(g.tol, f.tol) + 1e-9 * Math.abs(f.value)) return true;
        if (g.unit === 'num' && f.unit !== 'pct' && f.unit !== 'pp') {
          var scales = [1e3, 1e6, 1e9];
          for (var k = 0; k < scales.length; k++) if (Math.abs(g.value * scales[k] - f.value) <= f.tol + 1e-9 * Math.abs(f.value)) return true;
        }
      }
    }
    var charts = x.raw.charts;
    for (var c = 0; c < charts.length; c++) {
      for (var sI = 0; sI < charts[c].series.length; sI++) {
        var ser = charts[c].series[sI];
        for (var ci = 0; ci < ser.cats.length; ci++) {
          var catFigs = findNumbers(ser.cats[ci]);
          for (var cf = 0; cf < catFigs.length; cf++) if (catFigs[cf].unit !== 'year' && sameFigure(f, catFigs[cf])) return true;
        }
        for (var v = 0; v < ser.vals.length; v++) {
          var val = ser.vals[v];
          if (val === null || val === undefined) continue;
          var cands = f.unit === 'pct' || f.unit === 'pp' ? [val, val * 100] : [val, val * 1e3, val * 1e6, val * 1e9];
          for (var q = 0; q < cands.length; q++) if (Math.abs(cands[q] - f.value) <= f.tol + 1e-9 * Math.abs(f.value)) return true;
        }
        if (f.unit === 'pct') {
          var ch = chartSeriesChange(ser);
          if (ch) { ch.series = ser.name; if (pctFits(f, ch, x.title)) return true; }
        }
      }
    }
    return false;
  }

  // categories that are consecutive years, so the average step is a yearly rate
  function yearly(change) {
    var a = String(change.from).trim(), b = String(change.to).trim();
    return /^\d{4}$/.test(a) && /^\d{4}$/.test(b) && parseInt(b, 10) - parseInt(a, 10) === change.steps;
  }

  function chartCheck(x) {
    var t = x.title;
    if (!t || !x.raw.charts.length) return null;
    var up = GROWTH_UP.test(t), down = GROWTH_DOWN.test(t);
    if (!up && !down) return null;
    var pcts = x.figTitle.filter(function (f) { return f.unit === 'pct'; });
    var mult = /\bdoubl/i.test(t) ? 2 : /\btripl/i.test(t) ? 3 : /\bhalv/i.test(t) ? 0.5 : 0;
    // every line and bar series on the slide; the ones the title names are the ones it talks about
    var inTitle = dict();
    contentStems(t).forEach(function (w) { inTitle[w] = true; });
    var all = [];
    x.raw.charts.forEach(function (ch) {
      if (ch.type === 'pie' || ch.type === 'doughnut' || ch.type === 'planned') return;
      ch.series.forEach(function (se) {
        var cc = chartSeriesChange(se);
        if (!cc) return;
        cc.series = se.name;
        cc.named = contentStems(se.name || '').some(function (w) { return inTitle[w]; });
        all.push(cc);
      });
    });
    if (!all.length) return null;
    var named = all.filter(function (c) { return c.named; });
    var cands = named.length ? named : all;
    var change = cands[0];
    var span = change.from && change.to ? ' from ' + change.from + ' to ' + change.to : '';
    var base = 'the chart\'s ' + (change.series ? '"' + change.series + '" ' : '') + 'figures ' + (change.change >= 0 ? 'rise ' : 'fall ') + fmtPct(Math.abs(change.change)) + span;
    var actual = base + (change.cagr !== null && change.steps > 1 ? ' (' + fmtPct(Math.abs(change.cagr)) + (yearly(change) ? ' a year' : ' a period') + ' on average)' : '');
    // the way it moves is wrong only when no series the title could mean goes that way
    if (up && !down && cands.every(function (c) { return c.change < 0; })) return { key: 'direction', message: 'The title says up, but ' + actual + '.', fix: 'Check which way the data goes, and that the chart shows the series the title talks about.' };
    if (down && !up && !mult && cands.every(function (c) { return c.change > 0; })) return { key: 'direction', message: 'The title says down, but ' + actual + '.', fix: 'Check which way the data goes, and that the chart shows the series the title talks about.' };
    if (mult) {
      if (cands.some(function (c) { return Math.abs(c.ratio - mult) / mult <= 0.1; })) return null;
      return { key: 'mult', message: 'The title says ' + (mult === 2 ? 'doubled' : mult === 3 ? 'tripled' : 'halved') + ', but ' + base + ' (' + fixed(change.ratio, 2) + ' times).', fix: 'Use the multiple the chart shows, or check the data.' };
    }
    if (!pcts.length) return null;
    var ok = pcts.some(function (f) { return cands.some(function (c) { return pctFits(f, c, t); }); });
    if (ok) return null;
    return { key: pcts[0].text, message: 'The title says ' + pcts[0].text + ', but ' + actual + '.', fix: 'Make the title and the chart agree: fix the figure, say whether it is total or yearly growth (or percentage points), or chart the series the title means.' };
  }

  // A title percentage agrees with a series when it is the total or average change; the latest
  // step, when the title names the latest period ("grew 25% in 2026"); for a chart of percentages,
  // the change in points; or the level the title says the series moved to or from ("rose to
  // 81%", "from 12% to 18%", "reaching 64%").
  function pctFits(f, c, title) {
    var v = Math.abs(f.value), tol = f.tol + 0.5;
    var near = function (w) { return Math.abs(v - w) <= tol || Math.abs(v - w * 100) <= tol; };
    if (Math.abs(v - Math.abs(c.change)) <= tol) return true;
    if (c.cagr !== null && Math.abs(v - Math.abs(c.cagr)) <= tol) return true;
    if (c.prev !== null && c.prev !== 0 && namesPeriod(title, c.to) && Math.abs(v - Math.abs((c.last / c.prev - 1) * 100)) <= tol) return true;
    // a chart of percentages: "up 3%" may mean three points
    if (isPctSeries(c) && near(Math.abs(c.last - c.first))) return true;
    var level = saysLevel(f, title);
    return level === 'from' ? near(c.first) : level === 'to' ? near(c.last) : false;
  }
  function isPctSeries(c) {
    return /%|\bper ?cent/i.test(c.series || '') || (c.first >= 0 && c.first <= 1 && c.last >= 0 && c.last <= 1);
  }
  // "to 81%", "to a record 34%", "reaching 64%", "now 81%" (the end); "from 12%" (the start)
  var LEVEL_BEFORE_RE = /\b(from|to|at|reach|reaches|reached|reaching|now|hit|hits|hitting)\s+((a|an|the)\s+)?((record|new|high|low|nearly|almost|about|around|over|under|just|roughly|some|only|below|above|more than|less than|fewer than)\s+){0,2}$/i;
  function saysLevel(f, title) {
    var t = String(title || ''), i = t.indexOf(f.text);
    if (i < 0) return '';
    var m = LEVEL_BEFORE_RE.exec(t.slice(Math.max(0, i - 40), i));
    return m ? (m[1].toLowerCase() === 'from' ? 'from' : 'to') : '';
  }
  function namesPeriod(title, cat) {
    var w = norm(String(cat || '')).toLowerCase();
    return !!w && (' ' + words(title || '').join(' ').toLowerCase() + ' ').indexOf(' ' + w + ' ') >= 0;
  }

  function numberChecks(info, add) {
    // The same metric quoted with different values on different slides
    var groups = dict();
    info.forEach(function (x) {
      if (x.hidden) return;
      x.figTitle.concat(x.figBody).forEach(function (f) {
        if (!f.anchor || f.range || f.unit === 'year' || f.unit === 'bps') return;
        if (f.where === 'source') return;
        if (f.unit === 'num' && !f.scaleWord && Math.abs(f.value) < 100) return;
        var key = f.anchor + '|' + f.unit;
        (groups[key] = groups[key] || []).push({ f: f, n: x.n });
      });
    });
    Object.keys(groups).sort().forEach(function (key) {
      var list = groups[key].slice().sort(function (a, b) { return (a.f.value - b.f.value) || (a.n - b.n); });
      var clusters = [];
      list.forEach(function (it) {
        var last = clusters[clusters.length - 1];
        if (last && sameFigure(last.items[0].f, it.f)) last.items.push(it);
        else clusters.push({ items: [it] });
      });
      if (clusters.length < 2) return;
      var pairs = [];
      for (var i = 0; i < clusters.length; i++) {
        for (var j = i + 1; j < clusters.length; j++) {
          var A = clusters[i], B = clusters[j];
          var lo = Math.abs(A.items[0].f.value), hi = Math.abs(B.items[0].f.value);
          if (Math.min(lo, hi) === 0 || Math.max(lo, hi) / Math.min(lo, hi) > 1.5) continue;
          var clash = A.items.some(function (a) {
            return B.items.some(function (b) {
              if (a.n === b.n) return false;
              if (a.f.years.length && b.f.years.length && !a.f.years.some(function (y) { return b.f.years.indexOf(y) >= 0; })) return false;
              if (a.f.unit === 'pct' && jaccard(a.f.ctx, b.f.ctx) < 0.34) return false;
              return true;
            });
          });
          if (clash) pairs.push([i, j]);
        }
      }
      if (!pairs.length) return;
      var involved = uniq([].concat.apply([], pairs));
      var parts = involved.map(function (ci) {
        var c = clusters[ci];
        return c.items[0].f.text + ' (' + (uniq(c.items.map(function (it) { return it.n; })).length === 1 ? 'slide ' : 'slides ') + listSlides(uniq(c.items.map(function (it) { return it.n; }))) + ')';
      });
      var slides = uniq([].concat.apply([], involved.map(function (ci) { return clusters[ci].items.map(function (it) { return it.n; }); }))).sort(function (a, b) { return a - b; });
      var inTitle = involved.some(function (ci) { return clusters[ci].items.some(function (it) { return it.f.where === 'title'; }); });
      var word = clusters[involved[0]].items[0].f.anchorWord || key.split('|')[0];
      var detail = {
        key: key, metric: word,
        values: involved.map(function (ci) {
          return { text: clusters[ci].items[0].f.text, slides: uniq(clusters[ci].items.map(function (it) { return it.n; })).sort(function (a, b) { return a - b; }) };
        })
      };
      add('figure-mismatch', inTitle ? 'high' : 'medium', null, key, 'The ' + word + ' figure changes across the deck: ' + parts.join(', ') + '.',
        'Decide which is right and use it everywhere; if they are different measures (a different year or scope), say so in the wording.', slides, detail);
    });

    // Shares that should add to 100%
    info.forEach(function (x) {
      if (x.hidden) return;
      x.raw.charts.forEach(function (ch) {
        if (ch.type !== 'pie' && ch.type !== 'doughnut') return;
        ch.series.forEach(function (ser) {
          var vals = ser.vals.filter(function (v) { return v !== null && v !== undefined; });
          if (vals.length < 2 || vals.some(function (v) { return v < 0; })) return;
          var sum = vals.reduce(function (a, b) { return a + b; }, 0);
          var asPct = sum >= 85 && sum <= 115 ? sum : sum >= 0.85 && sum <= 1.15 ? sum * 100 : null;
          if (asPct !== null && Math.abs(asPct - 100) > 1.5) add('shares-total', 'medium', x.n, 'chart-' + (ser.name || ''), 'The slices of the pie chart on slide ' + x.n + ' add up to ' + fmtPct(asPct) + ', not 100%.', 'Check for a missing "Other" slice or a typo in one share.');
        });
      });
      x.raw.tables.forEach(function (t, ti) {
        var width = 0;
        t.rows.forEach(function (r) { if (r.length > width) width = r.length; });
        for (var c = 0; c < width; c++) {
          var vals = [];
          t.rows.forEach(function (r) {
            var cellText = norm(r[c] || '');
            if (!/^[+-]?\d+(\.\d+)?\s?%$/.test(cellText)) return;
            if (/total|all/i.test(r[0] || '') && c > 0) return;
            vals.push(Number(cellText.replace(/[%\s+]/g, '')));
          });
          if (vals.length < 3) continue;
          var sum = vals.reduce(function (a, b) { return a + b; }, 0);
          if (sum >= 85 && sum <= 115 && Math.abs(sum - 100) > 1.5) {
            var head = norm((t.rows[0] || [])[c] || '');
            add('shares-total', 'medium', x.n, 'table-' + ti + '-' + c, 'The percentages in the ' + (head ? '"' + head + '" column' : 'table') + ' on slide ' + x.n + ' add up to ' + fmtPct(sum) + ', not 100%.', 'Check for a missing row or a typo; if rounding, say "may not add to 100% due to rounding".');
          }
        }
      });
    });

    // Two currencies, and millions written different ways
    var currencies = dict(), scales = { million: dict(), billion: dict() };
    info.forEach(function (x) {
      if (x.hidden) return;
      x.figTitle.concat(x.figBody, x.figTables).forEach(function (f) {
        if (/^(GBP|USD|EUR|SGD)$/.test(f.unit)) (currencies[f.unit] = currencies[f.unit] || []).push(x.n);
        if (/^(m|mn|million)$/.test(f.scaleWord)) (scales.million[f.scaleWord] = scales.million[f.scaleWord] || []).push(x.n);
        if (/^(b|bn|billion)$/.test(f.scaleWord)) (scales.billion[f.scaleWord] = scales.billion[f.scaleWord] || []).push(x.n);
      });
    });
    var curNames = { GBP: 'pounds', USD: 'dollars', EUR: 'euros', SGD: 'Singapore dollars' };
    var cur = Object.keys(currencies).sort();
    if (cur.length >= 2) {
      add('currency-mix', 'low', null, cur.join('-'), 'Figures are in ' + cur.map(function (c) { return curNames[c] + ' (' + (uniq(currencies[c]).length === 1 ? 'slide ' : 'slides ') + listSlides(uniq(currencies[c])) + ')'; }).join(' and ') + '.',
        'Use one currency, or label the conversion and rate where you switch.', uniq([].concat.apply([], cur.map(function (c) { return currencies[c]; }))));
    }
    ['million', 'billion'].forEach(function (kind) {
      var forms = Object.keys(scales[kind]).sort();
      if (forms.length >= 2) add('scale-style', 'low', null, kind, kind.charAt(0).toUpperCase() + kind.slice(1) + 's are written as ' + forms.map(function (f) { return '"' + f + '" (' + listSlides(uniq(scales[kind][f])) + ')'; }).join(', ') + '.',
        'Pick one style (for example "m" and "bn") and use it on every slide.', uniq([].concat.apply([], forms.map(function (f) { return scales[kind][f]; }))));
    });
  }

  var KNOWN_ACRONYMS = setOf('UK US USA EU UN AI ML CEO CFO COO CTO CMO CIO HR IT PR OK TV PC PDF FAQ KPI KPIS ROI GDP VAT NHS BBC CV MBA PHD ' +
    'Q1 Q2 Q3 Q4 H1 H2 FY YOY YTD MOM B2B B2C SME SMES API APIS SAAS CRM ERP ESG CO2 NPV IRR EBITDA P&L Q&A AM PM GMT BST UTC USD GBP EUR SGD ' +
    'ID URL SMS GPS LED UX UI MVP PLC LTD INC NGO GCSE A-LEVEL UCAS LLM LLMS GPT NB PS AKA ETC TBC TBD DIY CEOS II III IV VI VII VIII IX XI XII');

  function termChecks(info, add) {
    var defined = dict(), uses = dict();
    var allText = [];
    info.forEach(function (x) {
      if (x.hidden) return;
      var texts = [x.title].concat(x.raw.paras.map(function (p) { return p.text; }));
      x.raw.tables.forEach(function (t) { t.rows.forEach(function (r) { texts = texts.concat(r); }); });
      texts.forEach(function (t) { allText.push({ t: t, n: x.n }); });
      if (x.notes) allText.push({ t: x.notes, n: x.n, notes: true });
    });
    allText.forEach(function (e) {
      var t = e.t;
      var re = /\(([A-Z][A-Za-z0-9&]{1,6})\)|\b([A-Z][A-Z0-9&]{1,6})s?\s*(?:\(|:|=|\s-\s)\s*[A-Za-z]/g, m;
      while ((m = re.exec(t))) defined[(m[1] || m[2]).toUpperCase().replace(/S$/, '')] = true;
      if (e.notes) return;
      var letters = t.replace(/[^A-Za-z]/g, '');
      var upper = t.replace(/[^A-Z]/g, '');
      if (letters.length >= 12 && upper.length / letters.length > 0.6) return;
      var wr = /(^|[^A-Za-z0-9&])([A-Z][A-Z0-9&]{1,5})(s?)(?![A-Za-z0-9&])/g;
      while ((m = wr.exec(t))) {
        var a = m[2];
        // a module or course code such as MN2031 is not an acronym
        if (!/[A-Z].*[A-Z]/.test(a) || /^[A-Z]\d+$/.test(a) || /^[A-Z]+\d{2,}$/.test(a) || /^X+$/.test(a)) continue;
        if (KNOWN_ACRONYMS[a] || KNOWN_ACRONYMS[a + m[3].toUpperCase()]) continue;
        (uses[a] = uses[a] || []).push(e.n);
      }
    });
    Object.keys(uses).sort().forEach(function (a) {
      if (defined[a] || defined[a.replace(/S$/, '')]) return;
      var ns = uniq(uses[a]).sort(function (x, y) { return x - y; });
      add('acronym', 'low', null, a, '"' + a + '" is used on ' + (ns.length === 1 ? 'slide ' : 'slides ') + listSlides(ns) + ' but never spelt out.',
        'Spell it out the first time it appears, with the short form in brackets after it, or add a glossary to the appendix.', ns);
    });

    // The same word spelt two ways (e-bike and ebike, organisation and organization)
    var forms = dict();
    allText.forEach(function (e) {
      if (e.notes) return;
      words(e.t).forEach(function (w) {
        if (w.length < 4 || /^\d/.test(w)) return;
        var low = w.toLowerCase();
        var key = low.replace(/-/g, '').replace(/yz(e|ed|es|ing)$/, 'ys$1').replace(/iz(e|ed|es|ing|ation|ations)$/, 'is$1')
          .replace(/(colo|behavio|favo|labo|neighbo|hono|harbo)r/, '$1ur').replace(/(cent|met|theat|fib)er(s?)$/, '$1re$2');
        var surface = /[A-Z]/.test(w.slice(1)) && !/^[A-Z0-9&-]+$/.test(w) ? w : low;
        var f = forms[key] = forms[key] || dict();
        (f[surface] = f[surface] || []).push(e.n);
      });
    });
    Object.keys(forms).sort().forEach(function (key) {
      var f = forms[key];
      var variants = Object.keys(f).sort();
      if (variants.length < 2) return;
      var lowers = uniq(variants.map(function (v) { return v.toLowerCase(); }));
      var caseOnly = lowers.length === 1;
      if (caseOnly && variants.every(function (v) { return !/[A-Z]/.test(v.slice(1)); })) return;
      var ns = uniq([].concat.apply([], variants.map(function (v) { return f[v]; }))).sort(function (a, b) { return a - b; });
      add('spelling', 'low', null, key, 'Spelt ' + variants.map(function (v) { return '"' + v + '" (' + listSlides(uniq(f[v])) + ')'; }).join(' and ') + '.',
        'Choose one spelling and use it throughout' + (/is(e|ed|es|ing|ation)/.test(key) ? '; British English uses -ise.' : '.'), ns);
    });
  }

  // ------------------------------------------------------------------
  // Timing: how long each slide takes, who speaks when, what to cut
  // ------------------------------------------------------------------
  var ROLE_SECONDS = { title: 20, agenda: 25, divider: 8, summary: 60, recommendation: 50, nextsteps: 30, close: 10, content: 40 };

  function slideSeconds(x, s) {
    if (!x.presented) return 0;
    if (x.notesWords >= 15) {
      var fromNotes = roundHalfUp(x.notesWords / s.wpm * 60) + 5;
      return CONTENTISH[x.role] ? Math.max(20, fromNotes) : fromNotes;
    }
    var base = ROLE_SECONDS[x.role] !== undefined ? ROLE_SECONDS[x.role] : 40;
    return roundHalfUp(Math.min(240, base + x.words * 0.3 + 15 * (x.charts + x.tables + x.plannedCharts)));
  }

  function planTiming(info, sections, s) {
    var rows = [];
    var sectionStart = dict();
    sections.forEach(function (sc) { sectionStart[sc.slides[0]] = true; });
    info.forEach(function (x) {
      x.secs = slideSeconds(x, s);
      if (x.presented) rows.push({ n: x.n, title: x.title, role: x.role, secs: x.secs, fromNotes: x.notesWords >= 15, sectionStart: !!sectionStart[x.n], section: x.sectionName || '' });
    });
    var total = rows.reduce(function (a, r) { return a + r.secs; }, 0);
    var limit = s.minutes * 60;
    var cuts = [];
    if (total > limit * 1.05) {
      var cand = info.filter(function (x) { return x.presented && x.role === 'content'; }).slice();
      var weak = function (x) { return x.verdict === 'action' ? 1 : 0; };
      cand.sort(function (a, b) { return (weak(a) - weak(b)) || ((a.backed ? 1 : 0) - (b.backed ? 1 : 0)) || (b.secs - a.secs) || (a.n - b.n); });
      var over = total - limit;
      for (var i = 0; i < cand.length && over > 0; i++) { cuts.push({ n: cand[i].n, secs: cand[i].secs, title: cand[i].title }); over -= cand[i].secs; }
    }
    var fromDeck = !s.speakers.length && info.some(function (x) { return x.presented && x.speaker; });
    var speakers = fromDeck ? speakersFromDeck(rows, info) : splitSpeakers(rows, s.speakers);
    var clock = 0;
    rows.forEach(function (r) { r.start = clock; clock += r.secs; });
    return { rows: rows, total: total, limit: limit, over: total - limit, cuts: cuts, speakers: speakers, speakersFromDeck: fromDeck, fromNotes: rows.filter(function (r) { return r.fromNotes; }).length };
  }

  // a deck with section breaks after its first slide, where a handover can fall
  function hasSectionBreaks(rows) { return rows.some(function (r, i) { return i > 0 && r.sectionStart; }); }

  // The Speaker column of a ghost-deck CSV, used when no presenters are set: a blank carries
  // on the name before it, and anyone who speaks twice is counted once with both parts.
  function speakersFromDeck(rows, info) {
    var byN = dict();
    info.forEach(function (x) { if (x.speaker) byN[x.n] = x.speaker; });
    var cur = '';
    for (var i = 0; i < rows.length && !cur; i++) if (own(byN, rows[i].n)) cur = byN[rows[i].n];
    var sections = hasSectionBreaks(rows), out = [], idx = dict();
    rows.forEach(function (r, j) {
      var name = own(byN, r.n) ? byN[r.n] : cur;
      var handover = j > 0 && name !== cur;
      cur = name;
      r.speaker = name;
      if (!own(idx, name)) { idx[name] = out.length; out.push({ name: name, slides: [], secs: 0, handoverMidSection: false }); }
      var sp = out[idx[name]];
      sp.slides.push(r.n);
      sp.secs += r.secs;
      if (handover && sections && !r.sectionStart) sp.handoverMidSection = true;
    });
    return out;
  }

  function splitSpeakers(rows, names) {
    var k = Math.min(names.length, rows.length);
    if (k <= 1) {
      var only = { name: names[0] || '', slides: rows.map(function (r) { return r.n; }), secs: rows.reduce(function (a, r) { return a + r.secs; }, 0) };
      rows.forEach(function (r) { r.speaker = only.name; });
      return names.length ? [only] : [];
    }
    var n = rows.length, pre = [0];
    rows.forEach(function (r, i) { pre[i + 1] = pre[i] + r.secs; });
    // handing over at a section break is worth up to 20 s of imbalance, when there are sections
    var sections = hasSectionBreaks(rows), PEN = sections ? 20 : 0;
    var dp = [], choice = [];
    for (var j = 0; j <= k; j++) { dp.push([]); choice.push([]); }
    for (var i = 1; i <= n; i++) dp[1][i] = pre[i];
    for (j = 2; j <= k; j++) {
      for (i = j; i <= n; i++) {
        var best = Infinity, bestP = -1;
        for (var p = j - 1; p <= i - 1; p++) {
          if (dp[j - 1][p] === undefined) continue;
          var load = Math.max(dp[j - 1][p], pre[i] - pre[p]) + (rows[p].sectionStart ? 0 : PEN);
          if (load < best) { best = load; bestP = p; }
        }
        dp[j][i] = best; choice[j][i] = bestP;
      }
    }
    var cutsAt = [], at = n;
    for (j = k; j >= 2; j--) { var pp = choice[j][at]; cutsAt.unshift(pp); at = pp; }
    var bounds = [0].concat(cutsAt, [n]);
    var out = [];
    for (var q = 0; q < k; q++) {
      var part = rows.slice(bounds[q], bounds[q + 1]);
      part.forEach(function (r) { r.speaker = names[q]; });
      out.push({ name: names[q], slides: part.map(function (r) { return r.n; }), secs: pre[bounds[q + 1]] - pre[bounds[q]], handoverMidSection: sections && q > 0 && !rows[bounds[q]].sectionStart });
    }
    return out;
  }

  function timingChecks(info, timing, s, add) {
    if (s.mode !== 'live') return;
    var limit = timing.limit;
    if (!timing.rows.length) return;
    if (timing.total > limit * 1.05) {
      add('over-time', 'high', null, '', 'At the pace estimated, the deck takes about ' + fmtDuration(timing.total) + ' for ' + aOrAn(fmtDuration(limit)) + ' ' + fmtDuration(limit) + ' slot: ' + fmtDuration(timing.total - limit) + ' over.',
        timing.cuts.length ? 'Move ' + (timing.cuts.length === 1 ? 'slide ' : 'slides ') + listSlides(timing.cuts.map(function (c) { return c.n; })) + ' to the appendix (titles that make no point go first, then slides the executive summary does not lean on), or cut words from the notes.' : 'Cut words from the notes or move detail to the appendix.');
    } else if (timing.total < limit * 0.6 && limit >= 300) {
      add('under-time', 'low', null, '', 'The deck takes about ' + fmtDuration(timing.total) + ' of ' + aOrAn(fmtDuration(limit)) + ' ' + fmtDuration(limit) + ' slot, leaving a lot of time unused.', 'Fine if you want long questions; otherwise add the evidence a sceptic would ask for.');
    }
    timing.rows.forEach(function (r) {
      if (r.secs > Math.max(90, limit * 0.2) && r.role !== 'title') add('slide-hog', 'low', r.n, '', 'Slide ' + r.n + ' takes about ' + fmtDuration(r.secs) + ', ' + fmtPct(r.secs / limit * 100) + ' of the slot.', 'Split it into two slides with one point each, or trim the notes.');
    });
    var content = info.filter(function (x) { return x.presented && CONTENTISH[x.role]; });
    var withNotes = content.filter(function (x) { return x.notesWords > 0; });
    if (content.length >= 4 && withNotes.length >= content.length * 0.4 && withNotes.length < content.length) {
      var missing = content.filter(function (x) { return x.notesWords === 0; }).map(function (x) { return x.n; });
      add('notes-gap', 'low', null, '', plural(missing.length, 'content slide') + ' (' + listSlides(missing) + ')' + (missing.length === 1 ? ' has' : ' have') + ' no speaker notes, while the rest do, so whoever presents them is improvising and their timing is a guess.', 'Write a few lines of notes for each, even just the three things to say.', missing);
    }
  }

  // ------------------------------------------------------------------
  // Help rewriting a label into a point, from the slide's own words
  // ------------------------------------------------------------------
  function titleHelp(deck, n) {
    var sl = null;
    deck.slides.forEach(function (x) { if (x.n === n) sl = x; });
    if (!sl) return { lines: [], figures: [] };
    var lines = sl.paras.filter(function (p) {
      var w = countWords(p.text);
      return (p.kind === 'body' || p.kind === 'smartart') && w >= 5 && w <= 24 && looksLikePoint(p.text);
    }).map(function (p) {
      return { text: p.text.replace(/[.;:]+$/, ''), figures: findNumbers(p.text).filter(function (f) { return f.unit !== 'year'; }).length };
    });
    lines.sort(function (a, b) { return (b.figures - a.figures) || (countWords(a.text) - countWords(b.text)); });
    // each figure with the words that follow it, as written ("18% of subscribers")
    var figures = [];
    sl.paras.forEach(function (p) {
      if (p.kind === 'source' || p.kind === 'note') return;
      findNumbers(p.text).forEach(function (f) {
        if (f.unit === 'year' || f.range) return;
        var next = /^\s+([^\s,.;:()]+)(?:\s+([^\s,.;:()]+))?/.exec(p.text.slice(f.end));
        var tail = '';
        if (next) {
          var w1 = next[1], w2 = next[2] || '', l1 = w1.toLowerCase(), stop2 = !w2 || STOP[w2.toLowerCase()] || /^\d/.test(w2);
          if (/^(of|per|a|an)$/.test(l1)) tail = stop2 ? '' : ' ' + w1 + ' ' + w2;
          else if (!STOP[l1] && !/^\d/.test(w1)) tail = ' ' + w1 + (stop2 ? '' : ' ' + w2);
        }
        var phrase = norm(f.text + tail);
        if (figures.indexOf(phrase) < 0) figures.push(phrase);
      });
    });
    return { lines: lines.slice(0, 3).map(function (l) { return l.text; }), figures: figures.slice(0, 6) };
  }

  // ------------------------------------------------------------------
  // Outputs
  // ------------------------------------------------------------------
  function csvCell(v) {
    var s = v === null || v === undefined ? '' : String(v);
    if (/^[=+@]/.test(s) || /^-[^0-9]/.test(s)) s = "'" + s;
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function csvLine(cells) { return cells.map(csvCell).join(','); }

  var STATUS_LABEL = { open: 'Open', fixed: 'Fixed', fine: 'Fine as it is' };
  var AREA_LABEL = { storyline: 'Storyline', slide: 'Slide', numbers: 'Numbers and words', timing: 'Timing' };
  var SEV_LABEL = { high: 'Fix first', medium: 'Fix', low: 'Consider' };

  function markOf(marks, id) {
    var m = own(marks, id) ? marks[id] : null;
    return { status: m && own(STATUS_LABEL, m.status) ? m.status : 'open', note: m && m.note ? String(m.note) : '' };
  }

  function issuesCsv(analysis, marks) {
    var lines = [csvLine(['Slide', 'Priority', 'Area', 'Check', 'Issue', 'Suggested fix', 'Status', 'Note'])];
    analysis.issues.forEach(function (it) {
      var m = markOf(marks, it.id);
      lines.push(csvLine([it.slide ? it.slide : (it.slides.length ? listSlides(it.slides) : 'Whole deck'), SEV_LABEL[it.severity], AREA_LABEL[it.area], it.label, it.message, it.fix, STATUS_LABEL[m.status], m.note]));
    });
    return lines.join('\r\n') + '\r\n';
  }

  function effectiveTitle(analysis, newTitles, n) {
    var t = newTitles && newTitles[n] ? norm(newTitles[n]) : '';
    if (t) return t;
    var x = analysis.slides.filter(function (s) { return s.n === n; })[0];
    return x ? x.title : '';
  }

  var VERDICT_NOTE = { label: 'label, not a point', question: 'question, not an answer', missing: 'no title' };

  // Slides by their number; numbers can skip when a slide's file is missing
  function slidesByN(analysis) {
    var map = dict();
    analysis.slides.forEach(function (s) { if (!(s.n in map)) map[s.n] = s; });
    return map;
  }

  // Content titles that make a point once the rewritten titles are counted
  function pointsWithNewTitles(analysis, newTitles) {
    var k = 0;
    analysis.slides.forEach(function (x) {
      if (!x.presented || (x.role !== 'content' && x.role !== 'recommendation')) return;
      var nt = newTitles && own(newTitles, x.n) ? norm(newTitles[x.n]) : '';
      if (nt ? looksLikePoint(nt) : x.verdict === 'action') k++;
    });
    return k;
  }

  function storylineMarkdown(analysis, newTitles) {
    var out = [];
    var name = analysis.deckTitle || analysis.deckName;
    out.push('# ' + name + ': storyline');
    out.push('');
    var sm = analysis.summary;
    var byN = slidesByN(analysis);
    out.push('Read title by title: ' + pointsWithNewTitles(analysis, newTitles) + ' of ' + sm.checkedTitles + ' content titles make a point. ' + sm.presented + ' slides presented' + (sm.appendix ? ', ' + sm.appendix + ' in the appendix' : '') + '.');
    analysis.sections.forEach(function (sc) {
      var shown = sc.slides.filter(function (n) { var x = byN[n]; return x && !x.hidden; });
      if (!shown.length) return;
      out.push('');
      out.push('## ' + (sc.name || 'Opening'));
      out.push('');
      shown.forEach(function (n) {
        var x = byN[n];
        var nt = newTitles && newTitles[n] ? norm(newTitles[n]) : '';
        var line = n + '. ' + (nt || x.title || '(no title)');
        if (!nt && VERDICT_NOTE[x.verdict]) line += ' _(' + VERDICT_NOTE[x.verdict] + ')_';
        if (nt) line += ' _(was: ' + (x.title || 'no title') + ')_';
        if (x.inAppendix) line += ' _(appendix)_';
        out.push(line);
      });
    });
    out.push('');
    out.push('## Read across');
    out.push('');
    out.push(analysis.storyline.flow.map(function (n) {
      var t = effectiveTitle(analysis, newTitles, n);
      return t ? (/[.!?]$/.test(t) ? t : t + '.') : '';
    }).filter(Boolean).join(' '));
    return out.join('\n') + '\n';
  }

  function execSummary(analysis, newTitles) {
    var byN = slidesByN(analysis);
    var flow = analysis.storyline.flow.map(function (n) { return byN[n]; });
    var recs = [], points = [], next = [];
    flow.forEach(function (x) {
      var t = effectiveTitle(analysis, newTitles, x.n);
      if (!t) return;
      var isPoint = (newTitles && newTitles[x.n]) ? looksLikePoint(t) : x.verdict === 'action';
      if (x.role === 'recommendation' && isPoint) recs.push(t);
      else if (x.role === 'nextsteps') next.push(t);
      else if (x.role === 'content' && isPoint) points.push(t);
    });
    var lines = [];
    if (recs.length) lines.push(recs[0].replace(/[.]$/, '') + '.');
    points.forEach(function (p) { lines.push('- ' + p.replace(/[.]$/, '') + '.'); });
    recs.slice(1).forEach(function (r) { lines.push('- ' + r.replace(/[.]$/, '') + '.'); });
    if (next.length && next.some(function (t) { return looksLikePoint(t); })) lines.push('Next: ' + next.filter(looksLikePoint)[0].replace(/^next steps?\s*[:\-]\s*/i, '').replace(/[.]$/, '') + '.');
    if (!lines.length) return '';
    return lines.join('\n') + '\n';
  }

  function runSheetCsv(analysis, newTitles) {
    var lines = [csvLine(['Start', 'Slide', 'Title', 'Speaker', 'Seconds', 'Ends at', 'Timed from'])];
    analysis.timing.rows.forEach(function (r) {
      lines.push(csvLine([fmtTime(r.start), r.n, effectiveTitle(analysis, newTitles, r.n), r.speaker || '', r.secs, fmtTime(r.start + r.secs), r.fromNotes ? 'Speaker notes' : 'Estimate']));
    });
    return lines.join('\r\n') + '\r\n';
  }

  function titleChanges(analysis, newTitles) {
    var out = [], byN = slidesByN(analysis);
    Object.keys(newTitles || {}).map(Number).sort(function (a, b) { return a - b; }).forEach(function (n) {
      var nt = norm(newTitles[n]);
      var x = byN[n];
      if (!nt || !x || nt === x.title) return;
      out.push('Slide ' + n + '\n  was: ' + (x.title || '(no title)') + '\n  now: ' + nt);
    });
    return out.join('\n\n') + (out.length ? '\n' : '');
  }

  // Write the new titles into a copy of the .pptx; everything else is copied byte for byte
  function retitlePptx(bytes, deck, newTitles) {
    var zip = readZip(bytes);
    var byPart = dict(), skipped = [], changed = [];
    deck.slides.forEach(function (sl) {
      var nt = newTitles && newTitles[sl.n] ? norm(newTitles[sl.n]) : '';
      if (!nt || nt === sl.title) return;
      if (!sl.titleEdit || !zip.byName[sl.titleEdit.part]) { skipped.push(sl.n); return; }
      (byPart[sl.titleEdit.part] = byPart[sl.titleEdit.part] || []).push({ edit: sl.titleEdit, title: nt, n: sl.n });
    });
    var replaced = dict();
    Object.keys(byPart).forEach(function (part) {
      var src = decodeText(zipData(zip, part));
      var edits = byPart[part].slice().sort(function (a, b) { return b.edit.from - a.edit.from; });
      edits.forEach(function (e) {
        var prefix = e.edit.prefix || 'a';
        var p = prefix ? prefix + ':' : '';
        var rPr = e.edit.rPr || '<' + p + 'rPr lang="en-GB" dirty="0"/>';
        var xml = '<' + p + 'p>' + (e.edit.pPr || '') + '<' + p + 'r>' + rPr + '<' + p + 't>' + escapeXml(e.title) + '</' + p + 't></' + p + 'r></' + p + 'p>';
        src = src.slice(0, e.edit.from) + xml + src.slice(e.edit.to);
        changed.push(e.n);
      });
      // The part is written back as UTF-8, so its declaration must say so
      src = src.replace(/^(\s*<\?xml[^>]*?\bencoding\s*=\s*["'])utf-16(?:le|be)?(["'])/i, '$1UTF-8$2');
      replaced[part] = encodeUtf8(src);
    });
    var files = zip.entries.map(function (en) {
      return replaced[en.name] ? { name: en.name, data: replaced[en.name] } : { name: en.name, entry: en, zip: zip };
    });
    return { bytes: writeZip(files), changed: changed.sort(function (a, b) { return a - b; }), skipped: skipped };
  }

  // ------------------------------------------------------------------
  // The review as PowerPoint comments: each open issue becomes a comment on
  // its slide, by an author called "Ghost deck review"
  // ------------------------------------------------------------------
  var REL_BASE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/';
  var CT_BASE = 'application/vnd.openxmlformats-officedocument.presentationml.';
  var NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main';
  var COMMENT_AUTHOR = 'Ghost deck review';

  function commentPlan(deck, analysis, marks) {
    var visible = deck.slides.filter(function (sl) { return !sl.hidden; });
    var first = visible.length ? visible[0].n : (deck.slides[0] ? deck.slides[0].n : null);
    var known = dict();
    deck.slides.forEach(function (sl) { known[sl.n] = true; });
    var per = dict(), order = [];
    analysis.issues.forEach(function (it) {
      if (markOf(marks, it.id).status !== 'open') return;
      var targets = it.slide ? [it.slide] : it.slides.length ? it.slides : [first];
      var text = SEV_LABEL[it.severity] + ': ' + it.label + '. ' + it.message + (it.fix ? ' Fix: ' + it.fix : '');
      targets.forEach(function (n) {
        if (n === null || !known[n]) return;
        if (!own(per, n)) { per[n] = []; order.push(n); }
        per[n].push(text);
      });
    });
    order.sort(function (a, b) { return a - b; });
    return order.map(function (n) { return { n: n, texts: per[n] }; });
  }

  function relsPathOf(part) { return dirOf(part) + '_rels/' + part.slice(dirOf(part).length) + '.rels'; }
  function relTarget(fromPart, toPart) {
    var a = dirOf(fromPart).split('/').filter(Boolean), b = toPart.split('/');
    var i = 0;
    while (i < a.length && i < b.length - 1 && a[i] === b[i]) i++;
    var up = [];
    for (var k = i; k < a.length; k++) up.push('..');
    return up.concat(b.slice(i)).join('/');
  }
  function freshRelId(src) {
    var used = dict(), re = /Id="([^"]*)"/g, m;
    while ((m = re.exec(src))) used[m[1]] = true;
    var k = 1;
    while (used['rIdGd' + k]) k++;
    return 'rIdGd' + k;
  }
  function addRel(src, id, type, target) {
    var rel = '<Relationship Id="' + id + '" Type="' + REL_BASE + type + '" Target="' + escapeXml(target) + '"/>';
    var at = src.lastIndexOf('</Relationships>');
    return at < 0 ? src : src.slice(0, at) + rel + src.slice(at);
  }
  function addOverride(src, part, type) {
    if (src.indexOf('PartName="/' + part + '"') >= 0) return src;
    var at = src.lastIndexOf('</Types>');
    return src.slice(0, at) + '<Override PartName="/' + escapeXml(part) + '" ContentType="' + CT_BASE + type + '"/>' + src.slice(at);
  }

  // bytes: a .pptx. Returns {bytes, changed: [slide numbers given titles], commented: [slide numbers], comments, skipped}
  function exportPptx(bytes, deck, analysis, opts) {
    opts = opts || {};
    var titled = { changed: [], skipped: [] };
    var b = bytes;
    if (opts.newTitles && Object.keys(opts.newTitles).length) { titled = retitlePptx(bytes, deck, opts.newTitles); b = titled.bytes; }
    if (!opts.comments) return { bytes: b, changed: titled.changed, skipped: titled.skipped, commented: [], comments: 0 };
    var zip = readZip(b);
    var plan = commentPlan(deck, analysis, opts.marks || {});
    var when = opts.when || '2026-01-01T00:00:00.000';
    var changed = dict(), added = [];
    function text(name) { return own(changed, name) ? changed[name] : decodeText(zipData(zip, name)); }
    function put(name, src) { if (!zip.byName[name] && !own(changed, name)) added.push(name); changed[name] = src; }
    var ct = text('[Content_Types].xml');
    // the author
    var authorsPart = 'ppt/commentAuthors.xml', authorId = 0, nextIdx = 1, authorsSrc;
    var presRels = 'ppt/_rels/presentation.xml.rels';
    if (zip.byName[authorsPart]) {
      authorsSrc = text(authorsPart);
      var doc = parseXml(authorsSrc), maxId = -1, mine = null;
      findAll(doc, 'cmAuthor').forEach(function (a) {
        var id = parseInt(a.attrs.id, 10);
        if (!isNaN(id) && id > maxId) maxId = id;
        if (a.attrs.name === COMMENT_AUTHOR && !mine) mine = a;
      });
      if (mine) { authorId = parseInt(mine.attrs.id, 10) || 0; nextIdx = (parseInt(mine.attrs.lastIdx, 10) || 0) + 1; }
      else {
        authorId = maxId + 1;
        var close = authorsSrc.lastIndexOf('</');
        authorsSrc = authorsSrc.slice(0, close) + '<p:cmAuthor xmlns:p="' + NS_P + '" id="' + authorId + '" name="' + COMMENT_AUTHOR + '" initials="GD" lastIdx="0" clrIdx="' + authorId + '"/>' + authorsSrc.slice(close);
      }
    } else {
      authorsSrc = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:cmAuthorLst xmlns:p="' + NS_P + '"><p:cmAuthor id="0" name="' + COMMENT_AUTHOR + '" initials="GD" lastIdx="0" clrIdx="0"/></p:cmAuthorLst>';
      var pr = text(presRels);
      put(presRels, addRel(pr, freshRelId(pr), 'commentAuthors', 'commentAuthors.xml'));
      ct = addOverride(ct, authorsPart, 'commentAuthors+xml');
    }
    var count = 0, commented = [];
    var used = dict();
    zip.entries.forEach(function (e) { used[e.name] = true; });
    plan.forEach(function (p) {
      var sl = null;
      deck.slides.forEach(function (x) { if (x.n === p.n) sl = x; });
      if (!sl || !sl.part || !zip.byName[sl.part]) return;
      var cms = p.texts.map(function (t, j) {
        return '<p:cm authorId="' + authorId + '" dt="' + escapeXml(when) + '" idx="' + (nextIdx++) + '"><p:pos x="' + (10 + 6 * j) + '" y="' + (10 + 96 * j) + '"/><p:text>' + escapeXml(t) + '</p:text></p:cm>';
      }).join('');
      var relsPath = relsPathOf(sl.part);
      var relsSrc = zip.byName[relsPath] || own(changed, relsPath) ? text(relsPath) : '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>';
      var existing = null;
      findAll(parseXml(relsSrc), 'Relationship').forEach(function (r) {
        if (!existing && /\/comments$/.test(r.attrs.Type || '') && r.attrs.TargetMode !== 'External') existing = resolvePath(sl.part, r.attrs.Target || '');
      });
      if (existing && (zip.byName[existing] || own(changed, existing))) {
        var cs = text(existing), at = cs.lastIndexOf('</');
        put(existing, cs.slice(0, at) + cms.replace(/<p:cm /g, '<p:cm xmlns:p="' + NS_P + '" ') + cs.slice(at));
      } else {
        var k = 1;
        while (used['ppt/comments/comment' + k + '.xml']) k++;
        var part = 'ppt/comments/comment' + k + '.xml';
        used[part] = true;
        put(part, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:cmLst xmlns:p="' + NS_P + '">' + cms + '</p:cmLst>');
        put(relsPath, addRel(relsSrc, freshRelId(relsSrc), 'comments', relTarget(sl.part, part)));
        ct = addOverride(ct, part, 'comments+xml');
      }
      count += p.texts.length;
      commented.push(p.n);
    });
    authorsSrc = authorsSrc.replace(new RegExp('(<p:cmAuthor[^>]*name="' + COMMENT_AUTHOR + '"[^>]*lastIdx=")\\d*(")'), '$1' + (nextIdx - 1) + '$2');
    put(authorsPart, authorsSrc);
    put('[Content_Types].xml', ct);
    var files = zip.entries.map(function (en) {
      return own(changed, en.name) ? { name: en.name, data: encodeUtf8(changed[en.name]) } : { name: en.name, entry: en, zip: zip };
    });
    added.forEach(function (name) { files.push({ name: name, data: encodeUtf8(changed[name]) }); });
    return { bytes: writeZip(files), changed: titled.changed, skipped: titled.skipped, commented: commented, comments: count };
  }

  function readComments(bytes) {
    var zip = readZip(bytes), out = [];
    zip.entries.forEach(function (e) {
      if (!/^ppt\/comments\/comment\d+\.xml$/.test(e.name)) return;
      findAll(parseXml(decodeText(zipData(zip, e.name))), 'cm').forEach(function (cm) { out.push({ part: e.name, text: textOf(kid(cm, 'text')) }); });
    });
    return out;
  }

  // ------------------------------------------------------------------
  // Project files: save a review and open it again later
  // ------------------------------------------------------------------
  function stripDeck(deck) {
    return {
      kind: deck.kind, name: deck.name, title: deck.title, sectionSource: deck.sectionSource, warnings: deck.warnings, size: deck.size,
      slides: deck.slides.map(function (sl) {
        var o = {};
        Object.keys(sl).forEach(function (k) { o[k] = sl[k]; });
        return o;
      })
    };
  }

  function projectFile(state) {
    var out = {
      app: APP_ID, version: FILE_VERSION, savedAt: state.savedAt || '',
      settings: settingsFrom(state.settings), deck: stripDeck(state.deck),
      marks: state.marks || {}, newTitles: state.newTitles || {}, rehearsals: cleanRuns(state.rehearsals),
      original: state.original ? bytesToBase64(state.original) : ''
    };
    return JSON.stringify(out, null, 1);
  }

  function readProject(text) {
    var o;
    try { o = JSON.parse(typeof text === 'string' ? text : decodeText(text)); } catch (e) {
      throw DeckError('project', 'This is not a Ghost deck review file: it is not valid JSON.');
    }
    if (!o || o.app !== APP_ID || !o.deck || !Array.isArray(o.deck.slides)) throw DeckError('project', 'This JSON file is not a Ghost deck review.');
    if (o.version > FILE_VERSION) throw DeckError('project', 'This review was saved by a newer version of Ghost deck.');
    o.deck.slides.forEach(function (sl, i) {
      var base = newSlide(i + 1);
      Object.keys(base).forEach(function (k) { if (sl[k] === undefined) sl[k] = base[k]; });
    });
    return {
      settings: settingsFrom(o.settings), deck: o.deck, marks: o.marks || {}, newTitles: o.newTitles || {},
      rehearsals: cleanRuns(o.rehearsals), original: o.original ? base64ToBytes(o.original) : null, savedAt: o.savedAt || ''
    };
  }

  // ------------------------------------------------------------------
  // Rehearsals: seconds per slide from a timed run, against the plan
  // ------------------------------------------------------------------
  function cleanRuns(runs) {
    if (!Array.isArray(runs)) return [];
    return runs.filter(function (r) { return r && Array.isArray(r.slides); }).map(function (r) {
      return {
        at: String(r.at || ''),
        slides: r.slides.filter(function (x) { return x && isFinite(Number(x.n)) && isFinite(Number(x.secs)); })
          .map(function (x) { return { n: Number(x.n), secs: Math.max(0, roundHalfUp(Number(x.secs))) }; })
      };
    });
  }

  function rehearsalSummary(analysis, runsIn) {
    var runs = cleanRuns(runsIn), t = analysis.timing;
    var out = { runs: [], last: null, advice: '' };
    var lastN = t.rows.length ? t.rows[t.rows.length - 1].n : null;
    runs.forEach(function (run, i) {
      var total = 0;
      run.slides.forEach(function (x) { total += x.secs; });
      var complete = run.slides.some(function (x) { return x.n === lastN; });
      out.runs.push({ label: 'Run ' + (i + 1), at: run.at, total: total, over: total - t.limit, slides: run.slides.length, complete: complete });
    });
    if (!runs.length) return out;
    var run = runs[runs.length - 1], actual = dict();
    run.slides.forEach(function (x) { actual[x.n] = (own(actual, x.n) ? actual[x.n] : 0) + x.secs; });
    var rows = t.rows.map(function (r) {
      var a = own(actual, r.n) ? actual[r.n] : null;
      return { n: r.n, title: r.title, planned: r.secs, actual: a, diff: a === null ? null : a - r.secs };
    });
    var total = out.runs[out.runs.length - 1].total;
    var worst = rows.filter(function (r) { return r.diff !== null && r.diff >= 15; }).sort(function (a, b) { return (b.diff - a.diff) || (a.n - b.n); }).slice(0, 3);
    var lastTimed = -1;
    rows.forEach(function (r, i) { if (r.actual !== null) lastTimed = i; });
    var skipped = rows.filter(function (r, i) { return r.actual === null && i < lastTimed; }).map(function (r) { return r.n; });
    var notReached = rows.filter(function (r, i) { return i > lastTimed; }).map(function (r) { return r.n; });
    var plannedTimed = 0;
    rows.forEach(function (r) { if (r.actual !== null) plannedTimed += r.planned; });
    out.last = { rows: rows, total: total, planned: t.total, limit: t.limit, over: total - t.limit, worst: worst, skipped: skipped, notReached: notReached, complete: !notReached.length };
    var bits = [];
    if (lastTimed < 0) {
      out.advice = 'Your last run has no timed slides yet.';
      return out;
    }
    if (notReached.length) {
      bits.push('Your last run stopped after slide ' + rows[lastTimed].n + ': ' + fmtTime(total) + ' for slides planned at ' + fmtTime(plannedTimed) + ', so ' + (notReached.length === 1 ? 'slide ' : 'slides ') + listSlides(notReached) + ' still use the estimate.');
    } else {
      bits.push('Your last run took ' + fmtTime(total) + ' against ' + aOrAn(fmtTime(t.limit)) + ' ' + fmtTime(t.limit) + ' slot' + (total > t.limit ? ': ' + fmtDuration(total - t.limit) + ' over.' : ': ' + fmtDuration(t.limit - total) + ' to spare.'));
    }
    var earlier = out.runs.slice(0, -1).filter(function (r) { return r.complete; });
    if (earlier.length && !notReached.length) {
      var prev = earlier[earlier.length - 1].total;
      if (prev !== total) bits.push(fmtDuration(Math.abs(prev - total)) + (total < prev ? ' faster' : ' slower') + ' than your last full run.');
    }
    if (worst.length && total > t.limit && !notReached.length) bits.push((worst.length === 1 ? 'Slide ' : 'Slides ') + worst.map(function (r) { return r.n + ' (+' + fmtDuration(r.diff) + ')'; }).join(', ') + ' ran furthest past the plan: trim those first.');
    else if (worst.length) bits.push((worst.length === 1 ? 'Slide ' : 'Slides ') + worst.map(function (r) { return r.n + ' (+' + fmtDuration(r.diff) + ')'; }).join(', ') + ' ran longest past the plan.');
    if (skipped.length) bits.push((skipped.length === 1 ? 'Slide ' : 'Slides ') + listSlides(skipped) + (skipped.length === 1 ? ' was' : ' were') + ' skipped in this run.');
    out.advice = bits.join(' ');
    return out;
  }

  function rehearsalCsv(analysis, runsIn, newTitles) {
    var runs = cleanRuns(runsIn);
    var head = ['Slide', 'Title', 'Planned seconds'];
    runs.forEach(function (r, i) { head.push('Run ' + (i + 1) + ' seconds'); });
    var lines = [csvLine(head)];
    var per = runs.map(function (r) { var m = dict(); r.slides.forEach(function (x) { m[x.n] = (own(m, x.n) ? m[x.n] : 0) + x.secs; }); return m; });
    analysis.timing.rows.forEach(function (row) {
      lines.push(csvLine([row.n, effectiveTitle(analysis, newTitles, row.n), row.secs].concat(per.map(function (m) { return own(m, row.n) ? m[row.n] : ''; }))));
    });
    var totals = ['', 'Total', analysis.timing.total];
    runs.forEach(function (r) { var t = 0; r.slides.forEach(function (x) { t += x.secs; }); totals.push(t); });
    lines.push(csvLine(totals));
    return lines.join('\r\n') + '\r\n';
  }

  function templateCsv() {
    return [
      csvLine(['Slide', 'Section', 'Title', 'Body', 'Notes', 'Source', 'Speaker']),
      csvLine([1, '', 'Your deck title', 'Team name; date', '', '', '']),
      csvLine([2, '', 'Executive summary', 'First point the deck proves; Second point; What we recommend', 'Open with the answer.', '', '']),
      csvLine([3, 'The problem', 'One full sentence that says what this slide proves', 'Supporting point with a figure; Second supporting point', 'What you will say, in a few lines.', 'Where the figures come from', '']),
      csvLine([4, 'The answer', 'We recommend doing X because it does Y', 'Reason one; Reason two', '', '', '']),
      csvLine([5, 'The answer', 'Next steps: decide X by date Y', 'Owner and date for each step', '', '', ''])
    ].join('\r\n') + '\r\n';
  }

  // ------------------------------------------------------------------
  // The one-sentence result shown at the top of the page (HTML)
  // ------------------------------------------------------------------
  function headline(a, isSample) {
    var who = isSample ? 'the sample case deck' : 'this deck';
    var sm = a.summary, parts = [];
    if (sm.checkedTitles && sm.labelTitles) parts.push('makes no point on <strong>' + sm.labelTitles + ' of its ' + sm.checkedTitles + '</strong> content slides');
    else if (sm.checkedTitles) parts.push('makes a point on <strong>every one of its ' + sm.checkedTitles + '</strong> content slides');
    var mm = a.issues.filter(function (it) { return it.check === 'figure-mismatch' && it.detail && it.detail.values.length >= 2; })[0];
    if (mm) {
      var v = mm.detail.values;
      parts.push('quotes the ' + escapeXml(mm.detail.metric) + ' figure as <span class="mark">' + escapeXml(v[0].text) + ' on ' + (v[0].slides.length === 1 ? 'slide ' : 'slides ') + listSlides(v[0].slides) +
        '</span> but <span class="mark">' + escapeXml(v[1].text) + ' on ' + (v[1].slides.length === 1 ? 'slide ' : 'slides ') + listSlides(v[1].slides) + '</span>');
    } else if (a.settings.mode === 'live' && a.timing.over > a.timing.limit * 0.05) {
      parts.push('runs <strong>' + fmtDuration(a.timing.over) + ' over</strong> its ' + fmtDuration(a.timing.limit) + ' slot');
    }
    if (!parts.length) return 'Read title by title: ' + escapeXml(plural(sm.slides, 'slide')) + ' read from ' + escapeXml(a.deckName) + '.';
    return 'Read title by title, ' + who + ' ' + parts.join(', and ') + '.';
  }

  // ------------------------------------------------------------------
  // Compare two versions of a deck (the same rules as the companion's
  // versions command): slides paired in order by title, issues by id
  // ------------------------------------------------------------------
  // Same title scores 2; otherwise the better of title and body overlap, if at least half
  function slideSimilarity(a, b) {
    var ta = norm(a.title).toLowerCase(), tb = norm(b.title).toLowerCase();
    if (ta && ta === tb) return 2;
    var j = jaccard(contentStems(a.title), contentStems(b.title));
    var ba = contentStems((a.body || []).map(function (p) { return p.text; }).join(' '));
    var bb = contentStems((b.body || []).map(function (p) { return p.text; }).join(' '));
    if (uniq(ba).length >= 4 && uniq(bb).length >= 4) j = Math.max(j, jaccard(ba, bb));
    return j >= 0.5 ? j : null;
  }
  function matchSlides(old, neu) {
    var n = old.length, m = neu.length, i, j;
    var sim = old.map(function (o) { return neu.map(function (w) { return slideSimilarity(o, w); }); });
    var best = [];
    for (i = 0; i <= n; i++) { best.push([]); for (j = 0; j <= m; j++) best[i].push(0); }
    for (i = n - 1; i >= 0; i--) {
      for (j = m - 1; j >= 0; j--) {
        var score = Math.max(best[i + 1][j], best[i][j + 1]);
        if (sim[i][j] !== null) score = Math.max(score, sim[i][j] + best[i + 1][j + 1]);
        best[i][j] = score;
      }
    }
    var pairs = [];
    i = 0; j = 0;
    while (i < n && j < m) {
      if (sim[i][j] !== null && best[i][j] === sim[i][j] + best[i + 1][j + 1]) { pairs.push([old[i], neu[j]]); i++; j++; }
      else if (best[i][j] === best[i + 1][j]) i++;
      else j++;
    }
    return pairs;
  }
  function compareVersions(before, after) {
    var pairs = matchSlides(before.slides, after.slides);
    var oldMatched = dict(), newMatched = dict(), oldIds = dict(), newIds = dict(), moved = dict();
    pairs.forEach(function (p) { oldMatched[p[0].n] = true; newMatched[p[1].n] = true; moved[p[0].n] = p[1].n; });
    // An issue on a slide is the same issue when the slide is the same slide (paired above, even if
    // retitled) and the check and its detail match; deck-wide issues are matched by their id
    function sig(it, map) {
      if (!it.slide) return it.id;
      var rest = it.id.split('|').slice(2).join('|');
      var n = map ? (own(map, it.slide) ? map[it.slide] : 'gone' + it.slide) : it.slide;
      return it.check + '|@' + n + '|' + rest;
    }
    before.issues.forEach(function (it) { oldIds[sig(it, moved)] = true; });
    after.issues.forEach(function (it) { newIds[sig(it, null)] = true; });
    return {
      retitled: pairs.filter(function (p) { return p[0].title !== p[1].title; }).map(function (p) { return { was: p[0].n, n: p[1].n, from: p[0].title, to: p[1].title }; }),
      goneSlides: before.slides.filter(function (o) { return !oldMatched[o.n]; }).map(function (o) { return { n: o.n, title: o.title }; }),
      newSlides: after.slides.filter(function (w) { return !newMatched[w.n]; }).map(function (w) { return { n: w.n, title: w.title }; }),
      fixed: before.issues.filter(function (it) { return !newIds[sig(it, moved)]; }),
      added: after.issues.filter(function (it) { return !oldIds[sig(it, null)]; }),
      still: after.issues.filter(function (it) { return oldIds[sig(it, null)]; })
    };
  }

  var api = {
    APP_ID: APP_ID, FILE_VERSION: FILE_VERSION, DEFAULTS: DEFAULTS, CHECKS: CHECKS,
    DeckError: DeckError, sniff: sniff, decodeText: decodeText, encodeUtf8: encodeUtf8,
    bytesToBase64: bytesToBase64, base64ToBytes: base64ToBytes, inflateRaw: inflateRaw, crc32: crc32,
    readZip: readZip, zipData: zipData, writeZip: writeZip, parseXml: parseXml,
    readPptx: readPptx, readOdp: readOdp, readOutline: readOutline, readGhostCsv: readGhostCsv, parseCsv: parseCsv, readAny: readAny,
    norm: norm, words: words, countWords: countWords, stem: stem, verbEvidence: verbEvidence, looksLikePoint: looksLikePoint,
    findNumbers: findNumbers, figuresIn: figuresIn, settingsFrom: settingsFrom, analyse: analyse, titleHelp: titleHelp,
    issuesCsv: issuesCsv, storylineMarkdown: storylineMarkdown, execSummary: execSummary, runSheetCsv: runSheetCsv,
    titleChanges: titleChanges, retitlePptx: retitlePptx, projectFile: projectFile, readProject: readProject,
    templateCsv: templateCsv, listSlides: listSlides, fmtTime: fmtTime, fmtDuration: fmtDuration, fmtPct: fmtPct, fixed: fixed,
    headline: headline, compareVersions: compareVersions, pointsWithNewTitles: pointsWithNewTitles, aOrAn: aOrAn, rehearsalSummary: rehearsalSummary, rehearsalCsv: rehearsalCsv,
    exportPptx: exportPptx, commentPlan: commentPlan, readComments: readComments, readBrief: readBrief
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.GhostDeck = api;
})(this);
/* MODEL END */
