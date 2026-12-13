// End-to-end tests of writing signed PDFs: appended updates, rewrites,
// forms, existing digital signatures, rotated pages, pictures of locked
// files, and checks that the built app matches its sources.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');
const { ROOT, DL, PDFLib, sample, readPdf, helpers, png } = require('./helpers');

const KIT = DL.validateKit(JSON.parse(fs.readFileSync(path.join(ROOT, 'samples', 'sample-kit.json'), 'utf8'))).kit;
const WHEN = new Date(2027, 0, 16, 10, 30);
const has = cmd => spawnSync('which', [cmd]).status === 0;

async function plan(file, role, settings, bytes) {
  bytes = bytes || sample(file);
  const pages = await readPdf(bytes);
  const signed = DL.signedFieldNames(bytes);
  pages.forEach(p => p.fields.forEach(f => { f.signed = signed.includes(f.name); }));
  const spots = pages.flatMap((p, i) => DL.findSpots(p, i));
  return {
    bytes, pages, spots,
    plan: { doc: { name: file, sha256: DL.sha256(bytes), size: bytes.length, pageCount: pages.length },
      geoms: pages.map(p => p.g), marks: DL.marksForSpots(spots, role, KIT), kit: KIT, when: WHEN, settings: settings || {} }
  };
}

/** Every entry of the last cross-reference table must point at its object. */
function checkLastXref(bytes) {
  const s = DL.latin1(bytes);
  const at = parseInt(/startxref\s+(\d+)\s+%%EOF\s*$/.exec(s)[1], 10);
  const table = s.slice(at, s.indexOf('trailer', at)).split('\n').slice(1);
  let num = null, n = 0;
  for (const line of table) {
    const p = line.trim().split(/\s+/);
    if (p.length === 2) { num = +p[0]; continue; }
    if (p.length === 3 && p[2] === 'n') {
      assert.ok(s.startsWith(num + ' ' + (+p[1]) + ' obj', +p[0]), 'object ' + num + ' is where the index says');
      assert.equal(line.length + 1, 20, 'each entry is 20 bytes');
      num++; n++;
    }
  }
  return n;
}

function qpdfOk(file) {
  if (!has('qpdf')) return;
  const r = spawnSync('qpdf', ['--check', file]);
  assert.equal(r.status, 0, r.stdout.toString() + r.stderr.toString());
  assert.doesNotMatch(r.stdout.toString() + r.stderr.toString(), /WARNING/);
}

/** Render one page at 72 dpi with poppler and count ink-blue pixels inside a box (in points). */
function bluePixels(file, page, box) {
  const out = path.join(os.tmpdir(), 'dl-ppm-' + process.pid);
  execFileSync('pdftoppm', ['-cropbox', '-r', '72', '-f', String(page), '-l', String(page), '-singlefile', file, out], { stdio: 'pipe' });
  const buf = fs.readFileSync(out + '.ppm');
  fs.unlinkSync(out + '.ppm');
  const head = buf.toString('latin1', 0, 40).split(/\s+/);
  const w = +head[1], h = +head[2], start = buf.indexOf('255\n', 0, 'latin1') + 4;
  let n = 0;
  for (let y = Math.max(0, Math.floor(box.y)); y < Math.min(h, box.y + box.h); y++) {
    for (let x = Math.max(0, Math.floor(box.x)); x < Math.min(w, box.x + box.w); x++) {
      const o = start + (y * w + x) * 3;
      if (buf[o + 2] > buf[o] + 40 && buf[o + 2] > 80) n++;
    }
  }
  return n;
}

function tmpWrite(name, bytes) {
  const f = path.join(os.tmpdir(), 'dl-' + process.pid + '-' + name);
  fs.writeFileSync(f, bytes);
  return f;
}

test('the tenancy agreement signs as an appended update that keeps the original', async () => {
  const { bytes, plan: p } = await plan('tenancy-agreement.pdf', 'Tenant');
  const res = await DL.signPdf(PDFLib, bytes, p, helpers);
  assert.equal(res.saveMode, 'append');
  assert.ok(DL.startsWithBytes(res.bytes, bytes), 'the original is a prefix of the signed copy');
  assert.ok(checkLastXref(res.bytes) >= p.marks.length / 4);
  assert.deepEqual(res.notes, []);
  assert.ok(res.bytes.length - bytes.length < 60000, 'a drawn signature and initials stay small');
  const back = await PDFLib.PDFDocument.load(res.bytes);
  assert.equal(back.getPageCount(), 7);
  const rec = DL.readRecord(res.bytes);
  assert.equal(rec.signer, 'Alex Morgan');
  assert.equal(rec.document.sha256, DL.sha256(bytes));
  assert.equal(rec.marks.length, 10);
  assert.deepEqual(DL.earlierRevision(res.bytes, 1), bytes);
  assert.equal(DL.inspectPdfBytes(res.bytes).revisions, 2);
  const file = tmpWrite('tenancy.pdf', res.bytes);
  qpdfOk(file);
  if (has('pdftoppm')) {
    for (const m of p.marks.filter(x => x.page === 4 || x.page === 6)) {
      assert.ok(bluePixels(file, m.page + 1, m) > 3, `ink inside the ${m.kind} on page ${m.page + 1}`);
    }
    // Nothing blue where nothing was placed.
    assert.equal(bluePixels(file, 1, { x: 56, y: 60, w: 480, h: 300 }), 0);
  }
  fs.unlinkSync(file);
});

test('rewrite mode makes a clean new file with the record and a record page', async () => {
  const { bytes, plan: p } = await plan('tenancy-agreement.pdf', 'Tenant', { saveMode: 'rewrite', recordPage: true });
  const res = await DL.signPdf(PDFLib, bytes, p, helpers);
  assert.equal(res.saveMode, 'rewrite');
  assert.equal(DL.startsWithBytes(res.bytes, bytes), false);
  const back = await PDFLib.PDFDocument.load(res.bytes);
  assert.equal(back.getPageCount(), 8, 'seven pages and the record page');
  const text = (await readPdf(res.bytes))[7].items.map(i => i.str).join(' ');
  assert.match(text, /Signing record/);
  assert.match(text, /not a certificate-based digital signature/);
  assert.equal(DL.readRecord(res.bytes).saveMode, 'rewrite');
  qpdfOk(tmpWrite('rewrite.pdf', res.bytes));
});

test('form fields are flattened under the marks; the original stays intact', async () => {
  const { bytes, plan: p } = await plan('sponsorship-agreement.pdf', 'Society');
  assert.deepEqual(p.marks.map(m => m.kind).sort(), ['date', 'name', 'signature', 'text']);
  const res = await DL.signPdf(PDFLib, bytes, p, helpers);
  // The society's four boxes are fixed in place; the sponsor's four stay empty and working for them.
  assert.equal(res.flatten.flattened, 4);
  assert.equal(res.flatten.kept, 4);
  assert.ok(DL.startsWithBytes(res.bytes, bytes));
  const back = await PDFLib.PDFDocument.load(res.bytes);
  assert.deepEqual(back.getForm().getFields().map(f => f.getName()).sort(), ['sponsor_date', 'sponsor_name', 'sponsor_position', 'sponsor_signature']);
  const again = (await readPdf(res.bytes)).flatMap((pg, i) => DL.findSpots(pg, i));
  assert.deepEqual(again.filter(s => !s.prefilled).map(s => s.role + ':' + s.kind).sort(), ['Sponsor:date', 'Sponsor:name', 'Sponsor:signature', 'Sponsor:text']);
  const file = tmpWrite('sponsor.pdf', res.bytes);
  qpdfOk(file);
  const text = (await readPdf(res.bytes))[2].items.map(i => i.str).join(' ');
  assert.match(text, /Alex Morgan/);
  assert.match(text, /Treasurer/);
  assert.match(text, /16\/01\/2027/);
  if (has('pdftoppm')) {
    const sig = p.marks.find(m => m.kind === 'signature');
    assert.ok(bluePixels(file, 3, sig) > 10, 'the signature shows over the field background');
  }
  fs.unlinkSync(file);
});

test('a form with a digital signature keeps it: no flattening, bytes untouched', async () => {
  const { bytes, plan: p } = await plan('offer-acceptance.pdf', 'Applicant', { flattenForms: true });
  const res = await DL.signPdf(PDFLib, bytes, p, helpers);
  assert.equal(res.flatten, null);
  assert.match(res.notes[0], /would remove the existing digital signature/);
  assert.ok(DL.startsWithBytes(res.bytes, bytes), 'the signed byte range is unchanged');
  const before = DL.inspectPdfBytes(bytes).signatures[0], after = DL.inspectPdfBytes(res.bytes).signatures[0];
  assert.equal(after.name, before.name);
  assert.equal(after.coversWholeFile, false, 'the old signature now covers an earlier revision only');
  qpdfOk(tmpWrite('offer.pdf', res.bytes));
});

test('an original with a cross-reference stream gets a matching update', async () => {
  const doc = await PDFLib.PDFDocument.load(sample('tenancy-agreement.pdf'));
  const streamy = await doc.save({ useObjectStreams: true });
  assert.equal(DL.inspectPdfBytes(streamy).xrefKind, 'stream');
  const { plan: p } = await plan('streamy.pdf', 'Tenant', {}, streamy);
  const res = await DL.signPdf(PDFLib, streamy, p, helpers);
  assert.equal(res.saveMode, 'append');
  assert.ok(DL.startsWithBytes(res.bytes, streamy));
  assert.equal(DL.inspectPdfBytes(res.bytes).xrefKind, 'stream');
  const pages = await readPdf(res.bytes);
  assert.ok(pages[6].items.some(i => i.str === 'Alex Morgan'));
  qpdfOk(tmpWrite('streamy.pdf', res.bytes));
});

test('names Helvetica cannot show are drawn as pictures, with a note', async () => {
  const { bytes, plan: p } = await plan('tenancy-agreement.pdf', 'Tenant');
  p.kit = Object.assign({}, KIT, { name: 'Jiří Dvořák' });
  const calls = [];
  const res = await DL.signPdf(PDFLib, bytes, p, { imageFor: async (m, art) => { calls.push(art); return png(80, 16); } });
  assert.ok(calls.some(a => a.type === 'text' && a.text === 'Jiří Dvořák'));
  assert.ok(res.notes.some(n => /letters the standard PDF font lacks/.test(n)));
  qpdfOk(tmpWrite('czech.pdf', res.bytes));
});

test('typed and photo signatures are embedded as pictures once per document', async () => {
  const { bytes, plan: p } = await plan('tenancy-agreement.pdf', 'Tenant');
  p.kit = Object.assign({}, KIT, { signature: { type: 'typed', text: 'Alex Morgan', font: 'flowing' }, initialsMark: { type: 'image', png: 'data:image/png;base64,' + DL.toBase64(png(30, 12)), w: 30, h: 12 } });
  let n = 0;
  const res = await DL.signPdf(PDFLib, bytes, p, { imageFor: async () => { n++; return png(90, 30); } });
  assert.equal(n, 2, 'one picture for the signature, one for the initials, reused on every page');
  assert.equal((await PDFLib.PDFDocument.load(res.bytes)).getPageCount(), 7);
});

test('locked files: refused for editing, signed from pictures instead', async () => {
  const locked = sample('locked-agreement.pdf');
  await assert.rejects(DL.signPdf(PDFLib, locked, { geoms: [], marks: [], kit: KIT, when: WHEN, doc: {} }, helpers), /encrypted/);
  const jpeg = sample('signature-photo.jpg');
  const res = await DL.signFromPictures(PDFLib, [{ jpeg, W: 595.28, H: 841.89 }], {
    doc: { name: 'locked-agreement.pdf', sha256: DL.sha256(locked), size: locked.length, pageCount: 1 },
    marks: [DL.newMark('signature', 0, { x: 160, y: 120, w: 150, h: 36 })], kit: KIT, when: WHEN, settings: { recordPage: true }
  }, helpers);
  assert.equal(res.saveMode, 'picture');
  const back = await PDFLib.PDFDocument.load(res.bytes);
  assert.equal(back.getPageCount(), 2);
  const size = back.getPage(0).getSize();
  assert.ok(Math.abs(size.width - 595.28) < 0.01 && Math.abs(size.height - 841.89) < 0.01);
  assert.equal(DL.readRecord(res.bytes).saveMode, 'picture');
  qpdfOk(tmpWrite('pictures.pdf', res.bytes));
});

test('a damaged download is repaired, then signed as a rewrite with a note', async () => {
  const fixed = DL.repairPdf(sample('damaged-letter.pdf')).bytes;
  const { plan: p } = await plan('damaged-letter.pdf', null, {}, fixed);
  assert.deepEqual(p.marks.map(m => m.kind).sort(), ['date', 'signature']);
  const res = await DL.signPdf(PDFLib, fixed, p, helpers);
  assert.equal(res.saveMode, 'append', 'the rebuilt file has a sound index of its own');
  qpdfOk(tmpWrite('damaged.pdf', res.bytes));
  // A file whose index points to the wrong place falls back to a rewrite.
  const text = DL.latin1(fixed), at = text.lastIndexOf('startxref') + 10;
  const broken = fixed.slice();
  broken[at] = broken[at] === 49 ? 50 : 49;
  const res2 = await DL.signPdf(PDFLib, broken, p, helpers);
  assert.equal(res2.saveMode, 'rewrite');
  assert.match(res2.notes[0], /index is damaged/);
});

test('the built app is up to date and makes no outside requests', () => {
  const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
  const model = fs.readFileSync(path.join(ROOT, 'src', 'model.js'), 'utf8');
  const a = html.indexOf('/* MODEL START */'), b = html.indexOf('/* MODEL END */');
  assert.ok(a > 0 && b > a, 'the model block is marked');
  assert.equal(html.slice(a, b + '/* MODEL END */'.length), model.slice(model.indexOf('/* MODEL START */'), model.indexOf('/* MODEL END */') + 15));
  assert.ok(html.includes(fs.readFileSync(path.join(ROOT, 'src', 'ui.js'), 'utf8').slice(0, 2000)));
  assert.doesNotMatch(html, /<script[^>]+src=|<link[^>]+href=|@import|url\(\s*['"]?https?:/i);
  assert.doesNotMatch(html, /sourceMappingURL/);
  for (const lib of ['lib-pdfjs', 'lib-pdfjs-worker', 'lib-pdf-lib']) assert.ok(html.includes('id="' + lib + '"'));
  assert.ok(html.length < 8 * 1024 * 1024, 'small enough for the portfolio site');
});

test('no em dash anywhere in the branch', () => {
  const dash = String.fromCharCode(0x2014), bad = [];
  (function walk(dir) {
    for (const name of fs.readdirSync(dir)) {
      if (name === '.git' || name === 'node_modules') continue;
      const p = path.join(dir, name), st = fs.statSync(p);
      if (st.isDirectory()) walk(p);
      else if (/\.(js|py|md|html|css|json|txt|csv)$/.test(name) && fs.readFileSync(p, 'utf8').includes(dash)) bad.push(path.relative(ROOT, p));
    }
  })(ROOT);
  assert.deepEqual(bad, []);
});

test('signing a copy someone already signed here keeps their record inside yours', async () => {
  const first = await plan('tenancy-agreement.pdf', 'Tenant');
  const once = await DL.signPdf(PDFLib, first.bytes, first.plan, helpers);
  const again = await plan('tenancy-agreement-signed.pdf', 'Landlord', {}, once.bytes);
  const landlordKit = Object.assign({}, KIT, { name: 'Dana Whitcombe', initials: 'DW' });
  again.plan.kit = landlordKit;
  again.plan.marks = DL.marksForSpots(again.spots, 'Landlord', landlordKit);
  const twice = await DL.signPdf(PDFLib, once.bytes, again.plan, helpers);
  const rec = DL.readRecord(twice.bytes);
  assert.equal(rec.signer, 'Dana Whitcombe');
  assert.equal(rec.previous.signer, KIT.name);
  assert.deepEqual(DL.signersOf(rec), [KIT.name, 'Dana Whitcombe']);
  assert.ok(DL.startsWithBytes(twice.bytes, once.bytes), 'the first signed copy is kept byte for byte');
  assert.equal((DL.latin1(twice.bytes.subarray(first.bytes.length)).match(/%%EOF/g) || []).length, 2, 'two updates on top of the original');
});
