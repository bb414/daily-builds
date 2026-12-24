// Files out (src/model/70-output.js): the structure of the .ics (CRLF line
// ends, no line over 75 octets, folding that never splits a character, text
// escaping, VTIMEZONE only for timed events, all-day ends, reminders only when
// asked, UIDs that stay the same between runs, and for a rota when its file is
// renamed, UTC output), weekly repeats joined with RRULE and EXDATE, a round
// trip back through the model's own reader and through Python's icalendar, the
// Google and Outlook CSV layouts, the .xlsx read back with the model's reader,
// the checked rota written back out as a grid, and the message each person is
// sent.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, TODAY, plain, ev, buildSamples, sample, python, byCalendar, lines, findingTypes } = require('./helpers.js');

const O = M.output;
const L = 'Europe/London';
const rota = buildSamples(['rota-w-c-4-jan-2027.xlsx']);
const term = buildSamples(['consulting-society-term-card.csv']);
const modules = buildSamples(['module-timetable.csv']);
const priya = byCalendar(rota.events, 'Priya Shah');
const aisha = byCalendar(rota.events, 'Aisha Begum');

function icsLines(text) { return text.split('\r\n').slice(0, -1); }
function unfolded(text) { return text.replace(/\r\n[ \t]/g, '').split('\r\n').slice(0, -1); }
function propLines(text, name) { return unfolded(text).filter(function (l) { return l.indexOf(name + ':') === 0 || l.indexOf(name + ';') === 0; }); }
function uids(text) { return propLines(text, 'UID').map(function (l) { return l.slice(4); }); }
function reRead(text, tz) { return M.ics.icsToEvents(text, { tz: tz || L, ref: TODAY }, 'back'); }
// All-day events end at the start of the next day whether they came from a table or a file.
// The TBC suffix is added on export, so it is left out of the comparison.
function shape(e) { return [e.calendar, U.isoDate(e.day), e.allDay ? 'all day' : U.hm(e.start) + '-' + U.hm(e.end), U.isoDate(e.endDay), e.title.replace(/ \(time TBC\)$/, ''), e.location, e.notes].join('|'); }
function sortedShapes(evs) { return Array.from(evs, shape).sort(); }

describe('output: the shape of a calendar file', function () {
  const text = O.toICS(rota.events, { name: 'Bramblewick, rota; w/c 4 Jan' });

  it('uses CRLF line ends and nothing else', function () {
    assert.ok(text.endsWith('END:VCALENDAR\r\n'));
    assert.ok(text.startsWith('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Pencilled in//Schedules to calendars//EN\r\nCALSCALE:GREGORIAN\r\nMETHOD:PUBLISH\r\n'));
    assert.doesNotMatch(text, /[^\r]\n/);
    assert.doesNotMatch(text, /\r(?!\n)/);
  });

  it('writes the calendar name escaped and the time zone', function () {
    assert.ok(icsLines(text).indexOf('X-WR-CALNAME:Bramblewick\\, rota\\; w/c 4 Jan') >= 0);
    assert.ok(icsLines(text).indexOf('X-WR-TIMEZONE:Europe/London') >= 0);
  });

  it('writes one VEVENT per event, each with its own UID, stamp and key', function () {
    assert.equal(propLines(text, 'BEGIN').filter(function (l) { return l === 'BEGIN:VEVENT'; }).length, 44);
    assert.equal(new Set(uids(text)).size, 44);
    assert.ok(uids(text).every(function (u) { return /^[0-9a-z]{13}@pencilled-in$/.test(u); }));
    assert.ok(propLines(text, 'DTSTAMP').every(function (l) { return l === 'DTSTAMP:20270101T120000Z'; }));
    assert.equal(propLines(text, 'X-PENCILLED-KEY').length, 44);
    assert.ok(unfolded(text).indexOf('X-PENCILLED-KEY:Priya Shah|2027-01-04|0') >= 0);
  });

  it('writes timed events in local time with the zone, and all-day events as dates ending the next day', function () {
    const p = O.toICS(priya.slice(0, 1).concat(aisha.slice(0, 1)), {});
    const l = icsLines(p);
    assert.ok(l.indexOf('DTSTART;TZID=Europe/London:20270104T070000') >= 0);
    assert.ok(l.indexOf('DTEND;TZID=Europe/London:20270104T150000') >= 0);
    assert.ok(l.indexOf('DTSTART;VALUE=DATE:20270104') >= 0);
    assert.ok(l.indexOf('DTEND;VALUE=DATE:20270105') >= 0);
  });

  it('marks shifts and leave busy, other all-day events free, and tentative ones tentative', function () {
    const t = O.toICS(priya.slice(0, 1).concat(aisha.slice(0, 1)), {});
    assert.deepEqual(propLines(t, 'TRANSP'), ['TRANSP:OPAQUE', 'TRANSP:OPAQUE']);
    const placeholder = byCalendar(term.events, 'Consulting society term card').filter(function (e) { return e.title === 'Alumni panel'; });
    const tt = O.toICS(placeholder, {});
    assert.deepEqual(propLines(tt, 'TRANSP'), ['TRANSP:TRANSPARENT']);
    assert.deepEqual(propLines(tt, 'STATUS'), ['STATUS:TENTATIVE']);
    assert.deepEqual(propLines(tt, 'SUMMARY'), ['SUMMARY:Alumni panel (time TBC)']);
  });

  it('runs the overnight event into the next morning', function () {
    const m = term.events.filter(function (e) { return /marathon/.test(e.title); });
    const l = icsLines(O.toICS(m, {}));
    assert.ok(l.indexOf('DTSTART;TZID=Europe/London:20270327T180000') >= 0);
    assert.ok(l.indexOf('DTEND;TZID=Europe/London:20270328T100000') >= 0);
  });
});

describe('output: folding and escaping', function () {
  const long = Object.assign({}, priya[0], { notes: 'Bring: pens, paper; laptop\nand a \\ backslash. ' + 'Caf\u00e9 cr\u00e8me br\u00fbl\u00e9e \ud83d\ude00 \u6771\u4eac '.repeat(12),
    location: 'Room 2B, Jubilee; Floor 1', title: 'Early, shift; with \\ odd\ncharacters' });
  const text = O.toICS([long], { describeSource: true });

  it('keeps every line to 75 octets', function () {
    icsLines(text).forEach(function (l) { assert.ok(Buffer.byteLength(l, 'utf8') <= 75, l); });
    assert.ok(icsLines(text).some(function (l) { return Buffer.byteLength(l, 'utf8') > 70; }), 'some lines really are long');
  });

  it('never splits a character between lines', function () {
    icsLines(text).forEach(function (l) {
      assert.doesNotMatch(l, /[\ud800-\udbff]$/, 'a line ends half way through an emoji');
      assert.doesNotMatch(l, /^ ?[\udc00-\udfff]/, 'a line starts half way through an emoji');
      assert.equal(Buffer.from(Buffer.from(l, 'utf8').toString('utf8'), 'utf8').toString('utf8'), l);
    });
  });

  it('escapes commas, semicolons, newlines and backslashes, and reads them back', function () {
    assert.ok(unfolded(text).indexOf('SUMMARY:Early\\, shift\\; with \\\\ odd\\ncharacters') >= 0);
    assert.ok(unfolded(text).indexOf('LOCATION:Room 2B\\, Jubilee\\; Floor 1') >= 0);
    const ve = M.ics.parseICS(text)[0].children.filter(function (c) { return c.type === 'VEVENT'; })[0];
    const get = function (n) { return M.ics.unescapeText(ve.props.filter(function (p) { return p.name === n; })[0].value); };
    assert.equal(get('SUMMARY'), long.title);
    assert.equal(get('LOCATION'), long.location);
    assert.equal(get('DESCRIPTION'), long.notes + '\nFrom the schedule: E');
  });

  it('folds lines with a leading space, exactly at the limit', function () {
    assert.equal(O.foldLine('x'.repeat(75)), 'x'.repeat(75));
    assert.equal(O.foldLine('x'.repeat(76)), 'x'.repeat(75) + '\r\n x');
    assert.equal(O.foldLine('x'.repeat(74) + '\u00e9'), 'x'.repeat(74) + '\r\n \u00e9', 'a two-byte letter that would make 76 octets moves down whole');
    assert.equal(O.foldLine('x'.repeat(73) + '\ud83d\ude00'), 'x'.repeat(73) + '\r\n \ud83d\ude00');
    const many = O.foldLine('y'.repeat(300)).split('\r\n');
    assert.deepEqual(Array.from(many, function (l) { return l.length; }), [75, 75, 75, 75, 4]);
  });

  it('escapes text on its own', function () {
    assert.equal(O.icsEscape('a,b;c\\d\ne\r\nf'), 'a\\,b\\;c\\\\d\\ne\\nf');
    assert.equal(O.icsEscape(null), '');
  });
});

describe('output: time zones and reminders', function () {
  it('writes the London rules in a VTIMEZONE when there are timed events', function () {
    const t = O.toICS(priya, {});
    const block = t.slice(t.indexOf('BEGIN:VTIMEZONE'), t.indexOf('END:VTIMEZONE'));
    assert.match(block, /TZID:Europe\/London/);
    assert.match(block, /BEGIN:DAYLIGHT\r\nDTSTART:19700329T010000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU\r\nTZOFFSETFROM:\+0000\r\nTZOFFSETTO:\+0100\r\nTZNAME:BST\r\nEND:DAYLIGHT/);
    assert.match(block, /BEGIN:STANDARD\r\nDTSTART:19701025T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU\r\nTZOFFSETFROM:\+0100\r\nTZOFFSETTO:\+0000\r\nTZNAME:GMT\r\nEND:STANDARD/);
  });

  // Renaming the zone means a reader cannot look it up and has to use the VTIMEZONE as written.
  const zoneEvents = [ev({ day: D(2027, 1, 15), start: 540, end: 600, title: 'Winter', calendar: 'A' }), ev({ day: D(2027, 7, 15), start: 540, end: 600, title: 'Summer', calendar: 'A' }),
    ev({ day: D(2027, 3, 27), start: 1320, end: 1800, title: 'Night forward', calendar: 'A' }), ev({ day: D(2027, 10, 30), start: 1320, end: 1800, title: 'Night back', calendar: 'A' })];
  const renamed = O.toICS(zoneEvents, {}).split('Europe/London').join('Pencilled London');

  it('writes a VTIMEZONE that the model\u2019s own reader can use by itself', function () {
    const back = reRead(renamed);
    assert.deepEqual(plain(back.issues), []);
    assert.deepEqual(Array.from(back.events, function (e) { return e.title + ' ' + U.hm(e.start) + ' ' + M.checks.realMinutes(e, L); }), ['Winter 09:00 60', 'Night forward 22:00 420', 'Summer 09:00 60', 'Night back 22:00 540']);
  });

  it('writes a VTIMEZONE that Python\u2019s icalendar can use by itself', function (t) {
    const py = python('import sys, json, datetime\nimport icalendar\ncal = icalendar.Calendar.from_ical(sys.stdin.buffer.read())\nU = datetime.timezone.utc\n' +
      'print(json.dumps([[str(e["SUMMARY"]), e["DTSTART"].dt.astimezone(U).strftime("%Y-%m-%dT%H:%M"), e["DTEND"].dt.astimezone(U).strftime("%Y-%m-%dT%H:%M")] for e in cal.walk("VEVENT")]))', [], Buffer.from(renamed, 'utf8'));
    if (!py.ok) { t.skip('python3 with icalendar is not available: ' + py.err.slice(0, 80)); return; }
    assert.deepEqual(JSON.parse(py.out), [['Winter', '2027-01-15T09:00', '2027-01-15T10:00'], ['Night forward', '2027-03-27T22:00', '2027-03-28T05:00'],
      ['Summer', '2027-07-15T08:00', '2027-07-15T09:00'], ['Night back', '2027-10-30T21:00', '2027-10-31T06:00']]);
  });

  it('leaves the VTIMEZONE out when every event is all day', function () {
    assert.doesNotMatch(O.toICS(aisha, {}), /VTIMEZONE/);
    assert.match(O.toICS(aisha, { cancelled: priya.slice(0, 1) }), /BEGIN:VTIMEZONE/, 'a cancelled timed event still needs the zone');
  });

  it('writes other zones\u2019 rules too', function () {
    assert.deepEqual(plain(O.vtimezone('Asia/Singapore', 2027)), ['BEGIN:VTIMEZONE', 'TZID:Asia/Singapore', 'BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:+0800', 'TZOFFSETTO:+0800', 'END:STANDARD', 'END:VTIMEZONE']);
    const ny = O.vtimezone('America/New_York', 2027).join('\n');
    assert.match(ny, /DTSTART:19700308T020000\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\nTZOFFSETFROM:-0500\nTZOFFSETTO:-0400/);
    assert.match(ny, /DTSTART:19701101T020000\nRRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\nTZOFFSETFROM:-0400\nTZOFFSETTO:-0500/);
    assert.match(O.vtimezone('Australia/Sydney', 2027).join('\n'), /BEGIN:STANDARD\nDTSTART:19700405T030000\nRRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU\nTZOFFSETFROM:\+1100\nTZOFFSETTO:\+1000/);
    assert.deepEqual(plain(O.vtimezone('UTC', 2027)), []);
  });

  it('writes UTC times when the zone is UTC, with no VTIMEZONE', function () {
    const t = O.toICS(priya.slice(0, 1), { tz: 'UTC' });
    assert.deepEqual(propLines(t, 'DTSTART'), ['DTSTART:20270104T070000Z']);
    assert.deepEqual(propLines(t, 'DTEND'), ['DTEND:20270104T150000Z']);
    assert.doesNotMatch(t, /VTIMEZONE|X-WR-TIMEZONE/);
    assert.equal(O.icsUtc(Date.UTC(2027, 6, 1, 23, 59, 59)), '20270701T235959Z');
  });

  it('adds a reminder only when asked, not to cancellations, and not to all-day events when told', function () {
    assert.doesNotMatch(O.toICS(priya, {}), /VALARM/);
    const withAlarm = O.toICS(priya.slice(0, 1), { alarm: 30 });
    assert.match(withAlarm, /BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:Early shift\r\nTRIGGER:-PT30M\r\nEND:VALARM\r\nEND:VEVENT/);
    assert.match(O.toICS(priya.slice(0, 1), { alarm: 0 }), /TRIGGER:-PT0M/);
    assert.doesNotMatch(O.toICS(priya.slice(0, 1), { alarm: '' }), /VALARM/);
    assert.doesNotMatch(O.toICS([], { alarm: 30, cancelled: priya.slice(0, 1) }), /VALARM/);
    assert.match(O.toICS(aisha.slice(0, 1), { alarm: 30 }), /VALARM/);
    assert.doesNotMatch(O.toICS(aisha.slice(0, 1), { alarm: 30, noAllDayAlarms: true }), /VALARM/);
    assert.match(O.toICS([Object.assign({}, priya[0], { alarm: 90 })], {}), /TRIGGER:-PT90M/, 'an event\u2019s own reminder wins');
  });
});

describe('output: stable UIDs', function () {
  function rotaNamed(name) {
    const st = M.session.newState(TODAY);
    M.session.sourcesFromFile(st, name, sample('rota-w-c-4-jan-2027.xlsx')).forEach(function (s) { st.sources.push(s); });
    return M.session.build(st).events;
  }
  function termNamed(name) {
    const st = M.session.newState(TODAY);
    M.session.sourcesFromFile(st, name, sample('consulting-society-term-card.csv')).forEach(function (s) { st.sources.push(s); });
    return M.session.build(st).events;
  }

  it('gives the same UIDs on every run', function () {
    assert.deepEqual(uids(O.toICS(rota.events, {})), uids(O.toICS(buildSamples(['rota-w-c-4-jan-2027.xlsx']).events, { now: Date.UTC(2027, 5, 1) })));
    assert.equal(uids(O.toICS(priya, {}))[0], 'nwhvfq0caj065@pencilled-in');
  });

  it('keeps the rota\u2019s UIDs when the file is renamed', function () {
    assert.deepEqual(uids(O.toICS(rotaNamed('January rota FINAL.xlsx'), {})), uids(O.toICS(rota.events, {})));
  });

  it('keeps the term card\u2019s UIDs when the file name gains a copy number or a version', function () {
    const base = uids(O.toICS(term.events, {}));
    assert.deepEqual(uids(O.toICS(termNamed('consulting-society-term-card (1).csv'), {})), base);
    assert.deepEqual(uids(O.toICS(termNamed('consulting-society-term-card-final-v2.csv'), {})), base);
  });

  it('gives new UIDs when a list file is renamed altogether, since the calendar is named after the file', function () {
    const renamed = uids(O.toICS(termNamed('spring-term-events.csv'), {})), base = uids(O.toICS(term.events, {}));
    assert.equal(renamed.length, base.length);
    assert.ok(renamed.every(function (u, i) { return u !== base[i]; }));
    assert.ok(termNamed('spring-term-events.csv').every(function (e) { return e.key.indexOf('Spring term events|') === 0; }));
  });

  it('gives events from two different files their own UIDs', function () {
    const st = M.session.newState(TODAY);
    M.session.sourcesFromText(st, 'first-xv.csv', 'Date,Opponents,H/A,KO\n09/01/2027,Hawks,H,14:00\n16/01/2027,Vikings,A,14:00\n23/01/2027,Rovers,H,14:00\n').forEach(function (s) { st.sources.push(s); });
    M.session.sourcesFromText(st, 'second-xv.csv', 'Date,Opponents,H/A,KO\n09/01/2027,Hawks,H,12:00\n16/01/2027,Pirates,A,12:00\n23/01/2027,Rovers,A,12:00\n').forEach(function (s) { st.sources.push(s); });
    M.session.sourcesFromText(st, 'chess-society.csv', 'Date,Event,Start,End\n13/01/2027,Welcome social,19:00,21:00\n20/01/2027,Club night,19:00,21:00\n27/01/2027,Club night,19:00,21:00\n').forEach(function (s) { st.sources.push(s); });
    M.session.sourcesFromText(st, 'drama-society.csv', 'Date,Event,Start,End\n13/01/2027,Welcome social,18:00,20:00\n20/01/2027,Rehearsal,19:00,21:00\n27/01/2027,Rehearsal,19:00,21:00\n').forEach(function (s) { st.sources.push(s); });
    const all = uids(O.toICS(M.session.build(st).events, {}));
    assert.equal(all.length, 12);
    assert.equal(new Set(all).size, 12);
  });

  it('changes UIDs when a different series name is chosen', function () {
    const a = uids(O.toICS(priya, {})), b = uids(O.toICS(priya, { series: 'spring' }));
    assert.equal(a.length, b.length);
    assert.ok(a.every(function (u, i) { return u !== b[i]; }));
  });

  it('keeps the UID of an event read from someone else\u2019s calendar', function () {
    const out = buildSamples(['outlook-calendar-export.ics']).events;
    const fern = out.filter(function (e) { return e.key === 'uid:fernside-0@example.invalid'; })[0];
    assert.equal(O.uidFor(fern), 'fernside-0@example.invalid');
    const weekly = out.filter(function (e) { return /weekly check-in$/.test(e.title); })[0];
    assert.match(O.uidFor(weekly), /^040000008200E00074C5B7101A82E0080000000010A5D1B4C2E3DA01000000000000000010000000A1B2C3D4E5F60718293A4B5C6D7E8F90-2027-01-05$/);
  });
});

describe('output: titles and cancellations', function () {
  it('adds (time TBC), a prefix and the person\u2019s name when asked', function () {
    const cup = buildSamples(['fixtures-2nd-xv-pasted.txt']).events[2];
    assert.equal(O.eventTitle(cup), 'Cup round 3 v Ditchling Rovers (A) (time TBC)');
    assert.equal(O.eventTitle(priya[0], { titlePrefix: 'Shop: ' }), 'Shop: Early shift');
    assert.equal(O.eventTitle(priya[0], { withName: true }), 'Priya Shah: Early shift');
    assert.equal(O.eventTitle(Object.assign({}, cup, { title: 'Cup tie TBC' })), 'Cup tie TBC', 'no second TBC');
  });

  it('leaves cancelled events out unless they are sent as cancellations', function () {
    const c = Object.assign({}, priya[0], { status: 'CANCELLED' });
    assert.equal(propLines(O.toICS([c, priya[1]], {}), 'UID').length, 1);
    const t = O.toICS([priya[1]], { cancelled: [priya[0]], seqFor: function () { return 4; } });
    assert.deepEqual(propLines(t, 'STATUS'), ['STATUS:CONFIRMED', 'STATUS:CANCELLED']);
    assert.deepEqual(propLines(t, 'SEQUENCE'), ['SEQUENCE:4', 'SEQUENCE:4']);
  });

  it('sorts events by day and time, whatever order they come in', function () {
    const t = O.toICS(priya.slice().reverse(), {});
    assert.deepEqual(propLines(t, 'DTSTART').filter(function (l) { return /TZID/.test(l); }).map(function (l) { return l.slice(-15, -7); }), ['20270104', '20270105', '20270107', '20270108', '20270109']);
  });
});

describe('output: weekly repeats', function () {
  it('joins the module timetable into five weekly series and leaves the workshops single', function () {
    const j = O.joinRepeats(modules.events);
    const s = Array.from(j.series, function (x) { return x.first.title + ' x' + x.count + ' -' + Array.from(x.exdates, U.isoDate).join(','); });
    assert.deepEqual(s, ['BMN204 Marketing Analytics: Lecture x11 -', 'BMN204 Marketing Analytics: Seminar x10 -', 'LAW215 Company Law: Lecture x11 -2027-02-16',
      'BMN230 Operations and Supply Chains: Lecture x11 -', 'BMN230 Operations and Supply Chains: Lab x8 -2027-02-19,2027-02-26']);
    assert.equal(j.singles.length, 4);
    assert.ok(j.singles.every(function (e) { return e.title === 'LAW215 Company Law: Workshop'; }), 'weeks 2, 4, 8 and 10 have too many gaps to be a series');
  });

  it('joins the term card\u2019s Tuesdays with reading week as an exception', function () {
    const j = O.joinRepeats(term.events);
    assert.equal(j.series.length, 1);
    assert.equal(j.series[0].first.title, 'Case practice');
    assert.equal(j.series[0].count, 10);
    assert.deepEqual(Array.from(j.series[0].exdates, U.isoDate), ['2027-02-16']);
    assert.equal(j.singles.length, 8);
  });

  it('leaves irregular, leave, imported and cancelled events single', function () {
    const mon = D(2027, 1, 4);
    const irregular = [0, 8, 16, 24].map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); });
    assert.equal(O.joinRepeats(irregular).series.length, 0, 'a different weekday each time');
    const gappy = [0, 14, 21].map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); });
    assert.deepEqual(Array.from(O.joinRepeats(gappy).series[0].exdates, U.isoDate), ['2027-01-11'], 'three Mondays with one missed are a series with an exception');
    const sparse = [0, 21, 42].map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); });
    assert.equal(O.joinRepeats(sparse).series.length, 0, 'every third week has too many gaps');
    const twoOnly = [0, 7].map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); });
    assert.equal(O.joinRepeats(twoOnly).series.length, 0, 'two is not a series');
    const longGap = [0, 7, 14, 49, 56, 63].map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); });
    assert.deepEqual(Array.from(O.joinRepeats(longGap).series, function (s) { return s.count; }), [3, 3], 'a five-week gap starts a new series');
    assert.equal(O.joinRepeats(aisha).series.length, 0, 'five days of leave stay five days');
    const moved = [0, 7, 14].map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); });
    moved[1] = Object.assign({}, moved[1], { start: 630, end: 690 });
    assert.equal(O.joinRepeats(moved).series.length, 0, 'a different time breaks the series');
  });

  it('keeps a series\u2019 UID when a week is added or dropped, but not when it starts on another day', function () {
    const mon = D(2027, 1, 4);
    const club = function (ks) { return ks.map(function (k) { return ev({ day: mon + k, start: 600, end: 660, calendar: 'A', title: 'Club', kind: 'event' }); }); };
    const three = uids(O.toICS(club([0, 7, 14]), { join: true }));
    assert.equal(three.length, 1);
    assert.deepEqual(uids(O.toICS(club([0, 7, 14, 21]), { join: true })), three);
    assert.deepEqual(uids(O.toICS(club([0, 7, 21]), { join: true })), three, 'a missed week becomes an exception');
    assert.notDeepEqual(uids(O.toICS(club([7, 14, 21]), { join: true })), three);
    assert.notDeepEqual(uids(O.toICS(club([0, 7, 14]).map(function (e) { return Object.assign({}, e, { location: 'Hall' }); }), { join: true })), three);
  });

  it('writes a series with RRULE, COUNT and EXDATE', function () {
    const t = O.toICS(term.events, { join: true });
    assert.ok(unfolded(t).indexOf('RRULE:FREQ=WEEKLY;COUNT=10') >= 0);
    assert.ok(unfolded(t).indexOf('EXDATE;TZID=Europe/London:20270216T183000') >= 0);
    assert.equal(propLines(t, 'UID').length, 9);
    const utcT = O.toICS(term.events, { join: true, tz: 'UTC' });
    assert.ok(unfolded(utcT).indexOf('EXDATE:20270216T183000Z') >= 0);
  });

  it('gives the same occurrences back when the joined file is read again', function () {
    [term.events, modules.events].forEach(function (evs) {
      const back = reRead(O.toICS(evs, { join: true }));
      assert.deepEqual(sortedShapes(back.events), sortedShapes(evs));
    });
  });

  it('writes a file that Python\u2019s icalendar expands to the same occurrences', function (t) {
    const text = O.toICS(modules.events.concat(term.events, rota.events), { join: true });
    const script = 'import sys, json, datetime\nimport icalendar, recurring_ical_events\nfrom zoneinfo import ZoneInfo\nL = ZoneInfo("Europe/London")\n' +
      'cal = icalendar.Calendar.from_ical(sys.stdin.buffer.read())\nout = []\n' +
      'for ev in recurring_ical_events.of(cal).between(datetime.date(2026, 1, 1), datetime.date(2028, 1, 1)):\n    s = ev["DTSTART"].dt; e = ev["DTEND"].dt\n' +
      '    if isinstance(s, datetime.datetime): out.append([str(ev["SUMMARY"]), s.astimezone(L).strftime("%Y-%m-%d %H:%M"), e.astimezone(L).strftime("%Y-%m-%d %H:%M")])\n' +
      '    else: out.append([str(ev["SUMMARY"]), s.isoformat(), e.isoformat()])\nout.sort()\nprint(json.dumps(out))';
    const py = python(script, [], Buffer.from(text, 'utf8'));
    if (!py.ok) { t.skip('python3 with icalendar and recurring_ical_events is not available: ' + py.err.slice(0, 80)); return; }
    const ours = Array.from(modules.events.concat(term.events, rota.events), function (e) {
      if (e.allDay) return [O.eventTitle(e), U.isoDate(e.day), U.isoDate(e.day + 1)];
      return [e.title, U.isoDate(e.day) + ' ' + U.hm(e.start), U.isoDate(e.endDay) + ' ' + U.hm(e.end)];
    }).sort(function (a, b) { return JSON.stringify(a) < JSON.stringify(b) ? -1 : 1; });
    const want = JSON.parse(py.out).sort(function (a, b) { return JSON.stringify(a) < JSON.stringify(b) ? -1 : 1; });
    assert.equal(want.length, 52 + 17 + 44);
    assert.deepEqual(ours, want);
  });
});

describe('output: reading our own files back', function () {
  it('gives back the rota, the term card and the timetable exactly', function () {
    [rota.events, term.events, modules.events].forEach(function (evs) {
      const back = reRead(O.toICS(evs, {}));
      assert.equal(back.events.length, evs.length);
      assert.deepEqual(sortedShapes(back.events).map(function (s) { return s.replace(/\|[^|]*$/, ''); }), sortedShapes(evs).map(function (s) { return s.replace(/\|[^|]*$/, ''); }));
      assert.deepEqual(Array.from(back.events, function (e) { return e.key; }).sort(), Array.from(evs, function (e) { return e.key; }).sort());
    });
  });

  it('keeps all-day events to one day when read back', function () {
    const back = reRead(O.toICS(aisha, {}));
    assert.deepEqual(Array.from(back.events, function (e) { return [U.isoDate(e.day), e.endDay - e.day]; }), [['2027-01-04', 1], ['2027-01-05', 1], ['2027-01-06', 1], ['2027-01-07', 1], ['2027-01-08', 1]]);
  });
});

describe('output: CSV for Google and Outlook', function () {
  const fixtures = buildSamples(['fixtures-2nd-xv-pasted.txt']).events;

  it('writes Google\u2019s columns with US dates and 12-hour times', function () {
    const csv = O.toGoogleCSV(fixtures.slice(0, 3));
    assert.equal(csv, 'Subject,Start Date,Start Time,End Date,End Time,All Day Event,Description,Location,Private\r\n' +
      'v Hollingbury Hawks II (H),01/09/2027,2:30 PM,01/09/2027,4:30 PM,False,,,False\r\n' +
      'v Saltdean Vikings (A),01/16/2027,2:00 PM,01/16/2027,4:00 PM,False,Meet 12:45,Longhill Fields,False\r\n' +
      'Cup round 3 v Ditchling Rovers (A) (time TBC),01/23/2027,,01/23/2027,,True,,,False\r\n');
  });

  it('quotes fields with commas, quotes and line breaks, and sorts by calendar', function () {
    const csv = O.toGoogleCSV(term.events.filter(function (e) { return e.title === 'Speaker: scaling AI beyond the pilot'; }).concat(priya.slice(0, 1)));
    const rows = M.sheets.splitCSV(csv, ',');
    assert.equal(rows[1][0], 'Speaker: scaling AI beyond the pilot');
    assert.equal(rows[1][6], 'Lead: Freya \u00b7 Doors 17:45, questions welcome \u00b7 tickets.example/speaker');
    assert.match(csv, /"Lead: Freya \u00b7 Doors 17:45, questions welcome \u00b7 tickets\.example\/speaker"/);
    assert.equal(rows[2][0], 'Early shift');
    assert.equal(O.toCSV([['a "b"', ' padded', 'line\nbreak', 'plain']]), '"a ""b""",\" padded\","line\nbreak",plain\r\n');
  });

  it('gives a multi-day imported event its last day in Google\u2019s file', function () {
    const ooo = buildSamples(['outlook-calendar-export.ics']).events.filter(function (e) { return e.title === 'Out of office'; });
    assert.match(O.toGoogleCSV(ooo), /\r\nOut of office,02\/15\/2027,,02\/16\/2027,,True,/);
    assert.match(O.toOutlookCSV(ooo), /\r\nOut of office,15\/02\/2027,,17\/02\/2027,,True,False,,,,,,0\r\n$/);
  });

  it('writes Outlook\u2019s columns with UK dates, seconds and reminders', function () {
    const csv = O.toOutlookCSV(priya.slice(0, 2).concat(aisha.slice(0, 1)), { alarm: 30 });
    assert.equal(csv, 'Subject,Start Date,Start Time,End Date,End Time,All day event,Reminder on/off,Reminder Date,Reminder Time,Categories,Description,Location,Show time as\r\n' +
      'Holiday,04/01/2027,,05/01/2027,,True,False,,,,,,2\r\n' +
      'Early shift,04/01/2027,07:00:00,04/01/2027,15:00:00,False,True,04/01/2027,06:30:00,,,,2\r\n' +
      'Early shift,05/01/2027,07:00:00,05/01/2027,15:00:00,False,True,05/01/2027,06:30:00,,,,2\r\n');
  });

  it('puts a reminder before midnight on the day before, and writes US dates when asked', function () {
    const early = ev({ day: D(2027, 1, 4), start: 30, end: 300, calendar: 'Nia' });
    assert.match(O.toOutlookCSV([early], { alarm: 60 }), /,True,03\/01\/2027,23:30:00,/);
    assert.match(O.toOutlookCSV(priya.slice(0, 1), { dateOrder: 'mdy' }), /Early shift,01\/04\/2027,07:00:00,01\/04\/2027,15:00:00,False,False,,,/);
  });

  it('leaves cancelled events out of both', function () {
    const c = Object.assign({}, priya[0], { status: 'CANCELLED' });
    assert.equal(O.toGoogleCSV([c]).split('\r\n').length, 2);
    assert.equal(O.toOutlookCSV([c]).split('\r\n').length, 2);
  });
});

describe('output: spreadsheets', function () {
  it('lists events one per row with hours', function () {
    const rows = O.eventRows(priya.concat(term.events.filter(function (e) { return /marathon|Alumni/.test(e.title); })));
    assert.deepEqual(plain(rows[0]), ['Calendar', 'Date', 'Day', 'Start', 'End', 'Ends next day', 'Hours', 'Title', 'Location', 'Category', 'Status', 'Notes']);
    assert.deepEqual(plain(rows[1]).slice(0, 8), ['Consulting society term card', '2027-03-10', 'Wed', '', '', '', '', 'Alumni panel']);
    assert.deepEqual(plain(rows[2]).slice(0, 8), ['Consulting society term card', '2027-03-27', 'Sat', '18:00', '10:00', 'yes', '15.00', '24-hour case marathon (charity)']);
    assert.deepEqual(plain(rows[3]).slice(0, 7), ['Priya Shah', '2027-01-04', 'Mon', '07:00', '15:00', '', '8.00']);
    assert.equal(rows[1][10], 'Tentative');
    assert.equal(rows[3][10], 'Confirmed');
  });

  it('writes a workbook the model reads back with real dates, times and numbers', function () {
    const sheet = O.eventsSheet(priya.concat(aisha.slice(0, 1), term.events.filter(function (e) { return /marathon/.test(e.title); })), L);
    const back = M.sheets.readXLSX(M.zip.readZip(O.toXLSX([sheet])));
    assert.equal(back.length, 1);
    assert.equal(back[0].name, 'Events');
    const r = back[0].rows;
    assert.deepEqual(Array.from(r[0], function (c) { return c.text; }), ['Calendar', 'Date', 'Start', 'End', 'Ends next day', 'Hours', 'Title', 'Location', 'Category', 'Status', 'Notes']);
    assert.equal(r.length, 8);
    assert.equal(r[1][0].text, 'Aisha Begum');
    assert.equal(r[1][1].kind, 'date');
    assert.equal(r[1][1].day, D(2027, 1, 4));
    assert.equal(r[1][2].kind, 'blank');
    const m = r[2];
    assert.deepEqual([m[0].text, m[1].day, m[2].min, m[3].min, m[4].text, m[5].num], ['Consulting society term card', D(2027, 3, 27), 1080, 600, 'yes', 15]);
    assert.deepEqual([r[3][2].kind, r[3][2].min, r[3][3].min, r[3][5].kind, r[3][5].num], ['time', 420, 900, 'number', 8]);
    assert.equal(r[7][1].day, D(2027, 1, 9));
  });

  it('writes a workbook that opens as a zip with the parts Excel needs', function () {
    const names = Array.from(M.zip.readZip(O.toXLSX([O.eventsSheet(priya, L)])), function (e) { return e.name; });
    assert.deepEqual(names, ['[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/worksheets/sheet1.xml']);
  });
});

describe('output: the checked rota written back out', function () {
  const codes = rota.built.per.s1.codes;

  it('lays the week out person by person, with codes where the times still match', function () {
    const g = O.rotaRows(rota.events, { codes: codes });
    assert.deepEqual(plain(g.header), ['Name', 'Mon 4 Jan', 'Tue 5 Jan', 'Wed 6 Jan', 'Thu 7 Jan', 'Fri 8 Jan', 'Sat 9 Jan', 'Sun 10 Jan', 'Hours']);
    assert.deepEqual(Array.from(g.days, U.isoDate), ['2027-01-04', '2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-09', '2027-01-10']);
    const row = function (name) { const r = g.rows.filter(function (x) { return x.name === name; })[0]; return Array.from(r.cells).concat([r.minutes / 60]); };
    assert.deepEqual(row('Priya Shah'), ['E', 'E', '', 'M', 'L', 'E', '', 40]);
    assert.deepEqual(row('Tom Okafor'), ['L', 'L', 'M', '', 'E', 'L', '10:00-16:00', 46]);
    assert.deepEqual(row('Mei Lin Tan'), ['M', '', 'E', 'E', '12:00-20:00', 'M', '', 40]);
    assert.deepEqual(row('Callum Reid'), ['', 'M', 'L', 'L', '', '07:00-11:00, 16:00-20:00', 'M', 40]);
    assert.deepEqual(row('Aisha Begum'), ['Holiday', 'Holiday', 'Holiday', 'Holiday', 'Holiday', '', '', 0]);
    assert.deepEqual(row('Ellie Hart'), ['', 'L', 'L', '', 'M', 'L', '', 32], 'the unknown ST made no entry');
    assert.deepEqual(row('Ruth Adeyemi'), ['08:00-16:00', '08:00-16:00', '08:00-16:00', '', '08:00-16:00', '', '', 32]);
    assert.deepEqual(Array.from(g.rows, function (x) { return x.name; }), ['Priya Shah', 'Tom Okafor', 'Mei Lin Tan', 'Callum Reid', 'Aisha Begum', 'Jakub Novak', 'Ellie Hart', 'Sam Wright', 'Ruth Adeyemi']);
  });

  it('writes times instead of a code once the times have been changed, and adds codes given later', function () {
    const st = M.session.newState(TODAY);
    M.session.sourcesFromFile(st, 'rota.xlsx', sample('rota-w-c-4-jan-2027.xlsx')).forEach(function (s) { st.sources.push(s); });
    M.session.setCode(st, 's1', 'ST', { start: 360, end: 840, label: 'Stocktake' });
    let b = M.session.build(st);
    M.session.editEvent(st, b, b.events.filter(function (e) { return e.calendar === 'Tom Okafor' && e.day === D(2027, 1, 4); })[0].id, { start: 840, end: 1260 });
    b = M.session.build(st);
    const g = O.rotaRows(b.events, { codes: b.per.s1.codes });
    const row = function (name) { const r = g.rows.filter(function (x) { return x.name === name; })[0]; return Array.from(r.cells).concat([r.minutes / 60]); };
    assert.deepEqual(row('Tom Okafor'), ['14:00-21:00', 'L', 'M', '', 'E', 'L', '10:00-16:00', 45]);
    assert.deepEqual(row('Ellie Hart'), ['', 'L', 'L', 'ST', 'M', 'L', '', 40]);
    const sheet = O.rotaSheet(b.events, { codes: b.per.s1.codes });
    assert.deepEqual(plain(sheet.rows.slice(-5)), [[], ['E = Early, 07:00-15:00'], ['M = Middle, 10:00-18:00'], ['L = Late, 14:00-22:00'], ['ST = Stocktake, 06:00-14:00']]);
  });

  it('keeps a night code only where the night really runs to the next morning', function () {
    const nights = [ev({ day: D(2027, 1, 4), start: 1320, end: 1860, code: 'N', calendar: 'Nia' }), ev({ day: D(2027, 1, 5), start: 1320, end: 1800, code: 'N', calendar: 'Nia' })];
    assert.deepEqual(plain(O.rotaRows(nights, { codes: { N: { start: 1320, end: 1860, label: 'Night' } } }).rows[0].cells), ['N', '22:00-06:00']);
  });

  it('chooses the people, the days and at most five weeks', function () {
    const g = O.rotaRows(rota.events, { codes: codes, calendars: ['Sam Wright', 'Priya Shah'], from: D(2027, 1, 8), to: D(2027, 1, 9) });
    assert.deepEqual(plain(g.header), ['Name', 'Fri 8 Jan', 'Sat 9 Jan', 'Hours']);
    assert.deepEqual(Array.from(g.rows, function (x) { return x.name + ' ' + Array.from(x.cells).join(',') + ' ' + x.minutes; }), ['Sam Wright 16:00-21:00,09:00-17:00 780', 'Priya Shah L,E 960']);
    assert.equal(O.rotaRows(rota.events, { from: D(2027, 1, 1), to: D(2027, 3, 1) }).days.length, 35);
    assert.deepEqual(plain(O.rotaRows([], {})), { header: [], rows: [], days: [] });
    assert.equal(O.rotaRows([Object.assign({}, priya[0], { status: 'CANCELLED' })], {}).rows.length, 0);
  });

  it('makes a sheet with a title, the grid, the hours and the key under it', function () {
    const sheet = O.rotaSheet(rota.events, { codes: codes, title: 'Bramblewick Sweets: staff rota' });
    assert.equal(sheet.name, 'Rota');
    assert.deepEqual(plain(sheet.rows[0]), ['Bramblewick Sweets: staff rota']);
    assert.deepEqual(plain(sheet.rows[1]), ['Name', 'Mon 4 Jan', 'Tue 5 Jan', 'Wed 6 Jan', 'Thu 7 Jan', 'Fri 8 Jan', 'Sat 9 Jan', 'Sun 10 Jan', 'Hours']);
    assert.deepEqual(plain(sheet.rows[2]), ['Priya Shah', 'E', 'E', '', 'M', 'L', 'E', '', 40]);
    assert.deepEqual(plain(sheet.rows.slice(11)), [[], ['E = Early, 07:00-15:00'], ['M = Middle, 10:00-18:00'], ['L = Late, 14:00-22:00']]);
    assert.deepEqual(plain(sheet.types), ['text', 'text', 'text', 'text', 'text', 'text', 'text', 'text', 'number']);
    assert.deepEqual(plain(sheet.widths), [20, 13, 13, 13, 13, 13, 13, 13, 8]);
    assert.equal(O.rotaSheet(rota.events, {}).rows[0][0], 'Name', 'no title, no key');
    assert.equal(O.rotaSheet(rota.events, { codes: { X: { off: true } } }).rows.length, 10, 'a day-off code has no times to list');
  });

  it('writes a workbook that reads back as the same 44 entries', function () {
    const bytes = O.toXLSX([O.rotaSheet(rota.events, { codes: codes, title: 'Bramblewick Sweets: staff rota' })]);
    const back = M.sheets.readXLSX(M.zip.readZip(bytes))[0];
    assert.equal(back.rows[2][8].kind, 'number');
    assert.equal(back.rows[2][8].num, 40);
    const st = M.session.newState(TODAY);
    M.session.sourcesFromFile(st, 'rota-checked.xlsx', bytes).forEach(function (s) { st.sources.push(s); });
    const b = M.session.build(st);
    assert.deepEqual(lines(b.events).sort(), lines(rota.events).sort());
    assert.deepEqual(findingTypes(b.findings), ['short-rest'], 'only Priya\u2019s rest gap; the unknown code is gone');
  });
});

describe('output: messages to send', function () {
  it('writes Priya\u2019s shifts with her total hours', function () {
    assert.equal(O.personMessage('Priya Shah', priya), 'Hi Priya, here are your shifts for Mon 4 Jan to Sat 9 Jan:\n' +
      'Mon 4 Jan  07:00\u201315:00  Early shift\nTue 5 Jan  07:00\u201315:00  Early shift\nThu 7 Jan  10:00\u201318:00  Middle shift\n' +
      'Fri 8 Jan  14:00\u201322:00  Late shift\nSat 9 Jan  07:00\u201315:00  Early shift\n5 shifts, 40 hours in all.\n' +
      'The attached calendar file adds them to your phone: open it and choose Add All.');
  });

  it('writes Aisha\u2019s holiday as dates, all day', function () {
    const m = O.personMessage('Aisha Begum', aisha).split('\n');
    assert.equal(m[0], 'Hi Aisha, here are your dates for Mon 4 Jan to Fri 8 Jan:');
    assert.equal(m[1], 'Mon 4 Jan  all day  Holiday');
    assert.equal(m.length, 7);
  });

  it('writes a team\u2019s fixtures without a first name, with places and TBC', function () {
    const fx = buildSamples(['fixtures-2nd-xv-pasted.txt']).events.filter(function (e) { return e.kind === 'fixture'; });
    const m = O.personMessage('Fenwick Vale RFC 2nd XV', fx, { label: 'the spring', fileNote: false }).split('\n');
    assert.equal(m[0], 'Here are the fixtures for the spring:');
    assert.equal(m[2], 'Sat 16 Jan  14:00\u201316:00  v Saltdean Vikings (A) (Longhill Fields)');
    assert.equal(m[3], 'Sat 23 Jan  time TBC  Cup round 3 v Ditchling Rovers (A)');
    assert.equal(m.length, 11);
  });

  it('writes nothing for someone with nothing to send', function () {
    assert.equal(O.personMessage('Priya Shah', []), '');
    assert.equal(O.personMessage('Priya Shah', [Object.assign({}, priya[0], { status: 'CANCELLED' })]), '');
  });

  it('says "it" for a single event and leaves cancelled ones out', function () {
    const m = O.personMessage('Tom Okafor', [priya[0], Object.assign({}, priya[1], { status: 'CANCELLED' })]);
    assert.match(m, /^Hi Tom, here are your shifts for Mon 4 Jan:\n/);
    assert.match(m, /1 shift, 8 hours in all\.\nThe attached calendar file adds it to your phone/);
  });

  it('only uses a first name for a person', function () {
    assert.deepEqual(['Priya Shah', 'Mei Lin Tan', 'Sam', 'Fenwick Vale RFC 2nd XV', 'Row 4', 'Not assigned', 'U12s', 'Calendar', 'Ladies 1st XI', 'Timetable'].map(O.firstName),
      ['Priya', 'Mei', 'Sam', '', '', '', '', '', '', '']);
  });

  it('gives no greeting to a calendar that names a group, a place or a number', function () {
    const none = ['Hove Choral Society', 'Brighton Rock Choir', 'Social Committee', 'Office calendar', 'Shop rota', 'St Mary School', 'Hove Park FC', 'Fenwick Vale RFC',
      'Work', 'Room 101', 'Year 9', 'Under 14s', 'Vets', 'Sunday League', 'Village Church', 'Book Group', 'Student Union', 'Fixtures', 'Hawks Squad'];
    none.forEach(function (n) { assert.equal(O.firstName(n), '', n); });
  });

  it('gives no greeting to a name of more than three words', function () {
    assert.equal(O.firstName('Mary Ann de la Cruz'), '');
    assert.equal(O.firstName('Ana Maria Lopez'), 'Ana');
  });

  it('still greets people with accents and hyphens in their names', function () {
    assert.deepEqual(['Zo\u00eb Hart', 'Jo Smith-Jones', 'Ruth Adeyemi', 'Callum'].map(O.firstName), ['Zo\u00eb', 'Jo', 'Ruth', 'Callum']);
  });
});
