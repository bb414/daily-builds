// Lists, sheets, PDFs and zips.
import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { Q, fonts, plainPrint, sample } from './load.mjs';

const listOf = async (src, opts) => { const t = await Q.readTable(src); return { t, m: Q.guessColumns(t), job: Q.buildList(t, Q.guessColumns(t), opts) }; };

test('the sample list: titles skipped, columns found, every slip noticed', async () => {
  const { t, m, job } = await listOf(sample('lido-notices.csv'));
  assert.deepEqual(t.headers, ['Where it goes', 'Sign-up link', 'Line under the code', 'Copies', 'Checked by']);
  assert.deepEqual([m.mode, m.link, m.title, m.line, m.copies], ['link', 1, 0, 2, 3]);
  assert.equal(job.items.length, 13);
  assert.equal(job.good, 11);
  const by = name => job.items.find(i => i.title.startsWith(name));
  assert.equal(by('Changing rooms, left').text, 'https://example.org/wexcombe-lido/lost-property');
  assert.equal(by('Lane 1').text, 'https://example.org/wexcombe-lido/lanes');
  assert.equal(by('Café').text, 'https://example.org/wexcombe-lido/cafe-menu');
  assert.equal(by('Lane 3').twin, by('Lane 2').row);
  assert.deepEqual(by('Sundial').problems.map(p => p.id), ['empty']);
  assert.deepEqual(by('Gala').problems.map(p => p.id), ['edit-link']);
  assert.equal(by('First aid').text, 'tel:+447700900482');
  assert.equal(new Set(job.items.filter(i => i.code).map(i => i.code.size)).size, 1, 'all the same size');
  const pictures = job.items.filter(i => i.code).map(i => Object.assign(plainPrint(i.code, 4, 4), { want: i.text }));
  assert.deepEqual(Q.JOBS.readBack(pictures), new Array(11).fill(true));
  assert.deepEqual(Q.JOBS.readBack([Object.assign(pictures[0], { want: 'something else' })]), [false]);
});

test('Excel files, with links hidden behind words', async () => {
  const { t, job } = await listOf(sample('class-registers.xlsx'));
  assert.equal(t.sheet, 'Registers');
  assert.deepEqual(job.items.map(i => i.text), ['tadpoles', 'frogs', 'masters', 'aqua-fit'].map(g => 'https://example.org/wexcombe-lido/lessons/register?group=' + g));
  assert.deepEqual(job.items.map(i => i.copies), [1, 1, 2, 1]);
});

test('separators, encodings and quoting as they really arrive', async () => {
  const want = [['A, b', 'https://example.org/1'], ['Cé', 'https://example.org/2']];
  for (const [sep, q] of [[',', '"A, b"'], [';', '"A, b"'], ['\t', 'A, b'], ['|', 'A, b']]) {
    const t = await Q.readTable(['Name' + sep + 'Link', q + sep + want[0][1], 'Cé' + sep + want[1][1]].join('\r\n'));
    assert.deepEqual(t.rows.map(r => r.cells), want, sep);
  }
  const latin = Uint8Array.from('Name,Link\nCé,https://example.org/2\n', c => c.charCodeAt(0));
  assert.equal((await Q.readTable(latin)).rows[0].cells[0], 'Cé');
  const wide = Uint8Array.from([0xff, 0xfe].concat(Array.from('Name\tLink\nX\texa.org').flatMap(c => [c.charCodeAt(0), 0])));
  assert.equal((await Q.readTable(wide)).rows[0].cells[1], 'exa.org');
});

test('a bare list of links needs no headings', async () => {
  const { job } = await listOf('https://example.org/a\nhttps://example.org/b\n');
  assert.deepEqual(job.items.map(i => i.text), ['https://example.org/a', 'https://example.org/b']);
});

test('links built from a pattern, and contacts from columns', async () => {
  const t = await Q.readTable('Table,Area\n4,Terrace & bar\n5,\n');
  const m = Object.assign(Q.guessColumns(t), { mode: 'pattern', pattern: 'https://example.org/order?t={Table}&a={Area}' });
  const job = Q.buildList(t, m);
  assert.equal(job.items[0].text, 'https://example.org/order?t=4&a=Terrace%20%26%20bar');
  assert.deepEqual(job.items[1].problems.map(p => p.id), ['missing']);
  assert.deepEqual(Q.buildList(t, Object.assign({}, m, { pattern: 'https://example.org/{Seat}' })).items[0].problems.map(p => p.id), ['unknown']);
  const people = await listOf('Name,Mobile,Email,Company\nIvo Marsh,07700 900111,ivo@example.org,Lido\nNobody,,,\n');
  assert.equal(people.m.mode, 'contact');
  assert.match(people.job.items[0].text, /^BEGIN:VCARD[\s\S]*TEL;TYPE=CELL:\+447700900111/);
  assert.deepEqual(people.job.items[1].problems.map(p => p.id), ['empty']);
});

test('a link column with nothing in it is a list to finish, not a reason to invent links', async () => {
  const { m, job } = await listOf('Name,Link\nA,\nB,\n');
  assert.equal(m.mode, 'link');
  assert.deepEqual(job.items.map(i => i.problems[0].id), ['empty', 'empty']);
  const bare = await listOf('Room,Floor\nA,1\n');
  assert.equal(bare.m.mode, 'pattern');
  assert.deepEqual(bare.job.items[0].problems.map(p => p.id), ['no-pattern']);
});

test('the blank list the app hands out reads back with every column', async () => {
  const { m } = await listOf('Name,Link,Second line,Copies\r\nA,https://example.org/a,Scan to book,1\r\n');
  assert.deepEqual([m.title, m.link, m.line, m.copies], [0, 1, 2, 3]);
});

test('a society is a name, a stall number is not, and a total is neither', async () => {
  const { t, m, job } = await listOf('Stall no.,Society,Sign-up link,Fee\n1,Film Club,https://example.org/film,2\n2,Women’s Rugby,https://example.org/rugby,3\nTotal,,,5\n');
  assert.equal(t.headers[m.title], 'Society');
  assert.deepEqual(job.items.map(i => i.title), ['Film Club', 'Women’s Rugby']);
  assert.equal(job.items[1].file, '02 Women’s Rugby');
  assert.deepEqual(t.notes, ['Passed over the total at the bottom.']);
  assert.equal((await listOf('Table,Area\n4,Terrace\n5,Bar\n')).m.title, 0);
});

test('names on one sheet share a size, and only long ones shrink', () => {
  const item = title => ({ drawing: Q.drawCode(Q.makeCode('https://example.org')), title, line: '', ink: '#000000', paper: '#ffffff', copies: 1 });
  const sizes = Q.layoutSheets(['Chess', 'Baking', 'Film Club', 'Rowing', 'Salsa', 'Mountaineering and Outdoor Pursuits'].map(item), { sheet: 'L7160' }, fonts).pages[0].marks.filter(m => m.type === 'text').map(m => m.size);
  assert.equal(new Set(sizes.slice(0, 5)).size, 1);
  assert.ok(sizes[sizes.length - 1] < sizes[0]);
});

test('light words do not vanish on white labels', () => {
  const item = { drawing: Q.drawCode(Q.makeCode('https://example.org'), { ink: '#ffffff', paper: '#0b2e4a' }), title: 'Pool', line: '', ink: '#ffffff', paper: '#0b2e4a', copies: 1 };
  const fill = sheet => Q.layoutSheets([item], { sheet }, fonts).pages[0].marks.find(m => m.type === 'text').fill;
  assert.equal(fill('L7160'), '#0b2e4a');
  assert.equal(fill('sign'), '#ffffff');
});

test('files that are not lists are named for what they are', async () => {
  await assert.rejects(Q.readTable(Uint8Array.from('%PDF-1.4', c => c.charCodeAt(0))), /PDF/);
  await assert.rejects(Q.readTable(Uint8Array.from([0xd0, 0xcf, 0x11, 0xe0])), /\.xls/);
  await assert.rejects(Q.readTable(Q.makeZip([{ name: 'a.txt', bytes: Q.utf8('x') }])), /not an Excel workbook/);
  await assert.rejects(Q.readTable('  \n \n', 'empty.csv'), /nothing in “empty\.csv”/);
  await assert.rejects(Q.readTable(sample('class-registers.xlsx').slice(0, 900)), /cut short/);
});

const itemsFrom = job => job.items.filter(i => i.code).map(i => ({ drawing: Q.drawCode(i.code), title: i.title, line: i.line, ink: '#0b2e4a', paper: '#ffffff', copies: i.copies }));

test('labels land where the sheet says, and part-used sheets are respected', async () => {
  const { job } = await listOf(sample('lido-notices.csv'));
  const r = Q.layoutSheets(itemsFrom(job), { sheet: 'L7160', start: 18 }, fonts);
  assert.equal(r.pieces, 17);
  assert.equal(r.pages.length, 2);
  assert.deepEqual(r.pages[0].used, [17, 18, 19, 20]);
  const first = r.pages[0].marks.find(m => m.type === 'code');
  const cell = r.pages[0].cells[17];
  assert.ok(first.x >= cell.x && first.y >= cell.y && first.x + first.side <= cell.x + cell.w && first.y + first.side <= cell.y + cell.h);
  for (const page of r.pages) for (const c of page.cells) assert.ok(c.x + c.w <= 210 && c.y + c.h <= 297);
});

test('words never run off the piece they are on', () => {
  const item = { drawing: Q.drawCode(Q.makeCode('https://example.org')), title: 'The extraordinarily long name of a changing room nobody can find', line: 'Pneumonoultramicroscopicsilicovolcanoconiosis', ink: '#000000', paper: '#ffffff', copies: 1 };
  for (const sheet of Object.keys(Q.LABELS).concat(Object.keys(Q.PIECES))) {
    const page = Q.layoutSheets([item], { sheet }, fonts).pages[0];
    const c = page.cells[0];
    for (const m of page.marks) if (m.type === 'text' && !m.turned) assert.ok(m.x >= c.x - 0.01 && m.x + m.width <= c.x + c.w + 0.01 && m.y <= c.y + c.h, sheet + ': ' + m.text);
  }
});

test('the PDF is sound and its codes read back', { skip: !has('pdftoppm') && 'pdftoppm is not installed' }, async () => {
  const { job } = await listOf(sample('lido-notices.csv'));
  const laid = Q.layoutSheets(itemsFrom(job), { sheet: 'L7163' }, fonts);
  const dir = mkdtempSync(join(tmpdir(), 'qz-'));
  writeFileSync(join(dir, 'a.pdf'), await Q.pagesPdf(laid.pages, fonts, { title: 'Nótices' }));
  execFileSync('pdftoppm', ['-r', '150', '-gray', join(dir, 'a.pdf'), join(dir, 'a')]);
  const { readFileSync, readdirSync } = await import('node:fs');
  const seen = [];
  for (const f of readdirSync(dir).filter(n => n.endsWith('.pgm'))) {
    const b = readFileSync(join(dir, f));
    const m = /^P5\s+(\d+)\s+(\d+)\s+255\s/.exec(b.subarray(0, 40).toString('latin1'));
    seen.push(...Q.readPicture({ w: +m[1], h: +m[2], px: new Uint8Array(b.subarray(m[0].length)) }).codes.map(c => c.text));
  }
  assert.equal(seen.length, 17);
  const proof = Q.compareProof(job.items, seen.map(text => ({ text, where: 'proof' })));
  assert.equal(proof.missing, 0);
  assert.equal(proof.ok, true);
});
function has(tool) { try { execFileSync('which', [tool]); return true; } catch (e) { return false; } }

test('a proof is compared row by row, and near misses are explained', async () => {
  const { job } = await listOf('Name,Link,Copies\nA,https://example.org/a,2\nB,https://example.org/b,1\nC,https://example.org/course-one,1\n');
  const r = Q.compareProof(job.items, ['https://example.org/a', 'http://example.org/b', 'https://example.org/course-two'].map((text, i) => ({ text, where: 'page ' + i })));
  assert.deepEqual(r.rows.map(x => x.state), ['short', 'missing', 'missing']);
  assert.equal(r.extras[0].how, 'http in one and https in the other');
  assert.equal(r.extras[1].like.title, 'C');
  assert.equal(r.ok, false);
});

test('zips open again, names and all', async () => {
  const bytes = Q.makeZip([{ name: 'Štěpánka £5.svg', bytes: Q.utf8('<svg/>') }, { name: 'b.csv', bytes: Q.utf8('x') }], new Date(2026, 11, 16, 9, 30));
  const z = await Q.openZip(bytes);
  assert.deepEqual(z.names, ['Štěpánka £5.svg', 'b.csv']);
  assert.equal(new TextDecoder().decode(await z.read('Štěpánka £5.svg')), '<svg/>');
});

test('the index can be read back as a list', async () => {
  const { job } = await listOf(sample('lido-notices.csv'));
  const again = await Q.readTable(Q.listIndex(job.items, 'svg'));
  assert.equal(again.rows.length, 13);
  assert.equal(again.rows[1].cells[1], 'Changing rooms, left');
});
