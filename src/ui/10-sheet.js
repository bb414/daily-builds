// --- Sheet: the schedule as it was read, with one person's calendar lifted out ----------

const LAYOUT_WORDS = {
  'grid-people': 'a rota: people down the side, days across',
  'grid-dates': 'a rota turned round: days down the side, people across (shown here with people down the side)',
  list: 'a list: one entry per row',
  lines: 'lines of text: one entry per line',
  timetable: 'a timetable: times down the side, weekdays across',
  calendar: 'a calendar file',
  none: 'nothing it recognised'
};
const KIND_WORDS = { 'grid-people': 'rota', 'grid-dates': 'rota', list: 'list', lines: 'fixture list', timetable: 'timetable', calendar: 'calendar file', none: 'no dates' };

function drawSheet() {
  drawFiles();
  const src = currentSource();
  const r = src ? app.built.per[src.id] : null;
  drawCaption(src, r);
  drawPaper(src, r);
  drawLifted(src, r);
  drawReading(src, r);
  requestAnimationFrame(function () { drawMarks(src, r, true); });
}

function drawFiles() {
  const box = $('#files');
  box.innerHTML = '';
  app.state.sources.filter(function (s) { return s.role !== 'previous'; }).forEach(function (s) {
    const r = app.built.per[s.id];
    const kind = s.kind === 'error' ? 'could not read' : r ? KIND_WORDS[r.layout] || '' : '';
    const tab = h('button', { class: 'file-tab' + (s.kind === 'error' || (r && r.layout === 'none') ? ' bad' : ''), type: 'button', 'aria-current': s.id === app.current ? 'true' : 'false',
      onclick: function () { app.current = s.id; app.selected = null; app.weekShift = 0; app.selected = pickCalendar(); drawSheet(); } },
    h('span', { text: s.name }), h('span', { class: 'ft-kind', text: kind }));
    const x = h('span', { class: 'ft-x', role: 'button', tabindex: '0', 'aria-label': 'Close ' + s.name, title: 'Close', text: '\u00d7',
      onclick: function (ev) { ev.stopPropagation(); removeSource(s.id); },
      onkeydown: function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); ev.stopPropagation(); removeSource(s.id); } } });
    tab.appendChild(x);
    box.appendChild(tab);
  });
  const extra = h('div', { class: 'files-extra' });
  const sel = h('select', { id: 'pack', 'aria-label': 'Try another example',
    onchange: function () { if (this.value) { if (!confirmLeave()) { this.value = ''; return; } loadPack(this.value); show('sheet', { keepScroll: true }); } } },
  h('option', { value: '', text: app.sample ? 'Try another example' : 'Back to an example' }),
  PACKS.map(function (p) { return h('option', { value: p.id, text: p.label + (p.id === app.sample ? ' (open now)' : '') }); }));
  extra.appendChild(sel);
  box.appendChild(extra);
}

function drawCaption(src, r) {
  const cap = $('#paper-cap');
  cap.innerHTML = '';
  if (!src) return;
  if (src.kind === 'error') { cap.appendChild(h('span', { html: '<b>' + esc(src.name) + '</b> could not be read.' })); return; }
  const bits = [];
  bits.push('Read as ' + (LAYOUT_WORDS[r.layout] || r.layout));
  if ((r.layout === 'grid-people' || r.layout === 'grid-dates') && r.events.length) {
    const days = r.events.map(function (e) { return e.day; });
    const first = Math.min.apply(null, days);
    bits.push('from ' + U.shortDate(first, true));
    const codes = Object.keys(r.codes || {}).filter(function (k) { return r.codes[k] && !r.codes[k].off && r.codes[k].start != null; });
    if (codes.length) bits.push('codes ' + codes.slice(0, 5).map(function (k) { return k + ' ' + U.hm(r.codes[k].start) + '\u2013' + U.hm(r.codes[k].end % 1440); }).join(', '));
  }
  if (src.encoding && !/^UTF-8$/.test(src.encoding) && src.encoding !== 'typed') bits.push('text in ' + src.encoding);
  if (src.fromZip) bits.push('from ' + src.fromZip);
  cap.appendChild(h('span', { html: bits.map(esc).join(' \u00b7 ') }));
  const cals = new Set(r.events.map(function (e) { return e.calendar; }));
  cap.appendChild(h('span', { html: '<b>' + cals.size + '</b> ' + (cals.size === 1 ? 'calendar' : 'calendars') + ', <b>' + r.events.length + '</b> ' + (r.events.length === 1 ? 'entry' : 'entries') }));
}

function cellInfo(r, row, col) { return (r.cells || {})[row + ',' + col] || null; }
function flaggedIds() {
  const set = {};
  app.built.findings.forEach(function (f) { if (f.level !== 'note' && f.ids) f.ids.forEach(function (id) { set[id] = f; }); });
  return set;
}

function drawPaper(src, r) {
  const paper = $('#paper');
  paper.innerHTML = '';
  if (!src) return;
  if (src.kind === 'error' || r.layout === 'none') {
    paper.appendChild(h('div', { class: 'empty-sheet' },
      h('h3', { text: src.kind === 'error' ? 'This file could not be read' : 'No dates in this one' }),
      h('p', { text: src.kind === 'error' ? src.error : 'Nothing in ' + src.name + ' reads as a date, a day of the week or a calendar entry. A rota needs days or dates across the top; a list needs a column of dates; a fixture list needs a date at the start of each line.' })));
    return;
  }
  if (r.layout === 'grid-people' || r.layout === 'grid-dates') return drawGrid(paper, src, r);
  if (r.layout === 'timetable') return drawTimetableGrid(paper, src, r);
  return drawRows(paper, src, r);
}

// A rota, always shown with people down the side.
function drawGrid(paper, src, r) {
  const turned = r.layout === 'grid-dates';
  const table = src.tables[src.tableIndex || 0];
  const rows = turned ? M.layout.transpose(table.rows) : table.rows;
  const at = function (rr, cc) { return turned ? cellInfo(r, cc, rr) : cellInfo(r, rr, cc); };
  // find the header row and the date columns from the cell map
  let headerRow = -1;
  const dateCols = [];
  for (let rr = 0; rr < rows.length && headerRow < 0; rr++) {
    for (let cc = 0; cc < rows[rr].length; cc++) { const ci = at(rr, cc); if (ci && ci.role === 'header') { headerRow = rr; break; } }
  }
  if (headerRow < 0) return drawRows(paper, src, r);
  rows[headerRow].forEach(function (c, cc) { const ci = at(headerRow, cc); if (ci && ci.role === 'header') dateCols.push({ c: cc, day: ci.day }); });
  let nameCol = 0;
  for (let rr = headerRow + 1; rr < rows.length; rr++) { for (let cc = 0; cc < dateCols[0].c; cc++) { const ci = at(rr, cc); if (ci && ci.role === 'name') { nameCol = cc; rr = rows.length; break; } } }
  const flagged = flaggedIds();
  const t = h('table', { class: 'grid', id: 'grid', style: '--days:' + dateCols.length });
  t.appendChild(h('colgroup', null, h('col', { class: 'name' }), dateCols.map(function () { return h('col'); })));
  const bh = bankMap();
  t.appendChild(h('thead', null, h('tr', null, h('th', { scope: 'col', text: cellText(rows[headerRow][nameCol]) || 'Name' }),
    dateCols.map(function (d) {
      return h('th', { scope: 'col' }, d.day != null ? U.WD3[U.weekday(d.day)] + ' ' + U.fromDayNum(d.day).d : cellText(rows[headerRow][d.c]),
        h('small', { text: d.day != null ? U.MON3[U.fromDayNum(d.day).m - 1] + (bh[d.day] ? ' \u00b7 bank hol.' : '') : '' }));
    }))));
  const body = h('tbody');
  const byId = {};
  app.built.events.forEach(function (e) { byId[e.id] = e; });
  for (let rr = headerRow + 1; rr < rows.length; rr++) {
    const ni = at(rr, nameCol);
    if (!ni || ni.role !== 'name') continue;
    const cal = ni.calendar;
    const tr = h('tr', { class: cal === app.selected ? 'sel' : '', 'data-cal': cal });
    tr.appendChild(h('th', { scope: 'row' }, h('button', { class: 'who', type: 'button', 'aria-pressed': cal === app.selected ? 'true' : 'false',
      onclick: function () { selectCalendar(cal); } }, cal)));
    dateCols.forEach(function (d) {
      const ci = at(rr, d.c);
      const raw = cellText(rows[rr][d.c]);
      const td = h('td', { 'data-day': d.day });
      if (!raw) { body.appendChild(tr); tr.appendChild(td); return; }
      let cls = 'cell', label = raw, note = '';
      if (ci && ci.role === 'off') { cls += ' off'; }
      else if (ci && ci.role === 'leave') { cls += ' leave'; }
      else if (ci && ci.role === 'unread') { cls += ' unread'; note = ci.reason; }
      else if (ci && ci.ids) {
        const evs = ci.ids.map(function (id) { return byId[id]; }).filter(Boolean);
        if (evs.some(function (e) { return flagged[e.id]; })) cls += ' flag';
        if (evs.length && !/\d/.test(raw)) note = evs.map(function (e) { return U.hm(e.start) + '\u2013' + U.hm(e.end); }).join(', ');
        label = raw;
      }
      td.appendChild(h('button', { class: cls, type: 'button', title: note || (ci && ci.role === 'off' ? 'day off' : ''), 'data-ids': ci && ci.ids ? ci.ids.join(' ') : '',
        onclick: function () { selectCalendar(cal); } }, label, note && !/could not|not in the key|no finish|no date/.test(note) ? h('small', { text: note }) : null));
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
  t.appendChild(body);
  paper.appendChild(t);
  if (turned) paper.appendChild(h('p', { class: 'more-rows', text: 'The file has the days down the side; it is shown turned round so each person is a row.' }));
}

function cellText(c) { return c ? c.text || '' : ''; }

function drawTimetableGrid(paper, src, r) {
  const table = src.tables[src.tableIndex || 0];
  const t = h('table', { class: 'grid tt' });
  const body = h('tbody');
  table.rows.forEach(function (row, rr) {
    const tr = h('tr');
    row.forEach(function (c, cc) {
      const ci = cellInfo(r, rr, cc);
      const td = h(rr === 0 || cc === 0 ? 'th' : 'td', rr === 0 ? { scope: 'col' } : null);
      if (c.text) td.appendChild(h('span', { class: 'cell' + (ci && ci.ids ? '' : ' off'), text: c.merged ? '' : c.text }));
      tr.appendChild(td);
    });
    body.appendChild(tr);
  });
  t.appendChild(body);
  paper.appendChild(t);
}

// Lists, lines and calendar files: one row per line of the file, with what it became.
function drawRows(paper, src, r) {
  const flagged = flaggedIds();
  const byId = {};
  app.built.events.forEach(function (e) { byId[e.id] = e; });
  const t = h('table', { class: 'rows' });
  // with one calendar every row is "yours", so the highlighter is kept for files with several
  const several = new Set(r.events.map(function (e) { return e.calendar; })).size > 1;
  const LIMIT = 300;
  let shown = 0;
  const readCell = function (ids) {
    const evs = (ids || []).map(function (id) { return byId[id]; }).filter(Boolean);
    if (!evs.length) return 'dropped';
    const e = evs[0];
    return U.shortDate(e.day, true) + ', ' + U.timeRange(e) + (evs.length > 1 ? ' (' + (new Set(evs.map(function (x) { return x.calendar; }))).size + ' calendars, ' + evs.length + ' entries)' : '');
  };
  const pick = function (ids) { const e = byId[(ids || [])[0]]; if (e) selectCalendar(e.calendar, e); };
  if (r.layout === 'calendar') {
    t.appendChild(h('thead', null, h('tr', null, h('th', { text: 'When' }), h('th', { text: 'What' }), h('th', { text: 'Where' }), h('th', { text: 'Calendar' }))));
    const body = h('tbody');
    r.events.slice().sort(function (a, b) { return a.day - b.day || (a.start || 0) - (b.start || 0); }).forEach(function (e0) {
      const e = byId[e0.id] || e0;
      if (shown++ >= LIMIT) return;
      body.appendChild(h('tr', { class: 'ev' + (several && e.calendar === app.selected ? ' mine' : '') + (e.status === 'CANCELLED' ? ' skipped' : ''), onclick: function () { selectCalendar(e.calendar, e); } },
        h('td', { text: U.shortDate(e.day, true) + ', ' + U.timeRange(e) }), h('td', { text: e.title + (e.moved ? ' (moved)' : '') }), h('td', { text: e.location }), h('td', { class: 'read', text: e.calendar })));
    });
    t.appendChild(body);
  } else if (r.layout === 'lines') {
    const lines = src.lines || (src.text || '').replace(/\r\n?/g, '\n').split('\n');
    t.appendChild(h('thead', null, h('tr', null, h('th', { class: 'n', text: '' }), h('th', { text: 'The line' }), h('th', { text: 'Read as' }))));
    const body = h('tbody');
    lines.forEach(function (line, li) {
      if (!line.trim() || shown >= LIMIT) return;
      shown++;
      const ci = (r.cells || {})[li] || {};
      const mine = several && ci.ids && ci.ids.some(function (id) { return byId[id] && byId[id].calendar === app.selected; });
      const cls = ci.role === 'event' ? 'ev' + (mine ? ' mine' : '') : ci.role === 'section' ? 'sec' : ci.role === 'title' ? 'ttl' : ci.role === 'unread' ? 'unread' : ci.role === 'skip' ? 'skipped' : '';
      body.appendChild(h('tr', { class: cls, onclick: ci.ids ? function () { pick(ci.ids); } : null },
        h('td', { class: 'n', text: String(li + 1) }), h('td', { text: line.trim() }),
        h('td', { class: 'read' + (ci.ids && ci.ids.some(function (id) { return flagged[id]; }) ? ' flagged' : ''), text: ci.role === 'event' ? readCell(ci.ids) : ci.role === 'note' ? 'a note on the line above' : ci.role === 'section' ? 'heading' : ci.role === 'title' ? 'the calendar\u2019s name' : ci.reason || (ci.role === 'unread' ? 'could not read' : '') })));
    });
    t.appendChild(body);
  } else {
    const table = src.tables[src.tableIndex || 0];
    const header = r.header != null ? r.header : -1;
    const cols = r.columns || [];
    const width = table.rows.reduce(function (a, row) { return Math.max(a, row.length); }, 0);
    const roleOf = function (c) { const x = cols.filter(function (k) { return k.c === c; })[0]; return x ? x.role : ''; };
    const headTr = h('tr', null, h('th', { class: 'n', text: '' }));
    for (let c = 0; c < width; c++) headTr.appendChild(h('th', null, header >= 0 ? cellText(table.rows[header][c]) : 'Column ' + (c + 1), h('small', { text: ROLE_LABELS[roleOf(c)] || '' })));
    headTr.appendChild(h('th', { text: 'Read as' }));
    t.appendChild(h('thead', null, headTr));
    const body = h('tbody');
    for (let rr = header + 1; rr < table.rows.length; rr++) {
      const row = table.rows[rr];
      if (!row.some(function (c) { return c.text; })) continue;
      if (shown++ >= LIMIT) continue;
      const ci = (r.cells || {})[rr] || {};
      const mine = several && ci.ids && ci.ids.some(function (id) { return byId[id] && byId[id].calendar === app.selected; });
      const tr = h('tr', { class: ci.role === 'event' ? 'ev' + (mine ? ' mine' : '') : ci.role === 'section' ? 'sec' : ci.role === 'unread' ? 'unread' : 'skipped', onclick: ci.ids ? function () { pick(ci.ids); } : null },
        h('td', { class: 'n', text: String(rr + 1) }));
      for (let c = 0; c < width; c++) tr.appendChild(h('td', { text: cellText(row[c]) }));
      tr.appendChild(h('td', { class: 'read', text: ci.role === 'event' ? readCell(ci.ids) : ci.role === 'section' ? 'heading' : ci.reason || '' }));
      body.appendChild(tr);
    }
    t.appendChild(body);
  }
  paper.appendChild(t);
  if (shown > LIMIT) paper.appendChild(h('p', { class: 'more-rows', text: 'Showing the first ' + LIMIT + ' of ' + shown + ' rows here; every row is read and goes into the calendars.' }));
}

const ROLE_LABELS = { date: 'date', day: 'day', range: 'times', start: 'start', end: 'finish', 'end-date': 'end date', opponent: 'opponent', title: 'what', subtitle: 'what (more)',
  location: 'where', homeaway: 'home or away', who: 'who', category: 'team or type', notes: 'notes', weeks: 'weeks', duration: 'length', allday: 'all day', datetime: 'date and time', status: 'status', ignore: 'not used' };

function bankMap() {
  const b = app.built;
  const ys = new Set(b.events.map(function (e) { return U.fromDayNum(e.day).y; }));
  const out = {};
  ys.forEach(function (y) { M.checks.bankHolidays(y, app.state.settings.region).forEach(function (x) { out[x.day] = x.name; }); });
  return out;
}

function selectCalendar(name, ev) {
  if (!name) return;
  const changed = name !== app.selected;
  app.selected = name;
  app.weekShift = 0;
  if (ev) app.focusDay = ev.day; else app.focusDay = null;
  $$('#grid tbody tr').forEach(function (tr) {
    const on = tr.getAttribute('data-cal') === name;
    tr.classList.toggle('sel', on);
    const b = tr.querySelector('.who');
    if (b) b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  $$('.rows tr.ev').forEach(function (tr) { tr.classList.remove('mine'); });
  const src = currentSource(), r = src ? app.built.per[src.id] : null;
  if (r && (r.layout === 'list' || r.layout === 'lines' || r.layout === 'calendar')) drawPaper(src, r);
  drawLifted(src, r, changed);
  drawMarks(src, r, changed);
}

// --- the selected person's calendar ---------------------------------------------------
function drawLifted(src, r, animate) {
  const box = $('#lifted');
  box.innerHTML = '';
  if (!app.selected || !app.built.calendars.length) return;
  const name = app.selected;
  const me = isMe(name);
  const evs = (me ? myEvents() : eventsOf(name)).sort(function (a, b) { return a.day - b.day || (a.start || 0) - (b.start || 0); });
  const ownSource = src ? src.id : null;
  const cal = app.built.calendars.filter(function (c) { return c.name === name; })[0] || { count: 0, minutes: 0, shifts: 0 };
  // the person's own problems first: clashes and short rests before anything in the wider files
  const rank = { 'my-clash': 0, 'short-rest': 1, clash: 2 };
  const findings = app.built.findings.filter(function (f) { return f.level !== 'note' && f.ids && f.ids.some(function (id) { return evs.some(function (e) { return e.id === id; }); }); })
    .sort(function (a, b) { return (rank[a.type] != null ? rank[a.type] : 5) - (rank[b.type] != null ? rank[b.type] : 5); });
  const card = h('div', { class: 'who-card' });
  const picker = h('label', { class: 'who-pick field' }, 'Whose calendar',
    h('select', { onchange: function () { selectCalendar(this.value); } }, app.built.calendars.map(function (c) { return h('option', { value: c.name, selected: c.name === name ? true : null, text: c.name }); })));
  card.appendChild(picker);
  card.appendChild(h('p', { class: 'who-name', text: name }));
  const sum = cal.shifts ? '<b>' + cal.shifts + '</b> ' + (cal.shifts === 1 ? 'shift' : 'shifts') + ', <b>' + esc(U.hoursText(cal.minutes)) + '</b>' + (cal.count > cal.shifts ? ', and ' + (cal.count - cal.shifts) + ' more' : '')
    : '<b>' + cal.count + '</b> ' + (cal.count === 1 ? 'entry' : 'entries') + (evs.length ? ', ' + esc(U.shortDate(evs[0].day)) + (evs.length > 1 ? ' to ' + esc(U.shortDate(evs[evs.length - 1].day)) : '') : '');
  card.appendChild(h('p', { class: 'who-sum', html: sum }));
  findings.slice(0, 2).forEach(function (f) {
    const short = f.type === 'my-clash' || f.type === 'weekday' || f.type === 'tbc' ? f.title.replace(/^Your /, '') : f.title.replace(name + ': ', '') + '. ' + firstSentence(f.detail);
    card.appendChild(h('p', { class: 'who-flag', text: short }));
  });
  if (findings.length > 2) card.appendChild(h('button', { class: 'link', type: 'button', text: 'and ' + (findings.length - 2) + ' more to check', onclick: function () { show('check'); } }));
  card.appendChild(h('button', { class: 'link', type: 'button', text: 'Add an entry the file missed', onclick: function () {
    const day = evs.length ? evs[0].day : app.state.settings.ref;
    openEditor({ calendar: name, title: '', day: day, start: 540, end: 1020, endDay: day, allDay: false, location: '', isNew: true }, this);
  } }));
  const multi = app.built.calendars.length > 1 && r && new Set(r.events.map(function (e) { return e.calendar; })).size > 1;
  const others = app.state.sources.filter(function (x) { return x.role !== 'previous' && x.kind !== 'error' && x.id !== ownSource; }).length;
  if (multi && (others || me)) {
    card.appendChild(h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: me ? true : null, onchange: function () {
      app.state.settings.me = this.checked ? name : '';
      rebuild(false);
      toast(this.checked ? 'Now checking ' + possessive(name) + ' rows against every other schedule open.' : 'No longer treated as you.');
    } }), h('span', null, 'This is me: check it against my other schedules')));
  }
  if (me && sourcesOf(evs).length > 1) card.appendChild(h('p', { class: 'who-sum', text: 'Showing all ' + U.plural(evs.length, 'entry', 'entries') + ' from ' + sourcesOf(evs).length + ' schedules; the dotted ones come from the others.' }));
  card.appendChild(h('button', { class: 'btn btn-ink', type: 'button', onclick: function () { if (me) saveMine(); else saveOne(name); } }, me && sourcesOf(evs).length > 1 ? 'Save it all as one calendar' : 'Save ' + possessive(name) + ' calendar'));
  if (app.built.calendars.length > 1) card.appendChild(h('button', { class: 'link', type: 'button', text: 'or send everyone theirs', onclick: function () { show('send'); } }));
  box.appendChild(card);
  const flagged = flaggedIds();
  const span = evs.length ? evs[evs.length - 1].day - evs[0].day : 0;
  const isGrid = r && (r.layout === 'grid-people' || r.layout === 'grid-dates');
  box.className = 'lifted' + (isGrid ? '' : ' wide');
  const right = h('div', { class: 'lifted-cal' });
  if (isGrid || span <= 6) right.appendChild(weekView(evs, flagged, r, animate));
  else right.appendChild(monthBoards(evs, flagged));
  box.appendChild(right);
}

function isOther(e) { return !!(e.src && e.src.sourceId !== app.current); }
function firstSentence(t) { const m = /^(.*?[.!?])(\s|$)/.exec(t || ''); return m ? m[1] : t; }
function possessive(n) { const f = M.output.firstName(n) ? n : n; return /s$/i.test(f) ? f + '\u2019' : f + '\u2019s'; }

function weekView(evs, flagged, r, animate) {
  const wrap = h('div');
  const days = evs.map(function (e) { return e.day; });
  let monday;
  if (app.focusDay != null) monday = U.mondayOf(app.focusDay);
  else if (r && (r.layout === 'grid-people' || r.layout === 'grid-dates')) {
    const all = r.events.map(function (e) { return e.day; });
    monday = all.length ? Math.min.apply(null, all) : (days.length ? U.mondayOf(days[0]) : U.mondayOf(app.state.settings.ref));
  } else monday = days.length ? U.mondayOf(days[0]) : U.mondayOf(app.state.settings.ref);
  monday += app.weekShift * 7;
  const inWeek = evs.filter(function (e) { return e.day >= monday && e.day < monday + 7; });
  const timed = inWeek.filter(function (e) { return !e.allDay; });
  let h0 = 24, h1 = 0;
  timed.forEach(function (e) { h0 = Math.min(h0, Math.floor(e.start / 60)); h1 = Math.max(h1, e.endDay > e.day ? 24 : Math.ceil(e.end / 60)); });
  if (!timed.length) { h0 = 8; h1 = 18; }
  h0 = Math.max(0, Math.min(h0, 8)); h1 = Math.min(24, Math.max(h1, h0 + 8));
  const phone = window.matchMedia && window.matchMedia('(max-width: 860px)').matches;
  const hourPx = phone ? 20 : 24;
  const allDayRows = inWeek.some(function (e) { return e.allDay; }) ? 1 : 0;
  const bodyH = (h1 - h0) * hourPx + 8;
  const week = h('div', { class: 'week', style: '--hour:' + hourPx + 'px' });
  const bh = bankMap();
  const today = app.state.settings.ref;
  const blocks = [];
  for (let i = 0; i < 7; i++) {
    const d = monday + i;
    const col = h('div', { class: 'week-day', 'data-day': d });
    col.appendChild(h('div', { class: 'dh' + (d === today ? ' today' : '') + (bh[d] ? ' bh' : ''), title: bh[d] || '' }, U.WD3[U.weekday(d)] + ' ' + U.fromDayNum(d).d));
    const body = h('div', { class: 'week-body', style: 'height:' + (bodyH + allDayRows * 30) + 'px' });
    inWeek.filter(function (e) { return e.day === d && e.allDay; }).forEach(function (e) {
      const b = h('button', { type: 'button', class: 'block allday' + (app.inked[app.selected] ? ' inked' : '') + (flagged[e.id] ? ' flagged' : '') + (isOther(e) ? ' other' : '') + (e.byHand ? ' hand' : ''), 'data-id': e.id,
        'aria-label': 'Change ' + e.title + ', ' + U.shortDate(e.day) + ', all day', onclick: function () { openEditor(e, b); } }, h('b', { text: e.title }));
      body.appendChild(b); blocks.push(b);
    });
    // things at the same time sit side by side, in lanes
    const todays = inWeek.filter(function (e) { return e.day === d && !e.allDay; }).sort(function (a, b) { return a.start - b.start; });
    const laneEnds = [], laneOf = {};
    todays.forEach(function (e) {
      const endMin = e.endDay > e.day ? 1440 : e.end;
      let lane = laneEnds.findIndex(function (x) { return x <= e.start; });
      if (lane < 0) { lane = laneEnds.length; laneEnds.push(endMin); } else laneEnds[lane] = endMin;
      laneOf[e.id] = lane;
    });
    const lanes = Math.max(1, laneEnds.length);
    todays.forEach(function (e) {
      const endMin = e.endDay > e.day ? 1440 : e.end;
      const top = allDayRows * 30 + (e.start - h0 * 60) * hourPx / 60;
      const height = Math.max(22, (endMin - e.start) * hourPx / 60 - 3);
      const lanePos = lanes > 1 ? 'left:calc(' + (laneOf[e.id] * 100 / lanes).toFixed(2) + '% + 3px);right:auto;width:calc(' + (100 / lanes).toFixed(2) + '% - 5px);' : '';
      const b = h('button', { type: 'button', class: 'block' + (app.inked[app.selected] ? ' inked' : '') + (flagged[e.id] ? ' flagged' : '') + (isOther(e) ? ' other' : '') + (e.byHand ? ' hand' : ''), 'data-id': e.id,
        style: lanePos + 'top:' + top + 'px;height:' + height + 'px', title: e.title + ', ' + U.timeRange(e) + (e.location ? ', ' + e.location : '') + (e.byHand ? ' (changed by you)' : ''),
        'aria-label': 'Change ' + e.title + ', ' + U.shortDate(e.day) + ' ' + U.timeRange(e), onclick: function () { openEditor(e, b); } },
      h('b', { text: U.hm(e.start) + '\u2013' + U.hm(e.end) + (e.endDay > e.day ? '\u2192' : '') }), h('span', { class: 'bt', text: e.title }));
      body.appendChild(b); blocks.push(b);
    });
    col.appendChild(body);
    week.appendChild(col);
  }
  const lines = h('div', { class: 'hour-lines', style: 'top:' + (34 + allDayRows * 30) + 'px' });
  week.appendChild(lines);
  wrap.appendChild(week);
  const weeks = Array.from(new Set(evs.map(function (e) { return U.mondayOf(e.day); }))).sort(function (a, b) { return a - b; });
  if (weeks.length > 1 || app.weekShift) {
    const nav = h('div', { class: 'week-nav' },
      h('button', { class: 'btn btn-small btn-line', type: 'button', onclick: function () { app.weekShift--; app.focusDay = null; drawLifted(currentSource(), app.built.per[app.current], true); } }, '\u2039 Week before'),
      h('span', { text: 'Week of ' + U.shortDate(monday, true) + ' \u00b7 ' + U.plural(inWeek.length, 'entry', 'entries') + ' this week' }),
      h('button', { class: 'btn btn-small btn-line', type: 'button', onclick: function () { app.weekShift++; app.focusDay = null; drawLifted(currentSource(), app.built.per[app.current], true); } }, 'Week after \u203a'));
    wrap.appendChild(nav);
  }
  if (animate) dropBlocks(blocks);
  return wrap;
}

function monthBoards(evs, flagged) {
  const box = h('div', { class: 'months' });
  const months = [];
  evs.forEach(function (e) { const p = U.fromDayNum(e.day); const k = p.y * 12 + p.m - 1; if (months.indexOf(k) < 0) months.push(k); });
  months.sort(function (a, b) { return a - b; });
  const bh = bankMap();
  const chips = [];
  months.slice(0, 8).forEach(function (k) {
    const y = Math.floor(k / 12), m = k % 12 + 1;
    const mb = h('div', { class: 'month' }, h('h4', { text: U.MONTHS[m - 1] + ' ' + y }));
    const g = h('div', { class: 'mgrid' });
    U.WD3.forEach(function (w) { g.appendChild(h('div', { class: 'wd', text: w })); });
    const first = U.dayNum(y, m, 1);
    for (let i = 0; i < U.weekday(first); i++) g.appendChild(h('div', { class: 'd' }));
    for (let d = 1; d <= U.daysInMonth(y, m); d++) {
      const dn = U.dayNum(y, m, d);
      const todays = evs.filter(function (e) { return e.day === dn; });
      const cell = h('div', { class: 'd' + (todays.length ? ' has' : ''), title: bh[dn] || '' }, String(d));
      todays.slice(0, 3).forEach(function (e) {
        const c = h('button', { type: 'button', class: 'chip' + (app.inked[app.selected] ? ' inked' : '') + (flagged[e.id] ? ' flagged' : '') + (e.tentative ? ' tent' : '') + (isOther(e) ? ' other' : '') + (e.byHand ? ' hand' : ''), 'data-id': e.id,
          title: e.title + ', ' + U.timeRange(e) + (e.location ? ', ' + e.location : '') + (e.byHand ? ' (changed by you)' : ''), text: (e.allDay ? '' : U.hm(e.start) + ' ') + e.title,
          onclick: function () { openEditor(e, c); } });
        cell.appendChild(c); chips.push(c);
      });
      if (todays.length > 3) cell.appendChild(h('span', { class: 'chip', text: '+' + (todays.length - 3) }));
      g.appendChild(cell);
    }
    mb.appendChild(g);
    box.appendChild(mb);
  });
  if (months.length > 8) box.appendChild(h('p', { class: 'lifted-note', text: 'And ' + (months.length - 8) + ' more months; every entry goes into the calendar file.' }));
  return box;
}

// --- the reading options -----------------------------------------------------------------
function drawReading(src, r) {
  const box = $('#reading-in');
  box.innerHTML = '';
  if (!src || src.kind === 'error') { box.appendChild(h('p', { text: 'Nothing to set for this file.' })); return; }
  const set = function (key, value) { M.session.setSourceOpt(app.state, src.id, key, value); rebuild(false); };
  const cands = (r.analysis && r.analysis.candidates || []).map(function (c) { return c.layout; });
  if (src.kind === 'sheet') {
    const choices = ['grid-people', 'grid-dates', 'list', 'timetable', 'lines'].filter(function (l) { return cands.indexOf(l) >= 0 || l === 'lines' || l === r.layout; });
    box.appendChild(h('label', { class: 'field' }, 'Read it as',
      h('select', { onchange: function () { set('layout', this.value || null); } },
        h('option', { value: '', text: 'Let it decide (' + (KIND_WORDS[r.analysis ? r.analysis.layout : r.layout] || 'none') + ')' }),
        choices.map(function (l) { return h('option', { value: l, selected: src.opts.layout === l ? true : null, text: LAYOUT_WORDS[l] }); })),
      h('small', { text: 'Change this only if the rows came out wrong.' })));
    if (src.tables.length > 1) {
      box.appendChild(h('label', { class: 'field' }, 'Sheet in the workbook',
        h('select', { onchange: function () { src.tableIndex = +this.value; rebuild(true); } },
          src.tables.map(function (t, i) { return h('option', { value: i, selected: i === (src.tableIndex || 0) ? true : null, text: t.name + (t.hidden ? ' (hidden)' : '') }); }))));
    }
  }
  if (r.layout === 'grid-people' || r.layout === 'grid-dates') {
    const weekDays = r.events.map(function (e) { return e.day; });
    const first = weekDays.length ? U.mondayOf(Math.min.apply(null, weekDays)) : U.mondayOf(app.state.settings.ref + 7);
    box.appendChild(h('label', { class: 'field' }, 'The week starts on',
      h('input', { type: 'date', value: U.isoDate(src.opts.weekStart != null ? src.opts.weekStart : first), onchange: function () { const d = dayFromInput(this.value); set('weekStart', d == null ? null : U.mondayOf(d)); } }),
      h('small', { text: 'Only used when the columns give days but no dates.' })));
    box.appendChild(codesEditor(src, r));
  }
  if (r.layout === 'list' && src.kind === 'sheet') box.appendChild(rolesEditor(src, r));
  if (r.layout === 'list' || r.layout === 'timetable') {
    box.appendChild(h('label', { class: 'field' }, 'Week 1 starts on',
      h('input', { type: 'date', value: src.opts.termStart != null ? U.isoDate(src.opts.termStart) : '', onchange: function () { set('termStart', dayFromInput(this.value)); } }),
      h('small', { text: 'For timetables that give teaching weeks instead of dates.' })));
  }
  if (r.layout === 'list') {
    box.appendChild(h('label', { class: 'field' }, 'One calendar for each',
      h('select', { onchange: function () { set('calendarBy', this.value || null); } },
        h('option', { value: '', text: 'Let it decide' }),
        h('option', { value: 'who', selected: src.opts.calendarBy === 'who' ? true : null, text: 'person in the "who" column' }),
        h('option', { value: 'category', selected: src.opts.calendarBy === 'category' ? true : null, text: 'team or type' }),
        h('option', { value: 'none', selected: src.opts.calendarBy === 'none' ? true : null, text: 'nobody: one calendar for everyone' }))));
  }
  if (r.layout === 'list' || r.layout === 'lines' || r.layout === 'timetable' || r.layout === 'calendar') {
    box.appendChild(h('label', { class: 'field' }, 'Calendar name',
      h('input', { type: 'text', value: src.opts.calendarName || '', placeholder: (app.built.events.filter(function (e) { return e.src && e.src.sourceId === src.id; })[0] || {}).calendar || '', onchange: function () { set('calendarName', this.value.trim() || null); } }),
      h('small', { text: 'Shown as the calendar\u2019s name in people\u2019s apps.' })));
  }
  if (r.layout === 'list' || r.layout === 'lines') {
    box.appendChild(h('label', { class: 'field' }, 'Home ground or usual venue',
      h('input', { type: 'text', value: src.opts.homeVenue || '', placeholder: 'For home games with no venue', onchange: function () { set('homeVenue', this.value.trim() || null); } })));
    box.appendChild(h('label', { class: 'field' }, 'Entries with a start but no finish last',
      h('select', { onchange: function () { const v = +this.value; app.state.settings.defaultMinutes = { fixture: v, event: v, class: v }; rebuild(false); } },
        [60, 90, 120, 150, 180, 240].map(function (m) { return h('option', { value: m, selected: app.state.settings.defaultMinutes.event === m ? true : null, text: U.hoursText(m) }); }))));
  }
  if (src.kind === 'sheet' || src.kind === 'lines') {
    box.appendChild(h('label', { class: 'field' }, 'Dates like 04/01 mean',
      h('select', { onchange: function () { set('order', this.value || null); } },
        h('option', { value: '', text: 'Work it out (' + (((r.analysis && r.analysis.order) || r.order || 'dmy') === 'mdy' ? 'month first' : 'day first') + ')' }),
        h('option', { value: 'dmy', selected: src.opts.order === 'dmy' ? true : null, text: 'day, then month (4 January)' }),
        h('option', { value: 'mdy', selected: src.opts.order === 'mdy' ? true : null, text: 'month, then day (US style)' }))));
  }
}

function codesEditor(src, r) {
  const codes = Object.assign({}, r.codes || {});
  const missing = app.built.findings.filter(function (f) { return f.type === 'unknown-code' && f.sourceId === src.id; }).map(function (f) { return f.code; });
  missing.forEach(function (c) { if (!codes[c]) codes[c] = null; });
  const wrap = h('div', { class: 'field' }, 'Shift codes');
  const t = h('table', { class: 'codes' }, h('thead', null, h('tr', null, h('th', { text: 'Code' }), h('th', { text: 'Name' }), h('th', { text: 'Starts' }), h('th', { text: 'Finishes' }))));
  const body = h('tbody');
  const keys = Object.keys(codes);
  if (!keys.length) body.appendChild(h('tr', null, h('td', { colspan: 4, text: 'No codes: the cells give times.' })));
  keys.forEach(function (k) {
    const c = codes[k];
    const save = function (tr) {
      const s = M.parse.parseTime(tr.querySelector('.cs').value), e = M.parse.parseTime(tr.querySelector('.ce').value);
      if (!s || !e) return;
      let end = e.min; if (end <= s.min) end += 1440;
      M.session.setCode(app.state, src.id, k, { start: s.min, end: end, label: tr.querySelector('.cl').value.trim() });
      rebuild(false);
      toast('Code ' + k + ' is now ' + U.hm(s.min) + '\u2013' + U.hm(end % 1440) + '.');
    };
    const tr = h('tr', { class: c && !c.off ? '' : 'missing' });
    tr.appendChild(h('td', { text: k }));
    tr.appendChild(h('td', null, h('input', { class: 'cl', type: 'text', 'aria-label': 'Name for code ' + k, value: c && c.label || '', onchange: function () { save(tr); } })));
    tr.appendChild(h('td', null, h('input', { class: 'cs', type: 'text', inputmode: 'numeric', 'aria-label': 'Start time for code ' + k, placeholder: '09:00', value: c && c.start != null ? U.hm(c.start) : '', onchange: function () { save(tr); } })));
    tr.appendChild(h('td', null, h('input', { class: 'ce', type: 'text', inputmode: 'numeric', 'aria-label': 'Finish time for code ' + k, placeholder: '17:00', value: c && c.end != null ? U.hm(c.end % 1440) : '', onchange: function () { save(tr); } })));
    body.appendChild(tr);
  });
  t.appendChild(body);
  wrap.appendChild(t);
  wrap.appendChild(h('small', { text: 'Read from the key in the file. Change a time and every cell with that code follows.' }));
  return wrap;
}

function rolesEditor(src, r) {
  const wrap = h('div', { class: 'field' }, 'What each column holds');
  const grid = h('div', { class: 'roles' });
  const roles = (r.columns || []).map(function (x) { return { c: x.c, role: x.role, header: x.header }; });
  roles.forEach(function (x, i) {
    grid.appendChild(h('label', null, x.header || 'Column ' + (x.c + 1),
      h('select', { onchange: function () { roles[i].role = this.value; M.session.setSourceOpt(app.state, src.id, 'roles', roles.map(function (q) { return { c: q.c, role: q.role, header: q.header }; })); M.session.setSourceOpt(app.state, src.id, 'header', r.header); rebuild(false); } },
        Object.keys(ROLE_LABELS).map(function (k) { return h('option', { value: k, selected: k === x.role ? true : null, text: ROLE_LABELS[k] }); }))));
  });
  wrap.appendChild(grid);
  if (src.opts.roles) wrap.appendChild(h('button', { class: 'link', type: 'button', text: 'Go back to the columns it worked out', onclick: function () { M.session.setSourceOpt(app.state, src.id, 'roles', null); M.session.setSourceOpt(app.state, src.id, 'header', null); rebuild(false); } }));
  return wrap;
}


// --- changing an entry by hand -------------------------------------------------------------
function closeEditor(focusBack) {
  const ed = $('#editor');
  if (!ed) return;
  const back = ed._from;
  ed.remove();
  if (focusBack && back && document.body.contains(back)) back.focus();
}

function openEditor(e, from) {
  closeEditor(false);
  const lifted = $('#lifted');
  const fromRect = from.getBoundingClientRect(), box = lifted.getBoundingClientRect();
  const byHand = !!e.byHand && !e.isNew;
  const added = e.src && e.src.sourceId === 'added';
  const fTitle = h('input', { type: 'text', value: e.title, required: true });
  const fDay = h('input', { type: 'date', value: U.isoDate(e.day) });
  const fStart = h('input', { type: 'text', inputmode: 'numeric', value: e.allDay ? '' : U.hm(e.start), placeholder: '09:00' });
  const fEnd = h('input', { type: 'text', inputmode: 'numeric', value: e.allDay ? '' : U.hm(e.end), placeholder: '17:00' });
  const fAll = h('input', { type: 'checkbox', checked: e.allDay ? true : null });
  const fPlace = h('input', { type: 'text', value: e.location || '' });
  const msg = h('p', { class: 'ed-msg', role: 'alert' });
  const save = function () {
    const day = dayFromInput(fDay.value);
    const all = fAll.checked;
    const st = all ? null : M.parse.parseTime(fStart.value), en = all ? null : M.parse.parseTime(fEnd.value);
    if (!fTitle.value.trim()) { msg.textContent = 'Give it a title.'; fTitle.focus(); return; }
    if (day == null) { msg.textContent = 'Pick a day.'; fDay.focus(); return; }
    if (!all && (!st || !en)) { msg.textContent = 'Give a start and a finish, like 09:00 and 17:00, or tick all day.'; (st ? fEnd : fStart).focus(); return; }
    if (e.isNew) {
      const shiftsHere = app.built.events.some(function (x) { return x.calendar === e.calendar && x.kind === 'shift'; });
      M.session.addEvent(app.state, { calendar: e.calendar, title: fTitle.value.trim(), day: day, start: all ? null : st.min, end: all ? null : en.min, allDay: all, location: fPlace.value.trim(), kind: shiftsHere && !all ? 'shift' : 'event' });
      toast('Added to ' + possessive(e.calendar) + ' calendar.');
    } else {
      const ch = {};
      if (fTitle.value.trim() !== e.title) ch.title = fTitle.value.trim();
      if (day !== e.day) ch.day = day;
      if (all && !e.allDay) ch.allDay = true;
      if (!all && (e.allDay || st.min !== e.start || en.min !== e.end)) { ch.start = st.min; ch.end = en.min; ch.allDay = false; }
      if (fPlace.value.trim() !== (e.location || '')) ch.location = fPlace.value.trim();
      if (!Object.keys(ch).length) { closeEditor(true); return; }
      M.session.editEvent(app.state, app.built, e.id, ch);
      toast('Changed. It goes out like this in every file from now on.');
    }
    app.focusDay = day;
    closeEditor(false);
    rebuild(false);
  };
  const ed = h('div', { class: 'editor', id: 'editor', role: 'dialog', 'aria-label': e.isNew ? 'Add an entry' : 'Change this entry',
    onkeydown: function (ev) { if (ev.key === 'Escape') { ev.preventDefault(); closeEditor(true); } if (ev.key === 'Enter' && ev.target.tagName === 'INPUT' && ev.target.type !== 'checkbox') { ev.preventDefault(); save(); } } },
  h('h3', { text: e.isNew ? 'Add to ' + possessive(e.calendar) + ' calendar' : 'Change this entry' }),
  !e.isNew && e.src && e.src.text ? h('p', { class: 'ed-src', text: (added ? 'Added by hand' : 'The file says: \u201c' + e.src.text + '\u201d') }) : null,
  h('label', { class: 'field' }, 'What', fTitle),
  h('div', { class: 'ed-row' }, h('label', { class: 'field' }, 'Day', fDay), h('label', { class: 'field' }, 'Starts', fStart), h('label', { class: 'field' }, 'Finishes', fEnd)),
  h('label', { class: 'check-line' }, fAll, 'All day'),
  h('label', { class: 'field' }, 'Where', fPlace),
  msg,
  h('div', { class: 'ed-acts' },
    h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: save }, e.isNew ? 'Add it' : 'Save the change'),
    !e.isNew ? h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () {
      if (added) M.session.removeAdded(app.state, e.id); else M.session.editEvent(app.state, app.built, e.id, { drop: true });
      closeEditor(false); rebuild(false); toast('Left out. Open the schedule again or use \u201cPut it back\u201d under Check to undo.');
    } }, added ? 'Remove it' : 'Leave it out') : null,
    byHand && !added ? h('button', { class: 'btn btn-quiet btn-small', type: 'button', onclick: function () { M.session.revertEvent(app.state, app.built, e.id); closeEditor(false); rebuild(false); toast('Back as the file had it.'); } }, 'Put it back as the file had it') : null,
    h('button', { class: 'btn btn-quiet btn-small', type: 'button', onclick: function () { closeEditor(true); } }, 'Cancel')));
  ed._from = from;
  // on a phone the editor is a sheet at the foot of the screen, outside anything that moves
  const phone = window.matchMedia && window.matchMedia('(max-width: 860px)').matches;
  (phone ? document.body : lifted).appendChild(ed);
  const w = Math.min(360, box.width - 16);
  let left = fromRect.left - box.left;
  left = Math.max(8, Math.min(left, box.width - w - 8));
  ed.style.left = left + 'px';
  ed.style.top = (fromRect.bottom - box.top + 6) + 'px';
  ed.style.width = w + 'px';
  anim(ed, [{ opacity: 0, transform: 'scale(0.96)' }, { opacity: 1, transform: 'none' }], { duration: 180, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' });
  ed.style.transformOrigin = Math.max(0, fromRect.left - box.left - left + fromRect.width / 2) + 'px 0';
  fTitle.focus();
}
