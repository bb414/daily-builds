// ---------------------------------------------------------------------------
// Reading events out of a table or a list of lines, once the layout is known.
// Every event remembers the cell it came from, and every cell remembers what
// was made of it, so the page can show the reading side by side.
// ---------------------------------------------------------------------------

function makeEvent(o) {
  const ev = {
    id: o.id, key: o.key, calendar: tidy(o.calendar) || '', title: tidy(o.title) || 'Untitled',
    day: o.day, start: o.start == null ? null : o.start, endDay: o.day, end: null,
    allDay: !!o.allDay, tentative: !!o.tentative, openEnd: !!o.openEnd, guessedEnd: !!o.guessedEnd,
    location: tidy(o.location), notes: tidy(o.notes), category: tidy(o.category),
    kind: o.kind || 'event', status: o.status || 'CONFIRMED', src: o.src || null, code: o.code || '',
    homeaway: o.homeaway || '', opponent: o.opponent || '', uid: o.uid || '', seq: o.seq || 0, flags: [], alarm: o.alarm
  };
  if (ev.start != null && o.end != null) {
    ev.endDay = o.day + Math.floor(o.end / 1440);
    ev.end = o.end % 1440;
  } else if (o.endDay != null && o.allDay) ev.endDay = o.endDay;
  if (ev.start == null && !ev.allDay) ev.allDay = true;
  // all-day events end at the start of the next day, as calendar files have it
  if (ev.allDay && ev.endDay <= ev.day) ev.endDay = ev.day + 1;
  return ev;
}

function splitPeople(t) {
  return clean(t).split(/\s*(?:,|&|\band\b|\s\/\s|\+|;)\s*/i).map(clean).filter(function (x) { return x && x.length < 60; });
}

function normKey(s) { return lower(s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, ' ').trim(); }

// --- staff rota, people down the side ---------------------------------------
function extractGrid(rows, an, opts, sourceId, mapCell) {
  const events = [], issues = [], cells = {};
  const order = an.order;
  const codes = Object.assign({}, an.codes, opts.codes || {});
  const ref = opts.ref;
  let header = null, lastDay = null, ctxRows = [];
  const unknownCodes = {};
  let seq = 0;
  function mark(r, c, info) { const p = mapCell ? mapCell(r, c) : { r: r, c: c }; cells[p.r + ',' + p.c] = info; }
  const perPersonDay = {};
  const nameColFor = function (hdr) {
    const first = hdr.cols[0].c;
    let best = 0, bestN = -1;
    for (let c = 0; c < first; c++) {
      const seen = new Set();
      for (let r = hdr.r + 1; r < Math.min(rows.length, hdr.r + 40); r++) {
        const cell = rows[r][c];
        if (cell && cell.text && !cell.merged && cellLooks(cell, order) === 'text') seen.add(lower(cell.text));
      }
      if (seen.size > bestN) { bestN = seen.size; best = c; }
    }
    return best;
  };
  for (let r = 0; r < rows.length; r++) {
    const row = rows[r];
    const hits = dateishRow(row, order).filter(function (h) { return h.c > 0; });
    if (enoughDates(row, hits) && !(header && hits.length < 3 && hits.length < header.cols.length)) {
      const ctx = findContext(ctxRows.concat(r === 0 ? [] : []), order);
      let weekStartDay = opts.weekStart != null && !header ? opts.weekStart : null;
      const cw = ctx.weekStart || (!header ? an.context.weekStart : null);
      if (weekStartDay == null && cw) {
        const ry = cw.y != null ? { y: cw.y } : resolveYear(cw.m, cw.d, cw.wd, { ref: ref });
        if (ry) weekStartDay = dayNum(ry.y, cw.m, cw.d);
      }
      if (weekStartDay == null && lastDay != null) weekStartDay = lastDay + 1;
      const settled = settleHeaderDates(hits, { weekStartDay: weekStartDay, ref: ref, fallbackWeek: mondayOf(ref + 7) });
      if (settled.needWeek) issues.push({ type: 'need-week', r: r, text: hits.map(function (h) { return h.text; }).join(', ') });
      header = { r: r, cols: settled.cols };
      header.nameCol = nameColFor(header);
      settled.cols.forEach(function (x) {
        mark(r, x.c, { role: 'header', day: x.day });
        if (x.wdMismatch != null) issues.push({ type: 'weekday', r: r, c: x.c, text: x.text, day: x.day, wd: x.wdMismatch, where: 'header' });
        if (x.day != null) lastDay = x.day;
      });
      ctxRows = [];
      continue;
    }
    if (!header) { row.forEach(function (c, ci) { if (c.text) { ctxRows.push(c.text); mark(r, ci, { role: 'title' }); } }); continue; }
    // the key to the codes, or a note, sitting under the grid
    const keyRow = !mapCell && Object.keys(codes).some(function (k) { return codes[k] && codes[k].where && codes[k].where.r === r; });
    if (keyRow || row.some(function (c) { return /^\s*(?:key|legend|codes?)\b\s*:?/i.test(c.text || '') || /^[A-Za-z][A-Za-z0-9/]{0,4}\s*(?:=|:)\s*\S/.test(c.text || ''); })) {
      row.forEach(function (c, ci) { if (c.text) mark(r, ci, { role: 'skip', legend: true }); });
      continue;
    }
    const name = clean(cellStr(row[header.nameCol]));
    const gridTexts = header.cols.map(function (x) { return cellStr(row[x.c]); });
    const filled = gridTexts.filter(Boolean).length;
    if (!name && !filled) { ctxRows = []; continue; }
    if (!filled || TOTAL_RE.test(name) || /=/.test(name) && !filled) {
      row.forEach(function (c, ci) { if (c.text) { ctxRows.push(c.text); mark(r, ci, { role: 'skip' }); } });
      continue;
    }
    if (name && (TOTAL_RE.test(name))) continue;
    const person = name || ('Row ' + (r + 1));
    if (!name) issues.push({ type: 'no-name', r: r });
    mark(r, header.nameCol, { role: 'name', calendar: person });
    header.cols.forEach(function (x) {
      const cell = row[x.c];
      const t = cellStr(cell);
      if (x.day == null) { if (t) mark(r, x.c, { role: 'unread', reason: 'no date for this column' }); return; }
      let k;
      if (cell && cell.kind === 'time') k = { status: 'unread', reason: 'a single time with no finish' };
      else k = readShiftCell(t, codes);
      if (k.status === 'blank') return;
      if (k.status === 'off') { mark(r, x.c, { role: 'off', calendar: person }); return; }
      if (k.status === 'leave') {
        if (opts.includeLeave === false) { mark(r, x.c, { role: 'leave', calendar: person, skipped: true }); return; }
        const id = sourceId + ':' + (seq++);
        events.push(makeEvent({ id: id, key: person + '|' + isoDate(x.day) + '|leave', calendar: person, title: k.leave, day: x.day, allDay: true,
          kind: 'leave', src: Object.assign({ sourceId: sourceId, text: t }, mapCell ? mapCell(r, x.c) : { r: r, c: x.c }) }));
        mark(r, x.c, { role: 'leave', calendar: person, ids: [id] });
        return;
      }
      if (k.status === 'unread') {
        if (k.code) { (unknownCodes[k.code] = unknownCodes[k.code] || []).push({ r: r, c: x.c, calendar: person, day: x.day }); }
        else issues.push({ type: 'unread', r: r, c: x.c, text: t, reason: k.reason, calendar: person });
        mark(r, x.c, { role: 'unread', reason: k.reason, calendar: person });
        return;
      }
      const ids = [];
      k.shifts.forEach(function (s, si) {
        const id = sourceId + ':' + (seq++);
        const label = s.label ? s.label + ' shift' : s.code ? s.code + ' shift' : 'Shift';
        const pd = person + '|' + x.day;
        perPersonDay[pd] = (perPersonDay[pd] || 0) + 1;
        const ev = makeEvent({ id: id, key: person + '|' + isoDate(x.day) + '|' + (perPersonDay[pd] - 1), calendar: person, title: label,
          day: x.day, start: s.start, end: s.openEnd ? s.start + (opts.openEndMinutes || 240) : s.end, kind: 'shift', code: s.code || '',
          openEnd: !!s.openEnd, notes: k.note || '', src: Object.assign({ sourceId: sourceId, text: t }, mapCell ? mapCell(r, x.c) : { r: r, c: x.c }) });
        if (s.notes && s.notes.length) ev.readNotes = s.notes.slice();
        events.push(ev); ids.push(id);
      });
      mark(r, x.c, { role: 'shift', calendar: person, ids: ids });
    });
  }
  Object.keys(unknownCodes).forEach(function (code) { issues.push({ type: 'unknown-code', code: code, cells: unknownCodes[code] }); });
  return { events: events, issues: issues, cells: cells, codes: codes };
}

// --- one event per row -------------------------------------------------------
function extractList(rows, an, opts, sourceId) {
  const pick = an.pick && an.pick.layout === 'list' ? an.pick : (an.candidates || []).filter(function (c) { return c.layout === 'list'; })[0];
  const roles = opts.roles || (pick ? pick.roles : []);
  const header = opts.roles ? (opts.header != null ? opts.header : (pick ? pick.header : -1)) : (pick ? pick.header : -1);
  const col = {};
  roles.forEach(function (x) { if (x.role !== 'ignore' && col[x.role] == null) col[x.role] = x.c; });
  const notesCols = roles.filter(function (x) { return x.role === 'notes'; }).map(function (x) { return x.c; });
  const events = [], issues = [], cells = {};
  const order = an.order;
  const ref = opts.ref;
  let prevDay = null, section = '', monthCtx = null, seq = 0;
  let yearGuessed = 0, yearByWeekday = 0, carried = 0;
  const keyCount = {};
  const headOf = function (c) { const x = roles.filter(function (r) { return r.c === c; })[0]; return x ? lower(x.header) : ''; };
  // one calendar per person when the column names who works it; a lead, host or lecturer goes in the notes
  const splitWho = col.who != null && col.weeks == null && col.day == null && /^(?:who|name|names|person|people|staff|employee|driver|assigned to|volunteer|player|attendees|worker)$/.test(headOf(col.who));
  const calendarBy = opts.calendarBy || (splitWho ? 'who' : (col.category != null && /team|squad|group/i.test(headOf(col.category)) ? 'category' : 'none'));
  const defaultCal = opts.calendarName || opts.defaultCalendarName || 'Calendar';
  const keyCal = defaultCal;
  const termStart = opts.termStart != null ? mondayOf(opts.termStart) : (an.context.termStart ? termDay(an.context.termStart, ref) : null);
  let needTerm = false;
  const headerTexts = header >= 0 ? rows[header].map(function (c) { return lower(c.text); }).join('|') : null;
  for (let r = header + 1; r < rows.length; r++) {
    const row = rows[r];
    const nonBlank = row.filter(function (c) { return c.text; });
    if (!nonBlank.length) continue;
    if (headerTexts && row.map(function (c) { return lower(c.text); }).join('|') === headerTexts) { cells[r] = { role: 'header' }; continue; }
    const get = function (role) { return col[role] != null ? row[col[role]] || blankCell() : blankCell(); };
    // a heading row: a month, or a team or section name (even when it sits in the date column)
    const lone = nonBlank.length === 1 || nonBlank.every(function (c) { return c.text === nonBlank[0].text; }) ? nonBlank[0].text : null;
    const loneIsDate = lone && (nonBlank[0].kind === 'date' || nonBlank[0].kind === 'datetime' || (parseDate(lone, order) && !parseDate(lone, order).weekdayOnly));
    if (lone && !loneIsDate) {
      const t = nonBlank[0].text;
      const mw = /^([a-z]+)\s*(\d{4})?$/i.exec(t);
      if (mw && monthWord(mw[1])) { monthCtx = { m: monthWord(mw[1]), y: mw[2] ? +mw[2] : null }; cells[r] = { role: 'section' }; continue; }
      section = t; cells[r] = { role: 'section', section: t }; continue;
    }
    // when
    let day = null, start = null, endMin = null, tentative = false, wdGiven = null, dateText = '', timeFromDate = null, invalid = null;
    let dcell = col.datetime != null ? get('datetime') : get('date');
    if (!dcell.text && prevDay != null && (col.date != null || col.datetime != null) && (get('title').text || get('opponent').text)) {
      day = prevDay; carried++;
    } else if (dcell.kind === 'date' || dcell.kind === 'datetime') {
      day = dcell.day; if (dcell.kind === 'datetime' && dcell.min) timeFromDate = dcell.min;
    } else if (dcell.kind === 'number' && dcell.num > 20000 && dcell.num < 80000) {
      const sc = serialToCell(dcell.num, 'datetime', false); day = sc.day; if (sc.min) timeFromDate = sc.min;
    } else if (dcell.text) {
      dateText = dcell.text;
      const p = parseDate(dcell.text, order);
      if (p && p.invalid) invalid = p;
      else if (p && p.weekdayOnly && p.dayOfMonth && monthCtx) {
        const ry = monthCtx.y ? { y: monthCtx.y } : resolveYear(monthCtx.m, p.dayOfMonth, p.wd, { ref: ref, prev: prevDay });
        if (ry && validDate(ry.y, monthCtx.m, p.dayOfMonth)) day = dayNum(ry.y, monthCtx.m, p.dayOfMonth);
        else invalid = { text: dcell.text };
        wdGiven = p.wd;
      } else if (p && !p.weekdayOnly) {
        let y = p.y;
        if (y == null) {
          const ry = resolveYear(p.m, p.d, p.wd, { ref: ref, prev: prevDay });
          if (ry) { y = ry.y; yearGuessed++; if (ry.byWeekday) yearByWeekday++; }
        }
        if (y != null) day = dayNum(y, p.m, p.d); else invalid = { text: dcell.text };
        wdGiven = p.wd;
        if (p.rest) {
          const rr = parseTimeRange(p.rest);
          if (rr) { start = rr.start; endMin = rr.openEnd ? null : rr.end; }
          else { const tt = parseTime(p.rest); if (tt) timeFromDate = tt.min; else if (isTBC(p.rest)) tentative = true; }
        }
      } else if (p && p.weekdayOnly && col.weeks == null) {
        // weekday only: a weekly timetable without weeks; spread over the term
      }
    }
    if (invalid) {
      issues.push({ type: 'invalid-date', r: r, text: dcell.text });
      cells[r] = { role: 'unread', reason: 'there is no ' + dcell.text };
      continue;
    }
    const dayCell = get('day');
    if (dayCell.text) { const w = weekdayWord(dayCell.text); if (w != null) wdGiven = w; }
    // weekly timetable rows: a weekday and a weeks pattern, no date
    let weekDays = null;
    if (day == null && wdGiven != null && (col.weeks != null || col.day != null)) {
      const wk = col.weeks != null && get('weeks').text ? parseWeeks(get('weeks').text, opts.termWeeks || 11) : null;
      const weeks = wk || rangeArr(1, opts.termWeeks || 11);
      if (termStart == null) needTerm = true;
      const ts = termStart != null ? termStart : mondayOf(ref + 7);
      weekDays = weeks.map(function (w) { return { day: ts + (w - 1) * 7 + wdGiven, week: w }; });
    }
    if (day == null && !weekDays) {
      if (dcell.text || dateText) { issues.push({ type: 'unread', r: r, text: dcell.text || dateText, reason: 'could not read "' + (dcell.text || dateText) + '" as a date' }); cells[r] = { role: 'unread', reason: 'could not read the date' }; }
      else { cells[r] = { role: 'skip' }; }
      continue;
    }
    // times
    const rangeCell = get('range'), startCell = get('start'), endCell = get('end');
    if (start == null && rangeCell.text) {
      if (isTBC(rangeCell.text)) tentative = true;
      else {
        const rr = parseTimeRange(rangeCell.text);
        if (rr) { start = rr.start; endMin = rr.openEnd ? null : rr.end; }
        else { const tt = parseTime(rangeCell.text); if (tt) start = tt.min; else issues.push({ type: 'unread', r: r, c: col.range, text: rangeCell.text, kept: true, reason: 'could not read "' + rangeCell.text + '" as a time' }); }
      }
    }
    if (start == null && (startCell.text || startCell.kind === 'time' || startCell.kind === 'number')) {
      if (startCell.kind === 'time') start = startCell.min;
      else if (startCell.kind === 'number' && startCell.num >= 0 && startCell.num < 1) start = Math.round(startCell.num * 1440);
      else if (isTBC(startCell.text)) tentative = true;
      else { const rr = parseTimeRange(startCell.text); if (rr) { start = rr.start; endMin = rr.openEnd ? null : rr.end; } else { const tt = parseTime(startCell.text); if (tt) start = tt.min; } }
    }
    if (start == null && timeFromDate != null) start = timeFromDate;
    if (start != null && endMin == null && (endCell.text || endCell.kind === 'time')) {
      let em = null;
      if (endCell.kind === 'time') em = endCell.min;
      else if (endCell.kind === 'number' && endCell.num >= 0 && endCell.num < 1) em = Math.round(endCell.num * 1440);
      else { const tt = parseTime(endCell.text); if (tt) { const s = settleRange({ min: start, half: start >= 720 ? 'pm' : null, exact: true }, tt); em = s ? s.end : null; } }
      if (em != null) { endMin = em <= start ? em + 1440 : em; }
    }
    if (start != null && endMin == null && get('duration').text) {
      const d = parseDuration(get('duration').text); if (d) endMin = start + d;
    }
    // words
    const titleText = get('title').text, oppText = get('opponent').text;
    let ha = '';
    const haText = lower(get('homeaway').text);
    if (/^(?:h|home)$/.test(haText)) ha = 'H'; else if (/^(?:a|away)$/.test(haText)) ha = 'A'; else if (/^(?:n|neutral)$/.test(haText)) ha = 'N';
    let title = titleText, opponent = '';
    if (start == null && !tentative && titleText) {
      const tm = /\b(?:ko|k\.o\.?|kick[- ]off|from|at|@|starts?)\s*:?\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)\b/i.exec(titleText) || /\b(\d{1,2}(?:[:.]\d{2})\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm))\b/i.exec(titleText);
      if (tm) { const tt = parseTime(tm[1]); if (tt) { start = tt.min; } }
    }
    if (!oppText && titleText) {
      const fm = /^(?:(.*?)\s+)?(?:v|vs\.?|versus)\s+(.+)$/i.exec(titleText);
      if (fm) {
        opponent = clean(fm[2].replace(/\s*\((?:h|a|home|away|n)\)\s*$/i, ''));
        const hm3 = /\((h|a|home|away|n)\)\s*$/i.exec(titleText);
        if (hm3 && !ha) ha = hm3[1][0].toUpperCase();
      }
    }
    let oppNote = '';
    if (oppText) {
      opponent = oppText.replace(/^(?:v|vs\.?|versus)\s+/i, '');
      const hm2 = /\s*\((h|a|home|away|n)\)\s*$/i.exec(opponent);
      if (hm2) { ha = ha || hm2[1][0].toUpperCase(); opponent = opponent.slice(0, hm2.index); }
      // "Portslade Pirates (P-P, new date to follow)": the note comes off the name
      const pm = /\s*\(([^)]*)\)\s*$/.exec(opponent);
      if (pm) { oppNote = clean(pm[1]); opponent = clean(opponent.slice(0, pm.index)); }
      if (/\bp\s*-\s*p\b|postpon/i.test(oppNote)) { tentative = true; oppNote = 'Postponed' + (oppNote.replace(/\bp\s*-\s*p\b\s*,?\s*|postponed\s*,?\s*/ig, '') ? ': ' + oppNote.replace(/\bp\s*-\s*p\b\s*,?\s*|postponed\s*,?\s*/ig, '') : ''); }
      title = (titleText ? titleText + ' ' : '') + 'v ' + opponent + (ha ? ' (' + ha + ')' : '');
    }
    if (title && get('subtitle').text && !opponent) title = title + ': ' + get('subtitle').text;
    if (!title) title = get('subtitle').text || get('category').text || section || opts.titleFallback || get('location').text || 'Event';
    const statusText = lower(get('status').text);
    let status = tentative ? 'TENTATIVE' : 'CONFIRMED';
    if (/cancel/.test(statusText)) status = 'CANCELLED';
    else if (/postpon|tbc|provisional|pencil|tentative|maybe/.test(statusText)) { status = 'TENTATIVE'; tentative = true; }
    if (/\b(?:postponed|cancelled|called off)\b/i.test(title)) status = /cancel|called off/i.test(title) ? 'CANCELLED' : 'TENTATIVE';
    const noteBits = notesCols.map(function (c) { return (row[c] || {}).text; }).filter(Boolean);
    if (oppNote) noteBits.unshift(oppNote);
    if (col.who != null && calendarBy !== 'who' && get('who').text) {
      const h = roles.filter(function (x) { return x.c === col.who; })[0].header;
      noteBits.unshift((h ? h[0].toUpperCase() + h.slice(1).toLowerCase() : 'With') + ': ' + get('who').text);
    }
    const notes = noteBits.join(' \u00b7 ');
    let location = get('location').text;
    if (!location && ha === 'H' && opts.homeVenue) location = opts.homeVenue;
    const category = get('category').text || section;
    const kind = opponent || ha ? 'fixture' : (weekDays ? 'class' : 'event');
    let guessedEnd = false;
    if (start != null && endMin == null) {
      endMin = start + (opts.defaultMinutes && opts.defaultMinutes[kind] || (kind === 'fixture' ? 120 : kind === 'class' ? 60 : 120));
      guessedEnd = true;
    }
    let people = [defaultCal];
    if (calendarBy === 'who' && get('who').text) people = splitPeople(get('who').text);
    else if (calendarBy === 'who' && col.who != null) people = [opts.unassignedName || 'Not assigned'];
    else if (calendarBy === 'category' && category) people = [category];
    const ids = [];
    const instances = weekDays || [{ day: day, week: null }];
    instances.forEach(function (inst) {
      people.forEach(function (person) {
        const id = sourceId + ':' + (seq++);
        let baseKey;
        const kp = person === defaultCal ? keyCal : person;
        if (opponent) baseKey = kp + '|v|' + normKey(opponent) + '|' + ha;
        else if (inst.week != null) baseKey = kp + '|' + normKey(title) + '|' + WD3[wdGiven] + '|' + (start != null ? hm(start) : '') + '|w' + inst.week;
        else baseKey = kp + '|' + isoDate(inst.day) + '|' + normKey(title);
        keyCount[baseKey] = (keyCount[baseKey] || 0) + 1;
        const key = keyCount[baseKey] > 1 ? baseKey + '|' + keyCount[baseKey] : baseKey;
        const ev = makeEvent({ id: id, key: key, calendar: person, title: title, day: inst.day, start: start, end: start != null ? endMin : null,
          allDay: start == null, tentative: tentative, guessedEnd: guessedEnd, location: location, notes: notes, category: category,
          kind: kind, status: status, homeaway: ha, opponent: opponent, src: { sourceId: sourceId, r: r, c: col.date != null ? col.date : (col.datetime != null ? col.datetime : 0), text: dcell.text || dayCell.text } });
        if (inst.week != null) ev.week = inst.week;
        if (wdGiven != null && inst.week == null && weekday(inst.day) !== wdGiven) {
          issues.push({ type: 'weekday', r: r, c: col.day != null && dayCell.text ? col.day : (col.date != null ? col.date : 0), text: dcell.text + (dayCell.text && col.day != null ? ' (' + dayCell.text + ')' : ''), day: inst.day, wd: wdGiven, ids: [id], where: 'row' });
        }
        events.push(ev); ids.push(id);
      });
    });
    cells[r] = { role: 'event', ids: ids };
    if (day != null) prevDay = day;
  }
  if (yearGuessed) issues.push({ type: 'year-guessed', count: yearGuessed, byWeekday: yearByWeekday });
  if (carried) issues.push({ type: 'carried-date', count: carried });
  if (needTerm) issues.push({ type: 'need-term' });
  return { events: events, issues: issues, cells: cells, columns: roles, header: header, calendarBy: calendarBy };
}

function rangeArr(a, b) { const o = []; for (let i = a; i <= b; i++) o.push(i); return o; }
function termDay(p, ref) {
  if (!p) return null;
  const ry = p.y != null ? { y: p.y } : resolveYear(p.m, p.d, p.wd, { ref: ref });
  // teaching weeks run Monday to Sunday even when the term starts mid-week
  return ry ? mondayOf(dayNum(ry.y, p.m, p.d)) : null;
}

// --- class timetable: times down, weekdays across ---------------------------
function extractTimetable(rows, an, opts, sourceId) {
  const pick = (an.candidates || []).filter(function (c) { return c.layout === 'timetable'; })[0];
  const events = [], issues = [], cells = {};
  if (!pick) return { events: events, issues: [{ type: 'layout', text: 'no weekday headings found' }], cells: cells };
  const termStart = opts.termStart != null ? mondayOf(opts.termStart) : (an.context.termStart ? termDay(an.context.termStart, opts.ref) : null);
  if (termStart == null) issues.push({ type: 'need-term' });
  const ts = termStart != null ? termStart : mondayOf(opts.ref + 7);
  const slots = [];
  for (let r = pick.header + 1; r < rows.length; r++) {
    const c0 = rows[r][0] || blankCell();
    let s = null, e = null;
    if (c0.kind === 'time') s = c0.min;
    else { const rr = parseTimeRange(c0.text || ''); if (rr) { s = rr.start; e = rr.end; } else { const tt = parseTime(c0.text || ''); if (tt) s = tt.min; } }
    slots.push({ r: r, start: s, end: e });
  }
  slots.forEach(function (sl, i) { if (sl.end == null && sl.start != null) { const nx = slots.slice(i + 1).filter(function (x) { return x.start != null; })[0]; sl.end = nx ? nx.start : sl.start + 60; } });
  const keyCount = {};
  const continued = new Set();
  let seq = 0;
  const calName = opts.calendarName || opts.defaultCalendarName || 'Timetable';
  pick.dayCols.forEach(function (dc) {
    slots.forEach(function (sl, i) {
      const cell = rows[sl.r][dc.c];
      if (!cell || !cell.text || cell.merged || sl.start == null || continued.has(sl.r + ',' + dc.c)) return;
      let endSlot = sl;
      if (cell.span && cell.span.rows > 1) endSlot = slots[Math.min(slots.length - 1, i + cell.span.rows - 1)];
      else {
        // the same text continuing down in the next slots counts as one longer class
        for (let k = i + 1; k < slots.length; k++) { const nc = rows[slots[k].r][dc.c]; if (nc && nc.text === cell.text && !nc.merged) { endSlot = slots[k]; continued.add(slots[k].r + ',' + dc.c); } else break; }
      }
      let text = cell.text, weeks = null;
      const wm = /\(?\b(?:weeks?|wks?)\s*([\d,\s\u2013-]+)\)?/i.exec(text);
      if (wm) { weeks = parseWeeks(wm[1], opts.termWeeks || 11); text = clean(text.replace(wm[0], '')); }
      const wl = weeks || rangeArr(1, opts.termWeeks || 11);
      let loc = '';
      const lm = /\s(?:@|room|rm\.?)\s*([A-Za-z0-9.\- ]+)$/i.exec(text);
      if (lm) { loc = clean(lm[0].replace(/^\s*@\s*/, '')); text = clean(text.slice(0, lm.index)); }
      const pm = !loc && /\s*\(([^)]{1,24}\d[^)]{0,8})\)\s*$/.exec(text);
      if (pm && !/week|wk/i.test(pm[1])) { loc = clean(pm[1]); text = clean(text.slice(0, pm.index)); }
      const ids = [];
      wl.forEach(function (w) {
        const id = sourceId + ':' + (seq++);
        const baseKey = calName + '|' + normKey(text) + '|' + WD3[dc.w] + '|' + hm(sl.start) + '|w' + w;
        keyCount[baseKey] = (keyCount[baseKey] || 0) + 1;
        const ev = makeEvent({ id: id, key: keyCount[baseKey] > 1 ? baseKey + '|' + keyCount[baseKey] : baseKey, calendar: calName, title: text,
          day: ts + (w - 1) * 7 + dc.w, start: sl.start, end: endSlot.end, location: loc, kind: 'class',
          src: { sourceId: sourceId, r: sl.r, c: dc.c, text: cell.text } });
        ev.week = w;
        events.push(ev); ids.push(id);
      });
      cells[sl.r + ',' + dc.c] = { role: 'shift', ids: ids, calendar: calName };
    });
  });
  return { events: events, issues: issues, cells: cells };
}

// --- fixture lists and other lines of text ---------------------------------
function cutAt(text, m) { return text.slice(0, m.index) + ' ' + text.slice(m.index + m[0].length); }

function datePrefix(words, order) {
  for (let n = Math.min(6, words.length); n >= 1; n--) {
    const p = parseDate(words.slice(0, n).join(' '), order);
    if (p && (p.invalid || (!p.rest && (p.m || (p.weekdayOnly && p.dayOfMonth != null))))) return { n: n, p: p };
  }
  return null;
}

function extractLines(lines, opts, sourceId) {
  const events = [], issues = [], cells = {};
  const allText = lines.join('\n');
  const order = opts.order || voteOrder(lines).order;
  const codes = findCodes(null, lines);
  let prevDay = null, section = '', monthCtx = null, seq = 0, yearGuessed = 0, last = null;
  const keyCount = {};
  let calName = opts.calendarName || opts.defaultCalendarName || 'Fixtures';
  let titleLine = null;
  const ref = opts.ref;
  {
    // a first line with no date names the list; a name chosen by you still wins
    const first = lines.map(clean).filter(Boolean)[0] || '';
    const isMonth = /^([A-Za-z]+)\s*(\d{4})?$/.test(first) && monthWord(first.split(' ')[0]);
    if (first && !isMonth && first.length <= 90 && !datePrefix(first.split(' '), order)) {
      const t = clean(first.split(/:|\s[\u2013-]\s/)[0]);
      if (t && t.split(' ').length <= 8) { titleLine = first; if (!opts.calendarName) calName = t; }
    }
  }
  lines.forEach(function (line0, li) {
    const line = clean(line0);
    if (!line) return;
    if (titleLine && line === titleLine && !Object.keys(cells).length) { cells[li] = { role: 'title' }; return; }
    const words = line.split(' ');
    const dp = datePrefix(words, order);
    if (!dp) {
      const mw = /^([A-Za-z]+)\s*(\d{4})?$/.exec(line);
      if (mw && monthWord(mw[1])) { monthCtx = { m: monthWord(mw[1]), y: mw[2] ? +mw[2] : null }; cells[li] = { role: 'section' }; return; }
      if (/^[A-Za-z][A-Za-z0-9/]{0,4}\s*(?:=|:)\s*\d/.test(line) && Object.keys(codes).length) { cells[li] = { role: 'skip' }; return; }
      if (words.length <= 5 && !/[.!?]$/.test(line) && !/\d{1,2}[:.]\d{2}/.test(line)) { section = line.replace(/[:\u2013-]+$/, '').trim(); cells[li] = { role: 'section', section: section }; return; }
      if (last) { last.notes = clean((last.notes ? last.notes + ' ' : '') + line); cells[li] = { role: 'note', ids: [last.id] }; return; }
      cells[li] = { role: 'skip' };
      return;
    }
    if (dp.p.invalid) { issues.push({ type: 'invalid-date', r: li, text: words.slice(0, dp.n).join(' ') }); cells[li] = { role: 'unread', reason: 'there is no such date' }; return; }
    let day, wdGiven = dp.p.wd;
    if (dp.p.weekdayOnly) {
      if (!monthCtx) { issues.push({ type: 'unread', r: li, text: line, reason: 'a day with no month' }); cells[li] = { role: 'unread', reason: 'no month' }; return; }
      const ry = monthCtx.y ? { y: monthCtx.y } : resolveYear(monthCtx.m, dp.p.dayOfMonth, dp.p.wd, { ref: ref, prev: prevDay });
      if (!ry || !validDate(ry.y, monthCtx.m, dp.p.dayOfMonth)) { issues.push({ type: 'invalid-date', r: li, text: line }); cells[li] = { role: 'unread', reason: 'there is no such date' }; return; }
      day = dayNum(ry.y, monthCtx.m, dp.p.dayOfMonth);
    } else {
      let y = dp.p.y;
      if (y == null) {
        const ry = resolveYear(dp.p.m, dp.p.d, dp.p.wd, { ref: ref, prev: prevDay });
        if (!ry) { issues.push({ type: 'invalid-date', r: li, text: words.slice(0, dp.n).join(' ') }); cells[li] = { role: 'unread', reason: 'there is no such date' }; return; }
        y = ry.y; yearGuessed++;
      }
      day = dayNum(y, dp.p.m, dp.p.d);
    }
    let rest = words.slice(dp.n).join(' ').replace(/^[\s,:|\u2013-]+/, '');
    let start = null, endMin = null, tentative = false, meet = null, meetBare = false, ha = '', location = '';
    let m = /\bmeet(?:ing)?(?:\s+at)?\s*:?\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)/i.exec(rest);
    if (m) { const tt = parseTime(m[1]); if (tt) { meet = tt.min; meetBare = !tt.half && !tt.exact; rest = cutAt(rest, m); } }
    m = /\b(?:ko|k\.o\.?|kick[- ]?off)\s*:?\s*(tbc|tba|\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)/i.exec(rest) || /(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)\s*(?:ko|k\.o\.?|kick[- ]?off)\b/i.exec(rest);
    if (m) {
      if (/tb/i.test(m[1])) tentative = true; else { const tt = parseTime(m[1]); if (tt) start = tt.min; }
      rest = cutAt(rest, m);
    }
    if (start == null && !tentative) {
      m = /(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?\s*(?:-|\u2013|to|till|until)\s*(?:\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?|late|close))/i.exec(rest);
      if (m) { const rr = parseTimeRange(m[1]); if (rr) { start = rr.start; endMin = rr.openEnd ? null : rr.end; rest = cutAt(rest, m); } }
    }
    if (start == null && !tentative) {
      m = /\b(\d{1,2}[:.]\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm))(?=$|[\s,)])/i.exec(rest);
      if (m) { const tt = parseTime(m[1]); if (tt) { start = tt.min; rest = cutAt(rest, m); } }
    }
    if (start == null && !tentative) { const tb = /\b(?:time\s+)?(?:tbc|tba)\b/i.exec(rest); if (tb) { tentative = true; rest = cutAt(rest, tb); } }
    m = /\((h|a|home|away|n)\)/i.exec(rest) || /(?:^|\s)(h|a)$/i.exec(rest.trim());
    if (m) {
      ha = m[1][0].toUpperCase();
      // "v Brighton Belles (A)  Withdean Sports Complex": what follows the mark is the venue
      const after = clean(rest.slice(m.index + m[0].length).replace(/^[\s,|\u2013-]+/, '')).replace(/\s*,(?:\s*,)+/g, ',').replace(/[\s,;|]+$/, '');
      // a status or a note after the mark ("postponed", "ref TBC", "(rearranged)") is not a place
      const notPlace = /\b(?:postpon\w*|cancel+ed|called off|abandoned|rearranged|tb[ca]|void|walkover|ref)\b|[()]/i.test(after);
      if (after && !notPlace && !/@/.test(after) && /\b(?:v|vs)\b/i.test(rest.slice(0, m.index))) {
        if (after.split(' ').length <= 8) { location = after; rest = rest.slice(0, m.index); }
        else rest = cutAt(rest, m);
      } else rest = cutAt(rest, m);
    }
    m = /\s@\s*([^,()]+)$/.exec(' ' + rest.trim());
    if (m) { location = clean(m[1]); rest = (' ' + rest.trim()).slice(0, m.index); }
    if (/^(?:no fixture|no game|no match|bye|free (?:week|weekend))\b/i.test(clean(rest))) { if (dp.p.y == null && !dp.p.weekdayOnly) yearGuessed--; cells[li] = { role: 'skip', reason: 'no fixture' }; return; }
    let title = clean(rest.replace(/\s[|\u2013-]\s/g, ' ').replace(/^[\s,|\u2013-]+|[\s,|\u2013-]+$/g, ''));
    let opponent = '';
    const om = /^(?:(.*?)\s+)?(?:v|vs\.?|versus)\s+(.+)$/i.exec(title);
    if (om) opponent = clean(om[2]);
    if (opponent && ha) title = title + ' (' + ha + ')';
    if (!title) title = section || 'Event';
    const kind = opponent || ha ? 'fixture' : 'event';
    // "meet 7.30" before an 8.15pm game is half past seven in the evening
    if (meet != null && meetBare && start != null && start >= 720 && meet < 720 && meet + 720 <= start) meet += 720;
    if (meet != null && opts.startAtMeet && start != null) { endMin = endMin != null ? endMin : start + (kind === 'fixture' ? 120 : 120); start = meet; }
    let guessedEnd = false;
    if (start != null && endMin == null) { endMin = start + (opts.defaultMinutes && opts.defaultMinutes[kind] || 120); guessedEnd = true; }
    if (endMin != null && endMin <= start) endMin += 1440;
    if (!location && ha === 'H' && opts.homeVenue) location = opts.homeVenue;
    const notes = meet != null ? 'Meet ' + hm(meet) : '';
    const cal = opts.calendarBy === 'category' && section ? section : calName;
    const id = sourceId + ':' + (seq++);
    const kc = opts.calendarBy === 'category' && section ? section : calName;
    const baseKey = opponent ? kc + '|v|' + normKey(opponent) + '|' + ha : kc + '|' + isoDate(day) + '|' + normKey(title);
    keyCount[baseKey] = (keyCount[baseKey] || 0) + 1;
    const ev = makeEvent({ id: id, key: keyCount[baseKey] > 1 ? baseKey + '|' + keyCount[baseKey] : baseKey, calendar: cal, title: title, day: day,
      start: start, end: start != null ? endMin : null, allDay: start == null, tentative: tentative, guessedEnd: guessedEnd,
      location: location, notes: notes, category: section, kind: kind, homeaway: ha, opponent: opponent, status: tentative ? 'TENTATIVE' : 'CONFIRMED',
      src: { sourceId: sourceId, r: li, c: 0, text: line } });
    if (/\b(?:postponed|cancelled|called off)\b/i.test(title)) ev.status = /cancel|called off/i.test(title) ? 'CANCELLED' : 'TENTATIVE';
    if (wdGiven != null && weekday(day) !== wdGiven) issues.push({ type: 'weekday', r: li, c: 0, text: words.slice(0, dp.n).join(' '), day: day, wd: wdGiven, ids: [id], where: 'line' });
    events.push(ev);
    last = ev;
    cells[li] = { role: 'event', ids: [id] };
    prevDay = day;
  });
  if (yearGuessed) issues.push({ type: 'year-guessed', count: yearGuessed });
  if (!events.length && lines.some(function (l) { return clean(l); })) issues.push({ type: 'no-dates', text: opts.sourceName || calName });
  return { events: events, issues: issues, cells: cells, order: order, allText: allText };
}

M.extract = { extractGrid, extractList, extractTimetable, extractLines, makeEvent, splitPeople, normKey };
