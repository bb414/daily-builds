// Handouts, posters and cards: grids, tiles and what lines up with what.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, A4, same, page, pagesOf, near, centre } = require('./support');

const mm = M.mmToPt;
const SLIDE = [720, 405];
const rank = (vals) => { const u = Array.from(new Set(vals.map((v) => M.round(v, 1)))).sort((a, b) => a - b); return vals.map((v) => u.indexOf(M.round(v, 1))); };

// ------------------------------------------------------------------ handouts
// Every way to lay k pages out on either side of the paper, measured from scratch with the
// default margin (10 mm), gap (6 mm), header (7 mm) and number strip (4.5 mm).
function everyGrid(pg, k, paper) {
  const out = [];
  for (const landscape of [false, true]) {
    const W = landscape ? paper[1] : paper[0]; const H = landscape ? paper[0] : paper[1];
    for (let rows = 1; rows <= k; rows += 1) {
      if (k % rows) continue;
      const cols = k / rows;
      const cw = (W - 2 * mm(10) - (cols - 1) * mm(6)) / cols;
      const ch = (H - 2 * mm(10) - mm(7) - (rows - 1) * mm(6)) / rows - mm(4.5);
      out.push({ landscape, rows, cols, scale: Math.min(cw / pg[0], ch / pg[1]) });
    }
  }
  return out.sort((a, b) => b.scale - a.scale);
}

test('handouts pick the grid that prints the pages biggest, portrait unless landscape is clearly bigger', () => {
  for (const pg of [SLIDE, [720, 540], A4, [841.89, 595.28]]) {
    for (const k of M.HANDOUT_COUNTS) {
      const plan = M.handoutPlan(pagesOf(k, pg[0], pg[1]), { perSheet: k });
      const grids = everyGrid(pg, k, A4);
      const port = grids.filter((g) => !g.landscape); const land = grids.filter((g) => g.landscape);
      const choice = land[0] && land[0].scale > port[0].scale * 1.03 ? land : port;
      const [best, next] = choice;
      if (next && best.scale - next.scale < 1e-6) continue; // a tie either way is fine
      const got = [plan.sheet.landscape, plan.counts.rows, plan.counts.cols];
      same(got, [best.landscape, best.rows, best.cols], pg + ', ' + k + ' to a side');
      plan.sides[0].items.forEach((it) => assert.ok(near(it.scale, best.scale, 1e-4)));
    }
  }
  // the usual answers: 4:3 slides six to a side go 3 rows of 2 on portrait A4
  const four3 = M.handoutPlan(pagesOf(6, 720, 540), {});
  same([four3.sheet.landscape, four3.counts.rows, four3.counts.cols], [false, 3, 2]);
  // 16:9 slides: landscape would be only 1.5% bigger (36.7% against 36.2%), so the usual portrait 3 rows of 2 stays
  const wide = M.handoutPlan(pagesOf(6, ...SLIDE), {});
  same([wide.sheet.landscape, wide.counts.rows, wide.counts.cols], [false, 3, 2]);
  same(everyGrid(SLIDE, 6, A4).slice(0, 2).map((g) => [g.landscape, g.rows, g.cols, M.round(g.scale, 4)]), [[true, 3, 2, 0.3675], [false, 3, 2, 0.3622]]);
});

test('handout order runs across or down, and from the right for right-to-left', () => {
  const pos = (settings) => {
    const plan = M.handoutPlan(pagesOf(6, ...SLIDE), Object.assign({ orientation: 'portrait' }, settings));
    const items = plan.sides[0].items;
    const cs = items.map((it) => centre(it.placed));
    const col = rank(cs.map((c) => c[0])); const row = rank(cs.map((c) => -c[1]));
    return items.map((it, i) => [it.num, row[i], col[i]]);
  };
  same(pos({}), [[1, 0, 0], [2, 0, 1], [3, 1, 0], [4, 1, 1], [5, 2, 0], [6, 2, 1]]);
  same(pos({ order: 'down' }), [[1, 0, 0], [2, 1, 0], [3, 2, 0], [4, 0, 1], [5, 1, 1], [6, 2, 1]]);
  same(pos({ rtl: true }), [[1, 0, 1], [2, 0, 0], [3, 1, 1], [4, 1, 0], [5, 2, 1], [6, 2, 0]]);
});

test('note lines sit beside at most four pages', () => {
  const six = M.handoutPlan(pagesOf(20, ...SLIDE), { perSheet: 6, lines: true });
  same([six.counts.perSide, six.counts.rows, six.counts.cols, six.counts.sides], [4, 4, 1, 5]);
  assert.ok(six.decisions.some((d) => d.code === 'lines-limit'));
  const three = M.handoutPlan(pagesOf(20, ...SLIDE), { perSheet: 3, lines: true });
  same([three.counts.perSide, three.counts.rows], [3, 3]);
  assert.ok(!three.decisions.some((d) => d.code === 'lines-limit'));
  const side = three.sides[0];
  side.items.forEach((it) => {
    const [x, , w] = it.placed;
    const ruled = side.marks.filter((m) => m.t === 'line' && m.y1 === m.y2 && m.y1 <= it.cell[1] + it.cell[3] && m.y1 >= it.cell[1] - mm(4.5));
    assert.ok(ruled.length >= 5, 'page ' + it.num + ' has ' + ruled.length + ' lines');
    ruled.forEach((m) => assert.ok(m.x1 > x + w && m.x2 <= three.sheet.w - mm(10) + 0.01)); // beside the page, inside the margin
  });
});

test('handouts on one side or both: sides, sheets and the back of an odd last sheet', () => {
  const both = M.handoutPlan(pagesOf(20, ...SLIDE), {});
  same([both.counts.sides, both.counts.sheets, both.duplex, both.flip], [4, 2, true, 'long']);
  same(both.sides.map((s) => s.sheet + s.face), ['1front', '1back', '2front', '2back']);
  const one = M.handoutPlan(pagesOf(20, ...SLIDE), { sides: 'one' });
  same([one.counts.sides, one.counts.sheets, one.duplex, one.flip], [4, 4, false, null]);
  assert.ok(one.sides.every((s) => s.face === 'front'));
  const odd = M.handoutPlan(pagesOf(13, ...A4), { perSheet: 6, orientation: 'portrait' });
  same([odd.counts.sides, odd.counts.sheets, odd.counts.saved, odd.flip], [3, 2, 11, 'long']);
  assert.ok(odd.decisions.some((d) => d.code === 'odd-sides'));
  same(odd.sides[2].items.map((it) => it.num), [13]);
  same(M.handoutPlan(pagesOf(5, ...A4), { perSheet: 7 }).counts.perSide, 6); // not a choice: back to six
});

test('handout marks: a frame round each page, its number underneath, a header', () => {
  const plan = M.handoutPlan(pagesOf(8, ...SLIDE), { perSheet: 4 }, { title: 'Operations lecture' });
  const side = plan.sides[0];
  side.items.forEach((it) => {
    const [x, y, w, h] = it.placed;
    assert.ok(side.marks.some((m) => m.t === 'rect' && near(m.x, x, 0.01) && near(m.y, y, 0.01) && near(m.w, w, 0.01) && near(m.h, h, 0.01)));
    const num = side.marks.find((m) => m.t === 'text' && m.text === String(it.num));
    assert.ok(num && near(num.x, x + w / 2, 0.01) && num.y < y && num.y > y - mm(4.5) && num.a === 'center');
  });
  const texts = side.marks.filter((m) => m.t === 'text').map((m) => m.text);
  assert.ok(texts.includes('Operations lecture') && texts.includes('side 1 of 2'));
  const bare = M.handoutPlan(pagesOf(8, ...SLIDE), { perSheet: 4, frame: false, numbers: false, header: false });
  same(bare.sides[0].marks, []);
  // a blank page added in the page strip is an empty space, not a picture
  const withBlank = M.applyOrder(pagesOf(3, ...SLIDE), ['0', 'blank', '1', '2']);
  same(M.handoutPlan(withBlank, { perSheet: 4 }).sides[0].items.map((it) => it.page), [0, -1, 2, 3]);
});

// ------------------------------------------------------------------ posters
test('tileCount finds the fewest sheets that cover a length with overlaps', () => {
  same([M.tileCount(100, 100, 10), M.tileCount(100.005, 100, 10), M.tileCount(101, 100, 10), M.tileCount(190, 100, 10), M.tileCount(191, 100, 10)], [1, 1, 2, 2, 3]);
  for (const len of [150, 420.5, 999, 1683.78]) {
    for (const [p, o] of [[200, 10], [287, 28.35], [100, 0]]) {
      const n = M.tileCount(len, p, o);
      assert.ok(n * p - (n - 1) * o >= len - 1e-6 && (n === 1 || (n - 1) * p - (n - 2) * o < len), len + ' on ' + p);
    }
  }
  same(['A1', 'C4', 'Z1', 'AA1', 'AB2'], [M.tileName(0, 0), M.tileName(2, 3), M.tileName(25, 0), M.tileName(26, 0), M.tileName(27, 1)]);
});

// The part of the poster each tile prints, in poster points measured from the top left.
function tileRegions(plan, pg) {
  return plan.sides.filter((s) => s.part === 'tile').map((s) => {
    const it = s.items[0]; const md = it.md;
    assert.ok(md[1] === 0 && md[2] === 0 && near(md[0], it.scale, 1e-4) && near(md[3], it.scale, 1e-4)); // enlarged, not turned
    const [cx, cy, cw, ch] = it.clip;
    const top = md[5] + M.shownSize(pg).h * md[3]; // where the top edge of the poster falls on this sheet
    return { tile: it.tile, side: s, x0: cx - md[4], x1: cx + cw - md[4], y0: top - (cy + ch), y1: top - cy };
  });
}

test('poster tiles cover the whole enlarged page, overlapping their neighbours as asked', () => {
  const cases = [
    [page(0, ...A4), {}], [page(0, ...A4), { size: 'A1', orientation: 'portrait' }], [page(0, ...A4), { size: 'A0', paper: 'A3' }],
    [page(0, ...A4), { widthMm: 700, overlap: 15, edge: 6 }], [page(0, ...A4), { size: 'A1', overlap: 0 }],
    [page(0, 1200, 1600, { kind: 'image', rotate: 90 }), { size: 'A1', paper: 'Letter' }],
  ];
  for (const [pg, settings] of cases) {
    const plan = M.posterPlan([pg], settings);
    const o = mm(settings.overlap === undefined ? 10 : settings.overlap);
    const regions = tileRegions(plan, pg);
    const { rows, cols, tiles } = plan.counts;
    assert.equal(regions.length, tiles);
    const PW = mm(plan.counts.widthMm); const PH = mm(plan.counts.heightMm);
    regions.forEach((g, i) => {
      const r = Math.floor(i / cols); const c = i % cols;
      assert.equal(g.tile, M.tileName(r, c));
      assert.equal(g.side.title, 'Sheet ' + g.tile);
      // the scale is rounded to 4 places, which moves the far edges by up to a tenth of a point
      if (c === 0) assert.ok(near(g.x0, 0, 0.1)); else assert.ok(near(regions[i - 1].x1 - g.x0, o, 0.01), 'overlap left of ' + g.tile);
      if (r === 0) assert.ok(near(g.y0, 0, 0.1)); else assert.ok(near(regions[i - cols].y1 - g.y0, o, 0.01), 'overlap above ' + g.tile);
      if (c === cols - 1) assert.ok(near(g.x1, PW, 0.3));
      if (r === rows - 1) assert.ok(near(g.y1, PH, 0.3));
      if (c > 0) assert.ok(near(g.y0, regions[i - 1].y0, 0.01) && near(g.y1, regions[i - 1].y1, 0.01)); // rows line up
    });
    // labels name their own tile; A1 is the top left of the poster
    regions.forEach((g) => {
      if (tiles > 1) assert.ok(g.side.marks.some((m) => m.t === 'text' && m.text.startsWith(g.tile + '  (row ')));
    });
    assert.ok(near(regions[0].x0, 0, 0.1) && near(regions[0].y0, 0, 0.1) && regions[0].tile === 'A1');
    if (tiles > 1) { assert.equal(plan.sides[0].part, 'key'); assert.equal(plan.sides[0].items[0].key, true); }
    assert.equal(plan.sides.length, tiles + (tiles > 1 ? 1 : 0));
  }
  assert.equal(M.posterPlan([page(0, ...A4)], { key: false }).sides[0].part, 'tile');
});

test('a poster that just misses one sheet is shrunk onto it', () => {
  const a3 = M.posterPlan([page(0, ...A4)], { size: 'A3', paper: 'A3' });
  same([a3.counts.tiles, a3.sides.length, a3.sides[0].part], [1, 1, 'tile']);
  const k1 = Math.min((297 - 10) / 297, (420 - 10) / 420);
  assert.ok(near(a3.counts.widthMm, 297 * k1, 0.3));
  assert.match(a3.decisions.find((d) => d.code === 'shrunk-to-one').text, /printed at 97% to fit on one/);
  const a2 = M.posterPlan([page(0, ...A4)], { size: 'A2', paper: 'A3' });
  assert.ok(a2.counts.tiles > 1 && !a2.decisions.some((d) => d.code === 'shrunk-to-one'));
  assert.ok(near(a2.counts.widthMm, 420, 0.2));
});

test('posters from pictures warn when the picture will look blocky or soft', () => {
  const photo = page(0, 1200, 1600, { kind: 'image', rotate: 90, facts: M.imagePage(1200, 1600, 6, 72).facts });
  // dots per inch = pixels across / inches across the poster
  const dpi = (settings) => {
    const p = M.posterPlan([photo], settings);
    assert.equal(p.counts.dpi, Math.round(1600 / (p.counts.widthMm / 25.4)));
    return [p.counts.dpi, p.warnings.filter((w) => w.code !== 'sliver').map((w) => w.level + ':' + w.code).concat(p.decisions.filter((d) => d.code === 'res').map((d) => d.code))];
  };
  same(dpi({ size: 'A1' }), [51, ['fix:low-res']]);
  same(dpi({ size: 'A3' }), [103, ['look:soft']]);
  same(dpi({ widthMm: 200 }), [203, ['res']]);
  const half = Object.assign({}, photo, { facts: Object.assign({}, photo.facts, { imgShare: 0.5 }) });
  same(M.posterPlan([half], { widthMm: 400 }).counts.dpi, 203); // the picture only covers half the page
  assert.ok(M.posterPlan([page(0, ...A4)], {}).decisions.some((d) => d.code === 'vector'));
});

// ------------------------------------------------------------------ cards
const BIZ = [240.94, 155.91];

test('card grids: business cards, A6 and A7 edge to edge, DL, custom and too big', () => {
  const grid = (pages, s) => { const p = M.cardsPlan(pages, s); return [p.counts.perSheet, p.counts.rows, p.counts.cols, p.sheet.landscape, p.decisions.some((d) => d.code === 'flush')]; };
  same(grid(pagesOf(1, ...BIZ), {}), [10, 5, 2, false, false]);
  same(grid(pagesOf(1, ...A4), {}), [4, 2, 2, false, true]); // A4 pages become A6 cards
  same(grid(pagesOf(1, ...A4), { size: 'A7' }), [8, 2, 4, true, true]);
  same(grid(pagesOf(1, ...A4), { size: 'DL' }), [3, 1, 3, true, true]);
  same(grid(pagesOf(1, ...BIZ), { widthMm: 90, heightMm: 50 }), [10, 5, 2, false, false]);
  same(grid(pagesOf(1, ...A4), { size: 'A5', paper: 'A4' }), [2, 1, 2, true, true]);
  const big = M.cardsPlan(pagesOf(1, ...A4), { size: 'page', paper: 'A5' });
  same([big.counts.perSheet, big.warnings.map((w) => w.code)], [1, ['card-too-big']]);
  assert.match(big.warnings[0].text, /at 61%/);
  // whatever the grid, the cards stay apart and on the paper
  for (const s of [{}, { gap: 3 }, { size: 'A7' }, { size: 'ticket', paper: 'Letter' }]) {
    const plan = M.cardsPlan(pagesOf(1, ...A4), s);
    const cells = plan.sides[0].items.map((it) => it.cell);
    cells.forEach((a, i) => {
      assert.ok(a[0] >= -0.01 && a[1] >= -0.01 && a[0] + a[2] <= plan.sheet.w + 0.01 && a[1] + a[3] <= plan.sheet.h + 0.01);
      cells.slice(i + 1).forEach((b) => assert.ok(a[0] + a[2] <= b[0] + 0.01 || b[0] + b[2] <= a[0] + 0.01 || a[1] + a[3] <= b[1] + 0.01 || b[1] + b[3] <= a[1] + 0.01));
    });
  }
});

test('a gap between cards that costs a card says so', () => {
  const dl = M.cardsPlan(pagesOf(1, ...A4), { size: 'DL', gap: 3 });
  same([dl.counts.perSheet, dl.warnings.map((w) => w.code)], [1, ['gap-costs']]);
  assert.match(dl.warnings[0].text, /3 would fit on each sheet instead of 1, edge to edge/);
  const biz = M.cardsPlan(pagesOf(1, ...BIZ), { gap: 2 });
  const [a, b] = biz.sides[0].items.slice(0, 2).map((it) => it.cell);
  assert.ok(near(b[0] - (a[0] + a[2]), mm(2), 0.01));
  assert.match(biz.warnings[0].text, /10 would fit on each sheet instead of 9\./);
  same(M.cardsPlan(pagesOf(1, ...A4), { size: 'square', gap: 3 }).warnings, []); // two fit either way
});

test('two-sided cards: each back sits right behind its front after the flip', () => {
  for (const [pages, s] of [[pagesOf(2, ...BIZ), {}], [pagesOf(4, ...BIZ), { backs: 'pairs', mode: 'sequence', copies: 3 }], [pagesOf(2, ...A4), { size: 'A7' }], [pagesOf(2, ...A4), { gap: 4 }]]) {
    const plan = M.cardsPlan(pages, s);
    const { w: W, h: H } = plan.sheet;
    assert.equal(plan.duplex, true);
    // turning over about the long edge of a portrait sheet, or the short edge of a landscape one, swaps left and right
    const sideways = (plan.flip === 'long') !== plan.sheet.landscape;
    const behind = ([x, y]) => (sideways ? [W - x, y] : [x, H - y]);
    for (let i = 0; i < plan.sides.length; i += 2) {
      const [front, back] = [plan.sides[i], plan.sides[i + 1]];
      assert.equal(back.face, 'back');
      front.items.filter((f) => f.page >= 0).forEach((f) => {
        const [fx, fy] = centre(f.placed);
        const there = back.items.filter((b) => { const [bx, by] = behind(centre(b.placed)); return near(bx, fx, 0.01) && near(by, fy, 0.01); });
        assert.equal(there.length, 1, 'one back behind card ' + f.num + ' on ' + back.title);
        assert.equal(there[0].page, f.page + 1); // the page after a front is its back
      });
      assert.ok(back.items.every((b) => b.page < 0 || front.items.some((f) => f.page === b.page - 1)));
    }
  }
});

test('cut-and-stack order: cut the pile and every stack is in sequence', () => {
  for (const [n, copies] of [[14, 1], [5, 3], [8, 1]]) {
    const plan = M.cardsPlan(pagesOf(n, ...A4), { size: 'A7', cutStack: true, copies, backs: 'none' });
    const per = plan.counts.perSheet;
    const piles = [];
    for (let cell = 0; cell < per; cell += 1) piles.push(plan.sides.map((s) => s.items[cell].page).filter((p) => p >= 0));
    const expected = [];
    for (let i = 0; i < n; i += 1) for (let c = 0; c < copies; c += 1) expected.push(i);
    same([].concat(...piles), expected, n + ' cards, ' + copies + ' copies');
    assert.ok(plan.decisions.some((d) => d.code === 'cut-stack'));
  }
  // without cut-and-stack the first sheet simply fills first
  same(M.cardsPlan(pagesOf(10, ...A4), { size: 'A7' }).sides[0].items.map((it) => it.page), [0, 1, 2, 3, 4, 5, 6, 7]);
});

test('crop marks fall outside the cards, or at the paper edge for cards edge to edge', () => {
  const plan = M.cardsPlan(pagesOf(1, ...BIZ), {});
  const cells = plan.sides[0].items.map((it) => it.cell);
  const gx0 = Math.min(...cells.map((c) => c[0])); const gx1 = Math.max(...cells.map((c) => c[0] + c[2]));
  const gy0 = Math.min(...cells.map((c) => c[1])); const gy1 = Math.max(...cells.map((c) => c[1] + c[3]));
  const lines = plan.sides[0].marks.filter((m) => m.t === 'line');
  assert.equal(lines.length, 2 * (plan.counts.cols + 1) + 2 * (plan.counts.rows + 1)); // shared edges marked once
  lines.forEach((m) => {
    const inside = Math.max(m.x1, m.x2) > gx0 + 0.01 && Math.min(m.x1, m.x2) < gx1 - 0.01 && Math.max(m.y1, m.y2) > gy0 + 0.01 && Math.min(m.y1, m.y2) < gy1 - 0.01;
    assert.ok(!inside, 'mark ' + JSON.stringify(m) + ' is on a card');
    const vertical = m.x1 === m.x2;
    const edges = vertical ? cells.map((c) => [c[0], c[0] + c[2]]) : cells.map((c) => [c[1], c[1] + c[3]]);
    assert.ok([].concat(...edges).some((e) => near(e, vertical ? m.x1 : m.y1, 0.01)), 'mark lines up with a card edge');
    assert.ok(Math.min(m.x1, m.x2, m.y1, m.y2) >= mm(5) - 0.01);
  });
  const flush = M.cardsPlan(pagesOf(1, ...A4), {});
  const { w: W, h: H } = flush.sheet;
  flush.sides[0].marks.forEach((m) => {
    const nearEdge = (v, L) => v <= mm(9) + 0.01 || v >= L - mm(9) - 0.01;
    assert.ok(m.x1 === m.x2 ? nearEdge(m.y1, H) && nearEdge(m.y2, H) && near(m.x1, W / 2, 0.01) : nearEdge(m.x1, W) && near(m.y1, H / 2, 0.01));
  });
});
