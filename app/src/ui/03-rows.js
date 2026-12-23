/* Sheet 3: every row, with the check beside it, and putting rows right. */

function currentAccount() {
  return S.book.accounts.find(function (a) { return a.key === S.view.account; }) || S.book.accounts[0] || null;
}

function needsLook(r) { return r.check.status === 'mismatch' || r.check.status === 'fixed' || !r.signSure; }

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
function monthName(ym, short) {
  const m = MONTHS[+ym.slice(5, 7) - 1] || '';
  return short ? m.slice(0, 3) + ' ' + ym.slice(2, 4) : m + ' ' + ym.slice(0, 4);
}

/* A long account is printed a month to a page, with the balance carried
   forward at the foot and brought forward at the head, as statements do. */
function rowPages(acc) {
  if (S.view.filter !== 'all' || acc.rows.length <= 40) return null;
  const months = [];
  for (const r of acc.rows) { const m = (r.date || '').slice(0, 7); if (m && months.indexOf(m) < 0) months.push(m); }
  months.sort();
  if (months.length < 2) return null;
  if (S.view.month !== 'all' && months.indexOf(S.view.month) < 0) S.view.month = months[0];
  return months;
}

function pageBalances(acc, month) {
  const none = { from: null, to: null };
  if (month === 'all' || !acc.chain.every(function (l) { return l.ok === true && !l.gap; })) return none;
  const live = acc.rows.filter(function (r) { return !r.dup; });
  const here = live.filter(function (r) { return (r.date || '').slice(0, 7) === month; });
  if (!here.length || acc.kind === 'card') return none;
  const at = live.indexOf(here[0]);
  const last = here[here.length - 1];
  const opening = acc.statements[0].opening;
  return { from: at > 0 ? live[at - 1].balance : (opening === undefined ? null : opening), to: last.balance };
}

function renderRows() { keepFocus(drawRows); }

function turnTo(month) {
  S.view.month = month;
  S.view.sel = null;
  S.view.adding = null;
  renderRows();
  window.scrollTo(0, 0);
}

function drawRows() {
  const tools = clear($('rows-tools'));
  const box = clear($('rows'));
  const acc = currentAccount();
  if (!acc) { box.append(h('p', 'No rows yet.')); $('rows-sub').textContent = ''; return; }
  if (S.book.accounts.length > 1) {
    tools.append(h('div.seg', { role: 'group', 'aria-label': 'Account' }, S.book.accounts.map(function (a, k) {
      return h('button', { type: 'button', id: 'rows-acc-' + k, 'aria-pressed': String(a.key === acc.key), onclick: function () { S.view.account = a.key; S.view.sel = null; S.view.month = null; renderRows(); } },
        (a.issuer || 'Account') + (a.kind === 'card' ? ' card' : ''));
    })));
  }
  const all = acc.rows;
  const look = all.filter(function (r) { return !r.dup && needsLook(r); }).length;
  let changed = all.filter(function (r) { return r.edited; }).length;
  for (const st of acc.statements) for (const r of st.allRows) if (r.deleted) changed++;
  const filters = [['all', 'Everything'], ['look', 'Needs a look (' + look + ')'], ['changed', 'Changed by you (' + changed + ')']].filter(function (f) { return f[0] !== 'changed' || changed || S.view.filter === 'changed'; });
  tools.append(h('div.seg', { role: 'group', 'aria-label': 'Show' }, filters.map(function (f) {
    return h('button', { type: 'button', id: 'rows-show-' + f[0], 'aria-pressed': String(S.view.filter === f[0]), onclick: function () { S.view.filter = f[0]; renderRows(); } }, f[1]);
  })));
  const leftOut = [];
  for (const st of acc.statements) for (const r of st.allRows) if (r.deleted) leftOut.push(Object.assign({}, r, { statement: st.id, fileName: st.fileName }));
  let rows = withLeftOut(acc, leftOut);
  const months = rowPages(acc);
  const month = months ? S.view.month : 'all';
  if (month !== 'all') rows = rows.filter(function (r) { return (r.date || '').slice(0, 7) === month; });
  if (S.view.filter === 'look') rows = all.filter(function (r) { return !r.dup && needsLook(r); });
  if (S.view.filter === 'changed') rows = all.filter(function (r) { return r.edited; }).concat(leftOut);
  const live = all.filter(function (r) { return !r.dup; });
  const sumOut = -live.filter(function (r) { return r.value < 0; }).reduce(function (s, r) { return s + r.value; }, 0);
  const sumIn = live.filter(function (r) { return r.value > 0; }).reduce(function (s, r) { return s + r.value; }, 0);
  $('rows-sub').textContent = (acc.issuer || '') + ' ' + fmt.plural(live.length, 'row');
  if (months && months.length <= 6) {
    tools.append(h('div.seg.months', { role: 'group', 'aria-label': 'Month' }, months.concat('all').map(function (m) {
      return h('button', { type: 'button', id: 'rows-m-' + m, 'aria-pressed': String(month === m), onclick: function () { S.view.month = m; S.view.sel = null; S.view.adding = null; renderRows(); } }, m === 'all' ? 'All' : monthName(m, true));
    })));
  } else if (months) {
    tools.append(h('label.month-pick', 'Month ', h('select', { id: 'rows-month', onchange: function () { S.view.month = this.value; S.view.sel = null; S.view.adding = null; renderRows(); } },
      months.concat('all').map(function (m) { return h('option', { value: m, selected: month === m }, m === 'all' ? 'All of them' : monthName(m)); }))));
  }
  tools.append(h('span.rows-sum', fmt.plural(live.length, 'row') + ' \u00b7 out ' + fmt.money(sumOut) + ' \u00b7 in ' + fmt.money(sumIn)));
  if (!rows.length) {
    box.append(h('p', S.view.filter === 'look' ? 'Nothing needs a look: every row agrees with the bank\u2019s balance.' : 'You have not changed any rows.'));
    return;
  }
  const tb = h('tbody');
  const shown = rows.slice(0, S.view.limit);
  shown.forEach(function (r, i) {
    const cls = 'r-' + (r.check.status === 'mismatch' ? 'mismatch' : 'ok') + (r.dup ? '.r-dup' : '') + (S.view.sel === r.id ? '.sel' : '');
    const desc = h('td.desc', r.desc || '(no details)');
    if (r.deleted) {
      desc.append(h('small', 'Left out by you. ', h('button.linkish', { type: 'button', onclick: function (e) { e.stopPropagation(); delete S.edits.rows[r.id]; refresh(); backToRow(r.id); } }, 'Put it back')));
      tb.append(h('tr.r-dup.r-left', { 'data-id': r.id }, h('td.mk'), h('td.d', fmt.date(r.date)), h('td.t', r.type), desc, h('td.n.c-out', r.value < 0 ? fmt.money(-r.value) : ''), h('td.n.c-in', r.value > 0 ? fmt.money(r.value) : ''), h('td.n.amt', fmt.money(r.value)), h('td.n.bal', fmt.bal(r.balance, acc.kind))));
      return;
    }
    if (r.dup) desc.append(h('small', 'Also on ' + r.dupOf + '; saved once.'));
    else if (r.check.note && r.check.status !== 'ok') desc.append(h('small', r.check.note));
    else if (r.added) desc.append(h('small', 'Added by you.'));
    else if (r.edited) desc.append(h('small', 'Changed by you.'));
    const tr = h('tr.' + cls, {
      tabindex: '0', 'aria-expanded': String(S.view.sel === r.id), 'data-id': r.id,
      onclick: function () { toggleEditor(r.id); },
      onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleEditor(r.id); } }
    },
    markCell(r), h('td.d', fmt.date(r.date)), h('td.t', r.type), desc,
    h('td.n.c-out', r.value < 0 ? fmt.money(-r.value) : ''), h('td.n.c-in', r.value > 0 ? fmt.money(r.value) : ''),
    h('td.n.amt', (r.value > 0 ? '+' : '') + fmt.money(r.value)), h('td.n.bal', fmt.bal(r.balance, acc.kind)));
    const adding = S.view.adding && S.view.adding.near === r.id ? h('tr.r-edit', h('td', { colspan: '8' }, newRowEditor(S.view.adding))) : null;
    if (adding && S.view.adding.where === 'before') tb.append(adding);
    tb.append(tr);
    if (S.view.sel === r.id) tb.append(h('tr.r-edit', h('td', { colspan: '8' }, editor(r, acc))));
    if (adding && S.view.adding.where !== 'before') tb.append(adding);
  });
  const bal = pageBalances(acc, month);
  const line = function (words, p) { return h('tr.r-carry', h('td.mk'), h('td.desc', { colspan: '5' }, words), h('td.n.bal', fmt.bal(p, acc.kind))); };
  if (bal.from !== null) tb.prepend(line('Balance brought forward', bal.from));
  if (bal.to !== null) tb.append(line('Balance carried forward', bal.to));
  const paged = month !== 'all';
  const part = paged ? rows.filter(function (r) { return !r.dup && !r.deleted; }) : live;
  const outHere = paged ? -part.filter(function (r) { return r.value < 0; }).reduce(function (s, r) { return s + r.value; }, 0) : sumOut;
  const inHere = paged ? part.filter(function (r) { return r.value > 0; }).reduce(function (s, r) { return s + r.value; }, 0) : sumIn;
  const table = h('table.listing',
    h('caption.sr', 'Rows for ' + (acc.issuer || 'the account') + '. Select a row to change it.'),
    h('thead', h('tr', h('th', h('span.sr', 'Check')), h('th', 'Date'), h('th', 'Type'), h('th', 'Details'), h('th.n', 'Paid out'), h('th.n', 'Paid in'), h('th.n.amt', 'Amount'), h('th.n', 'Balance'))),
    tb,
    S.view.filter !== 'all' ? null : h('tfoot', h('tr', h('td'), h('td', { colspan: '3' }, fmt.plural(part.length, 'row') + (paged ? ' in ' + monthName(month) : '')), h('td.n.c-out', fmt.money(outHere)), h('td.n.c-in', fmt.money(inHere)), h('td.n.amt', fmt.money(inHere - outHere)), h('td'))));
  box.append(h('div.rows-wrap', table));
  if (paged) {
    const k = months.indexOf(month);
    box.append(h('div.pager',
      k > 0 ? h('button.btn', { type: 'button', onclick: function () { turnTo(months[k - 1]); } }, '\u2190 ' + monthName(months[k - 1])) : h('span'),
      k < months.length - 1 ? h('button.btn', { type: 'button', onclick: function () { turnTo(months[k + 1]); } }, monthName(months[k + 1]) + ' \u2192') : null));
  }
  if (rows.length > shown.length) {
    box.append(h('p.more', h('button.btn.quiet', { type: 'button', onclick: function () { S.view.limit += 500; renderRows(); } }, 'Show ' + Math.min(500, rows.length - shown.length) + ' more of ' + rows.length)));
  }
}

/* A row you left out stays in its place, struck through, so it is easy to put back. */
function withLeftOut(acc, leftOut) {
  const rows = acc.rows.slice();
  for (const r of leftOut) {
    const every = acc.statements.find(function (st) { return st.id === r.statement; }).allRows;
    const k = every.findIndex(function (x) { return x.id === r.id; });
    let at = -1;
    for (let j = k - 1; j >= 0 && at < 0; j--) at = rows.findIndex(function (x) { return x.id === every[j].id; });
    if (at < 0) at = rows.findIndex(function (x) { return x.statement === r.statement; }) - 1;
    rows.splice(at < -1 ? rows.length : at + 1, 0, r);
  }
  return rows;
}

/* After a change the keyboard goes back to the row it was about. */
function backToRow(id) {
  const tr = document.querySelector('#rows tr[data-id="' + id + '"]');
  const to = tr ? tr.querySelector('button') || tr : $('rows-show-' + S.view.filter);
  if (to) to.focus({ preventScroll: true });
}

/* A row given a date in another month takes the page of rows with it. */
function followMonth(iso) {
  if (iso && S.view.month && S.view.month !== 'all') S.view.month = iso.slice(0, 7);
}

function toggleEditor(id) {
  S.view.adding = null;
  S.view.sel = S.view.sel === id ? null : id;
  renderRows();
  if (S.view.sel) {
    const ed = document.querySelector('.editor');
    if (ed) {
      ed.classList.add('opening');
      const first = ed.querySelector('input');
      if (first) first.focus({ preventScroll: true });
    }
  } else {
    const tr = document.querySelector('tr[data-id="' + id + '"]');
    if (tr) tr.focus({ preventScroll: true });
  }
}

function parseMoneyInput(text) {
  const a = CF.parseAmount(String(text).trim().replace(/^\u00a3/, ''), 'uk') || CF.parseAmount(String(text).trim() + '.00', 'uk');
  return a ? a.pence : null;
}

function editor(r, acc) {
  const st = acc.statements.find(function (s) { return s.id === r.statement; });
  const date = h('input', { type: 'date', value: r.date || '', 'aria-label': 'Date' });
  const desc = h('input', { type: 'text', value: r.desc, 'aria-label': 'Details' });
  const dir = h('select', { 'aria-label': 'Money in or out' }, h('option', { value: 'out', selected: r.value <= 0 }, 'Paid out'), h('option', { value: 'in', selected: r.value > 0 }, 'Paid in'));
  const amount = h('input', { type: 'text', inputmode: 'decimal', value: CF.money(Math.abs(r.value), { plain: true }), 'aria-label': 'Amount' });
  const msg = h('p.hint', { role: 'status' });
  const save = function () {
    const p = parseMoneyInput(amount.value);
    if (p === null) { msg.textContent = 'The amount needs to be a sum of money, such as 12.50.'; amount.focus(); return; }
    const v = dir.value === 'out' ? -p : p;
    const e = {};
    if (date.value && date.value !== r.date) e.date = date.value;
    if (desc.value !== r.desc) e.desc = desc.value;
    if (v !== r.value) e.value = v;
    if (r.added) {
      const a = S.edits.added.find(function (x) { return x.id === r.id; });
      if (a) Object.assign(a, { date: date.value || a.date, desc: desc.value, value: v });
    } else if (Object.keys(e).length) {
      S.edits.rows[r.id] = Object.assign(S.edits.rows[r.id] || {}, e);
    }
    S.view.sel = null;
    followMonth(date.value);
    refresh();
    backToRow(r.id);
  };
  const remove = function () {
    if (r.added) S.edits.added = S.edits.added.filter(function (x) { return x.id !== r.id; });
    else S.edits.rows[r.id] = Object.assign(S.edits.rows[r.id] || {}, { deleted: true });
    S.view.sel = null;
    refresh();
    backToRow(r.id);
  };
  // a new row is only kept once it is saved
  const addNear = function (where) {
    let after = r.id;
    if (where === 'before') {
      const all = st ? st.allRows : [];
      const k = all.findIndex(function (x) { return x.id === r.id; });
      after = k > 0 ? all[k - 1].id : null;
    }
    S.view.adding = { statement: r.statement, fileName: r.fileName, after, near: r.id, where, date: r.date };
    S.view.sel = null;
    S.view.filter = 'all';
    renderRows();
    const ed = document.querySelector('.editor');
    if (ed) { ed.classList.add('opening'); const first = ed.querySelector('input'); if (first) first.focus({ preventScroll: true }); }
  };
  const undo = function () {
    delete S.edits.rows[r.id];
    S.view.sel = null;
    refresh();
    backToRow(r.id);
  };
  [date, desc, amount, dir].forEach(function (x) {
    x.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); save(); } if (e.key === 'Escape') { toggleEditor(r.id); } });
  });
  const where = r.added ? 'A row you added to ' + r.fileName + '.' : 'Read from page ' + r.page + ' of ' + r.fileName + '.';
  return h('div.editor', { onclick: function (e) { e.stopPropagation(); } },
    h('p.where', where, ' ', r.page && !r.added ? h('button.linkish', { type: 'button', onclick: function () { showOnMap(r.statement, r.page); } }, 'See it on the page map') : null),
    h('div.fields', h('label', 'Date', date), h('label.wide', 'Details', desc), h('label', 'In or out', dir), h('label', 'Amount', amount)),
    r.check.status === 'mismatch' ? h('p.hint', 'If the page lost a payment here, add it, with the date and amount from your banking app.') : null,
    msg,
    h('div.acts',
      h('button.btn.ink', { type: 'button', onclick: save }, 'Save the change'),
      r.check.status === 'mismatch' ? h('button.btn', { type: 'button', onclick: function () { addNear('before'); } }, 'Add the missing payment above this') : null,
      h('button.btn', { type: 'button', onclick: function () { addNear('after'); } }, 'Add a row after this'),
      h('button.btn', { type: 'button', onclick: remove }, r.added ? 'Remove this row' : 'Leave this row out'),
      r.edited && !r.added ? h('button.btn.quiet', { type: 'button', onclick: undo }, 'Put back what was read') : null,
      h('button.btn.quiet', { type: 'button', onclick: function () { toggleEditor(r.id); } }, 'Cancel')));
}

/* The editor for a row the person is adding: nothing is kept until Save. */
function newRowEditor(a) {
  const date = h('input', { type: 'date', value: a.date || '', 'aria-label': 'Date' });
  const desc = h('input', { type: 'text', value: '', 'aria-label': 'Details', placeholder: 'As your banking app shows it' });
  const dir = h('select', { 'aria-label': 'Money in or out' }, h('option', { value: 'out' }, 'Paid out'), h('option', { value: 'in' }, 'Paid in'));
  const amount = h('input', { type: 'text', inputmode: 'decimal', value: '', 'aria-label': 'Amount', placeholder: '0.00' });
  const msg = h('p.hint', { role: 'status' });
  const cancel = function () { S.view.adding = null; renderRows(); backToRow(a.near); };
  const save = function () {
    const p = parseMoneyInput(amount.value);
    if (p === null || !p) { msg.textContent = 'Give the amount, such as 12.50.'; amount.focus(); return; }
    if (!date.value) { msg.textContent = 'Give the date.'; date.focus(); return; }
    const id = 'add-' + Date.now().toString(36);
    S.edits.added.push({ id, statement: a.statement, after: a.after, date: date.value, desc: desc.value.trim(), value: dir.value === 'out' ? -p : p });
    S.view.adding = null;
    followMonth(date.value);
    refresh();
    backToRow(id);
  };
  [date, desc, amount, dir].forEach(function (x) {
    x.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); save(); } if (e.key === 'Escape') cancel(); });
  });
  return h('div.editor', { onclick: function (e) { e.stopPropagation(); } },
    h('p.where', 'A payment the page lost, added ' + (a.where === 'before' ? 'above' : 'below') + ' the row you chose in ' + a.fileName + '. Take the date and amount from your banking app.'),
    h('div.fields', h('label', 'Date', date), h('label.wide', 'Details', desc), h('label', 'In or out', dir), h('label', 'Amount', amount)),
    msg,
    h('div.acts', h('button.btn.ink', { type: 'button', onclick: save }, 'Add this payment'), h('button.btn.quiet', { type: 'button', onclick: cancel }, 'Cancel')));
}
