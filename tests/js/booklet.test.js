// Booklets, checked by printing, folding and reading them on paper (in arithmetic).
const test = require('node:test');
const assert = require('node:assert/strict');
const { readPdf } = require('./helpers');
const { M, A4, same, pagesOf, near, centre } = require('./support');

// Read a booklet plan the way a person would after printing and folding it.
//  - Sides come out in print order: each sheet's front, then its back. Sheet 1 ends up outermost.
//  - A back is seen by turning the sheet over sideways, about the fold. That is what a short-edge
//    flip prints for; a long-edge flip turns the sheet top to bottom instead, which adds a half
//    turn, so undo it to see the back as the reader does.
//  - With the fronts outside, the right half of the front is the outer face of the right-hand
//    leaf and the half of the back behind it (the back's left half) is its inner face.
//  - The sheets of a section nest; sections are stacked in order. Reading opens from the right
//    hand leaf, or from the left one for right-to-left booklets.
function readFolded(plan, rtl) {
  const { w: W, h: H } = plan.sheet;
  const sheets = [];
  plan.sides.forEach((side, i) => {
    assert.equal(side.face, i % 2 === 0 ? 'front' : 'back');
    assert.equal(side.sheet, Math.floor(i / 2) + 1);
    if (side.face === 'front') sheets.push({ section: side.section, front: side });
    else sheets[sheets.length - 1].back = side;
  });
  const halves = (side, turnedOver) => {
    const out = {};
    side.items.forEach((it) => {
      let [cx, cy] = centre(it.placed);
      let up = it.md ? [it.md[2], it.md[3]] : null; // where the top of the page points
      if (turnedOver === 'long') { cx = W - cx; cy = H - cy; if (up) up = [-up[0], -up[1]]; }
      const half = cx < W / 2 ? 'L' : 'R';
      assert.equal(out[half], undefined, 'two pages on one half of ' + side.title);
      out[half] = { page: it.page, num: it.num, up, turned: it.turned, scale: it.scale };
    });
    assert.ok(out.L && out.R, 'half of ' + side.title + ' is empty');
    return out;
  };
  const sections = [];
  sheets.forEach((s) => { (sections[s.section - 1] = sections[s.section - 1] || []).push(s); });
  const read = [];
  sections.forEach((nest) => {
    const leaves = nest.map((s) => {
      const f = halves(s.front, null); const b = halves(s.back, plan.flip);
      return { R: { outer: f.R, inner: b.L }, L: { outer: f.L, inner: b.R } };
    });
    const opens = rtl ? 'L' : 'R'; const closes = rtl ? 'R' : 'L';
    leaves.forEach((l) => read.push(l[opens].outer, l[opens].inner));
    leaves.slice().reverse().forEach((l) => read.push(l[closes].inner, l[closes].outer));
  });
  read.sections = sections.map((nest) => nest.length);
  return read;
}

const upright = (face) => {
  if (!face.up) return true; // a blank
  return face.turned ? face.up[0] < 0 && near(face.up[1], 0, 1e-6) : face.up[1] > 0 && near(face.up[0], 0, 1e-6);
};
const oneTo = (N) => Array.from({ length: N }, (v, i) => i + 1);

function checkReads(n, settings, rtl) {
  const plan = M.bookletPlan(pagesOf(n), settings);
  const read = readFolded(plan, rtl);
  const { seq, N } = M.bookletSequence(n, settings.blanks || 'auto');
  same(read.map((f) => f.page), seq, n + ' pages, ' + JSON.stringify(settings));
  same(read.map((f) => f.num), oneTo(N));
  read.forEach((f) => assert.ok(upright(f), 'page ' + f.num + ' of ' + n + ' is not upright'));
  assert.equal(plan.counts.sheets, N / 4);
  return { plan, read };
}

test('every booklet from 1 to 40 pages reads in order once folded', () => {
  for (let n = 1; n <= 40; n += 1) {
    const { plan } = checkReads(n, {}, false);
    assert.equal(plan.flip, 'short');
    assert.equal(plan.sides.length, Math.max(4, Math.ceil(n / 4) * 4) / 2);
  }
});

test('right-to-left booklets read in order from the right', () => {
  for (let n = 1; n <= 40; n += 1) {
    const { plan } = checkReads(n, { rtl: true }, true);
    if (n >= 4) assert.equal(plan.sides[0].items.find((it) => it.num === 1).side, 'left');
  }
});

test('sections of 1 to 5 sheets each fold on their own and stack in order', () => {
  for (const n of [9, 16, 23, 32, 40]) {
    for (let per = 1; per <= 5; per += 1) {
      const { plan, read } = checkReads(n, { section: per }, false);
      const sheets = Math.ceil(n / 4);
      const expected = [];
      for (let left = sheets; left > 0; left -= per) expected.push(Math.min(per, left));
      same(read.sections, expected, n + ' pages in sections of ' + per);
      assert.equal(plan.counts.sections, expected.length);
      assert.equal(plan.decisions.some((d) => d.code === 'sections'), expected.length > 1);
    }
  }
  checkReads(28, { section: 3, rtl: true }, true);
});

test('long-edge-only backs are turned half way round and still line up', () => {
  for (let n = 1; n <= 40; n += 1) {
    const { plan } = checkReads(n, { longEdgeOnly: true }, false);
    assert.equal(plan.flip, 'long');
    const short = M.bookletPlan(pagesOf(n), {});
    const { w: W, h: H } = plan.sheet;
    plan.sides.forEach((side, i) => {
      const was = short.sides[i];
      if (side.face === 'front') { same(side.items, was.items); return; }
      assert.equal(side.turnedHalf, true);
      side.items.forEach((it, k) => {
        const [x, y, w, h] = was.items[k].placed;
        assert.ok(near(it.placed[0], W - x - w, 0.002) && near(it.placed[1], H - y - h, 0.002));
        if (it.md) assert.ok(near(it.md[3], -was.items[k].md[3], 1e-4)); // printed upside down
      });
    });
  }
  checkReads(24, { longEdgeOnly: true, section: 2, rtl: true }, true);
});

test('the programme: page 9 turned, scale about 68% for A4 pages on A4 with a 4 mm edge', async () => {
  const { file } = await readPdf('samples/brackenford-programme.pdf');
  const pages = M.pageList([file]).pages;
  for (const settings of [{}, { longEdgeOnly: true }]) {
    const plan = M.bookletPlan(pages, settings);
    const read = readFolded(plan, false);
    same(read.map((f) => f.page), [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, -1, -1, 13]);
    read.forEach((f) => assert.ok(upright(f)));
    same(read.filter((f) => f.turned).map((f) => f.page), [8]);
    const turned = plan.decisions.find((d) => d.code === 'turned');
    same(turned.pages, [9]);
    const e = M.mmToPt(4);
    const want = Math.min((A4[1] / 2 - e) / A4[0], (A4[0] - 2 * e) / A4[1]);
    read.filter((f) => f.page >= 0 && !f.turned).forEach((f) => assert.ok(near(f.scale, want, 1e-4)));
    assert.ok(near(want, 0.68, 0.005));
    assert.match(plan.decisions[0].text, /printed at 68% to /);
    assert.equal(plan.finished, 'A5 portrait');
  }
});

test('blank pages go where the setting says', () => {
  same(M.bookletSequence(14, 'auto').seq, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, -1, -1, 13]);
  same(M.bookletSequence(5, 'auto').seq, [0, 1, 2, 3, 4, -1, -1, -1]); // too short to keep a back cover
  same(M.bookletSequence(6, 'end').seq, [0, 1, 2, 3, 4, 5, -1, -1]);
  same(M.bookletSequence(6, 'after-cover').seq, [0, -1, -1, 1, 2, 3, 4, 5]);
  same(M.bookletSequence(1, 'before-back').seq, [0, -1, -1, -1]);
  same(M.bookletSequence(12, 'before-back').seq, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]);
  for (const where of ['end', 'after-cover', 'before-back']) {
    for (const n of [2, 7, 13, 30]) checkReads(n, { blanks: where }, false);
  }
  const plan = M.bookletPlan(pagesOf(7), { blanks: 'after-cover' });
  const blanks = [].concat(...plan.sides.map((s) => s.items)).filter((it) => it.page < 0);
  same(blanks.map((it) => it.num).sort(), [2]);
  assert.ok(blanks.every((it) => it.m === null));
  assert.match(plan.decisions.find((d) => d.code === 'blanks').text, /a blank page goes inside the front cover\./);
});

test('a separate cover is the outer sheet, saved as its own part', () => {
  const plan = M.bookletPlan(pagesOf(14), { cover: 'separate' });
  same(plan.sides.map((s) => s.part), ['cover', 'cover', 'inside', 'inside', 'inside', 'inside', 'inside', 'inside']);
  same(plan.sides.slice(0, 2).map((s) => s.items.map((it) => it.num)), [[16, 1], [2, 15]]);
  assert.match(plan.decisions.find((d) => d.code === 'cover').text, /pages 1, 2, 15 and 16/);
  const parts = M.outputParts(plan);
  same(parts.map((p) => [p.key, p.sides]), [['cover', [0, 1]], ['inside', [2, 3, 4, 5, 6, 7]]]);
  // one sheet, or several sections, have no separate cover
  assert.ok(M.bookletPlan(pagesOf(4), { cover: 'separate' }).sides.every((s) => s.part === 'all'));
  assert.ok(M.bookletPlan(pagesOf(14), { cover: 'separate', section: 2 }).sides.every((s) => s.part === 'all'));
});

test('creep moves the pages of inner sheets towards the fold by one thickness per sheet', () => {
  const t = M.mmToPt(0.12);
  // how far each page moved, in thicknesses, against the same booklet without creep
  const moved = (settings) => {
    const flat = M.bookletPlan(pagesOf(24), Object.assign({}, settings, { creep: false }));
    const plan = M.bookletPlan(pagesOf(24), Object.assign({}, settings, { creep: true, thickness: 0.12 }));
    return plan.sides.map((side, i) => side.items.map((it, k) => M.round((it.placed[0] - flat.sides[i].items[k].placed[0]) / t, 2)));
  };
  // the left page moves right and the right page left; on backs turned half way round they swap sides
  const steps = (js, turnedBacks) => [].concat(...js.map((j) => [[j, -j], turnedBacks ? [-j, j] : [j, -j]]));
  same(moved({}), steps([0, 1, 2, 3, 4, 5]));
  same(moved({ longEdgeOnly: true }), steps([0, 1, 2, 3, 4, 5], true));
  same(moved({ section: 3 }), steps([0, 1, 2, 0, 1, 2])); // each section starts again from its outer sheet
  const plan = M.bookletPlan(pagesOf(24), { creep: true, thickness: 0.12 });
  assert.match(plan.decisions.find((d) => d.code === 'creep').text, /up to 0\.6 mm towards the fold/);
});

test('creep keeps every page on its own half of the sheet', () => {
  const plan = M.bookletPlan(pagesOf(48), { creep: true, thickness: 0.1 });
  const W = plan.sheet.w;
  plan.sides.forEach((side) => side.items.forEach((it) => {
    let [x, , w] = it.placed;
    if (it.clip) { const x1 = Math.min(x + w, it.clip[0] + it.clip[2]); x = Math.max(x, it.clip[0]); w = x1 - x; }
    const ok = it.side === 'left' ? x + w <= W / 2 + 1e-3 : x >= W / 2 - 1e-3;
    assert.ok(ok, side.title + ', ' + it.side + ' page spans ' + M.round(x, 2) + ' to ' + M.round(x + w, 2) + ' with the fold at ' + W / 2);
  }));
});

test('thick booklets are warned about, and suggest sections or creep', () => {
  const codes = (n, s) => { const p = M.bookletPlan(pagesOf(n), s || {}); return p.warnings.map((w) => w.level + ':' + w.code); };
  same(codes(28), []);
  same(codes(32), ['note:creep-hint']); // 8 sheets
  same(codes(48), ['note:creep-hint']); // 12 sheets: still fine
  same(codes(52), ['look:thick', 'note:creep-hint']); // 13 sheets
  same(codes(80), ['look:thick', 'note:creep-hint']); // 20 sheets: a long-arm stapler still reaches
  same(codes(84), ['fix:thick', 'note:creep-hint']); // 21 sheets
  same(codes(84, { section: 6 }), []);
  same(codes(52, { creep: true }), ['look:thick']);
  same(codes(8, { edge: 0 }), ['look:no-edge']);
  assert.match(M.bookletPlan(pagesOf(84), {}).steps[4], /too thick to staple/);
});
