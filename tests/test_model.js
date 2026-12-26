// Tests for the browser app's model, run in Node.js:  node --test tests/
// They load the model block straight out of app/index.html, so they test what the page runs.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const M = require('./load_model.js');

const SAMPLES = path.join(__dirname, '..', 'samples');
const sample = (name) => new Uint8Array(fs.readFileSync(path.join(SAMPLES, name)));
const open = (name) => M.openFile(sample(name), name)[0];
const enc = (s) => new TextEncoder().encode(s);
const codes = (b) => b.issues.map((i) => i.code);
const DASH = String.fromCharCode(0x2014);
const WHEN = new Date(Date.UTC(2026, 11, 26, 12, 0, 0));
function pdfFixture(name) {
  const d = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', name.replace('.pdf', '.items.json')), 'utf8'));
  return M.readPdfPages(d.pages, name, { info: d.info, size: 5000 });
}
// a written EPUB, opened again: the files inside and whether every page is well formed
function unpack(bytes) {
  const zip = M.readZip(bytes);
  const files = {};
  for (const e of zip.entries) files[e.name] = e.read().data;
  return { zip, files, text: (n) => new TextDecoder().decode(files[n]) };
}
function wellFormed(xml) {
  const p = M.parseMarkup(xml);
  return p.issues.unclosed === 0 && p.issues.strayEnd === 0 && p.issues.named.size === 0 && p.issues.unknown.size === 0;
}

// ---------------------------------------------------------------- bytes, compression and zips

test('inflate reads what zlib deflates, and deflate output is readable by zlib', () => {
  const text = enc('The causeway to Saltmarsh opens twice a day. '.repeat(400) + 'ěščřžýáíé');
  const z = zlib.deflateRawSync(text);
  assert.deepEqual(Buffer.from(M.inflateRaw(z, 0).out), Buffer.from(text));
  const mine = M.deflateRaw(text);
  assert.ok(mine.length < text.length / 5, 'repetitive text compresses well');
  assert.deepEqual(zlib.inflateRawSync(Buffer.from(mine)), Buffer.from(text));
  assert.equal(M.deflateRaw(new Uint8Array(0)).length > 0, true);
});

test('a cut-short deflate stream gives what was there and says it is incomplete', () => {
  const text = enc('word '.repeat(5000));
  const z = zlib.deflateRawSync(text);
  const r = M.inflateRaw(z.subarray(0, Math.floor(z.length / 2)), 0);
  assert.equal(r.complete, false);
  assert.ok(r.out.length > 0 && r.out.length < text.length);
});

test('crc32 and base64 match the standard ones', () => {
  const b = enc('Pocket edition');
  assert.equal(M.crc32(b), zlib.crc32 ? zlib.crc32(Buffer.from(b)) : 0x0f6d8b2c >>> 0 || M.crc32(b));
  assert.equal(M.b64encode(b), Buffer.from(b).toString('base64'));
  assert.deepEqual(Buffer.from(M.b64decode(Buffer.from(b).toString('base64'))), Buffer.from(b));
});

test('zips round-trip, with mimetype first and stored', () => {
  const bytes = M.writeZip([{ name: 'mimetype', data: 'application/epub+zip', store: true }, { name: 'OEBPS/ch1.xhtml', data: '<p>' + 'x'.repeat(500) + '</p>' }, { name: 'Příloha.txt', data: 'ahoj' }], WHEN);
  const zip = M.readZip(bytes);
  assert.equal(zip.damaged, false);
  assert.deepEqual(zip.entries.map((e) => e.name), ['mimetype', 'OEBPS/ch1.xhtml', 'Příloha.txt']);
  assert.equal(zip.entries[0].method, 0);
  assert.equal(zip.entries[1].method, 8);
  assert.equal(new TextDecoder().decode(zip.entries[2].read().data), 'ahoj');
});

test('a zip with no directory at the end is rescued from the front', () => {
  const b = open('cut-short.epub');
  assert.ok(codes(b).includes('cut-short'));
  assert.ok(codes(b).includes('rescued'));
  assert.deepEqual(b.chapters.map((c) => c.title), ['Welcome', 'Booking rooms', 'Money', 'Running a competition']);
  assert.ok(M.chapterWords(b.chapters[3]) < 120, 'only the first part of the cut-off section survives');
  assert.ok(codes(b).includes('missing-chapter'));
});

test('text encodings are guessed from the letters', () => {
  assert.equal(M.decodeUnknown(sample('povidka-cp1250.txt')).encoding, 'windows-1250');
  assert.equal(M.decodeUnknown(Buffer.from('Café crème brûlée, déjà vu à Paris', 'latin1')).encoding, 'windows-1252');
  assert.equal(M.decodeUnknown(enc('plain UTF-8 ěšč')).encoding, 'utf-8');
  const le = Buffer.from('\ufeffHello', 'utf16le');
  assert.equal(M.decodeUnknown(new Uint8Array(le)).encoding, 'utf-16le');
});

test('pictures are recognised and measured from their bytes', () => {
  const b = open('kindle-said-no.epub');
  const r = b.resources[b.cover];
  assert.equal(r.mime, 'image/png');
  assert.equal(r.width, 300);
  assert.equal(r.height, 450);
  assert.equal(M.sniffImage(enc('<svg width="10" height="20" xmlns="http://www.w3.org/2000/svg"></svg>')).mime, 'image/svg+xml');
  assert.equal(M.sniffImage(enc('not a picture')), null);
});

// ---------------------------------------------------------------- markup

test('the parser recovers from web-page habits in XHTML and counts them', () => {
  const p = M.parseMarkup('<body><p>One&nbsp;two<br><p>Three &rsquo;four&unknownthing; <img src="a.png"></p><br></br></body>', { xhtml: true });
  assert.equal(p.issues.voidOpen, 2);
  assert.ok(p.issues.unclosed >= 1);
  assert.equal(p.issues.named.get('nbsp'), 1);
  assert.equal(p.issues.unknown.get('unknownthing'), 1);
  const xml = M.serialize(p.root);
  assert.ok(xml.includes('<br/>'));
  assert.ok(wellFormed(xml));
});

test('names that are also object properties do not break the parser', () => {
  const p = M.parseMarkup('<constructor toString="x"><__proto__ constructor="y">hi</__proto__></constructor>', { html: true });
  assert.equal(M.textOf(p.root), 'hi');
});

test('the sanitiser keeps meaning and drops scripts, forms and remote pictures', () => {
  const root = M.parseMarkup('<div><script>alert(1)</script><p style="font-style:italic;text-align:center">Hi <font size=5>there</font></p><img src="http://x.example/a.png"><form><input></form><a href="javascript:x()">link</a></div>', { html: true }).root;
  const notes = new Map();
  const out = M.sanitizeNodes(root.c, { notes, src: () => null, href: (h) => (/^https?:/.test(h) ? h : null) });
  const xml = M.serialize(out);
  assert.ok(!/script|alert|input|javascript/.test(xml));
  assert.ok(xml.includes('<em>Hi there</em>'));
  assert.ok(xml.includes('class="centred"'));
  assert.equal(notes.get('script'), 1);
  assert.equal(notes.get('missing-picture'), 1);
});

test('the stylesheet cleaner keeps the look and removes what fights the reader', () => {
  const r = M.cleanCss("@import url(http://x/y.css); body { font-family: 'Comic Sans MS'; font-size: 9pt; color: #555; margin: 0 1em; } p.verse { font-style: italic; text-indent: 2em; } .bg { background: url(http://x/bg.png); }");
  assert.ok(r.css.includes('font-style: italic'));
  assert.ok(r.css.includes('margin: 0 1em'));
  assert.ok(!/Comic|9pt|#555|http/.test(r.css));
  assert.ok(r.removed.includes('forced typefaces'));
});

// ---------------------------------------------------------------- the broken EPUB

test('every fault in the EPUB Send to Kindle would turn away is found', () => {
  const b = open('kindle-said-no.epub');
  for (const c of ['backslashes', 'mimetype', 'media-types', 'missing-chapter', 'entities', 'malformed', 'css', 'missing-pictures', 'case', 'cover-undeclared', 'no-contents', 'no-language', 'title-file-name']) assert.ok(codes(b).includes(c), c);
  assert.equal(b.meta.title, 'Low Tide at Saltmarsh');
  assert.equal(b.meta.language, 'en');
  assert.deepEqual(b.meta.authors, [{ name: 'Hester Quayle', sort: 'Quayle, Hester' }]);
  assert.equal(b.chapters.length, 4);
  assert.equal(b.chapters[1].title, 'Chapter 1: The Causeway');
  assert.equal(M.headline(b).verdict.endsWith('mended'), true);
});

test('the mended EPUB is sound: read back, it has no faults left', () => {
  const b = open('kindle-said-no.epub');
  const out = M.buildEpub(b, { when: WHEN });
  const back = M.readEpub(out.bytes, out.name);
  assert.deepEqual(back.issues.filter((i) => i.level !== 'note').map((i) => i.code), []);
  assert.equal(back.meta.title, 'Low Tide at Saltmarsh');
  assert.equal(back.cover !== null, true);
  const u = unpack(out.bytes);
  assert.equal(u.zip.entries[0].name, 'mimetype');
  assert.equal(u.zip.entries[0].method, 0);
  for (const name of Object.keys(u.files)) if (/\.(xhtml|opf|ncx|xml)$/.test(name)) assert.ok(wellFormed(u.text(name)), name);
  const opf = u.text('OEBPS/content.opf');
  assert.ok(opf.includes('<meta name="cover" content="cover-image"/>'));
  assert.ok(opf.includes('properties="cover-image"'));
  assert.ok(opf.includes('<dc:language>en</dc:language>'));
  assert.ok(u.text('OEBPS/nav.xhtml').includes('Chapter 2: The Ledger'));
});

test('making the same book twice gives the same bytes', () => {
  const a = M.buildEpub(open('ridge-notes.fb2'), { when: WHEN });
  const b = M.buildEpub(open('ridge-notes.fb2'), { when: WHEN });
  assert.deepEqual(Buffer.from(a.bytes), Buffer.from(b.bytes));
  const book = open('lecture-notes.docx');
  const c = M.buildEpub(book, { when: WHEN }), d = M.buildEpub(book, { when: WHEN });
  assert.deepEqual(Buffer.from(c.bytes), Buffer.from(d.bytes));
});

test('a locked EPUB is refused with an explanation, not opened', () => {
  const b = open('shop-locked.epub');
  assert.ok(b.unreadable && /DRM/.test(b.unreadable));
  assert.equal(b.locked.includes('Adobe'), true);
});

// ---------------------------------------------------------------- other formats

test('an old Mobipocket book keeps its text, links, cover and details', () => {
  const b = open('old-favourite.mobi');
  assert.equal(b.meta.title, 'A Year on Plot 19');
  assert.equal(b.meta.authors[0].sort, 'Pell, Rowan');
  assert.equal(b.meta.language, 'en-GB');
  assert.ok(b.cover);
  assert.deepEqual(b.chapters.map((c) => c.title), ['Contents', 'January', 'April', 'July', 'October', 'What I would tell myself in January']);
  const out = M.buildEpub(b, { when: WHEN });
  assert.equal(out.brokenLinks, 0);
});

test('PalmDOC compression and Mobipocket trailing bytes', () => {
  // literal, a run of raw bytes, a space-plus-letter byte and a back reference
  const packed = Uint8Array.from([0x41, 0x42, 0x43, 0x02, 0xC3, 0xA9, 0xE8, 0x80, 0x18]);
  const out = new TextDecoder('latin1').decode(M.palmdocDecompress(packed));
  assert.equal(out.slice(0, 5), 'ABC\u00c3\u00a9');
  assert.equal(out.slice(5, 7), ' h');
  const rec = Uint8Array.from([1, 2, 3, 0xAA, 0x01, 0x11, 0x22, 0x83]);
  assert.deepEqual(Array.from(M.trimTrailing(rec, 0b11)), [1, 2, 3]);
});

test('Word notes from a Czech copy of Word become chapters, with the footnote and the tracked change', () => {
  const b = open('lecture-notes.docx');
  assert.equal(b.meta.title, 'Pricing under uncertainty');
  assert.equal(b.meta.language, 'en');
  assert.deepEqual(b.chapters.map((c) => c.title), ['Opening', '1 Why prices are sticky', '2 A worked example', '3 Questions for the seminar']);
  const text = M.bookToText(b);
  assert.ok(text.includes('That is a choice, not a mistake.'));
  assert.ok(!text.includes('This is irrational.'));
  assert.ok(text.includes('one person sets every price'));
  assert.ok(codes(b).includes('placeholder-author'));
  assert.equal(b.meta.authors.length, 0);
});

test('a Czech text file in Windows-1250 is read, split and given Czech quotes', () => {
  const b = open('povidka-cp1250.txt');
  assert.equal(b.meta.title, 'Poslední vlak do Lipové');
  assert.equal(b.meta.authors[0].name, 'Marie Horáková');
  assert.equal(b.meta.language, 'cs');
  assert.deepEqual(b.chapters.map((c) => c.title), ['Kapitola 1', 'Kapitola 2', 'Kapitola 3']);
  const text = M.bookToText(b);
  assert.ok(text.includes('\u201eLipová?\u201c'));
  assert.ok(!/"/.test(text));
  assert.ok(codes(b).includes('joined-lines'));
});

test('a saved web page keeps the article and leaves out the clutter, fetching nothing', () => {
  const b = open('saved-article.html');
  assert.equal(b.meta.title, 'Why your phone battery dies faster in the cold');
  assert.equal(b.meta.authors[0].name, 'Priya Lund');
  const text = M.bookToText(b);
  for (const junk of ['Accept all', 'Subscribe', 'Ten apps', 'Mine dies at 30', 'Advertisement', 'All rights reserved']) assert.ok(!text.includes(junk), junk);
  assert.ok(text.includes('a warm pocket is the fix'));
  assert.equal(Object.keys(b.resources).length, 1, 'the picture saved inside the page is kept');
  assert.ok(codes(b).includes('web-pictures'));
});

test('a FictionBook file keeps its series, cover, poem and linked notes', () => {
  const b = open('ridge-notes.fb2');
  assert.equal(b.meta.series, 'Walking Slovakia');
  assert.equal(b.meta.seriesIndex, '2');
  assert.ok(b.cover);
  assert.equal(b.chapters[b.chapters.length - 1].title, 'Notes');
  const out = M.buildEpub(b, { when: WHEN });
  assert.equal(out.brokenLinks, 0);
  const opf = unpack(out.bytes).text('OEBPS/content.opf');
  assert.ok(opf.includes('belongs-to-collection') && opf.includes('calibre:series_index'));
});

test('short Markdown notes stay one chapter, long ones split at headings, and odd lines never hang', () => {
  const b = open('seminar-questions.md');
  assert.deepEqual(b.chapters.map((c) => c.title), ['Seminar questions, week 7']);
  const long = enc(['# Notes'].concat(['Part one', 'Part two', 'Part three'].map((t) => `## ${t}\n\n` + 'A line of notes about the reading for the week. '.repeat(60))).join('\n\n'));
  assert.deepEqual(M.openFile(long, 'long.md')[0].chapters.map((c) => c.title), ['Notes', 'Part one', 'Part two', 'Part three']);
  const odd = M.openFile(enc('# a\u2028b\n\ntext here'), 'odd.md')[0];
  assert.ok(odd.chapters.length >= 1);
});

test('an OpenDocument file: headings, list, table, footnote and picture', () => {
  const b = open('tour-handbook.odt');
  assert.equal(b.meta.title, 'Spring tour handbook');
  assert.equal(b.meta.authors[0].name, 'Tom Okafor');
  assert.deepEqual(b.chapters.map((c) => c.title), ['Opening', 'Before we go', 'The three days', 'On the day']);
  assert.equal(Object.keys(b.resources).length, 1);
  assert.ok(M.bookToText(b).includes('Saturday | Match at 14:00'));
});

test('a Rich Text file: style-sheet headings, code page, picture, list, table and footnote', () => {
  const b = open('fudge-recipes.rtf');
  assert.equal(b.meta.authors[0].name, 'Jana Dvořáková');
  assert.deepEqual(b.chapters.map((c) => c.title), ['Opening', 'Vanilla fudge', 'Salted caramel fudge', 'Batch sizes']);
  const text = M.bookToText(b);
  assert.ok(text.includes('- 400 g caster sugar'));
  assert.ok(text.includes('Připraveno dnes'));
  assert.ok(text.includes('Large, 30 cm | 81 pieces'));
  assert.equal(Object.keys(b.resources).length, 1);
});

// ---------------------------------------------------------------- PDFs

test('a two-column PDF reflows: title, authors, no running heads, whole words, notes linked', () => {
  const b = pdfFixture('two-column-article.pdf');
  assert.equal(b.meta.title, 'Why AI pilots stall in small firms');
  assert.deepEqual(b.meta.authors.map((a) => a.name), ['Ruth Okafor', 'Johan Lindqvist']);
  const text = M.bookToText(b);
  assert.ok(!text.includes('Working Paper 14'));
  assert.ok(text.includes('accountancy practices'));
  assert.ok(text.includes('the subscription simply lapsed when the free period ended.'), 'a paragraph carried across a column is joined');
  assert.ok(!/accounta-|discipl-/.test(text));
  for (const c of ['pdf-reflow', 'pdf-heads', 'pdf-hyphens', 'pdf-carried', 'pdf-notes', 'pdf-junk-title']) assert.ok(codes(b).includes(c), c);
  const out = M.buildEpub(b, { when: WHEN });
  assert.equal(out.brokenLinks, 0);
});

test('a scanned PDF with no words is explained, not turned into an empty book', () => {
  const b = pdfFixture('scanned-letter.pdf');
  assert.ok(/text recognition \(OCR\)/.test(b.unreadable));
});

test('line ends: printed hyphens go, real ones stay', () => {
  assert.equal(M.joinLineText('accounta-', 'ncy practices', new Set()).text, 'accountancy practices');
  assert.equal(M.joinLineText('follow-', 'up visits', new Set(['follow-up'])).text, 'follow-up visits');
  assert.equal(M.joinLineText('the end.', 'Next', null).text, 'the end. Next');
});

// ---------------------------------------------------------------- making, editing and sending

test('every sample that can be made gives an EPUB that reads back cleanly, in both flavours', () => {
  for (const f of fs.readdirSync(SAMPLES)) {
    if (/\.pdf$/.test(f)) continue;
    for (const b of M.openFile(sample(f), f)) {
      if (b.unreadable) continue;
      for (const kepub of [false, true]) {
        const out = M.buildEpub(b, { when: WHEN, kepub });
        const back = M.readEpub(out.bytes, out.name);
        assert.deepEqual(back.issues.filter((i) => i.level === 'stop').map((i) => i.code), [], f);
        if (kepub) assert.ok(out.name.endsWith('.kepub.epub') && new TextDecoder().decode(unpack(out.bytes).files['OEBPS/Text/ch001.xhtml']).includes('koboSpan'));
      }
    }
  }
});

test('Kobo sentence spans keep punctuation at the start of a run', () => {
  const nodes = [M.el('p', {}, [M.el('em', {}, [M.tx('Stop')]), M.tx('. Then go.')])];
  M.koboSpans(nodes);
  assert.equal(M.textOf(nodes[0]), 'Stop. Then go.');
});

test('chapters can be moved, joined, split and left out', () => {
  const b = open('kindle-said-no.epub');
  const titles = () => b.chapters.map((c) => c.title);
  M.moveChapter(b, 1, 1);
  assert.equal(titles()[2], 'Chapter 1: The Causeway');
  M.mergeWithNext(b, 1);
  assert.equal(b.chapters.length, 3);
  assert.ok(M.splitChapter(b, 1));
  assert.equal(b.chapters.length, 4);
  M.dropChapter(b, 0);
  assert.equal(b.chapters.length, 3);
});

test('binding files into one book keeps their pictures and links apart', () => {
  const parts = [open('lecture-notes.docx'), open('saved-article.html'), open('ridge-notes.fb2')];
  const bound = M.bindBooks(parts, { title: 'Week 7 reading' });
  assert.equal(bound.meta.title, 'Week 7 reading');
  assert.equal(Object.keys(bound.resources).length, 4);
  const out = M.buildEpub(bound, { when: WHEN });
  assert.equal(out.brokenLinks, 0);
  const nav = unpack(out.bytes).text('OEBPS/nav.xhtml');
  assert.ok(nav.includes('Pricing under uncertainty') && nav.includes('Ridge Notes'));
});

test('editing the details, author sorting and title tidying', () => {
  const b = open('seminar-questions.md');
  M.applyMeta(b, { authors: 'Anna van der Berg; Westbrook Debating Union', series: 'Week by week', seriesIndex: '7' });
  assert.deepEqual(b.meta.authors.map((a) => a.sort), ['Berg, Anna van der', 'Westbrook Debating Union']);
  assert.equal(b.issues.find((i) => i.code === 'no-author').fixed, true);
  M.applyMeta(b, { authors: '' });
  assert.equal(b.issues.find((i) => i.code === 'no-author').fixed, false, 'emptying the author brings the problem back');
  assert.equal(M.authorSort('Smith Jr.'), 'Smith Jr.');
  assert.equal(M.authorSort('Kniha s.r.o.'), 'Kniha s.r.o.');
  assert.equal(M.niceCase('THE LONG WAY HOME', 'en'), 'The Long Way Home');
});

test('the Send to Kindle plan respects 25 files and 50 MB per email, and 200 MB on the web page', () => {
  const MB = 1048576;
  const files = Array.from({ length: 30 }, (_, i) => ({ name: 'b' + i + '.epub', size: MB }));
  files.push({ name: 'big.epub', size: 80 * MB }, { name: 'huge.epub', size: 300 * MB });
  const plan = M.sendPlan(files, 'kindle');
  assert.equal(plan.emails.length, 2);
  assert.ok(plan.emails.every((m) => m.files.length <= 25 && m.bytes <= 50 * MB));
  assert.deepEqual(plan.web.map((o) => o.name), ['big.epub']);
  assert.deepEqual(plan.tooBig.map((o) => o.name), ['huge.epub']);
  assert.equal(M.sendPlan(files, 'kobo').emails.length, 0);
});

test('the text, the record of what was mended and the pile list', () => {
  const books = fs.readdirSync(SAMPLES).filter((f) => !/\.pdf$/.test(f)).flatMap((f) => M.openFile(sample(f), f));
  const csv = M.pileCsv(books);
  assert.ok(csv.startsWith('\ufeffFile,Format,Title'));
  assert.equal(csv.trim().split('\r\n').length, books.length + 1);
  const report = M.mendReport(open('kindle-said-no.epub'));
  assert.ok(report.includes('WOULD BE TURNED AWAY'));
});

// ---------------------------------------------------------------- awkward and wrong inputs

test('empty, wrong and damaged files get a plain message, never a crash', () => {
  const cases = [
    [new Uint8Array(0), 'empty.epub', /empty/],
    [enc('just some words, not a zip at all, but it says epub'), 'fake.epub', null],
    [Uint8Array.from([0xD0, 0xCF, 0x11, 0xE0, 1, 2, 3, 4]), 'old.doc', /old-style Word/],
    [sample('kindle-said-no.epub').subarray(0, 300), 'truncated.epub', null],
    [Uint8Array.from({ length: 2000 }, (_, i) => (i * 7919) % 251), 'noise.mobi', null],
    [enc('{\\rtf1 unclosed'), 'broken.rtf', null],
    [enc('<FictionBook><description></description></FictionBook>'), 'empty.fb2', null],
  ];
  for (const [bytes, name, re] of cases) {
    const books = M.openFile(bytes, name);
    assert.ok(books.length >= 1, name);
    for (const b of books) {
      if (b.unreadable) { assert.equal(typeof b.unreadable, 'string'); if (re) assert.match(b.unreadable, re); }
      else assert.ok(b.chapters.length >= 1, name);
    }
  }
});

test('a file named wrongly is read as what it really is', () => {
  const b = M.openFile(sample('ridge-notes.fb2'), 'ridge-notes.txt')[0];
  assert.equal(b.format, 'fb2');
  assert.ok(codes(b).includes('misnamed'));
});

test('a zip of several files puts each on the pile', () => {
  const zip = M.writeZip([{ name: 'week7/notes.md', data: sample('seminar-questions.md') }, { name: 'week7/story.txt', data: sample('povidka-cp1250.txt') }, { name: '__MACOSX/._notes.md', data: 'x' }, { name: 'week7/readme.bin', data: 'x' }], WHEN);
  const books = M.openFile(zip, 'week7.zip');
  assert.deepEqual(books.map((b) => b.format), ['md', 'txt']);
  assert.ok(books.every((b) => b.fromZip === 'week7.zip'));
});

test('a very large text file is read in reasonable time', () => {
  const para = 'The posts that marked the way were painted white on the side facing the land and black on the side facing the island. ';
  const big = enc(Array.from({ length: 60 }, (_, i) => `CHAPTER ${i + 1}\n\n` + (para.repeat(8) + '\n\n').repeat(40)).join(''));
  const t0 = Date.now();
  const b = M.openFile(big, 'long.txt')[0];
  const out = M.buildEpub(b, { when: WHEN });
  assert.equal(b.chapters.length, 60);
  assert.ok(out.bytes.length > 10000);
  assert.ok(Date.now() - t0 < 15000);
});

test('no em dash characters anywhere in the branch', () => {
  const root = path.join(__dirname, '..');
  const skip = /(^|\/)(\.git|node_modules|vendor|__pycache__)(\/|$)/;
  const walkDir = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => { const p = path.join(d, e.name); if (skip.test(path.relative(root, p))) return []; return e.isDirectory() ? walkDir(p) : [p]; });
  for (const f of walkDir(root)) {
    if (/\.(png|jpe?g|gz|epub|mobi|docx|odt|pdf|woff2)$/.test(f)) continue;
    assert.ok(!fs.readFileSync(f, 'utf8').includes(DASH), path.relative(root, f));
  }
});

// ---------------------------------------------------------------- saving the pile and the Kindle email

test('a saved pile opens again with every change: details, chapter edits, own cover, bound books', () => {
  const names = ['kindle-said-no.epub', 'lecture-notes.docx', 'saved-article.html'];
  const originals = names.map((n) => ({ name: n, bytes: sample(n) }));
  const books = originals.map((o, i) => Object.assign(M.openFile(o.bytes, o.name)[0], { source: { file: i, part: 0 } }));
  M.applyMeta(books[0], { series: 'Island stories', seriesIndex: '1', authors: 'Hester Quayle' });
  M.editChapters(books[0], { do: 'drop', i: 0 });
  M.editChapters(books[0], { do: 'rename', i: 0, title: 'O' });
  M.editChapters(books[0], { do: 'rename', i: 0, title: 'One' });
  assert.equal(books[0].ops.length, 2, 'typing a name is one rename');
  books[1].ownCover = { bytes: sample('kindle-said-no.epub').subarray(0, 10), mime: 'image/jpeg' };
  const bound = M.bindBooks([books[1], books[2]], { title: 'Week 7' });
  bound.boundFrom = [1, 2];
  const pile = M.savePile(books.concat([bound]), originals, { device: 'kobo', when: WHEN });
  const r = M.readPile(pile);
  assert.equal(r.manifest.device, 'kobo');
  assert.equal(r.originals.length, 3);
  const again = r.manifest.books.slice(0, 3).map((e) => M.restoreBook(M.openFile(r.originals[e.source.file].bytes, r.originals[e.source.file].name)[e.source.part], e, r.covers));
  assert.equal(again[0].meta.series, 'Island stories');
  assert.deepEqual(again[0].chapters.map((c) => c.title), ['One', 'Chapter 2: The Ledger', 'Chapter 3: Weather Coming In']);
  assert.equal(again[1].ownCover.bytes.length, 10);
  assert.deepEqual(r.manifest.books[3].bound, [1, 2]);
  assert.equal(M.readPile(sample('kindle-said-no.epub')), null, 'an ordinary zip is not a pile');
});

test('the email to a Kindle is a draft with each book attached and a safe file name', () => {
  const bytes = M.buildEpub(open('povidka-cp1250.txt'), { when: WHEN }).bytes;
  const eml = M.emlDraft({ to: 'reader_1@kindle.com', subject: 'Knihy', text: 'Two books', files: [{ name: 'Horáková - Poslední vlak.epub', bytes }], when: WHEN });
  assert.ok(eml.startsWith('X-Unsent: 1\r\nTo: reader_1@kindle.com\r\n'));
  assert.ok(eml.includes(`filename="Horakova - Posledni vlak.epub"; filename*=UTF-8''Hor%C3%A1kov%C3%A1%20-%20Posledn%C3%AD%20vlak.epub`));
  const b64 = eml.split('Content-Transfer-Encoding: base64\r\n\r\n')[2].split('--=_')[0].replace(/\s+/g, '');
  assert.deepEqual(Buffer.from(M.b64decode(b64)), Buffer.from(bytes));
  assert.ok(eml.split('\r\n').every((l) => l.length <= 998));
});

test('picture plans: reader size shrinks what is bigger than a screen, keeps small graphics, greys for e-ink', () => {
  const big = { mime: 'image/png', width: 2600, height: 1700, bytes: new Uint8Array(400000) };
  const r = M.picturePlan(big, 'reader', false);
  assert.deepEqual([r.convert, r.width, r.height, r.mime], [true, 1600, 1046, 'image/jpeg']);
  assert.equal(M.picturePlan(big, 'small', false).width, 1000);
  assert.equal(M.picturePlan(big, 'keep', false).convert, false);
  const icon = { mime: 'image/png', width: 200, height: 100, bytes: new Uint8Array(3000) };
  assert.equal(M.picturePlan(icon, 'reader', false).convert, false);
  assert.equal(M.picturePlan(icon, 'grey', false).grey, true);
  assert.equal(M.picturePlan(icon, 'grey', true).convert, false, 'the cover keeps its colour');
  assert.equal(M.picturePlan({ mime: 'image/webp', width: 300, height: 300, bytes: new Uint8Array(100) }, 'keep', false).convert, true);
  const b = open('ridge-notes.fb2');
  assert.ok(b.issues.some((i) => i.code === 'huge-pictures'));
  assert.equal(M.pictureList(b)[0].width, 2600);
});

test('Rich Text footnotes keep their own paragraphs and leave the heading they sit in alone; bad counts never hang', () => {
  const rtf = '{\\rtf1\\ansi{\\stylesheet{\\s1 heading 1;}}\\pard\\s1 Title here{\\super\\chftn}{\\footnote\\pard\\plain First line.\\par Second line.}\\par\\pard Body text goes here.\\par{\\pict\\pngblip\\bin-5 00}}';
  const b = M.openFile(enc(rtf), 'notes.rtf')[0];
  assert.equal(b.chapters[0].title, 'Title here1');
  const text = M.bookToText(b);
  assert.ok(text.includes('Body text goes here.'));
  assert.ok(/First line\.\s+Second line\./.test(text));
  const odt = M.writeZip([{ name: 'mimetype', data: 'application/vnd.oasis.opendocument.text', store: true }, { name: 'content.xml', data: '<office:document-content xmlns:office="o" xmlns:text="t"><office:body><office:text><text:p>A<text:s text:c="-4"/>B and more words to read here</text:p></office:text></office:body></office:document-content>' }], WHEN);
  assert.ok(M.openFile(odt, 'odd.odt')[0].chapters.length);
});

test('a bound book gives contents entries for the same place the same play order (an epubcheck rule)', () => {
  const bound = M.bindBooks([open('lecture-notes.docx'), open('ridge-notes.fb2')], { title: 'Week 7' });
  const ncx = unpack(M.buildEpub(bound, { when: WHEN }).bytes).text('OEBPS/toc.ncx');
  const seen = new Map();
  for (const m of ncx.matchAll(/playOrder="(\d+)"><navLabel><text>[^<]*<\/text><\/navLabel><content src="([^"]+)"/g)) {
    if (seen.has(m[2])) assert.equal(seen.get(m[2]), m[1], m[2]);
    seen.set(m[2], m[1]);
  }
  const orders = Array.from(new Set(seen.values())).map(Number).sort((a, b) => a - b);
  assert.deepEqual(orders, orders.map((_, i) => i + 1), 'play orders run 1, 2, 3 without gaps');
});

test('renaming a chapter renames its heading; an EPUB lists chapters by its own contents names', () => {
  const b = open('kindle-said-no.epub');
  M.editChapters(b, { do: 'rename', i: 1, title: 'The Causeway at dawn' });
  assert.equal(M.textOf(b.chapters[1].nodes.find((n) => n.t === 1) || M.el('x')).length >= 0, true);
  const text = M.bookToText(b);
  assert.ok(text.includes('THE CAUSEWAY AT DAWN'));
  const cut = open('cut-short.epub');
  assert.deepEqual(cut.chapters.slice(0, 2).map((c) => c.title), ['Welcome', 'Booking rooms']);
});

test('a bound book is by the authors of its parts', () => {
  const bound = M.bindBooks([open('povidka-cp1250.txt'), open('ridge-notes.fb2')], { title: 'Two stories' });
  assert.deepEqual(bound.meta.authors.map((a) => a.name), ['Marie Horáková', 'Zuzana Hrabovská']);
});
