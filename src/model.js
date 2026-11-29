/* MODEL START */
/*
 * Fair hearing: the model.
 * Everything here is pure: text in, plain objects out. No DOM, no network.
 * The Python companion (fair_hearing/model.py) mirrors this file
 * step by step, and tests/test_agreement.py proves the two agree.
 */
(function (root, factory) {
  var FH = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = FH;
  else root.FH = FH;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var VERSION = 1;

  // ------------------------------------------------------------------
  // Text helpers
  // ------------------------------------------------------------------
  function clean(s) {
    return String(s == null ? '' : s).replace(/[\u00a0\u2007\u202f]/g, ' ').replace(/\s+/g, ' ').trim();
  }
  function fold(s) {
    return clean(s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }
  function key(s) {
    // letters and digits in any script, so team names in Chinese, Czech or Arabic all count
    return fold(s).replace(/&/g, ' and ').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  }
  // Team names: "Team Kestrel", "kestrel" and "The Kestrel team" all match.
  function teamKey(s) {
    var k = key(s);
    k = k.replace(/^the /, '').replace(/^team (no |number )?/, '').replace(/ team$/, '');
    return k || key(s);
  }
  var TITLES = /^(dr|prof|professor|mr|mrs|ms|miss|mx|sir|dame|lord|lady|judge)\s+/;
  function personKey(s) {
    var k = key(s);
    while (TITLES.test(k)) k = k.replace(TITLES, '');
    return k;
  }
  function slugify(s, prefix, taken) {
    var base = prefix + (key(s).replace(/ /g, '-').slice(0, 40).replace(/-+$/, '') || 'x');
    var id = base;
    var n = 2;
    while (taken[id]) { id = base + '-' + n; n += 1; }
    taken[id] = true;
    return id;
  }
  function levenshtein(a, b, cap) {
    if (a === b) return 0;
    if (Math.abs(a.length - b.length) > cap) return cap + 1;
    var prev = [];
    var i, j;
    for (j = 0; j <= b.length; j++) prev.push(j);
    for (i = 1; i <= a.length; i++) {
      var cur = [i];
      var rowMin = i;
      for (j = 1; j <= b.length; j++) {
        var cost = a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1;
        var v = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
        cur.push(v);
        if (v < rowMin) rowMin = v;
      }
      if (rowMin > cap) return cap + 1;
      prev = cur;
    }
    return prev[b.length];
  }
  // "free 12:00 to 15:00", "free from 14:30", "free until 15:00", "free all day"
  function freeText(from, until) {
    if (from <= 0 && until >= 1440) return 'free all day';
    if (until >= 1440) return 'free from ' + fmtClock(from);
    if (from <= 0) return 'free until ' + fmtClock(until);
    return 'free ' + fmtClock(from) + ' to ' + fmtClock(until);
  }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
  function listText(items) {
    if (items.length <= 1) return items.join('');
    return items.slice(0, -1).join(', ') + ' and ' + items[items.length - 1];
  }
  function round1(x) { return Math.round(x * 10) / 10; }
  function fmt1(x) { return (Math.round(x * 10) / 10).toFixed(1); }
  // "+2.7", "\u22129.7", and "0.0" (never "\u22120.0")
  function signed1(x) { var t = fmt1(Math.abs(x)); return t === '0.0' ? '0.0' : (x >= 0 ? '+' : '\u2212') + t; }

  // ------------------------------------------------------------------
  // Delimited text (CSV, TSV, semicolons, pasted spreadsheet cells)
  // ------------------------------------------------------------------
  function countOutsideQuotes(line, d) {
    var n = 0, q = false;
    for (var i = 0; i < line.length; i++) {
      var c = line.charAt(i);
      if (c === '"') q = !q;
      else if (c === d && !q) n++;
    }
    return n;
  }
  function sniffDelimiter(text) {
    var lines = text.split(/\r\n|\n|\r/).filter(function (l) { return l.trim() !== ''; }).slice(0, 15);
    var cands = [',', '\t', ';', '|'];
    var best = ',', bestScore = 0;
    cands.forEach(function (d) {
      var counts = lines.map(function (l) { return countOutsideQuotes(l, d); });
      var tally = {};
      var mode = 0, modeN = 0;
      counts.forEach(function (c) {
        if (c <= 0) return;
        tally[c] = (tally[c] || 0) + 1;
        if (tally[c] > modeN || (tally[c] === modeN && c > mode)) { mode = c; modeN = tally[c]; }
      });
      if (!mode) return;
      var score = modeN * 1000 + mode;
      if (score > bestScore) { bestScore = score; best = d; }
    });
    return best;
  }
  function parseDelimited(text, delim) {
    text = String(text == null ? '' : text);
    var bom = false;
    if (text.charCodeAt(0) === 0xFEFF) { text = text.slice(1); bom = true; }
    if (!delim) delim = sniffDelimiter(text);
    var rows = [], lines = [];
    var row = [], field = '', q = false, line = 1, rowLine = 1, fieldQuoted = false;
    for (var i = 0; i < text.length; i++) {
      var c = text.charAt(i);
      if (q) {
        if (c === '"') {
          if (text.charAt(i + 1) === '"') { field += '"'; i++; }
          else q = false;
        } else {
          if (c === '\n') line++;
          field += c;
        }
        continue;
      }
      if (c === '"' && (field === '' || /^\s*$/.test(field)) && !fieldQuoted) { q = true; fieldQuoted = true; field = ''; continue; }
      if (c === delim) { row.push(field); field = ''; fieldQuoted = false; continue; }
      if (c === '\r' || c === '\n') {
        if (c === '\r' && text.charAt(i + 1) === '\n') i++;
        row.push(field); rows.push(row); lines.push(rowLine);
        row = []; field = ''; fieldQuoted = false; line++; rowLine = line;
        continue;
      }
      field += c;
    }
    if (field !== '' || row.length) { row.push(field); rows.push(row); lines.push(rowLine); }
    return { rows: rows, lines: lines, delimiter: delim, bom: bom };
  }
  function isBlankRow(r) { return r.every(function (c) { return clean(c) === ''; }); }

  // Find which header names a file uses for each field we care about.
  // strict.exact: fields matched only by an exact heading; strict.start: fields whose
  // one-word names must start the heading ("Name (as on the programme)" but not "Team name").
  function matchHeaders(headers, fields, strict) {
    var map = {};
    var used = {};
    var exact = (strict && strict.exact) || [], start = (strict && strict.start) || [];
    var keys = headers.map(function (h) { return key(h); });
    // pass 1: exact matches; pass 2: the header contains a synonym (longest synonym wins)
    [1, 2].forEach(function (pass) {
      Object.keys(fields).forEach(function (f) {
        if (map[f] != null) return;
        if (pass === 2 && exact.indexOf(f) >= 0) return;
        var bestIdx = -1, bestLen = 0;
        keys.forEach(function (hk, idx) {
          if (used[idx] || !hk) return;
          fields[f].forEach(function (syn) {
            if (pass === 1 && hk === syn && syn.length > bestLen) { bestIdx = idx; bestLen = syn.length; }
            if (pass === 2 && syn.length >= 4 && syn.length > bestLen) {
              var at = (' ' + hk + ' ').indexOf(' ' + syn + ' ');
              if (at >= 0 && (at === 0 || syn.indexOf(' ') >= 0 || start.indexOf(f) < 0)) { bestIdx = idx; bestLen = syn.length; }
            }
          });
        });
        if (bestIdx >= 0) { map[f] = bestIdx; used[bestIdx] = true; }
      });
    });
    return map;
  }

  // A person can say which heading holds which field: {team: 'Squad', institution: '(none)'}.
  function applyColumns(map, headers, columns) {
    var out = {};
    Object.keys(map).forEach(function (f) { out[f] = map[f]; });
    var notes = [];
    Object.keys(columns || {}).forEach(function (f) {
      var want = columns[f];
      if (want == null || want === '') return;
      if (want === '(none)') { delete out[f]; return; }
      var idx = -1;
      headers.forEach(function (h, i) { if (idx < 0 && key(h) === key(want)) idx = i; });
      if (idx < 0) { notes.push('The column "' + want + '" chosen for ' + f + ' is not in this file.'); return; }
      Object.keys(out).forEach(function (g) { if (out[g] === idx) delete out[g]; });
      out[f] = idx;
    });
    return { map: out, notes: notes };
  }

  // ------------------------------------------------------------------
  // Times and dates
  // ------------------------------------------------------------------
  function parseClock(s) {
    var t = fold(s).replace(/\s+/g, '').replace(/\./g, ':');
    if (!t) return null;
    if (t === 'noon' || t === 'midday' || t === '12noon') return 720;
    var m = /^(\d{1,2})(?::(\d{2}))?(?::\d{2})?(am|pm|a:m:|p:m:)?$/.exec(t);
    var h, min;
    if (m) {
      h = +m[1]; min = m[2] ? +m[2] : 0;
      var ap = m[3] ? m[3].charAt(0) : '';
      if (ap === 'p' && h < 12) h += 12;
      if (ap === 'a' && h === 12) h = 0;
      if (!ap && !m[2] && h >= 1 && h <= 7) h += 12;
      if (!ap && m[2] && h >= 1 && h <= 6) h += 12;
    } else {
      m = /^(\d{2})(\d{2})$/.exec(t);
      if (!m) return null;
      h = +m[1]; min = +m[2];
    }
    if (h > 23 || min > 59) return null;
    return h * 60 + min;
  }
  function fmtClock(mins) {
    if (mins == null || isNaN(mins)) return '';
    var h = Math.floor(mins / 60), m = mins % 60;
    return (h < 10 ? '0' : '') + h + ':' + (m < 10 ? '0' : '') + m;
  }
  var ALL_DAY = { from: 0, until: 1440 };
  // "not before 11:00", "until 3pm", "10:00-13:00", "morning only", "must leave by 15:30"
  function parseWindow(text) {
    var t = fold(text).replace(/[\u2013\u2012\u2212]/g, '-');
    if (!t || /^(n ?\/ ?a|na|none|no|nope|all day|any ?time|anytime|flexible|fine|ok|any|available all day|free all day|-)\.?$/.test(t)) {
      return { from: 0, until: 1440, ok: true, note: '' };
    }
    var T = '(\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?|noon|midday)';
    var m = new RegExp('(?:^|\\b)' + T + '\\s*(?:-|to|until|till)\\s*' + T + '(?:\\b|$)').exec(t);
    if (m) {
      var a = parseClock(m[1]), b = parseClock(m[2]);
      if (a != null && b != null) {
        if (b <= a && b + 720 > a && !/am|pm/.test(m[2])) b += 720;
        if (b > a) return { from: a, until: b, ok: true, note: '' };
      }
    }
    var from = 0, until = 1440, found = false;
    // "not (available) after 3pm" means until then; "not (available) before/until 11" means from then
    t = t.replace(/\bnot (?:available |free )?after\b/g, 'until').replace(/\bnot (?:available |free )?(?:before|until|till)\b/g, 'from');
    var fm = new RegExp('(?:available after|not before|not until|from|after|arriv\\w*(?: at| by)?|available from|starting|start at|only after|earliest)\\s*' + T).exec(t);
    var rest = t;
    if (fm && parseClock(fm[1]) != null) { from = parseClock(fm[1]); found = true; rest = t.slice(0, fm.index) + ' ' + t.slice(fm.index + fm[0].length); }
    var um = new RegExp('(?:until|till|til|by|before|leav\\w*(?: at| by)?|must leave by|available until|not after|finish by|latest|gone by|away by|need to go at)\\s*' + T).exec(rest);
    if (um && parseClock(um[1]) != null) {
      var before = rest.slice(Math.max(0, um.index - 30), um.index);
      // "a seminar until 2pm" means busy until then, so free from then
      if (/(busy|lecture|seminar|class|exam|lab|tutorial|work|shift|training|match|meeting|placement)/.test(before) && /until|till|til/.test(um[0])) {
        from = Math.max(from, parseClock(um[1])); found = true;
      } else { until = parseClock(um[1]); found = true; }
    }
    if (found && fm && until <= from) until = 1440;
    if (!found) {
      if (/morning/.test(t)) { until = 750; found = true; }
      else if (/afternoon/.test(t)) { from = 750; found = true; }
      else if (/evening/.test(t)) { from = 1020; found = true; }
    }
    if (found && until > from) return { from: from, until: until, ok: true, note: '' };
    return { from: 0, until: 1440, ok: false, note: clean(text) };
  }
  // A sortable number for submission timestamps (UK day-first unless it can't be).
  function parseStamp(s) {
    var t = clean(s);
    if (!t) return null;
    var m = /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?/.exec(t);
    var y, mo, d, h = 0, mi = 0, se = 0;
    if (m) { y = +m[1]; mo = +m[2]; d = +m[3]; h = +(m[4] || 0); mi = +(m[5] || 0); se = +(m[6] || 0); }
    else {
      m = /^(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{2,4})(?:,?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm|AM|PM)?)?/.exec(t);
      if (!m) return null;
      var p1 = +m[1], p2 = +m[2];
      y = +m[3]; if (y < 100) y += 2000;
      if (p2 > 12 && p1 <= 12) { mo = p1; d = p2; } else { d = p1; mo = p2; }
      h = +(m[4] || 0); mi = +(m[5] || 0); se = +(m[6] || 0);
      var ap = (m[7] || '').toLowerCase();
      if (ap === 'pm' && h < 12) h += 12;
      if (ap === 'am' && h === 12) h = 0;
    }
    if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
    return ((((y * 100 + mo) * 100 + d) * 100 + h) * 100 + mi) * 100 + se;
  }
  var MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
  function parseDate(s) {
    var t = fold(s);
    var m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t);
    var y, mo, d;
    if (m) { y = +m[1]; mo = +m[2]; d = +m[3]; }
    else if ((m = /^(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{2,4})$/.exec(t))) { d = +m[1]; mo = +m[2]; y = +m[3]; if (y < 100) y += 2000; }
    else if ((m = /(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)\s+(\d{4})/.exec(t))) {
      d = +m[1]; y = +m[3];
      mo = 0;
      for (var i = 0; i < 12; i++) if (MONTHS[i].indexOf(m[2]) === 0 && m[2].length >= 3) mo = i + 1;
    } else return null;
    if (!mo || mo > 12 || d < 1 || d > 31) return null;
    return y + '-' + (mo < 10 ? '0' : '') + mo + '-' + (d < 10 ? '0' : '') + d;
  }
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  function dayOfWeek(iso) {
    var p = iso.split('-').map(Number);
    var y = p[0], m = p[1], d = p[2];
    var t = [0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4];
    if (m < 3) y -= 1;
    return (y + Math.floor(y / 4) - Math.floor(y / 100) + Math.floor(y / 400) + t[m - 1] + d) % 7;
  }
  function longDate(iso) {
    if (!iso) return '';
    var p = iso.split('-').map(Number);
    var mn = MONTHS[p[1] - 1];
    return DAYS[dayOfWeek(iso)] + ' ' + p[2] + ' ' + mn.charAt(0).toUpperCase() + mn.slice(1) + ' ' + p[0];
  }

  // ------------------------------------------------------------------
  // Rubrics and the default format
  // ------------------------------------------------------------------
  var RUBRICS = {
    case: { label: 'Case competition', criteria: [
      { id: 'structure', name: 'Problem structuring', weight: 20, max: 10 },
      { id: 'analysis', name: 'Analysis and evidence', weight: 25, max: 10 },
      { id: 'recommendation', name: 'Recommendation', weight: 25, max: 10 },
      { id: 'delivery', name: 'Delivery and slides', weight: 15, max: 10 },
      { id: 'questions', name: 'Handling questions', weight: 15, max: 10 }] },
    pitch: { label: 'Pitch competition', criteria: [
      { id: 'problem', name: 'Problem and customer', weight: 20, max: 10 },
      { id: 'solution', name: 'Solution and product', weight: 20, max: 10 },
      { id: 'market', name: 'Market and business model', weight: 20, max: 10 },
      { id: 'plan', name: 'Traction and plan', weight: 15, max: 10 },
      { id: 'team', name: 'Team', weight: 10, max: 10 },
      { id: 'pitch', name: 'Pitch and questions', weight: 15, max: 10 }] },
    moot: { label: 'Moot', criteria: [
      { id: 'law', name: 'Knowledge of the law', weight: 30, max: 10 },
      { id: 'application', name: 'Application to the facts', weight: 25, max: 10 },
      { id: 'structure', name: 'Structure of argument', weight: 15, max: 10 },
      { id: 'bench', name: 'Response to the bench', weight: 20, max: 10 },
      { id: 'manner', name: 'Presentation and court manner', weight: 10, max: 10 }] },
    hackathon: { label: 'Hackathon', criteria: [
      { id: 'impact', name: 'Problem and impact', weight: 25, max: 10 },
      { id: 'technical', name: 'Technical execution', weight: 25, max: 10 },
      { id: 'creativity', name: 'Creativity', weight: 20, max: 10 },
      { id: 'design', name: 'Design and usability', weight: 15, max: 10 },
      { id: 'demo', name: 'Demo', weight: 15, max: 10 }] }
  };
  function defaultFormat() {
    return {
      eventName: 'Case competition',
      date: '',
      rooms: ['Room A', 'Room B', 'Room C'],
      panelSize: 3,
      teamSize: { min: 2, max: 5 },
      sameInstitutionConflict: true,
      heats: { start: 780, present: 15, questions: 10, changeover: 5, breaks: [], rotate: 'breaks', rotateEvery: 3 },
      final: { enabled: true, gap: 30, present: 15, questions: 10, changeover: 5, panelSize: 5, room: 'Main hall' },
      advance: { mode: 'overall', count: 4, perRoom: 1 },
      rubric: RUBRICS.case.criteria.map(function (c) { return { id: c.id, name: c.name, weight: c.weight, max: c.max }; }),
      method: 'adjusted',
      shrink: 2,
      excludeConflicted: true,
      tieBreak: '',
      items: [],
      seed: 1,
      showPanelToTeams: false,
      anonymiseJudges: true
    };
  }
  function normaliseFormat(f) {
    var d = defaultFormat();
    f = f || {};
    var out = {};
    Object.keys(d).forEach(function (k) { out[k] = f[k] != null ? f[k] : d[k]; });
    out.heats = {};
    Object.keys(d.heats).forEach(function (k) { out.heats[k] = f.heats && f.heats[k] != null ? f.heats[k] : d.heats[k]; });
    out.final = {};
    Object.keys(d.final).forEach(function (k) { out.final[k] = f.final && f.final[k] != null ? f.final[k] : d.final[k]; });
    out.advance = {};
    Object.keys(d.advance).forEach(function (k) { out.advance[k] = f.advance && f.advance[k] != null ? f.advance[k] : d.advance[k]; });
    out.teamSize = {};
    Object.keys(d.teamSize).forEach(function (k) { out.teamSize[k] = f.teamSize && f.teamSize[k] != null ? f.teamSize[k] : d.teamSize[k]; });
    out.rooms = (out.rooms || []).map(clean).filter(Boolean);
    if (!out.rooms.length) out.rooms = ['Room A'];
    out.panelSize = Math.max(1, Math.min(9, Math.floor(+out.panelSize || 1)));
    out.final.panelSize = Math.max(1, Math.min(15, Math.floor(+out.final.panelSize || 1)));
    out.advance.count = Math.max(1, Math.floor(+out.advance.count || 1));
    out.advance.perRoom = Math.max(0, Math.floor(+out.advance.perRoom || 0));
    var sh = +out.shrink;
    out.shrink = isNaN(sh) ? 2 : Math.max(0, sh);
    ['present', 'questions', 'changeover'].forEach(function (k) {
      out.heats[k] = Math.max(0, Math.floor(+out.heats[k] || 0));
      out.final[k] = Math.max(0, Math.floor(+out.final[k] || 0));
    });
    // A start time may be written as a clock time ("13:00", "1pm") in a format file
    var hs = typeof out.heats.start === 'string' ? parseClock(out.heats.start) : +out.heats.start;
    out.heats.start = hs == null || isNaN(hs) ? d.heats.start : Math.floor(Math.max(0, Math.min(1439, hs)));
    var gp = +out.final.gap;
    out.final.gap = isNaN(gp) ? d.final.gap : Math.floor(Math.max(0, Math.min(600, gp)));
    if (out.heats.present + out.heats.questions + out.heats.changeover <= 0) out.heats.present = 15;
    if (out.final.present + out.final.questions + out.final.changeover <= 0) out.final.present = 15;
    out.heats.breaks = (out.heats.breaks || []).map(function (b) {
      return { afterSlot: Math.max(1, Math.floor(+b.afterSlot || 1)), minutes: Math.max(0, Math.floor(+b.minutes || 0)), label: clean(b.label) || 'Break' };
    }).sort(function (a, b) { return a.afterSlot - b.afterSlot; });
    if (typeof out.rubric === 'string') out.rubric = RUBRICS[key(out.rubric)] ? RUBRICS[key(out.rubric)].criteria : [];
    if (!Array.isArray(out.rubric)) out.rubric = [];
    out.rubric = out.rubric.map(function (c, i) {
      return { id: clean(c.id) || ('c' + (i + 1)), name: clean(c.name) || ('Criterion ' + (i + 1)), weight: Math.max(0, +c.weight || 0), max: Math.max(1, +c.max || 10) };
    });
    if (!out.rubric.length) out.rubric = d.rubric;
    out.seed = Math.floor(Math.abs(+out.seed || 1)) % 4294967296;
    return out;
  }

  // ------------------------------------------------------------------
  // Teams: sign-up form exports (Google Forms, Microsoft Forms, union
  // and ticketing exports), one row per team or one row per person.
  // ------------------------------------------------------------------
  var TEAM_FIELDS = {
    timestamp: ['timestamp', 'submitted', 'submitted at', 'submission date', 'completion time', 'start time', 'date submitted', 'created', 'created at', 'response date', 'date'],
    team: ['team name', 'team', 'name of team', 'name of your team', 'group name', 'group', 'team or group name', 'your team name', 'team title', 'team name if known',
      'what is your team called', 'squad', 'squad name', 'entry name', 'startup name', 'venture name', 'business name', 'company name', 'project name', 'project title', 'team or project name', 'team project name'],
    institution: ['university', 'institution', 'uni', 'college', 'school', 'society', 'organisation', 'organization', 'affiliation', 'university or institution', 'where do you study', 'home university', 'university college', 'which university do you attend', 'institution name'],
    members: ['members', 'team members', 'member names', 'names of team members', 'names of all team members', 'participants', 'team member names', 'full names of team members', 'who is in your team',
      'people', 'names', 'members names', 'team members names', 'student names', 'names of students', 'who is in the team'],
    email: ['email', 'email address', 'e mail', 'contact email', 'team email', 'lead email', 'captain email', 'your email', 'email address of team lead', 'contact email address'],
    contact: ['team lead', 'captain', 'lead', 'contact', 'contact name', 'your name', 'lead contact', 'team captain', 'team leader', 'name of team lead', 'lead name'],
    availability: ['availability', 'available', 'constraints', 'timing constraints', 'time constraints', 'any timing constraints', 'timing', 'not available', 'unavailable', 'any constraints on timing', 'when can you present'],
    earliest: ['earliest', 'not before', 'available from', 'arrival time', 'earliest start'],
    latest: ['latest', 'must finish by', 'available until', 'leave by', 'latest finish'],
    notes: ['notes', 'comments', 'anything else', 'additional information', 'other information', 'access needs', 'anything we should know'],
    person: ['name', 'full name', 'student name', 'participant name', 'attendee name', 'participant', 'attendee', 'your name', 'your full name', 'name of attendee', 'participant full name', 'student full name'],
    first: ['first name', 'forename', 'given name', 'first'],
    last: ['last name', 'surname', 'family name', 'last'],
    year: ['year', 'year of study', 'study year', 'current year of study'],
    course: ['course', 'degree', 'programme', 'program', 'subject', 'degree programme']
  };
  var TEAM_STRICT = { exact: ['person', 'first', 'last', 'year'], start: [] };
  var JUDGE_STRICT = { exact: [], start: ['name'] };
  var SCORE_STRICT = { exact: [], start: ['judge'] };
  var ORDINALS = { first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, a: 1, b: 2, c: 3, d: 4, e: 5, f: 6 };
  // "Member 2 name", "Team member 3 - email", "Second member's full name", "Participant 4"
  function memberColumn(h) {
    var k = key(h);
    var m = /^(?:team )?(?:member|participant|student|teammate|person)s? ?(\d+|first|second|third|fourth|fifth|sixth|seventh|eighth|one|two|three|four|five|six|[a-f])(?: s)?(?: (.*))?$/.exec(k) ||
      /^(\d+|first|second|third|fourth|fifth|sixth|seventh|eighth)(?: st| nd| rd| th)? (?:team )?(?:member|participant|student|teammate)(?: s)?(?: (.*))?$/.exec(k) ||
      /^(?:name|full name|email|email address)(?: of)? (?:team )?(?:member|participant) ?(\d+)()$/.exec(k);
    if (!m) return null;
    if (m[1].length === 1 && /^[a-f]$/.test(m[1]) && /^mail/.test(m[2] || '')) return null;
    var n = /^\d+$/.test(m[1]) ? +m[1] : ORDINALS[m[1]];
    if (!n) return null;
    var rest = m[2] || '';
    if (/^(?:name|full name|email|email address)/.test(k)) rest = /^(?:email|email address)/.test(k) ? 'email' : 'name';
    var what = /e ?mail/.test(rest) ? 'email' : /(year|course|degree|subject|programme|phone|mobile|student id|number)/.test(rest) ? 'other' : 'name';
    return { n: n, what: what };
  }
  var EMAIL_RE = /[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
  function splitPeople(text) {
    var t = String(text == null ? '' : text);
    var parts = t.split(/\r?\n|;|\|/).map(clean).filter(Boolean);
    if (parts.length === 1) {
      var p = parts[0];
      if (p.indexOf(',') >= 0) parts = p.split(',').map(clean).filter(Boolean);
      else if (/ (and|&) /i.test(p)) parts = p.split(/ (?:and|&) /i).map(clean).filter(Boolean);
    }
    var out = [];
    parts.forEach(function (p) {
      var em = EMAIL_RE.exec(p);
      var email = em ? em[0].toLowerCase() : '';
      var name = clean(p.replace(EMAIL_RE, '').replace(/[<>()\[\]]/g, ' ').replace(/^[-\u2013:,\s]+|[-\u2013:,\s]+$/g, ''));
      if (!name && email) name = email.split('@')[0].replace(/[._]+/g, ' ');
      if (name) out.push({ name: name, email: email });
    });
    return out;
  }
  // Two team names that are probably the same team typed differently.
  function similarTeamKey(a, b) {
    if (a.length < 4 || b.length < 4) return false;
    if (a + 's' === b || b + 's' === a || a + 'es' === b || b + 'es' === a) return true;
    var n = Math.min(a.length, b.length);
    var cap = n >= 10 ? 2 : n >= 5 ? 1 : 0;
    return cap > 0 && levenshtein(a, b, cap) <= cap;
  }
  // The spelling most rows use (ties: the first seen).
  function commonName(recs) {
    var count = {}, best = recs[0].name;
    recs.forEach(function (x) { count[x.name] = (count[x.name] || 0) + 1; });
    recs.forEach(function (x) { if (count[x.name] > count[best]) best = x.name; });
    return best;
  }
  function headerRowIndex(rows, fields, need, strict, columns) {
    for (var i = 0; i < Math.min(rows.length, 12); i++) {
      if (isBlankRow(rows[i])) continue;
      if (columns && columns[need] && columns[need] !== '(none)' && rows[i].some(function (h) { return key(h) === key(columns[need]); })) return i;
      var map = matchHeaders(rows[i], fields, strict);
      var n = Object.keys(map).length;
      var memberCols = rows[i].filter(function (h) { return memberColumn(h); }).length;
      if (map[need] != null || (need === 'team' && memberCols >= 2 && n >= 1)) return i;
    }
    return -1;
  }

  function importTeams(text, opts) {
    opts = opts || {};
    var teamSize = opts.teamSize || { min: 2, max: 5 };
    var issues = [];
    var parsed = parseDelimited(text);
    var rows = parsed.rows;
    if (!rows.length || rows.every(isBlankRow)) {
      return { teams: [], issues: [{ level: 'error', message: 'The file is empty.' }], layout: 'none', columns: {} };
    }
    var hi = headerRowIndex(rows, TEAM_FIELDS, 'team', TEAM_STRICT, opts.columns);
    if (hi < 0) {
      var firstRow = rows.filter(function (r) { return !isBlankRow(r); })[0];
      return { teams: [], issues: [{ level: 'error', message: 'Could not find a team name column. The first row should be headings such as "Team name", "University" and "Member 1 name". Choose the team name column below, or download the template to see the layout.' }], layout: 'none', columns: {}, headers: firstRow.map(clean) };
    }
    var headers = rows[hi];
    var applied = applyColumns(matchHeaders(headers, TEAM_FIELDS, TEAM_STRICT), headers, opts.columns);
    var map = applied.map;
    applied.notes.forEach(function (n) { issues.push({ level: 'warn', message: n }); });
    if (map.team == null) {
      return { teams: [], issues: issues.concat([{ level: 'error', message: 'No column is set for the team name. Choose it below.' }]), layout: 'none', columns: map, headers: headers.map(clean) };
    }
    var takenCols = {};
    Object.keys(map).forEach(function (f) { takenCols[map[f]] = true; });
    var memberCols = {};
    headers.forEach(function (h, idx) {
      if (takenCols[idx]) return;
      var mc = memberColumn(h);
      if (mc && mc.what !== 'other') {
        memberCols[mc.n] = memberCols[mc.n] || {};
        if (memberCols[mc.n][mc.what] == null) memberCols[mc.n][mc.what] = idx;
      }
    });
    var memberNums = Object.keys(memberCols).map(Number).sort(function (a, b) { return a - b; });
    if (map.person != null || map.first != null) {
      // a file with one row per person also has a person-name column
    }
    var dataRows = [];
    for (var r = hi + 1; r < rows.length; r++) {
      if (isBlankRow(rows[r])) continue;
      dataRows.push({ cells: rows[r], line: parsed.lines[r] });
    }
    function cell(row, f) { return map[f] != null ? clean(row.cells[map[f]]) : ''; }
    // Decide the layout: one row per person if team names repeat and there is a person column.
    var hasPerson = map.person != null || map.first != null;
    var seenNames = {}, repeats = 0;
    dataRows.forEach(function (row) {
      var k = teamKey(cell(row, 'team'));
      if (!k) return;
      if (seenNames[k]) repeats++;
      seenNames[k] = true;
    });
    var layout = (hasPerson && !memberNums.length && map.members == null && repeats > 0) ? 'person-per-row' : 'team-per-row';
    var byKey = {}, order = [];
    var blankTeam = 0;
    dataRows.forEach(function (row) {
      var name = cell(row, 'team');
      var k = teamKey(name);
      if (!k) {
        blankTeam++;
        issues.push({ level: 'error', line: row.line, message: 'Row ' + row.line + ' has no team name, so it was left out.' });
        return;
      }
      var stamp = parseStamp(cell(row, 'timestamp'));
      var rec = {
        name: name, key: k, line: row.line, stamp: stamp, stampText: cell(row, 'timestamp'),
        institution: cell(row, 'institution'), email: (EMAIL_RE.exec(cell(row, 'email')) || [''])[0].toLowerCase(),
        contact: cell(row, 'contact'), availability: cell(row, 'availability'),
        earliest: cell(row, 'earliest'), latest: cell(row, 'latest'), notes: cell(row, 'notes'), members: []
      };
      if (layout === 'person-per-row') {
        var pname = map.first != null && map.last != null ? clean(cell(row, 'first') + ' ' + cell(row, 'last')) : (cell(row, 'person') || clean(cell(row, 'first') + ' ' + cell(row, 'last')));
        if (pname) rec.members.push({ name: pname, email: rec.email });
      } else {
        memberNums.forEach(function (n) {
          var c = memberCols[n];
          var nm = c.name != null ? clean(row.cells[c.name]) : '';
          var em = c.email != null ? clean(row.cells[c.email]).toLowerCase() : '';
          if (!nm && em) nm = em.split('@')[0].replace(/[._]+/g, ' ');
          if (nm) rec.members.push({ name: nm, email: EMAIL_RE.test(em) ? em : '' });
        });
        if (map.members != null) splitPeople(row.cells[map.members]).forEach(function (p) { rec.members.push(p); });
        if (!rec.members.length && rec.contact) rec.members.push({ name: rec.contact, email: rec.email });
        if (!rec.members.length && map.person != null && cell(row, 'person')) rec.members.push({ name: cell(row, 'person'), email: rec.email });
      }
      if (!byKey[k]) { byKey[k] = []; order.push(k); }
      byKey[k].push(rec);
    });
    if (layout === 'person-per-row') {
      // A lone row whose team name is a near-miss for a bigger team ("Hawk" for "Hawks") joins it.
      order.slice().forEach(function (k) {
        if (!byKey[k] || byKey[k].length >= teamSize.min) return;
        var best = null, bestN = 0;
        order.forEach(function (k2) {
          if (k2 === k || !byKey[k2] || byKey[k2].length <= byKey[k].length) return;
          if (similarTeamKey(k, k2) && byKey[k2].length > bestN) { best = k2; bestN = byKey[k2].length; }
        });
        if (!best) return;
        issues.push({ level: 'info', line: byKey[k][0].line, message: 'Read "' + byKey[k][0].name + '" (row' + (byKey[k].length > 1 ? 's ' : ' ') + byKey[k].map(function (x) { return x.line; }).join(', ') + ') as ' + commonName(byKey[best]) + ': it looks like the same team spelt differently.' });
        byKey[best] = byKey[best].concat(byKey[k]).sort(function (a, b) { return a.line - b.line; });
        delete byKey[k];
      });
      order = order.filter(function (k) { return !!byKey[k]; });
    }
    var teams = [];
    var taken = {};
    order.forEach(function (k) {
      var recs = byKey[k];
      var team;
      if (layout === 'person-per-row') {
        var canonical = commonName(recs);
        var spellings = [];
        recs.forEach(function (x) { if (x.name !== canonical && spellings.indexOf(x.name) < 0 && teamKey(x.name) === k) spellings.push(x.name); });
        if (spellings.length) issues.push({ level: 'info', message: 'Rows for ' + canonical + ' also spell it ' + listText(spellings.map(function (x) { return '"' + x + '"'; })) + '; all read as ' + canonical + '.' });
        team = recs[0];
        team.name = canonical;
        var members = [];
        var seen = {};
        recs.forEach(function (rr) {
          rr.members.forEach(function (m) {
            var mk = personKey(m.name);
            if (seen[mk]) return;
            seen[mk] = true;
            members.push(m);
          });
          ['institution', 'email', 'contact', 'availability', 'earliest', 'latest', 'notes'].forEach(function (f) { if (!team[f] && rr[f]) team[f] = rr[f]; });
        });
        team.members = members;
      } else {
        team = recs[0];
        if (recs.length > 1) {
          var latest = recs[0], allStamped = recs.every(function (x) { return x.stamp != null; });
          recs.forEach(function (x) {
            if (allStamped ? x.stamp >= latest.stamp : true) latest = x;
          });
          team = latest;
          issues.push({ level: 'info', line: latest.line, message: 'Team ' + latest.name + ' signed up ' + plural(recs.length, 'time') + ' (rows ' + recs.map(function (x) { return x.line; }).join(', ') + '); kept the ' + (allStamped ? 'latest submission' : 'last row') + ' (row ' + latest.line + ').' });
        }
      }
      var win = parseWindow(team.availability);
      var from = win.from, until = win.until;
      if (team.earliest) { var e = parseClock(team.earliest); if (e != null) from = Math.max(from, e); else win.ok = false; }
      if (team.latest) { var l = parseClock(team.latest); if (l != null) until = Math.min(until, l); else win.ok = false; }
      if (!win.ok) issues.push({ level: 'warn', line: team.line, message: 'Could not read the timing note for ' + team.name + ' ("' + clean(team.availability || team.earliest || team.latest) + '"), so it is treated as free all day. Set it by hand if it matters.' });
      var id = slugify(team.name, 't-', taken);
      var contactEmail = team.email || (team.members.filter(function (m) { return m.email; })[0] || {}).email || '';
      teams.push({
        id: id, name: team.name, institution: team.institution, members: team.members,
        email: contactEmail, contact: team.contact || (team.members[0] ? team.members[0].name : ''),
        earliest: from, latest: until, availabilityText: clean(team.availability || [team.earliest, team.latest].filter(Boolean).join(' to ')),
        notes: team.notes, line: team.line
      });
    });
    // Checks across teams
    var who = {};
    teams.forEach(function (t) {
      t.members.forEach(function (m) {
        var mk = m.email || personKey(m.name);
        if (!mk) return;
        who[mk] = who[mk] || [];
        if (who[mk].indexOf(t) < 0) who[mk].push(t);
      });
      if (t.members.length < teamSize.min || t.members.length > teamSize.max) {
        issues.push({ level: 'warn', line: t.line, message: t.name + ' has ' + plural(t.members.length, 'member') + '; the rules allow ' + teamSize.min + ' to ' + teamSize.max + '.' });
      }
      if (!t.email) issues.push({ level: 'warn', line: t.line, message: t.name + ' has no email address, so you will need another way to send its itinerary.' });
      if (!t.institution) issues.push({ level: 'info', line: t.line, message: t.name + ' did not say which university or institution it is from, so same-institution conflicts cannot be checked for it.' });
    });
    Object.keys(who).forEach(function (mk) {
      if (who[mk].length > 1) {
        var nm = who[mk][0].members.filter(function (m) { return (m.email || personKey(m.name)) === mk; })[0].name;
        issues.push({ level: 'warn', message: nm + ' is listed in ' + listText(who[mk].map(function (t) { return t.name; })) + '. Check which team they are really in.' });
      }
    });
    if (blankTeam === 0 && !teams.length) issues.push({ level: 'error', message: 'No teams found under the headings.' });
    return { teams: teams, issues: issues, layout: layout, columns: map, headers: headers.map(clean), memberColumns: memberNums.length, delimiter: parsed.delimiter, rowsRead: dataRows.length };
  }

  // ------------------------------------------------------------------
  // Judges
  // ------------------------------------------------------------------
  var JUDGE_FIELDS = {
    name: ['name', 'judge', 'judge name', 'full name', 'judges', 'panellist', 'panelist', 'assessor', 'your name'],
    organisation: ['organisation', 'organization', 'firm', 'company', 'employer', 'affiliation', 'institution', 'university', 'from', 'works at', 'organisation or firm'],
    email: ['email', 'email address', 'e mail', 'contact email'],
    role: ['role', 'chair', 'can chair', 'experience', 'experienced', 'lead judge', 'seniority', 'happy to chair', 'panel chair'],
    availability: ['availability', 'available', 'time constraints', 'timing', 'when available', 'times available'],
    from: ['available from', 'arrives', 'arrival', 'arrival time', 'from time', 'not before', 'earliest'],
    until: ['available until', 'leaves', 'departure', 'leave by', 'until', 'latest', 'must leave by'],
    conflicts: ['conflicts', 'conflict', 'conflicts of interest', 'declared interests', 'interests', 'cannot judge', 'connections', 'do not assign', 'avoid', 'connections to teams', 'declare any connections'],
    maxSessions: ['max sessions', 'maximum sessions', 'sessions', 'max panels'],
    notes: ['notes', 'comments']
  };
  function yesish(v) { return /^(y|yes|true|1|x|chair|lead|senior|experienced|ok|happy)/.test(key(v)); }
  function importJudges(text, opts) {
    opts = opts || {};
    var issues = [];
    var parsed = parseDelimited(text);
    var rows = parsed.rows;
    if (!rows.length || rows.every(isBlankRow)) return { judges: [], issues: [{ level: 'error', message: 'The judges list is empty.' }] };
    var hi = headerRowIndex(rows, JUDGE_FIELDS, 'name', JUDGE_STRICT, opts.columns);
    var map;
    var startRow;
    if (hi < 0) {
      // A plain pasted list: "Name, Organisation" or one name per line.
      map = { name: 0, organisation: 1 };
      startRow = 0;
      issues.push({ level: 'info', message: 'No headings found, so the first column is read as names and the second (if any) as organisations.' });
    } else {
      var applied = applyColumns(matchHeaders(rows[hi], JUDGE_FIELDS, JUDGE_STRICT), rows[hi], opts.columns);
      map = applied.map;
      applied.notes.forEach(function (n) { issues.push({ level: 'warn', message: n }); });
      startRow = hi + 1;
    }
    function cell(row, f) { return map[f] != null ? clean(row[map[f]]) : ''; }
    var judges = [], taken = {}, seen = {};
    for (var r = startRow; r < rows.length; r++) {
      var row = rows[r];
      if (isBlankRow(row)) continue;
      var line = parsed.lines[r];
      var name = cell(row, 'name');
      if (!name) { issues.push({ level: 'error', line: line, message: 'Row ' + line + ' has no judge name, so it was left out.' }); continue; }
      var pk = personKey(name);
      if (seen[pk]) { issues.push({ level: 'info', line: line, message: name + ' is listed twice; kept the first entry (row ' + seen[pk] + ').' }); continue; }
      seen[pk] = line;
      var roleText = cell(row, 'role');
      var chair = map.role != null && roleText !== '' && (yesish(roleText) || /chair|lead|senior|experienced|partner|director|head/.test(key(roleText))) && !/^(no|n|false|0)$/.test(key(roleText)) && !/\b(not|first time|new|never)\b/.test(key(roleText));
      var win = parseWindow(cell(row, 'availability'));
      var from = win.from, until = win.until, ok = win.ok;
      if (cell(row, 'from')) { var a = parseClock(cell(row, 'from')); if (a != null) from = Math.max(from, a); else ok = false; }
      if (cell(row, 'until')) { var b = parseClock(cell(row, 'until')); if (b != null) until = Math.min(until, b); else ok = false; }
      if (!ok) issues.push({ level: 'warn', line: line, message: 'Could not read when ' + name + ' is available ("' + clean([cell(row, 'availability'), cell(row, 'from'), cell(row, 'until')].filter(Boolean).join(' ')) + '"), so they are treated as free all day.' });
      var maxS = parseInt(cell(row, 'maxSessions'), 10);
      judges.push({
        id: slugify(personKey(name) || name, 'j-', taken), name: name, organisation: cell(row, 'organisation'),
        email: (EMAIL_RE.exec(cell(row, 'email')) || [''])[0].toLowerCase(), chair: !!chair,
        from: from, until: until, availabilityText: clean([cell(row, 'availability'), cell(row, 'from') && ('from ' + cell(row, 'from')), cell(row, 'until') && ('until ' + cell(row, 'until'))].filter(Boolean).join(', ')),
        conflictsText: cell(row, 'conflicts'), maxSessions: maxS > 0 ? maxS : 99, notes: cell(row, 'notes'), line: line
      });
    }
    if (!judges.length) issues.push({ level: 'error', message: 'No judges found.' });
    var judgeHeaders = hi >= 0 ? rows[hi].map(clean) : [];
    if (judges.length && !judges.some(function (j) { return j.chair; })) issues.push({ level: 'info', message: 'Nobody is marked as able to chair a panel, so panels are built without a named chair. Add a "Role" column with "chair" to mark them.' });
    return { judges: judges, issues: issues, columns: map, headers: judgeHeaders };
  }

  // ------------------------------------------------------------------
  // Conflicts of interest
  // ------------------------------------------------------------------
  var WEBMAIL = ['gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'hotmail.co.uk', 'live.com', 'live.co.uk', 'yahoo.com', 'yahoo.co.uk', 'icloud.com', 'me.com', 'mac.com', 'proton.me', 'protonmail.com', 'aol.com', 'msn.com', 'btinternet.com', 'sky.com', 'mail.com', 'gmx.com', 'gmx.co.uk', 'qq.com', '163.com', 'example.com', 'example.org'];
  var TWO_LEVEL = ['ac.uk', 'co.uk', 'org.uk', 'gov.uk', 'nhs.uk', 'edu.au', 'com.au', 'ac.nz', 'co.nz', 'com.sg', 'edu.sg', 'edu.hk', 'com.hk', 'ac.jp', 'co.jp', 'edu.cn', 'com.cn'];
  function emailDomain(e) {
    var m = /@([a-z0-9.-]+)$/i.exec(clean(e).toLowerCase());
    if (!m) return '';
    var parts = m[1].split('.');
    var last2 = parts.slice(-2).join('.');
    var dom = TWO_LEVEL.indexOf(last2) >= 0 ? parts.slice(-3).join('.') : last2;
    return WEBMAIL.indexOf(dom) >= 0 || WEBMAIL.indexOf(m[1]) >= 0 ? '' : dom;
  }
  function sameOrg(a, b) {
    var x = key(a), y = key(b);
    if (!x || !y) return false;
    if (x === y) return true;
    var short = x.length <= y.length ? x : y, long = x.length <= y.length ? y : x;
    return short.length >= 6 && (' ' + long + ' ').indexOf(' ' + short + ' ') >= 0;
  }
  function findConflicts(teams, judges, opts) {
    opts = opts || {};
    var manual = opts.manual || { add: [], dismiss: [] };
    var out = {}, order = [], issues = [];
    function add(j, t, reason, source) {
      var k = j.id + '|' + t.id;
      if (!out[k]) { out[k] = { judgeId: j.id, teamId: t.id, reasons: [], sources: [], dismissed: false }; order.push(k); }
      if (out[k].reasons.indexOf(reason) < 0) { out[k].reasons.push(reason); out[k].sources.push(source); }
    }
    judges.forEach(function (j) {
      var jd = emailDomain(j.email);
      var jp = personKey(j.name);
      // declared connections
      var tokens = String(j.conflictsText || '').split(/[;,\n\/|]| and /).map(clean).filter(function (x) { return x && !/^(none|n\/a|na|no|nil|nothing|-)$/i.test(x); });
      tokens.forEach(function (tok) {
        var tk = teamKey(tok), kk = key(tok), pk = personKey(tok);
        var hit = false;
        teams.forEach(function (t) {
          var tn = teamKey(t.name);
          if (tn && (tk === tn || (tn.length >= 4 && (' ' + kk + ' ').indexOf(' ' + tn + ' ') >= 0))) { add(j, t, 'Declared a connection with ' + t.name + ' ("' + tok + '")', 'declared'); hit = true; }
          else if (t.institution && sameOrg(tok, t.institution)) { add(j, t, 'Declared a connection with ' + t.institution + ' ("' + tok + '")', 'declared'); hit = true; }
          else if (t.members.some(function (m) { var mk = personKey(m.name); return mk && (mk === pk || (mk.length >= 6 && (' ' + kk + ' ').indexOf(' ' + mk + ' ') >= 0)); })) { add(j, t, 'Declared a connection with a member of ' + t.name + ' ("' + tok + '")', 'declared'); hit = true; }
        });
        if (!hit) issues.push({ level: 'info', message: j.name + ' declared "' + tok + '", which does not match any team, institution or team member.' });
      });
      teams.forEach(function (t) {
        if (opts.sameInstitution !== false && j.organisation && t.institution && sameOrg(j.organisation, t.institution)) add(j, t, 'Works or studies at ' + t.institution, 'institution');
        if (jd) {
          var td = t.members.map(function (m) { return emailDomain(m.email); }).concat([emailDomain(t.email)]);
          if (td.indexOf(jd) >= 0 && opts.sameInstitution !== false) add(j, t, 'Shares the email domain ' + jd + ' with a member', 'email');
        }
        if (t.members.some(function (m) { return (jp && personKey(m.name) === jp) || (j.email && m.email && m.email === j.email); })) add(j, t, 'Is listed as a member of the team', 'person');
      });
    });
    (manual.add || []).forEach(function (a) {
      var j = judges.filter(function (x) { return x.id === a.judgeId; })[0];
      var t = teams.filter(function (x) { return x.id === a.teamId; })[0];
      if (j && t) add(j, t, clean(a.reason) || 'Added by hand', 'manual');
    });
    var dismiss = {};
    (manual.dismiss || []).forEach(function (k) { dismiss[k] = true; });
    var list = order.map(function (k) { var c = out[k]; c.dismissed = !!dismiss[k] && c.sources.indexOf('manual') < 0; return c; });
    return { conflicts: list, issues: issues };
  }
  function conflictMatrix(teams, judges, conflicts) {
    var ti = {}, ji = {};
    teams.forEach(function (t, i) { ti[t.id] = i; });
    judges.forEach(function (j, i) { ji[j.id] = i; });
    var m = judges.map(function () { return teams.map(function () { return 0; }); });
    conflicts.forEach(function (c) {
      if (c.dismissed) return;
      if (ji[c.judgeId] != null && ti[c.teamId] != null) m[ji[c.judgeId]][ti[c.teamId]] = 1;
    });
    return m;
  }

  // ------------------------------------------------------------------
  // Seeded random numbers (mulberry32): identical in JavaScript and Python
  // ------------------------------------------------------------------
  function makeRng(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return (t ^ (t >>> 14)) >>> 0;
    };
  }
  function randInt(rng, n) { return Math.floor(rng() * n / 4294967296); }
  function shuffle(rng, arr) {
    var a = arr.slice();
    for (var i = a.length - 1; i > 0; i--) {
      var j = randInt(rng, i + 1);
      var tmp = a[i]; a[i] = a[j]; a[j] = tmp;
    }
    return a;
  }

  // ------------------------------------------------------------------
  // Timing of the heats and the final
  // ------------------------------------------------------------------
  function heatTiming(format, nSlots) {
    var h = format.heats;
    var len = h.present + h.questions + h.changeover;
    var slots = [], breaks = [];
    var t = h.start;
    for (var k = 0; k < nSlots; k++) {
      slots.push({ index: k, start: t, presentEnd: t + h.present, end: t + h.present + h.questions, next: t + len });
      t += len;
      h.breaks.forEach(function (b) {
        if (b.afterSlot === k + 1 && k + 1 < nSlots && b.minutes > 0) {
          breaks.push({ label: b.label, start: t, end: t + b.minutes, afterSlot: b.afterSlot });
          t += b.minutes;
        }
      });
    }
    var cuts = [];
    if (h.rotate === 'breaks') breaks.forEach(function (b) { cuts.push(b.afterSlot); });
    else if (h.rotate === 'every') {
      var every = Math.max(1, Math.floor(+h.rotateEvery || 1));
      for (var c = every; c < nSlots; c += every) cuts.push(c);
    }
    var sessions = [];
    var startK = 0;
    cuts.concat([nSlots]).forEach(function (cut) {
      if (cut <= startK || cut > nSlots) return;
      var ks = [];
      for (var k2 = startK; k2 < cut; k2++) ks.push(k2);
      sessions.push({ index: sessions.length, slots: ks, start: slots[ks[0]].start, end: slots[ks[ks.length - 1]].next });
      startK = cut;
    });
    if (!sessions.length && nSlots) sessions.push({ index: 0, slots: slots.map(function (s) { return s.index; }), start: slots[0].start, end: slots[nSlots - 1].next });
    return { slots: slots, breaks: breaks, sessions: sessions, end: nSlots ? slots[nSlots - 1].next : h.start };
  }
  function finalTiming(format, nFinalists, heatsEnd) {
    var f = format.final;
    var len = f.present + f.questions + f.changeover;
    var start = heatsEnd + f.gap;
    var slots = [];
    for (var k = 0; k < nFinalists; k++) {
      var s = start + k * len;
      slots.push({ index: k, start: s, presentEnd: s + f.present, end: s + f.present + f.questions, next: s + len });
    }
    return { slots: slots, start: start, end: start + nFinalists * len };
  }

  // ------------------------------------------------------------------
  // The draw: teams into rooms and slots, judges onto panels
  // ------------------------------------------------------------------
  var W = { hard: 1000000, seat: 100000, link: 20000, chair: 5000, bal: 3000, org: 400, gap: 200, inst: 60, load: 30 };

  // A draw repaired on the day keeps its own rooms and slots, even if fewer teams are left.
  function drawShape(draw, teams, format) {
    if (!draw || !draw.shapeLocked || !draw.cells || !draw.cells.length || !draw.cells[0].length) return null;
    var nRooms = draw.cells.length, nSlots = draw.cells[0].length;
    if (nRooms > format.rooms.length || nRooms * nSlots < teams.length) return null;
    return { nRooms: nRooms, nSlots: nSlots };
  }
  function drawContext(teams, judges, conflicts, format, shape) {
    var nRooms = shape ? shape.nRooms : Math.max(1, Math.min(format.rooms.length, teams.length || 1));
    var nSlots = shape ? shape.nSlots : Math.max(1, Math.ceil(teams.length / nRooms));
    var timing = heatTiming(format, nSlots);
    var instIds = {}, orgIds = {};
    var inst = teams.map(function (t) {
      var k = key(t.institution);
      if (!k) return -1;
      if (instIds[k] == null) instIds[k] = Object.keys(instIds).length;
      return instIds[k];
    });
    var org = judges.map(function (j) {
      var k = key(j.organisation);
      if (!k) return -1;
      if (orgIds[k] == null) orgIds[k] = Object.keys(orgIds).length;
      return orgIds[k];
    });
    var availSession = judges.map(function (j) {
      return timing.sessions.map(function (s) { return j.from <= s.start && j.until >= s.end ? 1 : 0; });
    });
    var availSlot = teams.map(function (t) {
      return timing.slots.map(function (s) { return t.earliest <= s.start && t.latest >= s.end ? 1 : 0; });
    });
    return {
      teams: teams, judges: judges, format: format, nRooms: nRooms, nSlots: nSlots, nSessions: timing.sessions.length,
      P: format.panelSize, timing: timing, inst: inst, org: org, chair: judges.map(function (j) { return j.chair ? 1 : 0; }),
      anyChair: judges.some(function (j) { return j.chair; }), conflict: conflictMatrix(teams, judges, conflicts),
      availSession: availSession, availSlot: availSlot, maxSessions: judges.map(function (j) { return j.maxSessions; }),
      sessionSlots: timing.sessions.map(function (s) { return s.slots; })
    };
  }

  function penalty(st, ctx) {
    var nT = ctx.teams.length, nJ = ctx.judges.length;
    var hard = 0, seat = 0, chair = 0, org = 0, inst = 0, link = 0, load = 0, bal = 0, gap = 0;
    var loads = [];
    var j, r, s, i, k, k2, t;
    for (j = 0; j < nJ; j++) loads.push(0);
    for (s = 0; s < ctx.nSessions; s++) {
      var seen = [];
      for (j = 0; j < nJ; j++) seen.push(0);
      var ks = ctx.sessionSlots[s];
      for (r = 0; r < ctx.nRooms; r++) {
        var panel = st.panels[r][s];
        var hasChair = false, filled = 0;
        // a room with no teams in this session needs no panel then
        var busy = false;
        for (var q0 = 0; q0 < ks.length; q0++) if (st.cells[r][ks[q0]] >= 0) { busy = true; break; }
        for (i = 0; i < panel.length; i++) {
          j = panel[i];
          if (j < 0) { if (busy) seat++; continue; }
          filled++;
          seen[j]++;
          loads[j]++;
          if (!ctx.availSession[j][s]) hard++;
          if (ctx.chair[j]) hasChair = true;
          for (var q = 0; q < ks.length; q++) {
            t = st.cells[r][ks[q]];
            if (t >= 0 && ctx.conflict[j][t]) hard++;
          }
          for (var i2 = i + 1; i2 < panel.length; i2++) {
            var j2 = panel[i2];
            if (j2 >= 0 && ctx.org[j] >= 0 && ctx.org[j] === ctx.org[j2]) org++;
          }
        }
        if (ctx.anyChair && busy && filled > 0 && !hasChair) chair++;
      }
      for (j = 0; j < nJ; j++) if (seen[j] > 1) hard += seen[j] - 1;
    }
    for (j = 0; j < nJ; j++) {
      if (loads[j] > ctx.maxSessions[j]) hard += loads[j] - ctx.maxSessions[j];
      load += loads[j] * loads[j];
    }
    var minF = 1e9, maxF = -1;
    for (r = 0; r < ctx.nRooms; r++) {
      var row = st.cells[r];
      var count = 0, emptySeen = 0;
      for (k = 0; k < ctx.nSlots; k++) {
        t = row[k];
        if (t < 0) { emptySeen++; continue; }
        count++;
        gap += emptySeen;
        emptySeen = 0;
        if (!ctx.availSlot[t][k]) hard++;
        if (ctx.inst[t] >= 0) {
          for (k2 = k + 1; k2 < ctx.nSlots; k2++) {
            var t2 = row[k2];
            if (t2 >= 0 && ctx.inst[t2] === ctx.inst[t]) inst++;
          }
        }
      }
      if (count < minF) minF = count;
      if (count > maxF) maxF = count;
    }
    if (maxF - minF > 1) bal = maxF - minF - 1;
    if (ctx.nSessions > 1) {
      var parent = [];
      for (i = 0; i < nT + nJ; i++) parent.push(i);
      var find = function (x) { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; };
      for (s = 0; s < ctx.nSessions; s++) {
        for (r = 0; r < ctx.nRooms; r++) {
          var pnl = st.panels[r][s];
          for (i = 0; i < pnl.length; i++) {
            if (pnl[i] < 0) continue;
            for (var q2 = 0; q2 < ctx.sessionSlots[s].length; q2++) {
              t = st.cells[r][ctx.sessionSlots[s][q2]];
              if (t >= 0) { var a = find(t), b = find(nT + pnl[i]); if (a !== b) parent[a] = b; }
            }
          }
        }
      }
      var roots = {}, comps = 0;
      for (r = 0; r < ctx.nRooms; r++) for (k = 0; k < ctx.nSlots; k++) {
        t = st.cells[r][k];
        if (t >= 0) { var rt = find(t); if (!roots[rt]) { roots[rt] = 1; comps++; } }
      }
      if (comps > 1) link = comps - 1;
    }
    return hard * W.hard + seat * W.seat + link * W.link + chair * W.chair + bal * W.bal + org * W.org + gap * W.gap + inst * W.inst + load * W.load;
  }

  function cloneState(st) {
    return { cells: st.cells.map(function (r) { return r.slice(); }), panels: st.panels.map(function (r) { return r.map(function (p) { return p.slice(); }); }) };
  }

  function initialState(ctx, rng, pins) {
    var nT = ctx.teams.length, nJ = ctx.judges.length;
    var cells = [], panels = [];
    var r, k, s, i;
    for (r = 0; r < ctx.nRooms; r++) {
      var row = [];
      for (k = 0; k < ctx.nSlots; k++) row.push(-1);
      cells.push(row);
      var ps = [];
      for (s = 0; s < ctx.nSessions; s++) { var p = []; for (i = 0; i < ctx.P; i++) p.push(-1); ps.push(p); }
      panels.push(ps);
    }
    var placed = [];
    for (i = 0; i < nT; i++) placed.push(false);
    pins.cells.forEach(function (pc) { cells[pc.room][pc.slot] = pc.team; placed[pc.team] = true; });
    // Deal teams so that each institution's teams spread across rooms.
    var order = shuffle(rng, ctx.teams.map(function (_, idx) { return idx; }));
    var instSize = {};
    ctx.inst.forEach(function (x) { if (x >= 0) instSize[x] = (instSize[x] || 0) + 1; });
    var pos = {};
    order.forEach(function (t, idx) { pos[t] = idx; });
    order.sort(function (a, b) {
      var ia = ctx.inst[a], ib = ctx.inst[b];
      var sa = ia >= 0 ? instSize[ia] : 0, sb = ib >= 0 ? instSize[ib] : 0;
      if (sa !== sb) return sb - sa;
      if (ia !== ib) return ia - ib;
      return pos[a] - pos[b];
    });
    var seq = [];
    for (var lap = 0; seq.length < ctx.nRooms * ctx.nSlots; lap++) {
      for (r = 0; r < ctx.nRooms; r++) seq.push(lap % 2 === 0 ? r : ctx.nRooms - 1 - r);
    }
    var si = 0;
    order.forEach(function (t) {
      if (placed[t]) return;
      while (si < seq.length) {
        var room = seq[si++];
        var free = -1;
        for (k = 0; k < ctx.nSlots; k++) if (cells[room][k] < 0 && !isPinnedCell(pins, room, k)) { free = k; break; }
        if (free >= 0) { cells[room][free] = t; placed[t] = true; break; }
      }
    });
    // Seats: pins first, then greedy by load, chairs in the first seat.
    pins.seats.forEach(function (ps2) { panels[ps2.room][ps2.session][ps2.seat] = ps2.judge; });
    var judgeOrder = shuffle(rng, ctx.judges.map(function (_, idx) { return idx; }));
    var loads = [];
    for (i = 0; i < nJ; i++) loads.push(0);
    for (s = 0; s < ctx.nSessions; s++) for (r = 0; r < ctx.nRooms; r++) panels[r][s].forEach(function (j) { if (j >= 0) loads[j]++; });
    for (s = 0; s < ctx.nSessions; s++) {
      var busy = [];
      for (i = 0; i < nJ; i++) busy.push(false);
      for (r = 0; r < ctx.nRooms; r++) panels[r][s].forEach(function (j) { if (j >= 0) busy[j] = true; });
      for (i = 0; i < ctx.P; i++) {
        for (r = 0; r < ctx.nRooms; r++) {
          if (panels[r][s][i] >= 0 || isPinnedSeat(pins, r, s, i)) continue;
          var best = -1, bestScore = 1e18;
          for (var q = 0; q < judgeOrder.length; q++) {
            var j = judgeOrder[q];
            if (busy[j] || !ctx.availSession[j][s] || loads[j] >= ctx.maxSessions[j]) continue;
            var bad = 0;
            ctx.sessionSlots[s].forEach(function (kk) { var t = cells[r][kk]; if (t >= 0 && ctx.conflict[j][t]) bad++; });
            if (bad) continue;
            var sc = loads[j] * 100;
            if (i === 0 && ctx.anyChair && !ctx.chair[j]) sc += 1000;
            if (i > 0 && ctx.chair[j]) sc += 10;
            panels[r][s].forEach(function (o) { if (o >= 0 && ctx.org[o] >= 0 && ctx.org[o] === ctx.org[j]) sc += 400; });
            if (sc < bestScore) { bestScore = sc; best = j; }
          }
          if (best >= 0) { panels[r][s][i] = best; busy[best] = true; loads[best]++; }
        }
      }
    }
    return { cells: cells, panels: panels };
  }
  function isPinnedCell(pins, r, k) { return pins.cellSet[r + ',' + k] === true; }
  function isPinnedSeat(pins, r, s, i) { return pins.seatSet[r + ',' + s + ',' + i] === true; }

  function resolvePins(pinsIn, ctx) {
    var ti = {}, ji = {};
    ctx.teams.forEach(function (t, i) { ti[t.id] = i; });
    ctx.judges.forEach(function (j, i) { ji[j.id] = i; });
    var pins = { cells: [], seats: [], cellSet: {}, seatSet: {} };
    var usedT = {};
    ((pinsIn && pinsIn.cells) || []).forEach(function (p) {
      if (ti[p.teamId] == null || p.room < 0 || p.room >= ctx.nRooms || p.slot < 0 || p.slot >= ctx.nSlots) return;
      if (usedT[p.teamId] || pins.cellSet[p.room + ',' + p.slot]) return;
      usedT[p.teamId] = true;
      pins.cells.push({ room: p.room, slot: p.slot, team: ti[p.teamId] });
      pins.cellSet[p.room + ',' + p.slot] = true;
    });
    var usedJS = {};
    ((pinsIn && pinsIn.seats) || []).forEach(function (p) {
      if (ji[p.judgeId] == null || p.room < 0 || p.room >= ctx.nRooms || p.session < 0 || p.session >= ctx.nSessions || p.seat < 0 || p.seat >= ctx.P) return;
      if (usedJS[p.judgeId + '@' + p.session] || pins.seatSet[p.room + ',' + p.session + ',' + p.seat]) return;
      usedJS[p.judgeId + '@' + p.session] = true;
      pins.seats.push({ room: p.room, session: p.session, seat: p.seat, judge: ji[p.judgeId] });
      pins.seatSet[p.room + ',' + p.session + ',' + p.seat] = true;
    });
    return pins;
  }

  function searchDraw(ctx, seed, pinsIn) {
    var rng = makeRng(seed);
    var pins = resolvePins(pinsIn, ctx);
    var st = initialState(ctx, rng, pins);
    var cur = penalty(st, ctx);
    var best = cur, bestState = cloneState(st);
    var freeCells = [], freeSeats = [];
    var r, k, s, i;
    for (r = 0; r < ctx.nRooms; r++) for (k = 0; k < ctx.nSlots; k++) if (!isPinnedCell(pins, r, k)) freeCells.push([r, k]);
    for (r = 0; r < ctx.nRooms; r++) for (s = 0; s < ctx.nSessions; s++) for (i = 0; i < ctx.P; i++) if (!isPinnedSeat(pins, r, s, i)) freeSeats.push([r, s, i]);
    var nJ = ctx.judges.length;
    var maxIter = Math.min(20000, 4000 + 150 * (ctx.teams.length + nJ));
    var patience = 3000;
    var since = 0, it = 0;
    for (it = 0; it < maxIter && since < patience; it++) {
      var x = randInt(rng, 3);
      var moved = false;
      if ((x === 0 || !freeSeats.length || !nJ) && freeCells.length >= 2) {
        var a = freeCells[randInt(rng, freeCells.length)];
        var b = freeCells[randInt(rng, freeCells.length)];
        var ta = st.cells[a[0]][a[1]], tb = st.cells[b[0]][b[1]];
        if (!(a[0] === b[0] && a[1] === b[1]) && !(ta < 0 && tb < 0)) {
          st.cells[a[0]][a[1]] = tb; st.cells[b[0]][b[1]] = ta;
          var p1 = penalty(st, ctx);
          if (p1 <= cur) { cur = p1; moved = true; }
          else { st.cells[a[0]][a[1]] = ta; st.cells[b[0]][b[1]] = tb; }
        }
      } else if (freeSeats.length && nJ) {
        var q = freeSeats[randInt(rng, freeSeats.length)];
        var jNew = randInt(rng, nJ + 1) - 1;
        var rr = q[0], ss = q[1], ii = q[2];
        var old = st.panels[rr][ss][ii];
        if (jNew !== old) {
          var at = null;
          if (jNew >= 0) {
            for (var r2 = 0; r2 < ctx.nRooms && !at; r2++) for (var i2 = 0; i2 < ctx.P; i2++) if (st.panels[r2][ss][i2] === jNew) { at = [r2, i2]; break; }
          }
          if (!(at && isPinnedSeat(pins, at[0], ss, at[1]))) {
            st.panels[rr][ss][ii] = jNew;
            if (at) st.panels[at[0]][ss][at[1]] = old;
            var p2 = penalty(st, ctx);
            if (p2 <= cur) { cur = p2; moved = true; }
            else { st.panels[rr][ss][ii] = old; if (at) st.panels[at[0]][ss][at[1]] = jNew; }
          }
        }
      }
      if (moved && cur < best) { best = cur; bestState = cloneState(st); since = 0; }
      else since++;
    }
    return { state: bestState, penalty: best, iterations: it };
  }

  function stateToDraw(st, ctx) {
    return {
      cells: st.cells.map(function (row) { return row.map(function (t) { return t >= 0 ? ctx.teams[t].id : null; }); }),
      panels: st.panels.map(function (rp) { return rp.map(function (p) { return p.map(function (j) { return j >= 0 ? ctx.judges[j].id : null; }); }); })
    };
  }
  function drawToState(draw, ctx) {
    var ti = {}, ji = {};
    ctx.teams.forEach(function (t, i) { ti[t.id] = i; });
    ctx.judges.forEach(function (j, i) { ji[j.id] = i; });
    var cells = [], panels = [];
    for (var r = 0; r < ctx.nRooms; r++) {
      var row = [];
      for (var k = 0; k < ctx.nSlots; k++) {
        var id = draw.cells[r] ? draw.cells[r][k] : null;
        row.push(id != null && ti[id] != null ? ti[id] : -1);
      }
      cells.push(row);
      var ps = [];
      for (var s = 0; s < ctx.nSessions; s++) {
        var p = [];
        for (var i = 0; i < ctx.P; i++) {
          var jid = draw.panels[r] && draw.panels[r][s] ? draw.panels[r][s][i] : null;
          p.push(jid != null && ji[jid] != null ? ji[jid] : -1);
        }
        ps.push(p);
      }
      panels.push(ps);
    }
    return { cells: cells, panels: panels };
  }
  // Does a stored draw still fit the teams, judges and format?
  function drawFits(draw, ctx) {
    if (!draw || !draw.cells || !draw.panels) return false;
    if (draw.cells.length !== ctx.nRooms || draw.panels.length !== ctx.nRooms) return false;
    if (draw.cells.some(function (r) { return r.length !== ctx.nSlots; })) return false;
    if (draw.panels.some(function (r) { return r.length !== ctx.nSessions || r.some(function (p) { return p.length !== ctx.P; }); })) return false;
    var ids = {};
    ctx.teams.forEach(function (t) { ids[t.id] = 0; });
    var ok = true;
    draw.cells.forEach(function (r) { r.forEach(function (id) { if (id == null) return; if (ids[id] == null) ok = false; else ids[id]++; }); });
    return ok && Object.keys(ids).every(function (k) { return ids[k] === 1; });
  }

  function makeDraw(teams, judges, conflicts, format, opts) {
    opts = opts || {};
    var ctx = drawContext(teams, judges, conflicts, format, opts.shape || null);
    if (!teams.length) return { cells: [], panels: [], seed: format.seed, penalty: 0, iterations: 0, pins: { cells: [], seats: [] } };
    var seed = opts.seed != null ? opts.seed : format.seed;
    var res = searchDraw(ctx, seed, opts.pins);
    var d = stateToDraw(res.state, ctx);
    d.seed = seed;
    d.penalty = res.penalty;
    d.iterations = res.iterations;
    d.pins = opts.pins || { cells: [], seats: [] };
    if (opts.shape) d.shapeLocked = true;
    return d;
  }

  // Everything a person needs to know about a draw, in words.
  function describeDraw(draw, teams, judges, conflicts, format) {
    var ctx = drawContext(teams, judges, conflicts, format, drawShape(draw, teams, format));
    var problems = [];
    var stats = { conflicts: 0, unavailable: 0, doubleBooked: 0, emptySeats: 0, noChair: 0, sameOrg: 0, sameInst: 0, components: 0, judgesUsed: 0, moving: 0 };
    if (!teams.length) return { problems: [{ level: 'error', kind: 'empty', message: 'Load the teams first.' }], stats: stats, ctx: ctx, penalty: 0, stale: true };
    if (!drawFits(draw, ctx)) return { problems: [{ level: 'error', kind: 'stale', message: 'The teams, rooms or timings have changed since this draw was made. Make a new draw.' }], stats: stats, ctx: ctx, penalty: 0, stale: true };
    var st = drawToState(draw, ctx);
    var tm = ctx.timing;
    var nJ = judges.length;
    var loads = judges.map(function () { return 0; });
    var roomsOf = judges.map(function () { return {}; });
    for (var s = 0; s < ctx.nSessions; s++) {
      var seen = judges.map(function () { return []; });
      var sess = tm.sessions[s];
      var label = ctx.nSessions > 1 ? ' in session ' + (s + 1) + ' (' + fmtClock(sess.start) + ' to ' + fmtClock(sess.end) + ')' : '';
      // free: available then, and not already at their session limit elsewhere
      var free = 0;
      judges.forEach(function (j, ji) {
        if (!ctx.availSession[ji][s]) return;
        var elsewhere = 0;
        for (var s2 = 0; s2 < ctx.nSessions; s2++) if (s2 !== s) for (var r3 = 0; r3 < ctx.nRooms; r3++) if (st.panels[r3][s2].indexOf(ji) >= 0) elsewhere++;
        if (elsewhere < ctx.maxSessions[ji]) free++;
      });
      var empty = 0;
      var activeRooms = 0;
      for (var r = 0; r < ctx.nRooms; r++) {
        var panel = st.panels[r][s];
        var filled = panel.filter(function (j) { return j >= 0; });
        var hasTeams = sess.slots.some(function (k) { return st.cells[r][k] >= 0; });
        if (hasTeams) { activeRooms++; empty += panel.length - filled.length; }
        filled.forEach(function (j) {
          seen[j].push(r);
          loads[j]++;
          roomsOf[j][r] = true;
          var J = judges[j];
          if (!ctx.availSession[j][s]) { stats.unavailable++; problems.push({ level: 'error', kind: 'unavailable', message: J.name + ' is on the ' + format.rooms[r] + ' panel' + label + ' but ' + (J.dayChange ? J.dayChange : 'is only ' + freeText(J.from, J.until)) + '.' }); }
          sess.slots.forEach(function (k) {
            var t = st.cells[r][k];
            if (t >= 0 && ctx.conflict[j][t]) {
              stats.conflicts++;
              problems.push({ level: 'error', kind: 'conflict', message: J.name + ' is on the ' + format.rooms[r] + ' panel that hears ' + teams[t].name + ' at ' + fmtClock(tm.slots[k].start) + ', despite a conflict of interest. Swap them with another judge or recuse them for that team.' });
            }
          });
        });
        if (ctx.anyChair && filled.length && !filled.some(function (j) { return ctx.chair[j]; })) { stats.noChair++; problems.push({ level: 'warn', kind: 'chair', message: 'The ' + format.rooms[r] + ' panel' + label + ' has nobody marked as able to chair.' }); }
        for (var a = 0; a < filled.length; a++) for (var b = a + 1; b < filled.length; b++) {
          if (ctx.org[filled[a]] >= 0 && ctx.org[filled[a]] === ctx.org[filled[b]]) { stats.sameOrg++; problems.push({ level: 'info', kind: 'org', message: judges[filled[a]].name + ' and ' + judges[filled[b]].name + ' (both ' + judges[filled[a]].organisation + ') sit on the same ' + format.rooms[r] + ' panel' + label + '.' }); }
        }
      }
      seen.forEach(function (rs, j) { if (rs.length > 1) { stats.doubleBooked++; problems.push({ level: 'error', kind: 'double', message: judges[j].name + ' is on ' + rs.length + ' panels at once' + label + '.' }); } });
      if (empty) {
        stats.emptySeats += empty;
        var need = activeRooms * ctx.P;
        problems.push({ level: free < need ? 'error' : 'warn', kind: 'seats', message: plural(empty, 'panel seat') + ' left empty' + label + ': ' + plural(need, 'seat') + ' to fill and ' + plural(free, 'judge') + ' free then' + (free >= need ? ', but conflicts of interest rule some of them out' : '') + '. Add judges, shrink the panels or use fewer rooms.' });
      }
    }
    judges.forEach(function (J, j) {
      if (loads[j] > ctx.maxSessions[j]) problems.push({ level: 'error', kind: 'max', message: J.name + ' sits ' + plural(loads[j], 'session') + ' but asked for at most ' + ctx.maxSessions[j] + '.' });
      if (loads[j]) stats.judgesUsed++;
      if (Object.keys(roomsOf[j]).length > 1) stats.moving++;
    });
    for (var r2 = 0; r2 < ctx.nRooms; r2++) {
      for (var k = 0; k < ctx.nSlots; k++) {
        var t = st.cells[r2][k];
        if (t < 0) continue;
        if (!ctx.availSlot[t][k]) { stats.unavailable++; problems.push({ level: 'error', kind: 'team-time', message: teams[t].name + ' presents at ' + fmtClock(tm.slots[k].start) + ' but is only ' + freeText(teams[t].earliest, teams[t].latest) + '.' }); }
        for (var k2 = k + 1; k2 < ctx.nSlots; k2++) {
          var t2 = st.cells[r2][k2];
          if (t2 >= 0 && ctx.inst[t] >= 0 && ctx.inst[t] === ctx.inst[t2]) stats.sameInst++;
        }
      }
    }
    var comp = linkage(st, ctx);
    stats.components = comp.count;
    if (ctx.nSessions <= 1 && ctx.nRooms > 1) {
      problems.push({ level: 'warn', kind: 'link', message: 'Each panel stays in one room all day, so the results cannot tell a tough panel from a strong room. Add a break and let panels change rooms at it (in the draw settings, \u201cPanels change rooms: at each break\u201d) so the scores can be compared fairly across rooms.' });
    } else if (comp.count > 1) {
      problems.push({ level: 'warn', kind: 'link', message: 'The rooms split into ' + comp.count + ' groups that never share a judge (' + comp.groups.map(function (g) { return g.map(function (r) { return format.rooms[r]; }).join(' and '); }).join('; ') + '), so judges\u2019 tendencies cannot be compared across them. Move one judge between groups at the break.' });
    } else if (ctx.nRooms > 1) {
      problems.push({ level: 'ok', kind: 'link', message: 'Every room is linked to every other through judges who change rooms (' + plural(stats.moving, 'judge') + ' move), so tough and lenient judges can be allowed for across the whole competition.' });
    }
    var span = tm.end - tm.slots[0].start;
    if (tm.end > 1440) problems.push({ level: 'error', kind: 'too-long', message: 'The heats would run for ' + plural(Math.round(span / 60), 'hour') + ' and past midnight: ' + plural(ctx.nSlots, 'slot') + ' in each of ' + plural(ctx.nRooms, 'room') + '. Add rooms, shorten the slots or split the heats across two days.' });
    else if (tm.end > 1320) problems.push({ level: 'warn', kind: 'too-long', message: 'The heats finish at ' + fmtClock(tm.end) + ', late in the evening. Add rooms or shorten the slots if that is too late.' });
    if (stats.sameInst) problems.push({ level: 'info', kind: 'inst', message: plural(stats.sameInst, 'pair') + ' of teams from the same institution share a room. Unavoidable when one institution sends more teams than there are rooms.' });
    if (!problems.some(function (p) { return p.level === 'error'; })) {
      problems.unshift({ level: 'ok', kind: 'clean', message: 'No judge hears a team they have a conflict with, nobody is double-booked and everyone is scheduled inside the times they gave.' });
    }
    return { problems: problems, stats: stats, ctx: ctx, penalty: penalty(st, ctx), state: st };
  }
  function linkage(st, ctx) {
    // Rooms are linked when a judge sits in both (in any session).
    var parent = [];
    for (var r = 0; r < ctx.nRooms; r++) parent.push(r);
    function find(x) { while (parent[x] !== x) x = parent[x]; return x; }
    var firstRoom = {};
    for (var s = 0; s < ctx.nSessions; s++) for (r = 0; r < ctx.nRooms; r++) st.panels[r][s].forEach(function (j) {
      if (j < 0) return;
      if (firstRoom[j] == null) firstRoom[j] = r;
      else { var a = find(firstRoom[j]), b = find(r); if (a !== b) parent[a] = b; }
    });
    var groups = {}, order = [];
    for (r = 0; r < ctx.nRooms; r++) {
      if (!st.cells[r].some(function (t) { return t >= 0; })) continue;
      var root = find(r);
      if (!groups[root]) { groups[root] = []; order.push(root); }
      groups[root].push(r);
    }
    return { count: order.length, groups: order.map(function (g) { return groups[g]; }) };
  }

  // Who sees whom, in plain lists: used by itineraries, score templates and the results.
  function heatSchedule(draw, teams, judges, format) {
    var nRooms = draw.cells.length;
    var nSlots = nRooms ? draw.cells[0].length : 0;
    var timing = heatTiming(format, nSlots);
    var byTeam = {}, byJudge = {}, rows = [];
    var tById = {}, jById = {};
    teams.forEach(function (t) { tById[t.id] = t; });
    judges.forEach(function (j) { jById[j.id] = j; });
    judges.forEach(function (j) { byJudge[j.id] = []; });
    for (var r = 0; r < nRooms; r++) {
      for (var k = 0; k < nSlots; k++) {
        var tid = draw.cells[r][k];
        var sIdx = 0;
        timing.sessions.forEach(function (s) { if (s.slots.indexOf(k) >= 0) sIdx = s.index; });
        var panel = (draw.panels[r] && draw.panels[r][sIdx] || []).filter(function (x) { return x && jById[x]; });
        var slot = timing.slots[k];
        var row = { room: format.rooms[r], roomIndex: r, slot: k, session: sIdx, start: slot.start, end: slot.end, next: slot.next, teamId: tid && tById[tid] ? tid : null, panel: panel };
        rows.push(row);
        if (row.teamId) byTeam[row.teamId] = row;
      }
      timing.sessions.forEach(function (s) {
        var panel = (draw.panels[r] && draw.panels[r][s.index] || []);
        panel.forEach(function (jid, seat) {
          if (!jid || !byJudge[jid]) return;
          byJudge[jid].push({ room: format.rooms[r], roomIndex: r, session: s.index, start: s.start, end: s.end, chair: seat === 0 && jById[jid].chair, teams: s.slots.map(function (k2) { return { teamId: draw.cells[r][k2], start: timing.slots[k2].start, end: timing.slots[k2].end }; }).filter(function (x) { return x.teamId && tById[x.teamId]; }) });
        });
      });
    }
    Object.keys(byJudge).forEach(function (j) { byJudge[j].sort(function (a, b) { return a.start - b.start; }); });
    rows.sort(function (a, b) { return a.start - b.start || a.roomIndex - b.roomIndex; });
    return { timing: timing, rows: rows, byTeam: byTeam, byJudge: byJudge };
  }

  // ------------------------------------------------------------------
  // On the day: withdrawals, judges who cannot come, arrive late or leave early
  // ------------------------------------------------------------------
  function dayChangeText(c) {
    if (c.absent) return 'cannot come';
    var parts = [];
    if (c.from != null) parts.push('arrives at ' + fmtClock(c.from));
    if (c.until != null) parts.push('leaves at ' + fmtClock(c.until));
    return parts.join(' and ');
  }
  function applyDayOf(teams, judges, dayOf) {
    dayOf = dayOf || {};
    var gone = {};
    (dayOf.withdrawn || []).forEach(function (w) { gone[w.teamId] = true; });
    var changesById = {};
    (dayOf.judges || []).forEach(function (c) { changesById[c.judgeId] = c; });
    var adjusted = judges.map(function (j) {
      var c = changesById[j.id];
      if (!c) return j;
      var copy = {};
      Object.keys(j).forEach(function (k) { copy[k] = j[k]; });
      if (c.absent) { copy.from = 1440; copy.until = 1440; }
      else {
        if (c.from != null) copy.from = Math.max(copy.from, c.from);
        if (c.until != null) copy.until = Math.min(copy.until, c.until);
      }
      copy.dayChange = dayChangeText(c);
      return copy;
    });
    return {
      teams: teams.filter(function (t) { return !gone[t.id]; }),
      withdrawn: teams.filter(function (t) { return gone[t.id]; }),
      judges: adjusted
    };
  }
  // These return a changed copy of the project; the original is left alone.
  function withdrawTeam(project, teamId) {
    var p = JSON.parse(JSON.stringify(project));
    p.dayOf = p.dayOf || { withdrawn: [], judges: [] };
    if (p.dayOf.withdrawn.some(function (w) { return w.teamId === teamId; })) return p;
    var at = { teamId: teamId, room: null, slot: null };
    if (p.draw && p.draw.cells) {
      p.draw.cells.forEach(function (row, r) { row.forEach(function (id, k) { if (id === teamId) { at.room = r; at.slot = k; row[k] = null; } }); });
      p.draw.shapeLocked = true;
      if (p.draw.pins) p.draw.pins.cells = (p.draw.pins.cells || []).filter(function (x) { return x.teamId !== teamId; });
    }
    p.dayOf.withdrawn.push(at);
    return p;
  }
  function restoreTeam(project, teamId) {
    var p = JSON.parse(JSON.stringify(project));
    p.dayOf = p.dayOf || { withdrawn: [], judges: [] };
    var w = p.dayOf.withdrawn.filter(function (x) { return x.teamId === teamId; })[0];
    if (!w) return p;
    p.dayOf.withdrawn = p.dayOf.withdrawn.filter(function (x) { return x.teamId !== teamId; });
    if (p.draw && p.draw.cells && w.room != null && p.draw.cells[w.room] && p.draw.cells[w.room][w.slot] === null) p.draw.cells[w.room][w.slot] = teamId;
    return p;
  }
  // change: { absent: true } or { from: minutes, until: minutes }, or null to clear
  function setJudgeChange(project, judgeId, change) {
    var p = JSON.parse(JSON.stringify(project));
    p.dayOf = p.dayOf || { withdrawn: [], judges: [] };
    p.dayOf.judges = p.dayOf.judges.filter(function (c) { return c.judgeId !== judgeId; });
    if (change) p.dayOf.judges.push({ judgeId: judgeId, absent: !!change.absent, from: change.from != null ? change.from : null, until: change.until != null ? change.until : null });
    return p;
  }
  // Mend the draw after changes on the day: keep every team and judge where they are, clear
  // the seats judges can no longer fill, and fill the empty seats. Says who needs telling.
  function repairDraw(project) {
    var st = runAll(project);
    var f = st.format;
    var old = project.draw;
    if (!old || !old.cells || !old.cells.length || !old.cells[0].length) return { draw: old, changes: [], moves: [], tell: [], problems: ['There is no draw to repair yet.'] };
    if (!st.teams.length) return { draw: old, changes: [], moves: [], tell: [], problems: ['Every team has withdrawn, so there is nothing to draw.'] };
    var nRooms = Math.min(old.cells.length, f.rooms.length), nSlots = old.cells[0].length;
    if (nRooms * nSlots < st.teams.length) return { draw: old, changes: [], moves: [], tell: [], problems: ['There are more teams than slots in this draw. Make a new draw instead.'] };
    var timing = heatTiming(f, nSlots);
    var tIds = {}, tById = {}, jById = {};
    st.teams.forEach(function (t) { tIds[t.id] = true; tById[t.id] = t; });
    st.withdrawn.forEach(function (t) { tById[t.id] = t; });
    st.judges.forEach(function (j) { jById[j.id] = j; });
    var cmap = {};
    st.conflicts.forEach(function (c) { if (!c.dismissed) cmap[c.judgeId + '|' + c.teamId] = true; });
    var pins = { cells: [], seats: [] };
    var removedAt = {};
    var r, k, s, i;
    for (r = 0; r < nRooms; r++) for (k = 0; k < nSlots; k++) {
      var tid = old.cells[r][k];
      if (tid && tIds[tid]) pins.cells.push({ room: r, slot: k, teamId: tid });
    }
    var sessions = timing.sessions;
    var noTeamsWhy = 'there are no teams left to hear in that room then';
    for (r = 0; r < nRooms; r++) for (s = 0; s < sessions.length; s++) {
      var panel = (old.panels[r] && old.panels[r][s]) || [];
      var emptied = !sessions[s].slots.some(function (kk) { var t3 = old.cells[r][kk]; return t3 && tIds[t3]; });
      for (i = 0; i < f.panelSize; i++) {
        var jid = panel[i] || null;
        if (!jid) continue;
        var j = jById[jid], sess = sessions[s];
        var why = '';
        if (emptied) why = noTeamsWhy;
        else if (!j) why = 'is no longer on the judges list';
        else if (!(j.from <= sess.start && j.until >= sess.end)) why = j.dayChange ? j.dayChange : 'is not free then';
        else if (sess.slots.some(function (kk) { var t2 = old.cells[r][kk]; return t2 && tIds[t2] && cmap[jid + '|' + t2]; })) why = 'has a conflict with a team in this room';
        if (why) removedAt[r + ',' + s + ',' + i] = { judgeId: jid, why: why };
        else pins.seats.push({ room: r, session: s, seat: i, judgeId: jid });
      }
    }
    var d = makeDraw(st.teams, st.judges, st.conflicts, f, { seed: old.seed, pins: pins, shape: { nRooms: nRooms, nSlots: nSlots } });
    // a room with nobody left to hear in a session needs no panel then
    for (r = 0; r < nRooms; r++) for (s = 0; s < sessions.length; s++) {
      if (sessions[s].slots.some(function (kk) { return !!d.cells[r][kk]; })) continue;
      for (i = 0; i < f.panelSize; i++) {
        if (!d.panels[r][s][i]) continue;
        if (!removedAt[r + ',' + s + ',' + i]) removedAt[r + ',' + s + ',' + i] = { judgeId: d.panels[r][s][i], why: noTeamsWhy };
        d.panels[r][s][i] = null;
      }
    }
    // keep the organiser's own pins, not the repair's
    var userPins = old.pins || { cells: [], seats: [] };
    d.pins = { cells: (userPins.cells || []).filter(function (p) { return tIds[p.teamId]; }), seats: (userPins.seats || []).filter(function (p) { return !removedAt[p.room + ',' + p.session + ',' + p.seat]; }) };
    var changes = [], moves = [];
    for (r = 0; r < nRooms; r++) for (s = 0; s < sessions.length; s++) for (i = 0; i < f.panelSize; i++) {
      var a = (old.panels[r] && old.panels[r][s] && old.panels[r][s][i]) || null;
      var b = d.panels[r][s][i] || null;
      if (a !== b) changes.push({ room: f.rooms[r], roomIndex: r, session: s, start: sessions[s].start, end: sessions[s].end, seat: i, from: a, to: b, why: removedAt[r + ',' + s + ',' + i] ? removedAt[r + ',' + s + ',' + i].why : '' });
    }
    for (r = 0; r < nRooms; r++) for (k = 0; k < nSlots; k++) {
      var ta = old.cells[r][k] || null, tb = d.cells[r][k] || null;
      if (ta !== tb && tb) moves.push({ teamId: tb, room: f.rooms[r], start: timing.slots[k].start });
    }
    // who needs telling: one message per judge, every change to them in it
    var tell = [];
    var said = {}, sayOrder = [];
    function say(jid, sentence) {
      if (!said[jid]) { said[jid] = []; sayOrder.push(jid); }
      if (said[jid].indexOf(sentence) < 0) said[jid].push(sentence);
    }
    changes.forEach(function (c) {
      if (c.to) {
        var teams = sessions[c.session].slots.map(function (kk) { return d.cells[c.roomIndex][kk]; }).filter(Boolean).map(function (t) { return tById[t].name; });
        say(c.to, 'Please join the ' + c.room + ' panel from ' + fmtClock(c.start) + ' to ' + fmtClock(c.end) + (c.from ? ', in place of ' + (jById[c.from] ? jById[c.from].name : 'another judge') : '') + '. You will hear ' + listText(teams) + '.');
      }
      if (c.from && jById[c.from] && !jById[c.from].dayChange) say(c.from, 'You are no longer needed on the ' + c.room + ' panel from ' + fmtClock(c.start) + ' (' + c.why + ').');
      else if (c.from && jById[c.from] && jById[c.from].dayChange && jById[c.from].dayChange !== 'cannot come') say(c.from, 'Because you ' + jById[c.from].dayChange.replace(/^arrives/, 'arrive').replace(/^leaves/, 'leave').replace(/ and leaves/, ' and leave') + ', you are no longer on the ' + c.room + ' panel from ' + fmtClock(c.start) + ' to ' + fmtClock(c.end) + ': panels sit for a whole session.');
    });
    // panels left a judge short: tell the judges who remain
    var shortDone = {};
    changes.forEach(function (c) {
      if (c.to || !c.why || c.why === noTeamsWhy) return;
      var pk = c.roomIndex + ',' + c.session;
      if (shortDone[pk]) return;
      shortDone[pk] = true;
      var members = d.panels[c.roomIndex][c.session].filter(function (x) { return !!x; });
      var gone = c.from && jById[c.from] ? jById[c.from].name + ' ' + (jById[c.from].dayChange || 'is not available') : 'A judge cannot sit';
      members.forEach(function (jid) {
        say(jid, gone + ' and nobody free could take their place, so the ' + c.room + ' panel from ' + fmtClock(c.start) + ' will be ' + listText(members.map(function (x) { return jById[x].name; })) + '.');
      });
    });
    sayOrder.forEach(function (jid) {
      var j = jById[jid];
      tell.push({ kind: 'judge', id: jid, name: j.name, email: j.email, message: j.name + ': a change to your judging for ' + f.eventName + '. ' + said[jid].join(' ') });
    });
    moves.forEach(function (m) {
      var t = tById[m.teamId];
      tell.push({ kind: 'team', id: m.teamId, name: t.name, email: t.email, message: t.name + ': you now present in ' + m.room + ' at ' + fmtClock(m.start) + '. Please be outside by ' + fmtClock(m.start - 10) + '.' });
    });
    var st2 = runAll(Object.assign({}, project, { draw: d }));
    var problems = st2.drawInfo ? st2.drawInfo.problems.filter(function (p) { return p.level === 'error'; }).map(function (p) { return p.message; }) : [];
    return { draw: d, changes: changes, moves: moves, tell: tell, problems: problems };
  }

  // ------------------------------------------------------------------
  // The final: drawing lots for the order, choosing a conflict-free panel
  // ------------------------------------------------------------------
  function makeFinal(finalistIds, teams, judges, conflicts, format, heatsEnd, opts) {
    opts = opts || {};
    var seed = (opts.seed != null ? opts.seed : format.seed) + 7919;
    var rng = makeRng(seed >>> 0);
    var lots = shuffle(rng, finalistIds.slice());
    var timing = finalTiming(format, lots.length, heatsEnd);
    // Lots decide the order, except that a finalist who must leave early (or arrive late) is
    // given a slot inside their times when one is left.
    var tAvail = {};
    teams.forEach(function (t) { tAvail[t.id] = t; });
    var order = [], left = lots.slice(), timeProblems = [];
    timing.slots.forEach(function (slot) {
      var fits = left.filter(function (id) { var t = tAvail[id]; return !t || (t.earliest <= slot.start && t.latest >= slot.end); });
      var pick;
      if (fits.length) {
        pick = fits[0];
        fits.forEach(function (id) { if (tAvail[id] && tAvail[pick] && tAvail[id].latest < tAvail[pick].latest) pick = id; });
      } else {
        pick = left[0];
        var tp = tAvail[pick];
        if (tp) timeProblems.push(tp.name + ' presents in the final at ' + fmtClock(slot.start) + ' but is only ' + freeText(tp.earliest, tp.latest) + '. Move the final earlier or agree a time with them.');
      }
      order.push(pick);
      left.splice(left.indexOf(pick), 1);
    });
    var cmap = {};
    conflicts.forEach(function (c) { if (!c.dismissed) cmap[c.judgeId + '|' + c.teamId] = c; });
    var start = timing.start, end = timing.end;
    var loads = opts.loads || {};
    var cands = judges.filter(function (j) { return j.from <= start && j.until >= end && (loads[j.id] || 0) < j.maxSessions; });
    var tie = shuffle(rng, cands.map(function (j) { return j.id; }));
    var tiePos = {};
    tie.forEach(function (id, i) { tiePos[id] = i; });
    var chosen = [];
    var orgsUsed = {};
    var want = format.final.panelSize;
    var manualPanel = (opts.panel || []).filter(function (id) { return judges.some(function (j) { return j.id === id; }); });
    if (manualPanel.length) chosen = manualPanel.slice(0, 15);
    else {
      var anyChair = cands.some(function (j) { return j.chair; });
      while (chosen.length < want && chosen.length < cands.length) {
        var best = null, bestScore = 1e18;
        cands.forEach(function (j) {
          if (chosen.indexOf(j.id) >= 0) return;
          var nc = order.filter(function (t) { return cmap[j.id + '|' + t]; }).length;
          var sc = nc * 10000;
          if (chosen.length === 0 && anyChair && !j.chair) sc += 5000;
          var ok = key(j.organisation);
          if (ok && orgsUsed[ok]) sc += 400;
          if (!j.chair) sc += 50;
          sc = sc * 100 + tiePos[j.id];
          if (sc < bestScore) { bestScore = sc; best = j; }
        });
        if (!best) break;
        chosen.push(best.id);
        var bk = key(best.organisation);
        if (bk) orgsUsed[bk] = true;
      }
    }
    var recusals = [];
    chosen.forEach(function (jid) {
      order.forEach(function (tid) {
        var c = cmap[jid + '|' + tid];
        if (c) recusals.push({ judgeId: jid, teamId: tid, reason: c.reasons.join('; ') });
      });
    });
    var problems = [];
    timeProblems.forEach(function (m) { problems.push({ level: 'error', message: m }); });
    if (chosen.length < want) problems.push({ level: chosen.length ? 'warn' : 'error', message: (chosen.length ? 'Only ' + plural(chosen.length, 'judge') : 'No judge is') + ' free for the whole final (' + fmtClock(start) + ' to ' + fmtClock(end) + '); the panel should have ' + want + '. Move the final earlier, shorten it, or ask judges to stay.' });
    recusals.forEach(function (rc) {
      var j = judges.filter(function (x) { return x.id === rc.judgeId; })[0], t = teams.filter(function (x) { return x.id === rc.teamId; })[0];
      problems.push({ level: 'warn', message: j.name + ' sits on the final panel but must not score ' + t.name + ' (' + rc.reason + '). Their scores for the other finalists still count.' });
    });
    return { order: order, panel: chosen, recusals: recusals, timing: timing, seed: seed, problems: problems, room: format.final.room };
  }

  // ------------------------------------------------------------------
  // Score sheets
  // ------------------------------------------------------------------
  var SCORE_FIELDS = {
    timestamp: ['timestamp', 'submitted', 'submitted at', 'completion time', 'start time', 'date'],
    judge: ['judge', 'judge name', 'your name', 'name', 'judge s name', 'marker', 'assessor', 'panellist', 'panelist', 'scored by', 'name of judge', 'your name judge'],
    team: ['team', 'team name', 'team presenting', 'which team', 'team being scored', 'group', 'presenting team', 'team you are scoring', 'which team are you scoring'],
    criterion: ['criterion', 'criteria', 'category', 'aspect', 'measure', 'rubric item'],
    score: ['score', 'mark', 'marks', 'points', 'rating', 'value'],
    total: ['total', 'total score', 'overall', 'overall score', 'total mark', 'overall mark'],
    outOf: ['out of', 'max', 'maximum', 'max score', 'possible'],
    comment: ['comments', 'comment', 'feedback', 'notes', 'feedback for the team', 'written feedback', 'any feedback for the team', 'comments for the team'],
    round: ['round', 'stage', 'heat or final', 'session'],
    room: ['room']
  };
  function parseScore(v, max) {
    var t = clean(v).replace(/,/g, '.');
    if (!t || /^(n ?\/ ?a|na|-|none|absent|did not score|dns)$/i.test(t)) return { value: null, blank: true };
    var m = /^(-?\d+(?:\.\d+)?)\s*(?:\/|out of|of)\s*(\d+(?:\.\d+)?)$/i.exec(t);
    if (m) {
      var num = +m[1], den = +m[2];
      if (den > 0 && max && den !== max) return { value: num / den * max, scaled: true };
      if (den > 0 && !max) return { value: num, outOf: den };
      return { value: num };
    }
    m = /^(-?\d+(?:\.\d+)?)\s*(?:%|pts?|points?|marks?)?$/i.exec(t);
    if (m) return { value: +m[1] };
    return { value: null, bad: true };
  }
  function matchByName(name, list, keyFn) {
    var k = keyFn(name);
    if (!k) return null;
    var exact = list.filter(function (x) { return keyFn(x.name) === k; });
    if (exact.length === 1) return exact[0];
    // surname or first name only, if unique
    var parts = k.split(' ');
    if (parts.length === 1 && keyFn === personKey) {
      var part = list.filter(function (x) { var p = personKey(x.name).split(' '); return p.indexOf(k) >= 0; });
      if (part.length === 1) return part[0];
    }
    var cap = Math.max(1, Math.floor(k.length / 6));
    var best = null, bestD = cap + 1, tied = false;
    list.forEach(function (x) {
      var d = levenshtein(k, keyFn(x.name), cap);
      if (d < bestD) { bestD = d; best = x; tied = false; }
      else if (d === bestD) tied = true;
    });
    return best && !tied && bestD <= cap ? best : null;
  }
  function criterionColumns(headers, rubric, used) {
    var cols = {};
    headers.forEach(function (h, idx) {
      if (used[idx]) return;
      var hk = key(h.replace(/\(.*?\)/g, ' '));
      var hkFull = key(h);
      rubric.forEach(function (c) {
        if (cols[c.id] != null) return;
        var ck = key(c.name), cid = key(c.id);
        var first = ck.split(' ')[0];
        if (hk === ck || hk === cid || (ck.length >= 5 && (' ' + hkFull + ' ').indexOf(' ' + ck + ' ') >= 0) ||
            (first.length >= 5 && (' ' + hk + ' ').indexOf(' ' + first + ' ') === 0)) {
          cols[c.id] = idx;
        }
      });
    });
    return cols;
  }
  function roundOf(v) {
    var k = key(v);
    if (!k) return null;
    if (/semi/.test(k)) return 'heats';
    if (/final|grand/.test(k)) return 'final';
    return 'heats';
  }

  function importScores(text, ctx) {
    var teams = ctx.teams, judges = ctx.judges, rubric = ctx.rubric;
    var defaultRound = ctx.round || 'heats';
    var issues = [], entries = [];
    var parsed = parseDelimited(text);
    var rows = parsed.rows;
    if (!rows.length || rows.every(isBlankRow)) return { entries: [], issues: [{ level: 'error', message: 'The score file is empty.' }], layout: 'none' };
    var hi = -1, map = null;
    for (var i = 0; i < Math.min(rows.length, 12); i++) {
      if (isBlankRow(rows[i])) continue;
      var m = matchHeaders(rows[i], SCORE_FIELDS, SCORE_STRICT);
      // matrix: first cell blank or "Team", the other headings are judges' names
      var judgeHits = rows[i].slice(1).filter(function (h) { return clean(h) && matchByName(h, judges, personKey); }).length;
      var jcolIsName = m.judge != null && m.judge > 0 && clean(rows[i][m.judge]) !== '' && matchByName(rows[i][m.judge], judges, personKey) !== null;
      if ((m.judge == null || jcolIsName) && judgeHits >= 1 && judgeHits >= (rows[i].length - 1) / 2) { hi = i; map = { matrix: true }; break; }
      if (m.team != null || m.judge != null) { hi = i; map = m; break; }
    }
    if (hi < 0) return { entries: [], issues: [{ level: 'error', message: 'Could not find the headings. A score sheet needs a "Judge" column and a "Team" column, then either one column per criterion, a "Criterion" and "Score" column, or a "Total" column. Download the score template to see the layout.' }], layout: 'none' };
    var headers = rows[hi];
    var layout;
    var used = {};
    Object.keys(map).forEach(function (f) { if (typeof map[f] === 'number') used[map[f]] = true; });
    var critCols = map.matrix ? {} : criterionColumns(headers, rubric, used);
    if (map.matrix) layout = 'matrix';
    else if (map.criterion != null && map.score != null) layout = 'long';
    else if (Object.keys(critCols).length) layout = 'wide';
    else if (map.total != null || map.score != null) layout = 'total';
    else return { entries: [], issues: [{ level: 'error', message: 'Found judge and team columns but no scores: name the score columns after the criteria (' + rubric.map(function (c) { return c.name; }).join(', ') + '), or add a "Total" column.' }], layout: 'none' };
    if (layout === 'wide') {
      var missing = rubric.filter(function (c) { return critCols[c.id] == null; });
      if (missing.length) issues.push({ level: 'warn', message: 'No column for ' + listText(missing.map(function (c) { return '"' + c.name + '"'; })) + ', so teams are scored on the other criteria only.' });
    }
    var maxTotal = 0, weightSum = 0;
    rubric.forEach(function (c) { maxTotal += c.max; weightSum += c.weight; });
    var unknownJ = {}, unknownT = {}, matchedLoose = {};
    function findJudge(name, line) {
      var j = matchByName(name, judges, personKey);
      if (!j) { unknownJ[clean(name)] = (unknownJ[clean(name)] || []).concat([line]); return null; }
      if (personKey(j.name) !== personKey(name)) matchedLoose['j|' + clean(name)] = j.name;
      return j;
    }
    var withdrawnHit = {};
    function findTeam(name, line) {
      var t = matchByName(name, teams, teamKey);
      if (!t && ctx.withdrawn && ctx.withdrawn.length) {
        var w = matchByName(name, ctx.withdrawn, teamKey);
        if (w) { withdrawnHit[w.name] = (withdrawnHit[w.name] || 0) + 1; return null; }
      }
      if (!t) { unknownT[clean(name)] = (unknownT[clean(name)] || []).concat([line]); return null; }
      if (teamKey(t.name) !== teamKey(name)) matchedLoose['t|' + clean(name)] = t.name;
      return t;
    }
    function makeEntry(j, t, round, line, stamp) {
      return { judgeId: j.id, teamId: t.id, round: round, scores: {}, total: null, comment: '', line: line, stamp: stamp };
    }
    var longIdx = {};
    var matrixJudges = [];
    if (layout === 'matrix') headers.forEach(function (h, c) { matrixJudges.push(c > 0 && clean(h) ? findJudge(h, parsed.lines[hi]) : null); });
    for (var r = hi + 1; r < rows.length; r++) {
      var row = rows[r];
      if (isBlankRow(row)) continue;
      var line = parsed.lines[r];
      if (layout === 'matrix') {
        var tm = findTeam(row[0], line);
        if (!tm) continue;
        for (var c = 1; c < headers.length; c++) {
          var jm = matrixJudges[c];
          if (!jm) continue;
          var ps = parseScore(row[c], null);
          if (ps.blank) continue;
          if (ps.bad) { issues.push({ level: 'error', line: line, message: 'Row ' + line + ': "' + clean(row[c]) + '" from ' + jm.name + ' for ' + tm.name + ' is not a number, so it was left out.' }); continue; }
          var e = makeEntry(jm, tm, defaultRound, line, null);
          e.total = ps.value;
          if (ps.outOf) e.outOf = ps.outOf;
          entries.push(e);
        }
        continue;
      }
      var jn = map.judge != null ? row[map.judge] : '';
      var tn = map.team != null ? row[map.team] : '';
      if (!clean(jn) || !clean(tn)) { issues.push({ level: 'error', line: line, message: 'Row ' + line + ' is missing the ' + (!clean(jn) ? 'judge' : 'team') + ' name, so it was left out.' }); continue; }
      var J = findJudge(jn, line), T = findTeam(tn, line);
      if (!J || !T) continue;
      var round = map.round != null ? (roundOf(row[map.round]) || defaultRound) : defaultRound;
      var stamp = map.timestamp != null ? parseStamp(row[map.timestamp]) : null;
      var comment = map.comment != null ? clean(row[map.comment]) : '';
      if (layout === 'long') {
        var cname = clean(row[map.criterion]);
        var crit = matchByName(cname, rubric.map(function (x) { return { name: x.name, id: x.id }; }), key);
        if (!crit) crit = rubric.filter(function (x) { return key(x.id) === key(cname); })[0];
        if (!crit && /total|overall/.test(key(cname))) crit = { id: '__total' };
        var lk = J.id + '|' + T.id + '|' + round;
        var ent = longIdx[lk];
        if (!ent) { ent = makeEntry(J, T, round, line, stamp); longIdx[lk] = ent; entries.push(ent); }
        if (comment && ent.comment.indexOf(comment) < 0) ent.comment = ent.comment ? ent.comment + ' ' + comment : comment;
        if (!crit) { issues.push({ level: 'warn', line: line, message: 'Row ' + line + ': criterion "' + cname + '" is not in the rubric, so it was ignored.' }); continue; }
        var cmax = crit.id === '__total' ? maxTotal : rubric.filter(function (x) { return x.id === crit.id; })[0].max;
        var sv = parseScore(row[map.score], cmax);
        if (sv.blank) continue;
        if (sv.bad) { issues.push({ level: 'error', line: line, message: 'Row ' + line + ': "' + clean(row[map.score]) + '" is not a number, so it was left out.' }); continue; }
        if (crit.id === '__total') ent.total = sv.value; else ent.scores[crit.id] = sv.value;
        continue;
      }
      var e2 = makeEntry(J, T, round, line, stamp);
      e2.comment = comment;
      if (layout === 'wide') {
        rubric.forEach(function (cr) {
          if (critCols[cr.id] == null) return;
          var raw = row[critCols[cr.id]];
          var pv = parseScore(raw, cr.max);
          if (pv.blank) return;
          if (pv.bad) { issues.push({ level: 'error', line: line, message: 'Row ' + line + ': "' + clean(raw) + '" for ' + cr.name + ' is not a number, so that mark was left out.' }); return; }
          e2.scores[cr.id] = pv.value;
        });
        if (map.total != null && !Object.keys(e2.scores).length) {
          var pt = parseScore(row[map.total], maxTotal);
          if (!pt.blank && !pt.bad) e2.total = pt.value;
        }
      } else {
        var col = map.total != null ? map.total : map.score;
        var outOf = map.outOf != null ? parseScore(row[map.outOf], null).value : null;
        var pv2 = parseScore(row[col], outOf || null);
        if (pv2.blank) { issues.push({ level: 'warn', line: line, message: 'Row ' + line + ': no score from ' + J.name + ' for ' + T.name + '.' }); continue; }
        if (pv2.bad) { issues.push({ level: 'error', line: line, message: 'Row ' + line + ': "' + clean(row[col]) + '" is not a number, so it was left out.' }); continue; }
        e2.total = pv2.value;
        if (outOf) e2.outOf = outOf;
        else if (pv2.outOf) e2.outOf = pv2.outOf;
      }
      entries.push(e2);
    }
    Object.keys(unknownJ).forEach(function (n) { issues.push({ level: 'error', message: '"' + n + '" (row' + (unknownJ[n].length > 1 ? 's ' : ' ') + unknownJ[n].join(', ') + ') is not on the judges list, so ' + (unknownJ[n].length > 1 ? 'those rows were' : 'that row was') + ' left out. Fix the name or add the judge.' }); });
    Object.keys(withdrawnHit).forEach(function (n) { issues.push({ level: 'info', message: 'Marks for ' + n + ' were left out: the team has withdrawn.' }); });
    Object.keys(unknownT).forEach(function (n) { issues.push({ level: 'error', message: '"' + n + '" (row' + (unknownT[n].length > 1 ? 's ' : ' ') + unknownT[n].join(', ') + ') does not match any team, so ' + (unknownT[n].length > 1 ? 'those rows were' : 'that row was') + ' left out.' }); });
    Object.keys(matchedLoose).forEach(function (k) { issues.push({ level: 'info', message: 'Read "' + k.slice(2) + '" as ' + matchedLoose[k] + '.' }); });
    return { entries: entries, issues: issues, layout: layout, rowsRead: rows.length - hi - 1 };
  }

  // Turn every entry into a percentage, drop duplicates and out-of-range marks,
  // and compare what came in with what the draw expected.
  function checkScores(entries, ctx) {
    var rubric = ctx.rubric, issues = [];
    var tById = {}, jById = {};
    ctx.teams.forEach(function (t) { tById[t.id] = t; });
    ctx.judges.forEach(function (j) { jById[j.id] = j; });
    var maxTotal = 0, weightSum = 0;
    rubric.forEach(function (c) { maxTotal += c.max; weightSum += c.weight; });
    var conf = {};
    (ctx.conflicts || []).forEach(function (c) { if (!c.dismissed) conf[c.judgeId + '|' + c.teamId] = c; });
    var expected = ctx.expected || {};
    var latest = {}, order = [];
    entries.forEach(function (e, idx) {
      var k = e.judgeId + '|' + e.teamId + '|' + e.round;
      if (!latest[k]) { latest[k] = { e: e, idx: idx, all: [e] }; order.push(k); return; }
      var cur = latest[k];
      cur.all.push(e);
      var newer = (e.stamp != null && cur.e.stamp != null) ? e.stamp >= cur.e.stamp : true;
      if (newer) { cur.e = e; cur.idx = idx; }
    });
    var out = [];
    order.forEach(function (k) {
      var rec = latest[k], e = rec.e;
      var J = jById[e.judgeId], T = tById[e.teamId];
      if (rec.all.length > 1) issues.push({ level: 'info', message: J.name + ' sent ' + rec.all.length + ' score sheets for ' + T.name + (e.round === 'final' ? ' in the final' : '') + '; kept the ' + (rec.all.every(function (x) { return x.stamp != null; }) ? 'latest' : 'last') + ' (row ' + e.line + ').' });
      var pct = null, wsum = 0, acc = 0, used = [], dropped = [];
      var scores = {};
      rubric.forEach(function (c) {
        if (e.scores[c.id] == null) return;
        var v = e.scores[c.id];
        if (v < 0 || v > c.max) { dropped.push(c.name + ' (' + fmtNum(v) + ' is outside 0 to ' + c.max + ')'); return; }
        scores[c.id] = v;
        acc += c.weight * v / c.max;
        wsum += c.weight;
        used.push(c.id);
      });
      if (dropped.length) issues.push({ level: 'error', line: e.line, message: J.name + ' for ' + T.name + ': ' + listText(dropped) + ' left out.' });
      if (used.length) {
        pct = wsum > 0 ? acc / wsum * 100 : null;
        var gaps = rubric.filter(function (c) { return c.weight > 0 && used.indexOf(c.id) < 0; });
        if (gaps.length && !dropped.length && Object.keys(e.scores).length) issues.push({ level: 'warn', line: e.line, message: J.name + ' left ' + listText(gaps.map(function (c) { return c.name; })) + ' blank for ' + T.name + '; scored on the rest.' });
      } else if (e.total != null) {
        var outOf = e.outOf || (e.total <= maxTotal ? maxTotal : 100);
        if (e.total < 0 || e.total > outOf) { issues.push({ level: 'error', line: e.line, message: J.name + ' for ' + T.name + ': total ' + fmtNum(e.total) + ' is outside 0 to ' + outOf + ', so it was left out.' }); return; }
        pct = e.total / outOf * 100;
      }
      if (pct == null) { issues.push({ level: 'warn', line: e.line, message: J.name + ' sent no usable marks for ' + T.name + '.' }); return; }
      var c = conf[e.judgeId + '|' + e.teamId];
      var excluded = false;
      if (c) {
        excluded = ctx.excludeConflicted !== false;
        issues.push({ level: 'warn', message: J.name + ' scored ' + T.name + ' despite a conflict of interest (' + c.reasons[0] + ')' + (excluded ? '; that score is left out.' : '; it counts because you chose to keep such scores.') });
      }
      var exp = expected[e.round];
      if (exp && Object.keys(exp).length && !exp[e.judgeId + '|' + e.teamId]) issues.push({ level: 'info', message: J.name + ' scored ' + T.name + (e.round === 'final' ? ' in the final' : '') + ' but was not on that panel in the draw (a swap on the day?). The score is used.' });
      out.push({ judgeId: e.judgeId, teamId: e.teamId, round: e.round, scores: scores, total: e.total, pct: pct, comment: e.comment, line: e.line, excluded: excluded });
    });
    // missing sheets
    var missing = [];
    Object.keys(expected).forEach(function (round) {
      Object.keys(expected[round]).forEach(function (k) {
        var have = out.some(function (x) { return x.round === round && x.judgeId + '|' + x.teamId === k; });
        if (!have) missing.push({ round: round, judgeId: k.split('|')[0], teamId: k.split('|')[1], info: expected[round][k] });
      });
    });
    return { scored: out, issues: issues, missing: missing };
  }
  function fmtNum(v) { return Math.round(v * 100) / 100 + ''; }

  // ------------------------------------------------------------------
  // Fair results: raw averages, per-judge standardising, a judge-tendency
  // model and judges' rankings, side by side.
  // ------------------------------------------------------------------
  var METHODS = {
    adjusted: 'Allowing for tough and lenient judges',
    raw: 'Plain average of the judges\u2019 marks',
    z: 'Each judge\u2019s marks standardised',
    ranks: 'Judges\u2019 rankings (Borda)'
  };
  function computeResults(scored, ctx) {
    var round = ctx.round || 'heats';
    var lam = ctx.shrink != null ? ctx.shrink : 2;
    var teams = ctx.teams, judges = ctx.judges, rubric = ctx.rubric;
    var data = scored.filter(function (x) { return x.round === round && !x.excluded; });
    data = data.slice().sort(function (a, b) { return a.judgeId < b.judgeId ? -1 : a.judgeId > b.judgeId ? 1 : (a.teamId < b.teamId ? -1 : a.teamId > b.teamId ? 1 : 0); });
    var tIdx = {}, jIdx = {};
    var tList = [], jList = [];
    teams.forEach(function (t) { if (data.some(function (d) { return d.teamId === t.id; })) { tIdx[t.id] = tList.length; tList.push(t); } });
    judges.forEach(function (j) { if (data.some(function (d) { return d.judgeId === j.id; })) { jIdx[j.id] = jList.length; jList.push(j); } });
    var nT = tList.length, nJ = jList.length, N = data.length;
    var res = { round: round, n: N, teams: [], judges: [], sigma: 0, components: [], outliers: [], methods: {} };
    if (!N) return res;
    var y = data.map(function (d) { return d.pct; });
    var ti = data.map(function (d) { return tIdx[d.teamId]; });
    var ji = data.map(function (d) { return jIdx[d.judgeId]; });
    var i, t, j;
    var nTeam = [], nJudge = [];
    for (t = 0; t < nT; t++) nTeam.push(0);
    for (j = 0; j < nJ; j++) nJudge.push(0);
    for (i = 0; i < N; i++) { nTeam[ti[i]]++; nJudge[ji[i]]++; }
    // raw
    var rawSum = [];
    for (t = 0; t < nT; t++) rawSum.push(0);
    for (i = 0; i < N; i++) rawSum[ti[i]] += y[i];
    var raw = rawSum.map(function (s, t2) { return s / nTeam[t2]; });
    // judge means and spreads
    var jSum = [], jSq = [];
    for (j = 0; j < nJ; j++) { jSum.push(0); jSq.push(0); }
    for (i = 0; i < N; i++) jSum[ji[i]] += y[i];
    var jMean = jSum.map(function (s, j2) { return s / nJudge[j2]; });
    for (i = 0; i < N; i++) { var dv = y[i] - jMean[ji[i]]; jSq[ji[i]] += dv * dv; }
    var jSd = jSq.map(function (s, j2) { return nJudge[j2] > 1 ? Math.sqrt(s / (nJudge[j2] - 1)) : 0; });
    var all = 0;
    for (i = 0; i < N; i++) all += y[i];
    var grand = all / N;
    var allSq = 0;
    for (i = 0; i < N; i++) allSq += (y[i] - grand) * (y[i] - grand);
    var grandSd = N > 1 ? Math.sqrt(allSq / (N - 1)) : 0;
    // z
    var zSum = [];
    for (t = 0; t < nT; t++) zSum.push(0);
    for (i = 0; i < N; i++) {
      var sd = jSd[ji[i]];
      var z = sd > 1e-9 ? (y[i] - jMean[ji[i]]) / sd : 0;
      zSum[ti[i]] += z;
    }
    var zScore = zSum.map(function (s, t2) { return grand + (s / nTeam[t2]) * grandSd; });
    // adjusted: y = a_t + b_j + e, with a ridge penalty lam * b_j^2
    var a = raw.slice(), b = [];
    for (j = 0; j < nJ; j++) b.push(0);
    var iter = 0;
    for (iter = 0; iter < 5000; iter++) {
      var aS = [];
      for (t = 0; t < nT; t++) aS.push(0);
      for (i = 0; i < N; i++) aS[ti[i]] += y[i] - b[ji[i]];
      for (t = 0; t < nT; t++) a[t] = aS[t] / nTeam[t];
      var bS = [];
      for (j = 0; j < nJ; j++) bS.push(0);
      for (i = 0; i < N; i++) bS[ji[i]] += y[i] - a[ti[i]];
      var change = 0;
      for (j = 0; j < nJ; j++) {
        var nb = bS[j] / (nJudge[j] + lam);
        var dd = Math.abs(nb - b[j]);
        if (dd > change) change = dd;
        b[j] = nb;
      }
      if (change < 1e-10) break;
    }
    var rss = 0;
    var resid = [];
    for (i = 0; i < N; i++) { var e = y[i] - a[ti[i]] - b[ji[i]]; resid.push(e); rss += e * e; }
    var df = N - nT - nJ + 1;
    var sigma = df > 0 ? Math.sqrt(rss / df) : grandSd;
    if (!(sigma > 0)) sigma = grandSd > 0 ? grandSd : 1;
    res.sigma = sigma;
    res.iterations = iter;
    // ranks (Borda): each judge's order of the teams they heard, as a percentile
    var rkSum = [];
    for (t = 0; t < nT; t++) rkSum.push(0);
    for (j = 0; j < nJ; j++) {
      var mine = [];
      for (i = 0; i < N; i++) if (ji[i] === j) mine.push(i);
      var n = mine.length;
      mine.forEach(function (ii) {
        var above = 0, same = 0;
        mine.forEach(function (kk) { if (y[kk] > y[ii]) above++; else if (y[kk] === y[ii]) same++; });
        var rank = above + (same + 1) / 2;
        var pctl = n > 1 ? (n - rank) / (n - 1) * 100 : 50;
        rkSum[ti[ii]] += pctl;
      });
    }
    var ranks = rkSum.map(function (s, t2) { return s / nTeam[t2]; });
    // components of the judge-team graph
    var parent = [];
    for (i = 0; i < nT + nJ; i++) parent.push(i);
    function find(x) { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; }
    for (i = 0; i < N; i++) { var ra = find(ti[i]), rb = find(nT + ji[i]); if (ra !== rb) parent[ra] = rb; }
    var compOf = {}, comps = [];
    for (t = 0; t < nT; t++) { var rt = find(t); if (compOf[rt] == null) { compOf[rt] = comps.length; comps.push([]); } comps[compOf[rt]].push(tList[t].id); }
    res.components = comps;
    // criteria means per team (marks on each criterion's own scale)
    var critMeans = tList.map(function () { return {}; });
    rubric.forEach(function (c) {
      var s = [], n2 = [];
      for (t = 0; t < nT; t++) { s.push(0); n2.push(0); }
      data.forEach(function (d) { if (d.scores[c.id] != null) { s[tIdx[d.teamId]] += d.scores[c.id]; n2[tIdx[d.teamId]]++; } });
      for (t = 0; t < nT; t++) critMeans[t][c.id] = n2[t] ? s[t] / n2[t] : null;
    });
    for (t = 0; t < nT; t++) {
      var judgesHere = [];
      for (i = 0; i < N; i++) if (ti[i] === t) judgesHere.push({ judgeId: jList[ji[i]].id, pct: y[i], severity: b[ji[i]], comment: data[i].comment, scores: data[i].scores });
      res.teams.push({
        teamId: tList[t].id, name: tList[t].name, n: nTeam[t], raw: raw[t], z: zScore[t], adjusted: a[t], ranks: ranks[t],
        se: sigma / Math.sqrt(nTeam[t]), shift: a[t] - raw[t], judges: judgesHere, criteria: critMeans[t], component: compOf[find(t)]
      });
    }
    for (j = 0; j < nJ; j++) {
      var half = 1.96 * sigma / Math.sqrt(nJudge[j] + lam);
      res.judges.push({ judgeId: jList[j].id, name: jList[j].name, n: nJudge[j], mean: jMean[j], sd: jSd[j], severity: b[j], lo: b[j] - half, hi: b[j] + half });
    }
    // A sheet far from what the team's other judges (and this judge's usual pattern) suggest:
    // compared leave-one-out, so one wild sheet cannot hide by dragging its team's score with it.
    for (i = 0; i < N; i++) {
      var nt = nTeam[ti[i]];
      if (nt < 3) continue;
      var others = 0;
      for (var k3 = 0; k3 < N; k3++) if (k3 !== i && ti[k3] === ti[i]) others += y[k3] - b[ji[k3]];
      var expect = others / (nt - 1) + b[ji[i]];
      var loo = y[i] - expect;
      var limit = 2.5 * sigma * Math.sqrt(1 + 1 / (nt - 1));
      if (Math.abs(loo) > limit) res.outliers.push({ judgeId: jList[ji[i]].id, teamId: tList[ti[i]].id, pct: y[i], expected: expect, resid: loo, limit: limit, line: data[i].line });
    }
    // One wild sheet makes the team's other sheets look odd too: keep only the furthest out per team.
    res.outliers = res.outliers.filter(function (o) {
      return !res.outliers.some(function (q) { return q.teamId === o.teamId && Math.abs(q.resid) > Math.abs(o.resid); });
    });
    res.grand = grand;
    res.grandSd = grandSd;
    return res;
  }

  function rankBy(res, method, tieBreak) {
    var list = res.teams.slice();
    list.sort(function (p, q) {
      var d = q[method] - p[method];
      if (Math.abs(d) > 1e-9) return d;
      if (tieBreak && p.criteria[tieBreak] != null && q.criteria[tieBreak] != null) {
        var d2 = q.criteria[tieBreak] - p.criteria[tieBreak];
        if (Math.abs(d2) > 1e-9) return d2;
      }
      var d3 = q.raw - p.raw;
      if (Math.abs(d3) > 1e-9) return d3;
      return p.name < q.name ? -1 : p.name > q.name ? 1 : 0;
    });
    return list;
  }

  // Who goes through, and how sure we can be.
  function decideAdvance(res, ctx) {
    var method = ctx.method || 'adjusted';
    var adv = ctx.advance || { mode: 'overall', count: 4, perRoom: 1 };
    var roomOf = ctx.roomOf || {};
    var ranked = rankBy(res, method, ctx.tieBreak);
    var through = [];
    var reasons = {};
    if (adv.mode === 'per-room') {
      var rooms = {};
      var roomOrder = [];
      ranked.forEach(function (t) { var r = roomOf[t.teamId] || '?'; if (!rooms[r]) { rooms[r] = []; roomOrder.push(r); } rooms[r].push(t); });
      roomOrder.sort();
      roomOrder.forEach(function (r) { rooms[r].slice(0, adv.perRoom).forEach(function (t, i) { through.push(t.teamId); reasons[t.teamId] = (i === 0 ? 'Top' : 'Place ' + (i + 1)) + ' in ' + r; }); });
      var wild = Math.max(0, adv.count - through.length);
      ranked.forEach(function (t) { if (wild > 0 && through.indexOf(t.teamId) < 0) { through.push(t.teamId); reasons[t.teamId] = 'Best of the rest (wildcard)'; wild--; } });
    } else {
      ranked.slice(0, adv.count).forEach(function (t, i) { through.push(t.teamId); reasons[t.teamId] = 'Place ' + (i + 1) + ' overall'; });
    }
    var byId = {};
    res.teams.forEach(function (t) { byId[t.teamId] = t; });
    // Close calls: the last team through against the first left out.
    var closeCalls = [];
    var inT = ranked.filter(function (t) { return through.indexOf(t.teamId) >= 0; });
    var outT = ranked.filter(function (t) { return through.indexOf(t.teamId) < 0; });
    if (inT.length && outT.length) {
      var last = inT[inT.length - 1], first = outT[0];
      if (adv.mode === 'per-room') {
        last = inT.slice().sort(function (p, q) { return p[method] - q[method]; })[0];
      }
      var gap = last[method] - first[method];
      var noise = Math.sqrt(last.se * last.se + first.se * first.se);
      if (method === 'ranks') noise = noise / Math.max(1e-9, res.grandSd) * 28.9;
      var tied = Math.abs(gap) < 1e-9;
      var resolvedBy = '';
      if (tied) {
        var tb = ctx.tieBreak;
        if (tb && last.criteria[tb] != null && first.criteria[tb] != null && Math.abs(last.criteria[tb] - first.criteria[tb]) > 1e-9) resolvedBy = 'tieBreak';
        else if (Math.abs(last.raw - first.raw) > 1e-9) resolvedBy = 'raw';
        else resolvedBy = 'name';
      }
      if (gap < noise) closeCalls.push({ inId: last.teamId, outId: first.teamId, gap: gap, noise: noise, tied: tied, resolvedBy: resolvedBy });
    }
    // Which teams go through under some methods but not others?
    var under = {};
    Object.keys(METHODS).forEach(function (m) {
      var c2 = {}; Object.keys(ctx).forEach(function (k) { c2[k] = ctx[k]; }); c2.method = m;
      under[m] = m === method ? through : decideAdvanceSimple(res, c2);
    });
    var disputed = [];
    res.teams.forEach(function (t) {
      var yes = Object.keys(METHODS).filter(function (m) { return under[m].indexOf(t.teamId) >= 0; });
      if (yes.length && yes.length < Object.keys(METHODS).length) disputed.push({ teamId: t.teamId, under: yes });
    });
    return { method: method, ranked: ranked.map(function (t) { return t.teamId; }), through: through, reasons: reasons, closeCalls: closeCalls, under: under, disputed: disputed };
  }
  function decideAdvanceSimple(res, ctx) {
    var adv = ctx.advance || { mode: 'overall', count: 4, perRoom: 1 };
    var ranked = rankBy(res, ctx.method, ctx.tieBreak);
    if (adv.mode !== 'per-room') return ranked.slice(0, adv.count).map(function (t) { return t.teamId; });
    var roomOf = ctx.roomOf || {};
    var rooms = {}, roomOrder = [], through = [];
    ranked.forEach(function (t) { var r = roomOf[t.teamId] || '?'; if (!rooms[r]) { rooms[r] = []; roomOrder.push(r); } rooms[r].push(t); });
    roomOrder.sort();
    roomOrder.forEach(function (r) { rooms[r].slice(0, adv.perRoom).forEach(function (t) { through.push(t.teamId); }); });
    var wild = Math.max(0, adv.count - through.length);
    ranked.forEach(function (t) { if (wild > 0 && through.indexOf(t.teamId) < 0) { through.push(t.teamId); wild--; } });
    return through;
  }

  // How sure can we be? Re-run the judging: keep every team's fitted strength and every judge's
  // tendency, give each sheet fresh noise of the size seen on the day, and see who goes through.
  // Normals are sums of twelve seeded uniforms, so JavaScript and Python agree exactly.
  function normal12(rng) {
    var sum = 0;
    for (var i = 0; i < 12; i++) sum += rng() / 4294967296;
    return sum - 6;
  }
  function advanceChances(res, ctx, runs, seed) {
    runs = runs || 200;
    var out = { runs: runs, through: {}, first: {}, sigma: res.sigma };
    if (!res || !res.n) return out;
    var rng = makeRng((seed == null ? 1 : seed) >>> 0);
    var pairs = [];
    res.teams.forEach(function (t) {
      out.through[t.teamId] = 0;
      out.first[t.teamId] = 0;
      t.judges.forEach(function (x) { pairs.push({ judgeId: x.judgeId, teamId: t.teamId, fit: t.adjusted + x.severity }); });
    });
    var rctx = { teams: ctx.teams, judges: ctx.judges, rubric: [], shrink: ctx.shrink, round: res.round };
    var dctx = { method: ctx.method || 'adjusted', advance: ctx.advance, roomOf: ctx.roomOf || {}, tieBreak: '' };
    for (var run = 0; run < runs; run++) {
      var scored = pairs.map(function (p) { return { judgeId: p.judgeId, teamId: p.teamId, round: res.round, scores: {}, pct: p.fit + res.sigma * normal12(rng), excluded: false }; });
      var r2 = computeResults(scored, rctx);
      decideAdvanceSimple(r2, dctx).forEach(function (id) { out.through[id]++; });
      out.first[rankBy(r2, dctx.method, '')[0].teamId]++;
    }
    return out;
  }

  // ------------------------------------------------------------------
  // Across rounds: a series of practice rounds or a league, combined
  // ------------------------------------------------------------------
  // Each project is one round. Teams and judges are matched by name across rounds. Every heat
  // sheet is fitted as team strength + judge tendency + round difficulty, so a judge who sits in
  // several rounds is measured once, and a harder case in one round counts against nobody.
  function seriesResults(projects, opts) {
    opts = opts || {};
    var lam = opts.shrink != null ? opts.shrink : 2;
    var rounds = [], data = [];
    var teamNames = {}, teamOrder = [], judgeNames = {}, judgeOrder = [];
    projects.forEach(function (p, r) {
      var st = runAll(p);
      var tb = {}, jb = {};
      st.teams.forEach(function (t) { tb[t.id] = t; });
      st.judges.forEach(function (j) { jb[j.id] = j; });
      var n = 0;
      (st.scored || []).forEach(function (x) {
        if (x.excluded || x.round !== 'heats') return;
        var tk = teamKey(tb[x.teamId].name), jk = personKey(jb[x.judgeId].name);
        if (teamNames[tk] == null) teamOrder.push(tk);
        teamNames[tk] = tb[x.teamId].name;
        if (judgeNames[jk] == null) judgeOrder.push(jk);
        judgeNames[jk] = jb[x.judgeId].name;
        data.push({ r: r, t: tk, j: jk, y: x.pct });
        n++;
      });
      rounds.push({ index: r, label: clean(st.format.eventName) + (st.format.date ? ', ' + longDate(st.format.date) : ''), sheets: n, teams: st.teams.length, judges: st.judges.length });
    });
    var out = { rounds: rounds, teams: [], judges: [], sigma: 0, problems: [], n: data.length };
    if (!data.length) { out.problems.push('None of these rounds has heat score sheets yet.'); return out; }
    var tIdx = {}, jIdx = {};
    teamOrder.forEach(function (k, i) { tIdx[k] = i; });
    judgeOrder.forEach(function (k, i) { jIdx[k] = i; });
    var nT = teamOrder.length, nJ = judgeOrder.length, nR = projects.length, N = data.length;
    var ti = data.map(function (d) { return tIdx[d.t]; }), ji = data.map(function (d) { return jIdx[d.j]; }), ri = data.map(function (d) { return d.r; }), y = data.map(function (d) { return d.y; });
    var nTeam = [], nJudge = [], nRound = [], a = [], b = [], c = [];
    var i, t, j, r;
    for (t = 0; t < nT; t++) { nTeam.push(0); a.push(0); }
    for (j = 0; j < nJ; j++) { nJudge.push(0); b.push(0); }
    for (r = 0; r < nR; r++) { nRound.push(0); c.push(0); }
    for (i = 0; i < N; i++) { nTeam[ti[i]]++; nJudge[ji[i]]++; nRound[ri[i]]++; }
    var first = -1;
    for (r = 0; r < nR; r++) if (nRound[r] && first < 0) first = r;
    var iter;
    for (iter = 0; iter < 5000; iter++) {
      var change = 0, sA = [], sB = [], sC = [];
      for (t = 0; t < nT; t++) sA.push(0);
      for (i = 0; i < N; i++) sA[ti[i]] += y[i] - b[ji[i]] - c[ri[i]];
      for (t = 0; t < nT; t++) { var na = sA[t] / nTeam[t]; if (Math.abs(na - a[t]) > change) change = Math.abs(na - a[t]); a[t] = na; }
      for (j = 0; j < nJ; j++) sB.push(0);
      for (i = 0; i < N; i++) sB[ji[i]] += y[i] - a[ti[i]] - c[ri[i]];
      for (j = 0; j < nJ; j++) { var nb = sB[j] / (nJudge[j] + lam); if (Math.abs(nb - b[j]) > change) change = Math.abs(nb - b[j]); b[j] = nb; }
      for (r = 0; r < nR; r++) sC.push(0);
      for (i = 0; i < N; i++) sC[ri[i]] += y[i] - a[ti[i]] - b[ji[i]];
      for (r = 0; r < nR; r++) {
        if (r === first || !nRound[r]) continue;
        var nc = sC[r] / nRound[r];
        if (Math.abs(nc - c[r]) > change) change = Math.abs(nc - c[r]);
        c[r] = nc;
      }
      if (change < 1e-10) break;
    }
    var rss = 0;
    for (i = 0; i < N; i++) { var e = y[i] - a[ti[i]] - b[ji[i]] - c[ri[i]]; rss += e * e; }
    var used = 0;
    for (r = 0; r < nR; r++) if (nRound[r]) used++;
    var df = N - nT - nJ - (used - 1) + 1;
    var sigma = df > 0 ? Math.sqrt(rss / df) : 0;
    if (!(sigma > 0)) sigma = 1;
    out.sigma = sigma;
    out.iterations = iter;
    // rounds linked through shared teams or judges?
    var parent = [];
    for (r = 0; r < nR; r++) parent.push(r);
    function find(x) { while (parent[x] !== x) x = parent[x]; return x; }
    var seenT = {}, seenJ = {};
    for (i = 0; i < N; i++) {
      [['t' + ti[i], seenT], ['j' + ji[i], seenJ]].forEach(function (pair) {
        var k = pair[0], m = pair[1];
        if (m[k] == null) m[k] = ri[i];
        else { var x = find(m[k]), z = find(ri[i]); if (x !== z) parent[x] = z; }
      });
    }
    var roots = {};
    for (r = 0; r < nR; r++) if (nRound[r]) roots[find(r)] = true;
    if (Object.keys(roots).length > 1) out.problems.push('Some rounds share no team and no judge with the others, so how hard each round was cannot be told apart from how strong its teams were. Their scores are compared as they stand.');
    rounds.forEach(function (rd, rr) { rd.difficulty = nRound[rr] ? 0 - c[rr] : null; });
    for (t = 0; t < nT; t++) {
      var per = {};
      for (i = 0; i < N; i++) if (ti[i] === t) {
        var key2 = String(ri[i]);
        if (!per[key2]) per[key2] = { sum: 0, raw: 0, n: 0 };
        per[key2].sum += y[i] - b[ji[i]] - c[ri[i]];
        per[key2].raw += y[i];
        per[key2].n++;
      }
      var byRound = [], plainSum = 0, played = 0;
      for (r = 0; r < nR; r++) {
        var pr = per[String(r)];
        byRound.push(pr ? { score: pr.sum / pr.n, plain: pr.raw / pr.n, n: pr.n } : null);
        if (pr) { plainSum += pr.raw / pr.n; played++; }
      }
      out.teams.push({ key: teamOrder[t], name: teamNames[teamOrder[t]], strength: a[t], se: sigma / Math.sqrt(nTeam[t]), n: nTeam[t], roundsPlayed: played, byRound: byRound, plain: plainSum / played });
    }
    out.teams.sort(function (p, q) { var d = q.strength - p.strength; if (Math.abs(d) > 1e-9) return d; return p.name < q.name ? -1 : p.name > q.name ? 1 : 0; });
    for (j = 0; j < nJ; j++) {
      var rs = [];
      for (i = 0; i < N; i++) if (ji[i] === j && rs.indexOf(ri[i]) < 0) rs.push(ri[i]);
      var half = 1.96 * sigma / Math.sqrt(nJudge[j] + lam);
      out.judges.push({ key: judgeOrder[j], name: judgeNames[judgeOrder[j]], tendency: b[j], lo: b[j] - half, hi: b[j] + half, n: nJudge[j], rounds: rs.length });
    }
    out.judges.sort(function (p, q) { return p.tendency - q.tendency || (p.name < q.name ? -1 : p.name > q.name ? 1 : 0); });
    var top = opts.top || 0;
    if (top > 0 && out.teams.length > top) {
      var lastIn = out.teams[top - 1], firstOut = out.teams[top];
      var gap = lastIn.strength - firstOut.strength, noise = Math.sqrt(lastIn.se * lastIn.se + firstOut.se * firstOut.se);
      out.cut = { top: top, inName: lastIn.name, outName: firstOut.name, gap: gap, noise: noise, close: gap < noise };
      // what the plain average of each team's round averages would have picked
      var byPlain = out.teams.slice().sort(function (p, q) { var d2 = q.plain - p.plain; if (Math.abs(d2) > 1e-9) return d2; return p.name < q.name ? -1 : p.name > q.name ? 1 : 0; });
      var fitTop = out.teams.slice(0, top).map(function (x) { return x.name; }), plainTop = byPlain.slice(0, top).map(function (x) { return x.name; });
      out.cut.plainIn = plainTop.filter(function (n) { return fitTop.indexOf(n) < 0; });
      out.cut.plainOut = fitTop.filter(function (n) { return plainTop.indexOf(n) < 0; });
    }
    return out;
  }
  function seriesCSV(series) {
    var rows = [['Place', 'Team', 'Rounds played', 'Sheets', 'Strength across rounds', 'Typical noise (+/-)'].concat(series.rounds.map(function (r) { return 'Round ' + (r.index + 1) + ': ' + r.label; }))];
    series.teams.forEach(function (t, i) {
      rows.push([i + 1, t.name, t.roundsPlayed, t.n, round1(t.strength), round1(t.se)].concat(t.byRound.map(function (x) { return x ? round1(x.score) : ''; })));
    });
    return toCSV(rows);
  }

  // Why a team's adjusted score differs from its plain average, in words.
  function explainTeam(teamRes, res, judgesById) {
    var parts = teamRes.judges.map(function (x) { return (judgesById[x.judgeId] ? judgesById[x.judgeId].name : x.judgeId) + ' ' + signed1(x.severity); });
    var avgSev = 0;
    teamRes.judges.forEach(function (x) { avgSev += x.severity; });
    avgSev = teamRes.judges.length ? avgSev / teamRes.judges.length : 0;
    var dir = avgSev < -0.05 ? 'tougher' : avgSev > 0.05 ? 'more generous' : 'about as generous';
    var s = 'Plain average ' + fmt1(teamRes.raw) + ' from ' + plural(teamRes.n, 'judge') + '. ';
    if (dir === 'about as generous') s += 'Its judges marked about as generously as the field (' + parts.join(', ') + '), so the fair score is the same: ' + fmt1(teamRes.adjusted) + '.';
    else s += 'Its judges were on average ' + fmt1(Math.abs(avgSev)) + ' points ' + dir + ' than the field (' + parts.join(', ') + '), so its fair score is ' + fmt1(teamRes.adjusted) + '.';
    return s;
  }

  // ------------------------------------------------------------------
  // Files to take away
  // ------------------------------------------------------------------
  function csvCell(v) {
    if (v == null) return '';
    var s = typeof v === 'number' ? String(v) : String(v);
    if (typeof v !== 'number' && /^[=+@\t\r]/.test(s)) s = "'" + s;
    if (typeof v !== 'number' && /^-/.test(s) && !/^-\d+(\.\d+)?$/.test(s)) s = "'" + s;
    if (/[",\r\n]/.test(s) || /^\s|\s$/.test(s)) s = '"' + s.replace(/"/g, '""') + '"';
    return s;
  }
  function toCSV(rows) { return rows.map(function (r) { return r.map(csvCell).join(','); }).join('\r\n') + '\r\n'; }

  function icsEscape(s) { return String(s == null ? '' : s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n'); }
  function icsFold(line) {
    // fold at 75 octets (counting UTF-8 bytes), continuation lines start with a space
    var out = [], cur = '', bytes = 0;
    for (var i = 0; i < line.length; i++) {
      var ch = line.charAt(i);
      var code = line.charCodeAt(i);
      if (code >= 0xD800 && code <= 0xDBFF && i + 1 < line.length) { ch += line.charAt(i + 1); i++; }
      var b = utf8Len(ch);
      if (bytes + b > (out.length ? 74 : 75)) { out.push(cur); cur = ''; bytes = 0; }
      cur += ch; bytes += b;
    }
    out.push(cur);
    return out.join('\r\n ');
  }
  function utf8Len(ch) {
    var c = ch.codePointAt(0);
    return c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
  }
  function icsTime(dateIso, mins) {
    return dateIso.replace(/-/g, '') + 'T' + fmtClock(mins).replace(':', '') + '00';
  }
  function makeICS(events, opts) {
    opts = opts || {};
    var stamp = opts.stamp || '20260101T000000Z';
    var lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Fair hearing//Competition day//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH'];
    if (opts.name) lines.push('X-WR-CALNAME:' + icsEscape(opts.name));
    events.forEach(function (ev) {
      lines.push('BEGIN:VEVENT');
      lines.push('UID:' + ev.uid);
      lines.push('DTSTAMP:' + stamp);
      lines.push('DTSTART:' + icsTime(ev.date, ev.start));
      lines.push('DTEND:' + icsTime(ev.date, ev.end));
      lines.push('SUMMARY:' + icsEscape(ev.summary));
      if (ev.location) lines.push('LOCATION:' + icsEscape(ev.location));
      if (ev.description) lines.push('DESCRIPTION:' + icsEscape(ev.description));
      lines.push('END:VEVENT');
    });
    lines.push('END:VCALENDAR');
    return lines.map(icsFold).join('\r\n') + '\r\n';
  }

  // ------------------------------------------------------------------
  // The whole pipeline, from a saved project to everything the app shows
  // ------------------------------------------------------------------
  function emptyProject() {
    return { app: 'fair-hearing', version: VERSION, format: defaultFormat(), sources: { teams: '', judges: '', scores: [], teamsColumns: {}, judgesColumns: {} }, conflicts: { add: [], dismiss: [] }, draw: null, final: { panel: [], finalists: null }, dayOf: { withdrawn: [], judges: [] }, savedAt: '' };
  }
  function runAll(project) {
    var p = project || emptyProject();
    var format = normaliseFormat(p.format);
    var out = { format: format, issues: { teams: [], judges: [], conflicts: [], scores: [], draw: [] } };
    var ti = p.sources.teams ? importTeams(p.sources.teams, { teamSize: format.teamSize, columns: p.sources.teamsColumns }) : { teams: [], issues: [], columns: {}, headers: [] };
    var ji = p.sources.judges ? importJudges(p.sources.judges, { columns: p.sources.judgesColumns }) : { judges: [], issues: [], columns: {}, headers: [] };
    out.teams = ti.teams; out.issues.teams = ti.issues; out.teamLayout = ti.layout;
    out.teamColumns = { columns: ti.columns || {}, headers: ti.headers || [] };
    out.judges = ji.judges; out.issues.judges = ji.issues;
    out.judgeColumns = { columns: ji.columns || {}, headers: ji.headers || [] };
    var day = applyDayOf(out.teams, out.judges, p.dayOf);
    out.teams = day.teams; out.withdrawn = day.withdrawn; out.judges = day.judges;
    var cf = findConflicts(out.teams, out.judges, { sameInstitution: format.sameInstitutionConflict, manual: p.conflicts });
    out.conflicts = cf.conflicts; out.issues.conflicts = cf.issues;
    out.draw = p.draw || null;
    out.drawInfo = out.draw ? describeDraw(out.draw, out.teams, out.judges, out.conflicts, format) : null;
    var usable = out.draw && out.drawInfo && !out.drawInfo.stale;
    out.schedule = usable ? heatSchedule(out.draw, out.teams, out.judges, format) : null;
    var roomOf = {};
    if (out.schedule) Object.keys(out.schedule.byTeam).forEach(function (tid) { roomOf[tid] = out.schedule.byTeam[tid].room; });
    out.roomOf = roomOf;
    // scores
    var entries = [];
    var sctx = { teams: out.teams, judges: out.judges, rubric: format.rubric, withdrawn: out.withdrawn };
    out.scoreFiles = (p.sources.scores || []).map(function (f) {
      var r = importScores(f.text, sctx);
      entries = entries.concat(r.entries);
      return { name: f.name, layout: r.layout, count: r.entries.length, issues: r.issues };
    });
    var expected = { heats: {} };
    if (out.schedule) out.schedule.rows.forEach(function (row) {
      if (!row.teamId) return;
      row.panel.forEach(function (jid) { expected.heats[jid + '|' + row.teamId] = { room: row.room, start: row.start }; });
    });
    out.heatResults = null; out.decision = null; out.final = null; out.finalResults = null;
    var checked = checkScores(entries, { teams: out.teams, judges: out.judges, rubric: format.rubric, conflicts: out.conflicts, expected: expected, excludeConflicted: format.excludeConflicted });
    out.scored = checked.scored;
    out.issues.scores = checked.issues;
    out.missing = checked.missing.filter(function (m) { return m.round === 'heats'; });
    var rctx = { teams: out.teams, judges: out.judges, rubric: format.rubric, shrink: format.shrink, round: 'heats' };
    out.heatResults = computeResults(out.scored, rctx);
    if (out.heatResults.n) {
      out.decision = decideAdvance(out.heatResults, { method: format.method, advance: format.advance, roomOf: roomOf, tieBreak: format.tieBreak });
    }
    // the final
    var finalists = (p.final && p.final.finalists) || (out.decision ? out.decision.through : null);
    if (format.final.enabled && finalists && finalists.length && out.schedule) {
      finalists = finalists.filter(function (id) { return out.teams.some(function (t) { return t.id === id; }); });
      var heatLoads = {};
      Object.keys(out.schedule.byJudge).forEach(function (jid) { heatLoads[jid] = out.schedule.byJudge[jid].length; });
      out.final = makeFinal(finalists, out.teams, out.judges, out.conflicts, format, out.schedule.timing.end, { panel: p.final && p.final.panel, loads: heatLoads });
      out.final.fromDecision = !(p.final && p.final.finalists);
      var fexp = { final: {} };
      out.final.panel.forEach(function (jid) { out.final.order.forEach(function (tid) { if (!out.final.recusals.some(function (rc) { return rc.judgeId === jid && rc.teamId === tid; })) fexp.final[jid + '|' + tid] = { room: format.final.room }; }); });
      var fchecked = checkScores(entries.filter(function (e) { return e.round === 'final'; }), { teams: out.teams, judges: out.judges, rubric: format.rubric, conflicts: out.conflicts, expected: fexp, excludeConflicted: format.excludeConflicted });
      out.finalScored = fchecked.scored;
      out.finalMissing = fchecked.missing;
      out.issues.scores = out.issues.scores.concat(fchecked.issues.filter(function (x) { return out.issues.scores.every(function (y) { return y.message !== x.message; }); }));
      out.finalResults = computeResults(fchecked.scored, { teams: out.teams, judges: out.judges, rubric: format.rubric, shrink: format.shrink, round: 'final' });
      if (out.finalResults.n) out.finalRanking = rankBy(out.finalResults, format.method, format.tieBreak).map(function (t) { return t.teamId; });
    }
    return out;
  }

  // Score-sheet template: one row per judge and team the draw expects.
  function scoreTemplate(state) {
    var f = state.format;
    var head = ['Round', 'Room', 'Time', 'Judge', 'Team'].concat(f.rubric.map(function (c) { return c.name + ' (0-' + c.max + ')'; })).concat(['Comments for the team']);
    var rows = [head];
    var jById = {}, tById = {};
    state.judges.forEach(function (j) { jById[j.id] = j; });
    state.teams.forEach(function (t) { tById[t.id] = t; });
    if (state.schedule) {
      state.judges.forEach(function (j) {
        (state.schedule.byJudge[j.id] || []).forEach(function (s) {
          s.teams.forEach(function (x) { rows.push(['Heats', s.room, fmtClock(x.start), j.name, tById[x.teamId].name].concat(f.rubric.map(function () { return ''; })).concat([''])); });
        });
      });
    }
    if (state.final) {
      state.final.panel.forEach(function (jid) {
        state.final.order.forEach(function (tid, k) {
          if (state.final.recusals.some(function (r) { return r.judgeId === jid && r.teamId === tid; })) return;
          rows.push(['Final', state.final.room, fmtClock(state.final.timing.slots[k].start), jById[jid].name, tById[tid].name].concat(f.rubric.map(function () { return ''; })).concat(['']));
        });
      });
    }
    if (rows.length === 1) rows.push(['Heats', '', '', '', ''].concat(f.rubric.map(function () { return ''; })).concat(['']));
    return toCSV(rows);
  }
  var TEAM_TEMPLATE = 'Timestamp,Team name,University,Team lead email,Member 1 name,Member 1 email,Member 2 name,Member 2 email,Member 3 name,Member 3 email,Member 4 name,Member 4 email,Any timing constraints?\r\n' +
    '28/11/2026 14:03,Example Team,Example University,lead@university.example,First Member,first@university.example,Second Member,second@university.example,Third Member,,,,not before 11:00\r\n';
  var JUDGE_TEMPLATE = 'Name,Organisation,Email,Role,Available from,Available until,Conflicts of interest,Max sessions\r\n' +
    'Example Judge,Example Advisory,judge@advisory.example,Chair,12:00,17:30,"Example Team; Example University",2\r\n';

  function orderOfPlayCSV(state) {
    var rows = [['Round', 'Start', 'End', 'Room', 'Team', 'Institution', 'Panel']];
    var tById = {}, jById = {};
    state.teams.forEach(function (t) { tById[t.id] = t; });
    state.judges.forEach(function (j) { jById[j.id] = j; });
    if (state.schedule) state.schedule.rows.forEach(function (r) {
      if (!r.teamId) return;
      rows.push(['Heats', fmtClock(r.start), fmtClock(r.end), r.room, tById[r.teamId].name, tById[r.teamId].institution, r.panel.map(function (j) { return jById[j].name; }).join('; ')]);
    });
    if (state.final) state.final.order.forEach(function (tid, k) {
      var s = state.final.timing.slots[k];
      rows.push(['Final', fmtClock(s.start), fmtClock(s.end), state.final.room, tById[tid].name, tById[tid].institution, state.final.panel.filter(function (j) { return !state.final.recusals.some(function (r) { return r.judgeId === j && r.teamId === tid; }); }).map(function (j) { return jById[j].name; }).join('; ')]);
    });
    return toCSV(rows);
  }
  // Lines of an itinerary, in time order (stable, so ties keep the order they were added).
  function timeOrdered(entries) {
    return entries.slice().sort(function (a, b) { return a.t - b.t; }).map(function (e) { return e.s; });
  }
  function teamItinerary(state, teamId) {
    var f = state.format;
    var t = state.teams.filter(function (x) { return x.id === teamId; })[0];
    if (!t) return '';
    var jById = {};
    state.judges.forEach(function (j) { jById[j.id] = j; });
    var entries = [];
    (f.items || []).forEach(function (it) { entries.push({ t: it.time, s: fmtClock(it.time) + '  ' + it.label }); });
    var row = state.schedule && state.schedule.byTeam[teamId];
    if (row) {
      var line = fmtClock(row.start) + '  You present in ' + row.room + ' (' + f.heats.present + ' minutes, then ' + f.heats.questions + ' minutes of questions). Please be outside ' + row.room + ' by ' + fmtClock(row.start - 10) + '.';
      if (f.showPanelToTeams && row.panel.length) line += '\n       Your panel: ' + row.panel.map(function (j) { return jById[j].name; }).join(', ') + '.';
      entries.push({ t: row.start, s: line });
    }
    if (state.final && state.final.order.indexOf(teamId) >= 0) {
      var k = state.final.order.indexOf(teamId);
      entries.push({ t: state.final.timing.slots[k].start, s: fmtClock(state.final.timing.slots[k].start) + '  Final in ' + state.final.room + ' (you present ' + ordinal(k + 1) + ' of ' + state.final.order.length + ').' });
    } else if (f.final.enabled && state.schedule) {
      entries.push({ t: state.schedule.timing.end + 5, s: fmtClock(state.schedule.timing.end + 5) + '  Finalists announced.' });
    }
    if (!row) entries.push({ t: 1440, s: 'Your presentation time is not set yet.' });
    return [t.name + ': your timings for ' + f.eventName + (f.date ? ', ' + longDate(f.date) : '')].concat(timeOrdered(entries)).join('\n');
  }
  function judgeItinerary(state, judgeId) {
    var f = state.format;
    var j = state.judges.filter(function (x) { return x.id === judgeId; })[0];
    if (!j) return '';
    var tById = {};
    state.teams.forEach(function (t) { tById[t.id] = t; });
    var entries = [];
    (f.items || []).forEach(function (it) { entries.push({ t: it.time, s: fmtClock(it.time) + '  ' + it.label }); });
    var sess = state.schedule ? state.schedule.byJudge[judgeId] || [] : [];
    sess.forEach(function (s) {
      var line = fmtClock(s.start) + ' to ' + fmtClock(s.end) + '  ' + s.room + (s.chair ? ' (you chair this panel)' : '') + ':';
      s.teams.forEach(function (x) { line += '\n       ' + fmtClock(x.start) + '  ' + tById[x.teamId].name; });
      entries.push({ t: s.start, s: line });
    });
    if (state.final && state.final.panel.indexOf(judgeId) >= 0) {
      var fl = fmtClock(state.final.timing.start) + ' to ' + fmtClock(state.final.timing.end) + '  Final panel in ' + state.final.room + '.';
      state.final.recusals.filter(function (r) { return r.judgeId === judgeId; }).forEach(function (r) { fl += '\n       Do not score ' + tById[r.teamId].name + ' (conflict of interest).'; });
      entries.push({ t: state.final.timing.start, s: fl });
    }
    var lines = [j.name + ': your judging for ' + f.eventName + (f.date ? ', ' + longDate(f.date) : '')];
    if (!sess.length) lines.push('No heats panels.');
    return lines.concat(timeOrdered(entries)).join('\n');
  }
  // One row per person, ready for a mail merge (Gmail, Outlook or Word).
  function mailMerge(state, kind) {
    var f = state.format;
    var rows = [['Name', 'Email', 'Subject', 'Message']];
    if (kind === 'teams') state.teams.forEach(function (t) { rows.push([t.name, t.email, f.eventName + ': your timings', teamItinerary(state, t.id)]); });
    if (kind === 'judges') state.judges.forEach(function (j) { rows.push([j.name, j.email, f.eventName + ': your judging', judgeItinerary(state, j.id)]); });
    if (kind === 'feedback') state.teams.forEach(function (t) { rows.push([t.name, t.email, f.eventName + ': feedback from your judges', feedbackText(state, t.id)]); });
    return toCSV(rows);
  }
  function ordinal(n) {
    var words = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'];
    if (n >= 1 && n <= 10) return words[n - 1];
    var t = n % 100, u = n % 10;
    return n + (t >= 11 && t <= 13 ? 'th' : u === 1 ? 'st' : u === 2 ? 'nd' : u === 3 ? 'rd' : 'th');
  }

  function eventsForTeam(state, teamId) {
    var f = state.format, evs = [];
    if (!f.date) return evs;
    var t = state.teams.filter(function (x) { return x.id === teamId; })[0];
    var row = state.schedule && state.schedule.byTeam[teamId];
    var base = 'fh-' + key(f.eventName).replace(/ /g, '-') + '-' + f.date;
    if (row) evs.push({ uid: base + '-' + teamId + '-heat@fair-hearing.invalid', date: f.date, start: row.start, end: row.end, summary: f.eventName + ': ' + t.name + ' presents', location: row.room, description: teamItinerary(state, teamId) });
    if (state.final && state.final.order.indexOf(teamId) >= 0) {
      var k = state.final.order.indexOf(teamId);
      var s = state.final.timing.slots[k];
      evs.push({ uid: base + '-' + teamId + '-final@fair-hearing.invalid', date: f.date, start: s.start, end: s.end, summary: f.eventName + ': ' + t.name + ' in the final', location: state.final.room, description: 'You present ' + ordinal(k + 1) + ' in the final.' });
    }
    return evs;
  }
  function eventsForJudge(state, judgeId) {
    var f = state.format, evs = [];
    if (!f.date) return evs;
    var tById = {};
    state.teams.forEach(function (t) { tById[t.id] = t; });
    var base = 'fh-' + key(f.eventName).replace(/ /g, '-') + '-' + f.date;
    (state.schedule ? state.schedule.byJudge[judgeId] || [] : []).forEach(function (s) {
      evs.push({ uid: base + '-' + judgeId + '-s' + s.session + '@fair-hearing.invalid', date: f.date, start: s.start, end: s.end, summary: f.eventName + ': judging in ' + s.room + (s.chair ? ' (chair)' : ''), location: s.room, description: s.teams.map(function (x) { return fmtClock(x.start) + ' ' + tById[x.teamId].name; }).join('\n') });
    });
    if (state.final && state.final.panel.indexOf(judgeId) >= 0) {
      evs.push({ uid: base + '-' + judgeId + '-final@fair-hearing.invalid', date: f.date, start: state.final.timing.start, end: state.final.timing.end, summary: f.eventName + ': final panel', location: state.final.room, description: state.final.order.map(function (tid, k) { return fmtClock(state.final.timing.slots[k].start) + ' ' + tById[tid].name; }).join('\n') });
    }
    return evs;
  }
  function eventsForAll(state) {
    var f = state.format, evs = [];
    if (!f.date) return evs;
    var tById = {}, jById = {};
    state.teams.forEach(function (t) { tById[t.id] = t; });
    state.judges.forEach(function (j) { jById[j.id] = j; });
    var base = 'fh-' + key(f.eventName).replace(/ /g, '-') + '-' + f.date;
    (f.items || []).forEach(function (it, i) { evs.push({ uid: base + '-item' + i + '@fair-hearing.invalid', date: f.date, start: it.time, end: it.time + 15, summary: it.label }); });
    if (state.schedule) state.schedule.rows.forEach(function (r) {
      if (!r.teamId) return;
      evs.push({ uid: base + '-' + r.teamId + '-heat@fair-hearing.invalid', date: f.date, start: r.start, end: r.end, summary: tById[r.teamId].name + ' (' + r.room + ')', location: r.room, description: 'Panel: ' + r.panel.map(function (j) { return jById[j].name; }).join(', ') });
    });
    if (state.schedule) state.schedule.timing.breaks.forEach(function (b, i) { evs.push({ uid: base + '-break' + i + '@fair-hearing.invalid', date: f.date, start: b.start, end: b.end, summary: b.label }); });
    if (state.final) evs.push({ uid: base + '-final@fair-hearing.invalid', date: f.date, start: state.final.timing.start, end: state.final.timing.end, summary: 'Final (' + state.final.room + ')', location: state.final.room, description: state.final.order.map(function (tid, k) { return fmtClock(state.final.timing.slots[k].start) + ' ' + tById[tid].name; }).join('\n') });
    return evs;
  }

  function resultsCSV(state, round) {
    var res = round === 'final' ? state.finalResults : state.heatResults;
    var f = state.format;
    if (!res || !res.n) return toCSV([['No scores yet']]);
    var ranked = rankBy(res, f.method, f.tieBreak);
    var through = round === 'final' ? [] : (state.decision ? state.decision.through : []);
    var head = ['Place', 'Team', 'Room', 'Judges', 'Fair score (judge tendencies allowed for)', 'Plain average', 'Standardised', 'Judges\u2019 rankings (percentile)', 'Typical judging noise (+/-)', round === 'final' ? 'Result' : 'Goes through'].concat(f.rubric.map(function (c) { return c.name + ' (mean of ' + c.max + ')'; }));
    var rows = [head];
    ranked.forEach(function (t, i) {
      rows.push([i + 1, t.name, round === 'final' ? (state.final ? state.final.room : f.final.room) : (state.roomOf[t.teamId] || ''), t.n, round1(t.adjusted), round1(t.raw), round1(t.z), round1(t.ranks), round1(t.se), round === 'final' ? (i === 0 ? 'Winner' : ordinal(i + 1).charAt(0).toUpperCase() + ordinal(i + 1).slice(1) + ' place') : (through.indexOf(t.teamId) >= 0 ? 'Yes' : '')].concat(f.rubric.map(function (c) { return t.criteria[c.id] == null ? '' : round1(t.criteria[c.id]); })));
    });
    return toCSV(rows);
  }
  function conflictRegisterCSV(state) {
    var tById = {}, jById = {};
    state.teams.forEach(function (t) { tById[t.id] = t; });
    state.judges.forEach(function (j) { jById[j.id] = j; });
    var rows = [['Judge', 'Organisation', 'Team', 'Team institution', 'Why', 'Found by', 'Status', 'How it was handled']];
    state.conflicts.forEach(function (c) {
      var handled = c.dismissed ? 'Dismissed by the organiser' : 'Kept off panels that hear this team';
      if (!c.dismissed && state.final && state.final.recusals.some(function (r) { return r.judgeId === c.judgeId && r.teamId === c.teamId; })) handled = 'Sits on the final panel but does not score this team';
      if (!c.dismissed && state.drawInfo && state.schedule) {
        var row = state.schedule.byTeam[c.teamId];
        if (row && row.panel.indexOf(c.judgeId) >= 0) handled = 'STILL ON THE PANEL: fix the draw';
      }
      rows.push([jById[c.judgeId].name, jById[c.judgeId].organisation, tById[c.teamId].name, tById[c.teamId].institution, c.reasons.join('; '), c.sources.join('; '), c.dismissed ? 'Dismissed' : 'Applies', handled]);
    });
    return toCSV(rows);
  }
  function announcement(state) {
    var f = state.format;
    var tById = {};
    state.teams.forEach(function (t) { tById[t.id] = t; });
    if (state.finalRanking && state.finalRanking.length) {
      var r = state.finalRanking;
      var lines = ['Results of the ' + f.eventName + ' final' + (f.date ? ' (' + longDate(f.date) + ')' : '') + ':', ''];
      r.forEach(function (tid, i) { lines.push((i === 0 ? 'Winners' : (ordinal(i + 1).charAt(0).toUpperCase() + ordinal(i + 1).slice(1)) + ' place') + ': ' + tById[tid].name + (tById[tid].institution ? ' (' + tById[tid].institution + ')' : '')); });
      lines.push('', 'Thank you to every team, to our judges and to everyone who helped on the day. Every team will receive written feedback from its judges.');
      return lines.join('\n');
    }
    if (state.final && state.final.order.length) {
      var l2 = ['Finalists for the ' + f.eventName + ', in the order they will present at ' + fmtClock(state.final.timing.start) + ' in ' + state.final.room + ':', ''];
      state.final.order.forEach(function (tid, i) { l2.push((i + 1) + '. ' + tById[tid].name + (tById[tid].institution ? ' (' + tById[tid].institution + ')' : '')); });
      l2.push('', 'The order was drawn by lot. Well done to every team that presented today: written feedback from your judges will follow.');
      return l2.join('\n');
    }
    if (state.decision) {
      var l3 = ['Going through from the heats of the ' + f.eventName + ':', ''];
      state.decision.through.forEach(function (tid) { l3.push('- ' + tById[tid].name); });
      return l3.join('\n');
    }
    return 'No results yet.';
  }

  // Feedback for one team: its marks against the field and what its judges wrote.
  function feedbackFor(state, teamId) {
    var f = state.format;
    var res = state.heatResults;
    var t = state.teams.filter(function (x) { return x.id === teamId; })[0];
    if (!t || !res) return null;
    var tr = res.teams.filter(function (x) { return x.teamId === teamId; })[0];
    if (!tr) return { team: t, scored: false };
    var crit = f.rubric.map(function (c) {
      var vals = res.teams.map(function (x) { return x.criteria[c.id]; }).filter(function (v) { return v != null; }).sort(function (a, b) { return a - b; });
      var med = vals.length ? (vals.length % 2 ? vals[(vals.length - 1) / 2] : (vals[vals.length / 2 - 1] + vals[vals.length / 2]) / 2) : null;
      var q1 = vals.length ? vals[Math.floor((vals.length - 1) * 0.25)] : null;
      var q3 = vals.length ? vals[Math.ceil((vals.length - 1) * 0.75)] : null;
      var mine = tr.criteria[c.id];
      var margin = c.max / 10;
      var label = mine == null ? '' : (mine >= q3 && mine - med >= margin ? 'strength' : mine <= q1 && med - mine >= margin ? 'to work on' : '');
      return { id: c.id, name: c.name, max: c.max, mine: mine, median: med, label: label };
    });
    var ranked = rankBy(res, f.method, f.tieBreak);
    var place = ranked.map(function (x) { return x.teamId; }).indexOf(teamId) + 1;
    var comments = [];
    var jById = {};
    state.judges.forEach(function (j) { jById[j.id] = j; });
    tr.judges.forEach(function (x, i) {
      if (x.comment) comments.push({ who: f.anonymiseJudges ? 'Judge ' + (i + 1) : (jById[x.judgeId] ? jById[x.judgeId].name : 'Judge'), text: x.comment });
    });
    var through = state.decision && state.decision.through.indexOf(teamId) >= 0;
    var finalPlace = state.finalRanking ? state.finalRanking.indexOf(teamId) + 1 : 0;
    return { team: t, scored: true, place: place, of: ranked.length, through: through, finalPlace: finalPlace, fair: tr.adjusted, raw: tr.raw, criteria: crit, comments: comments, judges: tr.n, room: state.roomOf[teamId] || '' };
  }
  function feedbackText(state, teamId) {
    var fb = feedbackFor(state, teamId);
    var f = state.format;
    if (!fb) return '';
    if (!fb.scored) return fb.team.name + ': no scores were recorded for this team.';
    var lines = ['Feedback for ' + fb.team.name + ', ' + f.eventName + (f.date ? ' (' + longDate(f.date) + ')' : ''), ''];
    lines.push('You presented in ' + (fb.room || 'the heats') + ' to ' + plural(fb.judges, 'judge') + '. You placed ' + ordinal(fb.place) + ' of ' + fb.of + ' in the heats' + (fb.through ? ' and went through to the final' + (fb.finalPlace ? ', finishing ' + ordinal(fb.finalPlace) : '') : '') + '.');
    lines.push('');
    lines.push('Your marks against the median team:');
    fb.criteria.forEach(function (c) {
      if (c.mine == null) return;
      lines.push('- ' + c.name + ': ' + fmt1(c.mine) + ' out of ' + c.max + ' (median ' + fmt1(c.median) + ')' + (c.label ? ', ' + c.label : ''));
    });
    if (fb.comments.length) {
      lines.push('', 'What your judges wrote:');
      fb.comments.forEach(function (c) { lines.push('- ' + c.who + ': ' + c.text); });
    }
    return lines.join('\n');
  }

  function saveProject(project) {
    var p = JSON.parse(JSON.stringify(project));
    p.app = 'fair-hearing';
    p.version = VERSION;
    return JSON.stringify(p, null, 2);
  }
  function loadProject(text) {
    var p;
    try { p = JSON.parse(String(text).replace(/^\uFEFF/, '')); } catch (e) { throw new Error('This is not a Fair hearing project file (it is not valid JSON).'); }
    if (!p || p.app !== 'fair-hearing') throw new Error('This file is not a Fair hearing project file.');
    if (p.version > VERSION) throw new Error('This project was saved by a newer version of Fair hearing.');
    var e = emptyProject();
    e.format = normaliseFormat(p.format);
    var src = p.sources || {};
    var cols = function (c) { var o = {}; Object.keys(c && typeof c === 'object' && !Array.isArray(c) ? c : {}).forEach(function (k) { if (typeof c[k] === 'string') o[k] = c[k]; }); return o; };
    e.sources = { teams: String(src.teams || ''), judges: String(src.judges || ''), scores: (src.scores || []).map(function (f) { return { name: String(f.name || 'scores.csv'), text: String(f.text || '') }; }), teamsColumns: cols(src.teamsColumns), judgesColumns: cols(src.judgesColumns) };
    e.conflicts = { add: ((p.conflicts || {}).add || []).slice(), dismiss: ((p.conflicts || {}).dismiss || []).slice() };
    e.draw = p.draw || null;
    e.final = { panel: ((p.final || {}).panel || []).slice(), finalists: (p.final || {}).finalists || null };
    var day = p.dayOf && typeof p.dayOf === 'object' ? p.dayOf : {};
    e.dayOf = {
      withdrawn: (Array.isArray(day.withdrawn) ? day.withdrawn : []).filter(function (w) { return w && typeof w.teamId === 'string'; }).map(function (w) { return { teamId: w.teamId, room: typeof w.room === 'number' ? w.room : null, slot: typeof w.slot === 'number' ? w.slot : null }; }),
      judges: (Array.isArray(day.judges) ? day.judges : []).filter(function (c) { return c && typeof c.judgeId === 'string'; }).map(function (c) { return { judgeId: c.judgeId, absent: !!c.absent, from: typeof c.from === 'number' ? c.from : null, until: typeof c.until === 'number' ? c.until : null }; })
    };
    e.savedAt = p.savedAt || '';
    return e;
  }

  return {
    VERSION: VERSION, RUBRICS: RUBRICS, METHODS: METHODS, TEAM_TEMPLATE: TEAM_TEMPLATE, JUDGE_TEMPLATE: JUDGE_TEMPLATE,
    clean: clean, key: key, teamKey: teamKey, personKey: personKey, levenshtein: levenshtein, plural: plural, listText: listText, fmt1: fmt1, signed1: signed1, freeText: freeText, round1: round1,
    parseDelimited: parseDelimited, sniffDelimiter: sniffDelimiter, matchHeaders: matchHeaders,
    parseClock: parseClock, fmtClock: fmtClock, parseWindow: parseWindow, parseStamp: parseStamp, parseDate: parseDate, longDate: longDate, dayOfWeek: dayOfWeek,
    defaultFormat: defaultFormat, normaliseFormat: normaliseFormat,
    importTeams: importTeams, importJudges: importJudges, applyColumns: applyColumns, TEAM_FIELDS: TEAM_FIELDS, JUDGE_FIELDS: JUDGE_FIELDS, similarTeamKey: similarTeamKey, memberColumn: memberColumn, splitPeople: splitPeople,
    emailDomain: emailDomain, sameOrg: sameOrg, findConflicts: findConflicts,
    makeRng: makeRng, randInt: randInt, shuffle: shuffle,
    heatTiming: heatTiming, finalTiming: finalTiming, drawContext: drawContext, penalty: penalty, makeDraw: makeDraw, describeDraw: describeDraw, drawToState: drawToState, drawFits: drawFits, heatSchedule: heatSchedule,
    makeFinal: makeFinal, applyDayOf: applyDayOf, repairDraw: repairDraw, withdrawTeam: withdrawTeam, restoreTeam: restoreTeam, setJudgeChange: setJudgeChange, drawShape: drawShape, parseScore: parseScore, importScores: importScores, checkScores: checkScores,
    computeResults: computeResults, rankBy: rankBy, decideAdvance: decideAdvance, explainTeam: explainTeam, advanceChances: advanceChances, normal12: normal12, seriesResults: seriesResults, seriesCSV: seriesCSV,
    toCSV: toCSV, csvCell: csvCell, makeICS: makeICS, icsFold: icsFold,
    emptyProject: emptyProject, runAll: runAll, scoreTemplate: scoreTemplate, orderOfPlayCSV: orderOfPlayCSV,
    teamItinerary: teamItinerary, judgeItinerary: judgeItinerary, mailMerge: mailMerge, eventsForTeam: eventsForTeam, eventsForJudge: eventsForJudge, eventsForAll: eventsForAll,
    resultsCSV: resultsCSV, conflictRegisterCSV: conflictRegisterCSV, announcement: announcement, feedbackFor: feedbackFor, feedbackText: feedbackText,
    saveProject: saveProject, loadProject: loadProject
  };
});
/* MODEL END */
