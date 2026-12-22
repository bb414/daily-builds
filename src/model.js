/* MODEL START */
/*
  Paid right: the model.
  Everything here is plain JavaScript with no browser objects, so the same code
  runs in the page and in Node.js for the tests. Money is held as whole pence
  (integers) throughout, so no figure picks up floating point dust.
*/
(function (root) {
  'use strict';

  var M = {};
  M.VERSION = '1.0';

  /* ------------------------------------------------------------------ */
  /* Rates and thresholds                                                */
  /* Sources: GOV.UK "Rates and thresholds for employers" 2024 to 2025,   */
  /* 2025 to 2026 and 2026 to 2027; gov.scot Scottish income tax rates    */
  /* and bands; HMRC "Specification for PAYE tax table routines" v24;     */
  /* GOV.UK National Minimum Wage rates; DWP automatic enrolment review. */
  /* ------------------------------------------------------------------ */
  var INF = Infinity;
  var RATES = {
    '2024-25': {
      label: '2024 to 2025', start: '2024-04-06', end: '2025-04-05',
      pa: 12570,
      bands: { rUK: [[37700, 20], [125140, 40], [INF, 45]],
               S: [[2306, 19], [13991, 20], [31092, 21], [62430, 42], [125140, 45], [INF, 48]] },
      ni: { lel: { w: 123, m: 533, y: 6396 }, pt: { w: 242, m: 1048, y: 12570 }, uel: { w: 967, m: 4189, y: 50270 } },
      loans: { plan1: 24990, plan2: 27295, plan4: 31395, pgl: 21000 },
      ae: { trigger: 10000, low: 6240, high: 50270 }
    },
    '2025-26': {
      label: '2025 to 2026', start: '2025-04-06', end: '2026-04-05',
      pa: 12570,
      bands: { rUK: [[37700, 20], [125140, 40], [INF, 45]],
               S: [[2827, 19], [14921, 20], [31092, 21], [62430, 42], [125140, 45], [INF, 48]] },
      ni: { lel: { w: 125, m: 542, y: 6500 }, pt: { w: 242, m: 1048, y: 12570 }, uel: { w: 967, m: 4189, y: 50270 } },
      loans: { plan1: 26065, plan2: 28470, plan4: 32745, pgl: 21000 },
      ae: { trigger: 10000, low: 6240, high: 50270 }
    },
    '2026-27': {
      label: '2026 to 2027', start: '2026-04-06', end: '2027-04-05',
      pa: 12570,
      bands: { rUK: [[37700, 20], [125140, 40], [INF, 45]],
               S: [[3967, 19], [16956, 20], [31092, 21], [62430, 42], [125140, 45], [INF, 48]] },
      ni: { lel: { w: 129, m: 559, y: 6708 }, pt: { w: 242, m: 1048, y: 12570 }, uel: { w: 967, m: 4189, y: 50270 } },
      loans: { plan1: 26900, plan2: 29385, plan4: 33795, plan5: 25000, pgl: 21000 },
      ae: { trigger: 10000, low: 6240, high: 50270 }
    }
  };
  M.RATES = RATES;
  M.YEARS = Object.keys(RATES);

  /* National Minimum Wage and National Living Wage, pence per hour, by the date
     the rate starts. Age bands: 21 and over, 18 to 20, under 18, apprentice. */
  var NMW = [
    { from: '2024-04-01', a21: 1144, a18: 860, u18: 640, app: 640 },
    { from: '2025-04-01', a21: 1221, a18: 1000, u18: 755, app: 755 },
    { from: '2026-04-01', a21: 1271, a18: 1085, u18: 800, app: 800 },
    { from: '2027-04-01', a21: 1321, a18: 1127, u18: 831, app: 831 }
  ];
  M.NMW = NMW;

  /* Employee Class 1 NI by category letter: [rate between PT and UEL, rate above UEL]
     in hundredths of a per cent (800 = 8%). Nil categories pay nothing. */
  var NI_LETTERS = {
    A: [800, 200], F: [800, 200], H: [800, 200], M: [800, 200], N: [800, 200], V: [800, 200],
    B: [185, 200], E: [185, 200], I: [185, 200],
    D: [200, 200], J: [200, 200], L: [200, 200], Z: [200, 200],
    C: [0, 0], K: [0, 0], S: [0, 0], X: [0, 0]
  };
  M.NI_LETTERS = NI_LETTERS;
  var NI_LETTER_NOTES = {
    A: 'the standard letter for most employees aged 21 to state pension age',
    M: 'employees under 21 (you pay the same as letter A; only the employer pays less)',
    H: 'apprentices under 25 (you pay the same as letter A; only the employer pays less)',
    V: 'veterans in their first civilian job (same employee rate as A)',
    F: 'Freeport workers (same employee rate as A)', N: 'Investment Zone workers (same employee rate as A)',
    B: 'married women and widows with a reduced-rate election (1.85%)',
    E: 'married women and widows with a reduced-rate election (1.85%)',
    I: 'married women and widows with a reduced-rate election (1.85%)',
    J: 'people with another job who have deferred NI (2%)', D: 'deferred NI (2%)', L: 'deferred NI (2%)', Z: 'under 21 with deferred NI (2%)',
    C: 'people over state pension age (no employee NI)', K: 'over state pension age (no employee NI)', S: 'over state pension age (no employee NI)',
    X: 'people who do not pay NI, such as under-16s'
  };
  M.NI_LETTER_NOTES = NI_LETTER_NOTES;

  var LOAN_LABEL = { none: 'No student loan', plan1: 'Plan 1', plan2: 'Plan 2', plan4: 'Plan 4', plan5: 'Plan 5', pgl: 'Postgraduate loan' };
  M.LOAN_LABEL = LOAN_LABEL;

  var FREQ = {
    weekly: { label: 'weekly', perYear: 52, weeks: 1, unit: 'week', base: 'w' },
    fortnightly: { label: 'fortnightly', perYear: 26, weeks: 2, unit: 'fortnight', base: 'w' },
    fourweekly: { label: 'four-weekly', perYear: 13, weeks: 4, unit: 'four weeks', base: 'w' },
    monthly: { label: 'monthly', perYear: 12, weeks: 0, unit: 'month', base: 'm' }
  };
  M.FREQ = FREQ;

  /* ------------------------------------------------------------------ */
  /* Small helpers                                                       */
  /* ------------------------------------------------------------------ */
  function isNum(x) { return typeof x === 'number' && isFinite(x); }
  function clean(s) { return String(s == null ? '' : s).replace(/ /g, ' ').replace(/\s+/g, ' ').trim(); }
  function lc(s) { return clean(s).toLowerCase(); }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  M.clean = clean;

  /* Format whole pence as money: 123456 -> "£1,234.56" */
  function money(p, opts) {
    if (!isNum(p)) return '';
    opts = opts || {};
    var neg = p < 0; var a = Math.abs(Math.round(p));
    var pounds = Math.floor(a / 100), pence = a % 100;
    var s = String(pounds).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    var out = '£' + s + (opts.whole && pence === 0 ? '' : '.' + pad2(pence));
    if (neg) out = '−' + out;
    else if (opts.sign && p > 0) out = '+' + out;
    return out;
  }
  M.money = money;
  function plain(p) { return isNum(p) ? (p / 100).toFixed(2) : ''; }
  M.plain = plain;

  /* Parse money as written on payslips and in exports. Returns pence or null. */
  function parseMoney(v) {
    if (v == null) return null;
    if (typeof v === 'number') return isFinite(v) ? Math.round(v * 100) : null;
    var s = clean(v);
    if (!s) return null;
    var neg = false;
    if (/^\(.*\)$/.test(s)) { neg = true; s = s.slice(1, -1); }
    s = s.replace(/^(gbp|£|£)\s*/i, '').replace(/\s*(gbp)$/i, '');
    if (/^[-−–]/.test(s)) { neg = !neg; s = s.slice(1).trim(); }
    s = s.replace(/^(gbp|£|£)\s*/i, '');
    if (/-$/.test(s)) { neg = !neg; s = s.slice(0, -1).trim(); }
    if (/\s*(cr)$/i.test(s)) { s = s.replace(/\s*cr$/i, ''); }
    if (/\s*(dr)$/i.test(s)) { neg = !neg; s = s.replace(/\s*dr$/i, ''); }
    s = s.replace(/\s/g, '');
    if (/^\d{1,3}(\.\d{3})+,\d{1,2}$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
    else if (/^\d+,\d{1,2}$/.test(s)) s = s.replace(',', '.');
    else s = s.replace(/,(?=\d{3}(\D|$))/g, '');
    if (!/^\d*\.?\d+$/.test(s)) return null;
    var parts = s.split('.');
    var whole = parts[0] ? parseInt(parts[0], 10) : 0;
    var frac = parts[1] || '';
    var pence;
    if (frac.length <= 2) pence = whole * 100 + parseInt((frac + '00').slice(0, 2), 10);
    else pence = Math.round(parseFloat(s) * 100);
    return neg ? -pence : pence;
  }
  M.parseMoney = parseMoney;

  /* Parse a plain number (hours, rates, units). Returns a JS number or null. */
  function parseNumber(v) {
    if (v == null) return null;
    if (typeof v === 'number') return isFinite(v) ? v : null;
    var s = clean(v).replace(/^(£|£)/, '').replace(/,(?=\d{3}(\D|$))/g, '');
    if (/^\d+,\d+$/.test(s)) s = s.replace(',', '.');
    if (!/^[-−]?\d*\.?\d+$/.test(s)) return null;
    return parseFloat(s.replace('−', '-'));
  }
  M.parseNumber = parseNumber;

  /* ------------------------------------------------------------------ */
  /* Dates. Internally every date is an ISO string, YYYY-MM-DD.          */
  /* ------------------------------------------------------------------ */
  var MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12 };
  function ymd(y, m, d) {
    if (y < 100) y += 2000;
    if (m < 1 || m > 12 || d < 1) return null;
    var dim = new Date(Date.UTC(y, m, 0)).getUTCDate();
    if (d > dim) return null;
    return y + '-' + pad2(m) + '-' + pad2(d);
  }
  function parseDate(v, prefer) {
    if (v == null) return null;
    var s = clean(v);
    if (!s) return null;
    var m;
    if ((m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?$/))) return ymd(+m[1], +m[2], +m[3]);
    if ((m = s.match(/^(\d{4})(\d{2})(\d{2})(?:T\d{4,6}Z?)?$/))) return ymd(+m[1], +m[2], +m[3]);
    if ((m = s.match(/^(\d{4})\/(\d{1,2})\/(\d{1,2})$/))) return ymd(+m[1], +m[2], +m[3]);
    if ((m = s.match(/^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{2}|\d{4})(?:\s+[\d:]+(?:\s*[ap]m)?)?$/i))) {
      var a = +m[1], b = +m[2], y = +m[3];
      if (prefer === 'us' && a <= 12) return ymd(y, a, b);
      if (b > 12 && a <= 12) return ymd(y, a, b);
      return ymd(y, b, a);
    }
    var t = s.toLowerCase().replace(/,/g, ' ').replace(/(\d)(st|nd|rd|th)\b/g, '$1').replace(/\s+/g, ' ').trim();
    t = t.replace(/^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?\s+/, '');
    if ((m = t.match(/^(\d{1,2})[\s\-]([a-z]{3,9})\.?[\s\-](\d{2,4})$/))) {
      var mo = MONTHS[m[2].slice(0, 4)] || MONTHS[m[2].slice(0, 3)];
      if (mo) return ymd(+m[3], mo, +m[1]);
    }
    if ((m = t.match(/^([a-z]{3,9})\.?\s(\d{1,2})\s(\d{4})$/))) {
      var mo2 = MONTHS[m[1].slice(0, 4)] || MONTHS[m[1].slice(0, 3)];
      if (mo2) return ymd(+m[3], mo2, +m[2]);
    }
    if ((m = s.match(/^(\d{5})(\.\d+)?$/))) {
      var serial = +m[1];
      if (serial > 30000 && serial < 70000) {
        var dt = new Date(Date.UTC(1899, 11, 30) + serial * 86400000);
        return dt.toISOString().slice(0, 10);
      }
    }
    return null;
  }
  M.parseDate = parseDate;

  function toUTC(iso) { var p = iso.split('-'); return Date.UTC(+p[0], +p[1] - 1, +p[2]); }
  function fromUTC(ms) { return new Date(ms).toISOString().slice(0, 10); }
  function addDays(iso, n) { return fromUTC(toUTC(iso) + n * 86400000); }
  function daysBetween(a, b) { return Math.round((toUTC(b) - toUTC(a)) / 86400000); }
  function addMonths(iso, n) {
    var p = iso.split('-'); var y = +p[0], m = +p[1] - 1 + n, d = +p[2];
    y += Math.floor(m / 12); m = ((m % 12) + 12) % 12;
    var dim = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
    return y + '-' + pad2(m + 1) + '-' + pad2(Math.min(d, dim));
  }
  M.addDays = addDays; M.daysBetween = daysBetween; M.addMonths = addMonths;
  var DOW = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  var MON = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  function dow(iso) { return new Date(toUTC(iso)).getUTCDay(); }
  function niceDate(iso, opts) {
    if (!iso) return '';
    var p = iso.split('-'); var s = (+p[2]) + ' ' + MON[+p[1] - 1].slice(0, opts && opts.long ? 12 : 3);
    if (!opts || opts.year !== false) s += ' ' + p[0];
    if (opts && opts.day) s = DOW[dow(iso)].slice(0, 3) + ' ' + s;
    return s;
  }
  M.niceDate = niceDate; M.dow = dow;

  /* Tax year of a date: the year starting on 6 April. */
  function taxYearKey(iso) {
    if (!iso) return null;
    var y = +iso.slice(0, 4);
    var start = y + '-04-06';
    var sy = iso >= start ? y : y - 1;
    return sy + '-' + pad2((sy + 1) % 100);
  }
  M.taxYearKey = taxYearKey;
  function yearStart(key) { return key.slice(0, 4) + '-04-06'; }
  function yearEnd(key) { return (+key.slice(0, 4) + 1) + '-04-05'; }
  M.yearStart = yearStart; M.yearEnd = yearEnd;

  /* Tax week (1 to 53) and tax month (1 to 12) of a date. */
  function taxWeek(iso) {
    var d = daysBetween(yearStart(taxYearKey(iso)), iso);
    return Math.min(Math.floor(d / 7) + 1, 54);
  }
  function taxMonth(iso) {
    var y = +iso.slice(0, 4), m = +iso.slice(5, 7), d = +iso.slice(8, 10);
    var idx = (m - 4 + 12) % 12; // April = 0
    if (d < 6) idx = (idx + 11) % 12;
    return idx + 1;
  }
  M.taxWeek = taxWeek; M.taxMonth = taxMonth;
  /* The period number payroll uses for a pay date and frequency. */
  function periodFor(freq, iso) { return freq === 'monthly' ? taxMonth(iso) : taxWeek(iso); }
  M.periodFor = periodFor;

  /* Age on a date, from a date of birth. */
  function ageOn(dob, iso) {
    if (!dob || !iso) return null;
    var a = +iso.slice(0, 4) - +dob.slice(0, 4);
    if (iso.slice(5) < dob.slice(5)) a -= 1;
    return a;
  }
  M.ageOn = ageOn;

  /* ------------------------------------------------------------------ */
  /* CSV                                                                 */
  /* ------------------------------------------------------------------ */
  function sniffDelimiter(text) {
    var lines = text.split(/\r?\n/).filter(function (l) { return l.trim(); }).slice(0, 12);
    var best = ',', bestScore = -1;
    [',', ';', '\t', '|'].forEach(function (d) {
      var counts = lines.map(function (l) { return splitCount(l, d); });
      if (!counts.length) return;
      var mode = counts.slice().sort(function (a, b) { return a - b; })[Math.floor(counts.length / 2)];
      var agree = counts.filter(function (c) { return c === mode; }).length;
      var score = mode > 0 ? agree * 10 + mode : -1;
      if (score > bestScore) { best = d; bestScore = score; }
    });
    return best;
  }
  function splitCount(line, d) {
    var n = 0, q = false;
    for (var i = 0; i < line.length; i++) {
      var c = line[i];
      if (c === '"') q = !q; else if (c === d && !q) n++;
    }
    return n;
  }
  function parseCSV(text, delim) {
    text = String(text || '').replace(/^﻿/, '');
    if (!delim) delim = sniffDelimiter(text);
    var rows = [], row = [], field = '', q = false, i = 0, n = text.length;
    while (i < n) {
      var c = text[i];
      if (q) {
        if (c === '"') {
          if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
          q = false; i++; continue;
        }
        field += c; i++; continue;
      }
      if (c === '"' && field.trim() === '') { q = true; field = ''; i++; continue; }
      if (c === delim) { row.push(field); field = ''; i++; continue; }
      if (c === '\r') { i++; continue; }
      if (c === '\n') { row.push(field); rows.push(row); row = []; field = ''; i++; continue; }
      field += c; i++;
    }
    if (field !== '' || row.length) { row.push(field); rows.push(row); }
    return { rows: rows, delimiter: delim };
  }
  M.parseCSV = parseCSV;

  function csvEscape(v) {
    var s = v == null ? '' : String(v);
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCSV(rows) { return rows.map(function (r) { return r.map(csvEscape).join(','); }).join('\r\n') + '\r\n'; }
  M.toCSV = toCSV;

  /* Find the header row: the row (within the first twelve) that names the most, and at least
     `need` known columns (two by default). Title rows and blank rows above it are skipped. */
  function firstFilledRow(rows) {
    for (var i = 0; i < rows.length; i++) if (rows[i].some(function (c) { return clean(c); })) return i;
    return -1;
  }
  M.firstFilledRow = firstFilledRow;
  function findHeader(rows, matcher, need) {
    var bestIdx = -1, bestHits = 0;
    for (var r = 0; r < Math.min(rows.length, 12); r++) {
      var hits = 0;
      rows[r].forEach(function (cell) { if (matcher(cell)) hits++; });
      if (hits > bestHits) { bestHits = hits; bestIdx = r; }
    }
    return bestHits >= (need || 2) ? bestIdx : -1;
  }
  M.findHeader = findHeader;

  /* ------------------------------------------------------------------ */
  /* Tax codes                                                           */
  /* ------------------------------------------------------------------ */
  /* Read a tax code as printed on a payslip or HMRC letter, for example
     "1257L", "1257L M1", "1257LW1", "S1257L", "C1257L X", "K475", "BR",
     "SD0", "NT", "0T W1". Returns an object that says what it means. */
  function parseTaxCode(input) {
    var raw = clean(input);
    var s = raw.toUpperCase().replace(/[()\[\]]/g, ' ').replace(/\s+/g, ' ').trim();
    var out = { raw: raw, valid: false, region: 'rUK', kind: null, number: 0, suffix: '', cumulative: true, emergency: false };
    if (!s) return out;
    var nonCum = /(\s|\/|-|^|\d|[A-Z])(W1|M1|WK1|MTH1|WEEK ?1|MONTH ?1|X|NC|NON-?CUM(ULATIVE)?)$/.test(s);
    var mark = nonCum ? (s.match(/(W1|M1|WK1|MTH1|WEEK ?1|MONTH ?1|X|NC|NON-?CUM(ULATIVE)?)$/) || ['', 'X'])[1] : '';
    out.basisMark = !nonCum ? '' : /^W/.test(mark) ? 'W1' : /^M/.test(mark) ? 'M1' : 'X';
    s = s.replace(/[\s\/\-]*(W1|M1|WK1|MTH1|WEEK ?1|MONTH ?1|NC|NON-?CUM(ULATIVE)?)$/, '').replace(/([0-9LMNTR])[\s\/\-]*X$/, '$1').trim();
    s = s.replace(/\s+/g, '');
    out.cumulative = !nonCum;
    var m = s.match(/^([SC])?(.*)$/);
    var region = 'rUK';
    if (m[1] && /^(\d|K|BR|D\d|0T|NT)/.test(m[2])) { region = m[1] === 'S' ? 'S' : 'C'; s = m[2]; }
    out.region = region;
    if (/^\d+[LMNT]$/.test(s)) {
      out.kind = 'L'; out.number = parseInt(s, 10); out.suffix = s.slice(-1);
      if (out.number === 0 && out.suffix === 'T') out.kind = '0T';
      out.valid = true;
    } else if (/^K\d+$/.test(s)) {
      out.kind = 'K'; out.number = parseInt(s.slice(1), 10); out.valid = out.number > 0;
    } else if (s === 'BR') { out.kind = 'BR'; out.valid = true; }
    else if (/^D[0-3]$/.test(s)) {
      out.kind = s; out.valid = region === 'S' ? true : (s === 'D0' || s === 'D1');
    } else if (s === 'NT') { out.kind = 'NT'; out.valid = region === 'rUK'; }
    else if (s === '0T') { out.kind = '0T'; out.valid = true; }
    out.emergency = out.valid && out.kind === 'L' && out.number === 1257 && out.suffix === 'L' && !out.cumulative && region === 'rUK';
    out.canonical = out.valid ? canonicalCode(out) : raw;
    return out;
  }
  function canonicalCode(c) {
    var pre = c.region === 'S' ? 'S' : c.region === 'C' ? 'C' : '';
    var body = c.kind === 'L' ? c.number + c.suffix : c.kind === 'K' ? 'K' + c.number : c.kind;
    return pre + body + (c.cumulative ? '' : ' ' + (c.basisMark || 'X'));
  }
  M.parseTaxCode = parseTaxCode;

  /* What the code means, in plain English, as a list of sentences. */
  function explainCode(c, yearKey) {
    var r = RATES[yearKey] || RATES['2026-27'];
    var out = [];
    if (!c || !c.valid) { out.push('This does not look like a UK tax code. Check it against the code on your payslip or in the HMRC app.'); return out; }
    var where = c.region === 'S' ? ' Scottish rates apply (the S at the front).' : c.region === 'C' ? ' Welsh rates apply (the C at the front), which are currently the same as England\'s.' : '';
    if (c.kind === 'L' || c.kind === '0T') {
      var allowance = c.number * 10;
      if (c.kind === '0T') out.push('0T: no tax-free allowance in this job, so every pound is taxed at the normal rates.' + where);
      else {
        var sfx = { L: 'the standard personal allowance', M: 'the personal allowance plus marriage allowance received from a partner', N: 'the personal allowance less marriage allowance passed to a partner', T: 'an allowance HMRC has adjusted for other items' }[c.suffix];
        out.push(c.number + c.suffix + ': about ' + money(allowance * 100, { whole: true }) + ' a year tax-free in this job (' + sfx + ').' + where);
        if (allowance === r.pa) out.push('That is the full personal allowance for ' + r.label + ', ' + money(r.pa * 100, { whole: true }) + '. It should only be used in full in one job at a time.');
        else if (allowance < r.pa) out.push('That is less than the full ' + money(r.pa * 100, { whole: true }) + ': HMRC may have split your allowance between jobs, or be collecting something through your pay.');
      }
    } else if (c.kind === 'K') {
      out.push('K' + c.number + ': you have no tax-free allowance here and about ' + money(c.number * 1000, { whole: true }) + ' a year is added to your taxable pay, usually to collect tax on a benefit or an earlier underpayment. Tax in any one period is capped at half your pay.' + where);
    } else if (c.kind === 'BR') {
      out.push('BR: every pound in this job is taxed at the basic rate (20%), with no tax-free allowance. It is normal for a second job, when your allowance is used in your main job.' + where);
    } else if (/^D\d$/.test(c.kind)) {
      var rate = taxDRate(c);
      out.push(c.canonical.replace(/ (X|W1|M1)$/, '') + ': every pound in this job is taxed at ' + rate + '%, usually because your other income uses up the lower bands.');
    } else if (c.kind === 'NT') {
      out.push('NT: no tax is taken from this job.');
    }
    if (!c.cumulative) {
      out.push((c.emergency ? 'This is the emergency code. ' : '') + 'The W1, M1 or X ending means each payday is taxed on its own: you get one week\'s or month\'s allowance each time, and any allowance you did not use earlier in the year is not given back until the code changes or the year ends.');
    } else if (c.kind === 'L') {
      out.push('It works cumulatively: each payday looks at your pay and tax since 6 April, so allowance you did not use in quieter weeks is given back later.');
    }
    return out;
  }
  M.explainCode = explainCode;
  function taxDRate(c) {
    if (c.region === 'S') return { D0: 21, D1: 42, D2: 45, D3: 48 }[c.kind];
    return { D0: 40, D1: 45 }[c.kind];
  }

  /* ------------------------------------------------------------------ */
  /* PAYE income tax, following HMRC's "Specification for PAYE tax table  */
  /* routines". Amounts in pence.                                        */
  /* ------------------------------------------------------------------ */
  /* Tax-free pay (or K-code additional pay) for one week or one month. */
  function week1Value(num, P) {
    if (num <= 0) return 0;
    var q = Math.floor(num / 500), r = num % 500;
    if (r === 0) { q -= 1; r = 500; }
    var part = Math.ceil(((r * 10 + 9) * 100) / P - 1e-9);
    var block = P === 52 ? 9616 : 41667;
    return part + q * block;
  }
  M.week1Value = week1Value;

  /* Tax due on cumulative taxable pay T (whole pounds) in period n of P. */
  function taxOnTaxable(T, n, P, bands) {
    if (T <= 0) return 0;
    var prevC = 0, prevKq = 0, cumK = 0; // cumK: annual tax on full bands below, in pence
    for (var i = 0; i < bands.length; i++) {
      var C = bands[i][0], R = bands[i][1];
      var v = C === INF ? INF : Math.floor((C * n + P - 1) / P);
      if (T <= v || C === INF) {
        var Tq = T * 10000 - prevC;
        var Lq = prevKq + Math.trunc((Tq * R) / 100);
        return Math.floor(Lq / 100);
      }
      var width = C - (i ? bands[i - 1][0] : 0);
      cumK += width * R; // pence: pounds * percent = pence
      prevC = Math.trunc((C * 10000 * n) / P);
      prevKq = Math.trunc((cumK * 100 * n) / P);
    }
    return 0;
  }
  M.taxOnTaxable = taxOnTaxable;

  function bandsFor(yearKey, region) {
    var r = RATES[yearKey];
    return region === 'S' ? r.bands.S : r.bands.rUK;
  }

  /*
    payeTax({ code, freq, period, pay, prevPay, prevTax, yearKey })
      code: parsed or text; freq: weekly | fortnightly | fourweekly | monthly
      period: tax week (weekly-based frequencies) or tax month; pay: taxable pay this period (pence)
      prevPay / prevTax: taxable pay and tax to date before this period (pence), for cumulative codes
    Returns { tax, taxToDate, payToDate, basis, steps[] }.
  */
  function payeTax(o) {
    var c = typeof o.code === 'string' ? parseTaxCode(o.code) : o.code;
    var f = FREQ[o.freq] || FREQ.monthly;
    var P = f.base === 'm' ? 12 : 52;
    var cumulative = c.cumulative;
    var week53 = f.base === 'w' && (o.period || 0) > 52 && c.kind !== 'NT';
    if (week53) cumulative = false;
    var n = cumulative ? Math.max(1, o.period || 1) : (f.base === 'm' ? 1 : f.weeks);
    var unitWord = f.base === 'm' ? 'month' : 'week';
    var pay = o.pay || 0;
    var prevPay = cumulative ? (o.prevPay || 0) : 0;
    var prevTax = cumulative ? (o.prevTax || 0) : 0;
    var payToDate = prevPay + pay;
    var steps = [];
    var yearKey = RATES[o.yearKey] ? o.yearKey : '2026-27';
    var bands = bandsFor(yearKey, c.region);
    var L; // tax due to date (or for the period, if not cumulative)
    if (!c.valid) return { tax: null, steps: ['The tax code could not be read, so tax cannot be checked.'] };
    if (week53) steps.push('Week ' + o.period + ' pay is taxed on its own (a week 1 basis), as HMRC\'s rules say for the extra week at the end of some tax years.');
    if (cumulative) steps.push('Taxable pay since 6 April: ' + money(prevPay) + ' before this payday + ' + money(pay) + ' now = ' + money(payToDate) + '.');
    else steps.push('Non-cumulative basis: this payday is taxed on its own as ' + unitWord + ' ' + n + ', ignoring earlier pay and tax.');
    if (c.kind === 'NT') {
      L = 0; steps.push('Code NT: no tax is due.');
    } else if (c.kind === 'BR' || /^D\d$/.test(c.kind)) {
      var rate = c.kind === 'BR' ? 20 : taxDRate(c);
      var Tp = Math.floor(payToDate / 100);
      L = Tp * rate;
      steps.push('Code ' + c.kind + ': ' + rate + '% of ' + money(Tp * 100, { whole: true }) + ' (pay rounded down to the pound) = ' + money(L) + '.');
    } else {
      var w1 = c.kind === '0T' ? 0 : week1Value(c.number, P);
      var adj = w1 * n;
      var U;
      if (c.kind === 'K') {
        U = payToDate + adj;
        steps.push('K code: ' + money(adj) + ' added (' + n + ' × ' + money(w1) + ' for each ' + unitWord + ').');
      } else {
        U = payToDate - adj;
        if (c.kind === '0T') steps.push('Code 0T: no tax-free pay.');
        else steps.push('Tax-free pay ' + (cumulative ? 'to date' : 'for this payday') + ': ' + n + ' × ' + money(w1) + ' = ' + money(adj) + ' (code ' + c.number + ', worked out as HMRC\'s tables do).');
      }
      var T = Math.floor(U / 100);
      if (U <= 0) { L = 0; steps.push('Taxable pay ' + (cumulative ? 'to date ' : '') + 'is ' + money(U) + ', so no tax is due' + (cumulative ? ' so far this year.' : '.')); }
      else {
        L = taxOnTaxable(T, n, P, bands);
        steps.push('Taxable pay ' + (cumulative ? 'to date ' : '') + money(T * 100, { whole: true }) + ' (rounded down to the pound), taxed through the ' + (c.region === 'S' ? 'Scottish ' : '') + 'bands for ' + n + ' ' + unitWord + (n > 1 ? 's' : '') + ' = ' + money(L) + '.');
      }
    }
    var tax = cumulative ? L - prevTax : L;
    if (cumulative) steps.push('Tax due to date ' + money(L) + ' − tax already taken ' + money(prevTax) + ' = ' + money(tax) + (tax < 0 ? ' (a refund through your pay)' : '') + '.');
    var limit = Math.floor(Math.max(0, pay) * 50 / 100);
    if (tax > limit) {
      steps.push('Capped at half of this payday\'s pay (' + money(limit) + '), HMRC\'s overriding limit; the rest carries forward.');
      tax = limit;
    }
    if (c.kind === 'NT' && cumulative && prevTax > 0) steps.push('With NT applied cumulatively, tax taken earlier in the year is refunded.');
    return { tax: tax, taxToDate: cumulative ? prevTax + tax : tax, payToDate: payToDate, basis: cumulative ? 'cumulative' : 'non-cumulative', period: n, steps: steps, code: c };
  }
  M.payeTax = payeTax;

  /* Income tax for a whole year on total taxable income (pence), with the personal
     allowance tapered above £100,000. Used for the year-end position. */
  function annualTax(income, yearKey, region, allowance) {
    var r = RATES[yearKey] || RATES['2026-27'];
    var pa = allowance == null ? r.pa : allowance;
    if (income > 10000000) pa = Math.max(0, pa - Math.floor((income - 10000000) / 200));
    var taxable = Math.max(0, income - pa * 100);
    var bands = r.bands[region === 'S' ? 'S' : 'rUK'];
    var tax = 0, lower = 0;
    bands.forEach(function (b) {
      var upper = b[0] === INF ? INF : b[0] * 100;
      if (taxable > lower) tax += (Math.min(taxable, upper) - lower) * b[1] / 100;
      lower = upper;
    });
    return { tax: Math.floor(tax), allowance: pa * 100, taxable: taxable };
  }
  M.annualTax = annualTax;

  /* ------------------------------------------------------------------ */
  /* National Insurance (employee Class 1), per pay period               */
  /* ------------------------------------------------------------------ */
  function niThresholds(yearKey, freq) {
    var r = (RATES[yearKey] || RATES['2026-27']).ni, f = FREQ[freq] || FREQ.monthly;
    function per(t) { return f.base === 'm' ? t.m * 100 : t.w * 100 * f.weeks; }
    return { lel: per(r.lel), pt: per(r.pt), uel: per(r.uel) };
  }
  M.niThresholds = niThresholds;
  function roundHalfDown(x) { var f = Math.floor(x); return x - f > 0.5 + 1e-9 ? f + 1 : f; }
  function niEmployee(o) {
    var letter = (o.letter || 'A').toUpperCase();
    var rates = NI_LETTERS[letter];
    var th = niThresholds(o.yearKey, o.freq);
    var pay = o.pay || 0;
    var steps = [];
    if (!rates) return { ni: null, steps: ['NI letter ' + letter + ' is not one HMRC uses, so NI cannot be checked.'] };
    var main = Math.max(0, Math.min(pay, th.uel) - th.pt), upper = Math.max(0, pay - th.uel);
    var raw = main * rates[0] / 10000 + upper * rates[1] / 10000;
    var ni = roundHalfDown(raw);
    if (pay <= th.pt) steps.push('Pay of ' + money(pay) + ' is not above the ' + money(th.pt) + ' primary threshold for one ' + FREQ[o.freq || 'monthly'].unit + ', so no NI is due.' + (pay >= th.lel ? ' Earnings above ' + money(th.lel) + ' still count towards your state pension.' : ''));
    else {
      steps.push((rates[0] / 100) + '% of ' + money(main) + ' (pay between ' + money(th.pt) + ' and ' + money(th.uel) + ')' + (upper ? ' + ' + (rates[1] / 100) + '% of ' + money(upper) + ' above ' + money(th.uel) : '') + ' = ' + money(ni) + ' (letter ' + letter + ').');
    }
    steps.push('NI is worked out on each payday on its own, and separately in each job: it is never refunded at the end of the year.');
    return { ni: ni, steps: steps, thresholds: th };
  }
  M.niEmployee = niEmployee;

  /* ------------------------------------------------------------------ */
  /* Student and postgraduate loans, per pay period                      */
  /* ------------------------------------------------------------------ */
  function loanThreshold(yearKey, plan, freq) {
    var r = RATES[yearKey] || RATES['2026-27'];
    var annual = r.loans[plan];
    if (annual == null) return null;
    var f = FREQ[freq] || FREQ.monthly;
    if (f.base === 'm') return Math.floor(annual * 100 / 12);
    return Math.floor(annual * 100 / 52) * f.weeks;
  }
  M.loanThreshold = loanThreshold;
  function loanDeduction(o) {
    var plan = o.plan;
    if (!plan || plan === 'none') return { amount: 0, steps: ['No loan set for this job.'] };
    var thr = loanThreshold(o.yearKey, plan, o.freq);
    if (thr == null) return { amount: null, steps: [LOAN_LABEL[plan] + ' deductions do not start until April 2026, so none are due in ' + (RATES[o.yearKey] || {}).label + '.'], notYet: true };
    var pct = plan === 'pgl' ? 6 : 9;
    var pay = o.pay || 0;
    var amount = pay > thr ? Math.floor((pay - thr) * pct / 10000) * 100 : 0;
    var steps = [pay > thr ? pct + '% of pay above the ' + LOAN_LABEL[plan] + ' threshold of ' + money(thr) + ': ' + pct + '% of ' + money(pay - thr) + ', rounded down to the pound = ' + money(amount) + '.'
      : 'Pay of ' + money(pay) + ' is below the ' + LOAN_LABEL[plan] + ' threshold of ' + money(thr) + ' for one ' + FREQ[o.freq || 'monthly'].unit + ', so nothing is due.'];
    return { amount: amount, threshold: thr, steps: steps };
  }
  M.loanDeduction = loanDeduction;

  /* ------------------------------------------------------------------ */
  /* Workplace pension (automatic enrolment), per pay period             */
  /* ------------------------------------------------------------------ */
  var AE_PERIOD = {
    weekly: { low: 12000, high: 96700, trigger: 19200 },
    fortnightly: { low: 24000, high: 193400, trigger: 38400 },
    fourweekly: { low: 48000, high: 386700, trigger: 76800 },
    monthly: { low: 52000, high: 418900, trigger: 83300 }
  };
  M.AE_PERIOD = AE_PERIOD;
  function pensionDeduction(o) {
    var p = o.pension || {};
    var steps = [];
    if (!p.status || p.status === 'none') return { amount: 0, steps: ['Not in the workplace pension in this job.'] };
    var th = AE_PERIOD[o.freq] || AE_PERIOD.monthly;
    var pct = isNum(p.eePct) ? p.eePct : 5;
    var base;
    if (p.basis === 'full') { base = o.pay; steps.push('Contributions are on all pay: ' + money(base) + '.'); }
    else if (p.basis === 'basic') { base = o.basicPay != null ? o.basicPay : o.pay; steps.push('Contributions are on basic pay: ' + money(base) + '.'); }
    else {
      base = Math.max(0, Math.min(o.pay, th.high) - th.low);
      steps.push('Contributions are on qualifying earnings: pay between ' + money(th.low) + ' and ' + money(th.high) + ' this ' + FREQ[o.freq || 'monthly'].unit + ' = ' + money(base) + '.');
    }
    var gross = Math.round(base * pct / 100);
    var amount = gross;
    if (p.method === 'ras') {
      amount = Math.round(gross * 0.8);
      steps.push(pct + '% = ' + money(gross) + '; under relief at source you pay 80% of it, ' + money(amount) + ', and the pension provider claims the other 20% from HMRC.');
    } else if (p.method === 'sacrifice') {
      steps.push('Salary sacrifice: ' + pct + '% = ' + money(gross) + ' comes off your pay before tax and NI, and is paid in by the employer.');
    } else {
      steps.push(pct + '% = ' + money(gross) + ', taken before tax (net pay arrangement), so it also lowers the pay that is taxed.');
    }
    return { amount: amount, gross: gross, base: base, steps: steps };
  }
  M.pensionDeduction = pensionDeduction;

  /* ------------------------------------------------------------------ */
  /* Minimum wage                                                        */
  /* ------------------------------------------------------------------ */
  function nmwRate(iso, age, apprentice) {
    var row = null;
    for (var i = 0; i < NMW.length; i++) if (NMW[i].from <= iso) row = NMW[i];
    if (!row) row = NMW[0];
    var band, rate;
    if (apprentice && (age == null || age < 19 || apprentice === 'first-year')) { band = 'apprentice'; rate = row.app; }
    else if (age == null || age >= 21) { band = age == null ? '21 and over (age not set)' : '21 and over'; rate = row.a21; }
    else if (age >= 18) { band = '18 to 20'; rate = row.a18; }
    else { band = 'under 18'; rate = row.u18; }
    return { rate: rate, band: band, from: row.from };
  }
  M.nmwRate = nmwRate;

  /* ------------------------------------------------------------------ */
  /* Reading payslips                                                    */
  /* ------------------------------------------------------------------ */
  /* Each label: [pattern, field, group, type]. Groups: meta, pay, ded (deduction),
     add (paid on top after tax), er (employer only), total, ytd, skip.
     Order matters: longer and more specific labels come first. */
  var YTD = '(?:\\s*(?:to\\s+date|ytd|y\\.?t\\.?d\\.?|year\\s+to\\s+date|td|cumulative|cum\\.?))';
  var LABELS = [
    ['(?:ni|nat(?:ional)?\\.?\\s*ins(?:urance)?)\\s*(?:no\\.?|number)', 'niNumber', 'skip'],
    ['employee\\s*(?:no\\.?|number|id|ref)|payroll\\s*(?:no\\.?|number|id)|staff\\s*(?:no\\.?|number|id)|works\\s*no\\.?', 'employeeNo', 'skip'],
    ['tax\\s*code', 'code', 'meta'],
    ['(?:ni|nic|nat(?:ional)?\\.?\\s*ins(?:urance)?)\\s*(?:letter|category|cat\\.?|table|code)', 'niLetter', 'meta'],
    ['(?:pay(?:ment)?|process(?:ed)?|paid)\\s*date|date\\s*(?:of\\s*payment|paid)|pay\\s*day', 'payDate', 'meta'],
    ['period\\s*(?:end(?:ing)?|to)|pay\\s*period\\s*end|week\\s*ending|w\\/e|period\\s*end\\s*date', 'periodEnd', 'meta'],
    ['period\\s*(?:start|from|beginning)', 'periodStart', 'meta'],
    ['tax\\s*(?:period|week|month|wk|mth)|pay\\s*period|period\\s*(?:no\\.?|number)|week\\s*no\\.?|month\\s*no\\.?', 'period', 'meta'],
    ['pay\\s*(?:frequency|freq\\.?|basis)|frequency', 'freq', 'meta'],
    ['tax\\s*year', 'taxYear', 'meta'],
    ['(?:taxable\\s*(?:pay|gross)|gross\\s*for\\s*tax|tax(?:able)?\\s*gross)' + YTD, 'taxable', 'ytd'],
    ['(?:gross\\s*for\\s*ni|ni(?:c|\\s*)?able\\s*(?:pay|gross|earnings)?|earnings\\s*for\\s*ni)' + YTD, 'niable', 'ytd'],
    ['(?:total\\s*)?gross(?:\\s*pay)?' + YTD, 'gross', 'ytd'],
    ['(?:paye|income)?\\s*tax(?:\\s*paid)?' + YTD, 'tax', 'ytd'],
    ['(?:employee\\s*|ee\\s*)?(?:ni|nic|nat(?:ional)?\\.?\\s*ins(?:urance)?)(?:\\s*\\(ee\\))?' + YTD, 'ni', 'ytd'],
    ['student\\s*loan' + YTD, 'sl', 'ytd'],
    ['(?:pg|postgrad(?:uate)?)\\s*loan' + YTD, 'pgl', 'ytd'],
    ['(?:employee\\s*|ee\\s*)?pension' + YTD, 'pension', 'ytd'],
    ['net\\s*pay' + YTD, 'net', 'ytd'],
    ['taxable\\s*pay(?:\\s*this\\s*period)?|gross\\s*for\\s*tax', 'taxablePay', 'total'],
    ['ni(?:c|\\s*)?able\\s*pay|earnings\\s*for\\s*ni|gross\\s*for\\s*ni', 'niablePay', 'total'],
    ['(?:employer|er|employer\'s)\\s*(?:pension|pens\\.?)(?:\\s*contribution)?', 'erPension', 'er'],
    ['(?:employer|er|employer\'s)\\s*(?:ni|nic|national\\s*insurance)', 'erNI', 'er'],
    ['total\\s*deductions', 'deductions', 'total'],
    ['net\\s*pay|take[\\s-]*home(?:\\s*pay)?|net\\s*(?:payment|amount|wage|salary)|amount\\s*paid|net\\b', 'net', 'total'],
    ['(?:total\\s*)?gross\\s*pay|total\\s*(?:gross|pay(?:ments)?|earnings|payments)|gross\\s*(?:earnings|wages)|gross\\b', 'gross', 'total'],
    ['salary\\s*sacrifice(?:\\s*pension)?|pension\\s*(?:salary\\s*)?sacrifice', 'sacrifice', 'pay', 'sacrifice'],
    ['statutory\\s*sick\\s*pay|\\bssp\\b', 'ssp', 'pay', 'ssp'],
    ['statutory\\s*(?:maternity|paternity|adoption)\\s*pay|\\bs[mpa]p\\b', 'smp', 'pay', 'smp'],
    ['holiday\\s*pay|hol(?:iday)?\\.?\\s*(?:pay|accrued|rolled[\\s-]*up)|annual\\s*leave|holiday', 'holiday', 'pay', 'holiday'],
    ['overtime|o\\/t\\b|extra\\s*hours', 'overtime', 'pay', 'overtime'],
    ['sunday\\s*(?:premium|pay|rate)?|bank\\s*hol(?:iday)?\\s*(?:premium|pay|rate)?|night\\s*(?:premium|shift|rate)|unsocial(?:\\s*hours)?|premium|enhancement|late\\s*shift', 'premium', 'pay', 'premium'],
    ['bonus|commission|incentive', 'bonus', 'pay', 'bonus'],
    ['tips|tronc|service\\s*charge|gratuit(?:y|ies)', 'tips', 'pay', 'tips'],
    ['back\\s*pay|arrears|pay\\s*adjustment|underpayment', 'backpay', 'pay', 'backpay'],
    ['training(?:\\s*pay)?|induction', 'training', 'pay', 'training'],
    ['sick\\s*pay|company\\s*sick', 'sick', 'pay', 'sick'],
    ['basic\\s*(?:pay|hours|salary|rate)?|hourly\\s*(?:pay|rate)?|hours\\s*worked|standard\\s*hours|salary|wages|normal\\s*hours', 'basic', 'pay', 'basic'],
    ['tax\\s*(?:refund|rebate)|(?:paye|income)\\s*tax(?:\\s*(?:refund|rebate))?|\\bpaye\\b|tax\\s*deducted|\\btax\\b', 'tax', 'ded', 'tax'],
    ['(?:employee\\s*|ee\\s*)?(?:national\\s*insurance|nat\\.?\\s*ins\\.?|\\bnic\\b|\\bnics\\b|\\bni\\b)(?:\\s*\\(?ee\\)?)?|ee\\s*ni', 'ni', 'ded', 'ni'],
    ['student\\s*loan(?:\\s*(?:plan\\s*\\d|deduction))?|\\bslc\\b|\\bsl\\b', 'sl', 'ded', 'sl'],
    ['postgrad(?:uate)?\\s*loan|pg\\s*loan|\\bpgl\\b', 'pgl', 'ded', 'pgl'],
    ['(?:employee\\s*|ee\\s*)?pension(?:\\s*(?:ee|contribution|contrib\\.?|deduction))?|workplace\\s*pension|auto[\\s-]*enrol(?:ment)?', 'pension', 'ded', 'pension'],
    ['expenses|mileage|reimbursement', 'expenses', 'add', 'expenses'],
    ['staff\\s*(?:tab|meal|food|purchase|discount\\s*purchase)s?|uniform|canteen|meals?|union(?:\\s*fees?)?|advance|loan\\s*repayment|attachment(?:\\s*of\\s*earnings)?|parking|cycle\\s*to\\s*work|till\\s*shortage|shortage|breakage|deduction|charity|give\\s*as\\s*you\\s*earn', 'other', 'ded', 'other']
  ].map(function (l) { return { re: new RegExp('(?:^|[^a-z0-9])(' + l[0] + ')(?![a-z])', 'ig'), field: l[1], group: l[2], type: l[3] || l[1] }; });
  M.LABELS = LABELS;

  var NUM_RE = /\(?[-−]?\s?(?:£|£)?\s?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?-?|\(?[-−]?\s?(?:£|£)?\s?\d+(?:\.\d+)?\)?-?/g;
  var CODE_RE = /\b([SC]?(?:\d{1,4}[LMNT]|K\d{1,4}|BR|D[0-3]|NT|0T)(?:\s*[\/-]?\s*(?:W1|M1|X|WK1|MTH1))?)\b/i;
  var DATE_RE = /\b(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?\s+\d{2,4}|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4})\b/;

  function findLabels(line) {
    var hits = [];
    LABELS.forEach(function (lab, idx) {
      lab.re.lastIndex = 0; var m;
      while ((m = lab.re.exec(line))) {
        var start = m.index + m[0].indexOf(m[1]);
        hits.push({ start: start, end: start + m[1].length, lab: lab, idx: idx, text: m[1] });
        if (lab.re.lastIndex === m.index) lab.re.lastIndex++;
      }
    });
    hits.sort(function (a, b) { return a.start - b.start || a.idx - b.idx || b.end - a.end; });
    var out = [], lastEnd = -1;
    hits.forEach(function (h) { if (h.start >= lastEnd) { out.push(h); lastEnd = h.end; } });
    return out;
  }

  function numbersIn(seg) {
    var out = [], m; NUM_RE.lastIndex = 0;
    var s = seg.replace(DATE_RE, ' ');
    while ((m = NUM_RE.exec(s))) {
      var tok = m[0].trim();
      var p = parseMoney(tok);
      if (p != null) out.push({ text: tok, pence: p, value: p / 100, decimals: (tok.split('.')[1] || '').replace(/\D/g, '').length });
    }
    return out;
  }

  function parseFreq(s) {
    var t = lc(s);
    if (/four[\s-]*week|4[\s-]*week|4wk|lunar/.test(t)) return 'fourweekly';
    if (/fortnight|2[\s-]*week|bi-?week/.test(t)) return 'fortnightly';
    if (/week|wkly/.test(t)) return 'weekly';
    if (/month|mthly|calendar/.test(t)) return 'monthly';
    return null;
  }
  M.parseFreq = parseFreq;

  /* Read text copied from a payslip (for example from a PDF). Returns a payslip
     object plus a list of what was read and from where. */
  function parsePayslipText(text, opts) {
    opts = opts || {};
    var lines = String(text || '').replace(/^﻿/, '').split(/\r?\n/);
    var slip = newSlip({ source: { kind: 'text', name: opts.name || 'Pasted payslip' } });
    var read = slip.read, warnings = slip.warnings;
    var hasYtdColumn = lines.some(function (l) { return !/\d/.test(l) && /(year\s*to\s*date|\bytd\b|to\s*date|cumulative)/i.test(l) && /(amount|this\s*period|current|payments|deductions|description|value)/i.test(l); });
    var hasUnitsRate = lines.some(function (l) { return /\b(units|hours|hrs|qty|quantity)\b/i.test(l) && /\brate\b/i.test(l); });
    function note(field, value, line, label) { read.push({ field: field, value: value, line: clean(line), label: label }); }
    for (var li = 0; li < lines.length; li++) {
      var line = lines[li];
      if (!clean(line)) continue;
      var range = line.match(new RegExp(DATE_RE.source + '\\s*(?:to|-|\u2013|until|\\/)\\s*' + DATE_RE.source, 'i'));
      if (range && /period|week|dates|from|pay\s*for/i.test(line) && !/pay(ment)?\s*date|paid/i.test(line)) {
        var d1 = parseDate(range[1]), d2 = parseDate(range[2]);
        if (d1 && d2 && d2 >= d1) { slip.periodStart = d1; slip.periodEnd = d2; note('periodStart', d1, line, 'period'); note('periodEnd', d2, line, 'period'); continue; }
      }
      if (slip.employer == null && li < 4 && !/\d/.test(line) && !findLabels(line).length && !/^(payslip|pay\s*slip|pay\s*advice|pay\s*statement|statement|private|confidential|employee|payments?|deductions?)\b/i.test(clean(line)) && clean(line).length >= 3 && clean(line).length <= 60) {
        slip.employer = clean(line).replace(/\b(ltd|limited)\.?$/i, function (x) { return x; });
        note('employer', slip.employer, line, '');
        continue;
      }
      var labs = findLabels(line);
      if (!labs.length) {
        var pm = line.match(/\b(?:tax\s*)?(month|mth|week|wk)\s*\.?\s*(\d{1,2})\b|\b(M|W|Wk|Mth)(\d{1,2})\b/i);
        if (pm && slip.period == null && !/W1|M1/i.test(pm[0])) {
          var pnum = +(pm[2] || pm[4]); if (pnum >= 1 && pnum <= 54) { slip.period = pnum; slip.periodWord = /^m/i.test(pm[1] || pm[3]) ? 'month' : 'week'; note('period', pnum, line, pm[0]); }
        }
        if (slip.freq == null) { var fq = parseFreq(line); if (fq && /\b(pay|paid|frequency|weekly|monthly|fortnightly)\b/i.test(line)) { slip.freq = fq; note('freq', fq, line, ''); } }
        continue;
      }
      /* Column header row: several meta labels, no values on this line. */
      var metaOnly = labs.length >= 2 && labs.every(function (h) { return h.lab.group === 'meta' || h.lab.group === 'skip'; });
      var restAfterLabels = line; labs.slice().reverse().forEach(function (h) { restAfterLabels = restAfterLabels.slice(0, h.start) + ' '.repeat(h.end - h.start) + restAfterLabels.slice(h.end); });
      if (metaOnly && !/[0-9]/.test(restAfterLabels) && li + 1 < lines.length) {
        var next = lines[li + 1];
        var cells = splitCells(next);
        if (cells.length === labs.length) {
          labs.forEach(function (h, k) { applyMeta(slip, h.lab.field, cells[k].text, next, h.text, note); });
          li++; continue;
        }
        if (cells.length > 1 && !findLabels(next).some(function (h) { return h.lab.group === 'meta'; })) {
          /* More or fewer columns than labels (for example an unlabelled name column):
             give each label the value that starts nearest to it. */
          var taken = {};
          labs.forEach(function (h) {
            var best = -1, bd = 1e9;
            cells.forEach(function (c, k) { var d = Math.abs(c.start - h.start); if (!taken[k] && d < bd) { bd = d; best = k; } });
            if (best >= 0 && bd <= 12) { taken[best] = true; applyMeta(slip, h.lab.field, cells[best].text, next, h.text, note); }
          });
          li++; continue;
        }
      }
      labs.forEach(function (h, k) {
        var segEnd = k + 1 < labs.length ? labs[k + 1].start : line.length;
        var seg = line.slice(h.end, segEnd).replace(/^[\s:=]+/, '').replace(/^[\-\u2013.]+(?=\s|$)/, '').replace(/^\s+/, '');
        var lab = h.lab;
        if (lab.group === 'skip') { if (lab.field === 'niNumber') note('niNumber', '(ignored)', 'National Insurance number found and ignored: it is not needed and is not kept.', h.text); return; }
        if (lab.group === 'meta') {
          var val = clean(seg);
          if (!val && li + 1 < lines.length && !findLabels(lines[li + 1]).length && splitCells(lines[li + 1]).length === 1) val = clean(lines[li + 1]);
          applyMeta(slip, lab.field, val, line, h.text, note);
          return;
        }
        var nums = numbersIn(seg);
        if (!nums.length) return;
        if (lab.group === 'ytd') {
          slip.ytd[lab.field] = nums[nums.length - 1].pence; note('ytd.' + lab.field, slip.ytd[lab.field], line, h.text); return;
        }
        if (lab.group === 'total') {
          var tv = nums[0].pence;
          if (lab.field === 'gross') slip.totals.gross = tv;
          else if (lab.field === 'net') slip.totals.net = tv;
          else if (lab.field === 'deductions') slip.totals.deductions = tv;
          else if (lab.field === 'taxablePay') slip.totals.taxable = tv;
          else if (lab.field === 'niablePay') slip.totals.niable = tv;
          if (hasYtdColumn && nums.length >= 2) {
            var yk = { gross: 'gross', net: 'net', taxablePay: 'taxable', niablePay: 'niable' }[lab.field];
            if (yk && slip.ytd[yk] == null) slip.ytd[yk] = nums[nums.length - 1].pence;
          }
          note(lab.field, tv, line, h.text); return;
        }
        var item = { group: lab.group, type: lab.type, label: clean(h.text + (lab.group === 'pay' ? ' ' + seg.replace(NUM_RE, ' ').replace(/\u00a3/g, ' ').replace(/(^|\s)[@x\u00d7*](?=\s|$)/gi, ' ') : '')).replace(/\s+/g, ' ').trim(), units: null, rate: null, amount: null };
        var ns = nums.slice();
        var ytdVal = null;
        if (hasYtdColumn && ns.length >= 2 && (lab.group !== 'pay' || ns.length >= 4 || !hasUnitsRate)) { ytdVal = ns.pop(); }
        if (lab.group === 'pay' && ns.length >= 3) {
          var u = ns[ns.length - 3].value, r = ns[ns.length - 2].value, a = ns[ns.length - 1].pence;
          item.units = u; item.rate = Math.round(r * 100); item.amount = a;
          if (Math.abs(Math.round(u * r * 100) - a) > 2 && Math.abs(Math.round(u * r * 100) - a) > Math.abs(a) * 0.01) warnings.push('"' + clean(line) + '": ' + u + ' × ' + money(Math.round(r * 100)) + ' is not ' + money(a) + '.');
        } else if (lab.group === 'pay' && ns.length === 2) {
          var x = ns[0], y = ns[1];
          if (x.value <= 120 && y.value >= x.value && (y.pence % 1 === 0)) {
            item.units = x.value; item.amount = y.pence;
            if (x.value > 0) { var rr = Math.round(y.pence / x.value); if (Math.abs(rr * x.value - y.pence) <= x.value) item.rate = rr; }
          } else { item.amount = y.pence; }
        } else {
          item.amount = ns[ns.length - 1].pence;
        }
        if (lab.type === 'sacrifice' && item.amount > 0) item.amount = -item.amount;
        if (ytdVal && lab.group === 'ded') { var key = lab.type === 'other' ? null : lab.type; if (key && slip.ytd[key] == null) slip.ytd[key] = ytdVal.pence; }
        if (lab.group === 'ded' && lab.type === 'tax' && /refund|rebate/i.test(h.text + ' ' + seg)) item.amount = -Math.abs(item.amount);
        else if (lab.group === 'ded' && lab.type === 'tax' && /\bR\b|\bCR\b/.test(seg.replace(NUM_RE, ''))) item.amount = -Math.abs(item.amount);
        else if (lab.group === 'add' || lab.group === 'er' || (lab.group === 'ded' && lab.type !== 'tax')) item.amount = Math.abs(item.amount);
        slip.items.push(item);
        note(lab.group + '.' + lab.type, item.amount, line, h.text);
      });
    }
    if (!slip.payDate) warnings.push('No pay date found. Add it, or the payslip cannot be placed in a tax year.');
    if (!slip.items.some(function (i) { return i.group === 'pay'; }) && slip.totals.gross == null) warnings.push('No pay lines or gross pay found.');
    finishSlip(slip);
    return slip;
  }
  M.parsePayslipText = parsePayslipText;

  /* Cells of a line laid out in columns (tabs, two or more spaces or bars), with where each starts. */
  function splitCells(line) {
    var out = [], re = /[^\t |]+(?: [^\t |]+)*/g, m;
    while ((m = re.exec(line))) out.push({ text: m[0], start: m.index });
    return out;
  }
  M.splitCells = splitCells;

  function applyMeta(slip, field, val, line, label, note) {
    if (!val) return;
    if (field === 'code') {
      var cm = val.match(CODE_RE) || line.match(CODE_RE);
      if (cm) { slip.code = clean(cm[1]).toUpperCase(); note('code', slip.code, line, label); }
    } else if (field === 'niLetter') {
      var nm = val.match(/^\(?([A-Z])\)?(\b|$)/i);
      if (nm && NI_LETTERS[nm[1].toUpperCase()]) { slip.niLetter = nm[1].toUpperCase(); note('niLetter', slip.niLetter, line, label); }
    } else if (field === 'payDate' || field === 'periodEnd' || field === 'periodStart') {
      var dm = val.match(DATE_RE); var d = dm ? parseDate(dm[1]) : parseDate(val);
      if (d) { slip[field] = d; note(field, d, line, label); }
    } else if (field === 'period') {
      var m = val.match(/(?:(month|mth|m|week|wk|w)\s*\.?\s*)?(\d{1,2})\b/i);
      if (m && +m[2] >= 1 && +m[2] <= 54) { slip.period = +m[2]; if (m[1]) slip.periodWord = /^m/i.test(m[1]) ? 'month' : 'week'; note('period', slip.period, line, label); }
      var fq = parseFreq(val); if (fq && !slip.freq) slip.freq = fq;
    } else if (field === 'freq') {
      var f = parseFreq(val); if (f) { slip.freq = f; note('freq', f, line, label); }
    } else if (field === 'taxYear') {
      var ty = val.match(/(20\d\d)\s*[\/-]\s*(\d{2,4})/); if (ty) { slip.taxYear = ty[1] + '-' + ty[2].slice(-2); note('taxYear', slip.taxYear, line, label); }
    }
  }

  var slipSeq = 0;
  function newSlip(o) {
    slipSeq++;
    return { id: 's' + slipSeq + '-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 6), jobId: null, employer: null, payDate: null, period: null, periodWord: null, periodStart: null, periodEnd: null,
      freq: null, code: null, niLetter: null, items: [], totals: { gross: null, deductions: null, net: null, taxable: null, niable: null }, ytd: {},
      source: o && o.source || { kind: 'form', name: 'Typed in' }, read: [], warnings: [], note: '' };
  }
  M.newSlip = newSlip;

  /* Sum the parts and fill in totals that the payslip did not print. */
  function finishSlip(slip) {
    var pay = 0, ded = 0, add = 0, havePay = false;
    slip.items.forEach(function (i) {
      if (!isNum(i.amount)) return;
      if (i.group === 'pay') { pay += i.amount; havePay = true; }
      else if (i.group === 'ded') ded += i.amount;
      else if (i.group === 'add') add += i.amount;
    });
    slip.sums = { pay: havePay ? pay : null, ded: ded, add: add };
    if (slip.totals.gross == null && havePay) slip.totals.gross = pay;
    if (slip.totals.deductions == null) slip.totals.deductions = ded;
    if (slip.taxYear == null && slip.payDate) slip.taxYear = taxYearKey(slip.payDate);
    return slip;
  }
  M.finishSlip = finishSlip;

  function itemAmount(slip, type) {
    var t = 0, found = false;
    slip.items.forEach(function (i) { if (i.group === 'ded' && i.type === type && isNum(i.amount)) { t += i.amount; found = true; } });
    return found ? t : null;
  }
  M.itemAmount = itemAmount;
  function payOfType(slip, types) {
    var t = 0;
    slip.items.forEach(function (i) { if (i.group === 'pay' && types.indexOf(i.type) >= 0 && isNum(i.amount)) t += i.amount; });
    return t;
  }

  /* ------------------------------------------------------------------ */
  /* Payslip spreadsheets and payroll exports (one row per payslip, or    */
  /* one row per payslip line)                                           */
  /* ------------------------------------------------------------------ */
  var COLS = [
    ['payDate', /^(pay(ment)?\s*date|date\s*paid|paid\s*(on|date)|process(ed)?\s*date|date|date\s*of\s*payment|pay\s*day|paid)$/],
    ['employer', /^(employer|company|organisation|organization|business|job|workplace|employer\s*name|site)$/],
    ['period', /^(tax\s*)?(period|week|month|wk|mth|period\s*no\.?|tax\s*period|week\s*no\.?|month\s*no\.?)$/],
    ['periodEnd', /^(period\s*end(ing)?(\s*date)?|(week|wk)\s*end(ing)?|w\/e(\s*date)?|period\s*to)$/],
    ['periodStart', /^(period\s*start|period\s*from|week\s*start(ing)?)$/],
    ['freq', /^(pay\s*)?(frequency|freq|basis)$/],
    ['code', /^(tax\s*(code|cd)|code)$/],
    ['niLetter', /^(ni|nic)\s*(letter|category|cat|table)$/],
    ['hours', /^(hours(\s*paid|\s*worked)?|basic\s*hours|units|hrs|qty)$/],
    ['rate', /^(rate|hourly\s*rate|rate\s*per\s*hour|basic\s*rate|pay\s*rate)$/],
    ['basic', /^(basic(\s*pay)?|basic\s*amount|salary|wages|hourly\s*pay)$/],
    ['overtime', /^(overtime|o\/t|overtime\s*pay)$/],
    ['holiday', /^(holiday(\s*pay)?|hol\s*pay|annual\s*leave)$/],
    ['premium', /^(premium|sunday\s*premium|enhancements?|night\s*premium|unsocial)$/],
    ['bonus', /^(bonus|commission)$/],
    ['tips', /^(tips|tronc|service\s*charge)$/],
    ['ssp', /^(ssp|statutory\s*sick\s*pay|sick\s*pay)$/],
    ['otherPay', /^(other\s*pay|other\s*earnings|additions?|adjustments?)$/],
    ['sacrifice', /^(salary\s*sacrifice|sacrifice)$/],
    ['gross', /^(gross(\s*pay)?(\s*this\s*period)?|total\s*gross|total\s*pay|gross\s*earnings|total\s*payments|total\s*earnings)$/],
    ['taxable', /^(taxable\s*pay|taxable\s*gross|gross\s*for\s*tax)$/],
    ['tax', /^(tax|paye|paye\s*tax|income\s*tax|tax\s*deducted|tax\s*paid|income\s*tax\s*paid)$/],
    ['ni', /^(ni|nic|nics|national\s*insurance|employee\s*nic?|ees?\s*nic?|nic?\s*\(?ees?\)?|ees?'?\s*nic?)$/],
    ['sl', /^(student\s*loan|sl|student\s*loan\s*(deduction|repayment)|sl\s*deduction)$/],
    ['pgl', /^(postgrad(uate)?\s*loan|pgl|pg\s*loan)$/],
    ['pension', /^(pension|employee\s*pension|ee\s*pension|pension\s*\(ee\)|pension\s*contribution)$/],
    ['erPension', /^(employer\s*pension|er\s*pension|pension\s*\(er\))$/],
    ['otherDed', /^(other\s*deductions?|deductions?\s*other|misc(ellaneous)?\s*deductions?|staff\s*tab|uniform)$/],
    ['otherDedLabel', /^(other\s*deduction\s*(description|label|for)|deduction\s*description|deduction\s*note)$/],
    ['expenses', /^(expenses|mileage|reimbursements?)$/],
    ['net', /^(nett?(\s*pay)?(\s*this\s*period)?|take\s*home(\s*pay)?|net\s*payment|amount\s*paid)$/],
    ['ytdTaxable', /^(taxable(\s*pay)?\s*(ytd|to\s*date|td)|ytd\s*taxable(\s*pay)?|gross\s*for\s*tax\s*(ytd|to\s*date|td))$/],
    ['ytdTax', /^(tax\s*(paid\s*)?(ytd|to\s*date|td)|ytd\s*tax|paye\s*(ytd|to\s*date|td))$/],
    ['ytdGross', /^(gross\s*(pay\s*)?(ytd|to\s*date)|ytd\s*gross)$/],
    ['ytdNI', /^(ni\s*(ytd|to\s*date)|ytd\s*ni|employee\s*ni\s*(ytd|to\s*date))$/],
    ['element', /^(element|description|pay\s*element|item|component|payment\s*type|line|pay\s*item)$/],
    ['amount', /^(amount|value|total|this\s*period)$/],
    ['note', /^(notes?|comments?|memo)$/]
  ];
  M.COLS = COLS;
  function headerKey(cell, cols) {
    var h = lc(cell).replace(/[_]+/g, ' ').replace(/[££()]/g, function (c) { return c === '(' || c === ')' ? c : ''; }).replace(/\s*\(\s*\)\s*/g, '').trim();
    h = h.replace(/\s+/g, ' ');
    for (var i = 0; i < cols.length; i++) if (cols[i][1].test(h)) return cols[i][0];
    return null;
  }
  M.headerKey = headerKey;
  /* Friendly names for the columns a table can hold, for the column picker. */
  M.COLUMN_NAMES = {
    payslips: [['payDate', 'Pay date'], ['employer', 'Employer'], ['period', 'Tax week or month'], ['periodStart', 'Period start'], ['periodEnd', 'Period end'], ['freq', 'Pay frequency'],
      ['code', 'Tax code'], ['niLetter', 'NI letter'], ['hours', 'Hours paid'], ['rate', 'Hourly rate'], ['basic', 'Basic pay'], ['overtime', 'Overtime'], ['holiday', 'Holiday pay'],
      ['premium', 'Premium'], ['bonus', 'Bonus'], ['tips', 'Tips or tronc'], ['ssp', 'Sick pay'], ['otherPay', 'Other pay'], ['sacrifice', 'Salary sacrifice'], ['gross', 'Gross pay'],
      ['taxable', 'Taxable pay'], ['tax', 'Tax'], ['ni', 'National Insurance'], ['sl', 'Student loan'], ['pgl', 'Postgraduate loan'], ['pension', 'Pension'], ['erPension', 'Employer pension'],
      ['otherDed', 'Other deductions'], ['otherDedLabel', 'What the deduction is'], ['expenses', 'Expenses'], ['net', 'Take-home pay'], ['ytdTaxable', 'Taxable pay to date'], ['ytdTax', 'Tax to date'],
      ['ytdGross', 'Gross to date'], ['ytdNI', 'NI to date'], ['element', 'Line description (one row per line)'], ['amount', 'Amount (one row per line)'], ['note', 'Notes']],
    shifts: [['date', 'Date'], ['start', 'Start'], ['end', 'End'], ['breakMins', 'Break (minutes)'], ['breakHours', 'Break (hours)'], ['hours', 'Hours'], ['employer', 'Employer or place'],
      ['employee', 'Name'], ['status', 'Status'], ['role', 'Role']]
  };

  /* Turn CSV text of payslips into payslip objects. */
  function importPayslipCSV(text, opts) {
    opts = opts || {};
    var parsed = parseCSV(text);
    var rows = parsed.rows;
    var problems = [];
    var hi = findHeader(rows, function (c) { return !!headerKey(c, COLS); }, 2);
    var chosen = opts.columns && opts.columns.length ? opts.columns : null;
    if (hi < 0) {
      hi = firstFilledRow(rows);
      if (hi < 0) return { slips: [], problems: [{ row: 0, reason: 'The file is empty.' }], columns: [] };
      if (!chosen) return { slips: [], problems: [{ row: hi + 1, reason: 'Could not tell which column is which. Pick what each column holds under "Columns" and the file is read again.' }], columns: rows[hi].map(function (h) { return { name: clean(h), key: null }; }), headerRow: hi + 1, needsMapping: true };
    }
    var header = rows[hi];
    var keys = chosen ? header.map(function (h, i) { return chosen[i] || null; }) : header.map(function (h) { return headerKey(h, COLS); });
    var columns = header.map(function (h, i) { return { name: clean(h), key: keys[i] }; });
    var unused = columns.filter(function (c) { return !c.key && c.name; }).map(function (c) { return c.name; });
    var titleGuess = null;
    for (var t = 0; t < hi; t++) {
      var filled = rows[t].map(clean).filter(Boolean);
      if (filled.length === 1 && !/\d/.test(filled[0])) { titleGuess = filled[0].replace(/\s+[-:|\u2013]\s+.*$/, '').replace(/\b(my\s+)?(payslips?|pay\s*slips?|payroll|export|history|report|statement)\b.*$/i, '').trim() || null; break; }
    }
    if (keys.indexOf('payDate') < 0) return { slips: [], problems: [{ row: hi + 1, reason: 'No column holds the pay date. Pick it under "Columns".' }], columns: columns, headerRow: hi + 1, needsMapping: true };
    var long = keys.indexOf('element') >= 0 && keys.indexOf('amount') >= 0;
    var slips = [];
    var byKey = {};
    for (var r = hi + 1; r < rows.length; r++) {
      var row = rows[r];
      if (!row.some(function (c) { return clean(c); })) continue;
      var rec = {};
      keys.forEach(function (k, i) { if (k && rec[k] == null) rec[k] = row[i]; });
      var rowNo = r + 1;
      if (/^(total|totals|sum|grand total)\b/i.test(clean(row[0])) || /^(total|totals)$/i.test(clean(rec.employer || ''))) { problems.push({ row: rowNo, reason: 'Totals row skipped.' }); continue; }
      var pd = parseDate(rec.payDate);
      if (!pd) { problems.push({ row: rowNo, reason: rec.payDate ? 'Pay date "' + clean(rec.payDate) + '" could not be read.' : 'No pay date.' }); continue; }
      var emp = clean(rec.employer) || opts.employer || titleGuess || opts.fallback || '';
      var key = emp + '|' + pd;
      var slip = long ? byKey[key] : null;
      if (!slip) {
        slip = newSlip({ source: { kind: 'csv', name: opts.name || 'Spreadsheet', row: rowNo } });
        slip.payDate = pd; slip.employer = emp || null;
        slips.push(slip); byKey[key] = slip;
      }
      if (rec.period != null && clean(rec.period)) { var pm = clean(rec.period).match(/(\d{1,2})/); if (pm) slip.period = +pm[1]; var fq0 = parseFreq(rec.period); if (fq0 && !slip.freq) slip.freq = fq0; if (/^m/i.test(clean(rec.period))) slip.periodWord = 'month'; }
      if (rec.periodEnd) slip.periodEnd = parseDate(rec.periodEnd) || slip.periodEnd;
      if (rec.periodStart) slip.periodStart = parseDate(rec.periodStart) || slip.periodStart;
      if (rec.freq) slip.freq = parseFreq(rec.freq) || slip.freq;
      if (rec.code && clean(rec.code)) slip.code = clean(rec.code).toUpperCase();
      if (rec.niLetter && clean(rec.niLetter)) { var nl = clean(rec.niLetter).toUpperCase().charAt(0); if (NI_LETTERS[nl]) slip.niLetter = nl; }
      if (rec.note) slip.note = clean(rec.note);
      var bad = [];
      function mon(k) {
        if (rec[k] == null || clean(rec[k]) === '' || /^(-|n\/a|na|none)$/i.test(clean(rec[k]))) return null;
        var v = parseMoney(rec[k]); if (v == null) bad.push(columns[keys.indexOf(k)].name + ' "' + clean(rec[k]) + '"'); return v;
      }
      if (long) {
        var el = clean(rec.element), amt = mon('amount');
        if (el && amt != null) {
          var labs = findLabels(el);
          var lab = labs.length ? labs[0].lab : null;
          var hrs = parseNumber(rec.hours), rt = rec.rate != null && clean(rec.rate) ? parseMoney(rec.rate) : null;
          if (lab && (lab.group === 'pay' || lab.group === 'ded' || lab.group === 'add' || lab.group === 'er')) {
            slip.items.push({ group: lab.group, type: lab.type, label: el, units: hrs, rate: rt, amount: lab.group === 'pay' ? (lab.type === 'sacrifice' ? -Math.abs(amt) : amt) : (lab.type === 'tax' ? (/refund|rebate/i.test(el) ? -Math.abs(amt) : amt) : Math.abs(amt)) });
          } else if (lab && lab.group === 'total') {
            if (lab.field === 'gross') slip.totals.gross = amt; else if (lab.field === 'net') slip.totals.net = amt; else if (lab.field === 'taxablePay') slip.totals.taxable = amt;
          } else if (lab && lab.group === 'ytd') { slip.ytd[lab.field] = amt; }
          else problems.push({ row: rowNo, reason: 'Line "' + el + '" not recognised; counted as other pay if positive. Check it.' }), slip.items.push({ group: amt >= 0 ? 'pay' : 'ded', type: 'other', label: el, units: null, rate: null, amount: Math.abs(amt) });
        }
      } else {
        var hours = rec.hours != null && clean(rec.hours) ? parseNumber(rec.hours) : null;
        var rate = rec.rate != null && clean(rec.rate) ? parseMoney(rec.rate) : null;
        var basic = mon('basic');
        if (basic == null && hours != null && rate != null) basic = Math.round(hours * rate);
        if (basic != null) slip.items.push({ group: 'pay', type: 'basic', label: 'Basic pay', units: hours, rate: rate, amount: basic });
        [['overtime', 'Overtime'], ['holiday', 'Holiday pay'], ['premium', 'Premium'], ['bonus', 'Bonus'], ['tips', 'Tips and tronc'], ['ssp', 'Statutory Sick Pay'], ['otherPay', 'Other pay']].forEach(function (p) {
          var v = mon(p[0]); if (v != null && v !== 0) slip.items.push({ group: 'pay', type: p[0] === 'otherPay' ? 'other' : p[0], label: p[1], units: null, rate: null, amount: v });
        });
        var sac = mon('sacrifice'); if (sac) slip.items.push({ group: 'pay', type: 'sacrifice', label: 'Salary sacrifice', units: null, rate: null, amount: -Math.abs(sac) });
        [['tax', 'Tax'], ['ni', 'National Insurance'], ['sl', 'Student loan'], ['pgl', 'Postgraduate loan'], ['pension', 'Pension']].forEach(function (p) {
          var v = mon(p[0]); if (v != null) slip.items.push({ group: 'ded', type: p[0], label: p[1], units: null, rate: null, amount: p[0] === 'tax' ? v : Math.abs(v) });
        });
        var od = mon('otherDed'); if (od) slip.items.push({ group: 'ded', type: 'other', label: clean(rec.otherDedLabel) || 'Other deduction', units: null, rate: null, amount: Math.abs(od) });
        var ex = mon('expenses'); if (ex) slip.items.push({ group: 'add', type: 'expenses', label: 'Expenses', units: null, rate: null, amount: Math.abs(ex) });
        var erp = mon('erPension'); if (erp) slip.items.push({ group: 'er', type: 'erPension', label: 'Employer pension', units: null, rate: null, amount: Math.abs(erp) });
        var g = mon('gross'); if (g != null) slip.totals.gross = g;
        var tx = mon('taxable'); if (tx != null) slip.totals.taxable = tx;
        var nt = mon('net'); if (nt != null) slip.totals.net = nt;
        var y1 = mon('ytdTaxable'); if (y1 != null) slip.ytd.taxable = y1;
        var y2 = mon('ytdTax'); if (y2 != null) slip.ytd.tax = y2;
        var y3 = mon('ytdGross'); if (y3 != null) slip.ytd.gross = y3;
        var y4 = mon('ytdNI'); if (y4 != null) slip.ytd.ni = y4;
        if (!slip.items.some(function (i) { return i.group === 'pay'; }) && slip.totals.gross == null) bad.push('no pay or gross figure');
      }
      if (bad.length) problems.push({ row: rowNo, reason: 'Could not read ' + bad.join(', ') + '; the rest of the row was used.' });
    }
    slips.forEach(finishSlip);
    if (!slips.length && !problems.length) problems.push({ row: hi + 1, reason: 'The table has a header row but no payslips under it.' });
    return { slips: slips, problems: problems, columns: columns, headerRow: hi + 1, long: long, delimiter: parsed.delimiter, unused: unused };
  }
  M.importPayslipCSV = importPayslipCSV;

  /* ------------------------------------------------------------------ */
  /* Shifts: timesheet exports, calendar files and pasted rotas          */
  /* ------------------------------------------------------------------ */
  function parseTime(v) {
    var s = lc(v).replace(/\s+/g, '');
    if (!s) return null;
    var m;
    if ((m = s.match(/^(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?(am|pm|a|p)$/))) {
      var h = +m[1] % 12, mi = +(m[2] || 0);
      if (/^p/.test(m[3])) h += 12;
      return h * 60 + mi;
    }
    if ((m = s.match(/^(\d{1,2})[:.](\d{2})(?::\d{2})?$/))) { if (+m[1] <= 24 && +m[2] < 60) return +m[1] * 60 + +m[2]; }
    if ((m = s.match(/^(\d{2})(\d{2})$/))) { if (+m[1] <= 24 && +m[2] < 60) return +m[1] * 60 + +m[2]; }
    if (s === 'midnight') return 24 * 60; if (s === 'noon' || s === 'midday') return 12 * 60;
    return null;
  }
  M.parseTime = parseTime;
  function parseDuration(v, unitHint) {
    var s = lc(v);
    if (!s) return null;
    var m;
    if ((m = s.match(/^(\d+)\s*h(?:rs?|ours?)?\s*(?:(\d+)\s*m(?:ins?|inutes?)?)?$/))) return +m[1] * 60 + +(m[2] || 0);
    if ((m = s.match(/^(\d*\.\d+)\s*h(?:rs?|ours?)?$/))) return Math.round(parseFloat(m[1]) * 60);
    if ((m = s.match(/^(\d+)\s*m(?:ins?|inutes?)?$/))) return +m[1];
    if ((m = s.match(/^(\d{1,2}):(\d{2})(?::\d{2})?$/))) return +m[1] * 60 + +m[2];
    var n = parseNumber(s);
    if (n == null) return null;
    if (unitHint === 'hours') return Math.round(n * 60);
    if (unitHint === 'minutes') return Math.round(n);
    return n <= 4 && /\./.test(s) ? Math.round(n * 60) : Math.round(n);
  }
  M.parseDuration = parseDuration;
  /* A break written in a rota line or calendar entry: "30 min break", "(1 hr break)", "break 45", "break: 1h". */
  var BREAK_RE = /(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b\.?\s*(?:unpaid\s*)?break|break\s*:?\s*(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)?\b/i;
  function parseBreak(text) {
    var m = String(text || '').match(BREAK_RE);
    if (!m) return null;
    var n = parseFloat(m[1] || m[3]), unit = (m[2] || m[4] || '').toLowerCase();
    return /^h/.test(unit) ? Math.round(n * 60) : Math.round(n);
  }
  M.parseBreak = parseBreak;
  function fmtTime(min) { min = ((min % 1440) + 1440) % 1440; return pad2(Math.floor(min / 60)) + ':' + pad2(min % 60); }
  M.fmtTime = fmtTime;
  function fmtHours(h) { if (!isNum(h)) return ''; var r = Math.round(h * 100) / 100; return (r % 1 === 0 ? String(r) : r.toFixed(2).replace(/0$/, '')) + ' h'; }
  M.fmtHours = fmtHours;

  var shiftSeq = 0;
  function makeShift(o) {
    shiftSeq++;
    var sh = { id: 'h' + shiftSeq + '-' + Math.random().toString(36).slice(2, 6) + '_' + (o.date || '').replace(/-/g, ''), jobId: o.jobId || null, employer: o.employer || null, date: o.date, start: o.start, end: o.end, breakMins: o.breakMins || 0, hours: null, source: o.source || '', note: o.note || '' };
    if (isNum(o.start) && isNum(o.end)) {
      var end = o.end <= o.start ? o.end + 1440 : o.end;
      sh.end = end;
      sh.hours = Math.max(0, (end - o.start - sh.breakMins)) / 60;
    }
    if (isNum(o.hours)) { if (sh.hours != null && Math.abs(sh.hours - o.hours) > 0.05) sh.note = (sh.note ? sh.note + ' ' : '') + 'Timesheet says ' + fmtHours(o.hours) + '; times give ' + fmtHours(sh.hours) + '. The timesheet figure is used.'; sh.hours = o.hours; }
    return sh;
  }

  var SHIFT_COLS = [
    ['date', /^(date|shift\s*date|day|work\s*date|start\s*date)$/],
    ['start', /^(start(\s*time)?|clock(ed)?\s*in|time\s*in|in|from|shift\s*start)$/],
    ['end', /^(end(\s*time)?|finish(\s*time)?|clock(ed)?\s*out|time\s*out|out|to|until|till|shift\s*end)$/],
    ['breakMins', /^(break(\s*\(?mins?\)?|\s*minutes|\s*length|\s*duration)?|unpaid\s*break|meal\s*break|breaks)$/],
    ['breakHours', /^(break\s*\(?h(ou)?rs?\)?)$/],
    ['hours', /^(hours|total\s*hours|paid\s*hours|hours\s*worked|duration|length|total|worked)$/],
    ['employer', /^(employer|company|location|site|venue|area|department|job|workplace|team|business)$/],
    ['employee', /^(employee|name|staff|staff\s*member|person|worker)$/],
    ['status', /^(status|approved|state)$/],
    ['role', /^(role|position|shift\s*type|type)$/]
  ];
  function importShiftsCSV(text, opts) {
    opts = opts || {};
    var rows = parseCSV(text).rows, problems = [], shifts = [];
    var hi = findHeader(rows, function (c) { return !!headerKey(c, SHIFT_COLS); }, 2);
    var chosen = opts.columns && opts.columns.length ? opts.columns : null;
    if (hi < 0) {
      hi = firstFilledRow(rows);
      if (hi < 0) return { shifts: [], problems: [{ row: 0, reason: 'The file is empty.' }], columns: [] };
      if (!chosen) return { shifts: [], problems: [{ row: hi + 1, reason: 'Could not tell which column is which. Pick what each column holds under "Columns" and the file is read again.' }], columns: rows[hi].map(function (h) { return { name: clean(h), key: null }; }), headerRow: hi + 1, needsMapping: true };
    }
    var keys = chosen ? rows[hi].map(function (h, i) { return chosen[i] || null; }) : rows[hi].map(function (h) { return headerKey(h, SHIFT_COLS); });
    var columns = rows[hi].map(function (h, i) { return { name: clean(h), key: keys[i] }; });
    if (keys.indexOf('date') < 0 && keys.indexOf('start') < 0) return { shifts: [], problems: [{ row: hi + 1, reason: 'No column holds the date. Pick it under "Columns".' }], columns: columns, headerRow: hi + 1, needsMapping: true };
    for (var r = hi + 1; r < rows.length; r++) {
      var row = rows[r]; if (!row.some(function (c) { return clean(c); })) continue;
      var rec = {}; keys.forEach(function (k, i) { if (k && rec[k] == null) rec[k] = row[i]; });
      var rowNo = r + 1;
      if (/^(total|totals)$/i.test(clean(row[0]))) continue;
      if (rec.status && /declin|cancel|reject|deleted|absent|no[\s-]?show/i.test(rec.status)) { problems.push({ row: rowNo, reason: 'Shift marked "' + clean(rec.status) + '": skipped.' }); continue; }
      var dateTxt = clean(rec.date), startTxt = clean(rec.start), endTxt = clean(rec.end);
      var date = parseDate(dateTxt);
      var st = null, en = null;
      var dtS = startTxt.match(/^(.+?)[\sT]+(\d{1,2}[:.]\d{2}(?::\d{2})?\s*(?:am|pm)?)$/i);
      if (dtS && parseDate(dtS[1])) { date = date || parseDate(dtS[1]); st = parseTime(dtS[2]); } else st = parseTime(startTxt);
      var dtE = endTxt.match(/^(.+?)[\sT]+(\d{1,2}[:.]\d{2}(?::\d{2})?\s*(?:am|pm)?)$/i);
      if (dtE && parseDate(dtE[1])) en = parseTime(dtE[2]); else en = parseTime(endTxt);
      if (!date) { problems.push({ row: rowNo, reason: dateTxt ? 'Date "' + dateTxt + '" could not be read.' : 'No date.' }); continue; }
      var br = rec.breakHours != null && clean(rec.breakHours) ? parseDuration(rec.breakHours, 'hours') : (rec.breakMins != null && clean(rec.breakMins) ? parseDuration(rec.breakMins) : 0);
      var hrsTxt = clean(rec.hours), hrs = null;
      if (hrsTxt) { var dm = parseDuration(hrsTxt, 'hours'); hrs = dm != null ? dm / 60 : null; }
      if ((st == null || en == null) && hrs == null) { problems.push({ row: rowNo, reason: 'No start and end times or hours for ' + niceDate(date) + '.' }); continue; }
      shifts.push(makeShift({ date: date, start: st, end: en, breakMins: br || 0, hours: hrs, employer: clean(rec.employer) || opts.employer || null, source: (opts.name || 'Timesheet') + ' row ' + rowNo }));
    }
    return { shifts: shifts, problems: problems, columns: columns, headerRow: hi + 1 };
  }
  M.importShiftsCSV = importShiftsCSV;

  /* UK clock: British Summer Time from 01:00 UTC on the last Sunday in March to
     01:00 UTC on the last Sunday in October. */
  function lastSunday(y, m) { var d = new Date(Date.UTC(y, m + 1, 0)); d.setUTCDate(d.getUTCDate() - d.getUTCDay()); return d; }
  function ukOffsetMinutes(utcMs) {
    var y = new Date(utcMs).getUTCFullYear();
    var s = lastSunday(y, 2).getTime() + 3600000, e = lastSunday(y, 9).getTime() + 3600000;
    return utcMs >= s && utcMs < e ? 60 : 0;
  }
  M.ukOffsetMinutes = ukOffsetMinutes;
  function icsDateTime(val, params) {
    var m = val.match(/^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$/);
    if (!m) return null;
    if (!m[4]) return { date: m[1] + '-' + m[2] + '-' + m[3], allDay: true };
    var mins = +m[4] * 60 + +m[5];
    var date = m[1] + '-' + m[2] + '-' + m[3];
    if (m[7]) {
      var utc = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
      var local = utc + ukOffsetMinutes(utc) * 60000;
      var d = new Date(local);
      return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() };
    }
    return { date: date, min: mins, tz: params };
  }
  function parseICS(text, opts) {
    opts = opts || {};
    var unfolded = String(text || '').replace(/\r\n[ \t]/g, '').replace(/\n[ \t]/g, '');
    var lines = unfolded.split(/\r?\n/);
    var events = [], ev = null, problems = [];
    lines.forEach(function (l) {
      if (/^BEGIN:VEVENT/i.test(l)) ev = {};
      else if (/^END:VEVENT/i.test(l)) { if (ev) events.push(ev); ev = null; }
      else if (ev) {
        var m = l.match(/^([A-Z-]+)((?:;[^:]*)?):(.*)$/i);
        if (m) ev[m[1].toUpperCase()] = { params: m[2], value: m[3].replace(/\\n/gi, ' ').replace(/\\,/g, ',').replace(/\\;/g, ';').replace(/\\\\/g, '\\') };
      }
    });
    var shifts = [], skipped = 0;
    var kw = (opts.keywords || []).map(lc).filter(Boolean);
    events.forEach(function (e, i) {
      if (!e.DTSTART) return;
      var s = icsDateTime(e.DTSTART.value, e.DTSTART.params), en = e.DTEND ? icsDateTime(e.DTEND.value, e.DTEND.params) : null;
      var summary = e.SUMMARY ? clean(e.SUMMARY.value) : '';
      var where = e.LOCATION ? clean(e.LOCATION.value) : '';
      var hay = lc(summary + ' ' + where + ' ' + (e.DESCRIPTION ? e.DESCRIPTION.value : ''));
      if (!s) { problems.push({ row: i + 1, reason: 'Event "' + summary + '" has a start this tool cannot read.' }); return; }
      if (s.allDay) { skipped++; return; }
      if (e.STATUS && /CANCELLED/i.test(e.STATUS.value)) { skipped++; return; }
      if (kw.length && !kw.some(function (k) { return hay.indexOf(k) >= 0; })) { skipped++; return; }
      if (!kw.length && !/shift|work|rota|clock/.test(hay)) { skipped++; return; }
      var br = parseBreak(hay) || 0;
      var endMin = en ? en.min + (en.date > s.date ? 1440 * daysBetween(s.date, en.date) : 0) : null;
      shifts.push(makeShift({ date: s.date, start: s.min, end: endMin != null ? endMin : null, breakMins: br, employer: where || summary.replace(/\b(shift|rota)\b/ig, '').trim() || null, source: (opts.name || 'Calendar') + ': ' + (summary || 'event'), note: '' }));
    });
    shifts.forEach(function (sh) { if (sh.end > 1440 * 2) sh.note = 'Very long shift: check it.'; });
    return { shifts: shifts, problems: problems, skipped: skipped, events: events.length };
  }
  M.parseICS = parseICS;

  /* Pasted rota lines such as "Fri 6 Nov 18:00-00:30 (30 min break)". */
  function parseRotaText(text, opts) {
    opts = opts || {};
    var ref = opts.asOf || '2026-12-12';
    var shifts = [], problems = [];
    String(text || '').split(/\r?\n/).forEach(function (line, i) {
      var l = clean(line); if (!l) return;
      var tm = l.match(/(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)\s*(?:-|–|to|until)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)/i);
      if (!tm) { if (/\d/.test(l)) problems.push({ row: i + 1, reason: 'No times found in "' + l + '".' }); return; }
      var before = l.slice(0, tm.index).trim();
      var after = l.slice(tm.index + tm[0].length).trim();
      var date = null;
      var dm = before.match(DATE_RE); if (dm) date = parseDate(dm[1]);
      if (!date) {
        var m2 = before.replace(/^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s*/i, '').match(/(\d{1,2})(?:st|nd|rd|th)?[\s\/.\-]+([a-z]{3,9}|\d{1,2})/i);
        if (m2) {
          var mo = /^\d+$/.test(m2[2]) ? +m2[2] : (MONTHS[m2[2].toLowerCase().slice(0, 4)] || MONTHS[m2[2].toLowerCase().slice(0, 3)]);
          if (mo) {
            var y = +ref.slice(0, 4); var cand = ymd(y, mo, +m2[1]);
            if (cand && daysBetween(ref, cand) > 120) cand = ymd(y - 1, mo, +m2[1]);
            date = cand;
          }
        }
      }
      if (!date) { problems.push({ row: i + 1, reason: 'No date found in "' + l + '".' }); return; }
      var st = parseTime(tm[1]), en = parseTime(tm[2]);
      if (st == null && /^\d{1,2}$/.test(tm[1].trim()) && +tm[1] <= 24) st = +tm[1] * 60;
      if (en == null && /^\d{1,2}$/.test(tm[2].trim()) && +tm[2] <= 24) en = +tm[2] * 60;
      if (st == null || en == null) { problems.push({ row: i + 1, reason: 'Times in "' + l + '" could not be read.' }); return; }
      if (/pm$/i.test(tm[2].trim()) && !/am|pm/i.test(tm[1]) && st < 12 * 60 && st + 720 < en) st += 720;
      var br = parseBreak(after) || 0;
      var emp = after.replace(new RegExp(BREAK_RE.source, 'ig'), ' ').replace(/[()\-,]/g, ' ').replace(/\bbreak\b/ig, '').replace(/\s+/g, ' ').trim();
      shifts.push(makeShift({ date: date, start: st, end: en, breakMins: br, employer: emp || opts.employer || null, source: 'Pasted rota line ' + (i + 1) }));
    });
    return { shifts: shifts, problems: problems };
  }
  M.parseRotaText = parseRotaText;

  /* ------------------------------------------------------------------ */
  /* Jobs                                                                */
  /* ------------------------------------------------------------------ */
  function normName(s) { return lc(s).replace(/\b(ltd|limited|plc|llp|the|t\/a|trading as)\b/g, '').replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim(); }
  function nameScore(a, b) {
    a = normName(a); b = normName(b);
    if (!a || !b) return 0;
    if (a === b) return 1;
    var na = (a.match(/\d+/g) || []).join(' '), nb = (b.match(/\d+/g) || []).join(' ');
    if (na !== nb) return 0;
    if (a.indexOf(b) >= 0 || b.indexOf(a) >= 0) return 0.9;
    var wa = a.split(' '), wb = b.split(' ');
    var common = wa.filter(function (w) { return w.length > 2 && wb.indexOf(w) >= 0; }).length;
    return common / Math.max(wa.length, wb.length);
  }
  M.nameScore = nameScore;
  function matchJob(jobs, name) {
    var best = null, bs = 0;
    (jobs || []).forEach(function (j) {
      var sc = Math.max(nameScore(j.name, name), (j.aliases || []).reduce(function (m, a) { return Math.max(m, nameScore(a, name)); }, 0));
      if (sc > bs) { bs = sc; best = j; }
    });
    return bs >= 0.5 ? best : null;
  }
  M.matchJob = matchJob;

  var jobSeq = 0;
  function newJob(o) {
    jobSeq++;
    o = o || {};
    var freq = FREQ[o.freq] ? o.freq : 'monthly';
    return {
      id: o.id || 'j' + jobSeq + '-' + Math.random().toString(36).slice(2, 6), name: o.name || 'Job ' + jobSeq, aliases: o.aliases || [],
      freq: freq, code: o.code || '1257L', niLetter: o.niLetter || 'A', plan: o.plan || 'none', pgl: !!o.pgl,
      pension: o.pension || { status: 'none', basis: 'qualifying', eePct: 5, method: 'net' },
      rate: o.rate == null ? null : o.rate, apprentice: o.apprentice || false, holiday: o.holiday || 'unknown',
      payLag: o.payLag == null ? (freq === 'monthly' ? 0 : 5) : o.payLag, monthBasis: o.monthBasis || 'calendar',
      started: o.started || null, left: o.left || null, leaveYearStart: o.leaveYearStart || '01-01', expectedPay: o.expectedPay == null ? null : o.expectedPay, stopped: !!o.stopped,
      deductionKinds: o.deductionKinds || {}
    };
  }
  M.newJob = newJob;

  function guessFreq(slips) {
    var words = slips.map(function (s) { return s.freq; }).filter(Boolean);
    if (words.length) return words[0];
    var dates = slips.map(function (s) { return s.payDate; }).filter(Boolean).sort();
    if (dates.length >= 2) {
      var gaps = []; for (var i = 1; i < dates.length; i++) gaps.push(daysBetween(dates[i - 1], dates[i]));
      gaps.sort(function (a, b) { return a - b; }); var g = gaps[Math.floor(gaps.length / 2)];
      if (g <= 8) return 'weekly'; if (g <= 16) return 'fortnightly'; if (g <= 28 && gaps.every(function (x) { return x % 7 === 0; })) return 'fourweekly'; return 'monthly';
    }
    if (slips.some(function (s) { return s.periodWord === 'week'; })) return 'weekly';
    return 'monthly';
  }
  M.guessFreq = guessFreq;

  /* Put payslips into jobs, creating jobs from employer names where needed. */
  function assignSlips(project, slips, jobId) {
    var created = [];
    slips.forEach(function (s) {
      if (jobId) { s.jobId = jobId; return; }
      var j = s.employer ? matchJob(project.jobs, s.employer) : null;
      if (!j && !s.employer && project.jobs.length === 1) j = project.jobs[0];
      if (!j) {
        j = newJob({ name: s.employer || 'Job ' + (project.jobs.length + 1) });
        project.jobs.push(j); created.push(j);
      }
      s.jobId = j.id;
    });
    created.forEach(function (j) {
      var mine = slips.filter(function (s) { return s.jobId === j.id; }).sort(function (a, b) { return (a.payDate || '') < (b.payDate || '') ? -1 : 1; });
      j.freq = guessFreq(mine);
      j.payLag = j.freq === 'monthly' ? 0 : 5;
      var last = mine[mine.length - 1];
      var withCode = mine.filter(function (s) { return s.code && parseTaxCode(s.code).valid; });
      j.code = withCode.length ? parseTaxCode(withCode[withCode.length - 1].code).canonical : '';
      var ends = mine.filter(function (s) { return s.periodEnd && s.payDate; });
      if (ends.length) {
        var e0 = ends[ends.length - 1];
        if (j.freq === 'monthly') { var dEnd = +e0.periodEnd.slice(8, 10); if (addDays(e0.periodEnd, 1).slice(8, 10) !== '01') j.monthBasis = 'cutoff:' + dEnd; }
        else j.payLag = Math.max(0, daysBetween(e0.periodEnd, e0.payDate));
      }
      if (last && last.niLetter) j.niLetter = last.niLetter;
      var basic = mine.map(function (s) { var b = s.items.filter(function (i) { return i.type === 'basic' && i.rate; })[0]; return b && b.rate; }).filter(Boolean);
      if (basic.length) j.rate = basic[basic.length - 1];
      if (mine.some(function (s) { return itemAmount(s, 'pension'); })) j.pension = { status: 'enrolled', basis: 'qualifying', eePct: 5, method: 'net' };
      if (mine.some(function (s) { return itemAmount(s, 'sl'); })) j.plan = 'plan2';
      if (mine.length) j.started = mine[0].payDate;
    });
    project.payslips = project.payslips.concat(slips);
    return created;
  }
  M.assignSlips = assignSlips;

  /* Add payslips to a project: put each in a job, skip exact duplicates. */
  function slipKey(s) { return [s.jobId, s.payDate, slipGross(s), s.totals.net, itemAmount(s, 'tax')].join('|'); }
  function addSlips(project, slips, jobId) {
    var fresh = [], dups = [];
    var before = project.payslips.slice();
    project.payslips = [];
    var created = assignSlips(project, slips, jobId);
    var seen = {};
    before.forEach(function (s) { seen[slipKey(s)] = s; });
    project.payslips.forEach(function (s) {
      var k = slipKey(s);
      if (seen[k]) dups.push({ slip: s, of: seen[k] });
      else { seen[k] = s; fresh.push(s); }
    });
    project.payslips = before.concat(fresh);
    created.forEach(function (j) { if (!project.payslips.some(function (s) { return s.jobId === j.id; })) project.jobs = project.jobs.filter(function (x) { return x !== j; }); });
    var touched = {};
    fresh.forEach(function (s) { touched[s.jobId] = true; });
    project.jobs.forEach(function (j) {
      if (!touched[j.id] || created.indexOf(j) >= 0) return;
      var coded = project.payslips.filter(function (s) { return s.jobId === j.id && s.payDate && s.code && parseTaxCode(s.code).valid; }).sort(function (a, b) { return a.payDate < b.payDate ? -1 : 1; });
      if (coded.length) j.code = parseTaxCode(coded[coded.length - 1].code).canonical;
    });
    return { added: fresh, duplicates: dups, createdJobs: created };
  }
  M.addSlips = addSlips;
  function addShifts(project, shifts, jobId) {
    var keyOf = function (s) { return [s.jobId, s.date, s.start, s.end, s.hours].join('|'); };
    var before = project.shifts.slice();
    project.shifts = [];
    var unassigned = assignShifts(project, shifts, jobId);
    var seen = {}, fresh = [], dups = [];
    before.forEach(function (s) { seen[keyOf(s)] = true; });
    project.shifts.forEach(function (s) { var k = keyOf(s); if (seen[k]) dups.push(s); else { seen[k] = true; fresh.push(s); } });
    project.shifts = before.concat(fresh);
    return { added: fresh, duplicates: dups, unassigned: unassigned };
  }
  M.addShifts = addShifts;

  /* A readable employer guess from a file name: "northgate-payslips-export.csv" -> "Northgate". */
  function nameFromFile(name) {
    var base = String(name || '').replace(/\.[a-z0-9]+$/i, '').replace(/[_\-.]+/g, ' ');
    base = base.replace(/\b(payslips?|pay\s*slips?|export(ed)?|history|timesheets?|rota|shifts?|calendar|my|by|hand|download|report|\d{1,4})\b/gi, ' ').replace(/\s+/g, ' ').trim();
    return base ? base.replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); }) : null;
  }
  M.nameFromFile = nameFromFile;

  /* What kind of file is this? payslip text, payslip table, shifts table, calendar or rota lines. */
  function sniffFile(name, text) {
    var n = lc(name), t = String(text || '').replace(/^﻿/, '');
    if (/\.ics$/.test(n) || /BEGIN:VCALENDAR/.test(t)) return 'calendar';
    if (/\.json$/.test(n) || /^\s*\{/.test(t)) return 'project';
    if (/\.(csv|tsv)$/.test(n) || (/\.txt$/.test(n) && /[,;\t]/.test(t.split(/\r?\n/)[0] || '') && parseCSV(t).rows.length > 2 && findHeader(parseCSV(t).rows, function (c) { return !!headerKey(c, COLS) || !!headerKey(c, SHIFT_COLS); }, 3) >= 0)) {
      var rows = parseCSV(t).rows;
      var hp = findHeader(rows, function (c) { return !!headerKey(c, COLS); }, 2);
      var hs = findHeader(rows, function (c) { return !!headerKey(c, SHIFT_COLS); }, 2);
      var scoreP = hp < 0 ? 0 : rows[hp].filter(function (c) { return /^(gross|tax|ni|net|taxable|pension|sl|basic|code)$/.test(headerKey(c, COLS) || ''); }).length;
      var scoreS = hs < 0 ? 0 : rows[hs].filter(function (c) { return /^(start|end|breakMins|breakHours)$/.test(headerKey(c, SHIFT_COLS) || ''); }).length;
      if (scoreS >= 2 && scoreS >= scoreP) return 'shifts';
      if (scoreP >= 1) return 'payslips';
      if (scoreS >= 1) return 'shifts';
      return 'unknown-table';
    }
    var lines = t.split(/\r?\n/).filter(function (l) { return clean(l); });
    var rotaLike = lines.filter(function (l) { return /\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?\s*(?:-|–|to)\s*\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?/i.test(l); }).length;
    var labelLines = lines.filter(function (l) { return findLabels(l).length; }).length;
    if (rotaLike >= 1 && rotaLike >= labelLines && (rotaLike >= 2 || labelLines === 0)) return 'rota';
    return 'payslip-text';
  }
  M.sniffFile = sniffFile;

  /* Read one file into the project. Returns a report of what happened. */
  function importFile(project, file, opts) {
    opts = opts || {};
    var kind = opts.kind || sniffFile(file.name, file.text);
    var rep = { name: file.name, kind: kind, added: 0, duplicates: 0, problems: [], jobs: [], warnings: [] };
    var guess = nameFromFile(file.name);
    var jobId = opts.jobId || null;
    if (kind === 'payslip-text') {
      var slip = parsePayslipText(file.text, { name: file.name });
      if (!slip.employer && guess) slip.employer = guess;
      var r1 = addSlips(project, [slip], jobId);
      rep.added = r1.added.length; rep.duplicates = r1.duplicates.length; rep.jobs = r1.createdJobs; rep.warnings = slip.warnings.slice(); rep.slips = r1.added;
      if (r1.duplicates.length) rep.problems.push({ row: 0, reason: 'Already loaded (same job, pay date and amounts): skipped.' });
    } else if (kind === 'payslips' || kind === 'unknown-table') {
      if (kind === 'unknown-table') rep.kind = kind = 'payslips';
      var res = importPayslipCSV(file.text, { name: file.name, employer: opts.employer || null, fallback: guess, columns: opts.columns });
      rep.needsMapping = !!res.needsMapping; rep.headerRow = res.headerRow; rep.unused = res.unused || [];
      var r2 = addSlips(project, res.slips, jobId);
      rep.added = r2.added.length; rep.duplicates = r2.duplicates.length; rep.jobs = r2.createdJobs; rep.problems = res.problems.slice(); rep.columns = res.columns; rep.slips = r2.added;
      r2.duplicates.forEach(function (d) { rep.problems.push({ row: d.slip.source && d.slip.source.row || 0, reason: 'Duplicate of the payslip paid on ' + niceDate(d.slip.payDate) + ': skipped.' }); });
    } else if (kind === 'shifts' || kind === 'calendar' || kind === 'rota') {
      var sr = kind === 'shifts' ? importShiftsCSV(file.text, { name: file.name, employer: opts.employer || null, columns: opts.columns })
        : kind === 'calendar' ? parseICS(file.text, { name: file.name, keywords: opts.keywords || [] })
        : parseRotaText(file.text, { asOf: opts.asOf, employer: opts.employer || null });
      if (!jobId && guess && sr.shifts.some(function (s) { return !s.employer; })) sr.shifts.forEach(function (s) { if (!s.employer) s.employer = guess; });
      var r3 = addShifts(project, sr.shifts, jobId);
      rep.added = r3.added.length; rep.duplicates = r3.duplicates.length; rep.problems = sr.problems.slice(); rep.unassigned = r3.unassigned; rep.skipped = sr.skipped || 0;
      if (sr.columns) { rep.columns = sr.columns; rep.needsMapping = !!sr.needsMapping; rep.headerRow = sr.headerRow; }
      if (r3.duplicates.length) rep.problems.push({ row: 0, reason: r3.duplicates.length + ' shift' + (r3.duplicates.length === 1 ? ' was' : 's were') + ' already loaded: skipped.' });
    } else if (kind === 'project') {
      var lp = loadProject(file.text);
      if (lp.error) rep.problems.push({ row: 0, reason: lp.error }); else rep.project = lp.project;
    } else {
      rep.problems.push({ row: 0, reason: 'This file does not look like payslips, shifts or a calendar. Paid right reads payslip text, CSV or TSV tables, .ics calendars and saved projects.' });
    }
    return rep;
  }
  M.importFile = importFile;

  /* Build a project from a setup (person and jobs) and a list of files. */
  function buildProject(setup, files) {
    var p = emptyProject();
    if (setup) {
      p.person = Object.assign(p.person, setup.person || {});
      p.jobs = (setup.jobs || []).map(function (j) { return newJob(j); });
      p.settings = Object.assign(p.settings, setup.settings || {});
    }
    var chosen = (setup && setup.columns) || {};
    var reports = files.map(function (f) { return importFile(p, f, { asOf: p.settings.asOf, columns: chosen[f.name] || null }); });
    return { project: p, reports: reports };
  }
  M.buildProject = buildProject;

  /* ------------------------------------------------------------------ */
  /* Checking one payslip                                                */
  /* ------------------------------------------------------------------ */
  var TOL_OK = 2, TOL_CLOSE = 100; // pence
  function verdictFor(shown, expected) {
    if (expected == null) return 'info';
    if (shown == null) return expected === 0 ? 'ok' : 'missing';
    var d = Math.abs(shown - expected);
    return d <= TOL_OK ? 'ok' : d <= TOL_CLOSE ? 'close' : 'differs';
  }
  M.verdictFor = verdictFor;

  function slipGross(s) { return s.totals.gross != null ? s.totals.gross : (s.sums && s.sums.pay != null ? s.sums.pay : null); }
  function slipFreq(s, job) { return (job && job.freq) || s.freq || 'monthly'; }
  function slipPeriod(s, job) { return s.period || (s.payDate ? periodFor(slipFreq(s, job), s.payDate) : null); }
  function slipTaxable(s, job) {
    if (s.totals.taxable != null) return s.totals.taxable;
    var g = slipGross(s); if (g == null) return null;
    var pen = itemAmount(s, 'pension') || 0;
    var netPay = !job || !job.pension || job.pension.method !== 'ras';
    return g - (netPay ? pen : 0);
  }
  M.slipGross = slipGross; M.slipTaxable = slipTaxable; M.slipPeriod = slipPeriod;

  /* The dates a payslip pays for. */
  function slipPeriodDates(s, job) {
    var f = FREQ[slipFreq(s, job)] || FREQ.monthly;
    if (s.periodStart && s.periodEnd) return { start: s.periodStart, end: s.periodEnd, stated: true };
    if (s.periodEnd) return { start: f.base === 'm' ? addDays(addMonths(s.periodEnd, -1), 1) : addDays(s.periodEnd, -7 * f.weeks + 1), end: s.periodEnd, stated: true };
    if (!s.payDate) return null;
    var lag = job && isNum(job.payLag) ? job.payLag : (f.base === 'm' ? 0 : 5);
    if (f.base === 'm') {
      var ref = addDays(s.payDate, -lag);
      var basis = (job && job.monthBasis) || 'calendar';
      var y = +ref.slice(0, 4), m = +ref.slice(5, 7);
      if (basis === 'previous') { var pm = addMonths(ref.slice(0, 8) + '01', -1); y = +pm.slice(0, 4); m = +pm.slice(5, 7); }
      var cm = /^cutoff:(\d+)$/.exec(basis);
      if (cm) { var day = Math.min(28, Math.max(1, +cm[1])); var end = ref.slice(0, 8) + pad2(day); if (ref < end) end = addMonths(end, -1); return { start: addDays(addMonths(end, -1), 1), end: end, stated: false }; }
      var start = y + '-' + pad2(m) + '-01';
      return { start: start, end: addDays(addMonths(start, 1), -1), stated: false };
    }
    var e = addDays(s.payDate, -lag);
    return { start: addDays(e, -7 * f.weeks + 1), end: e, stated: false };
  }
  M.slipPeriodDates = slipPeriodDates;

  /* What was earned and taxed in this job earlier in the tax year, as the payroll
     would have it. Prefers the payslip's own year-to-date figures. */
  function priorFigures(slip, job, earlier) {
    var taxableNow = slipTaxable(slip, job);
    var taxNow = itemAmount(slip, 'tax') || 0;
    var fromLedger = { pay: 0, tax: 0, count: earlier.length };
    earlier.forEach(function (e) { fromLedger.pay += slipTaxable(e, job) || 0; fromLedger.tax += itemAmount(e, 'tax') || 0; });
    var out = { pay: fromLedger.pay, tax: fromLedger.tax, source: 'ledger', notes: [] };
    if (slip.ytd.taxable != null && taxableNow != null) {
      out.pay = slip.ytd.taxable - taxableNow; out.source = 'ytd';
      if (earlier.length && Math.abs(out.pay - fromLedger.pay) > 100) out.notes.push('The payslip\'s taxable pay to date is ' + money(slip.ytd.taxable) + ', ' + money(Math.abs(out.pay - fromLedger.pay)) + (out.pay > fromLedger.pay ? ' more' : ' less') + ' than the payslips loaded add up to. ' + (out.pay > fromLedger.pay ? 'An earlier payslip may be missing, or pay from a previous job (your P45) is included.' : 'Check the figures.'));
    }
    if (slip.ytd.tax != null) {
      out.tax = slip.ytd.tax - taxNow; out.taxSource = 'ytd';
      if (earlier.length && Math.abs(out.tax - fromLedger.tax) > 100) out.notes.push('Tax to date on the payslip (' + money(slip.ytd.tax) + ') does not match the payslips loaded (' + money(fromLedger.tax + taxNow) + ').');
    }
    return out;
  }

  function checkSlip(slip, job, ctx) {
    ctx = ctx || {};
    var person = ctx.person || {};
    var yearKey = slip.payDate ? taxYearKey(slip.payDate) : null;
    var lines = [], notes = [];
    var known = !!RATES[yearKey];
    var freq = slipFreq(slip, job);
    var period = slip.payDate ? periodFor(freq, slip.payDate) : slipPeriod(slip, job);
    var printedPeriod = slip.period;
    var gross = slipGross(slip);
    var taxable = slipTaxable(slip, job);
    var codeText = slip.code || job.code;
    var code = parseTaxCode(codeText);
    var age = person.dob ? ageOn(person.dob, (slipPeriodDates(slip, job) || {}).start || slip.payDate) : null;
    function add(l) { l.diff = l.shown != null && l.expected != null ? l.shown - l.expected : null; l.verdict = l.verdict || verdictFor(l.shown, l.expected); lines.push(l); return l; }

    if (!slip.payDate) return { lines: [{ key: 'date', label: 'Pay date', verdict: 'differs', explain: ['No pay date, so this payslip cannot be placed in a tax year or checked.'] }], overall: 'differs', yearKey: null };
    if (!known) return { lines: [{ key: 'year', label: 'Tax year', verdict: 'info', explain: ['This payslip is in the ' + yearKey + ' tax year. Paid right has rates for ' + M.YEARS.join(', ') + ' only, so it is kept but not checked.'] }], overall: 'info', yearKey: yearKey };

    /* Pay lines */
    var payNotes = [], payExpected = 0, payOk = true;
    slip.items.filter(function (i) { return i.group === 'pay'; }).forEach(function (i) {
      if (isNum(i.units) && isNum(i.rate) && isNum(i.amount)) {
        var e = Math.round(i.units * i.rate);
        payExpected += e;
        if (Math.abs(e - i.amount) > TOL_OK) { payOk = false; payNotes.push(i.label + ': ' + i.units + ' × ' + money(i.rate) + ' = ' + money(e) + ', but ' + money(i.amount) + ' was paid.'); }
      } else if (isNum(i.amount)) payExpected += i.amount;
    });
    var basicItems = slip.items.filter(function (i) { return i.group === 'pay' && i.type === 'basic'; });
    var basicRate = basicItems.length && basicItems[0].rate ? basicItems[0].rate : null;
    if (job.rate && basicRate && Math.abs(job.rate - basicRate) > 0) payNotes.push('Basic rate on the payslip is ' + money(basicRate) + ' an hour; your job settings say ' + money(job.rate) + '.');
    var nmw = nmwRate((slipPeriodDates(slip, job) || {}).start || slip.payDate, age, job.apprentice);
    if (basicRate && basicRate < nmw.rate) {
      if (age == null) {
        var low = nmwRate((slipPeriodDates(slip, job) || {}).start || slip.payDate, 17, false);
        if (basicRate < low.rate) { payOk = false; payNotes.push('The hourly rate of ' + money(basicRate) + ' is below every minimum wage rate (the lowest, for under-18s and apprentices, is ' + money(low.rate) + ').'); }
        else payNotes.push('The hourly rate of ' + money(basicRate) + ' is below the ' + money(nmw.rate) + ' minimum wage for people aged 21 and over. Add your date of birth under About you to check it for your age.');
      } else { payOk = false; payNotes.push('The hourly rate of ' + money(basicRate) + ' is below the minimum wage of ' + money(nmw.rate) + ' for your age group (' + nmw.band + ') from ' + niceDate(nmw.from) + '.'); }
    }
    var noLines = !slip.items.some(function (i) { return i.group === 'pay'; });
    if (noLines) add({ key: 'pay', label: 'Pay lines', shown: gross, expected: null, explain: payNotes.concat(['Only the total gross pay is shown, so there are no pay lines to add up.']), verdict: payOk ? 'info' : 'differs' });
    else add({ key: 'pay', label: 'Pay lines', shown: gross, expected: payExpected, explain: payNotes.length ? payNotes : ['Each pay line adds up (hours × rate where both are shown).'], verdict: payOk ? (gross == null ? 'info' : verdictFor(gross, payExpected)) : 'differs' });

    if (printedPeriod && period && printedPeriod !== period) notes.push('The payslip prints ' + (freq === 'monthly' ? 'month ' : 'week ') + printedPeriod + ', but a payment on ' + niceDate(slip.payDate) + ' falls in ' + (freq === 'monthly' ? 'month ' : 'week ') + period + ' of the tax year, which is what PAYE uses. The check uses ' + period + '.');
    /* Gross */
    if (slip.totals.gross != null && slip.sums.pay != null && Math.abs(slip.totals.gross - slip.sums.pay) > TOL_OK) {
      notes.push('Gross pay printed (' + money(slip.totals.gross) + ') is not the sum of the pay lines (' + money(slip.sums.pay) + ').');
    }

    /* Tax */
    var earlier = (ctx.earlier || []);
    var prior = code.cumulative ? priorFigures(slip, job, earlier) : { pay: 0, tax: 0, notes: [] };
    var taxShown = itemAmount(slip, 'tax');
    var taxLine = { key: 'tax', label: 'Income tax', shown: taxShown, expected: null, explain: [], cause: null };
    if (!code.valid) { taxLine.explain.push('Tax code "' + (codeText || '') + '" could not be read. Add the code from the payslip to check the tax.'); taxLine.verdict = 'info'; }
    else if (taxable == null) { taxLine.explain.push('No gross or taxable pay found.'); taxLine.verdict = 'info'; }
    else {
      var calc = payeTax({ code: code, freq: freq, period: period, pay: taxable, prevPay: prior.pay, prevTax: prior.tax, yearKey: yearKey });
      taxLine.expected = calc.tax; taxLine.explain = calc.steps.slice();
      if (code.cumulative && prior.source === 'ledger' && earlier.length === 0 && period > (freq === 'monthly' ? 1 : FREQ[freq].weeks) && slip.ytd.taxable == null) {
        taxLine.explain.push('No earlier payslips or year-to-date figures for this job, so this assumes nothing was paid here earlier in the tax year.');
        taxLine.assumed = true;
      }
      prior.notes.forEach(function (n) { notes.push(n); });
      if (taxShown != null && Math.abs(taxShown - calc.tax) > TOL_OK) taxLine.cause = findTaxCause(slip, job, { taxable: taxable, prior: prior, period: period, freq: freq, yearKey: yearKey, shown: taxShown, code: code });
      taxLine.code = code.canonical;
    }
    add(taxLine);

    /* NI */
    var letter = slip.niLetter || job.niLetter || 'A';
    var niShown = itemAmount(slip, 'ni');
    var niPay = gross;
    var niCalc = niEmployee({ pay: niPay || 0, freq: freq, letter: letter, yearKey: yearKey });
    var niLine = add({ key: 'ni', label: 'National Insurance', shown: niShown, expected: niCalc.ni, explain: niCalc.steps.slice() });
    if (age != null && age < 21 && letter === 'A') niLine.explain.push('You are under 21, so the letter should be M. It makes no difference to your pay (only the employer pays less), but you can mention it.');
    if (niShown != null && niCalc.ni != null && Math.abs(niShown - niCalc.ni) > TOL_OK) niLine.cause = findNICause(slip, { pay: niPay, freq: freq, yearKey: yearKey, shown: niShown, letter: letter });

    /* Student and postgraduate loans */
    var plan = job.plan && job.plan !== 'none' ? job.plan : (person.loanPlan || 'none');
    var slShown = itemAmount(slip, 'sl');
    if (plan !== 'none' && plan !== 'pgl' || slShown) {
      var usePlan = plan !== 'none' && plan !== 'pgl' ? plan : 'plan2';
      var sl = loanDeduction({ pay: niPay || 0, plan: usePlan, freq: freq, yearKey: yearKey });
      var slLine = add({ key: 'sl', label: 'Student loan', shown: slShown, expected: sl.amount == null ? 0 : sl.amount, explain: sl.steps.slice() });
      if (plan === 'none' || plan === 'pgl') slLine.explain.unshift('No plan is set for you, so Plan 2 is assumed: set your plan in the job details.');
      if (person.studying && slShown) { slLine.verdict = 'differs'; slLine.explain.push('You said you are still studying. Repayments only start from the April after you leave your course, so deductions taken now can be refunded by the Student Loans Company.'); slLine.studying = true; }
      if (slShown && Math.abs(slShown - (sl.amount || 0)) > TOL_OK) slLine.cause = findLoanCause({ pay: niPay, freq: freq, yearKey: yearKey, shown: slShown, plan: usePlan });
    }
    var pglShown = itemAmount(slip, 'pgl');
    if (job.pgl || plan === 'pgl' || person.pgl || pglShown) {
      var pg = loanDeduction({ pay: niPay || 0, plan: 'pgl', freq: freq, yearKey: yearKey });
      add({ key: 'pgl', label: 'Postgraduate loan', shown: pglShown, expected: pg.amount, explain: pg.steps.slice() });
    }

    /* Pension */
    var penShown = itemAmount(slip, 'pension');
    var pen = job.pension || {};
    if ((pen.status && pen.status !== 'none') || penShown) {
      var pd = pensionDeduction({ pay: gross || 0, basicPay: basicItems.reduce(function (t, i) { return t + (i.amount || 0); }, 0), freq: freq, pension: pen.status && pen.status !== 'none' ? pen : { status: 'enrolled', basis: 'qualifying', eePct: 5, method: 'net' } });
      var penLine = add({ key: 'pension', label: 'Pension', shown: penShown, expected: pd.amount, explain: pd.steps.slice() });
      if (!pen.status || pen.status === 'none') { penLine.verdict = 'info'; penLine.explain.unshift('A pension deduction is on the payslip but your job details say you are not in a pension. Set the scheme details to check it.'); }
      else if (penShown != null && Math.abs(penShown - pd.amount) > TOL_OK) penLine.cause = findPensionCause({ pay: gross, freq: freq, shown: penShown, pension: pen });
    } else {
      var th = AE_PERIOD[freq] || AE_PERIOD.monthly;
      var ae = { key: 'pension', label: 'Pension', shown: null, expected: null, verdict: 'info', explain: [] };
      if (age != null && age >= 22 && (gross || 0) >= th.trigger) { ae.verdict = 'differs'; ae.explain.push('You earned ' + money(gross) + ' this ' + FREQ[freq].unit + ', over the ' + money(th.trigger) + ' automatic enrolment trigger, and you are 22 or over, so the employer should have put you into a workplace pension (they may postpone for up to three months). Ask payroll.'); ae.aeDue = true; }
      else if ((gross || 0) >= th.low) { ae.explain.push('You earned more than ' + money(th.low) + ' this ' + FREQ[freq].unit + ', so you can ask to join the workplace pension and the employer must pay in too (at least 3% of qualifying earnings).'); ae.canOptIn = true; }
      else ae.explain.push('Below ' + money(th.low) + ' this ' + FREQ[freq].unit + ': you can still ask to join a pension, but the employer does not have to pay in.');
      lines.push(ae);
    }

    /* Other deductions */
    slip.items.filter(function (i) { return i.group === 'ded' && i.type === 'other'; }).forEach(function (i) {
      var kind = (job.deductionKinds || {})[lc(i.label)] || (/uniform|shortage|breakage|equipment|training/i.test(i.label) ? 'work' : 'ask');
      var ex = [i.label + ': ' + money(i.amount) + '.'];
      if (kind === 'work') ex.push('Deductions for things you need for the job (uniform, tools, till shortages) count against the minimum wage: your pay after them must still reach it.');
      else if (kind === 'personal') ex.push('You have marked this as your own purchase, so it does not affect the minimum wage check.');
      else ex.push('Check you agreed to this in writing. If it is for something you need for the job, it counts against the minimum wage.');
      lines.push({ key: 'other', label: i.label, shown: i.amount, expected: null, verdict: kind === 'ask' ? 'ask' : 'info', explain: ex, deductionLabel: i.label, kind: kind });
    });

    /* Net */
    var dedTotal = slip.items.filter(function (i) { return i.group === 'ded'; }).reduce(function (t, i) { return t + (i.amount || 0); }, 0);
    var addTotal = slip.items.filter(function (i) { return i.group === 'add'; }).reduce(function (t, i) { return t + (i.amount || 0); }, 0);
    var netExpected = gross != null ? gross - dedTotal + addTotal : null;
    add({ key: 'net', label: 'Take-home pay', shown: slip.totals.net, expected: netExpected, explain: [gross != null ? 'Gross ' + money(gross) + ' − deductions ' + money(dedTotal) + (addTotal ? ' + expenses ' + money(addTotal) : '') + ' = ' + money(netExpected) + '.' : 'No gross pay to work from.'] });

    /* Tax code note */
    var codeNotes = explainCode(code, yearKey);
    var prevCode = earlier.length ? (earlier[earlier.length - 1].code || null) : null;
    if (prevCode && slip.code && parseTaxCode(prevCode).canonical !== code.canonical) codeNotes.unshift('Your code changed from ' + parseTaxCode(prevCode).canonical + ' to ' + code.canonical + ' on this payslip.');
    lines.push({ key: 'code', label: 'Tax code ' + (code.valid ? code.canonical : (codeText || '?')), verdict: code.valid ? (!code.cumulative || code.kind === '0T' ? 'ask' : 'info') : 'differs', explain: codeNotes, shown: null, expected: null });

    var order = { differs: 4, missing: 3, close: 1, ask: 2, ok: 0, info: 0 };
    var worst = lines.reduce(function (w, l) { return (order[l.verdict] || 0) > (order[w] || 0) ? l.verdict : w; }, 'ok');
    var problems = lines.filter(function (l) { return l.verdict === 'differs' || l.verdict === 'missing'; });
    return { lines: lines, notes: notes, overall: worst, problems: problems, yearKey: yearKey, period: period, freq: freq, age: age, nmw: nmw, gross: gross, taxable: taxable, code: code.canonical };
  }
  M.checkSlip = checkSlip;

  /* When the tax taken does not match, try the usual reasons and say which one
     reproduces the figure. */
  function findTaxCause(slip, job, o) {
    var tries = [];
    var c = o.code;
    function t(label, code, extra) { tries.push({ label: label, code: code, extra: extra || {} }); }
    if (c.cumulative) t('your code ' + c.canonical + ' on a week 1 or month 1 basis (each payday taxed on its own)', parseTaxCode(c.canonical + ' X'));
    else t('your code on a cumulative basis', parseTaxCode(c.canonical.replace(/ (X|W1|M1)$/, '')));
    t('the emergency code 1257L on a week 1 or month 1 basis', parseTaxCode('1257L X'));
    t('code BR (20% of everything)', parseTaxCode('BR'));
    t('code BR on a week 1 or month 1 basis (20% of each payday on its own)', parseTaxCode('BR X'));
    t('code 0T (no allowance)', parseTaxCode('0T'));
    t('code 0T on a week 1 or month 1 basis', parseTaxCode('0T X'));
    t('code D0 (40% of everything)', parseTaxCode('D0'));
    if (job.code && parseTaxCode(job.code).valid && parseTaxCode(job.code).canonical !== c.canonical) t('the code in your job details (' + parseTaxCode(job.code).canonical + ')', parseTaxCode(job.code));
    if (c.region !== 'S' && c.valid) t('Scottish rates (an S code)', parseTaxCode('S' + c.canonical));
    if (c.region === 'S') t('rates for England, Wales and Northern Ireland (no S)', parseTaxCode(c.canonical.slice(1)));
    if (o.period > 1) t('the previous period number', c, { period: o.period - 1 });
    t('the next period number', c, { period: o.period + 1 });
    if (o.prior.source === 'ytd') t('the payslips loaded rather than the year-to-date figures', c, { ledger: true });
    for (var i = 0; i < tries.length; i++) {
      var tr = tries[i];
      if (!tr.code || !tr.code.valid) continue;
      var prior = tr.extra.ledger ? { pay: 0, tax: 0 } : o.prior;
      var r = payeTax({ code: tr.code, freq: o.freq, period: tr.extra.period || o.period, pay: o.taxable, prevPay: prior.pay, prevTax: prior.tax, yearKey: o.yearKey });
      if (r.tax != null && Math.abs(r.tax - o.shown) <= TOL_OK) return 'The tax taken (' + money(o.shown) + ') matches ' + tr.label + '.';
    }
    var pct = o.taxable ? Math.round(o.shown * 1000 / o.taxable) / 10 : null;
    return 'None of the usual reasons reproduces ' + money(o.shown) + (pct != null ? ' (' + pct + '% of taxable pay)' : '') + '. Ask payroll how it was worked out.';
  }
  function findNICause(slip, o) {
    var tries = [['J', 'letter J (deferred, 2%)'], ['B', 'letter B (reduced rate, 1.85%)'], ['C', 'letter C (nothing due)'], ['X', 'letter X (nothing due)']];
    for (var i = 0; i < tries.length; i++) {
      if (tries[i][0] === o.letter) continue;
      var r = niEmployee({ pay: o.pay, freq: o.freq, letter: tries[i][0], yearKey: o.yearKey });
      if (Math.abs(r.ni - o.shown) <= TOL_OK) return 'The NI taken matches ' + tries[i][1] + '.';
    }
    var freqs = ['weekly', 'fortnightly', 'fourweekly', 'monthly'];
    for (var j = 0; j < freqs.length; j++) {
      if (freqs[j] === o.freq) continue;
      var r2 = niEmployee({ pay: o.pay, freq: freqs[j], letter: o.letter, yearKey: o.yearKey });
      if (Math.abs(r2.ni - o.shown) <= TOL_OK) return 'The NI taken matches the thresholds for ' + FREQ[freqs[j]].label + ' pay: check the pay frequency payroll has for you.';
    }
    var keys = M.YEARS;
    for (var k = 0; k < keys.length; k++) {
      if (keys[k] === o.yearKey) continue;
      var r3 = niEmployee({ pay: o.pay, freq: o.freq, letter: o.letter, yearKey: keys[k] });
      if (Math.abs(r3.ni - o.shown) <= TOL_OK && r3.ni !== niEmployee({ pay: o.pay, freq: o.freq, letter: o.letter, yearKey: o.yearKey }).ni) return 'The NI taken matches the ' + RATES[keys[k]].label + ' thresholds.';
    }
    return 'None of the usual reasons reproduces ' + money(o.shown) + '. Ask payroll which NI letter and pay frequency they use.';
  }
  function findLoanCause(o) {
    var plans = ['plan1', 'plan2', 'plan4', 'plan5', 'pgl'];
    for (var i = 0; i < plans.length; i++) {
      if (plans[i] === o.plan) continue;
      var r = loanDeduction({ pay: o.pay, plan: plans[i], freq: o.freq, yearKey: o.yearKey });
      if (r.amount != null && r.amount > 0 && Math.abs(r.amount - o.shown) <= TOL_OK) return 'The deduction matches ' + LOAN_LABEL[plans[i]] + '. If that is not your plan, tell payroll and the Student Loans Company.';
    }
    return 'None of the plans reproduces ' + money(o.shown) + '.';
  }
  function findPensionCause(o) {
    var bases = ['qualifying', 'full'], methods = ['net', 'ras'];
    for (var pct = 1; pct <= 10; pct++) for (var b = 0; b < bases.length; b++) for (var m = 0; m < methods.length; m++) {
      var r = pensionDeduction({ pay: o.pay, freq: o.freq, pension: { status: 'enrolled', basis: bases[b], eePct: pct, method: methods[m] } });
      if (Math.abs(r.amount - o.shown) <= TOL_OK) return 'The pension taken matches ' + pct + '% of ' + (bases[b] === 'full' ? 'all pay' : 'qualifying earnings') + (methods[m] === 'ras' ? ' under relief at source (80% taken from pay)' : '') + '. Update the scheme details if that is your scheme.';
    }
    return 'No common contribution rate reproduces ' + money(o.shown) + '.';
  }

  /* ------------------------------------------------------------------ */
  /* Hours worked against hours paid, minimum wage and holiday           */
  /* ------------------------------------------------------------------ */
  var HOLIDAY_RATE = 12.07;
  M.HOLIDAY_RATE = HOLIDAY_RATE;
  function hoursPaid(slip) {
    var h = 0, any = false;
    slip.items.forEach(function (i) { if (i.group === 'pay' && (i.type === 'basic' || i.type === 'overtime' || i.type === 'training') && isNum(i.units)) { h += i.units; any = true; } });
    return any ? h : null;
  }
  M.hoursPaid = hoursPaid;

  /* The holiday year containing a date, from its start day ("MM-DD", 1 January by default). */
  function leaveYear(start, ref) {
    var md = /^\d\d-\d\d$/.test(start || '') ? start : '01-01';
    var s = ref.slice(0, 4) + '-' + md;
    if (s > ref) s = (+ref.slice(0, 4) - 1) + '-' + md;
    return { start: s, end: addDays(addMonths(s, 12), -1) };
  }
  M.leaveYear = leaveYear;

  function hoursForJob(job, slips, shifts, person, asOf) {
    var mine = shifts.filter(function (s) { return s.jobId === job.id; }).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : (a.start || 0) - (b.start || 0); });
    var rows = [];
    var used = {};
    slips.forEach(function (slip) {
      var pdts = slipPeriodDates(slip, job);
      if (!pdts) return;
      var inP = mine.filter(function (s) { return s.date >= pdts.start && s.date <= pdts.end; });
      inP.forEach(function (s) { used[s.id] = true; });
      var worked = inP.length ? inP.reduce(function (t, s) { return t + (s.hours || 0); }, 0) : null;
      var paid = hoursPaid(slip);
      var basic = slip.items.filter(function (i) { return i.type === 'basic' && i.rate; })[0];
      var rate = basic ? basic.rate : job.rate;
      var row = { slipId: slip.id, payDate: slip.payDate, start: pdts.start, end: pdts.end, stated: pdts.stated, shifts: inP.map(function (s) { return s.id; }), worked: worked, paid: paid, rate: rate, gap: null, owed: null, verdict: 'info', explain: [] };
      if (worked != null && paid != null) {
        row.gap = Math.round((worked - paid) * 100) / 100;
        if (Math.abs(row.gap) < 0.25) { row.verdict = 'ok'; row.explain.push('Hours paid match your shifts (' + fmtHours(paid) + ').'); }
        else if (row.gap > 0) { row.verdict = 'differs'; row.owed = rate ? Math.round(row.gap * rate) : null; row.explain.push('You worked ' + fmtHours(worked) + ' in ' + niceDate(pdts.start, { year: false }) + ' to ' + niceDate(pdts.end, { year: false }) + ' but were paid for ' + fmtHours(paid) + ': ' + fmtHours(row.gap) + ' short' + (row.owed ? ', about ' + money(row.owed) + ' at ' + money(rate) + ' an hour' : '') + '.'); }
        else { row.verdict = 'close'; row.explain.push('You were paid for ' + fmtHours(-row.gap) + ' more than your shifts show. It may be holiday, a shift missing from your record, or an overpayment the employer could ask back.'); }
      } else if (worked == null && paid != null) { row.explain.push('No shifts loaded for these dates (' + niceDate(pdts.start, { year: false }) + ' to ' + niceDate(pdts.end, { year: false }) + ').'); }
      else if (paid == null && worked != null) { row.explain.push('The payslip does not show hours, so they cannot be compared.'); }
      /* Minimum wage for the pay reference period */
      var age = person && person.dob ? ageOn(person.dob, pdts.start) : null;
      var nm = nmwRate(pdts.start, age == null ? 17 : age, job.apprentice);
      var nmUnknown = age == null;
      var hrs = worked != null ? worked : paid;
      var counted = 0;
      slip.items.forEach(function (i) {
        if (i.group !== 'pay' || !isNum(i.amount)) return;
        if (i.type === 'basic' || i.type === 'training' || i.type === 'other') counted += i.amount;
        else if (i.type === 'overtime') counted += rate && isNum(i.units) ? Math.min(i.amount, Math.round(i.units * rate)) : i.amount;
      });
      var workDeds = slip.items.filter(function (i) { return i.group === 'ded' && i.type === 'other' && ((job.deductionKinds || {})[lc(i.label)] === 'work' || (!(job.deductionKinds || {})[lc(i.label)] && /uniform|shortage|breakage|equipment/i.test(i.label))); });
      var wd = workDeds.reduce(function (t, i) { return t + i.amount; }, 0);
      counted -= wd;
      row.nmw = { rate: nm.rate, band: nmUnknown ? 'age not set, so the lowest rate is used' : nm.band, hours: hrs, counted: counted, perHour: hrs ? Math.floor(counted / hrs) : null, short: null, workDeductions: wd, ageUnknown: nmUnknown };
      if (nmUnknown && hrs && counted < Math.round(nmwRate(pdts.start, 21, false).rate * hrs)) row.explain.push('Add your date of birth under About you: the minimum wage for this pay (' + money(Math.floor(counted / hrs)) + ' an hour) depends on your age.');
      if (hrs) {
        var need = Math.round(nm.rate * hrs);
        var withOwed = counted + (row.owed && row.gap > 0 ? row.owed : 0);
        if (counted + 1 < need && withOwed + 1 >= need) {
          row.nmw.belowUntilPaid = true;
          row.explain.push('Until the missing hours are paid, pay for these dates works out at ' + money(Math.floor(counted / hrs)) + ' an hour, below the ' + money(nm.rate) + ' minimum wage for your age (' + nm.band + '). Paying the missing hours puts it right.');
        } else if (withOwed + 1 < need) {
          row.nmw.short = need - withOwed; row.verdict = 'differs';
          row.explain.push('Pay that counts for the minimum wage is ' + money(counted) + ' for ' + fmtHours(hrs) + ' (' + money(Math.floor(counted / hrs)) + ' an hour), below ' + money(nm.rate) + ' (' + nm.band + ')' + (row.owed && row.gap > 0 ? ': even after the missing hours are paid, ' : ': ') + money(need - withOwed) + ' short.');
        }
      }
      /* Holiday */
      var hol = payOfType(slip, ['holiday']);
      var basePay = payOfType(slip, ['basic', 'overtime', 'premium']);
      row.holiday = { paid: hol, rolledUpExpected: Math.round(basePay * HOLIDAY_RATE / 100), accruedHours: hrs ? hrs * HOLIDAY_RATE / 100 : null };
      rows.push(row);
    });
    var unmatched = mine.filter(function (s) { return !used[s.id]; });
    var lastEnd = rows.length ? rows.map(function (r) { return r.end; }).sort().slice(-1)[0] : null;
    var notYetPaid = unmatched.filter(function (s) { return lastEnd && s.date > lastEnd; });
    var outside = unmatched.filter(function (s) { return !lastEnd || s.date <= lastEnd; });
    var totals = { worked: 0, paid: 0, owed: 0, holidayPaid: 0, holidayEarnedHours: 0, workedRows: 0 };
    rows.forEach(function (r) {
      if (r.worked != null) { totals.worked += r.worked; totals.workedRows++; }
      if (r.paid != null) totals.paid += r.paid;
      if (r.owed && r.gap > 0) totals.owed += r.owed;
      if (r.nmw && r.nmw.short) totals.owed += r.nmw.short;
      totals.holidayPaid += r.holiday.paid;
      if (r.holiday.accruedHours) totals.holidayEarnedHours += r.holiday.accruedHours;
    });
    var irregular = job.freq !== 'monthly' || slips.some(function (s) { return hoursPaid(s) != null; });
    var holiday = { mode: job.holiday, paid: totals.holidayPaid, earnedHours: Math.round(totals.holidayEarnedHours * 100) / 100, verdict: 'info', explain: [] };
    var rateNow = job.rate || (rows.length ? rows[rows.length - 1].rate : null);
    if (job.holiday === 'rolled-up') {
      var exp = rows.reduce(function (t, r) { return t + r.holiday.rolledUpExpected; }, 0);
      holiday.expected = exp;
      holiday.verdict = verdictFor(totals.holidayPaid, exp) === 'ok' || Math.abs(totals.holidayPaid - exp) <= rows.length * 100 ? 'ok' : (totals.holidayPaid < exp ? 'differs' : 'close');
      holiday.explain.push('Rolled-up holiday pay should be ' + HOLIDAY_RATE + '% of pay for the hours worked, shown as its own line: about ' + money(exp) + ' on these payslips; ' + money(totals.holidayPaid) + ' was paid.');
    } else if (job.holiday === 'accrued') {
      holiday.verdict = 'info';
      holiday.explain.push('Holiday builds up at ' + HOLIDAY_RATE + '% of hours worked: about ' + fmtHours(holiday.earnedHours) + ' on these payslips' + (rateNow ? ' (worth about ' + money(Math.round(holiday.earnedHours * rateNow)) + ')' : '') + '. Holiday pay of ' + money(totals.holidayPaid) + ' has been paid so far, so check your balance with your manager before the holiday year ends.');
    } else if (irregular && totals.holidayPaid === 0 && rows.length) {
      holiday.verdict = 'ask';
      holiday.explain.push('None of these payslips shows holiday pay. Workers on irregular hours build up holiday at ' + HOLIDAY_RATE + '% of hours worked: about ' + fmtHours(holiday.earnedHours) + ' so far' + (rateNow ? ' (worth about ' + money(Math.round(holiday.earnedHours * rateNow)) + ')' : '') + '. Ask how your holiday is recorded and when you can take it or be paid for it.');
    } else holiday.explain.push('Holiday pay on these payslips: ' + money(totals.holidayPaid) + '.');
    /* The holiday year: built up, taken, left, and how long is left to take it */
    if (job.holiday !== 'rolled-up' && job.holiday !== 'salaried' && (irregular || job.holiday === 'accrued') && rows.length) {
      var ref = asOf || rows[rows.length - 1].end;
      var ly = leaveYear(job.leaveYearStart, ref);
      var acc = 0, taken = 0, counted = 0;
      rows.forEach(function (r) {
        if (r.start < ly.start || r.start > ly.end) return;
        var h = r.worked != null ? r.worked : r.paid;
        if (h) { acc += h * HOLIDAY_RATE / 100; counted++; }
      });
      slips.forEach(function (s) {
        if (!s.payDate || s.payDate < ly.start || s.payDate > ly.end) return;
        s.items.forEach(function (i) { if (i.group === 'pay' && i.type === 'holiday') { if (isNum(i.units)) taken += i.units; else if (rateNow && isNum(i.amount)) taken += i.amount / rateNow; } });
      });
      acc = Math.round(acc * 100) / 100; taken = Math.round(taken * 100) / 100;
      var bal = Math.round((acc - taken) * 100) / 100;
      var left = daysBetween(ref, ly.end);
      holiday.ledger = { start: ly.start, end: ly.end, accrued: acc, taken: taken, balance: bal, value: rateNow ? Math.round(bal * rateNow) : null, daysLeft: left, periods: counted, ref: ref };
      if (holiday.verdict === 'ask') holiday.explain = ['None of these payslips shows holiday pay, so ask how your holiday is recorded. Workers on irregular hours build up holiday at ' + HOLIDAY_RATE + '% of the hours they work.'];
      else holiday.explain = totals.holidayPaid ? ['Holiday pay of ' + money(totals.holidayPaid) + ' is on these payslips.'] : [];
      holiday.explain.push('Your holiday year runs ' + niceDate(ly.start) + ' to ' + niceDate(ly.end) + '. On the payslips loaded for it you built up about ' + fmtHours(acc) + ' and took ' + fmtHours(taken) + ': about ' + fmtHours(bal) + (rateNow ? ' (worth about ' + money(Math.round(bal * rateNow)) + ')' : '') + ' left' + (bal > 0 && left <= 60 ? ', with ' + left + ' day' + (left === 1 ? '' : 's') + ' left to take it. Ask now when you can; holiday can only be carried over in limited cases.' : '.'));
      if (bal > 0 && left <= 60 && holiday.verdict === 'info') holiday.verdict = 'ask';
    }
    return { rows: rows, notYetPaid: notYetPaid, outside: outside, totals: totals, holiday: holiday, shifts: mine };
  }
  M.hoursForJob = hoursForJob;

  /* Assign shifts to jobs by employer name, or to the only job. */
  function assignShifts(project, shifts, jobId) {
    shifts.forEach(function (s) {
      if (jobId) { s.jobId = jobId; return; }
      var j = s.employer ? matchJob(project.jobs, s.employer) : null;
      if (!j && project.jobs.length === 1) j = project.jobs[0];
      s.jobId = j ? j.id : null;
    });
    project.shifts = project.shifts.concat(shifts);
    return shifts.filter(function (s) { return !s.jobId; }).length;
  }
  M.assignShifts = assignShifts;

  /* ------------------------------------------------------------------ */
  /* The next payslip: what it should say, from the shifts not paid yet  */
  /* ------------------------------------------------------------------ */
  function nextPayslip(project, job, asOf) {
    var person = project.person || {};
    var slips = project.payslips.filter(function (s) { return s.jobId === job.id && s.payDate; }).sort(function (a, b) { return a.payDate < b.payDate ? -1 : 1; });
    var last = slips[slips.length - 1];
    if (!last || job.stopped) return null;
    var dates = nextPaydays(last.payDate, job.freq, addDays(asOf || last.payDate, 400), slips.map(function (s) { return s.payDate; }));
    var payDate = dates.filter(function (d) { return d > last.payDate; })[0];
    if (!payDate) return null;
    var pseudo = { payDate: payDate, totals: {}, items: [], ytd: {} };
    var pd = slipPeriodDates(pseudo, job);
    if (last.periodEnd) {
      /* The payslips print their own dates: the next period starts the day after the last one ended. */
      var fq = FREQ[job.freq] || FREQ.monthly;
      pd = { start: addDays(last.periodEnd, 1), end: fq.base === 'm' ? addMonths(last.periodEnd, 1) : addDays(last.periodEnd, 7 * fq.weeks) };
    }
    var shifts = project.shifts.filter(function (s) { return s.jobId === job.id && s.date >= pd.start && s.date <= pd.end; });
    var hours = shifts.reduce(function (t, s) { return t + (s.hours || 0); }, 0);
    var basic = last.items.filter(function (i) { return i.type === 'basic' && i.rate; })[0];
    var rate = job.rate || (basic ? basic.rate : null);
    var notes = [];
    var gross, basis;
    var ended = asOf && pd.end > asOf;
    if (shifts.length && rate) {
      gross = Math.round(hours * rate); basis = 'shifts';
      notes.push(fmtHours(hours) + ' from ' + shifts.length + ' shift' + (shifts.length === 1 ? '' : 's') + ' at ' + money(rate) + ' an hour. Premiums, tips and holiday pay are not included.');
      if (ended) notes.push('The pay period runs to ' + niceDate(pd.end) + ', so shifts still to come will add to this.');
    } else {
      var windowN = { weekly: 8, fortnightly: 4, fourweekly: 2, monthly: 3 }[job.freq] || 3;
      var recent = slips.slice(-windowN).map(function (s) { return slipGross(s) || 0; });
      gross = isNum(job.expectedPay) ? job.expectedPay : Math.round(recent.reduce(function (a, b) { return a + b; }, 0) / Math.max(1, recent.length));
      basis = 'average';
      notes.push(shifts.length ? 'No hourly rate is set, so this uses your recent average pay.' : 'No shifts loaded for ' + niceDate(pd.start, { year: false }) + ' to ' + niceDate(pd.end, { year: false }) + ', so this uses your recent average pay.');
    }
    var yk = taxYearKey(payDate);
    if (!RATES[yk]) return null;
    var sameYear = taxYearKey(last.payDate) === yk;
    var yearSlips = slips.filter(function (s) { return taxYearKey(s.payDate) === yk; });
    var prevPay = 0, prevTax = 0;
    if (sameYear) {
      yearSlips.forEach(function (s) { prevPay += slipTaxable(s, job) || 0; prevTax += itemAmount(s, 'tax') || 0; });
      if (last.ytd.taxable != null) prevPay = last.ytd.taxable;
      if (last.ytd.tax != null) prevTax = last.ytd.tax;
    } else notes.push('This is the first payday of the ' + RATES[yk].label + ' tax year, so the year starts again.');
    var code = parseTaxCode(last.code || job.code);
    var pen = pensionDeduction({ pay: gross, basicPay: gross, freq: job.freq, pension: job.pension });
    var taxable = gross - (job.pension && job.pension.method !== 'ras' ? pen.amount : 0);
    var tax = code.valid ? payeTax({ code: code, freq: job.freq, period: periodFor(job.freq, payDate), pay: taxable, prevPay: prevPay, prevTax: prevTax, yearKey: yk }).tax : 0;
    var ni = niEmployee({ pay: gross, freq: job.freq, letter: last.niLetter || job.niLetter, yearKey: yk }).ni || 0;
    var plan = job.plan && job.plan !== 'none' ? job.plan : (person.loanPlan || 'none');
    var sl = plan !== 'none' && !person.studying ? (loanDeduction({ pay: gross, plan: plan, freq: job.freq, yearKey: yk }).amount || 0) : 0;
    var net = gross - tax - ni - sl - pen.amount;
    if (tax < 0) notes.push('The tax is a refund of ' + money(-tax) + ' through your pay: your code gives back allowance you did not use earlier in the year.');
    return { jobId: job.id, name: job.name, payDate: payDate, start: pd.start, end: pd.end, shifts: shifts.length, hours: Math.round(hours * 100) / 100, rate: rate, basis: basis,
      gross: gross, tax: tax, ni: ni, sl: sl, pension: pen.amount, net: net, code: code.valid ? code.canonical : (last.code || job.code), notes: notes };
  }
  M.nextPayslip = nextPayslip;

  /* ------------------------------------------------------------------ */
  /* The tax year across every job                                       */
  /* ------------------------------------------------------------------ */
  /* Bank holidays in England and Wales, 2024 to 2029 (GOV.UK, https://www.gov.uk/bank-holidays.json). */
  var BANK_HOLIDAYS = ['2024-01-01', '2024-03-29', '2024-04-01', '2024-05-06', '2024-05-27', '2024-08-26', '2024-12-25', '2024-12-26',
    '2025-01-01', '2025-04-18', '2025-04-21', '2025-05-05', '2025-05-26', '2025-08-25', '2025-12-25', '2025-12-26',
    '2026-01-01', '2026-04-03', '2026-04-06', '2026-05-04', '2026-05-25', '2026-08-31', '2026-12-25', '2026-12-28',
    '2027-01-01', '2027-03-26', '2027-03-29', '2027-05-03', '2027-05-31', '2027-08-30', '2027-12-27', '2027-12-28',
    '2028-01-03', '2028-04-14', '2028-04-17', '2028-05-01', '2028-05-29', '2028-08-28', '2028-12-25', '2028-12-26',
    '2029-01-01', '2029-03-30', '2029-04-02', '2029-05-07', '2029-05-28', '2029-08-27', '2029-12-25', '2029-12-26'];
  M.BANK_HOLIDAYS = BANK_HOLIDAYS;
  function isWorkingDay(iso) { var d = dow(iso); return d !== 0 && d !== 6 && BANK_HOLIDAYS.indexOf(iso) < 0; }
  function workingDayOnOrBefore(iso) { var d = iso, g = 0; while (!isWorkingDay(d) && g++ < 10) d = addDays(d, -1); return d; }
  function lastDayOfMonth(y, m) { return y + '-' + pad2(m) + '-' + pad2(new Date(Date.UTC(y, m, 0)).getUTCDate()); }
  function lastFriday(y, m) { var d = lastDayOfMonth(y, m); while (dow(d) !== 5) d = addDays(d, -1); return d; }
  M.isWorkingDay = isWorkingDay;
  /* How an employer picks its monthly payday, from the paydays so far. */
  function paydayPattern(dates) {
    var ds = (dates || []).filter(Boolean).sort();
    if (ds.length < 2) return ds.length ? { kind: 'day', day: +ds[0].slice(8, 10) } : null;
    if (ds.every(function (d) { return d === workingDayOnOrBefore(lastFriday(+d.slice(0, 4), +d.slice(5, 7))); })) return { kind: 'last-friday' };
    if (ds.every(function (d) { return d === workingDayOnOrBefore(lastDayOfMonth(+d.slice(0, 4), +d.slice(5, 7))); })) return { kind: 'last-working-day' };
    var count = {};
    ds.forEach(function (d) { var k = +d.slice(8, 10); count[k] = (count[k] || 0) + 1; });
    var best = 0, bc = -1;
    Object.keys(count).forEach(function (k) { if (count[k] > bc || (count[k] === bc && +k > best)) { bc = count[k]; best = +k; } });
    return { kind: 'day', day: best };
  }
  M.paydayPattern = paydayPattern;
  function monthlyPayday(pattern, y, m) {
    if (pattern && pattern.kind === 'last-friday') return workingDayOnOrBefore(lastFriday(y, m));
    if (pattern && pattern.kind === 'last-working-day') return workingDayOnOrBefore(lastDayOfMonth(y, m));
    var dim = new Date(Date.UTC(y, m, 0)).getUTCDate();
    return workingDayOnOrBefore(y + '-' + pad2(m) + '-' + pad2(Math.min(dim, pattern ? pattern.day : 28)));
  }
  /* The paydays after the last one, up to a date. Monthly paydays follow the employer's
     pattern (a day of the month, the last Friday or the last working day) and move to the
     working day before when they fall on a weekend or bank holiday. */
  function nextPaydays(last, freq, until, history) {
    var out = [], guard = 0;
    if (freq === 'monthly') {
      var pattern = paydayPattern((history && history.length ? history : [last]));
      var y = +last.slice(0, 4), m = +last.slice(5, 7);
      while (guard++ < 60) {
        m += 1; if (m > 12) { m = 1; y += 1; }
        var pd = monthlyPayday(pattern, y, m);
        if (pd <= last) continue;
        if (pd > until) break;
        out.push(pd);
      }
      return out;
    }
    var nominal = last;
    while (guard++ < 60) {
      nominal = addDays(nominal, 7 * FREQ[freq].weeks);
      var d = BANK_HOLIDAYS.indexOf(nominal) >= 0 ? workingDayOnOrBefore(nominal) : nominal;
      if (d > until) break;
      out.push(d);
    }
    return out;
  }
  M.nextPaydays = nextPaydays;

  function yearSummary(project, yearKey, asOf) {
    var person = project.person || {};
    var r = RATES[yearKey];
    if (!r) return null;
    var region = person.region === 'S' ? 'S' : 'rUK';
    var end = yearEnd(yearKey);
    var jobs = [];
    var tot = { taxable: 0, tax: 0, ni: 0, sl: 0, pension: 0, gross: 0, projTaxable: 0, projTax: 0 };
    project.jobs.forEach(function (job) {
      var slips = project.payslips.filter(function (s) { return s.jobId === job.id && s.payDate && taxYearKey(s.payDate) === yearKey; }).sort(function (a, b) { return a.payDate < b.payDate ? -1 : 1; });
      if (!slips.length) return;
      var t = { taxable: 0, tax: 0, ni: 0, sl: 0, pension: 0, gross: 0 };
      slips.forEach(function (s) { t.taxable += slipTaxable(s, job) || 0; t.tax += itemAmount(s, 'tax') || 0; t.ni += itemAmount(s, 'ni') || 0; t.sl += (itemAmount(s, 'sl') || 0) + (itemAmount(s, 'pgl') || 0); t.pension += itemAmount(s, 'pension') || 0; t.gross += slipGross(s) || 0; });
      var last = slips[slips.length - 1];
      var notes = [];
      if (last.ytd.taxable != null && Math.abs(last.ytd.taxable - t.taxable) > 100) { notes.push('Using the latest payslip\'s taxable pay to date (' + money(last.ytd.taxable) + ') rather than the sum of the payslips loaded (' + money(t.taxable) + ').'); t.taxable = last.ytd.taxable; }
      if (last.ytd.tax != null && Math.abs(last.ytd.tax - t.tax) > 100) { notes.push('Using the latest payslip\'s tax to date (' + money(last.ytd.tax) + ').'); t.tax = last.ytd.tax; }
      var codeNow = parseTaxCode(last.code || job.code);
      var windowN = { weekly: 8, fortnightly: 4, fourweekly: 2, monthly: 3 }[job.freq] || 3;
      var recent = slips.slice(-windowN).map(function (s) { return slipTaxable(s, job) || 0; });
      var avg = recent.length ? Math.round(recent.reduce(function (a, b) { return a + b; }, 0) / recent.length) : 0;
      var per = job.stopped ? 0 : (isNum(job.expectedPay) ? job.expectedPay : avg);
      var future = job.stopped ? [] : nextPaydays(last.payDate, job.freq, job.left && job.left < end ? job.left : end, slips.map(function (s) { return s.payDate; }));
      var projTaxable = t.taxable, projTax = t.tax, cumPay = t.taxable, cumTax = t.tax;
      future.forEach(function (d) {
        var res = payeTax({ code: codeNow, freq: job.freq, period: periodFor(job.freq, d), pay: per, prevPay: cumPay, prevTax: cumTax, yearKey: yearKey });
        cumPay += per; cumTax += res.tax || 0;
      });
      projTaxable = cumPay; projTax = cumTax;
      jobs.push({ job: job, slips: slips.length, last: last, totals: t, code: codeNow, perPeriod: per, avg: avg, future: future.length, nextPay: future[0] || null, projTaxable: projTaxable, projTax: projTax, notes: notes });
      ['taxable', 'tax', 'ni', 'sl', 'pension', 'gross'].forEach(function (k) { tot[k] += t[k]; });
      tot.projTaxable += projTaxable; tot.projTax += projTax;
    });
    var other = person.otherIncome || 0;
    var earlier = (person.earlier || []).filter(function (e) { return e && e.yearKey === yearKey; });
    var earlierPay = 0, earlierTax = 0;
    earlier.forEach(function (e) { earlierPay += e.pay || 0; earlierTax += e.tax || 0; });
    tot.taxable += earlierPay; tot.tax += earlierTax; tot.projTaxable += earlierPay; tot.projTax += earlierTax;
    var allowance = isNum(person.allowance) ? person.allowance : r.pa;
    var liabNow = annualTax(tot.taxable + other, yearKey, region, allowance);
    var liabYear = annualTax(tot.projTaxable + other, yearKey, region, allowance);
    var overNow = tot.tax - liabNow.tax;
    var overYear = tot.projTax - liabYear.tax;
    var out = { yearKey: yearKey, label: r.label, region: region, asOf: asOf, jobs: jobs, totals: tot, other: other, allowance: allowance * 100, earlier: earlier, earlierPay: earlierPay, earlierTax: earlierTax,
      liabilityNow: liabNow.tax, liabilityYear: liabYear.tax, overNow: overNow, overYear: overYear, findings: [], split: null };
    /* What the codes are doing */
    var noCode = jobs.filter(function (j) { return !j.code.valid; });
    if (noCode.length) {
      out.findings.push({ kind: 'no-code', verdict: 'ask', text: 'No tax code for ' + noCode.map(function (j) { return j.job.name; }).join(' and ') + ': add it in the job details (it is on every payslip and in the HMRC app) to see whether the year will come out right.' });
      return out;
    }
    var fullCodes = jobs.filter(function (j) { return j.code.valid && j.code.kind === 'L' && j.code.number * 10 >= allowance - 10; });
    var brJobs = jobs.filter(function (j) { return j.code.valid && (j.code.kind === 'BR' || j.code.kind === '0T' || /^D/.test(j.code.kind)); });
    var nonCum = jobs.filter(function (j) { return j.code.valid && !j.code.cumulative; });
    if (fullCodes.length >= 2) out.findings.push({ kind: 'double-allowance', verdict: 'differs', text: 'Two jobs are both using the full personal allowance (' + fullCodes.map(function (j) { return j.job.name + ' ' + j.code.canonical; }).join(', ') + '). Too little tax is being taken, and HMRC will want it back. Tell HMRC about both jobs.' });
    if (jobs.length && brJobs.length === jobs.length && overYear > 0) out.findings.push({ kind: 'no-allowance', verdict: 'differs', text: 'No job is using your personal allowance (' + brJobs.map(function (j) { return j.job.name + ' ' + j.code.canonical; }).join(', ') + '). Ask HMRC to give your allowance to your main job.' });
    nonCum.forEach(function (j) { out.findings.push({ kind: 'non-cumulative', verdict: 'ask', jobId: j.job.id, text: j.job.name + ' is using ' + j.code.canonical + ', a week 1 or month 1 basis. Any allowance you did not use earlier in the year is not being given back. If you gave them a P45, or HMRC has a cumulative code for you, ask payroll to switch.' }); });
    /* Suggest a split of the allowance when one job has spare allowance and another pays tax at a flat rate */
    if (jobs.length >= 2 && overYear > 2000) {
      var order = jobs.slice().sort(function (a, b) { return (b.code.kind === 'L' ? 1 : 0) - (a.code.kind === 'L' ? 1 : 0) || b.projTaxable - a.projTaxable; });
      var left = Math.max(0, allowance - Math.ceil(earlierPay / 100)), split = [];
      order.forEach(function (j, i) {
        var want = Math.ceil(Math.max(0, j.projTaxable) / 100 / 10) * 10 + (i === order.length - 1 ? 0 : 200);
        var give = i === order.length - 1 ? left : Math.min(left, want);
        left -= give;
        var num = Math.floor(give / 10);
        var pre = region === 'S' ? 'S' : '';
        split.push({ jobId: j.job.id, name: j.job.name, allowance: give * 100, code: num > 0 ? pre + num + 'L' : pre + 'BR', projTaxable: j.projTaxable });
      });
      out.split = split;
      out.findings.push({ kind: 'split', verdict: 'differs', text: 'At this rate about ' + money(overYear) + ' too much tax will be taken by 5 April. Ask HMRC to split your allowance: ' + split.map(function (s) { return s.name + ' ' + s.code; }).join(', ') + '.' + (earlierPay ? ' The ' + money(earlierPay) + ' you were paid in jobs you have left already used part of it.' : '') });
    } else if (overYear > 2000) {
      out.findings.push({ kind: 'over', verdict: 'differs', text: 'At this rate about ' + money(overYear) + ' too much tax will be taken by 5 April. Check your tax code with HMRC.' });
    } else if (overYear < -2000) {
      out.findings.push({ kind: 'under', verdict: 'differs', text: 'At this rate about ' + money(-overYear) + ' too little tax will be taken by 5 April. HMRC usually collects it through next year\'s tax code; telling them now avoids a bigger bill.' });
    } else if (jobs.length) {
      out.findings.push({ kind: 'on-track', verdict: 'ok', text: 'Tax for the year looks about right: within ' + money(Math.max(Math.abs(overYear), 2000)) + ' of what you owe.' });
    }
    if (overNow > 2000 && jobs.length) out.findings.push({ kind: 'stop-now', verdict: 'info', text: 'If you stopped working now and earned nothing else this tax year, you would be owed about ' + money(overNow) + '. You can claim it with form P50 (or wait for HMRC to send a P800 after 5 April).' });
    if (person.studying && tot.sl > 0) out.findings.push({ kind: 'slc', verdict: 'differs', text: money(tot.sl) + ' of student loan repayments were taken while you are studying. The Student Loans Company refunds repayments taken before the April after you leave.' });
    return out;
  }
  M.yearSummary = yearSummary;

  /* ------------------------------------------------------------------ */
  /* Everything at once                                                  */
  /* ------------------------------------------------------------------ */
  function emptyProject() {
    return { version: 1, kind: 'paid-right', person: { name: '', dob: null, region: 'rUK', studying: false, loanPlan: 'none', otherIncome: 0, allowance: null, earlier: [] }, jobs: [], payslips: [], shifts: [], settings: { asOf: null }, marks: {} };
  }
  M.emptyProject = emptyProject;

  function analyse(project, opts) {
    opts = opts || {};
    var person = project.person || {};
    var asOf = (project.settings && project.settings.asOf) || opts.asOf || latestDate(project) || '2026-12-12';
    var out = { asOf: asOf, jobs: [], slips: {}, years: {}, actions: [], counts: { slips: project.payslips.length, shifts: project.shifts.length, problems: 0, asks: 0, ok: 0 } };
    project.jobs.forEach(function (job) {
      var slips = project.payslips.filter(function (s) { return s.jobId === job.id; }).sort(function (a, b) { return (a.payDate || '') < (b.payDate || '') ? -1 : 1; });
      var byYear = {};
      slips.forEach(function (s) {
        var yk = s.payDate ? taxYearKey(s.payDate) : 'unknown';
        var earlier = byYear[yk] || [];
        var chk = checkSlip(s, job, { person: person, earlier: earlier.slice() });
        out.slips[s.id] = chk;
        (byYear[yk] = byYear[yk] || []).push(s);
        if (chk.overall === 'differs' || chk.overall === 'missing') out.counts.problems++;
        else if (chk.overall === 'ask') out.counts.asks++; else out.counts.ok++;
      });
      var hours = hoursForJob(job, slips, project.shifts, person, asOf);
      out.jobs.push({ job: job, slips: slips, hours: hours });
    });
    var years = {};
    project.payslips.forEach(function (s) { if (s.payDate && RATES[taxYearKey(s.payDate)]) years[taxYearKey(s.payDate)] = true; });
    (person.earlier || []).forEach(function (e) { if (e && RATES[e.yearKey]) years[e.yearKey] = true; });
    Object.keys(years).sort().forEach(function (yk) { out.years[yk] = yearSummary(project, yk, asOf); });
    out.currentYear = Object.keys(years).sort().slice(-1)[0] || taxYearKey(asOf);
    out.actions = buildActions(project, out);
    out.headline = headline(project, out);
    out.unassignedShifts = project.shifts.filter(function (s) { return !s.jobId; }).length;
    out.next = project.jobs.map(function (j) { return nextPayslip(project, j, asOf); }).filter(Boolean);
    return out;
  }
  M.analyse = analyse;

  function latestDate(project) {
    var d = null;
    project.payslips.forEach(function (s) { if (s.payDate && (!d || s.payDate > d)) d = s.payDate; });
    project.shifts.forEach(function (s) { if (s.date && (!d || s.date > d)) d = s.date; });
    return d;
  }
  M.latestDate = latestDate;

  function jobById(project, id) { for (var i = 0; i < project.jobs.length; i++) if (project.jobs[i].id === id) return project.jobs[i]; return null; }
  M.jobById = jobById;

  /* The to-do list: who to contact about what, with the money at stake. */
  function buildActions(project, an) {
    var acts = [];
    var person = project.person || {};
    var inc = (project.settings && project.settings.include) || {}, exc = (project.settings && project.settings.exclude) || {};
    var shiftById = {}, slipById = {};
    project.shifts.forEach(function (x) { shiftById[x.id] = x; });
    project.payslips.forEach(function (x) { slipById[x.id] = x; });
    an.jobs.forEach(function (jr) {
      var job = jr.job, items = [];
      jr.slips.forEach(function (s) {
        var chk = an.slips[s.id]; if (!chk) return;
        chk.lines.forEach(function (l) {
          var on = niceDate(s.payDate, { year: false });
          var why = (l.cause || '').replace(' Ask payroll how it was worked out.', ' How was it worked out?').replace(' Ask payroll which NI letter and pay frequency they use.', ' Which NI letter and pay frequency do you use for me?');
          if (l.key === 'tax' && (l.verdict === 'differs' || l.verdict === 'missing')) items.push({ kind: 'tax', slipId: s.id, amount: l.diff, text: 'Payslip ' + niceDate(s.payDate) + ': tax taken ' + money(l.shown || 0) + ', but ' + money(l.expected) + ' looks right for code ' + l.code + '. ' + why, short: 'The tax on my ' + on + ' payslip looks wrong: ' + money(l.shown || 0) + ' taken, ' + money(l.expected) + ' expected for code ' + l.code + '.', evidence: l.explain.slice() });
          if (l.key === 'ni' && (l.verdict === 'differs' || l.verdict === 'missing')) items.push({ kind: 'ni', slipId: s.id, amount: l.diff, text: 'Payslip ' + niceDate(s.payDate) + ': National Insurance ' + money(l.shown || 0) + ', but ' + money(l.expected) + ' looks right. ' + why, short: 'The NI on my ' + on + ' payslip looks wrong: ' + money(l.shown || 0) + ' taken, ' + money(l.expected) + ' expected.', evidence: l.explain.slice(0, 1) });
          if (l.key === 'pay' && l.verdict === 'differs') items.push({ kind: 'pay', slipId: s.id, amount: null, text: 'Payslip ' + niceDate(s.payDate) + ': ' + l.explain.join(' '), short: 'My pay lines on the ' + on + ' payslip do not add up: ' + l.explain[0] });
          if (l.key === 'net' && l.verdict === 'differs') items.push({ kind: 'net', slipId: s.id, amount: l.diff, text: 'Payslip ' + niceDate(s.payDate) + ': take-home pay is ' + money(l.shown) + ' but the lines add up to ' + money(l.expected) + '.', short: 'My ' + on + ' take-home is ' + money(l.shown) + ' but the lines add up to ' + money(l.expected) + '.', evidence: l.explain.slice() });
          if (l.key === 'pension' && l.verdict === 'differs' && l.shown != null) items.push({ kind: 'pension', slipId: s.id, amount: l.diff, text: 'Payslip ' + niceDate(s.payDate) + ': pension ' + money(l.shown) + ', but ' + money(l.expected) + ' matches the scheme details. ' + (l.cause || ''), short: 'The pension on my ' + on + ' payslip is ' + money(l.shown) + '; I expected ' + money(l.expected) + '.', evidence: l.explain.slice() });
          if (l.key === 'pension' && l.aeDue) items.push({ kind: 'ae', slipId: s.id, amount: null, once: 'ae', text: 'I earn over the automatic enrolment trigger and am 22 or over. Please confirm when I will be enrolled in the workplace pension.', short: 'When will I be put into the workplace pension? I earn over the trigger and I am 22 or over.' });
          if (l.key === 'other' && l.verdict === 'ask') items.push({ kind: 'deduction', slipId: s.id, amount: null, once: 'ded:' + lc(l.deductionLabel), text: 'What is the "' + l.deductionLabel + '" deduction (' + money(l.shown) + ' on ' + niceDate(s.payDate) + '), and where did I agree to it?', short: 'What is the ' + money(l.shown) + ' "' + l.deductionLabel + '" taken on ' + on + '?' });
          if (l.key === 'sl' && (l.verdict === 'differs' || l.verdict === 'missing') && l.shown != null && l.expected != null && Math.abs(l.shown - l.expected) > TOL_OK) items.push({ kind: 'loan', slipId: s.id, amount: l.diff, text: 'Payslip ' + niceDate(s.payDate) + ': student loan ' + money(l.shown) + ' taken, but ' + money(l.expected) + ' looks right for my pay. ' + (l.cause || ''), short: 'The student loan on my ' + on + ' payslip is ' + money(l.shown) + '; I expected ' + money(l.expected) + '.', evidence: l.explain.slice() });
          if (l.key === 'sl' && l.studying) items.push({ kind: 'sl', slipId: s.id, amount: l.shown, text: 'Student loan of ' + money(l.shown) + ' taken on ' + niceDate(s.payDate) + ' while I am still studying.' });
        });
      });
      jr.hours.rows.forEach(function (h) {
        if (!((h.gap > 0 && h.verdict === 'differs' && h.owed) || (h.nmw && h.nmw.short))) return;
        var s = slipById[h.slipId];
        var shiftLines = h.shifts.map(function (id) { return shiftById[id]; }).filter(Boolean).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : (a.start || 0) - (b.start || 0); }).map(function (x) {
          return niceDate(x.date, { day: true, year: false }) + (isNum(x.start) && isNum(x.end) ? ', ' + fmtTime(x.start) + ' to ' + fmtTime(x.end) : '') + (x.breakMins ? ', ' + x.breakMins + ' min break' : '') + ': ' + fmtHours(x.hours);
        });
        if (h.gap > 0 && h.verdict === 'differs' && h.owed) items.push({ kind: 'hours', slipId: h.slipId, amount: h.owed, text: niceDate(h.start, { year: false }) + ' to ' + niceDate(h.end) + ' (paid ' + niceDate(s.payDate) + '): my shifts add up to ' + fmtHours(h.worked) + ' but I was paid for ' + fmtHours(h.paid) + '. Please pay the missing ' + fmtHours(h.gap) + ' (' + money(h.owed) + ').', short: 'Week of ' + niceDate(h.start, { year: false }) + ' (paid ' + niceDate(s.payDate, { year: false }) + '): I worked ' + fmtHours(h.worked) + ' but was paid for ' + fmtHours(h.paid) + ', so ' + money(h.owed) + ' is missing.', evidence: ['My shifts:'].concat(shiftLines) });
        if (h.nmw && h.nmw.short) items.push({ kind: 'nmw', slipId: h.slipId, amount: h.nmw.short, text: niceDate(h.start, { year: false }) + ' to ' + niceDate(h.end) + ': my pay works out at ' + money(h.nmw.perHour) + ' an hour, below the ' + money(h.nmw.rate) + ' minimum wage for my age. Please make up the ' + money(h.nmw.short) + '.', short: 'For ' + niceDate(h.start, { year: false }) + ' to ' + niceDate(h.end, { year: false }) + ' my pay works out below the minimum wage: ' + money(h.nmw.short) + ' short.', evidence: ['My shifts:'].concat(shiftLines) });
      });
      var lgr = jr.hours.holiday.ledger;
      var holText = lgr ? (jr.hours.totals.holidayPaid ? '' : 'None of my payslips shows holiday pay. ') + 'By my count I have built up about ' + fmtHours(lgr.accrued) + ' of holiday (' + HOLIDAY_RATE + '% of the hours I worked) in the holiday year to ' + niceDate(lgr.end) + (lgr.taken ? ' and taken ' + fmtHours(lgr.taken) : '') + ', leaving about ' + fmtHours(lgr.balance) + (lgr.value ? ' (about ' + money(lgr.value) + ')' : '') + '. How is my holiday recorded, and when can I take it before the holiday year ends?' : null;
      if (jr.hours.holiday.verdict === 'ask' || jr.hours.holiday.verdict === 'differs') items.push({ kind: 'holiday', amount: null, evidence: jr.hours.holiday.ledger ? ['Holiday year ' + niceDate(jr.hours.holiday.ledger.start) + ' to ' + niceDate(jr.hours.holiday.ledger.end) + ': built up about ' + fmtHours(jr.hours.holiday.ledger.accrued) + ' (' + HOLIDAY_RATE + '% of hours worked), taken ' + fmtHours(jr.hours.holiday.ledger.taken) + ', about ' + fmtHours(jr.hours.holiday.ledger.balance) + ' left.'] : [], short: jr.hours.holiday.ledger && jr.hours.holiday.ledger.balance > 0 && jr.hours.holiday.ledger.daysLeft <= 60 ? 'I have about ' + fmtHours(jr.hours.holiday.ledger.balance) + ' of holiday left and the holiday year ends ' + niceDate(jr.hours.holiday.ledger.end, { year: false }) + '. When can I take it?' + (jr.hours.totals.holidayPaid ? '' : ' None of my payslips show holiday pay.') : 'How is my holiday recorded? None of my payslips show holiday pay, and I have worked about ' + fmtHours(jr.hours.totals.worked || jr.hours.totals.paid) + ' so far.', text: jr.hours.holiday.explain.join(' ').replace(/^None of these payslips shows holiday pay\. /, 'None of my payslips shows holiday pay. ').replace('Ask how your holiday is recorded and when you can take it or be paid for it.', 'How is my holiday recorded, and when can I take it or be paid for it?') });
      if (holText) items.forEach(function (it) { if (it.kind === 'holiday') { it.text = holText; it.evidence = []; } });
      var aeSeen = {};
      items = items.filter(function (it) { if (!it.once) return true; if (aeSeen[it.once]) return false; aeSeen[it.once] = true; return true; });
      var pensionOpt = jr.slips.length && an.slips[jr.slips[jr.slips.length - 1].id] && an.slips[jr.slips[jr.slips.length - 1].id].lines.some(function (l) { return l.key === 'pension' && l.canOptIn; });
      if (pensionOpt) items.push({ kind: 'optin', amount: null, optional: true, text: 'I would like to know how to join the workplace pension (I earn above the lower limit, so you would pay in too).', short: 'How do I join the workplace pension?' });
      items.forEach(function (it) { it.id = job.id + ':' + it.kind + ':' + (it.once || it.slipId || ''); it.chosen = it.optional ? !!inc[it.id] : !exc[it.id]; });
      var payrollItems = items.filter(function (i) { return i.kind !== 'sl'; });
      var real = payrollItems.filter(function (i) { return !i.optional; });
      if (payrollItems.length) {
        var chosen = payrollItems.filter(function (i) { return i.chosen; });
        var money_ = chosen.reduce(function (t, i) { return t + (i.kind === 'hours' || i.kind === 'nmw' ? (i.amount || 0) : 0); }, 0);
        acts.push({ id: 'payroll-' + job.id, who: 'payroll', jobId: job.id, title: 'Ask ' + job.name + ' payroll', items: payrollItems, owed: money_, priority: real.length ? 1 : 3, message: chosen.length ? payrollMessage(person, job, chosen) : null, short: chosen.length ? shortMessage(person, job, chosen) : null });
      }
      var slItems = items.filter(function (i) { return i.kind === 'sl'; });
      if (slItems.length) acts.push({ id: 'slc-' + job.id, who: 'slc', jobId: job.id, title: 'Ask the Student Loans Company for a refund', items: slItems, owed: slItems.reduce(function (t, i) { return t + (i.amount || 0); }, 0), priority: 2, message: slcMessage(person, job, slItems) });
    });
    var yk = an.currentYear, ys = an.years[yk];
    if (ys) {
      var hm = ys.findings.filter(function (f) { return f.kind === 'split' || f.kind === 'no-allowance' || f.kind === 'over' || f.kind === 'under' || f.kind === 'double-allowance'; });
      if (hm.length) acts.push({ id: 'hmrc', who: 'hmrc', title: 'Ask HMRC to correct your tax code', items: hm.map(function (f) { return { kind: f.kind, text: f.text, amount: f.kind === 'under' ? null : ys.overYear }; }), owed: ys.overYear > 0 ? ys.overYear : 0, priority: 1, message: hmrcMessage(person, ys) });
      ys.findings.filter(function (f) { return f.kind === 'non-cumulative'; }).forEach(function (f) {
        var a = acts.filter(function (x) { return x.who === 'payroll' && x.jobId === f.jobId; })[0];
        var it = { kind: 'code', id: f.jobId + ':code:', chosen: !exc[f.jobId + ':code:'], text: 'My tax code is on a week 1 or month 1 basis. If HMRC has sent you a cumulative code for me, please switch to it so unused allowance from earlier in the year is given back.', short: 'My tax code is on a week 1 or month 1 basis. Could you check whether HMRC has sent a cumulative one?' };
        if (a) { a.items.push(it); var ch = a.items.filter(function (i) { return i.chosen; }); a.message = ch.length ? payrollMessage(person, jobById(project, f.jobId), ch) : null; a.short = ch.length ? shortMessage(person, jobById(project, f.jobId), ch) : null; }
        else { var j = jobById(project, f.jobId); acts.push({ id: 'payroll-' + f.jobId, who: 'payroll', jobId: f.jobId, title: 'Ask ' + j.name + ' payroll', items: [it], owed: 0, priority: 2, message: it.chosen ? payrollMessage(person, j, [it]) : null, short: it.chosen ? shortMessage(person, j, [it]) : null }); }
      });
    }
    acts.forEach(function (a) {
      a.items.forEach(function (it, i) {
        if (!it.id) { it.id = a.id + ':' + it.kind + ':' + i; it.chosen = !exc[it.id]; }
      });
      if (a.who !== 'payroll') {
        var ch = a.items.filter(function (i) { return i.chosen; });
        if (!ch.length) a.message = null;
      }
    });
    acts.sort(function (a, b) { return a.priority - b.priority || (b.owed || 0) - (a.owed || 0); });
    return acts;
  }
  M.buildActions = buildActions;

  function signOff(person) { return 'Thanks,\n' + (person.name || '[your name]'); }
  function payrollMessage(person, job, items) {
    var lines = ['Hello,', '', 'I have checked my recent payslips from ' + job.name + ' and have ' + (items.length === 1 ? 'a question' : items.length + ' questions') + ':', ''];
    items.forEach(function (it, i) { lines.push((i + 1) + '. ' + it.text.replace(/\s+/g, ' ').trim()); });
    var withDetail = items.map(function (it, i) { return { n: i + 1, ev: it.evidence || [] }; }).filter(function (x) { return x.ev.length; });
    if (withDetail.length) {
      lines.push('', 'The details:');
      withDetail.forEach(function (x) { lines.push('', x.n + '.'); x.ev.forEach(function (e) { lines.push('   ' + e); }); });
    }
    lines.push('', 'Could you let me know, and correct anything that is wrong on my next payslip?', '', signOff(person));
    return { subject: 'Questions about my payslips', body: lines.join('\n') };
  }
  /* The short version, for a chat message to a manager (WhatsApp, Teams or a staff app). */
  function shortMessage(person, job, items) {
    var lines = ['Hi, ' + (items.length === 1 ? 'a quick question' : items.length + ' quick questions') + ' about my pay at ' + job.name + ':'];
    items.forEach(function (it, i) { lines.push((items.length > 1 ? (i + 1) + ') ' : '') + (it.short || it.text).replace(/\s+/g, ' ').trim()); });
    lines.push('Thanks' + (person.name ? ', ' + person.name.split(' ')[0] : '') + '.');
    return lines.join('\n');
  }
  M.shortMessage = shortMessage;
  function hmrcMessage(person, ys) {
    var lines = ['I would like to update my tax code for ' + ys.label + '.', ''];
    ys.jobs.forEach(function (j) { lines.push('- ' + j.job.name + ': code ' + j.code.canonical + ', taxable pay so far ' + money(j.totals.taxable) + ', expected about ' + money(j.projTaxable) + ' for the whole year.'); });
    (ys.earlier || []).forEach(function (e) { lines.push('- ' + (e.name || 'A job I have left') + ' (from my P45 or P60): pay ' + money(e.pay || 0) + ', tax ' + money(e.tax || 0) + '.'); });
    if (ys.split) {
      lines.push('', 'My personal allowance is not being used in full, so too much tax is being taken (about ' + money(ys.overYear) + ' by 5 April at this rate). Please split it between my jobs, for example:');
      ys.split.forEach(function (s) { lines.push('- ' + s.name + ': ' + s.code + ' (about ' + money(s.allowance, { whole: true }) + ' of allowance)'); });
    } else ys.findings.forEach(function (f) { if (f.verdict === 'differs') lines.push('', f.text); });
    lines.push('', 'You can do this in the HMRC app or your personal tax account ("Check your Income Tax for the current year"), or by phone. Have your National Insurance number and your employers\' PAYE references (on your payslips) ready.');
    return { subject: 'Tax code for ' + ys.label, body: lines.join('\n') };
  }
  function slcMessage(person, job, items) {
    var total = items.reduce(function (t, i) { return t + (i.amount || 0); }, 0);
    var lines = ['Hello,', '', 'I am still studying, but my employer ' + job.name + ' has taken student loan repayments from my pay:', ''];
    items.forEach(function (it) { lines.push('- ' + it.text); });
    lines.push('', 'That is ' + money(total) + ' in total. As my repayments should not start until the April after I leave my course, please refund these and let my employer know.', '', signOff(person));
    return { subject: 'Refund of student loan repayments taken while studying', body: lines.join('\n') };
  }

  function headline(project, an) {
    var ys = an.years[an.currentYear];
    var owedPay = an.actions.filter(function (a) { return a.who === 'payroll'; }).reduce(function (t, a) { return t + (a.owed || 0); }, 0);
    var h = { tax: ys ? ys.overYear : 0, owedPay: owedPay, slips: project.payslips.length, jobs: project.jobs.length, problems: an.counts.problems };
    return h;
  }

  /* ------------------------------------------------------------------ */
  /* Files to take away                                                  */
  /* ------------------------------------------------------------------ */
  function ledgerCSV(project, an) {
    var rows = [['Job', 'Pay date', 'Tax year', 'Period', 'Tax code', 'NI letter', 'Hours paid', 'Gross', 'Taxable pay', 'Tax', 'Tax expected', 'NI', 'NI expected', 'Student loan', 'Pension', 'Other deductions', 'Net pay', 'Net expected', 'Result']];
    project.payslips.slice().sort(function (a, b) { return (a.payDate || '') < (b.payDate || '') ? -1 : 1; }).forEach(function (s) {
      var job = jobById(project, s.jobId) || { name: s.employer || 'Not in a job', code: '', niLetter: '' };
      var c = an.slips[s.id] || { lines: [] };
      function L(k) { return c.lines.filter(function (l) { return l.key === k; })[0] || {}; }
      var other = s.items.filter(function (i) { return i.group === 'ded' && i.type === 'other'; }).reduce(function (t, i) { return t + i.amount; }, 0);
      rows.push([job.name, s.payDate || '', s.payDate ? taxYearKey(s.payDate) : '', c.period || s.period || '', s.code || job.code, s.niLetter || job.niLetter, hoursPaid(s) == null ? '' : hoursPaid(s), plain(slipGross(s)), plain(slipTaxable(s, job)), plain(itemAmount(s, 'tax')), plain(L('tax').expected), plain(itemAmount(s, 'ni')), plain(L('ni').expected), plain(itemAmount(s, 'sl')), plain(itemAmount(s, 'pension')), plain(other), plain(s.totals.net), plain(L('net').expected), verdictWord(c.overall)]);
    });
    return toCSV(rows);
  }
  M.ledgerCSV = ledgerCSV;
  function verdictWord(v) { return { ok: 'Matches', close: 'Within £1 (rounding)', differs: 'Differs', missing: 'Missing', ask: 'Question to ask', info: 'Noted' }[v] || ''; }
  M.verdictWord = verdictWord;
  function checksCSV(project, an) {
    var rows = [['Job', 'Pay date', 'Check', 'On payslip', 'Expected', 'Difference', 'Result', 'Working', 'Likely reason']];
    project.payslips.slice().sort(function (a, b) { return (a.payDate || '') < (b.payDate || '') ? -1 : 1; }).forEach(function (s) {
      var job = jobById(project, s.jobId) || { name: s.employer || '' };
      var c = an.slips[s.id]; if (!c) return;
      c.lines.forEach(function (l) { rows.push([job.name, s.payDate || '', l.label, plain(l.shown), plain(l.expected), plain(l.diff), verdictWord(l.verdict), (l.explain || []).join(' '), l.cause || '']); });
    });
    an.jobs.forEach(function (jr) {
      jr.hours.rows.forEach(function (h) { if (h.worked != null || (h.nmw && h.nmw.short)) rows.push([jr.job.name, h.payDate, 'Hours ' + h.start + ' to ' + h.end, h.paid == null ? '' : h.paid, h.worked == null ? '' : h.worked, h.gap == null ? '' : h.gap, verdictWord(h.verdict), h.explain.join(' '), '']); });
    });
    return toCSV(rows);
  }
  M.checksCSV = checksCSV;
  function shiftsCSV(project) {
    var rows = [['Job', 'Date', 'Start', 'End', 'Break (minutes)', 'Hours', 'Source', 'Note']];
    project.shifts.slice().sort(function (a, b) { return a.date < b.date ? -1 : 1; }).forEach(function (s) {
      var job = jobById(project, s.jobId);
      rows.push([job ? job.name : (s.employer || 'Not matched'), s.date, isNum(s.start) ? fmtTime(s.start) : '', isNum(s.end) ? fmtTime(s.end) : '', s.breakMins || 0, s.hours == null ? '' : Math.round(s.hours * 100) / 100, s.source, s.note || '']);
    });
    return toCSV(rows);
  }
  M.shiftsCSV = shiftsCSV;

  function icsEscape(s) { return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\n/g, '\\n'); }
  /* Fold calendar lines at 75 bytes of UTF-8, never splitting a character. */
  function icsFold(line) {
    var out = [], cur = '', bytes = 0;
    Array.from(line).forEach(function (ch) {
      var cp = ch.codePointAt(0), n = cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
      if (bytes + n > 75) { out.push(cur); cur = ' '; bytes = 1; }
      cur += ch; bytes += n;
    });
    out.push(cur);
    return out.join('\r\n');
  }
  /* Calendar reminders: next paydays to check, the minimum wage rise, a 21st
     birthday, the end of the tax year and the P60 deadline. */
  function reminders(project, an) {
    var person = project.person || {}, out = [];
    var asOf = an.asOf;
    an.jobs.forEach(function (jr) {
      var last = jr.slips.filter(function (s) { return s.payDate; }).slice(-1)[0];
      if (!last || jr.job.stopped) return;
      nextPaydays(last.payDate, jr.job.freq, addDays(asOf, 70), jr.slips.map(function (s) { return s.payDate; })).filter(function (d) { return d > asOf; }).slice(0, jr.job.freq === 'monthly' ? 3 : 6).forEach(function (d) {
        var nx = (an.next || []).filter(function (n) { return n.jobId === jr.job.id && n.payDate === d; })[0];
        out.push({ date: d, title: 'Check your ' + jr.job.name + ' payslip', body: (nx ? 'Paid right expects about ' + money(nx.net) + ' take-home (' + money(nx.gross) + ' gross, ' + money(nx.tax) + ' tax, ' + money(nx.ni) + ' NI). ' : '') + 'Load the new payslip into Paid right and check the tax, NI and hours.' });
      });
    });
    var ys = an.years[an.currentYear];
    if (ys) {
      var end = yearEnd(ys.yearKey);
      if (end > asOf) out.push({ date: end, title: 'Last day of the ' + ys.label + ' tax year', body: 'Check your last payslip of the year in Paid right: the year view shows whether you are owed tax.' });
      var p60 = (+end.slice(0, 4)) + '-05-31';
      if (p60 > asOf) out.push({ date: p60, title: 'P60 due from each employer you still work for', body: 'Employers must give you a P60 for ' + ys.label + ' by 31 May. Check it against Paid right\'s year view.' });
    }
    an.jobs.forEach(function (jr) {
      var lg = jr.hours.holiday.ledger;
      if (!lg || lg.balance <= 0 || lg.end <= asOf || jr.job.stopped) return;
      var when = addDays(lg.end, -28) > asOf ? addDays(lg.end, -28) : addDays(asOf, 1);
      if (when > lg.end) return;
      out.push({ date: when, title: 'Holiday year ends ' + niceDate(lg.end) + ' at ' + jr.job.name, body: 'About ' + fmtHours(lg.balance) + ' of holiday' + (lg.value ? ' (about ' + money(lg.value) + ')' : '') + ' left to take. Ask your manager when you can take it.' });
    });
    NMW.forEach(function (n) { if (n.from > asOf && daysBetween(asOf, n.from) < 200) out.push({ date: n.from, title: 'Minimum wage goes up', body: 'From ' + niceDate(n.from) + ': ' + money(n.a21) + ' an hour at 21 and over, ' + money(n.a18) + ' at 18 to 20, ' + money(n.u18) + ' under 18 and for apprentices. Check your rate on the next payslip.' }); });
    if (person.dob) {
      [18, 21].forEach(function (a) {
        var bd = (+person.dob.slice(0, 4) + a) + person.dob.slice(4);
        if (bd > asOf && daysBetween(asOf, bd) < 400) out.push({ date: bd, title: 'Your ' + a + (a === 21 ? 'st' : 'th') + ' birthday: minimum wage rate changes', body: 'From the start of your first pay period after this date, you are entitled to the ' + (a === 21 ? '21 and over (National Living Wage)' : '18 to 20') + ' rate. Check your hourly rate.' });
      });
    }
    out.sort(function (a, b) { return a.date < b.date ? -1 : 1; });
    return out;
  }
  M.reminders = reminders;
  function makeICS(list, stamp) {
    stamp = stamp || '20261212T000000Z';
    var lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Paid right//Payslip reminders//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH'];
    list.forEach(function (r, i) {
      var d = r.date.replace(/-/g, '');
      lines.push('BEGIN:VEVENT', 'UID:paid-right-' + d + '-' + i + '@local', 'DTSTAMP:' + stamp, 'DTSTART;VALUE=DATE:' + d, 'DTEND;VALUE=DATE:' + addDays(r.date, 1).replace(/-/g, ''),
        icsFold('SUMMARY:' + icsEscape(r.title)), icsFold('DESCRIPTION:' + icsEscape(r.body)), 'BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:PT9H', icsFold('DESCRIPTION:' + icsEscape(r.title)), 'END:VALARM', 'END:VEVENT');
    });
    lines.push('END:VCALENDAR');
    return lines.join('\r\n') + '\r\n';
  }
  M.makeICS = makeICS;
  function makeEml(msg, to) {
    var subj = msg.subject.replace(/[^\x20-\x7e]/g, '');
    return ['To: ' + (to || ''), 'Subject: ' + subj, 'MIME-Version: 1.0', 'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: 8bit', 'X-Unsent: 1', '', msg.body.replace(/\n/g, '\r\n'), ''].join('\r\n');
  }
  M.makeEml = makeEml;

  /* Saved projects: plain JSON. */
  function saveProject(project) { return JSON.stringify({ kind: 'paid-right', version: 1, savedAt: project.settings && project.settings.asOf || null, project: project }, null, 1); }
  function loadProject(text) {
    var data;
    try { data = JSON.parse(String(text).replace(/^\ufeff/, '')); } catch (e) { return { error: 'This file is not a Paid right project (it is not valid JSON).' }; }
    var p = data && data.project ? data.project : data;
    if (p && Array.isArray(p.jobs) && !p.payslips) { p = Object.assign({}, p, { payslips: [], shifts: p.shifts || [] }); }
    if (!p || !Array.isArray(p.jobs) || !Array.isArray(p.payslips)) return { error: 'This file is not a Paid right project (no jobs or payslips in it).' };
    var base = emptyProject();
    base.person = Object.assign(base.person, p.person || {});
    base.jobs = p.jobs.map(function (j) { return Object.assign(newJob({ name: j.name }), j); });
    base.payslips = p.payslips.map(function (s) { var n = newSlip(); Object.assign(n, s); n.totals = Object.assign({ gross: null, deductions: null, net: null, taxable: null, niable: null }, s.totals || {}); n.ytd = s.ytd || {}; n.items = s.items || []; n.read = s.read || []; n.warnings = s.warnings || []; return finishSlip(n); });
    base.shifts = (p.shifts || []).slice();
    base.settings = Object.assign(base.settings, p.settings || {});
    base.marks = p.marks || {};
    return { project: base };
  }
  M.saveProject = saveProject; M.loadProject = loadProject;

  if (typeof module !== 'undefined' && module.exports) module.exports = M;
  else root.PaidRight = M;
})(typeof window !== 'undefined' ? window : this);
/* MODEL END */
