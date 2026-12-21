/* Sheet 1 (the opening) and sheet 2 (what went in). */

function renderAll() {
  renderOpening();
  renderStatements();
  renderRows();
  renderMap();
  renderExport();
  renderPanel();
  S.firstRender = false;
}

function agreeWords(c, b) {
  if (!c.rows) return 'none of them could be checked';
  const look = b ? c.statementsToLook || 0 : 0;
  if (c.ok === c.rows && !look) return 'every one agrees with the bank\u2019s own figures';
  if (c.ok === c.rows && look) return 'every one agrees with the balance beside it, but ' + (look === 1 ? 'one statement\u2019s totals do' : look + ' statements\u2019 totals do') + ' not: sheet 2 says where';
  const parts = [];
  if (c.ok) parts.push(c.ok + ' agree with the bank\u2019s own figures');
  if (c.fixed) parts.push(c.fixed + (c.fixed === 1 ? ' was' : ' were') + ' read the wrong way round and put right by the balance');
  if (c.bad) parts.push(c.bad + (c.bad === 1 ? ' needs' : ' need') + ' a look');
  if (c.unchecked) parts.push(c.unchecked + (c.unchecked === 1 ? ' has' : ' have') + ' nothing to check against');
  if (look) parts.push((look === 1 ? 'one statement\u2019s totals do' : look + ' statements\u2019 totals do') + ' not add up');
  return parts.join(', ').replace(/, ([^,]*)$/, ' and $1');
}

function renderOpening() {
  const b = S.book;
  const fact = clear($('fact'));
  const c = b.counts;
  const num = function (n) { return h('span.num', String(n)); };
  if (S.sample && b.statements.length) {
    fact.append('On the ' + fmt.words(b.statements.length) + ' sample statements, ', num(c.rows), ' payments came out, and ', agreeWords(c, b), '.');
  } else if (b.statements.length) {
    if (b.statements.length === 1) fact.append('Your statement gave ', num(c.rows), c.rows === 1 ? ' payment' : ' payments', ', and ', agreeWords(c, b), '.');
    else fact.append('Your ', num(b.statements.length), ' statements gave ', num(c.rows), ' payments, and ', agreeWords(c), '.');
    if (b.problems.length) fact.append(' ', b.problems.length === 1 ? 'One file' : b.problems.length + ' files', ' could not be read; sheet 2 says why.');
  } else if (b.problems.length) {
    fact.append('Nothing could be read from ', b.problems.length === 1 ? 'that file' : 'those files', '. Sheet 2 says why and what to try.');
  } else {
    fact.append('Feed in a statement to begin.');
  }
  $('sample-note').hidden = !S.sample;
  const pv = clear($('preview'));
  const acc = b.accounts[0];
  if (!acc) return;
  const rows = acc.rows.filter(function (r) { return !r.dup; });
  const show = rows.slice(0, 7);
  const tb = h('tbody');
  show.forEach(function (r, i) {
    const tr = h('tr', { style: { '--i': i } }, markCell(r), h('td.d', fmt.date(r.date)), h('td.t', r.type), h('td.desc', r.desc),
      h('td.n.c-out', r.value < 0 ? fmt.money(-r.value) : ''), h('td.n.c-in', r.value > 0 ? fmt.money(r.value) : ''), h('td.n.c-bal', fmt.bal(r.balance, acc.kind)));
    tb.appendChild(tr);
  });
  const table = h('table.listing' + (S.firstRender ? '.printing' : ''),
    h('caption.sr', 'First rows of ' + (acc.issuer || 'the account')),
    h('thead', h('tr', h('th', h('span.sr', 'Check')), h('th', 'Date'), h('th.t', 'Type'), h('th', 'Details'), h('th.n', 'Paid out'), h('th.n', 'Paid in'), h('th.n.c-bal', 'Balance'))),
    tb);
  pv.append(h('p.preview-head', h('b', acc.issuer || 'Account'), ' ', acc.label ? '(' + acc.label + ')' : ''), table);
  const more = rows.length - show.length;
  if (more > 0 || b.accounts.length > 1) {
    pv.append(h('p.preview-more', '\u2026 and ' + fmt.plural(more + b.accounts.slice(1).reduce(function (s, a) { return s + a.rows.length; }, 0), 'more row') + ' on ', h('a', { href: '#sheet-rows' }, 'sheet 3'), '.'));
  }
}

function verdictLine(st) {
  const bad = st.verdict === 'mismatch' || st.verdict === 'problem';
  const words = {
    agrees: st.rows.some(function (r) { return r.balance !== null && r.balance !== undefined; }) ? 'Every balance agrees' : 'Agrees with its own totals',
    fixed: 'Agrees, after turning ' + fmt.plural(st.checks.fixed, 'sign'),
    mismatch: st.checks.bad ? fmt.plural(st.checks.bad, 'row') + ' to look at' : 'Its totals disagree',
    incomplete: 'Part missing; the rest agrees',
    unchecked: 'Nothing to check against'
  }[st.verdict] || st.verdict;
  return h('p.verdict' + (bad ? '.bad' : ''), { html: (bad ? MARKS.bad : st.verdict === 'unchecked' || st.verdict === 'incomplete' ? MARKS.none : MARKS.ok) + ' ' }, words);
}

function stmtBlock(st) {
  const per = st.period ? (st.period.start ? fmt.long(st.period.start) + ' to ' : 'to ') + fmt.long(st.period.end) : 'period not printed';
  const pages = st.pages.length;
  const what = st.source ? 'bank download (' + st.source.toUpperCase() + ')' : fmt.plural(pages, 'page');
  const block = h('div.stmt',
    h('div.name', st.fileName, h('small', per + ' \u00b7 ' + what)),
    h('div.fig', h('b', st.account.kind === 'card' ? 'Owed at start, end' : 'Opening, closing'), (st.opening === null ? '?' : fmt.bal(st.opening, st.account.kind)) + ' \u2192 ' + (st.closing === null ? '?' : fmt.bal(st.closing, st.account.kind))),
    h('div.fig', h('b', 'Payments'), String(st.rows.length) + (st.editCount ? ' (' + st.editCount + ' changed by you)' : '')),
    verdictLine(st));
  const tot = st.checks.totals || [];
  if (tot.length) {
    block.append(h('p.stmt-totals', tot.map(function (t) {
      return h('span' + (t.ok ? '' : '.off'), t.label + ' ' + fmt.money(Math.abs(t.printed)) + (t.ok ? ' \u2713' : ' (rows give ' + fmt.money(Math.abs(t.worked)) + ')'));
    })));
  }
  const notes = st.notes.slice();
  if (st.checks.missing) {
    const m = st.checks.missing;
    notes.unshift('From the statement\u2019s own totals, the missing part holds ' + (m.in !== null ? fmt.money(m.in) + ' paid in' : '') + (m.in !== null && m.out !== null ? ' and ' : '') + (m.out !== null ? fmt.money(m.out) + ' paid out' : '') + '. Download the statement again to get those rows.');
  }
  for (const mm of st.checks.mismatches || []) notes.push('Page ' + mm.page + ': ' + mm.text);
  if (st.convention === 'balance') notes.push('The amounts carry no plus or minus, so whether each is in or out was taken from how the balance moved.');
  if (notes.length) {
    // what it decided, folded away when everything agrees
    const list = h('ul.stmt-notes', notes.map(function (n) { return h('li', n); }));
    const calm = st.verdict === 'agrees' && !st.checks.missing;
    block.append(calm ? h('details.stmt-more', h('summary', 'How it was read (' + fmt.plural(notes.length, 'note') + ')'), list) : list);
  }
  if (st.source && (st.unjoined || (S.edits.joins && S.edits.joins[st.id]))) block.append(joinPicker(st));
  block.append(h('p.stmt-acts', st.source ? null : h('button.linkish', { type: 'button', onclick: function () { showOnMap(st.id, 1); } }, 'Open its page map'), st.source ? null : ' \u00b7 ',
    h('button.linkish', { type: 'button', onclick: function () { removeFile(st.id); } }, 'Take it out')));
  return block;
}

/* Lets the person say which account a download belongs to. */
function joinPicker(st) {
  let others = S.book.accounts.filter(function (a) { return a.key !== st.account.key && !a.statements.every(function (x) { return x.source; }); });
  const same = others.filter(function (a) { return a.kind === st.account.kind || (a.kind !== 'card' && st.account.kind !== 'card'); });
  if (same.length) others = same;
  if (!others.length) return null;
  const id = 'join-' + st.id;
  const sel = h('select', { id, onchange: function () {
    S.edits.joins = S.edits.joins || {};
    if (this.value) S.edits.joins[st.id] = this.value; else delete S.edits.joins[st.id];
    refresh();
  } }, h('option', { value: '' }, 'An account of its own'), others.map(function (a) {
    return h('option', { value: a.key, selected: S.edits.joins && S.edits.joins[st.id] === a.key }, (a.issuer || 'Account') + (a.label ? ' ' + a.label : ''));
  }));
  return h('p.join-pick', h('span', st.unjoined ? 'This download names no account and shares no payments or balance with the statements here.' : 'You joined this download by hand.'), h('label', { for: id }, 'It belongs to'), sel);
}

function linkBlock(l, kind) {
  const parts = [];
  let bad = false;
  if (l.gap && l.quiet) {
    parts.push('No statement for ' + (l.gap.start === l.gap.end ? fmt.long(l.gap.start) : fmt.long(l.gap.start) + ' to ' + fmt.long(l.gap.end)) + ', but the balance carries straight across (' + fmt.bal(l.closing, kind) + '), so nothing moved then \u2713');
    return h('p.link-row', h('span.join', { 'aria-hidden': 'true' }), h('span', parts.join(' ')));
  }
  if (l.gap) {
    bad = true;
    parts.push('No statement for ' + fmt.long(l.gap.start) + ' to ' + fmt.long(l.gap.end) + ': any payments then are missing.');
  } else if (l.overlapDays) {
    parts.push('These two overlap by ' + fmt.plural(l.overlapDays, 'day') + '; payments on both are kept once.');
  }
  if (l.ok === true && l.atEndOfEarlier) parts.push('Both show ' + fmt.bal(l.closing, kind) + ' at the end of the earlier one \u2713');
  else if (l.ok === true && !l.gap) parts.push('Carried forward ' + fmt.bal(l.closing, kind) + ', brought forward ' + fmt.bal(l.opening, kind) + ' \u2713');
  else if (l.ok === true) parts.push('The balances still join up (' + fmt.bal(l.closing, kind) + '), so nothing moved in the gap.');
  else if (l.ok === false) { bad = true; parts.push('Carried forward ' + fmt.bal(l.closing, kind) + ' but brought forward ' + fmt.bal(l.opening, kind) + ': ' + fmt.money(Math.abs(l.diff)) + ' is unaccounted for between them.'); }
  if (l.gap && l.ok === true) bad = false;
  return h('p.link-row' + (bad ? '.bad' : ''), h('span.join', { 'aria-hidden': 'true' }), h('span', parts.join(' ')));
}

function renderStatements() {
  const box = clear($('statements'));
  const b = S.book;
  $('in-sub').textContent = fmt.plural(b.statements.length + b.problems.length, 'file');
  b.accounts.forEach(function (a, ai) {
    const kind = a.kind === 'card' ? 'credit card' : a.kind === 'savings' ? 'savings' : 'current account';
    const sec = h('div.acct', { style: { '--i': ai } },
      h('div.acct-head', h('span.who', a.issuer || 'Account'), h('span.what', [kind, a.label, a.start && a.end ? fmt.long(a.start) + ' to ' + fmt.long(a.end) : ''].filter(Boolean).join(' \u00b7 '))));
    a.statements.forEach(function (st, i) {
      if (i > 0) sec.append(linkBlock(a.chain[i - 1], a.kind));
      sec.append(stmtBlock(st));
    });
    if (a.dups) sec.append(h('p.stmt-notes', fmt.plural(a.dups, 'payment') + ' appeared on two statements and ' + (a.dups === 1 ? 'is' : 'are') + ' kept once.'));
    box.append(sec);
  });
  if (b.problems.length) {
    const sec = h('div.acct', h('div.acct-head', h('span.who', 'Could not be read'), h('span.what', fmt.plural(b.problems.length, 'file'))));
    for (const p of b.problems) sec.append(problemBlock(p));
    box.append(sec);
  }
  if (!b.accounts.length && !b.problems.length) box.append(h('p', 'Nothing yet. Feed in a statement on sheet 1.'));
}

function problemBlock(st) {
  const f = S.files.find(function (x) { return x.st === st || x.key === st.id; });
  const what = h('div');
  what.append(h('p.why', st.message));
  const help = {
    picture: 'Online banking almost always offers the same statement as a text PDF: download it from there rather than scanning a paper copy. A scanning app that adds a text layer (sometimes called OCR or searchable PDF) also works.',
    'no-table': 'If it is a statement in an unusual layout, open its page map on sheet 4 and set the columns yourself.',
    damaged: 'Try downloading it again.',
    cert: 'Ask the bank for an unlocked copy, or print it to PDF from the program that opens it.'
  }[st.problem];
  if (help) what.append(h('p.why', { style: { color: 'var(--ink-2)', fontSize: '15px' } }, help));
  if ((st.problem === 'password' || st.problem === 'wrong-password') && f) {
    const input = h('input', { type: 'password', 'aria-label': 'Password for ' + st.fileName, autocomplete: 'off', placeholder: 'Password' });
    const go = function () { if (input.value) retryWithPassword(f, input.value); };
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') go(); });
    what.append(h('div.pw', input, h('button.btn.ink', { type: 'button', onclick: go }, 'Open it'),
      h('span', { style: { fontSize: '14px', color: 'var(--ink-2)' } }, 'Banks often use your date of birth or postcode; the letter or email that came with it says which. The password is used here and forgotten.')));
  }
  if (st.problem === 'no-table' && f && f.bytes) what.append(h('p', h('button.linkish', { type: 'button', onclick: function () { showOnMap(st.id, 1); } }, 'Set its columns on the page map')));
  return h('div.problem', h('div.name', h('b', st.fileName)), what, h('p', { style: { gridColumn: '1 / -1', margin: '0' } }, h('button.linkish', { type: 'button', onclick: function () { removeFile(st.id); } }, 'Take it out')));
}

function renderPanel() {
  const b = S.book;
  const c = b.counts;
  const box = clear($('panel-status'));
  const bad = c.bad > 0 || b.problems.length > 0 || b.gaps.length > 0 || b.breaks.length > 0 || c.statementsToLook > 0;
  box.append(h('span.lamp' + (bad ? '.bad' : ''), { 'aria-hidden': 'true' }));
  const parts = [fmt.plural(b.statements.length, 'statement'), fmt.plural(c.rows, 'row')];
  if (c.bad) parts.push(c.bad + ' to look at');
  else if (c.statementsToLook) parts.push(fmt.plural(c.statementsToLook, 'statement') + ' to look at');
  else if (c.rows) parts.push(c.ok + c.fixed === c.rows ? 'all agree' : (c.ok + c.fixed) + ' agree');
  if (b.gaps.length) parts.push(fmt.plural(b.gaps.length, 'gap'));
  if (b.breaks.length) parts.push(fmt.plural(b.breaks.length, 'break'));
  if (b.problems.length) parts.push(b.problems.length + ' unread');
  box.append(parts.join(' \u00b7 '));
}
