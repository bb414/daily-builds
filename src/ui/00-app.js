// The page: it keeps a session, reads files into it, and draws the five views
// from what the model's build() returns. Nothing leaves the browser.
const M = window.PencilModel, U = M.util;
const SAMPLE_TODAY = U.dayNum(2026, 12, 24);
const $ = function (s, r) { return (r || document).querySelector(s); };
const $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

function h(tag, attrs) {
  const e = document.createElement(tag);
  if (attrs) Object.keys(attrs).forEach(function (k) {
    const v = attrs[k];
    if (v == null || v === false) return;
    if (k === 'text') e.textContent = v;
    else if (k === 'html') e.innerHTML = v;
    else if (k === 'class') e.className = v;
    else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  });
  for (let i = 2; i < arguments.length; i++) {
    const kid = arguments[i];
    if (kid == null || kid === false) continue;
    if (Array.isArray(kid)) kid.forEach(function (k) { if (k != null && k !== false) e.appendChild(typeof k === 'string' ? document.createTextNode(k) : k); });
    else e.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
  }
  return e;
}
function esc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
function realToday() { const d = new Date(); return U.dayNum(d.getFullYear(), d.getMonth() + 1, d.getDate()); }
function dayFromInput(v) { const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(v || ''); return m ? U.dayNum(+m[1], +m[2], +m[3]) : null; }
function reduced() { try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return true; } }

const app = {
  state: null, built: null, view: 'sheet', current: null, selected: null, weekShift: 0, sample: null,
  dest: 'apple', sendSel: null, inked: {}, hours: { by: null, period: 'week', from: null, to: null, allDay: 0 }, lastSaved: null
};

let PACKS = [];
try { PACKS = JSON.parse(document.getElementById('samples').textContent); } catch (e) { PACKS = []; }

function store(key, value) { try { if (value == null) window.localStorage.removeItem(key); else window.localStorage.setItem(key, value); } catch (e) { /* storage can be off inside a frame */ } }
function recall(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } }

// --- loading -----------------------------------------------------------------------
function loadPack(id) {
  const pack = PACKS.filter(function (p) { return p.id === id; })[0] || PACKS[0];
  if (!pack) return;
  const st = M.session.newState(SAMPLE_TODAY);
  pack.files.forEach(function (f) { M.session.sourcesFromFile(st, f.name, U.base64Decode(f.b64)).forEach(function (s) { st.sources.push(s); }); });
  if (pack.previous) M.session.sourcesFromFile(st, pack.previous.name, U.base64Decode(pack.previous.b64)).forEach(function (s) { s.role = 'previous'; st.sources.push(s); });
  if (id === 'timetable' || id === 'term') st.settings.join = true;
  st.settings.me = pack.me || '';
  app.state = st; app.sample = pack.id; app.inked = {}; app.sendSel = null; app.weekShift = 0; app.lastSaved = null;
  app.current = st.sources.filter(function (s) { return s.role !== 'previous'; })[0].id;
  app.hours = { by: null, period: 'week', from: null, to: null, allDay: 0 };
  rebuild(true);
}

function readFiles(fileList, role) {
  const files = Array.prototype.slice.call(fileList || []);
  if (!files.length) return;
  let left = files.length;
  const got = [];
  files.forEach(function (f, i) {
    const r = new FileReader();
    r.onload = function () { got[i] = { name: f.name, bytes: new Uint8Array(r.result) }; if (--left === 0) addFiles(got.filter(Boolean), role); };
    r.onerror = function () { got[i] = { name: f.name, bytes: new Uint8Array(0) }; if (--left === 0) addFiles(got.filter(Boolean), role); };
    r.readAsArrayBuffer(f);
  });
  toast('Reading ' + (files.length === 1 ? files[0].name : files.length + ' files') + '\u2026');
}

function startOwnSession() {
  // the first file of your own clears the example away
  if (app.sample || !app.state) {
    app.state = M.session.newState(realToday());
    app.sample = null; app.inked = {}; app.sendSel = null; app.lastSaved = null;
    const sent = recall('pencilled-in.sent');
    if (sent) { try { app.state.sent = JSON.parse(sent); } catch (e) { /* ignore a damaged note */ } }
  }
}

function addFiles(list, role) {
  const t0 = Date.now();
  let project = null;
  list.forEach(function (f) { if (/\.json$/i.test(f.name)) project = f; });
  if (project && role !== 'previous') {
    try {
      app.state = M.session.fromProject(U.decodeText(project.bytes).text, realToday());
      app.sample = null; app.inked = {}; app.sendSel = null;
      app.current = (app.state.sources.filter(function (s) { return s.role !== 'previous'; })[0] || {}).id || null;
      rebuild(true);
      toast('Opened the project ' + project.name + '.');
    } catch (e) { toast('That project file could not be opened: ' + e.message); }
    return;
  }
  startOwnSession();
  const made = [];
  list.forEach(function (f) {
    M.session.sourcesFromFile(app.state, f.name, f.bytes).forEach(function (s) {
      if (role === 'previous') {
        app.state.sources = app.state.sources.filter(function (x) { return x.role !== 'previous'; });
        s.role = 'previous';
      }
      app.state.sources.push(s); made.push(s);
    });
  });
  let replaced = null;
  if (role !== 'previous') replaced = takeOverOlder(made);
  const firstGood = made.filter(function (s) { return s.kind !== 'error' && s.role !== 'previous'; })[0] || made.filter(function (s) { return s.role !== 'previous'; })[0];
  if (firstGood) { app.current = firstGood.id; app.selected = null; app.weekShift = 0; }
  rebuild(role !== 'previous');
  if (role === 'previous') { show('changes'); toast('Comparing with ' + made.map(function (s) { return s.name; }).join(', ') + '.'); return; }
  const n = app.built.events.length;
  const bad = made.filter(function (s) { return s.kind === 'error'; });
  const ms = Date.now() - t0;
  if (replaced) { toast('Opened ' + made[0].name + ' as the new version of ' + replaced + '. Changes now shows what moved.'); show('changes'); return; }
  toast(bad.length && bad.length === made.length ? bad[0].name + ': ' + bad[0].error
    : 'Read ' + made.map(function (s) { return s.name; }).join(', ') + ': ' + U.plural(n, 'entry', 'entries') + ' in ' + U.plural(app.built.calendars.length, 'calendar') + (ms > 400 ? ' (' + (ms / 1000).toFixed(1) + ' s)' : '') + '.');
  show('sheet');
}

// When a file you open has the same people or the same name as one already open, it is the
// next version of it: the older one steps back to be compared with, instead of doubling everything.
function takeOverOlder(made) {
  const fresh = made.filter(function (s) { return s.kind !== 'error'; });
  if (fresh.length !== 1) return null;
  const nu = fresh[0];
  let rNew;
  try { rNew = M.session.readSource(nu, app.state.settings); } catch (e) { return null; }
  const newCals = new Set(rNew.events.map(function (e) { return e.calendar; }));
  if (!rNew.events.length) return null;
  const older = app.state.sources.filter(function (s) { return s !== nu && s.role !== 'previous' && s.kind !== 'error'; });
  for (let i = 0; i < older.length; i++) {
    const o = older[i];
    let rOld;
    try { rOld = M.session.readSource(o, app.state.settings); } catch (e) { continue; }
    const oldCals = new Set(rOld.events.map(function (e) { return e.calendar; }));
    let shared = 0;
    oldCals.forEach(function (c) { if (newCals.has(c)) shared++; });
    const sameName = M.session.calendarNameFor(o) === M.session.calendarNameFor(nu);
    const samePeople = oldCals.size > 1 && shared >= Math.max(2, Math.ceil(Math.min(oldCals.size, newCals.size) * 0.6));
    if (rOld.layout === rNew.layout && (sameName || samePeople)) {
      app.state.sources = app.state.sources.filter(function (s) { return s.role !== 'previous'; });
      o.role = 'previous';
      nu.opts = Object.assign({}, o.opts, nu.opts);
      // the newest version goes where the old one was
      app.state.sources = app.state.sources.filter(function (s) { return s !== nu; });
      app.state.sources.splice(app.state.sources.indexOf(o), 0, nu);
      return o.name;
    }
  }
  return null;
}

function hasOwnWork() {
  return !app.sample && app.state && app.state.sources.some(function (s) { return s.kind !== 'error'; });
}
function confirmLeave() {
  if (!hasOwnWork()) return true;
  try { return window.confirm('This closes your own files and any fixes you made. Save a project file first if you want them back. Close them?'); }
  catch (e) { return true; }
}

function addPasted(text) {
  if (!text.trim()) return;
  startOwnSession();
  const made = M.session.sourcesFromText(app.state, 'Pasted text ' + (app.state.sources.length + 1), text, 'typed');
  made.forEach(function (s) { app.state.sources.push(s); });
  app.current = made[0].id; app.selected = null; app.weekShift = 0;
  rebuild(true);
  toast('Read the pasted text: ' + U.plural(app.built.events.length, 'entry', 'entries') + '.');
  show('sheet');
}

function removeSource(id) {
  app.state.sources = app.state.sources.filter(function (s) { return s.id !== id; });
  const left = app.state.sources.filter(function (s) { return s.role !== 'previous'; });
  if (!left.length) { loadPack(app.sample || 'rota'); toast('Back to the example.'); return; }
  if (app.current === id) app.current = left[0].id;
  rebuild(true);
}

// --- building and drawing ----------------------------------------------------------------
function rebuild(reselect) {
  app.built = M.session.build(app.state);
  const cals = app.built.calendars.map(function (c) { return c.name; });
  if (reselect || cals.indexOf(app.selected) < 0) app.selected = pickCalendar();
  if (app.sendSel) app.sendSel = app.sendSel.filter(function (n) { return cals.indexOf(n) >= 0; });
  drawCounts();
  draw();
}

// Start on the person with something worth seeing: the first one with a check, else the first.
function pickCalendar() {
  const b = app.built;
  const cur = b.per[app.current];
  const inSource = function (name) { return b.events.some(function (e) { return e.calendar === name && e.src && e.src.sourceId === app.current; }); };
  for (let i = 0; i < b.findings.length; i++) {
    const f = b.findings[i];
    if ((f.type === 'short-rest' || f.type === 'clash' || f.type === 'my-clash') && f.calendar && inSource(f.calendar)) return f.calendar;
  }
  const own = b.calendars.filter(function (c) { return inSource(c.name); })[0];
  if (own) return own.name;
  return cur && b.calendars.length ? b.calendars[0].name : (b.calendars[0] ? b.calendars[0].name : null);
}

function draw() {
  if (app.view === 'sheet') drawSheet();
  else if (app.view === 'check') drawCheck();
  else if (app.view === 'send') drawSend();
  else if (app.view === 'changes') drawChanges();
  else if (app.view === 'hours') drawHours();
}

function drawCounts() {
  const b = app.built;
  const open = b.findings.filter(function (f) { return f.level !== 'note'; }).length;
  const nc = $('#n-check');
  nc.textContent = open ? String(open) : '';
  nc.className = 'tab-n' + (b.findings.some(function (f) { return f.level === 'fix'; }) ? ' pink' : '');
  $('#n-send').textContent = b.calendars.length ? String(b.calendars.length) : '';
  const prev = M.session.previousEvents(app.state);
  let ch = '';
  if (prev) { const d = M.changes.diffEvents(prev.events, b.events); ch = d.counts.people ? String(d.counts.people) : ''; }
  $('#n-changes').textContent = ch;
  const saved = Object.keys(app.inked).filter(function (k) { return app.inked[k]; }).length;
  const total = b.calendars.length;
  let where;
  if (!total) where = 'Nothing read yet';
  else if (open) where = '<b>' + U.plural(open, 'thing') + '</b> to check, then ' + U.plural(total, 'calendar') + ' to send';
  else if (saved >= total) where = 'All ' + U.plural(total, 'calendar') + ' saved';
  else where = (saved ? '<b>' + (total - saved) + ' of ' + total + '</b> calendars still to save' : '<b>' + U.plural(total, 'calendar') + '</b> ready to send');
  $('#where').innerHTML = where;
}

// --- views and the tab bar -----------------------------------------------------------------
const VIEWS = ['sheet', 'check', 'send', 'changes', 'hours'];
function show(view, opts) {
  if (VIEWS.indexOf(view) < 0) view = 'sheet';
  const was = app.view;
  app.view = view;
  VIEWS.forEach(function (v) {
    const tab = document.getElementById('tab-' + v), panel = document.getElementById('view-' + v);
    const on = v === view;
    tab.setAttribute('aria-selected', on ? 'true' : 'false');
    tab.tabIndex = on ? 0 : -1;
    panel.hidden = !on;
  });
  placeSwipe(document.getElementById('tab-' + view), was !== view);
  draw();
  if (was !== view) enterView(document.getElementById('view-' + view), VIEWS.indexOf(view) > VIEWS.indexOf(was) ? 1 : -1);
  if (!(opts && opts.keepScroll) && was !== view) {
    const bar = $('.bar');
    const top = document.getElementById('view-' + view).getBoundingClientRect().top + window.scrollY - (bar ? bar.offsetHeight : 0) - 8;
    if (window.scrollY > top) window.scrollTo(0, Math.max(0, top));
  }
}

function placeSwipe(tab, animate) {
  $$('.views .swipe').forEach(function (s) { s.parentNode.removeChild(s); });
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'swipe'); svg.setAttribute('viewBox', '0 0 100 22'); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  // a highlighter stroke: a little thicker at the start, a ragged end
  p.setAttribute('d', 'M2 5 C 20 3, 60 4, 97 3 L 99 6 L 96 9 L 99 13 L 97 18 C 60 19, 30 20, 3 19 L 1 12 Z');
  svg.appendChild(p);
  tab.appendChild(svg);
  if (animate && !reduced() && svg.animate) svg.animate([{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }], { duration: 240, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' });
}

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('on');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(function () { t.classList.remove('on'); }, 4200);
}

// --- files out ---------------------------------------------------------------------------------
function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type: type || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 4000);
}
function copyText(text, what) {
  function fallback() {
    const ta = h('textarea', { 'aria-hidden': 'true' });
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    toast(ok ? (what || 'Text') + ' copied, ready to paste.' : 'Copying is blocked here: select the text and copy it yourself.');
  }
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(function () { toast((what || 'Text') + ' copied, ready to paste.'); }, fallback);
  else fallback();
}

function sourceName(id) { const s = M.session.sourceById(app.state, id); return s ? s.name : ''; }
function currentSource() { return M.session.sourceById(app.state, app.current); }
function eventsOf(name) { return app.built.events.filter(function (e) { return e.calendar === name && e.status !== 'CANCELLED'; }); }
// you, across every schedule open: your rows plus any schedule that is a calendar of its own
function isMe(name) { return !!(app.state.settings.me && M.checks.sameName(name, app.state.settings.me)); }
function myEvents() { return M.checks.myEvents(app.built.events, app.state.settings.me); }
function sourcesOf(evs) { return Array.from(new Set(evs.map(function (e) { return e.src ? e.src.sourceId : ''; }))); }
// What to call the whole set: the title the schedule gives itself, else its file name.
function seriesLabel() {
  const src = app.state.sources.filter(function (s) { return s.role !== 'previous' && s.kind !== 'error'; })[0];
  if (!src) return 'Calendars';
  const r = app.built && app.built.per[src.id];
  if (r && r.cells && (r.layout === 'grid-people' || r.layout === 'grid-dates')) {
    const keys = Object.keys(r.cells).filter(function (k) { return r.cells[k].role === 'title'; });
    const t = src.tables && src.tables[src.tableIndex || 0];
    if (keys.length && t) {
      const rc = keys[0].split(',').map(Number);
      const text = t.rows[rc[0]] && t.rows[rc[0]][rc[1]] ? t.rows[rc[0]][rc[1]].text : '';
      if (text && text.length <= 60) return text;
    }
  }
  if (r && r.events.length && (r.layout === 'lines' || r.layout === 'list' || r.layout === 'timetable' || r.layout === 'calendar')) {
    const names = new Set(r.events.map(function (e) { return e.calendar; }));
    if (names.size === 1) return r.events[0].calendar;
  }
  return M.session.calendarNameFor(src);
}
