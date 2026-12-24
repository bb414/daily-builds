// ---------------------------------------------------------------------------
// A working session: the schedules you opened, how each was read, the fixes
// you made, and what you sent last time. build() runs the whole job from
// files to events to checks; the page only draws what it returns.
// ---------------------------------------------------------------------------

function defaultSettings(today) {
  return { tz: 'Europe/London', ref: today != null ? today : dayNum(2027, 1, 1), restHours: 11, region: 'england-wales',
    includeLeave: true, alarm: 60, titlePrefix: '', join: false, series: '', startAtMeet: false, me: '',
    defaultMinutes: { fixture: 120, event: 120, class: 60 }, openEndMinutes: 240 };
}

function newState(today) {
  return { sources: [], settings: defaultSettings(today), overrides: {}, dismissed: {}, previous: null, sent: null, hoursRules: [], added: [], nextId: 1 };
}

const SHEET_EXT = { csv: 1, tsv: 1, txt: 1, text: 1, xlsx: 1, xlsm: 1, ods: 1, docx: 1, html: 1, htm: 1, ics: 1, ical: 1, ifb: 1, vcs: 1, zip: 1, json: 1, tab: 1, prn: 1 };

// Turn one file into one or more sources. Never throws: problems come back as a source with an error.
function sourcesFromFile(state, name, bytes, depth) {
  depth = depth || 0;
  const ext = fileExt(name);
  const out = [];
  const mk = function (o) { const s = Object.assign({ id: 's' + (state.nextId++), name: baseName(name), opts: {} }, o); out.push(s); return s; };
  try {
    if (!bytes || !bytes.length) { mk({ kind: 'error', error: 'The file is empty.' }); return out; }
    if (isZip(bytes)) {
      const entries = readZip(bytes);
      if (zipEntry(entries, 'xl/workbook.xml')) { const sheets = readXLSX(entries); mk({ kind: 'sheet', tables: sheets, how: 'Excel workbook', bytes: bytes }); return out; }
      if (zipEntry(entries, 'content.xml') && zipEntry(entries, 'mimetype')) { mk({ kind: 'sheet', tables: readODS(entries), how: 'OpenDocument spreadsheet', bytes: bytes }); return out; }
      if (zipEntry(entries, 'word/document.xml')) {
        // a Word document: its tables if they hold a schedule, otherwise its lines of text
        const doc = readDOCX(entries);
        const lines = doc.lines.filter(function (l) { return clean(l); });
        const st = { ref: state.settings ? state.settings.ref : undefined };
        const useful = doc.tables.filter(function (t) { const an = analyseTable(t, st); return an.pick && an.pick.score >= 0.5; });
        if (useful.length) mk({ kind: 'sheet', tables: useful, how: 'tables in a Word document', bytes: bytes, docLines: lines });
        else if (lines.length) mk({ kind: 'lines', lines: doc.lines, how: 'lines of a Word document', bytes: bytes });
        else mk({ kind: 'error', error: 'This Word document has no tables or text with dates in it.' });
        return out;
      }
      if (depth > 1) { mk({ kind: 'error', error: 'A zip inside a zip inside a zip: unzip it first.' }); return out; }
      const inner = entries.filter(function (e) { return !/(^|\/)(__MACOSX|\.)/.test(e.name) && Object.prototype.hasOwnProperty.call(SHEET_EXT, fileExt(e.name)); });
      if (!inner.length) { mk({ kind: 'error', error: 'This zip has no schedules or calendar files in it.' }); return out; }
      inner.forEach(function (e) {
        let b;
        try { b = e.bytes(); } catch (err) { mk({ kind: 'error', name: baseName(e.name), error: err.message }); return; }
        sourcesFromFile(state, e.name, b, depth + 1).forEach(function (s) { s.fromZip = baseName(name); out.push(s); });
      });
      return out;
    }
    if (/^%PDF/.test(String.fromCharCode.apply(null, bytes.subarray(0, 4)))) {
      mk({ kind: 'error', error: 'This is a PDF. Open it, select the table or the list of dates, copy it and paste it into the box here; the columns are worked out from the copied text.' });
      return out;
    }
    if (bytes[0] === 0xd0 && bytes[1] === 0xcf && bytes[2] === 0x11 && bytes[3] === 0xe0) {
      mk({ kind: 'error', error: 'This is an old Excel .xls file (or another old Office file). Open it and save it as .xlsx or CSV, then open that here.' });
      return out;
    }
    const dec = decodeText(bytes);
    return out.concat(sourcesFromText(state, name, dec.text, dec.encoding));
  } catch (err) {
    mk({ kind: 'error', error: err && err.message ? err.message : 'This file could not be read.' });
    return out;
  }
}

function sourcesFromText(state, name, text, encoding) {
  const ext = fileExt(name);
  const s = { id: 's' + (state.nextId++), name: baseName(name), opts: {}, encoding: encoding || '' };
  if (/BEGIN:VCALENDAR/i.test(text.slice(0, 2000))) { s.kind = 'ics'; s.text = text; s.how = /VERSION:1\.0/.test(text) ? 'vCalendar 1.0 file' : 'calendar file'; return [s]; }
  if (/^\s*\{/.test(text) && /"app"\s*:\s*"pencilled-in"/.test(text.slice(0, 400))) { s.kind = 'project'; s.text = text; return [s]; }
  if (ext === 'html' || ext === 'htm' || /^\s*(<!doctype html|<html)/i.test(text.slice(0, 500))) {
    const tables = readHTMLTables(text);
    if (tables.length) { s.kind = 'sheet'; s.tables = tables; s.how = 'tables in a web page'; s.text = text; return [s]; }
    s.kind = 'lines'; s.lines = text.replace(/<(script|style)[\s\S]*?<\/\1>/gi, '').replace(/<br\s*\/?>|<\/(p|div|li|tr|h\d)>/gi, '\n').replace(/<[^>]+>/g, ' ').split(/\n/).map(function (l) { return decodeEntities(l); });
    s.how = 'text of a web page'; s.text = text; return [s];
  }
  const pasted = readPastedText(text);
  if (pasted.kind === 'table') { s.kind = 'sheet'; s.tables = [{ name: stem(name) || 'Pasted table', rows: pasted.rows }]; s.how = pasted.how; s.text = text; return [s]; }
  if (pasted.kind === 'lines') { s.kind = 'lines'; s.lines = pasted.lines; s.how = 'lines of text'; s.text = text; return [s]; }
  s.kind = 'error'; s.error = 'There is nothing in this file.';
  return [s];
}

function bestTable(src, settings) {
  let best = 0, bestScore = -1;
  (src.tables || []).forEach(function (t, i) {
    if (t.hidden) return;
    const an = analyseTable(t, { ref: settings.ref });
    const sc = an.pick ? an.pick.score + Math.min(0.2, t.rows.length / 500) : 0;
    if (sc > bestScore) { bestScore = sc; best = i; }
  });
  return best;
}

function calendarNameFor(src) {
  const t = clean(stem(src.name).replace(/[-_]+/g, ' ').replace(/\(\d+\)/g, ' ').replace(/^(?:\s*copy of\s+)+/i, '')
    .replace(/\b(?:v\d+|final|draft|revised|copy|new|latest|updated|pasted|export|exported|saved|download|downloaded|from email)\b/gi, ''));
  return t ? t[0].toUpperCase() + t.slice(1) : 'Calendar';
}

// Read one source with its own options. Returns { layout, analysis, events, issues, cells, columns, header, ... }.
function readSource(src, settings) {
  const o = src.opts || {};
  const base = { ref: settings.ref, includeLeave: settings.includeLeave, defaultMinutes: settings.defaultMinutes, openEndMinutes: settings.openEndMinutes,
    startAtMeet: settings.startAtMeet, calendarName: o.calendarName, defaultCalendarName: calendarNameFor(src), sourceName: src.name, order: o.order, weekStart: o.weekStart, termStart: o.termStart,
    termWeeks: o.termWeeks, codes: o.codes, calendarBy: o.calendarBy, homeVenue: o.homeVenue, tz: settings.tz };
  if (src.kind === 'error' || src.kind === 'project') return { layout: 'none', events: [], issues: [], cells: {} };
  if (src.kind === 'ics') {
    const r = icsToEvents(src.text, { tz: settings.tz, ref: settings.ref, calendarName: o.calendarName, defaultCalendarName: calendarNameFor(src) }, src.id);
    return { layout: 'calendar', events: r.events, issues: r.issues, cells: {}, calendarNames: r.calendarNames };
  }
  if (src.kind === 'lines') {
    const r = extractLines(src.lines, base, src.id);
    return { layout: 'lines', events: r.events, issues: r.issues, cells: r.cells, order: r.order };
  }
  if (src.tableIndex == null) src.tableIndex = bestTable(src, settings);
  const table = src.tables[src.tableIndex] || src.tables[0];
  // a web page's table caption names the calendar better than the file name does
  if (!o.calendarName && src.how === 'tables in a web page' && table && table.name && table.name !== 'Table') base.defaultCalendarName = clean(table.name.split(/:|\s[\u2013-]\s/)[0]);
  if (!table || !table.rows.length) return { layout: 'none', events: [], issues: [{ type: 'unread', text: 'this sheet is empty' }], cells: {} };
  const an = analyseTable(table, { order: o.order, ref: settings.ref });
  let layout = o.layout || an.layout;
  // text lined up with spaces and no headings is usually a list of lines (a fixture list copied from a page)
  if (!o.layout && src.how === 'columns lined up with spaces' && layout === 'list' && an.pick && an.pick.header < 0) layout = 'lines';
  let r;
  // a Word document's first line ("Open day volunteers: ...") names entries that have no title of their own
  if (src.docLines && src.docLines.length) base.titleFallback = clean(src.docLines[0].split(/:|\s[\u2013-]\s/)[0]).slice(0, 60);
  if (layout === 'grid-people') r = extractGrid(table.rows, an, base, src.id);
  else if (layout === 'grid-dates') {
    const t = transpose(table.rows);
    const an2 = Object.assign({}, an, { codes: findCodes(table.rows) });
    r = extractGrid(t, an2, base, src.id, function (rr, cc) { return { r: cc, c: rr }; });
  } else if (layout === 'timetable') r = extractTimetable(table.rows, an, base, src.id);
  else if (layout === 'list') r = extractList(table.rows, an, Object.assign({}, base, { roles: o.roles, header: o.header }), src.id);
  else if (layout === 'lines') {
    const lines = src.lines || (src.text && src.how === 'columns lined up with spaces' ? src.text.replace(/\r\n?/g, '\n').split('\n') : null) ||
      table.rows.map(function (row) { return row.map(function (c) { return c.text; }).filter(Boolean).join('  '); });
    r = extractLines(lines, base, src.id);
    // map line numbers back to rows
    const cells = {};
    Object.keys(r.cells).forEach(function (k) { cells[k] = r.cells[k]; });
    r.cells = cells;
  } else {
    // nothing recognised: try it as lines of text before giving up
    const lines = table.rows.map(function (row) { return row.map(function (c) { return c.text; }).filter(Boolean).join('  '); });
    r = extractLines(lines, base, src.id);
    if (r.events.length) layout = 'lines';
    else return { layout: 'none', analysis: an, events: [], issues: [{ type: 'no-dates', text: src.name }], cells: {} };
  }
  return Object.assign({ layout: layout, analysis: an, table: table }, r);
}

function applyOverride(e, ov) {
  if (!ov) return e;
  if (ov.drop) return null;
  const x = Object.assign({}, e);
  if (ov.day != null) { const shift = ov.day - e.day; x.day = ov.day; x.endDay = e.endDay + shift; x.movedDay = true; }
  if (ov.allDay === true) { x.allDay = true; x.start = null; x.end = null; x.endDay = x.day + 1; x.tentative = false; }
  else if (ov.start != null) {
    // a time set by hand: the entry is timed and certain from now on
    x.allDay = false; x.tentative = false; x.guessedEnd = false; x.openEnd = false;
    x.start = ov.start;
    const end = ov.end != null ? ov.end : (e.end != null ? e.end : ov.start + 60);
    x.end = end % 1440; x.endDay = end <= ov.start ? x.day + 1 : x.day;
    if (x.status === 'TENTATIVE') x.status = 'CONFIRMED';
  } else if (ov.end != null && x.start != null) { x.end = ov.end; x.endDay = ov.end <= x.start ? x.day + 1 : x.day; x.openEnd = false; }
  if (ov.title) x.title = ov.title;
  if (ov.location != null) x.location = ov.location;
  if (ov.calendar) x.calendar = ov.calendar;
  x.fixed = true;
  if (ov.byHand) x.byHand = true;
  return x;
}

// Entries added by hand live in the session (and the project file), keyed so they keep their IDs.
function addedEvents(state) {
  return (state.added || []).map(function (a) {
    const ev = makeEvent({ id: 'added:' + a.n, key: 'added|' + a.n, calendar: a.calendar, title: a.title, day: a.day, start: a.allDay ? null : a.start,
      end: a.allDay ? null : (a.end <= a.start ? a.end + 1440 : a.end), allDay: !!a.allDay, location: a.location, notes: a.notes, kind: a.kind || 'event',
      src: { sourceId: 'added', text: 'added by hand' } });
    ev.byHand = true;
    return ev;
  });
}
function addEvent(state, a) {
  state.added = state.added || [];
  // numbers are never reused, so a fix made to a removed entry cannot land on a new one
  const n = Math.max(state.addedNext || 1, state.added.reduce(function (m, x) { return Math.max(m, x.n + 1); }, 1));
  state.addedNext = n + 1;
  state.added.push(Object.assign({ n: n }, a));
  return 'added:' + n;
}
function removeAdded(state, id) { state.added = (state.added || []).filter(function (a) { return 'added:' + a.n !== id; }); }
function editEvent(state, built, id, changes) {
  const k = keyOfId(built, id);
  if (!k) return;
  if (/^added#/.test(k)) {
    const a = (state.added || []).filter(function (x) { return 'added:' + x.n === id; })[0];
    if (a) Object.keys(changes).forEach(function (c) { if (c !== 'byHand') a[c] = changes[c]; });
    return;
  }
  state.overrides[k] = Object.assign({}, state.overrides[k], changes, { byHand: true });
}
function revertEvent(state, built, id) { const k = keyOfId(built, id); if (k) delete state.overrides[k]; }

function build(state) {
  const settings = state.settings;
  const per = {};
  const all = [], issues = [];
  const names = {};
  state.sources.forEach(function (src) {
    names[src.id] = src.name;
    if (src.excluded || src.role === 'previous') return;
    let r;
    try { r = readSource(src, settings); }
    catch (err) { r = { layout: 'none', events: [], issues: [{ type: 'unread', text: src.name, reason: err.message }], cells: {} }; }
    per[src.id] = r;
    r.events.forEach(function (e) { all.push(e); });
    r.issues.forEach(function (i) { issues.push(Object.assign({ sourceId: src.id }, i)); });
  });
  const renames = settings.renames || {};
  const events = [];
  addedEvents(state).forEach(function (e) { all.push(e); });
  names.added = 'added by hand';
  all.forEach(function (e) {
    const ov = state.overrides[(e.src ? e.src.sourceId : '') + '#' + e.key];
    const x = applyOverride(e, ov);
    if (!x) return;
    if (renames[x.calendar]) x.calendar = renames[x.calendar];
    events.push(x);
  });
  // entries left out by hand can all be put back from Check
  const dropped = Object.keys(state.overrides).filter(function (k) { return state.overrides[k] && state.overrides[k].drop; }).length;
  if (dropped) issues.push({ type: 'left-out', count: dropped });
  const fixedIds = Object.create(null);
  events.forEach(function (e) { if (e.fixed && e.movedDay) fixedIds[e.id] = true; });
  const findings = runChecks(events, issues, { tz: settings.tz, ref: settings.ref, restHours: settings.restHours, region: settings.region, sources: names, me: settings.me })
    .filter(function (f) { return !state.dismissed[f.id]; })
    // a day that was moved to match its weekday is settled
    .filter(function (f) { return !(f.type === 'weekday' && f.ids && f.ids.length && f.ids.every(function (id) { return fixedIds[id]; })); });
  const calendars = summariseCalendars(events, settings.tz);
  return { events: events, findings: findings, calendars: calendars, per: per };
}

function summariseCalendars(events, tz) {
  const order = [], map = Object.create(null);
  events.forEach(function (e) {
    if (e.status === 'CANCELLED') return;
    if (!map[e.calendar]) { map[e.calendar] = { name: e.calendar, count: 0, minutes: 0, shifts: 0, first: e.day, last: e.day, kinds: {} }; order.push(e.calendar); }
    const c = map[e.calendar];
    c.count++;
    c.kinds[e.kind] = (c.kinds[e.kind] || 0) + 1;
    if (e.kind === 'shift') { c.shifts++; c.minutes += realMinutes(e, tz); }
    if (e.day < c.first) c.first = e.day;
    const lastDay = e.allDay ? Math.max(e.day, e.endDay - 1) : e.endDay;
    if (lastDay > c.last) c.last = lastDay;
  });
  return order.map(function (n) { return map[n]; });
}

// --- fixes from the Check view -------------------------------------------------------------
function keyOfId(build, id) {
  const e = build.events.filter(function (x) { return x.id === id; })[0];
  return e ? (e.src ? e.src.sourceId : '') + '#' + e.key : null;
}
function applyFix(state, built, finding, fixId) {
  const ids = finding.ids || [];
  if (fixId === 'keep') { state.dismissed[finding.id] = true; return; }
  let m = /^move:(-?\d+)$/.exec(fixId);
  if (m) {
    const day = +m[1];
    ids.forEach(function (id) { const k = keyOfId(built, id); if (k) state.overrides[k] = Object.assign({}, state.overrides[k], { day: day }); });
    return;
  }
  m = /^drop:(.+)$/.exec(fixId);
  if (m) { const k = keyOfId(built, m[1]); if (k) state.overrides[k] = { drop: true }; return; }
  if (fixId === 'drop-all') { ids.forEach(function (id) { const k = keyOfId(built, id); if (k) state.overrides[k] = { drop: true }; }); return; }
  m = /^end:(\d+)$/.exec(fixId);
  if (m) { ids.forEach(function (id) { const k = keyOfId(built, id); if (k) state.overrides[k] = Object.assign({}, state.overrides[k], { end: +m[1] }); }); return; }
  if (fixId === 'code-off' && finding.sourceId) { setCode(state, finding.sourceId, finding.code, { off: true }); return; }
  if (fixId === 'restore-dropped') { Object.keys(state.overrides).forEach(function (k) { if (state.overrides[k] && state.overrides[k].drop) delete state.overrides[k]; }); return; }
}
function sourceById(state, id) { return state.sources.filter(function (s) { return s.id === id; })[0]; }
function setCode(state, sourceId, code, def) {
  const s = sourceById(state, sourceId);
  if (!s) return;
  s.opts.codes = Object.assign({}, s.opts.codes);
  s.opts.codes[String(code).toUpperCase()] = def;
}
function setSourceOpt(state, sourceId, key, value) {
  const s = sourceById(state, sourceId);
  if (!s) return;
  if (value == null || value === '') delete s.opts[key]; else s.opts[key] = value;
}

// --- what was sent, for next time's Changes -------------------------------------------------
function snapshot(events) {
  return events.filter(function (e) { return e.status !== 'CANCELLED'; }).map(function (e) {
    return { key: e.key, calendar: e.calendar, title: e.title, day: e.day, start: e.start, end: e.end, endDay: e.endDay, allDay: e.allDay,
      location: e.location, tentative: e.tentative, seq: e.seq || 0, kind: e.kind, id: 'sent:' + e.id, notes: e.notes, category: e.category };
  });
}
function previousEvents(state) {
  const prev = state.sources.filter(function (s) { return s.role === 'previous'; })[0];
  if (prev) {
    try {
      const r = readSource(prev, state.settings);
      return { name: prev.name, events: r.events.map(function (e) { return Object.assign({}, e, { id: 'prev:' + e.id }); }), source: prev };
    } catch (e) { return { name: prev.name, events: [], error: e.message }; }
  }
  if (state.sent) return { name: 'what you saved on ' + state.sent.label, events: state.sent.events.map(function (e) { return Object.assign({ status: 'CONFIRMED', flags: [] }, e); }) };
  return null;
}

// --- the project file ---------------------------------------------------------------------
function toProject(state) {
  return JSON.stringify({
    app: 'pencilled-in', version: 1,
    settings: state.settings, overrides: state.overrides, dismissed: state.dismissed, hoursRules: state.hoursRules, sent: state.sent, added: state.added || [], addedNext: state.addedNext || 1,
    sources: state.sources.filter(function (s) { return s.kind !== 'error'; }).map(function (s) {
      const o = { id: s.id, name: s.name, kind: s.kind, opts: s.opts, role: s.role || '', excluded: !!s.excluded, tableIndex: s.tableIndex };
      if (s.bytes) o.b64 = base64Encode(s.bytes); else if (s.text != null) o.text = s.text; else if (s.lines) o.text = s.lines.join('\n');
      return o;
    })
  }, null, 1);
}
function fromProject(text, today) {
  const j = JSON.parse(text);
  if (j.app !== 'pencilled-in') throw new Error('This is not a Pencilled in project file.');
  const st = newState(today);
  st.settings = Object.assign(defaultSettings(today), j.settings || {});
  if (today != null) st.settings.ref = today;
  st.overrides = j.overrides || {}; st.dismissed = j.dismissed || {}; st.hoursRules = j.hoursRules || []; st.sent = j.sent || null; st.added = j.added || []; st.addedNext = j.addedNext || 1;
  (j.sources || []).forEach(function (s) {
    let made;
    if (s.b64) made = sourcesFromFile(st, s.name, base64Decode(s.b64));
    else made = sourcesFromText(st, s.name, s.text || '', '');
    made.forEach(function (m) {
      m.id = s.id; m.opts = s.opts || {}; if (s.role) m.role = s.role; m.excluded = !!s.excluded;
      if (s.tableIndex != null) m.tableIndex = s.tableIndex;
      st.sources.push(m);
    });
  });
  let maxId = 0;
  st.sources.forEach(function (s) { const n = +String(s.id).replace(/\D/g, ''); if (n > maxId) maxId = n; });
  st.nextId = maxId + 1;
  return st;
}

M.session = { newState, defaultSettings, sourcesFromFile, sourcesFromText, readSource, build, applyFix, setCode, setSourceOpt, sourceById, addEvent, removeAdded, editEvent, revertEvent,
  snapshot, previousEvents, toProject, fromProject, calendarNameFor, summariseCalendars };
