// ---------------------------------------------------------------------------
// 04 Matching: the share identification rules (TCGA 1992 s105, s106A).
// Each sale is matched, in this order, with
//   1. shares of the same holding bought the same day,
//   2. shares bought in the 30 days after the sale, earliest first,
//   3. the Section 104 pool: everything else bought before, at its average cost.
// Shares bought on one day count as one purchase, and sales on one day as one sale.
// Quantities are worked in units after any later split, then shown in the units
// of the day.
// ---------------------------------------------------------------------------

var RULE_LABEL = { 'same-day': 'Same day', '30-day': 'Next 30 days', pool: 'Section 104 pool' };

function matchAsset(asset, txns) {
  var splits = txns.filter(function (t) { return t.kind === 'split'; }).map(function (t) { return { date: t.date, ratio: t.ratio, txn: t }; });
  var incomes = txns.filter(function (t) { return t.kind === 'income'; });
  function factorAfter(date) {
    var f = 1; splits.forEach(function (s) { if (s.date > date) f *= s.ratio; }); return f;
  }
  var days = {}, dates = [];
  txns.forEach(function (t) {
    if (t.kind !== 'buy' && t.kind !== 'sell') return;
    var d = days[t.date];
    if (!d) { d = days[t.date] = { date: t.date, acq: null, dis: null }; dates.push(t.date); }
    var f = factorAfter(t.date);
    if (t.kind === 'buy') {
      var a = d.acq || (d.acq = { date: t.date, qty: 0, cost: 0, txns: [], subs: {} });
      a.qty += t.qty * f; a.cost += t.gbpGross + t.gbpFees; a.txns.push(t);
      if (t.sub) a.subs[t.sub] = 1;
    } else {
      var s = d.dis || (d.dis = { date: t.date, qty: 0, gross: 0, fees: 0, txns: [] });
      s.qty += t.qty * f; s.gross += t.gbpGross; s.fees += t.gbpFees; s.txns.push(t);
    }
  });
  dates.sort();
  var acqs = [], diss = [];
  dates.forEach(function (d) {
    if (days[d].acq) { var a = days[d].acq; a.rem = a.qty; a.remCost = a.cost; a.used = []; acqs.push(a); }
    if (days[d].dis) { var s = days[d].dis; s.rem = s.qty; s.matches = []; diss.push(s); }
  });
  function take(a, m) {
    var c = a.rem - m <= EPS * Math.max(1, a.qty) ? a.remCost : a.remCost * m / a.rem;
    a.rem -= m; a.remCost -= c;
    if (a.rem < EPS * Math.max(1, a.qty)) { a.rem = 0; a.remCost = 0; }
    return c;
  }
  // 1. Same day.
  diss.forEach(function (s) {
    var a = days[s.date].acq;
    if (!a || a.rem <= 0) return;
    var m = Math.min(a.rem, s.rem), c = take(a, m);
    s.rem -= m; if (s.rem < EPS * Math.max(1, s.qty)) s.rem = 0;
    s.matches.push({ rule: 'same-day', date: a.date, qty: m, cost: c });
    a.used.push({ rule: 'same-day', date: s.date, qty: m });
  });
  // 2. The next 30 days, earliest purchase first, earlier sales first.
  var first = 0;
  diss.forEach(function (s) {
    while (first < acqs.length && acqs[first].date <= s.date) first++;
    if (s.rem <= 0) return;
    var last = addDays(s.date, 30);
    for (var i = first; i < acqs.length && s.rem > 0 && acqs[i].date <= last; i++) {
      var a = acqs[i];
      if (a.rem <= 0) continue;
      var m = Math.min(a.rem, s.rem), c = take(a, m);
      s.rem -= m; if (s.rem < EPS * Math.max(1, s.qty)) s.rem = 0;
      s.matches.push({ rule: '30-day', date: a.date, qty: m, cost: c });
      a.used.push({ rule: '30-day', date: s.date, qty: m });
    }
  });
  // 3. Walk through time with the Section 104 pool.
  var pool = { qty: 0, cost: 0 }, ledger = [], events = [];
  acqs.forEach(function (a) { events.push({ date: a.date, k: 1, a: a }); });
  diss.forEach(function (s) { events.push({ date: s.date, k: 2, s: s }); });
  splits.forEach(function (sp) { events.push({ date: sp.date, k: 0, sp: sp }); });
  incomes.forEach(function (t) { events.push({ date: t.date, k: 0.5, inc: t }); });
  events.sort(function (x, y) { return x.date < y.date ? -1 : x.date > y.date ? 1 : x.k - y.k; });
  events.forEach(function (e) {
    var f = factorAfter(e.date);
    if (e.k === 0) {
      var ex = e.sp.txn.sub === 'exchange';
      ledger.push({ date: e.date, what: ex ? 'exchange' : 'split', ratio: e.sp.ratio, qty: 0, cost: 0, poolQty: pool.qty / f, poolCost: pool.cost,
        note: ex ? e.sp.txn.note + '. The pool keeps its cost and now holds ' + fmtQty(pool.qty / f) + '.' : 'Split: every share became ' + fmtQty(e.sp.ratio) + '. The pool keeps its cost and now holds ' + fmtQty(pool.qty / f) + ' shares.' });
      return;
    }
    if (e.k === 0.5) {
      // Units held on the ex-dividend date are the pool before that day's purchases.
      var units = pool.qty / f, amt = e.inc.amount !== null && e.inc.amount !== undefined ? e.inc.amount : r2(units * e.inc.perUnit);
      if (!(units > EPS)) amt = 0;
      pool.cost += amt;
      ledger.push({ date: e.date, what: 'income', qty: 0, cost: amt, poolQty: units, poolCost: pool.cost, txns: [e.inc.id],
        note: units > EPS ? (e.inc.perUnit ? fmtMoney(amt) + ' of accumulation income (' + (Math.round(e.inc.perUnit * 1e6) / 1e4) + 'p a unit on ' + fmtQty(units) + ' units) added to the cost.' : fmtMoney(amt) + ' of accumulation income added to the cost.') : 'No units in the pool on this date, so nothing is added.' });
      return;
    }
    if (e.k === 1) {
      var a = e.a;
      var usedQty = a.qty - a.rem;
      if (a.rem > 0) { pool.qty += a.rem; pool.cost += a.remCost; }
      ledger.push({ date: a.date, what: a.subs.opening ? 'opening' : (a.subs.vest ? 'vest' : a.subs.espp ? 'espp' : a.subs.reward ? 'reward' : a.subs.convert ? 'convert' : 'buy'),
        qty: a.rem / f, boughtQty: a.qty / f, cost: a.remCost, boughtCost: a.cost, poolQty: pool.qty / f, poolCost: pool.cost, used: a.used.map(function (u) { return { rule: u.rule, date: u.date, qty: u.qty / f }; }),
        txns: a.txns.map(function (t) { return t.id; }) });
      return;
    }
    var s = e.s;
    if (s.rem > 0) {
      var have = pool.qty, m = Math.min(have, s.rem), c = 0;
      if (have > 0 && m > 0) {
        c = (have - m) <= EPS * Math.max(1, have) ? pool.cost : pool.cost * m / have;
        s.matches.push({ rule: 'pool', date: '', qty: m, cost: c, avg: pool.cost / have * f });
        pool.qty -= m; pool.cost -= c;
        if (pool.qty < EPS * Math.max(1, have)) { pool.qty = 0; pool.cost = 0; }
      }
      s.short = s.rem - m > EPS * Math.max(1, s.qty) ? s.rem - m : 0;
      s.rem = 0;
    }
    var poolTaken = s.matches.filter(function (x) { return x.rule === 'pool'; });
    ledger.push({ date: s.date, what: 'sell', qty: -(poolTaken.length ? poolTaken[0].qty : 0) / f, soldQty: s.qty / f, cost: -(poolTaken.length ? poolTaken[0].cost : 0), poolQty: pool.qty / f, poolCost: pool.cost,
      short: s.short ? s.short / f : 0, matches: s.matches.map(function (x) { return { rule: x.rule, date: x.date, qty: x.qty / f }; }), txns: s.txns.map(function (t) { return t.id; }) });
  });

  // The same sales matched to the pool only, to show what the rules changed.
  var p2 = { qty: 0, cost: 0 }, poolOnly = {};
  events.forEach(function (e) {
    if (e.k === 0.5 && p2.qty > EPS) { var f2 = factorAfter(e.date); p2.cost += e.inc.amount !== null && e.inc.amount !== undefined ? e.inc.amount : r2(p2.qty / f2 * e.inc.perUnit); }
    if (e.k === 1) { p2.qty += e.a.qty; p2.cost += e.a.cost; }
    if (e.k === 2) {
      var s = e.s, m = Math.min(p2.qty, s.qty), c = p2.qty > 0 ? p2.cost * m / p2.qty : 0;
      p2.qty -= m; p2.cost -= c;
      poolOnly[s.date] = { cost: c, matched: m };
    }
  });

  // What was known about the holding by each sale's date, gathered in one pass (sales are in date order).
  var seen = { held: {}, nHeld: 0, foreign: false, fees: false, income: false }, ptr = 0;
  var ordered = txns.slice().sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
  function upTo(date) {
    while (ptr < ordered.length && ordered[ptr].date <= date) {
      var t = ordered[ptr++];
      if (t.kind === 'buy' && !seen.held[t.account]) { seen.held[t.account] = 1; seen.nHeld++; }
      if ((t.kind === 'buy' || t.kind === 'sell') && t.ccy && t.ccy !== 'GBP') seen.foreign = true;
      if (t.kind === 'buy' && t.gbpFees > 0) seen.fees = true;
      if (t.kind === 'income') seen.income = true;
    }
  }
  var disposals = diss.map(function (s) {
    upTo(s.date);
    var f = factorAfter(s.date);
    // The sale's cost is the sum of its matches as shown, so the printed working adds up to the penny.
    var cost = 0; s.matches.forEach(function (m) { cost += r2(m.cost); });
    var short = s.short || 0;
    var frac = s.qty > 0 ? (s.qty - short) / s.qty : 1;
    var proceeds = r2(s.gross * frac), fees = r2(s.fees * frac);
    var allowable = r2(cost + fees);
    var gain = r2(proceeds - allowable);
    var po = poolOnly[s.date];
    var poolOnlyGain = po ? r2(proceeds - fees - po.cost) : null;
    var accounts = {}; s.txns.forEach(function (t) { accounts[t.account] = 1; });
    // The broker's own figure, when every trade in this sale has one.
    var broker = s.txns.every(function (t) { return t.brokerGbp !== null && t.brokerGbp !== undefined; }) ? r2(s.txns.reduce(function (a, t) { return a + t.brokerGbp; }, 0)) : null;
    var flags = { accounts: seen.nHeld, foreign: seen.foreign, fees: s.fees > 0 || seen.fees, income: seen.income, short: s.short > 0,
      matched: s.matches.some(function (m) { return m.rule !== 'pool'; }) };
    return {
      asset: asset.key, assetName: asset.name, ticker: asset.ticker, cls: asset.cls, date: s.date, taxYear: taxYearOf(s.date),
      qty: s.qty / f, proceeds: proceeds, fees: fees, acqCost: r2(cost), allowable: allowable, gain: gain,
      matches: s.matches.map(function (m) { return { rule: m.rule, date: m.date, qty: m.qty / f, cost: r2(m.cost), avg: m.avg !== undefined ? m.avg : null,
        perShare: m.qty > 0 ? m.cost / (m.qty / f) : 0 }; }),
      short: short / f, shortProceeds: r2(s.gross - proceeds), txns: s.txns.map(function (t) { return t.id; }), accounts: Object.keys(accounts),
      poolOnlyGain: poolOnlyGain, ruleEffect: poolOnlyGain === null ? 0 : r2(gain - poolOnlyGain),
      broker: broker, brokerWhy: broker === null ? null : brokerWhy(gain, poolOnlyGain, broker, flags),
      grossTotal: r2(s.gross)
    };
  });
  var lastF = factorAfter('9999-12-31');
  return { asset: asset, disposals: disposals, ledger: ledger, pool: { qty: pool.qty / lastF, cost: r2(pool.cost) }, splits: splits.map(function (s) { return { date: s.date, ratio: s.ratio }; }) };
}

// Why the broker's figure differs: the matching rules, then pooling, costs and exchange rates.
function brokerWhy(gain, poolOnly, broker, f) {
  var diff = r2(gain - broker), out = { diff: diff, rules: 0, rest: 0, reasons: [] };
  if (Math.abs(diff) < 0.5) { out.reasons.push('The same as your broker\'s figure, give or take rounding.'); return out; }
  out.rules = poolOnly === null ? 0 : r2(gain - poolOnly);
  if (Math.abs(out.rules) < 0.5) out.rules = 0;
  out.rest = r2(diff - out.rules);
  if (Math.abs(out.rules) >= 0.5) out.reasons.push(f.matched ? 'The same-day and 30-day rules move ' + fmtMoney(Math.abs(out.rules)) + (out.rules < 0 ? ' off' : ' onto') + ' this sale: a broker matches every sale with its average cost.'
    : 'An earlier sale of this holding was matched under the same-day or 30-day rules, which left a different pool behind: that moves ' + fmtMoney(Math.abs(out.rules)) + (out.rules < 0 ? ' off' : ' onto') + ' this sale.');
  if (Math.abs(out.rest) >= 0.5) {
    var why = [];
    if (f.accounts > 1) why.push('one pool across ' + f.accounts + ' accounts, where your broker sees only its own');
    if (f.foreign) why.push('each purchase turned into pounds at its own day\'s rate, where a broker often uses one rate');
    if (f.fees) why.push('dealing costs and stamp duty counted as allowable costs');
    if (f.income) why.push('accumulation fund income added to the cost');
    if (f.short) why.push('shares your files do not show you buying');
    out.reasons.push(fmtMoney(Math.abs(out.rest)) + ' comes from ' + (why.length ? why.join('; ') : 'the cost your broker used, which these files do not explain') + '.');
  }
  return out;
}

function matchAll(ledgerResult) {
  var byAsset = {};
  ledgerResult.trades.forEach(function (t) { (byAsset[t.asset] = byAsset[t.asset] || []).push(t); });
  var out = {}, disposals = [];
  Object.keys(byAsset).sort().forEach(function (k) {
    var a = ledgerResult.assets[k];
    if (!a) return;
    var r = matchAsset(a, byAsset[k].sort(txnSort));
    out[k] = r;
    disposals = disposals.concat(r.disposals);
  });
  disposals.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : (a.assetName < b.assetName ? -1 : 1); });
  disposals.forEach(function (d, i) { d.n = i + 1; });
  return { byAsset: out, disposals: disposals };
}

// One plain-English sentence per match, for the computation and the screen.
function explainMatch(d, m) {
  var q = fmtQty(m.qty);
  if (m.rule === 'same-day') return q + ' matched with shares bought the same day, costing ' + fmtMoney(m.cost) + '.';
  if (m.rule === '30-day') return q + ' matched with shares bought ' + (dayNum(m.date) - dayNum(d.date)) + ' day' + (dayNum(m.date) - dayNum(d.date) === 1 ? '' : 's') + ' later, on ' + shortDate(m.date) + ', costing ' + fmtMoney(m.cost) + ' (the 30-day rule).';
  return q + ' taken from the Section 104 pool at its average cost of ' + fmtMoney(m.perShare) + (d.cls === 'crypto' ? ' each' : ' a share') + ': ' + fmtMoney(m.cost) + '.';
}
