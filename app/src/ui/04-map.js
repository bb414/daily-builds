/* Sheet 4: the page map. Words where the bank printed them, the columns they
   were sorted into, and dividers you can drag to read a page differently. */

const ROLE_NAMES = { date: 'Date', date2: 'Posted date', type: 'Type', desc: 'Details', out: 'Paid out', in: 'Paid in', amount: 'Amount', balance: 'Balance', ignore: 'Leave out' };
const ROLE_FILL = { date: '#e3ebf6', date2: '#edf0f3', type: '#f1e9dc', desc: '#ffffff', out: '#f9e1dd', in: '#dfeedb', amount: '#ece2f3', balance: '#fff1b8', ignore: '#eeeeee' };
const SVGNS = 'http://www.w3.org/2000/svg';

function s(tag, attrs) {
  const n = document.createElementNS(SVGNS, tag);
  for (const k in attrs || {}) if (attrs[k] !== null && attrs[k] !== undefined) n.setAttribute(k, attrs[k]);
  for (let i = 2; i < arguments.length; i++) if (arguments[i]) n.appendChild(arguments[i]);
  return n;
}

function showOnMap(stId, page) {
  S.view.mapFile = stId;
  S.view.mapPage = page || 1;
  renderMap();
  showSheet('sheet-map', { focus: true });
}

function mapFiles() { return S.files.filter(function (f) { return f.st && f.st.pages && f.st.pages.length; }); }

/* Uses columns for one statement, or (remember) for every statement from
   the same bank, now and next time. */
function applyColumns(f, cols, remember) {
  const key = f.st && !f.st.problem ? CF.issuerKey(f.st) : (f.st && f.st.account ? CF.issuerKey(f.st) : '');
  if (remember === undefined) remember = rememberChoice();
  if (cols && remember && key) {
    const trial = CF.readStatement(f.bytes, f.name, { password: f.password || '', columns: { all: cols } });
    if (trial.verdict !== 'agrees') {
      S.columns[f.key] = { all: cols };
      S.view.notRemembered = (f.st.account && f.st.account.issuer) || f.name;
      readOne(f);
      refresh();
      return;
    }
    S.view.notRemembered = null;
    const d = new Date();
    S.layouts[key] = { issuer: (f.st.account && f.st.account.issuer) || f.name, columns: cols, saved: CF.iso(d.getFullYear(), d.getMonth() + 1, d.getDate()) };
    store('layouts', S.layouts);
    delete S.columns[f.key];
    for (const g of S.files) if (g.bytes && !S.columns[g.key] && g.st && CF.issuerKey(g.st) === key) readOne(g);
  } else if (cols) {
    S.columns[f.key] = { all: cols };
  } else {
    delete S.columns[f.key];
  }
  readOne(f);
  refresh();
}

function rememberChoice() {
  const box = $('map-remember');
  return box ? box.checked : S.view.remember !== false;
}

function forgetLayout(key) {
  delete S.layouts[key];
  store('layouts', S.layouts);
  for (const g of S.files) if (g.bytes && g.st && (g.st.layoutFrom === key || CF.issuerKey(g.st) === key)) readOne(g);
  refresh();
}

function renderMap() { keepFocus(drawMap); }

function drawMap() {
  const box = clear($('map'));
  const side = h('div.map-side');
  const files = mapFiles();
  if (!files.length) { box.append(h('p', 'No pages to show yet.')); $('map-sub').textContent = ''; return; }
  let f = files.find(function (x) { return x.key === S.view.mapFile; }) || files.find(function (x) { return !x.st.problem; }) || files[0];
  S.view.mapFile = f.key;
  const st = f.st;
  const pageN = Math.min(Math.max(1, S.view.mapPage || 1), st.pages.length);
  const page = st.pages[pageN - 1];
  const book = S.book.statements.find(function (x) { return x.id === f.key; });
  const layout = (st.layout || []).find(function (l) { return l.n === pageN; }) || null;
  $('map-sub').textContent = f.name + ' p' + pageN;

  const fileSel = h('select', { id: 'map-file', onchange: function () { S.view.mapFile = this.value; S.view.mapPage = 1; renderMap(); } },
    files.map(function (x) { return h('option', { value: x.key, selected: x.key === f.key }, x.name); }));
  const pageSel = h('select', { id: 'map-page', onchange: function () { S.view.mapPage = +this.value; renderMap(); } },
    st.pages.map(function (p) { return h('option', { value: p.n, selected: p.n === pageN }, 'Page ' + p.n + ' of ' + st.pages.length); }));
  box.append(h('div.map-pick', h('label', { for: 'map-file' }, 'Statement', fileSel), h('label', { for: 'map-page' }, 'Page', pageSel)));

  if (page.kind === 'picture' || !page.lines || !page.lines.length) {
    box.append(h('p.map-note', page.kind === 'picture' ? 'This page is a picture of the statement with no words in it, so there is nothing to place on the map.' : 'No words could be read on this page.'));
    return;
  }
  // the empty foot of a short page is trimmed, so the columns to set are not a long scroll away
  const W = page.width, H = page.height, last = Math.max.apply(null, page.lines.map(function (l) { return l.y; }));
  const seen = Math.min(H, Math.max(H * 0.3, last + 44));
  let cols = layout && layout.columns ? layout.columns.map(function (c) { return { role: c.role, x0: c.x0 === null ? -Infinity : c.x0, x1: c.x1 === null ? Infinity : c.x1 }; }) : null;
  const rowsHere = book ? book.allRows.filter(function (r) { return r.page === pageN && !r.added && typeof r.y === 'number'; }) : [];
  const svg = s('svg', { viewBox: '0 0 ' + W.toFixed(1) + ' ' + seen.toFixed(1), role: 'img', 'aria-label': 'Page ' + pageN + ' of ' + f.name + ' with the words where the bank printed them' + (cols ? ' and ' + cols.length + ' columns' : '') });
  const top = layout && layout.header ? layout.header.y - 12 : (rowsHere.length ? rowsHere[0].y - 12 : 40);
  const bottom = rowsHere.length ? rowsHere[rowsHere.length - 1].y + 6 : H - 40;
  if (cols) {
    const bands = s('g');
    cols.forEach(function (c) {
      const x0 = Math.max(0, c.x0), x1 = Math.min(W, c.x1);
      bands.appendChild(s('rect', { class: 'map-band', x: x0, y: top, width: Math.max(0, x1 - x0), height: Math.max(0, bottom - top + 14), fill: ROLE_FILL[c.role] || '#fff' }));
    });
    svg.appendChild(bands);
  }
  const marks = s('g');
  for (const r of rowsHere) {
    if (r.special || r.added || typeof r.y !== 'number') continue;
    const bad = r.check && r.check.status === 'mismatch';
    if (bad) marks.appendChild(s('rect', { x: 0, y: r.y - 9, width: W, height: 12, class: 'map-row-bad' }));
    marks.appendChild(s('circle', { cx: 8, cy: r.y - 3, r: 2.6, fill: bad ? '#b0221b' : '#1b1f1c' }));
  }
  svg.appendChild(marks);
  const words = s('g');
  for (const ln of page.lines) {
    const inTable = cols && ln.y > top && ln.y <= bottom + 2;
    for (const w of ln.words) {
      const t = s('text', { x: w.x0.toFixed(1), y: w.y.toFixed(1), 'font-size': (w.size * 0.92).toFixed(1), class: 'map-word' + (inTable ? ' in' : '') + (/\d[.,]\d\d/.test(w.text) ? ' money' : ''),
        textLength: Math.max(1, w.x1 - w.x0).toFixed(1), lengthAdjust: 'spacingAndGlyphs' });
      t.textContent = w.text;
      words.appendChild(t);
    }
  }
  svg.appendChild(words);
  if (cols) {
    const handles = s('g');
    for (let i = 0; i < cols.length - 1; i++) {
      const x = cols[i].x1;
      const g = s('g', { class: 'map-handle', tabindex: '0', role: 'slider', 'aria-label': 'Divider between ' + ROLE_NAMES[cols[i].role] + ' and ' + ROLE_NAMES[cols[i + 1].role], 'aria-valuemin': '0', 'aria-valuemax': String(Math.round(W)), 'aria-valuenow': String(Math.round(x)), 'data-i': i },
        s('line', { class: 'map-div', x1: x, x2: x, y1: top - 14, y2: bottom }),
        s('rect', { x: x - 6, y: top - 26, width: 12, height: 16, rx: 2 }),
        s('rect', { class: 'map-hit', x: x - 14, y: top - 26, width: 28, height: bottom - top + 26 }));
      handles.appendChild(g);
    }
    cols.forEach(function (c) {
      const x0 = Math.max(0, c.x0), x1 = Math.min(W, c.x1);
      if (x1 - x0 < 24) return;
      // what each column holds, written under it, clear of the bank's own words
      const lab = s('text', { x: ((x0 + x1) / 2).toFixed(1), y: (bottom + 10).toFixed(1), 'text-anchor': 'middle', 'font-size': '7.5', fill: '#4c5650', 'font-family': 'Chivo Mono, monospace' });
      lab.textContent = ROLE_NAMES[c.role];
      handles.appendChild(lab);
    });
    svg.appendChild(handles);
    wireHandles(svg, cols, f, W);
  }
  box.append(h('p.map-hint', 'Slide the page sideways to see the money columns.'));
  box.append(h('div.map-grid', h('div.map-frame', { tabindex: '0', role: 'group', 'aria-label': 'The page, which scrolls sideways on a narrow screen' }, svg), side));
  let how = layout ? { headings: 'Columns found from the headings on this page.', 'previous page': 'No headings on this page, so the columns from the page before were used.', guessed: 'No headings it knows, so the columns were worked out from the way dates and amounts line up. Check them.', yours: 'Columns set by you for this statement.' }[layout.how] : null;
  if (st.layoutFrom && S.layouts[st.layoutFrom]) how = 'Columns you set for ' + S.layouts[st.layoutFrom].issuer + ', used for every statement from that bank.';
  if (cols) {
    const sel = h('div.map-cols', cols.map(function (c, i) {
      const id = 'map-role-' + i;
      return h('label', { for: id }, 'Column ' + (i + 1),
        h('select', { id, onchange: function () { const next = cols.slice(); next[i] = Object.assign({}, next[i], { role: this.value }); applyColumns(f, plainCols(next)); } },
          Object.keys(ROLE_NAMES).map(function (k) { return h('option', { value: k, selected: k === c.role }, ROLE_NAMES[k]); })));
    }));
    side.append(sel);
  }
  const acts = h('div.map-acts');
  const issuer = (st.account && st.account.issuer) || '';
  if (issuer) {
    acts.append(h('label.remember', { for: 'map-remember' }, h('input', { type: 'checkbox', id: 'map-remember', checked: S.view.remember !== false, onchange: function () { S.view.remember = this.checked; } }),
      ' Use the columns I set for every statement from ' + issuer));
  }
  if (!cols) acts.append(h('button.btn.ink', { type: 'button', onclick: function () { applyColumns(f, startingColumns(page)); } }, 'Set columns on this page'));
  if (S.columns[f.key]) acts.append(h('button.btn', { type: 'button', onclick: function () { applyColumns(f, null); } }, 'Go back to the columns it found'));
  if (st.layoutFrom && S.layouts[st.layoutFrom]) acts.append(h('button.btn', { type: 'button', onclick: function () { forgetLayout(st.layoutFrom); } }, 'Forget the columns for ' + S.layouts[st.layoutFrom].issuer));
  side.append(acts);
  side.prepend(h('p.map-note', { style: { fontWeight: 700, color: 'var(--ink)', marginTop: '0' } }, how || 'No table was found on this page.'));
  if (S.view.notRemembered && S.columns[f.key]) side.append(h('p.map-note', 'These columns are used for this statement only for now: its balances do not agree with them as they stand, so they are not kept for every statement from ' + S.view.notRemembered + '.'));
  const kept = Object.keys(S.layouts);
  if (kept.length) {
    side.append(h('div.kept', h('p.map-note', 'Banks whose columns you have set (kept on this device and in your work file):'),
      h('ul', kept.map(function (k) {
        const l = S.layouts[k];
        return h('li', h('b', l.issuer), l.saved ? ', set ' + fmt.long(l.saved) + ' ' : ' ', h('button.linkish', { type: 'button', onclick: function () { forgetLayout(k); } }, 'Forget'));
      }))));
  }
  side.append(h('p.map-note', 'Dots in the margin mark each payment read; a red band marks a row whose balance disagrees. Drag a divider (or select it and use the arrow keys) and the statement is read again straight away.'));
}

function plainCols(cols) {
  return cols.map(function (c) { return { role: c.role, x0: isFinite(c.x0) ? c.x0 : null, x1: isFinite(c.x1) ? c.x1 : null }; });
}

/* A first guess for a page with no table found: date, details, amount and
   balance across the page, for the person to drag into place. */
function startingColumns(page) {
  const W = page.width;
  return [{ role: 'date', x0: null, x1: W * 0.17 }, { role: 'desc', x0: W * 0.17, x1: W * 0.62 }, { role: 'amount', x0: W * 0.62, x1: W * 0.8 }, { role: 'balance', x0: W * 0.8, x1: null }];
}

function wireHandles(svg, cols, f, W) {
  let drag = null;
  const toX = function (e) {
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const m = svg.getScreenCTM();
    return m ? pt.matrixTransform(m.inverse()).x : 0;
  };
  const limits = function (i) {
    const lo = isFinite(cols[i].x0) ? cols[i].x0 + 6 : 6;
    const hi = isFinite(cols[i + 1].x1) ? cols[i + 1].x1 - 6 : W - 6;
    return [lo, hi];
  };
  const move = function (g, i, x) {
    const lim = limits(i);
    x = Math.max(lim[0], Math.min(lim[1], x));
    cols[i].x1 = x; cols[i + 1].x0 = x;
    g.querySelector('line').setAttribute('x1', x);
    g.querySelector('line').setAttribute('x2', x);
    const rs = g.querySelectorAll('rect');
    rs[0].setAttribute('x', x - 6);
    rs[1].setAttribute('x', x - 14);
    g.setAttribute('aria-valuenow', String(Math.round(x)));
  };
  svg.querySelectorAll('.map-handle').forEach(function (g) {
    const i = +g.getAttribute('data-i');
    g.addEventListener('pointerdown', function (e) {
      drag = { g, i };
      g.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    g.addEventListener('pointermove', function (e) { if (drag && drag.g === g) move(g, i, toX(e)); });
    g.addEventListener('pointerup', function () { if (drag && drag.g === g) { drag = null; applyColumns(f, plainCols(cols)); } });
    g.addEventListener('keydown', function (e) {
      const step = e.shiftKey ? 10 : 2;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        move(g, i, cols[i].x1 + (e.key === 'ArrowLeft' ? -step : step));
        clearTimeout(g._t);
        g._t = setTimeout(function () {
          applyColumns(f, plainCols(cols));
          const again = document.querySelector('.map-handle[data-i="' + i + '"]');
          if (again) again.focus();
        }, 450);
      }
    });
  });
}
