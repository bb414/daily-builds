// ---------------------------------------------------------------------------
// 09 Run everything: files in, the whole working out.
// ---------------------------------------------------------------------------

function todayIso() { var d = new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }

function guessStatementAccount(r, reads) {
  var accts = {};
  reads.forEach(function (x) { if (x.kind === 'trades' && x.account && !x.error) (accts[x.account.label] = accts[x.account.label] || []).push(x.name); });
  var labels = Object.keys(accts);
  var tok = function (s) { return s.toLowerCase().replace(/\.[a-z]+$/, '').split(/[^a-z]+/).filter(function (w) { return w.length > 2 && !/^(csv|export|statement|positions|holdings|history|transactions)$/.test(w); }); };
  var mine = tok(r.name), best = '', bestN = 0;
  labels.forEach(function (l) {
    var n = 0; accts[l].forEach(function (f) { var t = tok(f); mine.forEach(function (w) { if (t.indexOf(w) >= 0) n++; }); });
    if (n > bestN) { bestN = n; best = l; }
  });
  if (best) return best;
  var taxable = labels.filter(function (l) { return reads.some(function (x) { return x.account && x.account.label === l && !x.account.taxFree; }); });
  return taxable.length === 1 ? taxable[0] : '';
}

function run(project, opts) {
  project = project || {};
  opts = opts || {};
  var asOf = opts.asOf || project.asOf || todayIso();
  var files = project.files || [];
  var reads = files.map(function (f) {
    var o = (project.settings && project.settings.files && project.settings.files[f.name]) || {};
    var r = readFile(f.name, f.text, o);
    r.opts = o;
    return r;
  });
  var ledger = buildLedger(reads, project);
  reads.forEach(function (r) {
    if (r.kind !== 'holdings') return;
    var ov = (project.accounts || {})[r.name];
    r.matchAccount = ov && ov.matches !== undefined ? ov.matches : guessStatementAccount(r, reads);
  });
  var match = matchAll(ledger);
  // Prices from a price list, by holding, for planning.
  var priceList = {};
  reads.forEach(function (r) {
    if (r.kind !== 'prices' || !r.prices) return;
    r.prices.forEach(function (pr) {
      Object.keys(ledger.assets).some(function (k) {
        var a = ledger.assets[k];
        if ((pr.isin && a.isin === pr.isin) || (pr.ticker && (a.ticker === pr.ticker || k === 'C:' + pr.ticker)) || (!pr.ticker && !pr.isin && pr.name && nameSimilarity(pr.name, a.name) >= 0.75)) { priceList[k] = { price: pr.price, file: r.name }; return true; }
        return false;
      });
    });
  });
  var planYear = taxYearOf(asOf);
  var lastDone = taxYearLabel(taxYearStart(asOf) - 1);
  // Years with fund income but no sales are summarised too, so the income shows somewhere.
  var incomeYears = ledger.trades.filter(function (t) { return t.kind === 'income'; }).map(function (t) { return taxYearOf(t.date); });
  var years = summariseYears(match.disposals, ledger, project.person, [planYear].concat(incomeYears), match);
  var holdings = holdingsNow(match, ledger);
  var recon = reconcile(reads, ledger);
  var regular = [];
  Object.keys(ledger.assets).forEach(function (k) { regular = regular.concat(regularBuys(ledger.trades, k, asOf)); });
  var planInput = (project.plan && project.plan.sales) || [];
  var plan = planSales(ledger, planInput, project.person, asOf, match);
  var yearList = Object.keys(years).sort();
  var focus = years[lastDone] && years[lastDone].disposals ? lastDone : (yearList.filter(function (y) { return years[y].disposals; }).pop() || planYear);
  var problems = ledger.problems.slice();
  reads.forEach(function (r) {
    if (r.error) problems.unshift({ level: 'block', where: r.name, text: r.error });
    if (r.skipped.length) problems.push({ level: 'warn', where: r.name, text: r.skipped.length + ' row' + (r.skipped.length > 1 ? 's' : '') + ' in ' + r.name + ' could not be read.', file: r.name });
  });
  match.disposals.forEach(function (d) {
    if (d.short) problems.push({ level: 'block', where: 'match', asset: d.asset, text: d.assetName + ': the sale on ' + shortDate(d.date) + ' sold ' + fmtQty(d.short) + ' more than your files show you holding. Add the missing export or an opening position under Corrections.' });
  });
  var counts = { files: reads.length, trades: ledger.trades.filter(function (t) { return t.kind === 'buy' || t.kind === 'sell'; }).length, taxFree: ledger.taxFree.length,
    disposals: match.disposals.length, assets: Object.keys(match.byAsset).length, duplicates: ledger.duplicates.length,
    skipped: reads.reduce(function (s, r) { return s + r.skipped.length; }, 0), blocks: problems.filter(function (p) { return p.level === 'block'; }).length };
  return { version: VERSION, asOf: asOf, reads: reads, ledger: ledger, match: match, years: years, yearList: yearList, focusYear: focus, planYear: planYear, lastDone: lastDone,
    holdings: holdings, reconcile: recon, regular: regular, plan: plan, planInput: planInput, problems: problems, counts: counts, priceList: priceList };
}

// The one-sentence result under the headline, as HTML (only figures and fixed words go in it).
function headline(res, sample) {
  var Y = res.focusYear, y = res.years[Y];
  if (!y || !y.disposals) return 'Load your broker exports and every sale is matched the way HMRC matches them, ready for your Self Assessment return.';
  var who = sample ? 'For the sample investor\'s ' + Y + ' tax year' : 'For your ' + Y + ' tax year';
  var one = y.disposals === 1;
  var n = y.disposals + ' sale' + (one ? '' : 's');
  var v = function (pl, sg) { return one ? sg : pl; };
  var due = '<span class="due">due by ' + longDate(y.deadline) + '</span>';
  if (y.incomplete.length) return who + ', ' + n + ' ' + v('are', 'is') + ' matched so far, but ' + y.incomplete.length + ' thing' + (y.incomplete.length > 1 ? 's need' : ' needs') + ' fixing before the figures are final.';
  if (y.taxable > 0 && y.tax) return who + ', ' + n + ' ' + v('come', 'comes') + ' to a taxable gain of <strong>' + fmtMoney(y.taxable) + '</strong> and about <strong>' + fmtMoney(y.tax.total) + '</strong> of tax, ' + due + '.';
  if (y.taxable > 0) return who + ', ' + n + ' ' + v('come', 'comes') + ' to a taxable gain of <strong>' + fmtMoney(y.taxable) + '</strong>, to report <span class="due">by ' + longDate(y.deadline) + '</span>.';
  if (y.net < 0) return who + ', ' + n + ' ' + v('make', 'makes') + ' a net loss of <strong>' + fmtMoney(-y.net) + '</strong> to claim and carry forward.';
  if (y.mustReport) return who + ', ' + n + ' must be reported ' + due + ', though losses from earlier years leave <strong>no tax</strong> to pay.';
  return who + ', ' + n + ' ' + v('make', 'makes') + ' a net gain of <strong>' + fmtMoney(y.net) + '</strong>, inside the ' + fmtMoney(y.aea, { whole: true }) + ' allowance: nothing to pay.';
}

// A short, stable summary used to compare the browser and Python versions.
function digest(res) {
  var years = {};
  Object.keys(res.years).forEach(function (y) {
    var s = res.years[y];
    years[y] = { disposals: s.disposals, proceeds: s.proceeds, costs: s.costs, gains: s.gains, losses: s.losses, net: s.net, taxable: s.taxable, cf: s.cf, bfUsed: s.bfUsed,
      tax: s.tax ? s.tax.total : null, mustReport: s.mustReport, ruleEffect: s.ruleEffect, dividends: s.dividends };
  });
  return {
    counts: res.counts,
    years: years,
    disposals: res.match.disposals.map(function (d) {
      return { n: d.n, asset: d.asset, date: d.date, qty: r8(d.qty), proceeds: d.proceeds, fees: d.fees, allowable: d.allowable, gain: d.gain, short: r8(d.short), poolOnlyGain: d.poolOnlyGain,
        matches: d.matches.map(function (m) { return [m.rule, m.date, r8(m.qty), m.cost]; }) };
    }),
    holdings: res.holdings.map(function (h) { return { asset: h.asset, qty: r8(h.qty), cost: h.cost }; }),
    reconcile: res.reconcile.map(function (r) { return { file: r.file, account: r.account, ok: r.ok, rows: r.rows.map(function (x) { return [x.asset, r8(x.statement), r8(x.files)]; }) }; }),
    regular: res.regular.map(function (g) { return [g.asset, g.label, g.every, g.next[0]]; }),
    skipped: res.reads.map(function (r) { return [r.name, r.kind, r.layout, r.skipped.length, r.error || '']; })
  };
}

return {
  VERSION: VERSION, RULES: RULES, LAYOUTS: LAYOUTS, RULE_LABEL: RULE_LABEL, FIELD_LABELS: FIELD_LABELS, SYN: SYN,
  r2: r2, r8: r8, parseCSV: parseCSV, sniffDelimiter: sniffDelimiter, parseDate: parseDate, decideOrder: decideOrder, parseAmount: parseAmount, fmtMoney: fmtMoney, fmtQty: fmtQty,
  taxYearOf: taxYearOf, taxYearBounds: taxYearBounds, taxYearStart: taxYearStart, taxYearLabel: taxYearLabel, rulesFor: rulesFor, longDate: longDate, shortDate: shortDate, addDays: addDays, dayNum: dayNum,
  readFile: readFile, detectLayout: detectLayout, buildLedger: buildLedger, lookupRate: lookupRate, ratesRequest: ratesRequest, ratesAnswer: ratesAnswer, nameSimilarity: nameSimilarity,
  matchAsset: matchAsset, matchAll: matchAll, explainMatch: explainMatch, cgtDue: cgtDue, summariseYears: summariseYears, personalAllowance: personalAllowance,
  regularBuys: regularBuys, holdingsNow: holdingsNow, coverage: coverage, readiness: readiness, sharesForGain: sharesForGain, planSales: planSales, reconcile: reconcile,
  computationCSV: computationCSV, poolCSV: poolCSV, ledgerCSV: ledgerCSV, templateCSV: templateCSV, summaryText: summaryText, icsFile: icsFile,
  remindersFor: remindersFor, planReminders: planReminders, headline: headline, explainMatchText: explainMatch,
  xlsxToCsv: xlsxToCsv, isZip: isZip, sheetFileName: sheetFileName, projectFile: projectFile, readProject: readProject, run: run, digest: digest, todayIso: todayIso, filingDeadline: filingDeadline
};
