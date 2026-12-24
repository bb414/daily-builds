// ---------------------------------------------------------------------------
// Working out what kind of schedule a table is, then reading events out of it.
//   grid-people  people down the side, days across (the usual staff rota)
//   grid-dates   days down the side, people across
//   list         one event per row (term cards, fixture tables, exports)
//   timetable    times down the side, weekdays across (a class timetable)
//   lines        a fixture list as lines of text
// ---------------------------------------------------------------------------

const OFF_RE = /^(?:off|o|x|-|rest|rd|r|day off|n\/a|na|nw|not working|not in|-+|\/|unavailable)$/i;
const LEAVE_WORDS = [
  [/^(?:h|hol|hols|holiday|holidays|al|a\/l|annual leave|leave|vac|vacation)$/i, 'Holiday'],
  [/^(?:bh|b\/h|bank hol|bank holiday)$/i, 'Bank holiday'],
  [/^(?:sick|s\/l|off sick|ill)$/i, 'Off sick'],
  [/^(?:toil|lieu|day in lieu)$/i, 'Day in lieu'],
  [/^(?:trn|training|course)$/i, 'Training']
];
const TOTAL_RE = /^(?:total|totals|hours|hrs|sum|subtotal|grand total|weekly hours|total hours|staff on|cover|notes?)\b/i;

function leaveLabel(t) {
  for (let i = 0; i < LEAVE_WORDS.length; i++) if (LEAVE_WORDS[i][0].test(t)) return LEAVE_WORDS[i][1];
  return null;
}

function cellStr(cell) { return cell ? cell.text || '' : ''; }

// --- the key to shift codes ---------------------------------------------
// Reads "E = 07:00-15:00", "L: Late 2pm-10pm", "Early (E) 7-3" and two- or three-cell legends.
function findCodes(rows, lines) {
  const codes = {};
  function add(code, rest, where) {
    const c = clean(code).toUpperCase().replace(/[()]/g, '');
    // a code the key gives times to is a shift, even one ("O") that would otherwise mean off
    if (!/^[A-Z][A-Z0-9/]{0,4}$/.test(c) || /^OFF$/.test(c)) return false;
    const rm = /(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?\s*(?:-|\u2013|to|till|until)\s*\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)/i.exec(rest);
    if (!rm) return false;
    const r = parseTimeRange(rm[1]);
    if (!r || r.openEnd) return false;
    // the label is the words before the times, without any note in brackets: "Late, 14:00-22:00 (we close...)" -> Late
    let label = rest.replace(/\([^)]*\)/g, ' ').replace(rm[1], '\u0000').split('\u0000')[0];
    if (!clean(label.replace(/[,;:=\u2013-]/g, ''))) label = rest.replace(/\([^)]*\)/g, ' ').replace(rm[1], ' ');
    label = clean(label.replace(/[,;:=()\u2013-]+/g, ' ').replace(/\bshift\b/i, '')).split(' ').slice(0, 3).join(' ');
    if (label.toUpperCase() === c || /^\d/.test(label)) label = '';
    if (!codes[c]) codes[c] = { start: r.start, end: r.end, label: label ? label[0].toUpperCase() + label.slice(1) : '', where: where };
    return true;
  }
  (rows || []).forEach(function (row, ri) {
    row.forEach(function (cell, ci) {
      const t = cellStr(cell);
      let m = /^([A-Za-z][A-Za-z0-9/]{0,4})\s*(?:=|:|-|\u2013)\s*(.+)$/.exec(t);
      if (m && add(m[1], m[2], { r: ri, c: ci })) return;
      m = /^([A-Za-z][A-Za-z ]{1,20}?)\s*\(([A-Za-z][A-Za-z0-9]{0,3})\)\s*(.+)$/.exec(t);
      if (m && add(m[2], m[1] + ' ' + m[3], { r: ri, c: ci })) return;
    });
    // legend across cells: "E" | "Early" | "07:00-15:00"  or "E" | "07:00-15:00"
    for (let ci = 0; ci + 1 < row.length; ci++) {
      const a = cellStr(row[ci]);
      // a code across cells is one letter, or capitals as written ("LD"); "Ann | 9-5" is a person
      if (!/^(?:[A-Za-z]|[A-Z][A-Z0-9/]{1,3})$/.test(a)) continue;
      const b = cellStr(row[ci + 1]), c = ci + 2 < row.length ? cellStr(row[ci + 2]) : '';
      // only a short row is a key: "E | 07:00-15:00" or "E | Early | 07:00-15:00", never "Tom | 9-5 | OFF | 10-4"
      const filled = row.filter(function (x) { return x.text; }).length;
      // "E | Early | 06:30 | 14:30" and "E | 06:30 | 14:30": the times in cells of their own
      const d = ci + 3 < row.length ? cellStr(row[ci + 3]) : '';
      const ta = parseTime(b), tb = parseTime(c), tc = parseTime(d);
      if (filled <= 3 && ta && tb && !parseTimeRange(b)) { add(a, b + '-' + c, { r: ri, c: ci }); continue; }
      if (filled <= 4 && /^[A-Za-z][A-Za-z ]+$/.test(b) && !OFF_RE.test(b) && tb && tc && !parseTimeRange(c)) { add(a, b + ' ' + c + '-' + d, { r: ri, c: ci }); continue; }
      if (filled <= 2 && parseTimeRange(b)) add(a, b, { r: ri, c: ci });
      else if (filled <= 3 && c && /^[A-Za-z][A-Za-z ]+$/.test(b) && !OFF_RE.test(b) && parseTimeRange(c)) add(a, b + ' ' + c, { r: ri, c: ci });
    }
  });
  (lines || []).forEach(function (l, li) {
    const m = /^\s*([A-Za-z][A-Za-z0-9/]{0,4})\s*(?:=|:|-|\u2013)\s*(.+)$/.exec(l);
    if (m) add(m[1], m[2], { line: li });
  });
  return codes;
}

// One rota cell -> { status, shifts: [{start, end, label, code}], leave, note }
function readShiftCell(text, codes) {
  let t = clean(text).replace(/\*+$/, '').trim();
  if (!t) return { status: 'blank' };
  const up = t.toUpperCase();
  if (codes && codes[up]) {
    const k = codes[up];
    if (k.off) return { status: 'off' };
    return { status: 'shift', shifts: [{ start: k.start, end: k.end, label: k.label, code: up }] };
  }
  if (OFF_RE.test(t)) return { status: 'off' };
  const lv = leaveLabel(t);
  if (lv) return { status: 'leave', leave: lv };
  if (isTBC(t)) return { status: 'unread', reason: 'says "' + t + '" with no time' };
  // codes joined: "E/L", "E + L"
  const codeParts = up.split(/\s*[/+&,]\s*/);
  if (codeParts.length > 1 && codes && codeParts.every(function (p) { return codes[p] && !codes[p].off; })) {
    return { status: 'shift', shifts: codeParts.map(function (p) { const k = codes[p]; return { start: k.start, end: k.end, label: k.label, code: p }; }) };
  }
  // one or more time ranges, perhaps with a note: "7-11, 5-10", "9-5 Dover", "10-6 (till)"
  const pieces = t.split(/\s*(?:,|&|\+|\band\b|\s\/\s|;|\n)\s*/i).filter(Boolean);
  const shifts = [];
  let note = '';
  for (let i = 0; i < pieces.length; i++) {
    const p = pieces[i];
    let r = parseTimeRange(p);
    if (!r) {
      const m = /^(.*?\d[\d:.]*\s*(?:am|pm)?\s*(?:-|\u2013|to|till|until)\s*(?:\d[\d:.]*\s*(?:am|pm)?|late|close))\b\s*(.*)$/i.exec(p);
      if (m) { r = parseTimeRange(m[1]); if (r) note = clean((note + ' ' + m[2]).replace(/^[(\s]+|[)\s]+$/g, '')); }
    }
    if (!r) {
      const k = codes && codes[p.toUpperCase()];
      if (k && !k.off) { shifts.push({ start: k.start, end: k.end, label: k.label, code: p.toUpperCase() }); continue; }
      if (shifts.length) { note = clean(note + ' ' + p); continue; }
      return { status: 'unread', reason: /^[A-Za-z]{1,4}\d?$/.test(t) ? 'code "' + t + '" is not in the key' : 'could not read "' + t + '" as a time' , code: /^[A-Za-z]{1,4}\d?$/.test(t) ? up : null };
    }
    // "9-5 and 6-8": the second part comes after the first, so 6-8 is the evening
    const prev = shifts[shifts.length - 1];
    if (prev && r.start < 720 && !/am|pm|:\d\d|^\s*0/i.test(p) && r.start < prev.end && r.start + 720 >= prev.end && r.end + 720 - r.start <= 1440) {
      r = { start: r.start + 720, end: r.end + 720 > r.start + 720 ? r.end + 720 : r.end + 1440, openEnd: r.openEnd, notes: r.notes };
    }
    shifts.push({ start: r.start, end: r.end, openEnd: r.openEnd, label: '', notes: r.notes });
  }
  return { status: 'shift', shifts: shifts, note: note };
}

// --- dates in headers -----------------------------------------------------
function headerDate(cell, order) {
  if (!cell) return null;
  if (cell.kind === 'date' || cell.kind === 'datetime') return { day: cell.day, wd: null, full: true };
  if (cell.kind === 'number' && cell.num > 20000 && cell.num < 80000 && Math.floor(cell.num) === cell.num) {
    const c = serialToCell(cell.num, 'date', false);
    return { day: c.day, wd: null, full: true, serial: true };
  }
  const t = cellStr(cell);
  if (!t || t.length > 40) return null;
  // "9-5" and "4-9" are shifts, not the 9th of May or the 4th of September
  if (/^\d{1,2}(?:[:.]\d{2})?\s*-\s*\d{1,2}(?:[:.]\d{2})?$/.test(t) || parseTimeRange(t)) return null;
  const p = parseDate(t, order);
  if (!p || p.invalid) return null;
  if (p.rest && /[a-z]{3,}/i.test(p.rest) && !/^\(?\s*(?:bank hol|bh)/i.test(p.rest)) return null;
  if (p.weekdayOnly) return { wd: p.wd, dom: p.dayOfMonth, partial: true };
  if (p.y == null) return { m: p.m, d: p.d, wd: p.wd, partial: true };
  return { day: dayNum(p.y, p.m, p.d), wd: p.wd, full: true, y: p.y };
}

// Fill in the actual days for a header of dates, weekday names or year-less dates.
function settleHeaderDates(hdrs, ctx) {
  // hdrs: [{c, h}] in column order. ctx: { weekStartDay, ref }
  const out = [];
  let prev = null;
  const notes = [];
  let needWeek = false;
  hdrs.forEach(function (x, i) {
    const h = x.h;
    let day = null, mismatch = null;
    if (h.full) day = h.day;
    else if (h.m) {
      const ry = resolveYear(h.m, h.d, h.wd, { ref: ctx.ref, prev: prev != null ? prev : ctx.weekStartDay });
      if (ry) { day = dayNum(ry.y, h.m, h.d); }
    } else if (h.wd != null) {
      let base = prev != null ? prev + 1 : ctx.weekStartDay;
      if (base == null) { needWeek = true; base = ctx.fallbackWeek; }
      day = base + ((h.wd - weekday(base) + 7) % 7);
      if (h.dom != null && fromDayNum(day).d !== h.dom) {
        // "Mon 4": find the nearest day with that weekday and day of the month
        for (let k = -21; k <= 21; k += 7) {
          if (fromDayNum(day + k).d === h.dom) { day = day + k; break; }
        }
      }
    }
    if (day != null && h.wd != null && weekday(day) !== h.wd) mismatch = h.wd;
    if (day != null) prev = day;
    out.push({ c: x.c, day: day, wdMismatch: mismatch, text: x.text });
  });
  return { cols: out, needWeek: needWeek, notes: notes };
}

// Three day columns make a header; two do when nothing else but a name heading is in the row.
function enoughDates(row, hits) {
  if (hits.length >= 3) return true;
  if (hits.length < 2) return false;
  const others = row.filter(function (c, i) { return c.text && !hits.some(function (h) { return h.c === i; }); });
  return others.length <= 1;
}

function dateishRow(row, order) {
  const hits = [];
  row.forEach(function (cell, c) {
    const h = headerDate(cell, order);
    if (h) hits.push({ c: c, h: h, text: cellStr(cell) });
  });
  return hits;
}

// --- detecting the layout ---------------------------------------------------
const ROLE_WORDS = [
  ['date', /^(?:date|dates|day\/date|date\/day|when|fixture date|match date|event date|date of event|start date|session date|shift date|on)$/],
  ['day', /^(?:day|weekday|day of week)$/],
  ['range', /^(?:times?|hours|shift|shift times?|session times?|timing|time slot|slot)$/],
  ['start', /^(?:start|start time|from|begins?|starts?|kick ?off|ko|k\.o\.?|time from|meet|start at)$/],
  ['end', /^(?:end|end time|finish|finish time|to|until|ends?|time to|end at)$/],
  ['end-date', /^(?:end date|finish date|until date|to date)$/],
  ['opponent', /^(?:opponents?|opposition|versus|vs\.?|v|against|playing)$/],
  ['title', /^(?:event|events|title|subject|what|activity|fixture|session|module|course|match|description of event|name of event|item|class|lecture|meeting|occasion|summary|event name|activity name|module title)$/],
  ['location', /^(?:venue|location|where|room|place|ground|address|pitch|site|building|meeting point)$/],
  ['homeaway', /^(?:h\/a|home\/away|ha|h or a|home or away|h\/a\/n)$/],
  ['who', /^(?:who|name|names|person|people|staff|employee|driver|lead|leads|assigned to|host|organiser|organizer|responsible|volunteer|player|attendees|owner)$/],
  ['category', /^(?:team|category|type|group|squad|competition|comp|league|kind|calendar|tag|module code|code|activity type)$/],
  ['notes', /^(?:notes?|details|comments?|info|information|description|remarks|extra|kit|other)$/],
  ['weeks', /^(?:weeks?|wks|teaching weeks|week pattern|weeks taught)$/],
  ['duration', /^(?:duration|length|mins|minutes|hours long|how long)$/],
  ['allday', /^(?:all day|all-day|all day event)$/],
  ['datetime', /^(?:start date\/time|date\/time|date and time|date & time|datetime|start datetime|when \(date and time\))$/],
  ['status', /^(?:status|confirmed\??|state)$/]
];
function roleForHeading(t) {
  const h = lower(t).replace(/[:*?#]+$/, '').replace(/\s*\(.*\)$/, '').trim();
  for (let i = 0; i < ROLE_WORDS.length; i++) if (ROLE_WORDS[i][1].test(h)) return ROLE_WORDS[i][0];
  if (/\bdate\b/.test(h) && /\btime\b/.test(h)) return 'datetime';
  if (/\bdate\b/.test(h)) return 'date';
  if (/\b(?:start|kick)\b/.test(h) && /\btime\b/.test(h)) return 'start';
  if (/\b(?:end|finish)\b/.test(h)) return 'end';
  if (/\btime\b/.test(h)) return 'range';
  if (/\b(?:venue|location|room)\b/.test(h)) return 'location';
  if (/\bnotes?\b/.test(h)) return 'notes';
  return null;
}

function cellLooks(cell, order) {
  const t = cellStr(cell);
  if (!t) return 'blank';
  if (cell.kind === 'date' || cell.kind === 'datetime') return cell.kind;
  if (cell.kind === 'time') return 'time';
  if (cell.kind === 'number') {
    if (cell.num > 20000 && cell.num < 80000) return 'date';
    if (cell.num >= 0 && cell.num < 1) return 'time';
    return 'number';
  }
  if (isTBC(t)) return 'tbc';
  if (/^(?:h|a|n|home|away|neutral)$/i.test(t)) return 'homeaway';
  if (/^\d{1,2}\s*-\s*\d{1,2}\s*[,;]/.test(clean(t)) && parseWeeks(t)) return 'weeks';
  if (/^\d{1,2}(?:[:.]\d{2})?\s*-\s*\d{1,2}(?:[:.]\d{2})?$/.test(clean(t)) && parseTimeRange(t)) return 'range';
  const p = parseDate(t, order);
  if (p && !p.invalid) {
    if (p.weekdayOnly) return 'weekday';
    if (p.rest && parseTime(p.rest)) return 'datetime';
    if (p.rest && parseTimeRange(p.rest)) return 'datetime';
    if (!p.rest) return 'date';
  }
  if (parseTimeRange(t)) return 'range';
  if (parseTime(t) && /[:.]|am|pm/i.test(t)) return 'time';
  if (/^\d{1,2}$/.test(t)) return 'number';
  if (parseWeeks(t) && /[-,]|wk|week/i.test(t)) return 'weeks';
  if (parseDuration(t) != null) return 'duration';
  return 'text';
}

function analyseTable(table, opts) {
  opts = opts || {};
  const rows = table.rows;
  const allText = [];
  rows.slice(0, 400).forEach(function (r) { r.forEach(function (c) { if (c.text) allText.push(c.text); }); });
  const order = opts.order || voteOrder(allText).order;
  const orderSure = opts.order ? true : voteOrder(allText).sure;
  const ctxText = [];
  rows.slice(0, 6).forEach(function (r) { r.forEach(function (c) { if (c.text) ctxText.push(c.text); }); });
  ctxText.push(table.name || '');
  const context = findContext(ctxText.concat(opts.extraContext || []), order);
  const codes = findCodes(rows);
  const cands = [];

  // grid with dates across
  let best = null;
  rows.slice(0, 30).forEach(function (row, r) {
    const hits = dateishRow(row, order).filter(function (h) { return h.c > 0; });
    if (enoughDates(row, hits) && (!best || hits.length > best.hits.length)) best = { r: r, hits: hits };
  });
  if (best) {
    const score = gridScore(rows, best.r, best.hits.map(function (h) { return h.c; }), codes, false);
    cands.push({ layout: 'grid-people', score: score, header: best.r });
  }
  // grid with dates down the side
  const cols = rows.reduce(function (a, r) { return Math.max(a, r.length); }, 0);
  let bestCol = null;
  for (let c = 0; c < Math.min(cols, 4); c++) {
    let n = 0, firstR = -1;
    for (let r = 0; r < rows.length; r++) {
      if (headerDate(rows[r][c], order)) { n++; if (firstR < 0) firstR = r; }
    }
    if ((n >= 3 || (n === 2 && rows.length <= 6)) && (!bestCol || n > bestCol.n)) bestCol = { c: c, n: n, firstR: firstR };
  }
  if (bestCol && bestCol.firstR > 0) {
    const hr = bestCol.firstR - 1;
    const nameCols = [];
    for (let c = bestCol.c + 1; c < cols; c++) {
      const t = cellStr(rows[hr][c]);
      if (t && !roleForHeading(t) && cellLooks(rows[hr][c], order) === 'text') nameCols.push(c);
    }
    if (nameCols.length >= 2) {
      const score = gridScore(transpose(rows), bestCol.c, [], codes, true, nameCols, bestCol.c, hr);
      cands.push({ layout: 'grid-dates', score: score, header: hr, dateCol: bestCol.c, nameCols: nameCols });
    }
  }
  // class timetable: weekdays across, times down
  rows.slice(0, 15).forEach(function (row, r) {
    const wds = row.map(function (c, ci) { return { c: ci, w: weekdayWord(cellStr(c)) }; }).filter(function (x) { return x.w != null && x.c > 0; });
    if (wds.length < 3) return;
    let times = 0, texts = 0, timesCells = 0;
    for (let rr = r + 1; rr < rows.length; rr++) {
      const first = cellStr(rows[rr][0]);
      if (parseTime(first) || parseTimeRange(first) || rows[rr][0] && rows[rr][0].kind === 'time') times++;
      wds.forEach(function (x) {
        const k = cellLooks(rows[rr][x.c] || blankCell(), order);
        if (k === 'text') texts++;
        if (k === 'range' || k === 'time') timesCells++;
      });
    }
    if (times >= 3 && texts > timesCells) cands.push({ layout: 'timetable', score: 0.75 + Math.min(0.2, texts / 200), header: r, dayCols: wds });
  });
  // a list: one event per row
  const list = listRoles(rows, order);
  if (list) cands.push({ layout: 'list', score: list.score, header: list.header, roles: list.roles });
  cands.sort(function (a, b) { return b.score - a.score; });
  return { order: order, orderSure: orderSure, context: context, codes: codes, candidates: cands, layout: cands.length ? cands[0].layout : 'none', pick: cands[0] || null };
}

function transpose(rows) {
  const cols = rows.reduce(function (a, r) { return Math.max(a, r.length); }, 0);
  const out = [];
  for (let c = 0; c < cols; c++) { const row = []; for (let r = 0; r < rows.length; r++) row.push(rows[r][c] || blankCell()); out.push(row); }
  return out;
}

function gridScore(rows, headerRow, dateCols, codes, transposed, nameCols, dateCol, hr) {
  let good = 0, all = 0;
  if (transposed) {
    // rows here are columns of the original; nameCols index into them
    nameCols.forEach(function (c) {
      const col = rows[c] || [];
      for (let r = hr + 1; r < col.length; r++) {
        const t = cellStr(col[r]);
        if (!t) continue;
        all++;
        const k = readShiftCell(t, codes);
        if (k.status !== 'unread' || /^[A-Za-z]{1,3}$/.test(t)) good++;
      }
    });
  } else {
    for (let r = headerRow + 1; r < rows.length; r++) {
      dateCols.forEach(function (c) {
        const t = cellStr(rows[r][c]);
        if (!t) return;
        all++;
        const k = readShiftCell(t, codes);
        if (k.status !== 'unread' || /^[A-Za-z]{1,3}$/.test(t)) good++;
      });
    }
  }
  if (!all) return 0.2;
  return 0.4 + 0.6 * good / all;
}

function listRoles(rows, order) {
  let header = -1, bestHits = 0;
  for (let r = 0; r < Math.min(rows.length, 12); r++) {
    const hits = rows[r].filter(function (c) { return c.text && roleForHeading(c.text); }).length;
    if (hits > bestHits) { bestHits = hits; header = r; }
  }
  if (bestHits < 2) header = -1;
  const cols = rows.reduce(function (a, r) { return Math.max(a, r.length); }, 0);
  const roles = [];
  const used = {};
  const body = rows.slice(header + 1).filter(function (r) { return r.some(function (c) { return c.text; }); });
  if (!body.length) return null;
  for (let c = 0; c < cols; c++) {
    const head = header >= 0 ? cellStr(rows[header][c]) : '';
    let role = head ? roleForHeading(head) : null;
    const looks = {};
    let n = 0;
    body.slice(0, 200).forEach(function (r) {
      const k = cellLooks(r[c] || blankCell(), order);
      if (k === 'blank') return;
      looks[k] = (looks[k] || 0) + 1; n++;
    });
    const share = function (k) { return n ? (looks[k] || 0) / n : 0; };
    if (role === 'range' && share('time') > 0.6 && share('range') < 0.3) role = used.start ? 'end' : 'start';
    if (role === 'date' && share('datetime') > 0.5) role = 'datetime';
    if (role === 'title' && share('homeaway') > 0.8) role = 'homeaway';
    if (role === 'title' && used.title) role = 'subtitle';
    if (!role && n) {
      if (share('date') + share('tbc') > 0.6 && !used.date) role = 'date';
      else if (share('datetime') > 0.6 && !used.datetime) role = 'datetime';
      else if (share('weekday') > 0.6 && !used.day) role = 'day';
      else if (share('range') > 0.6 && !used.range) role = 'range';
      else if (share('time') + share('tbc') > 0.6) role = used.start ? 'end' : 'start';
      else if (share('homeaway') > 0.8) role = 'homeaway';
      else if (share('weeks') > 0.6) role = 'weeks';
      else if (share('duration') > 0.6) role = 'duration';
      else if (share('text') > 0.5) role = used.title ? 'notes' : 'title';
    }
    if (role && used[role] && ['notes'].indexOf(role) < 0) role = role === 'title' ? 'notes' : null;
    if (role) used[role] = true;
    roles.push({ c: c, role: role || 'ignore', header: head });
  }
  const hasWhen = used.date || used.datetime || (used.day && (used.weeks || used.start || used.range));
  if (!hasWhen) return null;
  if (!used.title && !used.opponent) {
    const firstText = roles.filter(function (x) { return x.role === 'notes' || x.role === 'category' || x.role === 'location' || x.role === 'who'; })[0];
    if (firstText && firstText.role === 'notes') firstText.role = 'title';
  }
  let score = 0.5 + (header >= 0 ? 0.25 : 0) + Math.min(0.2, bestHits * 0.04);
  return { header: header, roles: roles, score: score };
}

M.layout = { enoughDates, analyseTable, readShiftCell, findCodes, roleForHeading, cellLooks, headerDate, settleHeaderDates, transpose, listRoles, ROLE_WORDS: ROLE_WORDS.map(function (r) { return r[0]; }) };
