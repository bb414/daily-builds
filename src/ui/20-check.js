// --- Check: what a careful person would look at before sending it round ---------------

const LEVELS = [
  ['fix', 'Needs a decision from you'],
  ['check', 'Worth a look'],
  ['note', 'Good to know']
];

function drawCheck() {
  const b = app.built;
  const box = $('#findings');
  box.innerHTML = '';
  const open = b.findings.filter(function (f) { return f.level !== 'note'; });
  const aside = Object.keys(app.state.dismissed).filter(function (k) { return app.state.dismissed[k]; }).length;
  const notes = b.findings.filter(function (f) { return f.level === 'note'; }).length;
  $('#check-title').textContent = open.length ? U.plural(open.length, 'thing') + ' to look at before you send it' : 'Nothing stands in the way';
  $('#check-sub').textContent = open.length
    ? 'Each one says what was decided for now. Fix what is wrong here, or in your file and open it again.'
    : (!b.events.length ? 'Open a schedule to check it.' : aside ? 'Nothing else needs you; you put ' + U.plural(aside, 'thing') + ' aside.' + (notes ? ' The notes below are for information.' : '') : 'Every date and time read cleanly.' + (notes ? ' The notes below are for information.' : ''));
  const rows = [];
  LEVELS.forEach(function (lv) {
    const list = b.findings.filter(function (f) { return f.level === lv[0]; });
    if (!list.length) return;
    const sec = h('section', { class: 'level' }, h('h3', { text: lv[1] }));
    list.forEach(function (f) { const row = findingRow(f); sec.appendChild(row); rows.push(row); });
    box.appendChild(sec);
  });
  if (!b.findings.length) box.appendChild(h('p', { class: 'all-clear', text: b.events.length ? 'All clear: nothing to check.' : 'Nothing open yet.' }));
  const putAside = Object.keys(app.state.dismissed).filter(function (k) { return app.state.dismissed[k]; }).length;
  const next = h('div', { class: 'check-next' });
  if (!b.findings.some(function (f) { return f.level === 'fix'; }) && b.events.length) next.appendChild(h('button', { class: 'btn btn-ink', type: 'button', onclick: function () { show('send'); } }, 'Next: send everyone theirs'));
  if (putAside) next.appendChild(h('button', { class: 'btn btn-quiet btn-small', type: 'button', onclick: function () { app.state.dismissed = {}; rebuild(false); toast('Everything you put aside is back on the list.'); } }, 'Bring back the ' + U.plural(putAside, 'thing') + ' you put aside'));
  if (next.childNodes.length) box.appendChild(next);
  stagger(rows);
  // the rules
  $('#set-rest').value = String(app.state.settings.restHours);
  $('#set-region').value = app.state.settings.region;
  fillZones($('#set-tz'));
}

function fillZones(sel) {
  if (!sel.options.length) {
    ['Europe/London', 'Europe/Dublin', 'Europe/Paris', 'Europe/Berlin', 'Europe/Prague', 'Europe/Bratislava', 'Europe/Madrid', 'Europe/Lisbon', 'America/New_York',
      'America/Chicago', 'America/Los_Angeles', 'Asia/Singapore', 'Asia/Hong_Kong', 'Asia/Shanghai', 'Asia/Tokyo', 'Asia/Kolkata', 'Asia/Dubai', 'Australia/Sydney', 'UTC']
      .forEach(function (z) { sel.appendChild(h('option', { value: z, text: z.replace('_', ' ') })); });
  }
  sel.value = app.state.settings.tz;
}

function findingRow(f) {
  const row = h('article', { class: 'finding ' + f.level }, h('span', { class: 'dot', 'aria-hidden': 'true' }), h('h4', { text: f.title }), h('p', { text: f.detail }));
  const cells = (f.cells || []).filter(Boolean).slice(0, 6);
  if (cells.length) {
    const from = h('div', { class: 'from' }, h('span', { class: 'sr', text: 'In the file:' }));
    cells.forEach(function (c) {
      const txt = cellTextAt(c);
      if (!txt) return;
      const where = cellWhere(c);
      from.appendChild(h('button', { class: 'link', type: 'button', title: 'Show it on the sheet', onclick: function () { goToCell(c, f); } }, where ? where + ': ' : '', h('span', { text: txt })));
    });
    row.appendChild(from);
  }
  const fixes = h('div', { class: 'fixes' });
  (f.fixes || []).forEach(function (x) {
    if (x.id === 'code-times') {
      const s = h('input', { type: 'text', inputmode: 'numeric', placeholder: '17:00', 'aria-label': 'Start time for code ' + f.code });
      const e = h('input', { type: 'text', inputmode: 'numeric', placeholder: '21:00', 'aria-label': 'Finish time for code ' + f.code });
      const lab = h('input', { type: 'text', placeholder: 'Name, e.g. Stocktake', 'aria-label': 'Name for code ' + f.code, style: 'width:11em' });
      fixes.appendChild(h('label', null, f.code + ' starts', s));
      fixes.appendChild(h('label', null, 'finishes', e));
      fixes.appendChild(lab);
      fixes.appendChild(h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: function () {
        const a = M.parse.parseTime(s.value), b = M.parse.parseTime(e.value);
        if (!a || !b) { toast('Give both times, like 17:00 and 21:00.'); (a ? e : s).focus(); return; }
        let end = b.min; if (end <= a.min) end += 1440;
        M.session.setCode(app.state, f.sourceId, f.code, { start: a.min, end: end, label: lab.value.trim() });
        rebuild(false); toast('Every ' + f.code + ' is now ' + U.hm(a.min) + '\u2013' + U.hm(end % 1440) + '.');
      } }, 'Set the times'));
      return;
    }
    if (x.id === 'week-start' || x.id === 'term-start') {
      const inp = h('input', { type: 'date', 'aria-label': x.label, value: U.isoDate(U.mondayOf(app.state.settings.ref + 7)), style: 'width:auto' });
      fixes.appendChild(inp);
      fixes.appendChild(h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: function () {
        const d = dayFromInput(inp.value);
        if (d == null) { toast('Pick a date first.'); return; }
        M.session.setSourceOpt(app.state, f.sourceId, x.id === 'week-start' ? 'weekStart' : 'termStart', U.mondayOf(d));
        rebuild(false); toast((x.id === 'week-start' ? 'The week' : 'Week 1') + ' now starts on ' + U.shortDate(U.mondayOf(d), true) + '.');
      } }, x.id === 'week-start' ? 'Use this week' : 'Use this date'));
      return;
    }
    fixes.appendChild(h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () {
      M.session.applyFix(app.state, app.built, f, x.id);
      rebuild(false);
      toast(x.id === 'keep' ? 'Kept as it is.' : 'Done: ' + x.label.charAt(0).toLowerCase() + x.label.slice(1) + '.');
    } }, x.label));
  });
  if (f.level !== 'fix' && !(f.fixes || []).some(function (x) { return x.id === 'keep'; })) {
    fixes.appendChild(h('button', { class: 'btn btn-quiet btn-small', type: 'button', onclick: function () { app.state.dismissed[f.id] = true; rebuild(false); toast('Put aside. It will not be raised again for this schedule.'); } }, 'Fine as it is'));
  }
  if (fixes.childNodes.length) row.appendChild(fixes);
  return row;
}

function cellTextAt(c) {
  const s = M.session.sourceById(app.state, c.sourceId);
  if (!s) return '';
  if (s.kind === 'sheet') { const t = s.tables[s.tableIndex || 0]; const row = t && t.rows[c.r]; const cell = row && row[c.c]; return cell ? cell.text : ''; }
  if (s.kind === 'lines') return (s.lines[c.r] || '').trim().slice(0, 60);
  return '';
}

// "Ellie Hart, Thu 7 Jan" for a rota cell; "row 12" for a list
function cellWhere(c) {
  const r = app.built.per[c.sourceId];
  if (!r || !r.cells) return '';
  if (r.layout === 'grid-people' || r.layout === 'grid-dates') {
    const ci = r.cells[c.r + ',' + c.c];
    let day = null;
    Object.keys(r.cells).forEach(function (k) {
      const x = r.cells[k], rc = k.split(',').map(Number);
      if (x.role === 'header' && (r.layout === 'grid-people' ? rc[1] === c.c : rc[0] === c.r)) day = x.day;
    });
    return (ci && ci.calendar ? ci.calendar : '') + (day != null ? ', ' + U.shortDate(day) : '');
  }
  return r.layout === 'lines' ? 'line ' + (c.r + 1) : 'row ' + (c.r + 1);
}

function goToCell(c, f) {
  app.current = c.sourceId;
  const ev = f.ids && app.built.events.filter(function (e) { return e.id === f.ids[0]; })[0];
  if (f.calendar) app.selected = f.calendar; else if (ev) app.selected = ev.calendar;
  app.focusDay = ev ? ev.day : null;
  app.weekShift = 0;
  show('sheet');
  const btn = $('#grid button[data-ids~="' + (f.ids ? f.ids[0] : '') + '"]');
  if (btn) { btn.scrollIntoView({ block: 'center', behavior: reduced() ? 'auto' : 'smooth' }); btn.focus({ preventScroll: true }); }
}

// --- Send: who gets what, in the form their calendar takes ------------------------------

const DESTS = [
  { id: 'apple', label: 'iPhone, iPad or Mac', how: 'They open the .ics file from a message or email and tap Add All.' },
  { id: 'google', label: 'Android or Google', how: 'On a phone they open the .ics file with Google Calendar; on a computer, Google Calendar \u203a Settings \u203a Import.' },
  { id: 'outlook', label: 'Outlook', how: 'They double-click the .ics file and choose Save & Close, or drag it into their calendar.' },
  { id: 'sheet', label: 'A spreadsheet', how: 'One row per entry, dates as real dates, with the hours worked out.' }
];

function drawSend() {
  const b = app.built;
  const st = app.state.settings;
  if (!app.sendSel) app.sendSel = b.calendars.map(function (c) { return c.name; });
  const openFix = b.findings.filter(function (f) { return f.level === 'fix'; });
  const warn = $('#send-warn') || (function () { const w = h('p', { id: 'send-warn', class: 'send-warn', role: 'note' }); $('#view-send .view-head').appendChild(w); return w; })();
  warn.innerHTML = '';
  if (openFix.length) warn.appendChild(h('span', null, h('b', { text: U.plural(openFix.length, 'decision') + ' still open: ' }), openFix.map(function (f) { return f.title; }).join('; ') + '. Those entries are not in anyone\u2019s file yet. ',
    h('button', { class: 'link', type: 'button', text: 'Settle it in Check', onclick: function () { show('check'); } })));
  warn.hidden = !openFix.length;
  $('#send-sub').textContent = b.calendars.length > 1
    ? 'Each person gets a calendar file of their own entries. Pick who, then where it is going.'
    : 'One calendar file with every entry. Pick where it is going.';
  // people
  const list = $('#people');
  list.innerHTML = '';
  const all = b.calendars.length && app.sendSel.length === b.calendars.length;
  list.appendChild(h('div', { class: 'people-head' },
    h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: all ? true : null, onchange: function () { app.sendSel = this.checked ? b.calendars.map(function (c) { return c.name; }) : []; drawSend(); } }), U.plural(b.calendars.length, 'calendar') + ' from ' + seriesLabel()),
    h('span', { text: app.sendSel.length + ' picked' })));
  const rows = [];
  b.calendars.forEach(function (c) {
    const evs = eventsOf(c.name);
    const on = app.sendSel.indexOf(c.name) >= 0;
    const detail = (c.shifts ? U.plural(c.shifts, 'shift') + ', ' + U.hoursText(c.minutes) : U.plural(c.count, 'entry', 'entries')) +
      (evs.length ? ' \u00b7 ' + U.shortDate(c.first) + (c.last > c.first ? ' to ' + U.shortDate(c.last) : '') : '');
    const row = h('div', { class: 'person' + (app.inked[c.name] ? ' sent' : '') },
      h('input', { type: 'checkbox', id: 'p-' + U.slug(c.name), checked: on ? true : null, onchange: function () {
        if (this.checked) app.sendSel.push(c.name); else app.sendSel = app.sendSel.filter(function (n) { return n !== c.name; });
        drawSendGo();
      } }),
      h('label', { class: 'pn', for: 'p-' + U.slug(c.name), text: c.name }),
      h('span', { class: 'pd', text: detail }),
      h('span', { class: 'pa' },
        h('button', { class: 'btn btn-line btn-small', type: 'button', 'aria-label': 'Save ' + possessive(c.name) + ' calendar', onclick: function () { saveOne(c.name); } }, 'Save'),
        h('button', { class: 'btn btn-quiet btn-small', type: 'button', 'aria-label': 'Show the message for ' + c.name, onclick: function () { showMessage(c.name); } }, 'Message')));
    list.appendChild(row); rows.push(row);
  });
  if (!b.calendars.length) list.appendChild(h('p', { class: 'nochange', text: 'Nothing to send yet: open a schedule first.' }));
  const st0 = app.state.settings;
  if (st0.me) {
    const mine = myEvents();
    const n = sourcesOf(mine).length;
    if (n > 1) {
      const row = h('div', { class: 'person me-row' }, h('span', { class: 'me-mark', 'aria-hidden': 'true', text: '\u2605' }),
        h('span', { class: 'pn', text: 'Everything for ' + st0.me }),
        h('span', { class: 'pd', text: U.plural(mine.length, 'entry', 'entries') + ' from ' + n + ' schedules, in one calendar for your own phone' }),
        h('span', { class: 'pa' }, h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: saveMine }, 'Save mine')));
      list.insertBefore(row, list.children[1] || null);
    }
  }
  stagger(rows);
  // destination
  const dests = $('#dest-opts');
  dests.innerHTML = '';
  DESTS.forEach(function (d) {
    dests.appendChild(h('label', null, h('input', { type: 'radio', name: 'dest', value: d.id, checked: app.dest === d.id ? true : null, onchange: function () { app.dest = d.id; drawSendGo(); } }),
      h('span', null, h('b', { text: d.label }))));
  });
  // options
  const opts = $('#send-opts');
  opts.innerHTML = '';
  opts.appendChild(h('div', { class: 'row2' },
    h('label', { class: 'field' }, 'Reminder',
      h('select', { onchange: function () { st.alarm = this.value === '' ? null : +this.value; } },
        [['', 'None'], ['15', '15 minutes before'], ['30', '30 minutes before'], ['60', 'An hour before'], ['120', 'Two hours before'], ['1440', 'The day before']].map(function (o) {
          return h('option', { value: o[0], selected: String(st.alarm == null ? '' : st.alarm) === o[0] ? true : null, text: o[1] });
        }))),
    h('label', { class: 'field' }, 'Start each title with',
      h('input', { type: 'text', value: st.titlePrefix, placeholder: 'e.g. Shop: ', onchange: function () { st.titlePrefix = this.value; } }))));
  const hasRepeats = M.output.joinRepeats(b.events).series.length > 0;
  if (hasRepeats) opts.appendChild(h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: st.join ? true : null, onchange: function () { st.join = this.checked; } }),
    h('span', null, 'Join weekly repeats into one repeating entry ', h('small', { text: '(tidier in the calendar; send the whole file again if it changes)' }))));
  const hasLeave = b.events.some(function (e) { return e.kind === 'leave'; });
  if (hasLeave || st.includeLeave === false) opts.appendChild(h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: st.includeLeave ? true : null, onchange: function () { st.includeLeave = this.checked; rebuild(false); } }), 'Put holidays and leave in as all-day entries'));
  drawSendGo();
  if (!app.lastSaved) $('#done').hidden = true;
  if (!$('#msg-box').childNodes.length && app.sendSel.length) showMessage(app.selected && app.sendSel.indexOf(app.selected) >= 0 ? app.selected : app.sendSel[0]);
}

function drawSendGo() {
  const go = $('#send-go');
  go.innerHTML = '';
  const n = app.sendSel.length;
  const d = DESTS.filter(function (x) { return x.id === app.dest; })[0];
  let label;
  if (app.dest === 'sheet') label = n ? 'Save the spreadsheet (' + U.plural(n, 'calendar') + ')' : 'Pick someone first';
  else label = !n ? 'Pick someone first' : n === 1 ? 'Save ' + possessive(app.sendSel[0]) + ' calendar file' : 'Save ' + n + ' calendar files';
  go.appendChild(h('button', { class: 'btn btn-ink', type: 'button', disabled: n ? null : true, onclick: saveSelected }, label));
  go.appendChild(h('p', { class: 'view-sub', text: d.how }));
  const also = h('div', { class: 'also' });
  const several = app.built.calendars.length > 1;
  if (several) also.appendChild(h('button', { class: 'link', type: 'button', text: 'Everyone in one file', onclick: saveCombined }));
  also.appendChild(h('button', { class: 'link', type: 'button', text: 'Google Calendar CSV', onclick: function () { saveCSV('google'); } }));
  also.appendChild(h('button', { class: 'link', type: 'button', text: 'Outlook CSV', onclick: function () { saveCSV('outlook'); } }));
  also.appendChild(h('button', { class: 'link', type: 'button', text: several ? 'Print a sheet each' : 'Print it', onclick: printSheets }));
  const rotaSrc = gridSource();
  if (rotaSrc) {
    also.appendChild(h('button', { class: 'link', type: 'button', text: 'The corrected rota (.xlsx)', onclick: function () { saveRota(rotaSrc); } }));
    also.appendChild(h('button', { class: 'link', type: 'button', text: 'Print the rota for the wall', onclick: function () { printRota(rotaSrc); } }));
  }
  if (several) also.appendChild(h('button', { class: 'link', type: 'button', text: 'Copy every message', onclick: function () { copyText(selectedEvents().names.map(function (nm) { return M.output.personMessage(nm, eventsOf(nm), { tz: app.state.settings.tz }); }).join('\n\n'), 'Every message'); } }));
  go.appendChild(also);
}

function icsOpts(name) {
  const st = app.state.settings;
  return { name: name, tz: st.tz, now: Date.now(), series: st.series, alarm: st.alarm, titlePrefix: st.titlePrefix, join: st.join, noAllDayAlarms: true, describeSource: true, sourceWord: 'schedule' };
}
function selectedEvents() {
  const names = app.built.calendars.map(function (c) { return c.name; }).filter(function (n) { return app.sendSel.indexOf(n) >= 0; });
  return { names: names, events: app.built.events.filter(function (e) { return names.indexOf(e.calendar) >= 0; }) };
}
function fileBase() { return U.slug(seriesLabel()); }
function calFileName(name) { const a = U.slug(name), b = fileBase(); return (a === b || b.indexOf(a) === 0 ? b : a + '-' + b) + '.ics'; }

function saveOne(name) {
  const evs = eventsOf(name);
  if (!evs.length) { toast(name + ' has nothing to save.'); return; }
  const fname = calFileName(name);
  download(fname, M.output.toICS(evs, icsOpts(name + (app.built.calendars.length > 1 ? ': ' + seriesLabel() : ''))), 'text/calendar');
  afterSave([name], fname, evs.length);
}

function saveMine() {
  const me = app.state.settings.me;
  const evs = myEvents();
  if (!evs.length) { toast('Nothing of yours to save yet.'); return; }
  const fname = U.slug(me) + '-everything.ics';
  const o = icsOpts(me + ': everything');
  download(fname, M.output.toICS(evs, o), 'text/calendar');
  afterSave([me], fname, evs.length);
}

function saveSelected() {
  const sel = selectedEvents();
  if (!sel.names.length) return;
  const st = app.state.settings;
  if (app.dest === 'sheet') {
    const fname = fileBase() + '.xlsx';
    const tz = st.tz;
    const sheets = [M.output.eventsSheet(sel.events, tz)];
    const hs = M.changes.hoursSummary(sel.events, { tz: tz, by: 'calendar', period: 'week' });
    if (hs.rows.length) {
      const rows = [['Calendar'].concat(hs.periods.map(function (p) { return p.label; }), ['Total hours'])];
      hs.rows.forEach(function (r) { rows.push([r.group].concat(r.cells.map(function (m) { return Math.round(m / 60 * 100) / 100; }), [Math.round(r.total / 60 * 100) / 100])); });
      sheets.push({ name: 'Hours', rows: rows, types: ['text'].concat(hs.periods.map(function () { return 'number'; }), ['number']), widths: [22].concat(hs.periods.map(function () { return 14; }), [12]) });
    }
    download(fname, M.output.toXLSX(sheets), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    afterSave(sel.names, fname, sel.events.length, true);
    return;
  }
  if (sel.names.length === 1) { saveOne(sel.names[0]); return; }
  const files = [];
  const messages = [];
  sel.names.forEach(function (n) {
    const evs = eventsOf(n);
    if (!evs.length) return;
    files.push({ name: U.slug(n) + '.ics', data: M.output.toICS(evs, icsOpts(n + ': ' + seriesLabel())) });
    messages.push('--- ' + n + ' (' + U.slug(n) + '.ics) ---\n' + M.output.personMessage(n, evs, { tz: st.tz }));
  });
  files.push({ name: 'messages.txt', data: messages.join('\n\n') + '\n' });
  files.push({ name: 'read-me.txt', data: readMe(sel.names.length) });
  const now = new Date();
  const fname = fileBase() + '-calendars.zip';
  download(fname, M.zip.writeZip(files, { y: now.getFullYear(), m: now.getMonth() + 1, d: now.getDate(), h: now.getHours(), mi: now.getMinutes() }), 'application/zip');
  afterSave(sel.names, fname, sel.events.length);
}

function readMe(n) {
  const d = DESTS.filter(function (x) { return x.id === app.dest; })[0];
  return 'Calendar files made by Pencilled in from ' + seriesLabel() + '.\r\n\r\n' +
    'There is one .ics file for each of the ' + n + ' people. Send each person theirs, with their message from messages.txt.\r\n' +
    d.how + '\r\n\r\n' +
    'Each entry keeps the same ID in every file made from this schedule, so when it changes, the update moves the entry instead of adding a second copy.\r\n';
}

function saveCombined() {
  const sel = selectedEvents();
  if (!sel.events.length) { toast('Pick someone first.'); return; }
  const o = icsOpts(seriesLabel());
  o.withName = app.built.calendars.length > 1;
  const fname = fileBase() + '-everyone.ics';
  download(fname, M.output.toICS(sel.events, o), 'text/calendar');
  afterSave(sel.names, fname, sel.events.length);
}

function saveCSV(kind) {
  const sel = selectedEvents();
  if (!sel.events.length) { toast('Pick someone first.'); return; }
  const st = app.state.settings;
  const o = { titlePrefix: st.titlePrefix, alarm: st.alarm, withName: app.built.calendars.length > 1 };
  const fname = fileBase() + (kind === 'google' ? '-google-calendar.csv' : '-outlook.csv');
  download(fname, '\ufeff' + (kind === 'google' ? M.output.toGoogleCSV(sel.events, o) : M.output.toOutlookCSV(sel.events, o)), 'text/csv');
  afterSave(sel.names, fname, sel.events.length, true);
}

function afterSave(names, fname, count, notCalendar) {
  const st = app.state;
  app.lastSaved = fname;
  if (!notCalendar) {
    // remember what was sent, so next time Changes can say what moved
    const snap = M.session.snapshot(app.built.events.filter(function (e) { return names.indexOf(e.calendar) >= 0; }));
    const keep = st.sent && st.sent.events ? st.sent.events.filter(function (e) { return names.indexOf(e.calendar) < 0; }) : [];
    st.sent = { label: U.shortDate(realToday(), true), events: keep.concat(snap) };
    if (!app.sample) store('pencilled-in.sent', JSON.stringify(st.sent));
    names.forEach(function (n) { app.inked[n] = true; });
    inkBlocks();
  }
  drawCounts();
  const d = DESTS.filter(function (x) { return x.id === app.dest; })[0];
  const done = $('#done');
  done.hidden = false;
  done.innerHTML = '';
  done.appendChild(h('h3', { text: 'Saved ' + fname }));
  done.appendChild(h('p', { text: (notCalendar ? U.plural(count, 'entry', 'entries') + ' for ' + U.plural(names.length, 'calendar') + '. ' : U.plural(count, 'entry', 'entries') + ' for ' + (names.length === 1 ? names[0] : names.length + ' people, a file each, with messages.txt saying what to send whom') + '. ') + (notCalendar ? '' : d.how) }));
  done.appendChild(h('p', { text: 'When the schedule changes, open the new version and use Changes: only what moved goes out, and it replaces the old entries instead of doubling them.' }));
  if (app.view === 'send') drawSendGo();
  $$('.person').forEach(function (p) { const l = p.querySelector('.pn'); if (l && app.inked[l.textContent]) p.classList.add('sent'); });
  toast('Saved ' + fname + '.');
}

function showMessage(name) {
  const box = $('#msg-box');
  box.innerHTML = '';
  if (!name) return;
  const text = M.output.personMessage(name, eventsOf(name), { tz: app.state.settings.tz });
  const ta = h('textarea', { 'aria-label': 'Message for ' + name, spellcheck: 'false' });
  ta.value = text;
  box.appendChild(h('h3', { text: 'The message for ' + name }));
  box.appendChild(ta);
  box.appendChild(h('div', { class: 'msg-actions' }, h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () { copyText(ta.value, 'The message'); } }, 'Copy it'),
    h('span', { class: 'view-sub', text: 'Paste it into WhatsApp, a text or an email, with the calendar file.' })));
}

function printSheets() {
  const sel = selectedEvents();
  const p = $('#print');
  p.innerHTML = '';
  sel.names.forEach(function (n) {
    const evs = eventsOf(n).sort(function (a, b) { return a.day - b.day || (a.start || 0) - (b.start || 0); });
    const sheet = h('div', { class: 'psheet' }, h('h2', { text: n }), h('p', { text: seriesLabel() }));
    const t = h('table', null, h('thead', null, h('tr', null, h('th', { text: 'Day' }), h('th', { text: 'Time' }), h('th', { text: 'What' }), h('th', { text: 'Where' }))));
    const body = h('tbody');
    evs.forEach(function (e) { body.appendChild(h('tr', null, h('td', { text: U.shortDate(e.day, true) }), h('td', { text: U.timeRange(e) }), h('td', { text: e.title }), h('td', { text: e.location }))); });
    t.appendChild(body);
    sheet.appendChild(t);
    const shifts = evs.filter(function (e) { return e.kind === 'shift'; });
    if (shifts.length) sheet.appendChild(h('p', { text: U.plural(shifts.length, 'shift') + ', ' + U.hoursText(shifts.reduce(function (a, e) { return a + M.checks.realMinutes(e, app.state.settings.tz); }, 0)) }));
    p.appendChild(sheet);
  });
  window.print();
}


// --- the rota back out, with every fix in it --------------------------------------------
function gridSource() {
  return app.state.sources.filter(function (x) { const r = app.built.per[x.id]; return x.role !== 'previous' && r && (r.layout === 'grid-people' || r.layout === 'grid-dates'); })[0] || null;
}
function rotaOpts(src) {
  const r = app.built.per[src.id];
  // the people on the rota, with anything added by hand for them; nobody else
  const order = [];
  r.events.forEach(function (e) { if (order.indexOf(e.calendar) < 0) order.push(e.calendar); });
  const evs = app.built.events.filter(function (e) { return e.src && (e.src.sourceId === src.id || (e.src.sourceId === 'added' && order.indexOf(e.calendar) >= 0)) && e.status !== 'CANCELLED'; });
  return { events: evs, opts: { calendars: order, codes: r.codes, tz: app.state.settings.tz, title: seriesLabel() + ' (checked ' + U.shortDate(realToday(), true) + ')' } };
}
function saveRota(src) {
  const o = rotaOpts(src);
  const sheet = M.output.rotaSheet(o.events, o.opts);
  delete sheet.grid;
  const fname = fileBase() + '-checked-rota.xlsx';
  download(fname, M.output.toXLSX([sheet]), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  toast('Saved ' + fname + ': the rota as checked, with your fixes in it, ready to send round or pin up.');
}
function printRota(src) {
  const o = rotaOpts(src);
  const g = M.output.rotaRows(o.events, o.opts);
  const p = $('#print');
  p.innerHTML = '';
  const t = h('table', { class: 'rota-print' }, h('thead', null, h('tr', null, g.header.map(function (x) { return h('th', { text: x }); }))));
  const body = h('tbody');
  g.rows.forEach(function (r) { body.appendChild(h('tr', null, h('th', { text: r.name }), r.cells.map(function (c) { return h('td', { text: c }); }), h('td', { text: (Math.round(r.minutes / 60 * 10) / 10).toString() }))); });
  t.appendChild(body);
  const keys = Object.keys(o.opts.codes || {}).filter(function (k) { const c = o.opts.codes[k]; return c && !c.off && c.start != null; });
  p.appendChild(h('div', { class: 'psheet wall' }, h('h2', { text: o.opts.title }), t,
    keys.length ? h('p', { text: keys.map(function (k) { const c = o.opts.codes[k]; return k + ' = ' + (c.label ? c.label + ' ' : '') + U.hm(c.start) + '\u2013' + U.hm(c.end % 1440); }).join('   ') }) : null));
  window.print();
}
