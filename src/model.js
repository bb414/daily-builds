/* MODEL START */
/*
 * Proof of value: the model.
 *
 * Everything that reads, checks, scores, chooses, judges and writes files lives in this block, so Node can test it
 * and the Python companion (companion/proofofvalue/model.py) can mirror it function for function.
 *
 * Units, so both versions agree exactly: money in whole pence, dates as whole day numbers (days since 1970-01-01),
 * shares in whole percents or basis points, mistake rates per thousand tasks, task times in tenths of a minute
 * (estimates) or whole seconds (time logs). Rounding is floor(x + 0.5) or integer division, never a library round.
 */
var PoV = (function () {
  'use strict';

  var APP = 'proof-of-value';
  var VERSION = 1;

  // ------------------------------------------------------------------ integers and rounding

  function idiv(a, b) {
    var r = a % b;
    if (r !== 0 && (r < 0) !== (b < 0)) r += b;
    return (a - r) / b;
  }
  function roundDiv(n, d) { return idiv(2 * n + d, 2 * d); }
  function ceilDiv(n, d) { return -idiv(-n, d); }
  function rnd(x) { return Math.floor(x + 0.5); }
  function clamp(x, lo, hi) { return x < lo ? lo : (x > hi ? hi : x); }
  function isInt(x) { return typeof x === 'number' && isFinite(x) && Math.floor(x) === x; }
  function isObj(x) { return !!x && typeof x === 'object' && !Array.isArray(x); }

  // ------------------------------------------------------------------ strings

  var WS = ' \t\r\n\f\v\u00a0\ufeff';
  var SEPS = '\u00a0\ufeff\u2013\u2014\u2018\u2019\u201c\u201d\u2026\u00a3\u2022\u00b7';

  function isWs(c) { return WS.indexOf(c) >= 0; }
  function trim(s) {
    var a = 0, b = s.length;
    while (a < b && isWs(s[a])) a++;
    while (b > a && isWs(s[b - 1])) b--;
    return s.slice(a, b);
  }
  var WS_RUN = /[ \t\r\n\f\v\u00a0\ufeff]+/g, UPPER = /[A-Z]/, UPPER_RUN = /[A-Z]+/g;
  function squash(s) {
    // Trim, then turn each run of white space inside into one space.
    return trim(s).replace(WS_RUN, ' ');
  }
  function lowerAscii(s) {
    // Lower-case A to Z only, leaving every other character as it is (unlike toLowerCase on the whole string).
    return UPPER.test(s) ? s.replace(UPPER_RUN, function (m) { return m.toLowerCase(); }) : s;
  }
  function has(s, part) { return s.indexOf(part) >= 0; }
  function startsWith(s, part) { return s.slice(0, part.length) === part; }
  function cmpStr(a, b) {
    var i = 0, j = 0;
    while (i < a.length && j < b.length) {
      var ca = a.codePointAt(i), cb = b.codePointAt(j);
      if (ca !== cb) return ca < cb ? -1 : 1;
      i += ca > 0xffff ? 2 : 1;
      j += cb > 0xffff ? 2 : 1;
    }
    if (i < a.length) return 1;
    if (j < b.length) return -1;
    return 0;
  }
  function pad(n, w) { var s = String(n); while (s.length < w) s = '0' + s; return s; }
  function words(s) {
    // Lower-case ASCII words; anything else that is not punctuation or a space stays part of a word.
    var l = lowerAscii(s), out = [], cur = '';
    for (var i = 0; i < l.length; i++) {
      var ch = l[i], c = l.charCodeAt(i);
      var w = (c >= 97 && c <= 122) || (c >= 48 && c <= 57) || (c >= 128 && SEPS.indexOf(ch) < 0);
      if (w) cur += ch;
      else if (cur) { out.push(cur); cur = ''; }
    }
    if (cur) out.push(cur);
    return out;
  }
  function ordinal(n) {
    var t = n % 100, u = n % 10;
    if (t >= 11 && t <= 13) return n + 'th';
    return n + (u === 1 ? 'st' : u === 2 ? 'nd' : u === 3 ? 'rd' : 'th');
  }
  function plural(n, one, many) { return fmtInt(n) + ' ' + (n === 1 ? one : (many || one + 's')); }
  function listText(items) {
    if (items.length <= 1) return items.join('');
    return items.slice(0, -1).join(', ') + ' and ' + items[items.length - 1];
  }

  // ------------------------------------------------------------------ number formats

  function fmtInt(n) {
    var neg = n < 0, s = String(Math.abs(n)), out = '';
    while (s.length > 3) { out = ',' + s.slice(-3) + out; s = s.slice(0, -3); }
    return (neg ? '-' : '') + s + out;
  }
  function gbpPence(p) { return (p < 0 ? '-' : '') + '\u00a3' + decimal(Math.abs(p), 2); }
  function gbp(p) {
    var v = roundDiv(Math.abs(p), 100);
    return (p < 0 && v > 0 ? '-' : '') + '\u00a3' + fmtInt(v);
  }
  function decimal(n, places) {
    // n is an integer holding a number with this many decimal places: decimal(1250, 2) is "12.50".
    var neg = n < 0, a = Math.abs(n), base = 1, i;
    for (i = 0; i < places; i++) base *= 10;
    var whole = idiv(a, base), frac = a - whole * base;
    return (neg ? '-' : '') + String(whole) + (places ? '.' + pad(frac, places) : '');
  }
  function tenths(n) { return n % 10 === 0 ? String(idiv(n, 10)) : decimal(n, 1); }
  function pctBp(bp) { return fmtInt(roundDiv(bp, 100)) + '%'; }
  function minutesText(t) { return tenths(t) + ' min'; }
  function secondsText(s) {
    var m = idiv(s, 60), r = s - m * 60;
    return m + ':' + pad(r, 2);
  }
  function perHundred(pm) { return tenths(pm); }
  function monthsText(t) { return t === null ? 'never' : tenths(t) + ' months'; }

  // ------------------------------------------------------------------ dates

  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  function daysFromCivil(y, m, d) {
    y -= m <= 2 ? 1 : 0;
    var era = idiv(y, 400);
    var yoe = y - era * 400;
    var mp = (m + 9) % 12;
    var doy = idiv(153 * mp + 2, 5) + d - 1;
    var doe = yoe * 365 + idiv(yoe, 4) - idiv(yoe, 100) + doy;
    return era * 146097 + doe - 719468;
  }
  function civilFromDays(z) {
    z += 719468;
    var era = idiv(z, 146097);
    var doe = z - era * 146097;
    var yoe = idiv(doe - idiv(doe, 1460) + idiv(doe, 36524) - idiv(doe, 146096), 365);
    var y = yoe + era * 400;
    var doy = doe - (365 * yoe + idiv(yoe, 4) - idiv(yoe, 100));
    var mp = idiv(5 * doy + 2, 153);
    var d = doy - idiv(153 * mp + 2, 5) + 1;
    var m = mp < 10 ? mp + 3 : mp - 9;
    return [m <= 2 ? y + 1 : y, m, d];
  }
  function monthDays(y, m) {
    if (m === 2) return (y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0)) ? 29 : 28;
    return (m === 4 || m === 6 || m === 9 || m === 11) ? 30 : 31;
  }
  function validYmd(y, m, d) { return y >= 1900 && y <= 2200 && m >= 1 && m <= 12 && d >= 1 && d <= monthDays(y, m); }
  function iso(day) { var c = civilFromDays(day); return pad(c[0], 4) + '-' + pad(c[1], 2) + '-' + pad(c[2], 2); }
  function fromIso(s) {
    var m = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(s || '');
    if (!m) return null;
    var y = parseInt(m[1], 10), mo = parseInt(m[2], 10), d = parseInt(m[3], 10);
    return validYmd(y, mo, d) ? daysFromCivil(y, mo, d) : null;
  }
  function weekday(day) { return ((day + 3) % 7 + 7) % 7; }
  function dateText(day) { var c = civilFromDays(day); return DAYS[weekday(day)] + ' ' + c[2] + ' ' + MONTHS[c[1] - 1] + ' ' + c[0]; }
  function dateShort(day) { var c = civilFromDays(day); return c[2] + ' ' + MONTHS[c[1] - 1] + ' ' + c[0]; }
  function monthIndex(word) {
    var w = word.slice(0, 3);
    for (var i = 0; i < 12; i++) if (lowerAscii(MONTHS[i]) === w) return i + 1;
    return 0;
  }
  function clockSecs(h, mi, s, ap) {
    if (ap === 'pm' && h < 12) h += 12;
    if (ap === 'am' && h === 12) h = 0;
    if (h > 23 || mi > 59 || s > 59) return null;
    return h * 3600 + mi * 60 + s;
  }

  var RX_ISO = /^([0-9]{4})[-\/.]([0-9]{1,2})[-\/.]([0-9]{1,2})(?:[ t]([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?(?:\.[0-9]+)?)?(?:z|[+-][0-9]{2}:?[0-9]{2})?$/;
  var RX_DMY = /^(?:[a-z]{3,9},? )?([0-9]{1,2})[\/.-]([0-9]{1,2})[\/.-]([0-9]{4}|[0-9]{2}),?(?: ([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))? ?(am|pm)?)?$/;
  var RX_TEXT = /^(?:[a-z]{3,9},? )?([0-9]{1,2})(?:st|nd|rd|th)? ([a-z]{3,9})\.?,? ([0-9]{4}),?(?: ([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))? ?(am|pm)?)?$/;
  var RX_SERIAL = /^([0-9]{5})(?:\.([0-9]+))?$/;
  var RX_CLOCK = /^([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))? ?(am|pm)?$/;

  function dateOrder(rows, col) {
    // 'mdy' when some dates in a column only make sense month first (3/14/2027) and none only day first; otherwise 'dmy'.
    if (col === undefined || col === null) return 'dmy';
    var mdy = false;
    for (var r = 0; r < rows.length; r++) {
      var m = RX_DMY.exec(lowerAscii(squash(rows[r].cells[col] || '')));
      if (!m) continue;
      var a = parseInt(m[1], 10), b = parseInt(m[2], 10);
      if (a > 12 && b <= 12) return 'dmy';
      if (b > 12 && a <= 12) mdy = true;
    }
    return mdy ? 'mdy' : 'dmy';
  }
  var MDY_NOTE = 'The dates are read month first (as in 3/14/2027), because some of them only make sense that way.';
  function parseWhen(text, order) {
    // A date with an optional time: ISO, UK (or US when the day cannot be a month, or the column is month first), "14 Jul 2026", or a spreadsheet serial number.
    var s = lowerAscii(squash(text || ''));
    if (!s) return null;
    var m = RX_ISO.exec(s), y, mo, d, secs = null;
    if (m) {
      y = parseInt(m[1], 10); mo = parseInt(m[2], 10); d = parseInt(m[3], 10);
      if (m[4] !== undefined && m[4] !== '') secs = clockSecs(parseInt(m[4], 10), parseInt(m[5], 10), m[6] ? parseInt(m[6], 10) : 0, '');
    } else if ((m = RX_DMY.exec(s))) {
      d = parseInt(m[1], 10); mo = parseInt(m[2], 10); y = parseInt(m[3], 10);
      if (m[3].length === 2) y += 2000;
      if (order === 'mdy' ? d <= 12 : mo > 12 && d <= 12) { var t = d; d = mo; mo = t; }
      if (m[4] !== undefined && m[4] !== '') secs = clockSecs(parseInt(m[4], 10), parseInt(m[5], 10), m[6] ? parseInt(m[6], 10) : 0, m[7] || '');
    } else if ((m = RX_TEXT.exec(s))) {
      d = parseInt(m[1], 10); mo = monthIndex(m[2]); y = parseInt(m[3], 10);
      if (m[4] !== undefined && m[4] !== '') secs = clockSecs(parseInt(m[4], 10), parseInt(m[5], 10), m[6] ? parseInt(m[6], 10) : 0, m[7] || '');
    } else if ((m = RX_SERIAL.exec(s))) {
      var serial = parseInt(m[1], 10);
      if (serial < 20000 || serial > 80000) return null;
      var day = serial - 25569;
      if (m[2]) secs = rnd(parseFloat('0.' + m[2]) * 86400) % 86400;
      return { day: day, secs: secs };
    } else {
      return null;
    }
    if (!validYmd(y, mo, d)) return null;
    return { day: daysFromCivil(y, mo, d), secs: secs };
  }
  function parseClock(text) {
    var s = lowerAscii(squash(text || ''));
    if (!s) return null;
    var m = RX_CLOCK.exec(s);
    if (m) return clockSecs(parseInt(m[1], 10), parseInt(m[2], 10), m[3] ? parseInt(m[3], 10) : 0, m[4] || '');
    var w = parseWhen(s);
    return w && w.secs !== null ? w.secs : null;
  }

  // ------------------------------------------------------------------ CSV

  function looksBinary(text) {
    if (text.slice(0, 4) === 'PK\u0003\u0004') return 'This looks like a spreadsheet workbook (.xlsx), not a CSV. Save or export it as CSV first.';
    if (text.indexOf('\u0000') >= 0) return 'This does not look like a text file. Export it as CSV first.';
    var bad = 0, n = Math.min(text.length, 4000);
    for (var i = 0; i < n; i++) if (text[i] === '\ufffd') bad++;
    if (bad > 20) return 'This file has a lot of characters that could not be read as text. Export it as CSV (UTF-8) first.';
    return '';
  }

  function parseRecords(text, delim, limit, info) {
    // Quote-aware CSV reader. Returns [{cells, rec}] where rec counts records from 1, as a spreadsheet would number rows.
    // info (optional) gets unclosed: the row where a quote mark opened and was never closed (0 when all are closed).
    var out = [], row = [], field = '', q = false, i = 0, n = text.length, rec = 1, wasQuoted = false, qRec = 0;
    while (i < n) {
      var c = text[i];
      if (q) {
        if (c === '"') {
          if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
          q = false; i++; continue;
        }
        field += c; i++; continue;
      }
      if (c === '"' && field === '' && !wasQuoted) { q = true; wasQuoted = true; qRec = rec; i++; continue; }
      if (c === delim) { row.push(field); field = ''; wasQuoted = false; i++; continue; }
      if (c === '\r' || c === '\n') {
        row.push(field); field = ''; wasQuoted = false;
        out.push({ cells: row, rec: rec });
        rec++; row = [];
        if (c === '\r' && text[i + 1] === '\n') i++;
        i++;
        if (limit && out.length >= limit) return out;
        continue;
      }
      field += c; i++;
    }
    if (field !== '' || row.length || wasQuoted) { row.push(field); out.push({ cells: row, rec: rec }); }
    if (info) info.unclosed = q ? qRec : 0;
    return out;
  }
  function unclosedText(rec) {
    return 'A quote mark opened on row ' + rec + ' is never closed, so everything after it was read as one cell; check that row in the file.';
  }
  function blankRow(cells) {
    for (var i = 0; i < cells.length; i++) if (trim(cells[i]) !== '') return false;
    return true;
  }
  function detectDelimiter(text) {
    var cands = [',', '\t', ';'], best = ',', bestScore = -1;
    for (var k = 0; k < cands.length; k++) {
      var recs = parseRecords(text, cands[k], 25), counts = {}, mode = 0, modeN = 0;
      for (var r = 0; r < recs.length; r++) {
        if (blankRow(recs[r].cells)) continue;
        var w = recs[r].cells.length;
        if (w < 2) continue;
        counts[w] = (counts[w] || 0) + 1;
        if (counts[w] > modeN || (counts[w] === modeN && w > mode)) { mode = w; modeN = counts[w]; }
      }
      var score = mode * modeN;
      if (score > bestScore) { best = cands[k]; bestScore = score; }
    }
    return best;
  }
  function readTable(text) {
    // Returns {error, delim, headerRec, headers, rows: [{cells, rec}], blank}
    var res = { error: '', delim: ',', headerRec: 0, headers: [], rows: [], blank: 0, unclosed: 0 };
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    var bin = looksBinary(text);
    if (bin) { res.error = bin; return res; }
    if (trim(text) === '') { res.error = 'The file is empty.'; return res; }
    var delim = detectDelimiter(text);
    var info = { unclosed: 0 }, recs = parseRecords(text, delim, 0, info);
    res.delim = delim;
    res.unclosed = info.unclosed;
    // The header is the first of the opening rows that is nearly as wide as the widest of them (skips title lines).
    var maxw = 0, seen = 0, i, k;
    for (i = 0; i < recs.length && seen < 10; i++) {
      if (blankRow(recs[i].cells)) continue;
      seen++;
      var filled = 0;
      for (k = 0; k < recs[i].cells.length; k++) if (trim(recs[i].cells[k]) !== '') filled++;
      if (filled > maxw) maxw = filled;
    }
    var h = -1;
    for (i = 0; i < recs.length; i++) {
      if (blankRow(recs[i].cells)) continue;
      var f = 0;
      for (k = 0; k < recs[i].cells.length; k++) if (trim(recs[i].cells[k]) !== '') f++;
      if (f * 10 >= maxw * 6 && f >= 2) { h = i; break; }
      if (maxw < 2) { h = i; break; }
    }
    if (h < 0) { res.error = 'Could not find a header row.'; return res; }
    res.headerRec = recs[h].rec;
    res.headers = recs[h].cells.map(function (x) { return squash(x); });
    for (i = h + 1; i < recs.length; i++) {
      if (blankRow(recs[i].cells)) { res.blank++; continue; }
      res.rows.push(recs[i]);
    }
    return res;
  }
  function csvCell(v) {
    var s = v === null || v === undefined ? '' : String(v);
    if (s && (s[0] === '=' || s[0] === '+' || s[0] === '@' || s[0] === '\t' || s[0] === '\r' || (s[0] === '-' && s.length > 1 && !/^-[0-9][0-9.,]*%?$/.test(s)))) s = "'" + s;
    if (has(s, ',') || has(s, '"') || has(s, '\n') || has(s, '\r')) s = '"' + s.split('"').join('""') + '"';
    return s;
  }
  function toCsv(rows) {
    var out = '';
    for (var i = 0; i < rows.length; i++) out += rows[i].map(csvCell).join(',') + '\r\n';
    return out;
  }

  // ------------------------------------------------------------------ the idea form

  var FIELDS = [
    ['submitted', 'Submitted', 'Timestamp'],
    ['name', 'Raised by', 'Your name'],
    ['email', 'Email', 'Email address'],
    ['dept', 'Team', 'Which team are you in?'],
    ['site', 'Site', 'Which site are you based at?'],
    ['title', 'Idea', 'Give your idea a short name'],
    ['process', 'Task today', 'What task or process would AI help with? Describe what happens today.'],
    ['help', 'Kind of help', 'What kind of help do you have in mind? (tick all that apply)'],
    ['volume', 'Times a month', 'Roughly how many times a month is this task done (across the whole business)?'],
    ['minutes', 'Minutes each', 'Roughly how many minutes does it take each time?'],
    ['share', 'Time AI could save', 'How much of that time could AI save?'],
    ['errRate', 'Mistakes per 100', 'How often does it go wrong today? (mistakes per 100 times)'],
    ['errCost', 'Cost of a mistake', 'Roughly what does one mistake cost to put right? (\u00a3)'],
    ['revenue', 'Extra sales a month', 'Could it bring in extra sales? If so, roughly how much a month (\u00a3)?'],
    ['dataOwner', 'Data owner', 'Who owns or looks after the data it would need?'],
    ['dataWhere', 'Where the data lives', 'Where does that data live today?'],
    ['systems', 'Systems', 'Which systems would it need to work with? (tick all that apply)'],
    ['customer', 'Customers see it', 'Would customers see it or talk to it?'],
    ['personal', 'Personal data', 'Would it use personal information about customers or staff?'],
    ['people', 'Decisions about people', 'Would it help make decisions about people (for example hiring, rotas, pay or refunds)?'],
    ['owner', 'Pilot owner', 'Who would be willing to run a small pilot?'],
    ['notes', 'Notes', 'Anything else we should know?']
  ];
  var FIELD_KEYS = FIELDS.map(function (f) { return f[0]; });
  function fieldLabel(key) {
    for (var i = 0; i < FIELDS.length; i++) if (FIELDS[i][0] === key) return FIELDS[i][1];
    return key;
  }

  var HELP_OPTIONS = ['Draft or write text', 'Summarise or read documents', 'Answer questions', 'Pull details out of documents or forms',
    'Sort, tag or route things', 'Forecast or plan', 'Spot patterns or problems', 'Check images or photos', 'Turn speech into notes', 'Something else'];
  var SHARE_OPTIONS = ['A little (under a quarter)', 'About a quarter to a half', 'Half or more', 'Not sure'];
  var WHERE_OPTIONS = ['In one system', 'Spread across spreadsheets or emails', 'Mostly on paper', 'Not sure'];
  var SYSTEM_OPTIONS = ['Till and sales', 'Ordering and stock', 'Accounts', 'Rota and payroll', 'Email', 'Website or online shop',
    'Production or job sheets', 'Customer records', 'None'];
  var YESNO_OPTIONS = ['Yes', 'No', 'Not sure'];

  function formQuestions() {
    var o = [];
    o.push('AI ideas: questions to paste into your own form');
    o.push('');
    o.push('Keep the wording close to this and Proof of value will recognise every column of the export by itself.');
    o.push('Questions marked * are the ones scoring needs. Multiple-choice answers can be ticked more than once where it says so.');
    o.push('');
    var opts = { help: HELP_OPTIONS, share: SHARE_OPTIONS, dataWhere: WHERE_OPTIONS, systems: SYSTEM_OPTIONS, customer: YESNO_OPTIONS, personal: YESNO_OPTIONS, people: YESNO_OPTIONS };
    var need = { title: 1, process: 1, dept: 1, volume: 1, minutes: 1, errRate: 1, dataOwner: 1 };
    var n = 0;
    for (var i = 0; i < FIELDS.length; i++) {
      var k = FIELDS[i][0];
      if (k === 'submitted' || k === 'email') continue;
      n++;
      o.push(n + '. ' + FIELDS[i][2] + (need[k] ? ' *' : ''));
      if (opts[k]) o.push('   Options: ' + opts[k].join('; '));
      else if (k === 'volume') o.push('   A number, a range such as 200-300, or "50 a week" are all fine.');
      else if (k === 'minutes') o.push('   A number of minutes; "2 hours" or "90 seconds" are fine too.');
      else if (k === 'errRate') o.push('   For example 2, "2 in 100" or "1 in 50". Leave blank if you have no idea.');
    }
    o.push('');
    o.push('Most forms tools add a timestamp column to the export on their own; keep it.');
    return o.join('\n') + '\n';
  }
  function templateCsv() {
    var head = FIELDS.map(function (f) { return f[2]; });
    var ex = ['2026-07-14 09:12', 'Sam Example', 'sam@example.org', 'Shops', 'High Street', 'Next-day order from leftovers',
      'Each evening the shop manager counts what is left, writes it on the waste sheet and works out tomorrow\'s order by hand.',
      'Forecast or plan; Pull details out of documents or forms', '300', '25', 'Half or more', '4', '15', '',
      'Area manager', 'In one system', 'Till and sales; Ordering and stock', 'No', 'No', 'No', 'Sam Example', 'Happy to try it in my shop first.'];
    return toCsv([head, ex]);
  }

  // ------------------------------------------------------------------ reading an export: which column is which

  var RULES = [
    ['submitted', ['timestamp', 'submitted', 'submission', 'completion time', 'start time', 'date'], ['update', 'review', 'pilot']],
    ['email', ['email', 'e-mail'], []],
    ['name', ['your name', 'full name', 'name'], ['idea', 'short name', 'system', 'tool', 'who owns', 'who would', 'owner', 'looks after', 'process', 'task', 'pilot']],
    ['dept', ['which team', 'your team', 'team', 'department', 'dept', 'part of the business', 'part of the practice', 'part of the organisation', 'part of the firm',
              'part of the company', 'business area', 'area do you work', 'do you work in', 'service line', 'function'], ['who would', 'pilot', 'help']],
    ['site', ['which shop', 'which site', 'based at', 'site', 'branch', 'location', 'store'], ['data']],
    ['title', ['idea name', 'short name', 'name your idea', 'idea title', 'give your idea', 'your idea', 'title', 'idea'], ['describe', 'anything else', 'how did you hear', 'pilot']],
    ['process', ['what task', 'which task', 'what process', 'what happens today', 'describe', 'problem', 'process', 'task'],
      ['how many', 'minutes', 'mins', 'how long', 'who would', 'owns', 'systems', 'data', 'per month', 'per task', 'save']],
    ['help', ['kind of help', 'type of help', 'type of ai', 'what could ai do', 'how could ai help', 'kind of ai', 'ai could do', 'kinds of help', 'kinds of ai',
              'types of help', 'types of ai', 'sort of help', 'what help', 'ai help'], []],
    ['volume', ['how many times', 'times a month', 'times per month', 'tasks per month', 'tasks per', 'per month', 'a month', 'volume', 'how often is', 'how often do', 'frequency'],
      ['minute', 'mins', 'how long', '\u00a3', 'cost', 'mistake', 'error', 'wrong', 'sales', 'revenue']],
    ['minutes', ['how many minutes', 'minutes', 'mins', 'how long', 'time taken', 'duration', 'time per task', 'time each'], ['save', 'saving']],
    ['share', ['how much of that time', 'could ai save', 'could it save', 'time saved', 'saving', 'save', 'how much of that', 'take off you', 'could ai take',
               'free up'], []],
    ['errRate', ['go wrong', 'mistakes per', 'errors per', 'error rate', 'mistake rate', 'how often', 'mistakes', 'errors'], ['cost', '\u00a3', 'put right', 'fix']],
    ['errCost', ['cost to put right', 'cost of a mistake', 'cost per mistake', 'cost per error', 'put right', 'mistake cost', 'error cost', 'cost to fix'], []],
    ['revenue', ['extra sales', 'more sales', 'bring in', 'revenue', 'sales'], ['till and sales']],
    ['dataOwner', ['who owns', 'owns the data', 'data owner', 'looks after the data', 'who looks after', 'responsible for the data'], []],
    ['dataWhere', ['where does', 'data live', 'where the data', 'where is the data', 'where is that data', 'data kept', 'kept today', 'stored', 'data is held',
                   'data held', 'is held', 'held today', 'kept'], []],
    ['systems', ['which systems', 'systems', 'software', 'work with', 'connect to', 'integrat'], []],
    ['customer', ['customers see', 'customer-facing', 'customer facing', 'talk to it', 'customers use', 'customers interact', 'clients see', 'client-facing',
                  'client facing', 'clients use', 'would clients', 'would customers', 'would patients', 'would members', 'would students', 'would the public',
                  'public see', 'patients see', 'students see', 'members see', 'see the output', 'tenants see', 'residents see', 'would tenants',
                  'would residents', 'service users', 'would parents', 'would pupils', 'would guests', 'guests see'], ['personal', 'decision']],
    ['personal', ['personal information', 'personal data', 'personal details', 'about customers or staff', 'personal', 'confidential', 'sensitive',
                  'special category', 'client data', 'patient data'], []],
    ['people', ['decisions about people', 'decide about people', 'about people', 'decisions about staff', 'hiring', 'decisions about clients',
                'decisions about customers', 'decisions about individuals', 'decisions about', 'decide things about', 'who gets'], []],
    ['owner', ['run a small pilot', 'willing to run', 'run a pilot', 'lead the pilot', 'pilot owner', 'pilot lead', 'who would lead', 'who would run', 'owner',
               'willing to lead', 'lead a small pilot', 'lead a pilot', 'champion', 'would lead', 'be willing', 'help test', 'test it', 'try it out', 'volunteer'],
     ['data']],
    ['notes', ['anything else', 'other comments', 'comments', 'notes', 'other information'], []]
  ];

  function headerScore(header, rule) {
    var h = lowerAscii(squash(header)), best = 0, i;
    if (!h) return 0;
    for (i = 0; i < rule[2].length; i++) if (has(h, rule[2][i])) return 0;
    for (i = 0; i < rule[1].length; i++) {
      var p = rule[1][i];
      if (has(h, p)) {
        var w = 2 + Math.min(4, p.split(' ').length) + (h === p ? 1 : 0);
        if (w > best) best = w;
      }
    }
    return best;
  }
  function columnShape(rows, col) {
    var n = 0, emails = 0, dates = 0;
    for (var r = 0; r < rows.length && r < 200; r++) {
      var v = trim(rows[r].cells[col] || '');
      if (!v) continue;
      n++;
      if (/^[^@ ]+@[^@ ]+\.[^@ ]+$/.test(v)) emails++;
      if (parseWhen(v)) dates++;
    }
    return { n: n, emails: emails, dates: dates };
  }
  function mapColumns(headers, rows) {
    var cand = [], c, f;
    for (c = 0; c < headers.length; c++) {
      var shape = columnShape(rows, c);
      for (f = 0; f < RULES.length; f++) {
        var s = headerScore(headers[c], RULES[f]);
        var key = RULES[f][0];
        if (key === 'email' && shape.n && shape.emails * 10 >= shape.n * 6) s = Math.max(s, 5) + 1;
        if (key === 'submitted' && shape.n && shape.dates * 10 >= shape.n * 8) s = Math.max(s, 4) + 1;
        if (s >= 3) cand.push({ col: c, f: f, score: s });
      }
    }
    cand.sort(function (a, b) { return b.score - a.score || a.col - b.col || a.f - b.f; });
    var usedCol = {}, usedField = {}, out = [];
    for (c = 0; c < headers.length; c++) out.push({ col: c, header: headers[c], field: '', score: 0 });
    for (var i = 0; i < cand.length; i++) {
      var k = cand[i], fk = RULES[k.f][0];
      if (usedCol[k.col] || usedField[fk]) continue;
      usedCol[k.col] = true; usedField[fk] = true;
      out[k.col].field = fk; out[k.col].score = k.score;
    }
    return out;
  }

  // ------------------------------------------------------------------ reading answers

  var UNKNOWN_WORDS = ['?', '??', 'dont know', "don't know", 'do not know', 'unknown', 'not sure', 'no idea', 'tbc', 'tbd', 'idk', 'unsure', 'n/a', 'na',
    'not applicable', 'x', 'varies', 'it varies', 'depends'];
  var ZERO_WORDS = ['0', 'none', 'nothing', 'zero', 'nil', 'no', 'never', '-', 'not really', 'unlikely', 'no extra sales', 'no sales'];
  var NUM_WORDS = [['once', '1'], ['twice', '2'], ['a dozen', '12'], ['dozen', '12'], ['a couple of', '2'], ['a couple', '2'], ['couple of', '2'], ['twelve', '12'], ['eleven', '11'],
    ['ten', '10'], ['nine', '9'], ['eight', '8'], ['seven', '7'], ['six', '6'], ['five', '5'], ['four', '4'], ['three', '3'], ['two', '2'], ['one', '1'],
    ['a hundred', '100'], ['hundred', '100']];
  var FILLERS = ['approximately', 'approx.', 'approx', 'roughly', 'around', 'about', 'circa', 'maybe', 'perhaps', 'probably', 'at least', 'up to', 'over',
    'under', 'nearly', 'almost', 'more than', 'less than', 'c.', '~', '+', 'ish', 'or so'];

  function replaceWord(s, word, rep) {
    // Replace whole-word occurrences (bounded by start, end or a non-letter).
    if (s.indexOf(word) < 0) return s;
    var out = '', i = 0, n = word.length;
    while (i < s.length) {
      if (s.slice(i, i + n) === word) {
        var before = i === 0 ? ' ' : s[i - 1], after = i + n >= s.length ? ' ' : s[i + n];
        var lb = /[a-z]/.test(before), la = /[a-z]/.test(after);
        if (!lb && !la) { out += rep; i += n; continue; }
      }
      out += s[i]; i++;
    }
    return out;
  }
  function numberTokens(s) {
    // Numbers in a cleaned answer: "1,200", "1.5k", "40". Commas followed by exactly three digits are thousands separators.
    var out = [], re = /[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?k?|\.[0-9]+k?/g, m;
    while ((m = re.exec(s))) {
      var t = m[0], k = 1;
      if (t[t.length - 1] === 'k') { k = 1000; t = t.slice(0, -1); }
      out.push({ v: parseFloat(t.split(',').join('')) * k, at: m.index, end: m.index + m[0].length });
    }
    return out;
  }
  function cleanAnswer(raw) {
    var s = ' ' + lowerAscii(squash(raw)) + ' ';
    // A comma followed by one or two digits is a decimal comma ("12,5"); one followed by three is a thousands separator.
    s = s.replace(/([0-9]),([0-9]{1,2})(?![0-9])/g, '$1.$2');
    s = s.split('\u2013').join('-').split('\u2014').join('-').split('\u00a3').join(' ');
    var i;
    for (i = 0; i < NUM_WORDS.length; i++) s = replaceWord(s, NUM_WORDS[i][0], NUM_WORDS[i][1]);
    for (i = 0; i < FILLERS.length; i++) if (s.indexOf(FILLERS[i]) >= 0) s = s.split(FILLERS[i]).join(' ');
    return squash(s);
  }
  function rangeOf(s) {
    // [lo, hi] from a cleaned answer, or [v] for one number, or null.
    var toks = numberTokens(s);
    if (!toks.length) return null;
    if (toks.length === 1) return [toks[0].v];
    if (toks.length === 2) {
      var mid = s.slice(toks[0].end, toks[1].at);
      if (/^ ?(?:-|to|or|and|\/) ?$/.test(mid)) {
        var a = toks[0].v, b = toks[1].v;
        return a <= b ? [a, b] : [b, a];
      }
    }
    return 'many';
  }
  function tri(lo, hi) {
    // A three-point estimate from one number (low and high filled in later from the spread) or a range.
    if (lo === hi) return [null, lo, null];
    return [lo, roundDiv(lo + hi, 2), hi];
  }

  var FREQ_WORDS = [['daily', '1 a day'], ['every day', '1 a day'], ['each day', '1 a day'], ['every working day', '1 a day'], ['weekly', '1 a week'],
    ['every week', '1 a week'], ['each week', '1 a week'], ['fortnightly', '26 a year'], ['every two weeks', '26 a year'], ['monthly', '1 a month'],
    ['every month', '1 a month'], ['each month', '1 a month'], ['quarterly', '4 a year'], ['every quarter', '4 a year'], ['yearly', '1 a year'],
    ['annually', '1 a year'], ['every year', '1 a year']];
  function readVolume(raw) {
    var s = cleanAnswer(raw), said = '';
    if (!s) return { v: null };
    for (var fi = 0; fi < FREQ_WORDS.length; fi++) if (s === FREQ_WORDS[fi][0]) { said = s; s = FREQ_WORDS[fi][1]; break; }
    if (UNKNOWN_WORDS.indexOf(s) >= 0 || ZERO_WORDS.indexOf(s) >= 0) return { v: null, err: 'no number given' };
    var r = rangeOf(s);
    if (r === null) return { v: null, err: 'not a number' };
    if (r === 'many') return { v: null, err: 'more than one number' };
    var unit = 'month', note = '';
    if (/(?:a|per|each|every) ?day|daily|a night|per night|nightly|per shift|a shift/.test(s)) unit = 'day';
    else if (/(?:a|per|each|every) ?week|weekly|\bpw\b|a wk|per wk/.test(s)) unit = 'week';
    else if (/(?:a|per|each|every) ?year|annual|yearly|\bpa\b|a yr|per yr/.test(s)) unit = 'year';
    var conv = function (v) {
      if (unit === 'day') return rnd(v * 30);
      if (unit === 'week') return rnd(v * 52 / 12);
      if (unit === 'year') return rnd(v / 12);
      return rnd(v);
    };
    var lo = conv(r[0]), hi = conv(r.length > 1 ? r[1] : r[0]);
    if (unit === 'day') note = 'read as a daily figure and multiplied by 30';
    if (unit === 'week') note = 'read as a weekly figure and multiplied by 52 then divided by 12';
    if (unit === 'year') note = 'read as a yearly figure and divided by 12';
    if (said) note = 'read "' + said + '" as ' + s + (note ? ', ' + note : '');
    if (hi === 0 && (r.length > 1 ? r[1] : r[0]) > 0) return { v: null, err: 'fewer than one a month, which rounds to none; give a monthly figure' };
    var capped = false;
    if (hi > 1000000) { hi = 1000000; capped = true; }
    if (lo > hi) lo = hi;
    return { v: tri(lo, hi), note: note, capped: capped };
  }
  function readMinutes(raw) {
    var s = cleanAnswer(raw);
    if (!s) return { v: null };
    if (UNKNOWN_WORDS.indexOf(s) >= 0 || ZERO_WORDS.indexOf(s) >= 0) return { v: null, err: 'no number given' };
    var m = /^([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?$/.exec(s), note = '';
    if (m) {
      var t = m[3] ? parseInt(m[1], 10) * 600 + parseInt(m[2], 10) * 10 + idiv(parseInt(m[3], 10), 6) : parseInt(m[1], 10) * 600 + parseInt(m[2], 10) * 10;
      return { v: tri(t, t), note: 'read ' + s + ' as hours and minutes' };
    }
    if (/^(?:a |an |1 )?half (?:an |a )?hour/.test(s)) return { v: tri(300, 300), note: 'read as 30 minutes' };
    if (/^(?:an|a|1) hour$/.test(s)) return { v: tri(600, 600), note: 'read as 60 minutes' };
    if (/^(?:a|1) (?:min|minute)$/.test(s)) return { v: tri(10, 10) };
    var hm = /^([0-9]+(?:\.[0-9]+)?) ?(?:h|hr|hrs|hour|hours) ?(?:and )?([0-9]+) ?(?:m|min|mins|minute|minutes)?$/.exec(s);
    if (hm) { var th = rnd(parseFloat(hm[1]) * 600) + parseInt(hm[2], 10) * 10; return { v: tri(th, th), note: 'read as hours and minutes' }; }
    var r = rangeOf(s);
    if (r === null) return { v: null, err: 'not a number' };
    if (r === 'many') return { v: null, err: 'more than one number' };
    var unit = 'min';
    if (/[0-9. ](?:day|days)\b/.test(s + ' ') && !/min|hour/.test(s)) unit = 'day';
    else if (/[0-9. ](?:week|weeks|wk|wks)\b/.test(s + ' ') && !/min|hour/.test(s)) unit = 'week';
    else if (/[0-9. ](?:h|hr|hrs|hour|hours)\b/.test(s + ' ') && !/min/.test(s)) unit = 'hour';
    else if (/[0-9. ](?:s|sec|secs|second|seconds)\b/.test(s + ' ') && !/min/.test(s)) unit = 'sec';
    var conv = function (v) {
      if (unit === 'day') return rnd(v * 4500);
      if (unit === 'week') return rnd(v * 22500);
      if (unit === 'hour') return rnd(v * 60 * 10);
      if (unit === 'sec') return rnd(v * 10 / 60);
      return rnd(v * 10);
    };
    if (unit === 'day') note = 'read as working days of 7.5 hours';
    if (unit === 'week') note = 'read as working weeks of 37.5 hours';
    if (unit === 'hour') note = 'read as hours';
    if (unit === 'sec') note = 'read as seconds';
    var lo = conv(r[0]), hi = conv(r.length > 1 ? r[1] : r[0]), capped = false;
    if (hi > 100000) { hi = 100000; capped = true; }
    if (lo > hi) lo = hi;
    if (hi <= 0) return { v: null, err: 'zero minutes' };
    return { v: tri(lo, hi), note: note, capped: capped };
  }
  var SHARE_BANDS = [
    ['half or more', [40, 60, 80]], ['more than half', [40, 60, 80]], ['over half', [40, 60, 80]], ['most', [40, 60, 80]],
    ['quarter to a half', [20, 35, 50]], ['quarter to half', [20, 35, 50]],
    ['under a quarter', [5, 15, 25]], ['less than a quarter', [5, 15, 25]], ['a little', [5, 15, 25]], ['little', [5, 15, 25]], ['small', [5, 15, 25]],
    ['nearly all', [60, 80, 95]], ['almost all', [60, 80, 95]], ['all of it', [60, 80, 95]], ['a lot', [40, 60, 80]], ['lots', [40, 60, 80]],
    ['a quarter', [20, 35, 50]], ['some', [20, 35, 50]],
    ['not sure', [10, 30, 60]], ["don't know", [10, 30, 60]], ['dont know', [10, 30, 60]], ['unsure', [10, 30, 60]],
    ['half', [null, 50, null]]
  ];
  function readShare(raw) {
    var s = lowerAscii(squash(raw));
    if (!s) return { v: null };
    var nums = rangeOf(cleanAnswer(raw));
    if (nums !== null && nums !== 'many') {
      var lo = rnd(nums[0]), hi = rnd(nums.length > 1 ? nums[1] : nums[0]);
      if (hi > 100) return { v: null, err: 'more than 100%' };
      return { v: tri(lo, hi) };
    }
    for (var i = 0; i < SHARE_BANDS.length; i++) {
      if (has(s, SHARE_BANDS[i][0])) {
        var b = SHARE_BANDS[i][1];
        return { v: [b[0], b[1], b[2]], note: b[0] === 10 && b[2] === 60 ? 'not sure, so a wide 10% to 60% was used' : '' };
      }
    }
    return { v: null, err: 'not a share of time' };
  }
  var RARE_WORDS = ['rarely', 'very rarely', 'hardly ever', 'almost never', 'seldom', 'not often'];
  function readRate(raw) {
    // Mistakes per hundred tasks, held per thousand.
    var s = cleanAnswer(raw);
    if (!s) return { v: null };
    if (ZERO_WORDS.indexOf(s) >= 0) return { v: [0, 0, 0] };
    if (UNKNOWN_WORDS.indexOf(s) >= 0) return { v: null, err: 'no number given' };
    if (RARE_WORDS.indexOf(s) >= 0) return { v: [0, 10, 20], note: 'read "' + s + '" as about 1 in 100 (0 to 2)' };
    var m = /^([0-9]+(?:\.[0-9]+)?) ?(?:in|out of|per|\/) ?([0-9]+(?:,[0-9]{3})*)$/.exec(s);
    if (m) {
      var a = parseFloat(m[1]), b = parseFloat(m[2].split(',').join(''));
      if (b <= 0 || a > b) return { v: null, err: 'not a rate' };
      var pm = rnd(a * 1000 / b);
      return { v: tri(pm, pm), note: b !== 100 ? 'read ' + s + ' as ' + tenths(pm) + ' in 100' : '' };
    }
    var r = rangeOf(s);
    if (r === null) return { v: null, err: 'not a number' };
    if (r === 'many') return { v: null, err: 'more than one number' };
    var lo = rnd(r[0] * 10), hi = rnd((r.length > 1 ? r[1] : r[0]) * 10);
    if (hi > 1000) return { v: null, err: 'more than 100 in 100' };
    return { v: tri(lo, hi) };
  }
  function readMoney(raw, optional, cap) {
    var s = cleanAnswer(raw);
    if (!s) return { v: null };
    if (UNKNOWN_WORDS.indexOf(s) >= 0) return { v: null, err: 'no amount given' };
    if (ZERO_WORDS.indexOf(s) >= 0 || startsWith(s, 'no ')) return { v: optional ? null : [0, 0, 0], zero: true };
    var r = rangeOf(s);
    if (r === null) return { v: null, err: 'not an amount' };
    if (r === 'many') return { v: null, err: 'more than one amount' };
    var lo = rnd(r[0] * 100), hi = rnd((r.length > 1 ? r[1] : r[0]) * 100), capped = false;
    if (hi > cap) { hi = cap; capped = true; }
    if (lo > hi) lo = hi;
    return { v: tri(lo, hi), capped: capped };
  }
  function yesNo(raw) {
    var s = lowerAscii(squash(raw));
    while (s && '.!?'.indexOf(s[s.length - 1]) >= 0) s = s.slice(0, -1);
    if (!s) return '';
    var unsure = ['not sure', 'unsure', 'maybe', 'possibly', "don't know", 'dont know', 'perhaps', 'depends', 'partly', 'potentially', 'unknown', 'not yet known'];
    for (var i = 0; i < unsure.length; i++) if (startsWith(s, unsure[i])) return 'unsure';
    if (s === 'y' || startsWith(s, 'yes') || s === 'true' || s === '1') return 'yes';
    if (s === 'n' || startsWith(s, 'no') || s === 'false' || s === '0' || startsWith(s, 'none')) return 'no';
    return 'unsure';
  }

  var DEPTS = [
    ['Customer service', ['customer service', 'customer services', 'customer care', 'cs', 'complaints', 'contact centre', 'orders desk', 'customer support']],
    ['Shops', ['shop', 'shops', 'retail', 'store', 'stores', 'counter', 'front of house', 'branch', 'branches', 'shop floor']],
    ['Production', ['production', 'bakery', 'bakehouse', 'kitchen', 'night bakery', 'despatch', 'dispatch', 'packing', 'manufacturing', 'warehouse']],
    ['Finance', ['finance', 'accounts', 'accounting', 'payroll', 'purchasing', 'bookkeeping']],
    ['HR', ['hr', 'human resources', 'people', 'people team', 'personnel', 'training', 'recruitment']],
    ['Marketing', ['marketing', 'social media', 'social', 'brand', 'comms', 'communications', 'digital']],
    ['Operations', ['operations', 'ops', 'head office', 'office', 'admin', 'administration', 'logistics']],
    ['IT', ['it', 'tech', 'technology', 'systems', 'data']]
  ];
  function titleCase(s) {
    var w = squash(s).split(' '), out = [];
    for (var i = 0; i < w.length; i++) {
      var x = w[i];
      if (!x) continue;
      var c = x.charCodeAt(0);
      out.push((c >= 97 && c <= 122 ? String.fromCharCode(c - 32) : x[0]) + x.slice(1));
    }
    return out.join(' ');
  }
  function normaliseDept(raw) {
    // The team name as it was typed, tidied: spaces squashed, and a capital first letter when it was typed all in lower case.
    var t = squash(raw);
    if (!t) return '';
    var c = t.charCodeAt(0);
    if (lowerAscii(t) === t && c >= 97 && c <= 122) t = String.fromCharCode(c - 32) + t.slice(1);
    return t;
  }
  function teamGroup(dept) {
    // The kind of team a name belongs to ("Bookkeeping" is a finance team), used only for default rates, team sizes and
    // counting teams; the name people typed is what is shown and saved.
    var t = squash(dept || '');
    if (!t) return '';
    var wl = ' ' + words(t).join(' ') + ' ';
    for (var i = 0; i < DEPTS.length; i++) {
      for (var k = 0; k < DEPTS[i][1].length; k++) if (has(wl, ' ' + DEPTS[i][1][k] + ' ')) return DEPTS[i][0];
    }
    return '';
  }
  function sameTeam(a, b) {
    if (!a || !b) return false;
    return (teamGroup(a) || lowerAscii(squash(a))) === (teamGroup(b) || lowerAscii(squash(b)));
  }
  function splitMulti(raw, options) {
    var s = squash(raw);
    if (!s) return [];
    var parts;
    if (/[;|\n]/.test(raw)) {
      parts = raw.split(/[;|\n]/);
    } else {
      // A comma-joined list counts only when every piece is a known option.
      parts = [s];
      var low = lowerAscii(s), pieces = [], pos = 0, ok = true;
      while (pos < low.length && ok) {
        ok = false;
        for (var i = 0; i < options.length; i++) {
          var o = lowerAscii(options[i]);
          if (low.slice(pos, pos + o.length) === o && (pos + o.length === low.length || low.slice(pos + o.length, pos + o.length + 2) === ', ')) {
            pieces.push(options[i]); pos += o.length + 2; ok = true; break;
          }
        }
      }
      if (ok && pieces.length > 1) parts = pieces;
    }
    var out = [];
    for (var j = 0; j < parts.length; j++) {
      var p = squash(parts[j]);
      if (!p) continue;
      var lp = lowerAscii(p);
      for (var q = 0; q < options.length; q++) if (lowerAscii(options[q]) === lp) { p = options[q]; break; }
      if (out.indexOf(p) < 0) out.push(p);
    }
    return out;
  }
  function whereCategory(raw) {
    var l = lowerAscii(squash(raw));
    if (!l) return '';
    var any = function (list) { for (var i = 0; i < list.length; i++) if (has(l, list[i])) return true; return false; };
    if (any(['not sure', "don't know", 'dont know', 'unknown', 'no idea'])) return 'unknown';
    if (any(['paper', 'notebook', 'whiteboard', 'heads', "'s head", 'in my head', 'in their head', 'memory', 'handwritten', 'clipboard', 'printed', 'in people'])) return 'paper';
    if (any(['one system', 'one place', 'single system', 'in one'])) return 'one';
    if (any(['spreadsheet', 'several', 'email', 'different', 'spread', 'excel', 'shared drive', 'various', 'multiple'])) return 'several';
    if (any(['system', 'till', 'database', 'software', 'app', 'platform', 'crm'])) return 'one';
    return 'unknown';
  }

  function newIdea() {
    return {
      id: '', n: 0, title: '', dept: '', process: '', submitted: '', raisedBy: [], email: '', site: '', help: [],
      volume: null, minutes: null, share: null, errRate: null, errCost: null, revenue: null,
      dataOwner: '', dataWhere: '', dataWhereText: '', systems: [], customer: '', personal: '', people: '',
      owner: '', notes: '', source: '', mergedFrom: [], status: 'idea', set: {}
    };
  }
  function titleFrom(process) {
    var w = squash(process).split(' ');
    var t = w.slice(0, 7).join(' ');
    while (t && ',.;:'.indexOf(t[t.length - 1]) >= 0) t = t.slice(0, -1);
    return t + (w.length > 7 ? '...' : '');
  }
  var RX_OWNER_YES = /^(?:y|yes|yep|yeah|sure|me|happy to(?: help)?|i would|i will|i can|willing)(?:[ ,-]+(?:me|happy to help|i would|i will|i can|definitely|please|of course))*$/;
  var RX_OWNER_NO = /^(?:n|no|nope|no thanks|not me|not really|none|-)$/;
  function ownerFrom(raw, name) {
    // "Yes", "Me" or "Happy to" in the pilot question means the person who sent the idea in; "No" means nobody yet.
    var t = squash(raw), s = lowerAscii(t);
    while (s && '.!'.indexOf(s[s.length - 1]) >= 0) s = s.slice(0, -1);
    if (RX_OWNER_YES.test(s)) return name;
    if (RX_OWNER_NO.test(s)) return '';
    return t;
  }
  function normaliseRow(cells, order) {
    // cells: {fieldKey: raw text}. Returns {idea, notes: [{field, text, level}]}.
    var idea = newIdea(), notes = [];
    var get = function (k) { return cells[k] === undefined ? '' : cells[k]; };
    var note = function (k, text, level) { notes.push({ field: k, text: text, level: level || 'error' }); };
    var w = parseWhen(get('submitted'), order);
    if (w) idea.submitted = iso(w.day);
    else if (squash(get('submitted'))) note('submitted', '"' + squash(get('submitted')) + '" is not a date, so the submission date is blank');
    var name = squash(get('name'));
    if (name) idea.raisedBy = [name];
    idea.email = squash(get('email'));
    idea.dept = normaliseDept(get('dept'));
    idea.site = squash(get('site'));
    idea.title = squash(get('title'));
    idea.process = squash(get('process'));
    if (!idea.title && idea.process) { idea.title = titleFrom(idea.process); note('title', 'no short name, so one was made from the description', 'note'); }
    idea.help = splitMulti(get('help'), HELP_OPTIONS);
    var nums = [['volume', readVolume(get('volume'))], ['minutes', readMinutes(get('minutes'))], ['share', readShare(get('share'))],
      ['errRate', readRate(get('errRate'))], ['errCost', readMoney(get('errCost'), false, 10000000)], ['revenue', readMoney(get('revenue'), true, 1000000000)]];
    for (var i = 0; i < nums.length; i++) {
      var k = nums[i][0], r = nums[i][1], raw = squash(get(k));
      idea[k] = r.v;
      if (r.err) note(k, '"' + raw + '" could not be read (' + r.err + '), so this is blank');
      else if (r.note) note(k, '"' + raw + '": ' + r.note, 'note');
      if (r.capped) note(k, '"' + raw + '" is beyond the largest figure this tool handles, so it was capped', 'note');
    }
    idea.dataOwner = squash(get('dataOwner'));
    idea.dataWhereText = squash(get('dataWhere'));
    idea.dataWhere = whereCategory(get('dataWhere'));
    var sys = splitMulti(get('systems'), SYSTEM_OPTIONS), clean = [];
    for (var j = 0; j < sys.length; j++) {
      var ls = lowerAscii(sys[j]);
      if (ls === 'none' || ls === 'no' || ls === 'n/a' || ls === 'nothing') continue;
      clean.push(sys[j]);
    }
    idea.systems = clean;
    idea.customer = yesNo(get('customer'));
    idea.personal = yesNo(get('personal'));
    idea.people = yesNo(get('people'));
    idea.owner = ownerFrom(get('owner'), name);
    idea.notes = squash(get('notes'));
    return { idea: idea, notes: notes };
  }

  function readIdeas(text, fileName, override) {
    // Reads one forms export (or pasted table). override: optional list of field keys by column ('' to ignore).
    var t = readTable(text);
    var res = { name: fileName || 'pasted table', error: t.error, headers: t.headers, mapping: [], rows: t.rows.length, blank: t.blank, ideas: [], messages: [], extras: [] };
    if (t.error) return res;
    if (t.unclosed) res.messages.push({ row: t.unclosed, field: '', level: 'error', text: unclosedText(t.unclosed) });
    var mapping = mapColumns(t.headers, t.rows);
    if (override) {
      for (var c = 0; c < mapping.length; c++) {
        if (override[c] !== undefined && override[c] !== null) { mapping[c].field = override[c]; mapping[c].score = override[c] ? 9 : 0; }
      }
      var seen = {};
      for (c = 0; c < mapping.length; c++) {
        var fk = mapping[c].field;
        if (!fk) continue;
        if (seen[fk]) { res.messages.push({ row: 0, field: fk, level: 'error', text: 'Two columns were set to ' + fieldLabel(fk) + '; only the first is used.' }); mapping[c].field = ''; }
        seen[fk] = true;
      }
    }
    res.mapping = mapping;
    var mapped = {};
    for (c = 0; c < mapping.length; c++) if (mapping[c].field) mapped[mapping[c].field] = c;
    for (c = 0; c < mapping.length; c++) if (!mapping[c].field && mapping[c].header) res.extras.push(mapping[c].header);
    if (mapped.title === undefined && mapped.process === undefined) {
      res.error = 'Could not tell which column holds the ideas themselves. Choose the idea column by hand.';
      return res;
    }
    var dOrder = dateOrder(t.rows, mapped.submitted);
    if (dOrder === 'mdy') res.messages.push({ row: 0, field: 'submitted', level: 'note', text: MDY_NOTE });
    for (var r = 0; r < t.rows.length; r++) {
      var rec = t.rows[r], cells = {};
      for (var key in mapped) if (Object.prototype.hasOwnProperty.call(mapped, key)) cells[key] = rec.cells[mapped[key]] === undefined ? '' : rec.cells[mapped[key]];
      if (rec.cells.length > t.headers.length) {
        res.messages.push({ row: rec.rec, field: '', level: 'note', text: 'Row ' + rec.rec + ' has ' + (rec.cells.length - t.headers.length) + ' more cells than the header; the extra cells were ignored.' });
      }
      var out = normaliseRow(cells, dOrder);
      if (!out.idea.title && !out.idea.process) {
        res.messages.push({ row: rec.rec, field: '', level: 'error', text: 'Row ' + rec.rec + ' has no idea in it (no name or description), so it was skipped.' });
        continue;
      }
      out.idea.source = res.name + ' row ' + rec.rec;
      var extra = [];
      for (c = 0; c < mapping.length; c++) {
        if (mapping[c].field || !mapping[c].header) continue;
        var v = squash(rec.cells[c] || '');
        if (v) extra.push(shortHeader(mapping[c].header) + ': ' + v);
      }
      if (out.idea.site) extra.unshift('Site: ' + out.idea.site);
      if (extra.length) out.idea.notes = out.idea.notes ? out.idea.notes + ' | ' + extra.join(' | ') : extra.join(' | ');
      for (var i = 0; i < out.notes.length; i++) {
        var nt = out.notes[i], header = mapped[nt.field] !== undefined ? t.headers[mapped[nt.field]] : fieldLabel(nt.field);
        res.messages.push({ row: rec.rec, field: nt.field, level: nt.level, text: 'Row ' + rec.rec + ', "' + shortHeader(header) + '": ' + nt.text + '.' });
      }
      res.ideas.push(out.idea);
    }
    if (res.ideas.length) {
      // Questions that scoring or the governance flags rely on: say plainly when none of the columns answers them.
      for (var wi = 0; wi < WATCH.length; wi++) {
        var wk = WATCH[wi][0];
        if (mapped[wk] === undefined) {
          res.messages.push({ row: 0, field: wk, level: 'error', text: 'No column was matched to "' + fieldLabel(wk) + '", so ' + WATCH[wi][1] +
            '. If your form asked it, choose that column under Which column is which.' });
          continue;
        }
        var allBlank = true;
        for (var q = 0; q < res.ideas.length; q++) { var fv = res.ideas[q][wk]; if (fv !== null && fv !== '') { allBlank = false; break; } }
        if (allBlank) res.messages.push({ row: 0, field: wk, level: 'error', text: 'The "' + shortHeader(t.headers[mapped[wk]]) + '" column is empty in every row, so ' + WATCH[wi][1] + '.' });
      }
      for (c = 0; c < mapping.length; c++) {
        if (mapping[c].field || !looksLikeQuestion(mapping[c].header)) continue;
        res.messages.push({ row: 0, field: '', level: 'note', text: 'The column "' + shortHeader(mapping[c].header) + '" was not matched to any question, so its answers are kept only in each idea\'s notes. If it answers one of the questions, choose it under Which column is which.' });
      }
    }
    if (!res.ideas.length && !res.error) res.error = 'No ideas could be read from this file.';
    return res;
  }
  var WATCH = [['dept', 'every idea has no team and is valued at the default hourly rate'], ['volume', 'no idea can be valued until it has how many times a month'],
    ['minutes', 'no idea can be valued until it has minutes per task'], ['customer', 'no idea is flagged for customers or clients seeing it'],
    ['personal', 'no idea is flagged for using personal data'], ['people', 'no idea is flagged for helping make decisions about people']];
  function looksLikeQuestion(h) {
    var s = squash(h);
    return s !== '' && (s[s.length - 1] === '?' || s.split(' ').length >= 5);
  }
  function shortHeader(h) {
    var w = squash(h).split(' ');
    return w.length > 9 ? w.slice(0, 9).join(' ') + '...' : squash(h);
  }

  // ------------------------------------------------------------------ the project

  var SET_KEYS = ['feasData', 'feasIntegration', 'feasSkills', 'feasChange', 'effort', 'spend', 'runCost', 'scaleCost', 'users', 'pilotUsers', 'prevent',
    'hourly', 'start', 'weeks', 'target', 'minimum', 'adoptionMin', 'measure', 'salesMinimum'];

  function defaultSettings() {
    return {
      org: '',
      weights: { value: 50, ease: 30, speed: 20 },
      easeWeights: { data: 30, integration: 25, skills: 20, change: 25 },
      fullMarks: 2000000,
      hourly: [['Shops', 1420], ['Production', 1560], ['Finance', 2350], ['HR', 2200], ['Marketing', 2100], ['Customer service', 1640], ['Other', 1800]],
      weekCost: 90000,
      spread: 25,
      prevent: [25, 50, 75],
      governanceWeeks: 3,
      riskPenalty: 0,
      valueLine: 1000000,
      effortLine: 6,
      pilotWeeks: 6,
      baselineWeeks: 2,
      extendWeeks: 4,
      cv: 40,
      level: 90,
      paybackLimit: 12,
      adoptionMin: 60,
      errorGuard: 10,
      toolCost: 30000,
      connectCost: 40000,
      userCost: 1200,
      systemRunCost: 2500,
      margin: 50,
      longestWeeks: 12
    };
  }
  function defaultRound() {
    return { name: 'Next round', start: '', capacity: 16, budget: 600000, maxPilots: 3, objective: 'score', includeFlagged: true, pinned: [], excluded: [] };
  }
  function newProject() {
    return { app: APP, version: VERSION, saved: '', settings: defaultSettings(), round: defaultRound(), ideas: [], notDuplicates: [], mergedKeys: [], pilots: [], decisions: [],
      imports: [], snapshot: null };
  }
  function ideaKey(idea) {
    return lowerAscii(squash((idea.raisedBy[0] || '') + '|' + idea.title + '|' + idea.process + '|' + idea.submitted));
  }
  function nextNumber(project) {
    var n = 0;
    for (var i = 0; i < project.ideas.length; i++) if (project.ideas[i].n > n) n = project.ideas[i].n;
    for (var j = 0; j < project.pilots.length; j++) {
      var m = /^I([0-9]+)$/.exec(project.pilots[j].ideaId);
      if (m && parseInt(m[1], 10) > n) n = parseInt(m[1], 10);
    }
    return n + 1;
  }
  var MAX_IDEAS = 5000;
  function addIdeas(project, read, date) {
    // Adds the ideas from readIdeas to the project. Rows already in it (same person, name, description and date) are not added twice,
    // so next quarter's export can be read on top of this one. Returns {added, repeats, messages}.
    var keys = Object.create(null), i, out = { added: [], repeats: 0, capped: 0, messages: [] };
    for (i = 0; i < project.ideas.length; i++) keys[ideaKey(project.ideas[i])] = project.ideas[i].id;
    // Rows merged into another idea are remembered, so reading the same export again does not bring them back.
    var merged = Object.create(null);
    for (i = 0; i < project.mergedKeys.length; i++) if (!keys[project.mergedKeys[i].key]) { keys[project.mergedKeys[i].key] = project.mergedKeys[i].id; merged[project.mergedKeys[i].key] = true; }
    var n = nextNumber(project);
    for (i = 0; i < read.ideas.length; i++) {
      var idea = read.ideas[i], key = ideaKey(idea);
      if (keys[key]) {
        out.repeats++;
        out.messages.push(idea.source + (merged[key] ? ' was merged into ' + keys[key] + ' before' : ' repeats ' + keys[key] + ' word for word') + ', so it was not added again.');
        continue;
      }
      if (project.ideas.length >= MAX_IDEAS) { out.capped++; continue; }
      idea.n = n; idea.id = 'I' + pad(n, 2); n++;
      keys[key] = idea.id;
      project.ideas.push(idea);
      out.added.push(idea.id);
    }
    if (out.capped) out.messages.push('The tray holds up to ' + fmtInt(MAX_IDEAS) + ' ideas, so ' + plural(out.capped, 'more idea') + ' from ' + read.name +
      (out.capped === 1 ? ' was' : ' were') + ' not added. Shortlist the ideas first, or split the file across projects.');
    project.imports.push({ name: read.name, date: date || '', rows: read.rows, added: out.added.length, repeats: out.repeats,
      problems: read.messages.filter(function (m) { return m.level === 'error'; }).length });
    return out;
  }
  function findIdea(project, id) {
    for (var i = 0; i < project.ideas.length; i++) if (project.ideas[i].id === id) return project.ideas[i];
    return null;
  }
  function ideaIndex(project) {
    // ID to idea, keeping the first idea with each ID (as findIdea does), for loops over every idea.
    var out = Object.create(null);
    for (var i = 0; i < project.ideas.length; i++) if (!(project.ideas[i].id in out)) out[project.ideas[i].id] = project.ideas[i];
    return out;
  }
  function findPilot(project, id) {
    for (var i = 0; i < project.pilots.length; i++) if (project.pilots[i].ideaId === id) return project.pilots[i];
    return null;
  }

  // ------------------------------------------------------------------ checks: duplicates and gaps

  var STOP = ['a', 'an', 'the', 'and', 'or', 'of', 'to', 'for', 'in', 'on', 'at', 'by', 'with', 'from', 'into', 'it', 'its', 'is', 'are', 'be', 'was',
    'we', 'our', 'us', 'i', 'my', 'me', 'you', 'your', 'they', 'them', 'their', 'this', 'that', 'these', 'those', 'so', 'as', 'do', 'does', 'did',
    'can', 'could', 'would', 'should', 'will', 'may', 'might', 'have', 'has', 'had', 'get', 'gets', 'got', 'make', 'makes', 'use', 'using', 'used',
    'ai', 'help', 'helps', 'tool', 'automatically', 'auto', 'each', 'every', 'all', 'any', 'some', 'more', 'less', 'much', 'many', 'time', 'times',
    'then', 'than', 'when', 'what', 'which', 'who', 'how', 'out', 'up', 'not', 'no', 'just', 'also', 'one', 'by', 'via', 'per', 'day', 'week', 'month',
    'today', 'currently', 'now', 'way', 'lot', 'lots', 'need', 'needs', 'someone', 'staff', 'team', 'there', 'about', 'if', 'but', 'over', 'way'];
  var CONSONANTS = 'bcdfghjklmnpqrstvwxyz';
  function stem(w) {
    // A light stemmer: "code", "codes", "coded" and "coding" all become "cod"; "plan" and "planning" both "plan".
    var s = w;
    if (s.length > 5 && s.slice(-3) === 'ing') s = s.slice(0, -3);
    else if (s.length > 4 && s.slice(-2) === 'ed' && s.slice(-3) !== 'eed') s = s.slice(0, -2);
    else if (s.length > 4 && s.slice(-3) === 'ies') return s.slice(0, -3) + 'y';
    else if (s.length > 3 && s.slice(-1) === 's' && s.slice(-2) !== 'ss' && s.slice(-2) !== 'us' && s.slice(-2) !== 'is') s = s.slice(0, -1);
    if (s.length > 3 && s[s.length - 1] === 'e') s = s.slice(0, -1);
    if (s.length > 3 && s[s.length - 1] === s[s.length - 2] && CONSONANTS.indexOf(s[s.length - 1]) >= 0) s = s.slice(0, -1);
    return s;
  }
  function keyWords(text) {
    var ws = words(text), out = [];
    for (var i = 0; i < ws.length; i++) {
      if (STOP.indexOf(ws[i]) >= 0 || ws[i].length < 2) continue;
      var s = stem(ws[i]);
      if (STOP.indexOf(s) >= 0) continue;
      if (out.indexOf(s) < 0) out.push(s);
    }
    return out;
  }
  function overlap(a, b) {
    var shared = [];
    for (var i = 0; i < a.length; i++) if (b.indexOf(a[i]) >= 0) shared.push(a[i]);
    return { shared: shared, union: a.length + b.length - shared.length };
  }
  function pairKey(a, b) { return a < b ? a + '|' + b : b + '|' + a; }
  function findDuplicates(project) {
    // Near-duplicates: ideas sharing most of their key words, or a good share of them within the same team.
    var ideas = project.ideas.filter(function (x) { return x.status !== 'merged'; });
    var kw = [], tw = [], index = Object.create(null), groups = Object.create(null), i, j, k;
    for (i = 0; i < ideas.length; i++) {
      kw.push(keyWords(ideas[i].title + ' ' + ideas[i].process));
      tw.push(keyWords(ideas[i].title));
      var gk = kw[i].join(' ');
      if (gk) { if (!groups[gk]) groups[gk] = []; groups[gk].push(i); }
      for (k = 0; k < kw[i].length; k++) {
        if (!index[kw[i][k]]) index[kw[i][k]] = [];
        index[kw[i][k]].push(i);
      }
    }
    var limit = Math.max(200, idiv(ideas.length, 10));
    var not = {}, out = [];
    for (i = 0; i < project.notDuplicates.length; i++) not[project.notDuplicates[i]] = true;
    for (i = 0; i < ideas.length; i++) {
      var cand = Object.create(null);
      for (k = 0; k < kw[i].length; k++) {
        var list = index[kw[i][k]];
        if (list.length > limit) continue;
        for (var q = 0; q < list.length; q++) if (list[q] > i) cand[list[q]] = true;
      }
      var group = groups[kw[i].join(' ')];
      if (group && group[0] === i) for (k = 1; k < group.length; k++) cand[group[k]] = true;
      var cs = [];
      for (var key in cand) if (Object.prototype.hasOwnProperty.call(cand, key)) cs.push(parseInt(key, 10));
      cs.sort(function (a, b) { return a - b; });
      for (var c = 0; c < cs.length; c++) {
        j = cs[c];
        var a = ideas[i], b = ideas[j];
        if (not[pairKey(a.id, b.id)]) continue;
        var all = overlap(kw[i], kw[j]), tt = overlap(tw[i], tw[j]);
        var same = sameTeam(a.dept, b.dept);
        // Overlap: shared key words as a share of the shorter description's key words.
        var sh = all.shared.length, short = Math.min(kw[i].length, kw[j].length);
        var sim = short ? idiv(100 * sh, short) : 0;
        var tsim = tt.union ? idiv(100 * tt.shared.length, tt.union) : 0;
        var hit = (sh >= 3 && ((same && 100 * sh >= 40 * short) || 100 * sh >= 60 * short)) ||
          (tt.shared.length >= 2 && 100 * tt.shared.length >= 60 * tt.union);
        if (!hit) continue;
        var why = 'Shares ' + sh + ' of the ' + short + ' key words in the shorter description (' + all.shared.slice(0, 6).join(', ') + ')' + (same ? '; both from ' + a.dept : '');
        out.push({ a: a.id, b: b.id, similarity: sim, titleSimilarity: tsim, sameTeam: same, why: why });
        if (out.length >= 500) return out;
      }
    }
    return out;
  }
  function mergeTri(a, b) {
    if (!a) return b ? b.slice() : null;
    if (!b) return a.slice();
    var lo = Math.min(a[0] === null ? a[1] : a[0], b[0] === null ? b[1] : b[0]);
    var hi = Math.max(a[2] === null ? a[1] : a[2], b[2] === null ? b[1] : b[2]);
    if (lo === a[1] && hi === a[1]) return a.slice();
    return [lo, a[1], hi];
  }
  function mergeIdeas(project, keepId, dropId) {
    // Keeps the first idea's wording and numbers, fills its gaps from the second, widens low-high ranges to cover both,
    // and records who raised it. Returns a sentence saying what happened.
    var keep = findIdea(project, keepId), drop = findIdea(project, dropId);
    if (!keep || !drop || keep === drop) return '';
    var i, filled = [], keepKey = ideaKey(keep), dropKey = ideaKey(drop), mk = project.mergedKeys;
    for (i = 0; i < drop.raisedBy.length; i++) if (keep.raisedBy.indexOf(drop.raisedBy[i]) < 0) keep.raisedBy.push(drop.raisedBy[i]);
    var texts = ['dept', 'process', 'submitted', 'email', 'site', 'dataOwner', 'dataWhereText', 'dataWhere', 'customer', 'personal', 'people', 'owner'];
    for (i = 0; i < texts.length; i++) if (!keep[texts[i]] && drop[texts[i]]) { keep[texts[i]] = drop[texts[i]]; filled.push(texts[i]); }
    if (drop.notes) keep.notes = keep.notes ? keep.notes + ' | ' + drop.notes : drop.notes;
    var risk = ['customer', 'personal', 'people'];
    for (i = 0; i < risk.length; i++) {
      var k = risk[i];
      if (drop[k] === 'yes' || (drop[k] === 'unsure' && keep[k] === 'no')) keep[k] = drop[k];
    }
    var lists = ['help', 'systems'];
    for (i = 0; i < lists.length; i++) {
      for (var j = 0; j < drop[lists[i]].length; j++) if (keep[lists[i]].indexOf(drop[lists[i]][j]) < 0) keep[lists[i]].push(drop[lists[i]][j]);
    }
    var nums = ['volume', 'minutes', 'share', 'errRate', 'errCost', 'revenue'];
    for (i = 0; i < nums.length; i++) {
      if (!keep[nums[i]] && drop[nums[i]]) filled.push(nums[i]);
      keep[nums[i]] = mergeTri(keep[nums[i]], drop[nums[i]]);
    }
    keep.mergedFrom.push(drop.id + ' ' + drop.title);
    for (i = 0; i < drop.mergedFrom.length; i++) keep.mergedFrom.push(drop.mergedFrom[i]);
    // Remember both rows as they were read, so next quarter's export does not add them back.
    for (i = 0; i < mk.length; i++) if (mk[i].id === drop.id) mk[i].id = keep.id;
    var known = function (k) { return mk.some(function (x) { return x.key === k; }); };
    if (ideaKey(keep) !== keepKey && !known(keepKey)) mk.push({ key: keepKey, id: keep.id });
    if (!known(dropKey)) mk.push({ key: dropKey, id: keep.id });
    project.ideas = project.ideas.filter(function (x) { return x.id !== drop.id; });
    var r = project.round;
    r.pinned = r.pinned.filter(function (x) { return x !== drop.id; });
    r.excluded = r.excluded.filter(function (x) { return x !== drop.id; });
    var labels = filled.map(fieldLabel);
    return 'Merged ' + drop.id + ' into ' + keep.id + ' (now raised by ' + plural(keep.raisedBy.length, 'person', 'people') + ')' +
      (labels.length ? '; filled in ' + listText(labels) + ' from ' + drop.id : '') + '.';
  }
  var NEEDED = [['volume', 'how many times a month'], ['minutes', 'minutes per task'], ['dataOwner', 'who owns the data'], ['errRate', 'the current mistake rate']];
  function missingFor(idea) {
    var out = [];
    for (var i = 0; i < NEEDED.length; i++) {
      var v = idea[NEEDED[i][0]];
      if (v === null || v === '' || v === undefined) out.push(NEEDED[i][0]);
    }
    return out;
  }
  function missingText(keys) {
    var t = [];
    for (var i = 0; i < NEEDED.length; i++) if (keys.indexOf(NEEDED[i][0]) >= 0) t.push(NEEDED[i][1]);
    return listText(t);
  }

  // ------------------------------------------------------------------ scoring

  var USERS = [['Shops', 12], ['Production', 8], ['Customer service', 6]];
  function rateFor(settings, dept) {
    // {pence, source, like}: the team's own rate ('own'), else the rate for its kind of team ('like'), else the default ('default').
    var other = 1800, low = lowerAscii(squash(dept || '')), group = teamGroup(dept), like = null;
    for (var i = 0; i < settings.hourly.length; i++) {
      var name = settings.hourly[i][0];
      if (name === 'Other') { other = settings.hourly[i][1]; continue; }
      if (low && lowerAscii(name) === low) return { pence: settings.hourly[i][1], source: 'own', like: '' };
      if (group && name === group && like === null) like = settings.hourly[i][1];
    }
    if (like !== null) return { pence: like, source: 'like', like: group };
    return { pence: other, source: 'default', like: '' };
  }
  function hourlyFor(settings, dept) { return rateFor(settings, dept).pence; }
  function usersFor(dept) {
    var g = teamGroup(dept);
    for (var i = 0; i < USERS.length; i++) if (USERS[i][0] === g) return USERS[i][1];
    return 4;
  }
  function spreadTri(t, spread, cap) {
    if (!t) return null;
    var mid = t[1];
    var lo = t[0] !== null ? t[0] : roundDiv(mid * (100 - spread), 100);
    var hi = t[2] !== null ? t[2] : roundDiv(mid * (100 + spread), 100);
    if (cap && hi > cap) hi = cap;
    if (lo < 0) lo = 0;
    if (lo > mid) lo = mid;
    if (hi < mid) hi = mid;
    return [lo, mid, hi];
  }
  function skillScore(help) {
    if (!help.length) return 3;
    var best = 5;
    for (var i = 0; i < help.length; i++) {
      var h = lowerAscii(help[i]), s = 3;
      if (has(h, 'draft') || has(h, 'write') || has(h, 'summar')) s = 4;
      else if (has(h, 'forecast') || has(h, 'predict') || has(h, 'pattern') || has(h, 'spot') || has(h, 'image') || has(h, 'photo')) s = 2;
      if (s < best) best = s;
    }
    return best;
  }
  function riskFlags(idea) {
    var out = [];
    var add = function (k, yes, text) {
      if (idea[k] === 'yes') out.push({ key: k, text: yes });
      else if (idea[k] === 'unsure') out.push({ key: k, text: text + ' (answered not sure, so counted until checked)' });
    };
    add('personal', 'uses personal data', 'may use personal data');
    add('customer', 'customers would see it', 'customers may see it');
    add('people', 'helps decide things about people', 'may help decide things about people');
    return out;
  }
  function setVal(idea, key, fallback) {
    var v = idea.set[key];
    return v === undefined || v === null ? fallback : v;
  }
  function scoreIdea(idea, settings) {
    var sp = settings.spread;
    var s = { id: idea.id, n: idea.n, title: idea.title, dept: idea.dept, status: idea.status, missing: missingFor(idea), notes: [] };
    var volume = spreadTri(idea.volume, sp, 1000000), minutes = spreadTri(idea.minutes, sp, 100000);
    var share = idea.share ? spreadTri(idea.share, sp, 100) : [10, 30, 60];
    if (!idea.share) s.notes.push('no share of time given, so 10% to 60% (likely 30%) was assumed');
    var errRate = spreadTri(idea.errRate, sp, 1000), errCost = spreadTri(idea.errCost, sp, 0), revenue = spreadTri(idea.revenue, sp, 0);
    var prevent = setVal(idea, 'prevent', settings.prevent);
    var hourly = clamp(setVal(idea, 'hourly', hourlyFor(settings, idea.dept)), 0, 50000);
    var singles = ['volume', 'minutes', 'share', 'errRate', 'errCost', 'revenue'].filter(function (k) { return idea[k] && (idea[k][0] === null || idea[k][2] === null); });
    if (singles.length) s.notes.push('one number was given for ' + listText(singles.map(fieldLabel)) + ', so low and high are ' + sp + '% either side');
    s.drivers = { volume: volume, minutes: minutes, share: share, errRate: errRate, prevent: prevent, errCost: errCost, revenue: revenue, hourly: hourly };
    var time = [0, 0, 0], err = [0, 0, 0], rev = [0, 0, 0], minSaved = [0, 0, 0], errAvoided = [0, 0, 0], k;
    for (k = 0; k < 3; k++) {
      if (volume && minutes) {
        minSaved[k] = roundDiv(volume[k] * minutes[k] * share[k], 1000);
        time[k] = roundDiv(minSaved[k] * hourly, 60);
      }
      if (volume && errRate && errCost) {
        errAvoided[k] = roundDiv(volume[k] * errRate[k] * prevent[k], 10000);
        err[k] = roundDiv(errAvoided[k] * errCost[k], 10);
      }
      if (revenue) rev[k] = roundDiv(revenue[k] * settings.margin, 100);
    }
    s.monthly = { time: time, errors: err, revenue: rev, total: [time[0] + err[0] + rev[0], time[1] + err[1] + rev[1], time[2] + err[2] + rev[2]] };
    s.hoursYear = [roundDiv(minSaved[0], 5), roundDiv(minSaved[1], 5), roundDiv(minSaved[2], 5)];
    s.mistakesYear = [roundDiv(errAvoided[0] * 12, 10), roundDiv(errAvoided[1] * 12, 10), roundDiv(errAvoided[2] * 12, 10)];
    s.annual = [s.monthly.total[0] * 12, s.monthly.total[1] * 12, s.monthly.total[2] * 12];
    s.expected = roundDiv(s.annual[0] + 4 * s.annual[1] + s.annual[2], 6);
    s.complete = !!((volume && minutes) || revenue || (volume && errRate && errCost));
    s.valueScore = settings.fullMarks > 0 ? Math.min(100, roundDiv(100 * s.expected, settings.fullMarks)) : 0;
    // Ease: four sub-scores from 1 to 5, worked out from the answers unless the team set them.
    var d = idea.dataWhere === 'one' ? 5 : idea.dataWhere === 'several' ? 3 : idea.dataWhere === 'paper' ? 1 : 2;
    if (!idea.dataOwner && d > 1) d -= 1;
    var nsys = idea.systems.length, integ = nsys === 0 ? 5 : nsys === 1 ? 4 : nsys === 2 ? 3 : nsys === 3 ? 2 : 1;
    var sk = skillScore(idea.help);
    var grp = teamGroup(idea.dept), ch = 4 - (grp === 'Shops' || grp === 'Production' ? 1 : 0) - (idea.customer === 'yes' || idea.customer === 'unsure' ? 1 : 0);
    s.easeFrom = { data: d, integration: integ, skills: sk, change: ch };
    s.ease = { data: clamp(setVal(idea, 'feasData', d), 1, 5), integration: clamp(setVal(idea, 'feasIntegration', integ), 1, 5),
      skills: clamp(setVal(idea, 'feasSkills', sk), 1, 5), change: clamp(setVal(idea, 'feasChange', ch), 1, 5) };
    var ew = settings.easeWeights, ewSum = ew.data + ew.integration + ew.skills + ew.change;
    s.easeScore = ewSum > 0 ? roundDiv((ew.data * (s.ease.data - 1) + ew.integration * (s.ease.integration - 1) + ew.skills * (s.ease.skills - 1) +
      ew.change * (s.ease.change - 1)) * 25, ewSum) : 0;
    var e = s.ease;
    s.effortFrom = 2 + (5 - e.data) + (5 - e.integration) + (5 - e.skills) + idiv(5 - e.change, 2);
    s.effort = Math.max(1, setVal(idea, 'effort', s.effortFrom));
    s.spend = setVal(idea, 'spend', settings.toolCost + settings.connectCost * nsys);
    s.users = Math.max(1, setVal(idea, 'users', usersFor(idea.dept)));
    s.runCost = setVal(idea, 'runCost', settings.userCost * s.users + settings.systemRunCost * nsys);
    s.flags = riskFlags(idea);
    s.governance = s.flags.length > 0;
    s.setupWeeks = (5 - e.data) + (5 - e.integration);
    s.ttv = s.setupWeeks + settings.pilotWeeks + (s.governance ? settings.governanceWeeks : 0);
    s.speedScore = clamp(100 - (s.ttv - 4) * 5, 0, 100);
    var w = settings.weights, wSum = w.value + w.ease + w.speed;
    var base = wSum > 0 ? roundDiv(w.value * s.valueScore + w.ease * s.easeScore + w.speed * s.speedScore, wSum) : 0;
    s.priority = clamp(base - settings.riskPenalty * s.flags.length, 0, 100);
    var hiV = s.expected >= settings.valueLine, loE = s.effort <= settings.effortLine;
    s.quadrant = hiV ? (loE ? 'Quick win' : 'Big bet') : (loE ? 'Fill-in' : 'Hard going');
    s.mainDriver = s.monthly.time[1] >= s.monthly.errors[1] && s.monthly.time[1] >= s.monthly.revenue[1] ? 'time' : (s.monthly.errors[1] >= s.monthly.revenue[1] ? 'errors' : 'revenue');
    return s;
  }
  function rankCompare(a, b) {
    if (a.complete !== b.complete) return a.complete ? -1 : 1;
    return b.priority - a.priority || b.expected - a.expected || a.effort - b.effort || a.n - b.n;
  }
  var EASE_LABELS = [['data', 'data readiness'], ['integration', 'connecting systems'], ['skills', 'the AI skills needed'], ['change', 'the change for staff']];
  function driverText(s) {
    if (s.mainDriver === 'time') return 'staff time (about ' + fmtInt(s.hoursYear[1]) + ' hours a year)';
    if (s.mainDriver === 'errors') return 'fewer mistakes (about ' + fmtInt(s.mistakesYear[1]) + ' a year)';
    return 'extra sales';
  }
  function reasonFor(s, prev, settings) {
    if (!s.complete) return 'Not ranked with the others yet: it needs ' + missingText(s.missing.filter(function (k) { return k === 'volume' || k === 'minutes'; })) +
      ' before it can be valued. Fill these in and it takes its place.';
    var parts = [];
    parts.push('Expected ' + gbp(s.expected) + ' a year (likely ' + gbp(s.annual[1]) + ', range ' + gbp(s.annual[0]) + ' to ' + gbp(s.annual[2]) + '), mostly from ' + driverText(s));
    var low = null;
    for (var i = 0; i < EASE_LABELS.length; i++) {
      var v = s.ease[EASE_LABELS[i][0]];
      if (v <= 2 && (low === null || v < s.ease[low[0]])) low = EASE_LABELS[i];
    }
    parts.push(low ? 'held back by ' + low[1] + ' (' + s.ease[low[0]] + ' out of 5)' : 'straightforward to set up (ease ' + s.easeScore + ' out of 100)');
    parts.push('first value in about ' + s.ttv + ' weeks');
    var text = parts.join('; ') + '.';
    if (s.governance) text += ' Needs a governance review first: ' + listText(s.flags.map(function (f) { return f.text; })) + '.';
    if (prev && prev.complete) {
      var w = settings.weights;
      var gaps = [['value', w.value * (prev.valueScore - s.valueScore)], ['ease', w.ease * (prev.easeScore - s.easeScore)], ['speed', w.speed * (prev.speedScore - s.speedScore)],
        ['flags', settings.riskPenalty * (s.flags.length - prev.flags.length) * (w.value + w.ease + w.speed)]];
      var top = gaps[0];
      for (var g = 1; g < gaps.length; g++) if (gaps[g][1] > top[1]) top = gaps[g];
      var why;
      if (top[1] <= 0) why = 'level on score; the tie is broken by likely value, then effort';
      else if (top[0] === 'value') why = 'mainly on value (' + gbp(prev.expected) + ' against ' + gbp(s.expected) + ' a year)';
      else if (top[0] === 'ease') why = 'mainly on ease (' + prev.easeScore + ' against ' + s.easeScore + ' out of 100)';
      else if (top[0] === 'speed') why = 'mainly on speed (' + prev.ttv + ' against ' + s.ttv + ' weeks to first value)';
      else why = 'mainly on governance flags';
      text += ' Behind ' + prev.title + ' (' + prev.priority + ') ' + why + '.';
    }
    return text;
  }
  function scoreAll(project) {
    var list = [], i;
    for (i = 0; i < project.ideas.length; i++) list.push(scoreIdea(project.ideas[i], project.settings));
    list.sort(rankCompare);
    for (i = 0; i < list.length; i++) {
      list[i].rank = i + 1;
      list[i].reason = ordinal(i + 1) + ', score ' + list[i].priority + '. ' + reasonFor(list[i], i > 0 ? list[i - 1] : null, project.settings);
    }
    return list;
  }

  // ------------------------------------------------------------------ choosing the pilots

  var SEARCH_LIMIT = 2000000, SEARCH_MAX = 60;
  function searchBest(items, cap, budget, maxN) {
    // Exact branch-and-bound over include/leave-out choices, best objective first. Ties keep the first plan found,
    // which favours higher-ranked ideas. Returns {obj, pick: [indexes], nodes, proven}.
    var n = items.length, prefix = [0], i;
    for (i = 0; i < n; i++) prefix.push(prefix[i] + items[i].obj);
    var best = { obj: -1, pick: [] }, pick = [], nodes = 0, cut = false;
    function dfs(at, obj, weeks, spend) {
      nodes++;
      if (nodes > SEARCH_LIMIT) { cut = true; return; }
      if (obj > best.obj) best = { obj: obj, pick: pick.slice() };
      var slots = maxN - pick.length;
      if (at >= n || slots <= 0) return;
      var bound = prefix[Math.min(n, at + slots)] - prefix[at];
      if (obj + bound <= best.obj) return;
      var it = items[at];
      if (weeks + it.weeks <= cap && spend + it.spend <= budget) {
        pick.push(at);
        dfs(at + 1, obj + it.obj, weeks + it.weeks, spend + it.spend);
        pick.pop();
        if (cut) return;
      }
      dfs(at + 1, obj, weeks, spend);
    }
    dfs(0, 0, 0, 0);
    return { obj: best.obj, pick: best.pick, nodes: nodes, proven: !cut };
  }
  function choosePortfolio(project, scored, explain, cache) {
    // explain === false skips the reasons for the ideas left out (used for what-ifs); everything else is the same.
    // cache (optional) keeps each idea's eligibility between calls that change only the capacity, budget or places.
    var r = project.round, i, j, ideas = null;
    var res = { chosen: [], left: [], weeks: 0, spend: 0, obj: 0, nodes: 0, proven: true, searched: 0, messages: [], objective: r.objective, committed: [], committedWeeks: 0,
      committedSpend: 0 };
    var objOf = function (s) { return r.objective === 'value' ? s.expected : s.priority; };
    var elig = [], forced = [];
    for (i = 0; i < scored.length; i++) {
      var s = scored[i], why = '';
      if (cache && s.id in cache) why = cache[s.id];
      else if (s.status !== 'idea') why = s.status === 'parked' ? 'parked by you' : 'already piloted (' + statusText(s.status) + ')';
      else if (!s.complete) why = 'cannot be valued yet: it needs ' + missingText(s.missing.filter(function (k) { return k === 'volume' || k === 'minutes'; }));
      else if (r.excluded.indexOf(s.id) >= 0) why = 'left out by you';
      else if (s.governance && !r.includeFlagged) why = 'needs a governance review before it can be piloted, and this round leaves those out';
      else {
        if (!ideas) ideas = ideaIndex(project);
        why = notWorth(charterFor(s, ideas[s.id] || null, project), project.settings);
      }
      if (cache) cache[s.id] = why;
      if (why) { res.left.push({ id: s.id, title: s.title, why: why, eligible: false }); continue; }
      var item = { id: s.id, title: s.title, obj: objOf(s), weeks: s.effort, spend: s.spend, rank: s.rank };
      if (r.pinned.indexOf(s.id) >= 0) forced.push(item); else elig.push(item);
    }
    elig.sort(function (a, b) { return b.obj - a.obj || a.weeks - b.weeks || a.rank - b.rank; });
    if (elig.length > SEARCH_MAX) {
      for (i = SEARCH_MAX; i < elig.length; i++) res.left.push({ id: elig[i].id, title: elig[i].title, why: 'outside the ' + SEARCH_MAX + ' best-scoring ideas the search looks at', eligible: false });
      res.messages.push('Only the ' + SEARCH_MAX + ' best-scoring eligible ideas were searched.');
      elig = elig.slice(0, SEARCH_MAX);
    }
    // Pilots already agreed for this round (starting on or after its start; any agreed pilot when the round has no start)
    // use up its people-weeks, budget and places before anything else is chosen.
    var capLeft = r.capacity, budLeft = r.budget, slots = r.maxPilots, fixed = [], rStart = fromIso(r.start);
    for (i = 0; i < project.pilots.length; i++) {
      var pl = project.pilots[i], ps = fromIso(pl.start);
      if (rStart === null ? pl.status !== 'agreed' : (ps === null || ps < rStart)) continue;
      res.committed.push({ id: pl.ideaId, title: pl.title, weeks: pl.effort, spend: pl.spend, status: pl.status });
      res.committedWeeks += pl.effort; res.committedSpend += pl.spend;
      capLeft -= pl.effort; budLeft -= pl.spend; slots--;
    }
    if (capLeft < 0 || budLeft < 0 || slots < 0) {
      res.messages.push('The pilots already agreed for this round use ' + plural(res.committedWeeks, 'people-week') + ', ' + gbp(res.committedSpend) + ' and ' +
        plural(res.committed.length, 'place') + ', more than the round allows, so nothing more can be added.');
      capLeft = Math.max(0, capLeft); budLeft = Math.max(0, budLeft); slots = Math.max(0, slots);
    }
    var after = res.committed.length ? 'the pilots already agreed' : '';
    // Pinned ideas go in next, in rank order, while they fit.
    forced.sort(function (a, b) { return a.rank - b.rank; });
    for (i = 0; i < forced.length; i++) {
      var f = forced[i];
      if (slots > 0 && f.weeks <= capLeft && f.spend <= budLeft) { fixed.push(f); capLeft -= f.weeks; budLeft -= f.spend; slots--; }
      else res.left.push({ id: f.id, title: f.title, why: 'pinned by you, but it does not fit alongside ' + (after ? after + ' and ' : '') + 'the earlier pinned ideas', eligible: false });
    }
    if (fixed.length) after = after ? after + ' and the pinned ideas' : 'the pinned ideas';
    var fixedObj = 0;
    for (i = 0; i < fixed.length; i++) fixedObj += fixed[i].obj;
    var best = searchBest(elig, capLeft, budLeft, slots);
    res.nodes = best.nodes; res.proven = best.proven; res.searched = elig.length;
    var inPlan = {};
    for (i = 0; i < fixed.length; i++) { res.chosen.push(fixed[i]); inPlan[fixed[i].id] = true; }
    for (i = 0; i < best.pick.length; i++) { res.chosen.push(elig[best.pick[i]]); inPlan[elig[best.pick[i]].id] = true; }
    res.chosen.sort(function (a, b) { return a.rank - b.rank; });
    for (i = 0; i < res.chosen.length; i++) { res.weeks += res.chosen[i].weeks; res.spend += res.chosen[i].spend; res.obj += res.chosen[i].obj; }
    if (!best.proven) res.messages.push('The search stopped after ' + fmtInt(SEARCH_LIMIT) + ' steps, so this is the best plan found, not one proven best.');
    var objText = function (v) { return r.objective === 'value' ? gbp(v) + ' a year' : fmtInt(v) + ' points'; };
    for (i = 0; i < elig.length; i++) {
      var it = elig[i];
      if (inPlan[it.id]) continue;
      if (explain === false) { res.left.push({ id: it.id, title: it.title, why: '', eligible: true }); continue; }
      var w;
      if (it.weeks > r.capacity) w = 'needs ' + it.weeks + ' people-weeks, more than the whole round (' + r.capacity + ')';
      else if (it.spend > r.budget) w = 'needs ' + gbp(it.spend) + ', more than the whole budget (' + gbp(r.budget) + ')';
      else if (slots <= 0) w = after ? 'no pilot places left after ' + after : 'the round has no pilot places';
      else if (it.weeks > capLeft || it.spend > budLeft) w = 'does not fit next to ' + after;
      else {
        var rest = elig.filter(function (x) { return x !== it; });
        var alt = searchBest(rest, capLeft - it.weeks, budLeft - it.spend, slots - 1);
        var altObj = alt.obj + it.obj + fixedObj;
        var altIds = {};
        for (j = 0; j < alt.pick.length; j++) altIds[rest[alt.pick[j]].id] = true;
        var dropped = res.chosen.filter(function (c) { return !altIds[c.id] && !fixed.some(function (f) { return f.id === c.id; }); }).map(function (c) { return c.title; });
        if (altObj === res.obj) w = 'a tie: an equally good plan swaps it in for ' + (dropped.length ? listText(dropped) : 'nothing') + '; the higher-ranked plan was kept';
        else w = 'fitting it in means dropping ' + (dropped.length ? listText(dropped) : 'nothing') + ', and the plan would total ' + objText(altObj) + ' instead of ' + objText(res.obj);
      }
      res.left.push({ id: it.id, title: it.title, why: w, eligible: true });
    }
    var order = {};
    for (i = 0; i < scored.length; i++) order[scored[i].id] = scored[i].rank;
    res.left.sort(function (a, b) { return order[a.id] - order[b.id]; });
    return res;
  }
  function weeksToTime(c) {
    // Weeks of tasks needed to time the charter's sample before the pilot (and as many again during it); 0 when unknown.
    return c.measure === 'sales' || !(c.volume > 0) || !(c.samples > 0) ? 0 : ceilDiv(c.samples * 30, c.volume * 7);
  }
  function notWorth(c, settings) {
    // A pilot is only worth running if it can clear its own bar when the estimate is right, and be measured in a sensible time.
    if (c.measure === 'sales') {
      if (c.salesMinimum > c.salesTarget) return 'not worth piloting as estimated: the likely extra sales (' + gbpPence(c.salesTarget) + ' a site a day) are below the ' + gbpPence(c.salesMinimum) + ' it needs to pay back';
      if (c.payback === null) return 'not worth piloting as estimated: running it at scale would cost more than its likely value';
      return '';
    }
    if (c.minimum >= 100) return 'not worth piloting as estimated: even saving all the time would not pay back scaling it up';
    if (c.target < c.minimum) return 'not worth piloting as estimated: the likely saving (' + c.target + '%) is below the ' + c.minimum + '% it needs to pay back';
    if (c.payback === null) return 'not worth piloting as estimated: running it at scale would cost more than its likely value';
    var longest = settings ? settings.longestWeeks : 12, wk = weeksToTime(c);
    if (wk > longest) return 'cannot be measured in a sensible time: at about ' + fmtInt(c.volume) + ' tasks a month it would take ' + plural(wk, 'week') + ' to time the ' +
      fmtInt(c.samples) + ' tasks needed, before the pilot and again during it (this project allows ' + plural(longest, 'week') + '); pilot it on a busier task or judge it another way';
    return '';
  }
  function whatMore(project, scored) {
    // What a little more (or less) capacity would change: each what-if re-runs the exact search on a changed round.
    var r = project.round, cache = Object.create(null), base = choosePortfolio(project, scored, false, cache), byId = Object.create(null), i;
    for (i = 0; i < scored.length; i++) byId[scored[i].id] = scored[i];
    var cases = [['weeks', 4, 'With 4 more people-weeks'], ['budget', 100000, 'With \u00a31,000 more budget'], ['places', 1, 'With one more pilot place'], ['weeks', -4, 'With 4 fewer people-weeks']];
    var out = [], baseIds = base.chosen.map(function (c) { return c.id; });
    for (var k = 0; k < cases.length; k++) {
      var cs = cases[k], saved = { capacity: r.capacity, budget: r.budget, maxPilots: r.maxPilots };
      if (cs[0] === 'weeks') r.capacity = Math.max(0, r.capacity + cs[1]);
      else if (cs[0] === 'budget') r.budget = r.budget + cs[1];
      else r.maxPilots = r.maxPilots + cs[1];
      var alt = choosePortfolio(project, scored, false, cache);
      r.capacity = saved.capacity; r.budget = saved.budget; r.maxPilots = saved.maxPilots;
      if (cs[1] < 0 && saved.capacity === 0) continue;
      var ids = alt.chosen.map(function (c) { return c.id; });
      var added = ids.filter(function (x) { return baseIds.indexOf(x) < 0; }), dropped = baseIds.filter(function (x) { return ids.indexOf(x) < 0; });
      var value = 0;
      for (i = 0; i < added.length; i++) value += byId[added[i]].annual[1];
      for (i = 0; i < dropped.length; i++) value -= byId[dropped[i]].annual[1];
      var text;
      if (!added.length && !dropped.length) text = cs[2] + ': the plan would not change.';
      else {
        var parts = [];
        if (added.length) parts.push('add ' + listText(added.map(function (x) { return byId[x].title; })));
        if (dropped.length) parts.push((cs[1] < 0 ? 'lose ' : 'drop ') + listText(dropped.map(function (x) { return byId[x].title; })));
        text = cs[2] + ': ' + parts.join(' and ') + ' (' + (alt.obj - base.obj >= 0 ? '+' : '') + fmtInt(alt.obj - base.obj) + (r.objective === 'value' ? ' pence' : ' points') +
          ', ' + (value >= 0 ? '+' : '-') + gbp(Math.abs(value)) + ' a year likely).';
      }
      out.push({ kind: cs[0], change: cs[1], added: added, dropped: dropped, objDelta: alt.obj - base.obj, valueDelta: value, text: text });
    }
    return out;
  }
  function charterChecks(c, today, longest) {
    // Plain-English checks on a charter before it is agreed, so the pilot can actually be judged when it ends.
    var out = [], d = charterDates(c);
    if (longest === undefined || longest === null) longest = 12;
    var add = function (level, text) { out.push({ level: level, text: text }); };
    if (!c.owner || c.owner === 'To be agreed') add('fix', 'Name an owner: someone has to keep the log going and bring the evidence to the review.');
    if (c.measure === 'sales') {
      if (c.baselineWeeks < 2) add('fix', 'A sales baseline shorter than two weeks catches too few trading days; make it at least two weeks.');
    } else if (c.volume > 0 && weeksToTime(c) > longest) {
      add('fix', 'At about ' + fmtInt(c.volume) + ' tasks a month it would take ' + plural(weeksToTime(c), 'week') + ' to time the ' + fmtInt(c.samples) +
        ' tasks needed, before the pilot and again during it, longer than the ' + plural(longest, 'week') + ' this project allows. Pilot it on a busier task, judge it another way, or accept a much wider interval.');
    } else if (c.volume > 0) {
      var perWeek = c.volume * 7, inBase = idiv(perWeek * c.baselineWeeks, 30), inPilot = idiv(perWeek * c.weeks, 30);
      if (inBase < c.samples) {
        var weeksNeeded = ceilDiv(c.samples * 30, perWeek);
        add('fix', 'At about ' + fmtInt(c.volume) + ' tasks a month, ' + plural(c.baselineWeeks, 'week') + ' of baseline gives about ' + fmtInt(inBase) + ' tasks to time, fewer than the ' +
          c.samples + ' needed. Make the baseline ' + plural(weeksNeeded, 'week') + ', or accept a wider interval.');
      }
      if (inPilot < c.samples) add('fix', 'At about ' + fmtInt(c.volume) + ' tasks a month, the ' + c.weeks + '-week pilot gives about ' + fmtInt(inPilot) + ' tasks to time, fewer than the ' +
        c.samples + ' needed. Run it for ' + plural(ceilDiv(c.samples * 30, perWeek), 'week') + '.');
    } else add('fix', 'There is no task volume, so the number of timings cannot be checked.');
    if (c.pilotUsers < 3) add('note', 'With ' + plural(c.pilotUsers, 'pilot user') + ', adoption can only be ' + (c.pilotUsers === 1 ? '0% or 100%' : '0%, 50% or 100%') + '; one person\'s holiday decides it.');
    if (d) {
      if (today !== null && today !== undefined && d.baselineStart < today && c.status === 'draft') {
        var next = today + (7 - weekday(today)) % 7 + 7 * c.baselineWeeks;
        add('fix', 'The baseline would have started on ' + dateShort(d.baselineStart) + ', which has passed. Start the pilot on ' + dateText(next) + ' or later.');
      }
      if (weekday(d.start) >= 5) add('note', 'The pilot starts on a ' + (weekday(d.start) === 5 ? 'Saturday' : 'Sunday') + '; a Monday start keeps the weeks clean.');
    }
    if (c.flags.length) add('fix', 'Book the governance review before the baseline starts (' + listText(c.flags) + ').');
    if (c.measure !== 'sales' && c.target - c.minimum < 10 && c.target >= c.minimum) add('note', 'The target is only ' + (c.target - c.minimum) + ' points above the minimum, so even a pilot that goes as hoped may end up being extended.');
    return out;
  }
  function statusText(st) {
    return st === 'pilot' ? 'under glass' : st === 'scaled' ? 'planted out' : st === 'stopped' ? 'composted' : st === 'parked' ? 'parked' : 'idea';
  }

  // ------------------------------------------------------------------ charters

  var POWER = [[80, 902], [90, 1237], [95, 1570]];
  function powerK(level) {
    for (var i = 0; i < POWER.length; i++) if (POWER[i][0] === level) return POWER[i][1];
    return 1237;
  }
  function charterFor(s, idea, project) {
    var st = project.settings, r = project.round;
    var start = fromIso(setVal(idea, 'start', r.start));
    var weeks = Math.max(1, setVal(idea, 'weeks', st.pilotWeeks));
    var c = {
      ideaId: idea.id, title: idea.title, dept: idea.dept, process: idea.process, owner: idea.owner || idea.raisedBy[0] || 'To be agreed',
      status: 'draft', agreedOn: '', start: start === null ? '' : iso(start), weeks: weeks, baselineWeeks: st.baselineWeeks, extensions: 0,
      extendWeeks: st.extendWeeks, review: start === null ? '' : iso(start + 7 * weeks + 7),
      volume: s.drivers.volume ? s.drivers.volume[1] : 0, minutes: s.drivers.minutes ? s.drivers.minutes[1] : 0, hourly: s.drivers.hourly,
      errRate: s.drivers.errRate ? s.drivers.errRate[1] : 0, errCost: s.drivers.errCost ? s.drivers.errCost[1] : 0,
      users: s.users, pilotUsers: 0, target: s.drivers.share[1], minimum: 0, adoptionMin: setVal(idea, 'adoptionMin', st.adoptionMin),
      errorGuard: st.errorGuard, level: st.level, cv: st.cv, measure: setVal(idea, 'measure', s.mainDriver === 'revenue' ? 'sales' : 'time'), salesTarget: 0,
      salesMinimum: 0, margin: st.margin, samples: 0, effort: s.effort, spend: s.spend, pilotCost: 0, scaleCost: 0,
      runCost: s.runCost, annual: s.annual.slice(), monthly: s.monthly.total[1], payback: null, flags: s.flags.map(function (f) { return f.text; }),
      reason: s.reason, warnings: [], evidence: { timelog: null, errorlog: null, usage: null, saleslog: null }
    };
    c.pilotUsers = Math.max(1, setVal(idea, 'pilotUsers', s.users <= 4 ? s.users : ceilDiv(s.users, 3)));
    c.pilotCost = s.effort * st.weekCost + s.spend;
    c.scaleCost = setVal(idea, 'scaleCost', s.spend + st.weekCost);
    // Minimum worthwhile: the time saving at which scaling up pays back its own cost within the payback limit after the
    // running cost (the pilot is spent by then), counting the estimated mistakes avoided and extra sales at their likely values.
    var need = c.runCost + ceilDiv(c.scaleCost, Math.max(1, st.paybackLimit)) - s.monthly.errors[1] - s.monthly.revenue[1];
    var denom = c.volume * c.minutes * c.hourly, m;
    if (need <= 0) { m = 5; c.warnings.push('The estimated mistakes avoided and extra sales pay for it on their own, so the time-saving floor is set at 5%.'); }
    else if (denom <= 0) { m = 100; c.warnings.push('With no task time to save, a time-saving pilot cannot pay back; judge it on mistakes or sales instead.'); }
    else m = clamp(ceilDiv(need * 60000, denom), 5, 100);
    c.minimum = setVal(idea, 'minimum', m);
    c.target = setVal(idea, 'target', c.target);
    if (c.measure === 'sales') {
      // A sales pilot: extra sales a day for each of the sites (or tills, or people) it would cover at full scale.
      var units = Math.max(1, c.users) * 30;
      c.salesTarget = s.drivers.revenue ? roundDiv(s.drivers.revenue[1], units) : 0;
      var needSales = c.runCost + ceilDiv(c.scaleCost, Math.max(1, st.paybackLimit)) - s.monthly.time[1] - s.monthly.errors[1];
      c.salesMinimum = needSales <= 0 ? 0 : (c.margin > 0 ? ceilDiv(needSales * 100, c.margin * units) : 1000000000);
      c.salesMinimum = setVal(idea, 'salesMinimum', c.salesMinimum);
      c.warnings = c.warnings.filter(function (w) { return !/time-saving|task time/.test(w); });
      if (c.salesMinimum > c.salesTarget) c.warnings.push('The likely extra sales (' + gbpPence(c.salesTarget) + ' a site a day) are below the ' + gbpPence(c.salesMinimum) + ' needed to pay back scaling up: think again before starting.');
      c.samples = 14 * c.pilotUsers;
    } else {
      if (c.minimum >= 100) c.warnings.push('Even saving all the time would not pay back within ' + st.paybackLimit + ' months.');
      else if (c.target < c.minimum) c.warnings.push('The likely saving (' + c.target + '%) is below the minimum worthwhile result (' + c.minimum + '%): think again before starting.');
      // Enough timings to show the saving clears the minimum if it is really near the target.
      var gap = Math.max(5, c.target - c.minimum);
      c.samples = Math.max(20, ceilDiv(powerK(c.level) * c.cv * c.cv, 100 * gap * gap));
    }
    var net = c.monthly - c.runCost;
    c.payback = net > 0 ? ceilDiv(10 * (c.pilotCost + c.scaleCost), net) : null;
    if (net <= 0) c.warnings.push('At the likely estimate the running cost is more than the value, so it never pays back.');
    if (start === null) c.warnings.push('No start date yet: set one for the round or for this pilot.');
    return c;
  }
  function charterDates(c) {
    var start = fromIso(c.start);
    if (start === null) return null;
    var end = start + 7 * c.weeks - 1 + 7 * c.extendWeeks * c.extensions;
    return { baselineStart: start - 7 * c.baselineWeeks, baselineEnd: start - 1, start: start, end: end, review: fromIso(c.review) };
  }
  function charterMarkdown(c, org) {
    var o = [], d = charterDates(c);
    o.push('# Pilot charter: ' + c.title);
    o.push('');
    var state = c.status === 'draft' ? 'Draft, not yet agreed' : 'Agreed on ' + (fromIso(c.agreedOn) === null ? c.agreedOn : dateShort(fromIso(c.agreedOn))) +
      (c.status === 'scaled' ? '; scaled' : c.status === 'stopped' ? '; stopped' : '');
    o.push((org ? '**' + org + '** \u00b7 ' : '') + (c.dept || 'No team given') + ' \u00b7 Idea ' + c.ideaId + ' \u00b7 ' + state);
    o.push('');
    o.push('| | |');
    o.push('|---|---|');
    o.push('| Owner | ' + mdCell(c.owner) + ' |');
    if (d) {
      o.push('| Baseline | ' + dateText(d.baselineStart) + ' to ' + dateText(d.baselineEnd) + ' |');
      o.push('| Pilot runs | ' + dateText(d.start) + ' to ' + dateText(d.end) + ' (' + plural(c.weeks + c.extendWeeks * c.extensions, 'week') + (c.extensions ? ', extended ' + plural(c.extensions, 'time') : '') + ') |');
      o.push('| Review date | ' + (d.review === null ? 'to be set' : dateText(d.review)) + ' |');
    } else {
      o.push('| Pilot runs | ' + plural(c.weeks, 'week') + ', start date to be set |');
    }
    o.push('| Pilot users | ' + c.pilotUsers + ' of ' + c.users + ' at full scale |');
    o.push('');
    o.push('## The task today');
    o.push('');
    o.push(c.process || c.title);
    o.push('');
    o.push('## Baseline to measure before starting');
    o.push('');
    if (c.measure === 'sales') {
      var sales = salesCriteria(c);
      for (var si = 0; si < sales.length; si++) o.push(sales[si]);
    } else {
    o.push('- **What:** minutes per task from start to finish, mistakes found per 100 tasks, and weekly active users of the tool once it starts.');
    o.push('- **How:** time each task with the time-log template (date, person, minutes, mistake yes or no) for the ' + plural(c.baselineWeeks, 'week') +
      ' before the start, spread across people, sites and days of the week. Keep logging the same way during the pilot.');
    o.push('- **How many:** at least ' + c.samples + ' timed tasks before and ' + c.samples + ' during the pilot: enough to show the saving clears the ' + c.minimum +
      '% minimum at the ' + c.level + '% level if it is really near the ' + c.target + '% target and task times vary by about ' + c.cv + '%.');
    o.push('- **Estimate to check:** about ' + minutesText(c.minutes) + ' a task, ' + fmtInt(c.volume) + ' tasks a month, ' + perHundred(c.errRate) + ' mistakes per 100.');
    o.push('');
    o.push('## Success criteria, agreed before the start');
    o.push('');
    o.push('- **Target:** ' + c.target + '% less time per task.');
    o.push('- **Minimum worthwhile result:** ' + c.minimum + '% less time per task. Below this, scaling up does not pay back its cost and running costs within the payback limit.');
    o.push('- **Adoption:** at least ' + c.adoptionMin + '% of the ' + c.pilotUsers + ' pilot users active in the last two weeks.');
    o.push('- **Guardrail:** mistakes may not rise by more than ' + perHundred(c.errorGuard) + ' per 100 tasks.');
    o.push('');
    o.push('## Stop, extend or scale');
    o.push('');
    o.push('- **Scale** if the whole ' + c.level + '% interval for the time saving is at or above ' + c.minimum + '%, adoption reaches ' + c.adoptionMin +
      '% and mistakes have not risen by more than the guardrail.');
    o.push('- **Stop** if the whole interval is below ' + c.minimum + '%, or mistakes are clearly up (the whole interval for the change above the guardrail).');
    o.push('- **Extend** by ' + plural(c.extendWeeks, 'week') + ' otherwise, once only. At the next review, scale if the central estimate clears ' + c.minimum +
      '% with the interval above zero, adoption is met and mistakes are within the guardrail; otherwise stop.');
    o.push('- Timings more than four times, or under a quarter of, the median of their period are left out and listed.');
    }
    o.push('');
    o.push('## Cost, value and payback');
    o.push('');
    o.push('| | |');
    o.push('|---|---|');
    o.push('| Pilot cost | ' + gbp(c.pilotCost) + ' (' + plural(c.effort, 'people-week') + ' plus ' + gbp(c.spend) + ' spend) |');
    o.push('| Cost to scale | ' + gbp(c.scaleCost) + ' |');
    o.push('| Running cost at scale | ' + gbp(c.runCost) + ' a month |');
    o.push('| Likely value at scale | ' + gbp(c.annual[1]) + ' a year (' + gbp(c.annual[0]) + ' to ' + gbp(c.annual[2]) + ') |');
    o.push('| Payback at scale | ' + (c.payback === null ? 'does not pay back at the likely estimate' : monthsText(c.payback) + ', counting the pilot and scale-up') + ' |');
    o.push('');
    o.push('## Governance');
    o.push('');
    if (c.flags.length) o.push('Needs a governance review before the start: ' + listText(c.flags) + '. This is a prompt to check, not legal advice.');
    else o.push('No governance flags were raised in the answers.');
    if (c.warnings.length) {
      o.push('');
      o.push('## Check before agreeing');
      o.push('');
      for (var i = 0; i < c.warnings.length; i++) o.push('- ' + c.warnings[i]);
    }
    o.push('');
    o.push('_Estimates, not promises._');
    return o.join('\n') + '\n';
  }
  function salesCriteria(c) {
    var o = [], pc = function (p) { return gbpPence(p); };
    o.push('- **What:** sales of the lines it affects (or add-on sales) for each pilot site each trading day, and weekly active users of the tool once it starts.');
    o.push('- **How:** record each day\'s sales for the ' + plural(c.baselineWeeks, 'week') + ' before the start and during the pilot with the sales-log template. If you can, log the same days for a few sites that are not in the pilot, so a busy or quiet season is not mistaken for the tool.');
    o.push('- **How many:** at least ' + c.samples + ' site-days before and ' + c.samples + ' during (14 trading days in each of the ' + c.pilotUsers + ' pilot sites).');
    o.push('- **Estimate to check:** about ' + pc(c.salesTarget) + ' of extra sales a site a day (' + gbp(c.salesTarget * c.users * 30) + ' a month across ' + c.users + ' sites).');
    o.push('');
    o.push('## Success criteria, agreed before the start');
    o.push('');
    o.push('- **Target:** ' + pc(c.salesTarget) + ' more sales a site a day.');
    o.push('- **Minimum worthwhile result:** ' + pc(c.salesMinimum) + ' more a site a day. Below this, at a ' + c.margin + '% margin, scaling up does not pay back its cost and running costs within the payback limit.');
    o.push('- **Adoption:** at least ' + c.adoptionMin + '% of the ' + c.pilotUsers + ' pilot users active in the last two weeks.');
    o.push('');
    o.push('## Stop, extend or scale');
    o.push('');
    o.push('- **Scale** if the whole ' + c.level + '% interval for the extra sales a site a day is at or above ' + pc(c.salesMinimum) + ' and adoption reaches ' + c.adoptionMin + '%.');
    o.push('- **Stop** if the whole interval is below ' + pc(c.salesMinimum) + '.');
    o.push('- **Extend** by ' + plural(c.extendWeeks, 'week') + ' otherwise, once only. At the next review, scale if the central estimate clears ' + pc(c.salesMinimum) +
      ' with the interval above zero and adoption is met; otherwise stop.');
    o.push('- With sites outside the pilot in the log, the extra sales are the change in the pilot sites less the change in the others over the same weeks. Days with no sales (closed) are left out.');
    return o;
  }
  function mdCell(s) { return String(s).split('|').join('\\|'); }
  function chartersMarkdown(list, org) {
    var parts = [];
    for (var i = 0; i < list.length; i++) parts.push(charterMarkdown(list[i], org));
    return parts.join('\n---\n\n');
  }

  // .ics review dates
  function icsEscape(s) { return String(s).split('\\').join('\\\\').split(';').join('\\;').split(',').join('\\,').split('\n').join('\\n'); }
  function utf8Len(ch) { var c = ch.codePointAt(0); return c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4; }
  function icsFold(line) {
    var out = [], cur = '', len = 0, limit = 75;
    var chars = Array.from(line);
    for (var i = 0; i < chars.length; i++) {
      var b = utf8Len(chars[i]);
      if (len + b > limit) { out.push(cur); cur = ' '; len = 1; limit = 75; }
      cur += chars[i]; len += b;
    }
    out.push(cur);
    return out.join('\r\n');
  }
  function icsFile(charters, stampDay) {
    var L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Proof of value//Pilot reviews//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH'];
    var stamp = iso(stampDay).split('-').join('') + 'T000000Z';
    for (var i = 0; i < charters.length; i++) {
      var c = charters[i], d = charterDates(c);
      if (!d || c.status === 'scaled' || c.status === 'stopped') continue;
      var sales = c.measure === 'sales', bar = sales ? gbpPence(c.salesMinimum) + ' a site a day' : c.minimum + '%';
      var evs = [['baseline', d.baselineStart, 'Baseline starts: ' + c.title, sales ? 'Start logging daily sales in the pilot sites (and a few others) with the sales-log template.' :
        'Start timing ' + c.samples + ' tasks with the time-log template before the pilot begins.'],
        ['start', d.start, 'Pilot starts: ' + c.title, 'Owner: ' + c.owner + '. ' + (sales ? 'Target ' + gbpPence(c.salesTarget) + ' more sales a site a day' : 'Target ' + c.target + '% less time') +
          '; minimum worthwhile ' + bar + '.']];
      if (d.review !== null) evs.push(['review', d.review, 'Review: ' + c.title + ' (scale, extend or stop)', 'Judge the pilot against the rule agreed up front: scale if the whole ' + c.level +
        '% interval is at or above ' + bar + ', stop if it is all below, otherwise extend once.']);
      for (var k = 0; k < evs.length; k++) {
        var e = evs[k];
        if (e[1] < stampDay) {
          // A review that is overdue goes in on the day the file is made; anything else already past is left out.
          if (e[0] !== 'review' || c.status !== 'agreed') continue;
          e = ['review', stampDay, 'Overdue review: ' + c.title + ' (due ' + dateShort(e[1]) + ')', e[3]];
        }
        L.push('BEGIN:VEVENT');
        L.push('UID:' + c.ideaId + '-' + e[0] + '-' + iso(e[1]) + '@proof-of-value');
        L.push('DTSTAMP:' + stamp);
        L.push('DTSTART;VALUE=DATE:' + iso(e[1]).split('-').join(''));
        L.push('DTEND;VALUE=DATE:' + iso(e[1] + 1).split('-').join(''));
        L.push('SUMMARY:' + icsEscape(e[2]));
        L.push('DESCRIPTION:' + icsEscape(e[3]));
        L.push('END:VEVENT');
      }
    }
    L.push('END:VCALENDAR');
    var out = '';
    for (var j = 0; j < L.length; j++) out += icsFold(L[j]) + '\r\n';
    return out;
  }

  // ------------------------------------------------------------------ evidence: time logs, mistakes and usage

  var TL_RULES = [
    ['duration', ['time taken', 'duration', 'minutes', 'mins', 'seconds', 'secs', 'elapsed', 'how long', 'length', 'time spent', 'spent', 'hours', 'hrs',
                  'h:mm', 'mm:ss', 'time on task', 'task time'], []],
    ['date', ['date', 'day', 'when', 'logged'], ['update']],
    ['start', ['started', 'start time', 'start', 'from', 'began', 'clock in'], []],
    ['end', ['finished', 'end time', 'finish', 'end', 'stopped', 'until', 'clock out'], []],
    ['phase', ['phase', 'period', 'stage', 'baseline or pilot', 'before or after', 'condition', 'with ai', 'group', 'trial', 'ai used', 'used ai', 'using ai',
               'used the ai'], []],
    ['errors', ['mistake', 'error', 'correction', 'wrong', 'redo', 'rework', 'needed fixing', 'needed correcting'], []],
    ['person', ['staff', 'user', 'person', 'who', 'name', 'initials', 'logged by', 'colleague'], []],
    ['site', ['shop', 'site', 'branch', 'location', 'store'], []]
  ];
  function mapLog(headers, rules) {
    var used = {}, out = {};
    for (var f = 0; f < rules.length; f++) {
      var bestC = -1, best = 0;
      for (var c = 0; c < headers.length; c++) {
        if (used[c]) continue;
        var s = headerScore(headers[c], rules[f]);
        if (s > best) { best = s; bestC = c; }
      }
      if (bestC >= 0) { out[rules[f][0]] = bestC; used[bestC] = true; }
    }
    return out;
  }
  function durationUnit(header) {
    var h = lowerAscii(header);
    if (has(h, 'h:mm:ss') || has(h, 'hh:mm:ss')) return 'hms';
    if (has(h, 'h:mm') || has(h, 'hh:mm')) return 'hm';
    if (has(h, 'mm:ss') || has(h, 'm:ss')) return 'ms';
    if (has(h, 'second') || has(h, 'secs')) return 'sec';
    if (has(h, 'hour') || has(h, 'hrs')) return 'hour';
    return 'min';
  }
  function readDuration(raw, unit) {
    // Whole seconds, or null.
    var s = lowerAscii(squash(raw));
    if (!s) return null;
    var m = /^([0-9]+):([0-9]{1,2}):([0-9]{1,2})$/.exec(s);
    if (m) return parseInt(m[1], 10) * 3600 + parseInt(m[2], 10) * 60 + parseInt(m[3], 10);
    m = /^([0-9]+):([0-9]{1,2})$/.exec(s);
    if (m) return unit === 'hm' || unit === 'hour' ? parseInt(m[1], 10) * 3600 + parseInt(m[2], 10) * 60 : parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
    m = /^(?:([0-9]+(?:\.[0-9]+)?) ?(?:h|hr|hrs|hour|hours))? ?(?:([0-9]+(?:\.[0-9]+)?) ?(?:m|min|mins|minute|minutes))? ?(?:([0-9]+(?:\.[0-9]+)?) ?(?:s|sec|secs|second|seconds))?$/.exec(s);
    if (m && (m[1] || m[2] || m[3])) {
      return rnd((m[1] ? parseFloat(m[1]) * 3600 : 0) + (m[2] ? parseFloat(m[2]) * 60 : 0) + (m[3] ? parseFloat(m[3]) : 0));
    }
    m = /^([0-9]+(?:\.[0-9]+)?)$/.exec(s.split(',').join('.'));
    if (m) {
      var v = parseFloat(m[1]);
      if (unit === 'sec') return rnd(v);
      if (unit === 'hour') return rnd(v * 3600);
      return rnd(v * 60);
    }
    return null;
  }
  function isAiColumn(header) {
    // A column such as "With AI?" or "AI used" answered yes or no: yes means during the pilot.
    var w = words(header);
    return w.indexOf('ai') >= 0 && (w.indexOf('with') >= 0 || w.indexOf('using') >= 0 || w.indexOf('used') >= 0 || w.indexOf('use') >= 0 || w.indexOf('assisted') >= 0);
  }
  function phaseOf(raw, ai) {
    var s = lowerAscii(squash(raw));
    if (!s) return '';
    if (ai) {
      var t = s;
      while (t && '.!?'.indexOf(t[t.length - 1]) >= 0) t = t.slice(0, -1);
      if (t === 'y' || startsWith(t, 'yes') || t === 'true' || t === '1') return 'after';
      if (t === 'n' || t === 'no' || startsWith(t, 'no ') || t === 'false' || t === '0') return 'before';
    }
    var before = ['before', 'baseline', 'pre', 'without', 'old', 'manual', 'control', 'current', 'no ai', 'by hand', 'usual', 'normal', 'existing', 'as is', 'as-is'];
    var after = ['after', 'pilot', 'during', 'in pilot', 'with', 'post', 'trial', 'new', 'ai', 'test', 'live', 'assisted'];
    for (var i = 0; i < before.length; i++) if (startsWith(s, before[i])) return 'before';
    for (i = 0; i < after.length; i++) if (startsWith(s, after[i])) return 'after';
    return '?';
  }
  function countOf(raw) {
    var s = lowerAscii(squash(raw));
    if (!s) return { v: 0, blank: true };
    if (s === 'y' || startsWith(s, 'yes') || s === 'true' || s === 'x') return { v: 1 };
    if (s === 'n' || startsWith(s, 'no') || s === 'false' || s === 'none' || s === '-') return { v: 0 };
    if (/^[0-9]{1,4}$/.test(s)) return { v: parseInt(s, 10) };
    return { v: null };
  }
  function median2(sorted) {
    // Twice the median, as a whole number.
    var n = sorted.length;
    if (!n) return 0;
    return n % 2 ? 2 * sorted[idiv(n, 2)] : sorted[n / 2 - 1] + sorted[n / 2];
  }
  function readTimeLog(text, charter, fileName) {
    var t = readTable(text), res = { name: fileName || 'time log', error: t.error, rows: t.rows.length, before: [], after: [], errBefore: null, errAfter: null,
      messages: [], excluded: [], hasErrors: false, columns: {}, people: { before: [], after: [] } };
    if (t.error) return res;
    if (t.unclosed) res.messages.push(unclosedText(t.unclosed));
    var cols = mapLog(t.headers, TL_RULES);
    res.columns = {};
    for (var key in cols) if (Object.prototype.hasOwnProperty.call(cols, key)) res.columns[key] = t.headers[cols[key]];
    if (cols.duration === undefined && (cols.start === undefined || cols.end === undefined)) {
      res.error = 'Could not find a duration column (or start and finish times). Name one "Minutes" or "Duration".';
      return res;
    }
    if (cols.phase === undefined && cols.date === undefined) { res.error = 'Could not tell before from during the pilot: add a "Phase" column (before or pilot) or a "Date" column.'; return res; }
    var startDay = fromIso(charter.start), unit = cols.duration !== undefined ? durationUnit(t.headers[cols.duration]) : 'min';
    var dOrder = dateOrder(t.rows, cols.date), aiPhase = cols.phase !== undefined && isAiColumn(t.headers[cols.phase]);
    if (dOrder === 'mdy') res.messages.push(MDY_NOTE);
    if (cols.phase === undefined && startDay === null) { res.error = 'This log has no phase column and the pilot has no start date, so before and after cannot be told apart.'; return res; }
    res.hasErrors = cols.errors !== undefined;
    var eb = { tasks: 0, errors: 0 }, ea = { tasks: 0, errors: 0 }, blankErr = 0, rows = [];
    var cell = function (rec, k) { return cols[k] === undefined ? '' : (rec.cells[cols[k]] === undefined ? '' : rec.cells[cols[k]]); };
    for (var r = 0; r < t.rows.length; r++) {
      var rec = t.rows[r], secs = null, why = '';
      if (cols.duration !== undefined && squash(cell(rec, 'duration'))) {
        secs = readDuration(cell(rec, 'duration'), unit);
        if (secs === null) why = 'the time "' + squash(cell(rec, 'duration')) + '" is not a duration';
      } else if (cols.start !== undefined && cols.end !== undefined) {
        var a = parseClock(cell(rec, 'start')), b = parseClock(cell(rec, 'end'));
        if (a === null || b === null) why = 'the start or finish time could not be read';
        else secs = b >= a ? b - a : b + 86400 - a;
      } else why = 'there is no time in it';
      if (secs !== null && secs <= 0) { why = 'the time is zero'; secs = null; }
      if (secs !== null && secs > 86400) { why = 'the time is longer than a day'; secs = null; }
      var ph = cols.phase !== undefined ? phaseOf(cell(rec, 'phase'), aiPhase) : '';
      if (ph === '?') { if (!why) why = 'the phase "' + squash(cell(rec, 'phase')) + '" is neither before nor during the pilot'; ph = ''; }
      if (!ph && !why) {
        var w = parseWhen(cell(rec, 'date'), dOrder);
        if (!w) why = cols.date === undefined ? 'there is no phase' : 'the date "' + squash(cell(rec, 'date')) + '" could not be read';
        else if (startDay === null) why = 'the pilot has no start date to compare the date with';
        else ph = w.day < startDay ? 'before' : 'after';
      }
      if (why) { res.messages.push('Row ' + rec.rec + ': ' + why + ', so it was left out.'); continue; }
      if (cols.date !== undefined && squash(cell(rec, 'date')) && !parseWhen(cell(rec, 'date'), dOrder)) {
        res.messages.push('Row ' + rec.rec + ': the date "' + squash(cell(rec, 'date')) + '" could not be read; the phase column said ' + (ph === 'before' ? 'before' : 'during') + ' the pilot, so the row still counts.');
      }
      var ec = { v: 0, blank: true };
      if (res.hasErrors) {
        ec = countOf(cell(rec, 'errors'));
        if (ec.v === null) { res.messages.push('Row ' + rec.rec + ': the mistakes entry "' + squash(cell(rec, 'errors')) + '" could not be read, so it counts as none.'); ec = { v: 0 }; }
        if (ec.blank) blankErr++;
      }
      rows.push({ rec: rec.rec, secs: secs, phase: ph, errors: ec.v, person: squash(cell(rec, 'person')) });
    }
    if (blankErr) res.messages.push(plural(blankErr, 'row') + ' had no mistakes entry; ' + (blankErr === 1 ? 'it counts' : 'they count') + ' as no mistake.');
    // Leave out timings far from the median of their period (a timer left running, or a slip of the finger).
    var med = {}, phases = ['before', 'after'], i;
    for (i = 0; i < phases.length; i++) {
      var xs = rows.filter(function (x) { return x.phase === phases[i]; }).map(function (x) { return x.secs; });
      xs.sort(function (p, q) { return p - q; });
      med[phases[i]] = median2(xs);
    }
    for (i = 0; i < rows.length; i++) {
      var row = rows[i], m2 = med[row.phase];
      if (row.secs > 2 * m2) { res.excluded.push({ row: row.rec, secs: row.secs, phase: row.phase, why: 'over four times the median' }); continue; }
      if (8 * row.secs < m2) { res.excluded.push({ row: row.rec, secs: row.secs, phase: row.phase, why: 'under a quarter of the median' }); continue; }
      var target = row.phase === 'before' ? res.before : res.after, et = row.phase === 'before' ? eb : ea, pp = res.people[row.phase];
      target.push(row.secs);
      et.tasks++; et.errors += row.errors;
      if (row.person && pp.indexOf(row.person) < 0) pp.push(row.person);
    }
    for (i = 0; i < res.excluded.length; i++) {
      var ex = res.excluded[i];
      res.messages.push('Row ' + ex.row + ': ' + secondsText(ex.secs) + ' is ' + ex.why + ' of its period, so it was left out as an outlier.');
    }
    if (res.hasErrors) { res.errBefore = eb; res.errAfter = ea; }
    return res;
  }
  var EL_RULES = [
    ['checked', ['checked', 'tasks', 'orders', 'labels', 'items', 'count', 'total', 'done', 'processed', 'volume'], ['error', 'mistake']],
    ['errors', ['mistake', 'error', 'correction', 'wrong', 'redo', 'rework', 'complaint'], []],
    ['phase', ['phase', 'period', 'stage', 'baseline or pilot', 'before or after', 'with ai'], []],
    ['date', ['date', 'week', 'day', 'month', 'when'], []]
  ];
  function readErrorLog(text, charter, fileName) {
    var t = readTable(text), res = { name: fileName || 'mistakes log', error: t.error, rows: t.rows.length, before: null, after: null, messages: [] };
    if (t.error) return res;
    if (t.unclosed) res.messages.push(unclosedText(t.unclosed));
    var cols = mapLog(t.headers, EL_RULES), aiPhase = cols.phase !== undefined && isAiColumn(t.headers[cols.phase]);
    var dOrder = dateOrder(t.rows, cols.date);
    if (dOrder === 'mdy') res.messages.push(MDY_NOTE);
    if (cols.checked === undefined || cols.errors === undefined) { res.error = 'A mistakes log needs a count of tasks checked and a count of mistakes.'; return res; }
    var startDay = fromIso(charter.start), b = { tasks: 0, errors: 0 }, a = { tasks: 0, errors: 0 };
    for (var r = 0; r < t.rows.length; r++) {
      var rec = t.rows[r], get = function (k) { return cols[k] === undefined ? '' : (rec.cells[cols[k]] || ''); };
      var n = /^[0-9]{1,7}$/.test(squash(get('checked'))) ? parseInt(squash(get('checked')), 10) : null;
      var e = /^[0-9]{1,7}$/.test(squash(get('errors'))) ? parseInt(squash(get('errors')), 10) : null;
      if (n === null || e === null || e > n) { res.messages.push('Row ' + rec.rec + ': the counts could not be read (or there are more mistakes than tasks), so it was left out.'); continue; }
      var ph = cols.phase !== undefined ? phaseOf(get('phase'), aiPhase) : '';
      if (!ph || ph === '?') {
        var w = parseWhen(get('date'), dOrder);
        if (w && startDay !== null) ph = w.day < startDay ? 'before' : 'after';
        else { res.messages.push('Row ' + rec.rec + ': could not tell whether it is before or during the pilot, so it was left out.'); continue; }
      }
      var x = ph === 'before' ? b : a;
      x.tasks += n; x.errors += e;
    }
    res.before = b; res.after = a;
    return res;
  }
  var US_RULES = [
    ['date', ['timestamp', 'date', 'time', 'last active', 'day', 'when', 'week'], []],
    ['user', ['user', 'email', 'name', 'person', 'member', 'staff', 'who', 'account'], []],
    ['count', ['events', 'actions', 'sessions', 'count', 'uses', 'prompts', 'messages', 'queries', 'requests', 'activity'], []]
  ];
  function readUsage(text, charter, fileName) {
    var t = readTable(text), res = { name: fileName || 'usage export', error: t.error, rows: t.rows.length, users: 0, active: 0, adoption: null, weeks: [], windowEnd: '', messages: [], uses: 0 };
    if (t.error) return res;
    if (t.unclosed) res.messages.push(unclosedText(t.unclosed));
    var cols = mapLog(t.headers, US_RULES);
    var dOrder = dateOrder(t.rows, cols.date);
    if (dOrder === 'mdy') res.messages.push(MDY_NOTE);
    if (cols.date === undefined || cols.user === undefined) { res.error = 'A usage export needs a date column and a user column.'; return res; }
    var d = charterDates(charter), events = [], last = null, users = Object.create(null), i;
    for (var r = 0; r < t.rows.length; r++) {
      var rec = t.rows[r], get = function (k) { return cols[k] === undefined ? '' : (rec.cells[cols[k]] || ''); };
      var w = parseWhen(get('date'), dOrder), u = lowerAscii(squash(get('user')));
      var cnt = cols.count === undefined ? 1 : (/^[0-9]{1,6}$/.test(squash(get('count'))) ? parseInt(squash(get('count')), 10) : null);
      if (!w || !u || cnt === null) { res.messages.push('Row ' + rec.rec + ': the date, user or count could not be read, so it was left out.'); continue; }
      if (cnt === 0) continue;
      events.push({ day: w.day, user: u, count: cnt });
      if (last === null || w.day > last) last = w.day;
      users[u] = true;
    }
    if (!events.length) { res.error = 'No usage rows could be read.'; return res; }
    var end = last;
    if (d && d.end < end) end = d.end;
    res.windowEnd = iso(end);
    var active = Object.create(null), weekMap = Object.create(null), weekKeys = [];
    for (i = 0; i < events.length; i++) {
      var ev = events[i];
      if (ev.day <= end && ev.day > end - 14) active[ev.user] = true;
      if (ev.day > end) continue;
      res.uses += ev.count;
      var wk = ev.day - weekday(ev.day);
      if (!weekMap[wk]) { weekMap[wk] = { users: Object.create(null), uses: 0 }; weekKeys.push(wk); }
      weekMap[wk].users[ev.user] = true;
      weekMap[wk].uses += ev.count;
    }
    weekKeys.sort(function (a, b) { return a - b; });
    for (i = 0; i < weekKeys.length; i++) res.weeks.push({ week: iso(weekKeys[i]), users: Object.keys(weekMap[weekKeys[i]].users).length, uses: weekMap[weekKeys[i]].uses });
    res.users = Object.keys(users).length;
    res.active = Object.keys(active).length;
    res.adoption = idiv(100 * res.active, Math.max(1, charter.pilotUsers));
    return res;
  }

  var SL_RULES = [
    ['amount', ['add-on sales', 'sales', 'takings', 'revenue', 'turnover', 'amount', 'value', 'total', '\u00a3', 'gbp'], ['count', 'qty', 'quantity', 'items', 'transactions', 'number of']],
    ['date', ['date', 'trading day', 'day', 'when'], []],
    ['group', ['group', 'pilot site', 'in the pilot', 'pilot?', 'arm', 'condition', 'control', 'trial'], []],
    ['site', ['shop', 'site', 'branch', 'store', 'till', 'location'], []]
  ];
  function groupOf(raw) {
    var s = lowerAscii(squash(raw));
    if (!s) return '';
    var pilot = ['pilot', 'yes', 'y', 'trial', 'test', 'with', 'ai', 'treatment'], control = ['control', 'no', 'n', 'comparison', 'without', 'not', 'other', 'rest'];
    for (var i = 0; i < pilot.length; i++) if (s === pilot[i] || startsWith(s, pilot[i] + ' ')) return 'pilot';
    for (i = 0; i < control.length; i++) if (s === control[i] || startsWith(s, control[i] + ' ')) return 'control';
    return '?';
  }
  function readSalesLog(text, charter, fileName) {
    var t = readTable(text), res = { name: fileName || 'sales log', error: t.error, rows: t.rows.length, pilotBefore: [], pilotAfter: [], controlBefore: [], controlAfter: [],
      hasControl: false, closed: 0, messages: [], sites: { pilot: [], control: [] } };
    if (t.error) return res;
    if (t.unclosed) res.messages.push(unclosedText(t.unclosed));
    var cols = mapLog(t.headers, SL_RULES);
    var dOrder = dateOrder(t.rows, cols.date);
    if (dOrder === 'mdy') res.messages.push(MDY_NOTE);
    if (cols.amount === undefined || cols.date === undefined) { res.error = 'A sales log needs a date column and a sales column (in pounds).'; return res; }
    var startDay = fromIso(charter.start);
    if (startDay === null) { res.error = 'The pilot has no start date, so before and during cannot be told apart.'; return res; }
    for (var r = 0; r < t.rows.length; r++) {
      var rec = t.rows[r], get = function (k) { return cols[k] === undefined ? '' : (rec.cells[cols[k]] === undefined ? '' : rec.cells[cols[k]]); };
      var w = parseWhen(get('date'), dOrder);
      if (!w) { res.messages.push('Row ' + rec.rec + ': the date "' + squash(get('date')) + '" could not be read, so it was left out.'); continue; }
      var mv = readMoney(get('amount'), false, 1000000000);
      if (mv.v !== null && mv.v[1] === 0) { res.closed++; continue; }
      if (mv.v === null || mv.err || mv.v[0] !== null) { res.messages.push('Row ' + rec.rec + ': the sales figure "' + squash(get('amount')) + '" could not be read, so it was left out.'); continue; }
      var amount = mv.v[1];
      var g = cols.group === undefined ? 'pilot' : groupOf(get('group'));
      if (g === '' || g === '?') { res.messages.push('Row ' + rec.rec + ': "' + squash(get('group')) + '" is neither a pilot site nor a comparison site, so it was left out.'); continue; }
      var after = w.day >= startDay;
      var list = g === 'pilot' ? (after ? res.pilotAfter : res.pilotBefore) : (after ? res.controlAfter : res.controlBefore);
      list.push(amount);
      var site = squash(get('site')), sl = res.sites[g];
      if (site && sl.indexOf(site) < 0) sl.push(site);
    }
    if (res.closed) res.messages.push(plural(res.closed, 'day') + ' with no sales (closed) ' + (res.closed === 1 ? 'was' : 'were') + ' left out.');
    res.hasControl = res.controlBefore.length >= 2 && res.controlAfter.length >= 2;
    if (!res.hasControl && (res.controlBefore.length || res.controlAfter.length)) res.messages.push('Too few days from comparison sites before and during, so they were not used.');
    return res;
  }
  function meanOf(xs) { var s = 0; for (var i = 0; i < xs.length; i++) s += xs[i]; return s / xs.length; }
  function bootstrapGain(groups, level, seed) {
    // groups: [pilotAfter, pilotBefore] or [pilotAfter, pilotBefore, controlAfter, controlBefore]; the gain is the change in the
    // pilot sites less the change in the comparison sites, in pence a site a day.
    var stat = function (ms) { return ms.length === 2 ? ms[0] - ms[1] : (ms[0] - ms[1]) - (ms[2] - ms[3]); };
    var total = 0, g, i;
    for (g = 0; g < groups.length; g++) total += groups[g].length;
    var point = stat(groups.map(meanOf));
    var B = clamp(idiv(4000000, total), 200, 2000), rng = mulberry32(seed), stats = [];
    for (var b = 0; b < B; b++) {
      var ms = [];
      for (g = 0; g < groups.length; g++) {
        var xs = groups[g], n = xs.length, sum = 0;
        for (i = 0; i < n; i++) sum += xs[Math.floor(rng() * n / 4294967296)];
        ms.push(sum / n);
      }
      stats.push(stat(ms));
    }
    stats.sort(function (p, q) { return p - q; });
    var lo = idiv((100 - level) * B, 200), hi = B - 1 - lo;
    return { point: rnd(point), lo: rnd(stats[lo]), hi: rnd(stats[hi]), B: B, seed: seed };
  }
  function judgeSales(c, v) {
    var ev = c.evidence || {};
    if (!ev.saleslog) { v.reasons.push('No sales log yet: add the daily sales from before and during the pilot.'); return v; }
    var log = readSalesLog(ev.saleslog.text, c, ev.saleslog.name);
    v.sales = log;
    if (log.error) { v.reasons.push('The sales log could not be used: ' + log.error); return v; }
    if (log.pilotBefore.length < 2 || log.pilotAfter.length < 2) { v.reasons.push('The sales log needs at least two trading days from pilot sites before and two during (it has ' + log.pilotBefore.length + ' and ' + log.pilotAfter.length + ').'); return v; }
    var groups = log.hasControl ? [log.pilotAfter, log.pilotBefore, log.controlAfter, log.controlBefore] : [log.pilotAfter, log.pilotBefore];
    v.time = { nBefore: log.pilotBefore.length, nAfter: log.pilotAfter.length, meanBefore: rnd(meanOf(log.pilotBefore)), meanAfter: rnd(meanOf(log.pilotAfter)),
      controlChange: log.hasControl ? rnd(meanOf(log.controlAfter) - meanOf(log.controlBefore)) : null };
    var s = bootstrapGain(groups, c.level, fnv1a(c.ideaId + '|' + c.start + '|sales'));
    v.saving = s;
    if (ev.usage) {
      var us = readUsage(ev.usage.text, c, ev.usage.name);
      v.usage = us;
      if (us.error) v.cautions.push('The usage export could not be used: ' + us.error);
    }
    var adoption = v.usage && !v.usage.error ? v.usage.adoption : null, adoptOk = adoption === null || adoption >= c.adoptionMin, m = c.salesMinimum;
    if (adoption === null) v.cautions.push('Adoption was not measured: add the tool\'s usage export before scaling.');
    if (!log.hasControl) v.cautions.push('No comparison sites in the log, so a change in the season or the weather counts as the tool\'s doing.');
    if (Math.min(log.pilotBefore.length, log.pilotAfter.length) < c.samples) v.cautions.push('Fewer site-days than the charter asked for (' + log.pilotBefore.length + ' before and ' + log.pilotAfter.length + ' during, against ' + c.samples + ' each), so the interval is wider.');
    var span = 'the ' + c.level + '% interval for extra sales runs from ' + gbpPence(s.lo) + ' to ' + gbpPence(s.hi) + ' a site a day (central ' + gbpPence(s.point) + ')';
    if (s.hi < m) {
      v.verdict = 'stop';
      v.reasons.push('The extra sales are too small to be worth it: ' + span + ', all below the minimum worthwhile ' + gbpPence(m) + '.');
    } else if (s.lo >= m && adoptOk) {
      v.verdict = 'scale';
      v.reasons.push('The extra sales clear the bar: ' + span + ', all at or above the minimum worthwhile ' + gbpPence(m) + '.');
      if (adoption !== null) v.reasons.push('Adoption is ' + adoption + '% of the ' + c.pilotUsers + ' pilot users, against ' + c.adoptionMin + '% needed.');
    } else if (v.final) {
      var ok = s.point >= m && s.lo > 0 && adoptOk;
      v.verdict = ok ? 'scale' : 'stop';
      v.reasons.push('This is the review after the one extension, so the rule decides on what there is: ' + span + '.');
      v.reasons.push(ok ? 'The central estimate clears ' + gbpPence(m) + ' and the interval is above zero.' : (s.point < m ? 'The central estimate is below the minimum worthwhile ' + gbpPence(m) + '.' :
        !adoptOk ? 'Adoption is ' + adoption + '%, short of ' + c.adoptionMin + '%.' : 'The interval reaches zero, so extra sales are not shown.'));
    } else {
      v.verdict = 'extend';
      if (s.lo < m) {
        v.reasons.push('Not settled yet: ' + span + ', which straddles the minimum worthwhile ' + gbpPence(m) + '.');
        var gap = Math.abs(s.point - m), nn = Math.min(log.pilotBefore.length, log.pilotAfter.length);
        if (gap > 0) {
          v.more = Math.max(0, ceilDiv(nn * (s.hi - s.lo) * (s.hi - s.lo), 4 * gap * gap) - nn);
          v.reasons.push(v.more > 20 * nn ? 'The central estimate is so close to the minimum that more days are unlikely to settle it soon.' :
            'Roughly ' + fmtInt(v.more) + ' more site-days in each period would narrow the interval enough to decide, if the gain holds.');
        } else v.reasons.push('The central estimate sits exactly on the minimum, so more days may not settle it.');
      } else v.reasons.push('The extra sales clear the bar: ' + span + ', all at or above the minimum worthwhile ' + gbpPence(m) + '; but:');
      if (!adoptOk) v.reasons.push('Adoption is ' + adoption + '% of the ' + c.pilotUsers + ' pilot users, short of the ' + c.adoptionMin + '% agreed.');
      v.reasons.push('Extend by ' + plural(c.extendWeeks, 'week') + ', once, and judge again.');
    }
    v.value = valueAtScale(c, v, adoption);
    return v;
  }

  // Seeded bootstrap, mirrored exactly in Python.
  function fnv1a(s) {
    var h = 0x811c9dc5;
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
    return h >>> 0;
  }
  function mulberry32(seed) {
    var a = seed | 0;
    return function () {
      a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return (t ^ (t >>> 14)) >>> 0;
    };
  }
  function bp(x) { return Math.floor(x * 10000 + 0.5); }
  function bootstrapSaving(before, after, level, seed) {
    var nb = before.length, na = after.length, sb = 0, sa = 0, i;
    for (i = 0; i < nb; i++) sb += before[i];
    for (i = 0; i < na; i++) sa += after[i];
    var point = 1 - (sa / na) / (sb / nb);
    var B = clamp(idiv(4000000, nb + na), 200, 2000), rng = mulberry32(seed), stats = [];
    for (var b = 0; b < B; b++) {
      var xb = 0, xa = 0;
      for (i = 0; i < nb; i++) xb += before[Math.floor(rng() * nb / 4294967296)];
      for (i = 0; i < na; i++) xa += after[Math.floor(rng() * na / 4294967296)];
      stats.push(1 - (xa / na) / (xb / nb));
    }
    stats.sort(function (p, q) { return p - q; });
    var lo = idiv((100 - level) * B, 200), hi = B - 1 - lo;
    return { point: bp(point), lo: bp(stats[lo]), hi: bp(stats[hi]), B: B, seed: seed };
  }
  var Z = [[80, 1.2816], [90, 1.6449], [95, 1.96]];
  function zFor(level) { for (var i = 0; i < Z.length; i++) if (Z[i][0] === level) return Z[i][1]; return 1.6449; }
  function errorChange(eb, ea, level) {
    // Change in mistakes per 1,000 tasks (after minus before) with a normal-approximation interval.
    if (!eb || !ea || eb.tasks < 1 || ea.tasks < 1) return null;
    var pb = eb.errors / eb.tasks, pa = ea.errors / ea.tasks;
    var se = Math.sqrt(pb * (1 - pb) / eb.tasks + pa * (1 - pa) / ea.tasks), z = zFor(level);
    return { before: rnd(pb * 1000), after: rnd(pa * 1000), diff: rnd((pa - pb) * 1000), lo: rnd((pa - pb - z * se) * 1000), hi: rnd((pa - pb + z * se) * 1000),
      tasksBefore: eb.tasks, tasksAfter: ea.tasks, errorsBefore: eb.errors, errorsAfter: ea.errors };
  }
  function judgePilot(c) {
    // The verdict against the rule agreed in the charter. c is a frozen (or draft) charter with its evidence texts.
    var v = { verdict: 'waiting', measure: c.measure, reasons: [], cautions: [], time: null, errors: null, usage: null, log: null, errLog: null, sales: null, saving: null, more: 0,
      value: null, final: c.extensions >= 1 };
    if (c.measure === 'sales') return judgeSales(c, v);
    var ev = c.evidence || {};
    if (!ev.timelog) { v.reasons.push('No time log yet: add the timings from before and during the pilot.'); return v; }
    var log = readTimeLog(ev.timelog.text, c, ev.timelog.name);
    v.log = log;
    if (log.error) { v.reasons.push('The time log could not be used: ' + log.error); return v; }
    if (log.before.length < 2 || log.after.length < 2) { v.reasons.push('The time log needs at least two usable timings before and two during the pilot (it has ' + log.before.length + ' and ' + log.after.length + ').'); return v; }
    var sb = 0, sa = 0, i;
    for (i = 0; i < log.before.length; i++) sb += log.before[i];
    for (i = 0; i < log.after.length; i++) sa += log.after[i];
    var sortedB = log.before.slice().sort(function (p, q) { return p - q; }), sortedA = log.after.slice().sort(function (p, q) { return p - q; });
    v.time = { nBefore: log.before.length, nAfter: log.after.length, meanBefore: rnd(sb / log.before.length), meanAfter: rnd(sa / log.after.length),
      medianBefore: idiv(median2(sortedB), 2), medianAfter: idiv(median2(sortedA), 2) };
    var s = bootstrapSaving(log.before, log.after, c.level, fnv1a(c.ideaId + '|' + c.start));
    v.saving = s;
    // Mistakes: from the time log, or a separate mistakes log when one is given.
    var eb = log.errBefore, ea = log.errAfter;
    if (ev.errorlog) {
      var el = readErrorLog(ev.errorlog.text, c, ev.errorlog.name);
      v.errLog = el;
      if (el.error) v.cautions.push('The mistakes log could not be used: ' + el.error);
      else { eb = el.before; ea = el.after; }
    }
    v.errors = errorChange(eb, ea, c.level);
    if (ev.usage) {
      var us = readUsage(ev.usage.text, c, ev.usage.name);
      v.usage = us;
      if (us.error) v.cautions.push('The usage export could not be used: ' + us.error);
    }
    var adoption = v.usage && !v.usage.error ? v.usage.adoption : null;
    var m = c.minimum * 100, g = c.errorGuard;
    var lowN = Math.min(log.before.length, log.after.length) < c.samples;
    if (lowN) v.cautions.push('Fewer timings than the charter asked for (' + log.before.length + ' before and ' + log.after.length + ' during, against ' + c.samples + ' each), so the interval is wider.');
    var clearlyWorse = v.errors !== null && v.errors.lo > g;
    var notWorse = v.errors === null || v.errors.diff <= g;
    var adoptOk = adoption === null || adoption >= c.adoptionMin;
    var span = 'the ' + c.level + '% interval runs from ' + pctBp(s.lo) + ' to ' + pctBp(s.hi) + ' (central ' + pctBp(s.point) + ')';
    if (v.errors === null) v.cautions.push('No mistake counts, so the guardrail was not checked.');
    if (adoption === null) v.cautions.push('Adoption was not measured: add the tool\'s usage export before scaling.');
    if (clearlyWorse) {
      v.verdict = 'stop';
      v.reasons.push('Mistakes are clearly up: ' + perHundred(v.errors.before) + ' per 100 before against ' + perHundred(v.errors.after) + ' during, more than the guardrail of ' + perHundred(g) + ' per 100 allows.');
    } else if (s.hi < m) {
      v.verdict = 'stop';
      v.reasons.push('The time saving is too small to be worth it: ' + span + ', all below the minimum worthwhile ' + c.minimum + '%.');
    } else if (s.lo >= m && adoptOk && notWorse) {
      v.verdict = 'scale';
      v.reasons.push('The time saving clears the bar: ' + span + ', all at or above the minimum worthwhile ' + c.minimum + '%.');
      if (adoption !== null) v.reasons.push('Adoption is ' + adoption + '% of the ' + c.pilotUsers + ' pilot users, against ' + c.adoptionMin + '% needed.');
      if (v.errors !== null) v.reasons.push('Mistakes went from ' + perHundred(v.errors.before) + ' to ' + perHundred(v.errors.after) + ' per 100 tasks, within the guardrail of ' + perHundred(g) + '.');
    } else if (v.final) {
      var ok = s.point >= m && s.lo > 0 && adoptOk && notWorse;
      v.verdict = ok ? 'scale' : 'stop';
      v.reasons.push('This is the review after the one extension, so the rule decides on what there is: ' + span + '.');
      v.reasons.push(ok ? 'The central estimate clears ' + c.minimum + '% and the interval is above zero.' :
        (s.point < m ? 'The central estimate is below the minimum worthwhile ' + c.minimum + '%.' : !adoptOk ? 'Adoption is ' + adoption + '%, short of ' + c.adoptionMin + '%.' :
          !notWorse ? 'Mistakes are up by more than the guardrail.' : 'The interval reaches zero, so a saving is not shown.'));
    } else {
      v.verdict = 'extend';
      if (s.lo < m) {
        v.reasons.push('Not settled yet: ' + span + ', which straddles the minimum worthwhile ' + c.minimum + '%.');
        var gap = Math.abs(s.point - m), nn = Math.min(log.before.length, log.after.length);
        if (gap > 0) {
          var needed = ceilDiv(nn * (s.hi - s.lo) * (s.hi - s.lo), 4 * gap * gap);
          v.more = Math.max(0, needed - nn);
          v.reasons.push(v.more > 20 * nn ? 'The central estimate is so close to the minimum that more timings are unlikely to settle it soon.' :
            'Roughly ' + fmtInt(v.more) + ' more timings in each period would narrow the interval enough to decide, if the saving holds.');
        } else v.reasons.push('The central estimate sits exactly on the minimum, so more timings may not settle it.');
      } else v.reasons.push('The time saving clears the bar: ' + span + ', all at or above the minimum worthwhile ' + c.minimum + '%; but:');
      if (!adoptOk) v.reasons.push('Adoption is ' + adoption + '% of the ' + c.pilotUsers + ' pilot users, short of the ' + c.adoptionMin + '% agreed.');
      if (!notWorse) v.reasons.push('Mistakes look up: ' + perHundred(v.errors.before) + ' per 100 before against ' + perHundred(v.errors.after) + ' during, more than the guardrail of ' +
        perHundred(g) + ' allows, though not clearly (the change could be anywhere from ' + perHundred(v.errors.lo) + ' to ' + perHundred(v.errors.hi) + ' per 100).');
      v.reasons.push('Extend by ' + plural(c.extendWeeks, 'week') + ', once, and judge again.');
    }
    v.value = valueAtScale(c, v, adoption);
    return v;
  }
  function valueAtScale(c, v, adoption) {
    var meanB = v.time.meanBefore, adopt = adoption === null ? 100 : Math.min(100, adoption);
    var f = c.measure === 'sales' ? function (gain) { return rnd(gain * c.users * 30 * adopt * c.margin / 10000); } :
      function (sbp) { return rnd(meanB * c.volume * sbp * adopt * c.hourly / 3600000000); };
    var errMonthly = 0;
    if (v.errors !== null) errMonthly = rnd((v.errors.before - v.errors.after) * c.volume * adopt * c.errCost / 100000);
    var out = { adoption: adopt, adoptionAssumed: adoption === null, gainPoint: f(v.saving.point), gainLow: f(v.saving.lo), errors: errMonthly, runCost: c.runCost,
      scaleCost: c.scaleCost, pilotCost: c.pilotCost };
    out.netPoint = out.gainPoint + errMonthly - c.runCost;
    out.netLow = out.gainLow + errMonthly - c.runCost;
    out.paybackPoint = out.netPoint > 0 ? ceilDiv(10 * c.scaleCost, out.netPoint) : null;
    out.paybackLow = out.netLow > 0 ? ceilDiv(10 * c.scaleCost, out.netLow) : null;
    out.annualPoint = 12 * out.netPoint;
    out.annualLow = 12 * out.netLow;
    return out;
  }
  var VERDICT_WORDS = { scale: 'Scale', extend: 'Extend', stop: 'Stop', waiting: 'Waiting for evidence' };

  // ------------------------------------------------------------------ pilots and decisions

  function agreePilot(project, analysis, id, date) {
    var idea = findIdea(project, id), s = analysis.byId[id];
    if (!idea || !s || findPilot(project, id)) return '';
    var c = charterFor(s, idea, project);
    if (!c.start) return 'Set a start date before agreeing the charter.';
    c.status = 'agreed';
    c.agreedOn = date;
    project.pilots.push(c);
    idea.status = 'pilot';
    project.round.pinned = project.round.pinned.filter(function (x) { return x !== id; });
    return 'Agreed the charter for ' + idea.title + ' on ' + dateShort(fromIso(date)) + '. Its criteria are now fixed.';
  }
  function decide(project, id, verdict, date, by, note) {
    var p = findPilot(project, id);
    if (!p) return null;
    var j = judgePilot(p);
    var entry = { date: date, ideaId: id, title: p.title, verdict: verdict, ruleSaid: j.verdict, measure: p.measure,
      saving: j.saving ? j.saving.point : null, low: j.saving ? j.saving.lo : null, high: j.saving ? j.saving.hi : null,
      adoption: j.usage && !j.usage.error ? j.usage.adoption : null, errorChange: j.errors ? j.errors.diff : null,
      by: by, reasons: j.reasons.join(' '), note: note };
    project.decisions.push(entry);
    var idea = findIdea(project, id);
    if (verdict === 'scale') { p.status = 'scaled'; if (idea) idea.status = 'scaled'; }
    else if (verdict === 'stop') { p.status = 'stopped'; if (idea) idea.status = 'stopped'; }
    else if (verdict === 'extend') {
      p.extensions += 1;
      var rv = fromIso(p.review);
      if (rv !== null) p.review = iso(rv + 7 * p.extendWeeks);
    }
    return entry;
  }
  // ------------------------------------------------------------------ workshop estimates from several people

  var RT_FIELDS = [['volume', 'Times a month'], ['minutes', 'Minutes each'], ['share', 'Time AI could save %'], ['errRate', 'Mistakes per 100'],
    ['errCost', 'Cost of a mistake GBP'], ['revenue', 'Extra sales GBP a month']];
  var RT_EASE = [['feasData', 'Data readiness (1-5)'], ['feasIntegration', 'Connecting systems (1-5)'], ['feasSkills', 'AI skills needed (1-5)'], ['feasChange', 'Change for staff (1-5)']];
  var RT_RULES = [
    ['title', ['idea', 'title', 'name of the idea'], ['rater']],
    ['rater', ['rater', 'your name', 'estimated by', 'person', 'name', 'who'], ['idea']],
    ['volume', ['times a month', 'per month', 'volume', 'how many times', 'tasks a month'], ['minute', 'mistake', 'sales', '\u00a3', 'gbp']],
    ['minutes', ['minutes each', 'minutes', 'mins', 'how long'], ['save']],
    ['share', ['could save', 'time saved', 'saving', 'share', 'save'], []],
    ['errRate', ['mistakes per', 'mistake rate', 'errors per', 'go wrong'], ['cost']],
    ['errCost', ['cost of a mistake', 'cost per mistake', 'mistake cost', 'put right'], []],
    ['revenue', ['extra sales', 'sales', 'revenue'], []],
    ['feasData', ['data readiness', 'data ready', 'data'], ['owner']],
    ['feasIntegration', ['connecting systems', 'systems', 'integration'], []],
    ['feasSkills', ['skills', 'ai skills', 'how hard'], []],
    ['feasChange', ['change for staff', 'change'], []]
  ];
  function ratingsTemplate(project) {
    var head = ['Idea ID', 'Idea', 'Rater'].concat(RT_FIELDS.map(function (f) { return f[1]; })).concat(RT_EASE.map(function (f) { return f[1]; }));
    var rows = [head];
    for (var i = 0; i < project.ideas.length; i++) {
      var x = project.ideas[i];
      if (x.status !== 'idea') continue;
      var row = [x.id, x.title, ''];
      for (var k = 0; k < RT_FIELDS.length + RT_EASE.length; k++) row.push('');
      rows.push(row);
    }
    return toCsv(rows);
  }
  function matchIdea(project, id, title) {
    if (id) { var byId = findIdea(project, id); if (byId) return byId; }
    var t = lowerAscii(squash(title));
    if (!t) return null;
    for (var i = 0; i < project.ideas.length; i++) if (lowerAscii(project.ideas[i].title) === t) return project.ideas[i];
    var kw = keyWords(title), best = null, bestShare = 0;
    for (i = 0; i < project.ideas.length; i++) {
      var other = keyWords(project.ideas[i].title), o = overlap(kw, other), short = Math.min(kw.length, other.length);
      if (o.shared.length >= 2 && 100 * o.shared.length >= 60 * short && 100 * o.shared.length > bestShare * short) { best = project.ideas[i]; bestShare = idiv(100 * o.shared.length, short); }
    }
    return best;
  }
  function readRatings(text, project, fileName) {
    // One row per person per idea. Returns {name, error, rows, ratings: [{id, rater, values: {field: tri}, ease: {key: n}}], messages}.
    var t = readTable(text), res = { name: fileName || 'estimates', error: t.error, rows: t.rows.length, ratings: [], messages: [] };
    if (t.error) return res;
    if (t.unclosed) res.messages.push(unclosedText(t.unclosed));
    // The ID column is found by its exact header first, because "idea" itself contains the letters "id".
    var ID_HEADS = ['id', 'idea id', 'ref', 'idea ref', 'reference', 'idea number', '#'], idCol = -1, heads = t.headers.slice(), k;
    for (k = 0; k < heads.length; k++) if (ID_HEADS.indexOf(lowerAscii(squash(heads[k]))) >= 0) { idCol = k; heads[k] = ''; break; }
    var cols = mapLog(heads, RT_RULES);
    if (idCol >= 0) cols.id = idCol;
    if (cols.id === undefined && cols.title === undefined) { res.error = 'An estimates sheet needs an idea ID or idea name column.'; return res; }
    var anyField = false;
    for (k = 0; k < RT_FIELDS.length; k++) if (cols[RT_FIELDS[k][0]] !== undefined) anyField = true;
    for (k = 0; k < RT_EASE.length; k++) if (cols[RT_EASE[k][0]] !== undefined) anyField = true;
    if (!anyField) { res.error = 'No estimate columns were found (times a month, minutes each and so on).'; return res; }
    var readers = { volume: readVolume, minutes: readMinutes, share: readShare, errRate: readRate,
      errCost: function (v) { return readMoney(v, false, 10000000); }, revenue: function (v) { return readMoney(v, true, 1000000000); } };
    for (var r = 0; r < t.rows.length; r++) {
      var rec = t.rows[r], get = function (key) { return cols[key] === undefined ? '' : (rec.cells[cols[key]] === undefined ? '' : rec.cells[cols[key]]); };
      var idText = squash(get('id')), idea = matchIdea(project, /^I[0-9]{1,6}$/.test(idText) ? idText : '', get('title'));
      if (!idea) { res.messages.push('Row ' + rec.rec + ': no idea in the project matches "' + (idText || squash(get('title'))) + '", so it was left out.'); continue; }
      var rater = squash(get('rater')) || 'Row ' + rec.rec, values = {}, ease = {}, n = 0;
      for (k = 0; k < RT_FIELDS.length; k++) {
        var f = RT_FIELDS[k][0], raw = squash(get(f));
        if (cols[f] === undefined || !raw) continue;
        var got = readers[f](raw);
        if (got.err || !got.v) { if (got.err) res.messages.push('Row ' + rec.rec + ', ' + RT_FIELDS[k][1] + ': "' + raw + '" could not be read (' + got.err + ').'); continue; }
        values[f] = got.v; n++;
      }
      for (k = 0; k < RT_EASE.length; k++) {
        var e = RT_EASE[k][0], rawE = squash(get(e));
        if (cols[e] === undefined || !rawE) continue;
        if (/^[1-5]$/.test(rawE)) { ease[e] = parseInt(rawE, 10); n++; }
        else res.messages.push('Row ' + rec.rec + ', ' + RT_EASE[k][1] + ': "' + rawE + '" is not a score from 1 to 5.');
      }
      if (!n) continue;
      res.ratings.push({ id: idea.id, rater: rater, values: values, ease: ease });
    }
    return res;
  }
  function medianInt(xs) {
    var s = xs.slice().sort(function (a, b) { return a - b; }), n = s.length;
    return n % 2 ? s[idiv(n, 2)] : roundDiv(s[n / 2 - 1] + s[n / 2], 2);
  }
  function combineRatings(project, ratings) {
    // Lowest low, middle likely and highest high across everyone who estimated; ease scores are the middle score.
    // Returns one summary row per idea with every person's figures and the disagreements worth talking through.
    var byIdea = Object.create(null), order = [], i, k;
    for (i = 0; i < ratings.length; i++) {
      var r = ratings[i];
      if (!byIdea[r.id]) { byIdea[r.id] = []; order.push(r.id); }
      byIdea[r.id].push(r);
    }
    var out = [], ideas = ideaIndex(project);
    for (i = 0; i < order.length; i++) {
      var id = order[i], rs = byIdea[id], idea = ideas[id], row = { id: id, title: idea.title, raters: [], fields: [], flags: [] };
      for (k = 0; k < rs.length; k++) if (row.raters.indexOf(rs[k].rater) < 0) row.raters.push(rs[k].rater);
      for (k = 0; k < RT_FIELDS.length; k++) {
        var f = RT_FIELDS[k][0], got = [];
        for (var j = 0; j < rs.length; j++) if (rs[j].values[f]) got.push({ rater: rs[j].rater, v: rs[j].values[f] });
        if (!got.length) continue;
        var los = got.map(function (g) { return g.v[0] === null ? g.v[1] : g.v[0]; }), mids = got.map(function (g) { return g.v[1]; });
        var his = got.map(function (g) { return g.v[2] === null ? g.v[1] : g.v[2]; });
        var lo = Math.min.apply(null, los), mid = medianInt(mids), hi = Math.max.apply(null, his);
        var combined = got.length === 1 ? got[0].v.slice() : (lo === mid && mid === hi ? [null, mid, null] : [lo, mid, hi]);
        idea[f] = combined;
        var minMid = Math.min.apply(null, mids), maxMid = Math.max.apply(null, mids);
        var wide = got.length >= 2 && (minMid > 0 ? maxMid >= 3 * minMid : maxMid > 0);
        row.fields.push({ field: f, label: RT_FIELDS[k][1], people: got.map(function (g) { return [g.rater, g.v[1]]; }), combined: combined, wide: wide });
        if (wide) row.flags.push(RT_FIELDS[k][1] + ': the likely figures run from ' + fieldText(f, minMid) + ' to ' + fieldText(f, maxMid) + ' (' +
          got.map(function (g) { return g.rater + ' ' + fieldText(f, g.v[1]); }).join(', ') + ')');
      }
      for (k = 0; k < RT_EASE.length; k++) {
        var e = RT_EASE[k][0], scores = [], who = [];
        for (j = 0; j < rs.length; j++) if (rs[j].ease[e] !== undefined) { scores.push(rs[j].ease[e]); who.push([rs[j].rater, rs[j].ease[e]]); }
        if (!scores.length) continue;
        var med = medianInt(scores);
        idea.set[e] = med;
        var spread = Math.max.apply(null, scores) - Math.min.apply(null, scores) >= 3;
        row.fields.push({ field: e, label: RT_EASE[k][1], people: who, combined: [null, med, null], wide: spread });
        if (spread) row.flags.push(RT_EASE[k][1] + ': scores run from ' + Math.min.apply(null, scores) + ' to ' + Math.max.apply(null, scores) + ' (' + who.map(function (w) { return w[0] + ' ' + w[1]; }).join(', ') + ')');
      }
      out.push(row);
    }
    return out;
  }
  function fieldText(f, v) {
    if (f === 'minutes') return tenths(v) + ' min';
    if (f === 'share') return v + '%';
    if (f === 'errRate') return tenths(v) + ' per 100';
    if (f === 'errCost' || f === 'revenue') return gbp(v);
    return fmtInt(v);
  }
  function ratingsCsv(summary) {
    var rows = [['Idea ID', 'Idea', 'Estimate', 'People', 'Each person (likely)', 'Combined low', 'Combined likely', 'Combined high', 'Talk it through']];
    for (var i = 0; i < summary.length; i++) {
      var r = summary[i];
      for (var k = 0; k < r.fields.length; k++) {
        var f = r.fields[k], ease = f.field.slice(0, 4) === 'feas';
        var show = function (v) { return v === null ? '' : ease ? String(v) : fieldText(f.field, v); };
        rows.push([r.id, r.title, f.label, f.people.length, f.people.map(function (p) { return p[0] + ': ' + show(p[1]); }).join('; '),
          show(f.combined[0]), show(f.combined[1]), show(f.combined[2]), f.wide ? 'yes' : '']);
      }
    }
    return toCsv(rows);
  }

  // ------------------------------------------------------------------ next quarter: what changed since the last save

  function takeSnapshot(project, analysis, day) {
    // A checkpoint of the ranking and the plan, kept in the project file so the next reading can say what moved.
    var ranks = [], plan = [], i;
    for (i = 0; i < analysis.scored.length; i++) {
      var s = analysis.scored[i];
      ranks.push({ id: s.id, title: s.title, rank: s.rank, score: s.priority, value: s.expected, status: s.status });
    }
    for (i = 0; i < analysis.portfolio.chosen.length; i++) plan.push(analysis.portfolio.chosen[i].id);
    project.snapshot = { date: iso(day), ideas: project.ideas.length, decisions: project.decisions.length, ranks: ranks, plan: plan };
    return project.snapshot;
  }
  function changesSince(project, analysis) {
    var snap = project.snapshot;
    if (!snap) return null;
    var prev = Object.create(null), i, out = { since: snap.date, newIdeas: [], moved: [], gone: [], planIn: [], planOut: [], decided: [], statusChanged: [] };
    for (i = 0; i < snap.ranks.length; i++) prev[snap.ranks[i].id] = snap.ranks[i];
    var now = Object.create(null), posNow = Object.create(null), posPrev = Object.create(null), k = 0;
    for (i = 0; i < analysis.scored.length; i++) {
      now[analysis.scored[i].id] = true;
      if (prev[analysis.scored[i].id]) { k++; posNow[analysis.scored[i].id] = k; }
    }
    // Rank moves are measured among the ideas that were there before, so new ideas above do not count as moves.
    var old = snap.ranks.filter(function (r) { return now[r.id]; }).sort(function (a, b) { return a.rank - b.rank || cmpStr(a.id, b.id); });
    for (i = 0; i < old.length; i++) posPrev[old[i].id] = i + 1;
    for (i = 0; i < analysis.scored.length; i++) {
      var s = analysis.scored[i], p = prev[s.id];
      if (!p) { out.newIdeas.push({ id: s.id, title: s.title, rank: s.rank, score: s.priority, value: s.expected }); continue; }
      if (Math.abs(posPrev[s.id] - posNow[s.id]) >= 3) out.moved.push({ id: s.id, title: s.title, from: p.rank, to: s.rank, score: s.priority, was: p.score });
      if (p.status !== s.status) out.statusChanged.push({ id: s.id, title: s.title, from: p.status, to: s.status });
    }
    for (i = 0; i < snap.ranks.length; i++) if (!now[snap.ranks[i].id]) out.gone.push({ id: snap.ranks[i].id, title: snap.ranks[i].title });
    out.moved.sort(function (a, b) { return Math.abs(b.from - b.to) - Math.abs(a.from - a.to) || a.to - b.to; });
    var chosen = [];
    for (i = 0; i < analysis.portfolio.chosen.length; i++) chosen.push(analysis.portfolio.chosen[i].id);
    for (i = 0; i < chosen.length; i++) if (snap.plan.indexOf(chosen[i]) < 0) out.planIn.push({ id: chosen[i], title: analysis.byId[chosen[i]].title });
    for (i = 0; i < snap.plan.length; i++) {
      var id = snap.plan[i];
      if (chosen.indexOf(id) >= 0) continue;
      var sc = analysis.byId[id];
      out.planOut.push({ id: id, title: sc ? sc.title : id, why: sc ? (sc.status !== 'idea' ? 'now ' + statusText(sc.status) : 'no longer in the best plan') : 'no longer in the tray' });
    }
    for (i = 0; i < project.decisions.length; i++) {
      var d = project.decisions[i];
      if (cmpStr(d.date, snap.date) > 0) out.decided.push({ id: d.ideaId, title: d.title, verdict: d.verdict, date: d.date });
    }
    return out;
  }
  function changesText(ch) {
    // Plain sentences for the card in the app and the companion's report.
    if (!ch) return [];
    var o = [], since = fromIso(ch.since) === null ? ch.since : dateShort(fromIso(ch.since));
    var names = function (list, n) {
      var t = list.slice(0, n).map(function (x) { return x.title + ' (' + x.id + ')'; });
      if (list.length > n) t.push(plural(list.length - n, 'more'));
      return listText(t);
    };
    if (!ch.newIdeas.length && !ch.moved.length && !ch.gone.length && !ch.planIn.length && !ch.planOut.length && !ch.decided.length && !ch.statusChanged.length) {
      return ['Nothing has changed since the save on ' + since + '.'];
    }
    if (ch.newIdeas.length) {
      var best = ch.newIdeas.slice().sort(function (a, b) { return a.rank - b.rank; })[0];
      o.push(plural(ch.newIdeas.length, 'new idea') + ' since ' + since + ': ' + names(ch.newIdeas, 4) + '. The highest, ' + best.title + ', ranks ' + ordinal(best.rank) + '.');
    }
    for (var i = 0; i < ch.decided.length; i++) {
      var d = ch.decided[i];
      o.push(d.title + ' was decided on ' + dateShort(fromIso(d.date)) + ': ' + VERDICT_WORDS[d.verdict].toLowerCase() + '.');
    }
    for (i = 0; i < ch.statusChanged.length; i++) {
      var sc = ch.statusChanged[i];
      if (sc.to === 'scaled' || sc.to === 'stopped' || (sc.to === 'pilot' && sc.from === 'idea')) {
        if (ch.decided.some(function (x) { return x.id === sc.id; })) continue;
        o.push(sc.title + ' is now ' + statusText(sc.to) + ' (it was ' + statusText(sc.from) + ').');
      }
    }
    if (ch.moved.length) o.push('Moved most: ' + ch.moved.slice(0, 3).map(function (m) { return m.title + ' from ' + ordinal(m.from) + ' to ' + ordinal(m.to); }).join('; ') + '.');
    if (ch.planIn.length) o.push('Now in the plan: ' + names(ch.planIn, 4) + '.');
    if (ch.planOut.length) o.push('Out of the plan: ' + ch.planOut.slice(0, 4).map(function (x) { return x.title + ' (' + x.why + ')'; }).join('; ') + '.');
    if (ch.gone.length) o.push('No longer in the tray (merged or removed): ' + names(ch.gone, 4) + '.');
    return o;
  }

  function reviewsDue(project, today, days) {
    var out = [];
    for (var i = 0; i < project.pilots.length; i++) {
      var p = project.pilots[i];
      if (p.status !== 'agreed') continue;
      var rv = fromIso(p.review);
      if (rv === null) continue;
      if (rv <= today + days) out.push({ ideaId: p.ideaId, title: p.title, owner: p.owner, review: p.review, daysAway: rv - today, overdue: rv < today });
    }
    out.sort(function (a, b) { return cmpStr(a.review, b.review) || cmpStr(a.ideaId, b.ideaId); });
    return out;
  }

  // ------------------------------------------------------------------ the whole analysis

  function analyse(project) {
    var scored = scoreAll(project), byId = {}, i;
    for (i = 0; i < scored.length; i++) byId[scored[i].id] = scored[i];
    var portfolio = choosePortfolio(project, scored);
    var drafts = [];
    for (i = 0; i < portfolio.chosen.length; i++) {
      var id = portfolio.chosen[i].id;
      drafts.push(charterFor(byId[id], findIdea(project, id), project));
    }
    var verdicts = {};
    for (i = 0; i < project.pilots.length; i++) verdicts[project.pilots[i].ideaId] = judgePilot(project.pilots[i]);
    var dups = findDuplicates(project);
    var missing = [];
    for (i = 0; i < scored.length; i++) if (scored[i].missing.length && scored[i].status === 'idea') missing.push({ id: scored[i].id, title: scored[i].title, missing: scored[i].missing });
    return { scored: scored, byId: byId, portfolio: portfolio, drafts: drafts, verdicts: verdicts, duplicates: dups, missing: missing };
  }

  // ------------------------------------------------------------------ files out

  function triCells(t, scale) {
    if (!t) return ['', '', ''];
    var f = function (x) { return x === null ? '' : scale === 'tenths' ? tenths(x) : scale === 'pence' ? decimal(x, 2) : String(x); };
    return [f(t[0]), f(t[1]), f(t[2])];
  }
  function registerCsv(project) {
    var head = ['ID', 'Submitted', 'Team', 'Idea', 'Task today', 'Raised by', 'Kind of help',
      'Times a month (low)', 'Times a month (likely)', 'Times a month (high)', 'Minutes each (low)', 'Minutes each (likely)', 'Minutes each (high)',
      'Time AI could save % (low)', 'Time AI could save % (likely)', 'Time AI could save % (high)', 'Mistakes per 100 (low)', 'Mistakes per 100 (likely)', 'Mistakes per 100 (high)',
      'Cost of a mistake GBP (low)', 'Cost of a mistake GBP (likely)', 'Cost of a mistake GBP (high)', 'Extra sales GBP a month (low)', 'Extra sales GBP a month (likely)', 'Extra sales GBP a month (high)',
      'Data owner', 'Where the data lives', 'Systems', 'Customers see it', 'Personal data', 'Decisions about people', 'Pilot owner', 'Missing', 'Status', 'Notes', 'Source', 'Merged from'];
    var rows = [head];
    for (var i = 0; i < project.ideas.length; i++) {
      var x = project.ideas[i];
      rows.push([x.id, x.submitted, x.dept, x.title, x.process, x.raisedBy.join('; '), x.help.join('; ')]
        .concat(triCells(x.volume, ''), triCells(x.minutes, 'tenths'), triCells(x.share, ''), triCells(x.errRate, 'tenths'), triCells(x.errCost, 'pence'), triCells(x.revenue, 'pence'))
        .concat([x.dataOwner, x.dataWhereText, x.systems.join('; '), x.customer, x.personal, x.people, x.owner, missingText(missingFor(x)), statusText(x.status), x.notes, x.source, x.mergedFrom.join('; ')]));
    }
    return toCsv(rows);
  }
  function scoredCsv(analysis) {
    var rows = [['Rank', 'ID', 'Idea', 'Team', 'Status', 'Score', 'Quadrant', 'Value a year GBP (low)', 'Value a year GBP (likely)', 'Value a year GBP (high)', 'Expected value a year GBP',
      'Value score', 'Hours saved a year (likely)', 'Mistakes avoided a year (likely)', 'Data readiness', 'Connecting systems', 'Skills', 'Change for staff', 'Ease score',
      'Pilot people-weeks', 'Pilot spend GBP', 'Running cost a month GBP', 'Weeks to first value', 'Speed score', 'Governance review', 'Flags', 'Missing', 'Reason']];
    for (var i = 0; i < analysis.scored.length; i++) {
      var s = analysis.scored[i];
      rows.push([s.rank, s.id, s.title, s.dept, statusText(s.status), s.priority, s.complete ? s.quadrant : '', decimal(s.annual[0], 2), decimal(s.annual[1], 2), decimal(s.annual[2], 2),
        decimal(s.expected, 2), s.valueScore, s.hoursYear[1], s.mistakesYear[1], s.ease.data, s.ease.integration, s.ease.skills, s.ease.change, s.easeScore, s.effort,
        decimal(s.spend, 2), decimal(s.runCost, 2), s.ttv, s.speedScore, s.governance ? 'yes' : 'no', s.flags.map(function (f) { return f.text; }).join('; '), missingText(s.missing), s.reason]);
    }
    return toCsv(rows);
  }
  function portfolioCsv(analysis) {
    var p = analysis.portfolio, rows = [['Rank', 'ID', 'Idea', 'In the plan', p.objective === 'value' ? 'Expected value a year GBP' : 'Score', 'People-weeks', 'Spend GBP', 'Why']];
    var chosen = {};
    for (var i = 0; i < p.chosen.length; i++) chosen[p.chosen[i].id] = true;
    for (i = 0; i < analysis.scored.length; i++) {
      var s = analysis.scored[i], why = '';
      if (chosen[s.id]) why = 'chosen: part of the best plan within the round\'s capacity and budget';
      else for (var k = 0; k < p.left.length; k++) if (p.left[k].id === s.id) why = p.left[k].why;
      rows.push([s.rank, s.id, s.title, chosen[s.id] ? 'yes' : 'no', p.objective === 'value' ? decimal(s.expected, 2) : s.priority, s.effort, decimal(s.spend, 2), why]);
    }
    return toCsv(rows);
  }
  function decisionsCsv(project) {
    var rows = [['Date', 'ID', 'Pilot', 'Decision', 'The rule said', 'Measure', 'Result', 'Interval low', 'Interval high', 'Unit', 'Adoption %', 'Mistakes change per 100', 'Decided by', 'Reasons', 'Note']];
    for (var i = 0; i < project.decisions.length; i++) {
      var d = project.decisions[i];
      var pc = function (x) { return x === null ? '' : decimal(x, 2); };
      rows.push([d.date, d.ideaId, d.title, VERDICT_WORDS[d.verdict] || d.verdict, VERDICT_WORDS[d.ruleSaid] || d.ruleSaid, d.measure === 'sales' ? 'extra sales' : 'time saved',
        pc(d.saving), pc(d.low), pc(d.high), d.saving === null ? '' : d.measure === 'sales' ? 'GBP a site a day' : '% less time a task',
        d.adoption === null ? '' : d.adoption, d.errorChange === null ? '' : tenths(d.errorChange), d.by, d.reasons, d.note]);
    }
    return toCsv(rows);
  }

  // ------------------------------------------------------------------ project files

  function projectJson(project, savedDay) {
    var p = cleanProject(project).project;
    p.saved = savedDay === null || savedDay === undefined ? p.saved : iso(savedDay);
    return JSON.stringify(p, null, 2) + '\n';
  }
  function asInt(v, dflt, lo, hi) {
    if (typeof v === 'string' && /^-?[0-9]{1,15}$/.test(v)) v = parseInt(v, 10);
    if (!isInt(v)) return dflt;
    return clamp(v, lo, hi);
  }
  function asStr(v) { return typeof v === 'string' ? v : (isInt(v) && Math.abs(v) < 1e15 ? String(v) : ''); }
  function asTri(v, hi) {
    if (!Array.isArray(v) || v.length !== 3) return null;
    var m = asInt(v[1], null, 0, hi);
    if (m === null) return null;
    var a = v[0] === null ? null : asInt(v[0], null, 0, hi), b = v[2] === null ? null : asInt(v[2], null, 0, hi);
    if (a !== null && a > m) a = m;
    if (b !== null && b < m) b = m;
    return [a, m, b];
  }
  function asList(v) {
    if (!Array.isArray(v)) return [];
    var out = [];
    for (var i = 0; i < v.length; i++) if (typeof v[i] === 'string' && v[i] !== '' && out.indexOf(v[i]) < 0) out.push(v[i]);
    return out;
  }
  var CAPS = { volume: 1000000, minutes: 100000, share: 100, errRate: 1000, errCost: 10000000, revenue: 1000000000 };
  function cleanIdea(x, msgs) {
    var d = newIdea();
    var id = asStr(x.id);
    var m = /^I([0-9]{1,6})$/.exec(id);
    if (!m) { msgs.push('An idea without a proper ID was dropped.'); return null; }
    d.id = id; d.n = parseInt(m[1], 10);
    var texts = ['title', 'dept', 'process', 'email', 'site', 'dataOwner', 'dataWhereText', 'owner', 'notes', 'source'];
    for (var i = 0; i < texts.length; i++) d[texts[i]] = asStr(x[texts[i]]);
    d.submitted = fromIso(asStr(x.submitted)) === null ? '' : asStr(x.submitted);
    d.raisedBy = asList(x.raisedBy); d.help = asList(x.help); d.systems = asList(x.systems); d.mergedFrom = asList(x.mergedFrom);
    for (var k in CAPS) if (Object.prototype.hasOwnProperty.call(CAPS, k)) d[k] = asTri(x[k], CAPS[k]);
    d.dataWhere = ['one', 'several', 'paper', 'unknown'].indexOf(x.dataWhere) >= 0 ? x.dataWhere : '';
    var yn = ['customer', 'personal', 'people'];
    for (i = 0; i < yn.length; i++) d[yn[i]] = ['yes', 'no', 'unsure'].indexOf(x[yn[i]]) >= 0 ? x[yn[i]] : '';
    d.status = ['idea', 'pilot', 'scaled', 'stopped', 'parked'].indexOf(x.status) >= 0 ? x.status : 'idea';
    var set = isObj(x.set) ? x.set : {};
    for (i = 0; i < SET_KEYS.length; i++) {
      var key = SET_KEYS[i], v = set[key];
      if (v === undefined || v === null) continue;
      if (key === 'prevent') { var tv = asTri(v, 100); if (tv && tv[0] !== null && tv[2] !== null) d.set.prevent = tv; }
      else if (key === 'start') { if (fromIso(asStr(v)) !== null) d.set.start = asStr(v); }
      else if (key === 'measure') { if (v === 'time' || v === 'sales') d.set.measure = v; }
      else if (key === 'feasData' || key === 'feasIntegration' || key === 'feasSkills' || key === 'feasChange') { var f = asInt(v, null, 1, 5); if (f !== null) d.set[key] = f; }
      else { var n = asInt(v, null, 0, 1000000000); if (n !== null) d.set[key] = n; }
    }
    if (!d.title && !d.process) { msgs.push('Idea ' + id + ' had no name or description and was dropped.'); return null; }
    if (!d.title) d.title = titleFrom(d.process);
    return d;
  }
  function cleanEvidence(e) {
    if (!isObj(e) || typeof e.text !== 'string') return null;
    return { name: asStr(e.name) || 'file', text: e.text };
  }
  function cleanPilot(x, msgs) {
    var c = { ideaId: asStr(x.ideaId) };
    if (!/^I[0-9]{1,6}$/.test(c.ideaId)) { msgs.push('A pilot without a proper idea ID was dropped.'); return null; }
    c.title = asStr(x.title) || c.ideaId; c.dept = asStr(x.dept); c.process = asStr(x.process); c.owner = asStr(x.owner) || 'To be agreed';
    c.status = ['agreed', 'scaled', 'stopped'].indexOf(x.status) >= 0 ? x.status : 'agreed';
    c.agreedOn = fromIso(asStr(x.agreedOn)) === null ? '' : asStr(x.agreedOn);
    c.start = fromIso(asStr(x.start)) === null ? '' : asStr(x.start);
    if (!c.start) { msgs.push('The pilot ' + c.ideaId + ' had no readable start date and was dropped.'); return null; }
    c.weeks = asInt(x.weeks, 6, 1, 104); c.baselineWeeks = asInt(x.baselineWeeks, 2, 0, 52); c.extensions = asInt(x.extensions, 0, 0, 10);
    c.extendWeeks = asInt(x.extendWeeks, 4, 1, 52);
    c.review = fromIso(asStr(x.review)) === null ? iso(fromIso(c.start) + 7 * c.weeks + 7) : asStr(x.review);
    c.volume = asInt(x.volume, 0, 0, 1000000); c.minutes = asInt(x.minutes, 0, 0, 100000); c.hourly = asInt(x.hourly, 1800, 0, 50000);
    c.errRate = asInt(x.errRate, 0, 0, 1000); c.errCost = asInt(x.errCost, 0, 0, 1000000000);
    c.users = asInt(x.users, 1, 1, 1000000); c.pilotUsers = asInt(x.pilotUsers, 1, 1, 1000000);
    c.target = asInt(x.target, 30, 0, 100); c.minimum = asInt(x.minimum, 10, 1, 100); c.adoptionMin = asInt(x.adoptionMin, 60, 0, 100);
    c.errorGuard = asInt(x.errorGuard, 10, 0, 1000); c.level = [80, 90, 95].indexOf(x.level) >= 0 ? x.level : 90; c.cv = asInt(x.cv, 40, 1, 500);
    c.measure = x.measure === 'sales' ? 'sales' : 'time'; c.salesTarget = asInt(x.salesTarget, 0, 0, 1000000000); c.salesMinimum = asInt(x.salesMinimum, 0, 0, 1000000000);
    c.margin = asInt(x.margin, 50, 0, 100);
    c.samples = asInt(x.samples, 20, 2, 1000000); c.effort = asInt(x.effort, 1, 0, 10000); c.spend = asInt(x.spend, 0, 0, 1000000000);
    c.pilotCost = asInt(x.pilotCost, 0, 0, 1000000000000); c.scaleCost = asInt(x.scaleCost, 0, 0, 1000000000000); c.runCost = asInt(x.runCost, 0, 0, 1000000000000);
    var an = Array.isArray(x.annual) && x.annual.length === 3 ? x.annual : [0, 0, 0];
    c.annual = [asInt(an[0], 0, 0, 1e15), asInt(an[1], 0, 0, 1e15), asInt(an[2], 0, 0, 1e15)];
    c.monthly = asInt(x.monthly, 0, 0, 1e15);
    c.payback = x.payback === null ? null : asInt(x.payback, null, 0, 1e9);
    c.flags = asList(x.flags); c.reason = asStr(x.reason); c.warnings = asList(x.warnings);
    var ev = isObj(x.evidence) ? x.evidence : {};
    c.evidence = { timelog: cleanEvidence(ev.timelog), errorlog: cleanEvidence(ev.errorlog), usage: cleanEvidence(ev.usage), saleslog: cleanEvidence(ev.saleslog) };
    return c;
  }
  function cleanDecision(x) {
    var n = function (v) { return v === null || v === undefined ? null : asInt(v, null, -1000000, 1000000); };
    return { date: fromIso(asStr(x.date)) === null ? '' : asStr(x.date), ideaId: asStr(x.ideaId), title: asStr(x.title),
      verdict: ['scale', 'extend', 'stop'].indexOf(x.verdict) >= 0 ? x.verdict : 'extend', ruleSaid: ['scale', 'extend', 'stop', 'waiting'].indexOf(x.ruleSaid) >= 0 ? x.ruleSaid : 'waiting',
      measure: x.measure === 'sales' ? 'sales' : 'time', saving: n(x.saving), low: n(x.low), high: n(x.high), adoption: n(x.adoption), errorChange: n(x.errorChange), by: asStr(x.by), reasons: asStr(x.reasons), note: asStr(x.note) };
  }
  function cleanSnapshot(x) {
    if (!isObj(x) || fromIso(asStr(x.date)) === null || !Array.isArray(x.ranks)) return null;
    var out = { date: asStr(x.date), ideas: asInt(x.ideas, 0, 0, 1e9), decisions: asInt(x.decisions, 0, 0, 1e9), ranks: [], plan: [] }, seen = Object.create(null);
    for (var i = 0; i < x.ranks.length && i < 100000; i++) {
      var r = x.ranks[i];
      if (!isObj(r) || !/^I[0-9]{1,6}$/.test(asStr(r.id)) || seen[r.id]) continue;
      seen[r.id] = true;
      out.ranks.push({ id: asStr(r.id), title: asStr(r.title), rank: asInt(r.rank, 0, 0, 1e9), score: asInt(r.score, 0, 0, 100), value: asInt(r.value, 0, 0, 1e15),
        status: ['idea', 'pilot', 'scaled', 'stopped', 'parked'].indexOf(r.status) >= 0 ? r.status : 'idea' });
    }
    out.plan = asList(x.plan).filter(function (id) { return /^I[0-9]{1,6}$/.test(id); });
    return out;
  }
  function cleanProject(raw) {
    var msgs = [], p = newProject(), i;
    if (!isObj(raw)) return { project: p, messages: ['This is not a project file.'] };
    if (raw.app !== APP) msgs.push('This file was not saved by Proof of value; reading what it can.');
    p.saved = fromIso(asStr(raw.saved)) === null ? '' : asStr(raw.saved);
    var s = isObj(raw.settings) ? raw.settings : {}, d = p.settings;
    d.org = asStr(s.org);
    var w = isObj(s.weights) ? s.weights : {}, ew = isObj(s.easeWeights) ? s.easeWeights : {};
    d.weights = { value: asInt(w.value, 50, 0, 1000), ease: asInt(w.ease, 30, 0, 1000), speed: asInt(w.speed, 20, 0, 1000) };
    d.easeWeights = { data: asInt(ew.data, 30, 0, 1000), integration: asInt(ew.integration, 25, 0, 1000), skills: asInt(ew.skills, 20, 0, 1000), change: asInt(ew.change, 25, 0, 1000) };
    if (Array.isArray(s.hourly)) {
      var hl = [];
      for (i = 0; i < s.hourly.length; i++) {
        var h = s.hourly[i];
        if (Array.isArray(h) && h.length === 2 && typeof h[0] === 'string' && h[0]) {
          var v = asInt(h[1], null, 0, 50000);
          if (v !== null && !hl.some(function (z) { return z[0] === h[0]; })) hl.push([h[0], v]);
        }
      }
      if (!hl.some(function (z) { return z[0] === 'Other'; })) hl.push(['Other', 1800]);
      d.hourly = hl;
    }
    var ints = [['fullMarks', 1, 1e12], ['weekCost', 0, 1e9], ['spread', 0, 90], ['governanceWeeks', 0, 52], ['riskPenalty', 0, 100], ['valueLine', 0, 1e12],
      ['effortLine', 0, 1000], ['pilotWeeks', 1, 104], ['baselineWeeks', 0, 52], ['extendWeeks', 1, 52], ['cv', 1, 500], ['paybackLimit', 1, 120],
      ['adoptionMin', 0, 100], ['errorGuard', 0, 1000], ['toolCost', 0, 1e9], ['connectCost', 0, 1e9], ['userCost', 0, 1e9], ['systemRunCost', 0, 1e9],
      ['margin', 0, 100], ['longestWeeks', 2, 104]];
    for (i = 0; i < ints.length; i++) d[ints[i][0]] = asInt(s[ints[i][0]], d[ints[i][0]], ints[i][1], ints[i][2]);
    d.level = [80, 90, 95].indexOf(s.level) >= 0 ? s.level : 90;
    var pv = asTri(s.prevent, 100);
    if (pv && pv[0] !== null && pv[2] !== null) d.prevent = pv;
    var r = isObj(raw.round) ? raw.round : {}, rd = p.round;
    rd.name = asStr(r.name) || rd.name;
    rd.start = fromIso(asStr(r.start)) === null ? '' : asStr(r.start);
    rd.capacity = asInt(r.capacity, rd.capacity, 0, 100000); rd.budget = asInt(r.budget, rd.budget, 0, 1e12); rd.maxPilots = asInt(r.maxPilots, rd.maxPilots, 0, 50);
    rd.objective = r.objective === 'value' ? 'value' : 'score';
    rd.includeFlagged = r.includeFlagged !== false;
    var ideas = Array.isArray(raw.ideas) ? raw.ideas : [], seen = {};
    for (i = 0; i < ideas.length; i++) {
      if (!isObj(ideas[i])) continue;
      var x = cleanIdea(ideas[i], msgs);
      if (!x) continue;
      if (seen[x.id]) { msgs.push('A second idea with the ID ' + x.id + ' was dropped.'); continue; }
      seen[x.id] = true;
      p.ideas.push(x);
    }
    rd.pinned = asList(r.pinned).filter(function (id) { return seen[id]; });
    rd.excluded = asList(r.excluded).filter(function (id) { return seen[id]; });
    p.notDuplicates = asList(raw.notDuplicates);
    var mks = Array.isArray(raw.mergedKeys) ? raw.mergedKeys : [];
    for (i = 0; i < mks.length; i++) {
      var mkx = mks[i];
      if (isObj(mkx) && typeof mkx.key === 'string' && mkx.key && typeof mkx.id === 'string' && /^I[0-9]+$/.test(mkx.id) && !p.mergedKeys.some(function (z) { return z.key === mkx.key; })) p.mergedKeys.push({ key: mkx.key, id: mkx.id });
    }
    var pilots = Array.isArray(raw.pilots) ? raw.pilots : [], pseen = {};
    for (i = 0; i < pilots.length; i++) {
      if (!isObj(pilots[i])) continue;
      var c = cleanPilot(pilots[i], msgs);
      if (!c || pseen[c.ideaId]) continue;
      pseen[c.ideaId] = true;
      p.pilots.push(c);
    }
    var decs = Array.isArray(raw.decisions) ? raw.decisions : [];
    for (i = 0; i < decs.length; i++) if (isObj(decs[i])) p.decisions.push(cleanDecision(decs[i]));
    var imps = Array.isArray(raw.imports) ? raw.imports : [];
    for (i = 0; i < imps.length; i++) {
      var im = imps[i];
      if (!isObj(im)) continue;
      p.imports.push({ name: asStr(im.name), date: asStr(im.date), rows: asInt(im.rows, 0, 0, 1e9), added: asInt(im.added, 0, 0, 1e9), repeats: asInt(im.repeats, 0, 0, 1e9), problems: asInt(im.problems, 0, 0, 1e9) });
    }
    p.snapshot = cleanSnapshot(raw.snapshot);
    return { project: p, messages: msgs };
  }
  function readProject(text) {
    var raw;
    try { raw = JSON.parse(text.charCodeAt(0) === 0xfeff ? text.slice(1) : text); } catch (e) { return { project: null, messages: ['This is not a project file: it is not valid JSON.'] }; }
    var out = cleanProject(raw);
    if (!isObj(raw)) return { project: null, messages: out.messages };
    return out;
  }

  var api = {
    APP: APP, VERSION: VERSION, FIELDS: FIELDS, FIELD_KEYS: FIELD_KEYS, HELP_OPTIONS: HELP_OPTIONS, SHARE_OPTIONS: SHARE_OPTIONS, WHERE_OPTIONS: WHERE_OPTIONS,
    SYSTEM_OPTIONS: SYSTEM_OPTIONS, YESNO_OPTIONS: YESNO_OPTIONS, SET_KEYS: SET_KEYS, VERDICT_WORDS: VERDICT_WORDS,
    idiv: idiv, roundDiv: roundDiv, ceilDiv: ceilDiv, rnd: rnd, clamp: clamp, trim: trim, squash: squash, lowerAscii: lowerAscii, cmpStr: cmpStr, words: words,
    fmtInt: fmtInt, gbp: gbp, gbpPence: gbpPence, decimal: decimal, tenths: tenths, pctBp: pctBp, minutesText: minutesText, secondsText: secondsText, monthsText: monthsText, ordinal: ordinal, plural: plural, listText: listText,
    daysFromCivil: daysFromCivil, civilFromDays: civilFromDays, iso: iso, fromIso: fromIso, weekday: weekday, dateText: dateText, dateShort: dateShort,
    parseWhen: parseWhen, parseClock: parseClock,
    parseRecords: parseRecords, detectDelimiter: detectDelimiter, phaseOf: phaseOf, MAX_IDEAS: MAX_IDEAS, readTable: readTable, toCsv: toCsv, csvCell: csvCell,
    formQuestions: formQuestions, templateCsv: templateCsv, fieldLabel: fieldLabel, mapColumns: mapColumns, headerScore: headerScore,
    readVolume: readVolume, readMinutes: readMinutes, readShare: readShare, readRate: readRate, readMoney: readMoney, yesNo: yesNo, normaliseDept: normaliseDept, teamGroup: teamGroup, sameTeam: sameTeam, rateFor: rateFor, weeksToTime: weeksToTime, looksLikeQuestion: looksLikeQuestion,
    splitMulti: splitMulti, whereCategory: whereCategory, normaliseRow: normaliseRow, readIdeas: readIdeas, newIdea: newIdea,
    defaultSettings: defaultSettings, defaultRound: defaultRound, newProject: newProject, addIdeas: addIdeas, findIdea: findIdea, findPilot: findPilot,
    keyWords: keyWords, findDuplicates: findDuplicates, mergeIdeas: mergeIdeas, missingFor: missingFor, missingText: missingText, pairKey: pairKey,
    hourlyFor: hourlyFor, spreadTri: spreadTri, scoreIdea: scoreIdea, scoreAll: scoreAll, riskFlags: riskFlags, statusText: statusText,
    searchBest: searchBest, choosePortfolio: choosePortfolio, whatMore: whatMore, charterChecks: charterChecks, charterFor: charterFor, charterDates: charterDates, charterMarkdown: charterMarkdown,
    chartersMarkdown: chartersMarkdown, icsFile: icsFile, readDuration: readDuration, readTimeLog: readTimeLog, readErrorLog: readErrorLog, readUsage: readUsage, readSalesLog: readSalesLog, bootstrapGain: bootstrapGain,
    fnv1a: fnv1a, mulberry32: mulberry32, bootstrapSaving: bootstrapSaving, errorChange: errorChange, judgePilot: judgePilot, valueAtScale: valueAtScale,
    ratingsTemplate: ratingsTemplate, readRatings: readRatings, combineRatings: combineRatings, ratingsCsv: ratingsCsv, matchIdea: matchIdea,
    agreePilot: agreePilot, decide: decide, reviewsDue: reviewsDue, analyse: analyse, takeSnapshot: takeSnapshot, changesSince: changesSince, changesText: changesText,
    registerCsv: registerCsv, scoredCsv: scoredCsv, portfolioCsv: portfolioCsv, decisionsCsv: decisionsCsv,
    projectJson: projectJson, cleanProject: cleanProject, readProject: readProject
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
/* MODEL END */
