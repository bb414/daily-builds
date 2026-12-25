// Which part of each page prints, spreads, the page list and the person's own order.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { readPdf } = require('./helpers');
const { M, A4, ROOT, same, page, have, run } = require('./support');

test('chooseBox prefers the crop box, kept inside the media box', () => {
  const media = [0, 0, 600, 800];
  same(M.chooseBox({ media }), { box: media, why: 'media' });
  same(M.chooseBox({ media, crop: [20, 30, 580, 770] }), { box: [20, 30, 580, 770], why: 'crop' });
  same(M.chooseBox({ media, crop: [-50, 100, 300, 900] }), { box: [0, 100, 300, 800], why: 'crop' });
  same(M.chooseBox({ media, crop: [580, 770, 20, 30] }).box, [20, 30, 580, 770]); // corners given backwards
  // nonsense: a crop box off the page, one with no width, a missing media box
  same(M.chooseBox({ media, crop: [700, 900, 800, 1000] }), { box: media, why: 'media' });
  same(M.chooseBox({ media, crop: [10, 10, 10.5, 500] }), { box: media, why: 'media' });
  same(M.chooseBox({ media: null, crop: [1, 2] }), { box: [0, 0, 595.28, 841.89], why: 'media' });
});

test('chooseBox uses a trim box only when it really trims something', () => {
  const media = [0, 0, 493.23, 668.98];
  const trim = [36.85, 36.85, 456.38, 632.13];
  same(M.chooseBox({ media, trim }), { box: trim, why: 'trim' });
  assert.equal(M.chooseBox({ media, trim }, false).why, 'media');
  assert.equal(M.chooseBox({ media, trim: [1, 1, 492.23, 667.98] }).why, 'media'); // a point all round is not bleed
  assert.equal(M.chooseBox({ media, crop: [36.85, 36.85, 456.38, 632.13], trim }).why, 'crop');
  assert.equal(M.chooseBox({ media, trim: [600, 700, 900, 900] }).why, 'media');
});

test('the quiz flyer prints at its trimmed A5 size', async () => {
  const { file } = await readPdf('samples/awkward/quiz-flyer-with-bleed.pdf');
  const { pages, decisions } = M.pageList([file]);
  assert.equal(pages[0].boxWhy, 'trim');
  assert.equal(M.nameSize(pages[0].w, pages[0].h), 'A5 portrait');
  same(decisions.map((d) => d.code), ['trim']);
  assert.equal(M.pageList([file], { useTrim: false }).pages[0].boxWhy, 'media');
});

const own = (sizes, rotate) => sizes.map(([w, h], i) => page(i, w, h, { rotate: rotate || 0 }));

test('looksLikeSpreads spots a cover, double-width pages and a back', () => {
  const S = [1190.55, 841.89];
  assert.equal(M.looksLikeSpreads(own([A4, S, S, S, A4])), true);
  assert.equal(M.looksLikeSpreads(own([A4, S, S])), true); // no single back page
  assert.equal(M.looksLikeSpreads(own([A4, S])), false); // too short to tell
  assert.equal(M.looksLikeSpreads(own([A4, A4, A4])), false);
  assert.equal(M.looksLikeSpreads(own([A4, S, [1100, 841.89], A4])), false); // not twice as wide
  assert.equal(M.looksLikeSpreads(own([S, S, S])), false); // no cover to measure against
  assert.equal(M.looksLikeSpreads(own([S, S, S]), 'Programme spreads.pdf'), true); // but the name says so
  // pages stored with a quarter turn cannot be cut down the middle as stored, so they are not taken for spreads
  assert.equal(M.looksLikeSpreads([page(0, ...A4)].concat(own([[841.89, 1190.55], [841.89, 1190.55]], 90))), false);
});

test('spreads stored with a quarter turn are only said to be split when they are', () => {
  const file = { name: 'sideways.pdf', kind: 'pdf', pages: [{ media: [0, 0, 595.28, 841.89] }, { media: [0, 0, 841.89, 1190.55], rotate: 90 }, { media: [0, 0, 841.89, 1190.55], rotate: 90 }, { media: [0, 0, 595.28, 841.89] }] };
  const { pages, decisions } = M.pageList([file]);
  const claimed = decisions.some((d) => d.code === 'spreads-split');
  assert.equal(claimed, pages.length === 6, (claimed ? 'said to be split' : 'not said to be split') + ', with ' + pages.length + ' pages');
});

test('splitSpread cuts a wide page into halves, and a half turn swaps them', () => {
  const p = page('0:1', 1200, 800, { box: [0, 0, 1200, 800], facts: { blank: false, ink: [0, 0, 1, 1], body: 10 } });
  const [l, r] = M.splitSpread(p);
  same([l.id, l.half, l.box, r.id, r.half, r.box], ['0:1:L', 0, [0, 0, 600, 800], '0:1:R', 1, [600, 0, 1200, 800]]);
  assert.equal(l.w, 600);
  assert.equal(l.facts.ink, null); // ink was measured on the whole spread
  assert.equal(l.facts.body, 10);
  const upside = M.splitSpread(Object.assign({}, p, { rotate: 180 }));
  same(upside.map((h) => h.box), [[600, 0, 1200, 800], [0, 0, 600, 800]]);
});

test('the programme saved as spreads comes back as its 14 pages in order', async (t) => {
  const { file } = await readPdf('samples/awkward/programme-saved-as-spreads.pdf');
  const { pages, decisions } = M.pageList([file]);
  assert.equal(file.pages.length, 8);
  assert.equal(pages.length, 14);
  same(decisions.map((d) => d.code), ['spreads-split']);
  same(pages.map((p) => p.half), [null, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, null]);
  same(pages.map((p) => p.index), [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7]);
  pages.forEach((p) => assert.equal(M.nameSize(p.w, p.h), 'A4 portrait'));
  if (!have('pdftotext')) { t.skip('pdftotext is not installed'); return; }
  // read the heading on each half and match it with the same page of the original programme
  // (pdftotext measures its crop from the top of the page, which is 841.89 pt tall)
  const heading = (rel, n, box) => {
    const args = ['-f', String(n), '-l', String(n)];
    if (box) args.push('-x', String(Math.round(box[0])), '-y', String(Math.round(841.89 - box[3])), '-W', String(Math.round(box[2] - box[0])), '-H', String(Math.round(box[3] - box[1])));
    const out = run('pdftotext', args.concat([path.join(ROOT, rel), '-'])).stdout;
    return out.split('\n').map((s) => s.trim()).filter(Boolean)[0];
  };
  pages.forEach((p, i) => {
    assert.equal(heading('samples/awkward/programme-saved-as-spreads.pdf', p.index + 1, p.box), heading('samples/brackenford-programme.pdf', i + 1), 'page ' + (i + 1));
  });
  // kept whole when asked
  const kept = M.pageList([file], { split: 'no' });
  assert.equal(kept.pages.length, 8);
  same(kept.decisions.map((d) => d.code), ['spreads-kept']);
});

test('pageList leaves out blank pages only when asked, and never all of them', () => {
  const file = { name: 'mixed.pdf', kind: 'pdf', pages: [
    { media: [0, 0, 595.28, 841.89], facts: {} }, { media: [0, 0, 595.28, 841.89], facts: { blank: true } },
    { media: [0, 0, 595.28, 841.89], rotate: -90, facts: {} },
  ] };
  assert.equal(M.pageList([file]).pages.length, 3);
  const dropped = M.pageList([file], { dropBlank: true });
  same(dropped.pages.map((p) => p.id), ['0:0', '0:2']);
  same(dropped.decisions.map((d) => d.code), ['blank-dropped']);
  assert.equal(dropped.pages[1].rotate, 270);
  const allBlank = { name: 'b.pdf', kind: 'pdf', pages: [{ media: [0, 0, 100, 100], facts: { blank: true } }] };
  assert.equal(M.pageList([allBlank], { dropBlank: true }).pages.length, 1);
  // two files, an empty one and a photo, keep their own numbering
  const two = M.pageList([file, { name: 'none.pdf', pages: [] }, { name: 'p.jpg', kind: 'image', pages: [M.imagePage(400, 300, 1)] }]);
  same(two.pages.map((p) => p.id), ['0:0', '0:1', '0:2', '2:0']);
  assert.equal(two.pages[3].kind, 'image');
});

test('applyOrder puts pages in the chosen order with blanks and turns', () => {
  const pages = [page('0:0', ...A4), page('0:1', 841.89, 595.28), page('0:2', ...A4, { rotate: 90 })];
  const out = M.applyOrder(pages, ['0:1', 'blank', '0:0', 'blank-x1', 'missing', '0:2', 'blank'], { '0:0': 90, '0:2': 270 });
  same(out.map((p) => p.id), ['0:1', 'blank-1', '0:0', 'blank-x1', '0:2', 'blank-3']); // every blank counts towards the number
  const [, b1, turned, b2, back, b3] = out;
  assert.equal(b1.kind, 'blank');
  same([b1.w, b1.h], [841.89, 595.28]); // the size of the page before it
  same([b2.w, b2.h], [841.89, 595.28]); // the turned A4 page is shown landscape
  assert.equal(turned.rotate, 90);
  assert.equal(back.rotate, 0); // 90 + 270
  same([b3.w, b3.h], A4);
  assert.equal(pages[0].rotate, 0); // the original page is untouched
  same(M.applyOrder(pages, null).map((p) => p.id), ['0:0', '0:1', '0:2']);
  same([M.applyOrder(pages, ['blank'])[0].w, M.applyOrder([], ['blank'])[0].w], [A4[0], A4[0]]);
});

test('describePages counts the pages and names the sizes', async () => {
  const { file } = await readPdf('samples/brackenford-programme.pdf');
  assert.equal(M.describePages(M.pageList([file]).pages), '14 pages, A4 portrait (one A4 landscape)');
  const mixed = [page(0, ...A4), page(1, 612, 792), page(2, 612, 792), page(3, 612, 792), page(4, 10, 10, { kind: 'blank' })];
  assert.equal(M.describePages(mixed), '4 pages, US Letter portrait (one A4 portrait)');
  assert.equal(M.describePages([page(0, 720, 405)]), '1 page, 16:9 slide');
  assert.equal(M.describePages([]), '0 pages');
});
