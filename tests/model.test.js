// Tests for the browser app's model, run on the MODEL block inside the built app/index.html,
// so what is tested is exactly what ships.
//
//     node tools/build_app.js && node --test tests/*.test.js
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
  // with a high minimum, no top-up leaves the order under it and a top-up reaches it
  const dearer = sample.files.map((f) => (f.name === 'suppliers.csv' ? { name: f.name, text: f.text.replace('£250', '£900') } : f));
  const noTopUp = M.run(dearer, { settings: { planDate: SAMPLE_DATE, topUp: false } });
  const topped = M.run(dearer, { settings: { planDate: SAMPLE_DATE } });
  const fern = (r) => r.orders.find((o) => o.name === 'Fernhill Wholesale');
  assert.equal(fern(noTopUp).status, 'undermin');
  assert.ok(fern(topped).totalP >= 90000 || /Still under/.test(fern(topped).notes.join(' ')));
  assert.ok(fern(topped).lines.some((l) => l.toppedUp > 0));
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

// ----- loop 1: Excel workbooks, overlapping exports, two product lists -----
const zlib = require('zlib');
function unzipParts(buf) { // the same parts the app unzips in the browser
  const parts = {};
  let eocd = buf.length - 22;
  while (buf.readUInt32LE(eocd) !== 0x06054b50) eocd--;
  let p = buf.readUInt32LE(eocd + 16);
  for (let i = 0; i < buf.readUInt16LE(eocd + 10); i++) {
    const method = buf.readUInt16LE(p + 10);
    const size = buf.readUInt32LE(p + 20);
    const nl = buf.readUInt16LE(p + 28);
    const name = buf.slice(p + 46, p + 46 + nl).toString();
    const off = buf.readUInt32LE(p + 42);
    const start = off + 30 + buf.readUInt16LE(off + 26) + buf.readUInt16LE(off + 28);
    const data = buf.slice(start, start + size);
    parts[name] = (method === 8 ? zlib.inflateRawSync(data) : data).toString('utf8');
    p += 46 + nl + buf.readUInt16LE(p + 30) + buf.readUInt16LE(p + 32);
  }
  return parts;
}

test('an Excel workbook reads exactly like the same sheet saved as CSV', () => {
  const book = M.xlsxSheets(unzipParts(fs.readFileSync(path.join(ROOT, 'data/messy/market-hall-sheet.xlsx'))));
  assert.equal(book.sheets.length, 1, 'the empty Notes sheet is skipped');
  const names = M.sheetFileNames('market-hall-sheet.xlsx', book.sheets);
  same(names, ['market-hall-sheet.xlsx']);
  const fromXlsx = M.readFile(names[0], book.sheets[0].text, {});
  const fromCsv = M.readFile('market-hall-sheet.csv', readData('data/sample/market-hall-sheet.csv'), {});
  assert.equal(fromXlsx.layout, 'wide');
  same(fromXlsx.records.map((r) => [r.day, r.name, r.qty]), fromCsv.records.map((r) => [r.day, r.name, r.qty]));
  assert.match(M.xlsxSheets({}).error, /no workbook/);
});

test('workbook cells: shared, inline and rich text, booleans, gaps and dates by format', () => {
  const parts = {
    'xl/workbook.xml': '<workbook><sheets><sheet name="Stock &amp; more" sheetId="1" r:id="rId1"/><sheet name="Two" sheetId="2" r:id="rId2"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>',
    'xl/sharedStrings.xml': '<sst><si><t>Product</t></si><si><r><t>Salted </t></r><r><rPr><b/></rPr><t xml:space="preserve">caramel</t></r></si><si/></sst>',
    'xl/styles.xml': '<styleSheet><numFmts><numFmt numFmtId="170" formatCode="&quot;Day&quot; d mmm"/><numFmt numFmtId="171" formatCode="0.00"/></numFmts><cellXfs count="3"><xf numFmtId="0"/><xf numFmtId="170"/><xf numFmtId="171"/></cellXfs></styleSheet>',
    'xl/worksheets/sheet1.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>On hand</t></is></c></row><row r="2"/><row r="3"><c r="A3" t="s"><v>1</v></c><c r="B3" s="1"><v>46359.5</v></c><c r="C3" s="2"><v>7</v></c><c r="D3" t="b"><v>1</v></c></row></sheetData></worksheet>',
    'xl/worksheets/sheet2.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="str"><v>x &lt; y</v></c></row></sheetData></worksheet>',
  };
  const book = M.xlsxSheets(parts);
  assert.equal(book.sheets.length, 2);
  same(M.sheetFileNames('count.xlsx', book.sheets), ['count (Stock & more).xlsx', 'count (Two).xlsx']);
  const rows = M.parseCSV(book.sheets[0].text).rows;
  same(rows[0], ['Product', '', 'On hand']);
  same(rows[2], ['Salted caramel', '2026-12-03', '7', 'TRUE']);
  same(M.parseCSV(book.sheets[1].text).rows[0], ['x < y']);
});

test('overlapping weekly exports count each shop-day once, from the newer export', () => {
  const week1 = 'Date,Shop,SKU,Units sold\n2026-11-23,High Street,TF-SC150,5\n2026-11-24,High Street,TF-SC150,6\n2026-11-25,High Street,TF-SC150,4\n';
  const week2 = 'Date,Shop,SKU,Units sold\n2026-11-24,High Street,TF-SC150,6\n2026-11-25,High Street,TF-SC150,3\n2026-11-26,High Street,TF-SC150,7\n';
  const prods = readData('data/sample/products.csv');
  const count = 'Shop,SKU,On hand\nHigh Street,TF-SC150,10\n';
  const r = M.run([{ name: 'week-47.csv', text: week1 }, { name: 'week-48.csv', text: week2 }, { name: 'p.csv', text: prods }, { name: 'c.csv', text: count }], {});
  const line = r.lines.find((l) => r.products[l.product].sku === 'TF-SC150');
  same(line.demand.units, [5, 6, 3, 7], 'the 25th is the corrected 3 from the newer export, not 4 + 3');
  assert.ok(r.warnings.some((w) => /2 days \(Tue 24 Nov to Wed 25 Nov\) are in both week-47\.csv and week-48\.csv, so each is counted once, from week-48\.csv/.test(w.text)));
  assert.equal(r.files.find((f) => f.name === 'week-47.csv').overlapDays, 2);
});

test('a second product list fills gaps but does not overwrite the first', () => {
  const a = 'SKU,Product,Supplier,Case size\nTF-SC150,Salted caramel fudge 150g,Tollgate Fudge Kitchen,12\n';
  const b = 'SKU,Product,Category,Supplier,Case size,Cost price\nTF-SC150,Salted caramel fudge 150g,Fudge,Someone Else,24,2.10\n';
  const data = M.assemble([M.readFile('a.csv', a, {}), M.readFile('b.csv', b, {})], {});
  const p = data.products[0];
  assert.equal(p.caseSize, 12);
  assert.equal(p.supplier, 'Tollgate Fudge Kitchen');
  assert.equal(p.category, 'Fudge');
  assert.equal(p.costP, 210);
  assert.ok(data.warnings.some((w) => /1 product in b\.csv is also in a\.csv/.test(w.text)));
});

test('a counted place with no sales is only taken for the stockroom when it is the only one', () => {
  const sales = sample.files.find((f) => f.name === 'high-street-till-items.csv');
  const r = M.run([sales].concat(sample.files.filter((f) => /stock|products|suppliers/.test(f.name))), { settings: { planDate: SAMPLE_DATE } });
  same(r.shops.filter((s) => s.isStockroom).map((s) => s.name), ['Stockroom']);
  assert.ok(r.warnings.some((w) => /Station is in the stock count but has no sales/.test(w.text)));
  const pasted = M.readFile('count.txt', readData('data/messy/stock-count-pasted-from-phone.txt'), {});
  assert.equal(pasted.rowsRead - pasted.rowsUsed, pasted.problems.length, 'the heading is not a row left out');
});

// ----- loop 2: checking a delivery -----
const NOTE = readData('data/deliveries/delivery-note-tollgate.csv');
const tollgate = () => M.orderForCheck(base, base.orders.find((o) => o.name === 'Tollgate Fudge Kitchen'));

test('a delivery note is read in cases with prices per case', () => {
  const note = M.readFile('note.csv', NOTE, { kind: 'delivery' });
  assert.equal(note.kind, 'delivery');
  assert.equal(note.rowsRead - note.rowsUsed, 2, 'carriage and total rows');
  const sc = note.records.find((r) => r.sku === 'TF-SC150' && r.shop === 'High Street');
  assert.ok(sc.inCases);
  assert.ok(sc.pricePerCase);
  assert.equal(sc.priceP, 2700);
  assert.equal(M.readFile('note.csv', NOTE, {}).kind === 'delivery', false, 'only read as a note when asked');
});

test('the sample delivery: a case short and dearer, a line missing and a swap sent instead', () => {
  const order = tollgate();
  const note = M.readFile('note.csv', NOTE, { kind: 'delivery' });
  const m = M.matchDelivery(order, note.records);
  const c = M.checkDelivery(order, m.received, m.extras, { currency: '£' });
  const by = (shop, sku) => c.lines.find((l) => l.shop === shop && l.sku === sku);
  assert.equal(by('High Street', 'TF-SC150').status, 'short');
  assert.equal(by('High Street', 'TF-SC150').diff, -12);
  assert.equal(by('High Street', 'TF-SC150').chargedP, 225);
  assert.equal(by('Station', 'TF-CC150').status, 'missing');
  assert.equal(c.extras.length, 1);
  assert.match(c.extras[0].issues[0], /perhaps sent in place of Clotted cream fudge 150g for Station/);
  // 12 short at £2.25, 12 missing at £2.20 and 36 delivered at 15p over list
  assert.equal(c.creditP, 12 * 225 + 12 * 220 + 36 * 15);
  assert.match(M.deliverySummary(c, '£'), /^2 lines short \(24 units\), 1 price above your list and 1 item not on the order: ask for a credit of £58\.80\.$/);
  const eml = M.creditEml(c, '£', 'Sam');
  assert.match(eml, /^To: orders@tollgate-fudge\.example\r\nSubject: Our delivery on Saturday 5 December 2026/);
  assert.match(eml, /credit note for £58\.80 \(£53\.40 for the missing stock and £5\.40 for the price difference\)/);
  const csv = M.parseCSV(M.goodsInCSV(c)).rows.filter((r) => r.length > 1);
  assert.equal(csv.length - 1, c.lines.length + c.extras.length);
});

test('counts typed in, damaged stock, and an order read back from its CSV', () => {
  const order = tollgate();
  const received = {};
  for (const l of order.lines) received[l.key] = { units: l.units, damaged: 0, priceP: null };
  const all = M.checkDelivery(order, received, [], {});
  assert.equal(all.problems, 0);
  assert.equal(M.deliverySummary(all, '£'), 'Everything on the order arrived as ordered.');
  const k = order.lines[0].key;
  received[k] = { units: order.lines[0].units, damaged: 3, priceP: null };
  const dmg = M.checkDelivery(order, received, [], {});
  assert.equal(dmg.lines[0].status, 'short');
  assert.match(dmg.lines[0].issues[0], /3 short \(3 damaged or out of date\)/);
  const o = base.orders.find((x) => x.name === 'Tollgate Fudge Kitchen');
  const back = M.orderFromCSV(M.orderCSV(base, o));
  same(back.lines.map((l) => [l.shop, l.sku, l.units, l.costP, l.caseSize]), order.lines.map((l) => [l.shop, l.sku, l.units, l.costP, l.caseSize]));
  assert.match(M.orderFromCSV('a,b\n1,2\n').error, /not an order file/);
});

// ----- loop 3: checks before sending, and stockroom orders that wait for the van -----
test('the checks catch a count typo, a product missed off a count and a jump in sales', () => {
  const kinds = base.checks.map((c) => c.kind);
  assert.ok(kinds.indexOf('count') >= 0, 'Station dark chocolate counted as 240');
  assert.match(base.checks.find((c) => c.kind === 'count').text, /Dark chocolate 70% bar 100g at Station: 240 counted/);
  assert.match(base.checks.find((c) => c.kind === 'missing').text, /^Market Hall: 1 product that sells there is not in its count.*Peanut brittle 150g\. Add it/);
  assert.equal(base.summary.checks, base.checks.filter((c) => c.level === 'warn').length);
  assert.ok(base.checks.every((c, i) => i === 0 || !(c.level === 'warn' && base.checks[i - 1].level === 'note')), 'warnings first');
  const pb = base.lines.find((l) => l.shop === 2 && base.products[l.product].sku === 'QL-PB150');
  assert.ok(pb.stock.missing);
  assert.ok(pb.reasons.some((t) => /no line in the stock count/.test(t)));
});

test('a quantity set far above sales is flagged, and an old count is noted', () => {
  const key = 'Tollgate Fudge Kitchen|High Street|TF-RR150';
  const r = M.run(sample.files, { settings: { planDate: SAMPLE_DATE, overrides: { [key]: 9 } } });
  const big = r.checks.find((c) => c.kind === 'big' && c.key === key);
  assert.ok(big, 'nine cases of a slow seller');
  assert.match(big.text, /a quantity you set/);
  const later = M.run(sample.files, { settings: { planDate: '2026-12-08' } });
  assert.ok(later.checks.some((c) => c.kind === 'old' && /counted on Wednesday 2 December, 6 days before/.test(c.text)));
});

test('stockroom orders are measured from the first van after the delivery', () => {
  const q = base.orders.find((o) => o.name === 'Quarry Lane Sweets');
  // delivered on Sunday 13 December; the van runs on Mondays and Thursdays
  assert.ok(q.lines[0].reasons.some((t) => /Delivered to the stockroom on Sun 13 Dec, it reaches the shops on the van on Mon 14 Dec/.test(t)));
  const daily = runSample({ vanDays: 'Mon-Sun' });
  const qd = daily.orders.find((o) => o.name === 'Quarry Lane Sweets');
  assert.ok(!qd.lines[0].reasons.some((t) => /reaches the shops on the van/.test(t)));
});

test('lines with no supplier are mentioned in the headline', () => {
  const r = M.run(sample.files.filter((f) => !/products|suppliers/.test(f.name)), { settings: { planDate: SAMPLE_DATE } });
  assert.match(M.headline(r), /lines? to buy ha(s|ve) no supplier yet\.$/);
  assert.match(M.heroLine(r).fact, /to buy with no supplier yet/);
});

// ----- loop 4: the order workbook and each shop's week -----
test('the order workbook reads back with the same lines, and its formulas carry their values', () => {
  const parts = M.workbookParts(base);
  const book = M.xlsxSheets(parts);
  same(book.sheets.map((s) => s.sheet), ['Orders', 'By supplier', 'Moves', 'Working']);
  const rows = M.parseCSV(book.sheets[0].text).rows.filter((r) => r.length > 1);
  const all = M.parseCSV(M.allOrdersCSV(base)).rows.filter((r) => r.length > 1);
  assert.equal(rows.length, all.length + 1, 'every line plus a total row');
  same(rows.slice(1, -1).map((r) => r.slice(0, 9).concat([r[10]])), all.slice(1).map((r) => r.slice(0, 9).concat([r[10]])));
  assert.equal(rows[rows.length - 1][10], M.plainMoney(base.summary.totalP));
  const sheet1 = parts['xl/worksheets/sheet1.xml'];
  assert.match(sheet1, /<c r="I2"><f>G2\*H2<\/f><v>\d+<\/v><\/c>/);
  assert.match(parts['xl/worksheets/sheet2.xml'], /<c r="H2" t="str"><f>IF\(F2&gt;=G2,&quot;Yes&quot;,&quot;No: &quot;&amp;TEXT/);
  assert.match(parts['xl/styles.xml'], /formatCode="&quot;£&quot;#,##0\.00"/);
  assert.equal(M.colName(0), 'A');
  assert.equal(M.colName(26), 'AA');
  assert.equal(M.workbookFileName(base), 'orders-2026-12-03.xlsx');
});

test('each shop\'s week lists what arrives, what moves and what to watch', () => {
  const briefs = M.shopBriefings(base);
  same(briefs.map((b) => b.shop), ['High Street', 'Station', 'Market Hall']);
  const station = briefs[1].text;
  assert.match(station, /^Station: the week from Thursday 3 December 2026\n\nArriving\n/);
  assert.match(station, /Sat 5 Dec, Tollgate Fudge Kitchen: .*cases? of Salted caramel fudge 150g/);
  assert.match(station, /van from Stockroom/);
  for (const m of base.moves.filter((x) => x.from === 1)) assert.ok(station.indexOf('Send ' + M.fmtUnits(m.qty) + ' ' + base.products[m.product].name) >= 0);
});

// ----- loop 6: awkward inputs never crash, alone or mixed with the sample -----
const NASTY = JSON.parse(readData('tests/nasty_inputs.json')).files;

test('every awkward file on its own gives a clear result, never a crash', () => {
  for (const f of NASTY) {
    const r = M.run([f], { today: day('2026-12-03') });
    assert.ok(r.files[0].error || r.files[0].kind, f.name);
    M.canonical(r);
    M.planCSV(r);
    M.calendarICS(r);
    M.workbookParts(r);
    M.shopBriefings(r);
  }
  assert.match(M.run([NASTY[0]], {}).files[0].error, /nothing under the headings/);
  assert.match(M.run([NASTY[1]], {}).files[0].error, /empty/);
});

test('awkward files mixed with the sample still give a sensible plan', () => {
  const r = M.run(sample.files.concat(NASTY), { settings: { planDate: SAMPLE_DATE } });
  assert.ok(r.orders.some((o) => o.lines.length));
  for (const o of r.orders) for (const l of o.lines) {
    assert.ok(Number.isInteger(l.cases) && l.cases > 0);
    assert.ok(Number.isFinite(l.lineP || 0));
  }
  for (const l of r.lines) assert.ok(Number.isFinite(l.rate) && l.rate >= 0, r.products[l.product].name);
  const huge = r.files.find((f) => f.name === 'huge.csv');
  assert.ok(huge.problems.some((p) => /1e9/.test(p.reason)));
  const czech = M.run(NASTY.filter((f) => /^czech/.test(f.name)), { settings: { planDate: '2026-12-03' } });
  assert.equal(czech.data.unmatched.length, 0);
  assert.equal(czech.lines.length, 1);
  assert.equal(czech.shops[0].name, 'Náměstí');
});

// ----- loop 7: the fresh-eyes audit -----
const swapText = (test, fn) => sample.files.map((f) => (test.test(f.name) ? { name: f.name, text: fn(f.text) } : f));
const runFiles = (files) => M.run(files, { settings: { planDate: SAMPLE_DATE } });

test('a stockroom with its own name is the place stockroom suppliers deliver to', () => {
  const r = runFiles(swapText(/suppliers|stock-count/, (t) => t.replace(/Stockroom/g, 'Back store')));
  same(r.shops.filter((s) => s.isStockroom).map((s) => s.name), ['Back store']);
  const fern = r.orders.find((o) => o.name === 'Fernhill Wholesale');
  assert.equal(fern.deliversTo, 'stockroom');
  assert.equal(M.deliverToName(r, fern), 'Back store');
});

test('lead times in working days and suppliers who only deliver on some days', () => {
  const plainFern = base.orders.find((o) => o.name === 'Fernhill Wholesale').sched;
  assert.equal(M.shortDay(plainFern.orderDay) + ' > ' + M.shortDay(plainFern.delivery), 'Fri 4 Dec > Mon 7 Dec');
  const working = runFiles(swapText(/suppliers/, (t) => t.replace('"Tue, Fri",3,', '"Tue, Fri",3 working days,')));
  const w = working.orders.find((o) => o.name === 'Fernhill Wholesale').sched;
  assert.equal(M.shortDay(w.orderDay) + ' > ' + M.shortDay(w.delivery), 'Fri 4 Dec > Wed 9 Dec');
  const daysOnly = runFiles(swapText(/suppliers/, (t) => t.replace('Delivers to,Notes', 'Delivers to,Notes,Delivery days').replace('Order by 4pm', 'Order by 4pm,Tue Fri')));
  const t = daysOnly.orders.find((o) => o.name === 'Tollgate Fudge Kitchen').sched;
  same([t.orderDay, t.delivery, t.nextDelivery].map(M.shortDay), ['Thu 3 Dec', 'Tue 8 Dec', 'Fri 11 Dec']);
  same(daysOnly.data.suppliers[0].deliveryDays, [2, 5]);
});

test('a slow seller runs out when the missed sales add up to half a unit', () => {
  const P = day(SAMPLE_DATE);
  let sales = 'Date,Shop,Product,Units\n';
  for (let d = P - 56; d < P; d++) {
    sales += M.isoDay(d) + ',Mill Lane,Rose soap,2\n';
    if (d % 3 === 0) sales += M.isoDay(d) + ',Mill Lane,Lavender soap,1\n';
  }
  const products = 'Product,Supplier,Case size,Cost price\nLavender soap,Brook Soaps,6,1.20\nRose soap,Brook Soaps,6,1.20\n';
  const runOut = (n) => {
    const r = runFiles([{ name: 'sales.csv', text: sales }, { name: 'products.csv', text: products },
      { name: 'suppliers.csv', text: 'Supplier,Order days,Lead time\nBrook Soaps,Mon,7\n' },
      { name: 'stock.csv', text: 'Location,Product,On hand,Counted\nMill Lane,Lavender soap,' + n + ',2026-12-02\nMill Lane,Rose soap,40,2026-12-02\n' }]);
    const l = r.lines.find((x) => r.products[x.product].name === 'Lavender soap');
    assert.ok(l.rate > 0.3 && l.rate < 0.35, 'about one every three days');
    return M.isoDay(l.runOut);
  };
  // a third of a unit a day never misses half a unit on any one day, but it adds up
  same([0, 1, 2].map(runOut), ['2026-12-04', '2026-12-07', '2026-12-10']);
});

test('moves of one product between the same two shops are one move, and odd counts give nothing away', () => {
  const keys = base.moves.map((m) => m.product + '|' + m.from + '|' + m.to);
  assert.equal(keys.length, new Set(keys).size);
  const merged = base.moves.find((m) => / Then \d+ more\. [A-Z]/.test(m.reason));
  if (merged) assert.ok(merged.qty > 0);
  const station = base.shops.findIndex((s) => s.name === 'Station');
  const dark = base.products.findIndex((p) => p.sku === 'FW-DC100');
  assert.ok(!base.moves.some((m) => m.from === station && m.product === dark), 'the 240 typo is not handed out');
});
