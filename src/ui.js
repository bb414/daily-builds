/* Final call: the interface. Everything the user loads stays in this page. */
(function () {
  'use strict';
  var FC = window.FinalCall;
  var STORE_KEY = 'final-call-plan-v1';
  var BACKUP_KEY = 'final-call-plan-backup-v1';
  var OWN_KEY = 'final-call-own-plan-v1';   // your own plan, kept separately while you look at the sample
  var TABS = [
    { key: 'departures', name: 'Departures' },
    { key: 'programmes', name: 'Programmes' },
    { key: 'referees', name: 'Referees' },
    { key: 'statements', name: 'Statements' },
    { key: 'documents', name: 'Documents' },
    { key: 'arrivals', name: 'Arrivals' },
    { key: 'pack', name: 'Take it with you' }
  ];
  var S = { project: null, a: null, tab: 'departures', sel: null, report: null, animateBoard: true, newIds: [], openSel: false, lastTabIndex: 0, folds: {}, showAllTasks: false };
  var motionOK = !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  // ---------------------------------------------------------------- helpers
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function esc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
  // "Lough Carrig", not "Lough"; "Coldwater Bay", "Saltmarsh Abbey": the words before or after "University"
  function shortInst(p) {
    if (/^Unnamed institution/.test(p.institution || '')) return p.title;
    var name = String(p.institution || p.title).replace(/\s*\([^)]*\)/g, '');
    var GEN = /^(?:university|universit\u00e4t|universiteit|universidad|universit\u00e0|universit\u00e9|hochschule|fachhochschule|institute|school|college|the|of|graduate|applied|sciences?|technology|for|and|at|-)$/i;
    var t = name.split(/[\s,]+/).filter(Boolean);
    var i = 0;
    while (i < t.length && GEN.test(t[i])) i++;
    if (i >= t.length) return p.institution || p.title;
    // a short first word keeps the word right after it: "Lough Carrig", "Kowhai Coast"
    return t[i].length <= 6 && t[i + 1] && !GEN.test(t[i + 1]) && (t[i] + ' ' + t[i + 1]).length <= 18 ? t[i] + ' ' + t[i + 1] : t[i];
  }
  function zoneCity(tz) {
    var z = FC.zoneInfo(tz);
    var m = z && /\(([^)]+)\)/.exec(z.label);
    return m ? 'in ' + m[1] : (z ? z.label : tz);
  }
  function dayName(iso) {
    var p = iso.split('-').map(Number);
    return FC.fmtDay({ y: p[0], m: p[1], d: p[2] });
  }
  function storeGet(key) { try { var t = window.localStorage.getItem(key); return t ? JSON.parse(t) : null; } catch (e) { return null; } }
  function storeSet(key, v) { try { window.localStorage.setItem(key, JSON.stringify(v)); return true; } catch (e) { return false; } }
  var saveTimer = null;
  function persist() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () { storeSet(STORE_KEY, S.project); if (!S.project.isSample && S.project.programmes.length) storeSet(OWN_KEY, S.project); }, 250);
  }
  function ownPlan() { var o = storeGet(OWN_KEY); return o && Array.isArray(o.programmes) && o.programmes.length ? o : null; }
  function byId(id) { return (S.project.programmes || []).filter(function (p) { return p.id === id; })[0] || null; }
  function itemOf(id) { return S.a.items.filter(function (it) { return it.p.id === id; })[0] || null; }
  function refById(id) { return (S.project.referees || []).filter(function (r) { return r.id === id; })[0] || null; }
  function zoneOptions(sel) {
    return FC.ZONE_IDS.map(function (z) { return '<option value="' + z + '"' + (z === sel ? ' selected' : '') + '>' + esc(FC.zoneInfo(z).label) + '</option>'; }).join('') +
      (sel && FC.ZONE_IDS.indexOf(sel) < 0 ? '<option value="' + esc(sel) + '" selected>' + esc(sel) + '</option>' : '');
  }
  function countryOptions(sel, blank) {
    return (blank ? '<option value="">Not sure</option>' : '') + FC.COUNTRIES.map(function (c) { return '<option' + (c === sel ? ' selected' : '') + '>' + esc(c) + '</option>'; }).join('');
  }
  function options(list, sel) { return list.map(function (o) { var v = Array.isArray(o) ? o[0] : o, l = Array.isArray(o) ? o[1] : o; return '<option value="' + esc(v) + '"' + (String(v) === String(sel) ? ' selected' : '') + '>' + esc(l) + '</option>'; }).join(''); }
  function leftClass(ms) { return ms == null ? '' : ms < 8 * 86400000 ? 'soon' : ms < 22 * 86400000 ? 'mid' : 'far'; }

  var toastTimer = null;
  function toast(html, ms) {
    var t = $('#toast');
    t.innerHTML = html;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('show'); }, ms || 4200);
  }

  function download(name, text, mime) {
    try {
      var blob = new Blob([text], { type: (mime || 'text/plain') + ';charset=utf-8' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url; a.download = name; a.rel = 'noopener';
      document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1500);
      return true;
    } catch (e) {
      toast('This browser blocked the download. Open the app file directly (not inside another page) and try again.');
      return false;
    }
  }
  function copyText(text, what) {
    var done = function () { toast('Copied ' + esc(what) + '. Paste it wherever you need it.'); };
    var fallback = function () {
      var ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.left = '-9999px';
      document.body.appendChild(ta); ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      if (ok) done(); else toast('Copying is blocked here. Select the text and copy it with Ctrl+C (or Cmd+C).');
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
  }

  // ---------------------------------------------------------------- the sample and saved plans
  function sampleProject() {
    var inputs = JSON.parse($('#sample-data').textContent);
    var built = FC.buildProject(inputs);
    built.project.isSample = true;
    S.report = { kind: 'sample', report: built.report };
    return built.project;
  }
  // Bringing in your own files while the sample is showing: add them to your own plan if this
  // browser has one, otherwise start a new one.
  function startOwnPlanIfSample() {
    if (!S.project.isSample) return false;
    storeSet(BACKUP_KEY, S.project);
    var own = ownPlan();
    if (own) { S.project = FC.loadProject(JSON.stringify(own)); S.sel = null; S.backToOwn = true; return true; }
    var fresh = FC.newProject();
    fresh.profile.timeZone = S.project.profile.timeZone || 'Europe/London';
    // only what you changed on the sample comes with you, not the sample student's own details
    if (S.profileTouched) {
      var orig = FC.buildProject(JSON.parse($('#sample-data').textContent)).project.profile, now = S.project.profile;
      Object.keys(now).forEach(function (k) {
        if (k === 'degree' || k === 'english' || k === 'tests') {
          Object.keys(now[k] || {}).forEach(function (j) { if (JSON.stringify(now[k][j]) !== JSON.stringify((orig[k] || {})[j])) fresh.profile[k][j] = JSON.parse(JSON.stringify(now[k][j])); });
        } else if (k !== 'busy' && JSON.stringify(now[k]) !== JSON.stringify(orig[k])) fresh.profile[k] = JSON.parse(JSON.stringify(now[k]));
      });
    }
    S.project = fresh;
    S.sel = null;
    return true;
  }

  // ---------------------------------------------------------------- rendering
  // Every change redraws the views. Doing that half way through a mouse press, a Tab or a date being
  // typed would take the thing in use away, so the redraw waits until that is over.
  var pressing = null, tabbing = false, typedIn = null, hold = false, waiting = false;
  function release() { hold = false; if (waiting) render(); }
  function holdFor(el) {
    var typing = typedIn === el && /^(date|time)$/.test(el.type);
    hold = !!(pressing || tabbing || typing);
    if (tabbing && !typing) setTimeout(release, 0);
  }
  // what had the focus, described so that its replacement can be found after a redraw
  function focusMark(el) {
    if (!el || el === document.body || !el.closest || !el.closest('.view, #tablist')) return null;
    if (el.id) return function () { return document.getElementById(el.id); };
    var mark = function (x) { return [x.tagName, x.getAttribute('data-action'), x.getAttribute('data-prog'), x.getAttribute('data-ref'), x.getAttribute('data-draft'), x.getAttribute('data-id'), x.getAttribute('data-open'), x.getAttribute('data-open') || x.getAttribute('data-id') ? '' : x.textContent].join('|'); };
    var was = mark(el), view = el.closest('.view');
    return function () { return view && $$(el.tagName.toLowerCase(), view).filter(function (x) { return mark(x) === was; })[0]; };
  }
  function render() {
    if (hold) { waiting = true; S.a = FC.analyse(S.project, Date.now()); persist(); return; }
    waiting = false;
    var active = document.activeElement;
    var refocus = focusMark(active);
    // text pasted but not read yet is kept
    var unread = $$('#paste-box, #ref-paste, #new-draft-name, #new-draft-text').filter(function (x) { return x.value; }).map(function (x) { return [x.id, x.value]; });
    var selStart = active && typeof active.selectionStart === 'number' ? active.selectionStart : null;
    S.a = FC.analyse(S.project, Date.now());
    if (S.sel && !byId(S.sel)) S.sel = null;
    if (!S.sel && S.a.items.length) S.sel = sortedItems()[0].p.id;
    renderTop();
    renderHero();
    renderTabs();
    $('#view-departures').innerHTML = viewDepartures();
    $('#view-programmes').innerHTML = viewProgrammes();
    $('#view-referees').innerHTML = viewReferees();
    $('#view-statements').innerHTML = viewStatements();
    $('#view-documents').innerHTML = viewDocuments();
    $('#view-arrivals').innerHTML = viewArrivals();
    $('#view-pack').innerHTML = viewPack();
    drawWeeks();
    drawLimits();
    TABS.forEach(function (t) { $('#view-' + t.key).hidden = t.key !== S.tab; });
    if (S.animateBoard && motionOK) {
      $$('#view-departures .board-table tbody tr').forEach(function (tr, i) { tr.classList.add('flip'); tr.style.animationDelay = (i * 45) + 'ms'; });
    }
    S.animateBoard = false;
    if (S.newIds.length && motionOK) {
      S.newIds.forEach(function (id, i) { var el = $('.ticket[data-id="' + id + '"]'); if (el) { el.classList.add('ticket-new'); el.style.animationDelay = (i * 50) + 'ms'; } });
    }
    S.newIds = [];
    if (S.openSel && motionOK) { var d = $('.detail'); if (d) d.classList.add('opening'); }
    S.openSel = false;
    unread.forEach(function (u) { var box = document.getElementById(u[0]); if (box && !box.value) box.value = u[1]; });
    var strip = $('.tickets'), chosen = $('.ticket[aria-current="true"]');
    if (strip && chosen && strip.scrollWidth > strip.clientWidth) strip.scrollLeft = chosen.offsetLeft - strip.offsetLeft - 16;
    if (refocus) {
      var el = refocus();
      if (el && el !== document.activeElement) { el.focus({ preventScroll: true }); if (selStart != null && el.setSelectionRange) { try { el.setSelectionRange(selStart, selStart); } catch (e) { /* not a text field */ } } }
    }
    observeReveals();
    persist();
  }

  function sortedItems() {
    return S.a.items.slice().sort(function (x, y) {
      var ox = x.status.open ? (x.bindingMs ? 0 : 1) : 2, oy = y.status.open ? (y.bindingMs ? 0 : 1) : 2;
      if (ox !== oy) return ox - oy;
      return (x.bindingMs || 9e15) - (y.bindingMs || 9e15);
    });
  }

  function renderTop() {
    var p = S.project;
    $('#plan-label').textContent = p.isSample ? 'Sample plan for an invented applicant' : (p.profile.name ? p.profile.name + '’s plan' : 'Your plan') + ' · ' + plural(p.programmes.length, 'programme');
  }

  // a loop drawn round a number with a pen: open at the top, overshooting where it started
  function loopPath(cx, cy, rx, ry) {
    var f = function (n) { return n.toFixed(1); };
    return 'M' + f(cx + rx * 0.15) + ' ' + f(cy - ry) + 'C' + f(cx + rx * 1.33) + ' ' + f(cy - ry * 1.02) + ' ' + f(cx + rx * 1.36) + ' ' + f(cy + ry) + ' ' + f(cx) + ' ' + f(cy + ry) +
      'C' + f(cx - rx * 1.36) + ' ' + f(cy + ry * 1.02) + ' ' + f(cx - rx * 1.3) + ' ' + f(cy - ry * 1.04) + ' ' + f(cx + rx * 0.42) + ' ' + f(cy - ry * 0.9);
  }
  // the ring itself is drawn by CSS (a pseudo-element), so the text reads exactly as before
  function ringed(html, tone) {
    return '<span class="ring' + (tone ? ' ' + tone : '') + '">' + html + '</span>';
  }

  function renderHero() {
    var f = S.a.summary.first;
    var el = $('#hero-detail');
    var now = S.a.asOfLocal;
    var fit = f ? itemOf(f.programmeId) : null;
    var big = $('#hero-big'), ask = $('#hero-ask'), when = $('#hero-when');
    if (f) {
      var kind = f.kind === 'funding' ? (byId(f.programmeId).dates.some(function (d) { return d.category === 'funding' && d.fundingKind === 'application'; }) ? 'scholarship round' : 'last date that keeps its funding') : f.kind === 'round' ? 'earliest round' : f.kind === 'rolling' ? 'rolling target' : f.kind === 'final' ? 'last round' : 'application deadline';
      var dayPart = f.yourDay.replace(/ \d{4}$/, '');
      var tail = f.daysBeforeCourse ? '. That is <b>' + f.daysBeforeCourse + '</b> days before the date on its course page.' : '.';
      var dleft = Math.floor(fit.leftMs / 86400000);
      ask.textContent = 'Your first real deadline is';
      big.textContent = FC.fmtDay(FC.utcToLocal(S.a.zone, fit.bindingMs)).replace(/ \d{4}$/, '');
      when.innerHTML = '<span>' + esc(f.yourTime) + ' ' + esc(zoneCity(S.a.zone)) + '</span> ' + ringed(dleft < 1 ? 'under a day left' : plural(dleft, 'day') + ' left', dleft < 8 ? 'red' : '');
      el.innerHTML = esc(shortInst(byId(f.programmeId))) + '\u2019s ' + kind + ' closes <strong>' + esc(dayPart) + ' at ' + esc(f.yourTime) + '</strong> ' + esc(zoneCity(S.a.zone)) + tail;
    } else if (S.project.programmes.length) {
      ask.textContent = 'Your first real deadline';
      big.textContent = 'needs a date';
      when.innerHTML = '';
      el.innerHTML = 'Nothing still open has a deadline yet. Add the dates under <strong>Programmes</strong> and the one that binds you appears here.';
    } else {
      ask.textContent = 'Your first real deadline';
      big.textContent = 'goes here';
      when.innerHTML = '';
      el.innerHTML = 'Bring in the pages of the programmes you are applying to and <strong>the deadline that really binds you</strong> appears here, in your own time.';
    }
    big.style.setProperty('--n', big.textContent.length);
    $('#hero-note').textContent = S.project.isSample ? 'The universities, applicant and referees in the sample are invented. Anything you load stays on this device.' : 'Your plan is kept in this browser. Save the plan file to keep a copy or move it to another computer.';
    // the note card lists the real first four deadlines
    var rows = sortedItems().filter(function (it) { return it.bindingMs && it.status.open && it.bindingMs > S.a.asOfMs; }).slice(0, 4);
    var g = $('#scene-rows');
    if (g) {
      g.innerHTML = rows.map(function (it) {
        var l = FC.utcToLocal(S.a.zone, it.bindingMs);
        var days = Math.floor(it.leftMs / 86400000);
        var tone = days < 8 ? 'soon' : days < 22 ? 'mid' : 'far';
        var left = days + (days === 1 ? ' day' : ' days');
        return '<li class="' + tone + '"><span class="fl-box" aria-hidden="true"></span><span class="fl-when">' + esc(FC.fmtDay(l).replace(/ \d{4}$/, '')) + ', ' + FC.fmtTime(l) + '</span><span class="fl-what">' + esc(shortInst(it.p)) + '</span><span class="fl-left">' + (tone === 'soon' ? ringed(left, 'red') : left) + '</span></li>';
      }).join('') || '<li class="none">Nothing closing yet</li>';
      $('#scene-asof').textContent = 'Seen ' + FC.fmtDay(now).replace(/ \d{4}$/, '') + ', ' + FC.fmtTime(now) + ' ' + zoneCity(S.a.zone);
      // the date the course page leads with, crossed out in pen, when an earlier one binds
      var fin = f && f.daysBeforeCourse && fit.deadline.final;
      $('#scene-note-text').innerHTML = fin ? 'not <s>' + esc(FC.fmtDay(FC.utcToLocal(S.a.zone, fin.ms)).replace(/ \d{4}$/, '')) + '</s>!' : '';
    }
  }

  function tabSub(key) {
    var s = S.a.summary;
    if (key === 'departures') return s.first ? 'first closes in ' + FC.fmtLeft(s.first.leftMs).replace(/ \d+ h$/, '') : 'nothing closing yet';
    if (key === 'programmes') { var w = S.a.items.reduce(function (m, it) { return m + it.checks.filter(function (c) { return c.level === 'short' || c.level === 'check'; }).length; }, 0); return w ? s.count + ' read, ' + w + ' to check' : plural(s.count, 'programme'); }
    if (key === 'referees') return s.requests ? plural(s.requests, 'email') + ' to send' : 'no referees yet';
    if (key === 'statements') { var d = (S.project.drafts || []).length; return s.draftIssues ? plural(s.draftIssues, 'fix', 'fixes') + ' in drafts' : d ? plural(d, 'draft') + ' checked' : 'limits and prompts'; }
    if (key === 'arrivals') return s.offers || s.waiting ? [s.offers ? plural(s.offers, 'offer') : '', s.waiting ? s.waiting + ' waiting' : ''].filter(Boolean).join(', ') : 'offers and replies';
    if (key === 'documents') { var todo = S.a.documents.filter(function (r) { return r.needed && !r.have && !r.tailored; }).length; return todo ? todo + ' still to get' : 'checklist'; }
    return 'calendar and files';
  }
  function tabAlert(key) {
    var s = S.a.summary;
    if (key === 'departures') return s.overdue > 0;
    if (key === 'programmes') return s.shortChecks > 0;
    if (key === 'referees') return s.refsLate > 0;
    if (key === 'statements') return s.draftIssues > 0;
    if (key === 'arrivals') return s.toChase > 0;
    return false;
  }
  function renderTabs() {
    $('#tablist').innerHTML = TABS.map(function (t, i) {
      var sel = t.key === S.tab;
      return '<button type="button" class="tab" role="tab" id="tab-' + t.key + '" aria-controls="view-' + t.key + '" aria-selected="' + sel + '" tabindex="' + (sel ? 0 : -1) + '" data-tab="' + t.key + '"><span class="tab-no">' + (i + 1) + '</span><span class="tab-name">' + esc(t.name) + (tabAlert(t.key) ? '<span class="alert" title="Needs attention"></span>' : '') + '</span><span class="tab-sub">' + esc(tabSub(t.key)) + '</span></button>';
    }).join('');
  }

  // a fold that remembers whether you opened it, so changing something inside does not close it
  function fold(key, summary, body, openByDefault) {
    var open = S.folds.hasOwnProperty(key) ? S.folds[key] : !!openByDefault;
    return '<details class="fold" data-fold="' + esc(key) + '"' + (open ? ' open' : '') + '><summary>' + summary + '</summary>' + body + '</details>';
  }

  function switchTab(key, opts) {
    opts = opts || {};
    var from = TABS.map(function (t) { return t.key; }).indexOf(S.tab);
    var to = TABS.map(function (t) { return t.key; }).indexOf(key);
    S.tab = key;
    renderTabs();
    var strip = $('#tablist'), chosen = $('#tab-' + key);
    if (chosen && strip.scrollWidth > strip.clientWidth) strip.scrollLeft = chosen.offsetLeft - 16;
    TABS.forEach(function (t) { $('#view-' + t.key).hidden = t.key !== key; });
    var v = $('#view-' + key);
    if (motionOK) {
      v.classList.remove('entering', 'from-left');
      void v.offsetWidth;
      v.classList.add('entering');
      if (to < from) v.classList.add('from-left');
    }
    if (key === 'departures' || key === 'statements') { drawWeeks(); drawLimits(); }
    if (!opts.noScroll) {
      // bring the chosen view into sight: the tab strip goes to the top of the window
      // (measured from the first screen's end, because the strip itself is stuck to the window once you scroll)
      var top = $('.hero').getBoundingClientRect().bottom + window.pageYOffset;
      if (Math.abs(window.pageYOffset - top) > 2) window.scrollTo({ top: top, behavior: motionOK ? 'smooth' : 'auto' });
    }
    if (opts.focus) { var f = $(opts.focus); if (f) f.focus({ preventScroll: false }); }
  }

  // ---------------------------------------------------------------- 1. departures
  function viewDepartures() {
    var a = S.a, s = a.summary, prof = S.project.profile;
    var items = sortedItems();
    var lead;
    if (!items.length) lead = 'No programmes yet. Bring in their pages under <strong>Programmes</strong> and they will line up here by the deadline that binds you.';
    else {
      lead = '<strong>' + plural(s.open, 'application') + ' still to send</strong>' + (s.submitted ? ', ' + s.submitted + ' sent' : '') + '. ';
      if (s.first) lead += 'The first closes in ' + esc(FC.fmtLeft(s.first.leftMs)) + '. ';
      lead += s.tasksThisWeek ? plural(s.tasksThisWeek, 'thing') + ' to do this week' + (s.overdue ? ', <strong>' + s.overdue + ' overdue</strong>' : '') + '.' : 'Nothing due this week.';
    }
    var head = '<div class="view-head"><div><h2 class="visually-hidden">Departures</h2><p class="view-lead" style="margin-top:0">' + lead + '</p></div>' +
      '<div class="settings" role="group" aria-label="How deadlines are worked out">' +
      '<label>Times in <select id="set-zone" data-bind="profile.timeZone" aria-label="Show times in">' + zoneOptions(prof.timeZone) + '</select></label>' +
      '<label class="switch"><input type="checkbox" id="set-funding" data-bind="profile.needFunding" data-type="bool"' + (prof.needFunding ? ' checked' : '') + '> I need funding</label>' +
      '<label>Aim for <select id="set-aim" data-bind="profile.aim">' + options([['last-safe', 'the latest safe date'], ['earliest', 'the earliest round']], prof.aim || 'last-safe') + '</select></label></div></div>';
    var clock = FC.fmtDay(a.asOfLocal) + ' ' + FC.fmtTime(a.asOfLocal) + ' ' + a.asOfLocal.abbr;
    var rows = items.map(function (it) {
      var p = it.p, b = it.bindingMs, closed = it.deadline.closed || (b && b < a.asOfMs);
      var bz = it.bindingZone || p.zone, when = b ? FC.utcToLocal(a.zone, b) : null, theirs = b ? FC.utcToLocal(bz, b) : null;
      var timeCell = when ? '<span>' + esc(FC.fmtDay(when).replace(/ \d{4}$/, '')) + ' ' + FC.fmtTime(when) + '</span>' + (FC.offsetAt(bz, b) !== FC.offsetAt(a.zone, b) ? '<small>' + FC.fmtTime(theirs) + ' ' + esc(theirs.abbr) + ' there</small>' : '<small>' + esc(when.abbr) + '</small>') : '<span class="muted">No date</span>';
      var left = !it.status.open ? '<span class="chip departed">' + esc(it.status.label) + '</span>' : closed ? '<span class="chip closed">Closed</span>' : b ? '<span class="b-left ' + leftClass(it.leftMs) + '">' + esc(FC.fmtLeft(it.leftMs)) + '</span>' : '<span class="chip">' + (it.deadline.kind === 'none' ? 'Add a date' : esc(it.deadline.kind)) + '</span>';
      var nx = it.next;
      var next = !it.status.open ? '<span class="t">' + (p.status === 'offer' ? 'Reply to the offer' : 'Nothing to do') + '</span>' : nx ? '<span class="t">' + esc(nx.title) + '</span><span class="d' + (nx.overdue ? ' late' : '') + '">' + (nx.overdue ? 'overdue since ' : 'by ') + esc(dayName(nx.day).replace(/ \d{4}$/, '')) + '</span>' : '<span class="t">Add the deadline</span>';
      return '<tr tabindex="0" data-open="' + p.id + '" class="' + (closed || !it.status.open ? 'board-row-closed' : '') + '" aria-label="' + esc(p.title + ', ' + p.institution) + '">' +
        '<td class="b-time">' + timeCell + '</td><td>' + left + '</td>' +
        '<td class="b-prog"><strong>' + esc(p.institution) + '</strong><span>' + esc(p.title) + '</span></td>' +
        '<td class="b-why">' + esc(it.deadline.short ? it.deadline.short.charAt(0).toUpperCase() + it.deadline.short.slice(1) : it.deadline.reason) + '</td>' +
        '<td class="b-next">' + next + '</td></tr>';
    }).join('');
    var board = '<div class="board" id="board"><div class="board-head"><span class="board-title">Departures</span><span class="board-clock">' + esc(zoneCity(a.zone).replace(/^in /, '')) + ' · ' + esc(clock) + (S.project.asOf ? ' (fixed date)' : '') + '</span></div>' +
      (items.length ? '<table class="board-table"><caption class="visually-hidden">Programmes in order of the deadline that binds you</caption><thead><tr><th scope="col">Closes (your time)</th><th scope="col">Left</th><th scope="col">Programme</th><th scope="col">Why this date</th><th scope="col">Next step</th></tr></thead><tbody>' + rows + '</tbody></table>' : '<div class="board-foot">No departures yet.</div>') +
      (items.length ? '<div class="board-foot">Choose a row to see where its date came from. ' + (s.crunchWeeks ? plural(s.crunchWeeks, 'crunch week') + ' ahead: see the weeks below.' : '') + '</div>' : '') + '</div>';
    var limitDay = FC.isoDate.apply(null, (function () { var l = FC.utcToLocal(a.zone, a.asOfMs + 14 * 86400000); return [l.y, l.m, l.d]; })());
    var open = a.tasks.filter(function (t) { return !t.done; });
    var weekAgo = (function () { var l = FC.utcToLocal(a.zone, a.asOfMs - 14 * 86400000); return FC.isoDate(l.y, l.m, l.d); })();
    var soon = a.tasks.filter(function (t) { return t.day < limitDay && (!t.done || t.day >= weekAgo); });
    var shown = S.showAllTasks ? a.tasks : soon;
    var weekDay = (function () { var l = FC.utcToLocal(a.zone, a.asOfMs + 7 * 86400000); return FC.isoDate(l.y, l.m, l.d); })();
    var late = shown.filter(function (t) { return t.overdue && !t.done; });
    var week = shown.filter(function (t) { return late.indexOf(t) < 0 && t.day < weekDay; });
    var after = shown.filter(function (t) { return late.indexOf(t) < 0 && t.day >= weekDay; });
    var taskList = function (list) {
      return '<ul class="todo">' + list.map(function (t) {
        var it = itemOf(t.programmeId);
        return '<li class="' + (t.done ? 'done' : '') + '"><input type="checkbox" id="task-' + esc(t.id.replace(/[^A-Za-z0-9]/g, '-')) + '" data-task="' + esc(t.id) + '"' + (t.done ? ' checked' : '') + ' aria-label="Done: ' + esc(t.title + ', ' + (it ? it.p.institution : '')) + '">' +
          '<span class="when' + (t.overdue && !t.done ? ' late' : '') + '">' + esc(dayName(t.day).replace(/ \d{4}$/, '')) + '</span>' +
          '<span class="what"><strong>' + esc(t.title) + '</strong> · ' + esc(it ? shortInst(it.p) : '') + (t.detail ? '<span>' + esc(t.detail) + '</span>' : '') + '</span></li>';
      }).join('') + '</ul>';
    };
    var openAfter = after.filter(function (t) { return !t.done; }).length;
    var todo = '<div><h3 class="section-title">' + (S.showAllTasks ? 'Everything to do' : 'Due in the next 14 days') + '</h3>' +
      (late.length ? '<h4 class="todo-h late">Overdue <small>' + late.length + '</small></h4>' + taskList(late) : '') +
      (week.length ? '<h4 class="todo-h">' + (late.length ? 'Then, within a week' : 'Within a week') + ' <small>' + week.filter(function (t) { return !t.done; }).length + '</small></h4>' + taskList(week) : '') +
      (after.length ? '<details class="todo-later" id="todo-later"' + (S.showAllTasks || S.openLater || !(late.length + week.length) ? ' open' : '') + '><summary>' + (S.showAllTasks ? 'After that' : 'The week after') + ' <small>' + openAfter + ' to do</small></summary>' + taskList(after) + '</details>' : '') +
      (shown.length ? '' : '<p class="muted">Nothing due in the next two weeks.</p>') +
      '<div class="btn-row" style="margin-top:12px"><button type="button" class="btn secondary small" data-action="toggle-tasks">' + (S.showAllTasks ? 'Show the next 14 days only' : 'Show all ' + open.length + ' still to do') + '</button><button type="button" class="btn secondary small" data-action="copy-week">Copy this week as text</button></div></div>';
    var weeks = '<div><h3 class="section-title">Weeks ahead</h3><p class="section-lead">Shaded bars are things to do each week; a pink circle marks a deadline. Weeks boxed in red dashes are crunch weeks' + ((S.project.profile.busy || []).length ? ', and grey-hatched weeks are when you said you are busy' : '') + '.</p><div class="weeks" id="weeks"></div><div class="weeks-legend"><span><i class="key k-task"></i>Things to do</span><span><i class="key k-deadline"></i>A deadline</span><span><i class="key k-crunch"></i>Crunch week</span></div></div>';
    var banner = S.project.isSample ? '' : '';
    return banner + head + board + '<div class="section two-col">' + todo + weeks + '</div>';
  }

  // a small wobble so bars and rules look drawn by hand, the same on every redraw
  function wob(i, k) { var x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453; return x - Math.floor(x) - 0.5; }
  function handBar(i, x0, y0, x1, y1) {
    var f = function (n) { return n.toFixed(1); };
    return 'M' + f(x0 + wob(i, 1)) + ' ' + f(y1) + 'L' + f(x0 + wob(i, 2) * 1.6) + ' ' + f(y0 + wob(i, 3)) + 'L' + f(x1 + wob(i, 4) * 1.6) + ' ' + f(y0 + wob(i, 5) * 1.4) + 'L' + f(x1 + wob(i, 6)) + ' ' + f(y1) + 'Z';
  }
  function handRule(x0, x1, y, seed) {
    var f = function (n) { return n.toFixed(1); }, parts = ['M' + f(x0) + ' ' + f(y + wob(seed, 0))], step = 60;
    for (var x = x0 + step; x < x1 + step; x += step) parts.push('L' + f(Math.min(x, x1)) + ' ' + f(y + wob(seed, x) * 1.4));
    return parts.join('');
  }
  var PEN = '#2340b8', INK = '#1d2433', INK2 = '#3d4759', INK3 = '#596377', RED = '#c42b36', HI = '#ff6fb5';
  var HAND = 'Caveat, cursive', SANS = 'Nunito Sans, sans-serif';
  function drawWeeks() {
    var host = $('#weeks');
    if (!host || host.offsetParent === null && S.tab !== 'departures') return;
    var weeks = S.a.weeks;
    if (!weeks.length) { host.innerHTML = '<p class="muted">No weeks to show yet.</p>'; return; }
    var W = Math.max(280, Math.round(host.clientWidth || 560));
    var H = 224, top = 58, bottom = 48, left = 4;
    var colW = (W - left) / weeks.length;
    var maxT = Math.max(3, weeks.reduce(function (m, w) { return Math.max(m, w.tasks); }, 0));
    var barH = H - top - bottom;
    var every = colW < 34 ? Math.ceil(34 / colW) : 1;
    var out = ['<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="Things to do and deadlines in each week from now"><defs>' +
      '<pattern id="wk-shade" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-38)"><rect width="6" height="6" fill="#f1f3fc"/><rect width="1.8" height="6" fill="' + PEN + '" fill-opacity=".6"/></pattern>' +
      '<pattern id="wk-busy" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="1.4" height="7" fill="#8a94a6" fill-opacity=".7"/></pattern></defs>'];
    weeks.forEach(function (w, i) {
      var x = left + i * colW;
      var h = Math.round(barH * w.tasks / maxT);
      if (w.busy) out.push('<rect x="' + (x + 1) + '" y="' + top + '" width="' + (colW - 2) + '" height="' + barH + '" fill="url(#wk-busy)"><title>' + esc(w.busy) + '</title></rect>');
      if (w.crunch) out.push('<rect x="' + (x + 2) + '" y="' + (top - 4) + '" width="' + (colW - 4) + '" height="' + (barH + 6) + '" fill="none" stroke="' + RED + '" stroke-width="2" stroke-dasharray="6 4" stroke-linecap="round" rx="7"/>');
      var bw = Math.min(30, colW * 0.56);
      if (h) {
        var x0 = x + (colW - bw) / 2;
        out.push('<path d="' + handBar(i, x0, top + barH - h, x0 + bw, top + barH) + '" fill="url(#wk-shade)" stroke="' + PEN + '" stroke-width="1.8" stroke-linejoin="round"><title>' + w.tasks + ' to do in the week of ' + esc(dayName(w.start)) + '</title></path>');
        out.push('<text x="' + (x + colW / 2) + '" y="' + (top + barH - h - 7) + '" text-anchor="middle" font-family="' + SANS + '" font-weight="800" font-size="15" fill="' + PEN + '">' + w.tasks + '</text>');
      }
      if (w.deadlines.length) {
        var cx = x + colW / 2;
        out.push('<g><title>' + esc(w.deadlines.map(function (id) { var p = byId(id); return p ? p.institution : ''; }).join(', ')) + '</title><circle cx="' + cx + '" cy="19" r="13" fill="' + HI + '" fill-opacity=".45"/><path d="' + loopPath(cx, 19, 11, 13) + '" fill="none" stroke="' + INK + '" stroke-width="1.6" stroke-linecap="round"/><text x="' + cx + '" y="24.5" text-anchor="middle" font-family="' + SANS + '" font-weight="800" font-size="15" fill="' + INK + '">' + w.deadlines.length + '</text></g>');
      }
      var p = w.start.split('-').map(Number);
      if (i % every === 0) {
        out.push('<text x="' + (x + colW / 2) + '" y="' + (H - 26) + '" text-anchor="middle" font-family="' + SANS + '" font-size="13" font-weight="600" fill="' + INK2 + '">' + p[2] + '</text>');
        out.push('<text x="' + (x + colW / 2) + '" y="' + (H - 9) + '" text-anchor="middle" font-family="' + SANS + '" font-size="13" fill="' + INK3 + '">' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][p[1] - 1] + '</text>');
      }
    });
    out.push('<path d="' + handRule(0, W, top + barH + 1, 7) + '" fill="none" stroke="' + INK + '" stroke-width="2" stroke-linecap="round"/></svg>');
    host.innerHTML = out.join('');
  }

  // ---------------------------------------------------------------- 2. programmes
  function viewProgrammes() {
    var a = S.a;
    var head = '<div class="view-head"><div><h2 class="view-title">Programmes</h2><p class="view-lead">Each programme’s page, read for its dates, references, documents, statement and entry requirements. <strong>Check anything marked for checking against the page itself.</strong></p></div></div>';
    var sampleNote = S.project.isSample ? '<div class="banner"><span>You are looking at the sample. Anything you bring in starts your own plan; the sample stays one click away.</span>' + (ownPlan() ? '<button type="button" class="btn small" data-action="back-to-own">Back to my plan</button>' : '') + '</div>' : '';
    var compact = !S.project.isSample && S.project.programmes.length > 0 && !S.bringOpen;
    if (compact) {
      var bringC = '<div class="bring-bar" id="bring"><div class="drop drop-slim" id="drop" role="group" aria-label="Add more programmes" aria-describedby="drop-help"><strong>Add more:</strong> <span id="drop-help">pages, a tracker, referees, Word drafts or an exam calendar.</span>' +
        '<button type="button" class="btn small" data-action="pick-files">Choose files</button><button type="button" class="btn secondary small" data-action="open-bring">Paste a page</button><button type="button" class="btn secondary small" data-action="add-manual">Type one in</button></div></div>';
      return head + bringC + importReport() + profileForm() + (sortedItems().length ? '<div class="prog-layout"><div class="tickets" aria-label="Programmes">' + ticketsHtml() + '</div>' + (S.sel ? programmeDetail(itemOf(S.sel)) : '') + '</div>' : '');
    }
    var bring = '<div class="bring" id="bring">' +
      '<div class="drop" id="drop" role="group" aria-labelledby="drop-title" aria-describedby="drop-help"><h3 id="drop-title">Drop programme pages here</h3><p id="drop-help">Saved web pages (.html or Chrome\u2019s single-file .mhtml), text or Markdown copies, your own tracker spreadsheet (.csv) or a list of referees. Word drafts (.docx) and an exam calendar (.ics) go to the right place too.</p>' +
      '<div class="btn-row"><button type="button" class="btn" data-action="pick-files">Choose files</button><button type="button" class="btn secondary" data-action="add-manual">Type one in</button><button type="button" class="btn-link" data-action="template">Tracker template (.csv)</button></div></div>' +
      '<div class="paste"><label for="paste-box"><h3 style="font-size:26px;margin-bottom:8px">Or paste a page</h3></label><textarea id="paste-box" placeholder="On the programme’s page, select everything (Ctrl+A or Cmd+A), copy it and paste it here. The entry requirements and how-to-apply sections matter most."></textarea>' +
      '<div class="btn-row" style="margin-top:10px"><button type="button" class="btn" data-action="read-paste">Read this page</button></div></div></div>';
    var report = importReport();
    var items = sortedItems();
    var tickets = ticketsHtml();
    var detail = S.sel ? programmeDetail(itemOf(S.sel)) : '<div class="empty"><h3>No programmes yet</h3><p>Drop or paste a programme page above, or type one in. A spreadsheet of the programmes you are tracking works too.</p></div>';
    return head + sampleNote + bring + report + profileForm() + (items.length ? '<div class="prog-layout"><div class="tickets" aria-label="Programmes">' + tickets + '</div>' + detail + '</div>' : '<div class="section">' + detail + '</div>');
  }
  function ticketsHtml() {
    var a = S.a;
    return sortedItems().map(function (it) {
      var p = it.p, b = it.bindingMs;
      var warn = it.checks.filter(function (c) { return c.level === 'short'; }).length + (p.warnings || []).length;
      return '<button type="button" class="ticket" data-id="' + p.id + '" data-select="' + p.id + '" aria-current="' + (p.id === S.sel) + '"><span class="ti">' + esc(p.institution) + '</span><span class="ts">' + esc(p.title) + '</span><span class="tw">' + (b ? esc(FC.fmtDay(FC.utcToLocal(a.zone, b)).replace(/^\w+ /, '').replace(/ \d{4}$/, '')) : '–') + (warn ? '<br><span class="warn-dot" aria-label="' + warn + ' to check">● ' + warn + '</span>' : '') + '</span></button>';
    }).join('');
  }

  function importReport() {
    var r = S.report;
    if (!r || r.kind === 'sample') return '';
    var bits = [];
    if (r.read && r.read.length) bits.push('<p><strong>Read ' + plural(r.read.length, 'page') + ':</strong> ' + r.read.map(function (x) { return esc(x.institution || x.name) + ' (' + plural(x.dates, 'date') + ')'; }).join(', ') + '.</p>');
    var FIELD = { institution: 'University', title: 'Programme', deadline: 'Deadline', time: 'Time', zone: 'Time zone', status: 'Status', fee: 'Application fee', url: 'Link', notes: 'Notes', country: 'Country', round: 'Round' };
    if (r.tracker) bits.push('<p><strong>Your tracker:</strong> columns read as ' + Object.keys(r.tracker.mapping).map(function (k) { return esc(FIELD[k] || k) + ' from “' + esc(r.tracker.mapping[k]) + '”'; }).join(', ') + '. ' + (r.tracker.matched ? r.tracker.matched + ' matched to pages, ' : '') + plural(r.tracker.added, 'programme') + ' added.' + (r.tracker.ignored && r.tracker.ignored.length ? ' Not used: ' + r.tracker.ignored.map(esc).join(', ') + '.' : '') + '</p>');
    if (r.referees) bits.push('<p><strong>Referees:</strong> ' + plural(r.referees, 'referee') + ' added. See the Referees tab.</p>');
    (r.reread || []).forEach(function (x) { bits.push('<p><strong>' + esc(x.institution) + ' was already in your plan,</strong> so the page was compared with the copy you had: ' + (x.changes.length ? '</p><ul>' + x.changes.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul><p>Your status, notes, referees and drafts are kept.</p>' : 'nothing has changed.</p>')); });
    if (r.drafts) bits.push('<p><strong>Drafts:</strong> ' + plural(r.drafts, 'statement draft') + ' added and checked. See the Statements tab.</p>');
    if (r.busy) bits.push('<p><strong>Busy weeks:</strong> ' + plural(r.busy, 'busy period') + ' added from your calendar. They show on the weeks chart.</p>');
    var problems = (r.problems || []);
    var ok = !problems.length;
    var list = function (l) { return '<ul>' + l.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>'; };
    var most = problems.length > 6 ? 4 : problems.length;
    return '<div class="problems' + (ok ? ' ok' : '') + '" role="status">' + bits.join('') + (problems.length ? '<p><strong>What needs a look:</strong></p>' + list(problems.slice(0, most)) + (most < problems.length ? fold('problems', 'And ' + (problems.length - most) + ' more', list(problems.slice(most))) : '') : '') + '</div>' +
      (assumed() ? '<div class="next-step"><p><strong>Next, your details.</strong> These dates are for someone who pays home fees in the United Kingdom and needs no funding. If that is not you, they can change.</p><button type="button" class="btn small" data-action="open-you">Fill in your details</button></div>' : '');
  }

  // your own plan starts from assumptions that can move the date that binds you: say so until you fill something in
  function assumed() {
    var p = S.project.profile;
    return !S.project.isSample && !p.name && !p.needFunding && !(p.degree || {}).classification && !((p.english || {}).test && p.english.test !== 'none') && (p.homeCountry || '') === 'United Kingdom';
  }
  function profileForm() {
    var p = S.project.profile, d = p.degree || {}, e = p.english || {}, comp = e.components || {};
    var summary = [p.name || 'No name yet', (d.classification ? (d.predicted ? 'predicted ' : '') + d.classification : 'degree result not set') + (d.percent ? ' (' + d.percent + '%)' : ''), e.test && e.test !== 'none' ? e.test + ' ' + (e.overall || '') + (e.date ? ', ' + e.date.slice(0, 7) : '') : 'no English test', p.needFunding ? 'needs funding' : 'no funding needed'].join(' · ');
    var busy = (p.busy || []).map(function (b, i) {
      return '<div class="field-grid" style="margin-top:6px"><label class="field"><span>Busy from</span><input type="date" id="busy-from-' + i + '" data-bind="profile.busy.' + i + '.from" value="' + esc(b.from) + '"></label><label class="field"><span>to</span><input type="date" id="busy-to-' + i + '" data-bind="profile.busy.' + i + '.to" value="' + esc(b.to) + '"></label><label class="field"><span>What</span><input type="text" id="busy-label-' + i + '" data-bind="profile.busy.' + i + '.label" value="' + esc(b.label) + '"></label><div class="field"><span>&nbsp;</span><button type="button" class="btn danger small" data-action="remove-busy" data-i="' + i + '">Remove</button></div></div>';
    }).join('');
    return '<details class="fold" id="you"' + (S.openProfile ? ' open' : '') + '><summary>Your details, checked against every programme: <span class="muted" style="font-weight:400">' + esc(summary) + '</span></summary>' +
      '<div class="field-grid">' +
      '<label class="field"><span>Your name (for referee emails)</span><input type="text" id="pf-name" data-bind="profile.name" value="' + esc(p.name) + '" autocomplete="name"></label>' +
      '<label class="field"><span>Your time zone</span><select id="pf-zone" data-bind="profile.timeZone">' + zoneOptions(p.timeZone) + '</select></label>' +
      '<label class="field"><span>You pay home fees in</span><select id="pf-home" data-bind="profile.homeCountry">' + countryOptions(p.homeCountry, true) + '</select></label>' +
      '<label class="switch field" style="flex-direction:row"><input type="checkbox" id="pf-funding" data-bind="profile.needFunding" data-type="bool"' + (p.needFunding ? ' checked' : '') + '> I need funding</label>' +
      '<label class="field"><span>Rolling admissions: aim to apply within</span><select id="pf-rolling" data-bind="profile.rollingDays" data-type="number">' + options([[14, '2 weeks'], [28, '4 weeks'], [42, '6 weeks'], [56, '8 weeks']], p.rollingDays || 28) + '</select></label>' +
      '<label class="field"><span>Degree result</span><select id="pf-class" data-bind="profile.degree.classification">' + options([['', 'Not set'], ['First', 'First'], ['2:1', '2:1'], ['2:2', '2:2'], ['Third', 'Third']], d.classification || '') + '</select></label>' +
      '<label class="field"><span>Average mark (%)</span><input type="number" min="0" max="100" step="0.1" id="pf-pc" data-bind="profile.degree.percent" data-type="number" value="' + esc(d.percent) + '"></label>' +
      '<label class="field"><span>GPA (if you have one)</span><input type="number" min="0" max="5" step="0.01" id="pf-gpa" data-bind="profile.degree.gpa" data-type="number" value="' + esc(d.gpa) + '"></label>' +
      '<label class="field"><span>Degree studied in</span><select id="pf-dcountry" data-bind="profile.degree.country">' + countryOptions(d.country, true) + '</select></label>' +
      '<label class="switch field" style="flex-direction:row"><input type="checkbox" id="pf-pred" data-bind="profile.degree.predicted" data-type="bool"' + (d.predicted ? ' checked' : '') + '> Result is predicted</label>' +
      '<label class="switch field" style="flex-direction:row"><input type="checkbox" id="pf-taught" data-bind="profile.degree.englishTaught" data-type="bool"' + (d.englishTaught ? ' checked' : '') + '> Degree taught in English</label>' +
      '<label class="field"><span>English test</span><select id="pf-test" data-bind="profile.english.test">' + options([['none', 'None'], 'IELTS', 'TOEFL', 'PTE', 'Cambridge', 'Duolingo'], e.test || 'none') + '</select></label>' +
      (!e.test || e.test === 'none' ? '' :
      '<label class="field"><span>Overall score</span><input type="number" step="0.5" id="pf-overall" min="0" max="990" data-bind="profile.english.overall" data-type="number" value="' + esc(e.overall) + '"></label>' +
      '<label class="field"><span>Test taken on</span><input type="date" id="pf-tdate" data-bind="profile.english.date" value="' + esc(e.date) + '"></label>' +
      ['listening', 'reading', 'writing', 'speaking'].map(function (k) { return '<label class="field"><span>' + k.charAt(0).toUpperCase() + k.slice(1) + '</span><input type="number" step="0.5" id="pf-' + k + '" data-bind="profile.english.components.' + k + '" data-type="number" value="' + esc(comp[k]) + '"></label>'; }).join('')) +
      '<label class="switch field" style="flex-direction:row"><input type="checkbox" id="pf-gre" data-bind="profile.tests.gre" data-type="bool"' + (p.tests && p.tests.gre ? ' checked' : '') + '> I have a GRE score</label>' +
      '<label class="switch field" style="flex-direction:row"><input type="checkbox" id="pf-gmat" data-bind="profile.tests.gmat" data-type="bool"' + (p.tests && p.tests.gmat ? ' checked' : '') + '> I have a GMAT score</label>' +
      '<label class="field"><span>Work out time left from</span><select id="pf-asof" data-bind="asOfMode">' + options([['now', 'Right now'], ['fixed', S.project.asOf ? 'A fixed date: ' + S.project.asOf.replace('T', ' ') : 'A fixed date']], S.project.asOf ? 'fixed' : 'now') + '</select></label>' +
      '</div><p style="margin-top:14px"><strong>Busy weeks</strong> <span class="muted">(exams, travel): tasks that fall in them are flagged on the weeks chart.</span></p>' + busy +
      '<div class="btn-row" style="margin-top:10px"><button type="button" class="btn secondary small" data-action="add-busy">Add a busy period</button><button type="button" class="btn secondary small" data-action="pick-ics">Add exam dates from a calendar file (.ics)</button></div></details>';
  }

  var CATS = [['deadline', 'Application deadline'], ['funding', 'Funding deadline'], ['reference', 'References due'], ['open', 'Applications open'], ['interview', 'Interview'], ['decision', 'Decision'], ['deposit', 'Deposit'], ['start', 'Course starts'], ['other', 'Something else']];
  function programmeDetail(it) {
    if (!it) return '';
    var p = it.p, a = S.a, b = it.bindingMs;
    var bind = '';
    if (!it.status.open) {
      var ar = it.arrival;
      bind = '<div class="detail-binding"><div class="big">' + esc(it.status.label) + '<small>' + (p.submittedOn ? 'sent ' + esc(dayName(p.submittedOn)) : '') + '</small></div><p>' + (ar && ar.expected && (p.status === 'submitted' || p.status === 'interview') ? 'Expect to hear by ' + esc(dayName(ar.expected.day)) + ' (' + esc(ar.expected.text) + ').' : p.status === 'offer' ? 'Reply to the offer under Arrivals' + (ar && ar.replyByMs ? ' by ' + esc(FC.fmtDay(FC.utcToLocal(a.zone, ar.replyByMs))) : '') + '.' : 'Nothing more to do for this one.') + (b ? ' The deadline was ' + esc(FC.fmtInstant(b, a.zone)) + '.' : '') + '</p></div>';
    } else if (b) {
      var bz2 = it.bindingZone || p.zone, mine = FC.utcToLocal(a.zone, b), theirs = FC.utcToLocal(bz2, b);
      bind = '<div class="detail-binding"><div class="big">' + esc(FC.fmtDay(mine)) + ' ' + FC.fmtTime(mine) + '<small>your time (' + esc(mine.abbr) + ')' + (FC.offsetAt(bz2, b) !== FC.offsetAt(a.zone, b) ? ' · ' + FC.fmtTime(theirs) + ' ' + esc(theirs.abbr) + ' there' : '') + ' · ' + esc(b > a.asOfMs ? FC.fmtLeft(b - a.asOfMs) + ' left' : 'passed') + '</small></div><p>' + esc(it.deadline.reason) + (it.deadline.alternatives.length ? ' Other dates still open: ' + esc(it.deadline.alternatives.map(function (x) { return (x.d.round ? x.d.round.label + ' ' : '') + FC.fmtDay(FC.utcToLocal(a.zone, x.ms)); }).join('; ')) + '.' : '') + '</p></div>';
    } else bind = '<div class="detail-binding"><div class="big">' + esc(it.deadline.kind === 'closed' ? 'Closed' : 'No date yet') + '</div><p>' + esc(it.deadline.reason) + ' Add or correct the dates below.</p></div>';
    var checks = it.checks.length ? '<ul class="checks">' + it.checks.map(function (c) {
      var lv = { meets: 'Meets', short: 'Not yet', check: 'Check', info: 'Note' }[c.level];
      return '<li><span class="lvl ' + c.level + '">' + lv + '</span><span><strong>' + esc(c.title) + ':</strong> ' + esc(c.text) + (c.snippet && c.snippet !== 'From your tracker' ? '<span class="snip">“' + esc(c.snippet.slice(0, 220)) + '”</span>' : '') + '</span></li>';
    }).join('') + '</ul>' : '<p class="muted">No entry requirements found on the page. If the page has them, paste that part too.</p>';
    var warn = (p.warnings || []).length ? '<ul class="checks">' + p.warnings.map(function (w) { return '<li><span class="lvl check">Check</span><span>' + esc(w) + '</span></li>'; }).join('') + '</ul>' : '';
    var bindId = it.deadline.binding ? it.deadline.binding.d.id : null;
    var dates = '<div class="dates-wrap"><table class="dates-table"><thead><tr><th>Use</th><th>What</th><th>Date</th><th>Time</th><th>Time zone</th><th>For</th></tr></thead>' + p.dates.map(function (d) {
      var did = esc(d.id);
      var cls = (d.include === false ? 'off' : '') + (d.id === bindId ? ' binding' : '');
      return '<tbody class="' + cls + '"><tr>' +
        '<td><input type="checkbox" id="dt-inc-' + did + '" data-prog="' + p.id + '" data-date="' + did + '" data-field="include" data-type="bool"' + (d.include !== false ? ' checked' : '') + ' aria-label="Use this date"></td>' +
        '<td><select id="dt-cat-' + did + '" data-prog="' + p.id + '" data-date="' + did + '" data-field="category" aria-label="What this date is">' + options(CATS, d.category) + '</select>' + (d.round ? '<br><span class="muted">' + esc(d.round.label) + '</span>' : '') + (d.funding && d.category === 'deadline' ? '<br><span class="muted">keeps funding</span>' : '') + '</td>' +
        '<td><input type="date" id="dt-date-' + did + '" data-prog="' + p.id + '" data-date="' + did + '" data-field="date" value="' + esc(d.date) + '" aria-label="Date"></td>' +
        '<td><input type="time" id="dt-time-' + did + '" data-prog="' + p.id + '" data-date="' + did + '" data-field="time" value="' + esc(d.time || '') + '" aria-label="Time"></td>' +
        '<td><select id="dt-zone-' + did + '" data-prog="' + p.id + '" data-date="' + did + '" data-field="zone" aria-label="Time zone">' + zoneOptions(d.zone) + '</select></td>' +
        '<td><select id="dt-aud-' + did + '" data-prog="' + p.id + '" data-date="' + did + '" data-field="audience" aria-label="Who this date is for">' + options([['all', 'Everyone'], ['home', 'Home'], ['international', 'International']], d.audience) + '</select></td>' +
        '</tr><tr class="snippet-row"><td></td><td colspan="5"><span class="snip">' + (d.id === bindId ? '<strong>This date binds you.</strong> ' : '') + 'Found in: \u201c' + esc((d.snippet || '').slice(0, 200)) + '\u201d' + (d.yearGuessed ? ' (year assumed)' : '') + (d.ambiguous ? ' (day and month could be swapped: check)' : '') + (d.timeNote ? ' (' + esc(d.timeNote) + ')' : '') + '</span></td></tr></tbody>';
    }).join('') + '</table></div><div class="btn-row" style="margin-top:10px"><button type="button" class="btn secondary small" data-action="add-date" data-prog="' + p.id + '">Add a date</button></div>';
    var r = p.references || {};
    var refCount = r.count == null ? 2 : r.count;
    var refSay = refCount ? plural(refCount, 'reference') + (r.academic || r.professional ? ', ' + [r.academic ? r.academic + ' academic' : '', r.professional ? r.professional + ' professional' : ''].filter(Boolean).join(' and ') : '') + '. ' + ({ portal: 'The university emails each referee a link.', upload: 'You upload the letters.', post: 'Sent by post.' }[r.method || 'portal']) : 'None asked for.';
    var refFields = '<div class="field-grid">' +
      '<label class="field"><span>How many references</span><select id="rf-count-' + p.id + '" data-prog="' + p.id + '" data-field="references.count" data-type="number">' + options([[0, 'None'], [1, '1'], [2, '2'], [3, '3'], [4, '4']], r.count == null ? 2 : r.count) + '</select></label>' +
      '<label class="field"><span>Of which academic</span><select id="rf-ac-' + p.id + '" data-prog="' + p.id + '" data-field="references.academic" data-type="number">' + options([0, 1, 2, 3], r.academic || 0) + '</select></label>' +
      '<label class="field"><span>Of which professional</span><select id="rf-pr-' + p.id + '" data-prog="' + p.id + '" data-field="references.professional" data-type="number">' + options([0, 1, 2], r.professional || 0) + '</select></label>' +
      '<label class="field"><span>How referees send them</span><select id="rf-m-' + p.id + '" data-prog="' + p.id + '" data-field="references.method">' + options([['portal', 'The university emails them a link'], ['upload', 'I upload their letters'], ['post', 'By post']], r.method || 'portal') + '</select></label>' +
      '</div>';
    var refs = '<p><strong>' + esc(refSay) + '</strong></p>' + (r.snippet ? '<span class="snip">“' + esc(r.snippet.slice(0, 220)) + '”</span>' : '') +
      (it.refShort.length ? '<p class="lvl short" style="margin-top:8px">Referees: ' + esc(it.refShort.join('; ')) + '</p>' : '') +
      (it.refIds.length ? '<p style="margin-top:8px">Assigned: ' + it.refIds.map(function (id) { var x = refById(id); return x ? esc(x.name) : ''; }).join(', ') + '. Change this under Referees.</p>' : '') + fold('refs-' + p.id, 'Change the reference rules', refFields);
    var st = p.documents.statement;
    var stmtFields = '<div class="field-grid"><label class="field"><span>Statement limit</span><input type="number" min="0" id="st-max-' + p.id + '" data-prog="' + p.id + '" data-field="statementMax" data-type="number" value="' + esc(st && st.limit ? st.limit.max : '') + '"></label>' +
      '<label class="field"><span>Counted in</span><select id="st-unit-' + p.id + '" data-prog="' + p.id + '" data-field="statementUnit">' + options([['words', 'Words'], ['characters', 'Characters with spaces'], ['characters-nospace', 'Characters without spaces'], ['pages', 'Pages']], st && st.limit ? (st.limit.unit === 'characters' && st.limit.spaces === false ? 'characters-nospace' : st.limit.unit) : (st && st.unitPref) || 'words') + '</select></label></div>' +
      '<label class="field" style="margin-top:10px"><span>What the statement should answer (one per line)</span><textarea id="st-prompts-' + p.id + '" data-prog="' + p.id + '" data-field="prompts" rows="4">' + esc((p.prompts || []).join('\n')) + '</textarea></label>';
    var stmt = '<p><strong>' + (st ? esc((function (x) { return x.charAt(0).toUpperCase() + x.slice(1); })(FC.describeLimit(st.limit))) + '.' : 'No statement found on the page.') + '</strong></p>' + ((p.prompts || []).length ? '<ul class="prompts">' + p.prompts.map(function (q) { return '<li>' + esc(q) + '</li>'; }).join('') + '</ul>' : '') + fold('stmt-' + p.id, 'Change the limit or the questions', stmtFields);
    var asked = FC.DOC_TYPES.filter(function (dt) { return p.documents[dt.key] && p.documents[dt.key].status !== 'not required'; });
    var docSummary = asked.length ? '<ul class="doc-list">' + asked.map(function (dt) { var d = p.documents[dt.key]; return '<li><strong>' + esc(dt.label) + '</strong>' + (d.status === 'optional' ? ' (optional)' : '') + (d.limit ? ', ' + esc(FC.describeLimit(d.limit)) : '') + (d.notes && d.notes.length ? ', ' + esc(d.notes.join(', ')) : '') + '</li>'; }).join('') + '</ul>' : '<p class="muted">No documents found on the page.</p>';
    var docs = docSummary + fold('docs-' + p.id, 'Change what this programme asks for', '<div class="field-grid">' + FC.DOC_TYPES.map(function (dt) {
      var d = p.documents[dt.key];
      return '<label class="field"><span>' + esc(dt.label) + '</span><select id="doc-' + dt.key + '-' + p.id + '" data-prog="' + p.id + '" data-field="doc.' + dt.key + '">' + options([['', 'Not asked for'], ['required', 'Required'], ['optional', 'Optional'], ['not required', 'Not required']], d ? d.status : '') + '</select></label>';
    }).join('') + '</div>');
    var fees = p.fees || {};
    var facts = '<dl class="facts">' +
      '<div><dt>Application fee</dt><dd>' + (fees.application ? esc(FC.fmtMoney(fees.application.amount, fees.application.currency)) : fees.none ? 'None' : 'Not found') + (fees.waiver ? ' (waivers mentioned)' : '') + '</dd></div>' +
      '<div><dt>Deposit if you accept</dt><dd>' + (fees.deposit ? esc(FC.fmtMoney(fees.deposit.amount, fees.deposit.currency)) : 'Not found') + '</dd></div>' +
      '<div><dt>Tuition</dt><dd>' + (fees.tuition && fees.tuition.length ? esc(fees.tuition.map(function (t) { return (t.audience !== 'all' ? t.audience.charAt(0).toUpperCase() + t.audience.slice(1) + ' ' : '') + FC.fmtMoney(t.amount, t.currency); }).join(', ')) : 'Not found') + '</dd></div>' +
      '<div><dt>Interview</dt><dd>' + (p.interview ? (p.interview.likely === 'possible' ? 'Possible' : 'Expected') : 'Not mentioned') + '</dd></div>' +
      '<div><dt>Starts</dt><dd>' + (p.start ? esc(['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][p.start.m - 1] + ' ' + p.start.y) : 'Not found') + '</dd></div>' +
      '<div><dt>Read from</dt><dd>' + esc(p.source ? p.source.name : '') + (p.url ? ' · <a href="' + esc(p.url) + '" target="_blank" rel="noopener noreferrer">page</a>' : '') + '</dd></div></dl>';
    var edit = fold('names-' + p.id, 'Names, country and time zone', '<div class="field-grid">' +
      '<label class="field"><span>Programme</span><input type="text" id="pe-title-' + p.id + '" data-prog="' + p.id + '" data-field="title" value="' + esc(p.title) + '"></label>' +
      '<label class="field"><span>Institution</span><input type="text" id="pe-inst-' + p.id + '" data-prog="' + p.id + '" data-field="institution" value="' + esc(p.institution) + '"></label>' +
      '<label class="field"><span>Country</span><select id="pe-country-' + p.id + '" data-prog="' + p.id + '" data-field="country">' + countryOptions(p.country, true) + '</select></label>' +
      '<label class="field"><span>Their time zone</span><select id="pe-zone-' + p.id + '" data-prog="' + p.id + '" data-field="zone">' + zoneOptions(p.zone) + '</select></label>' +
      '<label class="field"><span>You apply as</span><select id="pe-aud-' + p.id + '" data-prog="' + p.id + '" data-field="audience">' + options([['auto', 'Work it out (' + it.deadline.audience + ')'], ['home', 'Home'], ['international', 'International']], p.audience || 'auto') + '</select></label>' +
      '<label class="field"><span>Page address</span><input type="url" id="pe-url-' + p.id + '" data-prog="' + p.id + '" data-field="url" value="' + esc(p.url) + '"></label>' +
      '</div><label class="field" style="margin-top:10px"><span>Notes</span><textarea id="pe-notes-' + p.id + '" data-prog="' + p.id + '" data-field="notes" rows="3">' + esc(p.notes) + '</textarea></label>' +
      '<div class="btn-row" style="margin-top:12px"><button type="button" class="btn danger small" data-action="remove-prog" data-prog="' + p.id + '">Remove this programme</button></div>');
    var hist = (p.history || []).slice().reverse();
    var recheck = '<details class="fold"' + (S.openRecheck === p.id ? ' open' : '') + '><summary>Has the page changed? Paste it again to compare' + (hist.length ? ' (' + plural(hist.length, 'earlier change') + ')' : '') + '</summary>' +
      '<p class="muted">Universities move round dates and change limits during the season. Paste the page as it is now, or drop a newly saved copy on the drop zone above, and anything that moved is listed here. Your status, notes, referees and drafts are kept.</p>' +
      '<textarea id="recheck-' + p.id + '" rows="5" aria-label="The page as it is now"></textarea><div class="btn-row" style="margin-top:8px"><button type="button" class="btn small" data-action="recheck" data-prog="' + p.id + '">Compare and update</button></div>' +
      (hist.length ? '<ul class="checks">' + hist.map(function (h) { return '<li><span class="lvl info">' + esc(dayName(h.day).replace(/ \d{4}$/, '')) + '</span><span>' + h.changes.map(esc).join('<br>') + '</span></li>'; }).join('') + '</ul>' : '') + '</details>';
    return '<article class="detail" aria-labelledby="dt-title"><div class="detail-head"><div><h3 class="detail-title" id="dt-title">' + esc(p.title) + '</h3><div class="detail-inst">' + esc(p.institution) + (p.country ? ', ' + esc(p.country) : '') + '</div></div>' +
      '<div class="btn-row"><label class="field"><span>Status</span><select id="pe-status-' + p.id + '" data-prog="' + p.id + '" data-field="status">' + options(FC.STATUSES.map(function (s) { return [s.key, s.label]; }), p.status) + '</select></label>' +
      (AFTER.indexOf(p.status) >= 0 ? '<label class="field"><span>Sent on</span><input type="date" id="pe-sent-' + p.id + '" data-prog="' + p.id + '" data-field="submittedOn" value="' + esc(p.submittedOn || '') + '"></label>' : '') + '</div></div>' +
      (S.typedIn === p.id ? edit : '') + bind + '<div class="block"><h4 class="block-title">Can you apply? <small>checked against your details</small></h4>' + checks + warn + '</div>' +
      '<div class="block"><h4 class="block-title">Dates <small>the highlighted one binds you</small></h4>' + dates + '</div>' +
      '<div class="block"><h4 class="block-title">References</h4>' + refs + '</div>' +
      '<div class="block"><h4 class="block-title">Statement</h4>' + stmt + '</div>' +
      '<div class="block"><h4 class="block-title">Documents</h4>' + docs + '</div>' +
      '<div class="block"><h4 class="block-title">Money and the rest</h4>' + facts + recheck + (S.typedIn === p.id ? '' : edit) + '</div></article>';
  }

  // ---------------------------------------------------------------- 3. referees
  function viewReferees() {
    var a = S.a, refs = S.project.referees || [];
    var s = a.summary;
    var lead = refs.length ? (s.portalEmails ? '<strong>' + plural(refs.filter(function (r) { return a.referees.some(function (x) { return x.referee.id === r.id && x.load; }); }).length, 'referee') + ', ' + plural(s.portalEmails, 'reference') + ' between them.</strong> Send each referee one email now with every programme, due date and portal in their own time zone, instead of a drip of requests.' : 'Tick who writes for each programme below.') + (s.refsLate ? ' <strong>' + plural(s.refsLate, 'request is', 'requests are') + ' already short of the notice your referees asked for: register them today.</strong>' : '') : 'Add the people writing your references and each gets one email with everything they need.';
    var head = '<div class="view-head"><div><h2 class="view-title">Referees</h2><p class="view-lead">' + lead + '</p></div></div>';
    var list = '<div class="ref-list"><div class="ref-row head"><span>Name</span><span>Kind</span><span>Email</span><span>Time zone</span><span>Notice (days)</span><span></span></div>' + refs.map(function (r) {
      return '<div class="ref-row"><input type="text" id="r-name-' + r.id + '" data-ref="' + r.id + '" data-field="name" value="' + esc(r.name) + '" aria-label="Referee name">' +
        '<select id="r-kind-' + r.id + '" data-ref="' + r.id + '" data-field="kind" aria-label="Kind of referee">' + options([['academic', 'Academic'], ['professional', 'Professional']], r.kind) + '</select>' +
        '<input type="email" id="r-email-' + r.id + '" data-ref="' + r.id + '" data-field="email" value="' + esc(r.email) + '" aria-label="Email" placeholder="email (optional)">' +
        '<select id="r-zone-' + r.id + '" data-ref="' + r.id + '" data-field="timeZone" aria-label="Their time zone">' + zoneOptions(r.timeZone) + '</select>' +
        '<span class="notice"><input type="number" min="1" max="90" id="r-lead-' + r.id + '" data-ref="' + r.id + '" data-field="leadDays" data-type="number" value="' + esc(r.leadDays) + '" aria-label="Days of notice they want"><span class="ph">days\u2019 notice</span></span>' +
        '<button type="button" class="icon-btn" data-action="remove-ref" data-ref="' + r.id + '" aria-label="Remove ' + esc(r.name) + '">✕</button></div>';
    }).join('') + '</div>' +
      '<div class="btn-row" style="margin-top:12px"><button type="button" class="btn secondary small" data-action="add-ref">Add a referee</button></div>' +
      '<details class="fold"><summary>Paste a list of referees</summary><p class="muted">One per line: name, role, email. Or paste a spreadsheet with Name, Role, Type, Email and Time zone columns.</p><textarea id="ref-paste" rows="4" aria-label="Referees, one per line" placeholder="Dr A. Example, dissertation supervisor, a.example@example.ac.uk"></textarea><div class="btn-row" style="margin-top:8px"><button type="button" class="btn small" data-action="read-refs">Add these referees</button><button type="button" class="btn-link" data-action="ref-template">Referee template (.csv)</button></div></details>';
    var open = sortedItems().filter(function (it) { return it.status.open && it.refNeed.count > 0; });
    var matrix = open.length && refs.length ? '<div class="matrix-wrap"><table class="matrix stack"><caption class="visually-hidden">Who writes for which programme</caption><thead><tr><th scope="col">Programme</th><th scope="col">Needs</th>' + refs.map(function (r) { return '<th scope="col">' + esc(r.name) + '<br><span class="muted" style="font-weight:400">' + esc(r.kind) + '</span></th>'; }).join('') + '</tr></thead><tbody>' + open.map(function (it) {
      var n = it.refNeed;
      return '<tr><th scope="row" style="font-weight:600;text-align:left">' + esc(it.p.institution) + '<br><span class="muted" style="font-weight:400">' + (it.refDueMs ? 'due ' + esc(FC.fmtDay(FC.utcToLocal(a.zone, it.refDueMs)).replace(/ \d{4}$/, '')) : '') + '</span></th><td class="need' + (it.refShort.length ? ' short' : '') + '">' + n.count + (n.academic ? ', ' + n.academic + ' acad.' : '') + (n.professional ? ', ' + n.professional + ' prof.' : '') + (it.refShort.length ? '<br>' + esc(it.refShort[0]) : '') + '</td>' + refs.map(function (r) {
        var on = it.refIds.indexOf(r.id) >= 0;
        return '<td><label class="cell-tick"><input type="checkbox" id="as-' + it.p.id + '-' + r.id + '" data-assign="' + it.p.id + '" data-ref="' + r.id + '"' + (on ? ' checked' : '') + ' aria-label="' + esc(r.name + ' writes for ' + it.p.institution) + '"><span class="ph">' + esc(r.name) + '</span></label></td>';
      }).join('') + '</tr>';
    }).join('') + '<tr><th scope="row" style="text-align:left">Total</th><td></td>' + refs.map(function (r) { var x = a.referees.filter(function (y) { return y.referee.id === r.id; })[0]; return '<td class="need"><span class="ph">' + esc(r.name) + '</span> ' + (x ? x.load : 0) + '</td>'; }).join('') + '</tr></tbody></table></div><div class="btn-row" style="margin-top:10px"><button type="button" class="btn secondary small" data-action="auto-assign">Share them out again automatically</button></div>' : '<p class="muted">' + (refs.length ? 'No open programme needs references.' : 'Add referees above to share them out.') + '</p>';
    var letters = FC.refereeLetters(a, S.project.profile);
    var cards = a.referees.filter(function (x) { return x.load; }).map(function (x) {
      var l = letters.filter(function (y) { return y.refereeId === x.referee.id; })[0];
      var r = x.referee;
      var firstReg = x.entries.map(function (e) { return e.registerByDay; }).sort()[0];
      return '<article class="letter"><h3>' + esc(r.name) + '</h3><p class="meta">' + esc(r.role || r.kind) + ' · ' + plural(x.load, 'programme') + ' · times in ' + esc(FC.zoneInfo(r.timeZone || 'Europe/London').label) + '</p>' +
        (x.late ? '<p class="late-note">Register them today: ' + plural(x.late, 'portal needs', 'portals need') + ' their details now to give the ' + (r.leadDays || 21) + ' days of notice they asked for.</p>' : '<p>Register them in each portal from ' + esc(dayName(firstReg)) + '.</p>') +
        '<p><strong>Subject:</strong> ' + esc(l.subject) + '</p><pre tabindex="0" aria-label="Email to ' + esc(r.name) + '">' + esc(l.body) + '</pre>' +
        '<div class="btn-row"><button type="button" class="btn small" data-action="copy-letter" data-ref="' + r.id + '">Copy the email</button><button type="button" class="btn secondary small" data-action="eml-letter" data-ref="' + r.id + '">Download as an email draft (.eml)</button></div>' +
        '<details class="fold"><summary>Reminders to send later (' + l.chases.length + ')</summary><ul class="chases">' + l.chases.map(function (c, i) { return '<li>' + esc(dayName(c.day)) + ': ' + esc(c.subject) + ' <button type="button" class="btn-link" data-action="copy-chase" data-ref="' + r.id + '" data-i="' + i + '">Copy</button></li>'; }).join('') + '</ul></details></article>';
    }).join('');
    var people = '<div class="section"' + (cards ? '' : ' style="margin-top:0"') + '><h3 class="section-title">Your referees</h3>' + list + '</div>';
    var emails = '<div class="section" style="margin-top:0"><h3 class="section-title">One email each</h3><div class="letters">' + cards + '</div></div>';
    return head + (cards ? emails : people) +
      '<div class="section"><h3 class="section-title">Who writes for what</h3><p class="section-lead">Shared out to meet each programme’s rules (academic or professional) and spread the load. Tick or untick to change it.</p>' + matrix + '</div>' +
      (cards ? people : '');
  }

  // ---------------------------------------------------------------- 4. statements
  function viewStatements() {
    var a = S.a, plan = a.statements, drafts = S.project.drafts || [];
    var withLimit = plan.limits.filter(function (l) { return l.words; });
    var tight = withLimit.slice().sort(function (x, y) { return x.words - y.words; })[0];
    var lead = withLimit.length ? 'Write one master of about <strong>' + plan.masterWords.toLocaleString('en-GB') + ' words</strong>' + (plan.topics.length ? ' that answers every question below' : '') + ', then cut it down for each programme. ' + (plan.topics.length ? '' : 'No questions were found on these pages, so check each portal for what it asks. ') + (tight ? 'The tightest is <strong>' + esc(shortInst(byId(tight.programmeId))) + '</strong> at ' + esc(FC.describeLimit(tight.limit)) + (tight.limit.unit !== 'words' ? ' (about ' + tight.words.toLocaleString('en-GB') + ' words)' : '') + '.' : '') : 'Statement limits and questions appear here once programmes are in.';
    var head = '<div class="view-head"><div><h2 class="view-title">Statements</h2><p class="view-lead">' + lead + '</p></div></div>';
    var limits = '<div class="section"><h3 class="section-title">Limits, in words</h3><p class="section-lead">Character and page limits are turned into rough word counts (about 6.2 characters per word with spaces, 500 words per page) so you can compare them. The draft check uses the real unit.</p><div class="limits-chart" id="limits-chart"></div></div>';
    var topicRows = plan.topics;
    var progs = sortedItems().filter(function (it) { return it.p.documents.statement || (it.p.topics || []).length; });
    var topics = topicRows.length ? '<div class="section"><h3 class="section-title">What they ask you to answer</h3><div class="matrix-wrap"><table class="matrix stack topic-matrix"><caption class="visually-hidden">Topics each programme asks about</caption><thead><tr><th scope="col">Topic</th>' + progs.map(function (it) { return '<th scope="col">' + esc(shortInst(it.p)) + '</th>'; }).join('') + '</tr></thead><tbody>' + topicRows.map(function (t) {
      return '<tr><th scope="row" style="text-align:left;font-weight:600">' + esc(t.label) + '</th>' + progs.map(function (it) { return t.programmes.indexOf(it.p.id) >= 0 ? '<td class="dot"><span class="mark" role="img" aria-label="asked">●</span><span class="ph">' + esc(shortInst(it.p)) + '</span></td>' : '<td class="nil"><span class="visually-hidden">not asked</span></td>'; }).join('') + '</tr>';
    }).join('') + '</tbody></table></div><details class="fold"><summary>Their exact questions</summary>' + progs.filter(function (it) { return (it.p.prompts || []).length; }).map(function (it) { return '<p><strong>' + esc(it.p.institution) + '</strong> (' + esc(FC.describeLimit(it.p.documents.statement && it.p.documents.statement.limit)) + ')</p><ul>' + it.p.prompts.map(function (q) { return '<li>' + esc(q) + '</li>'; }).join('') + '</ul>'; }).join('') + '</details></div>' : '';
    // every programme can take a draft; the ones that ask for a statement come first
    var programmesWithStmt = sortedItems().filter(function (it) { return it.p.documents.statement; }).concat(sortedItems().filter(function (it) { return !it.p.documents.statement; }));
    var draftHtml = drafts.map(function (d) {
      var results = (d.programmeIds || []).map(function (pid) {
        var it = itemOf(pid);
        if (!it) return '';
        var c = FC.checkDraft(d.text, it.p, S.project.programmes);
        var bad = c.limitState === 'over' || c.limitState === 'under' || c.leftovers.length || c.placeholders.length;
        var warnLvl = !bad && (c.limitState === 'short' || !c.mentionsOwn || c.missingTopics.length);
        var lim = c.limit;
        var gauge = '';
        if (lim && lim.max) {
          var pct = Math.min(100, c.measure / (lim.max * 1.25) * 100);
          gauge = '<div class="gauge" role="img" aria-label="' + c.measure + ' of ' + lim.max + '"><i class="' + (c.limitState === 'over' ? 'over' : '') + '" style="width:' + pct.toFixed(1) + '%"></i><b style="left:' + (100 / 1.25).toFixed(1) + '%"></b></div>';
        }
        var unitWord = lim ? (lim.unit === 'characters' ? 'characters' : lim.unit === 'pages' ? 'pages (at 500 words a page)' : 'words') : 'words';
        var list = [];
        if (c.limitState === 'over') list.push('<strong>' + c.over.toLocaleString('en-GB') + ' ' + (lim.unit === 'pages' ? 'pages' : lim.unit) + ' over</strong> the limit of ' + esc(FC.describeLimit(lim)) + '.');
        if (c.limitState === 'under') list.push('<strong>' + c.over + ' short</strong> of the minimum.');
        if (c.limitState === 'short') list.push('Well under the limit: there is room to say more.');
        c.leftovers.forEach(function (x) { list.push('<strong>Still names ' + esc(x.name) + '</strong>' + (x.count > 1 ? ' (' + x.count + ' times)' : '') + ', from ' + esc(x.from) + '.'); });
        c.placeholders.forEach(function (x) { list.push('<strong>Placeholder left in:</strong> ' + esc(x)); });
        if (!c.mentionsOwn) list.push('Does not mention ' + esc(shortInst(it.p)) + ' by name.');
        if (c.missingTopics.length) list.push('Not obviously answered: ' + esc(c.missingTopics.map(function (k) { return FC.TOPICS.filter(function (t) { return t.key === k; })[0].label.toLowerCase(); }).join(', ')) + '.');
        if (!list.length) list.push('Fits the limit, names the right university and covers what they ask.');
        return '<div class="result ' + (bad ? 'bad' : warnLvl ? 'warn' : '') + '"><h4>' + esc(shortInst(it.p)) + '</h4><span class="live-count">' + (lim ? c.measure.toLocaleString('en-GB') + ' / ' + esc(FC.describeLimit(lim).replace(/^up to /, '')) : c.words + ' words, no limit given') + '</span>' + gauge + '<ul>' + list.map(function (x) { return '<li>' + x + '</li>'; }).join('') + '</ul>' + cutPlan(d, it) + '</div>';
      }).join('');
      var assign = '<div class="assign" role="group" aria-label="Programmes this draft is for">' + programmesWithStmt.map(function (it) { var on = (d.programmeIds || []).indexOf(it.p.id) >= 0; return '<label class="pill-check"><input type="checkbox" id="da-' + d.id + '-' + it.p.id + '" data-draft-assign="' + d.id + '" data-prog="' + it.p.id + '"' + (on ? ' checked' : '') + '>' + esc(shortInst(it.p)) + '</label>'; }).join('') + '</div>';
      return '<div class="draft"><div class="draft-head"><h3>' + esc(d.name) + '</h3><span class="live-count" id="count-' + d.id + '">' + FC.countWords(d.text).toLocaleString('en-GB') + ' words · ' + FC.countChars(d.text, true).toLocaleString('en-GB') + ' characters</span></div>' +
        (results ? '<div class="draft-results">' + results + '</div>' : '<p class="muted">Tick the programmes this draft is for to check it against each one.</p>') +
        (results ? fold('assign-' + d.id, 'Check it for other programmes', assign) : assign) +
        '<details class="fold"><summary>Edit the text</summary><textarea id="dtext-' + d.id + '" data-draft="' + d.id + '" rows="12" aria-label="Text of ' + esc(d.name) + '">' + esc(d.text) + '</textarea><div class="btn-row" style="margin-top:8px"><button type="button" class="btn danger small" data-action="remove-draft" data-draft="' + d.id + '">Remove this draft</button></div></details></div>';
    }).join('');
    var add = '<div class="section" style="margin-top:0"><h3 class="section-title">Your drafts</h3><p class="section-lead">Each draft is checked against the programme’s own limit, for names of other universities left over from another version, and for placeholders such as [university].</p>' + draftHtml +
      '<details class="fold"' + (drafts.length ? '' : ' open') + '><summary>Add a draft</summary><label class="field"><span>Name</span><input type="text" id="new-draft-name" placeholder="e.g. Statement for Aldermoor"></label><label class="field" style="margin-top:8px"><span>Text</span><textarea id="new-draft-text" rows="8" placeholder="Paste your statement here."></textarea></label><div class="btn-row" style="margin-top:8px"><button type="button" class="btn" data-action="add-draft">Check this draft</button><button type="button" class="btn secondary" data-action="pick-draft-file">Add from a text file</button></div></details></div>';
    return head + add + limits + topics;
  }

  var ROLE = { keep: ['Keep', 'meets'], rewrite: ['Rewrite', 'check'], trim: ['Trim', 'info'], cut: ['Could go', 'short'], frame: ['Keep', 'info'] };
  function cutPlan(d, it) {
    var t = FC.tailorPlan(d.text, it.p, S.project.programmes);
    if (t.rows.length < 2) return '';
    var over = t.target != null && t.total > t.target;
    var cutSet = {};
    t.cuts.forEach(function (i) { cutSet[i] = true; });
    var unit = t.unit === 'characters' ? 'characters' : t.unit;
    var summary = over ? (t.cuts.length ? 'Cut paragraph' + (t.cuts.length > 1 ? 's ' : ' ') + t.cuts.map(function (i) { return i + 1; }).join(', ').replace(/, (\d+)$/, ' and $1') + ' to reach ' + t.after.toLocaleString('en-GB') + ' ' + unit + (t.trimPct ? ', then trim the rest by about ' + t.trimPct + '%' : '') + '.' : 'Trim every paragraph by about ' + t.trimPct + '%.') : 'Within the limit: the map shows what each paragraph answers.';
    var rows = t.rows.map(function (r) {
      var role = cutSet[r.i] ? ['Cut', 'short'] : ROLE[r.role] || ['Keep', 'info'];
      return '<li><span class="lvl ' + role[1] + '">' + (r.i + 1) + '. ' + role[0] + '</span><span>' + esc(r.reason) + (r.names.length && r.role !== 'rewrite' ? ' Names ' + esc(r.names.join(', ')) + '.' : '') + ' <span class="muted">(' + r.measure.toLocaleString('en-GB') + ')</span><span class="snip">' + esc(r.excerpt) + '</span></span></li>';
    }).join('');
    return '<details class="fold cutplan"><summary>Plan the cut' + (over ? ' to ' + t.target.toLocaleString('en-GB') + ' ' + esc(unit) : '') + '</summary><p>' + esc(summary) + (t.missing.length ? ' <strong>Nothing in it answers: ' + esc(t.missing.map(function (k) { return FC.TOPICS.filter(function (x) { return x.key === k; })[0].label.toLowerCase(); }).join(', ')) + '.</strong>' : '') + '</p><ul class="checks">' + rows + '</ul>' +
      (t.cuts.length ? '<div class="btn-row" style="margin-top:8px"><button type="button" class="btn small" data-action="save-cut" data-draft="' + d.id + '" data-prog="' + it.p.id + '">Save the shortened version as a new draft</button><button type="button" class="btn secondary small" data-action="copy-cut" data-draft="' + d.id + '" data-prog="' + it.p.id + '">Copy it</button></div>' : '') + '</details>';
  }
  function drawLimits() {
    var host = $('#limits-chart');
    if (!host) return;
    var rows = S.a.statements.limits.filter(function (l) { return l.words; }).map(function (l) { return { p: byId(l.programmeId), l: l }; }).filter(function (x) { return x.p; }).sort(function (x, y) { return x.l.words - y.l.words; });
    if (!rows.length) { host.innerHTML = '<p class="muted">No statement limits found yet.</p>'; return; }
    var W = Math.max(280, Math.round(host.clientWidth || 600));
    var labelW = Math.min(150, Math.round(W * 0.32)), rowH = 38, H = rows.length * rowH + 30;
    var maxW = rows[rows.length - 1].l.words;
    var scale = (W - labelW - 70) / maxW;
    var out = ['<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="Statement limits in rough words"><defs><pattern id="lm-shade" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-38)"><rect width="6" height="6" fill="#f1f3fc"/><rect width="1.8" height="6" fill="' + PEN + '" fill-opacity=".6"/></pattern></defs>'];
    rows.forEach(function (r, i) {
      var y = i * rowH + 8, w = Math.max(4, r.l.words * scale);
      out.push('<text x="0" y="' + (y + 20) + '" font-family="' + SANS + '" font-size="14" font-weight="600" fill="' + INK + '">' + esc(shortInst(r.p).slice(0, 18)) + '</text>');
      out.push('<path d="' + handBar(i + 3, labelW, y + 3, labelW + w, y + 23).replace(/^M[^L]+L/, 'M' + labelW + ' ' + (y + 23) + 'L') + '" fill="' + (i === 0 ? HI : 'url(#lm-shade)') + '" fill-opacity="' + (i === 0 ? '.5' : '1') + '" stroke="' + (i === 0 ? INK : PEN) + '" stroke-width="1.6" stroke-linejoin="round"><title>' + esc(FC.describeLimit(r.l.limit)) + '</title></path>');
      out.push('<text x="' + (labelW + w + 8) + '" y="' + (y + 20) + '" font-family="' + SANS + '" font-weight="800" font-size="15" fill="' + PEN + '">' + r.l.words.toLocaleString('en-GB') + (r.l.limit.unit !== 'words' ? '*' : '') + '</text>');
    });
    out.push('<text x="0" y="' + (H - 4) + '" font-family="' + SANS + '" font-size="12" fill="' + INK3 + '">* converted from ' + esc(uniqUnits(rows)) + '</text></svg>');
    host.innerHTML = out.join('');
  }
  function uniqUnits(rows) { var u = []; rows.forEach(function (r) { if (r.l.limit.unit !== 'words' && u.indexOf(r.l.limit.unit) < 0) u.push(r.l.limit.unit); }); return u.join(' and ') || 'words'; }

  // ---------------------------------------------------------------- 5. documents
  function viewDocuments() {
    var a = S.a, items = sortedItems();
    var shared = a.documents.filter(function (r) { return r.needed && !r.tailored; });
    var missing = shared.filter(function (r) { return !r.have; });
    var lead = items.length ? (missing.length ? '<strong>' + plural(missing.length, 'document') + ' to get ready once</strong> and use everywhere: ' + esc(missing.map(function (r) { return r.label === r.label.toUpperCase() ? r.label : r.label.charAt(0).toLowerCase() + r.label.slice(1); }).join(', ')) + '. Tick each when you have it.' : 'Every shared document is ready. Tailored ones (statements, samples) are tracked per programme.') : 'Documents appear once programmes are in.';
    var head = '<div class="view-head"><div><h2 class="view-title">Documents</h2><p class="view-lead">' + lead + '</p></div></div>';
    var rows = a.documents.concat([a.referencesRow]).filter(function (r) { return Object.keys(r.cells).length; });
    var table = rows.length ? '<div class="matrix-wrap"><table class="matrix stack docs-table"><caption class="visually-hidden">Documents each programme asks for</caption><thead><tr><th scope="col">Document</th><th scope="col">Ready?</th>' + items.map(function (it) { return '<th scope="col">' + esc(shortInst(it.p)) + '</th>'; }).join('') + '</tr></thead><tbody>' + rows.map(function (r) {
      var haveCell = r.key === 'references' ? '<td class="have muted">See Referees</td>' : r.tailored ? '<td class="have muted">Per programme</td>' : '<td class="have"><input type="checkbox" id="have-' + r.key + '" data-have="' + r.key + '"' + (r.have ? ' checked' : '') + ' aria-label="I have my ' + esc(r.label) + ' ready"></td>';
      return '<tr><th scope="row" style="text-align:left">' + esc(r.label) + '</th>' + haveCell + items.map(function (it) {
        var c = r.cells[it.p.id];
        if (!c) return '<td class="opt nil">–</td>';
        var cls = c.status === 'required' ? 'req' : 'opt';
        var extra = [];
        if (c.limit) extra.push(FC.describeLimit(c.limit));
        if (c.notes && c.notes.length) extra = extra.concat(c.notes);
        return '<td class="' + cls + '"><span class="ph">' + esc(shortInst(it.p)) + '</span><span class="cell-main">' + esc(c.status.charAt(0).toUpperCase() + c.status.slice(1)) + '</span>' + esc(extra.join('; ')) + '</td>';
      }).join('') + '</tr>';
    }).join('') + '</tbody></table></div>' : '<p class="muted">No documents found yet.</p>';
    var fees = a.fees, cur = Object.keys(fees);
    var feeHtml = '<div class="section"><h3 class="section-title">Application fees</h3>' + (cur.length ? '<div class="fees">' + cur.map(function (c) { return '<div class="fee-figure">' + esc(FC.fmtMoney(fees[c], c)) + '<small>in ' + esc(c) + ', across ' + plural(items.filter(function (it) { return it.p.fees && it.p.fees.application && it.p.fees.application.currency === c; }).length, 'programme') + '</small></div>'; }).join('') + '</div><p class="section-lead" style="margin-top:12px">Kept in each currency, because exchange rates move. ' + esc(items.filter(function (it) { return it.p.fees && it.p.fees.none; }).map(function (it) { return shortInst(it.p); }).join(', ')) + (items.some(function (it) { return it.p.fees && it.p.fees.none; }) ? ' charge nothing to apply.' : '') + '</p>' : '<p class="muted">No application fees found.</p>') +
      (items.some(function (it) { return it.p.fees && it.p.fees.deposit; }) ? '<p><strong>Deposits if you accept:</strong> ' + esc(items.filter(function (it) { return it.p.fees && it.p.fees.deposit; }).map(function (it) { return shortInst(it.p) + ' ' + FC.fmtMoney(it.p.fees.deposit.amount, it.p.fees.deposit.currency); }).join(', ')) + '.</p>' : '') + '</div>';
    return head + table + feeHtml;
  }

  // ---------------------------------------------------------------- 6. arrivals
  var AFTER = ['submitted', 'interview', 'offer', 'accepted', 'rejected', 'declined'];
  function viewArrivals() {
    var a = S.a, s = a.summary;
    var items = a.items.filter(function (it) { return it.arrival; });
    var offers = FC.compareOffers(a);
    var firstReply = offers.filter(function (o) { return o.arrival.replyByMs && S.project.programmes.filter(function (p) { return p.id === o.programmeId; })[0].status === 'offer'; })[0];
    var lead = items.length ? '<strong>' + [s.offers ? plural(s.offers, 'offer') : '', s.waiting ? plural(s.waiting, 'application') + ' waiting to hear' : ''].filter(Boolean).join(' and ') + '.</strong> ' + (firstReply ? 'Reply to ' + esc(shortInst(byId(firstReply.programmeId))) + ' by ' + esc(FC.fmtDay(FC.utcToLocal(a.zone, firstReply.arrival.replyByMs)).replace(/ \d{4}$/, '')) + '.' : '') + (s.toChase ? ' <strong>' + plural(s.toChase, 'decision is', 'decisions are') + ' late: ask for an update.</strong>' : '') : 'Nothing has come back yet. When you send an application, set its status to Submitted under Programmes and this board tells you when to expect news, then helps you reply to offers in time.';
    var head = '<div class="view-head"><div><h2 class="view-title">Arrivals</h2><p class="view-lead">' + lead + '</p></div></div>';
    if (!items.length) return head + '<div class="empty"><h3>No replies to wait for yet</h3><p>Sent an application? Open it under Programmes and set its status to Submitted.</p></div>';
    var rows = items.slice().sort(function (x, y) {
      var kx = x.arrival.replyByMs || (x.arrival.expected ? FC.localToUtc(a.zone, +x.arrival.expected.day.slice(0, 4), +x.arrival.expected.day.slice(5, 7), +x.arrival.expected.day.slice(8, 10), 12, 0) : 9e15);
      var ky = y.arrival.replyByMs || (y.arrival.expected ? FC.localToUtc(a.zone, +y.arrival.expected.day.slice(0, 4), +y.arrival.expected.day.slice(5, 7), +y.arrival.expected.day.slice(8, 10), 12, 0) : 9e15);
      return kx - ky;
    }).map(function (it) {
      var p = it.p, ar = it.arrival, when, what;
      if (p.status === 'offer') {
        when = ar.replyByMs ? '<span>Reply by ' + esc(FC.fmtDay(FC.utcToLocal(a.zone, ar.replyByMs)).replace(/ \d{4}$/, '')) + '</span><small>' + (ar.replyByMs > a.asOfMs ? esc(FC.fmtLeft(ar.replyByMs - a.asOfMs)) + ' left' : 'date passed') + '</small>' : '<span>Reply-by date?</span><small>add it below</small>';
        what = (ar.conditions ? 'Conditional on ' + esc(ar.conditions) + ' (' + esc(ar.conditionsState) + ')' : 'Unconditional, or conditions not noted') + (ar.net ? '<br>You would pay ' + esc(FC.fmtMoney(ar.net.amount, ar.net.currency)) + ' in tuition' : '');
      } else if (p.status === 'submitted' || p.status === 'interview') {
        when = ar.expected ? '<span>Hear by ' + esc(dayName(ar.expected.day).replace(/ \d{4}$/, '')) + '</span><small>' + esc(ar.expected.basis === 'assumed' ? 'assumed ' + ar.expected.weeks + ' weeks' : 'from the page') + '</small>' : '<span>When sent?</span><small>add the date</small>';
        what = ar.chase ? '<span style="color:var(--red);font-weight:700">No news two weeks after it was due: ask for an update</span>' : 'Sent ' + (ar.submittedOn ? esc(dayName(ar.submittedOn).replace(/ \d{4}$/, '')) : '') + (p.status === 'interview' ? '; interview stage' : '; waiting');
      } else {
        when = '<span>' + esc(it.status.label) + '</span>';
        what = p.status === 'accepted' ? 'Your place' + (ar.deposit ? ': deposit ' + esc(FC.fmtMoney(ar.deposit.amount, ar.deposit.currency)) : '') : '';
      }
      var chip = p.status === 'offer' || p.status === 'accepted' ? '<span class="chip departed">' + esc(it.status.label) + '</span>' : p.status === 'rejected' || p.status === 'declined' ? '<span class="chip closed">' + esc(it.status.label) + '</span>' : '<span class="chip">' + esc(it.status.label) + '</span>';
      return '<tr tabindex="0" data-open="' + p.id + '"><td class="b-time">' + when + '</td><td>' + chip + '</td><td class="b-prog"><strong>' + esc(p.institution) + '</strong><span>' + esc(p.title) + '</span></td><td class="b-why">' + what + '</td></tr>';
    }).join('');
    var board = '<div class="board arrivals"><div class="board-head"><span class="board-title">Arrivals</span><span class="board-clock">Times ' + esc(zoneCity(a.zone)) + '</span></div><table class="board-table"><caption class="visually-hidden">Applications sent, offers and replies</caption><thead><tr><th scope="col">When</th><th scope="col">Status</th><th scope="col">Programme</th><th scope="col">What it says</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
    var chase = items.filter(function (it) { return it.arrival.chase; }).map(function (it) {
      var m = FC.decisionChaseEmail(it.p, it.arrival, S.project.profile);
      return '<article class="letter"><h3>' + esc(shortInst(it.p)) + ': ask for an update</h3><p><strong>Subject:</strong> ' + esc(m.subject) + '</p><pre tabindex="0">' + esc(m.body) + '</pre><div class="btn-row"><button type="button" class="btn small" data-action="copy-chase-decision" data-prog="' + it.p.id + '">Copy the email</button></div></article>';
    }).join('');
    var forms = items.filter(function (it) { return it.p.status === 'offer' || it.p.status === 'accepted'; }).map(function (it) {
      var p = it.p, o = p.offer || {}, ar = it.arrival;
      var cur = ar.tuition ? ar.tuition.currency : (p.fees && p.fees.application ? p.fees.application.currency : 'GBP');
      var curOpts = function (sel) { return options(['GBP', 'EUR', 'USD', 'CHF', 'SGD', 'CZK', 'AUD', 'CAD', 'HKD'], sel || cur); };
      return '<div class="draft"><div class="draft-head"><h3>' + esc(p.institution) + '</h3><span class="muted">' + esc(p.title) + '</span></div><div class="field-grid">' +
        '<label class="field"><span>Offer received</span><input type="date" id="of-rec-' + p.id + '" data-prog="' + p.id + '" data-field="offer.received" value="' + esc(o.received || '') + '"></label>' +
        '<label class="field"><span>Reply by</span><input type="date" id="of-reply-' + p.id + '" data-prog="' + p.id + '" data-field="offer.replyBy" value="' + esc(o.replyBy || '') + '"></label>' +
        '<label class="field"><span>Conditions (e.g. 2:1 overall)</span><input type="text" id="of-cond-' + p.id + '" data-prog="' + p.id + '" data-field="offer.conditions" value="' + esc(o.conditions || '') + '"></label>' +
        '<label class="field"><span>Tuition for you' + (ar.tuition && !(o.tuition && o.tuition.amount) ? ' (from the page)' : '') + '</span><input type="number" min="0" id="of-tu-' + p.id + '" data-prog="' + p.id + '" data-field="offer.tuition.amount" data-type="number" value="' + esc(ar.tuition ? ar.tuition.amount : '') + '"></label>' +
        '<label class="field"><span>Scholarship or discount</span><input type="number" min="0" id="of-sch-' + p.id + '" data-prog="' + p.id + '" data-field="offer.scholarship.amount" data-type="number" value="' + esc(o.scholarship ? o.scholarship.amount : '') + '"></label>' +
        '<label class="field"><span>Currency</span><select id="of-cur-' + p.id + '" data-prog="' + p.id + '" data-field="offerCurrency">' + curOpts(o.scholarship && o.scholarship.currency) + '</select></label>' +
        '<label class="field"><span>Deposit</span><input type="number" min="0" id="of-dep-' + p.id + '" data-prog="' + p.id + '" data-field="offer.deposit.amount" data-type="number" value="' + esc(ar.deposit ? ar.deposit.amount : '') + '"></label>' +
        '<label class="field"><span>Deposit due</span><input type="date" id="of-depby-' + p.id + '" data-prog="' + p.id + '" data-field="offer.depositBy" value="' + esc(o.depositBy || (ar.depositByMs ? (function () { var l = FC.utcToLocal(a.zone, ar.depositByMs); return FC.isoDate(l.y, l.m, l.d); })() : '')) + '"></label>' +
        '</div></div>';
    }).join('');
    var compare = offers.length ? '<div class="matrix-wrap"><table class="matrix offers"><caption class="visually-hidden">Your offers side by side</caption><thead><tr><th scope="col"></th>' + offers.map(function (o) { return '<th scope="col">' + esc(shortInst(byId(o.programmeId))) + '</th>'; }).join('') + '</tr></thead><tbody>' +
      [['Tuition (your fee status)', function (ar) { return ar.tuition ? FC.fmtMoney(ar.tuition.amount, ar.tuition.currency) : 'Not known'; }],
       ['Scholarship', function (ar) { return ar.scholarship ? FC.fmtMoney(ar.scholarship.amount, ar.scholarship.currency) : 'None yet'; }],
       ['You would pay', function (ar) { return ar.net ? FC.fmtMoney(ar.net.amount, ar.net.currency) + (ar.net.mixed ? ' (scholarship in another currency, not taken off)' : '') : 'Not known'; }],
       ['Deposit', function (ar) { return ar.deposit ? FC.fmtMoney(ar.deposit.amount, ar.deposit.currency) + (ar.depositByMs ? ' by ' + FC.fmtDay(FC.utcToLocal(a.zone, ar.depositByMs)).replace(/ \d{4}$/, '') : '') : 'None found'; }],
       ['Reply by', function (ar) { return ar.replyByMs ? FC.fmtDay(FC.utcToLocal(a.zone, ar.replyByMs)) : 'Not noted'; }],
       ['Conditions', function (ar) { return ar.conditions ? ar.conditions + ': ' + ar.conditionsState : 'None noted'; }]].map(function (row) {
        return '<tr><th scope="row" style="text-align:left">' + esc(row[0]) + '</th>' + offers.map(function (o) { return '<td>' + esc(row[1](o.arrival)) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</tbody></table></div><p class="section-lead" style="margin-top:10px">Tuition comes from each programme\u2019s page for your fee status (' + esc(S.project.profile.homeCountry ? 'home fees in ' + S.project.profile.homeCountry : 'set where you pay home fees under Your details') + '). Costs stay in their own currency because exchange rates move.</p>' : '';
    return head + board +
      (chase ? '<div class="section"><h3 class="section-title">Late decisions</h3><div class="letters">' + chase + '</div></div>' : '') +
      (offers.length ? '<div class="section"><h3 class="section-title">Your offers side by side</h3>' + compare + '</div>' : '') +
      (forms ? '<div class="section"><h3 class="section-title">Offer details</h3><p class="section-lead">From the offer letter or the portal. Reply-by and deposit dates go into your to-do list and calendar.</p>' + forms + '</div>' : '');
  }

  // ---------------------------------------------------------------- 7. take it with you
  function viewPack() {
    var a = S.a;
    var ics = FC.toICS(S.project, a);
    var head = '<div class="view-head"><div><h2 class="view-title">Take it with you</h2><p class="view-lead">Everything here is made on this device from your plan. Put the calendar on your phone, keep the tracker in your spreadsheet and save the plan file to carry on later.</p></div></div>';
    var rows = [
      '<div class="out main"><h3>Calendar (.ics)</h3><p>' + plural(ics.events, 'event') + ': every deadline at the exact time in your time zone, with alerts a week and a day before, and every task on its day. Opens in Google Calendar, Outlook and Apple Calendar.</p><button type="button" class="btn hi" data-action="dl-ics">Download the calendar</button></div>',
      out('Tracker (.csv)', 'One row per programme: dates in your time and theirs, why that date, fee, references, statement limit, checks and next step.', 'dl-tracker', 'Download'),
      out('To-do list (.csv)', plural(a.tasks.length, 'task') + ' with dates and a Done column, for a spreadsheet.', 'dl-tasks', 'Download'),
      out('Documents (.csv)', 'What each programme asks for, ready to tick off.', 'dl-docs', 'Download'),
      out('Referee emails (.txt)', 'Every referee email and reminder in one file. Single drafts (.eml) are under Referees.', 'dl-letters', 'Download'),
      out('Checklist (Markdown)', 'Departures and the to-do list as tick boxes for Notion, Obsidian or any notes app.', 'copy-md', 'Copy'),
      out('This week, as text', 'What is due in the next seven days, ready to paste into a message or a note.', 'copy-week', 'Copy'),
      out('The pack, printed', 'The board, to-do list, programmes, referees and documents on paper or as a PDF.', 'print', 'Print'),
      out('Plan file (.json)', 'Everything, including your ticks and drafts. Open it here again on any computer.', 'save-plan', 'Save'),
      out('Open a plan file', 'Carry on from a plan you saved before.', 'open-plan', 'Open'),
      out(S.project.isSample ? 'Start a new plan' : 'Look at the sample', S.project.isSample ? 'Clear the sample and start with an empty plan.' : 'Your own plan is kept in this browser and comes back with \u201cBack to your plan\u201d.', S.project.isSample ? 'new-plan' : 'load-sample', S.project.isSample ? 'Start' : 'Show sample')
    ];
    var own = S.project.isSample ? ownPlan() : null;
    if (own) rows.splice(1, 0, out('Back to your plan', 'Your own plan (' + plural(own.programmes.length, 'programme') + ') is kept in this browser while you look at the sample.', 'back-to-own', 'Back to my plan'));
    return head + '<div class="counter">' + rows.join('') + '</div><div class="stub" id="stub" role="status" aria-live="polite"></div>';
  }
  function out(title, text, action, label) { return '<div class="out"><h3>' + esc(title) + '</h3><p>' + esc(text) + '</p><button type="button" class="btn secondary small" data-action="' + action + '">' + esc(label) + '</button></div>'; }

  function finish(html) {
    var st = $('#stub');
    if (!st) { toast(html); return; }
    st.innerHTML = '<span class="punch" aria-hidden="true"></span>' + html;
    st.classList.remove('show'); void st.offsetWidth; st.classList.add('show');
  }

  // ---------------------------------------------------------------- imports
  // Decided on the header row alone, so a referee whose role is "Programme director" stays a referee
  function classifyCsv(text) {
    var rows = FC.parseCSV(text).filter(function (r) { return r.some(function (c) { return String(c).trim(); }); }).slice(0, 6);
    var head = (rows.filter(function (r) { return r.filter(function (c) { return String(c).trim(); }).length >= 3; })[0] || rows[0] || []).join(' | ').toLowerCase();
    var ref = (/\breferees?\b|\brecommenders?\b/.test(head) ? 2 : 0) + (/\be-?mail\b/.test(head) ? 1 : 0) + (/\b(?:relationship|role|kind|type|notice)\b/.test(head) ? 1 : 0) + (/\bname\b/.test(head) ? 1 : 0);
    var track = (/\b(?:university|uni|school|institution|college)\b/.test(head) ? 2 : 0) + (/\b(?:deadline|closing|due)\b/.test(head) ? 2 : 0) + (/\b(?:programme|program|course|degree)\b/.test(head) ? 1 : 0);
    return ref > track ? 'referees' : 'tracker';
  }
  // A statement saved as text: named like one, or written in the first person with no dates
  function looksLikeDraft(name, text) {
    if (/statement|essay|motivation|cover-?letter|letter-of|draft|\bsop\b|personal/i.test(name) && !/programme|program|course|page|msc|deadline/i.test(name)) return true;
    var words = text.split(/\s+/).filter(Boolean);
    if (words.length < 120) return false;
    var firstPerson = words.filter(function (w) { return /^(I|my|me|I'm|I've|I'd)$/.test(w.replace(/[^A-Za-z']/g, '')); }).length;
    return firstPerson / words.length > 0.035 && FC.findDates(text).length === 0;
  }
  function binaryProblem(name, text) {
    if (/^%PDF/.test(text)) return name + ' is a PDF. Open it, select all the text, copy it and paste it into the box.';
    if (/^PK\u0003\u0004/.test(text)) return name + ' is a Word or zip file. Open it and paste the text, or save it as plain text (.txt).';
    if (/\u0000/.test(text.slice(0, 2000))) return name + ' is not a text file, so it could not be read.';
    if (/^\{\\rtf/.test(text)) return name + ' is a rich text file. Save it as plain text (.txt) or paste the text.';
    return null;
  }
  function importFiles(files) {
    var list = Array.prototype.slice.call(files || []);
    if (!list.length) return;
    var pending = list.length, results = [];
    list.forEach(function (f, i) {
      if (f.size > 8 * 1024 * 1024) { results[i] = { name: f.name, error: f.name + ' is over 8 MB, which is too big for a programme page. Save just the page text instead.' }; if (--pending === 0) applyImports(results); return; }
      if (/\.docx$/i.test(f.name)) {
        readDocx(f).then(function (text) { results[i] = { name: f.name, text: text, docx: text }; }, function (err) { results[i] = { name: f.name, error: err.message }; })
          .then(function () { if (--pending === 0) applyImports(results); });
        return;
      }
      var rd = new FileReader();
      rd.onload = function () { results[i] = { name: f.name, text: String(rd.result || '') }; if (--pending === 0) applyImports(results); };
      rd.onerror = function () { results[i] = { name: f.name, error: 'Could not read ' + f.name + '.' }; if (--pending === 0) applyImports(results); };
      rd.readAsText(f);
    });
  }
  function applyImports(results) {
    var plans = results.filter(function (r) { return r.text && /\.json$/i.test(r.name); });
    if (plans.length) { openPlanText(plans[0].text, plans[0].name); return; }
    var startedOwn = false;
    var report = { kind: 'import', read: [], tracker: null, referees: 0, problems: [] };
    var tz = S.project.profile.timeZone || 'Europe/London';
    var asOfLocal = FC.utcToLocal(tz, S.a.asOfMs);
    var added = [];
    results.forEach(function (r) {
      if (r.error) { report.problems.push(r.error); return; }
      var bad = binaryProblem(r.name, r.text);
      if (bad) { report.problems.push(bad); return; }
      if (!r.text.trim()) { report.problems.push(r.name + ' is empty.'); return; }
      // a newer copy of a page already in the plan is a re-read, even of the sample
      var isPage = !r.docx && !/\.(csv|tsv|ics)$/i.test(r.name) && !/^BEGIN:VCALENDAR/.test(r.text.trim());
      if (isPage && S.project.isSample) {
        var probe = FC.readProgramme({ name: r.name, text: r.text }, asOfLocal, { userZone: tz });
        if (S.project.programmes.some(function (q) { return FC.sameProgramme(q, probe); })) { addPage(r.name, r.text, report, asOfLocal, tz, added); return; }
      }
      if (!startedOwn) startedOwn = startOwnPlanIfSample();
      if (/\.ics$/i.test(r.name) || /^BEGIN:VCALENDAR/.test(r.text.trim())) { addBusyFromICS(r.text, r.name, report); return; }
      if (r.docx != null || (/\.(txt|md|markdown|text)$/i.test(r.name) && looksLikeDraft(r.name, r.text))) { report.drafts = (report.drafts || 0) + 1; addDraft(r.name.replace(/\.(docx|txt|md|markdown|text)$/i, ''), r.docx != null ? r.docx : r.text, true); return; }
      if (/\.(csv|tsv)$/i.test(r.name) || (!/\.(html?|mhtml|mht|md|markdown|txt|text)$/i.test(r.name) && FC.parseCSV(r.text).length > 2 && FC.parseCSV(r.text)[0].length > 2)) {
        if (classifyCsv(r.text) === 'referees') {
          var rf = FC.parseReferees(r.text);
          rf.referees.forEach(function (x) { if (!refById(x.id)) S.project.referees.push(x); });
          report.referees += rf.referees.length;
          rf.problems.forEach(function (p) { report.problems.push(r.name + ', line ' + p.line + ': ' + p.reason); });
        } else {
          var tr = FC.importTracker(r.text, asOfLocal, tz);
          var merged = FC.mergeTracker(S.project.programmes, tr.programmes);
          S.project.programmes = merged.programmes;
          added = added.concat(merged.report.added);
          report.tracker = { mapping: tr.mapping, matched: merged.report.matched.length, added: merged.report.added.length, ignored: tr.ignored };
          tr.problems.forEach(function (p) { report.problems.push(r.name + ', line ' + p.line + ': ' + p.reason); });
        }
        return;
      }
      addPage(r.name, r.text, report, asOfLocal, tz, added);
    });
    finishImport(report, added, startedOwn);
  }
  // A .docx is a zip: find word/document.xml and inflate it with the browser's own DecompressionStream.
  function readDocx(file) {
    var fail = function (msg) { return Promise.reject(new Error(msg)); };
    if (!file.arrayBuffer) return fail(file.name + ': this browser cannot open Word files. Save it as plain text (.txt) or paste the text.');
    return file.arrayBuffer().then(function (buf) {
      var v = new DataView(buf), n = buf.byteLength, eocd = -1;
      for (var i = n - 22; i >= Math.max(0, n - 70000); i--) if (v.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
      if (eocd < 0) return fail(file.name + ' is not a Word document that can be read. Save it as .txt or paste the text.');
      var count = v.getUint16(eocd + 10, true), off = v.getUint32(eocd + 16, true);
      for (var k = 0; k < count && off + 46 <= n; k++) {
        if (v.getUint32(off, true) !== 0x02014b50) break;
        var method = v.getUint16(off + 10, true), csize = v.getUint32(off + 20, true);
        var nlen = v.getUint16(off + 28, true), xlen = v.getUint16(off + 30, true), clen = v.getUint16(off + 32, true), local = v.getUint32(off + 42, true);
        var name = new TextDecoder().decode(new Uint8Array(buf, off + 46, nlen));
        if (name === 'word/document.xml') {
          var start = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true);
          var data = new Uint8Array(buf, start, csize);
          var xml;
          if (method === 0) xml = Promise.resolve(data);
          else if (method === 8 && typeof DecompressionStream !== 'undefined') xml = new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer().then(function (b) { return new Uint8Array(b); });
          else return fail(file.name + ': this browser cannot unpack Word files. Save it as plain text (.txt) or paste the text.');
          return xml.then(function (bytes) { return FC.docxXmlToText(new TextDecoder('utf-8').decode(bytes)); });
        }
        off += 46 + nlen + xlen + clen;
      }
      return fail(file.name + ' has no document text inside. If it is a Word file, save it again as .docx or .txt.');
    });
  }
  function addBusyFromICS(text, name, report) {
    var b = FC.busyFromICS(text, S.project.profile.timeZone || 'Europe/London');
    var busy = S.project.profile.busy = S.project.profile.busy || [];
    var added = 0;
    // skip a period already covered by one you have (same rule in the companion)
    b.periods.forEach(function (p) { if (!busy.some(function (x) { return x.from <= p.from && x.to >= p.to; })) { busy.push(p); added++; } });
    if (report) report.busy = (report.busy || 0) + added;
    if (!b.periods.length && report) report.problems.push(name + ' has no events with dates in it.');
    return { added: added, info: b };
  }
  function addPage(name, text, report, asOfLocal, tz, added) {
    var p = FC.readProgramme({ name: name, text: text }, asOfLocal, { userZone: tz });
    var existing = byId(p.id) || S.project.programmes.filter(function (q) { return FC.sameProgramme(q, p); })[0];
    if (existing) {
      var r = FC.applyReread(existing, p, S.a.today);
      S.project.programmes[S.project.programmes.indexOf(existing)] = r.programme;
      report.reread = (report.reread || []).concat([{ institution: existing.institution, changes: r.changes.map(function (c) { return c.text; }) }]);
      added.push(existing.id);
      return;
    }
    S.project.programmes.push(p);
    added.push(p.id);
    report.read.push({ name: name, institution: p.institution, dates: p.dates.filter(function (d) { return d.include; }).length });
    (p.warnings || []).forEach(function (w) { report.problems.push(p.institution + ': ' + w); });
  }
  function finishImport(report, added, startedOwn) {
    S.report = report;
    if (added.length) { S.sel = added[0]; S.newIds = added.slice(); S.openSel = true; }
    S.animateBoard = true;
    render();
    if (startedOwn) toast((S.backToOwn ? 'Added to your own plan.' : 'Started your own plan.') + ' The sample is still there under Take it with you.<br><button type="button" class="btn-link" data-action="undo">Undo</button>', 7000);
    else if (added.length || report.referees || report.drafts || report.busy) toast('Added ' + [added.length ? plural(added.length, 'programme') : '', report.referees ? plural(report.referees, 'referee') : '', report.drafts ? plural(report.drafts, 'draft') : '', report.busy ? plural(report.busy, 'busy period') : ''].filter(Boolean).join(', ') + '.');
    else if (report.problems.length) toast('Nothing new was added. See the notes under the drop zone.');
    S.backToOwn = false;
    if (S.tab !== 'programmes') switchTab('programmes', { noScroll: true });
  }
  function openPlanText(text, name) {
    try {
      var p = FC.loadProject(text);
      storeSet(BACKUP_KEY, S.project);
      S.project = p; S.sel = null; S.report = null; S.animateBoard = true;
      render();
      toast('Opened ' + esc(name || 'your plan') + ': ' + plural(p.programmes.length, 'programme') + '. <button type="button" class="btn-link" data-action="undo">Undo</button>', 7000);
    } catch (e) { toast(esc(e.message)); }
  }

  // ---------------------------------------------------------------- editing
  function setPath(obj, path, value) {
    var parts = path.split('.');
    var o = obj;
    for (var i = 0; i < parts.length - 1; i++) {
      if (o[parts[i]] == null || typeof o[parts[i]] !== 'object') o[parts[i]] = /^\d+$/.test(parts[i + 1]) ? [] : {};
      o = o[parts[i]];
    }
    o[parts[parts.length - 1]] = value;
  }
  function valueOf(el) {
    var t = el.getAttribute('data-type');
    if (t === 'bool') return !!el.checked;
    if (t === 'number') { if (el.value === '') return ''; var n = parseFloat(el.value); return isNaN(n) ? '' : n; }
    return el.value;
  }
  function onChange(e) {
    var el = e.target;
    holdFor(el);
    if (el.id === 'file-any') { importFiles(el.files); el.value = ''; return; }
    if (el.id === 'file-plan') { var f = el.files[0]; if (f) { var rd = new FileReader(); rd.onload = function () { openPlanText(String(rd.result), f.name); }; rd.readAsText(f); } el.value = ''; return; }
    if (el.id === 'file-draft') { addDraftFiles(el.files); el.value = ''; return; }
    if (el.id === 'file-ics') {
      var fi = el.files[0];
      if (fi) { var ri = new FileReader(); ri.onload = function () { var r = addBusyFromICS(String(ri.result || ''), fi.name, null); S.openProfile = true; render(); toast(r.added ? 'Added ' + plural(r.added, 'busy period') + ' from ' + plural(r.info.used, r.info.examsOnly ? 'exam' : 'event') + ' in ' + esc(fi.name) + '.' : 'No new busy periods found in ' + esc(fi.name) + '.'); }; ri.readAsText(fi); }
      el.value = ''; return;
    }
    var bind = el.getAttribute('data-bind');
    if (bind === 'asOfMode') {
      if (el.value === 'now') S.project.asOf = null;
      else { var l = FC.utcToLocal(S.project.profile.timeZone || 'Europe/London', Date.now()); S.project.asOf = FC.isoDate(l.y, l.m, l.d) + 'T' + ('0' + l.h).slice(-2) + ':' + ('0' + l.mi).slice(-2); }
      render(); return;
    }
    if (bind) {
      var v = valueOf(el);
      if (typeof v === 'number' && el.min !== '' && el.max !== '' && (v < +el.min || v > +el.max)) { toast(esc(el.closest('label') ? el.closest('label').textContent.trim() : 'That value') + ' must be between ' + el.min + ' and ' + el.max + '.'); el.value = ''; v = ''; }
      setPath(S.project, bind, v); if (/^profile\./.test(bind) && el.closest('#you')) S.openProfile = true;
      // details typed while looking at the sample go with you into your own plan
      if (/^profile\./.test(bind) && S.project.isSample) S.profileTouched = true;
      render(); return;
    }
    if (el.hasAttribute('data-task')) { var id = el.getAttribute('data-task'); if (el.checked) S.project.done[id] = true; else delete S.project.done[id]; render(); return; }
    if (el.hasAttribute('data-have')) { S.project.have = S.project.have || {}; S.project.have[el.getAttribute('data-have')] = el.checked; render(); return; }
    if (el.hasAttribute('data-assign')) {
      var pid = el.getAttribute('data-assign'), rid = el.getAttribute('data-ref');
      var it = itemOf(pid);
      var cur = (S.project.assignments[pid] || it.refIds).slice();
      if (el.checked && cur.indexOf(rid) < 0) cur.push(rid);
      if (!el.checked) cur = cur.filter(function (x) { return x !== rid; });
      S.project.assignments[pid] = cur;
      render(); return;
    }
    if (el.hasAttribute('data-draft-assign')) {
      var d = draftById(el.getAttribute('data-draft-assign'));
      S.folds['assign-' + el.getAttribute('data-draft-assign')] = true;   // stay open while programmes are being ticked
      var pp = el.getAttribute('data-prog');
      d.programmeIds = (d.programmeIds || []).filter(function (x) { return x !== pp; });
      if (el.checked) d.programmeIds.push(pp);
      render(); return;
    }
    if (el.hasAttribute('data-draft')) { var dd = draftById(el.getAttribute('data-draft')); dd.text = el.value; render(); return; }
    if (el.hasAttribute('data-ref') && el.hasAttribute('data-field')) {
      var r = refById(el.getAttribute('data-ref'));
      if (r) { r[el.getAttribute('data-field')] = valueOf(el); render(); }
      return;
    }
    if (el.hasAttribute('data-prog') && el.hasAttribute('data-field')) { editProgramme(el); return; }
  }
  function editProgramme(el) {
    var p = byId(el.getAttribute('data-prog'));
    if (!p) return;
    var field = el.getAttribute('data-field'), v = valueOf(el);
    var dateId = el.getAttribute('data-date');
    if (dateId) {
      var d = p.dates.filter(function (x) { return x.id === dateId; })[0];
      if (!d) return;
      if (field === 'time' && v === '') v = null;
      if (field === 'date' && !/^\d{4}-\d{2}-\d{2}$/.test(v)) { toast('That date could not be read: use the date picker.'); render(); return; }
      d[field] = v;
      if (field === 'zone') d.zoneSource = 'stated';
      if (field === 'category') { d.funding = v === 'funding'; d.fundingKind = v === 'funding' ? 'application' : null; }
      d.yearGuessed = false; d.ambiguous = false;
    } else if (/^references\./.test(field)) {
      p.references = p.references || { count: 2, academic: 0, professional: 0, method: 'portal', due: null, snippet: '' };
      p.references[field.split('.')[1]] = v;
      p.references.none = p.references.count === 0;
    } else if (/^doc\./.test(field)) {
      var k = field.split('.')[1];
      if (!v) delete p.documents[k];
      else { p.documents[k] = p.documents[k] || { status: v, notes: [], limit: null, snippet: 'Set by you' }; p.documents[k].status = v; }
    } else if (field === 'statementMax' || field === 'statementUnit') {
      p.documents.statement = p.documents.statement || { status: 'required', notes: [], limit: null, snippet: 'Set by you' };
      var st = p.documents.statement;
      var lim = st.limit || { min: null, max: null, unit: st.unitPref === 'characters-nospace' ? 'characters' : st.unitPref || 'words', spaces: st.unitPref === 'characters' ? true : st.unitPref === 'characters-nospace' ? false : null };
      if (field === 'statementMax') lim.max = v === '' ? null : v;
      else { st.unitPref = v; lim.unit = v === 'characters-nospace' ? 'characters' : v; lim.spaces = v === 'characters' ? true : v === 'characters-nospace' ? false : null; }
      st.limit = lim.max == null ? null : lim;
    } else if (/^offer\./.test(field) || field === 'offerCurrency') {
      p.offer = p.offer || {};
      if (field === 'offerCurrency') { ['tuition', 'scholarship', 'deposit'].forEach(function (k) { if (p.offer[k]) p.offer[k].currency = v; }); p.offer.currency = v; }
      else {
        if (field === 'offer.tuition.amount' || field === 'offer.scholarship.amount' || field === 'offer.deposit.amount') {
          var part = field.split('.')[1];
          p.offer[part] = p.offer[part] || { amount: null, currency: p.offer.currency || ((p.fees && p.fees.tuition && p.fees.tuition[0]) ? p.fees.tuition[0].currency : 'GBP') };
        }
        setPath(p, field, v === '' ? null : v);
      }
    } else if (field === 'status') {
      p.status = v;
      if (AFTER.indexOf(v) >= 0 && !p.submittedOn) p.submittedOn = S.a.today;
      if ((v === 'offer' || v === 'accepted') && !p.offer) p.offer = { received: S.a.today };
      if (v === 'offer') toast('Offer noted: add its reply-by date under Arrivals.');
    } else if (field === 'prompts') {
      p.prompts = v.split(/\n+/).map(function (x) { return x.trim(); }).filter(Boolean);
      p.topics = topicsFor(p.prompts);
    } else {
      p[field] = v;
    }
    p.warnings = FC.programmeWarnings(p);
    render();
  }
  function topicsFor(prompts) { var text = prompts.join(' '); return FC.TOPICS.filter(function (t) { return t.re.test(text); }).map(function (t) { return t.key; }); }
  function draftById(id) { return (S.project.drafts || []).filter(function (d) { return d.id === id; })[0]; }
  function addDraftFiles(files) {
    var list = Array.prototype.slice.call(files || []);
    list.forEach(function (f) {
      if (/\.docx$/i.test(f.name)) { readDocx(f).then(function (text) { addDraft(f.name.replace(/\.docx$/i, ''), text); }, function (err) { toast(esc(err.message)); }); return; }
      var rd = new FileReader();
      rd.onload = function () {
        var text = String(rd.result || '');
        var bad = binaryProblem(f.name, text);
        if (bad) { toast(esc(bad)); return; }
        addDraft(f.name.replace(/\.[a-z]+$/i, ''), text);
      };
      rd.readAsText(f);
    });
  }
  function addDraft(name, text, quiet) {
    if (!text.trim()) { toast('Paste the text of your draft first.'); return; }
    var guess = FC.guessDraftProgrammes(name, text, S.project.programmes);
    var d = { id: 'd' + FC.hash(name + '|' + text.slice(0, 200) + '|' + Date.now()), name: name || 'Draft', text: text, programmeIds: guess };
    S.project.drafts.push(d);
    if (quiet) return;
    render();
    toast('Added ' + esc(d.name) + (guess.length ? ' and linked it to ' + esc(guess.map(function (g) { return shortInst(byId(g)); }).join(' and ')) + '. Change this with the buttons above the draft.' : '. Tick the programmes it is for.'));
  }

  // ---------------------------------------------------------------- actions
  var actions = {
    'go-bring': function () { switchTab('programmes', { noScroll: true }); var b = $('#bring'); if (b) { b.scrollIntoView({ behavior: motionOK ? 'smooth' : 'auto', block: 'start' }); setTimeout(function () { var d = $('#drop'); if (d) d.focus({ preventScroll: true }); }, motionOK ? 400 : 0); } },
    'open-you': function () { S.openProfile = true; render(); var y = $('#you'); if (y) { y.scrollIntoView({ behavior: motionOK ? 'smooth' : 'auto', block: 'start' }); $('#pf-name').focus({ preventScroll: true }); } },
    'pick-files': function () { $('#file-any').click(); },
    'open-bring': function () { S.bringOpen = true; render(); var b = $('#paste-box'); if (b) b.focus(); },
    'open-plan': function () { $('#file-plan').click(); },
    'save-plan': function () {
      var name = (S.project.isSample ? 'final-call-sample' : 'final-call-plan') + '.json';
      if (download(name, FC.serialise(S.project), 'application/json')) finish('Saved <strong>' + name + '</strong>. Open it here again (Open a plan) on any computer to carry on.');
    },
    'template': function () { download('final-call-tracker-template.csv', 'University,Programme,Deadline,Time,Time zone,Status,Application fee,Link,Notes\r\nExample University,MSc Example,15/01/2027,12:00,UK time,Not started,£0,https://www.example.ac.uk/apply,\r\n', 'text/csv'); },
    'ref-template': function () { download('final-call-referees-template.csv', 'Name,Role,Type,Email,Time zone,Notice (days)\r\nDr A. Example,Dissertation supervisor,Academic,a.example@example.ac.uk,Europe/London,28\r\n', 'text/csv'); },
    'read-paste': function () {
      var t = $('#paste-box').value;
      if (!t.trim()) { toast('Paste the text of a programme page first.'); $('#paste-box').focus(); return; }
      var csvish = FC.parseCSV(t);
      var name = 'Pasted page';
      $('#paste-box').value = '';
      applyImports([{ name: csvish.length > 2 && csvish[0].length > 2 && /university|programme|course|deadline/i.test(csvish[0].join(' ')) ? 'pasted.csv' : name + '.txt', text: t }]);
    },
    'add-manual': function () {
      startOwnPlanIfSample();
      var tz = S.project.profile.timeZone || 'Europe/London';
      var p = FC.newManualProgramme({ title: 'New programme', institution: 'University name', seed: Date.now() }, FC.utcToLocal(tz, Date.now()), tz);
      S.project.programmes.push(p);
      S.sel = p.id; S.newIds = [p.id]; S.openSel = true;
      S.typedIn = p.id; S.folds['names-' + p.id] = true;
      render();
      var f = document.getElementById('pe-title-' + p.id);
      if (f) { f.closest('.detail').scrollIntoView({ block: 'start' }); f.focus({ preventScroll: true }); f.select(); }
    },
    'recheck': function (el) {
      var p = byId(el.getAttribute('data-prog'));
      var t = $('#recheck-' + p.id).value;
      if (!t.trim()) { toast('Paste the page as it is now first.'); return; }
      var tz = S.project.profile.timeZone || 'Europe/London';
      var fresh = FC.readProgramme({ name: p.source ? p.source.name : 'Pasted page', text: t }, FC.utcToLocal(tz, S.a.asOfMs), { userZone: tz });
      if (!FC.sameProgramme(p, fresh) && FC.similarity(p.institution, fresh.institution) < 0.5) { toast('That page looks like ' + esc(fresh.institution || 'a different programme') + ', not ' + esc(p.institution) + '. Nothing was changed.'); return; }
      var r = FC.applyReread(p, fresh, S.a.today);
      S.project.programmes[S.project.programmes.indexOf(p)] = r.programme;
      S.openRecheck = p.id;
      render();
      toast(r.changes.length ? plural(r.changes.length, 'change') + ' found and applied: see the list under the page box.' : 'Nothing has changed since you last read this page.');
    },
    'add-date': function (el) {
      var p = byId(el.getAttribute('data-prog'));
      var l = FC.utcToLocal(S.a.zone, S.a.asOfMs + 30 * 86400000);
      p.dates.push({ id: 'u' + FC.hash(p.id + Date.now()), date: FC.isoDate(l.y, l.m, l.d), time: '23:59', timeNote: '', zone: p.zone, zoneSource: 'stated', category: 'deadline', round: null, funding: false, fundingKind: null, audience: 'all', snippet: 'Added by you', yearGuessed: false, ambiguous: false, include: true, derived: false, note: '' });
      p.warnings = FC.programmeWarnings(p);
      render();
      var f = document.getElementById('dt-date-' + p.dates[p.dates.length - 1].id);
      if (f) f.focus();
    },
    'remove-prog': function (el) {
      var id = el.getAttribute('data-prog');
      storeSet(BACKUP_KEY, S.project);
      S.project.programmes = S.project.programmes.filter(function (p) { return p.id !== id; });
      S.project.drafts.forEach(function (d) { d.programmeIds = (d.programmeIds || []).filter(function (x) { return x !== id; }); });
      delete S.project.assignments[id];
      S.removed = id;
      S.sel = null; render();
      showDetail();
      toast('Removed. <button type="button" class="btn-link" data-action="undo">Undo</button>', 6000);
    },
    'add-ref': function () {
      var r = { id: 'r' + FC.hash('new|' + Date.now()), name: 'New referee', role: '', kind: 'academic', email: '', timeZone: S.project.profile.timeZone || 'Europe/London', leadDays: 21 };
      S.project.referees.push(r); render();
      var f = document.getElementById('r-name-' + r.id); if (f) { f.focus(); f.select(); }
    },
    'remove-ref': function (el) { var id = el.getAttribute('data-ref'); S.project.referees = S.project.referees.filter(function (r) { return r.id !== id; }); Object.keys(S.project.assignments).forEach(function (k) { S.project.assignments[k] = S.project.assignments[k].filter(function (x) { return x !== id; }); }); render(); },
    'read-refs': function () {
      var rf = FC.parseReferees($('#ref-paste').value);
      if (rf.referees.length) $('#ref-paste').value = '';
      rf.referees.forEach(function (x) { if (!refById(x.id)) S.project.referees.push(x); });
      render();
      toast(rf.referees.length ? 'Added ' + plural(rf.referees.length, 'referee') + '. Check whether each is academic or professional.' : 'No referees found in that text.');
    },
    'auto-assign': function () { S.project.assignments = {}; render(); toast('Shared out again to meet each programme’s rules.'); },
    'copy-letter': function (el) { var l = letterFor(el.getAttribute('data-ref')); copyText('Subject: ' + l.subject + '\n\n' + l.body, 'the email'); },
    'eml-letter': function (el) {
      var r = refById(el.getAttribute('data-ref')), l = letterFor(r.id);
      var name = 'reference-request-' + r.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') + '.eml';
      if (download(name, FC.toEML({ name: r.name, email: r.email }, l.subject, l.body), 'message/rfc822')) toast('Saved ' + esc(name) + '. Open it to get a ready-made draft in Outlook or Apple Mail, then attach your CV.');
    },
    'copy-chase-decision': function (el) { var it = itemOf(el.getAttribute('data-prog')); var m = FC.decisionChaseEmail(it.p, it.arrival, S.project.profile); copyText('Subject: ' + m.subject + '\n\n' + m.body, 'the email'); },
    'copy-chase': function (el) { var l = letterFor(el.getAttribute('data-ref')); var c = l.chases[+el.getAttribute('data-i')]; copyText('Subject: ' + c.subject + '\n\n' + c.body, 'the reminder'); },
    'save-cut': function (el) {
      var d = draftById(el.getAttribute('data-draft')), p = byId(el.getAttribute('data-prog'));
      var t = FC.tailorPlan(d.text, p, S.project.programmes);
      var nd = { id: 'd' + FC.hash(d.id + p.id + Date.now()), name: d.name + ' (cut for ' + shortInst(p) + ')', text: t.shortened, programmeIds: [p.id] };
      S.project.drafts.push(nd);
      d.programmeIds = (d.programmeIds || []).filter(function (x) { return x !== p.id; });
      render();
      toast('Saved ' + esc(nd.name) + ': ' + t.after.toLocaleString('en-GB') + ' ' + esc(t.unit) + '. Rewrite the paragraphs marked Rewrite, then check it again here.');
    },
    'copy-cut': function (el) { var d = draftById(el.getAttribute('data-draft')), p = byId(el.getAttribute('data-prog')); copyText(FC.tailorPlan(d.text, p, S.project.programmes).shortened, 'the shortened draft'); },
    'add-draft': function () {
      var name = $('#new-draft-name').value.trim() || 'Draft ' + (S.project.drafts.length + 1), text = $('#new-draft-text').value;
      if (text.trim()) $('#new-draft-name').value = $('#new-draft-text').value = '';
      addDraft(name, text);
    },
    'pick-draft-file': function () { var inp = $('#file-draft'); if (!inp) { inp = document.createElement('input'); inp.type = 'file'; inp.id = 'file-draft'; inp.accept = '.txt,.md,.text,.markdown,.docx'; inp.multiple = true; inp.hidden = true; document.body.appendChild(inp); } inp.click(); },
    'remove-draft': function (el) { var id = el.getAttribute('data-draft'); S.project.drafts = S.project.drafts.filter(function (d) { return d.id !== id; }); render(); },
    'add-busy': function () { S.project.profile.busy = S.project.profile.busy || []; var l = FC.utcToLocal(S.a.zone, S.a.asOfMs); S.project.profile.busy.push({ from: FC.isoDate(l.y, l.m, l.d), to: FC.isoDate(l.y, l.m, l.d), label: 'Exams' }); S.openProfile = true; render(); },
    'pick-ics': function () {
      var inp = $('#file-ics');
      if (!inp) { inp = document.createElement('input'); inp.type = 'file'; inp.id = 'file-ics'; inp.accept = '.ics,text/calendar'; inp.hidden = true; document.body.appendChild(inp); }
      inp.click();
    },
    'remove-busy': function (el) { S.project.profile.busy.splice(+el.getAttribute('data-i'), 1); S.openProfile = true; render(); },
    'toggle-tasks': function () { S.showAllTasks = !S.showAllTasks; render(); },
    'copy-week': function () { copyText(FC.weekDigest(S.project, S.a, 7), 'this week'); },
    'copy-md': function () { copyText(FC.packMarkdown(S.project, S.a), 'the checklist'); finish('Copied the checklist: ' + plural(S.a.tasks.length, 'task') + ' as tick boxes. Paste it into Notion, Obsidian or any notes app.'); },
    'dl-ics': function () {
      var ics = FC.toICS(S.project, S.a);
      if (download('applications.ics', ics.text, 'text/calendar')) finish('Saved <strong>applications.ics</strong> with ' + plural(ics.events, 'event') + '. Open it on your phone or import it: in Google Calendar, Settings, then Import and export.');
    },
    'dl-tracker': function () { if (download('applications-tracker.csv', FC.trackerCSV(S.project, S.a), 'text/csv')) finish('Saved <strong>applications-tracker.csv</strong>: ' + plural(S.a.items.length, 'programme') + ', earliest first. It opens in Excel, Numbers or Google Sheets.'); },
    'dl-tasks': function () { if (download('applications-to-do.csv', FC.tasksCSV(S.project, S.a), 'text/csv')) finish('Saved <strong>applications-to-do.csv</strong>: ' + plural(S.a.tasks.length, 'task') + ' with a Done column.'); },
    'dl-docs': function () { if (download('applications-documents.csv', FC.documentsCSV(S.project, S.a), 'text/csv')) finish('Saved <strong>applications-documents.csv</strong>.'); },
    'dl-letters': function () {
      var letters = FC.refereeLetters(S.a, S.project.profile).filter(function (l) { return l.subject; });
      var text = letters.map(function (l) { var r = refById(l.refereeId); return '==== ' + r.name + (r.email ? ' <' + r.email + '>' : '') + ' ====\nSubject: ' + l.subject + '\n\n' + l.body + '\n\n-- Reminders --\n' + l.chases.map(function (c) { return '[' + c.day + '] Subject: ' + c.subject + '\n' + c.body; }).join('\n\n'); }).join('\n\n\n');
      if (download('referee-emails.txt', text, 'text/plain')) finish('Saved <strong>referee-emails.txt</strong>: ' + plural(letters.length, 'email') + ' and their reminders.');
    },
    'print': function () { try { window.print(); } catch (e) { toast('Printing is blocked here. Open the app on its own and try again.'); } },
    'new-plan': function () { if (!S.project.isSample && S.project.programmes.length) storeSet(OWN_KEY, S.project); storeSet(BACKUP_KEY, S.project); S.project = FC.newProject(); S.sel = null; S.report = null; render(); switchTab('programmes'); toast('Started an empty plan. <button type="button" class="btn-link" data-action="undo">Undo</button>', 7000); },
    'back-to-own': function () { var o = ownPlan(); if (!o) { toast('No plan of your own is saved in this browser.'); return; } S.project = FC.loadProject(JSON.stringify(o)); S.sel = null; S.animateBoard = true; render(); switchTab('departures'); toast('Back to your plan: ' + plural(S.project.programmes.length, 'programme') + '.'); },
    'load-sample': function () { if (!S.project.isSample && S.project.programmes.length) storeSet(OWN_KEY, S.project); storeSet(BACKUP_KEY, S.project); S.project = sampleProject(); S.sel = null; S.animateBoard = true; render(); switchTab('departures'); toast('Showing the sample. <button type="button" class="btn-link" data-action="undo">Back to your plan</button>', 8000); },
    'undo': function () { var b = storeGet(BACKUP_KEY); if (!b) { toast('Nothing to undo.'); return; } storeSet(BACKUP_KEY, S.project); S.project = FC.loadProject(JSON.stringify(b)); S.sel = S.removed || null; S.removed = null; S.animateBoard = true; render(); toast('Done: back as it was.'); }
  };
  function letterFor(rid) { return FC.refereeLetters(S.a, S.project.profile).filter(function (l) { return l.refereeId === rid; })[0]; }

  function onClick(e) {
    var tab = e.target.closest('[data-tab]');
    if (e.target.closest('[data-tab], [data-action], [data-open], [data-select]')) { hold = false; setTimeout(release, 0); }
    if (tab) { switchTab(tab.getAttribute('data-tab')); return; }
    var act = e.target.closest('[data-action]');
    if (act) {
      var name = act.getAttribute('data-action');
      if (actions[name]) { e.preventDefault(); actions[name](act); }
      return;
    }
    var row = e.target.closest('[data-open]');
    if (row) { openProgramme(row.getAttribute('data-open')); return; }
    var sel = e.target.closest('[data-select]');
    if (sel) { S.sel = sel.getAttribute('data-select'); S.openSel = true; render(); var d = $('.detail'); if (d && window.innerWidth < 900) d.scrollIntoView({ behavior: motionOK ? 'smooth' : 'auto', block: 'start' }); }
  }
  function openProgramme(id) {
    S.sel = id; S.openSel = true;
    render();
    switchTab('programmes', { noScroll: true });
    showDetail();
  }
  function showDetail() {
    var d = $('.detail');
    if (d) { d.scrollIntoView({ behavior: motionOK ? 'smooth' : 'auto', block: 'start' }); var h = $('#dt-title'); if (h) { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); } }
  }
  function onKey(e) {
    var t = e.target;
    if (e.key === 'Tab') { tabbing = true; setTimeout(function () { tabbing = false; }, 0); }
    else if (e.key === 'Enter') { if (hold) release(); }
    else if (/^(date|time)$/.test(t.type)) typedIn = t;
    if ((e.key === 'Enter' || e.key === ' ') && t.hasAttribute && t.hasAttribute('data-open')) { e.preventDefault(); openProgramme(t.getAttribute('data-open')); return; }
    if (t.getAttribute && t.getAttribute('role') === 'tab' && (e.key === 'ArrowRight' || e.key === 'ArrowLeft' || e.key === 'Home' || e.key === 'End')) {
      e.preventDefault();
      var keys = TABS.map(function (x) { return x.key; });
      var i = keys.indexOf(S.tab);
      i = e.key === 'Home' ? 0 : e.key === 'End' ? keys.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + keys.length) % keys.length;
      switchTab(keys[i], { noScroll: true });
      $('#tab-' + keys[i]).focus();
    }
  }
  function onInput(e) {
    var el = e.target;
    if (el.hasAttribute && el.hasAttribute('data-draft')) {
      var c = $('#count-' + el.getAttribute('data-draft'));
      if (c) c.textContent = FC.countWords(el.value).toLocaleString('en-GB') + ' words · ' + FC.countChars(el.value, true).toLocaleString('en-GB') + ' characters';
    }
  }

  // drag and drop anywhere on the Programmes view's drop zone (and the whole page as a fallback)
  function setupDrop() {
    var depth = 0;
    document.addEventListener('dragenter', function (e) { if (!hasFiles(e)) return; depth++; var d = $('#drop'); if (d) d.classList.add('over'); });
    document.addEventListener('dragleave', function () { depth = Math.max(0, depth - 1); if (!depth) { var d = $('#drop'); if (d) d.classList.remove('over'); } });
    document.addEventListener('dragover', function (e) { if (hasFiles(e)) e.preventDefault(); });
    document.addEventListener('drop', function (e) {
      if (!hasFiles(e)) return;
      e.preventDefault(); depth = 0;
      var d = $('#drop'); if (d) d.classList.remove('over');
      if (e.target.closest && e.target.closest('.draft, #view-statements')) addDraftFiles(e.dataTransfer.files);
      else importFiles(e.dataTransfer.files);
    });
  }
  function hasFiles(e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0; }

  // ---------------------------------------------------------------- motion
  function setupMotion() {
    // the pen strokes on the first screen draw themselves once; later renders show them finished
    setTimeout(function () { document.documentElement.classList.add('drawn'); }, motionOK ? 2200 : 0);
  }
  var revealObserver = null;
  function observeReveals() {
    if (!motionOK || !('IntersectionObserver' in window)) return;
    if (!revealObserver) revealObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('reveal'); revealObserver.unobserve(en.target); } });
    }, { rootMargin: '0px 0px -8% 0px' });
    $$('.view .section').forEach(function (el) {
      if (el.dataset.seen) return;
      el.dataset.seen = '1';
      var r = el.getBoundingClientRect();
      if (r.top > window.innerHeight) revealObserver.observe(el);
    });
  }

  var resizeTimer = null;
  function onResize() { clearTimeout(resizeTimer); resizeTimer = setTimeout(function () { drawWeeks(); drawLimits(); }, 120); }

  // ---------------------------------------------------------------- start
  function start() {
    var saved = storeGet(STORE_KEY);
    if (saved && Array.isArray(saved.programmes)) {
      try { S.project = FC.loadProject(JSON.stringify(saved)); } catch (e) { S.project = null; }
    }
    if (!S.project) S.project = sampleProject();
    document.addEventListener('click', onClick);
    document.addEventListener('change', onChange);
    document.addEventListener('input', onInput);
    document.addEventListener('keydown', onKey);
    document.addEventListener('toggle', function (e) { var k = e.target.getAttribute && e.target.getAttribute('data-fold'); if (k) S.folds[k] = e.target.open; if (e.target.id === 'todo-later') S.openLater = e.target.open; if (e.target.id === 'you') S.openProfile = e.target.open; }, true);
    document.addEventListener('pointerdown', function (e) { pressing = e.target; }, true);
    ['pointerup', 'pointercancel'].forEach(function (n) {
      document.addEventListener(n, function (e) { pressing = null; if (hold && !(e.target.closest && e.target.closest('select'))) setTimeout(release, 60); }, true);
    });
    document.addEventListener('focusout', function () { typedIn = null; if (hold && !pressing) setTimeout(release, 0); });
    window.addEventListener('resize', onResize);
    // the printed pack always includes the week after, folded or not
    window.addEventListener('beforeprint', function () { var d = $('#todo-later'); if (d && !d.open) { d.open = true; d.setAttribute('data-shut', ''); } });
    window.addEventListener('afterprint', function () { var d = $('#todo-later[data-shut]'); if (d) { d.open = false; d.removeAttribute('data-shut'); } });
    setupDrop();
    var strip = $('#tablist');
    var edge = function () { strip.classList.toggle('at-end', strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 4); };
    strip.addEventListener('scroll', edge, { passive: true });
    window.addEventListener('resize', edge);
    render();
    edge();
    setupMotion();
  }
  window.FinalCallUI = { state: S, render: render, switchTab: switchTab, importText: function (name, text) { applyImports([{ name: name, text: text }]); } };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
