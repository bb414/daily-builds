// ---------------------------------------------------------------------------
// EXIF: the TIFF-structured block cameras and phones write inside photos.
// ---------------------------------------------------------------------------

const TYPE_SIZE = [0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8];

const TAGS = {
  ifd0: {
    0x010E: 'ImageDescription', 0x010F: 'Make', 0x0110: 'Model', 0x0112: 'Orientation',
    0x011A: 'XResolution', 0x011B: 'YResolution', 0x0128: 'ResolutionUnit', 0x0131: 'Software',
    0x0132: 'DateTime', 0x013B: 'Artist', 0x013C: 'HostComputer', 0x8298: 'Copyright',
    0x8769: 'ExifIFD', 0x8825: 'GPSIFD', 0x9C9B: 'XPTitle', 0x9C9C: 'XPComment', 0x9C9D: 'XPAuthor',
    0x9C9E: 'XPKeywords', 0x9C9F: 'XPSubject', 0x4746: 'Rating', 0x02BC: 'XMP', 0x83BB: 'IPTC',
    0x8773: 'ICCProfile', 0x0100: 'ImageWidth', 0x0101: 'ImageLength', 0x0103: 'Compression',
    0x0201: 'JPEGInterchangeFormat', 0x0202: 'JPEGInterchangeFormatLength', 0x014A: 'SubIFDs',
    0xC612: 'DNGVersion', 0xC614: 'UniqueCameraModel', 0xA431: 'BodySerialNumber'
  },
  exif: {
    0x829A: 'ExposureTime', 0x829D: 'FNumber', 0x8827: 'ISO', 0x9000: 'ExifVersion',
    0x9003: 'DateTimeOriginal', 0x9004: 'DateTimeDigitized', 0x9010: 'OffsetTime',
    0x9011: 'OffsetTimeOriginal', 0x9012: 'OffsetTimeDigitized', 0x920A: 'FocalLength',
    0x927C: 'MakerNote', 0x9286: 'UserComment', 0x9290: 'SubSecTime', 0x9291: 'SubSecTimeOriginal',
    0xA001: 'ColorSpace', 0xA002: 'PixelXDimension', 0xA003: 'PixelYDimension', 0xA005: 'InteropIFD',
    0xA420: 'ImageUniqueID', 0xA430: 'CameraOwnerName', 0xA431: 'BodySerialNumber',
    0xA432: 'LensSpecification', 0xA433: 'LensMake', 0xA434: 'LensModel', 0xA435: 'LensSerialNumber',
    0x8830: 'SensitivityType', 0xA405: 'FocalLengthIn35mmFilm'
  },
  gps: {
    0x0000: 'GPSVersionID', 0x0001: 'GPSLatitudeRef', 0x0002: 'GPSLatitude', 0x0003: 'GPSLongitudeRef',
    0x0004: 'GPSLongitude', 0x0005: 'GPSAltitudeRef', 0x0006: 'GPSAltitude', 0x0007: 'GPSTimeStamp',
    0x000C: 'GPSSpeedRef', 0x000D: 'GPSSpeed', 0x0010: 'GPSImgDirectionRef', 0x0011: 'GPSImgDirection',
    0x0012: 'GPSMapDatum', 0x001D: 'GPSDateStamp', 0x001F: 'GPSHPositioningError'
  }
};

function readIfd(b, base, off, le, warnings) {
  const abs = base + off;
  if (off < 8 || abs + 2 > b.length) { warnings.push('An EXIF directory points outside the file.'); return null; }
  const n = rd16(b, abs, le);
  if (n > 1000 || abs + 2 + n * 12 > b.length) { warnings.push('An EXIF directory is damaged.'); return null; }
  const entries = [];
  for (let i = 0; i < n; i++) {
    const e = abs + 2 + i * 12;
    const tag = rd16(b, e, le), type = rd16(b, e + 2, le), count = rd32(b, e + 4, le);
    const size = (TYPE_SIZE[type] || 0) * count;
    if (!TYPE_SIZE[type]) continue;
    const valAt = size <= 4 ? e + 8 : base + rd32(b, e + 8, le);
    if (size > 4 && valAt + size > b.length) { warnings.push('An EXIF value points outside the file.'); continue; }
    entries.push({ tag, type, count, size, valAt, value: readValue(b, type, count, valAt, le, size) });
  }
  const nextAt = abs + 2 + n * 12;
  const next = nextAt + 4 <= b.length ? rd32(b, nextAt, le) : 0;
  return { entries, next };
}

function readValue(b, type, count, at, le, size) {
  if (type === 2) {
    let end = at + count;
    for (let i = at; i < at + count; i++) if (b[i] === 0) { end = i; break; }
    return utf8(b, at, end).trim();
  }
  if (type === 7 || type === 1 || type === 6) {
    if (count > 4096) return { bytesAt: at, length: count };
    return Array.from(b.subarray(at, at + count));
  }
  const out = [];
  const lim = Math.min(count, 64);
  for (let i = 0; i < lim; i++) {
    if (type === 3) out.push(rd16(b, at + i * 2, le));
    else if (type === 8) { const v = rd16(b, at + i * 2, le); out.push(v > 32767 ? v - 65536 : v); }
    else if (type === 4) out.push(rd32(b, at + i * 4, le));
    else if (type === 9) { const v = rd32(b, at + i * 4, le); out.push(v > 2147483647 ? v - 4294967296 : v); }
    else if (type === 5) out.push([rd32(b, at + i * 8, le), rd32(b, at + i * 8 + 4, le)]);
    else if (type === 10) {
      let n = rd32(b, at + i * 8, le), d = rd32(b, at + i * 8 + 4, le);
      if (n > 2147483647) n -= 4294967296; if (d > 2147483647) d -= 4294967296;
      out.push([n, d]);
    }
    else if (type === 11 || type === 12) out.push(0);
  }
  void size;
  return out;
}

function ratio(r) { return r && r[1] ? r[0] / r[1] : 0; }

function dms(vals) {
  if (!Array.isArray(vals) || vals.length < 3) return null;
  return ratio(vals[0]) + ratio(vals[1]) / 60 + ratio(vals[2]) / 3600;
}

function round6(x) { return Math.round(x * 1e6) / 1e6; }

// Parses a TIFF block (an EXIF payload or a whole TIFF/RAW file). `base` is where the
// "II" or "MM" byte order mark sits. Returns raw directories and a plain summary.
function parseTiff(bytes, base, limit) {
  const b = toBytes(bytes);
  base = base || 0;
  const warnings = [];
  const out = { ok: false, littleEndian: false, ifds: {}, warnings, summary: null };
  if (base + 8 > b.length) { warnings.push('The EXIF block is too short.'); return out; }
  let le;
  if (b[base] === 0x49 && b[base + 1] === 0x49) le = true;
  else if (b[base] === 0x4D && b[base + 1] === 0x4D) le = false;
  else { warnings.push('The EXIF block has no byte-order mark.'); return out; }
  const magic = rd16(b, base + 2, le);
  if (magic !== 42 && magic !== 0x55 && magic !== 0x4F52) { warnings.push('The EXIF block is damaged.'); return out; }
  out.littleEndian = le;
  const seen = {};
  function load(name, off) {
    if (!off || seen[off]) return null;
    seen[off] = true;
    const ifd = readIfd(b, base, off, le, warnings);
    if (ifd) out.ifds[name] = ifd;
    return ifd;
  }
  const ifd0 = load('ifd0', rd32(b, base + 4, le));
  if (!ifd0) return out;
  out.ok = true;
  const get = (ifd, tag) => { const e = ifd && ifd.entries.find(x => x.tag === tag); return e ? e.value : undefined; };
  const exifOff = get(ifd0, 0x8769);
  const gpsOff = get(ifd0, 0x8825);
  if (exifOff) load('exif', exifOff[0]);
  if (gpsOff) load('gps', gpsOff[0]);
  if (ifd0.next) load('ifd1', ifd0.next);
  out.summary = summariseTiff(b, base, out.ifds, le);
  void limit;
  return out;
}

function tagValue(ifd, tag) {
  const e = ifd && ifd.entries.find(x => x.tag === tag);
  return e ? e.value : undefined;
}

function tagEntry(ifd, tag) { return ifd && ifd.entries.find(x => x.tag === tag); }

function str(v) { return typeof v === 'string' && v.trim() ? v.trim() : ''; }

function decodeUserComment(v, le) {
  if (!Array.isArray(v) || v.length < 8) return '';
  const head = String.fromCharCode.apply(null, v.slice(0, 8));
  const body = new Uint8Array(v.slice(8));
  let text = '';
  if (head.indexOf('ASCII') === 0) text = ascii(body, 0, body.length);
  else if (head.indexOf('UNICODE') === 0) text = utf16(body, 0, body.length, le);
  else text = utf8(body, 0, body.length);
  return text.replace(/\0+$/, '').trim();
}

function decodeXP(v) {
  if (!Array.isArray(v)) return '';
  const u = new Uint8Array(v);
  return utf16(u, 0, u.length, true).trim();
}

function summariseTiff(b, base, ifds, le) {
  const i0 = ifds.ifd0, ex = ifds.exif, gp = ifds.gps, i1 = ifds.ifd1;
  const s = {
    orientation: 1, make: '', model: '', software: '', hostComputer: '', description: '',
    artist: '', copyright: '', owner: '', dateTime: '', dateTaken: '', dateDigitized: '', offsetTime: '',
    lensMake: '', lensModel: '', bodySerial: '', lensSerial: '', uniqueId: '', userComment: '',
    xpTitle: '', xpComment: '', xpAuthor: '', xpKeywords: '', xpSubject: '',
    exposure: null, gps: null, gpsEmpty: false, makerNoteBytes: 0, thumbnail: null, rating: 0,
    width: 0, height: 0
  };
  const o = tagValue(i0, 0x0112);
  if (Array.isArray(o) && o[0] >= 1 && o[0] <= 8) s.orientation = o[0];
  s.make = str(tagValue(i0, 0x010F));
  s.model = str(tagValue(i0, 0x0110));
  s.software = str(tagValue(i0, 0x0131));
  s.hostComputer = str(tagValue(i0, 0x013C));
  s.description = str(tagValue(i0, 0x010E));
  s.artist = str(tagValue(i0, 0x013B));
  s.copyright = str(tagValue(i0, 0x8298));
  s.dateTime = str(tagValue(i0, 0x0132));
  s.xpTitle = decodeXP(tagValue(i0, 0x9C9B));
  s.xpComment = decodeXP(tagValue(i0, 0x9C9C));
  s.xpAuthor = decodeXP(tagValue(i0, 0x9C9D));
  s.xpKeywords = decodeXP(tagValue(i0, 0x9C9E));
  s.xpSubject = decodeXP(tagValue(i0, 0x9C9F));
  const w0 = tagValue(i0, 0x0100), h0 = tagValue(i0, 0x0101);
  if (Array.isArray(w0) && Array.isArray(h0)) { s.width = w0[0]; s.height = h0[0]; }
  s.bodySerial = str(tagValue(i0, 0xA431));
  if (ex) {
    s.dateTaken = str(tagValue(ex, 0x9003));
    s.dateDigitized = str(tagValue(ex, 0x9004));
    s.offsetTime = str(tagValue(ex, 0x9011)) || str(tagValue(ex, 0x9010));
    s.owner = str(tagValue(ex, 0xA430));
    s.bodySerial = str(tagValue(ex, 0xA431)) || s.bodySerial;
    s.lensSerial = str(tagValue(ex, 0xA435));
    s.lensMake = str(tagValue(ex, 0xA433));
    s.lensModel = str(tagValue(ex, 0xA434));
    s.uniqueId = str(tagValue(ex, 0xA420));
    s.userComment = decodeUserComment(tagValue(ex, 0x9286), le);
    const mn = tagEntry(ex, 0x927C);
    if (mn) s.makerNoteBytes = mn.count;
    const et = tagValue(ex, 0x829A), fn = tagValue(ex, 0x829D), iso = tagValue(ex, 0x8827), fl = tagValue(ex, 0x920A);
    if (et || fn || iso || fl) {
      s.exposure = {
        time: Array.isArray(et) ? et[0] : null,
        fnumber: Array.isArray(fn) ? fn[0] : null,
        iso: Array.isArray(iso) ? iso[0] : null,
        focal: Array.isArray(fl) ? fl[0] : null
      };
    }
    const px = tagValue(ex, 0xA002), py = tagValue(ex, 0xA003);
    if (Array.isArray(px) && Array.isArray(py) && !s.width) { s.width = px[0]; s.height = py[0]; }
  }
  if (gp) {
    const lat = dms(tagValue(gp, 0x0002)), lon = dms(tagValue(gp, 0x0004));
    const latRef = str(tagValue(gp, 0x0001)) || 'N', lonRef = str(tagValue(gp, 0x0003)) || 'E';
    if (lat !== null && lon !== null) {
      if (lat === 0 && lon === 0) s.gpsEmpty = true;
      else if (lat <= 90 && lon <= 180) {
        const g = {
          lat: round6(latRef.toUpperCase() === 'S' ? -lat : lat),
          lon: round6(lonRef.toUpperCase() === 'W' ? -lon : lon),
          alt: null, accuracy: null, direction: null, date: ''
        };
        const alt = tagValue(gp, 0x0006), altRef = tagValue(gp, 0x0005);
        if (Array.isArray(alt)) g.alt = Math.round(ratio(alt[0]) * (Array.isArray(altRef) && altRef[0] === 1 ? -10 : 10)) / 10;
        const acc = tagValue(gp, 0x001F);
        if (Array.isArray(acc)) g.accuracy = Math.round(ratio(acc[0]) * 10) / 10;
        const dir = tagValue(gp, 0x0011);
        if (Array.isArray(dir)) g.direction = Math.round(ratio(dir[0]));
        g.date = str(tagValue(gp, 0x001D));
        s.gps = g;
      }
    } else if (gp.entries.length) {
      s.gpsEmpty = gp.entries.length <= 2;
    }
  }
  if (i1) {
    const off = tagValue(i1, 0x0201), len = tagValue(i1, 0x0202);
    if (Array.isArray(off) && Array.isArray(len) && len[0] > 0 && base + off[0] + len[0] <= b.length) {
      s.thumbnail = { offset: base + off[0], length: len[0] };
      const t = b.subarray(base + off[0], base + off[0] + len[0]);
      const f = jpegFrameSize(t);
      if (f) { s.thumbnail.width = f.width; s.thumbnail.height = f.height; }
    }
  }
  const r = tagValue(i0, 0x4746);
  if (Array.isArray(r)) s.rating = r[0];
  return s;
}

// Reads just the frame size of a JPEG (used for embedded previews).
function jpegFrameSize(b) {
  if (b.length < 4 || b[0] !== 0xFF || b[1] !== 0xD8) return null;
  let o = 2;
  while (o + 4 <= b.length) {
    if (b[o] !== 0xFF) return null;
    const m = b[o + 1];
    if (m === 0xFF) { o++; continue; }
    if (m === 0xD8 || (m >= 0xD0 && m <= 0xD7) || m === 0x01) { o += 2; continue; }
    if (m === 0xD9 || m === 0xDA) return null;
    const len = rd16(b, o + 2);
    if (isSof(m) && o + 9 <= b.length) return { height: rd16(b, o + 5), width: rd16(b, o + 7) };
    o += 2 + len;
  }
  return null;
}

function isSof(m) {
  return (m >= 0xC0 && m <= 0xC3) || (m >= 0xC5 && m <= 0xC7) || (m >= 0xC9 && m <= 0xCB) || (m >= 0xCD && m <= 0xCF);
}

// ---------------------------------------------------------------------------
// XMP: Adobe's XML metadata packet. Read with patterns rather than a full XML
// parser so the same code runs in Node and the browser.
// ---------------------------------------------------------------------------

function xmlUnescape(s) {
  return String(s)
    .replace(/&#x([0-9a-fA-F]+);/g, (m, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (m, d) => String.fromCodePoint(parseInt(d, 10)))
    .replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
}

function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

function xmpValues(xml, name) {
  const out = [];
  const n = escRe(name);
  const attr = new RegExp('\\s' + n + '\\s*=\\s*"([^"]*)"', 'g');
  let m;
  while ((m = attr.exec(xml))) out.push(xmlUnescape(m[1]));
  const attr2 = new RegExp('\\s' + n + "\\s*=\\s*'([^']*)'", 'g');
  while ((m = attr2.exec(xml))) out.push(xmlUnescape(m[1]));
  const el = new RegExp('<' + n + '(\\s[^>]*)?>([\\s\\S]*?)</' + n + '>', 'g');
  while ((m = el.exec(xml))) {
    const inner = m[2];
    if (/<rdf:li/.test(inner)) {
      const li = /<rdf:li(?:\s[^>]*)?>([\s\S]*?)<\/rdf:li>/g;
      let k;
      while ((k = li.exec(inner))) { const v = k[1].replace(/<[^>]+>/g, '').trim(); if (v) out.push(xmlUnescape(v)); }
    } else {
      const v = inner.replace(/<[^>]+>/g, '').trim();
      if (v) out.push(xmlUnescape(v));
    }
  }
  return out.filter(v => v !== '');
}

function xmpCoord(v) {
  // XMP writes "51,30.1234N" or "51,30,7.4N" or a plain decimal.
  const m = /^\s*(\d+(?:\.\d+)?)(?:,(\d+(?:\.\d+)?))?(?:,(\d+(?:\.\d+)?))?\s*([NSEW])\s*$/i.exec(v || '');
  if (m) {
    let d = parseFloat(m[1]) + (m[2] ? parseFloat(m[2]) / 60 : 0) + (m[3] ? parseFloat(m[3]) / 3600 : 0);
    if (/[SW]/i.test(m[4])) d = -d;
    return round6(d);
  }
  const f = parseFloat(v);
  return isFinite(f) ? round6(f) : null;
}

function uniq(list) {
  const seen = {}, out = [];
  for (const v of list) { const k = String(v).trim(); if (k && !seen[k.toLowerCase()]) { seen[k.toLowerCase()] = 1; out.push(k); } }
  return out;
}

function parseXmp(xml) {
  const x = String(xml || '');
  const v = name => xmpValues(x, name);
  const first = name => v(name)[0] || '';
  const s = {
    creators: uniq(v('dc:creator')),
    rights: first('dc:rights'),
    title: first('dc:title'),
    description: first('dc:description'),
    keywords: uniq(v('dc:subject')),
    creatorTool: first('xmp:CreatorTool'),
    rating: first('xmp:Rating'),
    city: first('photoshop:City'),
    state: first('photoshop:State'),
    country: first('photoshop:Country'),
    location: first('Iptc4xmpCore:Location'),
    people: uniq(v('Iptc4xmpExt:PersonInImage').concat(v('mwg-rs:Name'), v('MPReg:PersonDisplayName'))),
    contact: uniq(v('Iptc4xmpCore:CiEmailWork').concat(v('Iptc4xmpCore:CiTelWork'), v('Iptc4xmpCore:CiAdrExtadr'), v('Iptc4xmpCore:CiUrlWork'))),
    gps: null,
    historySteps: (x.match(/stEvt:action/g) || []).length,
    historyAgents: uniq(v('stEvt:softwareAgent')),
    documentIds: uniq(v('xmpMM:DocumentID').concat(v('xmpMM:OriginalDocumentID'), v('xmpMM:InstanceID'))),
    motionPhoto: /GCamera:MotionPhoto\s*=\s*["']1|GCamera:MicroVideo\s*=\s*["']1|<GCamera:MotionPhoto>1/.test(x),
    rawSettings: /crs:Version|crs:ProcessVersion/.test(x),
    aiTool: first('xmp:CreatorTool') && /generat|diffusion|ai\b/i.test(first('xmp:CreatorTool')) ? first('xmp:CreatorTool') : '',
    bytes: x.length
  };
  const lat = first('exif:GPSLatitude'), lon = first('exif:GPSLongitude');
  if (lat && lon) {
    const a = xmpCoord(lat), o = xmpCoord(lon);
    if (a !== null && o !== null && !(a === 0 && o === 0)) s.gps = { lat: a, lon: o, alt: null, accuracy: null, direction: null, date: '' };
  }
  return s;
}

// ---------------------------------------------------------------------------
// IPTC (the older newsroom block, inside Photoshop's APP13 segment).
// ---------------------------------------------------------------------------

const IPTC_FIELDS = { 5: 'title', 25: 'keywords', 80: 'byline', 85: 'bylineTitle', 90: 'city', 92: 'sublocation', 95: 'province', 101: 'country', 105: 'headline', 110: 'credit', 115: 'source', 116: 'copyright', 118: 'contact', 120: 'caption', 122: 'writer' };

function decodeMaybeUtf8(b, s, e) {
  const t = utf8(b, s, e);
  return t.indexOf('�') >= 0 ? latin1(b, s, e) : t;
}

function parseIptc(b, s, e) {
  const out = { keywords: [] };
  let o = s;
  while (o + 5 <= e) {
    if (b[o] !== 0x1C) { o++; continue; }
    const rec = b[o + 1], ds = b[o + 2];
    let len = rd16(b, o + 3);
    let at = o + 5;
    if (len & 0x8000) { const n = len & 0x7FFF; len = 0; for (let i = 0; i < n; i++) len = len * 256 + b[at + i]; at += n; }
    if (at + len > e) break;
    if (rec === 2 && IPTC_FIELDS[ds]) {
      const val = decodeMaybeUtf8(b, at, at + len).trim();
      const key = IPTC_FIELDS[ds];
      if (key === 'keywords') out.keywords.push(val);
      else if (val && !out[key]) out[key] = val;
    }
    o = at + len;
  }
  return out;
}

function parsePhotoshopIrb(b, s, e) {
  // "Photoshop 3.0\0" then 8BIM resources. Resource 0x0404 is IPTC.
  let o = s;
  let iptc = null;
  let resources = 0;
  while (o + 12 <= e && startsWithAscii(b, o, '8BIM')) {
    const id = rd16(b, o + 4);
    const nameLen = b[o + 6];
    let p = o + 7 + nameLen;
    if ((nameLen + 1) % 2) p++;
    if (p + 4 > e) break;
    const size = rd32(b, p);
    const at = p + 4;
    if (at + size > e) break;
    resources++;
    if (id === 0x0404) iptc = parseIptc(b, at, at + size);
    o = at + size + (size % 2);
  }
  return { iptc, resources };
}

// ---------------------------------------------------------------------------
// ICC colour profiles: only the name is read ("Display P3", "sRGB IEC61966-2.1").
// ---------------------------------------------------------------------------

function iccName(p) {
  if (!p || p.length < 132) return '';
  const n = rd32(p, 128);
  for (let i = 0; i < n && 132 + i * 12 + 12 <= p.length; i++) {
    const e = 132 + i * 12;
    if (!startsWithAscii(p, e, 'desc')) continue;
    const off = rd32(p, e + 4), size = rd32(p, e + 8);
    if (off + size > p.length || size < 12) return '';
    if (startsWithAscii(p, off, 'desc')) {
      const len = rd32(p, off + 8);
      return ascii(p, off + 12, Math.min(off + 12 + len, p.length)).replace(/\0+$/, '').trim();
    }
    if (startsWithAscii(p, off, 'mluc')) {
      const recs = rd32(p, off + 8);
      if (recs < 1) return '';
      const len = rd32(p, off + 20), so = rd32(p, off + 24);
      return utf16(p, off + so, Math.min(off + so + len, p.length), false).trim();
    }
  }
  return '';
}
