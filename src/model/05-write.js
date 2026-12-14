// ---------------------------------------------------------------------------
// Writing EXIF. Used to keep the turn-the-picture note (and anything the person
// chooses to keep) when everything else is removed, and to build the samples.
// ---------------------------------------------------------------------------

function encodeTiffValue(type, value) {
  if (type === 2) {
    const t = encodeUtf8(String(value));
    const out = new Uint8Array(t.length + 1);
    out.set(t);
    return out;
  }
  if (type === 1 || type === 6 || type === 7) return value instanceof Uint8Array ? value : new Uint8Array(value);
  const vals = Array.isArray(value) ? value : [value];
  const size = TYPE_SIZE[type];
  const out = new Uint8Array(size * vals.length);
  vals.forEach((v, i) => {
    const o = i * size;
    if (type === 3 || type === 8) out.set(be16(v & 0xFFFF), o);
    else if (type === 4 || type === 9) out.set(be32(v >>> 0), o);
    else if (type === 5 || type === 10) { out.set(be32(v[0] >>> 0), o); out.set(be32(v[1] >>> 0), o + 4); }
  });
  return out;
}

// spec: { ifd0: [[tag, type, value]], exif: [...], gps: [...], thumbnail: Uint8Array }
function buildTiff(spec) {
  const mk = list => (list || []).map(e => {
    const data = encodeTiffValue(e[1], e[2]);
    return { tag: e[0], type: e[1], count: e[1] === 2 || e[1] === 1 || e[1] === 6 || e[1] === 7 ? data.length : data.length / TYPE_SIZE[e[1]], data };
  }).sort((a, b) => a.tag - b.tag);
  const exif = mk(spec.exif), gps = mk(spec.gps);
  const ifd0List = (spec.ifd0 || []).slice();
  if (exif.length) ifd0List.push([0x8769, 4, [0]]);
  if (gps.length) ifd0List.push([0x8825, 4, [0]]);
  const ifd0 = mk(ifd0List);
  const thumb = spec.thumbnail && spec.thumbnail.length ? spec.thumbnail : null;
  const ifd1 = thumb ? mk([[0x0103, 3, [6]], [0x0201, 4, [0]], [0x0202, 4, [thumb.length]]]) : [];
  const dirs = [{ name: 'ifd0', entries: ifd0 }];
  if (exif.length) dirs.push({ name: 'exif', entries: exif });
  if (gps.length) dirs.push({ name: 'gps', entries: gps });
  if (ifd1.length) dirs.push({ name: 'ifd1', entries: ifd1 });
  let pos = 8;
  for (const d of dirs) {
    d.at = pos;
    pos += 2 + 12 * d.entries.length + 4;
    for (const e of d.entries) {
      if (e.data.length > 4) { e.off = pos; pos += e.data.length + (e.data.length & 1); }
    }
  }
  const thumbAt = pos;
  if (thumb) pos += thumb.length;
  const at = name => { const d = dirs.find(x => x.name === name); return d ? d.at : 0; };
  for (const d of dirs) {
    for (const e of d.entries) {
      if (d.name === 'ifd0' && e.tag === 0x8769) e.data = be32(at('exif'));
      if (d.name === 'ifd0' && e.tag === 0x8825) e.data = be32(at('gps'));
      if (d.name === 'ifd1' && e.tag === 0x0201) e.data = be32(thumbAt);
    }
  }
  const out = new Uint8Array(pos);
  out.set([0x4D, 0x4D, 0x00, 0x2A, 0x00, 0x00, 0x00, 0x08], 0);
  for (const d of dirs) {
    let o = d.at;
    out.set(be16(d.entries.length), o); o += 2;
    for (const e of d.entries) {
      out.set(be16(e.tag), o); out.set(be16(e.type), o + 2); out.set(be32(e.count), o + 4);
      if (e.data.length <= 4) out.set(e.data, o + 8);
      else { out.set(be32(e.off), o + 8); out.set(e.data, e.off); }
      o += 12;
    }
    const next = d.name === 'ifd0' && ifd1.length ? at('ifd1') : 0;
    out.set(be32(next), o);
  }
  if (thumb) out.set(thumb, thumbAt);
  return out;
}

function exifApp1(tiff) {
  const len = 2 + 6 + tiff.length;
  if (len > 65535) throw new Error('The EXIF block is too large for a JPEG segment.');
  return concatBytes([new Uint8Array([0xFF, 0xE1]), be16(len), asciiBytes('Exif\0\0'), tiff]);
}

function gpsRationals(deg) {
  const a = Math.abs(deg);
  const d = Math.floor(a);
  const mf = (a - d) * 60;
  const m = Math.floor(mf);
  const s = Math.round((mf - m) * 60 * 10000);
  return [[d, 1], [m, 1], [s, 10000]];
}

// Friendly fields (used to build the samples) to an EXIF spec.
function exifSpecFromFields(f) {
  const ifd0 = [], exif = [], gps = [];
  if (f.make) ifd0.push([0x010F, 2, f.make]);
  if (f.model) ifd0.push([0x0110, 2, f.model]);
  if (f.orientation && f.orientation !== 1) ifd0.push([0x0112, 3, [f.orientation]]);
  if (f.software) ifd0.push([0x0131, 2, f.software]);
  if (f.dateTime) ifd0.push([0x0132, 2, f.dateTime]);
  if (f.artist) ifd0.push([0x013B, 2, f.artist]);
  if (f.hostComputer) ifd0.push([0x013C, 2, f.hostComputer]);
  if (f.copyright) ifd0.push([0x8298, 2, f.copyright]);
  if (f.description) ifd0.push([0x010E, 2, f.description]);
  if (f.exposure) {
    const e = f.exposure;
    if (e.time) exif.push([0x829A, 5, [e.time]]);
    if (e.fnumber) exif.push([0x829D, 5, [e.fnumber]]);
    if (e.iso) exif.push([0x8827, 3, [e.iso]]);
    if (e.focal) exif.push([0x920A, 5, [e.focal]]);
  }
  if (f.dateTaken) { exif.push([0x9003, 2, f.dateTaken]); exif.push([0x9004, 2, f.dateTaken]); }
  if (f.offset) exif.push([0x9011, 2, f.offset]);
  if (f.makerNoteBytes) {
    const mn = new Uint8Array(f.makerNoteBytes);
    let s = 12345;
    for (let i = 0; i < mn.length; i++) { s = (s * 1103515245 + 12345) & 0x7FFFFFFF; mn[i] = s >> 16 & 255; }
    exif.push([0x927C, 7, mn]);
  }
  if (f.userComment) exif.push([0x9286, 7, concatBytes([asciiBytes('ASCII\0\0\0'), asciiBytes(f.userComment)])]);
  if (f.uniqueId) exif.push([0xA420, 2, f.uniqueId]);
  if (f.owner) exif.push([0xA430, 2, f.owner]);
  if (f.bodySerial) exif.push([0xA431, 2, f.bodySerial]);
  if (f.lensModel) exif.push([0xA434, 2, f.lensModel]);
  if (f.lensSerial) exif.push([0xA435, 2, f.lensSerial]);
  if (f.gps) {
    const g = f.gps;
    gps.push([0x0000, 1, [2, 3, 0, 0]]);
    gps.push([0x0001, 2, g.lat < 0 ? 'S' : 'N']);
    gps.push([0x0002, 5, gpsRationals(g.lat)]);
    gps.push([0x0003, 2, g.lon < 0 ? 'W' : 'E']);
    gps.push([0x0004, 5, gpsRationals(g.lon)]);
    if (g.alt !== undefined) { gps.push([0x0005, 1, [g.alt < 0 ? 1 : 0]]); gps.push([0x0006, 5, [[Math.round(Math.abs(g.alt) * 10), 10]]]); }
    if (g.direction !== undefined) { gps.push([0x0010, 2, 'T']); gps.push([0x0011, 5, [[Math.round(g.direction * 100), 100]]]); }
    if (g.date) gps.push([0x001D, 2, g.date]);
    if (g.accuracy !== undefined) gps.push([0x001F, 5, [[Math.round(g.accuracy * 10), 10]]]);
  }
  return { ifd0, exif, gps, thumbnail: f.thumbnail || null };
}

// Which EXIF tags each keep-choice carries over.
const KEEP_TAGS = {
  when: { ifd0: [], exif: [0x9003, 0x9011] },
  device: { ifd0: [0x010F, 0x0110, 0x0131], exif: [0x829A, 0x829D, 0x8827, 0x920A, 0xA405, 0xA433, 0xA434] },
  people: { ifd0: [0x013B, 0x8298, 0x9C9D], exif: [] },
  serials: { ifd0: [0xA431], exif: [0xA430, 0xA431, 0xA435, 0xA420] }
};

function copyEntry(b, e) {
  let v = e.value;
  if (v && !Array.isArray(v) && typeof v === 'object' && v.bytesAt !== undefined) v = b.subarray(v.bytesAt, v.bytesAt + v.length);
  if ((e.type === 5 || e.type === 10 || e.type === 3 || e.type === 4 || e.type === 8 || e.type === 9) && Array.isArray(v) && v.length < e.count) return null;
  return [e.tag, e.type, v];
}

// Builds the EXIF to write into a cleaned copy. `rotateNote` keeps the orientation tag
// (lossless copies keep the pixels as stored, so they still need it).
function keptExifSpec(b, rec, policy, rotateNote) {
  const raw = rec.exifRaw;
  const spec = { ifd0: [], exif: [], gps: [] };
  const o = rec.orientation || 1;
  if (rotateNote && o !== 1) spec.ifd0.push([0x0112, 3, [o]]);
  if (raw && raw.ok) {
    for (const g of ['when', 'device', 'people', 'serials']) {
      if (!policy || !policy[g]) continue;
      for (const where of ['ifd0', 'exif']) {
        const ifd = raw.ifds[where];
        if (!ifd) continue;
        for (const tag of KEEP_TAGS[g][where]) {
          const e = ifd.entries.find(x => x.tag === tag);
          if (!e) continue;
          const c = copyEntry(b, e);
          if (c && !spec[where].some(x => x[0] === tag)) spec[where].push(c);
        }
      }
    }
    if (policy && policy.where && raw.ifds.gps) {
      // The satellite date and time belong to "when", so they stay only if that is kept too.
      for (const e of raw.ifds.gps.entries) {
        if ((e.tag === 0x0007 || e.tag === 0x001D) && !policy.when) continue;
        const c = copyEntry(b, e);
        if (c) spec.gps.push(c);
      }
    }
  }
  if (!spec.ifd0.length && !spec.exif.length && !spec.gps.length) return null;
  return spec;
}

// ---------------------------------------------------------------------------
// Removing hidden details without touching the picture (no re-saving, no quality loss).
// ---------------------------------------------------------------------------

const PNG_KEEP = ['IHDR', 'PLTE', 'IDAT', 'IEND', 'tRNS', 'gAMA', 'cHRM', 'sRGB', 'iCCP', 'sBIT', 'pHYs', 'bKGD', 'acTL', 'fcTL', 'fdAT', 'cICP', 'mDCv', 'cLLi'];

function pngChunk(type, data) {
  const t = asciiBytes(type);
  const body = concatBytes([t, data]);
  return concatBytes([be32(data.length), body, be32(crc32(body))]);
}

function stripBytes(bytes, rec, policy) {
  const b = toBytes(bytes);
  rec = rec || analyseFile(b, 'file');
  const notes = [];
  const spec = keptExifSpec(b, rec, policy, true);
  if (rec.kind === 'jpeg') {
    const j = rec.jpeg || parseJpeg(b);
    const app1 = spec ? exifApp1(buildTiff(spec)) : null;
    const parts = [new Uint8Array([0xFF, 0xD8])];
    let wrote = false;
    for (const seg of j.segments) {
      const isApp = (seg.marker >= 0xE0 && seg.marker <= 0xEF) || seg.marker === 0xFE;
      if (isApp && !(seg.type === 'jfif' || seg.type === 'icc' || seg.type === 'adobe')) continue;
      if (seg.type !== 'jfif' && app1 && !wrote) { parts.push(app1); wrote = true; }
      parts.push(b.subarray(seg.offset, seg.type === 'sos' ? seg.scanEnd : seg.end));
      if (seg.type === 'jfif' && app1 && !wrote) { parts.push(app1); wrote = true; }
    }
    if (app1 && !wrote) parts.push(app1);
    parts.push(new Uint8Array([0xFF, 0xD9]));
    if (j.eoi < 0) notes.push('The original was cut short; the copy is given a proper ending so more programs open it, but the missing part of the picture cannot be brought back.');
    return { bytes: concatBytes(parts), notes };
  }
  if (rec.kind === 'png') {
    const p = rec.png || parsePng(b);
    const parts = [b.subarray(0, 8)];
    for (const ch of p.chunks) {
      const critical = ch.type.charCodeAt(0) < 97;
      if (!(critical || PNG_KEEP.indexOf(ch.type) >= 0)) continue;
      if (ch.cut) { parts.push(b.subarray(ch.offset, ch.end)); continue; }
      parts.push(b.subarray(ch.offset, ch.end + 4));
      if (ch.type === 'IHDR' && spec) parts.push(pngChunk('eXIf', buildTiff(spec)));
    }
    if (!p.iend) notes.push('The original was cut short; the copy keeps what was there.');
    return { bytes: concatBytes(parts), notes };
  }
  if (rec.kind === 'webp') {
    const w = rec.webp || parseWebp(b);
    const keep = [];
    let vp8x = null;
    for (const ch of w.chunks) {
      if (ch.type === 'EXIF' || ch.type === 'XMP ') continue;
      const data = b.subarray(ch.start, ch.end);
      if (ch.type === 'VP8X') { vp8x = new Uint8Array(data); keep.push({ type: ch.type, data: vp8x }); }
      else keep.push({ type: ch.type, data });
    }
    if (vp8x) {
      vp8x[0] &= ~(0x08 | 0x04);
      if (spec) { vp8x[0] |= 0x08; keep.push({ type: 'EXIF', data: buildTiff(spec) }); }
    } else if (spec) {
      notes.push('This simple WebP cannot carry a turn-the-picture note, so it is left as stored.');
    }
    const parts = [];
    for (const c of keep) {
      parts.push(asciiBytes(c.type), le32(c.data.length), c.data);
      if (c.data.length & 1) parts.push(new Uint8Array([0]));
    }
    const body = concatBytes(parts);
    return { bytes: concatBytes([asciiBytes('RIFF'), le32(body.length + 4), asciiBytes('WEBP'), body]), notes };
  }
  if (rec.kind === 'gif') {
    const g = rec.gif || parseGif(b);
    const first = g.blocks.length ? g.blocks[0].start : b.length;
    const parts = [b.subarray(0, first)];
    for (const bl of g.blocks) if (bl.kind !== 'comment' && bl.kind !== 'xmp') parts.push(b.subarray(bl.start, bl.end));
    if (!g.trailer) parts.push(new Uint8Array([0x3B]));
    return { bytes: concatBytes(parts), notes };
  }
  if (rec.kind === 'bmp') return { bytes: b, notes: ['BMP files carry no hidden details; copied as it is.'] };
  return { bytes: null, notes: ['Hidden details cannot be removed from a ' + rec.label + ' without converting it.'] };
}

// Checks a finished file: does anything the person asked to remove survive?
function verifyOutput(bytes, name, policy) {
  const rec = analyseFile(bytes, name);
  const left = rec.hidden.filter(h => {
    const g = GROUPS.find(x => x.id === h.group);
    if (!g) return true;
    if (g.canKeep && policy && policy[g.id]) return false;
    return true;
  });
  return {
    ok: left.length === 0 && !rec.problems.some(p => p.level === 'stop'),
    left,
    width: rec.width, height: rec.height, kind: rec.kind, orientation: rec.orientation,
    problems: rec.problems
  };
}

// ---------------------------------------------------------------------------
// Planning the packed copies: presets, sizes, formats, the size search.
// ---------------------------------------------------------------------------

const PRESETS = [
  { id: 'email', label: 'Email and chat', longEdge: 2048, format: 'jpeg', quality: 0.82, maxBytes: 0,
    note: 'Sharp on any phone or laptop screen, small enough to send a dozen at once.' },
  { id: 'portal', label: 'Upload form, 2 MB limit', longEdge: 4000, format: 'jpeg', quality: 0.9, limitMB: 2,
    note: 'For application portals and forms that refuse anything over 2 MB.' },
  { id: 'web', label: 'Web page', longEdge: 1600, format: 'webp', quality: 0.8, limitMB: 0.5,
    note: 'Wide enough for a full-width picture on a website, light enough to load quickly.' },
  { id: 'social', label: 'Social post, 4:5', aspect: [4, 5], width: 1080, height: 1350, format: 'jpeg', quality: 0.9,
    note: 'Cropped to the tall 4:5 shape feeds show largest, at the size they display.' },
  { id: 'original', label: 'Same pixels, nothing hidden', lossless: true, format: 'keep',
    note: 'No resizing and no re-saving: only the hidden details are removed, so quality is untouched.' }
];

// "2 MB" means 2,000,000 bytes on some sites and 2,097,152 on others, so aim under
// the smaller with a little room to spare.
function limitToBytes(mb) {
  if (!mb || mb <= 0) return 0;
  return Math.floor(mb * 1e6 * 0.97);
}

function resolvePreset(id, custom) {
  const base = PRESETS.find(p => p.id === id) || PRESETS[0];
  const p = Object.assign({}, base, custom || {});
  p.maxBytes = p.lossless ? 0 : limitToBytes(p.limitMB || 0);
  return p;
}

function planSize(w, h, preset, focus) {
  focus = focus || { x: 0.5, y: 0.5 };
  const out = { width: w, height: h, crop: null, scale: 1 };
  if (!w || !h) return out;
  if (preset.lossless) return out;
  let cw = w, ch = h, cx = 0, cy = 0;
  if (preset.aspect) {
    const a = preset.aspect[0] / preset.aspect[1];
    if (w / h > a) { cw = Math.round(h * a); ch = h; } else { cw = w; ch = Math.round(w / a); }
    cx = Math.round(Math.min(w - cw, Math.max(0, focus.x * w - cw / 2)));
    cy = Math.round(Math.min(h - ch, Math.max(0, focus.y * h - ch / 2)));
    if (cw !== w || ch !== h) out.crop = { x: cx, y: cy, width: cw, height: ch };
  }
  let scale = 1;
  if (preset.width && preset.height) scale = Math.min(1, preset.width / cw, preset.height / ch);
  else if (preset.longEdge) scale = Math.min(1, preset.longEdge / Math.max(cw, ch));
  out.scale = scale;
  out.width = Math.max(1, Math.round(cw * scale));
  out.height = Math.max(1, Math.round(ch * scale));
  return out;
}

// Shapes a packed copy can be cut to. "Keep" leaves the photo's own shape.
const ASPECTS = [
  { id: 'keep', label: 'Keep its shape', ratio: null },
  { id: '4:5', label: '4:5, tall post', ratio: [4, 5] },
  { id: '1:1', label: '1:1, square', ratio: [1, 1] },
  { id: '16:9', label: '16:9, wide banner', ratio: [16, 9] },
  { id: '3:2', label: '3:2, classic print', ratio: [3, 2] },
  { id: '9:16', label: '9:16, story', ratio: [9, 16] }
];

function aspectId(ratio) {
  if (!ratio) return 'keep';
  const a = ASPECTS.find(x => x.ratio && x.ratio[0] === ratio[0] && x.ratio[1] === ratio[1]);
  return a ? a.id : 'keep';
}

// Where to cut a shape from a picture so the most detail stays in: slides the window
// along the long side over a small greyscale copy, scoring edges (|dx| + |dy|) with a
// gentle pull towards the middle. Returns the focus as fractions of width and height.
function bestCropFocus(gray, w, h, ratio) {
  const a = ratio[0] / ratio[1];
  const centre = { x: 0.5, y: 0.5 };
  if (!w || !h) return centre;
  const horiz = w / h > a;
  const win = horiz ? Math.round(h * a) : Math.round(w / a);
  const len = horiz ? w : h;
  if (win >= len) return centre;
  const line = new Array(len).fill(0);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      const e = (x + 1 < w ? Math.abs(gray[i + 1] - gray[i]) : 0) + (y + 1 < h ? Math.abs(gray[i + w] - gray[i]) : 0);
      line[horiz ? x : y] += e;
    }
  }
  let sum = 0;
  for (let i = 0; i < win; i++) sum += line[i];
  const slack = len - win;
  let best = -1, bestAt = 0, bestOff = 2;
  for (let at = 0; at <= slack; at++) {
    if (at > 0) sum += line[at + win - 1] - line[at - 1];
    // A pull of up to 15% towards the middle; on a tie the more central place wins,
    // so flat pictures stay centred.
    const off = Math.abs(at - slack / 2) / (slack / 2);
    const score = sum * (1 - 0.15 * off);
    if (score > best + 1e-9 || (Math.abs(score - best) <= 1e-9 && off < bestOff)) { best = score; bestAt = at; bestOff = off; }
  }
  const f = Math.round((bestAt + win / 2) / len * 1000) / 1000;
  return horiz ? { x: f, y: 0.5 } : { x: 0.5, y: f };
}

// ---------------------------------------------------------------------------
// Look-alikes: near-identical shots (bursts, a second try) and which is sharpest.
// ---------------------------------------------------------------------------

// A 64-bit difference hash from a 9 x 8 greyscale copy: each bit says whether a pixel
// is darker than its right-hand neighbour by more than a hair (2 levels), so flat sky
// and grass do not flip bits. Near-identical pictures differ in few bits.
function dhash(gray) {
  let hi = 0, lo = 0;
  for (let y = 0; y < 8; y++) {
    for (let x = 0; x < 8; x++) {
      const bit = gray[y * 9 + x] + 2 < gray[y * 9 + x + 1] ? 1 : 0;
      if (y < 4) hi = (hi * 2 + bit) >>> 0; else lo = (lo * 2 + bit) >>> 0;
    }
  }
  return ('00000000' + hi.toString(16)).slice(-8) + ('00000000' + lo.toString(16)).slice(-8);
}

function hamming(a, b) {
  let n = 0;
  for (let i = 0; i < 16; i++) {
    let v = parseInt(a[i], 16) ^ parseInt(b[i], 16);
    while (v) { n += v & 1; v >>= 1; }
  }
  return n;
}

// How sharp a picture is: the variance of its Laplacian (edges), on a greyscale copy.
function sharpness(gray, w, h) {
  let sum = 0, sq = 0, n = 0;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x;
      const v = 4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - w] - gray[i + w];
      sum += v; sq += v * v; n++;
    }
  }
  if (!n) return 0;
  const mean = sum / n;
  return Math.round(sq / n - mean * mean);
}

const LOOKALIKE_BITS = 10;

// Groups near-identical shots. items: [{ hash }]. Returns groups of two or more indexes.
function lookAlikeGroups(items, bits) {
  bits = bits === undefined || bits === null ? LOOKALIKE_BITS : bits;
  const parent = items.map((it, i) => i);
  const find = i => (parent[i] === i ? i : (parent[i] = find(parent[i])));
  for (let a = 0; a < items.length; a++) {
    if (!items[a].hash) continue;
    for (let b = a + 1; b < items.length; b++) {
      if (items[b].hash && hamming(items[a].hash, items[b].hash) <= bits) parent[find(b)] = find(a);
    }
  }
  const by = {};
  items.forEach((it, i) => { if (it.hash) (by[find(i)] || (by[find(i)] = [])).push(i); });
  return Object.keys(by).map(k => by[k]).filter(g => g.length > 1).sort((a, b) => a[0] - b[0]);
}

// The one to keep from a group: the sharpest, then the bigger file, then the first.
function sharpestOf(group, items) {
  return group.slice().sort((a, b) => (items[b].sharpness || 0) - (items[a].sharpness || 0) || (items[b].size || 0) - (items[a].size || 0) || a - b)[0];
}

// Pixels to facts: transparency, and whether it is a photo or flat artwork/screenshot.
function classifyPixels(rgba, w, h) {
  let transparent = 0, flat = 0, pairs = 0;
  const seen = new Set();
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (rgba[i + 3] < 250) transparent++;
      seen.add(((rgba[i] >> 3) << 10) | ((rgba[i + 1] >> 3) << 5) | (rgba[i + 2] >> 3));
      if (x + 1 < w) {
        pairs++;
        const j = i + 4;
        if (rgba[i] === rgba[j] && rgba[i + 1] === rgba[j + 1] && rgba[i + 2] === rgba[j + 2]) flat++;
      }
    }
  }
  const n = w * h || 1;
  const flatShare = pairs ? flat / pairs : 0;
  return {
    hasAlpha: transparent / n > 0.001,
    alphaShare: Math.round(transparent / n * 1000) / 1000,
    distinct: seen.size,
    flatShare: Math.round(flatShare * 1000) / 1000,
    isGraphic: flatShare >= 0.55
  };
}

function chooseFormat(rec, preset, facts, support) {
  facts = facts || {};
  support = support || { webp: true };
  if (rec.animated) return { formats: ['keep'], reason: 'Animated, so it is kept as it is (re-saving would keep one frame).' };
  if (preset.lossless) return { formats: ['keep'], reason: 'Same pixels: only hidden details are removed.' };
  let f = preset.format === 'webp' && !support.webp ? 'jpeg' : preset.format;
  const why = [];
  if (preset.format === 'webp' && !support.webp) why.push('This browser cannot save WebP, so JPEG is used instead.');
  if (facts.hasAlpha && f === 'jpeg') {
    return { formats: ['png'], reason: 'Has see-through parts. JPEG would fill them with a solid colour, so it stays PNG.' };
  }
  if (facts.isGraphic && f === 'jpeg') {
    return { formats: ['png', 'jpeg'], reason: 'Looks like a screenshot or artwork: PNG keeps text and edges crisp. JPEG is used only if PNG comes out bigger.' };
  }
  if (f === 'png') return { formats: ['png'], reason: 'PNG keeps every pixel.' };
  return { formats: [f], reason: why.join(' ') || (f === 'webp' ? 'WebP is smaller than JPEG at the same quality, and every current browser shows it.' : 'A photo: JPEG is what every program opens.') };
}

// Whether a file may go out in its own format under a preset: forms and email want JPEG,
// PNG or GIF; WebP is fine only when the preset itself makes WebP.
function formatFits(kind, preset) {
  if (preset.lossless) return true;
  return ['jpeg', 'png', 'gif'].indexOf(kind) >= 0 || (kind === 'webp' && preset.format === 'webp');
}

// Finds the best quality that fits a byte limit, shrinking the picture only if even the
// lowest acceptable quality is too big. `encode(quality, scale)` resolves to { size }.
async function fitToBytes(encode, opts) {
  const qHi = opts.quality || 0.85;
  const qLo = Math.min(qHi, opts.minQuality || 0.55);
  const max = opts.maxBytes || 0;
  const lossless = !!opts.lossless;
  let scale = 1, tries = 0, last = null, lastQ = qHi;
  for (let round = 0; round < 5; round++) {
    const top = await encode(qHi, scale); tries++;
    if (!max || top.size <= max) return { result: top, quality: qHi, scale, tries, fits: true };
    if (lossless) {
      last = top; lastQ = qHi;
      scale = scale * Math.sqrt(max / top.size) * 0.95;
      if (scale < 0.05) break;
      continue;
    }
    const bottom = await encode(qLo, scale); tries++;
    if (bottom.size <= max) {
      let lo = qLo, hi = qHi, best = bottom;
      for (let i = 0; i < 5; i++) {
        const mid = Math.round((lo + hi) * 50) / 100;
        if (mid <= lo || mid >= hi) break;
        const r = await encode(mid, scale); tries++;
        if (r.size <= max) { best = r; lo = mid; } else hi = mid;
      }
      return { result: best, quality: lo, scale, tries, fits: true };
    }
    last = bottom; lastQ = qLo;
    scale = scale * Math.sqrt(max / bottom.size) * 0.95;
    if (scale < 0.05) break;
  }
  return { result: last, quality: lastQ, scale, tries, fits: false };
}

// ---------------------------------------------------------------------------
// The whole pack: fitting a total, or splitting into parts (one per email).
// ---------------------------------------------------------------------------

// Email services stop at 20 to 25 MB and sending adds about a third, so 14 MB of files
// is what reliably fits in one email.
const EMAIL_MB = 14;
const WHOLE_MODES = ['none', 'shrink', 'split'];
const ZIP_ENTRY_BYTES = 300;

// Shares a total among the photos that can still shrink, in proportion to their size
// now; photos that cannot (animations, same-pixel copies) keep theirs. Returns a
// target for each, or null when it already fits.
function shareBudget(items, totalBytes) {
  const sum = items.reduce((s, it) => s + it.size + ZIP_ENTRY_BYTES, 0);
  if (!totalBytes || sum <= totalBytes) return { fits: true, targets: items.map(() => null), factor: 1 };
  const fixed = items.filter(it => it.fixed).reduce((s, it) => s + it.size + ZIP_ENTRY_BYTES, 0);
  const flex = items.filter(it => !it.fixed);
  const flexBytes = flex.reduce((s, it) => s + it.size, 0);
  const room = totalBytes - fixed - flex.length * ZIP_ENTRY_BYTES;
  if (room <= 0 || !flexBytes) return { fits: false, targets: items.map(it => (it.fixed ? null : 1)), factor: 0 };
  const factor = room / flexBytes;
  return { fits: false, targets: items.map(it => (it.fixed ? null : Math.max(1, Math.floor(it.size * factor * 0.98)))), factor: Math.round(factor * 1000) / 1000 };
}

// Splits files into parts of at most `limit` bytes, keeping their order: each file goes
// in the current part if it fits, otherwise starts the next, so the emails go in order.
function splitParts(sizes, limit) {
  const parts = [];
  sizes.forEach((size, i) => {
    const need = size + ZIP_ENTRY_BYTES;
    let part = parts[parts.length - 1];
    if (!part || part.bytes + need > limit || need > limit || part.over) { part = { indexes: [], bytes: 22, over: need > limit }; parts.push(part); }
    part.indexes.push(i);
    part.bytes += need;
  });
  return parts;
}

// ---------------------------------------------------------------------------
// Names for the packed copies.
// ---------------------------------------------------------------------------

const RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

function safeName(s) {
  let t = String(s)
    .replace(/[\\/:*?"<>|\u0000-\u001F\u007F]+/g, '-')
    .replace(/[#%&{}$!'@+`=~^;,\[\]()]+/g, '-')
    .replace(/-{2,}/g, '-')
    .replace(/^[\s.\-]+|[\s.\-]+$/g, '');
  if (t.length > 100) t = t.slice(0, 100).replace(/[\s.\-]+$/, '');
  if (!t) t = 'photo';
  if (RESERVED.test(t)) t += '-photo';
  return t;
}

const OUT_EXT = { jpeg: 'jpg', png: 'png', webp: 'webp', gif: 'gif' };

function planNames(items, pattern, opts) {
  opts = opts || {};
  pattern = String(pattern || '{name}');
  const order = opts.order || 'taken';
  const list = items.map((it, i) => Object.assign({ index: i }, it));
  if (order === 'taken') {
    list.sort((a, b) => {
      const da = a.date || '', db = b.date || '';
      if (da && db && da !== db) return da < db ? -1 : 1;
      if (da && !db) return -1;
      if (!da && db) return 1;
      return a.name < b.name ? -1 : a.name > b.name ? 1 : a.index - b.index;
    });
  } else if (order === 'name') {
    list.sort((a, b) => (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : a.index - b.index));
  }
  const width = Math.max(2, String((opts.start || 1) + list.length - 1).length);
  const used = {};
  const unknown = {};
  const out = new Array(items.length);
  list.forEach((it, k) => {
    const d = isoDate(it.date);
    const n = String((opts.start || 1) + k);
    let base = pattern.replace(/\{([a-z]+)\}/gi, (m, tok) => {
      const t = tok.toLowerCase();
      if (t === 'name') return baseName(it.name);
      if (t === 'n') return n.length >= width ? n : '0'.repeat(width - n.length) + n;
      if (t === 'date') return d ? d.y + '-' + d.mo + '-' + d.d : 'undated';
      if (t === 'time') return d ? d.h + d.mi + d.s : '';
      if (t === 'year') return d ? d.y : '';
      if (t === 'month') return d ? d.mo : '';
      if (t === 'camera') return it.camera || '';
      if (t === 'w') return String(it.width || '');
      if (t === 'h') return String(it.height || '');
      unknown[m] = 1;
      return m;
    });
    if (opts.lower) base = base.toLowerCase();
    if (opts.spaces === 'hyphen') base = base.replace(/\s+/g, '-');
    else if (opts.spaces === 'underscore') base = base.replace(/\s+/g, '_');
    base = safeName(base);
    const ext = it.ext || 'jpg';
    let file = base + '.' + ext;
    let c = 2;
    while (used[file.toLowerCase()]) { file = base + '-' + c + '.' + ext; c++; }
    used[file.toLowerCase()] = 1;
    out[it.index] = { index: it.index, base: file.slice(0, -(ext.length + 1)), ext, file, order: k };
  });
  return { names: out, unknownTokens: Object.keys(unknown) };
}

// ---------------------------------------------------------------------------
// Zip (stored, not compressed: photos are already compressed) and CSV.
// ---------------------------------------------------------------------------

function dosTime(d) {
  d = d || { y: 2026, mo: 1, d: 1, h: 0, mi: 0, s: 0 };
  const time = (d.h << 11) | (d.mi << 5) | Math.floor(d.s / 2);
  const date = ((Math.max(1980, d.y) - 1980) << 9) | (d.mo << 5) | d.d;
  return { time, date };
}

function makeZip(entries, stamp) {
  const t = dosTime(stamp);
  const local = [], central = [];
  let offset = 0;
  for (const e of entries) {
    const name = encodeUtf8(e.name);
    const data = toBytes(e.bytes);
    const crc = crc32(data);
    if (data.length >= 0xFFFFFFFF || offset >= 0xFFFFFFFF) throw new Error('The zip would be over 4 GB; pack fewer files at once.');
    const lh = concatBytes([le32(0x04034B50), le16(20), le16(0x0800), le16(0), le16(t.time), le16(t.date), le32(crc), le32(data.length), le32(data.length), le16(name.length), le16(0), name]);
    local.push(lh, data);
    central.push(concatBytes([le32(0x02014B50), le16(20), le16(20), le16(0x0800), le16(0), le16(t.time), le16(t.date), le32(crc), le32(data.length), le32(data.length), le16(name.length), le16(0), le16(0), le16(0), le16(0), le32(0), le32(offset), name]));
    offset += lh.length + data.length;
  }
  const cd = concatBytes(central);
  const end = concatBytes([le32(0x06054B50), le16(0), le16(0), le16(entries.length), le16(entries.length), le32(cd.length), le32(offset), le16(0)]);
  return concatBytes(local.concat([cd, end]));
}

function csvCell(v) {
  const s = v === null || v === undefined ? '' : String(v);
  return /[",\r\n]/.test(s) || /^[=+\-@]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

function toCsv(rows) {
  return '﻿' + rows.map(r => r.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

function reportRows(results) {
  const head = ['Original file', 'Packed as', 'What it is', 'Original size (bytes)', 'Packed size (bytes)', 'Saved', 'Original pixels', 'Packed pixels', 'Format', 'Quality', 'Location found', 'Hidden details removed', 'Notes'];
  const rows = [head];
  for (const r of results) {
    const saved = r.outSize && r.size ? Math.round((1 - r.outSize / r.size) * 100) + '%' : '';
    rows.push([
      r.name, r.outName || '', r.label || '', r.size, r.outSize || '', saved,
      r.width && r.height ? r.width + 'x' + r.height : '', r.outWidth ? r.outWidth + 'x' + r.outHeight : '',
      r.outFormat || '', r.outQuality ? Math.round(r.outQuality * 100) : '', r.location ? 'yes' : 'no',
      (r.removed || []).join('; '), (r.notes || []).join(' ')
    ]);
  }
  return rows;
}

// ---------------------------------------------------------------------------
// Saved settings.
// ---------------------------------------------------------------------------

function settingsToJson(s) {
  return JSON.stringify({
    app: 'travel-light', version: 1,
    preset: s.preset, custom: s.custom || {}, policy: Object.assign({}, DEFAULT_POLICY, s.policy || {}),
    naming: Object.assign({ pattern: '{name}', order: 'taken', lower: false, spaces: 'keep' }, s.naming || {}),
    whole: Object.assign({ mode: 'none', mb: EMAIL_MB }, s.whole || {})
  }, null, 2);
}

function settingsFromJson(text) {
  let o;
  try { o = JSON.parse(text); } catch (e) { return { ok: false, error: 'That file is not valid settings (it is not JSON).' }; }
  if (!o || o.app !== 'travel-light') return { ok: false, error: 'That file was not saved by Travel light.' };
  const preset = PRESETS.some(p => p.id === o.preset) ? o.preset : 'email';
  const policy = {};
  for (const k in DEFAULT_POLICY) policy[k] = !!(o.policy && o.policy[k]);
  const c = o.custom || {};
  const custom = {};
  if (c.longEdge !== undefined) custom.longEdge = Math.max(0, Math.min(20000, parseInt(c.longEdge, 10) || 0));
  if (c.quality !== undefined) custom.quality = Math.max(0.3, Math.min(1, parseFloat(c.quality) || 0.82));
  if (c.limitMB !== undefined) custom.limitMB = Math.max(0, Math.min(500, parseFloat(c.limitMB) || 0));
  if (c.format !== undefined && ['jpeg', 'webp', 'png'].indexOf(c.format) >= 0) custom.format = c.format;
  if (c.aspect === null) custom.aspect = null;
  else if (Array.isArray(c.aspect)) { const a = ASPECTS.find(x => x.ratio && x.ratio[0] === c.aspect[0] && x.ratio[1] === c.aspect[1]); if (a) custom.aspect = a.ratio.slice(); }
  const n = o.naming || {};
  const naming = {
    pattern: typeof n.pattern === 'string' && n.pattern.length < 200 ? n.pattern : '{name}',
    order: ['taken', 'name', 'added'].indexOf(n.order) >= 0 ? n.order : 'taken',
    lower: !!n.lower,
    spaces: ['keep', 'hyphen', 'underscore'].indexOf(n.spaces) >= 0 ? n.spaces : 'keep'
  };
  const wh = o.whole || {};
  const mb = parseFloat(wh.mb);
  const whole = { mode: WHOLE_MODES.indexOf(wh.mode) >= 0 ? wh.mode : 'none', mb: mb > 0 && mb <= 1000 ? mb : EMAIL_MB };
  return { ok: true, settings: { preset, custom, policy, naming, whole } };
}
