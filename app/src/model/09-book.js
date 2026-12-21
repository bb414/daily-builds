/* ---------------------------------------------------------------------------
   Several statements at once: grouped by account, put in date order, checked
   end to start (each closing balance should be the next opening balance, and
   a month with no statement shows up as a gap), with payments that appear on
   two overlapping statements kept once. The person's own corrections (a row
   edited, removed or added, a sign turned) are applied here and every check
   is run again.
--------------------------------------------------------------------------- */

function cloneRow(r) {
  const c = Object.assign({}, r);
  c.check = Object.assign({}, r.check);
  if (r.descLines) c.descLines = r.descLines.slice();
  return c;
}

/* Applies edits to a statement and checks it again. edits: { rows: { id:
   { date, desc, value, type, deleted } }, added: [{ id, statement, after,
   date, desc, value, balance }] } */
CF.applyEdits = function (st, edits) {
  if (st.problem || !st.allRows) return st;
  const out = Object.assign({}, st);
  out.notes = st.notes.slice();
  const rowsEdits = (edits && edits.rows) || {};
  const added = ((edits && edits.added) || []).filter(function (a) { return a.statement === st.id; });
  let all = st.allRows.map(cloneRow);
  // flips made by an earlier check are worked out again from the read values
  for (const r of all) {
    if (r.flipped) { r.value = -r.value; r.flipped = false; }
  }
  let changed = 0;
  for (const r of all) {
    const e = rowsEdits[r.id];
    if (!e) continue;
    changed++;
    r.edited = true;
    if (e.deleted) r.deleted = true;
    if (e.date) r.date = e.date;
    if (typeof e.desc === 'string') r.desc = e.desc;
    if (typeof e.type === 'string') r.type = e.type;
    if (typeof e.value === 'number') r.value = e.value;
    if (e.balance === null || typeof e.balance === 'number') r.balance = e.balance;
  }
  for (const a of added) {
    const row = { id: a.id, page: 0, line: 0, date: a.date, desc: a.desc || '', descLines: [a.desc || ''], type: a.type || '', value: a.value || 0, balance: typeof a.balance === 'number' ? a.balance : null, signSure: true, check: { status: 'unchecked' }, edited: true, added: true };
    let at = all.length;
    if (a.after) {
      const k = all.findIndex(function (r) { return r.id === a.after; });
      if (k >= 0) at = k + 1;
    } else if (a.after === null) at = all.findIndex(function (r) { return !r.special; });
    if (at < 0) at = all.length;
    row.page = all[Math.max(0, at - 1)] ? all[Math.max(0, at - 1)].page : 1;
    all.splice(at, 0, row);
    changed++;
  }
  out.allRows = all;
  out.rows = all.filter(function (r) { return !r.special && !r.deleted; });
  out.editCount = changed;
  CF.reconcile(out);
  out.rows = all.filter(function (r) { return !r.special && !r.deleted; });
  return out;
};

/* ---- remembered layouts ------------------------------------------------
   Columns set by hand for one statement are kept under the bank's name, so
   next month's statement from the same bank is read the same way. */

CF.issuerKey = function (st) {
  const a = (st && st.account) || {};
  const name = (a.issuer || '').toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9\u00c0-\u024f]+/g, ' ').trim();
  return name || (a.key || '').toLowerCase();
};

/* Reads a statement, then again with a remembered layout for its bank if
   there is one. layouts: { issuerKey: { issuer, columns, saved } } */
CF.readWithLayouts = function (bytes, name, opts, layouts) {
  opts = opts || {};
  const st = CF.readStatement(bytes, name, opts);
  if (opts.columns || !layouts || st.problem === 'password' || st.problem === 'wrong-password' || st.problem === 'picture') return st;
  const key = CF.issuerKey(st);
  const lay = key && Object.prototype.hasOwnProperty.call(layouts, key) ? layouts[key] : null;
  if (!lay || !Array.isArray(lay.columns) || !lay.columns.length) return st;
  const again = CF.readStatement(bytes, name, Object.assign({}, opts, { columns: { all: lay.columns } }));
  if (again.problem && !st.problem) return st;
  again.layoutFrom = key;
  again.notes.unshift('Read with the columns you set for ' + (lay.issuer || st.account.issuer || 'this bank') + (lay.saved ? ' on ' + CF.niceDate(lay.saved) : '') + '.');
  return again;
};

/* Puts statements together. Returns { accounts, rows, statements }. */
CF.makeBook = function (statements, edits) {
  const good = [];
  const problems = [];
  for (const st0 of statements) {
    if (st0.problem) { problems.push(st0); continue; }
    good.push(CF.applyEdits(st0, edits));
  }
  // downloads with no account details join the account they belong to:
  // the same card ending, or payments that are also on its statements
  const keyed = good.filter(function (st) { return st.account.key && !st.source; });
  const byStart = good.filter(function (st) { return st.source; }).sort(function (a, b) {
    const sa = a.period ? a.period.start : '', sb = b.period ? b.period.start : '';
    return sa < sb ? -1 : sa > sb ? 1 : 0;
  });
  for (const st of byStart) {
    if (st.account.key && keyed.some(function (k) { return k.account.key === st.account.key; })) { keyed.push(st); continue; }
    let target = null, why = '';
    if (st.account.cardEnding) {
      target = keyed.find(function (k) { return k.account.kind === 'card' && k.account.cardEnding === st.account.cardEnding; });
      if (target) why = 'the same card ending, ' + st.account.cardEnding;
    }
    const chosen = edits && edits.joins ? edits.joins[st.id] : null;
    if (chosen) {
      target = keyed.find(function (k) { return k.account.key === chosen; });
      if (target) why = 'you chose it';
    }
    if (!target) {
      // carrying straight on: it opens at the balance another statement
      // closed at, within a few days of that statement ending
      for (const k of keyed) {
        if (k.closing === null || k.closing === undefined || st.opening === null || st.opening === undefined || !k.period || !st.period) continue;
        const after = CF.dayNumber(st.period.start) - CF.dayNumber(k.period.end);
        if (k.closing === st.opening && after >= 0 && after <= 10 && (!target || k.period.end > target.period.end)) {
          target = k;
          why = 'it opens at ' + CF.money(Math.abs(st.opening)) + ', the balance ' + k.fileName + ' closed at';
        }
      }
    }
    if (!target) {
      let best = 0;
      for (const k of keyed) {
        const have = new Map();
        for (const r of k.rows) { const kk = r.date + '|' + r.value; have.set(kk, (have.get(kk) || 0) + 1); }
        let hits = 0;
        for (const r of st.rows) { const kk = r.date + '|' + r.value; if (have.get(kk)) { hits++; have.set(kk, have.get(kk) - 1); } }
        if (hits >= Math.min(3, st.rows.length) && hits > best) { best = hits; target = k; why = hits + ' of its payments are also on ' + k.fileName; }
      }
    }
    if (target) {
      const keep = st.account;
      st.account = Object.assign({}, target.account, { currency: keep.currency || target.account.currency });
      st.notes.push('Joined to ' + (target.account.issuer || 'the account') + (target.account.label ? ' ' + target.account.label : '') + ': ' + why + '.');
      keyed.push(st);
    } else if (!st.account.key) {
      st.account.key = 'download ' + st.fileName;
      st.account.issuer = st.account.issuer || 'Bank download';
      st.unjoined = true;
      if (keyed.length) st.notes.push('This download names no account and shares no payments or balance with the statements here, so it is kept as an account of its own. If it belongs to one of them, choose that account on sheet 2.');
    }
  }
  const byKey = new Map();
  for (const st of good) {
    const k = st.account.key || st.fileName;
    if (!byKey.has(k)) byKey.set(k, []);
    byKey.get(k).push(st);
  }
  const accounts = [];
  for (const [key, list] of byKey) {
    list.sort(function (a, b) {
      const sa = a.period ? a.period.start || a.period.end : '', sb = b.period ? b.period.start || b.period.end : '';
      return sa < sb ? -1 : sa > sb ? 1 : a.fileName < b.fileName ? -1 : 1;
    });
    const chain = [];
    // a payment on two overlapping statements (or a statement and a
    // download) is kept once: same date and amount, and the same balance
    // where both show one
    const pool = new Map();
    for (let i = 0; i < list.length; i++) {
      const st = list[i];
      for (const r of st.rows) {
        r.dup = false;
        const k = r.date + '|' + r.value;
        const cands = pool.get(k) || [];
        const hit = cands.find(function (c) {
          return !c.used && c.st !== st && c.st.period && st.period && c.st.period.end >= (st.period.start || st.period.end) &&
            (c.row.balance === null || c.row.balance === undefined || r.balance === null || r.balance === undefined || c.row.balance === r.balance);
        });
        if (hit) { hit.used = true; r.dup = true; r.dupOf = hit.st.fileName; }
        else { cands.push({ st, row: r, used: false }); pool.set(k, cands); }
      }
      if (i === 0) continue;
      const a = list[i - 1];
      const link = { from: a.id, to: st.id, fromName: a.fileName, toName: st.fileName };
      if (a.period && st.period && a.period.end && st.period.start) {
        const gap = CF.dayNumber(st.period.start) - CF.dayNumber(a.period.end) - 1;
        link.gapDays = gap;
        if (gap > 0) link.gap = { start: CF.fromDayNumber(CF.dayNumber(a.period.end) + 1), end: CF.fromDayNumber(CF.dayNumber(st.period.start) - 1) };
        if (gap < 0) link.overlapDays = -gap;
      }
      let opening = st.opening;
      if (link.overlapDays) {
        // overlapping: compare the balance each shows at the end of the earlier one
        opening = null;
        for (const r of st.rows) if (r.date <= a.period.end && r.balance !== null && r.balance !== undefined) opening = r.balance;
        link.atEndOfEarlier = true;
      }
      if (a.closing !== null && a.closing !== undefined && opening !== null && opening !== undefined) {
        link.closing = a.closing;
        link.opening = opening;
        link.ok = a.closing === opening;
        link.diff = opening - a.closing;
      }
      chain.push(link);
    }
    const rows = [];
    for (const st of list) for (const r of st.rows) rows.push(Object.assign({}, r, { statement: st.id, fileName: st.fileName, account: key }));
    const first = list.find(function (x) { return !x.source; }) || list[0];
    accounts.push({
      key, issuer: first.account.issuer, label: first.account.label, kind: first.account.kind, statements: list, chain, rows,
      start: list[0].period ? list[0].period.start : null, end: list[list.length - 1].period ? list[list.length - 1].period.end : null,
      dups: rows.filter(function (r) { return r.dup; }).length
    });
  }
  // accounts stay in the order their statements were fed in
  const firstSeen = function (a) { return Math.min.apply(null, a.statements.map(function (s) { return good.indexOf(s); })); };
  accounts.sort(function (a, b) { return firstSeen(a) - firstSeen(b); });
  const counts = { statements: good.length, rows: 0, ok: 0, bad: 0, fixed: 0, unchecked: 0, dups: 0 };
  for (const a of accounts) {
    for (const r of a.rows) {
      if (r.dup) { counts.dups++; continue; }
      counts.rows++;
      if (r.check.status === 'ok') counts.ok++;
      else if (r.check.status === 'mismatch') counts.bad++;
      else if (r.check.status === 'fixed') counts.fixed++;
      else counts.unchecked++;
    }
  }
  const gaps = [], breaks = [];
  for (const a of accounts) for (const l of a.chain) {
    // no statement for a few days, but the balance carries straight across:
    // nothing moved then, so it is not something to look at
    if (l.gap && l.ok === true) l.quiet = true;
    if (l.gap && !l.quiet) gaps.push(Object.assign({ account: a.key }, l));
    if (l.ok === false) breaks.push(Object.assign({ account: a.key }, l));
  }
  // statements whose own totals or rows disagree, or that are incomplete
  counts.statementsToLook = good.filter(function (s) { return s.verdict === 'mismatch' || s.verdict === 'incomplete'; }).length;
  return { accounts, problems, statements: good, counts, gaps, breaks };
};

/* The rows to take away, in date order. opts: { accounts: [keys] or null,
   from, to (ISO dates), keepDuplicates }. */
CF.exportRows = function (book, opts) {
  opts = opts || {};
  const out = [];
  for (const a of book.accounts) {
    if (opts.accounts && opts.accounts.indexOf(a.key) < 0) continue;
    a.rows.forEach(function (r, i) {
      if (r.dup && !opts.keepDuplicates) return;
      if (opts.from && r.date && r.date < opts.from) return;
      if (opts.to && r.date && r.date > opts.to) return;
      out.push(Object.assign({ order: i, accountLabel: a.label || a.issuer, issuer: a.issuer, kind: a.kind }, r));
    });
  }
  out.sort(function (p, q) { return p.account === q.account ? (p.date < q.date ? -1 : p.date > q.date ? 1 : p.order - q.order) : p.account < q.account ? -1 : 1; });
  return out;
};

/* The closing balance of an account at the end of an export, when the
   export runs to the end of its last statement: { balance, date } or null. */
CF.ledgerFor = function (account, to) {
  const last = account.statements[account.statements.length - 1];
  if (!last || last.closing === null || last.closing === undefined || !last.period || !last.period.end) return null;
  if (to && to < last.period.end) return null;
  return { balance: last.closing, date: last.period.end };
};

/* UK tax years and calendar years that the rows touch. */
CF.periodChoices = function (book) {
  let lo = null, hi = null;
  for (const a of book.accounts) for (const r of a.rows) {
    if (!r.date) continue;
    if (!lo || r.date < lo) lo = r.date;
    if (!hi || r.date > hi) hi = r.date;
  }
  const out = [{ id: 'all', label: 'Everything', from: null, to: null }];
  if (!lo) return out;
  const y0 = +lo.slice(0, 4), y1 = +hi.slice(0, 4);
  for (let y = y0 - 1; y <= y1; y++) {
    const from = y + '-04-06', to = (y + 1) + '-04-05';
    if (to < lo || from > hi) continue;
    out.push({ id: 'tax' + y, label: 'Tax year ' + y + ' to ' + String(y + 1).slice(2) + ' (6 Apr ' + y + ' to 5 Apr ' + (y + 1) + ')', from, to });
  }
  for (let y = y0; y <= y1; y++) out.push({ id: 'cal' + y, label: 'Calendar year ' + y, from: y + '-01-01', to: y + '-12-31' });
  return out;
};
