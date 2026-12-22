'use strict';
// Tests for Carbon copy's model, loaded from app/index.html so they test
// exactly what ships. Run with: node --test tests/
//
// Expected values come from the sample writers (samples/writers.py and
// samples/make_samples.py, run through python3), from Node's own zlib and
// crypto, from the published specifications, or are worked out by hand in the test.

const test = require('node:test');
const { describe, before } = test;
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const zlib = require('node:zlib');
const H = require('./helpers.js');
const { bytes, text, crlf, sampleBytes } = H;

const { CC, mod } = H.evaluateModel(H.modelSource());
const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const iso = ms => (ms === null ? null : new Date(ms).toISOString());
const eml = s => CC.messageFromMime(bytes(crlf(s)));
const notes = m => m.notes.map(n => n.code);
const visible = m => CC.visibleAttachments(m).map(a => a.name);

// Parsed samples, read once (tests that change a message read their own copy).
const cache = new Map();
function read(rel) {
  if (!cache.has(rel)) cache.set(rel, CC.readFile(rel.split('/').pop(), sampleBytes(rel)));
  return cache.get(rel);
}
const readFresh = rel => CC.readFile(rel.split('/').pop(), sampleBytes(rel));
const first = async rel => (await read(rel)).messages[0];

// What the sample generator put into the files, as sizes and SHA-256 digests.
let REF = null;
before(() => {
  REF = H.pythonJson(H.PY_PREFIX + `import make_samples as M
def h(b): return {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()}
print(json.dumps({"inventory": h(M.INVENTORY_PDF), "deposit": h(M.DEPOSIT_PDF), "meters": h(M.METERS_CSV),
  "agreement": h(M.AGREEMENT_PDF), "invoice": h(M.INVOICE_PDF), "faktura": h(M.FAKTURA_PDF), "logo": h(M.LOGO),
  "budget7": h(M.budget_csv(6)), "checkoutRtf": M.CHECKOUT_RTF.decode("cp1252")}))`);
});
const needRef = t => { if (!REF) { t.skip('python3 and the sample writers are needed for reference values'); return false; } return true; };

// ---------------------------------------------------------------------------
describe('loading the shipped model', () => {
  test('app/index.html holds the model built from src/model, in file name order', () => {
    assert.equal(H.modelSource(), H.expectedModelSource(), 'app/index.html is stale: run python3 tools/build_app.py');
  });
  test('the model block sets module.exports and returns the API', () => {
    assert.equal(mod.exports, CC);
    for (const k of ['readFile', 'sniff', 'readMbox', 'readMsg', 'readTnef', 'MboxScanner', 'messageFromMime', 'decompressRtf',
      'rtfConvert', 'sanitiseHtml', 'frameDoc', 'writeZip', 'listZip', 'exportEml', 'exportMbox', 'planAttachments', 'csvIndex',
      'recordHtml', 'archiveHtml', 'groupKeys', 'summarise']) assert.equal(typeof CC[k], 'function', k);
    assert.deepEqual(CC.SCHEMES, ['by-sender', 'by-month', 'by-message', 'flat']);
  });
});

// ---------------------------------------------------------------------------
describe('bytes: base64, quoted-printable, CRC-32 and SHA-256', () => {
  test('base64Decode skips line breaks, spaces and tabs and accepts missing padding', () => {
    const r = CC.base64Decode('SGVs\r\nbG8s\n IHdv\tcmxk');
    assert.equal(text(r.bytes), 'Hello, world');
    assert.equal(r.damaged, false);
    assert.equal(text(CC.base64Decode('YQ').bytes), 'a');
    assert.equal(text(CC.base64Decode('YWI').bytes), 'ab');
    assert.equal(text(CC.base64Decode('aGk=aGk=').bytes), 'hihi', 'chunks joined after padding');
    assert.equal(text(CC.base64Decode(bytes('aGk-_w')).bytes.subarray(0, 2)), 'hi', 'URL-safe alphabet');
  });
  test('base64Decode keeps going past damaged characters and flags them', () => {
    const r = CC.base64Decode('SGVs!!bG8=');
    assert.equal(text(r.bytes), 'Hello');
    assert.equal(r.damaged, true);
    const cut = CC.base64Decode('SGVsbG8gd');
    assert.equal(cut.leftover, true, 'a lone trailing character means the data stopped part-way');
  });
  test('base64Decode agrees with Buffer on random data wrapped and spaced at random', () => {
    const r = H.rng(1);
    for (let k = 0; k < 200; k++) {
      const data = H.randomBytes(k + 10, Math.floor(r() * 300));
      let s = Buffer.from(data).toString('base64');
      if (r() < 0.5) s = s.replace(/=+$/, '');
      let w = '';
      for (const ch of s) { w += ch; if (r() < 0.05) w += ['\r\n', '\n', ' ', '\t'][Math.floor(r() * 4)]; }
      const d = CC.base64Decode(w);
      assert.equal(H.hex(d.bytes), H.hex(data));
      assert.equal(d.damaged, false);
    }
  });
  test('base64Encode matches Buffer and wraps at the given line length with CRLF', () => {
    for (let n = 0; n < 100; n++) {
      const data = H.randomBytes(n, n);
      assert.equal(CC.base64Encode(data), Buffer.from(data).toString('base64'));
    }
    const data = H.randomBytes(5, 1000);
    const wrapped = CC.base64Encode(data, 76);
    const lines = wrapped.split('\r\n');
    assert.ok(lines.every(l => l.length <= 76) && lines.slice(0, -1).every(l => l.length === 76));
    assert.ok(!/[\r\n]/.test(wrapped.replace(/\r\n/g, '')), 'only CRLF line breaks');
    assert.equal(lines.join(''), Buffer.from(data).toString('base64'));
  });
  test('qpDecode handles soft breaks (CRLF and LF), lower-case hex and stray equals signs', () => {
    const q = s => text(CC.qpDecode(bytes(s)));
    assert.equal(q('Caf=C3=A9 =\r\nau lait'), 'Caf\u00e9 au lait');
    assert.equal(q('soft =\nLF break'), 'soft LF break');
    assert.equal(q('spaces before the break = \t\r\nthen'), 'spaces before the break then');
    assert.equal(q('lower =c3=a9'), 'lower \u00e9');
    assert.equal(q('2+2=4 and a=b, =zz'), '2+2=4 and a=b, =zz');
    assert.equal(q('=3D=3d'), '==');
    assert.equal(q('hard\r\nbreak'), 'hard\r\nbreak');
    assert.equal(q('ends with ='), 'ends with ');
  });
  test('crc32 matches zlib and the standard check value, and chains through its seed', () => {
    assert.equal(CC.crc32(bytes('123456789')), 0xCBF43926);
    assert.equal(CC.crc32(new Uint8Array(0)), 0);
    for (const n of [1, 7, 64, 1000, 65537]) {
      const d = H.randomBytes(n, n);
      if (typeof zlib.crc32 === 'function') assert.equal(CC.crc32(d), zlib.crc32(d));
      assert.equal(CC.crc32(d.subarray(n >> 1), CC.crc32(d.subarray(0, n >> 1))), CC.crc32(d));
    }
  });
  test('sha256 matches node:crypto at the padding boundaries and on 1 MB', () => {
    for (const n of [0, 1, 55, 56, 57, 63, 64, 65, 119, 120, 127, 128, 1000]) {
      const d = H.randomBytes(100 + n, n);
      assert.equal(CC.sha256(d), sha(d), 'length ' + n);
    }
    const big = H.randomBytes(42, 1 << 20);
    assert.equal(CC.sha256(big), sha(big));
    assert.equal(CC.sha256(new Uint8Array(0)), 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855');
  });
});

// ---------------------------------------------------------------------------
describe('decodeText', () => {
  const B = a => Uint8Array.from(a);
  test('declared character sets decode with the right tables', () => {
    assert.deepEqual(CC.decodeText(bytes('\u017e\u20ac'), 'UTF-8'), { text: '\u017e\u20ac', charset: 'utf-8', note: null });
    assert.equal(CC.decodeText(B([0x9E, 0x80, 0x8A]), 'windows-1250').text, '\u017e\u20ac\u0160');
    assert.equal(CC.decodeText(B([0x9E, 0x80]), 'cp1250').text, '\u017e\u20ac', 'alias');
    assert.equal(CC.decodeText(B([0xBE, 0xB9, 0xA9]), 'iso-8859-2').text, '\u017e\u0161\u0160');
    assert.equal(CC.decodeText(B([0xBE]), '"latin2"').text, '\u017e', 'quoted alias');
    assert.equal(CC.decodeText(B([0xC4, 0xE3, 0xBA, 0xC3]), 'gb2312').text, '\u4f60\u597d');
  });
  test('UTF-7 decodes the RFC 2152 examples', () => {
    assert.equal(CC.decodeText(bytes('Hi Mom -+Jjo--!'), 'utf-7').text, 'Hi Mom -\u263a-!');
    assert.equal(CC.decodeText(bytes('A+ImIDkQ.'), 'UTF-7').text, 'A\u2262\u0391.');
    assert.equal(CC.decodeText(bytes('Item 3 is +AKM-1, 1 +- 1'), 'utf-7').text, 'Item 3 is \u00a31, 1 + 1');
  });
  test('UTF-8 declared but not valid falls back to Windows-1252 with a note', () => {
    assert.deepEqual(CC.decodeText(B([0x63, 0x61, 0x66, 0xE9]), 'utf-8'), { text: 'caf\u00e9', charset: 'windows-1252', note: 'wrong-charset' });
  });
  test('no character set: ASCII, valid UTF-8, and 8-bit text with a note', () => {
    assert.deepEqual(CC.decodeText(bytes('plain'), ''), { text: 'plain', charset: 'us-ascii', note: null });
    assert.deepEqual(CC.decodeText(bytes('caf\u00e9'), undefined), { text: 'caf\u00e9', charset: 'utf-8', note: null });
    assert.deepEqual(CC.decodeText(B([0xA3, 0x35]), null), { text: '\u00a35', charset: 'windows-1252', note: 'no-charset' });
  });
  test('UTF-16 follows its byte order mark (RFC 2781)', () => {
    assert.equal(CC.decodeText(B([0xFF, 0xFE, 0x41, 0, 0x42, 0]), 'utf-16').text, 'AB');
    assert.equal(CC.decodeText(B([0xFE, 0xFF, 0, 0x41, 0, 0x42]), 'utf-16').text, 'AB');
  });
  test('an unknown character set keeps ASCII quietly and notes a guess for 8-bit text', () => {
    assert.equal(CC.decodeText(bytes('hello'), 'x-made-up').note, null);
    assert.deepEqual(CC.decodeText(B([0xE9]), 'x-made-up'), { text: '\u00e9', charset: 'windows-1252', note: 'unknown-charset' });
    assert.equal(CC.decodeText(bytes('\u00e9'), 'x-made-up').text, '\u00e9');
  });
});

// ---------------------------------------------------------------------------
describe('headers', () => {
  test('decodeWords: B and Q words, adjacent words joined, plain text kept', () => {
    assert.equal(CC.decodeWords('=?utf-8?q?caf=C3=A9_au_lait?='), 'caf\u00e9 au lait');
    assert.equal(CC.decodeWords('=?UTF-8?B?xb5sdcWlb3XEjWvDvQ==?='), '\u017elu\u0165ou\u010dk\u00fd');
    assert.equal(CC.decodeWords('=?utf-8?Q?a?=  \r\n =?utf-8?Q?b?= c =?utf-8?Q?d?='), 'ab c d');
    assert.equal(CC.decodeWords('Re: =?iso-8859-2?Q?P=F8=EDli=B9?= done'), 'Re: P\u0159\u00edli\u0161 done');
    assert.equal(CC.decodeWords('=?iso-8859-2?Q?=BE?= =?utf-8?Q?=C3=A9?='), '\u017e\u00e9', 'different sets, space still dropped');
    assert.equal(CC.decodeWords('no words here'), 'no words here');
    assert.equal(CC.decodeWords('=?utf-8?X?not-a-word?='), '=?utf-8?X?not-a-word?=');
  });
  test('decodeWords joins a multi-byte character split across two words', () => {
    assert.equal(CC.decodeWords('=?utf-8?B?4oI=?= =?utf-8?B?rA==?= rates'), '\u20ac rates');
    assert.equal(CC.decodeWords('=?utf-8?Q?=E2=82?=\r\n =?utf-8?Q?=AC?='), '\u20ac');
  });
  test('parseParams: quoted values, escapes and case', () => {
    const p = CC.parseParams('Attachment; FileName="a;b \\"c\\".pdf"; size=42');
    assert.equal(p.value, 'attachment');
    assert.deepEqual({ ...p.params }, { filename: 'a;b "c".pdf', size: '42' });
    assert.equal(CC.parseParams('multipart/mixed; boundary="----=_Part_1"').params.boundary, '----=_Part_1');
  });
  test('parseParams: RFC 2231 values with a character set, and continuations', () => {
    assert.equal(CC.parseParams("text/plain; name*=iso-8859-2'cs'%BElu%BBou%E8k%FD.txt").params.name, '\u017elu\u0165ou\u010dk\u00fd.txt');
    const c = CC.parseParams("attachment; filename*0*=utf-8''%C5%BElu; filename*1*=%C5%A5ou%C4; filename*2*=%8Dk%C3%BD; filename*3=\" k\u016f\u0148.txt\"");
    assert.equal(c.params.filename, '\u017elu\u0165ou\u010dk\u00fd k\u016f\u0148.txt');
  });
  test('parseParams: an extended value wins over a plain one, whichever comes first', () => {
    for (const v of ["attachment; filename*=utf-8''%E2%82%AC%20rates.pdf; filename=\"EUR rates.pdf\"",
      "attachment; filename=\"EUR rates.pdf\"; filename*=utf-8''%E2%82%AC%20rates.pdf",
      "attachment; filename=\"EUR rates.pdf\"; filename*0*=utf-8''%E2%82%AC; filename*1=\" rates.pdf\""]) {
      assert.equal(CC.parseParams(v).params.filename, '\u20ac rates.pdf', v);
    }
  });
  test('parseAddressList: quoted names with commas, comments, groups and encoded names', () => {
    const P = s => CC.parseAddressList(s);
    assert.deepEqual(P('"Moran, Ellis" <e.moran@x.example>, Ama Boateng <a@x.example>'),
      [{ name: 'Moran, Ellis', address: 'e.moran@x.example' }, { name: 'Ama Boateng', address: 'a@x.example' }]);
    assert.deepEqual(P('a.boateng@x.example (Ama Boateng, treasurer)'), [{ name: 'Ama Boateng, treasurer', address: 'a.boateng@x.example' }]);
    assert.deepEqual(P('Committee: s@x.example, "Ravi K" <r@x.example>;, j@x.example').map(a => a.address), ['s@x.example', 'r@x.example', 'j@x.example']);
    assert.deepEqual(P('undisclosed-recipients:;'), []);
    assert.deepEqual(P('=?utf-8?Q?Tereza_Dvo=C5=99=C3=A1kov=C3=A1?= <t@x.example>'), [{ name: 'Tereza Dvo\u0159\u00e1kov\u00e1', address: 't@x.example' }]);
    assert.deepEqual(P('=?gb2312?B?zfXAvA==?= <lan.wang@tutor.example.com>'), [{ name: '\u738b\u5170', address: 'lan.wang@tutor.example.com' }]);
    assert.deepEqual(P('bare@x.example'), [{ name: '', address: 'bare@x.example' }]);
    assert.deepEqual(P('<angle@x.example>'), [{ name: '', address: 'angle@x.example' }]);
    assert.deepEqual(P('Ellis Moran'), [{ name: 'Ellis Moran', address: '' }]);
    assert.deepEqual(P('"t@x.example" <t@x.example>'), [{ name: '', address: 't@x.example' }]);
    assert.deepEqual(P(''), []);
    assert.deepEqual(P(null), []);
  });
  test('parseAddressList keeps an escaped quote and brackets inside a quoted name', () => {
    assert.deepEqual(CC.parseAddressList('"Smith \\"(Bob)\\" Jones" <bob@x.example>'), [{ name: 'Smith "(Bob)" Jones', address: 'bob@x.example' }]);
  });
  test('parseDate: RFC 2822 with and without weekday, named zones, comments and spacing', () => {
    // "-0000" comes back as an offset of -0, which shows as +0000; compare it as 0.
    const D = s => { const d = CC.parseDate(s); return d && [iso(d.ms), d.offset + 0, d.guessed]; };
    const t = '2026-11-12T10:42:07.000Z';
    assert.deepEqual(D('Thu, 12 Nov 2026 10:42:07 +0000'), [t, 0, false]);
    assert.deepEqual(D('12 Nov 2026 11:42:07 +0100'), [t, 60, false]);
    assert.deepEqual(D('Thu, 12 Nov 2026 10:42:07 GMT'), [t, 0, false]);
    assert.deepEqual(D('Thu, 12 Nov 2026 05:42:07 EST'), [t, -300, false]);
    assert.deepEqual(D('Thu, 12 Nov 2026 11:42:07 BST'), [t, 60, false]);
    assert.deepEqual(D('Thu, 12 Nov 2026 10:42:07 +0000 (GMT Standard Time)'), [t, 0, false]);
    assert.deepEqual(D('Thu,  12  Nov  2026  10:42:07   -0000'), [t, 0, false]);
    assert.deepEqual(D('Thu, 12 Nov 2026 10:42:07'), [t, 0, true], 'no zone: read as UTC and marked guessed');
    assert.deepEqual(D('Thu, 12 Nov 2026 10:42:07 XYZ'), [t, 0, true]);
  });
  test('parseDate: two- and three-digit years, asctime and ISO forms', () => {
    const Y = s => new Date(CC.parseDate(s).ms).getUTCFullYear();
    assert.equal(Y('12 Nov 26 10:42 +0000'), 2026);
    assert.equal(Y('1 Jan 49 00:00 +0000'), 2049);
    assert.equal(Y('1 Jan 50 00:00 +0000'), 1950);
    assert.equal(Y('1 Jan 98 00:00 +0000'), 1998);
    assert.equal(Y('1 Jan 107 00:00 +0000'), 2007);
    const a = CC.parseDate('Thu Nov 12 10:42:07 2026');
    assert.deepEqual([iso(a.ms), a.offset, a.guessed], ['2026-11-12T10:42:07.000Z', 0, true]);
    const b = CC.parseDate('Thu Nov 12 10:42:07 +0000 2026');
    assert.deepEqual([iso(b.ms), b.offset], ['2026-11-12T10:42:07.000Z', 0]);
    assert.equal(iso(CC.parseDate('2026-11-12T10:42:07Z').ms), '2026-11-12T10:42:07.000Z');
    const c = CC.parseDate('2026-11-12 11:42:07+01:00');
    assert.deepEqual([iso(c.ms), c.offset], ['2026-11-12T10:42:07.000Z', 60]);
  });
  test('parseDate: rubbish gives null', () => {
    for (const s of ['not a date', '', null, undefined, 'Thu, 32 Nov 2026 10:42:07 +0000', '12 Smarch 2026 10:00 +0000',
      'Thu, 12 Nov 2026 24:00:00 +0000', 'Thu, 12 Nov 2026 10:60:00 +0000']) assert.equal(CC.parseDate(s), null, String(s));
  });
  test('parseDate: a day past the end of its month is rubbish too', () => {
    assert.equal(CC.parseDate('Tue, 31 Feb 2026 10:00:00 +0000'), null);
    assert.equal(CC.parseDate('31 Apr 2026 10:00:00 +0000'), null);
  });
  test('rfc2822Date and localParts show the sender\u2019s clock and read back exactly', () => {
    const ms = Date.UTC(2026, 10, 12, 10, 42, 7);
    assert.equal(CC.rfc2822Date(ms, -300), 'Thu, 12 Nov 2026 05:42:07 -0500');
    assert.deepEqual(CC.localParts(ms, 330), { date: '2026-11-12', time: '16:12', seconds: '07', zone: '+0530' });
    const back = CC.parseDate(CC.rfc2822Date(ms, -300));
    assert.deepEqual([back.ms, back.offset], [ms, -300]);
  });
  test('parseHeaderText unfolds lines and skips a From_ line left at the top', () => {
    const h = CC.parseHeaderText('From someone@x.example Mon Jan  1 00:00:00 2024\r\nSubject: one\r\n two\r\nX-Tab:\tvalue \r\nsubject: second\r\n');
    assert.deepEqual(h.map(x => [x.name, x.lname, x.value]), [['Subject', 'subject', 'one two'], ['X-Tab', 'x-tab', 'value'], ['subject', 'subject', 'second']]);
  });
});

// ---------------------------------------------------------------------------
describe('MIME structure', () => {
  const NESTED = `From: "Halden & Rook" <news@haldenrook.example>
To: Ellis Moran <e.moran@student.harbourside.example>
Subject: Nested structure
Date: Tue, 1 Dec 2026 09:00:00 +0000
Message-ID: <nested1@haldenrook.example>
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="outer"

preamble, not shown
--outer
Content-Type: multipart/related; boundary="rel"; type="multipart/alternative"

--rel
Content-Type: multipart/alternative; boundary="alt"

--alt
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: quoted-printable

Plain version with =C2=A31,500.
--alt
Content-Type: text/html; charset=utf-8

<p>HTML version <img src="cid:Logo@x.example"></p>
--alt--

--rel
Content-Type: image/png
Content-Transfer-Encoding: base64
Content-ID: <Logo@x.example>
Content-Disposition: inline; filename="logo.png"

iVBORw0KGgo=
--rel
Content-Type: image/gif
Content-Transfer-Encoding: base64
Content-ID: <unused@x.example>

R0lGODlh
--rel--
--outer
Content-Type: application/pdf; name="=?utf-8?Q?wrong.pdf?="
Content-Disposition: attachment; filename*=utf-8''Smlouva%20%C4%8D.%204.pdf
Content-Transfer-Encoding: base64

JVBERi0xLjQK
--outer--
epilogue, not shown
`;
  test('mixed > related > alternative: both bodies, inline picture kept out of the file list', () => {
    const m = eml(NESTED);
    assert.equal(m.text, 'Plain version with \u00a31,500.');
    assert.match(m.html, /^<p>HTML version <img src="cid:Logo@x\.example"><\/p>/);
    assert.deepEqual(m.attachments.map(a => [a.name, a.type, a.cid, a.inline]), [
      ['logo.png', 'image/png', 'Logo@x.example', true], ['unused.gif', 'image/gif', 'unused@x.example', true],
      ['Smlouva \u010d. 4.pdf', 'application/pdf', '', false]]);
    assert.equal(text(m.attachments[2].data), '%PDF-1.4\n');
    assert.deepEqual(visible(m), ['unused.gif', 'Smlouva \u010d. 4.pdf'], 'a picture the HTML never shows stays a file');
    assert.deepEqual(notes(m), []);
    assert.equal(m.from.name, 'Halden & Rook');
  });
  test('message/rfc822 attachments become nested messages', () => {
    const m = eml(`From: Ellis <e@x.example>
Subject: Fwd: original
Date: Fri, 13 Nov 2026 15:42:07 +0000
Content-Type: multipart/mixed; boundary="m"

--m
Content-Type: text/plain

See attached.
--m
Content-Type: message/rfc822
Content-Disposition: attachment

From: Tom Ashdown <t.ashdown@haldenrook.example>
Subject: The original
Date: Thu, 12 Nov 2026 10:42:07 +0000
Content-Type: multipart/mixed; boundary="i"

--i
Content-Type: text/plain

Inner text.
--i
Content-Type: text/csv; name="inner.csv"
Content-Disposition: attachment; filename="inner.csv"

a,b
--i--
--m--
`);
    assert.equal(m.text, 'See attached.');
    const a = m.attachments[0];
    assert.equal(a.name, 'The original.eml');
    assert.equal(a.type, 'message/rfc822');
    assert.equal(a.nested.subject, 'The original');
    assert.equal(a.nested.from.address, 't.ashdown@haldenrook.example');
    assert.equal(a.nested.text, 'Inner text.');
    assert.deepEqual(a.nested.attachments.map(x => [x.name, text(x.data)]), [['inner.csv', 'a,b']]);
    assert.equal(iso(a.nested.dateMs), '2026-11-12T10:42:07.000Z');
  });
  test('the Takeout forward carries the sponsor\u2019s email as a nested message', async t => {
    const m = (await read('society-inbox.mbox')).messages.find(x => x.subject === 'Fwd: Sponsorship terms for 2027');
    const a = m.attachments.find(x => x.nested);
    assert.equal(a.name, 'Sponsorship terms.eml');
    assert.equal(a.nested.subject, 'Sponsorship terms for 2027 - draft for your committee');
    assert.deepEqual(visible(a.nested), ['Sponsorship agreement draft v3.pdf']);
    if (needRef(t)) assert.equal(CC.attachmentSha(CC.visibleAttachments(a.nested)[0]), REF.agreement.sha256);
  });
  test('a missing closing boundary is noted and the last part kept whole', async () => {
    const m = await first('awkward/no-end-boundary.eml');
    assert.ok(notes(m).includes('no-end-boundary'));
    assert.ok(notes(m).includes('wrong-charset'), 'the text says UTF-8 but is Latin-1');
    assert.match(m.text, /The caf\u00e9 booking for the social is confirmed/);
    assert.deepEqual(m.attachments.map(a => [a.name, a.size]), [['menu.txt', 43]]);
    assert.equal(text(m.attachments[0].data), 'Starters\r\nSoup of the day\r\nMains\r\nRisotto\r\n');
  });
  test('a base64 part that stops part-way with no closing boundary is flagged as cut short', () => {
    const m = eml('Subject: cut\nContent-Type: multipart/mixed; boundary="b"\n\n--b\nContent-Type: text/plain\n\nhello\n--b\nContent-Type: application/pdf; name="x.pdf"\nContent-Transfer-Encoding: base64\n\nJVBERi0xLjQKJ');
    assert.equal(m.flags.cutShort, true);
    assert.ok(notes(m).includes('cut-short'));
  });
  test('a boundary that never appears leaves the whole body readable', () => {
    const m = eml('Subject: lost\nDate: Tue, 1 Dec 2026 09:00:00 +0000\nContent-Type: multipart/mixed; boundary="nowhere"\n\nThe body is still here.\n--elsewhere\nand so is this.\n');
    assert.match(m.text, /The body is still here\.[\s\S]*and so is this\./);
    assert.deepEqual(notes(m), ['no-end-boundary'], 'the damage is noted');
  });
  test('multipart/signed: noted, text shown, signature hidden', async () => {
    const m = (await read('society-inbox.mbox')).messages.find(x => /^Your student email account/.test(x.subject));
    assert.equal(m.flags.signed, true);
    assert.ok(notes(m).includes('signed'));
    assert.match(m.text, /Your university email account will close on 31 July 2027/);
    assert.deepEqual(m.attachments.map(a => [a.name, a.hidden]), [['smime.p7s', true]]);
    assert.deepEqual(visible(m), []);
  });
  test('S/MIME enveloped data and PGP/MIME are recognised as encrypted', async () => {
    const m = await first('awkward/secure-message.eml');
    assert.equal(m.flags.encrypted, true);
    assert.deepEqual(notes(m), ['encrypted']);
    assert.deepEqual(m.attachments.map(a => [a.name, a.size, a.hidden]), [['smime.p7m', 600, true]]);
    assert.deepEqual(visible(m), []);
    const p = eml('Subject: pgp\nContent-Type: multipart/encrypted; protocol="application/pgp-encrypted"; boundary="e"\n\n--e\nContent-Type: application/pgp-encrypted\n\nVersion: 1\n--e\nContent-Type: application/octet-stream\n\n-----BEGIN PGP MESSAGE-----\nhQEMA\n-----END PGP MESSAGE-----\n--e--\n');
    assert.equal(p.flags.encrypted, true);
    assert.ok(notes(p).includes('encrypted'));
  });
  test('text/calendar parts become calendar events (sample invitation)', async () => {
    const m = (await read('society-inbox.mbox')).messages.find(x => /^Invitation: Case night briefing/.test(x.subject));
    assert.equal(m.calendar.length, 1);
    const e = m.calendar[0];
    assert.deepEqual([e.summary, e.location, e.organizer, e.method], ['Case night briefing', 'Library, room 3.12', 'Jonah Pryce', 'REQUEST']);
    assert.equal(e.start.ms, Date.UTC(2026, 10, 26, 18, 0, 0));
    assert.equal(e.end.ms, Date.UTC(2026, 10, 26, 19, 0, 0));
    assert.deepEqual(m.attachments.map(a => a.name), ['invite.ics'], 'the same invitation twice is kept once');
  });
  test('calendar parsing: escapes, folded lines, time zones and all-day events', () => {
    const ics = 'BEGIN:VCALENDAR\nMETHOD:REQUEST\nBEGIN:VEVENT\nSUMMARY:Budget review\\, round 2\nLOCATION:Room 3.12\\; level 3\n' +
      'DTSTART;TZID=Europe/London:20261210T140000\nDTEND;TZID=Europe/London:20261210T150000\nORGANIZER:mailto:a.boateng@x.example\n' +
      'END:VEVENT\nBEGIN:VEVENT\nSUMMARY:Holiday \n with folding\nDTSTART;VALUE=DATE:20261224\nEND:VEVENT\nEND:VCALENDAR\n';
    const m = eml('Subject: cal\nContent-Type: text/calendar; charset=utf-8; method=REQUEST\n\n' + ics);
    assert.equal(m.calendar.length, 2);
    const [a, b] = m.calendar;
    assert.deepEqual([a.summary, a.location, a.organizer], ['Budget review, round 2', 'Room 3.12; level 3', 'a.boateng@x.example']);
    assert.deepEqual([a.start.tzid, a.start.ms, a.start.local], ['Europe/London', null, Date.UTC(2026, 11, 10, 14, 0, 0)]);
    assert.deepEqual([b.summary, b.start.allDay], ['Holiday with folding', true]);
  });
  test('a uuencoded file inside plain text is taken out (Thunderbird sample and a binary one)', async () => {
    const m = (await read('awkward/old-laptop-thunderbird.mbox')).messages[4];
    assert.deepEqual(m.attachments.map(a => [a.name, a.type]), [['timetable.txt', 'text/plain']]);
    assert.equal(text(m.attachments[0].data), 'Mon 9-11 Accounting\nTue 14-16 Law\nWed 10-12 Statistics\n');
    assert.equal(m.text, 'Here is the timetable the old way.\n\n[timetable.txt taken out as a file]');
    assert.ok(notes(m).includes('uuencoded'));
    const data = H.randomBytes(9, 100);
    const lines = [];
    for (let i = 0; i < data.length; i += 45) {
      const chunk = Array.from(data.subarray(i, i + 45));
      let s = String.fromCharCode(32 + chunk.length);
      while (chunk.length % 3) chunk.push(0);
      for (let k = 0; k < chunk.length; k += 3) {
        const [x, y, z] = chunk.slice(k, k + 3);
        for (const v of [x >> 2, ((x & 3) << 4) | (y >> 4), ((y & 15) << 2) | (z >> 6), z & 63]) s += v ? String.fromCharCode(32 + v) : '`';
      }
      lines.push(s);
    }
    const u = eml('Subject: uu\n\nBefore.\n\nbegin 644 data.bin\n' + lines.join('\n') + '\n`\nend\n\nAfter.\n');
    assert.deepEqual(u.attachments.map(a => [a.name, a.type, H.hex(a.data)]), [['data.bin', 'application/octet-stream', H.hex(data)]]);
    assert.match(u.text, /^Before\.\n\n\[data\.bin taken out as a file\]\n\nAfter\.$/);
  });
  test('RFC 2231 and encoded-word file names (sample budget file and synthetic)', async t => {
    const m = (await read('society-inbox.mbox')).messages.find(x => x.subject === 'Budget update, week 7');
    assert.deepEqual(visible(m), ['Rozpo\u010det akce 7.csv']);
    if (needRef(t)) assert.equal(CC.attachmentSha(m.attachments[0]), REF.budget7.sha256);
    const w = eml('Subject: w\nContent-Type: multipart/mixed; boundary="b"\n\n--b\nContent-Type: text/plain\n\nx\n--b\nContent-Type: application/pdf; name="=?utf-8?B?xb5sdcWlb3XEjWvDvS5wZGY=?="\nContent-Transfer-Encoding: base64\n\nJVBERg==\n--b--\n');
    assert.deepEqual(w.attachments.map(a => a.name), ['\u017elu\u0165ou\u010dk\u00fd.pdf']);
  });
  test('damaged base64 is noted; the bounce report body is readable', async () => {
    const tb = (await read('awkward/old-laptop-thunderbird.mbox')).messages[6];
    assert.ok(notes(tb).includes('damaged-base64'));
    assert.deepEqual(tb.attachments.map(a => a.name), ['Reading list.pdf']);
    assert.equal(text(tb.attachments[0].data.subarray(0, 5)), '%PDF-');
    const bounce = (await read('society-inbox.mbox')).messages.find(x => x.subject === 'Undelivered Mail Returned to Sender');
    assert.match(bounce.text, /could not be delivered/);
  });
  test('character sets in the Takeout sample: ISO-8859-2 quoted-printable and GB2312 base64', async () => {
    const msgs = (await read('society-inbox.mbox')).messages;
    const cz = msgs.find(x => x.subject === 'Fotky z v\u00fdletu a p\u00e1tek');
    assert.match(cz.text, /pos\u00edl\u00e1m fotky z v\u00fdletu do Krkono\u0161/);
    assert.equal(cz.from.name, 'Tereza Dvo\u0159\u00e1kov\u00e1');
    const zh = msgs.find(x => x.subject === '\u4e0b\u5468\u7684\u4e2d\u6587\u8bfe');
    assert.match(zh.text, /^Ellis\u4f60\u597d/);
    assert.equal(zh.from.name, '\u738b\u5170');
    assert.deepEqual(notes(cz).concat(notes(zh)), []);
  });
  test('an HTML-only message gets a text version made from its HTML', () => {
    const m = eml('Subject: h\nContent-Type: text/html; charset=utf-8\n\n<p>Hello <b>there</b></p><p>Second</p>');
    assert.equal(m.bodyFrom, 'html');
    assert.equal(m.text, 'Hello there\n\nSecond');
  });
});

// ---------------------------------------------------------------------------
describe('mailboxes', () => {
  test('the Takeout sample: 90 messages with Gmail labels and threads', async () => {
    const r = await read('society-inbox.mbox');
    assert.equal(r.messages.length, 90);
    assert.equal(r.file.label, 'Google Takeout mailbox');
    const m = r.messages;
    assert.equal(m[0].subject, 'This week at the union: Winter market on the plaza and more', 'the first newsletter, 7 September');
    assert.equal(m.filter(x => /^Agenda for Thursday's committee meeting \(week \d+\)$/.test(x.subject)).length, 13);
    assert.equal(m.filter(x => /^New ticket sale: Case Night 2026/.test(x.subject)).length, 12);
    assert.equal(m.filter(x => x.labels.includes('Sent')).every(x => x.from.address === 'e.moran@student.harbourside.example'), true);
    assert.deepEqual(m.find(x => /^Deposit return/.test(x.subject)).labels, ['Inbox', 'Important', 'Unread']);
    assert.deepEqual(m.find(x => /^Sponsorship terms/.test(x.subject)).labels, ['Sponsors', 'Inbox', 'Important', 'Opened']);
    assert.ok(m.every(x => /^\d{19}$/.test(x.threadId) && x.labels.length > 0 && x.messageId));
    assert.ok(m.every((x, i) => x.source.index === i && x.format === 'mbox'));
    assert.ok(m.every((x, i) => i === 0 || x.dateMs >= m[i - 1].dateMs), 'the generator wrote them in date order');
  });
  test('mboxrd quoting is undone by one level and quoted labels are split correctly', () => {
    const box = crlf('From 1@xxx Mon Sep 21 09:05:00 +0000 2026\nX-GM-THRID: 1\nX-Gmail-Labels: "Work, urgent",Inbox,Opened\nFrom: a@x.example\nSubject: Quoting\nDate: Mon, 21 Sep 2026 09:05:00 +0000\n\n>From here on, plain.\n>>From the archive, quoted once.\n> From with a space stays.\n\nFrom 2@xxx Mon Sep 21 10:05:00 +0000 2026\nFrom: b@x.example\nSubject: Second\n\nSecond body.\n\n');
    const m = CC.readMbox(bytes(box), 'x.mbox');
    assert.equal(m.length, 2);
    assert.equal(m[0].text, 'From here on, plain.\n>From the archive, quoted once.\n> From with a space stays.');
    assert.deepEqual(m[0].labels, ['Work, urgent', 'Inbox', 'Opened']);
    assert.equal(m[1].subject, 'Second');
  });
  test('the Thunderbird sample: deleted flags, a body line that is not a separator, notes', async () => {
    const r = await read('awkward/old-laptop-thunderbird.mbox');
    const m = r.messages;
    assert.equal(m.length, 8);
    assert.equal(r.file.label, 'Thunderbird mailbox');
    assert.equal(r.file.deleted, 2);
    assert.deepEqual(m.map(x => !!x.flags.deleted), [false, false, false, true, false, false, false, true]);
    assert.equal(m[1].text, 'Hi,\n\nFrom the minutes: we agreed to meet on Tuesdays.\n\nSam');
    assert.equal(m[0].text, 'Welcome! Keys are at reception.\nFrom Monday the kitchen rota starts.');
    assert.deepEqual(notes(m[2]), ['no-charset']);
    assert.equal(m[2].text, 'Thanks for your order.\n\nTwo coffees: \u00a35.20\nCaf\u00e9 latte upgrade: \u00a30.40');
    assert.equal(m[5].dateRaw, '');
    assert.equal(iso(m[5].dateMs), '2020-03-07T10:11:12.000Z', 'no Date header: the From_ line date is used');
    assert.deepEqual(m.map(x => iso(x.dateMs).slice(0, 10)), ['2020-03-02', '2020-03-03', '2020-03-04', '2020-03-05', '2020-03-06', '2020-03-07', '2020-03-08', '2020-03-09']);
  });
  test('the cut-short sample: the last message is flagged, the rest match the full mailbox', async () => {
    const cut = (await read('awkward/cut-short.mbox')).messages;
    const full = (await read('society-inbox.mbox')).messages;
    const n = cut.length;
    assert.ok(n > 20 && n < full.length, 'about two fifths of the mailbox, cut mid-message');
    assert.equal(cut[n - 1].flags.cutShort, true);
    assert.ok(notes(cut[n - 1]).includes('cut-short'));
    assert.ok(cut.slice(0, n - 1).every(m => !m.flags.cutShort));
    assert.deepEqual(cut.slice(0, n - 1).map(m => CC.summarise(m)), full.slice(0, n - 1).map(m => CC.summarise(m)));
  });
  test('MboxScanner gives the same ranges fed in one go or in 1-byte, 7-byte and 4 KB chunks', () => {
    const synthetic = bytes('From a@x Mon Jan  1 00:00:00 2024\r\nSubject: one\r\n\r\nFrom the start\r\n\r\nFrom b@x Tue Jan  2 00:00:00 2024\nSubject: two\n\nbody\nFrom c@x Wed Jan  3 00:00:00 2024\n');
    for (const [name, data] of [['society-inbox.mbox', sampleBytes('society-inbox.mbox')], ['old-laptop-thunderbird.mbox', sampleBytes('awkward/old-laptop-thunderbird.mbox')],
      ['cut-short.mbox', sampleBytes('awkward/cut-short.mbox')], ['synthetic', synthetic]]) {
      const whole = new CC.MboxScanner();
      whole.push(data, 0);
      const want = whole.finish();
      for (const step of [1, 7, 4096]) {
        if (step === 1 && data.length > 50000) continue;
        const sc = new CC.MboxScanner();
        for (let o = 0; o < data.length; o += step) sc.push(data.subarray(o, Math.min(data.length, o + step)), o);
        assert.deepEqual(sc.finish(), want, name + ' in ' + step + '-byte chunks');
      }
    }
  });
  test('Apple Mail .emlx: byte count, flags and partial files', async () => {
    const r = await read('awkward/48213.emlx');
    const m = r.messages[0];
    assert.equal(r.file.label, 'Apple Mail message (.emlx)');
    assert.equal(m.subject, 'Training moves to Wednesday from January');
    assert.equal(iso(m.dateMs), '2026-12-10T18:02:00.000Z');
    assert.equal(m.text, 'Hi all,\n\nFrom 6 January training moves to Wednesday at 7pm on the back pitch.\n\nCoach');
    assert.equal(!!m.flags.deleted, false);
    const raw = sampleBytes('awkward/48213.emlx');
    const deleted = bytes(text(raw).replace('<integer>8590195713</integer>', '<integer>2</integer>'));
    assert.equal(CC.readEmlx(deleted, 'x.emlx').flags.deleted, true);
    assert.ok(notes(CC.readEmlx(raw, '48213.partial.emlx')).includes('emlx-partial'));
  });
});

// ---------------------------------------------------------------------------
describe('zips', () => {
  test('the Receipts export: listed, inflated and read as five messages labelled Receipts', async () => {
    const z = sampleBytes('awkward/Receipts export.zip');
    const l = CC.listZip(z);
    assert.equal(l.error, null);
    assert.deepEqual(l.entries.map(e => [e.name, e.method, e.encrypted, e.dir]), [['Receipts.mbox/Info.plist', 8, false, false], ['Receipts.mbox/mbox', 8, false, false]]);
    const e = l.entries[1];
    const data = await CC.zipEntryData(z, e);
    assert.equal(data.length, e.usize);
    const start = e.offset + 30 + Buffer.from(z).readUInt16LE(e.offset + 26) + Buffer.from(z).readUInt16LE(e.offset + 28);
    assert.equal(H.hex(data), H.hex(zlib.inflateRawSync(z.subarray(start, start + e.csize))));
    assert.equal(CC.crc32(data), Buffer.from(z).readUInt32LE(e.offset + 14), 'matches the CRC Python stored');
    const r = await read('awkward/Receipts export.zip');
    assert.equal(r.file.label, 'Zip of mail');
    assert.equal(r.messages.length, 5);
    assert.deepEqual(r.file.children.map(c => c.kind), ['mbox']);
    assert.ok(r.messages.every(m => m.labels.length === 1 && m.labels[0] === 'Receipts'));
    assert.deepEqual(r.messages.map(m => visible(m)[0]), ['Receipt 1.pdf', 'Receipt 2.pdf', 'Receipt 3.pdf', 'Receipt 4.pdf', 'Receipt 5.pdf']);
  });
  test('writeZip then listZip and zipEntryData round trip, with deflate and non-ASCII names', async () => {
    const files = [
      { path: 'Zpr\u00e1va/\u010de\u0161tina \u017e.txt', data: bytes('P\u0159\u00edli\u0161 \u017elu\u0165ou\u010dk\u00fd k\u016f\u0148. '.repeat(60)), ms: Date.UTC(2026, 11, 22, 10, 30, 14) },
      { path: 'small.txt', data: bytes('hi') },
      { path: 'picture.png', data: new Uint8Array(500).fill(7) },
      { path: '\u738b\u5170/\u8bfe.csv', data: H.randomBytes(3, 2000) },
    ];
    const zip = CC.concat(await CC.writeZip(files));
    const l = CC.listZip(zip);
    assert.equal(l.error, null);
    assert.deepEqual(l.entries.map(e => e.name), files.map(f => f.path));
    assert.deepEqual(l.entries.map(e => e.method), [8, 0, 0, 0], 'compressible text deflated; tiny, picture and random data stored');
    for (let i = 0; i < files.length; i++) {
      const e = l.entries[i];
      assert.equal(H.hex(await CC.zipEntryData(zip, e)), H.hex(files[i].data));
      const p = e.offset;
      assert.equal(Buffer.from(zip).readUInt32LE(p), 0x04034B50);
      assert.equal(Buffer.from(zip).readUInt16LE(p + 6) & 0x800, 0x800, 'names flagged as UTF-8');
      assert.equal(Buffer.from(zip).readUInt32LE(p + 14), CC.crc32(files[i].data));
      const start = p + 30 + Buffer.from(zip).readUInt16LE(p + 26) + Buffer.from(zip).readUInt16LE(p + 28);
      const raw = zip.subarray(start, start + e.csize);
      assert.equal(H.hex(e.method === 8 ? zlib.inflateRawSync(raw) : raw), H.hex(files[i].data));
    }
    const stored = CC.listZip(CC.concat(await CC.writeZip(files, { deflate: false })));
    assert.ok(stored.entries.every(e => e.method === 0));
    const empty = CC.listZip(CC.concat(await CC.writeZip([])));
    assert.deepEqual([empty.entries, empty.error], [[], null]);
  });
  test('a zip written by writeZip passes Python\u2019s zipfile check', async t => {
    const zip = CC.concat(await CC.writeZip([{ path: 'n\u00e1zev.txt', data: bytes('abc '.repeat(100)), ms: Date.UTC(2026, 11, 22, 10, 30, 14) }, { path: 'b.bin', data: H.randomBytes(4, 300) }]));
    const r = H.pythonJson(H.PY_PREFIX + 'import zipfile, io\nz = zipfile.ZipFile(io.BytesIO(base64.b64decode(sys.stdin.read())))\n' +
      'print(json.dumps({"bad": z.testzip(), "names": [i.filename for i in z.infolist()], "when": list(z.infolist()[0].date_time)}))', [], Buffer.from(zip).toString('base64'));
    if (!r) return t.skip('python3 is needed');
    assert.deepEqual(r, { bad: null, names: ['n\u00e1zev.txt', 'b.bin'], when: [2026, 12, 22, 10, 30, 14] });
  });
  test('a name without the UTF-8 flag is read in code page 437, the zip format\u2019s default', async () => {
    const zip = CC.concat(await CC.writeZip([{ path: 'CafX.eml', data: bytes('Subject: x\r\nFrom: a@x.example\r\n\r\nx') }], { deflate: false }));
    const b = Buffer.from(zip);
    for (let i = b.indexOf('CafX'); i >= 0; i = b.indexOf('CafX', i + 1)) b[i + 3] = 0x82;
    b.writeUInt16LE(0, 6);
    b.writeUInt16LE(0, b.indexOf(Buffer.from([0x50, 0x4B, 1, 2])) + 8);
    assert.deepEqual(CC.listZip(Uint8Array.from(b)).entries.map(e => e.name), ['Caf\u00e9.eml']);
  });
  test('zips that are not mail: Office documents, Outlook for Mac archives, locked and damaged zips', async () => {
    const docx = CC.concat(await CC.writeZip([{ path: '[Content_Types].xml', data: bytes('<Types/>') }, { path: 'word/document.xml', data: bytes('<w/>') }]));
    assert.equal((await CC.readFile('Minutes.docx', docx)).file.error.code, 'office');
    const olm = CC.concat(await CC.writeZip([{ path: 'Accounts/ellis/com.microsoft.__Messages/Inbox/message_1.xml', data: bytes('<email/>') }]));
    assert.equal((await CC.readFile('Archive.olm', olm)).file.error.code, 'olm');
    const locked = CC.concat(await CC.writeZip([{ path: 'a.eml', data: sampleBytes('deposit-reminder.eml') }], { deflate: false }));
    const cd = CC.listZip(locked).entries[0];
    const central = Buffer.from(locked).indexOf(Buffer.from([0x50, 0x4B, 0x01, 0x02]));
    locked[central + 8] |= 1;
    assert.equal(cd.encrypted, false);
    const lr = await CC.readFile('locked.zip', locked);
    assert.deepEqual([lr.messages.length, lr.file.notes.map(n => n.code)], [0, ['locked-zip']]);
    const damaged = Uint8Array.from([0x50, 0x4B, 0x03, 0x04, 1, 2, 3, 4, 5, 6]);
    assert.equal((await CC.readFile('broken.zip', damaged)).file.error.code, 'damaged-zip');
  });
  test('a zip of mixed files reads the mail and skips the rest', async () => {
    const zip = CC.concat(await CC.writeZip([{ path: 'mail/deposit-reminder.eml', data: sampleBytes('deposit-reminder.eml') },
      { path: 'mail/winmail.dat', data: sampleBytes('winmail.dat') }, { path: 'readme.txt', data: bytes('just notes') },
      { path: '__MACOSX/._x.eml', data: bytes('junk') }, { path: 'mail/', data: new Uint8Array(0) }]));
    const r = await CC.readFile('bundle.zip', zip);
    assert.deepEqual(r.file.children.map(c => [c.name, c.kind]), [['bundle.zip/mail/deposit-reminder.eml', 'eml'], ['bundle.zip/mail/winmail.dat', 'tnef']]);
    assert.equal(r.file.count, 2);
  });
});

// ---------------------------------------------------------------------------
describe('Outlook .msg files', () => {
  test('the sponsor\u2019s email: people, date, HTML, inline picture and attachment', async t => {
    const m = await first('Sponsorship terms 2027.msg');
    assert.equal(m.subject, 'Sponsorship terms for 2027 - draft for your committee');
    assert.deepEqual(m.from, { name: 'Tom Ashdown', address: 't.ashdown@haldenrook.example' });
    assert.deepEqual(m.to, [{ name: 'Ravi Kapoor', address: 'r.kapoor@student.harbourside.example' }]);
    assert.deepEqual(m.cc, [{ name: 'Ellis Moran', address: 'e.moran@student.harbourside.example' }]);
    assert.equal(iso(m.dateMs), '2026-11-12T10:42:07.000Z');
    assert.equal(m.messageId, '<a3f29c1e7d.20261112104207@haldenrook.example>');
    assert.equal(m.mailer, 'Microsoft Outlook 16.0');
    assert.match(m.html, /<b>&pound;1,500 in two instalments<\/b>/);
    assert.match(m.text, /^Hi Ravi,\n\nAs promised/);
    assert.deepEqual(m.attachments.map(a => [a.name, a.type, a.cid, a.inline]), [
      ['Sponsorship agreement draft v3.pdf', 'application/pdf', '', false], ['image001.png', 'image/png', 'hrlogo@haldenrook.example', true]]);
    assert.deepEqual(visible(m), ['Sponsorship agreement draft v3.pdf']);
    assert.deepEqual(notes(m), []);
    if (needRef(t)) {
      assert.deepEqual([m.attachments[0].size, CC.attachmentSha(m.attachments[0])], [REF.agreement.size, REF.agreement.sha256]);
      assert.equal(CC.attachmentSha(m.attachments[1]), REF.logo.sha256);
    }
  });
  test('the forward: RTF-only body unwrapped to HTML and the original opened as a nested message', async t => {
    const m = await first('FW Invoice HR-2026-114.msg');
    assert.equal(m.subject, 'FW: Invoice HR-2026-114');
    assert.deepEqual(m.from, { name: 'Ama Boateng', address: 'a.boateng@student.harbourside.example' });
    assert.deepEqual(notes(m), ['html-from-rtf']);
    assert.match(m.html, /<p>Hi Ellis,<\/p><p>Halden &amp; Rook have sent us an invoice for \u00a3120/);
    assert.doesNotMatch(m.html, /\\htmlrtf|\\par|\\lang|fonttbl|Courier New/);
    assert.match(m.text, /^Hi Ellis,\n\nHalden & Rook have sent us an invoice for \u00a3120/);
    const a = m.attachments[0];
    assert.deepEqual([m.attachments.length, a.name, a.type], [1, 'Invoice HR-2026-114.eml', 'message/rfc822']);
    const n = a.nested;
    assert.equal(n.subject, 'Invoice HR-2026-114');
    assert.deepEqual(n.from, { name: 'Accounts, Halden & Rook', address: 'accounts@haldenrook.example' });
    assert.deepEqual(n.to, [{ name: 'Ama Boateng', address: 'a.boateng@student.harbourside.example' }]);
    assert.equal(iso(n.dateMs), '2026-12-02T09:02:44.000Z');
    assert.equal(n.messageId, '<inv114.20261202090244@haldenrook.example>');
    assert.equal(CC.messageFromMime(a.data).subject, 'Invoice HR-2026-114', 'the attachment bytes are a readable .eml');
    if (needRef(t)) assert.deepEqual(n.attachments.map(x => [x.name, CC.attachmentSha(x)]), [['Invoice HR-2026-114.pdf', REF.invoice.sha256]]);
  });
  test('the Czech order: 8-bit strings in code page 1250', async t => {
    const m = await first('Potvrzeni objednavky 2611.msg');
    assert.equal(m.subject, 'Potvrzen\u00ed objedn\u00e1vky \u010d. 2611');
    assert.deepEqual(m.from, { name: 'Jana Hor\u00e1kov\u00e1', address: 'objednavky@cukrarna-u-mostu.example' });
    assert.match(m.text, /d\u011bkujeme za objedn\u00e1vku v\u00e1no\u010dn\u00edho cukrov\u00ed pro v\u00e1\u0161 spolek/);
    assert.match(m.text, /Cukr\u00e1rna U Mostu$/);
    if (needRef(t)) assert.deepEqual(m.attachments.map(a => [a.name, a.size, CC.attachmentSha(a)]), [['Faktura 2611.pdf', REF.faktura.size, REF.faktura.sha256]]);
  });
  test('damaged and non-mail compound files give file errors', async () => {
    const d = await read('awkward/damaged.msg');
    assert.deepEqual([d.file.kind, d.file.error.code, d.messages.length], ['msg', 'damaged-msg', 0]);
    assert.match(d.file.error.text, /^This Outlook item is damaged: .+\. Ask the sender/);
    assert.throws(() => CC.readMsg(sampleBytes('awkward/damaged.msg')), e => e instanceof CC.FormatError && e.code === 'damaged-msg');
    assert.deepEqual([(await read('awkward/Outlook backup.pst')).file.error.code, (await read('awkward/scan.eml')).file.error.code], ['pst', 'pdf']);
  });
  test('items built with the sample writers: meetings, contacts, links, Office files', async t => {
    const r = H.pythonJson(H.PY_PREFIX + `U = dt.timezone.utc
props = [(W.PT_UNICODE, 0x001A, "IPM.Schedule.Meeting.Request"), (W.PT_UNICODE, 0x0037, "Planning meeting"),
  (W.PT_UNICODE, 0x0C1A, "Ravi Kapoor"), (W.PT_UNICODE, 0x0C1F, "/O=EXAMPLE/OU=GROUP/CN=RECIPIENTS/CN=RKAPOOR"), (W.PT_UNICODE, 0x0C1E, "EX"),
  (W.PT_UNICODE, 0x5D01, "r.kapoor@student.harbourside.example"), (W.PT_UNICODE, 0x0E04, "Ellis Moran; Ama Boateng"),
  (W.PT_UNICODE, 0x0E03, "Jonah Pryce"), (W.PT_SYSTIME, 0x0039, dt.datetime(2026, 12, 5, 9, 0, 0, tzinfo=U)), (W.PT_UNICODE, 0x1000, "See you there.")]
atts = [[(W.PT_UNICODE, 0x3707, "Plan.docx"), (W.PT_LONG, 0x3705, 2), (W.PT_UNICODE, 0x370D, "\\\\\\\\server\\\\share\\\\Plan.docx")],
  [(W.PT_UNICODE, 0x3707, "Chart"), (W.PT_LONG, 0x3705, 6)],
  [(W.PT_UNICODE, 0x3707, "notes.txt"), (W.PT_LONG, 0x3705, 1), (W.PT_BINARY, 0x3701, b"hello notes")]]
out = {"meeting": W.cfb_build(W.msg_storage(props, "top", attachments=atts)),
  "contact": W.cfb_build(W.msg_storage([(W.PT_UNICODE, 0x001A, "IPM.Contact"), (W.PT_UNICODE, 0x0037, "Ama Boateng")], "top")),
  "office": W.cfb_build({"WordDocument": b"x" * 100, "1Table": b"y" * 50})}
print(json.dumps({k: base64.b64encode(v).decode() for k, v in out.items()}))`);
    if (!r) return t.skip('python3 and the sample writers are needed');
    const get = k => Uint8Array.from(Buffer.from(r[k], 'base64'));
    const m = (await CC.readFile('Planning.msg', get('meeting'))).messages[0];
    assert.equal(m.kind, 'meeting');
    assert.deepEqual(m.from, { name: 'Ravi Kapoor', address: 'r.kapoor@student.harbourside.example' }, 'SMTP address preferred to the Exchange one');
    assert.deepEqual(m.to, [{ name: 'Ellis Moran', address: '' }, { name: 'Ama Boateng', address: '' }]);
    assert.deepEqual(m.cc, [{ name: 'Jonah Pryce', address: '' }]);
    assert.equal(iso(m.dateMs), '2026-12-05T09:00:00.000Z');
    assert.deepEqual(m.notes.map(n => [n.code, n.extra]), [['by-reference', '\\\\server\\share\\Plan.docx'], ['ole-object', ''], ['meeting', '']]);
    assert.deepEqual(m.attachments.map(a => [a.name, a.type, text(a.data)]), [['notes.txt', 'text/plain', 'hello notes']]);
    const c = (await CC.readFile('Ama.msg', get('contact'))).messages[0];
    assert.deepEqual([c.kind, notes(c).includes('not-a-message')], ['item', true]);
    assert.equal((await CC.readFile('Minutes.doc', get('office'))).file.error.code, 'not-msg');
  });
});

// ---------------------------------------------------------------------------
describe('TNEF (winmail.dat)', () => {
  test('the letting agent\u2019s winmail.dat: subject, sender, date, three files and the RTF body', async t => {
    const r = await read('winmail.dat');
    const m = r.messages[0];
    assert.equal(r.file.label, 'Outlook winmail.dat (TNEF)');
    assert.equal(m.subject, 'Check-out inventory and deposit, 14B Marlowe Street');
    assert.deepEqual(m.from, { name: 'Priya Nair', address: 'priya.nair@marlowestreet.example' });
    assert.equal(iso(m.dateMs), '2026-12-01T16:05:12.000Z');
    assert.deepEqual(m.attachments.map(a => [a.name, a.type, a.fromTnef]), [['Check-out inventory 14B.pdf', 'application/pdf', true],
      ['Deposit protection certificate.pdf', 'application/pdf', true], ['Meter readings 30 November.csv', 'text/csv', true]]);
    assert.equal(m.text, 'Dear Ellis,\n\nThank you for meeting us at 14B Marlowe Street for the check-out on 30 November. I attach the check-out inventory, ' +
      'your deposit protection certificate and the meter readings we took together.\n\nThere are no deductions. We will ask the scheme to return the full ' +
      'deposit of \u00a3950.00 to you. Please reply with your forwarding address and the account you would like it paid into.\n\nKind regards,\nPriya Nair\n' +
      'Lettings negotiator, Marlowe Street Lettings');
    assert.deepEqual(notes(m).sort(), ['rtf-body', 'tnef-opened']);
    if (needRef(t)) {
      assert.deepEqual(m.attachments.map(a => [a.size, CC.attachmentSha(a)]),
        [REF.inventory, REF.deposit, REF.meters].map(x => [x.size, x.sha256]));
      assert.equal(CC.rtfConvert(bytes(REF.checkoutRtf)).text, m.text);
    }
  });
  test('winmail.dat inside a MIME message replaces a near-empty body and lists its files', async () => {
    const m = (await read('society-inbox.mbox')).messages.find(x => /^Check-out inventory/.test(x.subject));
    assert.deepEqual(m.attachments.map(a => [a.name, a.hidden, a.fromTnef]), [['winmail.dat', true, false],
      ['Check-out inventory 14B.pdf', false, true], ['Deposit protection certificate.pdf', false, true], ['Meter readings 30 November.csv', false, true]]);
    assert.match(m.text, /^Dear Ellis,\n\nThank you for meeting us/);
    assert.ok(notes(m).includes('tnef-opened') && notes(m).includes('rtf-body'));
  });
  test('named properties and multi-valued properties are stepped over correctly', () => {
    const guid = Uint8Array.from({ length: 16 }, (_, i) => i + 1);
    const t = H.tnef({ props: [
      { type: 0x001F, id: 0x8001, guid, name: 'Keywords', value: 'skip me' },
      { type: 0x0003, id: 0x8002, guid, lid: 0x8510, value: 7 },
      { type: 0x1003, id: 0x1234, value: [1, 2, 3] },
      { type: 0x001F, id: 0x0037, value: 'P\u0159\u00edli\u0161 \u017elu\u0165ou\u010dk\u00fd k\u016f\u0148' },
      { type: 0x001F, id: 0x0C1A, value: 'Tereza' }, { type: 0x001F, id: 0x0C1F, value: 't@x.example' },
      { type: 0x0040, id: 0x0039, value: Date.UTC(2026, 9, 14, 18, 22, 19) }, { type: 0x001F, id: 0x1000, value: 'Plain body' }] });
    const r = CC.readTnef(t);
    assert.equal(r.error, null);
    assert.deepEqual([r.subject, r.from, iso(r.dateMs), r.text], ['P\u0159\u00edli\u0161 \u017elu\u0165ou\u010dk\u00fd k\u016f\u0148',
      { name: 'Tereza', address: 't@x.example' }, '2026-10-14T18:22:19.000Z', 'Plain body']);
  });
  test('8-bit strings follow the TNEF code page', () => {
    const r = CC.readTnef(H.tnef({ codepage: 1250, subject8: Uint8Array.from([0x50, 0xF8, 0xED, 0x6C, 0x69, 0x9A]),
      attachments: [{ title: 'ok.txt', data: bytes('fine') }] }));
    assert.equal(r.subject, 'P\u0159\u00edli\u0161');
    assert.deepEqual(r.attachments.map(a => [a.name, text(a.data)]), [['ok.txt', 'fine']]);
  });
  test('an embedded message attachment opens as a nested message', () => {
    const inner = H.tnef({ props: [{ type: 0x001F, id: 0x0037, value: 'Inner subject' }],
      attachments: [{ title: 'inner.txt', data: bytes('inner data') }] });
    const iid = Uint8Array.from([7, 3, 2, 0, 0, 0, 0, 0, 0xC0, 0, 0, 0, 0, 0, 0, 0x46]);
    const outer = H.tnef({ props: [{ type: 0x001F, id: 0x0037, value: 'Outer' }, { type: 0x001F, id: 0x1000, value: 'body' }],
      attachments: [{ props: [{ type: 0x001F, id: 0x3707, value: 'Original' }, { type: 0x0003, id: 0x3705, value: 5 },
        { type: 0x000D, id: 0x3701, value: CC.concat([iid, inner]) }] }] });
    const r = CC.readTnef(outer);
    assert.equal(r.attachments.length, 1);
    const a = r.attachments[0];
    assert.deepEqual([a.name, a.type, a.nested.subject], ['Original.eml', 'message/rfc822', 'Inner subject']);
    assert.deepEqual(a.nested.attachments.map(x => [x.name, text(x.data)]), [['inner.txt', 'inner data']]);
    assert.equal(CC.messageFromMime(a.data).subject, 'Inner subject');
  });
  test('a winmail.dat cut part-way through is flagged and keeps what it has', async () => {
    const full = sampleBytes('winmail.dat');
    const r = await CC.readFile('winmail.dat', full.slice(0, 2600));
    const m = r.messages[0];
    assert.equal(m.flags.cutShort, true);
    assert.equal(m.subject, 'Check-out inventory and deposit, 14B Marlowe Street');
    assert.equal(CC.readTnef(bytes('not tnef at all')).error, 'not-tnef');
  });
});

// ---------------------------------------------------------------------------
describe('compressed RTF and RTF conversion', () => {
  const SPEC_IN = '{\\rtf1\\ansi\\ansicpg1252\\pard hello world}\r\n';
  const SPEC_OUT = '2d0000002b0000004c5a4675f1c5c7a703000a007263706731323542320af32068656c090020627705b06c647d0a800fa0';
  test('the MS-OXRTFCP example decompresses exactly and its CRC checks', () => {
    const c = Uint8Array.from(Buffer.from(SPEC_OUT, 'hex'));
    assert.equal(text(CC.decompressRtf(c)), SPEC_IN);
    assert.equal(CC.rtfCrc(c.subarray(16)), Buffer.from(c).readUInt32LE(12));
  });
  test('the published example matches the compressed_rtf package', t => {
    const r = H.pythonJson(H.PY_PREFIX + 'import compressed_rtf\nraw = b"{\\\\rtf1\\\\ansi\\\\ansicpg1252\\\\pard hello world}\\r\\n"\n' +
      'print(json.dumps({"c": compressed_rtf.compress(raw, compressed=True).hex(), "d": compressed_rtf.decompress(bytes.fromhex(sys.argv[2])).decode("latin-1")}))', [SPEC_OUT]);
    if (!r) return t.skip('python3 with compressed_rtf is needed');
    assert.deepEqual(r, { c: SPEC_OUT, d: SPEC_IN });
  });
  test('round trip against the sample writer\u2019s compressor and compressed_rtf, including long repeats', t => {
    const inputs = ['', '{\\rtf1\\ansi hello}', '{\\rtf1 ' + 'abcabcabc'.repeat(500) + '}', 'a'.repeat(5000),
      '{\\rtf1\\ansi\\ansicpg1252\\pard ' + 'The quick brown fox jumps over the lazy dog. '.repeat(120) + '}',
      Buffer.from(H.randomBytes(77, 3000)).toString('latin1')];
    const r = H.pythonJson(H.PY_PREFIX + 'try:\n    import compressed_rtf\nexcept Exception:\n    compressed_rtf = None\n' +
      'out = []\nfor s in json.loads(sys.stdin.read()):\n    raw = s.encode("latin-1")\n' +
      '    out.append({"w": W.lzfu_compress(raw).hex(), "w_crc": W.rtf_crc(W.lzfu_compress(raw)[16:]), "m": W.mela_wrap(raw).hex(),\n' +
      '                "c": compressed_rtf.compress(raw, compressed=True).hex() if compressed_rtf else None})\nprint(json.dumps(out))', [], JSON.stringify(inputs));
    if (!r) return t.skip('python3 and the sample writers are needed');
    inputs.forEach((s, i) => {
      const w = Uint8Array.from(Buffer.from(r[i].w, 'hex'));
      assert.equal(Buffer.from(CC.decompressRtf(w)).toString('latin1'), s, 'writers.lzfu_compress #' + i);
      assert.equal(CC.rtfCrc(w.subarray(16)), r[i].w_crc);
      assert.equal(Buffer.from(CC.decompressRtf(Uint8Array.from(Buffer.from(r[i].m, 'hex')))).toString('latin1'), s, 'MELA #' + i);
      if (r[i].c) assert.equal(Buffer.from(CC.decompressRtf(Uint8Array.from(Buffer.from(r[i].c, 'hex')))).toString('latin1'), s, 'compressed_rtf #' + i);
    });
  });
  test('decompressRtf refuses what it cannot read with a FormatError', () => {
    assert.throws(() => CC.decompressRtf(new Uint8Array(8)), e => e instanceof CC.FormatError && e.code === 'rtf-short');
    assert.throws(() => CC.decompressRtf(new Uint8Array(32)), e => e instanceof CC.FormatError && e.code === 'rtf-unknown');
  });
  test('rtfConvert unwraps HTML: tags, \\htmlrtf, code page bytes, \\uN with \\ucN, escaped braces', () => {
    const rtf = '{\\rtf1\\ansi\\ansicpg1250\\fromhtml1 \\deff0{\\fonttbl{\\f0 Arial;}}\r\n{\\*\\htmltag19 <html>}{\\*\\htmltag64 <p class="a\\{b\\}">}' +
      '\\htmlrtf {\\htmlrtf0 \\\'8a\\\'9e & <x> \\{ok\\}\\htmlrtf \\par\r\n}\\htmlrtf0 \\uc1\\u8364?5 {\\*\\htmltag72 </p>}\\htmlrtf hidden\\par\\htmlrtf0 ' +
      '{\\*\\htmltag84 &nbsp;}{\\*\\htmltag27 </html>}}';
    const r = CC.rtfConvert(bytes(rtf));
    assert.equal(r.mode, 'html');
    assert.equal(r.html, '<html><p class="a{b}">\u0160\u017e &amp; &lt;x&gt; {ok}\u20ac5 </p>&nbsp;</html>');
  });
  test('rtfConvert turns plain RTF into text and skips destinations', () => {
    const rtf = '{\\rtf1\\ansi\\ansicpg1252{\\fonttbl{\\f0\\fswiss Calibri;}}{\\colortbl;\\red1\\green2\\blue3;}{\\stylesheet{\\s0 Normal;}}' +
      '{\\info{\\title Secret title}{\\author Someone}}{\\*\\generator Writer 1.0;}{\\*\\unknowndest hidden}\\pard First line\\par Second\\tab tabbed\\line ' +
      'caf\\\'e9 \\endash\\~\\{x\\}\\par\\uc2\\u8364\\\'80\\\'80!\\par{\\*\\bkmkstart b}{\\b bold}}';
    const r = CC.rtfConvert(bytes(rtf));
    assert.equal(r.mode, 'rtf');
    assert.equal(r.text, 'First line\nSecond\ttabbed\ncaf\u00e9 \u2013\u00a0{x}\n\u20ac!\nbold');
  });
  test('rtfConvert \\uN skipping stops at the end of its group, and \\uc0 skips nothing', () => {
    assert.equal(CC.rtfConvert(bytes('{\\rtf1\\uc1 a\\u233?b\\uc0\\u8364 c{\\uc1\\u252}d}')).text, 'a\u00e9b\u20acc\u00fcd');
  });
});

// ---------------------------------------------------------------------------
describe('showing HTML safely', () => {
  const S = (h, o) => CC.sanitiseHtml(h, o);
  test('scripts, frames, objects and forms are removed', () => {
    const r = S('<p>a</p><script>alert(1)</script><iframe src="https://x.example/"></iframe><object data="x.swf"><embed src="y"></object>' +
      '<svg><script>2</script></svg><form action="https://evil.example/"><input name="q"><button>Go</button><select><option>o</option></select></form>' +
      '<!--[if mso]><script>3</script><![endif]--><p>b</p><noscript><img src="https://t.example/x"></noscript>');
    assert.equal(r.html, '<p>a</p>Goo<p>b</p>');
  });
  test('event handler attributes are removed whatever their case or spacing', () => {
    const r = S('<img src="cid:x" onerror="alert(1)"><div ONMOUSEOVER=\'x\' onClick = "y" title="kept">t</div><img/onload=alert(1)/src=x>');
    assert.doesNotMatch(r.html, /on(error|mouseover|click|load)/i);
    assert.match(r.html, /<div title="kept">t<\/div>/);
  });
  test('javascript: links are removed, including disguised ones', () => {
    for (const href of ['javascript:alert(1)', 'JAVASCRIPT:alert(1)', '  javascript:alert(1)', 'jav&#x61;script:alert(1)', 'jav&#97;script:alert(1)',
      '&#106;&#97;&#118;&#97;&#115;&#99;&#114;&#105;&#112;&#116;&#58;alert(1)', 'javascript&colon;alert(1)', 'jav&Tab;ascript:alert(1)',
      'java\tscript:alert(1)', 'java&#x0A;script:alert(1)', 'vbscript:msgbox(1)', 'data:text/html,<script>1</script>']) {
      const r = S('<a href="' + href + '">x</a>');
      assert.doesNotMatch(r.html, /href/, href);
    }
    const ok = S('<a href="https://ok.example/?a=1&amp;b=&quot;2&quot;">x</a><a href="mailto:a@x.example">m</a><a href="#top">t</a>').html;
    assert.match(ok, /href="https:\/\/ok\.example\/\?a=1&amp;b=&quot;2&quot;"/);
    assert.match(ok, /href="mailto:a@x\.example"/);
    assert.match(ok, /href="#top"/);
  });
  test('links open in a new window with no opener', () => {
    const r = S('<a href="https://x.example/">x</a>').html;
    assert.equal(r, '<a href="https://x.example/" target="_blank" rel="noopener noreferrer">x</a>');
  });
  test('a link\u2019s own target and rel cannot override the safe ones', () => {
    const r = S('<a href="https://x.example/" target="_self" rel="opener">x</a>').html;
    assert.equal((r.match(/\btarget=/g) || []).length, 1);
    assert.equal((r.match(/\brel=/g) || []).length, 1);
    assert.match(r, /target="_blank"/);
  });
  test('remote pictures are blocked unless allowed; tracking pixels are counted and never loaded', () => {
    const h = '<img src="https://cdn.example/a.png" width="200" height="100"><img src="//cdn.example/b.png">' +
      '<img src="https://t.example/x.gif" width="1" height="1"><img src="https://mail.example/open?u=5" width="600">';
    const blocked = S(h);
    assert.deepEqual(blocked.stats, { remote: 4, tracking: 2, removed: 0 });
    assert.doesNotMatch(blocked.html, /src=/);
    assert.equal((blocked.html.match(/data-cc-remote="picture"/g) || []).length, 2);
    assert.equal((blocked.html.match(/data-cc-remote="tracker"/g) || []).length, 2);
    const allowed = S(h, { allowRemote: true });
    assert.match(allowed.html, /src="https:\/\/cdn\.example\/a\.png"/);
    assert.match(allowed.html, /src="\/\/cdn\.example\/b\.png"/);
    assert.doesNotMatch(allowed.html, /t\.example|mail\.example/);
  });
  test('cid: pictures become data URIs, in attributes and in CSS', () => {
    const cid = { 'logo@x.example': 'data:image/png;base64,AAAA' };
    const r = S('<img src="cid:Logo@X.example"><img src="cid:missing@x"><div style="background:url(cid:logo@x.example)">d</div>', { cid });
    assert.match(r.html, /<img src="data:image\/png;base64,AAAA">/);
    assert.match(r.html, /<img>/, 'an unknown cid leaves no source');
    assert.match(r.html, /background:url\(&quot;data:image\/png;base64,AAAA&quot;\)/);
  });
  test('url() in style attributes and style blocks is neutralised, @import removed', () => {
    const r = S('<p style="background:url(\'https://t.example/x.png\');color:red">p</p><style>body{background:URL( "https://t.example/y.png" )}' +
      '@import url(https://t.example/z.css); @import "https://t.example/w.css"; i{background:url(data:image/gif;base64,R0lG)}</style>' +
      '<style>p{x:expression(alert(1))}</style>');
    assert.doesNotMatch(r.html, /https?:/);
    assert.doesNotMatch(r.html, /expression\(/);
    assert.match(r.html, /color:red/);
    assert.match(r.html, /url\(data:image\/gif;base64,R0lG\)/);
    assert.equal(r.stats.remote, 2);
    assert.equal(S('<style>p{}</style><script>bad()</script>').html, '<style>p{}</style>');
  });
  test('CSS fetches hidden behind image-set() or escapes are neutralised too', () => {
    const r = S('<div style="background-image:image-set(&quot;https://t.example/a.png&quot; 1x)">a</div><style>p{background:u\\72l(https://t.example/b.png)}</style>');
    assert.doesNotMatch(r.html, /t\.example/);
  });
  test('attribute values are re-quoted safely and body becomes a div', () => {
    const r = S("<body bgcolor=white><a href='https://x.example/?q=\"a\"' title='it\"s'>x</a></body>").html;
    assert.equal(r, '<div bgcolor="white" class="cc-mailbody"><a href="https://x.example/?q=&quot;a&quot;" title="it&quot;s" target="_blank" rel="noopener noreferrer">x</a></div>');
  });
  test('frameDoc carries a Content-Security-Policy that blocks scripts and remote loads', async () => {
    const m = await first('Sponsorship terms 2027.msg');
    const { doc, stats } = CC.frameDoc(m);
    const csp = /http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(doc)[1];
    const dirs = Object.fromEntries(csp.split(';').map(s => s.trim().split(/\s+/)).map(([k, ...v]) => [k, v]));
    assert.deepEqual(dirs['default-src'], ["'none'"]);
    assert.equal(dirs['script-src'], undefined, 'scripts fall back to none');
    assert.deepEqual(dirs['img-src'], ['data:']);
    assert.ok(!/unsafe-eval|https?:/.test(csp));
    assert.match(doc, /<img src="data:image\/png;base64,iVBORw0KGgo[^"]*" alt="Halden and Rook"/);
    assert.deepEqual(stats, { remote: 0, tracking: 0, removed: 0 });
    const allowed = /content="([^"]+)"/.exec(CC.frameDoc(m, { allowRemote: true }).doc)[1];
    assert.match(allowed, /img-src data: https: http:/);
    assert.match(CC.frameDoc(m, { plain: true }).doc, /<div class="cc-text">Hi Ravi,/);
  });
  test('the Takeout newsletters: remote pictures and the tracking pixel', async () => {
    const m = (await read('society-inbox.mbox')).messages.find(x => /^This week at the union/.test(x.subject));
    const off = CC.frameDoc(m);
    assert.deepEqual(off.stats, { remote: 5, tracking: 1, removed: 0 });
    assert.doesNotMatch(off.doc, /src="https?:/);
    const on = CC.frameDoc(m, { allowRemote: true });
    assert.equal((on.doc.match(/src="https:\/\/cdn\.hsu\.example/g) || []).length, 4);
    assert.doesNotMatch(on.doc, /t\.hsu\.example\/open/);
  });
  test('htmlToText: block elements, list items, entities and hidden content', () => {
    const t = CC.htmlToText('<head><title>T</title></head><p>One&nbsp;&amp; two</p><p>Two<br>Three</p><ul><li>Apples</li><li>Pears</li></ul>' +
      '<table><tr><td>a</td><td>b</td></tr></table>&pound;5 &lt;tag&gt; &#8364; &#x20AC; &copy; &bogus;<style>p{color:red}</style><script>x()</script><!-- c -->');
    assert.deepEqual(t.split('\n').filter(Boolean), ['One & two', 'Two', 'Three', '- Apples', '- Pears', 'a b', '\u00a35 <tag> \u20ac \u20ac \u00a9 &bogus;']);
    assert.match(t, /^One & two\n\nTwo\nThree\n\n/, 'paragraphs apart, a line break within one');
    assert.doesNotMatch(t, /\n{3}|^\s|\s$/);
  });
  test('textToHtml escapes text, links addresses and marks quoted lines', () => {
    const h = CC.textToHtml('a < b & c > d\nSee https://example.com/path?x=1&y=2.\n> quoted (https://example.org/q)');
    assert.equal(h, '<div class="cc-text">a &lt; b &amp; c &gt; d\nSee <a href="https://example.com/path?x=1&amp;y=2" target="_blank" rel="noopener noreferrer">' +
      'https://example.com/path?x=1&amp;y=2</a>.\n<span class="cc-quote">&gt; quoted (<a href="https://example.org/q" target="_blank" rel="noopener noreferrer">' +
      'https://example.org/q</a>)</span></div>');
  });
  test('textToHtml links an address written in angle brackets without the closing bracket', () => {
    const h = CC.textToHtml('Unsubscribe: <https://hsu.example/unsubscribe?u=58213>');
    assert.match(h, /href="https:\/\/hsu\.example\/unsubscribe\?u=58213"/);
    assert.match(h, /<\/a>&gt;<\/div>$/);
  });
});

// ---------------------------------------------------------------------------
describe('files: recognising, reading, grouping and summing up', () => {
  const B = a => Uint8Array.from(a);
  test('sniff recognises each kind by its contents, not its name', () => {
    const cases = [
      ['empty.eml', new Uint8Array(0), 'empty'], ['a.msg', sampleBytes('Sponsorship terms 2027.msg'), 'msg'],
      ['winmail.dat', sampleBytes('winmail.dat'), 'tnef'], ['x.dat', sampleBytes('awkward/Outlook backup.pst'), 'pst'],
      ['x.bin', sampleBytes('awkward/Receipts export.zip'), 'zip'], ['empty.zip', B([0x50, 0x4B, 5, 6].concat(Array(18).fill(0))), 'zip'],
      ['scan.eml', sampleBytes('awkward/scan.eml'), 'pdf'], ['p.eml', B([0x89, 0x50, 0x4E, 0x47, 13, 10]), 'image'],
      ['j.msg', B([0xFF, 0xD8, 0xFF, 0xE0]), 'image'], ['g', bytes('GIF89a'), 'image'],
      ['smime.p7m', B([0x30, 0x82, 1, 0, 6, 9]), 'p7m'], ['smime.bin', B([0x30, 0x82, 1, 0, 6, 9]), 'unknown'],
      ['48213.emlx', sampleBytes('awkward/48213.emlx'), 'emlx'], ['x.txt', bytes('123\nFrom: a@x.example\n'), 'emlx'],
      ['inbox', sampleBytes('society-inbox.mbox'), 'mbox'], ['x', bytes('From a@x.example Mon Jan  1 00:00:00 2024\nSubject: s\n\nb\n'), 'mbox'],
      ['x.txt', sampleBytes('deposit-reminder.eml'), 'eml'], ['x', bytes('Subject: x\nFrom: a@x.example\n\nbody'), 'eml'],
      ['x.eml', bytes('Subject: only one header\n\nbody'), 'eml'], ['x.txt', bytes('Subject: only one header\n\nbody'), 'unknown'],
      ['notes.txt', bytes('hello world'), 'unknown'],
    ];
    for (const [name, data, kind] of cases) assert.equal(CC.sniff(name, data), kind, name + ' should be ' + kind);
  });
  test('readFile on every sample: kinds, labels, counts and errors', async () => {
    const want = {
      'FW Invoice HR-2026-114.msg': ['msg', 'Outlook message (.msg)', 1, null], 'Potvrzeni objednavky 2611.msg': ['msg', 'Outlook message (.msg)', 1, null],
      'Sponsorship terms 2027.msg': ['msg', 'Outlook message (.msg)', 1, null], 'deposit-reminder.eml': ['eml', 'Email file (.eml)', 1, null],
      'society-inbox.mbox': ['mbox', 'Google Takeout mailbox', 90, null], 'winmail.dat': ['tnef', 'Outlook winmail.dat (TNEF)', 1, null],
      'awkward/48213.emlx': ['emlx', 'Apple Mail message (.emlx)', 1, null], 'awkward/Outlook backup.pst': ['pst', 'Outlook data file', 0, 'pst'],
      'awkward/Receipts export.zip': ['zip', 'Zip of mail', 5, null], 'awkward/cut-short.mbox': ['mbox', 'Google Takeout mailbox', 37, null],
      'awkward/damaged.msg': ['msg', 'Outlook message', 0, 'damaged-msg'], 'awkward/no-end-boundary.eml': ['eml', 'Email file (.eml)', 1, null],
      'awkward/old-laptop-thunderbird.mbox': ['mbox', 'Thunderbird mailbox', 8, null], 'awkward/scan.eml': ['pdf', 'PDF', 0, 'pdf'],
      'awkward/secure-message.eml': ['eml', 'Email file (.eml)', 1, null],
    };
    assert.deepEqual(H.sampleFiles(), Object.keys(want).sort(), 'every sample file is covered');
    for (const [rel, [kind, label, count, error]] of Object.entries(want)) {
      const r = await read(rel);
      assert.deepEqual([r.file.kind, r.file.label, r.file.count, r.messages.length, r.file.error && r.file.error.code], [kind, label, count, count, error], rel);
      assert.equal(r.file.size, sampleBytes(rel).length);
      if (error) assert.ok(r.file.error.text.length > 20, rel + ' explains its error');
      for (const m of r.messages) assert.equal(typeof m.source.file, 'string');
    }
  });
  test('groupKeys merges copies of the same email found in different files', async () => {
    const w = await first('winmail.dat');
    const sp = await first('Sponsorship terms 2027.msg');
    const box = (await read('society-inbox.mbox')).messages;
    const all = [w, sp].concat(box);
    const keys = CC.groupKeys(all);
    const iCheck = 2 + box.findIndex(m => /^Check-out inventory/.test(m.subject));
    const iSp = 2 + box.findIndex(m => /^Sponsorship terms for 2027/.test(m.subject));
    assert.equal(w.messageId, '', 'the bare winmail.dat has no Message-ID');
    assert.equal(keys[0], keys[iCheck], 'same sender, minute and subject');
    assert.equal(keys[1], keys[iSp], 'same Message-ID');
    assert.equal(new Set(keys).size, all.length - 2, 'everything else stays apart');
    const replies = box.filter(m => m.subject === 'Re: Sponsorship terms for 2027 - draft for your committee');
    assert.equal(replies.length, 2);
    assert.notEqual(CC.messageKey(replies[0]), CC.messageKey(replies[1]));
    const groups = [...CC.findDuplicates(all).values()].filter(g => g.length > 1);
    assert.deepEqual(groups, [[0, iCheck], [1, iSp]]);
  });
  test('groupKeys keeps apart messages without IDs that differ in sender, minute or subject', () => {
    const base = 'From: a@x.example\nSubject: Same\nDate: Tue, 1 Dec 2026 09:00:10 +0000\n\nx\n';
    const ms = [base, base.replace('09:00:10', '09:00:50'), base.replace('a@x', 'b@x'), base.replace('09:00', '09:01'), base.replace('Same', 'Other')].map(eml);
    const k = CC.groupKeys(ms);
    assert.equal(k[0], k[1], 'same minute');
    assert.equal(new Set(k).size, 4);
  });
  test('summarise gives a fixed shape', async t => {
    const s = CC.summarise(await first('Sponsorship terms 2027.msg'));
    assert.deepEqual(Object.keys(s).sort(), ['attachments', 'cc', 'date', 'format', 'from', 'fromAddress', 'fromName', 'key', 'labels', 'localDate',
      'notes', 'subject', 'textLength', 'textSha', 'to'].sort());
    assert.equal(s.key, '<a3f29c1e7d.20261112104207@haldenrook.example>');
    assert.equal(s.from, 'Tom Ashdown <t.ashdown@haldenrook.example>');
    assert.deepEqual([s.date, s.localDate, s.format], ['2026-11-12T10:42:07Z', '2026-11-12 10:42 +0000', 'msg']);
    assert.deepEqual(s.attachments.map(a => Object.keys(a).sort()), [['name', 'sha256', 'size', 'type']]);
    assert.equal(s.textSha, sha(bytes((await first('Sponsorship terms 2027.msg')).text)));
    if (needRef(t)) assert.equal(s.attachments[0].sha256, REF.agreement.sha256);
    const nd = CC.summarise(eml('Subject: x\n\nbody'));
    assert.deepEqual([nd.date, nd.localDate, nd.from, nd.notes], [null, '', '', ['no-date']]);
    assert.match(nd.key, /^sha:[0-9a-f]{32}$/);
  });
});

// ---------------------------------------------------------------------------
describe('exports', () => {
  const attSummary = m => m.attachments.map(a => [a.name, a.size, CC.attachmentSha(a), a.type, a.cid]).sort();
  for (const rel of ['Sponsorship terms 2027.msg', 'FW Invoice HR-2026-114.msg', 'Potvrzeni objednavky 2611.msg', 'winmail.dat']) {
    test('exportEml of ' + rel + ' reads back to the same message', async () => {
      const m = await first(rel);
      const back = CC.messageFromMime(CC.exportEml(m));
      assert.equal(back.subject, m.subject);
      assert.deepEqual(back.from, m.from);
      assert.deepEqual([back.to, back.cc], [m.to, m.cc]);
      assert.deepEqual([back.dateMs, back.dateOffset], [m.dateMs, m.dateOffset]);
      assert.equal(back.text, m.text);
      assert.equal(back.html.replace(/\r\n/g, '\n'), m.html.replace(/\r\n/g, '\n'));
      assert.deepEqual(attSummary(back), attSummary(m));
      assert.deepEqual(visible(back), visible(m));
      if (m.messageId) assert.equal(back.messageId, m.messageId);
      for (const a of m.attachments.filter(x => x.nested)) {
        const b = back.attachments.find(x => x.name === a.name);
        assert.equal(b.nested.subject, a.nested.subject);
        assert.deepEqual(attSummary(b.nested), attSummary(a.nested));
      }
    });
  }
  test('exportEml of .eml, mbox and .emlx messages returns the original bytes', async () => {
    const original = sampleBytes('deposit-reminder.eml');
    assert.equal(H.hex(CC.exportEml(await first('deposit-reminder.eml'))), H.hex(original));
    const copy = (await read('society-inbox.mbox')).messages.find(m => /^Deposit return/.test(m.subject));
    const out = Buffer.from(CC.exportEml(copy));
    assert.match(out.toString('latin1'), /^X-GM-THRID: \d+\r\nX-Gmail-Labels: Inbox,Important,Unread\r\nFrom: Priya Nair/);
    assert.ok(out.subarray(out.length - original.length).equals(Buffer.from(original)), 'Takeout copy = two Gmail headers + the same bytes');
    const emlx = sampleBytes('awkward/48213.emlx');
    const nl = emlx.indexOf(10);
    const n = parseInt(text(emlx.subarray(0, nl)), 10);
    assert.ok(n > 100 && nl + 1 + n < emlx.length, 'a byte count, then the message, then the property list');
    assert.equal(H.hex(CC.exportEml(await first('awkward/48213.emlx'))), H.hex(emlx.subarray(nl + 1, nl + 1 + n)));
  });
  test('exportEml keeps line breaks inside names from starting new header lines', async () => {
    const crafted = H.tnef({ props: [{ type: 0x001F, id: 0x0037, value: 'Invoice' }, { type: 0x001F, id: 0x0C1A, value: 'Jana\r\nBcc: victim@evil.example' },
      { type: 0x001F, id: 0x0C1F, value: 'jana@x.example\r\nX-Injected: yes' }] });
    const m = (await CC.readFile('winmail.dat', crafted)).messages[0];
    const back = CC.messageFromMime(CC.exportEml(m));
    assert.deepEqual(back.headers.map(h => h.lname).filter(n => n === 'bcc' || n === 'x-injected'), []);
    assert.deepEqual(back.bcc, []);
  });
  test('exportEml keeps a recipient Outlook stored with a name but no address as just a name', async () => {
    const m = (await readFresh('Potvrzeni objednavky 2611.msg')).messages[0];
    m.to = [{ name: 'Ellis Moran', address: '' }];
    assert.deepEqual(CC.messageFromMime(CC.exportEml(m)).to, [{ name: 'Ellis Moran', address: '' }]);
  });
  test('exportMbox re-reads to the same messages, body lines starting "From " included', async () => {
    const tb = (await read('awkward/old-laptop-thunderbird.mbox')).messages;
    const takeout = (await read('society-inbox.mbox')).messages;
    const msgs = tb.concat(takeout.slice(45, 60), [await first('Sponsorship terms 2027.msg'), await first('winmail.dat'), await first('awkward/48213.emlx'),
      eml('From: a@x.example\nSubject: tricky\nDate: Tue, 1 Dec 2026 09:00:00 +0000\n\nFrom me Mon Jan  1 00:00:00 2024 looks like a separator\n\n>From quoted\n\nFrom the end\n')]);
    const box = CC.exportMbox(msgs);
    const back = CC.readMbox(box, 'kept.mbox');
    assert.equal(back.length, msgs.length);
    assert.deepEqual(back.map(m => m.subject), msgs.map(m => m.subject));
    assert.deepEqual(back.map(m => m.text), msgs.map(m => m.text));
    assert.deepEqual(back.map(attSummary), msgs.map(attSummary));
    assert.deepEqual(back.map(m => m.dateMs), msgs.map(m => m.dateMs));
    assert.equal(back[back.length - 1].text, 'From me Mon Jan  1 00:00:00 2024 looks like a separator\n\n>From quoted\n\nFrom the end');
    assert.equal(back[1].text, 'Hi,\n\nFrom the minutes: we agreed to meet on Tuesdays.\n\nSam');
    assert.ok(CC.sniff('kept.mbox', box) === 'mbox');
  });
  test('exportMbox does not give an undated message a date of 1 January 1970', () => {
    const m = eml('From: a@x.example\nSubject: Undated\n\nNo date here.\n');
    assert.equal(m.dateMs, null);
    const back = CC.readMbox(CC.exportMbox([m]), 'x.mbox')[0];
    assert.equal(back.dateMs, null);
    assert.ok(notes(back).includes('no-date'));
  });
  test('emlFileName: date, sender and subject, made safe', async () => {
    assert.equal(CC.emlFileName(await first('deposit-reminder.eml')), '2026-12-08 1130 Priya Nair - Deposit return please confirm your forwarding address.eml');
    assert.equal(CC.emlFileName(eml('Subject:\n\nx')), 'undated unknown - No subject.eml');
    const odd = CC.emlFileName(eml('From: "A/B: C" <c@x.example>\nSubject: ' + 'Re: <part 1/2> "x"? | * '.repeat(10) + '\nDate: Tue, 1 Dec 2026 09:05:00 +0000\n\nx'));
    assert.doesNotMatch(odd, /[\\/:*?"<>|]/);
    assert.ok(odd.length <= 144 && odd.startsWith('2026-12-01 0905 A-B C - ') && odd.endsWith('.eml'));
  });
  test('safeName: reserved Windows names, separators, control characters and length', () => {
    const N = CC.safeName;
    assert.deepEqual(['CON', 'con.txt', 'NUL', 'nul.tar.gz', 'COM1', 'COM1.', 'lpt9.doc', 'Aux.PDF'].map(s => N(s)),
      ['_CON', '_con.txt', '_NUL', '_nul.tar.gz', '_COM1', '_COM1', '_lpt9.doc', '_Aux.PDF']);
    assert.deepEqual(['CONSOLE.txt', 'com10', 'icon.png'].map(s => N(s)), ['CONSOLE.txt', 'com10', 'icon.png']);
    assert.equal(N('a/b\\c:d*e?f"g<h>i|j\u0001k'), 'a-b-c d e f g h i j k');
    assert.equal(N('  ..dots..  '), 'dots');
    assert.equal(N(''), 'untitled');
    assert.equal(N(null), 'untitled');
    const long = N('x'.repeat(200) + '.pdf');
    assert.deepEqual([long.length, long.endsWith('x.pdf')], [100, true]);
    const emoji = N('\u{1F600}'.repeat(120) + '.txt', 50);
    assert.deepEqual([Array.from(emoji).length, emoji.endsWith('.txt'), emoji.isWellFormed()], [50, true, true]);
  });
  test('safeName never ends a shortened name with a dot or a space', () => {
    assert.doesNotMatch(CC.safeName('a'.repeat(69) + '.bcccccccccc', 70), /[. ]$/);
    assert.doesNotMatch(CC.safeName('2026-11-12 Minutes v2.' + 'x'.repeat(80), 22), /[. ]$/);
  });
  test('planAttachments: all four schemes, unique paths, the same file saved once', async () => {
    const sp = await first('Sponsorship terms 2027.msg');
    const msgs = [sp, await first('winmail.dat'), await first('FW Invoice HR-2026-114.msg')].concat((await read('society-inbox.mbox')).messages,
      (await read('awkward/old-laptop-thunderbird.mbox')).messages);
    const pair = ['Report.pdf', 'REPORT.PDF'].map((name, i) => eml(`From: Ravi Kapoor <r@x.example>\nSubject: Report ${i}\nDate: Tue, 1 Dec 2026 0${i + 1}:00:00 +0000\n` +
      `Content-Type: multipart/mixed; boundary="b"\n\n--b\nContent-Type: text/plain\n\nx\n--b\nContent-Type: application/pdf; name="${name}"\nContent-Transfer-Encoding: base64\n\n${Buffer.from('content ' + i).toString('base64')}\n--b--\n`));
    const want = {
      'by-sender': 'Tom Ashdown/2026-11-12 Sponsorship agreement draft v3.pdf',
      'by-month': '2026-11/2026-11-12 Tom Ashdown - Sponsorship agreement draft v3.pdf',
      'by-message': '2026-11-12 Sponsorship terms for 2027 - draft for your committee/Sponsorship agreement draft v3.pdf',
      'flat': '2026-11-12 Sponsorship agreement draft v3.pdf',
    };
    for (const scheme of CC.SCHEMES) {
      const plan = CC.planAttachments(msgs.concat(pair), scheme);
      const own = plan.filter(p => !p.dupOf);
      assert.equal(new Set(own.map(p => p.path.toLowerCase())).size, own.length, scheme + ': unique ignoring case');
      for (const p of plan.filter(x => x.dupOf)) assert.equal(own.find(o => o.sha === p.sha).path, p.dupOf);
      for (const p of own) for (const seg of p.path.split('/')) assert.match(seg, /^[^\s.\\:*?"<>|][^\\:*?"<>|]*[^\s.\\:*?"<>|]$/, scheme + ': ' + p.path);
      const agreement = plan.filter(p => p.att.name === 'Sponsorship agreement draft v3.pdf');
      assert.deepEqual(agreement.map(p => [p.path, p.dupOf, p.msg === sp]), [[want[scheme], null, true], [want[scheme], want[scheme], false]]);
      assert.equal(plan.filter(p => p.att.name === 'Check-out inventory 14B.pdf').filter(p => p.dupOf).length, 1, 'winmail.dat and its Takeout copy');
      assert.equal(plan.filter(p => p.att.name === 'image001.png').length, 0, 'inline pictures left out');
      if (scheme === 'by-sender') assert.deepEqual(plan.filter(p => /^report\.pdf$/i.test(p.att.name)).map(p => p.path), ['Ravi Kapoor/2026-12-01 Report.pdf', 'Ravi Kapoor/2026-12-01 REPORT (2).PDF']);
    }
    assert.ok(CC.planAttachments([sp], 'flat', { includeInline: true }).some(p => p.att.name === 'image001.png'));
    const used = new Set();
    const a = CC.planAttachments([sp], 'flat', { used, prefix: 'Attachments/' });
    const b = CC.planAttachments([await first('Sponsorship terms 2027.msg')], 'flat', { used, prefix: 'Attachments/' });
    assert.notEqual(a[0].path, b[0].path, 'a shared set keeps later plans from reusing paths');
  });
  test('csvIndex: BOM, header row, CRLF, quoting and the formula guard', async () => {
    const m = eml('From: "=HYPERLINK(1)" <evil@x.example>\nTo: "Moran, Ellis" <e@x.example>, Ama <a@x.example>\nSubject: placeholder\nDate: Tue, 1 Dec 2026 09:00:00 -0500\n\nbody\n');
    m.subject = 'Budget "final", v2\nsecond line';
    const saved = ['=1+1', '+cmd|calc', '-2+3', '@SUM(A1)', '\tTAB', '-1500', '+0000', '3.14', '12:30', 'plain'];
    const csv = CC.csvIndex(saved.map(s => ({ msg: m, savedAs: s })).concat([{ msg: await first('Sponsorship terms 2027.msg'), note: '=Kept for the deposit claim, line 1\nline 2' }]));
    assert.ok(csv.startsWith('\uFEFFDate,Time,Zone,From,'));
    assert.ok(csv.endsWith('\r\n'));
    const rows = H.parseCsv(csv.slice(1));
    assert.deepEqual(rows[0], ['Date', 'Time', 'Zone', 'From', 'From address', 'To', 'Cc', 'Subject', 'Attachments', 'Attachment names',
      'Folders or labels', 'Source file', 'Message-ID', 'Saved as', 'Notes', 'Your note']);
    assert.equal(rows.length, saved.length + 2);
    assert.ok(rows.every(r => r.length === 16));
    assert.equal(rows[1][15], '');
    const r = rows[1];
    assert.deepEqual(r.slice(0, 8), ['2026-12-01', '09:00', '-0500', "'=HYPERLINK(1)", 'evil@x.example', 'Moran, Ellis <e@x.example>; Ama <a@x.example>', '', 'Budget "final", v2\nsecond line']);
    assert.deepEqual(rows.slice(1, 1 + saved.length).map(x => x[13]), ["'=1+1", "'+cmd|calc", "'-2+3", "'@SUM(A1)", "'\tTAB", '-1500', '+0000', '3.14', '12:30', 'plain']);
    const last = rows[rows.length - 1];
    assert.deepEqual([last[2], last[8], last[9], last[12], last[15]], ['+0000', '1', 'Sponsorship agreement draft v3.pdf', '<a3f29c1e7d.20261112104207@haldenrook.example>', "'=Kept for the deposit claim, line 1\nline 2"]);
  });
  test('recordHtml and recordDocument list every message and each attachment\u2019s SHA-256', async t => {
    const msgs = [await first('deposit-reminder.eml'), await first('Sponsorship terms 2027.msg'), await first('winmail.dat'), eml('Subject: <b>bold</b> & co\n\n<script>x</script>')];
    const html = CC.recordHtml(msgs, { title: 'Deposit <dispute>', made: '22 December 2026', notes: [null, 'Sponsor & terms'] });
    assert.match(html, /<h1>Deposit &lt;dispute&gt;<\/h1><p>4 messages, made 22 December 2026\./);
    for (const m of msgs.slice(0, 3)) assert.ok(html.includes(m.subject), m.subject);
    assert.ok(html.includes('&lt;b&gt;bold&lt;/b&gt; &amp; co') && html.includes('&lt;script&gt;x&lt;/script&gt;') && !html.includes('<script'));
    assert.ok(html.includes('<dt>Why kept</dt><dd>Sponsor &amp; terms</dd>'));
    const shas = msgs.flatMap(m => CC.visibleAttachments(m)).map(a => CC.attachmentSha(a));
    assert.equal(shas.length, 4);
    for (const s of shas) assert.ok(html.includes(s), s);
    if (needRef(t)) for (const k of ['agreement', 'inventory', 'deposit', 'meters']) assert.ok(html.includes(REF[k].sha256), k);
    const doc = CC.recordDocument(msgs, { title: 'Deposit <dispute>' });
    assert.match(doc, /^<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>Deposit &lt;dispute&gt;<\/title>/);
    assert.ok(doc.endsWith('</article></body></html>'));
  });
  test('archiveHtml is one self-contained page: nothing fetched, script data escaped, script runs', async () => {
    const box = (await read('society-inbox.mbox')).messages;
    const evil = eml('From: x@x.example\nSubject: </script><script>alert(1)</script>\nDate: Tue, 1 Dec 2026 09:00:00 +0000\n\nText with </SCRIPT> and \u2028 inside.\n');
    const msgs = [await first('deposit-reminder.eml'), await first('Sponsorship terms 2027.msg'), await first('winmail.dat'),
      box.find(x => /^This week at the union/.test(x.subject)), evil];
    const html = CC.archiveHtml(msgs, { title: 'Kept <mail>', made: '22 December 2026' });
    assert.ok(html.startsWith('<!doctype html>') && html.endsWith('</html>'));
    assert.equal((html.match(/<\/script/gi) || []).length, 2, 'only the two real closing tags');
    assert.ok(!html.includes('\u2028'));
    const m = /<script type="application\/json" id="data">([\s\S]*?)<\/script><script>([\s\S]*?)<\/script><\/body><\/html>$/.exec(html);
    assert.ok(m, 'data block then script at the end');
    const outside = html.replace(m[0], '');
    assert.doesNotMatch(outside, /\b(src|href)\s*=|<link|@import|url\(/i);
    assert.match(outside, /<title>Kept &lt;mail&gt;<\/title>/);
    const data = JSON.parse(m[1]);
    assert.equal(data.length, 5);
    assert.equal(data[4].subject, '</script><script>alert(1)</script>');
    assert.ok(data[4].text.includes('</SCRIPT>') && data[4].text.includes('\u2028'));
    for (const d of data) {
      assert.doesNotMatch(d.doc, /\s(src|background|poster)\s*=\s*["']?(https?:)?\/\//i, d.subject);
      assert.doesNotMatch(d.doc, /url\(\s*["']?(https?:)?\/\//i, d.subject);
      assert.match(d.doc, /Content-Security-Policy/);
      for (const a of d.atts) assert.ok(a.href === null || a.href.startsWith('data:'), a.name);
    }
    assert.deepEqual(data[1].atts.map(a => a.name), ['Sponsorship agreement draft v3.pdf']);
    assert.equal(Buffer.from(data[1].atts[0].href.split(',')[1], 'base64').length, 1195);
    assert.doesNotThrow(() => new Function(m[2]));
    const doc = H.fakeDocument(m[1]);
    new Function('document', m[2])(doc);
    const { list, read: pane, q } = doc.els;
    assert.equal(list.querySelectorAll('button').length, 5);
    assert.match(pane.innerHTML, /^<h2>Deposit return: please confirm your forwarding address<\/h2>/);
    const frame = pane.children[0];
    assert.equal(frame.attrs.sandbox, 'allow-popups allow-popups-to-escape-sandbox', 'no scripts in the message frame');
    assert.equal(frame.srcdoc, data[0].doc);
    q.value = 'TNEF'; q.oninput();
    assert.equal(list.querySelectorAll('button').length, 0);
    q.value = 'marlowe'; q.oninput();
    assert.equal(list.querySelectorAll('button').length, 2);
    list.querySelectorAll('button')[1].onclick();
    assert.match(pane.innerHTML, /Check-out inventory 14B\.pdf<\/a>/);
    const lean = JSON.parse(/id="data">([\s\S]*?)<\/script>/.exec(CC.archiveHtml(msgs, { embedLimit: 0, paths: { [CC.attachmentSha(msgs[1].attachments[0])]: 'Tom/agreement.pdf' } }))[1]);
    assert.deepEqual(lean[1].atts, [{ name: 'Sponsorship agreement draft v3.pdf', size: '1.2 KB', href: null, path: 'Tom/agreement.pdf' }]);
  });
  test('archiveHtml cannot be made to run script through an attachment\u2019s content type', () => {
    const m = eml('From: a@x.example\nSubject: x\nDate: Tue, 1 Dec 2026 09:00:00 +0000\nContent-Type: multipart/mixed; boundary="b"\n\n--b\nContent-Type: text/plain\n\nhi\n' +
      '--b\nContent-Type: x/y"><svg/onload=alert(1)>\nContent-Disposition: attachment; filename="f.bin"\nContent-Transfer-Encoding: base64\n\nAAAA\n--b--\n');
    const html = CC.archiveHtml([m]);
    const json = /id="data">([\s\S]*?)<\/script>/.exec(html)[1];
    for (const a of JSON.parse(json)[0].atts) assert.doesNotMatch(a.href, /["'<>\s]/);
    const doc = H.fakeDocument(json);
    new Function('document', /<script>([\s\S]*?)<\/script><\/body>/.exec(html)[1])(doc);
    assert.doesNotMatch(doc.els.read.innerHTML, /<svg/i);
  });
  test('humanSize', () => {
    assert.deepEqual([0, 1023, 1024, 10239, 10240, 1048576, 52428800, 3 * 1073741824].map(CC.humanSize),
      ['0 bytes', '1023 bytes', '1.0 KB', '10.0 KB', '10 KB', '1.0 MB', '50 MB', '3.0 GB']);
  });
});

// ---------------------------------------------------------------------------
describe('robustness: damaged, random and deeply nested input', () => {
  test('every reader given empty input returns a result or a file error', async () => {
    const r = await H.inWorker(async CC => {
      const out = [];
      const empty = new Uint8Array(0);
      for (const name of ['x.eml', 'x.msg', 'winmail.dat', 'x.mbox', 'x.emlx', 'x.zip', '']) {
        const f = await CC.readFile(name, empty);
        out.push([f.file.kind, f.file.error && f.file.error.code, f.messages.length]);
      }
      const m = CC.messageFromMime(empty);
      out.push([m.subject, m.text, m.notes.map(n => n.code).join()]);
      out.push([CC.readMbox(empty, 'x').length, CC.readTnef(empty).error, CC.listZip(empty).error, CC.readEmlx(empty, 'x.emlx').subject]);
      for (const f of [() => CC.readMsg(empty), () => CC.decompressRtf(empty)]) {
        try { f(); out.push('no error'); } catch (e) { out.push(e instanceof CC.FormatError ? e.code : 'not a FormatError: ' + e); }
      }
      out.push(CC.rtfConvert(empty).text, CC.sanitiseHtml('').html, CC.htmlToText(''));
      return out;
    }, null, 30000);
    assert.deepEqual(r.slice(0, 7), Array(7).fill(['empty', 'empty', 0]));
    assert.deepEqual(r.slice(7), [['', '', 'no-date'], [0, 'not-tnef', 'no-directory', ''], 'not-cfb', 'rtf-short', '', '', '']);
  });
  test('seeded random bytes, plain and behind each format\u2019s magic number, never throw', { timeout: 120000 }, async () => {
    const failures = await H.inWorker(async CC => {
      let s = 20261222;
      const rnd = () => { s = (s * 1103515245 + 12345) >>> 0; return s / 4294967296; };
      const magic = { msg: [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1], dat: [0x78, 0x9F, 0x3E, 0x22, 1, 0], zip: [0x50, 0x4B, 3, 4],
        eml: Array.from(new TextEncoder().encode('From: a@x\r\nSubject: s\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\n')),
        mbox: Array.from(new TextEncoder().encode('From a@x Mon Jan  1 00:00:00 2024\n')), emlx: Array.from(new TextEncoder().encode('120\n')), bin: [] };
      const out = [];
      const ok = e => e instanceof CC.FormatError;
      for (let k = 0; k < 420; k++) {
        const ext = Object.keys(magic)[k % 7];
        const len = [3, 40, 513, 2000, 6000][k % 5];
        const b = new Uint8Array(len);
        for (let i = 0; i < len; i++) b[i] = Math.floor(rnd() * 256);
        b.set(magic[ext].slice(0, len));
        if (ext === 'msg' && len > 0x30) { b[0x1E] = 9; b[0x1F] = 0; }
        try { const r = await CC.readFile('random.' + ext, b); for (const m of r.messages) { CC.summarise(m); CC.frameDoc(m); CC.exportEml(m); } }
        catch (e) { out.push('readFile ' + ext + ' ' + len + ': ' + e); }
        const s8 = String.fromCharCode.apply(null, b);
        const each = { readMsg: () => CC.readMsg(b), readCfb: () => CC.readCfb(b), readTnef: () => CC.readTnef(b), decompressRtf: () => CC.decompressRtf(b),
          rtfConvert: () => CC.rtfConvert(b), listZip: () => CC.listZip(b), messageFromMime: () => CC.messageFromMime(b), readMbox: () => CC.readMbox(b, 'x'),
          readEmlx: () => CC.readEmlx(b, 'x.emlx'), sanitiseHtml: () => CC.sanitiseHtml(s8), htmlToText: () => CC.htmlToText(s8), textToHtml: () => CC.textToHtml(s8),
          parseDate: () => CC.parseDate(s8), parseAddressList: () => CC.parseAddressList(s8), parseParams: () => CC.parseParams(s8), decodeWords: () => CC.decodeWords(s8),
          decodeText: () => CC.decodeText(b, s8.slice(0, 12)), qpDecode: () => CC.qpDecode(b), base64Decode: () => CC.base64Decode(b),
          scanner: () => { const sc = new CC.MboxScanner(); for (let o = 0; o < b.length; o += 13) sc.push(b.subarray(o, o + 13), o); sc.finish(); } };
        for (const [name, f] of Object.entries(each)) { try { f(); } catch (e) { if (!ok(e)) out.push(name + ' ' + ext + ' ' + len + ': ' + e); } }
      }
      return out;
    }, null, 110000);
    assert.deepEqual(failures, []);
  });
  test('truncated copies of every sample read without throwing, and what comes out can be shown and exported', { timeout: 180000 }, async () => {
    const files = H.sampleFiles().map(rel => ({ name: rel.split('/').pop(), bytes: sampleBytes(rel) }));
    const failures = await H.inWorker(async (CC, files) => {
      const out = [];
      for (const f of files) {
        const n = f.bytes.length;
        const cuts = new Set([1, 2, 5, 16, 100, 511, 512, 513, 1536, 2600]);
        for (let k = 1; k < 20; k++) cuts.add(Math.floor(n * k / 20));
        for (const c of cuts) {
          if (c >= n) continue;
          try {
            const r = await CC.readFile(f.name, f.bytes.slice(0, c));
            if (!r.file.error && !r.messages.length && !['unknown', 'zip'].includes(r.file.kind)) out.push(f.name + ' at ' + c + ': neither messages nor an error');
            for (const m of r.messages) { CC.summarise(m); CC.frameDoc(m); CC.exportEml(m); CC.emlFileName(m); }
            if (r.messages.length) { CC.exportMbox(r.messages); CC.csvIndex(r.messages.map(m => ({ msg: m }))); CC.planAttachments(r.messages, 'by-month'); CC.archiveHtml(r.messages.slice(0, 3)); }
          } catch (e) { out.push(f.name + ' at ' + c + ': ' + (e && e.stack || e)); }
        }
      }
      return out;
    }, files, 170000);
    assert.deepEqual(failures, []);
  });
  test('messages nested 40 levels deep stop at the nesting limit without throwing', { timeout: 60000 }, async () => {
    const r = await H.inWorker(async CC => {
      const enc = s => new TextEncoder().encode(s);
      let rfc = 'From: a@x.example\r\nSubject: level 40\r\n\r\nInnermost text\r\n';
      for (let k = 39; k >= 0; k--) rfc = 'From: a@x.example\r\nSubject: level ' + k + '\r\nContent-Type: message/rfc822\r\n\r\n' + rfc;
      let att = 'Subject: level 40\r\n\r\nInnermost\r\n';
      for (let k = 39; k >= 0; k--) att = 'Subject: level ' + k + '\r\nContent-Type: multipart/mixed; boundary="q' + k + '"\r\n\r\n--q' + k +
        '\r\nContent-Type: text/plain\r\n\r\nhello ' + k + '\r\n--q' + k + '\r\nContent-Type: message/rfc822\r\n\r\n' + att + '\r\n--q' + k + '--\r\n';
      let mp = 'Content-Type: text/plain\r\n\r\nDeep text\r\n';
      for (let k = 39; k >= 0; k--) mp = 'Content-Type: multipart/mixed; boundary="b' + k + '"\r\n\r\n--b' + k + '\r\n' + mp + '\r\n--b' + k + '--\r\n';
      const out = {};
      for (const [name, src] of [['rfc822', rfc], ['attached', att], ['multipart', 'Subject: deep\r\n' + mp]]) {
        const t0 = Date.now();
        const r = await CC.readFile(name + '.eml', enc(src));
        let m = r.messages[0], depth = 0;
        const all = [m];
        while (m.attachments.find(a => a.nested)) { m = m.attachments.find(a => a.nested).nested; depth++; all.push(m); }
        CC.exportMbox([r.messages[0]]); CC.archiveHtml(r.messages);
        out[name] = { depth, limit: all.some(x => x.notes.some(n => n.code === 'nested-limit')), ms: Date.now() - t0 };
      }
      return out;
    }, null, 55000);
    for (const [name, v] of Object.entries(r)) {
      assert.ok(v.limit, name + ' notes the nesting limit');
      assert.ok(v.depth <= 25, name + ' depth ' + v.depth);
      assert.ok(v.ms < 20000, name + ' took ' + v.ms + ' ms');
    }
  });
  test('TNEF and .msg items nested 40 levels deep stop at the nesting limit', { timeout: 60000 }, async t => {
    const iid = Uint8Array.from([7, 3, 2, 0, 0, 0, 0, 0, 0xC0, 0, 0, 0, 0, 0, 0, 0x46]);
    let inner = H.tnef({ props: [{ type: 0x001F, id: 0x0037, value: 'level 40' }] });
    for (let k = 39; k >= 0; k--) {
      inner = H.tnef({ props: [{ type: 0x001F, id: 0x0037, value: 'level ' + k }],
        attachments: [{ props: [{ type: 0x001F, id: 0x3707, value: 'level ' + (k + 1) }, { type: 0x000D, id: 0x3701, value: CC.concat([iid, inner]) }] }] });
    }
    const py = H.pythonJson(H.PY_PREFIX + `inner = None
for k in range(40):
    p = [(W.PT_UNICODE, 0x001A, "IPM.Note"), (W.PT_UNICODE, 0x0037, "Level %d" % (40 - k))]
    a = [] if inner is None else [([(W.PT_UNICODE, 0x3707, "Level %d" % (41 - k)), (W.PT_LONG, 0x3705, 5), (W.PT_OBJECT, 0x3701, None)], inner)]
    inner = W.msg_storage(p, "embedded", attachments=a)
top = W.msg_storage([(W.PT_UNICODE, 0x001A, "IPM.Note"), (W.PT_UNICODE, 0x0037, "Level 0")], "top",
    attachments=[([(W.PT_UNICODE, 0x3707, "Level 1"), (W.PT_LONG, 0x3705, 5), (W.PT_OBJECT, 0x3701, None)], inner)])
print(json.dumps(base64.b64encode(W.cfb_build(top)).decode()))`);
    const inputs = [['deep.dat', inner]].concat(py ? [['deep.msg', Uint8Array.from(Buffer.from(py, 'base64'))]] : []);
    const r = await H.inWorker(async (CC, inputs) => {
      const out = {};
      for (const [name, b] of inputs) {
        const f = await CC.readFile(name, b);
        let m = f.messages[0], depth = 0;
        while (m.attachments.find(a => a.nested)) { m = m.attachments.find(a => a.nested).nested; depth++; }
        out[name] = { depth, subject: m.subject, error: f.file.error };
      }
      return out;
    }, inputs, 55000);
    assert.equal(r['deep.dat'].error, null);
    assert.ok(r['deep.dat'].depth >= 20 && r['deep.dat'].depth <= 25, 'TNEF depth ' + r['deep.dat'].depth);
    if (!py) return t.skip('python3 is needed for the .msg half');
    assert.deepEqual([r['deep.msg'].error, r['deep.msg'].depth, r['deep.msg'].subject], [null, 24, 'Level 24']);
  });
});

// ---------------------------------------------------------------------------
describe('conversations', () => {
  test('normaliseSubject takes off reply and forward prefixes in several languages and list tags', () => {
    assert.equal(CC.normaliseSubject('Re: RE: Fwd: Budget'), 'budget');
    assert.equal(CC.normaliseSubject('AW: WG: Odp: [committee] Room booking'), 'room booking');
    assert.equal(CC.normaliseSubject('Re[2]:   Deposit  return'), 'deposit return');
    assert.equal(CC.conversationSubject('Re: Fwd: Deposit return'), 'Deposit return');
    assert.equal(CC.conversationSubject(''), '(no subject)');
  });
  test('quotedSplit finds Gmail, Outlook, Czech and ">" quoting, and keeps forwards whole', () => {
    assert.deepEqual(CC.quotedSplit('Fine.\n\nOn Tue, 15 Dec 2026 at 09:12, Ana <a@x.example>\nwrote:\n> Hi'),
      { fresh: 'Fine.', quoted: 'On Tue, 15 Dec 2026 at 09:12, Ana <a@x.example>\nwrote:\n> Hi' });
    assert.equal(CC.quotedSplit('Thanks.\n\n-----Original Message-----\nFrom: A').fresh, 'Thanks.');
    assert.equal(CC.quotedSplit('D\u00edky.\n\nDne \u00fat 15. 12. 2026 v 9:12 u\u017eivatel Ana <ana@x.cz> napsal:\n> Dobr\u00fd den').fresh, 'D\u00edky.');
    const outlook = 'Please deal with this.\n\n________________________________\nFrom: Tom <t@x.example>\nSent: 15 December 2026 09:12\nSubject: Invoice\n\nAttached.';
    assert.equal(CC.quotedSplit(outlook, 'RE: Invoice').fresh, 'Please deal with this.');
    assert.equal(CC.quotedSplit(outlook, 'FW: Invoice').quoted, '');
    assert.equal(CC.quotedSplit('FYI\n\n---------- Forwarded message ---------\nFrom: Tom <t@x.example>\nDate: today\n\nHi').quoted, '');
    assert.deepEqual(CC.quotedSplit('> only\n> quoted'), { fresh: '> only\n> quoted', quoted: '' });
  });
  test('threadKeys joins replies, Gmail threads and copies, and keeps the bare winmail.dat with its mailbox copy', async () => {
    const box = await read('society-inbox.mbox');
    const tnef = await read('winmail.dat');
    const msgs = [tnef.messages[0]].concat(box.messages);
    const keys = CC.threadKeys(msgs);
    const copy = box.messages.findIndex(m => m.subject === tnef.messages[0].subject) + 1;
    assert.equal(keys[0], keys[copy]);
    const agenda = msgs.map((m, i) => i).filter(i => /week 1\)$/.test(msgs[i].subject));
    assert.ok(agenda.length >= 2);
    assert.equal(new Set(agenda.map(i => keys[i])).size, 1);
    const news = msgs.map((m, i) => i).filter(i => /^This week at the union/.test(msgs[i].subject));
    assert.equal(new Set(news.map(i => keys[i])).size, news.length, 'newsletters stay apart');
  });
  test('a reply sharing only the mailbox owner with another message is not joined to it', () => {
    const mk = (from, to, subject, id) => eml('From: ' + from + '\nTo: ' + to + '\nSubject: ' + subject + '\nMessage-ID: <' + id + '>\nDate: Tue, 1 Dec 2026 10:00:00 +0000\n\nx');
    const msgs = [mk('a@sup.example', 'me@x.example', 'Invoice', 'i1'), mk('me@x.example', 'b@other.example', 'Re: Invoice', 'i2'),
      mk('c@z.example', 'me@x.example', 'Hello', 'i3'), mk('me@x.example', 'd@z.example', 'Lunch', 'i4')];
    const keys = CC.threadKeys(msgs);
    assert.notEqual(keys[0], keys[1]);
    const conv = CC.conversations(msgs);
    assert.equal(conv.size, 4);
  });
  test('a conversation record keeps the oldest message whole and cuts the quotes from later ones', () => {
    const first = eml('From: a@x.example\nSubject: Deposit\nMessage-ID: <d1>\n\nWe will deduct the cleaning.\n\nOn Mon, Ana wrote:\n> earlier');
    const reply = eml('From: b@x.example\nSubject: Re: Deposit\nMessage-ID: <d2>\nIn-Reply-To: <d1>\n\nIt was cleaned.\n\nOn Tue, A wrote:\n> We will deduct the cleaning.');
    const html = CC.recordHtml([first, reply], { conversation: true });
    assert.equal((html.match(/rec-cut/g) || []).length, 1);
    assert.match(html, /&gt; earlier/);
    assert.doesNotMatch(html, /&gt; We will deduct/);
  });
});

// ---------------------------------------------------------------------------
describe('folders', () => {
  test('folderNames: Gmail labels without the system ones, archived mail, a Thunderbird file, loose files', async () => {
    const box = (await read('society-inbox.mbox')).messages;
    const deposit = box.find(x => /^Deposit return/.test(x.subject));
    assert.deepEqual(CC.folderNames(deposit), ['Inbox']);
    assert.deepEqual(CC.folderNames(box.find(x => /^Sponsorship terms/.test(x.subject))), ['Sponsors', 'Inbox']);
    assert.deepEqual(CC.folderNames(box.find(x => /flyers/.test(x.subject))), ['Spam']);
    const tb = (await read('awkward/old-laptop-thunderbird.mbox')).messages;
    assert.deepEqual(CC.folderNames(tb[0]), ['old-laptop-thunderbird']);
    assert.deepEqual(CC.folderNames((await read('winmail.dat')).messages[0]), ['Loose messages']);
    const archived = Object.assign({}, deposit, { labels: ['Opened', 'Category Updates'] });
    assert.deepEqual(CC.folderNames(archived), ['Archive']);
    assert.deepEqual(CC.folderNames(Object.assign({}, deposit, { labels: ['Archived', 'Inbox', 'Inbox'] })), ['Archive', 'Inbox']);
  });
  test('folderList puts Inbox and Sent first and marks spam and trash to leave out', async () => {
    const box = (await read('society-inbox.mbox')).messages;
    const list = CC.folderList(box);
    assert.deepEqual(list.slice(0, 2).map(f => f.name), ['Inbox', 'Sent']);
    assert.deepEqual(list.filter(f => f.leftOut).map(f => f.name), ['Spam', 'Trash']);
    assert.equal(list.find(f => f.name === 'Spam').count, 2);
    assert.equal(CC.folderPath('Clubs/Rugby: 1st XV'), 'Clubs/Rugby 1st XV');
  });
  test('a streamed zip entry (ZipWriter start, more, end) reads back with the right bytes', async () => {
    const z = new CC.ZipWriter();
    const parts = [].concat(await z.add('a.txt', bytes('hello'), Date.UTC(2026, 0, 1)));
    z.start('box/Inbox.mbox', Date.UTC(2026, 0, 1));
    const chunks = [bytes('From a@x Mon Jan  1 00:00:00 2024\n'), bytes('Subject: one\n\nbody\n\n')];
    const stored = chunks.map(c => z.more(c));
    parts.push(...z.end(), ...stored, ...z.finish());
    const zip = CC.concat(parts);
    const list = CC.listZip(zip);
    assert.deepEqual(list.entries.map(e => e.name), ['a.txt', 'box/Inbox.mbox']);
    const data = await CC.zipEntryData(zip, list.entries[1]);
    assert.equal(Buffer.from(data).toString('latin1'), Buffer.concat(chunks).toString('latin1'));
    const py = H.python('import zipfile, sys, io, base64\nz = zipfile.ZipFile(io.BytesIO(base64.b64decode(sys.stdin.read())))\nprint(z.testzip(), z.read("box/Inbox.mbox").count(b"From "))', [], Buffer.from(zip).toString('base64'));
    if (py.ok) assert.equal(py.out.trim(), 'None 1');
  });
});

describe('folders in other languages and Thunderbird subfolders', () => {
  test('spam and deleted folders are recognised in Czech, Slovak, German and French too', () => {
    const list = CC.folderList(['Inbox', 'Ko\u0161', 'Nevy\u017e\u00e1dan\u00e1 po\u0161ta', 'Papierkorb', 'Junk-E-Mail', 'Corbeille', 'Bulk Mail', 'Projects']
      .map(l => ({ labels: [l], format: 'mbox', source: { file: 'x.mbox' } })));
    assert.deepEqual(list.filter(f => !f.leftOut).map(f => f.name), ['Inbox', 'Projects']);
  });
  test('a Thunderbird "Name.sbd" folder nests the mailboxes inside it', () => {
    const m = { labels: [], format: 'mbox', source: { file: 'Local Folders/Inbox.sbd/Clubs.sbd/Rugby' } };
    assert.deepEqual(CC.folderNames(m), ['Inbox/Clubs/Rugby']);
  });
});

describe('fingerprints', () => {
  test('Sha256 fed in pieces of every size gives the same digest as in one go and as node:crypto', () => {
    const data = new Uint8Array(70001).map((_, i) => (i * 131 + 7) & 0xFF);
    const whole = crypto.createHash('sha256').update(data).digest('hex');
    for (const step of [1, 3, 63, 64, 65, 4096, 70001]) {
      const h = new CC.Sha256();
      for (let o = 0; o < data.length; o += step) h.update(data.subarray(o, o + step));
      assert.equal(h.digest(), whole, 'step ' + step);
    }
    assert.equal(CC.sha256(data), whole);
  });
  test('checksums are written and read in the format shasum -c uses, and compared fairly', () => {
    const text = CC.checksumText([['index.csv', 'a'.repeat(64)], ['Messages/2026/x y.eml', 'b'.repeat(64)]]);
    assert.equal(text, 'a'.repeat(64) + '  index.csv\n' + 'b'.repeat(64) + '  Messages/2026/x y.eml\n');
    const back = CC.parseChecksums('\uFEFF' + text.replace('  Messages', ' *Messages').toUpperCase().replace('INDEX.CSV', 'index.csv').replace('MESSAGES/2026/X Y.EML', 'Messages/2026/x y.eml') + 'not a line\n');
    assert.deepEqual(back, [{ hash: 'a'.repeat(64), path: 'index.csv' }, { hash: 'b'.repeat(64), path: 'Messages/2026/x y.eml' }]);
    const actual = new Map([['index.csv', 'a'.repeat(64)], ['Messages/2026/x y.eml', 'c'.repeat(64)], ['extra.txt', 'd'.repeat(64)], ['checksums.sha256', 'e'.repeat(64)]]);
    assert.deepEqual(CC.compareChecksums(back.concat([{ hash: 'f'.repeat(64), path: 'gone.pdf' }]), actual),
      { matched: 1, changed: ['Messages/2026/x y.eml'], missing: ['gone.pdf'], added: ['extra.txt'] });
  });
});
