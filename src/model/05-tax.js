// ---------------------------------------------------------------------------
// 05 Tax years: what goes on the return, whether you must report, and an
// estimate of the tax. Losses from earlier years are carried forward in order.
// ---------------------------------------------------------------------------

function personalAllowance(rules, income) {
  var pa = rules.pa;
  if (income > 100000) pa = Math.max(0, pa - Math.floor((income - 100000) / 2));
  return pa;
}

// Tax on the taxable gain. In 2024-25 rates rose on 30 October 2024, so gains
// before (A) and from (B) that day are charged differently; losses, the
// allowance and the basic rate band are set against them in the way that gives
// the lowest tax, as the rules allow.
function cgtDue(rules, A, B, deduction, band) {
  var lowA = rules.lower, highA = rules.higher;
  var lowB = rules.change ? rules.change.lower : rules.lower, highB = rules.change ? rules.change.higher : rules.higher;
  var D = Math.min(A + B, deduction);
  var lo = Math.max(0, D - B), hi = Math.min(D, A);
  var cands = [lo, hi, A - band, A].filter(function (x) { return x >= lo - 1e-9 && x <= hi + 1e-9; });
  var best = null;
  cands.forEach(function (dA) {
    dA = Math.min(hi, Math.max(lo, dA));
    var tA = A - dA, tB = B - (D - dA);
    var rA = Math.min(band, tA), rB = Math.min(band - rA, tB);
    var tax = rA * lowA + (tA - rA) * highA + rB * lowB + (tB - rB) * highB;
    if (!best || tax < best.tax - 1e-9) best = { tax: tax, tA: tA, tB: tB, rA: rA, rB: rB };
  });
  var parts = [];
  if (best.rA > 0) parts.push({ amount: r2(best.rA), rate: lowA, label: rules.change ? 'Before 30 Oct 2024, in your basic rate band' : 'In your basic rate band' });
  if (best.tA - best.rA > 0) parts.push({ amount: r2(best.tA - best.rA), rate: highA, label: rules.change ? 'Before 30 Oct 2024, above the band' : 'Above the basic rate band' });
  if (best.rB > 0) parts.push({ amount: r2(best.rB), rate: lowB, label: 'From 30 Oct 2024, in your basic rate band' });
  if (best.tB - best.rB > 0) parts.push({ amount: r2(best.tB - best.rB), rate: highB, label: 'From 30 Oct 2024, above the band' });
  parts.forEach(function (p) { p.tax = r2(p.amount * p.rate); });
  var total = 0; parts.forEach(function (p) { total += p.tax; });
  return { tax: r2(total), parts: parts };
}

function yearSpan(labels) {
  if (!labels.length) return [];
  var a = +labels[0].slice(0, 4), b = +labels[labels.length - 1].slice(0, 4), out = [];
  for (var y = a; y <= b; y++) out.push(taxYearLabel(y));
  return out;
}

function summariseYears(disposals, ledger, person, extraYears, matchRes) {
  person = person || {};
  var seen = {};
  disposals.forEach(function (d) { seen[d.taxYear] = 1; });
  (extraYears || []).forEach(function (y) { if (y) seen[y] = 1; });
  var labels = yearSpan(Object.keys(seen).sort());
  var bf = Math.max(0, +person.lossesBefore || 0);
  var out = {};
  var income = person.income === '' || person.income === null || person.income === undefined ? null : +person.income;
  labels.forEach(function (Y) {
    var R = rulesFor(Y), rules = R.rules, b = taxYearBounds(Y);
    var list = disposals.filter(function (d) { return d.taxYear === Y; });
    var cats = {};
    var gains = 0, losses = 0, proceeds = 0, costs = 0, A = 0, B = 0, LA = 0, LB = 0, ruleEffect = 0, shortCount = 0, ruleSales = 0;
    var bk = { sales: 0, broker: 0, ours: 0 };
    list.forEach(function (d) {
      var ck = d.cls === 'crypto' ? 'crypto' : 'shares';
      var c = cats[ck] || (cats[ck] = { key: ck, count: 0, proceeds: 0, costs: 0, gains: 0, losses: 0 });
      c.count++; c.proceeds += d.proceeds; c.costs += d.allowable;
      proceeds += d.proceeds; costs += d.allowable;
      var after = rules.change && d.date >= rules.change.from;
      if (d.gain >= 0) { gains += d.gain; c.gains += d.gain; if (after) B += d.gain; else A += d.gain; }
      else { losses -= d.gain; c.losses -= d.gain; if (after) LB -= d.gain; else LA -= d.gain; }
      ruleEffect += d.ruleEffect;
      if (d.broker !== null && d.broker !== undefined) { bk.sales++; bk.broker += d.broker; bk.ours += d.gain; }
      if (d.short > 0) shortCount++;
      if (d.matches.some(function (m) { return m.rule !== 'pool'; })) ruleSales++;
    });
    Object.keys(cats).forEach(function (k) {
      var c = cats[k];
      c.proceeds = r2(c.proceeds); c.costs = r2(c.costs); c.gains = r2(c.gains); c.losses = r2(c.losses);
      c.label = k === 'shares' ? 'Listed shares and securities' : (Y >= '2024-25' ? 'Cryptoassets' : 'Other property, assets and gains (cryptoassets)');
      c.whole = { proceeds: Math.floor(c.proceeds), costs: Math.ceil(c.costs), gains: Math.floor(c.gains), losses: Math.ceil(c.losses) };
    });
    gains = r2(gains); losses = r2(losses); proceeds = r2(proceeds); costs = r2(costs);
    var net = r2(gains - losses), aea = rules.aea;
    var bfUsed = net > aea ? r2(Math.min(bf, net - aea)) : 0;
    var taxable = r2(Math.max(0, net - aea - bfUsed));
    var cf = r2(bf - bfUsed + Math.max(0, -net));
    var aeaUsed = r2(Math.min(aea, Math.max(0, net)));
    var tax = null;
    if (income !== null && !isNaN(income)) {
      var pa = personalAllowance(rules, income);
      var taxableIncome = Math.max(0, income - pa);
      var band = Math.max(0, rules.brb + (+person.bandExtension || 0) - taxableIncome);
      var est = cgtDue(rules, rules.change ? A : gains, rules.change ? B : 0, losses + aea + bfUsed, band);
      tax = { total: est.tax, parts: est.parts, band: r2(band), taxableIncome: r2(taxableIncome), pa: pa };
    }
    // Do you have to report?
    var reasons = [], must = false;
    if (net > aea) {
      must = true;
      reasons.push({ must: true, text: 'Your gains after this year\'s losses, ' + fmtMoney(net, { whole: true }) + ', are over the ' + fmtMoney(aea, { whole: true }) + ' annual exempt amount.' +
        (taxable > 0 ? ' Report them and pay the tax.' : ' Losses from earlier years cover the rest, so there is no tax, but you report to use them.') });
    }
    if (proceeds > rules.proceedsLimit) {
      reasons.push({ must: !must ? 'sa' : true, text: 'You sold ' + fmtMoney(proceeds, { whole: true }) + ' in total, over ' + fmtMoney(rules.proceedsLimit, { whole: true }) + ': if you are registered for Self Assessment, report these disposals even if the gains are small.' });
    }
    if (net < 0) {
      reasons.push({ must: false, text: 'You made a net loss of ' + fmtMoney(-net, { whole: true }) + '. You need not report it now, but claim it by ' + longDate(lossClaimDeadline(Y)) + ' to set it against future gains.' });
    }
    if (!reasons.length) reasons.push({ must: false, text: list.length ? 'Gains are within the ' + fmtMoney(aea, { whole: true }) + ' allowance and proceeds are under ' + fmtMoney(rules.proceedsLimit, { whole: true }) + ', so there is nothing you have to report for these disposals.' : 'No disposals in this year.' });
    var divs = 0; (ledger.dividends || []).forEach(function (t) { if (t.date >= b.start && t.date <= b.end && t.gbpGross) divs += t.gbpGross; });
    var accInc = 0;
    if (matchRes) Object.keys(matchRes.byAsset).forEach(function (k) { matchRes.byAsset[k].ledger.forEach(function (e) { if (e.what === 'income' && e.date >= b.start && e.date <= b.end) accInc += e.cost; }); });
    var incomplete = [];
    if (shortCount) incomplete.push(shortCount + ' sale' + (shortCount > 1 ? 's' : '') + ' sold more than the files show you holding: add the missing purchases or an opening position.');
    // A trade with no rate leaves the pool short, so sales of that holding up to 30 days later are unsure.
    Object.keys(ledger.fxNeeded || {}).forEach(function (ccy) {
      var hits = ledger.fxNeeded[ccy].filter(function (t) { return list.some(function (d) { return d.asset === t.asset && t.date <= addDays(d.date, 30); }) || (t.kind === 'sell' && t.date >= b.start && t.date <= b.end); });
      if (hits.length) incomplete.push(hits.length + ' ' + ccy + ' trade' + (hits.length > 1 ? 's' : '') + ' affecting this year still need' + (hits.length > 1 ? '' : 's') + ' an exchange rate.');
    });
    out[Y] = {
      year: Y, bounds: b, long: longYear(Y), rules: rules, rulesAssumed: R.assumed ? R.note : '', disposals: list.length, ids: list.map(function (d) { return d.n; }),
      proceeds: proceeds, costs: costs, gains: gains, losses: losses, net: net, aea: aea, aeaUsed: aeaUsed, aeaLeft: r2(Math.max(0, aea - Math.max(0, net))),
      bf: r2(bf), bfUsed: bfUsed, taxable: taxable, cf: cf, tax: tax, reasons: reasons, mustReport: must, categories: cats,
      gainsBefore: r2(A), gainsAfter: r2(B), lossesBefore: r2(LA), lossesAfter: r2(LB), ruleEffect: r2(ruleEffect), ruleSales: ruleSales,
      deadline: filingDeadline(Y), lossDeadline: lossClaimDeadline(Y), dividends: r2(divs), divAllowance: rules.divAllowance, accIncome: r2(accInc), incomplete: incomplete,
      brokerCheck: { sales: bk.sales, broker: r2(bk.broker), ours: r2(bk.ours), diff: r2(bk.ours - bk.broker) }
    };
    bf = cf;
  });
  return out;
}
