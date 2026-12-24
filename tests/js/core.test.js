// Core helpers (src/model/00-core.js): day numbers and weekdays checked against
// JavaScript's own UTC calendar over several centuries, the date and time
// formats people see, text decoding for the encodings spreadsheets and phones
// really produce (UTF-8 with and without a byte order mark, UTF-16 both ways,
// Windows-1252), UTF-8 and base64 round trips, the hash behind stable event
// IDs and the file-name helpers.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY } = require('./helpers.js');

const MS_DAY = 86400000;
function viaDate(y, m, d) { const t = new Date(0); t.setUTCFullYear(y, m - 1, d); return Math.round(t.getTime() / MS_DAY); }

describe('core: the built model', function () {
  it('loads from app/index.html with every part in place', function () {
    assert.deepEqual(Object.keys(M).sort(), ['changes', 'checks', 'extract', 'ics', 'layout', 'output', 'parse', 'session', 'sheets', 'util', 'version', 'zip']);
    assert.equal(M.version, '1.0');
    assert.equal(typeof M.session.build, 'function');
  });
});

describe('core: day numbers', function () {
  it('puts 1 January 1970 at day 0 and agrees with fixed points', function () {
    assert.equal(U.dayNum(1970, 1, 1), 0);
    assert.equal(U.dayNum(1969, 12, 31), -1);
    assert.equal(U.dayNum(2000, 3, 1), 11017);
    assert.equal(U.dayNum(2027, 1, 4), 20822);
    assert.equal(TODAY, U.dayNum(2026, 12, 24));
    assert.equal(TODAY, 20811);
  });

  it('matches the JavaScript calendar on every day around century and leap boundaries', function () {
    const spans = [[1599, 12, 1, 130], [1699, 12, 1, 130], [1899, 12, 1, 130], [1969, 12, 1, 70], [1999, 12, 1, 130],
      [2025, 12, 1, 1200], [2099, 12, 1, 130], [2399, 12, 1, 130]];
    let checked = 0;
    spans.forEach(function (s) {
      const start = viaDate(s[0], s[1], s[2]);
      for (let k = 0; k < s[3]; k++) {
        const t = new Date((start + k) * MS_DAY);
        const y = t.getUTCFullYear(), m = t.getUTCMonth() + 1, d = t.getUTCDate();
        assert.equal(U.dayNum(y, m, d), start + k, y + '-' + m + '-' + d);
        assert.deepEqual(structuredClone(U.fromDayNum(start + k)), { y: y, m: m, d: d });
        checked++;
      }
    });
    assert.ok(checked > 2000);
  });

  it('round-trips the first of every month from 1600 to 2400', function () {
    for (let y = 1600; y <= 2400; y += 7) {
      for (let m = 1; m <= 12; m++) {
        const dn = U.dayNum(y, m, 1);
        assert.equal(dn, viaDate(y, m, 1));
        const p = U.fromDayNum(dn);
        assert.ok(p.y === y && p.m === m && p.d === 1, y + '-' + m);
      }
    }
  });

  it('knows leap years and month lengths', function () {
    [1600, 2000, 2024, 2028, 2400].forEach(function (y) { assert.equal(U.isLeap(y), true, String(y)); });
    [1700, 1800, 1900, 2027, 2100, 2200].forEach(function (y) { assert.equal(U.isLeap(y), false, String(y)); });
    assert.equal(U.daysInMonth(2028, 2), 29);
    assert.equal(U.daysInMonth(2027, 2), 28);
    assert.equal(U.daysInMonth(1900, 2), 28);
    assert.equal(U.daysInMonth(2000, 2), 29);
    assert.deepEqual([1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(function (m) { return U.daysInMonth(2027, m); }), [31, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]);
  });

  it('says which dates exist', function () {
    assert.equal(U.validDate(2027, 2, 28), true);
    assert.equal(U.validDate(2027, 2, 29), false);
    assert.equal(U.validDate(2028, 2, 29), true);
    assert.equal(U.validDate(2027, 2, 31), false);
    assert.equal(U.validDate(2027, 4, 31), false);
    assert.equal(U.validDate(2027, 13, 1), false);
    assert.equal(U.validDate(2027, 0, 1), false);
    assert.equal(U.validDate(2027, 1, 0), false);
  });
});

describe('core: weekdays', function () {
  it('numbers Monday 0 to Sunday 6', function () {
    assert.equal(U.weekday(0), 3, '1 January 1970 was a Thursday');
    assert.equal(U.weekday(TODAY), 3, '24 December 2026 is a Thursday');
    assert.equal(U.weekday(D(2027, 1, 4)), 0);
    assert.equal(U.weekday(D(2027, 1, 10)), 6);
    assert.equal(U.weekday(D(2027, 2, 14)), 6, '14 February 2027 is a Sunday');
    assert.equal(U.weekday(D(2000, 2, 29)), 1);
    assert.equal(U.weekday(D(1900, 1, 1)), 0);
    assert.equal(U.weekday(D(1752, 9, 14)), 3, 'proleptic Gregorian, not the British 1752 calendar');
  });

  it('agrees with getUTCDay for negative and positive day numbers', function () {
    for (let dn = -150000; dn <= 150000; dn += 997) {
      assert.equal(U.weekday(dn), (new Date(dn * MS_DAY).getUTCDay() + 6) % 7, String(dn));
    }
  });

  it('finds the Monday of a week', function () {
    assert.equal(U.mondayOf(TODAY), D(2026, 12, 21));
    assert.equal(U.mondayOf(D(2027, 1, 4)), D(2027, 1, 4));
    assert.equal(U.mondayOf(D(2027, 1, 10)), D(2027, 1, 4));
    assert.equal(U.mondayOf(D(1970, 1, 1)), D(1969, 12, 29));
  });

  it('finds the first, nth and last weekday of a month', function () {
    assert.equal(U.nthWeekday(2027, 5, 0, 1), D(2027, 5, 3), 'first Monday in May 2027');
    assert.equal(U.nthWeekday(2027, 5, 0, -1), D(2027, 5, 31), 'last Monday in May 2027');
    assert.equal(U.nthWeekday(2027, 8, 0, 1), D(2027, 8, 2));
    assert.equal(U.nthWeekday(2027, 8, 0, -1), D(2027, 8, 30));
    assert.equal(U.nthWeekday(2026, 3, 6, -1), D(2026, 3, 29), 'clocks forward 2026');
    assert.equal(U.nthWeekday(2026, 10, 6, -1), D(2026, 10, 25), 'clocks back 2026');
    assert.equal(U.nthWeekday(2027, 3, 6, -1), D(2027, 3, 28), 'clocks forward 2027');
    assert.equal(U.nthWeekday(2027, 10, 6, -1), D(2027, 10, 31), 'clocks back 2027, the 31st itself');
    assert.equal(U.nthWeekday(2027, 3, 6, 2), D(2027, 3, 14), 'second Sunday in March 2027');
    assert.equal(U.nthWeekday(2027, 11, 6, 1), D(2027, 11, 7));
    assert.equal(U.nthWeekday(2027, 1, 4, 1), D(2027, 1, 1), 'the 1st is itself a Friday');
    assert.equal(U.nthWeekday(2027, 1, 4, 5), D(2027, 1, 29), 'fifth Friday in January 2027');
    assert.equal(U.nthWeekday(2027, 1, 4, -2), D(2027, 1, 22), 'second-last Friday');
    assert.equal(U.nthWeekday(2028, 2, 1, -1), D(2028, 2, 29), 'last Tuesday of a leap February');
  });
});

describe('core: formatting', function () {
  it('writes dates in ISO, UK and US order', function () {
    const d = D(2027, 1, 4);
    assert.equal(U.isoDate(d), '2027-01-04');
    assert.equal(U.ukDate(d), '04/01/2027');
    assert.equal(U.usDate(d), '01/04/2027');
    assert.equal(U.isoDate(D(987, 6, 5)), '0987-06-05');
  });

  it('writes times on a 24-hour and a 12-hour clock', function () {
    assert.equal(U.hm(0), '00:00');
    assert.equal(U.hm(420), '07:00');
    assert.equal(U.hm(870), '14:30');
    assert.equal(U.hm(1439), '23:59');
    assert.equal(U.hm12(0), '12:00 AM');
    assert.equal(U.hm12(59), '12:59 AM');
    assert.equal(U.hm12(420), '7:00 AM');
    assert.equal(U.hm12(720), '12:00 PM');
    assert.equal(U.hm12(870), '2:30 PM');
    assert.equal(U.hm12(1439), '11:59 PM');
  });

  it('writes short and long dates', function () {
    assert.equal(U.shortDate(D(2027, 1, 4)), 'Mon 4 Jan');
    assert.equal(U.shortDate(D(2027, 1, 4), true), 'Mon 4 Jan 2027');
    assert.equal(U.shortDate(TODAY, true), 'Thu 24 Dec 2026');
    assert.equal(U.longDate(D(2027, 3, 28)), 'Sunday 28 March 2027');
    assert.equal(U.longDate(D(2028, 2, 29)), 'Tuesday 29 February 2028');
  });

  it('describes an event time and its length', function () {
    const d = D(2027, 3, 27);
    assert.equal(U.timeRange({ allDay: true }), 'all day');
    assert.equal(U.timeRange({ day: d, endDay: d, start: 420, end: 900 }), '07:00\u201315:00');
    assert.equal(U.timeRange({ day: d, endDay: d + 1, start: 1080, end: 600 }), '18:00\u201310:00 (next day)');
    assert.equal(U.timeRange({ day: d, endDay: d, start: 1140, end: null }), '19:00');
    assert.equal(U.durationMinutes({ day: d, endDay: d + 1, start: 1080, end: 600, allDay: false }), 960);
    assert.equal(U.durationMinutes({ day: d, endDay: d, start: 420, end: 900, allDay: false }), 480);
    assert.equal(U.durationMinutes({ allDay: true }), 0);
  });

  it('writes hours the way people say them', function () {
    assert.equal(U.hoursText(60), '1 hour');
    assert.equal(U.hoursText(480), '8 hours');
    assert.equal(U.hoursText(90), '1\u00bd hours');
    assert.equal(U.hoursText(1590), '26\u00bd hours');
    assert.equal(U.hoursText(125), '2h 05m');
    assert.equal(U.hoursText(0), '0 hours');
  });

  it('writes less than an hour in minutes', function () {
    assert.equal(U.hoursText(30), '30 minutes');
    assert.equal(U.hoursText(45), '45 minutes');
    assert.equal(U.hoursText(1), '1 minute');
    assert.equal(U.hoursText(59), '59 minutes');
    assert.equal(U.hoursText(59.6), '1 hour', 'rounded to the minute first');
    assert.equal(U.hoursText(119.6), '2 hours');
  });

  it('pluralises', function () {
    assert.equal(U.plural(1, 'shift'), '1 shift');
    assert.equal(U.plural(0, 'shift'), '0 shifts');
    assert.equal(U.plural(2, 'shift'), '2 shifts');
    assert.equal(U.plural(3, 'person', 'people'), '3 people');
  });

  it('tidies spacing but keeps dashes and quotes in display text', function () {
    assert.equal(U.tidy('  Quiz\u00a0\u2013  final \n round '), 'Quiz \u2013 final round');
    assert.equal(U.tidy('Doors 17:45 \u2014 bring ID'), 'Doors 17:45 \u2014 bring ID');
    assert.equal(U.tidy('\u201cquoted\u201d'), '\u201cquoted\u201d');
    assert.equal(U.tidy(null), '');
    assert.equal(U.tidy(7), '7');
  });

  it('turns dashes into hyphens in text that is read', function () {
    assert.equal(U.clean('  a\u00a0b\u2009c   d \n e '), 'a b c d e');
    assert.equal(U.clean('9\u20135'), '9-5');
    assert.equal(U.clean('9\u20145'), '9-5');
    assert.equal(U.clean('9\u22125'), '9-5');
    assert.equal(U.clean(null), '');
    assert.equal(U.clean(undefined), '');
    assert.equal(U.clean(42), '42');
    assert.equal(U.lower('  Early SHIFT '), 'early shift');
  });
});

describe('core: decoding text', function () {
  const sampleText = 'Caf\u00e9 quiz \u00a33, \u201cpub golf\u201d \u2013 cr\u00eape \u20ac5';

  function utf16be(s) {
    const le = Buffer.from(s, 'utf16le');
    const be = Buffer.alloc(le.length);
    for (let i = 0; i < le.length; i += 2) { be[i] = le[i + 1]; be[i + 1] = le[i]; }
    return new Uint8Array(be);
  }

  it('reads plain UTF-8', function () {
    const r = U.decodeText(new Uint8Array(Buffer.from(sampleText, 'utf8')));
    assert.equal(r.text, sampleText);
    assert.equal(r.encoding, 'UTF-8');
  });

  it('reads UTF-8 with a byte order mark and drops the mark', function () {
    const r = U.decodeText(new Uint8Array(Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), Buffer.from(sampleText, 'utf8')])));
    assert.equal(r.text, sampleText);
    assert.match(r.encoding, /byte order mark/);
  });

  it('reads UTF-16 little-endian with and without a byte order mark', function () {
    const withMark = U.decodeText(new Uint8Array(Buffer.from('\ufeff' + sampleText, 'utf16le')));
    assert.equal(withMark.text, sampleText);
    assert.equal(withMark.encoding, 'UTF-16');
    const rota = 'Name\tMon\tTue\r\nPriya\tE\tL\r\nTom\tL\tOFF\r\n';
    const without = U.decodeText(new Uint8Array(Buffer.from(rota, 'utf16le')));
    assert.equal(without.text, rota);
    assert.equal(without.encoding, 'UTF-16');
  });

  it('reads UTF-16 big-endian with and without a byte order mark', function () {
    const withMark = U.decodeText(utf16be('\ufeff' + sampleText));
    assert.equal(withMark.text, sampleText);
    const rota = 'Name,Mon,Tue\r\nPriya,E,L\r\nTom,L,OFF\r\n';
    const without = U.decodeText(utf16be(rota));
    assert.equal(without.text, rota);
    assert.equal(without.encoding, 'UTF-16');
  });

  it('reads Windows-1252 curly quotes, pound, euro and accents', function () {
    const bytes = Uint8Array.from([0x93, 0x51, 0x75, 0x69, 0x7a, 0x94, 0x20, 0xa3, 0x33, 0x20, 0x80, 0x35, 0x20, 0x43, 0x61, 0x66, 0xe9, 0x20, 0x96, 0x20, 0x85]);
    const r = U.decodeText(bytes);
    assert.equal(r.text, '\u201cQuiz\u201d \u00a33 \u20ac5 Caf\u00e9 \u2013 \u2026');
    assert.match(r.encoding, /Windows-1252/);
  });

  it('decodes the Windows Excel sample term card', function () {
    const { sample } = require('./helpers.js');
    const r = U.decodeText(sample('awkward/term-card-windows-excel.csv'));
    assert.match(r.encoding, /Windows-1252/);
    assert.match(r.text, /Caf\u00e9 quiz night/);
    assert.match(r.text, /Cr\u00eape social/);
    assert.match(r.text, /\u00a33/);
  });

  it('treats an empty file as empty UTF-8', function () {
    assert.deepEqual(structuredClone(U.decodeText(new Uint8Array(0))), { text: '', encoding: 'UTF-8' });
  });

  it('replaces broken UTF-8 rather than throwing', function () {
    const r = M.util.utf8Decode(Uint8Array.from([0x61, 0xc3]), 0);
    assert.equal(r[0], 'a');
  });
});

describe('core: UTF-8 and base64', function () {
  const strings = ['', 'plain ascii', 'Caf\u00e9 cr\u00e8me br\u00fbl\u00e9e', '\u00a3\u20ac\u00a5', '\u6771\u4eac', 'emoji \ud83d\ude00 and \ud83c\udff4\udb40\udc67\udb40\udc62', '\u2013 en dash', 'x'.repeat(20000) + '\u00e9'];

  it('encodes UTF-8 exactly as Node does', function () {
    strings.forEach(function (s) {
      assert.deepEqual(Buffer.from(U.utf8Encode(s)), Buffer.from(s, 'utf8'), JSON.stringify(s).slice(0, 40));
    });
  });

  it('decodes its own UTF-8 back to the same text, emoji included', function () {
    strings.forEach(function (s) { assert.equal(U.utf8Decode(U.utf8Encode(s), 0), s); });
    assert.deepEqual(Array.from(U.utf8Encode('\ud83d\ude00')), [0xf0, 0x9f, 0x98, 0x80]);
  });

  it('writes and reads base64 exactly as Node does', function () {
    let seed = 7;
    for (let n = 0; n <= 40; n++) {
      const b = new Uint8Array(n);
      for (let i = 0; i < n; i++) { seed = (seed * 1103515245 + 12345) >>> 0; b[i] = seed >>> 24; }
      const ours = U.base64Encode(b);
      assert.equal(ours, Buffer.from(b).toString('base64'), 'length ' + n);
      assert.deepEqual(Buffer.from(U.base64Decode(ours)), Buffer.from(b), 'decode length ' + n);
    }
  });

  it('ignores line breaks and spaces inside base64', function () {
    assert.equal(new TextDecoder().decode(U.base64Decode('SGVs\r\nbG8g\n d29y bGQ=')), 'Hello world');
  });
});

describe('core: stable hashes and slugs', function () {
  it('gives the same 13-character hash every time', function () {
    assert.equal(U.hashText(''), 'ztntfp0p76ayu');
    assert.equal(U.hashText('a'), '1r9wi7gqhbav8');
    assert.equal(U.hashText('hello world'), '1n914131oeu29');
    assert.equal(U.hashText('Caf\u00e9'), '1dq41b01uk993');
    assert.equal(U.hashText('|Priya Shah|2027-01-04|0'), 'nwhvfq0caj065', 'the UID stem of Priya\u2019s first shift');
  });

  it('only uses lower-case letters and digits, and spreads similar keys apart', function () {
    const seen = new Set();
    for (let i = 0; i < 2000; i++) {
      const h = U.hashText('Priya Shah|2027-01-' + i + '|0');
      assert.match(h, /^[0-9a-z]{13}$/);
      seen.add(h);
    }
    assert.equal(seen.size, 2000);
  });

  it('makes file-name slugs', function () {
    assert.equal(U.slug('Fenwick Vale RFC 2nd XV'), 'fenwick-vale-rfc-2nd-xv');
    assert.equal(U.slug('Caf\u00e9 Cr\u00e8me \u2013 Br\u00fbl\u00e9e!'), 'cafe-creme-brulee');
    assert.equal(U.slug('  Priya   Shah  '), 'priya-shah');
    assert.equal(U.slug(''), 'calendar');
    assert.equal(U.slug('!!!'), 'calendar');
    assert.equal(U.slug('x'.repeat(80)).length, 60);
  });

  it('never ends a shortened slug with a hyphen', function () {
    assert.equal(U.slug('a'.repeat(59) + ' b'), 'a'.repeat(59));
    assert.equal(U.slug('a'.repeat(58) + ' - b'), 'a'.repeat(58) + '-b', 'a hyphen inside the limit stays');
    assert.equal(U.slug('a'.repeat(59) + ' - b'), 'a'.repeat(59));
  });
});

describe('core: file names', function () {
  it('reads extensions, base names and stems', function () {
    assert.equal(U.fileExt('Rota.FINAL.XLSX'), 'xlsx');
    assert.equal(U.fileExt('noext'), '');
    assert.equal(U.fileExt(''), '');
    assert.equal(U.baseName('C:\\Users\\sam\\rota.xlsx'), 'rota.xlsx');
    assert.equal(U.baseName('/a/b/term card.csv'), 'term card.csv');
    assert.equal(U.stem('/a/b/rota.v2.csv'), 'rota.v2');
    assert.equal(U.stem('fixtures-2nd-xv-pasted.txt'), 'fixtures-2nd-xv-pasted');
  });

  it('exposes month and weekday names', function () {
    assert.equal(U.MONTHS.length, 12);
    assert.equal(U.MONTHS[0], 'January');
    assert.equal(U.MON3[8], 'Sep');
    assert.equal(U.WEEKDAYS[6], 'Sunday');
    assert.equal(U.WD3[0], 'Mon');
  });
});
