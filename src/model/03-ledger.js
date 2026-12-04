// ---------------------------------------------------------------------------
// 03 The ledger: one list of every buy, sell and split in your taxable
// accounts, in pounds, with each holding recognised across brokers and every
// duplicate, gap and guess written down.
// ---------------------------------------------------------------------------

var STOP = { plc: 1, inc: 1, ltd: 1, limited: 1, the: 1, ordinary: 1, ord: 1, shares: 1, share: 1, class: 1, a: 1, acc: 1, accumulation: 1, dist: 1,
  corp: 1, corporation: 1, co: 1, sa: 1, ag: 1, nv: 1, se: 1, of: 1, and: 1, '&': 1, gbp: 1, usd: 1, etf: 1, ucits: 1, adr: 1 };
function nameTokens(s) {
  return clean(s).toLowerCase().replace(/[^a-z0-9& ]+/g, ' ').split(/\s+/).filter(function (w) {
    return w && !Object.prototype.hasOwnProperty.call(STOP, w) && !/^\d+(\.\d+)?p$/.test(w) && !/^\d+$/.test(w);
  });
}
function nameSimilarity(a, b) {
  var A = nameTokens(a), B = nameTokens(b);
  if (!A.length || !B.length) return 0;
  var inter = 0, setB = {};
  B.forEach(function (w) { setB[w] = 1; });
  var seen = {};
  A.forEach(function (w) { if (Object.prototype.hasOwnProperty.call(setB, w) && !Object.prototype.hasOwnProperty.call(seen, w)) { inter++; seen[w] = 1; } });
  var union = Object.keys(Object.assign({}, setB, A.reduce(function (o, w) { o[w] = 1; return o; }, {}))).length;
  return inter / union;
}
function normName(s) { return nameTokens(s).join(' '); }
// 'OSTLER ROBOTICS CORP' reads better as 'Ostler Robotics Corp'.
function prettyName(s) {
  s = clean(s);
  if (!s || s !== s.toUpperCase() || s.length <= 5 || !/[A-Z]{3}/.test(s)) return s;
  var keep = { PLC: 'plc', ETF: 'ETF', UK: 'UK', US: 'US', USA: 'USA', ADR: 'ADR', REIT: 'REIT', ESG: 'ESG', FTSE: 'FTSE', MSCI: 'MSCI', 'S&P': 'S&P' };
  return s.split(/(\s+)/).map(function (w) { return keep[w] || (/^\s+$/.test(w) ? w : w.charAt(0) + w.slice(1).toLowerCase()); }).join('');
}

function lookupRate(rates, ccy, date) {
  var list = rates[ccy];
  if (!list || !list.length) return null;
  var lo = 0, hi = list.length - 1, best = -1;
  while (lo <= hi) { var mid = (lo + hi) >> 1; if (list[mid].from <= date) { best = mid; lo = mid + 1; } else hi = mid - 1; }
  for (var i = best; i >= 0 && i >= best - 40; i--) {
    var e = list[i];
    if (e.to) { if (e.to >= date) return { rate: e.rate, date: e.from, ranged: true }; continue; }
    if (dayNum(date) - dayNum(e.from) <= 7) return { rate: e.rate, date: e.from, ranged: false };
    return null;
  }
  return null;
}
function mergeRates(reads) {
  var out = {};
  reads.forEach(function (r) {
    if (r.kind !== 'rates' || !r.rates) return;
    Object.keys(r.rates).forEach(function (c) { out[c] = (out[c] || []).concat(r.rates[c]); });
  });
  Object.keys(out).forEach(function (c) {
    out[c].sort(function (a, b) { return a.from < b.from ? -1 : a.from > b.from ? 1 : (a.to || '') < (b.to || '') ? -1 : 1; });
  });
  return out;
}

var KIND_ORDER = { split: 0, income: 0.5, buy: 1, 'transfer-in': 2, sell: 3, 'transfer-out': 4, dividend: 5 };
function txnSort(a, b) {
  if (a.date !== b.date) return a.date < b.date ? -1 : 1;
  var ka = Object.prototype.hasOwnProperty.call(KIND_ORDER, a.kind) ? KIND_ORDER[a.kind] : 9;
  var kb = Object.prototype.hasOwnProperty.call(KIND_ORDER, b.kind) ? KIND_ORDER[b.kind] : 9;
  if (ka !== kb) return ka - kb;
  if (a.file !== b.file) return a.file < b.file ? -1 : 1;
  return a.line - b.line;
}

function buildLedger(reads, project) {
  project = project || {};
  var man = project.manual || {};
  var accounts = project.accounts || {};
  var problems = [], decisions = [];
  var all = [], taxFree = [], duplicates = [], transfers = [], dividends = [];
  var rates = mergeRates(reads);

  // 1. Accounts: tax-free wrappers are left out of the gains, as HMRC does.
  reads.forEach(function (r) {
    if (r.kind !== 'trades' || !r.account) return;
    var ov = accounts[r.name];
    if (ov) { if (ov.type) { r.account.type = ov.type; r.account.taxFree = ov.type !== 'GIA'; r.account.source = 'you'; } if (ov.label) r.account.label = ov.label; }
    if (ov && ov.type && !ov.label) r.account.label = LAYOUTS[r.layout].short + ' ' + (ov.type === 'GIA' ? 'general account' : ov.type);
    r.txns.forEach(function (t) {
      var copy = Object.assign({}, t);
      copy.account = r.account.label;
      var rowFree = t.accountRaw ? guessAccountType(t.accountRaw) : '';
      var free = rowFree ? rowFree !== 'GIA' : r.account.taxFree;
      if (man.ignore && man.ignore[t.id]) { copy.ignored = true; }
      if (free) copy.taxFree = true;
      all.push(copy);
    });
  });

  // 2. Hand-entered corrections: holdings bought before your first export, and splits.
  (man.openings || []).forEach(function (o, i) {
    if (!(o.qty > 0) || !(o.cost >= 0) || !o.date) { problems.push({ level: 'warn', where: 'corrections', text: 'Opening position ' + (i + 1) + ' needs a date, a quantity and a cost.' }); return; }
    all.push(newTxn({ kind: 'buy', sub: 'opening', date: o.date, ticker: normTicker(o.ticker || ''), isin: normIsin(o.isin || ''), name: o.name || o.ticker || '', qty: +o.qty,
      gbpGross: r2(+o.cost), gbpFees: 0, file: 'Corrections', line: i + 1, id: 'opening-' + (o.id || i), account: o.account || 'Added by you', note: o.note || 'Opening position added by you',
      presetAsset: o.asset || '' }));
  });
  (man.splits || []).forEach(function (s, i) {
    if (!(s.ratio > 0) || !s.date) { problems.push({ level: 'warn', where: 'corrections', text: 'Split ' + (i + 1) + ' needs a date and a ratio.' }); return; }
    all.push(newTxn({ kind: 'split', date: s.date, ticker: normTicker(s.ticker || ''), isin: normIsin(s.isin || ''), name: s.name || '', ratio: +s.ratio,
      file: 'Corrections', line: i + 1, id: 'split-' + (s.id || i), note: 'Split added by you', presetAsset: s.asset || '' }));
  });
  (man.income || []).forEach(function (o, i) {
    if (!o.date || !o.asset || !((+o.perUnit) > 0 || (+o.amount) > 0)) { problems.push({ level: 'warn', where: 'corrections', text: 'Fund income ' + (i + 1) + ' needs a holding, a date and an amount.' }); return; }
    all.push(newTxn({ kind: 'income', date: o.date, presetAsset: o.asset, perUnit: +o.perUnit > 0 ? +o.perUnit : null, amount: +o.amount > 0 ? r2(+o.amount) : null,
      file: 'Corrections', line: i + 1, id: 'income-' + (o.id || i), note: 'Accumulation income added by you' }));
  });
  all = all.filter(function (t) { return !t.ignored; });

  // 3. Recognise each holding across files: by ISIN, then ticker, then name.
  var groups = {}, byTicker = {}, order = [];
  function group(key, t) {
    if (!groups[key]) { groups[key] = { key: key, isin: '', tickers: {}, names: {}, cls: t.cls, files: {}, accounts: {}, merged: [] }; order.push(key); }
    var g = groups[key];
    if (t.isin) g.isin = t.isin;
    if (t.ticker) g.tickers[t.ticker] = (g.tickers[t.ticker] || 0) + 1;
    if (t.name) g.names[t.name] = (g.names[t.name] || 0) + 1;
    if (t.cls === 'crypto') g.cls = 'crypto';
    if (!t.taxFree) g.taxable = true;
    g.files[t.file] = 1;
    if (t.account) g.accounts[t.account] = 1;
    t.asset = key;
    return g;
  }
  var sorted = all.slice().sort(function (a, b) { return (b.isin ? 2 : b.ticker ? 1 : 0) - (a.isin ? 2 : a.ticker ? 1 : 0); });
  var presets = [];
  sorted.forEach(function (t) {
    if (t.presetAsset) { presets.push(t); return; }
    if (t.cls === 'crypto') { group('C:' + (t.ticker || normName(t.name).toUpperCase()), t); return; }
    if (t.isin) { group('I:' + t.isin, t); if (t.ticker) (byTicker[t.ticker] = byTicker[t.ticker] || {})['I:' + t.isin] = 1; return; }
    if (t.ticker) {
      var isinGroups = Object.keys(byTicker[t.ticker] || {});
      if (isinGroups.length === 1) { group(isinGroups[0], t); return; }
      group('T:' + t.ticker, t); return;
    }
    var nn = normName(t.name);
    if (!nn) { t.asset = ''; return; }
    group('N:' + nn, t);
  });
  presets.forEach(function (t) { group(t.presetAsset, t); });
  // Name-only holdings (statements that give no ticker) join the holding whose name matches.
  var sep = {}; (man.separate || []).forEach(function (p) { sep[p[0] + '|' + p[1]] = 1; sep[p[1] + '|' + p[0]] = 1; });
  var suggestions = [];
  function displayName(g) {
    var best = '', n = -1;
    Object.keys(g.names).forEach(function (k) {
      var score = g.names[k] + (k !== k.toUpperCase() ? 1000 : 0);
      if (score > n || (score === n && k.length > best.length)) { best = k; n = score; }
    });
    return prettyName(best);
  }
  order.filter(function (k) { return k.slice(0, 2) === 'N:'; }).forEach(function (k) {
    var g = groups[k], bestKey = '', bestS = 0;
    order.forEach(function (k2) {
      if (k2 === k || k2.slice(0, 2) === 'N:' || !groups[k2] || sep[k + '|' + k2]) return;
      var s = 0; Object.keys(groups[k2].names).forEach(function (nm) { s = Math.max(s, nameSimilarity(k.slice(2), nm)); });
      if (s > bestS) { bestS = s; bestKey = k2; }
    });
    if (bestKey && bestS >= 0.75) {
      mergeGroups(bestKey, k);
      decisions.push({ text: '"' + displayName(g) + '" (no ticker in its file) was taken to be ' + displayName(groups[bestKey]) + ', because the names match.', keys: [k, bestKey], undo: 'separate' });
    } else if (bestKey && bestS >= 0.4) {
      suggestions.push({ a: k, b: bestKey, aName: displayName(g), bName: displayName(groups[bestKey]), score: bestS });
    }
  });
  (man.merges || []).forEach(function (p) {
    if (groups[p[0]] && groups[p[1]] && p[0] !== p[1]) { mergeGroups(p[0], p[1]); decisions.push({ text: displayName(groups[p[0]]) + ' and ' + (p[2] || p[1]) + ' are treated as one holding, as you chose.', keys: [p[1], p[0]], undo: 'unmerge' }); }
  });
  function mergeGroups(into, from) {
    var a = groups[into], b = groups[from];
    if (!a || !b) return;
    all.forEach(function (t) { if (t.asset === from) t.asset = into; });
    Object.keys(b.tickers).forEach(function (x) { a.tickers[x] = (a.tickers[x] || 0) + b.tickers[x]; });
    Object.keys(b.names).forEach(function (x) { a.names[x] = (a.names[x] || 0) + b.names[x]; });
    Object.keys(b.files).forEach(function (x) { a.files[x] = 1; });
    Object.keys(b.accounts).forEach(function (x) { a.accounts[x] = 1; });
    if (!a.isin) a.isin = b.isin;
    if (b.taxable) a.taxable = true;
    a.merged.push(from);
    delete groups[from];
    order.splice(order.indexOf(from), 1);
  }
  // Share exchanges (a takeover paid in shares, a new ticker, a fund conversion): the old
  // holding's pool carries over to the new one, with no disposal, at the ratio given.
  (man.reorgs || []).forEach(function (o, i) {
    if (!o.from || !groups[o.from] || !o.date || !(+o.ratio > 0)) { if (o.from) problems.push({ level: 'warn', where: 'corrections', text: 'Share exchange ' + (i + 1) + ' needs the old holding, a date and a ratio.' }); return; }
    var to = o.to && groups[o.to] ? o.to : '';
    var fromName = displayName(groups[o.from]);
    if (!to) {
      to = 'T:' + (normTicker(o.toTicker || '') || 'NEW' + (i + 1));
      if (!groups[to]) group(to, { cls: groups[o.from].cls, ticker: normTicker(o.toTicker || ''), name: o.toName || o.toTicker || fromName + ' (new)', file: 'Corrections', account: '', taxFree: false });
    }
    var early = all.filter(function (t) { return t.asset === to && t.date <= o.date && (t.kind === 'buy' || t.kind === 'sell'); }).length;
    if (early && !near(+o.ratio, 1)) problems.push({ level: 'warn', where: 'corrections', text: displayName(groups[to]) + ' has trades on or before the exchange date, which the ratio would scale too. Check the exchange.' });
    mergeGroups(to, o.from);
    all.push(newTxn({ kind: 'split', sub: 'exchange', date: o.date, asset: to, ratio: +o.ratio, file: 'Corrections', line: i + 1, id: 'exchange-' + (o.id || i),
      note: fromName + ' exchanged for ' + displayName(groups[to]) + (near(+o.ratio, 1) ? '' : ', ' + fmtQty(+o.ratio) + ' new for each old') }));
    decisions.push({ text: fromName + ' became ' + displayName(groups[to]) + ' on ' + shortDate(o.date) + ': one pool, as you entered.' });
  });
  suggestions = suggestions.filter(function (s) { return groups[s.a] && groups[s.b]; });
  all = all.filter(function (t) {
    if (!t.asset) { problems.push({ level: 'warn', where: t.file, text: 'Line ' + t.line + ' has no ticker, ISIN or name, so it was left out.' }); return false; }
    return true;
  });

  // 4. Duplicates: overlapping exports list the same trade twice.
  var seenRef = {}, seenSig = {};
  var kept = [], keepBoth = man.keep || {};
  var layoutOf = {};
  reads.forEach(function (r) { layoutOf[r.name] = r.layout; });
  all.sort(txnSort).forEach(function (t) {
    if (t.kind === 'income') {
      var ik = 'I|' + t.asset + '|' + t.date;
      if (seenSig[ik]) { duplicates.push({ txn: t, of: seenSig[ik] }); return; }
      seenSig[ik] = t; kept.push(t); return;
    }
    if (t.kind === 'split') {
      // Brokers date the same split a few days apart: one split per holding and ratio within ten days.
      var twin = kept.filter(function (k) { return k.kind === 'split' && k.asset === t.asset && near(k.ratio, t.ratio, 1e-9) && dayNum(t.date) - dayNum(k.date) <= 10; })[0];
      if (twin) { duplicates.push({ txn: t, of: twin }); return; }
      kept.push(t); return;
    }
    var refKey = t.ref ? t.kind + '|' + t.asset + '|' + t.ref : '';
    var sig = t.kind + '|' + t.asset + '|' + t.date + '|' + r8(t.qty) + '|' + (t.gbpGross !== null ? Math.round(t.gbpGross) : Math.round((t.gross || 0) * 100));
    var prev = (refKey && seenRef[refKey]) || seenSig[sig];
    // The same trade in two files: overlapping exports of one account, or a hand-kept
    // log that repeats a broker's line. Identical trades in two real accounts are kept.
    var sameSource = prev && (prev.account === t.account || layoutOf[prev.file] === 'generic' || layoutOf[t.file] === 'generic');
    if (prev && prev.file !== t.file && sameSource && !keepBoth[t.id]) { duplicates.push({ txn: t, of: prev }); return; }
    if (refKey) seenRef[refKey] = t;
    if (!seenSig[sig]) seenSig[sig] = t;
    kept.push(t);
  });
  taxFree = kept.filter(function (t) { return t.taxFree; });
  all = kept.filter(function (t) { return !t.taxFree; });

  // 5. Pounds: convert anything priced in another currency at the day's rate.
  var fxNeeded = {}, approx = {};
  var fallback = man.fx || {};
  all.forEach(function (t) {
    if (t.kind === 'split' || t.kind === 'transfer-in' || t.kind === 'transfer-out' || t.kind === 'income') return;
    if (t.kind === 'dividend') { dividends.push(t); return; }
    if (t.broker !== null && t.brokerCcy && t.brokerCcy !== 'GBP') {
      var br = t.brokerCcy === t.ccy && t.fx ? { rate: t.fx } : lookupRate(rates, t.brokerCcy, t.date) || (fallback[t.brokerCcy] > 0 ? { rate: +fallback[t.brokerCcy] } : null);
      t.brokerGbp = br ? r2(t.broker / br.rate) : null;
    } else if (t.broker !== null) t.brokerGbp = r2(t.broker);
    if (t.gbpGross !== null && t.gbpFees !== null) return;
    var r = lookupRate(rates, t.ccy, t.date), src = 'rates file';
    if (!r && fallback[t.ccy] > 0) { r = { rate: +fallback[t.ccy], date: '' }; src = 'one rate you typed'; approx[t.ccy] = (approx[t.ccy] || 0) + 1; }
    if (!r) { (fxNeeded[t.ccy] = fxNeeded[t.ccy] || []).push(t); t.needsFx = true; return; }
    if (t.gbpGross === null) t.gbpGross = r2(t.gross / r.rate);
    if (t.gbpFees === null) t.gbpFees = r2((t.feesGbp || 0) + (t.fees || 0) / r.rate);
    t.fxUsed = r.rate; t.fxDate = r.date; t.fxSource = src;
  });
  Object.keys(fxNeeded).forEach(function (c) {
    var l = fxNeeded[c];
    problems.push({ level: 'block', where: 'rates', ccy: c, count: l.length, text: l.length + ' trade' + (l.length > 1 ? 's are' : ' is') + ' priced in ' + c + ' with no rate to turn ' + (l.length > 1 ? 'them' : 'it') + ' into pounds (' + shortDate(l[0].date) + (l.length > 1 ? ' to ' + shortDate(l[l.length - 1].date) : '') + '). Add a Bank of England rates file or type one rate to use.' });
  });
  Object.keys(approx).forEach(function (c) {
    problems.push({ level: 'warn', where: 'rates', text: approx[c] + ' ' + c + ' trade' + (approx[c] > 1 ? 's use' : ' uses') + ' the single rate you typed, not the rate on the day. Fine for a rough answer; use daily rates for your return.' });
  });

  var trades = all.filter(function (t) { return (t.kind === 'buy' || t.kind === 'sell' || t.kind === 'split' || t.kind === 'income') && !t.needsFx; });
  all.forEach(function (t) { if (t.kind === 'transfer-in' || t.kind === 'transfer-out') transfers.push(t); });
  transfers.forEach(function (t) {
    problems.push({ level: 'info', where: t.file, text: (t.kind === 'transfer-in' ? 'Received ' : 'Sent ') + fmtQty(t.qty) + ' ' + (t.ticker || t.name) + ' on ' + shortDate(t.date) +
      ': a transfer is not a sale or a purchase, so it is left out. ' + (t.kind === 'transfer-in' ? 'If these came from somewhere else you own, their cost is in that account\'s history; if they were a gift or payment, add them under Corrections.' : 'If you sent them to your own wallet they are still yours.') });
  });
  if (duplicates.length) decisions.push({ text: duplicates.length + ' trade' + (duplicates.length > 1 ? 's appear' : ' appears') + ' in more than one file (overlapping exports), so ' + (duplicates.length > 1 ? 'they were' : 'it was') + ' counted once.' });

  var assets = {}, names = man.names || {};
  order.forEach(function (k) {
    var g = groups[k]; if (!g) return;
    var tk = Object.keys(g.tickers).sort(function (a, b) { return g.tickers[b] - g.tickers[a]; })[0] || '';
    assets[k] = { key: k, name: clean(names[k]) || displayName(g) || tk || k.slice(2), renamed: !!clean(names[k]), ticker: tk, isin: g.isin, cls: g.cls, files: Object.keys(g.files), accounts: Object.keys(g.accounts), merged: g.merged, taxable: !!g.taxable };
  });
  return { trades: trades.sort(txnSort), all: all, taxFree: taxFree.sort(txnSort), duplicates: duplicates, transfers: transfers, dividends: dividends, assets: assets,
    problems: problems, decisions: decisions, suggestions: suggestions, rates: rates, fxNeeded: fxNeeded };
}
