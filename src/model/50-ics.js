// ---------------------------------------------------------------------------
// Calendar files in: iCalendar (.ics) from Google, Outlook and Apple, and the
// older vCalendar (.vcs) some phones still export. Repeating events are
// expanded (RRULE, EXDATE, RDATE, moved and cancelled occurrences), time zones
// are honoured, including Outlook's Windows names, and everything is shown in
// the time zone you choose.
// ---------------------------------------------------------------------------

const WINDOWS_ZONES = {
  'gmt standard time': 'Europe/London', 'greenwich standard time': 'Atlantic/Reykjavik', 'utc': 'UTC', 'coordinated universal time': 'UTC',
  'w. europe standard time': 'Europe/Berlin', 'central europe standard time': 'Europe/Prague', 'central european standard time': 'Europe/Warsaw',
  'romance standard time': 'Europe/Paris', 'e. europe standard time': 'Europe/Chisinau', 'gtb standard time': 'Europe/Bucharest',
  'fle standard time': 'Europe/Kiev', 'russian standard time': 'Europe/Moscow', 'eastern standard time': 'America/New_York',
  'central standard time': 'America/Chicago', 'mountain standard time': 'America/Denver', 'pacific standard time': 'America/Los_Angeles',
  'singapore standard time': 'Asia/Singapore', 'china standard time': 'Asia/Shanghai', 'tokyo standard time': 'Asia/Tokyo',
  'india standard time': 'Asia/Kolkata', 'aus eastern standard time': 'Australia/Sydney', 'w. australia standard time': 'Australia/Perth',
  'new zealand standard time': 'Pacific/Auckland', 'korea standard time': 'Asia/Seoul', 'taipei standard time': 'Asia/Taipei',
  'arabian standard time': 'Asia/Dubai', 'south africa standard time': 'Africa/Johannesburg', 'israel standard time': 'Asia/Jerusalem',
  'turkey standard time': 'Europe/Istanbul', 'hong kong standard time': 'Asia/Hong_Kong', 'malay peninsula standard time': 'Asia/Kuala_Lumpur'
};

const ZONE_CACHE = Object.create(null);
function zoneOK(tz) {
  if (!tz) return false;
  if (ZONE_CACHE[tz] != null) return !!ZONE_CACHE[tz];
  try {
    ZONE_CACHE[tz] = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch (e) { ZONE_CACHE[tz] = false; }
  return !!ZONE_CACHE[tz];
}
function partsInZone(ms, tz) {
  if (!zoneOK(tz)) tz = 'UTC';
  const p = {};
  ZONE_CACHE[tz].formatToParts(new Date(ms)).forEach(function (x) { p[x.type] = x.value; });
  return { y: +p.year, m: +p.month, d: +p.day, h: (+p.hour) % 24, mi: +p.minute, s: +p.second };
}
// minutes to add to UTC to get local wall time
function offsetAt(ms, tz) {
  if (tz === 'UTC' || !tz) return 0;
  const p = partsInZone(ms, tz);
  return Math.round((Date.UTC(p.y, p.m - 1, p.d, p.h, p.mi, p.s) - Math.floor(ms / 1000) * 1000) / 60000);
}
// Wall-clock time to UTC. A time that happens twice (the hour the clocks go back) is
// the first of the two, as RFC 5545 says; one that never happens moves forward an hour.
function wallToUtc(day, min, tz) {
  const guess = day * 86400000 + min * 60000;
  if (tz === 'UTC' || !tz) return guess;
  let best = null;
  [offsetAt(guess - 86400000, tz), offsetAt(guess + 86400000, tz)].forEach(function (o) {
    const ms = guess - o * 60000;
    const back = utcToWall(ms, tz);
    if (back.day === day && back.min === min && (best == null || ms < best)) best = ms;
  });
  if (best != null) return best;
  const o1 = offsetAt(guess, tz);
  let ms = guess - o1 * 60000;
  const o2 = offsetAt(ms, tz);
  if (o2 !== o1) ms = guess - o2 * 60000;
  return ms;
}
function utcToWall(ms, tz) {
  const local = ms + offsetAt(ms, tz) * 60000;
  const day = Math.floor(local / 86400000);
  return { day: day, min: Math.round((local - day * 86400000) / 60000) };
}
// Does this wall-clock time exist (spring forward) and is it doubled (autumn)?
function wallStatus(day, min, tz) {
  const ms = wallToUtc(day, min, tz);
  const back = utcToWall(ms, tz);
  if (back.day !== day || back.min !== min) return 'missing';
  const later = utcToWall(ms + 3600000, tz);
  if (later.day === day && later.min === min) return 'twice';
  const earlier = utcToWall(ms - 3600000, tz);
  if (earlier.day === day && earlier.min === min) return 'twice';
  return 'ok';
}

function resolveZoneName(tzid, vtz) {
  if (!tzid) return null;
  let t = String(tzid).replace(/^"|"$/g, '').replace(/^\/+/, '');
  // "/mozilla.org/20070129_1/Europe/London" keeps only the zone; "America/Argentina/Buenos_Aires" is a zone already
  if (!zoneOK(t)) {
    const parts = t.split('/');
    for (let i = 1; i < parts.length - 1; i++) { const tail = parts.slice(i).join('/'); if (zoneOK(tail)) { t = tail; break; } }
  }
  if (zoneOK(t)) {
    // "europe/london" is accepted, but written back with its proper capitals
    const canon = ZONE_CACHE[t].resolvedOptions().timeZone;
    return canon && canon.toLowerCase() === t.toLowerCase() ? canon : t;
  }
  const w = Object.prototype.hasOwnProperty.call(WINDOWS_ZONES, t.toLowerCase()) ? WINDOWS_ZONES[t.toLowerCase()] : null;
  if (w) return w;
  const m = /\(UTC([+-]\d\d:\d\d)?\)\s*(.*)$/i.exec(t);
  if (m) {
    if (/london|edinburgh|dublin|lisbon/i.test(m[2])) return 'Europe/London';
    if (/amsterdam|berlin|rome|stockholm|vienna/i.test(m[2])) return 'Europe/Berlin';
    if (/prague|bratislava|budapest/i.test(m[2])) return 'Europe/Prague';
    if (/brussels|copenhagen|madrid|paris/i.test(m[2])) return 'Europe/Paris';
    if (/singapore|kuala/i.test(m[2])) return 'Asia/Singapore';
    if (/eastern time/i.test(m[2])) return 'America/New_York';
    if (/pacific time/i.test(m[2])) return 'America/Los_Angeles';
    if (!m[1]) return 'UTC';
  }
  if (vtz && Object.prototype.hasOwnProperty.call(vtz, tzid) && Array.isArray(vtz[tzid])) return 'vtz:' + tzid;
  return null;
}

// --- reading the file -------------------------------------------------------
function unfoldICS(text) {
  const raw = text.replace(/^\ufeff/, '').replace(/\r\n?/g, '\n').split('\n');
  // vCalendar quoted-printable values carry on over lines that end in "="
  const joined = [];
  for (let i = 0; i < raw.length; i++) {
    let line = raw[i];
    if (/^[^:]*QUOTED-PRINTABLE[^:]*:/i.test(line)) {
      while (/=$/.test(line) && i + 1 < raw.length) { line = line.slice(0, -1) + raw[++i]; }
    }
    joined.push(line);
  }
  return joined.join('\n').replace(/\n[ \t]/g, '').split('\n');
}
function decodeQP(s, charset) {
  const bytes = [];
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '=' && /^[0-9A-F]{2}$/i.test(s.substr(i + 1, 2))) { bytes.push(parseInt(s.substr(i + 1, 2), 16)); i += 2; }
    else { const b = utf8Encode(s[i]); for (let k = 0; k < b.length; k++) bytes.push(b[k]); }
  }
  const arr = Uint8Array.from(bytes);
  return /utf-?8/i.test(charset || 'utf-8') || validUtf8(arr, 0) ? utf8Decode(arr, 0) : cp1252Decode(arr);
}
function parsePropLine(line) {
  let i = 0, inQ = false;
  for (; i < line.length; i++) {
    const c = line[i];
    if (c === '"') inQ = !inQ;
    else if (c === ':' && !inQ) break;
  }
  if (i >= line.length) return null;
  const head = line.slice(0, i), value = line.slice(i + 1);
  const parts = [];
  let cur = '', q = false;
  for (let k = 0; k < head.length; k++) {
    const c = head[k];
    if (c === '"') { q = !q; continue; }
    if (c === ';' && !q) { parts.push(cur); cur = ''; continue; }
    cur += c;
  }
  parts.push(cur);
  const name = parts.shift().toUpperCase().replace(/^ITEM\d+\./, '');
  const params = {};
  parts.forEach(function (p) {
    const e = p.indexOf('=');
    if (e < 0) params[p.toUpperCase()] = true; // vCalendar 1.0 bare params like QUOTED-PRINTABLE
    else params[p.slice(0, e).toUpperCase()] = p.slice(e + 1);
  });
  if (params['QUOTED-PRINTABLE']) params.ENCODING = 'QUOTED-PRINTABLE';
  return { name: name, params: params, value: value };
}
function unescapeText(v) {
  return v.replace(/\\([\\;,nN])/g, function (m, c) { return c === 'n' || c === 'N' ? '\n' : c; });
}

function parseICS(text) {
  const lines = unfoldICS(text);
  const root = { type: 'ROOT', props: [], children: [] };
  const stack = [root];
  lines.forEach(function (line) {
    if (!line.trim()) return;
    const p = parsePropLine(line);
    if (!p) return;
    if (p.name === 'BEGIN') { const comp = { type: p.value.trim().toUpperCase(), props: [], children: [] }; stack[stack.length - 1].children.push(comp); stack.push(comp); return; }
    if (p.name === 'END') { if (stack.length > 1) stack.pop(); return; }
    if (p.params.ENCODING && /quoted-printable/i.test(p.params.ENCODING)) p.value = decodeQP(p.value, p.params.CHARSET);
    stack[stack.length - 1].props.push(p);
  });
  const cals = root.children.filter(function (c) { return c.type === 'VCALENDAR'; });
  if (!cals.length) throw new Error('This is not a calendar file: it has no BEGIN:VCALENDAR.');
  return cals;
}
function prop(comp, name) { for (let i = 0; i < comp.props.length; i++) if (comp.props[i].name === name) return comp.props[i]; return null; }
function propsAll(comp, name) { return comp.props.filter(function (p) { return p.name === name; }); }

// "20270104", "20270104T070000", "20270104T070000Z" -> { day, min (null for a date), utc }
function parseICSDate(v) {
  const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$/.exec(String(v).trim());
  if (!m) return null;
  if (!validDate(+m[1], +m[2], +m[3])) return null;
  return { day: dayNum(+m[1], +m[2], +m[3]), min: m[4] != null ? +m[4] * 60 + +m[5] : null, utc: !!m[7] };
}
function parseICSDuration(v) {
  const m = /^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(String(v).trim());
  if (!m) return null;
  const mins = (+m[2] || 0) * 7 * 1440 + (+m[3] || 0) * 1440 + (+m[4] || 0) * 60 + (+m[5] || 0) + Math.floor((+m[6] || 0) / 60);
  return m[1] === '-' ? -mins : mins;
}

// --- time zones defined inside the file (VTIMEZONE) --------------------------
function parseOffset(v) { const m = /^([+-])(\d\d)(\d\d)/.exec(v || ''); return m ? (m[1] === '-' ? -1 : 1) * (+m[2] * 60 + +m[3]) : 0; }
function readVTimezones(cal) {
  const out = Object.create(null);
  cal.children.filter(function (c) { return c.type === 'VTIMEZONE'; }).forEach(function (vt) {
    const id = (prop(vt, 'TZID') || {}).value;
    if (!id) return;
    out[id] = vt.children.filter(function (o) { return o.type === 'STANDARD' || o.type === 'DAYLIGHT'; }).map(function (o) {
      return { type: o.type, start: parseICSDate((prop(o, 'DTSTART') || {}).value || '19700101T000000'),
        from: parseOffset((prop(o, 'TZOFFSETFROM') || {}).value), to: parseOffset((prop(o, 'TZOFFSETTO') || {}).value),
        rrule: prop(o, 'RRULE') ? parseRRule(prop(o, 'RRULE').value) : null };
    });
  });
  return out;
}
function vtzOffsetAtWall(obs, day, min) {
  // find the latest onset (in local wall time) at or before this moment
  const y = fromDayNum(day).y;
  let best = null, bestAt = -Infinity;
  obs.forEach(function (o) {
    const onsets = [];
    if (o.rrule && o.rrule.BYMONTH) {
      [y - 1, y].forEach(function (yy) {
        o.rrule.BYMONTH.forEach(function (mo) {
          (o.rrule.BYDAY || []).forEach(function (bd) { onsets.push(nthWeekday(yy, mo, bd.wd, bd.n || 1) * 1440 + (o.start ? o.start.min || 0 : 0)); });
        });
      });
    } else if (o.start) onsets.push(o.start.day * 1440 + (o.start.min || 0));
    onsets.forEach(function (at) { if (at <= day * 1440 + min && at > bestAt) { bestAt = at; best = o; } });
  });
  if (!best) best = obs[0];
  return best ? best.to : 0;
}

// --- repeating events ---------------------------------------------------------
const WD_CODES = { MO: 0, TU: 1, WE: 2, TH: 3, FR: 4, SA: 5, SU: 6 };
function parseRRule(v) {
  const r = {};
  String(v).split(';').forEach(function (part) {
    const e = part.indexOf('=');
    if (e < 0) return;
    const k = part.slice(0, e).toUpperCase(), val = part.slice(e + 1);
    if (k === 'BYDAY') r.BYDAY = val.split(',').map(function (x) { const m = /^([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)$/i.exec(x.trim()); return m ? { n: m[1] ? +m[1] : 0, wd: WD_CODES[m[2].toUpperCase()] } : null; }).filter(Boolean);
    else if (k === 'BYMONTH' || k === 'BYMONTHDAY' || k === 'BYSETPOS' || k === 'BYYEARDAY' || k === 'BYWEEKNO') r[k] = val.split(',').filter(function (x) { return /^[+-]?\d+$/.test(x.trim()); }).map(function (x) { return parseInt(x, 10); });
    else if (k === 'COUNT' || k === 'INTERVAL') { if (/^\d+$/.test(val.trim())) r[k] = parseInt(val, 10); }
    else if (k === 'UNTIL') r.UNTIL = parseICSDate(val);
    else r[k] = val.toUpperCase();
  });
  if (!r.INTERVAL || r.INTERVAL < 1) r.INTERVAL = 1;
  return r;
}
// vCalendar 1.0: "W1 MO TU #10", "D2 #0", "MD1 15 #5", "YM1 6 20271231T000000Z"
function parseVCSRule(v) {
  const m = /^(D|W|MP|MD|YM|YD)(\d+)\s*(.*)$/i.exec(String(v).trim());
  if (!m) return null;
  const r = { INTERVAL: +m[2] || 1 };
  const kind = m[1].toUpperCase();
  r.FREQ = kind === 'D' ? 'DAILY' : kind === 'W' ? 'WEEKLY' : kind[0] === 'M' ? 'MONTHLY' : 'YEARLY';
  const toks = m[3].split(/\s+/).filter(Boolean);
  const days = [], nums = [];
  let ordinal = 0;
  toks.forEach(function (t) {
    if (/^#\d+$/.test(t)) { const c = +t.slice(1); if (c > 0) r.COUNT = c; }
    else if (/^\d{8}T\d{6}Z?$/.test(t)) r.UNTIL = parseICSDate(t);
    else if (/^[1-5][+-]$/.test(t)) ordinal = (t[1] === '-' ? -1 : 1) * +t[0];
    else if (/^(MO|TU|WE|TH|FR|SA|SU)$/i.test(t)) { days.push({ n: ordinal, wd: WD_CODES[t.toUpperCase()] }); }
    else if (/^\d+$/.test(t)) nums.push(+t);
  });
  if (days.length) r.BYDAY = days;
  if (nums.length && kind === 'MD') r.BYMONTHDAY = nums;
  if (nums.length && kind === 'YM') r.BYMONTH = nums;
  return r;
}

// Expand a rule in local wall time. Returns day numbers (the time of day stays the start's).
// DTSTART is always the first occurrence and counts towards COUNT. Occurrences before
// fromDay are counted but not returned, so an old daily rule still reaches this year.
function expandRule(rule, startDay, untilDay, cap, fromDay) {
  const out = [];
  const limit = cap || 2000;
  const sp = fromDayNum(startDay);
  const untilD = rule.UNTIL ? rule.UNTIL.day : Infinity;
  const stop = Math.min(untilD, untilDay != null ? untilDay : Infinity);
  const count = rule.COUNT || Infinity;
  const from = fromDay != null ? fromDay : -Infinity;
  let produced = 0, hitWindow = false;
  if (startDay <= stop) { produced = 1; if (startDay >= from) out.push(startDay); }
  function accept(dlist) {
    dlist.sort(function (a, b) { return a - b; });
    if (rule.BYSETPOS) {
      const n = dlist.length;
      dlist = rule.BYSETPOS.map(function (p) { return p > 0 ? dlist[p - 1] : dlist[n + p]; }).filter(function (x) { return x != null; }).sort(function (a, b) { return a - b; });
    }
    for (let i = 0; i < dlist.length; i++) {
      const d = dlist[i];
      if (d <= startDay) continue;
      if (d > stop) { if (d <= untilD) hitWindow = true; return false; }
      if (produced >= count || out.length >= limit) return false;
      produced++;
      if (d >= from && (!out.length || out[out.length - 1] !== d)) out.push(d);
    }
    return true;
  }
  function monthDays(y, m) {
    let days = null;
    if (rule.BYMONTHDAY) {
      const dim = daysInMonth(y, m);
      days = rule.BYMONTHDAY.map(function (x) { return x > 0 ? x : dim + x + 1; }).filter(function (x) { return x >= 1 && x <= dim; }).map(function (x) { return dayNum(y, m, x); });
    }
    if (rule.BYDAY) {
      const byd = [];
      rule.BYDAY.forEach(function (bd) {
        if (bd.n) { const dd = nthWeekday(y, m, bd.wd, bd.n); if (fromDayNum(dd).m === m) byd.push(dd); }
        else { for (let d = 1; d <= daysInMonth(y, m); d++) { const dn = dayNum(y, m, d); if (weekday(dn) === bd.wd) byd.push(dn); } }
      });
      days = days ? days.filter(function (d) { return byd.indexOf(d) >= 0; }) : byd;
    }
    if (!days) days = sp.d <= daysInMonth(y, m) ? [dayNum(y, m, sp.d)] : [];
    return days;
  }
  if (!out.length && startDay <= stop) { /* the first occurrence is DTSTART itself */ }
  let guard = 0;
  if (rule.FREQ === 'DAILY') {
    for (let d = startDay; guard++ < 50000; d += rule.INTERVAL) {
      const p = fromDayNum(d);
      if (rule.BYMONTH && rule.BYMONTH.indexOf(p.m) < 0) { if (d > stop) break; continue; }
      if (rule.BYDAY && !rule.BYDAY.some(function (b) { return b.wd === weekday(d); })) { if (d > stop) break; continue; }
      if (rule.BYMONTHDAY && rule.BYMONTHDAY.indexOf(p.d) < 0) { if (d > stop) break; continue; }
      if (!accept([d])) break;
    }
  } else if (rule.FREQ === 'WEEKLY') {
    const wkst = WD_CODES[rule.WKST] != null ? WD_CODES[rule.WKST] : 0;
    let weekStart = startDay - ((weekday(startDay) - wkst + 7) % 7);
    const wds = rule.BYDAY ? rule.BYDAY.map(function (b) { return b.wd; }) : [weekday(startDay)];
    for (; guard++ < 20000; weekStart += 7 * rule.INTERVAL) {
      const days = wds.map(function (wd) { return weekStart + ((wd - wkst + 7) % 7); }).filter(function (d) {
        return !rule.BYMONTH || rule.BYMONTH.indexOf(fromDayNum(d).m) >= 0;
      });
      if (!accept(days)) break;
      if (weekStart > stop) break;
    }
  } else if (rule.FREQ === 'MONTHLY') {
    let y = sp.y, m = sp.m;
    for (; guard++ < 6000;) {
      if (!rule.BYMONTH || rule.BYMONTH.indexOf(m) >= 0) { if (!accept(monthDays(y, m))) break; }
      if (dayNum(y, m, 1) > stop) break;
      m += rule.INTERVAL; while (m > 12) { m -= 12; y++; }
    }
  } else if (rule.FREQ === 'YEARLY') {
    for (let y = sp.y; guard++ < 500; y += rule.INTERVAL) {
      let days = [];
      const months = rule.BYMONTH || [sp.m];
      if (!rule.BYMONTH && rule.BYYEARDAY) {
        days = rule.BYYEARDAY.map(function (n) { return n > 0 ? dayNum(y, 1, 1) + n - 1 : dayNum(y, 12, 31) + n + 1; });
      } else months.forEach(function (m) { days = days.concat(monthDays(y, m)); });
      if (!accept(days)) break;
      if (dayNum(y, 1, 1) > stop) break;
    }
  } else {
    accept([startDay]);
  }
  return { days: out, capped: out.length >= limit || (hitWindow && !rule.COUNT && !rule.UNTIL) };
}

// Turn the parsed calendar into events in the chosen time zone.
function icsToEvents(text, opts, sourceId) {
  opts = opts || {};
  const viewTz = opts.tz || 'Europe/London';
  const cals = parseICS(text);
  const events = [], issues = [];
  let seq = 0;
  const windowStart = opts.windowStart != null ? opts.windowStart : -Infinity;
  const windowEnd = opts.windowEnd != null ? opts.windowEnd : (opts.ref != null ? opts.ref + 3 * 366 : Infinity);
  const calNames = [];
  let todos = 0, unknownZones = {}, capped = 0, floating = 0;
  cals.forEach(function (cal) {
    const vtz = readVTimezones(cal);
    const calName = (prop(cal, 'X-WR-CALNAME') || {}).value;
    if (calName) calNames.push(unescapeText(calName));
    const fileTz = resolveZoneName((prop(cal, 'X-WR-TIMEZONE') || {}).value, vtz);
    const version = (prop(cal, 'VERSION') || {}).value || '2.0';
    todos += cal.children.filter(function (c) { return c.type === 'VTODO'; }).length;
    const vevents = cal.children.filter(function (c) { return c.type === 'VEVENT'; });
    const overrides = {};
    vevents.forEach(function (ve) {
      const rid = prop(ve, 'RECURRENCE-ID');
      if (rid) { const uid = (prop(ve, 'UID') || {}).value || ''; (overrides[uid] = overrides[uid] || []).push(ve); }
    });
    function zoneOf(p) {
      if (!p) return viewTz;
      const d = parseICSDate(p.value);
      if (d && d.utc) return 'UTC';
      if (p.params.TZID) {
        const z = resolveZoneName(p.params.TZID, vtz);
        if (z) return z;
        unknownZones[p.params.TZID] = true;
        return fileTz || viewTz;
      }
      if (d && d.min != null) floating++;
      return fileTz || viewTz;
    }
    // a UTC moment as wall time in the event's own zone, including zones defined in the file
    function toZoneWall(ms, zone) {
      if (zone.indexOf('vtz:') === 0) {
        const obs = vtz[zone.slice(4)];
        const first = utcToWall(ms, 'UTC');
        const off1 = vtzOffsetAtWall(obs, first.day, first.min);
        const w1 = utcToWall(ms + off1 * 60000, 'UTC');
        const off2 = vtzOffsetAtWall(obs, w1.day, w1.min);
        return utcToWall(ms + off2 * 60000, 'UTC');
      }
      return utcToWall(ms, zone);
    }
    function toUtcMs(day, min, zone) {
      if (zone.indexOf('vtz:') === 0) { const off = vtzOffsetAtWall(vtz[zone.slice(4)], day, min); return day * 86400000 + (min - off) * 60000; }
      return wallToUtc(day, min, zone);
    }
    function instanceEvent(ve, startLocal, zone, allDay, durMin, uid, instTag, overrideOf) {
      let day, start = null, endDay, end = null;
      if (allDay) { day = startLocal.day; endDay = startLocal.day + Math.max(1, Math.round(durMin / 1440)); }
      else {
        const sMs = toUtcMs(startLocal.day, startLocal.min, zone);
        const a = utcToWall(sMs, viewTz), b = utcToWall(sMs + durMin * 60000, viewTz);
        day = a.day; start = a.min; endDay = b.day; end = b.min;
      }
      const g = function (n) { const p = prop(ve, n); return p ? unescapeText(p.value) : ''; };
      const cats = g('CATEGORIES').split(',').map(clean).filter(Boolean);
      const keyP = g('X-PENCILLED-KEY');
      const cal2 = g('X-PENCILLED-CALENDAR') || opts.calendarName || calNames[0] || opts.defaultCalendarName || 'Calendar';
      const status = (g('STATUS') || 'CONFIRMED').toUpperCase();
      const ev = makeEvent({ id: sourceId + ':' + (seq++), key: keyP ? keyP : 'uid:' + uid + (instTag ? '|' + instTag : ''), calendar: cal2,
        title: g('SUMMARY') || '(no title)', day: day, start: start, allDay: allDay, location: g('LOCATION'), notes: g('DESCRIPTION').slice(0, 2000),
        category: cats[0] || '', kind: 'imported', status: status === 'CANCELLED' ? 'CANCELLED' : status === 'TENTATIVE' ? 'TENTATIVE' : 'CONFIRMED',
        uid: uid + (instTag ? '|' + instTag : ''), seq: +g('SEQUENCE') || 0, src: { sourceId: sourceId, uid: uid, text: g('SUMMARY') } });
      ev.endDay = endDay;
      if (!allDay) ev.end = end;
      if (status === 'TENTATIVE') ev.tentative = true;
      if (ev.notes && /<\/?[a-z][^>]*>/i.test(ev.notes)) ev.notes = clean(ev.notes.replace(/<[^>]+>/g, ' '));
      ev.transp = g('TRANSP');
      if (overrideOf) ev.moved = true;
      return ev;
    }
    vevents.forEach(function (ve) {
      if (prop(ve, 'RECURRENCE-ID')) return;
      const uid = (prop(ve, 'UID') || {}).value || ('no-uid-' + hashText(JSON.stringify(ve.props.map(function (p) { return p.value; }))));
      const ds = prop(ve, 'DTSTART');
      if (!ds) { issues.push({ type: 'unread', text: ((prop(ve, 'SUMMARY') || {}).value || 'An event') + ' has no start' }); return; }
      const s = parseICSDate(ds.value);
      if (!s) { issues.push({ type: 'unread', text: 'start "' + ds.value + '" could not be read' }); return; }
      const zone = zoneOf(ds);
      let allDay = s.min == null || ds.params.VALUE === 'DATE';
      const de = prop(ve, 'DTEND'), du = prop(ve, 'DURATION');
      let durMin = allDay ? 1440 : 0;
      if (de) {
        const e = parseICSDate(de.value);
        if (e) {
          if (allDay) durMin = (e.day - s.day) * 1440;
          else {
            const ez = zoneOf(de);
            const sMs = toUtcMs(s.day, s.min, zone), eMs = toUtcMs(e.day, e.min == null ? 0 : e.min, ez);
            durMin = Math.max(0, Math.round((eMs - sMs) / 60000));
          }
        }
      } else if (du) { const d = parseICSDuration(du.value); if (d != null) durMin = d; }
      // Outlook marks some all-day events as midnight to midnight
      const msAll = (prop(ve, 'X-MICROSOFT-CDO-ALLDAYEVENT') || {}).value;
      if (!allDay && /true/i.test(msAll || '') && s.min === 0 && durMin % 1440 === 0) allDay = true;
      const startMin = s.min || 0;
      const rr = prop(ve, 'RRULE');
      let days = [s.day];
      if (rr) {
        const rule = version === '1.0' || /^[DWMY]/.test(rr.value) && !/FREQ=/i.test(rr.value) ? parseVCSRule(rr.value) : parseRRule(rr.value);
        if (rule) {
          if (rule.UNTIL && rule.UNTIL.utc && rule.UNTIL.min != null && !allDay) {
            const loc = toZoneWall(rule.UNTIL.day * 86400000 + rule.UNTIL.min * 60000, zone);
            rule.UNTIL = { day: loc.day - (loc.min < startMin ? 1 : 0) };
          }
          const ex = expandRule(rule, s.day, windowEnd, 2000, opts.ref != null ? opts.ref - 731 : null);
          days = ex.days;
          if (ex.capped) capped++;
        }
      }
      propsAll(ve, 'RDATE').forEach(function (p) { p.value.split(',').forEach(function (v) { const d = parseICSDate(v); if (d) days.push(d.day); }); });
      const exSet = {};
      propsAll(ve, 'EXDATE').forEach(function (p) {
        p.value.split(',').forEach(function (v) {
          const d = parseICSDate(v);
          if (!d) return;
          if (d.utc && d.min != null && !allDay) { const w = toZoneWall(d.day * 86400000 + d.min * 60000, zone); exSet[w.day] = true; }
          else exSet[d.day] = true;
        });
      });
      const ovs = {};
      (overrides[uid] || []).forEach(function (o) {
        const rp = prop(o, 'RECURRENCE-ID');
        const rd = parseICSDate(rp.value);
        if (!rd) return;
        let d = rd.day;
        if (rd.utc && rd.min != null && !allDay) d = toZoneWall(rd.day * 86400000 + rd.min * 60000, zone).day;
        ovs[d] = o;
      });
      const seen = {};
      days.sort(function (a, b) { return a - b; }).forEach(function (d) {
        if (seen[d] || exSet[d]) return;
        seen[d] = true;
        if (d < windowStart || d > windowEnd) return;
        const instTag = rr || days.length > 1 ? isoDate(d) : '';
        const o = ovs[d];
        if (o) {
          if (/CANCELLED/i.test((prop(o, 'STATUS') || {}).value || '')) return;
          const os = parseICSDate((prop(o, 'DTSTART') || {}).value || '');
          if (!os) return;
          const oz = zoneOf(prop(o, 'DTSTART'));
          const oAll = os.min == null;
          let oDur = durMin;
          const oe = prop(o, 'DTEND');
          if (oe) { const e = parseICSDate(oe.value); if (e) oDur = oAll ? (e.day - os.day) * 1440 : Math.round((toUtcMs(e.day, e.min || 0, zoneOf(oe)) - toUtcMs(os.day, os.min, oz)) / 60000); }
          events.push(instanceEvent(o, { day: os.day, min: os.min || 0 }, oz, oAll, oDur, uid, instTag, true));
          return;
        }
        events.push(instanceEvent(ve, { day: d, min: startMin }, zone, allDay, durMin, uid, instTag, false));
      });
    });
  });
  Object.keys(unknownZones).forEach(function (z) { issues.push({ type: 'unknown-zone', text: z }); });
  if (capped) issues.push({ type: 'capped', count: capped });
  if (todos) issues.push({ type: 'todos', count: todos });
  return { events: events, issues: issues, calendarNames: calNames, floating: floating };
}

M.ics = { parseICS, icsToEvents, parseRRule, parseVCSRule, expandRule, parseICSDate, parseICSDuration, wallToUtc, utcToWall, offsetAt, wallStatus, resolveZoneName, zoneOK, unescapeText };
