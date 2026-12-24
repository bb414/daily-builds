// ---------------------------------------------------------------------------
// Files out: iCalendar for Apple, Google and Outlook (stable IDs so a second
// file updates rather than duplicates, the time zone written in full for
// Outlook, reminders, optional weekly repeats), Google and Outlook CSV, a
// spreadsheet CSV and .xlsx, and a message per person to paste.
// ---------------------------------------------------------------------------

function icsEscape(s) { return String(s || '').replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n'); }

// Fold at 75 octets without splitting a character.
function foldLine(line) {
  const out = [];
  let cur = '', bytes = 0, limit = 75;
  for (const ch of line) {
    const cp = ch.codePointAt(0);
    const n = cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
    if (bytes + n > limit) { out.push(cur); cur = ' '; bytes = 1; limit = 75; }
    cur += ch; bytes += n;
  }
  out.push(cur);
  return out.join('\r\n');
}

function icsDate(dn) { const p = fromDayNum(dn); return pad4(p.y) + pad2(p.m) + pad2(p.d); }
function icsLocal(dn, min) { return icsDate(dn) + 'T' + pad2(Math.floor(min / 60)) + pad2(min % 60) + '00'; }
function icsUtc(ms) {
  const d = Math.floor(ms / 86400000), rem = Math.round((ms - d * 86400000) / 1000);
  return icsDate(d) + 'T' + pad2(Math.floor(rem / 3600)) + pad2(Math.floor(rem % 3600 / 60)) + pad2(rem % 60) + 'Z';
}
function fmtOffset(min) { const s = min < 0 ? '-' : '+'; const a = Math.abs(min); return s + pad2(Math.floor(a / 60)) + pad2(a % 60); }

// VTIMEZONE written from the zone's own rules for that year.
function vtimezone(tz, year) {
  if (!tz || tz === 'UTC') return [];
  const jan = offsetAt(Date.UTC(year, 0, 15), tz), jul = offsetAt(Date.UTC(year, 6, 15), tz);
  const lines = ['BEGIN:VTIMEZONE', 'TZID:' + tz];
  const names = tz === 'Europe/London' ? { std: 'GMT', dst: 'BST' } : null;
  if (jan === jul) {
    lines.push('BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:' + fmtOffset(jan), 'TZOFFSETTO:' + fmtOffset(jan));
    lines.push('END:STANDARD', 'END:VTIMEZONE');
    return lines;
  }
  const ch = clockChanges(year, tz);
  ch.forEach(function (c) {
    const toOff = offsetAt(c.ms + 60000, tz), fromOff = toOff - c.delta;
    const isDst = toOff > Math.min(jan, jul);
    const p = fromDayNum(c.day);
    const dim = daysInMonth(p.y, p.m);
    const n = p.d > dim - 7 ? -1 : Math.ceil(p.d / 7);
    const wd = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'][weekday(c.day)];
    const d1970 = nthWeekday(1970, p.m, weekday(c.day), n);
    lines.push('BEGIN:' + (isDst ? 'DAYLIGHT' : 'STANDARD'), 'DTSTART:' + icsLocal(d1970, c.atMin),
      'RRULE:FREQ=YEARLY;BYMONTH=' + p.m + ';BYDAY=' + n + wd, 'TZOFFSETFROM:' + fmtOffset(fromOff), 'TZOFFSETTO:' + fmtOffset(toOff));
    if (names) lines.push('TZNAME:' + (isDst ? names.dst : names.std));
    lines.push('END:' + (isDst ? 'DAYLIGHT' : 'STANDARD'));
  });
  lines.push('END:VTIMEZONE');
  return lines;
}

function uidFor(ev, series) {
  // an event read from someone else's calendar keeps its own ID (one per occurrence)
  if (ev.kind === 'imported' && ev.uid && /^uid:/.test(ev.key)) return ev.uid.replace(/\|/g, '-').replace(/[^\x21-\x7e]/g, '');
  return hashText((series || '') + '|' + ev.key) + '@pencilled-in';
}

function eventTitle(ev, opts) {
  let t = ev.title;
  if (ev.tentative && ev.allDay && !/tbc|tba/i.test(t)) t += ' (time TBC)';
  if (opts && opts.titlePrefix) t = opts.titlePrefix + t;
  if (opts && opts.withName && ev.calendar) t = ev.calendar + ': ' + t;
  return t;
}

// Group weekly repeats: same person, title, time, length and place on the same weekday.
function joinRepeats(events) {
  const groups = {};
  const singles = [];
  events.forEach(function (e) {
    if (e.status === 'CANCELLED' || e.kind === 'leave' || e.kind === 'imported') { singles.push(e); return; }
    const k = [e.calendar, e.title, e.allDay ? 'all' : e.start, e.allDay ? '' : (e.endDay - e.day) * 1440 + e.end - e.start, e.location, e.notes, weekday(e.day), e.status, e.category].join('\u0001');
    (groups[k] = groups[k] || []).push(e);
  });
  const series = [];
  Object.keys(groups).forEach(function (k) {
    const list = groups[k].sort(function (a, b) { return a.day - b.day; });
    // split into runs where the gaps are whole weeks, at most four
    let run = [list[0]];
    const runs = [];
    for (let i = 1; i < list.length; i++) {
      const gap = list[i].day - list[i - 1].day;
      if (gap > 0 && gap % 7 === 0 && gap <= 28) run.push(list[i]);
      else { runs.push(run); run = [list[i]]; }
    }
    runs.push(run);
    runs.forEach(function (r) {
      const steps = (r[r.length - 1].day - r[0].day) / 7 + 1;
      const missing = steps - r.length;
      if (r.length >= 3 && missing <= Math.max(1, Math.floor(r.length / 3))) {
        const present = {};
        r.forEach(function (e) { present[e.day] = true; });
        const ex = [];
        for (let d = r[0].day; d <= r[r.length - 1].day; d += 7) if (!present[d]) ex.push(d);
        series.push({ first: r[0], members: r, count: steps, exdates: ex });
      } else r.forEach(function (e) { singles.push(e); });
    });
  });
  return { series: series, singles: singles };
}

function veventLines(ev, opts, extra) {
  const tz = opts.tz || 'Europe/London';
  const L = ['BEGIN:VEVENT'];
  L.push('UID:' + (extra && extra.uid ? extra.uid : (opts.uidOverride && opts.uidOverride[ev.id]) || uidFor(ev, opts.series)));
  L.push('DTSTAMP:' + icsUtc(opts.now));
  if (ev.allDay) {
    L.push('DTSTART;VALUE=DATE:' + icsDate(ev.day));
    L.push('DTEND;VALUE=DATE:' + icsDate(Math.max(ev.endDay, ev.day + 1)));
  } else if (tz === 'UTC') {
    L.push('DTSTART:' + icsUtc(wallToUtc(ev.day, ev.start, 'UTC')));
    L.push('DTEND:' + icsUtc(wallToUtc(ev.endDay, ev.end, 'UTC')));
  } else {
    L.push('DTSTART;TZID=' + tz + ':' + icsLocal(ev.day, ev.start));
    L.push('DTEND;TZID=' + tz + ':' + icsLocal(ev.endDay, ev.end));
  }
  if (extra && extra.rrule) L.push('RRULE:' + extra.rrule);
  if (extra && extra.exdates && extra.exdates.length) {
    if (ev.allDay) L.push('EXDATE;VALUE=DATE:' + extra.exdates.map(icsDate).join(','));
    else if (tz === 'UTC') L.push('EXDATE:' + extra.exdates.map(function (d) { return icsUtc(wallToUtc(d, ev.start, 'UTC')); }).join(','));
    else L.push('EXDATE;TZID=' + tz + ':' + extra.exdates.map(function (d) { return icsLocal(d, ev.start); }).join(','));
  }
  L.push('SUMMARY:' + icsEscape(eventTitle(ev, opts)));
  if (ev.location) L.push('LOCATION:' + icsEscape(ev.location));
  const desc = [];
  if (ev.notes) desc.push(ev.notes);
  if (opts.describeSource && ev.src && ev.src.text && ev.kind !== 'imported') desc.push('From the ' + (opts.sourceWord || 'schedule') + ': ' + ev.src.text);
  if (desc.length) L.push('DESCRIPTION:' + icsEscape(desc.join('\n')));
  if (ev.category) L.push('CATEGORIES:' + icsEscape(ev.category));
  const status = extra && extra.cancel ? 'CANCELLED' : ev.tentative ? 'TENTATIVE' : ev.status || 'CONFIRMED';
  L.push('STATUS:' + status);
  L.push('TRANSP:' + (ev.allDay && ev.kind !== 'leave' ? 'TRANSPARENT' : 'OPAQUE'));
  L.push('SEQUENCE:' + (extra && extra.seq != null ? extra.seq : (ev.seq || 0)));
  L.push('X-PENCILLED-KEY:' + icsEscape(ev.key));
  if (ev.calendar) L.push('X-PENCILLED-CALENDAR:' + icsEscape(ev.calendar));
  const alarm = ev.alarm != null ? ev.alarm : opts.alarm;
  if (alarm != null && alarm !== '' && alarm >= 0 && !(extra && extra.cancel) && !(ev.allDay && opts.noAllDayAlarms)) {
    L.push('BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + icsEscape(eventTitle(ev, opts)), 'TRIGGER:-PT' + alarm + 'M', 'END:VALARM');
  }
  L.push('END:VEVENT');
  return L;
}

// opts: { name, tz, now (ms), series, alarm (minutes or null), titlePrefix, join (weekly repeats), cancelled: [events], seqFor: fn }
function toICS(events, opts) {
  opts = Object.assign({ tz: 'Europe/London', now: Date.UTC(2027, 0, 1, 12, 0, 0) }, opts || {});
  const live = events.filter(function (e) { return e.status !== 'CANCELLED'; }).slice().sort(function (a, b) { return a.day - b.day || (a.start || 0) - (b.start || 0) || (a.calendar < b.calendar ? -1 : a.calendar > b.calendar ? 1 : 0); });
  const L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Pencilled in//Schedules to calendars//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH'];
  if (opts.name) L.push('X-WR-CALNAME:' + icsEscape(opts.name));
  if (opts.tz !== 'UTC') L.push('X-WR-TIMEZONE:' + opts.tz);
  const years = live.concat(opts.cancelled || []).map(function (e) { return fromDayNum(e.day).y; });
  const year = years.length ? years[0] : 2027;
  if (live.some(function (e) { return !e.allDay; }) || (opts.cancelled || []).some(function (e) { return !e.allDay; })) vtimezone(opts.tz, year).forEach(function (l) { L.push(l); });
  const seqFor = opts.seqFor || function (e) { return e.seq || 0; };
  if (opts.join) {
    const j = joinRepeats(live);
    j.series.forEach(function (s) {
      const ev = s.first;
      // the series keeps its ID when a week is added or dropped, so a fresh copy replaces the old one
      const uid = hashText((opts.series || '') + '|series|' + [ev.calendar, ev.title, ev.allDay ? 'all' : ev.start, WD3[weekday(ev.day)], ev.location, ev.day].join('|')) + '@pencilled-in';
      veventLines(ev, opts, { uid: uid, rrule: 'FREQ=WEEKLY;COUNT=' + s.count, exdates: s.exdates, seq: seqFor(ev) }).forEach(function (l) { L.push(l); });
    });
    j.singles.sort(function (a, b) { return a.day - b.day || (a.start || 0) - (b.start || 0); }).forEach(function (ev) { veventLines(ev, opts, { seq: seqFor(ev) }).forEach(function (l) { L.push(l); }); });
  } else {
    live.forEach(function (ev) { veventLines(ev, opts, { seq: seqFor(ev) }).forEach(function (l) { L.push(l); }); });
  }
  (opts.cancelled || []).forEach(function (ev) { veventLines(ev, opts, { cancel: true, seq: seqFor(ev) }).forEach(function (l) { L.push(l); }); });
  L.push('END:VCALENDAR');
  return L.map(foldLine).join('\r\n') + '\r\n';
}

// --- spreadsheets -----------------------------------------------------------------
function csvField(v) {
  const s = v == null ? '' : String(v);
  return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function toCSV(rows) { return rows.map(function (r) { return r.map(csvField).join(','); }).join('\r\n') + '\r\n'; }

function sortedLive(events) {
  return events.filter(function (e) { return e.status !== 'CANCELLED'; }).slice().sort(function (a, b) {
    return (a.calendar < b.calendar ? -1 : a.calendar > b.calendar ? 1 : 0) || a.day - b.day || (a.start || 0) - (b.start || 0);
  });
}

function eventRows(events, tz) {
  const rows = [['Calendar', 'Date', 'Day', 'Start', 'End', 'Ends next day', 'Hours', 'Title', 'Location', 'Category', 'Status', 'Notes']];
  sortedLive(events).forEach(function (e) {
    const mins = realMinutes(e, tz || 'Europe/London');
    rows.push([e.calendar, isoDate(e.day), WD3[weekday(e.day)], e.allDay ? '' : hm(e.start), e.allDay ? '' : hm(e.end), e.endDay > e.day && !e.allDay ? 'yes' : '',
      e.allDay ? '' : (Math.round(mins / 60 * 100) / 100).toFixed(2), e.title, e.location, e.category, e.tentative ? 'Tentative' : 'Confirmed', e.notes]);
  });
  return rows;
}

function toGoogleCSV(events, opts) {
  opts = opts || {};
  const rows = [['Subject', 'Start Date', 'Start Time', 'End Date', 'End Time', 'All Day Event', 'Description', 'Location', 'Private']];
  sortedLive(events).forEach(function (e) {
    rows.push([eventTitle(e, opts), usDate(e.day), e.allDay ? '' : hm12(e.start), e.allDay ? usDate(Math.max(e.day, e.endDay - 1)) : usDate(e.endDay), e.allDay ? '' : hm12(e.end),
      e.allDay ? 'True' : 'False', e.notes || '', e.location || '', 'False']);
  });
  return toCSV(rows);
}

function toOutlookCSV(events, opts) {
  opts = opts || {};
  const fmt = opts.dateOrder === 'mdy' ? usDate : ukDate;
  const rows = [['Subject', 'Start Date', 'Start Time', 'End Date', 'End Time', 'All day event', 'Reminder on/off', 'Reminder Date', 'Reminder Time', 'Categories', 'Description', 'Location', 'Show time as']];
  sortedLive(events).forEach(function (e) {
    const rem = opts.alarm != null && opts.alarm !== '' && !e.allDay;
    let remDay = e.day, remMin = e.allDay ? 0 : e.start - (+opts.alarm || 0);
    while (remMin < 0) { remMin += 1440; remDay--; }
    rows.push([eventTitle(e, opts), fmt(e.day), e.allDay ? '' : hm(e.start) + ':00', e.allDay ? fmt(Math.max(e.day + 1, e.endDay)) : fmt(e.endDay), e.allDay ? '' : hm(e.end) + ':00',
      e.allDay ? 'True' : 'False', rem ? 'True' : 'False', rem ? fmt(remDay) : '', rem ? hm(remMin) + ':00' : '', e.category || '', e.notes || '', e.location || '', e.allDay && e.kind !== 'leave' ? '0' : '2']);
  });
  return toCSV(rows);
}

// A real .xlsx: dates as dates, times as times, hours as numbers, a frozen heading row.
function xmlEsc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, ''); }
function colName(i) { let s = ''; i++; while (i) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; }
// sheets: [{ name, rows: [[value]], types: ['text'|'date'|'time'|'number'], widths }]
function toXLSX(sheets) {
  const files = [];
  const ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
    '<Default Extension="xml" ContentType="application/xml"/>',
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'];
  sheets.forEach(function (s, i) { ct.push('<Override PartName="/xl/worksheets/sheet' + (i + 1) + '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'); });
  ct.push('</Types>');
  files.push({ name: '[Content_Types].xml', data: ct.join('') });
  files.push({ name: '_rels/.rels', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>' });
  const wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'];
  const rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'];
  sheets.forEach(function (s, i) {
    wb.push('<sheet name="' + xmlEsc(s.name.slice(0, 31).replace(/[\\/?*[\]:]/g, ' ')) + '" sheetId="' + (i + 1) + '" r:id="rId' + (i + 1) + '"/>');
    rels.push('<Relationship Id="rId' + (i + 1) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet' + (i + 1) + '.xml"/>');
  });
  wb.push('</sheets></workbook>');
  rels.push('<Relationship Id="rId' + (sheets.length + 1) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>');
  files.push({ name: 'xl/workbook.xml', data: wb.join('') });
  files.push({ name: 'xl/_rels/workbook.xml.rels', data: rels.join('') });
  files.push({ name: 'xl/styles.xml', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
    '<numFmts count="3"><numFmt numFmtId="164" formatCode="ddd dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="hh:mm"/><numFmt numFmtId="166" formatCode="0.00"/></numFmts>' +
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>' +
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>' +
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' +
    '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>' +
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>' +
    '<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' });
  const epoch = dayNum(1899, 12, 30);
  sheets.forEach(function (s, i) {
    const x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
      '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'];
    if (s.widths) { x.push('<cols>'); s.widths.forEach(function (w, c) { x.push('<col min="' + (c + 1) + '" max="' + (c + 1) + '" width="' + w + '" customWidth="1"/>'); }); x.push('</cols>'); }
    x.push('<sheetData>');
    s.rows.forEach(function (row, r) {
      x.push('<row r="' + (r + 1) + '">');
      row.forEach(function (v, c) {
        const ref = colName(c) + (r + 1);
        const t = r === 0 ? 'head' : (s.types && s.types[c]) || 'text';
        if (v === '' || v == null) return;
        if (t === 'date' && typeof v === 'number') x.push('<c r="' + ref + '" s="2"><v>' + (v - epoch) + '</v></c>');
        else if (t === 'time' && typeof v === 'number') x.push('<c r="' + ref + '" s="3"><v>' + (v / 1440) + '</v></c>');
        else if (t === 'number' && v !== '' && !isNaN(+v)) x.push('<c r="' + ref + '" s="4"><v>' + (+v) + '</v></c>');
        else x.push('<c r="' + ref + '" t="inlineStr"' + (r === 0 ? ' s="1"' : '') + '><is><t xml:space="preserve">' + xmlEsc(v) + '</t></is></c>');
      });
      x.push('</row>');
    });
    x.push('</sheetData></worksheet>');
    files.push({ name: 'xl/worksheets/sheet' + (i + 1) + '.xml', data: x.join('') });
  });
  return writeZip(files);
}

function eventsSheet(events, tz) {
  const rows = [['Calendar', 'Date', 'Start', 'End', 'Ends next day', 'Hours', 'Title', 'Location', 'Category', 'Status', 'Notes']];
  sortedLive(events).forEach(function (e) {
    rows.push([e.calendar, e.day, e.allDay ? '' : e.start, e.allDay ? '' : e.end, e.endDay > e.day && !e.allDay ? 'yes' : '',
      e.allDay ? '' : Math.round(realMinutes(e, tz) / 60 * 100) / 100, e.title, e.location, e.category, e.tentative ? 'Tentative' : 'Confirmed', e.notes]);
  });
  return { name: 'Events', rows: rows, types: ['text', 'date', 'time', 'time', 'text', 'number', 'text', 'text', 'text', 'text', 'text'], widths: [18, 16, 8, 8, 8, 8, 30, 24, 14, 11, 40] };
}

// --- the rota back out, corrected ---------------------------------------------------------
// People down the side, days across, one cell each: the code where the times still match
// it, the times where they do not, the leave word for leave. Built from the checked entries,
// so fixes and hand changes are in it. opts: { calendars (in order), from, to, codes, tz }
function rotaRows(events, opts) {
  opts = opts || {};
  const tz = opts.tz || 'Europe/London';
  const live = events.filter(function (e) { return e.status !== 'CANCELLED'; });
  const days = live.map(function (e) { return e.day; });
  if (!days.length) return { header: [], rows: [], days: [] };
  const from = opts.from != null ? opts.from : Math.min.apply(null, days);
  const to = Math.min(opts.to != null ? opts.to : Math.max.apply(null, days), from + 34);
  const span = [];
  for (let d = from; d <= to; d++) span.push(d);
  const order = opts.calendars || Array.from(new Set(live.map(function (e) { return e.calendar; })));
  const codes = opts.codes || {};
  const codeFor = function (e) {
    if (e.code && codes[e.code] && codes[e.code].start === e.start && codes[e.code].end % 1440 === e.end && (e.endDay > e.day) === (codes[e.code].end >= 1440)) return e.code;
    return null;
  };
  const rows = order.map(function (name) {
    const mine = live.filter(function (e) { return e.calendar === name; });
    let mins = 0;
    const cells = span.map(function (d) {
      const today = mine.filter(function (e) { return e.day === d; }).sort(function (a, b) { return (a.start || 0) - (b.start || 0); });
      if (!today.length) return '';
      return today.map(function (e) {
        if (e.allDay) return e.title;
        mins += realMinutes(e, tz);
        return codeFor(e) || hm(e.start) + '-' + hm(e.end);
      }).join(', ');
    });
    return { name: name, cells: cells, minutes: mins };
  });
  const header = ['Name'].concat(span.map(function (d) { return shortDate(d); }), ['Hours']);
  return { header: header, rows: rows, days: span };
}

function rotaSheet(events, opts) {
  const g = rotaRows(events, opts);
  const out = [];
  if (opts && opts.title) out.push([opts.title]);
  const head = g.header;
  out.push(head);
  g.rows.forEach(function (r) { out.push([r.name].concat(r.cells, [Math.round(r.minutes / 60 * 100) / 100])); });
  const keys = Object.keys((opts && opts.codes) || {}).filter(function (k) { const c = opts.codes[k]; return c && !c.off && c.start != null; });
  if (keys.length) {
    out.push([]);
    keys.forEach(function (k) { const c = opts.codes[k]; out.push([k + ' = ' + (c.label ? c.label + ', ' : '') + hm(c.start) + '-' + hm(c.end % 1440)]); });
  }
  const types = ['text'].concat(g.days.map(function () { return 'text'; }), ['number']);
  return { name: 'Rota', rows: out, types: types, widths: [20].concat(g.days.map(function () { return 13; }), [8]), grid: g };
}

// --- a message each person can be sent -------------------------------------------------
function firstName(name) {
  const n = clean(name);
  if (/^(?:row \d+|calendar|fixtures|timetable|not assigned)$/i.test(n)) return '';
  if (/\b(?:xv|xi|team|squad|1st|2nd|3rd|u\d+s?|under|vets|ladies|men|women|club|rfc|fc|society|soc|choir|choral|committee|calendar|timetable|fixtures|rota|school|church|group|work|office|league|cup|union|association)\b/i.test(n) || /\d/.test(n) || n.split(/\s+/).length > 3) return '';
  return n.split(/\s+/)[0];
}
function personMessage(name, events, opts) {
  opts = opts || {};
  const tz = opts.tz || 'Europe/London';
  const live = events.filter(function (e) { return e.status !== 'CANCELLED'; }).sort(function (a, b) { return a.day - b.day || (a.start || 0) - (b.start || 0); });
  if (!live.length) return '';
  const fn = firstName(name);
  const shifts = live.filter(function (e) { return e.kind === 'shift'; });
  const what = shifts.length && shifts.length >= live.length / 2 ? 'shifts' : live.every(function (e) { return e.kind === 'fixture'; }) ? 'fixtures' : 'dates';
  const lines = [];
  const span = live.length ? (live[0].day === live[live.length - 1].day ? shortDate(live[0].day) : shortDate(live[0].day) + ' to ' + shortDate(live[live.length - 1].day)) : '';
  lines.push((fn ? 'Hi ' + fn + ', ' : '') + (fn ? 'here are your ' : 'Here are the ') + what + (opts.label ? ' for ' + opts.label : span ? ' for ' + span : '') + ':');
  live.forEach(function (e) {
    let l = shortDate(e.day) + '  ' + (e.allDay ? (e.tentative ? 'time TBC' : 'all day') : hm(e.start) + '\u2013' + hm(e.end)) + '  ' + e.title;
    if (e.location && what !== 'shifts') l += ' (' + e.location + ')';
    lines.push(l);
  });
  if (shifts.length) {
    const mins = shifts.reduce(function (a, e) { return a + realMinutes(e, tz); }, 0);
    lines.push(plural(shifts.length, 'shift') + ', ' + hoursText(mins) + ' in all.');
  }
  if (opts.fileNote !== false) lines.push('The attached calendar file adds ' + (live.length === 1 ? 'it' : 'them') + ' to your phone: open it and choose Add All.');
  return lines.join('\n');
}

M.output = { rotaRows, rotaSheet, toICS, foldLine, icsEscape, vtimezone, joinRepeats, uidFor, eventTitle, toCSV, eventRows, toGoogleCSV, toOutlookCSV, toXLSX, eventsSheet, personMessage, firstName, icsUtc };
