// Working out what a table is (src/model/40-layout.js): which layout each
// sample gets and why, the roles given to list columns, what one rota cell
// says (codes, joined codes, days off, leave words, split shifts, notes after
// the times, codes missing from the key), the key itself in its single-cell
// and multi-cell forms (times in cells of their own, letters such as O that
// the key makes a shift), and dates in header rows, two of them being enough
// for a weekend rota.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY, plain, sessionWithSamples } = require('./helpers.js');

const L = M.layout;
const cell = function (t) { return { text: t || '', kind: t ? 'text' : 'blank' }; };
const grid = function (arr) { return arr.map(function (r) { return r.map(cell); }); };

// The table the session would read from a sample (readSource picks the best sheet).
function tableOf(name) {
  const st = sessionWithSamples([name]);
  const src = st.sources[0];
  M.session.readSource(src, st.settings);
  return src.tables[src.tableIndex || 0];
}
function analyse(name) { return L.analyseTable(tableOf(name), { ref: TODAY }); }
function roles(an) { return Array.from(an.pick.roles, function (r) { return r.header + '=' + r.role; }); }

describe('layout: choosing the layout for each sample', function () {
  it('reads the shop rota as people down the side, days across', function () {
    const an = analyse('rota-w-c-4-jan-2027.xlsx');
    assert.equal(an.layout, 'grid-people');
    assert.equal(an.pick.header, 3);
    assert.ok(an.pick.score > 0.9);
    assert.equal(an.order, 'dmy');
    assert.deepEqual([an.context.weekStart.y, an.context.weekStart.m, an.context.weekStart.d], [2027, 1, 4]);
    assert.deepEqual(Object.keys(an.codes).sort(), ['E', 'L', 'M']);
  });

  it('reads the rota pasted from an email as days down the side, people across', function () {
    const an = analyse('awkward/rota-pasted-from-email.txt');
    assert.equal(an.layout, 'grid-dates');
    assert.equal(an.pick.dateCol, 0);
    assert.equal(an.pick.header, 2);
    assert.deepEqual(plain(an.pick.nameCols), [1, 2, 3, 4, 5]);
    assert.deepEqual([an.context.weekStart.y, an.context.weekStart.m, an.context.weekStart.d], [2027, 1, 11]);
    assert.ok(an.candidates.some(function (c) { return c.layout === 'list'; }), 'a list was considered and lost');
  });

  it('reads the rota with weekday-only headings as a grid with its key', function () {
    const an = analyse('awkward/rota-no-dates.csv');
    assert.equal(an.layout, 'grid-people');
    assert.deepEqual(Object.keys(an.codes).sort(), ['E', 'L', 'M']);
    assert.equal(an.context.weekStart, undefined);
  });

  it('reads the term card as a list, with a role for every column', function () {
    const an = analyse('consulting-society-term-card.csv');
    assert.equal(an.layout, 'list');
    assert.equal(an.pick.header, 0);
    assert.equal(an.order, 'dmy');
    assert.equal(an.orderSure, true);
    assert.deepEqual(roles(an), ['Date=date', 'Day=day', 'Event=title', 'Start=start', 'End=end', 'Venue=location', 'Lead=who', 'Notes=notes', 'Ticket link=notes']);
  });

  it('reads the module timetable as a list of weekly classes under a title line', function () {
    const an = analyse('module-timetable.csv');
    assert.equal(an.layout, 'list');
    assert.equal(an.pick.header, 1);
    assert.deepEqual(roles(an), ['Module=title', 'Activity=subtitle', 'Day=day', 'Start=start', 'End=end', 'Weeks=weeks', 'Room=location', 'Staff=who']);
    assert.deepEqual([an.context.termStart.y, an.context.termStart.m, an.context.termStart.d], [2027, 1, 11]);
  });

  it('reads the timetable grid as times down the side, weekdays across', function () {
    const an = analyse('awkward/timetable-grid.ods');
    assert.equal(an.layout, 'timetable');
    assert.equal(an.pick.header, 1);
    assert.deepEqual(Array.from(an.pick.dayCols, function (d) { return d.c + ':' + d.w; }), ['1:0', '2:1', '3:2', '4:3', '5:4']);
    const grid = an.candidates.filter(function (c) { return c.layout === 'grid-people'; })[0];
    assert.ok(grid && grid.score < an.pick.score, 'the weekday row also looked like a rota header, but scored lower');
    assert.equal(an.context.termStart.d, 11);
  });

  it('reads the saved web page as a list of fixtures', function () {
    const an = analyse('awkward/fixtures-saved-web-page.html');
    assert.equal(an.layout, 'list');
    assert.deepEqual(roles(an), ['Date / Time=datetime', 'Competition=category', 'Opponents=opponent', 'H/A=homeaway', 'Venue=location']);
  });

  it('reads the Windows Excel term card as a list with a time-range column', function () {
    const an = analyse('awkward/term-card-windows-excel.csv');
    assert.equal(an.layout, 'list');
    assert.deepEqual(roles(an), ['Date=date', 'Event=title', 'Time=range', 'Where=location', 'Cost=notes']);
  });

  it('finds no layout in a price list', function () {
    const an = analyse('awkward/not-a-schedule.csv');
    assert.equal(an.layout, 'none');
    assert.equal(an.pick, null);
    assert.equal(an.candidates.length, 0);
  });

  it('treats the pasted fixtures as lines, though the columns look like a list', function () {
    const st = sessionWithSamples(['fixtures-2nd-xv-pasted.txt']);
    const r = M.session.readSource(st.sources[0], st.settings);
    assert.equal(st.sources[0].how, 'columns lined up with spaces');
    assert.equal(r.analysis.layout, 'list');
    assert.equal(r.layout, 'lines');
  });
});

describe('layout: one rota cell', function () {
  const codes = { E: { start: 420, end: 900, label: 'Early' }, L: { start: 840, end: 1320, label: 'Late' }, N: { start: 1320, end: 1860, label: 'Night' }, X2: { off: true } };
  function read(t) { return plain(L.readShiftCell(t, codes)); }
  function spans(t) { const r = L.readShiftCell(t, codes); return r.shifts ? Array.from(r.shifts, function (s) { return U.hm(s.start) + '-' + (s.end == null ? 'open' : U.hm(s.end % 1440)); }) : r.status; }

  it('reads codes from the key, in any case and with an asterisk', function () {
    assert.deepEqual(read('E'), { status: 'shift', shifts: [{ start: 420, end: 900, label: 'Early', code: 'E' }] });
    assert.deepEqual(read('e'), read('E'));
    assert.deepEqual(read('L*'), { status: 'shift', shifts: [{ start: 840, end: 1320, label: 'Late', code: 'L' }] });
    assert.deepEqual(spans('N'), ['22:00-07:00']);
  });

  it('reads joined codes as two shifts', function () {
    ['E/L', 'E + L', 'E, L', 'E&L'].forEach(function (t) { assert.deepEqual(spans(t), ['07:00-15:00', '14:00-22:00'], t); });
    assert.deepEqual(Array.from(L.readShiftCell('E/L', codes).shifts, function (s) { return s.code; }), ['E', 'L']);
  });

  it('reads the ways of saying a day off', function () {
    ['OFF', 'off', 'O', 'X', '-', '/', 'Rest', 'RD', 'R', 'Day off', 'N/A', 'NA', 'NW', 'not working', 'unavailable', 'X2'].forEach(function (t) {
      assert.equal(L.readShiftCell(t, codes).status, 'off', t);
    });
  });

  it('reads leave words as kinds of leave', function () {
    const want = { 'Holiday': 'Holiday', 'hol': 'Holiday', 'H': 'Holiday', 'AL': 'Holiday', 'A/L': 'Holiday', 'Annual leave': 'Holiday', 'vac': 'Holiday',
      'BH': 'Bank holiday', 'Bank hol': 'Bank holiday', 'Sick': 'Off sick', 'Off sick': 'Off sick', 'S/L': 'Off sick', 'TOIL': 'Day in lieu', 'Lieu': 'Day in lieu',
      'Training': 'Training', 'TRN': 'Training', 'course': 'Training' };
    Object.keys(want).forEach(function (t) { assert.deepEqual(read(t), { status: 'leave', leave: want[t] }, t); });
  });

  it('reads times, split shifts and open ends', function () {
    assert.deepEqual(spans('7-3'), ['07:00-15:00']);
    assert.deepEqual(spans('7am-3pm'), ['07:00-15:00']);
    assert.deepEqual(spans('22:00-06:00'), ['22:00-06:00']);
    assert.deepEqual(spans('7-11, 4-8'), ['07:00-11:00', '16:00-20:00']);
    assert.deepEqual(spans('7-11 & 5-10'), ['07:00-11:00', '17:00-22:00']);
    assert.deepEqual(spans('10-4 / 5-9'), ['10:00-16:00', '17:00-21:00']);
    assert.deepEqual(spans('6pm-late'), ['18:00-open']);
    assert.equal(L.readShiftCell('6pm-late', codes).shifts[0].openEnd, true);
    assert.deepEqual(plain(L.readShiftCell('2-10', codes).shifts[0].notes), ['read 02:00 as 14:00', 'finish read as 22:00']);
  });

  it('keeps a note written after the times', function () {
    assert.equal(L.readShiftCell('9-5 Dover', codes).note, 'Dover');
    assert.equal(L.readShiftCell('9-5, Dover', codes).note, 'Dover');
    assert.equal(L.readShiftCell('10-6 (till)', codes).note, 'till');
    assert.equal(L.readShiftCell('2-10 closing', codes).note, 'closing');
    assert.deepEqual(spans('9-5 Dover'), ['09:00-17:00']);
  });

  it('reports codes missing from the key, and text it cannot read', function () {
    assert.deepEqual(read('ST'), { status: 'unread', reason: 'code "ST" is not in the key', code: 'ST' });
    assert.equal(read('Q1').code, 'Q1');
    assert.equal(read('meeting').status, 'unread');
    assert.equal(read('meeting').code, null);
    assert.equal(read('TBC').status, 'unread');
    assert.match(read('TBC').reason, /no time/);
    assert.equal(read('?').status, 'unread');
  });

  it('treats an empty cell as blank and works without a key', function () {
    assert.equal(read('').status, 'blank');
    assert.equal(read('   ').status, 'blank');
    assert.deepEqual(plain(L.readShiftCell('9-5', null).shifts[0].start), 540);
    assert.equal(L.readShiftCell('E', null).status, 'unread');
  });

  it('puts the second part of a split shift after the first', function () {
    assert.deepEqual(spans('9-5 and 6-8'), ['09:00-17:00', '18:00-20:00']);
    assert.deepEqual(spans('10-2, 6-10'), ['10:00-14:00', '18:00-22:00']);
    assert.deepEqual(spans('6-10, 6-10'), ['06:00-10:00', '18:00-22:00']);
    assert.deepEqual(spans('7-3, 3-11'), ['07:00-15:00', '15:00-23:00'], 'a double shift runs on');
    assert.deepEqual(spans('9-1 & 2-6'), ['09:00-13:00', '14:00-18:00']);
  });

  it('leaves split shifts alone when the times are written in full', function () {
    assert.deepEqual(spans('9am-1pm, 5pm-9pm'), ['09:00-13:00', '17:00-21:00']);
    assert.deepEqual(spans('07:00-11:00, 16:00-20:00'), ['07:00-11:00', '16:00-20:00']);
  });

  it('reads a cell written with an en dash', function () {
    assert.deepEqual(spans('9\u20135'), ['09:00-17:00']);
    assert.deepEqual(spans('7\u201311, 4\u20138'), ['07:00-11:00', '16:00-20:00']);
  });
});

describe('layout: the key to the codes', function () {
  it('reads one-cell keys in the usual forms, labels without their notes', function () {
    const codes = plain(L.findCodes(grid([['E = Early, 07:00-15:00'], ['M: Middle 10am-6pm'], ['L - Late shift 2-10'], ['Night (N) 22:00-06:00'],
      ['S = Sleep-in 9pm to 9am (paid flat rate)'], ['L2 = Late, 14:00-22:00 (we close at 21:30 on Fri and Sat)'], ['AB = 08:00-16:00']])));
    assert.deepEqual(Object.keys(codes), ['E', 'M', 'L', 'N', 'S', 'L2', 'AB']);
    assert.deepEqual([codes.E.start, codes.E.end, codes.E.label], [420, 900, 'Early']);
    assert.deepEqual([codes.M.start, codes.M.end, codes.M.label], [600, 1080, 'Middle']);
    assert.deepEqual([codes.L.start, codes.L.end, codes.L.label], [840, 1320, 'Late']);
    assert.deepEqual([codes.N.start, codes.N.end, codes.N.label], [1320, 1800, 'Night']);
    assert.deepEqual([codes.S.start, codes.S.end], [1260, 1980]);
    assert.equal(codes.L2.label, 'Late', 'the note in brackets is not part of the label');
    assert.equal(codes.AB.label, '');
    assert.deepEqual(codes.E.where, { r: 0, c: 0 });
  });

  it('reads keys spread over two or three cells', function () {
    const codes = plain(L.findCodes(grid([['Key', '', ''], ['E', 'Early', '07:00-15:00'], ['L', '14:00-22:00', ''], ['Priya', 'E', 'L', 'E', 'E', 'L', 'L']])));
    assert.deepEqual([codes.E.start, codes.E.end, codes.E.label], [420, 900, 'Early']);
    assert.deepEqual([codes.L.start, codes.L.end, codes.L.label], [840, 1320, '']);
    assert.equal(Object.keys(codes).length, 2, 'a full rota row is not mistaken for a key');
  });

  it('reads keys written as lines of text', function () {
    const codes = plain(L.findCodes(null, ['E = 07:00-15:00', 'L: 2pm-10pm', 'not a code', 'Sat 9 Jan v Hawks']));
    assert.deepEqual(Object.keys(codes), ['E', 'L']);
    assert.deepEqual([codes.L.start, codes.L.end], [840, 1320]);
    assert.deepEqual(codes.E.where, { line: 0 });
  });

  it('never makes a code of OFF itself or of a line without times', function () {
    const codes = plain(L.findCodes(grid([['H = holiday   OFF = day off'], ['OFF = 9-5'], ['Q = ask the manager'], ['TOOLONG = 9-5'], ['N = 9pm-late']])));
    assert.deepEqual(Object.keys(codes), []);
  });

  it('lets the key give times to a letter that would otherwise mean a day off', function () {
    const codes = plain(L.findCodes(grid([['O = Open 06:30-14:30'], ['C = Close 14:00-22:00'], ['X = 9-5'], ['R: Rest 10-2'], ['OFF = 9-5']])));
    assert.deepEqual(Object.keys(codes), ['O', 'C', 'X', 'R'], 'only the word OFF is refused');
    assert.deepEqual([codes.O.start, codes.O.end, codes.O.label], [390, 870, 'Open']);
    assert.deepEqual([codes.X.start, codes.X.end, codes.X.label], [540, 1020, '']);
    assert.deepEqual([codes.R.start, codes.R.end, codes.R.label], [600, 840, 'Rest']);
  });

  it('reads O as the key says, and as a day off when there is no key', function () {
    const codes = L.findCodes(grid([['O = Open 06:30-14:30']]));
    const o = L.readShiftCell('O', codes);
    assert.equal(o.status, 'shift');
    assert.deepEqual([o.shifts[0].start, o.shifts[0].end, o.shifts[0].code, o.shifts[0].label], [390, 870, 'O', 'Open']);
    assert.equal(L.readShiftCell('O', {}).status, 'off');
    assert.equal(L.readShiftCell('OFF', codes).status, 'off');
    assert.equal(L.readShiftCell('o', codes).status, 'shift', 'in any case');
  });

  it('reads keys whose times sit in cells of their own', function () {
    const codes = plain(L.findCodes(grid([['E', '06:30', '14:30'], ['L', 'Late', '14:00', '22:30'], ['Priya', 'E', 'L', 'E', 'E'], ['Tom', 'Early', '9-5', 'OFF', '10-4']])));
    assert.deepEqual(codes, { E: { start: 390, end: 870, label: '', where: { r: 0, c: 0 } }, L: { start: 840, end: 1350, label: 'Late', where: { r: 1, c: 0 } } });
  });

  it('reads a key from time cells as a spreadsheet stores them', function () {
    const t = function (min) { return { text: U.hm(min), kind: 'time', min: min }; };
    const codes = plain(L.findCodes([[cell('M'), cell('Middle'), t(600), t(1080)], [cell('N'), t(1320), t(360)]]));
    assert.deepEqual([codes.M.start, codes.M.end, codes.M.label], [600, 1080, 'Middle']);
    assert.deepEqual([codes.N.start, codes.N.end], [1320, 1800], 'a night shift runs past midnight');
  });

  it('keeps the first definition of a code', function () {
    const codes = plain(L.findCodes(grid([['E = 07:00-15:00'], ['E = 06:00-14:00']])));
    assert.equal(codes.E.start, 420);
  });

  it('reads the three codes of the sample rota', function () {
    const codes = plain(L.findCodes(tableOf('rota-w-c-4-jan-2027.xlsx').rows));
    assert.deepEqual(codes, { E: { start: 420, end: 900, label: 'Early', where: { r: 15, c: 0 } }, M: { start: 600, end: 1080, label: 'Middle', where: { r: 16, c: 0 } },
      L: { start: 840, end: 1320, label: 'Late', where: { r: 17, c: 0 } } });
  });
});

describe('layout: headings and cells', function () {
  it('gives list headings their roles', function () {
    const want = { 'Date': 'date', 'Date:': 'date', 'Event date': 'date', 'Day': 'day', 'Start time': 'start', 'Kick off': 'start', 'KO': 'start', 'Finish': 'end',
      'Venue': 'location', 'Room': 'location', 'Location (if known)': 'location', 'Opponents': 'opponent', 'v': 'opponent', 'H/A': 'homeaway', 'Who': 'who', 'Lead': 'who',
      'Team': 'category', 'Module code': 'category', 'Notes': 'notes', 'Weeks': 'weeks', 'Duration': 'duration', 'Status': 'status', 'Date/Time': 'datetime',
      'Date and time': 'datetime', 'Time': 'range', 'Times': 'range', 'Event': 'title', 'Module': 'title', 'Session date': 'date', 'Finish time': 'end', 'Random': null, '': null };
    Object.keys(want).forEach(function (h) { assert.equal(L.roleForHeading(h), want[h], h); });
    assert.ok(L.ROLE_WORDS.indexOf('opponent') >= 0);
  });

  it('says what a cell looks like', function () {
    const cases = [[cell('Quiz'), 'text'], [cell(''), 'blank'], [{ text: '2027-01-04', kind: 'date', day: 1 }, 'date'], [{ text: '09:00', kind: 'time', min: 540 }, 'time'],
      [{ text: '46391', kind: 'number', num: 46391 }, 'date'], [{ text: '0.5', kind: 'number', num: 0.5 }, 'time'], [{ text: '12', kind: 'number', num: 12 }, 'number'],
      [cell('TBC'), 'tbc'], [cell('H'), 'homeaway'], [cell('Away'), 'homeaway'], [cell('9-5'), 'range'], [cell('9am-5pm'), 'range'], [cell('Mon'), 'weekday'],
      [cell('4 Jan 19:30'), 'datetime'], [cell('4 Jan 7-9pm'), 'datetime'], [cell('4 Jan'), 'date'], [cell('19:30'), 'time'], [cell('7pm'), 'time'], [cell('7'), 'number'],
      [cell('wk 3'), 'weeks'], [cell('90 mins'), 'duration'], [cell('Room 2B'), 'text']];
    cases.forEach(function (c) { assert.equal(L.cellLooks(c[0], 'dmy'), c[1], c[0].text); });
  });

  it('takes a list of week ranges for weeks, not a date with a time', function () {
    assert.equal(L.cellLooks(cell('1-5, 7-11'), 'dmy'), 'weeks');
    assert.equal(L.cellLooks(cell('3-5; 8-10'), 'dmy'), 'weeks');
    assert.equal(L.cellLooks(cell('9-5'), 'dmy'), 'range');
  });

  it('takes a time range written with an en dash for a range, not a date', function () {
    assert.equal(L.cellLooks(cell('9\u20135'), 'dmy'), 'range');
    assert.equal(L.cellLooks(cell('10\u20134'), 'dmy'), 'range');
  });

  it('reads header cells as dates, but not shift times', function () {
    assert.deepEqual(plain(L.headerDate({ text: '2027-01-04', kind: 'date', day: 5 }, 'dmy')), { day: 5, wd: null, full: true });
    assert.deepEqual(plain(L.headerDate({ text: '46391', kind: 'number', num: 46391 }, 'dmy')), { day: D(2027, 1, 4), wd: null, full: true, serial: true });
    assert.equal(L.headerDate(cell('9-5'), 'dmy'), null, '9-5 is a shift, not 9 May');
    assert.equal(L.headerDate(cell('4-9'), 'dmy'), null);
    assert.equal(L.headerDate(cell('9\u20135'), 'dmy'), null, 'nor with an en dash');
    assert.deepEqual(plain(L.headerDate(cell('Mon'), 'dmy')), { wd: 0, dom: null, partial: true });
    assert.deepEqual(plain(L.headerDate(cell('Mon 4'), 'dmy')), { wd: 0, dom: 4, partial: true });
    assert.deepEqual(plain(L.headerDate(cell('Mon 4 Jan'), 'dmy')), { m: 1, d: 4, wd: 0, partial: true });
    assert.deepEqual(plain(L.headerDate(cell('4 Jan 2027'), 'dmy')), { day: D(2027, 1, 4), wd: null, full: true, y: 2027 });
    assert.deepEqual(plain(L.headerDate(cell('Fri 1 Jan (bank hol)'), 'dmy')), { m: 1, d: 1, wd: 4, partial: true });
    assert.equal(L.headerDate(cell('4 Jan Priya'), 'dmy'), null);
    assert.equal(L.headerDate(cell('Priya'), 'dmy'), null);
    assert.equal(L.headerDate(cell('x'.repeat(41)), 'dmy'), null);
    assert.equal(L.headerDate(null, 'dmy'), null);
  });

  it('settles weekday-only headings into the right week', function () {
    const s = L.settleHeaderDates([{ c: 1, h: { wd: 0 } }, { c: 2, h: { wd: 1 } }, { c: 3, h: { wd: 6 } }], { weekStartDay: D(2027, 1, 11), ref: TODAY });
    assert.deepEqual(Array.from(s.cols, function (x) { return U.isoDate(x.day); }), ['2027-01-11', '2027-01-12', '2027-01-17']);
    assert.equal(s.needWeek, false);
  });

  it('asks for the week when there is none, and uses the fallback meanwhile', function () {
    const s = L.settleHeaderDates([{ c: 1, h: { wd: 0 } }, { c: 2, h: { wd: 1 } }], { weekStartDay: null, ref: TODAY, fallbackWeek: D(2026, 12, 28) });
    assert.equal(s.needWeek, true);
    assert.deepEqual(Array.from(s.cols, function (x) { return U.isoDate(x.day); }), ['2026-12-28', '2026-12-29']);
  });

  it('matches "Mon 11" to the nearest Monday the 11th and flags a weekday that disagrees', function () {
    const s = L.settleHeaderDates([{ c: 1, h: { wd: 0, dom: 11 } }, { c: 2, h: { m: 1, d: 12, wd: 3, partial: true } }, { c: 3, h: { day: D(2027, 1, 13), wd: 2, full: true } }],
      { weekStartDay: D(2027, 1, 4), ref: TODAY });
    assert.deepEqual(Array.from(s.cols, function (x) { return U.isoDate(x.day); }), ['2027-01-11', '2027-01-12', '2027-01-13']);
    assert.deepEqual(Array.from(s.cols, function (x) { return x.wdMismatch; }), [null, 3, null]);
  });

  it('takes three dates as a header, and two only when nothing but a name heading is with them', function () {
    const row = function (arr) { return arr.map(cell); };
    const two = [{ c: 1 }, { c: 2 }];
    assert.equal(L.enoughDates(row(['Name', 'Sat 9 Jan', 'Sun 10 Jan']), two), true);
    assert.equal(L.enoughDates(row(['', 'Sat 9 Jan', 'Sun 10 Jan']), two), true);
    assert.equal(L.enoughDates(row(['Name', 'Sat 9 Jan', 'Sun 10 Jan', 'Notes']), two), false);
    assert.equal(L.enoughDates(row(['Name', 'Sat 9 Jan', 'Sun 10 Jan', '', '']), two), true, 'empty cells do not count');
    assert.equal(L.enoughDates(row(['Name', 'Sat 9 Jan']), [{ c: 1 }]), false);
    assert.equal(L.enoughDates(row(['Name', 'Fri 8 Jan', 'Sat 9 Jan', 'Sun 10 Jan', 'Notes', 'Total']), [{ c: 1 }, { c: 2 }, { c: 3 }]), true);
    assert.equal(L.enoughDates([], []), false);
  });

  it('reads a two-day rota either way round, but not two dates in a busier row', function () {
    const t = function (rows) { return { rows: rows.map(function (r) { return r.map(cell); }) }; };
    assert.equal(L.analyseTable(t([['Name', 'Sat 9 Jan', 'Sun 10 Jan'], ['Annabel', '9-5', 'OFF'], ['Benedict', 'OFF', '10-4'], ['Caroline', '12-8', '12-8']]), { ref: TODAY }).layout, 'grid-people');
    assert.equal(L.analyseTable(t([['Day', 'Annabel', 'Benedict'], ['Sat 9 Jan', '9-5', 'off'], ['Sun 10 Jan', 'off', '10-4']]), { ref: TODAY }).layout, 'grid-dates');
    assert.notEqual(L.analyseTable(t([['Name', 'Sat 9 Jan', 'Sun 10 Jan', 'Notes'], ['Annabel', '9-5', 'OFF', 'keys'], ['Benedict', 'OFF', '10-4', ''], ['Caroline', '12-8', '12-8', '']]), { ref: TODAY }).layout, 'grid-people');
  });

  it('turns a table on its side', function () {
    const t = L.transpose([[cell('a'), cell('b')], [cell('c')]]);
    assert.deepEqual(Array.from(t, function (r) { return Array.from(r, function (c) { return c.text; }); }), [['a', 'c'], ['b', '']]);
    assert.equal(t[1][1].kind, 'blank');
  });
});
