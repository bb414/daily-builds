/* ---------------------------------------------------------------------------
   Fonts: turning the codes in a page's text into letters, and knowing how wide
   each one is so words and columns land in the right place. Handles simple
   fonts (standard, TrueType, Type 1, Type 3) with their encodings and
   Differences, composite fonts (Identity-H and embedded CMaps) and ToUnicode
   maps, which is how most bank statements' subset fonts carry their letters.
--------------------------------------------------------------------------- */

const WIN_ANSI = (function () {
  const t = [];
  for (let i = 0; i < 256; i++) t[i] = i;
  const hi = [0x20ac, 0x2022, 0x201a, 0x192, 0x201e, 0x2026, 0x2020, 0x2021, 0x2c6, 0x2030, 0x160, 0x2039, 0x152, 0x2022, 0x17d, 0x2022,
    0x2022, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x2dc, 0x2122, 0x161, 0x203a, 0x153, 0x2022, 0x17e, 0x178];
  for (let i = 0; i < 32; i++) t[128 + i] = hi[i];
  t[0xad] = 0x2d;
  return t;
})();

const MAC_ROMAN = (function () {
  const t = [];
  for (let i = 0; i < 128; i++) t[i] = i;
  const hi = [0xc4, 0xc5, 0xc7, 0xc9, 0xd1, 0xd6, 0xdc, 0xe1, 0xe0, 0xe2, 0xe4, 0xe3, 0xe5, 0xe7, 0xe9, 0xe8,
    0xea, 0xeb, 0xed, 0xec, 0xee, 0xef, 0xf1, 0xf3, 0xf2, 0xf4, 0xf6, 0xf5, 0xfa, 0xf9, 0xfb, 0xfc,
    0x2020, 0xb0, 0xa2, 0xa3, 0xa7, 0x2022, 0xb6, 0xdf, 0xae, 0xa9, 0x2122, 0xb4, 0xa8, 0x2260, 0xc6, 0xd8,
    0x221e, 0xb1, 0x2264, 0x2265, 0xa5, 0xb5, 0x2202, 0x2211, 0x220f, 0x3c0, 0x222b, 0xaa, 0xba, 0x3a9, 0xe6, 0xf8,
    0xbf, 0xa1, 0xac, 0x221a, 0x192, 0x2248, 0x2206, 0xab, 0xbb, 0x2026, 0xa0, 0xc0, 0xc3, 0xd5, 0x152, 0x153,
    0x2013, 0x2014, 0x201c, 0x201d, 0x2018, 0x2019, 0xf7, 0x25ca, 0xff, 0x178, 0x2044, 0x20ac, 0x2039, 0x203a, 0xfb01, 0xfb02,
    0x2021, 0xb7, 0x201a, 0x201e, 0x2030, 0xc2, 0xca, 0xc1, 0xcb, 0xc8, 0xcd, 0xce, 0xcf, 0xcc, 0xd3, 0xd4,
    0xf8ff, 0xd2, 0xda, 0xdb, 0xd9, 0x131, 0x2c6, 0x2dc, 0xaf, 0x2d8, 0x2d9, 0x2da, 0xb8, 0x2dd, 0x2db, 0x2c7];
  for (let i = 0; i < 128; i++) t[128 + i] = hi[i];
  return t;
})();

const STANDARD = (function () {
  const t = [];
  for (let i = 0; i < 128; i++) t[i] = i;
  for (let i = 128; i < 256; i++) t[i] = 0;
  t[0x27] = 0x2019; t[0x60] = 0x2018;
  const hi = { 0xa1: 0xa1, 0xa2: 0xa2, 0xa3: 0xa3, 0xa4: 0x2044, 0xa5: 0xa5, 0xa6: 0x192, 0xa7: 0xa7, 0xa8: 0xa4, 0xa9: 0x27,
    0xaa: 0x201c, 0xab: 0xab, 0xac: 0x2039, 0xad: 0x203a, 0xae: 0xfb01, 0xaf: 0xfb02, 0xb1: 0x2013, 0xb2: 0x2020, 0xb3: 0x2021,
    0xb4: 0xb7, 0xb6: 0xb6, 0xb7: 0x2022, 0xb8: 0x201a, 0xb9: 0x201e, 0xba: 0x201d, 0xbb: 0xbb, 0xbc: 0x2026, 0xbd: 0x2030,
    0xbf: 0xbf, 0xc1: 0x60, 0xc2: 0xb4, 0xc3: 0x2c6, 0xc4: 0x2dc, 0xc5: 0xaf, 0xc6: 0x2d8, 0xc7: 0x2d9, 0xc8: 0xa8, 0xca: 0x2da,
    0xcb: 0xb8, 0xcd: 0x2dd, 0xce: 0x2db, 0xcf: 0x2c7, 0xd0: 0x2014, 0xe1: 0xc6, 0xe3: 0xaa, 0xe8: 0x141, 0xe9: 0xd8, 0xea: 0x152,
    0xeb: 0xba, 0xf1: 0xe6, 0xf5: 0x131, 0xf8: 0x142, 0xf9: 0xf8, 0xfa: 0x153, 0xfb: 0xdf };
  for (const k in hi) t[k] = hi[k];
  return t;
})();

const ENCODINGS = { WinAnsiEncoding: WIN_ANSI, MacRomanEncoding: MAC_ROMAN, StandardEncoding: STANDARD, PDFDocEncoding: WIN_ANSI };
CF.ENCODINGS = ENCODINGS;

const GLYPHS = {
  space: 32, exclam: 33, quotedbl: 34, numbersign: 35, dollar: 36, percent: 37, ampersand: 38, quotesingle: 39,
  quoteright: 0x2019, parenleft: 40, parenright: 41, asterisk: 42, plus: 43, comma: 44, hyphen: 45, period: 46,
  slash: 47, zero: 48, one: 49, two: 50, three: 51, four: 52, five: 53, six: 54, seven: 55, eight: 56, nine: 57,
  colon: 58, semicolon: 59, less: 60, equal: 61, greater: 62, question: 63, at: 64, bracketleft: 91, backslash: 92,
  bracketright: 93, asciicircum: 94, underscore: 95, grave: 96, quoteleft: 0x2018, braceleft: 123, bar: 124,
  braceright: 125, asciitilde: 126, exclamdown: 0xa1, cent: 0xa2, sterling: 0xa3, currency: 0xa4, yen: 0xa5,
  brokenbar: 0xa6, section: 0xa7, dieresis: 0xa8, copyright: 0xa9, ordfeminine: 0xaa, guillemotleft: 0xab,
  logicalnot: 0xac, registered: 0xae, macron: 0xaf, degree: 0xb0, plusminus: 0xb1, acute: 0xb4, mu: 0xb5,
  paragraph: 0xb6, periodcentered: 0xb7, cedilla: 0xb8, ordmasculine: 0xba, guillemotright: 0xbb, onequarter: 0xbc,
  onehalf: 0xbd, threequarters: 0xbe, questiondown: 0xbf, multiply: 0xd7, divide: 0xf7, germandbls: 0xdf,
  AE: 0xc6, ae: 0xe6, Oslash: 0xd8, oslash: 0xf8, OE: 0x152, oe: 0x153, Lslash: 0x141, lslash: 0x142, Eth: 0xd0,
  eth: 0xf0, Thorn: 0xde, thorn: 0xfe, dotlessi: 0x131, Euro: 0x20ac, endash: 0x2013, emdash: 0x2014, bullet: 0x2022,
  quotedblleft: 0x201c, quotedblright: 0x201d, quotesinglbase: 0x201a, quotedblbase: 0x201e, ellipsis: 0x2026,
  dagger: 0x2020, daggerdbl: 0x2021, perthousand: 0x2030, guilsinglleft: 0x2039, guilsinglright: 0x203a,
  trademark: 0x2122, fi: 0xfb01, fl: 0xfb02, minus: 0x2212, florin: 0x192, fraction: 0x2044, circumflex: 0x2c6,
  tilde: 0x2dc, nbspace: 0xa0, nonbreakingspace: 0xa0, uni00A0: 0xa0, sfthyphen: 0xad, softhyphen: 0xad,
  twosuperior: 0xb2, threesuperior: 0xb3, onesuperior: 0xb9, ring: 0x2da, caron: 0x2c7, breve: 0x2d8,
  dotaccent: 0x2d9, hungarumlaut: 0x2dd, ogonek: 0x2db, numero: 0x2116, rupee: 0x20b9, dong: 0x20ab, lira: 0x20a4
};
const ACCENTS = { acute: 0x301, grave: 0x300, circumflex: 0x302, dieresis: 0x308, tilde: 0x303, ring: 0x30a,
  cedilla: 0x327, caron: 0x30c, macron: 0x304, breve: 0x306, ogonek: 0x328, dotaccent: 0x307, hungarumlaut: 0x30b, commaaccent: 0x326 };

CF.glyphToUnicode = function (name) {
  if (!name) return null;
  if (GLYPHS[name] !== undefined) return String.fromCodePoint(GLYPHS[name]);
  if (name.length === 1 && /[A-Za-z]/.test(name)) return name;
  let m = /^uni([0-9A-Fa-f]{4,})$/.exec(name);
  if (m && m[1].length % 4 === 0) {
    let s = '';
    for (let i = 0; i < m[1].length; i += 4) s += String.fromCharCode(parseInt(m[1].slice(i, i + 4), 16));
    return s;
  }
  m = /^u([0-9A-Fa-f]{4,6})$/.exec(name);
  if (m) return String.fromCodePoint(parseInt(m[1], 16));
  const dot = name.indexOf('.');
  if (dot > 0) return CF.glyphToUnicode(name.slice(0, dot));
  if (name.indexOf('_') > 0) {
    const parts = name.split('_').map(CF.glyphToUnicode);
    return parts.every(function (p) { return p; }) ? parts.join('') : null;
  }
  for (const a in ACCENTS) {
    if (name.length > a.length && name.endsWith(a)) {
      const base = name.slice(0, name.length - a.length);
      if (base.length === 1 && /[A-Za-z]/.test(base)) return (base + String.fromCharCode(ACCENTS[a])).normalize('NFC');
    }
  }
  return null;
};

/* ---- CMaps ------------------------------------------------------------- */

function codeOf(bytes) {
  let v = 0;
  for (let i = 0; i < bytes.length; i++) v = v * 256 + bytes[i];
  return v;
}

function utf16(bytes) {
  let s = '';
  for (let i = 0; i + 1 < bytes.length; i += 2) s += String.fromCharCode((bytes[i] << 8) | bytes[i + 1]);
  if (bytes.length % 2) s += String.fromCharCode(bytes[bytes.length - 1]);
  return s;
}

/* Parses a CMap. Returns { ranges: [{len, lo, hi}], uni: Map(key -> string),
   cid: Map(key -> cid) } where key = len * 2^32 + code. */
CF.parseCMap = function (data) {
  const lx = new Lexer(data);
  const ranges = [];
  const uni = new Map();
  const cid = new Map();
  const key = function (len, code) { return len * 4294967296 + code; };
  const toks = [];
  for (;;) {
    const t = lx.next();
    if (t === undefined) break;
    if (t === '[') {
      const arr = [];
      for (;;) {
        const u = lx.next();
        if (u === undefined || u === ']') break;
        arr.push(u);
      }
      toks.push(arr);
      continue;
    }
    if (t instanceof POp) {
      const op = t.op;
      if (op === 'endcodespacerange') {
        for (let i = 0; i + 1 < toks.length; i += 2) {
          if (toks[i] instanceof PStr && toks[i + 1] instanceof PStr) {
            ranges.push({ len: toks[i].bytes.length, lo: codeOf(toks[i].bytes), hi: codeOf(toks[i + 1].bytes) });
          }
        }
      } else if (op === 'endbfchar') {
        for (let i = 0; i + 1 < toks.length; i += 2) {
          const s = toks[i], d = toks[i + 1];
          if (!(s instanceof PStr)) continue;
          const k = key(s.bytes.length, codeOf(s.bytes));
          if (d instanceof PStr) uni.set(k, utf16(d.bytes));
          else if (d instanceof PName) { const g = CF.glyphToUnicode(d.name); if (g) uni.set(k, g); }
        }
      } else if (op === 'endbfrange') {
        for (let i = 0; i + 2 < toks.length; i += 3) {
          const lo = toks[i], hi = toks[i + 1], d = toks[i + 2];
          if (!(lo instanceof PStr) || !(hi instanceof PStr)) continue;
          const len = lo.bytes.length, a = codeOf(lo.bytes), b = Math.min(codeOf(hi.bytes), a + 65535);
          if (d instanceof PStr) {
            const base = d.bytes;
            for (let c = a; c <= b; c++) {
              const out = base.slice();
              let carry = c - a;
              for (let j = out.length - 1; j >= 0 && carry; j--) {
                const v = out[j] + carry;
                out[j] = v & 255;
                carry = v >> 8;
              }
              uni.set(key(len, c), utf16(out));
            }
          } else if (Array.isArray(d)) {
            for (let c = a; c <= b && c - a < d.length; c++) {
              if (d[c - a] instanceof PStr) uni.set(key(len, c), utf16(d[c - a].bytes));
            }
          }
        }
      } else if (op === 'endcidchar') {
        for (let i = 0; i + 1 < toks.length; i += 2) {
          if (toks[i] instanceof PStr && typeof toks[i + 1] === 'number') cid.set(key(toks[i].bytes.length, codeOf(toks[i].bytes)), toks[i + 1]);
        }
      } else if (op === 'endcidrange') {
        for (let i = 0; i + 2 < toks.length; i += 3) {
          const lo = toks[i], hi = toks[i + 1], c0 = toks[i + 2];
          if (!(lo instanceof PStr) || !(hi instanceof PStr) || typeof c0 !== 'number') continue;
          const len = lo.bytes.length, a = codeOf(lo.bytes), b = Math.min(codeOf(hi.bytes), a + 65535);
          for (let c = a; c <= b; c++) cid.set(key(len, c), c0 + c - a);
        }
      }
      toks.length = 0;
      continue;
    }
    toks.push(t);
  }
  return { ranges, uni, cid };
};

function cmapKey(len, code) { return len * 4294967296 + code; }

/* ---- fonts ------------------------------------------------------------- */

function stdKey(base, bold, italic) {
  if (/courier|mono/i.test(base)) return 'Courier';
  if (/times|georgia|serif|garamond/i.test(base) && !/sans/i.test(base)) {
    return 'Times-' + (bold && italic ? 'BoldItalic' : bold ? 'Bold' : italic ? 'Italic' : 'Roman');
  }
  return bold ? 'Helvetica-Bold' : 'Helvetica';
}

const WIN_ANSI_OF = (function () {
  const m = new Map();
  for (let i = 255; i >= 32; i--) m.set(WIN_ANSI[i], i);
  return m;
})();

/* Loads a font dictionary into { decode(bytes) -> glyphs, bold, name, ... }.
   Each glyph is { code, uni, w, space } where w is the advance in thousandths
   of the font size and space marks the single-byte code 32 (word spacing). */
CF.loadFont = function (doc, ref) {
  const fd = doc.r(ref);
  if (!fd || typeof fd !== 'object') return CF.fallbackFont();
  const subtype = fd.Subtype instanceof PName ? fd.Subtype.name : 'Type1';
  let base = fd.BaseFont instanceof PName ? fd.BaseFont.name : '';
  base = base.replace(/^[A-Z]{6}\+/, '');
  let desc = doc.r(fd.FontDescriptor);
  let toUni = null;
  const tu = doc.r(fd.ToUnicode);
  if (tu instanceof PStream) {
    try { toUni = CF.parseCMap(doc.decodeStream(tu).data); } catch (e) { toUni = null; }
  }
  if (subtype === 'Type0') {
    let kids = doc.r(fd.DescendantFonts);
    const cidFont = Array.isArray(kids) ? doc.r(kids[0]) || {} : {};
    desc = doc.r(cidFont.FontDescriptor) || desc;
    const enc = doc.r(fd.Encoding);
    let cmap = null;
    let encName = enc instanceof PName ? enc.name : '';
    if (enc instanceof PStream) {
      try { cmap = CF.parseCMap(doc.decodeStream(enc).data); } catch (e) { cmap = null; }
    }
    const widths = new Map();
    const W = doc.r(cidFont.W);
    if (Array.isArray(W)) {
      for (let i = 0; i < W.length;) {
        const a = doc.r(W[i]);
        const b = doc.r(W[i + 1]);
        if (typeof a !== 'number') { i++; continue; }
        if (Array.isArray(b)) {
          b.forEach(function (w, k) { widths.set(a + k, num(doc.r(w), 0)); });
          i += 2;
        } else {
          const w = doc.r(W[i + 2]);
          for (let c = a; c <= b && c - a < 65536; c++) widths.set(c, num(w, 0));
          i += 3;
        }
      }
    }
    const dw = num(doc.r(cidFont.DW), 1000);
    const ucs = /UCS2|UTF16/i.test(encName);
    const bold = isBold(base, desc);
    let known = !!toUni || ucs;
    return {
      name: base, bold, kind: 'type0', vertical: /-V$/.test(encName),
      unicodeKnown: known,
      decode: function (bytes) {
        const out = [];
        let i = 0;
        while (i < bytes.length) {
          let len = 2;
          if (cmap && cmap.ranges.length) {
            len = 0;
            for (let l = 1; l <= 4 && !len; l++) {
              if (i + l > bytes.length) break;
              const c = codeOf(bytes.subarray(i, i + l));
              for (const r of cmap.ranges) if (r.len === l && c >= r.lo && c <= r.hi) { len = l; break; }
            }
            if (!len) len = 1;
          }
          if (i + len > bytes.length) len = bytes.length - i;
          const code = codeOf(bytes.subarray(i, i + len));
          let cidv = code;
          if (cmap && cmap.cid.size) {
            const c = cmap.cid.get(cmapKey(len, code));
            if (c !== undefined) cidv = c;
          }
          let u = toUni ? toUni.uni.get(cmapKey(len, code)) : undefined;
          if (u === undefined && ucs) u = String.fromCharCode(code);
          const w = widths.has(cidv) ? widths.get(cidv) : dw;
          out.push({ code, uni: u === undefined ? null : u, w, space: len === 1 && code === 32 });
          i += len;
        }
        return out;
      }
    };
  }
  // simple fonts
  const isType3 = subtype === 'Type3';
  let fontMatrix = 0.001;
  if (isType3) {
    const fm = doc.r(fd.FontMatrix);
    if (Array.isArray(fm)) fontMatrix = num(doc.r(fm[0]), 0.001);
  }
  const bold = isBold(base, desc);
  const italic = /italic|oblique/i.test(base) || (desc && (num(desc.Flags, 0) & 64));
  const flags = desc ? num(doc.r(desc.Flags), 0) : 0;
  const symbolic = (flags & 4) && !(flags & 32);
  let table = null;
  const diffs = {};
  const enc = doc.r(fd.Encoding);
  if (enc instanceof PName) table = ENCODINGS[enc.name] || null;
  else if (enc && typeof enc === 'object') {
    const be = doc.r(enc.BaseEncoding);
    if (be instanceof PName) table = ENCODINGS[be.name] || null;
    const d = doc.r(enc.Differences);
    if (Array.isArray(d)) {
      let code = 0;
      for (const item0 of d) {
        const item = doc.r(item0);
        if (typeof item === 'number') code = item;
        else if (item instanceof PName) { diffs[code] = item.name; code++; }
      }
    }
  }
  const stdFont = /^(Symbol|ZapfDingbats)/.test(base);
  if (!table) table = subtype === 'TrueType' || symbolic ? WIN_ANSI : (stdFont ? null : STANDARD);
  if (!table) table = WIN_ANSI;
  const widthsArr = doc.r(fd.Widths);
  const first = num(doc.r(fd.FirstChar), 0);
  const missing = desc ? num(doc.r(desc.MissingWidth), 0) : 0;
  const sk = stdKey(base, bold, italic);
  const std = CF.STD_WIDTHS[sk];
  const unicodeKnown = !!toUni || !symbolic || Object.keys(diffs).length > 0;
  const cache = new Map();
  const glyph = function (code) {
    if (cache.has(code)) return cache.get(code);
    let u = null;
    if (toUni) {
      const v = toUni.uni.get(cmapKey(1, code));
      if (v !== undefined) u = v;
    }
    if (u === null && diffs[code] !== undefined) u = CF.glyphToUnicode(diffs[code]);
    if (u === null && table[code]) u = String.fromCodePoint(table[code]);
    let w = null;
    if (Array.isArray(widthsArr) && code >= first && code - first < widthsArr.length) {
      const v = doc.r(widthsArr[code - first]);
      if (typeof v === 'number') w = v * fontMatrix * 1000;
    }
    if (w === null && missing) w = missing;
    if (w === null) {
      if (sk === 'Courier') w = 600;
      else if (std && u) {
        const wc = WIN_ANSI_OF.get(u.codePointAt(0));
        w = wc !== undefined ? std[wc - 32] : 556;
      } else w = 500;
    }
    const g = { code, uni: u, w, space: code === 32 };
    cache.set(code, g);
    return g;
  };
  return {
    name: base, bold, kind: isType3 ? 'type3' : 'simple', unicodeKnown,
    decode: function (bytes) {
      const out = new Array(bytes.length);
      for (let i = 0; i < bytes.length; i++) out[i] = glyph(bytes[i]);
      return out;
    }
  };
};

function isBold(base, desc) {
  if (/bold|black|heavy|semibold|demi/i.test(base)) return true;
  if (desc && typeof desc === 'object') {
    if (num(desc.FontWeight, 400) >= 600) return true;
    if (num(desc.Flags, 0) & 262144) return true;
  }
  return false;
}

CF.fallbackFont = function () {
  return {
    name: 'unknown', bold: false, kind: 'simple', unicodeKnown: true,
    decode: function (bytes) {
      const out = [];
      for (let i = 0; i < bytes.length; i++) out.push({ code: bytes[i], uni: String.fromCharCode(WIN_ANSI[bytes[i]]), w: 556, space: bytes[i] === 32 });
      return out;
    }
  };
};
