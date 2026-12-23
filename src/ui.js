/* Fair hearing: the interface. Everything the model computes is in FH (src/model.js). */
(function () {
  'use strict';
  var FH = window.FH;
  var STORE_KEY = 'fair-hearing-project-v1';

  // ------------------------------------------------------------------
  // Small helpers
  // ------------------------------------------------------------------
  // The palette, for charts drawn in code: pine and snow, with lingonberry for what needs a look.
  var C = { ink: '#12241f', ink2: '#33463f', muted: '#55665f', grey: '#8fa19a', rule: '#dce6e3', ruleStrong: '#b4c5bf', sage: '#5f9482', sageInk: '#1d5445', sageSoft: '#b9d3ca', wash: '#edf4f2', paper: '#ffffff', berry: '#b0263f' };
  function reducedMotion() { try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return false; } }
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  var clock = FH.fmtClock, fmt1 = FH.fmt1, plural = FH.plural, listText = FH.listText;
  var store = {
    get: function (k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { window.localStorage.setItem(k, v); return true; } catch (e) { return false; } },
    del: function (k) { try { window.localStorage.removeItem(k); } catch (e) { /* storage unavailable */ } }
  };
  function toast(msg) {
    var t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(function () { t.classList.remove('show'); }, 2800);
  }
  function download(name, text, type) {
    // a byte order mark lets Excel read accents and curly apostrophes in a CSV correctly
    if (type === 'text/csv' && text.charCodeAt(0) !== 0xFEFF) text = '\uFEFF' + text;
    var blob = new Blob([text], { type: (type || 'text/plain') + ';charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = name; a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1500);
    toast('Downloaded ' + name);
  }
  function copyText(text, what) {
    function fallback() {
      var ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      toast(ok ? 'Copied ' + what : 'Could not copy: select the text and copy it by hand');
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast('Copied ' + what); }, fallback);
    } else fallback();
  }
  function slug(s) { return FH.key(s).replace(/ /g, '-') || 'file'; }
  function byId(list) { var m = {}; list.forEach(function (x) { m[x.id] = x; }); return m; }

  // Read a dropped or chosen file as text: UTF-8, UTF-16 (Excel "Unicode text") or Windows-1252.
  function readFile(file, done) {
    var name = file.name || 'file';
    if (/\.(xlsx|xlsm|xls|numbers|ods|pdf|docx?)$/i.test(name)) {
      done(null, name + ' is a ' + name.split('.').pop().toUpperCase() + ' file. Save or export it as CSV first (in Excel or Sheets: File, then Save as or Download, then CSV), then drop the CSV here.');
      return;
    }
    var fr = new FileReader();
    fr.onerror = function () { done(null, 'Could not read ' + name + '.'); };
    fr.onload = function () {
      var bytes = new Uint8Array(fr.result);
      var text;
      try {
        if (bytes[0] === 0xFF && bytes[1] === 0xFE) text = new TextDecoder('utf-16le').decode(bytes.subarray(2));
        else if (bytes[0] === 0xFE && bytes[1] === 0xFF) text = new TextDecoder('utf-16be').decode(bytes.subarray(2));
        else {
          try { text = new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
          catch (e) { text = new TextDecoder('windows-1252').decode(bytes); }
        }
      } catch (e) { done(null, 'Could not read ' + name + ' as text.'); return; }
      if (bytes[0] === 0x50 && bytes[1] === 0x4B) { done(null, name + ' looks like a spreadsheet workbook, not a CSV. Save it as CSV first, then drop the CSV here.'); return; }
      var nul = (text.match(/\u0000/g) || []).length;
      if (nul > 10) { done(null, name + ' does not look like a text file. Export it as CSV first.'); return; }
      done(text.replace(/\u0000/g, ''), null);
    };
    fr.readAsArrayBuffer(file);
  }

  // ------------------------------------------------------------------
  // State
  // ------------------------------------------------------------------
  var S = { series: [], project: null, out: null, view: 'results', isSample: true, selTeam: null, pick: null, mode: 'swap', editPanels: false, more: {}, openCols: {} };

  function sampleProject() {
    return FH.loadProject($('#sample-project').textContent);
  }
  function persist() {
    if (S.isSample) return;
    S.project.savedAt = new Date().toISOString().slice(0, 19);
    store.set(STORE_KEY, FH.saveProject(S.project));
  }
  function recompute() {
    S.out = FH.runAll(S.project);
  }
  function changed(opts) {
    opts = opts || {};
    if (S.isSample && !opts.keepSample) S.isSample = false;
    recompute();
    if (opts.autoDraw !== false) autoDraw();
    persist();
    renderAll();
  }
  // Keep the draw in step with the teams, judges and settings.
  function autoDraw() {
    var o = S.out;
    if (!o.teams.length || !o.judges.length) return;
    if (!S.project.draw || (o.drawInfo && o.drawInfo.stale)) {
      if (S.project.draw && hasDayChanges()) return;
      var had = !!S.project.draw;
      var pins = S.project.draw && S.project.draw.pins;
      S.project.draw = FH.makeDraw(o.teams, o.judges, o.conflicts, o.format, { pins: pins });
      recompute();
      if (had) toast('The teams, rooms or timings changed, so the draw was made again');
    }
  }

  function hasDayChanges() {
    var d = S.project.dayOf || {};
    return !!((d.withdrawn && d.withdrawn.length) || (d.judges && d.judges.length));
  }

  // ------------------------------------------------------------------
  // Rendering: the frame
  // ------------------------------------------------------------------
  // Redrawing keeps the keyboard where it was: on the same control, or the one that took its place.
  function focusMark() {
    var a = document.activeElement;
    if (!a || a === document.body) return function () {};
    var id = a.id, sig = JSON.stringify(a.dataset), kind = Object.keys(a.dataset)[0];
    var sel = kind ? '[data-' + kind.replace(/[A-Z]/g, function (c) { return '-' + c.toLowerCase(); }) + ']' : null;
    var i = sel ? $$(sel).indexOf(a) : -1;
    return function () {
      if (document.activeElement && document.activeElement !== document.body) return;
      var b = id ? document.getElementById(id) : null;
      if (!b && sel) { var all = $$(sel); b = all.filter(function (x) { return JSON.stringify(x.dataset) === sig; })[0] || all[Math.min(i, all.length - 1)]; }
      if (b) b.focus({ preventScroll: true });
    };
  }
  function renderAll() {
    var back = focusMark();
    renderView();
    back();
  }
  function renderView() {
    renderFigures();
    renderToolbar();
    renderNotice();
    renderTabs();
    var v = S.view;
    if (v === 'signups') renderSignups();
    if (v === 'draw') renderDraw();
    if (v === 'scores') renderScores();
    if (v === 'results') renderResults();
    if (v === 'papers') renderPapers();
  }
  function show(view, focus) {
    S.view = view;
    $$('.view').forEach(function (el) { el.hidden = el.id !== 'view-' + view; });
    $$('#tablist [role=tab]').forEach(function (b) {
      var on = b.getAttribute('data-view') === view;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
      var row = b.parentNode;
      if (on && row.scrollWidth > row.clientWidth) row.scrollLeft = b.offsetLeft - (row.clientWidth - b.offsetWidth) / 2;
    });
    if (view === 'draw') fillDrawForm();
    if (view === 'results') fillResultsForm();
    if (view === 'scores') fillRubric();
    if (view === 'signups') fillSignupsForm();
    renderAll();
    if (focus) {
      // to the top of the view: up from a long page, or down from the opening screen
      var y = $('#main').getBoundingClientRect().top + window.pageYOffset - $('.tabs').offsetHeight;
      if (window.pageYOffset > y || focus === 'jump') window.scrollTo({ top: y, behavior: focus === 'jump' && !reducedMotion() ? 'smooth' : 'auto' });
      $('#main').focus({ preventScroll: true });
    }
  }
  function renderTabs() {
    var o = S.out;
    $('#sub-signups').textContent = o.teams.length ? plural(o.teams.length, 'team') + ', ' + plural(o.judges.length, 'judge') : 'Teams and judges';
    var bad = o.drawInfo ? o.drawInfo.problems.filter(function (p) { return p.level === 'error'; }).length : 0;
    if (o.final) bad += o.final.problems.filter(function (p) { return p.level === 'error'; }).length;
    var sub = function (id, text, alert) { var el = $('#sub-' + id); el.textContent = text; el.classList.toggle('alert', !!alert); };
    sub('draw', !S.project.draw ? 'Rooms, times, panels' : bad ? plural(bad, 'problem') + ' to fix' : 'No clashes', bad);
    var exp = expectedCount(), n = o.heatResults ? o.heatResults.n : 0, chase = o.missing ? o.missing.length : 0;
    sub('scores', n ? n + ' of ' + exp + ' sheets in' : 'Read and check', n && chase);
    sub('results', o.finalRanking ? 'Winners: ' + teamName(o.finalRanking[0]) : o.decision ? plural(o.decision.through.length, 'team') + ' through' : 'Fair standings');
  }
  function expectedCount() {
    var o = S.out, n = 0;
    if (o.schedule) o.schedule.rows.forEach(function (r) { if (r.teamId) n += r.panel.length; });
    return n;
  }
  function teamName(id) { var t = S.out.teams.filter(function (x) { return x.id === id; })[0]; return t ? t.name : id; }
  function judgeName(id) { var j = S.out.judges.filter(function (x) { return x.id === id; })[0]; return j ? j.name : id; }

  function renderToolbar() {
    var f = S.out.format;
    $('#project-name').innerHTML = '<strong>' + esc(f.eventName || 'Untitled competition') + '</strong>' + (f.date ? ' &middot; ' + esc(FH.longDate(f.date)) : '') + (S.isSample ? ' &middot; sample' : (S.project.savedAt ? ' &middot; kept in this browser' : ''));
  }
  function renderNotice() {
    var el = $('#notice');
    if (!S.isSample) { el.innerHTML = ''; return; }
    el.innerHTML = '<p class="notice">An <strong>invented</strong> competition, complete with a missing sheet, a resubmitted one and a typing slip. <button type="button" class="link-btn" data-act="own">Use your own sign-ups</button> or <button type="button" class="link-btn" data-act="messy">try a messy export</button></p>';
  }

  function renderFigures() {
    var o = S.out;
    document.body.classList.toggle('own', !S.isSample);
    $('#try-messy-scores').hidden = !S.isSample;
    $('#hero-own').hidden = !S.isSample;
    var insts = {};
    var people = 0;
    o.teams.forEach(function (t) { if (t.institution) insts[FH.key(t.institution)] = 1; people += t.members.length; });
    var dup = o.issues.teams.filter(function (i) { return /signed up/.test(i.message); }).length;
    var live = o.conflicts.filter(function (c) { return !c.dismissed; });
    var onPanel = o.drawInfo ? o.drawInfo.stats.conflicts : 0;
    var exp = expectedCount();
    var got = o.heatResults ? o.heatResults.n : 0;
    var missing = o.missing ? o.missing.length : 0;
    var flags = o.heatResults ? o.heatResults.outliers.length : 0;
    var t1 = ticket(o.teams.length, o.teams.length === 1 ? 'team' : 'teams', o.teams.length ? plural(people, 'person', 'people') + ' from ' + plural(Object.keys(insts).length, 'institution') + (dup ? '; ' + plural(dup, 'repeat sign-up') + ' merged' : '') + '.' : 'Drop your sign-up export to begin.', 'signups', false);
    var t2 = ticket(onPanel || live.length, (live.length === 1 || onPanel === 1 ? 'conflict ' : 'conflicts ') + (onPanel ? 'on a panel' : 'kept off panels'), !S.project.draw ? 'Make the draw to place judges.' : onPanel ? plural(onPanel, 'clash', 'clashes') + ' in the draw: fix them before the day.' : 'No judge hears a team they are connected to.', 'draw', onPanel > 0);
    var t3 = ticket(got, got ? 'of ' + exp + ' score sheets in' : 'score sheets in', got ? (missing ? plural(missing, 'sheet') + ' still to chase' : 'Every sheet is in') + (flags ? ', ' + plural(flags, 'mark') + ' to check.' : '.') : 'Bring in the judges’ sheets after the heats.', 'scores', got > 0 && missing + flags > 0);
    $('#fig-strip').innerHTML = t1 + t2 + t3;
    // the headline: who won, or how far things have got
    var name = o.format.eventName || 'Your competition';
    var cap = S.isSample ? 'The sample: ' + name + ', an invented competition' : name + (o.format.date ? ', ' + FH.longDate(o.format.date) : '');
    var big, line;
    if (o.finalRanking && o.finalRanking.length) {
      big = teamName(o.finalRanking[0]) + ' won';
      line = finalMargin() + ' ' + winnersLine() + whyLine();
    } else if (o.decision) {
      big = plural(o.decision.through.length, 'team') + ' through';
      line = winnersLine() + whyLine();
    } else {
      big = S.isSample ? 'Results' : name; cap = S.isSample ? cap : (o.format.date ? FH.longDate(o.format.date) : 'Your competition');
      line = 'Results appear as soon as score sheets are in.';
    }
    var longest = Math.max.apply(null, big.split(/\s+/).map(function (x) { return x.length; }));
    $('#fig-win').innerHTML = '<h2 class="win-cap" id="figures-caption">' + esc(cap) + '</h2><p class="win-name' + (longest > 9 || big.length > 16 ? ' long' : '') + '">' + esc(big) + '</p><p class="win-why">' + line + (o.decision ? ' <button type="button" class="link-btn" data-go="results">See the full results</button>' : '') + '</p>';
    renderBoardPicture();
  }
  function finalMargin() {
    var o = S.out, fr = o.finalResults, f = o.format;
    if (!fr || !fr.n) return '';
    var r = FH.rankBy(fr, f.method, f.tieBreak);
    if (r.length < 2 || f.method === 'ranks') return '';
    var gap = r[0][f.method] - r[1][f.method], noise = Math.sqrt(r[0].se * r[0].se + r[1].se * r[1].se);
    return (gap < noise ? 'A close final: ' : 'A clear final: ') + fmt1(gap) + ' points ahead of ' + esc(r[1].name) + '.';
  }
  // For a team that is through only on the fair score: which judge it was allowed for.
  function whyLine() {
    var o = S.out, d = o.decision;
    if (!d || d.method !== 'adjusted') return '';
    var up = d.through.filter(function (id) { return d.under.raw.indexOf(id) < 0; })[0];
    var tr = up && o.heatResults.teams.filter(function (t) { return t.teamId === up; })[0];
    var tough = tr && tr.judges.slice().sort(function (a, b) { return a.severity - b.severity; })[0];
    if (!tough || tough.severity > -1.5) return '';
    return ' They drew ' + esc(judgeName(tough.judgeId)) + ', who marks ' + fmt1(-tough.severity) + ' points below the field.';
  }
  // The picture on the wall: the same teams by plain average and by fair score, and who crosses the line.
  function renderBoardPicture() {
    var o = S.out, el = $('#fig-board'), d = o.decision, res = o.heatResults;
    el.hidden = !(d && res && res.n && res.teams.length > 1);
    if (el.hidden) { el.innerHTML = ''; return; }
    var right = d.method === 'raw' ? 'adjusted' : d.method, f = o.format;
    var inL = d.under.raw, inR = d.under[right];
    var order = function (m, inn) {
      return FH.rankBy(res, m, f.tieBreak).map(function (t, i) { return { t: t, i: i, y: inn.indexOf(t.teamId) >= 0 }; })
        .sort(function (a, b) { return (b.y - a.y) || (a.i - b.i); }).map(function (x) { return x.t; });
    };
    var L = order('raw', inL), R = order(right, inR);
    var keep = {}, n = 0;
    var add = function (t) { if (t && !keep[t.teamId]) { keep[t.teamId] = 1; n += 1; } };
    R.forEach(function (t) { if ((inL.indexOf(t.teamId) >= 0) !== (inR.indexOf(t.teamId) >= 0) && n < 8) add(t); });
    add(R[inR.length - 1]); add(R[inR.length]);
    R.forEach(function (t) { if (n < 6 && inR.indexOf(t.teamId) >= 0) add(t); });
    R.forEach(function (t) { if (n < 6) add(t); });
    L = L.filter(function (t) { return keep[t.teamId]; }); R = R.filter(function (t) { return keep[t.teamId]; });
    var nL = L.filter(function (t) { return inL.indexOf(t.teamId) >= 0; }).length, nR = R.filter(function (t) { return inR.indexOf(t.teamId) >= 0; }).length;
    el.innerHTML = '<figcaption><strong>Who ' + (f.final.enabled ? 'reaches the final' : 'goes through') + ', before and after</strong><span>' + n + ' of the ' + res.teams.length + ' teams shown</span></figcaption><div class="slope"></div>';
    var w = Math.max(260, $('.slope', el).clientWidth), rowH = 36, top = 34, gapCut = 22, h = top + n * rowH + gapCut;
    var narrow = w < 400, xa = Math.round(w * (narrow ? 0.44 : 0.41)), xb = w - xa, chars = Math.floor((xa - 38) / (narrow ? 6.7 : 7.4));
    var yOf = function (i, c) { return top + i * rowH + rowH / 2 + (i >= c ? gapCut : 0); };
    var short = function (x) { return x.length > chars ? x.slice(0, chars - 1) + '\u2026' : x; };
    var svg = '<svg viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc('By plain average: ' + listText(L.slice(0, nL).map(function (t) { return t.name; })) + '. By ' + METHOD_SHORT[right].toLowerCase() + ': ' + listText(R.slice(0, nR).map(function (t) { return t.name; })) + '.') + '">';
    svg += '<text class="col" x="' + xa + '" y="16" text-anchor="end">Plain average</text><text class="col" x="' + xb + '" y="16">' + esc(METHOD_SHORT[right]) + '</text>';
    var cy = top + nR * rowH + gapCut / 2;
    svg += '<line class="cut" x1="0" x2="' + w + '" y1="' + cy + '" y2="' + cy + '"/>';
    var lines = '', labels = '';
    L.forEach(function (t, i) {
      var k = R.indexOf(t), a = inL.indexOf(t.teamId) >= 0, b = inR.indexOf(t.teamId) >= 0;
      var cls = b && !a ? 'up' : a && !b ? 'down' : b ? 'in' : 'out', y1 = yOf(i, nL), y2 = yOf(k, nR);
      lines += '<g class="' + cls + '"><path data-y1="' + y1 + '" data-y2="' + y2 + '" data-xa="' + (xa + 10) + '" data-xb="' + (xb - 10) + '" d="' + slopePath(xa + 10, y1, xb - 10, y2) + '"/><circle cx="' + (xa + 10) + '" cy="' + y1 + '" r="3.5"/><circle class="end" cx="' + (xb - 10) + '" cy="' + y2 + '" r="' + (cls === 'up' ? 6 : 4) + '"/></g>';
      labels += '<g class="' + cls + '"><text x="' + (xa - 38) + '" y="' + (y1 + 5) + '" text-anchor="end">' + esc(short(t.name)) + '</text><text class="v" x="' + xa + '" y="' + (y1 + 5) + '" text-anchor="end">' + fmt1(t.raw) + '</text>' +
        '<text class="v" x="' + xb + '" y="' + (y2 + 5) + '">' + fmt1(t[right]) + '</text><text class="r" x="' + (xb + 38) + '" y="' + (y2 + 5) + '">' + esc(short(t.name)) + '</text></g>';
    });
    $('.slope', el).innerHTML = svg + lines + labels + '</svg><p class="slope-key"><span class="k-in">Above the line: through</span><span class="k-up">through only once judges are levelled</span></p>';
    if (!L.some(function (t) { return inL.indexOf(t.teamId) < 0 && inR.indexOf(t.teamId) >= 0; })) $('.k-up', el).hidden = true;
  }
  function slopePath(xa, y1, xb, y2) { var m = (xa + xb) / 2; return 'M' + xa + ' ' + y1.toFixed(1) + ' C' + m + ' ' + y1.toFixed(1) + ' ' + m + ' ' + y2.toFixed(1) + ' ' + xb + ' ' + y2.toFixed(1); }
  // Once, on opening: the lines start level and settle to where the fair score puts each team.
  function levelTheField() {
    if (reducedMotion()) return;
    var paths = $$('#fig-board path[data-y1]'), t0 = null;
    if (!paths.length) return;
    (function step(now) {
      if (t0 === null) t0 = now || 0;
      var k = Math.min(1, Math.max(0, ((now || 0) - t0 - 350) / 900)), e = 1 - Math.pow(1 - k, 3);
      paths.forEach(function (p) {
        var g = function (a) { return +p.getAttribute('data-' + a); };
        var y = g('y1') + (g('y2') - g('y1')) * e;
        p.setAttribute('d', slopePath(g('xa'), g('y1'), g('xb'), y));
        p.parentNode.querySelector('.end').setAttribute('cy', y);
      });
      if (k < 1 && document.contains(paths[0])) window.requestAnimationFrame(step);
    })(window.performance ? performance.now() : 0);
  }
  // The daylight crosses the wall, and the chairs stay near, as the page scrolls.
  function followScroll() {
    if (reducedMotion()) return;
    var light = $('.panes'), sprig = $('.sprig'), chairs = $('.chairs'), due = false;
    window.addEventListener('scroll', function () {
      if (due) return;
      due = true;
      window.requestAnimationFrame(function () {
        due = false;
        var y = window.pageYOffset;
        if (y > 1000) return;
        light.style.transform = sprig.style.transform = 'translate(' + (y * 0.16).toFixed(1) + 'px,' + (y * 0.1).toFixed(1) + 'px)';
        chairs.style.transform = 'translateY(' + (y * -0.05).toFixed(1) + 'px)';
      });
    }, { passive: true });
  }
  function winnersLine() {
    var o = S.out;
    var d = o.decision;
    if (!d) return '';
    var ONLY = { adjusted: 'once tough and lenient judges were allowed for', raw: 'on the plain average of the marks', z: 'once each judge\u2019s marks were standardised', ranks: 'on the judges\u2019 rankings' };
    var only = d.disputed.filter(function (x) { return x.under.length === 1 && x.under[0] === d.method && d.through.indexOf(x.teamId) >= 0; });
    if (only.length) return esc(teamName(only[0].teamId)) + ' went through only ' + ONLY[d.method] + '.';
    if (d.closeCalls.length) return 'The last place was too close to call.';
    var split = d.disputed.length;
    if (split) return 'The ways of scoring disagree about ' + plural(split, 'team') + ': see the comparison.';
    return 'Every way of scoring agrees on who goes through.';
  }
  var GO_LABEL = { signups: 'See the sign-ups', draw: 'See the draw', scores: 'See the score sheets' };
  function ticket(big, label, text, view, alert) {
    return '<div class="ticket' + (alert ? ' alert' : '') + '"><p class="ticket-big"><strong>' + big + '</strong> <span>' + esc(label) + '</span></p><p>' + text + '</p>' +
      '<button type="button" class="link-btn" data-go="' + view + '">' + esc(GO_LABEL[view]) + '</button></div>';
  }

  // ------------------------------------------------------------------
  // Issue lists
  // ------------------------------------------------------------------
  var LEVEL_NAME = { error: 'Fix', warn: 'Check', info: 'Note', ok: 'OK' };
  function issuesHtml(list, key, limit) {
    if (!list.length) return '';
    limit = limit || 6;
    var order = { error: 0, warn: 1, ok: 2, info: 3 };
    var sorted = list.slice().sort(function (a, b) { return order[a.level] - order[b.level]; });
    var all = S.more[key];
    var shown = all ? sorted : sorted.slice(0, limit);
    var html = '<ul class="issues">' + shown.map(function (i) {
      return '<li class="issue ' + i.level + '"><span class="tag">' + LEVEL_NAME[i.level] + '</span><span>' + esc(i.message) + (i.act || '') + '</span></li>';
    }).join('') + '</ul>';
    if (sorted.length > limit) html += '<button type="button" class="link-btn more-btn" data-more="' + key + '">' + (all ? 'Show fewer' : 'Show all ' + sorted.length) + '</button>';
    return html;
  }

  // ------------------------------------------------------------------
  // 1. Sign-ups
  // ------------------------------------------------------------------
  function fillSignupsForm() {
    $('#paste-teams').value = S.project.sources.teams;
    $('#paste-judges').value = S.project.sources.judges;
    $('#f-same-inst').checked = S.out.format.sameInstitutionConflict !== false;
  }
  function renderSignups() {
    var o = S.out;
    var tLines = o.teams.length ? '<p class="summary-line good">Read ' + plural(o.teams.length, 'team') + ' (' + (o.teamLayout === 'person-per-row' ? 'one row per person' : 'one row per team') + ').</p>' : '';
    var lost = o.teamColumns.headers.length && o.teamColumns.columns.team == null;
    $('#report-teams').innerHTML = tLines + (lost ? issuesHtml(o.issues.teams, 'teams') + columnsHtml('teams') : columnsHtml('teams') + issuesHtml(o.issues.teams, 'teams'));
    var jLines = o.judges.length ? '<p class="summary-line good">Read ' + plural(o.judges.length, 'judge') + ', ' + o.judges.filter(function (j) { return j.chair; }).length + ' able to chair.</p>' : '';
    $('#report-judges').innerHTML = jLines + columnsHtml('judges') + issuesHtml(o.issues.judges, 'judges');
    $('#import-teams').classList.toggle('done', o.teams.length > 0);
    $('#import-judges').classList.toggle('done', o.judges.length > 0);
    var wrong = o.drawInfo ? o.drawInfo.problems.filter(function (p) { return p.level === 'error'; }).length : 0;
    $('#next-draw').hidden = !(o.schedule && !S.isSample && !S.project.sources.scores.length);
    $('#next-draw p').textContent = wrong ? 'Both lists are in and the draw is made, with ' + plural(wrong, 'problem') + ' to look at. Next: set your rooms, date and times.' : 'Both lists are in and the draw is made. Next: check your rooms, date and times.';
    var tb = byId(o.teams), jb = byId(o.judges);
    var live = o.conflicts.filter(function (c) { return !c.dismissed; }).length;
    $('#conflict-count').textContent = o.conflicts.length ? live + ' apply' + (o.conflicts.length > live ? ', ' + (o.conflicts.length - live) + ' dismissed' : '') : '';
    var SRC = { declared: 'declared', institution: 'same institution', email: 'email domain', person: 'in the team', manual: 'added by hand' };
    // one row per judge, and within it one line per reason
    var groups = [], gi = {};
    o.conflicts.forEach(function (c) {
      if (gi[c.judgeId] == null) { gi[c.judgeId] = groups.length; groups.push({ judgeId: c.judgeId, whys: [], wi: {} }); }
      var g = groups[gi[c.judgeId]], why = c.reasons.join('. ') + '|' + c.sources.join(',');
      if (g.wi[why] == null) { g.wi[why] = g.whys.length; g.whys.push({ text: c.reasons.join('. '), sources: c.sources, list: [] }); }
      g.whys[g.wi[why]].list.push(c);
    });
    var cl = groups.length ? '<ul class="conflicts">' + groups.map(function (g) {
      return '<li class="conflict"><strong class="conflict-who">' + esc(jb[g.judgeId].name) + '</strong><div>' + g.whys.map(function (w) {
        return '<div class="conflict-line"><ul class="kept">' + w.list.map(function (c) {
          var k = c.judgeId + '|' + c.teamId, manual = c.sources.indexOf('manual') >= 0, tn = tb[c.teamId].name;
          return '<li' + (c.dismissed ? ' class="dismissed"' : '') + '><span>' + esc(tn) + (c.dismissed ? ' <em>dismissed</em>' : '') + '</span><button type="button" class="link-btn" data-' + (manual ? 'unadd' : 'dismiss') + '="' + esc(k) + '" aria-label="' + (manual ? 'Remove' : c.dismissed ? 'Restore' : 'Dismiss') + ' the conflict with ' + esc(tn) + '">' + (manual ? 'Remove' : c.dismissed ? 'Restore' : 'Dismiss') + '</button></li>';
        }).join('') + '</ul><p class="conflict-why">' + esc(w.text) + ' <span class="muted">(' + esc(w.sources.map(function (x) { return SRC[x] || x; }).join(', ')) + ')</span></p></div>';
      }).join('') + '</div></li>';
    }).join('') + '</ul>' : '<p class="muted">No conflicts found yet.</p>';
    $('#conflict-list').innerHTML = cl + issuesHtml(o.issues.conflicts, 'conflicts', 3);
    $('#ac-judge').innerHTML = o.judges.map(function (j) { return '<option value="' + esc(j.id) + '">' + esc(j.name) + '</option>'; }).join('');
    $('#ac-team').innerHTML = o.teams.map(function (t) { return '<option value="' + esc(t.id) + '">' + esc(t.name) + '</option>'; }).join('');
    $('#teams-count').textContent = o.teams.length ? plural(o.teams.length, 'team') + (o.withdrawn && o.withdrawn.length ? ' (' + listText(o.withdrawn.map(function (t) { return t.name; })) + ' withdrawn on the day)' : '') : '';
    $('#judges-count').textContent = o.judges.length ? plural(o.judges.length, 'judge') : '';
    $('#teams-table').innerHTML = o.teams.length ? '<table class="stack"><thead><tr><th>Team</th><th>Institution</th><th>Members</th><th>Times</th></tr></thead><tbody>' + o.teams.map(function (t) {
      var times = t.earliest > 0 || t.latest < 1440 ? (t.earliest > 0 ? 'from ' + clock(t.earliest) : '') + (t.earliest > 0 && t.latest < 1440 ? ', ' : '') + (t.latest < 1440 ? 'until ' + clock(t.latest) : '') : 'any time';
      return '<tr><td><strong>' + esc(t.name) + '</strong>' + (t.email ? '<br><span class="muted mono addr">' + esc(t.email) + '</span>' : '') + '</td><td>' + esc(t.institution || '–') + '</td><td class="small">' + esc(t.members.map(function (m) { return m.name; }).join(', ')) + ' <span class="muted">(' + t.members.length + ')</span></td><td class="mono times-cell">' + esc(times) + '</td></tr>';
    }).join('') + '</tbody></table>' : '<p class="muted">No teams yet. Drop a sign-up export above.</p>';
    $('#judges-table').innerHTML = o.judges.length ? '<table class="stack"><thead><tr><th>Judge</th><th>Organisation</th><th>Times</th><th class="num">Max</th></tr></thead><tbody>' + o.judges.map(function (j) {
      var times = j.from > 0 || j.until < 1440 ? clock(j.from > 0 ? j.from : 0) + '–' + clock(j.until < 1440 ? j.until : 1439) : 'any time';
      return '<tr><td><strong>' + esc(j.name) + '</strong>' + (j.chair ? ' <span class="chip chair">chair</span>' : '') + (j.conflictsText ? '<br><span class="muted small">Declared: ' + esc(j.conflictsText) + '</span>' : '') + '</td><td>' + esc(j.organisation || '–') + '</td><td class="mono times-cell">' + esc(times) + '</td><td class="num" data-l="Most sessions">' + (j.maxSessions < 99 ? j.maxSessions : '–') + '</td></tr>';
    }).join('') + '</tbody></table>' : '<p class="muted">No judges yet. Drop the judges list above.</p>';
  }
  var COL_LABELS = {
    teams: { team: 'Team name', institution: 'Institution', members: 'Members (a list in one cell)', person: 'Person (one row each)', first: 'First name', last: 'Last name', email: 'Email', contact: 'Team lead', availability: 'Timing notes', timestamp: 'Submitted at' },
    judges: { name: 'Name', organisation: 'Organisation', email: 'Email', role: 'Role or chair', availability: 'Availability', from: 'Free from', until: 'Free until', conflicts: 'Declared conflicts', maxSessions: 'Most sessions' }
  };
  // Which heading each field was read from, and a way to choose another.
  function columnsHtml(which) {
    var info = which === 'teams' ? S.out.teamColumns : S.out.judgeColumns;
    if (!info || !info.headers.length) return '';
    var labels = COL_LABELS[which];
    var chosen = S.project.sources[which + 'Columns'] || {};
    var found = Object.keys(labels).filter(function (f) { return info.columns[f] != null; });
    var missingTeam = which === 'teams' && info.columns.team == null;
    var summary = found.map(function (f) { return labels[f] + ' \u2190 \u201c' + info.headers[info.columns[f]] + '\u201d'; }).join(' \u00b7 ');
    var touched = Object.keys(chosen).some(function (f) { return chosen[f]; });
    var h = '<details class="cols"' + (missingTeam || S.openCols[which] ? ' open' : '') + (missingTeam ? ' data-lost' : '') + ' data-cols="' + which + '"><summary><span class="cols-title">' + (missingTeam ? 'Choose the team name column' : 'Columns read') + (touched ? ' (some chosen by hand)' : '') + '</span>' + (summary ? '<span class="cols-sum">' + esc(summary) + '</span>' : '') + '</summary><div class="cols-grid">';
    h += Object.keys(labels).map(function (f) {
      var auto = info.columns[f] != null && !chosen[f] ? 'automatic: ' + info.headers[info.columns[f]] : 'automatic';
      return '<label>' + esc(labels[f]) + '<select data-col="' + which + '" data-field="' + f + '"><option value="">' + esc(auto) + '</option><option value="(none)"' + (chosen[f] === '(none)' ? ' selected' : '') + '>do not use</option>' +
        info.headers.filter(function (x) { return x; }).map(function (x) { return '<option value="' + esc(x) + '"' + (chosen[f] === x ? ' selected' : '') + '>' + esc(x) + '</option>'; }).join('') + '</select></label>';
    }).join('');
    h += '</div>' + (touched ? '<button type="button" class="link-btn" data-resetcols="' + which + '">Go back to reading the columns automatically</button>' : '') + '</details>';
    return h;
  }
  function setSource(which, text, label, keepColumns) {
    S.project.sources[which] = text;
    if (!keepColumns && (which === 'teams' || which === 'judges')) { S.project.sources[which + 'Columns'] = {}; S.openCols[which] = false; }
    if (which === 'teams' || which === 'judges') {
      // keep conflict overrides only for people who still exist
      S.project.final = { panel: [], finalists: null };
    }
    changed();
    if (label) toast('Read ' + label);
    if (S.view === 'signups') fillSignupsForm();
  }

  // ------------------------------------------------------------------
  // 2. The draw
  // ------------------------------------------------------------------
  function fillDrawForm() {
    var f = S.out.format;
    $('#f-event').value = f.eventName;
    $('#f-date').value = f.date || '';
    $('#f-rooms').value = f.rooms.join(', ');
    $('#f-panel').value = f.panelSize;
    $('#f-start').value = clock(f.heats.start);
    $('#f-present').value = f.heats.present;
    $('#f-questions').value = f.heats.questions;
    $('#f-changeover').value = f.heats.changeover;
    $('#f-rotate').value = f.heats.rotate;
    $('#f-rotate-every').value = f.heats.rotateEvery;
    $('#rotate-every-wrap').hidden = f.heats.rotate !== 'every';
    $('#f-final-enabled').checked = !!f.final.enabled;
    $('#final-fields').hidden = !f.final.enabled;
    $('#f-final-room').value = f.final.room;
    $('#f-final-panel').value = f.final.panelSize;
    $('#f-final-gap').value = f.final.gap;
    $('#f-final-present').value = f.final.present;
    $('#f-final-questions').value = f.final.questions;
    $('#f-final-changeover').value = f.final.changeover;
    renderBreaks();
    renderItems();
  }
  function renderBreaks() {
    var f = S.project.format;
    f.heats.breaks = f.heats.breaks || [];
    $('#breaks-list').innerHTML = f.heats.breaks.map(function (b, i) {
      return '<div class="list-row break-row-form"><label>After slot <input type="number" min="1" max="40" value="' + esc(b.afterSlot) + '" data-break="' + i + '" data-k="afterSlot"></label><label>Minutes <input type="number" min="0" max="240" value="' + esc(b.minutes) + '" data-break="' + i + '" data-k="minutes"></label><label>Label <input type="text" value="' + esc(b.label) + '" data-break="' + i + '" data-k="label"></label><button type="button" class="x" data-rmbreak="' + i + '" aria-label="Remove this break">&times;</button></div>';
    }).join('') || '<p class="help">No breaks: panels cannot change rooms without one.</p>';
  }
  function renderItems() {
    var f = S.project.format;
    f.items = f.items || [];
    $('#items-list').innerHTML = f.items.map(function (it, i) {
      return '<div class="list-row item-row-form"><label>Time <input type="time" value="' + esc(clock(it.time)) + '" data-item="' + i + '" data-k="time"></label><label>What <input type="text" value="' + esc(it.label) + '" data-item="' + i + '" data-k="label"></label><button type="button" class="x" data-rmitem="' + i + '" aria-label="Remove ' + esc(it.label) + '">&times;</button></div>';
    }).join('');
  }
  // institutions: one colour each; the name is always written beside it too
  var INST_COLOURS = ['#1d5445', '#a0528b', '#2f6ea3', '#8a9a2f', '#5b5fa8', '#1f938c', '#c98aa9', '#7b8a94'];
  function renderDraw() {
    var o = S.out, f = o.format;
    $('#draw-seed').textContent = S.project.draw ? 'Draw number ' + S.project.draw.seed + '. The same number always gives the same draw.' : '';
    $('#settings-sum').textContent = plural(f.rooms.length, 'room') + ', panels of ' + f.panelSize + ', heats from ' + clock(f.heats.start) + ', ' + (f.heats.present + f.heats.questions + f.heats.changeover) + ' minutes a slot' + (f.final.enabled ? ', then a final' : '');
    var checks = $('#draw-checks');
    $('.draw-go').hidden = !o.teams.length || !o.judges.length;
    if (!o.teams.length || !o.judges.length) {
      checks.innerHTML = '<h3>Nothing to draw yet</h3><p class="muted">Load the teams and judges first; the draw is made as soon as both are in.</p><button type="button" class="btn btn-primary" data-go="signups">Go to sign-ups</button>';
      $('#order-of-play').innerHTML = ''; $('#day-of').innerHTML = ''; $('#linkage').innerHTML = ''; $('#final-card').innerHTML = '';
      return;
    }
    if (!S.project.draw || !o.drawInfo) { checks.innerHTML = '<h3>Checks</h3><p>No draw yet.</p>'; return; }
    var finalErr = o.final ? o.final.problems.filter(function (p) { return p.level === 'error'; }) : [];
    var wrong = o.drawInfo.problems.concat(finalErr).filter(function (p) { return p.level === 'error'; }).length;
    var probs = o.drawInfo.problems.map(function (p) {
      return !hasDayChanges() && !f.heats.breaks.length && f.heats.rotate === 'breaks' && f.rooms.length > 1 && /^Each panel stays in one room/.test(p.message) ? { level: p.level, message: p.message, act: ' <button type="button" class="link-btn" data-act="halfway">Add a break half way</button>' } : p;
    });
    if (S.project.draw.cells.length !== f.rooms.length && S.project.draw.shapeLocked) probs.push({ level: S.project.draw.cells.length > f.rooms.length ? 'error' : 'warn', message: 'You now list ' + plural(f.rooms.length, 'room') + ', but this draw uses ' + S.project.draw.cells.length + '. It was kept because you have recorded changes on the day. Press Make the draw to use the new rooms; teams may move.' });
    if (probs.length > o.drawInfo.problems.length && S.project.draw.cells.length > f.rooms.length) wrong += 1;
    checks.innerHTML = '<h3 class="state ' + (wrong ? 'bad' : 'good') + '">' + (wrong ? plural(wrong, 'problem') + ' to fix' : 'No clashes') + '</h3>' + issuesHtml(probs.concat(finalErr.map(function (p) { return { level: p.level, message: 'The final: ' + p.message }; })), 'draw', 8);
    if (o.drawInfo.stale || !o.schedule) { $('#order-of-play').innerHTML = ''; return; }
    // the order of play
    var sched = o.schedule, tm = sched.timing;
    var tb = byId(o.teams), jb = byId(o.judges);
    var rooms = S.project.draw.cells.length;
    var instIdx = {};
    o.teams.forEach(function (t) { var k = FH.key(t.institution); if (k && instIdx[k] == null) instIdx[k] = Object.keys(instIdx).length; });
    var bad = {};
    o.drawInfo.problems.forEach(function (p) { if (p.level === 'error') o.teams.forEach(function (t) { if (p.message.indexOf(t.name) >= 0) bad[t.id] = true; }); });
    var pinned = {};
    ((S.project.draw.pins || {}).cells || []).forEach(function (p) { pinned[p.room + ',' + p.slot] = true; });
    var seatPinned = {};
    ((S.project.draw.pins || {}).seats || []).forEach(function (p) { seatPinned[p.room + ',' + p.session + ',' + p.seat] = true; });
    var cols = '--rooms:' + rooms;
    var h = '<div class="oop-tools"><h3>Order of play</h3><div class="row-actions">' +
      '<div class="seg" role="radiogroup" aria-label="Clicking a team"><button type="button" role="radio" aria-checked="' + (S.mode === 'swap') + '" data-mode="swap">Swap teams</button><button type="button" role="radio" aria-checked="' + (S.mode === 'pin') + '" data-mode="pin">Pin in place</button></div>' +
      '<button type="button" class="btn btn-small' + (S.editPanels ? ' btn-on' : '') + '" id="toggle-panels" aria-pressed="' + S.editPanels + '">' + (S.editPanels ? 'Done editing panels' : 'Edit panels') + '</button></div></div>';
    h += '<p class="help' + (S.pick ? ' now' : '') + '">' + (S.mode === 'swap' ? (S.pick ? 'Now click the team to swap with ' + esc(tb[S.project.draw.cells[S.pick[0]][S.pick[1]]] ? tb[S.project.draw.cells[S.pick[0]][S.pick[1]]].name : 'this slot') + ', or the same team to cancel.' : 'Click one team, then another, to swap their slots. Problems are re-checked at once.') : 'Pinned teams stay where they are when you try another draw.') + '</p>';
    h += '<div class="oop-scroll' + (rooms > 3 ? ' many' : '') + '"><div class="oop-grid" style="' + cols + '">';
    h += '<div></div>' + f.rooms.slice(0, rooms).map(function (r) { return '<div class="room-head">' + esc(r) + '</div>'; }).join('');
    tm.sessions.forEach(function (sess, si) {
      if (si > 0) {
        var br = tm.breaks.filter(function (b) { return b.afterSlot === sess.slots[0]; })[0];
        if (br) h += '<div class="break-row"><span>' + esc(clock(br.start)) + ' &middot; ' + esc(br.label) + ' &middot; panels change rooms</span></div>';
      }
      h += '<div class="band-label">Panel' + (tm.sessions.length > 1 ? ' ' + (si + 1) : '') + '</div>';
      for (var r = 0; r < rooms; r++) {
        var panel = (S.project.draw.panels[r] || [])[si] || [];
        h += '<div class="panel-box">';
        if (S.editPanels) {
          h += panel.map(function (jid, seat) {
            return '<label class="sr-only" for="seat-' + r + '-' + si + '-' + seat + '">' + esc(f.rooms[r]) + ' panel ' + (si + 1) + ' seat ' + (seat + 1) + '</label><select id="seat-' + r + '-' + si + '-' + seat + '" data-seat="' + r + ',' + si + ',' + seat + '"><option value="">(empty)</option>' + o.judges.map(function (j) {
              var note = '';
              var jidx = o.judges.indexOf(j);
              if (!o.drawInfo.ctx.availSession[jidx][si]) note = ' (not free)';
              else if (sess.slots.some(function (k) { var tid = S.project.draw.cells[r][k]; return tid && o.conflicts.some(function (c) { return !c.dismissed && c.judgeId === j.id && c.teamId === tid; }); })) note = ' (conflict)';
              return '<option value="' + esc(j.id) + '"' + (j.id === jid ? ' selected' : '') + '>' + esc(j.name) + note + '</option>';
            }).join('') + '</select>';
          }).join('');
        } else {
          h += '<span class="chips">' + panel.map(function (jid, seat) {
            if (!jid) return '<span class="chip seat-empty">empty seat</span>';
            var j = jb[jid];
            return '<span class="chip' + (seat === 0 && j.chair ? ' chair' : '') + '" title="' + esc(j.organisation) + '">' + esc(j.name) + (seatPinned[r + ',' + si + ',' + seat] ? ' &#9679;' : '') + '</span>';
          }).join('') + '</span>';
        }
        h += '</div>';
      }
      sess.slots.forEach(function (k) {
        h += '<div class="oop-time">' + esc(clock(tm.slots[k].start)) + '</div>';
        for (var r2 = 0; r2 < rooms; r2++) {
          var tid = S.project.draw.cells[r2][k];
          var t = tid ? tb[tid] : null;
          var picked = S.pick && S.pick[0] === r2 && S.pick[1] === k;
          var pin = pinned[r2 + ',' + k];
          var ik = t ? FH.key(t.institution) : '';
          var col = ik ? INST_COLOURS[instIdx[ik] % INST_COLOURS.length] : '';
          if (!t) h += '<button type="button" class="slot empty' + (picked ? ' picked' : '') + '" data-cell="' + r2 + ',' + k + '" aria-label="Empty slot, ' + esc(f.rooms[r2]) + ' at ' + clock(tm.slots[k].start) + '">empty</button>';
          else h += '<button type="button" class="slot' + (ik ? ' inst-mark' : '') + (picked ? ' picked' : '') + (bad[tid] ? ' bad' : '') + '" style="' + (col ? '--inst-colour:' + col : '') + '" data-cell="' + r2 + ',' + k + '" aria-pressed="' + (picked ? 'true' : 'false') + '" aria-label="' + esc(t.name + ', ' + f.rooms[r2] + ' at ' + clock(tm.slots[k].start) + (pin ? ', pinned' : '')) + '">' +
            (pin ? '<svg class="pin" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1 L12 5 L10 7 L10 11 L8 9 L4 13 L3 12 L7 8 L5 6 L9 6 Z" fill="' + C.ink + '"/></svg>' : '') +
            '<span class="t-name">' + esc(t.name) + '</span><span class="t-inst">' + esc(t.institution || '') + '</span></button>';
        }
      });
    });
    h += '</div></div>';
    var legend = Object.keys(instIdx).map(function (k) {
      var name = o.teams.filter(function (t) { return FH.key(t.institution) === k; })[0].institution;
      return '<span><i style="background:' + INST_COLOURS[instIdx[k] % INST_COLOURS.length] + '"></i>' + esc(name) + '</span>';
    }).join('');
    h += '<div class="legend" aria-label="Institutions">' + legend + '</div>';
    h += '<div class="row-actions"><span class="muted small">Heats run ' + clock(tm.slots[0].start) + ' to ' + clock(tm.end) + '. Each slot: ' + f.heats.present + ' min presenting, ' + f.heats.questions + ' min questions, ' + f.heats.changeover + ' min scoring and changeover.</span>' +
      (((S.project.draw.pins || {}).cells || []).length || ((S.project.draw.pins || {}).seats || []).length ? '<button type="button" class="link-btn" id="unpin-all">Unpin everything</button>' : '') + '</div>';
    $('#order-of-play').innerHTML = h;
    renderLinkage();
    renderFinalCard();
    renderDayOf();
  }
  function renderDayOf() {
    var o = S.out, el = $('#day-of');
    if (!el) return;
    if (!S.project.draw || !o.schedule) { el.innerHTML = ''; return; }
    var day = S.project.dayOf || { withdrawn: [], judges: [] };
    var jb = byId(o.judges);
    var keepT = $('#day-team-sel') ? $('#day-team-sel').value : '', keepJ = $('#day-judge-sel') ? $('#day-judge-sel').value : '';
    var keepWhat = $('#day-judge-what') ? $('#day-judge-what').value : 'absent', keepTime = $('#day-judge-time') ? $('#day-judge-time').value : '15:00';
    var open = S.dayOpen != null ? S.dayOpen : window.innerWidth >= 700 || hasDayChanges();
    var h = '<details class="fold day-fold"' + (open ? ' open' : '') + '><summary><h3>On the day <span class="h-sub">a team withdraws, a judge is late or absent</span></h3></summary>';
    h += '<p class="muted">Record it and the draw is mended at once. Nobody else moves, empty seats go to free judges with no conflict, and you get the messages to send.</p>';
    h += '<div class="grid-2 day-forms"><form id="day-team" class="day-form"><label>A team has withdrawn <select id="day-team-sel">' + o.teams.map(function (t) { return '<option value="' + esc(t.id) + '"' + (t.id === keepT ? ' selected' : '') + '>' + esc(t.name) + '</option>'; }).join('') + '</select></label><button type="submit" class="btn">Withdraw this team</button></form>';
    h += '<form id="day-judge" class="day-form"><div class="judge-row"><label>A judge <select id="day-judge-sel">' + o.judges.map(function (j) { return '<option value="' + esc(j.id) + '"' + (j.id === keepJ ? ' selected' : '') + '>' + esc(j.name) + '</option>'; }).join('') + '</select></label>' +
      '<label>What has changed <select id="day-judge-what"><option value="absent"' + (keepWhat === 'absent' ? ' selected' : '') + '>cannot come</option><option value="until"' + (keepWhat === 'until' ? ' selected' : '') + '>must leave at</option><option value="from"' + (keepWhat === 'from' ? ' selected' : '') + '>arrives late, at</option></select></label>' +
      '<label id="day-time-wrap"' + (keepWhat === 'absent' ? ' hidden' : '') + '>Time <input type="time" id="day-judge-time" value="' + esc(keepTime) + '"></label></div><button type="submit" class="btn">Record and mend the draw</button></form></div>';
    var items = [];
    (day.withdrawn || []).forEach(function (w) {
      var t = (o.withdrawn || []).filter(function (x) { return x.id === w.teamId; })[0];
      if (!t) return;
      var where = w.room != null && o.schedule.timing.slots[w.slot] ? ' (was ' + (o.format.rooms[w.room] || '') + ', ' + clock(o.schedule.timing.slots[w.slot].start) + ')' : '';
      items.push('<li class="issue warn"><span class="tag">Out</span><span>' + esc(t.name) + ' has withdrawn' + esc(where) + '. <button type="button" class="link-btn" data-restore="' + esc(t.id) + '">Put them back</button></span></li>');
    });
    (day.judges || []).forEach(function (c) {
      var j = jb[c.judgeId];
      if (!j) return;
      items.push('<li class="issue warn"><span class="tag">Judge</span><span>' + esc(j.name) + ' ' + esc(j.dayChange || '') + '. <button type="button" class="link-btn" data-clearjudge="' + esc(j.id) + '">Clear this</button></span></li>');
    });
    if (items.length) h += '<p class="summary-line">Changes today</p><ul class="issues">' + items.join('') + '</ul>';
    var rep = S.lastRepair;
    if (rep && rep.tell && rep.tell.length) {
      h += '<div class="tell"><div class="card-head"><h4>Who to tell</h4><span class="row-actions"><button type="button" class="btn btn-small btn-primary" data-copytell="all">Copy all</button>' + (S.undo ? '<button type="button" class="btn btn-small btn-ghost" id="day-undo">Undo the last change</button>' : '') + '</span></div><ul class="tell-list">' +
        rep.tell.map(function (t, i) { return '<li><p>' + esc(t.message) + '</p><span class="muted small">' + esc(t.email || 'no email') + '</span> <button type="button" class="link-btn" data-copytell="' + i + '">Copy</button></li>'; }).join('') + '</ul></div>';
    }
    if (rep && rep.done) {
      h += '<p class="summary-line good">' + esc(rep.done) + (S.undo && !(rep.tell && rep.tell.length) ? ' <button type="button" class="link-btn" id="day-undo">Undo</button>' : '') + '</p>';
    }
    el.innerHTML = h + '</details>';
  }
  function tellForWithdrawal(before, teamId) {
    var o = S.out, sched = o.schedule, tell = [];
    var row = sched && sched.byTeam[teamId];
    if (!row) return tell;
    var jb = byId(o.judges);
    row.panel.forEach(function (jid) {
      var j = jb[jid];
      if (j) tell.push({ kind: 'judge', id: jid, name: j.name, email: j.email, message: j.name + ': ' + teamName(teamId) + ' has withdrawn, so there is no presentation in ' + row.room + ' at ' + clock(row.start) + '. The rest of your panel is unchanged.' });
    });
    return tell;
  }
  function snapshot() { S.undo = JSON.parse(JSON.stringify(S.project)); }
  // An empty card is hidden (display: none), so give it something to hold before measuring it.
  function cardWidth(el) {
    if (!el.firstChild) el.innerHTML = '&nbsp;';
    return el.clientWidth;
  }
  function renderLinkage() {
    var o = S.out, el = $('#linkage');
    var st = o.drawInfo.state, ctx = o.drawInfo.ctx;
    var f = o.format;
    var nR = ctx.nRooms;
    var roomsOf = {};
    for (var s = 0; s < ctx.nSessions; s++) for (var r = 0; r < nR; r++) st.panels[r][s].forEach(function (j) { if (j >= 0) { roomsOf[j] = roomsOf[j] || []; if (roomsOf[j].indexOf(r) < 0) roomsOf[j].push(r); } });
    var movers = Object.keys(roomsOf).filter(function (j) { return roomsOf[j].length > 1; });
    if (!movers.length) {
      el.innerHTML = '<h3>How the rooms are linked</h3><p class="muted">No judge changes room, so each room can only be compared with itself.' + (nR > 1 ? ' With a break, panels can swap rooms and a tough panel is not mistaken for a weak room.' : '') + '</p>';
      return;
    }
    var w = Math.max(300, cardWidth(el));
    var narrow = w < 520;
    var hgt = narrow ? 210 : 190;
    var cx = function (r) { return 50 + (w - 100) * (nR === 1 ? 0.5 : r / (nR - 1)); };
    var cy = narrow ? 150 : 130;
    var rad = narrow ? 30 : 36;
    var svg = '<svg viewBox="0 0 ' + w + ' ' + hgt + '" role="img" aria-label="' + esc('How the rooms are linked: ' + movers.length + ' judges sit in more than one room') + '">';
    var arcs = {};
    movers.forEach(function (j, i) {
      var rs = roomsOf[j];
      for (var a = 0; a < rs.length - 1; a++) {
        var x1 = cx(rs[a]), x2 = cx(rs[a + 1]);
        var keyAB = Math.min(rs[a], rs[a + 1]) + '-' + Math.max(rs[a], rs[a + 1]);
        arcs[keyAB] = (arcs[keyAB] || 0) + 1;
        var lift = 34 + arcs[keyAB] * 20 + Math.abs(rs[a + 1] - rs[a]) * 8;
        var col = i % 2 ? C.sage : C.sageInk;
        svg += '<path d="M' + x1 + ' ' + (cy - rad) + ' Q' + ((x1 + x2) / 2) + ' ' + (cy - rad - lift * 1.6) + ' ' + x2 + ' ' + (cy - rad) + '" fill="none" stroke="' + col + '" stroke-width="1.5" stroke-linecap="round"/>';
        var name = ctx.judges[+j].name.split(' ').filter(function (p) { return !/^(dr|prof|mr|mrs|ms)$/i.test(p); });
        var initials = name.map(function (p) { return p.charAt(0); }).join('');
        svg += '<text x="' + ((x1 + x2) / 2) + '" y="' + (cy - rad - lift * 0.8 - 4) + '" text-anchor="middle" font-size="12" style="paint-order:stroke" stroke="' + C.paper + '" stroke-width="5">' + esc(initials) + '</text>';
      }
    });
    for (var r2 = 0; r2 < nR; r2++) {
      svg += '<circle cx="' + cx(r2) + '" cy="' + cy + '" r="' + rad + '" fill="' + C.wash + '" stroke="' + C.sageInk + '" stroke-width="1.5"/>';
      var label = f.rooms[r2];
      svg += '<text x="' + cx(r2) + '" y="' + (cy + 5) + '" text-anchor="middle" font-size="' + (label.length > 7 ? 12 : 14) + '" style="fill:' + C.ink + ';font-weight:600">' + esc(label.length > 10 ? label.slice(0, 9) + '…' : label) + '</text>';
    }
    svg += '</svg>';
    var names = movers.map(function (j) { return ctx.judges[+j].name + ' (' + roomsOf[j].map(function (r) { return f.rooms[r]; }).join(' then ') + ')'; });
    el.innerHTML = '<h3>How the rooms are linked</h3><p class="muted">Each arc is a judge who hears teams in two rooms. Through them, every judge&rsquo;s marks can be compared with every other&rsquo;s, so a tough panel is not mistaken for a weak room.</p><div class="chart">' + svg + '</div>' +
      '<p class="small">' + esc(listText(names)) + '.' + '</p>';
  }
  function renderFinalCard() {
    var o = S.out, el = $('#final-card'), f = o.format;
    if (!f.final.enabled) { el.innerHTML = '<h3>The final</h3><p class="muted">No final: the heats decide the result. Switch it on in the settings.</p>'; return; }
    if (!o.final) { el.innerHTML = '<h3>The final</h3><p class="muted">The finalists, their order (drawn by lot) and a conflict-free final panel appear here as soon as heat scores are in.</p>'; return; }
    var fin = o.final, tb = byId(o.teams);
    var avail = o.judges.filter(function (j) { return j.from <= fin.timing.start && j.until >= fin.timing.end; });
    var h = '<h3>The final <span class="h-sub">' + esc(fin.room) + ', ' + clock(fin.timing.start) + ' to ' + clock(fin.timing.end) + '</span></h3>';
    h += '<div class="grid-2"><div><h4>Order, drawn by lot</h4><ol class="final-order">' + fin.order.map(function (tid, k) { return '<li><span class="mono">' + clock(fin.timing.slots[k].start) + '</span> ' + esc(tb[tid].name) + '</li>'; }).join('') + '</ol></div>';
    h += '<div><h4>Final panel' + (S.project.final.panel && S.project.final.panel.length ? ' (chosen by hand)' : ' (chosen automatically)') + '</h4><div class="chips">' + fin.panel.map(function (j) { return '<span class="chip' + (byId(o.judges)[j].chair ? ' chair' : '') + '">' + esc(judgeName(j)) + '</span>'; }).join('') + '</div>';
    h += '<details class="paste"><summary>Choose the panel by hand</summary><div>' + avail.map(function (j) {
      return '<label class="check"><input type="checkbox" data-finaljudge="' + esc(j.id) + '"' + (fin.panel.indexOf(j.id) >= 0 ? ' checked' : '') + '> ' + esc(j.name) + ' <span class="muted">' + esc(j.organisation) + '</span></label>';
    }).join('') + '<button type="button" class="link-btn" id="final-auto">Go back to choosing automatically</button></div></details></div></div>';
    h += issuesHtml(fin.problems, 'final', 4);
    el.innerHTML = h;
  }

  // ------------------------------------------------------------------
  // 3. Score sheets
  // ------------------------------------------------------------------
  function fillRubric() {
    var f = S.project.format;
    $('#rubric-list').innerHTML = (f.rubric || []).map(function (c, i) {
      return '<div class="crit-row"><label>Criterion <input type="text" value="' + esc(c.name) + '" data-crit="' + i + '" data-k="name"></label><label>Weight <input type="number" min="0" max="100" value="' + esc(c.weight) + '" data-crit="' + i + '" data-k="weight"></label><label>Out of <input type="number" min="1" max="100" value="' + esc(c.max) + '" data-crit="' + i + '" data-k="max"></label><button type="button" class="x" data-rmcrit="' + i + '" aria-label="Remove ' + esc(c.name) + '">&times;</button></div>';
    }).join('');
  }
  function renderScores() {
    var o = S.out, f = o.format;
    var jb = byId(o.judges), tb = byId(o.teams);
    // files
    var LAYOUT = { wide: 'one column per criterion', long: 'one row per mark', total: 'totals', matrix: 'grid of totals', none: 'not read' };
    $('#score-files').innerHTML = S.project.sources.scores.length ? '<ul class="issues">' + o.scoreFiles.map(function (sf, i) {
      return '<li class="issue ' + (sf.count ? 'ok' : 'error') + '"><span class="tag">' + (sf.count ? 'Read' : 'Fix') + '</span><span><strong>' + esc(sf.name) + '</strong>: ' + plural(sf.count, 'sheet') + ' (' + esc(LAYOUT[sf.layout] || sf.layout) + '). <button type="button" class="link-btn" data-rmscore="' + i + '">Remove</button></span></li>';
    }).join('') + '</ul>' + o.scoreFiles.map(function (sf, i) { return issuesHtml(sf.issues, 'sf' + i, 4); }).join('') : '<p class="muted">No score sheets yet.</p>';
    // type-in form
    var ts = $('#ts-judge'), tt = $('#ts-team');
    var keepJ = ts.value, keepT = tt.value;
    ts.innerHTML = o.judges.map(function (j) { return '<option value="' + esc(j.id) + '">' + esc(j.name) + '</option>'; }).join('');
    if (keepJ && jb[keepJ]) ts.value = keepJ;
    var typed = {};
    $$('#ts-marks [data-mark]').forEach(function (el) { typed[el.getAttribute('data-mark')] = el.value; });
    var inFinal = $('#ts-round').value === 'Final' && o.final;
    var mine = inFinal ? o.final.order.slice() : o.schedule && o.schedule.byJudge[ts.value] ? [].concat.apply([], o.schedule.byJudge[ts.value].map(function (s) { return s.teams.map(function (x) { return x.teamId; }); })) : [];
    var teamOrder = mine.concat(o.teams.map(function (t) { return t.id; }).filter(function (id) { return mine.indexOf(id) < 0; }));
    var opts = function (ids) { return ids.map(function (id) { return '<option value="' + esc(id) + '">' + esc(tb[id].name) + '</option>'; }).join(''); };
    var others = teamOrder.slice(mine.length);
    tt.innerHTML = mine.length ? '<optgroup label="' + (inFinal ? 'In the final' : 'On their panel') + '">' + opts(mine) + '</optgroup>' + (others.length ? '<optgroup label="Other teams">' + opts(others) + '</optgroup>' : '') : opts(others);
    if (keepT && tb[keepT]) tt.value = keepT;
    $('#ts-marks').innerHTML = f.rubric.map(function (c) { return '<label>' + esc(c.name) + ' <span class="muted">0 to ' + c.max + '</span><input inputmode="decimal"  type="number" min="0" max="' + c.max + '" step="0.5" data-mark="' + esc(c.id) + '"></label>'; }).join('');
    $$('#ts-marks [data-mark]').forEach(function (el) { el.value = typed[el.getAttribute('data-mark')] || ''; });
    // checks
    var checks = [];
    var res = o.heatResults;
    // one line for each judge who owes sheets, so a whole panel's worth does not bury the rest
    var owing = {}, owers = [];
    if (S.project.sources.scores.length) (o.missing || []).forEach(function (m) { if (!owing[m.judgeId]) { owing[m.judgeId] = []; owers.push(m.judgeId); } owing[m.judgeId].push(m); });
    owers.forEach(function (id) {
      var ms = owing[id], m = ms[0];
      var act = function (label) { return ' <button type="button" class="link-btn" data-typesheet="' + esc(m.judgeId + '|' + m.teamId) + '">' + label + '</button>'; };
      if (ms.length === 1) checks.push({ level: 'warn', message: 'Missing: ' + jb[id].name + '’s sheet for ' + tb[m.teamId].name + ' (' + m.info.room + ', ' + clock(m.info.start) + '). Chase it, or the team is scored on its other judges only.', act: act('Type it in') });
      else checks.push({ level: 'warn', message: 'Missing: ' + ms.length + ' of ' + jb[id].name + '’s sheets, for ' + listText(ms.map(function (x) { return tb[x.teamId].name; })) + '. Chase them, or these teams are scored on their other judges only.', act: act('Type them in') });
    });
    (o.finalMissing || []).forEach(function (m) { if (o.finalScored && o.finalScored.length) checks.push({ level: 'warn', message: 'Missing from the final: ' + jb[m.judgeId].name + '’s sheet for ' + tb[m.teamId].name + '.' }); });
    if (res) res.outliers.forEach(function (x) { checks.push({ level: 'error', message: 'Check this sheet: ' + jb[x.judgeId].name + ' gave ' + tb[x.teamId].name + ' ' + fmt1(x.pct) + '%, about ' + fmt1(Math.abs(x.resid)) + ' points ' + (x.resid < 0 ? 'below' : 'above') + ' what the team’s other judges and this judge’s usual marking suggest (' + fmt1(x.expected) + '%). Usually a typing slip' + (x.line ? ' (row ' + x.line + ')' : '') + '.' }); });
    checks = checks.concat(o.issues.scores);
    var want = expectedCount(), used = res ? res.n : 0;
    var hdr = res && res.n ? '<div class="tally" aria-hidden="true"><span style="width:' + (want ? Math.min(100, used / want * 100) : 100).toFixed(1) + '%"></span></div><p class="summary-line">' + res.n + ' heat sheets used out of ' + want + ' expected' + (o.finalScored && o.finalScored.length ? '; ' + o.finalScored.length + ' final sheets' : '') + '. Typical disagreement between judges: about ' + fmt1(res.sigma) + ' points.</p>' : '';
    $('#score-checks').innerHTML = (used ? '<h3 class="big-line">' + used + ' of ' + want + ' sheets in <span class="h-sub">' + (checks.length ? plural(checks.filter(function (c) { return c.level !== 'info'; }).length, 'thing') + ' to look at' : 'nothing to chase') + '</span></h3>' : '<h3>No score sheets yet</h3>') + hdr + (checks.length ? issuesHtml(checks, 'scorechecks', 5) : '<p class="muted">' + (used ? 'Nothing to chase.' : (want ? plural(want, 'sheet') + ' to come from the heats. ' : '') + 'Drop in the judges’ files below, or type paper sheets in. What is missing or looks wrong is then listed here.') + '</p>');
    renderBoard();
    renderTendencies();
  }
  // One pine ramp, light for low marks and deep for high ones. It steps across the middle so
  // that ink text on the light half and white text on the deep half both stay easy to read.
  var SCORE_DARK = 68;
  function mix(a, b, t) {
    var pa = [1, 3, 5].map(function (i) { return parseInt(a.substr(i, 2), 16); });
    var pb = [1, 3, 5].map(function (i) { return parseInt(b.substr(i, 2), 16); });
    return 'rgb(' + pa.map(function (v, i) { return Math.round(v + (pb[i] - v) * t); }).join(',') + ')';
  }
  function scoreColour(p) {
    if (p == null) return 'transparent';
    if (p <= SCORE_DARK) return mix('#eaf3f0', '#9cc0b3', Math.max(0, Math.min(1, (p - 35) / (SCORE_DARK - 35))));
    return mix('#3b7564', '#123a2f', Math.max(0, Math.min(1, (p - SCORE_DARK) / (90 - SCORE_DARK))));
  }
  function renderBoard() {
    var o = S.out, el = $('#score-board');
    if (!o.schedule) { el.innerHTML = '<h3>Who has scored whom</h3><p class="muted">Make the draw to see which judge should score which team.</p>'; return; }
    var exp = {};
    o.schedule.rows.forEach(function (r) { if (r.teamId) r.panel.forEach(function (j) { exp[j + '|' + r.teamId] = true; }); });
    var got = {};
    (o.scored || []).forEach(function (x) { if (x.round === 'heats') got[x.judgeId + '|' + x.teamId] = x; });
    var flag = {};
    if (o.heatResults) o.heatResults.outliers.forEach(function (x) { flag[x.judgeId + '|' + x.teamId] = true; });
    var teams = o.schedule.rows.filter(function (r) { return r.teamId; }).map(function (r) { return r.teamId; });
    var tb = byId(o.teams);
    var h = '<h3>Who has scored whom <span class="h-sub">heats, each sheet as a percentage</span></h3>' + (teams.length > 6 ? '<p class="help phone-only">Swipe sideways to see all ' + teams.length + ' teams.</p>' : '') + '<div class="table-wrap"><table class="board"><thead><tr><th></th>' + teams.map(function (t) { return '<th class="rot" scope="col"><span>' + esc(tb[t].name) + '</span></th>'; }).join('') + '</tr></thead><tbody>';
    o.judges.forEach(function (j) {
      if (!teams.some(function (t) { return exp[j.id + '|' + t] || got[j.id + '|' + t]; })) return;
      h += '<tr><td class="rowname">' + esc(j.name) + '</td>' + teams.map(function (t) {
        var k = j.id + '|' + t, g = got[k];
        if (g) return '<td><span class="c' + (flag[k] ? ' flag' : '') + (g.excluded ? ' excluded' : '') + '" style="background:' + scoreColour(g.pct) + ';' + (g.pct > SCORE_DARK ? 'color:#fff' : 'color:' + C.ink) + '" title="' + esc(j.name + ' for ' + tb[t].name + ': ' + fmt1(g.pct) + '%') + '">' + Math.round(g.pct) + '</span></td>';
        if (exp[k]) return '<td><span class="c missing" title="' + esc('Missing: ' + j.name + ' for ' + tb[t].name) + '">?</span></td>';
        return '<td><span class="c none"></span></td>';
      }).join('') + '</tr>';
    });
    h += '</tbody></table></div><div class="legend"><span><i style="background:' + scoreColour(40) + '"></i>low marks</span><span><i style="background:' + scoreColour(80) + '"></i>high marks</span><span><i style="background:#fff;border-color:' + C.berry + ';border-style:dashed"></i>missing</span><span><i style="border:2px solid ' + C.berry + '"></i>check this sheet</span></div>';
    el.innerHTML = h;
  }
  function renderTendencies() {
    var o = S.out, el = $('#tendencies');
    var res = o.heatResults;
    if (!res || !res.n) { el.innerHTML = '<h3>Tough and lenient judges</h3><p class="muted">Each judge&rsquo;s tendency appears once their sheets are in.</p>'; return; }
    var js = res.judges.slice().sort(function (a, b) { return a.severity - b.severity; });
    var w = Math.max(280, cardWidth(el));
    var narrow = w < 520;
    var labelW = narrow ? 0 : 160;
    var rowH = narrow ? 44 : 30;
    var top = 30, hgt = top + js.length * rowH + 30;
    var lo = Math.min(-6, Math.floor(Math.min.apply(null, js.map(function (j) { return j.lo; })) - 1));
    var hi = Math.max(6, Math.ceil(Math.max.apply(null, js.map(function (j) { return j.hi; })) + 1));
    var x0 = labelW + 12, x1 = w - 12;
    var X = function (v) { return x0 + (v - lo) / (hi - lo) * (x1 - x0); };
    var svg = '<svg viewBox="0 0 ' + w + ' ' + hgt + '" role="img" aria-label="Each judge’s tendency in points, with a 95% range">';
    svg += '<text x="' + X(lo) + '" y="16" font-size="13">← tougher</text><text x="' + X(hi) + '" y="16" font-size="13" text-anchor="end">more generous →</text>';
    for (var g = Math.ceil(lo / 5) * 5; g <= hi; g += 5) {
      svg += '<line x1="' + X(g) + '" x2="' + X(g) + '" y1="' + (top - 6) + '" y2="' + (hgt - 24) + '" stroke="' + (g === 0 ? C.ink : C.rule) + '" stroke-width="1"' + (g === 0 ? '' : ' stroke-dasharray="3 4"') + '/>';
      svg += '<text x="' + X(g) + '" y="' + (hgt - 8) + '" font-size="13" text-anchor="middle">' + (g > 0 ? '+' : g < 0 ? '−' : '') + Math.abs(g) + '</text>';
    }
    js.forEach(function (j, i) {
      var y = top + i * rowH + (narrow ? 26 : rowH / 2);
      var col = j.severity < -1.5 ? C.berry : j.severity > 1.5 ? C.sageInk : C.muted;
      if (narrow) svg += '<text x="' + x0 + '" y="' + (y - 12) + '" font-size="14">' + esc(j.name) + ' · ' + plural(j.n, 'sheet') + '</text>';
      else svg += '<text x="' + (labelW) + '" y="' + (y + 4) + '" font-size="14" text-anchor="end">' + esc(j.name.length > 20 ? j.name.slice(0, 19) + '…' : j.name) + '</text>';
      svg += '<line x1="' + X(j.lo) + '" x2="' + X(j.hi) + '" y1="' + y + '" y2="' + y + '" stroke="' + col + '" stroke-width="4" stroke-linecap="round" opacity=".28"/>';
      svg += '<circle cx="' + X(j.severity) + '" cy="' + y + '" r="6" fill="' + col + '"/>';
      svg += '<text x="' + (j.severity < 0 ? X(j.hi) + 8 : X(j.lo) - 8) + '" y="' + (y + 4) + '" font-size="13" text-anchor="' + (j.severity < 0 ? 'start' : 'end') + '">' + FH.signed1(j.severity) + '</text>';
    });
    svg += '</svg>';
    var tough = js[0], soft = js[js.length - 1];
    el.innerHTML = '<h3>Tough and lenient judges</h3><p class="muted">Points each judge gives above or below the field for the same quality of work, with a 95% range.</p><div class="chart">' + svg + '</div>' +
      '<p>' + esc(tough.name) + ' marks hardest (' + '−' + fmt1(Math.abs(tough.severity)) + ' points); ' + esc(soft.name) + ' most generously (+' + fmt1(soft.severity) + '). Teams who drew tougher judges are lifted in the fair score, and vice versa.</p>';
  }

  // ------------------------------------------------------------------
  // 4. Results
  // ------------------------------------------------------------------
  var METHOD_SHORT = { adjusted: 'Fair score', raw: 'Plain average', z: 'Standardised', ranks: 'Rankings' };
  function fillResultsForm() {
    var f = S.out.format;
    $('#method-seg').innerHTML = Object.keys(FH.METHODS).map(function (m) {
      return '<button type="button" role="radio" aria-checked="' + (f.method === m) + '" data-method="' + m + '" title="' + esc(FH.METHODS[m]) + '">' + esc(METHOD_SHORT[m]) + '</button>';
    }).join('');
    $('#f-adv-mode').value = f.advance.mode;
    $('#f-adv-count').value = f.advance.count;
    $('#f-adv-perroom').value = f.advance.perRoom;
    $('#perroom-wrap').hidden = f.advance.mode !== 'per-room';
    $('#f-tiebreak').innerHTML = '<option value="">the plain average</option>' + f.rubric.map(function (c) { return '<option value="' + esc(c.id) + '">' + esc(c.name) + '</option>'; }).join('');
    $('#f-tiebreak').value = f.tieBreak || '';
    var sh = String(f.shrink);
    if (!$('#f-shrink option[value="' + sh + '"]')) $('#f-shrink').insertAdjacentHTML('beforeend', '<option value="' + esc(sh) + '">' + esc(sh) + '</option>');
    $('#f-shrink').value = sh;
    $('#f-exclude').checked = f.excludeConflicted !== false;
  }
  function renderResults() {
    var o = S.out, f = o.format;
    var res = o.heatResults;
    fillResultsFormLight();
    if (!res || !res.n) {
      $('#results-verdict').innerHTML = '<div class="verdict calm"><h3>No marks yet</h3><p>Bring in the judges&rsquo; score sheets and the standings appear here, with who goes through and how sure you can be.</p><button type="button" class="btn btn-primary" data-go="scores">Go to score sheets</button></div>';
      $('#results-controls').hidden = true;
      $('#standings').innerHTML = ''; $('#method-compare').innerHTML = ''; $('#final-results').innerHTML = '';
      return;
    }
    $('#results-controls').hidden = false;
    var d = o.decision, method = f.method;
    var tb = byId(o.teams);
    var ranked = FH.rankBy(res, method, f.tieBreak);
    var byTeam = {};
    res.teams.forEach(function (t) { byTeam[t.teamId] = t; });
    // verdict
    var parts = [];
    var names = d.through.map(teamName);
    parts.push('<p><strong>' + esc(listText(names)) + '</strong> ' + (names.length === 1 ? 'goes' : 'go') + ' through' + (f.final.enabled ? ' to the final' : '') + ', ranked by ' + esc(FH.METHODS[method].toLowerCase()) + '.</p>');
    var onlyHere = d.disputed.filter(function (x) { return d.through.indexOf(x.teamId) >= 0 && x.under.indexOf('raw') < 0; });
    var lostHere = d.disputed.filter(function (x) { return d.through.indexOf(x.teamId) < 0 && x.under.indexOf('raw') >= 0; });
    if (method !== 'raw' && (onlyHere.length || lostHere.length)) {
      parts.push('<p>' + (onlyHere.length ? esc(listText(onlyHere.map(function (x) { return teamName(x.teamId); }))) + ' ' + (onlyHere.length === 1 ? 'is' : 'are') + ' through only once judges&rsquo; tendencies are allowed for' : '') + (lostHere.length ? (onlyHere.length ? '; on the plain average ' : 'On the plain average ') + esc(listText(lostHere.map(function (x) { return teamName(x.teamId); }))) + ' would have gone instead' : '') + '. Open a team below to see why.</p>');
    }
    d.closeCalls.forEach(function (c) {
      var a = byTeam[c.inId], b = byTeam[c.outId];
      if (c.tied) {
        var how = c.resolvedBy === 'tieBreak' ? 'settled by your tie-break, ' + esc(critName(f.tieBreak)) + ' (' + fmt1(a.criteria[f.tieBreak]) + ' against ' + fmt1(b.criteria[f.tieBreak]) + ')' : c.resolvedBy === 'raw' ? 'settled by the plain average (' + fmt1(a.raw) + ' against ' + fmt1(b.raw) + ')' : 'and nothing separates them, so only alphabetical order put ' + esc(a.name) + ' through: the judges should decide';
        parts.push('<p><strong>Tied for the last place:</strong> ' + esc(a.name) + ' and ' + esc(b.name) + ' have the same ' + esc(METHOD_SHORT[method].toLowerCase()) + ', ' + how + '.</p>');
      } else {
        parts.push('<p><strong>Too close to call:</strong> ' + esc(a.name) + ' (last through) is ' + fmt1(c.gap) + ' points ahead of ' + esc(b.name) + ', less than the ' + fmt1(c.noise) + ' points of judging noise between them. Consider a judges&rsquo; conference before announcing.</p>');
      }
    });
    var ch = chancesFor(res, 'heats');
    var lastIn = d.through.slice().sort(function (a, b) { return ch.through[a] - ch.through[b]; })[0];
    var bestOut = ranked.filter(function (t) { return d.through.indexOf(t.teamId) < 0; }).sort(function (a, b) { return ch.through[b.teamId] - ch.through[a.teamId]; })[0];
    if (lastIn && bestOut) {
      var solid = d.through.filter(function (id) { return ch.through[id] / ch.runs >= 0.9; });
      parts.push('<p><strong>How sure:</strong> if the same judges marked again, with their usual tendencies and the disagreement seen today, ' +
        (solid.length ? esc(listText(solid.map(teamName))) + ' would go through in at least 9 runs out of 10, but ' : '') +
        esc(teamName(lastIn)) + ' only ' + pct(ch.through[lastIn], ch.runs) + ' of the time, and ' + esc(bestOut.name) + ' ' + pct(ch.through[bestOut.teamId], ch.runs) + '. ' +
        (d.closeCalls.length || ch.through[lastIn] / ch.runs < 0.6 ? 'Treat that place as open.' : 'The result is fairly settled.') + '</p>');
    }
    var stamp = d.closeCalls.length ? (d.closeCalls[0].tied ? 'Tie at the cut' : 'Too close to call') : (lastIn && ch.through[lastIn] / ch.runs < 0.6 ? 'Not settled' : 'Clear cut');
    var due = o.missing ? o.missing.length : 0;
    if (due) parts.splice(1, 0, '<p class="provisional">' + (o.finalResults && o.finalResults.n ? 'Decided with ' + plural(due, 'heat sheet') + ' missing.' : '<strong>Not final yet:</strong> ' + plural(due, 'score sheet') + ' still missing.') + ' <button type="button" class="link-btn" data-go="scores">See which</button></p>');
    var lead = parts.shift().replace(/^<p>/, '<p class="through-names">');
    $('#results-verdict').innerHTML = '<div class="verdict' + (d.closeCalls.length ? '' : ' calm') + '"><p class="big-stamp">' + stamp + '</p>' + lead + parts.join('') + '</div>';
    // standings
    var vals = ranked.map(function (t) { return t[method]; });
    var lo = Math.floor(Math.min.apply(null, ranked.map(function (t) { return t[method] - (method === 'ranks' ? 0 : t.se); })) / 5) * 5;
    var hi = Math.ceil(Math.max.apply(null, ranked.map(function (t) { return t[method] + (method === 'ranks' ? 0 : t.se); })) / 5) * 5;
    if (hi - lo < 10) { hi += 5; lo -= 5; }
    var P = function (v) { return ((v - lo) / (hi - lo) * 100).toFixed(2) + '%'; };
    var lastIn = -1;
    ranked.forEach(function (t, i) { if (d.through.indexOf(t.teamId) >= 0) lastIn = i; });
    if (!byTeam[S.selTeam] && S.selTeam !== '') S.selTeam = onlyHere.length ? onlyHere[0].teamId : ranked[0].teamId;
    var room = lastIn + 3;
    var h = '<div class="table-wrap"><table class="standings-table"><thead><tr><th class="num">#</th><th>Team</th><th class="bar-cell">' + esc(METHOD_SHORT[method]) + (method === 'ranks' ? ' (percentile)' : ' &plusmn; noise') + '</th><th class="num">Score</th>' + (method !== 'raw' ? '<th class="num hide-phone">Plain</th>' : '') + '<th class="num hide-phone">Judges</th><th class="num" title="How often the team goes through if the judging is re-run 200 times">Chance through</th><th><span class="sr-only">Status</span></th></tr></thead><tbody>';
    ranked.forEach(function (t, i) {
      var through = d.through.indexOf(t.teamId) >= 0;
      var flagged = d.closeCalls.some(function (c) { return c.inId === t.teamId || c.outId === t.teamId; });
      var v = t[method];
      var bar = '<div class="track">' +
        (method !== 'ranks' ? '<span style="position:absolute;top:8px;height:6px;border-radius:3px;left:' + P(v - t.se) + ';width:calc(' + P(v + t.se) + ' - ' + P(v - t.se) + ');background:' + (through ? C.sageSoft : C.rule) + '"></span>' : '') +
        (method === 'adjusted' && Math.abs(t.raw - v) > 0.05 ? '<span title="plain average" style="position:absolute;top:3px;width:2px;height:16px;left:' + P(t.raw) + ';background:' + C.berry + '"></span>' : '') +
        '<span style="position:absolute;top:4px;width:14px;height:14px;margin-left:-7px;border-radius:50%;left:' + P(v) + ';background:' + (through ? C.sageInk : C.paper) + ';border:2px solid ' + (through ? C.sageInk : C.muted) + '"></span></div>';
      var shift = method !== 'raw' && method !== 'ranks' ? v - t.raw : 0;
      h += '<tr class="standing-row' + (S.selTeam === t.teamId ? ' sel' : '') + (i === lastIn ? ' cut' : '') + (i >= room && !S.more.standings ? ' beyond' : '') + '" data-team="' + esc(t.teamId) + '" tabindex="0" aria-expanded="' + (S.selTeam === t.teamId) + '" aria-label="' + esc(t.name + ', place ' + (i + 1) + ': why it sits there') + '">' +
        '<td class="num place">' + (i + 1) + '</td><td class="team-cell"><strong>' + esc(t.name) + '</strong><br><span class="muted small">' + esc(o.roomOf[t.teamId] || '') + (tb[t.teamId].institution ? ' &middot; ' + esc(tb[t.teamId].institution) : '') + '</span></td>' +
        '<td class="bar-cell">' + bar + '</td><td class="num score-cell"><strong>' + fmt1(v) + '</strong>' + (shift ? '<br><span class="shift ' + (shift > 0 ? 'up' : 'down') + ' small">' + (shift > 0 ? '+' : '−') + fmt1(Math.abs(shift)) + '</span>' : '') + '</td>' +
        (method !== 'raw' ? '<td class="num hide-phone">' + fmt1(t.raw) + '</td>' : '') + '<td class="num hide-phone">' + t.n + '</td>' +
        '<td class="num chance">' + chanceCell(ch.through[t.teamId], ch.runs) + '</td>' +
        '<td class="tags-cell">' + (through ? '<span class="tag-stamp through">' + (f.final.enabled ? 'Final' : 'Through') + '</span>' : '') + (flagged ? ' <span class="tag-stamp flag">' + (d.closeCalls[0].tied ? 'tied' : 'close call') + '</span>' : '') + '</td></tr>';
      if (S.selTeam === t.teamId) h += '<tr class="detail-row"><td colspan="' + (method === 'raw' ? 7 : 8) + '"><div id="team-detail"></div></td></tr>';
    });
    h += '</tbody></table></div>' + (ranked.length > room ? '<button type="button" class="link-btn phone-only" data-more="standings">' + (S.more.standings ? 'Show fewer' : 'Show all ' + ranked.length + ' teams') + '</button>' : '') + '<div class="legend"><span><i style="background:' + C.sageInk + ';border-color:' + C.sageInk + ';border-radius:50%;width:12px;height:12px"></i>through</span><span><i style="background:' + C.paper + ';border-color:' + C.muted + ';border-radius:50%;width:12px;height:12px"></i>not through</span>' + (method !== 'ranks' ? '<span><i style="background:' + C.sageSoft + ';border:0;height:6px"></i>typical judging noise either way</span>' : '') + (method === 'adjusted' ? '<span><i style="width:2px;height:14px;border:0;background:' + C.berry + '"></i>plain average</span>' : '') + '</div>';
    $('#standings').innerHTML = h;
    renderTeamDetail();
    renderMethodCompare(ranked);
    renderFinalResults();
    renderSeries();
  }
  function sameRound(a, b) { return JSON.stringify(a.sources.scores) === JSON.stringify(b.sources.scores) && JSON.stringify(a.sources.teams) === JSON.stringify(b.sources.teams); }
  function seriesProjects() {
    var list = S.series.map(function (x) { return x.project; });
    S.seriesSelf = S.series.filter(function (x) { return sameRound(x.project, S.project); })[0] || null;
    if ($('#series-include') && $('#series-include').checked && S.out.heatResults && S.out.heatResults.n && !S.seriesSelf) list.push(S.project);
    return list;
  }
  function renderSeries() {
    var el = $('#series-out');
    if (!el) return;
    var files = S.series.map(function (x, i) { return '<li class="issue info"><span class="tag">Round ' + (i + 1) + '</span><span>' + esc(x.name) + ' <button type="button" class="link-btn" data-rmseries="' + i + '">Remove</button></span></li>'; }).join('');
    var projects = seriesProjects();
    if (projects.length < 2) {
      el.innerHTML = (files ? '<ul class="issues">' + files + '</ul>' : '') + '<p class="muted">Add at least one earlier round to see the series.</p>';
      return;
    }
    var top = Math.max(1, parseInt($('#series-top').value, 10) || 4);
    var key = JSON.stringify([S.series.map(function (x) { return x.name; }), $('#series-include').checked, top, S.out.format.shrink, S.out.heatResults ? S.out.heatResults.n : 0]);
    if (!S.seriesCache || S.seriesCache.key !== key) S.seriesCache = { key: key, value: FH.seriesResults(projects, { top: top, shrink: S.out.format.shrink }) };
    var sr = S.seriesCache.value;
    var h = '<ul class="issues">' + files + ($('#series-include').checked && !S.seriesSelf ? '<li class="issue info"><span class="tag">Round ' + projects.length + '</span><span>This competition (' + esc(S.out.format.eventName) + ')</span></li>' : '') + '</ul>';
    if ($('#series-include').checked && S.seriesSelf) h += '<p class="muted">' + esc(S.seriesSelf.name) + ' is this competition, so it is counted once.</p>';
    h += issuesHtml(sr.problems.map(function (m) { return { level: 'warn', message: m }; }), 'series', 3);
    if (!sr.teams.length) { el.innerHTML = h; return; }
    if (sr.cut) {
      h += '<div class="explain">' + (sr.cut.close ? '<strong>Too close to call for the last place:</strong> ' + esc(sr.cut.inName) + ' is ' + fmt1(sr.cut.gap) + ' points ahead of ' + esc(sr.cut.outName) + ' across the series, within the ' + fmt1(sr.cut.noise) + ' points of judging noise. A deciding round, or the judges&rsquo; view, should settle it.' : 'The top ' + sr.cut.top + ' are clear: ' + esc(sr.cut.inName) + ' is ' + fmt1(sr.cut.gap) + ' points ahead of ' + esc(sr.cut.outName) + ', more than the ' + fmt1(sr.cut.noise) + ' points of judging noise.') +
        (sr.cut.plainIn && sr.cut.plainIn.length ? ' <strong>What the fitting changed:</strong> averaging each team&rsquo;s plain round averages would have selected ' + esc(listText(sr.cut.plainIn)) + ' instead of ' + esc(listText(sr.cut.plainOut)) + '.' : ' Plain averages of each round would have picked the same teams.') + '</div>';
    }
    h += '<div class="table-wrap"><table><thead><tr><th class="num">#</th><th>Team</th>' + sr.rounds.map(function (r) { return '<th class="num" title="' + esc(r.label) + '">R' + (r.index + 1) + '</th>'; }).join('') + '<th class="num">Across rounds</th><th></th></tr></thead><tbody>' +
      sr.teams.map(function (t, i) {
        return '<tr' + (i === top - 1 ? ' class="cut-row"' : '') + '><td class="num place">' + (i + 1) + '</td><td><strong>' + esc(t.name) + '</strong><br><span class="muted small">' + plural(t.roundsPlayed, 'round') + ', ' + plural(t.n, 'sheet') + '</span></td>' +
          t.byRound.map(function (x) { return '<td class="num">' + (x ? fmt1(x.score) : '<span class="muted">–</span>') + '</td>'; }).join('') +
          '<td class="num"><strong>' + fmt1(t.strength) + '</strong><br><span class="muted small">&plusmn; ' + fmt1(t.se) + '</span></td><td>' + (i < top ? '<span class="tag-stamp through">Selected</span>' : '') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
    var hardest = sr.rounds.filter(function (r) { return r.difficulty != null; }).slice().sort(function (p, q) { return q.difficulty - p.difficulty; });
    if (hardest.length > 1) h += '<p>Hardest round: ' + esc(hardest[0].label) + ' (' + fmt1(Math.abs(hardest[0].difficulty - hardest[hardest.length - 1].difficulty)) + ' points harder than ' + esc(hardest[hardest.length - 1].label) + '). Judges across the series, toughest first: ' + esc(sr.judges.map(function (j) { return j.name + ' ' + FH.signed1(j.tendency); }).join(', ')) + '.</p>';
    h += '<div class="row-actions"><button type="button" class="btn btn-small" id="series-csv">Download the series table (CSV)</button></div>';
    el.innerHTML = h;
  }
  function addSeriesFiles(files) {
    var left = files.length;
    files.forEach(function (file) {
      readFile(file, function (text, err) {
        if (err) toast(err);
        else {
          try {
            var pr = FH.loadProject(text);
            var twin = S.series.filter(function (x) { return sameRound(x.project, pr); })[0];
            if (twin) toast(file.name + ' is the same round as ' + twin.name + ', so it was not added again');
            else S.series.push({ name: file.name, project: pr });
          } catch (e) { toast(file.name + ': ' + e.message); }
        }
        left -= 1;
        if (!left) { S.seriesCache = null; renderSeries(); }
      });
    });
  }
  // Chances from re-running the judging, cached because they take a moment to compute.
  function chancesFor(res, round) {
    var o = S.out, f = o.format;
    var adv = round === 'final' ? { mode: 'overall', count: 1, perRoom: 0 } : f.advance;
    var keyStr = JSON.stringify([round, res.teams.map(function (t) { return [t.teamId, t.adjusted, t.judges.map(function (x) { return x.severity; })]; }), res.sigma, f.method, adv, f.shrink]);
    S.chanceCache = S.chanceCache || {};
    if (S.chanceCache[round] && S.chanceCache[round].key === keyStr) return S.chanceCache[round].value;
    var value = FH.advanceChances(res, { teams: o.teams, judges: o.judges, shrink: f.shrink, method: f.method, advance: adv, roomOf: o.roomOf }, 200, 1);
    S.chanceCache[round] = { key: keyStr, value: value };
    return value;
  }
  function pct(n, runs) { return Math.round(n / runs * 100) + '%'; }
  function chanceCell(n, runs) { return '<span class="chance-num">' + pct(n, runs) + '</span><span class="chance-track" aria-hidden="true"><span style="width:' + (n / runs * 100).toFixed(1) + '%"></span></span>'; }
  function fillResultsFormLight() {
    var f = S.out.format;
    $$('#method-seg button').forEach(function (b) { b.setAttribute('aria-checked', b.getAttribute('data-method') === f.method ? 'true' : 'false'); });
    $('#perroom-wrap').hidden = f.advance.mode !== 'per-room';
  }
  function critName(id) { var c = S.out.format.rubric.filter(function (x) { return x.id === id; })[0]; return c ? c.name : id; }
  function renderTeamDetail() {
    var o = S.out, el = $('#team-detail');
    if (!el) return;
    var res = o.heatResults, tr = res.teams.filter(function (t) { return t.teamId === S.selTeam; })[0];
    if (!tr) { el.innerHTML = ''; return; }
    var jb = byId(o.judges);
    var fb = FH.feedbackFor(o, tr.teamId);
    var h = '<div class="why"><h4>Why ' + esc(tr.name) + ' sits here</h4>';
    h += '<p class="explain">' + esc(FH.explainTeam(tr, res, jb)) + '</p>';
    h += '<table class="mini"><thead><tr><th>Judge</th><th class="num">Sheet</th><th class="num">Their tendency</th><th class="num">Sheet without it</th></tr></thead><tbody>' + tr.judges.map(function (x) {
      return '<tr><td>' + esc(jb[x.judgeId].name) + '</td><td class="num">' + fmt1(x.pct) + '</td><td class="num">' + FH.signed1(x.severity) + '</td><td class="num"><strong>' + fmt1(x.pct - x.severity) + '</strong></td></tr>';
    }).join('') + '</tbody></table></div>';
    if (fb && fb.scored) {
      h += '<div class="why-marks"><h4>Marks against the median team</h4><div class="crit-bars">' + fb.criteria.map(function (c) {
        if (c.mine == null) return '';
        var pc = function (v) { return (v / c.max * 100).toFixed(1) + '%'; };
        return '<div><div class="crit-head"><span>' + esc(c.name) + (c.label ? ' <span class="tag-stamp ' + (c.label === 'strength' ? 'through' : 'flag') + '">' + esc(c.label) + '</span>' : '') + '</span><span class="mono">' + fmt1(c.mine) + ' / ' + c.max + '</span></div>' +
          '<div class="crit-track"><span style="width:' + pc(c.mine) + '"></span><i title="median" style="left:' + pc(c.median) + '"></i></div></div>';
      }).join('') + '</div><div class="legend"><span><i style="background:' + C.sage + ';border:0;height:8px"></i>this team</span><span><i style="background:' + C.ink + ';border:0;width:2px;height:14px"></i>median team</span></div></div>';
    }
    el.innerHTML = h;
  }
  function renderMethodCompare(ranked) {
    var o = S.out, d = o.decision, el = $('#method-compare');
    var ms = Object.keys(FH.METHODS);
    var interesting = ranked.filter(function (t) { return ms.some(function (m) { return d.under[m].indexOf(t.teamId) >= 0; }); });
    var agree = d.disputed.length === 0;
    var h = '<h3>Would another method change it?</h3><p class="muted">Who goes through under each way of combining the judges&rsquo; marks. ' + (agree ? 'All four agree.' : 'They disagree about ' + plural(d.disputed.length, 'team') + '. The fair score is the one to trust when judges move between rooms; the others are shown so nobody has to take it on faith.') + '</p>';
    h += '<div class="table-wrap"><table class="method-grid"><thead><tr><th>Team</th>' + ms.map(function (m) { return '<th>' + esc(METHOD_SHORT[m]) + '</th>'; }).join('') + '</tr></thead><tbody>' + interesting.map(function (t) {
      return '<tr><td>' + esc(t.name) + '</td>' + ms.map(function (m) { var y = d.under[m].indexOf(t.teamId) >= 0; return '<td><span class="tick' + (y ? '' : ' no') + '" aria-label="' + (y ? 'through' : 'not through') + '">' + (y ? '&#10003;' : '') + '</span></td>'; }).join('') + '</tr>';
    }).join('') + '</tbody></table></div>';
    el.innerHTML = h;
  }
  function renderFinalResults() {
    var o = S.out, el = $('#final-results'), f = o.format;
    if (!f.final.enabled) { $('.outcome').classList.remove('won'); el.innerHTML = '<h3>The final</h3><p class="muted">No final this time: the heats standings are the result.</p>'; return; }
    $('.outcome').classList.toggle('won', !!(o.finalResults && o.finalResults.n));
    if (!o.final) { el.innerHTML = ''; return; }
    var fr = o.finalResults;
    if (!fr || !fr.n) {
      el.innerHTML = '<h3>The final</h3><p>' + esc(listText(o.final.order.map(teamName))) + ' present in ' + esc(o.final.room) + ' from ' + clock(o.final.timing.start) + ', in that order. Add the final panel&rsquo;s sheets (with &ldquo;Final&rdquo; in a Round column) to see the winners.</p>';
      return;
    }
    var ranked = FH.rankBy(fr, f.method, f.tieBreak);
    var w = ranked[0];
    var fch = chancesFor(fr, 'final');
    var h = '<div class="winner"><p class="eyebrow">Winners of the final</p><h3>' + esc(w.name) + '</h3><p>' + esc(byId(o.teams)[w.teamId].institution || '') + ' &middot; fair score ' + fmt1(w[f.method]) + ' from ' + plural(w.n, 'judge') + '</p></div>';
    h += '<div class="table-wrap"><table><thead><tr><th class="num">#</th><th>Team</th><th class="num">' + esc(METHOD_SHORT[f.method]) + '</th><th class="num hide-phone">Plain</th><th class="num hide-phone">Judges</th><th class="num">Chance of winning</th></tr></thead><tbody>' + ranked.map(function (t, i) {
      return '<tr><td class="num place">' + (i + 1) + '</td><td>' + esc(t.name) + '</td><td class="num">' + fmt1(t[f.method]) + '</td><td class="num hide-phone">' + fmt1(t.raw) + '</td><td class="num hide-phone">' + t.n + '</td><td class="num chance">' + chanceCell(fch.first[t.teamId], fch.runs) + '</td></tr>';
    }).join('') + '</tbody></table></div>';
    if (ranked.length > 1) {
      var gap = ranked[0][f.method] - ranked[1][f.method];
      var noise = Math.sqrt(ranked[0].se * ranked[0].se + ranked[1].se * ranked[1].se);
      h += '<p>Re-running the final&rsquo;s judging 200 times, ' + esc(w.name) + ' win ' + pct(fch.first[w.teamId], fch.runs) + ' of the time. ' + (gap < noise ? '<strong>Close:</strong> the winners are ' + fmt1(gap) + ' points ahead, within the ' + fmt1(noise) + ' points of judging noise. Every finalist was heard by the same panel, so the final panel&rsquo;s own discussion should settle it.' : 'The winners are ' + fmt1(gap) + ' points clear, more than the ' + fmt1(noise) + ' points of judging noise.') + '</p>';
    }
    el.innerHTML = h;
  }

  // ------------------------------------------------------------------
  // 5. Take away
  // ------------------------------------------------------------------
  function renderPapers() {
    var o = S.out, f = o.format;
    var have = !!o.schedule;
    var stamp = f.date ? f.date : 'competition';
    var tSel = S.paperTeam && byId(o.teams)[S.paperTeam] ? S.paperTeam : (o.teams[0] || {}).id;
    var jSel = S.paperJudge && byId(o.judges)[S.paperJudge] ? S.paperJudge : (o.judges[0] || {}).id;
    var fSel = S.paperFeedback && byId(o.teams)[S.paperFeedback] ? S.paperFeedback : (o.decision ? o.decision.ranked[0] : tSel);
    var teamOpts = function (sel) { return o.teams.map(function (t) { return '<option value="' + esc(t.id) + '"' + (t.id === sel ? ' selected' : '') + '>' + esc(t.name) + '</option>'; }).join(''); };
    var judgeOpts = o.judges.map(function (j) { return '<option value="' + esc(j.id) + '"' + (j.id === jSel ? ' selected' : '') + '>' + esc(j.name) + '</option>'; }).join('');
    var cards = [];
    function group(title) { cards.push('<h3 class="paper-group">' + title + '</h3>'); }
    function card(title, what, body, acts) {
      cards.push('<article class="paper-card"><div><h4>' + esc(title) + '</h4><p class="what">' + what + '</p><div class="acts">' + acts + '</div></div>' + (body ? '<div class="paper-look">' + body + '</div>' : '') + '</article>');
    }
    var dis = have ? '' : ' disabled';
    var tbP = byId(o.teams), jbP = byId(o.judges);
    var oopPrev = have ? '<table class="mini"><tbody>' + o.schedule.rows.filter(function (r) { return r.teamId; }).slice(0, 4).map(function (r) { return '<tr><td class="mono">' + clock(r.start) + '</td><td>' + esc(r.room) + '</td><td>' + esc(tbP[r.teamId].name) + '</td></tr>'; }).join('') + '<tr><td colspan="3" class="muted">and ' + (o.schedule.rows.filter(function (r) { return r.teamId; }).length - 4) + ' more' + (o.final ? ', then the final' : '') + '</td></tr></tbody></table>' : '';
    var sheetCount = 0;
    if (have) o.judges.forEach(function (j) { sheetCount += (o.schedule.byJudge[j.id] || []).length; });
    var ssPrev = have ? '<p class="summary-line">' + plural(sheetCount, 'printed sheet') + ' for the heats (one per judge per session)' + (o.final ? ' and ' + plural(o.final.panel.length, 'sheet') + ' for the final' : '') + ', each with ' + plural(f.rubric.length, 'criterion', 'criteria') + ' and space for comments.</p>' : '';
    var crPrev = o.conflicts.length ? '<table class="mini"><tbody>' + o.conflicts.slice(0, 3).map(function (c) { return '<tr><td>' + esc(jbP[c.judgeId].name) + '</td><td>' + esc(tbP[c.teamId].name) + '</td><td class="muted">' + esc(c.dismissed ? 'dismissed' : c.sources[0]) + '</td></tr>'; }).join('') + (o.conflicts.length > 3 ? '<tr><td colspan="3" class="muted">and ' + (o.conflicts.length - 3) + ' more</td></tr>' : '') + '</tbody></table>' : '';
    group('Before the day');
    if (have && !f.date) cards.push('<p class="summary-line paper-note">Calendar files need the competition date. <button type="button" class="link-btn" data-act="setdate">Set the date</button></p>');
    card('Order of play', 'Every heat and the final by time and room, with panels. For the organisers&rsquo; desk and the noticeboard.', oopPrev,
      '<button type="button" class="btn btn-small" data-dl="oop"' + dis + '>CSV</button><button type="button" class="btn btn-small" data-print="oop"' + dis + '>Print</button><button type="button" class="btn btn-small" data-dl="ics-all"' + (have && f.date ? '' : ' disabled') + '>Calendar (.ics)</button><button type="button" class="btn btn-small btn-ghost" data-print="doors"' + dis + '>Door signs</button>');
    card('Team itineraries', 'When and where each team presents, ready to paste into an email, or as a calendar file. ' + (f.showPanelToTeams ? 'Panels are shown.' : 'Panels are not shown to teams.'),
      '<label class="sr-only" for="pp-team">Team</label><select id="pp-team">' + teamOpts(tSel) + '</select><pre>' + esc(have && tSel ? FH.teamItinerary(o, tSel) : 'Make the draw first.') + '</pre><label class="check"><input type="checkbox" id="f-show-panel"' + (f.showPanelToTeams ? ' checked' : '') + '> Show each team its panel</label>',
      '<button type="button" class="btn btn-small" data-copy="team"' + dis + '>Copy</button><button type="button" class="btn btn-small" data-dl="ics-team"' + (have && f.date ? '' : ' disabled') + '>.ics</button><button type="button" class="btn btn-small" data-dl="merge-teams"' + dis + '>Mail merge CSV (all)</button><button type="button" class="btn btn-small btn-ghost" data-print="teams"' + dis + '>Print all</button>');
    card('Judge itineraries', 'Each judge&rsquo;s rooms, times and teams, whether they chair, and who they must not score in the final.',
      '<label class="sr-only" for="pp-judge">Judge</label><select id="pp-judge">' + judgeOpts + '</select><pre>' + esc(have && jSel ? FH.judgeItinerary(o, jSel) : 'Make the draw first.') + '</pre>',
      '<button type="button" class="btn btn-small" data-copy="judge"' + dis + '>Copy</button><button type="button" class="btn btn-small" data-dl="ics-judge"' + (have && f.date ? '' : ' disabled') + '>.ics</button><button type="button" class="btn btn-small" data-dl="merge-judges"' + dis + '>Mail merge CSV (all)</button><button type="button" class="btn btn-small btn-ghost" data-print="judges"' + dis + '>Print all</button>');
    card('Score sheets', 'Printed sheets for every judge and session, with their teams and the marking scheme filled in, or a CSV with one row per sheet expected, to fill in and drop back in.', ssPrev,
      '<button type="button" class="btn btn-small" data-print="sheets"' + dis + '>Print blank sheets</button><button type="button" class="btn btn-small" data-dl="score-template">Score template CSV</button>');
    var ann = FH.announcement(o);
    group('Afterwards');
    card('Results', 'Standings with every method side by side, and an announcement ready to paste into the group chat or newsletter.',
      '<pre>' + esc(ann) + '</pre>',
      '<button type="button" class="btn btn-small" data-copy="announce">Copy announcement</button><button type="button" class="btn btn-small" data-dl="results-heats"' + (o.heatResults && o.heatResults.n ? '' : ' disabled') + '>Heats CSV</button><button type="button" class="btn btn-small" data-dl="results-final"' + (o.finalResults && o.finalResults.n ? '' : ' disabled') + '>Final CSV</button><button type="button" class="btn btn-small btn-ghost" data-print="results"' + (o.heatResults && o.heatResults.n ? '' : ' disabled') + '>Print</button>');
    card('Feedback for every team', 'Each team&rsquo;s marks against the median team, its strengths and what to work on, and what its judges wrote.',
      '<label class="sr-only" for="pp-feedback">Team</label><select id="pp-feedback">' + teamOpts(fSel) + '</select><pre>' + esc(o.heatResults && o.heatResults.n && fSel ? FH.feedbackText(o, fSel) : 'Feedback appears once score sheets are in.') + '</pre><label class="check"><input type="checkbox" id="f-anon"' + (f.anonymiseJudges ? ' checked' : '') + '> Call judges &ldquo;Judge 1&rdquo;, &ldquo;Judge 2&rdquo; in feedback</label>',
      '<button type="button" class="btn btn-small" data-copy="feedback">Copy</button><button type="button" class="btn btn-small" data-dl="merge-feedback"' + (o.heatResults && o.heatResults.n ? '' : ' disabled') + '>Mail merge CSV (all)</button><button type="button" class="btn btn-small btn-ghost" data-print="feedback"' + (o.heatResults && o.heatResults.n ? '' : ' disabled') + '>Print all</button>');
    group('To keep');
    card('Conflict register', 'Every conflict of interest, why it applies, who found it and how it was handled. Keep it with the competition records.', crPrev,
      '<button type="button" class="btn btn-small" data-dl="conflicts"' + (o.conflicts.length ? '' : ' disabled') + '>CSV</button><button type="button" class="btn btn-small" data-print="conflicts"' + (o.conflicts.length ? '' : ' disabled') + '>Print</button>');
    card('The project file', 'Everything in one file: your sign-ups, judges, settings, the draw with any edits, and the score sheets. Open it again here, send it to a co-organiser, or run it through the Python companion.', '',
      '<button type="button" class="btn btn-small btn-primary" data-act="save">Save project</button><button type="button" class="btn btn-small" data-act="open">Open a project</button>');
    $('#papers').innerHTML = cards.join('');
    S.paperTeam = tSel; S.paperJudge = jSel; S.paperFeedback = fSel;
    void stamp;
  }
  function mergeRows(kind) { return FH.mailMerge(S.out, kind); }
  function fileStem() { var f = S.out.format; return slug(f.eventName) + (f.date ? '-' + f.date : ''); }
  function doDownload(what) {
    var o = S.out, stem = fileStem();
    var ics = function (evs, name, label) { if (!evs.length) { toast('Set the competition date first (The draw, settings)'); return; } download(name, FH.makeICS(evs, { name: label, stamp: new Date().toISOString().replace(/[-:]/g, '').slice(0, 15) + 'Z' }), 'text/calendar'); };
    switch (what) {
      case 'teams-template': download('teams-template.csv', FH.TEAM_TEMPLATE, 'text/csv'); break;
      case 'judges-template': download('judges-template.csv', FH.JUDGE_TEMPLATE, 'text/csv'); break;
      case 'score-template': download(stem + '-score-sheets.csv', FH.scoreTemplate(o), 'text/csv'); break;
      case 'oop': download(stem + '-order-of-play.csv', FH.orderOfPlayCSV(o), 'text/csv'); break;
      case 'ics-all': ics(FH.eventsForAll(o), stem + '-everything.ics', o.format.eventName); break;
      case 'ics-team': ics(FH.eventsForTeam(o, S.paperTeam), stem + '-' + slug(teamName(S.paperTeam)) + '.ics', o.format.eventName); break;
      case 'ics-judge': ics(FH.eventsForJudge(o, S.paperJudge), stem + '-' + slug(judgeName(S.paperJudge)) + '.ics', o.format.eventName); break;
      case 'merge-teams': download(stem + '-team-itineraries.csv', mergeRows('teams'), 'text/csv'); break;
      case 'merge-judges': download(stem + '-judge-itineraries.csv', mergeRows('judges'), 'text/csv'); break;
      case 'merge-feedback': download(stem + '-feedback.csv', mergeRows('feedback'), 'text/csv'); break;
      case 'conflicts': download(stem + '-conflict-register.csv', FH.conflictRegisterCSV(o), 'text/csv'); break;
      case 'results-heats': download(stem + '-heats-results.csv', FH.resultsCSV(o, 'heats'), 'text/csv'); break;
      case 'results-final': download(stem + '-final-results.csv', FH.resultsCSV(o, 'final'), 'text/csv'); break;
    }
  }

  // Printing: build plain pages in #print-area, then print.
  function printPages(html) {
    var area = $('#print-area');
    area.innerHTML = html;
    setTimeout(function () {
      try { window.print(); } catch (e) { toast('Printing is not available here: open the app in its own tab to print'); }
    }, 60);
  }
  function header(title, meta) { return '<h1>' + esc(title) + '</h1><p class="pr-meta">' + esc(meta) + '</p>'; }
  function doPrint(what) {
    var o = S.out, f = o.format, tb = byId(o.teams), jb = byId(o.judges);
    var ev = f.eventName + (f.date ? ', ' + FH.longDate(f.date) : '');
    var pages = [];
    if (what === 'oop' && o.schedule) {
      var rows = o.schedule.rows.filter(function (r) { return r.teamId; });
      var h = header('Order of play', ev) + '<table><thead><tr><th>Time</th><th>Room</th><th>Team</th><th>Institution</th><th>Panel</th></tr></thead><tbody>' + rows.map(function (r) {
        return '<tr><td>' + clock(r.start) + '</td><td>' + esc(r.room) + '</td><td>' + esc(tb[r.teamId].name) + '</td><td>' + esc(tb[r.teamId].institution) + '</td><td>' + esc(r.panel.map(function (j) { return jb[j].name; }).join(', ')) + '</td></tr>';
      }).join('') + '</tbody></table>';
      if (o.final) h += '<h2>Final, ' + esc(o.final.room) + '</h2><table><tbody>' + o.final.order.map(function (tid, k) { return '<tr><td>' + clock(o.final.timing.slots[k].start) + '</td><td>' + esc(tb[tid].name) + '</td></tr>'; }).join('') + '</tbody></table><p>Final panel: ' + esc(o.final.panel.map(function (j) { return jb[j].name; }).join(', ')) + '</p>';
      pages.push(h);
    }
    if (what === 'doors' && o.schedule) {
      f.rooms.slice(0, S.project.draw.cells.length).forEach(function (room) {
        var rows2 = o.schedule.rows.filter(function (r) { return r.room === room && r.teamId; });
        pages.push('<div class="pr-door"><p class="pr-meta">' + esc(ev) + '</p><div class="pr-room">' + esc(room) + '</div><table style="margin-top:20pt"><tbody>' + rows2.map(function (r) { return '<tr><td style="font-size:16pt">' + clock(r.start) + '</td><td style="font-size:16pt">' + esc(tb[r.teamId].name) + '</td></tr>'; }).join('') + '</tbody></table><p style="margin-top:16pt">Please wait outside until you are called. Presentations ' + f.heats.present + ' minutes, questions ' + f.heats.questions + ' minutes.</p></div>');
      });
    }
    if (what === 'teams') o.teams.forEach(function (t) { pages.push(header(t.name, ev) + '<div class="pr-pre">' + esc(FH.teamItinerary(o, t.id)) + '</div>'); });
    if (what === 'judges') o.judges.forEach(function (j) { pages.push(header(j.name, ev) + '<div class="pr-pre">' + esc(FH.judgeItinerary(o, j.id)) + '</div>'); });
    if (what === 'sheets' && o.schedule) {
      var crit = f.rubric;
      o.judges.forEach(function (j) {
        (o.schedule.byJudge[j.id] || []).forEach(function (s) {
          pages.push(header('Score sheet: ' + j.name, ev + ' · ' + s.room + ', ' + clock(s.start) + ' to ' + clock(s.end) + (s.chair ? ' · you chair this panel' : '')) +
            '<table><thead><tr><th>Time</th><th>Team</th>' + crit.map(function (c) { return '<th>' + esc(c.name) + ' (0–' + c.max + ')</th>'; }).join('') + '</tr></thead><tbody>' + s.teams.map(function (x) {
              return '<tr><td>' + clock(x.start) + '</td><td>' + esc(tb[x.teamId].name) + '</td>' + crit.map(function () { return '<td class="pr-box"></td>'; }).join('') + '</tr><tr><td colspan="' + (crit.length + 2) + '" class="pr-comments">Comments for ' + esc(tb[x.teamId].name) + ':</td></tr>';
            }).join('') + '</tbody></table><p class="pr-sign">Weights: ' + esc(crit.map(function (c) { return c.name + ' ' + c.weight + '%'; }).join(', ')) + '. If you have a connection with a team on this sheet, tell the organisers before it presents.</p>');
        });
      });
      if (o.final) o.final.panel.forEach(function (jid) {
        var teams = o.final.order.filter(function (tid) { return !o.final.recusals.some(function (r) { return r.judgeId === jid && r.teamId === tid; }); });
        pages.push(header('Final score sheet: ' + jb[jid].name, ev + ' · ' + o.final.room) + '<table><thead><tr><th>Time</th><th>Team</th>' + crit.map(function (c) { return '<th>' + esc(c.name) + ' (0–' + c.max + ')</th>'; }).join('') + '</tr></thead><tbody>' + teams.map(function (tid) {
          var k = o.final.order.indexOf(tid);
          return '<tr><td>' + clock(o.final.timing.slots[k].start) + '</td><td>' + esc(tb[tid].name) + '</td>' + crit.map(function () { return '<td class="pr-box"></td>'; }).join('') + '</tr><tr><td colspan="' + (crit.length + 2) + '" class="pr-comments">Comments:</td></tr>';
        }).join('') + '</tbody></table>');
      });
    }
    if (what === 'conflicts') {
      var rows3 = FH.parseDelimited(FH.conflictRegisterCSV(o)).rows.filter(function (r) { return r.length > 1; });
      pages.push(header('Conflict register', ev) + '<table><thead><tr>' + rows3[0].map(function (c) { return '<th>' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>' + rows3.slice(1).map(function (r) { return '<tr>' + r.map(function (c) { return '<td>' + esc(c) + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table>');
    }
    if (what === 'results' && o.heatResults && o.heatResults.n) {
      var ranked = FH.rankBy(o.heatResults, f.method, f.tieBreak);
      pages.push(header('Heats results', ev + ' · ranked by ' + FH.METHODS[f.method].toLowerCase()) + '<table><thead><tr><th>#</th><th>Team</th><th>Room</th><th>Fair score</th><th>Plain average</th><th>Judges</th><th></th></tr></thead><tbody>' + ranked.map(function (t, i) {
        return '<tr><td>' + (i + 1) + '</td><td>' + esc(t.name) + '</td><td>' + esc(o.roomOf[t.teamId] || '') + '</td><td>' + fmt1(t.adjusted) + '</td><td>' + fmt1(t.raw) + '</td><td>' + t.n + '</td><td>' + (o.decision.through.indexOf(t.teamId) >= 0 ? 'Through' : '') + '</td></tr>';
      }).join('') + '</tbody></table><div class="pr-pre" style="margin-top:12pt">' + esc(FH.announcement(o)) + '</div>');
    }
    if (what === 'feedback') o.teams.forEach(function (t) { pages.push('<div class="pr-pre">' + esc(FH.feedbackText(o, t.id)) + '</div>'); });
    if (!pages.length) { toast('Nothing to print yet'); return; }
    printPages(pages.map(function (p) { return '<section class="pr-page">' + p + '</section>'; }).join(''));
  }

  // ------------------------------------------------------------------
  // Projects
  // ------------------------------------------------------------------
  function newProject() {
    var p = FH.emptyProject();
    p.format.eventName = 'Case competition';
    S.project = p; S.isSample = false; S.selTeam = null; S.pick = null; S.undo = null; S.lastRepair = null; S.dayOpen = null;
    store.del(STORE_KEY);
    recompute();
    persist();
  }
  function loadSample() {
    S.project = sampleProject(); S.isSample = true; S.selTeam = null; S.pick = null;
    recompute();
  }
  function saveProjectFile() {
    var p = JSON.parse(JSON.stringify(S.project));
    p.savedAt = new Date().toISOString().slice(0, 19);
    download(fileStem() + '.fairhearing.json', FH.saveProject(p), 'application/json');
  }
  function openProjectFile(file) {
    readFile(file, function (text, err) {
      if (err) { toast(err); return; }
      try {
        var opened = FH.loadProject(text);
        if (hasOwnWork() && !window.confirm('Open ' + file.name + '? It replaces the competition you have here. Save your project first if you want to keep it.')) return;
        S.project = opened; S.undo = null; S.lastRepair = null; S.dayOpen = null;
        S.isSample = false; S.selTeam = null; S.pick = null;
        recompute(); persist();
        show(S.out.heatResults && S.out.heatResults.n ? 'results' : 'signups', true);
        toast('Opened ' + file.name);
      } catch (e) { toast(e.message); }
    });
  }

  // ------------------------------------------------------------------
  // Events
  // ------------------------------------------------------------------
  // Open or close a team's reasons under its row, keeping that row where it was on the screen.
  function pickTeam(id) {
    var at = function () { return $('.standing-row[data-team="' + id + '"]'); };
    var was = at().getBoundingClientRect().top;
    S.selTeam = S.selTeam === id ? '' : id;
    renderResults();
    var row = at();
    if (!row) return;
    window.scrollBy(0, row.getBoundingClientRect().top - was);
    row.focus({ preventScroll: true });
  }
  function typeSheet(pair) {
    $('#ts-judge').value = pair[0]; $('#ts-round').value = 'Heats';
    renderScores();
    $('#ts-team').value = pair[1];
    var box = $('[data-mark]');
    $('#type-sheet').scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center' });
    if (box) box.focus({ preventScroll: true });
  }
  // The next team this judge still owes a heat sheet for, in the order they hear them.
  function nextTeamToType() {
    if ($('#ts-round').value !== 'Heats') return false;
    var owed = (S.out.missing || []).filter(function (m) { return m.judgeId === $('#ts-judge').value; }).sort(function (a, b) { return a.info.start - b.info.start; })[0];
    if (owed) $('#ts-team').value = owed.teamId;
    return !!owed;
  }
  function num(v, d) { var n = parseFloat(v); return isNaN(n) ? d : n; }
  function bind() {
    // tabs
    $('#tablist').addEventListener('click', function (e) { var b = e.target.closest('[role=tab]'); if (b) show(b.getAttribute('data-view'), true); });
    $('#tablist').addEventListener('keydown', function (e) {
      if (['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'Home', 'End'].indexOf(e.key) < 0) return;
      var tabs = $$('#tablist [role=tab]');
      var i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      var n = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (i + (e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : -1) + tabs.length) % tabs.length;
      tabs[n].focus();
      show(tabs[n].getAttribute('data-view'), false);
    });
    // global clicks
    document.addEventListener('click', function (e) {
      var t = e.target.closest('[data-resetcols],[data-go],[data-act],[data-more],[data-download],[data-dismiss],[data-unadd],[data-rmbreak],[data-rmitem],[data-rmcrit],[data-rmscore],[data-cell],[data-mode],[data-method],[data-dl],[data-print],[data-copy],[data-typesheet],#toggle-panels,#unpin-all,#final-auto,.standing-row');
      if (!t) return;
      if (t.hasAttribute('data-resetcols')) { var rw = t.getAttribute('data-resetcols'); S.project.sources[rw + 'Columns'] = {}; S.openCols[rw] = true; changed(); return; }
      if (t.hasAttribute('data-go')) { show(t.getAttribute('data-go'), t.closest('.hero') ? 'jump' : true); return; }
      if (t.hasAttribute('data-typesheet')) { typeSheet(t.getAttribute('data-typesheet').split('|')); return; }
      if (t.hasAttribute('data-more')) { var k = t.getAttribute('data-more'); S.more[k] = !S.more[k]; renderAll(); return; }
      if (t.hasAttribute('data-download')) { doDownload(t.getAttribute('data-download')); return; }
      if (t.hasAttribute('data-dl')) { doDownload(t.getAttribute('data-dl')); return; }
      if (t.hasAttribute('data-print')) { doPrint(t.getAttribute('data-print')); return; }
      if (t.hasAttribute('data-copy')) {
        var c = t.getAttribute('data-copy');
        if (c === 'team') copyText(FH.teamItinerary(S.out, S.paperTeam), 'the itinerary');
        if (c === 'judge') copyText(FH.judgeItinerary(S.out, S.paperJudge), 'the itinerary');
        if (c === 'announce') copyText(FH.announcement(S.out), 'the announcement');
        if (c === 'feedback') copyText(FH.feedbackText(S.out, S.paperFeedback), 'the feedback');
        return;
      }
      if (t.hasAttribute('data-act')) {
        var a = t.getAttribute('data-act');
        if (a === 'own') startOwn();
        if (a === 'messy') tryMessy();
        if (a === 'halfway') { addBreak(); toast('Break added half way: panels now change rooms at it'); }
        if (a === 'save') saveProjectFile();
        if (a === 'setdate') { show('draw', true); $('#settings-fold').open = true; $('#f-date').scrollIntoView({ block: 'center' }); $('#f-date').focus({ preventScroll: true }); }
        if (a === 'open') $('#open-project').click();
        return;
      }
      if (t.hasAttribute('data-dismiss')) {
        var dk = t.getAttribute('data-dismiss');
        var list = S.project.conflicts.dismiss;
        var ix = list.indexOf(dk);
        if (ix >= 0) list.splice(ix, 1); else list.push(dk);
        changed(); return;
      }
      if (t.hasAttribute('data-unadd')) {
        var uk = t.getAttribute('data-unadd').split('|');
        S.project.conflicts.add = S.project.conflicts.add.filter(function (x) { return !(x.judgeId === uk[0] && x.teamId === uk[1]); });
        changed(); return;
      }
      if (t.hasAttribute('data-rmbreak')) { S.project.format.heats.breaks.splice(+t.getAttribute('data-rmbreak'), 1); renderBreaks(); changed(); return; }
      if (t.hasAttribute('data-rmitem')) { S.project.format.items.splice(+t.getAttribute('data-rmitem'), 1); renderItems(); changed(); return; }
      if (t.hasAttribute('data-rmcrit')) { S.project.format.rubric.splice(+t.getAttribute('data-rmcrit'), 1); fillRubric(); changed(); return; }
      if (t.hasAttribute('data-rmscore')) { var rf = S.out.scoreFiles[+t.getAttribute('data-rmscore')]; if (!S.isSample && rf && rf.count && !window.confirm('Remove ' + rf.name + ' and its ' + plural(rf.count, 'sheet') + '?')) return; S.project.sources.scores.splice(+t.getAttribute('data-rmscore'), 1); changed(); return; }
      if (t.hasAttribute('data-mode')) { S.mode = t.getAttribute('data-mode'); S.pick = null; renderDraw(); return; }
      if (t.hasAttribute('data-method')) { S.project.format.method = t.getAttribute('data-method'); changed(); return; }
      if (t.id === 'toggle-panels') { S.editPanels = !S.editPanels; renderDraw(); return; }
      if (t.id === 'unpin-all') { S.project.draw.pins = { cells: [], seats: [] }; changed(); return; }
      if (t.id === 'final-auto') { S.project.final.panel = []; changed(); return; }
      if (t.hasAttribute('data-cell')) { cellClick(t.getAttribute('data-cell').split(',').map(Number)); return; }
      if (t.classList.contains('standing-row')) { pickTeam(t.getAttribute('data-team')); return; }
    });
    document.addEventListener('keydown', function (e) {
      var row = e.target.closest && e.target.closest('.standing-row');
      if (row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pickTeam(row.getAttribute('data-team')); }
    });
    // hero and toolbar
    $('#hero-own').addEventListener('click', startOwn);
    $('#hero-open').addEventListener('click', function () { $('#open-project').click(); });
    $('#open-project-btn').addEventListener('click', function () { $('#open-project').click(); });
    $('#save-project').addEventListener('click', saveProjectFile);
    $('#new-project').addEventListener('click', function () {
      if (hasOwnWork() && !window.confirm('Start afresh? Save your project first if you want to keep it.')) return;
      newProject(); show('signups', true); toast('Started a new competition');
    });
    $('#open-project').addEventListener('change', function () { if (this.files[0]) openProjectFile(this.files[0]); this.value = ''; });
    // file inputs and drop zones
    [['teams', 'teams'], ['judges', 'judges'], ['scores', 'scores']].forEach(function (p) {
      var input = $('#file-' + p[0]), zone = $('#drop-' + p[0]);
      input.addEventListener('change', function () { takeFiles(p[1], Array.prototype.slice.call(this.files)); this.value = ''; });
      zone.addEventListener('dragover', function (e) { e.preventDefault(); zone.classList.add('over'); });
      zone.addEventListener('dragleave', function () { zone.classList.remove('over'); });
      zone.addEventListener('drop', function (e) { e.preventDefault(); zone.classList.remove('over'); takeFiles(p[1], Array.prototype.slice.call(e.dataTransfer.files)); });
    });
    $('#read-teams').addEventListener('click', function () { setSource('teams', $('#paste-teams').value, 'the pasted teams', true); });
    $('#read-judges').addEventListener('click', function () { setSource('judges', $('#paste-judges').value, 'the pasted judges', true); });
    $('#read-scores').addEventListener('click', function () {
      var txt = $('#paste-scores').value;
      if (!txt.trim()) { toast('Paste a score sheet first'); return; }
      S.project.sources.scores.push({ name: 'Pasted sheet ' + (S.project.sources.scores.length + 1), text: txt });
      $('#paste-scores').value = '';
      changed(); toast('Added the pasted sheet');
    });
    $('#try-messy').addEventListener('click', tryMessy);
    $('#try-messy-scores').addEventListener('click', function () {
      S.project.sources.scores.push({ name: 'messy-scores.csv', text: MESSY_SCORES });
      changed(); toast('Added a messy hand-typed sheet: see what it made of it');
    });
    // column choices
    $('#view-signups').addEventListener('change', function (e) {
      var t = e.target;
      if (!t.hasAttribute('data-col')) return;
      var which = t.getAttribute('data-col'), field = t.getAttribute('data-field');
      var cols = S.project.sources[which + 'Columns'] = S.project.sources[which + 'Columns'] || {};
      if (t.value) cols[field] = t.value; else delete cols[field];
      S.openCols[which] = true;
      changed();
      toast(t.value === '(none)' ? COL_LABELS[which][field] + ' is not read from any column now' : t.value ? 'Reading ' + COL_LABELS[which][field].toLowerCase() + ' from \u201c' + t.value + '\u201d' : 'Reading ' + COL_LABELS[which][field].toLowerCase() + ' automatically');
    });
    $('#view-signups').addEventListener('toggle', function (e) {
      var d = e.target;
      if (d.hasAttribute && d.hasAttribute('data-cols') && !d.hasAttribute('data-lost')) S.openCols[d.getAttribute('data-cols')] = d.open;
    }, true);
    // conflicts
    $('#f-same-inst').addEventListener('change', function () { S.project.format.sameInstitutionConflict = this.checked; changed(); });
    $('#add-conflict').addEventListener('submit', function (e) {
      e.preventDefault();
      var j = $('#ac-judge').value, t = $('#ac-team').value;
      if (!j || !t) return;
      S.project.conflicts.add.push({ judgeId: j, teamId: t, reason: $('#ac-reason').value || 'Added by hand' });
      $('#ac-reason').value = '';
      changed(); toast('Conflict added; the draw keeps them apart');
    });
    // draw settings
    var fmtInputs = {
      'f-event': function (v, f) { f.eventName = v; }, 'f-date': function (v, f) { f.date = FH.parseDate(v) || ''; },
      'f-rooms': function (v, f) { var r = v.split(',').map(function (x) { return x.trim(); }).filter(Boolean); if (r.length) f.rooms = r; },
      'f-panel': function (v, f) { f.panelSize = Math.max(1, Math.min(9, Math.round(num(v, 3)))); },
      'f-start': function (v, f) { var c = FH.parseClock(v); if (c != null) f.heats.start = c; },
      'f-present': function (v, f) { f.heats.present = Math.max(0, Math.round(num(v, 15))); }, 'f-questions': function (v, f) { f.heats.questions = Math.max(0, Math.round(num(v, 10))); },
      'f-changeover': function (v, f) { f.heats.changeover = Math.max(0, Math.round(num(v, 5))); },
      'f-rotate': function (v, f) { f.heats.rotate = v; $('#rotate-every-wrap').hidden = v !== 'every'; }, 'f-rotate-every': function (v, f) { f.heats.rotateEvery = Math.max(1, Math.round(num(v, 3))); },
      'f-final-room': function (v, f) { f.final.room = v || 'Final'; }, 'f-final-panel': function (v, f) { f.final.panelSize = Math.max(1, Math.round(num(v, 5))); },
      'f-final-gap': function (v, f) { f.final.gap = Math.max(0, Math.round(num(v, 30))); }, 'f-final-present': function (v, f) { f.final.present = Math.max(0, Math.round(num(v, 15))); },
      'f-final-questions': function (v, f) { f.final.questions = Math.max(0, Math.round(num(v, 10))); }, 'f-final-changeover': function (v, f) { f.final.changeover = Math.max(0, Math.round(num(v, 5))); },
      'f-adv-count': function (v, f) { f.advance.count = Math.max(1, Math.round(num(v, 4))); }, 'f-adv-perroom': function (v, f) { f.advance.perRoom = Math.max(0, Math.round(num(v, 1))); },
      'f-adv-mode': function (v, f) { f.advance.mode = v; }, 'f-tiebreak': function (v, f) { f.tieBreak = v; }, 'f-shrink': function (v, f) { f.shrink = num(v, 2); }
    };
    Object.keys(fmtInputs).forEach(function (id) {
      var el = $('#' + id);
      el.addEventListener('change', function () { fmtInputs[id](el.value, S.project.format); changed(); });
    });
    $('#f-final-enabled').addEventListener('change', function () { S.project.format.final.enabled = this.checked; $('#final-fields').hidden = !this.checked; changed(); });
    $('#f-exclude').addEventListener('change', function () { S.project.format.excludeConflicted = this.checked; changed(); });
    $('#add-break').addEventListener('click', addBreak);
    $('#add-item').addEventListener('click', function () { S.project.format.items.push({ time: 540, label: 'Registration' }); renderItems(); changed(); });
    $('#draw-settings').addEventListener('change', function (e) {
      var t = e.target, f = S.project.format;
      if (t.hasAttribute('data-break')) {
        var b = f.heats.breaks[+t.getAttribute('data-break')], k = t.getAttribute('data-k');
        b[k] = k === 'label' ? t.value : Math.max(k === 'afterSlot' ? 1 : 0, Math.round(num(t.value, 1)));
        changed();
      }
      if (t.hasAttribute('data-item')) {
        var it = f.items[+t.getAttribute('data-item')], k2 = t.getAttribute('data-k');
        if (k2 === 'time') { var c = FH.parseClock(t.value); if (c != null) it.time = c; } else it.label = t.value;
        changed();
      }
    });
    $('#make-draw').addEventListener('click', function () { redraw(S.project.format.seed); });
    $('#redraw').addEventListener('click', function () { redraw((S.project.format.seed || 1) + 1); });
    $('#order-of-play').addEventListener('change', function (e) {
      var t = e.target;
      if (!t.hasAttribute('data-seat')) return;
      var p = t.getAttribute('data-seat').split(',').map(Number);
      var d = S.project.draw, jid = t.value || null;
      var old = d.panels[p[0]][p[1]][p[2]];
      if (jid) {
        for (var r = 0; r < d.panels.length; r++) for (var i = 0; i < d.panels[r][p[1]].length; i++) {
          if (d.panels[r][p[1]][i] === jid && !(r === p[0] && i === p[2])) d.panels[r][p[1]][i] = old;
        }
      }
      d.panels[p[0]][p[1]][p[2]] = jid;
      d.pins = d.pins || { cells: [], seats: [] };
      d.pins.seats = d.pins.seats.filter(function (s) { return !(s.room === p[0] && s.session === p[1] && s.seat === p[2]); });
      if (jid) d.pins.seats.push({ room: p[0], session: p[1], seat: p[2], judgeId: jid });
      changed({ autoDraw: false });
    });
    $('#final-card').addEventListener('change', function (e) {
      var t = e.target;
      if (!t.hasAttribute('data-finaljudge')) return;
      var chosen = $$('[data-finaljudge]', $('#final-card')).filter(function (c) { return c.checked; }).map(function (c) { return c.getAttribute('data-finaljudge'); });
      S.project.final.panel = chosen;
      changed();
    });
    // on the day
    $('#day-of').addEventListener('submit', function (e) {
      e.preventDefault();
      var f = e.target;
      if (f.id === 'day-team') {
        var tid = $('#day-team-sel').value;
        if (!tid) return;
        var tell = tellForWithdrawal(S.project, tid);
        snapshot();
        S.project = FH.withdrawTeam(S.project, tid);
        S.lastRepair = { tell: tell, done: teamName(tid) + ' withdrawn. Nobody else moves.' };
        changed({ autoDraw: false });
        toast(teamName(tid) + ' withdrawn; nobody else moves');
      }
      if (f.id === 'day-judge') {
        var jid = $('#day-judge-sel').value, what = $('#day-judge-what').value;
        var t = FH.parseClock($('#day-judge-time').value);
        if (what !== 'absent' && t == null) { toast('Give a time'); return; }
        var change = what === 'absent' ? { absent: true } : what === 'until' ? { until: t } : { from: t };
        snapshot();
        S.project = FH.setJudgeChange(S.project, jid, change);
        mend('Recorded: ' + judgeName(jid) + ' ' + (what === 'absent' ? 'cannot come' : what === 'until' ? 'must leave at ' + clock(t) : 'arrives at ' + clock(t)));
      }
    });
    $('#day-of').addEventListener('change', function (e) {
      if (e.target.id === 'day-judge-what') $('#day-time-wrap').hidden = e.target.value === 'absent';
    });
    $('#day-of').addEventListener('click', function (e) {
      var t = e.target;
      if (t.closest('summary')) S.dayOpen = !$('.day-fold').open;
      if (t.hasAttribute('data-restore')) {
        var tid = t.getAttribute('data-restore');
        snapshot();
        S.project = FH.restoreTeam(S.project, tid);
        recompute();
        if (S.out.drawInfo && S.out.drawInfo.stale) mend(teamName(tid) + ' is back in');
        else { S.lastRepair = { tell: [], done: teamName(tid) + ' is back in their old slot.' }; changed({ autoDraw: false }); }
      }
      if (t.hasAttribute('data-clearjudge')) {
        var jid = t.getAttribute('data-clearjudge');
        snapshot();
        S.project = FH.setJudgeChange(S.project, jid, null);
        S.lastRepair = { tell: [], done: judgeName(jid) + ' is free again. Their old seats stay with the judges who took them; use Edit panels to bring them back.' };
        changed({ autoDraw: false });
      }
      if (t.id === 'day-undo' && S.undo) {
        // only the draw and the day's changes go back: score sheets brought in since are kept
        S.project.draw = S.undo.draw; S.project.dayOf = S.undo.dayOf; S.undo = null; S.lastRepair = null;
        changed({ autoDraw: false }); toast('Undone: the draw is as it was before that change');
      }
      if (t.hasAttribute('data-copytell') && S.lastRepair) {
        var w = t.getAttribute('data-copytell');
        copyText(w === 'all' ? S.lastRepair.tell.map(function (x) { return x.message; }).join('\n\n') : S.lastRepair.tell[+w].message, w === 'all' ? 'every message' : 'the message');
      }
    });
    // scores
    $('#ts-judge').addEventListener('change', function () { renderScores(); nextTeamToType(); });
    $('#ts-round').addEventListener('change', function () { renderScores(); if (this.value === 'Final' && S.out.final) $('#ts-team').selectedIndex = 0; else nextTeamToType(); });
    $('#type-sheet').addEventListener('submit', function (e) { e.preventDefault(); addTypedSheet(); });
    $('#f-rubric-template').addEventListener('change', function () {
      var k = this.value;
      if (!k) return;
      S.project.format.rubric = FH.RUBRICS[k].criteria.map(function (c) { return { id: c.id, name: c.name, weight: c.weight, max: c.max }; });
      this.value = '';
      fillRubric(); changed(); toast('Marking scheme set to ' + FH.RUBRICS[k].label.toLowerCase());
    });
    $('#add-criterion').addEventListener('click', function () {
      var r = S.project.format.rubric;
      r.push({ id: 'c' + (r.length + 1) + '-' + Date.now().toString(36).slice(-3), name: 'New criterion', weight: 10, max: 10 });
      fillRubric(); changed();
    });
    $('#rubric-list').addEventListener('change', function (e) {
      var t = e.target;
      if (!t.hasAttribute('data-crit')) return;
      var c = S.project.format.rubric[+t.getAttribute('data-crit')], k = t.getAttribute('data-k');
      c[k] = k === 'name' ? (t.value || c.name) : Math.max(k === 'max' ? 1 : 0, num(t.value, c[k]));
      changed();
    });
    // across rounds
    $('#series-files').addEventListener('change', function () { addSeriesFiles(Array.prototype.slice.call(this.files)); this.value = ''; });
    $('#series-include').addEventListener('change', function () { S.seriesCache = null; renderSeries(); });
    $('#series-top').addEventListener('change', function () { S.seriesCache = null; renderSeries(); });
    $('#series-sample').addEventListener('click', function () {
      var samples = [];
      try { samples = JSON.parse($('#series-samples').textContent); } catch (e) { samples = []; }
      if (!samples.length) { toast('No sample rounds in this copy'); return; }
      S.series = samples.map(function (x) { return { name: x.name, project: FH.loadProject(x.text) }; });
      $('#series-include').checked = false;
      S.seriesCache = null; renderSeries();
      toast('Loaded ' + plural(S.series.length, 'sample round'));
    });
    $('#series-card').addEventListener('click', function (e) {
      var t = e.target;
      if (t.hasAttribute('data-rmseries')) { S.series.splice(+t.getAttribute('data-rmseries'), 1); S.seriesCache = null; renderSeries(); }
      if (t.id === 'series-csv' && S.seriesCache) download(slug('series') + '.csv', FH.seriesCSV(S.seriesCache.value), 'text/csv');
    });
    // take away
    $('#papers').addEventListener('change', function (e) {
      var t = e.target;
      if (t.id === 'pp-team') { S.paperTeam = t.value; renderPapers(); }
      if (t.id === 'pp-judge') { S.paperJudge = t.value; renderPapers(); }
      if (t.id === 'pp-feedback') { S.paperFeedback = t.value; renderPapers(); }
      if (t.id === 'f-show-panel') { S.project.format.showPanelToTeams = t.checked; changed(); }
      if (t.id === 'f-anon') { S.project.format.anonymiseJudges = t.checked; changed(); }
    });
    var rt;
    window.addEventListener('resize', function () { clearTimeout(rt); rt = setTimeout(function () { renderBoardPicture(); if (S.view === 'draw' && S.out.drawInfo && S.out.schedule) renderLinkage(); if (S.view === 'scores') renderTendencies(); }, 150); });
    window.addEventListener('afterprint', function () { $('#print-area').innerHTML = ''; });
  }
  function addBreak() {
    var f = S.project.format, slots = S.out.schedule ? S.out.schedule.timing.slots.length : 4;
    f.heats.breaks.push({ afterSlot: Math.max(1, Math.floor(slots / 2)), minutes: 15, label: 'Break' });
    renderBreaks(); changed();
  }
  function mend(what) {
    var r = FH.repairDraw(S.project);
    if (r.draw) S.project.draw = r.draw;
    var filled = (r.changes || []).filter(function (c) { return c.to; }).length, empty = (r.changes || []).filter(function (c) { return !c.to; }).length;
    r.done = what + '. ' + (r.changes && r.changes.length ? (filled ? plural(filled, 'seat') + ' given to free judges' : '') + (filled && empty ? '; ' : '') + (empty ? plural(empty, 'seat') + ' left empty: nobody free without a conflict' : '') + '.' : 'No panel needed to change.');
    S.lastRepair = r;
    changed({ autoDraw: false });
    var bad = S.out.drawInfo ? S.out.drawInfo.problems.filter(function (p) { return p.level === 'error'; }).length : 0;
    toast(what + (r.changes && r.changes.length ? ': ' + plural(r.changes.length, 'seat') + ' changed' : '') + (bad ? ', ' + plural(bad, 'problem') + ' left' : ''));
  }
  function redraw(seed) {
    var o = S.out;
    if (!o.teams.length || !o.judges.length) { toast('Load the teams and judges first'); show('signups', true); return; }
    if (!S.isSample && (hasDayChanges() || S.project.sources.scores.length) && !window.confirm('Make the draw again? The competition is under way: teams and judges may change rooms, and this cannot be undone.')) return;
    S.project.format.seed = seed;
    S.project.draw = FH.makeDraw(o.teams, o.judges, o.conflicts, FH.normaliseFormat(S.project.format), { seed: seed, pins: S.project.draw && S.project.draw.pins });
    S.pick = null; S.lastRepair = null; S.undo = null;
    changed({ autoDraw: false });
    var bad = S.out.drawInfo.problems.filter(function (p) { return p.level === 'error'; }).length;
    toast(bad ? 'Draw ' + seed + ' made, with ' + plural(bad, 'problem') + ' left: see the checks' : 'Draw ' + seed + ' made: no clashes');
  }
  function cellClick(rc) {
    var d = S.project.draw;
    if (S.mode === 'pin') {
      var tid = d.cells[rc[0]][rc[1]];
      if (!tid) return;
      d.pins = d.pins || { cells: [], seats: [] };
      var has = d.pins.cells.some(function (p) { return p.room === rc[0] && p.slot === rc[1]; });
      d.pins.cells = d.pins.cells.filter(function (p) { return !(p.room === rc[0] && p.slot === rc[1]) && p.teamId !== tid; });
      if (!has) d.pins.cells.push({ room: rc[0], slot: rc[1], teamId: tid });
      changed({ autoDraw: false });
      toast(has ? 'Unpinned ' + teamName(tid) : 'Pinned ' + teamName(tid) + ' in place');
      return;
    }
    if (!S.pick) {
      if (!d.cells[rc[0]][rc[1]]) return;
      S.pick = rc; renderDraw();
      var el = $('[data-cell="' + rc.join(',') + '"]'); if (el) el.focus();
      return;
    }
    var a = S.pick;
    S.pick = null;
    if (a[0] === rc[0] && a[1] === rc[1]) { renderDraw(); return; }
    var ta = d.cells[a[0]][a[1]], tb2 = d.cells[rc[0]][rc[1]];
    d.cells[a[0]][a[1]] = tb2; d.cells[rc[0]][rc[1]] = ta;
    // pins follow the teams
    (d.pins && d.pins.cells || []).forEach(function (p) {
      if (p.teamId === ta) { p.room = rc[0]; p.slot = rc[1]; } else if (p.teamId === tb2) { p.room = a[0]; p.slot = a[1]; }
    });
    changed({ autoDraw: false });
    var err = S.out.drawInfo.problems.filter(function (p) { return p.level === 'error'; }).length;
    toast('Swapped ' + teamName(ta) + (tb2 ? ' and ' + teamName(tb2) : ' into the empty slot') + (err ? ': ' + plural(err, 'problem') + ' now' : ''));
    var again = $('[data-cell="' + rc.join(',') + '"]'); if (again) again.focus();
  }
  function addTypedSheet() {
    var f = S.out.format;
    var jid = $('#ts-judge').value, tid = $('#ts-team').value;
    if (!jid || !tid) { toast('Load teams and judges first'); return; }
    var marks = f.rubric.map(function (c) { var el = $('[data-mark="' + c.id + '"]'); return el ? el.value : ''; });
    if (marks.every(function (m) { return m === ''; })) { toast('Type at least one mark'); return; }
    var name = 'Typed in';
    var src = S.project.sources.scores.filter(function (s) { return s.name === name; })[0];
    var head = ['Judge', 'Team', 'Round'].concat(f.rubric.map(function (c) { return c.name; })).concat(['Comments']);
    var rows;
    if (src) {
      rows = FH.parseDelimited(src.text).rows.filter(function (r) { return r.some(function (c) { return c.trim(); }); });
      if (rows[0].join('|') !== head.join('|')) {
        // the scheme changed since: rebuild the header and keep rows by position
        rows[0] = head;
      }
    } else {
      src = { name: name, text: '' };
      S.project.sources.scores.push(src);
      rows = [head];
    }
    rows.push([judgeName(jid), teamName(tid), $('#ts-round').value].concat(marks).concat([$('#ts-comment').value]));
    src.text = FH.toCSV(rows);
    $$('[data-mark]').forEach(function (el) { el.value = ''; });
    $('#ts-comment').value = '';
    changed();
    var more = nextTeamToType();
    toast('Added ' + judgeName(jid) + '’s sheet for ' + teamName(tid) + (more ? '. Next: ' + teamName($('#ts-team').value) : ''));
    (more ? $('[data-mark]') : $('#ts-team')).focus({ preventScroll: true });
  }
  function takeFiles(which, files) {
    if (!files.length) return;
    if (which === 'scores') {
      var left = files.length;
      files.forEach(function (file) {
        readFile(file, function (text, err) {
          if (err) toast(err);
          else S.project.sources.scores.push({ name: file.name, text: text });
          left -= 1;
          if (!left) { changed(); toast('Read ' + plural(files.length, 'score file')); }
        });
      });
      return;
    }
    readFile(files[0], function (text, err) {
      if (err) { reportError(which, err); return; }
      setSource(which, text, files[0].name);
    });
  }
  function reportError(which, msg) {
    $('#report-' + which).innerHTML = issuesHtml([{ level: 'error', message: msg }], 'err-' + which);
    toast(msg);
  }
  function startOwn() {
    newProject();
    show('signups', true);
    toast('Started a new competition: drop your sign-up export and judges list');
    var z = $('#drop-teams');
    if (z) z.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center' });
  }
  function hasOwnWork() { return !S.isSample && !!(S.project.sources.teams || S.project.sources.judges || S.project.sources.scores.length); }
  function tryMessy() {
    if (hasOwnWork() && !window.confirm('Open the messy sample instead? It replaces the competition you have here. Save your project first if you want to keep it.')) return;
    newProject();
    S.project.format.eventName = 'Messy export test';
    S.project.sources.teams = MESSY_TEAMS;
    S.project.sources.judges = sampleProject().sources.judges;
    changed();
    show('signups', true);
    toast('Loaded a messy one-row-per-person export: see what it made of it');
  }

  var MESSY_TEAMS = '';
  var MESSY_SCORES = '';

  // ------------------------------------------------------------------
  // Start
  // ------------------------------------------------------------------
  function boot() {
    var saved = store.get(STORE_KEY);
    var opened = false;
    if (saved) {
      try { S.project = FH.loadProject(saved); S.isSample = false; recompute(); opened = true; }
      catch (e) { store.del(STORE_KEY); }
    }
    if (!opened) loadSample();
    try {
      var m = JSON.parse($('#messy-samples').textContent);
      MESSY_TEAMS = m.teams || '';
      MESSY_SCORES = m.scores || '';
    } catch (e) { /* the sample always parses */ }
    // on a phone, reference sections start folded so the page stays short
    if (window.innerWidth < 700) $$('details.fold').forEach(function (d) { d.open = false; });
    bind();
    var start = /^#(signups|draw|scores|results|papers|how)$/.exec(location.hash);
    show(start ? start[1] : (S.out.heatResults && S.out.heatResults.n ? 'results' : 'signups'), start ? 'jump' : false);
    followScroll();
    levelTheField();
  }
  boot();
})();
