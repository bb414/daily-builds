// Numbered tickets: numbers in order, on fronts only, readable, and in cut-and-stack piles.
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadModel } = require('./load-model');

const M = loadModel();
const card = (n) => Array.from({ length: n }, (_, i) => ({ id: '0:' + i, file: 0, index: i, half: null, kind: 'pdf', box: [0, 0, 240.94, 155.91], w: 240.94, h: 155.91, rotate: 0, facts: {} }));
const plain = (x) => JSON.parse(JSON.stringify(x));
const numbersOn = (side) => side.items.filter((it) => it.ticket !== undefined).map((it) => it.ticket);

test('cut-and-stack numbering: once the stack is cut, every pile runs in number order', () => {
  const plan = M.cardsPlan(card(1), { numbered: true, numberCount: 45, cutStack: true, backs: 'none' });
  const perSheet = plan.counts.perSheet;
  const sheets = plan.sides.map(numbersOn);
  assert.equal(plan.counts.cards, 45);
  for (let cell = 0; cell < perSheet; cell += 1) {
    const pile = sheets.map((nums) => nums[cell]).filter((n) => n !== undefined);
    for (let k = 1; k < pile.length; k += 1) assert.equal(pile[k], pile[k - 1] + 1, 'pile ' + cell + ' is in order');
  }
  // the piles follow on from each other: the top of each pile is one more than the bottom of the last
  const tops = sheets[0];
  for (let k = 1; k < tops.length; k += 1) assert.ok(tops[k] > tops[k - 1]);
  assert.deepEqual(Array.from(new Set([].concat(...sheets))).sort((a, b) => a - b), Array.from({ length: 45 }, (_, i) => i + 1));
});

test('without cut-and-stack, numbers run across each sheet and a note suggests it', () => {
  const plan = M.cardsPlan(card(1), { numbered: true, numberCount: 25, backs: 'none' });
  assert.deepEqual(plain(numbersOn(plan.sides[0])), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  assert.ok(plan.warnings.some((w) => w.code === 'number-order'));
  assert.equal(plan.headline, '25 numbered tickets on 3 sheets.');
});

test('numbers are printed on the fronts only, padded and prefixed as asked, with a white panel', () => {
  const plan = M.cardsPlan(card(2), { numbered: true, numberFrom: 7, numberDigits: 4, numberPrefix: '#' });
  assert.equal(plan.duplex, true);
  const front = plan.sides[0]; const back = plan.sides[1];
  const texts = front.marks.filter((m) => m.t === 'text').map((m) => m.text);
  assert.equal(texts[0], '#0007');
  assert.ok(front.marks.some((m) => m.t === 'rect' && m.fill === 'w'));
  assert.equal(back.marks.filter((m) => m.t === 'text').length, 0);
  assert.match(plan.decisions.find((d) => d.code === 'numbered').text, /#0007 to #0016, at the bottom right/);
});

test('both ends puts the number on the ticket and on its stub, inside the card', () => {
  const plan = M.cardsPlan(card(1), { numbered: true, numberCount: 4, numberAt: 'both-ends', numberPanel: false, backs: 'none' });
  const side = plan.sides[0];
  side.items.filter((it) => it.ticket).forEach((it) => {
    const [x, y, w, h] = it.placed;
    const mine = side.marks.filter((m) => m.t === 'text' && m.text === M.ticketNumber(it.ticket, plan.settings));
    assert.equal(mine.length, 2);
    mine.forEach((m) => assert.ok(m.x >= x - 0.01 && m.x <= x + w + 0.01 && m.y >= y - 0.01 && m.y <= y + h + 0.01));
    assert.deepEqual(plain(mine.map((m) => m.a).sort()), ['left', 'right']);
  });
});

test('a number on a card turned to fit is turned with it', () => {
  const plan = M.cardsPlan(card(1), { numbered: true, numberCount: 4, size: 'A6', backs: 'none' });
  const it = plan.sides[0].items[0];
  const num = plan.sides[0].marks.find((m) => m.t === 'text');
  assert.equal(num.r, it.turned ? 90 : 0);
});

test('ticketNumber pads and prefixes; numberWidth grows with the text', () => {
  assert.equal(M.ticketNumber(7, { numberDigits: 3, numberPrefix: 'No. ' }), 'No. 007');
  assert.equal(M.ticketNumber(1234, { numberDigits: 3, numberPrefix: '' }), '1234');
  assert.ok(M.numberWidth('No. 0007', 10) > M.numberWidth('7', 10));
});

test('a saved job with a strange number position is explained and set back', () => {
  const r = M.readJobFile({ app: 'Fold here', kind: 'print job', version: 1, job: 'cards', settings: { cards: { numberAt: 'middle' } } });
  assert.equal(r.settings.cards.numberAt, 'bottom-right');
  assert.ok(r.problems.some((p) => /number position "middle"/.test(p)));
});
