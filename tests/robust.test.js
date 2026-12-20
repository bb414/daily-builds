// Files that are broken, empty, enormous or not contacts at all: each gives a
// plain message, and nothing throws.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, sample } = require('./load_model.js');

const enc = (s) => M.utf8Encode(s);
function noise(n, seed) { const a = new Uint8Array(n); let x = seed; for (let i = 0; i < n; i++) { x = (x * 1103515245 + 12345) & 0x7fffffff; a[i] = x & 255; } return a; }
function run(name, data) {
  const r = M.readFile(name, data);
  const list = r.inner && r.inner.length ? r.inner : [r];
  const book = M.build(list.map((x, i) => ({ id: 'f' + i, name: x.name, result: x, country: 'GB' })), {});
  M.DESTINATIONS.forEach((d) => M.exportPeople(book.people, { dest: d.id }));
  return { r, list, book };
}

test('noise in any extension is refused with a reason', () => {
  ['a.vcf', 'a.csv', 'a.xlsx', 'a.txt'].forEach((n, i) => {
    const { r } = run(n, noise(4000, i + 1));
    assert.ok(r.failed, n);
    assert.match(r.issues[0].msg, /not a text file|could not be|not a zip|no contacts/);
  });
});

test('cut-short, locked and nested containers', () => {
  const x = sample('rugby-squad-2026.xlsx');
  assert.match(run('cut.xlsx', x.subarray(0, 1500)).r.issues[0].msg, /could not be read/);
  assert.equal(run('nearly.xlsx', x.subarray(0, x.length - 30)).r.contacts.length, 28, 'the directory at the end is missing, the files are not');
  assert.match(run('password-locked.xlsx', sample('awkward/password-locked.xlsx')).r.issues[0].msg, /locked with a password/);
  const nested = run('zip-in-a-zip.zip', sample('awkward/zip-in-a-zip.zip'));
  assert.equal(nested.list.length, 1);
  assert.equal(nested.list[0].contacts.length, 3);
  const locked = new Uint8Array(M.zipStore([{ name: 'a.vcf', data: enc('x') }]));
  for (let i = 0; i < locked.length - 4; i++) if (locked[i] === 0x50 && locked[i + 1] === 0x4b && (locked[i + 2] === 1 || locked[i + 2] === 3)) locked[i + (locked[i + 2] === 1 ? 8 : 6)] |= 1;
  assert.match(M.readFile('locked.zip', locked).issues.map((i) => i.msg).join(' '), /locked with a password/);
});

test('empty, header-only, unclosed and very long inputs', () => {
  assert.equal(run('only.csv', enc('First name,Last name,Mobile\r\n')).r.contacts.length, 0);
  assert.equal(run('begin.vcf', enc('BEGIN:VCARD')).r.contacts.length, 0);
  const q = run('quote.csv', enc('Name,Phone\r\n"Unclosed,07700900004\r\nBob,07700900005\r\n')).r;
  assert.match(q.issues.map((i) => i.msg).join(' '), /quotation mark is never closed/);
  const long = run('long.csv', enc('Name,Phone\r\n"' + 'x'.repeat(200000) + '",07700900003\r\n'));
  assert.equal(long.book.people[0].phones[0].value, '+44 7700 900003');
  const g = run('g.vcf', enc('BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ok Person\r\n;;;:::\r\nPHOTO;ENCODING=b:!!!!\r\nBDAY:99999999\r\nTEL:07700900002\r\nEND:VCARD\r\n'));
  assert.equal(g.book.people[0].display, 'Ok Person');
  assert.ok(g.r.issues.some((i) => /photo could not be read/.test(i.msg)));
  assert.ok(g.book.people[0].problems.some((p) => /could not be read/.test(p.msg)));
});

test('a 6,000-card file is read, merged and written in good time', () => {
  const parts = [];
  for (let i = 0; i < 6000; i++) parts.push('BEGIN:VCARD\r\nVERSION:3.0\r\nN:Family' + (i % 400) + ';Given' + i + ';;;\r\nFN:Given' + i + ' Family' + (i % 400) + '\r\nTEL;TYPE=CELL:07700 9' + String(i % 100000).padStart(5, '0') + '\r\nEND:VCARD');
  const t0 = Date.now();
  const { book } = run('big.vcf', enc(parts.join('\r\n')));
  assert.equal(book.summary.cards, 6000);
  assert.ok(Date.now() - t0 < 8000, 'took ' + (Date.now() - t0) + ' ms');
});
