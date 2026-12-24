// --- Changes: what moved since the version people were sent -----------------------------

function drawChanges() {
  const src = $('#changes-src');
  const box = $('#changes');
  src.innerHTML = ''; box.innerHTML = '';
  const prev = M.session.previousEvents(app.state);
  const pick = h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () { $('#prev-input').click(); } }, prev ? 'Compare with another version' : 'Open the version you sent');
  const input = h('input', { type: 'file', id: 'prev-input', hidden: true, accept: '.csv,.tsv,.txt,.xlsx,.ods,.docx,.html,.htm,.ics,.vcs,.zip', onchange: function () { readFiles(this.files, 'previous'); this.value = ''; } });
  if (!prev) {
    $('#changes-title').textContent = 'What changed since you sent it';
    $('#changes-sub').textContent = '';
    src.appendChild(h('p', { text: 'Open the version people already have: the earlier spreadsheet, or a calendar file this page made. Pencilled in matches every entry to its earlier self and sends only the difference, with the same IDs, so calendars move entries rather than doubling them.' }));
    src.appendChild(pick); src.appendChild(input);
    if (!app.sample) box.appendChild(h('p', { class: 'nochange', text: 'Saving calendars under Send also keeps a note of what you sent on this device, so next time this view can compare by itself.' }));
    return;
  }
  const d = M.changes.diffEvents(prev.events, app.built.events);
  const n = d.counts.added + d.counts.removed + d.counts.changed;
  $('#changes-title').textContent = n ? U.plural(n, 'change') + ' for ' + U.plural(d.counts.people, 'person', 'people') : 'Nothing has changed';
  $('#changes-sub').textContent = n ? 'Everyone else\u2019s calendar is already right. Send each person below their update.' : 'Every entry is where it was in the earlier version, so there is nothing to send.';
  src.appendChild(h('span', { html: 'Comparing <b>' + esc(seriesLabel()) + '</b> now with <b>' + esc(prev.name) + '</b>' + (prev.source ? ', the version sent before' : '') + '.' }));
  src.appendChild(pick); src.appendChild(input);
  if (prev.source) src.appendChild(h('button', { class: 'btn btn-quiet btn-small', type: 'button', onclick: function () { app.state.sources = app.state.sources.filter(function (s) { return s.role !== 'previous'; }); rebuild(false); }, text: 'Stop comparing' }));
  const names = Object.keys(d.calendars).filter(function (c) { const x = d.calendars[c]; return x.added.length || x.removed.length || x.changed.length; });
  const order = app.built.calendars.map(function (c) { return c.name; });
  names.sort(function (a, b) { const ia = order.indexOf(a), ib = order.indexOf(b); return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib); });
  const cards = [];
  names.forEach(function (name) {
    const x = d.calendars[name];
    const ul = h('ul');
    x.changed.forEach(function (c) { ul.appendChild(h('li', { class: 'mov', text: M.changes.changeLine(c) })); });
    x.added.forEach(function (e) { ul.appendChild(h('li', { class: 'add', text: U.shortDate(e.day) + '  ' + U.timeRange(e) + ' ' + e.title })); });
    x.removed.forEach(function (e) { ul.appendChild(h('li', { class: 'rem', text: U.shortDate(e.day) + '  ' + U.timeRange(e) + ' ' + e.title })); });
    const k = x.added.length + x.removed.length + x.changed.length;
    const card = h('article', { class: 'change' }, h('h3', null, name, h('small', { text: U.plural(k, 'change') })), ul,
      h('div', { class: 'acts' },
        h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: function () { saveUpdate(name, x); } }, 'Save ' + possessive(name) + ' update'),
        h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () { copyText(M.changes.changeMessage(name, x), 'The message'); } }, 'Copy the message')));
    box.appendChild(card); cards.push(card);
  });
  if (names.length > 1) {
    box.appendChild(h('div', { class: 'change' }, h('h3', { text: 'Everyone at once' }),
      h('p', { class: 'view-sub', text: 'A zip with an update file for each of the ' + names.length + ' people and changes.txt with their messages.' }),
      h('div', { class: 'acts', style: 'margin-top:10px' }, h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: function () { saveAllUpdates(names, d); } }, 'Save all ' + names.length + ' updates'))));
  }
  stagger(cards);
}

function updateOpts(name) { const o = icsOpts(name + ': ' + seriesLabel() + ' (update)'); o.join = false; return o; }

function saveUpdate(name, x) {
  const fname = U.slug(name) + '-update.ics';
  download(fname, M.changes.updateICS(x, updateOpts(name)), 'text/calendar');
  afterUpdate([name], fname);
}

function saveAllUpdates(names, d) {
  const files = [], msgs = [];
  names.forEach(function (n) {
    files.push({ name: U.slug(n) + '-update.ics', data: M.changes.updateICS(d.calendars[n], updateOpts(n)) });
    msgs.push('--- ' + n + ' ---\n' + M.changes.changeMessage(n, d.calendars[n]));
  });
  files.push({ name: 'changes.txt', data: msgs.join('\n\n') + '\n' });
  const fname = fileBase() + '-updates.zip';
  const now = new Date();
  download(fname, M.zip.writeZip(files, { y: now.getFullYear(), m: now.getMonth() + 1, d: now.getDate(), h: now.getHours(), mi: now.getMinutes() }), 'application/zip');
  afterUpdate(names, fname);
}

function afterUpdate(names, fname) {
  const snap = M.session.snapshot(app.built.events.filter(function (e) { return names.indexOf(e.calendar) >= 0; }));
  const st = app.state;
  const keep = st.sent && st.sent.events ? st.sent.events.filter(function (e) { return names.indexOf(e.calendar) < 0; }) : [];
  st.sent = { label: U.shortDate(realToday(), true), events: keep.concat(snap) };
  if (!app.sample) store('pencilled-in.sent', JSON.stringify(st.sent));
  names.forEach(function (n) { app.inked[n] = true; });
  drawCounts();
  toast('Saved ' + fname + '. Opening it moves, adds and cancels the entries; nothing is doubled.');
}

// --- Hours: counted back out of any calendar -------------------------------------------------

function drawHours() {
  const b = app.built;
  const H = app.hours;
  const imported = b.events.length && b.events.every(function (e) { return e.kind === 'imported'; });
  if (!H.by) {
    H.by = imported ? (b.events.some(function (e) { return e.category; }) ? 'category' : 'title') : 'calendar';
    // a long span reads better by month than as a wall of weekly columns
    const days = b.events.map(function (e) { return e.day; });
    if (days.length && Math.max.apply(null, days) - Math.min.apply(null, days) > 56) H.period = 'month';
  }
  const ctl = $('#hours-controls');
  ctl.innerHTML = '';
  const seg = function (label, key, opts) {
    return h('div', { class: 'field' }, label, h('div', { class: 'seg', role: 'group', 'aria-label': label }, opts.map(function (o) {
      return h('button', { type: 'button', 'aria-pressed': H[key] === o[0] ? 'true' : 'false', onclick: function () { H[key] = o[0]; drawHours(); } }, o[1]);
    })));
  };
  ctl.appendChild(seg('Add up by', 'by', [['calendar', 'person'], ['title', 'title'], ['category', 'category'], ['location', 'place']]));
  ctl.appendChild(seg('For each', 'period', [['week', 'week'], ['month', 'month'], ['total', 'all']]));
  ctl.appendChild(h('label', { class: 'field' }, 'From', h('input', { type: 'date', value: H.from != null ? U.isoDate(H.from) : '', onchange: function () { H.from = dayFromInput(this.value); drawHours(); } })));
  ctl.appendChild(h('label', { class: 'field' }, 'To', h('input', { type: 'date', value: H.to != null ? U.isoDate(H.to) : '', onchange: function () { H.to = dayFromInput(this.value); drawHours(); } })));
  ctl.appendChild(h('label', { class: 'field' }, 'All-day entries count as',
    h('select', { onchange: function () { H.allDay = +this.value; drawHours(); } }, [[0, 'nothing'], [450, '7\u00bd hours'], [480, '8 hours']].map(function (o) { return h('option', { value: o[0], selected: H.allDay === o[0] ? true : null, text: o[1] }); }))));
  const match = h('input', { type: 'text', placeholder: 'a word, e.g. Coombe', 'aria-label': 'Word to look for' });
  const group = h('input', { type: 'text', placeholder: 'counts as, e.g. Coombe Cycles', 'aria-label': 'Group it counts as' });
  const rules = h('div', { class: 'rules-list' });
  (app.state.hoursRules || []).forEach(function (r, i) {
    rules.appendChild(h('span', null, '\u201c' + r.match + '\u201d \u2192 ' + (r.group || r.match) + ' ', h('button', { class: 'link', type: 'button', 'aria-label': 'Remove the rule for ' + r.match, text: '\u00d7', onclick: function () { app.state.hoursRules.splice(i, 1); drawHours(); } })));
  });
  ctl.appendChild(h('div', { class: 'field' }, 'Group anything that mentions', h('div', { style: 'display:flex;gap:6px;flex-wrap:wrap' }, match, group,
    h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () {
      if (!match.value.trim()) { match.focus(); return; }
      app.state.hoursRules.push({ match: match.value.trim(), group: group.value.trim() || match.value.trim() }); drawHours();
    } }, 'Add')), rules));
  const sum = M.changes.hoursSummary(b.events, { tz: app.state.settings.tz, by: H.by, period: H.period, from: H.from, to: H.to, rules: app.state.hoursRules, allDayMinutes: H.allDay });
  $('#hours-title').textContent = sum.grand ? U.hoursText(sum.grand) + ' in ' + U.plural(sum.counted, 'entry', 'entries') : 'No timed entries to count';
  $('#hours-sub').textContent = sum.grand ? 'Counted in real time, so a shift across the night the clocks change counts its true length. Cancelled entries and ones marked free are left out' + (sum.skippedAllDay ? ', and ' + U.plural(sum.skippedAllDay, 'all-day entry', 'all-day entries') + (sum.skippedAllDay === 1 ? ' counts' : ' count') + ' as nothing unless you say otherwise' : '') + '.' : 'Open a calendar file or a schedule with times to count hours.';
  const out = $('#hours-out');
  out.innerHTML = '';
  if (!sum.rows.length) return;
  const fmt = function (m) { return m ? (Math.round(m / 60 * 100) / 100).toFixed(2) : '\u2013'; };
  const t = h('table', { class: 'htable' });
  t.appendChild(h('thead', null, h('tr', null, h('th', { scope: 'col', text: { calendar: 'Person', title: 'Title', category: 'Category', location: 'Place' }[H.by] }),
    sum.periods.map(function (p) { return h('th', { scope: 'col', text: p.label }); }), h('th', { scope: 'col', text: 'Hours' }))));
  const body = h('tbody');
  sum.rows.forEach(function (r) {
    body.appendChild(h('tr', null, h('td', { text: r.group }), r.cells.map(function (m) { return h('td', { class: m ? '' : 'z', text: fmt(m) }); }), h('td', { text: fmt(r.total) })));
  });
  t.appendChild(body);
  t.appendChild(h('tfoot', null, h('tr', null, h('td', { text: 'Total' }), sum.totals.map(function (m) { return h('td', { text: fmt(m) }); }), h('td', { text: fmt(sum.grand) }))));
  const left = h('div', null, h('div', { class: 'htable-wrap' }, t));
  const ex = h('div', { class: 'hours-exports' },
    h('button', { class: 'btn btn-ink btn-small', type: 'button', onclick: function () { download(fileBase() + '-hours.csv', '\ufeff' + M.changes.hoursCSV(sum), 'text/csv'); toast('Saved the hours as a CSV for a spreadsheet.'); } }, 'Save these hours (CSV)'),
    h('button', { class: 'btn btn-line btn-small', type: 'button', onclick: function () { saveTimesheet(sum); } }, 'Timesheet, one row an entry (.xlsx)'));
  left.appendChild(ex);
  out.appendChild(left);
  const max = Math.max.apply(null, sum.rows.map(function (r) { return r.total; }));
  const bars = h('div', { class: 'bars' }, h('h3', { text: 'Share of the ' + U.hoursText(sum.grand) }));
  sum.rows.slice(0, 12).forEach(function (r) {
    bars.appendChild(h('div', { class: 'bar-row' }, h('span', { class: 'lab' }, h('span', { text: r.group }), h('b', { text: U.hoursText(r.total) })),
      h('span', { class: 'track', 'aria-hidden': 'true' }, h('span', { class: 'fill', style: 'width:' + Math.max(1, r.total / max * 100).toFixed(1) + '%' }))));
  });
  if (sum.rows.length > 12) bars.appendChild(h('p', { class: 'view-sub', text: 'and ' + (sum.rows.length - 12) + ' more in the table' }));
  out.appendChild(bars);
}

function saveTimesheet(sum) {
  const H = app.hours, tz = app.state.settings.tz;
  const rows = M.changes.timesheetRows(app.built.events, { tz: tz, by: H.by, from: H.from, to: H.to, rules: app.state.hoursRules });
  const sheetRows = rows.map(function (r, i) { return i ? [dayFromInput(r[0]), r[1], toMin(r[2]), toMin(r[3]), +r[4], r[5], r[6], r[7], r[8]] : r; });
  const summary = [['Group'].concat(sum.periods.map(function (p) { return p.label; }), ['Total hours'])];
  sum.rows.forEach(function (r) { summary.push([r.group].concat(r.cells.map(function (m) { return Math.round(m / 60 * 100) / 100; }), [Math.round(r.total / 60 * 100) / 100])); });
  download(fileBase() + '-timesheet.xlsx', M.output.toXLSX([
    { name: 'Timesheet', rows: sheetRows, types: ['date', 'text', 'time', 'time', 'number', 'text', 'text', 'text', 'text'], widths: [16, 6, 8, 8, 8, 22, 36, 18, 22] },
    { name: 'Summary', rows: summary, types: ['text'].concat(sum.periods.map(function () { return 'number'; }), ['number']), widths: [26].concat(sum.periods.map(function () { return 14; }), [12]) }
  ]), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  toast('Saved the timesheet: one row per entry, and a summary sheet.');
}
function toMin(t) { const m = /^(\d\d):(\d\d)$/.exec(t || ''); return m ? +m[1] * 60 + +m[2] : ''; }
