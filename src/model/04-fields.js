// ---------------------------------------------------------------- dates

const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

function validDate(y, m, d) {
  if (!(m >= 1 && m <= 12 && d >= 1 && d <= 31 && y >= 1000 && y <= 9999)) return false;
  const dim = [31, (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0 ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1];
  return d <= dim;
}
function monthIndex(word) {
  const w = word.toLowerCase().replace(/\.$/, '');
  if (w.length < 3) return 0;
  const i = MONTHS.findIndex((m) => m.startsWith(w) || (w === 'sept' && m === 'september'));
  return i + 1;
}

// Read a date written the ways spreadsheets and forms write them. Day-first
// unless order is 'mdy'. Returns { y, m, d, H, M, S } or null.
function parseDate(s, order) {
  s = String(s || '').trim();
  if (!s || s.length > 40) return null;
  let m, t = { H: 0, M: 0, S: 0 }, hasTime = false;
  const timeRe = /[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(am|pm)?(?:\s*(?:Z|[+-]\d{2}:?\d{2}|GMT|BST|UTC))?$/i;
  const tm = timeRe.exec(s);
  if (tm) {
    let H = +tm[1];
    if (tm[4]) { if (/pm/i.test(tm[4]) && H < 12) H += 12; if (/am/i.test(tm[4]) && H === 12) H = 0; }
    t = { H, M: +tm[2], S: +(tm[3] || 0) };
    hasTime = true;
    s = s.slice(0, tm.index).trim();
  }
  let y, mo, d;
  if ((m = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(s))) { y = +m[1]; mo = +m[2]; d = +m[3]; }
  else if ((m = /^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})$/.exec(s))) {
    const a = +m[1], b = +m[2];
    y = m[3].length === 2 ? 2000 + +m[3] : +m[3];
    if (order === 'mdy') { mo = a; d = b; } else { d = a; mo = b; }
    if (mo > 12 && d <= 12) { const x = mo; mo = d; d = x; }
  } else if ((m = /^(?:[A-Za-z]+,?\s+)?(\d{1,2})(?:st|nd|rd|th)?(?:\s+of)?[\s\-]+([A-Za-z.]+)[\s\-,]+(\d{4})$/.exec(s))) {
    d = +m[1]; mo = monthIndex(m[2]); y = +m[3];
  } else if ((m = /^(?:[A-Za-z]+,?\s+)?([A-Za-z.]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$/.exec(s))) {
    mo = monthIndex(m[1]); d = +m[2]; y = +m[3];
  } else return null;
  if (!validDate(y, mo, d)) return null;
  return { y, m: mo, d, H: t.H, M: t.M, S: t.S, time: hasTime };
}

function weekday(dt) { return new Date(Date.UTC(dt.y, dt.m - 1, dt.d)).getUTCDay(); }

// Format a date with a Word-style picture such as d MMMM yyyy, dd/MM/yyyy or
// dddd d MMMM. When a picture has no hours, a lower-case m means month too.
function formatDate(dt, picture) {
  // DD/MM/YYYY in capitals means the same as dd/MM/yyyy
  picture = picture.replace(/'[^']*'|"[^"]*"|[DY]/g, (t) => (t.length === 1 ? t.toLowerCase() : t));
  const hasHours = /[hH]/.test(picture.replace(/'[^']*'|"[^"]*"/g, ''));
  const pad = (n, w) => String(n).padStart(w, '0');
  const out = [];
  const re = /'[^']*'|"[^"]*"|dddd|ddd|dd|d|MMMM|MMM|MM|M|mmmm|mmm|yyyy|yy|HH|H|hh|h|mm|m|ss|s|AM\/PM|am\/pm|[\s\S]/g;
  let mt;
  while ((mt = re.exec(picture))) {
    const tok = mt[0];
    const monthTok = hasHours ? null : { mmmm: 'MMMM', mmm: 'MMM', mm: 'MM', m: 'M' }[tok];
    switch (monthTok || tok) {
      case 'dddd': out.push(DAYS[weekday(dt)]); break;
      case 'ddd': out.push(DAYS[weekday(dt)].slice(0, 3)); break;
      case 'dd': out.push(pad(dt.d, 2)); break;
      case 'd': out.push(String(dt.d)); break;
      case 'MMMM': out.push(MONTHS[dt.m - 1][0].toUpperCase() + MONTHS[dt.m - 1].slice(1)); break;
      case 'MMM': out.push(MONTHS[dt.m - 1][0].toUpperCase() + MONTHS[dt.m - 1].slice(1, 3)); break;
      case 'MM': out.push(pad(dt.m, 2)); break;
      case 'M': out.push(String(dt.m)); break;
      case 'yyyy': out.push(String(dt.y)); break;
      case 'yy': out.push(pad(dt.y % 100, 2)); break;
      case 'HH': out.push(pad(dt.H, 2)); break;
      case 'H': out.push(String(dt.H)); break;
      case 'hh': out.push(pad(dt.H % 12 || 12, 2)); break;
      case 'h': out.push(String(dt.H % 12 || 12)); break;
      case 'mm': out.push(pad(dt.M, 2)); break;
      case 'm': out.push(String(dt.M)); break;
      case 'ss': out.push(pad(dt.S, 2)); break;
      case 's': out.push(String(dt.S)); break;
      case 'AM/PM': out.push(dt.H < 12 ? 'AM' : 'PM'); break;
      case 'am/pm': out.push(dt.H < 12 ? 'am' : 'pm'); break;
      default: out.push(/^['"]/.test(tok) ? tok.slice(1, -1) : tok);
    }
  }
  return out.join('');
}

// ---------------------------------------------------------------- numbers

function parseNumber(s) {
  let v = String(s || '').trim().replace(/[£$€¥\u00A0]|GBP|EUR|USD|CZK|Kč/gi, '').replace(/\s+/g, '');
  if (!v) return null;
  if (/%$/.test(v)) { const n = parseNumber(v.slice(0, -1)); return n === null ? null : n / 100; }
  let neg = false;
  if (/^\(.*\)$/.test(v)) { neg = true; v = v.slice(1, -1); }
  if (/^-/.test(v)) { neg = true; v = v.slice(1); }
  if (/^\d{1,3}(\.\d{3}){2,}$/.test(v) || /^\d{1,3}(\.\d{3})+,\d+$/.test(v) || /^\d+,\d{1,2}$/.test(v)) v = v.replace(/\./g, '').replace(',', '.');
  else v = v.replace(/,/g, '');
  if (!/^\d*\.?\d+$/.test(v)) return null;
  const n = parseFloat(v);
  return neg ? -n : n;
}

function roundHalfAway(n, places) {
  const f = Math.pow(10, places);
  const x = Math.abs(n) * f;
  const r = Math.round(x + 1e-9) / f;
  return n < 0 ? -r : r;
}

// Format a number with a Word or Excel style picture: £#,##0.00, #,##0, 0.0%, 000.
function formatNumber(n, picture) {
  picture = picture.replace(/^["']|["']$/g, '');
  const m = /[#0][#0,]*(\.[#0]+)?/.exec(picture);
  if (!m) return String(n);
  const core = m[0];
  const prefix = picture.slice(0, m.index).replace(/'/g, '');
  let suffix = picture.slice(m.index + core.length).replace(/'/g, '');
  let value = n;
  if (suffix.includes('%')) value = n * 100;
  const [intPat, decPat = ''] = core.split('.');
  const decimals = decPat.replace(/[^#0]/g, '').length;
  const minDec = decPat.replace(/[^0]/g, '').length;
  const group = intPat.includes(',');
  const minInt = intPat.replace(/[^0]/g, '').length;
  const rounded = roundHalfAway(value, decimals);
  let [ip, dp = ''] = Math.abs(rounded).toFixed(decimals).split('.');
  while (dp.length > minDec && dp.endsWith('0')) dp = dp.slice(0, -1);
  ip = ip.padStart(minInt, '0');
  if (ip === '' ) ip = minInt ? '0' : '';
  if (group) ip = ip.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const body = ip + (dp ? '.' + dp : '');
  return (rounded < 0 ? '-' : '') + prefix + body + suffix;
}

function ordinal(n) {
  const v = Math.abs(n) % 100;
  const s = v >= 11 && v <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[v % 10] || 'th');
  return n + s;
}

// ---------------------------------------------------------------- field references

// Placeholders people type into letters: {{Field}}, «Field», <<Field>> and
// [Field]. Square brackets only count when they name a column, because legal
// templates use them for blanks of their own.
const TYPED_FIELD = /\{\{\s*([^{}\u0002]+?)\s*\}\}|«\s*([^«»\u0002]+?)\s*»|<<\s*([^<>\u0002]+?)\s*>>|\[\s*([A-Za-z][A-Za-z '’\-]{0,40}?)\s*\]/g;

function parseTypedField(inner, syntax) {
  let name = inner, format = '', fallback = '';
  const bar = name.indexOf('|');
  if (bar >= 0) { fallback = name.slice(bar + 1).trim(); name = name.slice(0, bar); }
  const colon = name.indexOf(':');
  if (colon >= 0) { format = name.slice(colon + 1).trim(); name = name.slice(0, colon); }
  name = name.replace(/\s+/g, ' ').trim();
  if (/^each row$/i.test(name)) name = 'each';
  return { name, key: fieldKey(name), format, fallback, syntax };
}

function fieldKey(name) {
  // a name made only of symbols, such as % or #, is its own key
  return normHeader(String(name).replace(/_/g, ' ')) || String(name).trim().toLowerCase();
}

const SYNONYMS = [
  ['first name', 'firstname', 'forename', 'given name', 'first', 'christian name', 'fname'],
  ['last name', 'lastname', 'surname', 'family name', 'last', 'lname'],
  ['full name', 'name', 'your name', 'participant', 'attendee', 'attendee name', 'contact name', 'display name', 'contact', 'recipient', 'person'],
  ['email', 'email address', 'e mail', 'e mail address', 'mail', 'email addr', 'emailaddress'],
  ['organisation', 'organization', 'company', 'company name', 'business', 'firm', 'organisation name', 'employer'],
  ['address 1', 'address line 1', 'address1', 'street', 'street address', 'address', 'line 1', 'addressline1'],
  ['address 2', 'address line 2', 'address2', 'line 2', 'addressline2'],
  ['town', 'city', 'town city', 'town or city', 'locality', 'post town'],
  ['county', 'state', 'region', 'province', 'state province'],
  ['postcode', 'post code', 'zip', 'zip code', 'postal code', 'zipcode'],
  ['country', 'country region', 'nation'],
  ['title', 'salutation', 'prefix', 'courtesy title'],
  ['team', 'team name', 'group', 'group name'],
  ['amount paid', 'total paid', 'paid', 'amount', 'price paid', 'order total'],
  ['dietary requirements', 'dietary', 'dietary needs', 'any dietary needs', 'any dietary requirements', 'diet', 'dietary notes'],
  ['meal choice', 'main course', 'meal', 'menu choice', 'main'],
  ['job title', 'role', 'position', 'job'],
  ['phone', 'mobile', 'phone number', 'telephone', 'mobile number', 'tel'],
];
const VIRTUAL = {
  today: ['today', 'date', 'todays date', 'merge date', 'date today', 'current date'],
  number: ['number', 'no', 'record number', 'record', 'certificate no', 'certificate number', 'ref', 'reference number', 'sequence', 'mergerec', 'mergeseq'],
  initials: ['initials'],
};
const COUNT_KEYS = ['count', 'how many', 'number of rows', 'number of items', 'rows', 'items'];
// Player name, Name on certificate: the person's name under a longer heading
const PERSON_NAME = /^(player|member|student|pupil|child|guest|customer|client|volunteer|speaker|judge|delegate|employee|candidate|applicant|winner|recipient|certificate|badge|attendee|participant|preferred|display) name$|^name (for|on|as)\b/;
const STOP = ['your', 'the', 'a', 'an', 'of', 'for', 'if', 'different', 'please', 'optional', 'on', 'to', 'be', 'used', 'as'];

function synonymGroup(key) {
  for (let i = 0; i < SYNONYMS.length; i++) if (SYNONYMS[i].includes(key)) return i;
  return -1;
}
function tokens(key) { return key.split(' ').filter((w) => w && !STOP.includes(w)); }

function matchScore(fieldName, columnName) {
  const a = fieldKey(fieldName), b = fieldKey(columnName);
  if (!a || !b) return 0;
  if (a === b) return 1;
  const ga = synonymGroup(a);
  // the buyer's details are second best to the person's own
  const less = BUYER.test(b) && !BUYER.test(a) ? 0.7 : 1;
  const gb = synonymGroup(personHeader(b)), whole = synonymGroup(b);
  if (ga >= 0 && ga === whole) return 0.9;
  if (ga >= 0 && ga === gb) return 0.88 * less;
  if (ga >= 0 && gb >= 0) return 0; // First name and Name share a word, not a meaning
  if (b.startsWith(a + ' ') || a.startsWith(b + ' ')) return 0.85;
  const ta = tokens(a), tb = tokens(b);
  if (!ta.length || !tb.length) return 0;
  const shared = ta.filter((w) => tb.includes(w));
  if (shared.length === 1 && shared[0] === 'name') return 0;
  const inter = shared.length;
  const j = inter / (new Set(ta.concat(tb))).size;
  return j >= 0.5 ? (0.6 + 0.3 * j) * less : 0;
}

function virtualKind(key) {
  for (const k of Object.keys(VIRTUAL)) if (VIRTUAL[k].includes(key)) return k;
  return null;
}

// Decide which column fills each field. Overrides chosen by the user win;
// then exact names, then the usual other names for the same thing, then a
// close match; then values the page can work out (a first name from a full
// name, today's date, a running number).
function matchFields(fieldNames, list, overrides) {
  overrides = overrides || {};
  const roles = roleColumns(list);
  const mapping = Object.create(null);
  for (const name of fieldNames) {
    const key = fieldKey(name);
    if (mapping[key]) continue;
    if (Object.prototype.hasOwnProperty.call(overrides, key)) { mapping[key] = Object.assign({ field: name, how: 'chosen' }, overrides[key]); continue; }
    let best = null, bestScore = 0;
    for (const col of list.columns) {
      const s = matchScore(name, col.name);
      if (s > bestScore) { best = col; bestScore = s; }
    }
    const vk = virtualKind(key);
    const worked = /^(total|sum)( of)? /.test(key) || COUNT_KEYS.includes(key);
    if (best && bestScore >= 0.6 && !((vk || worked) && bestScore < 0.9)) {
      const m = { field: name, column: best.name, how: bestScore === 1 ? 'same name' : bestScore >= 0.85 ? 'same meaning' : 'similar name', score: bestScore };
      // "Name for your certificate (if different)": fall back to the full name
      if (/\b(if different|if not|preferred|optional|nickname|known as)\b/.test(fieldKey(best.name)) || /if different|preferred/i.test(best.name)) {
        const fallbackCol = best.kind === 'name' || /name/i.test(best.name) ? (roles.full || null) : null;
        if (fallbackCol && fallbackCol !== best.name) { m.orColumn = fallbackCol; m.how += ', or the full name when blank'; }
      }
      mapping[key] = m;
      continue;
    }
    const sum = /^(?:total|sum)(?: of)? (.+)$/.exec(key);
    if (sum) {
      const col = list.columns.map((c) => ({ c, s: matchScore(sum[1], c.name) })).sort((a, b) => b.s - a.s)[0];
      if (col && col.s >= 0.85) { mapping[key] = { field: name, derive: 'sum', from: col.c.name, how: `${col.c.name} added up over their rows` }; continue; }
    }
    if (COUNT_KEYS.includes(key)) { mapping[key] = { field: name, derive: 'count', how: 'how many rows they have' }; continue; }
    const group = synonymGroup(key);
    if (group === 0 && roles.full) mapping[key] = { field: name, derive: 'first-word', from: roles.full, how: `first word of ${roles.full}` };
    else if (group === 1 && roles.full) mapping[key] = { field: name, derive: 'last-word', from: roles.full, how: `last word of ${roles.full}` };
    else if (group === 2 && roles.first) mapping[key] = { field: name, derive: 'join-name', how: [roles.first, roles.last].filter(Boolean).join(' and ') };
    else if ((group === 2 || PERSON_NAME.test(key)) && roles.full) mapping[key] = { field: name, column: roles.full, how: 'the column with people’s names', score: 0.8 };
    else if (vk === 'today') mapping[key] = { field: name, derive: 'today', how: 'the date of the run' };
    else if (vk === 'number') mapping[key] = { field: name, derive: 'number', how: 'a running number, 1, 2, 3' };
    else if (vk === 'initials') mapping[key] = { field: name, derive: 'initials', from: roles.full, how: 'initials of the name' };
    else mapping[key] = { field: name, column: null, how: 'no column matches' };
  }
  return mapping;
}

function firstWord(s) {
  const words = String(s || '').trim().split(/\s+/);
  const titles = /^(mr|mrs|ms|miss|mx|dr|prof|professor|sir|dame|rev|revd|ing|mgr|bc|judr|mudr)\.?$/i;
  while (words.length > 1 && titles.test(words[0])) words.shift();
  return words[0] || '';
}
function lastWord(s) {
  const words = String(s || '').trim().split(/\s+/).filter((w) => !/^(jr|sr|ii|iii|iv|phd|mba|obe|mbe)\.?,?$/i.test(w));
  return words.length > 1 ? words[words.length - 1] : '';
}
function initials(s) {
  return String(s || '').trim().split(/[\s-]+/).filter((w) => /^\p{Lu}/u.test(w) || /^\p{Ll}/u.test(w))
    .filter((w) => !PARTICLES.includes(w.toLowerCase())).map((w) => w[0].toUpperCase()).join('');
}

function applyCase(text, how) {
  const h = how.toLowerCase();
  if (h === 'upper') return text.toUpperCase();
  if (h === 'lower') return text.toLowerCase();
  if (h === 'caps' || h === 'title') return text.toLowerCase().replace(/(^|[\s\-'’])(\p{L})/gu, (m, a, b) => a + b.toUpperCase());
  if (h === 'firstcap') return text ? text[0].toUpperCase() + text.slice(1) : text;
  return text;
}

// Apply a format written in a typed placeholder ({{Score:0.0}}, {{Date:d MMMM}},
// {{Name:upper}}, {{Name:first}}) or taken from a Word field's switches.
function formatValue(raw, format, opts) {
  opts = opts || {};
  let v = raw == null ? '' : String(raw);
  if (!format || v === '') return v;
  const f = format.trim();
  const lower = f.toLowerCase();
  if (['upper', 'lower', 'caps', 'title', 'firstcap'].includes(lower)) return applyCase(v, lower);
  if (lower === 'first') return firstWord(v);
  if (lower === 'last') return lastWord(v);
  if (lower === 'initials') return initials(v);
  if (lower === 'ordinal') { const n = parseNumber(v); return n === null ? v : ordinal(Math.round(n)); }
  if (/[dyDYMH]|mmmm|mmm/.test(f.replace(/'[^']*'/g, '')) && !/[#0]/.test(f)) {
    const d = parseDate(v, opts.dateOrder);
    return d ? formatDate(d, f) : v;
  }
  if (/[#0]/.test(f)) {
    const n = parseNumber(v);
    if (n !== null && /%\s*$/.test(v) && !f.includes('%')) return formatNumber(roundHalfAway(n * 100, 6), f) + '%';
    return n === null ? v : formatNumber(n, f);
  }
  return v;
}

// The value one person gives a field, after its column, format and fallback.
// Add up a column over a person's rows, keeping its currency sign.
function sumColumn(rows, column) {
  let total = 0, any = false, sign = '', pence = false, percent = true;
  for (const r of rows) {
    const v = r[column] || '';
    const n = parseNumber(v);
    if (n === null) continue;
    any = true;
    total += n;
    const s = /[£$€]/.exec(v);
    if (s) sign = s[0];
    if (!/%\s*$/.test(v)) percent = false;
    if (n % 1) pence = true;
  }
  if (any && percent) return formatNumber(roundHalfAway(total * 100, 6), '0.##') + '%';
  return any ? formatNumber(total, `${sign}#,##0${sign || pence ? '.00' : ''}`) : '';
}

// row is one of a person's several rows, inside a repeated {{each}} line.
function resolveValue(ref, person, ctx, row) {
  if (ref.key === 'each') return { text: '', empty: true, usedFallback: false };
  const m = ctx.mapping[ref.key] || { column: null };
  let raw = '';
  if (m.fixed !== undefined && m.fixed !== null) raw = m.fixed;
  else if (m.column) raw = row ? row[m.column] || '' : person ? person.values[m.column] || '' : '';
  if (!raw && m.orColumn && person) raw = person.values[m.orColumn] || '';
  if (!raw && m.derive && person) {
    const roles = ctx.roles || {};
    if (m.derive === 'first-word') raw = firstWord(m.from ? person.values[m.from] : person.label);
    else if (m.derive === 'last-word') raw = lastWord(m.from ? person.values[m.from] : person.label);
    else if (m.derive === 'join-name') raw = [person.values[roles.first], person.values[roles.last]].filter(Boolean).join(' ');
    else if (m.derive === 'initials') raw = initials(m.from ? person.values[m.from] : person.label);
  }
  if (person && m.derive === 'sum') raw = sumColumn(person.rows || [person.values], m.from);
  if (person && m.derive === 'count') raw = String((person.rows || [person.values]).length);
  if (m.derive === 'today') raw = ctx.date;
  if (m.derive === 'number') raw = String(ctx.number || 1);
  const order = ctx.dateOrders && ctx.dateOrders[m.column];
  let text = formatValue(raw, ref.format, order ? { dateOrder: order } : ctx);
  if (ref.caseFmt) text = applyCase(text, ref.caseFmt);
  let usedFallback = false;
  if (!text && m.blank) { text = m.blank; usedFallback = true; }
  if (!text && ref.fallback) { text = ref.fallback; usedFallback = true; }
  return { text, empty: !text, usedFallback };
}
