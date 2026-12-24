// ---------------------------------------------------------------------------
// Reading the dates and times people actually write: "Sat 9th Jan", "04/01",
// "7-3", "KO 2.30pm", "10 till late", "TBC", Excel serials, weekday-only
// headings and years left off. Each reader says what it assumed.
// ---------------------------------------------------------------------------

const MONTH_WORDS = {};
MONTHS.forEach(function (m, i) {
  const l = m.toLowerCase();
  MONTH_WORDS[l] = i + 1; MONTH_WORDS[l.slice(0, 3)] = i + 1;
  if (l.length > 4) MONTH_WORDS[l.slice(0, 4)] = i + 1;
});
MONTH_WORDS.sept = 9;
const WD_WORDS = {};
WEEKDAYS.forEach(function (w, i) {
  const l = w.toLowerCase();
  WD_WORDS[l] = i; WD_WORDS[l.slice(0, 3)] = i; WD_WORDS[l.slice(0, 2)] = i;
});
WD_WORDS.tues = 1; WD_WORDS.weds = 2; WD_WORDS.thur = 3; WD_WORDS.thurs = 3; WD_WORDS.sa = 5; WD_WORDS.su = 6;
delete WD_WORDS.mo; delete WD_WORDS.we; delete WD_WORDS.th; delete WD_WORDS.fr; delete WD_WORDS.tu;
WD_WORDS.mo = 0; WD_WORDS.tu = 1; WD_WORDS.we = 2; WD_WORDS.th = 3; WD_WORDS.fr = 4;

const TBC_RE = /^(?:tbc|tba|tbd|t\.b\.c\.?|t\.b\.a\.?|to be (?:confirmed|arranged|decided)|time tbc|ko tbc|tbc ko|\?+|-)$/i;

function weekdayWord(s) {
  const w = lower(s).replace(/[.,:]$/, '');
  return Object.prototype.hasOwnProperty.call(WD_WORDS, w) && w.length >= 2 ? WD_WORDS[w] : null;
}
function monthWord(s) {
  const w = lower(s).replace(/[.,]$/, '');
  return Object.prototype.hasOwnProperty.call(MONTH_WORDS, w) ? MONTH_WORDS[w] : null;
}
function fullYear(y) {
  if (y == null) return null;
  y = +y;
  if (y < 100) return y < 70 ? 2000 + y : 1900 + y;
  return y;
}

// One time of day. Returns { min, half: 'am'|'pm'|null, exact: bool } or null.
// exact means the writer used a 24-hour form (07:00, 1930, 19:30).
function parseTime(s) {
  let t = lower(s).replace(/^(?:ko|k\.o\.?|kick[- ]?off|start(?:s)?|from|at|@|meet(?: at)?|doors(?: open)?|time)\s*:?\s*/, '')
    .replace(/\s*(?:ko|k\.o\.?|kick[- ]?off)$/, '').replace(/\s+/g, ' ').trim();
  if (!t) return null;
  if (/^(?:noon|midday|12 noon)$/.test(t)) return { min: 720, half: 'pm', exact: true };
  if (/^midnight$/.test(t)) return { min: 0, half: 'am', exact: true, midnight: true };
  let m = /^(\d{1,2})(?:\s*[:.h]\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|a|p)?$/.exec(t);
  if (m) {
    let h = +m[1];
    const mi = m[2] ? +m[2] : 0;
    if (mi > 59) return null;
    const half = m[3] ? (m[3][0] === 'a' ? 'am' : 'pm') : null;
    if (half) {
      if (h < 1 || h > 12) return null;
      if (half === 'am' && h === 12) h = 0;
      if (half === 'pm' && h !== 12) h += 12;
      return { min: h * 60 + mi, half: half, exact: true };
    }
    if (h > 24) return null;
    if (h === 24 && mi === 0) return { min: 1440, half: null, exact: true };
    if (h > 23) return null;
    // 07:00, 19:30 and 10:00 are 24-hour times; a bare 7 or 7:30 may be shorthand for 7pm
    const exact = h >= 13 || (m[1].length === 2 && m[1][0] === '0') || (m[2] != null && h === 0) || (m[1].length === 2 && m[2] != null && /[:h]/.test(t));
    return { min: h * 60 + mi, half: null, exact: exact, bare: !m[2] };
  }
  m = /^(\d{2})(\d{2})(?:\s*(?:hrs|h|hours))?$/.exec(t);
  if (m && +m[1] < 24 && +m[2] < 60) return { min: +m[1] * 60 + +m[2], half: null, exact: true };
  m = /^(\d{1,2})(\d{2})\s*(a\.?m\.?|p\.?m\.?)$/.exec(t);
  if (m && +m[2] < 60 && +m[1] >= 1 && +m[1] <= 12) {
    let h = +m[1] % 12;
    if (m[3][0] === 'p') h += 12;
    return { min: h * 60 + +m[2], half: m[3][0] === 'a' ? 'am' : 'pm', exact: true };
  }
  return null;
}

const OPEN_END_RE = /^(?:late|close|closing|finish|end|eod|lates|til close|till close)$/;

// A range of time: "7-3", "07:00-15:00", "9am - 5pm", "10 till 6", "6pm-late".
// Returns { start, end (minutes, may be > 1440 for next day), openEnd, notes[] } or null.
function parseTimeRange(s) {
  const t0 = lower(s).replace(/[\u2013\u2014]/g, '-').replace(/\s*(?:till|til|until|to|->|>)\s*/g, '-');
  const m = /^(.*?\d.*?|noon|midday|midnight)\s*-\s*(.+)$/.exec(t0);
  if (!m) return null;
  const a = parseTime(m[1]);
  if (!a) return null;
  const rawEnd = m[2].trim();
  if (OPEN_END_RE.test(rawEnd)) return { start: a.min, end: null, openEnd: true, notes: ['no finish time given'] };
  const b = parseTime(rawEnd);
  if (!b) return null;
  return settleRange(a, b);
}

function settleRange(a, b) {
  const notes = [];
  let start = a.min, end = b.min;
  if (b.midnight) end = 1440;
  if (!a.half && !a.exact && b.half) {
    // "9-5pm", "2-5pm", "10-2pm": start takes the end's half if it fits before it.
    const asPm = start % 720 + 720, asAm = start % 720;
    if (b.half === 'pm') start = asPm <= end ? asPm : asAm;
    else start = asAm;
  } else if (a.half && !b.half && !b.exact) {
    // "7pm-11" ends at 23:00; "11am-1" ends at 13:00
    if (end < 12 * 60 && end + 720 > start && (a.half === 'pm' || end <= start)) end += 720;
  } else if (!a.half && !b.half && !(a.exact && b.exact)) {
    // Shift shorthand with no am or pm: "7-3", "2-10", "9-5", "10-10".
    if (!a.exact && start < 6 * 60 && start + 720 < 24 * 60) { start += 720; notes.push('read ' + hm(a.min) + ' as ' + hm(start)); }
    if (!b.exact && end <= start && end < 720 && end + 720 > start) { end += 720; notes.push('finish read as ' + hm(end)); }
    else if (!b.exact && end === 720 && start >= 720) { end = 1440; notes.push('finish read as midnight'); }
  }
  if (end <= start) { end += 1440; notes.push('finishes the next day'); }
  if (end - start > 24 * 60) return null;
  return { start: start, end: end, openEnd: false, notes: notes };
}

function isTBC(s) { return TBC_RE.test(clean(s)); }

// "90 mins", "1h30", "1.5 hours", "2 hrs", "45m" -> minutes
function parseDuration(s) {
  const t = lower(s);
  let m = /^(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)$/.exec(t);
  if (m) return Math.round(+m[1] * 60);
  m = /^(\d+)\s*(m|min|mins|minute|minutes)$/.exec(t);
  if (m) return +m[1];
  m = /^(\d+)\s*h(?:rs?|ours?)?\s*(\d+)\s*(?:m|mins?|minutes?)?$/.exec(t);
  if (m) return +m[1] * 60 + +m[2];
  m = /^(\d+):(\d{2})$/.exec(t);
  if (m) return +m[1] * 60 + +m[2];
  return null;
}

// Strip ordinals and filler so "Saturday the 9th of January, 2027" reads simply.
function normDateText(s) {
  return lower(s).replace(/(\d)(st|nd|rd|th)\b/g, '$1').replace(/\bthe\b|\bof\b/g, ' ').replace(/,/g, ' ')
    .replace(/(\d)\s*([a-z])/g, '$1 $2').replace(/([a-z])(\d)/g, '$1 $2').replace(/\s+/g, ' ').trim();
}

// Read one date. Returns { y (may be null), m, d, wd (may be null), numeric, a, b, rest } or a
// weekday-only { wd, weekdayOnly: true } or null. order: 'dmy' or 'mdy' for 04/01-style dates.
function parseDate(s, order) {
  const raw = clean(s);
  if (!raw) return null;
  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[t ](.*))?$/i.exec(raw);
  if (m) {
    if (!validDate(+m[1], +m[2], +m[3])) return { invalid: true, y: +m[1], m: +m[2], d: +m[3], text: raw };
    return { y: +m[1], m: +m[2], d: +m[3], wd: null, numeric: false, rest: m[4] || '' };
  }
  m = /^(\d{4})(\d{2})(\d{2})$/.exec(raw);
  if (m && validDate(+m[1], +m[2], +m[3]) && +m[1] > 1990) return { y: +m[1], m: +m[2], d: +m[3], wd: null, numeric: false, rest: '' };
  const t = normDateText(raw);
  const words = t.split(' ');
  let wd = null;
  if (words.length && weekdayWord(words[0]) != null) { wd = weekdayWord(words[0]); words.shift(); }
  const restWords = words.join(' ');
  // numeric: 4/1, 04/01/2027, 4.1.27, 4-1-2027
  m = /^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2}|\d{4}))?(?:\s+(.*))?$/.exec(restWords);
  if (m) {
    const a = +m[1], b = +m[2];
    const y = m[3] ? fullYear(m[3]) : null;
    let d, mo;
    if (order === 'mdy') { mo = a; d = b; } else { d = a; mo = b; }
    if (mo > 12 && d <= 12) { const x = d; d = mo; mo = x; }
    if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
    if (y != null && !validDate(y, mo, d)) return { invalid: true, y: y, m: mo, d: d, wd: wd, text: raw };
    if (y == null && d > daysInMonth(2028, mo)) return { invalid: true, y: null, m: mo, d: d, wd: wd, text: raw };
    return { y: y, m: mo, d: d, wd: wd, numeric: true, a: a, b: b, rest: m[4] || '' };
  }
  // day month [year]: "4 jan 2027", "4-jan-27"
  m = /^(\d{1,2})[\s-]+([a-z]+)\.?(?:[\s-]+(\d{4}|\d{2}))?(?:\s+(.*))?$/.exec(restWords);
  if (m && monthWord(m[2])) {
    const mo = monthWord(m[2]), d = +m[1];
    let y = m[3] ? fullYear(m[3]) : null;
    let rest = m[4] || '';
    // "4 jan 19:30" must not read 19 as a year: only take a 2-digit year when nothing time-like follows
    if (m[3] && m[3].length === 2 && /^[:.]\d/.test(rest)) { y = null; rest = m[3] + rest; }
    if (y != null && !validDate(y, mo, d)) return { invalid: true, y: y, m: mo, d: d, wd: wd, text: raw };
    if (d < 1 || d > daysInMonth(y || 2028, mo)) return { invalid: true, y: y, m: mo, d: d, wd: wd, text: raw };
    return { y: y, m: mo, d: d, wd: wd, numeric: false, rest: rest };
  }
  // month day [year]: "jan 4 2027", "january 4"
  m = /^([a-z]+)\.?\s+(\d{1,2})(?:\s+(\d{4}))?(?:\s+(.*))?$/.exec(restWords);
  if (m && monthWord(m[1])) {
    const mo = monthWord(m[1]), d = +m[2], y = m[3] ? +m[3] : null;
    if (d < 1 || d > daysInMonth(y || 2028, mo)) return { invalid: true, y: y, m: mo, d: d, wd: wd, text: raw };
    return { y: y, m: mo, d: d, wd: wd, numeric: false, rest: m[4] || '' };
  }
  if (wd != null && (!restWords || /^\d{1,2}$/.test(restWords))) {
    return { wd: wd, weekdayOnly: true, dayOfMonth: restWords ? +restWords : null };
  }
  return null;
}

// For a column of numeric dates, decide day/month or month/day from the values.
function voteOrder(texts) {
  let dmy = 0, mdy = 0;
  texts.forEach(function (s) {
    // a whole date, never a time such as 7.30pm or a range such as 9-5
    const m = /^(?:[a-z]+\.?\s+)?(\d{1,2})([/.-])(\d{1,2})(?:\2(\d{2}|\d{4}))?$/i.exec(clean(s));
    if (!m || (m[2] !== '/' && !m[4])) return;
    const a = +m[1], b = +m[3];
    if (a > 12 && b <= 12) dmy++;
    if (b > 12 && a <= 12) mdy++;
  });
  if (mdy > dmy) return { order: 'mdy', sure: true };
  return { order: 'dmy', sure: dmy > 0 };
}

// Pick a year for a date written without one. ctx: { ref, prev } as day numbers.
function resolveYear(mo, d, wd, ctx) {
  const ref = ctx && ctx.ref != null ? ctx.ref : dayNum(2027, 1, 1);
  const refY = fromDayNum(ref).y;
  let cands = [refY - 1, refY, refY + 1].filter(function (y) { return validDate(y, mo, d); });
  // 29 February: the nearest leap years
  if (!cands.length) cands = [refY - 3, refY - 2, refY + 2, refY + 3].filter(function (y) { return validDate(y, mo, d); });
  if (!cands.length) return null;
  // first the year that keeps the dates running on in order; the day of the week only
  // decides between years that both fit, so a typo in the day cannot move a date a year
  const anchor = ctx && ctx.prev != null ? ctx.prev : ref - 45;
  const scored = cands.map(function (y) {
    const diff = dayNum(y, mo, d) - anchor;
    return { y: y, diff: diff, score: diff >= -7 ? diff : 400 - diff, wdOK: wd == null || weekday(dayNum(y, mo, d)) === wd };
  }).sort(function (a, b) { return a.score - b.score; });
  const best = scored[0];
  if (best.wdOK) return { y: best.y, byWeekday: false };
  const alt = scored.filter(function (c) { return c.wdOK && c.diff >= -7 && c.diff <= 200; })[0];
  if (alt) return { y: alt.y, byWeekday: true };
  return { y: best.y, byWeekday: false };
}

// "1-5, 7-11", "1,3,5", "wk 1-11", "weeks 1 to 10", "all" -> sorted array of week numbers
function parseWeeks(s, total) {
  const t0 = lower(s);
  if (/^(?:all|all weeks|every week|weekly)$/.test(t0)) { const o = []; for (let i = 1; i <= (total || 11); i++) o.push(i); return o; }
  const t = t0.replace(/\b(?:weeks?|wks?|w)\.?(?=\s|\d|$)/g, ' ').replace(/\s*(?:to|-|\u2013)\s*/g, '-').trim();
  if (!t) return null;
  if (/^(?:all|every week|weekly)$/.test(t)) { const o = []; for (let i = 1; i <= (total || 11); i++) o.push(i); return o; }
  if (/^odd$/.test(t) || /^even$/.test(t)) {
    const o = []; for (let i = t === 'odd' ? 1 : 2; i <= (total || 11); i += 2) o.push(i); return o;
  }
  const out = new Set();
  const parts = t.split(/[,;&+ ]+/).filter(Boolean);
  for (let i = 0; i < parts.length; i++) {
    let m = /^(\d{1,2})-(\d{1,2})$/.exec(parts[i]);
    if (m) { const a = +m[1], b = +m[2]; if (b < a || b - a > 60) return null; for (let k = a; k <= b; k++) out.add(k); continue; }
    m = /^(\d{1,2})$/.exec(parts[i]);
    if (m) { out.add(+m[1]); continue; }
    if (/^(?:and)$/.test(parts[i])) continue;
    return null;
  }
  return out.size ? Array.from(out).sort(function (a, b) { return a - b; }) : null;
}

// Week context written in a title row: "w/c 4 January 2027", "week commencing 04/01/27",
// "week beginning Mon 4 Jan", "week 1 begins 11 Jan 2027", "season 2026/27".
function findContext(texts, order) {
  const ctx = {};
  texts.forEach(function (s) {
    const t = lower(s);
    let m = /(?:w\/c|w\.c\.?|wc|week commencing|week beginning|week starting|w\/b|week of)\s*:?\s*(.+)$/.exec(t);
    if (m && ctx.weekStart == null) {
      const words = m[1].split(' ');
      for (let n = Math.min(words.length, 5); n >= 1; n--) {
        const p = parseDate(words.slice(0, n).join(' '), order);
        if (p && !p.invalid && p.m) { ctx.weekStart = p; ctx.weekText = s; break; }
      }
    }
    m = /week\s*1\s*(?:begins|starts|commences|is|=|:)?\s*(?:on\s*)?(.+)$/.exec(t);
    if (m && ctx.termStart == null) {
      const words = m[1].split(' ');
      for (let n = Math.min(words.length, 5); n >= 1; n--) {
        const p = parseDate(words.slice(0, n).join(' '), order);
        if (p && !p.invalid && p.m) { ctx.termStart = p; ctx.termText = s; break; }
      }
    }
    m = /(?:season|term|year)\s*(\d{4})\s*[/-]\s*(\d{2,4})\b/.exec(t) || /\b(20\d\d)\s*[/-]\s*(\d{2})\b/.exec(t);
    if (m && ctx.season == null && fullYear(m[2]) === +m[1] + 1) ctx.season = { from: +m[1], to: +m[1] + 1 };
    m = /\b(20\d\d)\b/.exec(t);
    if (m && ctx.year == null) ctx.year = +m[1];
  });
  return ctx;
}

M.parse = { parseTime, parseTimeRange, settleRange, isTBC, parseDuration, parseDate, voteOrder, resolveYear, parseWeeks, findContext, weekdayWord, monthWord, normDateText };
