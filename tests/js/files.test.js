// Recognising files, reading photos and PDFs from their bytes, and the zip writer.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { M, ROOT, SCRATCH, bytes, same, have, run } = require('./support');

const sample = (rel) => bytes(fs.readFileSync(path.join(ROOT, 'samples', rel)));
const ascii = (s) => Array.from(s, (c) => c.charCodeAt(0));
const u8 = (...parts) => bytes(Buffer.from([].concat(...parts)));

test('sniff knows every sample by its bytes', () => {
  const want = {
    'brackenford-programme.pdf': 'pdf', 'operations-lecture-slides.pdf': 'pdf', 'window-poster.pdf': 'pdf', 'case-club-card.pdf': 'pdf',
    'awkward/programme-saved-as-spreads.pdf': 'pdf', 'awkward/handbook-locked.pdf': 'pdf', 'awkward/quiz-flyer-with-bleed.pdf': 'pdf',
    'awkward/scanned-letter-sideways.pdf': 'pdf', 'awkward/programme-cut-short.pdf': 'pdf', 'awkward/phone-photo-sideways.jpg': 'jpeg',
    'awkward/not-really-a.pdf': 'html',
  };
  for (const [rel, type] of Object.entries(want)) assert.equal(M.sniff(sample(rel), path.basename(rel)).type, type, rel);
  assert.match(M.sniff(sample('awkward/not-really-a.pdf'), 'x.pdf').why, /web page saved with a \.pdf name/);
});

test('sniff explains files it cannot use', () => {
  const zip = (inside) => u8([0x50, 0x4b, 0x03, 0x04, 20, 0, 0, 0], ascii(inside));
  const ftyp = (brand) => u8([0, 0, 0, 0x18], ascii('ftyp' + brand), [0, 0, 0, 0]);
  const cases = [
    [u8([]), 'a.pdf', 'empty'], [zip('word/document.xml'), 'report.zip', 'docx'], [zip('[Content_Types].xml'), 'report.docx', 'docx'],
    [zip('ppt/slides/slide1.xml'), 'deck', 'pptx'], [zip('xl/workbook.xml'), 'sums', 'xlsx'], [zip('photos/a.pdf'), 'bundle.zip', 'zip'],
    [u8(ascii('  <!DOCTYPE html><html>')), 'a.pdf', 'html'], [u8(ascii('<html><body>Sign in')), 'b', 'html'],
    [ftyp('heic'), 'IMG_0001.HEIC', 'heic'], [ftyp('mif1'), 'x', 'heic'], [ftyp('avif'), 'x', 'avif'], [ftyp('isom'), 'clip.mp4', 'video'],
    [u8([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10]), 'p', 'png'], [u8(ascii('GIF89a')), 'g', 'gif'],
    [u8(ascii('RIFF'), [0, 0, 0, 0], ascii('WEBPVP8 ')), 'w', 'webp'], [u8([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1]), 'old.doc', 'ole'],
    [u8(ascii('junk\n%PDF-1.7\n')), 'x', 'pdf'], [u8(ascii('hello')), 'letter.pdf', 'not-pdf'], [u8(ascii('hello')), 'notes.txt', 'unknown'],
  ];
  for (const [b, name, type] of cases) assert.equal(M.sniff(b, name).type, type, name + ' as ' + type);
  assert.match(M.sniff(ftyp('heic'), 'x').why, /iPhone HEIC photo/);
  assert.match(M.sniff(zip('word/'), 'x').why, /Save as \(or Download\) PDF/);
});

test('sniff sees through a byte order mark at the start of a web page', () => {
  const page = u8([0xef, 0xbb, 0xbf], ascii('<!DOCTYPE html>\n<html lang="en"><meta charset="utf-8"><title>Session expired</title>'));
  assert.equal(M.sniff(page, 'statement.pdf').type, 'html');
});

test('pdfQuickFacts spots locked and cut-short PDFs from their bytes', () => {
  const locked = M.pdfQuickFacts(sample('awkward/handbook-locked.pdf'));
  same([locked.encrypted, locked.hasEOF, locked.cutShort, locked.version], [true, true, false, '1.3']);
  const short = M.pdfQuickFacts(sample('awkward/programme-cut-short.pdf'));
  same([short.encrypted, short.hasEOF, short.cutShort, short.xrefOk], [false, false, true, false]);
  const fine = M.pdfQuickFacts(sample('brackenford-programme.pdf'));
  same([fine.encrypted, fine.cutShort, fine.xrefOk, fine.headAt, fine.version], [false, false, true, 0, '1.4']);
  // the word on its own, as text in a page, is not encryption
  const words = u8(ascii('%PDF-1.4\n1 0 obj (see /Encrypt in the manual) endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n'));
  assert.equal(M.pdfQuickFacts(words).encrypted, false);
  const real = u8(ascii('%PDF-1.4\ntrailer << /Root 1 0 R /Encrypt 9 0 R >>\n%%EOF\n'));
  assert.equal(M.pdfQuickFacts(real).encrypted, true);
});

test('jpegInfo reads the size and the camera turning note', () => {
  same(M.jpegInfo(sample('awkward/phone-photo-sideways.jpg')), { width: 1200, height: 1600, orientation: 6, dpi: 72, progressive: false, cmyk: false });
  // a hand-made header: big-endian EXIF saying "turn 270", then a progressive CMYK frame
  const exif = [].concat(ascii('Exif'), [0, 0], ascii('MM'), [0, 42, 0, 0, 0, 8, 0, 1, 0x01, 0x12, 0, 3, 0, 0, 0, 1, 0, 8, 0, 0, 0, 0, 0, 0]);
  const sof = [8, 0x01, 0x2c, 0x01, 0x90, 4, 1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0, 4, 0x11, 0];
  const seg = (marker, body) => [0xff, marker, (body.length + 2) >> 8, (body.length + 2) & 255].concat(body);
  const jpg = u8([0xff, 0xd8], seg(0xe1, exif), seg(0xc2, sof), [0xff, 0xd9]);
  same(M.jpegInfo(jpg), { width: 400, height: 300, orientation: 8, dpi: null, progressive: true, cmyk: true });
  same([1, 2, 3, 5, 6, 8, 9].map(M.orientationTurn), [0, 0, 180, 90, 90, 270, 0]);
});

test('pngInfo reads the size, colour type and resolution', (t) => {
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type, 'latin1'), Buffer.from(data)]);
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(zlib.crc32(body));
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(300, 0); ihdr.writeUInt32BE(200, 4); ihdr[8] = 8; ihdr[9] = 6; ihdr[12] = 1;
  const phys = Buffer.alloc(9); phys.writeUInt32BE(5906, 0); phys.writeUInt32BE(5906, 4); phys[8] = 1; // 150 dots per inch
  const png = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10]), chunk('IHDR', ihdr), chunk('pHYs', phys),
    chunk('IDAT', zlib.deflateSync(Buffer.alloc(201 * 300 * 4))), chunk('IEND', Buffer.alloc(0))]);
  same(M.pngInfo(bytes(png)), { width: 300, height: 200, dpi: 150, colorType: 6, interlaced: true });
  same(M.pngInfo(bytes(png.subarray(0, 20))), { width: 0, height: 0, dpi: null, colorType: 0, interlaced: false });
  // and one written by an ordinary image library
  if (!have('python3')) { t.skip('python3 is not installed'); return; }
  const out = path.join(SCRATCH, 'made-by-pillow.png');
  const r = run('python3', ['-c', 'import sys; from PIL import Image; Image.new("RGB", (640, 480), (10, 20, 30)).save(sys.argv[1], dpi=(300, 300))', out]);
  if (r.status !== 0) { t.skip('Pillow is not available'); return; }
  same(M.pngInfo(bytes(fs.readFileSync(out))), { width: 640, height: 480, dpi: 300, colorType: 2, interlaced: false });
});

test('imagePage sizes a photo by its resolution, or to fit A4 the way it is shown', () => {
  same(M.imagePage(1200, 1600, 6, 72), { media: [0, 0, 1200, 1600], crop: null, trim: null, rotate: 90,
    facts: { imgPx: [1600, 1200], imgShare: 1, ink: [0, 0, 1, 1], blank: false } });
  same(M.imagePage(3000, 2400, 1, 300).media, [0, 0, 720, 576]); // 10 x 8 inches
  const k = Math.min(841.89 / 1600, 595.28 / 1200); // no resolution: shown landscape, so fitted to landscape A4
  same(M.imagePage(1200, 1600, 6).media, [0, 0, M.round(1200 * k, 3), M.round(1600 * k, 3)]);
  const small = Math.min(841.89 / 100, 595.28 / 75);
  same(M.imagePage(100, 75, 1, 72).media, [0, 0, M.round(100 * small, 3), M.round(75 * small, 3)]); // under 1.5 inches wide is not believed
  same(M.imagePage(30000, 300, 1, 600).media[2], 841.89); // 50 inches wide is not believed either
  assert.equal(M.imagePage(100, 100, 3).rotate, 180);
});

test('safeText keeps to characters the built-in fonts can draw', () => {
  assert.equal(M.safeText('Caf\u00e9 \u201cquotes\u201d \u2018it\u2019s\u2019 \u2013 dash \u2014 end'), 'Cafe "quotes" \'it\'s\' - dash - end');
  assert.equal(M.safeText('Z\u00fcrich \u2192 \u00a35 \u4e2d'), 'Zurich ? ?5 ?');
  assert.equal(M.safeText(null), '');
  assert.equal(M.safeText(42), '42');
});

test('zipStore writes a zip that other tools read, with the right files and CRCs', (t) => {
  const pdf = sample('window-poster.pdf');
  const note = bytes(Buffer.from('Print the fronts first.\n'));
  const zipped = M.zipStore([{ name: 'poster-A4.pdf', data: pdf }, { name: 'notes/r\u00e9sum\u00e9.txt', data: note }, { name: 'empty.txt', data: bytes(Buffer.alloc(0)) }]);
  const big = bytes(Buffer.from(Array.from({ length: 5000 }, (v, i) => (i * 7919) & 255)));
  assert.equal(M.crc32(big), zlib.crc32(Buffer.from(big)));
  assert.equal(M.crc32(bytes(Buffer.alloc(0))), 0);
  const file = path.join(SCRATCH, 'store.zip');
  fs.writeFileSync(file, zipped);
  if (!have('python3')) { t.skip('python3 is not installed'); return; }
  const script = 'import json, sys, zipfile, zlib\nz = zipfile.ZipFile(sys.argv[1])\nprint(json.dumps({"bad": z.testzip(), "names": z.namelist(), ' +
    '"crc": [i.CRC for i in z.infolist()], "sizes": [len(z.read(n)) for n in z.namelist()], "kinds": [i.compress_type for i in z.infolist()], ' +
    '"dates": [list(i.date_time) for i in z.infolist()], "note": z.read(z.namelist()[1]).decode()}))';
  const r = run('python3', ['-c', script, file]);
  assert.equal(r.status, 0, r.stderr);
  const got = JSON.parse(r.stdout);
  same(got.bad, null);
  same(got.names, ['poster-A4.pdf', 'notes/r_sum_.txt', 'empty.txt']);
  same(got.crc, [zlib.crc32(Buffer.from(pdf)), zlib.crc32(Buffer.from(note)), 0]);
  same(got.sizes, [pdf.length, note.length, 0]);
  same(got.kinds, [0, 0, 0]); // stored, not compressed
  same(got.dates[0], [2026, 12, 25, 12, 0, 0]);
  assert.equal(got.note, 'Print the fronts first.\n');
});
