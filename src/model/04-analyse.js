// ---------------------------------------------------------------------------
// One file, read in full: kind, size, orientation, problems and hidden details.
// ---------------------------------------------------------------------------

// The groups people choose to keep or remove. "pictures" and "extra" are always
// removed because they cannot be carried over safely.
const GROUPS = [
  { id: 'where', label: 'Where it was taken', short: 'Location', canKeep: true },
  { id: 'people', label: 'Names, authors and contacts', short: 'Names', canKeep: true },
  { id: 'serials', label: 'Serial numbers and owner', short: 'Serial numbers', canKeep: true },
  { id: 'device', label: 'Phone or camera and settings', short: 'Device', canKeep: true },
  { id: 'when', label: 'When it was taken', short: 'Date and time', canKeep: true },
  { id: 'pictures', label: 'Hidden extra pictures', short: 'Extra pictures', canKeep: false },
  { id: 'extra', label: 'Edit history, comments and other data', short: 'Other data', canKeep: false }
];

const DEFAULT_POLICY = { where: false, people: false, serials: false, device: false, when: false };

function blankRecord(name, size) {
  return {
    name: String(name || 'untitled'), size: size || 0, kind: 'unknown', label: '', mime: '', ext: '',
    decode: 'no', canStrip: false, storedWidth: 0, storedHeight: 0, width: 0, height: 0,
    orientation: 1, hasAlpha: false, animated: false, frames: 1, progressive: false, cmyk: false,
    quality: null, bitDepth: 8, iccName: '', exif: null, exifRaw: null, xmpText: '', xmpExtended: 0,
    xmp: null, iptc: null, comments: [], texts: [], contentCredentials: false, mpf: false,
    trailing: null, otherAppBytes: 0, metaBytes: 0, pngTime: '', heifRotation: 0,
    problems: [], hidden: [], notes: [], location: null
  };
}

function fmtCoord(g) {
  return g.lat.toFixed(5) + ', ' + g.lon.toFixed(5);
}

function plainDate(s) {
  // EXIF dates are "YYYY:MM:DD HH:MM:SS".
  const m = /^(\d{4})[:-](\d\d)[:-](\d\d)[ T](\d\d):(\d\d)(?::(\d\d))?/.exec(s || '');
  if (!m) return s || '';
  const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const mi = parseInt(m[2], 10) - 1;
  if (mi < 0 || mi > 11) return s;
  return parseInt(m[3], 10) + ' ' + months[mi] + ' ' + m[1] + ' at ' + m[4] + ':' + m[5];
}

function isoDate(s) {
  const m = /^(\d{4})[:-](\d\d)[:-](\d\d)(?:[ T](\d\d):(\d\d)(?::(\d\d))?)?/.exec(s || '');
  if (!m) return null;
  return { y: m[1], mo: m[2], d: m[3], h: m[4] || '00', mi: m[5] || '00', s: m[6] || '00' };
}

function humanBytes(n) {
  if (n < 1000) return n + ' bytes';
  if (n < 1e6) return (n / 1e3).toFixed(n < 1e4 ? 1 : 0) + ' KB';
  if (n < 1e9) return (n / 1e6).toFixed(n < 1e7 ? 2 : 1) + ' MB';
  return (n / 1e9).toFixed(2) + ' GB';
}

function addHidden(rec, group, key, label, value, why) {
  if (value === undefined || value === null || value === '' || (Array.isArray(value) && !value.length)) return;
  rec.hidden.push({ group, key, label, value: Array.isArray(value) ? value.join(', ') : String(value), why: why || '' });
}

function analyseFile(bytes, name, opts) {
  const b = toBytes(bytes);
  opts = opts || {};
  const rec = blankRecord(name, b.length);
  const s = sniff(b, name);
  rec.kind = s.kind; rec.label = s.label; rec.mime = s.mime; rec.ext = s.ext;
  rec.decode = s.decode; rec.canStrip = s.canStrip; rec.nameExt = s.nameExt;
  for (const n of s.notes) rec.notes.push(n);
  try {
    if (s.kind === 'jpeg') inspectJpeg(b, rec);
    else if (s.kind === 'png') inspectPng(b, rec);
    else if (s.kind === 'webp') inspectWebp(b, rec);
    else if (s.kind === 'gif') inspectGif(b, rec);
    else if (s.kind === 'heic' || s.kind === 'avif') inspectHeif(b, rec);
    else if (s.kind === 'bmp') inspectBmp(b, rec);
    else if (s.kind === 'tiff' || s.kind === 'raw') inspectTiffFile(b, rec);
  } catch (e) {
    rec.problems.push({ level: 'stop', code: 'damaged', text: 'The file could not be read: ' + (e && e.message ? e.message : 'it is damaged') + '.' });
  }
  // What the file is not.
  const notImage = {
    pdf: 'This is a PDF document, not a photo. Save the pages as pictures first, or use a PDF tool.',
    html: 'This is a saved web page, not a photo. It often happens when a "Save image" link saved the page around the picture instead.',
    zip: 'This is a zip archive. Unzip it and add the photos inside.',
    video: 'This is a video file. This tool works on still pictures.',
    svg: 'This is an SVG drawing (made of shapes, not pixels). It is usually already small; open it in a drawing program to export a PNG.',
    empty: 'The file is empty (0 bytes). It may not have finished copying.',
    unknown: 'This does not look like any picture format this tool knows.'
  };
  const shortNot = { pdf: 'a PDF, not a photo', html: 'a saved web page, not a photo', zip: 'a zip archive', video: 'a video', svg: 'an SVG drawing', empty: 'an empty file', unknown: 'not a picture format this tool knows' };
  if (notImage[s.kind]) rec.problems.push({ level: 'stop', code: 'not-image', text: notImage[s.kind], short: shortNot[s.kind] });
  if (s.kind === 'heic') rec.problems.push({ level: 'decode', code: 'heic', text: 'Most browsers cannot open HEIC photos (Safari on a Mac, iPhone or iPad can). The hidden details are listed below. To convert it, open this page in Safari, or use the companion script, or set the iPhone to save photos as "Most Compatible" (Settings, Camera, Formats).', short: 'HEIC, which this browser cannot open (Safari can, and so can the companion script)' });
  if (s.kind === 'avif') rec.notes.push('AVIF opens in current browsers; the packed copy will be in the format you choose.');
  if (s.kind === 'raw') {
    const pv = rec.problems.some(p => p.level === 'stop') ? null : rawPreview(b);
    if (pv) {
      rec.preview = pv;
      rec.decode = 'preview';
      rec.storedWidth = pv.width; rec.storedHeight = pv.height;
      const small = Math.max(pv.width, pv.height) < 1600;
      rec.problems.push({ level: 'info', code: 'raw-preview', text: 'A camera RAW file. Browsers cannot develop RAW data, so the packed copy is made from the ' + pv.width + ' \u00D7 ' + pv.height + ' JPEG the camera saved inside it' + (small ? '. That preview is small; for a bigger copy, export a JPEG from your camera software.' : ', the picture the camera showed on its screen.'), short: 'packed from the JPEG inside the RAW file' });
    } else {
      rec.problems.push({ level: 'stop', code: 'raw', text: 'This is a camera RAW file, the unprocessed sensor data, and no usable preview was found inside it. Export a JPEG from your camera software or phone first. Its hidden details are listed below.', short: 'a camera RAW file with no preview inside; export a JPEG first' });
    }
  }
  if (s.kind === 'tiff') rec.problems.push({ level: 'decode', code: 'tiff', text: 'Only Safari can open TIFF images in a browser. The hidden details are listed below; in another browser, save it as JPEG or PNG first.', short: 'TIFF, which only Safari opens' });
  if (s.kind === 'jxl') rec.problems.push({ level: 'decode', code: 'jxl', text: 'JPEG XL opens only in some browsers (Safari). If it does not show, convert it with the program that made it.', short: 'JPEG XL, which this browser may not open' });

  if (rec.xmpText) rec.xmp = parseXmp(rec.xmpText);
  const ex = rec.exif;
  if (ex) rec.orientation = ex.orientation || 1;
  if (rec.kind === 'heic' || rec.kind === 'avif') rec.orientation = 1;
  const swap = rec.orientation >= 5 && rec.orientation <= 8;
  rec.width = swap ? rec.storedHeight : rec.storedWidth;
  rec.height = swap ? rec.storedWidth : rec.storedHeight;
  if ((rec.kind === 'heic' || rec.kind === 'avif') && (rec.heifRotation === 90 || rec.heifRotation === 270)) {
    rec.width = rec.storedHeight; rec.height = rec.storedWidth;
  }
  // A RAW file's preview is stored as the sensor saw it; the page turns it when drawing.
  if (rec.preview) rec.previewTurn = { 3: 180, 6: 90, 8: 270 }[rec.orientation] || 0;
  if (rec.orientation !== 1) {
    const what = { 2: 'mirrored', 3: 'upside down', 4: 'upside down and mirrored', 5: 'on its side and mirrored', 6: 'on its side (turned left)', 7: 'on its side and mirrored', 8: 'on its side (turned right)' }[rec.orientation];
    rec.notes.push('The picture is stored ' + what + ' with a note telling viewers to turn it. Packed copies are turned the right way for good, so programs that ignore the note show it correctly too.');
  }
  if (rec.animated) rec.notes.push('Animated (' + (rec.frames || 'several') + ' frames). Shrinking it here would keep only the first frame, so it is packed as it is with its hidden details removed.');

  // Hidden details, grouped.
  const x = rec.xmp, ip = rec.iptc;
  const gps = (ex && ex.gps) || (x && x.gps) || null;
  if (gps) {
    rec.location = { lat: gps.lat, lon: gps.lon };
    let v = fmtCoord(gps);
    if (gps.accuracy) v += ' (to about ' + Math.max(1, Math.round(gps.accuracy)) + ' m)';
    addHidden(rec, 'where', 'gps', 'GPS position', v, 'Anyone with the file can put this on a map to the nearest few metres.');
    if (gps.alt !== null && gps.alt !== undefined) addHidden(rec, 'where', 'altitude', 'Height above sea level', gps.alt + ' m');
    if (gps.direction !== null && gps.direction !== undefined) addHidden(rec, 'where', 'direction', 'Direction the camera faced', gps.direction + '°');
  } else if (ex && ex.gpsEmpty) {
    addHidden(rec, 'where', 'gps-empty', 'Empty location tag', 'present but blank', 'Harmless, but removed anyway.');
  }
  if (x) {
    addHidden(rec, 'where', 'place', 'Place names', uniq([x.location, x.city, x.state, x.country].filter(Boolean)));
  }
  if (ip) addHidden(rec, 'where', 'iptc-place', 'Place names (IPTC)', uniq([ip.sublocation, ip.city, ip.province, ip.country].filter(Boolean)));

  if (ex) {
    addHidden(rec, 'people', 'artist', 'Author', ex.artist || ex.xpAuthor);
    addHidden(rec, 'people', 'copyright', 'Copyright line', ex.copyright);
    addHidden(rec, 'serials', 'owner', 'Camera owner’s name', ex.owner, 'Typed into the camera’s settings once and written into every photo since.');
    addHidden(rec, 'serials', 'body-serial', 'Camera serial number', ex.bodySerial, 'Links every photo from this camera together, and to you if the camera was ever registered, repaired or sold.');
    addHidden(rec, 'serials', 'lens-serial', 'Lens serial number', ex.lensSerial);
    addHidden(rec, 'serials', 'unique-id', 'Unique picture ID', ex.uniqueId, 'Lets the original and every copy be matched up.');
    addHidden(rec, 'device', 'camera', 'Phone or camera', [ex.make, ex.model].filter(Boolean).join(' ').replace(/^(\S+) \1 /, '$1 '));
    addHidden(rec, 'device', 'lens', 'Lens', [ex.lensMake, ex.lensModel].filter(Boolean).join(' '));
    addHidden(rec, 'device', 'software', 'Software', ex.software);
    addHidden(rec, 'device', 'computer', 'Computer name', ex.hostComputer, 'Computer names are often a person’s name ("Sam’s MacBook").');
    if (ex.exposure) {
      const e = ex.exposure, parts = [];
      if (e.time) parts.push(e.time[0] && e.time[1] ? (e.time[0] / e.time[1] >= 1 ? (e.time[0] / e.time[1]).toFixed(1) + ' s' : '1/' + Math.round(e.time[1] / e.time[0]) + ' s') : '');
      if (e.fnumber) parts.push('f/' + (ratio(e.fnumber)).toFixed(1));
      if (e.iso) parts.push('ISO ' + e.iso);
      if (e.focal) parts.push(Math.round(ratio(e.focal) * 10) / 10 + ' mm');
      addHidden(rec, 'device', 'exposure', 'Camera settings', parts.filter(Boolean).join(', '));
    }
    addHidden(rec, 'when', 'taken', 'Taken', plainDate(ex.dateTaken || ex.dateTime) + (ex.offsetTime ? ' (UTC' + ex.offsetTime + ')' : ''));
    if (ex.dateTime && ex.dateTaken && ex.dateTime !== ex.dateTaken) addHidden(rec, 'when', 'modified', 'Last changed', plainDate(ex.dateTime));
    if (ex.gps && ex.gps.date) addHidden(rec, 'when', 'gps-date', 'Satellite date', ex.gps.date.replace(/:/g, '-'));
    addHidden(rec, 'extra', 'description', 'Caption', ex.description || ex.xpTitle || ex.xpSubject);
    addHidden(rec, 'extra', 'comment', 'Comment', ex.userComment || ex.xpComment);
    addHidden(rec, 'extra', 'tags', 'Tags', ex.xpKeywords);
    if (ex.makerNoteBytes) addHidden(rec, 'extra', 'makernote', 'Maker notes', humanBytes(ex.makerNoteBytes) + ' of private camera-maker data', 'Often includes more serial numbers, internal temperatures and face-detection data.');
    if (ex.thumbnail) {
      let v = (ex.thumbnail.width ? ex.thumbnail.width + ' × ' + ex.thumbnail.height + ' preview' : 'small preview') + ', ' + humanBytes(ex.thumbnail.length);
      let why = 'A small copy of the picture kept for quick previews.';
      if (ex.thumbnail.width && rec.width && rec.height) {
        const a1 = ex.thumbnail.width / ex.thumbnail.height, a2 = rec.width / rec.height;
        const a2s = rec.storedWidth / rec.storedHeight;
        if (Math.abs(a1 - a2) / a2 > 0.06 && Math.abs(a1 - a2s) / a2s > 0.06) {
          rec.thumbMismatch = true;
          v += ' with a different shape from the photo';
          why = 'The preview is a different shape from the photo, so it was probably not updated after cropping: it may still show what you cropped out.';
        }
      }
      addHidden(rec, 'pictures', 'thumbnail', 'Embedded preview', v, why);
    }
  }
  if (x) {
    addHidden(rec, 'people', 'creator', 'Creator', x.creators);
    addHidden(rec, 'people', 'rights', 'Rights', x.rights);
    addHidden(rec, 'people', 'tagged', 'People tagged in it', x.people, 'Names given to faces in a photo app, saved into the file.');
    addHidden(rec, 'people', 'contact', 'Contact details', x.contact);
    addHidden(rec, 'device', 'creator-tool', 'Made with', x.creatorTool);
    if (x.historySteps) addHidden(rec, 'extra', 'history', 'Edit history', x.historySteps + ' saved step' + (x.historySteps === 1 ? '' : 's') + (x.historyAgents.length ? ' in ' + x.historyAgents.join(', ') : ''), 'A record of how the picture was edited.');
    if (x.documentIds.length) addHidden(rec, 'serials', 'document-id', 'Document IDs', x.documentIds.length + ' ID' + (x.documentIds.length === 1 ? '' : 's') + ' linking this copy to its original', 'An edited copy can be matched to the original photo through these.');
    addHidden(rec, 'extra', 'xmp-title', 'Title', x.title);
    addHidden(rec, 'extra', 'xmp-description', 'Description', x.description);
    addHidden(rec, 'extra', 'keywords', 'Keywords', x.keywords);
    if (x.rawSettings) addHidden(rec, 'extra', 'raw-settings', 'Editing settings', 'saved by a RAW editor');
    if (x.motionPhoto && !rec.trailing) addHidden(rec, 'pictures', 'motion-flag', 'Motion photo marker', 'says a video clip belongs to this photo');
  }
  if (ip) {
    addHidden(rec, 'people', 'byline', 'Byline (IPTC)', [ip.byline, ip.bylineTitle].filter(Boolean).join(', '));
    addHidden(rec, 'people', 'iptc-copyright', 'Copyright (IPTC)', ip.copyright);
    addHidden(rec, 'people', 'iptc-contact', 'Contact (IPTC)', ip.contact);
    addHidden(rec, 'people', 'iptc-writer', 'Caption writer (IPTC)', ip.writer);
    addHidden(rec, 'extra', 'iptc-caption', 'Caption (IPTC)', ip.caption || ip.headline);
    addHidden(rec, 'extra', 'iptc-keywords', 'Keywords (IPTC)', ip.keywords);
  }
  for (const c of rec.comments) addHidden(rec, 'extra', 'file-comment', 'File comment', c);
  for (const t of rec.texts) {
    if (/^parameters$|^prompt$|^workflow$|^Dream$|^sd-metadata$/i.test(t.key)) {
      addHidden(rec, 'extra', 'ai-prompt', 'Image generator prompt', t.text.slice(0, 160) + (t.text.length > 160 ? '…' : ''), 'Image generators save the full prompt and settings inside the PNG.');
    } else if (/^(author|copyright|disclaimer)$/i.test(t.key)) {
      addHidden(rec, 'people', 'png-' + t.key.toLowerCase(), t.key, t.text);
    } else if (/^creation time$/i.test(t.key)) {
      addHidden(rec, 'when', 'png-created', 'Created', t.text);
    } else if (/^software$/i.test(t.key)) {
      addHidden(rec, 'device', 'png-software', 'Software', t.text);
    } else {
      addHidden(rec, 'extra', 'png-text', 'Text "' + t.key + '"', t.text.slice(0, 160) + (t.text.length > 160 ? '…' : ''));
    }
  }
  if (rec.pngTime) addHidden(rec, 'when', 'png-time', 'Last saved', rec.pngTime);
  if (rec.trailing && rec.trailing.kind !== 'padding') {
    const k = rec.trailing.kind;
    const label = k === 'video' ? 'Video clip after the picture' : k === 'image' ? 'Second picture after the photo' : k === 'samsung' ? 'Phone maker’s extra data' : 'Unknown data after the picture';
    const why = k === 'video' ? 'A motion or live photo: a short clip of the moments around the shot, with sound on some phones.' : k === 'image' ? 'Often a depth map or a larger preview; it can show more than the photo itself.' : 'Bytes stored after the end of the picture that viewers do not show.';
    addHidden(rec, 'pictures', 'trailing', label, humanBytes(rec.trailing.bytes), why);
  }
  if (rec.mpf && !(rec.trailing && rec.trailing.kind === 'image')) addHidden(rec, 'pictures', 'mpf', 'Multi-picture index', 'points to extra pictures stored in the file');
  if (rec.contentCredentials) addHidden(rec, 'extra', 'c2pa', 'Content Credentials', 'a signed record of how the picture was made or edited', 'Some cameras and AI tools add these. Removing them is a choice: they can prove where a picture came from.');
  if (rec.xmpExtended) addHidden(rec, 'extra', 'xmp-extended', 'Extended XMP', humanBytes(rec.xmpExtended));
  if (rec.xmpPresentNoText) addHidden(rec, 'extra', 'gif-xmp', 'XMP metadata', 'present');
  if (rec.otherAppBytes > 0) addHidden(rec, 'extra', 'app-data', 'Other maker data', humanBytes(rec.otherAppBytes));

  // Extra problems worth saying in words.
  if (rec.thumbMismatch) rec.problems.push({ level: 'warn', code: 'thumb', text: 'The preview hidden inside this file is a different shape from the photo. It may still show what was cropped out. Packing removes it.' });
  if (rec.cmyk) rec.notes.push('Saved in print colours (CMYK). Browsers convert it for the screen, so colours may shift slightly in the packed copy.');
  if (rec.iccName && /p3|adobe rgb|prophoto/i.test(rec.iccName)) rec.notes.push('Uses a wide colour space (' + rec.iccName + '). The packed copy is converted to standard sRGB, which every screen shows correctly; the most saturated colours may soften a little.');
  if (rec.storedWidth * rec.storedHeight > 100e6) rec.notes.push('Very large picture (' + Math.round(rec.storedWidth * rec.storedHeight / 1e6) + ' megapixels). It is shrunk while it is read to save memory.');
  if (rec.quality && rec.quality < 75 && rec.kind === 'jpeg') rec.notes.push('Already saved at a low quality (about ' + rec.quality + '). Saving it again lower would show; it is better resized than squeezed.');
  rec.hiddenBytes = rec.metaBytes + (rec.trailing ? rec.trailing.bytes : 0);
  return rec;
}

function hiddenByGroup(rec) {
  const out = {};
  for (const g of GROUPS) out[g.id] = [];
  for (const h of rec.hidden) (out[h.group] || (out[h.group] = [])).push(h);
  return out;
}

// ---------------------------------------------------------------------------
// Across the batch: where photos cluster, and which share a camera.
// ---------------------------------------------------------------------------

function haversine(a, b) {
  const R = 6371008.8, toR = Math.PI / 180;
  const dLat = (b.lat - a.lat) * toR, dLon = (b.lon - a.lon) * toR;
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * toR) * Math.cos(b.lat * toR) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
}

function clusterPlaces(records, threshold) {
  threshold = threshold || 150;
  const pts = [];
  records.forEach((r, i) => { if (r.location) pts.push({ i, name: r.name, lat: r.location.lat, lon: r.location.lon }); });
  const parent = pts.map((p, i) => i);
  const find = i => (parent[i] === i ? i : (parent[i] = find(parent[i])));
  for (let a = 0; a < pts.length; a++) {
    for (let c = a + 1; c < pts.length; c++) {
      if (haversine(pts[a], pts[c]) <= threshold) parent[find(a)] = find(c);
    }
  }
  const groups = {};
  pts.forEach((p, i) => { const r = find(i); (groups[r] || (groups[r] = [])).push(p); });
  const out = Object.keys(groups).map(k => {
    const g = groups[k];
    const lat = g.reduce((s, p) => s + p.lat, 0) / g.length;
    const lon = g.reduce((s, p) => s + p.lon, 0) / g.length;
    const c = { lat: round6(lat), lon: round6(lon) };
    const spread = Math.round(g.reduce((m, p) => Math.max(m, haversine(c, p)), 0));
    return { lat: c.lat, lon: c.lon, count: g.length, spread, files: g.map(p => p.name), indexes: g.map(p => p.i) };
  });
  out.sort((a, b) => b.count - a.count || (a.files[0] < b.files[0] ? -1 : a.files[0] > b.files[0] ? 1 : 0));
  // Distances between clusters, for the small sketch.
  for (const c of out) c.fromFirst = out.length ? Math.round(haversine(out[0], c)) : 0;
  return out;
}

function sharedSerials(records) {
  const by = {};
  records.forEach(r => {
    const s = r.exif && r.exif.bodySerial;
    if (s) (by[s] || (by[s] = [])).push(r.name);
  });
  return Object.keys(by).sort().map(k => ({ serial: k, files: by[k] }));
}

function batchSummary(records) {
  const places = clusterPlaces(records);
  const withLocation = records.filter(r => r.location).length;
  const counts = {};
  for (const g of GROUPS) counts[g.id] = records.filter(r => r.hidden.some(h => h.group === g.id)).length;
  const people = uniq([].concat.apply([], records.map(r => r.hidden.filter(h => h.group === 'people' || h.key === 'owner').map(h => h.value))));
  return {
    files: records.length,
    bytes: records.reduce((s, r) => s + r.size, 0),
    hiddenBytes: records.reduce((s, r) => s + (r.hiddenBytes || 0), 0),
    withLocation,
    places,
    serials: sharedSerials(records),
    counts,
    names: people,
    unreadable: records.filter(r => r.problems.some(p => p.level === 'stop')).length,
    needsBrowser: records.filter(r => r.problems.some(p => p.level === 'decode')).length,
    thumbMismatch: records.filter(r => r.thumbMismatch).length,
    rotated: records.filter(r => r.orientation !== 1).length,
    animated: records.filter(r => r.animated).length
  };
}
