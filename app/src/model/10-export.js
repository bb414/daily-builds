/* ---------------------------------------------------------------------------
   Taking the rows away: a spreadsheet CSV, the CSV layouts Xero, QuickBooks,
   FreeAgent and YNAB import, a real Excel workbook (dates as dates, money as
   numbers, with a sheet of checks), OFX and QIF for money apps, and a work
   file that reopens everything with the person's corrections.
--------------------------------------------------------------------------- */

CF.ukDate = function (iso) {
  if (!iso) return '';
  return iso.slice(8, 10) + '/' + iso.slice(5, 7) + '/' + iso.slice(0, 4);
};

function csvCell(v) {
  const s = v === null || v === undefined ? '' : String(v);
  return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

/* Keeps spreadsheet programs from treating a cell as a formula. */
function safeText(s) {
  s = String(s || '');
  return /^[=+\-@\t\r]/.test(s) ? "'" + s : s;
}

function plainMoney(p) { return p === null || p === undefined ? '' : CF.money(p, { plain: true }); }

const PRESETS = {
  plain: {
    label: 'Spreadsheet (CSV)', ext: 'csv', spreadsheet: true, note: 'Opens in Excel, Numbers, LibreOffice or Google Sheets. Money out and money in in separate columns, with the balance and where each row came from.',
    header: ['Date', 'Type', 'Description', 'Money out', 'Money in', 'Balance', 'Account', 'Statement', 'Page', 'Check'],
    row: function (r, o) {
      return [o.date(r.date), safeText(r.type), safeText(r.desc), r.value < 0 ? plainMoney(-r.value) : '', r.value > 0 ? plainMoney(r.value) : '',
        plainMoney(r.balance), safeText(r.accountLabel), safeText(r.fileName), r.added ? '' : r.page || '', checkWord(r)];
    }
  },
  signed: {
    label: 'One amount column (CSV)', ext: 'csv', spreadsheet: true, note: 'Money out as minus amounts, as most budgeting sheets and apps expect.',
    header: ['Date', 'Description', 'Amount', 'Balance', 'Account'],
    row: function (r, o) { return [o.date(r.date), safeText(r.desc), plainMoney(r.value), plainMoney(r.balance), safeText(r.accountLabel)]; }
  },
  xero: {
    label: 'Xero bank statement import', ext: 'csv', note: 'Xero\u2019s statement CSV: Date, Amount, Payee, Description, Reference, dates as dd/mm/yyyy. In Xero: Accounting, Bank accounts, Import a statement.',
    header: ['*Date', '*Amount', 'Payee', 'Description', 'Reference'],
    row: function (r) { const p = cleanPayee(r); return [CF.ukDate(r.date), plainMoney(r.value), p.payee, p.rest, r.type]; }
  },
  quickbooks: {
    label: 'QuickBooks Online (3 columns)', ext: 'csv', note: 'QuickBooks\u2019 three-column bank upload: Date, Description, Amount, dates as dd/mm/yyyy. In QuickBooks: Transactions, Bank transactions, Upload transactions.',
    header: ['Date', 'Description', 'Amount'],
    row: function (r) { return [CF.ukDate(r.date), r.desc, plainMoney(r.value)]; }
  },
  freeagent: {
    label: 'FreeAgent bank upload', ext: 'csv', note: 'FreeAgent wants exactly three columns and no heading row: date, amount, description (commas taken out of descriptions, as FreeAgent asks).',
    header: null,
    row: function (r) { return [CF.ukDate(r.date), plainMoney(r.value), r.desc.replace(/,/g, ' ').replace(/\s+/g, ' ')]; }
  },
  ynab: {
    label: 'YNAB file import', ext: 'csv', note: 'YNAB\u2019s import layout: Date, Payee, Memo, Outflow, Inflow.',
    header: ['Date', 'Payee', 'Memo', 'Outflow', 'Inflow'],
    row: function (r) { const p = cleanPayee(r); return [CF.ukDate(r.date), p.payee, p.rest, r.value < 0 ? plainMoney(-r.value) : '', r.value > 0 ? plainMoney(r.value) : '']; }
  }
};
CF.PRESETS = PRESETS;

function checkWord(r) {
  const s = r.check && r.check.status;
  const byTotals = r.check && r.check.how === 'totals';
  const how = s === 'ok' ? (byTotals ? 'agrees with statement totals' : 'agrees with balance') : s === 'fixed' ? 'sign corrected by balance' : s === 'mismatch' ? 'balance differs' : s === 'totals' && byTotals ? 'statement totals differ' : 'not checked';
  return r.added ? 'added by hand, ' + how : r.edited ? 'changed by hand, ' + how : how;
}

/* The payee is the first line of the details; the rest is a reference. */
function payeeOf(r) {
  const lines = r.descLines && r.descLines.length ? r.descLines : [r.desc];
  return { payee: lines[0] || r.desc, rest: lines.slice(1).join(' ') };
}

const TYPE_WORDS = /^(card payment|card purchase|debit card payment|contactless payment|direct debit|standing order|faster payment (to|from)|bank giro credit|cash withdrawal|transfer (to|from)|bill payment to)\s+/i;

/* For accounts apps: the payee without the bank's payment-type words in
   front, which go to the description instead. */
function cleanPayee(r) {
  const p = payeeOf(r);
  const m = TYPE_WORDS.exec(p.payee || '');
  if (!m || p.payee.length === m[0].length) return p;
  return { payee: p.payee.slice(m[0].length), rest: (m[1] + (p.rest ? ' ' + p.rest : '')) };
}

CF.toCsv = function (rows, preset, opts) {
  opts = opts || {};
  const P = PRESETS[preset] || PRESETS.plain;
  const o = { date: opts.isoDates ? function (d) { return d || ''; } : CF.ukDate };
  const lines = [];
  if (P.header) lines.push(P.header.map(csvCell).join(','));
  for (const r of rows) lines.push(P.row(r, o).map(csvCell).join(','));
  const body = lines.join('\r\n') + '\r\n';
  const bom = opts.bom === undefined ? !!P.spreadsheet : opts.bom;
  return (bom ? '\ufeff' : '') + body;
};

/* ---- Excel ------------------------------------------------------------- */

function xmlEsc(s) {
  return String(s === null || s === undefined ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; })
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, '').replace(/[\ud800-\udfff]/g, function (c, i, s) {
      const code = c.charCodeAt(0);
      const pair = code < 0xdc00 ? /[\udc00-\udfff]/.test(s[i + 1] || '') : /[\ud800-\udbff]/.test(s[i - 1] || '');
      return pair ? c : '\ufffd';
    });
}

function colName(i) {
  let s = '';
  i++;
  while (i) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); }
  return s;
}

function excelSerial(iso) { return CF.dayNumber(iso) + 25569; }

/* cells: { t: 's'|'n'|'d'|'m', v } ; styles: 0 normal, 1 date, 2 money, 3 heading */
function sheetXml(rows, widths, freeze) {
  const out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'];
  if (freeze) out.push('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>');
  out.push('<cols>' + widths.map(function (w, i) { return '<col min="' + (i + 1) + '" max="' + (i + 1) + '" width="' + w + '" customWidth="1"/>'; }).join('') + '</cols>');
  out.push('<sheetData>');
  rows.forEach(function (cells, ri) {
    const r = ri + 1;
    out.push('<row r="' + r + '">' + cells.map(function (c, ci) {
      const ref = colName(ci) + r;
      if (c === null || c === undefined || c.v === '' || c.v === null || c.v === undefined) return '';
      if (c.t === 'n') return '<c r="' + ref + '"><v>' + c.v + '</v></c>';
      if (c.t === 'm') return '<c r="' + ref + '" s="2"><v>' + (c.v / 100).toFixed(2) + '</v></c>';
      if (c.t === 'd') return '<c r="' + ref + '" s="1"><v>' + excelSerial(c.v) + '</v></c>';
      return '<c r="' + ref + '" t="inlineStr"' + (c.h ? ' s="3"' : '') + '><is><t xml:space="preserve">' + xmlEsc(c.v) + '</t></is></c>';
    }).join('') + '</row>');
  });
  out.push('</sheetData>');
  if (freeze && rows.length > 1) out.push('<autoFilter ref="A1:' + colName(rows[0].length - 1) + rows.length + '"/>');
  out.push('</worksheet>');
  return out.join('');
}

CF.toXlsx = function (rows, book, when) {
  const s = function (v, h) { return { t: 's', v, h }; };
  const head = ['Date', 'Type', 'Description', 'Money out', 'Money in', 'Amount', 'Balance', 'Account', 'Statement', 'Page', 'Check'].map(function (h) { return s(h, true); });
  const data = [head];
  for (const r of rows) {
    data.push([{ t: 'd', v: r.date }, s(r.type), s(r.desc), r.value < 0 ? { t: 'm', v: -r.value } : null, r.value > 0 ? { t: 'm', v: r.value } : null,
      { t: 'm', v: r.value }, r.balance === null || r.balance === undefined ? null : { t: 'm', v: r.balance }, s(r.accountLabel), s(r.fileName), r.page ? { t: 'n', v: r.page } : null, s(checkWord(r))]);
  }
  const checks = [['Statement', 'Account', 'From', 'To', 'Rows', 'Opening', 'Closing', 'Result'].map(function (h) { return s(h, true); })];
  if (book) {
    for (const a of book.accounts) for (const st of a.statements) {
      checks.push([s(st.fileName), s(a.label || a.issuer), st.period && st.period.start ? { t: 'd', v: st.period.start } : null, st.period && st.period.end ? { t: 'd', v: st.period.end } : null,
        { t: 'n', v: st.rows.length }, st.opening === null ? null : { t: 'm', v: st.opening }, st.closing === null ? null : { t: 'm', v: st.closing }, s(CF.verdictWords(st))]);
    }
    for (const p of book.problems) checks.push([s(p.fileName), null, null, null, { t: 'n', v: 0 }, null, null, s(p.message)]);
  }
  const files = [
    { name: '[Content_Types].xml', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>' },
    { name: '_rels/.rels', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>' },
    { name: 'xl/workbook.xml', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Transactions" sheetId="1" r:id="rId1"/><sheet name="Checks" sheetId="2" r:id="rId2"/></sheets><definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">Transactions!$A$1:$K$' + Math.max(1, data.length) + '</definedName></definedNames></workbook>' },
    { name: 'xl/_rels/workbook.xml.rels', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' },
    { name: 'xl/styles.xml', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="#,##0.00;[Red]-#,##0.00"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' },
    { name: 'xl/worksheets/sheet1.xml', data: sheetXml(data, [11, 7, 44, 12, 12, 12, 12, 18, 30, 6, 22], true) },
    { name: 'xl/worksheets/sheet2.xml', data: sheetXml(checks, [34, 18, 11, 11, 7, 12, 12, 60], true) }
  ];
  return CF.zip(files, when);
};

CF.verdictWords = function (st) {
  if (st.problem) return st.message;
  const n = st.rows.length;
  const rows = n + (n === 1 ? ' row' : ' rows');
  switch (st.verdict) {
    case 'agrees': return (st.rows.some(function (r) { return r.balance !== null && r.balance !== undefined; }) ? 'Every balance agrees' : 'Agrees with its own totals') + ' (' + rows + ')';
    case 'fixed': return 'Agrees after ' + st.checks.fixed + ' sign' + (st.checks.fixed === 1 ? '' : 's') + ' corrected (' + rows + ')';
    case 'mismatch': return st.checks.bad ? st.checks.bad + (st.checks.bad === 1 ? ' row disagrees' : ' rows disagree') + ' with the balance' : 'The rows do not add up to the statement\u2019s own totals';
    case 'incomplete': return 'Part of the statement is missing; what is here agrees';
    case 'unchecked': return 'No balances or totals to check against (' + rows + ')';
    default: return st.verdict;
  }
};

/* ---- OFX and QIF ------------------------------------------------------- */

function ofxText(s, n) {
  return xmlEsc(String(s || '').replace(/\s+/g, ' ').trim().slice(0, n || 255));
}

/* ledger: { balance, date } for the closing balance when no row shows one
   (card statements), as most importers expect a ledger balance. */
CF.toOfx = function (rows, account, when, ledger) {
  const card = account.kind === 'card';
  const d = function (iso) { return (iso || '').replace(/-/g, '') + '120000'; };
  const now = (when || '2026-01-01').replace(/-/g, '') + '120000';
  const dates = rows.map(function (r) { return r.date; }).filter(Boolean).sort();
  // plain ASCII files say so; anything else is saved as UTF-8 and the header says that
  const ascii = rows.every(function (r) { return /^[\x20-\x7e]*$/.test((r.desc || '') + (r.descLines || []).join('') + (r.id || '')); });
  const lines = ['OFXHEADER:100', 'DATA:OFXSGML', 'VERSION:102', 'SECURITY:NONE', ascii ? 'ENCODING:USASCII' : 'ENCODING:UTF-8', ascii ? 'CHARSET:1252' : 'CHARSET:NONE', 'COMPRESSION:NONE', 'OLDFILEUID:NONE', 'NEWFILEUID:NONE', '',
    '<OFX>', '<SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>' + now + '<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>'];
  const acctId = ofxText((account.number || account.cardEnding || account.other || account.key || 'ACCOUNT').replace(/\s+/g, ''), 22);
  lines.push(card ? '<CREDITCARDMSGSRSV1><CCSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><CCSTMTRS><CURDEF>' + (account.currency || 'GBP') + '<CCACCTFROM><ACCTID>' + acctId + '</CCACCTFROM>'
    : '<BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS><CURDEF>' + (account.currency || 'GBP') + '<BANKACCTFROM><BANKID>' + ofxText((account.sortCode || '000000').replace(/-/g, ''), 9) + '<ACCTID>' + acctId + '<ACCTTYPE>' + (account.kind === 'savings' ? 'SAVINGS' : 'CHECKING') + '</BANKACCTFROM>');
  lines.push('<BANKTRANLIST><DTSTART>' + d(dates[0]) + '<DTEND>' + d(dates[dates.length - 1]));
  const ids = CF.paymentIds(rows);
  rows.forEach(function (r, i) {
    const p = payeeOf(r);
    const name = String(p.payee || '').replace(/\s+/g, ' ').trim();
    const memo = name.length > 32 ? (name + (p.rest ? ' ' + p.rest : '')) : p.rest;
    lines.push('<STMTTRN><TRNTYPE>' + (r.value < 0 ? 'DEBIT' : 'CREDIT') + '<DTPOSTED>' + d(r.date) + '<TRNAMT>' + plainMoney(r.value) + '<FITID>' + ids[i] + '<NAME>' + ofxText(name, 32) + (memo ? '<MEMO>' + ofxText(memo, 255) : '') + '</STMTTRN>');
  });
  lines.push('</BANKTRANLIST>');
  const last = rows.slice().reverse().find(function (r) { return r.balance !== null && r.balance !== undefined; });
  if (last) lines.push('<LEDGERBAL><BALAMT>' + plainMoney(last.balance) + '<DTASOF>' + d(last.date) + '</LEDGERBAL>');
  else if (ledger && typeof ledger.balance === 'number') lines.push('<LEDGERBAL><BALAMT>' + plainMoney(ledger.balance) + '<DTASOF>' + d(ledger.date || dates[dates.length - 1]) + '</LEDGERBAL>');
  lines.push(card ? '</CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1>' : '</STMTRS></STMTTRNRS></BANKMSGSRSV1>');
  lines.push('</OFX>');
  return lines.join('\r\n') + '\r\n';
};

/* An ID for each payment made from the payment itself (date, amount and
   details, and which of several identical ones it is), not from the file, so
   a statement downloaded again gives the same IDs and a money app does not
   import it twice. */
CF.paymentIds = function (rows) {
  const seen = new Map();
  return rows.map(function (r) {
    const base = (r.date || '') + '|' + r.value + '|' + String(r.desc || '').toUpperCase().replace(/\s+/g, ' ').trim();
    const n = (seen.get(base) || 0) + 1;
    seen.set(base, n);
    return 'CF' + CF.hex8(CF.crc32(CF.utf8Encode(base + '|' + n))).toUpperCase() + (r.date || '').replace(/-/g, '');
  });
};

CF.toQif = function (rows, account) {
  const lines = ['!Type:' + (account.kind === 'card' ? 'CCard' : 'Bank')];
  for (const r of rows) {
    const p = payeeOf(r);
    lines.push('D' + CF.ukDate(r.date), 'T' + plainMoney(r.value), 'P' + p.payee.replace(/\s+/g, ' ').trim());
    if (p.rest) lines.push('M' + p.rest.replace(/\s+/g, ' ').trim());
    if (r.type) lines.push('N' + r.type);
    lines.push('^');
  }
  return lines.join('\r\n') + '\r\n';
};

/* ---- names and the work file ------------------------------------------ */

CF.safeName = function (s) {
  return String(s || 'statements').normalize('NFC').replace(/&/g, 'and').replace(/[^\p{L}\p{N} ._-]+/gu, ' ').replace(/\s+/g, ' ').trim().replace(/ /g, '-').toLowerCase().slice(0, 80) || 'statements';
};

CF.exportName = function (book, keys, from, to, ext) {
  const accs = book.accounts.filter(function (a) { return !keys || keys.indexOf(a.key) >= 0; });
  const label1 = accs.length === 1 && accs[0].label ? accs[0].label.replace(/\u2026/g, '') : '';
  const issuer1 = accs.length === 1 ? accs[0].issuer || 'account' : '';
  const who = accs.length === 1 ? issuer1 + (label1 ? ' ' + (/\bcard\b/i.test(issuer1) ? label1.replace(/^card /i, '') : label1) : '') : accs.length + ' accounts';
  let lo = from, hi = to;
  if (!lo || !hi) {
    for (const a of accs) for (const r of a.rows) {
      if (!r.date) continue;
      if (!from && (!lo || r.date < lo)) lo = r.date;
      if (!to && (!hi || r.date > hi)) hi = r.date;
    }
  }
  const mon = function (iso) { return iso ? ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'][+iso.slice(5, 7) - 1] + '-' + iso.slice(0, 4) : ''; };
  const span = lo && hi ? (mon(lo) === mon(hi) ? mon(lo) : mon(lo) + '-to-' + mon(hi)) : '';
  return CF.safeName(who + ' ' + span) + '.' + ext;
};

CF.workFile = function (files, edits, columns, settings, layouts) {
  return JSON.stringify({
    app: 'carried-forward', version: 1,
    files: files.map(function (f) { return { name: f.name, key: f.key, data: f.bytes ? CF.base64(f.bytes) : null }; }),
    edits: edits || { rows: {}, added: [] }, columns: columns || {}, layouts: layouts || {}, settings: settings || {}
  });
};

CF.readWorkFile = function (text) {
  let o;
  try { o = JSON.parse(text); } catch (e) { return null; }
  if (!o || o.app !== 'carried-forward') return null;
  return {
    files: (o.files || []).map(function (f) { return { name: f.name, key: f.key, bytes: f.data ? CF.unbase64(f.data) : null }; }),
    edits: o.edits || { rows: {}, added: [] }, columns: o.columns || {}, layouts: o.layouts || {}, settings: o.settings || {}
  };
};

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
CF.base64 = function (bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i], b = bytes[i + 1], c = bytes[i + 2];
    s += B64[a >> 2] + B64[((a & 3) << 4) | (b === undefined ? 0 : b >> 4)] + (b === undefined ? '=' : B64[((b & 15) << 2) | (c === undefined ? 0 : c >> 6)]) + (c === undefined ? '=' : B64[c & 63]);
  }
  return s;
};
CF.unbase64 = function (s) {
  s = s.replace(/[^A-Za-z0-9+/]/g, '');
  const out = new Uint8Array(Math.floor(s.length * 3 / 4));
  let o = 0;
  for (let i = 0; i < s.length; i += 4) {
    const v = [0, 1, 2, 3].map(function (k) { return i + k < s.length ? B64.indexOf(s[i + k]) : -1; });
    out[o++] = (v[0] << 2) | (v[1] >> 4);
    if (v[2] >= 0) out[o++] = ((v[1] & 15) << 4) | (v[2] >> 2);
    if (v[3] >= 0) out[o++] = ((v[2] & 3) << 6) | v[3];
  }
  return out.subarray(0, o);
};

if (typeof module !== 'undefined' && module.exports) module.exports = CF;
