// Section 104: the interface. Everything here runs in the page; no file is ever uploaded.
(function () {
'use strict';
var S = S104;
var STORE_KEY = 'section-104-project';
var VIEWS = [
  { id: 'statements', n: 1, title: 'Statements' },
  { id: 'matching', n: 2, title: 'Matching' },
  { id: 'year', n: 3, title: 'Tax year' },
  { id: 'plan', n: 4, title: 'Before 5 April' },
  { id: 'out', n: 5, title: 'Take it with you' }
];
var RULE_CLASS = { 'same-day': 'same-day', '30-day': 'd30', pool: 'pool' };
var reduced = false;
try { reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { reduced = false; }

var state = { project: null, view: 'statements', year: '', asset: '', matchYear: '', pasteOpen: false, lastDone: null };
var R = null;

// ---------------------------------------------------------------- helpers
function $(id) { return document.getElementById(id); }
function h(tag, attrs) {
  var el = tag === 'svg' ? document.createElementNS('http://www.w3.org/2000/svg', 'svg') : document.createElement(tag);
  attrs = attrs || {};
  Object.keys(attrs).forEach(function (k) {
    var v = attrs[k];
    if (v === null || v === undefined || v === false) return;
    if (k === 'class') el.setAttribute('class', v);
    else if (k === 'text') el.textContent = v;
    else if (k === 'html') el.innerHTML = v;
    else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'style' && typeof v === 'object') Object.keys(v).forEach(function (s) { el.style.setProperty(s, v[s]); });
    else el.setAttribute(k, v === true ? '' : v);
  });
  for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
  return el;
}
function add(el, c) {
  if (c === null || c === undefined || c === false) return;
  if (Array.isArray(c)) { c.forEach(function (x) { add(el, x); }); return; }
  el.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c);
}
var money = function (v, whole) { return S.fmtMoney(v, whole ? { whole: true } : null); };
var qty = S.fmtQty;
function signed(v) { return h('span', { class: 'num ' + (v < 0 ? 'loss' : 'gain') }, money(v)); }
function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
function clone(o) { return JSON.parse(JSON.stringify(o)); }
function asOf() { return state.project.asOf || S.todayIso(); }
function store(p) {
  try { if (!p.sample && p.files && p.files.length) localStorage.setItem(STORE_KEY, JSON.stringify(p)); } catch (e) { /* storage can be unavailable inside a frame */ }
}
function stored() {
  try { var t = localStorage.getItem(STORE_KEY); return t ? JSON.parse(t) : null; } catch (e) { return null; }
}
function toast(msg) {
  var t = $('toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(function () { t.classList.remove('show'); }, 4200);
}
function download(name, text, type) {
  var blob = new Blob([text], { type: (type || 'text/csv') + ';charset=utf-8' });
  var url = URL.createObjectURL(blob);
  var a = h('a', { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1000);
}
function copyText(text, what) {
  function fallback() {
    var ta = h('textarea', { style: { position: 'fixed', left: '-9999px' } });
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); toast(what + ' copied. Paste it wherever you need it.'); } catch (e) { toast('Copying is blocked here: select the text and copy it yourself.'); }
    ta.remove();
  }
  try {
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(function () { toast(what + ' copied. Paste it wherever you need it.'); }, fallback);
    else fallback();
  } catch (e) { fallback(); }
}
function nowStamp() { var d = new Date(); return d.toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z'); }
// Trades read but not yet in pounds, because their exchange rate is missing.
function waiting() {
  var need = R.ledger.fxNeeded || {}, ccys = Object.keys(need), n = 0;
  ccys.forEach(function (c) { n += need[c].filter(function (t) { return t.kind === 'buy' || t.kind === 'sell'; }).length; });
  return { n: n, ccys: ccys };
}
function assetName(k) { var a = R.ledger.assets[k]; return a ? a.name : k; }

// ---------------------------------------------------------------- working it out
function recompute() {
  var t0 = Date.now();
  R = S.run(state.project, { asOf: asOf() });
  if (!state.year || !R.years[state.year]) state.year = R.focusYear;
  if (state.asset && !R.match.byAsset[state.asset]) state.asset = '';
  R.ms = Date.now() - t0;
}
// After an edit the figures update at once, but the view is redrawn only when the
// click or Tab that ended the edit has finished, so neither is lost.
var pointerBusy = false, renderDue = false, renderKeep = true, afterRender = [];
function changed(keepView, then) {
  recompute();
  store(state.project);
  renderHeader();
  renderKeep = renderKeep && !!keepView;
  if (then) afterRender.push(then);
  if (pointerBusy) { renderDue = true; return; }
  if (!renderDue) { renderDue = true; setTimeout(flushRender, 0); }
}
function flushRender() {
  if (!renderDue) return;
  renderDue = false;
  renderLanes();
  renderView(renderKeep);
  renderKeep = true;
  var fns = afterRender; afterRender = [];
  fns.forEach(function (f) { f(); });
}
function focusables(root) {
  return Array.prototype.filter.call(root.querySelectorAll('button, input, select, textarea, summary, a[href]'), function (n) { return !n.disabled && n.getClientRects().length > 0; });
}

// ---------------------------------------------------------------- header and hero
function renderHeader() {
  var p = state.project;
  $('bar-note').textContent = p.sample ? 'Sample investor (invented), as at ' + S.longDate(p.asOf) : (p.files.length ? 'Your project: ' + plural(p.files.length, 'file') + ', worked out on this device' : 'Your project: no files yet');
  var hd = $('hero-detail');
  if (hd) hd.innerHTML = S.headline(R, !!p.sample);
  renderOwe();
  var sy = $('see-year');
  if (sy) sy.hidden = !R.match.disposals.length;
  var hn = document.querySelector('.hero-note');
  if (hn) hn.textContent = p.sample ? 'The investor, holdings and prices in the sample are invented. Not tax advice: check the result against HMRC\'s helpsheet HS284.'
    : 'Your files are read on this device and never uploaded. Not tax advice: check the result against HMRC\'s helpsheet HS284.';
  var re = $('reopen-last'), last = stored();
  if (re) re.hidden = !(p.sample && last && last.files && last.files.length);
  var wt = $('win-title');
  if (wt) wt.textContent = 'Section 104 - ' + (p.sample ? 'Sample investor' : 'Your project');
  var sc = $('status-count'), c = R.counts;
  if (sc) sc.textContent = plural(c.files, 'file') + ', ' + plural(c.trades + waiting().n, 'trade') + ', ' + plural(c.disposals, 'sale');
  renderExample();
}
// What is owed and by when: a desk calendar leaf for the date and a digital readout for the sum.
function calendarLeaf(iso, what) {
  var d = S.shortDate(iso).split(' '), n = S.dayNum(iso) - S.dayNum(asOf());
  var away = n > 1 ? n + ' days away' : n === 1 ? 'tomorrow' : n === 0 ? 'today' : 'date passed';
  return h('div', { class: 'leaf-wrap' }, h('div', { class: 'leaf', role: 'img', 'aria-label': what + ' ' + S.longDate(iso) + ', ' + away },
    h('span', { class: 'lm' }, d[1]), h('span', { class: 'ld' }, d[0]), h('span', { class: 'ly' }, d[2])),
  h('span', { class: 'away', 'aria-hidden': 'true' }, away));
}
function readout(label, value) {
  return h('div', { class: 'readout' }, h('span', { class: 'rl' }, label), h('span', { class: 'fig' }, value));
}
function renderOwe() {
  var host = $('hero-owe'), y = R.years[R.focusYear];
  if (!host) return;
  host.innerHTML = '';
  host.hidden = !(y && y.disposals && !y.incomplete.length);
  if (host.hidden) return;
  if (y.mustReport) host.appendChild(calendarLeaf(y.deadline, 'Due by'));
  else if (y.net < 0) host.appendChild(calendarLeaf(y.lossDeadline, 'Claim the loss by'));
  host.appendChild(y.tax ? readout('Estimated tax for ' + y.year, money(y.tax.total)) : readout('Taxable gain for ' + y.year, money(y.taxable)));
}
// The matching window on the first screen: one sale, the one the 30-day and same-day
// rules reach furthest into, with its matches as a block bar.
function renderExample() {
  var host = $('hero-example'), lh = $('hero-ex-h');
  if (!host) return;
  host.innerHTML = '';
  if (lh) lh.textContent = state.project.sample ? 'One sale from the sample' : 'One sale from your files';
  var list = R.match.disposals.filter(function (d) { return d.taxYear === R.focusYear; });
  if (!list.length) list = R.match.disposals;
  if (!list.length) { host.appendChild(h('p', { class: 'muted small' }, 'Load your exports and one of your sales is shown here, matched.')); return; }
  // The sale whose gain the 30-day rule moves most; failing that one with a same-day match; failing that the first.
  var has = function (d, rule) { return d.matches.some(function (m) { return m.rule === rule; }); };
  var moves = function (d) { return has(d, '30-day') && d.poolOnlyGain !== null ? Math.abs(d.ruleEffect) : -1; };
  var d = list.reduce(function (best, x) { return moves(x) > moves(best) + 1e-9 ? x : best; }, list[0]);
  if (moves(d) < 0) d = list.filter(function (x) { return has(x, 'same-day'); })[0] || list[0];
  var by = {};
  d.matches.forEach(function (m) { by[m.rule] = (by[m.rule] || 0) + m.qty; });
  var bar = h('div', { class: 'mbar', role: 'img', 'aria-label': d.matches.map(function (m) { return qty(m.qty) + ' ' + S.RULE_LABEL[m.rule]; }).join(', ') });
  d.matches.forEach(function (m) { bar.appendChild(h('span', { class: RULE_CLASS[m.rule], style: { width: (m.qty / d.qty * 100) + '%' } })); });
  if (d.short) bar.appendChild(h('span', { class: 'short', style: { width: (d.short / d.qty * 100) + '%' } }));
  var parts = [['same-day', 'same day'], ['30-day', 'next 30 days'], ['pool', 'pool']].filter(function (r) { return by[r[0]]; }).map(function (r) {
    return h('li', { class: RULE_CLASS[r[0]] }, h('i', { 'aria-hidden': 'true' }), qty(by[r[0]]) + ' ' + r[1]);
  });
  if (d.short) parts.push(h('li', { class: 'short' }, h('i', { 'aria-hidden': 'true' }), qty(d.short) + ' not matched'));
  var moved = d.matches.some(function (m) { return m.rule === '30-day'; }) && d.poolOnlyGain !== null && Math.abs(d.ruleEffect) >= 0.01;
  host.appendChild(h('p', { class: 'ex-h' }, S.shortDate(d.date) + ': sold ' + qty(d.qty) + ' ' + d.assetName));
  if (!renderExample.shown && !reduced) bar.classList.add('fill');
  renderExample.shown = true;
  host.appendChild(bar);
  host.appendChild(h('ul', { class: 'ex-key' }, parts));
  host.appendChild(h('p', { class: 'ex-g' }, (d.gain < 0 ? 'Loss ' : 'Gain ') + money(Math.abs(d.gain)) + (moved ? '; with the pool alone it would be ' + money(d.poolOnlyGain) + '.' : '.')));
  host.appendChild(h('p', { class: 'ex-act' }, h('button', { type: 'button', class: 'btn small', onclick: function () { state.asset = d.asset; state.matchYear = d.taxYear; go('matching', true); } }, 'Show every sale')));
}

// ---------------------------------------------------------------- lanes
function laneStatus(id) {
  var c = R.counts;
  if (id === 'statements') return c.files ? plural(c.files, 'file') + ', ' + plural(c.trades + waiting().n, 'trade') : 'Start here';
  if (id === 'matching') return c.disposals ? plural(c.disposals, 'sale') + ' matched' : 'No sales yet';
  if (id === 'year') {
    var y = R.years[state.year];
    if (!y || !y.disposals) return 'Nothing yet';
    return state.year + ': ' + (y.incomplete.length ? 'not finished' : y.mustReport ? 'report by ' + S.shortDate(y.deadline).replace(/ \d{4}$/, '') : y.net < 0 ? 'a loss to claim' : 'nothing to pay');
  }
  if (id === 'plan') { var py = R.plan.year; return py ? money(py.aeaLeft, true) + ' allowance left' : 'Plan your sales'; }
  return 'CSV, print, calendar';
}
function renderLanes() {
  var list = $('tablist');
  list.innerHTML = '';
  VIEWS.forEach(function (v) {
    var sel = state.view === v.id;
    var flag = v.id === 'statements' && R.counts.blocks > 0;
    var b = h('button', { type: 'button', class: 'lane', role: 'tab', id: 'tab-' + v.id, 'aria-selected': sel ? 'true' : 'false', 'aria-controls': 'view-' + v.id, tabindex: sel ? '0' : '-1',
      onclick: function () { go(v.id, true); var t = $('tab-' + v.id); if (t) t.focus({ preventScroll: true }); }, onkeydown: laneKeys },
      h('span', { class: 'ln', 'aria-hidden': 'true' }, String(v.n)),
      h('span', null, h('span', { class: 'lt' }, v.title), h('span', { class: 'ls' }, laneStatus(v.id))),
      flag ? h('span', { class: 'flag', title: 'Something here needs fixing' }, h('span', { class: 'sr' }, 'needs fixing')) : null);
    list.appendChild(b);
  });
}
function laneKeys(e) {
  var i = VIEWS.map(function (v) { return v.id; }).indexOf(state.view);
  var j = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? VIEWS.length - 1 : -1;
  if (j < 0) return;
  e.preventDefault();
  j = (j + VIEWS.length) % VIEWS.length;
  go(VIEWS[j].id, false);
  $('tab-' + VIEWS[j].id).focus();
}
function go(id, scroll) {
  if (scroll) roll(document.querySelector('.win.app'), false);
  state.view = id;
  renderLanes();
  renderView();
  if (scroll) {
    // The tabs stick to the top of the screen, so where they belong is measured from the page under them.
    var top = Math.round($('views').getBoundingClientRect().top + window.pageYOffset - $('lanes').offsetHeight);
    if (window.pageYOffset > top + 4 || top - window.pageYOffset > window.innerHeight * 0.6) window.scrollTo({ top: top, behavior: reduced ? 'auto' : 'smooth' });
  }
}
// Bring something under the tabs, unless it is already in full view.
function reveal(el) {
  if (!el) return;
  var r = el.getBoundingClientRect(), under = $('lanes').offsetHeight + 10;
  if (r.top >= under && r.bottom <= window.innerHeight - 40) return;
  window.scrollTo({ top: Math.max(0, r.top + window.pageYOffset - under), behavior: reduced ? 'auto' : 'smooth' });
}
// What was made of the files, and anything to fix: where to look after adding one.
function showReading(focus) {
  var s = $('reading');
  reveal(s);
  var b = focus && s && s.querySelector('.sign button');
  if (b) b.focus({ preventScroll: true });
}

// ---------------------------------------------------------------- views
function renderView(keep) {
  var host = $('views');
  var old = host.querySelector('.view');
  var act = document.activeElement, key = act && act.getAttribute ? act.getAttribute('data-k') : null;
  var idx = old && act && old.contains(act) ? focusables(old).indexOf(act) : -1;
  var fn = { statements: viewStatements, matching: viewMatching, year: viewYear, plan: viewPlan, out: viewOut }[state.view];
  var el = h('section', { class: 'view', id: 'view-' + state.view, role: 'tabpanel', 'aria-labelledby': 'tab-' + state.view });
  fn(el);
  if (old && old.id === el.id && keep) {
    var was = foldKeys(old);
    foldKeys(el).forEach(function (f, i) { if (was[i] && was[i].key === f.key && was[i].el.open) f.el.open = true; });
  }
  if (old && old.parentNode === host) host.replaceChild(el, old); else host.appendChild(el);
  var back = key ? el.querySelector('[data-k="' + key + '"]') : null;
  if (!back && idx >= 0) back = focusables(el)[idx];
  if (back) back.focus({ preventScroll: true });
  // The row of holdings scrolls sideways on a phone: keep the chosen one in sight.
  var strip = el.querySelector('.holdings-pick'), on = strip && strip.querySelector('[aria-pressed="true"]');
  if (on) strip.scrollLeft = on.offsetLeft - strip.offsetLeft - 40;
  if (!keep && !reduced) { el.classList.add('entering'); setTimeout(function () { el.classList.remove('entering'); }, 400); }
  watchReveals(el);
}
// On a phone, long lists are folded behind one line that says what is in them.
function narrow() { return window.innerWidth <= 760; }
function tuck(label, body) {
  if (!narrow()) return body;
  return h('details', { class: 'fold tucked' }, h('summary', null, label), body);
}
// A fold is known by its words without the numbers, so it stays open when a figure in it changes.
function foldKeys(root) {
  return Array.prototype.map.call(root.querySelectorAll('details'), function (d) { var m = d.querySelector('summary'); return { el: d, key: (m ? m.textContent : '').replace(/[\d,.]+/g, '#') }; });
}
function head(title, intro, right) {
  return h('div', { class: 'view-head' }, h('h2', null, title), right || null, intro ? h('p', null, intro) : null);
}
function section(title, intro) {
  var s = h('div', { class: 'section reveal' + (title ? ' group' : '') });
  if (title) s.appendChild(h('h3', null, title));
  if (intro) s.appendChild(h('p', { class: 'section-intro' }, intro));
  for (var i = 2; i < arguments.length; i++) add(s, arguments[i]);
  return s;
}
function emptyState(text) {
  var w = waiting();
  if (w.n) return h('div', { class: 'panel tiled' }, h('p', null, h('b', null, plural(w.n, 'trade is', 'trades are') + ' waiting for an exchange rate.'), ' ' + (w.n === 1 ? 'It is' : 'They are') + ' priced in ' + w.ccys.join(' and ') + ', and gains are worked out in pounds.'),
    h('button', { type: 'button', class: 'btn rope', onclick: function () { go('statements', true); showReading(true); } }, 'Get the rates'));
  return h('div', { class: 'panel tiled' }, h('p', null, text), h('button', { type: 'button', class: 'btn rope', onclick: function () { go('statements', true); } }, 'Go to your statements'));
}

// ---- 1. Statements -------------------------------------------------------
function viewStatements(el) {
  var p = state.project;
  el.appendChild(head('Your statements', 'Add the exports from every account you sold from. Overlaps are fine: a repeated trade is counted once. ISAs and pensions are left out, as HMRC leaves them out.'));
  // Drop zone
  var drop = h('div', { class: 'drop', id: 'drop' },
    h('svg', { class: 'dicon', viewBox: '0 0 16 16', 'aria-hidden': 'true', html: '<use href="#px-folder"/>' }),
    h('div', null,
      h('h3', null, p.files.length ? 'Add more exports' : 'Drop your exports here'),
      h('p', { class: 'muted', style: { margin: '0' } }, 'CSV, text or Excel, from a broker, a share plan or a crypto exchange.'),
      h('div', { class: 'acts' },
        h('button', { type: 'button', class: 'btn rope', onclick: function () { $('file-input').click(); } }, 'Choose files'),
        h('button', { type: 'button', class: 'btn', 'aria-expanded': state.pasteOpen ? 'true' : 'false', onclick: function () { state.pasteOpen = !state.pasteOpen; renderView(true); } }, 'Paste text'),
        h('button', { type: 'button', class: 'btn ghost', onclick: function () { download('section-104-template.csv', S.templateCSV()); toast('Template saved: one row per trade. Fill it in and drop it back here.'); } }, 'Download the template'),
        p.sample ? null : h('button', { type: 'button', class: 'link', onclick: loadSample }, 'Back to the sample')),
      h('details', { class: 'fold reads' }, h('summary', null, 'What it can read'),
        h('ul', { class: 'plain' },
          h('li', null, h('b', null, 'Trades: '), 'Trading 212, Freetrade, Interactive Brokers, Hargreaves Lansdown, share plans (RSUs and ESPP), Coinbase, or any layout with a date, ticker, quantity and price.'),
          h('li', null, h('b', null, 'Trades in dollars: '), 'a Bank of England rates download, or get the rates here at the press of a button.'),
          h('li', null, h('b', null, 'Accumulation funds: '), 'the fund\'s distribution history.'),
          h('li', null, h('b', null, 'To check against: '), 'a holdings statement.')))));
  wireDrop(drop);
  var top = section(null, null, drop);
  if (state.pasteOpen) top.appendChild(pastePanel());
  el.appendChild(top);
  if (!p.files.length) {
    var last = stored();
    el.appendChild(section('Nothing loaded yet', 'Your files are read here, in this page, and never uploaded.',
      last && last.files && last.files.length ? h('p', null, h('button', { type: 'button', class: 'btn', onclick: function () { openProject(last, 'Reopened the project saved in this browser.'); } }, 'Reopen your last project (' + plural(last.files.length, 'file') + ')')) : null));
    return;
  }
  // Summary of what was read
  var c = R.counts, wait = waiting().n;
  var sum = h('div', { class: 'marker' },
    h('span', { class: 'fig' }, String(c.trades + wait)),
    h('span', { class: 'cap', html: '<strong>trades read</strong> in ' + plural(Object.keys(R.ledger.assets).filter(function (k) { return R.ledger.assets[k].taxable; }).length, 'holding') + ' from ' + plural(c.files, 'file') +
      (c.duplicates ? ', with ' + plural(c.duplicates, 'repeat') + ' counted once' : '') + (c.taxFree ? ' and ' + plural(c.taxFree, 'ISA or pension trade') + ' left out' : '') + '.' + (wait ? ' <strong>' + wait + ' waiting for an exchange rate.</strong>' : '') }));
  var read = section(null, null, sum, problemList());
  read.id = 'reading';
  el.appendChild(read);
  // Files
  var files = h('div', { class: 'files stagger' });
  R.reads.forEach(function (r, i) { files.appendChild(fileRow(r, i)); });
  el.appendChild(section('Files', 'What each file is, which account it belongs to and anything it could not read.', R.reads.length > 4 ? tuck('Show the ' + plural(R.reads.length, 'file'), h('div', { class: 'panel' }, files)) : h('div', { class: 'panel' }, files)));
  el.appendChild(section('What the files cover', null, tuck('Show the dates each account covers', coverageChart())));
  // What it decided
  var dec = R.ledger.decisions.slice();
  R.reads.forEach(function (r) {
    if (r.kind !== 'trades' || !r.dateOrder || !r.dateOrder.reason) return;
    if (r.dateOrder.order === 'mdy' || r.dateOrder.guessed || r.dateOrder.reason === 'set by you')
      dec.push({ text: r.name + ': dates read ' + (r.dateOrder.order === 'mdy' ? 'US style, month first' : 'UK style, day first') + (r.dateOrder.reason === 'set by you' ? ', as you chose.' : ' because ' + r.dateOrder.reason + '.'), file: r.name });
  });
  if (dec.length || R.ledger.suggestions.length) {
    var dl = h('ul', { class: 'list stagger' });
    dec.forEach(function (d) {
      var undo = null;
      if (d.undo === 'separate') undo = h('button', { type: 'button', class: 'btn small ghost', onclick: function () { (p.manual.separate = p.manual.separate || []).push(d.keys); changed(true); toast('Kept as separate holdings.'); } }, 'Keep them separate');
      if (d.undo === 'unmerge') undo = h('button', { type: 'button', class: 'btn small ghost', onclick: function () { p.manual.merges = (p.manual.merges || []).filter(function (m) { return !(m[0] === d.keys[1] && m[1] === d.keys[0]); }); changed(true); } }, 'Undo');
      if (d.file) undo = dateOrderPick(d.file);
      dl.appendChild(h('li', { class: 'problem info' }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, d.text), undo));
    });
    if (R.ledger.duplicates.length) {
      var dups = h('ul', { class: 'list small' }, R.ledger.duplicates.slice(0, 80).map(function (d) {
        var t = d.txn;
        var txt = t.kind === 'split' ? 'The ' + qty(t.ratio) + ' for 1 split of ' + assetName(t.asset) + ' on ' + S.shortDate(t.date) + ' is in ' + t.file + ' and ' + d.of.file + ' (dated ' + S.shortDate(d.of.date) + ' there).'
          : S.shortDate(t.date) + ': ' + (t.kind === 'buy' ? 'bought ' : 'sold ') + qty(t.qty) + ' ' + assetName(t.asset) + ', in ' + t.file + ' line ' + t.line + ' and ' + d.of.file + ' line ' + d.of.line + '.';
        return h('li', { class: 'problem info' }, h('span', { style: { flex: '1' } }, txt),
          t.kind === 'split' ? null : h('button', { type: 'button', class: 'btn small ghost', onclick: function () { p.manual.keep = p.manual.keep || {}; p.manual.keep[t.id] = true; changed(true); toast('Both trades counted.'); } }, 'They are two trades'));
      }));
      dl.appendChild(h('li', null, h('details', { class: 'fold', style: { 'border-top': '0', margin: '0', padding: '0' } }, h('summary', null, 'Show the ' + plural(R.ledger.duplicates.length, 'repeat') + ' counted once'), dups)));
    }
    R.ledger.suggestions.forEach(function (s) {
      dl.appendChild(h('li', { class: 'problem warn' }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, '"' + s.aName + '" might be the same holding as ' + s.bName + '.'),
        h('button', { type: 'button', class: 'btn small', onclick: function () { (p.manual.merges = p.manual.merges || []).push([s.b, s.a, s.aName]); changed(true); toast('Treated as one holding.'); } }, 'Same holding')));
    });
    el.appendChild(section('What it decided for you', 'Messy files are tidied without asking. Each decision is listed so you can change it.', tuck('Show the ' + plural(dec.length + R.ledger.suggestions.length, 'decision'), h('div', { class: 'panel' }, dl))));
  }
  if (Object.keys(R.ledger.assets).some(function (k) { return R.ledger.assets[k].taxable; })) el.appendChild(holdingsSection());
  el.appendChild(correctionsSection());
  if (R.reconcile.length) el.appendChild(reconcileSection());
}
function problemList() {
  var probs = R.problems.filter(function (x) { return x.level !== 'info' || /transfer/i.test(x.text); });
  if (!probs.length) return h('div', { class: 'sign' }, h('span', { class: 'st' }, 'Every file was read and every sale is matched.'), h('p', null, 'Check the decisions below, then go on to the matching.'));
  var ul = h('ul', { class: 'list' });
  probs.sort(function (a, b) { var o = { block: 0, warn: 1, info: 2 }; return o[a.level] - o[b.level]; }).forEach(function (x) {
    var act = null;
    if (x.where === 'rates' && x.ccy) act = h('div', null, fxOnline(x.ccy), h('span', { class: 'form-row', style: { 'max-width': '360px' } }, fxFallback(x.ccy)));
    if (x.where === 'match' && x.asset) act = h('button', { type: 'button', class: 'btn small', onclick: function () { addOpeningFor(x.asset); } }, 'Add an opening position');
    ul.appendChild(h('li', { class: 'problem ' + x.level }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, x.text, act ? h('div', { style: { 'margin-top': '8px' } }, act) : null)));
  });
  var blocks = probs.filter(function (x) { return x.level === 'block'; }).length;
  return h('div', { class: 'sign ' + (blocks ? 'block' : 'must') }, h('span', { class: 'st' }, blocks ? plural(blocks, 'thing') + ' to fix before the figures are final' : 'Worth a look'), h('div', { style: { 'grid-column': '1 / -1' } }, ul));
}
// Fetch the Bank of England's daily rates, only on a press. Nothing about the trades is sent.
function fxOnline(ccy) {
  var req = S.ratesRequest(ccy, ((R.ledger.fxNeeded || {})[ccy] || []).map(function (t) { return t.date; }), S.todayIso());
  if (!req || !window.fetch) return null;
  // What went wrong is kept, so a redraw while the answer is on its way does not lose it.
  var tried = (state.fxTried = state.fxTried || {})[ccy];
  var said = h('p', { class: 'hint small', role: 'status', style: { margin: '4px 0 12px' } }, tried || 'Needs the internet. Asks frankfurter.dev for the Bank of England\'s ' + ccy + ' rates for ' + req.years + '. Only the currency and those years are sent, never your trades.');
  var btn = h('button', { type: 'button', class: 'btn', onclick: function () {
    btn.disabled = true; btn.textContent = 'Asking for the rates\u2026';
    var stop = window.AbortController ? new AbortController() : null, late = setTimeout(function () { if (stop) stop.abort(); }, 20000);
    fetch(req.url, { credentials: 'omit', referrerPolicy: 'no-referrer', signal: stop ? stop.signal : undefined }).then(function (r) {
      if (!r.ok) throw new Error(r.status === 429 ? 'busy' : 'refused');
      return r.json();
    }).then(function (data) {
      var file = S.ratesAnswer(req, data);
      if (!file) throw new Error('refused');
      clearTimeout(late);
      delete state.fxTried[ccy];
      addFiles([file]);
      toast('Added ' + file.count + ' daily ' + ccy + ' rates from the Bank of England.');
    }).catch(function (e) {
      clearTimeout(late);
      btn.disabled = false; btn.textContent = 'Try again';
      said.textContent = state.fxTried[ccy] = e && e.message === 'busy' ? 'The rates service is busy. Wait a minute and try again.'
        : e && e.message === 'refused' ? 'The Bank of England has no daily ' + ccy + ' rates there. Use a rates file or type one rate instead.'
          : 'The rates could not be fetched. Check your connection, or use a rates file or type one rate instead.';
      if (!btn.isConnected) renderView(true);
    });
  } }, tried ? 'Try again' : 'Get the Bank of England\'s daily rates');
  return h('div', null, btn, said);
}
function fxFallback(ccy) {
  var man = state.project.manual;
  var inp = h('input', { type: 'number', step: '0.0001', min: '0', placeholder: ccy + ' per pound, e.g. 1.27', 'aria-label': 'One ' + ccy + ' rate to use for every trade', value: (man.fx && man.fx[ccy]) || '' });
  return [h('label', { class: 'field' }, h('span', { class: 'hint' }, 'Or use one rate for now (' + ccy + ' per £1)'), inp),
    h('button', { type: 'button', class: 'btn small', onclick: function () { var v = parseFloat(inp.value); if (!(v > 0)) { toast('Type a rate such as 1.27.'); return; } man.fx = man.fx || {}; man.fx[ccy] = v; changed(true); toast('Using ' + v + ' ' + ccy + ' to the pound until you add daily rates.'); } }, 'Use this rate')];
}
function dateOrderPick(file) {
  var st = state.project.settings;
  var cur = ((st.files || {})[file] || {}).dateOrder || '';
  var sel = h('select', { 'aria-label': 'How dates in ' + file + ' are written', style: { width: 'auto' }, onchange: function () { setFileOpt(file, 'dateOrder', sel.value || undefined); } },
    h('option', { value: '' }, 'Decide for me'), h('option', { value: 'dmy' }, 'Day first (UK)'), h('option', { value: 'mdy' }, 'Month first (US)'));
  sel.value = cur;
  return sel;
}
function setFileOpt(file, key, val) {
  var st = state.project.settings;
  st.files = st.files || {};
  st.files[file] = st.files[file] || {};
  if (val === undefined) delete st.files[file][key]; else st.files[file][key] = val;
  changed(true);
}
function fileRow(r, i) {
  var p = state.project;
  var bits = [];
  if (r.kind === 'trades') bits.push(r.layoutLabel, plural(r.txns.length, 'line') + ' read' + (r.cash ? ', ' + plural(r.cash, 'cash line') + ' passed over' : ''));
  if (r.kind === 'rates') bits.push(r.layoutLabel, (r.rateCount || 0) + ' rates for ' + (r.currencies || []).join(', '));
  if (r.kind === 'holdings') bits.push(r.layoutLabel + (r.statementDate ? ' at ' + S.shortDate(r.statementDate) : ''), plural(r.holdings.length, 'holding'));
  if (r.kind === 'prices') bits.push(r.layoutLabel, plural(r.prices.length, 'price') + ', used in Before 5 April');
  var ctrls = h('div', { class: 'fc' });
  if (r.kind === 'trades' && r.account) {
    var sel = h('select', { 'aria-label': 'Account type for ' + r.name, onchange: function () { p.accounts[r.name] = Object.assign({}, p.accounts[r.name] || {}, { type: sel.value }); changed(true); toast(sel.value === 'GIA' ? 'Counted as a general account.' : 'Treated as tax-free and left out of the gains.'); } },
      h('option', { value: 'GIA' }, 'General account (taxable)'), h('option', { value: 'ISA' }, 'ISA (tax-free)'), h('option', { value: 'SIPP' }, 'Pension (tax-free)'));
    sel.value = r.account.type;
    add(ctrls, r.account.taxFree ? h('span', { class: 'pill isa' }, 'Left out') : null);
    add(ctrls, sel);
  }
  if (r.kind === 'holdings') {
    var labels = {};
    R.reads.forEach(function (x) { if (x.kind === 'trades' && x.account) labels[x.account.label] = 1; });
    var hs = h('select', { 'aria-label': 'Which account ' + r.name + ' covers', onchange: function () { p.accounts[r.name] = { matches: hs.value }; changed(true); } },
      h('option', { value: '' }, 'All accounts'), Object.keys(labels).map(function (l) { return h('option', { value: l }, l); }));
    hs.value = r.matchAccount || '';
    add(ctrls, h('span', { class: 'hint muted small' }, 'Checks'));
    add(ctrls, hs);
  }
  add(ctrls, h('button', { type: 'button', class: 'btn small ghost', 'aria-label': 'Remove ' + r.name, onclick: function () { removeFile(r.name); } }, 'Remove'));
  var extra = h('div', { class: 'fx' });
  if (r.error) extra.appendChild(h('p', { class: 'loss', style: { margin: '4px 0' } }, r.error));
  if (r.notes.length) extra.appendChild(h('p', { class: 'muted small', style: { margin: '2px 0' } }, r.notes.join(' ')));
  if (r.skipped.length) {
    var d = h('details', { class: 'fold' }, h('summary', null, plural(r.skipped.length, 'row') + ' it could not read'),
      h('ul', { class: 'list small' }, r.skipped.slice(0, 100).map(function (s) { return h('li', null, h('b', null, 'Line ' + s.line + ': '), s.reason, h('div', { class: 'muted' }, s.raw)); })));
    extra.appendChild(d);
  }
  if (r.kind === 'unknown' || r.layout === 'generic' || (r.kind === 'trades' && r.error)) add(extra, mappingFold(r));
  return h('div', { class: 'file' + (r.error ? ' err' : ''), style: { '--i': i } },
    h('div', null, h('div', { class: 'fn' }, r.name), h('div', { class: 'fl' }, bits.join(' · '), r.account && r.kind === 'trades' ? ' · ' + r.account.label + (r.account.source && r.account.source !== 'you' && r.account.source !== 'assumed' ? ' (from ' + r.account.source + ')' : '') : '')),
    ctrls, extra);
}
// Choose the columns yourself: pick from the headings the file actually has.
function mappingFold(r) {
  var f = state.project.files.filter(function (x) { return x.name === r.name; })[0];
  if (!f) return null;
  var rows = S.parseCSV(f.text).rows.filter(function (x) { return x.cells.filter(function (c) { return String(c).trim(); }).length >= 3; });
  if (!rows.length) return null;
  var heads = r.headers && r.headers.length ? r.headers : rows[0].cells.map(function (c) { return String(c).trim(); });
  var cur = ((state.project.settings.files || {})[r.name] || {}).mapping || {};
  var fields = [['date', 'Date'], ['side', 'Buy or sell'], ['asset', 'Ticker or symbol'], ['name', 'Name'], ['qty', 'Quantity'], ['price', 'Price'], ['priceCcy', 'Currency'], ['total', 'Total in pounds'], ['fees', 'Fees']];
  var sels = {};
  var grid = h('div', { class: 'form-row' }, fields.map(function (fd) {
    var s = h('select', null, h('option', { value: '' }, 'Not in this file'), heads.filter(Boolean).map(function (x) { return h('option', { value: x }, x); }));
    s.value = cur[fd[0]] || '';
    sels[fd[0]] = s;
    return h('label', { class: 'field' }, fd[1], s);
  }));
  return h('details', { class: 'fold', open: r.error ? true : null }, h('summary', null, 'Choose the columns yourself'),
    h('p', { class: 'muted small' }, 'Pick which column holds each thing. A quantity below zero counts as a sale when there is no buy or sell column.'),
    grid,
    h('p', { style: { 'margin-top': '12px' } }, h('button', { type: 'button', class: 'btn small rope', onclick: function () {
      var m = {}; Object.keys(sels).forEach(function (k) { if (sels[k].value) m[k] = sels[k].value; });
      if (!m.date || !m.qty || !(m.asset || m.name)) { toast('Choose at least the date, the quantity and the ticker or name.'); return; }
      setFileOpt(r.name, 'mapping', m); toast('Read ' + r.name + ' with your columns.');
    } }, 'Read it this way'), ' ', Object.keys(cur).length ? h('button', { type: 'button', class: 'btn small ghost', onclick: function () { setFileOpt(r.name, 'mapping', undefined); } }, 'Go back to automatic') : null));
}
function holdingsSection() {
  var p = state.project;
  var rows = Object.keys(R.ledger.assets).filter(function (k) { return R.ledger.assets[k].taxable; }).map(function (k) {
    var a = R.ledger.assets[k];
    var trades = R.ledger.trades.filter(function (t) { return t.asset === k && t.kind !== 'split'; }).length;
    var sales = R.match.disposals.filter(function (d) { return d.asset === k; }).length;
    var nm = h('input', { type: 'text', value: a.name, 'aria-label': 'Name for ' + a.name, onchange: function (e) { p.manual.names = p.manual.names || {}; p.manual.names[k] = e.target.value; changed(true); } });
    return h('tr', null, h('td', { class: 'wide' }, nm), h('td', { 'data-l': 'Ticker' }, a.ticker || ''), h('td', { class: 'small muted', 'data-l': 'ISIN' }, a.isin || (a.cls === 'crypto' ? 'Cryptoasset' : '')), h('td', { class: 'small wide', 'data-l': 'Accounts' }, a.accounts.join(', ')), h('td', { class: 'r', 'data-l': 'Trades' }, String(trades)), h('td', { class: 'r', 'data-l': 'Sales' }, String(sales)));
  });
  return section('Holdings', 'Each holding is one Section 104 pool, however many accounts it is held in. Rename any whose file gave only a ticker.',
    tuck('Show the ' + plural(rows.length, 'holding'), h('div', { class: 'tablewrap' }, h('table', { class: 'grid stack-sm' }, h('thead', null, h('tr', null, h('th', null, 'Holding'), h('th', null, 'Ticker'), h('th', null, 'ISIN'), h('th', null, 'Accounts'), h('th', { class: 'r' }, 'Trades'), h('th', { class: 'r' }, 'Sales'))), h('tbody', null, rows)))));
}
function addOpeningFor(assetKey) {
  state.openingFor = assetKey;
  renderView(true);
  var el = $('opening-qty');
  if (el) { el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center' }); el.focus(); }
}
function correctionsSection() {
  var p = state.project, man = p.manual;
  var assets = Object.keys(R.ledger.assets).filter(function (k) { return R.ledger.assets[k].taxable; });
  var opts = function () { return [h('option', { value: '' }, 'A holding not in the files')].concat(assets.map(function (k) { return h('option', { value: k }, R.ledger.assets[k].name); })); };
  // Opening positions
  var oList = (man.openings || []).map(function (o, i) {
    return h('li', { class: 'problem info' }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, h('b', null, qty(o.qty) + ' ' + (o.asset ? assetName(o.asset) : o.name)), ' bought on or before ' + S.shortDate(o.date) + ' for ' + money(o.cost) + (o.note ? '. ' + o.note : '')),
      h('button', { type: 'button', class: 'btn small ghost', onclick: function () { man.openings.splice(i, 1); changed(true); } }, 'Remove'));
  });
  var oa = h('select', { 'aria-label': 'Holding' }, opts());
  oa.value = state.openingFor || '';
  var on = h('input', { type: 'text', placeholder: 'Name, as on the statement', 'aria-label': 'Name of a holding not in the files' });
  var od = h('input', { type: 'date', 'aria-label': 'Date bought' });
  var oq = h('input', { type: 'number', step: 'any', min: '0', id: 'opening-qty', 'aria-label': 'Quantity' });
  var oc = h('input', { type: 'number', step: '0.01', min: '0', 'aria-label': 'Total cost in pounds, with fees' });
  var oForm = h('div', { class: 'form-row' },
    h('label', { class: 'field' }, 'Holding', oa), h('label', { class: 'field' }, 'Or its name', on), h('label', { class: 'field' }, 'Bought on', od),
    h('label', { class: 'field' }, 'Quantity', oq), h('label', { class: 'field' }, 'Cost in £, with fees', oc),
    h('button', { type: 'button', class: 'btn rope', onclick: function () {
      var o = { id: 'o' + Date.now(), asset: oa.value, name: oa.value ? '' : on.value.trim(), date: od.value, qty: parseFloat(oq.value), cost: parseFloat(oc.value) };
      if (!o.date || !(o.qty > 0) || !(o.cost >= 0) || (!o.asset && !o.name)) { toast('Give the holding, the date, the quantity and the cost.'); return; }
      (man.openings = man.openings || []).push(o); state.openingFor = ''; changed(true); toast('Opening position added: ' + qty(o.qty) + ' ' + (o.asset ? assetName(o.asset) : o.name) + '.');
    } }, 'Add'));
  // Splits
  var sList = (man.splits || []).map(function (s, i) {
    return h('li', { class: 'problem info' }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, assetName(s.asset) + ': split ' + qty(s.ratio) + ' for 1 on ' + S.shortDate(s.date)),
      h('button', { type: 'button', class: 'btn small ghost', onclick: function () { man.splits.splice(i, 1); changed(true); } }, 'Remove'));
  });
  var sa = h('select', { 'aria-label': 'Holding that split' }, assets.map(function (k) { return h('option', { value: k }, R.ledger.assets[k].name); }));
  var sd = h('input', { type: 'date', 'aria-label': 'Date of the split' });
  var sn = h('input', { type: 'number', step: 'any', min: '0', placeholder: 'New', 'aria-label': 'New shares' });
  var so = h('input', { type: 'number', step: 'any', min: '0', placeholder: 'Old', value: '1', 'aria-label': 'For each old shares' });
  var sForm = h('div', { class: 'form-row' }, h('label', { class: 'field' }, 'Holding', sa), h('label', { class: 'field' }, 'Date', sd),
    h('label', { class: 'field' }, 'New shares', sn), h('label', { class: 'field' }, 'For every old', so),
    h('button', { type: 'button', class: 'btn', onclick: function () {
      var n = parseFloat(sn.value), o = parseFloat(so.value);
      if (!sa.value || !sd.value || !(n > 0) || !(o > 0)) { toast('Give the holding, the date and the ratio, such as 4 new for 1 old.'); return; }
      (man.splits = man.splits || []).push({ id: 's' + Date.now(), asset: sa.value, date: sd.value, ratio: n / o }); changed(true); toast('Split added.');
    } }, 'Add split'));
  // Accumulation fund income added to cost
  var iList = (man.income || []).map(function (o, i) {
    return h('li', { class: 'problem info' }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, assetName(o.asset) + ': ' + (o.perUnit ? (Math.round(o.perUnit * 1e6) / 1e4) + 'p a unit' : money(o.amount)) + ' on ' + S.shortDate(o.date)),
      h('button', { type: 'button', class: 'btn small ghost', onclick: function () { man.income.splice(i, 1); changed(true); } }, 'Remove'));
  });
  var ia = h('select', { 'aria-label': 'Fund' }, assets.map(function (k) { return h('option', { value: k }, R.ledger.assets[k].name); }));
  var idt = h('input', { type: 'date', 'aria-label': 'Ex-dividend date' });
  var ip = h('input', { type: 'number', step: 'any', min: '0', placeholder: 'e.g. 3.1', 'aria-label': 'Pence per unit' });
  var it = h('input', { type: 'number', step: '0.01', min: '0', placeholder: 'or a total', 'aria-label': 'Total in pounds' });
  var iForm = h('div', { class: 'form-row' }, h('label', { class: 'field' }, 'Fund', ia), h('label', { class: 'field' }, 'Ex-dividend date', idt),
    h('label', { class: 'field' }, 'Pence per unit', ip), h('label', { class: 'field' }, 'Or total £', it),
    h('button', { type: 'button', class: 'btn', onclick: function () {
      var pu = parseFloat(ip.value), tot = parseFloat(it.value);
      if (!ia.value || !idt.value || !(pu > 0 || tot > 0)) { toast('Give the fund, the ex-dividend date and the pence per unit (or the total).'); return; }
      (man.income = man.income || []).push({ id: 'i' + Date.now(), asset: ia.value, date: idt.value, perUnit: pu > 0 ? pu / 100 : null, amount: pu > 0 ? null : tot }); changed(true); toast('Income added to the cost of ' + assetName(ia.value) + '.');
    } }, 'Add income'));
  // Share exchanges: takeovers paid in shares, new tickers, fund conversions
  var xList = (man.reorgs || []).map(function (o, i) {
    return h('li', { class: 'problem info' }, h('span', { class: 'dot' }), h('span', { style: { flex: '1' } }, 'On ' + S.shortDate(o.date) + ' the old holding became ' + (o.to ? assetName(o.to) : (o.toName || o.toTicker)) + ', ' + qty(o.ratio) + ' new for each old'),
      h('button', { type: 'button', class: 'btn small ghost', onclick: function () { man.reorgs.splice(i, 1); changed(true); } }, 'Remove'));
  });
  var xf = h('select', { 'aria-label': 'Old holding' }, assets.map(function (k) { return h('option', { value: k }, R.ledger.assets[k].name); }));
  var xt = h('select', { 'aria-label': 'New holding' }, h('option', { value: '' }, 'A new holding'), assets.map(function (k) { return h('option', { value: k }, R.ledger.assets[k].name); }));
  var xtk = h('input', { type: 'text', placeholder: 'New ticker', 'aria-label': 'New ticker' });
  var xd = h('input', { type: 'date', 'aria-label': 'Date of the exchange' });
  var xr = h('input', { type: 'number', step: 'any', min: '0', value: '1', 'aria-label': 'New shares for each old' });
  var xForm = h('div', { class: 'form-row' }, h('label', { class: 'field' }, 'Old holding', xf), h('label', { class: 'field' }, 'Became', xt), h('label', { class: 'field' }, 'New ticker, if new', xtk),
    h('label', { class: 'field' }, 'On', xd), h('label', { class: 'field' }, 'New shares for each old', xr),
    h('button', { type: 'button', class: 'btn', onclick: function () {
      var r = parseFloat(xr.value);
      if (!xf.value || !xd.value || !(r > 0) || (!xt.value && !xtk.value.trim()) || xt.value === xf.value) { toast('Give the old holding, what it became, the date and the ratio.'); return; }
      (man.reorgs = man.reorgs || []).push({ id: 'x' + Date.now(), from: xf.value, to: xt.value, toTicker: xtk.value.trim(), toName: xtk.value.trim(), date: xd.value, ratio: r }); changed(true); toast('Share exchange added: one pool from now on.');
    } }, 'Add exchange'));
  var nCor = (man.openings || []).length + (man.splits || []).length + (man.income || []).length + (man.reorgs || []).length;
  var needed = R.problems.some(function (x) { return x.where === 'match'; }) || state.openingFor;
  return section('Corrections', null, h('details', { class: 'fold', open: needed ? true : null, style: { 'border-top': '0', 'margin-top': '0' } },
    h('summary', null, nCor ? plural(nCor, 'correction') + ' entered. Add an opening position, a split, fund income or a takeover' : 'Add an opening position, a split, fund income or a takeover'),
    h('p', { class: 'section-intro' }, 'For what the files cannot tell: shares bought before your first export, splits your broker did not list, income kept in accumulation funds, and takeovers paid in shares.'),
    h('div', { class: 'cols' },
      h('div', { class: 'panel' }, h('h3', null, 'Opening positions'), h('p', { class: 'muted small' }, 'Shares you held before the earliest export, at their total cost (from an old contract note or statement).'),
        oList.length ? h('ul', { class: 'list' }, oList) : null, oForm),
      h('div', { class: 'panel' }, h('h3', null, 'Splits and consolidations'), h('p', { class: 'muted small' }, 'Splits in Trading 212 and Interactive Brokers files are found for you.'),
        sList.length ? h('ul', { class: 'list' }, sList) : null, sForm)),
    h('div', { class: 'cols', style: { 'margin-top': '24px' } },
      h('div', { class: 'panel' }, h('h3', null, 'Accumulation fund income'), h('p', { class: 'muted small' }, 'Income kept in accumulation units is taxed as income and added to the cost of your units, so it is not taxed again as a gain. Drop in the fund\'s distribution history (ex-dividend dates and pence per unit) and it is worked out for the units you held, or add one here.'),
        iList.length ? h('ul', { class: 'list' }, iList) : null, iForm),
      h('div', { class: 'panel' }, h('h3', null, 'Takeovers and new tickers'), h('p', { class: 'muted small' }, 'When shares are swapped for shares of another company (or a fund converts to a new class), there is no sale: the pool and its cost carry over to the new holding.'),
        xList.length ? h('ul', { class: 'list' }, xList) : null, xForm))));
}
function reconcileSection() {
  return section('Checked against your statements', 'What each holdings statement says you own, against what your files add up to on that date. A difference means a missing export or a transfer.',
    R.reconcile.map(function (rc) {
      return h('div', { style: { 'margin-bottom': '18px' } }, h('p', { class: 'small muted', style: { margin: '0 0 6px' } }, rc.file + ': ' + rc.account + ', ' + S.shortDate(rc.asOf)),
        h('div', { class: 'tablewrap' }, h('table', { class: 'grid stack-sm' },
        h('caption', { class: 'sr' }, rc.file),
        h('thead', null, h('tr', null, h('th', null, 'Holding'), h('th', { class: 'r' }, 'Statement'), h('th', { class: 'r' }, 'Your files'), h('th', null, ''))),
        h('tbody', null, rc.rows.map(function (x) {
          return h('tr', null, h('td', { class: 'wide' }, x.name), h('td', { class: 'r num', 'data-l': 'Statement' }, qty(x.statement)), h('td', { class: 'r num', 'data-l': 'Your files' }, qty(x.files)), h('td', { class: 'wide' }, h('span', { class: 'pill ' + (x.ok ? 'ok' : 'bad') }, x.ok ? 'Agrees' : 'Differs'), x.ok ? null : h('div', { class: 'small muted' }, x.text)));
        })))));
    }));
}
function pastePanel() {
  var ta = h('textarea', { 'aria-label': 'Pasted export', placeholder: 'Paste rows copied from a spreadsheet or a broker page, with the heading row first.' });
  var nm = h('input', { type: 'text', value: 'pasted-' + (state.project.files.length + 1) + '.csv', 'aria-label': 'Name for the pasted text' });
  return h('div', { class: 'panel', style: { 'margin-top': '14px' } }, h('label', { class: 'field' }, 'Pasted text', ta),
    h('div', { class: 'form-row', style: { 'margin-top': '10px' } }, h('label', { class: 'field' }, 'Call it', nm),
      h('button', { type: 'button', class: 'btn rope', onclick: function () { if (!ta.value.trim()) { toast('Paste something first.'); return; } addFiles([{ name: nm.value.trim() || 'pasted.csv', text: ta.value }]); state.pasteOpen = false; } }, 'Read it')));
}

// ---- 2. Matching ---------------------------------------------------------
function viewMatching(el) {
  el.appendChild(head('Every sale, matched', 'Each bar is one sale, coloured by where its cost came from: the same day, the next 30 days, or the pool of everything bought before.'));
  if (!R.match.disposals.length) { el.appendChild(emptyState('There are no sales in your files yet.')); return; }
  var keyRow = h('p', { class: 'key' }, h('span', null, h('i', { style: { background: 'var(--blue)' } }), 'Same day'), h('span', null, h('i', { style: { background: 'var(--rope)' } }), 'Next 30 days'), h('span', null, h('i', { style: { background: 'var(--glow)' } }), 'Section 104 pool'), h('span', null, h('i', { style: { background: 'var(--red)' } }), 'Not matched'));
  var chips = h('div', { class: 'holdings-pick', role: 'group', 'aria-label': 'Holding' });
  var counts = {};
  if (!state.matchYear) state.matchYear = R.focusYear;
  R.match.disposals.forEach(function (d) { if (state.matchYear === 'all' || d.taxYear === state.matchYear) counts[d.asset] = (counts[d.asset] || 0) + 1; });
  var total = 0; Object.keys(counts).forEach(function (k) { total += counts[k]; });
  chips.appendChild(h('button', { type: 'button', class: 'chip', 'aria-pressed': state.asset ? 'false' : 'true', onclick: function () { state.asset = ''; renderView(true); } }, 'All holdings', h('span', { class: 'c' }, String(total))));
  Object.keys(R.match.byAsset).sort(function (a, b) { return (counts[b] || 0) - (counts[a] || 0); }).forEach(function (k) {
    chips.appendChild(h('button', { type: 'button', class: 'chip', 'aria-pressed': state.asset === k ? 'true' : 'false', onclick: function () { state.asset = k; renderView(true); } }, assetName(k), h('span', { class: 'c' }, String(counts[k] || 0))));
  });
  if (!state.matchYear) state.matchYear = R.focusYear;
  var ys = h('select', { 'aria-label': 'Tax year', style: { width: 'auto' }, onchange: function () { state.matchYear = ys.value; renderView(true); } }, h('option', { value: 'all' }, 'Every tax year'), R.yearList.map(function (y) { return h('option', { value: y }, y); }));
  ys.value = state.matchYear;
  el.appendChild(section(null, null, chips, h('div', { class: 'form-row', style: { 'max-width': '520px', 'margin-bottom': '8px' } }, h('label', { class: 'field' }, 'Tax year', ys))));
  if (state.asset) {
    var res = R.match.byAsset[state.asset];
    el.appendChild(section('The pool for ' + assetName(state.asset), null, poolChart(res)));
  }
  var list = R.match.disposals.filter(function (d) { return (!state.asset || d.asset === state.asset) && (state.matchYear === 'all' || d.taxYear === state.matchYear); });
  var caught = list.filter(function (d) { return d.matches.some(function (m) { return m.rule === '30-day'; }); });
  var moved = caught.reduce(function (a, d) { return a + d.ruleEffect; }, 0);
  if (list.length) el.appendChild(section(null, null, h('div', { class: 'marker' }, h('span', { class: 'fig dark' }, String(caught.length)),
    h('span', { class: 'cap', html: caught.length ? '<strong>' + esc(plural(caught.length, 'sale')) + ' caught by the 30-day rule</strong> ' + (state.matchYear === 'all' ? 'in all' : 'in ' + esc(state.matchYear)) + ', moving ' + esc(money(Math.abs(moved))) + (moved < 0 ? ' off' : ' onto') + ' the gains compared with the pool alone. Their yellow bars show the shares bought afterwards.' : '<strong>sales caught by the 30-day rule</strong> here: each one is matched with the same day or the pool.' }))));
  var box = h('div', { class: 'panel stagger' });
  if (!list.length) box.appendChild(h('p', { class: 'muted' }, 'No sales of this holding in ' + state.matchYear + '.'));
  var cap = state.showAll ? list.length : 150;
  list.slice(0, cap).forEach(function (d, i) { box.appendChild(saleCard(d, i)); });
  if (list.length > cap) box.appendChild(h('p', { style: { 'margin-top': '14px' } }, h('button', { type: 'button', class: 'btn', onclick: function () { state.showAll = true; renderView(true); } }, 'Show all ' + list.length + ' sales')));
  el.appendChild(section(plural(list.length, 'sale'), null, keyRow, box));
  if (state.asset) el.appendChild(section('The pool, line by line', null, h('details', { class: 'fold' }, h('summary', null, 'Show every purchase, sale and split for ' + assetName(state.asset)), ledgerTable(R.match.byAsset[state.asset]))));
}
function saleCard(d, i) {
  var bar = h('div', { class: 'mbar', role: 'img', 'aria-label': d.matches.map(function (m) { return qty(m.qty) + ' ' + S.RULE_LABEL[m.rule]; }).join(', ') });
  d.matches.forEach(function (m) { bar.appendChild(h('span', { class: RULE_CLASS[m.rule], style: { width: (m.qty / d.qty * 100) + '%' } })); });
  if (d.short) bar.appendChild(h('span', { class: 'short', style: { width: (d.short / d.qty * 100) + '%' } }));
  var why = h('ul', { class: 'why' }, d.matches.map(function (m) { return h('li', { class: RULE_CLASS[m.rule] }, S.explainMatchText(d, m)); }),
    d.short ? h('li', { class: 'short' }, qty(d.short) + ' could not be matched: no purchase in your files covers them, so they are left out of the totals. Add the missing export or an opening position.') : null);
  var cmp = d.matches.some(function (m) { return m.rule === '30-day'; }) && d.poolOnlyGain !== null && Math.abs(d.ruleEffect) >= 0.01
    ? h('p', { class: 'cmp' }, 'Matched with the pool alone, the way a broker\'s average-cost figure works, this sale would show ' + money(d.poolOnlyGain) + '. The matching rules move ' + money(Math.abs(d.ruleEffect)) + (d.ruleEffect < 0 ? ' off' : ' onto') + ' this sale\'s gain.') : null;
  var bk = d.broker !== null && d.broker !== undefined ? h('div', { class: 'broker' }, h('span', null, 'Your broker\'s own figure: ', h('b', null, money(d.broker)),
    Math.abs(d.brokerWhy.diff) >= 0.5 ? ', so ' + money(Math.abs(d.brokerWhy.diff)) + (d.brokerWhy.diff < 0 ? ' less' : ' more') + ' here. ' : '. '), d.brokerWhy.reasons.join(' ')) : null;
  var facts = h('div', { class: 'sm' }, 'Sale ' + d.n + ', ' + d.taxYear + ' · proceeds ' + money(d.proceeds) + (d.fees ? ', costs of sale ' + money(d.fees) : '') + ' · allowable costs ' + money(d.allowable) + ' · ' + d.accounts.join(', '));
  var small = narrow();
  return h('div', { class: 'sale', style: { '--i': Math.min(i, 12) } },
    h('div', null, h('div', { class: 'sh' }, S.shortDate(d.date) + ': sold ' + qty(d.qty) + ' ' + d.assetName), small ? null : facts),
    h('div', { class: 'sg' }, h('b', { class: d.gain < 0 ? 'loss' : 'gain' }, money(d.gain)), h('span', { class: 'muted small' }, d.gain < 0 ? 'loss' : 'gain')),
    bar, small ? h('details', { class: 'fold differs', open: d.short ? true : null }, h('summary', null, matchedBy(d)), facts, why, cmp, bk) : [why, cmp, bk]);
}
// The matches in a few words: "58 in the next 30 days, 62 from the pool".
function matchedBy(d) {
  var by = {};
  d.matches.forEach(function (m) { by[m.rule] = (by[m.rule] || 0) + m.qty; });
  var out = [['same-day', 'the same day'], ['30-day', 'in the next 30 days'], ['pool', 'from the pool']].filter(function (r) { return by[r[0]]; }).map(function (r) { return qty(by[r[0]]) + ' ' + r[1]; });
  if (d.short) out.push(qty(d.short) + ' not matched');
  return out.join(', ');
}
function ledgerTable(res) {
  var W = { buy: 'Bought', opening: 'Opening position', vest: 'Released (RSU)', espp: 'ESPP purchase', reward: 'Reward', convert: 'From a conversion', sell: 'Sold', split: 'Split', exchange: 'Share exchange', income: 'Accumulation income' };
  return h('div', { class: 'tablewrap' }, h('table', { class: 'grid' },
    h('thead', null, h('tr', null, h('th', null, 'Date'), h('th', null, 'What happened'), h('th', { class: 'r' }, 'Into or out of the pool'), h('th', { class: 'r' }, 'Pool cost change'), h('th', { class: 'r' }, 'Pool holds'), h('th', { class: 'r' }, 'Pool cost'), h('th', { class: 'r' }, 'Average'))),
    h('tbody', null, res.ledger.map(function (e) {
      var note = '';
      if (e.used && e.used.length) note = e.used.map(function (u) { return qty(u.qty) + ' went to the sale on ' + S.shortDate(u.date) + ' (' + S.RULE_LABEL[u.rule].toLowerCase() + ')'; }).join('; ');
      if (e.what === 'split' || e.what === 'exchange' || e.what === 'income') note = e.note;
      var what = (W[e.what] || e.what) + (e.what === 'sell' ? ' ' + qty(e.soldQty) : e.boughtQty ? ' ' + qty(e.boughtQty) : '');
      return h('tr', null, h('td', { class: 'num' }, S.shortDate(e.date)), h('td', null, what, note ? h('div', { class: 'small muted' }, note) : null),
        h('td', { class: 'r num' }, e.what === 'split' || e.what === 'exchange' || e.what === 'income' ? '' : qty(e.qty)), h('td', { class: 'r num' }, e.what === 'split' || e.what === 'exchange' ? '' : money(e.cost)),
        h('td', { class: 'r num' }, qty(e.poolQty)), h('td', { class: 'r num' }, money(e.poolCost)), h('td', { class: 'r num' }, e.poolQty > 1e-9 ? money(e.poolCost / e.poolQty) : ''));
    }))));
}
// The water level of the pool over time: quantity held in the Section 104 pool.
function poolChart(res) {
  var pts = res.ledger.map(function (e) { return { d: S.dayNum(e.date), q: e.poolQty, c: e.poolCost, e: e }; });
  if (!pts.length) return null;
  var W = chartWidth(), H = W < 600 ? 230 : 260, L = 58, Rr = 12, T = 18, B = 34;
  var d0 = pts[0].d - 10, d1 = Math.max(pts[pts.length - 1].d + 10, S.dayNum(R.asOf));
  var top = Math.max.apply(null, pts.map(function (p) { return p.q; }).concat([1e-9]));
  var step = niceStep(top, 4), qmax = Math.ceil(top / step) * step * 1.04;
  var x = function (d) { return L + (d - d0) / (d1 - d0) * (W - L - Rr); };
  var y = function (q) { return T + (1 - q / qmax) * (H - T - B); };
  var path = 'M ' + x(d0) + ' ' + y(0), prev = 0;
  pts.forEach(function (p) { path += ' L ' + x(p.d) + ' ' + y(prev) + ' L ' + x(p.d) + ' ' + y(p.q); prev = p.q; });
  path += ' L ' + x(d1) + ' ' + y(prev) + ' L ' + x(d1) + ' ' + y(0) + ' Z';
  var svg = '<defs><pattern id="pw" width="2" height="2" patternUnits="userSpaceOnUse"><rect width="2" height="2" fill="#008080"/><rect width="1" height="1" fill="#1a9a9a"/></pattern></defs>';
  for (var qv = 0; qv <= qmax; qv += step) {
    var yy = y(qv);
    svg += '<line class="ax" x1="' + L + '" x2="' + (W - Rr) + '" y1="' + yy + '" y2="' + yy + '" stroke-dasharray="' + (qv ? '3 5' : '') + '"/>';
    svg += '<text x="' + (L - 8) + '" y="' + (yy + 4) + '" text-anchor="end">' + esc(qty(Math.round(qv * 1e6) / 1e6)) + '</text>';
  }
  var y0 = +S.taxYearBounds(S.taxYearOf(S.addDays(new Date(d0 * 864e5).toISOString().slice(0, 10), 0))).start.slice(0, 4);
  for (var yr = y0; yr <= 2100; yr++) {
    var dd = S.dayNum(yr + '-04-06'); if (dd > d1) break; if (dd < d0) continue;
    svg += '<line class="ax" x1="' + x(dd) + '" x2="' + x(dd) + '" y1="' + T + '" y2="' + (H - B) + '" stroke-dasharray="2 4"/>';
    if (W >= 600 || yr % 2 === 0) svg += '<text x="' + (x(dd) + 4) + '" y="' + (H - B + 18) + '">' + (W < 600 ? String(yr) : yr + '-' + String((yr + 1) % 100).padStart(2, '0')) + '</text>';
  }
  svg += '<path d="' + path + '" fill="url(#pw)"/>';
  pts.forEach(function (p) {
    if (p.e.what === 'sell') svg += '<path d="M ' + x(p.d) + ' ' + (y(p.q) - 2) + ' l -5 -9 h 10 z" fill="#ff0000" stroke="#000" stroke-width="1"><title>' + esc(S.shortDate(p.e.date) + ': sold ' + qty(p.e.soldQty)) + '</title></path>';
    if (p.e.what === 'split') svg += '<circle cx="' + x(p.d) + '" cy="' + y(p.q) + '" r="5" fill="#ffff00" stroke="#000" stroke-width="1"><title>' + esc(p.e.note) + '</title></circle>';
  });
  svg += '<text x="' + L + '" y="' + (T - 2) + '">Shares in the pool</text>';
  var last = pts[pts.length - 1];
  return h('div', { class: 'chart-wrap' }, h('svg', { class: 'chart', viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Shares of ' + res.asset.name + ' in the pool over time, now ' + qty(last.q), html: svg }),
    h('p', { class: 'chart-cap' }, 'Now in the pool: ' + qty(res.pool.qty) + ' costing ' + money(res.pool.cost) + (res.pool.qty > 1e-9 ? ', or ' + money(res.pool.cost / res.pool.qty) + ' each' : '') + '. Red marks are sales, yellow dots are splits.'));
}
// Charts are drawn at the width they will be shown, so their text stays a readable size.
function chartWidth() { var v = $('views'); return Math.round(Math.min(900, Math.max(330, (v ? v.clientWidth : 900) - 40))); }
function niceStep(max, n) {
  var raw = max / n, p = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10)), m = raw / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}
function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }

// ---- 3. Tax year ---------------------------------------------------------
function viewYear(el) {
  var p = state.project;
  var years = R.yearList.filter(function (y) { return R.years[y].disposals || y === R.planYear; });
  el.appendChild(head('The tax year', 'Whether you have to report, the tax it leads to, and the figures for the capital gains pages of your return.'));
  if (!R.match.disposals.length) { el.appendChild(emptyState('Load your exports to see each tax year.')); return; }
  var yc = h('div', { class: 'years', role: 'group', 'aria-label': 'Tax year' }, years.map(function (y) {
    return h('button', { type: 'button', class: 'chip', 'aria-pressed': state.year === y ? 'true' : 'false', onclick: function () { state.year = y; renderLanes(); renderView(true); } }, y + (y === R.planYear ? ' so far' : ''));
  }));
  el.appendChild(yc);
  var y = R.years[state.year];
  if (!y) return;
  // One dialog says it all: whether to report, what the tax comes to and by when.
  var what, more, kind = '', leaf = null;
  if (y.incomplete.length) { kind = 'block'; what = 'Not finished yet'; more = y.incomplete.join(' '); }
  else if (y.mustReport) {
    kind = 'must';
    what = (y.taxable > 0 ? 'Report and pay by ' : 'Report by ') + S.longDate(y.deadline);
    more = y.taxable > 0 ? 'Online Self Assessment return for ' + y.year + '; the tax is paid by the same date.' : 'Losses carried forward cover the gain, but you report to use them.';
    leaf = calendarLeaf(y.deadline, 'Due by');
  } else if (y.net < 0) {
    kind = 'info'; what = 'A loss to claim by ' + S.longDate(y.lossDeadline); more = 'Claiming it lets you set it against gains in later years.';
    leaf = calendarLeaf(y.lossDeadline, 'Claim by');
  } else {
    what = state.year === R.planYear ? 'Nothing to pay so far this year' : 'Nothing to report';
    more = 'Gains are inside the ' + money(y.aea, true) + ' allowance' + (y.proceeds > y.rules.proceedsLimit ? '' : ' and sales under ' + money(y.rules.proceedsLimit, true)) + '.';
  }
  var cap = h('span', { class: 'cap', html: '<strong>' + (y.tax ? 'on a taxable gain of ' + esc(money(y.taxable)) : 'is taxable') + '</strong> for ' + esc(y.long) + ', after the ' + esc(money(y.aea, true)) + ' annual exempt amount' + (y.bfUsed ? ' and ' + esc(money(y.bfUsed)) + ' of earlier losses' : '') + '.' + (y.tax ? '' : ' Type your income to see the tax.') });
  var verdict = h('div', { class: 'verdict dialog ' + kind }, h('div', { class: 'titlebar', 'aria-hidden': 'true' }, h('span', { class: 'tt' }, 'What you owe and by when')),
    h('div', { class: 'dialog-body' }, leaf || h('span', { class: 'big-icon', 'aria-hidden': 'true' }),
      h('div', { class: 'said' }, h('div', { class: 'vt' }, what), h('div', { class: 'vs' }, more),
        h('div', { class: 'marker' }, y.tax ? readout('Estimated tax', money(y.tax.total)) : readout('Taxable gain', money(y.taxable)), cap))));
  var figs = narrow() ? null : h('div', { class: 'figs' },   // on a phone the same four are in the working
    h('div', { class: 'f' }, h('b', null, String(y.disposals)), h('span', null, 'Sales (disposals)')),
    h('div', { class: 'f' }, h('b', { class: y.net < 0 ? 'loss' : '' }, money(y.net)), h('span', null, 'Gains less losses')),
    h('div', { class: 'f' }, h('b', null, money(y.taxable)), h('span', null, 'Taxable gain')),
    h('div', { class: 'f' }, h('b', null, money(y.cf)), h('span', null, 'Losses carried forward')));
  var details = detailsPanel();
  el.appendChild(section(null, null, h('div', { class: 'cols owe-cols' }, h('div', null, verdict, figs), details)));
  el.appendChild(checklist(state.year));
  // The figures for the return, one column for shares and one for crypto
  var boxes = h('div', { class: 'cols even' });
  Object.keys(y.categories).sort().reverse().forEach(function (k) {
    var c = y.categories[k];
    var b = function (label, v) { return h('div', { class: 'box' }, h('span', { class: 'bl' }, label), h('span', { class: 'bv num' }, money(v, true)), h('button', { type: 'button', class: 'copy', 'aria-label': 'Copy ' + label, onclick: function () { copyText(String(v), label); } }, 'Copy')); };
    boxes.appendChild(h('div', null, h('h3', { class: 'sub' }, c.label),
      h('div', { class: 'boxes' }, h('div', { class: 'box' }, h('span', { class: 'bl' }, 'Number of disposals'), h('span', { class: 'bv num' }, String(c.count)), h('button', { type: 'button', class: 'copy', onclick: function () { copyText(String(c.count), 'Number of disposals'); } }, 'Copy')),
        b('Disposal proceeds', c.whole.proceeds), b('Allowable costs, including purchase price', c.whole.costs), b('Gains in the year, before losses', c.whole.gains), b('Losses in the year', c.whole.losses))));
  });
  el.appendChild(section('For your return', 'Copy each one into the matching box. Whole pounds, rounded in your favour as HMRC allows.', boxes, h('p', { class: 'hero-actions after' },
    h('button', { type: 'button', class: 'btn rope', onclick: function () { printYear(state.year); } }, 'Print the computation'),
    h('button', { type: 'button', class: 'btn', onclick: function () { exportComputation(state.year); } }, 'Download it as CSV'),
    h('button', { type: 'button', class: 'btn ghost', onclick: function () { copyText(S.summaryText(R, state.year), 'The summary'); } }, 'Copy the summary'))));
  // Working
  var minus = function (v) { return v > 0 ? '−' + money(v) : money(0); };
  var rows = [['Gains', money(y.gains)], ['Losses in the year', minus(y.losses)], ['Gains less losses', money(y.net)], ['Annual exempt amount used (of ' + money(y.aea, true) + ')', minus(y.aeaUsed)]];
  if (y.bfUsed) rows.push(['Losses brought forward, used', minus(y.bfUsed)]);
  var tbl = h('table', { class: 'working' }, h('tbody', null, rows.map(function (r) { return h('tr', null, h('td', null, r[0]), h('td', { class: 'r num' }, r[1])); }),
    h('tr', { class: 'sum' }, h('td', null, 'Taxable gain'), h('td', { class: 'r num' }, money(y.taxable))),
    y.tax ? y.tax.parts.map(function (pt) { return h('tr', null, h('td', null, pt.label + ': ' + money(pt.amount) + ' at ' + Math.round(pt.rate * 100) + '%'), h('td', { class: 'r num' }, money(pt.tax))); }) : null,
    y.tax ? h('tr', { class: 'sum' }, h('td', null, 'Estimated tax'), h('td', { class: 'r num' }, money(y.tax.total))) : null,
    h('tr', null, h('td', null, 'Losses brought in from earlier years'), h('td', { class: 'r num' }, money(y.bf))),
    h('tr', null, h('td', null, 'Losses to carry forward'), h('td', { class: 'r num' }, money(y.cf)))));
  var reasons = h('ul', { class: 'list' }, y.reasons.map(function (r) { return h('li', { class: 'problem ' + (r.must === true ? 'warn' : 'info') }, h('span', { class: 'dot' }), h('span', null, r.text)); }));
  var notes = [];
  if (y.rules.change) notes.push('Rates changed on 30 October 2024: ' + money(y.gainsBefore) + ' of gains came before, at 10% and 20%, and ' + money(y.gainsAfter) + ' from that day, at 18% and 24%. Losses, the allowance and your basic rate band are set against them in the way that gives the least tax. HMRC\'s return for 2024-25 asked for the gains from 30 October separately and an adjustment worked out with its own calculator: these two figures are what it needs.');
  if (y.accIncome) notes.push('Accumulation fund income of ' + money(y.accIncome) + ' was added to the cost of your units this year. It is taxable income, so it goes on the return as dividends or interest too.');
  if (y.dividends) notes.push('Dividends in taxable accounts this year: ' + money(y.dividends) + ' (the dividend allowance is ' + money(y.divAllowance, true) + '). They go on the return separately and are not part of this working.');
  if (y.rulesAssumed) notes.push(y.rulesAssumed);
  notes = notes.map(function (n) { return h('p', { class: 'muted small', style: { 'margin-top': '12px' } }, n); });
  var why = [h('h3', { class: 'sub' }, 'Do you have to report?'), reasons];
  el.appendChild(section('The working', null, narrow() ? [tuck('Show the sum line by line', h('div', { class: 'panel' }, tbl)), tuck('Show why you do or do not report', h('div', null, reasons)), notes]
    : h('div', { class: 'cols' }, h('div', { class: 'panel' }, tbl), h('div', null, why, notes))));
  if (y.brokerCheck && y.brokerCheck.sales) el.appendChild(brokerSection(y));
  el.appendChild(section('Year by year', 'Gains and losses in each tax year against that year\'s allowance. Losses not used carry forward to the next year.', tuck('Show the chart', yearsChart())));
}
// Before you copy the figures: the checks, problems first, the ones that passed folded away.
function checklist(year) {
  var rd = S.readiness(R, year);
  var mark = { ok: '✓', warn: '!', block: '×' };
  var row = function (it) {
    return h('li', { class: 'check ' + it.level }, h('span', { class: 'cm', 'aria-hidden': 'true' }, mark[it.level]),
      h('div', null, h('b', null, it.title), h('div', { class: 'small muted' }, it.text)),
      it.level !== 'ok' && it.go && it.go !== state.view ? h('button', { type: 'button', class: 'btn small ghost', onclick: function () { go(it.go, true); } }, it.go === 'statements' ? 'Go to Statements' : 'Go there') : null);
  };
  var bad = rd.items.filter(function (x) { return x.level !== 'ok'; }), good = rd.items.filter(function (x) { return x.level === 'ok'; });
  var meter = h('div', { class: 'meter', role: 'img', 'aria-label': rd.ok + ' of ' + rd.total + ' checks clear' }, rd.items.map(function (x) { return h('span', { class: x.level }); }));
  return section('Before you copy these figures', null,
    h('div', { class: 'panel' }, h('div', { class: 'meter-row' }, h('b', null, rd.ok + ' of ' + rd.total + ' checks clear'), meter,
      h('span', { class: 'small muted' }, rd.blocks ? plural(rd.blocks, 'thing') + ' to fix' : rd.warns ? plural(rd.warns, 'thing') + ' to look at' : 'Ready to copy')),
      bad.length ? h('ul', { class: 'checks' }, bad.map(row)) : null,
      h('details', { class: 'fold' }, h('summary', null, 'Show the ' + plural(good.length, 'check') + ' that passed'), h('ul', { class: 'checks' }, good.map(row)))));
}
// Which dates each account's files cover, as bars against the tax years.
function coverageChart() {
  var cov = S.coverage(R.reads);
  if (!cov.length) return null;
  var lo = cov.reduce(function (m, c) { return c.from < m ? c.from : m; }, '9999'), hi = R.asOf;
  var d0 = S.dayNum(lo) - 20, d1 = S.dayNum(hi) + 10;
  var W = chartWidth(), narrow = W < 600, L = narrow ? 0 : 270, rowH = narrow ? 44 : 30, T = 8, H = T + cov.length * rowH + 26;
  var x = function (iso) { return L + (S.dayNum(iso) - d0) / (d1 - d0) * (W - L - 10); };
  var svg = '';
  for (var yr = +lo.slice(0, 4) - 1; yr <= +hi.slice(0, 4); yr++) {
    var dd = yr + '-04-06'; if (S.dayNum(dd) < d0 || S.dayNum(dd) > d1) continue;
    svg += '<line class="ax" x1="' + x(dd) + '" x2="' + x(dd) + '" y1="' + T + '" y2="' + (H - 22) + '" stroke-dasharray="2 4"/><text x="' + (x(dd) + 4) + '" y="' + (H - 6) + '">' + yr + '-' + String((yr + 1) % 100).padStart(2, '0') + '</text>';
  }
  cov.forEach(function (c, i) {
    var yy = T + i * rowH;
    svg += '<text x="0" y="' + (yy + (narrow ? 12 : 19)) + '">' + esc(c.account.length > 40 ? c.account.slice(0, 39) + '…' : c.account) + '</text>';
    var by = narrow ? yy + 18 : yy + 6;
    c.files.forEach(function (f, j) {
      svg += '<rect x="' + x(f.from) + '" y="' + (by + (j % 2) * 3) + '" width="' + Math.max(3, x(f.to) - x(f.from)) + '" height="14" fill="' + (j % 2 ? '#000080' : '#008080') + '"><title>' + esc(f.file + ': ' + S.shortDate(f.from) + ' to ' + S.shortDate(f.to)) + '</title></rect>';
    });
    c.gaps.forEach(function (g) { svg += '<rect x="' + x(g.from) + '" y="' + (yy + 4) + '" width="' + (x(g.to) - x(g.from)) + '" height="20" fill="none" stroke="#d00000" stroke-width="1.5" stroke-dasharray="3 3"/>'; });
  });
  return h('div', { class: 'chart-wrap' }, h('svg', { class: 'chart', viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Dates covered by each account\'s files', html: svg }),
    h('p', { class: 'chart-cap' }, 'From the first to the last date in each file. A gap between files of one account is outlined in red. Exports should run to at least 30 days after your last sale.'));
}
// The broker's own realised figures against the ones worked out with the matching rules.
function brokerSection(y) {
  var bc = y.brokerCheck;
  var list = R.match.disposals.filter(function (d) { return d.taxYear === y.year && d.broker !== null && d.broker !== undefined; });
  var big = Math.abs(bc.diff) >= 1;
  return section('Against your broker\'s own figures', 'Some exports carry the broker\'s own result for each sale. It is worked out within one account, usually at average cost, so it is not the figure for your return.',
    h('div', { class: 'sign ' + (big ? 'must' : '') }, h('span', { class: 'st' }, big ? 'Copying your broker\'s figures would be ' + money(Math.abs(bc.diff)) + (bc.diff < 0 ? ' too high' : ' too low') : 'Your broker\'s figures agree'),
      h('p', null, 'For the ' + plural(bc.sales, 'sale') + ' with a broker\'s figure in ' + y.year + ', the brokers say ' + money(bc.broker) + ' in all, and the matching rules give ' + money(bc.ours) + '.')),
    tuck('Show the ' + plural(list.length, 'sale'), h('div', { class: 'tablewrap', style: { 'margin-top': '14px' } }, h('table', { class: 'grid stack-sm' },
      h('thead', null, h('tr', null, h('th', null, 'Sale'), h('th', { class: 'r' }, 'Broker says'), h('th', { class: 'r' }, 'Matching rules'), h('th', { class: 'r' }, 'Difference'), h('th', null, 'Why'))),
      h('tbody', null, list.map(function (d) {
        return h('tr', null, h('td', { class: 'wide' }, S.shortDate(d.date), h('div', { class: 'small muted' }, d.assetName)), h('td', { class: 'r num', 'data-l': 'Broker says' }, money(d.broker)), h('td', { class: 'r num', 'data-l': 'Matching rules' }, money(d.gain)),
          h('td', { class: 'r num', 'data-l': 'Difference' }, money(d.brokerWhy.diff)), h('td', { class: 'small wide' }, d.brokerWhy.reasons.join(' ')));
      }))))));
}
function detailsPanel() {
  var p = state.project, ps = p.person = p.person || {};
  var inc = h('input', { type: 'number', step: '1', min: '0', value: ps.income === undefined || ps.income === null ? '' : ps.income, 'aria-describedby': 'inc-hint', 'data-k': 'income',
    onchange: function () {
      if (parseFloat(inc.value) < 0) { inc.value = ps.income === undefined || ps.income === null ? '' : ps.income; toast('Income cannot be below zero. Type 0 if you had none.'); return; }
      ps.income = inc.value === '' ? null : parseFloat(inc.value); changed(true);
    } });
  var ext = h('input', { type: 'number', step: '1', min: '0', value: ps.bandExtension || '', onchange: function () { ps.bandExtension = parseFloat(ext.value) || 0; changed(true); } });
  var lb = h('input', { type: 'number', step: '0.01', min: '0', value: ps.lossesBefore || '', onchange: function () { ps.lossesBefore = parseFloat(lb.value) || 0; changed(true); } });
  return h('div', { class: 'panel tiled' }, h('h3', null, 'Your details'),
    h('label', { class: 'field' }, 'Your income for the year, before tax', inc, h('span', { class: 'hint', id: 'inc-hint' }, 'Salary, self-employed profit, rent and the like, before the personal allowance. It decides how much of the gain is taxed at the lower rate.')),
    h('details', { class: 'fold' }, h('summary', null, 'Less common'),
      h('div', { class: 'stack' },
        h('label', { class: 'field' }, 'Extend the basic rate band by', ext, h('span', { class: 'hint' }, 'Gross pension contributions paid from your own pocket and Gift Aid donations.')),
        h('label', { class: 'field' }, 'Unused losses from before your first file', lb, h('span', { class: 'hint' }, 'Losses you have already claimed in earlier returns.')))));
}
function yearsChart() {
  var ys = R.yearList;
  var W = chartWidth(), H = 240, L = 62, Rr = 10, T = 14, B = 30;
  var vtop = 1;
  ys.forEach(function (y) { var s = R.years[y]; vtop = Math.max(vtop, s.gains, s.losses, s.aea); });
  var vstep = niceStep(vtop, 4), vmax = Math.ceil(vtop / vstep) * vstep * 1.04;
  var bw = (W - L - Rr) / ys.length;
  var yv = function (v) { return T + (1 - v / vmax) * (H - T - B); };
  var svg = '';
  for (var v = 0; v <= vmax; v += vstep) svg += '<line class="ax" x1="' + L + '" x2="' + (W - Rr) + '" y1="' + yv(v) + '" y2="' + yv(v) + '" stroke-dasharray="' + (v ? '3 5' : '') + '"/><text x="' + (L - 8) + '" y="' + (yv(v) + 4) + '" text-anchor="end">' + esc(v >= 1000 && W < 600 ? '£' + (v / 1000) + 'k' : money(Math.round(v), true)) + '</text>';
  ys.forEach(function (y, i) {
    var s = R.years[y], x0 = L + i * bw + bw * 0.18, w = bw * 0.3;
    svg += '<rect x="' + x0 + '" y="' + yv(s.gains) + '" width="' + w + '" height="' + (yv(0) - yv(s.gains)) + '" fill="#008080"><title>' + esc(y + ' gains ' + money(s.gains)) + '</title></rect>';
    svg += '<rect x="' + (x0 + w + 4) + '" y="' + yv(s.losses) + '" width="' + w + '" height="' + (yv(0) - yv(s.losses)) + '" fill="#d00000"><title>' + esc(y + ' losses ' + money(s.losses)) + '</title></rect>';
    svg += '<line x1="' + (x0 - 6) + '" x2="' + (x0 + 2 * w + 10) + '" y1="' + yv(s.aea) + '" y2="' + yv(s.aea) + '" stroke="#000" stroke-width="5"/>';
    svg += '<line x1="' + (x0 - 5) + '" x2="' + (x0 + 2 * w + 9) + '" y1="' + yv(s.aea) + '" y2="' + yv(s.aea) + '" stroke="#ffff00" stroke-width="3"/>';
    svg += '<text x="' + (x0 + w + 2) + '" y="' + (H - B + 18) + '" text-anchor="middle"' + (y === state.year ? ' style="fill:#000080;font-weight:700"' : '') + '>' + (W < 600 ? y.slice(2) : y) + '</text>';
  });
  return h('div', { class: 'chart-wrap' }, h('svg', { class: 'chart', viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Gains and losses for each tax year with the allowance', html: svg }),
    h('p', { class: 'key', style: { margin: '6px 4px 4px' } }, h('span', null, h('i', { style: { background: 'var(--glow)' } }), 'Gains'), h('span', null, h('i', { style: { background: 'var(--red)' } }), 'Losses'), h('span', null, h('i', { style: { background: 'var(--rope)', height: '3px' } }), 'Annual exempt amount')));
}

// ---- 4. Before 5 April ----------------------------------------------------
function viewPlan(el) {
  var p = state.project, plan = p.plan = p.plan || {};
  plan.sales = plan.sales || []; plan.prices = plan.prices || {};
  var py = R.planYear, yNow = R.years[py], yAfter = R.plan.year;
  var end = S.taxYearBounds(py).end;
  el.appendChild(head('Before 5 April', 'Each tax year has its own allowance and it does not carry over. Plan sales to use what is left, and see straight away which purchases would catch a sale under the 30-day rule.'));
  if (!R.holdings.some(function (x) { return x.qty > 1e-9; })) { el.appendChild(emptyState('Load your exports to see what you hold and plan your sales.')); return; }
  var left = yNow ? yNow.aeaLeft : 0;
  el.appendChild(section(null, null, h('div', { class: 'marker' }, h('span', { class: 'fig dark' }, money(left)),
    h('span', { class: 'cap', html: '<strong>of the ' + esc(money(yNow ? yNow.aea : 3000, true)) + ' allowance left</strong> for ' + esc(py) + ' after this year\'s sales so far (' + esc(money(yNow ? yNow.net : 0)) + '). It runs out on ' + esc(S.longDate(end)) + '.' }))));
  // Holdings and what selling would do
  var heldTable = function (body) {
    return h('div', { class: 'tablewrap' }, h('table', { class: 'grid stack-sm' }, h('thead', null, h('tr', null, h('th', null, 'Holding'), h('th', null, 'Price (£)'), h('th', { class: 'r' }, 'Gain if all sold'), h('th', null, 'To use the allowance'), h('th', null, ''))), h('tbody', null, body)));
  };
  var held = R.holdings.filter(function (x) { return x.qty > 1e-9; }), names = held.map(function (x) { return x.name; });
  var rows = held.map(function (x) {
    var listed = R.priceList && R.priceList[x.asset];
    var price = plan.prices[x.asset] !== undefined ? plan.prices[x.asset] : listed ? listed.price : (x.lastPrice ? Math.round(x.lastPrice * 100) / 100 : '');
    var pin = h('input', { type: 'number', step: 'any', min: '0', value: price, 'aria-label': 'Price today for ' + x.name, style: { width: '110px' }, 'data-k': 'price-' + x.asset, onchange: function () { plan.prices[x.asset] = parseFloat(pin.value) || 0; changed(true); } });
    var pr = parseFloat(price);
    var sg = pr > 0 ? S.sharesForGain(x, pr, left, 0, 0) : null;
    var unreal = pr > 0 ? x.qty * pr - x.cost : null;
    var regs = R.regular.filter(function (g) { return g.asset === x.asset; });
    var act = null;
    if (sg && !sg.loss && sg.qty > 0) act = h('button', { type: 'button', class: 'btn small', onclick: function () { addPlan(x.asset, sg.qty, pr); } }, 'Plan: sell ' + qty(sg.qty));
    if (sg && sg.loss) act = h('button', { type: 'button', class: 'btn small ghost', onclick: function () { addPlan(x.asset, x.qty, pr); } }, 'Plan: sell for a loss');
    return [h('tr', null,
      h('td', { class: 'wide' }, h('b', null, x.name), h('div', { class: 'small muted' }, qty(x.qty) + ' held at ' + money(x.avg) + ' each')),
      h('td', { 'data-l': 'Price (£)' }, pin, h('div', { class: 'small muted' }, plan.prices[x.asset] !== undefined ? 'Your price' : listed ? 'From ' + listed.file : x.lastDate ? 'Last trade ' + S.shortDate(x.lastDate) : '')),
      h('td', { class: 'r', 'data-l': 'Gain if all sold' }, unreal === null ? '' : signed(unreal)),
      h('td', { class: 'wide' }, sg ? (sg.loss ? h('span', { class: 'small' }, 'Selling now realises a loss of ' + money(-sg.gain)) : h('span', { class: 'small' }, sg.all ? 'Sell all ' + qty(sg.qty) + ' for a gain of ' + money(sg.gain) : 'Sell ' + qty(sg.qty) + ' for a gain of ' + money(sg.gain))) : h('span', { class: 'small muted' }, 'Type today\'s price'),
        regs.map(function (g) { return h('div', { class: 'warn-line' }, EVERY[g.every] + ' ' + g.label.replace(/^regular /, '') + ', next about ' + S.shortDate(g.next[0])); })),
      h('td', { class: 'wide' }, act))];
  });
  el.appendChild(section('What you hold', 'Prices start at your last trade: type today\'s price for a true picture. "Sell" uses the allowance left with no dealing costs.',
    narrow() && rows.length > 3 ? [heldTable(rows.slice(0, 2)), tuck('Show ' + (rows.length - 2) + ' more: ' + names.slice(2).join(', '), heldTable(rows.slice(2)))] : heldTable(rows)));
  // Planned sales
  var res = {};
  R.plan.results.forEach(function (d) { res[d.plan] = d; });
  var prow = plan.sales.map(function (s, i) {
    var d = res[i];
    var upd = function (k, v) { s[k] = v; changed(true); };
    var asel = h('select', { 'aria-label': 'Holding to sell', onchange: function () { upd('asset', asel.value); } }, R.holdings.filter(function (x) { return x.qty > 1e-9 || x.asset === s.asset; }).map(function (x) { return h('option', { value: x.asset }, x.name); }));
    asel.value = s.asset;
    var warns = R.plan.warnings.filter(function (w) { return w.plan === i; });
    var resultCell = d ? h('div', null, signed(d.gain), d.ifPool !== undefined && Math.abs(d.ifPool - d.gain) >= 0.01 ? h('div', { class: 'small warn-line', style: { 'max-width': '15em', 'margin-left': 'auto' } }, 'If no purchase followed it would be ', h('span', { class: 'num' }, money(d.ifPool))) : null) : h('span', { class: 'small muted' }, s.asset && s.date && s.qty > 0 && s.price > 0 ? 'Counted with your other sale that day' : 'Fill in the row');
    if (d && d.short > 1e-9) warns.unshift({ text: 'You would not have that many: ' + qty(d.short) + ' of the ' + qty(d.qty) + ' are not covered by shares in your files, so the gain is for ' + qty(d.qty - d.short) + ' only.' });
    return [h('tr', { class: 'planrow' },
      h('td', { class: 'wide' }, asel),
      h('td', { 'data-l': 'Date' }, h('input', { type: 'date', value: s.date || '', 'aria-label': 'Sale date', 'data-k': 'plan-date-' + i,
        onchange: function (e) { s.date = e.target.value; }, onblur: function (e) { if ((s.date || '') !== (e.target.defaultValue || '')) changed(true); },
        onkeydown: function (e) { if (e.key === 'Enter') e.target.blur(); } })),
      h('td', { 'data-l': 'Quantity' }, h('input', { type: 'number', step: 'any', min: '0', value: s.qty || '', style: { width: '100px' }, 'aria-label': 'Quantity to sell', 'data-k': 'plan-qty-' + i, onchange: function (e) { upd('qty', parseFloat(e.target.value) || 0); } })),
      h('td', { 'data-l': 'Price (£)' }, h('input', { type: 'number', step: 'any', min: '0', value: s.price || '', style: { width: '100px' }, 'aria-label': 'Price per share in pounds', 'data-k': 'plan-price-' + i, onchange: function (e) { upd('price', parseFloat(e.target.value) || 0); } })),
      h('td', { 'data-l': 'Costs (£)' }, h('input', { type: 'number', step: '0.01', min: '0', value: s.fee || '', style: { width: '80px' }, 'aria-label': 'Dealing cost in pounds', 'data-k': 'plan-fee-' + i, onchange: function (e) { upd('fee', parseFloat(e.target.value) || 0); } })),
      h('td', { class: 'r', 'data-l': 'Gain' }, resultCell),
      h('td', null, h('button', { type: 'button', class: 'btn small ghost', 'aria-label': 'Remove this planned sale', onclick: function () { plan.sales.splice(i, 1); changed(true); } }, 'Remove'))),
    warns.length ? h('tr', null, h('td', { colspan: '7', class: 'wide' }, warns.map(function (w) { return h('p', { class: 'warn-line', style: { margin: '0 0 4px' } }, w.text); }))) : null];
  });
  var planTable = plan.sales.length ? h('div', { class: 'tablewrap' }, h('table', { class: 'grid stack-sm' }, h('thead', null, h('tr', null, h('th', null, 'Holding'), h('th', null, 'Date'), h('th', null, 'Quantity'), h('th', null, 'Price (£)'), h('th', null, 'Costs (£)'), h('th', { class: 'r' }, 'Gain'), h('th', null, ''))), h('tbody', null, prow)))
    : h('p', { class: 'muted' }, 'No sales planned yet. Use the buttons above, or add one.');
  var after = yAfter ? h('div', { class: 'figs', style: { 'margin-top': '16px' } },
    h('div', { class: 'f' }, h('b', null, money(yAfter.net)), h('span', null, 'Gains less losses with the plan')),
    h('div', { class: 'f' }, h('b', null, money(yAfter.aeaLeft)), h('span', null, 'Allowance still unused')),
    h('div', { class: 'f' }, h('b', null, money(yAfter.taxable)), h('span', null, 'Taxable gain')),
    yAfter.tax ? h('div', { class: 'f' }, h('b', null, money(yAfter.tax.total)), h('span', null, 'Estimated tax')) : null) : null;
  el.appendChild(section('Planned sales', 'Matched with the same rules as your real sales. Regular purchases and share-plan releases are added where they would fall, at the planned price, because they can catch a sale.',
    planTable,
    h('p', { class: 'acts' }, h('button', { type: 'button', class: 'btn', onclick: function () { var x = R.holdings.filter(function (q) { return q.qty > 1e-9; })[0]; addPlan(x.asset, 0, plan.prices[x.asset] || (x.lastPrice ? Math.round(x.lastPrice * 100) / 100 : 0)); } }, 'Add a sale'),
      plan.sales.length ? h('button', { type: 'button', class: 'btn ghost', onclick: function () { var ev = S.planReminders(R); download('section-104-plan.ics', S.icsFile(ev, nowStamp()), 'text/calendar'); done('Calendar saved with ' + plural(ev.length, 'reminder'), 'Open section-104-plan.ics to add each sale date, the day it is safe to buy back, and the end of the tax year to your calendar.'); } }, 'Add the plan to your calendar') : null),
    after));
  el.appendChild(section('Selling and buying back', null, tuck('Show Bed and ISA, and the 31-day wait', h('div', { class: 'cols' },
    h('div', { class: 'sign info' }, h('span', { class: 'st' }, 'Bed and ISA'), h('p', null, 'Selling in a general account and buying the same shares back inside your ISA on the same day is not caught by the 30-day rule, because ISA holdings are kept apart. The gain is made, the allowance used, and future growth is tax-free.')),
    h('div', { class: 'sign must' }, h('span', { class: 'st' }, 'Waiting 31 days'), h('p', null, 'Buying the same holding back in a taxable account within 30 days matches the sale with the new purchase instead of the pool, which can wipe out the gain or loss you meant to make. Pause a regular investment until the 31st day.'))))));
}
var EVERY = { week: 'Weekly', month: 'Monthly', quarter: 'Quarterly', 'half-year': 'Twice-yearly' };
function addPlan(asset, q, price) {
  var plan = state.project.plan;
  var d = S.addDays(asOf(), 3);
  while (new Date(d + 'T00:00:00Z').getUTCDay() % 6 === 0) d = S.addDays(d, 1);
  plan.sales.push({ asset: asset, date: d, qty: q, price: price, fee: 0 });
  changed(true, function () {
    var rows = document.querySelectorAll('.planrow');
    reveal(rows[rows.length - 1]);
  });
  toast('Sale added to the plan. Change the date, quantity or price to suit.');
}

// ---- 5. Take it with you ---------------------------------------------------
function viewOut(el) {
  el.appendChild(head('Take it with you', 'Files for your records, your accountant or your return, and the project itself so you can carry on next year.'));
  var y = state.year;
  var box = h('div', { class: 'done', id: 'done', role: 'status' });
  if (state.lastDone) { box.classList.add('show'); box.appendChild(h('b', null, state.lastDone.title)); box.appendChild(h('span', null, state.lastDone.text)); }
  el.appendChild(box);
  var has = R.match.disposals.length > 0;
  var ys = h('select', { 'aria-label': 'Tax year for the computation', style: { width: 'auto' }, onchange: function () { state.year = ys.value; renderLanes(); renderView(true); } }, R.yearList.filter(function (x) { return R.years[x].disposals; }).map(function (x) { return h('option', { value: x }, x); }));
  ys.value = y;
  var yr = R.years[y] || {};
  // The one thing most people came for: the computation for the year they are filing.
  el.appendChild(section(null, null, h('div', { class: 'feature' },
    h('div', null, h('h3', null, 'The computation for ', ys),
      h('p', null, has ? plural(yr.disposals || 0, 'sale') + ', each match and its cost, and the gain or loss, one row per match. The printed version and the summary add the figures for the return.' : 'Load your exports first.')),
    h('div', { class: 'feature-acts' },
      h('button', { type: 'button', class: 'btn rope big', disabled: has ? null : true, onclick: function () { exportComputation(y); } }, 'Download the CSV'),
      h('button', { type: 'button', class: 'btn', disabled: has ? null : true, onclick: function () { printYear(y); } }, 'Print it'),
      h('button', { type: 'button', class: 'btn ghost', disabled: has ? null : true, onclick: function () { copyText(S.summaryText(R, y), 'The summary'); done('Summary copied', 'Paste it into an email or your notes. It lists the boxes for the return and every sale.'); } }, 'Copy a summary')))));
  var row = function (title, text, label, fn, needs) {
    return h('li', { class: 'out-row' }, h('div', null, h('b', null, title), h('span', { class: 'small muted' }, text)),
      h('button', { type: 'button', class: 'btn', onclick: fn, disabled: needs && !has ? true : null }, label));
  };
  el.appendChild(section('For your records', null, h('ul', { class: 'outs-list stagger' },
    row('Every year, every sale', 'The computation for all tax years in one CSV.', 'Download', function () { download('section-104-all-years.csv', S.computationCSV(R.match.disposals, '')); done('section-104-all-years.csv saved', 'Every sale across every tax year, ready for a spreadsheet.'); }, true),
    row('The pools, line by line', 'Each holding\'s pool through time: purchases, sales, splits and fund income, with the running cost. HMRC may ask to see this.', 'Download', function () { download('section-104-pools.csv', S.poolCSV(R.match)); done('section-104-pools.csv saved', 'Keep it with your records: it shows how each average cost was reached.'); }, true),
    row('One clean ledger', 'All your exports merged into the template layout, repeats removed, amounts in pounds. Load it next year instead of the old exports.', 'Download', function () { download('section-104-ledger.csv', S.ledgerCSV(R.ledger, R.match)); done('section-104-ledger.csv saved', 'Next year, load this file plus the new year\'s exports.'); }, true))));
  el.appendChild(section('For later', null, h('ul', { class: 'outs-list stagger' },
    row('Reminders', 'The filing deadline for ' + y + ', a nudge two weeks before, the last day to claim a loss, and your planned sales, for any calendar.', 'Download .ics', function () { var ev = S.remindersFor(R, y).concat(S.planReminders(R)); download('section-104-reminders.ics', S.icsFile(ev, nowStamp()), 'text/calendar'); done('Calendar saved with ' + plural(ev.length, 'reminder'), 'Open section-104-reminders.ics to add them to Google Calendar, Outlook or Apple Calendar.'); }, true),
    row('Save the project', 'Your files, corrections, income and plan in one file to open here next year.', 'Save', saveProject),
    row('The template', 'The simplest layout this tool reads, for a broker it does not know or trades kept by hand.', 'Download', function () { download('section-104-template.csv', S.templateCSV()); done('Template saved', 'One row per trade: date, buy or sell, ticker, quantity, price, currency and fees.'); }))));
}
function done(title, text) {
  state.lastDone = { title: title, text: text };
  toast(title + '.');
  var box = $('done');
  if (box) {
    box.innerHTML = ''; box.classList.remove('show'); void box.offsetWidth;
    box.appendChild(h('b', null, title)); box.appendChild(h('span', null, text)); box.classList.add('show');
  }
}
function exportComputation(y) {
  download('section-104-computation-' + y + '.csv', S.computationCSV(R.match.disposals, y));
  done('section-104-computation-' + y + '.csv saved', 'Open it in a spreadsheet, attach it to your records, or send it to your accountant with the summary.');
}
function printYear(y) {
  var yr = R.years[y];
  var area = $('print-area');
  area.innerHTML = '';
  var list = R.match.disposals.filter(function (d) { return d.taxYear === y; });
  area.appendChild(h('h1', null, 'Capital gains computation, ' + y));
  area.appendChild(h('p', null, yr.long + '. Shares, funds and cryptoassets matched with the same-day, 30-day and Section 104 rules. Worked out on ' + S.longDate(S.todayIso()) + '.'));
  area.appendChild(h('h2', null, 'Figures for the return'));
  area.appendChild(h('table', null, h('thead', null, h('tr', null, h('th', null, ''), h('th', { class: 'r' }, 'Disposals'), h('th', { class: 'r' }, 'Proceeds'), h('th', { class: 'r' }, 'Allowable costs'), h('th', { class: 'r' }, 'Gains'), h('th', { class: 'r' }, 'Losses'))),
    h('tbody', null, Object.keys(yr.categories).sort().reverse().map(function (k) { var c = yr.categories[k]; return h('tr', null, h('td', null, c.label), h('td', { class: 'r' }, String(c.count)), h('td', { class: 'r' }, money(c.whole.proceeds, true)), h('td', { class: 'r' }, money(c.whole.costs, true)), h('td', { class: 'r' }, money(c.whole.gains, true)), h('td', { class: 'r' }, money(c.whole.losses, true))); }))));
  area.appendChild(h('table', null, h('tbody', null,
    [['Gains less losses', money(yr.net)], ['Annual exempt amount', money(yr.aeaUsed)], ['Losses brought forward used', money(yr.bfUsed)], ['Taxable gain', money(yr.taxable)], ['Estimated tax', yr.tax ? money(yr.tax.total) : 'income not given'], ['Losses carried forward', money(yr.cf)], ['Return and payment due', S.longDate(yr.deadline)]].map(function (r) { return h('tr', null, h('td', null, r[0]), h('td', { class: 'r' }, r[1])); }))));
  yr.reasons.forEach(function (r) { area.appendChild(h('p', null, r.text)); });
  area.appendChild(h('h2', null, 'Each disposal'));
  list.forEach(function (d) {
    area.appendChild(h('div', { class: 'sale-p' }, h('p', null, h('b', null, d.n + '. ' + S.longDate(d.date) + ', ' + d.assetName + ': sold ' + qty(d.qty) + ' for ' + money(d.proceeds) + (d.fees ? ' less costs of ' + money(d.fees) : '') + '. Allowable costs ' + money(d.allowable) + ', ' + (d.gain < 0 ? 'loss ' : 'gain ') + money(Math.abs(d.gain)) + '.')),
      d.matches.map(function (m) { return h('p', null, S.explainMatchText(d, m)); })));
  });
  area.appendChild(h('p', null, 'A working to check, not tax advice. See HMRC helpsheet HS284.'));
  window.print();
}

// ---------------------------------------------------------------- files in and out
// A file from the picker or a drop: text as it is, an Excel workbook as one CSV per sheet.
function readBlob(file) {
  return new Promise(function (resolve) {
    var fr = new FileReader();
    fr.onload = function () {
      var buf = new Uint8Array(fr.result), text;
      if (S.isZip(buf)) {
        S.xlsxToCsv(buf).then(function (sheets) {
          if (!sheets.length) { toast(file.name + ' has no sheets with anything in them.'); resolve([]); return; }
          resolve(sheets.map(function (s) { return { name: S.sheetFileName(file.name, s.sheet, sheets.length), text: s.csv }; }));
        }, function (e) { toast('Could not read ' + file.name + ': ' + e.message + '. Save it as CSV and try again.'); resolve([]); });
        return;
      }
      try {
        if (buf[0] === 0xFF && buf[1] === 0xFE) text = new TextDecoder('utf-16le').decode(buf);
        else if (buf[0] === 0xFE && buf[1] === 0xFF) text = new TextDecoder('utf-16be').decode(buf);
        else { text = new TextDecoder('utf-8', { fatal: true }).decode(buf); }
      } catch (e) { text = new TextDecoder('windows-1252').decode(buf); }
      resolve({ name: file.name, text: text });
    };
    fr.onerror = function () { resolve({ name: file.name, text: '', error: true }); };
    fr.readAsArrayBuffer(file);
  });
}
function flat(lists) { return [].concat.apply([], lists); }
function addFiles(list) {
  list = flat([list]);
  if (!list.length) return;
  var p = state.project;
  if (p.sample) {
    state.project = p = emptyProject();
    toast('Started your own project. The sample is put away; "Back to the sample" brings it back.');
  }
  var projectFile = list.filter(function (f) { return /"kind"\s*:\s*"section-104-project"/.test(f.text.slice(0, 200)); })[0];
  if (projectFile) { var pr = S.readProject(projectFile.text); if (pr.project) { openProject(pr.project, 'Opened ' + projectFile.name + '.'); return; } }
  state.year = ''; state.matchYear = ''; state.asset = '';
  list.forEach(function (f) {
    var i = p.files.map(function (x) { return x.name; }).indexOf(f.name);
    if (i >= 0) p.files[i] = { name: f.name, text: f.text }; else p.files.push({ name: f.name, text: f.text });
  });
  state.view = 'statements';
  if (list.reduce(function (n, f) { return n + f.text.length; }, 0) > 400000) toast('Reading ' + plural(list.length, 'file') + '…');
  changed(true, function () {
    var rows = document.querySelectorAll('.file');
    Array.prototype.forEach.call(rows, function (r, i) { if (i >= rows.length - list.length && !reduced) { r.classList.add('arrive'); } });
    showReading();
  });
  var readNow = R.reads.filter(function (r) { return list.some(function (f) { return f.name === r.name; }); });
  var bad = readNow.filter(function (r) { return r.error; }).length;
  var fix = R.problems.filter(function (x) { return x.level === 'block'; }).length;
  toast('Read ' + plural(list.length, 'file') + (bad ? ': ' + bad + ' could not be read. The reason is on the page.' : fix ? '. ' + plural(fix, 'thing') + ' to fix before the figures are final.' : '.'));
}
function removeFile(name) {
  var p = state.project;
  if (p.sample) { state.project = p = clone(p); delete p.sample; }
  p.files = p.files.filter(function (f) { return f.name !== name; });
  changed(true);
  toast('Removed ' + name + '.');
}
function wireDrop(zone) {
  ['dragenter', 'dragover'].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add('over'); }); });
  ['dragleave', 'drop'].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove('over'); }); });
  zone.addEventListener('drop', function (e) {
    var fl = e.dataTransfer && e.dataTransfer.files;
    if (fl && fl.length) Promise.all(Array.prototype.map.call(fl, readBlob)).then(function (x) { addFiles(flat(x)); });
  });
}
function emptyProject() { return { files: [], manual: { openings: [], splits: [], merges: [], separate: [], ignore: {}, fx: {}, names: {}, keep: {} }, accounts: {}, person: { income: null }, plan: { sales: [], prices: {} }, settings: {} }; }
function normalise(p) {
  var e = emptyProject();
  p.manual = Object.assign(e.manual, p.manual || {});
  p.accounts = p.accounts || {}; p.person = p.person || {}; p.plan = Object.assign(e.plan, p.plan || {}); p.settings = p.settings || {};
  p.files = p.files || [];
  return p;
}
function openProject(p, msg) {
  state.project = normalise(clone(p));
  delete state.project.sample;
  delete state.project.asOf;
  state.year = ''; state.asset = ''; state.matchYear = ''; state.lastDone = null;
  changed();
  toast(msg || 'Project opened.');
}
function saveProject() {
  var p = clone(state.project);
  p.saved = new Date().toISOString();
  delete p.sample;
  var name = 'section-104-project-' + S.todayIso() + '.json';
  download(name, S.projectFile(p), 'application/json');
  done(name + ' saved', 'It holds your files, corrections, income and plan. Open it here next year with "Open a project" and add the new exports.');
}
function loadSample() {
  state.project = normalise(clone(SAMPLE_PROJECT));
  state.year = ''; state.asset = ''; state.matchYear = ''; state.lastDone = null;
  changed();
  toast('The sample investor is back.');
}
function startOwn() {
  var last = stored();
  state.project = emptyProject();
  state.view = 'statements';
  state.year = ''; state.asset = ''; state.matchYear = '';
  changed();
  go('statements', true);
  setTimeout(function () { var d = $('drop'); if (d) d.querySelector('button').focus({ preventScroll: true }); }, 50);
  toast(last && last.files && last.files.length ? 'A fresh project. Your last one is saved in this browser: reopen it below.' : 'A fresh project: drop your exports in.');
}

// ---------------------------------------------------------------- motion
var io = null;
function watchReveals(root) {
  if (reduced || !('IntersectionObserver' in window)) return;
  if (!io) io = new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.remove('waiting'); io.unobserve(e.target); } });
  }, { rootMargin: '0px 0px -8% 0px' });
  var vh = window.innerHeight;
  Array.prototype.forEach.call(root.querySelectorAll('.reveal'), function (s) {
    if (s.getBoundingClientRect().top > vh) { s.classList.add('waiting'); io.observe(s); }
    Array.prototype.forEach.call(s.querySelectorAll('.stagger'), function (g) { Array.prototype.forEach.call(g.children, function (c, i) { c.style.setProperty('--i', Math.min(i, 10)); }); });
  });
  // Nothing stays hidden: anything not reached is shown after a moment anyway.
  setTimeout(function () { Array.prototype.forEach.call(root.querySelectorAll('.reveal.waiting'), function (s) { if (s.getBoundingClientRect().top < window.innerHeight) s.classList.remove('waiting'); }); }, 1500);
}
// ---------------------------------------------------------------- menus, toolbar and shortcuts
// Every menu item, toolbar button and desktop shortcut names a command here.
function command(cmd) {
  if (cmd.slice(0, 5) === 'view:') { go(cmd.slice(5), true); var t = $('tab-' + cmd.slice(5)); if (t) t.focus({ preventScroll: true }); return; }
  if (cmd === 'files') $('file-input').click();
  else if (cmd === 'open') $('project-input').click();
  else if (cmd === 'save') saveProject();
  else if (cmd === 'own') startOwn();
  else if (cmd === 'sample') loadSample();
  else if (cmd === 'template') { download('section-104-template.csv', S.templateCSV()); toast('Template saved: one row per trade. Fill it in and drop it back here.'); }
  else if (cmd === 'paste') {
    state.pasteOpen = true; go('statements', true);
    setTimeout(function () { var ta = document.querySelector('#views textarea'); if (ta) ta.focus({ preventScroll: true }); }, 30);
  }
  else if (cmd === 'print') {
    if (R.years[state.year] && R.match.disposals.length) printYear(state.year);
    else toast('There is nothing to print yet: load your exports first.');
  }
  else if (cmd === 'rules' || cmd === 'about') {
    var w = $(cmd);
    roll(w, false);
    w.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
    w.focus({ preventScroll: true });
  }
}
// The button on each title bar rolls the window up to its title, and opens it again.
function roll(win, shut) {
  win.classList.toggle('rolled', shut);
  win.querySelector('[data-roll]').setAttribute('aria-expanded', shut ? 'false' : 'true');
}
function wireWindows() {
  Array.prototype.forEach.call(document.querySelectorAll('[data-roll]'), function (b) {
    var win = b.closest('.win');
    b.addEventListener('click', function (e) { e.stopPropagation(); roll(win, !win.classList.contains('rolled')); });
    b.parentNode.addEventListener('click', function () { if (win.classList.contains('rolled')) roll(win, false); });
  });
  if (narrow()) roll($('rules'), true);   // on a phone the working comes sooner; one tap opens it
}
var openMenu = null;
function closeMenu(focusBack) {
  if (!openMenu) return;
  var b = openMenu;
  openMenu = null;
  b.setAttribute('aria-expanded', 'false');
  $(b.getAttribute('aria-controls')).hidden = true;
  if (focusBack) b.focus();
}
function showMenu(b, focusFirst) {
  if (openMenu && openMenu !== b) closeMenu(false);
  var list = $(b.getAttribute('aria-controls'));
  // The View menu marks the step you are on, as a menu of the time would.
  Array.prototype.forEach.call(list.querySelectorAll('[data-cmd^="view:"]'), function (it) { it.classList.toggle('on', it.getAttribute('data-cmd') === 'view:' + state.view); });
  openMenu = b;
  b.setAttribute('aria-expanded', 'true');
  list.hidden = false;
  if (focusFirst) list.querySelector('button').focus();
}
function wireMenus() {
  var bar = $('menubar');
  var heads = Array.prototype.slice.call(bar.querySelectorAll('.menu-b'));
  heads.forEach(function (b, i) {
    b.addEventListener('click', function () { if (openMenu === b) closeMenu(false); else showMenu(b, false); });
    b.addEventListener('mouseenter', function () { if (openMenu && openMenu !== b) showMenu(b, false); });
    b.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); showMenu(b, true); }
      else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        e.preventDefault();
        var n = heads[(i + (e.key === 'ArrowRight' ? 1 : heads.length - 1)) % heads.length];
        if (openMenu) showMenu(n, false);
        n.focus();
      }
    });
  });
  bar.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && openMenu) { e.preventDefault(); closeMenu(true); return; }
    var list = e.target.closest('.menu-list');
    if (!list || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
    e.preventDefault();
    var items = Array.prototype.slice.call(list.querySelectorAll('button'));
    var k = items.indexOf(e.target) + (e.key === 'ArrowDown' ? 1 : -1);
    items[(k + items.length) % items.length].focus();
  });
  bar.addEventListener('focusout', function (e) { if (openMenu && !(e.relatedTarget && bar.contains(e.relatedTarget))) setTimeout(function () { if (openMenu && !bar.contains(document.activeElement)) closeMenu(false); }, 0); });
  document.addEventListener('pointerdown', function (e) { if (openMenu && !bar.contains(e.target)) closeMenu(false); });
  document.addEventListener('click', function (e) {
    var it = e.target.closest && e.target.closest('[data-cmd]');
    if (!it) return;
    var inMenu = !!it.closest('.menu-list');
    if (inMenu) closeMenu(true);
    command(it.getAttribute('data-cmd'));
  });
}

// ---------------------------------------------------------------- start
function start() {
  if (!reduced) document.documentElement.classList.add('motion');
  state.project = normalise(clone(SAMPLE_PROJECT));
  recompute();
  renderHeader();
  renderLanes();
  renderView(true);
  wireMenus();
  wireWindows();
  $('use-own').addEventListener('click', startOwn);
  $('open-saved').addEventListener('click', function () { $('project-input').click(); });
  $('reopen-last').addEventListener('click', function () { var last = stored(); if (last) { openProject(last, 'Reopened the project saved in this browser.'); go('statements', true); } });
  $('open-project').addEventListener('click', function () { $('project-input').click(); });
  $('save-project').addEventListener('click', saveProject);
  $('file-input').addEventListener('change', function (e) {
    var fl = e.target.files;
    if (fl && fl.length) Promise.all(Array.prototype.map.call(fl, readBlob)).then(function (x) { addFiles(flat(x)); });
    e.target.value = '';
  });
  $('project-input').addEventListener('change', function (e) {
    var f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!f) return;
    readBlob(f).then(function (x) {
      var pr = S.readProject(x.text);
      if (pr.error) { toast(pr.error + ' To load exports, use Choose files instead.'); return; }
      openProject(pr.project, 'Opened ' + f.name + ': ' + plural(pr.project.files.length, 'file') + '.');
    });
  });
  // Dropping a file anywhere on the page works too.
  document.addEventListener('dragover', function (e) { e.preventDefault(); });
  document.addEventListener('drop', function (e) {
    if (e.target.closest && e.target.closest('#drop')) return;
    e.preventDefault();
    var fl = e.dataTransfer && e.dataTransfer.files;
    if (fl && fl.length) Promise.all(Array.prototype.map.call(fl, readBlob)).then(function (x) { addFiles(flat(x)); });
  });
  document.addEventListener('pointerdown', function (e) {
    pointerBusy = !!(e.target && e.target.closest && e.target.closest('button, summary, a, label, select'));
  }, true);
  document.addEventListener('pointerup', function () {
    if (!pointerBusy) return;
    setTimeout(function () { pointerBusy = false; if (renderDue) flushRender(); }, 0);
  }, true);
  document.addEventListener('pointercancel', function () { pointerBusy = false; if (renderDue) setTimeout(flushRender, 0); }, true);
  var lastW = window.innerWidth, rt = null;
  window.addEventListener('resize', function () {
    clearTimeout(rt);
    rt = setTimeout(function () { if (Math.abs(window.innerWidth - lastW) > 40) { lastW = window.innerWidth; renderView(true); } }, 200);
  });
  window.S104UI = { state: state, result: function () { return R; }, go: go, addFiles: addFiles, loadSample: loadSample, openProject: openProject };
}
start();
})();
