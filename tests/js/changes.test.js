// Changes and hours (src/model/80-changes.js): what changed between the draft
// rota and the final one, person by person; the update file that moves
// entries rather than copying them (same UIDs, SEQUENCE raised, cancellations
// included); the message about the changes; and hours counted back out of a
// calendar by calendar, title, category or place, by week, month or in total,
// with grouping rules, while transparent and cancelled entries are left out.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY, plain, ev, sample, buildSamples, byCalendar } = require('./helpers.js');

const C = M.changes, O = M.output;
const L = 'Europe/London';

function rotaWithDraft() {
  const st = M.session.newState(TODAY);
  M.session.sourcesFromFile(st, 'rota-w-c-4-jan-2027.xlsx', sample('rota-w-c-4-jan-2027.xlsx')).forEach(function (s) { st.sources.push(s); });
  const prev = M.session.sourcesFromFile(st, 'rota-w-c-4-jan-2027-draft.xlsx', sample('rota-w-c-4-jan-2027-draft.xlsx'))[0];
  prev.role = 'previous';
  st.sources.push(prev);
  return { state: st, built: M.session.build(st), previous: M.session.previousEvents(st) };
}
function propLines(text, name) { return text.replace(/\r\n[ \t]/g, '').split('\r\n').filter(function (l) { return l.indexOf(name + ':') === 0 || l.indexOf(name + ';') === 0; }); }

describe('changes: the draft rota against the final one', function () {
  const r = rotaWithDraft();
  const d = C.diffEvents(r.previous.events, r.built.events);
  const changedPeople = Object.keys(d.calendars).filter(function (c) { const x = d.calendars[c]; return x.added.length || x.removed.length || x.changed.length; });

  it('reads the draft as the previous version, not as a second rota', function () {
    assert.equal(r.built.events.length, 44, 'the draft is not added to this week\u2019s events');
    assert.equal(r.previous.name, 'rota-w-c-4-jan-2027-draft.xlsx');
    assert.equal(r.previous.events.length, 41);
    assert.ok(r.previous.events.every(function (e) { return /^prev:/.test(e.id); }));
  });

  it('counts three new shifts, four changed and none removed for six people', function () {
    assert.deepEqual(plain(d.counts), { added: 3, removed: 0, changed: 4, same: 37, people: 6 });
    assert.deepEqual(changedPeople.sort(), ['Callum Reid', 'Ellie Hart', 'Jakub Novak', 'Mei Lin Tan', 'Sam Wright', 'Tom Okafor']);
  });

  it('says how each person\u2019s week changed', function () {
    const what = function (name) {
      const x = d.calendars[name];
      return { added: Array.from(x.added, function (e) { return U.isoDate(e.day) + ' ' + U.hm(e.start) + '-' + U.hm(e.end); }),
        changed: Array.from(x.changed, function (c) { return U.isoDate(c.to.day) + ' ' + Array.from(c.what).join('+'); }), removed: x.removed.length };
    };
    assert.deepEqual(what('Tom Okafor'), { added: [], changed: ['2027-01-06 time'], removed: 0 }, 'a new code is not a new title');
    assert.deepEqual(what('Mei Lin Tan'), { added: [], changed: ['2027-01-08 time'], removed: 0 });
    assert.deepEqual(what('Callum Reid'), { added: ['2027-01-09 16:00-20:00'], changed: ['2027-01-09 time'], removed: 0 });
    assert.deepEqual(what('Jakub Novak'), { added: ['2027-01-10 10:00-16:00'], changed: [], removed: 0 });
    assert.deepEqual(what('Sam Wright'), { added: ['2027-01-08 16:00-21:00'], changed: [], removed: 0 });
    assert.deepEqual(what('Ellie Hart'), { added: [], changed: ['2027-01-06 time'], removed: 0 });
    assert.equal(d.calendars['Priya Shah'].same.length, 5);
    assert.equal(d.calendars['Aisha Begum'].same.length, 5);
  });

  it('describes a change in words', function () {
    const tom = d.calendars['Tom Okafor'].changed[0];
    assert.equal(C.changeLine(tom), 'Wed 6 Jan  Middle shift: now 10:00\u201318:00 (was 14:00\u201322:00)');
  });

  it('turns it round: from final back to draft the new shifts are removals', function () {
    const back = C.diffEvents(r.built.events, r.previous.events);
    assert.deepEqual(plain(back.counts), { added: 0, removed: 3, changed: 4, same: 37, people: 6 });
    assert.deepEqual(Array.from(back.calendars['Sam Wright'].removed, function (e) { return e.key; }), ['Sam Wright|2027-01-08|0']);
  });

  it('writes the messages', function () {
    assert.equal(C.changeMessage('Callum Reid', d.calendars['Callum Reid']), 'Hi Callum, 2 changes to your calendar:\n' +
      'Sat 9 Jan  Shift: now 07:00\u201311:00 (was 14:00\u201322:00)\nSat 9 Jan  new: 16:00\u201320:00 Shift\n' +
      'The attached file moves the entries in your calendar; it does not add copies.');
    assert.equal(C.changeMessage('Tom Okafor', d.calendars['Tom Okafor']).split('\n')[0], 'Hi Tom, one change to your calendar:');
    const back = C.diffEvents(r.built.events, r.previous.events);
    assert.equal(C.changeMessage('Sam Wright', back.calendars['Sam Wright']).split('\n')[1], 'Fri 8 Jan  cancelled: 16:00\u201321:00 Shift');
    assert.equal(C.changeMessage('Priya Shah', d.calendars['Priya Shah']), '', 'no changes, no message');
  });
});

describe('changes: the update file', function () {
  const r = rotaWithDraft();
  const d = C.diffEvents(r.previous.events, r.built.events);

  it('keeps the UID each entry had in the first file and raises its SEQUENCE', function () {
    const first = O.toICS(byCalendar(r.previous.events, 'Tom Okafor'), {});
    const update = C.updateICS(d.calendars['Tom Okafor'], { name: 'Tom' });
    const firstUid = propLines(first, 'UID')[2];
    assert.deepEqual(propLines(update, 'UID'), [firstUid], 'Wednesday\u2019s entry is the third in the first file');
    assert.deepEqual(propLines(update, 'SEQUENCE'), ['SEQUENCE:1']);
    assert.deepEqual(propLines(update, 'SUMMARY'), ['SUMMARY:Middle shift']);
    assert.deepEqual(propLines(update, 'DTSTART'), ['DTSTART:19700329T010000', 'DTSTART:19701025T020000', 'DTSTART;TZID=Europe/London:20270106T100000']);
  });

  it('includes new entries at SEQUENCE 0 and changed ones at 1', function () {
    const update = C.updateICS(d.calendars['Callum Reid'], {});
    assert.deepEqual(propLines(update, 'SUMMARY'), ['SUMMARY:Shift', 'SUMMARY:Shift']);
    assert.deepEqual(propLines(update, 'DTSTART').slice(2), ['DTSTART;TZID=Europe/London:20270109T070000', 'DTSTART;TZID=Europe/London:20270109T160000']);
    assert.deepEqual(propLines(update, 'SEQUENCE'), ['SEQUENCE:1', 'SEQUENCE:0'], 'the changed morning, then the new afternoon');
    assert.deepEqual(propLines(update, 'STATUS'), ['STATUS:CONFIRMED', 'STATUS:CONFIRMED']);
  });

  it('sends removed entries as cancellations', function () {
    const back = C.diffEvents(r.built.events, r.previous.events);
    const update = C.updateICS(back.calendars['Sam Wright'], { name: 'Sam' });
    assert.deepEqual(propLines(update, 'STATUS'), ['STATUS:CANCELLED']);
    assert.deepEqual(propLines(update, 'SEQUENCE'), ['SEQUENCE:1']);
    assert.deepEqual(propLines(update, 'UID'), propLines(O.toICS(byCalendar(r.built.events, 'Sam Wright').slice(0, 1), {}), 'UID'));
  });

  it('reuses the UID from an earlier file of ours, even when the series name has changed', function () {
    const original = byCalendar(r.previous.events, 'Tom Okafor');
    const sent = O.toICS(original, { series: 'old-name' });
    const sentBack = M.ics.icsToEvents(sent, { tz: L, ref: TODAY }, 'p').events;
    const dd = C.diffEvents(sentBack, byCalendar(r.built.events, 'Tom Okafor'));
    assert.equal(dd.counts.changed, 1);
    const update = C.updateICS(dd.calendars['Tom Okafor'], { series: 'new-name' });
    assert.deepEqual(propLines(update, 'UID'), [propLines(sent, 'UID')[2]]);
  });
});

describe('changes: other kinds of change', function () {
  const fixtures = buildSamples(['fixtures-2nd-xv-pasted.txt']).events;

  it('sees a fixture moved to another day as a move, not a new game', function () {
    const moved = fixtures.map(function (e, i) { return i === 0 ? Object.assign({}, e, { day: e.day + 1, endDay: e.endDay + 1 }) : e; });
    const d = C.diffEvents(fixtures, moved);
    assert.deepEqual(plain(d.counts), { added: 0, removed: 0, changed: 1, same: 11, people: 1 });
    const c = d.calendars['Fenwick Vale RFC 2nd XV'].changed[0];
    assert.deepEqual(plain(c.what), ['day']);
    assert.equal(C.changeLine(c), 'v Hollingbury Hawks II (H) moves from Sat 9 Jan 14:30\u201316:30 to Sun 10 Jan 14:30\u201316:30');
  });

  it('describes a new place and a time now confirmed', function () {
    const cup = fixtures[2];
    const settled = Object.assign({}, cup, { allDay: false, tentative: false, status: 'CONFIRMED', start: 840, end: 960, endDay: cup.day, location: 'Ditchling Rec' });
    const d = C.diffEvents([cup], [settled]);
    const c = d.calendars['Fenwick Vale RFC 2nd XV'].changed[0];
    assert.deepEqual(plain(c.what), ['time', 'place', 'confirmed']);
    assert.equal(C.changeLine(c), 'Sat 23 Jan  Cup round 3 v Ditchling Rovers (A): now 14:00\u201316:00 (was time TBC), time confirmed: 14:00\u201316:00, now at Ditchling Rec');
  });

  it('starts a message to a team with a capital letter', function () {
    const cup = fixtures[2];
    const settled = Object.assign({}, cup, { allDay: false, tentative: false, status: 'CONFIRMED', start: 840, end: 960, endDay: cup.day });
    const d = C.diffEvents([cup], [settled]);
    assert.equal(C.changeMessage('Fenwick Vale RFC 2nd XV', d.calendars['Fenwick Vale RFC 2nd XV']).split('\n')[0], 'One change to the calendar:');
    const two = C.diffEvents(fixtures.slice(0, 2), fixtures.slice(0, 2).map(function (e) { return Object.assign({}, e, { location: 'Somewhere else' }); }));
    assert.equal(C.changeMessage('Fenwick Vale RFC 2nd XV', two.calendars['Fenwick Vale RFC 2nd XV']).split('\n')[0], '2 changes to the calendar:');
  });

  it('matches entries on their key alone, so a renamed calendar is not a new set of entries', function () {
    const r = rotaWithDraft();
    const renamed = Array.from(r.built.events, function (e) { return e.calendar === 'Priya Shah' ? Object.assign({}, e, { calendar: 'Priya S.' }) : e; });
    const d = C.diffEvents(r.built.events, renamed);
    assert.deepEqual(plain(d.counts), { added: 0, removed: 0, changed: 0, same: 44, people: 0 });
    assert.equal(d.calendars['Priya S.'].same.length, 5);
  });

  it('ignores a new title between two shifts, but not between other events', function () {
    const a = ev({ day: D(2027, 1, 4), start: 420, end: 900, key: 'k1', calendar: 'A', title: 'Early shift', code: 'E' });
    const recoded = Object.assign({}, a, { title: 'Shift', code: '' });
    assert.deepEqual(plain(C.diffEvents([a], [recoded]).counts), { added: 0, removed: 0, changed: 0, same: 1, people: 0 }, 'the same times written as 7-3 instead of E');
    const quiz = ev({ day: D(2027, 1, 4), start: 1140, end: 1260, key: 'k2', calendar: 'Soc', title: 'Quiz', kind: 'event' });
    const d = C.diffEvents([quiz], [Object.assign({}, quiz, { title: 'Quiz night' })]);
    assert.deepEqual(plain(d.calendars.Soc.changed[0].what), ['title']);
  });

  it('leaves cancelled events out and tells apart two events with the same key', function () {
    const a = ev({ day: D(2027, 1, 4), start: 540, end: 600, key: 'same', calendar: 'A' }), b = ev({ day: D(2027, 1, 4), start: 600, end: 660, key: 'same', calendar: 'A' });
    const d = C.diffEvents([a, b], [a, Object.assign({}, b, { status: 'CANCELLED' })]);
    assert.deepEqual(plain(d.counts), { added: 0, removed: 1, changed: 0, same: 1, people: 1 });
  });
});

describe('changes: hours from a calendar', function () {
  const out = buildSamples(['outlook-calendar-export.ics']).events;

  it('counts hours by calendar, week by week', function () {
    const h = C.hoursSummary(out, { by: 'calendar', period: 'week' });
    assert.equal(h.grand, 1635);
    assert.equal(h.counted, 24);
    assert.equal(h.skippedAllDay, 1, 'the out-of-office day');
    assert.deepEqual(Array.from(h.periods, function (p) { return p.label; }), ['w/c Mon 4 Jan', 'w/c Mon 11 Jan', 'w/c Mon 18 Jan', 'w/c Mon 25 Jan', 'w/c Mon 1 Feb', 'w/c Mon 8 Feb',
      'w/c Mon 15 Feb', 'w/c Mon 22 Feb', 'w/c Mon 1 Mar', 'w/c Mon 8 Mar', 'w/c Mon 15 Mar', 'w/c Mon 22 Mar']);
    assert.deepEqual(plain(h.rows), [{ group: 'Work calendar', cells: [255, 120, 225, 105, 300, 210, 60, 240, 30, 30, 30, 30], total: 1635, count: 24 }]);
    assert.deepEqual(plain(h.totals), [255, 120, 225, 105, 300, 210, 60, 240, 30, 30, 30, 30]);
    assert.equal(h.periods[0].key, D(2027, 1, 4));
  });

  it('counts by title, folding "RE:" and "(moved)" into the usual title', function () {
    const h = C.hoursSummary(out, { by: 'title', period: 'total' });
    assert.deepEqual(Array.from(h.rows, function (r) { return r.group + ' ' + r.total + ' ' + r.count; }), ['Fernside Caf\u00e9: menu costing workshop 660 4', 'Invoicing and admin 525 8',
      'Coombe Cycles: weekly check-in 360 11', 'Proposal review with Coombe Cycles 90 1']);
    assert.deepEqual(Array.from(h.periods, function (p) { return p.label; }), ['Total']);
  });

  it('counts by category, month by month', function () {
    const h = C.hoursSummary(out, { by: 'category', period: 'month' });
    assert.deepEqual(Array.from(h.periods, function (p) { return p.label; }), ['Jan 2027', 'Feb 2027', 'Mar 2027']);
    assert.deepEqual(Array.from(h.rows, function (r) { return [r.group, Array.from(r.cells), r.total]; }), [['Fernside Caf\u00e9', [330, 330, 0], 660], ['Internal', [225, 300, 0], 525], ['Coombe Cycles', [150, 180, 120], 450]]);
  });

  it('counts by place, with a group for entries with none', function () {
    const h = C.hoursSummary(out, { by: 'location', period: 'total' });
    assert.deepEqual(Array.from(h.rows, function (r) { return r.group + ' ' + r.total; }), ['Fernside Caf\u00e9, 12 Mill Lane 660', '(no place) 615', 'Microsoft Teams Meeting 300', 'Coombe Cycles, Station Road 60']);
  });

  it('applies grouping rules before anything else', function () {
    const h = C.hoursSummary(out, { by: 'category', period: 'total', rules: [{ match: 'workshop', group: 'Workshops' }, { match: 'TEAMS' }] });
    assert.deepEqual(Array.from(h.rows, function (r) { return r.group + ' ' + r.total + ' ' + r.count; }), ['Workshops 660 4', 'Internal 525 8', 'TEAMS 300 10', 'Coombe Cycles 150 2']);
  });

  it('counts all-day entries only when given a length for them', function () {
    const h = C.hoursSummary(out, { period: 'total', allDayMinutes: 450 });
    assert.equal(h.grand, 1635 + 900, 'two days of 7\u00bd hours');
    assert.equal(h.skippedAllDay, 0);
  });

  it('keeps to the dates asked for', function () {
    const h = C.hoursSummary(out, { period: 'week', from: D(2027, 2, 1), to: D(2027, 2, 28) });
    assert.equal(h.grand, 810);
    assert.deepEqual(Array.from(h.periods, function (p) { return p.label; }), ['w/c Mon 1 Feb', 'w/c Mon 8 Feb', 'w/c Mon 15 Feb', 'w/c Mon 22 Feb']);
  });

  it('leaves out transparent and cancelled entries', function () {
    const busy = ev({ day: D(2027, 1, 4), start: 540, end: 600, calendar: 'A', kind: 'imported' });
    const free = Object.assign(ev({ day: D(2027, 1, 4), start: 600, end: 720, calendar: 'A', kind: 'imported' }), { transp: 'TRANSPARENT' });
    const off = ev({ day: D(2027, 1, 5), start: 540, end: 720, calendar: 'A', kind: 'imported', status: 'CANCELLED' });
    const h = C.hoursSummary([busy, free, off], { period: 'total' });
    assert.equal(h.grand, 60);
    assert.equal(h.counted, 1);
    assert.equal(C.hoursSummary(out.filter(function (e) { return e.status === 'CANCELLED'; }), {}).counted, 0);
  });

  it('counts the rota\u2019s hours per person, leave left out unless asked', function () {
    const rota = buildSamples(['rota-w-c-4-jan-2027.xlsx']).events;
    const h = C.hoursSummary(rota, { period: 'total' });
    assert.equal(h.grand, 295 * 60);
    assert.equal(h.skippedAllDay, 5);
    assert.deepEqual(Array.from(h.rows, function (r) { return r.group + ' ' + r.total / 60; }), ['Jakub Novak 46', 'Tom Okafor 46', 'Callum Reid 40', 'Mei Lin Tan 40', 'Priya Shah 40',
      'Ellie Hart 32', 'Ruth Adeyemi 32', 'Sam Wright 19']);
    assert.equal(C.hoursSummary(rota, { period: 'total', allDayMinutes: 450, countLeave: true }).grand, 295 * 60 + 5 * 450);
  });

  it('writes the summary as CSV and a timesheet', function () {
    assert.equal(C.hoursCSV(C.hoursSummary(out, { by: 'category', period: 'month' })), 'Group,Jan 2027,Feb 2027,Mar 2027,Total hours,Events\r\n' +
      'Fernside Caf\u00e9,5.50,5.50,0.00,11.00,4\r\nInternal,3.75,5.00,0.00,8.75,8\r\nCoombe Cycles,2.50,3.00,2.00,7.50,12\r\nTotal,11.75,13.50,2.00,27.25,24\r\n');
    const t = C.timesheetRows(out, {});
    assert.deepEqual(plain(t[0]), ['Date', 'Day', 'Start', 'End', 'Hours', 'Group', 'Title', 'Calendar', 'Location']);
    assert.deepEqual(plain(t[1]), ['2027-01-04', 'Mon', '16:00', '16:45', '0.75', 'Work calendar', 'Invoicing and admin', 'Work calendar', '']);
    assert.equal(t.length, 25, 'cancelled and all-day entries are not timesheet lines');
    assert.equal(C.timesheetRows(out, { from: D(2027, 3, 1) }).length, 5);
  });

  it('tidies titles and picks groups', function () {
    assert.deepEqual(['RE: Proposal', 'Fwd: FW: Thing', 'Re:Re: x', 'Meeting (copy)', 'Meeting - updated', 'Meeting \u2013 moved', 'Plain', '', 'AW: Termin', 'Sv: M\u00f8de'].map(C.normTitle),
      ['Proposal', 'Thing', 'x', 'Meeting', 'Meeting', 'Meeting', 'Plain', '(no title)', 'Termin', 'M\u00f8de']);
    const e = ev({ day: D(2027, 1, 4), start: 540, end: 600, calendar: 'Work', title: 'Call', location: '', category: '' });
    assert.equal(C.groupFor(e, 'category'), '(no category)');
    assert.equal(C.groupFor(e, 'location'), '(no place)');
    assert.equal(C.groupFor(e, 'calendar'), 'Work');
    assert.equal(C.groupFor(e, 'title', [{ match: 'call', group: 'Calls' }]), 'Calls');
  });
});
