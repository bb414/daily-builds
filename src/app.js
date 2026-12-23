/* What moved: the page. Everything here works on the model above (WM); nothing leaves the browser. */
(function () {
  'use strict';

  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.prototype.slice.call((el || document).querySelectorAll(s));
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const MINUS = '\u2212';
  const reduceMotion = (() => { try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return true; } })();
  if (!reduceMotion) document.documentElement.classList.add('motion');

  const store = {
    get(k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { window.localStorage.setItem(k, v); return true; } catch (e) { return false; } },
    del(k) { try { window.localStorage.removeItem(k); } catch (e) { /* storage unavailable */ } },
  };
  const AUTOSAVE = 'what-moved:last-review';

  const VIEWS = ['exports', 'moved', 'checks', 'forecast', 'pack'];
  const state = {
    project: null, r: null, view: 'moved', sample: true,
    owner: 'all', flow: null, group: 'owner', sev: 'all', checkOwner: 'all', showDone: true,
    agreeOpen: null, foldOpen: {}, mapOpen: {}, pasteOpen: false, lastError: '', showAll: {}, bSet: new Set(),
  };

  /* ------------------------------------------------------------ helpers */

  function r0() { return state.r || { pipelines: [] }; }
  function base() { return state.r && state.r.base ? state.r.base : 'GBP'; }
  function money(p) { return WM.money(p, base()); }
  /* A deal's value, with the amount in its own currency when that differs from the totals. */
  function dealValue(d) {
    const own = d.cur && d.cur !== base() && d.amount != null ? ' <span class="muted small">(' + esc(WM.money(WM.roundHalfUp(d.amount * 100), d.cur)) + ')</span>' : '';
    return esc(money(d.pence)) + own;
  }
  function signed(p) { return (p > 0 ? '+' : p < 0 ? MINUS : '') + WM.money(Math.abs(p), base()); }
  function fd(iso, y) { return WM.fmtDate(iso, y); }
  function longDate(iso) {
    if (!iso) return 'no date';
    const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    const p = iso.split('-');
    return WM.weekday(iso) + ' ' + (+p[2]) + ' ' + months[+p[1] - 1];
  }
  function localISO(ms) {
    const d = new Date(ms);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function today() { return localISO(Date.now()); }
  function plural(n, one, many) { return WM.plural(n, one, many); }
  function pct(x) { return WM.roundHalfUp(x * 100) + '%'; }
  function cov(x) { return (WM.roundHalfUp(x * 10) / 10).toFixed(1); }

  /* ------------------------------------------------------------ cells and their formulas */

  /* Every figure that can be selected carries its "formula": how the number was worked out,
     shown in the formula bar. Amounts are written the way a sheet writes them, without separators. */
  function amt(p) { const v = p / 100; return Number.isInteger(v) ? String(v) : v.toFixed(2); }
  function cell(key, f, note, focusable, v) {
    return ' data-cell="' + esc(key) + '" data-f="' + esc(f) + '"' + (note ? ' data-n="' + esc(note) + '"' : '') + (v ? ' data-v="' + esc(v) + '"' : '') + (focusable ? ' tabindex="0"' : '');
  }
  function crit(w) { return w.mode === 'all' ? 'any' : w.span; }
  function inWindowWords(w) { return w.mode === 'all' ? 'every open deal' : 'every open deal closing in ' + w.label + ' (' + w.span + ')'; }
  function sumifsOpen(r) { return '=SUMIFS(Amount, Status, "open", Close date, "' + crit(r.window) + '")'; }
  function flowFormula(r, f) {
    const list = r.cmp.pairs.filter(p => p.flow === f).map(p => Math.abs(p.delta)).sort((a, b) => b - a);
    return list.length && list.length <= 10 ? '=' + list.map(amt).join('+') : '=SUMIFS(Change, Flow, "' + WM.FLOW_LABEL[f] + '")';
  }
  function endFormula(r) {
    const b = r.cmp.bridge;
    return '=' + amt(b.start) + WM.FLOW_ORDER.filter(f => b[f]).map(f => (WM.FLOW_SIGN[f] > 0 ? '+' : '-') + amt(b[f])).join('');
  }
  function endNote(r) { return 'Start plus what came in, minus what left ' + r.window.label + (r.cmp.bridge.balanced ? '. It comes to this week’s figure exactly.' : '.'); }
  /* Conditional formatting: one fill per kind of move. */
  function cfOf(flow) { return { new: 'in', pulled: 'in', back: 'in', increased: 'in', pushed: 'pushed', won: 'won', lost: 'lost', gone: 'gone', decreased: 'gone' }[flow] || ''; }
  function cfCoverage(c) { return c == null ? 'won' : c < 1 ? 'lost' : c < 3 ? 'pushed' : 'won'; }

  /* The one thing to see first: the biggest change of the week, in a merged cell of its own. */
  const flowWords = (f, w) => ({
    pushed: /-12-31$/.test(w.end) ? 'pushed into next year' : 'pushed past ' + fd(w.end),
    won: 'won', lost: 'lost', gone: 'taken out of the export or re-dated', decreased: 'cut from deal values',
  })[f];
  function heroBig(f, value, r) {
    const n = plural(r.cmp.counts[f], 'deal'), v = MINUS + money(value);
    return '<div class="big-l">Biggest change since ' + esc(longDate(r.A.date)) + '</div>' +
      '<div class="big-c cf-' + cfOf(f) + '"' + cell('hero-out', flowFormula(r, f), n + ': ' + flowHelp(f, r) + ' The biggest change this week.', true, v) + '>' +
      '<span class="big-n' + (v.length > 10 ? ' long' : '') + '">' + esc(v) + '</span><span class="big-w">' + esc(flowWords(f, r.window)) + '<span>' + esc(n) + '</span></span></div>';
  }

  function heroCells(r) {
    $('#heroBig').hidden = true;
    if (!r || !r.ok) return '';
    const b = r.cmp.bridge, t = r.forecastB.total, w = r.window;
    const ws = /^(quarter|next-quarter)$/.test(w.mode) ? w.label.split(' ')[0] : w.mode === 'month' ? w.short : '';
    const cells = [];
    let big = '';
    if (r.A) {
      cells.push(['hero-start', 'Start, ' + fd(r.A.date, false), money(b.start), sumifsOpen(r), 'The ' + fd(r.A.date) + ' export: ' + inWindowWords(w) + '.', '']);
      const h = WM.headline(r);
      if (h.biggestOut) {
        const f = h.biggestOut.flow;
        big = heroBig(f, h.biggestOut.value, r);
      }
      cells.push(['hero-end', 'End, ' + fd(r.B.date, false), money(b.end), endFormula(r), endNote(r), '']);
    } else {
      cells.push(['hero-open', 'Open, ' + fd(r.B.date, false), money(b.end), sumifsOpen(r), 'The ' + fd(r.B.date) + ' export: ' + inWindowWords(w) + '.', '']);
    }
    if (t.target == null) cells.push(['hero-won', 'Won' + (ws ? ' in ' + ws : ''), money(t.won), '=SUMIFS(Amount, Status, "won", Close date, "' + crit(w) + '")', plural(t.wonCount, 'deal') + ' won' + (w.mode === 'all' ? '' : ' with a close date in ' + w.label) + '.', '']);
    if (t.target != null) {
      cells.push(['hero-gap', 'Left to target', money(t.gap), '=MAX(0, ' + amt(t.targetPence) + '-' + amt(t.won) + ')', 'The ' + money(t.targetPence) + ' target for ' + w.label + ', minus what is already won.', '']);
      cells.push(['hero-cov', 'Coverage', t.coverage == null ? 'met' : cov(t.coverage) + '×', t.coverage == null ? '=IF(' + amt(t.gap) + '=0, "met")' : '=' + amt(t.open) + '/' + amt(t.gap),
        'Open deals in ' + w.label + ' divided by what is left to target. Under 1 means even winning every one would miss.', cfCoverage(t.coverage)]);
    }
    $('#heroBig').innerHTML = big;
    $('#heroBig').hidden = !big;
    return cells.map(c => '<div class="kc-col"><dt>' + esc(c[1]) + '</dt><dd class="kc-v' + (c[5] ? ' cf-' + c[5] : '') + '"' + cell(c[0], c[3], c[4], true, c[2]) + '>' + esc(c[2]) + '</dd></div>').join('');
  }

  let toastTimer = null;
  function toast(title, body, undo) {
    const t = $('#toast');
    t.innerHTML = '<strong>' + esc(title) + '</strong>' + (body ? '<span>' + esc(body) + '</span>' : '') + (undo ? '<button type="button" class="link">Undo</button>' : '');
    if (undo) $('.link', t).addEventListener('click', () => { t.classList.remove('show'); undo(); });
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), undo ? 12000 : 5200);
  }

  function download(name, text, type) {
    try {
      const blob = text instanceof Blob ? text : new Blob([text], { type: type || 'text/csv;charset=utf-8' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = name;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
      return true;
    } catch (e) {
      toast('Could not download', 'This browser blocked the download. Try opening the app in its own tab.');
      return false;
    }
  }
  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    } catch (e) { /* fall back below */ }
    const ta = document.createElement('textarea');
    ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.left = '-9999px';
    document.body.appendChild(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  }
  function fileStem() {
    const r = state.r;
    return 'what-moved-' + (r && r.B && r.B.date ? r.B.date : today());
  }

  /* ------------------------------------------------------------ project */

  function sampleProject() {
    return { files: SAMPLE.files.map(f => ({ name: f.name, text: f.text })), settings: {}, review: {}, agreed: JSON.parse(JSON.stringify(SAMPLE.agreed || {})) };
  }
  function recompute() {
    try {
      state.r = WM.analyse(state.project);
      state.lastError = '';
      const p = state.project, r = state.r;
      if (r.ok && r.B && r.B.date) {
        if (p.reviewDate && p.reviewDate !== r.B.date && p.review && Object.keys(p.review).length) {
          p.review = {};
          state.rolledOver = p.reviewDate;
        }
        p.reviewDate = r.B.date;
      }
    } catch (e) {
      state.r = { ok: false, warnings: ['Something in these files could not be read: ' + e.message], tables: [] };
      state.lastError = e.message;
    }
    state.bSet = state.r && state.r.ok ? new Set(state.r.B.deals) : new Set();
    saveLocal();
  }
  /* A copy in this browser, written a moment after the last change so typing and ticking stay quick. */
  let saveTimer = null;
  function saveLocal() {
    if (state.sample) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => store.set(AUTOSAVE, WM.projectJSON(state.project)), 700);
  }
  /* Long lists show their first rows, biggest first, with a button for the rest. */
  let CAP = 40;
  /* On a phone only the group that matters most starts open; the rest are one tap away. */
  function phone() { return window.innerWidth <= 640; }
  function foldAttr(key, main) {
    const open = key in state.foldOpen ? state.foldOpen[key] : main || !phone();
    return ' data-fold="' + esc(key) + '"' + (open ? ' open' : '');
  }
  /* A fold that starts open or shut as told, and then stays as the person left it. */
  function keepFold(key, start) {
    const open = key in state.foldOpen ? state.foldOpen[key] : start;
    return ' data-fold="' + esc(key) + '"' + (open ? ' open' : '');
  }
  /* On a phone a long table sits behind one line that says what is in it. */
  function tuck(key, title, note, html) {
    return phone() ? '<details class="fold"' + keepFold(key, false) + '><summary><h3>' + esc(title) + '</h3><span class="muted">' + esc(note) + '</span></summary><div class="fold-body">' + html + '</div></details>' : html;
  }
  function capped(list, key) { return state.showAll[key] || list.length <= CAP ? list : list.slice(0, CAP); }
  function moreButton(list, key, what) {
    return !state.showAll[key] && list.length > CAP ? '<button type="button" class="btn small ghost more" data-act="show-all" data-key="' + esc(key) + '">Show all ' + list.length + ' ' + esc(what) + '</button>' : '';
  }
  function setProject(p, isSample) {
    state.project = p;
    state.sample = !!isSample;
    state.owner = 'all'; state.flow = null; state.checkOwner = 'all'; state.agreeOpen = null; state.mapOpen = {}; state.foldOpen = {};
    recompute();
  }

  /* ------------------------------------------------------------ reading files */

  async function inflateRaw(bytes) {
    if (typeof DecompressionStream === 'undefined') throw new Error('This browser cannot open .xlsx files. Save the sheet as CSV and add that instead.');
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }
  async function decodeText(file) {
    const buf = new Uint8Array(await file.arrayBuffer());
    let text = new TextDecoder('utf-8').decode(buf);
    if (text.indexOf('\ufffd') >= 0) {
      try { text = new TextDecoder('windows-1252').decode(buf); } catch (e) { /* keep utf-8 */ }
    }
    if (buf[0] === 0xff && buf[1] === 0xfe) text = new TextDecoder('utf-16le').decode(buf);
    return text;
  }
  async function readFiles(list) {
    const files = Array.prototype.slice.call(list || []);
    if (!files.length) return;
    const added = [], problems = [];
    let projectLoaded = false, ratesApplied = 0;
    const size = files.reduce((t, f) => t + f.size, 0);
    if (size > 1500000) {
      toast('Reading ' + plural(files.length, 'file'), Math.round(size / 1048576) + ' MB: this takes a moment for exports this size.');
      await new Promise(res => setTimeout(res, 40));
    }
    for (const f of files) {
      const lower = f.name.toLowerCase();
      try {
        if (f.size > 40 * 1024 * 1024) { problems.push(f.name + ' is over 40 MB; export fewer columns or a shorter date range.'); continue; }
        if (/\.(xlsx|xlsm)$/.test(lower)) {
          const sheets = await WM.readXlsx(new Uint8Array(await f.arrayBuffer()), inflateRaw);
          if (!sheets.length) { problems.push(f.name + ' has no sheets with anything in them.'); continue; }
          sheets.forEach(s => added.push({ name: sheets.length > 1 ? f.name.replace(/\.xlsx?m?$/i, '') + ' (' + s.name + ').xlsx' : f.name, rows: s.rows, lastModified: localISO(f.lastModified) }));
        } else if (/\.xls$/.test(lower)) {
          problems.push(f.name + ' is an old .xls file. Open it in Excel or Sheets and save it as .xlsx or CSV.');
        } else if (/\.(json|whatmoved)$/.test(lower)) {
          const text = await decodeText(f);
          const rates = WM.readRatesFile(text);
          if (rates) { ratesApplied = applyRates(rates); continue; }
          const p = WM.readProject(text);
          setProject(p, false);
          projectLoaded = true;
        } else {
          const text = await decodeText(f);
          if (!text.trim()) { problems.push(f.name + ' is empty.'); continue; }
          const already = (state.sample ? [] : state.project.files).concat(added).some(x => x.name === f.name && x.text === text);
          if (already) { problems.push(f.name + ' is already loaded, so it was not added again.'); continue; }
          added.push({ name: f.name, text, lastModified: localISO(f.lastModified) });
        }
      } catch (e) {
        problems.push(f.name + ': ' + e.message);
      }
    }
    if (added.length) {
      if (state.sample) setProject({ files: added, settings: {}, review: {}, agreed: {} }, false);
      else { state.project.files = state.project.files.concat(added); recompute(); }
    } else if (ratesApplied) recompute();
    afterLoad(added.length, projectLoaded, problems, ratesApplied);
  }
  /* Put back a project that was swapped for the sample, or a file that was taken out. */
  function undoTo(project, was) {
    return () => { setProject(project, false); state.loadProblems = []; show(was); };
  }
  function applyRates(rates) {
    const s = state.project.settings;
    const current = state.r && state.r.stages ? state.r.stages : [];
    const byKey = {};
    rates.forEach(x => { byKey[WM.normKey(x.name)] = x; });
    let n = 0;
    s.stages = current.map(st => {
      const hit = byKey[WM.normKey(st.name)];
      if (hit && st.kind === 'open') n++;
      return { name: st.name, kind: st.kind, prob: hit && st.kind === 'open' ? hit.prob : st.prob };
    });
    return n;
  }
  function sameDay(r) { return !!(r && r.ok && r.A && r.A.date && r.A.date === r.B.date); }
  function afterLoad(nAdded, projectLoaded, problems, ratesApplied) {
    const r = state.r;
    state.loadProblems = problems;
    // What the files just added turned out to be: targets, a deals export, or neither.
    const fresh = nAdded && r && r.tables ? r.tables.slice(-nAdded) : [];
    const unread = fresh.filter(t => t.kind !== 'targets' && !(t.deals && t.deals.length));
    if (!sameDay(r)) window.scrollTo(0, 0);
    const onlyTargets = fresh.length > 0 && fresh.every(t => t.kind === 'targets');
    if (projectLoaded) { toast('Review opened', 'Your saved files, settings and notes are back.'); show(r && r.ok && r.A ? 'moved' : 'exports'); }
    else if (ratesApplied) { toast('Stage probabilities updated', ratesApplied + ' stages now use the win rates from your history.'); show('forecast'); }
    else if (nAdded && unread.length === fresh.length && fresh.length) {
      toast('No deals found in ' + (unread.length === 1 ? unread[0].name : 'those files'), 'Check it is a deals export, or pick its columns under Files read.');
      show('exports');
    } else if (onlyTargets) {
      toast('Targets read', 'For ' + plural(Object.keys(fresh[fresh.length - 1].targets).filter(k => k !== '_team').length, 'person', 'people') + (r.ok ? '. The forecast now shows the gap.' : '. Now add a deals export.'));
      show(r.ok ? 'forecast' : 'exports');
    } else if (nAdded && sameDay(r)) {
      toast('Check the dates', 'Two exports are both dated ' + fd(r.B.date) + '. Set the day each was taken.');
      show('exports');
      const d = $('#view-exports .is-from [data-file-date]');
      if (d) d.scrollIntoView({ block: 'center', behavior: reduceMotion ? 'auto' : 'smooth' });
    } else if (nAdded) {
      const snaps = r && r.ok ? r.snapshots.length : 0;
      if (snaps >= 2) { toast('Exports read', plural(snaps, 'export') + ' compared: ' + fd(r.A.date) + ' to ' + fd(r.B.date) + '.'); show('moved'); }
      else { toast('One export read', 'Add last week’s export as well to see what moved.'); show('exports'); }
    } else {
      if (problems.length) toast(problems.length === 1 ? 'Nothing was added' : plural(problems.length, 'file') + ' not added', problems[0]);
      show('exports');
    }
  }

  /* ------------------------------------------------------------ render shell */

  /* The sheet's frozen rows (formula bar and column letters) stay at the top, so a view opens just under them. */
  function frozenHeight() { const f = $('#frozen'); return f ? f.getBoundingClientRect().height : 0; }
  function show(view, focus) {
    if (VIEWS.indexOf(view) < 0) view = 'moved';
    state.view = view;
    render();
    if (focus) {
      const el = $('#view-' + view);
      const top = $('.hero').hidden ? 0 : $('#views').getBoundingClientRect().top + window.pageYOffset - (phone() ? 0 : frozenHeight());
      window.scrollTo({ top: Math.max(0, top), behavior: reduceMotion ? 'auto' : 'smooth' });
      const h = el.querySelector('h2');
      if (h) { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); }
    }
  }

  /* Every change redraws the sheet, so the control in use is found again afterwards and keeps the focus. */
  const FOCUSABLE = 'button, input, select, textarea, summary, a[href], [tabindex="0"]';
  function markOf(el) {
    return el.tagName + Array.prototype.filter.call(el.attributes, a => /^(data-|name$|id$)/.test(a.name) && !/^data-(f|n|v)$/.test(a.name)).map(a => a.name + '=' + a.value).join('|') + (el.tagName === 'SUMMARY' ? el.parentNode.getAttribute('data-fold') : '');
  }
  function shownFocusables(el) { return $$(FOCUSABLE, el).filter(x => !x.disabled && x.getClientRects().length); }
  /* While a field is being left, the redraw waits until the click or Tab that left it has finished. */
  let leaving = false, pressing = false, due = false;
  function render() {
    if (leaving) { due = true; setTimeout(flush, pressing ? 700 : 0); return; }
    draw();
  }
  function flush() { if (due) draw(); }
  document.addEventListener('pointerdown', e => { pressing = !!(e.target.closest && e.target.closest('button, summary, a, label, .bridge .row')); }, true);
  ['pointerup', 'pointercancel'].forEach(ev => document.addEventListener(ev, () => { if (pressing) setTimeout(() => { pressing = false; flush(); }, 0); }, true));

  function draw() {
    due = false;
    const view = $('#view-' + state.view), act = document.activeElement;
    const inside = act && view.contains(act) && !view.hidden;
    const mark = inside ? markOf(act) : '';
    const place = inside ? shownFocusables(view).indexOf(act) : -1;
    const twin = inside ? $$(act.tagName, view).filter(x => markOf(x) === mark).indexOf(act) : -1;
    paint();
    if (!inside || view.contains(document.activeElement)) return;
    const back = $$(act.tagName, view).filter(x => markOf(x) === mark && x.getClientRects().length)[Math.max(0, twin)] || (place >= 0 ? shownFocusables(view)[place] : null);
    if (back) back.focus({ preventScroll: true });
  }
  function paint() {
    const r = state.r;
    renderChrome();
    // The week's headline belongs to the first sheet; the others start with their own figures.
    $('.hero').hidden = state.view !== 'moved' && !!(r && r.ok);
    VIEWS.forEach(v => {
      const el = $('#view-' + v);
      const on = v === state.view;
      el.hidden = !on;
      $('#tab-' + v).setAttribute('aria-selected', on ? 'true' : 'false');
      $('#tab-' + v).tabIndex = on ? 0 : -1;
    });
    const el = $('#view-' + state.view);
    const fn = { exports: viewExports, moved: viewMoved, checks: viewChecks, forecast: viewForecast, pack: viewPack }[state.view];
    el.innerHTML = r && r.ok || state.view === 'exports' ? fn(r) : viewNothing();
    afterRender(el);
    sheetAfterRender();
  }

  function viewNothing() {
    return '<header><h2>Nothing to review yet</h2><p class="lede">Add this week’s and last week’s exports on the Exports step to see what moved.</p></header>' +
      '<button type="button" class="btn primary big" data-act="go" data-view="exports">Go to Exports</button>';
  }

  function heroSentence(r) {
    if (!r || !r.ok) return 'Add this week’s and last week’s CRM exports to see what moved in your pipeline.';
    const w = r.window, b = r.cmp.bridge, f = r.forecastB.total;
    if (!r.A) {
      return 'One export read: <strong>' + esc(money(b.end)) + '</strong> open across ' + esc(plural(r.forecastB.total.openCount, 'deal')) + ' closing in ' + esc(w.label) + '. Add last week’s export to see what moved.';
    }
    const h = WM.headline(r);
    const out = h.biggestOut;
    const words = out ? flowWords(out.flow, w) : '';
    const short = /^(quarter|next-quarter)$/.test(w.mode) ? w.label.split(' ')[0] : w.mode === 'month' ? w.short : w.mode === 'all' ? 'open' : w.mode === 'custom' ? '' : w.label;
    const noun = state.sample ? 'the sample team’s ' + (short ? short + ' ' : '') + 'pipeline'
      : w.mode === 'all' ? 'the open pipeline' : short ? short + '’s pipeline' : 'the pipeline in this window';
    const cls = out ? 't-' + (out.flow === 'decreased' ? 'gone' : out.flow) : '';
    let s = 'Since ' + esc(longDate(r.A.date)) + ', ';
    if (out) s += '<strong class="' + cls + '">' + esc(money(out.value)) + '</strong> of ' + esc(noun) + ' was <strong class="' + cls + '">' + esc(words) + '</strong>';
    else s += 'nothing left ' + esc(noun);
    if (f.target != null && f.gap > 0) {
      const c = f.coverage;
      if (c < 1) s += ', and the deals still open cover only <strong>' + pct(c) + '</strong> of the <strong>' + esc(money(f.gap)) + '</strong> left to target.';
      else s += ', and the deals still open cover the <strong>' + esc(money(f.gap)) + '</strong> left to target ' + (+cov(c) < 2 ? 'only ' : '') + '<strong>' + cov(c) + ' times</strong>.';
    } else if (f.target != null) s += ', and target is already met: <strong>' + esc(money(f.won)) + '</strong> won.';
    else s += ', leaving <strong>' + esc(money(b.end)) + '</strong> open.';
    return s;
  }

  function renderChrome() {
    const r = state.r;
    const ctx = $('#barContext');
    if (state.sample) ctx.textContent = 'Northlight Training (invented sample), ' + (r && r.A ? fd(r.A.date, false) + ' to ' + fd(r.B.date) : '');
    else if (r && r.ok) ctx.textContent = 'Your exports' + (r.A ? ', ' + fd(r.A.date, false) + ' to ' + fd(r.B.date) : ', ' + fd(r.B.date)) + ' · ' + r.window.label;
    else ctx.textContent = 'No exports yet';
    $('#heroLede').innerHTML = heroSentence(r);
    $('#heroCells').innerHTML = heroCells(r);
    $('#heroNote').textContent = state.sample
      ? 'The sample company, people and deals are invented. Your own exports are read on this page and never leave your device.'
      : 'Reading your own exports. They stay on this device: nothing is uploaded, and the review is saved only where you save it.';
    const sub = {};
    if (r && r.ok) {
      const nSnap = r.snapshots.length;
      sub.exports = plural(nSnap, 'export') + ', ' + plural(r.B.deals.length, 'deal');
      const h = WM.headline(r);
      sub.moved = h && h.biggestOut ? money(h.biggestOut.value) + ' ' + ({ pushed: 'pushed out', won: 'won', lost: 'lost', gone: 'gone', decreased: 'cut' })[h.biggestOut.flow] : (r.A ? 'Nothing left' : 'Needs last week');
      const open = openIssues().length;
      const openDeals = new Set(openIssues().map(i => i.key)).size;
      sub.checks = open ? plural(open, 'check') + ' on ' + plural(openDeals, 'deal') : 'All dealt with';
      const t = r.forecastB.total;
      sub.forecast = t.target != null ? (t.gap > 0 ? money(t.gap) + ' to go' : 'Target met') + ', ' + money(t.bestForecast) + ' best case' : money(t.weightedForecast) + ' weighted';
      const people = r.owners.filter(o => o !== 'No owner');
      const sent = people.filter(o => noteSent(o)).length;
      sub.pack = sent ? sent + ' of ' + plural(people.length, 'note') + ' prepared' : plural(people.length, 'person', 'people') + ' to brief';
    } else {
      sub.exports = 'Add your files'; sub.moved = sub.checks = sub.forecast = sub.pack = 'Waiting for exports';
    }
    $$('[data-sub]').forEach(el => { el.textContent = sub[el.getAttribute('data-sub')] || ''; });
    const warn = r && r.warnings && r.warnings.length;
    const t1 = $('#tab-exports .step-t');
    t1.innerHTML = 'Exports' + (warn ? '<span class="dot" title="Something to check"></span>' : '');
  }

  function noteSent(o) {
    const s = (state.project.settings || {}).notesSent || {};
    return state.r && state.r.B && s[o] === state.r.B.date;
  }
  function markSent(o) {
    const st = state.project.settings;
    st.notesSent = Object.assign({}, st.notesSent, { [o]: state.r.B.date });
    saveLocal();
    render();
  }
  function openIssues() {
    const r = state.r;
    if (!r || !r.ok) return [];
    const rev = state.project.review || {};
    return r.issues.filter(i => !rev[i.id]);
  }

  /* ------------------------------------------------------------ 1. exports */

  function viewExports(r) {
    const p = state.project;
    const parts = [];
    parts.push('<header class="enter"><h2>Bring in your exports</h2><p class="lede">Drop this week’s deals export and last week’s here. Any CRM or spreadsheet layout works: columns are recognised from their names, and anything that cannot be read is listed with the reason.</p></header>');
    if (state.loadProblems && state.loadProblems.length) parts.push('<ul class="warnings" role="alert">' + state.loadProblems.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>');
    if (r && r.tables && r.tables.length && r.warnings && r.warnings.length) parts.push('<ul class="warnings">' + r.warnings.map(w => '<li>' + esc(w) + '</li>').join('') + '</ul>');
    parts.push(
      '<div class="drop enter" id="drop" style="--d:40ms">' +
      '<svg class="drop-icon" viewBox="0 0 64 64" aria-hidden="true"><rect x="8" y="20" width="48" height="38" rx="2" fill="#fff" stroke="#8a939f" stroke-width="2"/><path d="M8 30h48M8 40h48M8 49h48M24 20v38M40 20v38" stroke="#c9ced5" stroke-width="1.5"/><rect x="24" y="30" width="16" height="10" fill="#e8ebfb" stroke="#3346b8" stroke-width="2.5"/><path d="M32 4v20M24 16l8 8 8-8" stroke="#3346b8" stroke-width="4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
      '<h3>Drop CRM exports here</h3>' +
      '<p>CSV, TSV or Excel (.xlsx) from HubSpot, Salesforce, Pipedrive, Zoho, Dynamics or a tracker sheet. Add as many weeks as you have; a targets file too, if you keep one.</p>' +
      '<div class="drop-actions"><button type="button" class="btn primary" data-act="pick-files">Choose files</button>' +
      '<button type="button" class="btn" data-act="paste-toggle" aria-expanded="' + (state.pasteOpen ? 'true' : 'false') + '">Paste a table</button>' +
      '<button type="button" class="btn ghost" data-act="template">Download a template</button>' +
      (state.sample ? '' : '<button type="button" class="btn ghost" data-act="load-sample">Back to the sample</button>') + '</div>' +
      '</div>');
    if (state.pasteOpen) {
      parts.push('<div class="paste unfold"><label class="field" for="pasteBox">Paste rows copied from a spreadsheet or CRM list view, with the header row</label>' +
        '<textarea id="pasteBox" placeholder="Deal name&#9;Stage&#9;Amount&#9;Close date&#10;Example Ltd - licence&#9;Proposal&#9;12,500&#9;19/12/2026"></textarea>' +
        '<div class="drop-actions"><label class="field">Taken on <input type="date" id="pasteDate" value="' + today() + '"></label><button type="button" class="btn primary" data-act="paste-load">Read the pasted table</button></div></div>');
    }
    if (!r || !r.tables || !r.tables.length) {
      parts.push('<p class="empty-state section">No files yet. Export your open deals (and deals closed recently) each week; save one file per week with the date in the name, like <span class="mono">deals-2026-12-07.csv</span>, and the dates are picked up for you.</p>');
      return parts.join('');
    }
    parts.push('<section class="section"><div class="section-head"><h3>Files read</h3>' + (r.ok && r.A ? '<p class="muted">Comparing <strong>' + esc(fd(r.A.date)) + '</strong> with <strong>' + esc(fd(r.B.date)) + '</strong></p>' : '') + '</div>');
    const main = [], earlier = [];
    r.tables.forEach((t, i) => {
      const isFrom = r.ok && r.A && r.A.name === t.name, isTo = r.ok && r.B && r.B.name === t.name;
      (t.kind === 'snapshot' && t.deals.length && !isFrom && !isTo && !state.mapOpen[i] ? earlier : main).push(i);
    });
    const fileRow = i => {
      const t = r.tables[i], f = p.files[i];
      const isFrom = r.ok && r.A && r.A.name === t.name, isTo = r.ok && r.B && r.B.name === t.name;
      const cls = t.kind === 'targets' ? 'targets' : t.kind !== 'snapshot' || !t.deals.length ? 'bad' : isTo ? 'is-to' : isFrom ? 'is-from' : '';
      let meta = '';
      if (t.kind === 'targets') meta = 'Targets for ' + plural(Object.keys(t.targets).length, 'person', 'people');
      else if (t.kind === 'snapshot') {
        meta = esc(t.layout) + ' · <span class="num">' + t.deals.length + '</span> deals' + (t.skipped.length ? ' · <span class="num">' + t.skipped.length + '</span> rows skipped' : '') +
          ' · dated ' + (t.date ? esc(fd(t.date)) + ' <span class="muted">(' + esc(t.dateSource) + ')</span>' : '<strong class="t-lost">no date found</strong>');
        if (t.missing && t.missing.length) meta += '<br><strong class="t-pushed">No column found for ' + esc(t.missing.join(', ')) + '.</strong> Pick it under Columns.';
      } else meta = 'Nothing to read in this file.';
      const role = isTo ? '<span class="pill-role">This week</span>' : isFrom ? '<span class="pill-role">Last week</span>' : '';
      return ('<li class="file rise ' + cls + '" style="--d:' + (i * 40) + 'ms"><div><div class="file-name">' + role + esc(t.name) + '</div><div class="file-meta">' + meta + '</div></div>' +
        '<div class="file-tools">' +
        (t.kind === 'snapshot' ? '<label class="field"><span class="sr">Date this export was taken</span><input type="date" value="' + esc(t.date || '') + '" data-file-date="' + i + '" aria-label="Date ' + esc(t.name) + ' was taken"></label>' +
          '<button type="button" class="btn small" data-act="map-toggle" data-i="' + i + '" aria-expanded="' + (state.mapOpen[i] ? 'true' : 'false') + '">Columns</button>' : '') +
        '<button type="button" class="btn small ghost" data-act="remove-file" data-i="' + i + '" aria-label="Remove ' + esc(t.name) + '">Remove</button></div>' +
        (state.mapOpen[i] && t.kind === 'snapshot' ? '<div class="file-detail unfold">' + mappingPanel(t, f, i) + '</div>' : '') +
        '</li>');
    };
    parts.push('<ul class="files">' + main.map(fileRow).join('') + '</ul>');
    if (earlier.length) {
      const ds = earlier.map(i => r.tables[i].date).filter(Boolean).sort();
      parts.push('<details class="fold"' + keepFold('earlier', false) + ' style="margin-top:12px"><summary><h3>' + plural(earlier.length, 'earlier export') + '</h3><span class="muted">' + (ds.length ? (ds[0] === ds[ds.length - 1] ? esc(fd(ds[0])) : esc(fd(ds[0], false)) + ' to ' + esc(fd(ds[ds.length - 1]))) + ', ' : '') + 'used for history: pushes, time in stage and week by week</span></summary><div class="fold-body"><ul class="files">' + earlier.map(fileRow).join('') + '</ul></div></details>');
    }
    if (r.ok && r.snapshots.length >= 2) {
      const opts = sel => r.snapshots.filter(s => s.date).map(s => '<option value="' + esc(s.name) + '"' + (s.name === sel ? ' selected' : '') + '>' + esc(fd(s.date) + ' · ' + s.name) + '</option>').join('');
      parts.push('<div class="pick-pair"><label class="field">Last week (compare from)<select data-set="from">' + opts(r.A ? r.A.name : '') + '</select></label>' +
        '<label class="field">This week (compare to)<select data-set="to">' + opts(r.B.name) + '</select></label></div>');
    }
    parts.push('</section>');
    if (r.ok) {
      parts.push('<section class="section">');
      if (r.pipelines && r.pipelines.length > 1) parts.push(foldPipelines(r));
      parts.push(foldPeople(r));
      parts.push(foldStages(r));
      parts.push(foldTargets(r));
      parts.push(foldSettings(r));
      parts.push('</section>');
    }
    return parts.join('');
  }

  function mappingPanel(t, f, i) {
    const opts = (field) => {
      const cur = t.mapping[field];
      return '<option value="">(none)</option>' + t.headers.map((h, k) => h ? '<option value="' + esc(h) + '"' + (cur === k ? ' selected' : '') + '>' + esc(h) + '</option>' : '').join('');
    };
    const need = ['name', 'stage', 'amount', 'close'];
    const fields = WM.FIELD_ORDER.filter(x => x !== 'modified');
    let html = '<p class="help">Each box shows the column used for that part of a deal. Pick a different column if a guess is wrong. The four outlined in yellow matter most.</p><div class="map-grid">';
    fields.forEach(field => {
      html += '<label class="' + (need.indexOf(field) >= 0 && t.mapping[field] == null ? 'need' : '') + '">' + esc(WM.FIELD_LABEL[field]) + '<select data-map="' + i + '" data-field="' + field + '">' + opts(field) + '</select></label>';
    });
    html += '<label>Dates are written<select data-file-order="' + i + '"><option value="dmy"' + (t.order === 'dmy' ? ' selected' : '') + '>Day first (UK, 07/12/2026)</option><option value="mdy"' + (t.order === 'mdy' ? ' selected' : '') + '>Month first (US, 12/07/2026)</option></select></label>';
    html += '</div>';
    if (t.notes && t.notes.length) html += '<ul class="skipped">' + t.notes.map(n => '<li>' + esc(n) + '</li>').join('') + '</ul>';
    if (t.skipped && t.skipped.length) {
      html += '<h4 class="section" style="margin-top:16px">Rows skipped</h4><ul class="skipped">' + t.skipped.slice(0, 30).map(s => '<li>Row ' + s.line + ': ' + esc(s.reason) + (s.text ? ' <span class="muted">(' + esc(s.text) + ')</span>' : '') + '</li>').join('') +
        (t.skipped.length > 30 ? '<li>and ' + (t.skipped.length - 30) + ' more</li>' : '') + '</ul>';
    }
    const bad = t.deals.filter(d => d.problems && d.problems.length);
    if (bad.length) html += '<h4 style="margin-top:16px">Values that could not be read</h4><ul class="skipped">' + bad.slice(0, 20).map(d => '<li>Row ' + d.line + ' (' + esc(d.name) + '): ' + esc(d.problems.join('; ')) + '</li>').join('') + '</ul>';
    return html;
  }

  function foldPipelines(r) {
    const on = r.pipelines.filter(x => x.on).length;
    const latest = r.tables.find(t => t.name === r.B.name) || { deals: [] };
    const now = {};
    latest.deals.forEach(d => { if (d.pipeline) now[d.pipeline] = (now[d.pipeline] || 0) + 1; });
    return '<details class="fold"' + keepFold('pipelines', false) + '><summary><h3>Pipelines</h3><span class="muted">' + (on === r.pipelines.length ? 'All ' + r.pipelines.length + ' included' : on + ' of ' + r.pipelines.length + ' included') + '</span></summary><div class="fold-body">' +
      '<p class="help">Your export holds more than one pipeline. Leave out any that are reviewed separately, such as renewals. Deals with no pipeline written are always included.</p><div class="chips" role="group" aria-label="Pipelines to include">' +
      r.pipelines.map(x => '<label class="chip check"><input type="checkbox" data-pipeline="' + esc(x.name) + '"' + (x.on ? ' checked' : '') + '> ' + esc(x.name) + ' <span class="muted small">' + plural(now[x.name] || 0, 'deal') + ' this week</span></label>').join('') + '</div></div></details>';
  }

  function foldPeople(r) {
    const raw = new Map();
    for (const s of r.snapshots) for (const d of s.deals) if (d.owner && !raw.has(d.owner)) raw.set(d.owner, d.ownerName);
    const names = [...new Set(raw.values())].sort();
    const merged = [...raw.entries()].filter(([k, v]) => k !== v);
    const s = state.project.settings;
    let html = '<details class="fold"' + keepFold('people', !!(r.merges && r.merges.length)) + '><summary><h3>People</h3><span class="muted">' + plural(names.length, 'person', 'people') + (merged.length ? ', ' + plural(merged.length, 'name') + ' read as someone else' : '') + '</span></summary><div class="fold-body">';
    html += '<p class="help">CRMs and spreadsheets write names differently (P Natarajan, Priya N, priya.natarajan@...). Names that can only be one person are joined up; pick a name below to join any others.</p>';
    if (r.merges && r.merges.length) html += '<ul class="other-list">' + r.merges.map(m => '<li>' + esc(m.from) + ' is read as <strong>' + esc(m.to) + '</strong> <span class="muted small">(' + esc(m.how) + ')</span> <button type="button" class="link small" data-act="keep-owner" data-name="' + esc(m.from) + '">Keep separate</button></li>').join('') + '</ul>';
    if ((s.ownerKeep || []).length) html += '<p class="help">Kept separate: ' + s.ownerKeep.map(esc).join(', ') + ' <button type="button" class="link small" data-act="unkeep-owners">Undo</button></p>';
    html += '<div class="target-grid">' + [...raw.keys()].sort().map(k => '<label><span>' + esc(k) + '</span><select data-alias="' + esc(k) + '" aria-label="Who ' + esc(k) + ' is"><option value="">' + esc(raw.get(k) === k ? 'Their own name' : raw.get(k)) + '</option>' +
      names.filter(n => n !== raw.get(k)).map(n => '<option' + ((s.ownerAliases || {})[k] === n ? ' selected' : '') + '>' + esc(n) + '</option>').join('') + '</select></label>').join('') + '</div></div></details>';
    return html;
  }

  function foldStages(r) {
    const src = { crm: 'from the CRM’s own probabilities', template: 'the usual figure for this stage name', wording: 'guessed from the wording', spread: 'spread evenly' };
    const guessed = r.stages.some(s => s.kind === 'open' && (s.probSource === 'wording' || s.probSource === 'spread'));
    let html = '<details class="fold"' + keepFold('stages', guessed && !state.sample && !phone()) + '><summary><h3>Stages</h3><span class="muted">' + plural(r.stages.length, 'stage') + ' found' + (guessed ? '; some order and chances guessed from the wording, so check them' : '') + '</span></summary><div class="fold-body">';
    html += '<p class="help">Order matters for spotting deals that went backwards; the chance of winning feeds the weighted forecast and the commit and best case split. Won and lost stages close a deal.</p>';
    html += '<div class="tbl-wrap"><table class="tbl stack stage-tbl"><thead><tr><th scope="col">Stage</th><th scope="col">Means</th><th scope="col">Chance of winning</th><th scope="col">Where the chance came from</th><th scope="col"><span class="sr">Move</span></th></tr></thead><tbody>';
    r.stages.forEach((s, i) => {
      html += '<tr><td data-l="Stage">' + esc(s.name) + '</td><td data-l="Means"><select data-stage-kind="' + i + '" aria-label="What ' + esc(s.name) + ' means"><option value="open"' + (s.kind === 'open' ? ' selected' : '') + '>Still open</option><option value="won"' + (s.kind === 'won' ? ' selected' : '') + '>Won</option><option value="lost"' + (s.kind === 'lost' ? ' selected' : '') + '>Lost</option></select></td>' +
        '<td data-l="Chance of winning">' + (s.kind === 'open' ? '<input type="number" min="0" max="100" step="5" value="' + WM.roundHalfUp(s.prob * 100) + '" data-stage-prob="' + i + '" aria-label="Chance of winning at ' + esc(s.name) + ', percent"> %' : '<span class="muted">' + (s.kind === 'won' ? '100%' : '0%') + '</span>') + '</td>' +
        '<td class="muted small" data-l="Where it came from">' + (s.kind === 'open' ? esc(src[s.probSource] || '') : '') + '</td>' +
        '<td class="order-btns" data-l="Move"><button type="button" class="btn small ghost" data-act="stage-up" data-i="' + i + '" aria-label="Move ' + esc(s.name) + ' earlier"' + (i === 0 ? ' disabled' : '') + '>↑</button> <button type="button" class="btn small ghost" data-act="stage-down" data-i="' + i + '" aria-label="Move ' + esc(s.name) + ' later"' + (i === r.stages.length - 1 ? ' disabled' : '') + '>↓</button></td></tr>';
    });
    html += '</tbody></table></div><p class="help">Have a year of weekly exports? The Python companion works out each stage’s real win rate from your history and writes a file you can drop here.</p></div></details>';
    return html;
  }

  function foldTargets(r) {
    const owners = r.owners.filter(o => o !== 'No owner');
    const t = r.targets || {};
    const set = Object.keys(t).filter(k => k !== '_team').length;
    let html = '<details class="fold"' + keepFold('targets', false) + '><summary><h3>Targets</h3><span class="muted">' + (set ? plural(set, 'target') + ' set for ' + esc(r.window.label) : 'none set yet: add them for the gap and coverage') + '</span></summary><div class="fold-body">';
    html += '<p class="help">Each person’s target for ' + esc(r.window.label) + ', in ' + esc(r.base) + '. Leave blank to skip. A targets file (Owner, Target) dropped with the exports fills these in.</p><div class="target-grid">';
    owners.forEach(o => {
      const v = t[o];
      html += '<label><span>' + esc(o) + '</span><input type="text" inputmode="decimal" value="' + (v == null ? '' : esc(String(v))) + '" data-target="' + esc(o) + '" aria-label="Target for ' + esc(o) + '"></label>';
    });
    html += '<label><span><strong>Whole team</strong> <span class="muted small">(if different from the sum)</span></span><input type="text" inputmode="decimal" value="' + (t._team == null ? '' : esc(String(t._team))) + '" data-target="_team" aria-label="Target for the whole team"></label>';
    html += '</div></div></details>';
    return html;
  }

  function foldSettings(r) {
    const s = Object.assign(WM.defaultSettings(), state.project.settings);
    const w = s.window || { mode: 'quarter' };
    const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    let html = '<details class="fold"' + keepFold('window', false) + '><summary><h3>Window, currency and checks</h3><span class="muted">' + esc(r.window.label) + ' (' + esc(r.window.span) + '), ' + esc(r.base) + (r.currencies.length ? ', also ' + esc(r.currencies.join(', ')) : '') + '</span></summary><div class="fold-body"><div class="settings-grid">';
    html += '<label class="field">Pipeline window<select data-set="window.mode">' + [['quarter', 'This quarter'], ['next-quarter', 'Next quarter'], ['month', 'This month'], ['half', 'This half year'], ['year', 'This financial year'], ['all', 'All open deals'], ['custom', 'Dates I choose']]
      .map(x => '<option value="' + x[0] + '"' + (w.mode === x[0] ? ' selected' : '') + '>' + x[1] + '</option>').join('') + '</select></label>';
    if (w.mode === 'custom') html += '<label class="field">From<input type="date" data-set="window.start" value="' + esc(w.start || r.window.start) + '"></label><label class="field">To<input type="date" data-set="window.end" value="' + esc(w.end || r.window.end) + '"></label>';
    html += '<label class="field">Financial year starts in<select data-set="fyStart">' + months.map((m, i) => '<option value="' + (i + 1) + '"' + (s.fyStart === i + 1 ? ' selected' : '') + '>' + m + '</option>').join('') + '</select></label>';
    const curs = ['GBP', 'EUR', 'USD', 'SGD', 'AUD', 'CAD', 'CHF', 'CZK', 'PLN', 'HKD', 'NZD', 'JPY'];
    if (curs.indexOf(r.base) < 0) curs.unshift(r.base);
    html += '<label class="field">Show totals in<select data-set="base">' + curs.map(c => '<option' + (c === r.base ? ' selected' : '') + '>' + c + '</option>').join('') + '</select></label>';
    r.currencies.forEach(c => {
      const v = (s.rates || {})[c];
      html += '<label class="field">1 ' + esc(c) + ' in ' + esc(r.base) + '<input type="text" inputmode="decimal" data-rate="' + esc(c) + '" value="' + (v == null ? '' : esc(String(v))) + '" placeholder="rate needed"></label>';
    });
    html += '<label class="field">Gone quiet after (days with no activity)<input type="number" min="1" max="365" data-set="staleDays" value="' + s.staleDays + '"></label>';
    html += '<label class="field">Stuck after (days in one stage)<input type="number" min="1" max="730" data-set="stuckDays" value="' + s.stuckDays + '"></label>';
    html += '<label class="field">Commit from (chance of winning)<input type="number" min="0" max="100" step="5" data-set="commitAt" value="' + WM.roundHalfUp(s.commitAt * 100) + '"></label>';
    html += '<label class="field">Best case from<input type="number" min="0" max="100" step="5" data-set="bestAt" value="' + WM.roundHalfUp(s.bestAt * 100) + '"></label>';
    html += '</div>' + (r.currencies.length ? '<p class="help">Deals in another currency stay out of the totals until you give a rate. Rates are not looked up for you, so use the one your finance team reports with.</p>' : '') + '</div></details>';
    return html;
  }

  /* ------------------------------------------------------------ 2. what moved */

  /* Chart colours, matching the conditional formatting fills in the stylesheet. */
  const COL = { in: '#4f86d9', pushed: '#e0ad00', won: '#2f9a57', lost: '#d24848', gone: '#9aa2ac', total: '#8792a2', end: '#3346b8', ink: '#1d2126',
    pushedInk: '#6b5200', wonInk: '#1d7340', lostInk: '#b42828', commit: '#3346b8', best: '#7383d6', pipeline: '#8a939f' };
  const FLOW_COLOUR = { start: COL.total, end: COL.end, new: COL.in, pulled: COL.in, back: COL.in, increased: COL.in, decreased: COL.gone, pushed: COL.pushed, won: COL.won, lost: COL.lost, gone: COL.gone };
  function chartWidth() { return Math.min(($('#views').clientWidth || 900) - 34, 980); }

  function bridgeRows(r) {
    const b = r.cmp.bridge, c = r.cmp.counts;
    const rows = [{ flow: 'start', label: 'Start, ' + fd(r.A.date, false), value: b.start, total: true }];
    WM.FLOW_ORDER.forEach(f => { if (b[f]) rows.push({ flow: f, label: WM.FLOW_LABEL[f], value: b[f], sign: WM.FLOW_SIGN[f], count: c[f] }); });
    rows.push({ flow: 'end', label: 'End, ' + fd(r.B.date, false), value: b.end, total: true });
    return rows;
  }

  function bridgeSVG(r, width) {
    const rows = bridgeRows(r);
    const W = Math.max(300, Math.floor(width));
    const narrow = W < 560;
    const labelW = narrow ? 104 : 168, valW = narrow ? 92 : 132, rowH = narrow ? 44 : 38, top = 4;
    const x0 = labelW + 6, x1 = W - valW - 8;
    let level = 0, peak = 0;
    rows.forEach(row => {
      if (row.total) { level = row.value; peak = Math.max(peak, level); return; }
      level += row.sign * row.value; peak = Math.max(peak, level);
    });
    const sc = v => x0 + (x1 - x0) * (peak ? v / peak : 0);
    const H = top + rows.length * rowH + 6;
    let svg = '<svg class="bridge" viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="group" aria-label="How the ' + esc(r.window.label) + ' pipeline moved from ' + esc(money(r.cmp.bridge.start)) + ' to ' + esc(money(r.cmp.bridge.end)) + '">';
    svg += '<line class="axis" x1="' + x0 + '" x2="' + x0 + '" y1="' + top + '" y2="' + (H - 6) + '"/>';
    level = 0;
    rows.forEach((row, i) => {
      const y = top + i * rowH, bh = rowH - 14, by = y + 7;
      let a, z;
      if (row.total) { a = 0; z = row.value; level = row.value; }
      else if (row.sign > 0) { a = level; z = level + row.value; level = z; }
      else { a = level - row.value; z = level; level = a; }
      const sel = state.flow === row.flow;
      const name = row.label + (row.count ? ', ' + plural(row.count, 'deal') : '') + ': ' + (row.total ? money(row.value) : (row.sign > 0 ? '+' : MINUS) + money(row.value));
      const v = row.total ? money(row.value) : (row.sign > 0 ? '+' : MINUS) + money(row.value);
      const formula = row.flow === 'start' ? cell('bridge-start', sumifsOpen(r), 'The ' + fd(r.A.date) + ' export: ' + inWindowWords(r.window) + '.', false, v)
        : row.flow === 'end' ? cell('bridge-end', endFormula(r), endNote(r), false, v)
        : cell('bridge-' + row.flow, flowFormula(r, row.flow), plural(row.count, 'deal') + ': ' + flowHelp(row.flow, r), false, v);
      svg += '<g class="row' + (sel ? ' sel' : '') + '" tabindex="0" role="button" aria-pressed="' + (sel ? 'true' : 'false') + '" data-flow="' + row.flow + '" aria-label="' + esc(name) + (row.total ? '' : '. Show these deals') + '"' + formula + '>';
      svg += '<rect class="hit" x="0" y="' + y + '" width="' + W + '" height="' + rowH + '" fill="transparent"/>';
      svg += '<text class="lbl" x="6" y="' + (y + (row.count ? rowH / 2 - 1 : rowH / 2 + 5)) + '">' + esc(row.label) + '</text>';
      if (row.count) svg += '<text class="cnt" x="6" y="' + (y + rowH / 2 + 14) + '">' + esc(plural(row.count, 'deal')) + '</text>';
      const xa = sc(a), xz = sc(z);
      const fill = FLOW_COLOUR[row.flow];
      svg += '<rect x="' + xa.toFixed(1) + '" y="' + by + '" width="' + Math.max(2, xz - xa).toFixed(1) + '" height="' + bh + '" fill="' + fill + '"' + (row.flow === 'gone' ? ' fill-opacity=".7"' : '') + '/>';
      if (i < rows.length - 1) {
        const lx = sc(level);
        svg += '<line class="link" x1="' + lx.toFixed(1) + '" y1="' + (by + bh) + '" x2="' + lx.toFixed(1) + '" y2="' + (by + rowH) + '"/>';
      }
      svg += '<rect class="selbox" x="1" y="' + (y + 1) + '" width="' + (W - 2) + '" height="' + (rowH - 2) + '"/>';
      svg += '<text class="val" x="' + (W - 6) + '" y="' + (y + rowH / 2 + 5) + '" text-anchor="end"' + (row.flow === 'pushed' ? ' fill="' + COL.pushedInk + '"' : row.flow === 'lost' ? ' fill="' + COL.lostInk + '"' : row.flow === 'won' ? ' fill="' + COL.wonInk + '"' : '') + '>' + esc(v) + '</text>';
      svg += '</g>';
    });
    return svg + '</svg>';
  }

  function ownerChips(owners, current, attr) {
    return '<div class="chips" role="group" aria-label="Show one person">' + ['all'].concat(owners).map(o =>
      '<button type="button" class="chip" data-' + attr + '="' + esc(o) + '" aria-pressed="' + (current === o ? 'true' : 'false') + '">' + esc(o === 'all' ? 'Everyone' : o) + '</button>').join('') + '</div>';
  }

  function moveRow(p, r, animate) {
    const a = p.a, b = p.b, d = b || a;
    const showDelta = ['increased', 'decreased'].indexOf(p.flow) >= 0;
    let what = esc(p.text);
    if (showDelta) what = 'Value ' + (p.delta > 0 ? 'up' : 'down') + ' from ' + esc(money(a.pence)) + ' to ' + esc(money(b.pence));
    if (p.flow === 'lost') what = 'Lost' + (b.close ? ' on ' + esc(fd(b.close)) : '') + (b.lossReason ? '. Reason given: ' + esc(b.lossReason) : '. No reason recorded');
    const stage = a && b && a.stageName !== b.stageName ? esc(a.stageName) + '<span class="arrow">→</span>' + esc(b.stageName) : esc(d.stageName);
    const ag0 = (state.project.agreed || {})[d.key];
    const ag = ag0 && (!ag0.on || ag0.on === r.B.date) ? ag0 : null;
    let html = '<li class="move' + (animate ? ' rise' : '') + '" data-key="' + esc(d.key) + '"><div><div class="move-name">' + esc(d.name) + '</div><div class="move-sub">' + esc(d.ownerName) + ' · ' + stage + (d.close && ['pushed', 'pulled', 'won', 'lost'].indexOf(p.flow) < 0 ? ' · closes ' + esc(fd(d.close)) : '') + (p.how && p.how !== 'id' ? ' · <span title="Matched to last week’s row by its name">matched by ' + esc(p.how) + '</span>' : '') + '</div></div>' +
      '<div class="move-val cf-' + cfOf(p.flow) + '"' + (p.delta ? cell('move-' + d.key, p.ain && p.bin ? '=' + amt(b.pence) + '-' + amt(a.pence) : p.ain ? '=-' + amt(a.pence) : '=' + amt(b.pence),
        (p.text ? p.text + '. ' : '') + 'Change to the ' + r.window.label + ' pipeline: ' + signed(p.delta) + '.', false, signed(p.delta)) : '') + '><span class="num">' + dealValue(d) + '</span><span class="num delta">' + (p.delta ? esc(windowShort(r)) + ' ' + esc(signed(p.delta)) : '') + '</span></div>' +
      '<div class="move-what">' + what + '</div>';
    if (ag) html += '<div class="move-what agreed-note">Agreed in review: ' + esc(agreedText(ag)) + '</div>';
    if (b && b.status === 'open') html += '<div class="move-actions"><button type="button" class="link small" data-act="agree-open" data-key="' + esc(d.key) + '" aria-expanded="' + (state.agreeOpen === d.key ? 'true' : 'false') + '">' + (ag ? 'Change what was agreed' : 'Agree a change') + '</button></div>';
    if (b && state.agreeOpen === d.key) html += agreeForm(b, r);
    return html + '</li>';
  }

  function windowShort(r) { return /^(quarter|next-quarter)$/.test(r.window.mode) ? r.window.label.split(' ')[0] + ':' : 'Window:'; }
  function agreedText(ag) {
    const bits = [];
    if (ag.close) bits.push('close ' + fd(ag.close));
    if (ag.stage) bits.push('stage ' + ag.stage);
    if (ag.amount != null && ag.amount !== '') bits.push('amount ' + ag.amount);
    if (ag.nextStep) bits.push('next step "' + ag.nextStep + '"');
    if (ag.note) bits.push(ag.note);
    return bits.join(', ') || 'noted';
  }

  function agreeForm(d, r) {
    const old = (state.project.agreed || {})[d.key];
    const ag = old && (!old.on || old.on === r.B.date) ? old : {};
    const k = esc(d.key);
    return '<form class="agree unfold" data-agree="' + k + '"><p class="help" style="margin:0 0 10px">What did you agree for this deal? It goes into the CRM update file on the Review pack step, using your export’s own column names.</p><div class="agree-grid">' +
      '<label>New close date<input type="date" name="close" value="' + esc(ag.close || '') + '"></label>' +
      '<label>New stage<select name="stage"><option value="">(no change)</option>' + r.stages.map(s => '<option' + (ag.stage === s.name ? ' selected' : '') + '>' + esc(s.name) + '</option>').join('') + '</select></label>' +
 '<label>New amount' + (d.cur && d.cur !== base() ? ' (' + esc(d.cur) + ')' : '') + '<input type="text" inputmode="decimal" name="amount" value="' + esc(ag.amount == null ? '' : ag.amount) + '" placeholder="' + esc(d.amount == null ? '' : String(d.amount)) + '"></label>' +
      '<label class="wide">Next step<input type="text" name="nextStep" value="' + esc(ag.nextStep || '') + '" placeholder="' + esc(d.nextStep || 'What happens next, and when') + '"></label>' +
      '<label class="wide">Note<input type="text" name="note" value="' + esc(ag.note || '') + '"></label></div>' +
      '<div class="move-actions"><button type="submit" class="btn primary small">Save</button><button type="button" class="btn small ghost" data-act="agree-close">Cancel</button>' + (ag.on ? '<button type="button" class="btn small ghost" data-act="agree-clear" data-key="' + k + '">Remove</button>' : '') + '</div></form>';
  }

  function viewMoved(r) {
    const parts = [];
    if (!r.A) {
      return '<header><h2>What moved</h2><p class="lede">Only one export so far (' + esc(fd(r.B.date)) + '). Add last week’s export on the Exports step to see what came in, what slipped and what closed.</p></header><button type="button" class="btn primary big" data-act="go" data-view="exports">Add last week’s export</button>';
    }
    const h = WM.headline(r);
    if (sameDay(r)) parts.push('<ul class="warnings"><li>Both exports are dated ' + esc(fd(r.B.date)) + ', so this may be the wrong way round. <button type="button" class="link" data-act="go" data-view="exports">Set the dates</button></li></ul>');
    parts.push('<header class="enter moved-head"><h2>Where it went</h2><p class="lede">' + esc(h.text) + '</p><p class="help">Open deals closing in ' + esc(r.window.label) + ' (' + esc(r.window.span) + '). Press a bar to see its deals.</p></header>');
    parts.push('<figure class="chart enter" style="--d:60ms"><figcaption class="chart-t">' + esc(r.window.label) + ' pipeline, ' + esc(fd(r.A.date, false)) + ' to ' + esc(fd(r.B.date, false)) + '</figcaption><div class="bridge-wrap" id="bridgeWrap">' + bridgeSVG(r, chartWidth()) + '</div></figure>');
    const owners = r.owners;
    parts.push('<section class="section enter" style="--d:120ms"><div class="section-head"><h3>' + (state.flow && state.flow !== 'start' && state.flow !== 'end' ? esc(WM.FLOW_LABEL[state.flow]) + ' deals' : 'Every deal that moved') + '</h3>' +
      (state.flow ? '<button type="button" class="link" data-act="flow-clear">Show every kind of change</button>' : '') + '</div>');
    parts.push(ownerChips(owners, state.owner, 'owner'));
    let any = false;
    const flows = state.flow && WM.FLOW_ORDER.indexOf(state.flow) >= 0 ? [state.flow] : WM.FLOW_ORDER;
    flows.forEach(f => {
      const list = r.cmp.pairs.filter(p => p.flow === f && (state.owner === 'all' || p.owner === state.owner))
        .sort((x, y) => Math.abs(y.delta) - Math.abs(x.delta));
      if (!list.length) return;
      any = true;
      const sum = list.reduce((s, p) => s + Math.abs(p.delta), 0);
      CAP = phone() && !state.flow ? 4 : 40;   // on a phone the biggest few; pressing a bar lists them all
      parts.push('<details class="flow-group f-' + f + '"' + (state.flow ? ' open' : foldAttr('flow-' + f, h.biggestOut && h.biggestOut.flow === f)) + '><summary class="flow-head"><span class="tag ' + f + '">' + esc(WM.FLOW_LABEL[f]) + '</span><h3>' + esc(plural(list.length, 'deal')) + ', ' + (WM.FLOW_SIGN[f] > 0 ? '+' : MINUS) + esc(money(sum)) + '</h3><span class="muted small">' + esc(flowHelp(f, r)) + '</span></summary><ul class="moves">' +
        capped(list, 'flow:' + f + ':' + state.owner).map((p, k) => moveRow(p, r, k < 12)).join('') + '</ul>' + moreButton(list, 'flow:' + f + ':' + state.owner, WM.FLOW_LABEL[f].toLowerCase() + ' deals') + '</details>');
      CAP = 40;
    });
    if (!any) parts.push('<p class="empty-state">Nothing ' + (state.owner === 'all' ? '' : 'for ' + esc(state.owner) + ' ') + 'moved in ' + esc(r.window.label) + ' between these two exports.</p>');
    parts.push('</section>');
    parts.push(otherChanges(r));
    if (r.weekly && r.weekly.weeks.length >= 2) {
      parts.push('<section class="section enter" style="--d:200ms"><div class="section-head"><h3>Week by week</h3><p class="muted">' + plural(r.weekly.weeks.length, 'week') + ' of exports, same window</p></div>' +
        '<p class="help">Each row is one week: what left ' + esc(r.window.label) + ' to the left of the line, what came in to the right, and the pipeline left at the end of the week.</p>' +
        '<div id="weeksWrap">' + weeksSVG(r, chartWidth()) + '</div>' +
        '<ul class="legend"><li><i style="background:' + COL.pushed + '"></i>Pushed out</li><li><i style="background:' + COL.won + '"></i>Won</li><li><i style="background:' + COL.lost + '"></i>Lost</li><li><i style="background:' + COL.gone + '"></i>Gone or cut</li><li><i style="background:' + COL.in + '"></i>New, pulled in or added</li></ul></section>');
    }
    return parts.join('');
  }

  function weeksSVG(r, width) {
    const weeks = r.weekly.weeks;
    const W = Math.max(300, Math.floor(width));
    const narrow = W < 560;
    const labelW = narrow ? 62 : 96, endW = narrow ? 76 : 110, rowH = 34;
    const outs = ['pushed', 'won', 'lost', 'gone', 'decreased'], ins = ['new', 'pulled', 'back', 'increased'];
    const sumOf = (b, ks) => ks.reduce((t, k) => t + b[k], 0);
    const maxOut = Math.max(1, ...weeks.map(w => sumOf(w.bridge, outs))), maxIn = Math.max(1, ...weeks.map(w => sumOf(w.bridge, ins)));
    const span = W - labelW - endW - 16;
    const outW = span * maxOut / (maxOut + maxIn), cx = labelW + 8 + outW;
    const sc = v => span * v / (maxOut + maxIn);
    const col = { pushed: COL.pushed, won: COL.won, lost: COL.lost, gone: COL.gone, decreased: COL.gone };
    const H = weeks.length * rowH + 22;
    let svg = '<svg class="fc-chart" viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="' + esc('Pipeline that left and joined ' + r.window.label + ' in each of the last ' + weeks.length + ' weeks') + '">';
    svg += '<text class="val" x="' + (cx - 6).toFixed(1) + '" y="12" text-anchor="end">' + (narrow ? 'out' : 'left the window') + '</text><text class="val" x="' + (cx + 6).toFixed(1) + '" y="12">' + (narrow ? 'in' : 'came in') + '</text><text class="val" x="' + (W - 4) + '" y="12" text-anchor="end">' + (narrow ? 'left open' : 'pipeline after') + '</text>';
    weeks.forEach((w, i) => {
      const y = 20 + i * rowH, bh = 18, by = y + 8;
      svg += '<g><title>' + esc('Week to ' + fd(w.to) + ': ' + outs.filter(k => w.bridge[k]).map(k => WM.FLOW_LABEL[k] + ' ' + money(w.bridge[k])).concat(ins.filter(k => w.bridge[k]).map(k => WM.FLOW_LABEL[k] + ' ' + money(w.bridge[k]))).join(', ')) + '</title>';
      svg += '<text class="lbl" x="0" y="' + (by + 14) + '">' + esc((narrow ? '' : 'to ') + fd(w.to, false)) + '</text>';
      let x = cx;
      outs.forEach(k => { const v = sc(w.bridge[k]); if (v <= 0) return; x -= v; svg += '<rect x="' + x.toFixed(1) + '" y="' + by + '" width="' + v.toFixed(1) + '" height="' + bh + '" fill="' + col[k] + '"' + (k === 'decreased' || k === 'gone' ? ' fill-opacity=".6"' : '') + '/>'; });
      const vin = sc(sumOf(w.bridge, ins));
      if (vin > 0) svg += '<rect x="' + cx.toFixed(1) + '" y="' + by + '" width="' + vin.toFixed(1) + '" height="' + bh + '" fill="' + COL.in + '"/>';
      svg += '<text class="val" x="' + (W - 4) + '" y="' + (by + 14) + '" text-anchor="end">' + esc(money(w.bridge.end)) + '</text></g>';
    });
    svg += '<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="18" y2="' + (H - 2) + '" stroke="' + COL.ink + '" stroke-width="1.5"/>';
    return svg + '</svg>';
  }

  function flowHelp(f, r) {
    return {
      new: 'Not in last week’s export, closing in ' + r.window.label + '.',
      pulled: 'Close date brought into ' + r.window.label + ' from later.',
      back: 'Reopened, or given a close date inside the window.',
      increased: 'Still in the window, worth more than last week.',
      decreased: 'Still in the window, worth less than last week.',
      pushed: 'Close date moved past ' + fd(r.window.end) + '.',
      won: 'Closed as won since last week.',
      lost: 'Closed as lost since last week.',
      gone: 'Missing from this week’s export, or re-dated before the window.',
    }[f];
  }

  function otherChanges(r) {
    const c = r.cmp;
    const own = p => state.owner === 'all' || p.owner === state.owner;
    const items = [];
    c.slips.filter(s => !s.p.ain && !s.p.bin && own(s.p)).forEach(s => items.push({ v: s.p.b.pence, html: '<strong>' + esc(s.p.b.name) + '</strong> (' + esc(s.p.owner) + ', ' + esc(money(s.p.b.pence)) + '): close date pushed ' + s.days + ' days, from ' + esc(fd(s.p.a.close)) + ' to ' + esc(fd(s.p.b.close)) + '.' }));
    c.pulls.filter(s => !s.p.ain && !s.p.bin && own(s.p)).forEach(s => items.push({ v: s.p.b.pence, html: '<strong>' + esc(s.p.b.name) + '</strong> (' + esc(s.p.owner) + '): close date brought forward ' + s.days + ' days, to ' + esc(fd(s.p.b.close)) + '.' }));
    c.stageMoves.filter(s => own(s.p)).forEach(s => items.push({ v: s.p.b.pence, html: '<strong>' + esc(s.p.b.name) + '</strong> (' + esc(s.p.owner) + '): ' + (s.steps > 0 ? 'moved on' : 'moved back') + ' from ' + esc(s.p.a.stageName) + ' to ' + esc(s.p.b.stageName) + '.' }));
    c.won.filter(p => !p.ain && own(p)).forEach(p => items.push({ v: p.b.pence, html: '<strong class="t-won">Won</strong> outside the window: <strong>' + esc(p.b.name) + '</strong> (' + esc(p.owner) + ', ' + esc(money(p.b.pence)) + ').' }));
    c.lost.filter(p => !p.ain && own(p)).forEach(p => items.push({ v: p.b.pence, html: '<strong class="t-lost">Lost</strong> outside the window: <strong>' + esc(p.b.name) + '</strong> (' + esc(p.owner) + ', ' + esc(money(p.b.pence)) + ')' + (p.b.lossReason ? ': ' + esc(p.b.lossReason) : '') + '.' }));
    c.created.filter(p => !p.bin && own(p)).forEach(p => items.push({ v: p.b.pence, html: '<strong>New</strong> for later: <strong>' + esc(p.b.name) + '</strong> (' + esc(p.owner) + ', ' + esc(money(p.b.pence)) + ', closing ' + esc(fd(p.b.close)) + ').' }));
    c.ownerChanges.filter(own).forEach(p => items.push({ v: p.b.pence, html: '<strong>' + esc(p.b.name) + '</strong> changed owner from ' + esc(p.a.ownerName) + ' to ' + esc(p.b.ownerName) + '.' }));
    c.pairs.filter(p => p.a && p.b && p.a.name !== p.b.name && own(p)).forEach(p => items.push({ v: p.b.pence, html: '<strong>' + esc(p.b.name) + '</strong> (' + esc(p.owner) + ') was called ' + esc(p.a.name) + ' last week' + (p.how === 'id' ? '' : ' (matched by ' + esc(p.how) + ')') + '.' }));
    if (!items.length) return '';
    items.sort((x, y) => y.v - x.v);
    return '<section class="section enter" style="--d:160ms"><details class="fold"' + keepFold('other', false) + '><summary><h3>Other changes this week</h3><span class="muted">' + plural(items.length, 'change') + ' that did not move the ' + esc(r.window.label) + ' total: later deals, stage moves, renames and owner changes</span></summary><div class="fold-body"><ul class="other-list">' +
      capped(items, 'other').map(x => '<li>' + x.html + '</li>').join('') + '</ul>' + moreButton(items, 'other', 'changes') + '</div></details></section>';
  }

  /* ------------------------------------------------------------ 3. deal checks */

  function viewChecks(r) {
    const rev = state.project.review || {};
    const all = r.issues;
    const dealt = all.filter(i => rev[i.id]).length;
    const parts = [];
    if (state.rolledOver) parts.push('<ul class="warnings"><li>A newer export is in, so the ticks from the ' + esc(fd(state.rolledOver)) + ' review were cleared. What was agreed then is checked against this export instead.</li></ul>');
    const high = all.filter(i => i.severity === 'high' && !rev[i.id]).length;
    parts.push('<header class="enter"><h2>Deal checks</h2><p class="lede">' + (all.length ? '<strong>' + plural(all.length, 'thing') + '</strong> in the ' + esc(fd(r.B.date)) + ' export ' + (all.length === 1 ? 'needs' : 'need') + ' a word with ' + (new Set(all.map(i => i.owner)).size === 1 ? 'its owner' : 'their owners') + (high ? ', <strong class="t-lost">' + high + ' of them urgent</strong>' : '') + '. Each one comes with the question to ask.' : 'Nothing to chase: every open deal has a date, an amount, recent activity and a next step.') + '</p></header>');
    if (!all.length) return parts.join('');
    parts.push('<div class="progress enter" style="--d:50ms"><div class="progress-bar" role="progressbar" aria-label="Checks dealt with" aria-valuemin="0" aria-valuemax="' + all.length + '" aria-valuenow="' + dealt + '"><span style="width:' + (100 * dealt / all.length).toFixed(1) + '%"></span></div><p class="num" style="margin:0">' + dealt + ' of ' + all.length + ' dealt with</p></div>');
    const owners = [...new Set(all.map(i => i.owner))].sort();
    parts.push('<div class="filters enter" style="--d:80ms"><label class="field">Group by<select data-set-ui="group"><option value="owner"' + (state.group === 'owner' ? ' selected' : '') + '>Owner</option><option value="check"' + (state.group === 'check' ? ' selected' : '') + '>Kind of check</option></select></label>' +
      '<label class="field">Show<select data-set-ui="sev"><option value="all"' + (state.sev === 'all' ? ' selected' : '') + '>Every check</option><option value="high"' + (state.sev === 'high' ? ' selected' : '') + '>Urgent only</option><option value="open"' + (state.sev === 'open' ? ' selected' : '') + '>Not dealt with yet</option></select></label></div>');
    parts.push(ownerChips(owners, state.checkOwner, 'check-owner'));
    const list = all.filter(i => (state.checkOwner === 'all' || i.owner === state.checkOwner) && (state.sev !== 'high' || i.severity === 'high') && (state.sev !== 'open' || !rev[i.id]));
    if (!list.length) { parts.push('<p class="empty-state">Nothing matches. Show every check to see the rest.</p>'); return parts.join(''); }
    const groups = new Map();
    list.forEach(i => { const g = state.group === 'owner' ? i.owner : i.title; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(i); });
    const keys = [...groups.keys()].sort((a, b) => groups.get(b).filter(i => i.severity === 'high').length - groups.get(a).filter(i => i.severity === 'high').length || groups.get(b).length - groups.get(a).length || (a < b ? -1 : 1));
    let shown = 0;
    keys.forEach(g => {
      const items = groups.get(g);
      const open = items.filter(i => !rev[i.id]).length;
      // Within a person, every finding about one deal sits together.
      const byDeal = new Map();
      items.forEach(i => { const k = state.group === 'owner' ? i.key : i.id; if (!byDeal.has(k)) byDeal.set(k, []); byDeal.get(k).push(i); });
      const grps = [...byDeal.values()];
      CAP = keys.length > 6 ? 10 : 40;
      parts.push('<section class="owner-block"><details' + foldAttr('checks-' + g, g === keys[0]) + '><summary class="owner-head"><h3>' + esc(g) + '</h3><span class="muted">' + open + ' of ' + items.length + ' still to deal with</span></summary><ul class="issues">' +
        capped(grps, 'checks:' + g).map(grp => issueRow(grp, r, rev, shown++ < 12)).join('') + '</ul>' + moreButton(grps, 'checks:' + g, 'deals') + '</details></section>');
      CAP = 40;
    });
    parts.push('<p class="check-key">Red: urgent, it changes this window’s numbers. Yellow: worth asking. Grey: tidy-up. Thresholds such as how many quiet days count as gone quiet are under Exports, Window, currency and checks.</p>');
    return parts.join('');
  }

  function issueRow(grp, r, rev, animate) {
    const first = grp[0], d = first.deal;
    const ids = grp.map(i => i.id).join(' ');
    const states = grp.map(i => rev[i.id]);
    const st = states.every(x => x && x === states[0]) ? states[0] : states.some(x => x) ? 'mixed' : null;
    const sev = grp.some(i => i.severity === 'high') ? 'high' : grp.some(i => i.severity === 'medium') ? 'medium' : 'low';
    const btn = (val, label) => '<button type="button" class="btn small" data-act="review" data-ids="' + esc(ids) + '" data-val="' + val + '" aria-pressed="' + (st === val ? 'true' : 'false') + '">' + label + '</button>';
    const inB = state.bSet.has(d);
    let html = '<li class="issue' + (animate ? ' rise' : '') + ' ' + sev + (st && st !== 'mixed' ? ' done' : '') + '" data-key="' + esc(d.key) + '"><span class="sev" aria-hidden="true"></span>' +
      '<div><div class="issue-deal">' + esc(d.name) + (st && st !== 'mixed' ? ' <span class="muted small">(' + esc({ discussed: 'discussed', fixed: 'fixed in the CRM', ok: 'not an issue' }[st]) + ')</span>' : '') + '<span class="sr">, ' + sev + '</span></div>' +
      '<div class="move-sub">' + (state.group === 'owner' ? '' : esc(first.owner) + ' \u00b7 ') + esc(d.stageName) + (d.close ? ' \u00b7 closes ' + esc(fd(d.close)) : '') + '</div></div>' +
      '<div class="issue-val num">' + dealValue(d) + '</div><ul class="findings">' +
      grp.map(i => '<li class="finding ' + i.severity + '"><strong>' + esc(i.title) + '.</strong> ' + esc(i.text) + '</li>').join('') + '</ul>';
    const qs = [];
    grp.map(i => i.question).filter(Boolean).forEach(q => {
      if (qs.indexOf(q) < 0 && !(/next step/.test(q) && qs.some(x => /next step/.test(x)))) qs.push(q);
    });
    if (qs.length) html += '<div class="issue-q">' + qs.map(esc).join(' ') + '</div>';
    html += '<div class="issue-actions"><span class="seg" role="group" aria-label="Mark ' + esc(d.name) + '">' + btn('discussed', 'Discussed') + btn('fixed', 'Fixed in the CRM') + btn('ok', 'Not an issue') + '</span>' +
      (inB ? '<button type="button" class="link small" data-act="agree-open" data-key="' + esc(d.key) + '" aria-expanded="' + (state.agreeOpen === d.key ? 'true' : 'false') + '">Agree a change</button>' : '') + '</div>';
    if (state.agreeOpen === d.key && inB) html += '<div style="grid-column:2/-1">' + agreeForm(d, r) + '</div>';
    return html + '</li>';
  }

  /* ------------------------------------------------------------ 4. forecast */

  function forecastSVG(r, width) {
    const f = r.forecastB;
    const names = Object.keys(f.owners).sort();
    const rows = names.map(n => Object.assign({ name: n }, f.owners[n]));
    const W = Math.max(300, Math.floor(width));
    const narrow = W < 560;
    const labelW = narrow ? 0 : 150, rightW = narrow ? 0 : 150, rowH = narrow ? 58 : 44;
    const x0 = labelW + 4, x1 = W - rightW - 8;
    const max = Math.max.apply(null, rows.map(o => Math.max(o.won + o.commit + o.best + o.pipeline, o.targetPence || 0)).concat([1]));
    const sc = v => (x1 - x0) * v / max;
    const H = rows.length * rowH + 8;
    let svg = '<svg class="fc-chart" viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="' + esc('Won, commit, best case and pipeline for each person against target in ' + r.window.label) + '">';
    rows.forEach((o, i) => {
      const y = i * rowH + 4;
      const barY = narrow ? y + 24 : y + 10, bh = 22;
      svg += '<text class="lbl" x="0" y="' + (narrow ? y + 16 : y + 26) + '">' + esc(o.name) + '</text>';
      let x = x0;
      const segs = [['won', COL.won], ['commit', COL.commit], ['best', COL.best], ['pipeline', COL.pipeline]];
      svg += '<line class="axis" x1="' + x0 + '" x2="' + x0 + '" y1="' + (barY - 4) + '" y2="' + (barY + bh + 4) + '"/>';
      segs.forEach(([k, c]) => {
        const w = sc(o[k]);
        if (w <= 0) return;
        svg += '<rect x="' + x.toFixed(1) + '" y="' + barY + '" width="' + w.toFixed(1) + '" height="' + bh + '" fill="' + c + '"><title>' + esc(o.name + ': ' + ({ won: 'won', commit: 'commit', best: 'best case', pipeline: 'pipeline' })[k] + ' ' + money(o[k])) + '</title></rect>';
        x += w;
      });
      if (o.targetPence) {
        const tx = x0 + sc(o.targetPence);
        svg += '<line x1="' + tx.toFixed(1) + '" x2="' + tx.toFixed(1) + '" y1="' + (barY - 5) + '" y2="' + (barY + bh + 5) + '" stroke="' + COL.ink + '" stroke-width="2.5"/>';
      }
      const note = (o.targetPence ? 'target ' + money(o.targetPence) : 'no target');
      svg += '<text class="val" x="' + (W - 4) + '" y="' + (narrow ? y + 16 : barY + 16) + '" text-anchor="end">' + esc(note) + '</text>';
    });
    return svg + '</svg>';
  }

  function viewForecast(r) {
    const f = r.forecastB, t = f.total, w = r.window;
    const parts = [];
    let lede;
    if (t.target != null) {
      if (t.gap === 0) lede = '<strong>' + esc(money(t.won)) + '</strong> is already won in ' + esc(w.label) + ', at or above the <strong>' + esc(money(t.targetPence)) + '</strong> target.';
      else {
        const afterCommit = t.gap - t.commit, afterBest = afterCommit - t.best;
        lede = 'To reach <strong>' + esc(money(t.targetPence)) + '</strong> in ' + esc(w.label) + ' the team needs <strong>' + esc(money(t.gap)) + '</strong> more. Commit deals bring <strong>' + esc(money(t.commit)) + '</strong> and best case <strong>' + esc(money(t.best)) + '</strong>, ' +
          (afterBest > 0 ? 'leaving <strong class="t-pushed">' + esc(money(afterBest)) + '</strong> to find among pipeline deals worth ' + esc(money(t.pipeline)) + '.' : 'which would be enough if they all close.');
      }
    } else lede = 'Won so far in ' + esc(w.label) + ': <strong>' + esc(money(t.won)) + '</strong>. Add targets under Exports to see the gap and how well the open deals cover it.';
    parts.push('<header class="enter"><h2>Forecast</h2><p class="lede">' + lede + '</p></header>');
    const fig = (cls, label, v, help, key, formula, note) => '<div class="figure ' + cls + '"><div class="lbl">' + label + '</div><span class="big"' + cell(key, formula, note, true, money(v)) + '>' + esc(money(v)) + '</span><p class="help">' + help + '</p></div>';
    parts.push('<div class="figures enter" style="--d:50ms">' +
      fig('', 'Won so far', t.won, plural(t.wonCount, 'deal') + ' won in ' + esc(w.label) + '.', 'fc-won', '=SUMIFS(Amount, Status, "won", Close date, "' + crit(w) + '")', plural(t.wonCount, 'deal') + ' won' + (w.mode === 'all' ? '.' : ' with a close date in ' + w.label + '.')) +
      fig('', 'Won and commit', t.commitForecast, 'The floor: what the team has said will close.', 'fc-commit', '=' + amt(t.won) + '+' + amt(t.commit), 'Won, plus every open deal in commit.') +
      fig('main', 'With best case', t.bestForecast, t.target != null ? (t.bestForecast >= t.targetPence ? 'Enough for target if best case lands.' : esc(money(t.targetPence - t.bestForecast)) + ' short of target even then.') : 'Commit plus the likely upside.', 'fc-best', '=' + amt(t.won) + '+' + amt(t.commit) + '+' + amt(t.best), 'Won, plus commit, plus best case.') +
      fig('', 'Weighted', t.weightedForecast, 'Won plus every open deal times its stage’s chance of winning.', 'fc-weighted', '=' + amt(t.won) + '+SUMPRODUCT(Amount, Chance)', 'Won, plus each open deal times its stage’s chance of winning (' + money(t.weighted) + ' across ' + plural(t.openCount, 'open deal') + ').') + '</div>');
    parts.push('<section class="section enter" style="--d:100ms"><div class="section-head"><h3>By person</h3></div><div id="fcWrap">' + forecastSVG(r, chartWidth()) + '</div>' +
      '<ul class="legend"><li><i style="background:' + COL.won + '"></i>Won</li><li><i style="background:' + COL.commit + '"></i>Commit</li><li><i style="background:' + COL.best + '"></i>Best case</li><li><i style="background:' + COL.pipeline + '"></i>Pipeline</li><li><i style="background:' + COL.ink + ';width:3px"></i>Target</li></ul></section>');
    const names = Object.keys(f.owners).sort();
    const sumifs = (who, what) => '=SUMIFS(Amount, Owner, "' + who + '", ' + what + ')';
    const fcell = (who, k, foot, formula, note, v) => cell('fct-' + who + '-' + k, foot ? '=SUM(ABOVE)' : formula, note, false, v);
    const row = (nm, o, foot) => '<tr><td data-l="Person">' + esc(nm) + '</td>' +
      (foot ? '<td class="num" data-l="Target">' + (o.target != null ? esc(money(o.targetPence)) : '') + '</td>' : '<td class="num" data-l="Target"><input type="text" inputmode="decimal" value="' + (o.target == null ? '' : esc(String(o.target))) + '" data-target="' + esc(nm) + '" aria-label="Target for ' + esc(nm) + '" style="width:7.5em;text-align:right"></td>') +
      '<td class="num" data-l="Won"' + fcell(nm, 'won', foot, sumifs(nm, 'Status, "won"'), 'Won with a close date in ' + w.label + '.', money(o.won)) + '>' + esc(money(o.won)) + '</td>' +
      '<td class="num" data-l="Commit"' + fcell(nm, 'commit', foot, sumifs(nm, 'Forecast, "Commit"'), 'Open deals in commit, closing in ' + w.label + '.', money(o.commit)) + '>' + esc(money(o.commit)) + '</td>' +
      '<td class="num" data-l="Best case"' + fcell(nm, 'best', foot, sumifs(nm, 'Forecast, "Best case"'), 'Open deals in best case, closing in ' + w.label + '.', money(o.best)) + '>' + esc(money(o.best)) + '</td>' +
      '<td class="num" data-l="Pipeline"' + fcell(nm, 'pipeline', foot, sumifs(nm, 'Forecast, "Pipeline"'), 'Other open deals closing in ' + w.label + '.', money(o.pipeline)) + '>' + esc(money(o.pipeline)) + '</td>' +
      '<td class="num" data-l="Weighted"' + cell('fct-' + nm + '-weighted', '=' + amt(o.won) + '+SUMPRODUCT(Amount, Chance)', 'Won, plus each open deal times its stage’s chance of winning.', false, money(o.weightedForecast)) + '>' + esc(money(o.weightedForecast)) + '</td>' +
      '<td class="num" data-l="Gap"' + (o.gap == null ? '' : cell('fct-' + nm + '-gap', '=MAX(0, ' + amt(o.targetPence) + '-' + amt(o.won) + ')', 'Target minus what is already won.', false, money(o.gap))) + '>' + (o.gap == null ? '' : esc(money(o.gap))) + '</td>' +
      '<td class="num' + (o.target != null ? ' cf-' + cfCoverage(o.coverage) : '') + '" data-l="Coverage"' + (o.coverage == null ? '' : cell('fct-' + nm + '-cov', '=' + amt(o.open) + '/' + amt(o.gap), 'Open deals in ' + w.label + ' (' + money(o.open) + ') divided by the gap.', false, cov(o.coverage) + '×')) + '>' + (o.coverage == null ? (o.gap === 0 ? 'met' : '') : cov(o.coverage) + '×') + '</td></tr>';
    parts.push('<section class="section enter" style="--d:140ms">' + tuck('fc-people', 'Person by person', t.target == null ? 'every figure, and targets to fill in' : 'targets, gap and coverage', '<div class="tbl-wrap"><table class="tbl stack"><thead><tr><th scope="col">Person</th><th class="num" scope="col">Target</th><th class="num" scope="col">Won</th><th class="num" scope="col">Commit</th><th class="num" scope="col">Best case</th><th class="num" scope="col">Pipeline</th><th class="num" scope="col">Weighted</th><th class="num" scope="col">Gap</th><th class="num" scope="col">Coverage</th></tr></thead><tbody>' +
      names.map(n => row(n, f.owners[n])).join('') + '</tbody><tfoot>' + row('Team', t, true) + '</tfoot></table></div>' +
      '<p class="help">Coverage is the open pipeline in ' + esc(w.label) + ' divided by the gap still to find. Under 1 means even winning every open deal would miss target; many teams want 3 or more early in a quarter. Weighted counts a share of every deal, early ones too, so it can sit above best case when much of the value is at early stages.</p>') + '</section>');
    if (r.forecastA) {
      const a = r.forecastA.total;
      const lines = [['Won', 'won'], ['Commit', 'commit'], ['Best case', 'best'], ['Pipeline', 'pipeline'], ['Won and commit', 'commitForecast'], ['With best case', 'bestForecast'], ['Weighted', 'weightedForecast']];
      parts.push('<section class="section enter" style="--d:180ms"><div class="section-head"><h3>Since last week</h3><p class="muted">' + esc(fd(r.A.date)) + ' to ' + esc(fd(r.B.date)) + ', same window</p></div>' + tuck('fc-since', 'Line by line', 'commit ' + (t.commit === a.commit ? 'unchanged' : signed(t.commit - a.commit)) + ', weighted ' + (t.weightedForecast === a.weightedForecast ? 'unchanged' : signed(t.weightedForecast - a.weightedForecast)), '<div class="tbl-wrap"><table class="tbl stack"><thead><tr><th scope="col">Line</th><th class="num" scope="col">Last week</th><th class="num" scope="col">This week</th><th class="num" scope="col">Change</th></tr></thead><tbody>' +
        lines.map(([l, k]) => { const d = t[k] - a[k]; return '<tr><td data-l="Line">' + l + '</td><td class="num" data-l="Last week">' + esc(money(a[k])) + '</td><td class="num" data-l="This week">' + esc(money(t[k])) + '</td><td class="num ' + (d > 0 ? 'delta-up' : d < 0 ? 'delta-down' : 'muted') + '" data-l="Change"' + cell('since-' + k, '=' + amt(t[k]) + '-' + amt(a[k]), l + ': this week minus last week.', false, d ? signed(d) : '0') + '>' + (d ? esc(signed(d)) : 'no change') + '</td></tr>'; }).join('') +
        '</tbody></table></div>') + '</section>');
    }
    const wk = r.weekly;
    if (wk && wk.total.due) {
      const tt = wk.total;
      parts.push('<section class="section enter" style="--d:220ms"><div class="section-head"><h3>Close dates kept</h3><p class="muted">' + plural(wk.weeks.length, 'week') + ' of exports</p></div>' +
        '<p class="lede">Of the <strong>' + plural(tt.due, 'deal') + '</strong> due to close before the next export, <strong>' + tt.closed + '</strong> closed (' + tt.won + ' won, ' + tt.lost + ' lost); <strong class="t-pushed">' + tt.pushed + '</strong> ' + (tt.pushed === 1 ? 'was' : 'were') + ' pushed and <strong>' + tt.overdue + '</strong> ' + (tt.overdue === 1 ? 'was' : 'were') + ' left with a date in the past.</p>' +
        tuck('fc-kept', 'Person by person', 'whose dates held', '<div class="tbl-wrap"><table class="tbl stack"><thead><tr><th scope="col">Person</th><th class="num" scope="col">Due</th><th class="num" scope="col">Closed</th><th class="num" scope="col">Pushed</th><th class="num" scope="col">Left overdue</th><th class="num" scope="col">Gone</th><th class="num" scope="col">Closed on time</th></tr></thead><tbody>' +
        wk.people.map(o => '<tr><td data-l="Person">' + esc(o.name) + '</td><td class="num" data-l="Due">' + o.due + '</td><td class="num" data-l="Closed">' + o.closed + '</td><td class="num" data-l="Pushed">' + o.pushed + '</td><td class="num" data-l="Left overdue">' + o.overdue + '</td><td class="num" data-l="Gone">' + o.gone + '</td><td class="num" data-l="Closed on time"' + (o.hitRate == null ? '' : cell('kept-' + o.name, '=' + o.closed + '/' + o.due, 'Deals closed (won or lost) out of those due before the next export.', false, pct(o.hitRate))) + '>' + (o.hitRate == null ? '' : pct(o.hitRate)) + '</td></tr>').join('') +
        '</tbody></table></div><p class="help">A deal counts as due in a week when its close date fell on or before the next export. Use this to weigh each person\u2019s commit: a date that has held one time in five needs more than a stage to back it.</p>') + '</section>');
    }
    const fromCrm = r.B.deals.some(d => d.fcSource === 'crm');
    parts.push('<p class="help section">' + (fromCrm ? 'Commit, best case and pipeline come from the forecast category in your export where it is filled in; elsewhere from the stage.' : 'Commit means a stage with at least ' + pct(r.settings.commitAt) + ' chance of winning, best case at least ' + pct(r.settings.bestAt) + '. Change these and each stage’s chance under Exports.') + '</p>');
    return parts.join('');
  }

  /* ------------------------------------------------------------ 5. review pack */

  function packHTML(r) {
    const rev = state.project.review || {};
    const b = r.cmp.bridge, t = r.forecastB.total;
    const parts = [];
    parts.push('<h3>Pipeline review, ' + esc(r.window.label) + '</h3><p class="muted">' + (r.A ? esc(fd(r.A.date)) + ' to ' : '') + esc(fd(r.B.date)) + (state.sample ? ' · invented sample' : '') + '</p>');
    if (r.A) {
      parts.push('<p>' + esc(WM.headline(r).text) + '</p>');
      parts.push('<div class="tbl-wrap"><table class="tbl"><tbody><tr><td>Start</td><td class="num">' + esc(money(b.start)) + '</td></tr>' +
        WM.FLOW_ORDER.filter(f => b[f]).map(f => '<tr><td>' + esc(WM.FLOW_LABEL[f]) + ' (' + plural(r.cmp.counts[f], 'deal') + ')</td><td class="num">' + (WM.FLOW_SIGN[f] > 0 ? '+' : MINUS) + esc(money(b[f])) + '</td></tr>').join('') +
        '<tr><td><strong>End</strong></td><td class="num"><strong>' + esc(money(b.end)) + '</strong></td></tr></tbody></table></div>');
    }
    const prow = (n, o, strong) => '<tr><td data-l="Person">' + (strong ? '<strong>' + esc(n) + '</strong>' : esc(n)) + '</td><td class="num" data-l="Target">' + (o.target != null ? esc(money(o.targetPence)) : '') + '</td><td class="num" data-l="Won">' + esc(money(o.won)) + '</td><td class="num" data-l="Commit">' + esc(money(o.commit)) + '</td><td class="num" data-l="Best case">' + esc(money(o.best)) + '</td><td class="num" data-l="Gap">' + (o.gap != null ? esc(money(o.gap)) : '') + '</td></tr>';
    parts.push('<h4>Forecast</h4><div class="tbl-wrap"><table class="tbl stack"><thead><tr><th>Person</th><th class="num">Target</th><th class="num">Won</th><th class="num">Commit</th><th class="num">Best case</th><th class="num">Gap</th></tr></thead><tbody>' +
      Object.keys(r.forecastB.owners).sort().map(n => prow(n, r.forecastB.owners[n])).join('') + prow('Team', t, true) + '</tbody></table></div>');
    if (r.promises && r.promises.length) {
      const counted = r.promises.filter(p => ['kept', 'partly', 'not yet'].indexOf(p.status) >= 0);
      parts.push('<h4>Agreed at the last review (' + esc(fd(r.promises[0].on)) + ')</h4><p>' + counted.filter(p => p.status === 'kept').length + ' of ' + counted.length + ' changes are now in the CRM.</p><ul class="agenda">' +
        r.promises.map(p => '<li><strong>' + esc(p.name) + '</strong> (' + esc(p.owner) + '): ' + esc(PROMISE_TAG[p.status][1]) + (p.status === 'not yet' || p.status === 'partly' ? '. ' + esc(WM.promiseText(p, base())) : '.') + '</li>').join('') + '</ul>');
    }
    r.owners.forEach(o => {
      const all = WM.ownerAgenda(r, o, rev);
      if (!all.length) return;
      const items = all.slice(0, 30);
      parts.push('<div class="owner-pack"><h4>' + esc(o) + '</h4><ol class="agenda">' + items.map(it => '<li><strong>' + esc(it.deal.name) + '</strong> <span class="muted">(' + esc(money(it.deal.pence)) + ', ' + esc(it.deal.stageName) + (it.deal.close ? ', closing ' + esc(fd(it.deal.close)) : '') + ')</span><br>' +
        it.lines.map(esc).join('<br>') + (it.questions.length ? '<br><span class="q">Ask: ' + it.questions.map(esc).join(' ') + '</span>' : '') + '</li>').join('') + '</ol>' +
        (all.length > items.length ? '<p class="muted">and ' + (all.length - items.length) + ' more, smaller deals: every one is in ' + esc(o.split(' ')[0]) + '\u2019s note and the checks CSV.</p>' : '') + '</div>');
    });
    return parts.join('');
  }

  const PROMISE_TAG = { kept: ['won', 'In the CRM'], partly: ['pushed', 'Partly done'], 'not yet': ['lost', 'Not in the CRM'], closed: ['gone', 'Deal closed'], gone: ['gone', 'Deal gone'], noted: ['gone', 'Noted'] };
  function promiseSection(r) {
    const list = r.promises;
    const counted = list.filter(p => p.status !== 'noted' && p.status !== 'closed' && p.status !== 'gone');
    const kept = counted.filter(p => p.status === 'kept').length;
    const on = list[0].on;
    return '<section class="section enter no-print" style="--d:70ms"><div class="section-head"><h3>Agreed at the last review</h3><p class="muted">' + esc(fd(on)) + '</p></div>' +
      '<p class="lede">' + (counted.length ? '<strong>' + kept + ' of ' + counted.length + '</strong> changes agreed then are now in the CRM' + (kept < counted.length ? '; the rest are on this week\u2019s list of deal checks.' : '.') : 'Nothing agreed then needed a change in the CRM.') + '</p>' +
      '<ul class="moves">' + list.map(p => '<li class="move"><div><div class="move-name">' + esc(p.name) + '</div><div class="move-sub">' + esc(p.owner) + '</div></div><div class="move-val"><span class="tag ' + PROMISE_TAG[p.status][0] + '">' + esc(PROMISE_TAG[p.status][1]) + '</span></div>' +
        '<div class="move-what">' + esc(p.status === 'kept' ? 'Done: ' + p.fields.map(f => ({ close: 'close date ' + fd(f.want), stage: 'stage ' + f.want, amount: 'amount ' + money(WM.roundHalfUp(f.want * 100)), nextStep: 'next step' })[f.field]).join(', ') + '.'
          : p.status === 'closed' ? 'Closed since (' + (p.deal ? p.deal.status : '') + '), so nothing more to do.' : p.status === 'gone' ? 'No longer in the export.' : p.status === 'noted' ? 'A note only.' : WM.promiseText(p, base())) + '</div></li>').join('') + '</ul></section>';
  }

  function viewPack(r) {
    const s = state.project.settings;
    const emails = s.ownerEmails || {};
    const agreed = WM.crmUpdateCSV(r, state.project.agreed || {});
    const owners = r.owners.filter(o => o !== 'No owner');
    const parts = [];
    const open = openIssues().length;
    parts.push('<header class="enter"><h2>Review pack</h2><p class="lede">Everything for the meeting and after it: the pack to print or send, a note for each person with the deals to talk about, the working as CSV files, and the changes you agreed ready to load back into the CRM.</p></header>');
    parts.push('<div class="pack-actions enter" style="--d:50ms">' +
      '<div class="pack-action lead"><h3>Print the review pack</h3><p>What moved, the forecast and each person’s agenda on a few pages. Choose Save as PDF in the print window to send it.</p><button type="button" class="btn primary" data-act="print">Print or save as PDF</button></div>' +
      '<div class="pack-action"><h3>Summary for the team chat</h3><p>A short write-up to paste into Slack or Teams before the meeting.</p><button type="button" class="btn" data-act="copy-summary">Copy the summary</button></div>' +
      '<div class="pack-action"><h3>The working</h3><p>Every movement, check and forecast line as CSV, plus this week’s deals cleaned up.</p><div class="drop-actions" style="margin:0"><button type="button" class="btn small" data-act="csv" data-what="movements">Movements</button><button type="button" class="btn small" data-act="csv" data-what="checks">Checks</button><button type="button" class="btn small" data-act="csv" data-what="forecast">Forecast</button><button type="button" class="btn small" data-act="csv" data-what="deals">Deals</button></div></div>' +
      '<div class="pack-action"><h3>CRM update file</h3><p>' + (agreed.rows ? plural(agreed.rows, 'change') + ' agreed in the review, with your export’s own column names' + (r.B.mapping.id != null ? ' and IDs' : '') + ', ready to import.' : 'Nothing agreed yet. Use Agree a change on any deal in What moved or Deal checks.') + '</p><button type="button" class="btn" data-act="crm-update"' + (agreed.rows ? '' : ' disabled') + '>Download the update file</button></div>' +
      '<div class="pack-action"><h3>Dates to watch</h3><p>A calendar file with every commit and best-case deal due in ' + esc(r.window.label) + ', on its close date or the date agreed today.</p><button type="button" class="btn" data-act="ics">Add to my calendar (.ics)</button></div>' +
      '<div class="pack-action"><h3>Save this review</h3><p>One file with the exports, your settings, what was dealt with and what was agreed. Open it next week and add the new export.</p><button type="button" class="btn" data-act="save-project">Save the review</button></div>' +
      '</div>');
    if (r.promises && r.promises.length) parts.push(promiseSection(r));
    parts.push('<section class="section enter no-print" style="--d:90ms"><div class="section-head"><h3>A note to each person</h3><p class="muted">' + (open ? plural(open, 'check') + ' not yet dealt with go into the notes' : 'Every check is dealt with; notes cover what moved') + '</p></div><ul class="email-list">' +
      owners.map(o => '<li><span><strong>' + esc(o) + '</strong> <span class="muted small">' + esc(plural(WM.ownerAgenda(r, o, state.project.review).length, 'deal')) + ' to talk about</span>' + (noteSent(o) ? ' <span class="tag won">Prepared</span>' : '') + '</span>' +
        '<span class="drop-actions" style="margin:0"><input type="text" inputmode="email" placeholder="Email address (optional)" value="' + esc(emails[o] || '') + '" data-email="' + esc(o) + '" aria-label="Email address for ' + esc(o) + '">' +
        '<button type="button" class="btn small" data-act="copy-note" data-owner="' + esc(o) + '">Copy note</button><button type="button" class="btn small" data-act="eml" data-owner="' + esc(o) + '">Email draft (.eml)</button></span></li>').join('') +
      '</ul><p class="help">An .eml file opens in Outlook or Apple Mail as a draft ready to send. Addresses are kept with your saved review and used only for these drafts.</p></section>');
    parts.push('<section class="section enter"><div class="section-head no-print"><h3>The pack</h3><p class="muted">This is what prints</p></div><div class="plate pack-preview">' + packHTML(r) + '</div></section>');
    return parts.join('');
  }

  /* ------------------------------------------------------------ after render: charts, motion */

  let io = null;
  function afterRender(el) {
    if (reduceMotion) return;
    const enters = $$('.enter', el);
    if (!('IntersectionObserver' in window)) return;
    if (io) io.disconnect();
    io = new IntersectionObserver(entries => {
      entries.forEach(e => {
        if (e.isIntersecting) { e.target.classList.add('play'); io.unobserve(e.target); }
      });
    }, { rootMargin: '0px 0px -8% 0px' });
    enters.forEach(x => io.observe(x));
  }

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      const r = state.r;
      if (!r || !r.ok) return;
      const width = chartWidth();
      const bw = $('#bridgeWrap');
      if (bw && r.A) bw.innerHTML = bridgeSVG(r, width);
      const fw = $('#fcWrap');
      if (fw) fw.innerHTML = forecastSVG(r, width);
      const ww = $('#weeksWrap');
      if (ww) ww.innerHTML = weeksSVG(r, width);
      sheetAfterRender();
    }, 120);
  });

  /* ------------------------------------------------------------ the sheet: selection, formula bar, rows */

  function findCell(key) { return key ? $$('[data-cell]').find(x => x.getAttribute('data-cell') === key) : null; }
  function isShown(el) { return !!el && el.getClientRects().length > 0; }
  function colName(i) { let s = ''; for (i += 1; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + (i - 1) % 26) + s; return s; }
  function metrics() {
    const cs = getComputedStyle($('#cells'));
    return { cw: parseFloat(cs.getPropertyValue('--cw')) || 104, rh: parseFloat(cs.getPropertyValue('--rh')) || 24 };
  }
  function selectCell(el) {
    $$('.cell-sel').forEach(x => x.classList.remove('cell-sel'));
    state.cell = el ? el.getAttribute('data-cell') : null;
    if (el) el.classList.add('cell-sel');
    const f = $('#formula');
    const html = el ? '<code class="fx-f">' + esc(el.getAttribute('data-f')) + '</code>' + (el.getAttribute('data-n') ? '<span class="fx-n">' + esc(el.getAttribute('data-n')) + '</span>' : '')
      : '<span class="fx-n">' + (state.r && state.r.ok ? 'Pick a figure on the sheet to see how it was worked out.' : 'Add this week’s and last week’s exports to fill the sheet.') + '</span>';
    if (f.innerHTML !== html) f.innerHTML = html;
    const v = el && el.getAttribute('data-v');
    $('#statusSel').textContent = v ? (/[×%]/.test(v) ? 'Value: ' : 'Sum: ') + v : '';
    placeRef();
  }
  /* The name box and the highlighted column letters and row numbers follow where the cell sits on the grid. */
  function placeRef() {
    $$('#cols .on, #rowhead .on').forEach(x => x.classList.remove('on'));
    const el = $('.cell-sel'), cells = $('#cells');
    if (!el || !cells || !isShown(el)) { $('#nameBox').textContent = 'A1'; return; }
    const m = metrics(), o = cells.getBoundingClientRect(), b = el.getBoundingClientRect();
    const c0 = Math.max(0, Math.floor((b.left - o.left + 1) / m.cw)), c1 = Math.max(c0, Math.floor((b.right - o.left - 2) / m.cw));
    const r0 = Math.max(0, Math.floor((b.top - o.top + 1) / m.rh)), r1 = Math.max(r0, Math.floor((b.bottom - o.top - 2) / m.rh));
    $('#nameBox').textContent = colName(c0) + (r0 + 1);
    const cols = $('#cols').children, rows = $('#rowhead').children;
    for (let i = c0; i <= c1 && i < cols.length; i++) cols[i].classList.add('on');
    for (let i = r0; i <= r1 && i < rows.length; i++) rows[i].classList.add('on');
  }
  function syncTabs() {
    const wrap = $('#stepsIn'), tab = $('#tab-' + state.view);
    if (!wrap || !tab || wrap.scrollWidth <= wrap.clientWidth) return;
    const wr = wrap.getBoundingClientRect(), tr = tab.getBoundingClientRect();
    if (tr.left < wr.left) wrap.scrollLeft -= wr.left - tr.left + 8;
    else if (tr.right > wr.right) wrap.scrollLeft += tr.right - wr.right + 8;
  }
  function sheetAfterRender() {
    let el = findCell(state.cell);
    if (!isShown(el)) el = [findCell('hero-out'), $('#heroCells [data-cell]'), $('#view-' + state.view + ' [data-cell]')].find(isShown) || null;
    selectCell(el);
    syncTabs();
    scheduleSnap();
  }

  /* Each block of the sheet is a merged range: its height is rounded up to whole rows (less the 1px gridline
     under it) and it is followed by one empty row, so every block starts on a row line. */
  let snapQueued = false;
  function scheduleSnap() {
    if (snapQueued) return;
    snapQueued = true;
    window.requestAnimationFrame(() => { snapQueued = false; snapRows(); });
  }
  function snapRows() {
    const cells = $('#cells');
    if (!cells) return;
    const m = metrics();
    const hero = $('.hero'), view = $('#view-' + state.view);
    const blocks = Array.prototype.slice.call(hero.children).concat(view ? Array.prototype.slice.call(view.children) : [], [$('.foot')]).filter(b => b && isShown(b));
    blocks.forEach(b => {
      b.style.minHeight = '';
      const h = b.getBoundingClientRect().height;
      const rows = Math.max(1, Math.ceil((h + 1 - 0.05) / m.rh));
      b.style.minHeight = (rows * m.rh - 1) + 'px';
      const tight = (b.parentNode === hero && b !== hero.lastElementChild) || b.matches('.progress, .filters') || b.classList.contains('foot');
      const mb = (tight ? 1 : m.rh + 1) + 'px';
      if (b.style.marginBottom !== mb) b.style.marginBottom = mb;
    });
    const need = Math.ceil($('#sheet').getBoundingClientRect().height / m.rh) + 2;
    const rh = $('#rowhead');
    if (rh.children.length < need) {
      let html = '';
      for (let i = rh.children.length + 1; i <= need; i++) html += '<span>' + i + '</span>';
      rh.insertAdjacentHTML('beforeend', html);
    }
    placeRef();
  }
  if ('ResizeObserver' in window) new ResizeObserver(scheduleSnap).observe($('#cells'));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(scheduleSnap);
  document.addEventListener('toggle', e => {
    const k = e.target.getAttribute && e.target.getAttribute('data-fold');
    if (k) state.foldOpen[k] = e.target.open;
    scheduleSnap();
  }, true);

  /* Selecting a cell, by pointer or keyboard, shows its formula. */
  document.addEventListener('click', e => {
    const c = e.target.closest && e.target.closest('[data-cell]');
    if (c) { selectCell(c); document.body.classList.add('fx-open'); }   // on a phone the formula slides up over the tabs
  }, true);
  document.addEventListener('focusin', e => {
    const c = e.target.closest && e.target.closest('[data-cell]');
    if (c && !c.classList.contains('cell-sel')) selectCell(c);
  });

  /* ------------------------------------------------------------ actions */

  function mutateSettings(fn) {
    state.project.settings = state.project.settings || {};
    fn(state.project.settings);
    recompute(); render();
  }
  function stageSave(mutator) {
    const r = state.r;
    const list = r.stages.map(s => ({ name: s.name, kind: s.kind, prob: s.prob }));
    mutator(list);
    mutateSettings(s => { s.stages = list; });
  }
  function parseNum(v) {
    const a = WM.parseAmount(v, false);
    return a.value == null ? null : a.value;
  }

  document.addEventListener('click', async e => {
    const t = e.target.closest('[data-act], [data-view], [data-owner], [data-check-owner], .bridge .row');
    if (!t) return;
    if (t.matches('.bridge .row')) { pickFlow(t.getAttribute('data-flow')); return; }
    if (t.classList.contains('step')) { show(t.getAttribute('data-view'), true); return; }
    if (t.hasAttribute('data-owner') && t.classList.contains('chip')) { state.owner = t.getAttribute('data-owner'); render(); return; }
    if (t.hasAttribute('data-check-owner')) { state.checkOwner = t.getAttribute('data-check-owner'); render(); return; }
    const act = t.getAttribute('data-act');
    const r = state.r;
    switch (act) {
      case 'go': show(t.getAttribute('data-view'), true); break;
      case 'use-own': show('exports', true); $('#filePick').click(); break;
      case 'pick-files': $('#filePick').click(); break;
      case 'open-project': $('#projectPick').click(); break;
      case 'save-project': saveProject(); break;
      case 'load-sample': {
        const mine = state.sample ? null : state.project, had = state.view;
        setProject(sampleProject(), true); state.loadProblems = []; show('moved', true);
        toast('Sample loaded', mine ? 'Your own files were cleared from the page.' : '', mine ? undoTo(mine, had) : null); break;
      }
      case 'paste-toggle': state.pasteOpen = !state.pasteOpen; render(); if (state.pasteOpen) { const b = $('#pasteBox'); if (b) b.focus(); } break;
      case 'paste-load': {
        const text = ($('#pasteBox') || {}).value || '';
        if (!text.trim()) { toast('Nothing pasted', 'Paste the rows, with their header row, into the box first.'); break; }
        const date = ($('#pasteDate') || {}).value || today();
        const file = { name: 'pasted-' + date + '.tsv', text, date };
        if (state.sample) setProject({ files: [file], settings: {}, review: {}, agreed: {} }, false);
        else { state.project.files.push(file); recompute(); }
        state.pasteOpen = false;
        afterLoad(1, false, [], 0);
        break;
      }
      case 'template': download('what-moved-template.csv', WM.TEMPLATE); download('what-moved-targets-template.csv', WM.TARGETS_TEMPLATE); toast('Two templates downloaded', 'One for deals and one for targets. Any CRM export works as well; the template just shows the columns that help most.'); break;
      case 'remove-file': {
        const i = +t.getAttribute('data-i');
        const before = Object.assign({}, state.project, { files: state.project.files.slice(), review: Object.assign({}, state.project.review) }), wasSample = state.sample;
        const undo = wasSample ? null : undoTo(before, 'exports'), name = state.project.files[i].name;
        state.project.files.splice(i, 1);
        state.mapOpen = {}; state.loadProblems = [];
        if (!state.project.files.length) { setProject(sampleProject(), true); toast('Back to the sample', 'All your files were removed.', undo); show('exports'); break; }
        recompute(); render(); toast('Removed ' + name, '', undo); break;
      }
      case 'map-toggle': { const i = t.getAttribute('data-i'); state.mapOpen[i] = !state.mapOpen[i]; render(); break; }
      case 'stage-up': case 'stage-down': {
        const i = +t.getAttribute('data-i'), j = act === 'stage-up' ? i - 1 : i + 1;
        stageSave(list => { const x = list[i]; list[i] = list[j]; list[j] = x; });
        break;
      }
      case 'flow-clear': state.flow = null; render(); break;
      case 'show-all': state.showAll[t.getAttribute('data-key')] = true; render(); break;
      case 'keep-owner': mutateSettings(st => { st.ownerKeep = (st.ownerKeep || []).concat([t.getAttribute('data-name')]); }); break;
      case 'unkeep-owners': mutateSettings(st => { delete st.ownerKeep; }); break;
      case 'agree-open': state.agreeOpen = state.agreeOpen === t.getAttribute('data-key') ? null : t.getAttribute('data-key'); render(); { const f = $('form.agree input'); if (f) f.focus(); } break;
      case 'agree-close': { const k = state.agreeOpen; state.agreeOpen = null; render(); backToAgree(k); break; }
      case 'agree-clear': delete state.project.agreed[t.getAttribute('data-key')]; state.agreeOpen = null; recompute(); render(); break;
      case 'review': {
        const ids = t.getAttribute('data-ids').split(' '), val = t.getAttribute('data-val');
        state.project.review = state.project.review || {};
        const before = openIssues().length;
        const all = ids.every(id => state.project.review[id] === val);
        ids.forEach(id => { if (all) delete state.project.review[id]; else state.project.review[id] = val; });
        saveLocal(); render();
        if (before > 0 && openIssues().length === 0) {
          const bar = $('.progress-bar');
          if (bar && !reduceMotion) bar.classList.add('done-flash');
          toast('Every check dealt with', 'The review pack now lists only what moved. Print it or send the notes.');
        }
        break;
      }
      case 'print': printPack(); break;
      case 'fx-more': {
        if (phone()) { document.body.classList.remove('fx-open'); break; }
        const open = t.getAttribute('aria-expanded') !== 'true';
        t.setAttribute('aria-expanded', open ? 'true' : 'false');
        t.setAttribute('aria-label', open ? 'Show the formula on one line' : 'Show the whole formula');
        $('#fbar').classList.toggle('open', open);
        break;
      }
      case 'ics': {
        const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
        const c = WM.followUpsICS(r, state.project.agreed || {}, stamp);
        if (!c.events) { toast('No dates to add', 'No commit or best-case deals are due in ' + r.window.label + '.'); break; }
        if (download(fileStem() + '-dates-to-watch.ics', c.ics, 'text/calendar')) toast('Calendar saved', plural(c.events, 'close date') + ' to watch. Open the file to add them to Outlook, Google or Apple Calendar.');
        break;
      }
      case 'copy-summary': {
        const ok = await copyText(WM.summaryMarkdown(r, state.project.review));
        toast(ok ? 'Summary copied' : 'Could not copy', ok ? 'Paste it into Slack or Teams. Asterisks show as bold there.' : 'Your browser blocked the clipboard; try the CSV or print instead.');
        break;
      }
      case 'csv': {
        const what = t.getAttribute('data-what');
        const text = { movements: () => WM.movementsCSV(r), checks: () => WM.issuesCSV(r, state.project.review), forecast: () => WM.forecastCSV(r), deals: () => WM.dealsCSV(r.B) }[what]();
        const n = text.trim().split('\n').length - 1;
        if (download(fileStem() + '-' + what + '.csv', '\ufeff' + text)) toast(what[0].toUpperCase() + what.slice(1) + ' saved', plural(n, 'row') + ' in ' + fileStem() + '-' + what + '.csv. Opens in Excel or Sheets.');
        break;
      }
      case 'crm-update': {
        const u = WM.crmUpdateCSV(r, state.project.agreed || {});
        if (download(fileStem() + '-crm-update.csv', '\ufeff' + u.csv)) toast('CRM update file saved', plural(u.rows, 'deal') + ' to update. Import it into the CRM, matching on ' + (r.B.mapping.id != null ? 'the ID column' : 'the deal name') + '.');
        break;
      }
      case 'copy-note': {
        const o = t.getAttribute('data-owner');
        const ok = await copyText(WM.ownerMessage(r, o, state.project.review));
        toast(ok ? 'Note for ' + o + ' copied' : 'Could not copy', ok ? 'Paste it into an email or a direct message.' : 'Use the email draft instead.');
        if (ok) markSent(o);
        break;
      }
      case 'eml': {
        const o = t.getAttribute('data-owner');
        const to = ((state.project.settings.ownerEmails || {})[o]) || '';
        const body = WM.ownerMessage(r, o, state.project.review);
        if (download(fileStem() + '-' + o.toLowerCase().replace(/[^a-z0-9]+/g, '-') + '.eml', WM.emlDraft(to, 'Pipeline review ' + r.window.label + ': deals to look at', body), 'message/rfc822')) {
          markSent(o);
          const left = r.owners.filter(x => x !== 'No owner' && !noteSent(x)).length;
          toast(left ? 'Email draft saved' : 'Every note is out', left ? 'Open the .eml file and it appears as a draft to ' + (to || o) + ', ready to send. ' + plural(left, 'note') + ' to go.' : 'All ' + plural(r.owners.filter(x => x !== 'No owner').length, 'person', 'people') + ' have their list for the meeting.');
        }
        break;
      }
      default: break;
    }
  });

  function backToAgree(key) {
    const b = $$('#view-' + state.view + ' [data-act="agree-open"]').find(x => x.getAttribute('data-key') === key);
    if (b) b.focus({ preventScroll: true });
  }

  function pickFlow(f) {
    if (f === 'start' || f === 'end') state.flow = null;
    else state.flow = state.flow === f ? null : f;
    render();
    const h = $('#view-moved .section h3');
    if (h && state.flow) h.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
  }

  document.addEventListener('keydown', e => {
    const row = e.target.closest && e.target.closest('.bridge .row');
    if (row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pickFlow(row.getAttribute('data-flow')); return; }
    const tab = e.target.closest && e.target.closest('.step');
    if (tab && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
      e.preventDefault();
      const i = VIEWS.indexOf(tab.getAttribute('data-view'));
      const next = VIEWS[(i + (e.key === 'ArrowRight' ? 1 : VIEWS.length - 1)) % VIEWS.length];
      show(next);
      $('#tab-' + next).focus();
    }
  });

  /* A date typed a part at a time is only read once the field is left or Enter is pressed;
     one picked from the calendar is read at once. */
  let typedAt = 0;
  document.addEventListener('keydown', e => {
    if (e.target.type !== 'date') return;
    if (e.key === 'Enter' && e.target.dataset.typed) { e.preventDefault(); takeDate(e.target); } else typedAt = Date.now();
  });
  document.addEventListener('focusout', e => { if (e.target.dataset && e.target.dataset.typed) takeDate(e.target); });
  function takeDate(t) { delete t.dataset.typed; typedAt = 0; leaving = true; try { changed(t); } finally { leaving = false; } }

  document.addEventListener('change', e => {
    const t = e.target;
    if (t.type === 'date' && (t.hasAttribute('data-file-date') || t.hasAttribute('data-set')) && Date.now() - typedAt < 1500) { t.dataset.typed = '1'; return; }
    leaving = true;
    try { changed(t); } finally { leaving = false; }
  });
  function changed(t) {
    if (t.id === 'filePick') { readFiles(t.files).then(() => { t.value = ''; }); return; }
    if (t.id === 'projectPick') { readFiles(t.files).then(() => { t.value = ''; }); return; }
    if (t.hasAttribute('data-file-date')) {
      const i = +t.getAttribute('data-file-date');
      const clashed = sameDay(state.r);
      state.project.files[i].date = t.value || undefined; delete state.project.files[i].table;
      recompute(); render();
      if (clashed && state.r.ok && state.r.A && !sameDay(state.r)) toast('Dates set', 'Comparing ' + fd(state.r.A.date) + ' with ' + fd(state.r.B.date) + '. What moved is ready.');
      return;
    }
    if (t.hasAttribute('data-file-order')) {
      const i = +t.getAttribute('data-file-order');
      state.project.files[i].order = t.value; delete state.project.files[i].table;
      recompute(); render(); return;
    }
    if (t.hasAttribute('data-map')) {
      const i = +t.getAttribute('data-map'), field = t.getAttribute('data-field');
      const f = state.project.files[i];
      f.mapping = f.mapping || {};
      f.mapping[field] = t.value;
      delete f.table;
      recompute(); render(); return;
    }
    if (t.hasAttribute('data-stage-kind')) { const i = +t.getAttribute('data-stage-kind'); stageSave(list => { list[i].kind = t.value; }); return; }
    if (t.hasAttribute('data-stage-prob')) {
      const i = +t.getAttribute('data-stage-prob'); const v = parseFloat(t.value);
      if (!isFinite(v)) return;
      stageSave(list => { list[i].prob = Math.max(0, Math.min(100, v)) / 100; }); return;
    }
    if (t.hasAttribute('data-target')) {
      const who = t.getAttribute('data-target'); const v = t.value.trim() ? parseNum(t.value) : null;
      mutateSettings(s => { s.targets = Object.assign({}, state.r.targets, s.targets); if (v == null) delete s.targets[who]; else s.targets[who] = v; });
      return;
    }
    if (t.hasAttribute('data-rate')) {
      const c = t.getAttribute('data-rate'); const v = parseFloat(t.value.replace(',', '.'));
      mutateSettings(s => { s.rates = Object.assign({}, s.rates); if (isFinite(v) && v > 0) s.rates[c] = v; else delete s.rates[c]; });
      return;
    }
    if (t.hasAttribute('data-email')) {
      state.project.settings.ownerEmails = Object.assign({}, state.project.settings.ownerEmails, { [t.getAttribute('data-email')]: t.value.trim() });
      saveLocal();
      return;
    }
    if (t.hasAttribute('data-set-ui')) { state[t.getAttribute('data-set-ui')] = t.value; render(); return; }
    if (t.hasAttribute('data-pipeline')) {
      const on = $$('[data-pipeline]').filter(x => x.checked).map(x => x.getAttribute('data-pipeline'));
      if (!on.length) { t.checked = true; toast('Keep at least one pipeline', 'Untick the others instead.'); return; }
      mutateSettings(st => { if (on.length === r0().pipelines.length) delete st.pipelines; else st.pipelines = on; });
      return;
    }
    if (t.hasAttribute('data-alias')) {
      const k = t.getAttribute('data-alias');
      mutateSettings(st => { st.ownerAliases = Object.assign({}, st.ownerAliases); if (t.value) st.ownerAliases[k] = t.value; else delete st.ownerAliases[k]; });
      return;
    }
    if (t.hasAttribute('data-set')) {
      const key = t.getAttribute('data-set');
      mutateSettings(s => {
        if (key === 'from' || key === 'to') s[key] = t.value;
        else if (key === 'window.mode') s.window = Object.assign({}, s.window, { mode: t.value });
        else if (key === 'window.start' || key === 'window.end') s.window = Object.assign({ mode: 'custom' }, s.window, { [key.split('.')[1]]: t.value });
        else if (key === 'fyStart') s.fyStart = +t.value;
        else if (key === 'base') { s.base = t.value; }
        else if (key === 'commitAt' || key === 'bestAt') { const v = parseFloat(t.value); if (isFinite(v)) s[key] = Math.max(0, Math.min(100, v)) / 100; }
        else { const v = parseInt(t.value, 10); if (isFinite(v) && v > 0) s[key] = v; }
      });
    }
  }

  document.addEventListener('submit', e => {
    const f = e.target.closest('form.agree');
    if (!f) return;
    e.preventDefault();
    const key = f.getAttribute('data-agree');
    const val = n => (f.elements[n] ? f.elements[n].value.trim() : '');
    const entry = { close: val('close') || undefined, stage: val('stage') || undefined, amount: val('amount') ? parseNum(val('amount')) : undefined, nextStep: val('nextStep') || undefined, note: val('note') || undefined };
    Object.keys(entry).forEach(k => { if (entry[k] == null) delete entry[k]; });
    state.project.agreed = state.project.agreed || {};
    const r = state.r, d = r.B.deals.find(x => x.key === key);
    if (Object.keys(entry).length) {
      state.project.agreed[key] = Object.assign(entry, { on: r.B.date, name: d ? d.name : key, owner: d ? d.ownerName : '',
        was: d ? { close: d.close || '', stage: d.stageName, amount: d.amount, nextStep: d.nextStep || '' } : undefined });
      state.project.review = state.project.review || {};
      r.issues.filter(i => i.key === key && !state.project.review[i.id]).forEach(i => { state.project.review[i.id] = 'discussed'; });
    } else delete state.project.agreed[key];
    state.agreeOpen = null;
    recompute(); render(); backToAgree(key);
    toast('Change noted', 'Its checks count as discussed, and the change is in the CRM update file on the Review pack step.');
  });

  /* Drag and drop onto the drop zone (or anywhere on the Exports step). */
  ['dragenter', 'dragover'].forEach(ev => document.addEventListener(ev, e => {
    if (!e.dataTransfer || Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') < 0) return;
    e.preventDefault();
    const d = $('#drop'); if (d) d.classList.add('over');
  }));
  ['dragleave', 'drop'].forEach(ev => document.addEventListener(ev, e => {
    const d = $('#drop');
    if (ev === 'dragleave' && e.relatedTarget && document.contains(e.relatedTarget)) return;
    if (d) d.classList.remove('over');
    if (ev === 'drop' && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
      e.preventDefault();
      if (state.view !== 'exports') show('exports');
      readFiles(e.dataTransfer.files);
    }
  }));

  function saveProject() {
    const name = (state.sample ? 'what-moved-sample-review' : fileStem() + '-review') + '.json';
    if (download(name, WM.projectJSON(Object.assign({}, state.project, { saved: new Date().toISOString() })), 'application/json')) {
      toast('Review saved', name + ' holds your exports, settings and notes. Open it next week and add the new export.');
    }
  }

  /* Printing from the browser's own menu prints the pack too. */
  window.addEventListener('beforeprint', () => {
    const el = $('#view-pack');
    if (el.classList.contains('print-me') || !state.r || !state.r.ok) return;
    el.innerHTML = viewPack(state.r);
    el.hidden = false;
    el.classList.add('print-me');
    const done = () => { el.classList.remove('print-me'); window.removeEventListener('afterprint', done); render(); };
    window.addEventListener('afterprint', done);
  });
  function printPack() {
    const prev = state.view;
    if (prev !== 'pack') show('pack');
    const el = $('#view-pack');
    el.classList.add('print-me');
    const done = () => { el.classList.remove('print-me'); window.removeEventListener('afterprint', done); };
    window.addEventListener('afterprint', done);
    try { window.print(); } catch (e) { toast('Printing is blocked here', 'Open the app in its own tab to print.'); }
    setTimeout(done, 1000);
  }

  /* ------------------------------------------------------------ start */

  function start() {
    setProject(sampleProject(), true);
    const saved = store.get(AUTOSAVE);
    state.view = 'moved';
    render();
    if (saved) {
      try {
        const p = WM.readProject(saved);
        const t = $('#toast');
        t.innerHTML = '<strong>Pick up where you left off?</strong><span>Your last review is saved in this browser. </span><button type="button" class="link" id="resume">Open it</button>';
        t.classList.add('show');
        $('#resume').addEventListener('click', () => { setProject(p, false); show('moved'); t.classList.remove('show'); });
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => t.classList.remove('show'), 9000);
      } catch (e) { store.del(AUTOSAVE); }
    }
  }
  start();
  window.WhatMoved = { state, render, show, readFiles };
})();
