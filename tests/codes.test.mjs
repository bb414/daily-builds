// Writing, reading, drawing and judging codes.
import test from 'node:test';
import assert from 'node:assert/strict';
import { Q, plainPrint, text } from './load.mjs';

const LINK = 'https://example.org/wexcombe-lido/join';

test('every version and repair level can be written and read back', () => {
  for (let v = 1; v <= 40; v += v < 12 ? 1 : 4) for (const level of ['L', 'M', 'Q', 'H']) {
    const code = Q.makeCode('HI ' + v, { level, minVersion: v, boost: false });
    assert.equal(code.version, v);
    assert.equal(code.grid.length, v * 4 + 17);
    const back = Q.decodeGrid(code.grid);
    assert.equal(back.text, 'HI ' + v);
    assert.equal(back.level, level);
    assert.deepEqual(back.damage.filter(Boolean), []);
  }
});

test('text is split into the cheapest mix of numbers, capitals and bytes', () => {
  const modes = t => Q.segmentText(t, 5).map(s => s.mode).join('');
  assert.equal(modes('0123456789'), 'N');
  assert.equal(modes('HTTPS://EXAMPLE.ORG'), 'A');
  assert.equal(modes('https://example.org/12345678901234567890'), 'BN');
  assert.equal(modes('a1b2c3'), 'B');
  const long = '7'.repeat(300);
  assert.ok(Q.makeCode(long).version < Q.makeCode('x'.repeat(300)).version);
});

test('accents, Chinese and emoji survive the trip', () => {
  for (const t of ['Příliš žluťoučký kůň', '海港游泳会 8:30', 'Naïve café £4.50', 'swim 🏊 club']) assert.equal(Q.decodeGrid(Q.makeCode(t).grid).text, t);
});

test('the repair level rises when it costs no extra size, and never falls', () => {
  const code = Q.makeCode(LINK, { level: 'L' });
  const plain = Q.makeCode(LINK, { level: 'L', boost: false });
  assert.equal(code.version, plain.version);
  assert.ok('LMQH'.indexOf(code.level) >= 'LMQH'.indexOf(plain.level));
});

test('too much text is refused in plain words', () => {
  assert.throws(() => Q.makeCode('x'.repeat(3000), { level: 'M' }), e => e.code === 'too-long' && /3,000 characters/.test(e.message));
  assert.throws(() => Q.makeCode(''), /nothing to put/);
  assert.equal(Q.decodeGrid(Q.makeCode('x'.repeat(2331), { level: 'M', boost: false }).grid).text.length, 2331);
});

test('damage up to the repair limit is mended, and beyond it is refused', () => {
  const code = Q.makeCode(LINK, { level: 'M', boost: false });
  const lay = Q.blockLayout(code.version, 'M');
  const path = Q.dataPath(code.version);
  const spoil = words => {
    const g = code.grid.map(r => Uint8Array.from(r));
    for (let w = 0; w < words; w++) for (let b = 0; b < 8; b += 3) { const at = path[w * 8 + b]; const x = at % code.size; g[(at - x) / code.size][x] ^= 1; }
    return Q.decodeGrid(g);
  };
  assert.equal(spoil(lay.repairs).text, LINK);
  assert.deepEqual(spoil(lay.repairs).damage, [lay.repairs]);
  assert.equal(spoil(lay.repairs + 1), null);
});

test('reads codes that are small, turned, mirrored, flipped or side by side', () => {
  const code = Q.makeCode(LINK);
  for (const scale of [1, 2, 3, 9]) assert.deepEqual(text(code, scale), [LINK], scale + ' pixels a square');
  const p = plainPrint(code, 4, 5);
  const spun = { w: p.h, h: p.w, px: new Uint8Array(p.px.length) };
  const back = { w: p.w, h: p.h, px: new Uint8Array(p.px.length) };
  for (let y = 0; y < p.h; y++) for (let x = 0; x < p.w; x++) {
    spun.px[x * p.h + (p.h - 1 - y)] = p.px[y * p.w + x];
    back.px[y * p.w + (p.w - 1 - x)] = p.px[y * p.w + x];
  }
  assert.equal(Q.readPicture(spun).codes[0].text, LINK);
  const mirrored = Q.readPicture(back).codes[0];
  assert.equal(mirrored.text, LINK);
  assert.equal(mirrored.mirrored, true);
  const flipped = Q.readPicture(Q.inverted(p)).codes[0];
  assert.equal(flipped.text, LINK);
  assert.equal(flipped.flipped, true);
  const other = plainPrint(Q.makeCode('Second one here, please', { minVersion: code.version }), 4, 5);
  const pair = { w: p.w * 2, h: p.h, px: new Uint8Array(p.px.length * 2) };
  for (let y = 0; y < p.h; y++) { pair.px.set(p.px.subarray(y * p.w, (y + 1) * p.w), y * 2 * p.w); pair.px.set(other.px.subarray(y * p.w, (y + 1) * p.w), (y * 2 + 1) * p.w); }
  assert.deepEqual(Q.readPicture(pair).codes.map(c => c.text), [LINK, 'Second one here, please']);
});

test('finds nothing in a blank picture, noise or a single dot', () => {
  const rnd = Q.seeded(4);
  for (const img of [{ w: 400, h: 300, px: new Uint8Array(120000).fill(255) }, { w: 300, h: 300, px: Uint8Array.from({ length: 90000 }, () => rnd() * 255) }, { w: 1, h: 1, px: new Uint8Array(1) }]) {
    assert.deepEqual(Q.readPicture(img).codes, []);
  }
});

test('a phone sees less from farther away, and worse when moving', () => {
  const code = Q.makeCode(LINK);
  const print = plainPrint(code);
  const limit = how => Q.readingLimit(print, how, LINK);
  const steady = limit('steady');
  assert.ok(steady <= 2, 'steady ' + steady);
  assert.ok(limit('shaky') > steady);
  assert.equal(Q.canRead(print, 0.7, 'steady', LINK).ok, false);
  assert.equal(Q.canRead(print, 8, 'side', LINK).ok, true);
});

test('the easy distance matches the usual ten to one rule of thumb', () => {
  const code = Q.makeCode(LINK);
  const far = Q.easyDistance(40, code.size);
  assert.ok(far > 360 && far < 460, String(far));
  assert.ok(Math.abs(Q.sizeForDistance(far, code.size) - 40) < 1e-9);
});

test('the outline tracer draws every dark square once, with no gaps', () => {
  const code = Q.makeCode(LINK);
  const loops = Q.traceCells((x, y) => code.grid[y][x] === 1, code.size);
  let area = 0;
  for (const p of loops) { let a = 0; p.forEach(([x, y], i) => { const [u, v] = p[(i + 1) % p.length]; a += x * v - u * y; }); area += a / 2; }
  assert.equal(area, code.grid.reduce((n, r) => n + r.reduce((a, b) => a + b, 0), 0));
});

test('logos are sized to leave half the repairs spare', () => {
  for (const level of ['M', 'Q', 'H']) {
    const code = Q.makeCode(LINK + '/and/a/longer/path', { level, boost: false });
    const share = Q.bestLogoShare(code);
    const d = Q.damageOf(code, Q.patchModules(code, Q.logoPatch(code, share)));
    assert.ok(d.share <= 0.5);
    assert.ok(share >= 0.1, level + ' ' + share);
  }
});

test('colours are judged on contrast and on which way round they are', () => {
  assert.equal(Q.judgeColours('#0b2e4a', '#ffffff').grade, 'strong');
  assert.equal(Q.judgeColours('#ffd60a', '#ffffff').grade, 'weak');
  assert.equal(Q.judgeColours('#eeeeee', '#ffffff').grade, 'stop');
  assert.equal(Q.judgeColours('#ffffff', '#0b2e4a').grade, 'flipped');
});

test('distances are rounded down, never up', () => {
  assert.deepEqual([404, 999, 1000, 1379, 2000].map(Q.sayDistance), ['40 cm', '99 cm', '1 m', '1.3 m', '2 m']);
});

function judged(img, opts) {
  const c = Q.readPicture(img).codes[0];
  return Q.judgeCode(c, Q.measureCode(img, c), opts).map(m => m.id);
}
test('a sound code has nothing wrong with it; a cramped or small one does', () => {
  const code = Q.makeCode(LINK);
  assert.deepEqual(judged(plainPrint(code, 6, 6)), []);
  assert.deepEqual(judged(plainPrint(code, 6, 6), { mm: 20, distance: 2000 }), ['small']);
  const cramped = plainPrint(code, 6, 6);
  for (let y = 0; y < cramped.h; y++) cramped.px.fill(0, y * cramped.w, y * cramped.w + 5 * 6);
  assert.deepEqual(judged(cramped), ['margin']);
});
