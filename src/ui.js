/* Exam season: the interface. Everything that decides anything lives in the
   model (ExamSeason); this file reads files, draws the views and keeps the
   project in the browser. */
(function () {
  'use strict';

  var M = ExamSeason;
  var SAMPLES = JSON.parse(document.getElementById('samples').textContent);
  var STORE = 'exam-season-project-v1', PLAYED = STORE + '-sample', BEFORE = STORE + '-before';
  var VIEWS = ['exams', 'time', 'plan', 'progress', 'topics', 'rules'];

  var state = {
    project: null, plan: null, status: null, summary: null, today: 0, view: 'plan', selected: null, planMode: 'calendar', topicFilter: { code: '', state: '' },
    weekStart: null, alarm: 0, pending: null,
    isSample: true, imports: { exams: null, topics: null, calendar: null, availability: null }, restored: false,
    folds: {}, just: null, fromSample: false, listAll: false
  };

  // Secondary detail starts open where there is room and folded on a phone; what you open or close stays that way.
  var wide = window.matchMedia ? window.matchMedia('(min-width: 761px)') : { matches: true };
  function foldOpen(id, always) {
    var o = state.folds[id];
    return (o === undefined ? (always === undefined ? wide.matches : always) : o) ? ' open' : '';
  }
  function foldTag(id, cls, always) { return '<details class="fold ' + (cls || '') + '" data-fold="' + esc(id) + '"' + foldOpen(id, always) + '>'; }

  // ------------------------------------------------------------------
  // Small helpers
  // ------------------------------------------------------------------

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }

  function later(fn) { setTimeout(fn, 0); }

  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function realToday() {
    var d = new Date();
    return M.dayFromYmd(d.getFullYear(), d.getMonth() + 1, d.getDate());
  }

  function nowMinutes() {
    var d = new Date();
    return d.getHours() * 60 + d.getMinutes();
  }

  function hoursText(min) { return M.fmtHours(min); }

  var toastTimer = null, undoTo = null;
  function toast(msg, undo) {
    var t = $('#toast');
    t.textContent = msg;
    undoTo = undo || null;
    if (undo) t.insertAdjacentHTML('beforeend', '<button type="button" class="btn-link" data-action="undo">Undo</button>');
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('show'); undoTo = null; }, undo ? 9000 : 2600);
  }

  // The plan as it was before something was removed or rebuilt, for the Undo button.
  function snapshot() { return { text: M.projectFile(state.project), isSample: state.isSample, fromSample: state.fromSample }; }
  function undo() {
    if (!undoTo) return;
    var r = M.readProject(undoTo.text, realToday());
    if (!r.project) return;
    state.project = r.project;
    state.isSample = undoTo.isSample;
    state.fromSample = undoTo.fromSample;
    recompute();
    persist();
    if (state.isSample) drop(PLAYED);
    renderAll();
    $('#tab-' + state.view).focus({ preventScroll: true });
    toast('Put back.');
  }

  function download(name, text, type) {
    var blob = new Blob([text], { type: type || 'text/plain;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1000);
  }

  function copyText(text, done) {
    function fallback() {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      done(ok);
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
        return;
      }
    } catch (e) { /* fall through */ }
    fallback();
  }

  function readFile(file, cb) {
    var r = new FileReader();
    r.onload = function () { cb(String(r.result || '')); };
    r.onerror = function () { cb(null); };
    r.readAsText(file);
  }

  function slugDate(day) { return M.isoDay(day); }

  // ------------------------------------------------------------------
  // Storage (a convenience only; the project file is the real save)
  // ------------------------------------------------------------------

  // Playing with the sample is kept apart, so it never writes over a plan of your own.
  function persist() {
    if (state.isSample) return;
    try { localStorage.setItem(state.fromSample ? PLAYED : STORE, M.projectFile(state.project)); } catch (e) { /* storage blocked */ }
  }

  // The plan kept under a key, if there is anything in it.
  function kept(key) {
    try {
      var text = localStorage.getItem(key);
      if (!text) return null;
      var p = M.readProject(text, realToday()).project;
      return p && (p.exams.length || p.topics.length) ? p : null;
    } catch (e) { return null; }
  }

  function drop(key) {
    try { localStorage.removeItem(key); } catch (e) { /* storage blocked */ }
  }

  // Before a different plan takes its place, your last one is put to one side.
  function setAside() {
    if (!kept(STORE)) return;
    try { localStorage.setItem(BEFORE, localStorage.getItem(STORE)); state.aside = true; } catch (e) { /* storage blocked */ }
  }

  // ------------------------------------------------------------------
  // Project life cycle
  // ------------------------------------------------------------------

  function loadSample() {
    var r = M.readProject(SAMPLES.project, realToday());
    state.project = r.project;
    state.isSample = true;
    state.fromSample = true;
    state.imports = { exams: null, topics: null, calendar: null, availability: null };
    state.selected = null;
    recompute();
  }

  function setOwn(project) {
    setAside();
    state.fromSample = false;
    state.project = project;
    state.isSample = false;
    state.selected = null;
    recompute();
    persist();
  }

  function recompute() {
    var p = state.project;
    state.today = p.asOf !== null ? p.asOf : realToday();
    state.plan = M.buildPlan(p);
    state.status = M.status(p, state.plan, state.today);
    state.summary = M.summary(p, state.plan, state.status);
  }

  // Something the plan depends on changed. Once a plan is under way the
  // change re-plans from today, so what is ticked stays ticked.
  function changed(msg, undo) {
    var p = state.project;
    // A plan that has not started yet keeps its start day.
    if (p.planFrom < state.today) M.replan(p, state.plan, state.today, replanMinute());
    if (state.isSample) state.isSample = false;
    recompute();
    persist();
    renderAll();
    if (msg) toast(msg, undo);
  }

  // Re-planning today starts from now, so nothing lands earlier today.
  function replanMinute() {
    return state.project.asOf === null && state.today === realToday() ? nowMinutes() : 0;
  }

  // A light change (a tick) that does not move the plan.
  function ticked() {
    if (state.isSample) state.isSample = false;
    state.status = M.status(state.project, state.plan, state.today);
    state.summary = M.summary(state.project, state.plan, state.status);
    persist();
    renderAll();
  }

  function startOwn() {
    var today = realToday();
    var p = M.newProject(today);
    p.name = 'My revision plan';
    state.imports = { exams: null, topics: null, calendar: null, availability: null };
    setOwn(p);
    state.view = 'exams';
    renderAll();
    var ta = $('#exam-text');
    if (ta) ta.focus();
    toast('A blank plan: start by loading your exam timetable.');
  }

  function calendarHorizon() {
    var p = state.project;
    var last = null;
    p.exams.forEach(function (e) { if (e.day !== null && (last === null || e.day > last)) last = e.day; });
    var from = Math.min(p.planFrom, state.today) - 7;
    var to = last === null ? state.today + 365 : last + 7;
    return [from, Math.max(to, state.today + 60)];
  }

  function addSource(kind, name, res) {
    state.fromSample = false;
    var p = state.project;
    p.sources = p.sources.filter(function (s) { return !(s.kind === kind && s.name === name); });
    if (kind === 'exams' || kind === 'availability') p.sources = p.sources.filter(function (s) { return s.kind !== kind; });
    p.sources.push({ kind: kind, name: name || 'pasted text', summary: M.importSummary(kind, res) });
  }

  function ensureOwn() {
    if (state.fromSample) {
      // Importing your own data starts a fresh project, so nothing of the sample is mixed in, played with or not.
      setAside();
      var p = M.newProject(realToday());
      state.project = p;
      state.isSample = false;
      state.fromSample = false;
      state.today = realToday();
      drop(PLAYED);
    }
  }

  // After an import, bring its report into view and say what happened.
  function afterImport(selector, imp) {
    setTimeout(function () {
      var box = $(selector);
      if (!box) return;
      var notes = box.querySelector('.notes');
      if (notes && notes.getBoundingClientRect().bottom > window.innerHeight) notes.scrollIntoView({ block: 'nearest' });
    }, 0);
    if (imp && !imp.count) {
      var err = (imp.messages || []).filter(function (m) { return m.level === 'error'; })[0];
      toast(err ? 'Not read: ' + err.text.split('. ')[0] + '.' : 'Nothing could be read from that.');
    }
  }

  var BIG_TIMETABLE = 40;

  function keepPending() {
    var pend = state.pending;
    if (!pend) return;
    var codes = M.parseCodeList($('#keep-codes').value);
    var kept = M.keepModules(pend.res.exams, codes);
    if (!kept.length) { toast(codes.length ? 'None of those module codes are in this timetable.' : 'Type your module codes first.'); return; }
    state.pending = null;
    var res = { exams: kept, messages: [], skipped: pend.res.exams.length - kept.length, format: pend.res.format };
    state.imports.exams = { name: pend.name, messages: [{ level: 'info', text: 'Kept ' + kept.length + ' of the ' + pend.res.exams.length + ' exams: the ones for ' + codes.join(', ') + '.' }], count: kept.length, format: pend.res.format };
    ensureOwn();
    var p = state.project;
    p.exams = kept.map(function (e) { return { id: '', code: e.code, name: e.name, day: e.day, start: e.start, duration: e.duration, room: e.room, seat: e.seat, type: e.type, resit: e.resit, tbc: e.tbc, note: e.note }; });
    addSource('exams', pend.name, res);
    state.project = M.cleanProject(JSON.parse(M.projectFile(p)), realToday());
    changed('Kept your ' + kept.length + ' exams.');
  }

  function importExams(text, name) {
    if (text === null) { state.imports.exams = { name: name, messages: [{ level: 'error', text: 'The file could not be read.' }], count: 0 }; renderAll(); return; }
    var res = M.readExams(text, { ref: state.fromSample ? realToday() : state.today });
    state.imports.exams = { name: name || 'pasted text', messages: res.messages, count: res.exams.length, format: res.format };
    if (!res.exams.length) { renderAll(); afterImport('[data-drop=exams]', state.imports.exams); return; }
    if (res.exams.length > BIG_TIMETABLE) {
      // A whole university's timetable: keep only the student's own modules.
      state.pending = { res: res, name: name || 'pasted text' };
      if (name === 'pasted text') sent.push('exam-text');
      state.imports.exams.count = 0;
      state.view = 'exams';
      renderAll();
      var kc = $('#keep-codes');
      if (kc) { kc.focus(); kc.scrollIntoView({ block: 'center' }); }
      return;
    }
    state.pending = null;
    if (name === 'pasted text' || name === 'messy-timetable.txt') sent.push('exam-text');
    ensureOwn();
    var p = state.project;
    p.exams = res.exams.map(function (e) { return { id: e.id, code: e.code, name: e.name, day: e.day, start: e.start, duration: e.duration, room: e.room, seat: e.seat, type: e.type, resit: e.resit, tbc: e.tbc, note: e.note }; });
    addSource('exams', name, res);
    state.project = M.cleanProject(JSON.parse(M.projectFile(p)), realToday());
    changed('Read ' + res.exams.length + ' exams.');
    afterImport('[data-drop=exams]', null);
  }

  function importTopics(text, name, replace) {
    if (text === null) { state.imports.topics = { name: name, messages: [{ level: 'error', text: 'The file could not be read.' }], count: 0 }; renderAll(); return; }
    var exams = state.fromSample ? [] : state.project.exams;
    var res = M.readTopics(text, { exams: exams });
    state.imports.topics = { name: name || 'pasted text', messages: res.messages, count: res.topics.length, format: res.format };
    if (!res.topics.length) { renderAll(); afterImport('[data-drop=topics]', state.imports.topics); return; }
    ensureOwn();
    var p = state.project;
    if (name === 'pasted list' || name === 'topics-pasted.txt') sent.push('topic-text');
    var before = replace && p.topics.length ? snapshot() : null;
    var kept = replace ? [] : p.topics.slice();
    var seen = {};
    kept.forEach(function (t) { seen[t.code + '|' + t.name.toLowerCase()] = true; });
    var added = 0;
    res.topics.forEach(function (t) {
      var key = t.code + '|' + t.name.toLowerCase();
      if (seen[key]) return;
      seen[key] = true;
      kept.push({ id: '', code: t.code, name: t.name, conf: t.conf, size: t.size, mode: t.mode, note: t.note });
      added++;
    });
    p.topics = kept;
    M.assignTopicIds(p.topics);
    addSource('topics', name, res);
    changed((replace ? 'Replaced your topics: ' : 'Added ') + plural(added, 'topic') + '.', before);
  }

  function importCalendar(text, name) {
    if (text === null) { state.imports.calendar = { name: name, messages: [{ level: 'error', text: 'The file could not be read.' }] }; renderAll(); return; }
    var h = state.fromSample ? [realToday() - 7, realToday() + 365] : calendarHorizon();
    var res = M.readBusy(text, h[0], h[1]);
    state.imports.calendar = { name: name || 'calendar', messages: res.messages, count: res.busy.length };
    if (!res.busy.length && !res.allDay.length) { renderAll(); afterImport('[data-drop=calendar]', state.imports.calendar); return; }
    ensureOwn();
    var p = state.project;
    var seen = {};
    p.busy.forEach(function (b) { seen[b.day + '|' + b.start + '|' + b.end + '|' + b.label] = true; });
    res.busy.forEach(function (b) {
      var k = b.day + '|' + b.start + '|' + b.end + '|' + b.label;
      if (!seen[k]) { seen[k] = true; p.busy.push(b); }
    });
    var seenA = {};
    p.allDay.forEach(function (b) { seenA[b.day + '|' + b.label] = true; });
    res.allDay.forEach(function (b) { if (!seenA[b.day + '|' + b.label]) { seenA[b.day + '|' + b.label] = true; p.allDay.push(b); } });
    addSource('calendar', name, res);
    state.project = M.cleanProject(JSON.parse(M.projectFile(p)), realToday());
    changed('Added ' + res.busy.length + ' busy times from ' + (name || 'the calendar') + '.');
  }

  function importAvailability(text, name) {
    if (text === null) { state.imports.availability = { name: name, messages: [{ level: 'error', text: 'The file could not be read.' }] }; renderAll(); return; }
    var res = M.readAvailability(text, state.fromSample ? null : state.project.week, state.fromSample ? realToday() : state.today);
    state.imports.availability = { name: name || 'availability', messages: res.messages, count: res.rows };
    if (!res.rows) { renderAll(); afterImport('[data-drop=availability]', state.imports.availability); return; }
    ensureOwn();
    var p = state.project;
    p.week = res.week;
    p.overrides = res.overrides;
    addSource('availability', name, res);
    state.project = M.cleanProject(JSON.parse(M.projectFile(p)), realToday());
    changed('Read your week and ' + res.overrides.length + ' dated changes.');
  }

  function openProjectText(text, name) {
    if (text === null) { toast('That file could not be read.'); return; }
    var r = M.readProject(text, realToday());
    if (!r.project) {
      state.imports.exams = { name: name, messages: r.messages, count: 0 };
      state.view = 'exams';
      renderAll();
      toast(r.messages[0].text);
      return;
    }
    state.imports = { exams: null, topics: null, calendar: null, availability: null };
    setOwn(r.project);
    state.view = state.project.done.length ? 'progress' : 'plan';
    renderAll();
    toast('Opened ' + (name || 'the plan') + '.');
  }

  // ------------------------------------------------------------------
  // Rendering: hero, stickers, banner
  // ------------------------------------------------------------------

  function examColour(code) {
    var plan = state.plan;
    for (var i = 0; i < plan.exams.length; i++) if (plan.exams[i].code === code) return plan.exams[i].colour;
    var codes = [];
    state.project.exams.forEach(function (e) { if (codes.indexOf(e.code) < 0) codes.push(e.code); });
    var k = codes.indexOf(code);
    return k < 0 ? 5 : k % 6;
  }

  function isDone(id) {
    var d = state.project.done;
    for (var i = 0; i < d.length; i++) if (d[i].id === id) return true;
    return false;
  }

  function verdictLabel(v) {
    return { ok: 'On track', tight: 'Tight', behind: 'Behind', short: 'Not enough time', sat: 'Done', today: 'Exam today' }[v] || v;
  }

  // The words beside today's page: what this is, or whose plan it is once it is yours.
  function renderSay() {
    $('#hero-say').innerHTML = state.fromSample
      ? '<p class="lede">Load your exams, your topics and the hours you have. Get a plan that says what to revise each day.</p>' +
        '<div class="hero-actions"><button type="button" class="btn btn-marker" data-action="start-own">Use your own timetable</button><button type="button" class="btn btn-ghost" data-action="open-project">Open a saved plan</button></div>'
      : '<p class="lede">' + esc(state.project.name || 'Your revision plan') + '</p>' +
        '<div class="hero-actions"><button type="button" class="btn" data-action="save-project">Save plan file</button><button type="button" class="btn btn-ghost" data-action="open-project">Open a saved plan</button>' +
        '<button type="button" class="btn btn-ghost" data-action="start-own">Start a blank plan</button></div>';
  }

  var PEN = '<svg class="pen" viewBox="0 0 250 70" aria-hidden="true"><defs><filter id="penfall" x="-10%" y="-60%" width="130%" height="280%"><feGaussianBlur stdDeviation="5"/></filter></defs><g transform="translate(14 42) rotate(-9)">' +
    '<rect x="14" y="10" width="196" height="26" rx="9" fill="#211a45" opacity=".42" filter="url(#penfall)"/><path d="M22 4 L4 9 V17 L22 24 Z" fill="#35305c"/><path d="M4 9 L-6 12 V15 L4 17 Z" fill="#ffd400"/>' +
    '<rect x="20" y="-1" width="58" height="30" rx="6" fill="#e6bd00"/><rect x="70" y="0" width="140" height="28" rx="8" fill="#ffe74a"/><rect x="70" y="3" width="136" height="7" rx="3.5" fill="#fff" opacity=".55"/><rect x="70" y="20" width="138" height="8" rx="4" fill="#dcb400" opacity=".55"/></g></svg>';

  // Today's page: the answer to "what do I do today", ready to tick.
  function renderToday() {
    var st = state.status, sm = state.summary, plan = state.plan, today = state.today, list = st.todaySessions;
    var h = ['<div class="today-head"><h2>Today</h2><span class="today-date">' + esc(M.fmtLong(today)) + '</span></div>'];
    if (state.project.asOf !== null && !state.fromSample) h.push('<p class="small">This date was set by hand. <button type="button" class="btn-link" data-action="real-today">Use the real date</button></p>');
    if (!plan.exams.length) {
      h.push('<p class="today-sum">Your sessions for each day appear here. Three things to load:</p><ol class="steps">' +
        '<li><b>Your exam timetable.</b> A file from your student portal, or paste it.</li><li><b>Your topics</b>, and how confident you are in each.</li><li><b>Your time</b>: a normal week, days off, your calendar.</li></ol>' +
        '<div class="today-foot"><button type="button" class="btn btn-small btn-marker" data-go="exams">Start with your exams</button></div>');
      $('#today').innerHTML = h.join('');
      return;
    }
    var sat = plan.exams.filter(function (e) { return e.day === today; });
    var left = list.filter(function (s) { return !isDone(s.id); });
    h.push('<p class="today-sum">' + (list.length ? (left.length ? '<b>' + esc(plural(list.length, 'session') + ', ' + M.fmtDur(sm.todayMin)) + '</b>' : '<b>All done.</b> ' + esc(M.fmtDur(sm.todayMin)) + ' of revision finished.')
      : (sat.length ? '' : 'Nothing planned today.')) + '</p>');
    sat.forEach(function (e) { h.push('<p><span class="exam-mark">Exam</span> <b>' + esc(e.code + ' ' + e.name) + '</b> at ' + M.fmtTime(e.start) + (e.room ? ', ' + esc(e.room) : '') + '. Good luck.</p>'); });
    if (list.length) {
      // A long day keeps to the page: what is left comes first, and the plan has the rest.
      var show = list.length > 6 ? left.concat(list.filter(function (s) { return isDone(s.id); })).slice(0, 6).sort(function (a, b) { return a.start - b.start; }) : list;
      h.push('<ul class="today-list">' + show.map(function (s) {
        var done = isDone(s.id), next = left.length && s.id === left[0].id;
        return '<li class="ts m' + plan.byExam[s.exam].colour + (done ? ' is-done' : '') + (next ? ' is-next' : '') + (state.just === s.id ? ' just' : '') + '"><label><input type="checkbox" class="tick" data-id="' + esc(s.id) + '"' + (done ? ' checked' : '') + ' aria-label="Done: ' + esc(M.sessionTitle(s)) + '">' +
          '<span class="ts-time">' + M.fmtTime(s.start) + '</span><span class="ts-main">' + (next ? '<span class="ts-now">' + (left.length === list.length ? 'Start here' : 'Next') + '</span><br>' : '') + '<span class="ts-name swipe">' + esc(s.kind === 'paper' ? 'Past paper' : s.title) + '</span>' +
          '<span class="ts-sub"><b>' + esc(s.code) + '</b> ' + M.fmtDur(s.min) + '. ' + esc(s.detail) + '</span></span></label>' + (done && s.kind === 'review' ? rateHtml(s, done) : '') + '</li>';
      }).join('') + '</ul>');
      if (show.length < list.length) h.push('<p class="small"><button type="button" class="btn-link" data-go="progress">See all ' + list.length + ' sessions</button></p>');
    } else {
      var ahead = plan.sessions.filter(function (s) { return s.day > today; })[0];
      if (ahead) h.push('<p>Next: <b>' + esc(M.sessionTitle(ahead)) + '</b>, ' + esc(M.fmtDay(ahead.day)) + ' at ' + M.fmtTime(ahead.start) + '.</p>');
    }
    var missed = st.missed.length;
    h.push('<div class="today-foot"><p><b>' + esc(verdictLabel(st.verdict)) + '</b>' + (missed ? ': ' + plural(missed, 'earlier session') + ' not ticked off' : list.length ? ': ' + M.fmtDur(sm.todayDone) + ' done today' : '') + '</p>' +
      '<button type="button" class="btn-link" data-go="progress">' + (missed ? 'Catch up' : 'See your progress') + '</button></div>' + PEN);
    $('#today').innerHTML = h.join('');
  }

  function renderStickers() {
    var st = state.status, seen = false;
    $('#stickers').innerHTML = st.exams.map(function (r) {
      var n = r.daysLeft, sat = r.verdict === 'sat', id = '';
      if (!sat && !seen) { seen = true; id = ' id="hero-count"'; }
      return '<div class="sticker m' + r.colour + (sat ? ' sat' : '') + '" title="' + esc(r.code + ' ' + r.name + ', ' + M.fmtDay(r.day) + ' at ' + M.fmtTime(r.start)) + '"><span class="n"' + id + '>' + (sat ? 'sat' : n === 0 ? 'today' : n) + '</span>' +
        '<span class="c">' + (sat || n === 0 ? '' : n === 1 ? 'day to ' : 'days to ') + '<b>' + esc(r.code) + '</b></span><span class="dt">' + esc(M.fmtShort(r.day)) + '</span></div>';
    }).join('');
  }

  var lastBanner = null;
  function renderBanner() {
    var b = $('#banner'), p = state.project, html = '';
    if (state.fromSample) {
      html = '<div class="note-strip"><span>This is an <b>invented</b> student\'s plan, as if today were <b>' + esc(M.fmtDay(state.today)) + '</b>. Tick things, change things, see what happens.</span>' +
        (kept(STORE) ? '<button type="button" class="btn-link" data-action="my-plan">Back to your own plan</button>'
          : kept(BEFORE) ? '<button type="button" class="btn-link" data-action="last-plan">Bring back your last plan</button>'
            : '<button type="button" class="btn-link" data-action="try-messy">Try a messy pasted timetable</button>') + '</div>';
    } else if (state.aside && kept(BEFORE)) {
      html = '<div class="note-strip"><span>The plan you had before this one is kept in this browser.</span><button type="button" class="btn-link" data-action="last-plan">Bring it back</button></div>';
    } else if (state.restored) {
      html = '<div class="note-strip"><span>Welcome back: this is your plan as you left it in this browser. Save the plan file now and then to keep it safe.</span>' +
        '<span class="btn-row"><button type="button" class="btn-link" data-action="show-sample">Show the sample instead</button></span></div>';
    }
    if (html !== lastBanner) { b.innerHTML = html; lastBanner = html; }
  }

  // ------------------------------------------------------------------
  // View 1: exams and topics
  // ------------------------------------------------------------------

  function notesHtml(list) {
    if (!list || !list.length) return '';
    var shown = list.slice(0, 30);
    var more = list.length - shown.length;
    return '<ul class="notes">' + shown.map(function (m) { return '<li class="' + esc(m.level) + '">' + esc(m.text) + '</li>'; }).join('') +
      (more ? '<li class="info">And ' + more + ' more ' + (more === 1 ? 'note' : 'notes') + ' like these.</li>' : '') + '</ul>';
  }

  function importReport(imp, what) {
    if (!imp) return '';
    var head = imp.count ? [{ level: 'ok', text: 'Read ' + imp.count + ' ' + what + (imp.count === 1 ? '' : 's') + ' from ' + imp.name + '.' }] : [];
    return notesHtml(head.concat(imp.messages));
  }

  function renderExams() {
    var p = state.project, plan = state.plan;
    var h = [];
    h.push('<div class="view-head"><div><h2>Exams and topics</h2><p class="intro">Load your exam timetable and list what each exam covers, with how confident you feel (1 is weak, 5 is strong) and how big each topic is. Weak and big topics are planned first.</p></div>' +
      '<div class="btn-row"><button type="button" class="btn btn-small" data-action="save-project">Save plan file</button><button type="button" class="btn btn-small" data-action="open-project">Open a plan file</button></div></div>');
    if (state.pending) {
      var pr = state.pending.res;
      var mine = [];
      p.topics.forEach(function (t) { if (mine.indexOf(t.code) < 0 && pr.exams.some(function (e) { return e.code === t.code; })) mine.push(t.code); });
      h.push('<div class="sticky pink" style="margin:0 0 26px;max-width:900px"><b>That is a big timetable.</b> ' + esc(state.pending.name) + ' lists ' + pr.exams.length.toLocaleString('en-GB') +
        ' exams, far more than one student sits (it looks like the whole university\'s). Type your module codes and only those are kept.' +
        '<form class="field-row" data-form="keep-modules" style="margin-top:10px"><div class="field" style="flex:1;min-width:200px"><label for="keep-codes">Your module codes</label><input type="text" id="keep-codes" value="' + esc(mine.join(', ')) + '" placeholder="ECO3112, FIN3020, LAW3207"></div>' +
        '<button type="submit" class="btn btn-small btn-marker">Keep only these</button><button type="button" class="btn-link" data-action="drop-pending">Cancel</button></form></div>');
    }
    var checks = M.checkInputs(p, plan, state.today);
    if (p.exams.length) {
      h.push('<div class="sticky ' + (checks.some(function (c) { return c.level === 'error'; }) ? 'pink' : checks.length ? '' : 'green') + ' checks-note" style="margin:0 0 26px;max-width:900px"><b>Checks</b> ' +
        (checks.length ? '<span class="small">' + checks.length + (checks.length === 1 ? ' thing' : ' things') + ' to look at before you rely on the plan:</span>' + notesHtml(checks) : '<span class="small">Nothing looks wrong with your exams, topics or hours.</span>') + '</div>');
    }
    h.push('<div class="cols">');
    h.push('<div class="card"><div class="card-head"><h3>Your exam timetable</h3><span class="tag">CSV, web page, pasted or .ics</span></div><div class="card-body">' +
      '<div class="drop" data-drop="exams"><p class="drop-title">Drop the file here, or paste the table</p>' +
      '' + foldTag('fmt-exams', '', false) + '<summary>What it can read</summary><p class="formats">A student-portal export (CSV or TSV), the timetable page saved from your browser (.html), a table copied from a web page or PDF, loose lines such as "ECO3112 Behavioural Economics 13/01/2027 14:00 2h", or your personal exam calendar (.ics). UK, US and ISO dates, "TBC" dates, rooms and repeated headers are all fine.</p></details>' +
      '<label for="exam-text" class="visually-hidden">Paste your exam timetable</label><textarea id="exam-text" placeholder="Module code, Title, Date, Start time, Duration, Room"></textarea>' +
      '<div class="btn-row" style="margin-top:10px"><button type="button" class="btn btn-small btn-marker" data-action="read-exams">Read the timetable</button>' +
      '<span class="btn btn-small file-btn">Choose a file<input type="file" id="exam-file" accept=".csv,.tsv,.txt,.ics,.html,.htm,text/csv,text/calendar,text/plain,text/html" aria-label="Choose an exam timetable file"></span>' +
      '<button type="button" class="btn-link" data-action="template-exams">CSV template</button><button type="button" class="btn-link" data-action="try-messy">Try a messy paste</button></div>' +
      importReport(state.imports.exams, 'exam') + '</div></div></div>');
    h.push('<div class="card"><div class="card-head"><h3>Your topics</h3><span class="tag">List or CSV</span></div><div class="card-body">' +
      '<div class="drop" data-drop="topics"><p class="drop-title">Paste a list, or drop a CSV</p>' +
      '' + foldTag('fmt-topics', '', false) + '<summary>What it can read</summary><p class="formats">One topic per line under a module heading, with confidence and size in brackets: "Prospect theory (2, L)". Sizes are S, M, L or hours ("3h"). Or a CSV with Module, Topic, Confidence and Size columns.</p></details>' +
      '<label for="topic-text" class="visually-hidden">Paste your topics</label><textarea id="topic-text" placeholder="ECO3112 Behavioural Economics&#10;- Prospect theory (2, L)&#10;- Mental accounting (3, M)"></textarea>' +
      '<div class="btn-row" style="margin-top:10px"><button type="button" class="btn btn-small btn-marker" data-action="read-topics">Add these topics</button>' +
      '<button type="button" class="btn btn-small" data-action="replace-topics">Replace all topics</button>' +
      '<span class="btn btn-small file-btn">Choose a file<input type="file" id="topic-file" accept=".csv,.tsv,.txt,text/csv,text/plain" aria-label="Choose a topics file"></span>' +
      '<button type="button" class="btn-link" data-action="template-topics">CSV template</button><button type="button" class="btn-link" data-action="try-list">Try a pasted list</button></div>' +
      importReport(state.imports.topics, 'topic') +
      (state.imports.topics && state.imports.topics.count && plan.sessions.length ? '<p class="next-step"><b>Your plan is ready.</b> <button type="button" class="btn-link" data-go="time">Set the hours you have</button> or <button type="button" class="btn-link" data-go="plan">see the plan</button>.</p>' : '') + '</div></div></div>');
    h.push('</div>');

    // The exams, editable.
    h.push('<h3 class="sec">Exams <span class="muted small" style="font-family:var(--body);font-weight:400;margin-left:6px">' + p.exams.length + ' listed</span></h3>');
    if (!p.exams.length) {
      h.push('<p class="sticky" style="max-width:520px">No exams yet. Paste or load your timetable above, or add one by hand below.</p>');
    } else {
      h.push('<div class="exam-list"><div class="exam-row head"><span>Module</span><span>Title</span><span>Date</span><span>Start</span><span>Length</span><span class="room-cell">Room</span><span></span></div>');
      p.exams.forEach(function (e, i) {
        var cls = 'exam-row m' + examColour(e.code) + (e.day === null ? ' tbc' : '') + (e.day !== null && e.day < state.today ? ' past' : '');
        var label = e.code + ' ' + e.name;
        h.push('<div class="' + cls + '"><span class="code">' + esc(e.code) + (e.resit ? ' <span class="tag">resit</span>' : '') + '</span>' +
          '<span class="name-cell"><input type="text" value="' + esc(e.name) + '" data-exam="' + i + '" data-field="name" aria-label="Title of ' + esc(e.code) + '"></span>' +
          '<span><input type="date" value="' + (e.day === null ? '' : M.isoDay(e.day)) + '" data-exam="' + i + '" data-field="day" aria-label="Date of ' + esc(label) + '">' + (e.day === null ? '<span class="tag red">date TBC</span>' : '') + '</span>' +
          '<span><input type="time" value="' + M.fmtTime(e.start) + '" data-exam="' + i + '" data-field="start" aria-label="Start time of ' + esc(label) + '"></span>' +
          '<span class="unit"><input type="number" min="15" max="1440" step="15" value="' + e.duration + '" data-exam="' + i + '" data-field="duration" aria-label="Length in minutes of ' + esc(label) + '"><em>min</em></span>' +
          '<span class="room-cell"><input type="text" value="' + esc(e.room) + '" data-exam="' + i + '" data-field="room" aria-label="Room for ' + esc(label) + '" placeholder="Room"></span>' +
          '<span class="del-cell"><button type="button" class="btn-x" data-action="del-exam" data-i="' + i + '" aria-label="Remove ' + esc(label) + '">×</button></span></div>');
      });
      h.push('</div>');
    }
    h.push('<form class="field-row" data-form="add-exam" style="margin-top:14px"><div class="field"><label for="ne-code">Module code</label><input type="text" id="ne-code" placeholder="ABC1234" size="10" required></div>' +
      '<div class="field"><label for="ne-name">Title</label><input type="text" id="ne-name" placeholder="Module title"></div>' +
      '<div class="field"><label for="ne-day">Date</label><input type="date" id="ne-day"></div>' +
      '<div class="field"><label for="ne-start">Start</label><input type="time" id="ne-start" value="09:30"></div>' +
      '<div class="field"><label for="ne-dur">Minutes</label><input type="number" id="ne-dur" value="120" min="15" max="1440" step="15" style="width:90px"></div>' +
      '<button type="submit" class="btn btn-small">Add exam</button></form>');

    // Topics by module.
    var codes = [];
    p.exams.forEach(function (e) { if (codes.indexOf(e.code) < 0) codes.push(e.code); });
    p.topics.forEach(function (t) { if (codes.indexOf(t.code) < 0) codes.push(t.code); });
    h.push('<h3 class="sec">Topics <span class="muted small" style="font-family:var(--body);font-weight:400;margin-left:6px">' + p.topics.length + ' in ' + codes.length + ' modules</span></h3>');
    h.push('<p class="small muted" style="max-width:60em">First learning time = size × a confidence factor (1: 150%, 2: 125%, 3: 100%, 4: 75%, 5: 50%), in ' + p.settings.learnMin + '-minute sessions. "Quick" gives a topic one short look and one review instead; "Drop" leaves it out.</p>');
    h.push('<div class="module-cards">');
    var s = p.settings;
    codes.forEach(function (code) {
      var ex = null;
      p.exams.forEach(function (e) { if (e.code === code && ex === null) ex = e; });
      var list = [];
      p.topics.forEach(function (t, i) { if (t.code === code) list.push([t, i]); });
      var mins = 0;
      list.forEach(function (x) { if (x[0].mode !== 'drop') mins += M.learnSessions(x[0], s) * M.learnLength(x[0], s); });
      var mine = p.exams.filter(function (e) { return e.code === code; });
      var when = ex ? (ex.day === null ? 'Exam date to be confirmed' : 'Exam ' + esc(M.fmtDay(ex.day)) + ' at ' + M.fmtTime(ex.start)) : '<span class="tag red">no exam for this module</span>';
      if (mine.length > 1) when = mine.length + ' exams: ' + mine.map(function (e) { return e.day === null ? 'date to be confirmed' : esc(M.fmtShort(e.day)); }).join(', ');
      h.push(foldTag('topics-' + code, 'card mod m' + examColour(code), wide.matches || !list.length) + '<summary><h3>' + esc(code) + ' ' + esc(sharedTitle(mine)) + '</h3><span class="aside small muted">' + when + '<br>' + plural(list.length, 'topic') + ', ' + hoursText(mins) + ' to learn</span></summary><div class="card-body">');
      if (!list.length) h.push('<p class="small muted">No topics yet for this module.</p>');
      list.forEach(function (x) {
        var t = x[0], i = x[1];
        var conf = '<span class="conf c' + t.conf + '" role="group" aria-label="Confidence in ' + esc(t.name) + '">';
        for (var c = 1; c <= 5; c++) conf += '<button type="button" data-topic="' + i + '" data-conf="' + c + '" aria-pressed="' + (t.conf === c) + '" aria-label="Confidence ' + c + ' of 5">' + c + '</button>';
        conf += '</span>';
        var sizeOpts = ['XS', 'S', 'M', 'L', 'XL'].map(function (k) { var v = M.SIZES[k.toLowerCase()]; return '<option value="' + v + '"' + (t.size === v ? ' selected' : '') + '>' + k + ' (' + M.fmtDur(v) + ')</option>'; });
        if ([60, 120, 180, 300, 420].indexOf(t.size) < 0) sizeOpts.push('<option value="' + t.size + '" selected>' + M.fmtDur(t.size) + '</option>');
        var lm = t.mode === 'drop' ? 0 : M.learnSessions(t, s) * M.learnLength(t, s);
        h.push('<div class="topic-row' + (t.mode === 'drop' ? ' drop-mode' : t.mode === 'quick' ? ' quick-mode' : '') + '"><span class="tname"><input type="text" value="' + esc(t.name) + '" data-topic="' + i + '" data-field="name" aria-label="Topic name"></span>' +
          '<span class="opts">' + conf +
          ' <select data-topic="' + i + '" data-field="size" aria-label="Size of ' + esc(t.name) + '">' + sizeOpts.join('') + '</select>' +
          ' <select data-topic="' + i + '" data-field="mode" aria-label="How to plan ' + esc(t.name) + '"><option value="full"' + (t.mode === 'full' ? ' selected' : '') + '>Full</option><option value="quick"' + (t.mode === 'quick' ? ' selected' : '') + '>Quick</option><option value="drop"' + (t.mode === 'drop' ? ' selected' : '') + '>Drop</option></select>' +
          ' <span class="hours">' + (t.mode === 'drop' ? 'left out' : M.fmtDur(lm)) + '</span></span>' +
          '<span class="tdel"><button type="button" class="btn-x" data-action="del-topic" data-i="' + i + '" aria-label="Remove ' + esc(t.name) + '">×</button></span></div>');
      });
      h.push('<form class="add-topic" data-form="add-topic" data-code="' + esc(code) + '"><label class="visually-hidden" for="nt-' + esc(code) + '">New topic for ' + esc(code) + '</label><input type="text" id="nt-' + esc(code) + '" placeholder="Add a topic, e.g. Elasticity (2, M)"><button type="submit" class="btn btn-small">Add</button></form>');
      h.push('</div></details>');
    });
    h.push('</div>');
    if (p.topics.length) h.push('<p style="margin-top:18px"><button type="button" class="btn-link" data-action="clear-topics">Remove all topics</button></p>');
    $('#view-exams').innerHTML = h.join('');
  }

  // ------------------------------------------------------------------
  // View 2: your time
  // ------------------------------------------------------------------

  function renderTime() {
    var p = state.project, s = p.settings;
    var h = [];
    h.push('<div class="view-head"><div><h2>Your time</h2><p class="intro">Tell the planner when you can revise: a normal week, the days that are different, and your calendar of lectures, shifts and matches. Sessions are only placed in free time inside your window, up to your hours for the day.</p></div></div>');
    h.push('<div class="cols">');
    // Weekly template
    var wk = ['<div class="card"><div class="card-head"><h3>A normal week</h3><span class="tag">window and hours</span></div><div class="card-body">'];
    var typical = typicalBusy();
    p.week.forEach(function (w, i) {
      var bar = '<span class="window-bar" aria-hidden="true"><span style="left:' + (w.from / 14.4) + '%;width:' + ((w.to - w.from) / 14.4) + '%"></span>' +
        (typical[i] || []).map(function (b) { return '<span class="busy" style="left:' + (b[0] / 14.4) + '%;width:' + ((b[1] - b[0]) / 14.4) + '%"></span>'; }).join('') +
        '<i style="left:' + (720 / 14.4) + '%"></i></span>';
      wk.push('<div class="week-row"><span class="wd">' + M.WD3[i] + '</span>' +
        '<input type="time" value="' + M.fmtTime(Math.min(w.from, 1439)) + '" data-week="' + i + '" data-field="from" aria-label="' + M.WEEKDAYS[i] + ': earliest start">' +
        '<input type="time" value="' + M.fmtTime(Math.min(w.to, 1439)) + '" data-week="' + i + '" data-field="to" aria-label="' + M.WEEKDAYS[i] + ': latest finish">' +
        '<span class="unit"><input type="number" min="0" max="16" step="0.5" value="' + M.tenths(w.minutes).replace(/\.0$/, '') + '" data-week="' + i + '" data-field="hours" aria-label="' + M.WEEKDAYS[i] + ': hours of revision"><em>h</em></span>' + bar + '</div>');
    });
    var weekMin = 0;
    p.week.forEach(function (w) { weekMin += w.minutes; });
    wk.push('<p class="small muted" style="margin-top:8px">Up to <b class="mono">' + hoursText(weekMin) + '</b> a week. The bar shows the window from midnight to midnight; grey stripes are a typical week of your calendar.</p></div></div>');
    h.push(wk.join(''));
    // Overrides
    var ov = ['<div class="card"><div class="card-head"><h3>Days that are different</h3><span class="tag">' + p.overrides.length + ' set</span></div><div class="card-body">'];
    ov.push('<form class="field-row" data-form="add-override"><div class="field"><label for="ov-from">From</label><input type="date" id="ov-from" required></div><div class="field"><label for="ov-to">To (optional)</label><input type="date" id="ov-to"></div>' +
      '<div class="field"><label for="ov-hours">Hours</label><input type="number" id="ov-hours" value="0" min="0" max="16" step="0.5" style="width:80px"></div><div class="field" style="flex:1"><label for="ov-label">Why</label><input type="text" id="ov-label" placeholder="Travelling home"></div>' +
      '<button type="submit" class="btn btn-small">Add</button></form><p class="hint">0 hours blocks the day. Missed a day or ill? Block it and the plan moves round it.</p>');
    var horizonFrom = Math.min(p.planFrom, state.today) - 7;
    var shown = p.overrides.filter(function (v) { return v.day >= horizonFrom; });
    shown.forEach(function (v) {
      ov.push('<div class="ov-row"><span class="d">' + esc(M.fmtDay(v.day)) + '</span><span class="mono">' + (v.minutes ? hoursText(v.minutes) : '<span class="tag red">blocked</span>') + '</span>' +
        '<span class="l">' + esc(v.label || '') + (v.from !== undefined ? ' <span class="muted small">(' + M.fmtTime(v.from) + ' to ' + M.fmtTime(Math.min(v.to === undefined ? 1440 : v.to, 1440)) + ')</span>' : '') + '</span>' +
        '<button type="button" class="btn-x" data-action="del-override" data-day="' + v.day + '" aria-label="Remove the change on ' + esc(M.fmtDay(v.day)) + '">×</button></div>');
    });
    if (!shown.length) ov.push('<p class="small muted">None yet.</p>');
    ov.push('</div></div>');
    h.push(ov.join(''));
    h.push('</div>');

    // Calendar import and availability file
    h.push('<div class="cols" style="margin-top:30px">');
    var cal = ['<div class="card"><div class="card-head"><h3>Busy times from your calendar or rota</h3><span class="tag">.ics or CSV</span></div><div class="card-body">' +
      '<div class="drop" data-drop="calendar"><p class="drop-title">Drop a calendar file or a shift rota</p>' + foldTag('fmt-calendar', '', false) + '<summary>What it can read</summary><p class="formats">Your university timetable feed, or an export from your phone or computer calendar (.ics): weekly repeats, skipped dates, moved and cancelled events are followed, and all-day entries are listed but not counted as busy. Or a rota as CSV with a date, a start and a finish (or hours) on each row; shifts past midnight carry on into the next day. Load as many as you have.</p></details>' +
      '<div class="btn-row"><span class="btn btn-small btn-marker file-btn">Choose a calendar or rota<input type="file" id="cal-file" accept=".ics,.csv,.tsv,.txt,text/calendar,text/csv" aria-label="Choose a calendar or rota file"></span>' +
      (p.busy.length ? '<button type="button" class="btn-link" data-action="clear-busy">Remove all busy times</button>' : '') + '</div>' + importReport(state.imports.calendar, 'busy time') + '</div>'];
    var summ = M.busySummary(p.busy.filter(function (b) { return b.day >= horizonFrom; }));
    if (summ.length) {
      cal.push('<h4>What is in your calendar</h4><ul class="busy-list">' + summ.slice(0, 12).map(function (b) {
        return '<li><span>' + esc(b.label) + '<span class="muted small"> · ' + (b.count === 1 ? 'once' : b.count + ' times') + ', ' + esc(M.fmtShort(b.first)) + (b.last !== b.first ? ' to ' + esc(M.fmtShort(b.last)) : '') + '</span></span><span class="mono small">' + hoursText(b.minutes) + '</span></li>';
      }).join('') + '</ul>' + (summ.length > 12 ? '<p class="small muted">and ' + (summ.length - 12) + ' more.</p>' : ''));
    }
    var allDay = {};
    p.allDay.forEach(function (a) { if (a.day >= state.today) (allDay[a.label] = allDay[a.label] || []).push(a.day); });
    var adKeys = Object.keys(allDay);
    if (adKeys.length) {
      cal.push('<h4>All-day entries (not counted as busy)</h4><ul class="busy-list">' + adKeys.slice(0, 8).map(function (k) {
        var ds = allDay[k];
        return '<li><span>' + esc(k) + '<span class="muted small"> · ' + esc(M.fmtShort(ds[0])) + (ds.length > 1 ? ' to ' + esc(M.fmtShort(ds[ds.length - 1])) + ' (' + ds.length + ' days)' : '') + '</span></span>' +
          '<button type="button" class="btn btn-small" data-action="block-allday" data-label="' + esc(k) + '">Block ' + (ds.length > 1 ? 'these days' : 'this day') + '</button></li>';
      }).join('') + '</ul>');
    }
    cal.push('</div></div>');
    h.push(cal.join(''));
    h.push('<div class="card"><div class="card-head"><h3>Your week as a file</h3><span class="tag">CSV</span></div><div class="card-body">' +
      '<div class="drop" data-drop="availability"><p class="drop-title">Load or save your availability</p>' + foldTag('fmt-week', '', false) + '<summary>What it can read</summary><p class="formats">Rows of Day, From, To, Hours, Note. A day is Mon to Sun ("weekdays" and "weekends" work too) or a date or range such as "24/12/2026 - 26/12/2026". Hours of 0 or "off" block the day.</p></details>' +
      '<div class="btn-row"><span class="btn btn-small file-btn">Choose a file<input type="file" id="avail-file" accept=".csv,.tsv,.txt,text/csv" aria-label="Choose an availability file"></span>' +
      '<button type="button" class="btn btn-small" data-action="save-availability">Save my week as CSV</button></div>' + notesHtml(state.imports.availability && state.imports.availability.messages) + '</div></div></div>');
    h.push('</div>');

    // Settings
    var preset = PRESETS.filter(function (x) { return x[1] === s.learnMin && x[2] === s.reviewMin && x[3] === s.breakMin; })[0];
    h.push('' + foldTag('settings', 'card sec') + '<summary><h3>How sessions are sized and paced</h3></summary><div class="card-body"><div class="settings-grid">' +
      '<div class="field"><label for="set-preset">Session style</label><select id="set-preset">' + PRESETS.map(function (x) { return '<option value="' + x[0] + '"' + (preset && preset[0] === x[0] ? ' selected' : '') + '>' + esc(x[4]) + '</option>'; }).join('') +
      (preset ? '' : '<option value="" selected>Your own lengths</option>') + '</select><span class="hint">Sets the three lengths below in one go.</span></div>' +
      setting('learnMin', 'Learning session (minutes)', s.learnMin, 15, 180, 5, 'New material, in one sitting.') +
      setting('reviewMin', 'Review session (minutes)', s.reviewMin, 10, 90, 5, 'Test yourself on a topic, then fill the gaps.') +
      setting('breakMin', 'Break between sessions (minutes)', s.breakMin, 0, 60, 5, 'Time between sessions.') +
      setting('taperDays', 'Stop new topics (days before each exam)', s.taperDays, 1, 10, 1, 'The last days are for reviews, past papers and a final review.') +
      setting('papers', 'Past papers per exam', s.papers, 0, 6, 1, 'Timed, as long as the exam (up to ' + M.fmtDur(s.paperMax) + ').') +
      setting('maxShare', 'Most of a day on one module (%)', s.maxShare, 25, 100, 5, 'Keeps modules mixed in every day.') +
      setting('busyGap', 'Gap around commitments (minutes)', s.busyGap, 0, 120, 5, 'Travel and a breather around lectures and shifts.') +
      '<div class="field"><label for="set-examDay">On an exam day</label><select id="set-examDay" data-setting="examDay"><option value="after"' + (s.examDay === 'after' ? ' selected' : '') + '>Revise after the exam, half the hours</option><option value="off"' + (s.examDay === 'off' ? ' selected' : '') + '>No revision</option><option value="normal"' + (s.examDay === 'normal' ? ' selected' : '') + '>Normal hours around the exam</option></select><span class="hint">What else happens on the day of an exam.</span></div>' +
      '<div class="field"><label for="set-pace">With time to spare</label><select id="set-pace" data-setting="pace"><option value="spread"' + (s.pace === 'spread' ? ' selected' : '') + '>Spread new topics out at a steady pace</option><option value="early"' + (s.pace === 'early' ? ' selected' : '') + '>Learn everything as early as possible</option></select><span class="hint">Steady keeps days lighter and leaves reviews for the last weeks.</span></div>' +
      '<div class="field"><label for="set-planFrom">Plan starts on</label><input type="date" id="set-planFrom" value="' + M.isoDay(p.planFrom) + '" data-setting="planFrom"' + (p.done.length ? ' disabled' : '') + '><span class="hint">' + (p.done.length ? 'Fixed once you have ticked sessions off; use Re-plan instead.' : 'Usually today.') + '</span></div>' +
      '</div><p class="alone" style="margin-top:18px"><button type="button" class="btn-link" data-action="reset-settings">Back to the defaults</button></p></div></details>');
    $('#view-time').innerHTML = h.join('');
  }

  // The title a module's exams share: "Biology" for "Biology Paper 1" and
  // "Biology Paper 2".
  function sharedTitle(exams) {
    if (!exams.length) return '';
    var words = exams[0].name.split(' ');
    exams.forEach(function (e) {
      var w = e.name.split(' '), k = 0;
      while (k < words.length && k < w.length && words[k].toLowerCase() === w[k].toLowerCase()) k++;
      words = words.slice(0, k);
    });
    while (words.length && /^(paper|part|unit|component|-|:)$/i.test(words[words.length - 1])) words.pop();
    return words.length ? words.join(' ') : exams[0].name;
  }

  var PRESETS = [
    ['classic', 50, 25, 10, 'Classic: 50 min sessions, 10 min breaks'],
    ['pomodoro', 25, 15, 5, 'Short bursts: 25 min sessions, 5 min breaks'],
    ['long', 90, 30, 15, 'Long focus: 90 min sessions, 15 min breaks']
  ];

  function setting(key, label, value, min, max, step, hint) {
    return '<div class="field"><label for="set-' + key + '">' + esc(label) + '</label><input type="number" id="set-' + key + '" data-setting="' + key + '" value="' + value + '" min="' + min + '" max="' + max + '" step="' + step + '"><span class="hint">' + esc(hint) + '</span></div>';
  }

  // The busy times of the coming week laid onto weekdays, for the week bars.
  function typicalBusy() {
    var out = [[], [], [], [], [], [], []];
    var p = state.project;
    var from = state.today, to = state.today + 6;
    p.busy.forEach(function (b) { if (b.day >= from && b.day <= to) out[M.weekday(b.day)].push([b.start, b.end]); });
    return out;
  }

  // ------------------------------------------------------------------
  // View 3: the plan
  // ------------------------------------------------------------------

  function sessionsByDay() {
    var by = {};
    state.plan.sessions.forEach(function (s) { (by[s.day] = by[s.day] || []).push(s); });
    return by;
  }

  function legendHtml() {
    return '<div class="legend">' + state.plan.exams.map(function (e) {
      return '<span class="sw m' + e.colour + '"><b>' + esc(e.code) + '</b>' + esc(e.name) + '</span>';
    }).join('') + '<span class="key">Solid is learning, pale is a review, striped is a past paper, outlined is a final review. ' + (state.planMode === 'calendar' ? '<span class="wide-only">\u2713 is ticked off, and a</span><span class="phone-only">Grey blocks are in the past, a thin bar marks a final-review day, and a</span> red ring is an exam.' : 'A red box is an exam.') + '</span></div>';
  }

  // Everything you can carry away from the plan, in one place.
  function takeHtml() {
    return '<div class="card take plan-tools no-print"><div class="card-head"><h3>Take it with you</h3></div><div class="card-body"><div class="btn-row"><button type="button" class="btn btn-small" data-action="ics-all">Calendar file (.ics)</button>' +
      '<label class="alarm-pick"><span>Reminders</span><select id="alarm" aria-label="Reminder before each session in the calendar file"><option value="0"' + (state.alarm === 0 ? ' selected' : '') + '>none</option><option value="10"' + (state.alarm === 10 ? ' selected' : '') + '>10 min before</option><option value="30"' + (state.alarm === 30 ? ' selected' : '') + '>30 min before</option></select></label></div>' +
      '<div class="btn-row" style="margin-top:10px"><button type="button" class="btn btn-small" data-action="print">' + (state.planMode === 'week' ? 'Print this week' : 'Print wall planner') + '</button><button type="button" class="btn btn-small" data-action="markdown">Checklist (.md)</button><button type="button" class="btn btn-small" data-action="csv">Sessions (CSV)</button></div></div></div>';
  }

  function renderPlan() {
    var plan = state.plan, p = state.project, sm = state.summary;
    var h = [];
    h.push('<div class="print-head"><h2>' + esc(p.name) + '</h2><span>Revision wall planner · made ' + esc(M.fmtDay(p.planFrom)) + ' · Exam season</span></div>');
    h.push('<div class="view-head"><div><h2>Your plan</h2><p class="intro">' + (plan.sessions.length ?
      plural(plan.sessions.length, 'session') + ' on ' + plural(sm.studyDays, 'day') + ', ' + esc(M.fmtShort(plan.from)) + ' to ' + esc(M.fmtShort(plan.last)) + ': ' + hoursText(sm.learnMin) + ' learning, ' + hoursText(sm.reviewMin) + ' reviews, ' + hoursText(sm.paperMin) + ' past papers, ' + hoursText(sm.finalMin) + ' final reviews.'
      : 'No sessions yet. Load your exam timetable and topics under <button type="button" class="btn-link" data-go="exams">Exams and topics</button>.') + '</p></div>' +
      (plan.exams.length ? '<span class="seg no-print" role="group" aria-label="Show the plan as">' + ['calendar', 'week', 'list'].map(function (m) {
        return '<button type="button" data-mode="' + m + '" aria-pressed="' + (state.planMode === m) + '">' + m.charAt(0).toUpperCase() + m.slice(1) + '</button>';
      }).join('') + '</span>' : '') + '</div>');
    if (plan.notes.length) h.push(notesHtml(plan.notes.map(function (n) { return { level: n.level, text: n.text }; })));
    if (!plan.exams.length) {
      h.push('<div class="card" style="max-width:640px;margin-top:20px"><div class="card-head"><h3>Three steps to a plan</h3></div><div class="card-body"><ol class="steps">' +
        '<li><b>Your exam timetable.</b> Drop the file from your student portal, or paste the table. <button type="button" class="btn-link" data-go="exams">Exams and topics</button></li>' +
        '<li><b>Your topics</b>, with how confident you feel about each. Same place.</li>' +
        '<li><b>Your time</b>: a normal week, days off, and your calendar or rota. <button type="button" class="btn-link" data-go="time">Your time</button></li></ol>' +
        '<p class="small muted" style="margin-top:12px">The plan appears here as soon as there is an exam with a date. Or <button type="button" class="btn-link" data-action="show-sample">look at the sample again</button>.</p></div></div>');
      $('#view-plan').innerHTML = h.join('');
      return;
    }
    h.push(legendHtml());
    var by = sessionsByDay();
    if (state.planMode === 'list') {
      h.push(listHtml(by) + takeHtml());
      $('#view-plan').innerHTML = h.join('');
      return;
    }
    if (state.planMode === 'week') {
      h.push(weekHtml() + takeHtml());
      $('#view-plan').innerHTML = h.join('');
      // On a phone the week is wider than the screen: start at today, not Monday.
      var strip = $('.wscroll'), now = $('.wday.is-today');
      if (now && strip.scrollWidth > strip.clientWidth) strip.scrollLeft += now.getBoundingClientRect().left - strip.getBoundingClientRect().left - 56;
      return;
    }
    if (state.selected === null || state.selected < plan.from || state.selected > plan.last) state.selected = Math.min(Math.max(state.today, plan.from), plan.last);
    h.push('<div class="cols-side"><div class="months">' + monthsHtml(by) + '</div><div class="stack day-detail no-print">' + dayDetailHtml(state.selected, by) + weekChartHtml() + takeHtml() + '</div></div>');
    $('#view-plan').innerHTML = h.join('');
  }

  // The plan as a timetable for one week: your window, busy times, exams and
  // sessions placed by the clock.
  function weekStartFor(day) { return day - M.weekday(day); }

  function weekHtml() {
    var plan = state.plan, p = state.project;
    var first = weekStartFor(plan.from), last = weekStartFor(plan.last);
    if (state.weekStart === null || state.weekStart < first || state.weekStart > last) state.weekStart = Math.min(Math.max(weekStartFor(state.today), first), last);
    var ws = state.weekStart;
    var days = [];
    for (var i = 0; i < 7; i++) days.push(ws + i);
    var lo = 24 * 60, hi = 0;
    days.forEach(function (d) {
      var w = M.dayWindow(p, d);
      if (!w.blocked) { lo = Math.min(lo, w.from); hi = Math.max(hi, w.to); }
    });
    plan.sessions.forEach(function (se) { if (se.day >= ws && se.day < ws + 7) { lo = Math.min(lo, se.start); hi = Math.max(hi, se.end); } });
    plan.exams.forEach(function (e) { if (e.day >= ws && e.day < ws + 7) { lo = Math.min(lo, e.start); hi = Math.max(hi, e.start + e.duration); } });
    if (hi <= lo) { lo = 9 * 60; hi = 18 * 60; }
    var h0 = Math.floor(lo / 60), h1 = Math.min(24, Math.ceil(hi / 60));
    var PX = 44;
    var height = (h1 - h0) * PX;
    function y(min) { return ((min - h0 * 60) * PX / 60).toFixed(1); }
    function hgt(a, b) { return Math.max(12, (Math.min(b, h1 * 60) - Math.max(a, h0 * 60)) * PX / 60).toFixed(1); }
    var h = ['<div class="week-nav no-print"><button type="button" class="btn btn-small" data-action="week-prev"' + (ws <= first ? ' disabled' : '') + '>Previous week</button>' +
      '<b class="wk-label">Week of ' + esc(M.fmtDay(ws)) + '</b><button type="button" class="btn btn-small" data-action="week-next"' + (ws >= last ? ' disabled' : '') + '>Next week</button>' +
      '<button type="button" class="btn-link" data-action="week-this">This week</button></div>'];
    h.push('<p class="print-only">Week of ' + esc(M.fmtDay(ws)) + '</p>');
    h.push('<div class="wscroll"><div class="wgrid" style="--rows:' + (h1 - h0) + '">');
    h.push('<div class="wtimes" style="height:' + height + 'px">');
    for (var hr = h0; hr < h1; hr++) h.push('<span style="top:' + y(hr * 60) + 'px">' + M.fmtTime(hr * 60) + '</span>');
    h.push('</div>');
    days.forEach(function (d) {
      var info = plan.days[d - plan.from];
      var w = M.dayWindow(p, d);
      var mins = 0;
      plan.sessions.forEach(function (se) { if (se.day === d) mins += se.min; });
      h.push('<div class="wday' + (d === state.today ? ' is-today' : '') + '"><button type="button" class="wdh2" data-action="week-day" data-day="' + d + '" aria-label="' + esc(M.fmtLong(d) + ': show in the calendar') + '">' +
        '<b>' + M.WD3[M.weekday(d)] + ' ' + M.ymdFromDay(d)[2] + '</b><span>' + (mins ? M.fmtHours(mins) : info && info.blocked ? 'off' : '') + '</span></button>');
      h.push('<div class="wcol" style="height:' + height + 'px">');
      for (var r = h0; r < h1; r++) h.push('<i class="hl-line" style="top:' + y(r * 60) + 'px"></i>');
      if (w.blocked || !info) h.push('<div class="wblock off" style="top:0;height:' + height + 'px"><span>' + esc(!info ? '' : (w.label || 'day off')) + '</span></div>');
      else h.push('<div class="wwin" style="top:' + y(Math.max(w.from, h0 * 60)) + 'px;height:' + hgt(w.from, w.to) + 'px"></div>');
      p.busy.forEach(function (b) {
        if (b.day !== d || b.end <= h0 * 60 || b.start >= h1 * 60) return;
        h.push('<div class="wblock busy" style="top:' + y(Math.max(b.start, h0 * 60)) + 'px;height:' + hgt(b.start, b.end) + 'px" title="' + esc(M.fmtTime(b.start) + '-' + M.fmtTime(b.end) + ' ' + b.label) + '"><span>' + esc(b.label) + '</span></div>');
      });
      plan.exams.forEach(function (e) {
        if (e.day !== d) return;
        h.push('<div class="wblock exam" style="top:' + y(e.start) + 'px;height:' + hgt(e.start, e.start + e.duration) + 'px"><span>EXAM ' + esc(e.code) + ' ' + M.fmtTime(e.start) + '</span></div>');
      });
      plan.sessions.forEach(function (se) {
        if (se.day !== d) return;
        h.push('<div class="wblock sess m' + plan.byExam[se.exam].colour + ' k-' + se.kind + (isDone(se.id) ? ' done' : '') + '" style="top:' + y(se.start) + 'px;height:' + hgt(se.start, se.end) + 'px" title="' + esc(M.fmtTime(se.start) + '-' + M.fmtTime(se.end) + ' ' + M.sessionTitle(se)) + '">' +
          '<span><b>' + esc(se.code.replace(/[0-9]+[A-Z]?$/, '')) + '</b> ' + esc(se.kind === 'paper' ? 'past paper' : se.title) + '</span></div>');
      });
      h.push('</div></div>');
    });
    h.push('</div></div><p class="small muted" style="margin-top:8px">Pale blue: your revision window · grey: busy (lectures, shifts, matches) · red: exams · highlighter: sessions.</p>');
    return h.join('');
  }

  function monthsHtml(by) {
    var plan = state.plan, today = state.today;
    var examOn = {};
    plan.exams.forEach(function (e) { (examOn[e.day] = examOn[e.day] || []).push(e); });
    var dayInfo = {};
    plan.days.forEach(function (d) { dayInfo[d.day] = d; });
    var start = M.ymdFromDay(plan.from), end = M.ymdFromDay(plan.last);
    var out = [];
    var y = start[0], m = start[1];
    while (y < end[0] || (y === end[0] && m <= end[1])) {
      var first = M.dayFromYmd(y, m, 1), dim = M.daysInMonth(y, m), lead = M.weekday(first);
      var hrs = 0;
      for (var q = first; q < first + dim; q++) (by[q] || []).forEach(function (s) { hrs += s.min; });
      var h = ['<section class="month" aria-label="' + M.MONTHS[m - 1] + ' ' + y + '"><h3>' + M.MONTHS[m - 1] + ' ' + y + '<span class="mono">' + hoursText(hrs) + ' planned</span></h3><div class="mgrid">'];
      M.WD3.forEach(function (w) { h.push('<div class="wdh" aria-hidden="true">' + w + '</div>'); });
      // Only the weeks that touch the plan are drawn.
      var gridStart = Math.max(first - lead, plan.from - M.weekday(plan.from));
      var gridEnd = Math.min(first + dim - 1 + (6 - M.weekday(first + dim - 1)), plan.last + (6 - M.weekday(plan.last)));
      for (var b = gridStart; b < first; b++) h.push('<div class="cell out" aria-hidden="true"></div>');
      for (var d = 0; d < dim; d++) {
        var day = first + d;
        if (day < gridStart || day > gridEnd) continue;
        var info = dayInfo[day];
        var inPlan = !!info;
        var list = by[day] || [];
        var cls = 'cell' + (inPlan ? '' : ' out') + (day === today ? ' today' : '') + (day < today ? ' past' : '') + (info && info.blocked ? ' blocked' : '');
        var inner = '<span class="dn">' + (d + 1) + '</span>';
        var mins = 0;
        list.forEach(function (s) { mins += s.min; });
        if (mins) inner += '<span class="hrs">' + M.tenths(mins).replace(/\.0$/, '') + 'h</span>';
        (examOn[day] || []).forEach(function (e) { inner += '<span class="exam-mark"><span>' + esc(e.code) + '</span></span>'; });
        if (info && info.reserved.length) inner += '<span class="res-mark m' + plan.byExam[info.reserved[0]].colour + '"><span>Final review ' + esc(info.reserved.map(function (id) { return plan.byExam[id].code; }).join(' + ')) + '</span></span>';
        if (info && info.blocked && !list.length) inner += '<span class="why">' + esc(info.label || 'off') + '</span>';
        var shown = info && info.reserved.length ? list.slice(0, 2) : list.slice(0, 5);
        shown.forEach(function (s) {
          inner += '<span class="chip m' + plan.byExam[s.exam].colour + ' k-' + s.kind + (isDone(s.id) ? ' done' : '') + '"><span class="cc">' + esc(s.code.replace(/[0-9]+[A-Z]?$/, '')) + '</span><span class="ck">' + esc(s.kind === 'paper' ? 'past paper' : s.title) + '</span></span>';
        });
        if (list.length > shown.length) inner += '<span class="more">+' + (list.length - shown.length) + ' more</span>';
        var label = M.fmtDay(day) + ': ' + (list.length ? plural(list.length, 'session') + ', ' + M.fmtDur(mins) : 'no sessions') + ((examOn[day] || []).length ? ', exam ' + examOn[day].map(function (e) { return e.code; }).join(' and ') : '');
        if (inPlan) h.push('<button type="button" class="' + cls + '" data-day="' + day + '" aria-pressed="' + (state.selected === day) + '" aria-label="' + esc(label) + '">' + inner + '</button>');
        else h.push('<div class="' + cls + '" aria-hidden="true">' + inner + '</div>');
      }
      for (var t = first + dim; t <= gridEnd; t++) h.push('<div class="cell out" aria-hidden="true"></div>');
      h.push('</div></section>');
      out.push(h.join(''));
      m++;
      if (m > 12) { m = 1; y++; }
    }
    return out.join('');
  }

  function ratingOf(id) {
    var d = state.project.done;
    for (var i = 0; i < d.length; i++) if (d[i].id === id) return d[i].rating || 0;
    return 0;
  }

  function rateHtml(s, done) {
    var r = ratingOf(s.id);
    return '<span class="rate" role="group" aria-label="How did the review of ' + esc(s.title) + ' go?">' + [1, 2, 3].map(function (k) {
      return '<button type="button" class="r' + k + '" data-rate="' + k + '" data-id="' + esc(s.id) + '" aria-pressed="' + (done && r === k) + '">' + (k === 1 ? 'Shaky' : k === 2 ? 'OK' : 'Solid') + '</button>';
    }).join('') + '</span>';
  }

  function sessionRow(s, allowTick) {
    var done = isDone(s.id);
    return '<div class="sess m' + state.plan.byExam[s.exam].colour + (done ? ' is-done' : '') + (state.just === s.id ? ' just' : '') + '"><input type="checkbox" class="tick" data-id="' + esc(s.id) + '"' + (done ? ' checked' : '') + (allowTick ? '' : ' disabled') + ' aria-label="Done: ' + esc(M.sessionTitle(s)) + '">' +
      '<span class="t">' + M.fmtTime(s.start) + '–' + M.fmtTime(s.end) + '</span><span class="what"><b class="swipe">' + esc(s.kind === 'paper' ? 'Past paper' : s.title) + '</b>' +
      '<span class="det"><b>' + esc(s.code) + '</b> ' + esc(s.detail) + '</span>' + (s.kind === 'review' && allowTick ? rateHtml(s, done) : '') + '</span></div>';
  }

  function dayDetailHtml(day, by) {
    var plan = state.plan;
    var info = plan.days[day - plan.from];
    var list = by[day] || [];
    var h = ['<div class="card"><div class="card-head"><h3>' + esc(M.fmtLong(day)) + '</h3>' + (day === state.today ? '<span class="tag hl m0">today</span>' : '') + '</div><div class="card-body">'];
    plan.exams.forEach(function (e) {
      if (e.day === day) h.push('<p><span class="exam-mark">Exam</span> <b>' + esc(e.code + ' ' + e.name) + '</b> at <span class="mono">' + M.fmtTime(e.start) + '</span>' + (e.room ? ', ' + esc(e.room) : '') + (e.seat ? ', seat ' + esc(e.seat) : '') + '</p>');
    });
    if (info && info.reserved.length) h.push('<p class="small"><b>Kept for ' + esc(info.reserved.map(function (id) { return plan.byExam[id].code; }).join(' and ')) + '</b>: a light final review of every topic, weakest first. Nothing new today.</p>');
    if (!list.length) h.push('<p class="muted">' + (info && info.blocked ? 'No revision: ' + esc(info.label || 'a day off') + '.' : 'Nothing planned.') + '</p>');
    list.forEach(function (s) { h.push(sessionRow(s, true)); });
    if (info) h.push('<p class="small muted" style="margin-top:10px">Up to ' + M.fmtDur(info.cap) + ' of revision this day; ' + M.fmtDur(info.used) + ' planned' + (info.spare >= 25 ? ', ' + M.fmtDur(info.spare) + ' spare' : '') + '.</p>');
    h.push('<div class="btn-row" style="margin-top:6px"><button type="button" class="btn btn-small" data-action="copy-day" data-day="' + day + '">Copy as text</button><button type="button" class="btn btn-small" data-action="ics-day" data-day="' + day + '">This day (.ics)</button></div>');
    h.push('</div></div>');
    return h.join('');
  }

  function weekChartHtml() {
    var plan = state.plan;
    var weeks = [];
    var start = plan.from - M.weekday(plan.from);
    for (var w = start; w <= plan.last; w += 7) {
      var parts = {}, cap = 0, tot = 0;
      for (var d = w; d < w + 7; d++) {
        var info = plan.days[d - plan.from];
        if (info) cap += info.cap;
      }
      plan.sessions.forEach(function (s) { if (s.day >= w && s.day < w + 7) { parts[s.exam] = (parts[s.exam] || 0) + s.min; tot += s.min; } });
      weeks.push({ w: w, parts: parts, cap: cap, tot: tot });
    }
    var max = 1;
    weeks.forEach(function (x) { max = Math.max(max, x.cap, x.tot); });
    var h = [foldTag('hours', 'card wchart-card') + '<summary><h3>Hours each week</h3></summary><div class="card-body"><p class="small muted" style="margin-top:0">The bar is what is planned. The black line is all the time you have.</p><div class="wchart">'];
    weeks.forEach(function (x) {
      var segs = plan.exams.map(function (e) { var v = x.parts[e.id] || 0; return v ? '<span class="m' + e.colour + '" style="width:' + (v * 100 / max) + '%" title="' + esc(e.code + ': ' + M.fmtHours(v)) + '"></span>' : ''; }).join('');
      h.push('<div class="wbar"><span class="wl">w/c ' + esc(M.fmtShort(x.w).slice(4)) + '</span><span class="track" role="img" aria-label="' + esc('Week of ' + M.fmtShort(x.w) + ': ' + M.fmtHours(x.tot) + ' planned of ' + M.fmtHours(x.cap) + ' available') + '">' + segs + '<i class="cap" style="left:' + (x.cap * 100 / max) + '%"></i></span><span class="wv">' + M.fmtHours(x.tot) + '</span></div>');
    });
    h.push('</div></div></details>');
    return h.join('');
  }

  function listHtml(by) {
    var plan = state.plan;
    var h = ['<div class="table-wrap"><table class="sess-table"><thead><tr><th scope="col">Done</th><th scope="col">Time</th><th scope="col">Module</th><th scope="col">What</th><th scope="col">Topic</th></tr></thead><tbody>'];
    // A week at a time keeps the page short; the whole plan is one press away.
    var from = state.listAll ? plan.from : Math.min(Math.max(state.today, plan.from), plan.last), to = state.listAll ? plan.last : Math.min(from + 6, plan.last);
    for (var d = from; d <= to; d++) {
      var list = by[d] || [];
      var exams = plan.exams.filter(function (e) { return e.day === d; });
      if (!list.length && !exams.length) continue;
      h.push('<tr class="dayrow"><td colspan="5">' + esc(M.fmtLong(d)) + (exams.length ? ' · <span style="color:var(--red)">EXAM ' + esc(exams.map(function (e) { return e.code + ' at ' + M.fmtTime(e.start); }).join(', ')) + '</span>' : '') + '</td></tr>');
      list.forEach(function (s) {
        var done = isDone(s.id);
        h.push('<tr><td><input type="checkbox" class="tick" data-id="' + esc(s.id) + '"' + (done ? ' checked' : '') + ' aria-label="Done: ' + esc(M.sessionTitle(s)) + '"></td><td class="t">' + M.fmtTime(s.start) + '–' + M.fmtTime(s.end) + '</td><td><span class="tag hl m' + plan.byExam[s.exam].colour + '">' + esc(s.code) + '</span></td><td><span class="lk">' + esc(M.KIND_WORD[s.kind]) + '</span><div class="small muted">' + esc(s.detail) + '</div></td><td>' + esc(s.kind === 'paper' ? '' : s.title) + '</td></tr>');
      });
    }
    h.push('</tbody></table></div>');
    if (from > plan.from || to < plan.last || state.listAll) h.push('<p style="margin-top:20px"><button type="button" class="btn" data-action="list-all">' + (state.listAll ? 'Show only the week ahead' : 'Show the whole plan, ' + plural(plan.sessions.length, 'session')) + '</button></p>');
    return h.join('');
  }

  // ------------------------------------------------------------------
  // View 4: progress
  // ------------------------------------------------------------------

  function renderProgress() {
    var p = state.project, plan = state.plan, st = state.status, today = state.today;
    var h = [];
    h.push('<div class="view-head"><div><h2>Progress</h2><p class="intro">Tick sessions off as you do them. If a day goes wrong, re-plan from today: everything you have done stays done, and what is left is spread over the days you still have.</p></div>' +
      '<div class="field today-field"><label for="today-is">Today is</label><input type="date" id="today-is" value="' + M.isoDay(today) + '"><span class="hint">' + (p.asOf !== null ? 'Set by hand (the real date is ' + esc(M.fmtShort(realToday())) + '). <button type="button" class="btn-link" data-action="real-today">Use the real date</button>' : 'Change it to see the plan on another day.') + '</span></div></div>');
    h.push('<div class="cols-3">');
    // Today
    if (!plan.exams.length) {
      h.push('<p class="sticky" style="max-width:560px">Nothing to track yet. Load your exam timetable and topics under <button type="button" class="btn-link" data-go="exams">Exams and topics</button>, and your sessions for each day appear here to tick off.</p>');
      $('#view-progress').innerHTML = h.join('');
      return;
    }
    var t = ['<div class="card" style="grid-column:span 2"><div class="card-head"><h3>Today, ' + esc(M.fmtShort(today)) + '</h3>' + (state.summary.todayMin ? '<span class="mono small">' + M.fmtDur(state.summary.todayDone) + ' of ' + M.fmtDur(state.summary.todayMin) + ' done</span>' : '') + '</div><div class="card-body">'];
    plan.exams.forEach(function (e) { if (e.day === today) t.push('<p><span class="exam-mark">Exam</span> <b>' + esc(e.code + ' ' + e.name) + '</b> at <span class="mono">' + M.fmtTime(e.start) + '</span>' + (e.room ? ', ' + esc(e.room) : '') + '. Good luck.</p>'); });
    if (!st.todaySessions.length) t.push('<p class="muted">Nothing planned today.' + (today < plan.from ? ' The plan starts on ' + esc(M.fmtShort(plan.from)) + '.' : '') + '</p>');
    st.todaySessions.forEach(function (s) { t.push(sessionRow(s, true)); });
    if (st.todaySessions.length) t.push('<div class="btn-row" style="margin-top:10px"><button type="button" class="btn btn-small" data-action="copy-day" data-day="' + today + '">Copy today as text</button><button type="button" class="btn btn-small" data-action="ics-day" data-day="' + today + '">Today (.ics)</button></div>');
    t.push('</div></div>');
    h.push(t.join(''));
    // Re-plan
    var missedN = st.missed.length, missedMin = 0;
    st.missed.forEach(function (s) { missedMin += s.min; });
    h.push('<div class="card"><div class="card-head"><h3>Fell behind?</h3></div><div class="card-body">' +
      (missedN ? '<p><b class="mono">' + missedN + '</b> ' + (missedN === 1 ? 'session' : 'sessions') + ' (' + hoursText(missedMin) + ') from ' + esc(M.fmtShort(p.planFrom)) + ' to ' + esc(M.fmtShort(today - 1)) + ' are not ticked off.</p>' : '<p>Nothing missed since the plan was made on ' + esc(M.fmtShort(p.planFrom)) + '.</p>') +
      (st.shakyNew ? '<p><b class="mono">' + st.shakyNew + '</b> ' + (st.shakyNew === 1 ? 'review was' : 'reviews were') + ' shaky since then: re-planning brings ' + (st.shakyNew === 1 ? 'that topic' : 'those topics') + ' back the next day.</p>' : '') +
      '<div class="btn-row"><button type="button" class="btn btn-small btn-marker" data-action="replan">Re-plan from today</button></div>' +
      '<p class="hint" style="margin-top:8px">Re-planning keeps every tick, files the unticked sessions as missed, and rebuilds the rest of the plan from today with the same rules.</p>' +
      '<div class="btn-row" style="margin-top:8px"><button type="button" class="btn btn-small" data-action="block-today">Can\'t revise today: block it and re-plan</button></div></div></div>');
    h.push('</div>');

    // On track?
    h.push('<h3 class="sec">On track for each exam?</h3><p class="small muted" style="max-width:60em">Hours needed are what the rules ask for: first learning, three spaced reviews and a final review per topic, plus ' + p.settings.papers + ' past papers. Done and still planned are set against that.</p>');
    if (!st.exams.length) h.push('<p class="sticky" style="max-width:520px">No exams to track yet.</p>');
    h.push('<div class="track-cards">');
    st.exams.forEach(function (r, i) {
      var max = Math.max(r.need, r.done + r.ahead + r.missed, 1);
      var pct = function (v) { return (v * 100 / max) + '%'; };
      var shortMin = Math.max(0, r.need - r.done - r.ahead);
      var bar = '<div class="hbar m' + r.colour + '" role="img" aria-label="' + esc(r.code + ': ' + M.fmtHours(r.done) + ' done, ' + M.fmtHours(r.ahead) + ' still planned, ' + M.fmtHours(r.need) + ' needed') + '">' +
        '<span class="done" style="width:' + pct(r.done) + '"></span><span class="ahead" style="width:' + pct(r.ahead) + '"></span>' + (r.missed ? '<span class="missed" style="width:' + pct(r.missed) + '"></span>' : '') +
        (shortMin && r.verdict !== 'sat' && r.verdict !== 'today' ? '<span class="short" style="width:' + pct(shortMin) + '"></span>' : '') + '<i class="need" style="left:calc(' + pct(r.need) + ' - 2px)"></i></div>';
      // On track with hours left over means only third reviews were left out: no alarm.
      var spare = r.verdict === 'ok';
      if (spare) bar = bar.replace('class="short"', 'class="short spare"');
      var fix = '';
      if (r.verdict === 'short') {
        var names = r.quick.map(function (id) { var tp = null; p.topics.forEach(function (x) { if (x.id === id) tp = x; }); return tp ? tp.name + ' (confidence ' + tp.conf + ')' : id; });
        fix = '<div class="fix"><b>What to drop or shorten</b><ul>' +
          (names.length ? '<li>Give your strongest topics a quick look and one review instead of full learning: ' + esc(names.join(', ')) + '. That frees about ' + hoursText(r.quickSaves) + '. <button type="button" class="btn-link" data-action="quick-apply" data-exam="' + esc(r.id) + '">Do this</button></li>' : '') +
          (r.extraDays ? '<li>Or find room for <b class="mono">' + r.extraSessions + '</b> more ' + p.settings.learnMin + '-minute ' + (r.extraSessions === 1 ? 'session' : 'sessions') + ' before new topics stop on ' + esc(M.fmtShort(plan.byExam[r.id].learnBy)) + ': ' + M.fmtDur(p.settings.learnMin + p.settings.breakMin) + ' more on ' + (r.extraSessions === 1 ? 'one' : r.extraSessions) + ' of the ' + r.extraDays + ' free days, under <button type="button" class="btn-link" data-go="time">Your time</button>.</li>' : '') +
          '<li>Or set a topic you can afford to lose to "Drop" under <button type="button" class="btn-link" data-go="exams">Exams and topics</button>.</li></ul></div>';
      }
      h.push('<div class="card ontrack m' + r.colour + ' mod"><div class="card-head"><div><h3>' + esc(r.code) + ' ' + esc(r.name) + '</h3><div class="when">' + esc(M.fmtDay(r.day)) + ' · ' + (r.verdict === 'sat' ? 'sat' : r.daysLeft === 0 ? 'today' : r.daysLeft + (r.daysLeft === 1 ? ' day' : ' days') + ' to go') + '</div></div><span class="verdict ' + r.verdict + '">' + esc(r.headline) + '</span></div><div class="card-body">' +
        bar + '<div class="hkey"><span>Needed <b>' + hoursText(r.need) + '</b></span><span>Done <b>' + hoursText(r.done) + '</b></span><span>Still planned <b>' + hoursText(r.ahead) + '</b></span>' + (r.missed ? '<span>Missed <b>' + hoursText(r.missed) + '</b></span>' : '') + (shortMin && r.verdict !== 'sat' && r.verdict !== 'today' ? (spare ? '<span>Later reviews with no room <b>' + hoursText(shortMin) + '</b></span>' : '<span style="color:var(--red)">Short <b>' + hoursText(shortMin) + '</b></span>') : '') + '</div>' +
        '<ul class="reasons">' + r.reasons.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' + fix + '</div></div>');
    });
    h.push('</div>');

    // How you keep to the plan, by weekday
    var ad = M.adherence(p, plan, today);
    if (ad.days >= 3) {
      h.push('<h3 class="sec">How you keep to the plan</h3><p class="small muted" style="max-width:60em">From your ticks and missed sessions over ' + plural(ad.days, 'day') + ': you have done <b class="mono">' + ad.pct + '%</b> of the time planned. A plan you can keep beats an ambitious one you cannot.</p><div class="card" style="max-width:760px"><div class="card-body"><div class="wchart">');
      ad.weekdays.forEach(function (w) {
        if (!w.planned) return;
        h.push('<div class="wbar"><span class="wl">' + M.WEEKDAYS[w.weekday] + 's</span><span class="track" role="img" aria-label="' + esc(M.WEEKDAYS[w.weekday] + 's: ' + w.pct + '% of ' + M.fmtHours(w.planned) + ' planned done over ' + w.days + ' days') + '">' +
          '<span class="m2" style="width:' + w.pct + '%"></span></span><span class="wv">' + w.pct + '%</span></div>');
      });
      h.push('</div>');
      ad.weekdays.forEach(function (w) {
        if (w.suggest === null) return;
        h.push('<p class="fix">On ' + M.WEEKDAYS[w.weekday] + 's you have done about ' + M.fmtHours(Math.floor(w.done / w.days)) + ' of the ' + M.fmtHours(p.week[w.weekday].minutes) + ' planned. ' +
          '<button type="button" class="btn-link" data-action="set-weekday" data-wd="' + w.weekday + '" data-min="' + w.suggest + '">Plan ' + (w.suggest ? M.fmtHours(w.suggest) : 'no revision') + ' on ' + M.WEEKDAYS[w.weekday] + 's</button> so the plan fits what you really do.</p>');
      });
      h.push('<p class="small muted">Weekdays need at least two days of history before the app suggests a change.</p></div></div>');
    }

    // The last two weeks
    h.push('<h3 class="sec">The last two weeks</h3><div class="streak">');
    var by = sessionsByDay();
    var doneByDay = {};
    p.done.forEach(function (d) { doneByDay[d.day] = (doneByDay[d.day] || 0) + d.min; });
    var missedByDay = {};
    p.missed.forEach(function (d) { missedByDay[d.day] = (missedByDay[d.day] || 0) + d.min; });
    for (var d = today - 13; d <= today; d++) {
      var planned = 0, undone = 0;
      (by[d] || []).forEach(function (s) { planned += s.min; if (!isDone(s.id)) undone += s.min; });
      var dn = doneByDay[d] || 0, ms = (missedByDay[d] || 0) + (d < today ? undone : 0);
      var cls = dn && !ms ? 'full' : dn && ms ? 'part' : ms ? 'miss' : 'none';
      h.push('<div class="sday ' + cls + (d === today ? ' now' : '') + '" title="' + esc(M.fmtDay(d) + ': ' + M.fmtDur(dn) + ' done' + (ms ? ', ' + M.fmtDur(ms) + ' missed' : '')) + '"><span class="d">' + esc(M.fmtShort(d).slice(0, 3)) + ' ' + M.ymdFromDay(d)[2] + '</span><span class="v">' + (dn ? M.tenths(dn).replace(/\.0$/, '') + 'h' : ms ? '×' : '–') + '</span><span class="k">' + (cls === 'none' && planned ? 'to do' : ({ full: 'done', part: 'part', miss: 'missed', none: 'free' })[cls]) + '</span></div>');
    }
    h.push('</div><p class="small muted" style="margin-top:8px">Green: everything done · half yellow: some done · red stripes: missed · grey: nothing planned.</p>');
    if (p.missed.length) {
      h.push('<details class="fold" style="margin-top:14px"><summary>' + plural(p.missed.length, 'session') + ' filed as missed when you re-planned</summary><ul class="small">' +
        p.missed.slice(-40).map(function (m) { return '<li>' + esc(M.fmtShort(m.day)) + ': ' + esc(m.title) + '</li>'; }).join('') + '</ul></details>');
    }
    h.push('<div class="btn-row" style="margin-top:22px"><button type="button" class="btn btn-small" data-action="save-project">Save plan file</button><button type="button" class="btn btn-small" data-action="status-csv">On-track table (CSV)</button><button type="button" class="btn btn-small" data-action="ics-ahead">Sessions from today (.ics)</button></div>');
    $('#view-progress').innerHTML = h.join('');
  }

  // ------------------------------------------------------------------
  // View 5: the topic tracker
  // ------------------------------------------------------------------

  var STATE_ORDER = ['not started', 'learning', 'learnt', 'reviewing', 'ready', 'not planned', 'dropped'];

  function renderTopics() {
    var p = state.project, plan = state.plan, today = state.today;
    var rows = M.topicStatus(p, plan, today);
    var f = state.topicFilter;
    var counts = {};
    rows.forEach(function (r) { counts[r.state] = (counts[r.state] || 0) + 1; });
    var h = ['<div class="view-head"><div><h2>Topic tracker</h2><p class="intro">Every topic and where it stands on ' + esc(M.fmtShort(today)) + ': learning done and still planned, each review and how it went, and what comes next. Rate a review when you tick it off; once you re-plan, a shaky one brings the topic back the next day and a solid one stretches the gap.</p></div></div>'];
    h.push('<div class="state-counts">' + STATE_ORDER.filter(function (k) { return counts[k]; }).map(function (k) {
      return '<span class="state s-' + k.replace(' ', '-') + '">' + esc(k) + ': ' + counts[k] + '</span>';
    }).join('') + '</div>');
    var codes = [];
    rows.forEach(function (r) { if (codes.indexOf(r.code) < 0) codes.push(r.code); });
    h.push('<div class="filters"><div class="field"><label for="tf-code">Module</label><select id="tf-code" data-filter="code"><option value="">All modules</option>' +
      codes.map(function (c) { return '<option value="' + esc(c) + '"' + (f.code === c ? ' selected' : '') + '>' + esc(c) + '</option>'; }).join('') + '</select></div>' +
      '<div class="field"><label for="tf-state">State</label><select id="tf-state" data-filter="state"><option value="">Any state</option>' +
      STATE_ORDER.map(function (k) { return '<option value="' + esc(k) + '"' + (f.state === k ? ' selected' : '') + '>' + esc(k) + '</option>'; }).join('') + '</select></div></div>');
    if (!rows.length) h.push('<p class="sticky" style="max-width:520px">No topics yet. Add them under <button type="button" class="btn-link" data-go="exams">Exams and topics</button>.</p>');
    h.push('<div class="module-cards">');
    var shown = 0;
    codes.forEach(function (code) {
      if (f.code && f.code !== code) return;
      var list = rows.filter(function (r) { return r.code === code && (!f.state || r.state === f.state); });
      if (!list.length) return;
      shown += list.length;
      var ex = null;
      plan.exams.forEach(function (e) { if (e.code === code && ex === null) ex = e; });
      var col = examColour(code);
      h.push(foldTag('track-' + code, 'card mod m' + col, wide.matches || shown === list.length) + '<summary><h3>' + esc(code) + ' ' + esc(ex ? ex.name : '') + '</h3><span class="aside small muted">' + (ex ? 'Exam ' + esc(M.fmtDay(ex.day)) : 'No upcoming exam') + '</span></summary><div class="card-body"><table class="tt"><thead><tr><th scope="col">Topic</th><th scope="col">Learning</th><th scope="col">Reviews</th><th scope="col">Next</th><th scope="col">State</th></tr></thead><tbody>');
      list.forEach(function (r) {
        var blocks = '';
        for (var i = 0; i < r.learnTotal; i++) blocks += '<i class="' + (i < r.learnDone ? 'd' : i < r.learnDone + r.learnAhead ? '' : i < r.learnDone + r.learnAhead + r.learnMissed ? 'x' : 'n') + '"></i>';
        var dots = r.ratings.map(function (k) { return '<i class="r' + k + '" title="' + (k ? M.RATING_WORD[k] : 'not rated') + '"></i>'; }).join('');
        for (var j = 0; j < r.reviewsAhead; j++) dots += '<i class="p" title="planned"></i>';
        if (r.finalDone) dots += '<i class="f r3" title="final review done"></i>';
        else if (r.finalAhead) dots += '<i class="f p" title="final review planned"></i>';
        var next = r.next ? esc(M.fmtShort(r.next.day)) + ' ' + M.fmtTime(r.next.start) + ' <span class="muted">' + esc(M.KIND_WORD[r.next.kind].toLowerCase()) + '</span>' : '<span class="muted">nothing planned</span>';
        var confC = ['', '#ff9b8f', '#ffc27a', '#ffe74a', '#b8eb7d', '#82e297'][r.conf];
        var notFitted = Math.max(0, r.learnTotal - r.learnDone - r.learnAhead - r.learnMissed);
        var learnLabel = r.learnDone + ' of ' + r.learnTotal + ' learning sessions done' + (r.learnAhead ? ', ' + r.learnAhead + ' planned' : '') + (r.learnMissed ? ', ' + r.learnMissed + ' missed' : '') + (notFitted ? ', ' + notFitted + ' not fitted' : '');
        var revLabel = r.reviewsDone + ' reviews done' + (r.shaky ? ' (' + r.shaky + ' shaky)' : '') + ', ' + r.reviewsAhead + ' planned' + (r.finalDone ? ', final review done' : r.finalAhead ? ', final review planned' : '');
        h.push('<tr><td class="tn"><span class="cdot" style="background:' + confC + '" title="confidence ' + r.conf + '">' + r.conf + '</span>' + esc(r.name) + (r.mode === 'quick' ? ' <span class="tag">quick</span>' : '') + '</td>' +
          '<td><span class="blocks" role="img" aria-label="' + esc(learnLabel) + '">' + blocks + '</span></td>' +
          '<td><span class="dots" role="img" aria-label="' + esc(revLabel) + '">' + dots + '</span></td>' +
          '<td class="next">' + next + '</td><td><span class="state s-' + r.state.replace(' ', '-') + '">' + esc(r.state) + '</span></td></tr>');
      });
      h.push('</tbody></table></div></details>');
    });
    h.push('</div>');
    if (rows.length && !shown) h.push('<p class="muted">No topics match these filters.</p>');
    h.push('<p class="small muted" style="margin-top:14px">Learning: filled squares are done, open ones planned, striped ones missed (re-plan to fit them back in), red ones did not fit. Reviews: red was shaky, yellow OK, green solid, grey not rated; dashed circles are planned; the square is the final review.</p>');
    $('#view-topics').innerHTML = h.join('');
  }

  // ------------------------------------------------------------------
  // View 6: the rules in plain English
  // ------------------------------------------------------------------

  function renderRules() {
    var s = state.project.settings;
    var gaps = M.REVIEW_GAPS;
    var cards = [
      ['How long each topic needs', '<p>A topic\'s size is the first learning it needs at middling confidence: S is 2 hours, M is 3, L is 5 (XS 1, XL 7), or the hours you type. Confidence scales it: 1 needs 150%, 2 needs 125%, 3 needs 100%, 4 needs 75% and 5 needs 50%. That is rounded up to whole ' + s.learnMin + '-minute learning sessions. A topic marked Quick gets one ' + s.reviewMin + '-minute look and one review; Drop leaves it out.</p>'],
      ['Weak and heavy topics first', '<p>Within each module, topics are learnt in order of confidence (weakest first), then size (biggest first), then the order you listed them. So the topics most likely to go wrong get the most time and the most reviews.</p>'],
      ['Which module next', '<p>Every module aims to finish its new topics a week before they stop (see the taper), so its last topics still get reviews. The next learning session goes to the module with the least slack: the hours of free time left before that aim, minus the hours of learning it still needs. Early exams come first without starving later ones.</p>' +
        (s.pace === 'spread' ? '<p>When a module has time to spare, its new topics go at a steady pace that finishes them about two weeks before they stop, so days stay lighter and the last weeks are kept for reviews. (Choose "as early as possible" under Your time to use every free hour instead.)</p>' : '<p>New topics are learnt as early as your free time allows (you chose "as early as possible" under Your time).</p>')],
      ['Mixed, never one module all day', '<p>No module takes more than ' + s.maxShare + '% of a day\'s revision, and two sessions in a row are from different modules, whenever another module has something to do. A topic gets at most one session a day. These only relax when nothing else fits.</p>'],
      ['Spaced reviews at growing gaps', '<p>Once a topic is learnt, it comes back for ' + s.reviewMin + '-minute reviews ' + gaps.join(', ').replace(/, ([0-9]+)$/, ' and $1') + ' days apart, each gap counted from the review before. The first three reviews come before new learning (up to ' + s.reviewShare + '% of a day); later top-ups only fill spare time. A review that slips simply happens the next free day.</p>'],
      ['A taper into each exam', '<p>New topics stop ' + plural(s.taperDays, 'day') + ' before each exam. In the two weeks before it, ' + s.papers + ' timed past papers (as long as the exam, up to ' + M.fmtDur(s.paperMax) + ') are booked as late as possible, at most one a day and never on another exam\'s day.</p>'],
      ['The day before is kept for that exam', '<p>The day before each exam (or the nearest free day up to three days before) is kept for it: one final review of every topic, weakest first, and nothing new. On an exam day you ' + (s.examDay === 'after' ? 'revise only after the exam, for at most half your usual hours' : s.examDay === 'off' ? 'do no revision' : 'revise your normal hours around the exam') + '.</p>'],
      ['Your time comes first', '<p>Sessions only go inside your window for the day, up to your hours, never over a busy time from your calendar (with ' + s.busyGap + ' minutes either side) or within ' + s.examGap + ' minutes of an exam. Each session is followed by a ' + s.breakMin + '-minute break. Blocked days get nothing.</p>'],
      ['Shaky, OK or solid', '<p>When you tick a review off you can say how it went. Once you re-plan, a shaky review starts that topic\'s ladder of gaps again (it comes back the next day), OK moves it one step and solid moves it two. Unrated reviews count as OK.</p>'],
      ['Ticks, misses and re-planning', '<p>Ticking a session never moves the plan. Re-planning keeps every tick, files unticked past sessions as missed and builds the rest again from today with the same rules, counting what is already done (a topic half learnt carries on from where it was). Any change to your exams, topics or time re-plans from today in the same way.</p>'],
      ['On track, tight or short', '<p>Hours needed per exam are first learning, three spaced reviews and a final review per topic, plus the past papers. <b>Not enough time</b> means some first learning does not fit before new topics stop; you are shown which strong topics to switch to a quick look and how much extra time a day would cover it. <b>Tight</b> means a past paper, a final review or two spaced reviews could not fit. <b>Behind</b> means sessions before today were not ticked.</p>'],
      ['Same answer every time', '<p>The plan is deterministic: the same inputs always give the same plan, in this app and in the Python companion (the tests check they agree session by session and byte by byte). Nothing is random and nothing is sent anywhere.</p>'],
      ['What it cannot know', '<p>It does not know how hard a module really is, only what you tell it, and it cannot see past papers or mark schemes. Treat the plan as a well-organised starting point: change a confidence rating after a review that went badly and let it re-plan.</p>']
    ];
    var h = ['<div class="view-head"><div><h2>The rules</h2><p class="intro">The plan comes from a handful of plain rules applied the same way every time. The numbers below are your current settings (change them under <button type="button" class="btn-link" data-go="time">Your time</button>).</p></div></div><div class="rules">'];
    cards.forEach(function (c, i) { h.push(foldTag('rule-' + i, 'rule', wide.matches || i === 0) + '<summary>' + esc(c[0]) + '</summary>' + c[1] + '</details>'); });
    h.push('</div>');
    $('#view-rules').innerHTML = h.join('');
  }

  // ------------------------------------------------------------------
  // Render all and navigation
  // ------------------------------------------------------------------

  // Every change redraws the page, so the control that had the focus gets
  // it back afterwards (found again by its id or its data- attributes).
  function focusKey() {
    var a = document.activeElement, main = $('#main');
    if (!a || a === document.body || !main || !main.contains(a)) return null;
    if (a.id) return '#' + (window.CSS && CSS.escape ? CSS.escape(a.id) : a.id);
    var tag = a.tagName.toLowerCase(), sel = tag;
    for (var i = 0; i < a.attributes.length; i++) {
      var at = a.attributes[i];
      if (/^data-/.test(at.name) && at.name !== 'data-sure') sel += '[' + at.name + '="' + String(at.value).replace(/["\\]/g, '\\$&') + '"]';
    }
    return sel === tag ? null : sel;
  }

  // What is typed in a box but not yet read in or added is still there after a redraw or a look at another tab.
  var typed = {}, sent = [];
  function keepTyped() {
    $all('#exam-text, #topic-text, #keep-codes, [data-form] input').forEach(function (el) {
      if (el.id && el.value !== el.defaultValue) typed[el.id] = el.value; else delete typed[el.id];
    });
    sent.forEach(function (id) { delete typed[id]; });
  }

  function renderAll() {
    var key = focusKey();
    keepTyped();
    renderPage();
    Object.keys(typed).forEach(function (id) { var box = document.getElementById(id); if (box) box.value = typed[id]; });
    sent = [];
    if (!key) return;
    var el = null;
    try { el = document.querySelector(key); } catch (e) { el = null; }
    if (el && el !== document.activeElement && typeof el.focus === 'function') el.focus({ preventScroll: true });
  }

  function renderPage() {
    renderSay();
    renderToday();
    renderStickers();
    renderBanner();
    VIEWS.forEach(function (v) {
      var tab = $('#tab-' + v), panel = $('#view-' + v);
      var on = v === state.view;
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      panel.hidden = !on;
    });
    if (state.view === 'exams') renderExams();
    else if (state.view === 'time') renderTime();
    else if (state.view === 'plan') renderPlan();
    else if (state.view === 'progress') renderProgress();
    else if (state.view === 'topics') renderTopics();
    else renderRules();
    try { localStorage.setItem(STORE + '-view', state.view); } catch (e) { /* storage blocked */ }
  }

  function go(view, focusTab) {
    if (VIEWS.indexOf(view) < 0) return;
    state.view = view;
    renderAll();
    if (focusTab) $('#tab-' + view).focus();
  }

  // ------------------------------------------------------------------
  // Events
  // ------------------------------------------------------------------

  function examField(i, field, value) {
    var e = state.project.exams[i];
    if (!e) return;
    if (field === 'name') e.name = value.trim() || e.code;
    else if (field === 'room') e.room = value.trim();
    else if (field === 'day') { e.day = value ? M.fromIso(value) : null; e.tbc = e.day === null; }
    else if (field === 'start') { var t = M.parseClock(value); if (t !== null && t < 1440) e.start = t; }
    else if (field === 'duration') { var n = parseInt(value, 10); if (n > 0) e.duration = Math.min(1440, Math.max(15, n)); }
    state.project = M.cleanProject(JSON.parse(M.projectFile(state.project)), realToday());
    changed(field === 'day' ? 'Exam date changed: the plan has been rebuilt.' : null);
  }

  function topicField(i, field, value) {
    var t = state.project.topics[i];
    if (!t) return;
    if (field === 'name') { var v = value.trim(); if (!v) return; t.name = v; }
    else if (field === 'size') t.size = parseInt(value, 10) || t.size;
    else if (field === 'mode') t.mode = value;
    else if (field === 'conf') t.conf = parseInt(value, 10) || t.conf;
    changed(null);
  }

  function weekField(i, field, value) {
    var w = state.project.week[i];
    if (field === 'from') { var a = M.parseClock(value); if (a !== null) w.from = a; }
    else if (field === 'to') { var b = M.parseClock(value); if (b !== null) w.to = b === 0 ? 1440 : b; }
    else if (field === 'hours') { var hh = M.scaleDecimal(String(value).trim() || '0', 60); if (hh !== null) w.minutes = hh; }
    if (w.to < w.from) w.to = w.from;
    if (w.minutes > w.to - w.from) w.minutes = w.to - w.from;
    changed(null);
  }

  function settingField(key, value) {
    var p = state.project;
    if (key === 'planFrom') {
      var d = M.fromIso(value);
      if (d !== null && !p.done.length) { p.planFrom = d; p.planFromMin = 0; }
      ensureOwnKeep();
      recompute(); persist(); renderAll();
      return;
    }
    var s = JSON.parse(JSON.stringify(p.settings));
    s[key] = key === 'examDay' || key === 'pace' ? value : parseInt(value, 10);
    p.settings = M.cleanSettings(s);
    changed(null);
  }

  function ensureOwnKeep() { if (state.isSample) state.isSample = false; }

  var UNDOABLE = ['del-exam', 'del-topic', 'clear-topics', 'clear-busy', 'del-override', 'block-allday', 'reset-settings', 'replan', 'block-today', 'set-weekday', 'quick-apply'];

  function onClick(ev) {
    var t = ev.target.closest('[data-action],[data-view],[data-go],[data-day],[data-conf],[data-mode],[data-rate]');
    if (!t) return;
    if (t.hasAttribute('data-view') && t.getAttribute('role') === 'tab') {
      go(t.getAttribute('data-view'));
      var top = $('.sheet').getBoundingClientRect().top;
      if (top < 0) window.scrollBy(0, top);
      return;
    }
    if (t.hasAttribute('data-go')) { go(t.getAttribute('data-go')); window.scrollTo(0, $('.sheet').getBoundingClientRect().top + window.pageYOffset - 10); return; }
    if (t.hasAttribute('data-mode')) { state.planMode = t.getAttribute('data-mode'); renderPlan(); return; }
    if (t.hasAttribute('data-conf')) { topicField(parseInt(t.getAttribute('data-topic'), 10), 'conf', t.getAttribute('data-conf')); return; }
    if (t.hasAttribute('data-rate')) {
      var rid = t.getAttribute('data-id'), rk = parseInt(t.getAttribute('data-rate'), 10);
      M.rate(state.project, state.plan, rid, state.today, ratingOf(rid) === rk && isDone(rid) ? 0 : rk);
      var rin = t.closest('#today') ? '#today ' : '#main ';
      state.just = rk && isDone(rid) ? rid : null;
      ticked();
      state.just = null;
      var back = $(rin + '[data-rate="' + rk + '"][data-id="' + rid.replace(/"/g, '') + '"]');
      if (back) back.focus();
      if (rk === 1) toast('Marked shaky: re-plan and this topic comes back the next day.');
      return;
    }
    if (t.classList.contains('cell') && t.hasAttribute('data-day')) {
      state.selected = parseInt(t.getAttribute('data-day'), 10);
      renderPlan();
      var again = $('.cell[data-day="' + state.selected + '"]');
      if (again) again.focus();
      if (window.innerWidth < 1060) { var dd = $('.day-detail'); if (dd) dd.scrollIntoView({ block: 'start' }); }
      return;
    }
    var a = t.getAttribute('data-action');
    if (!a) return;
    var p = state.project, plan = state.plan, was = null;
    if (UNDOABLE.indexOf(a) >= 0) was = snapshot();
    switch (a) {
      case 'undo': undo(); break;
      case 'start-own':
        // Once the plan is your own, a blank one replaces it: ask for a second press.
        if (!state.fromSample && (p.exams.length || p.topics.length) && t.getAttribute('data-sure') !== 'yes') { t.setAttribute('data-sure', 'yes'); t.textContent = 'Press again to clear this plan'; }
        else startOwn();
        break;
      case 'show-sample': state.restored = false; drop(PLAYED); loadSample(); state.view = 'plan'; renderAll(); break;
      case 'my-plan':
      case 'last-plan':
        var mine = kept(a === 'my-plan' ? STORE : BEFORE);
        if (!mine) break;
        if (a === 'last-plan') {
          var other = kept(STORE) ? localStorage.getItem(STORE) : null;  // the two change places
          localStorage.setItem(STORE, localStorage.getItem(BEFORE));
          if (other) localStorage.setItem(BEFORE, other); else drop(BEFORE);
        }
        state.aside = false; state.isSample = false; state.fromSample = false; state.restored = false; state.selected = null; state.pending = null;
        state.imports = { exams: null, topics: null, calendar: null, availability: null };
        state.project = mine;
        state.view = 'plan';
        recompute(); renderAll();
        toast('Your plan is back.');
        break;
      case 'open-project': $('#file-project').click(); break;
      case 'save-project': download(fileSafe(p.name) + '.json', M.projectFile(p), 'application/json'); toast('Downloading ' + fileSafe(p.name) + '.json: open it here any time to carry on. (If no download appears, this page is in a frame that blocks them; open app/index.html directly.)'); break;
      case 'read-exams': importExams($('#exam-text').value, 'pasted text'); break;
      case 'read-topics': importTopics($('#topic-text').value, 'pasted list', false); break;
      case 'replace-topics': importTopics($('#topic-text').value, 'pasted list', true); break;
      case 'try-messy':
        state.view = 'exams'; renderAll();
        $('#exam-text').value = SAMPLES.messy;
        importExams(SAMPLES.messy, 'messy-timetable.txt');
        break;
      case 'try-list':
        $('#topic-text').value = SAMPLES.pasted;
        importTopics(SAMPLES.pasted, 'topics-pasted.txt', false);
        break;
      case 'template-exams': download('exam-timetable-template.csv', M.examTemplate(), 'text/csv;charset=utf-8'); break;
      case 'template-topics': download('topics-template.csv', M.topicTemplate(), 'text/csv;charset=utf-8'); break;
      case 'del-exam': p.exams.splice(parseInt(t.getAttribute('data-i'), 10), 1); changed('Exam removed.', was); break;
      case 'del-topic': p.topics.splice(parseInt(t.getAttribute('data-i'), 10), 1); changed('Topic removed.', was); break;
      case 'clear-topics':
        if (t.getAttribute('data-sure') === 'yes') { p.topics = []; changed('All topics removed.', was); }
        else { t.setAttribute('data-sure', 'yes'); t.textContent = 'Press again to remove all ' + plural(p.topics.length, 'topic'); }
        break;
      case 'clear-busy': p.busy = []; p.allDay = []; p.sources = p.sources.filter(function (s) { return s.kind !== 'calendar'; }); changed('Busy times removed.', was); break;
      case 'del-override': var dday = parseInt(t.getAttribute('data-day'), 10); p.overrides = p.overrides.filter(function (v) { return v.day !== dday; }); changed('Change removed.', was); break;
      case 'block-allday':
        var lab = t.getAttribute('data-label');
        p.allDay.forEach(function (x) { if (x.label === lab && x.day >= state.today) M.setOverride(p, x.day, 0, lab); });
        changed('Blocked: ' + lab + '.', was);
        break;
      case 'save-availability': download('availability.csv', M.availabilityCsv(p), 'text/csv;charset=utf-8'); break;
      case 'reset-settings': p.settings = M.cleanSettings({}); changed('Settings back to the defaults.', was); break;
      case 'ics-all': download('revision-plan.ics', M.sessionsIcs(p, plan, { name: p.name, alarm: state.alarm }), 'text/calendar;charset=utf-8'); toast('Downloading the calendar file: import it into the calendar on your phone or computer.'); break;
      case 'markdown': download(fileSafe(p.name) + '.md', M.checklistMarkdown(p, plan, state.today, null), 'text/markdown;charset=utf-8'); toast('Checklist saved from today on: paste or open it in your notes app.'); break;
      case 'week-prev': state.weekStart -= 7; renderPlan(); break;
      case 'week-next': state.weekStart += 7; renderPlan(); break;
      case 'list-all':
        state.listAll = !state.listAll; renderPlan();
        var la = $('[data-action=list-all]');
        if (la) la.focus({ preventScroll: state.listAll });
        break;
      case 'week-this': state.weekStart = null; renderPlan(); break;
      case 'week-day': state.selected = parseInt(t.getAttribute('data-day'), 10); state.planMode = 'calendar'; renderPlan(); break;
      case 'ics-ahead': download('revision-from-' + slugDate(state.today) + '.ics', M.sessionsIcs(p, plan, { name: p.name, fromDay: state.today, skipDone: true, alarm: state.alarm }), 'text/calendar;charset=utf-8'); break;
      case 'ics-day':
        var d1 = parseInt(t.getAttribute('data-day'), 10);
        download('revision-' + slugDate(d1) + '.ics', M.sessionsIcs(p, plan, { name: p.name, fromDay: d1, toDay: d1, exams: false }), 'text/calendar;charset=utf-8');
        break;
      case 'csv': download('revision-sessions.csv', M.sessionsCsv(p, plan), 'text/csv;charset=utf-8'); break;
      case 'status-csv': download('on-track.csv', M.statusCsv(state.status), 'text/csv;charset=utf-8'); break;
      case 'print': if (state.planMode === 'list') { state.planMode = 'calendar'; renderPlan(); } window.print(); break;
      case 'copy-day':
        var d2 = parseInt(t.getAttribute('data-day'), 10);
        copyText(M.dayText(p, plan, d2), function (ok) { toast(ok ? 'Copied ' + M.fmtShort(d2) + ' as text.' : 'Copying is blocked here; use the .ics or CSV instead.'); });
        break;
      case 'replan':
        var missedBefore = p.missed.length;
        M.replan(p, plan, state.today, replanMinute());
        ensureOwnKeep(); recompute(); persist(); renderAll();
        toast('Re-planned from ' + M.fmtShort(state.today) + '. Ticks kept; ' + plural(p.missed.length - missedBefore, 'session') + ' filed as missed.', was);
        break;
      case 'block-today':
        M.setOverride(p, state.today, 0, 'Could not revise');
        M.replan(p, plan, state.today, 0);
        ensureOwnKeep(); recompute(); persist(); renderAll();
        toast('Today is blocked and the plan starts again from here.', was);
        break;
      case 'drop-pending': state.pending = null; renderAll(); break;
      case 'real-today': p.asOf = null; ensureOwnKeep(); recompute(); persist(); renderAll(); break;
      case 'set-weekday':
        var wdi = parseInt(t.getAttribute('data-wd'), 10);
        p.week[wdi].minutes = parseInt(t.getAttribute('data-min'), 10);
        changed(M.WEEKDAYS[wdi] + 's now plan ' + M.fmtHours(p.week[wdi].minutes) + '; re-planned from today.', was);
        break;
      case 'quick-apply':
        var r = null;
        state.status.exams.forEach(function (x) { if (x.id === t.getAttribute('data-exam')) r = x; });
        if (r) {
          p.topics.forEach(function (tp) { if (r.quick.indexOf(tp.id) >= 0) tp.mode = 'quick'; });
          changed(plural(r.quick.length, 'topic') + ' switched to a quick look.', was);
        }
        break;
      default: break;
    }
  }

  function fileSafe(name) {
    return (String(name || 'revision-plan').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'revision-plan');
  }

  function onChange(ev) {
    var t = ev.target;
    if (t.id === 'file-project' && t.files && t.files[0]) { var f = t.files[0]; readFile(f, function (txt) { openProjectText(txt, f.name); }); t.value = ''; return; }
    // Each file input is cleared once read, so choosing the same file again
    // (after fixing it) reads it again.
    if (t.id === 'exam-file' && t.files[0]) { var f1 = t.files[0]; readFile(f1, function (txt) { importExams(txt, f1.name); }); t.value = ''; return; }
    if (t.id === 'topic-file' && t.files[0]) { var f2 = t.files[0]; readFile(f2, function (txt) { importTopics(txt, f2.name, false); }); t.value = ''; return; }
    if (t.id === 'cal-file' && t.files[0]) { var f3 = t.files[0]; readFile(f3, function (txt) { importCalendar(txt, f3.name); }); t.value = ''; return; }
    if (t.id === 'avail-file' && t.files[0]) { var f4 = t.files[0]; readFile(f4, function (txt) { importAvailability(txt, f4.name); }); t.value = ''; return; }
    if (t.id === 'alarm') { state.alarm = parseInt(t.value, 10) || 0; try { localStorage.setItem(STORE + '-alarm', String(state.alarm)); } catch (e) { /* storage blocked */ } return; }
    if (t.hasAttribute('data-filter')) { state.topicFilter[t.getAttribute('data-filter')] = t.value; renderTopics(); var fb = $('#' + t.id); if (fb) fb.focus(); return; }
    if (t.id === 'today-is') {
      var d = M.fromIso(t.value);
      if (d !== null) { state.project.asOf = d === realToday() ? null : d; ensureOwnKeep(); recompute(); persist(); renderAll(); }
      return;
    }
    if (t.classList.contains('tick')) {
      M.tick(state.project, state.plan, t.getAttribute('data-id'), state.today, t.checked);
      var id = t.getAttribute('data-id'), tin = t.closest('#today') ? '#today ' : '#main ';
      state.just = t.checked ? id : null;
      ticked();
      state.just = null;
      var again = $(tin + '.tick[data-id="' + id.replace(/"/g, '') + '"]');
      if (again) again.focus({ preventScroll: true });
      return;
    }
    // Field edits are applied once the focus has moved (after Tab, say), so
    // the redraw puts the focus back where the student went next.
    var idx = parseInt(t.getAttribute('data-exam') || t.getAttribute('data-topic') || t.getAttribute('data-week'), 10);
    var field = t.getAttribute('data-field'), value = t.value;
    if (t.hasAttribute('data-exam')) { later(function () { examField(idx, field, value); }); return; }
    if (t.hasAttribute('data-topic') && t.hasAttribute('data-field')) { later(function () { topicField(idx, field, value); }); return; }
    if (t.hasAttribute('data-week')) { later(function () { weekField(idx, field, value); }); return; }
    if (t.hasAttribute('data-setting')) { var key = t.getAttribute('data-setting'); later(function () { settingField(key, value); }); return; }
    if (t.id === 'set-preset') {
      var pr = PRESETS.filter(function (x) { return x[0] === t.value; })[0];
      if (pr) {
        var st2 = JSON.parse(JSON.stringify(state.project.settings));
        st2.learnMin = pr[1]; st2.reviewMin = pr[2]; st2.breakMin = pr[3];
        state.project.settings = M.cleanSettings(st2);
        changed('Sessions are now ' + pr[1] + ' minutes with ' + pr[3] + '-minute breaks; re-planned.');
      }
      return;
    }
  }

  function onSubmit(ev) {
    var f = ev.target;
    var kind = f.getAttribute('data-form');
    if (!kind) return;
    ev.preventDefault();
    var p = state.project;
    if (kind === 'add-exam') {
      var code = M.normCode($('#ne-code').value);
      if (!code) { toast('Give the exam a module code.'); return; }
      ensureOwnKeep();
      sent.push('ne-code', 'ne-name', 'ne-day', 'ne-start', 'ne-dur');
      p.exams.push({ id: '', code: code, name: $('#ne-name').value.trim() || code, day: M.fromIso($('#ne-day').value), start: M.parseClock($('#ne-start').value) || 570,
        duration: Math.max(15, parseInt($('#ne-dur').value, 10) || 120), room: '', seat: '', type: '', resit: false, tbc: false, note: '' });
      state.project = M.cleanProject(JSON.parse(M.projectFile(p)), realToday());
      changed('Added ' + code + '.');
    } else if (kind === 'add-topic') {
      var c = f.getAttribute('data-code');
      var input = f.querySelector('input');
      var txt = input.value.trim();
      if (!txt) return;
      var sp = M.splitTopicAttrs(txt);
      if (!sp.name) return;
      ensureOwnKeep();
      sent.push(input.id);
      p.topics.push({ id: '', code: c, name: sp.name, conf: sp.conf === null ? 3 : sp.conf, size: sp.size === null ? M.SIZES.m : sp.size, mode: 'full', note: '' });
      M.assignTopicIds(p.topics);
      changed('Added "' + sp.name + '".');
      var again = $('#nt-' + c);
      if (again) again.focus();
    } else if (kind === 'keep-modules') {
      keepPending();
    } else if (kind === 'add-override') {
      var d1 = M.fromIso($('#ov-from').value), d2 = M.fromIso($('#ov-to').value);
      if (d1 === null) return;
      if (d2 === null || d2 < d1) d2 = d1;
      var hrs = M.scaleDecimal(String($('#ov-hours').value || '0').trim(), 60) || 0;
      ensureOwnKeep();
      sent.push('ov-from', 'ov-to', 'ov-hours', 'ov-label');
      for (var d = d1; d <= d2 && d <= d1 + 366; d++) M.setOverride(p, d, hrs, $('#ov-label').value.trim());
      changed(hrs ? 'Hours changed.' : (d2 > d1 ? 'Days blocked.' : 'Day blocked.'));
    }
  }

  function onKey(ev) {
    var t = ev.target;
    if (t.getAttribute && t.getAttribute('role') === 'tab') {
      var i = VIEWS.indexOf(t.getAttribute('data-view'));
      var n = null;
      if (ev.key === 'ArrowRight') n = (i + 1) % VIEWS.length;
      else if (ev.key === 'ArrowLeft') n = (i + VIEWS.length - 1) % VIEWS.length;
      else if (ev.key === 'Home') n = 0;
      else if (ev.key === 'End') n = VIEWS.length - 1;
      if (n !== null) { ev.preventDefault(); go(VIEWS[n], true); }
    }
  }

  function setupDrops() {
    document.addEventListener('dragover', function (ev) {
      var z = ev.target.closest && ev.target.closest('[data-drop]');
      if (z) { ev.preventDefault(); z.classList.add('over'); }
    });
    document.addEventListener('dragleave', function (ev) {
      var z = ev.target.closest && ev.target.closest('[data-drop]');
      if (z) z.classList.remove('over');
    });
    document.addEventListener('drop', function (ev) {
      var z = ev.target.closest && ev.target.closest('[data-drop]');
      if (!z) return;
      ev.preventDefault();
      z.classList.remove('over');
      var f = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      var kind = z.getAttribute('data-drop');
      if (!f) {
        var txt = ev.dataTransfer && ev.dataTransfer.getData('text');
        if (txt && kind === 'exams') importExams(txt, 'dropped text');
        if (txt && kind === 'topics') importTopics(txt, 'dropped text', false);
        return;
      }
      readFile(f, function (text) {
        if (kind === 'exams') {
          if (/\.json$/i.test(f.name)) openProjectText(text, f.name); else importExams(text, f.name);
        } else if (kind === 'topics') importTopics(text, f.name, false);
        else if (kind === 'calendar') importCalendar(text, f.name);
        else if (kind === 'availability') importAvailability(text, f.name);
      });
    });
  }

  // ------------------------------------------------------------------
  // Start
  // ------------------------------------------------------------------

  function start() {
    var saved = kept(STORE), played = saved ? null : kept(PLAYED);
    if (saved || played) {
      state.project = saved || played;
      state.isSample = false;
      state.restored = !!saved;
      state.fromSample = !saved;
      recompute();
    } else {
      loadSample();
    }
    try {
      var al = parseInt(localStorage.getItem(STORE + '-alarm') || '0', 10);
      if (al === 10 || al === 30) state.alarm = al;
    } catch (e) { /* storage blocked */ }
    try {
      var v = localStorage.getItem(STORE + '-view');
      if (v && VIEWS.indexOf(v) >= 0 && state.restored) state.view = v;
    } catch (e) { /* storage blocked */ }
    document.addEventListener('click', onClick);
    document.addEventListener('change', onChange);
    document.addEventListener('submit', onSubmit);
    document.addEventListener('keydown', onKey);
    document.addEventListener('toggle', function (ev) { var k = ev.target.getAttribute && ev.target.getAttribute('data-fold'); if (k) state.folds[k] = ev.target.open; }, true);
    if (wide.addEventListener) wide.addEventListener('change', function () { state.folds = {}; renderAll(); });
    setupDrops();
    renderAll();
  }

  start();
})();
