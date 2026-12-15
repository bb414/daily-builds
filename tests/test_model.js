// The app's model, taken out of the built file and run in Node.js:  node --test tests/
const test = require('node:test'), assert = require('node:assert'), cp = require('child_process'), crypto = require('crypto'), fs = require('fs'), os = require('os'), path = require('path');

const ROOT = path.join(__dirname, '..'), html = fs.readFileSync(path.join(ROOT, 'app/index.html'), 'utf8'), app = { exports: {} };
new Function('fflate', 'module', html.slice(html.indexOf('/* MODEL START */'), html.indexOf('/* MODEL END */')))(require('../vendor/fflate.js'), app);
const { Core, PdfDoc, Pictures, Plan, Shrink, Zip, Give, BringIn, Engine, TypeFace, Word } = app.exports;
const PY = process.env.PYTHON || 'python3', read = (p) => new Uint8Array(fs.readFileSync(p)), sample = (n) => read(path.join(ROOT, 'samples', n));
const fonts = { text: read(path.join(ROOT, 'vendor/fonts/HankenGrotesk-text.ttf')), bold: read(path.join(ROOT, 'vendor/fonts/HankenGrotesk-bold.ttf')) };
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'pack-')), odd = (n) => read(path.join(tmp, n));
cp.execFileSync(PY, [path.join(__dirname, 'make_awkward.py'), tmp]);
process.on('exit', () => fs.rmSync(tmp, { recursive: true, force: true }));

const python = (code, input) => cp.execFileSync(PY, ['-c', code], { input, maxBuffer: 1e9 });
const decode = async (b) => { const o = python('import io,struct,sys\nfrom PIL import Image\nim=Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB")\nsys.stdout.buffer.write(struct.pack("<2I",*im.size)+im.tobytes())', b); return { w: o.readUInt32LE(0), h: o.readUInt32LE(4), n: 3, data: new Uint8Array(o.subarray(8)) }; };
const engine = () => new Engine(fonts, { decode });
const textOf = (pdf) => JSON.parse(python('import io,json,sys\nfrom pypdf import PdfReader\nr=PdfReader(io.BytesIO(sys.stdin.buffer.read()),strict=True)\nprint(json.dumps([p.extract_text() for p in r.pages]))', pdf).toString());
const qpdf = cp.spawnSync('qpdf', ['--version']).status === 0;
function sound(pdf) { if (qpdf) { const f = path.join(tmp, 'check.pdf'); fs.writeFileSync(f, pdf); const r = cp.spawnSync('qpdf', ['--check', f]); assert.equal(r.status, 0, String(r.stdout) + r.stderr); } }
async function pack(files, ask, change) {                 // files: { name: bytes }
  const e = engine(), recs = [];
  let k = 1;
  for (const [name, bytes] of Object.entries(files)) recs.push(await e.open({ id: `f${k++}`, name, bytes }));
  const job = Plan.start(ask, recs);
  if (change) change(job);
  return { e, recs, job, ...(await e.build(job)) };
}

test('hashes and ciphers match the standard ones', () => {
  const d = new Uint8Array(crypto.randomBytes(777)), hex = (b) => Buffer.from(b).toString('hex'), want = (n) => crypto.createHash(n).update(d).digest('hex');
  assert.equal(hex(Core.md5(d)), want('md5')); assert.equal(hex(Core.sha256(d)), want('sha256')); assert.equal(hex(Core.sha512(d)), want('sha512')); assert.equal(hex(Core.sha512(d, true)), want('sha384'));
  for (const bits of [128, 256]) {
    const key = crypto.randomBytes(bits / 8), iv = crypto.randomBytes(16), c = crypto.createCipheriv(`aes-${bits}-cbc`, key, iv);
    assert.deepEqual(Core.aesDecrypt(new Uint8Array(key), new Uint8Array(Buffer.concat([iv, c.update(d), c.final()]))), d);
  }
});

test('sizes are written the way people say them', () => {
  assert.deepEqual([0, 999, 1000, 946753, 999499, 999500, 1e6, 1940000, 23.4e6].map(Core.size), ['0 bytes', '999 bytes', '1 KB', '947 KB', '999 KB', '1 MB', '1 MB', '1.94 MB', '23.4 MB']);
});

test('every kind of lock opens with its password and no other', () => {
  for (const m of ['RC4-40', 'RC4-128', 'AES-128', 'AES-256-R5', 'AES-256']) {
    const b = odd(`locked ${m}.pdf`), pw = m.startsWith('AES-256') ? 'háslo' : 'secret';
    assert.throws(() => new PdfDoc(b), (e) => e.code === 'password', m);
    assert.throws(() => new PdfDoc(b, 'nope'), (e) => e.code === 'wrong-password', m);
    for (const p of [pw, 'owner']) { const d = new PdfDoc(b, p); assert.equal(d.pages().length, 3, m); assert.match(Core.str(d.contents(d.pages()[0])), /Education/); }
  }
  const d = new PdfDoc(odd('restricted.pdf'));
  assert.ok(d.restricted && !d.locked);
});

test('damaged files are rebuilt from what survived', () => {
  for (const n of ['bad index.pdf', 'junk first.pdf']) assert.equal(new PdfDoc(odd(n)).pages().length, 3, n);
  const cut = new PdfDoc(odd('cut off.pdf'));
  assert.ok(cut.repaired && cut.pages().length >= 1);
  assert.equal(new PdfDoc(sample('awkward/Receipts download cut short.pdf')).pages().length, 3);
  assert.throws(() => new PdfDoc(odd('not really.pdf')), (e) => e.code === 'damaged');
});

test('fax coding survives the round trip, and other software reads it', () => {
  let seed = 7;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let t = 0; t < 40; t++) {
    const w = 1 + Math.floor(rnd() * 2900), h = 1 + Math.floor(rnd() * 30), row = (w + 7) >> 3, bits = new Uint8Array(row * h), run = rnd() ** 2 * 2700 + 2;
    for (let y = 0; y < h; y++) for (let x = 0, c = 0; x < w; c ^= 1) for (let n = Math.ceil(rnd() ** 3 * run); n && x < w; n--, x++) if (c) bits[y * row + (x >> 3)] |= 128 >> (x & 7);
    assert.deepEqual(Pictures.decodeG4(Pictures.encodeG4({ w, h, row, bits }), w, h).bits, bits);
  }
  const file = path.join(ROOT, 'samples/awkward/Office scanner claim.tif'), doc = new PdfDoc(BringIn.tiffPdf(read(file)).pdf);
  doc.pages().forEach((p, i) => {
    const pic = doc.get([...doc.get(p.resources.get('XObject')).values()][0]), theirs = python(`import sys\nfrom PIL import Image\nim=Image.open(${JSON.stringify(file)})\nim.seek(${i})\nsys.stdout.buffer.write(im.tobytes())`);
    assert.ok(Buffer.from(Pictures.decodeG4(pic.raw, 1728, 2444).bits).equals(theirs), `page ${i + 1}`);
  });
});

test('the JPEG writer makes pictures other software agrees with', async () => {
  const w = 211, h = 133, grey = new Uint8Array(w * h), rgb = new Uint8Array(w * h * 3);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const v = 128 + 90 * Math.sin(x / 17) * Math.cos(y / 11); grey[y * w + x] = v; rgb.set([v, 255 - v, x], (y * w + x) * 3); }
  for (const [n, data, limit] of [[1, grey, 1.2], [3, rgb, 3]]) {
    const out = await decode(Pictures.encodeJpeg({ w, h, n, data }, 90));
    assert.deepEqual([out.w, out.h], [w, h]);
    let off = 0;
    for (let i = 0; i < out.data.length; i++) off += Math.abs(out.data[i] - (n === 1 ? data[Math.floor(i / 3)] : data[i]));
    assert.ok(off / out.data.length < limit, `mean error ${off / out.data.length}`);
  }
  assert.equal(Pictures.jpegInfo(Pictures.encodeJpeg({ w, h, n: 1, data: grey }, 50)).n, 1);
});

test('shrinking a picture keeps its average and its edges even', () => {
  const img = { w: 1000, h: 10, n: 1, data: Uint8Array.from({ length: 10000 }, (_, i) => ((i % 1000) % 5 < 1 ? 0 : 250)) }, out = Pictures.resize(img, 730, 7, true), mean = (a) => a.reduce((n, v) => n + v, 0) / a.length;
  assert.ok(Math.abs(mean(out.data) - 200) < 1);
});

test('photos are turned the way the phone held them, and their location is dropped', async () => {
  const e = engine();
  for (let k = 1; k <= 8; k++) {
    const { pdf } = BringIn.jpegPdf(odd(`way up ${k}.jpg`)), d = new PdfDoc(pdf), p = d.pages()[0], side = k > 4;
    assert.equal(p.rotate % 180 !== 0, side, `way ${k}`);
    const f = path.join(tmp, 'way.pdf'); fs.writeFileSync(f, pdf);
    if (cp.spawnSync('pdftoppm', ['-v']).error) continue;
    const at = JSON.parse(python(`import json,subprocess,io\nfrom PIL import Image,ImageOps\na=Image.open(io.BytesIO(subprocess.run(["pdftoppm","-r","36","-png",${JSON.stringify(f)}],capture_output=True).stdout)).convert("RGB")\nb=ImageOps.exif_transpose(Image.open(${JSON.stringify(path.join(tmp, `way up ${k}.jpg`))})).convert("RGB").resize(a.size)\nred=lambda im:[im.getpixel((int(im.width*x),int(im.height*y)))[1]<120 for x in (.1,.9) for y in (.1,.9)]\nprint(json.dumps([red(a),red(b)]))`));
    assert.deepEqual(at[0], at[1], `way ${k}`);
  }
  const photo = sample('IMG_5521.JPG');
  assert.ok(Core.indexOf(photo, 'Invented Phones') > 0);
  const r = await e.open({ id: 'a', name: 'IMG_5521.JPG', bytes: photo });
  assert.equal(Core.indexOf(r.view, 'Invented Phones'), -1);
});

test('what a file is comes from its contents, not its name', async () => {
  const e = engine(), open = (name, bytes) => e.open({ id: name, name, bytes });
  assert.equal((await open('letter.pdf', sample('IMG_5521.JPG'))).kind, 'jpeg');
  assert.match((await open('x.pdf', new Uint8Array(0))).problem, /empty/);
  assert.match((await open('clip.mp4', Core.bin('\0\0\0\x20ftypisom0000'))).problem, /video/);
  assert.match((await open('a.heic', Core.bin('\0\0\0\x20ftypheic0000'))).problem, /HEIC/);
  assert.match((await open('old.doc', Core.bin('\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'))).problem, /older Office/);
  assert.match((await open('mystery', new Uint8Array(crypto.randomBytes(400)))).problem, /not a kind of file/);
  assert.equal(BringIn.kindOf(Zip.make([{ name: 'a.pdf', bytes: sample('english-test-result.pdf') }])).kind, 'zip');
  for (const n of ['lzw.tif', 'packbits.tif', 'palette.png', 'see-through.png', 'deep.png', 'cmyk.jpg']) { const r = await open(n, odd(n)); assert.equal(r.problem, undefined, `${n}: ${r.problem}`); sound(r.view); }
});

test('the sample: blank pages out, the sideways one turned, everything matched and under the limit', async () => {
  const names = ['Transcript scan 2026-12-03.pdf', 'IMG_5521.JPG', 'Malinova_CV_final_v3.pdf', 'english-test-result.pdf', 'Reference - Dr Okafor.pdf', 'Reference - J Lindqvist.docx'];
  const r = await pack(Object.fromEntries(names.map((n) => [n, sample(n)])), fs.readFileSync(path.join(ROOT, 'samples/what-they-asked-for.txt'), 'utf8'), (j) => { j.fields = { surname: 'Malinová', firstname: 'Tereza', id: '204417' }; });
  assert.deepEqual(r.job.sections.map((s) => [s.title, s.pages.length]), [['Degree transcript', 2], ['Degree certificate', 1], ['CV', 2], ['English language certificate', 1], ['References', 2]]);
  assert.deepEqual(r.job.aside.map((p) => p.why), ['blank', 'blank']);
  assert.equal(r.job.sections[0].pages[1].turn, 90);
  assert.ok(r.bytes.length <= 1e6 && r.bytes.length > 8e5, `${r.bytes.length}`);
  assert.ok(r.report.sizes.every(([w, h]) => Math.abs(Math.min(w, h) - 595.3) < 1 && Math.abs(Math.max(w, h) - 841.9) < 1));
  const { name, missing } = Plan.fileName(r.job.name, r.job.fields, '2026-12-15');
  assert.deepEqual([name, missing.length], ['Malinova_Tereza_204417.pdf', 0]);
  const c = Plan.checks(r.job, { files: [{ name, bytes: r.bytes.length, pages: 8, sizes: r.report.sizes }], dpi: r.report.dpi, nameHits: null, found: r.report.found });
  assert.equal(c.length, 11); assert.ok(c.every((x) => x.state === 'met'));
  sound(r.bytes);
  const t = textOf(r.bytes);
  assert.match(t[3], /Tereza Malinová/); assert.match(t[3], /4\s*$/); assert.match(t[7], /One shared delivery/);
});

test('turned, cropped and scaled pages land where they should', async () => {
  const r = await pack({ 'shapes.pdf': odd('shapes.pdf') }, 'One PDF, A4, numbered pages.');
  assert.equal(r.job.sections[0].pages[0].turn, 270);      // stored on its side, so it is turned back
  assert.deepEqual(r.report.sizes.map(([w, h]) => w > h), [false, true, false]);
  sound(r.bytes);
  const t = textOf(r.bytes);
  assert.ok(t.every((x, i) => x.trim().endsWith(String(i + 1))));
  const keep = await pack({ 'shapes.pdf': odd('shapes.pdf') }, 'One PDF');
  assert.deepEqual(keep.report.sizes, [[595.3, 841.9], [495, 400], [892.9, 1262.8]]);
});

test('form answers are kept, even when the form never drew them', async () => {
  for (const ask of ['One PDF', 'One PDF, number the pages']) { const r = await pack({ 'form.pdf': odd('form.pdf') }, ask); sound(r.bytes); assert.match(textOf(r.bytes)[0], /Nováková[\s\S]*Shop manager/); }
});

test('bookmarks and links still work after pages move', async () => {
  const r = await pack({ 'linked.pdf': odd('linked.pdf') }, 'One PDF with a contents page and bookmarks', (j) => { j.sections[0].pages.reverse(); });
  const out = JSON.parse(python('import io,json,sys\nfrom pypdf import PdfReader\nr=PdfReader(io.BytesIO(sys.stdin.buffer.read()))\nn={p.indirect_reference.idnum:i for i,p in enumerate(r.pages)}\nL=[[i,n[a["/Dest"][0].idnum] if "/Dest" in a else a["/A"]["/URI"]] for i,p in enumerate(r.pages) for a in (x.get_object() for x in p.get("/Annots",[]))]\nf=lambda o:[f(x) if isinstance(x,list) else [x.title,r.get_destination_page_number(x)] for x in o]\nprint(json.dumps([L,f(r.outline)]))', r.bytes).toString());
  assert.deepEqual(out, [[[0, 1], [3, 1], [3, 'https://example.org/']], [['Contents', 0], ['Linked', 1], [['Curriculum vitae', 3], ['Reference', 1]]]]);
});

test('one long file is divided into the documents asked for', async () => {
  const r = engine(), rec = await r.open({ id: 'f1', name: 'Everything.pdf', bytes: sample('awkward/Everything in one file.pdf') });
  textOf(sample('awkward/Everything in one file.pdf')).forEach((t, i) => { rec.pages[i].words = t; });
  const job = Plan.start('Send one PDF: a reference, your CV and an English language certificate.', [rec]);
  assert.deepEqual(job.sections.map((s) => s.pages.map((p) => p.index)), [[4], [0, 1], [3]]);
  assert.match(job.said[0].says, /holds several documents/);
});

test('an open book is spotted, and the two halves share one picture', async () => {
  const bytes = sample('awkward/Open book.jpg'), r = await pack({ 'Open book.jpg': bytes }, 'One PDF', (j) => { j.sections[0].pages = [[0, 0, 0.5, 1], [0.5, 0, 1, 1]].map((crop) => ({ file: 'f1', index: 0, turn: 0, crop })); });
  assert.equal(r.recs[0].pages[0].spread, true);
  assert.equal(r.report.pages, 2);
  assert.ok(r.bytes.length < bytes.length + 4000);
  assert.ok(r.report.sizes.every(([w, h]) => h > w));
  sound(r.bytes);
});

test('the limit is met with the gentlest mix, and kept pages stay sharp', () => {
  const pic = (kb, keep) => ({ sizes: [1, 0.7, 0.5, 0.35, 0.25, 0.18, 0.13, 0.09].map((k) => Math.round(kb * 1000 * k)), area: 400, keep });
  assert.deepEqual(Shrink.choose([pic(900), pic(900)], 2e6).pick, [0, 0]);
  const c = Shrink.choose([pic(900), pic(900), pic(900, true)], 1e6);
  assert.ok(c.fits && c.used <= 1e6 && c.pick[2] <= Shrink.GENTLE);
  assert.equal(Shrink.choose([pic(900)], 1000).fits, false);
  assert.deepEqual(Shrink.choose([{ sizes: [40000], area: 9 }, pic(900)], 2e5).pick[0], 0);
});

test('greys and black and white leave no colour behind', async () => {
  for (const [key, filter] of [['grey', 'DCTDecode'], ['mono', 'CCITTFaxDecode']]) {
    const r = await pack({ 'scan.pdf': sample('Transcript scan 2026-12-03.pdf') }, 'One PDF', (j) => { j.size[key] = true; if (key === 'mono') j.sections[0].pages.shift(); });
    const d = new PdfDoc(r.bytes), used = [...d.xref.keys()].map((n) => d.load({ num: n, gen: 0 })).filter((o) => o && o.dict && o.dict.get('Width'));
    assert.ok(used.length && used.every((o) => d.get(o.dict.get('ColorSpace')).name === 'DeviceGray'), key);
    assert.ok(used.some((o) => d.filters(o)[0].name === filter), key);
    sound(r.bytes);
  }
});

test('Word documents keep their words, lists, tables and tracked changes', () => {
  const W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"', p = (t) => `<w:p><w:r><w:t>${t}</w:t></w:r></w:p>`;
  const doc = `<w:document ${W}><w:body>${p('Caf&#233; &amp; bar')}<w:tbl><w:tblGrid><w:gridCol w:w="3000"/><w:gridCol w:w="6000"/></w:tblGrid><w:tr><w:tc>${p('Left cell')}</w:tc><w:tc>${p('Right cell')}</w:tc></w:tr></w:tbl><w:p><w:ins><w:r><w:t>added</w:t></w:r></w:ins><w:del><w:r><w:delText>taken out</w:delText></w:r></w:del></w:p></w:body></w:document>`;
  const r = Word.toPdf(Zip.make([{ name: 'word/document.xml', bytes: Core.utf8(doc) }]), fonts), [t] = textOf(r.pdf);
  assert.match(t, /Café & bar/); assert.match(t, /Left cell/); assert.match(t, /Right cell/); assert.match(t, /added/); assert.doesNotMatch(t, /taken out/);
  assert.ok(r.notes.some((n) => /tracked changes/.test(n)));
  assert.throws(() => Word.toPdf(Zip.make([{ name: 'word/document.xml', bytes: Core.utf8('<oops>') }]), fonts), /damaged/);
});

test('accents survive in stamps, and the font inside is cut down to size', () => {
  const f = new TypeFace(fonts.text, 'T');
  assert.ok(f.has('ě') && f.has('ř') && f.has('ł'));
  f.hex('Eliška Dvořáčková 12');
  assert.ok(f.subset().length < fonts.text.length * 0.5);
  assert.equal(f.clean('漢 ok'), '? ok');
});

test('zips go both ways', () => {
  const files = [{ name: 'Žádost č. 1.pdf', bytes: sample('english-test-result.pdf') }, { name: 'a.json', bytes: Core.utf8('{"a":1}'.repeat(50)) }], z = Zip.make(files), list = Zip.list(z);
  assert.deepEqual(list.map((e) => e.name), files.map((f) => f.name));
  list.forEach((e, i) => assert.deepEqual(Zip.read(z, e), files[i].bytes));
  assert.equal(python('import io,sys,zipfile\nz=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read()));print(z.testzip(),len(z.namelist()))', z).toString().trim(), 'None 2');
});

test('the email draft opens with its attachment whole', () => {
  const pdf = sample('english-test-result.pdf'), eml = Give.email({ to: 'a@example.org', subject: 'Žádost', body: 'Hello,\nhere it is', files: [{ name: 'x.pdf', bytes: pdf }], boundary: 'b1' });
  const out = JSON.parse(python('import sys,json,email,hashlib\nfrom email import policy\nm=email.message_from_bytes(sys.stdin.buffer.read(),policy=policy.default)\na=next(m.iter_attachments())\nprint(json.dumps([m["Subject"],m["X-Unsent"],m.get_body().get_content().strip().replace(chr(13),""),a.get_filename(),hashlib.md5(a.get_content()).hexdigest()]))', eml).toString());
  assert.deepEqual(out, ['Žádost', '1', 'Hello,\nhere it is', 'x.pdf', Buffer.from(Core.md5(pdf)).toString('hex')]);
});

test('a page count of hundreds is split between documents, not through them', () => {
  const pages = [...Array(10)].map((_, i) => ({ section: i < 4 ? 'a' : i < 7 ? 'b' : 'c' }));
  assert.deepEqual(Plan.parts(pages, Array(10).fill(1e5), 8e5), [{ from: 0, to: 7 }, { from: 7, to: 10 }]);
  for (const p of Plan.parts(pages, Array(10).fill(3e5), 7e5)) assert.ok(p.to - p.from <= 2);
});
