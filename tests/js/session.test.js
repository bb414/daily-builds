// A working session (src/model/90-session.js): several files built at once,
// the fixes offered by the checks (move, keep, drop, drop all, finish time,
// count a code as a day off), giving ST its times, choosing the week for a
// rota with no dates, entries added, changed and put back by hand, saving and
// reopening a project with identical events, and the files people actually
// drop in: a zip of schedules, an old .xls, a PDF, Word documents, an empty
// file, UTF-16 text and a web page.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY, plain, sample, sessionWithSamples, buildSamples, buildText, byCalendar, countBy, finding, findingTypes, lines } = require('./helpers.js');

const S = M.session, Z = M.zip;
const ALL = ['rota-w-c-4-jan-2027.xlsx', 'fixtures-2nd-xv-pasted.txt', 'consulting-society-term-card.csv', 'module-timetable.csv', 'outlook-calendar-export.ics'];
function sig(evs) { return JSON.stringify(Array.from(evs, function (e) { return [e.key, e.calendar, e.day, e.start, e.end, e.endDay, e.title, e.location, e.notes, e.status, e.allDay]; })); }

describe('session: settings', function () {
  it('starts with today, London time, 11 hours\u2019 rest and English bank holidays', function () {
    const st = S.newState(TODAY);
    assert.deepEqual(plain(st.settings), { tz: 'Europe/London', ref: TODAY, restHours: 11, region: 'england-wales', includeLeave: true, alarm: 60, titlePrefix: '', join: false,
      series: '', startAtMeet: false, me: '', defaultMinutes: { fixture: 120, event: 120, class: 60 }, openEndMinutes: 240 });
    assert.deepEqual(plain(st.added), []);
    assert.deepEqual(plain(st.sources), []);
    assert.equal(st.nextId, 1);
    assert.equal(S.defaultSettings().ref, D(2027, 1, 1));
  });

  it('names calendars after the file, without the clutter', function () {
    const want = { 'rota-w-c-4-jan-2027.xlsx': 'Rota w c 4 jan 2027', 'rota-w-c-4-jan-2027-draft.xlsx': 'Rota w c 4 jan 2027', 'consulting-society-term-card (1).csv': 'Consulting society term card',
      'Module_Timetable_FINAL_v3.csv': 'Module Timetable', 'outlook-calendar-export.ics': 'Outlook calendar', 'old-phone-export.vcs': 'Old phone', 'from email - rota.txt': 'Rota',
      'rota_new_latest.xlsx': 'Rota', '___.csv': 'Calendar' };
    Object.keys(want).forEach(function (n) { assert.equal(S.calendarNameFor({ name: n }), want[n], n); });
  });

  it('drops "Copy of" from a copied file\u2019s name', function () {
    assert.equal(S.calendarNameFor({ name: 'Copy of rota (2).xlsx' }), 'Rota');
    assert.equal(S.calendarNameFor({ name: 'copy of Term Card.csv' }), 'Term Card');
  });

  it('drops "Copy of" from a copy of a copy', function () {
    assert.equal(S.calendarNameFor({ name: 'Copy of Copy of rota.xlsx' }), 'Rota');
  });
});

describe('session: several files at once', function () {
  const r = buildSamples(ALL);

  it('reads all five samples into one set of events', function () {
    assert.equal(r.events.length, 44 + 12 + 17 + 52 + 26);
    assert.deepEqual(Array.from(r.state.sources, function (s) { return s.id + ':' + s.kind; }), ['s1:sheet', 's2:sheet', 's3:sheet', 's4:sheet', 's5:ics'], 'the fixture list reads as lined-up columns, then as lines');
    assert.deepEqual(Object.keys(r.built.per), ['s1', 's2', 's3', 's4', 's5']);
    assert.deepEqual(Array.from(Object.keys(r.built.per), function (k) { return r.built.per[k].layout; }), ['grid-people', 'lines', 'list', 'list', 'calendar']);
  });

  it('summarises each calendar, with shifts and hours for the rota', function () {
    const cals = Array.from(r.built.calendars, function (c) { return c.name + ' ' + c.count + ' ' + c.shifts + ' ' + c.minutes / 60; });
    assert.deepEqual(cals, ['Priya Shah 5 5 40', 'Tom Okafor 6 6 46', 'Mei Lin Tan 5 5 40', 'Callum Reid 6 6 40', 'Aisha Begum 5 0 0', 'Jakub Novak 6 6 46', 'Ellie Hart 4 4 32',
      'Sam Wright 3 3 19', 'Ruth Adeyemi 4 4 32', 'Fenwick Vale RFC 2nd XV 12 0 0', 'Consulting society term card 17 0 0', 'Module timetable 52 0 0', 'Work calendar 25 0 0']);
    const work = r.built.calendars.filter(function (c) { return c.name === 'Work calendar'; })[0];
    assert.deepEqual(plain(work.kinds), { imported: 25 }, 'the cancelled visit is not counted');
    assert.equal(work.first, D(2027, 1, 4));
  });

  it('collects every file\u2019s findings, each tied to its source', function () {
    assert.deepEqual(findingTypes(r.findings), ['unknown-code', 'weekday', 'weekday', 'tbc', 'short-rest', 'clock-change', 'year-guessed', 'guessed-end', 'bank-holiday', 'cancelled']);
    assert.equal(finding(r.findings, 'unknown-code').sourceId, 's1');
    assert.deepEqual(Array.from(r.findings.filter(function (f) { return f.type === 'weekday'; }), function (f) { return f.sourceId; }), ['s2', 's3']);
    assert.equal(finding(r.findings, 'tbc').ids.length, 2, 'the cup tie and the alumni panel');
  });

  it('leaves out an excluded file and a file kept as the previous version', function () {
    const st = sessionWithSamples(ALL);
    st.sources[1].excluded = true;
    st.sources[2].role = 'previous';
    const b = S.build(st);
    assert.equal(b.events.length, 44 + 52 + 26);
    assert.equal(b.per.s2, undefined);
  });

  it('renames calendars when asked', function () {
    const st = sessionWithSamples(['rota-w-c-4-jan-2027.xlsx']);
    st.settings.renames = { 'Priya Shah': 'Priya S.' };
    const b = S.build(st);
    assert.equal(byCalendar(b.events, 'Priya S.').length, 5);
    assert.equal(byCalendar(b.events, 'Priya Shah').length, 0);
  });

  it('reports a file that breaks the reader rather than stopping', function () {
    const st = S.newState(TODAY);
    st.sources.push({ id: 's1', name: 'odd.csv', kind: 'sheet', opts: {}, tables: [{ name: 'odd', rows: [null, null] }] });
    const b = S.build(st);
    assert.equal(b.events.length, 0);
    assert.equal(b.findings[0].type, 'unread');
    assert.equal(b.findings[0].title, 'Could not read \u201codd.csv\u201d');
  });
});

describe('session: fixes', function () {
  it('moves an event to the day its weekday says', function () {
    const st = sessionWithSamples(['fixtures-2nd-xv-pasted.txt']);
    let b = S.build(st);
    const f = finding(b.findings, 'weekday');
    S.applyFix(st, b, f, f.fixes[0].id);
    assert.deepEqual(plain(st.overrides), { 's1#Fenwick Vale RFC 2nd XV|v|hollingbury hawks ii|A': { day: D(2027, 2, 13) } });
    b = S.build(st);
    const moved = b.events.filter(function (e) { return e.fixed; });
    assert.deepEqual(lines(moved), ['Fenwick Vale RFC 2nd XV|2027-02-13|14:30-16:30|v Hollingbury Hawks II (A)']);
    assert.equal(b.events.filter(function (e) { return e.day === D(2027, 2, 14); }).length, 0);
  });

  it('stops reporting the weekday once the event has been moved', function () {
    const st = sessionWithSamples(['fixtures-2nd-xv-pasted.txt']);
    let b = S.build(st);
    const f = finding(b.findings, 'weekday');
    S.applyFix(st, b, f, f.fixes[0].id);
    b = S.build(st);
    assert.equal(finding(b.findings, 'weekday'), undefined);
  });

  it('keeps an event where it is and stops asking', function () {
    const st = sessionWithSamples(['consulting-society-term-card.csv']);
    let b = S.build(st);
    const f = finding(b.findings, 'weekday');
    S.applyFix(st, b, f, 'keep');
    assert.equal(st.dismissed[f.id], true);
    b = S.build(st);
    assert.equal(finding(b.findings, 'weekday'), undefined);
    assert.equal(b.events.filter(function (e) { return e.title === 'Committee elections'; })[0].day, D(2027, 3, 3));
  });

  it('keeps the shifts under a rota heading whose weekday is wrong on its date', function () {
    const st = S.newState(TODAY);
    S.sourcesFromText(st, 'typo.csv', 'Name,Mon 4 Jan,Tue 5 Jan,Thu 6 Jan,Thu 7 Jan\nAnnabel,9-5,9-5,9-5,9-5\nBenedict,9-5,OFF,9-5,9-5\n').forEach(function (s) { st.sources.push(s); });
    let b = S.build(st);
    const f = finding(b.findings, 'weekday');
    assert.deepEqual(plain(f.fixes), [{ id: 'keep', label: 'It is Wed 6 Jan' }], 'no offer to move Thursday onto the 7th');
    assert.deepEqual(Array.from(b.events, function (e) { return U.isoDate(e.day); }), ['2027-01-04', '2027-01-05', '2027-01-06', '2027-01-07', '2027-01-04', '2027-01-06', '2027-01-07']);
    S.applyFix(st, b, f, 'keep');
    b = S.build(st);
    assert.equal(finding(b.findings, 'weekday'), undefined);
    assert.equal(b.events.filter(function (e) { return e.day === D(2027, 1, 6); }).length, 2);
  });

  it('drops one of a pair of duplicates, and leaves a clash on its own', function () {
    // names of five letters or more: see extract.test.js for short names in narrow rotas
    const st = S.newState(TODAY);
    S.sourcesFromText(st, 'a.csv', 'Name,04/01/2027,05/01/2027,06/01/2027\nAnnabel,9-5,9-5,OFF\nBenedict,9-5,OFF,9-5\nCaroline,OFF,9-5,9-5\n').forEach(function (s) { st.sources.push(s); });
    S.sourcesFromText(st, 'b.csv', 'Name,04/01/2027,05/01/2027,06/01/2027\nAnnabel,12-8,9-5,OFF\n').forEach(function (s) { st.sources.push(s); });
    let b = S.build(st);
    assert.deepEqual(findingTypes(b.findings), ['clash', 'duplicate']);
    const dup = finding(b.findings, 'duplicate');
    S.applyFix(st, b, dup, dup.fixes[0].id);
    b = S.build(st);
    assert.deepEqual(findingTypes(b.findings), ['clash', 'left-out']);
    assert.equal(byCalendar(b.events, 'Annabel').length, 3);
    const clash = finding(b.findings, 'clash');
    S.applyFix(st, b, clash, clash.fixes[0].id);
    b = S.build(st);
    assert.deepEqual(findingTypes(b.findings), ['left-out'], 'only the note that two entries were left out');
    assert.equal(finding(b.findings, 'left-out').title, '2 entries left out by you');
    assert.deepEqual(lines(byCalendar(b.events, 'Annabel')), ['Annabel|2027-01-04|09:00-17:00|Shift', 'Annabel|2027-01-05|09:00-17:00|Shift']);
    S.applyFix(st, b, finding(b.findings, 'left-out'), 'restore-dropped');
    b = S.build(st);
    assert.deepEqual(findingTypes(b.findings), ['clash', 'duplicate'], 'both are back');
  });

  it('leaves out every time-TBC placeholder at once', function () {
    const st = sessionWithSamples(['fixtures-2nd-xv-pasted.txt', 'consulting-society-term-card.csv']);
    let b = S.build(st);
    S.applyFix(st, b, finding(b.findings, 'tbc'), 'drop-all');
    b = S.build(st);
    assert.equal(b.events.length, 12 + 17 - 2);
    assert.equal(finding(b.findings, 'tbc'), undefined);
  });

  it('sets the finish of an open-ended shift, past midnight if need be', function () {
    const st = S.newState(TODAY);
    S.sourcesFromText(st, 'rota.csv', 'Name,04/01/2027,05/01/2027,06/01/2027\nNia,6pm-late,9-5,OFF\nOla,OFF,9-5,9-5\nPip,9-5,9-5,9-5\n').forEach(function (s) { st.sources.push(s); });
    let b = S.build(st);
    const f = finding(b.findings, 'open-end');
    assert.deepEqual(Array.from(f.fixes, function (x) { return x.id; }), ['end:1260', 'end:0']);
    S.applyFix(st, b, f, 'end:0');
    b = S.build(st);
    assert.deepEqual(lines(byCalendar(b.events, 'Nia')).slice(0, 1), ['Nia|2027-01-04|18:00-00:00+1|Shift']);
    assert.equal(finding(b.findings, 'open-end'), undefined);
  });

  it('counts the unknown code as a day off', function () {
    const st = sessionWithSamples(['rota-w-c-4-jan-2027.xlsx']);
    let b = S.build(st);
    S.applyFix(st, b, finding(b.findings, 'unknown-code'), 'code-off');
    assert.deepEqual(plain(st.sources[0].opts.codes), { ST: { off: true } });
    b = S.build(st);
    assert.equal(finding(b.findings, 'unknown-code'), undefined);
    assert.equal(b.events.length, 44);
    assert.equal(b.per.s1.cells['10,4'].role, 'off');
  });

  it('gives ST times, so it becomes a shift for Ellie and Ruth', function () {
    const st = sessionWithSamples(['rota-w-c-4-jan-2027.xlsx']);
    S.setCode(st, 's1', 'st', { start: 360, end: 840, label: 'Stocktake' });
    const b = S.build(st);
    assert.equal(b.events.length, 46);
    assert.deepEqual(lines(b.events.filter(function (e) { return e.code === 'ST'; })), ['Ellie Hart|2027-01-07|06:00-14:00|Stocktake shift', 'Ruth Adeyemi|2027-01-07|06:00-14:00|Stocktake shift']);
    assert.equal(finding(b.findings, 'unknown-code'), undefined);
    S.setCode(st, 'nope', 'X', { off: true });
    assert.equal(S.sourceById(st, 'nope'), undefined);
  });

  it('ignores a fix it does not know', function () {
    const st = sessionWithSamples(['rota-w-c-4-jan-2027.xlsx']);
    const b = S.build(st);
    S.applyFix(st, b, finding(b.findings, 'short-rest'), 'nonsense');
    assert.deepEqual(plain(st.overrides), {});
    assert.deepEqual(plain(st.dismissed), {});
  });
});

describe('session: options for one file', function () {
  it('moves a rota with no dates to the week chosen, and stops asking', function () {
    const st = sessionWithSamples(['awkward/rota-no-dates.csv']);
    let b = S.build(st);
    assert.equal(Math.min.apply(null, Array.from(b.events, function (e) { return e.day; })), D(2026, 12, 28));
    assert.ok(finding(b.findings, 'need-week'));
    S.setSourceOpt(st, 's1', 'weekStart', D(2027, 1, 11));
    b = S.build(st);
    assert.equal(Math.min.apply(null, Array.from(b.events, function (e) { return e.day; })), D(2027, 1, 11));
    assert.equal(finding(b.findings, 'need-week'), undefined);
    assert.equal(finding(b.findings, 'bank-holiday'), undefined, 'no bank holidays that week');
    S.setSourceOpt(st, 's1', 'weekStart', null);
    assert.deepEqual(plain(st.sources[0].opts), {});
    S.setSourceOpt(st, 's1', 'calendarName', 'x');
    S.setSourceOpt(st, 's1', 'calendarName', '');
    assert.deepEqual(plain(st.sources[0].opts), {});
  });

  it('names a list\u2019s calendar as told', function () {
    const st = sessionWithSamples(['consulting-society-term-card.csv']);
    S.setSourceOpt(st, 's1', 'calendarName', 'Consulting Society');
    const b = S.build(st);
    assert.deepEqual(Object.keys(countBy(b.events, 'calendar')), ['Consulting Society']);
    assert.ok(b.events.every(function (e) { return e.key.indexOf('Consulting Society|') === 0; }), 'a name the user chose is part of the key');
    const plainRun = S.build(sessionWithSamples(['consulting-society-term-card.csv']));
    assert.ok(plainRun.events.every(function (e) { return e.key.indexOf('Consulting society term card|') === 0; }), 'and so is a name taken from the file name');
  });

  it('reads numeric dates month first when told', function () {
    const r = buildText('us.csv', 'Date,Event,Time\n01/04/2027,Quiz,19:30\n01/11/2027,Ceilidh,20:00\n01/18/2027,Social,19:00\n', {}, { order: 'mdy' });
    assert.deepEqual(Array.from(r.events, function (e) { return U.isoDate(e.day); }), ['2027-01-04', '2027-01-11', '2027-01-18']);
  });
});

describe('session: changes made by hand', function () {
  function fresh() { return sessionWithSamples(['rota-w-c-4-jan-2027.xlsx', 'fixtures-2nd-xv-pasted.txt']); }
  const find = function (b, cal, day) { return b.events.filter(function (e) { return e.calendar === cal && e.day === day; })[0]; };

  it('adds entries by hand, timed, all day or overnight, each with its own ID', function () {
    const st = fresh();
    assert.equal(S.addEvent(st, { calendar: 'Priya Shah', title: 'Stocktake', day: D(2027, 1, 10), start: 1020, end: 1260, location: 'Back room', notes: 'Bring a torch' }), 'added:1');
    assert.equal(S.addEvent(st, { calendar: 'Priya Shah', title: 'Team meal', day: D(2027, 1, 11), allDay: true }), 'added:2');
    assert.equal(S.addEvent(st, { calendar: 'Tom Okafor', title: 'Night count', day: D(2027, 1, 11), start: 1320, end: 120, kind: 'shift' }), 'added:3');
    const b = S.build(st);
    const added = b.events.filter(function (e) { return e.byHand; });
    assert.deepEqual(lines(added), ['Priya Shah|2027-01-10|17:00-21:00|Stocktake', 'Priya Shah|2027-01-11|all day|Team meal', 'Tom Okafor|2027-01-11|22:00-02:00+1|Night count']);
    assert.deepEqual(Array.from(added, function (e) { return e.id + ' ' + e.key + ' ' + e.kind; }), ['added:1 added|1 event', 'added:2 added|2 event', 'added:3 added|3 shift']);
    assert.equal(added[0].location, 'Back room');
    assert.equal(added[0].notes, 'Bring a torch');
    assert.deepEqual(plain(added[0].src), { sourceId: 'added', text: 'added by hand' });
    assert.equal(b.events.length, 44 + 12 + 3);
    assert.equal(byCalendar(b.events, 'Priya Shah').length, 7);
  });

  it('checks entries added by hand like any other', function () {
    const st = fresh();
    S.addEvent(st, { calendar: 'Priya Shah', title: 'Dentist', day: D(2027, 1, 4), start: 600, end: 660 });
    const clash = finding(S.build(st).findings, 'clash');
    assert.equal(clash.detail, 'Mon 4 Jan 07:00\u201315:00 Early shift overlaps Mon 4 Jan 10:00\u201311:00 Dentist.');
  });

  it('sets a time on a TBC fixture, which makes it certain', function () {
    const st = fresh();
    let b = S.build(st);
    const cup = b.events.filter(function (e) { return /Cup round 3/.test(e.title); })[0];
    S.editEvent(st, b, cup.id, { start: 840, end: 960, location: 'Ditchling Rec' });
    assert.deepEqual(plain(st.overrides), { 's2#Fenwick Vale RFC 2nd XV|v|ditchling rovers|A': { start: 840, end: 960, location: 'Ditchling Rec', byHand: true } });
    b = S.build(st);
    const set = b.events.filter(function (e) { return e.key === cup.key; })[0];
    assert.equal(lines([set])[0], 'Fenwick Vale RFC 2nd XV|2027-01-23|14:00-16:00|Cup round 3 v Ditchling Rovers (A)');
    assert.deepEqual([set.allDay, set.tentative, set.status, set.location, set.byHand, set.fixed], [false, false, 'CONFIRMED', 'Ditchling Rec', true, true]);
    assert.equal(finding(b.findings, 'tbc'), undefined);
  });

  it('changes the finish, the start and finish together, the title, the day, or makes an entry all day', function () {
    const st = fresh();
    let b = S.build(st);
    const tom = find(b, 'Tom Okafor', D(2027, 1, 4));
    S.editEvent(st, b, tom.id, { end: 1380 });
    b = S.build(st);
    assert.equal(lines([find(b, 'Tom Okafor', D(2027, 1, 4))])[0], 'Tom Okafor|2027-01-04|14:00-23:00|Late shift');
    S.editEvent(st, b, tom.id, { start: 1320, end: 360 });
    b = S.build(st);
    assert.equal(lines([find(b, 'Tom Okafor', D(2027, 1, 4))])[0], 'Tom Okafor|2027-01-04|22:00-06:00+1|Late shift');
    assert.equal(finding(b.findings, 'short-rest').calendar, 'Priya Shah');
    assert.ok(b.findings.some(function (f) { return f.type === 'short-rest' && f.calendar === 'Tom Okafor' && f.gap === 8 * 60; }), 'the new night shift leaves Tom 8 hours before Tuesday');
    const priya = find(b, 'Priya Shah', D(2027, 1, 4));
    S.editEvent(st, b, priya.id, { title: 'Early (opening)', day: D(2027, 1, 3) });
    const tue = find(b, 'Priya Shah', D(2027, 1, 5));
    S.editEvent(st, b, tue.id, { allDay: true });
    b = S.build(st);
    assert.deepEqual(lines(byCalendar(b.events, 'Priya Shah')).slice(0, 2), ['Priya Shah|2027-01-03|07:00-15:00|Early (opening)', 'Priya Shah|2027-01-05|all day|Early shift']);
  });

  it('leaves an entry out, and puts a changed one back as it was read', function () {
    const st = fresh();
    let b = S.build(st);
    const thu = find(b, 'Priya Shah', D(2027, 1, 7));
    S.editEvent(st, b, thu.id, { drop: true });
    const mon = find(b, 'Priya Shah', D(2027, 1, 4));
    S.editEvent(st, b, mon.id, { title: 'Early (opening)', start: 360 });
    b = S.build(st);
    assert.equal(byCalendar(b.events, 'Priya Shah').length, 4);
    assert.equal(lines([find(b, 'Priya Shah', D(2027, 1, 4))])[0], 'Priya Shah|2027-01-04|06:00-15:00|Early (opening)');
    S.revertEvent(st, b, find(b, 'Priya Shah', D(2027, 1, 4)).id);
    b = S.build(st);
    assert.equal(lines([find(b, 'Priya Shah', D(2027, 1, 4))])[0], 'Priya Shah|2027-01-04|07:00-15:00|Early shift');
    assert.equal(find(b, 'Priya Shah', D(2027, 1, 4)).byHand, undefined);
    S.editEvent(st, b, 'no-such-id', { title: 'x' });
    S.revertEvent(st, b, 'no-such-id');
    assert.equal(Object.keys(st.overrides).length, 1, 'only the dropped entry is still overridden');
  });

  it('notes entries left out by hand and puts them all back with its fix', function () {
    const st = fresh();
    let b = S.build(st);
    assert.equal(finding(b.findings, 'left-out'), undefined);
    S.editEvent(st, b, find(b, 'Priya Shah', D(2027, 1, 7)).id, { drop: true });
    b = S.build(st);
    const one = finding(b.findings, 'left-out');
    assert.deepEqual([one.level, one.title, one.detail], ['note', '1 entry left out by you', 'They are not in any calendar or count. Put them back if that was a mistake.']);
    assert.deepEqual(plain(one.fixes), [{ id: 'restore-dropped', label: 'Put them all back' }]);
    S.editEvent(st, b, find(b, 'Tom Okafor', D(2027, 1, 4)).id, { drop: true });
    S.applyFix(st, b, finding(b.findings, 'tbc'), 'drop-all');
    S.editEvent(st, b, find(b, 'Mei Lin Tan', D(2027, 1, 4)).id, { title: 'Middle (till)' });
    b = S.build(st);
    assert.equal(finding(b.findings, 'left-out').title, '3 entries left out by you', 'left out by hand or by a fix alike');
    assert.equal(b.events.length, 44 + 12 - 3);
    S.applyFix(st, b, finding(b.findings, 'left-out'), 'restore-dropped');
    b = S.build(st);
    assert.equal(b.events.length, 44 + 12);
    assert.ok(find(b, 'Priya Shah', D(2027, 1, 7)));
    assert.equal(finding(b.findings, 'left-out'), undefined);
    assert.equal(find(b, 'Mei Lin Tan', D(2027, 1, 4)).title, 'Middle (till)', 'other hand changes stay');
  });

  it('changes and removes entries added by hand', function () {
    const st = fresh();
    const a = S.addEvent(st, { calendar: 'Priya Shah', title: 'Stocktake', day: D(2027, 1, 10), start: 1020, end: 1260 });
    const b2 = S.addEvent(st, { calendar: 'Priya Shah', title: 'Team meal', day: D(2027, 1, 11), allDay: true });
    let b = S.build(st);
    S.editEvent(st, b, a, { title: 'Stocktake (all hands)', end: 1320, byHand: true });
    assert.deepEqual(plain(st.added[0]), { n: 1, calendar: 'Priya Shah', title: 'Stocktake (all hands)', day: D(2027, 1, 10), start: 1020, end: 1320 });
    assert.deepEqual(plain(st.overrides), {}, 'an added entry is changed in place, not overridden');
    b = S.build(st);
    assert.equal(lines(b.events.filter(function (e) { return e.id === a; }))[0], 'Priya Shah|2027-01-10|17:00-22:00|Stocktake (all hands)');
    S.removeAdded(st, b2);
    b = S.build(st);
    assert.deepEqual(Array.from(b.events.filter(function (e) { return e.byHand; }), function (e) { return e.id; }), ['added:1']);
    assert.equal(S.addEvent(st, { calendar: 'X', title: 'Y', day: D(2027, 1, 12), allDay: true }), 'added:3', 'a removed number is never used again');
    S.removeAdded(st, 'added:3');
    assert.equal(S.addEvent(st, { calendar: 'X', title: 'Z', day: D(2027, 1, 12), allDay: true }), 'added:4');
    assert.equal(st.addedNext, 5);
  });

  it('keeps every hand change in the project file', function () {
    const st = fresh();
    S.addEvent(st, { calendar: 'Priya Shah', title: 'Stocktake', day: D(2027, 1, 10), start: 1020, end: 1260, location: 'Back room' });
    let b = S.build(st);
    S.editEvent(st, b, find(b, 'Tom Okafor', D(2027, 1, 4)).id, { start: 900, end: 1320 });
    S.editEvent(st, b, find(b, 'Priya Shah', D(2027, 1, 7)).id, { drop: true });
    S.editEvent(st, b, b.events.filter(function (e) { return /Cup round 3/.test(e.title); })[0].id, { start: 840 });
    b = S.build(st);
    const again = S.fromProject(S.toProject(st), TODAY);
    const after = S.build(again);
    assert.deepEqual(lines(after.events), lines(b.events));
    assert.deepEqual(plain(again.added), plain(st.added));
    assert.deepEqual(plain(again.overrides), plain(st.overrides));
    assert.equal(S.addEvent(again, { calendar: 'X', title: 'Y', day: D(2027, 1, 12), allDay: true }), 'added:2');
  });

  it('keeps the next number for added entries in the project file, so a removed one is not reused after reopening', function () {
    const st = fresh();
    S.addEvent(st, { calendar: 'Priya Shah', title: 'A', day: D(2027, 1, 10), allDay: true });
    S.addEvent(st, { calendar: 'Priya Shah', title: 'B', day: D(2027, 1, 11), allDay: true });
    S.removeAdded(st, 'added:2');
    const text = S.toProject(st);
    assert.equal(JSON.parse(text).addedNext, 3);
    const again = S.fromProject(text, TODAY);
    assert.equal(again.addedNext, 3);
    assert.equal(S.addEvent(again, { calendar: 'Priya Shah', title: 'C', day: D(2027, 1, 12), allDay: true }), 'added:3');
    assert.equal(S.fromProject(JSON.stringify({ app: 'pencilled-in', version: 1, sources: [] }), TODAY).addedNext, 1, 'an older project file starts at 1');
  });
});

describe('session: project files', function () {
  function busyState() {
    const st = sessionWithSamples(ALL.concat(['awkward/old-phone-export.vcs', 'awkward/timetable-grid.ods']));
    let b = S.build(st);
    S.applyFix(st, b, finding(b.findings, 'weekday'), finding(b.findings, 'weekday').fixes[0].id);
    S.applyFix(st, b, finding(b.findings, 'short-rest'), 'keep');
    S.setCode(st, 's1', 'ST', { start: 360, end: 840, label: 'Stocktake' });
    S.setSourceOpt(st, 's3', 'calendarName', 'Consulting Society');
    st.settings.alarm = 30;
    st.hoursRules = [{ match: 'workshop', group: 'Workshops' }];
    S.sourcesFromFile(st, 'broken.pdf', new TextEncoder().encode('%PDF-1.4')).forEach(function (s) { st.sources.push(s); });
    return st;
  }

  it('reopens with identical events, fixes, settings and options', function () {
    const st = busyState();
    const before = S.build(st);
    const text = S.toProject(st);
    const j = JSON.parse(text);
    assert.equal(j.app, 'pencilled-in');
    assert.equal(j.version, 1);
    assert.equal(j.sources.length, 7, 'the PDF that could not be read is not saved');
    const again = S.fromProject(text, TODAY);
    const after = S.build(again);
    assert.equal(after.events.length, before.events.length);
    assert.equal(sig(after.events), sig(before.events));
    assert.deepEqual(findingTypes(after.findings), findingTypes(before.findings));
    assert.deepEqual(plain(again.overrides), plain(st.overrides));
    assert.deepEqual(plain(again.dismissed), plain(st.dismissed));
    assert.equal(again.settings.alarm, 30);
    assert.deepEqual(plain(again.hoursRules), [{ match: 'workshop', group: 'Workshops' }]);
    assert.equal(again.sources[2].opts.calendarName, 'Consulting Society');
    assert.equal(again.nextId, 8, 'new files get new numbers');
  });

  it('keeps the files themselves: workbooks as bytes, text as text', function () {
    const j = JSON.parse(S.toProject(busyState()));
    assert.ok(j.sources[0].b64 && !j.sources[0].text);
    assert.deepEqual(Array.from(M.util.base64Decode(j.sources[0].b64)), Array.from(sample('rota-w-c-4-jan-2027.xlsx')));
    assert.ok(j.sources[1].text && !j.sources[1].b64);
  });

  it('opens with today\u2019s date as the reference', function () {
    const again = S.fromProject(S.toProject(busyState()), D(2027, 2, 1));
    assert.equal(again.settings.ref, D(2027, 2, 1));
  });

  it('is recognised when opened as a file, and refuses anything else', function () {
    const text = S.toProject(sessionWithSamples(['consulting-society-term-card.csv']));
    const srcs = S.sourcesFromFile(S.newState(TODAY), 'term.pencilled.json', new TextEncoder().encode(text));
    assert.equal(srcs[0].kind, 'project');
    assert.throws(function () { S.fromProject('{"app":"other"}', TODAY); }, /not a Pencilled in project file/);
    assert.throws(function () { S.fromProject('not json', TODAY); });
  });

  it('remembers what was sent, for next time', function () {
    const r = buildSamples(['rota-w-c-4-jan-2027.xlsx']);
    const snap = S.snapshot(r.events);
    assert.equal(snap.length, 44);
    assert.deepEqual(plain(snap[0]), { key: 'Priya Shah|2027-01-04|0', calendar: 'Priya Shah', title: 'Early shift', day: D(2027, 1, 4), start: 420, end: 900, endDay: D(2027, 1, 4),
      allDay: false, location: '', tentative: false, seq: 0, kind: 'shift', id: 'sent:s1:0', notes: '', category: '' });
    const st = sessionWithSamples(['rota-w-c-4-jan-2027.xlsx']);
    st.sent = { label: 'Fri 1 Jan', events: snap };
    const prev = S.previousEvents(st);
    assert.equal(prev.name, 'what you saved on Fri 1 Jan');
    assert.equal(prev.events[0].status, 'CONFIRMED');
    assert.deepEqual(plain(M.changes.diffEvents(prev.events, S.build(st).events).counts), { added: 0, removed: 0, changed: 0, same: 44, people: 0 });
    assert.equal(S.previousEvents(S.newState(TODAY)), null);
  });
});

describe('session: the files people drop in', function () {
  function open(name, bytes) { return S.sourcesFromFile(S.newState(TODAY), name, bytes); }

  it('opens every schedule in a zip, skipping Mac clutter, hidden files and other files', function () {
    const zip = Z.writeZip(['rota-w-c-4-jan-2027.xlsx', 'consulting-society-term-card.csv', 'outlook-calendar-export.ics'].map(function (n) { return { name: 'term/' + n, data: sample(n) }; })
      .concat([{ name: '__MACOSX/term/._rota.csv', data: 'junk' }, { name: 'term/.hidden.csv', data: 'a,b' }, { name: 'term/photo.jpg', data: 'x' }, { name: 'term/readme.pdf', data: '%PDF-1.4' }]));
    const srcs = open('spring-term.zip', zip);
    assert.deepEqual(Array.from(srcs, function (s) { return s.id + ':' + s.name + ':' + s.kind + ':' + s.fromZip; }), ['s1:rota-w-c-4-jan-2027.xlsx:sheet:spring-term.zip',
      's2:consulting-society-term-card.csv:sheet:spring-term.zip', 's3:outlook-calendar-export.ics:ics:spring-term.zip']);
    const st = S.newState(TODAY);
    S.sourcesFromFile(st, 'spring-term.zip', zip).forEach(function (s) { st.sources.push(s); });
    assert.equal(S.build(st).events.length, 44 + 17 + 26);
  });

  it('opens a zip inside a zip, but not three deep', function () {
    const inner = Z.writeZip([{ name: 'a.csv', data: 'Date,Event,Time\n09/01/2027,Quiz,19:30\n16/01/2027,Ceilidh,20:00\n23/01/2027,Social,19:00\n' }]);
    const two = Z.writeZip([{ name: 'inner.zip', data: inner }]);
    assert.deepEqual(Array.from(open('outer.zip', two), function (s) { return s.kind + ':' + s.name; }), ['sheet:a.csv']);
    const three = open('outer2.zip', Z.writeZip([{ name: 'outer.zip', data: two }]));
    assert.equal(three[0].kind, 'error');
    assert.match(three[0].error, /zip inside a zip inside a zip/);
  });

  it('explains old Excel files, PDFs, Word documents, empty files and other zips', function () {
    const cases = [
      ['old.xls', Uint8Array.from([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1, 0, 0, 0, 0]), /old Excel \.xls file.*save it as \.xlsx or CSV/],
      ['rota.pdf', new TextEncoder().encode('%PDF-1.7\n1 0 obj'), /This is a PDF\. Open it, select the table/],
      ['letter.docx', Z.writeZip([{ name: '[Content_Types].xml', data: '<x/>' }, { name: 'word/document.xml', data: '<w:document/>' }]), /^This Word document has no tables or text with dates in it\.$/],
      ['empty.csv', new Uint8Array(0), /^The file is empty\.$/],
      ['photos.zip', Z.writeZip([{ name: 'photo.jpg', data: 'x' }]), /no schedules or calendar files/],
      ['cut.xlsx', sample('rota-w-c-4-jan-2027.xlsx').slice(0, 2000), /cut short/],
      ['blank.txt', new TextEncoder().encode('   \n\n  '), /nothing in this file/]];
    cases.forEach(function (c) {
      const s = open(c[0], c[1]);
      assert.equal(s.length, 1, c[0]);
      assert.equal(s[0].kind, 'error', c[0]);
      assert.match(s[0].error, c[2], c[0]);
      assert.equal(s[0].name, c[0]);
    });
  });

  it('picks the sheet with the schedule in a workbook of several', function () {
    const notes = { name: 'Read me', rows: [['How to use this rota'], ['Swap shifts with the manager'], ['Phone 01234 567890']] };
    const rota = { name: 'Week 1', rows: [['Shop rota'], ['Name', D(2027, 1, 4), D(2027, 1, 5), D(2027, 1, 6)], ['Annabel', '9-5', 'OFF', '9-5'], ['Benedict', 'OFF', '9-5', '9-5'], ['Caroline', '12-8', '12-8', 'OFF']],
      types: ['text', 'date', 'date', 'date'] };
    const st = S.newState(TODAY);
    S.sourcesFromFile(st, 'rota.xlsx', M.output.toXLSX([notes, rota])).forEach(function (s) { st.sources.push(s); });
    const b = S.build(st);
    assert.equal(st.sources[0].tableIndex, 1);
    assert.deepEqual(lines(b.events), ['Annabel|2027-01-04|09:00-17:00|Shift', 'Annabel|2027-01-06|09:00-17:00|Shift', 'Benedict|2027-01-05|09:00-17:00|Shift', 'Benedict|2027-01-06|09:00-17:00|Shift',
      'Caroline|2027-01-04|12:00-20:00|Shift', 'Caroline|2027-01-05|12:00-20:00|Shift']);
  });

  it('opens a Word document by its tables, or by its text when no table holds a schedule', function () {
    const s1 = open('open-day-volunteers.docx', sample('open-day-volunteers.docx'));
    assert.deepEqual(Array.from(s1, function (s) { return s.kind + ':' + s.how; }), ['sheet:tables in a Word document']);
    assert.equal(s1[0].tables.length, 1);
    assert.equal(s1[0].docLines[0], 'Open day volunteers: Consulting Society stall');
    const zipped = open('open-day.zip', Z.writeZip([{ name: 'volunteers/open-day-volunteers.docx', data: sample('open-day-volunteers.docx') }]));
    assert.deepEqual(Array.from(zipped, function (s) { return s.kind + ':' + s.name + ':' + s.fromZip; }), ['sheet:open-day-volunteers.docx:open-day.zip'], 'a Word document inside a zip is opened too');
  });

  it('reads UTF-16 text from Excel\u2019s "Unicode text" export', function () {
    const s = open('export.txt', new Uint8Array(Buffer.from('\ufeffDate\tEvent\tTime\r\n09/01/2027\tQuiz\t19:30\r\n16/01/2027\tCeilidh\t20:00\r\n23/01/2027\tSocial\t19:00\r\n', 'utf16le')));
    assert.equal(s[0].kind, 'sheet');
    assert.equal(s[0].how, 'tab-separated');
    assert.equal(s[0].encoding, 'UTF-16');
  });

  it('knows calendars and spreadsheets by their contents, not their names', function () {
    assert.equal(S.sourcesFromText(S.newState(TODAY), 'cal.txt', 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR')[0].kind, 'ics');
    assert.equal(S.sourcesFromText(S.newState(TODAY), 'phone.txt', 'BEGIN:VCALENDAR\r\nVERSION:1.0\r\nEND:VCALENDAR')[0].how, 'vCalendar 1.0 file');
    assert.equal(open('rota.bin', sample('rota-w-c-4-jan-2027.xlsx'))[0].how, 'Excel workbook');
    assert.equal(open('grid.zip', sample('awkward/timetable-grid.ods'))[0].how, 'OpenDocument spreadsheet');
  });

  it('reads a web page with no tables as lines of text', function () {
    const s = S.sourcesFromText(S.newState(TODAY), 'page.html', '<html><body><h1>Club fixtures</h1><p>Sat 9 Jan v Hawks KO 2pm</p><p>Sat 16 Jan v Vikings KO 2.30pm</p><script>x()</script></body></html>');
    assert.equal(s[0].kind, 'lines');
    assert.equal(s[0].how, 'text of a web page');
    const st = S.newState(TODAY);
    st.sources.push(s[0]);
    assert.deepEqual(Array.from(S.build(st).events, function (e) { return U.isoDate(e.day) + ' ' + U.hm(e.start) + ' ' + e.title; }), ['2027-01-09 14:00 v Hawks', '2027-01-16 14:30 v Vikings']);
  });

  it('gives every new source its own number', function () {
    const st = S.newState(TODAY);
    ALL.forEach(function (n) { S.sourcesFromFile(st, n, sample(n)).forEach(function (s) { st.sources.push(s); }); });
    assert.deepEqual(Array.from(st.sources, function (s) { return s.id; }), ['s1', 's2', 's3', 's4', 's5']);
    assert.equal(st.nextId, 6);
  });
});

describe('session: calendar summaries', function () {
  it('gives each calendar its first and last day', function () {
    const cals = S.summariseCalendars(buildSamples(['consulting-society-term-card.csv']).events, 'Europe/London');
    assert.equal(cals.length, 1);
    assert.equal(cals[0].first, D(2027, 1, 12));
    assert.equal(cals[0].last, D(2027, 3, 28), 'the overnight marathon ends on the Sunday');
    const aisha = S.summariseCalendars(byCalendar(buildSamples(['rota-w-c-4-jan-2027.xlsx']).events, 'Aisha Begum'), 'Europe/London')[0];
    assert.deepEqual([aisha.first, aisha.last], [D(2027, 1, 4), D(2027, 1, 8)], 'an all-day entry\u2019s last day is its own day');
  });

  it('keeps the latest day as the last, whatever order the events come in', function () {
    const a = { calendar: 'A', day: D(2027, 1, 10), endDay: D(2027, 1, 11), status: 'CONFIRMED', kind: 'imported', allDay: true };
    const b = { calendar: 'A', day: D(2027, 1, 8), endDay: D(2027, 1, 12), status: 'CONFIRMED', kind: 'imported', allDay: true };
    const cals = S.summariseCalendars([a, b], 'Europe/London');
    assert.ok(cals[0].last >= D(2027, 1, 10), U.isoDate(cals[0].last));
  });
});
