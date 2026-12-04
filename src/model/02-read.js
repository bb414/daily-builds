// ---------------------------------------------------------------------------
// 02 Reading files: recognise the layout, find the header, read every row into
// one transaction shape, and say plainly which rows could not be read and why.
// ---------------------------------------------------------------------------

// What people call each column, squashed (lower case, letters and digits only).
var SYN = {
  date: ['date', 'tradedate', 'time', 'datetime', 'timestamp', 'transactiondate', 'executiontime', 'filltime', 'dealdate',
    'executed', 'vestdate', 'releasedate', 'purchasedate', 'saledate', 'transactiontime', 'datetimeutc', 'orderdate', 'when'],
  side: ['action', 'side', 'type', 'buysell', 'transactiontype', 'bs', 'direction', 'activity', 'event', 'transaction', 'ordertype', 'deal', 'operation'],
  asset: ['ticker', 'symbol', 'instrument', 'epic', 'asset', 'stock', 'security', 'code', 'investment', 'coin', 'tidm', 'sedol', 'stockcode'],
  name: ['name', 'title', 'description', 'instrumentname', 'securityname', 'company', 'stockname', 'fund', 'holdingname', 'investmentname', 'product'],
  isin: ['isin', 'securityid', 'isincode'],
  qty: ['noofshares', 'quantity', 'qty', 'shares', 'units', 'quantitytransacted', 'numberofshares', 'volume', 'holding', 'unitsheld',
    'sharesheld', 'noofunits', 'amountofshares', 'quantityheld', 'position'],
  price: ['pricepershare', 'price', 'unitprice', 'priceshare', 'tprice', 'priceattransaction', 'executionprice', 'dealprice', 'fillprice',
    'avgprice', 'spotpriceattransaction', 'unitcost', 'unitcostp', 'saleprice', 'purchaseprice', 'pricegbp', 'priceusd', 'sharepricegbp', 'pricep', 'price£'],
  priceCcy: ['currencypricepershare', 'pricecurrency', 'currency', 'ccy', 'spotpricecurrency', 'tradecurrency', 'instrumentcurrency'],
  fx: ['exchangerate', 'fxrate', 'fx', 'ratetogbp', 'gbprate'],
  total: ['total', 'totalamount', 'value', 'value£', 'consideration', 'netamount', 'amount', 'totalgbp', 'gbpvalue', 'total£',
    'amountgbp', 'valuegbp', 'netconsideration', 'cashamount', 'totalcost', 'proceeds', 'amount£', 'cost£', 'totalpaid£'],
  fees: ['fees', 'fee', 'commission', 'charges', 'commfee', 'stampdutyreservetax', 'stampduty', 'currencyconversionfee', 'fxfeeamount',
    'transactionfee', 'finrafee', 'frenchtransactiontax', 'feesandorspread', 'feescommissions', 'dealingcharge', 'ptmlevy', 'sdrt',
    'brokerage', 'costs', 'dealingcharges', 'fxfee', 'feegbp', 'feesgbp', 'fee£', 'fees£', 'transactionandorthirdpartyfees', 'feescomm', 'feecomm', 'commissionsandfees',
    'commissionfees', 'feesandcommissions', 'commissionandfees', 'tradingfees', 'stampdutysdrt'],
  account: ['account', 'accounttype', 'wrapper', 'portfolio', 'accountname'],
  id: ['id', 'orderid', 'reference', 'ref', 'transactionid', 'tradeid', 'dealreference', 'contractnote', 'contractnoteref'],
  fmv: ['fmv', 'fairmarketvalue', 'marketvalue', 'vestfmv', 'releasefmv', 'marketprice', 'fmvpershare', 'vestprice'],
  ratio: ['ratio', 'splitratio'],
  xd: ['exdate', 'xddate', 'exdividenddate', 'xdate', 'exdistributiondate', 'xd'],
  perUnit: ['perunit', 'penceperunit', 'pencepershare', 'amountperunit', 'rateperunit', 'distributionperunit', 'dividendperunit', 'distributionrate',
    'ratepershare', 'pershare', 'accumulationperunit', 'perunitp', 'perunit£', 'distributionperunitp', 'incomeperunit', 'distributionpenceperunit'],
  asAt: ['asat', 'valuationdate', 'statementdate', 'asof', 'pricedate'],
  result: ['result', 'realisedpl', 'realizedpl', 'realisedgain', 'realizedgain', 'realisedgainloss', 'realizedgainloss', 'profitloss', 'gainloss', 'realisedprofit', 'pl', 'pnl', 'realisedpnl', 'realizedpnl']
};
var FIELD_LABELS = { date: 'date', side: 'buy or sell', asset: 'ticker or symbol', name: 'name', isin: 'ISIN', qty: 'quantity',
  price: 'price', priceCcy: 'currency', fx: 'exchange rate', total: 'total in pounds', fees: 'fees', account: 'account', id: 'reference', fmv: 'market value at vest', ratio: 'split ratio' };

// A heading's name without a currency marker on the end: 'Charges (£)' is 'charges'.
function bare(h) { return h.replace(/(£|\$|€|gbp|usd|eur)$/, ''); }
function findCol(headers, field, used) {
  var sq = headers.map(squash), list = SYN[field], i, j;
  for (j = 0; j < list.length; j++) for (i = 0; i < sq.length; i++) if (sq[i] === list[j] && !(used && used[i])) return i;
  for (j = 0; j < list.length; j++) for (i = 0; i < sq.length; i++) if (bare(sq[i]) === list[j] && bare(sq[i]) !== sq[i] && !(used && used[i])) return i;
  return -1;
}
function findCols(headers, field) {
  var sq = headers.map(squash), out = [];
  sq.forEach(function (h, i) { if (SYN[field].indexOf(h) >= 0 || SYN[field].indexOf(bare(h)) >= 0) out.push(i); });
  return out;
}
// Column names that only rates files use (HMRC monthly rates, Bank of England downloads).
var RATE_HEADS = { currencycode: 'ccy', 'currencyunitsper£1': 'rate', 'unitsper£1': 'rate', currencyunitsperpound: 'rate', spotrate: 'rate', startdate: 'date', enddate: 'end' };
function headerScore(cells, wanted) {
  var all = {};
  Object.keys(SYN).forEach(function (k) { SYN[k].forEach(function (s) { all[s] = k; }); });
  var fields = {};
  cells.forEach(function (c) {
    var s = squash(c);
    if (Object.prototype.hasOwnProperty.call(all, s)) fields[all[s]] = 1;
    if (Object.prototype.hasOwnProperty.call(RATE_HEADS, s)) fields[RATE_HEADS[s]] = 1;
    if (/^xudl/.test(s)) fields.rate = 1;
  });
  var n = Object.keys(fields).length;
  // Columns you chose yourself count too, so a layout it does not know can still be read.
  if (wanted && wanted.length) {
    var hits = cells.filter(function (c) { return wanted.indexOf(clean(c)) >= 0; }).length;
    if (hits >= Math.min(2, wanted.length)) n = Math.max(n, 2);
  }
  return n;
}
function has(sq, s) { return sq.indexOf(s) >= 0; }
function hasAny(sq, list) { return list.some(function (s) { return sq.indexOf(s) >= 0; }); }

var LAYOUTS = {
  t212: { label: 'Trading 212-style export', short: 'Trading 212' },
  freetrade: { label: 'Freetrade-style export', short: 'Freetrade' },
  ibkr: { label: 'Interactive Brokers activity statement', short: 'Interactive Brokers' },
  hl: { label: 'Hargreaves Lansdown-style statement', short: 'Hargreaves Lansdown' },
  equity: { label: 'Share plan history (RSUs and ESPP)', short: 'Share plan' },
  coinbase: { label: 'Coinbase-style crypto history', short: 'Coinbase' },
  generic: { label: 'Trades in your own layout', short: 'Trades' },
  income: { label: 'Fund distributions (accumulation income)', short: 'Distributions' },
  rates: { label: 'Exchange rates', short: 'Rates' },
  holdings: { label: 'Holdings statement', short: 'Holdings' },
  prices: { label: 'Price list', short: 'Prices' }
};

function detectLayout(headers) {
  var sq = headers.map(squash);
  if (has(sq, 'action') && has(sq, 'noofshares')) return 't212';
  if (has(sq, 'buysell') && hasAny(sq, ['totalamount', 'pricepershareinaccountcurrency'])) return 'freetrade';
  if (has(sq, 'unitcostp') || (has(sq, 'description') && hasAny(sq, ['value£', 'value']) && has(sq, 'tradedate') && !findColAny(sq, 'side'))) return 'hl';
  if (hasAny(sq, SYN.fmv)) return 'equity';
  if (has(sq, 'transactiontype') && has(sq, 'quantitytransacted')) return 'coinbase';
  if (findColAny(sq, 'xd') && sq.some(function (h) { return SYN.perUnit.indexOf(h) >= 0 || SYN.perUnit.indexOf(bare(h)) >= 0; })) return 'income';
  if (sq.some(function (h) { return /^xudl/.test(h) || /intosterling/.test(h); })) return 'rates';
  if (hasAny(sq, ['currencyunitsper£1', 'unitsper£1', 'currencyunitsperpound', 'rate', 'exchangerate', 'spotrate']) && hasAny(sq, ['currencycode', 'currency', 'ccy'])
      && !hasAny(sq, SYN.qty)) return 'rates';
  var hasSide = findColAny(sq, 'side'), hasQty = findColAny(sq, 'qty'), hasAsset = findColAny(sq, 'asset') || findColAny(sq, 'isin') || findColAny(sq, 'name');
  var hasDate = findColAny(sq, 'date'), hasPrice = findColAny(sq, 'price') || findColAny(sq, 'total');
  if (hasAsset && findColAny(sq, 'price') && !hasQty && !hasSide && !hasDate) return 'prices';
  if (hasQty && hasAsset && !hasSide && (!hasDate || !hasPrice || hasAny(sq, SYN.asAt))) return 'holdings';
  if (hasDate && hasQty && hasAsset) return 'generic';
  return null;
}
function findColAny(sq, field) { return SYN[field].some(function (s) { return sq.indexOf(s) >= 0; }); }

// Words in a buy/sell column.
function sideOf(raw) {
  var s = clean(raw).toLowerCase();
  if (!s) return null;
  if (/split|consolidat/.test(s)) return 'split';
  if (/income added|accumulation|notional|reinvested income/.test(s)) return 'income';
  if (/dividend|distribution/.test(s)) return 'dividend';
  if (/lapse|forfeit|cancel/.test(s)) return 'ignore';
  if (/sell to cover|^sale|\bsell|\bsold\b|\bsld\b|^s$|disposal|short/.test(s)) return 'sell';
  if (/release|\bvest/.test(s)) return 'vest';
  if (/espp/.test(s)) return 'espp';
  if (/reward|staking|airdrop|earn|interest income|learning/.test(s)) return 'reward';
  if (/\bbuy|\bbought\b|purchase|^b$|\bbot\b|acquire|subscription|reinvest/.test(s)) return 'buy';
  if (/transfer in|stock transfer.*in|^receive|shares in\b/.test(s)) return 'transfer-in';
  if (/transfer out|stock transfer.*out|^send|shares out\b/.test(s)) return 'transfer-out';
  if (/deposit|withdraw|interest|fee|top.?up|cash|card|conversion|lending|charge/.test(s)) return 'cash';
  return null;
}

function normIsin(s) {
  var t = clean(s).toUpperCase().replace(/[^A-Z0-9]/g, '');
  return /^[A-Z]{2}[A-Z0-9]{9}\d$/.test(t) ? t : '';
}
function normTicker(s) {
  var t = clean(s).toUpperCase().replace(/\s+(LN|US|GB|L)$/, '').replace(/\.(L|LON|LSE|US|N|O|OQ|K)$/, '').replace(/^(LSE|LON|NASDAQ|NYSE)[:.]/, '');
  return t.replace(/[^A-Z0-9.\-]/g, '');
}
function looksCrypto(t) { return /^(BTC|ETH|SOL|ADA|XRP|DOGE|DOT|LTC|MATIC|POL|AVAX|LINK|USDC|USDT|BNB|XLM|ATOM|UNI|SHIB|TRX|BCH|ALGO|XTZ|ETC|FIL|NEAR|APE|ARB|OP)$/.test(t); }

function newTxn(base) {
  var t = { id: '', ref: '', file: '', line: 0, date: '', time: '', kind: '', sub: '', isin: '', ticker: '', name: '', cls: 'share',
    qty: 0, price: null, ccy: 'GBP', gross: null, fees: 0, feesGbp: 0, gbpGross: null, gbpFees: null, fx: null, ratio: null, perUnit: null, amount: null, account: '', note: '',
    broker: null, brokerCcy: '', brokerGbp: null };
  for (var k in base) t[k] = base[k];
  return t;
}

// Give each file its account: a tax-free wrapper (ISA, SIPP) is left out of the gains.
function guessAccountType(text) {
  var s = clean(text).toLowerCase();
  if (/(^|[^a-z])(s&s|stocks.?(and|&).?shares.?)?(j?isa|lisa)([^a-z]|$)/.test(s) && !/visa/.test(s)) return 'ISA';
  if (/sipp|pension|retire/.test(s)) return 'SIPP';
  if (/(^|[^a-z])(gia|general|trading|invest(ment)? account|dealing)([^a-z]|$)/.test(s)) return 'GIA';
  return '';
}

function readFile(name, text, opts) {
  opts = opts || {};
  var res = { name: name, kind: 'unknown', layout: null, layoutLabel: '', account: null, txns: [], skipped: [], notes: [], headers: [],
    mapping: {}, rows: 0, preamble: 0, blank: 0, rates: null, holdings: null, statementDate: '', dateOrder: null, cash: 0, dividends: 0 };
  text = stripBom(String(text || ''));
  if (!clean(text)) { res.error = 'The file is empty.'; return res; }
  if (/[\x00-\x08\x0e-\x1f]/.test(text.slice(0, 2000))) {
    res.error = /^PK/.test(text) ? 'This is an Excel workbook or zip file with the wrong name. Load the .xlsx file itself, or save it as CSV (File, Save as, CSV).' : 'This does not look like a text or CSV file.';
    return res;
  }
  if (/^(Statement|Trades|Account Information),Header,/m.test(text)) return readIbkr(name, text, opts, res);
  var parsed = parseCSV(text), rows = parsed.rows;
  res.delimiter = parsed.delimiter;
  // Find the header: the first row that names at least two columns we know.
  var hi = -1;
  var wanted = opts.mapping ? Object.keys(opts.mapping).map(function (k) { return clean(opts.mapping[k]); }).filter(Boolean) : [];
  for (var i = 0; i < Math.min(rows.length, 40); i++) {
    if (headerScore(rows[i].cells, wanted) >= 2) { hi = i; break; }
  }
  if (hi < 0) { res.error = 'No header row found. The first row should name the columns (for example Date, Type, Ticker, Quantity, Price). Download the template to see the layout.'; return res; }
  res.preamble = rows.slice(0, hi).filter(function (r) { return !isBlankRow(r.cells); }).length;
  if (res.preamble) res.notes.push('Skipped ' + res.preamble + ' line' + (res.preamble > 1 ? 's' : '') + ' above the header.');
  var headers = rows[hi].cells.map(clean);
  res.headers = headers;
  var body = rows.slice(hi + 1);
  var layout = opts.layout || detectLayout(headers);
  if (opts.mapping && Object.keys(opts.mapping).length && layout !== 'rates' && layout !== 'holdings') layout = 'generic';
  if (!layout) { res.error = 'The columns (' + headers.slice(0, 8).join(', ') + ') do not match a layout this tool knows. Choose the columns yourself, or use the template.'; return res; }
  res.layout = layout;
  res.layoutLabel = LAYOUTS[layout].label;
  if (layout === 'rates') return readRates(res, headers, body);
  if (layout === 'holdings') return readHoldings(res, headers, body, opts);
  if (layout === 'prices') return readPrices(res, headers, body);
  res.kind = 'trades';
  // Decide the date order from every date in the file.
  var dc = opts.mapping && opts.mapping.date ? headers.indexOf(opts.mapping.date) : findCol(headers, layout === 'income' ? 'xd' : 'date');
  if (layout === 'hl') dc = findCol(headers, 'date');
  var dateVals = dc >= 0 ? body.map(function (r) { return r.cells[dc]; }) : [];
  var ord = decideOrder(dateVals, opts.dateOrder);
  res.dateOrder = ord;
  // The dates the file runs over, cash lines included: what the export covers.
  var span = dateVals.map(function (v) { return parseDate(v, ord.order); }).filter(Boolean).sort();
  if (span.length) res.span = { from: span[0], to: span[span.length - 1] };
  if (ord.reason && ord.guessed) res.notes.push('Dates: ' + ord.reason + '.');
  var reader = { t212: rowT212, freetrade: rowFreetrade, hl: rowHL, equity: rowEquity, coinbase: rowCoinbase, generic: rowGeneric, income: rowIncome }[layout];
  var ctx = { headers: headers, sq: headers.map(squash), order: ord.order, name: name, res: res, splits: {}, mapping: opts.mapping || {}, decimalComma: parsed.delimiter === ';' };
  var colCache = {};
  ctx.col = function (field) {
    if (colCache.hasOwnProperty(field)) return colCache[field];
    var k = -1;
    if (ctx.mapping[field]) k = headers.indexOf(ctx.mapping[field]);
    if (k < 0) k = findCol(headers, field);
    colCache[field] = k;
    return k;
  };
  var colsCache = {};
  ctx.cols = function (field) { return colsCache[field] || (colsCache[field] = findCols(headers, field)); };
  body.forEach(function (r) {
    if (isBlankRow(r.cells)) { res.blank++; return; }
    res.rows++;
    var first = clean(r.cells[0]).toLowerCase();
    if (/^(total|totals|sub ?total|grand total|closing|opening balance|end of|balance)\b/.test(first) || (r.cells.length < 3 && headers.length > 3)) {
      res.skipped.push({ line: r.line, reason: r.cells.length < 3 ? 'too few columns to be a transaction' : 'a total or balance line, not a transaction', raw: r.cells.join(', ').slice(0, 120) });
      return;
    }
    var out;
    try { out = reader(r.cells, ctx, r.line); } catch (e) { out = { skip: 'could not be read (' + e.message + ')' }; }
    if (!out) return;
    if (out.skip) { res.skipped.push({ line: r.line, reason: out.skip, raw: r.cells.join(', ').slice(0, 120) }); return; }
    if (out.cash) { res.cash++; return; }
    (Array.isArray(out) ? out : [out]).forEach(function (t) {
      t.file = name; t.line = r.line; t.id = name + '#' + r.line + (t.idSuffix || '');
      delete t.idSuffix;
      if (t.kind === 'dividend') res.dividends++;
      res.txns.push(t);
    });
  });
  finishSplits(ctx, res);
  if (layout === 'generic') {
    var used = {}; ['date', 'side', 'asset', 'name', 'isin', 'qty', 'price', 'priceCcy', 'fx', 'total', 'id', 'account', 'ratio', 'result'].forEach(function (f) { used[ctx.col(f)] = 1; });
    (ctx.mapping.fees ? [headers.indexOf(ctx.mapping.fees)] : ctx.cols('fees')).forEach(function (i) { used[i] = 1; });
    headers.forEach(function (hd, i) { if (!used[i] && /(^|[^a-z])(fees?|commissions?|comm|charges?|stamp|dealing|brokerage)([^a-z]|$)/i.test(hd)) res.notes.push('The column "' + hd + '" looks like costs but was not used: if it holds fees, choose the columns yourself.'); });
  }
  var fm = /from[_ -](\d{4}-\d{2}-\d{2})[_ -]to[_ -](\d{4}-\d{2}-\d{2})/i.exec(name);
  if (fm) res.span = { from: res.span && res.span.from < fm[1] ? res.span.from : fm[1], to: res.span && res.span.to > fm[2] ? res.span.to : fm[2] };
  res.account = accountFor(res, name, ctx);
  res.txns.forEach(function (t) { if (!t.account) t.account = res.account.label; });
  if (!res.txns.length && !res.error) res.error = 'No trades could be read from this file.' + (res.skipped.length ? ' See the rows it could not read.' : '');
  return res;
}

function accountFor(res, name, ctx) {
  var fromContent = res.accountHint || '';
  var t = guessAccountType(fromContent) || guessAccountType(name.replace(/\.[a-z]+$/i, ''));
  var src = fromContent && guessAccountType(fromContent) ? 'the file' : (t ? 'the file name' : '');
  var short = LAYOUTS[res.layout] ? LAYOUTS[res.layout].short : 'Account';
  if (res.layout === 'generic') {
    // A file in your own layout is named after the file (two brokers' files are two accounts);
    // an account column that says ISA or pension on every row sets the type.
    var raws = {}; (res.txns || []).forEach(function (x) { if (x.accountRaw) raws[x.accountRaw] = 1; });
    var one = Object.keys(raws);
    short = name.replace(/\.[a-z0-9]+$/i, '');
    if (one.length === 1 && !t) { t = guessAccountType(one[0]); if (t) src = 'the account column'; }
  }
  var type = t || 'GIA';
  // The type is added to the name unless the name already says it ('Stocks and Shares ISA').
  var says = type === 'SIPP' ? /\b(sipp|pension)\b/i : new RegExp('\\b' + type + '\\b', 'i');
  var label = short + ' ' + (type === 'GIA' ? (res.layout === 'generic' ? '' : 'general account') : (says.test(short) ? '' : type));
  label = label.replace(/\s+$/, '');
  return { label: label, type: type, source: src || 'assumed', taxFree: type !== 'GIA' };
}

function cell(cells, i) { return i >= 0 && i < cells.length ? clean(cells[i]) : ''; }
// Some exports put a value's currency in the unnamed column straight after it.
function ccyAfter(cells, headers, i) {
  if (i < 0 || i + 1 >= headers.length || clean(headers[i + 1]) !== '') return '';
  var v = cell(cells, i + 1).toUpperCase();
  return /^[A-Z]{3}$/.test(v) ? v : '';
}
// A currency named in a column heading, such as Price (USD) or Fee (£).
function ccyInHeader(h) {
  h = clean(h);
  var m = /\b(USD|EUR|GBP|GBX|CHF|JPY|CAD|AUD|HKD|SGD|SEK|NOK|DKK)\b/i.exec(h);
  if (m) return m[1].toUpperCase();
  if (/\(p\)|pence/i.test(h)) return 'GBX';
  if (/£/.test(h)) return 'GBP';
  if (/\$/.test(h)) return 'USD';
  if (/€/.test(h)) return 'EUR';
  return '';
}
function num(cells, i, ctx) { return i >= 0 ? parseAmount(cells[i], { decimalComma: ctx && ctx.decimalComma }) : null; }

// ---- Trading 212 style ---------------------------------------------------
function rowT212(c, ctx, line) {
  var H = ctx.headers, sq = ctx.sq;
  var action = cell(c, sq.indexOf('action'));
  var kind = sideOf(action);
  var al = action.toLowerCase();
  var date = parseDate(cell(c, sq.indexOf('time')), ctx.order);
  if (!date) return { skip: 'no date it could read' };
  var isin = normIsin(cell(c, sq.indexOf('isin'))), ticker = normTicker(cell(c, sq.indexOf('ticker'))), name = cell(c, sq.indexOf('name'));
  var qty = num(c, sq.indexOf('noofshares'), ctx);
  if (/stock split (open|close)/.test(al)) {
    var key = date + '|' + (isin || ticker);
    var sp = ctx.splits[key] || (ctx.splits[key] = { date: date, isin: isin, ticker: ticker, name: name });
    sp[/open/.test(al) ? 'open' : 'close'] = Math.abs(qty || 0);
    if (/open/.test(al)) sp.line = line;
    return null;
  }
  if (kind === 'dividend') {
    var dv = num(c, sq.indexOf('total') >= 0 ? sq.indexOf('total') : sq.indexOf('totalgbp'), ctx);
    return newTxn({ kind: 'dividend', date: date, isin: isin, ticker: ticker, name: name, gbpGross: dv === null ? 0 : Math.abs(dv), qty: 0 });
  }
  if (kind === 'cash' || !action) return { cash: true };
  if (kind !== 'buy' && kind !== 'sell') return { skip: 'action "' + action + '" is not a buy or sell' };
  if (!qty) return { skip: 'no number of shares' };
  var priceI = sq.indexOf('priceshare') >= 0 ? sq.indexOf('priceshare') : sq.indexOf('pricepershare');
  var pccyI = sq.indexOf('currencypriceshare') >= 0 ? sq.indexOf('currencypriceshare') : sq.indexOf('currencypricepershare');
  var price = num(c, priceI, ctx), pccy = cell(c, pccyI).toUpperCase() || 'GBP';
  var fx = num(c, sq.indexOf('exchangerate'), ctx);
  var fees = 0;
  ['stampdutyreservetax', 'stampduty', 'currencyconversionfee', 'transactionfee', 'finrafee', 'frenchtransactiontax', 'ptmlevy'].forEach(function (f) {
    var v = num(c, sq.indexOf(f), ctx); if (v) fees += Math.abs(v);
  });
  // Newer exports have Total and Currency (Total); older ones have Total (GBP).
  var totI = sq.indexOf('total') >= 0 ? sq.indexOf('total') : sq.indexOf('totalgbp');
  var total = num(c, totI, ctx), tccy = sq.indexOf('total') >= 0 ? (cell(c, sq.indexOf('currencytotal')).toUpperCase() || 'GBP') : 'GBP';
  var t = newTxn({ kind: kind, date: date, time: timePart(cell(c, sq.indexOf('time'))), isin: isin, ticker: ticker, name: name, qty: Math.abs(qty),
    ref: cell(c, sq.indexOf('id')), note: action });
  // The broker's own result on a sale, kept to compare with the figure worked out here.
  var bres = kind === 'sell' ? num(c, sq.indexOf('result'), ctx) : null;
  if (bres !== null) { t.broker = bres; t.brokerCcy = cell(c, sq.indexOf('currencyresult')).toUpperCase() || 'GBP'; }
  if (pccy === 'GBX' || pccy === 'GBP') { t.ccy = 'GBP'; t.price = pccy === 'GBP' ? price : (price === null ? null : price / 100); }
  else { t.ccy = pccy; t.price = price; }
  if (total !== null && tccy === 'GBP') {
    t.gbpFees = r2(fees);
    t.gbpGross = r2(kind === 'buy' ? Math.abs(total) - fees : Math.abs(total) + fees);
    t.fx = fx;
  } else if (price !== null) {
    t.gross = Math.abs(qty) * t.price; t.fees = fees;
    if (t.ccy === 'GBP') { t.gbpGross = r2(t.gross); t.gbpFees = r2(fees); }
    else if (fx) { t.gbpGross = r2(t.gross / fx); t.gbpFees = r2(fees); t.fx = fx; }
    else { t.gbpFees = r2(fees); }
  } else return { skip: 'no price or total' };
  return t;
}
function finishSplits(ctx, res) {
  Object.keys(ctx.splits).forEach(function (k) {
    var s = ctx.splits[k];
    if (s.open && s.close) {
      res.txns.push(newTxn({ kind: 'split', date: s.date, isin: s.isin, ticker: s.ticker, name: s.name, ratio: s.open / s.close, file: res.name, line: s.line || 0, id: res.name + '#split-' + k,
        note: 'Stock split: ' + fmtQty(s.close) + ' shares became ' + fmtQty(s.open) }));
    } else res.notes.push('A stock split on ' + shortDate(s.date) + ' (' + (s.ticker || s.isin) + ') has only one of its two lines; add the split by hand under Corrections.');
  });
}

// ---- Freetrade style --------------------------------------------------------
function rowFreetrade(c, ctx) {
  var sq = ctx.sq, type = cell(c, sq.indexOf('type')).toUpperCase();
  var date = parseDate(cell(c, sq.indexOf('timestamp')), ctx.order);
  if (!date) return { skip: 'no date it could read' };
  var isin = normIsin(cell(c, sq.indexOf('isin'))), ticker = normTicker(cell(c, sq.indexOf('ticker'))), name = cell(c, sq.indexOf('title'));
  if (/DIVIDEND/.test(type)) {
    var dv = num(c, sq.indexOf('totalamount'), ctx);
    return newTxn({ kind: 'dividend', date: date, isin: isin, ticker: ticker, name: name, gbpGross: Math.abs(dv || 0) });
  }
  if (type && !/ORDER|TRADE/.test(type)) return { cash: true };
  var side = sideOf(cell(c, sq.indexOf('buysell')));
  if (side !== 'buy' && side !== 'sell') return { skip: 'no BUY or SELL' };
  var qty = num(c, sq.indexOf('quantity'), ctx);
  if (!qty) return { skip: 'no quantity' };
  var price = num(c, sq.indexOf('pricepershareinaccountcurrency'), ctx);
  var total = num(c, sq.indexOf('totalamount'), ctx);
  var fees = 0;
  ['stampduty', 'fxfeeamount'].forEach(function (f) { var v = num(c, sq.indexOf(f), ctx); if (v) fees += Math.abs(v); });
  var t = newTxn({ kind: side, date: date, time: timePart(cell(c, sq.indexOf('timestamp'))), isin: isin, ticker: ticker, name: name, qty: Math.abs(qty),
    ref: cell(c, sq.indexOf('orderid')), price: price });
  if (price !== null) t.gbpGross = r2(Math.abs(qty) * price);
  else if (total !== null) t.gbpGross = r2(side === 'buy' ? Math.abs(total) - fees : Math.abs(total) + fees);
  else return { skip: 'no price or total' };
  t.gbpFees = r2(fees);
  return t;
}

// ---- Hargreaves Lansdown style: prices in pence, the trade in the description
function rowHL(c, ctx) {
  var sq = ctx.sq;
  var date = parseDate(cell(c, sq.indexOf('tradedate')), ctx.order) || parseDate(cell(c, ctx.col('date')), ctx.order);
  if (!date) return { skip: 'no date it could read' };
  var desc = cell(c, sq.indexOf('description'));
  var m = /^(bought|purchase|buy|sold|sale|sell)\s+([\d,.]+)\s+(.*)$/i.exec(desc);
  if (!m) {
    if (/dividend|distribution/i.test(desc)) { var dv = num(c, hasAny(sq, ['value£']) ? sq.indexOf('value£') : sq.indexOf('value'), ctx); return newTxn({ kind: 'dividend', date: date, name: desc.replace(/^(dividend|distribution)\s*(on|from)?\s*/i, ''), gbpGross: Math.abs(dv || 0) }); }
    return { cash: true };
  }
  var side = /^(bought|purchase|buy)/i.test(m[1]) ? 'buy' : 'sell';
  var qty = parseAmount(m[2]) || num(c, sq.indexOf('quantity'), ctx);
  var name = m[3].replace(/\s+@\s*[\d.,]+p?$/i, '').replace(/\s+(ordinary|ord|common|units?)\b.*$/i, '');
  var unitP = num(c, sq.indexOf('unitcostp'), ctx);
  var val = num(c, sq.indexOf('value£') >= 0 ? sq.indexOf('value£') : sq.indexOf('value'), ctx);
  if (!qty) return { skip: 'no quantity in "' + desc + '"' };
  var t = newTxn({ kind: side, date: date, name: name, qty: Math.abs(qty), ref: cell(c, sq.indexOf('reference')), price: unitP !== null ? unitP / 100 : null, note: desc });
  if (val !== null) { t.gbpGross = r2(Math.abs(val)); t.gbpFees = 0; t.feesIncluded = true; }
  else if (unitP !== null) { t.gbpGross = r2(Math.abs(qty) * unitP / 100); t.gbpFees = 0; }
  else return { skip: 'no value or unit cost' };
  return t;
}

// ---- Share plan (RSU releases, ESPP purchases, sales) ----------------------
function rowEquity(c, ctx) {
  var col = ctx.col, sq = ctx.sq;
  var date = parseDate(cell(c, col('date')), ctx.order);
  if (!date) return { skip: 'no date it could read' };
  var action = cell(c, col('side')), kind = sideOf(action);
  if (kind === 'buy' && /^purchase$/i.test(action)) kind = 'espp';
  // Plan histories describe the event, not the company, so the ticker names the holding.
  var ticker = normTicker(cell(c, col('asset'))), name = ticker;
  if (kind === 'ignore' || kind === 'cash' || kind === 'dividend') return { cash: true };
  var qty = num(c, col('qty'), ctx);
  if (!qty) return { skip: 'no quantity' };
  var fmvI = findCol(ctx.headers, 'fmv'), fmvRaw = cell(c, fmvI);
  var fmv = parseAmount(fmvRaw), price = num(c, col('price'), ctx);
  var ccy = (cell(c, col('priceCcy')) || amountCcy(fmvRaw) || amountCcy(cell(c, col('price'))) || 'USD').toUpperCase();
  var fees = 0; findCols(ctx.headers, 'fees').forEach(function (i) { var v = num(c, i, ctx); if (v) fees += Math.abs(v); });
  var t = newTxn({ date: date, ticker: ticker, name: name, qty: Math.abs(qty), ccy: ccy, ref: cell(c, col('id')), note: action });
  if (kind === 'vest' || kind === 'espp') {
    var mv = fmv !== null ? fmv : price;
    if (mv === null) return { skip: 'no market value for this ' + (kind === 'vest' ? 'release' : 'purchase') };
    t.kind = 'buy'; t.sub = kind; t.price = mv; t.gross = Math.abs(qty) * mv; t.fees = 0;
    if (kind === 'espp' && price !== null && fmv !== null) t.note = 'ESPP purchase: paid ' + price + ' a share, market value ' + fmv + '; the cost used is the market value';
  } else if (kind === 'sell') {
    if (price === null) return { skip: 'no sale price' };
    t.kind = 'sell'; t.price = price; t.gross = Math.abs(qty) * price; t.fees = fees;
  } else if (kind === 'buy') {
    var p = price !== null ? price : fmv;
    if (p === null) return { skip: 'no price' };
    t.kind = 'buy'; t.price = p; t.gross = Math.abs(qty) * p; t.fees = fees;
  } else return { skip: 'action "' + action + '" is not a release, purchase or sale' };
  if (ccy === 'GBP') { t.gbpGross = r2(t.gross); t.gbpFees = r2(t.fees); }
  return t;
}

// ---- Coinbase style --------------------------------------------------------
function rowCoinbase(c, ctx) {
  var sq = ctx.sq;
  var date = parseDate(cell(c, sq.indexOf('timestamp')), ctx.order);
  if (!date) return { skip: 'no date it could read' };
  var type = cell(c, sq.indexOf('transactiontype')), kind = sideOf(type), tl = type.toLowerCase();
  var asset = cell(c, sq.indexOf('asset')).toUpperCase();
  var qty = num(c, sq.indexOf('quantitytransacted'), ctx);
  var pccy = (cell(c, sq.indexOf('pricecurrency')) || cell(c, sq.indexOf('spotpricecurrency')) || 'GBP').toUpperCase();
  var price = num(c, hasAny(sq, ['priceattransaction']) ? sq.indexOf('priceattransaction') : sq.indexOf('spotpriceattransaction'), ctx);
  var sub = num(c, sq.indexOf('subtotal'), ctx);
  var fees = num(c, sq.indexOf('feesandorspread'), ctx);
  var notes = cell(c, sq.indexOf('notes'));
  var ref = cell(c, sq.indexOf('id'));
  if (!asset) return { skip: 'no asset' };
  if (qty === null) return { skip: 'no quantity' };
  var gross = sub !== null ? Math.abs(sub) : (price !== null ? Math.abs(qty) * price : null);
  var base = { date: date, time: timePart(cell(c, sq.indexOf('timestamp'))), ticker: asset, name: asset, cls: 'crypto', ref: ref, ccy: pccy, price: price };
  function money(t, g, f) {
    t.gross = g; t.fees = f || 0;
    if (pccy === 'GBP') { t.gbpGross = r2(g); t.gbpFees = r2(f || 0); }
    return t;
  }
  if (/convert/.test(tl)) {
    var m = /([\d.,]+)\s+([A-Z0-9]+)\s+to\s+([\d.,]+)\s+([A-Z0-9]+)/i.exec(notes);
    if (!m) return { skip: 'a conversion without "Converted X ABC to Y XYZ" in its notes' };
    if (gross === null) return { skip: 'a conversion with no value in pounds' };
    var out = money(newTxn(Object.assign({}, base, { kind: 'sell', ticker: m[2].toUpperCase(), name: m[2].toUpperCase(), qty: parseAmount(m[1]), note: 'Converted to ' + m[4].toUpperCase() })), gross, Math.abs(fees || 0));
    var inn = money(newTxn(Object.assign({}, base, { kind: 'buy', ticker: m[4].toUpperCase(), name: m[4].toUpperCase(), qty: parseAmount(m[3]), sub: 'convert', note: 'Converted from ' + m[2].toUpperCase(), idSuffix: 'b', ref: ref ? ref + '-in' : '' })), gross, 0);
    inn.price = gross / inn.qty;
    out.price = gross / out.qty;
    return [out, inn];
  }
  if (kind === 'reward') {
    if (gross === null) return { skip: 'a reward with no value in pounds' };
    return money(newTxn(Object.assign({}, base, { kind: 'buy', sub: 'reward', qty: Math.abs(qty), note: type + ' (also income for tax)' })), gross, 0);
  }
  if (kind === 'transfer-in' || kind === 'transfer-out' || /^(send|receive|withdrawal|deposit)$/.test(tl)) {
    return newTxn(Object.assign({}, base, { kind: /receive|deposit|in$/.test(tl) || kind === 'transfer-in' ? 'transfer-in' : 'transfer-out', qty: Math.abs(qty), note: type }));
  }
  if (kind !== 'buy' && kind !== 'sell') return { skip: 'type "' + type + '" is not a buy, sell, conversion or reward' };
  if (gross === null) return { skip: 'no price or subtotal' };
  return money(newTxn(Object.assign({}, base, { kind: kind, qty: Math.abs(qty), note: type })), gross, Math.abs(fees || 0));
}

// ---- Fund distributions: accumulation income per unit, by ex-dividend date ----
// For accumulation units the income stays in the fund, is taxed as income, and is
// added to the cost of the pool, so it is not taxed again as a gain.
function rowIncome(c, ctx) {
  var sq = ctx.sq, xdI = findCol(ctx.headers, 'xd'), puI = -1;
  sq.some(function (h, i) { if (SYN.perUnit.indexOf(h) >= 0 || SYN.perUnit.indexOf(bare(h)) >= 0) { puI = i; return true; } return false; });
  var date = parseDate(cell(c, xdI), ctx.order);
  if (!date) return { skip: 'no ex-dividend date it could read' };
  var raw = cell(c, puI), amt = parseAmount(raw, { full: true, decimalComma: ctx.decimalComma });
  if (!amt || !(amt.value > 0)) return { skip: 'no amount per unit' };
  var pence = amt.pence || /pence|\(p\)|p$/i.test(clean(ctx.headers[puI])) || ccyInHeader(ctx.headers[puI]) === 'GBX';
  var type = cell(c, findCol(ctx.headers, 'side'));
  if (type && /\binc(ome)?\b(?!.*acc)/i.test(type) && !/acc/i.test(type)) return { cash: true };
  var isin = normIsin(cell(c, findCol(ctx.headers, 'isin'))), tk = cell(c, findCol(ctx.headers, 'asset')), nm = cell(c, findCol(ctx.headers, 'name'));
  if (!isin && normIsin(tk)) { isin = normIsin(tk); tk = ''; }
  if (/\s/.test(tk) && tk.length > 8) { nm = nm || tk; tk = ''; }
  if (!isin && !tk && !nm) return { skip: 'no fund named' };
  return newTxn({ kind: 'income', date: date, isin: isin, ticker: normTicker(tk), name: nm || tk, perUnit: pence && !amt.pence ? amt.value / 100 : amt.value, note: 'Accumulation income' });
}

// ---- Any other layout: columns found by name, or chosen by the user --------
function rowGeneric(c, ctx) {
  var col = ctx.col;
  var dateRaw = cell(c, col('date'));
  var date = parseDate(dateRaw, ctx.order);
  if (!date) return { skip: dateRaw ? 'date "' + dateRaw + '" could not be read' : 'no date' };
  var qty = num(c, col('qty'), ctx);
  var sideRaw = cell(c, col('side'));
  var kind = col('side') >= 0 ? sideOf(sideRaw) : null;
  if (col('side') < 0 && qty !== null) kind = qty < 0 ? 'sell' : 'buy';
  if (!kind && qty !== null && qty < 0) kind = 'sell';
  var isin = normIsin(cell(c, col('isin')));
  var tickerRaw = cell(c, col('asset'));
  // A 'ticker' column holding several words is really a name (HARBOUR RAIL PLC ORD 10P).
  var wordy = /\s/.test(tickerRaw) && tickerRaw.length > 8;
  var ticker = wordy ? '' : normTicker(tickerRaw), name = cell(c, col('name')) || tickerRaw;
  if (!isin && normIsin(tickerRaw)) { isin = normIsin(tickerRaw); ticker = ''; }
  if (!isin && !ticker && !name) return { skip: 'no ticker, ISIN or name' };
  if (kind === 'cash' || kind === 'ignore') return { cash: true };
  if (kind === 'dividend') {
    var dv = num(c, col('total'), ctx);
    return newTxn({ kind: 'dividend', date: date, isin: isin, ticker: ticker, name: name, gbpGross: Math.abs(dv || 0) });
  }
  if (kind === 'income') {
    var ia = parseAmount(cell(c, col('total')), { decimalComma: ctx.decimalComma });
    if (!(Math.abs(ia || 0) > 0)) return { skip: 'income added to cost needs an amount in pounds' };
    return newTxn({ kind: 'income', date: date, isin: isin, ticker: ticker, name: name, amount: r2(Math.abs(ia)), note: sideRaw });
  }
  if (kind === 'split') {
    var ratioRaw = cell(c, col('ratio')) || cell(c, col('qty'));
    var rm = /^([\d.]+)\s*(?:[:\/]|for)\s*([\d.]+)$/i.exec(ratioRaw);
    var ratio = rm ? parseFloat(rm[1]) / parseFloat(rm[2]) : parseAmount(ratioRaw);
    if (!ratio || ratio <= 0) return { skip: 'a split without a ratio such as 4:1' };
    return newTxn({ kind: 'split', date: date, isin: isin, ticker: ticker, name: name, ratio: ratio, note: 'Split ' + ratioRaw });
  }
  if (kind === 'vest' || kind === 'espp' || kind === 'reward') { var sub = kind; kind = 'buy'; }
  if (kind === 'transfer-in' || kind === 'transfer-out') return newTxn({ kind: kind, date: date, isin: isin, ticker: ticker, name: name, qty: Math.abs(qty || 0), note: sideRaw });
  if (kind !== 'buy' && kind !== 'sell') return { skip: sideRaw ? '"' + sideRaw + '" is not a buy or sell' : 'no buy or sell' };
  if (!qty) return { skip: 'no quantity' };
  var priceRaw = cell(c, col('price'));
  var pr = parseAmount(priceRaw, { full: true, decimalComma: ctx.decimalComma });
  var price = pr ? pr.value : null;
  var priceI = col('price');
  var ccyCol = cell(c, col('priceCcy')).toUpperCase() || ccyAfter(c, ctx.headers, priceI) || ccyInHeader(ctx.headers[priceI] || '');
  var ccy = ccyCol || (pr && pr.ccy) || 'GBP';
  if (ccy === 'GBX') { ccy = 'GBP'; if (price !== null && !(pr && pr.pence)) price = price / 100; }
  if (pr && pr.pence) ccy = 'GBP';
  // Fee columns are in pounds when their name says so, otherwise in the trade's currency.
  var fees = 0, feesGbp = 0;
  var feeCols = ctx.mapping.fees ? [ctx.headers.indexOf(ctx.mapping.fees)] : ctx.cols('fees');
  feeCols.forEach(function (i) {
    var v = num(c, i, ctx); if (!v) return;
    var fc = ccyAfter(c, ctx.headers, i) || ccyInHeader(ctx.headers[i] || '');
    if (fc === 'GBP' || (!fc && ccy === 'GBP')) feesGbp += Math.abs(v); else fees += Math.abs(v);
  });
  var fx = num(c, col('fx'), ctx);
  var totI = col('total'), tot = parseAmount(cell(c, totI), { full: true, decimalComma: ctx.decimalComma });
  if (tot && !tot.ccy) tot.ccy = ccyAfter(c, ctx.headers, totI) || ccyInHeader(ctx.headers[totI] || '') || null;
  var totGbp = tot && (tot.ccy === 'GBP' || (!tot.ccy && ccy === 'GBP')) ? Math.abs(tot.value) : null;
  var t = newTxn({ kind: kind, sub: sub || '', date: date, time: timePart(dateRaw), isin: isin, ticker: ticker, name: name, qty: Math.abs(qty), price: price, ccy: ccy,
    ref: cell(c, col('id')), cls: looksCrypto(ticker) ? 'crypto' : 'share', note: sideRaw });
  var acct = cell(c, col('account'));
  if (acct) t.accountRaw = acct;
  var resI = col('result');
  if (kind === 'sell' && resI >= 0 && cell(c, resI) !== '') {
    var rr = parseAmount(cell(c, resI), { full: true, decimalComma: ctx.decimalComma });
    if (rr) { t.broker = rr.value; t.brokerCcy = rr.ccy || ccyAfter(c, ctx.headers, resI) || ccyInHeader(ctx.headers[resI]) || 'GBP'; }
  }
  if (price !== null && ccy === 'GBP') {
    t.gross = Math.abs(qty) * price; t.gbpGross = r2(t.gross); t.gbpFees = r2(feesGbp);
  } else if (price !== null && fx) {
    t.gross = Math.abs(qty) * price; t.fx = fx; t.gbpGross = r2(t.gross / fx); t.gbpFees = r2(feesGbp + fees / fx);
  } else if (totGbp !== null) {
    // A total in pounds already has the exchange rate in it: for a buy it includes fees, for a sale fees are taken off.
    var allFees = feesGbp + (fees && price ? fees * totGbp / (Math.abs(qty) * price) : fees);
    t.gbpFees = r2(allFees);
    t.gbpGross = r2(kind === 'buy' ? totGbp - allFees : totGbp + allFees);
    if (price) t.gross = Math.abs(qty) * price;
  } else if (price !== null) {
    // Priced in another currency with no rate in the file: converted later at the day's rate.
    t.gross = Math.abs(qty) * price; t.fees = fees; t.feesGbp = feesGbp; t.gbpFees = null;
  } else if (tot) {
    t.ccy = tot.ccy || ccy; t.gross = Math.abs(tot.value); t.fees = fees;
  } else return { skip: 'no price or total' };
  if (t.gbpGross !== null && t.gbpGross < 0) return { skip: 'fees are larger than the total' };
  return t;
}

// ---- Interactive Brokers activity statement (sections in one CSV) ---------
function readIbkr(name, text, opts, res) {
  var parsed = parseCSV(text, ',');
  res.layout = 'ibkr'; res.layoutLabel = LAYOUTS.ibkr.label; res.kind = 'trades';
  var heads = {}, info = {}, splits = [];
  parsed.rows.forEach(function (r) {
    var c = r.cells, sec = clean(c[0]), what = clean(c[1]);
    if (what === 'Header') { heads[sec] = c.slice(2).map(clean); return; }
    if (what !== 'Data') return;
    var h = heads[sec] || [];
    var get = function (n) { var i = h.indexOf(n); return i >= 0 ? clean(c[i + 2]) : ''; };
    if (sec === 'Statement' && /period/i.test(c[2])) {
      var pm = /^(.+?)\s+-\s+(.+)$/.exec(clean(c[3]));
      if (pm && parseDate(pm[1]) && parseDate(pm[2])) res.span = { from: parseDate(pm[1]), to: parseDate(pm[2]) };
      return;
    }
    if (sec === 'Account Information') {
      if (/account type/i.test(c[2])) res.accountHint = clean(c[3]);
      return;
    }
    if (sec === 'Financial Instrument Information') {
      var sym = get('Symbol'); if (sym) info[sym] = { name: get('Description'), isin: normIsin(get('Security ID')) };
      return;
    }
    if (sec === 'Corporate Actions') {
      var d = get('Description'), m = /^([A-Z0-9.]+)\(([A-Z0-9]{12})\)\s+Split\s+(\d+(?:\.\d+)?)\s+for\s+(\d+(?:\.\d+)?)/i.exec(d);
      if (m) splits.push({ line: r.line, date: parseDate(get('Date/Time') || get('Report Date'), 'dmy'), ticker: m[1], isin: normIsin(m[2]), ratio: parseFloat(m[3]) / parseFloat(m[4]), text: d });
      else if (d) res.notes.push('A corporate action it does not handle was left out: ' + d.slice(0, 80));
      return;
    }
    if (sec !== 'Trades') return;
    res.rows++;
    var disc = get('DataDiscriminator');
    if (disc && !/^(Order|Trade)$/i.test(disc)) { res.rows--; return; }
    var cat = get('Asset Category');
    if (/forex|cash/i.test(cat)) { res.cash++; return; }
    if (/option|future|warrant|bond/i.test(cat)) { res.skipped.push({ line: r.line, reason: cat + ' are not handled (shares, funds and crypto only)', raw: c.join(', ').slice(0, 120) }); return; }
    var date = parseDate(get('Date/Time'), 'dmy');
    var q = parseAmount(get('Quantity')), p = parseAmount(get('T. Price')), fee = parseAmount(get('Comm/Fee')) || 0, ccy = get('Currency').toUpperCase() || 'USD';
    if (!date || !q || p === null) { res.skipped.push({ line: r.line, reason: !date ? 'no date it could read' : 'no quantity or price', raw: c.join(', ').slice(0, 120) }); return; }
    var sym = get('Symbol');
    var t = newTxn({ kind: q > 0 ? 'buy' : 'sell', date: date, time: timePart(get('Date/Time')), ticker: normTicker(sym), qty: Math.abs(q), price: p, ccy: ccy,
      gross: Math.abs(q) * p, fees: Math.abs(fee), cls: /crypto/i.test(cat) ? 'crypto' : 'share', file: name, line: r.line, id: name + '#' + r.line });
    if (ccy === 'GBP') { t.gbpGross = r2(t.gross); t.gbpFees = r2(t.fees); }
    t._sym = sym;
    var rpl = q < 0 ? parseAmount(get('Realized P/L')) : null;
    if (rpl !== null) { t.broker = rpl; t.brokerCcy = ccy; }
    res.txns.push(t);
  });
  res.txns.forEach(function (t) { var i = info[t._sym]; if (i) { t.name = i.name; t.isin = i.isin; } delete t._sym; });
  splits.forEach(function (s) {
    if (!s.date) return;
    res.txns.push(newTxn({ kind: 'split', date: s.date, ticker: normTicker(s.ticker), isin: s.isin, ratio: s.ratio, file: name, line: s.line, id: name + '#' + s.line, note: s.text.slice(0, 80) }));
  });
  res.account = accountFor(res, name, null);
  res.txns.forEach(function (t) { t.account = res.account.label; });
  if (!res.txns.length) res.error = 'No share trades found in the Trades section.';
  return res;
}

// ---- Exchange rates --------------------------------------------------------
var BOE_CODES = { US: 'USD', ER: 'EUR', JY: 'JPY', SF: 'CHF', CD: 'CAD', AD: 'AUD', ND: 'NZD', SK: 'SEK', DK: 'DKK', NK: 'NOK', HD: 'HKD', SG: 'SGD', IN: 'INR', CY: 'CNY', ZR: 'ZAR' };
var CCY_WORDS = [[/us\s*\$|dollar.*us|\busd\b/i, 'USD'], [/euro|\beur\b/i, 'EUR'], [/yen|\bjpy\b/i, 'JPY'], [/swiss|\bchf\b/i, 'CHF'], [/canad|\bcad\b/i, 'CAD'],
  [/austral|\baud\b/i, 'AUD'], [/hong kong|\bhkd\b/i, 'HKD'], [/singapore|\bsgd\b/i, 'SGD'], [/swedish|\bsek\b/i, 'SEK'], [/danish|\bdkk\b/i, 'DKK'], [/norweg|\bnok\b/i, 'NOK']];
function ccyFromHeader(h) {
  var m = /XUDL([A-Z]{2})S/i.exec(h);
  if (m && BOE_CODES[m[1].toUpperCase()]) return BOE_CODES[m[1].toUpperCase()];
  for (var i = 0; i < CCY_WORDS.length; i++) if (CCY_WORDS[i][0].test(h)) return CCY_WORDS[i][1];
  if (/^[A-Z]{3}$/.test(clean(h)) && clean(h) !== 'GBP') return clean(h);
  return null;
}
function readRates(res, headers, body) {
  res.kind = 'rates';
  var sq = headers.map(squash), rates = {}, n = 0;
  function add(ccy, from, to, rate) { if (!ccy || !from || !(rate > 0)) return false; (rates[ccy] = rates[ccy] || []).push({ from: from, to: to || '', rate: rate }); n++; return true; }
  var ccyCol = sq.indexOf('currencycode') >= 0 ? sq.indexOf('currencycode') : (sq.indexOf('ccy') >= 0 ? sq.indexOf('ccy') : sq.indexOf('currency'));
  var rateCol = -1;
  ['currencyunitsper£1', 'unitsper£1', 'currencyunitsperpound', 'rate', 'exchangerate', 'spotrate'].some(function (k) { rateCol = sq.indexOf(k); return rateCol >= 0; });
  var dateCol = sq.indexOf('date'), startCol = sq.indexOf('startdate'), endCol = sq.indexOf('enddate'), periodCol = sq.indexOf('period');
  var long = ccyCol >= 0 && rateCol >= 0;
  var dates = body.map(function (r) { return r.cells[dateCol >= 0 ? dateCol : (startCol >= 0 ? startCol : 0)]; });
  var ord = decideOrder(dates, null).order;
  body.forEach(function (r) {
    if (isBlankRow(r.cells)) return;
    res.rows++;
    var c = r.cells;
    if (long) {
      var ccy = clean(c[ccyCol]).toUpperCase(), rate = parseAmount(c[rateCol]);
      var from = parseDate(cell(c, startCol >= 0 ? startCol : (dateCol >= 0 ? dateCol : periodCol)), ord), to = endCol >= 0 ? parseDate(cell(c, endCol), ord) : '';
      if (from && !to && (startCol < 0 && dateCol < 0)) to = monthEnd(from);
      if (!add(/^[A-Z]{3}$/.test(ccy) ? ccy : ccyFromHeader(ccy), from, to, rate)) res.skipped.push({ line: r.line, reason: 'no currency, date or rate it could read', raw: c.join(', ').slice(0, 100) });
      return;
    }
    var d = parseDate(cell(c, dateCol >= 0 ? dateCol : 0), ord);
    if (!d) { res.skipped.push({ line: r.line, reason: 'no date it could read', raw: c.join(', ').slice(0, 100) }); return; }
    headers.forEach(function (h, i) {
      if (i === (dateCol >= 0 ? dateCol : 0)) return;
      var ccy = ccyFromHeader(h), v = parseAmount(c[i]);
      if (ccy && v) add(ccy, d, '', v);
    });
  });
  Object.keys(rates).forEach(function (k) { rates[k].sort(function (a, b) { return a.from < b.from ? -1 : a.from > b.from ? 1 : 0; }); });
  res.rates = rates;
  res.rateCount = n;
  res.currencies = Object.keys(rates);
  if (!n) res.error = 'No exchange rates could be read. Expected a Bank of England download (DATE and XUDLUSS columns), HMRC monthly rates, or Date, Currency, Rate.';
  return res;
}
function monthEnd(iso) { var y = +iso.slice(0, 4), m = +iso.slice(5, 7); return isoFromDayNum(dayNum(ymd(m === 12 ? y + 1 : y, m === 12 ? 1 : m + 1, 1)) - 1); }

// ---- Price list: today's prices, used to plan sales (not part of the gains) -------
function readPrices(res, headers, body) {
  res.kind = 'prices';
  var assetI = findCol(headers, 'asset'), isinI = findCol(headers, 'isin'), nameI = findCol(headers, 'name'), priceI = findCol(headers, 'price');
  var hc = ccyInHeader(headers[priceI] || ''), pence = hc === 'GBX', ccyI = findCol(headers, 'priceCcy'), list = [];
  body.forEach(function (r) {
    if (isBlankRow(r.cells)) return;
    res.rows++;
    var c = r.cells, pr = parseAmount(c[priceI], { full: true });
    if (!pr || !(pr.value > 0)) { res.skipped.push({ line: r.line, reason: 'no price it could read', raw: c.join(', ').slice(0, 100) }); return; }
    // Planning works in pounds: a price in another currency is left out rather than misread.
    var ccy = (cell(c, ccyI).toUpperCase() || pr.ccy || (hc === 'GBX' ? 'GBP' : hc) || 'GBP');
    if (ccy !== 'GBP' && ccy !== 'GBX') { res.skipped.push({ line: r.line, reason: 'the price is in ' + ccy + ': give prices in pounds', raw: c.join(', ').slice(0, 100) }); return; }
    var rowPence = pence || ccy === 'GBX';
    var isin = normIsin(cell(c, isinI)), tk = cell(c, assetI), nm = cell(c, nameI);
    if (!isin && normIsin(tk)) { isin = normIsin(tk); tk = ''; }
    list.push({ isin: isin, ticker: normTicker(tk), name: nm, price: rowPence || pr.pence ? (pr.pence ? pr.value : pr.value / 100) : pr.value });
  });
  res.prices = list;
  res.notes.push('A price list: used for planning sales, not for the gains.');
  if (!list.length) res.error = 'No prices could be read.';
  return res;
}

// ---- Holdings statement: what the broker says you hold --------------------
function readHoldings(res, headers, body, opts) {
  res.kind = 'holdings';
  var assetI = findCol(headers, 'asset'), isinI = findCol(headers, 'isin'), nameI = findCol(headers, 'name'), qtyI = findCol(headers, 'qty');
  var dateI = findCol(headers, 'asAt'); if (dateI < 0) dateI = findCol(headers, 'date');
  var list = [], dates = [];
  body.forEach(function (r) {
    if (isBlankRow(r.cells)) return;
    res.rows++;
    var c = r.cells, q = parseAmount(c[qtyI]);
    var first = clean(c[0]).toLowerCase();
    if (/^(total|cash|grand total)/.test(first)) return;
    if (q === null) { res.skipped.push({ line: r.line, reason: 'no quantity it could read', raw: c.join(', ').slice(0, 100) }); return; }
    var isin = normIsin(cell(c, isinI)), tk = cell(c, assetI), nm = cell(c, nameI);
    if (!isin && normIsin(tk)) { isin = normIsin(tk); tk = ''; }
    if (/\s/.test(tk) && tk.length > 8) { nm = nm || tk; tk = ''; }
    list.push({ line: r.line, isin: isin, ticker: normTicker(tk), name: nm, qty: q });
    if (dateI >= 0) { var d = parseDate(cell(c, dateI), 'dmy'); if (d) dates.push(d); }
  });
  var m = /(\d{4}-\d{2}-\d{2})/.exec(res.name);
  res.statementDate = dates.length ? dates.sort().pop() : (m ? m[1] : '');
  res.holdings = list;
  res.account = accountFor(res, res.name, null);
  if (!list.length) res.error = 'No holdings could be read.';
  return res;
}
