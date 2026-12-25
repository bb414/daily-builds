// Units, paper names and the matrices every layout is built from.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, A4, near } = require('./support');

const corners = (r) => [[r[0], r[1]], [r[0] + r[2], r[1]], [r[0], r[1] + r[3]], [r[0] + r[2], r[1] + r[3]]];
const sameCorners = (got, want, tol) => {
  const key = (p) => p.map((v) => Math.round(v / (tol || 0.01))).join(',');
  assert.deepEqual(got.map(key).sort(), want.map(key).sort());
};

test('millimetres and points convert both ways', () => {
  assert.equal(M.mmToPt(25.4), 72);
  assert.ok(near(M.ptToMm(72), 25.4, 1e-12));
  assert.ok(near(M.mmToPt(210), A4[0], 0.01));
  assert.ok(near(M.ptToMm(M.mmToPt(123.456)), 123.456, 1e-9));
});

test('round gives no negative zero and rounds halves up', () => {
  assert.ok(Object.is(M.round(-0.0001), 0));
  assert.ok(Object.is(M.round(-0, 2), 0));
  assert.ok(Object.is(M.round(-0.4, 0), 0));
  assert.equal(M.round(2.5, 0), 3);
  assert.equal(M.round(-2.5, 0), -2);
  assert.equal(M.round(0.125, 2), 0.13);
  assert.equal(M.round(1.23456), 1.235);
  assert.equal(M.round(-1.23456, 2), -1.23);
  assert.equal(M.round(1234.5678, 1), 1234.6);
});

test('nameSize names paper, slides and odd sizes', () => {
  assert.equal(M.nameSize(595.28, 841.89), 'A4 portrait');
  assert.equal(M.nameSize(841.89, 595.28), 'A4 landscape');
  assert.equal(M.nameSize(596.5, 843), 'A4 portrait'); // within about a millimetre
  assert.equal(M.nameSize(419.53, 595.28), 'A5 portrait');
  assert.equal(M.nameSize(612, 792), 'US Letter portrait');
  assert.equal(M.nameSize(792, 612), 'US Letter landscape');
  assert.equal(M.nameSize(280.63, 595.28), 'DL portrait');
  assert.equal(M.nameSize(240.94, 155.91), 'business card');
  assert.equal(M.nameSize(720, 405), '16:9 slide');
  assert.equal(M.nameSize(960, 540), '16:9 slide');
  assert.equal(M.nameSize(720, 450), '16:10 slide');
  assert.equal(M.nameSize(720, 540), '4:3 slide');
  assert.equal(M.nameSize(405, 720), '143 x 254 mm'); // a slide stood on end is not a slide
  assert.equal(M.nameSize(500, 500), '176 x 176 mm');
  assert.equal(M.nameSize(600, 841.89), '212 x 297 mm'); // 1.7 mm too wide for A4
});

test('multiply applies its second matrix first, and compose applies right to left', () => {
  const t = M.translate(10, 0); const s = M.scaleBy(2);
  assert.deepEqual(Array.from(M.applyTo(M.multiply(t, s), 1, 1)), [12, 2]);
  assert.deepEqual(Array.from(M.applyTo(M.multiply(s, t), 1, 1)), [22, 2]);
  assert.deepEqual(Array.from(M.applyTo(M.compose(M.translate(5, 0), M.scaleBy(3), M.translate(1, 0)), 0, 0)), [8, 0]);
  // against applying the matrices one at a time
  const a = [0.3, -1.2, 0.7, 2.1, 5, -3]; const b = [1.5, 0.4, -0.6, 0.9, -7, 11]; const c = [0, 1, -1, 0, 20, 4];
  const step = (x, y) => { let p = M.applyTo(c, x, y); p = M.applyTo(b, p[0], p[1]); return M.applyTo(a, p[0], p[1]); };
  for (const [x, y] of [[0, 0], [3, 4], [-10, 7.5]]) {
    const got = M.applyTo(M.compose(a, b, c), x, y); const want = step(x, y);
    assert.ok(near(got[0], want[0], 1e-9) && near(got[1], want[1], 1e-9));
  }
});

test('displayMatrix puts each corner of the box on the right corner of the shown page', () => {
  const w = 200; const h = 300;
  // turning clockwise by r degrees, worked out with plain trigonometry
  const turnCw = (x, y, r) => {
    const rad = (r * Math.PI) / 180;
    const rot = ([px, py]) => [px * Math.cos(rad) + py * Math.sin(rad), -px * Math.sin(rad) + py * Math.cos(rad)];
    const all = [[0, 0], [w, 0], [0, h], [w, h]].map(rot);
    const [rx, ry] = rot([x, y]);
    return [rx - Math.min(...all.map((p) => p[0])), ry - Math.min(...all.map((p) => p[1]))];
  };
  for (const r of [0, 90, 180, 270, -90, 450]) {
    const m = M.displayMatrix(w, h, r);
    for (const [x, y] of [[0, 0], [w, 0], [0, h], [w, h], [50, 80]]) {
      const got = M.applyTo(m, x, y); const want = turnCw(x, y, r);
      assert.ok(near(got[0], want[0], 1e-9) && near(got[1], want[1], 1e-9), r + ' degrees: (' + x + ',' + y + ') went to ' + got);
    }
  }
  // in words: a quarter turn clockwise takes the top left corner to the top right
  assert.deepEqual(Array.from(M.applyTo(M.displayMatrix(w, h, 90), 0, h)), [h, w]);
  assert.deepEqual(Array.from(M.applyTo(M.displayMatrix(w, h, 270), 0, h)), [0, 0]);
  assert.deepEqual(Array.from(M.applyTo(M.displayMatrix(w, h, 180), 0, 0)), [w, h]);
  assert.deepEqual(M.shownSize({ w, h, rotate: 270 }).w, h);
});

test('fitPage fits, centres and maps the page box onto the placed area', () => {
  const pg = { w: A4[0], h: A4[1], rotate: 0 };
  const cell = [10, 20, 400, 500];
  const f = M.fitPage(pg, cell, { fit: 'fit' });
  const s = Math.min(400 / A4[0], 500 / A4[1]);
  assert.ok(near(f.scale, s, 1e-12));
  assert.equal(f.turned, false);
  assert.ok(near(f.placed[0], 10 + (400 - s * A4[0]) / 2, 1e-9) && near(f.placed[1], 20, 1e-9));
  sameCorners(corners([0, 0, A4[0], A4[1]]).map(([x, y]) => M.applyTo(f.m, x, y)), corners(f.placed));
  // a page with its own quarter turn is fitted the way it is shown
  const turned = M.fitPage({ w: 300, h: 100, rotate: 90 }, [0, 0, 200, 200], { fit: 'fit' });
  assert.ok(near(turned.scale, 2 / 3, 1e-12));
  sameCorners(corners([0, 0, 300, 100]).map(([x, y]) => M.applyTo(turned.m, x, y)), corners(turned.placed));
});

test('fitPage turns a page only when sideways is more than 15% bigger', () => {
  const cell = [0, 0, 200, 100];
  // for a 100 wide page in this cell, sideways beats upright by h / 100
  assert.equal(M.fitPage({ w: 100, h: 114, rotate: 0 }, cell, { turn: 'auto' }).turned, false);
  const t = M.fitPage({ w: 100, h: 116, rotate: 0 }, cell, { turn: 'auto' });
  assert.equal(t.turned, true);
  assert.ok(near(t.scale, 100 / 100, 1e-12));
  assert.equal(M.fitPage({ w: 100, h: 300, rotate: 0 }, cell, { turn: 'never' }).turned, false);
  assert.equal(M.fitPage({ w: 100, h: 50, rotate: 0 }, cell, { turn: 'always' }).turned, true);
  // a turned page has its top on the left: the top edge maps to the left side of the placed area
  const top = [M.applyTo(t.m, 0, 116), M.applyTo(t.m, 100, 116)];
  top.forEach((p) => assert.ok(near(p[0], t.placed[0], 1e-9)));
  assert.ok(top[1][1] > top[0][1]); // reading along the top goes up the sheet
});

test('fitPage at actual size and with left or right alignment', () => {
  const pg = { w: 300, h: 400, rotate: 0 };
  const a = M.fitPage(pg, [0, 0, 200, 200], { fit: 'actual' });
  assert.equal(a.scale, 1);
  assert.deepEqual(Array.from(a.placed), [-50, -100, 300, 400]); // centred, spilling over the cell
  const l = M.fitPage(pg, [10, 0, 400, 200], { align: 'left' });
  const r = M.fitPage(pg, [10, 0, 400, 200], { align: 'right' });
  assert.equal(l.placed[0], 10);
  assert.ok(near(r.placed[0] + r.placed[2], 410, 1e-9));
  assert.ok(near(M.fitPage(pg, [0, 0, 600, 600], { maxScale: 1.2 }).scale, 1.2, 1e-12));
  assert.ok(near(M.fitPage(pg, [0, 0, 600, 600], { fit: 'fill' }).scale, 2, 1e-12));
});
