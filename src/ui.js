/* UI START */
/* Paid right: the interface. Wires the views to the model in the browser. */
(function () {
  'use strict';
  var M = window.PaidRight, V = window.PaidRightView;
  var doc = document;
  var STORE_KEY = 'paid-right:last-check', EARLIER_KEY = 'paid-right:earlier-check';
  var state;
  var motionOK = !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  function $(sel, el) { return (el || doc).querySelector(sel); }
  function $all(sel, el) { return Array.prototype.slice.call((el || doc).querySelectorAll(sel)); }
  function samples() { return JSON.parse($('#sample-data').textContent); }

  /* Browser storage is a convenience only: it can be missing inside a frame or
     in a private window, so every use is wrapped. */
  function storeGet(key) { try { return window.localStorage ? window.localStorage.getItem(key || STORE_KEY) : null; } catch (e) { return null; } }
  function storeSet(v, key) { try { if (window.localStorage) window.localStorage.setItem(key || STORE_KEY, v); return true; } catch (e) { return false; } }

  /* The check this browser kept. Starting a new one never overwrites it: it moves to a second place. */
  function kept(key) { var t = storeGet(key); if (!t) return null; var lp = M.loadProject(t); return !lp.error && lp.project.payslips.length ? lp.project : null; }
  function sampleAgain() {
    state = V.sampleState(M, samples());
    state.ui.phone = phone.matches;
    state.ui.earlier = kept(STORE_KEY) || kept(EARLIER_KEY);
  }
  var phone = window.matchMedia ? window.matchMedia('(max-width: 760px)') : { matches: false };

  function init() {
    sampleAgain();
    bind();
    /* The page arrives with the sample already drawn (so it reads without scripts);
       draw it again from live state so every control refers to live records. */
    state.ui.dirty = { payslips: true, check: true, hours: true, year: true, takeaway: true };
    render(['payslips']);
    setView('payslips', { scroll: false, focus: false });
    startMotion();
    if (state.ui.earlier) toast('Your last check (' + V.plural(state.ui.earlier.payslips.length, 'payslip') + ') is saved in this browser.', { label: 'Reopen it', act: reopen });
  }
  function reopen() {
    var p = state.ui.earlier; if (!p) return;
    /* if a different check of your own is open, the two change places */
    var swap = !state.sample && state.project.payslips.length ? state.project : null;
    if (swap) storeSet(M.saveProject(swap), EARLIER_KEY);
    useProject(p, [{ name: 'Saved in this browser', kind: 'project', added: p.payslips.length, problems: [] }]);
    state.ui.earlier = swap;
    render(['payslips']);
  }

  /* ---------------- rendering ---------------- */
  function recompute() { state.an = M.analyse(state.project); }
  var VIEWS = ['payslips', 'check', 'hours', 'year', 'takeaway'];
  /* Only the views asked for (or the one on screen) are drawn; the rest are drawn when shown. */
  /* Drawing the page again half way through a mouse press, a Tab or a date being typed would take the
     thing in use away, so the drawing waits until that is over. */
  var pressing = null, tabbing = false, typedIn = null, hold = false, waiting = false;
  function release() { hold = false; if (waiting) render(); }
  function holdFor(el) {
    var typing = typedIn === el && /^(date|time)$/.test(el.type);
    hold = !!(pressing || tabbing || typing);
    if (tabbing && !typing) setTimeout(release, 0);
  }
  function render(which) {
    if (hold) { waiting = true; return; }
    if (waiting) { waiting = false; which = null; }
    var want = which || [state.ui.view || 'payslips'];
    state.ui.dirty = state.ui.dirty || {};
    if (!which) VIEWS.forEach(function (v) { if (want.indexOf(v) < 0) state.ui.dirty[v] = true; });
    var html = { who: V.who(M, state), lede: V.lede(M, state), summary: V.summary(M, state), steps: V.steps(M, state), views: {} };
    want.forEach(function (v) { html.views[v] = V[v](M, state); state.ui.dirty[v] = false; });
    var active = doc.activeElement, activeId = active && active.id, activeAct = active && active.getAttribute && (active.getAttribute('data-act') + '|' + (active.getAttribute('data-key') || active.getAttribute('data-job') || active.getAttribute('data-slip') || active.getAttribute('data-item') || active.getAttribute('data-id') || ''));
    $('#who').innerHTML = html.who;
    $('#hero-lede').innerHTML = html.lede;
    var run = $('#run-summary'); if (run) run.innerHTML = html.summary;
    var fine = $('#hero-fine'); if (fine) fine.textContent = state.sample ? 'The sample student and both employers are invented. Not tax advice: HMRC has the final word.' : 'Not tax advice: HMRC has the final word.';
    $('#steps').innerHTML = html.steps;
    want.forEach(function (v) {
      var el = doc.getElementById(v);
      el.innerHTML = html.views[v];
      $all('[data-enter]', el).forEach(function (n) { n.classList.add('in'); });
    });
    markSteps();
    if (activeId && doc.getElementById(activeId)) { try { doc.getElementById(activeId).focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
    else if (activeAct && activeAct !== 'null|') {
      var parts = activeAct.split('|');
      var cand = $all('[data-act="' + parts[0] + '"]').filter(function (n) { return (n.getAttribute('data-key') || n.getAttribute('data-job') || n.getAttribute('data-slip') || n.getAttribute('data-item') || n.getAttribute('data-id') || '') === parts[1]; })[0];
      if (cand) try { cand.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    }
  }
  function update(which) { recompute(); render(which); autosave(); }
  function autosave() { if (!state.sample) storeSet(M.saveProject(state.project)); }

  function markSteps() {
    $all('.step').forEach(function (a) { if (a.getAttribute('data-go') === state.ui.view) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); });
  }
  function setView(v, o) {
    o = o || {};
    state.ui.view = v;
    if (state.ui.dirty && state.ui.dirty[v]) render([v]);
    $all('.view').forEach(function (s) { s.hidden = s.id !== v; });
    markSteps();
    var cur = $('.step[aria-current="true"]'), rackRow = $('#steps');
    if (cur && rackRow && rackRow.scrollWidth > rackRow.clientWidth) {
      var left = cur.offsetLeft - (rackRow.clientWidth - cur.offsetWidth) / 2;
      try { rackRow.scrollTo({ left: Math.max(0, left), behavior: motionOK ? 'smooth' : 'auto' }); } catch (e) { rackRow.scrollLeft = Math.max(0, left); }
    }
    var sec = doc.getElementById(v);
    if (o.scroll !== false) {
      /* measured from the first sheet's end, because the steps themselves stick to the window once you scroll */
      var top = $('.hero').getBoundingClientRect().bottom + window.pageYOffset;
      window.scrollTo({ top: top, behavior: motionOK ? 'smooth' : 'auto' });
    }
    if (o.focus !== false) { var h = $('h2', sec); if (h) { h.setAttribute('tabindex', '-1'); try { h.focus({ preventScroll: true }); } catch (e) { /* ignore */ } } }
    enterSection(sec);
  }

  /* ---------------- files ---------------- */
  function readFile(file) {
    return new Promise(function (resolve) {
      var r = new FileReader();
      r.onload = function () {
        var buf = r.result, text;
        try { text = new TextDecoder('utf-8', { fatal: true }).decode(buf); }
        catch (e) { try { text = new TextDecoder('windows-1252').decode(buf); } catch (e2) { text = new TextDecoder('utf-8').decode(buf); } }
        resolve({ name: file.name, text: text, size: file.size });
      };
      r.onerror = function () { resolve({ name: file.name, text: '', error: 'Could not read this file.' }); };
      r.readAsArrayBuffer(file);
    });
  }
  function startOwn() {
    if (state.sample) {
      var last = storeGet();
      if (last && state.ui.earlier) storeSet(last, EARLIER_KEY);
      state.project = M.emptyProject();
      state.project.settings.asOf = today();
      state.sample = false;
      state.ui.slipId = null; state.ui.open = {}; state.ui.lastImport = []; state.ui.files = {};
    }
  }
  function today() { return new Date().toISOString().slice(0, 10); }
  function useProject(p, reports) {
    p.settings = p.settings || {};
    if (!p.settings.asOf || p.settings.asOf < today()) p.settings.asOf = today();
    state.project = p; state.sample = false; state.ui.open = {};
    state.ui.lastImport = reports || [];
    recompute();
    state.ui.slipId = V.defaultSlip(M, p, state.an);
    state.ui.yearKey = state.an.currentYear;
    render(); autosave();
  }
  /* Text with no pay date and no amounts is not a payslip, whatever it was taken for: leave it out and say so. */
  function importOne(file, opts) {
    var p = state.project, was = { jobs: p.jobs.slice(), payslips: p.payslips.slice(), shifts: p.shifts.slice() };
    var rep = M.importFile(p, file, opts);
    var empty = rep.kind === 'payslip-text' && rep.added && rep.slips.every(function (s) { return !s.payDate && !s.items.length && M.slipGross(s) == null && s.totals.net == null; });
    if (!empty) return rep;
    Object.assign(p, was);
    return { name: file.name, kind: 'unknown', added: 0, problems: [{ row: 0, reason: 'No pay date or amounts were found in this text.' }] };
  }
  function handleFiles(list, opts) {
    var files = Array.prototype.slice.call(list || []);
    if (!files.length) return;
    var big = files.some(function (f) { return f.size > 4000000; });
    if (big) toast('Reading ' + V.plural(files.length, 'file') + '…');
    Promise.all(files.map(readFile)).then(function (read) {
      var reports = [];
      var proj = read.filter(function (f) { return M.sniffFile(f.name, f.text) === 'project'; });
      if (proj.length) {
        var lp = M.loadProject(proj[0].text);
        if (lp.error) reports.push({ name: proj[0].name, kind: 'project', added: 0, problems: [{ row: 0, reason: lp.error }] });
        else { useProject(lp.project, [{ name: proj[0].name, kind: 'project', added: lp.project.payslips.length, problems: [] }]); setView('payslips', { focus: false }); toast('Opened ' + proj[0].name + ': ' + V.plural(lp.project.payslips.length, 'payslip') + '.'); return; }
      }
      var rest = read.filter(function (f) { return M.sniffFile(f.name, f.text) !== 'project'; });
      if (rest.length) startOwn();
      rest.forEach(function (f) {
        state.ui.files = state.ui.files || {};
        if (f.text) state.ui.files[f.name] = f.text;
        if (f.error || !f.text.trim()) { reports.push({ name: f.name, kind: 'unknown', added: 0, problems: [{ row: 0, reason: f.error || 'The file is empty.' }] }); return; }
        if (/\.(pdf|xlsx|xls|docx|png|jpe?g|heic)$/i.test(f.name)) { reports.push({ name: f.name, kind: 'unknown', added: 0, problems: [{ row: 0, reason: /pdf$/i.test(f.name) ? 'PDFs cannot be read here. Open the payslip, select all the text, copy it and use Paste text (or save it as a .txt file). The Python companion can read simple PDF payslips directly.' : /xlsx?$/i.test(f.name) ? 'Save the spreadsheet as CSV (File, Save as, CSV) and drop that instead.' : 'This kind of file cannot be read. Use payslip text, a CSV or an .ics calendar.' }] }); return; }
        reports.push(importOne({ name: f.name, text: f.text }, Object.assign({ asOf: state.project.settings.asOf }, opts || {})));
      });
      state.ui.lastImport = reports;
      recompute();
      if (!state.ui.slipId || !state.project.payslips.some(function (s) { return s.id === state.ui.slipId; })) state.ui.slipId = V.defaultSlip(M, state.project, state.an);
      state.ui.yearKey = state.an.currentYear;
      render(); autosave();
      showReport();
      arriveRows();
      var added = reports.reduce(function (t, r) { return t + (r.added || 0); }, 0);
      var probs = reports.reduce(function (t, r) { return t + (r.problems || []).length; }, 0);
      toast(added ? 'Read ' + added + ' item' + (added === 1 ? '' : 's') + ' from ' + V.plural(reports.length, 'file') + (probs ? '; ' + V.plural(probs, 'row') + ' skipped or not read, listed under the drop zone.' : '.') : 'Nothing could be read. The reasons are listed under the drop zone.');
    });
  }

  /* ---------------- downloads and copying ---------------- */
  function download(name, text, type) {
    try {
      var blob = new Blob([text], { type: type || 'text/plain;charset=utf-8' });
      var url = URL.createObjectURL(blob);
      var a = doc.createElement('a');
      a.href = url; a.download = name; a.rel = 'noopener';
      doc.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1500);
      return true;
    } catch (e) { toast('This page cannot download files here. Open the app on its own to save ' + name + '.'); return false; }
  }
  function copyText(text) {
    function fallback() {
      var ta = doc.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      doc.body.appendChild(ta); ta.select();
      var ok = false; try { ok = doc.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove(); return ok;
    }
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return fallback(); });
    return Promise.resolve(fallback());
  }
  function stampDone(msg) {
    var st = $('#done-stamp'), note = $('#done-note');
    if (note) note.textContent = msg;
    if (st && !st.classList.contains('shown')) { st.classList.add('shown'); }
    toast(msg);
  }
  function slug(t) { return String(t).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'message'; }
  function fileName(base, ext) { var who = (state.project.person.name || (state.sample ? 'sample' : '')).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''); return 'paid-right' + (who ? '-' + who : '') + '-' + base + '.' + ext; }
  function takeFile(kind) {
    var p = state.project, an = state.an;
    if (kind === 'ledger') { if (download(fileName('payslips', 'csv'), '﻿' + M.ledgerCSV(p, an), 'text/csv;charset=utf-8')) stampDone('Saved the payslip record (' + V.plural(p.payslips.length, 'payslip') + '). Open it in Excel, Numbers or Google Sheets.'); }
    else if (kind === 'checks') { if (download(fileName('checks', 'csv'), '﻿' + M.checksCSV(p, an), 'text/csv;charset=utf-8')) stampDone('Saved every check with its working. Each row is one line of one payslip.'); }
    else if (kind === 'shifts') { if (download(fileName('shifts', 'csv'), '﻿' + M.shiftsCSV(p), 'text/csv;charset=utf-8')) stampDone('Saved ' + V.plural(p.shifts.length, 'shift') + '.'); }
    else if (kind === 'ics') { var r = M.reminders(p, an); if (download(fileName('reminders', 'ics'), M.makeICS(r), 'text/calendar;charset=utf-8')) stampDone('Saved ' + V.plural(r.length, 'reminder') + '. Open the file to add them to your calendar.'); }
    else if (kind === 'print') { render(VIEWS); $all('.view').forEach(function (s) { s.hidden = false; }); doc.documentElement.classList.add('printing'); setTimeout(function () { window.print(); }, 30); }
    else if (kind === 'print-messages') {
      an.actions.forEach(function (a) { state.ui.open['msg:' + a.id] = true; });
      render(['takeaway']);
      $all('.view').forEach(function (s) { s.hidden = s.id !== 'takeaway'; });
      doc.documentElement.classList.add('printing', 'print-messages');
      setTimeout(function () { window.print(); }, 30);
    }
    else if (kind === 'save') saveProject();
  }
  function saveProject() {
    var json = M.saveProject(state.project);
    storeSet(json);
    if (download(fileName('check', 'json'), json, 'application/json')) stampDone('Saved your check. Open it here next payday with "Open a check" and add the new payslip.');
  }

  /* ---------------- toast ---------------- */
  var toastTimer;
  function toast(text, action) {
    var t = $('#toast');
    t.innerHTML = '';
    var p = doc.createElement('span'); p.textContent = text; t.appendChild(p);
    if (action) { var b = doc.createElement('button'); b.type = 'button'; b.className = 'link-btn'; b.textContent = action.label; b.addEventListener('click', function () { t.classList.remove('show'); action.act(); }); t.appendChild(b); }
    var x = doc.createElement('button'); x.type = 'button'; x.className = 'toast-x'; x.setAttribute('aria-label', 'Dismiss'); x.textContent = '×'; x.addEventListener('click', function () { t.classList.remove('show'); }); t.appendChild(x);
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('show'); }, action ? 12000 : 6000);
  }

  /* ---------------- events ---------------- */
  function findSlip(id) { return state.project.payslips.filter(function (s) { return s.id === id; })[0]; }
  function bind() {
    doc.addEventListener('click', onClick);
    doc.addEventListener('change', onChange);
    doc.addEventListener('keydown', function (e) {
      var t = e.target;
      if (e.key === 'Tab') { tabbing = true; setTimeout(function () { tabbing = false; }, 0); }
      else if (e.key === 'Enter') { if (hold) release(); }
      else if (/^(date|time)$/.test(t.type)) typedIn = t;
      if ((e.key === 'Enter' || e.key === ' ') && t.matches && t.matches('tr[data-slip]')) { e.preventDefault(); openSlip(t.getAttribute('data-slip')); }
      if ((e.key === 'Enter' || e.key === ' ') && t.id === 'drop') { e.preventDefault(); $('#file-input').click(); }
    });
    doc.addEventListener('pointerdown', function (e) { pressing = e.target; }, true);
    ['pointerup', 'pointercancel'].forEach(function (n) {
      doc.addEventListener(n, function (e) { pressing = null; if (hold && !(e.target.closest && e.target.closest('select'))) setTimeout(release, 60); }, true);
    });
    doc.addEventListener('focusout', function () { typedIn = null; if (hold && !pressing) setTimeout(release, 0); });
    doc.addEventListener('toggle', function (e) { var k = e.target.getAttribute && e.target.getAttribute('data-fold'); if (k) state.ui.open[k] = e.target.open; }, true);
    if (phone.addEventListener) phone.addEventListener('change', function () { state.ui.phone = phone.matches; render(); });
    $('#file-input').addEventListener('change', function (e) { handleFiles(e.target.files); e.target.value = ''; });
    $('#project-input').addEventListener('change', function (e) { handleFiles(e.target.files); e.target.value = ''; });
    var depth = 0;
    doc.addEventListener('dragenter', function (e) { if (hasFiles(e)) { depth++; doc.body.classList.add('dragging'); } });
    doc.addEventListener('dragleave', function () { depth = Math.max(0, depth - 1); if (!depth) doc.body.classList.remove('dragging'); });
    doc.addEventListener('dragover', function (e) { if (hasFiles(e)) e.preventDefault(); });
    doc.addEventListener('drop', function (e) {
      if (!hasFiles(e)) return;
      e.preventDefault(); depth = 0; doc.body.classList.remove('dragging');
      if (state.ui.view !== 'payslips') setView('payslips', { focus: false });
      handleFiles(e.dataTransfer.files);
    });
    /* workings folded away on screen are printed */
    window.addEventListener('beforeprint', function () { $all('.hol-more:not([open]), .phone-fold:not([open])').forEach(function (d) { d.open = true; d.setAttribute('data-shut', ''); }); });
    window.addEventListener('afterprint', function () { $all('.hol-more[data-shut], .phone-fold[data-shut]').forEach(function (d) { d.open = false; d.removeAttribute('data-shut'); }); });
    window.addEventListener('afterprint', function () { doc.documentElement.classList.remove('printing', 'print-messages'); setView(state.ui.view, { scroll: false, focus: false }); });
  }
  function hasFiles(e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0; }
  function openSlip(id) { state.ui.slipId = id; render(['check', 'payslips']); setView('check'); }
  function toggle(key, which) { state.ui.open[key] = !state.ui.open[key]; render(which); }

  function onClick(e) {
    if (e.target.closest('[data-act], [data-go], tr[data-slip]') && !e.target.closest('select, input')) { hold = false; if (waiting) setTimeout(release, 0); }
    var go = e.target.closest('[data-go]');
    if (go) {
      e.preventDefault();
      setView(go.getAttribute('data-go'), { focus: !go.classList.contains('step') });
      if (go.getAttribute('data-focus') === 'drop') { var d = $('#drop'); if (d) try { d.focus({ preventScroll: true }); } catch (er) { /* ignore */ } }
      return;
    }
    var row = e.target.closest('tr[data-slip]');
    if (row && !e.target.closest('button, input, select, a')) { openSlip(row.getAttribute('data-slip')); return; }
    var el = e.target.closest('[data-act]');
    if (!el) return;
    var act = el.getAttribute('data-act');
    if (el.tagName === 'SELECT' || (el.tagName === 'INPUT' && el.type !== 'button')) return;
    switch (act) {
      case 'choose-files': if (!e.target.closest('button')) $('#file-input').click(); break;
      case 'open-project': $('#project-input').click(); break;
      case 'save-project': saveProject(); break;
      case 'toggle-paste': state.ui.open.paste = !state.ui.open.paste; render(['payslips']); if (state.ui.open.paste) { var ta = $('#paste-text'); if (ta) { openFrom(el, $('#paste-panel')); ta.focus(); } } break;
      case 'toggle-type': state.ui.open.type = !state.ui.open.type; render(['payslips']); if (state.ui.open.type) { var td = $('#t-date'); if (td) { openFrom(el, $('#type-panel')); td.focus(); } } break;
      case 'read-paste': readPaste(); break;
      case 'add-typed': addTyped(); break;
      case 'reopen': reopen(); break;
      case 'load-sample': sampleAgain(); render(); setView('payslips', { focus: false }); break;
      case 'toggle-job': toggle('job:' + el.getAttribute('data-job'), ['payslips']); break;
      case 'toggle-person': toggle('person', ['payslips']); break;
      case 'toggle-noshift': toggle('noshift:' + el.getAttribute('data-job'), ['hours']); break;
      case 'show-all': toggle(el.getAttribute('data-key'), [el.closest('.view').id]); break;
      case 'remove-job': removeJob(el.getAttribute('data-job')); break;
      case 'template': var tf = el.getAttribute('data-file'); if (download(tf, samples().templates[tf], 'text/csv;charset=utf-8')) toast('Saved ' + tf + '. Fill it in, save as CSV and drop it here.'); break;
      case 'slip-step': stepSlip(+el.getAttribute('data-step')); break;
      case 'toggle-line': var k = 'line:' + el.getAttribute('data-key'); state.ui.open[k] = el.getAttribute('aria-expanded') === 'true' ? false : true; render(['check']); break;
      case 'toggle-hours': var hk = el.getAttribute('data-key'); state.ui.open[hk] = el.getAttribute('aria-expanded') === 'true' ? false : true; render(['hours']); break;
      case 'toggle-fix': toggle('fix:' + el.getAttribute('data-slip'), ['check']); break;
      case 'apply-fix': applyFix(el.getAttribute('data-slip')); break;
      case 'remove-slip': removeSlip(el.getAttribute('data-slip')); break;
      case 'ded-kind': setDedKind(el); break;
      case 'add-rota': addRota(); break;
      case 'copy-msg': copyMsg(el.getAttribute('data-id')); break;
      case 'eml': emlMsg(el.getAttribute('data-id')); break;
      case 'copy-short': copyShort(el.getAttribute('data-id')); break;
      case 'toggle-short': var sk = 'short:' + el.getAttribute('data-key'); state.ui.open[sk] = !state.ui.open[sk]; break;
      case 'file': takeFile(el.getAttribute('data-kind')); break;
      case 'add-earlier': addEarlier(el.getAttribute('data-year')); break;
      case 'remove-earlier': state.project.person.earlier.splice(+el.getAttribute('data-index'), 1); update(); toast('Removed.'); break;
      case 'toggle-cols': state.ui.open['cols:' + el.getAttribute('data-file')] = !el.closest('details').open; break;
      case 'toggle-msg': var mk = 'msg:' + el.getAttribute('data-key'); state.ui.open[mk] = !state.ui.open[mk]; break;
    }
  }

  function num(v) { var p = M.parseMoney(v); return p == null ? null : p; }
  function onChange(e) {
    var el = e.target;
    holdFor(el);
    var jf = el.getAttribute('data-jobfield');
    if (jf) {
      var form = el.closest('[data-job]'); var job = M.jobById(state.project, form.getAttribute('data-job'));
      if (!job) return;
      var v = el.type === 'checkbox' ? el.checked : el.value;
      if (jf === 'rate') v = num(v);
      if (jf === 'payLag') v = Math.max(0, Math.min(35, parseInt(v, 10) || 0));
      if (jf === 'code') { var c = M.parseTaxCode(v); v = c.valid ? c.canonical : String(v).toUpperCase().trim(); }
      if (jf.indexOf('pension.') === 0) {
        job.pension = Object.assign({ status: 'none', basis: 'qualifying', eePct: 5, method: 'net' }, job.pension || {});
        var key = jf.split('.')[1]; job.pension[key] = key === 'eePct' ? (parseFloat(v) || 0) : v;
      } else job[jf] = v;
      if (jf === 'freq') job.payLag = v === 'monthly' ? 0 : 5;
      update(); return;
    }
    var pf = el.getAttribute('data-personfield');
    if (pf) {
      var pv = el.type === 'checkbox' ? el.checked : el.value;
      if (pf === 'otherIncome') pv = num(pv) || 0;
      if (pf === 'allowance') { var a = M.parseNumber(pv); pv = a == null ? null : Math.round(a); }
      if (pf === 'dob') pv = M.parseDate(pv);
      state.project.person[pf] = pv;
      update(); return;
    }
    var act = el.getAttribute('data-act');
    if (act === 'col-key' || act === 'table-kind') { remapFile(el.getAttribute('data-file')); return; }
    if (act === 'slip-pick') { state.ui.slipId = el.value; render(['check', 'payslips']); return; }
    if (act === 'year-pick') { state.ui.yearKey = el.value; render(['year']); return; }
    if (act === 'expected') { var job2 = M.jobById(state.project, el.getAttribute('data-job')); var ev = num(el.value); job2.expectedPay = ev == null ? null : ev; update(); return; }
    if (act === 'stopped') { var job3 = M.jobById(state.project, el.getAttribute('data-job')); job3.stopped = el.checked; update(); return; }
    if (act === 'toggle-item') {
      var id = el.getAttribute('data-item'), opt = el.getAttribute('data-optional') === '1';
      var st = state.project.settings;
      st.include = st.include || {}; st.exclude = st.exclude || {};
      if (opt) st.include[id] = el.checked; else st.exclude[id] = !el.checked;
      update(['takeaway']); return;
    }
    if (act === 'mark-sent') { state.project.marks = state.project.marks || {}; state.project.marks[el.getAttribute('data-id')] = el.checked ? new Date().toISOString().slice(0, 10) : null; update(['takeaway']); return; }
  }

  function readPaste() {
    var text = ($('#paste-text') || {}).value || '';
    if (!text.trim()) { toast('Paste the text first.'); $('#paste-text').focus(); return; }
    var sel = ($('#paste-job') || {}).value || '';
    startOwn();
    var opts = { asOf: state.project.settings.asOf };
    if (sel === 'new') { var j = M.newJob({ name: 'Job ' + (state.project.jobs.length + 1) }); state.project.jobs.push(j); opts.jobId = j.id; }
    else if (sel) opts.jobId = sel;
    var rep = importOne({ name: 'Pasted text', text: text }, opts);
    state.ui.lastImport = [rep];
    state.ui.open.paste = !rep.added;
    state.ui.unread = rep.added ? '' : text;
    recompute();
    if (rep.slips && rep.slips[0]) state.ui.slipId = rep.slips[0].id;
    render(); autosave();
    if (rep.added) showReport();
    arriveRows();
    toast(rep.added ? 'Read ' + V.plural(rep.added, rep.kind === 'payslip-text' || rep.kind === 'payslips' ? 'payslip' : 'shift') + ' from the pasted text.' : 'Nothing could be read from the text. The reason is listed under the drop zone.');
  }
  /* Read a table again with the columns or kind the person picked. */
  function remapFile(name) {
    var text = (state.ui.files || {})[name];
    if (text == null) return;
    var sel = $all('select[data-file]').filter(function (s) { return s.getAttribute('data-file') === name; });
    var kindSel = sel.filter(function (s) { return s.getAttribute('data-act') === 'table-kind'; })[0];
    var kind = kindSel ? kindSel.value : 'payslips';
    var prev = (state.ui.lastImport || []).filter(function (r) { return r.name === name; })[0];
    var columns = null;
    if (prev && prev.kind === kind) columns = sel.filter(function (s) { return s.getAttribute('data-act') === 'col-key'; }).map(function (s) { return s.value || null; });
    state.project.payslips = state.project.payslips.filter(function (s) { return !(s.source && s.source.name === name); });
    state.project.shifts = state.project.shifts.filter(function (s) { return String(s.source || '').indexOf(name + ' row ') !== 0; });
    var rep = M.importFile(state.project, { name: name, text: text }, { kind: kind, columns: columns, asOf: state.project.settings.asOf });
    state.ui.open['cols:' + name] = true;
    state.ui.lastImport = (state.ui.lastImport || []).map(function (r) { return r.name === name ? rep : r; });
    recompute();
    if (!state.project.payslips.some(function (s) { return s.id === state.ui.slipId; })) state.ui.slipId = V.defaultSlip(M, state.project, state.an);
    render(); autosave();
    var sel2 = $all('select[data-file]').filter(function (s) { return s.getAttribute('data-file') === name; })[0];
    if (sel2) try { sel2.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    toast(rep.added ? 'Read ' + name + ' again: ' + V.plural(rep.added, kind === 'shifts' ? 'shift' : 'payslip') + '.' : 'Still nothing read from ' + name + ': ' + ((rep.problems[0] || {}).reason || 'pick the pay date column.'));
  }
  function addEarlier(yk) {
    var name = ($('#e-name') || {}).value || '', pay = num(($('#e-pay') || {}).value), tax = num(($('#e-tax') || {}).value);
    if (pay == null) { toast('Add the total pay to date from the P45.'); $('#e-pay').focus(); return; }
    state.project.person.earlier = state.project.person.earlier || [];
    state.project.person.earlier.push({ yearKey: yk, name: name.trim() || 'Earlier job', pay: pay, tax: tax || 0 });
    if (state.sample) state.sample = false;
    update();
    toast('Added ' + (name.trim() || 'the earlier job') + ' to ' + M.RATES[yk].label + '.');
  }
  function addTyped() {
    function v(id) { var el = $('#t-' + id); return el ? el.value : ''; }
    var date = M.parseDate(v('date'));
    if (!date) { toast('Add the pay date first.'); $('#t-date').focus(); return; }
    startOwn();
    var jobSel = v('job'); var job = M.jobById(state.project, jobSel);
    if (!job) { job = M.newJob({ name: 'Job ' + (state.project.jobs.length + 1) }); state.project.jobs.push(job); }
    var s = M.newSlip({ source: { kind: 'form', name: 'Typed in' } });
    s.payDate = date; s.jobId = job.id;
    if (v('code').trim()) s.code = v('code').trim().toUpperCase();
    var hours = M.parseNumber(v('hours')), rate = num(v('rate')), gross = num(v('gross'));
    if (hours != null && rate != null) s.items.push({ group: 'pay', type: 'basic', label: 'Basic pay', units: hours, rate: rate, amount: Math.round(hours * rate) });
    if (gross != null) { s.totals.gross = gross; if (!s.items.length) s.items.push({ group: 'pay', type: 'basic', label: 'Pay', units: hours, rate: null, amount: gross }); }
    [['tax', 'Tax'], ['ni', 'National Insurance'], ['sl', 'Student loan'], ['pension', 'Pension'], ['other', 'Other deduction']].forEach(function (d) { var a = num(v(d[0])); if (a != null) s.items.push({ group: 'ded', type: d[0], label: d[1], units: null, rate: null, amount: d[0] === 'tax' ? a : Math.abs(a) }); });
    var net = num(v('net')); if (net != null) s.totals.net = net;
    M.finishSlip(s);
    var r = M.addSlips(state.project, [s], job.id);
    state.ui.lastImport = [{ name: 'Typed in', kind: 'payslips', added: r.added.length, problems: r.duplicates.length ? [{ row: 0, reason: 'Already loaded: skipped.' }] : [] }];
    state.ui.open.type = false; state.ui.slipId = s.id;
    update(); setView('check');
  }
  function addRota() {
    var text = ($('#rota-text') || {}).value || '';
    if (!text.trim()) { toast('Paste some rota lines first.'); return; }
    var jobId = ($('#rota-job') || {}).value;
    var rep = M.importFile(state.project, { name: 'Pasted rota', text: text }, { kind: 'rota', jobId: jobId, asOf: state.project.settings.asOf || M.latestDate(state.project) });
    /* lines that could not be read stay in the box to be put right */
    var shifts = M.parseRotaText(text, { asOf: state.project.settings.asOf }).shifts;
    var left = text.split(/\r?\n/).filter(function (l, i) { return l.trim() && !shifts.some(function (s) { return s.source === 'Pasted rota line ' + (i + 1); }); });
    state.ui.unreadRota = left.join('\n');
    if (left.length) state.ui.open.addshifts = true;
    update();
    toast((rep.added ? 'Added ' + V.plural(rep.added, 'shift') + '.' : 'No shifts added.') + (left.length ? ' ' + V.plural(left.length, 'line') + ' could not be read and ' + (left.length === 1 ? 'is' : 'are') + ' still in the box.' : '') + (rep.problems[0] ? ' ' + rep.problems[0].reason : ''));
  }
  function applyFix(id) {
    var s = findSlip(id); if (!s) return;
    var form = $('.fix-form');
    function val(k) { var el = $('[data-fix="' + k + '"]', form); return el ? el.value : ''; }
    var pd = M.parseDate(val('payDate')); if (pd) s.payDate = pd;
    s.code = val('code').trim().toUpperCase() || null;
    s.niLetter = val('niLetter').trim().toUpperCase().charAt(0) || null;
    s.period = parseInt(val('period'), 10) || null;
    s.jobId = val('jobId') || s.jobId;
    function setDed(type, label, raw) {
      var a = num(raw);
      s.items = s.items.filter(function (i) { return !(i.group === 'ded' && i.type === type); });
      if (a != null) s.items.push({ group: 'ded', type: type, label: label, units: null, rate: null, amount: type === 'tax' ? a : Math.abs(a) });
    }
    setDed('tax', 'Tax', val('tax')); setDed('ni', 'National Insurance', val('ni')); setDed('sl', 'Student loan', val('sl')); setDed('pension', 'Pension', val('pension'));
    var g = num(val('gross')); if (g != null) s.totals.gross = g;
    var n = num(val('net')); s.totals.net = n;
    var yt = num(val('ytdTaxable')); if (yt != null) s.ytd.taxable = yt; else delete s.ytd.taxable;
    var yx = num(val('ytdTax')); if (yx != null) s.ytd.tax = yx; else delete s.ytd.tax;
    M.finishSlip(s);
    state.ui.open['fix:' + id] = false;
    update();
    toast('Rechecked with your corrections.');
  }
  function takeOut(change, msg) {
    var p = state.project, was = { jobs: p.jobs, payslips: p.payslips, shifts: p.shifts }, slip = state.ui.slipId;
    change(p);
    state.ui.slipId = null; recompute(); state.ui.slipId = V.defaultSlip(M, p, state.an); render(); autosave();
    toast(msg, { label: 'Undo', act: function () {
      if (state.project !== p) return;
      Object.assign(p, was); recompute(); state.ui.slipId = slip; render(); autosave(); toast('Put back.');
    } });
  }
  function removeSlip(id) {
    takeOut(function (p) { p.payslips = p.payslips.filter(function (s) { return s.id !== id; }); }, 'Payslip removed.');
  }
  function removeJob(id) {
    var job = M.jobById(state.project, id); if (!job) return;
    takeOut(function (p) {
      p.jobs = p.jobs.filter(function (j) { return j.id !== id; });
      p.payslips = p.payslips.filter(function (s) { return s.jobId !== id; });
      p.shifts = p.shifts.filter(function (s) { return s.jobId !== id; });
    }, 'Removed ' + job.name + ' and its payslips.');
  }
  function setDedKind(el) {
    var job = M.jobById(state.project, el.getAttribute('data-job')); if (!job) return;
    job.deductionKinds = job.deductionKinds || {};
    job.deductionKinds[String(el.getAttribute('data-label')).toLowerCase().trim()] = el.getAttribute('data-kind');
    update();
  }
  function stepSlip(d) {
    var all = state.project.payslips.slice().sort(function (a, b) { return (a.payDate || '') < (b.payDate || '') ? -1 : 1; });
    var i = all.map(function (s) { return s.id; }).indexOf(state.ui.slipId);
    var n = all[Math.max(0, Math.min(all.length - 1, i + d))];
    if (n) { state.ui.slipId = n.id; render(['check', 'payslips']); var b = $('[data-act="slip-step"][data-step="' + d + '"]'); if (b && !b.disabled) b.focus(); else { var sp = $('#slip-pick'); if (sp) sp.focus(); } }
  }
  function actionById(id) { return state.an.actions.filter(function (a) { return a.id === id; })[0]; }
  function copyMsg(id) {
    var a = actionById(id); if (!a || !a.message) return;
    var text = a.message.body;
    var where = a.who === 'hmrc' ? 'HMRC: paste it into the HMRC app\'s message or use it when you call.' : a.who === 'slc' ? 'the Student Loans Company: paste it into a message in your online account.' : a.title.replace(/^Ask /, '') + ': paste it into an email (subject: "' + a.message.subject + '") or the staff app.';
    copyText(text).then(function (ok) { if (ok) stampDone('Copied the message for ' + where); else toast('Copying is blocked here. Open "Read the message" and select the text.'); });
  }
  function copyShort(id) {
    var a = actionById(id); if (!a || !a.short) return;
    copyText(a.short).then(function (ok) { if (ok) stampDone('Copied the short version for ' + a.title.replace(/^Ask /, '') + ': paste it into WhatsApp, Teams or your staff app.'); else toast('Copying is blocked here. Open "Read the short version" and select the text.'); });
  }
  function emlMsg(id) {
    var a = actionById(id); if (!a || !a.message) return;
    var who = a.who === 'payroll' ? 'payroll-' + slug(a.title.replace(/^Ask /, '').replace(/ payroll$/, '')) : a.who === 'slc' ? 'student-loans-company' : a.who;
    if (download(fileName(who, 'eml'), M.makeEml(a.message, ''), 'message/rfc822')) stampDone('Saved the email draft. Open it in your mail app, add the address and send.');
  }

  /* ---------------- motion ---------------- */
  function openFrom(btn, panel) {
    if (!motionOK || !panel || !btn || !panel.animate) return;
    var b = btn.getBoundingClientRect(), p = panel.getBoundingClientRect();
    var ox = Math.max(0, Math.min(p.width, b.left + b.width / 2 - p.left)), oy = Math.max(0, b.top + b.height / 2 - p.top);
    panel.style.transformOrigin = ox + 'px ' + oy + 'px';
    panel.animate([{ opacity: 0, transform: 'scale(.94)' }, { opacity: 1, transform: 'scale(1)' }], { duration: 220, easing: 'cubic-bezier(.2,.7,.2,1)' });
  }
  /* The first sheet changes height as files are read, so bring what was read back into view. */
  function showReport() {
    var el = $('#import-report'); if (!el || state.ui.view !== 'payslips') return;
    var b = el.getBoundingClientRect();
    if (b.top < 80 || b.top > window.innerHeight * .6) el.scrollIntoView({ block: 'start', behavior: motionOK ? 'smooth' : 'auto' });
  }
  function arriveRows() {
    if (!motionOK) return;
    var items = $all('#import-report .reads > li');
    var drop = $('#drop');
    if (!drop || !items.length || !items[0].animate) return;
    var d = drop.getBoundingClientRect();
    items.forEach(function (li, i) {
      var r = li.getBoundingClientRect();
      li.animate([{ opacity: 0, transform: 'translate(' + Math.round(d.left - r.left) * 0.25 + 'px,' + Math.round(d.top - r.top) * 0.25 + 'px)' }, { opacity: 1, transform: 'none' }], { duration: 240, delay: i * 40, easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'backwards' });
    });
  }
  function enterSection(sec) {
    if (!motionOK || !sec || !doc.documentElement.classList.contains('motion')) return;
    /* the paper feeds up a few lines; nothing is hidden while it does */
    if (sec.animate) sec.animate([{ transform: 'translateY(72px)' }, { transform: 'none' }], { duration: 210, easing: 'steps(3, end)' });
  }
  function startMotion() {
    if (!motionOK) return;
    doc.documentElement.classList.add('motion');
    /* the stamp comes down once on the first page, already readable as it lands */
    var st = $('#run-summary .ink-stamp');
    if (st && st.animate) st.animate([{ transform: 'rotate(-7deg) scale(1.35)' }, { transform: 'rotate(-7deg) scale(1)' }], { duration: 200, delay: 350, easing: 'cubic-bezier(.5,0,.9,.4)', fill: 'backwards' });
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('seen'); io.unobserve(en.target); } });
      }, { rootMargin: '0px 0px -10% 0px' });
      $all('.foot').forEach(function (n) { io.observe(n); });
    }
  }

  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', init); else init();
})();
/* UI END */
