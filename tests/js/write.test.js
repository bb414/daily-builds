// Writing real print files from the samples, then checking them with other tools and by eye
// (in pixels): the right pages land in the right places.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { readPdf } = require('./helpers');
const { M, PDFLib, bytes, dateOf, ROOT, SCRATCH, same, near, have, run, render, like, inked } = require('./support');

const DATE = dateOf(Date.UTC(2026, 11, 25, 12));
const QPDF = have('qpdf');
const PPM = have('pdftoppm');
const NAVY = [29, 42, 68]; const RED = [179, 38, 46]; const CARD = [18, 59, 92]; const PINK = [225, 80, 131];

// Write a plan, check it opens with the right pages at the right size and passes qpdf.
async function writeOut(name, plan, pages, sources, opts) {
  const out = await M.writePlan(PDFLib, plan, pages, sources, Object.assign({ date: DATE, title: name }, opts || {}));
  const file = path.join(SCRATCH, name + '.pdf');
  fs.writeFileSync(file, out);
  const doc = await PDFLib.PDFDocument.load(out);
  assert.equal(doc.getPageCount(), opts && opts.sides ? opts.sides.length : plan.sides.length);
  doc.getPages().forEach((p) => {
    const { width, height } = p.getSize();
    assert.ok(near(width, plan.sheet.w, 0.01) && near(height, plan.sheet.h, 0.01), name + ' page size');
  });
  if (QPDF) { const r = run('qpdf', ['--check', file]); assert.equal(r.status, 0, r.stdout + r.stderr); }
  return file;
}
const look = (t) => { if (!PPM) t.skip('pdftoppm is not installed'); return PPM; };
async function sample(rel) {
  const { file, doc } = await readPdf(rel);
  return { pages: M.pageList([file]).pages, sources: [{ kind: 'pdf', doc }] };
}

test('booklet of the programme: the covers land either side of the fold', async (t) => {
  const { pages, sources } = await sample('samples/brackenford-programme.pdf');
  const plan = M.planJob('booklet', pages, {});
  const file = await writeOut('programme-booklet', plan, pages, sources);
  if (!look(t)) return;
  const H = plan.sheet.h;
  const [back, cover] = plan.sides[0].items;
  assert.deepEqual([back.num, cover.num], [16, 1]);
  const front = render(file, 1, 20);
  assert.ok(front.share(back.placed, H, like(RED, 14)) > 0.8, 'left half is the red back cover');
  assert.ok(front.share(cover.placed, H, like(NAVY, 14)) > 0.7, 'right half is the navy cover');
  assert.ok(front.share([back.placed[0], 0, plan.sheet.w / 2 - back.placed[0], H], H, like(NAVY, 14)) < 0.01);
  // sheet 1 back: page 2 on the left, the blank page 15 on the right
  const [two, fifteen] = plan.sides[1].items;
  assert.deepEqual([two.num, fifteen.page], [2, -1]);
  const rear = render(file, 2, 20);
  assert.ok(rear.share(two.placed, H, inked) > 0.05);
  assert.ok(rear.share(fifteen.placed, H, inked) < 0.002);
});

test('handout of the slides: six to a side, with the blank slide left white', async (t) => {
  const { pages, sources } = await sample('samples/operations-lecture-slides.pdf');
  const plan = M.planJob('handout', pages, {});
  const file = await writeOut('slides-handout', plan, pages, sources);
  assert.equal(plan.sides.length, 4);
  if (!look(t)) return;
  const side = plan.sides[1];
  const img = render(file, 2, 30);
  side.items.forEach((it) => {
    const ink = img.share(it.placed, plan.sheet.h, inked);
    if (it.num === 12) assert.ok(ink < 0.02, 'slide 12 is blank: ' + ink);
    else assert.ok(ink > 0.1, 'slide ' + it.num + ' has something on it: ' + ink);
  });
});

test('poster: every tile carries its piece of the picture', async (t) => {
  const { pages, sources } = await sample('samples/window-poster.pdf');
  const plan = M.planJob('poster', pages, { size: 'A2' });
  const file = await writeOut('window-poster', plan, pages, sources);
  assert.equal(plan.sides.length, plan.counts.tiles + 1);
  if (!look(t)) return;
  plan.sides.forEach((side, i) => {
    if (side.part !== 'tile') return;
    const img = render(file, i + 1, 30);
    const it = side.items[0];
    assert.ok(img.share(it.clip, plan.sheet.h, inked) > 0.6, side.title + ' is not blank');
    // the rest of the poster carries on past each tile's right and bottom edges, but is clipped off
    const [x, y, w, h] = it.clip; const { w: W, h: H } = plan.sheet;
    assert.ok(img.share([x + w + 2, y, W - x - w - 4, h], H, inked) < 0.02, side.title + ' spills to the right');
    assert.ok(img.share([x, 2, w, y - 4], H, inked) < 0.02, side.title + ' spills below');
  });
});

test('cards: the card colour fills every cell of the fronts', async (t) => {
  const { pages, sources } = await sample('samples/case-club-card.pdf');
  const plan = M.planJob('cards', pages, {});
  const file = await writeOut('club-cards', plan, pages, sources);
  assert.deepEqual([plan.sides.length, plan.duplex, plan.counts.perSheet], [2, true, 10]);
  if (!look(t)) return;
  const fronts = render(file, 1, 30);
  plan.sides[0].items.forEach((it, i) => assert.ok(fronts.share(it.placed, plan.sheet.h, like(CARD, 16)) > 0.6, 'front ' + i));
  const backs = render(file, 2, 30);
  plan.sides[1].items.forEach((it, i) => {
    assert.ok(backs.share(it.placed, plan.sheet.h, like(CARD, 16)) < 0.05, 'back ' + i + ' is the white side');
    assert.ok(backs.share(it.placed, plan.sheet.h, inked) > 0.01, 'back ' + i + ' has its printing');
  });
});

test('the sideways phone photo prints the right way up as a poster', async (t) => {
  const jpg = bytes(fs.readFileSync(path.join(ROOT, 'samples', 'awkward', 'phone-photo-sideways.jpg')));
  const info = M.jpegInfo(jpg);
  const pages = M.pageList([{ name: 'phone-photo-sideways.jpg', kind: 'image', pages: [M.imagePage(info.width, info.height, info.orientation, info.dpi)] }]).pages;
  const sources = [{ kind: 'image', bytes: jpg, type: 'jpeg' }];
  // A2: the photo is landscape once turned, so the tiles run wider than tall
  const big = M.planJob('poster', pages, { size: 'A2' });
  assert.ok(big.counts.widthMm > big.counts.heightMm && big.counts.cols > big.counts.rows);
  await writeOut('photo-poster-A2', big, pages, sources);
  // small enough for one sheet, to look at the whole picture
  const plan = M.planJob('poster', pages, { widthMm: 180 });
  const file = await writeOut('photo-poster-one-sheet', plan, pages, sources);
  if (!look(t)) return;
  const img = render(file, 1, 24);
  let x0 = img.width; let x1 = -1; let y0 = img.height; let y1 = -1;
  for (let y = 0; y < img.height; y += 1) {
    for (let x = 0; x < img.width; x += 1) {
      if (inked(img.at(x, y))) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    }
  }
  const w = x1 - x0 + 1; const h = y1 - y0 + 1;
  assert.ok(near(w / h, 4 / 3, 0.06), 'picture is ' + w + ' x ' + h + ' pixels');
  // right way up: the pink heading is near the top, and the sky-like background darkens upwards
  let pinkY = 0; let pinkN = 0;
  for (let y = y0; y <= y1; y += 1) for (let x = x0; x <= x1; x += 1) if (like(PINK, 30)(img.at(x, y))) { pinkY += y; pinkN += 1; }
  assert.ok(pinkN > 20 && (pinkY / pinkN - y0) / h < 0.4, 'pink heading sits in the top part');
  const light = (y) => img.at(x0 + 3, y).reduce((a, b) => a + b, 0);
  assert.ok(light(y0 + 3) < light(y1 - 3) - 40, 'background is darker at the top');
});

test('manual two-sided printing: fronts and turned backs come out as separate files', async (t) => {
  const { pages, sources } = await sample('samples/brackenford-programme.pdf');
  const plan = M.planJob('booklet', pages, {});
  const parts = M.outputParts(plan, { manual: true, turnBacks: true });
  const whole = await writeOut('programme-booklet-both-sides', plan, pages, sources);
  const files = [];
  for (const part of parts) files.push(await writeOut('programme-' + part.key, plan, pages, sources, { sides: part.sides, turnSides: part.turnBacks }));
  same(parts.map((p) => p.sides.length), [4, 4]);
  const slides = await sample('samples/operations-lecture-slides.pdf');
  const handout = M.planJob('handout', slides.pages, { perSheet: 9 });
  const hparts = M.outputParts(handout, { manual: true });
  const backs = await writeOut('slides-9-up-backs', handout, slides.pages, slides.sources, { sides: hparts[1].sides });
  same(hparts[1].sides, [1, -1]);
  if (!look(t)) return;
  // the turned back of sheet 1 is the ordinary back of sheet 1 turned half way round
  const normal = render(whole, 2, 20);
  const turned = render(files[1], 1, 20);
  const block = (img, i, j) => {
    const bw = Math.floor(img.width / 6); const bh = Math.floor(img.height / 4); let sum = 0;
    for (let y = j * bh; y < (j + 1) * bh; y += 1) for (let x = i * bw; x < (i + 1) * bw; x += 1) sum += img.at(x, y)[0];
    return sum / (bw * bh);
  };
  let differs = 0;
  for (let i = 0; i < 6; i += 1) {
    for (let j = 0; j < 4; j += 1) {
      assert.ok(Math.abs(block(turned, i, j) - block(normal, 5 - i, 3 - j)) < 6, 'block ' + i + ',' + j);
      if (Math.abs(block(normal, i, j) - block(normal, 5 - i, 3 - j)) > 6) differs += 1;
    }
  }
  assert.ok(differs > 4, 'the page is not the same both ways round, so the check means something');
  const empty = render(backs, 2, 15);
  assert.ok(empty.share([0, 0, handout.sheet.w, handout.sheet.h], handout.sheet.h, inked) < 0.0005, 'the missing back is an empty page');
});

test('a booklet with a blank page added in the page strip can be written', async (t) => {
  const { pages, sources } = await sample('samples/brackenford-programme.pdf');
  const ordered = M.applyOrder(pages, ['0:0', 'blank', '0:1', '0:2', '0:3', '0:13']);
  const plan = M.planJob('booklet', ordered, {});
  const file = await writeOut('programme-with-blank', plan, ordered, sources);
  if (!look(t)) return;
  const item = [].concat(...plan.sides.map((s) => s.items)).find((it) => it.num === 2);
  const side = plan.sides.findIndex((s) => s.items.includes(item));
  assert.ok(render(file, side + 1, 20).share(item.placed, plan.sheet.h, inked) < 0.002);
});

test('pages of a locked or damaged PDF, printed from pictures, can be written', async (t) => {
  // the locked handbook opens in pdf-lib but cannot be copied from, so the app prints it from pictures
  const locked = bytes(fs.readFileSync(path.join(ROOT, 'samples', 'awkward', 'handbook-locked.pdf')));
  assert.equal(M.pdfQuickFacts(locked).encrypted, true);
  const picture = bytes(fs.readFileSync(path.join(ROOT, 'samples', 'awkward', 'phone-photo-sideways.jpg')));
  const file = { name: 'handbook-locked.pdf', kind: 'raster', pages: [0, 1, 2, 3].map(() => ({ media: [0, 0, 419.53, 595.28], rotate: 0, facts: {} })) };
  const pages = M.pageList([file]).pages;
  const plan = M.planJob('booklet', pages, {});
  const out = await writeOut('handbook-from-pictures', plan, pages, [{ kind: 'raster', images: { 0: picture, 1: picture, 2: picture, 3: picture } }]);
  if (!look(t)) return;
  assert.ok(render(out, 1, 20).share(plan.sides[0].items[0].placed, plan.sheet.h, inked) > 0.5);
});
