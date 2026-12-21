/* ---------------------------------------------------------------------------
   Reading the small things on a statement: amounts (with their CR, DR, D and
   OD marks, brackets, trailing minus signs, pound signs and either 1,234.56 or
   1.234,56), dates in all the ways banks print them, and the period a
   statement covers. Money is kept in whole pence throughout so nothing drifts.
--------------------------------------------------------------------------- */

const MONTH_NAMES = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const MONTH_RE = '(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)';
CF.MONTH_RE = MONTH_RE;

function monthIndex(s) { return MONTH_NAMES.indexOf(s.slice(0, 3).toLowerCase()); }

const MINUS = '[-\\u2212\\u2013]';
const AMOUNT_UK = new RegExp('^(\\()?\\s*(' + MINUS + ')?\\s*(?:[\\u00a3$\\u20ac]|GBP|EUR|USD)?\\s*(' + MINUS + ')?\\s*(\\d{1,3}(?:,\\d{3})+|\\d+)\\.(\\d{2})\\s*(' + MINUS + ')?\\s*(\\))?\\s*(CR|DR|OD|D|C)?\\.?$', 'i');
const AMOUNT_EU = new RegExp('^(\\()?\\s*(' + MINUS + ')?\\s*(?:[\\u00a3$\\u20ac]|GBP|EUR|USD)?\\s*(' + MINUS + ')?\\s*(\\d{1,3}(?:[.\\s\\u00a0]\\d{3})+|\\d+),(\\d{2})\\s*(' + MINUS + ')?\\s*(\\))?\\s*(CR|DR|OD|D|C)?\\.?$', 'i');

/* Parses one amount. Returns { pence, neg, mark } or null. pence is the size;
   neg is true for a minus sign or brackets; mark is CR, DR or '' (D and OD
   count as DR, C as CR). */
CF.parseAmount = function (text, style) {
  if (!text) return null;
  const s = String(text).replace(/\s+/g, ' ').trim();
  if (!/\d/.test(s) || s.length > 32) return null;
  const re = style === 'eu' ? AMOUNT_EU : AMOUNT_UK;
  const m = re.exec(s);
  if (!m) return null;
  if (m[1] && !m[7]) return null;
  const whole = parseInt(m[4].replace(/[^0-9]/g, ''), 10);
  if (!isFinite(whole) || whole > 9999999999) return null;
  const pence = whole * 100 + parseInt(m[5], 10);
  let mark = (m[8] || '').toUpperCase();
  if (mark === 'D' || mark === 'OD') mark = 'DR';
  if (mark === 'C') mark = 'CR';
  return { pence, neg: !!(m[1] || m[2] || m[3] || m[6]), mark };
};

/* Which decimal style a document uses: 'uk' (1,234.56) or 'eu' (1.234,56). */
CF.decimalStyle = function (texts) {
  let uk = 0, eu = 0;
  for (const t0 of texts) {
    const t = String(t0).replace(/\s*(CR|DR|D|OD)$/i, '').replace(/^[(\-\u2212\u00a3$\u20ac]+|[)\-\u2212]+$/g, '');
    if (/^\d{1,3}(,\d{3})*\.\d{2}$|^\d+\.\d{2}$/.test(t)) uk++;
    else if (/^\d{1,3}([. \u00a0\u202f]\d{3})*,\d{2}$|^\d+,\d{2}$/.test(t)) eu++;
  }
  return eu > uk * 2 && eu > 3 ? 'eu' : 'uk';
};

/* Formats with thousands commas without depending on the locale data that
   some JavaScript engines leave out. */
CF.money = function (pence, opts) {
  opts = opts || {};
  const neg = pence < 0;
  const p = Math.abs(Math.round(pence));
  let whole = String(Math.floor(p / 100));
  if (!opts.plain) whole = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const s = whole + '.' + String(p % 100).padStart(2, '0');
  if (neg) return '-' + s;
  return (opts.plus && p ? '+' : '') + s;
};

/* ---- dates ------------------------------------------------------------- */

const DATE_PATTERNS = [
  // 01 Sep, 1 Sept 2026, 01-Sep-26, 01SEP26, 1st September 2026
  { re: new RegExp('^(\\d{1,2})(?:st|nd|rd|th)?[\\s\\-./]*' + MONTH_RE + '\\.?(?:[\\s\\-./,]*(\\d{4}|\\d{2}))?$', 'i'), f: function (m) { return { d: +m[1], m: monthIndex(m[2]) + 1, y: m[3] ? yr(m[3]) : null }; } },
  // Sep 01, September 1 2026, Sep 1, 2026
  { re: new RegExp('^' + MONTH_RE + '\\.?[\\s\\-./]*(\\d{1,2})(?:st|nd|rd|th)?(?:[\\s,]+(\\d{4}))?$', 'i'), f: function (m) { return { d: +m[2], m: monthIndex(m[1]) + 1, y: m[3] ? +m[3] : null, us: true }; } },
  // 2026-09-01
  { re: /^(\d{4})[-./](\d{1,2})[-./](\d{1,2})$/, f: function (m) { return { d: +m[3], m: +m[2], y: +m[1] }; } },
  // 01/09/2026, 1.9.26, 01-09-26
  { re: /^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})$/, f: function (m) { return { a: +m[1], b: +m[2], y: yr(m[3]), numeric: true }; } },
  // 01/09 (no year)
  { re: /^(\d{1,2})[/.](\d{1,2})$/, f: function (m) { return { a: +m[1], b: +m[2], y: null, numeric: true }; } }
];

function yr(s) {
  const n = parseInt(s, 10);
  if (s.length === 4) return n;
  return n > 70 ? 1900 + n : 2000 + n;
}

/* Parses a date cell. order is 'dmy' (UK, the default) or 'mdy' for numeric
   dates. Returns { d, m, y } with y possibly null, or null. */
CF.parseDate = function (text, order) {
  if (!text) return null;
  const s = String(text).trim().replace(/\s+/g, ' ');
  if (s.length > 24) return null;
  for (const p of DATE_PATTERNS) {
    const m = p.re.exec(s);
    if (!m) continue;
    const r = p.f(m);
    if (r.numeric) {
      const dmy = order !== 'mdy';
      r.d = dmy ? r.a : r.b;
      r.m = dmy ? r.b : r.a;
    }
    if (r.m < 1 || r.m > 12 || r.d < 1 || r.d > 31) return null;
    return { d: r.d, m: r.m, y: r.y };
  }
  return null;
};

/* Decides between day-first and month-first for numeric dates. */
CF.dateOrder = function (texts) {
  let dmy = 0, mdy = 0;
  for (const t of texts) {
    const m = /^(\d{1,2})[/.\-](\d{1,2})(?:[/.\-]\d{2,4})?$/.exec(String(t).trim());
    if (!m) continue;
    if (+m[1] > 12 && +m[2] <= 12) dmy++;
    if (+m[2] > 12 && +m[1] <= 12) mdy++;
  }
  return mdy > dmy ? 'mdy' : 'dmy';
};

CF.iso = function (y, m, d) {
  return String(y).padStart(4, '0') + '-' + String(m).padStart(2, '0') + '-' + String(d).padStart(2, '0');
};

CF.dayNumber = function (iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  if (!m) return NaN;
  return Math.round(Date.UTC(+m[1], +m[2] - 1, +m[3]) / 86400000);
};

CF.fromDayNumber = function (n) {
  const d = new Date(n * 86400000);
  return CF.iso(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate());
};

CF.validDate = function (y, m, d) {
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
};

const LONG_DATE = '(\\d{1,2}(?:st|nd|rd|th)?\\s+' + MONTH_RE + '\\.?(?:,?\\s+\\d{4})?|' + MONTH_RE + '\\.?\\s+\\d{1,2}(?:st|nd|rd|th)?,?(?:\\s+\\d{4})?|\\d{1,2}[/.\\-]\\d{1,2}[/.\\-]\\d{2,4}|\\d{4}-\\d{2}-\\d{2})';

/* Finds the period a statement covers in its words. Returns { start, end,
   how } with ISO dates, or null. */
CF.findPeriod = function (text, order) {
  const t = text.replace(/\s+/g, ' ');
  const range = new RegExp('(?:from\\s+|period[:\\s]+|between\\s+)?' + LONG_DATE + '\\s*(?:to|until|-|\\u2013|and)\\s*' + LONG_DATE, 'ig');
  let m;
  const found = [];
  while ((m = range.exec(t))) {
    const a = CF.parseDate(m[1].replace(/,/g, ''), order), b = CF.parseDate(m[4].replace(/,/g, ''), order);
    if (!a || !b) continue;
    if (b.y === null) continue;
    if (a.y === null) a.y = a.m > b.m || (a.m === b.m && a.d > b.d) ? b.y - 1 : b.y;
    if (!CF.validDate(a.y, a.m, a.d) || !CF.validDate(b.y, b.m, b.d)) continue;
    const s = CF.iso(a.y, a.m, a.d), e = CF.iso(b.y, b.m, b.d);
    const span = CF.dayNumber(e) - CF.dayNumber(s);
    if (span < 0 || span > 400) continue;
    found.push({ start: s, end: e, how: 'range', span });
  }
  if (found.length) return found[0];
  const single = new RegExp('(?:statement date|statement as at|as at|date of statement|statement issued|closing date)[:\\s]+' + LONG_DATE, 'i');
  m = single.exec(t);
  if (m) {
    const b = CF.parseDate(m[1].replace(/,/g, ''), order);
    if (b && b.y !== null && CF.validDate(b.y, b.m, b.d)) return { start: null, end: CF.iso(b.y, b.m, b.d), how: 'statement date' };
  }
  return null;
};

/* Gives a year to a row date that was printed without one, using the
   statement period (or the latest date seen) as the anchor. */
CF.placeYear = function (p, period, anchor) {
  if (p.y !== null) return p.y;
  const end = period && period.end ? period.end : anchor;
  if (!end) return null;
  const ey = +end.slice(0, 4);
  const endN = CF.dayNumber(end);
  for (const y of [ey, ey - 1, ey + 1]) {
    if (!CF.validDate(y, p.m, p.d)) continue;
    const n = CF.dayNumber(CF.iso(y, p.m, p.d));
    const startN = period && period.start ? CF.dayNumber(period.start) : endN - 62;
    if (n >= startN - 40 && n <= endN + 10) return y;
  }
  return ey;
};
