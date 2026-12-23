/* Proof of value: the interface. Everything that reads, checks, scores, chooses or judges is in the model (PoV);
   this file draws the potting bench, wires the controls and hands files back. */
(function () {
  'use strict';
  var M = PoV;
  var STORE = 'proof-of-value-project';

  var state = {
    project: null, analysis: null, view: 'ideas', sample: '', pilot: '', open: {}, lastRead: null, confirm: null,
    cell: '', trayAll: false, drawn: {}, typed: {}, savedAs: '', charterOpen: {}, filterTeam: '', showAll: true, decisionDraft: {}, pasteOpen: false, typeOpen: false, today: 0
  };

  // ------------------------------------------------------------------ small helpers

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function realToday() { var d = new Date(); return M.daysFromCivil(d.getFullYear(), d.getMonth() + 1, d.getDate()); }
  function todayIso() { return M.iso(state.today); }
  function toast(text) {
    var t = $('toast');
    t.textContent = text;
    t.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(function () { t.classList.remove('show'); }, 4200);
  }
  function hush() { clearTimeout(toast.timer); $('toast').classList.remove('show'); }
  function download(name, text, mime) {
    // A CSV starts with a byte order mark so that spreadsheets open it as UTF-8 (pound signs and accents intact).
    if (/\.csv$/i.test(name)) text = '\ufeff' + text;
    try {
      var blob = new Blob([text], { type: (mime || 'text/plain') + ';charset=utf-8' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url; a.download = name; a.style.display = 'none';
      document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1500);
      toast('Downloaded ' + name + '.');
    } catch (e) { toast('This page cannot download files here; try opening it in its own tab.'); }
  }
  function copyText(text, what) {
    var done = function () { toast('Copied ' + what + '.'); };
    var fallback = function () {
      try {
        var ta = document.createElement('textarea');
        ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.left = '-9999px';
        document.body.appendChild(ta); ta.select();
        var ok = document.execCommand('copy');
        ta.remove();
        if (ok) done(); else toast('Copying is blocked here; use the download instead.');
      } catch (e) { toast('Copying is blocked here; use the download instead.'); }
    };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback);
      else fallback();
    } catch (e) { fallback(); }
  }
  function decodeBytes(buf) {
    // UTF-8 (with or without a byte order mark), UTF-16 with a byte order mark, and otherwise Windows-1252, which is
    // what older spreadsheets save a CSV in. The companion's read_text does the same.
    var b = new Uint8Array(buf), label = 'utf-8';
    if (b.length >= 2 && b[0] === 0xff && b[1] === 0xfe) label = 'utf-16le';
    else if (b.length >= 2 && b[0] === 0xfe && b[1] === 0xff) label = 'utf-16be';
    try { return new TextDecoder(label, { fatal: label === 'utf-8' }).decode(b); } catch (e) { return new TextDecoder('windows-1252').decode(b); }
  }
  function readFile(file, cb) {
    var r = new FileReader();
    r.onload = function () { var text; try { text = decodeBytes(r.result); } catch (e) { text = ''; } cb(text); };
    r.onerror = function () { toast('Could not read ' + file.name + '.'); };
    r.readAsArrayBuffer(file);
  }
  function saveLocal() {
    if (state.sample) return;
    var store;
    try { store = window.localStorage; if (!store) throw new Error('no storage'); } catch (e) { $('store-note').hidden = false; return; }
    try { store.setItem(STORE, M.projectJson(state.project, state.today)); } catch (e) {
      // Storage is only a convenience, but a copy that could not be updated must not come back as if it were current.
      try { store.removeItem(STORE); } catch (e2) { /* nothing more to do */ }
      var full = e && (e.name === 'QuotaExceededError' || e.name === 'NS_ERROR_DOM_QUOTA_REACHED' || e.code === 22 || e.code === 1014);
      if (!full) { $('store-note').hidden = false; return; }
      var b = $('banner');
      b.hidden = false;
      b.innerHTML = '<p>This project is too big to keep in this browser between visits, so <b>use Save project</b> to keep a copy before you close the page.</p>';
    }
  }
  function loadLocal() {
    try { return localStorage.getItem(STORE); } catch (e) { return null; }
  }
  // The project kept from the last visit, if there is one with ideas in it.
  function heldProject() {
    var text = loadLocal(), r = null;
    if (!text) return null;
    try { r = M.readProject(text); } catch (e) { return null; }
    return r.project && r.project.ideas.length ? { text: text, name: r.project.settings.org || 'your last project', ideas: r.project.ideas.length } : null;
  }
  // Anything that would replace ideas not yet saved to a file asks first; so does starting afresh while this browser still
  // holds a project from the last visit, because the new one takes its place.
  function safely(what, fn) {
    var p = state.project, held = null;
    if (!state.sample && p.ideas.length && M.projectJson(p, state.today) !== state.savedAs) {
      ask(what + '? ' + (p.settings.org || 'Your project') + ' has ' + M.plural(p.ideas.length, 'idea') + ' and changes not saved to a file.', 'Carry on without saving', fn);
      return;
    }
    if (state.sample && (held = heldProject()) && held.text !== state.savedAs) {
      ask('Start something new? It replaces the project kept in this browser: ' + held.name + ', ' + M.plural(held.ideas, 'idea') + '.', 'Replace it', fn);
      return;
    }
    fn();
  }
  // A new list read over the sample starts a project of its own, so it asks only when that would lose something.
  function ontoSample(fn) { if (state.sample) safely('', fn); else fn(); }
  function gbp(p) { return M.gbp(p); }
  function money(p) { return gbp(p); }
  function pct(bp) { return M.pctBp(bp); }
  function penny(p) { return M.gbpPence(p); }
  function result(measure, x) { return measure === 'sales' ? penny(x) + ' a site a day' : pct(x) + ' less time a task'; }
  function msgList(items, cls) {
    // At most 200 lines of messages on the page; a file with thousands of bad rows says how many more there are.
    var h = '', shown = items.slice(0, 200);
    shown.forEach(function (x) { h += '<li class="' + cls(x) + '">' + esc(typeof x === 'string' ? x : x.text) + '</li>'; });
    if (items.length > shown.length) h += '<li>... and ' + M.fmtInt(items.length - shown.length) + ' more like these.</li>';
    return h;
  }
  function shortTitle(t, n) { return t.length > n ? t.slice(0, n - 1).replace(/\s+\S*$/, '') + '...' : t; }
  function orgName() { return state.project.settings.org || (state.sample ? 'Sample' : 'Your organisation'); }
  function fileStem() {
    var o = (state.project.settings.org || 'proof-of-value').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    return o || 'proof-of-value';
  }
  function verdictWord(v) { return M.VERDICT_WORDS[v] || v; }
  var VERDICT_GARDEN = { scale: 'Plant out', extend: 'Keep under glass', stop: 'To the compost', waiting: 'Still growing' };

  // ------------------------------------------------------------------ loading and refreshing

  function loadProject(text, sample) {
    var r = M.readProject(text);
    if (!r.project) { toast(r.messages[0] || 'That is not a project file.'); return false; }
    state.project = r.project;
    state.sample = sample || '';
    state.today = sample && r.project.saved ? M.fromIso(r.project.saved) : realToday();
    state.pilot = '';
    state.open = {};
    state.charterOpen = {};
    state.cell = '';
    state.lastRead = null;
    state.confirm = null;
    state.decisionDraft = {};
    state.ratingsSummary = null;
    state.typed = {};
    state.trayAll = false;
    if (!sample) state.savedAs = M.projectJson(state.project, state.today);
    refresh();
    if (r.messages.length && !sample) toast(r.messages.join(' '));
    return true;
  }
  function freshProject() {
    state.project = M.newProject();
    state.sample = '';
    state.today = realToday();
    state.pilot = '';
    state.open = {};
    state.charterOpen = {};
    state.cell = '';
    state.lastRead = null;
    state.trayAll = false;
    state.ratingsSummary = null;
    state.decisionDraft = {};
    var start = state.today + 35;
    start += (7 - M.weekday(start)) % 7;
    state.project.round.start = M.iso(start);
  }
  // Redrawing replaces the controls on the page. The one in use keeps its focus, so the keyboard carries on from there; if it
  // has gone, focus goes to the heading of the panel it was in rather than back to the top of the page.
  function keepFocus(draw) {
    var el = document.activeElement, sel = '', panels = '#view-' + state.view + ' :is(.packet, .charter)', at = -1;
    if (el && el !== document.body && el.closest('#bench, main')) {
      if (el.id) sel = '#' + el.id;
      else {
        sel = el.tagName.toLowerCase();
        Array.prototype.forEach.call(el.attributes, function (x) { if (/^data-/.test(x.name)) sel += '[' + x.name + '="' + x.value.replace(/["\\]/g, '\\$&') + '"]'; });
        if (sel.indexOf('[') < 0) sel = '';
      }
    }
    if (el && el.closest(panels)) at = Array.prototype.indexOf.call(document.querySelectorAll(panels), el.closest(panels));
    draw();
    if (!el || el === document.body || document.contains(el)) return;
    var again = null;
    try { again = sel ? document.querySelector(sel) : null; } catch (e) { again = null; }
    if (!again) {
      again = at >= 0 && document.querySelectorAll(panels)[at] ? document.querySelectorAll(panels)[at].querySelector('h3') : null;
      if (again) again.tabIndex = -1; else again = document.querySelector('#view-' + state.view + ' h2');
    }
    if (again) again.focus({ preventScroll: true });
  }
  // A figure typed into a box is applied when you leave it. The redraw waits until the press or key that left the box has done
  // its work; otherwise the button being pressed is replaced mid-press and the press is lost.
  var pressing = false, waiting = null;
  function soon() {
    clearTimeout(waiting);
    waiting = setTimeout(settle, pressing ? 1200 : 0);
  }
  function settle() {
    if (waiting === null) return;
    clearTimeout(waiting);
    waiting = null;
    refresh();
  }
  function refresh() { keepFocus(redraw); }
  function redraw() {
    clearTimeout(waiting);
    waiting = null;
    state.analysis = M.analyse(state.project);
    var pilots = state.project.pilots;
    if (state.pilot && !M.findPilot(state.project, state.pilot)) state.pilot = '';
    if (!state.pilot && pilots.length) {
      var waiting = pilots.filter(function (p) { return p.status === 'agreed'; });
      state.pilot = (waiting[0] || pilots[0]).ideaId;
    }
    renderHeader();
    renderView();
    saveLocal();
  }

  // ------------------------------------------------------------------ the hero: a potting bench drawn from the data

  function svgText(s) { return esc(s); }
  function wrapWords(text, width, lines) {
    var w = text.split(' '), out = [], cur = '';
    for (var i = 0; i < w.length; i++) {
      var next = cur ? cur + ' ' + w[i] : w[i];
      if (next.length > width && cur) { out.push(cur); cur = w[i]; } else cur = next;
      if (out.length >= lines) break;
    }
    if (out.length < lines && cur) out.push(cur);
    if (out.length === lines && w.join(' ').length > out.join(' ').length + 1) out[lines - 1] = out[lines - 1].slice(0, width - 1) + '...';
    return out;
  }
  function seedling(x, ground, height, leafy) {
    var top = ground - height, s = '';
    s += '<path d="M' + x + ' ' + ground + ' C ' + (x - 2) + ' ' + (ground - height * 0.45) + ' ' + (x + 3) + ' ' + (top + height * 0.3) + ' ' + x + ' ' + top + '" stroke="#4f7a45" stroke-width="3" fill="none" stroke-linecap="round"/>';
    var pairs = Math.max(1, Math.min(4, Math.round(height / 22)));
    for (var i = 0; i < pairs; i++) {
      var y = ground - (i + 1) * height / (pairs + 0.6), size = 9 + i * 1.5 + (leafy ? 4 : 0);
      s += '<path d="M' + x + ' ' + y + ' q ' + (-size) + ' ' + (-size * 0.2) + ' ' + (-size * 1.1) + ' ' + (-size * 0.9) + ' q ' + size * 0.8 + ' ' + (-size * 0.1) + ' ' + size * 1.1 + ' ' + size * 0.9 + 'z" fill="' + (i % 2 ? '#7ea36d' : '#6c955c') + '" stroke="#456b3c" stroke-width="1"/>';
      s += '<path d="M' + x + ' ' + (y - 4) + ' q ' + size + ' ' + (-size * 0.2) + ' ' + size * 1.1 + ' ' + (-size * 0.9) + ' q ' + (-size * 0.8) + ' ' + (-size * 0.1) + ' ' + (-size * 1.1) + ' ' + size * 0.9 + 'z" fill="' + (i % 2 ? '#6c955c' : '#86ab74') + '" stroke="#456b3c" stroke-width="1"/>';
    }
    s += '<ellipse cx="' + x + '" cy="' + (top - 2) + '" rx="' + (leafy ? 8 : 5) + '" ry="' + (leafy ? 5 : 3.5) + '" fill="#93b77e" stroke="#456b3c" stroke-width="1"/>';
    return s;
  }
  function pot(x, y, w) {
    var h = w * 0.82, s = '';
    s += '<path d="M' + (x - w / 2) + ' ' + y + ' h ' + w + ' l ' + (-w * 0.12) + ' ' + h + ' h ' + (-w * 0.76) + ' z" fill="#2f6597" stroke="#1c4268" stroke-width="2" stroke-linejoin="round"/>';
    s += '<rect x="' + (x - w / 2 - 4) + '" y="' + (y - 9) + '" width="' + (w + 8) + '" height="13" rx="3" fill="#4580b5" stroke="#1c4268" stroke-width="2"/>';
    s += '<path d="M' + (x + w / 2 - 6) + ' ' + (y + 10) + ' l ' + (-w * 0.06) + ' ' + (h - 16) + '" stroke="#a9d0ee" stroke-width="3" stroke-linecap="round" opacity=".75"/>';
    s += '<ellipse cx="' + x + '" cy="' + (y - 7) + '" rx="' + (w / 2) + '" ry="4" fill="#33251c"/>';
    return s;
  }
  // Things standing at the back of the bench, lit from the top right like everything else.
  function benchSvg() {
    var s = '<svg class="bench-back" viewBox="0 0 330 210" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg">';
    s += '<defs><linearGradient id="g-can" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#6f8b8a"/><stop offset=".7" stop-color="#d5e4e2"/><stop offset="1" stop-color="#9db4b2"/></linearGradient></defs>';
    s += '<g fill="#0f2e27" opacity=".16"><ellipse cx="52" cy="203" rx="62" ry="6"/><ellipse cx="166" cy="203" rx="44" ry="6"/><ellipse cx="262" cy="203" rx="50" ry="6"/></g>';
    s += '<g transform="translate(34,112)"><path d="M-4 90 V 22 q 0 -10 10 -10 h 56 q 10 0 10 10 V 90 z" fill="url(#g-can)" stroke="#40595a" stroke-width="2.5"/><path d="M-4 42 l -30 -36 l -8 6 l 34 60" fill="#8fa7a5" stroke="#40595a" stroke-width="2.5" stroke-linejoin="round"/>' +
      '<rect x="-52" y="-2" width="22" height="13" rx="3" transform="rotate(-40 -42 4)" fill="#c4d6d4" stroke="#40595a" stroke-width="2.5"/><path d="M8 13 q 26 -46 58 2 q 26 22 6 50" stroke="#40595a" stroke-width="5" fill="none"/><path d="M0 40 h 68" stroke="#6f8b8a" stroke-width="2"/></g>';
    s += seedling(166, 152, 104, true) + pot(166, 158, 56);
    s += '<g>' + pot(262, 166, 46) + '<path d="M232 144 h 60 v 14 h -60 z" fill="#4580b5" stroke="#1c4268" stroke-width="2"/><path d="M234 130 h 56 v 14 h -56 z" fill="#3a74a8" stroke="#1c4268" stroke-width="2"/></g>';
    return s + '</svg>';
  }
  // One cell of the seed tray for each idea, in rank order, so what gets planted is seen before it is read.
  var TRAY_MAX = 42, TRAY_FIRST = 12;
  function cellState(s, chosen) {
    if (chosen[s.id]) return ['planted', 'planted this round'];
    if (s.status === 'pilot') return ['glass', 'under glass: pilot running'];
    if (s.status === 'scaled') return ['out', 'planted out: scaled up'];
    if (s.status === 'stopped') return ['stopped', 'stopped'];
    if (s.status === 'parked') return ['parked', 'parked'];
    if (!s.complete) return ['gap', 'cannot be scored yet'];
    return ['idle', 'not planted this round'];
  }
  function chosenMap() {
    var m = {};
    state.analysis.portfolio.chosen.forEach(function (c) { m[c.id] = 1; });
    return m;
  }
  function trayHtml() {
    var a = state.analysis, p = state.project, all = a.scored, chosen = chosenMap(), n = a.drafts.length, h = '';
    var list = all.slice(0, TRAY_MAX), have = {};
    list.forEach(function (s) { have[s.id] = 1; });
    // A long list still shows every idea that was planted, wherever it ranks.
    if (all.length > TRAY_MAX) {
      var late = all.slice(TRAY_MAX).filter(function (s) { return chosen[s.id] || s.status === 'pilot' || s.status === 'scaled'; }).slice(0, 12);
      list = list.slice(0, TRAY_MAX - late.length).concat(late);
    }
    h += '<figcaption><span class="round"><span id="kicker-org">' + esc(p.settings.org || 'your own survey') + '</span>, ' + esc(p.round.name || 'next round') + '</span><span class="claim">' +
      (!all.length ? 'An empty tray, ready to sow' : n ? '<b>' + n + ' of ' + M.fmtInt(all.length) + '</b> ideas ' + (n === 1 ? 'gets' : 'get') + ' planted' : 'Nothing new planted from ' + M.plural(all.length, 'idea')) + '</span></figcaption>';
    h += '<div class="seedtray' + (state.trayAll ? ' all' : '') + '" role="group" aria-label="' + (all.length ? 'The ideas in rank order. Press one to see why it was or was not planted.' : 'Empty seed tray') + '">';
    var drawn = {}, tucked = 0;
    list.forEach(function (s, i) {
      var st = cellState(s, chosen), growing = ['planted', 'glass', 'out'].indexOf(st[0]) >= 0, later = i >= TRAY_FIRST && !growing;
      drawn[s.id] = st[0];
      if (later) tucked++;
      h += '<button type="button" class="cell is-' + st[0] + (later ? ' later' : '') + (state.drawn[s.id] !== st[0] ? ' fresh' : '') + '" data-act="cell" data-id="' + esc(s.id) + '" aria-pressed="' + (state.cell === s.id ? 'true' : 'false') + '" title="' + esc(s.title) + '"' +
        (st[0] === 'planted' ? ' style="--grown:' + Math.min(100, 70 + Math.round(s.priority * 0.4)) + '%"' : '') + '><i class="plant" aria-hidden="true"></i><b>' + esc(s.id) + '</b><span class="nm">' + esc(s.title) + '</span><span class="visually-hidden">, ' + st[1] + '</span></button>';
    });
    for (var i = list.length; i < Math.max(24, Math.ceil(list.length / 6) * 6); i++) h += '<span class="cell is-spare" aria-hidden="true"></span>';
    state.drawn = drawn;
    h += '</div>';
    if (tucked) h += '<button type="button" class="btn btn-line btn-small tray-more" data-act="tray-all" aria-expanded="' + state.trayAll + '">' + (state.trayAll ? 'Show fewer' : 'Show the other ' + M.plural(tucked, 'idea')) + '</button>';
    h += '<div class="tray-tip" id="tray-tip" aria-live="polite">' + tipHtml() + '</div>';
    return h;
  }
  function tipHtml() {
    var a = state.analysis, n = a.scored.length, s = state.cell ? a.byId[state.cell] : null;
    if (!n) return '<p>Bring in a survey export and every idea gets a cell here, best first.</p>';
    if (!s) return '<p>Best idea first, reading across. A yellow label means planted this round. <b>Press any cell to see why.</b>' + (n > TRAY_MAX ? ' ' + M.fmtInt(n - TRAY_MAX) + ' more ideas are in the list below.' : '') + '</p>';
    var why = '', left = a.portfolio.left.filter(function (l) { return l.id === s.id; })[0], st = cellState(s, chosenMap());
    if (st[0] === 'planted') why = 'Planted: it is in the best plan that fits this round.';
    else if (st[0] === 'glass') why = 'Under glass: its pilot is running.';
    else if (st[0] === 'out') why = 'Planted out: the pilot worked and was scaled up.';
    else if (st[0] === 'stopped') why = 'The pilot was stopped.';
    else why = left && left.why ? 'Not planted: ' + left.why.replace(/\.$/, '') + '.' : 'Not planted this round.';
    return '<p><b>' + esc(s.title) + '</b>' + (s.complete ? ', ranked ' + esc(M.ordinal(s.rank)) + ' with a score of ' + s.priority : '') + '. ' + esc(why) + '</p><button type="button" class="btn btn-line btn-small" data-act="see-idea" data-id="' + esc(s.id) + '">See its score</button>';
  }

  function renderHeader() {
    var a = state.analysis, p = state.project;
    if (state.cell && !a.byId[state.cell]) state.cell = '';
    $('bench').innerHTML = benchSvg() + trayHtml();
    var submitted = 0, merged = 0, people = {}, teams = {};
    p.ideas.forEach(function (x) {
      merged += x.mergedFrom.length;
      x.raisedBy.forEach(function (n) { people[n.toLowerCase()] = 1; });
      if (x.dept) teams[M.teamGroup(x.dept) || x.dept.toLowerCase()] = 1;
    });
    submitted = p.ideas.length + merged;
    var drafts = a.drafts, draftValue = 0;
    drafts.forEach(function (c) { draftValue += c.annual[1]; });
    var under = p.pilots.filter(function (x) { return x.status === 'agreed'; });
    var scaled = p.pilots.filter(function (x) { return x.status === 'scaled'; });
    var due = M.reviewsDue(p, state.today, 14);
    var html = '';
    var tray = label('ideas in the tray', p.ideas.length ? p.ideas.length + '' : 'None',
      p.ideas.length ? submitted + ' submitted by ' + Object.keys(people).length + ' people in ' + Object.keys(teams).length + ' teams; ' + merged + ' merged as duplicates.' : 'Drop in a survey export or type an idea to start.', 'idle');
    html += label('proposed pilots', String(drafts.length),
      drafts.length ? 'Likely worth ' + gbp(draftValue) + ' a year if the estimates hold; ' + (a.portfolio.weeks + a.portfolio.committedWeeks) + ' of ' + p.round.capacity + ' people-weeks.' : 'Nothing fits the round yet.', 'planted');
    var u = under[0], uv = u ? a.verdicts[u.ideaId] : null;
    html += label('running under glass', String(under.length),
      u ? esc(shortTitle(u.title, 34)) + ': the rule says <b>' + esc(verdictWord(uv.verdict).toLowerCase()) + '</b>' + (due.length && due[0].overdue ? '; review overdue.' : '.') :
        p.pilots.length ? 'None running now; ' + M.plural(p.pilots.length, 'pilot') + ' already decided.' : 'No pilot agreed yet.', 'glass' + (due.length && due[0].overdue ? ' warn' : ''));
    var sc = scaled[0], sv = sc ? a.verdicts[sc.ideaId] : null;
    html += label('planted out and scaled', String(scaled.length),
      sc && sv && sv.saving ? esc(shortTitle(sc.title, 34)) + ': ' + esc(result(sc.measure, sv.saving.point)) + ' (' + esc(sc.measure === 'sales' ? penny(sv.saving.lo) + ' to ' + penny(sv.saving.hi) : pct(sv.saving.lo) + ' to ' + pct(sv.saving.hi)) + ').' : 'Nothing judged and scaled yet.', 'out');
    $('headline').innerHTML = html + tray;
    $('proj-name').innerHTML = state.sample ? 'Sample, as if today were ' + esc(M.dateText(state.today)) : 'Your project';
    var on = $('org-name');
    if (document.activeElement !== on) on.value = p.settings.org;
    var b = $('banner');
    if (state.sample === 'kettlewick') {
      b.hidden = false;
      b.innerHTML = '<p>This is an <b>invented</b> ten-shop bakery: two staff surveys and a messy workshop export, scored and planned, with two pilots run.</p>' +
        '<div class="row"><button type="button" class="btn btn-tool" data-act="try-messy">Read the messy export again</button></div>';
    } else if (state.sample === 'marrowby') {
      b.hidden = false;
      b.innerHTML = '<p>This is an <b>invented</b> student team\'s workshop for a garden centre: nine ideas pasted in and four estimate sheets combined.</p>' +
        '<div class="row"><button type="button" class="btn btn-tool" data-act="try-ratings">Combine the four sheets again</button><button type="button" class="btn btn-tool" data-act="sample">Back to the bakery sample</button></div>';
    } else {
      b.hidden = true;
      b.innerHTML = '';
    }
    $('tab-s-ideas').textContent = M.plural(p.ideas.length, 'idea') + ', ' + M.plural(a.duplicates.length, 'possible duplicate');
    $('tab-s-score').textContent = a.scored.length ? 'Top: ' + shortTitle(a.scored[0].title, 18) : 'Score and rank';
    $('tab-s-pilots').textContent = a.drafts.length + ' proposed, ' + under.length + ' under glass';
    var ev = state.pilot ? a.verdicts[state.pilot] : null;
    $('tab-s-evidence').textContent = p.pilots.length ? p.decisions.length + ' decided, ' + due.filter(function (d) { return d.overdue; }).length + ' overdue' : 'Evidence and decision';
    if (ev) { /* keeps the tab text short */ }
  }
  function label(k, v, s, cls) {
    return '<div class="plant-label k-' + cls + '"><i class="mini is-' + cls.split(' ')[0] + '" aria-hidden="true"><i class="plant"></i></i><p><span class="pl-v">' + v + '</span> <span class="pl-k">' + esc(k) + '</span><span class="pl-s">' + s + '</span></p></div>';
  }

  // ------------------------------------------------------------------ views

  function renderView() { keepFocus(drawView); }
  function openFolds(el) {
    var m = {};
    el.querySelectorAll('details[open] > summary').forEach(function (x) { m[x.textContent.replace(/[0-9]+/g, '')] = 1; });
    return m;
  }
  function drawView() {
    var views = ['ideas', 'score', 'pilots', 'evidence', 'how'];
    views.forEach(function (v) {
      var el = $('view-' + v), tab = $('tab-' + v);
      el.hidden = v !== state.view;
      // Hidden views are emptied, so the page holds one view at a time and its charts are drawn only when seen.
      if (v !== state.view) el.innerHTML = '';
      tab.setAttribute('aria-selected', v === state.view ? 'true' : 'false');
      tab.tabIndex = v === state.view ? 0 : -1;
    });
    document.body.classList.remove('print-charters');
    var fn = { ideas: renderIdeas, score: renderScore, pilots: renderPilots, evidence: renderEvidence, how: renderHow }[state.view];
    // What was unfolded, and anything half typed, survives the redraw.
    var box = $('view-' + state.view), folds = openFolds(box);
    box.innerHTML = fn();
    box.querySelectorAll('details:not([open]) > summary').forEach(function (x) { if (folds[x.textContent.replace(/[0-9]+/g, '')]) x.parentNode.open = true; });
    Object.keys(state.typed).forEach(function (id) { var t = $(id); if (t) t.value = state.typed[id]; });
    afterRender();
  }
  function afterRender() {
    var m = $('matrix');
    if (m) m.innerHTML = matrixSvg(m.clientWidth || 640);
    var d = $('dotstrip');
    if (d) d.innerHTML = dotStrip(d.clientWidth || 600);
    var c = $('confirm-slot');
    c.innerHTML = state.confirm ? confirmHtml() : '';
  }
  function head(stage, title, text) {
    return '<div class="view-head" data-stage="' + esc(stage) + '"><h2 tabindex="-1">' + esc(title) + '</h2><p>' + text + '</p></div>';
  }

  // ---- 1. Seed packets: ideas and checks

  var FIELD_CHOICES = [['', 'Ignore this column']].concat(M.FIELDS.map(function (f) { return [f[0], f[1]]; }));
  function renderIdeas() {
    var p = state.project, a = state.analysis, h = '';
    h += head('Stage 1', 'Sow the ideas', 'Bring in what your staff submitted, merge the near-duplicates and see what each idea still needs before it can be scored.');
    h += '<div class="grid grid-3-2"><div>';
    h += '<div class="tray" id="tray-ideas" data-drop="ideas"><p class="tray-t">Drop your survey export here</p><p>CSV or TSV from any forms tool or spreadsheet. Messy is fine: columns are matched by what they mean.</p>' +
      '<div class="row"><button type="button" class="btn btn-main" data-act="choose-ideas">Choose files</button><button type="button" class="btn btn-line" data-act="toggle-paste">Paste a table</button><button type="button" class="btn btn-line" data-act="toggle-type">Type an idea</button></div></div>';
    if (state.pasteOpen) {
      h += '<div class="packet" style="margin-top:16px"><h3>Paste a table</h3><p class="sub">Copy the rows from a spreadsheet (with the header row) and paste them here.</p>' +
        '<label for="paste-box" class="visually-hidden">Pasted table</label><textarea id="paste-box" placeholder="Idea&#9;Team&#9;Times per month&#9;Minutes each ..."></textarea>' +
        '<div class="row" style="margin-top:10px"><button type="button" class="btn btn-go" data-act="read-paste">Read this table</button><button type="button" class="btn btn-plain" data-act="toggle-paste">Close</button></div></div>';
    }
    if (state.typeOpen) h += typeForm();
    h += importReport();
    if (!p.ideas.length && !state.lastRead) h += startCard();
    h += '</div><div class="helpers">';
    h += '<div class="packet sage"><h3>No survey yet?</h3>' +
      '<p class="sub">Paste these questions into your own form, or start from the template.</p>' +
      '<div class="row"><button type="button" class="btn btn-tool" data-act="copy-questions">Copy the form questions</button><button type="button" class="btn btn-tool" data-act="dl-questions">Questions (.txt)</button><button type="button" class="btn btn-tool" data-act="dl-template">Template (.csv)</button></div>' +
      '</div>';
    h += workshopCard();
    h += '</div></div>';
    h += ratingsSummaryCard();
    h += checksCard();
    h += changesCard();
    h += registerCard();
    return h;
  }
  function changesCard() {
    var p = state.project, ch = M.changesSince(p, state.analysis);
    if (!ch) return '';
    var lines = M.changesText(ch), due = M.reviewsDue(p, state.today, 14);
    var h = '<div class="packet glassy" id="changes">';
    h += '<h3>What changed since ' + esc(M.dateText(M.fromIso(ch.since))) + '</h3><ul class="plain changes">';
    lines.forEach(function (t) { h += '<li>' + esc(t) + '</li>'; });
    due.forEach(function (d) {
      h += '<li class="' + (d.overdue ? 'due' : '') + '">' + esc(d.title) + ': review ' + (d.overdue ? esc((-d.daysAway) + ' days overdue') : d.daysAway === 0 ? 'today' : 'in ' + d.daysAway + ' days') +
        ' (' + esc(M.dateShort(M.fromIso(d.review))) + '). <button type="button" class="btn btn-plain btn-small" data-act="go-evidence" data-id="' + d.ideaId + '">Judge it</button></li>';
    });
    h += '</ul><p class="note">Saving the project sets a new checkpoint. Read next quarter\'s export on top of a saved project and only the new responses are added.</p></div>';
    return h;
  }
  function typeForm() {
    var sel = function (id, opts) { return '<select id="' + id + '"><option value=""></option>' + opts.map(function (o) { return '<option>' + esc(o) + '</option>'; }).join('') + '</select>'; };
    return '<div class="packet" style="margin-top:16px"><h3>Type an idea</h3><p class="sub">For a workshop where ideas are called out rather than collected by form.</p><div class="form-grid">' +
      '<div class="field wide"><label for="t-title">Idea</label><input type="text" id="t-title"></div>' +
      '<div class="field"><label for="t-dept">Team</label><input type="text" id="t-dept"></div>' +
      '<div class="field"><label for="t-name">Raised by</label><input type="text" id="t-name"></div>' +
      '<div class="field wide"><label for="t-process">Task today</label><input type="text" id="t-process"></div>' +
      '<div class="field"><label for="t-volume">Times a month</label><input type="text" id="t-volume" placeholder="300 or 200-400"></div>' +
      '<div class="field"><label for="t-minutes">Minutes each</label><input type="text" id="t-minutes" placeholder="25"></div>' +
      '<div class="field"><label for="t-share">Time AI could save</label>' + sel('t-share', M.SHARE_OPTIONS) + '</div>' +
      '<div class="field"><label for="t-err">Mistakes per 100</label><input type="text" id="t-err" placeholder="4"></div>' +
      '<div class="field"><label for="t-cost">Cost of a mistake (\u00a3)</label><input type="text" id="t-cost"></div>' +
      '<div class="field"><label for="t-rev">Extra sales a month (\u00a3)</label><input type="text" id="t-rev"></div>' +
      '<div class="field"><label for="t-owner">Data owner</label><input type="text" id="t-owner"></div>' +
      '<div class="field"><label for="t-where">Where the data lives</label>' + sel('t-where', M.WHERE_OPTIONS) + '</div>' +
      '<div class="field wide"><label for="t-systems">Systems (separate with ;)</label><input type="text" id="t-systems" placeholder="Till and sales; Email"></div>' +
      '<div class="field"><label for="t-customer">Customers see it?</label>' + sel('t-customer', M.YESNO_OPTIONS) + '</div>' +
      '<div class="field"><label for="t-personal">Personal data?</label>' + sel('t-personal', M.YESNO_OPTIONS) + '</div>' +
      '<div class="field"><label for="t-people">Decisions about people?</label>' + sel('t-people', M.YESNO_OPTIONS) + '</div>' +
      '</div><div class="row" style="margin-top:12px"><button type="button" class="btn btn-go" data-act="add-typed">Add to the tray</button><button type="button" class="btn btn-plain" data-act="toggle-type">Close</button></div></div>';
  }
  function importReport() {
    var r = state.lastRead;
    if (!r) return '';
    var res = r.res, h = '<div class="packet" style="margin-top:16px" id="import-report"><h3>' + (res.error ? 'Could not read ' : 'Read from ') + esc(res.name) + '</h3>';
    if (res.error) h += '<div class="alert">' + esc(res.error) + '</div>';
    else {
      h += '<p><b>' + M.fmtInt(res.rows) + '</b> ' + (res.rows === 1 ? 'row' : 'rows') + ' read' + (res.blank ? ', ' + M.plural(res.blank, 'blank row') + ' skipped' : '') + '. ' +
        (r.added ? '<b>' + M.fmtInt(r.added) + '</b> ' + (r.added === 1 ? 'idea' : 'ideas') + ' added' : 'No new ideas added') +
        (r.repeats ? ', ' + M.fmtInt(r.repeats) + ' already in the tray' : '') + '.' + (r.fresh ? ' A fresh project was started for your file.' : '') + '</p>';
      if (state.project.ideas.length) h += '<div class="row" style="margin-bottom:12px"><button type="button" class="btn btn-go" data-act="go" data-view="score">See how they score</button><span class="note">or check the reading first, below</span></div>';
      if (r.capped) h += '<div class="alert">The tray holds up to ' + M.fmtInt(M.MAX_IDEAS) + ' ideas, so ' + M.plural(r.capped, 'more idea') + (r.capped === 1 ? ' was' : ' were') + ' not added. Shortlist the ideas first, or split the file across projects.</div>';
    }
    var errs = res.messages.filter(function (x) { return x.level === 'error'; }), notes = res.messages.filter(function (x) { return x.level !== 'error'; });
    // Questions that were not found, or are empty in every row, are said up front, with the way to fix them.
    var gaps = res.messages.filter(function (x) { return x.row === 0 && /^No column was matched|column is empty in every row|was not matched to any question/.test(x.text); });
    if (gaps.length && !res.error) {
      h += '<div class="alert"><b>Check the columns.</b><ul class="plain gaps">' + gaps.map(function (x) { return '<li>' + esc(x.text.replace(/ If (your form asked it|it answers one of the questions), choose (that column|it) under Which column is which\./, '')) + '</li>'; }).join('') +
        '</ul>Open <b>Which column is which</b> below to choose the right columns, then read the file again.</div>';
    }
    if (res.messages.length || (r.repeatMsgs && r.repeatMsgs.length)) {
      h += '<details' + (errs.length ? ' open' : '') + '><summary>' + M.plural(errs.length, 'problem') + ' and ' + M.plural(notes.length, 'note') + '</summary><ul class="msgs">';
      h += msgList(res.messages.concat(r.repeatMsgs || []), function (x) { return x.level === 'error' ? 'error' : ''; });
      h += '</ul></details>';
    }
    if (res.mapping && res.mapping.length) {
      h += '<details' + (res.error || gaps.length ? ' open' : '') + ' style="margin-top:10px"><summary>Which column is which (change any of them)</summary>';
      h += '<div class="table-wrap map-wrap" style="margin-top:8px;max-height:360px"><table class="map-table"><thead><tr><th>Column in your file</th><th>First answer</th><th>Read as</th></tr></thead><tbody>';
      res.mapping.forEach(function (mp, i) {
        var first = '';
        for (var k = 0; k < r.sampleRows.length; k++) if (r.sampleRows[k][i]) { first = r.sampleRows[k][i]; break; }
        h += '<tr><td class="mh">' + esc(shortTitle(mp.header || '(no header)', 70)) + '</td><td class="s">' + esc(shortTitle(first, 40)) + '</td><td><label class="visually-hidden" for="map-' + i + '">Read column ' + (i + 1) + ' as</label><select id="map-' + i + '" data-map="' + i + '">' +
          FIELD_CHOICES.map(function (c) { return '<option value="' + c[0] + '"' + (c[0] === mp.field ? ' selected' : '') + '>' + esc(c[1]) + '</option>'; }).join('') + '</select></td></tr>';
      });
      h += '</tbody></table></div><div class="row" style="margin-top:10px"><button type="button" class="btn btn-go" data-act="reread">Read again with these columns</button></div></details>';
    }
    return h + '</div>';
  }
  function startCard() {
    return '<div class="packet glassy" style="margin-top:16px"><h3>From a survey to a short list</h3><ol class="steps">' +
      '<li><b>Ask.</b> Paste the form questions (right) into your own form, or use any survey you already ran: the columns are matched by meaning.</li>' +
      '<li><b>Export.</b> Download the responses as CSV and drop the file in the seed tray, or copy the rows from a spreadsheet and paste them.</li>' +
      '<li><b>Check and score.</b> Merge the near-duplicates, fill the gaps the checks list, then open Scores.</li></ol>' +
      '<p class="small">No export to hand? Try it with the invented bakery\'s files:</p><div class="row"><button type="button" class="btn btn-tool" data-act="try-file" data-name="kettlewick-ideas-form.csv">Read the survey export</button>' +
      '<button type="button" class="btn btn-tool" data-act="try-file" data-name="kettlewick-shop-workshop.csv">Read the messy workshop export</button></div></div>';
  }
  function workshopCard() {
    var n = state.project.ideas.filter(function (x) { return x.status === 'idea'; }).length;
    if (!n) return '';
    return '<div class="packet"><h3>Several people estimating?</h3>' +
      '<p class="sub">Send out the sheet for these ' + n + ' ideas, then read the replies back. Ranges widen to cover everyone and big disagreements are listed.</p>' +
      '<div class="row" data-drop="ratings"><button type="button" class="btn btn-tool" data-act="dl-ratings-sheet">Estimates sheet (.csv)</button><button type="button" class="btn btn-tool" data-act="choose-ratings">Read people\'s sheets</button></div></div>';
  }
  function ratingsSummaryCard() {
    var rs = state.ratingsSummary;
    if (!rs) return '';
    var people = {}, flags = 0;
    rs.summary.forEach(function (r) { r.raters.forEach(function (x) { people[x] = 1; }); flags += r.flags.length; });
    var h = '<div class="packet sage" id="ratings-report">';
    h += '<div class="row spread"><h3>' + M.plural(Object.keys(people).length, 'person', 'people') + ', ' + M.plural(rs.count, 'estimate') + ', ' + M.plural(flags, 'disagreement') + ' to talk through</h3><button type="button" class="btn btn-tool" data-act="dl-ratings">Combined estimates (.csv)</button></div>';
    if (rs.messages.length) h += '<details><summary>' + M.plural(rs.messages.length, 'entry', 'entries') + ' could not be used</summary><ul class="msgs">' + rs.messages.map(function (m) { return '<li class="error">' + esc(m) + '</li>'; }).join('') + '</ul></details>';
    h += '<div class="table-wrap" style="margin-top:10px"><table><thead><tr><th>Idea</th><th>People</th><th>Talk it through</th></tr></thead><tbody>';
    rs.summary.forEach(function (r) {
      h += '<tr><td><span class="t">' + esc(r.title) + '</span><br><span class="s">' + esc(r.id) + '</span></td><td>' + esc(r.raters.join(', ')) + '</td><td>' + (r.flags.length ? r.flags.map(esc).join('<br>') : '<span class="muted">close enough</span>') + '</td></tr>';
    });
    return h + '</tbody></table></div></div>';
  }
  function readRatingsFiles(files) {
    var got = [], left = files.length;
    if (!left) return;
    files.forEach(function (f, i) {
      readFile(f, function (text) {
        got[i] = { name: f.name, text: text };
        left--;
        if (!left) combineSheets(got);
      });
    });
  }
  function combineSheets(sheets) {
    var p = state.project, ratings = [], messages = [], errors = [];
    sheets.forEach(function (sh) {
      var r = M.readRatings(sh.text, p, sh.name);
      if (r.error) { errors.push(sh.name + ': ' + r.error); return; }
      r.ratings.forEach(function (x) { ratings.push(x); });
      r.messages.forEach(function (m) { messages.push(sh.name + ', ' + m); });
    });
    if (!ratings.length) { toast(errors.length ? errors.join(' ') : 'No estimates could be read from those sheets.'); return; }
    var people = {}, ideas = {};
    ratings.forEach(function (x) { people[x.rater] = 1; ideas[x.id] = 1; });
    ask('Combine ' + M.plural(ratings.length, 'estimate') + ' from ' + M.plural(Object.keys(people).length, 'person', 'people') + ' for ' + M.plural(Object.keys(ideas).length, 'idea') + '? Their figures replace those ideas\' current low, likely and high.', 'Combine them', function () {
      if (state.sample) { state.sample = ''; state.today = realToday(); }
      var summary = M.combineRatings(p, ratings);
      state.ratingsSummary = { summary: summary, count: ratings.length, messages: errors.concat(messages) };
      refresh();
      var el = $('ratings-report');
      if (el) el.scrollIntoView({ block: 'nearest' });
      toast('Combined the estimates.');
    });
  }
  function checksCard() {
    var a = state.analysis, p = state.project, h = '<div class="packet"><h3>Before you score</h3>', col = '</div><div>';
    if (!p.ideas.length) return h + '<p class="sub">Checks appear here once ideas are in the tray.</p></div>';
    h += '<div class="checks"><div><h4>Possible duplicates</h4>';
    if (!a.duplicates.length) h += '<p class="note">None found: no two ideas share most of their key words.</p>';
    a.duplicates.slice(0, 12).forEach(function (d) {
      var x = M.findIdea(p, d.a), y = M.findIdea(p, d.b);
      h += '<div class="alert info"><p style="margin:0 0 4px"><b>' + esc(d.a) + '</b> ' + esc(x.title) + ' <span class="muted">(' + esc(x.dept || 'no team') + ')</span><br><b>' + esc(d.b) + '</b> ' + esc(y.title) + ' <span class="muted">(' + esc(y.dept || 'no team') + ')</span></p>' +
        '<p class="small" style="margin:0 0 6px">' + esc(d.why) + '.</p><div class="row"><button type="button" class="btn btn-go btn-small" data-act="merge" data-keep="' + d.a + '" data-drop="' + d.b + '">Merge ' + d.b + ' into ' + d.a + '</button>' +
        '<button type="button" class="btn btn-plain btn-small" data-act="not-dup" data-a="' + d.a + '" data-b="' + d.b + '">Not the same idea</button></div></div>';
    });
    if (a.duplicates.length > 12) h += '<p class="note">And ' + M.plural(a.duplicates.length - 12, 'more pair') + '.</p>';
    var live = p.ideas.filter(function (x) { return x.status === 'idea' || x.status === 'parked'; });
    if (live.length > 1) {
      // A long tray gets two ID boxes rather than two lists of every idea, which would slow the page down.
      var opts = live.length > 200 ? '' : live.map(function (x) { return '<option value="' + x.id + '">' + esc(x.id + ' ' + shortTitle(x.title, 38)) + '</option>'; }).join('');
      var pick = function (id) { return opts ? '<select id="' + id + '">' + opts + '</select>' : '<input type="text" id="' + id + '" placeholder="an ID such as I07" autocomplete="off">'; };
      h += '<details class="hand-merge"><summary>Merge two ideas by hand</summary><p class="note">For a pair the checks did not spot. The first keeps its wording; the second\'s answers fill its gaps and widen its ranges.</p><div class="form-grid">' +
        '<div class="field"><label for="mh-keep">Keep</label>' + pick('mh-keep') + '</div><div class="field"><label for="mh-drop">Merge into it</label>' + pick('mh-drop') + '</div></div>' +
        '<div class="row" style="margin-top:8px"><button type="button" class="btn btn-go btn-small" data-act="merge-hand">Merge</button></div></details>';
    }
    var fallback = {};
    p.ideas.forEach(function (x) { if (x.dept && M.rateFor(p.settings, x.dept).source === 'default') fallback[x.dept] = 1; });
    var fb = Object.keys(fallback).sort();
    if (fb.length) h += '<h4>Hourly rates</h4><p class="note">' + esc(M.listText(fb)) + (fb.length === 1 ? ' has' : ' have') + ' no rate of ' + (fb.length === 1 ? 'its' : 'their') + ' own, so ' + (fb.length === 1 ? 'it uses' : 'they use') +
      ' the default of ' + esc(penny(M.rateFor(p.settings, '').pence)) + ' an hour. <button type="button" class="btn btn-plain btn-small" data-act="go" data-view="score">Set team rates</button></p>';
    h += col + '<h4>Missing what scoring needs' + (a.missing.length ? ', ' + M.plural(a.missing.length, 'idea') : '') + '</h4>';
    if (!a.missing.length) h += '<p class="note">Every idea has its volume, minutes, data owner and mistake rate.</p>';
    else {
      h += '<ul class="msgs">';
      a.missing.slice(0, 40).forEach(function (x) {
        h += '<li class="' + (x.missing.indexOf('volume') >= 0 || x.missing.indexOf('minutes') >= 0 ? 'error' : '') + '"><b>' + esc(x.id) + '</b> ' + esc(x.title) + ': needs ' + esc(M.missingText(x.missing)) + '. <button type="button" class="btn btn-plain btn-small" data-act="workings" data-id="' + x.id + '">Fill in</button></li>';
      });
      h += '</ul>';
    }
    return h + '</div></div></div>';
  }
  function triText(t, kind) {
    if (!t) return '<span class="muted">none</span>';
    var f = function (x) { return kind === 'min' ? M.tenths(x) : kind === 'rate' ? M.tenths(x) : kind === 'gbp' ? gbp(x) : M.fmtInt(x); };
    var lo = t[0] === null ? t[1] : t[0], hi = t[2] === null ? t[1] : t[2];
    return lo === hi ? f(lo) : f(lo) + ' to ' + f(hi);
  }
  function registerCard() {
    var p = state.project, h = '<div class="packet">';
    h += '<div class="row spread"><h3>All ' + M.plural(p.ideas.length, 'idea') + ', read and tidied</h3><div class="row"><button type="button" class="btn btn-tool" data-act="dl-register">Register (.csv)</button></div></div>';
    if (!p.ideas.length) return h + '<p class="sub">Nothing in the tray yet. Drop a survey export above, paste a table or type an idea.</p></div>';
    h += '<div class="table-wrap register" tabindex="0" role="region" aria-label="All ideas"><table class="stack"><thead><tr><th>ID</th><th>Idea</th><th class="n">Times a month</th><th class="n">Minutes</th><th class="n">Mistakes per 100</th><th>Data owner</th><th>Checks</th><th>Status</th></tr></thead><tbody>';
    var list = p.ideas.slice(0, 400);
    list.forEach(function (x) {
      var miss = M.missingFor(x), flags = M.riskFlags(x);
      h += '<tr><td class="mono">' + esc(x.id) + '</td><td><span class="t">' + esc(x.title) + '</span><br><span class="s">' + esc(x.dept || 'no team') + ' \u00b7 ' + esc(x.raisedBy.length ? x.raisedBy.join(', ') : 'no name') +
        (x.mergedFrom.length ? ' \u00b7 merged with ' + esc(x.mergedFrom.map(function (z) { return z.split(' ')[0]; }).join(', ')) : '') + '</span></td>' +
        '<td class="n" data-l="Times a month">' + triText(x.volume, '') + '</td><td class="n" data-l="Minutes each">' + triText(x.minutes, 'min') + '</td><td class="n" data-l="Mistakes per 100">' + triText(x.errRate, 'rate') + '</td><td data-l="Data owner">' + (esc(x.dataOwner) || '<span class="muted">none</span>') + '</td><td class="tags">' +
        (miss.length ? '<span class="chip twine">needs ' + esc(miss.length) + '</span> ' : '') + (flags.length ? '<span class="chip gov">governance</span>' : '') + '</td><td class="tags"><span class="chip ' +
        (x.status === 'idea' ? 'plain' : x.status === 'stopped' ? 'gov' : 'glass') + '">' + esc(M.statusText(x.status)) + '</span></td></tr>';
    });
    h += '</tbody></table></div>';
    if (p.ideas.length > 400) h += '<p class="note">Showing the first 400 of ' + p.ideas.length + '; the register CSV has them all.</p>';
    if (p.imports.length) h += '<p class="note" style="margin-top:10px">Read so far: ' + p.imports.map(function (im) { return esc(im.name) + ' (' + im.added + ' added' + (im.repeats ? ', ' + im.repeats + ' repeats' : '') + ')'; }).join('; ') + '.</p>';
    return h + '</div>';
  }

  // ---- 2. Plant labels: score and rank

  function renderScore() {
    var a = state.analysis, p = state.project, st = p.settings, h = '';
    h += head('Stage 2', 'Score them in the open', 'Each idea is scored on its value, how easy it is to set up and how soon it pays. Every input and weight can be opened and changed.');
    if (!a.scored.length) return h + '<div class="packet"><p class="sub">No ideas to score yet. <button type="button" class="btn btn-plain" data-act="go" data-view="ideas">Bring some in</button></p></div>';
    h += '<div class="grid grid-3-2"><div class="packet glassy"><h3>Value against effort, ' + a.scored.filter(function (s) { return s.complete; }).length + ' ideas</h3>' +
      '<div class="chart" id="matrix" role="img" aria-label="Chart of likely value a year against pilot effort in people-weeks for each idea"></div>' +
      '<div class="legend"><span><i class="lg-chosen"></i>planted this round</span><span><i class="lg-done"></i>already piloted</span><span><i class="lg-other"></i>other ideas</span></div></div>';
    h += '<div>' + settingsCard() + '</div></div>';
    var teams = {};
    a.scored.forEach(function (s) { if (s.dept) teams[s.dept] = 1; });
    h += '<div class="row spread filter-row"><div class="row"><label for="team-filter">Team</label><select id="team-filter" data-ui="team" style="width:auto"><option value="">All teams</option>' +
      Object.keys(teams).sort().map(function (t) { return '<option' + (t === state.filterTeam ? ' selected' : '') + '>' + esc(t) + '</option>'; }).join('') + '</select></div>' +
      '<div class="row"><button type="button" class="btn btn-tool" data-act="dl-scored">Scored register (.csv)</button></div></div>';
    h += '<ol class="ranked" aria-label="Ideas in rank order">';
    var shown = 0;
    a.scored.forEach(function (s) {
      if (state.filterTeam && s.dept !== state.filterTeam) return;
      if (shown >= 200) return;
      shown++;
      h += rankCard(s);
    });
    h += '</ol>';
    if (shown >= 200) h += '<p class="note">Showing the first 200; the scored CSV has every idea.</p>';
    return h;
  }
  function settingsCard() {
    var st = state.project.settings, w = st.weights, ew = st.easeWeights;
    var num = function (id, label, val, key, hint, step) {
      return '<div class="field"><label for="' + id + '">' + label + (hint ? ' <span class="hint">' + hint + '</span>' : '') + '</label><input type="number" id="' + id + '" value="' + val + '" data-setting="' + key + '" step="' + (step || 1) + '" min="0"></div>';
    };
    var h = '<div class="packet sage"><h3>How the score is made</h3>';
    h += '<p class="small">Score = (value \u00d7 ' + w.value + ' + ease \u00d7 ' + w.ease + ' + speed \u00d7 ' + w.speed + ') \u00f7 ' + (w.value + w.ease + w.speed) + (st.riskPenalty ? ' \u2212 ' + st.riskPenalty + ' per governance flag' : '') + '. Value scores full marks at ' + gbp(st.fullMarks) + ' a year.</p>';
    h += '<div class="form-grid">' + num('w-value', 'Weight on value', w.value, 'weights.value') + num('w-ease', 'Weight on ease', w.ease, 'weights.ease') + num('w-speed', 'Weight on speed', w.speed, 'weights.speed') +
      num('s-full', 'Full marks value', M.idiv(st.fullMarks, 100), 'fullMarks', '\u00a3 a year') + '</div>';
    h += '<details style="margin-top:12px"><summary>More settings: costs, spread, ease weights</summary><div class="form-grid" style="margin-top:10px">' +
      num('s-spread', 'Spread for single numbers', st.spread, 'spread', '% either side') + num('s-week', 'Cost of a people-week', M.idiv(st.weekCost, 100), 'weekCost', '\u00a3') +
      num('s-gov', 'Governance review adds', st.governanceWeeks, 'governanceWeeks', 'weeks') + num('s-pen', 'Points off per flag', st.riskPenalty, 'riskPenalty') +
      num('s-weeks', 'Pilot length', st.pilotWeeks, 'pilotWeeks', 'weeks') + num('s-pay', 'Payback limit', st.paybackLimit, 'paybackLimit', 'months') +
      num('s-user', 'Licence per user', M.idiv(st.userCost, 100), 'userCost', '\u00a3 a month') + num('s-vline', 'Matrix value line', M.idiv(st.valueLine, 100), 'valueLine', '\u00a3 a year') +
      num('s-margin', 'Margin on extra sales', st.margin, 'margin', '%') +
      num('e-data', 'Ease weight: data', ew.data, 'easeWeights.data') + num('e-int', 'Ease weight: systems', ew.integration, 'easeWeights.integration') +
      num('e-skill', 'Ease weight: skills', ew.skills, 'easeWeights.skills') + num('e-change', 'Ease weight: change', ew.change, 'easeWeights.change') + '</div>';
    h += '<div class="form-grid" style="margin-top:12px">' + num('s-longest', 'Longest baseline or pilot', st.longestWeeks, 'longestWeeks', 'weeks') + '</div>';
    h += '<h4>Loaded hourly cost by team</h4><p class="note">Wage plus employer costs; time saved is valued at these rates. A team without its own rate uses the rate for its kind of team, or the default (Other).</p><div class="form-grid">';
    st.hourly.forEach(function (row, i) {
      h += '<div class="field"><label for="hr-' + i + '">' + esc(row[0] === 'Other' ? 'Other (default)' : row[0]) + ' <span class="hint">\u00a3 an hour</span></label><input type="number" id="hr-' + i + '" step="0.1" min="0" value="' + M.decimal(row[1], 2) + '" data-hourly="' + i + '"></div>';
    });
    var own = {}, extra = [];
    st.hourly.forEach(function (row) { own[row[0].toLowerCase()] = 1; });
    state.project.ideas.forEach(function (x) { if (x.dept && !own[x.dept.toLowerCase()]) { own[x.dept.toLowerCase()] = 1; extra.push(x.dept); } });
    extra.sort().forEach(function (t, i) {
      var rf = M.rateFor(st, t);
      h += '<div class="field"><label for="ht-' + i + '">' + esc(t) + ' <span class="hint">' + (rf.source === 'like' ? 'uses the ' + esc(rf.like) + ' rate' : 'uses the default') + '</span></label><input type="number" id="ht-' + i + '" step="0.1" min="0" placeholder="' + M.decimal(rf.pence, 2) + '" data-team-rate="' + esc(t) + '"></div>';
    });
    h += '</div></details></div>';
    return h;
  }
  function rangeBar(s, max) {
    var w = function (v) { return Math.max(0, Math.min(100, max > 0 ? v / max * 100 : 0)); };
    return '<div class="range" aria-hidden="true"><div class="axis"></div><div class="bar" style="left:' + w(s.annual[0]) + '%;width:' + Math.max(1, w(s.annual[2]) - w(s.annual[0])) + '%"></div><div class="knot" style="left:' + w(s.annual[1]) + '%"></div></div>' +
      '<div class="range-labels"><b>' + gbp(s.annual[1]) + '</b> a year likely <span>(' + gbp(s.annual[0]) + ' to ' + gbp(s.annual[2]) + ')</span></div>';
  }
  function pips(s) {
    var names = [['data', 'data'], ['integration', 'systems'], ['skills', 'skills'], ['change', 'change']], h = '<div class="pips">';
    names.forEach(function (n) {
      var v = s.ease[n[0]], dots = '';
      for (var i = 1; i <= 5; i++) dots += '<i class="' + (i <= v ? 'on' : '') + '"></i>';
      h += '<div class="pip ' + (v <= 2 ? 'low' : '') + '"><div class="dots">' + dots + '</div>' + n[1] + ' ' + v + '</div>';
    });
    return h + '</div>';
  }
  function rankCard(s) {
    var a = state.analysis, max = 0, chosen = a.portfolio.chosen.some(function (c) { return c.id === s.id; });
    a.scored.forEach(function (x) { if (x.annual[2] > max) max = x.annual[2]; });
    var open = !!state.open[s.id], st = cellState(s, chosenMap());
    var h = '<li class="rank-card is-' + st[0] + (s.complete ? '' : ' dim') + (open ? ' open' : '') + '" id="rank-' + s.id + '"><div class="rank-stake"><i class="mini is-' + st[0] + '" aria-hidden="true"><i class="plant"></i></i><span class="r"><span class="visually-hidden">Rank </span>' + s.rank + '</span></div><div class="rank-body"><div class="rank-line">';
    h += '<div class="rt"><h3>' + esc(s.title) + '</h3><span class="meta">' + esc(s.id) + ' \u00b7 ' + esc(s.dept || 'no team') + '</span>' +
      (s.status !== 'idea' ? '<span class="chip glass">' + esc(M.statusText(s.status)) + '</span>' : '') + (chosen ? '<span class="chip planted">proposed pilot</span>' : '') +
      (s.complete ? '' : '<span class="chip gov">cannot be valued yet</span>') + (s.governance ? '<span class="chip gov">governance review</span>' : '') + '</div>';
    h += '<div class="metric">' + (s.complete ? rangeBar(s, max) : '<p class="note">Needs ' + esc(M.missingText(M.missingFor(M.findIdea(state.project, s.id)))) + '.</p>') + '</div>';
    h += '<div class="score"><b>' + s.priority + '</b><span>score</span></div>';
    h += '<button type="button" class="btn btn-line btn-small" data-act="workings" data-id="' + s.id + '" aria-expanded="' + (open ? 'true' : 'false') + '" aria-label="' + (open ? 'Hide' : 'Show') + ' the workings for ' + esc(s.title) + '">' + (open ? 'Close' : 'Workings') + '</button></div>';
    if (open) {
      h += '<p class="reason">' + esc(s.reason) + '</p>';
      if (s.complete) h += '<div class="rank-metrics"><div class="metric"><div class="mk">Ease, ' + s.easeScore + ' out of 100</div>' + pips(s) + '</div><div class="metric"><div class="mk">First value</div><div class="mv">' + s.ttv + ' weeks</div></div><div class="metric"><div class="mk">Pilot effort</div><div class="mv">' + s.effort + ' people-weeks</div></div><div class="metric"><div class="mk">Kind of idea</div><div class="mv">' + esc(s.quadrant) + '</div></div></div>';
      h += workings(s);
    }
    return h + '</div></li>';
  }
  function workings(s) {
    var idea = M.findIdea(state.project, s.id), d = s.drivers, st = state.project.settings;
    var triIn = function (key, label, conv) {
      var t = idea[key], cells = '';
      for (var i = 0; i < 3; i++) {
        var v = t ? t[i] : null;
        cells += '<input type="number" step="any" min="0" aria-label="' + esc(label) + ' ' + ['low', 'likely', 'high'][i] + '" value="' + (v === null || v === undefined ? '' : conv(v)) + '" placeholder="' + ['low', 'likely', 'high'][i] + '" data-tri="' + key + '" data-i="' + i + '" data-id="' + s.id + '">';
      }
      return '<div class="field"><label>' + label + '</label><div class="tri">' + cells + '</div></div>';
    };
    var easeSel = function (key, setKey, label) {
      var cur = idea.set[setKey], from = s.easeFrom[key], opts = '<option value="">' + from + ' (from the answers)</option>';
      for (var i = 1; i <= 5; i++) opts += '<option value="' + i + '"' + (cur === i ? ' selected' : '') + '>' + i + '</option>';
      return '<div class="field"><label for="ez-' + s.id + '-' + key + '">' + label + '</label><select id="ez-' + s.id + '-' + key + '" data-set="' + setKey + '" data-id="' + s.id + '">' + opts + '</select></div>';
    };
    var setNum = function (setKey, label, val, unit, pence) {
      var cur = idea.set[setKey];
      return '<div class="field"><label for="sv-' + s.id + '-' + setKey + '">' + label + ' <span class="hint">' + unit + '</span></label><input type="number" min="0" step="any" id="sv-' + s.id + '-' + setKey + '" value="' +
        (cur === undefined ? '' : pence ? M.decimal(cur, 2) : cur) + '" placeholder="' + (pence ? M.decimal(val, 2) : val) + '" data-setnum="' + setKey + '" data-pence="' + (pence ? 1 : 0) + '" data-id="' + s.id + '"></div>';
    };
    var h = '<div class="workings"><p class="small">Leave a low or high box empty and it is set ' + st.spread + '% either side of the likely figure. Changes re-score everything at once.</p>';
    h += '<div class="form-grid">' + triIn('volume', 'Times a month', function (v) { return v; }) + triIn('minutes', 'Minutes each', function (v) { return M.tenths(v); }) +
      triIn('share', 'Time AI could save (%)', function (v) { return v; }) + triIn('errRate', 'Mistakes per 100', function (v) { return M.tenths(v); }) +
      triIn('errCost', 'Cost of a mistake (\u00a3)', function (v) { return M.decimal(v, 2); }) + triIn('revenue', 'Extra sales a month (\u00a3)', function (v) { return M.decimal(v, 2); }) + '</div>';
    h += '<div class="form-grid" style="margin-top:10px">' + easeSel('data', 'feasData', 'Data readiness (1-5)') + easeSel('integration', 'feasIntegration', 'Connecting systems (1-5)') +
      easeSel('skills', 'feasSkills', 'AI skills needed (1-5)') + easeSel('change', 'feasChange', 'Change for staff (1-5)') +
      setNum('effort', 'Pilot effort', s.effortFrom, 'people-weeks', false) + setNum('spend', 'Pilot spend', s.spend, '\u00a3', true) +
      setNum('runCost', 'Running cost at scale', s.runCost, '\u00a3 a month', true) + setNum('users', 'Users at full scale', s.users, 'people', false) +
      setNum('hourly', 'Hourly cost for this idea', d.hourly, '\u00a3 an hour', true) + '</div>';
    var lines = [];
    var mid = function (t) { return t ? t[1] : 0; };
    if (d.volume && d.minutes) lines.push('Time:    ' + M.fmtInt(mid(d.volume)) + ' tasks \u00d7 ' + M.tenths(mid(d.minutes)) + ' min \u00d7 ' + d.share[1] + '% saved = ' + M.fmtInt(s.hoursYear[1]) + ' hours a year at ' + penny(d.hourly) + ' an hour = ' + gbp(s.monthly.time[1] * 12) + ' a year');
    if (d.volume && d.errRate && d.errCost) lines.push('Mistakes: ' + M.fmtInt(mid(d.volume)) + ' tasks \u00d7 ' + M.tenths(mid(d.errRate)) + ' per 100 \u00d7 ' + d.prevent[1] + '% prevented = ' + M.fmtInt(s.mistakesYear[1]) + ' a year at ' + gbp(mid(d.errCost)) + ' = ' + gbp(s.monthly.errors[1] * 12) + ' a year');
    if (d.revenue) lines.push('Sales:   ' + gbp(mid(d.revenue)) + ' a month at a ' + st.margin + '% margin = ' + gbp(s.monthly.revenue[1] * 12) + ' a year');
    lines.push('Value:   low ' + gbp(s.annual[0]) + ', likely ' + gbp(s.annual[1]) + ', high ' + gbp(s.annual[2]) + '; expected (low + 4 \u00d7 likely + high) \u00f7 6 = ' + gbp(s.expected) + ' \u2192 value score ' + s.valueScore);
    lines.push('Ease:    data ' + s.ease.data + ', systems ' + s.ease.integration + ', skills ' + s.ease.skills + ', change ' + s.ease.change + ' \u2192 ease score ' + s.easeScore);
    lines.push('Speed:   ' + s.setupWeeks + ' weeks to set up + ' + st.pilotWeeks + ' week pilot' + (s.governance ? ' + ' + st.governanceWeeks + ' weeks governance review' : '') + ' = ' + s.ttv + ' weeks \u2192 speed score ' + s.speedScore);
    s.notes.forEach(function (n) { lines.push('Note:    ' + n); });
    h += '<div class="calc" style="margin-top:12px">' + esc(lines.join('\n')) + '</div>';
    h += '<div class="row" style="margin-top:10px"><button type="button" class="btn btn-plain btn-small" data-act="reset-set" data-id="' + s.id + '">Put ease and cost back to the answers</button>' +
      (idea.status === 'parked' || idea.status === 'idea' ? '<button type="button" class="btn btn-plain btn-small" data-act="park" data-id="' + s.id + '">' + (idea.status === 'parked' ? 'Unpark this idea' : 'Park this idea') + '</button>' : '') + '</div>';
    return h + '</div>';
  }
  function niceMax(v) {
    if (v <= 0) return 100000;
    var steps = [1, 2, 2.5, 5, 10], mag = Math.pow(10, Math.floor(Math.log(v) / Math.LN10));
    for (var i = 0; i < steps.length; i++) if (steps[i] * mag >= v) return steps[i] * mag;
    return 10 * mag;
  }
  function matrixSvg(width) {
    var a = state.analysis, st = state.project.settings, pts = a.scored.filter(function (s) { return s.complete; });
    var W = Math.max(300, width), H = W < 520 ? 320 : 380, L = W < 520 ? 52 : 70, R = 14, T = 14, B = 46;
    var maxE = 6, maxV = 0;
    pts.forEach(function (s) { if (s.effort > maxE) maxE = s.effort; if (s.expected > maxV) maxV = s.expected; });
    maxE = Math.ceil((maxE + 1) / 2) * 2;
    var topV = niceMax(Math.max(maxV, st.valueLine) * 1.08);
    var x = function (e) { return L + (W - L - R) * e / maxE; }, y = function (v) { return T + (H - T - B) * (1 - v / topV); };
    var chosen = {};
    a.portfolio.chosen.forEach(function (c) { chosen[c.id] = 1; });
    var s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" xmlns="http://www.w3.org/2000/svg">';
    var xl = x(Math.min(st.effortLine, maxE)), yl = y(Math.min(st.valueLine, topV));
    s += '<rect x="' + L + '" y="' + T + '" width="' + (xl - L) + '" height="' + (yl - T) + '" fill="#dff0e2"/><rect x="' + xl + '" y="' + T + '" width="' + (W - R - xl) + '" height="' + (yl - T) + '" fill="#dcebf4"/>';
    s += '<rect x="' + L + '" y="' + yl + '" width="' + (xl - L) + '" height="' + (H - B - yl) + '" fill="#f7fbf8"/><rect x="' + xl + '" y="' + yl + '" width="' + (W - R - xl) + '" height="' + (H - B - yl) + '" fill="#f3e3ec"/>';
    var fs = 12, narrow = W < 560;
    for (var t = 0; t <= 4; t++) {
      var v = topV * t / 4, yy = y(v);
      s += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + yy + '" y2="' + yy + '" stroke="#b5cbc3" stroke-width="1" stroke-dasharray="2 4"/>';
      s += '<text x="' + (L - 6) + '" y="' + (yy + 4) + '" font-size="12" text-anchor="end" fill="#3f5a53">' + gbp(v) + '</text>';
    }
    for (var e = 0; e <= maxE; e += 2) s += '<text x="' + x(e) + '" y="' + (H - B + 16) + '" font-size="12" text-anchor="middle" fill="#3f5a53">' + e + '</text>';
    s += '<text x="' + ((L + W - R) / 2) + '" y="' + (H - 8) + '" font-size="12" text-anchor="middle" fill="#10302a">Pilot effort (people-weeks)</text>';
    s += '<line x1="' + xl + '" x2="' + xl + '" y1="' + T + '" y2="' + (H - B) + '" stroke="#5d7d74" stroke-width="1.5" stroke-dasharray="5 4"/>';
    s += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + yl + '" y2="' + yl + '" stroke="#5d7d74" stroke-width="1.5" stroke-dasharray="5 4"/>';
    s += '<line x1="' + L + '" x2="' + L + '" y1="' + T + '" y2="' + (H - B) + '" stroke="#3f5a53"/><line x1="' + L + '" x2="' + (W - R) + '" y1="' + (H - B) + '" y2="' + (H - B) + '" stroke="#3f5a53"/>';
    var cw = fs * 0.56, qw = function (t) { return t.length * cw + 4; };
    var qa = narrow ? 'Quick wins' : 'Quick wins: sow now', qb = narrow ? 'Big bets' : 'Big bets: plan the bed';
    var seen = {}, dots = [], boxes = [{ x: L + 4, y: T + 4, w: qw(qa), h: fs + 4 }, { x: W - R - 4 - qw(qb), y: T + 4, w: qw(qb), h: fs + 4 },
      { x: L + 4, y: H - B - 8 - fs, w: qw('Fill-ins'), h: fs + 4 }, { x: W - R - 4 - qw('Hard going'), y: H - B - 8 - fs, w: qw('Hard going'), h: fs + 4 }];
    pts.forEach(function (p) {
      var key = p.effort + ':' + Math.round(p.expected / (topV / 30));
      var k = seen[key] || 0;
      seen[key] = k + 1;
      dots.push({ p: p, cx: x(p.effort) + (k % 3) * 9 - (k > 0 ? 9 : 0), cy: y(p.expected) - Math.floor(k / 3) * 9 });
    });
    // Labels go on in order of importance (proposed and piloted first, then by rank) and are skipped where they would collide.
    var order = dots.slice().sort(function (a, b) { return (chosen[b.p.id] ? 2 : b.p.status !== 'idea' ? 1 : 0) - (chosen[a.p.id] ? 2 : a.p.status !== 'idea' ? 1 : 0) || a.p.rank - b.p.rank; }).slice(0, 150);
    var labelled = {};
    order.forEach(function (d) {
      // Try right, left, above and below the dot; a proposed pilot takes the least crowded place if none is clear.
      var lw = d.p.id.length * 7 + 2, tries = [[d.cx + 9, d.cy - 7], [d.cx - 9 - lw, d.cy - 7], [d.cx - lw / 2, d.cy - 22], [d.cx - lw / 2, d.cy + 9]], best = null, bestHits = 1e9;
      for (var q = 0; q < tries.length; q++) {
        var bx = { x: tries[q][0], y: tries[q][1], w: lw, h: 13 };
        if (bx.x < L + 1 || bx.x + bx.w > W - R || bx.y < T || bx.y + bx.h > H - B) continue;
        var hits = boxes.filter(function (o) { return bx.x < o.x + o.w && o.x < bx.x + bx.w && bx.y < o.y + o.h && o.y < bx.y + bx.h; }).length +
          dots.filter(function (o) { return o !== d && o.cx + 6 > bx.x && o.cx - 6 < bx.x + bx.w && o.cy + 6 > bx.y && o.cy - 6 < bx.y + bx.h; }).length;
        if (!hits) { best = bx; break; }
        if (chosen[d.p.id] && hits < bestHits) { bestHits = hits; best = bx; }
      }
      if (best && (chosen[d.p.id] || !bestHits || bestHits === 1e9)) { boxes.push(best); labelled[d.p.id] = best; }
    });
    dots.forEach(function (d) {
      var p = d.p, col = chosen[p.id] ? '#ffd23c' : p.status !== 'idea' ? '#2f6597' : '#8fb3a4', lb = labelled[p.id];
      s += '<g><title>' + esc(p.id + ' ' + p.title + ': ' + gbp(p.expected) + ' a year, ' + p.effort + ' people-weeks, score ' + p.priority) + '</title><circle cx="' + d.cx + '" cy="' + d.cy + '" r="' + (chosen[p.id] ? 8.5 : 6.5) + '" fill="' + col + '" stroke="' + (chosen[p.id] ? '#10302a' : '#ffffff') + '" stroke-width="2"/>';
      if (lb) s += '<text x="' + (lb.x + 1) + '" y="' + (lb.y + 10.5) + '" font-size="12" fill="#10302a" paint-order="stroke" stroke="#ffffff" stroke-width="3">' + esc(p.id) + '</text>';
      s += '</g>';
    });
    // The names of the four corners go on last, so no dot covers them.
    s += '<text paint-order="stroke" stroke="#ffffff" stroke-width="3" x="' + (L + 6) + '" y="' + (T + 16) + '" font-size="' + fs + '" fill="#2f6b3c">' + (narrow ? 'Quick wins' : 'Quick wins: sow now') + '</text>';
    s += '<text paint-order="stroke" stroke="#ffffff" stroke-width="3" x="' + (W - R - 6) + '" y="' + (T + 16) + '" font-size="' + fs + '" fill="#1f5684" text-anchor="end">' + (narrow ? 'Big bets' : 'Big bets: plan the bed') + '</text>';
    s += '<text paint-order="stroke" stroke="#ffffff" stroke-width="3" x="' + (L + 6) + '" y="' + (H - B - 8) + '" font-size="' + fs + '" fill="#48615a">Fill-ins</text>';
    s += '<text paint-order="stroke" stroke="#ffffff" stroke-width="3" x="' + (W - R - 6) + '" y="' + (H - B - 8) + '" font-size="' + fs + '" fill="#8d1d50" text-anchor="end">Hard going</text>';
    s += '</svg>';
    return s;
  }

  // ---- 3. Under glass: portfolio and charters

  function renderPilots() {
    var a = state.analysis, p = state.project, r = p.round, pf = a.portfolio, h = '';
    h += head('Stage 3', 'Pilots under glass', 'Choose the pilots that fit the round, then agree each one\'s charter before it starts. Once agreed, the criteria are fixed.');
    h += '<div class="grid grid-2-3"><div class="packet sage"><h3>The round</h3><div class="form-grid">' +
      '<div class="field wide"><label for="r-name">Round name</label><input type="text" id="r-name" value="' + esc(r.name) + '" data-round="name"></div>' +
      '<div class="field"><label for="r-start">Pilots start</label><input type="date" id="r-start" value="' + esc(r.start) + '" data-round="start"></div>' +
      '<div class="field"><label for="r-cap">People-weeks available</label><input type="number" id="r-cap" min="0" value="' + r.capacity + '" data-round="capacity"></div>' +
      '<div class="field"><label for="r-bud">Budget <span class="hint">\u00a3</span></label><input type="number" id="r-bud" min="0" value="' + M.idiv(r.budget, 100) + '" data-round="budget"></div>' +
      '<div class="field"><label for="r-max">Pilots at most</label><input type="number" id="r-max" min="0" value="' + r.maxPilots + '" data-round="maxPilots"></div>' +
      '<div class="field"><label for="r-obj">Choose for the best</label><select id="r-obj" data-round="objective"><option value="score"' + (r.objective === 'score' ? ' selected' : '') + '>total score</option><option value="value"' + (r.objective === 'value' ? ' selected' : '') + '>total likely value</option></select></div>' +
      '<div class="field wide"><label class="check"><input type="checkbox" data-round="includeFlagged"' + (r.includeFlagged ? ' checked' : '') + '> Include ideas that need a governance review</label></div></div></div>';
    h += '<div class="packet"><h3>The plan' + (pf.chosen.length ? ', ' + (pf.proven ? 'proven best' : 'best found') : '') + '</h3>';
    var cap = r.capacity, bud = r.budget, nc = pf.committed.length;
    var gauge = function (label, used, agreed, total, text, sub) {
      return '<div class="gauge"><div class="gk">' + label + '</div><div class="gv">' + text + '</div><div class="meter">' + (agreed ? '<b style="width:' + (total ? Math.min(100, agreed / total * 100) : 0) + '%"></b>' : '') +
        '<i style="width:' + (total ? Math.min(100, used / total * 100) : 0) + '%"></i></div>' + (sub ? '<div class="gs">' + sub + '</div>' : '') + '</div>';
    };
    h += '<div class="totals">' + gauge('People-weeks', pf.weeks + pf.committedWeeks, pf.committedWeeks, cap, (pf.weeks + pf.committedWeeks) + ' of ' + cap, nc ? pf.committedWeeks + ' already agreed' : 'staff time') +
      gauge('Spend from the budget', pf.spend + pf.committedSpend, pf.committedSpend, bud, gbp(pf.spend + pf.committedSpend) + ' of ' + gbp(bud), nc ? gbp(pf.committedSpend) + ' already agreed' : 'not counting staff time') +
      gauge('Pilots', pf.chosen.length + nc, nc, r.maxPilots, (pf.chosen.length + nc) + ' of ' + r.maxPilots, nc ? nc + ' already agreed' : '') + '</div>';
    if (nc) h += '<p class="small">Already agreed for this round: ' + pf.committed.map(function (c) { return '<b>' + esc(c.id) + '</b> ' + esc(c.title) + ' (' + c.weeks + ' people-weeks, ' + gbp(c.spend) + ')'; }).join('; ') + '. The plan fills what is left.</p>';
    if (!p.ideas.length) h += '<p class="sub">No ideas in the tray yet, so there is nothing to choose from. <button type="button" class="btn btn-plain" data-act="go" data-view="ideas">Bring some in</button></p>';
    else if (!pf.chosen.length) h += '<p class="sub">' + (nc ? 'Nothing more fits this round beside the pilots already agreed.' : 'No pilot fits this round. Check the capacity and budget, or the reasons below.') + '</p>';
    else {
      h += '<p class="small">Out of ' + M.plural(pf.searched, 'eligible idea') + ', this is the combination with the highest ' + (r.objective === 'value' ? 'total likely value' : 'total score') + ' that fits (' + M.plural(pf.nodes, 'combination') + ' weighed by an exact search' + (pf.proven ? '' : ', stopped early') + ').</p>';
      h += '<div class="pots">';
      pf.chosen.forEach(function (c) {
        var s = a.byId[c.id];
        h += '<div class="pot-card"><svg viewBox="0 0 110 96" aria-hidden="true">' + seedling(55, 50, 14 + s.priority * 0.36, false) + pot(55, 58, 40) + '</svg><p class="pt">' + esc(c.title) + '</p><p class="pm">' + esc(c.id) + ', score ' + s.priority + '<br>' + c.weeks + ' people-weeks, ' + gbp(c.spend) + ' to spend</p>' +
          '<div class="row" style="justify-content:center"><button type="button" class="btn btn-plain btn-small" data-act="pin" data-id="' + c.id + '">' + (r.pinned.indexOf(c.id) >= 0 ? 'Unpin' : 'Pin') + '</button><button type="button" class="btn btn-plain btn-small" data-act="exclude" data-id="' + c.id + '">Leave out</button></div></div>';
      });
      h += '</div>';
    }
    pf.messages.forEach(function (msg) { h += '<div class="alert info">' + esc(msg) + '</div>'; });
    // Two proposed pilots that look like the same idea would count the same work twice.
    var inPlan = {};
    pf.chosen.forEach(function (c) { inPlan[c.id] = 1; });
    a.duplicates.filter(function (d) { return inPlan[d.a] && inPlan[d.b]; }).forEach(function (d) {
      h += '<div class="alert">' + esc(d.a) + ' and ' + esc(d.b) + ' look like the same idea, so the plan may count the same work twice. Merge them under Ideas before agreeing either. <button type="button" class="btn btn-plain btn-small" data-act="go" data-view="ideas">Go to the checks</button></div>';
    });
    var more = p.ideas.length ? M.whatMore(p, a.scored) : [];
    if (more.some(function (w) { return w.added.length || w.dropped.length; })) {
      h += '<h4>What a little more would buy</h4><ul class="plain more">';
      more.forEach(function (w) { h += '<li class="' + (w.change < 0 ? 'less' : w.added.length ? 'gain' : '') + '">' + esc(w.text) + '</li>'; });
      h += '</ul>';
    }
    h += '<details style="margin-top:10px"><summary>Why the others were left out (' + pf.left.length + ')</summary><ul class="plain left-list" style="margin-top:8px">';
    pf.left.slice(0, 300).forEach(function (l) {
      var pinned = r.pinned.indexOf(l.id) >= 0, excl = r.excluded.indexOf(l.id) >= 0;
      h += '<li><div><b>' + esc(l.id) + '</b> ' + esc(l.title) + '<div class="why">' + esc(l.why) + '</div></div><div class="row">' +
        (excl ? '<button type="button" class="btn btn-plain btn-small" data-act="exclude" data-id="' + l.id + '">Put back</button>' : l.eligible || pinned ? '<button type="button" class="btn btn-plain btn-small" data-act="pin" data-id="' + l.id + '">' + (pinned ? 'Unpin' : 'Pin it in') + '</button>' : '') + '</div></li>';
    });
    if (pf.left.length > 300) h += '<li class="note">... and ' + M.fmtInt(pf.left.length - 300) + ' more; the portfolio CSV lists every idea and why.</li>';
    h += '</ul></details><div class="row" style="margin-top:12px"><button type="button" class="btn btn-tool" data-act="dl-portfolio">Portfolio (.csv)</button></div></div></div>';

    // Charters
    var agreed = p.pilots.slice(), drafts = a.drafts;
    h += '<div class="packet open-head no-print"><h3>Charters to agree before anything starts</h3><p>Drafts can be changed until they are agreed. After that the baseline, criteria and rule are fixed, so a pilot is judged against what was promised.</p><div class="row">' +
      '<button type="button" class="btn btn-tool" data-act="print">Print charters</button><button type="button" class="btn btn-tool" data-act="copy-md">Copy as Markdown</button>' +
      '<button type="button" class="btn btn-tool" data-act="dl-md">Charters (.md)</button><button type="button" class="btn btn-tool" data-act="dl-ics">Review dates (.ics)</button></div></div>';
    h += '<div class="charters">';
    drafts.forEach(function (c, i) { h += charterHtml(c, true, i === 0); });
    agreed.slice().sort(function (x, y) { return (x.status === 'agreed' ? 0 : 1) - (y.status === 'agreed' ? 0 : 1); }).forEach(function (c) { h += charterHtml(c, false, false); });
    if (!drafts.length && !agreed.length) h += '<div class="packet"><p class="sub">No charters yet: choose some pilots above.</p></div>';
    h += '</div>';
    return h;
  }
  function charterHtml(c, draft, first) {
    var d = M.charterDates(c), idea = M.findIdea(state.project, c.ideaId), v = state.analysis.verdicts[c.ideaId];
    var open = state.charterOpen[c.ideaId] === undefined ? first : state.charterOpen[c.ideaId];
    var h = '<article class="charter' + (open ? '' : ' folded') + '" id="charter-' + c.ideaId + '">';
    h += '<div class="ch-top"><div><div class="ch-k">Pilot charter ' + esc(c.ideaId) + ', ' + esc(c.dept || 'no team') + '</div><h3>' + esc(c.title) + '</h3></div>';
    if (draft) h += '<span class="stamp mini waiting">Draft<small>not yet agreed</small></span>';
    else if (c.status === 'agreed') h += '<span class="stamp mini extend">Agreed<small>' + esc(M.dateShort(M.fromIso(c.agreedOn))) + '</small></span>';
    else h += '<span class="stamp mini ' + (c.status === 'scaled' ? 'scale' : 'stop') + '">' + (c.status === 'scaled' ? 'Scaled' : 'Stopped') + '<small>agreed ' + esc(M.dateShort(M.fromIso(c.agreedOn))) + '</small></span>';
    h += '</div>';
    h += '<div class="facts"><div><b>Owner</b>' + esc(c.owner) + '</div><div><b>Baseline</b>' + (d ? esc(M.dateShort(d.baselineStart)) + ' to ' + esc(M.dateShort(d.baselineEnd)) : 'start to be set') + '</div>' +
      '<div><b>Pilot runs</b>' + (d ? esc(M.dateShort(d.start)) + ' to ' + esc(M.dateShort(d.end)) : c.weeks + ' weeks') + '</div><div><b>Review</b>' + (d && d.review !== null ? esc(M.dateText(d.review)) : 'to be set') + '</div></div>';
    h += '<div class="ch-fold no-print"><p>Likely worth <b>' + gbp(c.annual[1]) + '</b> a year for a pilot costing <b>' + gbp(c.pilotCost) + '</b>.</p>' +
      (!draft && c.status === 'agreed' ? '<span class="lock">Criteria fixed since ' + esc(M.dateShort(M.fromIso(c.agreedOn))) + '</span>' : '') +
      '<button type="button" class="btn btn-line btn-small" data-act="fold-charter" data-id="' + c.ideaId + '" aria-expanded="' + (open ? 'true' : 'false') + '">' + (open ? 'Fold the charter' : 'Read the charter') + '</button></div><div class="ch-body">';
    if (draft) {
      h += '<div class="edit no-print"><div class="form-grid">' +
        '<div class="field"><label for="co-' + c.ideaId + '">Owner</label><input type="text" id="co-' + c.ideaId + '" value="' + esc(idea.owner) + '" placeholder="' + esc(c.owner) + '" data-idea-text="owner" data-id="' + c.ideaId + '"></div>' +
        '<div class="field"><label for="cs-' + c.ideaId + '">Start</label><input type="date" id="cs-' + c.ideaId + '" value="' + esc(idea.set.start || '') + '" data-setdate="start" data-id="' + c.ideaId + '"></div>' +
        charterNum(c, idea, 'weeks', 'Weeks') + charterNum(c, idea, 'pilotUsers', c.measure === 'sales' ? 'Pilot sites' : 'Pilot users') +
        (c.measure === 'sales' ? '<div class="field"><label for="cm-' + c.ideaId + '">Minimum extra sales a site a day <span class="hint">\u00a3</span></label><input type="number" min="0" step="0.01" id="cm-' + c.ideaId + '" value="' +
          (idea.set.salesMinimum === undefined ? '' : M.decimal(idea.set.salesMinimum, 2)) + '" placeholder="' + M.decimal(c.salesMinimum, 2) + '" data-setnum="salesMinimum" data-pence="1" data-id="' + c.ideaId + '"></div>' :
          charterNum(c, idea, 'target', 'Target %') + charterNum(c, idea, 'minimum', 'Minimum worthwhile %')) + charterNum(c, idea, 'adoptionMin', 'Adoption needed %') +
        '<div class="field"><label for="ms-' + c.ideaId + '">Judge it on</label><select id="ms-' + c.ideaId + '" data-measure="' + c.ideaId + '"><option value="time"' + (c.measure === 'time' ? ' selected' : '') + '>time saved per task</option><option value="sales"' + (c.measure === 'sales' ? ' selected' : '') + '>extra sales a day</option></select></div>' +
        '</div></div>';
    }
    if (c.measure === 'sales') h += salesCharterMiddle(c);
    else h += '<h4>Baseline to measure before starting</h4><ul><li><b>What:</b> minutes per task from start to finish, mistakes per 100 tasks, and weekly active users once the tool starts.</li>' +
      '<li><b>How:</b> time each task with the time-log template for the ' + c.baselineWeeks + ' weeks before the start, across people, sites and days; keep logging the same way during the pilot.</li>' +
      '<li><b>How many:</b> at least <b>' + c.samples + '</b> timed tasks before and ' + c.samples + ' during, enough to show the saving clears ' + c.minimum + '% if it is near the ' + c.target + '% target.</li>' +
      '<li><b>Estimate to check:</b> about ' + esc(M.minutesText(c.minutes)) + ' a task, ' + M.fmtInt(c.volume) + ' tasks a month, ' + M.tenths(c.errRate) + ' mistakes per 100.</li></ul>';
    if (c.measure !== 'sales') h += '<h4>Success criteria and the rule, agreed up front</h4><div class="rule"><div class="r-scale"><b>Scale</b>The whole ' + c.level + '% interval for the time saving at or above <b class="in">' + c.minimum + '%</b>, adoption at least ' + c.adoptionMin + '% of ' + c.pilotUsers + ' users, mistakes up by no more than ' + M.tenths(c.errorGuard) + ' per 100.</div>' +
      '<div class="r-extend"><b>Extend</b>Anything in between: ' + c.extendWeeks + ' more weeks, once. Then scale only if the central estimate clears ' + c.minimum + '% with the interval above zero.</div>' +
      '<div class="r-stop"><b>Stop</b>The whole interval below ' + c.minimum + '%, or mistakes clearly up by more than the guardrail.</div></div>';
    if (c.measure !== 'sales') h += '<p class="small" style="margin-top:8px">Target ' + c.target + '% less time a task; minimum worthwhile ' + c.minimum + '%, below which scaling up does not pay back its own cost within ' + state.project.settings.paybackLimit + ' months.</p>';
    h += '<h4>Cost, value and payback</h4><div class="money"><div>Pilot cost<b>' + gbp(c.pilotCost) + '</b>' + gbp(c.pilotCost - c.spend) + ' staff time + ' + gbp(c.spend) + ' to spend</div><div>Cost to scale<b>' + gbp(c.scaleCost) + '</b></div><div>Running at scale<b>' + gbp(c.runCost) + '</b>a month</div>' +
      '<div>Likely value<b>' + gbp(c.annual[1]) + '</b>a year (' + gbp(c.annual[0]) + ' to ' + gbp(c.annual[2]) + ')</div><div>Payback<b>' + (c.payback === null ? 'never' : M.tenths(c.payback) + ' mo') + '</b>pilot and scale-up</div></div>';
    h += '<h4>Governance</h4><p class="small">' + (c.flags.length ? '<span class="warn">Needs a governance review before the start: ' + esc(M.listText(c.flags)) + '.</span> A prompt to check, not legal advice.' : 'No governance flags were raised in the answers.') + '</p>';
    if (c.warnings.length) h += '<div class="alert">' + c.warnings.map(esc).join('<br>') + '</div>';
    if (draft) {
      var checks = M.charterChecks(c, state.today, state.project.settings.longestWeeks);
      h += '<div class="preflight no-print"><b>Checks before agreeing</b>' + (checks.length ? '<ul class="plain">' + checks.map(function (k) { return '<li class="' + k.level + '">' + esc(k.text) + '</li>'; }).join('') + '</ul>' :
        '<p class="small" style="margin:4px 0 0">Nothing to fix: enough tasks to time, an owner, a start date ahead and no governance flags.</p>') + '</div>';
    }
    h += '</div><div class="ch-foot"><span>Estimates, not promises.</span><span class="no-print row">';
    if (draft) h += '<button type="button" class="btn btn-go btn-small" data-act="agree" data-id="' + c.ideaId + '">Agree this charter</button>';
    else if (c.status === 'agreed') h += '<button type="button" class="btn btn-line btn-small" data-act="go-evidence" data-id="' + c.ideaId + '">Judge the evidence' + (v ? ' (rule says ' + esc(verdictWord(v.verdict).toLowerCase()) + ')' : '') + '</button><button type="button" class="btn btn-plain btn-small" data-act="withdraw" data-id="' + c.ideaId + '">Withdraw</button>';
    h += '<button type="button" class="btn btn-plain btn-small" data-act="copy-one" data-id="' + c.ideaId + '">Copy Markdown</button></span></div>';
    return h + '</article>';
  }
  function salesCharterMiddle(c) {
    var h = '<h4>Baseline to measure before starting</h4><ul><li><b>What:</b> sales of the lines it affects (or add-on sales) for each pilot site each trading day, and weekly active users once the tool starts.</li>' +
      '<li><b>How:</b> log each day\'s sales with the sales-log template for the ' + c.baselineWeeks + ' weeks before the start and during the pilot. Log a few sites outside the pilot too, so a busy season is not mistaken for the tool.</li>' +
      '<li><b>How many:</b> at least <b>' + c.samples + '</b> site-days before and ' + c.samples + ' during (14 trading days in each of ' + c.pilotUsers + ' pilot sites).</li>' +
      '<li><b>Estimate to check:</b> about ' + esc(penny(c.salesTarget)) + ' of extra sales a site a day, ' + gbp(c.salesTarget * c.users * 30) + ' a month across ' + c.users + ' sites.</li></ul>';
    h += '<h4>Success criteria and the rule, agreed up front</h4><div class="rule"><div class="r-scale"><b>Scale</b>The whole ' + c.level + '% interval for extra sales at or above <b class="in">' + esc(penny(c.salesMinimum)) + '</b> a site a day, and adoption at least ' + c.adoptionMin + '% of ' + c.pilotUsers + ' users.</div>' +
      '<div class="r-extend"><b>Extend</b>Anything in between: ' + c.extendWeeks + ' more weeks, once. Then scale only if the central estimate clears ' + esc(penny(c.salesMinimum)) + ' with the interval above zero.</div>' +
      '<div class="r-stop"><b>Stop</b>The whole interval below ' + esc(penny(c.salesMinimum)) + ' a site a day.</div></div>';
    h += '<p class="small" style="margin-top:8px">Target ' + esc(penny(c.salesTarget)) + ' more sales a site a day; minimum worthwhile ' + esc(penny(c.salesMinimum)) + ', below which, at a ' + c.margin + '% margin, scaling up does not pay back its own cost within ' + state.project.settings.paybackLimit + ' months. With comparison sites in the log, the gain is the change in the pilot sites less the change in the others.</p>';
    return h;
  }
  function charterNum(c, idea, key, label) {
    var cur = idea.set[key];
    return '<div class="field"><label for="cn-' + c.ideaId + '-' + key + '">' + label + '</label><input type="number" min="0" id="cn-' + c.ideaId + '-' + key + '" value="' + (cur === undefined ? '' : cur) + '" placeholder="' + c[key] + '" data-setnum="' + key + '" data-pence="0" data-id="' + c.ideaId + '"></div>';
  }

  // ---- 4. Planting out: evidence and decision

  function renderEvidence() {
    var p = state.project, a = state.analysis, h = '';
    h += head('Stage 4', 'Ready to plant out?', 'Bring in the pilot\'s logs. The verdict is worked out against the rule agreed in the charter, and the decision you log keeps its reasons.');
    if (!p.pilots.length) return h + '<div class="packet"><p class="sub">No pilot has been agreed yet. Agree a charter under glass first, then its evidence comes here.</p><button type="button" class="btn btn-line" data-act="go" data-view="pilots">Go to the charters</button></div>' + dueCard() + logCard();
    h += '<div class="pilot-pills" role="group" aria-label="Choose a pilot">';
    p.pilots.forEach(function (pl) {
      var v = a.verdicts[pl.ideaId];
      h += '<button type="button" class="pill" aria-pressed="' + (pl.ideaId === state.pilot ? 'true' : 'false') + '" data-act="pick-pilot" data-id="' + pl.ideaId + '"><span class="dotv ' + (pl.status === 'scaled' ? 'scale' : pl.status === 'stopped' ? 'stop' : v.verdict) + '"></span>' + esc(pl.ideaId + ' ' + shortTitle(pl.title, 30)) + '</button>';
    });
    h += '</div>';
    var pl = M.findPilot(p, state.pilot), v = a.verdicts[state.pilot];
    h += '<div class="ev-grid' + (v.verdict === 'waiting' ? ' waiting' : '') + '"><div class="ev-rule">';
    h += '<div class="packet sage"><h3>The rule agreed beforehand</h3><p><b>' + esc(pl.title) + '</b>, owned by ' + esc(pl.owner) + '. Started ' + esc(M.dateShort(M.fromIso(pl.start))) + ', review ' + esc(M.dateText(M.fromIso(pl.review))) + (pl.extensions ? ' (extended once)' : '') + '.</p>' +
      (pl.measure === 'sales' ? '<p class="small">Scale if the ' + pl.level + '% interval for extra sales is all at or above <b>' + esc(penny(pl.salesMinimum)) + '</b> a site a day and adoption reaches ' + pl.adoptionMin + '% of ' + pl.pilotUsers + ' users. Stop if it is all below. Otherwise extend once.</p>' :
      '<p class="small">Scale if the ' + pl.level + '% interval for the time saving is all at or above <b>' + pl.minimum + '%</b>, adoption reaches ' + pl.adoptionMin + '% of ' + pl.pilotUsers + ' users and mistakes rise by no more than ' + M.tenths(pl.errorGuard) + ' per 100. Stop if it is all below. Otherwise extend once.</p>') +
      '<p class="small muted">Agreed on ' + esc(M.dateShort(M.fromIso(pl.agreedOn))) + '; these figures cannot be changed now.</p></div>';
    h += '</div><div class="ev-trays">';
    if (pl.measure === 'sales') {
      h += evidenceTray(pl, 'saleslog', 'Sales log', 'Daily sales for each pilot site before and during the pilot: a date, a site and the sales in pounds, with a group column if comparison sites are included.', 'sales-log-template.csv');
      h += evidenceTray(pl, 'usage', 'Usage export', 'From the tool\'s admin page: a date and a user on each row, with a count if it has one.', 'usage-template.csv');
    } else {
      h += evidenceTray(pl, 'timelog', 'Time log', 'Timings before and during the pilot: a date or a phase column, and minutes, a duration or start and finish times.', 'time-log-template.csv');
      h += evidenceTray(pl, 'usage', 'Usage export', 'From the tool\'s admin page: a date and a user on each row, with a count if it has one.', 'usage-template.csv');
      h += evidenceTray(pl, 'errorlog', 'Mistakes log (optional)', 'Only if mistakes are not in the time log: tasks checked and mistakes found, by week and phase.', '');
    }
    h += dueCard();
    h += '</div><div class="ev-verdict">';
    h += verdictCard(pl, v);
    h += '</div></div>';
    h += logCard();
    return h;
  }
  function evidenceTray(pl, kind, title, text, template) {
    var ev = pl.evidence[kind], v = state.analysis.verdicts[pl.ideaId], rep = '';
    if (ev) {
      var r = kind === 'timelog' ? v.log : kind === 'usage' ? v.usage : kind === 'saleslog' ? v.sales : v.errLog, msgs = r ? r.messages : [];
      rep = '<p class="file-name">' + esc(ev.name) + '</p>';
      if (r && r.error) rep += '<div class="alert">' + esc(r.error) + '</div>';
      if (r && kind === 'timelog' && !r.error) rep += '<p>' + M.plural(r.rows, 'row') + ': ' + r.before.length + ' timings before and ' + r.after.length + ' during were used; ' + M.plural(msgs.length, 'note') + '.</p>';
      if (r && kind === 'usage' && !r.error) rep += '<p>' + r.users + ' users in the export, ' + r.active + ' active in the two weeks to ' + esc(M.dateShort(M.fromIso(r.windowEnd))) + '.</p>';
      if (r && kind === 'saleslog' && !r.error) rep += '<p>' + r.rows + ' rows: ' + r.pilotBefore.length + ' pilot site-days before and ' + r.pilotAfter.length + ' during' +
        (r.hasControl ? ', with ' + (r.controlBefore.length + r.controlAfter.length) + ' comparison site-days' : ', no comparison sites') + '.</p>';
      if (msgs.length) rep += '<details style="text-align:left"><summary>What could not be used (' + msgs.length + ')</summary><ul class="msgs">' + msgList(msgs, function (x) { return /left out/.test(x) ? 'error' : ''; }) + '</ul></details>';
    }
    return '<div class="tray small" data-drop="' + kind + '"><p class="tray-t">' + esc(title) + '</p><p>' + esc(text) + '</p>' + rep +
      '<div class="row"><button type="button" class="btn btn-line btn-small" data-act="choose-evidence" data-kind="' + kind + '">' + (ev ? 'Replace' : 'Choose a file') + '</button>' +
      (ev ? '<button type="button" class="btn btn-danger btn-small" data-act="remove-evidence" data-kind="' + kind + '">Remove</button>' : '') +
      (template ? '<button type="button" class="btn btn-plain btn-small" data-act="dl-template-file" data-name="' + template + '">Template</button>' : '') + '</div></div>';
  }
  function intervalChart(pl, s) {
    var lo = Math.min(0, s.lo / 100, pl.minimum) - 5, hi = Math.max(s.hi / 100, pl.target, pl.minimum) + 8;
    lo = Math.floor(lo / 10) * 10; hi = Math.ceil(hi / 10) * 10;
    var x = function (v) { return (v - lo) / (hi - lo) * 100; };
    var h = '<div class="interval" role="img" aria-label="Time saving ' + pct(s.point) + ', interval ' + pct(s.lo) + ' to ' + pct(s.hi) + ', minimum worthwhile ' + pl.minimum + '%, target ' + pl.target + '%">';
    h += '<div class="scale-line"></div>';
    for (var t = lo; t <= hi; t += (hi - lo > 80 ? 20 : 10)) h += '<span class="tick' + ((t - lo) % ((hi - lo > 80 ? 20 : 10) * 2) ? ' odd' : '') + '" style="left:' + x(t) + '%">' + t + '%</span>';
    h += '<div class="mark min" style="left:' + x(pl.minimum) + '%"><span>minimum ' + pl.minimum + '%</span></div>';
    h += '<div class="mark target" style="left:' + x(pl.target) + '%"><span>target ' + pl.target + '%</span></div>';
    h += '<div class="ci" style="left:' + x(s.lo / 100) + '%;width:' + Math.max(0.6, x(s.hi / 100) - x(s.lo / 100)) + '%"></div><div class="pt" style="left:' + x(s.point / 100) + '%"></div></div>';
    return h;
  }
  function verdictCard(pl, v) {
    var h = '<div class="packet">';
    h += '<div class="verdict"><span class="stamp ' + v.verdict + '">' + esc(verdictWord(v.verdict)) + '<small>' + esc(VERDICT_GARDEN[v.verdict]) + '</small></span><div>';
    var final = pl.status === 'agreed' ? null : state.project.decisions.filter(function (d) { return d.ideaId === pl.ideaId; }).pop();
    if (final && v.verdict !== 'waiting' && final.verdict !== v.verdict) h += '<p class="overruled">The rule says ' + esc(verdictWord(v.verdict).toLowerCase()) + '; the decision logged was ' + esc(verdictWord(final.verdict).toLowerCase()) + '.</p>';
    v.reasons.forEach(function (r) { h += '<p>' + esc(r) + '</p>'; });
    h += '</div></div>';
    if (v.cautions.length) h += '<div class="alert info">' + v.cautions.map(esc).join('<br>') + '</div>';
    if (v.saving && pl.measure === 'sales') h += salesEvidence(pl, v);
    else if (v.saving) {
      var t = v.time, s = v.saving;
      h += '<h4>Time saving, with its ' + pl.level + '% interval</h4>' + intervalChart(pl, s);
      h += '<p class="note">From ' + t.nBefore + ' timings before and ' + t.nAfter + ' during, resampled ' + M.fmtInt(s.B) + ' times with a fixed seed so the same files always give the same interval.</p>';
      h += '<div class="facts-row"><div class="fact"><div class="fk">Before</div><div class="fv">' + M.secondsText(t.meanBefore) + '</div><div class="fs">mean per task (median ' + M.secondsText(t.medianBefore) + ')</div></div>' +
        '<div class="fact"><div class="fk">During</div><div class="fv">' + M.secondsText(t.meanAfter) + '</div><div class="fs">mean per task (median ' + M.secondsText(t.medianAfter) + ')</div></div>' +
        '<div class="fact"><div class="fk">Mistakes per 100</div><div class="fv">' + (v.errors ? M.tenths(v.errors.before) + ' \u2192 ' + M.tenths(v.errors.after) : 'n/a') + '</div><div class="fs">' + (v.errors ? 'change ' + M.tenths(v.errors.lo) + ' to ' + M.tenths(v.errors.hi) : 'not logged') + '</div></div>' +
        '<div class="fact"><div class="fk">Adoption</div><div class="fv">' + (v.usage && !v.usage.error ? v.usage.adoption + '%' : 'n/a') + '</div><div class="fs">' + (v.usage && !v.usage.error ? v.usage.active + ' of ' + pl.pilotUsers + ' active, last two weeks' : 'no usage export') + '</div></div></div>';
      h += '<h4>Every timing, before and during</h4><div class="chart" id="dotstrip" role="img" aria-label="Each timing before and during the pilot in minutes"></div>';
      if (v.usage && !v.usage.error && v.usage.weeks.length) {
        var maxU = 1;
        v.usage.weeks.forEach(function (w) { if (w.users > maxU) maxU = w.users; });
        h += '<h4>Weekly active users</h4><div class="weeks" role="img" aria-label="Weekly active users of the tool during the pilot">';
        v.usage.weeks.forEach(function (w) { h += '<div class="wk"><b>' + w.users + '</b><i style="height:' + (w.users / Math.max(maxU, pl.pilotUsers) * 86) + '%"></i></div>'; });
        h += '</div><div class="weeks-x">' + v.usage.weeks.map(function (w) { var c = M.civilFromDays(M.fromIso(w.week)); return '<span>' + c[2] + '/' + c[1] + '</span>'; }).join('') + '</div>';
      }
      var val = v.value;
      h += '<h4>Value at scale, from the measured saving</h4><div class="facts-row"><div class="fact"><div class="fk">Net a month</div><div class="fv">' + gbp(val.netPoint) + '</div><div class="fs">' + gbp(val.netLow) + ' at the low end</div></div>' +
        '<div class="fact"><div class="fk">Net a year</div><div class="fv">' + gbp(val.annualPoint) + '</div><div class="fs">' + gbp(val.annualLow) + ' at the low end</div></div>' +
        '<div class="fact"><div class="fk">Payback on scaling</div><div class="fv">' + (val.paybackPoint === null ? 'never' : M.tenths(val.paybackPoint) + ' mo') + '</div><div class="fs">' + gbp(val.scaleCost) + ' to scale; ' + (val.paybackLow === null ? 'never' : M.tenths(val.paybackLow) + ' mo') + ' at the low end</div></div>' +
        '<div class="fact"><div class="fk">Running cost</div><div class="fv">' + gbp(val.runCost) + '</div><div class="fs">a month; ' + val.adoption + '% adoption' + (val.adoptionAssumed ? ' assumed' : ' as measured') + '</div></div></div>';
      h += '<p class="note">Time value: ' + M.fmtInt(pl.volume) + ' tasks a month \u00d7 the measured minutes saved \u00d7 adoption at ' + penny(pl.hourly) + ' an hour; ' + (val.errors < 0 ? 'extra mistakes cost ' + gbp(-val.errors) : 'mistakes avoided ' + gbp(val.errors)) + ' a month at ' + gbp(pl.errCost) + ' each.</p>';
    }
    h += decisionForm(pl, v);
    return h + '</div>';
  }
  function salesInterval(pl, s) {
    var lo = Math.min(0, s.lo, pl.salesMinimum), hi = Math.max(s.hi, pl.salesTarget, pl.salesMinimum);
    var pad = Math.max(50, Math.round((hi - lo) * 0.12));
    lo -= pad; hi += pad;
    var step = (hi - lo) > 2000 ? 500 : (hi - lo) > 800 ? 200 : 100;
    lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
    var x = function (v) { return (v - lo) / (hi - lo) * 100; };
    var h = '<div class="interval" role="img" aria-label="Extra sales ' + esc(penny(s.point)) + ' a site a day, interval ' + esc(penny(s.lo)) + ' to ' + esc(penny(s.hi)) + ', minimum worthwhile ' + esc(penny(pl.salesMinimum)) + '">';
    h += '<div class="scale-line"></div>';
    for (var t = lo; t <= hi; t += step) h += '<span class="tick' + ((t - lo) % (step * 2) ? ' odd' : '') + '" style="left:' + x(t) + '%">' + esc(penny(t).replace('.00', '')) + '</span>';
    h += '<div class="mark min" style="left:' + x(pl.salesMinimum) + '%"><span>minimum ' + esc(penny(pl.salesMinimum)) + '</span></div>';
    h += '<div class="mark target" style="left:' + x(pl.salesTarget) + '%"><span>target ' + esc(penny(pl.salesTarget)) + '</span></div>';
    h += '<div class="ci" style="left:' + x(s.lo) + '%;width:' + Math.max(0.6, x(s.hi) - x(s.lo)) + '%"></div><div class="pt" style="left:' + x(s.point) + '%"></div></div>';
    return h;
  }
  function salesEvidence(pl, v) {
    var t = v.time, s = v.saving, val = v.value;
    var h = '<h4>Extra sales a site a day, with the ' + pl.level + '% interval</h4>' + salesInterval(pl, s);
    h += '<p class="note">From ' + t.nBefore + ' pilot site-days before and ' + t.nAfter + ' during' + (t.controlChange !== null ? ', less the change in the comparison sites over the same weeks' : '') +
      ', resampled ' + M.fmtInt(s.B) + ' times with a fixed seed.</p>';
    h += '<div class="facts-row"><div class="fact"><div class="fk">Before</div><div class="fv">' + esc(penny(t.meanBefore)) + '</div><div class="fs">mean sales a pilot site a day</div></div>' +
      '<div class="fact"><div class="fk">During</div><div class="fv">' + esc(penny(t.meanAfter)) + '</div><div class="fs">mean sales a pilot site a day</div></div>' +
      '<div class="fact"><div class="fk">Comparison sites</div><div class="fv">' + (t.controlChange === null ? 'none' : esc((t.controlChange >= 0 ? '+' : '') + penny(t.controlChange))) + '</div><div class="fs">' + (t.controlChange === null ? 'season not allowed for' : 'their change over the same weeks') + '</div></div>' +
      '<div class="fact"><div class="fk">Adoption</div><div class="fv">' + (v.usage && !v.usage.error ? v.usage.adoption + '%' : 'n/a') + '</div><div class="fs">' + (v.usage && !v.usage.error ? v.usage.active + ' of ' + pl.pilotUsers + ' active, last two weeks' : 'no usage export') + '</div></div></div>';
    h += '<h4>Every trading day, before and during</h4><div class="chart" id="dotstrip" role="img" aria-label="Daily sales in the pilot sites before and during the pilot"></div>';
    h += '<h4>Value at scale, from the measured gain</h4><div class="facts-row"><div class="fact"><div class="fk">Net a month</div><div class="fv">' + gbp(val.netPoint) + '</div><div class="fs">' + gbp(val.netLow) + ' at the low end</div></div>' +
      '<div class="fact"><div class="fk">Net a year</div><div class="fv">' + gbp(val.annualPoint) + '</div><div class="fs">' + gbp(val.annualLow) + ' at the low end</div></div>' +
      '<div class="fact"><div class="fk">Payback on scaling</div><div class="fv">' + (val.paybackPoint === null ? 'never' : M.tenths(val.paybackPoint) + ' mo') + '</div><div class="fs">' + gbp(val.scaleCost) + ' to scale</div></div>' +
      '<div class="fact"><div class="fk">Running cost</div><div class="fv">' + gbp(val.runCost) + '</div><div class="fs">a month; ' + val.adoption + '% adoption' + (val.adoptionAssumed ? ' assumed' : ' as measured') + '</div></div></div>';
    h += '<p class="note">Profit from extra sales: the gain a site a day \u00d7 ' + pl.users + ' sites \u00d7 30 days \u00d7 adoption \u00d7 a ' + pl.margin + '% margin, less the running cost.</p>';
    return h;
  }
  function decisionForm(pl, v) {
    if (pl.status !== 'agreed') {
      var last = state.project.decisions.filter(function (d) { return d.ideaId === pl.ideaId; }).pop();
      return '<div class="alert ok" style="margin-top:14px">Decided: <b>' + esc(verdictWord(last ? last.verdict : pl.status)) + '</b>' + (last ? ' on ' + esc(M.dateShort(M.fromIso(last.date))) + ' by ' + esc(last.by || 'someone') + (last.note ? '. ' + esc(last.note) : '') : '') + '</div>';
    }
    if (v.verdict === 'waiting') return '<p class="note" style="margin-top:14px">Add the evidence to get a verdict, then log the decision here.</p>';
    var dd = state.decisionDraft[pl.ideaId] || { verdict: v.verdict, by: '', note: '', date: todayIso() };
    var h = '<div class="log-form"><h4>Log the decision</h4><div class="form-grid">' +
      '<div class="field"><label for="dec-v">Decision</label><select id="dec-v" data-dec="verdict">' + ['scale', 'extend', 'stop'].map(function (k) { return '<option value="' + k + '"' + (dd.verdict === k ? ' selected' : '') + '>' + verdictWord(k) + (k === v.verdict ? ' (what the rule says)' : '') + '</option>'; }).join('') + '</select></div>' +
      '<div class="field"><label for="dec-d">Date</label><input type="date" id="dec-d" value="' + esc(dd.date) + '" data-dec="date"></div>' +
      '<div class="field"><label for="dec-b">Decided by</label><input type="text" id="dec-b" value="' + esc(dd.by) + '" data-dec="by"></div>' +
      '<div class="field wide"><label for="dec-n">Note' + (dd.verdict !== v.verdict ? ' <span class="hint warn">required: this goes against the agreed rule, so say why</span>' : '') + '</label><input type="text" id="dec-n" value="' + esc(dd.note) + '" data-dec="note"></div></div>' +
      '<div class="row" style="margin-top:10px"><button type="button" class="btn btn-go" data-act="decide">Log this decision</button></div></div>';
    return h;
  }
  function tickStep(span, maxTicks, steps) {
    // The smallest step from the list that keeps the labels at least their own width apart.
    for (var i = 0; i < steps.length; i++) if (span / steps[i] <= Math.max(1, maxTicks)) return steps[i];
    return steps[steps.length - 1];
  }
  function dotStrip(width) {
    var v = state.analysis.verdicts[state.pilot];
    if (!v || !v.saving) return '';
    if (v.measure === 'sales') return salesStrip(v, width);
    if (!v.log) return '';
    var W = Math.max(280, width), H = 120, L = 70, R = 28;
    var all = v.log.before.concat(v.log.after), maxS = 60;
    all.forEach(function (x) { if (x > maxS) maxS = x; });
    var maxM = Math.ceil(maxS / 60 / 5) * 5;
    var x = function (sec) { return L + (W - L - R) * (sec / 60) / maxM; };
    var s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" xmlns="http://www.w3.org/2000/svg">';
    var rows = [['Before', v.log.before, 30, '#7d8f89'], ['During', v.log.after, 70, '#2f6597']];
    rows.forEach(function (r) {
      s += '<text x="0" y="' + (r[2] + 4) + '" font-size="12" fill="#10302a">' + r[0] + '</text>';
      r[1].forEach(function (sec, i) {
        var jitter = ((i * 37) % 17) - 8;
        s += '<circle cx="' + x(sec).toFixed(1) + '" cy="' + (r[2] + jitter) + '" r="3.2" fill="' + r[3] + '" opacity=".55"/>';
      });
      var mean = r === rows[0] ? v.time.meanBefore : v.time.meanAfter;
      s += '<line x1="' + x(mean) + '" x2="' + x(mean) + '" y1="' + (r[2] - 13) + '" y2="' + (r[2] + 13) + '" stroke="#10302a" stroke-width="3"/>';
    });
    var step = tickStep(maxM, (W - L - R) / 58, [1, 2, 5, 10, 15, 20, 30, 60, 120, 240]);
    for (var t = 0; t <= maxM; t += step) s += '<text x="' + x(t * 60) + '" y="' + (H - 6) + '" font-size="12" text-anchor="middle" fill="#3f5a53">' + t + ' min</text>';
    s += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + (H - 20) + '" y2="' + (H - 20) + '" stroke="#b5cbc3"/>';
    return s + '</svg>';
  }
  function salesStrip(v, width) {
    var W = Math.max(280, width), H = 160, L = 92, R = 34, lg = v.sales;
    var rows = [['Pilot, before', lg.pilotBefore, 26, '#7d8f89'], ['Pilot, during', lg.pilotAfter, 60, '#2f6597']];
    if (lg.hasControl) rows.push(['Others, before', lg.controlBefore, 94, '#a3b1ac'], ['Others, during', lg.controlAfter, 120, '#7fa6c9']);
    var maxP = 100;
    rows.forEach(function (r) { r[1].forEach(function (p) { if (p > maxP) maxP = p; }); });
    var top0 = Math.ceil(maxP / 1000) * 1000, stepP = 1000 * tickStep(top0 / 1000, (W - L - R) / 64, [1, 2, 5, 10, 20, 50, 100, 200, 500]);
    var top = Math.ceil(maxP / stepP) * stepP;
    var x = function (p) { return L + (W - L - R) * p / top; };
    var s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" xmlns="http://www.w3.org/2000/svg">';
    rows.forEach(function (r) {
      s += '<text x="0" y="' + (r[2] + 4) + '" font-size="12" fill="#10302a">' + r[0] + '</text>';
      r[1].forEach(function (p, i) { s += '<circle cx="' + x(p).toFixed(1) + '" cy="' + (r[2] + ((i * 37) % 13) - 6) + '" r="2.8" fill="' + r[3] + '" opacity=".55"/>'; });
    });
    for (var t = 0; t <= top; t += stepP) s += '<text x="' + x(t) + '" y="' + (H - 6) + '" font-size="12" text-anchor="middle" fill="#3f5a53">' + esc(gbp(t)) + '</text>';
    s += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + (H - 20) + '" y2="' + (H - 20) + '" stroke="#b5cbc3"/>';
    return s + '</svg>';
  }
  function dueCard() {
    var due = M.reviewsDue(state.project, state.today, 60);
    var h = '<div class="packet"><h3>Reviews due in the next 60 days</h3>';
    if (!due.length) return h + '<p class="sub">No reviews due in the next 60 days.</p></div>';
    h += '<ul class="plain due-list">';
    due.forEach(function (d) {
      h += '<li><div><b>' + esc(d.title) + '</b><div class="small">' + esc(d.ideaId) + ', owner ' + esc(d.owner) + '</div></div><div class="num ' + (d.overdue ? 'warn' : '') + '">' + esc(M.dateShort(M.fromIso(d.review))) + '<br><span class="small">' + (d.overdue ? (-d.daysAway) + ' days overdue' : d.daysAway === 0 ? 'today' : 'in ' + d.daysAway + ' days') + '</span></div></li>';
    });
    return h + '</ul><div class="row" style="margin-top:8px"><button type="button" class="btn btn-tool" data-act="dl-ics">Review dates (.ics)</button></div></div>';
  }
  function logCard() {
    var ds = state.project.decisions, h = '<div class="packet"><div class="row spread"><h3>What was decided, and why</h3><button type="button" class="btn btn-tool" data-act="dl-decisions">Decision log (.csv)</button></div>';
    if (!ds.length) return h + '<p class="sub">No decisions logged yet.</p></div>';
    h += '<div class="table-wrap"><table class="stack"><thead><tr><th>Date</th><th>Pilot</th><th>Decision</th><th class="n">Result</th><th class="n">Interval</th><th class="n">Adoption</th><th>By</th><th>Reasons and note</th></tr></thead><tbody>';
    ds.slice().reverse().forEach(function (d) {
      h += '<tr><td class="mono">' + esc(d.date) + '</td><td><span class="t">' + esc(d.title) + '</span><br><span class="s">' + esc(d.ideaId) + '</span></td><td><span class="stamp mini ' + d.verdict + '">' + esc(verdictWord(d.verdict)) + '</span>' +
        (d.verdict !== d.ruleSaid ? '<br><span class="s">rule said ' + esc(verdictWord(d.ruleSaid).toLowerCase()) + '</span>' : '') + '</td><td class="n" data-l="Result">' + (d.saving === null ? '' : d.measure === 'sales' ? esc(penny(d.saving)) + '/day' : pct(d.saving)) + '</td><td class="n" data-l="Interval">' + (d.low === null ? '' : d.measure === 'sales' ? esc(penny(d.low) + ' to ' + penny(d.high)) : pct(d.low) + ' to ' + pct(d.high)) + '</td>' +
        '<td class="n" data-l="Adoption">' + (d.adoption === null ? '' : d.adoption + '%') + '</td><td data-l="Decided by">' + esc(d.by) + '</td><td class="wide">' + esc(d.reasons) + (d.note ? '<br><b>Note:</b> ' + esc(d.note) : '') + '</td></tr>';
    });
    return h + '</tbody></table></div></div>';
  }

  // ---- 5. How it works

  function renderHow() {
    var st = state.project.settings, h = head('How it works', 'From seed packet to planting out', 'What the tool does at each stage, the sums behind every number, and what it cannot tell you.');
    h += '<div class="packet"><div class="how">';
    h += '<section><h3>1. Reading the ideas</h3><p>Each column of a forms export is matched to a question by the words in its header (for example "how many times", "minutes", "go wrong", "who owns") and by what is in it (email addresses, dates). You can change any match. Answers are tidied: ranges such as 200-300 keep their low and high, "50 a week" becomes about 217 a month, "2 hours" becomes 120 minutes, "1 in 50" becomes 2 per 100, and every answer that cannot be read is listed with its row.</p>' +
      '<p>A project holds up to ' + M.fmtInt(M.MAX_IDEAS) + ' ideas. Near-duplicates are ideas that share most of the key words of the shorter one (at least three, and 60%, or 40% within the same team), or whose short names share most of their words. Merging keeps the first idea\'s wording, fills its gaps from the second, widens the ranges to cover both and records everyone who raised it.</p></section>';
    h += '<section><h3>2. Value from three estimates</h3><p>Low, likely and high values are worked out separately; where only one number was given, low and high are ' + st.spread + '% either side.</p>' +
      '<span class="formula">time a month  = tasks \u00d7 minutes \u00d7 share saved \u00f7 60 \u00d7 loaded hourly cost\nmistakes      = tasks \u00d7 mistake rate \u00d7 share prevented \u00d7 cost of a mistake\nvalue a year  = 12 \u00d7 (time + mistakes + extra sales)\nexpected      = (low + 4 \u00d7 likely + high) \u00f7 6</span>' +
      '<p>The low figure combines every low estimate, so it is a floor rather than a typical bad case.</p></section>';
    h += '<section><h3>3. Ease, speed and flags</h3><p>Ease is four scores from 1 to 5 worked out from the answers (data in one system or on paper, how many systems to connect, how hard the kind of AI is, how many people it changes things for), weighted ' + st.easeWeights.data + '/' + st.easeWeights.integration + '/' + st.easeWeights.skills + '/' + st.easeWeights.change + '. Speed counts the weeks to first value: set-up, the pilot and a governance review where one is needed.</p>' +
      '<p>An idea is flagged for a governance review when it uses personal data, customers would see it, or it helps decide things about people ("not sure" counts until checked). The flag adds review time; it is a prompt to check, not a classification under any law and not legal advice.</p></section>';
    h += '<section><h3>4. Choosing the pilots</h3><p>An exact branch-and-bound search tries every combination of eligible ideas that fits the people-weeks, the budget and the number of pilots, and keeps the one with the highest total score (or likely value). An idea is only eligible if it could clear its own bar: its likely saving must be at least the minimum worthwhile result. Each idea left out says why, and for the close ones what fitting it in would cost.</p></section>';
    h += '<section><h3>5. The charter, agreed first</h3><p>The minimum worthwhile result is the time saving at which scaling up pays back its own cost and running costs within ' + st.paybackLimit + ' months, after counting the mistakes avoided and extra sales at their likely values. The number of timings asked for is enough to show the saving clears that minimum, at the chosen confidence, if it is really near the target and task times vary by about ' + st.cv + '%.</p>' +
      '<span class="formula">timings = ' + 'K \u00d7 cv\u00b2 \u00f7 (target \u2212 minimum)\u00b2, at least 20\nK = 9.02, 12.37 or 15.70 for 80%, 90% or 95%</span></section>';
    h += '<section><h3>Sales pilots</h3><p>An idea whose value is mostly extra sales gets a sales charter instead: the bar is extra sales a site a day, worked out so that, at a ' + st.margin + '% margin, scaling up pays back its cost within the payback limit. The evidence is a daily sales log. When it includes sites outside the pilot, the gain is the change in the pilot sites less the change in the others over the same weeks (a difference in differences), so a busy season is not credited to the tool.</p></section>';
    h += '<section><h3>6. Judging the evidence</h3><p>The saving is 1 \u2212 (mean time during \u00f7 mean time before). Its interval comes from resampling both sets of timings up to 2,000 times with a seeded random number generator, so the same files always give the same answer, in the browser and in the Python companion alike. Timings more than four times, or under a quarter of, the median of their period are left out and listed. The change in mistakes uses a normal approximation; adoption is the share of pilot users active in the last two weeks of the usage export.</p></section>';
    h += '<section><h3>7. Files you take away</h3><p>The register, scored register, portfolio and decision log as CSV; charters printed (one per page) or as Markdown to paste; review dates as an .ics calendar; and the project as a JSON file to reopen next quarter, read the next survey export on top of (repeats are skipped) and check which reviews are due.</p></section>';
    h += '<section><h3>8. The Python companion</h3><p>The same model in standard-library Python, proved to give identical results and files, plus jobs the browser does not do: merging a folder of department exports, a quarterly portfolio report as HTML, the reviews due in the next N days, a sensitivity table showing which single estimate would flip each choice, and a summary of a folder of pilot time logs.</p></section>';
    h += '<section><h3>What it cannot tell you</h3><p>The estimates are only as good as the people giving them; the tool makes them visible and comparable, not right. A before-and-after pilot cannot rule out other changes over the same weeks (a new menu, the season, a keen manager). A sales pilot is only as good as its comparison sites: without them, a good season looks like the tool working. Governance flags are prompts, not legal advice.</p></section>';
    h += '</div></div>';
    return h;
  }

  // ------------------------------------------------------------------ in-page confirmation

  function confirmHtml() {
    var c = state.confirm;
    return '<div class="confirm" role="alertdialog" aria-labelledby="confirm-text"><p id="confirm-text"><b>' + esc(c.text).replace(/^([^?]*[?]) /, '$1</b> ') + (/[?] /.test(c.text) ? '' : '</b>') + '</p><div class="row"><button type="button" class="btn btn-main btn-small" data-act="confirm-yes">' + esc(c.yes) + '</button><button type="button" class="btn btn-plain btn-small" data-act="confirm-no">Cancel</button></div></div>';
  }
  function ask(text, yes, fn) {
    hush();
    state.confirm = { text: text, yes: yes, fn: fn, from: document.activeElement };
    $('confirm-slot').innerHTML = confirmHtml();
    var b = $('confirm-slot').querySelector('button');
    if (b) b.focus({ preventScroll: true });
  }
  function cancelAsk() {
    var from = state.confirm && state.confirm.from;
    state.confirm = null;
    $('confirm-slot').innerHTML = '';
    if (from && document.contains(from)) from.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------ actions

  function readBig(text, name, fn) {
    // A file over a megabyte takes a moment to read: say so first, and let the page show it before the work starts.
    if (text.length < 1000000) { fn(); return; }
    toast('Reading ' + name + ' (' + M.fmtInt(Math.round(text.length / 1048576)) + ' MB)...');
    setTimeout(fn, 60);
  }
  function readIdeasText(text, name, override) {
    if (state.sample) { freshProject(); state.lastRead = null; }
    var fresh = state.project.ideas.length === 0;
    var res = M.readIdeas(text, name, override || null);
    var info = { res: res, text: text, name: name, added: 0, repeats: 0, addedIds: [], fresh: fresh && !override, sampleRows: [] };
    try { info.sampleRows = M.readTable(text.slice(0, 200000)).rows.slice(0, 8).map(function (r) { return r.cells.map(function (c) { return M.squash(c); }); }); } catch (e) { info.sampleRows = []; }
    if (!res.error) {
      var out = M.addIdeas(state.project, res, todayIso());
      info.added = out.added.length; info.repeats = out.repeats; info.addedIds = out.added; info.repeatMsgs = out.messages; info.capped = out.capped;
    }
    state.lastRead = info;
    state.view = 'ideas';
    refresh();
    toast(res.error ? 'Could not read ' + name + ': ' + res.error : 'Read ' + name + ': ' + M.plural(info.added, 'idea') + ' added' + (info.capped ? ' (the tray is full: ' + M.fmtInt(info.capped) + ' more were left out)' : '') +
      (res.messages.length ? ', ' + M.plural(res.messages.length, 'note') + '.' : '.'));
    var rep = $('import-report');
    if (rep) rep.scrollIntoView({ block: 'start' });
  }
  function readIdeaFiles(files) {
    var next = function () {
      var f = files.shift();
      if (!f) return;
      readFile(f, function (text) { readBig(text, f.name, function () { readIdeasText(text, f.name); next(); }); });
    };
    if (files.length) ontoSample(next);
  }
  function reread() {
    var r = state.lastRead;
    if (!r) return;
    var override = [];
    document.querySelectorAll('[data-map]').forEach(function (sel) { override[parseInt(sel.getAttribute('data-map'), 10)] = sel.value; });
    // Take back what the last reading of this file added, then read it again with the chosen columns.
    var ids = Object.create(null);
    (r.addedIds || []).forEach(function (id) { ids[id] = true; });
    state.project.ideas = state.project.ideas.filter(function (x) { return !ids[x.id] || x.status !== 'idea'; });
    for (var i = state.project.imports.length - 1; i >= 0; i--) if (state.project.imports[i].name === r.name) { state.project.imports.splice(i, 1); break; }
    state.sample = '';
    readIdeasText(r.text, r.name, override);
  }
  function addTyped() {
    var g = function (id) { var el = $(id); return el ? el.value : ''; };
    if (!M.squash(g('t-title')) && !M.squash(g('t-process'))) { toast('Give the idea a name or describe the task first.'); return; }
    if (state.sample) freshProject();
    var cells = { title: g('t-title'), dept: g('t-dept'), name: g('t-name'), process: g('t-process'), volume: g('t-volume'), minutes: g('t-minutes'), share: g('t-share'),
      errRate: g('t-err'), errCost: g('t-cost'), revenue: g('t-rev'), dataOwner: g('t-owner'), dataWhere: g('t-where'), systems: g('t-systems'),
      customer: g('t-customer'), personal: g('t-personal'), people: g('t-people'), submitted: todayIso() };
    var out = M.normaliseRow(cells);
    out.idea.source = 'typed in';
    var res = { name: 'typed in', rows: 1, ideas: [out.idea], messages: out.notes.map(function (n) { return { level: n.level, text: M.fieldLabel(n.field) + ': ' + n.text + '.' }; }) };
    var add = M.addIdeas(state.project, res, todayIso());
    state.lastRead = null;
    Object.keys(state.typed).forEach(function (k) { if (/^t-/.test(k)) delete state.typed[k]; });
    refresh();
    if ($('t-title')) $('t-title').focus();
    toast(add.added.length ? 'Added ' + add.added[0] + ' to the tray' + (res.messages.length ? ': ' + res.messages.map(function (m) { return m.text; }).join(' ') : '.') : 'That idea is already in the tray.');
  }
  function setSetting(key, raw) {
    var st = state.project.settings, v = parseFloat(raw);
    if (!isFinite(v) || v < 0) return;
    var pence = { fullMarks: 1, weekCost: 1, userCost: 1, valueLine: 1 };
    var val = pence[key] ? M.rnd(v * 100) : M.rnd(v);
    if (key === 'fullMarks' && val < 100) val = 100;
    if (key === 'pilotWeeks' && val < 1) val = 1;
    if (key === 'paybackLimit' && val < 1) val = 1;
    if (key === 'spread') val = Math.min(90, val);
    if (key === 'margin') val = Math.min(100, val);
    var parts = key.split('.');
    if (parts.length === 2) st[parts[0]][parts[1]] = Math.min(1000, val);
    else st[key] = val;
  }
  function setTri(id, key, i, raw) {
    var idea = M.findIdea(state.project, id);
    if (!idea) return;
    var conv = { volume: function (v) { return M.rnd(v); }, minutes: function (v) { return M.rnd(v * 10); }, share: function (v) { return Math.min(100, M.rnd(v)); },
      errRate: function (v) { return Math.min(1000, M.rnd(v * 10)); }, errCost: function (v) { return M.rnd(v * 100); }, revenue: function (v) { return M.rnd(v * 100); } }[key];
    var caps = { volume: 1000000, minutes: 100000, share: 100, errRate: 1000, errCost: 10000000, revenue: 1000000000 };
    var t = idea[key] ? idea[key].slice() : [null, null, null];
    var s = String(raw).trim(), v = s === '' ? null : parseFloat(s);
    if (v !== null && (!isFinite(v) || v < 0)) return;
    t[i] = v === null ? null : Math.min(caps[key], conv(v));
    if (t[1] === null) {
      if (i === 1) { idea[key] = null; return; }
      t[1] = t[0] !== null && t[2] !== null ? M.roundDiv(t[0] + t[2], 2) : (t[0] !== null ? t[0] : t[2]);
    }
    if (t[0] !== null && t[0] > t[1]) t[0] = t[1];
    if (t[2] !== null && t[2] < t[1]) t[2] = t[1];
    idea[key] = t;
  }
  function focusCard(card) { var b = card.querySelector('[data-act="workings"]'); if (b) b.focus({ preventScroll: true }); }
  function act(el) {
    var a = el.getAttribute('data-act'), id = el.getAttribute('data-id'), p = state.project;
    switch (a) {
      case 'go': state.view = el.getAttribute('data-view'); renderView(); window.scrollTo(0, $('main').offsetTop - $('tabs').parentNode.offsetHeight); break;
      case 'own': startOwn(); break;
      case 'sample': loadProject(SAMPLES.projects.kettlewick, 'kettlewick'); toast('Back to the bakery sample.'); break;
      case 'student': toStudent(); break;
      case 'try-messy': ontoSample(function () { readIdeasText(SAMPLES.files['kettlewick-shop-workshop.csv'], 'kettlewick-shop-workshop.csv'); }); break;
      case 'try-file': readIdeasText(SAMPLES.files[el.getAttribute('data-name')], el.getAttribute('data-name')); break;
      case 'choose-ideas': $('file-ideas').click(); break;
      case 'toggle-paste': state.pasteOpen = !state.pasteOpen; renderView(); if (state.pasteOpen && $('paste-box')) $('paste-box').focus(); break;
      case 'toggle-type': state.typeOpen = !state.typeOpen; renderView(); if (state.typeOpen && $('t-title')) $('t-title').focus(); break;
      case 'read-paste': {
        var txt = $('paste-box') ? $('paste-box').value : '';
        if (!M.trim(txt)) { toast('Paste a table first.'); break; }
        ontoSample(function () { state.pasteOpen = false; delete state.typed['paste-box']; readIdeasText(txt, 'pasted table'); });
        break;
      }
      case 'add-typed': ontoSample(addTyped); break;
      case 'reread': reread(); break;
      case 'copy-questions': copyText(SAMPLES.templates['form-questions.txt'], 'the form questions'); break;
      case 'dl-questions': download('form-questions.txt', SAMPLES.templates['form-questions.txt'], 'text/plain'); break;
      case 'dl-template': download('ideas-template.csv', SAMPLES.templates['ideas-template.csv'], 'text/csv'); break;
      case 'dl-ratings-sheet': download(fileStem() + '-estimates-sheet.csv', M.ratingsTemplate(p), 'text/csv'); break;
      case 'choose-ratings': $('file-ratings').click(); break;
      case 'dl-ratings': download(fileStem() + '-combined-estimates.csv', M.ratingsCsv(state.ratingsSummary.summary), 'text/csv'); break;
      case 'try-ratings': {
        var names = ['aisha', 'tom', 'mei', 'kacper'];
        combineSheets(names.map(function (n) { return { name: n + '.csv', text: SAMPLES.files['marrowby-estimates/' + n + '.csv'] }; }));
        break;
      }
      case 'dl-template-file': download(el.getAttribute('data-name'), SAMPLES.templates[el.getAttribute('data-name')], 'text/csv'); break;
      case 'merge': { var msg = M.mergeIdeas(p, el.getAttribute('data-keep'), el.getAttribute('data-drop')); refresh(); toast(msg); break; }
      case 'merge-hand': {
        var kh = M.squash($('mh-keep').value).toUpperCase(), dh = M.squash($('mh-drop').value).toUpperCase();
        if (!kh || !dh || kh === dh) { toast('Choose two different ideas to merge.'); break; }
        if (!M.findIdea(p, kh) || !M.findIdea(p, dh)) { toast('There is no idea ' + (M.findIdea(p, kh) ? dh : kh) + ' in the tray.'); break; }
        ask('Merge ' + dh + ' into ' + kh + '? ' + dh + ' is removed from the tray; its answers fill ' + kh + '\'s gaps.', 'Merge them', function () { var mm = M.mergeIdeas(state.project, kh, dh); refresh(); toast(mm); });
        break;
      }
      case 'not-dup': p.notDuplicates.push(M.pairKey(el.getAttribute('data-a'), el.getAttribute('data-b'))); refresh(); toast('Kept both as separate ideas.'); break;
      case 'workings':
        state.open[id] = !state.open[id];
        if (state.view !== 'score') { state.view = 'score'; state.open[id] = true; state.filterTeam = ''; }
        refresh();
        var card = $('rank-' + id);
        if (card) { card.scrollIntoView({ block: 'start' }); focusCard(card); }
        break;
      case 'cell': {
        state.cell = state.cell === id ? '' : id;
        document.querySelectorAll('.cell[data-id]').forEach(function (c) { c.setAttribute('aria-pressed', c.getAttribute('data-id') === state.cell ? 'true' : 'false'); });
        $('tray-tip').innerHTML = tipHtml();
        break;
      }
      case 'tray-all': {
        state.trayAll = !state.trayAll;
        document.querySelector('.seedtray').classList.toggle('all', state.trayAll);
        el.setAttribute('aria-expanded', state.trayAll ? 'true' : 'false');
        el.textContent = state.trayAll ? 'Show fewer' : 'Show the other ' + M.plural(document.querySelectorAll('.cell.later').length, 'idea');
        break;
      }
      case 'see-idea': {
        state.view = 'score'; state.open[id] = true; state.filterTeam = '';
        renderView();
        var seen = $('rank-' + id);
        if (seen) { seen.scrollIntoView({ block: 'start' }); focusCard(seen); }
        break;
      }
      case 'fold-charter': {
        var folded = $('charter-' + id).classList.contains('folded');
        state.charterOpen[id] = folded;
        renderView();
        var fb = document.querySelector('[data-act="fold-charter"][data-id="' + id + '"]');
        if (fb) fb.focus();
        break;
      }
      case 'reset-set': { var idea = M.findIdea(p, id); ['feasData', 'feasIntegration', 'feasSkills', 'feasChange', 'effort', 'spend', 'runCost', 'users'].forEach(function (k) { delete idea.set[k]; }); refresh(); break; }
      case 'park': { var ip = M.findIdea(p, id); if (ip.status === 'idea') ip.status = 'parked'; else if (ip.status === 'parked') ip.status = 'idea'; refresh(); break; }
      case 'pin': {
        var r = p.round, at = r.pinned.indexOf(id);
        if (at >= 0) r.pinned.splice(at, 1); else { r.pinned.push(id); r.excluded = r.excluded.filter(function (x) { return x !== id; }); }
        refresh(); break;
      }
      case 'exclude': {
        var rr = p.round, ex = rr.excluded.indexOf(id);
        if (ex >= 0) rr.excluded.splice(ex, 1); else { rr.excluded.push(id); rr.pinned = rr.pinned.filter(function (x) { return x !== id; }); }
        refresh(); break;
      }
      case 'agree': {
        var ideaA = M.findIdea(p, id);
        ask('Agree the charter for ' + ideaA.title + '? Its baseline, criteria and rule will be fixed from today.', 'Agree and fix it', function () {
          var res = M.agreePilot(p, state.analysis, id, todayIso());
          state.pilot = id;
          refresh();
          toast(res);
        });
        break;
      }
      case 'withdraw': {
        var pw = M.findPilot(p, id);
        ask('Withdraw the pilot ' + pw.title + '? Its charter and any evidence will be removed and the idea goes back in the tray.', 'Withdraw it', function () {
          p.pilots = p.pilots.filter(function (x) { return x.ideaId !== id; });
          var iw = M.findIdea(p, id);
          if (iw) iw.status = 'idea';
          state.pilot = '';
          refresh();
          toast('Withdrew the pilot.');
        });
        break;
      }
      case 'go-evidence': state.pilot = id; state.view = 'evidence'; refresh(); window.scrollTo(0, $('main').offsetTop - $('tabs').parentNode.offsetHeight); break;
      case 'pick-pilot': state.pilot = id; refresh(); break;
      case 'choose-evidence': state.evidenceKind = el.getAttribute('data-kind'); $('file-evidence').click(); break;
      case 'remove-evidence': { var pr = M.findPilot(p, state.pilot); pr.evidence[el.getAttribute('data-kind')] = null; refresh(); break; }
      case 'decide': decideNow(); break;
      case 'print': printCharters(); break;
      case 'copy-md': copyText(M.chartersMarkdown(allCharters(), p.settings.org), 'the charters as Markdown'); break;
      case 'copy-one': { var one = allCharters().filter(function (c) { return c.ideaId === id; }); copyText(M.charterMarkdown(one[0], p.settings.org), 'the charter'); break; }
      case 'dl-md': download(fileStem() + '-charters.md', M.chartersMarkdown(allCharters(), p.settings.org), 'text/markdown'); break;
      case 'dl-ics': download(fileStem() + '-pilot-reviews.ics', M.icsFile(allCharters(), state.today), 'text/calendar'); break;
      case 'dl-register': download(fileStem() + '-register.csv', M.registerCsv(p), 'text/csv'); break;
      case 'dl-scored': download(fileStem() + '-scored.csv', M.scoredCsv(state.analysis), 'text/csv'); break;
      case 'dl-portfolio': download(fileStem() + '-portfolio.csv', M.portfolioCsv(state.analysis), 'text/csv'); break;
      case 'dl-decisions': download(fileStem() + '-decisions.csv', M.decisionsCsv(p), 'text/csv'); break;
      case 'confirm-yes': { var fn = state.confirm && state.confirm.fn; cancelAsk(); if (fn) fn(); break; }
      case 'confirm-no': cancelAsk(); break;
      default: break;
    }
  }
  function allCharters() { return state.analysis.drafts.concat(state.project.pilots); }
  function printCharters() {
    if (state.view !== 'pilots') { state.view = 'pilots'; refresh(); }
    document.body.classList.add('print-charters');
    try { window.print(); } catch (e) { document.body.classList.remove('print-charters'); toast('Printing is blocked here; download the Markdown instead.'); }
  }
  function decideNow() {
    var p = state.project, pl = M.findPilot(p, state.pilot), v = state.analysis.verdicts[state.pilot];
    var dd = state.decisionDraft[pl.ideaId] || { verdict: v.verdict, by: '', note: '', date: todayIso() };
    if (M.fromIso(dd.date) === null) { toast('Give the decision a date.'); return; }
    if (dd.verdict !== v.verdict && !M.squash(dd.note)) { toast('This goes against the agreed rule: add a note saying why.'); var n = $('dec-n'); if (n) n.focus(); return; }
    ask('Log "' + verdictWord(dd.verdict) + '" for ' + pl.title + '?' + (dd.verdict === 'extend' ? ' The review moves ' + pl.extendWeeks + ' weeks later.' : ''), 'Log it', function () {
      M.decide(p, pl.ideaId, dd.verdict, dd.date, M.squash(dd.by), M.squash(dd.note));
      delete state.decisionDraft[pl.ideaId];
      refresh();
      toast('Logged the decision.');
    });
  }
  function toStudent() {
    // Looking at a sample leaves the copy kept in this browser alone, so only work on screen can be lost.
    var go = function () { loadProject(SAMPLES.projects.marrowby, 'marrowby'); toast('Loaded the student workshop sample.'); };
    if (state.sample) go(); else safely('Open the student workshop', go);
  }
  function startOwn() {
    var go = function () {
      freshProject();
      state.view = 'ideas';
      refresh();
      window.scrollTo(0, $('main').offsetTop - $('tabs').parentNode.offsetHeight);
      var t = $('tray-ideas');
      if (t) { t.setAttribute('tabindex', '-1'); t.focus(); }
      toast('An empty project: drop your survey export into the seed tray, paste a table or type an idea.');
    };
    if (!state.sample && state.project.ideas.length) ask('Start an empty project? Save this one first if you want to keep it.', 'Start empty', go);
    else safely('', go);
  }
  function onEvidenceText(text, name, kind) {
    var pl = M.findPilot(state.project, state.pilot);
    if (!pl) return;
    pl.evidence[kind] = { name: name, text: text };
    refresh();
    var v = state.analysis.verdicts[pl.ideaId];
    var r = kind === 'timelog' ? v.log : kind === 'usage' ? v.usage : kind === 'saleslog' ? v.sales : v.errLog;
    toast(r && r.error ? 'Could not use ' + name + ': ' + r.error : 'Read ' + name + '. The rule now says: ' + verdictWord(v.verdict).toLowerCase() + '.');
  }

  // ------------------------------------------------------------------ wiring

  // Changing stage while deep in a long one starts the new one at its top.
  function toViewTop() {
    var top = $('main').offsetTop - $('tabs').parentNode.offsetHeight;
    if (window.pageYOffset > top) window.scrollTo(0, top);
  }
  function wire() {
    document.addEventListener('pointerdown', function () { pressing = true; }, true);
    ['pointerup', 'pointercancel'].forEach(function (n) { document.addEventListener(n, function () { pressing = false; if (waiting !== null) soon(); }, true); });
    document.addEventListener('focusin', function () { if (waiting !== null && !pressing) settle(); });
    // A button acts on the figures just typed, not on the ones before them.
    document.addEventListener('click', function (e) { if (waiting !== null && e.target.closest('button')) settle(); }, true);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && state.confirm) { e.preventDefault(); cancelAsk(); } });
    document.addEventListener('click', function (e) {
      var el = e.target.closest('[data-act]');
      if (el) { act(el); return; }
      var tab = e.target.closest('.tab');
      if (tab) { state.view = tab.getAttribute('data-view'); state.confirm = null; hush(); renderView(); toViewTop(); }
    });
    $('tabs').addEventListener('keydown', function (e) {
      var order = ['ideas', 'score', 'pilots', 'evidence', 'how'], i = order.indexOf(state.view);
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        i = (i + (e.key === 'ArrowRight' ? 1 : order.length - 1)) % order.length;
        state.view = order[i]; state.confirm = null; renderView(); $('tab-' + order[i]).focus(); e.preventDefault();
      }
    });
    document.addEventListener('change', function (e) {
      var el = e.target, p = state.project;
      if (el.hasAttribute('data-setting')) { setSetting(el.getAttribute('data-setting'), el.value); soon(); return; }
      if (el.hasAttribute('data-team-rate')) {
        var tv = parseFloat(el.value), team = el.getAttribute('data-team-rate');
        if (isFinite(tv) && tv >= 0) { var oth = p.settings.hourly.length - 1; p.settings.hourly.splice(Math.max(0, oth), 0, [team, Math.min(50000, M.rnd(tv * 100))]); }
        soon(); return;
      }
      if (el.hasAttribute('data-hourly')) { var v = parseFloat(el.value); if (isFinite(v) && v >= 0) p.settings.hourly[parseInt(el.getAttribute('data-hourly'), 10)][1] = Math.min(50000, M.rnd(v * 100)); soon(); return; }
      if (el.hasAttribute('data-tri')) { setTri(el.getAttribute('data-id'), el.getAttribute('data-tri'), parseInt(el.getAttribute('data-i'), 10), el.value); soon(); return; }
      if (el.hasAttribute('data-set')) { var idea = M.findIdea(p, el.getAttribute('data-id')); if (el.value === '') delete idea.set[el.getAttribute('data-set')]; else idea.set[el.getAttribute('data-set')] = parseInt(el.value, 10); soon(); return; }
      if (el.hasAttribute('data-setnum')) {
        var i2 = M.findIdea(p, el.getAttribute('data-id')), key = el.getAttribute('data-setnum'), raw = String(el.value).trim();
        if (raw === '') delete i2.set[key];
        else { var n = parseFloat(raw); if (isFinite(n) && n >= 0) i2.set[key] = Math.min(1000000000, el.getAttribute('data-pence') === '1' ? M.rnd(n * 100) : M.rnd(n)); }
        if (key === 'target' || key === 'minimum' || key === 'adoptionMin') { if (i2.set[key] > 100) i2.set[key] = 100; }
        if (key === 'weeks' && i2.set.weeks === 0) i2.set.weeks = 1;
        soon(); return;
      }
      if (el.hasAttribute('data-measure')) { var im = M.findIdea(p, el.getAttribute('data-measure')); im.set.measure = el.value === 'sales' ? 'sales' : 'time'; soon(); return; }
      if (el.hasAttribute('data-setdate')) { var i3 = M.findIdea(p, el.getAttribute('data-id')); if (M.fromIso(el.value) === null) delete i3.set.start; else i3.set.start = el.value; soon(); return; }
      if (el.hasAttribute('data-idea-text')) { var i4 = M.findIdea(p, el.getAttribute('data-id')); i4[el.getAttribute('data-idea-text')] = M.squash(el.value); soon(); return; }
      if (el.hasAttribute('data-round')) {
        var k = el.getAttribute('data-round'), r = p.round;
        if (k === 'name') r.name = M.squash(el.value) || 'Next round';
        else if (k === 'start') r.start = M.fromIso(el.value) === null ? '' : el.value;
        else if (k === 'objective') r.objective = el.value === 'value' ? 'value' : 'score';
        else if (k === 'includeFlagged') r.includeFlagged = el.checked;
        else { var nv = parseFloat(el.value); if (isFinite(nv) && nv >= 0) r[k] = k === 'budget' ? M.rnd(nv * 100) : Math.min(k === 'maxPilots' ? 50 : 100000, M.rnd(nv)); }
        soon(); return;
      }
      if (el.hasAttribute('data-dec')) {
        var pl = state.pilot, dd = state.decisionDraft[pl] || { verdict: state.analysis.verdicts[pl].verdict, by: '', note: '', date: todayIso() };
        dd[el.getAttribute('data-dec')] = el.value;
        state.decisionDraft[pl] = dd;
        if (el.getAttribute('data-dec') === 'verdict') { renderView(); var f = $('dec-v'); if (f) f.focus(); }
        return;
      }
      if (el.getAttribute('data-ui') === 'team') { state.filterTeam = el.value; renderView(); var tf = $('team-filter'); if (tf) tf.focus(); return; }
    });
    document.addEventListener('input', function (e) {
      var el = e.target;
      if (/^(t-|mh-|paste-box$)/.test(el.id)) state.typed[el.id] = el.value;
      if (el.hasAttribute('data-dec')) {
        var pl = state.pilot, dd = state.decisionDraft[pl] || { verdict: state.analysis.verdicts[pl].verdict, by: '', note: '', date: todayIso() };
        dd[el.getAttribute('data-dec')] = el.value;
        state.decisionDraft[pl] = dd;
      }
    });
    $('file-ideas').addEventListener('change', function () {
      var files = Array.prototype.slice.call(this.files || []);
      this.value = '';
      readIdeaFiles(files);
    });
    $('file-ratings').addEventListener('change', function () {
      var files = Array.prototype.slice.call(this.files || []);
      this.value = '';
      readRatingsFiles(files);
    });
    $('file-evidence').addEventListener('change', function () {
      var f = this.files && this.files[0], kind = state.evidenceKind || 'timelog';
      this.value = '';
      if (f) readFile(f, function (text) { onEvidenceText(text, f.name, kind); });
    });
    $('file-project').addEventListener('change', function () {
      var f = this.files && this.files[0];
      this.value = '';
      if (!f) return;
      readFile(f, function (text) {
        var open = function () { if (loadProject(text, '')) toast('Opened ' + f.name + '.'); };
        // A file that is not a project says so without asking anything.
        if (!M.readProject(text).project || text === loadLocal()) open(); else safely('Open ' + f.name, open);
      });
    });
    window.addEventListener('afterprint', function () { document.body.classList.remove('print-charters'); });
    $('org-name').addEventListener('change', function () { state.project.settings.org = M.squash(this.value).slice(0, 80); soon(); });
    $('hero-own').addEventListener('click', startOwn);
    $('hero-open').addEventListener('click', function () { $('file-project').click(); });
    $('open-project').addEventListener('click', function () { $('file-project').click(); });
    $('hero-student').addEventListener('click', toStudent);
    $('save-project').addEventListener('click', function () {
      M.takeSnapshot(state.project, state.analysis, state.today);
      state.savedAs = M.projectJson(state.project, state.today);
      download(fileStem() + '-project.json', state.savedAs, 'application/json');
      saveLocal();
      renderView();
    });
    $('new-project').addEventListener('click', startOwn);
    var carriesFiles = function (e) { return !!e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0; };
    // Drag and drop onto any tray.
    document.addEventListener('dragover', function (e) {
      var t = e.target.closest && e.target.closest('[data-drop]');
      // A file let go beside a tray must not make the browser leave the page to open it.
      if (t || carriesFiles(e)) e.preventDefault();
      if (t) t.classList.add('over');
    });
    document.addEventListener('dragleave', function (e) {
      var t = e.target.closest && e.target.closest('[data-drop]');
      if (t) t.classList.remove('over');
    });
    document.addEventListener('drop', function (e) {
      var t = e.target.closest && e.target.closest('[data-drop]');
      if (!t) { if (carriesFiles(e)) { e.preventDefault(); toast('Drop the file on one of the dark trays, or use its button to choose it.'); } return; }
      e.preventDefault();
      t.classList.remove('over');
      var kind = t.getAttribute('data-drop'), files = Array.prototype.slice.call((e.dataTransfer && e.dataTransfer.files) || []);
      if (kind === 'ideas') {
        readIdeaFiles(files);
      } else if (kind === 'ratings') readRatingsFiles(files);
      else if (files[0]) readFile(files[0], function (text) { onEvidenceText(text, files[0].name, kind); });
    });
    var resizeTimer = null;
    window.addEventListener('resize', function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        var m = $('matrix'); if (m) m.innerHTML = matrixSvg(m.clientWidth || 640);
        var d = $('dotstrip'); if (d) d.innerHTML = dotStrip(d.clientWidth || 600);
      }, 150);
    });
  }

  function start() {
    wire();
    loadProject(SAMPLES.projects.kettlewick, 'kettlewick');
    // Someone coming back sees the way on to their own work first.
    var held = heldProject();
    if (held) {
      $('hero-own').insertAdjacentHTML('beforebegin', '<button type="button" class="btn btn-main" id="reopen-local">Carry on with ' + esc(shortTitle(held.name, 30)) + '</button>');
      $('hero-own').className = 'btn btn-line';
      $('reopen-local').addEventListener('click', function () {
        if (!loadProject(held.text, '')) return;
        state.savedAs = '';
        toast('Reopened ' + held.name + ', as you left it.');
        $('hero-own').className = 'btn btn-main';
        this.remove();
        window.scrollTo(0, $('main').offsetTop - $('tabs').parentNode.offsetHeight);
      });
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.PoVApp = { state: state, refresh: refresh };
})();
