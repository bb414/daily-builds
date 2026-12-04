// ---------------------------------------------------------------------------
// 07 Things to take away: CSVs, a plain-text summary, calendar reminders,
// the template and the project file.
// ---------------------------------------------------------------------------

function csvCell(v, text) {
  if (v === null || v === undefined) return '';
  var s = typeof v === 'number' ? String(v) : String(v);
  // Guard against spreadsheet formulas in text, but leave plain numbers alone.
  if (text && /^[=+@\-\t]/.test(s) && typeof v !== 'number' && !/^-?\d+(\.\d+)?$/.test(s)) s = "'" + s;
  return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function toCSV(header, rows) {
  var out = [header.map(function (h) { return csvCell(h, true); }).join(',')];
  rows.forEach(function (r) { out.push(r.map(function (v) { return csvCell(typeof v === 'number' ? num2(v) : v, typeof v !== 'number'); }).join(',')); });
  return out.join('\r\n') + '\r\n';
}
function num2(v) { return (Math.round(v * 100) / 100).toFixed(2); }
function numQ(v) { return fmtQty(v).replace(/,/g, ''); }

function computationCSV(disposals, year) {
  var rows = [];
  disposals.filter(function (d) { return !year || d.taxYear === year; }).forEach(function (d) {
    var first = true;
    var ms = d.matches.length ? d.matches : [{ rule: '', date: '', qty: 0, cost: 0 }];
    ms.forEach(function (m) {
      rows.push([String(d.n), d.assetName, d.ticker || '', d.cls === 'crypto' ? 'Cryptoasset' : 'Listed share or fund', d.date, d.taxYear,
        first ? numQ(d.qty) : '', first ? d.proceeds : '', first ? d.fees : '', RULE_LABEL[m.rule] || '', m.date || '', numQ(m.qty), m.cost,
        first ? d.allowable : '', first ? d.gain : '', first && d.short ? numQ(d.short) : '', first ? d.accounts.join('; ') : '', first && d.broker !== null && d.broker !== undefined ? d.broker : '']);
      first = false;
    });
  });
  return toCSV(['Sale', 'Holding', 'Ticker', 'Type', 'Date sold', 'Tax year', 'Quantity sold', 'Proceeds (GBP)', 'Disposal costs (GBP)', 'Matched by', 'Bought on',
    'Quantity matched', 'Cost of shares matched (GBP)', 'Allowable costs (GBP)', 'Gain or loss (GBP)', 'Quantity not matched', 'Accounts', "Broker's own figure (GBP)"], rows);
}

var LEDGER_WHAT = { buy: 'Bought', opening: 'Opening position', vest: 'Share-plan release', espp: 'ESPP purchase', reward: 'Reward received', convert: 'Received in a conversion', sell: 'Sold', split: 'Split',
  exchange: 'Share exchange', income: 'Accumulation income added to cost' };
function poolCSV(matchRes) {
  var rows = [];
  Object.keys(matchRes.byAsset).forEach(function (k) {
    var r = matchRes.byAsset[k];
    r.ledger.forEach(function (e) {
      var note = e.note || '';
      if (e.used && e.used.length) note = e.used.map(function (u) { return fmtQty(u.qty) + ' matched with the sale on ' + u.date + ' (' + RULE_LABEL[u.rule].toLowerCase() + ')'; }).join('; ');
      if (e.what === 'sell' && e.matches) note = e.matches.map(function (m) { return fmtQty(m.qty) + ' ' + RULE_LABEL[m.rule].toLowerCase() + (m.date ? ' (' + m.date + ')' : ''); }).join('; ') + (e.short ? '; ' + fmtQty(e.short) + ' not matched' : '');
      rows.push([r.asset.name, r.asset.ticker || '', e.date, LEDGER_WHAT[e.what] || e.what, numQ(e.what === 'sell' ? -e.soldQty : (e.boughtQty || 0)),
        numQ(e.qty), e.cost, numQ(e.poolQty), r2(e.poolCost), e.poolQty > EPS ? r2(e.poolCost / e.poolQty) : 0, note]);
    });
  });
  return toCSV(['Holding', 'Ticker', 'Date', 'Event', 'Quantity in the trade', 'Change to the pool (quantity)', 'Change to the pool (GBP)', 'Pool quantity', 'Pool cost (GBP)', 'Average cost (GBP)', 'Notes'], rows);
}

function ledgerCSV(ledger, matchRes) {
  var rows = [], incomeAmt = {};
  if (matchRes) Object.keys(matchRes.byAsset).forEach(function (k) { matchRes.byAsset[k].ledger.forEach(function (e) { if (e.what === 'income' && e.txns) incomeAmt[e.txns[0]] = e.cost; }); });
  ledger.trades.forEach(function (t) {
    var a = ledger.assets[t.asset] || {};
    if (t.kind === 'income') {
      var amt = t.amount !== null && t.amount !== undefined ? t.amount : incomeAmt[t.id];
      if (amt) rows.push([t.date, 'Income added to cost', a.ticker || '', a.isin || '', a.name || t.name, '', '', r2(amt), '', '', '', t.file + (t.line ? ' line ' + t.line : '')]);
      return;
    }
    if (t.sub === 'exchange' && near(t.ratio, 1)) return;
    rows.push([t.date, t.kind === 'split' ? 'Split' : (t.kind === 'buy' ? (t.sub === 'vest' ? 'Vest' : t.sub === 'reward' ? 'Reward' : 'Buy') : 'Sell'), a.ticker || t.ticker || '', a.isin || t.isin || '', a.name || t.name,
      t.kind === 'split' ? '' : numQ(t.qty), t.kind === 'split' ? '' : (t.qty > 0 ? (t.gbpGross / t.qty).toFixed(8).replace(/0+$/, '').replace(/\.$/, '') : ''), t.kind === 'split' ? '' : t.gbpGross, t.kind === 'split' ? '' : t.gbpFees,
      t.kind === 'split' ? fmtQty(t.ratio) + ':1' : '', t.account || '', t.file + (t.line ? ' line ' + t.line : '')]);
  });
  return toCSV(['Date', 'Type', 'Ticker', 'ISIN', 'Name', 'Quantity', 'Price (GBP)', 'Total (GBP)', 'Fees (GBP)', 'Ratio', 'Account', 'Source'], rows);
}

function templateCSV() {
  return toCSV(['Date', 'Type', 'Ticker', 'ISIN', 'Name', 'Quantity', 'Price', 'Currency', 'Fees', 'Ratio', 'Account'], [
    ['14/05/2025', 'Buy', 'ABCD', 'GB00B0000001', 'Example Holdings plc', '100', '4.125', 'GBP', '7.06', '', 'General account'],
    ['02/09/2025', 'Buy', 'WXYZ', '', 'Example Corp', '10', '182.40', 'USD', '1.50', '', 'General account'],
    ['11/03/2026', 'Sell', 'ABCD', 'GB00B0000001', 'Example Holdings plc', '40', '5.02', 'GBP', '5.95', '', 'General account'],
    ['20/03/2026', 'Split', 'WXYZ', '', 'Example Corp', '', '', '', '', '4:1', 'General account']
  ]);
}

function money0(v) { return fmtMoney(v, { whole: true }); }
function summaryText(run, year) {
  var y = run.years[year];
  if (!y) return '';
  var L = [];
  L.push('Capital gains for the ' + year + ' tax year (' + y.long + ')');
  L.push('Worked out with the share matching rules: same day, the next 30 days, then the Section 104 pool.');
  L.push('');
  Object.keys(y.categories).sort().reverse().forEach(function (k) {
    var c = y.categories[k];
    L.push(c.label);
    L.push('  Number of disposals: ' + c.count);
    L.push('  Disposal proceeds: ' + money0(c.whole.proceeds));
    L.push('  Allowable costs (including purchase price): ' + money0(c.whole.costs));
    L.push('  Gains in the year, before losses: ' + money0(c.whole.gains));
    L.push('  Losses in the year: ' + money0(c.whole.losses));
    L.push('');
  });
  L.push('All disposals');
  L.push('  Gains ' + fmtMoney(y.gains) + ', losses ' + fmtMoney(y.losses) + ', net ' + fmtMoney(y.net));
  L.push('  Annual exempt amount ' + money0(y.aea) + (y.bfUsed ? ', losses brought forward used ' + fmtMoney(y.bfUsed) : ''));
  L.push('  Taxable gain ' + fmtMoney(y.taxable));
  if (y.tax) L.push('  Estimated tax ' + fmtMoney(y.tax.total) + ' (' + y.tax.parts.map(function (p) { return fmtMoney(p.amount) + ' at ' + Math.round(p.rate * 100) + '%'; }).join(', ') + ')');
  if (y.cf) L.push('  Losses to carry forward ' + fmtMoney(y.cf));
  if (y.accIncome) L.push('  Accumulation fund income added to cost this year ' + fmtMoney(y.accIncome) + ' (declare it as income too)');
  if (y.rules.change) L.push('  Gains before 30 October 2024 ' + fmtMoney(y.gainsBefore) + ', from 30 October 2024 ' + fmtMoney(y.gainsAfter));
  L.push('');
  L.push('Do you need to report?');
  y.reasons.forEach(function (r) { L.push('  - ' + r.text); });
  L.push('  Online return and payment due by ' + longDate(y.deadline) + '.');
  if (y.incomplete.length) { L.push(''); L.push('Not finished:'); y.incomplete.forEach(function (t) { L.push('  - ' + t); }); }
  L.push('');
  L.push('Each disposal');
  run.match.disposals.filter(function (d) { return d.taxYear === year; }).forEach(function (d) {
    L.push('  ' + d.n + '. ' + shortDate(d.date) + '  ' + d.assetName + '  sold ' + fmtQty(d.qty) + ' for ' + fmtMoney(d.proceeds) + (d.fees ? ' (costs ' + fmtMoney(d.fees) + ')' : '') + (d.gain < 0 ? '  loss ' + fmtMoney(-d.gain) : '  gain ' + fmtMoney(d.gain)));
    d.matches.forEach(function (m) { L.push('       ' + explainMatch(d, m)); });
    if (d.short) L.push('       ' + fmtQty(d.short) + ' could not be matched: no purchase in your files covers them.');
  });
  L.push('');
  L.push('This is a working, not tax advice. Check it against HMRC helpsheet HS284 and your own records.');
  return L.join('\n') + '\n';
}

function icsEscape(s) { return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n'); }
function icsFold(line) {
  var out = [], cur = line;
  while (cur.length > 74) { out.push(cur.slice(0, 74)); cur = ' ' + cur.slice(74); }
  out.push(cur);
  return out.join('\r\n');
}
function icsFile(events, stamp) {
  var L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Section 104//Capital gains reminders//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH'];
  var st = (stamp || '20260101T000000Z');
  events.forEach(function (e, i) {
    var d = e.date.replace(/-/g, ''), d2 = addDays(e.date, 1).replace(/-/g, '');
    L.push('BEGIN:VEVENT');
    L.push('UID:s104-' + d + '-' + i + '-' + squash(e.title).slice(0, 20) + '@section-104.invalid');
    L.push('DTSTAMP:' + st);
    L.push('DTSTART;VALUE=DATE:' + d);
    L.push('DTEND;VALUE=DATE:' + d2);
    L.push(icsFold('SUMMARY:' + icsEscape(e.title)));
    if (e.text) L.push(icsFold('DESCRIPTION:' + icsEscape(e.text)));
    L.push('TRANSP:TRANSPARENT');
    L.push('END:VEVENT');
  });
  L.push('END:VCALENDAR');
  return L.join('\r\n') + '\r\n';
}

function remindersFor(run, year) {
  var y = run.years[year], ev = [];
  if (y && (y.mustReport || y.net < 0)) {
    ev.push({ date: addDays(y.deadline, -14), title: 'Capital gains: two weeks to file the ' + year + ' return', text: 'Section 104 working: taxable gain ' + fmtMoney(y.taxable) + (y.tax ? ', estimated tax ' + fmtMoney(y.tax.total) : '') + '. Return and payment due ' + longDate(y.deadline) + '.' });
    ev.push({ date: y.deadline, title: 'Self Assessment deadline (' + year + ')', text: 'Online return and payment of capital gains tax for ' + year + ' are due today.' });
  }
  if (y && y.net < 0) ev.push({ date: addDays(y.lossDeadline, -30), title: 'Claim ' + year + ' capital losses by ' + shortDate(y.lossDeadline), text: 'Net loss ' + fmtMoney(-y.net) + ' must be claimed within four years to use it later.' });
  return ev;
}
function planReminders(run) {
  var ev = [];
  (run.planInput || []).forEach(function (p, i) {
    if (!p.asset || !p.date) return;
    var a = run.ledger.assets[p.asset] || {};
    ev.push({ date: p.date, title: 'Planned sale: ' + fmtQty(+p.qty) + ' ' + (a.name || p.asset), text: 'Planned in Section 104 to use this year\'s allowance.' });
    ev.push({ date: addDays(p.date, 31), title: 'From today you can buy ' + (a.name || p.asset) + ' again outside an ISA', text: 'The 30 days after your sale on ' + shortDate(p.date) + ' are over, so a new purchase no longer changes that sale\'s gain.' });
  });
  var py = run.plan && run.plan.planYear;
  if (py) ev.push({ date: taxYearBounds(py).end, title: 'Last day of the ' + py + ' tax year', text: 'Sales from tomorrow count in the next tax year and use next year\'s allowance.' });
  return ev;
}

var PROJECT_KIND = 'section-104-project';
function projectFile(project) {
  return JSON.stringify({ kind: PROJECT_KIND, version: 1, saved: project.saved || '', files: project.files, manual: project.manual || {}, accounts: project.accounts || {},
    person: project.person || {}, plan: project.plan || {}, settings: project.settings || {} }, null, 1);
}
function readProject(text) {
  var o;
  try { o = JSON.parse(stripBom(text)); } catch (e) { return { error: 'This is not a Section 104 project file (it is not valid JSON).' }; }
  if (!o || o.kind !== PROJECT_KIND || !Array.isArray(o.files)) return { error: 'This file is JSON but not a Section 104 project.' };
  return { project: { files: o.files.filter(function (f) { return f && typeof f.name === 'string' && typeof f.text === 'string'; }), manual: o.manual || {}, accounts: o.accounts || {},
    person: o.person || {}, plan: o.plan || {}, settings: o.settings || {}, saved: o.saved || '' } };
}
