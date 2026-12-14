// ---------------------------------------------------------------------------
// Sample files. The page paints each scene and encodes it with the browser, then these
// functions add the invented hidden details a real phone or camera would have written.
// ---------------------------------------------------------------------------

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function xmlEscape(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function buildXmp(o) {
  const attrs = [], body = [];
  if (o.creatorTool) attrs.push('xmp:CreatorTool="' + xmlEscape(o.creatorTool) + '"');
  if (o.city) attrs.push('photoshop:City="' + xmlEscape(o.city) + '"');
  if (o.country) attrs.push('photoshop:Country="' + xmlEscape(o.country) + '"');
  if (o.motionPhoto) attrs.push('GCamera:MotionPhoto="1" GCamera:MotionPhotoVersion="1" GCamera:MotionPhotoPresentationTimestampUs="1066000"');
  if (o.documentId) attrs.push('xmpMM:DocumentID="' + xmlEscape(o.documentId) + '"');
  if (o.originalDocumentId) attrs.push('xmpMM:OriginalDocumentID="' + xmlEscape(o.originalDocumentId) + '"');
  if (o.userComment) attrs.push('exif:UserComment="' + xmlEscape(o.userComment) + '"');
  if (o.creators) body.push('<dc:creator><rdf:Seq>' + o.creators.map(c => '<rdf:li>' + xmlEscape(c) + '</rdf:li>').join('') + '</rdf:Seq></dc:creator>');
  if (o.rights) body.push('<dc:rights><rdf:Alt><rdf:li xml:lang="x-default">' + xmlEscape(o.rights) + '</rdf:li></rdf:Alt></dc:rights>');
  if (o.people) body.push('<Iptc4xmpExt:PersonInImage><rdf:Bag>' + o.people.map(c => '<rdf:li>' + xmlEscape(c) + '</rdf:li>').join('') + '</rdf:Bag></Iptc4xmpExt:PersonInImage>');
  if (o.history) {
    body.push('<xmpMM:History><rdf:Seq>' + o.history.map(h =>
      '<rdf:li stEvt:action="' + xmlEscape(h.action) + '" stEvt:softwareAgent="' + xmlEscape(h.agent) + '" stEvt:when="' + xmlEscape(h.when) + '"/>').join('') + '</rdf:Seq></xmpMM:History>');
  }
  return '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n' +
    '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">' +
    '<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"' +
    ' xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"' +
    ' xmlns:stEvt="http://ns.adobe.com/xap/1.0/sType/ResourceEvent#" xmlns:exif="http://ns.adobe.com/exif/1.0/"' +
    ' xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"' +
    (attrs.length ? ' ' + attrs.join(' ') : '') + '>' + body.join('') +
    '</rdf:Description></rdf:RDF></x:xmpmeta>\n<?xpacket end="w"?>';
}

function fakeMp4(n, seed) {
  const rnd = mulberry32(seed || 7);
  const ftyp = concatBytes([be32(24), asciiBytes('ftypmp42'), be32(0), asciiBytes('isommp42')]);
  const data = new Uint8Array(n);
  for (let i = 0; i < n; i++) data[i] = (rnd() * 256) | 0;
  return concatBytes([ftyp, be32(n + 8), asciiBytes('mdat'), data]);
}

function jpegSegment(marker, payload) {
  return concatBytes([new Uint8Array([0xFF, marker]), be16(payload.length + 2), payload]);
}

// Adds metadata to a freshly encoded JPEG (which starts SOI, then usually JFIF).
function assembleJpeg(jpeg, o) {
  const b = toBytes(jpeg);
  const j = parseJpeg(b);
  const insertAt = j.segments.length && j.segments[0].type === 'jfif' ? j.segments[0].end : 2;
  const add = [];
  if (o.exif) add.push(exifApp1(buildTiff(o.exif)));
  if (o.xmp) add.push(jpegSegment(0xE1, concatBytes([asciiBytes('http://ns.adobe.com/xap/1.0/\0'), encodeUtf8(o.xmp)])));
  if (o.comment) add.push(jpegSegment(0xFE, encodeUtf8(o.comment)));
  let out = concatBytes([b.subarray(0, insertAt)].concat(add, [b.subarray(insertAt)]));
  if (o.trailing) out = concatBytes([out, o.trailing]);
  if (o.truncate) out = out.slice(0, Math.floor(out.length * o.truncate));
  return out;
}

function assemblePng(png, o) {
  const b = toBytes(png);
  const p = parsePng(b);
  const ihdr = p.chunks.find(c => c.type === 'IHDR');
  const at = ihdr ? ihdr.end + 4 : 8;
  const add = [];
  for (const t of o.texts || []) {
    if (t.type === 'iTXt') add.push(pngChunk('iTXt', concatBytes([asciiBytes(t.key), new Uint8Array([0, 0, 0, 0, 0]), encodeUtf8(t.text)])));
    else add.push(pngChunk('tEXt', concatBytes([asciiBytes(t.key), new Uint8Array([0]), asciiBytes(t.text)])));
  }
  if (o.time) {
    const d = o.time;
    add.push(pngChunk('tIME', concatBytes([be16(d.y), new Uint8Array([d.mo, d.d, d.h, d.mi, d.s])])));
  }
  if (o.exif) add.push(pngChunk('eXIf', buildTiff(o.exif)));
  return concatBytes([b.subarray(0, at)].concat(add, [b.subarray(at)]));
}

function assembleWebp(webp, o) {
  const b = toBytes(webp);
  const w = parseWebp(b);
  const chunks = w.chunks.filter(c => c.type !== 'VP8X').map(c => ({ type: c.type, data: b.subarray(c.start, c.end) }));
  let flags = w.flags & ~(0x08 | 0x04);
  if (o.exif) flags |= 0x08;
  if (o.xmp) flags |= 0x04;
  if (chunks.some(c => c.type === 'ALPH') || (chunks.some(c => c.type === 'VP8L') && o.alpha)) flags |= 0x10;
  const vp8x = new Uint8Array(10);
  vp8x[0] = flags;
  const cw = w.width - 1, chh = w.height - 1;
  vp8x[4] = cw & 255; vp8x[5] = (cw >> 8) & 255; vp8x[6] = (cw >> 16) & 255;
  vp8x[7] = chh & 255; vp8x[8] = (chh >> 8) & 255; vp8x[9] = (chh >> 16) & 255;
  const list = [{ type: 'VP8X', data: vp8x }].concat(chunks);
  if (o.exif) list.push({ type: 'EXIF', data: buildTiff(o.exif) });
  if (o.xmp) list.push({ type: 'XMP ', data: encodeUtf8(o.xmp) });
  const parts = [];
  for (const c of list) {
    parts.push(asciiBytes(c.type), le32(c.data.length), c.data);
    if (c.data.length & 1) parts.push(new Uint8Array([0]));
  }
  const body = concatBytes(parts);
  return concatBytes([asciiBytes('RIFF'), le32(body.length + 4), asciiBytes('WEBP'), body]);
}

function minimalPdf() {
  const objs = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    null,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'
  ];
  const text = 'BT /F1 24 Tf 72 760 Td (Team sheet, Saturday) Tj ET';
  objs[3] = '<< /Length ' + text.length + ' >>\nstream\n' + text + '\nendstream';
  let out = '%PDF-1.4\n';
  const offs = [];
  objs.forEach((o, i) => { offs.push(out.length); out += (i + 1) + ' 0 obj\n' + o + '\nendobj\n'; });
  const x = out.length;
  out += 'xref\n0 ' + (objs.length + 1) + '\n0000000000 65535 f \n' + offs.map(o => ('000000000' + o).slice(-10) + ' 00000 n \n').join('');
  out += 'trailer\n<< /Size ' + (objs.length + 1) + ' /Root 1 0 R >>\nstartxref\n' + x + '\n%%EOF\n';
  return asciiBytes(out);
}

// The invented sample: a Saturday with a bake sale stall in a park in the morning, a
// rugby match in the afternoon, and a few files from a phone's downloads folder.
// Places are public parks and fields; names, makes and models are invented.
const STALL = { lat: 50.84117, lon: -0.14561 };
function nudge(p, north, east) {
  return { lat: round6(p.lat + north / 111320), lon: round6(p.lon + east / (111320 * Math.cos(p.lat * Math.PI / 180))) };
}

function sampleRecipes() {
  const phone = { make: 'Halden', model: 'Halden P8', software: 'P8 Camera 6.1', lensModel: 'P8 back camera 6.9mm f/1.8' };
  const cam = { make: 'Korvo', model: 'Korvo Z6', bodySerial: '3041187', lensSerial: '0019552', owner: 'R. Okafor', artist: 'R. Okafor', copyright: 'Copyright R. Okafor 2026', lensModel: 'Korvo 50mm f/1.8' };
  const day = '2026:11:28 ';
  const g = (p, alt, acc, dir) => ({ lat: p.lat, lon: p.lon, alt, accuracy: acc, direction: dir, date: '2026:11:28' });
  return [
    { name: 'DSC_0082.JPG', kind: 'jpeg', scene: 'ball', w: 6000, h: 4000, quality: 0.97, grain: 0.5, thumb: true,
      exif: Object.assign({}, cam, { dateTime: day + '14:51:33', dateTaken: day + '14:51:33', offset: '+00:00', exposure: { time: [1, 1000], fnumber: [18, 10], iso: 400, focal: [50, 1] }, makerNoteBytes: 24000 }),
      xmp: { people: ['Sam Reyes', 'Priya Nair'], creators: ['R. Okafor'], rights: 'Copyright R. Okafor 2026' } },
    { name: 'IMG_4127.JPG', kind: 'jpeg', scene: 'stall', w: 4032, h: 3024, quality: 0.93, grain: 0.32, thumb: true,
      exif: Object.assign({}, phone, { dateTime: day + '10:41:07', dateTaken: day + '10:41:07', offset: '+00:00', exposure: { time: [1, 240], fnumber: [18, 10], iso: 50, focal: [69, 10] }, gps: g(STALL, 41.2, 4.7, 212.5) }) },
    { name: 'IMG_4129.JPG', kind: 'jpeg', scene: 'stall', variant: 3, w: 4032, h: 3024, quality: 0.93, grain: 0.32, thumb: true,
      exif: Object.assign({}, phone, { dateTime: day + '10:41:08', dateTaken: day + '10:41:08', offset: '+00:00', exposure: { time: [1, 30], fnumber: [18, 10], iso: 50, focal: [69, 10] }, gps: g(nudge(STALL, 1, 1), 41.2, 4.9, 214) }) },
    { name: 'IMG_4128.JPG', kind: 'jpeg', scene: 'cakes', w: 4032, h: 3024, orientation: 6, quality: 0.93, grain: 0.32, thumb: true,
      exif: Object.assign({}, phone, { orientation: 6, dateTime: day + '10:43:52', dateTaken: day + '10:43:52', offset: '+00:00', exposure: { time: [1, 120], fnumber: [18, 10], iso: 64, focal: [69, 10] }, gps: g(nudge(STALL, 9, -6), 41.0, 3.9, 30) }) },
    { name: 'IMG_4131.JPG', kind: 'jpeg', scene: 'queue', w: 4032, h: 3024, quality: 0.92, grain: 0.32, thumb: true, motionVideo: 1900000,
      exif: Object.assign({}, phone, { dateTime: day + '11:02:18', dateTaken: day + '11:02:18', offset: '+00:00', exposure: { time: [1, 500], fnumber: [18, 10], iso: 50, focal: [69, 10] }, gps: g(nudge(STALL, -14, 17), 40.6, 5.2, 118) }),
      xmp: { motionPhoto: true } },
    { name: 'IMG_4152.JPG', kind: 'jpeg', scene: 'pitch', w: 4032, h: 3024, quality: 0.92, grain: 0.3, thumb: true,
      exif: Object.assign({}, phone, { dateTime: day + '14:22:40', dateTaken: day + '14:22:40', offset: '+00:00', exposure: { time: [1, 800], fnumber: [18, 10], iso: 50, focal: [69, 10] }, gps: g({ lat: 50.86143, lon: -0.13492 }, 88.3, 6.1, 95) }) },
    { name: 'DSC_0090-edit.jpg', kind: 'jpeg', scene: 'doorstep', w: 2400, h: 3000, quality: 0.9, grain: 0.3, thumb: 'uncropped',
      exif: Object.assign({}, cam, { software: 'Lumen Studio 4.2', dateTime: '2026:11:28 19:12:05', dateTaken: day + '17:05:10', offset: '+00:00', exposure: { time: [1, 125], fnumber: [28, 10], iso: 800, focal: [50, 1] } }),
      xmp: { creatorTool: 'Lumen Studio 4.2', documentId: 'xmp.did:5d1c0e7a-2b94-4f61-a3c2-0f7b2f1e9a10', originalDocumentId: 'xmp.did:9a27b3d4-64e1-4c0e-8f55-1b2d6e0c7f31',
        history: [{ action: 'created', agent: 'Korvo Z6', when: '2026-11-28T17:05:10' }, { action: 'saved', agent: 'Lumen Studio 4.2', when: '2026-11-28T19:10:44' }, { action: 'cropped', agent: 'Lumen Studio 4.2', when: '2026-11-28T19:11:30' }, { action: 'saved', agent: 'Lumen Studio 4.2', when: '2026-11-28T19:12:05' }] } },
    { name: 'Screenshot 2026-11-29 at 09.14.22.png', kind: 'png', scene: 'screenshot', w: 1179, h: 2556,
      texts: [{ key: 'Software', text: 'Screenshot' }, { key: 'XML:com.adobe.xmp', type: 'iTXt', text: null }], xmp: { userComment: 'Screenshot' },
      time: { y: 2026, mo: 11, d: 29, h: 9, mi: 14, s: 22 } },
    { name: 'bake-club-logo.png', kind: 'png', scene: 'logo', w: 2000, h: 2000,
      texts: [{ key: 'Author', text: 'Bake Club committee laptop' }, { key: 'Software', text: 'Inkwell 1.4' }] },
    { name: 'received_8817.webp', kind: 'webp', scene: 'park', w: 1600, h: 1200, quality: 0.86, grain: 0.25,
      exif: { make: 'Tessel', model: 'Tessel 5a', software: 'Tessel Camera 2.0', dateTime: '2026:11:27 16:20:11', dateTaken: '2026:11:27 16:20:11', offset: '+00:00', gps: { lat: 51.50731, lon: -0.16572, alt: 24.0, accuracy: 8.2, date: '2026:11:27' } },
      xmp: { creatorTool: 'Tessel Camera 2.0' } },
    { name: 'IMG_4188.HEIC', kind: 'embedded', embed: 'heic' },
    { name: 'IMG_4190.JPG', kind: 'jpeg', scene: 'stall', variant: 2, w: 2016, h: 1512, quality: 0.9, grain: 0.3, truncate: 0.58,
      exif: Object.assign({}, phone, { dateTime: day + '11:15:02', dateTaken: day + '11:15:02', offset: '+00:00', gps: g(nudge(STALL, 4, 22), 41.1, 4.4, 250) }) },
    { name: 'celebration.gif', kind: 'embedded', embed: 'gif' },
    { name: 'team-sheet.jpg', kind: 'embedded', embed: 'pdf' }
  ];
}

// Turns a recipe plus the browser's encoded pixels into the finished sample file.
function finishSample(recipe, encoded, thumbBytes) {
  const r = recipe;
  if (r.kind === 'jpeg') {
    const f = Object.assign({}, r.exif || {});
    if (thumbBytes) f.thumbnail = thumbBytes;
    return assembleJpeg(encoded, {
      exif: r.exif ? exifSpecFromFields(f) : null,
      xmp: r.xmp ? buildXmp(r.xmp) : null,
      trailing: r.motionVideo ? fakeMp4(r.motionVideo, 4131) : null,
      truncate: r.truncate || 0
    });
  }
  if (r.kind === 'png') {
    const texts = (r.texts || []).map(t => (t.text === null ? { key: t.key, type: t.type, text: buildXmp(r.xmp || {}) } : t));
    return assemblePng(encoded, { texts, time: r.time, exif: r.exif ? exifSpecFromFields(r.exif) : null });
  }
  if (r.kind === 'webp') {
    return assembleWebp(encoded, { exif: r.exif ? exifSpecFromFields(r.exif) : null, xmp: r.xmp ? buildXmp(r.xmp) : null });
  }
  return toBytes(encoded);
}
