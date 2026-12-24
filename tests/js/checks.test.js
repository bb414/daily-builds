// The checks (src/model/60-checks.js): UK bank holidays for England and Wales,
// Scotland and Northern Ireland from 2020 to 2028 against the published lists
// (substitute days, VE Day 2020, the Platinum Jubilee and State Funeral of
// 2022 and the Coronation of 2023), Easter Sunday for many years, the London
// clock changes of 2026 and 2027, and every kind of finding, each made from a
// small invented table or set of events so it is clear when it should appear
// and when it should not, including one person's rota checked against their
// own timetable and fixtures.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY, plain, ev, buildText, python, finding, findingTypes, countBy } = require('./helpers.js');

const C = M.checks;
const L = 'Europe/London';
const ctx = { tz: L, ref: TODAY, region: 'england-wales', sources: { x: 'rota.csv' } };
function iso(list) { return Array.from(list, function (h) { return U.isoDate(h.day); }); }
function check(events, issues, extra) { return C.runChecks(events, issues || [], Object.assign({}, ctx, extra || {})); }

// From the published UK bank holiday lists.
const ENGLAND = {
  2020: ['2020-01-01', '2020-04-10', '2020-04-13', '2020-05-08', '2020-05-25', '2020-08-31', '2020-12-25', '2020-12-28'],
  2021: ['2021-01-01', '2021-04-02', '2021-04-05', '2021-05-03', '2021-05-31', '2021-08-30', '2021-12-27', '2021-12-28'],
  2022: ['2022-01-03', '2022-04-15', '2022-04-18', '2022-05-02', '2022-06-02', '2022-06-03', '2022-08-29', '2022-09-19', '2022-12-26', '2022-12-27'],
  2023: ['2023-01-02', '2023-04-07', '2023-04-10', '2023-05-01', '2023-05-08', '2023-05-29', '2023-08-28', '2023-12-25', '2023-12-26'],
  2024: ['2024-01-01', '2024-03-29', '2024-04-01', '2024-05-06', '2024-05-27', '2024-08-26', '2024-12-25', '2024-12-26'],
  2025: ['2025-01-01', '2025-04-18', '2025-04-21', '2025-05-05', '2025-05-26', '2025-08-25', '2025-12-25', '2025-12-26'],
  2026: ['2026-01-01', '2026-04-03', '2026-04-06', '2026-05-04', '2026-05-25', '2026-08-31', '2026-12-25', '2026-12-28'],
  2027: ['2027-01-01', '2027-03-26', '2027-03-29', '2027-05-03', '2027-05-31', '2027-08-30', '2027-12-27', '2027-12-28'],
  2028: ['2028-01-03', '2028-04-14', '2028-04-17', '2028-05-01', '2028-05-29', '2028-08-28', '2028-12-25', '2028-12-26']
};
const SCOTLAND = {
  2020: ['2020-01-01', '2020-01-02', '2020-04-10', '2020-05-08', '2020-05-25', '2020-08-03', '2020-11-30', '2020-12-25', '2020-12-28'],
  2021: ['2021-01-01', '2021-01-04', '2021-04-02', '2021-05-03', '2021-05-31', '2021-08-02', '2021-11-30', '2021-12-27', '2021-12-28'],
  2022: ['2022-01-03', '2022-01-04', '2022-04-15', '2022-05-02', '2022-06-02', '2022-06-03', '2022-08-01', '2022-09-19', '2022-11-30', '2022-12-26', '2022-12-27'],
  2023: ['2023-01-02', '2023-01-03', '2023-04-07', '2023-05-01', '2023-05-08', '2023-05-29', '2023-08-07', '2023-11-30', '2023-12-25', '2023-12-26'],
  2024: ['2024-01-01', '2024-01-02', '2024-03-29', '2024-05-06', '2024-05-27', '2024-08-05', '2024-12-02', '2024-12-25', '2024-12-26'],
  2025: ['2025-01-01', '2025-01-02', '2025-04-18', '2025-05-05', '2025-05-26', '2025-08-04', '2025-12-01', '2025-12-25', '2025-12-26'],
  2026: ['2026-01-01', '2026-01-02', '2026-04-03', '2026-05-04', '2026-05-25', '2026-08-03', '2026-11-30', '2026-12-25', '2026-12-28'],
  2027: ['2027-01-01', '2027-01-04', '2027-03-26', '2027-05-03', '2027-05-31', '2027-08-02', '2027-11-30', '2027-12-27', '2027-12-28'],
  2028: ['2028-01-03', '2028-01-04', '2028-04-14', '2028-05-01', '2028-05-29', '2028-08-07', '2028-11-30', '2028-12-25', '2028-12-26']
};
const NORTHERN_IRELAND = {
  2020: ['2020-01-01', '2020-03-17', '2020-04-10', '2020-04-13', '2020-05-08', '2020-05-25', '2020-07-13', '2020-08-31', '2020-12-25', '2020-12-28'],
  2021: ['2021-01-01', '2021-03-17', '2021-04-02', '2021-04-05', '2021-05-03', '2021-05-31', '2021-07-12', '2021-08-30', '2021-12-27', '2021-12-28'],
  2022: ['2022-01-03', '2022-03-17', '2022-04-15', '2022-04-18', '2022-05-02', '2022-06-02', '2022-06-03', '2022-07-12', '2022-08-29', '2022-09-19', '2022-12-26', '2022-12-27'],
  2023: ['2023-01-02', '2023-03-17', '2023-04-07', '2023-04-10', '2023-05-01', '2023-05-08', '2023-05-29', '2023-07-12', '2023-08-28', '2023-12-25', '2023-12-26'],
  2024: ['2024-01-01', '2024-03-18', '2024-03-29', '2024-04-01', '2024-05-06', '2024-05-27', '2024-07-12', '2024-08-26', '2024-12-25', '2024-12-26'],
  2025: ['2025-01-01', '2025-03-17', '2025-04-18', '2025-04-21', '2025-05-05', '2025-05-26', '2025-07-14', '2025-08-25', '2025-12-25', '2025-12-26'],
  2026: ['2026-01-01', '2026-03-17', '2026-04-03', '2026-04-06', '2026-05-04', '2026-05-25', '2026-07-13', '2026-08-31', '2026-12-25', '2026-12-28'],
  2027: ['2027-01-01', '2027-03-17', '2027-03-26', '2027-03-29', '2027-05-03', '2027-05-31', '2027-07-12', '2027-08-30', '2027-12-27', '2027-12-28'],
  2028: ['2028-01-03', '2028-03-17', '2028-04-14', '2028-04-17', '2028-05-01', '2028-05-29', '2028-07-12', '2028-08-28', '2028-12-25', '2028-12-26']
};

describe('checks: bank holidays', function () {
  [['england-wales', ENGLAND], ['scotland', SCOTLAND], ['northern-ireland', NORTHERN_IRELAND]].forEach(function (pair) {
    Object.keys(pair[1]).forEach(function (y) {
      it(pair[0] + ' ' + y + ' matches the published list', function () {
        assert.deepEqual(iso(C.bankHolidays(+y, pair[0])), pair[1][y]);
      });
    });
  });

  function nameOn(y, region, isoDay) { return C.bankHolidays(y, region).filter(function (h) { return U.isoDate(h.day) === isoDay; })[0].name; }

  it('names substitute days', function () {
    assert.equal(nameOn(2022, 'england-wales', '2022-01-03'), 'New Year\u2019s Day (substitute day)');
    assert.equal(nameOn(2022, 'england-wales', '2022-12-26'), 'Boxing Day');
    assert.equal(nameOn(2022, 'england-wales', '2022-12-27'), 'Christmas Day (substitute day)');
    assert.equal(nameOn(2027, 'england-wales', '2027-12-27'), 'Christmas Day (substitute day)');
    assert.equal(nameOn(2027, 'england-wales', '2027-12-28'), 'Boxing Day (substitute day)');
    assert.equal(nameOn(2026, 'england-wales', '2026-12-28'), 'Boxing Day (substitute day)');
    assert.equal(nameOn(2023, 'scotland', '2023-01-03'), '2nd January (substitute day)');
    assert.equal(nameOn(2024, 'scotland', '2024-12-02'), 'St Andrew\u2019s Day (substitute day)');
    assert.equal(nameOn(2024, 'northern-ireland', '2024-03-18'), 'St Patrick\u2019s Day (substitute day)');
    assert.equal(nameOn(2025, 'northern-ireland', '2025-07-14'), 'Battle of the Boyne (Orangemen\u2019s Day) (substitute day)');
  });

  it('names the one-off days of 2020, 2022 and 2023', function () {
    assert.match(nameOn(2020, 'england-wales', '2020-05-08'), /VE Day/i);
    assert.equal(nameOn(2022, 'england-wales', '2022-06-03'), 'Platinum Jubilee bank holiday');
    assert.equal(nameOn(2022, 'scotland', '2022-09-19'), 'State Funeral of Queen Elizabeth II');
    assert.equal(nameOn(2023, 'northern-ireland', '2023-05-08'), 'Bank holiday for the coronation of King Charles III');
    assert.equal(nameOn(2027, 'england-wales', '2027-03-26'), 'Good Friday');
    assert.equal(nameOn(2027, 'england-wales', '2027-08-30'), 'Summer bank holiday');
  });

  it('has none for no region', function () {
    assert.deepEqual(plain(C.bankHolidays(2027, 'none')), []);
    assert.deepEqual(plain(C.bankHolidays(2027)), []);
    assert.equal(C.REGIONS.scotland, 'Scotland');
  });
});

describe('checks: Easter and the clocks', function () {
  const EASTER = { 1583: '1583-04-10', 1600: '1600-04-02', 1700: '1700-04-11', 1800: '1800-04-13', 1818: '1818-03-22', 1900: '1900-04-15', 1943: '1943-04-25',
    1961: '1961-04-02', 2000: '2000-04-23', 2008: '2008-03-23', 2011: '2011-04-24', 2016: '2016-03-27', 2019: '2019-04-21', 2020: '2020-04-12', 2021: '2021-04-04',
    2022: '2022-04-17', 2023: '2023-04-09', 2024: '2024-03-31', 2025: '2025-04-20', 2026: '2026-04-05', 2027: '2027-03-28', 2028: '2028-04-16', 2029: '2029-04-01',
    2030: '2030-04-21', 2038: '2038-04-25', 2049: '2049-04-18', 2100: '2100-03-28', 2285: '2285-03-22', 2400: '2400-04-16' };

  it('finds Easter Sunday', function () {
    Object.keys(EASTER).forEach(function (y) {
      const e = C.easterSunday(+y);
      assert.equal(U.isoDate(e), EASTER[y], y);
      assert.equal(U.weekday(e), 6);
    });
  });

  it('agrees with Python\u2019s dateutil.easter from 1583 to 2600', function (t) {
    const py = python('import json\nfrom dateutil.easter import easter\nprint(json.dumps([easter(y).isoformat() for y in range(1583, 2601)]))');
    if (!py.ok) { t.skip('python3 with dateutil is not available'); return; }
    const want = JSON.parse(py.out);
    for (let y = 1583; y <= 2600; y++) assert.equal(U.isoDate(C.easterSunday(y)), want[y - 1583], String(y));
  });

  it('finds the London clock changes of 2026 and 2027', function () {
    const show = function (y) { return Array.from(C.clockChanges(y, L), function (c) { return U.isoDate(c.day) + ' ' + U.hm(c.atMin) + ' ' + c.delta; }); };
    assert.deepEqual(show(2026), ['2026-03-29 01:00 60', '2026-10-25 02:00 -60']);
    assert.deepEqual(show(2027), ['2027-03-28 01:00 60', '2027-10-31 02:00 -60']);
    assert.equal(new Date(C.clockChanges(2027, L)[0].ms).toISOString(), '2027-03-28T01:00:00.000Z');
    assert.equal(new Date(C.clockChanges(2027, L)[1].ms).toISOString(), '2027-10-31T01:00:00.000Z');
    assert.deepEqual(plain(C.clockChanges(2027, 'UTC')), []);
    assert.deepEqual(Array.from(C.clockChanges(2027, 'America/New_York'), function (c) { return U.isoDate(c.day); }), ['2027-03-14', '2027-11-07']);
    assert.deepEqual(plain(C.clockChanges(2027, 'Asia/Singapore')), []);
  });

  it('puts a change at local midnight on the day it starts', function () {
    // Chile changes at midnight on the first Sundays of April and September (zone data shipped with Node)
    const show = Array.from(C.clockChanges(2027, 'America/Santiago'), function (c) { return U.isoDate(c.day) + ' ' + U.hm(c.atMin) + ' ' + c.delta; });
    assert.deepEqual(show, ['2027-04-04 00:00 -60', '2027-09-05 00:00 60']);
  });

  it('counts the real length of shifts across the changes', function () {
    assert.equal(C.realMinutes(ev({ day: D(2027, 3, 27), start: 1320, end: 1800 }), L), 7 * 60);
    assert.equal(C.realMinutes(ev({ day: D(2027, 10, 30), start: 1320, end: 1800 }), L), 9 * 60);
    assert.equal(C.realMinutes(ev({ day: D(2027, 1, 4), start: 1320, end: 1800 }), L), 8 * 60);
    assert.equal(C.realMinutes(ev({ day: D(2027, 1, 4), allDay: true }), L), 0);
  });
});

describe('checks: findings from reading', function () {
  const mon = D(2027, 1, 4);
  const f = check([], [
    { type: 'unknown-code', sourceId: 'x', code: 'ST', cells: [{ r: 1, c: 2, calendar: 'Ellie', day: mon }, { r: 2, c: 2, calendar: 'Ruth', day: mon }] },
    { type: 'unread', sourceId: 'x', r: 3, c: 4, text: 'meeting', reason: 'could not read "meeting" as a time', calendar: 'Anna' },
    { type: 'need-week', sourceId: 'x', text: 'Mon, Tue' }, { type: 'need-term', sourceId: 'x' },
    { type: 'weekday', sourceId: 'x', r: 5, c: 0, text: 'Sat 14 Feb', day: D(2027, 2, 14), wd: 5, ids: ['a'], where: 'line' },
    { type: 'weekday', sourceId: 'x', r: 6, c: 0, text: 'Thu 3 Mar', day: D(2027, 3, 3), wd: 3, ids: ['b'], where: 'row' },
    { type: 'invalid-date', sourceId: 'x', r: 8, text: '31/02/2027' }, { type: 'year-guessed', sourceId: 'x', count: 12, byWeekday: 0 }, { type: 'carried-date', sourceId: 'x', count: 2 },
    { type: 'unknown-zone', sourceId: 'x', text: 'Atlantis' }, { type: 'capped', sourceId: 'x', count: 1 }, { type: 'todos', sourceId: 'x', count: 3 },
    { type: 'no-dates', sourceId: 'x', text: 'prices.csv' }, { type: 'no-name', sourceId: 'x', r: 3 }]);

  it('makes one finding for each issue, things to fix first and notes last', function () {
    assert.deepEqual(findingTypes(f), ['unknown-code', 'need-week', 'need-term', 'unread', 'weekday', 'weekday', 'invalid-date', 'unknown-zone', 'no-dates', 'no-name',
      'year-guessed', 'carried-date', 'capped', 'todos']);
    assert.deepEqual(Array.from(f, function (x) { return x.level; }), ['fix', 'fix', 'fix', 'check', 'check', 'check', 'check', 'check', 'check', 'check', 'note', 'note', 'note', 'note']);
    assert.ok(f.every(function (x) { return /^[a-z-]+:[0-9a-z]{13}$/.test(x.id); }));
    assert.equal(new Set(Array.from(f, function (x) { return x.id; })).size, f.length);
  });

  it('offers times or a day off for an unknown code and names who has it', function () {
    const u = finding(f, 'unknown-code');
    assert.equal(u.title, 'Code \u201cST\u201d has no times');
    assert.match(u.detail, /Used 2 times \(Ellie, Ruth\)/);
    assert.deepEqual(Array.from(u.fixes, function (x) { return x.id; }), ['code-times', 'code-off']);
    assert.deepEqual(plain(u.cells), [{ sourceId: 'x', r: 1, c: 2 }, { sourceId: 'x', r: 2, c: 2 }]);
  });

  it('offers to move a mismatched weekday to the nearer matching day, or keep it', function () {
    const w = f.filter(function (x) { return x.type === 'weekday'; });
    assert.equal(w[0].title, '\u201cSat 14 Feb\u201d: the day and the date disagree');
    assert.equal(w[0].detail, '14 February 2027 is a Sunday, not a Saturday. One of them is a typo. It is kept on the date for now.');
    assert.deepEqual(plain(w[0].fixes), [{ id: 'move:' + D(2027, 2, 13), label: 'Move to Sat 13 Feb' }, { id: 'keep', label: 'Keep Sun 14 Feb' }]);
    assert.deepEqual(plain(w[1].fixes)[0], { id: 'move:' + D(2027, 3, 4), label: 'Move to Thu 4 Mar' });
    assert.deepEqual(plain(w[0].ids), ['a']);
  });

  it('only offers to keep the date when a rota heading has the wrong weekday', function () {
    // moving "Tue 4 Jan" to Tuesday 5 January would pile its shifts onto the next column
    const h = check([], [{ type: 'weekday', sourceId: 'x', r: 0, c: 2, text: 'Tue 4 Jan', day: D(2027, 1, 4), wd: 1, ids: ['a', 'b'], where: 'header' }]);
    assert.equal(h.length, 1);
    assert.equal(h[0].title, '\u201cTue 4 Jan\u201d: the day and the date disagree');
    assert.equal(h[0].detail, '4 January 2027 is a Monday, not a Tuesday. The columns either side run in order, so the date is most likely right and the shifts stay on it.');
    assert.deepEqual(plain(h[0].fixes), [{ id: 'keep', label: 'It is Mon 4 Jan' }]);
    assert.deepEqual(plain(h[0].ids), ['a', 'b']);
  });

  it('says which week and which week 1 it assumed', function () {
    assert.match(finding(f, 'need-week').detail, /week starting Mon 28 Dec 2026/);
    assert.match(finding(f, 'need-term').detail, /started on Mon 28 Dec 2026/);
    assert.equal(finding(f, 'need-week').fixes[0].id, 'week-start');
    assert.equal(finding(f, 'need-term').fixes[0].id, 'term-start');
  });

  it('words the other findings plainly', function () {
    assert.equal(finding(f, 'unread').title, 'Could not read \u201cmeeting\u201d');
    assert.match(finding(f, 'unread').detail, /^Could not read "meeting" as a time\. It is left out\./);
    assert.equal(finding(f, 'invalid-date').title, 'There is no such date as \u201c31/02/2027\u201d');
    assert.equal(finding(f, 'year-guessed').title, '12 dates had no year');
    assert.equal(finding(f, 'carried-date').title, '2 rows had no date of their own');
    assert.equal(finding(f, 'unknown-zone').title, 'Unknown time zone \u201cAtlantis\u201d');
    assert.match(finding(f, 'unknown-zone').detail, /read in Europe\/London/);
    assert.equal(finding(f, 'capped').title, 'Repeats with no end shown for three years');
    assert.equal(finding(f, 'todos').title, '3 to-do items left out');
    assert.equal(finding(f, 'no-dates').title, 'No dates in prices.csv');
    assert.match(finding(f, 'no-name').detail, /Row 4 has shifts but nobody\u2019s name/);
  });

  it('gives the same finding the same ID every time', function () {
    const again = check([], [{ type: 'need-week', sourceId: 'x', text: 'Mon, Tue' }]);
    assert.equal(again[0].id, finding(f, 'need-week').id);
  });
});

describe('checks: findings about the events', function () {
  const mon = D(2027, 1, 4);

  it('finds nothing in an ordinary week', function () {
    const evs = [0, 1, 2, 3, 4].map(function (k) { return ev({ day: mon + k, start: 540, end: 1020 }); });
    assert.deepEqual(plain(check(evs)), []);
  });

  it('collects time-TBC placeholders and offers to leave them out', function () {
    const f = check([ev({ day: mon, allDay: true, tentative: true, title: 'Cup tie', calendar: 'Team' }), ev({ day: mon + 7, allDay: true, title: 'Holiday', kind: 'leave' })]);
    assert.deepEqual(findingTypes(f), ['tbc']);
    assert.equal(f[0].title, '1 event with the time to be confirmed');
    assert.match(f[0].detail, /Mon 4 Jan Cup tie/);
    assert.equal(f[0].fixes[0].id, 'drop-all');
  });

  it('offers finishing times for an open-ended shift', function () {
    const f = check([ev({ day: mon, start: 1080, end: 1320, openEnd: true, calendar: 'Ola', src: { sourceId: 'x', r: 2, c: 1, text: '6pm-late' } })]);
    assert.deepEqual(findingTypes(f), ['open-end']);
    assert.equal(f[0].title, 'Ola, Mon 4 Jan: no finish time');
    assert.match(f[0].detail, /\u201c6pm-late\u201d has no finish, so it is shown until 22:00/);
    assert.deepEqual(plain(f[0].fixes), [{ id: 'end:1260', label: 'Finish at 21:00' }, { id: 'end:0', label: 'Finish at 00:00' }]);
  });

  it('notes guessed finishes with the commonest length', function () {
    const f = check([ev({ day: mon, start: 1140, end: 1260, guessedEnd: true, kind: 'event', calendar: 'Q' }), ev({ day: mon + 1, start: 1140, end: 1260, guessedEnd: true, kind: 'event', calendar: 'Q' }),
      ev({ day: mon + 2, start: 1140, end: 1230, guessedEnd: true, kind: 'event', calendar: 'Q' })]);
    assert.deepEqual(findingTypes(f), ['guessed-end']);
    assert.equal(f[0].title, '3 events had a start but no finish');
    assert.match(f[0].detail, /lasting 2 hours/);
  });

  it('finds too little rest between working days, and respects the rest setting', function () {
    const evs = [ev({ day: mon, start: 840, end: 1320, calendar: 'Nia' }), ev({ day: mon + 1, start: 420, end: 900, calendar: 'Nia' })];
    const f = check(evs);
    assert.deepEqual(findingTypes(f), ['short-rest']);
    assert.equal(f[0].title, 'Nia: 9 hours between shifts');
    assert.equal(f[0].gap, 540);
    assert.match(f[0].detail, /^From Mon 4 Jan 22:00 to Tue 5 Jan 07:00\./);
    assert.deepEqual(plain(check(evs, [], { restHours: 8 })), []);
    assert.deepEqual(plain(check(evs, [], { restHours: 0 })), [], 'no rest check at all');
    assert.deepEqual(findingTypes(check(evs, [], { restHours: null })), ['short-rest'], 'no setting means 11 hours');
    assert.deepEqual(findingTypes(check(evs, [], { restHours: 12 })), ['short-rest']);
  });

  it('does not count the break in a split shift as rest', function () {
    const f = check([ev({ day: mon, start: 420, end: 660, calendar: 'Cal' }), ev({ day: mon, start: 960, end: 1200, calendar: 'Cal' })]);
    assert.deepEqual(plain(f), []);
  });

  it('works out rest from real time across the clock change', function () {
    const f = check([ev({ day: D(2027, 3, 27), start: 840, end: 1380, calendar: 'Nia' }), ev({ day: D(2027, 3, 28), start: 600, end: 900, calendar: 'Nia' })]);
    assert.equal(finding(f, 'short-rest').gap, 10 * 60, '23:00 to 10:00 looks like 11 hours but is 10 that night');
    const winter = check([ev({ day: D(2027, 1, 9), start: 840, end: 1380, calendar: 'Nia' }), ev({ day: D(2027, 1, 10), start: 600, end: 900, calendar: 'Nia' })]);
    assert.deepEqual(plain(winter), [], 'the same times on an ordinary night are fine');
  });

  it('finds too little rest after an overnight shift', function () {
    const f = check([ev({ day: mon, start: 1320, end: 1800, calendar: 'Nia' }), ev({ day: mon + 1, start: 840, end: 1320, calendar: 'Nia' })]);
    assert.equal(finding(f, 'short-rest').gap, 8 * 60);
    assert.match(finding(f, 'short-rest').detail, /^From Tue 5 Jan 06:00 to Tue 5 Jan 14:00\./);
    const midnight = check([ev({ day: mon, start: 1080, end: 1440, calendar: 'Nia' }), ev({ day: mon + 1, start: 540, end: 1020, calendar: 'Nia' })]);
    assert.equal(finding(midnight, 'short-rest').gap, 9 * 60, 'a shift ending at midnight, then 09:00');
    const fine = check([ev({ day: mon, start: 1320, end: 1800, calendar: 'Nia' }), ev({ day: mon + 1, start: 1080, end: 1440, calendar: 'Nia' })]);
    assert.equal(finding(fine, 'short-rest'), undefined, '06:00 to 18:00 is twelve hours');
  });

  it('tells a clash from the same event twice', function () {
    const f = check([ev({ day: mon, start: 540, end: 1020, calendar: 'Bo' }), ev({ day: mon, start: 540, end: 1020, calendar: 'Bo', src: { sourceId: 'y', r: 1, c: 1 } }),
      ev({ day: mon, start: 600, end: 700, calendar: 'Cy', title: 'Meeting', kind: 'event' }), ev({ day: mon, start: 660, end: 720, calendar: 'Cy', title: 'Call', kind: 'event' })]);
    assert.deepEqual(findingTypes(f), ['duplicate', 'clash']);
    assert.equal(f[0].title, 'Bo: the same event twice');
    assert.match(f[0].detail, /appears twice, once in each file\.$/);
    assert.equal(f[0].fixes[0].label, 'Keep one');
    assert.equal(f[1].title, 'Cy: two things at once');
    assert.equal(f[1].detail, 'Mon 4 Jan 10:00\u201311:40 Meeting overlaps Mon 4 Jan 11:00\u201312:00 Call.');
    assert.equal(f[1].fixes[0].label, 'Leave out Call 11:00');
    assert.equal(f[1].fixes[0].id, 'drop:' + f[1].ids[1]);
  });

  it('does not call back-to-back events a clash, nor events for different people', function () {
    assert.deepEqual(plain(check([ev({ day: mon, start: 540, end: 720, calendar: 'Bo', kind: 'event' }), ev({ day: mon, start: 720, end: 900, calendar: 'Bo', kind: 'event' })])), []);
    assert.deepEqual(plain(check([ev({ day: mon, start: 540, end: 720, calendar: 'Bo' }), ev({ day: mon, start: 540, end: 720, calendar: 'Cy' })])), []);
  });

  it('finds the same all-day event twice', function () {
    const f = check([ev({ day: mon, allDay: true, title: 'Holiday', kind: 'leave', calendar: 'Di' }), ev({ day: mon, allDay: true, title: 'holiday', kind: 'leave', calendar: 'Di' })]);
    assert.deepEqual(findingTypes(f), ['duplicate']);
  });

  it('flags shifts over 12 hours and weeks over 48', function () {
    const long = check([ev({ day: mon, start: 420, end: 1260, calendar: 'Ed' })]);
    assert.deepEqual(findingTypes(long), ['long-shift']);
    assert.equal(long[0].detail, 'Ed Mon 4 Jan 07:00\u201321:00. Worth checking these are not typos.');
    assert.deepEqual(plain(check([ev({ day: mon, start: 420, end: 1140, calendar: 'Ed' })])), [], 'exactly 12 hours is fine');
    const week = check([0, 1, 2, 3, 4].map(function (k) { return ev({ day: mon + k, start: 420, end: 1140, calendar: 'Nia' }); }));
    assert.deepEqual(findingTypes(week), ['long-week']);
    assert.equal(week[0].title, 'Nia: 60 hours in the week of Mon 4 Jan');
    assert.equal(week[0].ids.length, 5);
    const fine = check([0, 1, 2, 3, 4, 5].map(function (k) { return ev({ day: mon + k, start: 540, end: 1020, calendar: 'Ola' }); }));
    assert.deepEqual(plain(fine), [], '48 hours exactly is fine');
  });

  it('warns about the nights the clocks change, with the real hours', function () {
    const fwd = check([ev({ day: D(2027, 3, 27), start: 1320, end: 1800, calendar: 'Nia' })]);
    assert.deepEqual(findingTypes(fwd), ['clock-change']);
    assert.equal(fwd[0].title, 'The clocks go forward on Sun 28 Mar 2027');
    assert.equal(fwd[0].detail, 'At 01:00 local time. Nia\u2019s 22:00\u201306:00 (next day) is really 7 hours. Calendars handle this correctly; pay and rest times should use the real hours.');
    const back = check([ev({ day: D(2027, 10, 30), start: 1320, end: 1800, calendar: 'Nia' })]);
    assert.equal(back[0].title, 'The clocks go back on Sun 31 Oct 2027');
    assert.match(back[0].detail, /is really 9 hours/);
    assert.deepEqual(plain(check([ev({ day: D(2027, 3, 28), start: 540, end: 1020, calendar: 'Ola' })])), [], 'a day shift after the change is not affected');
    assert.deepEqual(plain(check([ev({ day: D(2027, 3, 27), start: 1320, end: 1800, calendar: 'Nia' })], [], { tz: 'UTC' })), []);
  });

  it('notes work on bank holidays, but not leave, and only with a region', function () {
    const evs = [ev({ day: D(2027, 12, 24), start: 540, end: 1020 }), ev({ day: D(2027, 12, 25), start: 540, end: 1020 }), ev({ day: D(2027, 12, 27), start: 540, end: 1020 }),
      ev({ day: D(2027, 12, 28), allDay: true, kind: 'leave', title: 'Holiday' })];
    const f = check(evs);
    assert.deepEqual(findingTypes(f), ['bank-holiday']);
    assert.equal(f[0].title, '1 event on bank holidays');
    assert.equal(f[0].detail, 'Christmas Day (substitute day) (Mon 27 Dec) in England and Wales. Worth a second look for pay, opening hours and who is free.');
    assert.deepEqual(plain(check(evs, [], { region: 'none' })), []);
    const scot = check([ev({ day: D(2027, 1, 4), start: 540, end: 1020 })], [], { region: 'scotland' });
    assert.match(scot[0].detail, /2nd January \(substitute day\) \(Mon 4 Jan\) in Scotland/);
  });

  it('flags a date far from the rest and offers the likely year', function () {
    const evs = [9, 16, 23].map(function (d) { return ev({ day: D(2027, 1, d), start: 1140, end: 1260, kind: 'event', calendar: 'Soc', title: 'Social' }); });
    evs.push(ev({ day: D(2028, 1, 30), start: 1140, end: 1260, kind: 'event', calendar: 'Soc', title: 'Quiz' }));
    const f = check(evs);
    assert.deepEqual(findingTypes(f), ['far-date']);
    assert.equal(f[0].title, 'Sun 30 Jan 2028 is far from the rest');
    assert.match(f[0].detail, /\u201cQuiz\u201d is 12 months away from the other dates in rota\.csv/);
    assert.deepEqual(plain(f[0].fixes), [{ id: 'move:' + D(2027, 1, 30), label: 'Move to Sat 30 Jan 2027' }, { id: 'keep', label: 'It is right' }]);
    assert.deepEqual(plain(check(evs.slice(1))), [], 'with fewer than four dates there is no "rest"');
  });

  it('notes events already over and events marked cancelled, keeping cancelled ones out of the other checks', function () {
    const past = check([ev({ day: D(2026, 12, 1), start: 540, end: 1020 }), ev({ day: D(2027, 1, 5), start: 540, end: 1020 })]);
    assert.deepEqual(findingTypes(past), ['past']);
    assert.equal(past[0].title, '1 event already over');
    assert.match(past[0].detail, /Before today \(Thu 24 Dec 2026\)/);
    assert.deepEqual(plain(check([ev({ day: D(2026, 12, 1), start: 540, end: 1020 })])), [], 'when everything is over it is not worth saying');
    const allDay = check([ev({ day: TODAY - 1, allDay: true, title: 'Holiday', kind: 'leave' }), ev({ day: TODAY, allDay: true, title: 'Holiday', kind: 'leave' }), ev({ day: TODAY + 1, start: 540, end: 1020 })]);
    assert.equal(finding(allDay, 'past').ids.length, 1, 'an all-day entry yesterday is over; one today is not');
    const c = check([ev({ day: mon, start: 600, end: 1020, calendar: 'Cancel', status: 'CANCELLED' }), ev({ day: mon, start: 600, end: 1020, calendar: 'Cancel' })]);
    assert.deepEqual(findingTypes(c), ['cancelled']);
    assert.equal(c[0].title, '1 event marked cancelled');
  });

  it('lists at most 40 findings of a kind, then one note for the rest', function () {
    const evs = [];
    for (let k = 0; k < 45; k++) {
      evs.push(ev({ day: mon + k, start: 600, end: 700, calendar: 'Cy', title: 'Meeting', kind: 'event' }));
      evs.push(ev({ day: mon + k, start: 660, end: 720, calendar: 'Cy', title: 'Call', kind: 'event' }));
    }
    const f = check(evs, [], { region: 'none' });
    assert.deepEqual(countBy(f, 'type'), { clash: 40, more: 1 });
    const more = f[f.length - 1];
    assert.equal(more.type, 'more');
    assert.equal(more.level, 'note');
    assert.equal(more.title, 'And 5 more findings like those above');
    assert.equal(more.detail, 'Only the first 40 of each kind are listed. Fix the ones above, or check the file itself if there are this many.');
    assert.equal(more.ids.length, 10, 'the entries behind the five not listed');
    assert.equal(f.filter(function (x) { return x.type === 'clash'; })[39].detail, 'Fri 12 Feb 10:00\u201311:40 Meeting overlaps Fri 12 Feb 11:00\u201312:00 Call.', 'the first forty in date order');
    assert.deepEqual(countBy(check(evs.slice(0, 80), [], { region: 'none' }), 'type'), { clash: 40 }, 'exactly forty need no note');
  });

  it('finds the rest gap and the unknown code in the sample rota, and nothing more', function () {
    const { buildSamples } = require('./helpers.js');
    const r = buildSamples(['rota-w-c-4-jan-2027.xlsx']);
    assert.deepEqual(findingTypes(r.findings), ['unknown-code', 'short-rest']);
    const rest = finding(r.findings, 'short-rest');
    assert.equal(rest.calendar, 'Priya Shah');
    assert.equal(rest.detail, 'From Fri 8 Jan 22:00 to Sat 9 Jan 07:00. Adults are normally due at least 11 hours\u2019 rest between working days (12 for under-18s).');
    assert.equal(rest.gap, 9 * 60);
  });

  it('finds the clock change and the bank holidays in the samples that have them', function () {
    const { buildSamples } = require('./helpers.js');
    const term = buildSamples(['consulting-society-term-card.csv']);
    assert.deepEqual(findingTypes(term.findings), ['weekday', 'tbc', 'clock-change', 'guessed-end']);
    assert.match(finding(term.findings, 'clock-change').detail, /24-hour case marathon \(charity\), 18:00\u201310:00 \(next day\), is really 15 hours/);
    const tt = buildSamples(['module-timetable.csv']);
    const bh = finding(tt.findings, 'bank-holiday');
    assert.match(bh.detail, /^Good Friday \(Fri 26 Mar\) in England and Wales/);
    assert.equal(bh.ids.length, 1);
    const nodates = buildSamples(['awkward/rota-no-dates.csv']);
    const b2 = finding(nodates.findings, 'bank-holiday');
    assert.equal(b2.title, '6 events on bank holidays');
    assert.match(b2.detail, /Boxing Day \(substitute day\) \(Mon 28 Dec\), New Year\u2019s Day \(Fri 1 Jan\)/);
  });
});

describe('checks: one person across their schedules', function () {
  const { buildSamples } = require('./helpers.js');
  const SAMPLES3 = ['awkward/rota-pasted-from-email.txt', 'module-timetable.csv', 'fixtures-2nd-xv-pasted.txt'];

  it('knows a first name and a full name for the same person', function () {
    assert.equal(C.sameName('Priya', 'Priya Shah'), true);
    assert.equal(C.sameName('priya shah', 'Priya'), true);
    assert.equal(C.sameName('Priya Shah', 'PRIYA SHAH'), true);
    assert.equal(C.sameName('Mei Lin', 'Mei Lin Tan'), true);
    assert.equal(C.sameName('Tom O\u2019Brien', 'tom obrien'), true);
    assert.equal(C.sameName('Sam', 'Samira'), false);
    assert.equal(C.sameName('Priya', 'Priyanka'), false);
    assert.equal(C.sameName('Priya Shah', 'Priya Patel'), false);
    assert.equal(C.sameName('', 'Priya'), false);
    assert.equal(C.sameName('', ''), false);
  });

  it('folds accents and joins hyphens and initials, in any script', function () {
    assert.equal(C.sameName('Zo\u00eb', 'Zoe Smith'), true);
    assert.equal(C.sameName('\u00c9lodie', 'elodie'), true);
    assert.equal(C.sameName('Ren\u00e9e', 'Renee Dupont'), true);
    assert.equal(C.sameName('Ann-Marie', 'Ann Marie'), true);
    assert.equal(C.sameName('J.P. Morgan', 'j p morgan'), true);
    assert.equal(C.sameName('\u041e\u043b\u044f', '\u041e\u043b\u044f \u0418\u0432\u0430\u043d\u043e\u0432\u0430'), true, 'Cyrillic');
    assert.equal(C.sameName('\u738b\u82b3', '\u738b\u82b3'), true, 'Chinese');
    assert.equal(C.sameName('\u738b\u82b3', '\u674e\u82b3'), false);
    assert.equal(C.sameName('Zoe', 'Zoey'), false);
  });

  it('picks out your own rota rows and every schedule that is a calendar of its own', function () {
    const r = buildSamples(SAMPLES3);
    const mine = C.myEvents(r.events, 'Priya');
    assert.deepEqual(countBy(mine, 'calendar'), { Priya: 5, 'Module timetable': 52, 'Fenwick Vale RFC 2nd XV': 12 });
    assert.deepEqual(plain(C.myEvents(r.events, '')), []);
    assert.equal(C.myEvents(r.events, 'Ellie').filter(function (e) { return e.calendar === 'Priya'; }).length, 0);
    const cancelled = Array.from(r.events, function (e, i) { return i === 0 ? Object.assign({}, e, { status: 'CANCELLED' }) : e; });
    assert.equal(C.myEvents(cancelled, 'Priya').length, 68, 'cancelled entries are not yours to attend');
  });

  it('counts entries added by hand as yours only when they were added for you', function () {
    const st = require('./helpers.js').sessionWithSamples(['rota-w-c-4-jan-2027.xlsx']);
    M.session.addEvent(st, { calendar: 'Tom Okafor', title: 'Dentist', day: D(2027, 1, 12), start: 600, end: 660 });
    const onlyTom = C.myEvents(M.session.build(st).events, 'Priya');
    assert.equal(onlyTom.filter(function (e) { return e.byHand; }).length, 0, 'one calendar among the added entries does not make them yours');
    M.session.addEvent(st, { calendar: 'Priya Shah', title: 'Dentist', day: D(2027, 1, 12), start: 600, end: 660 });
    const mine = C.myEvents(M.session.build(st).events, 'Priya');
    assert.deepEqual(Array.from(mine.filter(function (e) { return e.byHand; }), function (e) { return e.calendar + ' ' + e.title; }), ['Priya Shah Dentist']);
    assert.equal(mine.length, 6);
  });

  it('finds the three times Priya\u2019s rota, lectures and fixtures overlap', function () {
    const r = buildSamples(SAMPLES3, { me: 'Priya' });
    const mc = r.findings.filter(function (f) { return f.type === 'my-clash'; });
    assert.deepEqual(Array.from(mc, function (f) { return f.title; }), ['Your Mon 11 Jan: two schedules at once', 'Your Tue 12 Jan: two schedules at once', 'Your Sat 16 Jan: two schedules at once']);
    assert.deepEqual(Array.from(mc, function (f) { return f.detail; }), [
      'Shift 07:00\u201315:00 (rota-pasted-from-email.txt) overlaps BMN204 Marketing Analytics: Lecture 10:00\u201311:00 (module-timetable.csv).',
      'Shift 07:00\u201315:00 (rota-pasted-from-email.txt) overlaps LAW215 Company Law: Lecture 09:00\u201311:00 (module-timetable.csv).',
      'Shift 07:00\u201315:00 (rota-pasted-from-email.txt) overlaps v Saltdean Vikings (A) 14:00\u201316:00 (fixtures-2nd-xv-pasted.txt).']);
    assert.ok(mc.every(function (f) { return f.level === 'check' && f.calendar === 'Priya' && f.ids.length === 2 && f.cells.length === 2 && f.fixes.length === 0; }));
    assert.deepEqual(plain(mc[0].cells), [{ sourceId: 's1', r: 3, c: 1 }, { sourceId: 's2', r: 2, c: 0 }]);
    assert.ok(/^mine:[0-9a-z]{13}$/.test(mc[0].id));
  });

  it('finds nobody\u2019s clashes when nobody is named, and someone else\u2019s when they are', function () {
    assert.equal(buildSamples(SAMPLES3).findings.filter(function (f) { return f.type === 'my-clash'; }).length, 0);
    const ellie = buildSamples(SAMPLES3, { me: 'Ellie' }).findings.filter(function (f) { return f.type === 'my-clash'; });
    assert.deepEqual(Array.from(ellie, function (f) { return f.title; }), ['Your Tue 12 Jan: two schedules at once', 'Your Fri 15 Jan: two schedules at once', 'Your Sat 16 Jan: two schedules at once']);
  });

  it('does not count two entries from the same schedule, or all-day entries, as your clash', function () {
    const a = ev({ day: D(2027, 1, 4), start: 540, end: 1020, calendar: 'Priya', src: { sourceId: 'rota', r: 1, c: 1 } });
    const b = ev({ day: D(2027, 1, 4), start: 600, end: 660, calendar: 'Priya', title: 'Call', kind: 'event', src: { sourceId: 'rota', r: 2, c: 1 } });
    const c = ev({ day: D(2027, 1, 4), allDay: true, calendar: 'Football', title: 'Tournament', kind: 'event', src: { sourceId: 'fx', r: 1, c: 0 } });
    const f = check([a, b, c], [], { me: 'Priya', region: 'none' });
    assert.deepEqual(findingTypes(f), ['clash'], 'the ordinary clash within one calendar, but no my-clash');
  });
});
