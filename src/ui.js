/* Ghost deck: the interface. All the reading and checking is in the model
   above (window.GhostDeck); this file draws the views and handles input. */
(function () {
  'use strict';
  var G = window.GhostDeck;
  var Board = window.GhostDeckBoard;
  var SAMPLES = window.GD_SAMPLES || {};
  var doc = document;
  var root = doc.documentElement;
  var reduceMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  if (!reduceMotion) root.classList.add('motion');
  var touch = !!(window.matchMedia && window.matchMedia('(hover: none) and (pointer: coarse)').matches); // nothing to drag with

  var store = (function () {
    try { var k = '__gd_probe'; window.localStorage.setItem(k, '1'); window.localStorage.removeItem(k); return window.localStorage; } catch (e) { return null; }
  })();
  var STORE_KEY = 'ghost-deck:last-review';

  var SAMPLE_LIST = [
    { key: 'v1', label: 'Case deck, first draft', note: 'case-deck-v1.pptx' },
    { key: 'v2', label: 'Case deck, revised', note: 'case-deck-v2.pptx' },
    { key: 'outline', label: 'Society outline', note: 'messy-outline.md' },
    { key: 'csv', label: 'Treasurer\'s ghost deck', note: 'messy-ghost-deck.csv' }
  ];

  var state = {
    deck: null, bytes: null, settings: G.settingsFrom({}), marks: {}, newTitles: {}, analysis: null,
    view: 'deck', slide: null, sample: 'v1', isSample: true, editing: null,
    filters: { sev: 'all', area: 'all', status: 'open' }, compare: null, loadError: null, stored: null,
    recent: {}, rehearsals: [], clock: null, folds: {}, noting: {}, prior: null,
    drafts: { brief: null, paste: null, titles: {} } // typed but not used yet, kept while the page redraws
  };

  // ---------------------------------------------------------------- helpers
  function h(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function $(sel, el) { return (el || doc).querySelector(sel); }
  function $all(sel, el) { return Array.prototype.slice.call((el || doc).querySelectorAll(sel)); }
  function plural(n, w, many) { return n + ' ' + (n === 1 ? w : (many || w + 's')); }
  function slideByN(n) {
    var a = state.analysis;
    if (!a) return null;
    for (var i = 0; i < a.slides.length; i++) if (a.slides[i].n === n) return a.slides[i];
    return null;
  }
  function rawSlide(n) {
    for (var i = 0; i < state.deck.slides.length; i++) if (state.deck.slides[i].n === n) return state.deck.slides[i];
    return null;
  }
  function baseName() {
    var nm = (state.deck && state.deck.name) || 'deck';
    return nm.replace(/\.[A-Za-z0-9]+$/, '').replace(/[^A-Za-z0-9 _-]+/g, '').trim().replace(/\s+/g, '-') || 'deck';
  }
  function markOf(id) { var m = state.marks[id]; return m && m.status ? m.status : 'open'; }
  function issuesFor(n) {
    return state.analysis.issues.filter(function (it) { return it.slide === n || (!it.slide && it.slides.indexOf(n) >= 0); });
  }
  var SEV_NAME = { high: 'Fix first', medium: 'Fix', low: 'Consider' };
  var SEV_CLASS = { high: 'pen', medium: 'hi', low: 'steel' };
  var ROLE_NAME = { title: 'Title slide', agenda: 'Agenda', divider: 'Divider', summary: 'Summary', recommendation: 'Recommendation', nextsteps: 'Next steps', close: 'Close', appendix: 'Appendix', content: 'Content' };
  var SOURCE_NAME = { placeholder: 'title box', guessed: 'biggest text at the top', empty: 'empty title box', none: 'no title', outline: 'outline' };

  // ---------------------------------------------------------------- loading
  function b64(s) { return G.base64ToBytes(s); }

  function loadSample(key) {
    var deck, bytes = null;
    try {
      if (key === 'v1' || key === 'v2') { bytes = b64(SAMPLES[key]); deck = G.readPptx(bytes, SAMPLE_LIST.filter(function (x) { return x.key === key; })[0].note); }
      else if (key === 'outline') deck = G.readOutline(SAMPLES.outline, 'messy-outline.md');
      else deck = G.readAny(b64(SAMPLES.csv), 'messy-ghost-deck.csv');
    } catch (e) { showLoadError(e); return; }
    state.sample = key;
    setDeck(deck, bytes, { isSample: true, brief: key === 'v1' || key === 'v2' ? SAMPLES.brief : '' });
  }

  function setDeck(deck, bytes, opts) {
    opts = opts || {};
    state.deck = deck;
    state.bytes = deck.kind === 'pptx' ? bytes : null;
    state.isSample = !!opts.isSample;
    state.marks = opts.marks || {};
    state.newTitles = opts.newTitles || {};
    state.rehearsals = opts.rehearsals || [];
    state.drafts = { brief: null, paste: null, titles: {} };
    if (!state.isSample) keepPrior(opts.from);
    stopClock();
    if (opts.settings) state.settings = G.settingsFrom(opts.settings);
    else {
      if (state.settings.appendixFrom !== 'auto' && state.settings.appendixFrom !== 'none') state.settings.appendixFrom = 'auto';
      state.settings.brief = opts.brief || '';
    }
    state.loadError = null;
    state.editing = null;
    state.compare = null;
    state.slide = null;
    state.recent = {};
    state.fixLimit = 0;
    analyse();
    renderAll();
    if (!state.isSample) autosave();
  }

  // opening another deck replaces the saved review, so one with work in it stays a click away
  function keepPrior(from) {
    var old = storedReview();
    if (!old || old.raw === from) return;
    state.prior = old.worked ? old : null;
  }

  function analyse() {
    var t0 = Date.now();
    state.analysis = G.analyse(state.deck, state.settings, { newTitles: state.newTitles });
    state.lastAnalyseMs = Date.now() - t0;
    if (state.slide === null || !slideByN(state.slide)) {
      var first = state.analysis.issues.filter(function (it) { return it.slide; })[0];
      state.slide = first ? first.slide : (state.analysis.slides[0] ? state.analysis.slides[0].n : null);
    }
  }

  function readFile(file, then) {
    var reader = new FileReader();
    reader.onload = function () { then(new Uint8Array(reader.result)); };
    reader.onerror = function () { showLoadError({ message: 'The file could not be read from your device. Try saving it again and loading the copy.' }); };
    reader.readAsArrayBuffer(file);
  }

  function loadFile(file) {
    if (!file) return;
    if (file.size > 200 * 1024 * 1024) { showLoadError({ message: 'This file is over 200 MB. Save a copy with compressed pictures (File, Compress Pictures in PowerPoint) and load that.' }); return; }
    setBusy(true, 'Reading ' + file.name + '...');
    readFile(file, function (bytes) {
      setTimeout(function () {
        try {
          if (/\.json$/i.test(file.name)) { openReviewBytes(bytes, file.name); return; }
          var deck = G.readAny(bytes, file.name);
          setDeck(deck, bytes, {});
          switchView('deck', { focus: true });
          toast('Read ' + file.name, plural(deck.slides.length, 'slide') + ' read. The other steps now show this deck.');
        } catch (e) { showLoadError(e, file.name); }
        finally { setBusy(false); }
      }, 20);
    });
  }

  function openReviewBytes(bytes, name, from) {
    try {
      var p = G.readProject(bytes);
      setDeck(p.deck, p.original, { marks: p.marks, newTitles: p.newTitles, settings: p.settings, rehearsals: p.rehearsals, from: from });
      setBusy(false);
      switchView('fixes');
      var done = countDone();
      toast('Opened ' + (name || 'the review'), 'Back where you left off: ' + done + ' of ' + state.analysis.issues.length + ' issues dealt with.' + (p.original ? '' : ' Load the .pptx again if you want to download it with new titles.'));
    } catch (e) { setBusy(false); showLoadError(e, name); }
  }

  function showLoadError(e, name) {
    setBusy(false);
    state.loadError = (name ? name + ': ' : '') + (e && e.message ? e.message : String(e));
    switchView('deck');
    renderDeck();
    var drop = $('#drop');
    if (drop) drop.focus();
  }

  function setBusy(on, msg) {
    var drop = $('#drop');
    if (!drop) return;
    drop.setAttribute('aria-busy', on ? 'true' : 'false');
    var t = $('.drop-title', drop);
    if (on && t) t.textContent = msg || 'Reading...';
  }

  function autosave() {
    if (!store || state.isSample) return;
    try {
      var keep = state.bytes && state.bytes.length < 3 * 1024 * 1024 ? state.bytes : null;
      store.setItem(STORE_KEY, G.projectFile({ savedAt: new Date().toISOString(), settings: state.settings, deck: state.deck, marks: state.marks, newTitles: state.newTitles, rehearsals: state.rehearsals, original: keep }));
    } catch (e) { /* storage full or blocked: saving the review file still works */ }
  }
  function storedReview() {
    if (!store) return null;
    try {
      var raw = store.getItem(STORE_KEY);
      if (!raw) return null;
      var p = JSON.parse(raw);
      if (!p || !p.deck) return null;
      var worked = Object.keys(p.marks || {}).length + Object.keys(p.newTitles || {}).length + (p.rehearsals || []).length > 0;
      return { raw: raw, name: p.deck.name, savedAt: p.savedAt, worked: worked };
    } catch (e) { return null; }
  }

  // ---------------------------------------------------------------- outputs
  function download(name, data, mime) {
    var blob = data instanceof Uint8Array ? new Blob([data], { type: mime }) : new Blob([data], { type: mime + ';charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = doc.createElement('a');
    a.href = url; a.download = name; a.rel = 'noopener';
    doc.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1500);
  }
  function copyText(text, done) {
    function fallback() {
      var ta = doc.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      doc.body.appendChild(ta); ta.select();
      var ok = false;
      try { ok = doc.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      done(ok);
    }
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
    else fallback();
  }
  var toastTimer = null;
  function toast(title, body) {
    var el = $('#toast');
    el.innerHTML = '<strong>' + h(title) + '</strong>' + (body ? h(body) : '');
    el.classList.remove('show');
    void el.offsetWidth;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(hideToast, 5200);
  }
  function hideToast() { $('#toast').classList.remove('show'); }

  function doExport(kind) {
    var a = state.analysis, nm = baseName();
    if (kind === 'csv') {
      download(nm + '-fix-list.csv', '\ufeff' + G.issuesCsv(a, state.marks), 'text/csv');
      toast('Saved ' + nm + '-fix-list.csv', 'Open it in Excel or Google Sheets, or paste it into the team\'s tracker: one row per issue with its status and your notes.');
    } else if (kind === 'storyline') {
      copyText(G.storylineMarkdown(a, state.newTitles), function (ok) {
        if (ok) toast('Storyline copied', 'Paste it into the team chat or a doc: every title in order, with labels marked and new titles shown.');
        else { download(nm + '-storyline.md', G.storylineMarkdown(a, state.newTitles), 'text/markdown'); toast('Saved ' + nm + '-storyline.md', 'Copying was blocked here, so it was saved as a file instead.'); }
      });
    } else if (kind === 'summary') {
      var text = G.execSummary(a, state.newTitles);
      if (!text) { toast('Nothing to summarise yet', 'Rewrite the label titles first: the summary is built from titles that make a point.'); return; }
      copyText(text, function (ok) {
        if (ok) toast('Executive summary copied', 'A draft built from your action titles. Paste it onto slide 2 and tighten it.');
        else { download(nm + '-executive-summary.txt', text, 'text/plain'); toast('Saved ' + nm + '-executive-summary.txt', 'Copying was blocked here, so it was saved as a file.'); }
      });
    } else if (kind === 'changes') {
      var ch = G.titleChanges(a, state.newTitles);
      if (!ch) { toast('No new titles yet', 'Use Rewrite on the Storyline step, then come back.'); return; }
      copyText(ch, function (ok) {
        if (ok) toast('Title changes copied', 'Each slide with its old and new title, ready to paste into the deck or the team chat.');
        else { download(nm + '-title-changes.txt', ch, 'text/plain'); toast('Saved ' + nm + '-title-changes.txt', 'Copying was blocked here, so it was saved as a file.'); }
      });
    } else if (kind === 'annotated') {
      if (!state.bytes) { toast('Load the .pptx first', 'Comments can only be written into a .pptx you have loaded in this session.'); return; }
      try {
        var stamp = new Date().toISOString().replace(/Z$/, '').replace(/\.\d+$/, '.000');
        var ann = G.exportPptx(state.bytes, state.deck, a, { newTitles: state.newTitles, marks: state.marks, comments: true, when: stamp });
        if (!ann.comments && !ann.changed.length) { toast('Nothing to write', 'Every issue is marked as dealt with and no titles were rewritten.'); return; }
        download(nm + '-reviewed.pptx', ann.bytes, 'application/vnd.openxmlformats-officedocument.presentationml.presentation');
        toast('Saved ' + nm + '-reviewed.pptx', plural(ann.comments, 'comment') + ' from "Ghost deck review" on ' + plural(ann.commented.length, 'slide') + (ann.changed.length ? ', and new titles on ' + G.listSlides(ann.changed) : '') + '. Open it in PowerPoint or LibreOffice and work through the comments; share it so everyone sees them.');
      } catch (e) { toast('Could not write the deck', e.message); }
    } else if (kind === 'pptx') {
      if (!state.bytes) { toast('Load the .pptx first', 'New titles can only be written into a .pptx you have loaded in this session.'); return; }
      try {
        var res = G.retitlePptx(state.bytes, state.deck, state.newTitles);
        if (!res.changed.length) { toast('No titles to change', res.skipped.length ? 'Slides ' + G.listSlides(res.skipped) + ' have no title box to write into.' : 'Rewrite some titles on the Storyline step first.'); return; }
        download(nm + '-new-titles.pptx', res.bytes, 'application/vnd.openxmlformats-officedocument.presentationml.presentation');
        toast('Saved ' + nm + '-new-titles.pptx', 'New titles on ' + plural(res.changed.length, 'slide') + ' (' + G.listSlides(res.changed) + '); everything else is untouched. Open it in PowerPoint, Google Slides or Keynote.' + (res.skipped.length ? ' Slides ' + G.listSlides(res.skipped) + ' had no title box, so change those by hand.' : ''));
      } catch (e) { toast('Could not write the deck', e.message); }
    } else if (kind === 'rehearsals') {
      download(nm + '-run-times.csv', '\ufeff' + G.rehearsalCsv(a, state.rehearsals, state.newTitles), 'text/csv');
      toast('Saved ' + nm + '-run-times.csv', 'Planned seconds for each slide beside every timed run, to see where the talk is gaining or losing time.');
    } else if (kind === 'runsheet') {
      download(nm + '-run-sheet.csv', '\ufeff' + G.runSheetCsv(a, state.newTitles), 'text/csv');
      toast('Saved ' + nm + '-run-sheet.csv', 'Start times, speakers and seconds per slide: print it for the rehearsal or share it with the team.');
    } else if (kind === 'review') {
      saveReview();
    } else if (kind === 'print') {
      printPack('review');
    } else if (kind === 'cards') {
      printPack('cards');
    } else if (kind === 'template') {
      download('ghost-deck-template.csv', '\ufeff' + G.templateCsv(), 'text/csv');
      toast('Saved ghost-deck-template.csv', 'One row per slide: Slide, Section, Title, Body (points split by semicolons), Notes, Source, Speaker. Fill it in, then load it here.');
    }
  }

  function saveReview() {
    var nm = baseName();
    var keep = state.bytes && state.bytes.length < 25 * 1024 * 1024 ? state.bytes : null;
    download(nm + '-review.json', G.projectFile({ savedAt: new Date().toISOString(), settings: state.settings, deck: state.deck, marks: state.marks, newTitles: state.newTitles, rehearsals: state.rehearsals, original: keep }), 'application/json');
    toast('Saved ' + nm + '-review.json', 'Open it here later with "Open a review" to carry on: your marks, notes and new titles come back' + (keep ? ', and the deck itself is inside it.' : '.'));
  }

  function printPack(kind) {
    var a = state.analysis, out = [];
    var title = a.deckTitle || a.deckName;
    if (kind === 'cards') {
      out.push('<h1>' + h(title) + ': cue cards</h1>');
      a.timing.rows.forEach(function (r) {
        var x = slideByN(r.n);
        out.push('<div class="card"><h3>' + r.n + '. ' + h(state.newTitles[r.n] || r.title || '(no title)') + '</h3><p class="meta">Starts at ' + G.fmtTime(r.start) + ', about ' + G.fmtDuration(r.secs) + (r.speaker ? ', ' + h(r.speaker) : '') + '</p><div class="cue">' + h(x && x.notes ? x.notes : 'No notes yet.') + '</div></div>');
      });
    } else {
      var sm = a.summary;
      out.push('<h1>' + h(title) + ': review</h1>');
      var openBy = { high: 0, medium: 0, low: 0 };
      a.issues.forEach(function (it) { if (markOf(it.id) === 'open') openBy[it.severity]++; });
      var slot = G.fmtDuration(a.timing.limit);
      out.push('<p>' + h(a.deckName) + '. ' + G.pointsWithNewTitles(a, state.newTitles) + ' of ' + sm.checkedTitles + ' content titles make a point. Still open: ' + openBy.high + ' to fix first, ' + openBy.medium + ' to fix, ' + openBy.low + ' to consider (' + countDone() + ' of ' + a.issues.length + ' dealt with). About ' + G.fmtDuration(a.timing.total) + ' for ' + G.aOrAn(slot) + ' ' + slot + ' slot.</p>');
      out.push('<h2>The storyline, title by title</h2><ol>');
      a.storyline.flow.forEach(function (n) {
        var x = slideByN(n);
        out.push('<li value="' + n + '">' + h(state.newTitles[n] || x.title || '(no title)') + (x.verdict === 'label' && !state.newTitles[n] ? ' <em>(label)</em>' : '') + '</li>');
      });
      out.push('</ol>');
      if (a.brief.asks.length) {
        out.push('<h2>Against the brief</h2><ol>');
        a.brief.asks.forEach(function (q) { out.push('<li>' + h(q.text) + ' <em>(' + h(BRIEF_STATUS[q.status].text(q)) + ')</em></li>'); });
        out.push('</ol>');
      }
      out.push('<h2>Fix list</h2><table><thead><tr><th></th><th>Slide</th><th>Issue</th><th>Fix</th></tr></thead><tbody>');
      a.issues.forEach(function (it) {
        var st = markOf(it.id);
        out.push('<tr><td><span class="box"></span>' + (st === 'open' ? '' : h(st === 'fixed' ? 'Fixed' : 'Fine')) + '</td><td>' + h(it.slide || (it.slides.length ? G.listSlides(it.slides) : 'Deck')) + '</td><td><strong>' + h(SEV_NAME[it.severity]) + ':</strong> ' + h(it.message) + '</td><td>' + h(it.fix) + '</td></tr>');
      });
      out.push('</tbody></table>');
    }
    $('#printPack').innerHTML = out.join('');
    setTimeout(function () {
      window.print();
      toast(kind === 'cards' ? 'Cue cards sent to print' : 'Review pack sent to print', 'Choose "Save as PDF" in the print dialogue to keep a copy or send it round.');
    }, 30);
  }

  // ---------------------------------------------------------------- top level render
  function renderAll() {
    renderHero();
    renderNav();
    renderDeck();
    renderStory();
    renderSlides();
    renderNumbers();
    renderRehearse();
    renderFixes();
    $('#deckChip').textContent = (state.deck.name || '') + (state.isSample ? ' (sample)' : '');
    observeReveals();
  }

  function renderHero() {
    var el = $('#heroDetail');
    if (el) el.innerHTML = G.headline(asItStands(), state.isSample);
    var fp = $('#heroFine');
    if (fp) fp.textContent = state.isSample ? 'The sample deck and its company are invented. Your own deck never leaves this device.' : 'Reviewing ' + state.deck.name + '. It stays on this device: nothing is uploaded.';
    renderMounts();
  }

  // the analysis with rewritten titles and dealt-with issues taken off, so the sentence agrees with the slides under it
  function asItStands() {
    var a = state.analysis, now = Object.assign({}, a, { summary: Object.assign({}, a.summary) });
    now.summary.labelTitles = labelsLeft();
    now.issues = a.issues.filter(isOpenIssue);
    return now;
  }
  function labelsLeft() {
    return state.analysis.summary.labelTitles - Object.keys(state.newTitles).filter(function (n) { var x = slideByN(Number(n)); return x && x.verdict === 'label' && G.looksLikePoint(state.newTitles[n]); }).length;
  }

  // the first screen's lightbox follows the fix list: marking an issue rubs its pencil mark out
  var lastMounts = null;
  function isOpenIssue(it) { return markOf(it.id) === 'open'; }
  function renderMounts() {
    var el = $('#heroMounts');
    if (!el || !Board) return;
    var html = Board.mounts(G, state.analysis, state.newTitles, isOpenIssue);
    if (lastMounts === null) lastMounts = el.innerHTML;
    if (html !== lastMounts) { el.innerHTML = html; lastMounts = html; }
    parkLoupe();
    // on a phone the slides are a tray to swipe: start it at the first one marked
    var first = $('.ringed', el) || $('.crossed', el);
    if (first && el.scrollWidth > el.clientWidth + 4 && state.trayFor !== state.deck) {
      state.trayFor = state.deck;
      el.scrollLeft = Math.max(0, first.getBoundingClientRect().left - el.getBoundingClientRect().left + el.scrollLeft - 60);
    }
  }

  // the loupe rests on the headline count and moves to whichever slide is pointed at or focused
  function parkLoupe() {
    var lp = $('#loupe'), gl = $('#glass');
    if (!lp || !gl) return;
    var k = Board.parked(G, state.analysis, state.newTitles, isOpenIssue);
    lp.style.transform = '';
    gl.className = 'glass';
    gl.innerHTML = '<span class="g-big' + (k.big.length > 3 ? ' long' : '') + '">' + h(k.big) + '</span><span class="g-small">' + h(k.small) + '</span>';
  }
  function moveLoupe(mount) {
    var lp = $('#loupe'), gl = $('#glass'), rest = $('#loupeRest');
    if (!lp || !gl || !rest || !rest.offsetWidth) return;
    var film = $('.film-t', mount), gel = (mount.className.match(/gel-\d/) || [''])[0], kind = (mount.className.match(/is-\w+/) || [''])[0];
    var a = rest.getBoundingClientRect(), b = mount.getBoundingClientRect(), box = $('#lightbox').getBoundingClientRect();
    var x = Math.max(box.left + 70, b.left + b.width / 2) - (a.left + a.width / 2), y = b.top + b.height / 2 - (a.top + a.height / 2);
    lp.style.transform = 'translate(' + Math.round(x) + 'px,' + Math.round(y) + 'px)';
    var t = film.textContent, why = mount.getAttribute('data-why') || '', fine = why === 'Nothing to fix';
    gl.className = 'glass ' + gel + ' ' + kind;
    gl.innerHTML = '<span class="g-t' + (t.length > 70 ? ' tiny' : '') + '">' + h(t) + '</span>' + (why && !fine ? '<span class="g-why">' + h(why) + '</span>' : '');
  }

  function renderNav() {
    var a = state.analysis, sm = a.summary;
    var open = a.issues.filter(function (it) { return markOf(it.id) === 'open'; });
    var slidesWith = uniqSlides(a.issues.filter(function (it) { return it.area === 'slide' && markOf(it.id) === 'open'; }));
    var nums = a.issues.filter(function (it) { return it.area === 'numbers' && markOf(it.id) === 'open'; }).length;
    var labels = labelsLeft();
    var st = {
      deck: plural(sm.slides, 'slide') + ' read',
      story: labels > 0 ? labels + ' to rewrite' : 'Every title makes a point',
      slides: slidesWith.length ? plural(slidesWith.length, 'slide') + ' to fix' : 'Each slide backs its title',
      numbers: nums ? nums + ' to check' : 'Figures agree',
      rehearse: state.clock ? 'Clock running' : state.settings.mode === 'live' ? (a.timing.over > 0 ? G.fmtDuration(a.timing.over) + ' over' : G.fmtDuration(-a.timing.over) + ' to spare') : 'Sent to read',
      fixes: (a.issues.length - open.length) + ' of ' + a.issues.length + ' done'
    };
    var flags = { story: labels > 0, slides: slidesWith.length > 0, numbers: nums > 0, rehearse: state.settings.mode === 'live' && a.timing.over > a.timing.limit * 0.05, fixes: open.some(function (it) { return it.severity === 'high'; }) };
    $all('.thumb').forEach(function (b) {
      var v = b.getAttribute('data-view');
      $('.thumb-state', b).textContent = st[v];
      var f = $('.flag', b);
      if (v !== 'deck') {
        if (!f) { f = doc.createElement('span'); f.className = 'flag'; f.setAttribute('aria-hidden', 'true'); b.appendChild(f); }
        f.className = 'flag' + (flags[v] ? '' : ' ok');
      }
      b.setAttribute('aria-selected', state.view === v ? 'true' : 'false');
      b.tabIndex = state.view === v ? 0 : -1;
    });
    renderMounts();
  }
  function uniqSlides(issues) {
    var seen = {}, out = [];
    issues.forEach(function (it) { if (it.slide && !seen[it.slide]) { seen[it.slide] = 1; out.push(it.slide); } });
    return out;
  }

  function switchView(v, opts) {
    opts = opts || {};
    if (!$('#view-' + v)) return;
    var changed = state.view !== v;
    state.view = v;
    if (changed) { state.recent = {}; if (v === 'fixes') renderFixes(); }
    $all('.view').forEach(function (s) { s.hidden = s.id !== 'view-' + v; });
    renderNav();
    var view = $('#view-' + v);
    if (changed && !reduceMotion) {
      view.classList.remove('entering'); void view.offsetWidth; view.classList.add('entering');
      setTimeout(function () { view.classList.remove('entering'); }, 700);
    }
    revealNow(view);
    if (opts.scroll !== false) {
      // to the top of the step, just under the sticky bar and step tabs (measured from the
      // steps themselves, since the tabs stick and so never move once scrolled past)
      var bars = ($('.topbar') ? $('.topbar').offsetHeight : 0) + $('#sorter').offsetHeight;
      var top = Math.max(0, Math.round($('#views').getBoundingClientRect().top + window.pageYOffset - bars));
      if (Math.abs(window.pageYOffset - top) > 4) window.scrollTo({ top: top, behavior: reduceMotion ? 'auto' : 'smooth' });
    }
    // on a phone the tabs scroll sideways: keep the current one in sight
    var track = $('.sorter-track'), tab = $('#tab-' + v);
    if (track && tab && track.scrollWidth > track.clientWidth) {
      var tr = track.getBoundingClientRect(), tb = tab.getBoundingClientRect();
      if (tb.left < tr.left || tb.right > tr.right) track.scrollTo({ left: Math.max(0, track.scrollLeft + tb.left - tr.left - 16), behavior: reduceMotion ? 'auto' : 'smooth' });
    }
    if (opts.focus) { var hd = $('.verdict', view); if (hd) { hd.tabIndex = -1; hd.focus({ preventScroll: true }); } }
  }

  // secondary detail folds away: open on a wide screen, closed on a phone, and it stays as you leave it
  function isPhone() { return window.innerWidth <= 640; }
  function fold(id, title, small, html, closed) {
    var open = state.folds[id] === undefined ? !(closed || isPhone()) : state.folds[id];
    return '<details class="fold" data-fold="' + id + '"' + (open ? ' open' : '') + '><summary><span>' + h(title) + (small ? ' <small>' + h(small) + '</small>' : '') + '</span></summary>' + html + '</details>';
  }

  function head(step, eyebrow, verdictHtml, subHtml, actionsHtml) {
    return '<div class="view-head reveal"><div><p class="eyebrow">Step ' + step + ' of 6: ' + h(eyebrow) + '</p><h2 class="verdict">' + verdictHtml + '</h2>' +
      (subHtml ? '<p class="view-sub">' + subHtml + '</p>' : '') + '</div>' + (actionsHtml ? '<div class="head-actions">' + actionsHtml + '</div>' : '') + '</div>';
  }

  // ---------------------------------------------------------------- 1. deck
  function renderDeck() {
    var a = state.analysis, sm = a.summary, s = state.settings, deck = state.deck;
    var guessed = a.slides.filter(function (x) { return x.titleSource === 'guessed'; }).length;
    var noTitle = a.slides.filter(function (x) { return !x.title; }).length;
    var kindText = deck.kind === 'pptx' || deck.kind === 'odp' ? 'from title boxes' : deck.kind === 'csv' ? 'from the Title column' : 'from your outline';
    var sub = 'Titles were read ' + kindText + (guessed ? '; on ' + plural(guessed, 'slide') + ' the title was taken from the biggest text at the top' : '') + (noTitle ? '; ' + plural(noTitle, 'slide') + (noTitle === 1 ? ' has' : ' have') + ' no title' : '') + '. ' +
      (sm.appendix ? plural(sm.appendix, 'slide') + (sm.appendix === 1 ? ' sits' : ' sit') + ' in the appendix' + (sm.hidden ? ' and ' + sm.hidden + ' ' + (sm.hidden === 1 ? 'is' : 'are') + ' hidden' : '') + ', so ' + (sm.appendix + sm.hidden === 1 ? 'it is' : 'they are') + ' read but not timed.' : sm.hidden ? plural(sm.hidden, 'slide') + (sm.hidden === 1 ? ' is' : ' are') + ' hidden, so not timed.' : 'Change anything that looks wrong below.');
    var out = [];
    out.push(head(1, 'bring in the deck', h(plural(sm.slides, 'slide')) + ' read from <span class="hi fname">' + h(deck.name) + '</span>', h(sub),
      state.isSample ? '' : '<button type="button" class="btn btn-primary" data-tile="story">Next: read the titles</button>'));
    var stored = !state.isSample ? null : storedReview();
    out.push('<div class="grid-2"><div class="reveal">');
    out.push('<div class="drop' + (state.loadError ? ' error' : '') + '" id="drop" tabindex="0" role="button" aria-describedby="dropHelp" aria-label="Choose or drop a deck file">' +
      '<div><p class="drop-title">' + (touch ? 'Choose your deck' : 'Drop your deck here') + '</p>' +
      '<p class="help" id="dropHelp">.pptx, .odp, a ghost-deck CSV or a Markdown outline. It is read on this device and goes nowhere else.</p>' +
      (state.loadError ? '<p class="drop-error" role="alert">' + h(state.loadError) + '</p>' : '') +
      '<div class="drop-actions"><button type="button" class="btn btn-primary" data-action="choose-file">Choose a file</button></div></div></div>');
    out.push('<div class="alt-inputs"><button type="button" class="btn-link" data-action="template">Download the CSV template</button>' +
      '<button type="button" class="btn-link" data-action="compare">Compare with an earlier version</button>' +
      (stored ? '<button type="button" class="btn-link" data-action="resume">Resume your last review (' + h(stored.name) + ')</button>' : '') +
      (state.prior && !state.isSample ? '<button type="button" class="btn-link" data-action="prior">Go back to your review of ' + h(state.prior.name) + '</button>' : '') + '</div>');
    out.push(fold('exports', 'How to get a .pptx', 'from Google Slides, Keynote or Canva', '<p class="help">Google Slides: File, Download, Microsoft PowerPoint. Keynote: File, Export To, PowerPoint. Canva: Share, Download, PPTX. LibreOffice Impress .odp files are read as they are.</p>', true));
    out.push('<details class="fold" id="pasteFold"' + (state.drafts.paste ? ' open' : '') + '><summary>Paste an outline or a list of titles instead</summary>' +
      '<label class="sr" for="pasteBox">Outline</label><textarea class="paste" id="pasteBox" placeholder="# Section&#10;## The title of slide one, as a full sentence&#10;- a supporting point&#10;Notes: what you will say&#10;&#10;Or simply one title per line.">' + h(state.drafts.paste || '') + '</textarea>' +
      '<p class="help">Markdown headings (# section, ## slide), numbered lines ("3. Title" or "Slide 3: Title"), --- between slides, or one title per line. Indented lines become bullets; "Notes:" lines become speaker notes.</p>' +
      '<button type="button" class="btn" data-action="read-paste">Read this outline</button></details>');
    out.push('<div><p class="samples-label">Or look at another sample</p><div class="samples" role="group" aria-label="Samples">' +
      SAMPLE_LIST.map(function (x) { return '<button type="button" class="chip-btn" data-sample="' + x.key + '" aria-pressed="' + (state.isSample && state.sample === x.key) + '">' + h(x.label) + '</button>'; }).join('') + '</div></div>');
    out.push('</div><div class="reveal" style="--i:1">');
    out.push('<dl class="facts"><div><dt>Presented</dt><dd>' + sm.presented + '<small>slides</small></dd></div><div><dt>Appendix and hidden</dt><dd>' + (sm.appendix + (sm.hidden && !a.slides.some(function (x) { return x.hidden && x.inAppendix; }) ? sm.hidden : 0)) + '<small>slides</small></dd></div><div><dt>Content titles</dt><dd>' + sm.checkedTitles + '<small>checked</small></dd></div></dl>');
    var appendixAt = a.slides.filter(function (x) { return x.inAppendix; })[0];
    out.push('<div class="settings"><div class="field"><span class="label" id="modeLbl">How will the deck be used?</span><div class="seg" role="group" aria-labelledby="modeLbl">' +
      '<button type="button" data-set="mode" data-val="live" aria-pressed="' + (s.mode === 'live') + '">Presented live</button>' +
      '<button type="button" data-set="mode" data-val="read" aria-pressed="' + (s.mode === 'read') + '">Sent round to read</button></div>' +
      '<p class="help">' + (s.mode === 'live' ? 'Slides are checked for how much an audience can read while someone talks, and the talk is timed.' : 'Slides may carry more words, since people read them on their own; timing is left out.') + '</p></div>');
    if (s.mode === 'live') {
      out.push('<div class="field"><label for="minutes">Time slot</label><div class="stepper"><button type="button" data-step="minutes" data-by="-1" aria-label="One minute less">-</button><input id="minutes" inputmode="numeric" value="' + s.minutes + '" aria-describedby="minHelp"><button type="button" data-step="minutes" data-by="1" aria-label="One minute more">+</button><span class="muted">minutes</span></div><p class="help" id="minHelp">The presenting time you have, not counting questions.</p></div>');
    }
    out.push('<details class="fold"><summary>More settings</summary><div class="settings">' +
      '<div class="field"><label for="wpm">Speaking pace</label><div class="stepper"><button type="button" data-step="wpm" data-by="-10" aria-label="Slower">-</button><input id="wpm" inputmode="numeric" value="' + s.wpm + '"><button type="button" data-step="wpm" data-by="10" aria-label="Faster">+</button><span class="muted">words a minute</span></div><p class="help">140 is a calm presenting pace; nervous speakers run at 160 or more.</p></div>' +
      '<div class="field"><label for="speakers">Who presents, in order</label><input class="txt" id="speakers" value="' + h(s.speakers.join(', ')) + '" placeholder="For example: Ava, Ben, Cara"><p class="help">Separate names with commas. The Rehearse step splits the slides between them.</p></div>' +
      '<div class="field"><label for="appendix">Appendix starts at</label><select class="txt" id="appendix">' +
      '<option value="auto"' + (s.appendixFrom === 'auto' ? ' selected' : '') + '>Found automatically' + (s.appendixFrom === 'auto' && appendixAt ? ' (slide ' + appendixAt.n + ')' : s.appendixFrom === 'auto' ? ' (none found)' : '') + '</option>' +
      '<option value="none"' + (s.appendixFrom === 'none' ? ' selected' : '') + '>No appendix</option>' +
      a.slides.map(function (x) { return '<option value="' + x.n + '"' + (s.appendixFrom === x.n ? ' selected' : '') + '>Slide ' + x.n + ': ' + h(clip(x.title || '(no title)', 50)) + '</option>'; }).join('') +
      '</select></div>' +
      '<div class="field"><label><input type="checkbox" id="hiddenToo"' + (s.includeHidden ? ' checked' : '') + '> Check and time hidden slides too</label></div>' +
      '</div></details></div></div></div>');

    if (a.warnings.length) {
      out.push('<div class="block-gap reveal"><h2 class="block">What could not be read</h2><ul class="note-list">' + a.warnings.map(function (w) { return '<li>' + h(w.message) + '</li>'; }).join('') + '</ul></div>');
    }
    out.push('<div class="block-gap reveal">');
    var read = [];
    read.push('<p class="help">Roles are worked out from each title and layout; they decide which checks apply. If one is wrong, set where the appendix starts above.</p><div class="table-scroll" style="margin-top:14px"><table class="readlist"><thead><tr><th class="num">#</th><th>Title</th><th class="opt">Title from</th><th>Role</th><th class="num">Words</th><th class="num opt">Charts, tables</th><th class="num opt">Notes</th></tr></thead><tbody>');
    a.slides.forEach(function (x) {
      var dim = x.hidden || x.inAppendix;
      read.push('<tr class="' + (dim ? 'dim' : '') + '"><td class="num">' + x.n + '</td><td class="t">' + (x.title ? h(x.title) : '<em class="muted">No title</em>') + (x.hidden ? ' <span class="badge steel">hidden</span>' : '') + '</td>' +
        '<td class="opt where">' + h(SOURCE_NAME[x.titleSource] || x.titleSource) + '</td><td><span class="role ' + (x.role === 'content' ? 'content' : '') + '">' + h(x.inAppendix && x.role !== 'appendix' ? 'Appendix' : ROLE_NAME[x.role]) + '</span></td>' +
        '<td class="num">' + x.words + '</td><td class="num opt">' + (x.charts + x.tables + x.plannedCharts || '') + '</td><td class="num opt">' + (x.notesWords ? x.notesWords + ' words' : '') + '</td></tr>');
    });
    read.push('</tbody></table></div>');
    out.push(fold('read', 'What was read, slide by slide', 'title, role, words, charts and notes', read.join(''), true) + '</div>');
    if (state.compare) out.push(renderCompare());
    $('#view-deck').innerHTML = out.join('');
  }

  function clip(s, n) { s = String(s); return s.length <= n ? s : s.slice(0, n - 1).replace(/\s+\S*$/, '') + '...'; }

  // ---------------------------------------------------------------- 2. storyline
  function renderStory() {
    var a = state.analysis, sm = a.summary;
    var fixedLabels = 0;
    a.slides.forEach(function (x) { if ((x.verdict === 'label' || x.verdict === 'question' || x.verdict === 'missing') && state.newTitles[x.n] && G.looksLikePoint(state.newTitles[x.n])) fixedLabels++; });
    var weak = a.slides.filter(function (x) { return x.verdict === 'label' || x.verdict === 'question' || x.verdict === 'missing'; }).length - fixedLabels;
    var verdict;
    if (!sm.checkedTitles) verdict = 'No content slides to read yet.';
    else if (weak > 0) verdict = '<span class="pen">' + weak + ' of ' + sm.checkedTitles + '</span> content titles name a topic instead of making a point.';
    else verdict = '<span class="ok">All ' + sm.checkedTitles + '</span> content titles make a point.';
    var out = [];
    out.push(head(2, 'read only the titles', verdict,
      'Rewrite the underlined ones here. New titles go into the draft summary and the deck you download.',
      '<button type="button" class="btn" data-export="storyline">Copy the storyline</button>'));
    var spans = a.storyline.flow.map(function (n) {
      var x = slideByN(n), nt = state.newTitles[n];
      var t = nt || x.title;
      if (!t) return '<span class="gap">[slide ' + n + ' has no title]</span>';
      var txt = h(/[.!?]$/.test(t) ? t : t + '.');
      if (nt) return '<span class="new">' + txt + '</span>';
      if (x.verdict === 'label' || x.verdict === 'question') return '<span class="gap">' + txt + '</span>';
      return txt;
    });
    out.push('<div class="readacross reveal"><span class="readacross-label">All a busy reader takes away' + (Object.keys(state.newTitles).length ? ' (new titles highlighted)' : '') + '</span>' + (spans.join(' ') || 'No titles to read.') + '</div>');
    out.push('<div class="grid-2"><div class="reveal"><h2 class="block">Every title, in order</h2><p class="help" style="margin:-6px 0 14px">Title slides, dividers and the appendix are not expected to make a point.</p><ol class="spine stagger">');
    var i = 0;
    a.sections.forEach(function (sc) {
      var shown = sc.slides.filter(function (n) { var x = slideByN(n); return x && (!x.hidden || state.settings.includeHidden); });
      if (!shown.length) return;
      out.push('<li class="sec-name" style="--i:' + (i++) + '">' + h(sc.name || 'Opening') + '</li>');
      shown.forEach(function (n) {
        var x = slideByN(n), nt = state.newTitles[n];
        var cls = nt ? (G.looksLikePoint(nt) ? 'action' : 'label') : x.verdict;
        var checkable = x.presented && (x.role === 'content' || x.role === 'recommendation');
        var why = '';
        if (nt) why = G.looksLikePoint(nt) ? '<span class="badge ok">Rewritten: makes a point</span>' : '<span class="badge hi">Rewritten, but still reads as a label</span>';
        else if (x.verdict === 'label') why = '<span class="badge pen">Label</span> ' + h(x.verdictWhy);
        else if (x.verdict === 'question') why = '<span class="badge pen">Question</span> Give the answer instead.';
        else if (x.verdict === 'missing') why = '<span class="badge pen">No title</span>';
        else if (x.inAppendix) why = 'Appendix';
        else if (x.verdict === 'structural') why = h(ROLE_NAME[x.role]);
        out.push('<li class="trow ' + (x.inAppendix || x.verdict === 'structural' ? 'structural' : cls) + '" style="--i:' + (i++) + '" id="trow-' + n + '"><span class="n">' + n + '</span>' +
          '<span class="tt">' + h(nt || x.title || '(no title)') + '</span>' +
          (nt ? '<span class="was">' + h(x.title || '(no title)') + '</span>' : '') +
          (why ? '<span class="why">' + why + '</span>' : '') +
          (checkable || nt ? '<span class="acts"><button type="button" class="btn ' + (x.verdict === 'label' && !nt ? '' : 'btn-quiet') + '" data-rewrite="' + n + '" aria-expanded="' + (state.editing === n) + '">' + (nt ? 'Edit' : 'Rewrite') + '<span class="sr"> the title of slide ' + n + '</span></button></span>' : '') +
          (state.editing === n ? editorHtml(n) : '') + '</li>');
      });
    });
    out.push('</ol></div><aside class="side-panel reveal" style="--i:1">' + structureHtml() + '</aside></div>');
    $('#view-story').innerHTML = out.join('');
  }

  function editorHtml(n) {
    var x = slideByN(n), help = G.titleHelp(state.deck, n);
    var cur = state.drafts.titles[n] !== undefined ? state.drafts.titles[n] : state.newTitles[n] || x.title || '';
    var picks = '';
    if (help.lines.length) picks += '<p class="help">Lines from this slide that already make a point:</p><div class="picks">' + help.lines.map(function (l) { return '<button type="button" class="pick" data-pick="' + h(l) + '">' + h(l) + '</button>'; }).join('') + '</div>';
    if (help.figures.length) picks += '<p class="help">Figures on this slide:</p><div class="picks">' + help.figures.map(function (f) { return '<button type="button" class="pick" data-insert="' + h(f) + '">' + h(f) + '</button>'; }).join('') + '</div>';
    return '<div class="editor opening" id="editor"><label for="titleEdit" class="sr">New title for slide ' + n + '</label>' +
      '<textarea id="titleEdit" rows="2">' + h(cur) + '</textarea><p class="live" id="liveVerdict" aria-live="polite">' + liveVerdict(cur, n) + '</p>' + picks +
      '<div class="editor-actions"><button type="button" class="btn btn-primary" data-save-title="' + n + '">Use this title</button><button type="button" class="btn btn-quiet" data-cancel-title>Cancel</button>' +
      (state.newTitles[n] ? '<button type="button" class="btn-link" data-reset-title="' + n + '">Go back to the original</button>' : '') + '</div></div>';
  }

  function liveVerdict(t, n) {
    var x = n ? slideByN(n) : null;
    var keepRec = x && x.role === 'recommendation' && !/\b(recommend|recommends|recommended|recommendation|propose|proposal|should|must)\b/i.test(t) && G.countWords(t) > 0;
    var v = liveVerdictCore(t);
    return keepRec ? v + ' <span class="badge hi">Recommendation</span> Keep "we recommend" or "should" in it, so it still reads as the deck\'s recommendation.' : v;
  }
  function liveVerdictCore(t) {
    var w = G.countWords(t);
    if (!w) return '<span class="badge pen">Empty</span> Write the one sentence this slide proves.';
    var figs = G.findNumbers(t).filter(function (f) { return f.unit !== 'year'; }).length;
    if (G.looksLikePoint(t)) {
      return '<span class="badge ok">Makes a point</span> ' + w + ' words' + (w > 15 ? ', a little long: aim for 15 or fewer.' : figs ? ', with a figure to back it.' : '. A figure would make it stronger.');
    }
    return '<span class="badge hi">Still reads as a label</span> Say what about it: who does what, or what changed and by how much.';
  }

  var BRIEF_STATUS = {
    answered: { tick: 'ok', mark: '&#10003;', text: function (q) { return 'Answered by the title of slide ' + q.slide + '.'; } },
    buried: { tick: 'warn', mark: '!', text: function (q) { return q.appendix ? 'Only in the appendix, on slide ' + q.slide + '.' : 'Only in the body of slide ' + q.slide + ', not in a title.'; } },
    missing: { tick: 'bad', mark: '!', text: function (q) { return q.near && q.nearWords && q.nearWords.length ? 'No slide answers it. Slide ' + q.near + ' mentions ' + q.nearWords.map(function (w) { return '"' + w + '"'; }).join(', ').replace(/, ([^,]*)$/, ' and $1') + '.' : 'No slide uses its words. Check by eye in case one answers it in other words.'; } }
  };
  function briefHtml() {
    var a = state.analysis, asks = a.brief.asks, has = !!state.settings.brief;
    var out = ['<h2 class="block">Against the brief</h2>'];
    if (asks.length) {
      var gaps = asks.filter(function (q) { return q.status !== 'answered' || (q.needsNumber && !q.hasNumber); }).length;
      out.push('<p class="help" style="margin-top:0">' + (gaps ? plural(asks.length - gaps, 'question') + ' of ' + asks.length + ' answered in a title.' : 'All ' + asks.length + ' questions are answered in a title.') + '</p><ul class="checks">');
      asks.forEach(function (q) {
        var st = BRIEF_STATUS[q.status];
        var noNum = q.status !== 'missing' && q.needsNumber && !q.hasNumber;
        out.push('<li><span class="tick ' + (noNum && st.tick === 'ok' ? 'warn' : st.tick) + '" aria-hidden="true">' + (noNum && st.tick === 'ok' ? '!' : st.mark) + '</span><div><strong>' + h(q.text) + '</strong><span class="d">' +
          h(st.text(q)) + (noNum ? ' It asks for a figure, but the slide gives none.' : '') + ((q.slide || q.near) ? ' <button type="button" class="btn-link" data-slide-goto="' + (q.slide || q.near) + '">See slide ' + (q.slide || q.near) + '</button>' : '') + '</span></div></li>');
      });
      out.push('</ul>');
    } else if (has) {
      out.push('<p class="help" style="margin-top:0">No questions found in the brief. Put each question on its own line, ending with a question mark, or as a bullet.</p>');
    } else {
      out.push('<p class="help" style="margin-top:0">Paste the case brief, the client\'s questions or the judging criteria, and each question is checked for a slide whose title answers it.</p>');
    }
    out.push('<details class="fold"' + (has && state.drafts.brief === null ? '' : ' open') + '><summary>' + (has ? 'Edit the brief' : 'Paste the brief') + '</summary><label class="sr" for="briefBox">Brief</label><textarea class="paste" id="briefBox" placeholder="1. How large is the market?&#10;2. Which city should we launch in first?&#10;3. What should the board decide?">' + h(state.drafts.brief === null ? state.settings.brief : state.drafts.brief) + '</textarea>' +
      '<p class="editor-actions" style="margin-top:8px"><button type="button" class="btn" data-action="read-brief">Check against this brief</button>' + (has ? '<button type="button" class="btn-link" data-action="clear-brief">Remove the brief</button>' : '') + '</p></details>');
    return '<div class="brief-block">' + out.join('') + '</div>';
  }

  function structureHtml() {
    var a = state.analysis;
    function find(check) { return a.issues.filter(function (it) { return it.check === check; }); }
    var rows = [
      { name: 'Answer first', bad: find('no-answer-first'), ok: 'The answer comes in the first few slides.' },
      { name: 'Ends with an ask', bad: find('no-close'), ok: 'The last content slides say what should happen next.' },
      { name: 'Agenda matches the sections', bad: find('agenda-mismatch'), ok: 'Agenda items and sections line up, or there is no agenda to check.' },
      { name: 'Summary points are proved', bad: find('summary-unbacked'), ok: 'Every executive summary point is a later slide\'s title, or there is no summary.' },
      { name: 'Each point once', bad: find('duplicate-title'), ok: 'No two slides make the same point.' },
      { name: 'One title style', bad: find('title-style'), ok: 'Titles use one case and one rule for full stops.' }
    ];
    var brief = briefHtml(), out = ['<ul class="checks">'], need = 0;
    rows.forEach(function (r) {
      var open = r.bad.filter(function (it) { return markOf(it.id) === 'open'; });
      var sev = open.some(function (it) { return it.severity !== 'low'; }) ? 'bad' : open.length ? 'warn' : 'ok';
      if (sev !== 'ok') need++;
      out.push('<li><span class="tick ' + sev + '" aria-hidden="true">' + (sev === 'ok' ? '&#10003;' : '!') + '</span><div><strong>' + h(r.name) + (sev === 'ok' ? '' : '<span class="sr"> needs work</span>') + '</strong><span class="d">' +
        (open.length ? open.map(function (it) { return h(it.message); }).join(' ') : h(r.bad.length ? 'Marked as dealt with.' : r.ok)) + '</span></div></li>');
    });
    out.push('</ul>');
    var ex = G.execSummary(a, state.newTitles);
    var sum = '<p class="help" style="margin-top:0">Built from the titles that make a point, in order. ' + (ex ? 'Copy it, then tighten it by hand.' : 'Rewrite the label titles first.') + '</p>' +
      (ex ? '<div class="notes-box">' + h(ex) + '</div><p><button type="button" class="btn" data-export="summary">Copy the summary</button></p>' : '');
    return brief + '<div class="block-gap">' + fold('structure', 'Structure', need ? need + ' of ' + rows.length + ' need work' : 'all ' + rows.length + ' hold', out.join('')) + fold('summary', 'Draft executive summary', '', sum) + '</div>';
  }

  // ---------------------------------------------------------------- 3. slides
  function renderSlides() {
    var a = state.analysis;
    var withIssues = uniqSlides(a.issues.filter(function (it) { return it.area === 'slide' && markOf(it.id) === 'open'; }));
    var firstHigh = a.issues.filter(function (it) { return it.slide && it.severity === 'high' && it.area === 'slide' && markOf(it.id) === 'open'; })[0];
    var verdict = withIssues.length ? '<span class="pen">' + plural(withIssues.length, 'slide') + '</span> need' + (withIssues.length === 1 ? 's' : '') + ' fixing.' + (firstHigh ? ' Start with slide ' + firstHigh.slide + '.' : '') : '<span class="ok">Every slide</span> backs its title.';
    var n = state.slide;
    var x = slideByN(n);
    var out = [];
    out.push(head(3, 'check each slide backs its title', verdict, firstHigh ? h(firstHigh.message) : 'Pick a slide to see it with its problems listed underneath.'));
    out.push('<div class="grid-2 wide-right"><div class="reveal"><label class="sr" for="slideSelect">Slide</label><select class="txt slide-select" id="slideSelect">' +
      a.slides.map(function (y) { return '<option value="' + y.n + '"' + (y.n === n ? ' selected' : '') + '>' + y.n + '. ' + h(clip(y.title || '(no title)', 60)) + countLabel(y.n) + '</option>'; }).join('') + '</select>' +
      '<ul class="slide-pick">' + a.slides.map(function (y) {
        var its = issuesFor(y.n).filter(function (it) { return markOf(it.id) === 'open'; });
        var top = its.some(function (it) { return it.severity === 'high'; }) ? 'high' : its.some(function (it) { return it.severity === 'medium'; }) ? 'medium' : 'low';
        return '<li><button type="button" data-slide="' + y.n + '" aria-current="' + (y.n === n) + '"><span class="sn">' + y.n + '</span><span class="st">' + h(state.newTitles[y.n] || y.title || '(no title)') + '</span>' + (its.length ? '<span class="count ' + top + '">' + its.length + '<span class="sr"> ' + (its.length === 1 ? 'issue' : 'issues') + '</span></span>' : '') + '</button></li>';
      }).join('') + '</ul></div>');
    out.push('<div class="reveal" style="--i:1">' + (x ? printoutHtml(x) : '<p class="empty">No slides.</p>') + '</div></div>');
    $('#view-slides').innerHTML = out.join('');
  }
  function countLabel(n) {
    var k = issuesFor(n).filter(function (it) { return markOf(it.id) === 'open'; }).length;
    return k ? ' (' + plural(k, 'issue') + ')' : '';
  }

  function printoutHtml(x) {
    var raw = rawSlide(x.n);
    var its = issuesFor(x.n);
    var titleFlag = its.some(function (it) { return /title/.test(it.check) && markOf(it.id) === 'open'; });
    var body = raw.paras.filter(function (p) { return p.kind !== 'source' && p.kind !== 'note'; });
    var srcs = raw.paras.filter(function (p) { return p.kind === 'source' || p.kind === 'note'; });
    var visual = '';
    var chart = raw.charts.filter(function (c) { return c.series && c.series.length; })[0];
    if (chart) visual = chartSvg(chart);
    else if (raw.tables.length) visual = tableHtml(raw.tables[0]);
    else if (raw.charts.length) visual = '<p class="p-empty">Planned exhibit: ' + h(raw.charts[0].title) + '</p>';
    var bullets = body.length ? '<ul>' + body.slice(0, 12).map(function (p) { return '<li class="l' + Math.min(2, p.level) + '">' + h(p.text) + '</li>'; }).join('') + (body.length > 12 ? '<li>... and ' + (body.length - 12) + ' more</li>' : '') + '</ul>' : '';
    var inner = bullets && visual ? '<div class="p-body two"><div>' + bullets + '</div><div>' + visual + '</div></div>' : '<div class="p-body">' + (bullets || visual || '<p class="p-empty">' + (x.role === 'divider' ? 'Section divider' : 'No body text') + (x.images ? ', ' + plural(x.images, 'picture') : '') + '.</p>') + '</div>';
    var out = ['<div class="viewer"><article class="printout" aria-label="Slide ' + x.n + ', redrawn from the file">'];
    out.push('<h3 class="p-title' + (titleFlag ? ' flagged' : '') + '">' + h(state.newTitles[x.n] || x.title || '(no title)') + '</h3>');
    out.push(inner);
    if (srcs.length) out.push('<p class="p-src">' + srcs.map(function (p) { return h(p.text); }).join(' ') + '</p>');
    out.push('<span class="p-num">' + x.n + (x.inAppendix ? ', appendix' : '') + (x.hidden ? ', hidden' : '') + '</span></article>');
    var prev = slideNeighbour(x.n, -1), next = slideNeighbour(x.n, 1);
    out.push('<p class="viewer-bar"><button type="button" class="btn" data-nav="prev" data-slide="' + (prev || x.n) + '"' + (prev ? '' : ' disabled') + '>Previous</button>' +
      (x.presented && (x.role === 'content' || x.role === 'recommendation') ? '<button type="button" class="btn" data-goto-rewrite="' + x.n + '">Rewrite title</button>' : '') +
      '<button type="button" class="btn" data-nav="next" data-slide="' + (next || x.n) + '"' + (next ? '' : ' disabled') + '>Next</button></p></div>');
    if (its.length) {
      out.push('<ul class="ann stagger">' + its.map(function (it, i) {
        var st = markOf(it.id);
        return '<li class="' + it.severity + '" style="--i:' + i + '"><span class="a-label">' + h(SEV_NAME[it.severity]) + ': ' + h(it.label) + (st !== 'open' ? ' <span class="badge ' + (st === 'fixed' ? 'ok' : 'steel') + '">' + (st === 'fixed' ? 'Fixed' : 'Fine as it is') + '</span>' : '') + '</span>' + h(it.message) + '<div class="a-fix">' + h(it.fix) + '</div></li>';
      }).join('') + '</ul>');
    } else {
      out.push('<p class="ann"><span class="badge ok">Nothing to fix on this slide.</span></p>');
    }
    if (raw.notes) out.push('<div class="block-gap">' + fold('notes', 'Speaker notes', plural(G.countWords(raw.notes), 'word'), '<div class="notes-box">' + h(raw.notes) + '</div>', true) + '</div>');
    return out.join('');
  }
  function slideNeighbour(n, dir) {
    var list = state.analysis.slides.map(function (y) { return y.n; });
    var i = list.indexOf(n) + dir;
    return i >= 0 && i < list.length ? list[i] : null;
  }

  function tableHtml(t) {
    var rows = t.rows.slice(0, 7);
    return '<table>' + rows.map(function (r, i) {
      var tag = i === 0 ? 'th' : 'td';
      return '<tr>' + r.slice(0, 5).map(function (c) { return '<' + tag + '>' + h(c) + '</' + tag + '>'; }).join('') + '</tr>';
    }).join('') + '</table>' + (t.rows.length > 7 ? '<p class="p-empty">... ' + (t.rows.length - 7) + ' more rows</p>' : '');
  }

  var CHART_COLOURS = ['#84cbff', '#ff9cc4', '#6fe3b2', '#ffd84a', '#bba6ff', '#cdec5e'];
  var CHART_INK = '#0a2a32', CHART_GREY = '#45636c';
  function chartSvg(chart) {
    var W = 340, H = 214, pad = { l: 34, r: 6, t: 40, b: 34 };
    var ser = chart.series[0];
    var cats = ser.cats.length ? ser.cats : ser.vals.map(function (v, i) { return String(i + 1); });
    var vals = ser.vals.map(function (v) { return v === null || v === undefined || isNaN(v) ? null : v; });
    var title = chart.title || ser.name || '';
    var out = ['<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + h((chart.type === 'pie' || chart.type === 'doughnut' ? 'Pie chart' : chart.type === 'line' ? 'Line chart' : 'Bar chart') + ': ' + title + '. ' + cats.map(function (c, i) { return c + ' ' + (vals[i] === null ? 'no value' : vals[i]); }).join(', ')) + '">'];
    out.push('<text x="0" y="13" font-size="13" font-weight="700" fill="' + CHART_INK + '">' + h(clip(title, 46)) + '</text>');
    if (chart.type === 'pie' || chart.type === 'doughnut') {
      var tot = 0;
      vals.forEach(function (v) { if (v > 0) tot += v; });
      var cx = 110, cy = 118, r = 76, ang = -Math.PI / 2;
      vals.forEach(function (v, i) {
        if (!(v > 0) || !tot) return;
        var a2 = ang + v / tot * Math.PI * 2;
        var large = a2 - ang > Math.PI ? 1 : 0;
        var p = 'M' + cx + ' ' + cy + 'L' + (cx + r * Math.cos(ang)).toFixed(1) + ' ' + (cy + r * Math.sin(ang)).toFixed(1) + 'A' + r + ' ' + r + ' 0 ' + large + ' 1 ' + (cx + r * Math.cos(a2)).toFixed(1) + ' ' + (cy + r * Math.sin(a2)).toFixed(1) + 'Z';
        out.push('<path d="' + p + '" fill="' + CHART_COLOURS[i % CHART_COLOURS.length] + '" stroke="' + CHART_INK + '" stroke-width="1.5" stroke-linejoin="round"/>');
        ang = a2;
      });
      cats.slice(0, 6).forEach(function (c, i) {
        var shown = vals[i] === null ? '' : (tot > 0.85 && tot < 1.15 ? G.fixed(vals[i] * 100, 0) + '%' : fmtNum(vals[i]));
        out.push('<rect x="206" y="' + (42 + i * 24) + '" width="12" height="12" fill="' + CHART_COLOURS[i % CHART_COLOURS.length] + '" stroke="' + CHART_INK + '" stroke-width="1"/><text x="224" y="' + (53 + i * 24) + '" font-size="12" fill="' + CHART_INK + '">' + h(clip(c, 20)) + ' ' + shown + '</text>');
      });
      if (tot && Math.abs(tot - 100) > 1.5 && tot > 85 && tot < 115) out.push('<text x="206" y="' + (60 + Math.min(6, cats.length) * 24) + '" font-size="12" font-weight="700" fill="#cf1030">Adds to ' + fmtNum(tot) + '%</text>');
    } else {
      var nums = vals.filter(function (v) { return v !== null; });
      var lo = Math.min(0, Math.min.apply(null, nums.length ? nums : [0])), hi = Math.max(0, Math.max.apply(null, nums.length ? nums : [1]));
      if (hi === lo) hi = lo + 1;
      var pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
      var y = function (v) { return pad.t + (hi - v) / (hi - lo) * ph; };
      out.push('<line x1="' + pad.l + '" x2="' + (W - pad.r) + '" y1="' + y(0).toFixed(1) + '" y2="' + y(0).toFixed(1) + '" stroke="' + CHART_INK + '" stroke-width="2"/>');
      // each bar or point carries its own figure when there is room; otherwise the axis gives the range
      var direct = vals.length <= 8;
      [hi, lo !== 0 ? lo : null].forEach(function (v) {
        if (v === null || direct) return;
        out.push('<text x="' + (pad.l - 6) + '" y="' + (y(v) + 4).toFixed(1) + '" font-size="12.5" text-anchor="end" fill="' + CHART_GREY + '">' + fmtNum(v) + '</text>');
      });
      var n = cats.length || 1, step = pw / n;
      if (chart.type === 'line' || chart.type === 'area') {
        var pts = [];
        vals.forEach(function (v, i) { if (v !== null) pts.push((pad.l + step * (i + 0.5)).toFixed(1) + ',' + y(v).toFixed(1)); });
        out.push('<polyline points="' + pts.join(' ') + '" fill="none" stroke="' + CHART_INK + '" stroke-width="3" stroke-linejoin="round"/>');
        vals.forEach(function (v, i) { if (v !== null) out.push('<circle cx="' + (pad.l + step * (i + 0.5)).toFixed(1) + '" cy="' + y(v).toFixed(1) + '" r="5" fill="' + CHART_COLOURS[0] + '" stroke="' + CHART_INK + '" stroke-width="1.5"/>' + valueLabel(pad.l + step * (i + 0.5), y(v) - 10, v)); });
      } else {
        var bw = Math.max(4, step * 0.62);
        vals.forEach(function (v, i) {
          if (v === null) return;
          var x0 = pad.l + step * i + (step - bw) / 2, y0 = y(Math.max(0, v)), y1 = y(Math.min(0, v));
          out.push('<rect x="' + x0.toFixed(1) + '" y="' + y0.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(1, y1 - y0).toFixed(1) + '" fill="' + (v < 0 ? CHART_COLOURS[1] : CHART_COLOURS[0]) + '" />' + valueLabel(x0 + bw / 2, v < 0 ? y1 + 13 : y0 - 6, v));
        });
      }
      function valueLabel(x, yy, v) { return direct ? '<text x="' + x.toFixed(1) + '" y="' + yy.toFixed(1) + '" font-size="12.5" font-weight="700" text-anchor="middle" fill="' + CHART_INK + '">' + fmtNum(v) + '</text>' : ''; }
      var every = Math.ceil(n / 6);
      cats.forEach(function (c, i) {
        if (i % every) return;
        out.push('<text x="' + (pad.l + step * (i + 0.5)).toFixed(1) + '" y="' + (H - pad.b + 16) + '" font-size="12.5" text-anchor="middle" fill="' + CHART_GREY + '">' + h(clip(c, 12)) + '</text>');
      });
      if (chart.series.length > 1) out.push('<text x="' + pad.l + '" y="' + (H - 4) + '" font-size="12.5" fill="' + CHART_GREY + '">Showing "' + h(clip(ser.name, 30)) + '" of ' + chart.series.length + ' series</text>');
    }
    out.push('</svg>');
    return out.join('');
  }
  function fmtNum(v) {
    var a = Math.abs(v);
    if (a >= 1e6) return G.fixed(v / 1e6, 1).replace(/\.0$/, '') + 'm';
    if (a >= 1e4) return G.fixed(v / 1e3, 0) + 'k';
    return a % 1 ? G.fixed(v, a < 10 ? 2 : 1).replace(/0+$/, '').replace(/\.$/, '') : String(v);
  }

  // ---------------------------------------------------------------- 4. numbers
  function renderNumbers() {
    var a = state.analysis;
    var found = a.issues.filter(function (it) { return it.check === 'figure-mismatch'; });
    var clashes = found.filter(isOpenIssue);
    var verdict;
    if (clashes.length) {
      var d = clashes[0].detail;
      verdict = d ? 'The ' + h(d.metric) + ' figure is <span class="pen">' + d.values.map(function (v) { return h(v.text) + ' on ' + slideWord(v.slides); }).join('</span> but <span class="pen">') + '</span>.' : h(clashes[0].message);
    } else if (found.length) verdict = '<span class="ok">Every clash</span> between figures is dealt with.';
    else verdict = '<span class="ok">Every figure</span> quoted more than once agrees.';
    var out = [];
    out.push(head(4, 'make the numbers and words agree', verdict, 'Figures are grouped by the words around them, so the same thing quoted two ways stands out. Rounding is allowed for: "£4bn" and "£4.2bn" agree.'));
    var groups = {}, order = [];
    a.figures.forEach(function (f) {
      if (!f.anchor) return;
      var key = f.anchor + '|' + f.unit;
      if (!groups[key]) { groups[key] = { anchor: f.anchor, unit: f.unit, items: [] }; order.push(key); }
      groups[key].items.push(f);
    });
    var clashKeys = {};
    clashes.forEach(function (it) { if (it.detail) clashKeys[it.detail.key] = it; });
    order.sort(function (p, q) { return ((clashKeys[q] ? 1 : 0) - (clashKeys[p] ? 1 : 0)) || (groups[q].items.length - groups[p].items.length) || (p < q ? -1 : 1); });
    out.push('<div class="grid-2"><div class="reveal"><h2 class="block">Figures by what they measure</h2>');
    if (!order.length) out.push('<p class="empty">No figures with a clear measure next to them were found.</p>');
    else {
      out.push('<div class="table-scroll"><table class="ledger"><thead><tr><th>Measure</th><th>Figures as written</th><th>Slides</th></tr></thead><tbody class="stagger">');
      order.slice(0, 40).forEach(function (k, i) {
        var g = groups[k], bad = clashKeys[k];
        var seen = {}, pills = [];
        g.items.forEach(function (f) { if (!seen[f.text]) { seen[f.text] = []; pills.push(f.text); } seen[f.text].push(f.n); });
        var badTexts = {};
        if (bad && bad.detail) bad.detail.values.forEach(function (v) { badTexts[v.text] = 1; });
        var word = g.items[0].anchorWord || g.anchor;
        out.push('<tr class="' + (bad ? 'clash' : '') + '" style="--i:' + i + '"><td>' + h(word) + ' <span class="muted">' + h(UNIT_NAME[g.unit] || '') + '</span>' + (bad ? ' <span class="badge pen">Clash</span>' : '') + '</td><td>' + pills.map(function (t) { return '<span class="fig-pill' + (badTexts[t] ? ' bad' : '') + '">' + h(t) + '</span>'; }).join('') + '</td><td>' + h(G.listSlides(uniqNums(g.items.map(function (f) { return f.n; })))) + '</td></tr>');
      });
      out.push('</tbody></table></div>');
      if (order.length > 40) out.push('<p class="help">Showing the first 40 measures of ' + order.length + '.</p>');
    }
    out.push('</div><div class="reveal" style="--i:1">');
    var exhibit = a.issues.filter(function (it) { return it.check === 'chart-claim' || it.check === 'shares-total' || it.check === 'title-figure'; });
    out.push('<h2 class="block">Titles against their evidence</h2>');
    out.push(exhibit.length ? '<ul class="word-list">' + exhibit.map(issueLine).join('') + '</ul>' : '<p class="empty">Every figure in a title is shown on its slide, and the charts agree with their titles.</p>');
    var words = a.issues.filter(function (it) { return it.check === 'acronym' || it.check === 'spelling' || it.check === 'currency-mix' || it.check === 'scale-style'; });
    out.push('<div class="block-gap">' + fold('words', 'Words and units', words.length ? words.length + ' to look at' : 'consistent', words.length ? '<ul class="word-list">' + words.map(issueLine).join('') + '</ul>' : '<p class="help">Acronyms are spelt out, spellings are consistent and units are written one way.</p>') + '</div>');
    out.push('</div></div>');
    $('#view-numbers').innerHTML = out.join('');
  }
  var UNIT_NAME = { GBP: 'in \u00a3', USD: 'in $', EUR: 'in \u20ac', SGD: 'in S$', pct: 'in %', pp: 'in points', mult: 'times', num: 'count', bps: 'basis points' };
  function slideWord(ns) { return (ns.length === 1 ? 'slide ' : 'slides ') + G.listSlides(ns); }
  function uniqNums(a) { var s = {}, o = []; a.forEach(function (x) { if (!s[x]) { s[x] = 1; o.push(x); } }); return o.sort(function (p, q) { return p - q; }); }
  function issueLine(it) {
    var st = markOf(it.id);
    return '<li><span class="badge ' + SEV_CLASS[it.severity] + '">' + h(SEV_NAME[it.severity]) + '</span> <strong>' + h(it.label) + '</strong>' + (it.slide ? ' <button type="button" class="btn-link" data-slide-goto="' + it.slide + '">slide ' + it.slide + '</button>' : '') + (st !== 'open' ? ' <span class="badge ' + (st === 'fixed' ? 'ok' : 'steel') + '">' + (st === 'fixed' ? 'Fixed' : 'Fine as it is') + '</span>' : '') + '<br>' + h(it.message) + '<br><span class="muted">' + h(it.fix) + '</span></li>';
  }

  // ---------------------------------------------------------------- 5. rehearse
  var SPEAKER_COLOURS = ['#84cbff', '#6fe3b2', '#ffd84a', '#ff9cc4', '#bba6ff', '#cdec5e'];
  var TALK_COLOUR = '#84cbff', FRAME_COLOUR = '#e3f0f2';
  function renderRehearse() {
    var a = state.analysis, t = a.timing, s = state.settings;
    var out = [];
    var verdict, sub;
    if (s.mode !== 'live') {
      verdict = 'A deck sent round to read is not timed.';
      sub = 'If someone will present it after all, switch to "Presented live" on the Deck step. The estimate below assumes it is presented.';
    } else if (t.over > t.limit * 0.05) {
      verdict = '<span class="pen">' + G.fmtDuration(t.total) + '</span> for ' + G.aOrAn(G.fmtDuration(t.limit)) + ' ' + G.fmtDuration(t.limit) + ' slot: ' + G.fmtDuration(t.over) + ' over.';
    } else if (t.over > 0) {
      verdict = '<span class="hi">' + G.fmtDuration(t.total) + '</span> for ' + G.aOrAn(G.fmtDuration(t.limit)) + ' ' + G.fmtDuration(t.limit) + ' slot: right on the limit.';
    } else {
      verdict = '<span class="ok">' + G.fmtDuration(t.total) + '</span> for ' + G.aOrAn(G.fmtDuration(t.limit)) + ' ' + G.fmtDuration(t.limit) + ' slot: ' + G.fmtDuration(-t.over) + ' to spare.';
    }
    if (!sub) sub = (t.fromNotes ? 'Timed from the speaker notes at ' + s.wpm + ' words a minute on ' + plural(t.fromNotes, 'slide') + (t.rows.length - t.fromNotes ? '; the other ' + (t.rows.length - t.fromNotes) + (t.rows.length - t.fromNotes === 1 ? ' is an estimate' : ' are estimates') + ' from their words, charts and tables.' : '.') : 'No slide has enough speaker notes to time from (15 words or more), so every time is an estimate from the slide\'s words, charts and tables.') + ' Hidden and appendix slides are not counted.';
    out.push(head(5, 'fit the slot', verdict, h(sub), '<button type="button" class="btn" data-export="runsheet">Download the run sheet</button><button type="button" class="btn btn-quiet" data-export="cards">Print cue cards</button>'));
    var span = Math.max(t.total, t.limit) || 1;
    var cut = {};
    t.cuts.forEach(function (c) { cut[c.n] = 1; });
    var speakers = t.speakers.map(function (sp) { return sp.name; });
    out.push('<div class="timebar reveal" role="img" aria-label="' + h('Time per slide: ' + t.rows.map(function (r) { return 'slide ' + r.n + ' ' + G.fmtDuration(r.secs); }).join(', ') + '. Slot ' + G.fmtDuration(t.limit) + '.') + '"><div class="track">');
    t.rows.forEach(function (r) {
      var col = speakers.length ? SPEAKER_COLOURS[speakers.indexOf(r.speaker) % SPEAKER_COLOURS.length] : (r.role === 'content' || r.role === 'recommendation' || r.role === 'summary' || r.role === 'nextsteps' ? TALK_COLOUR : FRAME_COLOUR);
      var w = r.secs / span * 100;
      out.push('<span class="seg-t' + (cut[r.n] ? ' cut' : '') + '" style="width:' + w.toFixed(3) + '%;background-color:' + col + '" title="Slide ' + r.n + ': ' + G.fmtDuration(r.secs) + '">' + (w > 3.2 ? r.n : '') + '</span>');
    });
    out.push('</div>');
    var at = t.limit / span * 100;
    if (s.mode === 'live') out.push('<span class="limit' + (at > 85 ? ' near-end' : '') + '" style="left:' + at.toFixed(2) + '%"><span>' + G.fmtTime(t.limit) + ' slot</span></span>');
    out.push('<div class="scale"><span>0:00</span><span>' + G.fmtTime(span) + '</span></div></div>');
    out.push('<p class="legend">' + (speakers.length ? t.speakers.map(function (sp, i) { return '<span><i style="background:' + SPEAKER_COLOURS[i % SPEAKER_COLOURS.length] + '"></i>' + h(sp.name) + ': ' + G.fmtDuration(sp.secs) + '</span>'; }).join('') : '<span><i style="background:' + TALK_COLOUR + '"></i>Content</span><span><i style="background:' + FRAME_COLOUR + '"></i>Title, agenda, dividers, close</span>') + (t.cuts.length ? '<span><i class="hatch"></i>Suggested for the appendix</span>' : '') + '</p>');
    if (t.cuts.length && s.mode === 'live') {
      var saved = t.cuts.reduce(function (acc, c) { return acc + c.secs; }, 0);
      // in slide order, with any rewritten title, so each number sits beside its own title
      var cutsIn = t.cuts.slice().sort(function (p, q) { return p.n - q.n; });
      var andJoin = function (a) { return a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1]; };
      out.push('<div class="notes-box cutbox"><strong>To fit the slot,</strong> move ' + (cutsIn.length === 1 ? 'slide ' : 'slides ') + andJoin(cutsIn.map(function (c) { return String(c.n); })) + ' to the appendix (' + andJoin(cutsIn.map(function (c) { return '"' + h(clip(state.newTitles[c.n] || c.title || 'untitled', 40)) + '"'; })) + '). That brings it to about ' + G.fmtDuration(t.total - saved) + '. Titles that make no point go first, then slides the executive summary does not rely on.</div>');
    }
    out.push('<div class="clock reveal" id="clock">' + clockHtml() + '</div>');
    out.push(rehearsalHtml());
    out.push('<div class="grid-2 block-gap"><div class="reveal">');
    var sheet = [];
    sheet.push('<div class="table-scroll"><table class="runsheet"><thead><tr><th>Starts</th><th>#</th><th>Title</th>' + (speakers.length ? '<th>Speaker</th>' : '') + '<th>Time</th></tr></thead><tbody>');
    var lastSpeaker = null;
    t.rows.forEach(function (r) {
      var hand = speakers.length && lastSpeaker !== null && r.speaker !== lastSpeaker;
      lastSpeaker = r.speaker;
      sheet.push('<tr class="' + (cut[r.n] ? 'cut ' : '') + (hand ? 'handover' : '') + '"><td class="clock">' + G.fmtTime(r.start) + '</td><td>' + r.n + '</td><td><span class="tt">' + h(state.newTitles[r.n] || r.title || '(no title)') + '</span></td>' + (speakers.length ? '<td>' + h(r.speaker) + '</td>' : '') + '<td class="clock">' + (r.fromNotes ? '' : '<span class="est">about </span>') + G.fmtTime(r.secs) + '</td></tr>');
    });
    sheet.push('</tbody></table></div><p class="help">"About" marks an estimate; the rest are timed from the notes.</p>');
    out.push(fold('sheet', 'Run sheet', plural(t.rows.length, 'slide'), sheet.join('')) + '</div><div class="reveal" style="--i:1"><h2 class="block">Who presents what</h2>' +
      '<div class="field"><label for="speakers2">Presenters, in speaking order</label><input class="txt" id="speakers2" value="' + h(s.speakers.join(', ')) + '" placeholder="For example: Ava, Ben, Cara"><p class="help">' + (t.speakersFromDeck ? 'Taken from the Speaker column of your file. Type names here instead to split the slides into runs of about equal time.' : 'Separate names with commas. Slides are split into runs of about equal time, handing over at section breaks where possible.') + '</p></div>');
    if (t.speakers.length > 1) {
      out.push('<ul class="checks block-gap">' + t.speakers.map(function (sp, i) {
        return '<li><span class="tick who" style="background-color:' + SPEAKER_COLOURS[i % SPEAKER_COLOURS.length] + '">' + (i + 1) + '</span><div><strong>' + h(sp.name) + ': ' + G.fmtDuration(sp.secs) + '</strong><span class="d">' + slideWord(sp.slides) + (sp.handoverMidSection ? '. Takes over mid-section.' : '') + '</span></div></li>';
      }).join('') + '</ul>');
    }
    var hogs = a.issues.filter(function (it) { return it.area === 'timing' && it.check !== 'over-time' && it.check !== 'under-time'; });
    if (hogs.length) out.push('<h3 class="block" style="margin-top:28px">Worth a look</h3><ul class="word-list">' + hogs.map(issueLine).join('') + '</ul>');
    out.push('</div></div>');
    $('#view-rehearse').innerHTML = out.join('');
  }

  // ---------------------------------------------------------------- rehearsal clock
  function now() { return window.performance && performance.now ? performance.now() : Date.now(); }
  function clockElapsed(c) { return c.paused ? 0 : (now() - c.t0) / 1000; }

  function clockHtml() {
    var c = state.clock, rows = state.analysis.timing.rows;
    if (!c) {
      return '<div class="clock-idle"><div><h2 class="block">Rehearse against the clock</h2><p class="help">Talk it through as you will on the day. Space, the right arrow or your clicker moves on, and each slide is timed against the plan.</p></div>' +
        '<button type="button" class="btn btn-primary btn-big" data-clock="start"' + (rows.length ? '' : ' disabled') + '>Start a timed run</button></div>';
    }
    if (!rows.length) { stopClock(); return clockHtml(); }
    if (c.idx >= rows.length) c.idx = rows.length - 1;
    var row = rows[c.idx], spent = (c.acc[row.n] || 0) + clockElapsed(c), total = c.done + clockElapsed(c);
    var limit = state.analysis.timing.limit;
    return '<div class="clock-run" role="group" aria-label="Rehearsal clock"><div class="clock-now"><span class="clock-n">Slide ' + row.n + ' <span class="muted">(' + (c.idx + 1) + ' of ' + rows.length + ')</span></span>' +
      '<span class="clock-title">' + h(state.newTitles[row.n] || row.title || '(no title)') + '</span>' +
      '<span class="clock-slide" data-tick="slide">' + G.fmtTime(spent) + '</span><span class="muted"> of ' + G.fmtTime(row.secs) + ' planned' + (row.speaker ? ', ' + h(row.speaker) : '') + '</span></div>' +
      '<div class="clock-total"><span class="muted">Whole talk</span><span class="clock-big" data-tick="total">' + G.fmtTime(total) + '</span><span class="muted">of ' + G.fmtTime(limit) + '</span>' +
      '<span class="clock-bar"><i data-tick="bar" style="width:' + Math.min(100, total / limit * 100).toFixed(1) + '%"></i></span></div>' +
      '<div class="clock-keys"><button type="button" class="btn" data-clock="back" aria-keyshortcuts="ArrowLeft">Back</button>' +
      '<button type="button" class="btn" data-clock="pause" aria-keyshortcuts="P">' + (c.paused ? 'Resume' : 'Pause') + '</button>' +
      '<button type="button" class="btn btn-primary btn-big" data-clock="next" aria-keyshortcuts="Space ArrowRight PageDown">' + (c.idx + 1 === rows.length ? 'Finish' : 'Next slide') + '</button>' +
      '<button type="button" class="btn btn-quiet" data-clock="finish" aria-keyshortcuts="Escape">Stop and save</button>' +
      '<button type="button" class="btn-link" data-clock="cancel">Discard this run</button></div>' +
      '<p class="clock-hint">Keys: Space, the right arrow or a clicker for the next slide; left arrow to go back; P to pause; Esc to stop and save.</p></div>';
  }

  var clockTimer = null;
  function tickClock() {
    var c = state.clock;
    if (!c) return;
    var rows = state.analysis.timing.rows, row = rows[Math.min(c.idx, rows.length - 1)];
    if (!row) return;
    var spent = (c.acc[row.n] || 0) + clockElapsed(c), total = c.done + clockElapsed(c), limit = state.analysis.timing.limit;
    var a = $('[data-tick="slide"]'), b = $('[data-tick="total"]'), bar = $('[data-tick="bar"]');
    if (a) { a.textContent = G.fmtTime(spent); a.classList.toggle('late', spent > row.secs); }
    if (b) { b.textContent = G.fmtTime(total); b.classList.toggle('late', total > limit); }
    if (bar) { bar.style.width = Math.min(100, total / limit * 100).toFixed(1) + '%'; bar.classList.toggle('late', total > limit); }
  }
  function bank() {
    var c = state.clock, rows = state.analysis.timing.rows, e = clockElapsed(c);
    if (c.idx >= rows.length) c.idx = Math.max(0, rows.length - 1);
    var row = rows[c.idx];
    if (!row) return;
    c.acc[row.n] = (c.acc[row.n] || 0) + e;
    c.done += e;
    c.t0 = now();
  }
  function stopClock() {
    if (clockTimer) { clearInterval(clockTimer); clockTimer = null; }
    var was = !!state.clock;
    state.clock = null;
    if (was && state.analysis) renderNav();
  }
  function redrawClock(focusSel) {
    var el = $('#clock');
    if (el) el.innerHTML = clockHtml();
    var f = focusSel && $(focusSel);
    if (f) f.focus({ preventScroll: true });
  }
  function clockAction(what) {
    var rows = state.analysis.timing.rows, c = state.clock;
    if (what === 'start') {
      state.clock = { idx: 0, t0: now(), acc: {}, done: 0, paused: false, started: new Date().toISOString() };
      if (clockTimer) clearInterval(clockTimer);
      clockTimer = setInterval(tickClock, 250);
      redrawClock('[data-clock="next"]');
      renderNav();
      var el = $('#clock');
      if (el) el.scrollIntoView({ block: 'nearest', behavior: reduceMotion ? 'auto' : 'smooth' });
      return;
    }
    if (!c) return;
    if (what === 'pause') { if (c.paused) { c.paused = false; c.t0 = now(); } else { bank(); c.paused = true; } redrawClock('[data-clock="pause"]'); return; }
    if (what === 'next') { bank(); if (c.idx + 1 >= rows.length) { clockAction('finish'); return; } c.idx++; redrawClock('[data-clock="next"]'); return; }
    if (what === 'back') { bank(); c.idx = Math.max(0, c.idx - 1); redrawClock('[data-clock="back"]'); return; }
    if (what === 'cancel') { stopClock(); redrawClock('[data-clock="start"]'); toast('Run discarded', 'Nothing was saved. Start again when you are ready.'); return; }
    if (what === 'finish') {
      if (!c.paused) bank();
      var slides = rows.filter(function (r) { return c.acc[r.n] > 0.5; }).map(function (r) { return { n: r.n, secs: Math.round(c.acc[r.n]) }; });
      stopClock();
      if (!slides.length) { redrawClock('[data-clock="start"]'); toast('Run not saved', 'No slide was on screen for long enough to time. Start again and talk each slide through.'); return; }
      state.rehearsals.push({ at: c.started, slides: slides });
      renderRehearse();
      autosave();
      var sum = G.rehearsalSummary(state.analysis, state.rehearsals);
      toast('Run ' + state.rehearsals.length + ' saved: ' + G.fmtTime(sum.last.total), sum.advice);
      var r = $('#rehearsals'); if (r) r.focus({ preventScroll: false });
    }
  }

  function rehearsalHtml() {
    if (!state.rehearsals.length) return '';
    var sum = G.rehearsalSummary(state.analysis, state.rehearsals), last = sum.last;
    var out = ['<div class="block-gap reveal" id="rehearsals" tabindex="-1"><h2 class="block">Timed runs</h2><p class="view-sub" style="margin-top:0">' + h(sum.advice) + '</p>'];
    out.push('<div class="runs">' + sum.runs.map(function (r) { return '<span class="run-chip' + (r.over > 0 ? ' over' : '') + '">' + h(r.label) + ': <strong>' + G.fmtTime(r.total) + '</strong></span>'; }).join('') + '</div>');
    out.push('<div class="table-scroll"><table class="runsheet"><thead><tr><th>#</th><th>Title</th><th>Planned</th><th>Last run</th><th>Difference</th></tr></thead><tbody>');
    last.rows.forEach(function (r) {
      var d = r.diff === null ? '<span class="muted">' + (last.notReached.indexOf(r.n) >= 0 ? 'not reached' : 'skipped') + '</span>' : '<span class="' + (r.diff >= 15 ? 'late' : r.diff <= -15 ? 'early' : '') + '">' + (r.diff > 0 ? '+' : r.diff < 0 ? '-' : '') + G.fmtTime(Math.abs(r.diff)) + '</span>';
      out.push('<tr><td>' + r.n + '</td><td>' + h(state.newTitles[r.n] || r.title || '(no title)') + '</td><td>' + G.fmtTime(r.planned) + '</td><td>' + (r.actual === null ? '' : G.fmtTime(r.actual)) + '</td><td>' + d + '</td></tr>');
    });
    out.push('</tbody></table></div><p class="editor-actions" style="margin-top:14px"><button type="button" class="btn" data-export="rehearsals">Download the run times</button><button type="button" class="btn btn-quiet" data-clock="clear">Clear the runs</button></p></div>');
    return out.join('');
  }

  // ---------------------------------------------------------------- 6. fix list
  function countDone() { return state.analysis.issues.filter(function (it) { return markOf(it.id) !== 'open'; }).length; }

  function renderFixes() {
    var a = state.analysis, f = state.filters;
    var total = a.issues.length, done = countDone();
    var open = a.issues.filter(function (it) { return markOf(it.id) === 'open'; });
    var byS = { high: 0, medium: 0, low: 0 };
    open.forEach(function (it) { byS[it.severity]++; });
    var verdict = total ? (open.length ? (byS.high ? '<span class="pen">' + byS.high + ' to fix first</span>, ' : '') + byS.medium + ' to fix and ' + byS.low + ' to consider.' : '<span class="ok">Every issue</span> is dealt with.') : '<span class="ok">Nothing</span> to fix.';
    var out = [];
    out.push(head(6, 'work through the fixes and take the results away', verdict,
      'Mark each one as you go, then take the deck away with the open ones written in as comments.',
      '<a class="btn" href="#takeaway" data-jump="takeaway">Take the results away</a>'));
    out.push('<div class="progress reveal"><div class="bar" role="progressbar" aria-label="Issues dealt with" aria-valuemin="0" aria-valuemax="' + total + '" aria-valuenow="' + done + '"><i style="width:' + (total ? done / total * 100 : 100).toFixed(1) + '%"></i></div><span>' + done + ' of ' + total + ' dealt with</span></div>');
    out.push('<div class="grid-2 block-gap"><div class="reveal">');
    if (total && !open.length) out.push('<div class="allclear' + (state.justCleared ? ' pop' : '') + '"><svg viewBox="0 0 34 34" aria-hidden="true"><circle cx="17" cy="17" r="15" fill="none" stroke="currentColor" stroke-width="2.5"/><path d="M10 17.5l5 5 9-11" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg><span>All clear. Take the deck away below, or save the review to come back to.</span></div>');
    state.justCleared = false;
    out.push('<div class="filters" role="group" aria-label="Filter the fix list">' +
      '<div class="grp"><span>Show</span>' + [['open', 'Still open'], ['all', 'Everything'], ['done', 'Dealt with']].map(function (o) { return '<button type="button" class="chip-btn" data-filter="status" data-val="' + o[0] + '" aria-pressed="' + (f.status === o[0]) + '">' + o[1] + '</button>'; }).join('') + '</div>' +
      '<div class="grp"><span>Priority</span>' + [['all', 'Any'], ['high', 'Fix first'], ['medium', 'Fix'], ['low', 'Consider']].map(function (o) { return '<button type="button" class="chip-btn" data-filter="sev" data-val="' + o[0] + '" aria-pressed="' + (f.sev === o[0]) + '">' + o[1] + '</button>'; }).join('') + '</div>' +
      '<div class="grp"><span>Area</span><select class="txt" data-filter-select="area" aria-label="Area">' + [['all', 'All areas'], ['storyline', 'Storyline'], ['slide', 'Slides'], ['numbers', 'Numbers and words'], ['timing', 'Timing']].map(function (o) { return '<option value="' + o[0] + '"' + (f.area === o[0] ? ' selected' : '') + '>' + o[1] + '</option>'; }).join('') + '</select></div></div>');
    var shown = a.issues.filter(function (it) {
      var st = markOf(it.id);
      if (f.status === 'open' && st !== 'open' && !state.recent[it.id]) return false;
      if (f.status === 'done' && st === 'open') return false;
      if (f.sev !== 'all' && it.severity !== f.sev) return false;
      if (f.area !== 'all' && it.area !== f.area) return false;
      return true;
    });
    if (!shown.length) out.push('<p class="empty">' + (total ? 'Nothing matches these filters.' : 'No issues found.') + '</p>');
    var folded = f.sev === 'all' && f.status !== 'done' ? shown.filter(function (it) { return it.severity === 'low' && !state.recent[it.id]; }) : [];
    if (folded.length) shown = shown.filter(function (it) { return it.severity !== 'low' || state.recent[it.id] || f.sev !== 'all' || f.status === 'done'; });
    // very big decks: draw the first rows and offer the rest, so the page stays quick
    var limit = state.fixLimit || (isPhone() ? 8 : 60);
    out.push('<ul class="issues stagger">' + shown.slice(0, limit).map(issueRow).join('') + '</ul>');
    if (shown.length > limit) out.push('<p><button type="button" class="btn" data-more="fixes">Show ' + Math.min(100, shown.length - limit) + ' more of ' + (shown.length - limit) + '</button></p>');
    if (folded.length) out.push('<details class="fold" id="lowFold"' + (state.lowOpen ? ' open' : '') + '><summary>' + plural(folded.length, 'more thing') + ' to consider</summary><ul class="issues">' + folded.slice(0, limit).map(issueRow).join('') + '</ul>' +
      (folded.length > limit ? '<p><button type="button" class="btn" data-more="fixes">Show ' + Math.min(100, folded.length - limit) + ' more</button></p>' : '') + '</details>');
    out.push('</div><aside class="side-panel reveal" style="--i:1" id="takeaway"><h2 class="block">Take it away</h2><div class="takeaway">');
    var hasNew = Object.keys(state.newTitles).length > 0;
    takeawayHtml(a, hasNew, out);
  }

  function issueRow(it, i) {
      var st = markOf(it.id), note = state.marks[it.id] && state.marks[it.id].note || '';
      return '<li class="issue sev-' + it.severity + (st !== 'open' ? ' done' : '') + '" style="--i:' + Math.min(i, 20) + '" data-issue="' + h(it.id) + '"><div class="where-col">' + (it.slide ? 'Slide ' + it.slide : it.slides.length ? 'Slides ' + h(G.listSlides(it.slides)) : 'Whole deck') + '<span class="sev badge ' + SEV_CLASS[it.severity] + '">' + SEV_NAME[it.severity] + '</span></div>' +
        '<div class="what"><strong>' + h(it.label) + '</strong><p>' + h(it.message) + '</p><p class="fixline">' + h(it.fix) + '</p></div>' +
        '<div class="status" role="group" aria-label="Status">' + (st === 'open' ? [['fixed', 'Mark fixed'], ['fine', 'Fine as it is']] : [[st, st === 'fixed' ? 'Fixed' : 'Fine as it is'], ['open', 'Reopen']]).map(function (o) { return '<button type="button" data-s="' + o[0] + '" data-mark="' + h(it.id) + '" aria-pressed="' + (st === o[0]) + '">' + o[1] + '</button>'; }).join('') + '</div>' +
        '<div class="note-in">' + (st !== 'open' || note || state.noting[it.id] ? '<label class="sr" for="note-' + idFor(it.id) + '">Note on this issue</label><input id="note-' + idFor(it.id) + '" data-note="' + h(it.id) + '" value="' + h(note) + '" placeholder="Note for the team (who, when)">' :
          '<button type="button" class="btn-link" data-note-add="' + h(it.id) + '">Add a note<span class="sr"> to: ' + h(it.label) + '</span></button>') + '</div></li>';
  }
  function idFor(id) { var x = 0; for (var k = 0; k < id.length; k++) x = (x * 31 + id.charCodeAt(k)) >>> 0; return x.toString(36); }

  function takeawayHtml(a, hasNew, out) {
    var pptxNote = state.bytes ? (hasNew ? plural(Object.keys(state.newTitles).length, 'title') + ' rewritten; everything else untouched (.pptx)' : 'Rewrite titles on the Storyline step first') :
      state.deck.kind === 'odp' ? 'Works on .pptx files: save the deck as .pptx and load that' : state.deck.kind === 'pptx' ? 'Load the .pptx again to use this' : 'Works when you load a .pptx';
    var openCount = a.issues.filter(function (it) { return markOf(it.id) === 'open'; }).length;
    out.push(outButton('annotated', 'Deck with the review as comments', state.bytes ? plural(openCount, 'open issue') + ' as comments on their slides' + (hasNew ? ', plus your new titles' : '') + ' (.pptx)' : pptxNote, !state.bytes, 'deck', true));
    out.push(outButton('pptx', 'Clean deck with the new titles', state.bytes ? (hasNew ? 'Just the rewritten titles, no comments: ready to send (.pptx)' : 'Rewrite titles on the Storyline step first') : pptxNote, !state.bytes || !hasNew, 'deck'));
    out.push(outButton('csv', 'Fix list for the team', 'Every issue with status and notes, for Excel, Sheets or a tracker (.csv)', false, 'csv'));
    out.push(outButton('storyline', 'Copy the storyline', 'Titles in order with labels marked, as Markdown for the team chat', false, 'copy'));
    out.push(outButton('summary', 'Copy a draft executive summary', 'Built from the titles that make a point', false, 'copy'));
    out.push(outButton('changes', 'Copy the title changes', hasNew ? 'Old and new title for each slide you rewrote' : 'Nothing rewritten yet', !hasNew, 'copy'));
    out.push(outButton('print', 'Print the review pack', 'Storyline and fix list with tick boxes, or save as PDF', false, 'print'));
    out.push(outButton('review', 'Save the review', 'Reopen it later and carry on (.json)', false, 'save'));
    out.push('</div></aside></div>');
    $('#view-fixes').innerHTML = out.join('');
  }

  var ICONS = {
    deck: '<svg viewBox="0 0 36 36" class="ico" aria-hidden="true"><rect x="4" y="7" width="28" height="20" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><rect x="8" y="11" width="15" height="3" rx="1" fill="currentColor"/><path d="M18 27v4M12 31h12" stroke="currentColor" stroke-width="2"/></svg>',
    csv: '<svg viewBox="0 0 36 36" class="ico" aria-hidden="true"><rect x="6" y="5" width="24" height="27" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M6 13h24M6 21h24M15 5v27" stroke="currentColor" stroke-width="2"/></svg>',
    copy: '<svg viewBox="0 0 36 36" class="ico" aria-hidden="true"><rect x="10" y="10" width="19" height="22" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M7 26V6a2 2 0 0 1 2-2h15" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
    print: '<svg viewBox="0 0 36 36" class="ico" aria-hidden="true"><path d="M10 13V5h16v8M10 26H6V14h24v12h-4" fill="none" stroke="currentColor" stroke-width="2"/><rect x="10" y="21" width="16" height="10" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
    save: '<svg viewBox="0 0 36 36" class="ico" aria-hidden="true"><path d="M6 6h19l5 5v19H6z" fill="none" stroke="currentColor" stroke-width="2"/><rect x="11" y="6" width="12" height="8" fill="none" stroke="currentColor" stroke-width="2"/><rect x="11" y="20" width="14" height="10" fill="none" stroke="currentColor" stroke-width="2"/></svg>'
  };
  function outButton(kind, title, desc, disabled, icon, lead) {
    return '<button type="button" class="out' + (lead && !disabled ? ' lead' : '') + '" data-export="' + kind + '"' + (disabled ? ' disabled' : '') + '>' + ICONS[icon] + '<strong>' + h(title) + '</strong><span class="d">' + h(desc) + '</span></button>';
  }

  // ---------------------------------------------------------------- compare with an earlier version
  function compareWith(bytes, name) {
    var older;
    try {
      if (/\.json$/i.test(name)) older = G.readProject(bytes).deck;
      else older = G.readAny(bytes, name);
    } catch (e) { toast('Could not read ' + name, e.message); return; }
    var before = G.analyse(older, state.settings);
    state.compare = { name: name, result: G.compareVersions(before, state.analysis) };
    renderDeck();
    switchView('deck');
    var el = $('#compareBlock');
    if (el) el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
  }

  function renderCompare() {
    var c = state.compare.result, out = [];
    out.push('<div class="block-gap reveal" id="compareBlock"><h2 class="block">Since ' + h(state.compare.name) + '</h2><p class="view-sub" style="margin-top:0">' +
      h(plural(c.fixed.length, 'issue')) + ' fixed, ' + h(plural(c.added.length, 'new issue')) + ', ' + c.still.length + ' still open. ' + plural(c.retitled.length, 'slide') + ' retitled, ' + c.newSlides.length + ' added and ' + c.goneSlides.length + ' removed.</p>' +
      '<div class="grid-2"><div><h3 class="block">Slides</h3><ul class="compare-list">');
    c.retitled.forEach(function (r) { out.push('<li><span class="old">' + h(r.from) + '</span>' + r.n + '. ' + h(r.to) + '</li>'); });
    c.newSlides.forEach(function (r) { out.push('<li><span class="badge ok">New</span> ' + r.n + '. ' + h(r.title || '(no title)') + '</li>'); });
    c.goneSlides.forEach(function (r) { out.push('<li><span class="badge steel">Removed</span> <span class="old" style="display:inline">' + h(r.title || '(no title)') + '</span></li>'); });
    if (!c.retitled.length && !c.newSlides.length && !c.goneSlides.length) out.push('<li>No titles changed.</li>');
    out.push('</ul></div><div><h3 class="block">Issues</h3><ul class="compare-list">');
    c.fixed.slice(0, 12).forEach(function (it) { out.push('<li><span class="badge ok">Fixed</span> ' + h(it.message) + '</li>'); });
    c.added.slice(0, 12).forEach(function (it) { out.push('<li><span class="badge pen">New</span> ' + h(it.message) + '</li>'); });
    if (!c.fixed.length && !c.added.length) out.push('<li>The same issues as before.</li>');
    out.push('</ul></div></div><p><button type="button" class="btn btn-quiet" data-action="close-compare">Hide the comparison</button></p></div>');
    return out.join('');
  }

  // ---------------------------------------------------------------- events
  function setSetting(k, v) {
    state.settings[k] = v;
    state.settings = G.settingsFrom(state.settings);
    analyse();
    renderAll();
    autosave();
  }

  doc.addEventListener('click', function (e) {
    var t = e.target.closest('button, [data-action], #drop');
    if (!t) return;
    hideToast(); // it would sit over whatever this press opens
    var d = t.dataset || {};
    if (t.id === 'drop' && !e.target.closest('button')) { $('#fileInput').click(); return; }
    if (d.view) { switchView(d.view, { focus: true }); return; }
    if (d.tile) { switchView(d.tile, { focus: true }); return; }
    if (d.action) {
      if (d.action === 'use-own') { switchView('deck', { scroll: true }); setTimeout(function () { var dz = $('#drop'); if (dz) dz.focus({ preventScroll: true }); }, reduceMotion ? 0 : 450); return; }
      if (d.action === 'choose-file') { $('#fileInput').click(); return; }
      if (d.action === 'open-review') { $('#reviewInput').click(); return; }
      if (d.action === 'save-review') { saveReview(); return; }
      if (d.action === 'template') { doExport('template'); return; }
      if (d.action === 'compare') { $('#compareInput').click(); return; }
      if (d.action === 'close-compare') { state.compare = null; renderDeck(); return; }
      if (d.action === 'read-brief' || d.action === 'clear-brief') {
        var brief = d.action === 'clear-brief' ? '' : $('#briefBox').value;
        state.drafts.brief = null;
        setSetting('brief', brief);
        var blk = $('.brief-block');
        if (blk) { blk.scrollIntoView({ block: 'nearest' }); var hd = $('h2', blk); if (hd) { hd.tabIndex = -1; hd.focus({ preventScroll: true }); } }
        toast(d.action === 'clear-brief' ? 'Brief removed' : 'Checked against the brief', d.action === 'clear-brief' ? 'The questions are no longer checked.' : plural(state.analysis.brief.asks.length, 'question') + ' found. Gaps are on the Fix list too.');
        return;
      }
      if (d.action === 'resume') { var sr = storedReview(); if (sr) openReviewBytes(G.encodeUtf8(sr.raw), sr.name, sr.raw); return; }
      if (d.action === 'prior') { var pr = state.prior; if (pr) openReviewBytes(G.encodeUtf8(pr.raw), pr.name); return; }
      if (d.action === 'read-paste') {
        var txt = $('#pasteBox').value;
        try { setDeck(G.readAny(txt, 'pasted outline'), null, {}); toast('Outline read', plural(state.deck.slides.length, 'slide') + ' found. The other steps now show it.'); }
        catch (err) { showLoadError(err); }
        return;
      }
    }
    if (d.sample) { loadSample(d.sample); return; }
    if (d.set) { setSetting(d.set, d.val); return; }
    if (d.step) {
      var inp = $('#' + d.step);
      var v = (parseInt(inp.value, 10) || 0) + Number(d.by);
      setSetting(d.step, v);
      var again = $('#' + d.step); if (again) again.focus();
      return;
    }
    if (d.jump) { e.preventDefault(); var tgt = $('#' + d.jump); if (tgt) { tgt.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' }); var b1 = $('button:not([disabled])', tgt); if (b1) b1.focus({ preventScroll: true }); } return; }
    if (d.export) { doExport(d.export); return; }
    if (d.clock) {
      if (d.clock === 'clear') { state.rehearsals = []; renderRehearse(); autosave(); toast('Runs cleared', 'The plan is back to the estimate from your notes.'); return; }
      clockAction(d.clock); return;
    }
    if (d.rewrite) { openEditor(Number(d.rewrite), t); return; }
    if (d.gotoRewrite) { switchView('story'); openEditor(Number(d.gotoRewrite), null); var row = $('#trow-' + d.gotoRewrite); if (row) row.scrollIntoView({ block: 'center', behavior: reduceMotion ? 'auto' : 'smooth' }); return; }
    if (d.saveTitle) { saveTitle(Number(d.saveTitle)); return; }
    if (t.hasAttribute('data-cancel-title')) { cancelTitle(); return; }
    if (d.resetTitle) { delete state.newTitles[d.resetTitle]; delete state.drafts.titles[d.resetTitle]; state.editing = null; refreshAfterTitles(); focusRewrite(Number(d.resetTitle)); return; }
    if (d.pick) { var ta = $('#titleEdit'); ta.value = d.pick; ta.dispatchEvent(new Event('input', { bubbles: true })); ta.focus(); return; }
    if (d.insert) { var tb = $('#titleEdit'); var pos = tb.selectionStart || tb.value.length; tb.value = tb.value.slice(0, pos) + (pos && !/\s$/.test(tb.value.slice(0, pos)) ? ' ' : '') + d.insert + tb.value.slice(pos); tb.dispatchEvent(new Event('input', { bubbles: true })); tb.focus(); return; }
    if (d.slide) {
      state.slide = Number(d.slide); renderSlides();
      var cur = $('.slide-pick [aria-current="true"]');
      if (cur && cur.offsetParent) cur.scrollIntoView({ block: 'nearest' });
      if (d.nav) { cur = $('[data-nav="' + d.nav + '"]:not([disabled])') || $('[data-nav]:not([disabled])'); }
      if (cur) cur.focus({ preventScroll: true });
      return;
    }
    if (d.slideGoto) { state.slide = Number(d.slideGoto); renderSlides(); switchView('slides'); return; }
    if (d.mark) {
      var before = state.analysis.issues.filter(function (it) { return markOf(it.id) === 'open'; }).length;
      var m = state.marks[d.mark] || {};
      m.status = d.s;
      state.marks[d.mark] = m;
      state.recent[d.mark] = true;
      var after = state.analysis.issues.filter(function (it) { return markOf(it.id) === 'open'; }).length;
      if (before > 0 && after === 0) state.justCleared = true;
      var y = window.pageYOffset;
      renderFixes(); renderNav(); renderHero(); renderStory(); renderSlides(); renderNumbers();
      window.scrollTo(0, y);
      var again2 = $('[data-mark="' + cssEsc(d.mark) + '"][data-s="' + d.s + '"]');
      if (!again2) again2 = $('[data-mark="' + cssEsc(d.mark) + '"]');
      if (again2) again2.focus({ preventScroll: true });
      else { var list = $('.issues'); if (list) list.focus && list.focus(); }
      autosave();
      return;
    }
    if (d.noteAdd) {
      state.noting[d.noteAdd] = true;
      var y1 = window.pageYOffset;
      renderFixes(); window.scrollTo(0, y1);
      var ni = $('[data-note="' + cssEsc(d.noteAdd) + '"]'); if (ni) ni.focus({ preventScroll: true });
      return;
    }
    if (d.more) { var y0 = window.pageYOffset; state.fixLimit = (state.fixLimit || (isPhone() ? 8 : 60)) + 100; renderFixes(); window.scrollTo(0, y0); var mb = $('[data-more="fixes"]'); if (mb) mb.focus({ preventScroll: true }); return; }
    if (d.filter) { state.filters[d.filter] = d.val; state.recent = {}; state.fixLimit = 0; renderFixes(); var fb = $('[data-filter="' + d.filter + '"][data-val="' + d.val + '"]'); if (fb) fb.focus({ preventScroll: true }); return; }
  });

  function cssEsc(s) { return String(s).replace(/["\\]/g, '\\$&'); }

  function openEditor(n, btn) {
    state.editing = n;
    renderStory();
    var ed = $('#editor');
    if (ed && btn && btn.getBoundingClientRect) {
      var r = ed.getBoundingClientRect(), b = btn.getBoundingClientRect();
      ed.style.setProperty('--ox', Math.max(0, b.left + b.width / 2 - r.left) + 'px');
    }
    var ta = $('#titleEdit');
    if (ta) { ta.focus({ preventScroll: true }); ta.setSelectionRange(ta.value.length, ta.value.length); }
  }
  function focusRewrite(n) {
    var b = $('[data-rewrite="' + n + '"]'), row = $('#trow-' + n);
    if (b) b.focus({ preventScroll: true });
    // the editor has just closed above whatever was on screen: bring its row back into sight
    if (!row) return;
    var r = row.getBoundingClientRect(), bars = $('.topbar').offsetHeight + $('#sorter').offsetHeight;
    if (r.top < bars || r.bottom > window.innerHeight) row.scrollIntoView({ block: 'center', behavior: 'auto' });
  }
  function cancelTitle() { var n = state.editing; delete state.drafts.titles[n]; state.editing = null; renderStory(); focusRewrite(n); }

  function saveTitle(n) {
    var v = G.norm($('#titleEdit').value);
    var x = slideByN(n);
    if (!v || v === x.title) delete state.newTitles[n];
    else state.newTitles[n] = v;
    state.editing = null;
    delete state.drafts.titles[n];
    // a rewritten label that now makes a point closes its label issue
    state.analysis.issues.forEach(function (it) {
      if (it.slide === n && (it.check === 'label-title' || it.check === 'question-title' || it.check === 'missing-title' || it.check === 'long-title' || it.check === 'vague-title')) {
        if (state.newTitles[n] && G.looksLikePoint(state.newTitles[n])) state.marks[it.id] = { status: 'fixed', note: (state.marks[it.id] && state.marks[it.id].note) || 'Rewritten in Ghost deck' };
        else if (state.marks[it.id] && state.marks[it.id].note === 'Rewritten in Ghost deck') delete state.marks[it.id];
      }
    });
    refreshAfterTitles();
    focusRewrite(n);
    if (state.newTitles[n]) toast('Title for slide ' + n + ' updated', !G.looksLikePoint(state.newTitles[n]) ? 'It still reads as a label, so its issue stays open on the Fix list.' : 'It now appears in the read-across, the summary and the deck you can download from the Fix list.');
  }
  function refreshAfterTitles() {
    analyse();
    renderStory(); renderNav(); renderSlides(); renderNumbers(); renderRehearse(); renderFixes(); renderHero();
    autosave();
  }

  doc.addEventListener('toggle', function (e) {
    var t = e.target;
    if (t && t.id === 'lowFold') state.lowOpen = t.open;
    if (t && t.dataset && t.dataset.fold && t.isConnected) state.folds[t.dataset.fold] = t.open;
  }, true);

  doc.addEventListener('input', function (e) {
    var t = e.target;
    if (t.id === 'briefBox') { state.drafts.brief = t.value; return; }
    if (t.id === 'pasteBox') { state.drafts.paste = t.value; return; }
    if (t.id === 'titleEdit') { state.drafts.titles[state.editing] = t.value; $('#liveVerdict').innerHTML = liveVerdict(t.value, state.editing); return; }
    if (t.dataset && t.dataset.note) {
      var m = state.marks[t.dataset.note] || { status: 'open' };
      m.note = t.value;
      state.marks[t.dataset.note] = m;
      autosave();
    }
  });
  doc.addEventListener('change', function (e) {
    var t = e.target;
    if (t.id === 'minutes' || t.id === 'wpm') { setSetting(t.id, parseInt(t.value, 10)); return; }
    if (t.id === 'speakers' || t.id === 'speakers2') { setSetting('speakers', t.value); return; }
    if (t.id === 'appendix') { setSetting('appendixFrom', t.value === 'auto' || t.value === 'none' ? t.value : parseInt(t.value, 10)); return; }
    if (t.id === 'hiddenToo') { setSetting('includeHidden', t.checked); return; }
    if (t.id === 'slideSelect') { state.slide = Number(t.value); renderSlides(); var s2 = $('#slideSelect'); if (s2) s2.focus(); return; }
    if (t.dataset && t.dataset.filterSelect) { state.filters[t.dataset.filterSelect] = t.value; renderFixes(); var fs = $('[data-filter-select]'); if (fs) fs.focus(); return; }
    if (t.id === 'fileInput') { loadFile(t.files[0]); t.value = ''; return; }
    if (t.id === 'reviewInput') { var f = t.files[0]; t.value = ''; if (f) readFile(f, function (b) { openReviewBytes(b, f.name); }); return; }
    if (t.id === 'compareInput') { var f2 = t.files[0]; t.value = ''; if (f2) readFile(f2, function (b) { compareWith(b, f2.name); }); return; }
  });
  doc.addEventListener('keydown', function (e) {
    var t = e.target;
    if (t.id === 'drop' && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); $('#fileInput').click(); return; }
    if (t.id === 'titleEdit' && e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); saveTitle(state.editing); return; }
    if (t.id === 'titleEdit' && e.key === 'Escape') { cancelTitle(); return; }
    if (state.clock && state.view === 'rehearse' && !/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) {
      var map = { ' ': 'next', ArrowRight: 'next', PageDown: 'next', ArrowLeft: 'back', PageUp: 'back', p: 'pause', P: 'pause', Escape: 'finish' };
      if (map[e.key] && !(t.tagName === 'BUTTON' && e.key === ' ' && !t.dataset.clock)) { e.preventDefault(); clockAction(map[e.key]); return; }
    }
    if (t.classList && t.classList.contains('thumb') && (e.key === 'ArrowRight' || e.key === 'ArrowLeft' || e.key === 'Home' || e.key === 'End')) {
      var tabs = $all('.thumb'), i = tabs.indexOf(t);
      var j = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      e.preventDefault();
      switchView(tabs[j].getAttribute('data-view'), { scroll: false });
      tabs[j].focus();
    }
  });

  // drag and drop anywhere on the deck step
  var dragDepth = 0;
  doc.addEventListener('dragenter', function (e) { if (!hasFiles(e)) return; dragDepth++; var dz = $('#drop'); if (state.view !== 'deck') switchView('deck', { scroll: false }); if (dz) dz.classList.add('over'); e.preventDefault(); });
  doc.addEventListener('dragover', function (e) { if (hasFiles(e)) e.preventDefault(); });
  doc.addEventListener('dragleave', function () { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) { var dz = $('#drop'); if (dz) dz.classList.remove('over'); } });
  doc.addEventListener('drop', function (e) {
    if (!hasFiles(e)) return;
    e.preventDefault(); dragDepth = 0;
    var dz = $('#drop'); if (dz) dz.classList.remove('over');
    loadFile(e.dataTransfer.files[0]);
  });
  function hasFiles(e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0; }

  // ---------------------------------------------------------------- motion
  var io = null;
  // Blocks below the fold of the step on screen fade up as they scroll in. Only blocks marked
  // .await start hidden, so anything drawn again after a click (a mark, a filter, a rewrite)
  // shows at once instead of waiting for an animation that never comes.
  function canAnimate() { return !reduceMotion && 'IntersectionObserver' in window; }
  function observer() {
    if (!io) io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); } });
    }, { rootMargin: '0px 0px -8% 0px' });
    return io;
  }
  function observeReveals() {
    if (!canAnimate()) return;
    $all('.view:not([hidden]) .reveal:not(.in):not(.await)').forEach(function (el) {
      if (el.getBoundingClientRect().top >= window.innerHeight) { el.classList.add('await'); observer().observe(el); }
    });
  }
  // a step coming into view: what is on screen fades up now, the rest as it scrolls in
  function revealNow(view) {
    if (!canAnimate()) return;
    var now = [];
    $all('.reveal:not(.in)', view).forEach(function (el) {
      el.classList.add('await');
      if (el.getBoundingClientRect().top < window.innerHeight) now.push(el); else observer().observe(el);
    });
    if (now.length) { void view.offsetWidth; now.forEach(function (el) { el.classList.add('in'); }); }
  }

  // the lightbox flickers on once, when the page opens
  var hero = $('.hero');
  if (hero && !reduceMotion) { hero.classList.add('landing'); setTimeout(function () { hero.classList.remove('landing'); }, 900); }

  // the loupe follows the pointer or the keyboard over the slides and goes back to its rest after
  (function () {
    var el = $('#heroMounts');
    if (!el) return;
    function on(e) { var m = e.target.closest && e.target.closest('.mount'); if (m) moveLoupe(m); }
    el.addEventListener('mouseover', on);
    el.addEventListener('focusin', function (e) { if (e.target.matches(':focus-visible')) on(e); });
    el.addEventListener('mouseleave', parkLoupe);
    el.addEventListener('focusout', parkLoupe);
  })();

  // the shelf on the far wall drifts slower than the lightbox as the page scrolls
  (function () {
    var far = $('#far'), due = false;
    if (!far || reduceMotion) return;
    window.addEventListener('scroll', function () {
      if (due) return;
      due = true;
      window.requestAnimationFrame(function () { due = false; if (window.pageYOffset < 900) far.style.transform = 'translateY(' + (window.pageYOffset * 0.28).toFixed(1) + 'px)'; });
    }, { passive: true });
  })();

  // ---------------------------------------------------------------- start
  loadSample('v1');
  switchView('deck', { scroll: false });
})();
