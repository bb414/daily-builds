/* ---------------------------------------------------------------------------
   Bank exports: the CSV, OFX and QIF files online banking offers for recent
   months. They are read into the same shape as a PDF statement so they can be
   joined on to the PDFs of earlier months, checked against their balances
   where they have them, and saved together. Newest-first downloads are turned
   round, columns are found by their headings, and text in old Windows code
   pages or UTF-16 is read as well as UTF-8.
--------------------------------------------------------------------------- */

CF.decodeText = function (bytes) {
  if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) {
    let s = '';
    for (let i = 2; i + 1 < bytes.length; i += 2) s += String.fromCharCode(bytes[i] | (bytes[i + 1] << 8));
    return s;
  }
  if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) return CF.utf16beDecode(bytes, 2);
  let start = 0;
  if (bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) start = 3;
  const body = bytes.subarray(start);
  const u = CF.utf8Decode(body);
  if (u.indexOf('\ufffd') < 0) return u;
  let s = '';
  for (let i = 0; i < body.length; i++) s += String.fromCodePoint(CF.ENCODINGS.WinAnsiEncoding[body[i]]);
  return s;
};

/* Splits delimited text into rows of cells, honouring quotes. */
CF.parseDelimited = function (text) {
  const firstLines = text.split(/\r?\n/).filter(function (l) { return l.trim(); }).slice(0, 12);
  let delim = ',';
  let best = -1;
  for (const d of [',', ';', '\t', '|']) {
    const counts = firstLines.map(function (l) { return l.split(d).length - 1; });
    const common = counts.filter(function (c) { return c > 0 && c === counts[counts.length - 1]; }).length;
    const score = common * 10 + Math.max.apply(null, counts.concat([0]));
    if (counts.some(function (c) { return c > 0; }) && score > best) { best = score; delim = d; }
  }
  const rows = [];
  let row = [], cell = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; }
      else cell += c;
    } else if (c === '"' && cell.trim() === '') { q = true; cell = ''; }
    else if (c === delim) { row.push(cell); cell = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); cell = '';
      if (row.some(function (x) { return x.trim() !== ''; })) rows.push(row);
      row = [];
    } else cell += c;
  }
  row.push(cell);
  if (row.some(function (x) { return x.trim() !== ''; })) rows.push(row);
  return { rows, delim };
};

const DATA_ROLES = [
  ['date', /^(transaction |trans |booking |posting |posted |completed |value |effective |started )?date( posted| of transaction)?$|^datum|^dátum|^buchungstag$|^(date|time) ?(and|&) ?time$/],
  ['type', /^(transaction |trans )?type$|^typ$/],
  ['account', /^account( number| no\.?)?$|^číslo účtu$/],
  ['sortcode', /^sort ?code$/],
  ['currency', /^currency$|^měna$/],
  ['out', /^(debit|debits|debit amount|paid out|money out|out|outflow|withdrawals?|amount out|spent)$/],
  ['in', /^(credit|credits|credit amount|paid in|money in|in|inflow|deposits?|amount in|received)$/],
  ['amount', /^(amount|value|transaction amount|amount \(?gbp\)?|amount gbp|částka|betrag)$/],
  ['balance', /^(running )?balance( after)?$|^balance (gbp|\(gbp\))$|^zůstatek$|^saldo$/],
  ['desc', /^(transaction )?(description|details|narrative|payee|name|merchant|memo|reference|counter ?party|particulars|notes|category|popis|buchungstext|verwendungszweck)$/]
];

function dataRole(text) {
  const t = String(text || '').toLowerCase().replace(/[\u00a3*:]/g, ' ').replace(/\s+/g, ' ').trim();
  if (!t) return null;
  for (const [role, re] of DATA_ROLES) if (re.test(t)) return role;
  return null;
}

/* A number from a spreadsheet cell: 1234.56, -12, 12.5, (3.00), 1,234.56 CR. */
CF.cellAmount = function (text, style) {
  let s = String(text || '').trim().replace(/[\u00a3$\u20ac]|\b(GBP|EUR|USD|CZK)\b/g, '').trim();
  if (!s) return null;
  let neg = false, mark = '';
  const m = /\s*(CR|DR|D|OD)\.?$/i.exec(s);
  if (m) { mark = m[1].toUpperCase() === 'CR' ? 'CR' : 'DR'; s = s.slice(0, m.index).trim(); }
  if (/^\(.*\)$/.test(s)) { neg = true; s = s.slice(1, -1).trim(); }
  if (/^[-\u2212\u2013]/.test(s)) { neg = true; s = s.slice(1).trim(); }
  if (/[-\u2212]$/.test(s)) { neg = true; s = s.slice(0, -1).trim(); }
  if (/^\+/.test(s)) s = s.slice(1);
  // a point or comma followed by one or two digits at the end is the decimal
  // mark, whichever the file uses; any other point, comma or space groups
  // thousands (so 1,234.56, 1.234,56, 1 234,56 and 12.5 all read rightly)
  const dm = /^([\d.,\s\u00a0\u202f']*?)[.,](\d{1,2})$/.exec(s);
  const whole = (dm ? dm[1] : s).replace(/[.,\s\u00a0\u202f']/g, '');
  if (!/^\d+$/.test(whole)) return null;
  const pence = parseInt(whole, 10) * 100 + (dm ? parseInt((dm[2] + '0').slice(0, 2), 10) : 0);
  return { pence, neg, mark };
};

function dataStatement(name, bytes, source) {
  const id = CF.fileKey(bytes);
  return { id, fileName: name, source, problem: null, message: '', notes: [], pages: [], layout: [], rows: [], allRows: [], account: {}, period: null, summary: {}, checks: null, verdict: 'unread', size: bytes.length };
}

function finishData(st, rows, opts) {
  opts = opts || {};
  if (!rows.length) {
    st.problem = 'no-rows';
    st.message = 'No payments were found in this file.';
    st.verdict = 'problem';
    return st;
  }
  // newest-first downloads are turned round so the balance runs forwards
  const first = rows[0].date, last = rows[rows.length - 1].date;
  if (first && last && first > last) {
    rows.reverse();
    st.notes.push('The download lists the newest payment first, so it was turned round to run oldest first.');
  }
  rows.forEach(function (r, i) {
    r.id = st.id + '-r' + (opts.keepOrder ? r.n : i + 1);
    r.check = { status: 'unchecked' };
    r.edited = false;
  });
  const ds = rows.map(function (r) { return r.date; }).filter(Boolean).sort();
  st.period = ds.length ? { start: ds[0], end: ds[ds.length - 1], how: 'rows' } : null;
  st.allRows = rows;
  st.rows = rows.filter(function (r) { return !r.special; });
  CF.reconcile(st);
  if (!st.checks.checkpoints && st.verdict === 'unchecked') {
    st.notes.push('This file has no running balance, so its payments cannot be checked one by one here. Where it overlaps a PDF statement of the same account, its payments are matched against that.');
  }
  return st;
}

CF.readCsv = function (bytes, name) {
  const st = dataStatement(name, bytes, 'csv');
  const text = CF.decodeText(bytes);
  const table = CF.parseDelimited(text).rows;
  let headAt = -1, roles = null;
  for (let i = 0; i < Math.min(table.length, 20); i++) {
    const rs = table[i].map(dataRole);
    const have = function (r) { return rs.indexOf(r) >= 0; };
    if (have('date') && (have('amount') || have('out') || have('in'))) { headAt = i; roles = rs; break; }
  }
  if (headAt < 0) {
    st.problem = 'no-table';
    st.message = 'This spreadsheet has no heading row naming a date and an amount, so its columns could not be found. Check it is a download of transactions.';
    st.verdict = 'problem';
    return st;
  }
  const header = table[headAt];
  const used = header.map(function (h, i) { return roles[i] ? h.trim() + ' \u2192 ' + ROLE_WORDS[roles[i]] : null; }).filter(Boolean);
  st.layout = [{ n: 0, how: 'headings', columns: null, header: null, mapping: used }];
  const body = table.slice(headAt + 1);
  const cells = function (row, role) { const out = []; roles.forEach(function (r, i) { if (r === role && row[i] !== undefined && String(row[i]).trim()) out.push(String(row[i]).trim()); }); return out; };
  const allAmounts = [];
  for (const row of body) for (const role of ['amount', 'out', 'in', 'balance']) for (const c of cells(row, role)) allAmounts.push(c);
  const style = CF.decimalStyle(allAmounts.map(function (a) { return /[.,]\d{2}$/.test(a) ? a : a + '.00'; }));
  const dateTexts = [];
  for (const row of body) for (const c of cells(row, 'date')) dateTexts.push(c.split(/[ T]/)[0]);
  const order = CF.dateOrder(dateTexts);
  const rows = [];
  let skipped = 0;
  body.forEach(function (row, k) {
    const dt = (cells(row, 'date')[0] || '').split(/[ T]/)[0];
    const d = CF.parseDate(dt, order);
    if (!d || d.y === null || !CF.validDate(d.y, d.m, d.d)) { skipped++; return; }
    let value = null;
    const a = cells(row, 'amount')[0], o = cells(row, 'out')[0], n = cells(row, 'in')[0];
    if (a !== undefined) {
      const v = CF.cellAmount(a, style);
      if (v) value = v.mark === 'DR' || v.neg ? -v.pence : v.pence;
    }
    if (value === null && (o !== undefined || n !== undefined)) {
      const vo = o !== undefined ? CF.cellAmount(o, style) : null, vi = n !== undefined ? CF.cellAmount(n, style) : null;
      if (vo || vi) value = (vi ? (vi.neg ? -vi.pence : vi.pence) : 0) - (vo ? vo.pence : 0);
    }
    if (value === null) { skipped++; return; }
    const b = cells(row, 'balance')[0];
    const bv = b !== undefined ? CF.cellAmount(b, style) : null;
    const desc = cells(row, 'desc');
    rows.push({
      n: k + 1, page: 0, line: headAt + k + 2, date: CF.iso(d.y, d.m, d.d), type: (cells(row, 'type')[0] || '').trim(),
      desc: desc.join(' ').replace(/\s+/g, ' ').trim(), descLines: desc.length ? desc : [''], value, signSure: true,
      balance: bv ? (bv.neg || bv.mark === 'DR' ? -bv.pence : bv.pence) : null
    });
  });
  const acct = cells(body[0] || [], 'account')[0], sort = cells(body[0] || [], 'sortcode')[0];
  const cur = cells(body[0] || [], 'currency')[0];
  st.account = { kind: 'current' };
  if (acct) {
    const num = acct.replace(/[^0-9]/g, '');
    const sc = sort ? sort.replace(/[^0-9]/g, '') : '';
    if (sc.length === 6 && num.length >= 6) {
      st.account.sortCode = sc.slice(0, 2) + '-' + sc.slice(2, 4) + '-' + sc.slice(4, 6);
      st.account.number = num;
      st.account.key = st.account.sortCode + ' ' + num;
      st.account.label = st.account.sortCode + ' \u2026' + num.slice(-4);
    } else if (num.length >= 4) {
      st.account.other = acct.trim();
      st.account.label = acct.trim();
    }
  }
  st.currency = cur && /^[A-Z]{3}$/.test(cur.trim().toUpperCase()) ? cur.trim().toUpperCase() : 'GBP';
  st.account.currency = st.currency;
  st.notes.push('A bank download read by its headings: ' + used.join(', ') + '.');
  if (skipped) st.notes.push(skipped + ' line' + (skipped === 1 ? ' was' : 's were') + ' left out because ' + (skipped === 1 ? 'it has' : 'they have') + ' no date or amount (totals, notes or pending payments).');
  return finishData(st, rows);
};

const ROLE_WORDS = { date: 'date', type: 'type', account: 'account', sortcode: 'sort code', currency: 'currency', out: 'paid out', in: 'paid in', amount: 'amount', balance: 'balance', desc: 'details' };

function ofxTag(block, tag) {
  const m = new RegExp('<' + tag + '>([^<\\r\\n]*)', 'i').exec(block);
  return m ? m[1].trim().replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>') : null;
}

CF.readOfx = function (bytes, name) {
  const st = dataStatement(name, bytes, 'ofx');
  const text = CF.decodeText(bytes);
  const blocks = text.split(/<STMTTRN>/i).slice(1);
  const card = /<CCACCTFROM>/i.test(text);
  const rows = [];
  blocks.forEach(function (b0, k) {
    const b = b0.split(/<\/STMTTRN>/i)[0];
    const dp = ofxTag(b, 'DTPOSTED') || '';
    const amt = ofxTag(b, 'TRNAMT');
    if (!/^\d{8}/.test(dp) || amt === null) return;
    const v = CF.cellAmount(amt, /\d,\d{1,2}$/.test(amt) ? 'eu' : 'uk');
    if (!v) return;
    const nm = ofxTag(b, 'NAME') || '', memo = ofxTag(b, 'MEMO') || '';
    rows.push({ n: k + 1, page: 0, line: k + 1, date: dp.slice(0, 4) + '-' + dp.slice(4, 6) + '-' + dp.slice(6, 8), type: '', desc: [nm, memo].filter(Boolean).join(' '), descLines: [nm, memo].filter(Boolean), value: v.neg ? -v.pence : v.pence, signSure: true, balance: null, fitid: ofxTag(b, 'FITID') });
  });
  const acctId = ofxTag(text, 'ACCTID') || '';
  const bankId = ofxTag(text, 'BANKID') || '';
  st.account = { kind: card ? 'card' : /SAVINGS/i.test(ofxTag(text, 'ACCTTYPE') || '') ? 'savings' : 'current' };
  const digits = acctId.replace(/[^0-9]/g, '');
  if (card && digits.length >= 4) { st.account.cardEnding = digits.slice(-4); st.account.label = 'card ending ' + digits.slice(-4); }
  else if (bankId.replace(/[^0-9]/g, '').length === 6 && digits.length >= 6) {
    const sc = bankId.replace(/[^0-9]/g, '');
    st.account.sortCode = sc.slice(0, 2) + '-' + sc.slice(2, 4) + '-' + sc.slice(4, 6);
    st.account.number = digits;
    st.account.key = st.account.sortCode + ' ' + digits;
    st.account.label = st.account.sortCode + ' \u2026' + digits.slice(-4);
  } else if (acctId) { st.account.other = acctId; st.account.label = acctId; }
  st.currency = (ofxTag(text, 'CURDEF') || 'GBP').toUpperCase();
  st.account.currency = st.currency;
  // the ledger balance at the end checks the whole file once the opening is known
  const bal = ofxTag(text, 'BALAMT');
  const bv = bal !== null ? CF.cellAmount(bal, 'uk') : null;
  if (bv) st.endBalance = bv.neg ? -bv.pence : bv.pence;
  st.notes.push('An OFX download from online banking' + (card ? ' for a card' : '') + '.');
  finishData(st, rows);
  const ds = ofxTag(text, 'DTSTART'), de = ofxTag(text, 'DTEND');
  if (st.period && ds && de && /^\d{8}/.test(ds) && /^\d{8}/.test(de)) {
    st.period = { start: ds.slice(0, 4) + '-' + ds.slice(4, 6) + '-' + ds.slice(6, 8), end: de.slice(0, 4) + '-' + de.slice(4, 6) + '-' + de.slice(6, 8), how: 'download' };
  }
  if (st.endBalance !== undefined && st.rows.length) st.notes.push('The file gives only the balance at the end, so the balance at the start was worked back from it; joined to the statement before, that is checked too.');
  return st;
};

CF.readQif = function (bytes, name) {
  const st = dataStatement(name, bytes, 'qif');
  const text = CF.decodeText(bytes);
  const recs = [];
  let cur = {};
  let type = 'Bank';
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.replace(/\s+$/, '');
    if (!line) continue;
    if (line[0] === '!') { const m = /^!Type:(\w+)/i.exec(line); if (m) type = m[1]; continue; }
    if (line === '^') { if (cur.D || cur.T) recs.push(cur); cur = {}; continue; }
    const k = line[0], v = line.slice(1).trim();
    if (k === 'D' || k === 'T' || k === 'U' || k === 'P' || k === 'M' || k === 'N') { if (!(k in cur)) cur[k] = v; }
  }
  if (cur.D || cur.T) recs.push(cur);
  const dates = recs.map(function (r) { return (r.D || '').replace(/'/g, '/').replace(/\s/g, ''); });
  const order = CF.dateOrder(dates);
  const rows = [];
  recs.forEach(function (r, k) {
    const d = CF.parseDate(dates[k], order);
    const v = CF.cellAmount(r.T || r.U || '', 'uk');
    if (!d || d.y === null || !v || !CF.validDate(d.y, d.m, d.d)) return;
    rows.push({ n: k + 1, page: 0, line: k + 1, date: CF.iso(d.y, d.m, d.d), type: r.N && /^[A-Z]{2,4}$/.test(r.N) ? r.N : '', desc: [r.P, r.M].filter(Boolean).join(' '), descLines: [r.P || '', r.M || ''].filter(Boolean), value: v.neg ? -v.pence : v.pence, signSure: true, balance: null });
  });
  st.account = { kind: /ccard/i.test(type) ? 'card' : 'current' };
  st.currency = 'GBP';
  st.account.currency = 'GBP';
  st.notes.push('A QIF download' + (order === 'mdy' ? ', with dates written month first' : '') + '.');
  return finishData(st, rows);
};

/* Reads any of the three kinds of download by looking at what is inside. */
CF.readData = function (bytes, name) {
  const head = CF.decodeText(bytes.subarray(0, Math.min(bytes.length, 2000)));
  try {
    if (/OFXHEADER|<OFX>/i.test(head)) return CF.readOfx(bytes, name);
    if (/^\s*!(Type|Account|Option)/i.test(head)) return CF.readQif(bytes, name);
    return CF.readCsv(bytes, name);
  } catch (e) {
    const st = dataStatement(name, bytes, 'csv');
    st.problem = 'damaged';
    st.message = 'This download could not be read. Check it opens in a spreadsheet.';
    st.verdict = 'problem';
    return st;
  }
};
