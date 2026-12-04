// ---------------------------------------------------------------------------
// 01 Basics: CSV reading, dates, amounts, rounding and the tax-year rules.
// ---------------------------------------------------------------------------

var VERSION = '1.0.0';
var EPS = 1e-9;

// Round to pence, half away from zero, the same way in JavaScript and Python.
function r2(x) {
  if (x === null || x === undefined || isNaN(x)) return x;
  var s = x < 0 ? -1 : 1;
  return s * Math.floor(Math.abs(x) * 100 + 0.5 + 1e-7) / 100;
}
function r8(x) {
  var s = x < 0 ? -1 : 1;
  return s * Math.floor(Math.abs(x) * 1e8 + 0.5) / 1e8;
}
function near(a, b, tol) { return Math.abs(a - b) <= (tol === undefined ? 1e-7 : tol); }

function clean(s) {
  if (s === null || s === undefined) return '';
  return String(s).replace(/ /g, ' ').replace(/^\s+|\s+$/g, '');
}
// Lower-case, letters and digits only: used to compare column names.
function squash(s) { return clean(s).toLowerCase().replace(/[^a-z0-9£$%]+/g, ''); }

function stripBom(text) { return text.charCodeAt(0) === 0xFEFF ? text.slice(1) : text; }

// Pick the delimiter that splits the first lines most consistently.
function sniffDelimiter(text) {
  var lines = text.split(/\r\n|\n|\r/).filter(function (l) { return clean(l) !== ''; }).slice(0, 25);
  var best = ',', bestScore = -1;
  [',', ';', '\t', '|'].forEach(function (d) {
    var counts = lines.map(function (l) { return splitLine(l, d).length; });
    var many = counts.filter(function (c) { return c > 1; });
    if (!many.length) return;
    var freq = {};
    many.forEach(function (c) { freq[c] = (freq[c] || 0) + 1; });
    var top = 0, topN = 0;
    Object.keys(freq).forEach(function (k) { if (freq[k] > topN || (freq[k] === topN && +k > top)) { top = +k; topN = freq[k]; } });
    var score = topN * 10 + top;
    if (score > bestScore) { bestScore = score; best = d; }
  });
  return best;
}
function splitLine(line, d) {
  var out = [], cur = '', q = false;
  for (var i = 0; i < line.length; i++) {
    var ch = line[i];
    if (q) {
      if (ch === '"') { if (line[i + 1] === '"') { cur += '"'; i++; } else q = false; }
      else cur += ch;
    } else if (ch === '"') q = true;
    else if (ch === d) { out.push(cur); cur = ''; }
    else cur += ch;
  }
  out.push(cur);
  return out;
}

// Full CSV parse: quoted fields, doubled quotes, newlines inside quotes, CRLF.
// Returns [{cells:[...], line:n}] with 1-based line numbers of each record's start.
function parseCSV(text, delim) {
  text = stripBom(text || '');
  var d = delim || sniffDelimiter(text);
  var rows = [], cur = [], field = '', q = false, line = 1, start = 1, i, ch;
  for (i = 0; i < text.length; i++) {
    ch = text[i];
    if (q) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; } else q = false;
      } else {
        if (ch === '\n' || (ch === '\r' && text[i + 1] !== '\n')) line++;
        field += ch;
      }
      continue;
    }
    if (ch === '"') { q = true; continue; }
    if (ch === d) { cur.push(field); field = ''; continue; }
    if (ch === '\r' && text[i + 1] === '\n') { continue; }
    if (ch === '\n' || ch === '\r') {
      cur.push(field); rows.push({ cells: cur, line: start });
      cur = []; field = ''; line++; start = line; continue;
    }
    field += ch;
  }
  if (field !== '' || cur.length) { cur.push(field); rows.push({ cells: cur, line: start }); }
  return { rows: rows, delimiter: d };
}
function isBlankRow(cells) { return cells.every(function (c) { return clean(c) === ''; }); }

// ---- Dates -----------------------------------------------------------------
var MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12,
  january: 1, february: 2, march: 3, april: 4, june: 6, july: 7, august: 8, september: 9, october: 10, november: 11, december: 12 };

function pad2(n) { return (n < 10 ? '0' : '') + n; }
function validYMD(y, m, d) {
  if (!(y >= 1990 && y <= 2100 && m >= 1 && m <= 12 && d >= 1)) return false;
  var dim = [31, (y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0)) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1];
  return d <= dim;
}
function ymd(y, m, d) { return validYMD(y, m, d) ? y + '-' + pad2(m) + '-' + pad2(d) : null; }
function fullYear(y) { y = +y; return y < 100 ? (y < 70 ? 2000 + y : 1900 + y) : y; }

// Split a date string into its parts; 'order' decides day/month for slashed dates.
function dateParts(s) {
  s = clean(s).replace(/^"|"$/g, '');
  if (!s) return null;
  var m;
  if ((m = /^(\d{4})[-\/.](\d{1,2})[-\/.](\d{1,2})(?:[T ,]+.*)?$/.exec(s))) return { kind: 'ymd', a: +m[1], b: +m[2], c: +m[3] };
  if ((m = /^(\d{4})(\d{2})(\d{2})(?:[;, T].*)?$/.exec(s))) return { kind: 'ymd', a: +m[1], b: +m[2], c: +m[3] };
  if ((m = /^(\d{1,2})[-\/.](\d{1,2})[-\/.](\d{2,4})(?:[T ,]+.*)?$/.exec(s))) return { kind: 'xx', a: +m[1], b: +m[2], c: fullYear(m[3]) };
  if ((m = /^(\d{1,2})(?:st|nd|rd|th)?[ \-\/]+([A-Za-z]{3,9})\.?,?[ \-\/]+(\d{2,4})(?:[T ,]+.*)?$/.exec(s)) && MONTHS[m[2].toLowerCase()])
    return { kind: 'dmy', a: +m[1], b: MONTHS[m[2].toLowerCase()], c: fullYear(m[3]) };
  if ((m = /^(?:[A-Za-z]{3,9},? )?([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})(?:[T ,]+.*)?$/.exec(s)) && MONTHS[m[1].toLowerCase()])
    return { kind: 'dmy', a: +m[2], b: MONTHS[m[1].toLowerCase()], c: +m[3] };
  return null;
}
// Read a time of day if one follows the date (used only for display and sorting).
function timePart(s) {
  var m = /(\d{1,2}):(\d{2})(?::(\d{2}))?/.exec(clean(s).replace(/^\d{4}-\d{2}-\d{2}/, ''));
  return m ? pad2(+m[1]) + ':' + m[2] + ':' + (m[3] || '00') : '';
}
// Decide day-first or month-first for a column of dates.
function decideOrder(values, pref) {
  if (pref === 'dmy' || pref === 'mdy') return { order: pref, reason: 'set by you' };
  var dayFirst = 0, monthFirst = 0, ambiguous = 0;
  values.forEach(function (v) {
    var p = dateParts(v);
    if (!p || p.kind !== 'xx') return;
    if (p.a > 12 && p.b <= 12) dayFirst++;
    else if (p.b > 12 && p.a <= 12) monthFirst++;
    else ambiguous++;
  });
  if (monthFirst > 0 && dayFirst === 0) return { order: 'mdy', reason: 'some dates have a day over 12 in second place, so they are US style (month first)' };
  if (dayFirst > 0) return { order: 'dmy', reason: 'some dates have a day over 12 in first place, so they are UK style (day first)' };
  if (ambiguous > 0) return { order: 'dmy', reason: 'every date could be read either way, so they are read UK style (day first)', guessed: true };
  return { order: 'dmy', reason: '' };
}
function parseDate(s, order) {
  var p = dateParts(s);
  if (!p) return null;
  if (p.kind === 'ymd') return ymd(p.a, p.b, p.c);
  if (p.kind === 'dmy') return ymd(p.c, p.b, p.a);
  return order === 'mdy' ? ymd(p.c, p.a, p.b) : ymd(p.c, p.b, p.a);
}
function dayNum(iso) {
  var y = +iso.slice(0, 4), m = +iso.slice(5, 7), d = +iso.slice(8, 10);
  return Math.round(Date.UTC(y, m - 1, d) / 86400000);
}
function isoFromDayNum(n) {
  var dt = new Date(n * 86400000);
  return dt.getUTCFullYear() + '-' + pad2(dt.getUTCMonth() + 1) + '-' + pad2(dt.getUTCDate());
}
function addDays(iso, n) { return isoFromDayNum(dayNum(iso) + n); }
function weekday(iso) { return (dayNum(iso) % 7 + 11) % 7; } // 0 = Monday
var MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
var MON3 = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function longDate(iso) { return iso ? (+iso.slice(8, 10)) + ' ' + MONTH_NAMES[+iso.slice(5, 7) - 1] + ' ' + iso.slice(0, 4) : ''; }
function shortDate(iso) { return iso ? (+iso.slice(8, 10)) + ' ' + MON3[+iso.slice(5, 7) - 1] + ' ' + iso.slice(0, 4) : ''; }

// ---- Amounts ---------------------------------------------------------------
var CCY_SIGNS = { '£': 'GBP', '$': 'USD', '€': 'EUR', '¥': 'JPY' };
// Read a number written the way exports and people write them.
// Handles currency signs and codes, thousands separators, brackets and trailing minus, and 'p' for pence.
function parseAmount(raw, opts) {
  var s = clean(raw);
  if (!s || s === '-' || /^n\/?a$/i.test(s)) return null;
  var neg = false, pence = false, ccy = null, m;
  if (/^\(.*\)$/.test(s)) { neg = true; s = s.slice(1, -1); }
  s = s.replace(/^"|"$/g, '');
  if (/-$/.test(s) && !/^-/.test(s)) { neg = true; s = s.slice(0, -1); }
  if ((m = /^([A-Z]{3})\s*(.*)$/.exec(s))) { ccy = m[1]; s = m[2]; }
  if ((m = /^(.*?)\s*([A-Z]{3})$/.exec(s))) { ccy = ccy || m[2]; s = m[1]; }
  s = s.replace(/^\s*-\s*/, function () { neg = !neg; return ''; });
  if (/^[£$€¥]/.test(s)) { ccy = ccy || CCY_SIGNS[s[0]]; s = s.slice(1); }
  s = s.replace(/^\s*-\s*/, function () { neg = !neg; return ''; });
  if (/p$/i.test(s) && !/[a-oq-z]/i.test(s.slice(0, -1))) { pence = true; s = s.slice(0, -1); }
  s = s.replace(/\s/g, '');
  if (opts && opts.decimalComma && /^\d{1,3}(\.\d{3})*(,\d+)?$|^\d+,\d+$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
  else if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(s)) s = s.replace(/,/g, '');
  else if (/^\d+,\d{1,2}$/.test(s) && opts && opts.allowDecimalComma) s = s.replace(',', '.');
  if (!/^\d*\.?\d+(e[-+]?\d+)?$/i.test(s)) return null;
  var v = parseFloat(s);
  if (isNaN(v)) return null;
  if (neg) v = -v;
  if (pence) { v = v / 100; ccy = ccy || 'GBP'; }
  if (opts && opts.full) return { value: v, ccy: ccy, pence: pence };
  return v;
}
function amountCcy(raw) { var a = parseAmount(raw, { full: true }); return a ? a.ccy : null; }

function fmtMoney(v, opts) {
  if (v === null || v === undefined || isNaN(v)) return '';
  var neg = v < 0, a = Math.abs(v), dp = opts && opts.whole ? 0 : 2;
  var s = a.toFixed(dp).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return (neg ? '-' : '') + '£' + s;
}
function fmtQty(q) {
  if (q === null || q === undefined) return '';
  var s = r8(q).toFixed(8).replace(/0+$/, '').replace(/\.$/, '');
  var parts = s.split('.');
  parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return parts.join('.');
}

// ---- Tax years and the rules for each -------------------------------------
// Annual exempt amount, personal allowance, basic rate band, rates on gains
// (from shares, funds and cryptoassets) and the proceeds level that means you
// must report even when gains are small. 2024-25 rates changed on 30 October 2024.
var RULES = {
  '2019-20': { aea: 12000, pa: 12500, brb: 37500, lower: 0.10, higher: 0.20, proceedsLimit: 48000, divAllowance: 2000 },
  '2020-21': { aea: 12300, pa: 12500, brb: 37500, lower: 0.10, higher: 0.20, proceedsLimit: 49200, divAllowance: 2000 },
  '2021-22': { aea: 12300, pa: 12570, brb: 37700, lower: 0.10, higher: 0.20, proceedsLimit: 49200, divAllowance: 2000 },
  '2022-23': { aea: 12300, pa: 12570, brb: 37700, lower: 0.10, higher: 0.20, proceedsLimit: 49200, divAllowance: 2000 },
  '2023-24': { aea: 6000, pa: 12570, brb: 37700, lower: 0.10, higher: 0.20, proceedsLimit: 50000, divAllowance: 1000 },
  '2024-25': { aea: 3000, pa: 12570, brb: 37700, lower: 0.10, higher: 0.20, proceedsLimit: 50000, divAllowance: 500,
    change: { from: '2024-10-30', lower: 0.18, higher: 0.24 } },
  '2025-26': { aea: 3000, pa: 12570, brb: 37700, lower: 0.18, higher: 0.24, proceedsLimit: 50000, divAllowance: 500 },
  '2026-27': { aea: 3000, pa: 12570, brb: 37700, lower: 0.18, higher: 0.24, proceedsLimit: 50000, divAllowance: 500 }
};
var FIRST_RULE_YEAR = 2019, LAST_RULE_YEAR = 2026;

function taxYearStart(iso) {
  var y = +iso.slice(0, 4), md = iso.slice(5);
  return md >= '04-06' ? y : y - 1;
}
function taxYearLabel(start) { return start + '-' + pad2((start + 1) % 100); }
function taxYearOf(iso) { return taxYearLabel(taxYearStart(iso)); }
function taxYearBounds(label) {
  var s = +label.slice(0, 4);
  return { start: s + '-04-06', end: (s + 1) + '-04-05' };
}
function rulesFor(label) {
  var s = +label.slice(0, 4);
  if (RULES[label]) return { rules: RULES[label], assumed: false };
  if (s > LAST_RULE_YEAR) return { rules: RULES[taxYearLabel(LAST_RULE_YEAR)], assumed: true, note: 'Figures for ' + label + ' are not set yet, so the ' + taxYearLabel(LAST_RULE_YEAR) + ' allowance and rates are used.' };
  return { rules: RULES[taxYearLabel(FIRST_RULE_YEAR)], assumed: true, note: 'Years before ' + taxYearLabel(FIRST_RULE_YEAR) + ' use the ' + taxYearLabel(FIRST_RULE_YEAR) + ' figures, which may be wrong for that year.' };
}
function filingDeadline(label) { return (+label.slice(0, 4) + 2) + '-01-31'; }
function lossClaimDeadline(label) { return (+label.slice(0, 4) + 5) + '-04-05'; }
function longYear(label) { var b = taxYearBounds(label); return '6 April ' + b.start.slice(0, 4) + ' to 5 April ' + b.end.slice(0, 4); }
