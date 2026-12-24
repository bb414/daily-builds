// ---------------------------------------------------------------------------
// The checks a careful person would make before sending a schedule round:
// days that don't match their dates, codes with no times, clashes, too little
// rest between shifts, the night the clocks change, bank holidays, copies, and
// years that look like typos. Each finding says what was decided and offers a
// fix where there is an obvious one.
// ---------------------------------------------------------------------------

function easterSunday(y) {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4;
  const f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31), day = ((h + l - 7 * m + 114) % 31) + 1;
  return dayNum(y, month, day);
}

const REGIONS = { 'england-wales': 'England and Wales', scotland: 'Scotland', 'northern-ireland': 'Northern Ireland', none: 'No bank holidays' };

// UK bank holidays by the usual rules, with the one-off changes of recent years.
function bankHolidays(y, region) {
  if (!region || region === 'none') return [];
  const out = [];
  const taken = {};
  function add(day, name) { out.push({ day: day, name: name }); taken[day] = true; }
  function fixed(m, d, name) {
    let day = dayNum(y, m, d);
    while (weekday(day) >= 5 || taken[day]) day++;
    add(day, name + (day !== dayNum(y, m, d) ? ' (substitute day)' : ''));
  }
  const easter = easterSunday(y);
  fixed(1, 1, 'New Year\u2019s Day');
  if (region === 'scotland') fixed(1, 2, '2nd January');
  if (region === 'northern-ireland') fixed(3, 17, 'St Patrick\u2019s Day');
  add(easter - 2, 'Good Friday');
  if (region !== 'scotland') add(easter + 1, 'Easter Monday');
  const special = {
    2020: { earlyMay: [dayNum(2020, 5, 8), 'Early May bank holiday (VE Day)'] },
    2022: { spring: [dayNum(2022, 6, 2), 'Spring bank holiday'], extra: [[dayNum(2022, 6, 3), 'Platinum Jubilee bank holiday'], [dayNum(2022, 9, 19), 'State Funeral of Queen Elizabeth II']] },
    2023: { extra: [[dayNum(2023, 5, 8), 'Bank holiday for the coronation of King Charles III']] }
  }[y] || {};
  if (special.earlyMay) add(special.earlyMay[0], special.earlyMay[1]); else add(nthWeekday(y, 5, 0, 1), 'Early May bank holiday');
  if (special.spring) add(special.spring[0], special.spring[1]); else add(nthWeekday(y, 5, 0, -1), 'Spring bank holiday');
  if (region === 'northern-ireland') fixed(7, 12, 'Battle of the Boyne (Orangemen\u2019s Day)');
  add(region === 'scotland' ? nthWeekday(y, 8, 0, 1) : nthWeekday(y, 8, 0, -1), 'Summer bank holiday');
  if (region === 'scotland') fixed(11, 30, 'St Andrew\u2019s Day');
  (special.extra || []).forEach(function (x) { add(x[0], x[1]); });
  // Christmas and Boxing Day substitutes
  const xmas = dayNum(y, 12, 25), boxing = dayNum(y, 12, 26);
  const subs = [];
  [xmas, boxing].forEach(function (d) { if (weekday(d) < 5) taken[d] = true; });
  [[xmas, 'Christmas Day'], [boxing, 'Boxing Day']].forEach(function (x) {
    if (weekday(x[0]) < 5) { add(x[0], x[1]); return; }
    let d = x[0];
    while (weekday(d) >= 5 || taken[d]) d++;
    add(d, x[1] + ' (substitute day)');
  });
  return out.sort(function (a, b) { return a.day - b.day; });
}

function bankHolidayMap(years, region) {
  const map = {};
  years.forEach(function (y) { bankHolidays(y, region).forEach(function (h) { map[h.day] = h.name; }); });
  return map;
}

// Clock changes in a zone during a year: [{ day, atMin (local), delta (+60 spring, -60 autumn) }]
function clockChanges(y, tz) {
  if (!tz || tz === 'UTC') return [];
  const out = [];
  let prevOff = offsetAt(Date.UTC(y, 0, 1), tz);
  for (let d = dayNum(y, 1, 1); d <= dayNum(y, 12, 31); d++) {
    const off = offsetAt((d + 1) * 86400000, tz);
    if (off !== prevOff) {
      // find the hour
      let lo = d * 86400000 - 86400000, hi = (d + 1) * 86400000;
      while (hi - lo > 60000) { const mid = Math.floor((lo + hi) / 2 / 60000) * 60000; if (offsetAt(mid, tz) === prevOff) lo = mid; else hi = mid; }
      const local = utcToWall(hi - 60000, tz);
      const before = { day: local.day, min: local.min + 1 };
      // a change at local midnight belongs to the day it starts
      out.push({ day: before.day + Math.floor(before.min / 1440), atMin: before.min % 1440, delta: off - prevOff, ms: hi });
      prevOff = off;
    }
  }
  return out;
}

function realMinutes(ev, tz) {
  if (ev.allDay || ev.end == null) return 0;
  const a = wallToUtc(ev.day, ev.start, tz), b = wallToUtc(ev.endDay, ev.end, tz);
  return Math.round((b - a) / 60000);
}

function findingId(type, extra) { return type + ':' + hashText(String(extra)); }

// "Priya" and "Priya Shah" are the same person; "Sam" and "Samira" are not.
function nameWords(s) {
  return lower(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[-.]/g, ' ').replace(/[^\p{L}\p{N} ]+/gu, '').replace(/\s+/g, ' ').trim();
}
function sameName(a, b) {
  const x = nameWords(a), y = nameWords(b);
  if (!x || !y) return false;
  if (x === y) return true;
  return x.indexOf(y + ' ') === 0 || y.indexOf(x + ' ') === 0;
}

// Everything that is yours: your own rows in rotas and lists with several people, and the whole of
// any schedule that is a calendar of its own (your timetable, your team's fixtures, a term card).
function myEvents(events, me) {
  if (!me) return [];
  const calsBySource = {};
  events.forEach(function (e) { const s = e.src ? e.src.sourceId : '?'; (calsBySource[s] = calsBySource[s] || new Set()).add(e.calendar); });
  return events.filter(function (e) {
    if (e.status === 'CANCELLED') return false;
    const s = e.src ? e.src.sourceId : '?';
    // entries added by hand belong to whoever they were added for
    return sameName(e.calendar, me) || (s !== 'added' && calsBySource[s].size === 1);
  });
}

function runChecks(events, extractionIssues, ctx) {
  // ctx: { tz, ref, restHours, region, sources: {id: name}, codesUsed }
  const out = [];
  const tz = ctx.tz || 'Europe/London';
  const byId = {};
  events.forEach(function (e) { byId[e.id] = e; });
  const srcName = function (id) { return (ctx.sources && ctx.sources[id]) || id; };
  // --- from reading -----------------------------------------------------------
  extractionIssues.forEach(function (it) {
    const sid = it.sourceId;
    if (it.type === 'unknown-code') {
      const people = Array.from(new Set(it.cells.map(function (c) { return c.calendar; })));
      out.push({ id: findingId('code', sid + it.code), type: 'unknown-code', level: 'fix', sourceId: sid, code: it.code,
        title: 'Code \u201c' + it.code + '\u201d has no times', detail: 'Used ' + plural(it.cells.length, 'time') + ' (' + people.slice(0, 4).join(', ') + (people.length > 4 ? ' and others' : '') + ') but the key does not say when it starts and finishes. Give it times, or count it as a day off.',
        cells: it.cells.map(function (c) { return { sourceId: sid, r: c.r, c: c.c }; }), fixes: [{ id: 'code-times', label: 'Set its times' }, { id: 'code-off', label: 'Count as a day off' }] });
    } else if (it.type === 'unread') {
      out.push({ id: findingId('unread', sid + (it.r != null ? it.r + ',' + it.c : '') + it.text), type: 'unread', level: 'check', sourceId: sid, calendar: it.calendar,
        title: 'Could not read \u201c' + it.text + '\u201d', detail: (it.reason ? it.reason[0].toUpperCase() + it.reason.slice(1) + '. ' : '') + (it.kept ? 'The entry is kept as an all-day one. Change the time in your file and open it again.' : 'It is left out. Change it in your file and open it again, or add the event by hand.'),
        cells: it.r != null ? [{ sourceId: sid, r: it.r, c: it.c }] : [], fixes: [] });
    } else if (it.type === 'need-week') {
      out.push({ id: findingId('need-week', sid), type: 'need-week', level: 'fix', sourceId: sid, title: 'Which week is this rota for?',
        detail: 'The columns say only ' + it.text + ', with no dates and no \u201cw/c\u201d line. It has been put in the week starting ' + shortDate(mondayOf(ctx.ref + 7), true) + '. Pick the right Monday.',
        cells: [], fixes: [{ id: 'week-start', label: 'Choose the week' }] });
    } else if (it.type === 'need-term') {
      out.push({ id: findingId('need-term', sid), type: 'need-term', level: 'fix', sourceId: sid, title: 'When does week 1 start?',
        detail: 'This timetable gives teaching weeks and weekdays but no dates. It has been started on ' + shortDate(mondayOf(ctx.ref + 7), true) + '. Pick the Monday of week 1.',
        cells: [], fixes: [{ id: 'term-start', label: 'Choose week 1' }] });
    } else if (it.type === 'weekday') {
      const wanted = it.wd;
      const back = it.day - ((weekday(it.day) - wanted + 7) % 7), fwd = it.day + ((wanted - weekday(it.day) + 7) % 7);
      const nearer = (it.day - back) <= (fwd - it.day) ? back : fwd;
      const other = nearer === back ? fwd : back;
      let fixes = [{ id: 'move:' + nearer, label: 'Move to ' + shortDate(nearer) }, { id: 'keep', label: 'Keep ' + shortDate(it.day) }];
      if (other !== nearer && Math.abs(other - it.day) <= 3) fixes.splice(1, 0, { id: 'move:' + other, label: 'Move to ' + shortDate(other) });
      // a rota column between two in order has the right date and the wrong day name; moving it would pile it on another column
      if (it.where === 'header') fixes = [{ id: 'keep', label: 'It is ' + shortDate(it.day) }];
      const ids = it.ids || events.filter(function (e) { return e.src && e.src.sourceId === sid && e.src.c === it.c && e.day === it.day; }).map(function (e) { return e.id; });
      const p = fromDayNum(it.day);
      out.push({ id: findingId('wd', sid + it.r + ',' + it.c + it.text), type: 'weekday', level: 'check', sourceId: sid, ids: ids,
        title: '\u201c' + it.text + '\u201d: the day and the date disagree', detail: p.d + ' ' + MONTHS[p.m - 1] + ' ' + p.y + ' is a ' + WEEKDAYS[weekday(it.day)] + ', not a ' + WEEKDAYS[wanted] + '. ' + (it.where === 'header' ? 'The columns either side run in order, so the date is most likely right and the shifts stay on it.' : 'One of them is a typo. It is kept on the date for now.'),
        cells: [{ sourceId: sid, r: it.r, c: it.c }], fixes: fixes, where: it.where });
    } else if (it.type === 'invalid-date') {
      out.push({ id: findingId('invalid', sid + it.r + it.text), type: 'invalid-date', level: 'check', sourceId: sid, title: 'There is no such date as \u201c' + it.text + '\u201d',
        detail: 'Left out. Correct it in your file and open it again.', cells: it.r != null ? [{ sourceId: sid, r: it.r, c: 0 }] : [], fixes: [] });
    } else if (it.type === 'year-guessed') {
      out.push({ id: findingId('year', sid), type: 'year-guessed', level: 'note', sourceId: sid, title: plural(it.count, 'date') + ' had no year',
        detail: 'Each was given the year that keeps the dates running on in order from about now' + (it.byWeekday ? ', using the day of the week where one was written' : '') + '. Check the first and last dates look right.', cells: [], fixes: [] });
    } else if (it.type === 'carried-date') {
      out.push({ id: findingId('carried', sid), type: 'carried-date', level: 'note', sourceId: sid, title: plural(it.count, 'row') + ' had no date of their own',
        detail: 'Each was given the date from the row above, as a list grouped by day usually means.', cells: [], fixes: [] });
    } else if (it.type === 'unknown-zone') {
      out.push({ id: findingId('zone', sid + it.text), type: 'unknown-zone', level: 'check', sourceId: sid, title: 'Unknown time zone \u201c' + it.text + '\u201d',
        detail: 'Times marked with it are read in ' + tz + '. If they look an hour or more out, the file came from somewhere else.', cells: [], fixes: [] });
    } else if (it.type === 'capped') {
      out.push({ id: findingId('capped', sid), type: 'capped', level: 'note', sourceId: sid, title: 'Repeats with no end shown for three years', detail: (it.count === 1 ? 'One repeating event never stops, so it is' : it.count + ' repeating events never stop, so they are') + ' shown from two years ago to three years ahead.', cells: [], fixes: [] });
    } else if (it.type === 'todos') {
      out.push({ id: findingId('todos', sid), type: 'todos', level: 'note', sourceId: sid, title: plural(it.count, 'to-do item') + ' left out', detail: 'Calendar files can carry tasks as well as events; tasks are not part of this job.', cells: [], fixes: [] });
    } else if (it.type === 'no-dates') {
      out.push({ id: findingId('nodates', sid), type: 'no-dates', level: 'check', sourceId: sid, title: 'No dates in ' + it.text,
        detail: 'Nothing in it reads as a date, a day of the week or a calendar entry, so nothing was made from it. If it is a schedule, check it has a column of dates, days across the top, or one event per line.', cells: [], fixes: [] });
    } else if (it.type === 'left-out') {
      out.push({ id: findingId('leftout', it.count), type: 'left-out', level: 'note', title: plural(it.count, 'entry', 'entries') + ' left out by you',
        detail: 'They are not in any calendar or count. Put them back if that was a mistake.', cells: [], fixes: [{ id: 'restore-dropped', label: 'Put them all back' }] });
    } else if (it.type === 'no-name') {
      out.push({ id: findingId('noname', sid + it.r), type: 'no-name', level: 'check', sourceId: sid, title: 'A row of shifts with no name', detail: 'Row ' + (it.r + 1) + ' has shifts but nobody\u2019s name, so they are in a calendar called \u201cRow ' + (it.r + 1) + '\u201d.', cells: [{ sourceId: sid, r: it.r, c: 0 }], fixes: [] });
    }
  });
  const live = events.filter(function (e) { return e.status !== 'CANCELLED'; });
  // --- events whose time is not settled ------------------------------------
  const tbc = live.filter(function (e) { return e.tentative && e.allDay; });
  if (tbc.length) {
    out.push({ id: findingId('tbc', tbc.map(function (e) { return e.id; }).join()), type: 'tbc', level: 'check', ids: tbc.map(function (e) { return e.id; }),
      title: plural(tbc.length, 'event') + ' with the time to be confirmed', detail: 'Each goes in as an all-day placeholder marked tentative: ' + tbc.slice(0, 3).map(function (e) { return shortDate(e.day) + ' ' + e.title; }).join('; ') + (tbc.length > 3 ? '; and more' : '') + '. When the time is known, send an update from Changes.',
      cells: tbc.map(cellOf).filter(Boolean), fixes: [{ id: 'drop-all', label: 'Leave them out for now' }] });
  }
  const openEnd = live.filter(function (e) { return e.openEnd; });
  openEnd.forEach(function (e) {
    out.push({ id: findingId('open', e.id + e.key), type: 'open-end', level: 'check', ids: [e.id], calendar: e.calendar,
      title: e.calendar + ', ' + shortDate(e.day) + ': no finish time', detail: '\u201c' + (e.src && e.src.text) + '\u201d has no finish, so it is shown until ' + hm(e.end) + '. Change the finish if you know it.',
      cells: [cellOf(e)].filter(Boolean), fixes: [{ id: 'end:' + ((e.start + 180) % 1440), label: 'Finish at ' + hm((e.start + 180) % 1440) }, { id: 'end:' + ((e.start + 360) % 1440), label: 'Finish at ' + hm((e.start + 360) % 1440) }] });
  });
  const guessed = live.filter(function (e) { return e.guessedEnd; });
  if (guessed.length) {
    const lens = {};
    guessed.forEach(function (e) { const l = realMinutes(e, tz); lens[l] = (lens[l] || 0) + 1; });
    const common = +Object.keys(lens).sort(function (a, b) { return lens[b] - lens[a]; })[0];
    out.push({ id: findingId('guessed', guessed.length + ':' + common), type: 'guessed-end', level: 'note', ids: guessed.map(function (e) { return e.id; }),
      title: plural(guessed.length, 'event') + ' had a start but no finish', detail: 'Each is shown lasting ' + hoursText(common) + '. Change the length under \u201cHow it was read\u201d if that is wrong.', cells: [], fixes: [] });
  }
  // --- per person: clashes, rest, long days, hours ---------------------------
  const byCal = {};
  live.forEach(function (e) { (byCal[e.calendar] = byCal[e.calendar] || []).push(e); });
  const restMin = ctx.restHours === 0 ? 0 : (ctx.restHours || 11) * 60;
  const longShifts = [];
  Object.keys(byCal).forEach(function (cal) {
    const list = byCal[cal].filter(function (e) { return !e.allDay; }).sort(function (a, b) { return a.day - b.day || a.start - b.start; });
    for (let i = 0; i < list.length; i++) {
      const a = list[i];
      const aEnd = a.endDay * 1440 + a.end;
      for (let j = i + 1; j < list.length; j++) {
        const b = list[j];
        const bStart = b.day * 1440 + b.start;
        if (bStart >= aEnd) {
          // a split shift on one day is not a gap between working days
          if (j === i + 1 && a.kind === 'shift' && b.kind === 'shift' && b.day > a.day) {
            const gap = Math.round((wallToUtc(b.day, b.start, tz) - wallToUtc(a.endDay, a.end, tz)) / 60000);
            if (gap > 0 && gap < restMin) {
              out.push({ id: findingId('rest', a.id + b.id), type: 'short-rest', level: 'check', ids: [a.id, b.id], calendar: cal,
                title: cal + ': ' + hoursText(gap) + ' between shifts', detail: 'From ' + shortDate(a.endDay) + ' ' + hm(a.end) + ' to ' + shortDate(b.day) + ' ' + hm(b.start) + '. Adults are normally due at least 11 hours\u2019 rest between working days (12 for under-18s).',
                cells: [cellOf(a), cellOf(b)].filter(Boolean), fixes: [], gap: gap });
            }
          }
          break;
        }
        // overlap
        const same = a.title === b.title && a.day === b.day && a.start === b.start && a.end === b.end;
        out.push({ id: findingId(same ? 'dup' : 'clash', a.id + b.id), type: same ? 'duplicate' : 'clash', level: 'check', ids: [a.id, b.id], calendar: cal,
          title: same ? cal + ': the same event twice' : cal + ': two things at once',
          detail: same ? shortDate(a.day) + ' ' + timeRange(a) + ' ' + a.title + ' appears twice' + (a.src && b.src && a.src.sourceId !== b.src.sourceId ? ', once in each file' : '') + '.'
            : shortDate(a.day) + ' ' + timeRange(a) + ' ' + a.title + ' overlaps ' + shortDate(b.day) + ' ' + timeRange(b) + ' ' + b.title + '.',
          cells: [cellOf(a), cellOf(b)].filter(Boolean), fixes: [{ id: 'drop:' + b.id, label: same ? 'Keep one' : 'Leave out ' + b.title + ' ' + hm(b.start) }] });
      }
      const mins = realMinutes(a, tz);
      if (a.kind === 'shift' && mins > 12 * 60) longShifts.push(a);
    }
    // all-day duplicates
    const days = {};
    byCal[cal].filter(function (e) { return e.allDay; }).forEach(function (e) {
      const k = e.day + '|' + lower(e.title);
      if (days[k]) out.push({ id: findingId('dupday', days[k].id + e.id), type: 'duplicate', level: 'check', ids: [days[k].id, e.id], calendar: cal, title: cal + ': the same event twice', detail: shortDate(e.day) + ' ' + e.title + ' appears twice.', cells: [cellOf(e)].filter(Boolean), fixes: [{ id: 'drop:' + e.id, label: 'Keep one' }] });
      else days[k] = e;
    });
    // weekly hours over 48
    const weeks = {};
    list.filter(function (e) { return e.kind === 'shift'; }).forEach(function (e) { const w = mondayOf(e.day); weeks[w] = (weeks[w] || 0) + realMinutes(e, tz); });
    Object.keys(weeks).forEach(function (w) {
      if (weeks[w] > 48 * 60) out.push({ id: findingId('48', cal + w), type: 'long-week', level: 'note', calendar: cal, ids: list.filter(function (e) { return mondayOf(e.day) === +w; }).map(function (e) { return e.id; }),
        title: cal + ': ' + hoursText(weeks[w]) + ' in the week of ' + shortDate(+w), detail: 'Over 48 hours. The limit is an average over 17 weeks, so one long week can be fine, unless they have opted out in writing or are under 18.', cells: [], fixes: [] });
    });
  });
  if (longShifts.length) out.push({ id: findingId('long', longShifts.map(function (e) { return e.id; }).join()), type: 'long-shift', level: 'check', ids: longShifts.map(function (e) { return e.id; }),
    title: plural(longShifts.length, 'shift') + ' longer than 12 hours', detail: longShifts.slice(0, 3).map(function (e) { return e.calendar + ' ' + shortDate(e.day) + ' ' + timeRange(e); }).join('; ') + '. Worth checking these are not typos.', cells: longShifts.map(cellOf).filter(Boolean), fixes: [] });
  // --- your own schedules against each other ------------------------------------
  if (ctx.me) {
    const mine = myEvents(events, ctx.me).filter(function (e) { return !e.allDay; }).sort(function (a, b) { return a.day - b.day || a.start - b.start; });
    for (let i = 0; i < mine.length; i++) {
      const a = mine[i], aEnd = a.endDay * 1440 + a.end;
      for (let j = i + 1; j < mine.length; j++) {
        const b = mine[j];
        if (b.day * 1440 + b.start >= aEnd) break;
        if (!a.src || !b.src || a.src.sourceId === b.src.sourceId) continue;
        out.push({ id: findingId('mine', a.id + b.id), type: 'my-clash', level: 'check', ids: [a.id, b.id], calendar: ctx.me,
          title: 'Your ' + shortDate(a.day) + ': two schedules at once',
          detail: a.title + ' ' + timeRange(a) + ' (' + srcName(a.src.sourceId) + ') overlaps ' + b.title + ' ' + timeRange(b) + ' (' + srcName(b.src.sourceId) + ').',
          cells: [cellOf(a), cellOf(b)].filter(Boolean), fixes: [] });
      }
    }
  }
  // --- the night the clocks change -------------------------------------------
  const years = Array.from(new Set(live.map(function (e) { return fromDayNum(e.day).y; })));
  const changes = [];
  years.forEach(function (y) { clockChanges(y, tz).forEach(function (c) { changes.push(c); }); });
  changes.forEach(function (c) {
    const hit = live.filter(function (e) {
      if (e.allDay) return false;
      const s = e.day * 1440 + e.start, en = e.endDay * 1440 + e.end, at = c.day * 1440 + c.atMin;
      return s <= at + Math.max(0, c.delta) && en > at;
    });
    if (!hit.length) return;
    const forward = c.delta > 0;
    out.push({ id: findingId('clock', c.day + ':' + hit.map(function (e) { return e.id; }).join()), type: 'clock-change', level: 'check', ids: hit.map(function (e) { return e.id; }),
      title: 'The clocks go ' + (forward ? 'forward' : 'back') + ' on ' + shortDate(c.day, true),
      detail: 'At ' + hm(c.atMin) + ' local time. ' + hit.slice(0, 4).map(function (e) { return (e.kind === 'shift' ? e.calendar + '\u2019s ' + timeRange(e) : e.title + ', ' + timeRange(e) + ',') + ' is really ' + hoursText(realMinutes(e, tz)); }).join('; ') + '. Calendars handle this correctly; pay and rest times should use the real hours.',
      cells: hit.map(cellOf).filter(Boolean), fixes: [] });
  });
  // --- bank holidays ------------------------------------------------------------
  if (ctx.region && ctx.region !== 'none') {
    const bh = bankHolidayMap(years.concat(years.map(function (y) { return y + 1; })), ctx.region);
    const onBH = live.filter(function (e) { return bh[e.day] && e.kind !== 'leave'; });
    if (onBH.length) {
      const names = Array.from(new Set(onBH.map(function (e) { return bh[e.day] + ' (' + shortDate(e.day) + ')'; })));
      out.push({ id: findingId('bh', onBH.map(function (e) { return e.id; }).join()), type: 'bank-holiday', level: 'note', ids: onBH.map(function (e) { return e.id; }),
        title: plural(onBH.length, 'event') + ' on bank holidays', detail: names.join(', ') + ' in ' + REGIONS[ctx.region] + '. Worth a second look for pay, opening hours and who is free.', cells: onBH.map(cellOf).filter(Boolean), fixes: [] });
    }
  }
  // --- years that look like typos --------------------------------------------------
  const bySrc = {};
  live.forEach(function (e) { const s = e.src ? e.src.sourceId : '?'; (bySrc[s] = bySrc[s] || []).push(e); });
  Object.keys(bySrc).forEach(function (sid) {
    const list = bySrc[sid];
    if (list.length < 4 || list[0].kind === 'imported') return;
    const days = list.map(function (e) { return e.day; }).sort(function (a, b) { return a - b; });
    const median = days[Math.floor(days.length / 2)];
    list.forEach(function (e) {
      if (Math.abs(e.day - median) > 200) {
        const p = fromDayNum(e.day), mp = fromDayNum(median);
        let fix = null;
        [mp.y - 1, mp.y, mp.y + 1].forEach(function (y) { if (validDate(y, p.m, p.d) && Math.abs(dayNum(y, p.m, p.d) - median) <= 200 && !fix) fix = dayNum(y, p.m, p.d); });
        out.push({ id: findingId('far', e.id + e.day), type: 'far-date', level: 'check', ids: [e.id], calendar: e.calendar, title: shortDate(e.day, true) + ' is far from the rest',
          detail: '\u201c' + e.title + '\u201d is ' + plural(Math.round(Math.abs(e.day - median) / 30), 'month') + ' away from the other dates in ' + srcName(sid) + '. The year may be a typo.',
          cells: [cellOf(e)].filter(Boolean), fixes: fix ? [{ id: 'move:' + fix, label: 'Move to ' + shortDate(fix, true) }, { id: 'keep', label: 'It is right' }] : [] });
      }
    });
  });
  // --- in the past ----------------------------------------------------------------------
  const past = live.filter(function (e) { return (e.allDay ? e.endDay <= ctx.ref : e.endDay < ctx.ref) && e.kind !== 'imported'; });
  if (past.length && past.length < live.length) out.push({ id: findingId('past', past.length), type: 'past', level: 'note', ids: past.map(function (e) { return e.id; }),
    title: plural(past.length, 'event') + ' already over', detail: 'Before today (' + shortDate(ctx.ref, true) + '). They are still included; leave them out under Send if nobody needs them.', cells: [], fixes: [] });
  const cancelled = events.filter(function (e) { return e.status === 'CANCELLED'; });
  if (cancelled.length) out.push({ id: findingId('cancelled', cancelled.length), type: 'cancelled', level: 'note', ids: cancelled.map(function (e) { return e.id; }),
    title: plural(cancelled.length, 'event') + ' marked cancelled', detail: 'They are kept out of the calendars and the hours.', cells: [], fixes: [] });
  const rank = { fix: 0, check: 1, note: 2 };
  out.sort(function (a, b) { return rank[a.level] - rank[b.level]; });
  // a calendar full of double bookings should not bury everything else: at most 40 of a kind
  const CAP = 40;
  const seen = {}, kept = [], extra = {};
  out.forEach(function (f) {
    seen[f.type] = (seen[f.type] || 0) + 1;
    if (seen[f.type] <= CAP) kept.push(f);
    else { extra[f.type] = extra[f.type] || { n: 0, level: f.level, ids: [] }; extra[f.type].n++; extra[f.type].ids = extra[f.type].ids.concat(f.ids || []); }
  });
  Object.keys(extra).forEach(function (t) {
    kept.push({ id: findingId('more', t + extra[t].n), type: 'more', level: 'note', ids: extra[t].ids.slice(0, 2000),
      title: 'And ' + plural(extra[t].n, 'more finding') + ' like those above', detail: 'Only the first ' + CAP + ' of each kind are listed. Fix the ones above, or check the file itself if there are this many.', cells: [], fixes: [] });
  });
  return kept;
}

function cellOf(e) { return e && e.src && e.src.r != null ? { sourceId: e.src.sourceId, r: e.src.r, c: e.src.c } : null; }

M.checks = { runChecks, sameName, myEvents, bankHolidays, easterSunday, clockChanges, realMinutes, REGIONS };
