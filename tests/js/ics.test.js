// Calendar files in (src/model/50-ics.js): unfolding and parameters, the
// quoted-printable text of old vCalendar files, dates and durations, RRULE and
// the vCalendar 1.0 rule syntax, repeat expansion (checked against Python's
// dateutil when it is installed), EXDATE, RDATE, moved and cancelled
// occurrences, Windows zone names and zones defined only in the file, UTC and
// floating times, Outlook's midnight-to-midnight all-day events, and the
// clock-change days of 2027. The Outlook sample is also expanded by the Python
// icalendar and recurring_ical_events packages, when present, and compared.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { M, U, D, TODAY, plain, text, python, SAMPLES } = require('./helpers.js');

const I = M.ics;
const L = 'Europe/London';
const cal = function (body, head) { return 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\n' + (head || '') + body.join('\r\n') + '\r\nEND:VCALENDAR\r\n'; };
const vevent = function (lines) { return ['BEGIN:VEVENT'].concat(lines, ['END:VEVENT']).join('\r\n'); };
function read(t, opts) { return I.icsToEvents(t, Object.assign({ tz: L, ref: TODAY }, opts || {}), 's1'); }
function when(e) { return U.isoDate(e.day) + ' ' + (e.allDay ? 'all day' : U.hm(e.start) + '-' + U.hm(e.end) + (e.endDay > e.day ? '+1' : '')); }
function whens(r) { return Array.from(r.events, when); }
function utc(ms) { return new Date(ms).toISOString().slice(0, 16); }

describe('ics: reading the file', function () {
  it('unfolds long lines and splits parameters, honouring quotes', function () {
    const c = I.parseICS('\ufeffBEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:Long\n  line\n\tfolded\nDESCRIPTION;LANGUAGE=en-GB:a\\, b\\; c\\nd \\\\ e\n' +
      'X-THING;PARAM="a:b;c";OTHER=x:value:with:colons\nATTENDEE;CN="Shah, Priya":mailto:p@example.invalid\nno colon here\nBEGIN:VALARM\nTRIGGER:-PT15M\nEND:VALARM\nEND:VEVENT\nEND:VCALENDAR');
    assert.equal(c.length, 1);
    const ve = c[0].children[0];
    assert.equal(ve.type, 'VEVENT');
    assert.deepEqual(Array.from(ve.props, function (p) { return p.name; }), ['SUMMARY', 'DESCRIPTION', 'X-THING', 'ATTENDEE']);
    assert.equal(ve.props[0].value, 'Long linefolded', 'one leading space or tab is removed per fold');
    assert.deepEqual(plain(ve.props[1].params), { LANGUAGE: 'en-GB' });
    assert.deepEqual(plain(ve.props[2].params), { PARAM: 'a:b;c', OTHER: 'x' });
    assert.equal(ve.props[2].value, 'value:with:colons');
    assert.equal(ve.props[3].params.CN, 'Shah, Priya');
    assert.equal(ve.children[0].type, 'VALARM');
  });

  it('undoes iCalendar text escapes', function () {
    assert.equal(I.unescapeText('a\\, b\\; c\\nd\\Ne \\\\ f'), 'a, b; c\nd\ne \\ f');
  });

  it('reads more than one calendar in a file, and refuses a file with none', function () {
    assert.equal(I.parseICS(cal([]) + cal([])).length, 2);
    assert.throws(function () { I.parseICS('BEGIN:VEVENT\r\nEND:VEVENT\r\n'); }, /no BEGIN:VCALENDAR/);
    assert.throws(function () { I.parseICS('hello'); }, /not a calendar file/);
  });

  it('decodes quoted-printable text, joining soft line breaks', function () {
    const c = I.parseICS(text('awkward/old-phone-export.vcs'))[0];
    const [dentist, five] = c.children;
    assert.equal(dentist.props[0].value, 'Dentist \u2013 check-up');
    assert.equal(dentist.props[0].params.CHARSET, 'UTF-8');
    assert.equal(five.props[4].name, 'LOCATION');
    assert.equal(five.props[4].value, 'Goldstone Sports Centre, court 3');
    const bare = I.parseICS('BEGIN:VCALENDAR\r\nVERSION:1.0\r\nBEGIN:VEVENT\r\nSUMMARY;QUOTED-PRINTABLE:Caf=C3=A9 =3D good\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n')[0];
    assert.equal(bare.children[0].props[0].value, 'Caf\u00e9 = good');
  });

  it('reads iCalendar dates and date-times', function () {
    assert.deepEqual(plain(I.parseICSDate('20270104')), { day: D(2027, 1, 4), min: null, utc: false });
    assert.deepEqual(plain(I.parseICSDate('20270104T070000')), { day: D(2027, 1, 4), min: 420, utc: false });
    assert.deepEqual(plain(I.parseICSDate('20270104T070000Z')), { day: D(2027, 1, 4), min: 420, utc: true });
    assert.deepEqual(plain(I.parseICSDate(' 20270104T0730 ')), { day: D(2027, 1, 4), min: 450, utc: false });
    assert.equal(I.parseICSDate('20270230'), null);
    assert.equal(I.parseICSDate('2027-01-04'), null);
    assert.equal(I.parseICSDate(''), null);
  });

  it('reads durations', function () {
    const want = { 'PT1H30M': 90, 'PT45M': 45, 'P1D': 1440, 'P1W': 10080, '-PT15M': -15, 'P1DT2H': 1560, 'PT90S': 1, 'PT0S': 0, '+PT2H': 120 };
    Object.keys(want).forEach(function (v) { assert.equal(I.parseICSDuration(v), want[v], v); });
    assert.equal(I.parseICSDuration('junk'), null);
    assert.equal(I.parseICSDuration('1H'), null);
  });
});

describe('ics: repeat rules', function () {
  it('parses RRULE parts', function () {
    const r = plain(I.parseRRule('FREQ=MONTHLY;INTERVAL=2;BYDAY=1MO,-1FR,+2TU,we;BYMONTHDAY=1,-1;BYSETPOS=-1;BYMONTH=3,10;COUNT=5;WKST=su;UNTIL=20271231'));
    assert.equal(r.FREQ, 'MONTHLY');
    assert.equal(r.INTERVAL, 2);
    assert.deepEqual(r.BYDAY, [{ n: 1, wd: 0 }, { n: -1, wd: 4 }, { n: 2, wd: 1 }, { n: 0, wd: 2 }]);
    assert.deepEqual(r.BYMONTHDAY, [1, -1]);
    assert.deepEqual(r.BYSETPOS, [-1]);
    assert.deepEqual(r.BYMONTH, [3, 10]);
    assert.equal(r.COUNT, 5);
    assert.equal(r.WKST, 'SU');
    assert.deepEqual(r.UNTIL, { day: D(2027, 12, 31), min: null, utc: false });
    assert.equal(I.parseRRule('FREQ=DAILY').INTERVAL, 1);
    assert.equal(I.parseRRule('FREQ=DAILY;INTERVAL=0').INTERVAL, 1);
    assert.deepEqual(plain(I.parseRRule('FREQ=DAILY;COUNT=abc;INTERVAL=2x;BYMONTHDAY=1,x,-1,+2')), { FREQ: 'DAILY', BYMONTHDAY: [1, -1, 2], INTERVAL: 1 }, 'numbers that are not whole numbers are ignored');
    assert.deepEqual(plain(I.parseRRule('FREQ=WEEKLY;UNTIL=20270301T120000Z').UNTIL), { day: D(2027, 3, 1), min: 720, utc: true });
  });

  it('parses vCalendar 1.0 rules', function () {
    assert.deepEqual(plain(I.parseVCSRule('W1 MO TU #10')), { INTERVAL: 1, FREQ: 'WEEKLY', COUNT: 10, BYDAY: [{ n: 0, wd: 0 }, { n: 0, wd: 1 }] });
    assert.deepEqual(plain(I.parseVCSRule('D2 #0')), { INTERVAL: 2, FREQ: 'DAILY' }, '#0 means for ever');
    assert.deepEqual(plain(I.parseVCSRule('MD1 15 #5')), { INTERVAL: 1, FREQ: 'MONTHLY', COUNT: 5, BYMONTHDAY: [15] });
    assert.deepEqual(plain(I.parseVCSRule('YM1 6 20271231T000000Z')), { INTERVAL: 1, FREQ: 'YEARLY', UNTIL: { day: D(2027, 12, 31), min: 0, utc: true }, BYMONTH: [6] });
    assert.equal(I.parseVCSRule('W1 TU #4').COUNT, 4);
    assert.equal(I.parseVCSRule('FREQ=DAILY'), null);
  });

  it('keeps the ordinal of a vCalendar monthly-by-position rule', function () {
    assert.deepEqual(plain(I.parseVCSRule('MP1 1+ MO #3').BYDAY), [{ n: 1, wd: 0 }]);
    assert.deepEqual(plain(I.parseVCSRule('MP1 1- FR #3').BYDAY), [{ n: -1, wd: 4 }]);
    const days = Array.from(I.expandRule(I.parseVCSRule('MP1 1+ MO #3'), D(2027, 1, 4)).days, U.isoDate);
    assert.deepEqual(days, ['2027-01-04', '2027-02-01', '2027-03-01']);
  });

  function expand(rule, start, until, cap) { return Array.from(I.expandRule(I.parseRRule(rule), start, until, cap).days, U.isoDate); }

  it('expands daily rules with intervals, counts, end dates and filters', function () {
    assert.deepEqual(expand('FREQ=DAILY;COUNT=3', D(2027, 1, 4)), ['2027-01-04', '2027-01-05', '2027-01-06']);
    assert.deepEqual(expand('FREQ=DAILY;INTERVAL=3;COUNT=4', D(2027, 1, 4)), ['2027-01-04', '2027-01-07', '2027-01-10', '2027-01-13']);
    assert.deepEqual(expand('FREQ=DAILY;UNTIL=20270108', D(2027, 1, 4)), ['2027-01-04', '2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08']);
    assert.deepEqual(expand('FREQ=DAILY;BYDAY=SA,SU;COUNT=4', D(2027, 1, 9)), ['2027-01-09', '2027-01-10', '2027-01-16', '2027-01-17']);
  });

  it('expands weekly rules with intervals and lists of days', function () {
    assert.deepEqual(expand('FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;COUNT=6', D(2027, 1, 4)), ['2027-01-04', '2027-01-06', '2027-01-18', '2027-01-20', '2027-02-01', '2027-02-03']);
    assert.deepEqual(expand('FREQ=WEEKLY;COUNT=3', D(2027, 3, 22)), ['2027-03-22', '2027-03-29', '2027-04-05']);
    assert.deepEqual(expand('FREQ=WEEKLY;BYDAY=TU;UNTIL=20270126T100000Z', D(2027, 1, 5)), ['2027-01-05', '2027-01-12', '2027-01-19', '2027-01-26']);
  });

  it('expands monthly rules by day of the month, weekday ordinals and set positions', function () {
    assert.deepEqual(expand('FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=5', D(2027, 1, 31)), ['2027-01-31', '2027-02-28', '2027-03-31', '2027-04-30', '2027-05-31']);
    assert.deepEqual(expand('FREQ=MONTHLY;COUNT=5', D(2027, 1, 31)), ['2027-01-31', '2027-03-31', '2027-05-31', '2027-07-31', '2027-08-31'], 'months without a 31st are skipped');
    assert.deepEqual(expand('FREQ=MONTHLY;BYDAY=2TU;COUNT=3', D(2027, 1, 12)), ['2027-01-12', '2027-02-09', '2027-03-09']);
    assert.deepEqual(expand('FREQ=MONTHLY;BYDAY=-1FR;COUNT=4', D(2027, 1, 29)), ['2027-01-29', '2027-02-26', '2027-03-26', '2027-04-30']);
    assert.deepEqual(expand('FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=4', D(2027, 1, 29)), ['2027-01-29', '2027-02-26', '2027-03-31', '2027-04-30'], 'last working day');
    assert.deepEqual(expand('FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13;COUNT=3', D(2027, 8, 13)), ['2027-08-13', '2028-10-13', '2029-04-13'], 'Friday the 13th');
  });

  it('expands yearly rules, a leap day only in leap years', function () {
    assert.deepEqual(expand('FREQ=YEARLY;COUNT=3', D(2024, 2, 29)), ['2024-02-29', '2028-02-29', '2032-02-29']);
    assert.deepEqual(expand('FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU;COUNT=3', D(2027, 3, 28)), ['2027-03-28', '2028-03-26', '2029-03-25']);
    assert.deepEqual(expand('FREQ=YEARLY;BYYEARDAY=1,-1;COUNT=4', D(2027, 1, 1)), ['2027-01-01', '2027-12-31', '2028-01-01', '2028-12-31']);
  });

  it('counts occurrences from the start but returns only those from the window on', function () {
    const e = I.expandRule(I.parseRRule('FREQ=WEEKLY'), D(2020, 1, 6), D(2027, 1, 31), 2000, D(2027, 1, 1));
    assert.deepEqual(Array.from(e.days, U.isoDate), ['2027-01-04', '2027-01-11', '2027-01-18', '2027-01-25']);
    assert.equal(e.capped, true, 'an endless rule that reaches the window end is cut off');
    assert.deepEqual(Array.from(I.expandRule(I.parseRRule('FREQ=WEEKLY;COUNT=3'), D(2020, 1, 6), null, 2000, D(2027, 1, 1)).days), [], 'a rule that ended long ago gives nothing');
    assert.equal(I.expandRule(I.parseRRule('FREQ=WEEKLY;COUNT=500'), D(2020, 1, 6), D(2027, 1, 31), 2000, D(2027, 1, 1)).capped, false, 'a rule with a count has an end');
    assert.equal(I.expandRule(I.parseRRule('FREQ=WEEKLY;UNTIL=20300101'), D(2020, 1, 6), D(2027, 1, 31), 2000, D(2027, 1, 1)).capped, false, 'so does one with an end date');
    const counted = Array.from(I.expandRule(I.parseRRule('FREQ=DAILY;COUNT=10'), D(2027, 1, 1), null, 2000, D(2027, 1, 8)).days, U.isoDate);
    assert.deepEqual(counted, ['2027-01-08', '2027-01-09', '2027-01-10'], 'the count includes the days before the window');
  });

  it('stops at the window and at the cap, and says when it was capped', function () {
    assert.equal(I.expandRule(I.parseRRule('FREQ=WEEKLY'), D(2027, 1, 4), D(2027, 2, 1)).days.length, 5);
    const capped = I.expandRule(I.parseRRule('FREQ=DAILY'), D(2027, 1, 4), null, 10);
    assert.equal(capped.days.length, 10);
    assert.equal(capped.capped, true);
    assert.equal(I.expandRule(I.parseRRule('FREQ=DAILY;COUNT=3'), D(2027, 1, 4)).capped, false);
  });

  it('counts the first event towards COUNT even when it does not fit the rule', function () {
    assert.deepEqual(expand('FREQ=WEEKLY;BYDAY=TU;COUNT=3', D(2027, 1, 4)), ['2027-01-04', '2027-01-05', '2027-01-12']);
  });

  it('expands rules exactly as Python\u2019s dateutil does', function (t) {
    const rules = [['20270104', 'FREQ=DAILY;COUNT=10'], ['20270104', 'FREQ=DAILY;INTERVAL=3;COUNT=8'], ['20270104', 'FREQ=DAILY;BYDAY=MO,WE,FR;COUNT=12'],
      ['20270201', 'FREQ=DAILY;BYMONTH=2;COUNT=10'], ['20270120', 'FREQ=DAILY;UNTIL=20270201'], ['20270101', 'FREQ=DAILY;BYMONTHDAY=1,15;COUNT=6'],
      ['20270105', 'FREQ=WEEKLY;COUNT=10'], ['20270104', 'FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;COUNT=9'], ['20270105', 'FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20270302'],
      ['20270109', 'FREQ=WEEKLY;INTERVAL=3;BYDAY=SA;COUNT=6'], ['20270103', 'FREQ=WEEKLY;WKST=SU;INTERVAL=2;BYDAY=SU,TU;COUNT=8'], ['20270104', 'FREQ=WEEKLY;BYDAY=MO;UNTIL=20270301'],
      ['20270131', 'FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=13'], ['20270131', 'FREQ=MONTHLY;COUNT=12'], ['20270131', 'FREQ=MONTHLY;BYMONTHDAY=31;COUNT=7'],
      ['20270112', 'FREQ=MONTHLY;BYDAY=2TU;COUNT=12'], ['20270129', 'FREQ=MONTHLY;BYDAY=-1FR;COUNT=12'], ['20270129', 'FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=12'],
      ['20270101', 'FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=1,-1;COUNT=8'], ['20270813', 'FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13;COUNT=4'],
      ['20270101', 'FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=1,15;COUNT=10'], ['20270104', 'FREQ=MONTHLY;BYDAY=1MO,3MO;COUNT=8'], ['20270115', 'FREQ=MONTHLY;BYMONTHDAY=15,-15;COUNT=8'],
      ['20280229', 'FREQ=YEARLY;COUNT=5'], ['20270328', 'FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU;COUNT=6'], ['20271125', 'FREQ=YEARLY;BYMONTH=11;BYDAY=4TH;COUNT=5'],
      ['20270615', 'FREQ=YEARLY;INTERVAL=2;COUNT=4'], ['20270101', 'FREQ=YEARLY;BYYEARDAY=1,-1;COUNT=6'], ['20270101', 'FREQ=YEARLY;BYMONTH=1,7;BYMONTHDAY=1;COUNT=6']];
    const script = 'import json, sys\nfrom datetime import date, datetime\nfrom dateutil.rrule import rrulestr\nout = []\n' +
      'for start, rule in json.loads(sys.argv[1]):\n    days = []\n    for d in rrulestr(rule, dtstart=datetime.strptime(start, "%Y%m%d")):\n' +
      '        if d.date() > date(2031, 12, 31) or len(days) >= 60: break\n        days.append(d.strftime("%Y-%m-%d"))\n    out.append(days)\nprint(json.dumps(out))';
    const py = python(script, [JSON.stringify(rules)]);
    if (!py.ok) { t.skip('python3 with dateutil is not available: ' + py.err.slice(0, 80)); return; }
    const want = JSON.parse(py.out);
    rules.forEach(function (r, i) {
      assert.deepEqual(expand(r[1], I.parseICSDate(r[0]).day, D(2031, 12, 31), 60), want[i], r[1] + ' from ' + r[0]);
    });
  });
});

describe('ics: the Outlook export', function () {
  const r = read(text('outlook-calendar-export.ics'));
  const titled = function (t) { return r.events.filter(function (e) { return e.title === t; }); };

  it('makes 26 events in the calendar named in the file', function () {
    assert.equal(r.events.length, 26);
    assert.deepEqual(plain(r.calendarNames), ['Work calendar']);
    assert.ok(r.events.every(function (e) { return e.calendar === 'Work calendar' && e.kind === 'imported'; }));
    assert.deepEqual(plain(r.issues), []);
  });

  it('expands the weekly check-in, leaves out 16 February and moves 26 January', function () {
    const weekly = titled('Coombe Cycles: weekly check-in');
    assert.deepEqual(Array.from(weekly, when), ['2027-01-05 10:00-10:30', '2027-01-12 10:00-10:30', '2027-01-19 10:00-10:30', '2027-02-02 10:00-10:30', '2027-02-09 10:00-10:30',
      '2027-02-23 10:00-10:30', '2027-03-02 10:00-10:30', '2027-03-09 10:00-10:30', '2027-03-16 10:00-10:30', '2027-03-23 10:00-10:30']);
    const moved = titled('Coombe Cycles: weekly check-in (moved)');
    assert.equal(moved.length, 1);
    assert.equal(when(moved[0]), '2027-01-28 15:00-16:00');
    assert.equal(moved[0].moved, true);
    assert.equal(moved[0].location, 'Coombe Cycles, Station Road');
    assert.equal(moved[0].seq, 3);
    assert.equal(moved[0].key, 'uid:040000008200E00074C5B7101A82E0080000000010A5D1B4C2E3DA01000000000000000010000000A1B2C3D4E5F60718293A4B5C6D7E8F90|2027-01-26');
  });

  it('keeps each occurrence\u2019s own ID, sequence, place, category and unescaped notes', function () {
    const first = titled('Coombe Cycles: weekly check-in')[0];
    assert.match(first.uid, /^040000008200E0007.*\|2027-01-05$/);
    assert.equal(first.seq, 2);
    assert.equal(first.location, 'Microsoft Teams Meeting');
    assert.equal(first.category, 'Coombe Cycles');
    assert.equal(first.notes, 'Weekly progress call. Agenda: stock levels, the spring range, delivery dates and anything the shop floor has raised since last week. Notes go in the shared folder.');
    assert.equal(titled('Fernside Caf\u00e9: menu costing workshop')[0].key, 'uid:fernside-0@example.invalid');
  });

  it('reads the workshops in the Windows time zone and the admin blocks in UTC with durations', function () {
    assert.deepEqual(Array.from(titled('Fernside Caf\u00e9: menu costing workshop'), when), ['2027-01-07 09:30-12:30', '2027-01-21 13:00-15:30', '2027-02-04 09:30-13:00', '2027-02-25 10:00-12:00']);
    const admin = titled('Invoicing and admin');
    assert.deepEqual(Array.from(admin, function (e) { return M.checks.realMinutes(e, L); }), [45, 90, 45, 45, 60, 90, 60, 90]);
    assert.ok(admin.every(function (e) { return U.hm(e.start) === '16:00' && U.weekday(e.day) === 0; }));
  });

  it('keeps the cancelled visit as cancelled and makes the Outlook all-day event all day', function () {
    assert.equal(titled('Fernside Caf\u00e9: supplier visit')[0].status, 'CANCELLED');
    const ooo = titled('Out of office')[0];
    assert.equal(ooo.allDay, true);
    assert.equal(ooo.day, D(2027, 2, 15));
    assert.equal(ooo.endDay, D(2027, 2, 17), 'two days, the end exclusive');
    assert.equal(ooo.transp, 'TRANSPARENT');
  });

  it('agrees with Python\u2019s icalendar and recurring_ical_events', function (t) {
    const script = 'import sys, json, datetime\nimport icalendar, recurring_ical_events\nfrom zoneinfo import ZoneInfo\nL = ZoneInfo("Europe/London")\n' +
      'cal = icalendar.Calendar.from_ical(open(sys.argv[1], "rb").read())\nout = []\n' +
      'for ev in recurring_ical_events.of(cal).between(datetime.date(2026, 1, 1), datetime.date(2030, 1, 1)):\n' +
      '    if str(ev.get("STATUS", "")).upper() == "CANCELLED": continue\n    s = ev["DTSTART"].dt\n    e = ev["DTEND"].dt if "DTEND" in ev else s + ev["DURATION"].dt\n' +
      '    if isinstance(s, datetime.datetime):\n        s = (s if s.tzinfo else s.replace(tzinfo=L)).astimezone(L); e = (e if e.tzinfo else e.replace(tzinfo=L)).astimezone(L)\n' +
      '        out.append([str(ev["SUMMARY"]), s.strftime("%Y-%m-%d %H:%M"), int((e - s).total_seconds() // 60)])\n' +
      '    else:\n        out.append([str(ev["SUMMARY"]), s.isoformat(), (e - s).days * 1440])\nout.sort()\nprint(json.dumps(out))';
    const py = python(script, [path.join(SAMPLES, 'outlook-calendar-export.ics')]);
    if (!py.ok) { t.skip('python3 with icalendar and recurring_ical_events is not available: ' + py.err.slice(0, 80)); return; }
    const want = JSON.parse(py.out);
    const ours = r.events.filter(function (e) { return e.status !== 'CANCELLED'; }).map(function (e) {
      if (e.allDay && e.title === 'Out of office') return [e.title, U.isoDate(e.day) + ' 00:00', (e.endDay - e.day) * 1440];
      return [e.title, U.isoDate(e.day) + ' ' + U.hm(e.start), M.checks.realMinutes(e, L)];
    }).sort(function (a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0; });
    assert.equal(ours.length, want.length);
    assert.deepEqual(plain(ours), want);
  });
});

describe('ics: the old phone\u2019s vCalendar file', function () {
  const r = read(text('awkward/old-phone-export.vcs'), { defaultCalendarName: 'Old phone' });

  it('reads the quoted-printable title and the four weekly five-a-side games', function () {
    assert.deepEqual(whens(r), ['2027-01-19 09:15-09:45', '2027-01-05 19:00-20:00', '2027-01-12 19:00-20:00', '2027-01-19 19:00-20:00', '2027-01-26 19:00-20:00']);
    assert.equal(r.events[0].title, 'Dentist \u2013 check-up', 'the title keeps its en dash');
    assert.equal(r.events[1].location, 'Goldstone Sports Centre, court 3');
    assert.ok(r.events.every(function (e) { return e.calendar === 'Old phone'; }));
    assert.match(r.events[0].key, /^uid:no-uid-[0-9a-z]{13}$/, 'an event with no UID gets a stable made-up one');
    assert.equal(r.events[0].key, read(text('awkward/old-phone-export.vcs')).events[0].key);
  });
});

describe('ics: time zones', function () {
  it('shows UTC times in London time either side of the clock change', function () {
    const r = read(cal([vevent(['UID:a', 'SUMMARY:Call', 'DTSTART:20270322T090000Z', 'DTEND:20270322T100000Z', 'RRULE:FREQ=WEEKLY;COUNT=3'])]));
    assert.deepEqual(whens(r), ['2027-03-22 09:00-10:00', '2027-03-29 10:00-11:00', '2027-04-05 10:00-11:00']);
  });

  it('keeps London wall times steady across the clock change', function () {
    const r = read(cal([vevent(['UID:b', 'SUMMARY:Call', 'DTSTART;TZID=Europe/London:20270322T090000', 'DTEND;TZID=Europe/London:20270322T100000', 'RRULE:FREQ=WEEKLY;COUNT=3'])]));
    assert.deepEqual(whens(r), ['2027-03-22 09:00-10:00', '2027-03-29 09:00-10:00', '2027-04-05 09:00-10:00']);
  });

  it('reads floating times in the chosen zone, or the file\u2019s own zone', function () {
    const body = [vevent(['UID:c', 'SUMMARY:Float', 'DTSTART:20270322T090000', 'DTEND:20270322T100000'])];
    const a = read(cal(body));
    assert.deepEqual(whens(a), ['2027-03-22 09:00-10:00']);
    assert.ok(a.floating > 0);
    assert.deepEqual(whens(read(cal(body, 'X-WR-TIMEZONE:America/New_York\r\n'))), ['2027-03-22 13:00-14:00']);
  });

  it('reads Windows zone names and Outlook\u2019s long zone labels', function () {
    const r = read(cal([vevent(['UID:w1', 'SUMMARY:Berlin', 'DTSTART;TZID=W. Europe Standard Time:20270115T090000', 'DTEND;TZID=W. Europe Standard Time:20270115T100000']),
      vevent(['UID:w2', 'SUMMARY:Pacific', 'DTSTART;TZID=Pacific Standard Time:20270115T090000', 'DTEND;TZID=Pacific Standard Time:20270115T100000']),
      vevent(['UID:w3', 'SUMMARY:London', 'DTSTART;TZID="(UTC+00:00) Dublin, Edinburgh, Lisbon, London":20270715T090000', 'DURATION:PT1H']),
      vevent(['UID:w4', 'SUMMARY:Singapore', 'DTSTART;TZID=Singapore Standard Time:20270115T090000', 'DURATION:PT1H'])]));
    assert.deepEqual(whens(r), ['2027-01-15 08:00-09:00', '2027-01-15 17:00-18:00', '2027-07-15 09:00-10:00', '2027-01-15 01:00-02:00']);
    assert.deepEqual(plain(r.issues), []);
  });

  it('matches UTC exceptions and end dates to a zone defined only in the file', function () {
    const zone = ['BEGIN:VTIMEZONE', 'TZID:My Zone', 'BEGIN:STANDARD', 'DTSTART:16010101T020000', 'TZOFFSETFROM:+0100', 'TZOFFSETTO:+0000', 'RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10',
      'END:STANDARD', 'BEGIN:DAYLIGHT', 'DTSTART:16010101T010000', 'TZOFFSETFROM:+0000', 'TZOFFSETTO:+0100', 'RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3', 'END:DAYLIGHT', 'END:VTIMEZONE'].join('\r\n') + '\r\n';
    const base = ['UID:z', 'SUMMARY:Early', 'DTSTART;TZID=My Zone:20270705T003000', 'DTEND;TZID=My Zone:20270705T013000'];
    const ex = read(cal([vevent(base.concat(['RRULE:FREQ=DAILY;COUNT=3', 'EXDATE:20270705T233000Z']))], zone));
    assert.deepEqual(whens(ex), ['2027-07-05 00:30-01:30', '2027-07-07 00:30-01:30'], '23:30 UTC on the 5th is 00:30 on the 6th in summer');
    const until = read(cal([vevent(base.concat(['RRULE:FREQ=DAILY;UNTIL=20270705T233000Z']))], zone));
    assert.deepEqual(whens(until), ['2027-07-05 00:30-01:30', '2027-07-06 00:30-01:30']);
  });

  it('uses a zone defined only in the file\u2019s VTIMEZONE', function () {
    const londonish = ['BEGIN:VTIMEZONE', 'TZID:My Custom Zone', 'BEGIN:STANDARD', 'DTSTART:16010101T020000', 'TZOFFSETFROM:+0100', 'TZOFFSETTO:+0000',
      'RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10', 'END:STANDARD', 'BEGIN:DAYLIGHT', 'DTSTART:16010101T010000', 'TZOFFSETFROM:+0000', 'TZOFFSETTO:+0100',
      'RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3', 'END:DAYLIGHT', 'END:VTIMEZONE'].join('\r\n') + '\r\n';
    const r = read(cal([vevent(['UID:h', 'SUMMARY:Winter', 'DTSTART;TZID=My Custom Zone:20270115T090000', 'DTEND;TZID=My Custom Zone:20270115T100000']),
      vevent(['UID:h2', 'SUMMARY:Summer', 'DTSTART;TZID=My Custom Zone:20270715T090000', 'DTEND;TZID=My Custom Zone:20270715T100000'])], londonish));
    assert.deepEqual(whens(r), ['2027-01-15 09:00-10:00', '2027-07-15 09:00-10:00']);
    const fixed = ['BEGIN:VTIMEZONE', 'TZID:Office Time', 'BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:+0800', 'TZOFFSETTO:+0800', 'END:STANDARD', 'END:VTIMEZONE'].join('\r\n') + '\r\n';
    assert.deepEqual(whens(read(cal([vevent(['UID:i', 'SUMMARY:SG', 'DTSTART;TZID=Office Time:20270715T090000', 'DTEND;TZID=Office Time:20270715T100000'])], fixed))), ['2027-07-15 02:00-03:00']);
  });

  it('reads an unknown zone in the chosen zone and says so', function () {
    const r = read(cal([vevent(['UID:j', 'SUMMARY:Unknown', 'DTSTART;TZID=Atlantis Time:20270115T090000', 'DTEND;TZID=Atlantis Time:20270115T100000'])]));
    assert.deepEqual(whens(r), ['2027-01-15 09:00-10:00']);
    assert.deepEqual(plain(r.issues), [{ type: 'unknown-zone', text: 'Atlantis Time' }]);
  });

  it('shows events in another chosen zone', function () {
    const r = read(cal([vevent(['UID:t', 'SUMMARY:Call', 'DTSTART;TZID=Europe/London:20270115T200000', 'DTEND;TZID=Europe/London:20270115T210000'])]), { tz: 'Asia/Singapore' });
    assert.deepEqual(whens(r), ['2027-01-16 04:00-05:00']);
  });

  it('reads a zone written in the wrong case and writes it properly', function () {
    assert.equal(I.resolveZoneName('europe/london'), 'Europe/London');
    assert.equal(I.resolveZoneName('AMERICA/NEW_YORK'), 'America/New_York');
  });

  it('does not stumble over a zone named like a built-in property', function () {
    const t = cal([vevent(['UID:p', 'SUMMARY:Odd', 'DTSTART;TZID=constructor:20270105T100000', 'DTEND;TZID=constructor:20270105T110000'])]);
    let r;
    assert.doesNotThrow(function () { r = read(t); });
    assert.deepEqual(whens(r), ['2027-01-05 10:00-11:00']);
    assert.deepEqual(plain(r.issues), [{ type: 'unknown-zone', text: 'constructor' }]);
    assert.equal(I.resolveZoneName('toString'), null);
    assert.equal(I.resolveZoneName('hasOwnProperty', {}), null);
  });

  it('resolves zone names behind a publisher prefix, three-part names included', function () {
    assert.equal(I.resolveZoneName('/softwarestudio.org/Olson_20011030_5/America/Argentina/Buenos_Aires'), 'America/Argentina/Buenos_Aires');
    assert.equal(I.resolveZoneName('/citadel.org/20190914_1/America/Indiana/Indianapolis'), 'America/Indiana/Indianapolis');
    assert.equal(I.resolveZoneName('America/Argentina/Buenos_Aires'), 'America/Argentina/Buenos_Aires');
    assert.equal(I.resolveZoneName('/mozilla.org/20050126_1/Europe/London'), 'Europe/London');
    const r = read(cal([vevent(['UID:ba', 'SUMMARY:Call', 'DTSTART;TZID=/softwarestudio.org/Olson_20011030_5/America/Argentina/Buenos_Aires:20270115T090000', 'DURATION:PT1H'])]));
    assert.deepEqual(whens(r), ['2027-01-15 12:00-13:00'], '09:00 in Buenos Aires (UTC-3) is noon in London in winter');
    assert.deepEqual(plain(r.issues), []);
  });

  it('resolves zone names', function () {
    assert.equal(I.resolveZoneName('GMT Standard Time'), 'Europe/London');
    assert.equal(I.resolveZoneName('"Europe/London"'), 'Europe/London');
    assert.equal(I.resolveZoneName('/mozilla.org/20050126_1/Europe/London'), 'Europe/London');
    assert.equal(I.resolveZoneName('(UTC+00:00) Dublin, Edinburgh, Lisbon, London'), 'Europe/London');
    assert.equal(I.resolveZoneName('(UTC+01:00) Brussels, Copenhagen, Madrid, Paris'), 'Europe/Paris');
    assert.equal(I.resolveZoneName('(UTC) Coordinated Universal Time'), 'UTC');
    assert.equal(I.resolveZoneName('W. Europe Standard Time'), 'Europe/Berlin');
    assert.equal(I.resolveZoneName('Eastern Standard Time'), 'America/New_York');
    assert.equal(I.resolveZoneName('Nowhere Standard Time'), null);
    assert.equal(I.resolveZoneName('Custom', { Custom: [] }), 'vtz:Custom');
    assert.equal(I.resolveZoneName(''), null);
    assert.equal(I.zoneOK('Europe/London'), true);
    assert.equal(I.zoneOK('Not/AZone'), false);
  });
});

describe('ics: repeats, exceptions and odd events', function () {
  it('applies EXDATE, RDATE, a cancelled occurrence and a moved one', function () {
    const r = read(cal([vevent(['UID:f', 'SUMMARY:Club', 'DTSTART;TZID=Europe/London:20270105T190000', 'DTEND;TZID=Europe/London:20270105T200000', 'RRULE:FREQ=WEEKLY;COUNT=5',
      'EXDATE;TZID=Europe/London:20270112T190000', 'RDATE;TZID=Europe/London:20270201T190000']),
    vevent(['UID:f', 'RECURRENCE-ID;TZID=Europe/London:20270119T190000', 'STATUS:CANCELLED', 'SUMMARY:Club', 'DTSTART;TZID=Europe/London:20270119T190000']),
    vevent(['UID:f', 'RECURRENCE-ID;TZID=Europe/London:20270126T190000', 'SUMMARY:Club (moved)', 'DTSTART;TZID=Europe/London:20270127T180000', 'DTEND;TZID=Europe/London:20270127T200000'])]));
    assert.deepEqual(Array.from(r.events, function (e) { return when(e) + ' ' + e.title; }), ['2027-01-05 19:00-20:00 Club', '2027-01-27 18:00-20:00 Club (moved)', '2027-02-01 19:00-20:00 Club', '2027-02-02 19:00-20:00 Club']);
    assert.equal(r.events[1].uid, 'f|2027-01-26', 'the moved occurrence keeps the ID of the day it replaced');
  });

  it('matches exceptions written in UTC to local occurrences', function () {
    const ex = read(cal([vevent(['UID:g', 'SUMMARY:Summer', 'DTSTART;TZID=Europe/London:20270705T090000', 'DTEND;TZID=Europe/London:20270705T100000', 'RRULE:FREQ=DAILY;COUNT=3', 'EXDATE:20270706T080000Z'])]));
    assert.deepEqual(whens(ex), ['2027-07-05 09:00-10:00', '2027-07-07 09:00-10:00']);
    const mv = read(cal([vevent(['UID:u', 'SUMMARY:Sync', 'DTSTART:20270104T100000Z', 'DTEND:20270104T110000Z', 'RRULE:FREQ=WEEKLY;COUNT=3']),
      vevent(['UID:u', 'RECURRENCE-ID:20270111T100000Z', 'SUMMARY:Sync moved', 'DTSTART:20270112T140000Z', 'DTEND:20270112T150000Z'])]));
    assert.deepEqual(Array.from(mv.events, function (e) { return when(e) + ' ' + e.title; }), ['2027-01-04 10:00-11:00 Sync', '2027-01-12 14:00-15:00 Sync moved', '2027-01-18 10:00-11:00 Sync']);
  });

  it('includes the UNTIL moment itself', function () {
    const r = read(cal([vevent(['UID:k', 'SUMMARY:Until', 'DTSTART;TZID=Europe/London:20270705T090000', 'DTEND;TZID=Europe/London:20270705T100000', 'RRULE:FREQ=DAILY;UNTIL=20270707T080000Z'])]));
    assert.equal(r.events.length, 3);
    const s = read(cal([vevent(['UID:k2', 'SUMMARY:Until', 'DTSTART;TZID=Europe/London:20270705T090000', 'DTEND;TZID=Europe/London:20270705T100000', 'RRULE:FREQ=DAILY;UNTIL=20270707T075900Z'])]));
    assert.equal(s.events.length, 2);
  });

  it('reads all-day events, with and without an end', function () {
    const r = read(cal([vevent(['UID:e', 'SUMMARY:Holiday', 'DTSTART;VALUE=DATE:20270104', 'DTEND;VALUE=DATE:20270107']), vevent(['UID:e2', 'SUMMARY:Day', 'DTSTART;VALUE=DATE:20270104']),
      vevent(['UID:e3', 'SUMMARY:Birthday', 'DTSTART;VALUE=DATE:19900315', 'RRULE:FREQ=YEARLY'])]));
    assert.deepEqual(Array.from(r.events.slice(0, 2), function (e) { return [e.allDay, U.isoDate(e.day), U.isoDate(e.endDay)]; }), [[true, '2027-01-04', '2027-01-07'], [true, '2027-01-04', '2027-01-05']]);
    const b = r.events.filter(function (e) { return e.title === 'Birthday'; });
    assert.deepEqual(Array.from(b, function (e) { return U.isoDate(e.day); }), ['2025-03-15', '2026-03-15', '2027-03-15', '2028-03-15', '2029-03-15'],
      'shown from two years before today to three years after');
  });

  it('reads DURATION, a missing end, a tentative status and HTML notes', function () {
    const r = read(cal([vevent(['UID:m', 'SUMMARY:Html', 'DTSTART:20270115T090000Z', 'STATUS:TENTATIVE', 'DESCRIPTION:<p>Hello <b>there</b></p>']),
      vevent(['UID:n', 'SUMMARY:Long', 'DTSTART:20270115T220000Z', 'DURATION:PT4H'])]));
    assert.equal(when(r.events[0]), '2027-01-15 09:00-09:00', 'no end means no length (RFC 5545)');
    assert.equal(r.events[0].tentative, true);
    assert.equal(r.events[0].status, 'TENTATIVE');
    assert.equal(r.events[0].notes, 'Hello there');
    assert.equal(when(r.events[1]), '2027-01-15 22:00-02:00+1');
  });

  it('reports events with no start or an unreadable one, and counts to-dos', function () {
    const r = read(cal([vevent(['UID:l', 'SUMMARY:No start']), vevent(['UID:l2', 'SUMMARY:Bad', 'DTSTART:soon']), 'BEGIN:VTODO\r\nSUMMARY:task\r\nEND:VTODO']));
    assert.equal(r.events.length, 0);
    assert.deepEqual(plain(r.issues), [{ type: 'unread', text: 'No start has no start' }, { type: 'unread', text: 'start "soon" could not be read' }, { type: 'todos', count: 1 }]);
  });

  it('keeps the key and calendar written by its own files', function () {
    const r = read(cal([vevent(['UID:abc@pencilled-in', 'SUMMARY:Early shift', 'DTSTART;TZID=Europe/London:20270104T070000', 'DTEND;TZID=Europe/London:20270104T150000',
      'X-PENCILLED-KEY:Priya Shah|2027-01-04|0', 'X-PENCILLED-CALENDAR:Priya Shah'])]));
    assert.equal(r.events[0].key, 'Priya Shah|2027-01-04|0');
    assert.equal(r.events[0].calendar, 'Priya Shah');
  });

  it('stops endless repeats about three years after today', function () {
    const r = read(cal([vevent(['UID:w', 'SUMMARY:Weekly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=WEEKLY'])]));
    assert.equal(r.events.length, 156);
    assert.ok(r.events[r.events.length - 1].day <= TODAY + 3 * 366);
    const win = read(cal([vevent(['UID:w', 'SUMMARY:Weekly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=WEEKLY'])]), { windowStart: D(2027, 2, 1), windowEnd: D(2027, 2, 28) });
    assert.deepEqual(Array.from(win.events, function (e) { return U.isoDate(e.day); }), ['2027-02-01', '2027-02-08', '2027-02-15', '2027-02-22']);
  });

  it('says when endless repeats were cut off, and only then', function () {
    const r = read(cal([vevent(['UID:w', 'SUMMARY:Weekly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=WEEKLY'])]));
    assert.deepEqual(plain(r.issues), [{ type: 'capped', count: 1 }]);
    const two = read(cal([vevent(['UID:w', 'SUMMARY:Weekly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=WEEKLY']), vevent(['UID:m', 'SUMMARY:Monthly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=MONTHLY'])]));
    assert.deepEqual(plain(two.issues), [{ type: 'capped', count: 2 }]);
    const f = M.checks.runChecks(two.events, [Object.assign({ sourceId: 's1' }, two.issues[0])], { tz: L, ref: TODAY, region: 'none' }).filter(function (x) { return x.type === 'capped'; })[0];
    assert.equal(f.title, 'Repeats with no end shown for three years');
    assert.equal(f.detail, '2 repeating events never stop, so they are shown from two years ago to three years ahead.');
    const ended = read(cal([vevent(['UID:w', 'SUMMARY:Weekly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=WEEKLY;COUNT=400'])]));
    assert.deepEqual(plain(ended.issues), []);
  });

  it('words the note for one endless repeat in the singular', function () {
    const r = read(cal([vevent(['UID:w', 'SUMMARY:Weekly', 'DTSTART:20270104T090000Z', 'RRULE:FREQ=WEEKLY'])]));
    const f = M.checks.runChecks(r.events, [Object.assign({ sourceId: 's1' }, r.issues[0])], { tz: L, ref: TODAY, region: 'none' }).filter(function (x) { return x.type === 'capped'; })[0];
    assert.equal(f.detail, 'One repeating event never stops, so it is shown from two years ago to three years ahead.');
  });

  it('still shows this year\u2019s occurrences of a daily event that began years ago', function () {
    const r = read(cal([vevent(['UID:n', 'SUMMARY:Standup', 'DTSTART:20200106T090000Z', 'DTEND:20200106T091500Z', 'RRULE:FREQ=DAILY'])]));
    assert.equal(r.events.filter(function (e) { return e.day >= D(2027, 1, 1) && e.day <= D(2027, 1, 31); }).length, 31);
  });
});

describe('ics: wall clock and UTC on the 2027 clock-change days', function () {
  const spring = D(2027, 3, 28), autumn = D(2027, 10, 31);

  it('converts ordinary London times both ways', function () {
    assert.equal(utc(I.wallToUtc(D(2027, 1, 15), 540, L)), '2027-01-15T09:00');
    assert.equal(utc(I.wallToUtc(D(2027, 7, 1), 720, L)), '2027-07-01T11:00');
    assert.deepEqual(plain(I.utcToWall(Date.UTC(2027, 6, 1, 11, 0), L)), { day: D(2027, 7, 1), min: 720 });
    assert.equal(I.offsetAt(Date.UTC(2027, 0, 15), L), 0);
    assert.equal(I.offsetAt(Date.UTC(2027, 6, 15), L), 60);
    assert.equal(I.offsetAt(Date.UTC(2027, 6, 15), 'UTC'), 0);
    assert.equal(I.offsetAt(Date.UTC(2027, 0, 15), 'Asia/Kolkata'), 330);
    assert.equal(utc(I.wallToUtc(D(2027, 1, 15), 540, 'UTC')), '2027-01-15T09:00');
  });

  it('knows the spring gap: 01:00 to 01:59 does not exist', function () {
    assert.equal(I.wallStatus(spring, 0, L), 'ok');
    assert.equal(I.wallStatus(spring, 60, L), 'missing');
    assert.equal(I.wallStatus(spring, 90, L), 'missing');
    assert.equal(I.wallStatus(spring, 119, L), 'missing');
    assert.equal(I.wallStatus(spring, 120, L), 'ok');
    assert.equal(utc(I.wallToUtc(spring, 120, L)), '2027-03-28T01:00');
    assert.equal(utc(I.wallToUtc(spring, 90, L)), '2027-03-28T01:30', 'a time in the gap uses the offset before it (RFC 5545)');
    assert.deepEqual(plain(I.utcToWall(Date.UTC(2027, 2, 28, 0, 59), L)), { day: spring, min: 59 });
    assert.deepEqual(plain(I.utcToWall(Date.UTC(2027, 2, 28, 1, 0), L)), { day: spring, min: 120 });
  });

  it('knows the autumn overlap: 01:00 to 01:59 happens twice', function () {
    assert.equal(I.wallStatus(autumn, 59, L), 'ok');
    assert.equal(I.wallStatus(autumn, 60, L), 'twice');
    assert.equal(I.wallStatus(autumn, 90, L), 'twice');
    assert.equal(I.wallStatus(autumn, 120, L), 'ok');
    assert.deepEqual(plain(I.utcToWall(Date.UTC(2027, 9, 31, 0, 30), L)), { day: autumn, min: 90 });
    assert.deepEqual(plain(I.utcToWall(Date.UTC(2027, 9, 31, 1, 30), L)), { day: autumn, min: 90 });
    assert.equal(utc(I.wallToUtc(autumn, 120, L)), '2027-10-31T02:00');
  });

  it('takes a doubled time as its first occurrence', function () {
    assert.equal(utc(I.wallToUtc(autumn, 90, L)), '2027-10-31T00:30');
    const r = read(cal([vevent(['UID:amb', 'SUMMARY:Night', 'DTSTART;TZID=Europe/London:20271031T013000', 'DTEND;TZID=Europe/London:20271031T030000'])]));
    assert.equal(M.checks.realMinutes(r.events[0], L), 150);
  });
});
