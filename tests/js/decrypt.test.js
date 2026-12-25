// Unlocking PDFs that are locked against changes, so their pages print sharp.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { context, ROOT } = require('./load-model');

const { M, PDFLib, bytes } = context();
const LOCKED = path.join(ROOT, 'tests', 'fixtures', 'locked');
const read = (name) => bytes(fs.readFileSync(path.join(LOCKED, name)));
const hex = (u8) => Array.from(u8, (b) => b.toString(16).padStart(2, '0')).join('');

test('md5 and rc4 give the published test values', () => {
  const enc = new TextEncoder();
  assert.equal(hex(M.md5(new Uint8Array(0))), 'd41d8cd98f00b204e9800998ecf8427e');
  assert.equal(hex(M.md5(enc.encode('The quick brown fox jumps over the lazy dog'))), '9e107d9d372bb6826bd81d3542a419d6');
  assert.equal(hex(M.md5(new Uint8Array(1000).fill(97))), 'cabe45dcc9ae5b66ba86600cca6b8ba8');
  assert.equal(hex(M.rc4(enc.encode('Key'), enc.encode('Plaintext'))), 'bbf316e8d940af0ad3');
});

test('AES matches the FIPS-197 examples for 128 and 256 bit keys, both ways', () => {
  const h = (s) => Uint8Array.from(s.match(/../g).map((x) => parseInt(x, 16)));
  const plain = h('00112233445566778899aabbccddeeff');
  const k128 = h('000102030405060708090a0b0c0d0e0f');
  const k256 = h('000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f');
  assert.equal(hex(M.AES.encryptBlock(k128, plain)), '69c4e0d86a7b0430d8cdb78070b4c55a');
  assert.equal(hex(M.AES.encryptBlock(k256, plain)), '8ea2b7ca516745bfeafc49904b496089');
  const zero = new Uint8Array(16);
  assert.equal(hex(M.AES.cbcDecrypt(k128, zero, h('69c4e0d86a7b0430d8cdb78070b4c55a'), false)), hex(plain));
  assert.equal(hex(M.AES.cbcDecrypt(k256, zero, h('8ea2b7ca516745bfeafc49904b496089'), false)), hex(plain));
  // CBC round trip with padding removed
  const msg = new TextEncoder().encode('fold here, staple twice');
  const padded = new Uint8Array(32); padded.set(msg); padded.fill(32 - msg.length, msg.length);
  const iv = h('0f0e0d0c0b0a09080706050403020100');
  assert.equal(new TextDecoder().decode(M.AES.cbcDecrypt(k128, iv, M.AES.cbcEncrypt(k128, iv, padded), true)), 'fold here, staple twice');
});

for (const [name, method, revision] of [
  ['rc4-40.pdf', 'RC4', 2], ['rc4-128.pdf', 'RC4', 3], ['aes-128.pdf', 'AES-128', 4],
  ['aes-256-r5.pdf', 'AES-256', 5], ['aes-256-r6-object-streams.pdf', 'AES-256', 6],
]) {
  test('a file locked with ' + method + ' (revision ' + revision + ') opens and keeps its text: ' + name, async () => {
    const raw = read(name);
    assert.equal(M.pdfQuickFacts(raw).encrypted, true);
    const r = await M.decryptPdf(raw, '');
    assert.ok(r.bytes, r.error);
    assert.equal(r.method, method);
    assert.equal(r.revision, revision);
    assert.equal(r.owner, false);
    assert.equal(M.pdfQuickFacts(r.bytes).encrypted, false);
    const doc = await PDFLib.PDFDocument.load(r.bytes, { updateMetadata: false });
    assert.equal(doc.getPageCount(), 2);
    // the card's own words survive: they are in the first page's content once decoded
    const page = doc.getPage(0);
    const contents = page.node.Contents();
    const stream = contents instanceof PDFLib.PDFArray ? doc.context.lookup(contents.get(0)) : contents;
    const text = new TextDecoder('latin1').decode(PDFLib.decodePDFRawStream(stream).decode());
    assert.match(text, /Harbourside Case Club/);
    // and the unlocked file lays out and writes like any other
    const pages = doc.getPages().map((p) => { const m = p.getMediaBox(); return { media: [m.x, m.y, m.x + m.width, m.y + m.height], rotate: p.getRotation().angle }; });
    const list = M.pageList([{ name, kind: 'pdf', pages }]).pages;
    const plan = M.planJob('cards', list, {});
    const out = await M.writePlan(PDFLib, plan, list, [{ kind: 'pdf', doc }], {});
    assert.equal((await PDFLib.PDFDocument.load(out)).getPageCount(), plan.sides.length);
  });
}

test('a user password is needed when the file has one, and the right one opens it', async () => {
  const raw = read('user-password-harbour.pdf');
  const none = await M.decryptPdf(raw, '');
  assert.equal(none.needsPassword, true);
  assert.match(none.error, /needs a password/);
  const wrong = await M.decryptPdf(raw, 'harbor');
  assert.equal(wrong.needsPassword, true);
  assert.match(wrong.error, /did not open/);
  const right = await M.decryptPdf(raw, 'harbour');
  assert.ok(right.bytes);
  assert.equal((await PDFLib.PDFDocument.load(right.bytes)).getPageCount(), 2);
});

test('a file with printing turned off is refused, unless its owner password is given', async () => {
  const raw = read('printing-off.pdf');
  const r = await M.decryptPdf(raw, '');
  assert.equal(r.bytes, undefined);
  assert.match(r.error, /turned printing off/);
  const owner = await M.decryptPdf(raw, 'committee');
  assert.ok(owner.bytes);
  assert.equal(owner.owner, true);
});

test('the awkward sample handbook unlocks as AES-128', async () => {
  const r = await M.decryptPdf(bytes(fs.readFileSync(path.join(ROOT, 'samples', 'awkward', 'handbook-locked.pdf'))), '');
  assert.equal(r.method, 'AES-128');
  assert.equal((await PDFLib.PDFDocument.load(r.bytes)).getPageCount(), 8);
});

test('a lock that is not a password, or is damaged, is explained', async () => {
  const fake = bytes(Buffer.from('%PDF-1.7\n1 0 obj\n<< /Filter /Adobe.PubSec /V 4 /R 4 /O <00> /U <00> /P -4 >>\nendobj\ntrailer\n<< /Encrypt 1 0 R /ID [<00><00>] >>\n%%EOF\n', 'latin1'));
  assert.match((await M.decryptPdf(fake, '')).error, /certificate/);
  const broken = bytes(Buffer.from('%PDF-1.7\n1 0 obj\n<< /Filter /Standard /V 2 /R 3 /P -4 >>\nendobj\ntrailer\n<< /Encrypt 1 0 R >>\n%%EOF\n', 'latin1'));
  assert.match((await M.decryptPdf(broken, '')).error, /damaged/);
});
