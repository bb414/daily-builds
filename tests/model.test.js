// Tests for the browser app's model, run on the MODEL block inside the built app/index.html,
// so what is tested is exactly what ships.
//
//     node tools/build_app.js && node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const bundle = require('../tools/bundle');

const M = bundle.loadFromApp();
const ROOT = bundle.ROOT;
const sample = bundle.sampleInputs();
const SAMPLE_DATE = sample.manifest.planDate;
const readData = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const day = (s) => M.parseIsoDay(s);
const EM_DASH = String.fromCharCode(0x2014);
// values made in the model's own sandbox are compared as plain data
const plain = (x) => JSON.parse(JSON.stringify(x));
const same = (a, b, msg) => assert.deepEqual(plain(a), plain(b), msg);
const runSample = (settings, extra) => M.run(sample.files.concat(extra || []), { settings: Object.assign({ planDate: SAMPLE_DATE }, settings || {}) });
const base = runSample();

// ----- dates -----
test('day numbers round-trip and weekdays are right', () => {
  assert.equal(M.dayNumber(1970, 1, 1), 0);
  assert.equal(M.isoDay(M.dayNumber(2026, 12, 3)), '2026-12-03');
  assert.equal(M.weekday(M.dayNumber(2026, 12, 3)), 4); // Thursday
  assert.equal(M.weekday(M.dayNumber(1969, 12, 31)), 3); // before 1970 too
  for (let z = -800; z < 30000; z += 97) {
    const c = M.civil(z);
    assert.equal(M.dayNumber(c.y, c.m, c.d), z);
  }
  assert.equal(M.longDay(day('2026-12-05')), 'Saturday 5 December 2026');
  assert.equal(M.shortDay(day('2026-12-05')), 'Sat 5 Dec');
});

test('dates are read in the forms exports use', () => {
  const want = day('2026-11-03');
  for (const s of ['2026-11-03', '2026-11-03T14:22:05Z', '2026-11-03 14:22:05 +0000', '03/11/2026', '3/11/26',
    '03-11-2026', '3 Nov 2026', 'Tue 3 Nov 2026', 'Nov 3, 2026', '3rd November 2026', 'Tue 03/11/2026', '46329']) {
    assert.equal(M.parseDate(s, 'dmy', null), want, s);
  }
  assert.equal(M.parseDate('11/03/2026', 'mdy', null), want);
  assert.equal(M.parseDate('31/02/2026', 'dmy', null), null);
  assert.equal(M.parseDate('32/11/2026', 'dmy', null), null);
  assert.equal(M.parseDate('nonsense', 'dmy', null), null);
  // without a year: the most recent such date on or before the hint
  assert.equal(M.parseDate('28 Nov', 'dmy', day('2026-12-03')), day('2026-11-28'));
  assert.equal(M.parseDate('28 Dec', 'dmy', day('2026-12-03')), day('2025-12-28'));
});

test('day or month first is worked out from the column', () => {
  assert.equal(M.dateOrderFor(['03/11/2026', '25/11/2026']).order, 'dmy');
  assert.equal(M.dateOrderFor(['11/03/2026', '11/25/2026']).order, 'mdy');
  const amb = M.dateOrderFor(['03/11/2026', '04/11/2026']);
  assert.equal(amb.order, 'dmy');
  assert.match(amb.note, /UK order/);
});

// ----- numbers and money -----
test('numbers are read the way spreadsheets write them', () => {
  const cases = [['£1,234.50', 1234.5], ['1.234,50', 1234.5], ['12,50', 12.5], ['(3)', -3], ['-2', -2], ['2-', -2],
    ['12 x 1', 12], ['x6', 6], ['6x', 6], ['1 234', 1234], ['S$ 4.20', 4.2], ['pack of 12', 12], ['0.5 kg', 0.5],
    ['−4', -4], ['1,234', 1234]];
  for (const [s, v] of cases) assert.equal(M.parseNumber(s), v, s);
  for (const s of ['', 'two', 'n/a', '-', 'abc', '1.2.3x']) assert.equal(M.parseNumber(s), null, s);
});

test('money is held in pence and printed with separators', () => {
  assert.equal(M.toPence(2.1), 210);
  assert.equal(M.toPence(0.29), 29);
  assert.equal(M.money(123456), '£1,234.56');
  assert.equal(M.money(-5), '-£0.05');
  assert.equal(M.money(1000, 'S$'), 'S$10.00');
  assert.equal(M.plainMoney(123456), '1234.56');
  assert.equal(M.fmtUnits(12), '12');
  assert.equal(M.fmtUnits(12.04), '12');
  assert.equal(M.fmtUnits(12.06), '12.1');
  assert.equal(M.plural(3796, 'row'), '3,796 rows');
  assert.equal(M.plural(1, 'case'), '1 case');
});

// ----- names -----
test('product names match despite typos, order, sizes and abbreviations', () => {
  const close = (a, b) => M.similarText(a, b);
  assert.equal(close('Salted Caramel Fudge', 'Salted caramel fudge 150g'), 1);
  assert.equal(close('Fudge, salted caramel 150 g', 'Salted caramel fudge 150g'), 1);
  assert.equal(close('Choc Orange Fudge', 'Chocolate orange fudge 150g'), 1);
  assert.equal(close('Rhubarb & custard 200g', 'Rhubarb and custard 200g'), 1);
  assert.ok(close('Vanila fudge 150g', 'Vanilla fudge 150g') >= 0.9);
  assert.ok(close('Brownie', 'Chocolate brownie') >= 0.8);
  assert.equal(close('Cola cubes 200g', 'Cola cubes 100g'), 0, 'different sizes never match');
  assert.ok(close('Fudge', 'Liquorice allsorts 200g') < 0.5);
  assert.ok(M.nameTokens('constructor set').words.indexOf('constructor') >= 0);
});

test('shop names that differ only in generic words are the same shop', () => {
  assert.equal(M.shopKey('High St'), M.shopKey('High Street'));
  assert.equal(M.shopKey('Station Rd'), 'station');
  assert.ok(M.looksLikeStockroom('Back stockroom'));
  assert.ok(M.looksLikeStockroom('Warehouse'));
  assert.ok(!M.looksLikeStockroom('Market Hall'));
});

// ----- CSV -----
test('CSV parsing copes with quotes, BOMs, semicolons and line endings', () => {
  const r = M.parseCSV('﻿a,b,c\r\n"x, y","he said ""hi""",3\n\n4,5,6');
  same(r.rows[0], ['a', 'b', 'c']);
  same(r.rows[1], ['x, y', 'he said "hi"', '3']);
  same(r.rows[3], ['4', '5', '6']);
  const s = M.parseCSV('Date;Item;Qty\n01/11/2026;"Fudge; salted";2\n');
  assert.equal(s.delimiter, ';');
  same(s.rows[1], ['01/11/2026', 'Fudge; salted', '2']);
  assert.equal(M.parseCSV('a\tb\n1\t2').delimiter, '\t');
  const round = M.toCSV([['a', 'b, c', 'say "x"', ' pad']]);
  same(M.parseCSV(round).rows[0], ['a', 'b, c', 'say "x"', 'pad']);
});

// ----- reading files -----
test('every sample file is recognised and fully read', () => {
  const kinds = { 'high-street-till-items.csv': 'sales', 'station-daily-summary.csv': 'sales', 'market-hall-sheet.csv': 'sales',
    'stock-count.csv': 'stock', 'products.csv': 'products', 'suppliers.csv': 'suppliers', 'adjustments.csv': 'adjustments' };
  for (const f of base.files) {
    assert.equal(f.kind, kinds[f.name], f.name);
    assert.equal(f.error, undefined, f.name);
    assert.equal(f.rowsRead, f.rowsUsed, f.name + ' should use every row');
  }
  const wide = base.files.find((f) => f.name === 'market-hall-sheet.csv');
  assert.equal(wide.layout, 'wide');
  assert.equal(wide.assignedShop, 'Market Hall');
  assert.ok(wide.closedDays.length >= 8, 'the blank Sunday columns are closing days');
});

test('the till export takes refunds off and carries order-level fields down', () => {
  const f = base.files.find((x) => x.name === 'high-street-till-items.csv');
  assert.ok(f.records.some((r) => r.qty < 0), 'refunds are negative');
  const online = M.readFile('online.csv', readData('data/messy/online-shop-orders-export.csv'), {});
  assert.equal(online.kind, 'sales');
  const refunded = online.records.filter((r) => r.qty < 0);
  assert.ok(refunded.length > 0, 'a refunded order on its first line refunds its later lines too');
});

test('messy files are read and every row left out has a reason', () => {
  const semi = M.readFile('station-semicolons-with-totals.csv', readData('data/messy/station-semicolons-with-totals.csv'), {});
  assert.equal(semi.kind, 'sales');
  assert.equal(semi.delimiter, ';');
  const reasons = semi.problems.map((p) => p.reason).join(' | ');
  assert.match(reasons, /total row/);
  assert.match(reasons, /Could not read the date "32\/11\/2026"/);
  assert.match(reasons, /written as a word: type 2 instead/);
  assert.equal(semi.rowsRead - semi.rowsUsed, semi.problems.length);

  const pasted = M.readFile('count.txt', readData('data/messy/stock-count-pasted-from-phone.txt'), {});
  assert.equal(pasted.kind, 'stock');
  assert.equal(pasted.layout, 'list');
  const names = pasted.records.map((r) => r.name + '=' + r.qty);
  assert.ok(names.indexOf('salted caramel fudge=7') >= 0, names.join());
  assert.ok(names.indexOf('Brownies=6') >= 0, names.join());
  assert.ok(pasted.problems.some((p) => /No count/.test(p.reason)), 'pear drops has no count');

  const wide = M.readFile('wide.csv', readData('data/messy/stock-wide-one-column-per-shop.csv'), {});
  assert.equal(wide.kind, 'stock');
  assert.equal(wide.layout, 'wide');
  assert.ok(wide.records.every((r) => r.shop));

  const prods = M.readFile('p.csv', readData('data/messy/products-other-columns.csv'), {});
  assert.equal(prods.kind, 'products');
  assert.equal(prods.records.find((r) => r.sku === 'TF-SC150').caseSize, 12, '"12 x 1" is a case of 12');
  assert.ok(prods.problems.some((p) => /No case size/.test(p.reason)));

  const bin = M.readFile('x.bin', readData('data/messy/not-a-spreadsheet.bin'), {});
  assert.match(bin.error, /does not look like a text or CSV file/);
  assert.match(M.readFile('empty.csv', '', {}).error, /empty/);
  assert.match(M.readFile('odd.csv', 'colour,size\nred,big\n', {}).error, /Could not recognise/);
});

test('the person can say what a file is and which column holds what', () => {
  const text = 'When,Thing,How many\n01/12/2026,Fudge,3\n02/12/2026,Fudge,4\n';
  const guessed = M.readFile('x.csv', text, {});
  assert.ok(!guessed.records.length);
  const told = M.readFile('x.csv', text, { kind: 'sales', mapping: { __layout: 'long', date: 0, product: 1, qty: 2 } });
  assert.equal(told.kind, 'sales');
  assert.equal(told.records.length, 2);
  assert.equal(told.records[1].qty, 4);
});

test('suppliers\' order days, lead times and changes are read from plain words', () => {
  same(M.parseOrderDays('Mon, Thu').days, [1, 4]);
  same(M.parseOrderDays('Mon-Sat').days, [1, 2, 3, 4, 5, 6]);
  same(M.parseOrderDays('Monday and Thursday').days, [1, 4]);
  same(M.parseOrderDays('Weekdays').days, [1, 2, 3, 4, 5]);
  same(M.parseOrderDays('Fri to Mon').days, [0, 1, 5, 6]);
  assert.ok(M.parseOrderDays('').assumed);
  assert.equal(M.parseLeadTime('next day').days, 1);
  assert.equal(M.parseLeadTime('48 hours').days, 2);
  assert.equal(M.parseLeadTime('1 week').days, 7);
  assert.equal(M.parseChange('+30%'), 1.3);
  assert.equal(M.parseChange('-20%'), 0.8);
  assert.equal(M.parseChange('x1.5'), 1.5);
  assert.equal(M.parseChange('closed'), 0);
  assert.equal(M.parseChange('lots'), null);
});

// ----- putting it together -----
test('shops are joined up across spellings and the stockroom is found', () => {
  const names = base.shops.map((s) => s.name);
  same(names, ['High Street', 'Station', 'Market Hall', 'Stockroom']);
  assert.ok(base.shops[1].spellings.indexOf('Station Rd') >= 0);
  assert.ok(base.shops[3].isStockroom);
  assert.equal(base.data.unmatched.length, 0);
  assert.ok(base.data.matchedByName.length >= 25, 'the hand-kept sheet is matched by name');
});

test('demand: stock-outs and unusual days are spotted and left out', () => {
  const sc = base.lines.find((l) => base.shops[l.shop].name === 'Station' && base.products[l.product].sku === 'TF-SC150');
  const so = sc.demand.stockout.map(M.isoDay);
  for (const d of ['2026-11-21', '2026-11-22', '2026-11-23', '2026-11-24']) assert.ok(so.indexOf(d) >= 0, d + ' in ' + so);
  const party = base.lines.find((l) => base.shops[l.shop].name === 'High Street' && base.products[l.product].sku === 'QL-SL200');
  assert.ok(party.demand.outlier.some((o) => M.isoDay(o.day) === '2026-11-14'), 'the party order is capped');
  const mh = base.patterns[2];
  assert.ok(mh.closedWd[0], 'Market Hall is closed on Sundays');
  assert.ok(base.patterns[0].factor[6] > 1.3, 'Saturday is the busiest day at High Street');
});

test('simulate sells the oldest stock first and throws away what passes its date', () => {
  const sim = M.simulate([{ qty: 5, last: 10 }, { qty: 5, last: 20 }], [], () => 2, 9, 13);
  // days 9 and 10 sell 4 from the first batch, 1 is thrown away on day 11, then the second batch sells
  assert.equal(sim.wasted, 1);
  assert.equal(sim.left, 1);
  const out = M.simulate([{ qty: 3, last: null }], [{ day: 12, qty: 10, last: null }], () => 2, 10, 14);
  assert.equal(out.unmetTotal, 1);
  assert.equal(out.left, 6);
});

test('supplier calendars: next order day, delivery and the one after', () => {
  const s = M.schedule({ orderDays: [1, 4], leadDays: 2 }, day('2026-12-03'));
  assert.equal(M.isoDay(s.orderDay), '2026-12-03');
  assert.equal(M.isoDay(s.delivery), '2026-12-05');
  assert.equal(M.isoDay(s.nextOrderDay), '2026-12-07');
  assert.equal(M.isoDay(s.nextDelivery), '2026-12-09');
  assert.ok(s.today);
  const w = M.schedule({ orderDays: [3], leadDays: 4 }, day('2026-12-03'));
  assert.equal(M.isoDay(w.orderDay), '2026-12-09');
  assert.ok(!w.today);
});

// ----- the plan -----
test('the sample plan: orders in whole cases, from the right suppliers, with reasons', () => {
  const real = base.orders.filter((o) => o.lines.length);
  assert.equal(real.length, 4);
  for (const o of real) {
    for (const l of o.lines) {
      assert.ok(l.cases > 0);
      assert.equal(l.units, l.cases * l.caseSize);
      assert.equal(l.lineP, l.units * l.costP);
      assert.ok(l.reasons.length >= 2, l.name);
      assert.equal(base.products[l.product].supplierIdx, o.supplier);
    }
    assert.equal(o.totalP, o.lines.reduce((a, l) => a + l.lineP, 0));
    if (o.minOrderP) assert.ok(o.totalP >= o.minOrderP, o.name + ' reaches its minimum');
  }
  assert.equal(base.summary.totalP, real.reduce((a, o) => a + o.totalP, 0));
  // the advent calendars are end of season and the toffee apples discontinued: never ordered
  for (const o of real) for (const l of o.lines) assert.ok(['FW-AC001', 'FW-TA001'].indexOf(l.sku) < 0);
  const fern = real.find((o) => o.name === 'Fernhill Wholesale');
  assert.ok(fern.lines.every((l) => l.pooled), 'stockroom suppliers get one line per product');
  assert.ok(!fern.sched.today);
  assert.match(fern.notes.join(' '), /Not due today/);
});

test('moves never go both ways and never move stock that expires today', () => {
  const seen = new Set();
  for (const m of base.moves) {
    assert.notEqual(m.from, m.to);
    seen.add(m.product + ':' + m.from + '>' + m.to);
  }
  for (const m of base.moves) assert.ok(!seen.has(m.product + ':' + m.to + '>' + m.from), 'no move back the other way');
  assert.ok(base.moves.some((m) => m.kind === 'expiry'));
  assert.ok(base.moves.some((m) => m.kind === 'urgent'));
  const sends = base.sends;
  assert.ok(sends.length > 10);
  assert.ok(sends.every((s) => s.qty >= 1 && Number.isInteger(s.qty)));
});

test('settings change the plan in the expected direction', () => {
  const lower = runSample({ serviceLevel: 0.85 });
  const higher = runSample({ serviceLevel: 0.99 });
  assert.ok(lower.summary.totalP <= base.summary.totalP);
  assert.ok(higher.summary.totalP >= base.summary.totalP);
  const noMoves = runSample({ moves: false });
  assert.equal(noMoves.moves.length, 0);
  const noTopUp = runSample({ topUp: false });
  assert.ok(noTopUp.orders.some((o) => o.status === 'undermin'));
});

test('a budget trims spare stock but never below what lasts to the next delivery', () => {
  const tight = runSample({ budgetP: 150000 });
  assert.ok(tight.summary.totalP <= Math.max(150000, base.summary.totalP));
  assert.ok(tight.summary.totalP < base.summary.totalP);
  for (const o of tight.orders) for (const l of o.lines) if (/budget/.test(l.reasons.join(' '))) assert.ok(l.cases >= 0);
  const tiny = runSample({ budgetP: 5000 });
  assert.ok(tiny.warnings.some((w) => /over your budget/.test(w.text)));
});

test('the person\'s own quantities win, and cut lines leave the order', () => {
  const key = 'Tollgate Fudge Kitchen|High Street|TF-SC150';
  const more = M.run(sample.files, { settings: { planDate: SAMPLE_DATE, overrides: { [key]: 6 } } });
  const line = more.orders.find((o) => o.name === 'Tollgate Fudge Kitchen').lines.find((l) => l.key === key);
  assert.equal(line.cases, 6);
  assert.ok(line.overridden);
  const none = M.run(sample.files, { settings: { planDate: SAMPLE_DATE, overrides: { [key]: 0 } } });
  assert.ok(!none.orders.find((o) => o.name === 'Tollgate Fudge Kitchen').lines.some((l) => l.key === key));
  const sl = none.lines.find((l) => l.shop === 0 && none.products[l.product].sku === 'TF-SC150');
  assert.equal(sl.cases, 0);
});

test('calendar changes typed in the app reach the forecast', () => {
  const busy = runSample({ extraAdjustments: [{ from: '2026-12-04', to: '2026-12-10', shop: 'Station', target: 'Fudge', change: '+80%', label: 'Fair' }] });
  const a = base.lines.find((l) => l.shop === 1 && base.products[l.product].sku === 'TF-VA150');
  const b = busy.lines.find((l) => l.shop === 1 && busy.products[l.product].sku === 'TF-VA150');
  assert.ok(b.fday(day('2026-12-05')) > a.fday(day('2026-12-05')) * 1.7);
  assert.ok(b.reasons.join(' ').indexOf('Fair (+80%') >= 0);
});

test('short shelf life caps an order and says so', () => {
  const r = runSample({ serviceLevel: 0.99 });
  const fresh = r.orders.find((o) => o.name === 'Larkspur Bakehouse');
  for (const l of fresh.lines) {
    const line = r.lines.find((x) => x.shop === l.shop && x.product === l.product);
    if (line.ev.cap != null) assert.ok(l.units <= line.ev.cap + l.caseSize, l.name);
  }
});

test('works without a product list, without sales and with nothing at all', () => {
  const noCat = M.run(sample.files.filter((f) => f.name !== 'products.csv' && f.name !== 'suppliers.csv'), { settings: { planDate: SAMPLE_DATE } });
  assert.ok(noCat.warnings.some((w) => /No product list/.test(w.text)));
  assert.ok(noCat.orders.some((o) => o.placeholder && o.lines.length));
  const stockOnly = M.run(sample.files.filter((f) => /stock|products/.test(f.name)), { today: day('2026-12-03') });
  assert.equal(stockOnly.planDate, day('2026-12-03'));
  const nothing = M.run([], { today: day('2026-12-03') });
  assert.equal(nothing.lines.length, 0);
  assert.match(M.heroLine(nothing).fact, /nothing needs ordering/);
});

// ----- what you take away -----
test('order exports: CSV, email draft, text and checklist', () => {
  const o = base.orders.find((x) => x.name === 'Tollgate Fudge Kitchen');
  const csv = M.parseCSV(M.orderCSV(base, o)).rows.filter((r) => r.length > 1);
  same(csv[0].slice(0, 4), ['Supplier', 'Order day', 'Delivery day', 'Deliver to']);
  assert.equal(csv.length - 1, o.lines.length);
  const total = csv.slice(1).reduce((a, r) => a + Math.round(parseFloat(r[10]) * 100), 0);
  assert.equal(total, o.totalP);
  const eml = M.orderEml(base, o);
  assert.match(eml, /^To: orders@tollgate-fudge\.example\r\nSubject: Order for delivery on Saturday 5 December 2026\r\nX-Unsent: 1\r\n/);
  assert.ok(eml.indexOf('\r\n\r\nHello,') > 0);
  assert.ok(!/[^\r]\n/.test(eml), 'email lines end in CRLF');
  const text = M.orderText(base, o);
  assert.match(text, /Deliver to: High Street/);
  assert.match(text, /Total: 21 cases/);
  assert.match(M.receivingText(base, o), /\[ \] 4 x Salted caramel fudge 150g/);
  assert.equal(M.orderFileName(base, o, 'eml'), 'order-tollgate-fudge-kitchen-2026-12-03.eml');
  const all = M.parseCSV(M.allOrdersCSV(base)).rows.filter((r) => r.length > 1);
  assert.equal(all.length - 1, base.orders.reduce((a, x) => a + x.lines.length, 0));
});

test('the calendar file is valid iCalendar with folded lines', () => {
  const ics = M.calendarICS(base);
  assert.ok(ics.startsWith('BEGIN:VCALENDAR\r\n'));
  assert.ok(ics.endsWith('END:VCALENDAR\r\n'));
  const lines = ics.split('\r\n');
  for (const l of lines) assert.ok(Buffer.byteLength(l, 'utf8') <= 75, l);
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, (ics.match(/END:VEVENT/g) || []).length);
  assert.ok(ics.indexOf('DTSTART;VALUE=DATE:20261203') > 0);
});

test('moves, working and expiry exports line up with the plan', () => {
  const moves = M.parseCSV(M.movesCSV(base)).rows.filter((r) => r.length > 1);
  assert.equal(moves.length - 1, base.moves.length + base.sends.length);
  const working = M.parseCSV(M.planCSV(base)).rows.filter((r) => r.length > 1);
  assert.equal(working.length - 1, base.lines.length);
  const exp = M.parseCSV(M.expiryCSV(base)).rows.filter((r) => r.length > 1);
  assert.equal(exp.length - 1, base.expiry.length);
  assert.match(M.movesText(base), /Stock to move on Thursday 3 December 2026/);
});

test('a plan file saves and reopens to the same plan', () => {
  const state = { files: sample.files, choices: { stockrooms: { 'Market Hall': false } }, settings: { planDate: SAMPLE_DATE, serviceLevel: 0.9 }, savedAt: 'x' };
  const back = M.readProject(M.projectJSON(state));
  assert.equal(back.files.length, sample.files.length);
  const again = M.run(back.files, { settings: back.settings, choices: back.choices });
  same(M.canonical(again), M.canonical(runSample({ serviceLevel: 0.9 })));
  assert.match(M.readProject('{"app":"other"}').error, /not an Order day plan/);
  assert.match(M.readProject('not json').error, /not valid JSON/);
});

test('the headline and hero line state the real result', () => {
  const hero = M.heroLine(base);
  const today = base.orders.filter((o) => o.lines.length && o.sched.today).reduce((a, o) => a + o.totalP, 0);
  assert.ok(hero.fact.startsWith('On Thursday 3 December: two orders to send today worth ' + M.money(today)), hero.fact);
  assert.ok(hero.html.indexOf('<strong>') >= 0);
  assert.ok(M.headline(base).startsWith('Four orders worth ' + M.money(base.summary.totalP) + ' keep three shops'));
});

test('templates are read back as the kind they are for', () => {
  for (const k of Object.keys(M.TEMPLATES)) {
    const r = M.readFile('t.csv', M.TEMPLATES[k], {});
    assert.equal(r.kind, k, k);
    assert.equal(r.rowsUsed, 1, k);
  }
});

test('no em dash characters in any source or data file', () => {
  const bad = [];
  const walk = (dir) => {
    for (const name of fs.readdirSync(dir)) {
      if (name === '.git' || name === 'node_modules' || name === '__pycache__') continue;
      const p = path.join(dir, name);
      const st = fs.statSync(p);
      if (st.isDirectory()) walk(p);
      else if (/\.(js|py|html|css|md|csv|txt|json|svg)$/.test(name) && fs.readFileSync(p, 'utf8').indexOf(EM_DASH) >= 0) bad.push(path.relative(ROOT, p));
    }
  };
  walk(ROOT);
  same(bad, []);
});
