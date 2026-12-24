// Reading dates and times as people write them (src/model/30-parse.js): shift
// shorthand such as "7-3" and "2-10", 12- and 24-hour clocks, kick-off times,
// open ends and TBC; durations; dates with ordinals, weekdays, two-digit
// years and no year at all; day-first or month-first voting; picking a year
// from the run of dates (never jumping a year for a weekday typo); teaching
// week patterns and the context lines above a rota or timetable.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY, plain, buildText } = require('./helpers.js');

const P = M.parse;
// "07:00-15:00", with "+1" when the finish is the next day and "open" for no finish
function rng(s) {
  const r = P.parseTimeRange(s);
  if (!r) return null;
  if (r.openEnd) return U.hm(r.start) + '-open';
  return U.hm(r.start) + '-' + (r.end >= 1440 ? U.hm(r.end - 1440) + '+1' : U.hm(r.end));
}

describe('parse: one time of day', function () {
  const cases = {
    '1930': [1170, true], '0930': [570, true], '1830hrs': [1110, true], '07:00': [420, true], '19:30': [1170, true], '10:30': [630, true], '19.30': [1170, true],
    '7': [420, false], '7:30': [450, false], '7.30': [450, false], '10.30': [630, false], '13': [780, true], '0:30': [30, true], '24:00': [1440, true], '18h30': [1110, true],
    '7am': [420, true], '2.30pm': [870, true], '12am': [0, true], '12pm': [720, true], '12.30 pm': [750, true], '2 p.m.': [840, true], '7 a.m.': [420, true], '930am': [570, true],
    'KO 3pm': [900, true], 'kick-off 2pm': [840, true], '3pm ko': [900, true], 'at 7pm': [1140, true], 'from 6.30pm': [1110, true], 'doors 7pm': [1140, true], 'Meet 12.45': [765, false],
    'noon': [720, true], 'midday': [720, true], '12 noon': [720, true], 'midnight': [0, true]
  };
  Object.keys(cases).forEach(function (s) {
    it('reads "' + s + '"', function () {
      const t = P.parseTime(s);
      assert.ok(t, s);
      assert.equal(t.min, cases[s][0]);
      assert.equal(t.exact, cases[s][1], 'exact');
    });
  });

  it('marks am, pm, midnight and bare hours', function () {
    assert.equal(P.parseTime('7am').half, 'am');
    assert.equal(P.parseTime('7pm').half, 'pm');
    assert.equal(P.parseTime('7').half, null);
    assert.equal(P.parseTime('7').bare, true);
    assert.equal(P.parseTime('7:30').bare, false);
    assert.equal(P.parseTime('midnight').midnight, true);
  });

  it('refuses things that are not times', function () {
    ['', 'late', 'TBC', '25', '7.65', '13pm', '0am', 'Dover', '9-5', '2460'].forEach(function (s) { assert.equal(P.parseTime(s), null, s); });
  });

  it('reads "1230pm" like "930am"', function () {
    assert.equal(P.parseTime('1230pm').min, 750);
    assert.equal(P.parseTime('1230am').min, 30);
    assert.equal(P.parseTime('1130pm').min, 1410);
    assert.equal(P.parseTime('0930pm').min, 1290);
    assert.equal(P.parseTime('1330pm'), null, 'no hour 13 on a 12-hour clock');
  });
});

describe('parse: a range of time', function () {
  const cases = {
    '7-3': '07:00-15:00', '9-5': '09:00-17:00', '2-10': '14:00-22:00', '10-10': '10:00-22:00', '12-8': '12:00-20:00', '8-4': '08:00-16:00',
    '6-2': '06:00-14:00', '11-7': '11:00-19:00', '5-11': '17:00-23:00', '1-9': '13:00-21:00', '12-4': '12:00-16:00', '9-12': '09:00-12:00', '9-17': '09:00-17:00',
    '07:00-15:00': '07:00-15:00', '22:00-06:00': '22:00-06:00+1', '0700-1500': '07:00-15:00', '09:30-17:30': '09:30-17:30', '9:30-5:30': '09:30-17:30',
    '7.30-3.30': '07:30-15:30', '10:00-6': '10:00-18:00', '10-6.30': '10:00-18:30',
    '9am - 5pm': '09:00-17:00', '9-5pm': '09:00-17:00', '9 - 1pm': '09:00-13:00', '11-2pm': '11:00-14:00', '3-11pm': '15:00-23:00', '1-5pm': '13:00-17:00',
    '6am-2pm': '06:00-14:00', '7a-3p': '07:00-15:00', '7pm-11': '19:00-23:00', '2pm-10': '14:00-22:00', '10pm-2am': '22:00-02:00+1', '12am-8am': '00:00-08:00',
    '10 till 6': '10:00-18:00', '8 to 4': '08:00-16:00', '10:00 to 18:00': '10:00-18:00', '10 until 4': '10:00-16:00', '10\u20136': '10:00-18:00', '10\u20146': '10:00-18:00',
    'noon-2pm': '12:00-14:00', 'midday-1pm': '12:00-13:00', '22:00-midnight': '22:00-00:00+1', '10pm-midnight': '22:00-00:00+1', '9-24': '09:00-00:00+1',
    '6pm-late': '18:00-open', '19:00-late': '19:00-open', '10-close': '10:00-open', '5pm till close': '17:00-open'
  };
  Object.keys(cases).forEach(function (s) {
    it('reads "' + s + '" as ' + cases[s], function () { assert.equal(rng(s), cases[s]); });
  });

  it('says what it assumed about shorthand', function () {
    assert.deepEqual(plain(P.parseTimeRange('2-10').notes), ['read 02:00 as 14:00', 'finish read as 22:00']);
    assert.deepEqual(plain(P.parseTimeRange('7-3').notes), ['finish read as 15:00']);
    assert.deepEqual(plain(P.parseTimeRange('22:00-06:00').notes), ['finishes the next day']);
    assert.deepEqual(plain(P.parseTimeRange('6pm-late').notes), ['no finish time given']);
    assert.deepEqual(plain(P.parseTimeRange('09:00-17:00').notes), []);
  });

  it('refuses things that are not ranges', function () {
    ['abc', '7', '25-3', '7-3 Dover', 'Mon-Fri', '', 'TBC'].forEach(function (s) { assert.equal(P.parseTimeRange(s), null, s); });
  });

  it('reads a morning start with a bare finish as finishing that afternoon', function () {
    assert.equal(rng('11am-1'), '11:00-13:00');
    assert.equal(rng('10am-2'), '10:00-14:00');
    assert.equal(rng('9.30am-1'), '09:30-13:00');
  });

  it('reads "12-12" as noon to midnight, not a 24-hour shift', function () {
    assert.equal(rng('12-12'), '12:00-00:00+1');
    assert.equal(rng('2-12'), '14:00-00:00+1');
    assert.deepEqual(plain(P.parseTimeRange('2-12').notes), ['read 02:00 as 14:00', 'finish read as midnight']);
    assert.equal(rng('6-12'), '06:00-12:00');
    assert.equal(rng('11-12'), '11:00-12:00');
  });

  it('still reads other bare finishes after an am or pm start sensibly', function () {
    assert.equal(rng('8am-6'), '08:00-18:00');
    assert.equal(rng('6am-2'), '06:00-14:00');
    assert.equal(rng('11am-11'), '11:00-23:00');
    assert.equal(rng('9am-10'), '09:00-10:00');
    assert.equal(rng('10pm-6'), '22:00-06:00+1');
  });

  it('reads a night shift starting at midnight', function () {
    assert.equal(rng('midnight-8am'), '00:00-08:00');
    assert.equal(rng('midnight-6'), '00:00-06:00');
    assert.equal(rng('midnight-noon'), '00:00-12:00');
  });
});

describe('parse: to be confirmed', function () {
  it('knows the ways of saying not yet known', function () {
    ['TBC', 'tba', 'TBD', 'T.B.C.', 'to be confirmed', 'To Be Arranged', 'Time TBC', 'KO TBC', 'tbc ko', '?', '??', '-', '  tbc  '].forEach(function (s) {
      assert.equal(P.isTBC(s), true, s);
    });
  });
  it('does not mistake other words for TBC', function () {
    ['later', 'n/a', 'TBC venue', '7pm', 'Quiz', ''].forEach(function (s) { assert.equal(P.isTBC(s), false, s); });
  });
});

describe('parse: durations', function () {
  const cases = { '90 mins': 90, '1h30': 90, '1.5 hours': 90, '2 hrs': 120, '45m': 45, '1:30': 90, '1 hour 30 minutes': 90, '2h 15m': 135, '2 hours': 120,
    '1 hour': 60, '30 minutes': 30, '1hr': 60, '3h': 180, '1.25 h': 75, '0:45': 45 };
  it('reads minutes and hours in the usual forms', function () {
    Object.keys(cases).forEach(function (s) { assert.equal(P.parseDuration(s), cases[s], s); });
  });
  it('gives null for things that are not durations', function () {
    ['an hour', '90', 'all day', '', 'two hours'].forEach(function (s) { assert.equal(P.parseDuration(s), null, s); });
  });
});

describe('parse: dates', function () {
  function dmy(s, order) { const p = P.parseDate(s, order); return p && !p.invalid && !p.weekdayOnly ? [p.y, p.m, p.d, p.wd] : p; }

  it('reads day, month and year in words, with ordinals and filler', function () {
    assert.deepEqual(dmy('Sat 9th Jan'), [null, 1, 9, 5]);
    assert.deepEqual(dmy('Saturday the 9th of January, 2027'), [2027, 1, 9, 5]);
    assert.deepEqual(dmy('9 January 2027'), [2027, 1, 9, null]);
    assert.deepEqual(dmy('Monday, 4 January 2027'), [2027, 1, 4, 0]);
    assert.deepEqual(dmy('1st Jan'), [null, 1, 1, null]);
    assert.deepEqual(dmy('2nd Feb'), [null, 2, 2, null]);
    assert.deepEqual(dmy('3rd Mar'), [null, 3, 3, null]);
    assert.deepEqual(dmy('22nd Apr'), [null, 4, 22, null]);
    assert.deepEqual(dmy('sat. 9 jan.'), [null, 1, 9, 5]);
    assert.deepEqual(dmy('  4  jan '), [null, 1, 4, null]);
  });

  it('reads month first in words', function () {
    assert.deepEqual(dmy('Jan 9 2027'), [2027, 1, 9, null]);
    assert.deepEqual(dmy('January 9th'), [null, 1, 9, null]);
    assert.deepEqual(dmy('Sept 3'), [null, 9, 3, null]);
    assert.deepEqual(dmy('3 Sept'), [null, 9, 3, null]);
  });

  it('reads short and long weekday names', function () {
    assert.equal(P.parseDate('Thurs 7 Jan').wd, 3);
    assert.equal(P.parseDate('Weds 6 Jan').wd, 2);
    assert.equal(P.parseDate('Tues 5 Jan').wd, 1);
    assert.equal(P.parseDate('tu 5 jan').wd, 1);
    assert.equal(P.weekdayWord('Sunday'), 6);
    assert.equal(P.weekdayWord('fri.'), 4);
    assert.equal(P.weekdayWord('week'), null);
    assert.equal(P.weekdayWord('s'), null);
    assert.equal(P.monthWord('Sept'), 9);
    assert.equal(P.monthWord('June'), 6);
    assert.equal(P.monthWord('Junk'), null);
  });

  it('reads numeric dates day first by default and month first when told', function () {
    assert.deepEqual(dmy('09/01/2027'), [2027, 1, 9, null]);
    assert.deepEqual(dmy('9/1'), [null, 1, 9, null]);
    assert.deepEqual(dmy('4.1.27'), [2027, 1, 4, null]);
    assert.deepEqual(dmy('4-1-2027'), [2027, 1, 4, null]);
    assert.deepEqual(dmy('mon 04/01'), [null, 1, 4, 0]);
    assert.deepEqual(dmy('01/04/2027', 'mdy'), [2027, 1, 4, null]);
    assert.deepEqual(dmy('12/25/2027'), [2027, 12, 25, null], 'a month over 12 swaps round by itself');
    assert.deepEqual(dmy('25/12', 'mdy'), [null, 12, 25, null]);
    assert.equal(P.parseDate('04/01/2027').numeric, true);
  });

  it('reads ISO, compact and spreadsheet-style dates', function () {
    assert.deepEqual(dmy('2027-01-09'), [2027, 1, 9, null]);
    assert.deepEqual(dmy('20270109'), [2027, 1, 9, null]);
    assert.deepEqual(dmy('9-Jan-27'), [2027, 1, 9, null]);
    assert.deepEqual(dmy('9-jan'), [null, 1, 9, null]);
  });

  it('turns two-digit years into this century or the last', function () {
    assert.equal(P.parseDate('04/01/27').y, 2027);
    assert.equal(P.parseDate('9 Jan 27').y, 2027);
    assert.equal(P.parseDate('15/06/99').y, 1999);
    assert.equal(P.parseDate('15/06/69').y, 2069);
    assert.equal(P.parseDate('15/06/70').y, 1970);
  });

  it('keeps a time written after the date as the rest', function () {
    assert.equal(P.parseDate('4 jan 19:30').rest, '19:30');
    assert.equal(P.parseDate('Sun 10 January 2027 10:30').rest, '10:30');
    assert.equal(P.parseDate('Sun 10 January 2027 10:30').y, 2027);
    assert.equal(P.parseDate('4 jan 2027 10am').y, 2027);
    assert.equal(P.parseDate('4 January 2027 (bank hol)').rest, '(bank hol)');
  });

  it('reads a weekday on its own, with or without a day of the month', function () {
    assert.deepEqual(plain(P.parseDate('Sat')), { wd: 5, weekdayOnly: true, dayOfMonth: null });
    assert.deepEqual(plain(P.parseDate('Saturday')), { wd: 5, weekdayOnly: true, dayOfMonth: null });
    assert.deepEqual(plain(P.parseDate('Mon 4')), { wd: 0, weekdayOnly: true, dayOfMonth: 4 });
  });

  it('flags dates that do not exist', function () {
    ['31 February', '31/02/2027', '29 Feb 2027', '30/02', '2027-02-30', '32 Jan', '31 April 2027'].forEach(function (s) {
      const p = P.parseDate(s);
      assert.ok(p && p.invalid, s);
    });
    assert.equal(P.parseDate('29 Feb 2028').invalid, undefined);
    assert.equal(P.parseDate('29 Feb').invalid, undefined, 'there is a 29 February in some year');
  });

  it('gives null for things that are not dates', function () {
    ['', '9th', 'January', 'Quiz night', '13/14/2027', '0/1/2027', 'week 3'].forEach(function (s) { assert.equal(P.parseDate(s), null, s); });
  });

  it('normalises the text it reads', function () {
    assert.equal(P.normDateText('Saturday the 9th of January, 2027'), 'saturday 9 january 2027');
    assert.equal(P.normDateText('4jan'), '4 jan');
  });
});

describe('parse: day first or month first', function () {
  it('votes from the values that can only be one way', function () {
    assert.deepEqual(plain(P.voteOrder(['13/01/2027', '04/01/2027'])), { order: 'dmy', sure: true });
    assert.deepEqual(plain(P.voteOrder(['01/13/2027', '01/04/2027'])), { order: 'mdy', sure: true });
    assert.deepEqual(plain(P.voteOrder(['Mon 13/01', 'Tue 14/01'])), { order: 'dmy', sure: true });
    assert.deepEqual(plain(P.voteOrder(['13/01', '01/13', '01/14'])), { order: 'mdy', sure: true });
  });
  it('stays day first, unsure, without evidence', function () {
    assert.deepEqual(plain(P.voteOrder(['04/01', '05/01'])), { order: 'dmy', sure: false });
    assert.deepEqual(plain(P.voteOrder([])), { order: 'dmy', sure: false });
    assert.deepEqual(plain(P.voteOrder(['Quiz', '19:30'])), { order: 'dmy', sure: false });
  });
  it('only counts whole dates as votes, never times or shift ranges', function () {
    assert.deepEqual(plain(P.voteOrder(['9-5', '7-3', '10-12'])), { order: 'dmy', sure: false });
    assert.deepEqual(plain(P.voteOrder(['13.01.2027'])), { order: 'dmy', sure: true });
    assert.deepEqual(plain(P.voteOrder(['13-01-2027'])), { order: 'dmy', sure: true });
    assert.deepEqual(plain(P.voteOrder(['Sat 13/01'])), { order: 'dmy', sure: true });
    assert.deepEqual(plain(P.voteOrder(['13.01', '04.01'])), { order: 'dmy', sure: false }, 'a dotted pair without a year could be a time');
  });

  it('does not count times like 7.30pm as month-first dates', function () {
    assert.equal(P.voteOrder(['04/01/2027', '7.30pm', '8.30pm']).order, 'dmy');
    const r = buildText('socials.csv', 'Date,Event,Time\n04/01/2027,Quiz,7.30pm\n11/01/2027,Ceilidh,8.30pm\n18/01/2027,Pub golf,7.30pm\n');
    assert.deepEqual(Array.from(r.events, function (e) { return U.isoDate(e.day); }), ['2027-01-04', '2027-01-11', '2027-01-18']);
  });
});

describe('parse: choosing the year', function () {
  function year(m, d, wd, ctx) { const r = P.resolveYear(m, d, wd, ctx || { ref: TODAY }); return r && r.y; }

  it('runs on from about today', function () {
    assert.equal(year(1, 9, 5), 2027);
    assert.equal(year(12, 28, null), 2026);
    assert.equal(year(12, 1, null), 2026, 'a few weeks ago stays this year');
    assert.equal(year(6, 1, null), 2027);
    assert.equal(year(3, 1, null), 2027);
    assert.equal(year(11, 1, null), 2027, 'nearly two months ago goes to next year');
  });

  it('follows the dates before it', function () {
    assert.equal(year(1, 4, null, { ref: D(2027, 6, 1), prev: D(2027, 12, 20) }), 2028);
    assert.equal(year(12, 30, null, { ref: D(2027, 6, 1), prev: D(2027, 12, 20) }), 2027);
    assert.equal(year(1, 4, null, {}), 2027, 'with no context it counts from 1 January 2027');
  });

  it('never moves a date a year because the weekday is a typo', function () {
    const r = P.resolveYear(2, 14, 5, { ref: TODAY });
    assert.equal(r.y, 2027, 'Sat 14 Feb is a Sunday in 2027 but stays in 2027, not 2026 when it was a Saturday');
    assert.equal(r.byWeekday, false);
    assert.equal(year(3, 3, 3, { ref: TODAY, prev: D(2027, 2, 20) }), 2027, 'the term card\u2019s Thu for a Wednesday');
  });

  it('gives null when the date cannot exist near that year', function () {
    assert.equal(P.resolveYear(2, 30, null, { ref: TODAY }), null);
  });

  it('finds the nearest 29 February when no nearby year has one', function () {
    assert.equal(year(2, 29, 1, { ref: TODAY }), 2028);
    assert.equal(year(2, 29, null, { ref: D(2029, 6, 1) }), 2028);
    assert.equal(year(2, 29, null, { ref: D(2028, 1, 10) }), 2028);
  });

  it('keeps reading a list when one row says 29 February with no year', function () {
    const list = buildText('socials.csv', 'Date,Event,Time\nTue 15 Feb,Quiz,19:30\nTue 22 Feb,Ceilidh,20:00\nTue 29 Feb,Social,19:00\nTue 7 Mar,Talk,19:00\n');
    assert.ok(list.events.length >= 3, 'the other rows are still read');
    assert.ok(list.findings.every(function (f) { return !/Cannot read properties/.test(f.detail); }));
    const lines = buildText('fixtures.txt', 'Club fixtures\nSat 19 Feb v Hawks 2pm\nTue 29 Feb v Rovers 7pm\nSat 4 Mar v Vikings 2pm\n');
    assert.ok(lines.events.length >= 2);
  });
});

describe('parse: teaching weeks', function () {
  const cases = { '1-5, 7-11': [1, 2, 3, 4, 5, 7, 8, 9, 10, 11], '1,3,5': [1, 3, 5], '1-5 7-11': [1, 2, 3, 4, 5, 7, 8, 9, 10, 11], '2, 4, 8, 10': [2, 4, 8, 10],
    '3-5, 8-10': [3, 4, 5, 8, 9, 10], 'wk 2-11': [2, 3, 4, 5, 6, 7, 8, 9, 10, 11], 'weeks 1 to 10': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 'Weeks 1-3 and 5': [1, 2, 3, 5],
    'Wk 1, wk 3': [1, 3], 'all': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], 'weekly': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], 'odd': [1, 3, 5, 7, 9, 11], 'even': [2, 4, 6, 8, 10],
    '7': [7], '1\u20133': [1, 2, 3] };
  Object.keys(cases).forEach(function (s) {
    it('reads "' + s + '"', function () { assert.deepEqual(plain(P.parseWeeks(s)), cases[s]); });
  });
  it('uses the term length it is given', function () {
    assert.deepEqual(plain(P.parseWeeks('all', 5)), [1, 2, 3, 4, 5]);
    assert.deepEqual(plain(P.parseWeeks('odd', 6)), [1, 3, 5]);
  });
  it('refuses backwards, huge or wordy patterns', function () {
    ['11-1', '', 'abc', '1-100', 'reading week'].forEach(function (s) { assert.equal(P.parseWeeks(s), null, s); });
  });
  it('reads "every week" as all of them', function () {
    assert.deepEqual(plain(P.parseWeeks('every week')), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]);
  });
  it('reads "w1-3" with the w joined on', function () {
    assert.deepEqual(plain(P.parseWeeks('w1-3')), [1, 2, 3]);
    assert.deepEqual(plain(P.parseWeeks('W 1-3')), [1, 2, 3]);
    assert.deepEqual(plain(P.parseWeeks('all weeks')), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]);
    assert.equal(P.parseWeeks('Wednesday'), null, 'a word starting with w is not a week');
  });
});

describe('parse: context lines', function () {
  it('reads a week-commencing line', function () {
    const c = P.findContext(['w/c 4 January 2027']);
    assert.deepEqual([c.weekStart.y, c.weekStart.m, c.weekStart.d], [2027, 1, 4]);
    assert.equal(c.weekText, 'w/c 4 January 2027');
    assert.equal(c.year, 2027);
    const n = P.findContext(['week commencing 04/01/27']).weekStart;
    assert.deepEqual([n.y, n.m, n.d], [2027, 1, 4]);
    const e = P.findContext(['Rota for w/c 11/01/27 - shout if you can\'t do yours!']).weekStart;
    assert.deepEqual([e.y, e.m, e.d], [2027, 1, 11]);
    const w = P.findContext(['W/C: Mon 4th Jan']).weekStart;
    assert.deepEqual([w.y, w.m, w.d, w.wd], [null, 1, 4, 0]);
    assert.equal(P.findContext(['week beginning Mon 4 Jan']).weekStart.d, 4);
    assert.equal(P.findContext(['Week commencing 4 January 2027']).weekStart.d, 4);
  });

  it('reads when week 1 begins', function () {
    const c = P.findContext(['Week 1 begins Monday 11 January 2027']);
    assert.deepEqual([c.termStart.y, c.termStart.m, c.termStart.d, c.termStart.wd], [2027, 1, 11, 0]);
    assert.equal(P.findContext(['Spring term 2027 timetable: Week 1 begins Monday 11 January 2027']).termStart.d, 11);
    assert.equal(P.findContext(['Week 1 starts on 11/01/2027']).termStart.m, 1);
    assert.equal(P.findContext(['week 10 begins 15 March 2027']).termStart, undefined, 'week 10 is not week 1');
  });

  it('reads a season', function () {
    assert.deepEqual(plain(P.findContext(['2026/27 season']).season), { from: 2026, to: 2027 });
    assert.deepEqual(plain(P.findContext(['Season 2026-2027']).season), { from: 2026, to: 2027 });
    assert.deepEqual(plain(P.findContext(['Fenwick Vale RFC 2nd XV: fixtures for the second half of the 2026/27 season']).season), { from: 2026, to: 2027 });
  });

  it('finds nothing in ordinary text', function () {
    assert.deepEqual(plain(P.findContext(['nothing here'])), {});
    assert.deepEqual(plain(P.findContext(['Newcastle 4 Jan'])), {});
  });

  it('does not read an ISO date as a season, only consecutive years', function () {
    assert.equal(P.findContext(['2027-01-04']).season, undefined);
    assert.equal(P.findContext(['2026/28 season']).season, undefined);
    assert.deepEqual(plain(P.findContext(['term 2027/28']).season), { from: 2027, to: 2028 });
    assert.deepEqual(plain(P.findContext(['2026-27']).season), { from: 2026, to: 2027 });
  });
});
