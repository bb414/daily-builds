/* MODEL START */
/*
 * Final call: the model.
 * Reads programme pages, works out the deadline that binds, checks requirements,
 * plans referees, checks statements and writes the exports. Pure functions, no DOM,
 * so the same code runs in the browser and in Node.js (tests). The Python companion
 * mirrors this logic and the tests prove the two agree.
 */
var FinalCall = (function () {
  'use strict';

  var VERSION = 1;
  var DAY = 86400000;
  var MIN = 60000;

  // ------------------------------------------------------------------ small helpers
  function trim(s) { return String(s == null ? '' : s).replace(/^\s+|\s+$/g, ''); }
  function squash(s) { return trim(String(s == null ? '' : s).replace(/[ \t\u00a0\u2009\u202f]+/g, ' ')); }
  function lower(s) { return String(s == null ? '' : s).toLowerCase(); }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function pad4(n) { var s = String(n); while (s.length < 4) s = '0' + s; return s; }
  function isoDate(y, m, d) { return pad4(y) + '-' + pad2(m) + '-' + pad2(d); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function uniq(arr) { var out = []; for (var i = 0; i < arr.length; i++) if (out.indexOf(arr[i]) < 0) out.push(arr[i]); return out; }

  function hash(str) {
    // FNV-1a 32-bit over UTF-16 code units, as 8 hex digits (mirrored in Python).
    var h = 0x811c9dc5;
    str = String(str);
    for (var i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return ('0000000' + h.toString(16)).slice(-8);
  }

  var NUMBER_WORDS = { a: 1, an: 1, one: 1, single: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, twelve: 12 };
  function toNumber(s) {
    if (s == null) return null;
    var t = lower(trim(s)).replace(/,/g, '');
    if (Object.prototype.hasOwnProperty.call(NUMBER_WORDS, t)) return NUMBER_WORDS[t];
    var n = parseFloat(t);
    return isNaN(n) ? null : n;
  }

  // ------------------------------------------------------------------ calendar arithmetic
  function dayNumber(y, m, d) { return Math.floor(Date.UTC(y, m - 1, d) / DAY); }
  function fromDayNumber(n) {
    var t = new Date(n * DAY);
    return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
  }
  function weekday(y, m, d) { return new Date(Date.UTC(y, m - 1, d)).getUTCDay(); } // 0 Sunday
  function daysInMonth(y, m) { return new Date(Date.UTC(y, m, 0)).getUTCDate(); }
  function validDate(y, m, d) { return y >= 1900 && y <= 2200 && m >= 1 && m <= 12 && d >= 1 && d <= daysInMonth(y, m); }
  function nthSunday(y, m, n) { // n >= 1, or -1 for last
    if (n === -1) {
      var last = daysInMonth(y, m);
      return last - weekday(y, m, last);
    }
    var first = weekday(y, m, 1);
    return 1 + ((7 - first) % 7) + (n - 1) * 7;
  }

  // ------------------------------------------------------------------ time zones
  // A small built-in table (standard offset in minutes and a daylight-saving rule)
  // so deadlines convert the same way everywhere, with no dependency on the
  // browser's or the operating system's time-zone database.
  var ZONES = {
    'Europe/London': { std: 0, rule: 'EU', abbr: ['GMT', 'BST'], label: 'UK time (London)', country: 'United Kingdom' },
    'Europe/Dublin': { std: 0, rule: 'EU', abbr: ['GMT', 'IST'], label: 'Irish time (Dublin)', country: 'Ireland' },
    'Europe/Lisbon': { std: 0, rule: 'EU', abbr: ['WET', 'WEST'], label: 'Portugal (Lisbon)', country: 'Portugal' },
    'Europe/Paris': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Paris)', country: 'France' },
    'Europe/Berlin': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Berlin)', country: 'Germany' },
    'Europe/Amsterdam': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Amsterdam)', country: 'Netherlands' },
    'Europe/Zurich': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Swiss time (Zurich)', country: 'Switzerland' },
    'Europe/Prague': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Prague)', country: 'Czechia' },
    'Europe/Madrid': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Madrid)', country: 'Spain' },
    'Europe/Rome': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Rome)', country: 'Italy' },
    'Europe/Stockholm': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Stockholm)', country: 'Sweden' },
    'Europe/Warsaw': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Central European time (Warsaw)', country: 'Poland' },
    'Europe/Oslo': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Norway (Oslo)', country: 'Norway' },
    'Europe/Copenhagen': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Denmark (Copenhagen)', country: 'Denmark' },
    'Europe/Brussels': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Belgium (Brussels)', country: 'Belgium' },
    'Europe/Vienna': { std: 60, rule: 'EU', abbr: ['CET', 'CEST'], label: 'Austria (Vienna)', country: 'Austria' },
    'Europe/Helsinki': { std: 120, rule: 'EU', abbr: ['EET', 'EEST'], label: 'Eastern European time (Helsinki)', country: 'Finland' },
    'America/New_York': { std: -300, rule: 'US', abbr: ['EST', 'EDT'], label: 'Eastern time (New York)', country: null },
    'America/Toronto': { std: -300, rule: 'US', abbr: ['EST', 'EDT'], label: 'Eastern time (Toronto)', country: 'Canada' },
    'America/Chicago': { std: -360, rule: 'US', abbr: ['CST', 'CDT'], label: 'Central time (Chicago, Winnipeg)', country: null },
    'America/Denver': { std: -420, rule: 'US', abbr: ['MST', 'MDT'], label: 'Mountain time (Denver, Calgary)', country: null },
    'America/Los_Angeles': { std: -480, rule: 'US', abbr: ['PST', 'PDT'], label: 'Pacific time (Los Angeles, Vancouver)', country: null },
    'Asia/Singapore': { std: 480, rule: null, abbr: ['SGT', 'SGT'], label: 'Singapore time', country: 'Singapore' },
    'Asia/Hong_Kong': { std: 480, rule: null, abbr: ['HKT', 'HKT'], label: 'Hong Kong time', country: 'Hong Kong' },
    'Asia/Shanghai': { std: 480, rule: null, abbr: ['CST', 'CST'], label: 'China time (Shanghai)', country: 'China' },
    'Asia/Tokyo': { std: 540, rule: null, abbr: ['JST', 'JST'], label: 'Japan time (Tokyo)', country: 'Japan' },
    'Asia/Seoul': { std: 540, rule: null, abbr: ['KST', 'KST'], label: 'Korea time (Seoul)', country: 'South Korea' },
    'Asia/Kolkata': { std: 330, rule: null, abbr: ['IST', 'IST'], label: 'India time (Kolkata)', country: 'India' },
    'Asia/Dubai': { std: 240, rule: null, abbr: ['GST', 'GST'], label: 'Gulf time (Dubai)', country: 'United Arab Emirates' },
    'Australia/Sydney': { std: 600, rule: 'AU', abbr: ['AEST', 'AEDT'], label: 'Australian Eastern time (Sydney)', country: 'Australia' },
    'Pacific/Auckland': { std: 720, rule: 'NZ', abbr: ['NZST', 'NZDT'], label: 'New Zealand time (Auckland)', country: 'New Zealand' },
    'UTC': { std: 0, rule: null, abbr: ['UTC', 'UTC'], label: 'UTC', country: null },
    'GMT': { std: 0, rule: null, abbr: ['GMT', 'GMT'], label: 'GMT (no summer time)', country: null },
    'AoE': { std: -720, rule: null, abbr: ['AoE', 'AoE'], label: 'Anywhere on Earth (UTC-12)', country: null }
  };
  var ZONE_IDS = Object.keys(ZONES);

  function own(obj, k) { return Object.prototype.hasOwnProperty.call(obj, k); }
  function zoneInfo(id) {
    if (own(ZONES, id)) return ZONES[id];
    var m = /^UTC([+-])(\d{1,2})(?::(\d{2}))?$/.exec(String(id || ''));
    if (m) {
      var off = (parseInt(m[2], 10) * 60 + (m[3] ? parseInt(m[3], 10) : 0)) * (m[1] === '-' ? -1 : 1);
      return { std: off, rule: null, abbr: [id, id], label: id, country: null };
    }
    return null;
  }
  function fixedZoneId(sign, h, mi) {
    var hh = parseInt(h, 10), mm = mi ? parseInt(mi, 10) : 0;
    if (hh === 0 && mm === 0) return 'UTC';
    return 'UTC' + sign + hh + (mm ? ':' + pad2(mm) : '');
  }

  function dstActive(rule, std, ms) {
    if (!rule) return false;
    var y = new Date(ms).getUTCFullYear();
    var start, end;
    if (rule === 'EU') {
      start = Date.UTC(y, 2, nthSunday(y, 3, -1), 1, 0);
      end = Date.UTC(y, 9, nthSunday(y, 10, -1), 1, 0);
      return ms >= start && ms < end;
    }
    if (rule === 'US') {
      start = Date.UTC(y, 2, nthSunday(y, 3, 2), 2, 0) - std * MIN;
      end = Date.UTC(y, 10, nthSunday(y, 11, 1), 2, 0) - (std + 60) * MIN;
      return ms >= start && ms < end;
    }
    if (rule === 'AU') {
      end = Date.UTC(y, 3, nthSunday(y, 4, 1), 3, 0) - (std + 60) * MIN;
      start = Date.UTC(y, 9, nthSunday(y, 10, 1), 2, 0) - std * MIN;
      return ms < end || ms >= start;
    }
    if (rule === 'NZ') {
      end = Date.UTC(y, 3, nthSunday(y, 4, 1), 3, 0) - (std + 60) * MIN;
      start = Date.UTC(y, 8, nthSunday(y, 9, -1), 2, 0) - std * MIN;
      return ms < end || ms >= start;
    }
    return false;
  }

  function offsetAt(zone, ms) {
    var z = zoneInfo(zone) || ZONES.UTC;
    return z.std + (dstActive(z.rule, z.std, ms) ? 60 : 0);
  }
  function abbrAt(zone, ms) {
    var z = zoneInfo(zone) || ZONES.UTC;
    return z.abbr[dstActive(z.rule, z.std, ms) ? 1 : 0];
  }
  // A local time to an instant. In the hour that happens twice when clocks go back, the
  // earlier moment is used (the safe reading of a deadline). A time skipped when clocks
  // go forward is read with the offset from before the change.
  function localToUtc(zone, y, m, d, hh, mi) {
    var base = Date.UTC(y, m - 1, d, hh, mi);
    var z = zoneInfo(zone) || ZONES.UTC;
    var best = null;
    [z.std + 60, z.std].forEach(function (o) { var t = base - o * MIN; if (offsetAt(zone, t) === o && (best === null || t < best)) best = t; });
    return best !== null ? best : base - z.std * MIN;
  }
  function utcToLocal(zone, ms) {
    var off = offsetAt(zone, ms);
    var t = new Date(ms + off * MIN);
    return {
      y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate(),
      h: t.getUTCHours(), mi: t.getUTCMinutes(), dow: t.getUTCDay(),
      abbr: abbrAt(zone, ms), offset: off, zone: zone
    };
  }

  var DOW = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  function fmtDay(l, long) {
    var dow = DOW[weekday(l.y, l.m, l.d)];
    var mon = MONTHS[l.m - 1];
    if (long) return dow + ' ' + l.d + ' ' + mon + ' ' + l.y;
    return dow.slice(0, 3) + ' ' + l.d + ' ' + mon.slice(0, 3) + ' ' + l.y;
  }
  function fmtTime(l) { return pad2(l.h) + ':' + pad2(l.mi); }
  function fmtInstant(ms, zone, long) {
    var l = utcToLocal(zone, ms);
    return fmtDay(l, long) + ', ' + fmtTime(l) + ' ' + l.abbr;
  }
  function fmtLeft(ms) {
    if (ms <= 0) return 'closed';
    var days = Math.floor(ms / DAY);
    var hours = Math.floor((ms - days * DAY) / 3600000);
    if (days >= 14) return days + ' days';
    if (days >= 1) return days + (days === 1 ? ' day' : ' days') + (hours ? ' ' + hours + ' h' : '');
    var mins = Math.floor((ms - hours * 3600000) / MIN);
    if (hours >= 1) return hours + ' h ' + mins + ' min';
    return mins + ' min';
  }
  function dayDiff(a, b) { return dayNumber(b.y, b.m, b.d) - dayNumber(a.y, a.m, a.d); }

  // ------------------------------------------------------------------ text preparation
  var ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ndash: '-', mdash: '-', hellip: '...', rsquo: "'", lsquo: "'", rdquo: '"', ldquo: '"', pound: '\u00a3', euro: '\u20ac', eacute: '\u00e9', middot: '\u00b7', bull: '\u2022', shy: '', zwnj: '', zwj: '', times: 'x', deg: '\u00b0', copy: '(c)' };
  function decodeEntities(s) {
    return s.replace(/&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g, function (all, e) {
      if (e.charAt(0) === '#') {
        var code = e.charAt(1) === 'x' || e.charAt(1) === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
        if (!code || code > 0x10ffff) return '';
        if (code === 160) return ' ';
        return code > 0xffff ? String.fromCharCode(0xd800 + ((code - 0x10000) >> 10), 0xdc00 + ((code - 0x10000) & 0x3ff)) : String.fromCharCode(code);
      }
      var k = e.toLowerCase();
      return Object.prototype.hasOwnProperty.call(ENTITIES, k) ? ENTITIES[k] : all;
    });
  }
  function looksLikeHtml(s) { return /<(html|body|div|p|h[1-6]|table|li|span|section|article|br)\b/i.test(String(s).slice(0, 20000)); }
  function htmlMeta(html) {
    var out = { title: '', url: '' };
    var t = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(html);
    if (t) out.title = squash(decodeEntities(t[1].replace(/<[^>]+>/g, ' ')));
    var c = /<link[^>]+rel=["']?canonical["']?[^>]*>/i.exec(html);
    var h = c ? /href=["']([^"']+)["']/i.exec(c[0]) : null;
    if (!h) { var og = /<meta[^>]+property=["']og:url["'][^>]*>/i.exec(html); h = og ? /content=["']([^"']+)["']/i.exec(og[0]) : null; }
    if (h) out.url = trim(decodeEntities(h[1]));
    return out;
  }
  function htmlToText(html) {
    var s = String(html);
    s = s.replace(/<!--[\s\S]*?-->/g, ' ');
    s = s.replace(/<(script|style|noscript|svg|template|head|nav|footer)\b[\s\S]*?<\/\1\s*>/gi, ' ');
    s = s.replace(/<(td|th)\b[^>]*>/gi, ' | ');
    s = s.replace(/<br\s*\/?>/gi, '\n');
    s = s.replace(/<li\b[^>]*>/gi, '\n- ');
    // a definition list reads as "Label: value" on one line
    s = s.replace(/:?\s*<\/dt>\s*<dd\b[^>]*>/gi, ': ');
    s = s.replace(/<\/?(p|div|tr|h[1-6]|ul|ol|li|table|section|article|header|main|aside|dl|dt|dd|blockquote|form|fieldset|caption|figure|figcaption)\b[^>]*>/gi, '\n');
    s = s.replace(/<[^>]+>/g, ' ');
    s = decodeEntities(s);
    return s;
  }
  var JUNK_LINE = /^(skip to (main )?content|menu|search|home|close|back to top|share( this page)?|print|accept( all)?( cookies)?|reject( all)?|cookie settings|we use cookies.*|log ?in|sign ?in|apply now|open days?|contact us|breadcrumb.*|\|)$/i;
  function cleanText(raw) {
    var s = String(raw == null ? '' : raw).replace(/^\ufeff/, '').replace(/\r\n?/g, '\n');
    s = s.replace(/[\u2018\u2019\u2032]/g, "'").replace(/[\u201c\u201d\u2033]/g, '"');
    s = s.replace(/[\u2013\u2012\u2015\u2212]/g, '-').replace(/\u2014/g, '-').replace(/\u2026/g, '...');
    s = s.replace(/[\u00a0\u2009\u202f\u2007]/g, ' ').replace(/[\u200b\u00ad]/g, '');
    var lines = s.split('\n');
    var out = [];
    for (var i = 0; i < lines.length; i++) {
      var l = squash(lines[i].replace(/\t+/g, ' | ').replace(/^\s*#{1,6}\s+/, '').replace(/\*\*|__|`/g, ''));
      l = l.replace(/^(\|\s*)+/, '').replace(/(\s*\|)+$/, '');
      l = squash(l);
      if (!l) { if (out.length && out[out.length - 1] !== '') out.push(''); continue; }
      if (JUNK_LINE.test(l) || /^[\s|:\-]+$/.test(l)) continue;
      out.push(l);
    }
    while (out.length && out[out.length - 1] === '') out.pop();
    return unwrapLines(out).join('\n');
  }
  // Text copied out of a PDF breaks lines mid-sentence ("by 12 noon on Friday" / "26 February 2027").
  // Only when most long lines run on without end punctuation are lines joined back together.
  var RUN_ON_END = /(?:-|\b(?:of|the|a|an|and|or|to|for|by|on|in|at|with|from|is|are|be|must|may|will|should|can|until|than|as|their|your|our|its|that|which|who|per|including|no|not))$/i;
  function joinsNext(prev, cur) {
    return prev.length >= 45 && !/[.:;!?]$/.test(prev) && prev.indexOf(' | ') < 0 && cur.indexOf(' | ') < 0 && !/^- /.test(cur) &&
      (/^[a-z0-9(\u00a3$\u20ac]/.test(cur) || RUN_ON_END.test(prev));
  }
  function unwrapLines(lines) {
    // a hard-wrapped document has several lines that carry straight on in lower case
    var long = 0, runOn = 0, lowerNext = 0;
    for (var i = 0; i < lines.length - 1; i++) {
      var l = lines[i];
      if (l.length < 45 || l.indexOf(' | ') >= 0) continue;
      long++;
      if (!/[.:;!?)"]$/.test(l) && lines[i + 1]) runOn++;
      if (!/[.:;!?)"]$/.test(l) && /^[a-z]/.test(lines[i + 1] || '')) lowerNext++;
    }
    if (runOn < 4 || runOn < long * 0.4 || lowerNext < 3) return lines;
    var out = [];
    for (var j = 0; j < lines.length; j++) {
      var cur = lines[j];
      if (/^\d{1,3}$/.test(cur)) continue; // page numbers
      var prev = out.length ? out[out.length - 1] : '';
      if (prev && cur && joinsNext(prev, cur)) {
        out[out.length - 1] = /[a-z]-$/.test(prev) && /^[a-z]/.test(cur) ? prev.slice(0, -1) + cur : prev + ' ' + cur;
      } else out.push(cur);
    }
    return out;
  }

  // ---------------------------------------------------------------- other file formats
  // UTF-8 bytes to text, replacing broken sequences with U+FFFD.
  function utf8Decode(bytes) {
    var out = '', i = 0;
    while (i < bytes.length) {
      var b = bytes[i], cp = -1, need = 0;
      if (b < 0x80) { cp = b; need = 0; }
      else if (b >= 0xc2 && b < 0xe0) { cp = b & 0x1f; need = 1; }
      else if (b >= 0xe0 && b < 0xf0) { cp = b & 0x0f; need = 2; }
      else if (b >= 0xf0 && b < 0xf5) { cp = b & 0x07; need = 3; }
      else { out += '�'; i++; continue; }
      var ok = true;
      for (var k = 1; k <= need; k++) {
        var c = bytes[i + k];
        if (c == null || (c & 0xc0) !== 0x80) { ok = false; break; }
        cp = (cp << 6) | (c & 0x3f);
      }
      if (!ok || (need === 2 && cp < 0x800) || (need === 3 && (cp < 0x10000 || cp > 0x10ffff)) || (cp >= 0xd800 && cp <= 0xdfff)) { out += '�'; i++; continue; }
      out += cp > 0xffff ? String.fromCharCode(0xd800 + ((cp - 0x10000) >> 10), 0xdc00 + ((cp - 0x10000) & 0x3ff)) : String.fromCharCode(cp);
      i += need + 1;
    }
    return out;
  }
  function quotedPrintableBytes(s) {
    var t = String(s).replace(/=\r?\n/g, '');
    var bytes = [];
    for (var i = 0; i < t.length; i++) {
      var ch = t.charAt(i);
      if (ch === '=' && /^[0-9A-Fa-f]{2}$/.test(t.substr(i + 1, 2))) { bytes.push(parseInt(t.substr(i + 1, 2), 16)); i += 2; continue; }
      var enc = utf8Bytes(ch);
      for (var j = 0; j < enc.length; j++) bytes.push(enc[j]);
    }
    return bytes;
  }
  function base64Bytes(s) {
    var t = String(s).replace(/[^A-Za-z0-9+/]/g, '');
    var bytes = [];
    for (var i = 0; i + 1 < t.length; i += 4) {
      var n = (B64.indexOf(t[i]) << 18) | (B64.indexOf(t[i + 1]) << 12) | ((i + 2 < t.length ? B64.indexOf(t[i + 2]) : 0) << 6) | (i + 3 < t.length ? B64.indexOf(t[i + 3]) : 0);
      bytes.push((n >> 16) & 255);
      if (i + 2 < t.length) bytes.push((n >> 8) & 255);
      if (i + 3 < t.length) bytes.push(n & 255);
    }
    return bytes;
  }
  function mhtmlUrl(s) { var m = /^(?:Snapshot-Content-Location|Content-Location):\s*(https?:\/\/\S+)/im.exec(String(s).slice(0, 4000)); return m ? m[1] : ''; }
  function looksLikeMhtml(s) { var head = String(s).slice(0, 3000); return /MIME-Version:/i.test(head) && /multipart\/related/i.test(head); }
  // A page saved by Chrome or Edge as "Webpage, single file" (.mhtml): returns its HTML.
  function mhtmlToHtml(text) {
    var s = String(text).replace(/\r\n/g, '\n');
    var bm = /boundary="?([^"\n;]+)"?/i.exec(s.slice(0, 4000));
    if (!bm) return null;
    var parts = s.split('--' + trim(bm[1]));
    for (var i = 1; i < parts.length; i++) {
      var part = parts[i];
      var split = part.indexOf('\n\n');
      if (split < 0) continue;
      var head = part.slice(0, split), body = part.slice(split + 2);
      if (!/Content-Type:\s*text\/html/i.test(head)) continue;
      var enc = (/Content-Transfer-Encoding:\s*([\w-]+)/i.exec(head) || [])[1] || '';
      if (/quoted-printable/i.test(enc)) return utf8Decode(quotedPrintableBytes(body));
      if (/base64/i.test(enc)) return utf8Decode(base64Bytes(body));
      return body;
    }
    return null;
  }
  // word/document.xml from a .docx: paragraphs become lines.
  function docxXmlToText(xml) {
    var s = String(xml);
    s = s.replace(/<w:tab\/>/g, '\t').replace(/<w:(?:br|cr)\b[^>]*\/>/g, '\n');
    s = s.replace(/<\/w:p>/g, '\n');
    s = s.replace(/<w:delText[^>]*>[\s\S]*?<\/w:delText>/g, '');
    s = s.replace(/<[^>]+>/g, '');
    s = decodeEntities(s);
    return s.split('\n').map(function (l) { return l.replace(/[ \t]+$/, ''); }).join('\n').replace(/\n{3,}/g, '\n\n').replace(/^\s+|\s+$/g, '') + '\n';
  }
  // Exam timetables and other calendars (.ics) become busy periods.
  function busyFromICS(text, zone) {
    var s = String(text || '').replace(/\r\n?/g, '\n').replace(/\n[ \t]/g, '');
    var events = [];
    var blocks = s.split('BEGIN:VEVENT').slice(1);
    blocks.forEach(function (b) {
      b = b.split('END:VEVENT')[0];
      var get = function (k) { var m = new RegExp('^' + k + '(?:;[^:\\n]*)?:(.*)$', 'm').exec(b); return m ? trim(m[1]) : ''; };
      // times in UTC ("...T183000Z") are moved into your own time zone before taking the day
      var dayOf = function (v) {
        var m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})\d{2}(Z)?)?/.exec(v);
        if (!m) return null;
        if (m[6] && zone) { var l = utcToLocal(zone, Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5])); return [null, l.y, l.m, l.d]; }
        return [null, +m[1], +m[2], +m[3]];
      };
      var st = dayOf(get('DTSTART'));
      if (!st) return;
      var en = dayOf(get('DTEND')) || st;
      var from = dayNumber(+st[1], +st[2], +st[3]);
      var to = dayNumber(+en[1], +en[2], +en[3]);
      var endLine = (/^DTEND[^\n]*$/m.exec(b) || [''])[0];
      if (/VALUE=DATE(?!-TIME)/.test(endLine) && to > from) to -= 1;
      if (to < from) to = from;
      var summary = get('SUMMARY').replace(/\\,/g, ',').replace(/\\;/g, ';').replace(/\\n/gi, ' ').replace(/\\\\/g, '\\');
      events.push({ from: from, to: to, summary: summary });
    });
    var exams = events.filter(function (e) { return /exam|assessment|test|viva|presentation|deadline|submission|coursework/i.test(e.summary); });
    var use = exams.length ? exams : events;
    use.sort(function (a, b) { return a.from - b.from || a.to - b.to; });
    var periods = [];
    use.forEach(function (e) {
      var last = periods[periods.length - 1];
      if (last && e.from <= last.to + 3) { last.to = Math.max(last.to, e.to); last.n++; }
      else periods.push({ from: e.from, to: e.to, n: 1, first: e.summary });
    });
    return {
      events: events.length, used: use.length, examsOnly: exams.length > 0,
      periods: periods.map(function (p) {
        var f = fromDayNumber(p.from), t = fromDayNumber(p.to);
        return { from: isoDate(f.y, f.m, f.d), to: isoDate(t.y, t.m, t.d), label: p.n > 1 ? (exams.length ? 'Exams' : 'Busy') + ' (' + p.n + ')' : (p.first || 'Busy').slice(0, 40) };
      })
    };
  }

  // Split into segments (sentences, list items or table rows), each with the
  // nearest heading above it for context.
  var ABBREV = /\b(e\.g|i\.e|etc|approx|incl|excl|max|min|no|dr|prof|mr|mrs|ms|st|vs|cf|fig|dept|univ|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|a\.m|p\.m)\.$/i;
  function splitSentences(line) {
    var parts = [];
    var start = 0;
    var re = /[.!?](?=\s+["'(\[]?[A-Z0-9])/g;
    var m;
    while ((m = re.exec(line)) !== null) {
      var end = m.index + 1;
      var chunk = line.slice(start, end);
      if (ABBREV.test(chunk)) continue;
      if (/\d\.$/.test(chunk) && /^\s*\d/.test(line.slice(end))) continue;
      parts.push(trim(chunk));
      start = end;
    }
    var rest = trim(line.slice(start));
    if (rest) parts.push(rest);
    return parts;
  }
  function isHeading(line) {
    // "Fees 2027/28" is a heading; "15 January 2027" is not
    return line.length <= 80 && !/[.;,]$/.test(line) && !/\d{4}/.test(line.replace(/\b(?:19|20)\d\d(?:[\/-]\d{2,4})?\b/g, '')) && line.split(' ').length <= 10 && !/^- /.test(line) && !findDates(line).length;
  }
  // A table row is one segment that remembers the table's header cells, so a date
  // in an "Offers released" column is read as a decision, not a deadline.
  function cellsOf(line) { return line.split(' | ').map(trim); }
  function segment(text) {
    var lines = text.split('\n');
    var segs = [];
    var heading = '';
    var headingAge = 99;
    var columns = null, inTable = false;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (!line) { headingAge++; continue; }
      var isRow = line.indexOf(' | ') >= 0;
      if (!isRow) { columns = null; inTable = false; }
      // only a table's first row can be its header: in a two-column list of facts
      // ("References | Two academic references") later rows are values, not headers
      var first = isRow && !inTable;
      if (isRow) inTable = true;
      if (first && !findDates(line).length && !/\d{3,}/.test(line) && cellsOf(line).every(function (c) { return c.length <= 60; })) {
        columns = cellsOf(line);
        segs.push({ text: line, heading: '', line: i, isHeading: true });
        continue;
      }
      if (isHeading(line) && !/:\s*\S/.test(line) && !isRow) { heading = line; headingAge = 0; segs.push({ text: line, heading: '', line: i, isHeading: true }); continue; }
      var parts = isRow ? [line] : splitSentences(line.replace(/^- /, ''));
      for (var j = 0; j < parts.length; j++) segs.push({ text: parts[j], heading: headingAge <= 8 ? heading : '', line: i, isHeading: false, columns: isRow ? columns : null });
      headingAge++;
    }
    return segs;
  }
  function columnAt(seg, index) {
    if (!seg.columns) return '';
    var n = seg.text.slice(0, index).split(' | ').length - 1;
    // a header row with an empty first cell loses it when cleaned: line the columns up from the right
    var off = seg.text.split(' | ').length - seg.columns.length;
    return seg.columns[n - Math.max(0, off)] || '';
  }

  // ------------------------------------------------------------------ dates and times in prose
  var MON_RE = 'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?';
  var MONTH_INDEX = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  function monthNum(s) { return MONTH_INDEX[lower(s).slice(0, 3)] || null; }
  function fullYear(s) { if (s == null || s === '') return null; var n = parseInt(s, 10); return n < 100 ? 2000 + n : n; }

  // Returns raw matches: {start, end, y|null, m, d, text, form}
  function findDates(text, opts) {
    opts = opts || {};
    var found = [];
    var re, m;
    re = new RegExp('\\b(\\d{1,2})(?:st|nd|rd|th)?(?:\\s*(?:-|to|and)\\s*(\\d{1,2})(?:st|nd|rd|th)?)?(?:\\s+of)?\\s+(' + MON_RE + ')\\.?(?:,?\\s+(\\d{4}))?(?![a-z])', 'gi');
    while ((m = re.exec(text)) !== null) {
      if (m[3] === 'may' || m[3] === 'mar') continue;
      var yy = fullYear(m[4]);
      var mo = monthNum(m[3]);
      if (m[2]) {
        var off = m.index + m[0].indexOf(m[2], String(m[1]).length);
        // "Trimester 1 and 15 June", "Round 2 - 9 March": the first number belongs to a label
        var label = /(?:trimester|semester|term|round|stage|phase|intake|part|year|module|unit|level|band|section|step|option|block|group|wave)\s*$/i.test(text.slice(Math.max(0, m.index - 12), m.index));
        if (!label) found.push({ start: m.index, end: m.index + String(m[1]).length, y: yy, m: mo, d: parseInt(m[1], 10), text: m[1] + ' ' + m[3] + (m[4] ? ' ' + m[4] : ''), form: 'dmy' });
        found.push({ start: off, end: m.index + m[0].length, y: yy, m: mo, d: parseInt(m[2], 10), text: m[2] + ' ' + m[3] + (m[4] ? ' ' + m[4] : ''), form: 'dmy' });
      } else {
        found.push({ start: m.index, end: m.index + m[0].length, y: yy, m: mo, d: parseInt(m[1], 10), text: m[0], form: 'dmy' });
      }
    }
    re = new RegExp('\\b(' + MON_RE + ')\\.?\\s+(\\d{1,2})(?:st|nd|rd|th)?(?:\\s*-\\s*(\\d{1,2})(?:st|nd|rd|th)?)?(?:,?\\s+(\\d{4}))?\\b(?![:.]\\d)', 'gi');
    while ((m = re.exec(text)) !== null) {
      if (m[1] === 'may' || m[1] === 'mar') continue;
      var y2 = fullYear(m[4]);
      var mo2 = monthNum(m[1]);
      if (m[3]) {
        found.push({ start: m.index, end: m.index + m[1].length + 1 + m[2].length + 1, y: y2, m: mo2, d: parseInt(m[2], 10), text: m[1] + ' ' + m[2], form: 'mdy' });
        found.push({ start: m.index, end: m.index + m[0].length, y: y2, m: mo2, d: parseInt(m[3], 10), text: m[0], form: 'mdy' });
      } else {
        found.push({ start: m.index, end: m.index + m[0].length, y: y2, m: mo2, d: parseInt(m[2], 10), text: m[0], form: 'mdy' });
      }
    }
    // "the first Friday in February (2027)"
    re = new RegExp('\\b(first|second|third|fourth|last|1st|2nd|3rd|4th)\\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\\s+(?:in|of)\\s+(' + MON_RE + ')\\.?(?:,?\\s+(\\d{4}))?\\b', 'gi');
    while ((m = re.exec(text)) !== null) {
      if (/\b(?:every|each|alternate|on)\s*$/i.test(text.slice(Math.max(0, m.index - 12), m.index))) continue;
      var nth = { first: 1, '1st': 1, second: 2, '2nd': 2, third: 3, '3rd': 3, fourth: 4, '4th': 4, last: -1 }[lower(m[1])];
      var wd = DOW.map(lower).indexOf(lower(m[2]));
      var yN = fullYear(m[4]), moN = monthNum(m[3]);
      found.push({ start: m.index, end: m.index + m[0].length, y: yN, m: moN, d: yN ? nthWeekday(yN, moN, nth, wd) : 1, nth: nth, wd: wd, text: m[0], form: 'nth' });
    }
    re = /\b(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?\b/g;
    while ((m = re.exec(text)) !== null) {
      found.push({ start: m.index, end: m.index + m[0].length, y: parseInt(m[1], 10), m: parseInt(m[2], 10), d: parseInt(m[3], 10), text: m[0], form: 'iso', time: m[4] ? m[4] + ':' + m[5] : null });
    }
    re = /\b(\d{1,2})([\/.\-])(\d{1,2})\2(\d{4}|\d{2})\b/g;
    while ((m = re.exec(text)) !== null) {
      var a = parseInt(m[1], 10), b = parseInt(m[3], 10);
      var dd = a, mm = b, form = 'numeric-uk';
      if (b > 12 && a <= 12) { dd = b; mm = a; form = 'numeric-us'; }
      else if (a <= 12 && b <= 12 && opts.usDates) { dd = b; mm = a; form = 'numeric-us'; }
      else if (a <= 12 && b <= 12 && a !== b) form = 'numeric-ambiguous';
      found.push({ start: m.index, end: m.index + m[0].length, y: fullYear(m[4]), m: mm, d: dd, text: m[0], form: form });
    }
    found.sort(function (p, q) { return p.start - q.start || (q.end - q.start) - (p.end - p.start); });
    var out = [];
    var lastEnd = -1;
    for (var i = 0; i < found.length; i++) {
      var f = found[i];
      if (f.start < lastEnd) continue;
      if (!f.m || f.d < 1 || f.d > 31) continue;
      out.push(f);
      lastEnd = f.end;
    }
    return out;
  }

  function nthWeekday(y, m, nth, wd) {
    if (nth === -1) { var last = daysInMonth(y, m); return last - ((weekday(y, m, last) - wd + 7) % 7); }
    return 1 + ((wd - weekday(y, m, 1) + 7) % 7) + (nth - 1) * 7;
  }
  function inferYears(dates, asOfLocal) {
    var segYear = null;
    for (var i = dates.length - 1; i >= 0; i--) {
      if (dates[i].y) segYear = dates[i].y;
      else if (segYear) {
        dates[i].y = segYear;
        dates[i].yearFrom = 'sentence';
        var next = dates[i + 1];
        if (next && next.y && dayNumber(dates[i].y, dates[i].m, Math.min(dates[i].d, 28)) > dayNumber(next.y, next.m, Math.min(next.d, 28))) dates[i].y -= 1;
      }
    }
    for (var j = 0; j < dates.length; j++) {
      var d = dates[j];
      if (d.y) continue;
      var y = asOfLocal.y;
      if (dayNumber(y, d.m, Math.min(d.d, 28)) < dayNumber(asOfLocal.y, asOfLocal.m, asOfLocal.d) - 120) y += 1;
      d.y = y;
      d.yearFrom = 'guess';
    }
    dates.forEach(function (x) { if (x.nth != null && x.y) x.d = nthWeekday(x.y, x.m, x.nth, x.wd); });
    return dates;
  }

  // A time of day near a date: returns {h, mi, note}
  function findTime(text) {
    var best = null;
    function consider(idx, h, mi, note) { if (best === null || idx < best.idx) best = { idx: idx, h: h, mi: mi, note: note || '' }; }
    var m, re;
    re = /\b(?:12(?:[:.]00)?\s*)?(noon|midday)\b/gi;
    while ((m = re.exec(text)) !== null) consider(m.index, 12, 0, '');
    re = /\b(?:12(?:[:.]00)?\s*(?:a\.?m\.?\s*)?)?midnight\b/gi;
    while ((m = re.exec(text)) !== null) consider(m.index, 23, 59, 'midnight read as the end of that day');
    re = /\b(\d{1,2})(?:[:.](\d{2}))?\s*([ap])\.?\s?m\b\.?/gi;
    while ((m = re.exec(text)) !== null) {
      var h = parseInt(m[1], 10);
      if (h < 1 || h > 12) continue;
      var pm = lower(m[3]) === 'p';
      if (h === 12) h = pm ? 12 : 0; else if (pm) h += 12;
      consider(m.index, h, m[2] ? parseInt(m[2], 10) : 0, '');
    }
    re = /(^|[^\d\u00a3$\u20ac.,\/])([01]?\d|2[0-3])[:.h]([0-5]\d)\b(?!\s*(?:%|\/|words|characters|pages))/g;
    while ((m = re.exec(text)) !== null) consider(m.index + m[1].length, parseInt(m[2], 10), parseInt(m[3], 10), '');
    return best;
  }

  var ZONE_PATTERNS = [
    [/\b(?:GMT|UTC)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?\b/, 'fixed'],
    [/\b(?:UK|British|London) time\b/i, 'Europe/London'],
    [/\bBST\b/, 'Europe/London'],
    [/\bIrish time\b|\bDublin time\b/i, 'Europe/Dublin'],
    [/\bSwiss time\b|\bZurich time\b/i, 'Europe/Zurich'],
    [/\b(?:Prague|Czech) time\b/i, 'Europe/Prague'],
    [/\b(?:Berlin|German) time\b/i, 'Europe/Berlin'],
    [/\b(?:Amsterdam|Dutch) time\b/i, 'Europe/Amsterdam'],
    [/\bCE[S]?T\b|Central European(?: Summer| Standard)? Time|\b(?:Paris|Brussels|Madrid|Rome|Vienna|Warsaw|Stockholm|Copenhagen) time\b/i, 'Europe/Paris'],
    [/\bEE[S]?T\b|Eastern European(?: Summer)? Time|\bHelsinki time\b/i, 'Europe/Helsinki'],
    [/\bSGT\b|\bSingapore (?:standard )?time\b/i, 'Asia/Singapore'],
    [/\bHKT\b|\bHong Kong time\b/i, 'Asia/Hong_Kong'],
    [/\bChina (?:standard )?time\b|\bBeijing time\b/i, 'Asia/Shanghai'],
    [/\bJST\b|\bJapan(?:ese)? (?:standard )?time\b/i, 'Asia/Tokyo'],
    [/\bKST\b|\bKorea(?:n)? (?:standard )?time\b/i, 'Asia/Seoul'],
    [/\bIndia(?:n)? (?:standard )?time\b/i, 'Asia/Kolkata'],
    [/\bIST\b/, 'IST'],
    [/\bGulf (?:standard )?time\b|\b(?:Dubai|UAE) time\b/i, 'Asia/Dubai'],
    [/\bAE[DS]T\b|\bAustralian Eastern\b|\b(?:Sydney|Melbourne|Canberra) time\b/i, 'Australia/Sydney'],
    [/\bNZ[DS]T\b|\bNew Zealand time\b/i, 'Pacific/Auckland'],
    [/\bAoE\b|\bAnywhere on Earth\b/i, 'AoE'],
    [/\bE[SD]?T\b|\b[Ee]astern (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b|\bNew York time\b|(?:\b|(?<=\d))[ap]\.?m\.? Eastern\b|\(Eastern\b/, 'America/New_York'],
    [/\bC[SD]T\b|\b[Cc]entral (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b|\bChicago time\b|(?:\b|(?<=\d))[ap]\.?m\.? Central\b(?! Europe)/, 'America/Chicago'],
    [/\bM[SD]T\b|\b[Mm]ountain (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b/, 'America/Denver'],
    [/\bP[SD]?T\b|\b[Pp]acific (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b|\bCalifornia time\b|(?:\b|(?<=\d))[ap]\.?m\.? Pacific\b/, 'America/Los_Angeles'],
    [/\bUTC\b(?!\s*[+-]\s*\d)|\bZulu\b/, 'UTC'],
    [/\bGMT\b(?!\s*[+-]\s*\d)|\bGreenwich Mean Time\b/i, 'GMT']
  ];
  // IST is Irish Standard Time on an Irish page and India Standard Time anywhere else
  function irishPage(text) { return /\bIreland\b|\bIrish\b|\bDublin\b|\bGalway\b|\bCork\b|\bLimerick\b/.test(text) && !/\bIndia\b/.test(text); }
  function findZone(text, hint) {
    var best = null;
    for (var i = 0; i < ZONE_PATTERNS.length; i++) {
      var p = ZONE_PATTERNS[i];
      var m = p[0].exec(text);
      if (!m) continue;
      var id = p[1] === 'fixed' ? fixedZoneId(m[1], m[2], m[3]) : p[1] === 'IST' ? (hint && hint.irish ? 'Europe/Dublin' : 'Asia/Kolkata') : p[1];
      if (p[1] === 'fixed') { if (!best) best = { zone: id, text: m[0], index: m.index, fixed: true }; continue; }
      // a named zone beats a bare offset found earlier ("Singapore time, GMT+8")
      if (!best || best.fixed || m.index < best.index) best = { zone: id, text: m[0], index: m.index, fixed: false };
    }
    return best;
  }

  // ------------------------------------------------------------------ classifying a date by its words
  var CAT_RE = {
    funding: /scholarship|bursar|funding|studentship|stipend|\bgrants?\b|fellowships?|assistantships?|financial (?:aid|support)|\bawards?\b|stipendi/i,
    reference: /\breferees?\b|\breferences?\b|recommend(?:ation|er)s?|referee reports?/i,
    deposit: /\bdeposit\b|accept (?:your|the|an) offer|confirm (?:your )?place|respond to (?:your|the) offer|secure (?:your|a) place/i,
    interview: /interview/i,
    decision: /decisions?\b|released by|announced|offers? (?:released|sent|made|issued)|notif|outcome|hear back|be informed|offers? (?:will be|are) (?:made|released|sent)|results? (?:will be|are) (?:released|published)/i,
    open: /\b(?:applications?|portal|system)\s+(?:will\s+)?(?:open|opens|re-?opens)\b(?!\s+until)|\bopens? on\b|\bopen from\b|\bfrom\b(?=[^.]*\bto\b)/i,
    deadline: /deadline|closing date|bewerbungsschluss|bewerbungsfrist|\bclos(?:e|es|ed|ing)\b|apply by|applications? (?:must|should) (?:be|reach)|submit(?:ted)?\b[^.]{0,40}\bby\b|\bby\b\s*$|last (?:date|day)|\bdue\b|cut-?off|no later than|(?:open|accepted|received|runs?|apply)\s+until\b|\bround\b|\bstage \d/i,
    start: /\bstarts?\b|\bbegins?\b|commenc|induction|welcome week|orientation|teaching begins|\bintake\b|start date/i
  };
  var CAT_ORDER = ['funding', 'reference', 'deposit', 'interview', 'decision', 'open', 'deadline', 'start'];
  var ROUND_WORD = { one: 1, two: 2, three: 3, four: 4, five: 5, first: 1, second: 2, third: 3, fourth: 4, i: 1, ii: 2, iii: 3, iv: 4 };

  function classify(before, after, seg, heading) {
    var scores = {};
    for (var i = 0; i < CAT_ORDER.length; i++) {
      var c = CAT_ORDER[i];
      var r = CAT_RE[c];
      scores[c] = (r.test(before) ? 3 : 0) + (r.test(after) ? 2 : 0) + (r.test(seg) ? 1 : 0) + (heading && r.test(heading) ? 1 : 0);
    }
    // Words right before the date decide first ("deposit of $500 by", "Decisions are released by"),
    // but only for the specific kinds of date; otherwise the highest score wins.
    var best = 'other', bestScore = 0;
    for (var k = 0; k < CAT_ORDER.length; k++) {
      var cc = CAT_ORDER[k];
      if (cc === 'deadline') continue;
      if (CAT_RE[cc].test(before) && scores[cc] > bestScore) { best = cc; bestScore = scores[cc]; }
    }
    // "the final deadline for September 2027 start: 31 March" is a deadline, not a start date
    if (best === 'start' && CAT_RE.deadline.test(before) && !/\b(?:programme|course|teaching|classes|term)\s+(?:starts?|begins?)\b/i.test(before)) best = 'deadline';
    if (best !== 'other') return { category: best, scores: scores };
    for (var j = 0; j < CAT_ORDER.length; j++) {
      var cj = CAT_ORDER[j];
      if (scores[cj] > bestScore) { best = cj; bestScore = scores[cj]; }
    }
    return { category: best, scores: scores };
  }
  function roundOf(text) {
    var m = /\b(?:round|stage|phase|wave)\s*(\d|one|two|three|four|five|i{1,3}|iv)\b/i.exec(text);
    if (m) { var n = /\d/.test(m[1]) ? parseInt(m[1], 10) : ROUND_WORD[lower(m[1])]; return { n: n, label: 'Round ' + n }; }
    m = /\b(first|second|third|fourth)\s+(?:round|deadline|stage)\b/i.exec(text);
    if (m) { var n2 = ROUND_WORD[lower(m[1])]; return { n: n2, label: 'Round ' + n2 }; }
    m = /\b(early|priority|regular|final|late|main|standard|general|clearing)\s+(?:deadline|round|decision|application|consideration)\b/i.exec(text);
    if (m) { var w = lower(m[1]); return { n: w === 'early' || w === 'priority' ? 1 : null, label: w.charAt(0).toUpperCase() + w.slice(1) }; }
    return null;
  }
  function audienceOf(text) {
    var intl = /\binternational\b|\boverseas\b|non-eu\b|nicht-eu\b|non-uk\b|outside the (?:uk|eu|eea)|visa/i.test(text);
    var home = /\bhome\b(?! page)|\buk (?:applicants|students|residents)\b|(?<!non-)\beu(?:\/eea)? (?:applicants|students)\b|\(eu(?:\/(?:eea|ewr))?\)|\bdomestic\b|\blocal (?:applicants|students)\b|\bcitizens\b|permanent residents?|\bnationals\b|settled status/i.test(text);
    if (intl && !home) return 'international';
    if (home && !intl) return 'home';
    return 'all';
  }

  function colAudience(h) {
    var a = audienceOf(h);
    if (a !== 'all') return a;
    return /^\s*(?:EU(?:\/EEA)?|EEA|EU\/EWR|UK|home|domestic)\b/i.test(h) ? 'home' : 'all';
  }

  // ------------------------------------------------------------------ reading a programme page
  var DOC_TYPES = [
    { key: 'cv', label: 'CV', re: /\b(?:cv|c\.v\.|curriculum vitae|r[e\u00e9]sum[e\u00e9])(?![a-z])/i, tailored: false },
    { key: 'transcript', label: 'Transcripts', re: /\btranscripts?\b|\bacademic records?\b|\bmark ?sheets?\b/i, tailored: false },
    { key: 'certificate', label: 'Degree certificate', re: /degree certificates?|graduation certificates?|\bdiplomas?\b(?! supplement)/i, tailored: false },
    { key: 'statement', label: 'Statement', re: /personal statement|statement of purpose|statement of intent|statement of interest|letter of intent|motivation(?:al)? (?:letter|statement)|letter of motivation|statement of motivation|supporting statement|cover(?:ing)? letter|admissions essay|personal essay|essay questions?/i, tailored: true },
    { key: 'proposal', label: 'Research proposal', re: /research proposal|research statement/i, tailored: true },
    { key: 'writing', label: 'Writing sample', re: /writing sample|sample of (?:your )?(?:academic )?writing|piece of written work|an essay of/i, tailored: true },
    { key: 'portfolio', label: 'Portfolio', re: /\bportfolio\b/i, tailored: true },
    { key: 'video', label: 'Video', re: /video (?:essay|statement|introduction|interview|response|questions?)|recorded video/i, tailored: true },
    { key: 'gre', label: 'GRE', re: /\bGRE\b/, tailored: false },
    { key: 'gmat', label: 'GMAT', re: /\bGMAT\b/, tailored: false },
    { key: 'passport', label: 'Passport copy', re: /\bpassport\b/i, tailored: false }
  ];
  var DOC_BY_KEY = {};
  DOC_TYPES.forEach(function (d) { DOC_BY_KEY[d.key] = d; });

  var LIMIT_RE = /(no more than|not (?:to )?exceed(?:ing)?|maximum of|max(?:imum)?\.?|up to|limit(?:ed)? (?:of|to)|at most|between|minimum of|at least)?\s*(\d{1,2},\d{3}|\d{1,5}|one|two|three|four|five|six)\s*(?:(?:-|to|and)\s*(\d{1,2},\d{3}|\d{1,5}|one|two|three|four|five|six)\s*)?(words?|characters?|chars|pages?|sides? of a4|sides?)\b(\s*\(?(?:including|incl\.?|with) spaces\)?|\s*\(?(?:excluding|excl\.?|without|not including) spaces\)?)?(\s*(?:maximum|max\.?|minimum|min\.?))?(\s*,?\s*\(?(?:double|1\.5|single)[- ]spaced\)?)?/gi;
  function findLimits(text) {
    var out = [];
    var m;
    LIMIT_RE.lastIndex = 0;
    while ((m = LIMIT_RE.exec(text)) !== null) {
      var unitWord = lower(m[4]);
      var unit = /^w/.test(unitWord) ? 'words' : /^c/.test(unitWord) ? 'characters' : 'pages';
      var a = toNumber(m[2]), b = toNumber(m[3]);
      var lead = lower(m[1] || ''), tail = lower(m[6] || '');
      var lt = trim(m[0]);
      // "(two pages, double-spaced)": keep the brackets balanced
      if (lt.indexOf(')') >= 0 && lt.indexOf('(') < 0) lt = trim(lt.replace(/\)/g, ''));
      else if (lt.indexOf('(') >= 0 && lt.indexOf(')') < 0) lt += ')';
      var lim = { min: null, max: null, unit: unit, spaces: null, start: m.index, end: m.index + m[0].length, text: lt };
      if (b != null) { lim.min = a; lim.max = b; }
      else if (/minimum|at least/.test(lead) || /min/.test(tail)) lim.min = a;
      else lim.max = a;
      if (unit === 'characters') lim.spaces = m[5] ? !/excl|without|not including/i.test(m[5]) : true;
      if (lim.max != null && unit === 'words' && lim.max < 50 && !lead && !tail) continue; // "2 words" in prose
      out.push(lim);
    }
    return out;
  }
  // a page holds about 500 words single-spaced, 330 at one-and-a-half spacing and 250 double-spaced
  function wordsPerPage(limit) { var t = String(limit && limit.text || ''); return /double[- ]spaced/i.test(t) ? 250 : /1\.5[- ]spaced/i.test(t) ? 330 : 500; }
  function wordsEquivalent(limit) {
    if (!limit || limit.max == null) return null;
    if (limit.unit === 'words') return limit.max;
    if (limit.unit === 'characters') return Math.round(limit.max / (limit.spaces === false ? 5.2 : 6.2));
    return limit.max * wordsPerPage(limit);
  }
  function describeLimit(limit) {
    if (!limit) return 'no limit given';
    var u = limit.unit === 'characters' ? (limit.spaces === false ? 'characters without spaces' : 'characters with spaces') : limit.unit;
    if (limit.min != null && limit.max != null) return limit.min.toLocaleString('en-GB') + ' to ' + limit.max.toLocaleString('en-GB') + ' ' + u;
    if (limit.max != null) return 'up to ' + limit.max.toLocaleString('en-GB') + ' ' + (limit.max === 1 && limit.unit === 'pages' ? 'page' : u);
    if (limit.min != null) return 'at least ' + limit.min.toLocaleString('en-GB') + ' ' + u;
    return 'no limit given';
  }

  var TOPICS = [
    { key: 'why-programme', label: 'Why this programme', re: /why (?:do )?you want|why you (?:have )?cho(?:sen|se)|why (?:this|our) (?:programme|program|course)|motivation for (?:the|this|our)|right fit|why [a-z ]{0,30}\bat\b|what attracts you|interest in (?:the|this) (?:programme|program|course)/i, words: ['programme', 'program', 'course', 'module', 'curriculum', 'faculty', 'cohort', 'open day', 'applied project', 'fits what i want', 'chosen', 'i have chosen', 'i chose', 'why i chose'] },
    { key: 'why-field', label: 'Why the field matters to you', re: /matter to you|your interest in|motivation for studying|matters to you|why (?:study )?(?:ai|artificial intelligence|governance|analytics|management)\b|why [a-z ]{0,20} matter|why you want to study [a-z ]+/i, words: ['matter', 'because', 'fascinat', 'curious', 'drawn', 'care', 'is why i want', 'interest in', 'why i want'] },
    { key: 'experience', label: 'Relevant experience', re: /experience|prepared you|background|volunteer|internship|work (?:experience|history)|relevant (?:study|work)/i, words: ['experience', 'internship', 'worked', 'project', 'volunteer', 'led', 'team', 'built', 'prepared me'] },
    { key: 'academic', label: 'Academic background', re: /academic (?:background|record|preparation)|coursework|modules?|relevant study|quantitative/i, words: ['dissertation', 'module', 'degree', 'studied', 'coursework', 'grade', 'research', 'first-class', 'marks'] },
    { key: 'problems', label: 'Problems or research interests', re: /problems?|research interests?|questions? you (?:want|would)|topics? you want|work on/i, words: ['problem', 'question', 'research', 'interested in', 'challenge', 'tackle', 'want to work on', 'like to understand', 'like to explore', 'research interest', 'would like to work on'] },
    { key: 'career', label: 'Career goals', re: /career|after graduat|hope to do|professional goals?|future plans|do next|long-term|goals?\b/i, words: ['career', 'graduat', 'future', 'goal', 'aim', 'role', 'next', 'after graduat', 'longer term', 'long term', 'hope to work', 'hope to join'] },
    { key: 'contribution', label: 'What you would bring', re: /contribute|bring to|add to the (?:class|cohort)|diversity|community/i, words: ['contribute', 'bring', 'cohort', 'class', 'peers', 'society', 'share', 'would bring', 'study groups'] }
  ];
  function topicsOf(text) {
    var out = [];
    for (var i = 0; i < TOPICS.length; i++) if (TOPICS[i].re.test(text)) out.push(TOPICS[i].key);
    return out;
  }

  var COUNTRY_CLUES = [
    [/\bUnited Kingdom\b|\bEngland\b|\bScotland\b|\bWales\b|\bNorthern Ireland\b|\bUK\b|\u00a3/, 'United Kingdom'],
    [/\bSwitzerland\b|\bCHF\b/, 'Switzerland'],
    [/\bSingapore\b|\bS\$|\bSGD\b/, 'Singapore'],
    [/\bUnited States\b|\bUSA\b|\bU\.S\.(?:A\.)?|\b(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Wisconsin|Wyoming)\b/, 'United States'],
    [/\bGermany\b/, 'Germany'],
    [/\bNetherlands\b/, 'Netherlands'],
    [/\bIreland\b/, 'Ireland'],
    [/\bFrance\b/, 'France'],
    [/\bCzech(?:ia| Republic)\b/, 'Czechia'],
    [/\bCanada\b|\bVancouver\b|\bToronto\b|\bMontr[e\u00e9]al\b|\bBritish Columbia\b|\bOntario\b|\bQuebec\b|\bC\$|\bCAD\b/, 'Canada'],
    [/\bAustralia\b|\bMelbourne\b|\bSydney\b|\bBrisbane\b|\bA\$|\bAUD\b/, 'Australia'],
    [/\bNew Zealand\b|\bAuckland\b|\bWellington\b|\bNZ\$|\bNZD\b/, 'New Zealand'],
    [/\bHong Kong\b|\bHK\$/, 'Hong Kong'],
    [/\bNorway\b|\bNorwegian\b|\bNOK\b/, 'Norway'],
    [/\bDenmark\b|\bDanish\b|\bDKK\b/, 'Denmark'],
    [/\bSweden\b|\bSEK\b/, 'Sweden'],
    [/\bFinland\b/, 'Finland'],
    [/\bBelgium\b/, 'Belgium'],
    [/\bAustria\b/, 'Austria'],
    [/\bSpain\b/, 'Spain'],
    [/\bItaly\b/, 'Italy'],
    [/\bPortugal\b/, 'Portugal'],
    [/\bPoland\b/, 'Poland'],
    [/\bIndia\b/, 'India'],
    [/\bJapan\b/, 'Japan'],
    [/\bSouth Korea\b|\bKorea\b/, 'South Korea'],
    [/\bChina\b/, 'China'],
    [/\bUnited Arab Emirates\b|\bUAE\b|\bDubai\b/, 'United Arab Emirates']
  ];
  var COUNTRY_ZONE = { 'United Kingdom': 'Europe/London', 'Switzerland': 'Europe/Zurich', 'Singapore': 'Asia/Singapore', 'United States': 'America/New_York', 'Germany': 'Europe/Berlin', 'Netherlands': 'Europe/Amsterdam', 'Ireland': 'Europe/Dublin', 'France': 'Europe/Paris', 'Czechia': 'Europe/Prague', 'Canada': 'America/Toronto', 'Australia': 'Australia/Sydney', 'Hong Kong': 'Asia/Hong_Kong', 'Spain': 'Europe/Madrid', 'Italy': 'Europe/Rome', 'Sweden': 'Europe/Stockholm', 'Poland': 'Europe/Warsaw', 'Finland': 'Europe/Helsinki', 'Portugal': 'Europe/Lisbon', 'Japan': 'Asia/Tokyo', 'South Korea': 'Asia/Seoul', 'India': 'Asia/Kolkata', 'China': 'Asia/Shanghai', 'New Zealand': 'Pacific/Auckland', 'United Arab Emirates': 'Asia/Dubai', 'Norway': 'Europe/Oslo', 'Denmark': 'Europe/Copenhagen', 'Belgium': 'Europe/Brussels', 'Austria': 'Europe/Vienna' };
  var COUNTRIES = Object.keys(COUNTRY_ZONE).sort();
  var ENGLISH_MAJORITY = ['United Kingdom', 'Ireland', 'United States', 'Canada', 'Australia', 'New Zealand'];
  function guessCountry(text, zoneCountry) {
    var counts = {};
    if (zoneCountry) counts[zoneCountry] = 2;
    // "a UK upper second class degree" describes the applicant, not where the course is
    text = String(text).replace(/\bUK (?:upper|lower|first|2:1|2:2|honours|bachelor|degree|equivalent)/gi, ' ');
    // a sentence that lists several countries ("a degree from the UK, Ireland, the USA or Canada") is
    // about applicants, not the university; the top of the page, where the address is, counts double
    var kept = text.split(/(?<=[.;\n])/).filter(function (sentence) {
      return COUNTRY_CLUES.filter(function (c) { return c[0].test(sentence); }).length < 3;
    });
    var head = kept.join('').slice(0, 400);
    var body = kept.join('');
    for (var i = 0; i < COUNTRY_CLUES.length; i++) {
      var re = new RegExp(COUNTRY_CLUES[i][0].source, 'g');
      var n = (body.match(re) || []).length + (head.match(re) || []).length;
      if (n) counts[COUNTRY_CLUES[i][1]] = (counts[COUNTRY_CLUES[i][1]] || 0) + n;
    }
    var best = null, bestN = 0;
    for (var k in counts) if (counts[k] > bestN) { best = k; bestN = counts[k]; }
    return best;
  }

  var CURRENCY = '((?:AUD|CAD|NZD|USD|SGD|HKD|AU|NZ|US)\\s?\\$|\u00a3|\u20ac|S\\$|HK\\$|A\\$|C\\$|\\$|CHF|SGD|USD|GBP|EUR|CZK|AUD|CAD|NZD|HKD)';
  function normCurrency(c) {
    var k = String(c).replace(/\s+/g, '');
    var map = { '\u00a3': 'GBP', '\u20ac': 'EUR', 'S$': 'SGD', 'HK$': 'HKD', 'A$': 'AUD', 'AU$': 'AUD', 'C$': 'CAD', 'US$': 'USD', 'NZ$': 'NZD', '$': 'USD', 'AUD$': 'AUD', 'CAD$': 'CAD', 'NZD$': 'NZD', 'USD$': 'USD', 'SGD$': 'SGD', 'HKD$': 'HKD' };
    return Object.prototype.hasOwnProperty.call(map, k) ? map[k] : k.toUpperCase();
  }
  var CURRENCY_SIGN = { GBP: '\u00a3', EUR: '\u20ac', USD: '$', SGD: 'S$', HKD: 'HK$', AUD: 'A$', CAD: 'C$', NZD: 'NZ$', CHF: 'CHF ', CZK: 'CZK ' };
  function fmtMoney(amount, cur) {
    var sign = CURRENCY_SIGN[cur] || (cur + ' ');
    var s = Math.round(amount) === amount ? amount.toLocaleString('en-GB') : amount.toFixed(2);
    return sign + s;
  }
  function moneyIn(s) {
    var m = new RegExp(CURRENCY + '\\s?(\\d[\\d,]*(?:\\.\\d{2})?)').exec(s);
    if (!m) return null;
    return { amount: parseFloat(m[2].replace(/,/g, '')), currency: normCurrency(m[1]) };
  }

  var CLASS_ORDER = { 'First': 4, '2:1': 3, '2:2': 2, 'Third': 1 };
  function classIn(text) {
    if (/first[- ]class|\b1st class\b|top 10\s?%|top ten per ?cent/i.test(text)) return 'First';
    if (/upper second|\b2[:.]1\b|second class upper|upper-second|second-class upper/i.test(text)) return '2:1';
    if (/lower second|\b2[:.]2\b|second class lower|lower-second/i.test(text)) return '2:2';
    if (/third[- ]class/i.test(text)) return 'Third';
    return null;
  }

  function parseEnglish(segs) {
    var e = { tests: {}, cefr: null, waiver: null, validity: null, snippet: '' };
    var any = false;
    var lastEng = -10;
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      var isEng = /\bIELTS\b|\bTOEFL\b|\bPTE\b|\bDuolingo\b|Cambridge (?:English|C1|C2|Advanced|Proficiency)|English (?:language|proficiency|requirements?|test)|\bC1\b|\bC2\b/i.test(t);
      // the sentence or two after a test requirement often holds the exemption or the time limit
      var follows = !isEng && i - lastEng <= 2 && /exempt|waive|not (?:be )?required|need not|do not need|may not need|years? old|no more than|within/i.test(t);
      if (!isEng && !follows) continue;
      if (isEng) lastEng = i;
      any = true;
      if (!e.snippet) e.snippet = t;
      var m;
      m = /\bIELTS\b(?:\s*Academic)?[^.\d]{0,40}?(\d(?:\.\d)?)\b/i.exec(t);
      if (m && !e.tests.IELTS) e.tests.IELTS = { overall: parseFloat(m[1]), components: {} };
      if (e.tests.IELTS && /\bIELTS\b/i.test(t)) {
        var after = t.slice(t.search(/IELTS/i));
        var all = /(?:no|not|with no)\s+(?:less than|lower than)\s*(\d(?:\.\d)?)\s*(?:in|on)\s*(?:each|every|all|any)|(?:at least|minimum(?: of)?|min\.?)\s*(\d(?:\.\d)?)\s*(?:in|on)\s*(?:each|every|all|any)|no (?:band|component|element|skill|section|sub-?score|sub-?test)s?\s*(?:score )?(?:below|lower than|less than|under)\s*(\d(?:\.\d)?)|(\d(?:\.\d)?)\s*(?:in|on)\s*(?:each|every|all) (?:component|band|element|skill|section|sub-?score|sub-?test)/i.exec(after);
        var comp = { listening: null, reading: null, writing: null, speaking: null };
        if (all) { var v = parseFloat(all[1] || all[2] || all[3] || all[4]); comp.listening = comp.reading = comp.writing = comp.speaking = v; }
        var re = /(\d(?:\.\d)?)\s*(?:in|for)\s*(writing|reading|listening|speaking)|(writing|reading|listening|speaking)\s*(?:of\s*|score of\s*|at\s*)?(\d(?:\.\d)?)/gi;
        var mm;
        while ((mm = re.exec(after)) !== null) {
          var skill = lower(mm[2] || mm[3]);
          comp[skill] = parseFloat(mm[1] || mm[4]);
        }
        var els = /(\d(?:\.\d)?)\s*(?:elsewhere|in (?:all )?(?:the )?other (?:components|bands|skills)|in all others)/i.exec(after);
        if (els) ['listening', 'reading', 'writing', 'speaking'].forEach(function (k) { if (comp[k] == null) comp[k] = parseFloat(els[1]); });
        ['listening', 'reading', 'writing', 'speaking'].forEach(function (k) { if (comp[k] != null && e.tests.IELTS.components[k] == null) e.tests.IELTS.components[k] = comp[k]; });
      }
      m = /\bTOEFL\b(?:\s*i?BT)?[^.\d]{0,30}?(\d{2,3})\b/i.exec(t);
      if (m && !e.tests.TOEFL) e.tests.TOEFL = { overall: parseInt(m[1], 10), components: {} };
      m = /\bPTE\b(?:\s*Academic)?[^.\d]{0,30}?(\d{2})\b/i.exec(t);
      if (m && !e.tests.PTE) e.tests.PTE = { overall: parseInt(m[1], 10), components: {} };
      m = /\bDuolingo\b[^.\d]{0,40}?(\d{2,3})\b/i.exec(t);
      if (m && !e.tests.Duolingo) e.tests.Duolingo = { overall: parseInt(m[1], 10), components: {} };
      m = /\b(C1|C2)\b(?:\s*(?:Advanced|Proficiency|level))?/.exec(t);
      if (m && !e.cefr) e.cefr = m[1];
      if (/Cambridge/i.test(t) && !e.tests.Cambridge) {
        var cs = /\b(1[6-9]\d|2[0-3]\d)\b/.exec(t);
        e.tests.Cambridge = { overall: cs ? parseInt(cs[1], 10) : null, components: {}, level: e.cefr };
      }
      if (/exempt|waive|not (?:be )?required to (?:provide|submit|take)|(?:do|does) not need to (?:provide|submit|take)|may not need|need not provide|not required (?:for|if)|not required to provide a test|are not required to provide/i.test(t) && /degree|studied|study|bachelor|taught|english-speaking|majority english|\buk\b|qualification|instruction/i.test(t)) {
        e.waiver = {
          text: t,
          ukOnly: /\b(?:in|from) the UK\b|\bUK (?:degree|university|institution)\b|United Kingdom/i.test(t) && !/majority english|english-speaking/i.test(t),
          englishMajority: /majority english|english-speaking|native english/i.test(t),
          englishTaught: /taught (?:entirely |wholly )?in english|language of instruction|english is the (?:primary|main|official) language|medium of instruction|english-taught|in english\b/i.test(t),
          recent: /within the (?:last|past) (\w+) years?/i.test(t) ? toNumber(/within the (?:last|past) (\w+) years?/i.exec(t)[1]) : null
        };
      }
      var vm = /(?:no more than|not (?:be )?(?:more|older) than|within(?: the (?:last|past))?|less than|valid for|taken within|taken no more than)\s*(one|two|three|\d)\s*years?(?:\s*old)?/i.exec(t);
      if (vm && !/degree/i.test(t.slice(Math.max(0, vm.index - 40), vm.index))) {
        e.validity = { years: toNumber(vm[1]), from: /application|apply|submission|submit/i.test(t) ? 'application' : 'start', text: vm[0] };
      }
    }
    return any ? e : null;
  }

  function parseReferences(segs) {
    var r = { count: null, academic: 0, professional: 0, method: null, due: null, snippet: '', none: false };
    var REF = /\breferences?\b|\breferees?\b|recommendations?\b|letters? of (?:recommendation|reference)|recommenders?|referee reports?/i;
    var lastRef = -10;
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      // "Two referees. At least one must be an academic who has taught you."
      var follows = !REF.test(t) && i - lastRef <= 2 && /^(?:at least|one|two|both|of these|they|these|at most)\b/i.test(t) && /academic|professor|lecturer|faculty|professional|employer|tutor/i.test(t);
      // "Upload the letters yourself with your application." right after the reference line
      if (!REF.test(t) && i - lastRef === 1 && /\b(?:upload|attach|send|post|submit)\b[^.]{0,30}\b(?:the |these |both )?(?:letters?|them)\b/i.test(t)) follows = true;
      // an FAQ answer: "Q: How many references do I need?" then "A: Two."
      var answer = /^A\s*[:.]\s*(one|two|three|four|five|1|2|3|4|5)\b/i.exec(t);
      if (answer && !REF.test(t) && i - lastRef === 1 && /\?\s*$/.test(segs[i - 1].text) && r.count == null) { r.count = toNumber(answer[1]); lastRef = i; continue; }
      if (!REF.test(t) && !follows) continue;
      if (!follows) lastRef = i;
      if (/references?/i.test(t) && /\bcheck\b|reference (?:number|code)|for reference|with reference to|in reference to/i.test(t) && !/referee|letter|academic reference/i.test(t)) continue;
      if (!r.snippet) r.snippet = t;
      if (/(?:do not|don't|does not|doesn't|no) (?:need to )?(?:provide|require|submit|ask for)?\s*(?:any )?(?:references|referees|letters of recommendation)|references? (?:are|is) not (?:required|needed)|no references? (?:are|is) (?:required|needed)/i.test(t)) {
        r.none = true; r.count = 0; r.snippet = t; continue;
      }
      var m = /\b(one|two|three|four|1|2|3|4|a|an|single)\s+(?:(academic|professional|work|employment|personal|confidential)\s+)?(?:(?:letters?|reports?)\s+of\s+)?(?:references?|referees?|recommendations?|letters? of (?:recommendation|reference)|recommendation letters?|reference letters?|referee reports?|recommenders?)\b/i.exec(t);
      if (m && r.count == null) {
        r.count = toNumber(m[1]);
        var kind = lower(m[2] || '');
        if (kind === 'academic') r.academic = r.count;
        if (kind === 'professional' || kind === 'work' || kind === 'employment') r.professional = r.count;
        r.snippet = t;
      }
      var ac = /(?:at least |minimum of )?(one|two|1|2)\s+(?:of (?:which|whom)\s+(?:must|should)\s+be\s+(?:an?\s+)?)?(?:from an? )?academic/i.exec(t) || /at least (one|two|three|1|2|3)\b[^.]{0,50}?\b(?:academic|professors?|lecturers?|faculty|tutors?|teach)/i.exec(t);
      if (ac && r.academic === 0) r.academic = toNumber(ac[1]) || 1;
      var pr = /(one|1)\s+(?:from an? )?(?:professional|work|employer|employment)/i.exec(t);
      if (pr && r.professional === 0) r.professional = 1;
      if (!r.method) {
        if (/(?:referees?|recommenders?)\s+(?:will|must|should)\s+(?:be\s+)?(?:receive|emailed|contacted|sent|asked|invited|upload|submit)|(?:contact|email|write to) your (?:referees?|recommenders?)|by your (?:referees|recommenders)|(?:submitted|uploaded) (?:directly )?by (?:your )?(?:referees|recommenders)|directly by (?:your )?(?:referees|recommenders)|email (?:from|to) your (?:referees|recommenders)|through (?:our|the) (?:online )?(?:system|portal)|referees? (?:will )?receive an? (?:email|link)|link to upload/i.test(t)) r.method = 'portal';
        else if (/(?:you (?:must|should|need to|will need to)?\s*)?upload (?:your |the )?(?:references?|reference letters?|letters?)|attach (?:your |the )?(?:references?|letters?)/i.test(t)) r.method = 'upload';
        else if (/sealed envelope|by post/i.test(t)) r.method = 'post';
      }
      var w = /within\s+(\d+|one|two|three|four|seven|ten|fourteen)\s+(days?|weeks?)\s+(?:of|after)\s+(?:the\s+)?(?:application\s+)?(?:deadline|closing date|submission|submitting)/i.exec(t);
      if (w) r.due = { kind: 'offset', days: toNumber(w[1]) * (/week/i.test(w[2]) ? 7 : 1), text: w[0] };
      else if (!r.due && /(?:by|before) the (?:round |application |relevant )?(?:deadline|closing date)|received by the deadline/i.test(t)) r.due = { kind: 'deadline', days: 0, text: 'by the deadline' };
      else if (!r.due && /before (?:you can |we can )?(?:submit|review|consider)/i.test(t)) r.due = { kind: 'before-submit', days: 0, text: 'before you can submit' };
    }
    if (r.count == null && !r.none) {
      if (r.snippet) { r.count = Math.max(r.academic + r.professional, 0) || null; }
    }
    if (r.count != null && r.academic + r.professional > r.count) r.count = r.academic + r.professional;
    if (!r.snippet) return null;
    return r;
  }

  function parseDocuments(segs) {
    var docs = {};
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      var hits = [];
      for (var k = 0; k < DOC_TYPES.length; k++) {
        var re = new RegExp(DOC_TYPES[k].re.source, DOC_TYPES[k].re.flags + 'g');
        var m;
        while ((m = re.exec(t)) !== null) hits.push({ key: DOC_TYPES[k].key, index: m.index, end: m.index + m[0].length });
      }
      if (!hits.length) continue;
      hits.sort(function (a, b) { return a.index - b.index; });
      var limits = findLimits(t);
      for (var h = 0; h < hits.length; h++) {
        var hit = hits[h];
        var nextIdx = h + 1 < hits.length ? hits[h + 1].index : t.length;
        // "GRE/GMAT: not required", "GMAT or GRE score (optional)": a run of names shares what follows it
        var runEnd = h;
        while (runEnd + 1 < hits.length && /^[\s\/,]*(?:or|and|\/)?[\s\/,]*$/i.test(t.slice(hits[runEnd].end, hits[runEnd + 1].index))) runEnd++;
        var statusFrom = hits[runEnd].end;
        var statusTo = runEnd + 1 < hits.length ? hits[runEnd + 1].index : t.length;
        var near = t.slice(statusFrom, Math.min(statusTo, statusFrom + 90));
        var wide = t.slice(Math.max(0, hit.index - 30), Math.min(t.length, hit.end + 70));
        var status = 'required';
        if (/not required|not needed|no need|do not need|isn'?t required|not necessary|waived/i.test(near) || /\bno (?:gre|gmat)\b/i.test(wide)) status = 'not required';
        else if (/optional|recommended|if (?:applicable|available|relevant)|encouraged|may (?:also )?(?:submit|include|upload|provide)|can (?:also )?(?:submit|include|upload)/i.test(near) || /optional|if applicable/i.test(t.slice(Math.max(0, hit.index - 25), hit.index))) status = 'optional';
        var d = docs[hit.key] || { status: status, notes: [], limit: null, snippet: t };
        if (docs[hit.key] && docs[hit.key].status !== 'required' && status === 'required') d.status = 'required';
        if (hit.key === 'transcript' || hit.key === 'certificate') {
          var ctx = t.slice(Math.max(0, hit.index - 40), Math.min(t.length, hit.end + 80));
          if (/certified/i.test(ctx) && d.notes.indexOf('certified copies') < 0) d.notes.push('certified copies');
          if (/official(?!ly certified)/i.test(ctx) && !/unofficial/i.test(ctx) && d.notes.indexOf('official') < 0) d.notes.push('official');
          if (/officially certified/i.test(ctx) && d.notes.indexOf('certified copies') < 0) d.notes.push('certified copies');
          if (/unofficial/i.test(ctx) && d.notes.indexOf('unofficial is fine to apply') < 0) d.notes.push('unofficial is fine to apply');
          if (/translat/i.test(ctx) && d.notes.indexOf('translation if not in English') < 0) d.notes.push('translation if not in English');
          if (/interim|to date|so far/i.test(ctx) && d.notes.indexOf('interim (to date)') < 0) d.notes.push('interim (to date)');
        }
        for (var L = 0; L < limits.length; L++) {
          var lim = limits[L];
          if (lim.start >= hit.end - 1 && lim.start < nextIdx && lim.start - hit.end < 90 && !d.limit) {
            d.limit = { min: lim.min, max: lim.max, unit: lim.unit, spaces: lim.spaces, text: lim.text };
          }
        }
        docs[hit.key] = d;
      }
    }
    return docs;
  }

  function parsePrompts(segs) {
    var prompts = [];
    var STATEMENTISH = /statement|motivation|essay|letter|tell us|should (?:address|cover|answer|include|explain|describe)|please (?:answer|address|explain|describe)/i;
    for (var i = 0; i < segs.length; i++) {
      var s = segs[i];
      var t = s.text;
      if (s.isHeading) continue;
      if (/\?$/.test(t) && t.length < 240 && /\byou(?:r)?\b/i.test(t) && !/^(?:Q\s*[:.]|(?:any )?(?:other )?questions?\?)/i.test(t) && !/faq|frequently asked/i.test(s.heading || '') && !/^(?:any|have|do you have) (?:questions|queries)/i.test(t) && !/contact|email us|get in touch|faq/i.test(t)) {
        prompts.push(t.replace(/^[-\u2022*\d.)\s]+/, ''));
        continue;
      }
      var lead = /(?:should|must|will need to|needs? to)\s+(?:address|cover|answer|include|explain|describe|discuss|set out)\s*:?\s*(.+)$/i.exec(t) ||
        /^(?:tell us|explain|describe|please (?:tell us|explain|describe))\s+(.+)$/i.exec(t) ||
        /(?:statement|letter|essay)[^;]{0,60}?\b(?:addressing|covering|explaining|describing|answering|on)\s+((?:your|why|how|what|which)\b[^;)]+)/i.exec(t) ||
        /[:,]\s*(?:in (?:no more than|up to|under) [^,]+,\s*)?(?:please )?(?:explain|describe|tell us|outline|discuss|set out)\s+((?:about\s+)?(?:your|why|how|what|which)\b.+)$/i.exec(t) ||
        /(?:statement|letter|essay)[^:]{0,60}:\s*((?:why|what|how|which)\b.+)$/i.exec(t);
      // "Statement of interest: up to 1,000 words. Describe the problem you want to work on."
      if (lead && (STATEMENTISH.test(t) || STATEMENTISH.test(s.heading || '') || (i > 0 && segs[i - 1].line === s.line && STATEMENTISH.test(segs[i - 1].text))) && !/referee|reference|recommend/i.test(t.slice(0, lead.index + lead[0].length))) {
        var body = trim(lead[1].replace(/[.;]$/, ''));
        if (/^(?:these|the following|this|them|the questions)\b/i.test(body)) continue;
        var items = body.split(/;|,\s*(?:and\s+)?|\s+and\s+(?=(?:how|why|what|which|where|your|any)\b)/i).map(trim).filter(function (x) { return x.length > 3; });
        // stop at the first item that is another document ("..., your CV and a transcript")
        var stop = -1;
        items.forEach(function (x, n) { if (stop < 0 && n > 0 && /\b(?:cv|transcripts?|references?|referees?|passport|certificate|portfolio|writing sample)\b/i.test(x)) stop = n; });
        if (stop > 0) items = items.slice(0, stop);
        items = items.map(function (x) { return x.replace(/^and\s+/i, ''); });
        var asked = items.filter(function (x) { return /^(?:about\s+)?(?:how|why|what|which|where|who|your|any)\b/i.test(x); });
        if (items.length > 1 && asked.length < items.length) items = [lead[0].charAt(0).toUpperCase() + lead[0].slice(1).replace(/\.$/, '')];
        for (var j = 0; j < items.length; j++) {
          var it = items[j];
          prompts.push(it.charAt(0).toUpperCase() + it.slice(1));
        }
      }
    }
    return uniq(prompts).slice(0, 12);
  }

  function parseAcademic(segs) {
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      if (!/degree|honours|bachelor|undergraduate|academic record|class(?:ification)?\b|\bGPA\b|grade point/i.test(t)) continue;
      var cls = classIn(t);
      var g = /\bGPA\b(?:\s+of)?(?:\s+at least)?\s*(\d\.\d{1,2})(?:\s*\/\s*(\d(?:\.\d)?)|\s+(?:out of|on a)\s+(\d(?:\.\d)?))?/i.exec(t);
      // a letter grade ("a minimum B+ average") or a percentage ("76%", "average mark of at least 65"),
      // both on the university's own scale
      var lg = /\b(?:minimum|at least|an?)\s+(?:overall\s+|cumulative\s+)?([ABC][+-]?)(?=[\s,(])\s*(?:\([^)]*\)\s*)?(?:average|grade|standing)/.exec(t);
      var pc = /\b(\d{2})(?:\.\d)?\s*(?:%|per ?cent\b)/i.exec(t) || /\b(?:average|mark|grade|score)s?\b[^.;\d]{0,25}?(?:at least|minimum(?: of)?|of)\s+(\d{2})\b(?!\s*(?:credits|units|years|months|ECTS))/i.exec(t);
      var pcv = pc ? parseInt(pc[1], 10) : null;
      if (pcv != null && (pcv < 40 || pcv > 95)) pcv = null;
      if (cls || g || lg || pcv != null) {
        return { minClass: cls, gpa: g ? parseFloat(g[1]) : null, gpaScale: g ? parseFloat(g[2] || g[3] || '4') : null, grade: lg ? lg[1] : null, percent: pcv, snippet: t };
      }
    }
    return null;
  }

  function parseFees(segs) {
    var f = { application: null, none: false, waiver: false, deposit: null, tuition: [], snippet: '' };
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      if (/(?:no|free|without an?) (?:application )?fee|application fee:?\s*(?:none|nil|free|n\/a)|free to apply|there is no (?:application )?(?:fee|charge)|no charge to apply/i.test(t)) { f.none = true; if (!f.snippet) f.snippet = t; }
      if (/fee waivers?|waive (?:the|your) (?:application )?fee/i.test(t)) f.waiver = true;
      if (/(?:application|processing|admin(?:istration)?|handling) (?:fee|charge)/i.test(t) && !f.application) {
        var idx = t.search(/(?:application|processing|admin(?:istration)?|handling) (?:fee|charge)/i);
        var m = moneyIn(t.slice(idx)) || moneyIn(t);
        if (m && m.amount > 0 && m.amount < 1000) { f.application = m; f.snippet = t; f.none = false; }
      }
      if (/deposit/i.test(t) && !f.deposit) {
        var dm = moneyIn(t.slice(t.search(/deposit/i))) || moneyIn(t);
        if (dm) f.deposit = { amount: dm.amount, currency: dm.currency, snippet: t };
      }
      if ((/tuition|fees? (?:for|20\d\d)|programme fee|course fee/i.test(t) || /tuition|fees/i.test(segs[i].heading || '') || (segs[i].columns && /tuition/i.test(t))) && !/application fee/i.test(t)) {
        // each amount takes the audience named in its table column, between it and the
        // amount before it, or just after it ("GBP 13,950 (home)")
        var re = new RegExp(CURRENCY + '\\s?(\\d{1,3}(?:,\\d{3})+|\\d{4,6})', 'g');
        var tm, prevEnd = 0, found = [];
        while ((tm = re.exec(t)) !== null) found.push({ index: tm.index, end: tm.index + tm[0].length, cur: tm[1], amount: tm[2] });
        found = found.filter(function (x) { return !/^\s*(?:a year\s*|per (?:year|annum)\s*)?(?:tax-free\s*)?(?:stipend|maintenance|living|salary|bursary|scholarship|award|grant|off\b|discount|reduction)/i.test(t.slice(x.end, x.end + 30)) && !/(?:stipends?|maintenance(?: grants?)?|living costs?|salary|salaries|bursary|bursaries|scholarships?|awards?|grants?)(?: (?:of|worth)(?: up to)?)?\s*$/i.test(t.slice(Math.max(0, x.index - 30), x.index)); });
        found.forEach(function (x, n) {
          var aud = function (w) { w = lower(w); return /international|overseas|non-eu/.test(w) ? 'international' : /\bhome\b|\buk\b|\beu\b|\bcitizens\b|domestic/.test(w) ? 'home' : 'all'; };
          var a = aud(columnAt(segs[i], x.index));
          var afterTxt = t.slice(x.end, n + 1 < found.length ? found[n + 1].index : t.length).slice(0, 40);
          // "£13,950 for home students, £29,400 for international students": a phrase hung on the amount comes first
          if (a === 'all' && /^\s*(?:per (?:year|annum)\s*)?(?:\(|for\b)/i.test(afterTxt)) a = aud(afterTxt);
          if (a === 'all') a = aud(t.slice(prevEnd, x.index).slice(-40));
          if (a === 'all') a = aud(afterTxt.slice(0, 30));
          prevEnd = x.end;
          f.tuition.push({ audience: a, amount: parseFloat(x.amount.replace(/,/g, '')), currency: normCurrency(x.cur) });
        });
      }
    }
    return f;
  }

  var DEGREE_START = /^(?:MSc|MA|MBA|MRes|MPhil|MEng|MFA|LLM|MS|M\.Sc\.?|MPA|MPP|MSocSc|MEd|MPH|MIM|Master(?:'s)? (?:of|in)|PGDip|PGCert|Postgraduate (?:Diploma|Certificate))\b/;
  function guessTitle(text, meta, fileName) {
    var lines = text.split('\n').filter(Boolean).slice(0, 80);
    // "Postgraduate taught" in a menu is not a programme; "Postgraduate Diploma in ..." is
    var DEG = /^(?:MSc|MA|MBA|MRes|MPhil|MEng|MFA|LLM|LL\.M\.?|MS|M\.Sc\.?|MPA|MPP|MIM|MiM|Master(?:'s)?(?: of| in)?|PhD|DPhil|PGDip|PGCert|Postgraduate (?:Diploma|Certificate))\b/;
    var INST = /\b(?:University|Universit[\u00e4\u00e9ay]|Institute|College|School|Academy|Polytechnic|Hochschule|Business School)\b/;
    var title = '', inst = '';
    if (meta && meta.title) {
      var parts = meta.title.split(/\s+[|\-:\u2013]\s+/);
      for (var i = 0; i < parts.length; i++) {
        if (!title && DEG.test(parts[i])) title = parts[i];
        else if (!inst && INST.test(parts[i])) inst = parts[i];
      }
    }
    for (var j = 0; j < lines.length; j++) {
      var l = lines[j];
      if (l.length > 110) continue;
      var bits = l.split(/\s+[|\u2013\u00b7]\s+|\s+-\s+/);
      for (var b = 0; b < bits.length; b++) {
        var bit = trim(bits[b].replace(/[.:]$/, ''));
        if (!title && DEG.test(bit) && bit.length < 90) title = bit;
      }
      // "CORRABHAL UNIVERSITY" in a prospectus header reads as "Corrabhal University"
      if (!/[a-z]/.test(l) && /[A-Z]{3}/.test(l)) l = l.replace(/[A-Z][A-Z'\u00c0-\u00de]+/g, function (w) { return /^(?:MSC|MA|MBA|MRES|MPHIL|LLM|UK|USA|EU|PHD)$/.test(w) ? w : w.charAt(0) + lower(w.slice(1)); }).replace(/\b(Of|And|For|The|In|At)\b/g, function (w) { return lower(w); });
      var ibits = l.split(/\s+[|\u2013\u00b7]\s+|\s+-\s+|,\s+|\.\s+/);
      for (var c = 0; c < ibits.length; c++) {
        var ib = trim(ibits[c].replace(/[.:]$/, ''));
        if (!inst && INST.test(ib) && ib.length < 70 && !DEG.test(ib) && !/\bapply\b|\byou\b|\bour\b/i.test(ib)) inst = ib.replace(/^(?:at|from|welcome to)\s+/i, '').replace(/\s+(?:home(?:\s?page)?|logo)$/i, '');
      }
      if (title && inst) break;
    }
    if (!title && fileName) title = String(fileName).replace(/\.[a-z0-9]+$/i, '').replace(/[-_]+/g, ' ');
    return { title: squash(title) || 'Untitled programme', institution: squash(inst) };
  }

  function findRolling(text) {
    return /rolling (?:basis|admissions?|deadline|review)|until (?:all )?(?:places|the programme|the course) (?:are|is) (?:filled|full)|no fixed deadline|while places remain|on a first-come/i.test(text);
  }
  function findOfferFirst(segs) {
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      if (CAT_RE.funding.test(t) && /(?:hold|have|received?|been made)\s+an?\s+offer|offer[- ]holders?|must already have (?:been offered|an offer)|after (?:you have received|receiving) (?:an|your) offer/i.test(t)) return { text: t };
    }
    return null;
  }
  function findDecisionWeeks(segs) {
    var best = null;
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      if (!/offers?|decisions?|outcome|hear (?:back|from us)|process(?:ed|ing)?/i.test(t)) continue;
      var m = /(\d+|one|two|three|four|five|six|eight|ten|twelve)\s*(?:(?:-|to)\s*(\d+|one|two|three|four|five|six|eight|ten|twelve)\s*)?weeks?/i.exec(t);
      if (m) {
        var w = toNumber(m[2] || m[1]);
        if (w && w <= 16 && (best == null || w > best.weeks)) best = { weeks: w, text: t };
      }
    }
    return best;
  }
  function findStart(segs, asOfLocal) {
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      if (!/\bstart(?:s|ing)?\b|\bbegin(?:s|ning)?\b|commenc|induction|orientation|welcome week|\bintakes?\b|start date/i.test(t)) continue;
      if (/applications?|apply|deadline|clos(?:e|es|ing)\b|submit/i.test(t)) continue;
      var m = new RegExp('\\b(?:early |mid-?|late |end of )?(' + MON_RE + ')\\s+(\\d{4})\\b', 'i').exec(t);
      if (m && !(lower(m[1]) === 'may' && m[1] === 'may')) return { y: parseInt(m[2], 10), m: monthNum(m[1]), text: t };
      var ds = findDates(t);
      if (ds.length) { inferYears(ds, asOfLocal); return { y: ds[0].y, m: ds[0].m, d: ds[0].d, text: t }; }
    }
    return null;
  }

  function startFromDates(dates) {
    var st = dates.filter(function (d) { return d.category === 'start'; })[0];
    return st ? { y: parseInt(st.date.slice(0, 4), 10), m: parseInt(st.date.slice(5, 7), 10), d: parseInt(st.date.slice(8, 10), 10), text: st.snippet } : null;
  }

  var LATE_RE = /\blate applications?\b|if (?:places|space) (?:remains?|allows?|permits?)|space permitting|as space allows|subject to (?:availability|places)|at (?:our|the) discretion/i;
  function extractDates(segs, pageZone, asOfLocal, opts) {
    var dates = [];
    for (var i = 0; i < segs.length; i++) {
      var s = segs[i];
      if (s.isHeading) continue;
      var raw = findDates(s.text, opts);
      if (!raw.length) continue;
      inferYears(raw, asOfLocal);
      var segZone = findZone(s.text, opts);
      var masked = s.text;
      for (var r = 0; r < raw.length; r++) masked = masked.slice(0, raw[r].start) + new Array(raw[r].end - raw[r].start + 1).join(' ') + masked.slice(raw[r].end);
      var fundingApplication = CAT_RE.funding.test(s.text) && /submit(?:ted)? (?:your |a |the )?(?:complete |full )?application|apply by|applications? (?:must be )?(?:received|submitted) by|apply (?:before|no later)|submitting by|apply for the programme|apply for (?:the|this|our) [^.,;]{1,40}? by\b|to be considered/i.test(s.text);
      // "closed for the Thanksgiving holiday, November 26-27" is not a deadline
      var closure = /\bholidays?\b|\bclosed for\b|\b(?:office|offices|university|campus|we) (?:is |are |will be )?closed\b|\bclosure\b|\bre-?opens?\b/i.test(s.text) && !/\bappl(?:y|ications?|icants)\b|\bdeadline\b|\bsubmit/i.test(s.text);
      var eventLine = /\b(?:information|info) sessions?\b|\bopen (?:day|evening|house)s?\b|\bwebinars?\b|\bvirtual tour\b|\bcampus tours?\b/i.test(s.text) && !/deadline|clos(?:e|es|ing)\b|apply by|submit/i.test(s.text);
      var prevCat = null;
      var lateWindow = /\blate applications?\b|if (?:places|space) (?:remains?|allows?|permits?)|space permitting|as space allows|subject to (?:availability|places)|at (?:our|the) discretion/i.test(s.text);
      for (var k = 0; k < raw.length; k++) {
        var rd = raw[k];
        if (!validDate(rd.y, rd.m, rd.d)) continue;
        var beforeStart = k > 0 ? raw[k - 1].end : 0;
        var before = s.text.slice(beforeStart, rd.start);
        var after = s.text.slice(rd.end, k + 1 < raw.length ? raw[k + 1].start : Math.min(s.text.length, rd.end + 140));
        var colHead = columnAt(s, rd.start);
        // a two-column row that names its own date ("Deadline | 15 January 2027") is a fact
        // with its label, whatever the first row of the table says
        var cells = s.columns ? s.text.split(' | ') : null;
        if (colHead && cells.length === 2 && rd.start > cells[0].length && classify(cells[0], '', cells[0], '').category !== 'other') colHead = '';
        var cl = classify((colHead ? colHead + ' | ' : '') + before, after, s.text, s.heading);
        var cat = cl.category;
        // "Priority round (includes the ... Scholarship) | 8 January 2027": a round that carries a scholarship
        if (cat === 'funding' && (roundOf(before) || /clos|deadline|apply/i.test(colHead))) cat = 'deadline';
        // windows: "from 1 November to 15 December" / "1 October 2026 - 15 January 2027"
        // "Round 2: 16 January 2027 - 31 March 2027": two full dates joined by a dash are a window
        var fundingWindowStart = false;
        var leadCat = classify(s.text.slice(0, raw[0].start), '', s.text.slice(0, raw[0].start), '').category;
        var dashPair = raw.length === 2 && raw[0].yearFrom == null && raw[1].yearFrom == null && /^\s*-\s*$/.test(s.text.slice(raw[0].end, raw[1].start)) && ['interview', 'decision', 'deposit', 'start', 'reference'].indexOf(leadCat) < 0;
        var fundLead = CAT_RE.funding.test(s.text.slice(0, raw[0].start)) && !/\bapplications? for (?:the )?(?:programme|course|degree|msc|ma)\b/i.test(s.text.slice(0, raw[0].start));
        if (raw.length >= 2 && k === 0 && (/\bfrom\b|window|period|between|open/i.test(s.text) || dashPair) && /^\s*(?:-|to|until|and(?: close[sd]?(?: on)?)?)\s*$/i.test(s.text.slice(rd.end, raw[1].start).replace(/\d{4},?/, ''))) {
          if (cat !== 'funding' && !fundLead) cat = 'open';
          else { cat = 'other'; fundingWindowStart = true; } // a scholarship window opening: only its close matters
        }
        else if (raw.length >= 2 && k === 1 && (/window|period|between|open|from/i.test(s.text) || dashPair) && /^\s*(?:-|to|until|and(?: close[sd]?(?: on)?)?)\s*$/i.test(s.text.slice(raw[0].end, rd.start).replace(/\d{4},?/, ''))) cat = fundLead || cat === 'funding' ? 'funding' : 'deadline';
        // "Interviews: 3-7 March", "Offers released 1 April - 30 April": the second date keeps the first's kind
        if (k > 0 && /^\s*(?:-|to|and|until)\s*$/i.test(s.text.slice(raw[k - 1].end, rd.start).replace(/\d{4},?/, '')) && ['interview', 'decision', 'deposit', 'start'].indexOf(prevCat) >= 0) cat = prevCat;
        if (cat === 'other' && !fundingWindowStart && (cl.scores.deadline > 0 || /application|applicants|apply|closing/i.test(s.text + ' ' + s.heading + ' ' + colHead))) cat = 'deadline';
        if (closure || eventLine) cat = 'other';
        // a module's "Assessment due" column is coursework, not an application date
        if (/\bassessments?\b|\bassignments?\b|\bexams?\b|\bcredits?\b|\bmodules?\b/i.test(colHead) && !/appl/i.test(colHead)) cat = 'other';
        prevCat = cat;
        var timeText = masked.slice(rd.end, k + 1 < raw.length ? raw[k + 1].start : masked.length);
        var tm = rd.time ? { h: parseInt(rd.time.slice(0, 2), 10), mi: parseInt(rd.time.slice(3), 10), note: '' } : findTime(timeText) || findTime(masked.slice(beforeStart, rd.start)) || (raw.length === 1 ? findTime(masked) : null);
        var zone = segZone ? segZone.zone : pageZone.zone;
        var zoneSource = segZone ? 'stated' : pageZone.source;
        var beforeOwn = (k > 0 ? before.replace(/^\s*[,(]?\s*(?:for|to) (?:[a-z]+ ){0,3}(?:applicants|students)\)?\s*(?:,|;|and)?/i, '') : before).slice(-45);
        // a column headed "EU/EEA" or "non-EU/EEA" or "International students" names who the date is for
        var aud = colHead ? colAudience(colHead) : 'all';
        if (aud === 'all') aud = audienceOf(beforeOwn);
        if (aud === 'all') aud = audienceOf(after.slice(0, 45).split(/[;.]/)[0]);
        if (aud === 'all' && raw.length === 1) aud = audienceOf(s.text.length < 160 ? s.text : before);
        // "Domestic applicants may apply until 31 January for Trimester 1 and 15 June for Trimester 2"
        if (aud === 'all' && raw.length > 1) aud = audienceOf(s.text.slice(0, raw[0].start));
        // a heading such as "International applicants" (not a logo's "University home")
        if (aud === 'all' && s.heading && s.heading.split(' ').length <= 6 && /\b(?:applicants|students|international|overseas|domestic|non-eu|eu\/eea|citizens)\b/i.test(s.heading)) aud = audienceOf(s.heading);
        // "the final closing date for all applicants is 31 July"
        if (/\bfor (?:all|every|any) (?:applicants|students|candidates)\b/i.test(beforeOwn + ' ' + after.slice(0, 45))) aud = 'all';
        // "apply for the MSc by 12 February and complete the studentship form by 26 February": two kinds
        var ownSeparate = /(?:studentship|scholarship|funding|bursary|award|grant) (?:application )?form|apply separately|separate application|(?:apply|applications?) for the (?:studentship|scholarship|award|bursary|grant|funding)|complete the (?:studentship|scholarship|funding|bursary|award)/i.test(before);
        var ownApplication = /apply for (?:the|this|our) [^.,;]{1,40}? by|submit(?:ted)? (?:your |a |the )?(?:complete |full )?application|apply by/i.test(before);
        var fundingLinked = cat === 'deadline' && (CAT_RE.funding.test(after) || CAT_RE.funding.test(before));
        var round = roundOf(before) || roundOf(colHead) || roundOf(s.text.length < 120 ? s.text : '') || roundOf(s.heading && /round|stage|priority/i.test(s.heading) ? s.heading : '');
        var lateHere = (lateWindow && LATE_RE.test(before + ' ' + (raw.length === 1 ? s.text : '')) && !/late applications? (?:will|are|can|may)\s+not\b|no late applications?/i.test(s.text)) || /\bclearing\b|\blate\b/i.test(colHead);
        var d = {
          id: hash(s.text + '|' + rd.start + '|' + isoDate(rd.y, rd.m, rd.d)),
          date: isoDate(rd.y, rd.m, rd.d),
          time: tm ? pad2(tm.h) + ':' + pad2(tm.mi) : null,
          timeNote: tm && tm.note ? tm.note : '',
          zone: zone,
          zoneSource: zoneSource,
          category: cat,
          round: cat === 'deadline' ? (lateHere && (!round || /clearing|late/i.test(colHead)) ? { n: null, label: 'Late' } : round) : null,
          funding: cat === 'funding' || fundingLinked,
          fundingKind: cat === 'funding' ? (ownSeparate ? 'separate' : ownApplication || fundingApplication ? 'application' : 'separate') : (fundingLinked ? 'application' : null),
          audience: aud,
          snippet: s.text,
          yearGuessed: rd.yearFrom === 'guess',
          ambiguous: rd.form === 'numeric-ambiguous' && !opts.dayFirst,
          include: cat !== 'other',
          derived: false,
          note: ''
        };
        dates.push(d);
      }
    }
    return dates;
  }

  // "All deadlines are at 12:00 noon UK time." said once for a whole table of dates.
  function applyPageTime(dates, segs, hint) {
    var rule = null;
    for (var i = 0; i < segs.length && !rule; i++) {
      var t = segs[i].text;
      if (findDates(t).length) continue;
      if (!/(?:deadlines?|rounds?|applications?|dates?)\b[^.]{0,40}\b(?:are|is|close|closes|fall|at)\b/i.test(t)) continue;
      var tm = findTime(t);
      if (tm) rule = { time: pad2(tm.h) + ':' + pad2(tm.mi), note: tm.note, zone: findZone(t, hint), text: t };
    }
    if (!rule) return;
    dates.forEach(function (d) {
      if (d.time || (d.category !== 'deadline' && d.category !== 'funding' && d.category !== 'reference')) return;
      d.time = rule.time;
      d.timeNote = rule.note;
      if (rule.zone && d.zoneSource !== 'stated') { d.zone = rule.zone.zone; d.zoneSource = 'stated'; }
      d.note = d.note || ('Time from: "' + rule.text + '"');
    });
  }

  function markRoundAudiences(dates, segs) {
    segs.forEach(function (s) {
      var m = /\b(?:round|stage)\s*(\d|one|two|three|four)\b[^.]{0,30}?\b(?:is|are)\s+(?:only\s+)?(?:open|available|restricted|limited)\s+(?:only\s+)?to\s+([^.;]+)/i.exec(s.text);
      if (!m) return;
      var who = m[2].split(/\s+and\s+(?:is|are)\b|,|;|\s+but\b/i)[0];
      if (/\b(?:all|any|every)\s+(?:applicants|students|candidates)\b|\beveryone\b|\banyone\b/i.test(who)) return;
      var aud = audienceOf(who);
      if (aud === 'all') return;
      var n = toNumber(m[1]);
      dates.forEach(function (d) { if (d.round && d.round.n === n && d.audience === 'all') d.audience = aud; });
    });
  }
  function markFundingRounds(dates, segs) {
    for (var i = 0; i < segs.length; i++) {
      var t = segs[i].text;
      // "...Scholarship: applications close 15 January. Your programme application must be submitted by the same date."
      var afterFunding = i > 0 && segs[i - 1].line === segs[i].line && CAT_RE.funding.test(segs[i - 1].text);
      if (!CAT_RE.funding.test(t + ' ' + segs[i].heading) && !afterFunding) continue;
      var named = /\b(?:in|by|during|before) the (early|priority|first|main|second) (?:round|deadline)\b/i.exec(t) || /\bin (round) (\d)\b/i.exec(t);
      if (named && /considered|eligible|automatically/i.test(t)) {
        var lab = named[2] ? 'round ' + named[2] : lower(named[1]);
        dates.forEach(function (d) { if (d.category === 'deadline' && d.round && (lower(d.round.label) === lab || (d.round.n === 1 && (lab === 'first' || lab === 'early' || lab === 'priority')))) { d.funding = true; d.fundingKind = 'application'; d.note = d.note || ('keeps you in the running for funding: ' + trim(t).slice(0, 120)); } });
      }
      if (!CAT_RE.funding.test(t) && !afterFunding) continue;
      if (!findDates(t).length && /submit[^.]{0,40}application[^.]{0,30}\bby the (?:scholarship |funding |above |stated |same )?(?:deadline|date)|application[^.]{0,40}\bsubmit(?:ted)? by the (?:scholarship |funding |above |stated |same )?(?:deadline|date)/i.test(t)) {
        dates.forEach(function (d) { if (d.category === 'funding') { d.fundingKind = 'application'; d.note = d.note || 'The full application must be in by this date to be considered for funding.'; } });
      }
      var m = /(?:by|in|before|up to|until)\s+(?:the\s+)?(?:round|stage)\s*(\d|one|two|three|four)\b|(?:round|stage)\s*(\d|one|two|three|four)\s+(?:deadline|or earlier)/i.exec(t);
      if (!m) continue;
      var n = toNumber(m[1] || m[2]);
      for (var k = 0; k < dates.length; k++) {
        var d = dates[k];
        if (d.category === 'deadline' && d.round && d.round.n != null && d.round.n <= n) { d.funding = true; d.fundingKind = 'application'; d.note = d.note || ('keeps you in the running for funding: ' + trim(t).slice(0, 120)); }
      }
    }
  }

  function readProgramme(input, asOfLocal, opts) {
    opts = opts || {};
    var raw = String(input.text == null ? '' : input.text);
    var mhtml = looksLikeMhtml(raw) ? mhtmlToHtml(raw) : null;
    var savedFrom = mhtml != null ? mhtmlUrl(raw) : '';
    if (mhtml != null) raw = mhtml;
    var isHtml = mhtml != null || input.kind === 'html' || /\.html?$/i.test(input.name || '') || looksLikeHtml(raw);
    var meta = isHtml ? htmlMeta(raw) : { title: '', url: '' };
    var text = cleanText(isHtml ? htmlToText(raw) : raw);
    var segs = segment(text);
    var names = guessTitle(text, meta, input.name);
    var hint = { irish: irishPage(text) };
    var pageZoneFound = null;
    // a zone on a deadline line first, then one on any line with a date (an open evening's "GMT" is a weak clue)
    // a scholarship's own zone ("close 15 January, 23:59 AoE") is not the page's
    var fundingZone = null;
    for (var i = 0; i < segs.length && !pageZoneFound; i++) {
      if (!/deadline|clos(?:e|es|ing)\b|apply|applications?|bewerbungs/i.test(segs[i].text)) continue;
      var zf0 = findZone(segs[i].text, hint);
      var fpos = segs[i].text.search(CAT_RE.funding), apos = segs[i].text.search(/\bround\b|\bapplication|\bdeadline|\bclosing\b/i);
      if (zf0 && fpos >= 0 && (apos < 0 || fpos < apos) && !/\ball (?:deadlines|dates|times)\b/i.test(segs[i].text)) { fundingZone = fundingZone || zf0; continue; }
      pageZoneFound = zf0;
    }
    for (var i2 = 0; i2 < segs.length && !pageZoneFound; i2++) {
      if (findDates(segs[i2].text).length && !CAT_RE.funding.test(segs[i2].text)) pageZoneFound = findZone(segs[i2].text, hint);
    }
    // CET or EET says nothing about the country; GMT on a UK page means UK time
    var loose = pageZoneFound && (pageZoneFound.fixed || pageZoneFound.zone.indexOf('UTC') === 0 || pageZoneFound.zone === 'GMT' || pageZoneFound.zone === 'Europe/Paris' || pageZoneFound.zone === 'Europe/Helsinki');
    var country = guessCountry(text, pageZoneFound && !loose ? (zoneInfo(pageZoneFound.zone) || {}).country : null);
    var pageZone = pageZoneFound ? { zone: pageZoneFound.zone, source: 'page' } :
      country && COUNTRY_ZONE[country] ? { zone: COUNTRY_ZONE[country], source: 'country' } :
      fundingZone ? { zone: fundingZone.zone, source: 'page' } :
      { zone: opts.userZone || 'Europe/London', source: 'yours' };
    if (loose && country && COUNTRY_ZONE[country] && offsetAt(COUNTRY_ZONE[country], Date.UTC(asOfLocal.y, 0, 15)) === (zoneInfo(pageZoneFound.zone) || {}).std) {
      pageZone = { zone: COUNTRY_ZONE[country], source: 'page' };
    }
    var usDates = country === 'United States' || /\b(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}/.test(text);
    // one clearly day-first date ("15-01-2027") settles the order for the rest of the page
    var dayFirst = !usDates && findDates(text).some(function (d) { return d.form === 'numeric-uk' && d.d > 12 && validDate(d.y, d.m, d.d); });
    var dates = extractDates(segs, pageZone, asOfLocal, { usDates: usDates, irish: hint.irish, dayFirst: dayFirst });
    applyPageTime(dates, segs, hint);
    markFundingRounds(dates, segs);
    markRoundAudiences(dates, segs);
    // a table of several programmes: keep the dates on this programme's row
    // "MSc A (home fee status)" and "MSc A (international fee status)" are one programme;
    // a modules table ("MSc Group Project | 30 credits") is not a list of programmes
    var rowName = function (d) { return d.snippet.indexOf(' | ') < 0 ? '' : trim(d.snippet.split(' | ')[0].replace(/\s*\([^)]*\)/g, '')); };
    var rowSeg = {};
    segs.forEach(function (sg) { if (sg.columns) rowSeg[sg.text] = sg; });
    var rowProgs = [];
    dates.forEach(function (d) {
      var c = rowName(d), sg = rowSeg[d.snippet];
      if (!c || !DEGREE_START.test(c) || (d.category !== 'deadline' && d.category !== 'funding')) return;
      if (sg && sg.columns && sg.columns[0] && !/programme|program|course|degree|subject/i.test(sg.columns[0])) return;
      if (rowProgs.indexOf(c) < 0) rowProgs.push(c);
    });
    var otherProgrammes = [];
    if (rowProgs.length > 1) {
      var chosen = rowProgs.filter(function (c) { return lower(c) === lower(names.title); })[0] || rowProgs[0];
      names.title = chosen;
      otherProgrammes = rowProgs.filter(function (c) { return c !== chosen; });
      dates.forEach(function (d) { var c = rowName(d); if (c && otherProgrammes.indexOf(c) >= 0) { d.include = false; d.note = 'For ' + c + ', another programme on this page.'; } });
    }
    var urlM = /\bhttps?:\/\/[^\s<>"')]+/i.exec(text);
    var docs = parseDocuments(segs);
    var refs = parseReferences(segs);
    var prompts = parsePrompts(segs);
    var statementLimit = docs.statement ? docs.statement.limit : null;
    if (docs.statement && !statementLimit) {
      // "It should be no more than 800 words." in the next sentence
      for (var s = 0; s < segs.length; s++) {
        if (DOC_BY_KEY.statement.re.test(segs[s].text)) {
          var near = (segs[s + 1] ? segs[s + 1].text : '') + ' ' + (segs[s + 2] ? segs[s + 2].text : '');
          var lims = findLimits(segs[s].text + ' ' + near);
          if (lims.length) { statementLimit = { min: lims[0].min, max: lims[0].max, unit: lims[0].unit, spaces: lims[0].spaces, text: lims[0].text }; docs.statement.limit = statementLimit; break; }
        }
      }
    }
    var offerFirst = findOfferFirst(segs);
    var decision = findDecisionWeeks(segs);
    var p = {
      id: 'p' + hash((input.name || '') + '|' + text.slice(0, 2000)),
      title: names.title,
      institution: names.institution || (country ? 'Unnamed institution (' + country + ')' : 'Unnamed institution'),
      country: country,
      zone: pageZone.zone,
      zoneSource: pageZone.source,
      audience: 'auto',
      url: meta.url || savedFrom || (urlM ? urlM[0].replace(/[.,;]+$/, '') : ''),
      source: { name: input.name || 'Pasted text', kind: mhtml != null ? 'mhtml' : isHtml ? 'html' : 'text', chars: text.length },
      dates: dates,
      rolling: findRolling(text),
      offerFirst: offerFirst ? { text: offerFirst.text, weeks: decision ? decision.weeks : null, weeksText: decision ? decision.text : '' } : null,
      decisionWeeks: decision ? decision.weeks : null,
      references: refs,
      documents: docs,
      prompts: prompts,
      topics: topicsOf(prompts.join(' ')),
      academic: parseAcademic(segs),
      english: parseEnglish(segs),
      fees: parseFees(segs),
      interview: /interview/i.test(text) ? { likely: /may be|might be|some|shortlisted|selected|possible/i.test((/[^.]*interview[^.]*/i.exec(text) || [''])[0]) ? 'possible' : 'expected', snippet: squash((/[^.\n]*interview[^.\n]*/i.exec(text) || [''])[0]) } : null,
      start: findStart(segs, asOfLocal) || startFromDates(dates),
      status: 'not-started',
      notes: '',
      readAt: isoDate(asOfLocal.y, asOfLocal.m, asOfLocal.d)
    };
    if (otherProgrammes.length) p.otherProgrammes = otherProgrammes;
    p.warnings = programmeWarnings(p);
    return p;
  }

  // "Trimester 1 ... Trimester 2", "for September admission ... for January admission"
  function intakesIn(dates) {
    var out = [];
    var MON = 'January|February|March|April|May|June|July|August|September|October|November|December|Fall|Autumn|Spring|Winter|Summer';
    var re = new RegExp('\\b(trimester|semester|term)\\s*(\\d)\\b|\\b(' + MON + ')(?:\\s+\\d{4})?\\s+(?:intake|entry|admission)\\b|\\bfor\\s+(' + MON + ')\\s+(?:\\d{4}\\s+)?(?:start|starts)\\b', 'gi');
    var cap = function (w) { return w.charAt(0).toUpperCase() + lower(w).slice(1); };
    dates.forEach(function (d) {
      var m;
      re.lastIndex = 0;
      while ((m = re.exec(d.snippet || '')) !== null) {
        var season = lower(m[3] || m[4] || '');
        var mon = season === 'autumn' || season === 'fall' ? 'September' : season ? cap(season) : '';
        var lab = m[1] ? cap(m[1]) + ' ' + m[2] : mon + ' intake';
        if (out.indexOf(lab) < 0) out.push(lab);
      }
    });
    return out;
  }
  function plainDate(iso) { return parseInt(iso.slice(8, 10), 10) + ' ' + MONTHS[parseInt(iso.slice(5, 7), 10) - 1] + ' ' + iso.slice(0, 4); }
  function programmeWarnings(p) {
    var w = [];
    var app = p.dates.filter(function (d) { return d.include && d.category === 'deadline'; });
    if (!app.length && !p.rolling) w.push('No application deadline found: add it by hand.');
    p.dates.forEach(function (d) {
      if (!d.include) return;
      if (d.ambiguous) w.push('Read ' + plainDate(d.date) + ' as day first; the page could mean it the other way round (month first): check it.');
      if (d.yearGuessed && (d.category === 'deadline' || d.category === 'funding')) w.push('No year given for ' + plainDate(d.date).replace(/ \d{4}$/, '') + ': read as ' + d.date.slice(0, 4) + '.');
    });
    var intakes = intakesIn(app);
    if (intakes.length > 1) w.push('More than one intake (' + intakes.join(', ') + '): the board counts the earliest deadline still open, to be safe. If you want a later intake, untick the earlier dates under Dates.');
    if (p.otherProgrammes && p.otherProgrammes.length) w.push('This page lists ' + (p.otherProgrammes.length + 1) + ' programmes. Only the dates for ' + p.title + ' are used; to apply to ' + p.otherProgrammes.join(' or ') + ' instead, switch its dates on under Dates and these off.');
    if (p.zoneSource === 'yours') w.push('No time zone found on the page: deadlines are read as your own time.');
    if (p.references == null) w.push('Nothing about references found: say how many are needed.');
    if (!p.documents.statement) w.push('No statement found: add one if the portal asks for it.');
    return w;
  }

  function newManualProgramme(fields, asOfLocal, userZone) {
    fields = fields || {};
    var zone = fields.zone || (fields.country && COUNTRY_ZONE[fields.country]) || userZone || 'Europe/London';
    var p = {
      id: 'p' + hash('manual|' + (fields.institution || '') + '|' + (fields.title || '') + '|' + (fields.seed || '')),
      title: fields.title || 'New programme', institution: fields.institution || '', country: fields.country || null,
      zone: zone, zoneSource: fields.zone ? 'stated' : 'yours', audience: 'auto', url: fields.url || '',
      source: { name: fields.sourceName || 'Typed in', kind: 'manual', chars: 0 },
      dates: [], rolling: false, offerFirst: null, decisionWeeks: null, references: null, documents: {}, prompts: [], topics: [],
      academic: null, english: null, fees: { application: null, none: false, waiver: false, deposit: null, tuition: [], snippet: '' },
      interview: null, start: null, status: fields.status || 'not-started', notes: fields.notes || '', readAt: asOfLocal ? isoDate(asOfLocal.y, asOfLocal.m, asOfLocal.d) : ''
    };
    if (fields.deadline) {
      p.dates.push({ id: hash(p.id + fields.deadline), date: fields.deadline, time: fields.time || null, timeNote: '', zone: zone, zoneSource: p.zoneSource, category: 'deadline', round: null, funding: false, fundingKind: null, audience: 'all', snippet: fields.deadlineSource || 'Typed in', yearGuessed: false, ambiguous: false, include: true, derived: false, note: '' });
    }
    if (fields.fee && fields.fee.amount != null) p.fees.application = fields.fee;
    p.warnings = programmeWarnings(p);
    return p;
  }

  // ------------------------------------------------------------------ re-reading a page that has changed
  var CAT_LABEL = { deadline: 'Deadline', funding: 'Funding deadline', reference: 'References due', open: 'Applications open', interview: 'Interview', decision: 'Decision', deposit: 'Deposit', start: 'Start', other: 'Date' };
  function dateLabel(d) {
    var base = d.round ? d.round.label + (d.category === 'deadline' ? ' deadline' : '') : CAT_LABEL[d.category] || 'Date';
    if (d.audience && d.audience !== 'all') base += ' (' + d.audience + ')';
    return base;
  }
  function dateText(d) { var l = ttLocal(d.date); return fmtDay(l) + (d.time ? ' ' + d.time + ' ' + abbrAt(d.zone, dateInstant(d)) : ''); }
  function sameProgramme(a, b) {
    if (a.source && b.source && a.source.name && a.source.name === b.source.name && !/^Pasted/.test(a.source.name)) return true;
    return similarity(a.institution, b.institution) >= 0.99 && similarity(a.title, b.title) >= 0.6;
  }
  function comparePrograms(oldP, newP) {
    var changes = [];
    var push = function (kind, text) { changes.push({ kind: kind, text: text }); };
    var key = function (d) { return d.category + '|' + (d.round ? d.round.label : '') + '|' + (d.audience || 'all'); };
    var olds = oldP.dates.filter(function (d) { return d.include !== false && !d.derived && d.snippet !== 'Added by you'; });
    var news = newP.dates.filter(function (d) { return d.include !== false && !d.derived && d.snippet !== 'Added by you'; });
    var usedNew = {};
    olds.forEach(function (o) {
      var match = null;
      news.forEach(function (n, i) { if (match == null && !usedNew[i] && key(n) === key(o) && n.date === o.date) { match = i; } });
      if (match == null) news.forEach(function (n, i) { if (match == null && !usedNew[i] && key(n) === key(o)) match = i; });
      if (match == null) { push('removed', dateLabel(o) + ' of ' + dateText(o) + ' is no longer on the page.'); return; }
      usedNew[match] = true;
      var n = news[match];
      if (n.date !== o.date || (n.time || '') !== (o.time || '') || n.zone !== o.zone) push('moved', dateLabel(o) + ' moved from ' + dateText(o) + ' to ' + dateText(n) + '.');
    });
    news.forEach(function (n, i) { if (!usedNew[i]) push('added', 'New: ' + dateLabel(n) + ', ' + dateText(n) + '.'); });
    var sl = function (p) { return p.documents && p.documents.statement && p.documents.statement.limit ? describeLimit(p.documents.statement.limit) : 'no limit'; };
    if ((oldP.documents.statement || newP.documents.statement) && sl(oldP) !== sl(newP)) push('statement', 'Statement limit changed from ' + sl(oldP) + ' to ' + sl(newP) + '.');
    var op = (oldP.prompts || []).join('\n'), np = (newP.prompts || []).join('\n');
    if (op !== np && np) push('statement', 'The statement questions changed: ' + (newP.prompts || []).length + ' now (' + (oldP.prompts || []).length + ' before).');
    var rr = function (p) { var r = p.references; return !r ? 'not stated' : r.none ? 'none' : (r.count == null ? '?' : r.count) + (r.academic ? ' (' + r.academic + ' academic)' : '') + (r.method ? ', ' + r.method : ''); };
    if (rr(oldP) !== rr(newP)) push('references', 'References changed from ' + rr(oldP) + ' to ' + rr(newP) + '.');
    DOC_TYPES.forEach(function (dt) {
      var a = oldP.documents[dt.key], b = newP.documents[dt.key];
      var sa = a ? a.status : 'not asked for', sb = b ? b.status : 'not asked for';
      if (sa !== sb && dt.key !== 'statement') push('documents', dt.label + ': ' + sa + ' before, ' + sb + ' now.');
    });
    var fee = function (p) { var f = p.fees || {}; return f.application ? fmtMoney(f.application.amount, f.application.currency) : f.none ? 'none' : 'not stated'; };
    if (fee(oldP) !== fee(newP)) push('fees', 'Application fee changed from ' + fee(oldP) + ' to ' + fee(newP) + '.');
    var cls = function (p) { return p.academic ? (p.academic.minClass || '') + (p.academic.gpa ? ' GPA ' + p.academic.gpa : '') : 'not stated'; };
    if (cls(oldP) !== cls(newP)) push('requirements', 'Degree requirement changed from ' + cls(oldP) + ' to ' + cls(newP) + '.');
    var eng = function (p) { return p.english ? Object.keys(p.english.tests).sort().map(function (k) { return k + ' ' + p.english.tests[k].overall; }).join(', ') || 'stated' : 'not stated'; };
    if (eng(oldP) !== eng(newP)) push('requirements', 'English requirement changed from ' + eng(oldP) + ' to ' + eng(newP) + '.');
    if (!!oldP.rolling !== !!newP.rolling) push('dates', newP.rolling ? 'Now says it admits on a rolling basis.' : 'No longer says it admits on a rolling basis.');
    return changes;
  }
  // Take the newly read page but keep what the user decided: status, notes, overrides,
  // dates they added, and the id (so referees and drafts stay linked).
  function applyReread(oldP, newP, todayIso) {
    var changes = comparePrograms(oldP, newP);
    var merged = clone(newP);
    merged.id = oldP.id;
    ['status', 'notes', 'audience', 'trackerDeadline', 'trackerStatusText'].forEach(function (k) { if (oldP[k] != null) merged[k] = oldP[k]; });
    if (oldP.title && oldP.source && oldP.source.kind === 'manual') merged.title = oldP.title;
    if (!merged.url && oldP.url) merged.url = oldP.url;
    oldP.dates.forEach(function (d) { if (d.snippet === 'Added by you') merged.dates.push(clone(d)); });
    merged.history = (oldP.history || []).concat(changes.length ? [{ day: todayIso, changes: changes.map(function (c) { return c.text; }) }] : []).slice(-10);
    merged.warnings = programmeWarnings(merged);
    return { programme: merged, changes: changes };
  }

  // ------------------------------------------------------------------ the deadline that binds
  function dateInstant(d) {
    var y = parseInt(d.date.slice(0, 4), 10), m = parseInt(d.date.slice(5, 7), 10), dd = parseInt(d.date.slice(8, 10), 10);
    var hh = 23, mi = 59;
    if (d.time) { hh = parseInt(d.time.slice(0, 2), 10); mi = parseInt(d.time.slice(3, 5), 10); }
    return localToUtc(d.zone || 'UTC', y, m, dd, hh, mi);
  }
  var EU_EEA = ['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Cyprus', 'Czechia', 'Denmark', 'Estonia', 'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Ireland', 'Italy', 'Latvia', 'Lithuania', 'Luxembourg', 'Malta', 'Netherlands', 'Poland', 'Portugal', 'Romania', 'Slovakia', 'Slovenia', 'Spain', 'Sweden', 'Iceland', 'Liechtenstein', 'Norway'];
  function audienceFor(p, profile) {
    if (p.audience === 'home' || p.audience === 'international') return p.audience;
    if (!p.country || !profile || !profile.homeCountry) return 'all';
    if (p.country === profile.homeCountry) return 'home';
    // EU and EEA citizens use the EU/EEA dates and fees anywhere else in the EU and EEA
    return EU_EEA.indexOf(p.country) >= 0 && EU_EEA.indexOf(profile.homeCountry) >= 0 ? 'home' : 'international';
  }
  function datesFor(p, aud) {
    var inc = p.dates.filter(function (d) { return d.include !== false; });
    if (aud === 'all') return inc;
    var other = aud === 'home' ? 'international' : 'home';
    // Drop the other audience's dates only when the page gives dates for yours (or for everyone).
    var covered = inc.some(function (d) { return d.category === 'deadline' && d.audience !== other; });
    if (!covered) return inc;
    return inc.filter(function (d) { return d.audience !== other; });
  }

  function bindingDeadline(p, profile, asOfMs) {
    profile = profile || {};
    var aud = audienceFor(p, profile);
    var ds = datesFor(p, aud).map(function (d) { return { d: d, ms: dateInstant(d) }; });
    // a late window ("if places remain") counts only once every real deadline has passed
    var isLate = function (x) { return x.d.round && x.d.round.label === 'Late'; };
    var app = ds.filter(function (x) { return x.d.category === 'deadline' && !isLate(x); });
    if (!app.some(function (x) { return x.ms > asOfMs; })) app = app.concat(ds.filter(function (x) { return x.d.category === 'deadline' && isLate(x); }));
    var fundingApp = ds.filter(function (x) { return (x.d.category === 'deadline' && x.d.funding) || (x.d.category === 'funding' && x.d.fundingKind === 'application'); });
    var separate = ds.filter(function (x) { return x.d.category === 'funding' && x.d.fundingKind !== 'application'; });
    var derived = null;
    if (p.offerFirst && separate.length) {
      var weeks = p.offerFirst.weeks || 6;
      var target = separate.slice().sort(function (a, b) { return a.ms - b.ms; })[0];
      derived = { d: { id: 'derived-' + target.d.id, date: '', time: target.d.time, zone: target.d.zone, category: 'deadline', funding: true, fundingKind: 'application', derived: true, round: null, snippet: p.offerFirst.text, note: 'The funding needs an offer first and offers take up to ' + weeks + ' weeks, so apply by this date.' }, ms: target.ms - weeks * 7 * DAY };
      var l = utcToLocal(target.d.zone, derived.ms);
      derived.d.date = isoDate(l.y, l.m, l.d);
      fundingApp.push(derived);
    }
    var future = function (arr) { return arr.filter(function (x) { return x.ms > asOfMs; }).sort(function (a, b) { return a.ms - b.ms; }); };
    var appF = future(app), fundF = future(fundingApp), sepF = future(separate);
    var opens = ds.filter(function (x) { return x.d.category === 'open' && x.ms > asOfMs; }).sort(function (a, b) { return a.ms - b.ms; })[0] || null;
    var res = { multiIntake: false, audience: aud, binding: null, kind: null, reason: '', short: '', earliest: appF[0] || null, final: appF.length ? appF[appF.length - 1] : null, lastChance: null, fundingSeparate: sepF, closed: false, rolling: !!p.rolling, opens: opens, derived: derived, alternatives: [] };
    var needFunding = !!profile.needFunding;
    if (needFunding && fundF.length) {
      var keep = fundF[fundF.length - 1];
      if (res.final && keep.ms > res.final.ms) keep = res.final;
      res.lastChance = keep;
    } else {
      res.lastChance = res.final;
    }
    // two intakes on one page: the earliest still open, to be safe
    var multiIntake = intakesIn(app.map(function (x) { return x.d; })).length > 1 && appF.length > 1;
    var pref = profile.aim === 'earliest' || multiIntake ? 'earliest' : 'last-safe';
    var pick = pref === 'earliest' ? (res.earliest && res.lastChance && res.earliest.ms < res.lastChance.ms ? res.earliest : res.lastChance || res.earliest) : res.lastChance;
    var fundOnly = fundF.filter(function (x) { return needFunding || !x.d.derived; });
    if (!pick && fundOnly.length && !appF.length) pick = fundOnly[fundOnly.length - 1];
    if (pick) {
      res.binding = pick;
      res.short = pick.d.derived ? 'apply early enough to hold an offer before the scholarship deadline' : pick.d.category === 'funding' ? 'the scholarship deadline' : pick.d.funding && needFunding ? (pick.d.round ? lower(pick.d.round.label) + ', the last date that keeps funding' : 'the last date that keeps funding') : pick.d.round ? lower(pick.d.round.label) + ' deadline' : 'the application deadline';
      if (pick.d.derived) { res.kind = 'funding'; res.reason = pick.d.note; }
      else if (pick.d.category === 'funding') { res.kind = 'funding'; res.reason = 'Scholarship deadline: apply by then to be considered for funding.'; }
      else if (pick.d.funding && needFunding) { res.kind = 'funding'; res.reason = (pick.d.round ? pick.d.round.label + ': the last' : 'The last') + ' deadline that keeps you in the running for funding.'; }
      else if (multiIntake && pick === res.earliest) { res.multiIntake = true; res.kind = 'round'; res.reason = 'This page has more than one intake: the earliest deadline still open. Untick the dates for an intake you are not applying for.'; }
      else if (pref === 'earliest' && res.earliest && pick === res.earliest && appF.length > 1) { res.kind = 'round'; res.reason = (pick.d.round ? pick.d.round.label : 'Earliest round') + ': the earliest round still open (you chose to aim early).'; }
      else if (appF.length > 1) { res.kind = 'final'; res.reason = 'The last deadline still open' + (pick.d.round ? ' (' + pick.d.round.label + ')' : '') + '. Later rounds can fill up before it.'; }
      else { res.kind = 'deadline'; res.reason = 'The application deadline.'; }
      if (!pick.d.time) res.reason += ' No time given, so read as 23:59 their time: aim for the day before.';
      else if (pick.d.timeNote) res.reason += ' (' + pick.d.timeNote + ')';
      appF.forEach(function (x) { if (x !== pick) res.alternatives.push(x); });
      if (pick.d.round && pick.d.round.label === 'Late') res.reason = 'Only the late window is left, and it depends on places remaining: apply as soon as you can.';
      if (needFunding && fundingApp.length && !fundF.length) { res.fundingPassed = true; res.reason += ' The date that carried funding has passed: this application is for a place only.'; }
    } else if (p.rolling) {
      res.kind = 'rolling';
      var tz = profile.timeZone || 'Europe/London';
      var al = utcToLocal(tz, asOfMs + (profile.rollingDays || 28) * DAY);
      res.binding = { d: { id: 'rolling-' + p.id, date: isoDate(al.y, al.m, al.d), time: '23:59', zone: tz, category: 'deadline', derived: true, snippet: 'Rolling admissions', note: '' }, ms: localToUtc(tz, al.y, al.m, al.d, 23, 59) };
      res.short = 'a target date for rolling admissions';
      res.reason = 'Rolling admissions with no date left: a target ' + (profile.rollingDays || 28) + ' days from today, because places go as they fill.';
    } else if (app.length) {
      res.closed = true; res.kind = 'closed';
      res.reason = 'Every deadline found has passed.';
    } else {
      res.kind = 'none';
      res.reason = 'No deadline found yet.';
    }
    return res;
  }

  // ------------------------------------------------------------------ requirement checks
  var GPA_FOR_CLASS = { 'First': 3.7, '2:1': 3.3, '2:2': 3.0, 'Third': 2.5 };
  var PERCENT_FOR_CLASS = { 'First': 70, '2:1': 60, '2:2': 50, 'Third': 40 };
  function classFromProfile(deg) {
    if (!deg) return null;
    if (deg.classification && own(CLASS_ORDER, deg.classification)) return deg.classification;
    if (deg.percent != null && deg.percent !== '') { var pc = parseFloat(deg.percent); return pc >= 70 ? 'First' : pc >= 60 ? '2:1' : pc >= 50 ? '2:2' : 'Third'; }
    if (deg.gpa != null && deg.gpa !== '') { var g = parseFloat(deg.gpa); return g >= 3.7 ? 'First' : g >= 3.3 ? '2:1' : g >= 3.0 ? '2:2' : 'Third'; }
    return null;
  }

  function checkRequirements(p, profile, bindingMs, asOfMs) {
    profile = profile || {};
    var out = [];
    var deg = profile.degree || {};
    if (p.academic) {
      var need = p.academic.minClass;
      var have = classFromProfile(deg);
      var label = deg.predicted ? 'predicted' : 'achieved';
      var fromForeignPercent = !(deg.classification && own(CLASS_ORDER, deg.classification)) && deg.percent != null && deg.percent !== '' && deg.country && deg.country !== 'United Kingdom' && deg.country !== 'Ireland';
      if (need && have && fromForeignPercent) {
        out.push({ key: 'degree', level: 'check', title: 'Degree', text: 'They ask for ' + (need === 'First' ? 'a first' : 'a ' + need) + ' or equivalent. Your ' + deg.percent + '% is on the ' + deg.country + ' scale, and each university converts differently: look up their equivalence for ' + deg.country + '.', snippet: p.academic.snippet });
      } else if (need && have) {
        if (CLASS_ORDER[have] >= CLASS_ORDER[need]) out.push({ key: 'degree', level: 'meets', title: 'Degree', text: 'They ask for ' + (need === 'First' ? 'a first' : 'a ' + need) + ' or equivalent; your ' + label + ' result is ' + (have === 'First' ? 'a first' : 'a ' + have) + (deg.percent ? ' (' + deg.percent + '%)' : '') + '.', snippet: p.academic.snippet });
        else out.push({ key: 'degree', level: 'short', title: 'Degree', text: 'They ask for ' + (need === 'First' ? 'a first' : 'a ' + need) + ' or equivalent; your ' + label + ' result is ' + (have === 'First' ? 'a first' : 'a ' + have) + (deg.percent ? ' (' + deg.percent + '%)' : '') + '. Ask admissions whether they would still consider you before spending the fee.', snippet: p.academic.snippet });
      } else if (p.academic.gpa && deg.gpa) {
        var ok = parseFloat(deg.gpa) / (deg.gpaScale || 4) >= p.academic.gpa / (p.academic.gpaScale || 4);
        out.push({ key: 'degree', level: ok ? 'meets' : 'short', title: 'Degree', text: 'They ask for a GPA of ' + gpaText(p.academic) + '; yours is ' + deg.gpa + '.', snippet: p.academic.snippet });
      } else if (p.academic.gpa && have) {
        var eq = GPA_FOR_CLASS[have];
        out.push({ key: 'degree', level: eq >= p.academic.gpa ? 'meets' : 'check', title: 'Degree', text: 'They ask for a GPA of ' + gpaText(p.academic) + '. A UK ' + have + ' is usually treated as about ' + eq.toFixed(1) + ', but each university converts differently: check their equivalence page.', snippet: p.academic.snippet });
      } else if ((p.academic.grade || p.academic.percent != null) && have) {
        var theirs = p.academic.grade ? 'a ' + p.academic.grade + ' average' + (p.academic.percent != null ? ' (' + p.academic.percent + '%)' : '') : 'an average of ' + p.academic.percent + '%';
        out.push({ key: 'degree', level: 'check', title: 'Degree', text: 'They ask for ' + theirs + ' on their own grading scale. Grades convert differently between countries: look up their equivalence for a ' + (have === 'First' ? 'first' : have) + (deg.percent ? ' (' + deg.percent + '%)' : '') + ' before you pay the fee.', snippet: p.academic.snippet });
      } else {
        out.push({ key: 'degree', level: 'check', title: 'Degree', text: 'Entry requirement found but your degree result is not filled in under Your details.', snippet: p.academic.snippet });
      }
    }
    if (p.english) {
      var e = p.english, en = profile.english || {};
      var waived = false;
      if (e.waiver && deg.englishTaught) {
        var c = deg.country || '';
        if (e.waiver.ukOnly) waived = c === 'United Kingdom';
        else if (e.waiver.englishMajority) waived = ENGLISH_MAJORITY.indexOf(c) >= 0;
        else waived = true;
      }
      var tests = Object.keys(e.tests);
      if (waived && deg.predicted && /complet|earned|obtained|awarded|graduated/i.test(e.waiver.text)) {
        out.push({ key: 'english', level: 'check', title: 'English', text: 'Probably waived, but the exemption is for a completed degree and yours is still in progress. Ask admissions whether it counts before you book a test.', snippet: e.waiver.text });
      } else if (waived) {
        out.push({ key: 'english', level: 'meets', title: 'English', text: 'Likely waived: your degree is taught in English' + (deg.country ? ' in ' + (deg.country === 'United Kingdom' ? 'the UK' : deg.country) : '') + ' and the page says such applicants are exempt. Keep the email or page that says so.', snippet: e.waiver.text });
      } else if (en.test && en.test !== 'none' && e.tests[en.test]) {
        var req = e.tests[en.test];
        var problems = [];
        if (req.overall != null && en.overall != null && parseFloat(en.overall) < req.overall) problems.push('overall ' + en.overall + ' is below ' + req.overall);
        var comps = req.components || {};
        Object.keys(comps).forEach(function (k) {
          var mine = en.components ? en.components[k] : null;
          if (comps[k] != null && mine != null && mine !== '' && parseFloat(mine) < comps[k]) problems.push(k + ' ' + mine + ' is below ' + comps[k]);
        });
        var expired = null;
        if (e.validity && en.date) {
          var ty = parseInt(en.date.slice(0, 4), 10), tm = parseInt(en.date.slice(5, 7), 10), td = parseInt(en.date.slice(8, 10), 10);
          var expiresDay = dayNumber(ty + e.validity.years, tm, Math.min(td, daysInMonth(ty + e.validity.years, tm)));
          var refDay, refText;
          if (e.validity.from === 'application' && bindingMs) { var bl = utcToLocal(profile.timeZone || 'Europe/London', bindingMs); refDay = dayNumber(bl.y, bl.m, bl.d); refText = 'when you apply'; }
          else if (p.start) { refDay = dayNumber(p.start.y, p.start.m, p.start.d || 1); refText = 'when the programme starts'; }
          if (refDay != null && expiresDay < refDay) { var ex = fromDayNumber(expiresDay); var yw = ['', 'one', 'two', 'three'][e.validity.years] || e.validity.years; expired = 'your ' + en.test + ' from ' + fmtDay(ttLocal(en.date)) + ' will be more than ' + yw + ' year' + (e.validity.years === 1 ? '' : 's') + ' old ' + refText + ' (it ' + (asOfMs != null && expiresDay < Math.floor((asOfMs + offsetAt(profile.timeZone || 'Europe/London', asOfMs) * MIN) / DAY) ? 'lapsed' : 'lapses') + ' on ' + fmtDay(ex) + ')'; }
        }
        if (problems.length || expired) {
          var parts = problems.slice();
          if (expired) parts.push(expired);
          out.push({ key: 'english', level: 'short', title: 'English', text: 'Not yet: ' + parts.join('; ') + '. Book a new test now: results usually take about two weeks.', snippet: e.snippet, needsTest: true });
        } else {
          out.push({ key: 'english', level: 'meets', title: 'English', text: 'Your ' + en.test + ' ' + en.overall + ' meets what they ask' + (req.overall != null ? ' (' + req.overall + (Object.keys(comps).length ? ' with component minimums' : '') + ')' : '') + '.', snippet: e.snippet });
        }
      } else if (en.test && en.test !== 'none') {
        out.push({ key: 'english', level: 'check', title: 'English', text: 'They list ' + (tests.length ? tests.join(', ') : 'an English requirement' + (e.cefr ? ' at ' + e.cefr : '')) + '; your test is ' + en.test + '. Check that they accept it and what score.', snippet: e.snippet });
      } else if (e.waiver) {
        out.push({ key: 'english', level: 'check', title: 'English', text: 'There is an exemption, but your details do not say your degree is taught in English. Check whether it applies to you.', snippet: e.waiver.text });
      } else if ((/first language is not English|whose (?:first|native) language|non-native|not a native speaker|English is not your (?:first|native) language/i.test(e.snippet || '') && (ENGLISH_MAJORITY.indexOf(profile.homeCountry) >= 0 || (deg.englishTaught && ENGLISH_MAJORITY.indexOf(deg.country) >= 0))) ||
        (p.country && p.country === profile.homeCountry && ENGLISH_MAJORITY.indexOf(p.country) >= 0 && deg.englishTaught && deg.country === p.country)) {
        // a home applicant with a degree taught in English at home, at an English-speaking university
        out.push({ key: 'english', level: 'meets', title: 'English', text: 'Probably not needed: the test is for applicants whose first language is not English. If English is yours, check the portal does not ask for one anyway.', snippet: e.snippet });
      } else {
        out.push({ key: 'english', level: deg.englishTaught ? 'check' : 'short', title: 'English', text: (deg.englishTaught ? 'Your degree is taught in English, but the page lists no exemption. Ask admissions whether it counts, or book a test: ' : 'You will need a test: ') + (tests.length ? tests.map(function (k) { return k + (e.tests[k].overall ? ' ' + e.tests[k].overall : ''); }).join(' or ') : 'see the page') + '.', snippet: e.snippet, needsTest: !deg.englishTaught });
      }
    }
    ['gre', 'gmat'].forEach(function (k) {
      var d = p.documents[k];
      if (!d) return;
      var has = profile.tests && profile.tests[k];
      if (d.status === 'required' && !has) out.push({ key: k, level: 'short', title: k.toUpperCase(), text: k.toUpperCase() + ' required and none listed in your details. Allow four to six weeks to book and sit it.', snippet: d.snippet });
      else if (d.status === 'optional' && !has) out.push({ key: k, level: 'info', title: k.toUpperCase(), text: k.toUpperCase() + ' optional or recommended here: you can apply without it.', snippet: d.snippet });
      else if (has) out.push({ key: k, level: 'meets', title: k.toUpperCase(), text: 'You have a ' + k.toUpperCase() + ' score to send.', snippet: d.snippet });
    });
    return out;
  }
  function gpaText(a) { return a.gpa.toFixed(1) + '/' + (a.gpaScale || 4).toFixed(1); }
  function ttLocal(iso) { return { y: parseInt(iso.slice(0, 4), 10), m: parseInt(iso.slice(5, 7), 10), d: parseInt(iso.slice(8, 10), 10) }; }

  // ------------------------------------------------------------------ referees
  function refNeed(p) {
    var r = p.references;
    if (!r) return { count: 0, academic: 0, professional: 0, unknown: true };
    return { count: r.count == null ? 2 : r.count, academic: r.academic || 0, professional: r.professional || 0, unknown: r.count == null };
  }
  // When a scholarship date binds, an allowance of "N days after the deadline" is not
  // counted on top of it: references are asked for by the scholarship date, to be safe.
  function refDueMs(p, bindingMs, fundingBound) {
    var r = p.references;
    if (!bindingMs) return null;
    if (r && r.due && r.due.kind === 'offset') return fundingBound ? bindingMs : bindingMs + r.due.days * DAY;
    if (r && r.due && r.due.kind === 'before-submit') return bindingMs - 3 * DAY;
    var refDates = p.dates.filter(function (d) { return d.include !== false && d.category === 'reference'; }).map(dateInstant).sort(function (a, b) { return a - b; });
    if (refDates.length) return refDates[0];
    return bindingMs;
  }
  function planReferees(items, referees, overrides) {
    overrides = overrides || {};
    var load = {};
    referees.forEach(function (r) { load[r.id] = 0; });
    var assign = {}, short = {};
    var order = items.slice().sort(function (a, b) { return (a.bindingMs || Infinity) - (b.bindingMs || Infinity); });
    order.forEach(function (it) {
      var p = it.p, need = refNeed(p);
      if (overrides[p.id]) {
        assign[p.id] = overrides[p.id].filter(function (id) { return load[id] != null; });
        assign[p.id].forEach(function (id) { load[id]++; });
      } else {
        var chosen = [];
        var byLoad = function (kind) {
          return referees.filter(function (r) { return (!kind || r.kind === kind) && chosen.indexOf(r.id) < 0; })
            .map(function (r, i) { return { r: r, i: referees.indexOf(r) }; })
            .sort(function (a, b) { return load[a.r.id] - load[b.r.id] || a.i - b.i; });
        };
        var a = byLoad('academic');
        for (var i = 0; i < need.academic && i < a.length; i++) chosen.push(a[i].r.id);
        var pr = byLoad('professional');
        for (var j = 0; j < need.professional && j < pr.length; j++) chosen.push(pr[j].r.id);
        while (chosen.length < need.count) {
          var rest = byLoad(null).sort(function (x, y) { return (x.r.kind === 'academic' ? 0 : 1) - (y.r.kind === 'academic' ? 0 : 1) || load[x.r.id] - load[y.r.id] || x.i - y.i; });
          if (!rest.length) break;
          chosen.push(rest[0].r.id);
        }
        assign[p.id] = chosen;
        chosen.forEach(function (id) { load[id]++; });
      }
      var got = assign[p.id].map(function (id) { return referees.filter(function (r) { return r.id === id; })[0]; }).filter(Boolean);
      var gotA = got.filter(function (r) { return r.kind === 'academic'; }).length;
      var gotP = got.filter(function (r) { return r.kind === 'professional'; }).length;
      var msgs = [];
      if (got.length < need.count) msgs.push('needs ' + need.count + ' referee' + (need.count === 1 ? '' : 's') + ', ' + got.length + ' assigned');
      if (gotA < need.academic) msgs.push('needs ' + need.academic + ' academic, ' + gotA + ' assigned');
      if (gotP < need.professional) msgs.push('needs ' + need.professional + ' professional, ' + gotP + ' assigned');
      if (msgs.length) short[p.id] = msgs;
    });
    return { assign: assign, shortfall: short, load: load };
  }
  function salutation(name) {
    var n = squash(name);
    var m = /^(Dr|Prof(?:essor)?|Mr|Mrs|Ms|Mx|Miss|Sir|Dame)\.?\s+(?:[A-Z][a-z]*\.?\s+)*?([A-Z][\w'\u00c0-\u017f-]+)$/.exec(n);
    if (m) return (m[1] === 'Professor' ? 'Professor' : m[1].replace(/^Prof$/, 'Professor')) + ' ' + m[2];
    return n.split(' ')[0] || n;
  }

  function refereeLetters(analysis, profile, opts) {
    opts = opts || {};
    var me = squash(profile && profile.name) || 'Your name';
    return analysis.referees.map(function (rr) {
      var r = rr.referee;
      var entries = rr.entries;
      var n = entries.length;
      var lines = [];
      if (!n) return { refereeId: r.id, subject: '', body: '', chases: [] };
      var first = entries[0];
      var subject = 'Reference request: ' + n + ' application' + (n === 1 ? '' : 's') + ', first due ' + fmtDay(utcToLocal(r.timeZone || 'Europe/London', first.dueMs)).replace(/ \d{4}$/, '');
      lines.push('Dear ' + salutation(r.name) + ',');
      lines.push('');
      lines.push('Thank you again for agreeing to support my applications. To make this as easy as I can, here is everything in one place.');
      lines.push('');
      var portal = entries.filter(function (e) { return e.method === 'portal'; }).length;
      lines.push(n === 1 ? 'I am applying to one programme that needs your reference' + (portal ? '. The university will email you its own link once I register you, so please look out for that email (it sometimes lands in junk).' : '.') :
        'I am applying to ' + n + ' programmes' + (portal ? '. ' + (portal === n ? 'Each' : portal === 1 ? 'One of them' : portal + ' of them') + ' will email you ' + (portal === 1 ? 'its' : 'their') + ' own link once I register you, so please look out for ' + (portal === 1 ? 'that email' : portal + ' separate emails') + ' (they sometimes land in junk).' : '.'));
      var firstReg = entries.filter(function (e) { return e.method === 'portal'; }).map(function (e) { return e.registerByDay; }).sort()[0];
      var lateOnes = entries.filter(function (e) { return e.late; }).length;
      if (firstReg && firstReg <= analysis.today) lines.push('The first should arrive in the next day or two.');
      else if (firstReg) lines.push('The first should arrive by ' + fmtDay(ttLocal(firstReg), true) + '.');
      if (lateOnes) lines.push('I am sorry that ' + (n === 1 ? 'this comes' : lateOnes === 1 ? 'one of them comes' : lateOnes === n ? 'they all come' : lateOnes + ' of them come') + ' with less notice than I would have liked.');
      lines.push('');
      entries.forEach(function (e, i) {
        var due = utcToLocal(r.timeZone || 'Europe/London', e.dueMs);
        var theirs = utcToLocal(e.zone, e.dueMs);
        lines.push((i + 1) + '. ' + e.title + ', ' + e.institution);
        lines.push('   Due: ' + fmtDay(due, true) + ', ' + fmtTime(due) + ' your time' + (e.zone !== (r.timeZone || 'Europe/London') ? ' (' + fmtTime(theirs) + ' ' + theirs.abbr + ' there)' : ''));
        lines.push('   How: ' + (e.method === 'upload' ? 'please send the letter to me as a signed PDF on headed paper and I will upload it' : e.method === 'post' ? 'by post, details to follow' : 'the university emails you a link to its own form'));
        if (e.note) lines.push('   Note: ' + e.note);
      });
      lines.push('');
      lines.push(opts.attachments === false ? 'I can send my CV and a draft of my statement if that would help.' : 'I have attached my CV and a draft of my personal statement in case they are useful.');
      lines.push('If any of these dates is difficult, please tell me and I will ask the university about flexibility.');
      lines.push('');
      lines.push('With many thanks,');
      lines.push(me);
      var chases = entries.map(function (e) {
        var due = utcToLocal(r.timeZone || 'Europe/London', e.dueMs);
        return {
          programmeId: e.programmeId, day: e.chaseDay,
          subject: 'Gentle reminder: reference for ' + e.institution + ' due ' + fmtDay(due).replace(/ \d{4}$/, ''),
          body: ['Dear ' + salutation(r.name) + ',', '', 'A quick, gentle reminder that the reference for ' + e.title + ' at ' + e.institution + ' is due on ' + fmtDay(due, true) + ' at ' + fmtTime(due) + ' your time.', e.method === 'portal' ? 'The link came from the university\'s application system; if you cannot find it, tell me and I will ask them to resend it.' : 'If it is easier, I am happy to take the letter as a PDF and upload it myself.', '', 'Thank you so much,', me].join('\n')
        };
      });
      return { refereeId: r.id, subject: subject, body: lines.join('\n'), chases: chases };
    });
  }

  // ------------------------------------------------------------------ statements
  function countWords(text) {
    var t = trim(String(text || ''));
    if (!t) return 0;
    return t.split(/\s+/).filter(function (w) { return /[A-Za-z0-9\u00c0-\u024f]/.test(w); }).length;
  }
  function countChars(text, spaces) {
    var t = trim(String(text || '').replace(/\r\n?/g, '\n'));
    if (spaces === false) return t.replace(/\s/g, '').length;
    return t.length;
  }
  var GENERIC_NAME_WORDS = /^(university|universit\u00e4t|of|the|institute|school|college|graduate|business|management|technology|sciences?|and|for|in|at|academy|polytechnic|hochschule|economics|studies|centre|center|faculty|department|london|city|national|royal|new|state|unnamed|institution|engineering|politics|design|arts?|law|medicine|education|health|public|policy|international|global|digital|applied|advanced|campus|online|open|united|kingdom|states|republic)$/i;
  var PLACE_WORDS = (function () { var w = {}; COUNTRIES.forEach(function (c) { c.split(' ').forEach(function (x) { w[lower(x)] = true; }); }); ['zurich', 'boston', 'scotland', 'england', 'wales', 'europe', 'asia', 'uk', 'usa'].forEach(function (x) { w[x] = true; }); return w; })();
  // "Coast" in "Kowhai Coast University" is not something to flag in another statement
  var LANDSCAPE_WORDS = /^(?:coast|bay|lake|river|valley|hills?|park|north|south|east|west|northern|southern|eastern|western|saint|mount|port|island|harbour|vale|abbey|city|central)$/i;
  function distinctiveNames(p) {
    var names = [];
    if (p.institution && !/^Unnamed institution/.test(p.institution)) {
      names.push(p.institution);
      p.institution.split(/[\s,()]+/).forEach(function (w) { if (w.length >= 4 && !GENERIC_NAME_WORDS.test(w) && !LANDSCAPE_WORDS.test(w) && !Object.prototype.hasOwnProperty.call(PLACE_WORDS, lower(w)) && /^[A-Z]/.test(w)) names.push(w); });
      if (names.length === 1) {
        var core = trim(p.institution.split(/\s+/).filter(function (w) { return !GENERIC_NAME_WORDS.test(w); }).join(' '));
        if (core.length >= 4 && core !== p.institution) names.push(core);
      }
    }
    return uniq(names);
  }
  function checkDraft(text, p, all) {
    var res = { words: countWords(text), chars: countChars(text, true), charsNoSpaces: countChars(text, false), limit: null, limitState: 'none', over: 0, leftovers: [], mentionsOwn: false, placeholders: [], topics: [], missingTopics: [] };
    var stmt = p.documents && p.documents.statement;
    var limit = stmt && stmt.limit;
    if (limit) {
      res.limit = limit;
      var n = limit.unit === 'characters' ? (limit.spaces === false ? res.charsNoSpaces : res.chars) : limit.unit === 'pages' ? Math.ceil(res.words / wordsPerPage(limit) * 10) / 10 : res.words;
      res.measure = n;
      if (limit.max != null && n > limit.max) { res.limitState = 'over'; res.over = Math.round((n - limit.max) * 10) / 10; }
      else if (limit.min != null && n < limit.min) { res.limitState = 'under'; res.over = Math.round((limit.min - n) * 10) / 10; }
      else if (limit.max != null && n < limit.max * 0.7) res.limitState = 'short';
      else res.limitState = 'fits';
    }
    var own = distinctiveNames(p);
    own.forEach(function (nm) { if (new RegExp('\\b' + nm.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b', 'i').test(text)) res.mentionsOwn = true; });
    var ownLower = own.map(lower);
    all.forEach(function (q) {
      if (q.id === p.id) return;
      distinctiveNames(q).forEach(function (nm) {
        if (ownLower.indexOf(lower(nm)) >= 0) return;
        var re = new RegExp('\\b' + nm.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b', 'g');
        var c = (text.match(re) || []).length;
        if (c && !res.leftovers.some(function (x) { return lower(x.name) === lower(nm) || lower(x.name).indexOf(lower(nm)) >= 0; })) res.leftovers.push({ name: nm, count: c, from: q.institution });
      });
    });
    res.leftovers = res.leftovers.filter(function (x) { return !res.leftovers.some(function (y) { return y !== x && y.name.length > x.name.length && lower(y.name).indexOf(lower(x.name)) >= 0; }); });
    // "Bukit" and "Serene" from one university are one leftover
    var merged = [];
    res.leftovers.forEach(function (x) {
      var m0 = merged.filter(function (y) { return y.from === x.from; })[0];
      if (!m0) { merged.push(x); return; }
      var parts = m0.name.split(' ').concat([x.name]).sort(function (a, b) { return x.from.indexOf(a) - x.from.indexOf(b); });
      m0.name = parts.join(' ');
      m0.count = Math.max(m0.count, x.count);
    });
    res.leftovers = merged;
    var ph = /\[[^\]\n]{1,40}\]|\bX{3,}\b|\bTODO\b|\bTBC\b|<[A-Z][^>\n]{1,30}>|\binsert (?:name|programme|university)\b/gi, m;
    while ((m = ph.exec(text)) !== null) res.placeholders.push(m[0]);
    res.topics = topicsInText(text);
    res.missingTopics = (p.topics || []).filter(function (k) { return res.topics.indexOf(k) < 0; });
    return res;
  }
  // Plan the cut from a longer draft to one programme's limit, paragraph by paragraph.
  function paragraphsOf(text) {
    var t = String(text || '').replace(/\r\n?/g, '\n').replace(/^\s+|\s+$/g, '');
    if (!t) return [];
    var parts = /\n\s*\n/.test(t) ? t.split(/\n\s*\n/) : t.split(/\n/);
    return parts.map(function (x) { return trim(x); }).filter(Boolean);
  }
  // A topic counts as answered when its words score 2 or more; a phrase scores 2 on its own.
  function topicsInText(text) {
    var l = lower(text), out = [];
    TOPICS.forEach(function (t) { var hits = t.words.reduce(function (m, w) { return m + (l.indexOf(w) >= 0 ? (w.indexOf(' ') >= 0 ? 2 : 1) : 0); }, 0); if (hits >= 2) out.push(t.key); });
    return out;
  }
  function tailorPlan(text, p, all) {
    var lim = p.documents && p.documents.statement && p.documents.statement.limit;
    var unit = lim ? (lim.unit === 'characters' ? (lim.spaces === false ? 'characters without spaces' : 'characters') : lim.unit) : 'words';
    var measureOf = function (s) { return unit === 'characters' ? countChars(s, true) : unit === 'characters without spaces' ? countChars(s, false) : countWords(s); };
    var paras = paragraphsOf(text);
    var asked = (p.topics || []).slice();
    var sep = unit === 'characters' ? 2 : 0;
    var own = distinctiveNames(p).map(lower);
    var others = [];
    (all || []).forEach(function (q) { if (q.id !== p.id) distinctiveNames(q).forEach(function (n) { if (own.indexOf(lower(n)) < 0 && others.indexOf(n) < 0) others.push(n); }); });
    var covered = {};
    // greetings, titles and sign-offs frame the letter: kept, never counted as the opening
    var isFrame = function (para) {
      var w = countWords(para);
      return (/^(?:dear|to whom|re:|subject:)/i.test(para) && w <= 14) || (/^(?:yours|kind regards|best wishes|with (?:many )?thanks|many thanks|sincerely|regards|best)\b/i.test(para) && w <= 12) || (w <= 10 && !/[.!?]$/.test(para));
    };
    var frames = paras.map(isFrame);
    var body = paras.map(function (x, i) { return i; }).filter(function (i) { return !frames[i]; });
    var firstBody = body.length ? body[0] : -1, lastBody = body.length > 2 ? body[body.length - 1] : -1;
    var rows = paras.map(function (para, i) {
      var topics = topicsInText(para);
      var names = others.filter(function (n) { return new RegExp('\\b' + n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b').test(para); });
      var ph = para.match(/\[[^\]\n]{1,40}\]|\bX{3,}\b|\bTODO\b|\bTBC\b/g) || [];
      var askedHere = topics.filter(function (k) { return asked.indexOf(k) >= 0; });
      var fresh = askedHere.filter(function (k) { return !covered[k]; });
      fresh.forEach(function (k) { covered[k] = true; });
      var role, reason;
      if (frames[i]) { role = 'frame'; reason = /^(?:dear|to whom)/i.test(para) ? 'Greeting.' : i > firstBody ? 'Sign-off.' : 'Title.'; }
      else if (i === firstBody) { role = 'keep'; reason = 'Opening: sets out why you are applying.' + (fresh.length ? ' Also answers: ' + fresh.map(function (k) { return TOPICS.filter(function (t) { return t.key === k; })[0].label.toLowerCase(); }).join(', ') + '.' : ''); }
      else if (i === lastBody) { role = 'keep'; reason = 'Closing.'; }
      else if (fresh.length) { role = 'keep'; reason = 'Answers: ' + fresh.map(function (k) { return TOPICS.filter(function (t) { return t.key === k; })[0].label.toLowerCase(); }).join(', ') + '.'; }
      else if (askedHere.length) { role = 'trim'; reason = 'Covers what an earlier paragraph already answers.'; }
      else if (!asked.length) { role = 'trim'; reason = 'No questions were found on the page, so this is not checked against them.'; }
      else { role = 'cut'; reason = topics.length ? 'Not something this programme asks about.' : 'Does not answer any of this programme’s questions.'; }
      if (names.length && role === 'keep') { role = 'rewrite'; reason += ' But it is written about ' + names.join(' and ') + ': rewrite it for ' + (distinctiveNames(p)[1] || p.institution) + '.'; }
      return { i: i, measure: measureOf(para), words: countWords(para), topics: topics, asked: askedHere, role: role, reason: reason, names: names, placeholders: ph, excerpt: para.length > 90 ? para.slice(0, 88).replace(/\s+\S*$/, '') + '...' : para };
    });
    var total = rows.reduce(function (m, r) { return m + r.measure; }, 0) + Math.max(0, rows.length - 1) * sep;
    var target = lim && lim.max != null ? (lim.unit === 'pages' ? lim.max * wordsPerPage(lim) : lim.max) : null;
    if (lim && lim.unit === 'pages') unit = 'words';
    var cuts = [], after = total;
    // a few per cent over is a trim, not a lost paragraph
    if (target != null && total > target && total - target > target * 0.05) {
      var order = rows.filter(function (r) { return r.role === 'cut'; }).sort(function (a, b) { return (b.names.length ? 1 : 0) - (a.names.length ? 1 : 0) || b.measure - a.measure || a.i - b.i; })
        .concat(rows.filter(function (r) { return r.role === 'trim'; }).sort(function (a, b) { return (b.names.length ? 1 : 0) - (a.names.length ? 1 : 0) || b.measure - a.measure || a.i - b.i; }));
      for (var k = 0; k < order.length && after > target; k++) { cuts.push(order[k].i); after -= order[k].measure + sep; }
      // put back any cut that is no longer needed, latest first
      for (var j = cuts.length - 1; j >= 0; j--) {
        var back = rows[cuts[j]];
        if (after <= target && after + back.measure + sep <= target) { after += back.measure + sep; cuts.splice(j, 1); }
      }
      cuts.sort(function (a, b) { return a - b; });
    }
    var trimPct = target != null && after > target ? Math.ceil((after - target) / after * 100) : 0;
    var inWhole = topicsInText(text);
    var missing = asked.filter(function (k) { return inWhole.indexOf(k) < 0; });
    return { unit: unit, total: total, target: target, rows: rows, cuts: cuts, after: after, trimPct: trimPct, missing: missing,
      shortened: paras.filter(function (x, i) { return cuts.indexOf(i) < 0; }).join('\n\n') + '\n' };
  }

  // "Master of Science in Environmental Economics" -> "Environmental Economics"
  function subjectOf(title) {
    var t = String(title || '').replace(/\([^)]*\)/g, ' ').replace(/\s+/g, ' ').trim();
    // "MSc", "M.Sc.", "MPhil in ...": a degree abbreviation as a whole word
    t = t.replace(/^(?:M\.?Sc\.?|M\.?A\.?|MPhil|MRes|MBA|M\.?Eng\.?|LLM|MPH|MPA|MPP|MFA|M\.?Ed\.?|M\.?S\.?|PGDip|PGCert|PhD|DPhil)(?=\s|$)\s*/i, '');
    // "Master of Science in X" keeps X; "Master of Public Health" keeps "Public Health"
    t = t.replace(/^Master(?:'s|s)?\s+(?:of|in)\s+(?:Science|Arts|Research|Philosophy|Engineering|Laws|Education|Fine Arts)\s+(?:in|of)\s+/i, '');
    t = t.replace(/^Master(?:'s|s)?(?:\s+(?:of|in))?\s+/i, '');
    t = t.replace(/^(?:in|of)\s+/i, '').trim();
    if (/^(?:Science|Arts|Research|Philosophy|Engineering|Laws|Education|Master(?:'s|s)?)$/i.test(t)) return '';
    return t.length >= 5 ? t : '';
  }

  // Which programme is a draft for? Its name or file name first ("statement for Coldwater",
  // "tavistrand-personal-statement.docx"), otherwise the university it names most often.
  function guessDraftProgrammes(name, text, programmes) {
    var nm = lower(name || '');
    var distinct = function (p) { var n = distinctiveNames(p); return n.length > 1 ? n.slice(1) : n; };
    var byName = programmes.filter(function (p) { return distinct(p).some(function (w) { return nm.indexOf(lower(w)) >= 0; }); });
    if (byName.length) return byName.map(function (p) { return p.id; });
    var best = null, bestN = 0;
    var count = function (w) { return (String(text || '').match(new RegExp('\\b' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b', 'gi')) || []).length; };
    programmes.forEach(function (p) {
      var n = 0;
      distinct(p).forEach(function (w) { n += count(w); });
      // the subject counts double: a statement names what it wants to study more reliably
      // than where (a university it names may be one it studied at before)
      var subj = subjectOf(p.title);
      if (subj) n += 2 * count(subj);
      if (n > bestN) { best = p; bestN = n; }
    });
    return best ? [best.id] : [];
  }

  function statementPlan(programmes) {
    var rows = TOPICS.map(function (t) { return { key: t.key, label: t.label, programmes: [] }; });
    var limits = [];
    programmes.forEach(function (p) {
      (p.topics || []).forEach(function (k) { rows.filter(function (r) { return r.key === k; })[0].programmes.push(p.id); });
      var s = p.documents && p.documents.statement;
      if (s) limits.push({ programmeId: p.id, limit: s.limit, words: wordsEquivalent(s.limit) });
    });
    var maxWords = limits.reduce(function (m, l) { return l.words && l.words > m ? l.words : m; }, 0);
    var minWords = limits.reduce(function (m, l) { return l.words && (m === 0 || l.words < m) ? l.words : m; }, 0);
    return { topics: rows.filter(function (r) { return r.programmes.length; }), limits: limits, masterWords: maxWords, shortestWords: minWords };
  }

  // ------------------------------------------------------------------ the whole picture
  var STATUSES = [
    { key: 'not-started', label: 'Not started', open: true },
    { key: 'drafting', label: 'Drafting', open: true },
    { key: 'ready', label: 'Ready to submit', open: true },
    { key: 'submitted', label: 'Submitted', open: false },
    { key: 'interview', label: 'Interview', open: false },
    { key: 'offer', label: 'Offer', open: false },
    { key: 'accepted', label: 'Accepted', open: false },
    { key: 'rejected', label: 'Unsuccessful', open: false },
    { key: 'declined', label: 'Declined', open: false },
    { key: 'withdrawn', label: 'Not applying', open: false }
  ];
  function statusInfo(k) { return STATUSES.filter(function (s) { return s.key === k; })[0] || STATUSES[0]; }

  // ------------------------------------------------------------------ arrivals: after you apply
  var AFTER = ['submitted', 'interview', 'offer', 'accepted', 'rejected', 'declined'];
  function isoMs(iso, tz, hh, mi) { var l = ttLocal(iso); return localToUtc(tz, l.y, l.m, l.d, hh, mi); }
  function arrivalFor(p, it, prof, asOfMs, tz, settings) {
    if (AFTER.indexOf(p.status) < 0) return null;
    var off = p.offer || {};
    var res = { submittedOn: p.submittedOn || null, expected: null, chase: false, replyByMs: null, depositByMs: null, deposit: null, tuition: null, scholarship: null, net: null, conditions: off.conditions || '', conditionsState: null };
    var aud = it.deadline.audience;
    var dec = p.dates.filter(function (d) { return d.include !== false && d.category === 'decision' && (d.audience === 'all' || d.audience === aud || aud === 'all'); })
      .map(function (d) { return { d: d, ms: dateInstant(d) }; }).sort(function (a, b) { return a.ms - b.ms; });
    if (dec.length) res.expected = { day: localDayOf(dec[0].ms, tz), basis: 'page', text: 'the page gives this date' };
    else if (p.submittedOn) {
      var w = p.decisionWeeks || settings.decisionWeeks || 8;
      var sub = ttLocal(p.submittedOn);
      var e = fromDayNumber(dayNumber(sub.y, sub.m, sub.d) + w * 7);
      res.expected = { day: isoDate(e.y, e.m, e.d), basis: p.decisionWeeks ? 'page' : 'assumed', weeks: w, text: p.decisionWeeks ? 'the page says about ' + w + ' weeks' : 'the page gives no time, so ' + w + ' weeks is assumed' };
    }
    if (res.expected && (p.status === 'submitted' || p.status === 'interview')) {
      var ex = ttLocal(res.expected.day), now = utcToLocal(tz, asOfMs);
      res.chase = dayNumber(ex.y, ex.m, ex.d) + 14 <= dayNumber(now.y, now.m, now.d);
    }
    if (off.replyBy) res.replyByMs = isoMs(off.replyBy, tz, 23, 59);
    res.deposit = off.deposit && off.deposit.amount != null && off.deposit.amount !== '' ? { amount: +off.deposit.amount, currency: off.deposit.currency || 'GBP' } : p.fees && p.fees.deposit ? { amount: p.fees.deposit.amount, currency: p.fees.deposit.currency } : null;
    if (off.depositBy) res.depositByMs = isoMs(off.depositBy, tz, 23, 59);
    else { var dd = p.dates.filter(function (d) { return d.include !== false && d.category === 'deposit'; })[0]; if (dd) res.depositByMs = dateInstant(dd); }
    var tuition = (p.fees && p.fees.tuition) || [];
    var tu = tuition.filter(function (t) { return t.audience === aud; })[0] || tuition.filter(function (t) { return t.audience === 'all'; })[0] || null;
    if (off.tuition && off.tuition.amount != null && off.tuition.amount !== '') tu = { amount: +off.tuition.amount, currency: off.tuition.currency || (tu ? tu.currency : 'GBP') };
    res.tuition = tu ? { amount: tu.amount, currency: tu.currency } : null;
    res.scholarship = off.scholarship && off.scholarship.amount ? { amount: +off.scholarship.amount, currency: off.scholarship.currency || (tu ? tu.currency : 'GBP') } : null;
    if (res.tuition) {
      var same = res.scholarship && res.scholarship.currency === res.tuition.currency;
      res.net = { amount: res.tuition.amount - (same ? res.scholarship.amount : 0), currency: res.tuition.currency, mixed: !!(res.scholarship && !same) };
    }
    if (res.conditions) {
      var need = classIn(res.conditions), have = classFromProfile(prof.degree);
      res.conditionsState = need && have ? (CLASS_ORDER[have] >= CLASS_ORDER[need] ? 'on track' : 'at risk') : 'check';
    }
    return res;
  }
  function decisionChaseEmail(p, arrival, profile) {
    var me = squash(profile && profile.name) || 'Your name';
    var sub = arrival.submittedOn ? fmtDay(ttLocal(arrival.submittedOn), true) : 'earlier this season';
    return {
      subject: 'Application update: ' + p.title + (me !== 'Your name' ? ', ' + me : ''),
      body: ['Dear Admissions team,', '', 'I applied for the ' + p.title + ' on ' + sub + '. I understand you are busy at this time of year, and I would be grateful to know when I might expect a decision, or whether you need anything else from me.', '', 'Thank you for your help.', '', 'Kind regards,', me].join('\n')
    };
  }
  function compareOffers(a) {
    return a.items.filter(function (it) { return (it.p.status === 'offer' || it.p.status === 'accepted') && it.arrival; })
      .map(function (it) { return { programmeId: it.p.id, institution: it.p.institution, title: it.p.title, arrival: it.arrival }; })
      .sort(function (x, y) { return (x.arrival.replyByMs || Infinity) - (y.arrival.replyByMs || Infinity); });
  }

  function asOfMsOf(project, nowMs) {
    var prof = project.profile || {};
    var tz = prof.timeZone || 'Europe/London';
    if (project.asOf) {
      var m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(project.asOf);
      if (m) return localToUtc(tz, +m[1], +m[2], +m[3], m[4] ? +m[4] : 9, m[5] ? +m[5] : 0);
    }
    return nowMs == null ? Date.now() : nowMs;
  }

  function addDays(ms, days) { return ms + days * DAY; }
  function localDayOf(ms, tz) { var l = utcToLocal(tz, ms); return isoDate(l.y, l.m, l.d); }

  function analyse(project, nowMs) {
    var prof = project.profile || {};
    var tz = prof.timeZone || 'Europe/London';
    var asOfMs = asOfMsOf(project, nowMs);
    var asOfLocal = utcToLocal(tz, asOfMs);
    var todayIso = isoDate(asOfLocal.y, asOfLocal.m, asOfLocal.d);
    var settings = project.settings || {};
    var chaseDays = settings.chaseDays == null ? 7 : settings.chaseDays;
    var progs = project.programmes || [];
    var refs = project.referees || [];
    // a page that gave no time zone is read in yours, so it moves when yours does
    progs.forEach(function (p) {
      if (p.zoneSource !== 'yours' || p.zone === tz) return;
      var was = p.zone;
      (p.dates || []).forEach(function (d) { if (d.zoneSource === 'yours' || (d.zoneSource !== 'stated' && d.zone === was)) d.zone = tz; });
      p.zone = tz;
    });
    var items = progs.map(function (p) {
      var dl = bindingDeadline(p, prof, asOfMs);
      return { p: p, deadline: dl, bindingMs: dl.binding ? dl.binding.ms : null, bindingZone: dl.binding && zoneInfo(dl.binding.d.zone) ? dl.binding.d.zone : p.zone };
    });
    var activeItems = items.filter(function (it) { return statusInfo(it.p.status).open; });
    var plan = planReferees(activeItems, refs, project.assignments || {});
    var drafts = project.drafts || [];
    var done = project.done || {};
    var allTasks = [];

    items.forEach(function (it) {
      var p = it.p;
      it.status = statusInfo(p.status);
      it.checks = checkRequirements(p, prof, it.bindingMs, asOfMs);
      if (p.trackerDeadline && it.bindingMs && it.status.open) {
        var bTheirs = localDayOf(it.bindingMs, p.zone);
        if (p.trackerDeadline > bTheirs) it.checks.unshift({ key: 'tracker', level: 'check', title: 'Your tracker', text: 'Your own tracker says ' + fmtDay(ttLocal(p.trackerDeadline)) + ', but the date that binds is ' + fmtDay(ttLocal(bTheirs)) + ' (' + it.deadline.short + '). Update your tracker.', snippet: 'From your tracker' });
        else if (p.trackerDeadline < bTheirs) it.checks.unshift({ key: 'tracker', level: 'info', title: 'Your tracker', text: 'Your own tracker aims for ' + fmtDay(ttLocal(p.trackerDeadline)) + '; the latest safe date is ' + fmtDay(ttLocal(bTheirs)) + ' (' + it.deadline.short + '). Aiming early is fine.', snippet: 'From your tracker' });
      }
      it.refNeed = refNeed(p);
      it.refIds = plan.assign[p.id] || [];
      it.refShort = plan.shortfall[p.id] || [];
      it.refDueMs = refDueMs(p, it.bindingMs, it.deadline.kind === 'funding');
      it.drafts = drafts.filter(function (d) { return (d.programmeIds || []).indexOf(p.id) >= 0; }).map(function (d) { return { draft: d, check: checkDraft(d.text, p, progs) }; });
      it.leftMs = it.bindingMs ? it.bindingMs - asOfMs : null;
      var tasks = [];
      var add = function (kind, ms, title, detail, extra) {
        var day = localDayOf(ms, tz);
        var id = p.id + ':' + kind;
        var t = { id: id, programmeId: p.id, kind: kind, day: day, title: title, detail: detail || '', done: !!done[id], overdue: day < todayIso };
        if (extra) for (var k in extra) t[k] = extra[k];
        tasks.push(t);
      };
      if (it.status.open && it.bindingMs) {
        var b = it.bindingMs;
        var names = it.refIds.map(function (id) { var r = refs.filter(function (x) { return x.id === id; })[0]; return r ? r.name : id; });
        if (it.refNeed.count > 0 && it.refDueMs) {
          var lead = it.refIds.reduce(function (m, id) { var r = refs.filter(function (x) { return x.id === id; })[0]; return Math.max(m, r && r.leadDays != null ? r.leadDays : 21); }, 0) || 21;
          var method = p.references && p.references.method;
          add('referees', it.refDueMs - lead * DAY, method === 'upload' ? 'Ask referees for letters' : 'Register referees in the portal', names.length ? names.join(', ') + ' (' + lead + ' days\' notice)' : 'No referee assigned yet');
          add('chase', it.refDueMs - chaseDays * DAY, 'Chase any missing references', names.join(', '));
        }
        var tr = p.documents.transcript;
        if (tr && tr.status === 'required' && tr.notes.some(function (n) { return n === 'official' || n === 'certified copies'; })) add('transcript', b - 10 * DAY, tr.notes.indexOf('certified copies') >= 0 ? 'Order certified copies of your transcripts' : 'Order official transcripts', 'Registry offices can take up to two weeks.' + (tr.notes.indexOf('translation if not in English') >= 0 ? ' Add certified translations if they are not in English.' : ''));
        var eng = it.checks.filter(function (c) { return c.key === 'english' && c.needsTest; })[0];
        if (eng) add('english', Math.max(asOfMs, b - 21 * DAY), 'Book an English test', 'Results usually take about two weeks.');
        ['gre', 'gmat'].forEach(function (k) { if (it.checks.some(function (c) { return c.key === k && c.level === 'short'; })) add(k, Math.max(asOfMs, b - 35 * DAY), 'Book the ' + k.toUpperCase(), 'Scores take up to two weeks to reach the university.'); });
        if (p.documents.statement) add('statement', b - 3 * DAY, 'Finish the ' + (p.documents.statement.limit ? lower(DOC_BY_KEY.statement.label) + ' (' + describeLimit(p.documents.statement.limit) + ')' : 'statement'), it.drafts.length ? it.drafts.map(function (d) { return d.check.limitState === 'over' ? 'over the limit by ' + d.check.over : d.check.leftovers.length ? 'still names ' + d.check.leftovers[0].name : 'draft in hand'; }).join('; ') : 'No draft linked yet.');
        var fee = p.fees && p.fees.application;
        add('submit', b - 1 * DAY, 'Submit the application', 'A day early, in case the portal struggles on the night.' + (fee ? ' Fee: ' + fmtMoney(fee.amount, fee.currency) + '.' : ''));
        if (prof.needFunding) it.deadline.fundingSeparate.forEach(function (f, i) { add('funding' + (i ? i : ''), f.ms - 3 * DAY, 'Funding application', 'Separate form, due ' + fmtInstant(f.ms, tz) + ' your time.' + (p.offerFirst ? ' Needs an offer first.' : '')); });
      }
      it.arrival = arrivalFor(p, it, prof, asOfMs, tz, settings);
      var ar = it.arrival;
      if (ar) {
        if (ar.chase) add('decision-chase', asOfMs, 'Ask admissions for an update', 'You expected to hear by ' + fmtDay(ttLocal(ar.expected.day)) + ' (' + ar.expected.text + ').');
        if (p.status === 'offer') {
          if (ar.replyByMs) add('reply', ar.replyByMs - 2 * DAY, 'Reply to the offer', 'Accept, decline or ask for more time before ' + fmtInstant(ar.replyByMs, tz) + '.');
          else add('reply', asOfMs + 7 * DAY, 'Find the reply-by date', 'Offers usually have one: it is in the offer letter or the portal.');
          if (ar.deposit && ar.depositByMs) add('deposit', ar.depositByMs - 2 * DAY, 'Pay the deposit (' + fmtMoney(ar.deposit.amount, ar.deposit.currency) + ')', 'Only if you are accepting this offer.');
          if (ar.conditionsState === 'at risk') add('conditions', asOfMs + 7 * DAY, 'Talk to them about the conditions', 'The offer asks for ' + ar.conditions + ' and your predicted result is lower.');
        }
        if (prof.needFunding && ['submitted', 'interview', 'offer', 'accepted'].indexOf(p.status) >= 0) it.deadline.fundingSeparate.forEach(function (f, i) { add('funding' + (i ? i : ''), f.ms - 3 * DAY, 'Funding application', 'Separate form, due ' + fmtInstant(f.ms, tz) + ' your time.' + (p.offerFirst ? (p.status === 'offer' || p.status === 'accepted' ? ' You hold the offer it needs.' : ' It needs an offer first.') : '')); });
      }
      p.dates.filter(function (d) { return d.include !== false && d.category === 'interview'; }).forEach(function (d, i) {
        if (it.status.key === 'withdrawn' || it.status.key === 'rejected') return;
        add('interview' + (i ? i : ''), dateInstant(d), 'Interview window', d.snippet.slice(0, 120));
      });
      tasks.sort(function (a, b) { return a.day < b.day ? -1 : a.day > b.day ? 1 : 0; });
      it.tasks = tasks;
      it.next = tasks.filter(function (t) { return !t.done; })[0] || null;
      allTasks = allTasks.concat(tasks);
    });

    allTasks.sort(function (a, b) { return a.day < b.day ? -1 : a.day > b.day ? 1 : a.programmeId < b.programmeId ? -1 : a.programmeId > b.programmeId ? 1 : 0; });

    // referees' schedules
    var refPlans = refs.map(function (r) {
      var entries = [];
      items.forEach(function (it) {
        if (!it.status.open || !it.refDueMs) return;
        if ((plan.assign[it.p.id] || []).indexOf(r.id) < 0) return;
        var lead = r.leadDays != null ? r.leadDays : 21;
        var reg = it.refDueMs - lead * DAY;
        entries.push({
          programmeId: it.p.id, title: it.p.title, institution: it.p.institution, zone: it.bindingZone,
          dueMs: it.refDueMs, method: (it.p.references && it.p.references.method) || 'portal',
          registerByDay: localDayOf(reg, tz), chaseDay: localDayOf(it.refDueMs - chaseDays * DAY, tz),
          late: reg < asOfMs,
          note: it.p.references && it.p.references.due && it.p.references.due.kind === 'offset' ? (it.deadline.kind === 'funding' ? 'asked for by the scholarship date to be safe (the page allows ' + it.p.references.due.days + ' days after the main deadline)' : 'references may arrive up to ' + it.p.references.due.days + ' days after the application deadline') : ''
        });
      });
      entries.sort(function (a, b) { return a.dueMs - b.dueMs; });
      return { referee: r, entries: entries, load: entries.length, late: entries.filter(function (e) { return e.late; }).length };
    });

    // weeks strip
    var bindings = items.filter(function (it) { return it.bindingMs && it.bindingMs > asOfMs && it.status.open; });
    var lastMs = bindings.reduce(function (m, it) { return Math.max(m, it.bindingMs); }, asOfMs + 28 * DAY);
    var startDay = dayNumber(asOfLocal.y, asOfLocal.m, asOfLocal.d);
    var monday = startDay - ((weekday(asOfLocal.y, asOfLocal.m, asOfLocal.d) + 6) % 7);
    var lastLocal = utcToLocal(tz, lastMs);
    var endDay = Math.min(dayNumber(lastLocal.y, lastLocal.m, lastLocal.d), monday + 7 * 26 - 1);
    var busy = (prof.busy || []).map(function (b) { return { from: dayNumber.apply(null, b.from.split('-').map(Number)), to: dayNumber.apply(null, b.to.split('-').map(Number)), label: b.label || 'Busy' }; });
    var weeks = [];
    for (var w = monday; w <= endDay; w += 7) {
      var ws = fromDayNumber(w);
      var wk = { start: isoDate(ws.y, ws.m, ws.d), deadlines: [], tasks: 0, busy: '', crunch: false };
      bindings.forEach(function (it) { var l = utcToLocal(tz, it.bindingMs); var dn = dayNumber(l.y, l.m, l.d); if (dn >= w && dn < w + 7) wk.deadlines.push(it.p.id); });
      allTasks.forEach(function (t) { if (t.done) return; var dn = dayNumber.apply(null, t.day.split('-').map(Number)); if (dn >= w && dn < w + 7) wk.tasks++; });
      busy.forEach(function (b) { if (b.from < w + 7 && b.to >= w) wk.busy = b.label; });
      wk.crunch = wk.deadlines.length >= 2 || (wk.deadlines.length >= 1 && !!wk.busy) || wk.tasks >= 6;
      weeks.push(wk);
    }

    // documents
    var docRows = DOC_TYPES.map(function (dt) {
      var cells = {};
      var any = false;
      items.forEach(function (it) { var d = it.p.documents[dt.key]; if (d) { cells[it.p.id] = d; if (d.status === 'required' && it.status.open) any = true; } });
      var have = project.have && project.have[dt.key];
      return { key: dt.key, label: dt.label, tailored: dt.tailored, cells: cells, needed: any, have: !!have };
    }).filter(function (r) { return Object.keys(r.cells).length; });
    var refRow = { key: 'references', label: 'References', cells: {}, needed: false };
    items.forEach(function (it) { if (it.refNeed.count) { refRow.cells[it.p.id] = { status: 'required', notes: [it.refNeed.count + (it.refNeed.academic ? ' (' + it.refNeed.academic + ' academic)' : '')] }; refRow.needed = true; } });

    // fees
    var fees = {};
    items.forEach(function (it) {
      if (!it.status.open && it.p.status !== 'submitted') return;
      var f = it.p.fees && it.p.fees.application;
      if (f) fees[f.currency] = (fees[f.currency] || 0) + f.amount;
    });

    // headline
    var upcoming = items.filter(function (it) { return it.bindingMs && it.bindingMs > asOfMs && it.status.open; }).sort(function (a, b) { return a.bindingMs - b.bindingMs; });
    var first = upcoming[0] || null;
    var headline = null;
    if (first) {
      var fl = utcToLocal(tz, first.bindingMs);
      var tl = utcToLocal(first.bindingZone, first.bindingMs);
      var gap = first.deadline.final && !first.deadline.multiIntake && first.deadline.final.ms > first.bindingMs + DAY ? Math.round((first.deadline.final.ms - first.bindingMs) / DAY) : 0;
      headline = { programmeId: first.p.id, title: first.p.title, institution: first.p.institution, kind: first.deadline.kind, yourDay: fmtDay(fl, true), yourTime: fmtTime(fl), yourAbbr: fl.abbr, theirTime: fmtTime(tl), theirAbbr: tl.abbr, theirZoneLabel: (zoneInfo(first.bindingZone) || {}).label || first.bindingZone, sameZone: offsetAt(first.bindingZone, first.bindingMs) === offsetAt(tz, first.bindingMs), daysBeforeCourse: gap, leftMs: first.bindingMs - asOfMs };
    }
    var refsLate = refPlans.reduce(function (m, r) { return m + r.late; }, 0);
    var shortChecks = items.filter(function (it) { return it.status.open; }).reduce(function (m, it) { return m + it.checks.filter(function (c) { return c.level === 'short'; }).length; }, 0);
    var draftIssues = items.reduce(function (m, it) { return m + it.drafts.filter(function (d) { return d.check.limitState === 'over' || d.check.leftovers.length || d.check.placeholders.length; }).length; }, 0);
    var summary = {
      count: items.length,
      open: items.filter(function (it) { return it.status.open; }).length,
      submitted: items.filter(function (it) { return !it.status.open && it.p.status !== 'withdrawn'; }).length,
      first: headline,
      tasksOpen: allTasks.filter(function (t) { return !t.done; }).length,
      tasksThisWeek: allTasks.filter(function (t) { return !t.done && t.day < localDayOf(asOfMs + 7 * DAY, tz); }).length,
      overdue: allTasks.filter(function (t) { return !t.done && t.overdue; }).length,
      refsLate: refsLate,
      requests: refPlans.filter(function (r) { return r.load; }).length,
      portalEmails: refPlans.reduce(function (m, r) { return m + r.load; }, 0),
      shortChecks: shortChecks,
      draftIssues: draftIssues,
      crunchWeeks: weeks.filter(function (w) { return w.crunch; }).length,
      offers: items.filter(function (it) { return it.p.status === 'offer' || it.p.status === 'accepted'; }).length,
      waiting: items.filter(function (it) { return it.p.status === 'submitted' || it.p.status === 'interview'; }).length,
      toChase: items.filter(function (it) { return it.arrival && it.arrival.chase; }).length,
      fees: fees
    };
    return {
      asOfMs: asOfMs, asOfLocal: asOfLocal, today: todayIso, zone: tz,
      items: items, tasks: allTasks, referees: refPlans, refPlan: plan, weeks: weeks,
      documents: docRows, referencesRow: refRow, statements: statementPlan(items.map(function (it) { return it.p; })),
      fees: fees, summary: summary
    };
  }

  // ------------------------------------------------------------------ CSV
  function detectDelimiter(text) {
    var first = text.split(/\r?\n/).filter(function (l) { return trim(l); })[0] || '';
    var counts = { ',': 0, ';': 0, '\t': 0, '|': 0 };
    var q = false;
    for (var i = 0; i < first.length; i++) { var c = first[i]; if (c === '"') q = !q; else if (!q && counts[c] != null) counts[c]++; }
    var best = ',';
    ['\t', ';', '|', ','].forEach(function (d) { if (counts[d] > counts[best]) best = d; });
    return best;
  }
  function parseCSV(text, delim) {
    text = String(text || '').replace(/^\ufeff/, '');
    delim = delim || detectDelimiter(text);
    var rows = [], row = [], field = '', q = false, i = 0, line = 1, rowLine = 1;
    while (i < text.length) {
      var c = text[i];
      if (q) {
        if (c === '"') { if (text[i + 1] === '"') { field += '"'; i += 2; continue; } q = false; i++; continue; }
        if (c === '\n') line++;
        field += c; i++; continue;
      }
      if (c === '"' && trim(field) === '') { q = true; field = ''; i++; continue; }
      if (c === delim) { row.push(field); field = ''; i++; continue; }
      if (c === '\r') { i++; continue; }
      if (c === '\n') { row.push(field); row.line = rowLine; rows.push(row); row = []; field = ''; i++; line++; rowLine = line; continue; }
      field += c; i++;
    }
    if (field !== '' || row.length) { row.push(field); row.line = rowLine; rows.push(row); }
    return rows;
  }
  function csvCell(v) {
    var s = v == null ? '' : String(v);
    if (/^[=+\-@]/.test(s) && !/^-?\d/.test(s)) s = "'" + s;
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCSV(rows) { return '\ufeff' + rows.map(function (r) { return r.map(csvCell).join(','); }).join('\r\n') + '\r\n'; }

  function normHeader(h) { return lower(h).replace(/[^a-z0-9]+/g, ' ').replace(/^\s+|\s+$/g, ''); }
  var TRACKER_FIELDS = [
    ['institution', ['university', 'uni', 'institution', 'school', 'college', 'institute', 'provider', 'where']],
    ['title', ['programme', 'program', 'course', 'degree', 'title', 'masters', 'master s', 'programme name', 'course name']],
    ['deadline', ['deadline', 'closing date', 'close date', 'closes', 'due', 'due date', 'apply by', 'date']],
    ['time', ['time', 'deadline time', 'closing time']],
    ['zone', ['time zone', 'timezone', 'tz', 'zone']],
    ['status', ['status', 'stage', 'progress', 'state', 'where i am', 'where i m at', 'where im at', 'where i am at', 'my status', 'done']],
    ['fee', ['fee', 'application fee', 'cost', 'app fee']],
    ['url', ['link', 'url', 'website', 'portal', 'page', 'web']],
    ['notes', ['notes', 'note', 'comments', 'comment', 'remarks', 'to do', 'todo']],
    ['country', ['country', 'location', 'city']],
    ['round', ['round']]
  ];
  function mapColumns(headers) {
    var map = {}, used = {};
    var norm = headers.map(normHeader);
    for (var pass = 0; pass < 2; pass++) {
      TRACKER_FIELDS.forEach(function (f) {
        if (map[f[0]] != null) return;
        for (var i = 0; i < norm.length; i++) {
          if (used[i]) continue;
          var h = norm[i];
          var hit = pass === 0 ? f[1].indexOf(h) >= 0 : f[1].some(function (syn) { return syn.length >= 3 && (h.indexOf(syn) >= 0 || (h.length >= 3 && syn.indexOf(h) === 0)); });
          if (hit) { map[f[0]] = i; used[i] = true; return; }
        }
      });
    }
    return map;
  }
  function statusFromText(s) {
    var t = lower(s);
    if (!trim(t) || /not (?:yet )?started|haven'?t started|to ?do|^idea|maybe|thinking/.test(t)) return 'not-started';
    if (/withdr|not applying|dropped|decided against|skip/.test(t)) return 'withdrawn';
    if (/reject|unsuccess|declined by|no offer/.test(t)) return 'rejected';
    if (/accepted offer|firm|enrol/.test(t)) return 'accepted';
    if (/declin/.test(t)) return 'declined';
    if (/offer/.test(t)) return 'offer';
    if (/interview/.test(t)) return 'interview';
    if (/submitted|applied|sent|done|complete/.test(t)) return 'submitted';
    if (/ready/.test(t)) return 'ready';
    if (/draft|writing|in progress|started|wip|working/.test(t)) return 'drafting';
    return 'not-started';
  }
  function parseDateCell(s, opts) {
    var t = trim(s);
    if (!t) return null;
    var ds = findDates(t, opts);
    if (!ds.length) {
      var serial = /^(\d{5})(?:\.\d+)?$/.exec(t);
      if (serial) { var n = parseInt(serial[1], 10); if (n > 30000 && n < 80000) { var dd = fromDayNumber(n - 25569); return { date: isoDate(dd.y, dd.m, dd.d), time: null, ambiguous: false, yearGuessed: false }; } }
      return null;
    }
    var d = ds[0];
    var tm = d.time ? { h: +d.time.slice(0, 2), mi: +d.time.slice(3) } : findTime(t.slice(0, d.start) + ' ' + t.slice(d.end));
    return { date: d.y ? isoDate(d.y, d.m, d.d) : null, m: d.m, d: d.d, time: tm ? pad2(tm.h) + ':' + pad2(tm.mi) : null, ambiguous: d.form === 'numeric-ambiguous', yearGuessed: !d.y };
  }
  // "Submitted 28/11", "Offer (conditional 2:1), reply by 15/01/2027" in a tracker row
  function dayMonthOnly(cell, opts) {
    var m = /^\s*(\d{1,2})[\/.\-](\d{1,2})\s*$/.exec(cell);
    if (!m) return null;
    var a = +m[1], b = +m[2];
    var d = opts && opts.usDates && b <= 31 && a <= 12 ? { m: a, d: b } : { m: b, d: a };
    return d.m >= 1 && d.m <= 12 && d.d >= 1 && d.d <= 31 ? { date: null, m: d.m, d: d.d, yearGuessed: true } : null;
  }
  function pastDate(cell, asOfLocal, opts) {
    var d = parseDateCell(cell, opts) || dayMonthOnly(cell, opts);
    if (!d) return null;
    if (!d.date || d.yearGuessed) {
      var y = asOfLocal.y;
      if (dayNumber(y, d.m, Math.min(d.d, 28)) > dayNumber(asOfLocal.y, asOfLocal.m, asOfLocal.d)) y -= 1;
      return isoDate(y, d.m, d.d);
    }
    return d.date;
  }
  function futureDate(cell, asOfLocal, opts) {
    var d = parseDateCell(cell, opts) || dayMonthOnly(cell, opts);
    if (!d) return null;
    if (!d.date || d.yearGuessed) {
      var y = asOfLocal.y;
      if (dayNumber(y, d.m, Math.min(d.d, 28)) < dayNumber(asOfLocal.y, asOfLocal.m, asOfLocal.d) - 120) y += 1;
      return isoDate(y, d.m, d.d);
    }
    return d.date;
  }
  var DATEISH = '(\\d{1,2}[\\/.\\-]\\d{1,2}(?:[\\/.\\-]\\d{2,4})?|\\d{1,2}(?:st|nd|rd|th)?\\s+[A-Za-z]{3,9}(?:\\s+\\d{4})?|\\d{4}-\\d{2}-\\d{2})';
  function trackerAfter(p, text, asOfLocal, us) {
    var opts = { usDates: us };
    var m = new RegExp('(?:submitted|applied|sent)\\s*(?:on\\s*)?' + DATEISH, 'i').exec(text);
    if (m && AFTER.indexOf(p.status) >= 0) p.submittedOn = pastDate(m[1], asOfLocal, opts);
    if (p.status === 'offer' || p.status === 'accepted') {
      var off = p.offer || {};
      var r = new RegExp('(?:reply|respond|accept|decide)\\s*(?:by|before)\\s*' + DATEISH, 'i').exec(text);
      if (r) off.replyBy = futureDate(r[1], asOfLocal, opts);
      var o = new RegExp('offer\\s*(?:received|made|on)?\\s*' + DATEISH, 'i').exec(text);
      if (o) off.received = pastDate(o[1], asOfLocal, opts);
      var c = /conditional(?:\s+on)?(?:\s+(?:a|an|achieving|getting))?\s+((?:first|2[:.]1|2[:.]2|upper second|lower second)[^,;)]*)/i.exec(text);
      if (c) off.conditions = trim(c[1]);
      else if (/unconditional/i.test(text)) off.conditions = '';
      var s = /scholarship[^,;]{0,30}?((?:\u00a3|\u20ac|\$|S\$|CHF)\s?\d[\d,]*)/i.exec(text);
      if (s) { var mm = moneyIn(s[1]); if (mm) off.scholarship = mm; }
      p.offer = off;
    }
  }
  function importTracker(text, asOfLocal, userZone) {
    var rows = parseCSV(text);
    var problems = [];
    var headerIdx = -1, map = null;
    for (var i = 0; i < Math.min(rows.length, 10); i++) {
      var m = mapColumns(rows[i]);
      if ((m.institution != null || m.title != null) && Object.keys(m).length >= 2) { headerIdx = i; map = m; break; }
    }
    if (headerIdx < 0) return { programmes: [], problems: [{ line: 1, reason: 'No header row found. The first row should name columns such as University, Programme and Deadline.' }], mapping: {}, headers: [] };
    var headers = rows[headerIdx];
    var out = [];
    var anyUs = rows.slice(headerIdx + 1).some(function (r) { var v = map.deadline != null ? r[map.deadline] : ''; var mm = /^(\d{1,2})[\/.\-](\d{1,2})[\/.\-]\d{2,4}/.exec(trim(v || '')); return mm && +mm[2] > 12; });
    rows.slice(headerIdx + 1).forEach(function (r) {
      var get = function (k) { return map[k] != null && r[map[k]] != null ? squash(r[map[k]]) : ''; };
      if (!r.some(function (c) { return trim(c); })) return;
      var inst = get('institution'), title = get('title');
      if (!inst && !title) { problems.push({ line: r.line, reason: 'No university or programme name, so the row was skipped.' }); return; }
      var dl = null, dlText = get('deadline');
      if (dlText) {
        dl = parseDateCell(dlText + (get('time') ? ' ' + get('time') : ''), { usDates: anyUs });
        if (!dl) problems.push({ line: r.line, reason: 'Could not read the deadline "' + dlText + '" for ' + (inst || title) + '. It was added without one.' });
        else {
          if (!dl.date) { var y = asOfLocal.y; if (dayNumber(y, dl.m, Math.min(dl.d, 28)) < dayNumber(asOfLocal.y, asOfLocal.m, asOfLocal.d) - 120) y++; dl.date = isoDate(y, dl.m, dl.d); problems.push({ line: r.line, reason: 'No year in "' + dlText + '": read as ' + plainDate(dl.date) + '.' }); }
          if (dl.ambiguous) problems.push({ line: r.line, reason: '"' + dlText + '" could be day/month or month/day: read as ' + plainDate(dl.date) + ' (day first). Check it.' });
        }
      }
      var zoneCell = get('zone');
      var zoneText = zoneCell || get('time') + ' ' + dlText;
      var zf = zoneCell ? zoneFromCell(zoneCell) : findZone(zoneText);
      if (zoneCell && !zf) problems.push({ line: r.line, reason: 'Could not read the time zone "' + zoneCell + '" for ' + (inst || title) + ': its deadline is read as your own time. Use a name such as Europe/Amsterdam or "Central time".' });
      var country = null;
      var cText = get('country');
      if (cText) { country = COUNTRIES.filter(function (c) { return lower(c) === lower(cText); })[0] || guessCountry(cText) || null; }
      var feeM = moneyIn(get('fee'));
      var p = newManualProgramme({ institution: inst, title: title || 'Programme', country: country, zone: zf ? zf.zone : null, deadline: dl ? dl.date : null, time: dl ? dl.time : null, deadlineSource: 'From your tracker: "' + dlText + '"', status: statusFromText(get('status')), notes: get('notes'), url: get('url'), fee: feeM, sourceName: 'Tracker row ' + r.line, seed: r.line }, asOfLocal, userZone);
      if (dl && dl.ambiguous && p.dates[0]) p.dates[0].ambiguous = true;
      p.trackerStatusText = get('status');
      trackerAfter(p, get('status') + ' ' + get('notes'), asOfLocal, anyUs);
      out.push(p);
    });
    var mapping = {};
    Object.keys(map).forEach(function (k) { mapping[k] = headers[map[k]]; });
    return { programmes: out, problems: problems, mapping: mapping, headers: headers, ignored: headers.filter(function (h, i) { return Object.keys(map).every(function (k) { return map[k] !== i; }) && trim(h); }) };
  }

  // a tracker's time zone cell: "Europe/Amsterdam", "CET", "US Central", "NZ time", "Singapore"
  var ZONE_WORDS = { 'eastern': 'America/New_York', 'us eastern': 'America/New_York', 'east coast': 'America/New_York', 'central': 'America/Chicago', 'us central': 'America/Chicago', 'mountain': 'America/Denver', 'us mountain': 'America/Denver', 'pacific': 'America/Los_Angeles', 'us pacific': 'America/Los_Angeles', 'west coast': 'America/Los_Angeles', 'nz': 'Pacific/Auckland', 'uk': 'Europe/London', 'gmt': 'Europe/London', 'irish': 'Europe/Dublin', 'cet': 'Europe/Paris', 'cest': 'Europe/Paris', 'eet': 'Europe/Helsinki', 'aoe': 'AoE', 'utc': 'UTC' };
  function zoneFromCell(cell) {
    var t = trim(String(cell || ''));
    if (!t) return null;
    if (own(ZONES, t)) return { zone: t };
    var f = findZone(t);
    if (f) return f;
    var low = lower(t).replace(/\s+(?:time|standard time|daylight time)$/, '').replace(/[()]/g, '').replace(/\s+/g, ' ');
    if (own(ZONE_WORDS, low)) return { zone: ZONE_WORDS[low] };
    var c = COUNTRIES.filter(function (x) { return lower(x) === low; })[0];
    if (c) return { zone: COUNTRY_ZONE[c] };
    var ids = Object.keys(ZONES);
    for (var i = 0; i < ids.length; i++) {
      var city = lower(ids[i].split('/').pop().replace(/_/g, ' '));
      if (city === low || lower(ids[i]) === low) return { zone: ids[i] };
    }
    return null;
  }

  function nameTokens(s) { return lower(s).replace(/[^a-z0-9\u00c0-\u024f ]+/g, ' ').split(/\s+/).filter(function (w) { return w.length > 1 && !GENERIC_NAME_WORDS.test(w) && !/^(msc|ma|mba|ms|mres|mphil|llm|in|of|the|and|for|with|degree|programme|program|course)$/.test(w); }); }
  // "env" and "environmental", "sci" and "science": a short word that starts a longer one counts
  function tokenMatch(a, b) {
    if (a === b) return true;
    var s = a.length < b.length ? a : b, l = a.length < b.length ? b : a;
    return s.length >= 3 && l.indexOf(s) === 0;
  }
  function similarity(a, b) {
    var A = nameTokens(a), B = nameTokens(b);
    if (!A.length || !B.length) return 0;
    var inter = A.filter(function (w) { return B.some(function (v) { return tokenMatch(w, v); }); }).length;
    return inter / Math.min(A.length, B.length);
  }
  // "AI" in one title and "Artificial Intelligence" in the other, "MTE" and "Management, Technology and Economics"
  function acronymOf(tokens, title) {
    var words = lower(title).replace(/[^a-z0-9\u00c0-\u024f ]+/g, ' ').split(/\s+/).filter(function (w) { return w && !/^(and|of|the|for|in|with|msc|ma|mba|ms|mres|mphil|llm|pgdip|pgcert|degree|programme|program|course)$/.test(w); });
    var initials = words.map(function (w) { return w.charAt(0); }).join('');
    return tokens.some(function (a) { return a.length >= 2 && a.length <= 5 && /^[a-z]+$/.test(a) && initials.indexOf(a) >= 0 && words.indexOf(a) < 0; });
  }
  // Tracker rows are matched only against the programmes you already had (each name is
  // split into words once), so a long tracker merges quickly and its own rows stay separate.
  function mergeTracker(existing, incoming) {
    var merged = existing.slice();
    var report = { matched: [], added: [], differences: [] };
    var cache = {};
    var toks = function (s) { s = String(s == null ? '' : s); if (!Object.prototype.hasOwnProperty.call(cache, s)) cache[s] = nameTokens(s); return cache[s]; };
    var sim = function (a, b) { var A = toks(a), B = toks(b); if (!A.length || !B.length) return 0; return A.filter(function (w) { return B.some(function (v) { return tokenMatch(w, v); }); }).length / Math.min(A.length, B.length); };
    incoming.forEach(function (t) {
      var best = null, bestScore = 0;
      existing.forEach(function (p) {
        var ts = sim(p.title, t.title);
        if (ts === 0 && (acronymOf(toks(p.title), t.title) || acronymOf(toks(t.title), p.title))) ts = 0.5;
        // two different programmes at the same university: titles with no word in common never match
        if (ts === 0 && toks(p.title).length && toks(t.title).length) return;
        var s = sim(p.institution, t.institution) * 0.6 + ts * 0.4;
        if (s > bestScore) { best = p; bestScore = s; }
      });
      if (best && bestScore >= 0.5) {
        if (t.status !== 'not-started') best.status = t.status;
        if (t.submittedOn) best.submittedOn = t.submittedOn;
        if (t.offer) best.offer = t.offer;
        if (t.notes) best.notes = best.notes ? best.notes + '\n' + t.notes : t.notes;
        if (t.url && !best.url) best.url = t.url;
        if (!best.fees.application && t.fees.application) best.fees.application = t.fees.application;
        var hasApp = best.dates.some(function (d) { return d.include !== false && d.category === 'deadline'; });
        if (t.dates.length) best.trackerDeadline = t.dates[0].date;
        if (!hasApp && t.dates.length) { var d = clone(t.dates[0]); d.zone = best.zone; best.dates.push(d); }
        else if (t.dates.length) {
          var td = t.dates[0].date;
          var pageDates = best.dates.filter(function (x) { return x.include !== false && (x.category === 'deadline' || x.category === 'funding'); });
          if (!pageDates.some(function (x) { return x.date === td; })) {
            report.differences.push({ programmeId: best.id, institution: best.institution, tracker: td, page: pageDates.map(function (x) { return x.date + (x.category === 'funding' ? ' (funding)' : x.round ? ' (' + x.round.label + ')' : ''); }) });
          }
        }
        report.matched.push({ tracker: t.institution + ' ' + t.title, programme: best.id });
      } else {
        merged.push(t);
        report.added.push(t.id);
      }
    });
    return { programmes: merged, report: report };
  }

  function parseReferees(text) {
    var t = String(text || '').replace(/^\ufeff/, '');
    var out = [], problems = [];
    var lines = t.split(/\r?\n/).filter(function (l) { return trim(l); });
    if (!lines.length) return { referees: out, problems: problems };
    var rows = parseCSV(t);
    var head = rows[0].map(normHeader);
    var hasHeader = head.some(function (h) { return /^(name|referee|email|e mail|role|type|kind|time zone|timezone)$/.test(h); });
    var idx = function (re) { for (var i = 0; i < head.length; i++) if (re.test(head[i])) return i; return -1; };
    var body = hasHeader ? rows.slice(1) : rows;
    body.forEach(function (r) {
      if (!r.some(function (c) { return trim(c); })) return;
      var name, role = '', email = '', zone = '', lead = null, kindText = '';
      if (hasHeader) {
        var g = function (i) { return i >= 0 && r[i] != null ? squash(r[i]) : ''; };
        name = g(idx(/^(name|referee|full name)$/));
        role = g(idx(/^(role|relationship|position|how they know me)$/));
        kindText = g(idx(/^(type|kind|academic or professional|category)$/));
        email = g(idx(/e ?mail/));
        zone = g(idx(/zone/));
        var ld = g(idx(/lead|notice|days/));
        lead = ld ? parseInt(ld, 10) : null;
      } else {
        var parts = r.length > 1 ? r.map(squash) : squash(r[0]).split(/\s+[-|]\s+|\s*;\s*/);
        name = parts[0];
        parts.slice(1).forEach(function (x) { if (/@/.test(x)) email = x; else if (findZone(x) || ZONES[x]) zone = x; else role = role ? role + ', ' + x : x; });
      }
      if (!name) { problems.push({ line: r.line, reason: 'No name on this line.' }); return; }
      var em = /[^\s<>"]+@[^\s<>"]+\.[a-z]{2,}/i.exec(email || '');
      var zf = ZONES[zone] ? zone : (findZone(zone || '') || {}).zone;
      var blob = lower(kindText + ' ' + role + ' ' + name);
      var kind = /professional|employer|manager|work|intern|placement|supervisor at|director|colleague|line manager/.test(blob) && !/academic|lecturer|professor|tutor|dissertation|module|convenor/.test(lower(kindText + ' ' + role)) ? 'professional' : (/academic|lecturer|professor|\bprof\b|\bdr\b|tutor|supervisor|dissertation|module|convenor|teacher/.test(blob) ? 'academic' : 'professional');
      if (/^academic/.test(lower(kindText))) kind = 'academic';
      if (/^professional/.test(lower(kindText))) kind = 'professional';
      out.push({ id: 'r' + hash(name + '|' + (em ? em[0] : '')), name: name, role: role, kind: kind, email: em ? em[0] : '', timeZone: zf || 'Europe/London', leadDays: lead != null && !isNaN(lead) ? lead : 21 });
    });
    return { referees: out, problems: problems };
  }

  // ------------------------------------------------------------------ exports
  function icsEscape(s) { return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n'); }
  function utf8Bytes(s) {
    var out = [];
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) { var c2 = s.charCodeAt(i + 1); c = 0x10000 + ((c - 0xd800) << 10) + (c2 - 0xdc00); i++; }
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
      else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
      else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return out;
  }
  function icsFold(line) {
    var bytes = 0, out = '', cur = '';
    for (var i = 0; i < line.length; i++) {
      var ch = line[i];
      if (ch >= '\ud800' && ch <= '\udbff' && i + 1 < line.length) { ch += line[i + 1]; i++; }
      var b = utf8Bytes(ch).length;
      if (bytes + b > (out ? 74 : 75)) { out += (out ? '\r\n ' : '') + cur; cur = ''; bytes = 0; }
      cur += ch; bytes += b;
    }
    return out ? out + '\r\n ' + cur : cur;
  }
  function icsStamp(ms) { var t = new Date(ms); return pad4(t.getUTCFullYear()) + pad2(t.getUTCMonth() + 1) + pad2(t.getUTCDate()) + 'T' + pad2(t.getUTCHours()) + pad2(t.getUTCMinutes()) + '00Z'; }
  function toICS(project, a) {
    var tz = a.zone;
    var L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Final call//Application deadlines//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:Applications (Final call)'];
    var stamp = icsStamp(a.asOfMs);
    var events = 0;
    a.items.forEach(function (it) {
      if (!it.bindingMs || !it.status.open) return;
      var theirs = utcToLocal(it.bindingZone, it.bindingMs);
      L.push('BEGIN:VEVENT');
      L.push('UID:deadline-' + it.p.id + '@final-call');
      L.push('DTSTAMP:' + stamp);
      L.push('DTSTART:' + icsStamp(it.bindingMs - 30 * MIN));
      L.push('DTEND:' + icsStamp(it.bindingMs));
      L.push('SUMMARY:' + icsEscape('CLOSES: ' + it.p.title + ' (' + it.p.institution + ')'));
      L.push('DESCRIPTION:' + icsEscape(it.deadline.reason + '\nTheir time: ' + fmtDay(theirs, true) + ', ' + fmtTime(theirs) + ' ' + theirs.abbr + '.' + (it.p.url ? '\n' + it.p.url : '')));
      if (it.p.url) L.push('URL:' + it.p.url);
      L.push('BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + icsEscape('One week left: ' + it.p.institution), 'TRIGGER:-P7D', 'END:VALARM');
      L.push('BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + icsEscape('Closes tomorrow: ' + it.p.institution), 'TRIGGER:-P1D', 'END:VALARM');
      L.push('END:VEVENT');
      events++;
    });
    a.tasks.forEach(function (t) {
      if (t.done || /^submit$/.test(t.kind)) return;
      var it = a.items.filter(function (x) { return x.p.id === t.programmeId; })[0];
      var d = t.day.replace(/-/g, '');
      var next = fromDayNumber(dayNumber.apply(null, t.day.split('-').map(Number)) + 1);
      L.push('BEGIN:VEVENT');
      L.push('UID:task-' + t.id.replace(/[^A-Za-z0-9-]/g, '-') + '@final-call');
      L.push('DTSTAMP:' + stamp);
      L.push('DTSTART;VALUE=DATE:' + d);
      L.push('DTEND;VALUE=DATE:' + isoDate(next.y, next.m, next.d).replace(/-/g, ''));
      L.push('SUMMARY:' + icsEscape(t.title + ': ' + (it ? it.p.institution : '')));
      if (t.detail) L.push('DESCRIPTION:' + icsEscape(t.detail));
      L.push('TRANSP:TRANSPARENT');
      L.push('END:VEVENT');
      events++;
    });
    L.push('END:VCALENDAR');
    return { text: L.map(icsFold).join('\r\n') + '\r\n', events: events };
  }

  function trackerCSV(project, a) {
    var tz = a.zone;
    var rows = [['Institution', 'Programme', 'Status', 'Closes (your time)', 'Closes (their time)', 'Why this date', 'Time left', 'Other dates', 'Application fee', 'References', 'Referees', 'Statement', 'Requirement checks', 'Next step', 'Next step due', 'Page', 'Notes']];
    a.items.slice().sort(function (x, y) { return (x.bindingMs || Infinity) - (y.bindingMs || Infinity); }).forEach(function (it) {
      var p = it.p;
      var b = it.bindingMs;
      var refNames = it.refIds.map(function (id) { var r = (project.referees || []).filter(function (x) { return x.id === id; })[0]; return r ? r.name : ''; }).filter(Boolean);
      rows.push([
        p.institution, p.title, it.status.label,
        b ? fmtInstant(b, tz) : '', b ? fmtInstant(b, it.bindingZone) : '',
        it.deadline.reason, b ? fmtLeft(b - a.asOfMs) : '',
        it.deadline.alternatives.map(function (x) { return (x.d.round ? x.d.round.label + ' ' : '') + fmtInstant(x.ms, tz); }).join('; '),
        p.fees && p.fees.application ? fmtMoney(p.fees.application.amount, p.fees.application.currency) : (p.fees && p.fees.none ? 'None' : ''),
        it.refNeed.count ? String(it.refNeed.count) + (it.refNeed.academic ? ' (' + it.refNeed.academic + ' academic)' : '') : (p.references && p.references.none ? 'None' : ''),
        refNames.join('; '),
        p.documents.statement ? describeLimit(p.documents.statement.limit) : '',
        it.checks.filter(function (c) { return c.level !== 'meets' && c.level !== 'info'; }).map(function (c) { return c.title + ': ' + c.text; }).join(' | ') || 'No problems found',
        it.next ? it.next.title : '', it.next ? it.next.day : '',
        p.url || '', p.notes || ''
      ]);
    });
    return toCSV(rows);
  }
  function tasksCSV(project, a) {
    var rows = [['Date', 'Task', 'Institution', 'Programme', 'Detail', 'Done']];
    a.tasks.forEach(function (t) {
      var it = a.items.filter(function (x) { return x.p.id === t.programmeId; })[0];
      rows.push([t.day, t.title, it ? it.p.institution : '', it ? it.p.title : '', t.detail, t.done ? 'yes' : '']);
    });
    return toCSV(rows);
  }
  function documentsCSV(project, a) {
    var progs = a.items.map(function (it) { return it.p; });
    var rows = [['Document'].concat(progs.map(function (p) { return p.institution; }))];
    a.documents.concat([a.referencesRow]).forEach(function (r) {
      rows.push([r.label].concat(progs.map(function (p) {
        var c = r.cells[p.id];
        if (!c) return '';
        var bits = [c.status];
        if (c.limit) bits.push(describeLimit(c.limit));
        if (c.notes && c.notes.length) bits.push(c.notes.join(', '));
        return bits.join('; ');
      })));
    });
    return toCSV(rows);
  }
  var B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  function base64(bytes) {
    var out = '';
    for (var i = 0; i < bytes.length; i += 3) {
      var n = (bytes[i] << 16) | ((bytes[i + 1] || 0) << 8) | (bytes[i + 2] || 0);
      out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + (i + 1 < bytes.length ? B64[(n >> 6) & 63] : '=') + (i + 2 < bytes.length ? B64[n & 63] : '=');
    }
    return out;
  }
  function mimeHeader(s) { return /^[\x20-\x7e]*$/.test(s) ? s : '=?UTF-8?B?' + base64(utf8Bytes(s)) + '?='; }
  function toEML(to, subject, body) {
    var lines = [];
    if (to && to.email) lines.push('To: ' + (to.name ? '"' + mimeHeader(to.name).replace(/"/g, '') + '" ' : '') + '<' + to.email + '>');
    lines.push('Subject: ' + mimeHeader(subject));
    lines.push('X-Unsent: 1');
    lines.push('MIME-Version: 1.0');
    lines.push('Content-Type: text/plain; charset=UTF-8');
    lines.push('Content-Transfer-Encoding: 8bit');
    lines.push('');
    return lines.join('\r\n') + '\r\n' + String(body).replace(/\r?\n/g, '\r\n') + '\r\n';
  }
  function packMarkdown(project, a) {
    var tz = a.zone;
    var L = ['# Applications at ' + fmtDay(a.asOfLocal, true), ''];
    L.push('Times are ' + ((zoneInfo(tz) || {}).label || tz) + '.', '');
    L.push('## Departures', '');
    a.items.slice().sort(function (x, y) { return (x.bindingMs || Infinity) - (y.bindingMs || Infinity); }).forEach(function (it) {
      L.push('- **' + it.p.institution + '**, ' + it.p.title + ': ' + (it.bindingMs ? fmtInstant(it.bindingMs, tz) + ' (' + fmtLeft(it.bindingMs - a.asOfMs) + ')' : it.deadline.reason) + '. ' + it.status.label + '.');
    });
    L.push('', '## To do', '');
    a.tasks.forEach(function (t) {
      var it = a.items.filter(function (x) { return x.p.id === t.programmeId; })[0];
      L.push('- [' + (t.done ? 'x' : ' ') + '] ' + t.day + ' ' + t.title + ' (' + (it ? it.p.institution : '') + ')');
    });
    return L.join('\n') + '\n';
  }
  function weekDigest(project, a, days) {
    days = days || 7;
    var tz = a.zone;
    var limit = localDayOf(a.asOfMs + days * DAY, tz);
    var due = a.tasks.filter(function (t) { return !t.done && t.day < limit; });
    var closing = a.items.filter(function (it) { return it.bindingMs && it.status.open && it.bindingMs > a.asOfMs && localDayOf(it.bindingMs, tz) < limit; }).sort(function (x, y) { return x.bindingMs - y.bindingMs; });
    var L = ['Applications: the next ' + days + ' days from ' + fmtDay(a.asOfLocal, true), ''];
    if (!due.length && !closing.length) L.push('Nothing due. Next deadline: ' + (a.summary.first ? a.summary.first.institution + ', ' + a.summary.first.yourDay : 'none') + '.');
    closing.forEach(function (it) { L.push('CLOSES ' + fmtInstant(it.bindingMs, tz) + ': ' + it.p.title + ', ' + it.p.institution); });
    if (closing.length) L.push('');
    due.forEach(function (t) {
      var it = a.items.filter(function (x) { return x.p.id === t.programmeId; })[0];
      L.push((t.overdue ? 'OVERDUE ' : '') + fmtDay(ttLocal(t.day)) + '  ' + t.title + ' (' + (it ? it.p.institution : '') + ')' + (t.detail ? ': ' + t.detail : ''));
    });
    return L.join('\n') + '\n';
  }

  // ------------------------------------------------------------------ project files
  function newProject(profile) {
    return {
      app: 'final-call', version: VERSION, asOf: null,
      profile: profile || { name: '', timeZone: 'Europe/London', homeCountry: 'United Kingdom', needFunding: false, aim: 'last-safe', rollingDays: 28, degree: { classification: '', percent: '', gpa: '', predicted: true, englishTaught: true, country: 'United Kingdom' }, english: { test: 'none', overall: '', components: {}, date: '' }, tests: {}, busy: [] },
      programmes: [], referees: [], assignments: {}, drafts: [], done: {}, have: {}, settings: { chaseDays: 7 }
    };
  }
  // Build a whole project from raw inputs: used for the sample, by the companion's
  // extract command, and by tests. inputs = {pages:[{name,text}], tracker, referees,
  // profile, drafts:[{name,text,programmes:[name fragment]}], asOf, done:[key:kind]}
  function findByKey(programmes, key) {
    var k = lower(key);
    return programmes.filter(function (p) { return lower(p.institution + ' ' + p.title + ' ' + p.source.name).indexOf(k) >= 0; })[0] || null;
  }
  function buildProject(inputs) {
    var project = newProject(inputs.profile ? clone(inputs.profile) : null);
    project.asOf = inputs.asOf || null;
    var tz = project.profile.timeZone || 'Europe/London';
    var asOfLocal = utcToLocal(tz, asOfMsOf(project, inputs.nowMs));
    var report = { pages: [], tracker: null, referees: null };
    (inputs.pages || []).forEach(function (pg) {
      var p = readProgramme(pg, asOfLocal, { userZone: tz });
      project.programmes.push(p);
      report.pages.push({ name: pg.name, id: p.id, title: p.title, institution: p.institution, dates: p.dates.length, warnings: p.warnings });
    });
    if (inputs.tracker) {
      var tr = importTracker(inputs.tracker, asOfLocal, tz);
      var merged = mergeTracker(project.programmes, tr.programmes);
      project.programmes = merged.programmes;
      report.tracker = { mapping: tr.mapping, problems: tr.problems, matched: merged.report.matched.length, added: merged.report.added.length, differences: merged.report.differences };
    }
    if (inputs.referees) {
      var rf = parseReferees(inputs.referees);
      project.referees = rf.referees;
      report.referees = rf.problems;
    }
    (inputs.drafts || []).forEach(function (d, i) {
      var ids = (d.programmes || []).map(function (k) { var p = findByKey(project.programmes, k); return p ? p.id : null; }).filter(Boolean);
      project.drafts.push({ id: 'd' + hash(d.name + '|' + i), name: String(d.name).replace(/\.(txt|md|markdown|text)$/i, ''), text: d.text, programmeIds: ids });
    });
    (inputs.done || []).forEach(function (key) {
      var parts = key.split(':');
      var p = findByKey(project.programmes, parts[0]);
      if (p) project.done[p.id + ':' + parts[1]] = true;
    });
    return { project: project, report: report };
  }

  function serialise(project) { return JSON.stringify({ app: 'final-call', version: VERSION, savedAt: new Date().toISOString(), project: project }, null, 2); }
  function loadProject(text) {
    var data;
    try { data = JSON.parse(String(text).replace(/^\ufeff/, '')); } catch (e) { throw new Error('This is not a Final call plan file (it is not valid JSON).'); }
    var p = data && data.project ? data.project : data;
    if (!p || typeof p !== 'object' || !Array.isArray(p.programmes)) throw new Error('This file has no programmes in it, so it is not a Final call plan.');
    var base = newProject();
    for (var k in base) if (p[k] == null) p[k] = base[k];
    var obj = function (v) { return v && typeof v === 'object' && !Array.isArray(v); };
    p.profile = Object.assign(base.profile, obj(p.profile) ? p.profile : {});
    var fresh = newProject().profile;
    ['degree', 'english', 'tests'].forEach(function (k) { if (!obj(p.profile[k])) p.profile[k] = fresh[k]; });
    if (!obj(p.profile.english.components)) p.profile.english.components = {};
    if (!Array.isArray(p.profile.busy)) p.profile.busy = [];
    p.profile.busy = p.profile.busy.filter(function (b) { return obj(b) && /^\d{4}-\d{2}-\d{2}$/.test(b.from) && /^\d{4}-\d{2}-\d{2}$/.test(b.to); });
    if (!zoneInfo(p.profile.timeZone)) p.profile.timeZone = 'Europe/London';
    ['assignments', 'done', 'have', 'settings'].forEach(function (k) { if (!obj(p[k])) p[k] = base[k]; });
    if (!Array.isArray(p.referees)) p.referees = [];
    if (!Array.isArray(p.drafts)) p.drafts = [];
    p.referees = p.referees.filter(obj);
    p.referees.forEach(function (r, i) { r.id = r.id || 'r' + hash('ref|' + i + '|' + (r.name || '')); r.name = r.name == null ? 'Referee' : String(r.name); r.kind = r.kind === 'professional' ? 'professional' : 'academic'; if (!zoneInfo(r.timeZone)) r.timeZone = 'Europe/London'; });
    p.drafts = p.drafts.filter(obj);
    p.drafts.forEach(function (d, i) { d.id = d.id || 'd' + hash('draft|' + i); d.name = d.name == null ? 'Draft' : String(d.name); d.text = d.text == null ? '' : String(d.text); d.programmeIds = Array.isArray(d.programmeIds) ? d.programmeIds : []; });
    p.programmes = p.programmes.filter(obj);
    p.programmes.forEach(function (q, i) {
      q.id = q.id || 'p' + hash('plan|' + i + '|' + (q.title || ''));
      q.title = q.title == null ? 'Programme' : String(q.title);
      q.institution = q.institution == null ? '' : String(q.institution);
      if (!zoneInfo(q.zone)) q.zone = p.profile.timeZone;
      q.dates = Array.isArray(q.dates) ? q.dates.filter(function (d) { return obj(d) && /^\d{4}-\d{2}-\d{2}$/.test(d.date || ''); }) : [];
      q.dates.forEach(function (d, j) { d.id = d.id || q.id + '-d' + j; if (!zoneInfo(d.zone)) d.zone = q.zone; d.category = own(CAT_LABEL, d.category) ? d.category : 'other'; d.audience = d.audience || 'all'; d.snippet = d.snippet == null ? '' : String(d.snippet); });
      q.documents = obj(q.documents) ? q.documents : {};
      Object.keys(q.documents).forEach(function (k) { if (!obj(q.documents[k])) delete q.documents[k]; else q.documents[k].notes = Array.isArray(q.documents[k].notes) ? q.documents[k].notes : []; });
      if (!obj(q.fees)) q.fees = { application: null, none: false, waiver: false, deposit: null, tuition: [], snippet: '' };
      if (!Array.isArray(q.fees.tuition)) q.fees.tuition = [];
      q.prompts = Array.isArray(q.prompts) ? q.prompts : [];
      q.topics = Array.isArray(q.topics) ? q.topics : [];
      q.status = statusInfo(q.status).key;
      q.source = obj(q.source) ? q.source : { name: 'Plan file', kind: 'manual', chars: 0 };
    });
    return p;
  }

  return {
    VERSION: VERSION, ZONES: ZONES, ZONE_IDS: ZONE_IDS, COUNTRIES: COUNTRIES, STATUSES: STATUSES, DOC_TYPES: DOC_TYPES, TOPICS: TOPICS,
    hash: hash, cleanText: cleanText, utf8Decode: utf8Decode, mhtmlToHtml: mhtmlToHtml, looksLikeMhtml: looksLikeMhtml, docxXmlToText: docxXmlToText, busyFromICS: busyFromICS, htmlToText: htmlToText, segment: segment, findDates: findDates, findTime: findTime, findZone: findZone,
    offsetAt: offsetAt, localToUtc: localToUtc, utcToLocal: utcToLocal, fmtDay: fmtDay, fmtTime: fmtTime, fmtInstant: fmtInstant, fmtLeft: fmtLeft,
    readProgramme: readProgramme, newManualProgramme: newManualProgramme, comparePrograms: comparePrograms, applyReread: applyReread, sameProgramme: sameProgramme, programmeWarnings: programmeWarnings, bindingDeadline: bindingDeadline, dateInstant: dateInstant,
    checkRequirements: checkRequirements, planReferees: planReferees, refereeLetters: refereeLetters, salutation: salutation,
    countWords: countWords, countChars: countChars, checkDraft: checkDraft, tailorPlan: tailorPlan, paragraphsOf: paragraphsOf, guessDraftProgrammes: guessDraftProgrammes, subjectOf: subjectOf, statementPlan: statementPlan, describeLimit: describeLimit, wordsEquivalent: wordsEquivalent, findLimits: findLimits,
    analyse: analyse, statusInfo: statusInfo, compareOffers: compareOffers, decisionChaseEmail: decisionChaseEmail, parseCSV: parseCSV, toCSV: toCSV, importTracker: importTracker, mergeTracker: mergeTracker, parseReferees: parseReferees, mapColumns: mapColumns, statusFromText: statusFromText,
    toICS: toICS, trackerCSV: trackerCSV, tasksCSV: tasksCSV, documentsCSV: documentsCSV, toEML: toEML, packMarkdown: packMarkdown, weekDigest: weekDigest,
    newProject: newProject, buildProject: buildProject, findByKey: findByKey, serialise: serialise, loadProject: loadProject, fmtMoney: fmtMoney, zoneInfo: zoneInfo, isoDate: isoDate, utf8Bytes: utf8Bytes, base64: base64, similarity: similarity
  };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = FinalCall;
/* MODEL END */
