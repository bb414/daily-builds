// ---------------------------------------------------------------------------
// 06 Planning ahead and checking: what you hold now, how much of this year's
// allowance is left, what selling would do, the purchases that would catch a
// sale under the 30-day rule, and whether your files agree with a statement.
// ---------------------------------------------------------------------------

function median(xs) { var s = xs.slice().sort(function (a, b) { return a - b; }); var n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : 0; }

// Regular purchases (a monthly investment plan, quarterly share-plan releases) that
// will probably happen again, found from the dates of past purchases.
function regularBuys(trades, asset, asOf) {
  var buys = trades.filter(function (t) { return t.asset === asset && t.kind === 'buy' && t.date <= asOf && t.sub !== 'opening'; });
  var out = [];
  [{ sub: 'vest', label: 'share-plan release' }, { sub: 'espp', label: 'ESPP purchase' }, { sub: '', label: 'regular purchase' }].forEach(function (k) {
    var ds = {};
    buys.forEach(function (t) { if ((k.sub && t.sub === k.sub) || (!k.sub && !t.sub)) ds[t.date] = 1; });
    var dates = Object.keys(ds).sort().filter(function (d) { return dayNum(asOf) - dayNum(d) <= 400; });
    if (dates.length < 3) return;
    var recent = dates.slice(-6), gaps = [];
    for (var i = 1; i < recent.length; i++) gaps.push(dayNum(recent[i]) - dayNum(recent[i - 1]));
    var g = median(gaps);
    var every = g >= 26 && g <= 35 ? 'month' : g >= 6 && g <= 8 ? 'week' : g >= 85 && g <= 96 ? 'quarter' : g >= 175 && g <= 190 ? 'half-year' : '';
    if (!every) return;
    var spread = Math.max.apply(null, gaps) - Math.min.apply(null, gaps);
    if (spread > (every === 'week' ? 3 : every === 'month' ? 7 : 20)) return;
    var last = recent[recent.length - 1], next = last, step = Math.round(g);
    if (dayNum(asOf) - dayNum(last) > step * 2.5) return;
    var nexts = [];
    while (nexts.length < 6) { next = addDays(next, step); if (next > asOf) nexts.push(next); if (next > addDays(asOf, 400)) break; }
    out.push({ asset: asset, every: every, label: k.label, last: last, step: step, next: nexts, count: dates.length });
  });
  return out;
}

function holdingsNow(matchRes, ledger) {
  var out = [];
  Object.keys(matchRes.byAsset).forEach(function (k) {
    var r = matchRes.byAsset[k], a = r.asset;
    var lastTrade = null;
    ledger.trades.forEach(function (t) { if (t.asset === k && (t.kind === 'buy' || t.kind === 'sell') && t.gbpGross > 0 && t.qty > 0) lastTrade = t; });
    var f = 1; r.splits.forEach(function (s) { if (lastTrade && s.date > lastTrade.date) f *= s.ratio; });
    out.push({ asset: k, name: a.name, ticker: a.ticker, isin: a.isin, cls: a.cls, qty: r8(r.pool.qty), cost: r.pool.cost, avg: r.pool.qty > EPS ? r.pool.cost / r.pool.qty : 0,
      lastPrice: lastTrade ? lastTrade.gbpGross / lastTrade.qty / f : null, lastDate: lastTrade ? lastTrade.date : '' });
  });
  return out.sort(function (a, b) { return b.cost - a.cost; });
}

// Shares to sell so the gain comes to the target (the allowance left), with a
// rough dealing cost: a fixed fee plus a percentage of the sale.
function sharesForGain(h, price, target, fee, pct) {
  fee = +fee || 0; pct = +pct || 0;
  var perShare = price * (1 - pct) - h.avg;
  if (!(price > 0) || !(h.qty > 0)) return null;
  if (perShare <= 0) return { loss: true, perShare: perShare, qty: h.qty, gain: r2(h.qty * perShare - fee) };
  var q = (target + fee) / perShare;
  var whole = h.cls === 'crypto' ? Math.floor(q * 1e6) / 1e6 : Math.floor(q);
  if (whole > h.qty) whole = h.qty;
  var gain = whole * perShare - (whole > 0 ? fee : 0);
  return { loss: false, perShare: perShare, qty: whole, gain: r2(gain), proceeds: r2(whole * price), all: whole >= h.qty - EPS };
}

// What-if: add planned sales to the ledger and match everything again with the
// real rules. Purchases that look regular (a monthly plan, quarterly releases)
// are added as expected purchases at the planned price, so a sale they would
// catch under the 30-day rule shows the gain it would really have.
function typicalQty(trades, asset, sub) {
  var q = trades.filter(function (t) { return t.asset === asset && t.kind === 'buy' && (t.sub || '') === (sub || ''); }).slice(-3).map(function (t) { return t.qty; });
  return q.length ? median(q) : 0;
}
function plannedTxns(ledger, planned, asOf, withExpected) {
  var extra = [], expected = [];
  (planned || []).forEach(function (p, i) {
    if (!p.asset || !(p.qty > 0) || !(p.price > 0) || !p.date) return;
    var a = ledger.assets[p.asset]; if (!a) return;
    var gross = p.qty * p.price, fee = (+p.fee || 0) + gross * (+p.pct || 0);
    extra.push(newTxn({ kind: 'sell', date: p.date, asset: p.asset, ticker: a.ticker, isin: a.isin, name: a.name, cls: a.cls, qty: +p.qty, gbpGross: r2(gross), gbpFees: r2(fee),
      file: 'Plan', line: i + 1, id: 'plan-' + i, account: 'Planned', planned: true }));
    if (!withExpected) return;
    var end = addDays(p.date, 30);
    regularBuys(ledger.trades, p.asset, asOf).forEach(function (rg) {
      rg.next.forEach(function (d) {
        if (d <= p.date || d > end) return;
        var sub = rg.label === 'share-plan release' ? 'vest' : rg.label === 'ESPP purchase' ? 'espp' : '';
        var q = typicalQty(ledger.trades, p.asset, sub);
        if (!(q > 0)) return;
        var key = p.asset + '|' + d;
        if (expected.some(function (e) { return e.key === key; })) return;
        var t = newTxn({ kind: 'buy', sub: sub, date: d, asset: p.asset, ticker: a.ticker, isin: a.isin, name: a.name, cls: a.cls, qty: q, gbpGross: r2(q * p.price), gbpFees: 0,
          file: 'Expected', line: i + 1, id: 'expected-' + i + '-' + d, account: 'Expected', planned: true });
        t.key = key;
        expected.push(t);
      });
    });
  });
  return extra.concat(expected);
}
function planSales(ledger, planned, person, asOf) {
  var planYear = taxYearOf(asOf);
  function sim(withExpected) {
    var extra = plannedTxns(ledger, planned, asOf, withExpected);
    var l2 = Object.assign({}, ledger, { trades: ledger.trades.concat(extra).sort(txnSort) });
    var m2 = matchAll(l2);
    return { match: m2, years: summariseYears(m2.disposals, ledger, person, [planYear], m2), expected: extra.filter(function (t) { return t.file === 'Expected'; }) };
  }
  var clean = sim(false), real = sim(true);
  var pick = function (m) { return m.disposals.filter(function (d) { return d.txns.some(function (id) { return /^plan-/.test(id); }); }); };
  var results = pick(real.match), ignoring = pick(clean.match);
  results.forEach(function (d) {
    var twin = ignoring.filter(function (x) { return x.txns.join() === d.txns.join(); })[0];
    d.ifPool = twin ? twin.gain : d.gain;
    d.plan = +d.txns.filter(function (id) { return /^plan-/.test(id); })[0].slice(5);
  });
  var warnings = [];
  (planned || []).forEach(function (p, i) {
    if (!p.asset || !p.date) return;
    var end = addDays(p.date, 30), name = (ledger.assets[p.asset] || {}).name || p.asset;
    regularBuys(ledger.trades, p.asset, asOf).forEach(function (rg) {
      var hit = rg.next.filter(function (d) { return d > p.date && d <= end; });
      if (hit.length) warnings.push({ plan: i, asset: p.asset, date: hit[0], kind: 'regular', text: 'Your ' + rg.label + ' of ' + name + ' comes round every ' + rg.every + ' (last on ' + shortDate(rg.last) + '), so the next one, around ' + shortDate(hit[0]) + ', falls inside the 30 days after this sale. The sale would be matched with those new shares instead of the pool. Pause it until ' + shortDate(addDays(p.date, 31)) + ', sell after it, or buy in an ISA instead.' });
    });
    ledger.trades.forEach(function (t) {
      if (t.asset === p.asset && t.kind === 'buy' && t.date > p.date && t.date <= end) warnings.push({ plan: i, asset: p.asset, date: t.date, kind: 'actual', text: 'Your files already have a purchase of ' + name + ' on ' + shortDate(t.date) + ', within 30 days after this sale; the sale is matched with it first.' });
    });
    if (p.date < asOf) warnings.push({ plan: i, asset: p.asset, date: p.date, kind: 'past', text: 'This date is in the past.' });
  });
  return { year: real.years[planYear], years: real.years, yearIgnoring: clean.years[planYear], results: results, warnings: warnings, planYear: planYear, expected: real.expected };
}

// Compare a broker's holdings statement with what the files add up to in that
// account on the statement date. Splits are recorded once per holding, so they
// are applied to this account's running totals too.
function reconcile(reads, ledger) {
  var out = [];
  reads.forEach(function (r) {
    if (r.kind !== 'holdings' || !r.holdings) return;
    var acct = r.matchAccount || '';
    var pool = ledger.all.concat(ledger.taxFree).filter(function (t) { return t.asset && t.kind !== 'dividend'; });
    var asOf = r.statementDate || '';
    if (!asOf) pool.forEach(function (t) { if ((!acct || t.account === acct) && t.date > asOf) asOf = t.date; });
    var qty = {};
    pool.filter(function (t) { return t.date <= asOf && (t.kind === 'split' || !acct || t.account === acct); }).sort(txnSort).forEach(function (t) {
      if (t.kind === 'split') { if (qty[t.asset] !== undefined) qty[t.asset] *= t.ratio; return; }
      var s = t.kind === 'buy' || t.kind === 'transfer-in' ? 1 : t.kind === 'sell' || t.kind === 'transfer-out' ? -1 : 0;
      if (s) qty[t.asset] = (qty[t.asset] || 0) + s * t.qty;
    });
    var rows = [], matched = {};
    r.holdings.forEach(function (h) {
      var key = '';
      Object.keys(ledger.assets).some(function (k) {
        var a = ledger.assets[k];
        if ((h.isin && a.isin === h.isin) || (h.ticker && (a.ticker === h.ticker || k === 'T:' + h.ticker || k === 'C:' + h.ticker)) || (!h.ticker && !h.isin && h.name && nameSimilarity(h.name, a.name) >= 0.75)) { key = k; return true; }
        return false;
      });
      var mine = key ? r8(qty[key] || 0) : 0;
      if (key) matched[key] = 1;
      var diff = r8(h.qty - mine);
      rows.push({ asset: key, name: key ? ledger.assets[key].name : (h.name || h.ticker || h.isin), statement: h.qty, files: mine, diff: diff, ok: Math.abs(diff) < 1e-6,
        text: Math.abs(diff) < 1e-6 ? 'Agrees' : (diff > 0 ? 'The statement shows ' + fmtQty(diff) + ' more than your files: a purchase or transfer in is missing.' : 'Your files show ' + fmtQty(-diff) + ' more than the statement: a sale or transfer out is missing.') });
    });
    Object.keys(qty).forEach(function (k) {
      if (!matched[k] && Math.abs(qty[k]) > 1e-6) rows.push({ asset: k, name: ledger.assets[k] ? ledger.assets[k].name : k, statement: 0, files: r8(qty[k]), diff: r8(-qty[k]), ok: false,
        text: 'Your files show ' + fmtQty(qty[k]) + ' but the statement does not list it.' });
    });
    out.push({ file: r.name, account: acct || 'all accounts', asOf: asOf, rows: rows, ok: rows.every(function (x) { return x.ok; }) });
  });
  return out;
}
