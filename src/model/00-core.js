// ---------------------------------------------------------------------------
// Core helpers: calendar arithmetic on plain day numbers, text decoding,
// hashing for stable event IDs. Nothing here touches the page.
// ---------------------------------------------------------------------------

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
  'August', 'September', 'October', 'November', 'December'];
const MON3 = MONTHS.map(function (m) { return m.slice(0, 3); });
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const WD3 = WEEKDAYS.map(function (w) { return w.slice(0, 3); });

function pad2(n) { return (n < 10 ? '0' : '') + n; }
function pad4(n) { return ('000' + n).slice(-4); }

// Days since 1970-01-01 for a proleptic Gregorian date (Howard Hinnant's algorithm).
function dayNum(y, m, d) {
  y -= m <= 2 ? 1 : 0;
  const era = Math.floor(y / 400);
  const yoe = y - era * 400;
  const mp = (m + 9) % 12;
  const doy = Math.floor((153 * mp + 2) / 5) + d - 1;
  const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy;
  return era * 146097 + doe - 719468;
}

function fromDayNum(z) {
  z += 719468;
  const era = Math.floor(z / 146097);
  const doe = z - era * 146097;
  const yoe = Math.floor((doe - Math.floor(doe / 1460) + Math.floor(doe / 36524) - Math.floor(doe / 146096)) / 365);
  const y = yoe + era * 400;
  const doy = doe - (365 * yoe + Math.floor(yoe / 4) - Math.floor(yoe / 100));
  const mp = Math.floor((5 * doy + 2) / 153);
  const d = doy - Math.floor((153 * mp + 2) / 5) + 1;
  const m = mp < 10 ? mp + 3 : mp - 9;
  return { y: m <= 2 ? y + 1 : y, m: m, d: d };
}

// 0 = Monday ... 6 = Sunday
function weekday(dn) { return ((dn % 7) + 7 + 3) % 7; }
function isLeap(y) { return (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0; }
function daysInMonth(y, m) { return [31, isLeap(y) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]; }
function validDate(y, m, d) { return m >= 1 && m <= 12 && d >= 1 && d <= daysInMonth(y, m); }
function mondayOf(dn) { return dn - weekday(dn); }

// The nth (1..5) or last (-1) given weekday (0=Mon) of a month.
function nthWeekday(y, m, wd, n) {
  if (n > 0) {
    const first = dayNum(y, m, 1);
    return first + ((wd - weekday(first) + 7) % 7) + (n - 1) * 7;
  }
  const last = dayNum(y, m, daysInMonth(y, m));
  return last - ((weekday(last) - wd + 7) % 7) + (n + 1) * 7;
}

function isoDate(dn) { const p = fromDayNum(dn); return pad4(p.y) + '-' + pad2(p.m) + '-' + pad2(p.d); }
function ukDate(dn) { const p = fromDayNum(dn); return pad2(p.d) + '/' + pad2(p.m) + '/' + pad4(p.y); }
function usDate(dn) { const p = fromDayNum(dn); return pad2(p.m) + '/' + pad2(p.d) + '/' + pad4(p.y); }
function hm(min) { return pad2(Math.floor(min / 60)) + ':' + pad2(min % 60); }
function hm12(min) {
  const h = Math.floor(min / 60), mi = min % 60;
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return h12 + ':' + pad2(mi) + (h < 12 ? ' AM' : ' PM');
}
// "Mon 4 Jan" and "Mon 4 Jan 2027"
function shortDate(dn, withYear) {
  const p = fromDayNum(dn);
  return WD3[weekday(dn)] + ' ' + p.d + ' ' + MON3[p.m - 1] + (withYear ? ' ' + p.y : '');
}
function longDate(dn) {
  const p = fromDayNum(dn);
  return WEEKDAYS[weekday(dn)] + ' ' + p.d + ' ' + MONTHS[p.m - 1] + ' ' + p.y;
}
// A short, friendly time: 07:00 stays 07:00 so columns line up.
function timeRange(ev) {
  if (ev.allDay) return 'all day';
  let s = hm(ev.start);
  if (ev.end != null) s += '\u2013' + hm(ev.end) + (ev.endDay > ev.day ? ' (next day)' : '');
  return s;
}
function durationMinutes(ev) {
  if (ev.allDay || ev.end == null) return 0;
  return (ev.endDay - ev.day) * 1440 + ev.end - ev.start;
}
function hoursText(min) {
  const total = Math.round(min);
  const h = Math.floor(total / 60), m = total % 60;
  if (!m) return h + (h === 1 ? ' hour' : ' hours');
  if (!h) return m + (m === 1 ? ' minute' : ' minutes');
  if (m === 30) return h + '\u00bd hours';
  return h + 'h ' + pad2(m) + 'm';
}
function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }

// Display text keeps its own dashes and quotes; only spacing is tidied.
function tidy(s) { return String(s == null ? '' : s).replace(/[\u00a0\u2000-\u200b\u202f\u205f\u3000]/g, ' ').replace(/\s+/g, ' ').trim(); }
// Text for reading: dashes become hyphens so "7\u20133" reads like "7-3".
function clean(s) {
  return String(s == null ? '' : s).replace(/\u00a0/g, ' ').replace(/[\u2000-\u200b\u202f\u205f\u3000]/g, ' ')
    .replace(/[\u2010-\u2015\u2212]/g, '-').replace(/\s+/g, ' ').trim();
}
function lower(s) { return clean(s).toLowerCase(); }

// 32-bit FNV-1a, twice with different seeds, as 13 base-36 characters: stable IDs.
function hashText(s) {
  let h1 = 0x811c9dc5, h2 = 0x01000193 ^ 0x5bd1e995;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ c, 0x01000193) >>> 0;
    h2 = (h2 ^ (h2 >>> 15)) >>> 0;
  }
  return (h1.toString(36) + '000000').slice(0, 7) + (h2.toString(36) + '000000').slice(0, 6);
}

function slug(s) {
  const t = clean(s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return t.slice(0, 60).replace(/-+$/, '') || 'calendar';
}

// ---------------------------------------------------------------------------
// Bytes to text. Files arrive as UTF-8, UTF-8 with a byte order mark, UTF-16
// (Excel's "Unicode text") or an old Windows code page.
// ---------------------------------------------------------------------------
const CP1252 = [0x20ac, 0, 0x201a, 0x0192, 0x201e, 0x2026, 0x2020, 0x2021, 0x02c6, 0x2030, 0x0160, 0x2039, 0x0152, 0, 0x017d, 0,
  0, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x02dc, 0x2122, 0x0161, 0x203a, 0x0153, 0, 0x017e, 0x0178];

function utf8Decode(b, start) {
  let out = '', i = start || 0;
  const n = b.length;
  const parts = [];
  while (i < n) {
    const c = b[i];
    let cp;
    if (c < 0x80) { cp = c; i += 1; }
    else if (c >= 0xc2 && c < 0xe0 && i + 1 < n) { cp = ((c & 0x1f) << 6) | (b[i + 1] & 0x3f); i += 2; }
    else if (c >= 0xe0 && c < 0xf0 && i + 2 < n) { cp = ((c & 0x0f) << 12) | ((b[i + 1] & 0x3f) << 6) | (b[i + 2] & 0x3f); i += 3; }
    else if (c >= 0xf0 && c < 0xf5 && i + 3 < n) {
      cp = ((c & 0x07) << 18) | ((b[i + 1] & 0x3f) << 12) | ((b[i + 2] & 0x3f) << 6) | (b[i + 3] & 0x3f); i += 4;
    } else { cp = 0xfffd; i += 1; }
    if (cp > 0xffff) { cp -= 0x10000; out += String.fromCharCode(0xd800 + (cp >> 10), 0xdc00 + (cp & 0x3ff)); }
    else out += String.fromCharCode(cp);
    if (out.length > 8192) { parts.push(out); out = ''; }
  }
  parts.push(out);
  return parts.join('');
}

function validUtf8(b, start) {
  let i = start || 0;
  const n = b.length;
  while (i < n) {
    const c = b[i];
    if (c < 0x80) { i++; continue; }
    let k;
    if (c >= 0xc2 && c < 0xe0) k = 1; else if (c >= 0xe0 && c < 0xf0) k = 2; else if (c >= 0xf0 && c < 0xf5) k = 3; else return false;
    for (let j = 1; j <= k; j++) { if (i + j >= n || (b[i + j] & 0xc0) !== 0x80) return false; }
    i += k + 1;
  }
  return true;
}

function utf16Decode(b, start, little) {
  const parts = [];
  let out = '';
  for (let i = start; i + 1 < b.length; i += 2) {
    out += String.fromCharCode(little ? b[i] | (b[i + 1] << 8) : (b[i] << 8) | b[i + 1]);
    if (out.length > 8192) { parts.push(out); out = ''; }
  }
  parts.push(out);
  return parts.join('');
}

function cp1252Decode(b) {
  const parts = [];
  let out = '';
  for (let i = 0; i < b.length; i++) {
    const c = b[i];
    out += String.fromCharCode(c >= 0x80 && c < 0xa0 ? (CP1252[c - 0x80] || c) : c);
    if (out.length > 8192) { parts.push(out); out = ''; }
  }
  parts.push(out);
  return parts.join('');
}

// Returns { text, encoding }.
function decodeText(bytes) {
  const b = bytes;
  if (b.length >= 3 && b[0] === 0xef && b[1] === 0xbb && b[2] === 0xbf) return { text: utf8Decode(b, 3), encoding: 'UTF-8 (with byte order mark)' };
  if (b.length >= 2 && b[0] === 0xff && b[1] === 0xfe) return { text: utf16Decode(b, 2, true), encoding: 'UTF-16' };
  if (b.length >= 2 && b[0] === 0xfe && b[1] === 0xff) return { text: utf16Decode(b, 2, false), encoding: 'UTF-16' };
  // UTF-16 without a mark: every other byte zero in the first stretch.
  let zeroOdd = 0, zeroEven = 0;
  const probe = Math.min(b.length, 400);
  for (let i = 0; i < probe; i++) if (b[i] === 0) { if (i % 2) zeroOdd++; else zeroEven++; }
  if (probe > 8 && zeroOdd > probe / 4 && zeroEven < probe / 50) return { text: utf16Decode(b, 0, true), encoding: 'UTF-16' };
  if (probe > 8 && zeroEven > probe / 4 && zeroOdd < probe / 50) return { text: utf16Decode(b, 0, false), encoding: 'UTF-16' };
  if (validUtf8(b, 0)) return { text: utf8Decode(b, 0), encoding: 'UTF-8' };
  return { text: cp1252Decode(b), encoding: 'Windows-1252 (an older Windows code page)' };
}

function utf8Encode(s) {
  const out = [];
  for (let i = 0; i < s.length; i++) {
    let c = s.charCodeAt(i);
    if (c >= 0xd800 && c < 0xdc00 && i + 1 < s.length) {
      const c2 = s.charCodeAt(i + 1);
      if (c2 >= 0xdc00 && c2 < 0xe000) { c = 0x10000 + ((c - 0xd800) << 10) + (c2 - 0xdc00); i++; }
    }
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  return Uint8Array.from(out);
}

function base64Encode(bytes) {
  const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  let out = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i], b = i + 1 < bytes.length ? bytes[i + 1] : 0, c = i + 2 < bytes.length ? bytes[i + 2] : 0;
    out += A[a >> 2] + A[((a & 3) << 4) | (b >> 4)] + (i + 1 < bytes.length ? A[((b & 15) << 2) | (c >> 6)] : '=') + (i + 2 < bytes.length ? A[c & 63] : '=');
  }
  return out;
}
function base64Decode(s) {
  const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  const clean64 = s.replace(/[^A-Za-z0-9+/]/g, '');
  const out = new Uint8Array(Math.floor(clean64.length * 3 / 4));
  let bits = 0, acc = 0, j = 0;
  for (let i = 0; i < clean64.length; i++) {
    acc = (acc << 6) | A.indexOf(clean64[i]); bits += 6;
    if (bits >= 8) { bits -= 8; out[j++] = (acc >> bits) & 0xff; }
  }
  return out.slice(0, j);
}

function fileExt(name) { const m = /\.([a-z0-9]+)$/i.exec(name || ''); return m ? m[1].toLowerCase() : ''; }
function baseName(name) { return String(name || '').replace(/^.*[\\/]/, ''); }
function stem(name) { return baseName(name).replace(/\.[a-z0-9]+$/i, ''); }

M.util = { dayNum, fromDayNum, weekday, isLeap, daysInMonth, validDate, mondayOf, nthWeekday, isoDate, ukDate, usDate,
  hm, hm12, shortDate, longDate, timeRange, durationMinutes, hoursText, plural, clean, tidy, lower, hashText, slug,
  decodeText, utf8Encode, utf8Decode, base64Encode, base64Decode, fileExt, baseName, stem, MONTHS, WEEKDAYS, WD3, MON3 };
