/* ---------------------------------------------------------------------------
   One statement, start to finish: open the file, read the rows, give each row
   a full date and a signed amount, then check every row against the balance
   the bank printed beside it and the statement against its own summary box.
   When a balance disagrees by exactly twice one row's amount, that row was
   read the wrong way round and is turned back, and the row says so.
--------------------------------------------------------------------------- */

CF.fileKey = function (bytes) { return CF.hex8(CF.crc32(bytes)).slice(0, 6); };

function blankStatement(name, key) {
  return { id: key, fileName: name, problem: null, message: '', notes: [], pages: [], rows: [], account: {}, period: null, summary: {}, checks: null, verdict: 'unread' };
}

CF.readStatement = function (bytes, name, opts) {
  opts = opts || {};
  const key = CF.fileKey(bytes);
  const st = blankStatement(name, key);
  st.size = bytes.length;
  let doc;
  try {
    doc = CF.readPdf(bytes, opts.password || '', opts.onPage);
  } catch (e) {
    if (e instanceof CF.PdfError) {
      st.problem = e.code;
      st.message = e.message;
      st.verdict = 'problem';
      return st;
    }
    st.problem = 'damaged';
    st.message = 'The file could not be read: it may be damaged.';
    st.verdict = 'problem';
    return st;
  }
  st.locked = doc.locked;
  st.cutShort = doc.cutShort;
  st.notes = doc.notes.slice();
  st.pages = doc.pages.map(function (p) {
    return { n: p.n, width: p.width, height: p.height, rotate: p.rotate, kind: p.kind, complete: p.complete, unknownGlyphs: p.unknownGlyphs, lines: p.lines };
  });
  if (doc.locked) {
    st.notes.push(doc.locked.needed ? 'Opened with the password you gave.' : 'Locked against changes by the bank, but it opens without a password, so it was read as normal.');
  }
  const pictures = doc.pages.filter(function (p) { return p.kind === 'picture'; });
  if (pictures.length === doc.pages.length && doc.pages.length) {
    st.problem = 'picture';
    st.message = doc.pages.length === 1 ? 'This page is a picture of a statement with no words in it, so there is nothing to read.' : 'Every page is a picture of a statement with no words in it, so there is nothing to read.';
    st.verdict = 'problem';
    return st;
  }
  if (pictures.length) st.notes.push('Page' + (pictures.length > 1 ? 's ' : ' ') + pictures.map(function (p) { return p.n; }).join(', ') + (pictures.length > 1 ? ' are pictures' : ' is a picture') + ' with no words in, so nothing on ' + (pictures.length > 1 ? 'them' : 'it') + ' could be read.');
  if (doc.pages.some(function (p) { return p.kind === 'scan-text'; })) st.notes.push('This is a scan with a text layer added by the scanner, and that layer is what was read. Scanners sometimes misread letters, so the balance checks matter more than usual here.');
  if (doc.cutShort) st.notes.push('The file stops part way through, as a download that was cut short does. Everything before the break was read.');
  const missing = doc.pages.filter(function (p) { return !p.complete; });
  if (missing.length) st.notes.push('Page' + (missing.length > 1 ? 's ' : ' ') + missing.map(function (p) { return p.n; }).join(', ') + ' could only be read in part.');
  let printedPages = 0;
  for (const p of doc.pages) {
    for (const l of p.lines) {
      const m = /\bpage\s+(\d+)\s+of\s+(\d+)\b/i.exec(l.text);
      if (m && +m[2] < 500) printedPages = Math.max(printedPages, +m[2]);
    }
  }
  if (printedPages > doc.pages.length) {
    st.missingPages = printedPages - doc.pages.length;
    st.notes.push('The statement says it has ' + printedPages + ' pages but only ' + doc.pages.length + (doc.pages.length === 1 ? ' is' : ' are') + ' in the file.');
  }
  const fromFont = doc.pages.reduce(function (s, p) { return s + (p.fontFileGlyphs || 0); }, 0);
  if (fromFont > 20) st.notes.push('The file does not say which letter each shape in its font is (copying text out of it gives nonsense), so the letters were read from the font itself.');
  const unknown = doc.pages.reduce(function (s, p) { return s + p.unknownGlyphs; }, 0);
  if (unknown > 20) st.notes.push(unknown + ' letters could not be decoded because the file does not say which letters its font draws; they show as \ufffd.');

  try {
    return CF.readOpened(st, doc, opts, bytes);
  } catch (e) {
    st.problem = 'damaged';
    st.message = 'Something in this file stopped it being read. It may be damaged, or laid out in a way this cannot follow.';
    st.verdict = 'problem';
    st.rows = [];
    return st;
  }
};

/* The rest of reading, once the file is open and its pages are known. */
CF.readOpened = function (st, doc, opts, bytes) {
  const table = CF.readTable(doc, { columns: opts.columns, keepGuess: opts.keepGuess });
  st.style = table.style;
  st.dateOrder = table.order;
  st.layout = table.pages.map(function (p) { return { n: p.n, how: p.how, columns: p.columns, header: p.header, rows: p.rows }; });
  const text = doc.pages.map(function (p) { return p.lines.map(function (l) { return l.text; }).join('\n'); }).join('\n');
  st.account = CF.readAccount(doc);
  st.currency = CF.findCurrency(text);
  st.account.currency = st.currency;
  st.period = CF.findPeriod(text, table.order);
  st.summary = CF.readSummary(doc, st.period, table.style);
  const realRows = table.rows.filter(function (r) { return !r.special; });
  if (!realRows.length) {
    st.problem = table.pages.some(function (p) { return p.columns; }) ? 'no-rows' : 'no-table';
    st.message = st.problem === 'no-table'
      ? 'No table of payments was found: no line has both a date heading and a money heading, and no dates line up with amounts. If this is a statement, set the columns by hand on its page map.'
      : 'Headings were found but no rows of payments under them.';
    st.verdict = 'problem';
    return st;
  }
  CF.settleStatement(st, table.rows);
  // With no headings, which column is money in and which is money out is a
  // guess. If the balances disagree, try them the other way round and keep
  // whichever the balances agree with.
  const guessed = st.layout.filter(function (p) { return p.how === 'guessed' && p.columns && p.columns.some(function (c) { return c.role === 'out'; }) && p.columns.some(function (c) { return c.role === 'in'; }); });
  if (guessed.length && !opts.columns && (st.checks.bad || st.checks.fixed)) {
    const swap = {};
    for (const p of guessed) {
      swap[String(p.n)] = p.columns.map(function (c) { return { role: c.role === 'out' ? 'in' : c.role === 'in' ? 'out' : c.role, x0: c.x0, x1: c.x1 }; });
    }
    const other = CF.readStatement(bytes, st.fileName, Object.assign({}, opts, { columns: swap, password: opts.password, keepGuess: true }));
    const score = function (s) { return s.checks ? s.checks.bad * 2 + s.checks.fixed : Infinity; };
    if (!other.problem && score(other) < score(st)) {
      other.notes.push('This statement has no headings this tool knows, so its columns were worked out from how the figures line up. Money in is printed to the left of money out here; the balances confirm it.');
      return other;
    }
  }
  return st;
};

/* Dates, signs and checks for a statement's raw rows (also rerun after the
   person edits a row). */
CF.settleStatement = function (st, raw) {
  const kind = st.account.kind;
  let anchor = st.period ? st.period.end : null;
  if (!anchor) {
    for (const r of raw) if (r.date && r.date.y) anchor = anchor && anchor > CF.iso(r.date.y, r.date.m, r.date.d) ? anchor : CF.iso(r.date.y, r.date.m, r.date.d);
  }
  const amounts = raw.filter(function (r) { return r.amount; }).map(function (r) { return r.amount; });
  let convention = 'columns';
  if (amounts.length) {
    const neg = amounts.some(function (a) { return a.neg; });
    const cr = amounts.some(function (a) { return a.mark === 'CR'; });
    const dr = amounts.some(function (a) { return a.mark === 'DR'; });
    if (kind === 'card') convention = 'card';
    else if (neg) convention = 'signed';
    else if (cr && !dr) convention = 'cr-marked';
    else if (dr && !cr) convention = 'dr-marked';
    else if (cr && dr) convention = 'marked';
    else convention = 'balance';
  }
  st.convention = convention;
  const balOf = function (a) {
    if (!a) return null;
    let v = a.pence;
    if (kind === 'card') return a.mark === 'CR' || a.neg ? v : -v;
    if (a.neg || a.mark === 'DR') v = -v;
    return v;
  };
  let yearless = 0, carried = 0, joined = 0;
  const rows = [];
  let lastDate = null;
  let prevDayN = null;
  for (const r of raw) {
    let date = null;
    if (r.date) {
      const y = CF.placeYear(r.date, st.period, anchor);
      if (r.date.y === null) yearless++;
      if (y !== null && CF.validDate(y, r.date.m, r.date.d)) date = CF.iso(y, r.date.m, r.date.d);
    }
    if (!date) date = lastDate;
    if (date && prevDayN !== null && CF.dayNumber(date) < prevDayN - 200 && r.date && r.date.y === null) {
      date = CF.iso(+date.slice(0, 4) + 1, r.date.m, r.date.d);
    }
    lastDate = date;
    if (date) prevDayN = CF.dayNumber(date);
    if (r.special) {
      rows.push({ special: r.special, page: r.page, line: r.line, y: r.y, date, balance: balOf(r.balance), text: r.text });
      continue;
    }
    if (!r.dateShown) carried++;
    if (r.desc.length > 1) joined++;
    let value = 0;
    let signSure = true;
    if (r.out || r.in) {
      value = (r.in ? (r.in.neg ? -r.in.pence : r.in.pence) : 0) - (r.out ? r.out.pence : 0);
    } else if (r.amount) {
      const a = r.amount;
      if (convention === 'card') value = a.mark === 'CR' || a.neg ? a.pence : -a.pence;
      else if (a.mark === 'CR') value = a.pence;
      else if (a.mark === 'DR' || a.neg) value = -a.pence;
      else if (convention === 'cr-marked') value = -a.pence;
      else if (convention === 'dr-marked' || convention === 'signed') value = a.pence;
      else { value = a.pence; signSure = false; }
    }
    rows.push({
      id: st.id + '-' + r.page + '-' + r.line, page: r.page, line: r.line, y: r.y, date,
      posted: r.posted && r.posted.y !== undefined ? (function () {
        const y = CF.placeYear(r.posted, st.period, anchor);
        return y !== null && CF.validDate(y, r.posted.m, r.posted.d) ? CF.iso(y, r.posted.m, r.posted.d) : null;
      })() : null,
      type: (r.type || '').trim(), desc: r.desc.join(' ').replace(/\s+/g, ' ').trim(), descLines: r.desc.slice(),
      value, signSure, balance: balOf(r.balance), check: { status: 'unchecked' }, edited: false
    });
  }
  st.allRows = rows;
  st.rows = rows.filter(function (r) { return !r.special; });
  if (yearless) st.notes.push(st.period && st.period.how === 'range'
    ? 'Dates are printed without a year, so years come from the statement period (' + niceDate(st.period.start) + ' to ' + niceDate(st.period.end) + ').'
    : 'Dates are printed without a year, so years were worked out from the latest full date on the statement.');
  if (carried) st.notes.push('The bank prints each date once a day, so the date was carried down to the ' + carried + ' payment' + (carried === 1 ? '' : 's') + ' under it.');
  if (joined) st.notes.push(joined + ' payment' + (joined === 1 ? "'s details run" : "s' details run") + ' onto a second line; the lines were joined.');
  if (!st.period && st.rows.length) {
    const ds = st.rows.map(function (r) { return r.date; }).filter(Boolean).sort();
    if (ds.length) st.period = { start: ds[0], end: ds[ds.length - 1], how: 'rows' };
  } else if (st.period && !st.period.start && st.rows.length) {
    const ds = st.rows.map(function (r) { return r.date; }).filter(Boolean).sort();
    if (ds.length) st.period.start = ds[0] < st.period.end ? ds[0] : st.period.end;
  }
  CF.reconcile(st);
  return st;
};

function niceDate(iso) {
  if (!iso) return '';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return +m[3] + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][+m[2] - 1] + ' ' + m[1];
}
CF.niceDate = niceDate;

function summaryValue(st, key) {
  const s = st.summary[key];
  if (!s) return null;
  const a = s.amount;
  if (st.account.kind === 'card') {
    if (key === 'opening' || key === 'closing') return a.mark === 'CR' || a.neg ? a.pence : -a.pence;
    return a.pence;
  }
  if (key === 'opening' || key === 'closing') return a.neg || a.mark === 'DR' ? -a.pence : a.pence;
  return a.pence;
}
CF.summaryValue = summaryValue;

/* Walks the rows checking each printed balance. */
CF.reconcile = function (st) {
  const all = st.allRows.filter(function (r) { return !r.deleted; });
  let opening = null;
  const firstOpen = all.find(function (r) { return r.special === 'open' && r.balance !== null; });
  if (firstOpen && all.indexOf(firstOpen) <= 1) opening = firstOpen.balance;
  if (opening === null) opening = summaryValue(st, 'opening');
  if (opening === null) {
    const first = all.find(function (r) { return !r.special; });
    if (first && first.balance !== null && first.balance !== undefined) opening = first.balance - first.value;
  }
  if (opening === null && typeof st.endBalance === 'number') {
    // a download that gives only its final balance: work the opening back
    opening = st.endBalance;
    for (const r of all) if (!r.special) opening -= r.value;
  }
  st.opening = opening;
  let prev = opening;
  let seg = [];
  let fixed = 0, bad = 0, ok = 0, checkpoints = 0;
  const mismatches = [];
  for (const r of all) {
    if (!r.special) {
      r.check = { status: 'unchecked' };
      seg.push(r);
    }
    const bal = r.balance;
    if (bal === null || bal === undefined) continue;
    if (r.special === 'open' && all.indexOf(r) > 1 && prev !== null && !seg.length) {
      // brought forward at the top of a page: should equal what was carried
      if (bal !== prev) mismatches.push({ page: r.page, diff: bal - prev, text: 'The balance brought forward on page ' + r.page + ' does not match the page before.' });
      prev = bal;
      continue;
    }
    if (prev === null) {
      for (const s of seg) s.check = { status: 'unchecked', note: 'No balance before this row to check it against.' };
      prev = bal;
      seg = [];
      continue;
    }
    let sum = 0;
    for (const s of seg) sum += s.value;
    let diff = bal - (prev + sum);
    checkpoints++;
    if (diff !== 0 && seg.length) {
      const flip = seg.find(function (s) { return 2 * s.value === -diff && !s.edited; });
      if (flip && !st.noFix) {
        flip.value = -flip.value;
        flip.flipped = true;
        diff = 0;
        if (flip.signSure === false) {
          // the statement never said which way this went; the balance does
          flip.check = { status: 'ok', against: bal, note: flip.value < 0 ? 'The statement does not mark this as in or out; the balance went down, so it is money out.' : 'The statement does not mark this as in or out; the balance went up, so it is money in.' };
          ok++;
        } else {
          flip.check = { status: 'fixed', note: flip.value < 0 ? 'Read as money in, but the balance went down by this much, so it is money out.' : 'Read as money out, but the balance went up by this much, so it is money in.' };
          fixed++;
        }
      }
    }
    if (diff === 0) {
      for (const s of seg) { if (s.check.status !== 'fixed' && !s.flipped) { s.check = { status: 'ok', against: bal }; ok++; } }
    } else {
      for (const s of seg) { s.check = { status: 'mismatch', diff, note: mismatchNote(diff, seg) }; bad++; }
      mismatches.push({ page: r.page, diff, rows: seg.map(function (s) { return s.id; }), text: whereNote(seg, r) + mismatchNote(diff, seg) });
    }
    prev = bal;
    seg = [];
  }
  // rows after the last printed balance
  let tail = 0;
  for (const s of seg) tail += s.value;
  const closingPrinted = summaryValue(st, 'closing');
  const sumIn = st.rows.filter(function (r) { return !r.deleted && r.value > 0; }).reduce(function (a, r) { return a + r.value; }, 0);
  const sumOut = -st.rows.filter(function (r) { return !r.deleted && r.value < 0; }).reduce(function (a, r) { return a + r.value; }, 0);
  const totals = [];
  const noRowBalances = !st.rows.some(function (r) { return !r.deleted && r.balance !== null && r.balance !== undefined; });
  if (seg.length && prev !== null && closingPrinted !== null && noRowBalances && st.account.kind === 'card') {
    const diff = closingPrinted - (prev + tail);
    checkpoints++;
    for (const s of seg) s.check = diff === 0 ? { status: 'ok', against: closingPrinted, how: 'totals' } : { status: 'totals', how: 'totals' };
    if (diff === 0) ok += seg.length;
    else {
      const amt = CF.money(Math.abs(diff));
      mismatches.push({ page: seg[0].page, diff, rows: [], text: diff < 0
        ? 'The new balance owes ' + amt + ' more than these payments explain: a purchase of ' + amt + ' may be missing from the list, or one misread.'
        : 'The new balance owes ' + amt + ' less than these payments explain: a payment or refund of ' + amt + ' may be missing from the list, or one misread.' });
    }
  } else if (seg.length && prev !== null && closingPrinted !== null) {
    const diff = closingPrinted - (prev + tail);
    checkpoints++;
    for (const s of seg) {
      if (diff === 0) { s.check = { status: 'ok', against: closingPrinted, how: 'closing' }; ok++; }
      else { s.check = { status: 'mismatch', diff, note: mismatchNote(diff, seg) }; bad++; }
    }
    if (diff !== 0) mismatches.push({ page: seg[0].page, diff, rows: seg.map(function (s) { return s.id; }), text: whereNote(seg, seg[seg.length - 1]) + mismatchNote(diff, seg) });
  } else if (seg.length && !checkpoints) {
    for (const s of seg) s.check = { status: 'totals' };
  }
  const closing = prev === null ? null : prev + tail;
  st.closing = closingPrinted !== null ? closingPrinted : closing;
  const card = st.account.kind === 'card';
  const want = function (label, key, got) {
    const v = summaryValue(st, key);
    if (v === null) return;
    totals.push({ label, printed: v, worked: got, ok: v === got, key });
  };
  if (card) {
    want('Payments and credits', 'in', sumIn);
    const spend = summaryValue(st, 'out');
    if (spend !== null) {
      const extra = (summaryValue(st, 'interest') || 0) + (summaryValue(st, 'fees') || 0);
      totals.push({ label: 'New spending, interest and fees', printed: spend + extra, worked: sumOut, ok: spend + extra === sumOut, key: 'out' });
    }
  } else {
    want('Total paid in', 'in', sumIn);
    want('Total paid out', 'out', sumOut);
  }
  if (opening !== null && summaryValue(st, 'closing') !== null) {
    const worked = opening + sumIn - sumOut;
    totals.push({ label: card ? 'New balance' : 'Closing balance', printed: summaryValue(st, 'closing'), worked, ok: worked === summaryValue(st, 'closing'), key: 'closing' });
  }
  if (card && !checkpoints) {
    const allOk = totals.length && totals.every(function (t) { return t.ok; });
    // with no totals printed there is nothing to say either way
    for (const s of st.rows) if (s.check.status === 'totals' || s.check.status === 'unchecked') s.check = totals.length ? { status: allOk ? 'ok' : 'totals', how: 'totals' } : { status: 'unchecked' };
    if (allOk) ok = st.rows.length;
  }
  st.checks = { ok, bad, fixed, checkpoints, mismatches, totals, sumIn, sumOut, opening, closing: st.closing };
  const totalsOk = totals.every(function (t) { return t.ok; });
  st.checks.missing = null;
  if ((st.missingPages || st.cutShort) && !totalsOk && !bad) {
    const tin = totals.find(function (t) { return t.key === 'in'; }), tout = totals.find(function (t) { return t.key === 'out'; });
    st.checks.missing = { in: tin ? tin.printed - tin.worked : null, out: tout ? tout.printed - tout.worked : null };
  }
  if (!st.rows.length) st.verdict = 'problem';
  else if (st.checks.missing && !bad) st.verdict = 'incomplete';
  else if (bad || !totalsOk) st.verdict = 'mismatch';
  else if (!checkpoints && !totals.length) st.verdict = 'unchecked';
  else if (fixed) st.verdict = 'fixed';
  else st.verdict = 'agrees';
  return st;
};

/* Where a disagreement is, in words a person can find on the page. */
function whereNote(seg, at) {
  const r = seg.length ? seg[seg.length - 1] : at;
  if (!r) return '';
  const what = (r.desc || r.text || '').split(' ').slice(0, 4).join(' ');
  return 'At ' + (r.date ? niceDate(r.date) : 'the line') + (what ? ', ' + what : '') + ': ';
}

function mismatchNote(diff, seg) {
  const amt = CF.money(Math.abs(diff));
  if (!seg.length) return 'The balance moves by ' + amt + ' here with no payment printed to explain it.';
  if (seg.length === 1) return 'The balance is ' + amt + (diff > 0 ? ' higher' : ' lower') + ' than this row explains. A row may be missing above it, or the amount misread.';
  return 'The balance is ' + amt + (diff > 0 ? ' higher' : ' lower') + ' than these ' + seg.length + ' rows explain. A payment of ' + amt + ' may be missing or misread here.';
}
