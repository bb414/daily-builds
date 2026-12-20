// Tests of the browser app's model, run with:  node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { M, ROOT, sample, sampleBook } = require('./load_model.js');

const enc = (s) => M.utf8Encode(s);
const td = new TextDecoder();
function bookOf(name, text, country) {
  const r = M.readFile(name, typeof text === 'string' ? enc(text) : text);
  return M.build([{ id: 'f1', name, result: r, country: country || 'GB' }], {});
}

test('phone numbers: UK forms people write', () => {
  const ok = (raw, want, fix) => { const p = M.parsePhone(raw, 'GB'); assert.equal(p.status, 'ok', raw); assert.equal(M.formatPhone(p, 'international'), want); if (fix) assert.deepEqual(p.fixes, [fix]); };
  ok('07700 900461', '+44 7700 900461');
  ok('7700900461', '+44 7700 900461', 'zero');
  ok('0044 7700 900461', '+44 7700 900461', '00');
  ok('+44 (0)7700 900461', '+44 7700 900461');
  ok('+44 07700 900461', '+44 7700 900461', 'trunk');
  ok('447700900461', '+44 7700 900461', 'plus');
  ok('020 7946 0123', '+44 20 7946 0123');
  ok('0113 496 0582', '+44 113 496 0582');
  ok('01632 960481', '+44 1632 960481');
  const sci = M.parsePhone('7.700900461E+09', 'GB');
  assert.equal(M.formatPhone(sci, 'international'), '+44 7700 900461');
  assert.deepEqual(sci.fixes, ['sci', 'zero']);
  assert.equal(M.formatPhone(M.parsePhone('07700900461', 'GB'), 'national', 'GB'), '07700 900461');
  assert.equal(M.formatPhone(M.parsePhone('07700900461', 'GB'), 'e164'), '+447700900461');
  assert.equal(M.parsePhone('07700900461', 'GB').type, 'mobile');
  assert.equal(M.parsePhone('0113 496 0582', 'GB').type, 'landline');
});

test('phone numbers: what cannot be mended is said, not guessed', () => {
  assert.equal(M.parsePhone('7.7009E+09', 'GB').status, 'lost');
  assert.equal(M.parsePhone('901', 'GB').status, 'short');
  assert.equal(M.parsePhone('1-800-FLOWERS', 'US').status, 'words');
  assert.equal(M.parsePhone('07700 9009', 'GB').status, 'invalid');
  assert.equal(M.parsePhone('603 555 214', 'GB').status, 'invalid', 'a Czech number is not a British one with a 0 missing');
  assert.equal(M.parsePhone('0113 496 0582 ext 214', 'GB').ext, '214');
  assert.deepEqual(M.splitPhones('07700 900344 / 0113 496 0911'), ['07700 900344', '0113 496 0911']);
});

test('phone numbers: other countries', () => {
  const f = (raw, c) => M.formatPhone(M.parsePhone(raw, c), 'international');
  assert.equal(f('603 555 214', 'CZ'), '+420 603 555 214');
  assert.equal(f('0905 123 456', 'SK'), '+421 905 123 456');
  assert.equal(f('9123 4567', 'SG'), '+65 9123 4567');
  assert.equal(f('(202) 555-0143', 'US'), '+1 202 555 0143');
  assert.equal(f('06 12 34 56 78', 'FR'), '+33 6 12 34 56 78');
  assert.equal(f('+353 85 555 0142', 'GB'), '+353 85 555 0142');
  assert.equal(M.formatPhone(M.parsePhone('(202) 555-0143', 'US'), 'national', 'US'), '(202) 555-0143');
});

test('names: casing, order and family words', () => {
  assert.equal(M.recase('OSCAR MACLEOD'), 'Oscar MacLeod');
  assert.equal(M.recase("FLORENCE O'BRIEN"), "Florence O'Brien");
  assert.equal(M.recase('ludwig van beethoven'), 'Ludwig van Beethoven');
  assert.equal(M.recase('JP SMITH-JONES'), 'JP Smith-Jones');
  const s = M.splitName('PATEL, Sam');
  assert.equal(s.family, 'PATEL'); assert.equal(s.given, 'Sam'); assert.ok(s.flipped);
  const v = M.splitName('Dr Anna van der Berg');
  assert.equal(v.prefix, 'Dr'); assert.equal(v.family, 'van der Berg');
  assert.equal(M.splitName('Robert Hartley, Jr.').family, 'Hartley');
  assert.equal(M.kinWord('Mum'), 'mum');
  assert.equal(M.kinWord('Dad work'), 'dad');
  assert.equal(M.kinWord('Babička'), 'babicka');
  assert.equal(M.kinWord('Dad Hartley'), '');
  assert.ok(M.sameFirstName('jonno', 'jon'));
  assert.ok(M.sameFirstName('matt', 'matthew'));
  assert.ok(!M.sameFirstName('sam', 'samir'));
});

test('emails and dates', () => {
  assert.equal(M.readEmail('Rob Hartley <Rob.Hartley@Example.NET>').value, 'Rob.Hartley@example.net');
  assert.equal(M.readEmail('a.b.c+club@googlemail.com').key, 'abc@gmail.com');
  assert.equal(M.readEmail('ella@gmial.com').suggestion, 'ella@gmail.com');
  assert.equal(M.readEmail('/o=ExchangeLabs/ou=Exchange Administrative Group/cn=Recipients/cn=abc').status, 'exchange');
  assert.equal(M.readEmail('not an email').status, 'invalid');
  assert.deepEqual(M.parseDate('15/04/1968'), { y: 1968, m: 4, d: 15 });
  assert.deepEqual(M.parseDate('1604-07-22'), { y: null, m: 7, d: 22 });
  assert.deepEqual(M.parseDate('--0722'), { y: null, m: 7, d: 22 });
  assert.deepEqual(M.parseDate('12 OCT 1985'), { y: 1985, m: 10, d: 12 });
  assert.equal(M.parseDate('0/0/00'), null);
  assert.equal(M.parseDate('31/02/1990'), undefined);
  assert.equal(M.isoDate({ y: null, m: 7, d: 22 }), '--07-22');
});

test('text: encodings are worked out from the bytes', () => {
  assert.equal(M.decodeText(new Uint8Array([0xef, 0xbb, 0xbf, 0x41])).encoding, 'utf-8');
  assert.equal(M.decodeText(new Uint8Array([0xff, 0xfe, 0x41, 0, 0x42, 0])).text, 'AB');
  const cz = M.decodeText(new Uint8Array([0x44, 0x76, 0x6f, 0xf8, 0xe1, 0x6b, 0x20, 0x8a, 0x74, 0x9a, 0x70, 0xe1, 0x6e, 0x65, 0x6b]));
  assert.equal(cz.encoding, 'windows-1250'); assert.equal(cz.text, 'Dvořák Štšpánek');
  const we = M.decodeText(new Uint8Array([0x52, 0x65, 0x6e, 0xe9, 0x65]));
  assert.equal(we.encoding, 'windows-1252'); assert.equal(we.text, 'Renée');
});

test('vCard 2.1 with quoted-printable, folded lines and a photo', () => {
  const v = 'BEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=4E=6F=76=C3=A1=6B;=4A=69=C5=99=C3=\r\n=AD;;;\r\nTEL;CELL;PREF:07700900461\r\nNOTE;encoding=quoted-printable:caf=C3=A9\r\nEND:VCARD\r\n';
  const r = M.readFile('old.vcf', enc(v));
  assert.equal(r.contacts.length, 1);
  assert.equal(r.contacts[0].n.given, 'Jiří');
  assert.equal(r.contacts[0].n.family, 'Novák');
  assert.equal(r.contacts[0].note, 'café');
  assert.equal(r.contacts[0].phones[0].type, 'mobile');
});

test('vCard 3.0 from an iPhone: item labels, no-year birthday, escaped note', () => {
  const r = M.readFile('iphone-export.vcf', sample('awkward/iphone-export.vcf'));
  const c = M.tidyContact(r.contacts[0], { country: 'GB' }, 'x:1');
  assert.equal(c.display, 'Morag Fairbairn');
  assert.equal(c.phones[1].label, 'Allotment shed');
  assert.deepEqual(c.bday, { y: null, m: 7, d: 22 });
  assert.equal(c.note, 'Plot 14, by the gate.\nBrings eggs on Saturdays.');
  assert.equal(c.org, 'Copperbeech Surveyors');
  assert.ok(c.photo && c.photo.mime === 'image/png');
});

test('awkward files are read or refused with a reason', () => {
  const read = (n) => M.readFile(n, sample('awkward/' + n));
  assert.equal(read('cut-short.vcf').contacts.length, 5);
  assert.match(read('cut-short.vcf').issues[0].msg, /stops part way/);
  assert.match(read('not-really-contacts.vcf').issues[0].msg, /picture/);
  assert.match(read('empty.csv').issues[0].msg, /empty/);
  assert.equal(read('outlook-mac-utf16.vcf').encoding, 'utf-16le');
  assert.equal(read('excel-semicolons.csv').encoding, 'windows-1250');
  const semi = read('excel-semicolons.csv').contacts[0];
  assert.equal(semi.n.given, 'Ondřej'); assert.equal(semi.n.family, 'Dvořák'); assert.equal(semi.note, 'Kuchař; restaurace U Lípy');
  const t = read('takeout.zip');
  assert.equal(t.inner.length, 1); assert.equal(t.inner[0].contacts.length, 5);
  const l = read('thunderbird.ldif');
  assert.equal(l.contacts[1].fn, 'Aleš Krejčí');
  assert.equal(l.contacts[1].phones[0].value, '+420 777 555 012');
  const p = read('committee-pasted.txt');
  assert.equal(p.contacts.length, 4);
  assert.equal(p.contacts[1].title, 'Treasurer');
  assert.equal(p.contacts[1].fn, 'Callum Ward');
  assert.equal(p.contacts[3].phones.length, 2);
  assert.match(M.readFile('a.xls', new Uint8Array([0xd0, 0xcf, 0x11, 0xe0, 1, 2])).issues[0].msg, /old Excel/);
  assert.match(M.readFile('a.vcf', enc('<!doctype html><html></html>')).issues[0].msg, /web page/);
});

test('spreadsheets: title rows, guessed columns and numbers Excel shortened', () => {
  const r = M.readFile('rugby-squad-2026.xlsx', sample('rugby-squad-2026.xlsx'));
  assert.equal(r.table.headerRow, 2);
  assert.deepEqual(r.table.mapping, ['name', 'tonote', 'mobile', 'email', 'tonote', 'tonote', 'skip']);
  assert.equal(r.contacts.length, 28);
  const book = M.build([{ id: 'f1', name: 'squad', result: r, country: 'GB' }], {});
  const sam = book.people.find((p) => p.display === 'Sam Patel');
  assert.ok(sam.changes.some((c) => c.why === 'written in capitals'));
  assert.ok(book.people.every((p) => p.phones.every((ph) => ph.status === 'ok')));
  const g = M.readFile('template.csv', sample('template.csv'));
  assert.equal(g.table.kind, 'generic');
  assert.deepEqual(g.table.mapping.slice(0, 6), ['given', 'family', 'mobile', 'home', 'work', 'email']);
});

test('the sample book: doubles found and kept apart where they should be', () => {
  const { book } = sampleBook();
  assert.equal(book.summary.cards, 288);
  assert.equal(book.summary.people, 168);
  const dad = book.people.find((p) => p.display === 'Robert Hartley');
  assert.deepEqual(dad.nick, ['Dad']);
  assert.equal(dad.cardIds.length, 3);
  const mum = book.people.find((p) => p.display === 'Helen Hartley');
  assert.deepEqual(mum.nick, ['Mum']);
  assert.notEqual(dad.id, mum.id, 'a shared home landline does not make two people one');
  assert.ok(book.doubles.apart.some((a) => a.kind === 'shared'));
  assert.ok(book.doubles.apart.filter((a) => a.kind === 'maybe').length >= 1, 'different Sam Patels stay apart');
  const wl = book.people.find((p) => p.display === 'Wei Ling Tan');
  assert.equal(wl.cardIds.length, 2, 'family name first in one export, last in the other');
  const ella = book.people.find((p) => p.display === 'Ella Brooks');
  assert.equal(ella.cardIds.length, 3);
  const dan = book.people.find((p) => p.display === 'Daniel Ashworth');
  assert.ok(dan.problems.some((p) => /last digits are gone/.test(p.msg)));
});

test('decisions, choices and edits change the people', () => {
  const { book } = sampleBook();
  const dadGroup = book.doubles.groups.find((g) => g.reasons.some((r) => /Dad/.test(r)));
  const apart = M.build(sampleBook().files, { decisions: { [dadGroup.id]: { action: 'apart' } } });
  assert.equal(apart.people.length, 170);
  const out = M.build(sampleBook().files, { decisions: { [dadGroup.id]: { action: 'merge', out: [dadGroup.cards[0]] } } });
  assert.equal(out.people.length, 169);
  const dad = book.people.find((p) => p.display === 'Robert Hartley');
  const robIdx = dad.alternatives.names.find((n) => n.text === 'Rob Hartley').i;
  const chosen = M.build(sampleBook().files, { choices: { [dad.id]: { name: robIdx } } });
  assert.ok(chosen.people.some((p) => p.display === 'Rob Hartley'));
  const omitted = M.build(sampleBook().files, { edits: { [dad.id]: { omit: true } } });
  assert.equal(omitted.summary.people, 167);
});

test('every destination reads back with nobody lost', () => {
  const { book } = sampleBook();
  M.DESTINATIONS.filter((d) => M.CONTACT_FORMATS[d.format]).forEach((d) => {
    const ex = M.exportPeople(book.people, { dest: d.id });
    assert.equal(ex.files.length, 1, d.id);
    const back = bookOf(ex.files[0].name, ex.files[0].data);
    const cmp = M.compareBooks(book.people, back.people);
    assert.equal(cmp.missing.length, 0, d.id + ' lost ' + JSON.stringify(cmp.missing.slice(0, 2)));
    const numbersLost = cmp.changed.filter((c) => c.lost.some((x) => /number|email/.test(x)));
    assert.equal(numbersLost.length, 0, d.id + ': ' + JSON.stringify(numbersLost.slice(0, 2)));
  });
});

test('vCard writing: folding, escaping, versions and splitting', () => {
  const { book } = sampleBook();
  const dad = book.people.find((p) => p.display === 'Robert Hartley');
  const v3 = M.vcard(dad, { version: '3.0', noYear: 'apple' }).text;
  assert.match(v3, /^BEGIN:VCARD\r\nVERSION:3\.0\r\n/);
  assert.match(v3, /NOTE:Prefers a call after 6pm\.\\nWork mobile is the same number\./);
  assert.match(v3, /NICKNAME:Dad/);
  v3.split('\r\n').forEach((l) => assert.ok(M.utf8Encode(l).length <= 75, l));
  const jiri = book.people.find((p) => p.display === 'Jiří Novák');
  assert.match(M.vcard(jiri, { version: '2.1' }).text, /FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Ji=C5=99=C3=AD Nov=C3=A1k/);
  const each = M.exportPeople(book.people, { dest: 'iphone', split: 'each' });
  assert.equal(each.files.length, 168);
  assert.equal(new Set(each.files.map((f) => f.name)).size, 168, 'file names are unique');
  const chunks = M.exportPeople(book.people, { dest: 'android', split: 100 });
  assert.equal(chunks.files.length, 2);
  const noYear = { name: { given: 'A', family: 'B' }, display: 'A B', nick: [], phones: [], emails: [], addrs: [], urls: [], cats: [], extras: [], phonetic: {}, note: '', bday: { y: null, m: 7, d: 22 } };
  assert.match(M.vcard(noYear, { version: '3.0', noYear: 'apple' }).text, /BDAY;X-APPLE-OMIT-YEAR=1604:1604-07-22/);
  assert.match(M.vcard(noYear, { version: '4.0' }).text, /BDAY:--0722/);
  assert.deepEqual(M.vcard(noYear, { version: '2.1' }).skipped, ['birthday with no year']);
});

test('Outlook, Google and spreadsheet files', () => {
  const { book } = sampleBook();
  const o = new TextDecoder('utf-8', { ignoreBOM: true }).decode(M.exportPeople(book.people, { dest: 'outlook' }).files[0].data);
  assert.ok(o.startsWith('\ufeffFirst Name,Middle Name,Last Name'));
  const g = td.decode(M.exportPeople(book.people, { dest: 'google' }).files[0].data);
  assert.match(g, /\* myContacts ::: Family/);
  const x = M.exportPeople(book.people, { dest: 'sheet' }).files[0];
  const sheets = M.readXlsx(x.data);
  assert.equal(sheets[0].rows.length, 169);
  assert.equal(sheets[0].rows[0][0], 'Name');
  assert.ok(sheets[0].rows.some((r) => r[4] === '+44 7700 900548'), 'numbers stay text');
  const ch = M.changesCsv(book.people);
  assert.match(ch, /the 0 at the start had gone/);
});

test('zip and inflate round trip, CSV quoting and sniffing', () => {
  const z = M.zipStore([{ name: 'a.txt', data: enc('hello') }, { name: 'ž.vcf', data: enc('x') }]);
  const u = M.unzip(z);
  assert.equal(td.decode(u.read('a.txt')), 'hello');
  assert.equal(u.entries[1].name, 'ž.vcf');
  const zlib = require('zlib');
  const big = enc('Hartley '.repeat(5000));
  assert.deepEqual(M.inflateRaw(new Uint8Array(zlib.deflateRawSync(Buffer.from(big)))), big);
  assert.deepEqual(Array.from(M.parseCSV('a,"b, c","d ""e"""\r\n1,2,3')), [['a', 'b, c', 'd "e"'], ['1', '2', '3']]);
  assert.equal(M.sniffDelimiter('a;b;c\n1;2;3\n'), ';');
  assert.equal(M.csvText([['x', 'a,b', ' y']]), 'x,"a,b"," y"\r\n');
});

test('compareBooks finds who went missing on the way', () => {
  const { book } = sampleBook();
  const kept = book.people.filter((p) => p.display !== 'Robert Hartley');
  const ex = M.exportPeople(kept, { dest: 'iphone' });
  const back = bookOf('back.vcf', ex.files[0].data).people;
  const cmp = M.compareBooks(book.people, back);
  assert.deepEqual(cmp.missing.map((m) => m.display), ['Robert Hartley']);
  assert.equal(cmp.extra.length, 0);
  const same = M.compareBooks(book.people, bookOf('all.vcf', M.exportPeople(book.people, { dest: 'iphone' }).files[0].data).people);
  assert.equal(same.missing.length, 0);
  assert.equal(same.extra.length, 0);
});

test('the page has no network requests and keeps the model block intact', () => {
  const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
  assert.ok(!/<script[^>]+src=/i.test(html), 'no external scripts');
  assert.ok(!/<link[^>]+href=/i.test(html), 'no external stylesheets');
  assert.ok(!/https?:\/\/(?!www\.w3\.org|schemas\.openxmlformats\.org|scripts\.sil\.org)/.test(html.replace(/data:[^)'"]+/g, '')), 'no outside addresses');
  assert.ok(!html.includes('\u2014'), 'no em dashes');
});

test('LibreOffice sheets, LinkedIn connections and iCloud groups', () => {
  const ods = M.readFile('libreoffice-committee.ods', sample('awkward/libreoffice-committee.ods'));
  assert.equal(ods.what, 'LibreOffice spreadsheet');
  assert.equal(ods.table.headerRow, 2);
  assert.deepEqual(ods.table.mapping, ['title', 'name', 'mobile', 'email', 'bday']);
  assert.equal(ods.contacts.length, 3);
  assert.equal(ods.contacts[1].fn, 'Callum Ward', 'text:s is a space');
  const kemi = M.tidyContact(ods.contacts[0], { country: 'GB' }, 'x:1');
  assert.equal(kemi.phones[0].value, '+44 7700 900341');
  assert.deepEqual(kemi.bday, { y: 2004, m: 5, d: 14 });
  const li = M.readFile('linkedin-connections.csv', sample('awkward/linkedin-connections.csv'));
  assert.equal(li.what, 'LinkedIn connections export (CSV)');
  assert.equal(li.contacts.length, 3);
  assert.equal(li.contacts[1].title, 'Associate, Strategy');
  assert.equal(li.contacts[1].org, 'Wexley & Hale');
  assert.match(li.contacts[0].note, /Connected On: 03 Nov 2026/);
  const ic = M.readFile('icloud-with-groups.vcf', sample('awkward/icloud-with-groups.vcf'));
  assert.equal(ic.contacts.length, 2);
  assert.deepEqual(ic.contacts[1].cats, ['Committee 2026', 'Socials'], 'groups become labels and myContacts is dropped');
  assert.match(ic.issues[0].msg, /contact groups became labels/);
});

test('birthday calendar and mailing list', () => {
  const { book } = sampleBook();
  const ics = M.exportPeople(book.people, { dest: 'birthdays', reminder: 'day', stamp: '20261220T120000Z' });
  const text = td.decode(ics.files[0].data);
  assert.equal(ics.count, (text.match(/BEGIN:VEVENT/g) || []).length);
  assert.match(text, /SUMMARY:Robert Hartley's birthday\r\n/);
  assert.match(text, /DTSTART;VALUE=DATE:19660412\r\nRRULE:FREQ=YEARLY\r\n/);
  assert.match(text, /TRIGGER:PT9H/);
  assert.match(M.readFile('birthdays.ics', ics.files[0].data).issues[0].msg, /calendar/);
  const leap = { id: 'x', display: 'Leap Lass', name: {}, bday: { y: null, m: 2, d: 29 } };
  const lt = M.birthdaysIcs([leap], { stamp: '20261220T120000Z' }).text;
  assert.match(lt, /DTSTART;VALUE=DATE:20000229\r\nRRULE:FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1/);
  assert.match(lt, /SUMMARY:Leap Lass's birthday/);
  assert.match(M.birthdaysIcs([{ id: 'y', display: 'James', name: {}, bday: { y: 1990, m: 1, d: 2 } }], {}).text, /SUMMARY:James's birthday/);
  const ml = M.exportPeople(book.people, { dest: 'mailing' });
  const mt = new TextDecoder('utf-8', { ignoreBOM: true }).decode(ml.files[0].data);
  assert.ok(mt.startsWith('\ufeffEmail Address,First Name,Last Name,Name,Labels\r\n'));
  assert.equal(ml.count, book.people.filter((p) => p.emails.some((e) => e.status !== 'invalid')).length);
  assert.match(ml.notes[0], /with no email/);
});

test('before saving: the checks and what they carry', () => {
  const { book } = sampleBook();
  const pf = M.preflight(book.people, { dest: 'iphone' });
  assert.deepEqual(pf.map((x) => x.id), ['lost', 'typos', 'noname']);
  assert.equal(pf[1].fixes[0].fix, 'orla.palmer@example.com');
  const orla = book.people.find((p) => p.display === 'Orla Palmer');
  const fixed = M.build(sampleBook().files, { edits: { [orla.id]: { emailFix: { 'orla.palmer@exmaple.com': 'orla.palmer@example.com' } } } });
  assert.deepEqual(M.preflight(fixed.people, { dest: 'iphone' }).map((x) => x.id), ['lost', 'noname']);
  const o2 = fixed.people.find((p) => p.display === 'Orla Palmer');
  assert.equal(o2.emails.filter((e) => e.value === 'orla.palmer@example.com').length, 1, 'no doubled email after the fix');
  assert.deepEqual(M.preflight(book.people, { dest: 'birthdays' }), []);
  const dan = book.people.find((p) => p.display === 'Daniel Ashworth');
  assert.ok(!/7\.7009E/.test(M.vcard(dan, { version: '3.0' }).text), 'a ruined number is not written out');
});

test('names: short forms and middle words', () => {
  const card = (display, given, family) => ({ display, name: { given, family }, kin: '', noName: false });
  const rel = (a, b) => M.nameRelation(a, b, ...[a, b].map((c) => ({ tokens: M.tokens(c.display), key: M.tokens(c.display).slice().sort().join(' ') })));
  assert.equal(rel(card('Han Ashby'), card('Hannah Ashby')), 'similar', 'Han is short for Hannah');
  assert.equal(rel(card('Chris Doyle'), card('Christopher Doyle')), 'similar');
  assert.equal(rel(card('Mary Ann Smith'), card('Mary Jane Smith')), 'different', 'different middle names');
  assert.equal(rel(card('Mary A Smith'), card('Mary Ann Smith')), 'similar', 'an initial agrees');
  assert.equal(rel(card('Flat 1 Tenant'), card('Flat 2 Tenant')), 'different');
});
