// Tests for the model's pure logic: hashing, zips, file inspection,
// geometry, finding places to sign, pen strokes, lifting ink, kits,
// records and the copy check. Run with: node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('crypto');
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { DL, PDFLib, sample, readPdf } = require('./helpers');

const close = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) <= tol, `${a} is not close to ${b}`);

test('sha256 matches Node on awkward lengths', () => {
  for (const n of [0, 1, 55, 56, 63, 64, 65, 1000, 70000]) {
    const buf = crypto.randomBytes(n);
    assert.equal(DL.sha256(new Uint8Array(buf)), crypto.createHash('sha256').update(buf).digest('hex'), `length ${n}`);
  }
});

test('crc32 gives the standard check value', () => {
  assert.equal(DL.crc32(new TextEncoder().encode('123456789')).toString(16), 'cbf43926');
});

test('base64 round trip, with and without a data URL prefix', () => {
  const bytes = new Uint8Array(crypto.randomBytes(301));
  const b64 = DL.toBase64(bytes);
  assert.equal(b64, Buffer.from(bytes).toString('base64'));
  assert.deepEqual(DL.fromBase64('data:application/pdf;base64,' + b64), bytes);
});

test('zip files open in Python and keep names and bytes', () => {
  const files = [
    { name: 'tenancy-agreement-signed.pdf', bytes: sample('tenancy-agreement.pdf') },
    { name: 'Dvořák form signed.pdf', bytes: new Uint8Array([1, 2, 3]) },
    { name: 'tenancy-agreement-signed.pdf', bytes: new Uint8Array([4]) }
  ];
  const zip = DL.makeZip(files, new Date(2026, 11, 13, 10, 30));
  const tmp = path.join(os.tmpdir(), 'dl-zip-' + process.pid + '.zip');
  fs.writeFileSync(tmp, zip);
  const out = execFileSync('python3', ['-c', `
import zipfile, sys, hashlib
z = zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None
for i in z.infolist(): print(i.filename, i.file_size, hashlib.sha256(z.read(i)).hexdigest())`, tmp]).toString().trim().split('\n');
  fs.unlinkSync(tmp);
  assert.equal(out.length, 3);
  assert.ok(out[0].startsWith('tenancy-agreement-signed.pdf ' + files[0].bytes.length + ' ' + DL.sha256(files[0].bytes)));
  assert.ok(out[1].startsWith('Dvořák form signed.pdf 3'));
  assert.ok(out[2].startsWith('tenancy-agreement-signed 2.pdf 1'), 'a repeated name is numbered');
});

test('sniff tells file types apart by their bytes', () => {
  assert.equal(DL.sniff(sample('tenancy-agreement.pdf')), 'pdf');
  assert.equal(DL.sniff(sample('signature-photo.jpg')), 'jpeg');
  assert.equal(DL.sniff(sample('sample-kit.json')), 'json');
  assert.equal(DL.sniff(new Uint8Array(0)), 'empty');
  assert.equal(DL.sniff(new Uint8Array([0, 0, 0, 24, 102, 116, 121, 112, 104, 101, 105, 99])), 'heic');
  assert.equal(DL.sniff(new TextEncoder().encode('PK\u0003\u0004')), 'zip');
  assert.equal(DL.sniff(new TextEncoder().encode('hello')), 'unknown');
});

test('inspectPdfBytes finds encryption, signatures and damage', () => {
  const ten = DL.inspectPdfBytes(sample('tenancy-agreement.pdf'));
  assert.equal(ten.isPdf, true); assert.equal(ten.xrefKind, 'table'); assert.deepEqual(ten.problems, []);
  assert.equal(ten.encrypted, false); assert.equal(ten.revisions, 1);
  const offer = DL.inspectPdfBytes(sample('offer-acceptance.pdf'));
  assert.equal(offer.signatures.length, 1);
  assert.equal(offer.signatures[0].name, 'Admissions Office, University of Kestrel Vale');
  assert.equal(offer.signatures[0].date, '2026-12-01T09:30');
  assert.equal(offer.signatures[0].coversWholeFile, true);
  assert.equal(DL.inspectPdfBytes(sample('locked-agreement.pdf')).encrypted, true);
  const dmg = DL.inspectPdfBytes(sample('damaged-letter.pdf'));
  assert.ok(dmg.problems.includes('truncated'));
  assert.equal(DL.inspectPdfBytes(new TextEncoder().encode('not a pdf')).isPdf, false);
  assert.deepEqual(DL.describeIssues(DL.inspectPdfBytes(new TextEncoder().encode('x'))), [{ level: 'stop', text: 'This is not a PDF.' }]);
  assert.ok(DL.describeIssues(offer).some(i => /certificate-based digital signature from Admissions Office/.test(i.text)));
});

test('signedFieldNames only lists signature fields that hold a value', () => {
  assert.deepEqual(DL.signedFieldNames(sample('offer-acceptance.pdf')), ['university_signature']);
  assert.deepEqual(DL.signedFieldNames(sample('sponsorship-agreement.pdf')), []);
});

test('repairPdf rebuilds a cut-off download that pdf.js can then read', async () => {
  const fixed = DL.repairPdf(sample('damaged-letter.pdf'));
  assert.ok(fixed && fixed.objects >= 4);
  const pages = await readPdf(fixed.bytes);
  assert.equal(pages.length, 1);
  assert.ok(pages[0].items.some(i => /Letter of agreement/.test(i.str)));
  assert.equal(DL.repairPdf(new TextEncoder().encode('nothing here')), null);
});

test('jpegOrientation reads the EXIF tag a phone writes', () => {
  assert.equal(DL.jpegOrientation(sample('signature-photo.jpg')), 6);
  assert.equal(DL.jpegOrientation(sample('tenancy-agreement.pdf')), 1);
});

test('geometry: display and user space agree for every rotation and an offset box', () => {
  const view = [20, 30, 575, 812];
  for (const r of [0, 90, 180, 270, -90, 450]) {
    const g = DL.pageGeom(view, r);
    const rr = ((r % 360) + 360) % 360;
    assert.equal(g.rotate, rr);
    assert.equal(g.W, rr % 180 ? 782 : 555);
    for (const [dx, dy] of [[0, 0], [10, 20], [g.W, g.H], [100.5, 3.25]]) {
      const u = DL.displayToUser(dx, dy, g);
      assert.ok(u[0] >= 20 - 1e-9 && u[0] <= 575 + 1e-9 && u[1] >= 30 - 1e-9 && u[1] <= 812 + 1e-9);
      const d = DL.userToDisplay(u[0], u[1], g);
      close(d[0], dx); close(d[1], dy);
    }
  }
  // On a page turned 90 degrees, the display's top-left is the user-space bottom-left.
  const g90 = DL.pageGeom(view, 90);
  assert.deepEqual(DL.displayToUser(0, 0, g90), [20, 30]);
  const p = DL.imagePlacement({ x: 10, y: 20, w: 100, h: 40 }, g90);
  assert.deepEqual(p, { x: 20 + 60, y: 30 + 10, width: 100, height: 40, rotate: 90 });
  const box = DL.userRectToDisplay([100, 200, 160, 220], DL.pageGeom([0, 0, 595, 842], 0));
  assert.deepEqual(box, { x: 100, y: 622, w: 60, h: 20 });
});

test('Helvetica widths match pdf-lib, and WinAnsi checks catch Czech letters', async () => {
  const doc = await PDFLib.PDFDocument.create();
  const font = await doc.embedFont(PDFLib.StandardFonts.Helvetica);
  // pdf-lib counts kerning when measuring but does not apply it when drawing,
  // so compare with strings that have no kerning pairs, and with the metrics by hand.
  for (const t of ['13/12/2026', '£725', '2027-01-16']) close(DL.helveticaWidth(t, 11), font.widthOfTextAtSize(t, 11), 1e-6);
  close(DL.helveticaWidth('Alex Morgan', 11), (667 + 222 + 556 + 500 + 278 + 833 + 556 + 333 + 556 + 556 + 556) * 11 / 1000);
  assert.equal(DL.winAnsiOk('Alex Morgan £725 café'), true);
  assert.equal(DL.winAnsiOk('Dvořák'), false);
  assert.equal(DL.winAnsiOk('Jiří Novák'), false);
  const size = DL.fitTextSize('13 December 2026', { w: 80, h: 14 });
  assert.ok(size >= 5 && DL.helveticaWidth('13 December 2026', size) <= 80);
  assert.equal(DL.fitTextSize('x', { w: 500, h: 14 }), 10.92);
});

test('dates in every format, and local times with their offset', () => {
  const d = new Date(2027, 0, 5);
  assert.equal(DL.formatDate(d, 'dd/mm/yyyy'), '05/01/2027');
  assert.equal(DL.formatDate(d, 'd mmmm yyyy'), '5 January 2027');
  assert.equal(DL.formatDate(d, 'yyyy-mm-dd'), '2027-01-05');
  assert.equal(DL.formatDate(d, 'dd.mm.yyyy'), '05.01.2027');
  assert.equal(DL.formatDate(d, 'mm/dd/yyyy'), '01/05/2027');
  assert.equal(DL.formatDate(d, 'nonsense'), '05/01/2027');
  assert.match(DL.localISO(new Date()), /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$/);
});

test('labels: what kind of place and whose', () => {
  const kinds = { 'Signature:': 'signature', 'Signed by the Tenant': 'signature', 'Tenant initials': 'initials', 'Date:': 'date',
    'Dated': 'date', 'Print name:': 'name', 'Position': 'text', 'Sign up for the newsletter': null, 'Kitchen': null };
  for (const [label, kind] of Object.entries(kinds)) assert.equal(DL.kindOfLabel(label), kind, label);
  const roles = { 'Signed by the Tenant': 'Tenant', "Landlord's initials": 'Landlord', 'For the Society': 'Society', 'Player signature': 'Player',
    'Signature:': null, 'Print name': null, 'Sign and print name': null, 'Signed for and on behalf of the Landlord': 'Landlord', 'Parent or guardian signature': 'Guardian' };
  for (const [label, role] of Object.entries(roles)) assert.equal(DL.roleOfLabel(label), role, label);
});

test('findSpots on the tenancy agreement: every place, nothing from body text', async () => {
  const pages = await readPdf(sample('tenancy-agreement.pdf'));
  const spots = pages.flatMap((p, i) => DL.findSpots(p, i));
  assert.equal(spots.length, 20);
  assert.equal(spots.filter(s => s.page === 5).length, 2, 'page 6 only has its two initials boxes');
  const roles = DL.rolesIn(spots);
  assert.deepEqual(roles, [{ role: 'Landlord', count: 10 }, { role: 'Tenant', count: 10 }]);
  const p7 = spots.filter(s => s.page === 6 && s.role === 'Tenant').map(s => s.kind).sort();
  assert.deepEqual(p7, ['date', 'initials', 'name', 'signature']);
  // The landscape page: initials sit at the foot of the page as the reader sees it.
  const p5 = spots.filter(s => s.page === 4);
  assert.equal(p5.length, 2);
  assert.ok(p5.every(s => s.y > 450 && s.y < 555), 'near the bottom of a 555-point-tall display');
  for (const s of spots) assert.ok(s.x >= 0 && s.y >= 0 && s.x + s.w <= pages[s.page].W + 1e-6 && s.y + s.h <= pages[s.page].H + 1e-6);
  const texts = pages.map(p => DL.textLines(p.items).map(l => l.text));
  assert.equal(DL.guessRole(texts, 'Alex Morgan', roles), 'Tenant');
  assert.equal(DL.guessRole(texts, 'Dana Whitcombe', roles), 'Landlord');
  assert.equal(DL.guessRole(texts, 'Someone Else', roles), 'Landlord');
  assert.equal(DL.guessRole(texts, 'x', []), null);
});

test('findSpots uses form fields, and skips a signature field that is already signed', async () => {
  const pages = await readPdf(sample('sponsorship-agreement.pdf'));
  const spots = pages.flatMap((p, i) => DL.findSpots(p, i));
  assert.equal(spots.length, 8);
  assert.ok(spots.every(s => s.source === 'field' && s.confidence === 'sure' && s.page === 2));
  assert.deepEqual(DL.rolesIn(spots).map(r => r.role), ['Society', 'Sponsor']);
  const offer = await readPdf(sample('offer-acceptance.pdf'));
  offer[0].fields.forEach(f => { f.signed = DL.signedFieldNames(sample('offer-acceptance.pdf')).includes(f.name); });
  const os2 = DL.findSpots(offer[0], 0);
  assert.deepEqual(os2.map(s => s.kind + '/' + s.role), ['signature/Applicant', 'date/null']);
});

test('detectLines finds a blank to sign on and ignores rules, bars and underlines with text above', () => {
  const w = 400, h = 200, grey = new Uint8Array(w * h).fill(255);
  const hline = (x1, x2, y, t) => { for (let yy = y; yy < y + t; yy++) for (let x = x1; x < x2; x++) grey[yy * w + x] = 30; };
  hline(40, 300, 60, 2);                 // a blank with room above: kept
  hline(40, 300, 120, 14);               // a thick bar: rejected
  for (let x = 40; x < 300; x += 3) for (let yy = 160; yy < 168; yy++) grey[yy * w + x] = 20; // "text" right above
  hline(40, 300, 172, 2);                // a rule under that text: rejected
  hline(320, 340, 30, 2);                // too short: rejected
  const lines = DL.detectLines(grey, w, h, 2);
  assert.equal(lines.length, 1);
  assert.deepEqual(lines[0], { x1: 20, x2: 150, y: 30.5 });
  const spots = DL.findSpots({ W: 200, H: 100, items: [], fields: [], lines: lines, hasText: false }, 0);
  assert.equal(spots.length, 1);
  assert.equal(spots[0].kind, 'unknown');
  assert.equal(spots[0].confidence, 'possible');
  assert.equal(DL.findSpots({ W: 200, H: 100, items: [], fields: [], lines: lines, hasText: true }, 0).length, 0, 'unlabelled lines on text pages are rules');
});

test('marks for a role, progress, and initials on every page', async () => {
  const pages = await readPdf(sample('tenancy-agreement.pdf'));
  const spots = pages.flatMap((p, i) => DL.findSpots(p, i));
  const kit = DL.validateKit(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'samples', 'sample-kit.json'), 'utf8'))).kit;
  const marks = DL.marksForSpots(spots, 'Tenant', kit);
  assert.equal(marks.length, 10);
  assert.deepEqual(DL.progress(spots, marks, 'Tenant'), { needed: 10, done: 10, left: 0, pagesLeft: [] });
  const half = marks.filter(m => m.page < 3);
  const pr = DL.progress(spots, half, 'Tenant');
  assert.equal(pr.left, 7);
  assert.deepEqual(pr.pagesLeft, [3, 4, 5, 6]);
  const extra = DL.initialsEveryPage(pages, half, 'bottom-right');
  assert.equal(extra.length, 4);
  assert.ok(extra.every(m => m.kind === 'initials' && m.x + m.w <= pages[m.page].W && m.auto));
  assert.equal(DL.markText({ kind: 'date' }, kit, new Date(2027, 0, 16)), '16/01/2027');
  assert.equal(DL.markText({ kind: 'name' }, kit), 'Alex Morgan');
  assert.equal(DL.markText({ kind: 'name', text: 'A. Morgan' }, kit), 'A. Morgan');
  const withPos = DL.marksForSpots([{ id: 'a', kind: 'text', page: 0, x: 1, y: 1, w: 50, h: 14 }], null, kit);
  assert.equal(withPos[0].text, 'Treasurer');
  assert.equal(DL.marksForSpots([{ id: 'a', kind: 'text', page: 0, x: 1, y: 1, w: 50, h: 14 }], null, {}).length, 0);
});

test('pen strokes join up, stay in their box and thin out when fast', () => {
  const stroke = [[0, 100, 0], [50, 80, 16], [100, 100, 32], [300, 60, 40], [310, 62, 200]];
  const segs = DL.strokeSegments(stroke, 5);
  assert.equal(segs.length, 4 * 4 + 1 - 1 + 1 - 1);
  for (let i = 1; i < segs.length; i++) { assert.equal(segs[i].x1, segs[i - 1].x2); assert.equal(segs[i].y1, segs[i - 1].y2); }
  assert.ok(segs.every(s => s.w > 0 && s.w <= 5 * 1.25 + 1e-9));
  const fastPart = segs.slice(8, 12).map(s => s.w), slowPart = segs.slice(0, 4).map(s => s.w);
  assert.ok(Math.min(...fastPart) < Math.min(...slowPart), 'the long fast jump is drawn thinner');
  assert.equal(DL.strokeSegments([[5, 5, 0]], 5).length, 1, 'a dot still leaves a mark');
  const box = { x: 100, y: 200, w: 150, h: 36 };
  const fitted = DL.fitStrokes([stroke], box, 5);
  for (const s of fitted) for (const [x, y] of [[s.x1, s.y1], [s.x2, s.y2]]) {
    assert.ok(x >= box.x - 1e-6 && x <= box.x + box.w + 1e-6 && y >= box.y - 1e-6 && y <= box.y + box.h + 1e-6);
  }
  const penned = DL.strokeSegments([[0, 0, 0, 0.9], [10, 0, 10, 0.9], [20, 0, 20, 0.9]], 5);
  assert.ok(penned[penned.length - 1].w > 5, 'a pressed pen draws wider');
  assert.ok(DL.markAspect({ type: 'drawn', strokes: [stroke] }) > 2);
  assert.equal(DL.markAspect({ type: 'image', w: 300, h: 100 }), 3);
});

function photo(w, h, opts) {
  const rgba = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    // Paper lit from the top left, falling into shadow at the bottom right.
    const light = 235 - (x / w) * 60 - (y / h) * 50;
    const o = (y * w + x) * 4;
    rgba[o] = rgba[o + 1] = rgba[o + 2] = light; rgba[o + 3] = 255;
  }
  if (opts.stroke) for (let x = 20; x < w - 20; x++) {
    const y = Math.round(h / 2 + Math.sin(x / 9) * h / 5);
    for (let t = -1; t <= 1; t++) { const o = ((y + t) * w + x) * 4; rgba[o] = 30; rgba[o + 1] = 40; rgba[o + 2] = 110; }
  }
  if (opts.speck) { const o = (5 * w + 5) * 4; rgba[o] = rgba[o + 1] = rgba[o + 2] = 10; }
  return rgba;
}

test('liftInk keeps the ink, drops the shadow and specks, and crops tight', () => {
  const w = 240, h = 120;
  const res = DL.liftInk(photo(w, h, { stroke: true, speck: true }), w, h, { strength: 0.5 });
  assert.equal(res.found, true);
  assert.ok(res.specks >= 1, 'the lone dark pixel is removed');
  assert.ok(res.coverage > 0.02 && res.coverage < 0.3);
  assert.ok(res.crop[0] > 5 && res.crop[0] < 25 && res.w < w && res.h < h);
  assert.deepEqual(DL.inkWarnings(res, w, h), []);
  const blank = DL.liftInk(photo(w, h, {}), w, h);
  assert.equal(blank.found, false);
  assert.match(DL.inkWarnings(blank, w, h)[0], /No ink was found/);
  const small = DL.liftInk(photo(60, 30, { stroke: true }), 60, 30);
  assert.ok(DL.inkWarnings(small, 60, 30).some(t => /small in this photo/.test(t)));
});

test('validateKit accepts the sample, repairs gaps and explains problems', () => {
  const sampleKit = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'samples', 'sample-kit.json'), 'utf8'));
  const ok = DL.validateKit(sampleKit);
  assert.deepEqual(ok.problems, []);
  assert.equal(ok.kit.signature.type, 'drawn');
  assert.equal(ok.kit.position, 'Treasurer');
  const bad = DL.validateKit({ name: 'Jiří Novák', ink: 'red', dateFormat: 'whenever', signature: { type: 'image', png: 'data:image/jpeg;base64,xx' } });
  assert.equal(bad.kit.initials, 'JN');
  assert.equal(bad.kit.ink, '#1f2f9e');
  assert.equal(bad.kit.dateFormat, 'dd/mm/yyyy');
  assert.equal(bad.kit.signature, null);
  assert.ok(bad.problems.some(p => /PNG picture/.test(p)));
  assert.ok(bad.problems.some(p => /not say it is a Dotted line signing kit/.test(p)));
  assert.equal(DL.validateKit(null).kit, null);
  assert.equal(DL.validateKit({ signature: { type: 'drawn', strokes: [[['a', 'b']]] } }).kit.signature, null);
  assert.equal(DL.initialsOf('mary-jane van der berg'), 'MJVD');
  assert.deepEqual(DL.hexToRgb01('#ff0000'), [1, 0, 0]);
});

test('records describe the marks, and the record page says what was added', () => {
  const rec = DL.buildRecord({ name: 'a.pdf', sha256: 'ab'.repeat(32), pageCount: 7, size: 7728 },
    [{ kind: 'initials', page: 0, x: 1, y: 2, w: 3, h: 4 }, { kind: 'initials', page: 1, x: 1, y: 2, w: 3, h: 4 }, { kind: 'initials', page: 2, x: 1, y: 2, w: 3, h: 4 }, { kind: 'signature', page: 6, x: 1, y: 2, w: 3, h: 4 }],
    { name: 'Alex Morgan' }, new Date(2027, 0, 16, 10, 30), 'append');
  assert.equal(rec.format, 'dotted-line-record');
  assert.equal(rec.marks[3].page, 7);
  assert.deepEqual(DL.describeMarks([{ kind: 'initials', page: 0 }, { kind: 'initials', page: 1 }, { kind: 'initials', page: 2 }, { kind: 'signature', page: 6 }]),
    ['Initials on pages 1 to 3', 'Signature on page 7']);
  assert.equal(DL.rangeText([1, 2, 4, 5, 6, 9]), '1, 2, 4 to 6, 9');
  const lines = DL.recordPageLines(rec).map(l => l.text).filter(Boolean);
  assert.ok(lines.includes('abababababababababababababababab'));
  assert.ok(lines.includes('Added to the end of the original file, which is kept byte for byte.'));
  assert.ok(lines.some(t => /not a certificate-based digital signature/.test(t)));
});

test('the copy check: word changes with context, regions and verdicts', () => {
  const words = s => s.split(' ').map((t, i) => ({ t, x: i * 20, y: 100, w: 18, h: 10 }));
  const ops = DL.diffWords(words('The rent is £725 per calendar month'), words('The rent is £775 per calendar month'));
  const ch = DL.groupChanges(ops);
  assert.equal(ch.length, 1);
  assert.deepEqual([ch[0].type, ch[0].before, ch[0].after, ch[0].lead, ch[0].tail], ['changed', '£725', '£775', 'The rent is', 'per calendar month']);
  const added = DL.groupChanges(DL.diffWords(words('Date:'), words('Date: 16/01/2027')));
  assert.equal(added[0].type, 'added');
  assert.equal(DL.groupChanges(DL.diffWords(words('a b c'), words('a b c'))).length, 0);
  const w = 60, h = 40, a = new Uint8ClampedArray(w * h * 4).fill(255), b = a.slice();
  for (let y = 10; y < 14; y++) for (let x = 5; x < 25; x++) { b[(y * w + x) * 4] = 0; }
  for (let y = 30; y < 33; y++) for (let x = 40; x < 50; x++) { b[(y * w + x) * 4 + 2] = 0; }
  const d = DL.diffMask(a, b, w, h);
  assert.equal(d.changed, 80 + 30);
  const regions = DL.changeRegions(d.mask, w, h, 4, 4);
  assert.equal(regions.length, 2);
  const spot = { x: 0, y: 5, w: 30, h: 12 };
  assert.equal(DL.inSpots({ x: 5, y: 10, w: 20, h: 4 }, [spot]), true);
  assert.equal(DL.inSpots({ x: 0, y: 0, w: 400, h: 200 }, [spot]), false, 'a big change merely covering a place is not "in" it');
  const v1 = DL.checkVerdict({ pagesA: 1, pagesB: 1, pages: [{ index: 0, textChanges: ch, regions: [], spots: [] }] });
  assert.equal(v1.level, 'alert');
  assert.match(v1.headline, /Page 1 says .£775. where your original said .£725./);
  const v2 = DL.checkVerdict({ pagesA: 1, pagesB: 1, pages: [{ index: 0, textChanges: [], regions: [{ x: 5, y: 10, w: 20, h: 4 }], spots: [spot] }] });
  assert.equal(v2.level, 'ok'); assert.equal(v2.filled, 1);
  const v3 = DL.checkVerdict({ pagesA: 1, pagesB: 1, pages: [{ index: 0, textChanges: [], regions: [{ x: 300, y: 300, w: 20, h: 20 }], spots: [spot] }] });
  assert.equal(v3.level, 'look'); assert.match(v3.headline, /page 1/);
  const v4 = DL.checkVerdict({ pagesA: 2, pagesB: 3, pages: [], prefix: { updates: 1 } });
  assert.equal(v4.level, 'alert');
  assert.ok(v4.points.some(p => /byte for byte/.test(p)));
});

test('output names are safe on every system', () => {
  const when = new Date(2026, 11, 13);
  assert.equal(DL.outputName('tenancy-agreement.pdf', '{name}-signed', when), 'tenancy-agreement-signed.pdf');
  assert.equal(DL.outputName('Q3 $$ report.PDF', '{name} signed {date}', when), 'Q3 $$ report signed 2026-12-13.pdf');
  assert.equal(DL.outputName('a/b:c*?.pdf', 'Signed {name}', when), 'Signed a-b-c-.pdf');
  assert.equal(DL.outputName('', '', when), 'document-signed.pdf');
  assert.equal(DL.humanBytes(900), '900 bytes');
  assert.equal(DL.humanBytes(7728), '7.5 KB');
  assert.equal(DL.humanBytes(3 * 1048576), '3 MB');
});

test('saved forms: recognised by wording, drawn lines or file name, and placed again', async () => {
  assert.equal(DL.nameStem('Timesheet-week-49 (2).pdf'), 'timesheet week #');
  assert.equal(DL.nameStem('timesheet-week-50.pdf'), 'timesheet week #');
  const kit = DL.validateKit(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'samples', 'sample-kit.json'), 'utf8'))).kit;
  const tpl = kit.templates[0];
  assert.equal(tpl.label, 'Larchfield RFC kit form');
  const scanPage = { W: 595.28, H: 841.89, items: [], lines: [{ y: 221.4 }, { y: 265 }, { y: 320 }, { y: 322 }, { y: 406 }, { y: 408 }] };
  const hit = DL.bestTemplate(DL.formFingerprint([scanPage], 'renamed.pdf'), kit.templates);
  assert.ok(hit && hit.score >= 0.6, 'the same drawn lines are enough');
  assert.match(hit.why, /drawn lines/);
  assert.equal(DL.bestTemplate(DL.formFingerprint([{ W: 612, H: 792, items: [], lines: scanPage.lines }], 'kit-loan-form-scan.pdf'), kit.templates), null, 'a different page size never matches');
  assert.equal(DL.bestTemplate(DL.formFingerprint([{ W: 595.28, H: 841.89, items: [], lines: [] }], 'other.pdf'), kit.templates), null);
  const marks = DL.applyTemplate(tpl, [scanPage]);
  assert.deepEqual(marks.map(m => m.kind), ['name', 'signature', 'date']);
  assert.ok(marks.every(m => m.template === 't-kit-form'));
  // A typed form is recognised from its words even under another name.
  const pages = await readPdf(sample('tenancy-agreement.pdf'));
  const mine = DL.makeTemplate(pages, 'tenancy-agreement.pdf', [{ kind: 'initials', page: 6, x: 590, y: 830, w: 46, h: 19 }], 'Tenant', 'My tenancy', new Date(2026, 11, 13));
  assert.equal(mine.created, '2026-12-13');
  const again = DL.matchTemplate(DL.formFingerprint(pages, 'Flat 2 lease (final).pdf'), mine);
  assert.ok(again.score > 0.9, again.why);
  const placed = DL.applyTemplate(mine, pages)[0];
  assert.ok(placed.x + placed.w <= pages[6].W && placed.y + placed.h <= pages[6].H, 'kept inside the page');
  assert.equal(DL.matchTemplate(DL.formFingerprint(pages.slice(0, 3), 'x.pdf'), mine).score, 0, 'too few pages');
  const round = DL.validateKit(Object.assign({}, kit, { templates: [mine, { fp: {} }, 'junk'] }));
  assert.equal(round.kit.templates.length, 1);
  assert.ok(round.problems.some(p => /saved form in the kit could not be read/.test(p)));
});

test('a saved session reopens with its documents, marks and kit', () => {
  const bytes = sample('tenancy-agreement.pdf');
  const kit = DL.validateKit(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'samples', 'sample-kit.json'), 'utf8'))).kit;
  const proj = DL.makeProject([{ name: 'tenancy-agreement.pdf', bytes, role: 'Tenant', marks: [{ id: 'x', kind: 'signature', page: 6, x: 120, y: 150, w: 150, h: 36, spot: 's' }] }], kit, { saveMode: 'append' }, new Date(2027, 0, 2));
  const back = DL.readProject(JSON.parse(JSON.stringify(proj)));
  assert.deepEqual(back.problems, []);
  assert.equal(back.docs.length, 1);
  assert.deepEqual(back.docs[0].bytes, bytes);
  assert.deepEqual(back.docs[0].marks, [{ kind: 'signature', page: 6, x: 120, y: 150, w: 150, h: 36 }]);
  assert.equal(back.kit.name, 'Alex Morgan');
  assert.equal(back.settings.saveMode, 'append');
  const broken = DL.readProject({ format: 'dotted-line-project', docs: [{ name: 'a.pdf', pdf: 'aGVsbG8=' }, proj.docs[0]] });
  assert.equal(broken.docs.length, 1);
  assert.match(broken.problems[0], /Document 1 in the session is not a readable PDF/);
  assert.match(DL.readProject({ format: 'dotted-line-kit' }).problems[0], /not a saved Dotted line session/);
});

test('form layouts: labels under lines, an X to sign by, written dates, tick boxes and witnesses', async () => {
  const pages = await readPdf(sample('membership-form.pdf'));
  const spots = DL.findSpots(pages[0], 0);
  assert.deepEqual(spots.map(s => s.kind + '/' + s.role), ['name/null', 'tick/null', 'tick/null', 'signature/Member', 'date/null', 'signature/Witness', 'name/Witness']);
  assert.match(spots[3].why, /an .X. before a blank line and the words .Member's signature. under it/);
  assert.match(spots[4].why, /the words .Date. under a blank line/);
  assert.match(spots[1].why, /a tick box: .I agree to follow the club's code of conduct/);
  assert.equal(DL.guessRole([], 'Alex Morgan', DL.rolesIn(spots)), 'Member', 'a witness is not the main signer');
  const marks = DL.marksForSpots(spots, 'Member', {});
  assert.deepEqual(marks.map(m => m.kind), ['name', 'signature', 'date'], 'tick boxes are never ticked for you');
  assert.deepEqual(DL.progress(spots, marks, 'Member'), { needed: 3, done: 3, left: 0, pagesLeft: [] });
  for (const label of ['Date of birth', 'Start date', 'Expiry date', 'Date of arrival', 'Emergency contact name', 'Company name', 'Name of club']) {
    assert.equal(DL.kindOfLabel(label), null, label);
  }
  assert.equal(DL.kindOfLabel('Date signed'), 'date', 'the earliest keyword wins');
  assert.equal(DL.kindOfLabel('Date of signing'), 'date');
  assert.equal(DL.kindOfLabel('Name of signatory'), 'name');
  assert.equal(DL.kindOfLabel('Signature and date'), 'signature');
  // A form's tick box field is offered, never ticked.
  const box = DL.findSpots({ W: 595, H: 842, items: [], lines: [], fields: [{ type: 'Btn', checkBox: true, name: 'agree_terms', box: { x: 50, y: 60, w: 10, h: 10 } }] }, 0);
  assert.deepEqual([box[0].kind, box[0].confidence], ['tick', 'possible']);
  // A drawn line with its label printed underneath.
  const drawn = DL.findSpots({ W: 595, H: 842, hasText: true, fields: [], lines: [{ x1: 60, x2: 260, y: 400 }],
    items: [{ str: 'Signature of Applicant', x: 62, base: 412, size: 9, w: 95 }] }, 0);
  assert.equal(drawn.length, 1);
  assert.equal(drawn[0].kind, 'signature');
  assert.equal(drawn[0].role, 'Applicant');
  assert.match(drawn[0].why, /under a line drawn on the page/);
});

test('pages are paired by their wording when one was added or taken out', () => {
  const A = [['rent', 'tenancy', 'landlord'], ['deposit', 'bills', 'repairs'], ['access', 'notices'], ['signatures', 'tenant']];
  const B = [A[0], ['a', 'page', 'nobody', 'agreed', 'to'], A[1], A[2], A[3]];
  assert.deepEqual(DL.alignPages(A, B).map(p => [p.a, p.b]), [[0, 0], [null, 1], [1, 2], [2, 3], [3, 4]]);
  assert.deepEqual(DL.alignPages(B, A).map(p => [p.a, p.b]), [[0, 0], [1, null], [2, 1], [3, 2], [4, 3]]);
  assert.deepEqual(DL.alignPages([[], []], [[], []]).map(p => [p.a, p.b]), [[0, 0], [1, 1]], 'scans pair by position');
  assert.deepEqual(DL.pageWords([{ str: 'The Rent is £725' }, { str: 'the rent' }]), ['the', 'rent', 'is', '£725']);
  const v = DL.checkVerdict({ pagesA: 4, pagesB: 5, pages: [], extraPages: [1] });
  assert.equal(v.level, 'alert');
  assert.equal(v.headline, 'Page 2 of the copy is not in your original.');
});

/** A made-up page: rows of word-like bars, as greyscale. */
function fakePage(w, h, skip) {
  const g = new Uint8Array(w * h).fill(250);
  let k = 0;
  for (let y = 40; y < h - 60; y += 16) {
    for (let x = 30; x < w - 40; x += 34) {
      k++;
      if (skip && skip(k)) continue;
      for (let yy = y; yy < y + 5; yy++) for (let xx = x; xx < x + 22 + (k % 3) * 3; xx++) g[yy * w + xx] = 20;
    }
  }
  return g;
}

/** Print and scan it: turn, shrink, shift; optionally sign it. */
function fakeScan(src, w, h, angle, scale, dx, dy, sign) {
  const out = new Uint8Array(w * h).fill(245), a = angle * Math.PI / 180, cx = w / 2, cy = h / 2;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    // Undo the turn, then the shrink and shift, to find the source pixel.
    const ux = (x - cx) * Math.cos(-a) - (y - cy) * Math.sin(-a) + cx, uy = (x - cx) * Math.sin(-a) + (y - cy) * Math.cos(-a) + cy;
    const sx = Math.round((ux - dx) / scale), sy = Math.round((uy - dy) / scale);
    if (sx >= 0 && sy >= 0 && sx < w && sy < h) out[y * w + x] = src[sy * w + sx];
  }
  if (sign) for (let x = 60; x < 140; x++) { const y = Math.round(h - 40 + Math.sin(x / 6) * 8); for (let t = 0; t < 3; t++) out[(y + t) * w + x] = 30; }
  return out;
}

test('a printed and scanned copy is lined up with the original and compared ink for ink', () => {
  const w = 320, h = 440;
  const original = fakePage(w, h);
  const changed = fakePage(w, h, k => k === 23);           // one word gone in the copy
  const scan = fakeScan(changed, w, h, 1.2, 0.95, 9, -4, true);
  const A = DL.inkMask(original, w, h), B = DL.inkMask(scan, w, h);
  assert.ok(Math.abs(DL.skewAngle(A, w, h)) <= 0.3, 'a straight page is (near enough) level');
  assert.ok(Math.abs(Math.abs(DL.skewAngle(B, w, h)) - 1.2) <= 0.3, 'the turn of the scan is found');
  const t = DL.alignScan(A, w, h, B, w, h);
  assert.ok(Math.abs(t.scale - 1 / 0.95) < 0.03, 'and its size');
  assert.ok(t.overlap > 0.8, 'most of the original ink lands on ink');
  const d = DL.scanDifferences(A, w, h, B, w, h, t);
  assert.ok(d.added.length >= 1, 'the signature shows as added');
  assert.ok(d.added.some(r => r.y > h - 70), 'at the foot of the page');
  assert.equal(d.missing.length, 1, 'exactly the one missing word');
  const clean = DL.scanDifferences(A, w, h, DL.inkMask(fakeScan(original, w, h, -0.8, 1.02, -5, 6, false), w, h), w, h,
    DL.alignScan(A, w, h, DL.inkMask(fakeScan(original, w, h, -0.8, 1.02, -5, 6, false), w, h), w, h));
  assert.deepEqual([clean.added.length, clean.missing.length], [0, 0], 'an unchanged scan shows no differences');
});

test('on a scanned copy, ink added outside the places is a warning, not a footnote', () => {
  const spot = { x: 0, y: 5, w: 30, h: 12 };
  const v = DL.checkVerdict({ pagesA: 1, pagesB: 1, pages: [{ index: 0, scan: { turn: 1.5 }, textChanges: [], regions: [{ x: 300, y: 300, w: 20, h: 10 }, { x: 5, y: 10, w: 20, h: 4 }], spots: [spot] }] });
  assert.equal(v.level, 'alert');
  assert.equal(v.filled, 1);
  assert.match(v.headline, /Something was added outside the signing places on page 1 of the scanned copy/);
  const m = DL.checkVerdict({ pagesA: 1, pagesB: 1, pages: [{ index: 0, scan: {}, textChanges: [], regions: [], missing: [{ x: 1, y: 1, w: 5, h: 5 }], spots: [] }] });
  assert.match(m.headline, /Part of your original is missing from page 1/);
});

test('several people: a witness signs with their own signature, and the record names them', async () => {
  const kit = DL.validateKit(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'samples', 'sample-kit.json'), 'utf8'))).kit;
  assert.equal(kit.others[0].name, 'Sam Patel');
  assert.equal(DL.personOf(kit, 'p-sam').name, 'Sam Patel');
  assert.equal(DL.personOf(kit, 'nobody'), kit, 'an unknown person falls back to you');
  const bytes = sample('membership-form.pdf');
  const pages = await readPdf(bytes);
  const spots = DL.findSpots(pages[0], 0);
  const marks = DL.marksForPeople(spots, 'Member', kit, { Witness: 'p-sam', Member: 'p-sam' });
  assert.deepEqual(marks.map(m => m.kind + '/' + (m.who || 'you')), ['name/you', 'signature/you', 'date/you', 'signature/p-sam', 'name/p-sam']);
  assert.deepEqual(DL.progress(spots, marks, ['Member', 'Witness']), { needed: 5, done: 5, left: 0, pagesLeft: [] });
  assert.equal(DL.markText(marks[4], kit), 'Sam Patel');
  const res = await DL.signPdf(PDFLib, bytes, { doc: { name: 'membership-form.pdf', sha256: DL.sha256(bytes), size: bytes.length, pageCount: 1 },
    geoms: pages.map(p => p.g), marks, kit, when: new Date(2027, 0, 16), settings: { recordPage: true } }, require('./helpers').helpers);
  const rec = DL.readRecord(res.bytes);
  assert.deepEqual(rec.alsoSignedBy, ['Sam Patel']);
  assert.deepEqual(rec.marks.filter(m => m.by).map(m => m.kind), ['signature', 'name']);
  const text = (await readPdf(res.bytes))[0].items.map(i => i.str).join(' ');
  assert.match(text, /Sam Patel/);
  assert.ok(DL.recordPageLines(rec).some(l => l.text === 'Alex Morgan, Sam Patel'));
  const odd = DL.validateKit({ others: [{ name: '' }, { id: 'a', name: 'Al' }, { id: 'a', name: 'Al two' }] });
  assert.deepEqual(odd.kit.others.map(o => o.id), ['a', 'a+']);
  assert.ok(odd.problems.some(p => /no name and was left out/.test(p)));
});

const word = (str, x, base, size = 10.5) => ({ str, x, base, size, w: DL.helveticaWidth(str, size) });

test('a date split by slashes gets day, month and year between them', () => {
  const page = { W: 595, H: 842, hasText: true, fields: [], lines: [],
    items: [word('Date:', 56, 300), word('___ / ___ / ______', 90, 300)] };
  const spots = DL.findSpots(page, 0);
  assert.equal(spots.length, 1);
  assert.equal(spots[0].kind, 'date');
  assert.equal(spots[0].parts.length, 3);
  const mark = DL.marksForSpots(spots, null, { name: 'Alex Morgan' })[0];
  const pieces = DL.datePieces(mark, { dateFormat: 'dd/mm/yyyy' }, new Date(2027, 2, 6));
  assert.deepEqual(pieces.map(p => p.text), ['06', '03', '2027']);
  // Each piece sits between the slashes, never over them.
  const slash1 = DL.charX(page.items[1], 4), slash2 = DL.charX(page.items[1], 10);
  assert.ok(pieces[0].x + DL.helveticaWidth('06', pieces[0].size) < slash1, 'day before the first slash');
  assert.ok(pieces[1].x > slash1 && pieces[1].x + DL.helveticaWidth('03', pieces[1].size) < slash2, 'month between the slashes');
  assert.ok(pieces[2].x > slash2, 'year after the second slash');
});

test('a signing table: a row for each person under Name, Signature and Date columns', () => {
  const page = { W: 595, H: 842, hasText: true, fields: [], lines: [], items: [
    word('6. Signed on behalf of the society', 56, 380, 13),
    word('Role', 60, 420, 10), word('Name', 200, 420, 10), word('Signature', 330, 420, 10), word('Date', 470, 420, 10),
    word('Society president', 60, 455, 10), word('Welfare officer', 60, 490, 10)] };
  const spots = DL.findSpots(page, 0);
  const got = spots.map(s => s.role + ':' + s.kind).sort();
  assert.deepEqual(got, ['Society president:date', 'Society president:name', 'Society president:signature',
    'Welfare officer:date', 'Welfare officer:name', 'Welfare officer:signature']);
  const sig = spots.find(s => s.kind === 'signature' && s.role === 'Society president');
  assert.ok(sig.x >= 320 && sig.x + sig.w <= 466, 'the signature stays in its column');
  assert.ok(sig.y + sig.h <= 462 && sig.y >= 420, 'and in its row, resting on the line of its label');
  assert.match(sig.why, /column of a table, in the row for .Society president./);
});

test('places already written in are left alone; the labels and blanks do not count', () => {
  const blank = [word('Print name:', 56, 300), word('______________________', 120, 300)];
  const page = (items) => ({ W: 595, H: 842, hasText: true, fields: [], lines: [], items });
  const empty = DL.findSpots(page(blank), 0);
  assert.equal(empty[0].prefilled, undefined);
  const typed = DL.findSpots(page(blank.concat([word('Priya Shah', 130, 298, 11)])), 0);
  assert.equal(typed[0].prefilled, 'text');
  assert.deepEqual(DL.marksForSpots(typed, null, { name: 'Alex Morgan' }), [], 'nothing is placed over it');
  assert.equal(DL.progress(typed, [], null).needed, 0);
  // A place someone chose to leave empty is skipped too.
  const left = DL.findSpots(page(blank), 0); left[0].skip = true;
  assert.deepEqual(DL.marksForSpots(left, null, { name: 'Alex Morgan' }), []);
});

test('ink in a place: the blank line and printed words are ignored, a signature is not', () => {
  const scale = 2, w = 420, h = 120, spot = { x: 10, y: 10, w: 180, h: 40 };
  const grey = new Uint8Array(w * h).fill(255);
  const paint = (x0, y0, x1, y1, every) => { for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) if ((x + y) % every === 0) grey[y * w + x] = 20; };
  // A blank line about 4 points above the place's bottom, as on a scan.
  paint(20, 90, 380, 93, 1);
  assert.equal(DL.inkInSpot(grey, w, h, scale, spot), 0);
  // A printed word inside the strip is judged from the text layer, not counted as ink.
  paint(40, 70, 120, 84, 2);
  const label = { str: 'Signed', x: 20, base: 42, size: 9, w: 40 };
  assert.ok(DL.inkInSpot(grey, w, h, scale, spot) > 0.012);
  assert.ok(DL.inkInSpot(grey, w, h, scale, spot, [label]) < 0.002);
  // Ink outside any word: a signature.
  paint(200, 64, 330, 86, 3);
  assert.ok(DL.inkInSpot(grey, w, h, scale, spot, [label]) > 0.012);
});

test('a record keeps the signings before it, and everyone who signed', () => {
  const doc = { name: 'volunteer-agreement.pdf', sha256: 'a'.repeat(64), pageCount: 2, size: 1000 };
  const first = DL.buildRecord(doc, [DL.newMark('signature', 1, { x: 60, y: 100, w: 150, h: 40 })], { name: 'Priya Shah' }, new Date(2027, 0, 5), 'append');
  const second = DL.buildRecord(doc, [DL.newMark('signature', 1, { x: 330, y: 430, w: 130, h: 30 })], { name: 'Jo Okafor', others: [] }, new Date(2027, 0, 9), 'append', first);
  assert.equal(second.previous.signer, 'Priya Shah');
  assert.deepEqual(DL.recordChain(second).map(r => r.signer), ['Jo Okafor', 'Priya Shah']);
  assert.deepEqual(DL.signersOf(second), ['Priya Shah', 'Jo Okafor']);
  let deep = first;
  for (let i = 0; i < 9; i++) deep = DL.buildRecord(doc, [], { name: 'Signer ' + i }, new Date(2027, 0, 10 + i), 'append', deep);
  assert.equal(DL.recordChain(deep).length, 7, 'the chain kept in a file stays short: this signing and six before it');
});

test('tables headed Position, dates printed in a cell, and boxes kept on the page', () => {
  const page = { W: 595, H: 842, hasText: true, fields: [], lines: [{ x1: 56, x2: 560, y: 330 }, { x1: 56, x2: 560, y: 362 }], items: [
    word('Position', 60, 350, 10), word('Name', 190, 350, 10), word('Signature', 310, 350, 10), word('Date signed', 470, 350, 10),
    word('Treasurer', 60, 385, 10), word('__/__/____', 470, 385, 10)] };
  const spots = DL.findSpots(page, 0);
  assert.deepEqual(spots.map(s => s.role + ':' + s.kind).sort(), ['Treasurer:date', 'Treasurer:name', 'Treasurer:signature']);
  const date = spots.find(s => s.kind === 'date');
  assert.equal(date.parts.length, 3, 'the date goes between the slashes printed in its cell');
  assert.ok(date.x + date.w <= 595 - 24 + 0.01, 'and stays on the page');
  const sig = spots.find(s => s.kind === 'signature');
  assert.ok(sig.x + sig.w <= 470, 'the signature stays out of the date column');
  assert.ok(!spots.some(s => s.source === 'line+text'), 'the ruled lines of the table are not places of their own');
});

test('a form box someone has typed into is already filled; names and sessions keep what you chose', () => {
  const page = { W: 595, H: 842, hasText: false, items: [], lines: [], fields: [
    { type: 'Tx', name: 'society_position', box: { x: 100, y: 100, w: 150, h: 18 }, filled: true },
    { type: 'Tx', name: 'sponsor_position', box: { x: 300, y: 100, w: 150, h: 18 }, filled: false }] };
  const spots = DL.findSpots(page, 0);
  assert.deepEqual(spots.map(s => s.role + ':' + (s.prefilled || 'empty')), ['Society:text', 'Sponsor:empty']);
  assert.equal(DL.outputName('lease-signed.pdf'), 'lease-signed.pdf', 'a countersigned copy does not become -signed-signed');
  assert.equal(DL.outputName('lease.pdf'), 'lease-signed.pdf');
  const doc = { name: 'lease.pdf', bytes: sample('tenancy-agreement.pdf'), role: 'Tenant', marks: [], spots: [{ id: 'p6s3', skip: true }, { id: 'p6s4' }] };
  const back = DL.readProject(JSON.parse(JSON.stringify(DL.makeProject([doc], null, null, new Date(2027, 0, 1)))));
  assert.deepEqual(back.docs[0].skipped, ['p6s3']);
});
