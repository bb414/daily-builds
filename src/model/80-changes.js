// ---------------------------------------------------------------------------
// Changes since the version people were sent, the update file that moves
// their calendar entries rather than adding copies, and hours counted back
// out of any calendar.
// ---------------------------------------------------------------------------

function liveOnly(evs) { return evs.filter(function (e) { return e.status !== 'CANCELLED'; }); }

function sameTime(a, b) { return a.allDay === b.allDay && a.day === b.day && (a.allDay || (a.start === b.start && a.end === b.end && a.endDay === b.endDay)); }

// Returns { calendars: { name: { added, removed, changed, same } }, counts }
function diffEvents(oldEvents, newEvents) {
  const byKey = function (list) {
    const m = {};
    liveOnly(list).forEach(function (e) {
      let k = e.calendar + '\u0001' + e.key, n = 1;
      while (m[k]) { n++; k = e.calendar + '\u0001' + e.key + '#' + n; }
      m[k] = e;
    });
    return m;
  };
  const a = byKey(oldEvents), b = byKey(newEvents);
  const cals = {};
  const slot = function (name) { return cals[name] = cals[name] || { added: [], removed: [], changed: [], same: [] }; };
  Object.keys(b).forEach(function (k) {
    const n = b[k], o = a[k];
    if (!o) { slot(n.calendar).added.push(n); return; }
    const what = [];
    if (o.day !== n.day) what.push('day');
    if (!sameTime(o, n) && o.day === n.day) what.push('time');
    else if (o.day !== n.day && (o.start !== n.start || o.end !== n.end)) what.push('time');
    if (o.title !== n.title) what.push('title');
    if ((o.location || '') !== (n.location || '')) what.push('place');
    if (!!o.tentative !== !!n.tentative) what.push('confirmed');
    if (what.length) slot(n.calendar).changed.push({ from: o, to: n, what: what });
    else slot(n.calendar).same.push(n);
  });
  Object.keys(a).forEach(function (k) { if (!b[k]) slot(a[k].calendar).removed.push(a[k]); });
  const counts = { added: 0, removed: 0, changed: 0, same: 0, people: 0 };
  Object.keys(cals).forEach(function (c) {
    const x = cals[c];
    ['added', 'removed', 'changed', 'same'].forEach(function (k) { counts[k] += x[k].length; });
    if (x.added.length || x.removed.length || x.changed.length) counts.people++;
    x.added.sort(function (p, q) { return p.day - q.day || (p.start || 0) - (q.start || 0); });
    x.removed.sort(function (p, q) { return p.day - q.day || (p.start || 0) - (q.start || 0); });
    x.changed.sort(function (p, q) { return p.to.day - q.to.day; });
  });
  return { calendars: cals, counts: counts };
}

function realUid(ev) {
  // our own earlier files carry the UID we gave them; reuse it so the update lands on the same entry
  if (ev.uid && ev.kind === 'imported' && !/\|/.test(ev.uid)) return ev.uid;
  return null;
}

// The file of just the changes for one person (or everyone): new and moved entries, and cancellations.
function updateICS(diffCal, opts) {
  const seqs = {}, uids = {};
  diffCal.changed.forEach(function (c) { seqs[c.to.id] = (c.from.seq || 0) + 1; if (realUid(c.from)) uids[c.to.id] = realUid(c.from); });
  diffCal.removed.forEach(function (e) { seqs[e.id] = (e.seq || 0) + 1; if (realUid(e)) uids[e.id] = realUid(e); });
  const evs = diffCal.added.concat(diffCal.changed.map(function (c) { return c.to; }));
  // build with a UID override where the earlier file used a different one
  const o = Object.assign({}, opts, { seqFor: function (e) { return seqs[e.id] || 0; } });
  let text = toICS(evs, Object.assign({}, o, { cancelled: diffCal.removed }));
  Object.keys(uids).forEach(function (id) {
    const ev = evs.concat(diffCal.removed).filter(function (e) { return e.id === id; })[0];
    if (!ev) return;
    const ours = uidFor(ev, opts.series);
    if (ours !== uids[id]) text = text.split('UID:' + ours + '\r\n').join('UID:' + uids[id] + '\r\n');
  });
  return text;
}

function changeLine(c) {
  const from = c.from, to = c.to;
  const t = function (e) { return e.allDay ? (e.tentative ? 'time TBC' : 'all day') : hm(e.start) + '\u2013' + hm(e.end); };
  if (c.what.indexOf('day') >= 0) return to.title + ' moves from ' + shortDate(from.day) + ' ' + t(from) + ' to ' + shortDate(to.day) + ' ' + t(to);
  const bits = [];
  if (c.what.indexOf('time') >= 0) bits.push('now ' + t(to) + ' (was ' + t(from) + ')');
  if (c.what.indexOf('confirmed') >= 0 && !to.tentative) bits.push('time confirmed: ' + t(to));
  if (c.what.indexOf('title') >= 0) bits.push('now \u201c' + to.title + '\u201d (was \u201c' + from.title + '\u201d)');
  if (c.what.indexOf('place') >= 0) bits.push('now at ' + (to.location || 'no place given') + (from.location ? ' (was ' + from.location + ')' : ''));
  return shortDate(to.day) + '  ' + (c.what.indexOf('title') >= 0 ? '' : to.title + ': ') + bits.join(', ');
}

function changeMessage(name, diffCal) {
  const fn = firstName(name);
  const n = diffCal.added.length + diffCal.removed.length + diffCal.changed.length;
  if (!n) return '';
  const lines = [(fn ? 'Hi ' + fn + ', ' : '') + (n === 1 ? 'one change' : n + ' changes') + ' to ' + (fn ? 'your' : 'the') + ' calendar:'];
  const all = [];
  diffCal.changed.forEach(function (c) { all.push({ d: c.to.day, s: c.to.start || 0, l: changeLine(c) }); });
  diffCal.added.forEach(function (e) { all.push({ d: e.day, s: e.start || 0, l: shortDate(e.day) + '  new: ' + (e.allDay ? 'all day' : hm(e.start) + '\u2013' + hm(e.end)) + ' ' + e.title }); });
  diffCal.removed.forEach(function (e) { all.push({ d: e.day, s: e.start || 0, l: shortDate(e.day) + '  cancelled: ' + (e.allDay ? '' : hm(e.start) + '\u2013' + hm(e.end) + ' ') + e.title }); });
  all.sort(function (a, b) { return a.d - b.d || a.s - b.s; }).forEach(function (x) { lines.push(x.l); });
  lines.push('The attached file moves the entries in your calendar; it does not add copies.');
  return lines.join('\n');
}

// --- hours ---------------------------------------------------------------------------
function normTitle(t) {
  return clean(String(t || '').replace(/^(?:(?:re|fw|fwd|aw|wg|sv)\s*:\s*)+/i, '').replace(/\s*\((?:copy|updated|moved|rescheduled)\)\s*$/i, '').replace(/\s*[-\u2013]\s*(?:updated|moved|rescheduled)$/i, '')) || '(no title)';
}

function groupFor(e, by, rules) {
  const hay = lower([e.title, e.location, e.category, e.notes].join(' '));
  for (let i = 0; i < (rules || []).length; i++) {
    const r = rules[i];
    if (r.match && hay.indexOf(lower(r.match)) >= 0) return r.group || r.match;
  }
  if (by === 'title') return normTitle(e.title);
  if (by === 'category') return e.category || '(no category)';
  if (by === 'location') return e.location || '(no place)';
  return e.calendar || '(no calendar)';
}

// opts: { tz, by: 'calendar'|'title'|'category'|'location', period: 'week'|'month'|'total', from, to, rules, allDayMinutes }
function hoursSummary(events, opts) {
  opts = opts || {};
  const tz = opts.tz || 'Europe/London';
  const by = opts.by || 'calendar', period = opts.period || 'week';
  const list = liveOnly(events).filter(function (e) {
    if (e.transp === 'TRANSPARENT' && !e.allDay) return false;
    if (opts.from != null && e.day < opts.from) return false;
    if (opts.to != null && e.day > opts.to) return false;
    return true;
  });
  const keyOf = function (d) {
    if (period === 'week') return mondayOf(d);
    if (period === 'month') { const p = fromDayNum(d); return dayNum(p.y, p.m, 1); }
    return 0;
  };
  const periods = {};
  const groups = {};
  let counted = 0, skippedAllDay = 0;
  list.forEach(function (e) {
    let mins;
    if (e.allDay) {
      if (!opts.allDayMinutes || e.kind === 'leave' && !opts.countLeave) { skippedAllDay++; return; }
      mins = opts.allDayMinutes * Math.max(1, e.endDay - e.day);
    } else mins = realMinutes(e, tz);
    if (mins <= 0) return;
    const pk = keyOf(e.day);
    periods[pk] = true;
    const g = groupFor(e, by, opts.rules);
    const row = groups[g] = groups[g] || { group: g, by: {}, total: 0, count: 0 };
    row.by[pk] = (row.by[pk] || 0) + mins;
    row.total += mins; row.count++;
    counted++;
  });
  const pkeys = Object.keys(periods).map(Number).sort(function (a, b) { return a - b; });
  const rows = Object.keys(groups).map(function (g) { const r = groups[g]; return { group: r.group, cells: pkeys.map(function (k) { return r.by[k] || 0; }), total: r.total, count: r.count }; })
    .sort(function (a, b) { return b.total - a.total || (a.group < b.group ? -1 : 1); });
  const totals = pkeys.map(function (k, i) { return rows.reduce(function (s, r) { return s + r.cells[i]; }, 0); });
  const label = function (k) {
    if (period === 'week') return 'w/c ' + shortDate(k);
    if (period === 'month') { const p = fromDayNum(k); return MON3[p.m - 1] + ' ' + p.y; }
    return 'Total';
  };
  return { periods: pkeys.map(function (k) { return { key: k, label: label(k) }; }), rows: rows, totals: totals,
    grand: rows.reduce(function (s, r) { return s + r.total; }, 0), counted: counted, skippedAllDay: skippedAllDay, by: by, period: period };
}

function hoursCSV(summary) {
  const rows = [['Group'].concat(summary.periods.map(function (p) { return p.label; }), ['Total hours', 'Events'])];
  const h = function (m) { return (Math.round(m / 60 * 100) / 100).toFixed(2); };
  summary.rows.forEach(function (r) { rows.push([r.group].concat(r.cells.map(h), [h(r.total), r.count])); });
  rows.push(['Total'].concat(summary.totals.map(h), [h(summary.grand), summary.counted]));
  return toCSV(rows);
}

function timesheetRows(events, opts) {
  const tz = opts.tz || 'Europe/London';
  const rows = [['Date', 'Day', 'Start', 'End', 'Hours', 'Group', 'Title', 'Calendar', 'Location']];
  liveOnly(events).filter(function (e) { return !e.allDay && (opts.from == null || e.day >= opts.from) && (opts.to == null || e.day <= opts.to) && e.transp !== 'TRANSPARENT'; })
    .sort(function (a, b) { return a.day - b.day || a.start - b.start; }).forEach(function (e) {
      rows.push([isoDate(e.day), WD3[weekday(e.day)], hm(e.start), hm(e.end), (Math.round(realMinutes(e, tz) / 60 * 100) / 100).toFixed(2), groupFor(e, opts.by || 'calendar', opts.rules), e.title, e.calendar, e.location]);
    });
  return rows;
}

M.changes = { diffEvents, updateICS, changeMessage, changeLine, hoursSummary, hoursCSV, timesheetRows, normTitle, groupFor };
