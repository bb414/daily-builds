// Unit tests for the browser app's model, run against the copy inside app/index.html so
// they test what ships.  Run: node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const ROOT = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
const src = html.split('/* MODEL START */')[1].split('/* MODEL END */')[0];
const mod = { exports: {} };
new Function('module', 'exports', src)(mod, mod.exports);
const TL = mod.exports;

const sample = name => new Uint8Array(fs.readFileSync(path.join(ROOT, 'samples', name)));
const analysed = {};
const an = name => analysed[name] || (analysed[name] = TL.analyseFile(sample(name), name));
const ALL_KEPT = { where: true, people: true, serials: true, device: true, when: true };

test('UTF-8 decoding replaces bad bytes one for one and never throws', () => {
  assert.equal(TL.utf8(TL.encodeUtf8('Háček 拼音 🙂')), 'Háček 拼音 🙂');
  assert.equal(TL.utf8(new Uint8Array([0x61, 0xFF, 0x62])), 'a�b');
  assert.equal(TL.utf8(new Uint8Array([0xE2, 0x82])), '��');
  assert.equal(TL.utf8(new Uint8Array([0xED, 0xA0, 0x80])), '���');
});

test('CRC-32 and inflate agree with zlib', () => {
  assert.equal(TL.crc32(TL.encodeUtf8('123456789')), 0xCBF43926);
  const text = Buffer.from('Travel light '.repeat(400) + 'and a little more text at the end');
  for (const level of [0, 1, 9]) {
    const z = zlib.deflateSync(text, { level });
    assert.deepEqual(Buffer.from(TL.zlibInflate(new Uint8Array(z))), text);
  }
  assert.throws(() => TL.zlibInflate(new Uint8Array([0x78, 0x9C, 0x00])), /ends early|damaged/);
  assert.throws(() => TL.inflateRaw(new Uint8Array(zlib.deflateRawSync(Buffer.alloc(100000))), 1000), /larger than/);
});

test('files are known by their first bytes, not their names', () => {
  assert.equal(TL.sniff(sample('team-sheet.jpg'), 'team-sheet.jpg').kind, 'pdf');
  assert.equal(TL.sniff(sample('IMG_4188.HEIC'), 'x.jpg').kind, 'heic');
  assert.match(TL.sniff(sample('IMG_4188.HEIC'), 'x.jpg').notes[0], /really a HEIC/);
  assert.equal(TL.sniff(new Uint8Array(0), 'a.jpg').kind, 'empty');
  assert.equal(TL.sniff(TL.encodeUtf8('<!DOCTYPE html><html>'), 'photo.jpg').kind, 'html');
  assert.equal(TL.sniff(TL.encodeUtf8('<?xml version="1.0"?><svg/>'), 'a.svg').kind, 'svg');
  assert.equal(TL.sniff(new Uint8Array([0x4D, 0x4D, 0, 42, 0, 0, 0, 8]), 'scan.tif').kind, 'tiff');
  assert.equal(TL.sniff(new Uint8Array([0x49, 0x49, 42, 0, 8, 0, 0, 0]), 'IMG_1.DNG').kind, 'raw');
  assert.equal(TL.sniff(new Uint8Array([0x49, 0x49, 0x55, 0, 8, 0, 0, 0]), 'P1.RW2').kind, 'raw');
});

test('reading the sample: sizes, turns and problems', () => {
  const sideways = an('IMG_4128.JPG');
  assert.equal(sideways.orientation, 6);
  assert.deepEqual([sideways.storedWidth, sideways.storedHeight, sideways.width, sideways.height], [1613, 1210, 1210, 1613]);
  assert.match(sideways.notes.join(' '), /turned the right way/);
  assert.ok(an('IMG_4190.JPG').problems.some(p => p.code === 'truncated'));
  assert.ok(an('team-sheet.jpg').problems.some(p => p.level === 'stop' && p.code === 'not-image'));
  assert.ok(an('IMG_4188.HEIC').problems.some(p => p.code === 'heic'));
  assert.equal(an('celebration.gif').frames, 3);
  assert.equal(an('celebration.gif').animated, true);
  assert.equal(an('bake-club-logo.png').hasAlpha, true);
  assert.ok(an('DSC_0082.JPG').quality >= 95);
});

test('hidden details are found and grouped', () => {
  const cam = an('DSC_0082.JPG');
  const keys = cam.hidden.map(h => h.key);
  for (const k of ['body-serial', 'lens-serial', 'owner', 'artist', 'copyright', 'tagged', 'makernote', 'thumbnail', 'taken', 'camera']) assert.ok(keys.includes(k), k);
  assert.equal(cam.hidden.find(h => h.key === 'tagged').value, 'Sam Reyes, Priya Nair');
  const phone = an('IMG_4127.JPG');
  assert.deepEqual(phone.location, { lat: 50.84117, lon: -0.14561 });
  assert.match(phone.hidden.find(h => h.key === 'gps').value, /^50\.84117, -0\.14561 \(to about 5 m\)$/);
  assert.equal(an('IMG_4131.JPG').trailing.kind, 'video');
  const edited = an('DSC_0090-edit.jpg');
  assert.equal(edited.thumbMismatch, true);
  assert.ok(edited.hidden.some(h => h.key === 'history' && /4 saved steps in Korvo Z6, Lumen Studio 4.2/.test(h.value)));
  assert.equal(an('received_8817.webp').location.lat, 51.50731);
  assert.equal(an('IMG_4188.HEIC').location.lon, -0.145481);
  const shot = an('Screenshot 2026-11-29 at 09.14.22.png');
  assert.ok(shot.hidden.some(h => h.key === 'png-software'));
  assert.equal(TL.hiddenByGroup(cam).serials.length, 3);
});

test('the batch: places cluster and a shared camera serial shows', () => {
  const names = fs.readdirSync(path.join(ROOT, 'samples')).sort();
  const b = TL.batchSummary(names.map(an));
  assert.equal(b.withLocation, 8);
  assert.deepEqual(b.places.map(p => p.count), [6, 1, 1]);
  assert.ok(b.places[0].spread < 30);
  assert.ok(b.places[1].fromFirst > 2000 && b.places[1].fromFirst < 3000);
  assert.ok(b.places[2].fromFirst > 70000);
  assert.deepEqual(b.serials, [{ serial: '3041187', files: ['DSC_0082.JPG', 'DSC_0090-edit.jpg'] }]);
  assert.equal(b.unreadable, 1);
  assert.equal(b.thumbMismatch, 1);
});

test('removing hidden details keeps the picture and the turn, and nothing else', () => {
  for (const name of ['IMG_4128.JPG', 'DSC_0082.JPG', 'IMG_4131.JPG', 'bake-club-logo.png', 'received_8817.webp', 'celebration.gif', 'Screenshot 2026-11-29 at 09.14.22.png']) {
    const b = sample(name);
    const rec = an(name);
    const out = TL.stripBytes(b, rec, TL.DEFAULT_POLICY);
    assert.ok(out.bytes && out.bytes.length < b.length, name + ' got smaller');
    const v = TL.verifyOutput(out.bytes, name, TL.DEFAULT_POLICY);
    assert.ok(v.ok, name + ': ' + v.left.map(h => h.label).join(', '));
    assert.equal(v.orientation, rec.orientation, name + ' keeps its turn');
    assert.equal(v.width, rec.width);
  }
  // The scan data itself is copied byte for byte.
  const b = sample('DSC_0082.JPG');
  const j = TL.parseJpeg(b);
  const sos = j.segments.find(s => s.type === 'sos');
  const scan = Buffer.from(b.subarray(sos.offset, sos.scanEnd));
  const out = TL.stripBytes(b, an('DSC_0082.JPG'), TL.DEFAULT_POLICY).bytes;
  assert.ok(Buffer.from(out).indexOf(scan) > 0);
  // The video clip after a motion photo goes.
  const motion = TL.stripBytes(sample('IMG_4131.JPG'), an('IMG_4131.JPG'), TL.DEFAULT_POLICY).bytes;
  assert.equal(TL.parseJpeg(motion).trailing, 0);
  // A cut-short JPEG is given a proper ending.
  const cut = TL.stripBytes(sample('IMG_4190.JPG'), an('IMG_4190.JPG'), TL.DEFAULT_POLICY);
  assert.deepEqual(Array.from(cut.bytes.subarray(-2)), [0xFF, 0xD9]);
  assert.match(cut.notes[0], /cut short/);
  assert.equal(TL.stripBytes(sample('IMG_4188.HEIC'), an('IMG_4188.HEIC'), TL.DEFAULT_POLICY).bytes, null);
});

test('keeping a group carries over exactly that group', () => {
  const name = 'IMG_4127.JPG', b = sample(name), rec = an(name);
  const where = TL.stripBytes(b, rec, { where: true }).bytes;
  const r1 = TL.analyseFile(where, name);
  assert.deepEqual(r1.location, rec.location);
  assert.ok(!r1.hidden.some(h => h.group === 'when'), 'the satellite date stays out unless the date is kept');
  assert.ok(TL.verifyOutput(where, name, { where: true }).ok);
  const both = TL.analyseFile(TL.stripBytes(b, rec, { where: true, when: true }).bytes, name);
  assert.ok(both.hidden.some(h => h.key === 'gps-date'));
  const cam = TL.analyseFile(TL.stripBytes(sample('DSC_0082.JPG'), an('DSC_0082.JPG'), { serials: true, people: true }).bytes, 'x.jpg');
  assert.equal(cam.exif.bodySerial, '3041187');
  assert.equal(cam.exif.artist, 'R. Okafor');
  assert.ok(!cam.hidden.some(h => h.key === 'tagged'), 'names kept only in XMP are not carried over');
  assert.equal(TL.keptExifSpec(b, rec, TL.DEFAULT_POLICY, false), null);
  const all = TL.keptExifSpec(b, rec, ALL_KEPT, false);
  assert.ok(all.gps.length > 4 && all.ifd0.length >= 2);
});

test('EXIF written here reads back the same', () => {
  const spec = TL.exifSpecFromFields({
    make: 'Testmake', model: 'T1', orientation: 8, dateTaken: '2026:01:02 03:04:05', owner: 'A. Person',
    gps: { lat: -33.8568, lon: 151.2153, alt: -2.5, accuracy: 3, direction: 90, date: '2026:01:02' }
  });
  const t = TL.parseTiff(TL.buildTiff(spec), 0);
  assert.ok(t.ok);
  const s = t.summary;
  assert.equal(s.orientation, 8);
  assert.equal(s.owner, 'A. Person');
  assert.equal(s.gps.lat, -33.8568);
  assert.equal(s.gps.lon, 151.2153);
  assert.equal(s.gps.alt, -2.5);
  assert.equal(s.gps.direction, 90);
  const app1 = TL.exifApp1(TL.buildTiff(spec));
  assert.equal(app1[0], 0xFF); assert.equal(app1[1], 0xE1);
  assert.equal((app1[2] << 8 | app1[3]) + 2, app1.length);
});

test('XMP, including odd characters, is read without throwing', () => {
  const x = TL.parseXmp(TL.buildXmp({ creators: ['Zoë & Co'], people: ['A', 'B'], rights: '© 2026', history: [{ action: 'saved', agent: 'Ed', when: 'now' }] }));
  assert.deepEqual(x.creators, ['Zoë & Co']);
  assert.deepEqual(x.people, ['A', 'B']);
  assert.equal(x.historySteps, 1);
  assert.equal(TL.parseXmp('<x dc:title="&#x110000;"/>').title, '�');
  assert.deepEqual(TL.parseXmp('<x exif:GPSLatitude="51,30.5N" exif:GPSLongitude="0,7.5W"/>').gps, { lat: 51.508333, lon: -0.125, alt: null, accuracy: null, direction: null, date: '' });
});

test('presets plan the right sizes and never enlarge', () => {
  const email = TL.resolvePreset('email');
  assert.deepEqual([TL.planSize(4032, 3024, email).width, TL.planSize(4032, 3024, email).height], [2048, 1536]);
  assert.equal(TL.planSize(800, 600, email).scale, 1);
  const social = TL.resolvePreset('social');
  const s = TL.planSize(4032, 3024, social);
  assert.deepEqual([s.width, s.height], [1080, 1350]);
  assert.deepEqual(s.crop, { x: 807, y: 0, width: 2419, height: 3024 });
  const tiny = TL.planSize(400, 300, social);
  assert.deepEqual([tiny.width, tiny.height], [240, 300]);
  assert.equal(TL.resolvePreset('portal').maxBytes, 1940000);
  assert.equal(TL.limitToBytes(0), 0);
  assert.equal(TL.resolvePreset('original').maxBytes, 0);
  assert.equal(TL.resolvePreset('nonsense').id, 'email');
  assert.equal(TL.resolvePreset('email', { longEdge: 1000 }).longEdge, 1000);
});

test('formats are chosen for good reasons', () => {
  const photo = { animated: false }, p = TL.resolvePreset('email');
  assert.deepEqual(TL.chooseFormat(photo, p, { isGraphic: false }).formats, ['jpeg']);
  assert.deepEqual(TL.chooseFormat(photo, p, { isGraphic: true }).formats, ['png', 'jpeg']);
  assert.deepEqual(TL.chooseFormat(photo, p, { hasAlpha: true }).formats, ['png']);
  assert.deepEqual(TL.chooseFormat(photo, TL.resolvePreset('web'), { hasAlpha: true }).formats, ['webp']);
  assert.deepEqual(TL.chooseFormat(photo, TL.resolvePreset('portal'), { hasAlpha: true }).formats, ['png'], 'upload forms get PNG, not WebP');
  assert.equal(TL.formatFits('webp', TL.resolvePreset('portal')), false);
  assert.equal(TL.formatFits('webp', TL.resolvePreset('web')), true);
  assert.equal(TL.formatFits('png', TL.resolvePreset('email')), true);
  assert.equal(TL.formatFits('heic', TL.resolvePreset('original')), true);
  assert.deepEqual(TL.chooseFormat(photo, TL.resolvePreset('web'), {}, { webp: false }).formats, ['jpeg']);
  assert.deepEqual(TL.chooseFormat({ animated: true }, p, {}).formats, ['keep']);
  assert.deepEqual(TL.chooseFormat(photo, TL.resolvePreset('original'), {}).formats, ['keep']);
});

test('pixels: transparency and flat artwork are told apart from photos', () => {
  const w = 40, h = 10;
  const flat = new Uint8ClampedArray(w * h * 4).fill(255);
  assert.equal(TL.classifyPixels(flat, w, h).isGraphic, true);
  const noisy = flat.map((v, i) => (i % 4 === 3 ? 255 : (i * 7919) % 251));
  assert.equal(TL.classifyPixels(noisy, w, h).isGraphic, false);
  const clear = new Uint8ClampedArray(w * h * 4);
  const c = TL.classifyPixels(clear, w, h);
  assert.equal(c.hasAlpha, true);
  assert.equal(c.alphaShare, 1);
});

test('shaped copies are framed on the detail, and flat pictures stay centred', () => {
  const w = 64, h = 32;
  assert.deepEqual(TL.bestCropFocus(new Array(w * h).fill(100), w, h, [1, 1]), { x: 0.5, y: 0.5 });
  const busyRight = Array.from({ length: w * h }, (v, i) => ((i % w) > 48 && ((i % w) + Math.floor(i / w)) % 2 ? 255 : 30));
  assert.ok(TL.bestCropFocus(busyRight, w, h, [1, 1]).x > 0.6);
  const tall = Array.from({ length: w * h }, (v, i) => (Math.floor(i / w) < 6 && (i % 2) ? 255 : 30));
  const f = TL.bestCropFocus(tall, w, h, [4, 1]);
  assert.equal(f.x, 0.5);
  assert.ok(f.y < 0.4);
  assert.deepEqual(TL.bestCropFocus([1, 2, 3, 4], 2, 2, [1, 1]), { x: 0.5, y: 0.5 });
  assert.equal(TL.aspectId([16, 9]), '16:9');
  assert.equal(TL.aspectId(null), 'keep');
});

test('the size search finds the best quality under a limit, then shrinks if it must', async () => {
  const calls = [];
  const enc = (q, s) => { calls.push([q, s]); return Promise.resolve({ size: Math.round(3e6 * q * q * s * s) }); };
  const free = await TL.fitToBytes(enc, { quality: 0.8 });
  assert.equal(free.quality, 0.8); assert.equal(free.tries, 1); assert.equal(free.fits, true);
  calls.length = 0;
  const r = await TL.fitToBytes(enc, { quality: 0.9, maxBytes: 1.5e6 });
  assert.equal(r.fits, true);
  assert.ok(r.result.size <= 1.5e6);
  assert.ok(r.quality > 0.65 && r.quality < 0.72, 'about sqrt(0.5) = 0.707: ' + r.quality);
  assert.equal(r.scale, 1);
  const small = await TL.fitToBytes(enc, { quality: 0.9, maxBytes: 2e5 });
  assert.ok(small.fits && small.scale < 1 && small.result.size <= 2e5);
  const png = await TL.fitToBytes((q, s) => Promise.resolve({ size: Math.round(5e6 * s * s) }), { lossless: true, maxBytes: 1e6 });
  assert.ok(png.fits && png.result.size <= 1e6 && png.scale < 0.45);
  const never = await TL.fitToBytes(() => Promise.resolve({ size: 9e9 }), { quality: 0.9, maxBytes: 1 });
  assert.equal(never.fits, false);
});

test('the whole pack: shares of a total, and parts for several emails', () => {
  const items = [{ size: 4e6 }, { size: 2e6 }, { size: 1e6, fixed: true }];
  assert.equal(TL.shareBudget(items, 0).fits, true);
  assert.equal(TL.shareBudget(items, 8e6).fits, true);
  const s = TL.shareBudget(items, 4e6);
  assert.equal(s.fits, false);
  assert.equal(s.targets[2], null);
  assert.ok(s.targets[0] > s.targets[1]);
  assert.ok(s.targets[0] + s.targets[1] + 1e6 + 3 * TL.ZIP_ENTRY_BYTES <= 4e6);
  assert.equal(TL.shareBudget(items, 5e5).factor, 0);
  const parts = TL.splitParts([9e6, 9e6, 3e6, 20e6, 1e6], 14e6);
  assert.deepEqual(parts.map(p => p.indexes), [[0], [1, 2], [3], [4]], 'parts keep the files in order');
  assert.deepEqual(parts.map(p => p.over), [false, false, true, false]);
  assert.ok(parts.every(p => p.over || p.bytes <= 14e6));
  assert.deepEqual(TL.splitParts([], 1e6), []);
  const w = TL.settingsFromJson(TL.settingsToJson({ preset: 'email', whole: { mode: 'split', mb: 9.5 } }));
  assert.deepEqual(w.settings.whole, { mode: 'split', mb: 9.5 });
  assert.deepEqual(TL.settingsFromJson('{"app":"travel-light","whole":{"mode":"x","mb":-2}}').settings.whole, { mode: 'none', mb: 14 });
});

test('look-alikes: near-identical shots are grouped and the sharpest kept', () => {
  const gray = Array.from({ length: 72 }, (v, i) => (i * 37) % 251);
  const h = TL.dhash(gray);
  assert.match(h, /^[0-9a-f]{16}$/);
  assert.equal(TL.hamming(h, h), 0);
  assert.equal(TL.dhash(gray.map(v => v + 1)), h, 'a slightly brighter copy hashes the same');
  assert.equal(TL.dhash(new Array(72).fill(9)), '0000000000000000', 'flat areas give no bits');
  const flipped = ((parseInt(h.slice(0, 8), 16) ^ 7) >>> 0).toString(16).padStart(8, '0') + h.slice(8);
  assert.equal(TL.hamming(h, flipped), 3);
  const opposite = h.split('').map(d => (15 - parseInt(d, 16)).toString(16)).join('');
  assert.equal(TL.hamming(h, opposite), 64);
  const items = [{ hash: h, sharpness: 300, size: 5 }, { hash: opposite, sharpness: 900 }, { hash: flipped, sharpness: 700, size: 4 }, { hash: null }];
  assert.deepEqual(TL.lookAlikeGroups(items), [[0, 2]]);
  assert.equal(TL.sharpestOf([0, 2], items), 2);
  assert.deepEqual(TL.lookAlikeGroups(items, 0), []);
  const sharp = Array.from({ length: 100 }, (v, i) => ((i % 10) + Math.floor(i / 10)) % 2 ? 255 : 0);
  const soft = Array.from({ length: 100 }, (v, i) => (i % 10) * 25);
  assert.ok(TL.sharpness(sharp, 10, 10) > TL.sharpness(soft, 10, 10) * 10);
  assert.equal(TL.sharpness([5], 1, 1), 0);
});

test('names: parts, numbering, order, clashes and unsafe characters', () => {
  const items = [
    { name: 'IMG_2.JPG', date: '2026:11:28 10:43:52', width: 2048, height: 1536, camera: 'Halden P8', ext: 'jpg' },
    { name: 'IMG_1.JPG', date: '2026:11:28 10:41:07', width: 2048, height: 1536, camera: 'Halden P8', ext: 'jpg' },
    { name: 'a:b?.png', date: '', width: 10, height: 10, camera: '', ext: 'png' }
  ];
  const r = TL.planNames(items, '{date} {n}', { order: 'taken' });
  assert.deepEqual(r.names.map(n => n.file), ['2026-11-28 02.jpg', '2026-11-28 01.jpg', 'undated 03.png']);
  const h = TL.planNames(items, 'Bake sale {n} {camera}', { lower: true, spaces: 'hyphen', order: 'name' });
  assert.deepEqual(h.names.map(n => n.file), ['bake-sale-03-halden-p8.jpg', 'bake-sale-02-halden-p8.jpg', 'bake-sale-01.png']);
  const clash = TL.planNames(items, 'same', { order: 'added' });
  assert.deepEqual(clash.names.map(n => n.file), ['same.jpg', 'same-2.jpg', 'same.png']);
  assert.equal(TL.planNames(items, '{name}').names[2].file, 'a-b.png');
  assert.deepEqual(TL.planNames(items, '{nope}').unknownTokens, ['{nope}']);
  assert.equal(TL.safeName('CON'), 'CON-photo');
  assert.equal(TL.safeName('...'), 'photo');
  assert.equal(TL.safeName('x'.repeat(300)).length, 100);
});

test('the zip opens: stored entries with the right CRCs and UTF-8 names', () => {
  const entries = [{ name: 'a.jpg', bytes: sample('team-sheet.jpg') }, { name: 'Zoë 2.png', bytes: new Uint8Array([1, 2, 3]) }];
  const zip = Buffer.from(TL.makeZip(entries, { y: 2026, mo: 12, d: 14, h: 9, mi: 30, s: 10 }));
  const eocd = zip.length - 22;
  assert.equal(zip.readUInt32LE(eocd), 0x06054B50);
  assert.equal(zip.readUInt16LE(eocd + 10), 2);
  let o = zip.readUInt32LE(eocd + 16);
  for (const e of entries) {
    assert.equal(zip.readUInt32LE(o), 0x02014B50);
    const crc = zip.readUInt32LE(o + 16), size = zip.readUInt32LE(o + 24), nl = zip.readUInt16LE(o + 28), lho = zip.readUInt32LE(o + 42);
    assert.equal(zip.slice(o + 46, o + 46 + nl).toString('utf8'), e.name);
    assert.equal(crc, TL.crc32(e.bytes));
    const dataAt = lho + 30 + zip.readUInt16LE(lho + 26);
    assert.deepEqual(new Uint8Array(zip.slice(dataAt, dataAt + size)), new Uint8Array(e.bytes));
    o += 46 + nl;
  }
});

test('the record CSV opens cleanly in a spreadsheet', () => {
  const csv = TL.toCsv([['a', 'b,c', 'say "hi"', '=SUM(A1)', 5]]);
  assert.equal(csv, '﻿a,"b,c","say ""hi""","=SUM(A1)",5\r\n');
  const rows = TL.reportRows([{ name: 'x.jpg', outName: 'y.jpg', label: 'JPEG photo', size: 1000, outSize: 250, width: 4, height: 3, outWidth: 2, outHeight: 1, outFormat: 'JPEG', outQuality: 0.82, location: { lat: 1, lon: 2 }, removed: ['Location', 'Device'], notes: [] }]);
  assert.equal(rows[0].length, rows[1].length);
  assert.deepEqual(rows[1].slice(5, 12), ['75%', '4x3', '2x1', 'JPEG', 82, 'yes', 'Location; Device']);
});

test('saved settings round-trip and bad files are refused politely', () => {
  const s = { preset: 'portal', custom: { quality: 0.7, longEdge: 3000 }, policy: { when: true }, naming: { pattern: '{date} {n}', order: 'name', lower: true, spaces: 'hyphen' } };
  const back = TL.settingsFromJson(TL.settingsToJson(s));
  assert.ok(back.ok);
  assert.equal(back.settings.preset, 'portal');
  assert.equal(back.settings.policy.when, true);
  assert.equal(back.settings.policy.where, false);
  assert.equal(back.settings.naming.pattern, '{date} {n}');
  assert.equal(TL.settingsFromJson('nope').ok, false);
  assert.match(TL.settingsFromJson('{"app":"other"}').error, /not saved by Travel light/);
  const clamped = TL.settingsFromJson('{"app":"travel-light","preset":"bad","custom":{"quality":9,"longEdge":-4,"format":"bmp"}}');
  assert.equal(clamped.settings.preset, 'email');
  assert.equal(clamped.settings.custom.quality, 1);
  assert.equal(clamped.settings.custom.longEdge, 0);
  assert.equal(clamped.settings.custom.format, undefined);
});

test('the sample recipes rebuild the sample files exactly', () => {
  const rec = TL.sampleRecipes().find(r => r.name === 'IMG_4127.JPG');
  const jpg = sample('IMG_4127.JPG');
  const r = TL.analyseFile(jpg, rec.name);
  // Remove what finishSample adds, then add it again: the bytes must match.
  const j = TL.parseJpeg(jpg);
  const exif = j.segments.find(s => s.type === 'exif');
  const thumb = jpg.slice(r.exif.thumbnail.offset, r.exif.thumbnail.offset + r.exif.thumbnail.length);
  const bare = new Uint8Array(Buffer.concat([Buffer.from(jpg.subarray(0, exif.offset)), Buffer.from(jpg.subarray(exif.end))]));
  assert.deepEqual(TL.finishSample(rec, bare, thumb), jpg);
  assert.equal(TL.mulberry32(1)(), TL.mulberry32(1)());
  assert.equal(TL.sniff(TL.minimalPdf(), 'a').kind, 'pdf');
  assert.equal(TL.humanBytes(1125000), '1.13 MB');
  assert.equal(TL.humanBytes(999), '999 bytes');
  assert.equal(TL.plainDate('2026:11:28 14:51:33'), '28 November 2026 at 14:51');
});

test('damaged and hostile input gives a clear answer, never an exception', () => {
  const rnd = TL.mulberry32(99);
  const bases = ['DSC_0090-edit.jpg', 'bake-club-logo.png', 'received_8817.webp', 'celebration.gif', 'IMG_4188.HEIC'].map(sample);
  for (let i = 0; i < 300; i++) {
    const b = new Uint8Array(bases[i % bases.length].subarray(0, 4000 + Math.floor(rnd() * 20000)));
    for (let k = 0; k < 20; k++) b[Math.floor(rnd() * b.length)] = Math.floor(rnd() * 256);
    const r = TL.analyseFile(b, 'fuzz');
    assert.ok(r.kind);
    if (r.canStrip) TL.stripBytes(b, r, TL.DEFAULT_POLICY);
  }
});
