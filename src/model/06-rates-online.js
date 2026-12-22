// ---- Daily rates from the Bank of England, asked for only when the button is pressed ----
// Frankfurter (frankfurter.dev) passes on the Bank's own daily spot rates. The request holds
// a currency code and whole calendar years, never a trade. The answer becomes an ordinary
// rates file, so it is saved with the project and read like one you downloaded yourself.
var RATES_HOST = 'https://api.frankfurter.dev/v2/rates';
function ratesRequest(ccy, dates, today) {
  ccy = clean(ccy).toUpperCase();
  var ds = (dates || []).filter(function (d) { return /^\d{4}-\d\d-\d\d$/.test(d) && d <= today; }).sort();
  if (!/^[A-Z]{3}$/.test(ccy) || ccy === 'GBP' || !ds.length) return null;
  var y1 = ds[0].slice(0, 4), y2 = ds[ds.length - 1].slice(0, 4);
  // From a week before New Year, so the first trades of January have a rate to fall back on.
  var from = addDays(y1 + '-01-01', -10), to = y2 + '-12-31' > today ? today : y2 + '-12-31';
  return { ccy: ccy, from: from, to: to, years: y1 === y2 ? y1 : y1 + ' to ' + y2,
    url: RATES_HOST + '?from=' + from + '&to=' + to + '&base=GBP&quotes=' + ccy + '&providers=boe',
    name: 'bank-of-england-' + ccy + '-' + (y1 === y2 ? y1 : y1 + '-' + y2) + '.csv' };
}
function ratesAnswer(req, data) {
  var rows = (Array.isArray(data) ? data : []).filter(function (r) {
    return r && r.base === 'GBP' && r.quote === req.ccy && /^\d{4}-\d\d-\d\d$/.test(r.date) && typeof r.rate === 'number' && r.rate > 0 && isFinite(r.rate);
  });
  if (!rows.length) return null;
  rows.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
  return { name: req.name, count: rows.length, text: 'Date,Currency,Rate\n' + rows.map(function (r) { return r.date + ',' + r.quote + ',' + r.rate; }).join('\n') + '\n' };
}
