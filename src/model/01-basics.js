// ---------------------------------------------------------------------------
// Part 1: dates, numbers, text and CSV.
// Every date is held as a whole day number (days since 1 January 1970), so
// the arithmetic is exact and identical in the Python companion.
// ---------------------------------------------------------------------------

const VERSION = 1;
const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const WD_SHORT = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
  'October', 'November', 'December'];
const MONTH_KEYS = {
  jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3, apr: 4, april: 4, may: 5, jun: 6, june: 6,
  jul: 7, july: 7, aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10, october: 10, nov: 11,
  november: 11, dec: 12, december: 12,
};
// ln(1000): a run of no sales is treated as a stock-out when chance alone would give it
// less than 1 time in 1,000 (expected sales over the run above 6.9).
const LN1000 = 6.907755278982137;

function floorDiv(a, b) { return Math.floor(a / b); }

// A lookup that ignores names every JavaScript object has, such as "constructor".
function own(obj, key) { return obj != null && Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : undefined; }

function dayNumber(y, m, d) {
  const yy = y - (m <= 2 ? 1 : 0);
  const era = floorDiv(yy, 400);
  const yoe = yy - era * 400;
  const doy = floorDiv(153 * (m + (m > 2 ? -3 : 9)) + 2, 5) + d - 1;
  const doe = yoe * 365 + floorDiv(yoe, 4) - floorDiv(yoe, 100) + doy;
  return era * 146097 + doe - 719468;
}

function civil(z) {
  const zz = z + 719468;
  const era = floorDiv(zz, 146097);
  const doe = zz - era * 146097;
  const yoe = floorDiv(doe - floorDiv(doe, 1460) + floorDiv(doe, 36524) - floorDiv(doe, 146096), 365);
  const doy = doe - (365 * yoe + floorDiv(yoe, 4) - floorDiv(yoe, 100));
  const mp = floorDiv(5 * doy + 2, 153);
  const d = doy - floorDiv(153 * mp + 2, 5) + 1;
  const m = mp + (mp < 10 ? 3 : -9);
  return { y: yoe + era * 400 + (m <= 2 ? 1 : 0), m: m, d: d };
}

function validDay(y, m, d) {
  if (!(y >= 1900 && y <= 2200 && m >= 1 && m <= 12 && d >= 1 && d <= 31)) return null;
  const z = dayNumber(y, m, d);
  const c = civil(z);
  return c.y === y && c.m === m && c.d === d ? z : null;
}

function weekday(z) { return ((z % 7) + 7 + 4) % 7; } // 0 = Sunday

function pad2(n) { return (n < 10 ? '0' : '') + n; }

function isoDay(z) {
  const c = civil(z);
  return c.y + '-' + pad2(c.m) + '-' + pad2(c.d);
}

function ukDay(z) {
  const c = civil(z);
  return pad2(c.d) + '/' + pad2(c.m) + '/' + c.y;
}

function longDay(z) { // Thursday 3 December 2026
  const c = civil(z);
  return WEEKDAYS[weekday(z)] + ' ' + c.d + ' ' + MONTHS[c.m - 1] + ' ' + c.y;
}

function shortDay(z) { // Thu 3 Dec
  const c = civil(z);
  return WD_SHORT[weekday(z)] + ' ' + c.d + ' ' + MONTHS[c.m - 1].slice(0, 3);
}

function parseIsoDay(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || '').trim());
  return m ? validDay(+m[1], +m[2], +m[3]) : null;
}

// ----- dates in files -------------------------------------------------------

// Split a date cell into its parts without deciding the day/month order yet.
function dateParts(raw) {
  let s = String(raw == null ? '' : raw).trim();
  if (!s) return null;
  // Excel serial numbers (from spreadsheets saved without a date format).
  if (/^\d{5}(\.\d+)?$/.test(s)) {
    const n = Math.floor(parseFloat(s));
    if (n >= 30000 && n <= 80000) return { kind: 'serial', z: n - 25569 };
    return null;
  }
  // Drop a time and anything after it: 2026-11-03T14:22:05Z, 03/11/2026 14:22, 2026-11-03 14:22:05 +0000
  s = s.replace(/[T ]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?\s*(z|utc|gmt|[ap]m)?\s*([+-]\d{2}:?\d{2})?$/i, '').trim();
  s = s.replace(/,/g, ' ').replace(/\s+/g, ' ').trim();
  let m = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(s);
  if (m) return { kind: 'ymd', y: +m[1], a: +m[2], b: +m[3] };
  m = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$/.exec(s);
  if (m) return { kind: 'xy', a: +m[1], b: +m[2], y: fullYear(+m[3], m[3].length) };
  // Day names are dropped: "Thu 03/11/2026", "Tuesday 3 November 2026".
  s = s.replace(/^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?\s+/i, '');
  m = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$/.exec(s);
  if (m) return { kind: 'xy', a: +m[1], b: +m[2], y: fullYear(+m[3], m[3].length) };
  m = /^(\d{1,2})[-/.](\d{1,2})$/.exec(s);
  if (m) return { kind: 'xy', a: +m[1], b: +m[2], y: null };
  // 3 Nov 2026, 3-Nov-26, 3rd November
  m = /^(\d{1,2})(st|nd|rd|th)?[\s\-/.]+([a-z]{3,9})\.?([\s\-/.]+(\d{2}|\d{4}))?$/i.exec(s);
  if (m && own(MONTH_KEYS, m[3].toLowerCase())) {
    return { kind: 'dmy', d: +m[1], m: own(MONTH_KEYS, m[3].toLowerCase()), y: m[5] ? fullYear(+m[5], m[5].length) : null };
  }
  // Nov 3 2026, November 3rd
  m = /^([a-z]{3,9})\.?[\s\-/.]+(\d{1,2})(st|nd|rd|th)?([\s\-/.]+(\d{2}|\d{4}))?$/i.exec(s);
  if (m && own(MONTH_KEYS, m[1].toLowerCase())) {
    return { kind: 'dmy', d: +m[2], m: own(MONTH_KEYS, m[1].toLowerCase()), y: m[5] ? fullYear(+m[5], m[5].length) : null };
  }
  return null;
}

function fullYear(y, digits) {
  if (digits === 4) return y;
  return y < 70 ? 2000 + y : 1900 + y;
}

// Decide whether numeric dates in a column are day-first or month-first.
function dateOrderFor(values) {
  let dayFirst = 0;
  let monthFirst = 0;
  let ambiguous = 0;
  for (const v of values) {
    const p = dateParts(v);
    if (!p || p.kind !== 'xy') continue;
    if (p.a > 12 && p.b <= 12) dayFirst++;
    else if (p.b > 12 && p.a <= 12) monthFirst++;
    else ambiguous++;
  }
  if (monthFirst > 0 && dayFirst === 0) return { order: 'mdy', note: 'Dates read month first (US order), because some have a month above 12 otherwise.' };
  if (dayFirst === 0 && monthFirst === 0 && ambiguous > 0) {
    return { order: 'dmy', note: 'Dates like 03/11/2026 read day first (UK order): 3 November.' };
  }
  return { order: 'dmy', note: '' };
}

// Turn a date cell into a day number. yearHint fills in dates written without a year.
function parseDate(raw, order, yearHint) {
  const p = dateParts(raw);
  if (!p) return null;
  if (p.kind === 'serial') return p.z;
  if (p.kind === 'ymd') return validDay(p.y, p.a, p.b);
  let y = p.y;
  let mo;
  let d;
  if (p.kind === 'dmy') { mo = p.m; d = p.d; } else if (order === 'mdy') { mo = p.a; d = p.b; } else { d = p.a; mo = p.b; }
  if (y == null) {
    if (yearHint == null) return null;
    // the most recent such date on or before the hint day
    const hc = civil(yearHint);
    y = hc.y;
    const z = validDay(y, mo, d);
    if (z != null && z > yearHint) y -= 1;
  }
  return validDay(y, mo, d);
}

// ----- numbers --------------------------------------------------------------

const WORD_NUMBERS = { zero: 0, none: 0, nil: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7,
  eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, dozen: 12 };

// Parse a number written the way people write them in spreadsheets:
// "£1,234.50", "1.234,50", "(3)", "-2", "12 x 1", "x6", "6x", "1 234".
function parseNumber(raw) {
  if (raw == null) return null;
  if (typeof raw === 'number') return isFinite(raw) ? raw : null;
  let s = String(raw).trim();
  if (!s) return null;
  let neg = false;
  if (/^\(.*\)$/.test(s)) { neg = true; s = s.slice(1, -1).trim(); }
  s = s.replace(/[−‒–]/g, '-');
  s = s.replace(/^(gbp|sgd|usd|eur|s\$|us\$)\s*/i, '').replace(/\s*(gbp|sgd|usd|eur)$/i, '');
  s = s.replace(/[£$€¥]/g, '').trim();
  if (s.startsWith('-')) { neg = !neg; s = s.slice(1).trim(); }
  if (s.endsWith('-')) { neg = !neg; s = s.slice(0, -1).trim(); }
  // "12 x 1", "12x", "x12", "pack of 12", "12 units", "6 cases"
  let m = /^(?:x\s*)?(\d+(?:[.,]\d+)?)\s*(?:x\s*\d+(?:[.,]\d+)?|x|units?|pcs?|pieces?|items?|each|ea|cases?|packs?|bags?|kg|g)?$/i.exec(s);
  if (!m) {
    m = /^(?:pack|case|box)\s+of\s+(\d+)$/i.exec(s);
  }
  if (m && !/[.,]\d{3}/.test(m[1])) {
    s = m[1];
  }
  if (own(WORD_NUMBERS, s.toLowerCase()) != null) return null; // words are flagged, not guessed
  s = s.replace(/\s+/g, '');
  if (!/^[0-9.,]+$/.test(s) || !/[0-9]/.test(s)) return null;
  const lastDot = s.lastIndexOf('.');
  const lastComma = s.lastIndexOf(',');
  if (lastDot >= 0 && lastComma >= 0) {
    if (lastComma > lastDot) s = s.replace(/\./g, '').replace(',', '.');
    else s = s.replace(/,/g, '');
  } else if (lastComma >= 0) {
    if (/^\d{1,3}(,\d{3})+$/.test(s)) s = s.replace(/,/g, '');
    else if (/^\d+,\d{1,2}$/.test(s)) s = s.replace(',', '.');
    else if (/^\d+,\d+$/.test(s)) s = s.replace(',', '.');
    else return null;
  } else if (lastDot >= 0) {
    if (/^\d{1,3}(\.\d{3}){2,}$/.test(s)) s = s.replace(/\./g, '');
    else if (!/^\d*\.\d+$|^\d+\.$/.test(s)) return null;
  }
  const n = parseFloat(s);
  if (!isFinite(n)) return null;
  return neg ? -n : n;
}

function wordNumber(raw) {
  const s = String(raw || '').trim().toLowerCase();
  return own(WORD_NUMBERS, s) != null ? own(WORD_NUMBERS, s) : null;
}

// Money as whole pence, so totals add up exactly.
function toPence(x) { return x == null ? null : Math.round(x * 100); }

function money(p, symbol) {
  if (p == null) return '';
  const sym = symbol == null ? '£' : symbol;
  const neg = p < 0;
  const a = Math.abs(p);
  const pounds = Math.floor(a / 100);
  const pence = a - pounds * 100;
  const withCommas = String(pounds).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return (neg ? '-' : '') + sym + withCommas + '.' + pad2(pence);
}

function plainMoney(p) { // 1234.50 for CSV files
  if (p == null) return '';
  const neg = p < 0;
  const a = Math.abs(p);
  return (neg ? '-' : '') + Math.floor(a / 100) + '.' + pad2(a % 100);
}

function round1(x) { return Math.round(x * 10) / 10; }
function round2(x) { return Math.round(x * 100) / 100; }

function fmtUnits(x) { // whole numbers stay whole; fractions to one place
  if (x == null) return '';
  const r = Math.round(x * 10) / 10;
  return r === Math.round(r) ? String(Math.round(r)) : r.toFixed(1);
}

function count(n) { // 3796 -> 3,796
  return Number.isInteger(n) ? String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ',') : String(n);
}

function plural(n, one, many) { return count(n) + ' ' + (n === 1 ? one : (many || one + 's')); }

// ----- text -----------------------------------------------------------------

function normHeader(s) {
  return String(s == null ? '' : s).toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim();
}

const STOP_WORDS = new Set(['and', 'the', 'of', 'with', 'a', 'n', 'in', 'x']);
const GENERIC_WORDS = new Set(['bar', 'box', 'bag', 'pack', 'tin', 'jar', 'can', 'net', 'slice', 'bottle', 'tub',
  'each', 'single', 'pcs', 'pc', 'piece', 'pieces', 'loose']);
const EXPANSIONS = { choc: 'chocolate', chocs: 'chocolates', mill: 'millionaires', millionaire: 'millionaires',
  bisc: 'biscuit', biscs: 'biscuits', van: 'vanilla', straw: 'strawberry', rasp: 'raspberry', pist: 'pistachio',
  ging: 'gingerbread', brownies: 'brownie', macaron: 'macarons', lemon: 'lemons', bonbon: 'bonbons',
  humbug: 'humbugs', cube: 'cubes', drop: 'drops', cane: 'canes', coin: 'coins', biscuits: 'biscuit' };

// Split a product name into its distinctive words and its size (150g, 330ml, 6).
function nameTokens(name) {
  let s = String(name == null ? '' : name).toLowerCase();
  s = s.replace(/&/g, ' and ').replace(/['’`]/g, '').replace(/\+/g, ' and ');
  // join numbers to their units: "150 g" -> "150g"
  s = s.replace(/(\d+(?:\.\d+)?)\s*(kg|g|gr|grams?|ml|cl|l|litres?|oz)\b/g, (m, n, u) => {
    const unit = u.startsWith('gr') ? 'g' : u.startsWith('litre') ? 'l' : u;
    return ' ' + n + unit + ' ';
  });
  s = s.replace(/%/g, ' ');
  // letters beyond English (Czech, Chinese and so on) count as letters too
  const raw = s.split(/[^a-z0-9.\u00c0-\u1fff\u2070-\uffff]+/).filter(Boolean).map((t) => t.replace(/^\.+|\.+$/g, '')).filter(Boolean);
  const words = [];
  const sizes = [];
  for (const t0 of raw) {
    const t = own(EXPANSIONS, t0) || t0;
    if (/^\d+(\.\d+)?(kg|g|ml|cl|l|oz)$/.test(t)) { sizes.push(t); continue; }
    if (STOP_WORDS.has(t) || GENERIC_WORDS.has(t)) continue;
    words.push(t);
  }
  return { words: words, sizes: sizes };
}

function normName(name) {
  const t = nameTokens(name);
  return t.words.slice().sort().join(' ') + (t.sizes.length ? ' |' + t.sizes.slice().sort().join(' ') : '');
}

// Damerau-Levenshtein distance capped at 2 (enough for typos like "vanila").
function editDistance(a, b) {
  if (a === b) return 0;
  if (Math.abs(a.length - b.length) > 2) return 3;
  const prev2 = [];
  let prev = [];
  for (let j = 0; j <= b.length; j++) prev.push(j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let v = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, prev2[j - 2] + 1);
      cur.push(v);
    }
    prev2.length = 0;
    for (const x of prev) prev2.push(x);
    prev = cur;
  }
  return prev[b.length];
}

function tokensClose(a, b) {
  if (a === b) return 2;
  if (a.length >= 4 && b.length >= 4 && editDistance(a, b) <= 1) return 1;
  if (a.length >= 5 && b.length >= 5 && (a.startsWith(b) || b.startsWith(a))) return 1;
  return 0;
}

// How well a written name matches a known product: 1 is the same words, 0.92 the same
// words with a typo, at least 0.8 when one name's words are all inside the other's,
// otherwise the share of words in common. Different sizes (150g and 200g) never match.
function nameScore(ta, tb) {
  if (ta.sizes.length && tb.sizes.length && ta.sizes.slice().sort().join() !== tb.sizes.slice().sort().join()) return 0;
  const A = ta.words;
  const B = tb.words;
  if (!A.length || !B.length) return 0;
  const used = new Array(B.length).fill(false);
  let exact = 0;
  let fuzzy = 0;
  for (const a of A) {
    let best = -1;
    let bestKind = 0;
    for (let j = 0; j < B.length; j++) {
      if (used[j]) continue;
      const k = tokensClose(a, B[j]);
      if (k > bestKind) { bestKind = k; best = j; if (k === 2) break; }
    }
    if (best >= 0) { used[best] = true; if (bestKind === 2) exact++; else fuzzy++; }
  }
  const matched = exact + fuzzy;
  if (matched === A.length && matched === B.length) return fuzzy ? 0.92 : 1;
  const dice = (2 * matched) / (A.length + B.length);
  if (matched === Math.min(A.length, B.length)) return Math.max(dice, 0.8);
  return dice;
}

function similarText(a, b) { return nameScore(nameTokens(a), nameTokens(b)); }

// ----- shop names -----------------------------------------------------------

const SHOP_GENERIC = new Set(['road', 'rd', 'street', 'st', 'shop', 'store', 'branch', 'the', 'outlet', 'unit', 'site',
  'and', 'ave', 'avenue', 'lane', 'ln', 'kiosk']);
const STOCKROOM_WORDS = ['stockroom', 'stock room', 'store room', 'storeroom', 'warehouse', 'back room', 'backroom',
  'depot', 'central', 'hq', 'head office', 'distribution', 'stores'];

const SHOP_ABBREVIATIONS = { mkt: 'market', mkts: 'markets', sq: 'square', stn: 'station', ctr: 'centre', cntr: 'centre',
  center: 'centre', hse: 'house', nth: 'north', sth: 'south', pk: 'park', gdns: 'gardens', univ: 'university', uni: 'university' };

function shopKey(name) {
  const s = String(name == null ? '' : name).toLowerCase().replace(/&/g, ' and ').replace(/['’]/g, '');
  const words = s.split(/[^a-z0-9\u00c0-\u1fff\u2070-\uffff]+/).map((w) => own(SHOP_ABBREVIATIONS, w) || w)
    .filter((w) => w && !SHOP_GENERIC.has(w));
  return words.join(' ') || s.trim();
}

// Two shop names are the same place when the words of one are all in the other.
function sameShopKey(a, b) {
  if (!a || !b) return false;
  if (a === b) return true;
  const x = a.split(' ');
  const y = b.split(' ');
  const small = x.length <= y.length ? x : y;
  const big = x.length <= y.length ? y : x;
  return small.every((w) => big.indexOf(w) >= 0);
}

function looksLikeStockroom(name) {
  const s = ' ' + String(name || '').toLowerCase().replace(/[^a-z]+/g, ' ') + ' ';
  return STOCKROOM_WORDS.some((w) => s.indexOf(' ' + w + ' ') >= 0);
}

// ----- CSV ------------------------------------------------------------------

function detectDelimiter(text) {
  const lines = text.split(/\r\n|\n|\r/).filter((l) => l.trim()).slice(0, 30);
  const cands = [',', ';', '\t', '|'];
  let best = ',';
  let bestScore = -1;
  for (const c of cands) {
    const counts = lines.map((l) => countOutsideQuotes(l, c));
    const withIt = counts.filter((n) => n > 0);
    if (!withIt.length) continue;
    // the delimiter that splits most lines into the same number of fields
    const freq = {};
    for (const n of withIt) freq[n] = (freq[n] || 0) + 1;
    let modeCount = 0;
    let mode = 0;
    for (const k of Object.keys(freq)) {
      if (freq[k] > modeCount || (freq[k] === modeCount && +k > mode)) { modeCount = freq[k]; mode = +k; }
    }
    const score = modeCount * 1000 + mode;
    if (score > bestScore) { bestScore = score; best = c; }
  }
  return best;
}

function countOutsideQuotes(line, c) {
  let n = 0;
  let q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') q = !q;
    else if (ch === c && !q) n++;
  }
  return n;
}

function parseCSV(text, delimiter) {
  let s = String(text == null ? '' : text);
  if (s.charCodeAt(0) === 0xfeff) s = s.slice(1);
  const d = delimiter || detectDelimiter(s);
  const rows = [];
  let row = [];
  let field = '';
  let q = false;
  let i = 0;
  const n = s.length;
  while (i < n) {
    const ch = s[i];
    if (q) {
      if (ch === '"') {
        if (s[i + 1] === '"') { field += '"'; i += 2; continue; }
        q = false; i++; continue;
      }
      field += ch; i++; continue;
    }
    if (ch === '"' && field.trim() === '') { field = ''; q = true; i++; continue; }
    if (ch === d) { row.push(field); field = ''; i++; continue; }
    if (ch === '\r' || ch === '\n') {
      row.push(field); rows.push(row); row = []; field = '';
      if (ch === '\r' && s[i + 1] === '\n') i++;
      i++; continue;
    }
    field += ch; i++;
  }
  if (field !== '' || row.length) { row.push(field); rows.push(row); }
  return { rows: rows.map((r) => r.map((c) => c.trim())), delimiter: d };
}

function csvCell(v) {
  const s = v == null ? '' : String(v);
  return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

function toCSV(rows) { return rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n'; }

function isBlankRow(r) { return !r || r.every((c) => String(c == null ? '' : c).trim() === ''); }

function looksBinary(text) {
  const s = String(text || '').slice(0, 2000);
  if (!s.length) return false;
  let bad = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c === 0xfffd || (c < 32 && c !== 9 && c !== 10 && c !== 13)) bad++;
  }
  return bad / s.length > 0.05;
}

// ----- statistics -----------------------------------------------------------

// z for the service levels offered (the share of order cycles that should not run out).
const Z_TABLE = [[0.8, 0.8416], [0.85, 1.0364], [0.9, 1.2816], [0.95, 1.6449], [0.975, 1.96], [0.98, 2.0537],
  [0.99, 2.3263], [0.995, 2.5758]];

function zFor(level) {
  let best = Z_TABLE[0];
  for (const row of Z_TABLE) if (Math.abs(row[0] - level) < Math.abs(best[0] - level)) best = row;
  return best[1];
}

function normalCdf(x) { // Abramowitz and Stegun 7.1.26
  const sign = x < 0 ? -1 : 1;
  const a = Math.abs(x) / Math.SQRT2;
  const t = 1 / (1 + 0.3275911 * a);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a);
  return 0.5 * (1 + sign * y);
}
