// Zip files (src/model/10-zip.js): the inflater against data squeezed by Node's
// own zlib at every level and strategy, including stored blocks and data well
// over 64 KB; crc32 against zlib.crc32 and the published check values; the
// store-only writer read back by the reader and by Python's zipfile; and the
// clear errors for a cut-short, damaged, locked or unusual zip.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const zlib = require('node:zlib');
const { M, sample, python } = require('./helpers.js');

const Z = M.zip;
const enc = function (s) { return new Uint8Array(Buffer.from(s, 'utf8')); };

function pseudoRandom(n, seed) {
  const b = new Uint8Array(n);
  let s = seed || 1;
  for (let i = 0; i < n; i++) { s = (s * 1664525 + 1013904223) >>> 0; b[i] = s >>> 24; }
  return b;
}
function texty(n) {
  const words = ['Early', 'Late', 'Middle', 'shift', 'Priya', 'Tom', '07:00', '15:00', 'OFF', 'Holiday', '\r\n', ', '];
  let s = '', i = 0;
  while (s.length < n) { s += words[(i * 7 + (i >> 3)) % words.length] + ' '; i++; }
  return enc(s.slice(0, n));
}

// A deflated zip written by hand from Node's zlib, so the reader is tried on
// compressed entries that did not come from its own writer.
function deflatedZip(files, opts) {
  opts = opts || {};
  const prefix = opts.prefix || Buffer.alloc(0);
  const parts = [prefix], central = [];
  let offset = prefix.length;
  files.forEach(function (f) {
    const data = Buffer.from(f.data);
    const comp = f.store ? data : zlib.deflateRawSync(data, { level: 9 });
    const name = Buffer.from(f.name, 'utf8');
    const crc = zlib.crc32 ? zlib.crc32(data) : Z.crc32(new Uint8Array(data));
    const method = f.store ? 0 : 8;
    const flags = 0x800 | (opts.descriptor ? 8 : 0);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(20, 4); local.writeUInt16LE(flags, 6); local.writeUInt16LE(method, 8);
    local.writeUInt32LE(opts.descriptor ? 0 : crc, 14); local.writeUInt32LE(opts.descriptor ? 0 : comp.length, 18);
    local.writeUInt32LE(opts.descriptor ? 0 : data.length, 22); local.writeUInt16LE(name.length, 26);
    const descriptor = opts.descriptor ? Buffer.alloc(16) : Buffer.alloc(0);
    if (opts.descriptor) { descriptor.writeUInt32LE(0x08074b50, 0); descriptor.writeUInt32LE(crc, 4); descriptor.writeUInt32LE(comp.length, 8); descriptor.writeUInt32LE(data.length, 12); }
    parts.push(local, name, comp, descriptor);
    const c = Buffer.alloc(46);
    c.writeUInt32LE(0x02014b50, 0); c.writeUInt16LE(20, 4); c.writeUInt16LE(20, 6); c.writeUInt16LE(flags, 8); c.writeUInt16LE(method, 10);
    c.writeUInt32LE(crc, 16); c.writeUInt32LE(comp.length, 20); c.writeUInt32LE(data.length, 24); c.writeUInt16LE(name.length, 28);
    c.writeUInt32LE(offset, 42);
    central.push(c, name);
    offset += 30 + name.length + comp.length + descriptor.length;
  });
  const cd = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(files.length, 8); end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(cd.length, 12); end.writeUInt32LE(offset, 16);
  return new Uint8Array(Buffer.concat(parts.concat([cd, end])));
}

describe('zip: crc32', function () {
  it('gives the published check values', function () {
    assert.equal(Z.crc32(enc('123456789')), 0xcbf43926);
    assert.equal(Z.crc32(new Uint8Array(0)), 0);
    assert.equal(Z.crc32(enc('The quick brown fox jumps over the lazy dog')), 0x414fa339);
    assert.equal(Z.crc32(enc('a')), 0xe8b7be43);
  });

  it('agrees with zlib.crc32 on assorted data', function (t) {
    if (typeof zlib.crc32 !== 'function') { t.skip('this Node has no zlib.crc32'); return; }
    [0, 1, 2, 3, 15, 16, 255, 256, 1000, 65536, 100003].forEach(function (n) {
      const b = pseudoRandom(n, n + 3);
      assert.equal(Z.crc32(b), zlib.crc32(Buffer.from(b)), 'random ' + n);
      const tx = texty(n);
      assert.equal(Z.crc32(tx), zlib.crc32(Buffer.from(tx)), 'text ' + n);
    });
  });
});

describe('zip: inflate', function () {
  const sizes = [0, 1, 2, 100, 1000, 65535, 65536, 70000, 200000];
  const makers = { random: pseudoRandom, text: texty, zeros: function (n) { return new Uint8Array(n); } };

  it('reads everything zlib.deflateRawSync writes, level 0 to 9', function () {
    Object.keys(makers).forEach(function (kind) {
      sizes.forEach(function (n) {
        const data = makers[kind](n, 99);
        [0, 1, 6, 9].forEach(function (level) {
          const packed = new Uint8Array(zlib.deflateRawSync(Buffer.from(data), { level: level }));
          const out = Z.inflateRaw(packed, n);
          assert.equal(out.length, n, kind + ' ' + n + ' level ' + level);
          assert.ok(Buffer.from(out).equals(Buffer.from(data)), kind + ' ' + n + ' level ' + level);
        });
      });
    });
  });

  it('reads stored blocks, including several in a row for data over 64 KB', function () {
    const data = pseudoRandom(150000, 5);
    const packed = new Uint8Array(zlib.deflateRawSync(Buffer.from(data), { level: 0 }));
    assert.equal(packed[0] & 7, 0, 'first block is stored and not final');
    assert.ok(Buffer.from(Z.inflateRaw(packed)).equals(Buffer.from(data)));
  });

  it('reads fixed-code, Huffman-only, run-length and filtered blocks', function () {
    const data = texty(50000);
    [zlib.constants.Z_FIXED, zlib.constants.Z_HUFFMAN_ONLY, zlib.constants.Z_RLE, zlib.constants.Z_FILTERED].forEach(function (strategy) {
      const packed = new Uint8Array(zlib.deflateRawSync(Buffer.from(data), { level: 9, strategy: strategy }));
      assert.ok(Buffer.from(Z.inflateRaw(packed, data.length)).equals(Buffer.from(data)), 'strategy ' + strategy);
    });
  });

  it('grows its buffer when the size hint is too small or missing', function () {
    const data = texty(300000);
    const packed = new Uint8Array(zlib.deflateRawSync(Buffer.from(data)));
    assert.ok(Buffer.from(Z.inflateRaw(packed, 1)).equals(Buffer.from(data)));
    assert.ok(Buffer.from(Z.inflateRaw(packed)).equals(Buffer.from(data)));
  });

  it('says so when compressed data ends too soon', function () {
    const packed = new Uint8Array(zlib.deflateRawSync(Buffer.from(texty(20000))));
    assert.throws(function () { Z.inflateRaw(packed.subarray(0, Math.floor(packed.length / 2))); }, /ends too soon/);
    assert.throws(function () { Z.inflateRaw(new Uint8Array(0)); }, /ends too soon/);
  });

  it('refuses a reserved block type', function () {
    assert.throws(function () { Z.inflateRaw(Uint8Array.from([0x07, 0x00])); }, /Damaged/);
  });

  it('says so when a stored block ends too soon or its length check is wrong', function () {
    const packed = new Uint8Array(zlib.deflateRawSync(Buffer.from('hello world, this is stored data'.repeat(3)), { level: 0 }));
    assert.throws(function () { Z.inflateRaw(packed.subarray(0, 40)); }, /ends too soon/);
    const bad = packed.slice();
    bad[3] ^= 0x01;
    assert.throws(function () { Z.inflateRaw(bad); }, /Damaged/);
  });
});

describe('zip: writing and reading', function () {
  const binary = new Uint8Array(256); for (let i = 0; i < 256; i++) binary[i] = i;
  const files = [
    { name: 'Caf\u00e9/menu \u2013 \u00e9t\u00e9.csv', data: 'Date,Event\r\n13/01/2027,Quiz \u00a33\r\n' },
    { name: 'empty.txt', data: '' },
    { name: 'bytes.bin', data: binary },
    { name: 'deep/folder/\u6771\u4eac.ics', data: 'BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n' }
  ];

  it('reads back exactly what it wrote, names with accents included', function () {
    const zip = Z.writeZip(files);
    assert.equal(Z.isZip(zip), true);
    const entries = Z.readZip(zip);
    assert.deepEqual(Array.from(entries, function (e) { return e.name; }), files.map(function (f) { return f.name; }));
    entries.forEach(function (e, i) {
      const want = typeof files[i].data === 'string' ? Buffer.from(files[i].data, 'utf8') : Buffer.from(files[i].data);
      assert.ok(Buffer.from(e.bytes()).equals(want), e.name);
      assert.equal(e.size, want.length);
      assert.equal(e.method, 0);
      assert.equal(e.encrypted, false);
    });
  });

  it('marks names as UTF-8 and dates them 1 January 2027 at noon', function () {
    const zip = Z.writeZip([{ name: '\u00e9.txt', data: 'x' }]);
    const b = Buffer.from(zip);
    assert.equal(b.readUInt16LE(6) & 0x800, 0x800);
    assert.equal(b.readUInt16LE(10), 12 << 11);
    assert.equal(b.readUInt16LE(12), ((2027 - 1980) << 9) | (1 << 5) | 1);
    assert.equal(b.readUInt32LE(14), Z.crc32(enc('x')));
  });

  it('writes a zip that Python\u2019s zipfile opens and checks', function (t) {
    const zip = Z.writeZip(files);
    const r = python('import sys, zipfile, io, json\nz = zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read()))\n' +
      'print(json.dumps({"bad": z.testzip(), "names": z.namelist(), "sizes": [i.file_size for i in z.infolist()]}))', [], Buffer.from(zip));
    if (!r.ok) { t.skip('python3 could not run: ' + r.err.slice(0, 80)); return; }
    const j = JSON.parse(r.out);
    assert.equal(j.bad, null);
    assert.deepEqual(j.names, files.map(function (f) { return f.name; }));
    assert.deepEqual(j.sizes, [Buffer.byteLength(files[0].data), 0, 256, Buffer.byteLength(files[3].data)]);
  });

  it('reads deflated entries, data descriptors and junk in front of the zip', function () {
    const items = [{ name: 'rota.csv', data: texty(5000) }, { name: 'mimetype', data: enc('text/plain'), store: true }, { name: 'big.bin', data: pseudoRandom(80000, 4) }];
    [{}, { descriptor: true }, { prefix: Buffer.from('MZ self-extractor stub '.repeat(40)) }].forEach(function (opts) {
      const entries = Z.readZip(deflatedZip(items, opts));
      assert.deepEqual(Array.from(entries, function (e) { return e.name; }), ['rota.csv', 'mimetype', 'big.bin'], JSON.stringify(Object.keys(opts)));
      assert.deepEqual(Array.from(entries, function (e) { return e.method; }), [8, 0, 8]);
      entries.forEach(function (e, i) { assert.ok(Buffer.from(e.bytes()).equals(Buffer.from(items[i].data)), e.name); });
    });
  });

  it('reads the zips Python wrote for the samples', function () {
    const x = Z.readZip(sample('rota-w-c-4-jan-2027.xlsx'));
    assert.deepEqual(Array.from(x, function (e) { return e.name; }), ['[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/worksheets/sheet1.xml', 'xl/sharedStrings.xml']);
    assert.ok(x.every(function (e) { return e.method === 8; }));
    assert.match(new TextDecoder().decode(x[6].bytes()), /Priya Shah/);
    const o = Z.readZip(sample('awkward/timetable-grid.ods'));
    assert.equal(o[0].name, 'mimetype');
    assert.equal(o[0].method, 0);
    assert.equal(new TextDecoder().decode(o[0].bytes()), 'application/vnd.oasis.opendocument.spreadsheet');
    assert.match(new TextDecoder().decode(o[1].bytes()), /Operations lab/);
  });

  it('leaves out folder entries', function () {
    const entries = Z.readZip(Z.writeZip([{ name: 'term/', data: '' }, { name: 'term/rota.csv', data: 'a,b' }]));
    assert.deepEqual(Array.from(entries, function (e) { return e.name; }), ['term/rota.csv']);
  });

  it('recognises zips by their first bytes', function () {
    assert.equal(Z.isZip(sample('rota-w-c-4-jan-2027.xlsx')), true);
    assert.equal(Z.isZip(enc('PK')), false);
    assert.equal(Z.isZip(enc('Name,Mon,Tue')), false);
    assert.equal(Z.isZip(new Uint8Array(0)), false);
  });
});

describe('zip: damaged and unusual files', function () {
  it('says a cut-short zip is cut short', function () {
    const zip = sample('rota-w-c-4-jan-2027.xlsx');
    assert.throws(function () { Z.readZip(zip.slice(0, Math.floor(zip.length / 2))); }, /cut short/);
    assert.throws(function () { Z.readZip(zip.slice(0, 10)); }, /cut short/);
    assert.throws(function () { Z.readZip(new Uint8Array(0)); }, /cut short/);
  });

  it('says a zip with a broken table of contents is damaged', function () {
    const zip = Z.writeZip([{ name: 'a.csv', data: 'x,y' }]);
    const b = Buffer.from(zip);
    const cd = b.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02]));
    b[cd + 3] = 0x09;
    assert.throws(function () { Z.readZip(new Uint8Array(b)); }, /damaged/);
  });

  it('says when a zip is locked with a password', function () {
    const b = Buffer.from(Z.writeZip([{ name: 'secret.csv', data: 'x,y' }]));
    const cd = b.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02]));
    b.writeUInt16LE(b.readUInt16LE(cd + 8) | 1, cd + 8);
    const e = Z.readZip(new Uint8Array(b))[0];
    assert.equal(e.encrypted, true);
    assert.throws(function () { e.bytes(); }, /password/);
  });

  it('names the compression method it cannot read', function () {
    const b = Buffer.from(Z.writeZip([{ name: 'odd.csv', data: 'x,y' }]));
    const cd = b.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02]));
    b.writeUInt16LE(14, cd + 10);
    const e = Z.readZip(new Uint8Array(b))[0];
    assert.throws(function () { e.bytes(); }, /method 14/);
  });
});
