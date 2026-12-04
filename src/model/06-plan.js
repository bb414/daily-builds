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
        if (d < p.date || d > end) return;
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
function planSales(ledger, planned, person, asOf, base) {
  var planYear = taxYearOf(asOf);
  // Only the holdings with a planned sale are matched again; the rest come from the main result.
  function sim(withExpected) {
    var extra = plannedTxns(ledger, planned, asOf, withExpected);
    var touched = {}; extra.forEach(function (t) { touched[t.asset] = 1; });
    var m2;
    if (base && !Object.keys(touched).length) m2 = base;
    else {
      var l2 = Object.assign({}, ledger, { trades: ledger.trades.filter(function (t) { return !base || touched[t.asset]; }).concat(extra).sort(txnSort) });
      var part = matchAll(l2);
      if (base) {
        var byAsset = {}; Object.keys(base.byAsset).forEach(function (k) { byAsset[k] = touched[k] ? part.byAsset[k] : base.byAsset[k]; });
        Object.keys(part.byAsset).forEach(function (k) { byAsset[k] = part.byAsset[k]; });
        var ds = [];
        Object.keys(byAsset).sort().forEach(function (k) { ds = ds.concat(byAsset[k].disposals); });
        ds.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : (a.assetName < b.assetName ? -1 : 1); });
        // Copies, numbered as a full match would number them, so the main result is untouched.
        ds = ds.map(function (d, i) { var c = Object.assign({}, d); c.n = i + 1; return c; });
        m2 = { byAsset: byAsset, disposals: ds };
      } else m2 = part;
    }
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
      var hit = rg.next.filter(function (d) { return d >= p.date && d <= end; });
      if (!hit.length) return;
      var head = 'Your ' + rg.label + ' of ' + name + ' comes round every ' + rg.every + ' (last on ' + shortDate(rg.last) + '), so the next one, around ' + shortDate(hit[0]) + ', falls ' + (hit[0] === p.date ? 'on the day of this sale' : 'inside the 30 days after this sale') + '. The sale would be matched with those new shares instead of the pool. ';
      var plan = rg.label === 'regular purchase' ? 'Pause it until ' + shortDate(addDays(p.date, 31)) + ', or make it in an ISA instead.'
        : 'You cannot move a ' + rg.label + ', so sell after it, from ' + shortDate(addDays(hit[0], 1)) + ': shares received before a sale go into the pool, while shares received the same day or in the 30 days after are matched with it.';
      warnings.push({ plan: i, asset: p.asset, date: hit[0], kind: 'regular', text: head + plan });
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

// What each account's files cover: the first and last trade in each file. Trades
// are all a file can tell us, so the dates are the trades, not the export's own range.
function coverage(reads) {
  var acc = {};
  reads.forEach(function (r) {
    if (r.kind !== 'trades' || !r.account || r.account.taxFree || !r.txns.length) return;
    var ds = r.txns.filter(function (t) { return t.kind === 'buy' || t.kind === 'sell'; }).map(function (t) { return t.date; }).sort();
    if (!ds.length) return;
    var from = r.span && r.span.from < ds[0] ? r.span.from : ds[0], to = r.span && r.span.to > ds[ds.length - 1] ? r.span.to : ds[ds.length - 1];
    (acc[r.account.label] = acc[r.account.label] || []).push({ file: r.name, from: from, to: to, n: ds.length });
  });
  return Object.keys(acc).sort().map(function (k) {
    var files = acc[k].sort(function (a, b) { return a.from < b.from ? -1 : a.from > b.from ? 1 : 0; });
    var gaps = [];
    for (var i = 1; i < files.length; i++) {
      var prevEnd = files.slice(0, i).reduce(function (m, f) { return f.to > m ? f.to : m; }, '');
      if (dayNum(files[i].from) - dayNum(prevEnd) > 31) gaps.push({ from: prevEnd, to: files[i].from, after: files[i - 1].file, before: files[i].file });
    }
    return { account: k, files: files, from: files[0].from, to: files.reduce(function (m, f) { return f.to > m ? f.to : m; }, ''), gaps: gaps };
  });
}

// Before you copy the figures: the checks that catch the usual mistakes, for one tax year.
function readiness(res, year) {
  var y = res.years[year], items = [];
  if (!y) return { items: items, ok: 0, total: 0 };
  var b = taxYearBounds(year);
  function item(level, title, text, go) { items.push({ level: level, title: title, text: text, go: go || '' }); }
  var bad = res.reads.filter(function (r) { return r.error; });
  item(bad.length ? 'block' : 'ok', bad.length ? plural0(bad.length, 'file') + ' could not be read' : 'Every file was read',
    bad.length ? bad.map(function (r) { return r.name + ': ' + r.error; }).join(' ') : res.reads.length + ' files, ' + res.counts.trades + ' trades.', 'statements');
  var skipped = res.counts.skipped;
  item(skipped ? 'warn' : 'ok', skipped ? plural0(skipped, 'row') + ' could not be read' : 'No rows left out', skipped ? 'Check they are not trades: open each file in Statements to see the line numbers and reasons.' : 'Every row in every file was a trade, a cash line or a heading.', 'statements');
  var fx = Object.keys(res.ledger.fxNeeded || {});
  item(fx.length ? 'block' : 'ok', fx.length ? 'Exchange rates missing for ' + fx.join(', ') : 'Every amount is in pounds', fx.length ? 'Add a Bank of England rates download covering the dates of those trades.' : 'Foreign trades were converted at the rate on the day of each trade.', 'statements');
  var shorts = res.match.disposals.filter(function (d) { return d.short > 0 && d.taxYear === year; });
  item(shorts.length ? 'block' : 'ok', shorts.length ? plural0(shorts.length, 'sale') + ' sold more than the files hold' : 'Every sale is covered by purchases',
    shorts.length ? shorts.map(function (d) { return d.assetName + ' on ' + shortDate(d.date); }).join('; ') + '. Add the earlier export or an opening position.' : 'No sale relies on shares the files do not show you buying.', 'statements');
  // The 30 days after each sale must be in the files, or a purchase that would catch it is missing.
  var cov = coverage(res.reads), late = [];
  res.match.disposals.filter(function (d) { return d.taxYear === year; }).forEach(function (d) {
    var need = addDays(d.date, 30);
    if (need > res.asOf) need = res.asOf;
    // Only where an export stops inside the 30 days, and the holding was not sold out.
    var after = (res.match.byAsset[d.asset] || { ledger: [] }).ledger.filter(function (e) { return e.date === d.date && e.what === 'sell'; })[0];
    if (after && after.poolQty <= EPS) return;
    (res.ledger.assets[d.asset] || { accounts: [] }).accounts.forEach(function (a) {
      var c = cov.filter(function (x) { return x.account === a; })[0];
      if (c && c.to >= d.date && c.to < need) late.push(d.assetName + ' sold ' + shortDate(d.date) + ': the ' + a + ' files end ' + shortDate(c.to));
    });
  });
  item(late.length ? 'warn' : 'ok', late.length ? 'The 30 days after ' + plural0(late.length, 'sale') + ' are not fully in your files' : 'The 30 days after every sale are covered',
    late.length ? late.slice(0, 4).join('; ') + '. If you bought more of the same in those days, that purchase changes the gain: export up to at least 30 days after your last sale.' : 'Each account\'s files run past the 30 days after its sales, so no purchase that would be matched is missing.', 'statements');
  var gaps = [];
  cov.forEach(function (c) { c.gaps.forEach(function (g) { gaps.push(c.account + ': nothing between ' + shortDate(g.from) + ' and ' + shortDate(g.to)); }); });
  item(gaps.length ? 'warn' : 'ok', gaps.length ? plural0(gaps.length, 'gap') + ' between exports of one account' : 'No gaps between exports',
    gaps.length ? gaps.join('; ') + '. If you traded then, add that export.' : 'Where an account has several files, they meet or overlap.', 'statements');
  var rec = res.reconcile;
  if (rec.length) item(rec.every(function (r) { return r.ok; }) ? 'ok' : 'warn', rec.every(function (r) { return r.ok; }) ? 'Holdings statements agree' : 'A holdings statement disagrees',
    rec.map(function (r) { return r.file + ': ' + (r.ok ? 'agrees' : r.rows.filter(function (x) { return !x.ok; }).length + ' holdings differ'); }).join('; ') + '.', 'statements');
  else item('warn', 'No holdings statement to check against', 'Add a positions or holdings download from each broker: if what it says you hold matches your files, no trade is missing.', 'statements');
  var accFunds = Object.keys(res.ledger.assets).filter(function (k) { var a = res.ledger.assets[k]; return a.taxable && /\bacc(umulation)?\b/i.test(a.name); });
  var withIncome = {}; res.ledger.trades.forEach(function (t) { if (t.kind === 'income') withIncome[t.asset] = 1; });
  var noInc = accFunds.filter(function (k) { return !withIncome[k]; });
  if (accFunds.length) item(noInc.length ? 'warn' : 'ok', noInc.length ? 'Accumulation income not added for ' + noInc.map(function (k) { return res.ledger.assets[k].name; }).join(', ') : 'Accumulation fund income is added to cost',
    noInc.length ? 'Without it the gain is too high, so you pay tax twice on that income. Add the fund\'s distribution history (from its factsheet or annual report).' : 'Income kept in your accumulation funds is in the pool cost.', 'statements');
  var trs = res.ledger.transfers.filter(function (t) { return t.kind === 'transfer-in' && t.date <= b.end; });
  if (trs.length) item('warn', plural0(trs.length, 'transfer') + ' in with no cost', 'Shares or coins received from elsewhere: if they came from an account you have not loaded, add that export or an opening position so their cost is counted.', 'statements');
  var free = res.reads.filter(function (r) { return r.account && r.account.taxFree; });
  if (free.length) item('ok', plural0(free.length, 'tax-free account') + ' left out', free.map(function (r) { return r.name + ' (' + r.account.type + ', from ' + r.account.source + ')'; }).join('; ') + '. If one is really a general account, change it in Statements.', 'statements');
  var hasIncome = y.tax !== null;
  if (hasIncome || y.taxable <= 0) item('ok', hasIncome ? 'Income given for the tax estimate' : 'No income needed', hasIncome ? 'The estimate uses your basic rate band for ' + year + '.' : 'There is no taxable gain, so there is no tax to estimate.', 'year');
  else item('warn', 'No income given yet', 'Give your income for the year so the gain is split between the ' + Math.round(y.rules.lower * 100) + '% and ' + Math.round(y.rules.higher * 100) + '% rates.', 'year');
  var bc = y.brokerCheck;
  if (bc && bc.sales && Math.abs(bc.diff) >= 1) item('ok', 'Not your broker\'s figures', 'Your broker\'s own results for ' + plural0(bc.sales, 'sale') + ' add up to ' + fmtMoney(bc.broker) + '; the rules give ' + fmtMoney(bc.ours) + '. Use these figures, not the broker\'s.', 'year');
  var ok = items.filter(function (x) { return x.level === 'ok'; }).length;
  return { items: items, ok: ok, total: items.length, blocks: items.filter(function (x) { return x.level === 'block'; }).length, warns: items.filter(function (x) { return x.level === 'warn'; }).length, coverage: cov };
}
function plural0(n, w) { return n + ' ' + w + (n === 1 ? '' : 's'); }
