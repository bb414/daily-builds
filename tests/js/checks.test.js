// Checks shared by every job, the parts a print is saved in, the test sheet and job files.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, A4, plain, same, pagesOf } = require('./support');

const A5 = [419.53, 595.28];
const codes = (plan) => plan.warnings.map((w) => w.level + ':' + w.code);

test('printed text size: fix below 6 pt, look below 8 pt, a note otherwise', () => {
  // at actual size the printed size is the size on the page
  const at = (body, smallest) => codes(M.planJob('booklet', pagesOf(8, ...A5, { body, smallest }), { fit: 'actual' }));
  same(at(5.9), ['fix:text-tiny']);
  same(at(6), ['look:text-small']);
  same(at(7.99), ['look:text-small']);
  same(at(8), ['note:text-ok']);
  // A4 pages in an A4 booklet print at 68%: 10.5 pt comes out at about 7.1 pt
  const plan = M.planJob('booklet', pagesOf(8, ...A4, { body: 10.5 }), {});
  same(codes(plan), ['look:text-small']);
  assert.match(plan.warnings[0].text, /10\.5 pt on page \d+\) prints at about 7\.1 pt.*A3 paper makes an A4 booklet/);
  // the usual main text size decides, not one odd page such as a cover with a small subtitle
  const mixed = pagesOf(8, ...A5, { body: 11 });
  mixed[5].facts = { body: 7 };
  same(codes(M.planJob('booklet', mixed, { fit: 'actual' })), ['note:text-ok']);
  // when most pages are small, the one printing smallest among them is named
  const small = pagesOf(8, ...A5, { body: 7 });
  small[0].facts = { body: 14 };
  const w = M.planJob('booklet', small, { fit: 'actual' }).warnings[0];
  same([w.code, w.pages], ['text-small', [2]]);
  assert.match(M.planJob('handout', pagesOf(16, 720, 405, { body: 14 }), { perSheet: 16 }).warnings[0].text, /Fewer pages to a side/);
  same(codes(M.planJob('poster', pagesOf(1, ...A4, { body: 12 }), {})), ['note:sliver']); // text big enough; only the thin last row is worth a word
});

test('footnotes are flagged when they print below 4.5 pt', () => {
  const at = (body, smallest) => codes(M.planJob('booklet', pagesOf(4, ...A5, { body, smallest }), { fit: 'actual' }));
  same(at(10, 4.4), ['look:text-footnote', 'note:text-ok']);
  same(at(10, 4.5), ['note:text-ok']);
  same(at(undefined, 4), ['look:text-footnote']); // no main text measured
  same(at(4.2, 4), ['fix:text-tiny']); // the small print is the main text: said once
});

test('pages that look blank are named, but blanks added on purpose are not', () => {
  const pages = M.applyOrder(pagesOf(6, ...A4), ['0', '1', 'blank', '2', '3', '4', '5']);
  pages[1] = Object.assign({}, pages[1], { facts: { blank: true } });
  pages[5] = Object.assign({}, pages[5], { facts: { blank: true } });
  const plan = M.planJob('booklet', pages, {});
  const w = plan.warnings.find((x) => x.code === 'blank-page');
  same(w.pages, [2, 6]);
  assert.match(w.text, /^Pages 2 and 6 look blank\./);
  same(codes(M.planJob('poster', pages, { page: 1 })).filter((c) => /blank/.test(c)), []);
});

test('warnings come sorted: fix, then look, then note', () => {
  const pages = pagesOf(32, ...A4, { body: 8 });
  pages[3].facts = { blank: true };
  const plan = M.planJob('booklet', pages, { edge: 0 });
  const levels = plan.warnings.map((w) => w.level);
  same(levels, ['fix', 'look', 'look', 'note']);
  same(codes(plan), ['fix:text-tiny', 'look:no-edge', 'look:blank-page', 'note:creep-hint']);
  assert.equal(plan.counts.paperSheets, 8);
  assert.equal(M.planJob('booklet', [], {}), null);
});

test('manual two-sided printing: fronts, then backs in step with them', () => {
  const booklet = M.planJob('booklet', pagesOf(12, ...A4), {});
  same(plain(M.outputParts(booklet, { manual: true })).map((p) => [p.key, p.sides, p.turnBacks]), [['all-fronts', [0, 2, 4], false], ['all-backs', [1, 3, 5], false]]);
  same(M.outputParts(booklet, { manual: true, reverseBacks: true, turnBacks: true })[1].sides, [5, 3, 1]);
  assert.equal(M.outputParts(booklet, { manual: true, turnBacks: true })[1].turnBacks, true);
  same(M.outputParts(booklet).map((p) => p.sides), [[0, 1, 2, 3, 4, 5]]);
  // cover and inside pages each get their own fronts and backs
  const covered = M.planJob('booklet', pagesOf(12, ...A4), { cover: 'separate' });
  same(M.outputParts(covered, { manual: true }).map((p) => [p.key, p.sides]), [['cover-fronts', [0]], ['cover-backs', [1]], ['inside-fronts', [2, 4]], ['inside-backs', [3, 5]]]);
  // an odd last sheet gets an empty back so the stack stays in step
  const handout = M.planJob('handout', pagesOf(13, 720, 405), {});
  same(M.outputParts(handout, { manual: true }).map((p) => p.sides), [[0, 2], [1, -1]]);
  same(M.outputParts(handout, { manual: true, reverseBacks: true })[1].sides, [-1, 1]);
  // one-sided jobs have nothing to turn over
  same(M.outputParts(M.planJob('poster', pagesOf(1, ...A4), {}), { manual: true }).map((p) => p.key), ['all']);
  assert.match(M.manualSteps(booklet, { reverseBacks: true })[2], /reverse order/);
});

test('the test sheet: two sheets, arrows to the top, backs turned for long-edge-only printers', () => {
  const t = M.testSheetPlan('A4', true, 'short', false);
  same([t.sheet.w, t.sheet.h, t.duplex, t.flip], [841.89, 595.28, true, 'short']);
  same(t.sides.map((s) => s.sheet + ' ' + s.face), ['1 front', '1 back', '2 front', '2 back']);
  same(t.sides.map((s) => s.marks.find((m) => m.s === 72).text), ['1 FRONT', '1 BACK', '2 FRONT', '2 BACK']);
  assert.match(t.sides[0].marks.find((m) => /test sheet/.test(m.text)).text, /A4 landscape, flip on the short edge/);
  const arrowTip = (side) => side.marks.filter((m) => m.t === 'line' && m.w === 3)[0];
  assert.ok(arrowTip(t.sides[0]).y1 > t.sheet.h / 2); // pointing to the top
  const long = M.testSheetPlan('Letter', false, 'long', true);
  const [W, H] = [612, 792];
  const plainBack = M.testSheetPlan('Letter', false, 'long', false).sides[1];
  assert.equal(long.sides[1].turnedHalf, true);
  long.sides[1].marks.forEach((m, i) => {
    const was = plainBack.marks[i];
    if (m.t === 'text') same([m.x, m.y, m.r], [M.round(W - was.x, 3), M.round(H - was.y, 3), 180]);
    if (m.t === 'line') same([m.x1, m.y1], [M.round(W - was.x1, 3), M.round(H - was.y1, 3)]);
  });
  assert.equal(long.sides[0].turnedHalf, undefined);
});

test('job files round trip and refuse what is not theirs', () => {
  const settings = { booklet: { paper: 'A3', rtl: true, section: 3 }, cards: { size: 'A7', copies: 4 } };
  const pages = M.applyOrder(pagesOf(3, ...A4), ['2', 'blank', '0']);
  const job = M.jobFile('cards', settings, pages, [{ name: 'a.pdf', pages: [{}, {}, {}], bytes: 1234 }], { turns: { 2: 90 }, printing: { manual: true } });
  const back = M.readJobFile(JSON.parse(JSON.stringify(job)));
  assert.equal(back.ok, true);
  same([back.job, back.order, back.turns, back.printing, back.files, back.problems], ['cards', ['2', 'blank-1', '0'], { 2: 90 }, { manual: true }, [{ name: 'a.pdf', pages: 3, bytes: 1234 }], []]);
  same(back.settings.booklet, Object.assign({}, M.BOOKLET_DEFAULTS, settings.booklet));
  same(back.settings.cards, Object.assign({}, M.CARD_DEFAULTS, settings.cards));
  same(back.settings.poster, M.POSTER_DEFAULTS);
  assert.equal(M.sniff(new TextEncoder().encode(JSON.stringify(job)), 'x.json').type, 'job');
  // bad input
  for (const bad of [null, 'text', 42, {}, { app: 'Fold here', kind: 'something else' }, { app: 'Other', kind: 'print job' }]) {
    assert.equal(M.readJobFile(bad).ok, false, JSON.stringify(bad));
  }
  const odd = M.readJobFile({ app: 'Fold here', kind: 'print job', version: 2, job: 'zine', settings: { handout: { perSheet: '6', lines: true, wobble: 1 } }, order: 'all' });
  assert.equal(odd.ok, true);
  same([odd.job, odd.order, odd.settings.handout.perSheet, odd.settings.handout.lines, odd.settings.handout.wobble], ['booklet', null, 6, true, undefined]);
  assert.equal(odd.problems.length, 3);
  assert.match(odd.problems.join(' '), /newer version.*"zine" is unknown.*"perSheet" for handouts was not understood/);
});

test('outputName makes a tidy file name', () => {
  const booklet = M.planJob('booklet', pagesOf(8, ...A4), { paper: 'A3' });
  assert.equal(M.outputName('brackenford-programme.pdf', booklet), 'brackenford-programme-booklet-A3.pdf');
  assert.equal(M.outputName('Slides.PDF', M.planJob('handout', pagesOf(8, 720, 405), { perSheet: 4 })), 'Slides-4-up-A4.pdf');
  assert.equal(M.outputName('M\u00e9 & you (final).pdf', booklet, 'cover-fronts'), 'M-you-final-booklet-A3-cover-fronts.pdf');
  assert.equal(M.outputName('', null), 'pages-booklet-A4.pdf');
  assert.equal(M.outputName('???', M.testSheetPlan('A5', false)), 'pages-test-sheet-A5.pdf');
  assert.equal(M.outputName('x'.repeat(80) + '.jpg', M.planJob('poster', pagesOf(1, ...A4), {})).length, 60 + '-poster-A4.pdf'.length);
});

test('planEach lays out every file on its own with the same settings', async () => {
  const { readPdf } = require('./helpers');
  const a = (await readPdf('samples/operations-lecture-slides.pdf')).file;
  const b = (await readPdf('samples/brackenford-programme.pdf')).file;
  const M2 = require('./load-model').loadModel();
  const each = M2.planEach([a, b], 'handout', { perSheet: 4 });
  assert.equal(each.length, 2);
  assert.deepEqual(JSON.parse(JSON.stringify(each.map((e) => e.name))), ['operations-lecture-slides.pdf', 'brackenford-programme.pdf']);
  assert.deepEqual(JSON.parse(JSON.stringify(each.map((e) => e.plan.counts.pages))), [20, 14]);
  assert.ok(each[1].pages.every((p) => p.file === 1));
  assert.equal(each[1].plan.headline, M2.planJob('handout', M2.pageList([b]).pages, { perSheet: 4 }).headline);
  // a file with no pages is skipped rather than planned
  assert.equal(M2.planEach([a, { name: 'empty.pdf', kind: 'pdf', pages: [] }], 'booklet', {}).length, 1);
});
