/* Order day: the interface. Everything here runs on this page; no file you load is sent anywhere. */
(function () {
  'use strict';
  const M = OrderDay;
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.prototype.slice.call((root || document).querySelectorAll(sel));
  const h = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  const VIEWS = ['files', 'shelves', 'moves', 'orders', 'send', 'delivery'];
  const STATUS = {
    out: { label: 'Out of stock', tone: 'rasp' },
    short: { label: 'Runs short', tone: 'rasp' },
    order: { label: 'On this order', tone: 'lemon' },
    ok: { label: 'Enough', tone: 'mint' },
    over: { label: 'More than needed', tone: 'lilac' },
    dead: { label: 'Not selling', tone: 'dust' },
    stopped: { label: 'Not reordered', tone: 'dust' },
    nocount: { label: 'Not counted', tone: 'dust' },
  };
  const FILTERS = [
    ['all', 'Everything', ''], ['short', 'Runs short', 'rasp'], ['order', 'On this order', 'lemon'],
    ['ok', 'Enough', 'mint'], ['over', 'More than needed', 'lilac'], ['quiet', 'Not selling or stopped', 'dust'],
  ];
  const KIND_OPTIONS = [['sales', 'Sales'], ['stock', 'Stock count'], ['products', 'Product list'],
    ['suppliers', 'Supplier list'], ['adjustments', 'Calendar changes'], ['ignore', 'Leave this file out']];

  const state = {
    files: [], // { name, text, kind, mapping, ignored }
    choices: { shopFor: {}, shopAliases: {}, productMatches: {}, stockrooms: {} },
    settings: { planDate: '', overrides: {}, extraAdjustments: [] },
    isSample: true,
    sampleName: 'Sample sweet shop (invented)',
    result: null,
    view: 'shelves',
    selected: null,
    filter: 'all',
    supplierFilter: '',
    search: '',
    openFiles: {},
    openWhy: {},
    done: {},
    drafted: {},
    lastExport: null,
    goods: { supplier: '', note: null, orderFile: null, edits: {} },
  };

  // ----- small helpers -----
  const motionQuery = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  const motionOn = () => !(motionQuery && motionQuery.matches);
  function syncMotion() { document.documentElement.classList.toggle('motion', motionOn()); }
  syncMotion();
  if (motionQuery && motionQuery.addEventListener) motionQuery.addEventListener('change', syncMotion);

  function todayDay() {
    const d = new Date();
    return M.dayNumber(d.getFullYear(), d.getMonth() + 1, d.getDate());
  }
  const cur = () => (state.result ? state.result.settings.currency : '£');
  const money = (p) => M.money(p, cur());
  const shopName = (i) => (state.result && state.result.shops[i] ? state.result.shops[i].name : '');

  function toast(msg) {
    const t = $('#toast');
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { t.hidden = true; }, 4200);
  }

  function store(key, value) {
    try { if (value == null) window.localStorage.removeItem(key); else window.localStorage.setItem(key, value); return true; } catch (e) { return false; }
  }
  function load(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } }

  function download(name, text, type) {
    try {
      const blob = new Blob([text], { type: type || 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = name;
      a.rel = 'noopener';
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1500);
      return true;
    } catch (e) {
      toast('Your browser blocked the download. Try the copy button instead.');
      return false;
    }
  }

  function copyText(text, what) {
    const done = () => toast(what + ' copied: paste it where you need it.');
    const fallback = () => {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      if (ok) done(); else toast('Copying is blocked here. Use the download button instead.');
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
  }

  // ----- working out the plan -----
  function inputs() {
    return state.files.map((f) => ({ name: f.name, text: f.text }));
  }
  function fileOptions() {
    const o = {};
    for (const f of state.files) o[f.name] = { kind: f.kind === 'ignore' ? null : f.kind || null, mapping: f.mapping || null, ignored: f.kind === 'ignore' };
    return o;
  }

  function recompute(opts) {
    const o = opts || {};
    const t0 = Date.now();
    const result = M.run(inputs(), { settings: state.settings, choices: state.choices, fileOptions: fileOptions(), today: todayDay() });
    state.result = result;
    state.ms = Date.now() - t0;
    if (state.selected && !result.lines.some((l) => l.shop + '|' + l.product === state.selected)) state.selected = null;
    if (!state.selected) {
      const first = result.lines.find((l) => l.status === 'short') || result.lines.find((l) => l.status === 'order') || result.lines[0];
      state.selected = first ? first.shop + '|' + first.product : null;
    }
    renderAll(o);
    if (!state.isSample) autosave();
  }

  function autosave() {
    const json = M.projectJSON({ files: state.files, choices: state.choices, settings: settingsToSave(), savedAt: new Date().toISOString() });
    if (json.length < 4500000) store('order-day:last-plan', json);
  }

  // ----- the whole page -----
  function renderAll(opts) {
    renderHero();
    renderTabs();
    renderFiles();
    renderShelves();
    renderMoves();
    renderOrders();
    renderSend();
    renderDelivery();
    showView(state.view, Object.assign({ animate: false }, opts || {}));
  }

  function renderHero() {
    const r = state.result;
    const line = M.heroLine(r);
    $('#heroLine').innerHTML = line.html;
    $('#context').textContent = state.isSample ? state.sampleName : 'Your files: ' + plural(state.files.length, 'file');
    $('#heroNote').textContent = state.isSample
      ? 'The shops, suppliers and sales in the sample are invented. Your own files never leave this device.'
      : 'Working on your own files. Nothing you load leaves this device.';
    $('#useOwnBtn').textContent = state.isSample ? 'Plan your own order' : 'Add or change your files';
    $('#heroShop').textContent = state.isSample ? state.sampleName : 'Your own files';
    const c = M.civil(r.planDate);
    $('#heroDate').textContent = M.shortDay(r.planDate) + ' ' + c.y;
    $('#heroItems').innerHTML = heroItems(r);
    $('#heroChecks').innerHTML = heroChecks(r);
  }

  // The receipt on the first screen: one line per order, then the totals.
  function heroItems(r) {
    const real = r.orders.filter((o) => o.lines.length && !o.placeholder)
      .slice().sort((a, b) => (b.sched.today ? 1 : 0) - (a.sched.today ? 1 : 0) || a.sched.orderDay - b.sched.orderDay);
    const loose = r.orders.filter((o) => o.placeholder).reduce((a, o) => a + o.lines.length, 0);
    const s = r.summary;
    if (!real.length && !loose) {
      return '<p class="rc-empty">' + (state.files.length ? 'Nothing to order this time.' : 'No files yet: nothing to order.') + '</p>';
    }
    let out = '<p class="rc-cols" aria-hidden="true"><span>Supplier</span><span>Cases</span><span>Total</span></p><ul class="rc-list">';
    out += real.map((o) => '<li class="rc-row' + (o.sched.today ? ' is-today' : '') + '"><span class="rc-name">' + h(o.name) + '</span>' +
      '<span class="rc-qty">' + o.cases + '</span><span class="rc-amt">' + money(o.totalP) + '</span>' +
      '<span class="rc-sub">' + h((o.sched.today ? 'Order today' : 'Order ' + M.shortDay(o.sched.orderDay)) + ', arrives ' + M.shortDay(o.sched.delivery)) + '</span></li>').join('');
    if (loose) out += '<li class="rc-row"><span class="rc-name">No supplier yet</span><span class="rc-qty">' + loose + '</span><span class="rc-amt">&nbsp;</span><span class="rc-sub">' + h(plural(loose, 'line')) + ' to buy, add a supplier list</span></li>';
    out += '</ul>';
    if (real.length) {
      out += '<p class="rc-row rc-total"><span class="rc-name">Total, ' + plural(real.length, 'order') + '</span><span class="rc-qty">' + s.cases + '</span><span class="rc-amt">' + money(s.totalP) + '</span></p>';
    }
    return out;
  }

  // The slip beside it: what to look at before anything is sent.
  function heroChecks(r) {
    const first = (t) => String(t).split(/(?<=\.)\s/)[0];
    const warn = r.checks.filter((c) => c.level === 'warn').length;
    let out = '<h2 class="slip-title">Check before you send</h2>';
    if (!r.checks.length) return out + '<p class="slip-count">Nothing in the counts or sales looks odd.</p>';
    out += '<p class="slip-count">' + (warn ? plural(warn, 'thing') + ' to look at' : 'Nothing urgent') + (r.checks.length > warn ? ', ' + plural(r.checks.length - warn, 'note') : '') + '</p>';
    out += '<ul class="slip-list">' + r.checks.slice(0, 3).map((c) => '<li><span class="dot ' + (c.level === 'warn' ? 'tone-rasp' : 'tone-dust') + '"></span><span>' + h(first(c.text)) + '</span></li>').join('') + '</ul>';
    return out + '<button type="button" class="link" data-act="seeChecks">See them on the Orders page</button>';
  }

  function plural(n, a, b) { return M.plural(n, a, b); }

  function tabStatus() {
    const r = state.result;
    const s = r.summary;
    const used = r.files.filter((f) => !f.error && !f.ignored).length;
    const bad = r.files.filter((f) => f.error).length;
    const shortN = r.lines.filter((l) => l.status === 'short' || l.status === 'out').length;
    const real = r.orders.filter((o) => o.lines.length && !o.placeholder);
    return {
      files: { text: bad ? plural(bad, 'file') + ' to check' : plural(used, 'file') + ' read', tone: bad || r.data.unmatched.length ? 'rasp' : 'mint' },
      shelves: { text: shortN ? shortN + ' run short' : 'All lasting', tone: shortN ? 'rasp' : 'mint' },
      moves: { text: s.moves || s.sends ? (s.moves ? plural(s.moves, 'move') : 'No moves') + (s.sends ? ', ' + s.sends + ' van' : '') : 'Nothing to move', tone: s.moves || s.sends ? 'lemon' : 'mint' },
      orders: { text: real.length ? plural(real.length, 'order') + ', ' + money(s.totalP) : 'Nothing to order', tone: real.length ? 'lemon' : 'mint' },
      send: { text: doneCount() + ' of ' + todayItems().length + ' done', tone: doneCount() >= todayItems().length && todayItems().length ? 'mint' : '' },
      delivery: deliveryTab(),
    };
  }

  function renderTabs() {
    const st = tabStatus();
    for (const v of VIEWS) {
      $('#st-' + v).textContent = st[v].text;
      const tab = $('#tab-' + v);
      if (st[v].tone) tab.setAttribute('data-tone', st[v].tone); else tab.removeAttribute('data-tone');
    }
  }

  function showView(v, opts) {
    const o = opts || {};
    const prev = state.view;
    state.view = v;
    const dir = VIEWS.indexOf(v) - VIEWS.indexOf(prev);
    for (const name of VIEWS) {
      const sel = name === v;
      const tab = $('#tab-' + name);
      tab.setAttribute('aria-selected', sel ? 'true' : 'false');
      tab.tabIndex = sel ? 0 : -1;
      $('#view-' + name).hidden = !sel;
    }
    // keep the chosen step in sight on a narrow screen
    const inner = $('#rail .rail-inner');
    const tabEl = $('#tab-' + v);
    if (inner && tabEl && inner.scrollWidth > inner.clientWidth) {
      const left = tabEl.offsetLeft - 16;
      const right = tabEl.offsetLeft + tabEl.offsetWidth + 16 - inner.clientWidth;
      if (inner.scrollLeft > left) inner.scrollLeft = left; else if (inner.scrollLeft < right) inner.scrollLeft = right;
    }
    if (o.animate && motionOn()) {
      const kids = $$('#view-' + v + ' > *');
      kids.forEach((k, i) => {
        k.classList.remove('enter');
        void k.offsetWidth;
        k.style.setProperty('--from-x', (dir === 0 ? 0 : dir > 0 ? 16 : -16) + 'px');
        k.style.setProperty('--from-y', '0px');
        k.style.setProperty('--delay', Math.min(i * 45, 220) + 'ms');
        k.classList.add('enter');
      });
    }
    if (o.scroll) {
      // the rail sticks to the top, so its own resting place is where the hero ends
      const top = $('#top').getBoundingClientRect().bottom + window.pageYOffset;
      const mainTop = $('#main').getBoundingClientRect().top;
      const needed = o.scroll !== 'ifNeeded' || mainTop > window.innerHeight * 0.6 || mainTop < $('#rail').offsetHeight - 2;
      if (needed) window.scrollTo({ top: top, behavior: motionOn() ? 'smooth' : 'auto' });
    }
    if (v === 'shelves') drawChart();
    watchSections(v);
  }

  // Sections further down a page ease in as they reach the screen. Only with motion on,
  // and only for what is below the fold when the page is drawn, so nothing already in
  // view waits; printing and reduced motion show everything at once.
  let sectionObserver = null;
  function watchSections(v) {
    if (!motionOn() || typeof IntersectionObserver === 'undefined') return;
    if (!sectionObserver) {
      sectionObserver = new IntersectionObserver((entries) => {
        let k = 0;
        for (const e of entries) {
          if (!e.isIntersecting) continue;
          const el = e.target;
          sectionObserver.unobserve(el);
          el.style.setProperty('--delay', (k++ * 50) + 'ms');
          el.style.setProperty('--from-x', '0px');
          el.style.setProperty('--from-y', '18px');
          el.classList.remove('await');
          el.classList.add('enter');
        }
      }, { rootMargin: '0px 0px -40px 0px' });
    }
    const fold = window.innerHeight;
    for (const el of $$('#view-' + v + ' .section, #view-' + v + ' .docket, #view-' + v + ' .brief')) {
      if (el.getBoundingClientRect().top > fold) { el.classList.add('await'); sectionObserver.observe(el); }
    }
  }

  // ===================================================================
  // 1. Files
  // ===================================================================
  function renderFiles() {
    const r = state.result;
    const root = $('#view-files');
    const sales = r.files.filter((f) => f.kind === 'sales' && !f.error && !f.ignored);
    const lead = [];
    if (!state.files.length) lead.push('No files yet. Drop your till export, a stock count and your product list below.');
    else {
      const days = r.data.firstDay != null ? ' from ' + M.shortDay(r.data.firstDay) + ' to ' + M.shortDay(r.data.lastDay) : '';
      lead.push('<strong>' + plural(state.files.length, 'file') + '</strong>: sales for ' + plural(r.sellShops.length, 'shop') + days + ', ' +
        plural(r.products.length, 'product') + ' from ' + plural(r.suppliers.filter((s) => !s.placeholder).length, 'supplier') + '.');
    }
    if (state.isSample) lead.push('These are the sample\'s files: they are put away as soon as you add your own.');
    let html = '<div class="view-head"><div><h2>Your files</h2><p class="view-lead">' + lead.join(' ') + '</p></div>' +
      '<div class="head-actions"><button type="button" class="btn" data-act="clear">Start with no files</button><button type="button" class="btn" data-act="sample">Reload the sample</button></div></div>';
    html += dropZone();
    html += warningsHtml(r.warnings.filter((w) => /count|sales|product list|supplier|stockroom|order date|counted/i.test(w.text)));
    html += '<div class="files" id="fileList">' + r.files.map((f, i) => fileRow(f, i)).join('') + '</div>';
    html += namesSection(r);
    html += shopsSection(r);
    html += adjustmentsSection(r);
    html += settingsSection(r);
    root.innerHTML = html;
  }

  function dropZone() {
    const tpl = [['sales', 'sales'], ['stock', 'stock count'], ['products', 'products'], ['suppliers', 'suppliers'], ['adjustments', 'calendar changes']]
      .map(([k, n]) => '<button type="button" class="link" data-act="template" data-kind="' + k + '">' + n + '</button>').join('');
    return '<div class="drop" id="drop">' +
      '<svg class="drop-art" viewBox="0 0 64 76" aria-hidden="true"><path d="M10 4H54V64L48.5 69.5 43 64 37.5 69.5 32 64 26.5 69.5 21 64 15.5 69.5 10 64Z" fill="#fcfdfd" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round"/><path d="M18 15H46M18 23H38M18 31H46M18 39H30M34 39H46" stroke="currentColor" stroke-width="2.5" stroke-dasharray="3 2"/><path d="M18 50H46" stroke="currentColor" stroke-width="3"/></svg>' +
      '<div><h3>Drop your files here</h3><p>Till or online-shop sales exports, a stock count, your product list and your supplier list. CSV, Excel .xlsx or pasted text, any column names, in any order. Each one is read on this page and never uploaded.</p></div>' +
      '<div class="drop-actions"><button type="button" class="btn primary" data-act="pick">Choose files</button><button type="button" class="btn" data-act="paste">Paste a list</button></div>' +
      '</div>' +
      '<div class="templates"><span>Templates to fill in:</span>' + tpl + '</div>' +
      '<div class="paste panel" id="pasteBox" hidden><label class="field"><span>Paste a stock count, sales or a list straight from a spreadsheet or your notes</span>' +
      '<textarea id="pasteText" placeholder="salted caramel fudge - 7&#10;vanilla fudge: 11&#10;Brownies x6"></textarea></label>' +
      '<div class="paste-row"><label class="field"><span>What is it?</span><select id="pasteKind"><option value="">Work it out</option><option value="stock-list">A stock count (one product and count a line)</option>' +
      KIND_OPTIONS.filter((k) => k[0] !== 'ignore').map((k) => '<option value="' + k[0] + '">' + h(k[1]) + ' (with a header row)</option>').join('') + '</select></label>' +
      '<label class="field"><span>Name it</span><input type="text" id="pasteName" value="pasted-list.txt"></label>' +
      '<button type="button" class="btn primary" data-act="pasteAdd" style="align-self:flex-end">Add it</button></div></div>';
  }

  function warningsHtml(ws) {
    if (!ws.length) return '';
    return '<div class="warns">' + ws.map((w) => '<div class="warn ' + (w.level === 'note' ? 'note' : '') + '"><span class="dot ' + (w.level === 'note' ? 'tone-dust' : 'tone-rasp') + '"></span><span>' + h(w.text) + '</span></div>').join('') + '</div>';
  }

  function fileRow(f, i) {
    const src = state.files[i] || {};
    let tone = 'mint';
    let meta = '';
    if (f.error) { tone = 'rasp'; meta = f.error; } else if (src.kind === 'ignore' || f.ignored) { tone = 'dust'; meta = 'Left out of the plan.'; } else {
      const kind = M.KINDS[f.kind] || 'File';
      const layout = f.layout === 'wide' ? (f.kind === 'sales' ? ', one column per day' : ', one column per shop') : f.layout === 'list' ? ', a pasted list' : '';
      const left = f.rowsRead - f.rowsUsed;
      meta = kind + layout + '. ' + M.plural(f.rowsRead, 'row') + ' read' + (left ? ', ' + left + ' left out' : ', all used');
      if (f.assignedShop) meta += '. Put against ' + f.assignedShop + ' (' + f.assignedHow + ')';
      meta += '.';
      if (left) tone = 'lemon';
    }
    const open = !!state.openFiles[f.name] || !!f.error;
    let detail = '';
    if (open) detail = fileDetail(f, i);
    return '<div class="file tone-' + tone + '" data-file="' + i + '"><div class="file-main"><div class="file-name">' + h(f.name) + '</div><div class="file-meta">' + h(meta) + '</div></div>' +
      '<div class="file-side"><button type="button" class="btn small" data-act="fileToggle" aria-expanded="' + open + '">' + (open ? 'Hide' : 'Details') + '</button>' +
      '<button type="button" class="btn small quiet" data-act="fileRemove" aria-label="Remove ' + h(f.name) + '">Remove</button></div>' +
      '<div class="file-detail"' + (open ? '' : ' hidden') + '>' + detail + '</div></div>';
  }

  function fileDetail(f, i) {
    const src = state.files[i];
    const r = state.result;
    let out = '';
    if (f.notes && f.notes.length) out += '<ul class="notes">' + f.notes.map((n) => '<li>' + h(n) + '</li>').join('') + '</ul>';
    out += '<div class="file-controls"><label class="field"><span>This file is</span><select data-act="fileKind">' +
      '<option value="">' + h(f.kind ? (M.KINDS[f.kind] + ' (worked out)') : 'Work it out') + '</option>' +
      KIND_OPTIONS.map((k) => '<option value="' + k[0] + '"' + (src.kind === k[0] ? ' selected' : '') + '>' + h(k[1]) + '</option>').join('') + '</select></label>';
    if (!f.error && (f.kind === 'sales' || f.kind === 'stock') && f.records.some((x) => !x.shop)) {
      const chosen = state.choices.shopFor[f.name] || '';
      out += '<label class="field"><span>Which shop?</span><select data-act="fileShop"><option value="">' + h(f.assignedShop ? f.assignedShop + ' (guessed)' : 'Choose') + '</option>' +
        r.shops.map((s) => '<option' + (chosen === s.name ? ' selected' : '') + '>' + h(s.name) + '</option>').join('') + '</select></label>';
    }
    out += '</div>';
    if (f.header && f.header.length && f.layout === 'long' && f.kind) {
      const roles = M.KIND_ROLES[f.kind];
      out += '<p class="small muted" style="margin-top:14px">Columns used. Change any that were guessed wrongly:</p><div class="mapping">' + roles.map((role) => {
        const col = f.mapping[role];
        return '<label class="field"><span>' + h(M.ROLE_LABELS[role]) + '</span><select data-act="mapCol" data-role="' + role + '"><option value="">Not in this file</option>' +
          f.header.map((c, ci) => '<option value="' + ci + '"' + (col === ci ? ' selected' : '') + '>' + h(c || 'Column ' + (ci + 1)) + '</option>').join('') + '</select></label>';
      }).join('') + '</div>';
    }
    if (f.problems && f.problems.length) {
      const shown = f.problems.slice(0, 200);
      out += '<p class="small muted" style="margin-top:14px">' + M.plural(f.problems.length, 'row') + ' left out or changed, and why' + (f.problems.length > 200 ? ' (first 200 shown)' : '') + ':</p>' +
        '<div class="problems"><table><thead><tr><th>Row</th><th>Why</th><th>What it said</th></tr></thead><tbody>' +
        shown.map((p) => '<tr><td>' + p.row + '</td><td>' + h(p.reason) + '</td><td>' + h(p.text) + '</td></tr>').join('') + '</tbody></table></div>';
    }
    return out;
  }

  function namesSection(r) {
    const un = r.data.unmatched;
    const guessed = r.data.matchedByName.filter((m) => m.score < 1);
    if (!un.length && !guessed.length && !Object.keys(state.choices.productMatches).length) return '';
    const options = (sel) => r.products.filter((p) => p.inCatalogue)
      .map((p) => '<option value="' + h(p.sku || p.name) + '"' + (sel === (p.sku || p.name) ? ' selected' : '') + '>' + h(p.name) + (p.sku ? ' (' + h(p.sku) + ')' : '') + '</option>').join('') +
      '<option value="ignore">Not a stock item: leave it out</option>';
    const suggested = un.filter((u) => u.suggestion);
    let html = '<div class="section"><h3>Product names</h3><p class="sub">Names in your sales and counts are matched to your product list by code, then by spelling. Check the guesses; pick a product for anything not matched.</p><div class="grid2">';
    if (un.length) {
      html += '<div class="panel"><h4 style="margin-bottom:6px">' + plural(un.length, 'name') + ' not on your product list</h4><div class="list-rows">' + un.map((u) =>
        '<div class="list-row"><div class="from">' + h(u.name) + '<small>' + plural(u.rows, 'row') + ' in ' + h(u.files.join(', ')) +
        (u.suggestion ? '. Closest: ' + h((r.products.find((p) => (p.sku || p.name) === u.suggestion) || {}).name || u.suggestion) : '') + '</small></div>' +
        '<label class="field"><span class="visually-hidden">Match ' + h(u.name) + ' to</span><select data-act="match" data-key="' + h(u.key) + '">' +
        '<option value="" selected>Not matched yet: left out</option>' + options('') + '</select></label></div>').join('') + '</div>' +
        '<p class="small muted" style="margin-top:8px">Rows with these names are left out until you match them.' +
        (suggested.length ? ' <button type="button" class="link small" data-act="acceptClosest">Use the closest match for ' + (suggested.length === un.length ? (un.length === 1 ? 'it' : 'all ' + un.length) : suggested.length + ' of them') + '</button>' : '') + '</p></div>';
    }
    if (guessed.length) {
      html += '<div class="panel"><h4 style="margin-bottom:6px">' + plural(guessed.length, 'name') + ' matched by spelling</h4><div class="list-rows">' + guessed.map((m) =>
        '<div class="list-row"><div class="from">' + h(m.name) + '<small>read as ' + h(m.toName) + '</small></div>' +
        '<label class="field"><span class="visually-hidden">Match ' + h(m.name) + ' to</span><select data-act="match" data-key="' + h(m.key) + '">' + options(state.choices.productMatches[m.key] || m.to) + '</select></label></div>').join('') + '</div></div>';
    }
    const chosen = Object.keys(state.choices.productMatches || {});
    if (chosen.length) {
      html += '<div class="panel"><h4 style="margin-bottom:6px">Your choices</h4><div class="list-rows">' + chosen.map((k) => {
        const v = state.choices.productMatches[k];
        const prod = r.products.find((p) => (p.sku || p.name) === v);
        return '<div class="list-row"><div class="from">' + h(k.replace(/^(name|sku):/, '')) + '</div><div>' + (v === 'ignore' ? 'left out' : 'matched to ' + h(prod ? prod.name : v)) +
          ' <button type="button" class="link small" data-act="unmatch" data-key="' + h(k) + '">Undo</button></div></div>';
      }).join('') + '</div></div>';
    }
    return html + '</div></div>';
  }

  function shopsSection(r) {
    if (!r.shops.length) return '';
    return '<div class="section"><h3>Shops and stockroom</h3><p class="sub">Shops are worked out from your files, with different spellings joined up. A place that is counted but never sells anything is treated as a stockroom.</p>' +
      '<div class="panel shops">' + r.shops.map((s, i) => {
        const pat = r.patterns[i];
        let meta = s.isStockroom ? 'Stockroom: stock goes out to the shops from here' : (s.first != null ? 'Sales ' + M.shortDay(s.first) + ' to ' + M.shortDay(s.last) : 'No sales');
        if (!s.isStockroom && pat && s.first != null) {
          const shut = pat.closedWd.map((c, wd) => (c ? M.WEEKDAYS[wd] + 's' : null)).filter(Boolean);
          if (shut.length) meta += '; closed on ' + shut.join(' and ');
        }
        meta += s.counted ? '; counted' : '; no stock count';
        if (s.spellings.length > 1) meta += '; also written ' + s.spellings.filter((x) => x !== s.name).join(', ');
        meta += '.';
        const others = r.shops.filter((o) => o !== s);
        const join = others.length ? '<label class="field join"><span class="visually-hidden">' + h(s.name) + ' is the same place as</span><select data-act="joinShop" data-shop="' + h(s.name) + '">' +
          '<option value="">Its own place</option>' + others.map((o) => '<option value="' + h(o.name) + '">Same place as ' + h(o.name) + '</option>').join('') + '</select></label>' : '';
        return '<div class="shop-row"><div><b>' + h(s.name) + '</b><div class="meta">' + h(meta) + '</div></div>' +
          '<div class="shop-controls">' + join + '<label class="check"><input type="checkbox" data-act="room" data-shop="' + h(s.name) + '"' + (s.isStockroom ? ' checked' : '') + '> Stockroom</label></div></div>';
      }).join('') + joinedList() + '</div></div>';
  }

  function joinedList() {
    const al = state.choices.shopAliases || {};
    const keys = Object.keys(al);
    if (!keys.length) return '';
    return '<div class="joined">' + keys.map((k) => '<span>' + h(k) + ' is joined to ' + h(al[k]) + ' <button type="button" class="link small" data-act="unjoin" data-name="' + h(k) + '">Undo</button></span>').join('') + '</div>';
  }

  function adjustmentsSection(r) {
    const all = r.data.adjustments;
    const typed = state.settings.extraAdjustments || [];
    const cats = Array.from(new Set(r.products.map((p) => p.category).filter(Boolean))).sort();
    const list = all.length ? '<div class="adj-list">' + all.map((a) => {
      const ti = typed.findIndex((t) => t.from === M.isoDay(a.from) && t.to === M.isoDay(a.to) && (t.shop || '') === a.shop && (t.target || '') === a.target && M.parseChange(t.change) === a.mult);
      return '<div class="adj"><span class="when">' + h(a.from === a.to ? M.shortDay(a.from) : M.shortDay(a.from) + ' to ' + M.shortDay(a.to)) + '</span>' +
        '<span class="pill tone-' + (a.mult === 0 ? 'dust' : a.mult > 1 ? 'lemon' : 'lilac') + '">' + h(M.describeMult(a.mult)) + '</span>' +
        '<span class="what">' + h((a.label ? a.label + ': ' : '') + (a.target || 'everything') + ' at ' + (a.shop || 'every shop')) + '</span>' +
        (ti >= 0 ? '<button type="button" class="btn small quiet" data-act="adjRemove" data-i="' + ti + '">Remove</button>' : '<span class="small muted">from a file</span>') + '</div>';
    }).join('') + '</div>' : '<p class="muted" style="margin-bottom:12px">None yet.</p>';
    const P = r.planDate;
    return '<details class="more section" id="adjBox"' + (state.adjOpen ? ' open' : '') + '><summary>Calendar changes: busy weeks, events and closures (' + all.length + ')</summary>' +
      '<p class="sub">Tell the plan about days that will not look like the last few weeks: a Christmas rush, a local event, a day a shop is shut.</p>' + list +
      '<div class="panel"><div class="form-grid">' +
      '<label class="field"><span>From</span><input type="date" id="adjFrom" value="' + M.isoDay(P + 7) + '"></label>' +
      '<label class="field"><span>To</span><input type="date" id="adjTo" value="' + M.isoDay(P + 13) + '"></label>' +
      '<label class="field"><span>Shop</span><select id="adjShop"><option value="">Every shop</option>' + r.shops.filter((s) => !s.isStockroom).map((s) => '<option>' + h(s.name) + '</option>').join('') + '</select></label>' +
      '<label class="field"><span>Applies to</span><select id="adjTarget"><option value="">Everything</option>' + cats.map((c) => '<option>' + h(c) + '</option>').join('') +
      r.products.map((p) => '<option value="' + h(p.sku || p.name) + '">' + h(p.name) + '</option>').join('') + '</select></label>' +
      '<label class="field"><span>Change <span class="hint">pick or type, e.g. +30% or closed</span></span><input type="text" id="adjChange" value="+30%" list="changeList"><datalist id="changeList"><option value="+10%"><option value="+20%"><option value="+30%"><option value="+50%"><option value="x2"><option value="-20%"><option value="-50%"><option value="closed"></datalist></label>' +
      '<label class="field"><span>Note</span><input type="text" id="adjLabel" placeholder="Christmas market"></label>' +
      '</div><div style="margin-top:14px"><button type="button" class="btn primary" data-act="adjAdd">Add this change</button></div></div></details>';
  }

  function settingsSection(r) {
    const s = r.settings;
    const sel = (id, opts, val) => '<select id="' + id + '" data-act="setting" data-key="' + id + '">' + opts.map(([v, l]) => '<option value="' + v + '"' + (String(v) === String(val) ? ' selected' : '') + '>' + h(l) + '</option>').join('') + '</select>';
    const cats = Array.from(new Set(r.products.map((p) => p.category).filter(Boolean))).sort();
    const levels = [['0.8', '80%'], ['0.85', '85%'], ['0.9', '90%'], ['0.95', '95% (recommended)'], ['0.98', '98%'], ['0.99', '99%']];
    return '<details class="more section" id="setBox"' + (state.setOpen ? ' open' : '') + '><summary>Settings: order date, spare stock, rounding and more</summary>' +
      '<p class="sub">Every setting starts at the recommended value. Changes apply straight away.</p><div class="panel"><div class="form-grid">' +
      '<label class="field"><span>Order date <span class="hint">the day you are ordering</span></span><input type="date" id="planDate" data-act="setting" data-key="planDate" value="' + M.isoDay(r.planDate) + '"></label>' +
      '<label class="field"><span>How rarely to run out <span class="hint">share of deliveries that should arrive before the shelf is empty</span></span>' + sel('serviceLevel', levels, s.serviceLevel) + '</label>' +
      '<label class="field"><span>Weeks of sales to learn from</span>' + sel('historyWeeks', [[4, '4 weeks'], [6, '6 weeks'], [8, '8 weeks (recommended)'], [12, '12 weeks'], [16, '16 weeks']], s.historyWeeks) + '</label>' +
      '<label class="field"><span>Follow recent weeks</span>' + sel('recency', [['steady', 'Evenly: every week counts the same'], ['normal', 'A little more (recommended)'], ['quick', 'Much more: trade is changing fast']], s.recency) + '</label>' +
      '<label class="field"><span>Round up to a whole case when</span>' + sel('roundUpShare', [['0', 'Any part of a case is needed'], ['0.25', 'A quarter of a case is needed (recommended)'], ['0.5', 'Half a case is needed'], ['0.75', 'Three quarters of a case is needed']], s.roundUpShare) + '</label>' +
      '<label class="field"><span>Stop selling before the best-before date</span>' + sel('sellByMargin', [[0, 'On the date (recommended)'], [1, '1 day before'], [2, '2 days before'], [3, '3 days before']], s.sellByMargin) + '</label>' +
      '<label class="field"><span>Van days from the stockroom</span><input type="text" id="vanDays" data-act="setting" data-key="vanDays" value="' + h(s.vanDays) + '"></label>' +
      '<label class="field"><span>Smallest move between shops <span class="hint">units</span></span><input type="number" min="1" max="50" id="minMove" data-act="setting" data-key="minMove" value="' + h(s.minMove) + '"></label>' +
      '<label class="field"><span>Budget for all orders <span class="hint">leave blank for none</span></span><input type="text" inputmode="decimal" id="budget" data-act="setting" data-key="budget" value="' + (s.budgetP ? M.plainMoney(s.budgetP) : '') + '" placeholder="No limit"></label>' +
      '<label class="field"><span>Currency</span>' + sel('currency', [['£', '£ pounds'], ['€', '€ euros'], ['$', '$ dollars'], ['S$', 'S$ Singapore dollars']], s.currency) + '</label>' +
      '</div><div class="form-grid" style="margin-top:12px">' +
      '<label class="check"><input type="checkbox" data-act="setting" data-key="moves"' + (s.moves ? ' checked' : '') + '> Move stock between shops before buying</label>' +
      '<label class="check"><input type="checkbox" data-act="setting" data-key="topUp"' + (s.topUp ? ' checked' : '') + '> Top up orders to the supplier\'s minimum</label>' +
      '<label class="check"><input type="checkbox" data-act="setting" data-key="detectStockouts"' + (s.detectStockouts ? ' checked' : '') + '> Leave out days that look like stock-outs</label>' +
      '</div>' + (cats.length ? '<p class="small muted" style="margin:16px 0 8px">Run out less, or more, for some categories (fresh lines often use a lower level, since spare stock goes to waste):</p><div class="form-grid">' +
      cats.map((c) => '<label class="field"><span>' + h(c) + '</span><select data-act="catLevel" data-cat="' + h(c) + '"><option value="">Same as above</option>' + levels.map(([v, l]) => '<option value="' + v + '"' + (String(s.categoryService[c]) === v ? ' selected' : '') + '>' + h(l.replace(' (recommended)', '')) + '</option>').join('') + '</select></label>').join('') + '</div>' : '') +
      '<label class="field" style="margin-top:16px"><span>Sign the emails with</span><textarea id="signature" data-act="setting" data-key="signature" style="min-height:70px" placeholder="Your name&#10;Your shop">' + h(s.signature) + '</textarea></label>' +
      '</div></details>';
  }

  // ===================================================================
  // 2. Shelves
  // ===================================================================
  function lineKey(l) { return l.shop + '|' + l.product; }
  function filterMatch(l) {
    const f = state.filter;
    if (f === 'all') return true;
    if (f === 'short') return l.status === 'short' || l.status === 'out';
    if (f === 'quiet') return l.status === 'dead' || l.status === 'stopped' || l.status === 'nocount';
    return l.status === f;
  }

  function tillText(l) {
    const r = state.result;
    if (l.status === 'stopped') return 'not reordered';
    if (l.status === 'nocount') return 'not counted';
    if (l.status === 'dead') return 'not selling';
    if (l.rate <= 0) return 'no sales';
    if (l.runOut == null) return 'lasts 60+ days';
    if (l.runOut <= r.planDate) return 'out today';
    return 'out ' + M.shortDay(l.runOut).replace(/ \d+ \w+$/, ' ' + M.civil(l.runOut).d);
  }

  function renderShelves() {
    const r = state.result;
    const root = $('#view-shelves');
    if (!r.lines.length) {
      root.innerHTML = '<div class="view-head"><div><h2>Shelves</h2></div></div><div class="empty-state"><b>Nothing to show yet</b>Add sales and a stock count on the Files page, and every product in every shop appears here with how long it will last.</div>';
      return;
    }
    const counts = {};
    for (const f of FILTERS) counts[f[0]] = 0;
    for (const l of r.lines) { for (const f of FILTERS) { const save = state.filter; state.filter = f[0]; if (filterMatch(l)) counts[f[0]]++; state.filter = save; } }
    const shortN = counts.short;
    const risk = r.summary.atRiskUnits;
    let lead = shortN ? '<strong>' + plural(shortN, 'line') + ' will run short</strong> before stock can arrive' : '<strong>Every line lasts</strong> until stock can arrive';
    lead += risk ? ', and <strong>' + M.fmtUnits(risk) + ' units</strong> are likely to pass their best-before date.' : '.';
    lead += ' Pick any square to see why.';
    const sups = r.suppliers.filter((s, i) => r.lines.some((l) => l.supplier === i));
    let html = '<div class="view-head"><div><h2>Shelves on ' + h(M.longDay(r.planDate).replace(/ \d{4}$/, '')) + '</h2><p class="view-lead">' + lead + '</p></div></div>';
    html += '<div class="shelf-tools"><div class="legend" role="group" aria-label="Show">' + FILTERS.map(([k, label, tone]) =>
      '<button type="button" class="filter ' + (tone ? 'tone-' + tone : '') + '" data-act="filter" data-f="' + k + '" aria-pressed="' + (state.filter === k) + '">' + (tone ? '<span class="dot"></span>' : '') + h(label) + ' <span class="count">' + counts[k] + '</span></button>').join('') + '</div>' +
      '<label class="field"><span class="visually-hidden">Supplier</span><select data-act="supFilter"><option value="">Every supplier</option>' + sups.map((s) => '<option' + (state.supplierFilter === s.name ? ' selected' : '') + '>' + h(s.name) + '</option>').join('') + '</select></label>' +
      '<label class="field"><span class="visually-hidden">Find a product</span><input type="search" data-act="search" placeholder="Find a product" value="' + h(state.search) + '"></label></div>';
    html += '<div class="shelf-layout"><div class="shelf-wrap">' + shelfTable(r) + '</div><aside class="detail" id="detail" aria-live="polite">' + detailHtml() + '</aside></div>';
    root.innerHTML = html;
  }

  function shelfTable(r) {
    const shops = r.sellShops;
    const at = {};
    for (const l of r.lines) at[lineKey(l)] = l;
    const q = state.search.trim().toLowerCase();
    let rows = '';
    let rowNo = 0;
    const bySup = r.suppliers.map((s, i) => i);
    for (const si of bySup) {
      if (state.supplierFilter && r.suppliers[si].name !== state.supplierFilter) continue;
      const prods = r.products.map((p, i) => i).filter((p) => r.products[p].supplierIdx === si && shops.some((s) => at[s + '|' + p]))
        .filter((p) => !q || r.products[p].name.toLowerCase().indexOf(q) >= 0 || String(r.products[p].sku).toLowerCase().indexOf(q) >= 0)
        .filter((p) => shops.some((s) => at[s + '|' + p] && filterMatch(at[s + '|' + p])))
        .sort((a, b) => (r.products[a].name < r.products[b].name ? -1 : 1));
      if (!prods.length) continue;
      const sup = r.suppliers[si];
      rows += '<tr class="group"><th colspan="' + (shops.length + 1) + '" scope="colgroup">' + h(sup.name) + (sup.deliversTo === 'stockroom' ? ' <span class="muted">(to the stockroom, then by van)</span>' : '') + '</th></tr>';
      for (const p of prods) {
        const prod = r.products[p];
        const delay = Math.min(rowNo * 18, 360);
        rowNo++;
        rows += '<tr class="' + (motionOn() ? 'enter' : '') + '" style="--delay:' + delay + 'ms;--from-y:6px"><th scope="row">' + h(prod.name) + '<small>' + h(prod.sku || prod.category) + '</small></th>' + shops.map((s) => {
          const l = at[s + '|' + p];
          if (!l) return '<td><span class="cell empty">not stocked</span></td>';
          const st = STATUS[l.status] || STATUS.ok;
          const key = lineKey(l);
          const dim = !filterMatch(l) ? ' style="opacity:.35"' : '';
          return '<td><button type="button" class="cell tone-' + st.tone + '" data-act="cell" data-key="' + key + '" aria-pressed="' + (state.selected === key) + '"' + dim +
            ' aria-label="' + h(prod.name + ' at ' + r.shops[s].name + ': ' + M.fmtUnits(l.onHandAfterMoves) + ' in stock, ' + st.label) + '"><span class="have">' + M.fmtUnits(l.onHandAfterMoves) + '</span><span class="till">' + h(tillText(l)) + '</span></button></td>';
        }).join('') + '</tr>';
      }
    }
    if (!rows) rows = '<tr><td colspan="' + (shops.length + 1) + '" style="padding:20px" class="muted">Nothing matches. Try another filter.</td></tr>';
    return '<table class="shelf"><caption class="visually-hidden">Stock in each shop after moves, and when it runs out</caption><thead><tr><th scope="col">Product</th>' +
      shops.map((s) => '<th scope="col">' + h(r.shops[s].name) + '</th>').join('') + '</tr></thead><tbody>' + rows + '</tbody></table>';
  }

  function detailHtml() {
    const r = state.result;
    const l = r.lines.find((x) => lineKey(x) === state.selected);
    if (!l) return '<div class="panel"><p class="muted">Pick a square to see its sales, its stock and why it is ordered the way it is.</p></div>';
    const prod = r.products[l.product];
    const sup = r.suppliers[l.supplier];
    const st = STATUS[l.status] || STATUS.ok;
    const e = l.ev || {};
    const next = l.direct ? (e.A1 != null ? M.shortDay(e.A1) : '') : (r.van ? M.shortDay(r.van.next) + ' (van)' : '');
    const onOrder = l.direct ? (l.cases ? plural(l.cases, 'case') + ' of ' + prod.caseSize : 'none') : (l.sendIn ? M.fmtUnits(l.sendIn) + ' by van' : 'none');
    return '<div class="panel grow" id="detailPanel"><div style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start"><div><h3>' + h(prod.name) + '</h3><p class="where">' + h(r.shops[l.shop].name + ' · ' + sup.name) + '</p></div>' +
      '<span class="pill tone-' + st.tone + '">' + h(st.label) + '</span></div>' +
      '<div class="facts"><div class="fact"><b>' + M.round1(l.rate).toFixed(1) + '</b><span>sold a day</span></div>' +
      '<div class="fact"><b>' + M.fmtUnits(l.onHandAfterMoves) + '</b><span>in stock' + (l.moveIn ? ', ' + M.fmtUnits(l.moveIn) + ' moved in' : '') + (l.moveOut ? ', ' + M.fmtUnits(l.moveOut) + ' moved out' : '') + '</span></div>' +
      '<div class="fact"><b>' + h(l.runOut == null ? '60+ d' : M.shortDay(l.runOut).split(' ').slice(0, 2).join(' ')) + '</b><span>runs out</span></div>' +
      '<div class="fact"><b>' + h(next.split(' ').slice(0, 2).join(' ')) + '</b><span>next stock in</span></div>' +
      '<div class="fact"><b>' + h(onOrder.replace(/ of \d+$/, '')) + '</b><span>' + (l.direct ? 'on this order' : 'from the stockroom') + '</span></div>' +
      '<div class="fact"><b>' + (l.atRisk ? M.fmtUnits(l.atRisk) : '0') + '</b><span>likely out of date</span></div></div>' +
      '<div id="chartBox"></div><div class="chart-key"><span><i style="background:var(--ink-3)"></i>sold each day</span><span><i style="background:var(--rasp)"></i>looked out of stock</span><span><i style="background:var(--lemon)"></i>unusual day, counted lower</span><span><i style="background:var(--light)"></i>expected</span></div>' +
      '<ul class="reasons">' + l.reasons.map((t) => '<li>' + h(t) + '</li>').join('') + '</ul>' +
      (l.direct && l.cases ? '<p style="margin-top:14px"><button type="button" class="link" data-act="goOrder" data-sup="' + l.supplier + '">See it on the ' + h(sup.name) + ' order</button></p>' : '') + '</div>';
  }

  // A chart of the weeks of sales behind the forecast, drawn to the panel's real width
  // so its text stays readable on a phone.
  function drawChart() {
    const box = $('#chartBox');
    if (!box || !state.result) return;
    const r = state.result;
    const l = r.lines.find((x) => lineKey(x) === state.selected);
    if (!l) { box.innerHTML = ''; return; }
    const W = Math.max(260, Math.floor(box.clientWidth || 480));
    const Hh = W < 420 ? 170 : 190;
    const P = r.planDate;
    // start where this shop's sales start, so a short export does not leave weeks of empty chart
    const sh = r.shops[l.shop];
    const start = Math.max(P - 7 * r.historyWeeks, sh && sh.first != null ? sh.first - 1 : P - 7 * r.historyWeeks);
    const ahead = 14;
    const days = P - start + ahead;
    const pad = { l: 30, r: 8, t: 12, b: 26 };
    const iw = W - pad.l - pad.r;
    const ih = Hh - pad.t - pad.b;
    const sales = {};
    l.demand.days.forEach((d, i) => { sales[d] = l.demand.units[i]; });
    const so = new Set(l.demand.stockout);
    const outl = {};
    for (const o of l.demand.outlier) outl[o.day] = o;
    let max = 1;
    for (let d = start; d < P; d++) if (sales[d] != null) max = Math.max(max, sales[d]);
    const fc = [];
    for (let d = P; d < P + ahead; d++) { const v = l.fday(d); fc.push(v); max = Math.max(max, v); }
    max = niceMax(max);
    const bw = iw / days;
    const x = (d) => pad.l + (d - start) * bw;
    const y = (v) => pad.t + ih - (v / max) * ih;
    let svg = '<svg class="chart" width="' + W + '" height="' + Hh + '" viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="' + h('Daily sales since ' + M.shortDay(start) + ' and the expected sales for the next two weeks') + '">';
    for (let k = 0; k <= 2; k++) {
      const v = (max * k) / 2;
      svg += '<line x1="' + pad.l + '" x2="' + (W - pad.r) + '" y1="' + y(v) + '" y2="' + y(v) + '" stroke="#d6d7dc" stroke-width="1"/>';
      svg += '<text x="' + (pad.l - 6) + '" y="' + (y(v) + 4) + '" text-anchor="end">' + M.fmtUnits(v) + '</text>';
    }
    for (let d = start; d < P; d++) {
      if (so.has(d)) {
        svg += '<rect x="' + (x(d) + 0.5) + '" y="' + (pad.t + ih - 6) + '" width="' + Math.max(1, bw - 1) + '" height="6" fill="#c1121f"/>';
        continue;
      }
      const v = sales[d];
      if (v == null || v <= 0) continue;
      const o = outl[d];
      const fill = o ? '#e0b800' : '#8b8b95';
      svg += '<rect x="' + (x(d) + 0.5) + '" y="' + y(v) + '" width="' + Math.max(1, bw - 1) + '" height="' + (pad.t + ih - y(v)) + '" fill="' + fill + '" rx="1"/>';
    }
    svg += '<line x1="' + x(P) + '" x2="' + x(P) + '" y1="' + pad.t + '" y2="' + (pad.t + ih) + '" stroke="#18181b" stroke-dasharray="3 3" stroke-width="1"/>';
    let path = '';
    fc.forEach((v, i) => { path += (i ? 'L' : 'M') + (x(P + i) + bw / 2).toFixed(1) + ' ' + y(v).toFixed(1); });
    svg += '<path d="' + path + '" fill="none" stroke="#18181b" stroke-width="2"/>';
    fc.forEach((v, i) => { svg += '<circle cx="' + (x(P + i) + bw / 2).toFixed(1) + '" cy="' + y(v).toFixed(1) + '" r="2.2" fill="#18181b"/>'; });
    const marks = [];
    if (l.direct && l.ev) { marks.push([l.ev.A1, 'delivery']); marks.push([l.ev.A2, 'next']); } else if (r.van) marks.push([r.van.next, 'van']);
    // labels go in the first row where they do not run into another one
    const rows = [];
    const place = (x0, x1) => {
      let row = 0;
      while ((rows[row] || []).some(([a, b]) => x0 < b + 4 && x1 > a - 4)) row++;
      (rows[row] = rows[row] || []).push([x0, x1]);
      return row;
    };
    const textW = (t) => t.length * 6.7 + 2;
    const todayW = textW('today');
    const todayRow = place(x(P) - 4 - todayW, x(P) - 4);
    svg += '<text class="lbl" x="' + (x(P) - 4) + '" y="' + (pad.t + 10 + 14 * todayRow) + '" text-anchor="end">today</text>';
    for (const [d, label] of marks) {
      if (d == null || d >= P + ahead) continue;
      const mx = x(d) + bw / 2;
      const w = textW(label);
      const right = mx + 4 + w <= W - 2;
      const row = right ? place(mx + 4, mx + 4 + w) : place(mx - 4 - w, mx - 4);
      svg += '<line x1="' + mx + '" x2="' + mx + '" y1="' + (pad.t + 14 * row) + '" y2="' + (pad.t + ih) + '" stroke="#0b6e43" stroke-width="1.5" stroke-dasharray="4 2"/>';
      svg += '<text class="lbl" x="' + (right ? mx + 4 : mx - 4) + '" y="' + (pad.t + 10 + 14 * row) + '" text-anchor="' + (right ? 'start' : 'end') + '">' + label + '</text>';
    }
    const step = Math.max(1, Math.ceil(44 / (bw * 7))) * 7;
    for (let d = start; x(d) < x(P) - 50; d += step) {
      const c = M.civil(d);
      svg += '<text x="' + x(d) + '" y="' + (Hh - 8) + '">' + c.d + ' ' + M.longDay(d).split(' ')[2].slice(0, 3) + '</text>';
    }
    svg += '<text x="' + (W - pad.r) + '" y="' + (Hh - 8) + '" text-anchor="end">' + M.civil(P + ahead - 1).d + ' ' + M.longDay(P + ahead - 1).split(' ')[2].slice(0, 3) + '</text>';
    box.innerHTML = svg + '</svg>';
  }

  function niceMax(v) {
    const steps = [2, 4, 6, 8, 10, 12, 16, 20, 24, 30, 40, 50, 60, 80, 100, 120, 160, 200, 300, 400, 500, 1000];
    for (const s of steps) if (v <= s) return s;
    return Math.ceil(v / 500) * 500;
  }

  // ===================================================================
  // 3. Moves
  // ===================================================================
  function renderMoves() {
    const r = state.result;
    const root = $('#view-moves');
    const s = r.summary;
    const roomName = r.room >= 0 ? r.shops[r.room].name : 'the stockroom';
    let lead = '';
    if (!s.moves && !s.sends) lead = 'Nothing needs moving today: every shop has what it needs until stock arrives.';
    else {
      const bits = [];
      if (s.moves) bits.push('<strong>' + plural(s.moves, 'move') + ' between shops today</strong> (' + M.fmtUnits(s.movedUnits) + ' units)');
      if (s.sends) bits.push('<strong>' + plural(s.sends, 'line') + ' on the van</strong> from ' + h(roomName) + ' on ' + h(M.shortDay(r.van.first)));
      lead = bits.join(' and ') + '. Moves come before buying, so the orders already allow for them.';
    }
    let html = '<div class="view-head"><div><h2>Moves</h2><p class="view-lead">' + lead + '</p></div>' +
      '<div class="head-actions"><button type="button" class="btn" data-act="copyMoves">Copy the pick list</button><button type="button" class="btn" data-act="dlMoves">Download CSV</button><button type="button" class="btn" data-act="print" data-what="moves">Print</button></div></div>';
    const tones = { expiry: 'lilac', urgent: 'rasp', spare: 'mint' };
    const kindWord = { expiry: 'before its date', urgent: 'running short', spare: 'instead of buying' };
    if (r.moves.length) {
      const routes = {};
      const order = [];
      for (const m of r.moves) {
        const k = m.from + '>' + m.to;
        if (!routes[k]) { routes[k] = []; order.push(k); }
        routes[k].push(m);
      }
      html += '<div class="section"><h3>Between shops today</h3><p class="sub">Each move is marked with why: running short before its delivery, before its best-before date where it is, or spare stock used instead of buying more.</p><div class="routes">' + order.map((k, i) => {
        const ms = routes[k];
        return '<div class="panel route ' + (motionOn() ? 'enter' : '') + '" style="--delay:' + (i * 50) + 'ms"><div class="route-head">' + h(r.shops[ms[0].from].name) + ' <span class="arrow" aria-hidden="true">to</span> ' + h(r.shops[ms[0].to].name) + '</div><ul>' +
          ms.map((m) => '<li class="tone-' + tones[m.kind] + '"><span class="qty">' + M.fmtUnits(m.qty) + '</span><span><b>' + h(r.products[m.product].name) + '</b> <span class="pill tone-' + tones[m.kind] + '">' + kindWord[m.kind] + '</span></span><span class="why">' + h(m.reason) + '</span></li>').join('') + '</ul></div>';
      }).join('') + '</div></div>';
    }
    if (r.sends.length) {
      const byShop = {};
      const order = [];
      for (const sd of r.sends) { if (!byShop[sd.to]) { byShop[sd.to] = []; order.push(sd.to); } byShop[sd.to].push(sd); }
      html += '<div class="section"><h3>On the van from ' + h(roomName) + ', ' + h(M.longDay(r.van.first).replace(/ \d{4}$/, '')) + '</h3><p class="sub">Enough for each shop to last until the van after, on ' + h(M.shortDay(r.van.next)) + '. Change the van days in the settings on the Files page.</p><div class="van">' +
        order.map((s, i) => '<div class="panel route ' + (motionOn() ? 'enter' : '') + '" style="--delay:' + (i * 50) + 'ms"><div class="route-head">' + h(r.shops[s].name) + ' <span class="muted small">' + plural(byShop[s].length, 'line') + '</span></div><ul>' +
          byShop[s].map((sd) => '<li><span class="qty">' + M.fmtUnits(sd.qty) + '</span><span>' + h(r.products[sd.product].name) + '</span></li>').join('') + '</ul></div>').join('') + '</div></div>';
    }
    if (r.expiry.length) {
      html += '<div class="section"><h3>Still likely to go out of date</h3><p class="sub">After the moves, these are expected to pass their best-before date before they sell. Put them at the front, bundle them or mark them down.</p><div class="panel" style="padding:6px 18px"><table class="lines"><thead><tr><th>Shop</th><th>Product</th><th class="r">Units</th><th>Best before</th><th class="r hide-phone">Cost</th></tr></thead><tbody>' +
        r.expiry.map((x) => '<tr><td>' + h(r.shops[x.shop].name) + '</td><td class="prod">' + h(r.products[x.product].name) + '</td><td class="r">' + x.qty + '</td><td>' + h(M.shortDay(x.bestBefore)) + '</td><td class="r hide-phone">' + (x.valueP != null ? money(x.valueP) : '') + '</td></tr>').join('') + '</tbody></table></div></div>';
    }
    if (!r.moves.length && !r.sends.length && !r.expiry.length) html += '<div class="empty-state"><b>Nothing to move</b>When one shop has more than it needs and another would run short, or stock would go out of date in one place but sell in time in another, the moves appear here.</div>';
    root.innerHTML = html;
  }

  // ===================================================================
  // 4. Orders
  // ===================================================================
  function renderOrders() {
    const r = state.result;
    const root = $('#view-orders');
    const real = r.orders.filter((o) => o.lines.length);
    const today = real.filter((o) => o.sched.today && !o.placeholder);
    let lead;
    if (!real.length) lead = 'Nothing needs ordering: every shop has enough until the deliveries after next.';
    else lead = (today.length ? '<strong>' + plural(today.length, 'order') + ' to send today</strong>' : 'No orders are due today') +
      (real.length > today.length ? ', and ' + (real.length - today.length) + ' more on later order days' : '') + '. Change any quantity: the totals and the minimum-order checks update as you go.';
    const budget = r.settings.budgetP;
    let html = '<div class="view-head"><div><h2>Orders</h2><p class="view-lead">' + lead + '</p></div>' +
      '<div class="head-actions"><button type="button" class="btn" data-act="dlAllOrders">All orders as CSV</button><button type="button" class="btn" data-act="print" data-what="orders">Print all</button></div></div>';
    html += '<div class="order-tools"><div><div class="total-big">' + money(r.summary.totalP) + '</div><div class="muted">' + plural(r.summary.cases, 'case') + ' across ' + plural(real.filter((o) => !o.placeholder).length, 'order') +
      (budget ? ', budget ' + money(budget) : '') + '</div></div>' +
      '<label class="field" style="max-width:220px"><span>Budget for all orders</span><input type="text" inputmode="decimal" data-act="budget" value="' + (budget ? M.plainMoney(budget) : '') + '" placeholder="No limit"></label></div>';
    html += warningsHtml(r.warnings.filter((w) => /budget|supplier|minimum/i.test(w.text)));
    html += checksHtml(r);
    html += '<div class="dockets">' + real.map((o, i) => docket(o, i)).join('') + '</div>';
    if (!real.length) html += '<div class="empty-state"><b>No orders this time</b>If you expected some, check the Shelves page: lines without a stock count, a supplier or recent sales are not ordered.</div>';
    root.innerHTML = html;
  }

  // Things worth a look before the orders go: big quantities, odd counts, sudden jumps.
  function checksHtml(r) {
    if (!r.checks.length) return '';
    const warn = r.checks.filter((c) => c.level === 'warn').length;
    return '<details class="panel checks" id="checks"' + (warn ? ' open' : '') + '><summary><b>Check before you send</b> <span class="muted">' +
      (warn ? plural(warn, 'thing') + ' to look at' : 'nothing urgent') + (r.checks.length > warn ? ', ' + plural(r.checks.length - warn, 'note') : '') + '</span></summary><ul>' +
      r.checks.map((c) => '<li><span class="dot ' + (c.level === 'warn' ? 'tone-rasp' : 'tone-dust') + '"></span><span>' + h(c.text) +
        (c.product != null && c.shop != null ? ' <button type="button" class="link small" data-act="showLine" data-key="' + c.shop + '|' + c.product + '">Show it</button>' : '') + '</span></li>').join('') +
      '</ul></details>';
  }

  function docket(o, i) {
    const r = state.result;
    const sched = o.sched;
    const when = o.placeholder ? 'These lines have no supplier in your product list.' :
      (sched.today ? '<strong>Order today</strong>' : 'Order on <strong>' + h(M.longDay(sched.orderDay).replace(/ \d{4}$/, '')) + '</strong>') +
      ', delivered <strong>' + h(M.longDay(sched.delivery).replace(/ \d{4}$/, '')) + '</strong> to ' + h(o.deliversTo === 'stockroom' ? M.deliverToName(r, o) : 'each shop') +
      '. Next order day ' + h(M.shortDay(sched.nextOrderDay)) + '.';
    let minbar = '';
    if (o.minOrderP) {
      const share = Math.min(1, o.totalP / o.minOrderP);
      minbar = '<div class="minbar"><span>Minimum order ' + money(o.minOrderP) + '</span><span>' + (o.totalP >= o.minOrderP ? 'reached' : money(o.minOrderP - o.totalP) + ' short') + '</span>' +
        '<div class="track" role="img" aria-label="' + h(money(o.totalP) + ' of the ' + money(o.minOrderP) + ' minimum') + '"><div class="fill' + (o.totalP < o.minOrderP ? ' under' : '') + '" style="width:' + (share * 100).toFixed(1) + '%"></div></div></div>';
    }
    let rows = '';
    let lastShop = null;
    for (const l of o.lines) {
      const shopLabel = l.pooled ? M.deliverToName(r, o) : l.shopName;
      if (shopLabel !== lastShop) { rows += '<tr class="shop-row-head"><td colspan="5">' + h(shopLabel) + '</td></tr>'; lastShop = shopLabel; }
      const open = !!state.openWhy[l.key];
      rows += '<tr class="' + (l.overridden ? 'changed' : '') + '"><td class="prod">' + h(l.name) + '<small>' + h((l.sku ? l.sku + ' · ' : '') + (l.caseSize > 1 ? 'case of ' + l.caseSize : 'single units')) + '</small>' +
        '<button type="button" class="why-btn" data-act="why" data-key="' + h(l.key) + '" aria-expanded="' + open + '">' + (open ? 'Hide why' : 'Why ' + l.cases + '?') + '</button></td>' +
        '<td><div class="stepper" role="group" aria-label="' + h('Cases of ' + l.name + ' for ' + shopLabel) + '"><button type="button" data-act="step" data-key="' + h(l.key) + '" data-d="-1" aria-label="One case fewer">−</button><input class="case-in" type="text" inputmode="numeric" autocomplete="off" aria-label="' + h('Cases of ' + l.name) + '" data-act="setCases" data-key="' + h(l.key) + '" value="' + l.cases + '"><button type="button" data-act="step" data-key="' + h(l.key) + '" data-d="1" aria-label="One case more">+</button></div></td>' +
        '<td class="r hide-phone">' + l.units + '</td><td class="r">' + (l.lineP != null ? money(l.lineP) : '<span class="muted">no cost</span>') + '</td>' +
        '<td class="r">' + (l.overridden ? '<button type="button" class="why-btn" data-act="reset" data-key="' + h(l.key) + '">Undo</button>' : '') + '</td></tr>';
      if (open) rows += '<tr class="why-row"><td colspan="5"><ul class="grow" style="transform-origin:top left">' + l.reasons.map((t) => '<li>' + h(t) + '</li>').join('') + '</ul></td></tr>';
    }
    // lines taken off by hand stay listed so they can be put back
    const ov = state.settings.overrides || {};
    for (const k of Object.keys(ov)) {
      if (ov[k] !== 0 || k.indexOf(o.name + '|') !== 0) continue;
      const parts = k.split('|');
      const prod = r.products.find((p) => (p.sku || p.name) === parts[2]);
      rows += '<tr class="removed"><td class="prod">' + h(prod ? prod.name : parts[2]) + '<small>' + h(parts[1] === '*' ? 'for all shops' : 'for ' + parts[1]) + ' · taken off by you</small></td>' +
        '<td colspan="3"></td><td class="r"><button type="button" class="why-btn" data-act="reset" data-key="' + h(k) + '">Put it back</button></td></tr>';
    }
    // anything else from this supplier can be added by hand
    let add = '';
    if (!o.placeholder) {
      const have = new Set(o.lines.map((l) => l.key).concat(Object.keys(ov)));
      const prods = r.products.filter((p) => p.supplierIdx === o.supplier && p.inCatalogue !== false);
      const targets = o.deliversTo === 'stockroom' ? [['*', M.deliverToName(r, o)]] : r.shops.filter((s) => !s.isStockroom).map((s) => [s.name, s.name]);
      const groups = targets.map(([t, label]) => {
        const opts = prods.filter((p) => !have.has(o.name + '|' + t + '|' + (p.sku || p.name)))
          .map((p) => '<option value="' + h(o.name + '|' + t + '|' + (p.sku || p.name)) + '">' + h(p.name) + '</option>').join('');
        return opts ? (targets.length > 1 ? '<optgroup label="' + h('For ' + label) + '">' + opts + '</optgroup>' : opts) : '';
      }).join('');
      if (groups) add = '<label class="field add-line"><span>Add a product to this order</span><select data-act="addLine"><option value="">Choose a product</option>' + groups + '</select></label>';
    }
    const notes = o.notes.length ? '<ul class="docket-notes">' + o.notes.map((n) => '<li>' + h(n) + '</li>').join('') + '</ul>' : '';
    const drafted = !!state.drafted[o.name];
    return '<article class="panel docket ' + (motionOn() ? 'enter' : '') + '" style="--delay:' + (i * 60) + 'ms" data-sup="' + o.supplier + '" id="docket-' + o.supplier + '">' +
      '<div class="docket-head"><div><h3>' + h(o.name) + '</h3><p class="docket-when">' + when + '</p></div>' +
      '<div class="docket-total"><b>' + money(o.totalP) + '</b><span>' + plural(o.cases, 'case') + ', ' + plural(o.units, 'unit') + '</span></div></div><div class="perf" aria-hidden="true"></div>' +
      '<div class="docket-body">' + minbar + notes + '<table class="lines"><thead><tr><th>Product</th><th>Cases</th><th class="r hide-phone">Units</th><th class="r">Cost</th><th class="r"><span class="visually-hidden">Undo</span></th></tr></thead><tbody>' + rows + '</tbody></table>' + add +
      (o.placeholder ? '' : '<div class="docket-actions"><button type="button" class="btn primary" data-act="eml" data-sup="' + o.supplier + '">Email draft</button><button type="button" class="btn" data-act="copyOrder" data-sup="' + o.supplier + '">Copy the order</button>' +
        '<button type="button" class="btn" data-act="csvOrder" data-sup="' + o.supplier + '">CSV</button><button type="button" class="btn" data-act="printOrder" data-sup="' + o.supplier + '">Print</button><button type="button" class="btn quiet" data-act="receiving" data-sup="' + o.supplier + '">Delivery checklist</button></div>') +
      '</div><div class="stamp" ' + (drafted ? '' : 'hidden') + '>Drafted</div></article>';
  }

  // ===================================================================
  // 5. Send
  // ===================================================================
  function todayItems() {
    const r = state.result;
    if (!r) return [];
    const items = [];
    if (r.summary.checks) items.push({ id: 'checks', title: 'Look over ' + plural(r.summary.checks, 'thing') + ' before sending', sub: 'Quantities that look big, counts that look odd or products missing from a count.', act: 'goChecks', button: 'See them' });
    for (const o of r.orders) {
      if (!o.lines.length || o.placeholder || !o.sched.today) continue;
      items.push({ id: 'order:' + o.name, title: 'Send the order to ' + o.name, sub: plural(o.cases, 'case') + ', ' + money(o.totalP) + (o.email ? ', to ' + o.email : '') + '. Arrives ' + M.shortDay(o.sched.delivery) + '.', act: 'eml', sup: o.supplier, button: 'Email draft' });
    }
    if (r.moves.length) items.push({ id: 'moves', title: 'Move stock between shops', sub: plural(r.moves.length, 'line') + ', ' + M.fmtUnits(r.summary.movedUnits) + ' units.', act: 'copyMoves', button: 'Copy pick list' });
    if (r.sends.length && r.van.first === r.planDate) items.push({ id: 'van', title: 'Load the van from the stockroom', sub: plural(r.sends.length, 'line') + ', ' + M.fmtUnits(r.summary.sentUnits) + ' units.', act: 'print', what: 'moves', button: 'Print the van sheet' });
    if (r.expiry.length) items.push({ id: 'expiry', title: 'Put near-dated stock at the front', sub: M.fmtUnits(r.summary.atRiskUnits) + ' units likely to pass their best-before date.', act: 'dlExpiry', button: 'Download list' });
    const later = r.orders.filter((o) => o.lines.length && !o.placeholder && !o.sched.today);
    if (later.length) items.push({ id: 'later', title: 'Put the next order days in your calendar', sub: later.map((o) => o.name + ' on ' + M.shortDay(o.sched.orderDay)).join(', ') + '.', act: 'ics', button: 'Calendar file' });
    items.push({ id: 'save', title: 'Save this plan to reopen next time', sub: 'One file with your files, choices and changes. Nothing is stored anywhere else.', act: 'savePlan', button: 'Save plan file' });
    return items;
  }
  function doneCount() { return todayItems().filter((it) => state.done[it.id]).length; }

  function renderSend() {
    const r = state.result;
    const root = $('#view-send');
    const items = todayItems();
    const left = items.length - doneCount();
    let html = '<div class="view-head"><div><h2>Today, ' + h(M.longDay(r.planDate).replace(/ \d{4}$/, '')) + '</h2><p class="view-lead">' +
      (left ? '<strong>' + plural(left, 'thing') + ' still to do.</strong> Each button gives you the file or text for that step; tick it off when it is done.' : '<strong>All done.</strong> Save the plan so next week starts from here.') + '</p></div></div>';
    html += '<ol class="today">' + items.map((it, i) => '<li class="' + (state.done[it.id] ? 'done ' : '') + (motionOn() ? 'enter' : '') + '" style="--delay:' + (i * 40) + 'ms">' +
      '<button type="button" class="tick" data-act="tick" data-id="' + h(it.id) + '" aria-pressed="' + !!state.done[it.id] + '" aria-label="' + h((state.done[it.id] ? 'Done: ' : 'Mark as done: ') + it.title) + '"></button>' +
      '<div class="todo-text"><strong>' + h(it.title) + '</strong><span>' + h(it.sub) + '</span></div>' +
      '<button type="button" class="btn ' + (i === items.findIndex((x) => !state.done[x.id]) ? 'primary' : '') + '" data-act="' + it.act + '" data-done="' + h(it.id) + '"' + (it.sup != null ? ' data-sup="' + it.sup + '"' : '') + (it.what ? ' data-what="' + it.what + '"' : '') + '>' + h(it.button) + '</button></li>').join('') + '</ol>';
    html += '<div class="section"><h3>Everything to take away</h3><p class="sub">Files open in a spreadsheet, your email app or your calendar. Nothing is uploaded: each one is made on this page.</p><div class="exports">' +
      exportCard('xlsx', 'Order workbook', 'Every order with live formulas, totals by supplier and the minimum checks', '.xlsx') +
      exportCard('dlAllOrders', 'All orders', 'One row per line, every supplier', 'CSV') +
      exportCard('dlPlan', 'The full working', 'Every product in every shop, with the numbers and reasons', 'CSV') +
      exportCard('dlMoves', 'Moves and van', 'Shop to shop and from the stockroom', 'CSV') +
      exportCard('copyMoves', 'Pick list', 'Text to paste into the team chat', 'Copy') +
      exportCard('dlExpiry', 'Out-of-date watch', 'Stock likely to pass its date', 'CSV') +
      exportCard('ics', 'Order and delivery days', 'All-day events for your calendar', '.ics') +
      exportCard('print', 'Printed orders and checklists', 'One page per supplier', 'Print', 'orders') +
      exportCard('savePlan', 'Plan file', 'Reopen this plan here next time', '.json') +
      '</div><div class="done-note" id="doneNote" ' + (state.lastExport ? '' : 'hidden') + '>' + (state.lastExport ? '<b>' + h(state.lastExport.title) + '</b><span>' + h(state.lastExport.text) + '</span>' : '') + '</div></div>';
    const briefs = M.shopBriefings(r);
    if (briefs.length) {
      html += '<div class="section"><h3>Each shop\'s week</h3><p class="sub">What arrives when, what moves today and what to watch, ready to paste into each shop\'s chat.</p><div class="briefs">' +
        briefs.map((bf, i) => '<div class="panel brief"><div class="brief-head"><b>' + h(bf.shop) + '</b><button type="button" class="btn small" data-act="copyBrief" data-i="' + i + '">Copy</button></div><pre>' + h(bf.text.split('\n').slice(2).join('\n').trim()) + '</pre></div>').join('') + '</div></div>';
    }
    root.innerHTML = html;
  }

  function exportCard(act, title, text, ext, what) {
    return '<button type="button" class="export" data-act="' + act + '"' + (what ? ' data-what="' + what + '"' : '') + '><b>' + h(title) + '</b><span>' + h(text) + '</span><span class="ext">' + h(ext) + '</span></button>';
  }

  function finished(title, text) {
    state.lastExport = { title: title, text: text };
    const n = $('#doneNote');
    if (n) {
      n.innerHTML = '<b>' + h(title) + '</b><span>' + h(text) + '</span>';
      n.hidden = false;
      if (motionOn()) { n.classList.remove('grow'); void n.offsetWidth; n.classList.add('grow'); }
    }
    toast(title);
  }

  // ===================================================================
  // 6. Delivery: check what arrived against the order
  // ===================================================================
  function deliveryState() {
    const r = state.result;
    const g = state.goods;
    let order;
    if (g.orderFile) {
      order = M.orderFromCSV(g.orderFile.text);
      if (order.error) return { error: order.error };
    } else {
      const real = r.orders.filter((x) => x.lines.length && !x.placeholder);
      const o = real.find((x) => x.name === g.supplier) || real[0];
      if (!o) return { empty: true };
      g.supplier = o.name;
      order = M.orderForCheck(r, o);
    }
    let received = {};
    let extras = [];
    let notes = [];
    let noteFile = null;
    if (g.note) {
      noteFile = M.readFile(g.note.name, g.note.text, { kind: 'delivery', yearHint: r.planDate });
      if (!noteFile.error) {
        const m = M.matchDelivery(order, noteFile.records);
        received = m.received;
        extras = m.extras;
        notes = m.notes;
      }
    } else {
      for (const l of order.lines) received[l.key] = { units: l.units, damaged: 0, priceP: null };
    }
    for (const k of Object.keys(g.edits || {})) received[k] = Object.assign({ units: 0, damaged: 0, priceP: null }, received[k] || {}, g.edits[k]);
    return { order: order, noteFile: noteFile, notes: notes, received: received, check: M.checkDelivery(order, received, extras, { currency: cur() }) };
  }

  function deliveryTab() {
    const d = deliveryState();
    if (d.error || d.empty) return { text: 'No order to check', tone: '' };
    if (!state.goods.note && !Object.keys(state.goods.edits).length) return { text: 'Check on arrival', tone: '' };
    return d.check.problems ? { text: plural(d.check.problems, 'thing') + ' to raise', tone: 'rasp' } : { text: 'Arrived as ordered', tone: 'mint' };
  }

  const GOODS_TONE = { ok: 'mint', short: 'rasp', missing: 'rasp', over: 'lilac', dearer: 'lemon', cheaper: 'mint', extra: 'lilac' };
  const GOODS_WORD = { ok: 'As ordered', short: 'Short', missing: 'Not delivered', over: 'Over', dearer: 'Dearer', cheaper: 'Cheaper', extra: 'Not ordered' };

  function renderDelivery() {
    const r = state.result;
    const root = $('#view-delivery');
    const d = deliveryState();
    const g = state.goods;
    const real = r.orders.filter((x) => x.lines.length && !x.placeholder);
    const picker = '<label class="field" style="max-width:340px"><span>Order to check</span><select data-act="goodsOrder">' +
      real.map((o) => '<option' + (!g.orderFile && o.name === g.supplier ? ' selected' : '') + '>' + h(o.name) + '</option>').join('') +
      (g.orderFile ? '<option selected value="__file">' + h(g.orderFile.name) + '</option>' : '') + '</select></label>';
    const tools = '<div class="order-tools">' + picker +
      '<div class="head-actions"><button type="button" class="btn" data-act="pickNote">' + (g.note ? 'Use another delivery note' : 'Load the delivery note') + '</button>' +
      (g.note ? '<button type="button" class="btn quiet" data-act="clearNote">Type the counts instead</button>' : '') +
      '<button type="button" class="btn quiet" data-act="pickOrder">Check an order saved earlier (CSV)</button></div></div>';
    if (d.error || d.empty) {
      root.innerHTML = '<div class="view-head"><div><h2>Delivery</h2><p class="view-lead">' + h(d.error || 'There is no order in this plan to check a delivery against.') + '</p></div></div>' + tools;
      return;
    }
    const c = d.check;
    const lead = !g.note && !Object.keys(g.edits).length
      ? 'When the delivery arrives, load the supplier\'s delivery note or type what came. Every line starts as ordered, so you only change what is different.'
      : M.deliverySummary(c, cur());
    let html = '<div class="view-head"><div><h2>Delivery from ' + h(c.supplier) + '</h2><p class="view-lead">' + (c.delivery != null ? 'Due ' + h(M.longDay(c.delivery)) + '. ' : '') + h(lead) + '</p></div>' +
      '<div><div class="total-big">' + (c.creditP > 0 ? money(c.creditP) : (c.problems ? plural(c.problems, 'issue') : 'All as ordered')) + '</div><div class="muted">' + (c.creditP > 0 ? 'to ask back as a credit' : '&nbsp;') + '</div></div></div>';
    html += tools;
    if (d.noteFile) {
      const f = d.noteFile;
      const why = Array.from(new Set(f.problems.map((p) => p.reason.toLowerCase()))).slice(0, 2).join('; ');
      const meta = f.error ? f.error : M.plural(f.rowsRead, 'row') + ' read from ' + f.name + (f.rowsRead - f.rowsUsed ? ', ' + (f.rowsRead - f.rowsUsed) + ' left out (' + why + ')' : '') + '. ' + f.notes.concat(d.notes).join(' ');
      html += '<div class="warn note"><span class="dot ' + (f.error ? 'tone-rasp' : 'tone-mint') + '"></span><span>' + h(meta) + '</span></div>';
    }
    let rows = '';
    let lastShop = null;
    for (const l of c.lines) {
      const shop = l.shop || 'Stockroom';
      if (shop !== lastShop) { rows += '<tr class="shop-row-head"><td colspan="6">' + h(shop) + '</td></tr>'; lastShop = shop; }
      const tone = GOODS_TONE[l.status] || 'dust';
      const got = d.received[l.key] || {};
      rows += '<tr><td class="prod">' + h(l.name) + '<small>' + h(l.sku) + (l.issues.length ? ' · ' + h(l.issues.join('; ')) : '') + '</small></td>' +
        '<td class="r">' + M.fmtUnits(l.ordered) + '</td>' +
        '<td><label class="visually-hidden" for="rcv-' + h(l.key) + '">Received of ' + h(l.name) + '</label><input class="qty-in" type="number" min="0" step="1" id="rcv-' + h(l.key) + '" data-act="goodsField" data-field="units" data-key="' + h(l.key) + '" value="' + M.fmtUnits(l.delivered) + '"></td>' +
        '<td class="hide-phone"><label class="visually-hidden" for="dmg-' + h(l.key) + '">Damaged or out of date</label><input class="qty-in" type="number" min="0" step="1" id="dmg-' + h(l.key) + '" data-act="goodsField" data-field="damaged" data-key="' + h(l.key) + '" value="' + M.fmtUnits(l.damaged) + '"></td>' +
        '<td class="hide-phone"><label class="visually-hidden" for="prc-' + h(l.key) + '">Price charged a unit</label><input class="qty-in price-in" type="text" inputmode="decimal" id="prc-' + h(l.key) + '" data-act="goodsField" data-field="priceP" data-key="' + h(l.key) + '" value="' + (got.priceP != null ? M.plainMoney(Math.round(got.priceP)) : '') + '" placeholder="' + (l.costP != null ? M.plainMoney(l.costP) : '') + '"></td>' +
        '<td><span class="pill tone-' + tone + '">' + h(GOODS_WORD[l.status] || l.status) + '</span></td></tr>';
    }
    for (const x of c.extras) {
      rows += '<tr><td class="prod">' + h(x.name) + '<small>' + h((x.shop ? x.shop + ' · ' : '') + x.issues.join('; ')) + '</small></td><td class="r">0</td><td>' + M.fmtUnits(x.delivered) + (x.inCases ? (x.delivered === 1 ? ' case' : ' cases') : '') + '</td><td class="hide-phone"></td><td class="hide-phone"></td><td><span class="pill tone-lilac">Not ordered</span></td></tr>';
    }
    html += '<div class="panel" style="padding:6px 18px 14px"><div class="table-scroll"><table class="lines goods"><thead><tr><th>Product</th><th class="r">Ordered</th><th>Received</th><th class="hide-phone">Damaged or out of date</th><th class="hide-phone">Price a unit</th><th>Result</th></tr></thead><tbody>' + rows + '</tbody></table></div></div>';
    html += '<div class="docket-actions"><button type="button" class="btn primary" data-act="creditEml"' + (c.problems ? '' : ' disabled') + '>Email the supplier</button><button type="button" class="btn" data-act="copyCredit"' + (c.problems ? '' : ' disabled') + '>Copy the message</button>' +
      '<button type="button" class="btn" data-act="goodsCsv">Goods-in record (CSV)</button>' + (Object.keys(g.edits).length ? '<button type="button" class="btn quiet" data-act="clearEdits">Undo what I typed</button>' : '') + '</div>';
    root.innerHTML = html;
  }

  function readDeliveryFile(file) {
    readAny(file).then((res) => {
      const list = [].concat(res);
      const got = list.find((x) => x.text.charCodeAt(0) !== 0);
      if (!got) { toast('Could not read ' + file.name + '.'); return; }
      state.goods.note = { name: got.name, text: got.text };
      state.goods.edits = {};
      renderDelivery();
      renderTabs();
      showView('delivery', { animate: false });
    });
  }

  // ===================================================================
  // actions
  // ===================================================================
  function orderBySup(si) { return state.result.orders.find((o) => o.supplier === +si); }

  function act(name, btn) {
    const r = state.result;
    const P = r.planDate;
    const stamp = M.isoDay(P);
    switch (name) {
      case 'pick': $('#filePicker').click(); break;
      case 'paste': { const b = $('#pasteBox'); b.hidden = !b.hidden; if (!b.hidden) $('#pasteText').focus(); break; }
      case 'pasteAdd': {
        const text = $('#pasteText').value;
        if (!text.trim()) { toast('Paste something first.'); return; }
        const kind = $('#pasteKind').value;
        addFiles([{ name: uniqueName($('#pasteName').value.trim() || 'pasted-list.txt'), text: text, kind: kind || null }]);
        break;
      }
      case 'template': {
        const k = btn.getAttribute('data-kind');
        download('template-' + (k === 'stock' ? 'stock-count' : k) + '.csv', M.TEMPLATES[k], 'text/csv;charset=utf-8');
        toast('Template saved. Fill it in, save it as CSV and drop it here.');
        break;
      }
      case 'clear':
        state.files = []; state.isSample = false; resetChoices(); recompute(); toast('Started again with no files.'); break;
      case 'sample': loadSample(true); break;
      case 'unjoin': {
        state.choices.shopAliases = Object.assign({}, state.choices.shopAliases);
        const nm = btn.getAttribute('data-name');
        delete state.choices.shopAliases[nm];
        recompute();
        focusAfter('[data-act="joinShop"][data-shop="' + cssEsc(nm) + '"]');
        break;
      }
      case 'unmatch': {
        state.choices.productMatches = Object.assign({}, state.choices.productMatches);
        const key = btn.getAttribute('data-key');
        delete state.choices.productMatches[key];
        recompute();
        focusAfter('[data-act="match"][data-key="' + cssEsc(key) + '"]');
        break;
      }
      case 'acceptClosest': {
        state.choices.productMatches = Object.assign({}, state.choices.productMatches);
        let n = 0;
        for (const u of r.data.unmatched) if (u.suggestion) { state.choices.productMatches[u.key] = u.suggestion; n++; }
        recompute();
        toast(plural(n, 'name') + ' matched to the closest product. Change any that are wrong under Your choices.');
        break;
      }
      case 'fileToggle': {
        const i = +btn.closest('.file').getAttribute('data-file');
        const f = state.result.files[i];
        state.openFiles[f.name] = !state.openFiles[f.name];
        renderFiles();
        const again = $('#fileList .file[data-file="' + i + '"] [data-act="fileToggle"]');
        if (again) again.focus();
        break;
      }
      case 'fileRemove': {
        const i = +btn.closest('.file').getAttribute('data-file');
        const name = state.files[i].name;
        state.files.splice(i, 1);
        if (state.isSample) state.isSample = false;
        recompute();
        toast(name + ' removed.');
        break;
      }
      case 'filter': state.filter = btn.getAttribute('data-f'); renderShelves(); drawChart(); break;
      case 'cell': {
        state.selected = btn.getAttribute('data-key');
        $$('#view-shelves .cell[aria-pressed="true"]').forEach((c) => c.setAttribute('aria-pressed', 'false'));
        btn.setAttribute('aria-pressed', 'true');
        $('#detail').innerHTML = detailHtml();
        const panel = $('#detailPanel');
        if (panel && window.innerWidth <= 1040) panel.scrollIntoView({ behavior: motionOn() ? 'smooth' : 'auto', block: 'start' });
        drawChart();
        break;
      }
      case 'showLine': {
        state.selected = btn.getAttribute('data-key');
        state.filter = 'all';
        renderShelves();
        showView('shelves', { animate: true, scroll: true });
        break;
      }
      case 'goChecks': {
        showView('orders', { animate: true, scroll: true });
        const c = $('#checks');
        if (c) { c.open = true; setTimeout(() => c.scrollIntoView({ behavior: motionOn() ? 'smooth' : 'auto', block: 'start' }), 60); }
        markDone(btn, 'checks');
        break;
      }
      case 'seeChecks': {
        showView('orders', { animate: true, scroll: true });
        const c = $('#checks');
        if (c) { c.open = true; setTimeout(() => c.scrollIntoView({ behavior: motionOn() ? 'smooth' : 'auto', block: 'start' }), 60); }
        break;
      }
      case 'goOrder': {
        showView('orders', { animate: true, scroll: true });
        const d = $('#docket-' + btn.getAttribute('data-sup'));
        if (d) setTimeout(() => d.scrollIntoView({ behavior: motionOn() ? 'smooth' : 'auto', block: 'start' }), 60);
        break;
      }
      case 'copyMoves': copyText(M.movesText(r), 'The pick list'); markDone(btn, 'moves'); break;
      case 'dlMoves': download('moves-' + stamp + '.csv', M.movesCSV(r), 'text/csv;charset=utf-8'); finished('Saved moves-' + stamp + '.csv', 'Open it in a spreadsheet, or print it for whoever drives the van.'); break;
      case 'dlExpiry': download('out-of-date-watch-' + stamp + '.csv', M.expiryCSV(r), 'text/csv;charset=utf-8'); markDone(btn, 'expiry'); finished('Saved out-of-date-watch-' + stamp + '.csv', 'Each line says which shop, how many and the best-before date.'); break;
      case 'dlPlan': download('order-day-working-' + stamp + '.csv', M.planCSV(r), 'text/csv;charset=utf-8'); finished('Saved order-day-working-' + stamp + '.csv', 'Every product in every shop with the rate, the stock, the dates and the reasons, ready to check in a spreadsheet.'); break;
      case 'xlsx': {
        const name = M.workbookFileName(r);
        try {
          const bytes = zipStore(M.workbookParts(r));
          download(name, bytes, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
          finished('Saved ' + name, 'Open it in Excel, Numbers or Google Sheets. Change a number of cases and the units, costs and supplier totals follow.');
        } catch (e) { toast('Could not make the workbook here. Use the CSV instead.'); }
        break;
      }
      case 'copyBrief': {
        const bf = M.shopBriefings(r)[+btn.getAttribute('data-i')];
        if (bf) copyText(bf.text, bf.shop + '\'s week');
        break;
      }
      case 'dlAllOrders': download('orders-' + stamp + '.csv', M.allOrdersCSV(r), 'text/csv;charset=utf-8'); finished('Saved orders-' + stamp + '.csv', 'One row per line for every supplier. Many suppliers\' portals take a CSV upload like this.'); break;
      case 'ics': download('order-days-' + stamp + '.ics', M.calendarICS(r), 'text/calendar;charset=utf-8'); markDone(btn, 'later'); finished('Saved order-days-' + stamp + '.ics', 'Open it to add the order days and deliveries to your calendar.'); break;
      case 'eml': {
        const o = orderBySup(btn.getAttribute('data-sup'));
        download(M.orderFileName(r, o, 'eml'), M.orderEml(r, o), 'message/rfc822');
        state.drafted[o.name] = true;
        showStamp(o.supplier);
        finished('Saved ' + M.orderFileName(r, o, 'eml'), 'Open it in your email app: it opens as a draft' + (o.email ? ' to ' + o.email : '') + ', ready to check and send.');
        break;
      }
      case 'copyOrder': {
        const o = orderBySup(btn.getAttribute('data-sup'));
        copyText(M.orderText(r, o), 'The ' + o.name + ' order');
        state.drafted[o.name] = true;
        showStamp(o.supplier);
        break;
      }
      case 'csvOrder': {
        const o = orderBySup(btn.getAttribute('data-sup'));
        download(M.orderFileName(r, o, 'csv'), M.orderCSV(r, o), 'text/csv;charset=utf-8');
        finished('Saved ' + M.orderFileName(r, o, 'csv'), 'Upload it to the supplier\'s portal or attach it to your email.');
        break;
      }
      case 'receiving': {
        const o = orderBySup(btn.getAttribute('data-sup'));
        download('delivery-checklist-' + M.slug(o.name) + '-' + M.isoDay(o.sched.delivery) + '.txt', M.receivingText(r, o));
        finished('Saved the delivery checklist', 'Print it for whoever takes the delivery on ' + M.shortDay(o.sched.delivery) + '.');
        break;
      }
      case 'printOrder': printOnly('orders', '#docket-' + btn.getAttribute('data-sup')); break;
      case 'print': printOnly(btn.getAttribute('data-what') || state.view); markDone(btn, btn.getAttribute('data-done')); break;
      case 'why': { const k = btn.getAttribute('data-key'); state.openWhy[k] = !state.openWhy[k]; rerenderKeepingFocus(renderOrders, '[data-act="why"][data-key="' + cssEsc(k) + '"]'); break; }
      case 'step': {
        const k = btn.getAttribute('data-key');
        const d = +btn.getAttribute('data-d');
        const line = findOrderLine(k);
        const now = line ? line.cases : 0;
        state.settings.overrides = Object.assign({}, state.settings.overrides);
        state.settings.overrides[k] = Math.max(0, now + d);
        recompute();
        focusAfter('[data-act="step"][data-key="' + cssEsc(k) + '"][data-d="' + d + '"]');
        break;
      }
      case 'reset': {
        const k = btn.getAttribute('data-key');
        state.settings.overrides = Object.assign({}, state.settings.overrides);
        delete state.settings.overrides[k];
        recompute();
        break;
      }
      case 'tick': { const id = btn.getAttribute('data-id'); state.done[id] = !state.done[id]; renderSend(); renderTabs(); celebrateIfDone(); focusAfter('[data-act="tick"][data-id="' + cssEsc(id) + '"]'); break; }
      case 'savePlan': savePlan(); markDone(btn, 'save'); break;
      case 'pickNote': $('#notePicker').click(); break;
      case 'pickOrder': $('#orderPicker').click(); break;
      case 'clearNote': state.goods.note = null; state.goods.edits = {}; renderDelivery(); renderTabs(); break;
      case 'clearEdits': state.goods.edits = {}; renderDelivery(); renderTabs(); break;
      case 'creditEml': case 'copyCredit': case 'goodsCsv': {
        const d = deliveryState();
        if (!d.check) return;
        const nm = M.slug(d.check.supplier) + (d.check.delivery != null ? '-' + M.isoDay(d.check.delivery) : '');
        if (name === 'creditEml') {
          download('delivery-' + nm + '.eml', M.creditEml(d.check, cur(), r.settings.signature), 'message/rfc822');
          finished('Saved delivery-' + nm + '.eml', 'Open it in your email app: it opens as a draft' + (d.check.email ? ' to ' + d.check.email : '') + ' listing what was short or different.');
        } else if (name === 'copyCredit') copyText(M.creditText(d.check, cur(), r.settings.signature), 'The message to ' + d.check.supplier);
        else { download('goods-in-' + nm + '.csv', M.goodsInCSV(d.check), 'text/csv;charset=utf-8'); finished('Saved goods-in-' + nm + '.csv', 'A record of what arrived, line by line, for your books.'); }
        break;
      }
      case 'adjAdd': {
        const a = { from: $('#adjFrom').value, to: $('#adjTo').value, shop: $('#adjShop').value, target: $('#adjTarget').value, change: $('#adjChange').value.trim(), label: $('#adjLabel').value.trim() };
        if (!M.adjustmentFromForm(a)) { toast('Check the dates and write the change like +30%, -20% or closed.'); return; }
        state.settings.extraAdjustments = (state.settings.extraAdjustments || []).concat([a]);
        state.adjOpen = true;
        recompute();
        toast('Calendar change added: the forecast now allows for it.');
        break;
      }
      case 'adjRemove': {
        const i = +btn.getAttribute('data-i');
        state.settings.extraAdjustments = state.settings.extraAdjustments.filter((x, k) => k !== i);
        state.adjOpen = true;
        recompute();
        break;
      }
      default: break;
    }
  }

  function cssEsc(s) { return String(s).replace(/["\\]/g, '\\$&'); }
  function focusAfter(sel) { const b = $(sel); if (b) b.focus(); }
  function rerenderKeepingFocus(fn, sel) { fn(); focusAfter(sel); }
  function findOrderLine(key) {
    for (const o of state.result.orders) for (const l of o.lines) if (l.key === key) return l;
    return null;
  }
  function markDone(btn, id) {
    const d = btn && btn.getAttribute('data-done');
    const key = d || id;
    if (!key) return;
    if (todayItems().some((it) => it.id === key)) { state.done[key] = true; renderSend(); renderTabs(); celebrateIfDone(); }
  }
  function celebrateIfDone() {
    const items = todayItems();
    if (items.length && doneCount() === items.length && !state.celebrated) {
      state.celebrated = true;
      toast('Everything for today is done. The plan file brings it all back next time.');
    }
  }
  function showStamp(si) {
    const s = $('#docket-' + si + ' .stamp');
    if (s) { s.hidden = false; }
  }

  function printOnly(view, focusSel) {
    const prev = state.view;
    showView(view, { animate: false });
    document.body.classList.add('printing');
    $$('.print-me').forEach((x) => x.classList.remove('print-me'));
    if (focusSel) { const f = $(focusSel); if (f) { f.classList.add('print-me'); document.body.classList.add('print-one'); } }
    const done = () => { document.body.classList.remove('printing', 'print-one'); $$('.print-me').forEach((x) => x.classList.remove('print-me')); showView(prev, { animate: false }); };
    try { window.print(); } catch (e) { toast('Printing is blocked here. Open the app in its own tab to print.'); }
    setTimeout(done, 400);
  }

  function savePlan() {
    const r = state.result;
    const json = M.projectJSON({ files: state.files, choices: state.choices, settings: settingsToSave(), savedAt: new Date().toISOString() });
    const name = 'order-day-plan-' + M.isoDay(r.planDate) + '.json';
    download(name, json, 'application/json');
    finished('Saved ' + name, 'Next time, open it with "Open a plan" at the top of the page, then drop in the new week\'s sales and count.');
  }

  // the delivery check travels in the plan file alongside the settings
  function settingsToSave() {
    return Object.assign({}, state.settings, { delivery: state.goods, done: state.done });
  }

  function openPlanText(text, name) {
    const p = M.readProject(text);
    if (p.error) { toast(p.error); return false; }
    state.files = p.files.map((f) => ({ name: f.name, text: f.text, kind: f.kind || null, mapping: f.mapping || null }));
    state.choices = Object.assign({ shopFor: {}, shopAliases: {}, productMatches: {}, stockrooms: {} }, p.choices);
    state.settings = Object.assign({ planDate: '', overrides: {}, extraAdjustments: [] }, p.settings);
    const gd = state.settings.delivery;
    const done = state.settings.done;
    delete state.settings.delivery;
    delete state.settings.done;
    state.goods = Object.assign({ supplier: '', note: null, orderFile: null, edits: {} }, gd && typeof gd === 'object' ? gd : {});
    state.isSample = false;
    state.done = done && typeof done === 'object' ? done : {};
    state.drafted = {};
    recompute();
    toast('Opened ' + (name || 'your plan') + ': ' + plural(state.files.length, 'file') + '.');
    return true;
  }

  function resetChoices() {
    state.choices = { shopFor: {}, shopAliases: {}, productMatches: {}, stockrooms: {} };
    state.settings = { planDate: '', overrides: {}, extraAdjustments: [] };
    state.done = {};
    state.drafted = {};
    state.openFiles = {};
    state.lastExport = null;
    state.celebrated = false;
    state.goods = { supplier: '', note: null, orderFile: null, edits: {} };
  }

  function uniqueName(name) {
    let n = name;
    let k = 2;
    while (state.files.some((f) => f.name === n)) { n = name.replace(/(\.[a-z0-9]+)?$/i, ' (' + k + ')$1'); k++; }
    return n;
  }

  function addFiles(list) {
    if (state.isSample) { state.files = []; state.isSample = false; resetChoices(); toast('The sample is put away: now working on your own files.'); }
    const before = state.files.length;
    for (const f of list) state.files.push({ name: uniqueName(f.name), text: f.text, kind: f.kind || null, mapping: null });
    state.view = 'files';
    const big = list.reduce((a, f) => a + f.text.length, 0) > 400000;
    if (big) { toast('Reading ' + plural(list.length, 'file') + ' and working out the plan...'); setTimeout(() => finishAdding(before), 40); } else finishAdding(before);
  }

  function finishAdding(before) {
    recompute();
    // new rows come out of the drop zone
    if (motionOn()) {
      $$('#fileList .file').forEach((row, i) => {
        if (i < before) return;
        row.style.setProperty('--from-y', '-14px');
        row.style.setProperty('--delay', ((i - before) * 50) + 'ms');
        row.classList.add('enter');
      });
    }
    const pb = $('#pasteBox');
    if (pb) pb.hidden = true;
  }

  function readAny(f) {
    return new Promise((resolve) => {
      if (/\.(xlsx|xlsm)$/i.test(f.name)) {
        const rd = new FileReader();
        rd.onload = () => unzipParts(rd.result).then((parts) => {
          const book = M.xlsxSheets(parts);
          if (book.error) { resolve({ name: f.name, text: '\u0000' + book.error }); return; }
          const names = M.sheetFileNames(f.name, book.sheets);
          resolve(book.sheets.map((s, i) => ({ name: names[i], text: s.text })));
        }, () => resolve({ name: f.name, text: '\u0000This .xlsx file could not be opened. Save it again from your spreadsheet, or save it as CSV.' }));
        rd.onerror = () => resolve({ name: f.name, text: '\u0000unreadable' });
        rd.readAsArrayBuffer(f);
        return;
      }
      if (/\.(xls|numbers|ods)$/i.test(f.name)) {
        resolve({ name: f.name, text: '\u0000spreadsheet' });
        return;
      }
      if (f.size > 25 * 1024 * 1024) { resolve({ name: f.name, text: '\u0000toolarge' }); return; }
      const rd = new FileReader();
      rd.onload = () => resolve({ name: f.name, text: String(rd.result || '') });
      rd.onerror = () => resolve({ name: f.name, text: '\u0000unreadable' });
      rd.readAsText(f);
    });
  }

  function readFiles(fileList) {
    const files = Array.prototype.slice.call(fileList || []);
    if (!files.length) return;
    const plans = files.filter((f) => /\.json$/i.test(f.name));
    const others = files.filter((f) => !/\.json$/i.test(f.name));
    const readOne = (f) => readAny(f).then((x) => x);
    if (plans.length) {
      readOne(plans[0]).then((p) => openPlanText(p.text, p.name));
      if (!others.length) return;
    }
    Promise.all(others.map(readOne)).then((got) => {
      const read = [].concat.apply([], got);
      const bad = read.filter((x) => x.text.charCodeAt(0) === 0);
      for (const b of bad) {
        if (b.text === '\u0000spreadsheet') toast(b.name + ' is an older spreadsheet format. Save it as .xlsx or CSV and drop that here.');
        else if (b.text.length > 20) toast(b.name + ': ' + b.text.slice(1));
        else if (b.text === '\u0000toolarge') toast(b.name + ' is over 25 MB. Export a shorter date range, such as the last 12 weeks.');
        else toast('Could not read ' + b.name + '.');
      }
      const good = read.filter((x) => x.text.charCodeAt(0) !== 0);
      if (good.length) addFiles(good);
    });
  }

  // ----- Excel files: unzip the parts the model needs, on this page -----
  function unzipParts(buffer) {
    const bytes = new Uint8Array(buffer);
    const view = new DataView(buffer);
    let eocd = -1;
    for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 66000); i--) {
      if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) return Promise.reject(new Error('not a zip'));
    const count = view.getUint16(eocd + 10, true);
    let p = view.getUint32(eocd + 16, true);
    const jobs = [];
    const dec = new TextDecoder('utf-8');
    for (let n = 0; n < count; n++) {
      if (view.getUint32(p, true) !== 0x02014b50) break;
      const method = view.getUint16(p + 10, true);
      const size = view.getUint32(p + 20, true);
      const nameLen = view.getUint16(p + 28, true);
      const extraLen = view.getUint16(p + 30, true);
      const commentLen = view.getUint16(p + 32, true);
      const local = view.getUint32(p + 42, true);
      const name = dec.decode(bytes.subarray(p + 46, p + 46 + nameLen));
      p += 46 + nameLen + extraLen + commentLen;
      if (!/^(xl\/(workbook\.xml|_rels\/workbook\.xml\.rels|sharedStrings\.xml|styles\.xml|worksheets\/[^/]+\.xml))$/.test(name)) continue;
      const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
      const data = bytes.subarray(start, start + size);
      if (method === 0) jobs.push(Promise.resolve([name, dec.decode(data)]));
      else if (method === 8 && typeof DecompressionStream !== 'undefined') {
        const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
        jobs.push(new Response(stream).text().then((t) => [name, t]));
      } else return Promise.reject(new Error('unsupported'));
    }
    return Promise.all(jobs).then((pairs) => { const o = {}; for (const [k, v] of pairs) o[k] = v; return o; });
  }

  // ----- writing an .xlsx: the model gives the XML parts, this stores them in a zip -----
  const CRC_TABLE = (() => {
    const t = new Uint32Array(256);
    for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
    return t;
  })();
  function crc32(bytes) {
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  }
  function zipStore(parts) {
    const enc = new TextEncoder();
    const files = Object.keys(parts).map((name) => ({ name: enc.encode(name), data: enc.encode(parts[name]) }));
    let size = 22;
    for (const f of files) size += 30 + f.name.length + f.data.length + 46 + f.name.length;
    const out = new Uint8Array(size);
    const dv = new DataView(out.buffer);
    let p = 0;
    const central = [];
    for (const f of files) {
      const crc = crc32(f.data);
      central.push({ f: f, crc: crc, offset: p });
      dv.setUint32(p, 0x04034b50, true); dv.setUint16(p + 4, 20, true); dv.setUint16(p + 6, 0x0800, true); dv.setUint16(p + 8, 0, true);
      dv.setUint16(p + 10, 0, true); dv.setUint16(p + 12, 0x21, true); dv.setUint32(p + 14, crc, true);
      dv.setUint32(p + 18, f.data.length, true); dv.setUint32(p + 22, f.data.length, true); dv.setUint16(p + 26, f.name.length, true); dv.setUint16(p + 28, 0, true);
      out.set(f.name, p + 30); out.set(f.data, p + 30 + f.name.length);
      p += 30 + f.name.length + f.data.length;
    }
    const cdStart = p;
    for (const c of central) {
      const f = c.f;
      dv.setUint32(p, 0x02014b50, true); dv.setUint16(p + 4, 20, true); dv.setUint16(p + 6, 20, true); dv.setUint16(p + 8, 0x0800, true); dv.setUint16(p + 10, 0, true);
      dv.setUint16(p + 12, 0, true); dv.setUint16(p + 14, 0x21, true); dv.setUint32(p + 16, c.crc, true); dv.setUint32(p + 20, f.data.length, true); dv.setUint32(p + 24, f.data.length, true);
      dv.setUint16(p + 28, f.name.length, true); dv.setUint16(p + 30, 0, true); dv.setUint16(p + 32, 0, true); dv.setUint16(p + 34, 0, true); dv.setUint16(p + 36, 0, true);
      dv.setUint32(p + 38, 0, true); dv.setUint32(p + 42, c.offset, true);
      out.set(f.name, p + 46);
      p += 46 + f.name.length;
    }
    dv.setUint32(p, 0x06054b50, true); dv.setUint16(p + 4, 0, true); dv.setUint16(p + 6, 0, true); dv.setUint16(p + 8, files.length, true); dv.setUint16(p + 10, files.length, true);
    dv.setUint32(p + 12, p - cdStart, true); dv.setUint32(p + 16, cdStart, true); dv.setUint16(p + 20, 0, true);
    return out;
  }

  // ----- the sample -----
  function gunzipBase64(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const ds = new DecompressionStream('gzip');
    const stream = new Blob([bytes]).stream().pipeThrough(ds);
    return new Response(stream).text();
  }

  function loadSample(announce) {
    let sample;
    try { sample = JSON.parse($('#sample').textContent); } catch (e) { sample = null; }
    if (!sample || typeof DecompressionStream === 'undefined') {
      state.files = [];
      state.isSample = false;
      resetChoices();
      recompute();
      if (announce !== false) toast('This browser cannot open the built-in sample. Drop your own files to start.');
      return Promise.resolve();
    }
    const noteJob = sample.delivery ? gunzipBase64(sample.delivery.gz) : Promise.resolve(null);
    return Promise.all(sample.files.map((f) => gunzipBase64(f.gz).then((text) => ({ name: f.name, text: text }))).concat([noteJob])).then((all) => {
      const noteText = all.pop();
      const files = all;
      state.files = files.map((f) => ({ name: f.name, text: f.text, kind: null, mapping: null }));
      resetChoices();
      state.settings.planDate = sample.planDate;
      state.goods = { supplier: sample.delivery ? sample.delivery.supplier : '', note: noteText ? { name: sample.delivery.name, text: noteText } : null, orderFile: null, edits: {} };
      state.isSample = true;
      recompute();
      if (announce) toast('The sample is back.');
    });
  }

  // ----- events -----
  function onClick(e) {
    const btn = e.target.closest('[data-act]');
    if (!btn || btn.tagName === 'SELECT' || (btn.tagName === 'INPUT' && btn.type !== 'checkbox')) return;
    if (btn.tagName === 'INPUT' && btn.type === 'checkbox') return;
    act(btn.getAttribute('data-act'), btn);
  }

  function onChange(e) {
    const t = e.target;
    const a = t.getAttribute('data-act');
    if (!a) return;
    if (a === 'fileKind') {
      const i = +t.closest('.file').getAttribute('data-file');
      state.files[i].kind = t.value || null;
      state.files[i].mapping = null;
      state.openFiles[state.files[i].name] = true;
      recompute();
    } else if (a === 'fileShop') {
      const i = +t.closest('.file').getAttribute('data-file');
      if (t.value) state.choices.shopFor[state.files[i].name] = t.value; else delete state.choices.shopFor[state.files[i].name];
      recompute();
    } else if (a === 'mapCol') {
      const i = +t.closest('.file').getAttribute('data-file');
      const f = state.result.files[i];
      const m = Object.assign({}, f.mapping, { __layout: f.layout });
      const role = t.getAttribute('data-role');
      if (t.value === '') delete m[role]; else m[role] = +t.value;
      state.files[i].mapping = m;
      state.files[i].kind = state.files[i].kind || f.kind;
      recompute();
    } else if (a === 'match') {
      const key = t.getAttribute('data-key');
      state.choices.productMatches = Object.assign({}, state.choices.productMatches);
      if (t.value) state.choices.productMatches[key] = t.value; else delete state.choices.productMatches[key];
      recompute();
    } else if (a === 'joinShop') {
      const name = t.getAttribute('data-shop');
      const shop = state.result.shops.find((s) => s.name === name);
      state.choices.shopAliases = Object.assign({}, state.choices.shopAliases);
      for (const sp of (shop ? shop.spellings : [name]).concat([name])) {
        if (t.value && sp !== t.value) state.choices.shopAliases[sp] = t.value; else delete state.choices.shopAliases[sp];
      }
      recompute();
      toast(t.value ? name + ' is now counted as part of ' + t.value + '.' : name + ' is its own place again.');
    } else if (a === 'room') {
      state.choices.stockrooms = Object.assign({}, state.choices.stockrooms);
      state.choices.stockrooms[t.getAttribute('data-shop')] = t.checked;
      recompute();
    } else if (a === 'setting') {
      const k = t.getAttribute('data-key');
      state.setOpen = true;
      if (t.type === 'checkbox') state.settings[k] = t.checked;
      else if (k === 'budget') state.settings.budgetP = parseBudget(t.value);
      else if (['serviceLevel', 'roundUpShare'].indexOf(k) >= 0) state.settings[k] = parseFloat(t.value);
      else if (['historyWeeks', 'sellByMargin', 'minMove'].indexOf(k) >= 0) state.settings[k] = parseInt(t.value, 10) || undefined;
      else state.settings[k] = t.value;
      recompute();
    } else if (a === 'catLevel') {
      state.settings.categoryService = Object.assign({}, state.settings.categoryService);
      if (t.value) state.settings.categoryService[t.getAttribute('data-cat')] = parseFloat(t.value);
      else delete state.settings.categoryService[t.getAttribute('data-cat')];
      state.setOpen = true;
      recompute();
    } else if (a === 'supFilter') {
      state.supplierFilter = t.value;
      renderShelves();
      drawChart();
    } else if (a === 'goodsOrder') {
      if (t.value === '__file') return;
      state.goods.supplier = t.value;
      state.goods.orderFile = null;
      state.goods.edits = {};
      if (state.goods.note && state.isSample && t.value !== 'Tollgate Fudge Kitchen') state.goods.note = null;
      renderDelivery();
      renderTabs();
    } else if (a === 'goodsField') {
      const k = t.getAttribute('data-key');
      const field = t.getAttribute('data-field');
      const e = Object.assign({}, state.goods.edits[k] || {});
      if (field === 'priceP') { const n = M.parseNumber(t.value); e.priceP = n != null && n >= 0 ? n * 100 : null; } else { const n = M.parseNumber(t.value); e[field] = n != null && n >= 0 ? n : 0; }
      state.goods.edits[k] = e;
      renderDelivery();
      renderTabs();
      focusAfter('[data-act="goodsField"][data-key="' + cssEsc(k) + '"][data-field="' + field + '"]');
    } else if (a === 'setCases') {
      const k = t.getAttribute('data-key');
      const n = M.parseNumber(t.value);
      if (n == null || n < 0) { toast('Type a number of cases, such as 3.'); renderOrders(); focusAfter('[data-act="setCases"][data-key="' + cssEsc(k) + '"]'); return; }
      state.settings.overrides = Object.assign({}, state.settings.overrides);
      state.settings.overrides[k] = Math.round(n);
      recompute();
      focusAfter('[data-act="setCases"][data-key="' + cssEsc(k) + '"]');
    } else if (a === 'addLine') {
      if (!t.value) return;
      const k = t.value;
      state.settings.overrides = Object.assign({}, state.settings.overrides);
      state.settings.overrides[k] = 1;
      recompute();
      toast('Added one case. Change the number in the order if you need more.');
      focusAfter('[data-act="setCases"][data-key="' + cssEsc(k) + '"]');
    } else if (a === 'budget') {
      state.settings.budgetP = parseBudget(t.value);
      recompute();
    }
  }

  function parseBudget(v) {
    const n = M.parseNumber(v);
    return n != null && n > 0 ? M.toPence(n) : null;
  }

  let searchTimer = null;
  function onInput(e) {
    const t = e.target;
    if (t.getAttribute('data-act') === 'search') {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.search = t.value;
        const wrap = $('#view-shelves .shelf-wrap');
        if (wrap) wrap.innerHTML = shelfTable(state.result);
      }, 120);
    }
  }

  function bind() {
    document.addEventListener('click', onClick);
    document.addEventListener('change', onChange);
    document.addEventListener('input', onInput);
    $('#filePicker').addEventListener('change', (e) => { readFiles(e.target.files); e.target.value = ''; });
    $('#planPicker').addEventListener('change', (e) => {
      const f = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => openPlanText(String(rd.result || ''), f.name);
      rd.readAsText(f);
    });
    $('#notePicker').addEventListener('change', (e) => { const f = e.target.files && e.target.files[0]; e.target.value = ''; if (f) readDeliveryFile(f); });
    $('#orderPicker').addEventListener('change', (e) => {
      const f = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => {
        const text = String(rd.result || '');
        const o = M.orderFromCSV(text);
        if (o.error) { toast(o.error); return; }
        state.goods.orderFile = { name: f.name, text: text };
        state.goods.edits = {};
        renderDelivery();
        renderTabs();
      };
      rd.readAsText(f);
    });
    $('#openPlanBtn').addEventListener('click', () => $('#planPicker').click());
    $('#openSavedBtn').addEventListener('click', () => $('#planPicker').click());
    $('#savePlanBtn').addEventListener('click', savePlan);
    $('#useOwnBtn').addEventListener('click', () => {
      showView('files', { animate: true, scroll: true });
      setTimeout(() => { const b = $('#drop [data-act="pick"]'); if (b) b.focus({ preventScroll: true }); }, 50);
    });
    for (const v of VIEWS) $('#tab-' + v).addEventListener('click', () => showView(v, { animate: true, scroll: 'ifNeeded' }));
    $('#rail').addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return;
      const i = VIEWS.indexOf(state.view);
      let n = i;
      if (e.key === 'ArrowRight') n = (i + 1) % VIEWS.length;
      if (e.key === 'ArrowLeft') n = (i - 1 + VIEWS.length) % VIEWS.length;
      if (e.key === 'Home') n = 0;
      if (e.key === 'End') n = VIEWS.length - 1;
      e.preventDefault();
      showView(VIEWS[n], { animate: true });
      $('#tab-' + VIEWS[n]).focus();
    });
    // dropping files anywhere on the page
    let depth = 0;
    window.addEventListener('dragenter', (e) => { if (hasFiles(e)) { depth++; const d = $('#drop'); if (d) d.classList.add('over'); } });
    window.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) { const d = $('#drop'); if (d) d.classList.remove('over'); } });
    window.addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
    window.addEventListener('drop', (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      const d = $('#drop');
      if (d) d.classList.remove('over');
      readFiles(e.dataTransfer.files);
    });
    let resizeTimer = null;
    window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(drawChart, 150); });
  }

  function hasFiles(e) {
    const dt = e.dataTransfer;
    if (!dt || !dt.types) return false;
    return Array.prototype.indexOf.call(dt.types, 'Files') >= 0;
  }

  function offerLastPlan() {
    const saved = load('order-day:last-plan');
    if (!saved) return;
    const p = M.readProject(saved);
    if (p.error || !p.files.length) return;
    const note = $('#heroNote');
    const when = p.savedAt ? new Date(p.savedAt) : null;
    const label = when && !isNaN(when) ? ' from ' + when.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : '';
    note.innerHTML = h(note.textContent) + ' <button type="button" class="link" id="resumeBtn">Carry on with your last plan' + h(label) + '</button>';
    $('#resumeBtn').addEventListener('click', () => openPlanText(saved, 'your last plan'));
  }

  bind();
  loadSample(false).then(() => { offerLastPlan(); });
})();
