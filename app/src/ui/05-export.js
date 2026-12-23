/* Sheet 5: choosing what to take away, seeing the first lines of the file,
   and saving it. */

const FORMATS = [
  { id: 'plain', label: 'Spreadsheet (CSV)' },
  { id: 'xlsx', label: 'Excel workbook (.xlsx)', note: 'Dates as real dates and money as numbers, so sums and filters work straight away, with a second sheet listing each statement\u2019s checks.' },
  { id: 'signed', label: 'One amount column (CSV)' },
  { id: 'xero', label: 'Xero bank statement import' },
  { id: 'quickbooks', label: 'QuickBooks Online (3 columns)' },
  { id: 'freeagent', label: 'FreeAgent bank upload' },
  { id: 'ynab', label: 'YNAB file import' },
  { id: 'ofx', label: 'OFX for money apps', note: 'Most money and accounting apps take OFX (Xero, FreeAgent, GnuCash, Banktivity, MoneyWiz). Each payment carries a fixed ID, so importing the same file twice does not double it.' },
  { id: 'qif', label: 'QIF for older money apps', note: 'For Quicken, older Microsoft Money and apps that only take QIF. Dates are day first.' }
];

function exportSelection() {
  const b = S.book;
  const keys = S.out.accounts ? S.out.accounts.filter(function (k) { return b.accounts.some(function (a) { return a.key === k; }); }) : b.accounts.map(function (a) { return a.key; });
  const choices = CF.periodChoices(b);
  let from = null, to = null;
  if (S.out.period === 'custom') { from = S.out.from || null; to = S.out.to || null; }
  else {
    const p = choices.find(function (c) { return c.id === S.out.period; });
    if (p) { from = p.from; to = p.to; } else S.out.period = 'all';
  }
  return { keys, from, to, choices };
}

/* Makes the file(s) for the current choices: [{ name, data, type, text }]. */
function makeExport() {
  const b = S.book;
  const sel = exportSelection();
  const rows = CF.exportRows(b, { accounts: sel.keys, from: sel.from, to: sel.to });
  const fmtId = S.out.preset;
  const today = new Date();
  const todayIso = CF.iso(today.getFullYear(), today.getMonth() + 1, today.getDate());
  if (fmtId === 'xlsx') {
    return { rows, files: [{ name: CF.exportName(b, sel.keys, sel.from, sel.to, 'xlsx'), data: CF.toXlsx(rows, b), type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }] };
  }
  if (fmtId === 'ofx' || fmtId === 'qif') {
    const files = [];
    for (const k of sel.keys) {
      const a = b.accounts.find(function (x) { return x.key === k; });
      const mine = rows.filter(function (r) { return r.account === k; });
      if (!mine.length) continue;
      const acct = a.statements[0].account;
      const text = fmtId === 'ofx' ? CF.toOfx(mine, acct, todayIso, CF.ledgerFor(a, sel.to)) : CF.toQif(mine, acct);
      files.push({ name: CF.exportName(b, [k], sel.from, sel.to, fmtId), data: text, text, type: fmtId === 'ofx' ? 'application/x-ofx' : 'application/qif' });
    }
    return { rows, files };
  }
  // an accounts app imports one bank account at a time: one file each
  if (['xero', 'quickbooks', 'freeagent', 'ynab'].indexOf(fmtId) >= 0) {
    const files = [];
    for (const k of sel.keys) {
      const mine = rows.filter(function (r) { return r.account === k; });
      if (!mine.length) continue;
      const text = CF.toCsv(mine, fmtId);
      files.push({ name: CF.exportName(b, [k], sel.from, sel.to, 'csv').replace(/\.csv$/, '-' + fmtId + '.csv'), data: text, text, type: 'text/csv;charset=utf-8' });
    }
    return { rows, files };
  }
  const text = CF.toCsv(rows, fmtId, { isoDates: S.out.iso });
  return { rows, files: [{ name: CF.exportName(b, sel.keys, sel.from, sel.to, 'csv').replace(/\.csv$/, fmtId === 'plain' ? '.csv' : '-' + fmtId + '.csv'), data: text, text, type: 'text/csv;charset=utf-8' }] };
}

function renderExport() { keepFocus(drawExport); }

function drawExport() {
  const box = clear($('export'));
  const b = S.book;
  if (!b.accounts.length) { box.append(h('p', 'Once a statement has been read, its rows can be saved from here.')); $('out-sub').textContent = ''; return; }
  const sel = exportSelection();
  const grid = h('div.out-grid');

  const accFs = h('fieldset', h('legend', 'Which accounts'));
  for (const a of b.accounts) {
    const id = 'out-acc-' + a.key.replace(/[^a-z0-9]/gi, '');
    const cb = h('input', { type: 'checkbox', id, checked: sel.keys.indexOf(a.key) >= 0, onchange: function () {
      const now = exportSelection().keys.slice();
      const at = now.indexOf(a.key);
      if (this.checked && at < 0) now.push(a.key);
      if (!this.checked && at >= 0) now.splice(at, 1);
      S.out.accounts = now;
      S.out.saved = null;
      renderExport();
    } });
    accFs.append(h('label.choice', { for: id }, cb, h('b', (a.issuer || 'Account') + (a.label ? ' ' + a.label : '')), h('small', fmt.plural(a.rows.filter(function (r) { return !r.dup; }).length, 'row') + (a.start ? ', ' + fmt.long(a.start) + ' to ' + fmt.long(a.end) : ''))));
  }

  const perFs = h('fieldset', h('legend', 'Which dates'));
  const radios = sel.choices.concat([{ id: 'custom', label: 'Between two dates' }]);
  for (const c of radios) {
    const id = 'out-per-' + c.id;
    perFs.append(h('label.choice', { for: id }, h('input', { type: 'radio', name: 'out-per', id, checked: S.out.period === c.id, onchange: function () { S.out.period = c.id; S.out.saved = null; renderExport(); } }),
      h('b', c.label), c.id.indexOf('tax') === 0 ? h('small', 'For a Self Assessment return or a sole trader\u2019s books.') : null));
  }
  if (S.out.period === 'custom') {
    perFs.append(h('div.dates',
      h('label', 'From', h('input', { type: 'date', value: S.out.from, onchange: function () { S.out.from = this.value; S.out.saved = null; renderExport(); } })),
      h('label', 'To', h('input', { type: 'date', value: S.out.to, onchange: function () { S.out.to = this.value; S.out.saved = null; renderExport(); } }))));
  }

  const fmtFs = h('fieldset', { style: { gridColumn: '1 / -1' } }, h('legend', 'Which layout'));
  const choice = function (f) {
    const id = 'out-fmt-' + f.id;
    const note = f.note || (CF.PRESETS[f.id] && CF.PRESETS[f.id].note) || '';
    return h('label.choice', { for: id }, h('input', { type: 'radio', name: 'out-fmt', id, checked: S.out.preset === f.id, onchange: function () { S.out.preset = f.id; S.out.saved = null; store('format', f.id); renderExport(); } }),
      h('b', f.label), h('small', note));
  };
  const COMMON = ['plain', 'xlsx', 'xero', 'quickbooks'];
  const grid2 = function () { return h('div.fmt-grid'); };
  const main = grid2(), more = grid2();
  for (const f of FORMATS) (COMMON.indexOf(f.id) >= 0 ? main : more).append(choice(f));
  const open = COMMON.indexOf(S.out.preset) < 0 || S.view.moreFormats;
  const det = h('details.more-formats', { open: open, ontoggle: function () { S.view.moreFormats = this.open; } },
    h('summary', 'More layouts: FreeAgent, YNAB, OFX, QIF, one amount column'), more);
  fmtFs.append(main, det);
  if (S.out.preset === 'plain' || S.out.preset === 'signed') {
    fmtFs.append(h('label.choice', { for: 'out-iso' }, h('input', { type: 'checkbox', id: 'out-iso', checked: S.out.iso, onchange: function () { S.out.iso = this.checked; S.out.saved = null; renderExport(); } }),
      h('b', 'Dates as 2026-09-30'), h('small', 'Year first, which every program reads the same way. Leave it off for 30/09/2026.')));
  }

  let made;
  try { made = makeExport(); } catch (e) { made = { rows: [], files: [] }; }
  const n = made.rows.length;
  $('out-sub').textContent = fmt.plural(n, 'row');
  const pv = h('div.out-preview');
  if (!n) pv.append(h('p', 'No rows fall in those dates for those accounts.'));
  else {
    const f0 = made.files[0];
    let preview;
    if (f0 && f0.text) {
      const lines = f0.text.replace(/^\ufeff/, '').split(/\r?\n/);
      preview = lines.slice(0, S.out.preset === 'ofx' ? 18 : 6).join('\n') + (lines.length > 7 ? '\n\u2026' : '');
    } else {
      const r = made.rows.slice(0, 4).map(function (x) { return [CF.ukDate(x.date), x.desc.slice(0, 28).padEnd(28), CF.money(x.value).padStart(11), x.balance === null ? '' : CF.money(x.balance).padStart(11)].join('  '); });
      preview = ['Date        Description                       Amount      Balance'].concat(r).join('\n') + '\n\u2026';
    }
    pv.append(h('p.pv-head', h('b', 'The start of the file'), ' ' + FORMATS.find(function (f) { return f.id === S.out.preset; }).label + ', ' + fmt.plural(n, 'row')), h('pre', { tabindex: '0', 'aria-label': 'Preview of the file' }, preview));
  }
  grid.append(pv);
  const unchecked = made.rows.filter(function (r) { return r.check.status === 'mismatch'; }).length;
  const name = made.files.length === 1 ? made.files[0].name : made.files.length + ' files in a zip, one for each account, as ' + (S.out.preset === 'ofx' || S.out.preset === 'qif' ? 'money apps' : 'accounts apps') + ' import one account at a time';
  const saveBtn = h('button.btn.ink.save-big', { type: 'button', disabled: !n, onclick: function () { saveExport(made); } }, made.files.length > 1 ? 'Save the ' + made.files.length + ' files' : 'Save ' + (S.out.preset === 'xlsx' ? 'the workbook' : 'the file'));
  grid.append(h('div.save-row', saveBtn, h('span.save-name', name),
    made.files.length === 1 && made.files[0].text ? h('button.btn', { type: 'button', onclick: function () { copyText(made.files[0].text.replace(/^\ufeff/, ''), this); } }, 'Copy it instead') : null));
  if (unchecked) grid.append(h('p', { style: { gridColumn: '1 / -1', color: 'var(--red)', margin: '0', fontWeight: '700' } }, fmt.plural(unchecked, 'row') + (unchecked === 1 ? ' in this file disagrees with the bank\u2019s balance. It is' : ' in this file disagree with the bank\u2019s balance. They are') + ' marked on the Rows sheet' + (S.out.preset === 'plain' || S.out.preset === 'xlsx' ? ' and in the file\u2019s Check column.' : '; put ' + (unchecked === 1 ? 'it' : 'them') + ' right before you import.')));
  if (S.out.saved) grid.append(receipt(S.out.saved));
  grid.append(accFs, perFs, fmtFs);
  grid.append(h('div.extras',
    h('button.btn', { type: 'button', onclick: function () { window.print(); } }, 'Print the check report'),
    h('button.btn', { type: 'button', onclick: saveWork }, 'Save your work to reopen later'),
    h('span', { style: { fontSize: '14px', color: 'var(--ink-2)', alignSelf: 'center' } }, 'The work file holds the statements and your changes; feed it in here next time.')));
  box.append(grid);
}

function saveExport(made) {
  if (made.files.length === 1) download(made.files[0].name, made.files[0].data, made.files[0].type);
  else {
    const z = CF.zip(made.files.map(function (f) { return { name: f.name, data: f.data }; }));
    download(CF.safeName('statements ' + S.out.preset) + '.zip', z, 'application/zip');
  }
  const dates = made.rows.map(function (r) { return r.date; }).filter(Boolean).sort();
  S.out.saved = { names: made.files.map(function (f) { return f.name; }), rows: made.rows.length, from: dates[0], to: dates[dates.length - 1], preset: S.out.preset,
    bad: made.rows.filter(function (r) { return r.check.status === 'mismatch'; }).length,
    loose: made.rows.filter(function (r) { return ['ok', 'fixed', 'mismatch'].indexOf(r.check.status) < 0; }).length };
  renderExport();
  const r = document.querySelector('.receipt');
  if (r) { r.classList.add('opening'); r.focus({ preventScroll: true }); }
}

const NEXT_STEP = {
  plain: 'Open it in Excel, Numbers, LibreOffice or Google Sheets (File, Import).',
  signed: 'Open it in your spreadsheet, or import it into a budgeting app that takes CSV.',
  xlsx: 'Open it in Excel, Numbers, LibreOffice or Google Sheets. The Checks sheet lists every statement and what was checked.',
  xero: 'In Xero, open the bank account, choose Import a statement, and pick this file.',
  quickbooks: 'In QuickBooks Online, go to Transactions, Bank transactions, Upload transactions, and pick this file. Choose dd/MM/yyyy when it asks about dates.',
  freeagent: 'In FreeAgent, open the bank account, choose Upload a statement, and pick this file.',
  ynab: 'In YNAB, open the account, choose File Import, and pick this file.',
  ofx: 'Import it from your money or accounting app\u2019s bank import (often called Import OFX or Import a statement).',
  qif: 'Import it from your money app\u2019s File menu (Import, QIF).'
};

function receipt(sv) {
  return h('div.receipt', { tabindex: '-1', role: 'status' },
    h('h3', 'Saved: ' + (sv.names.length === 1 ? sv.names[0] : sv.names.length + ' files, zipped')),
    h('p', fmt.plural(sv.rows, 'payment') + (sv.from ? ', ' + fmt.long(sv.from) + ' to ' + fmt.long(sv.to) : '') + '. ' + (sv.bad ? sv.bad + (sv.bad === 1 ? ' of them disagrees with the bank\u2019s balance.' : ' of them disagree with the bank\u2019s balance.') + (sv.loose ? ' ' : '') : sv.loose ? '' : 'Every one was checked against the statement.') +
      (sv.loose ? sv.loose + ' could not be checked, as the file gave nothing to check ' + (sv.loose === 1 ? 'it' : 'them') + ' against.' : '')),
    h('p', NEXT_STEP[sv.preset] || ''),
    h('p', { style: { color: 'var(--ink-2)', fontSize: '14px' } }, 'If nothing downloaded (some sites block downloads from embedded pages), use Copy it instead, or open this page on its own.'));
}

function copyText(text, btn) {
  const done = function () { const was = btn.textContent; btn.textContent = 'Copied'; setTimeout(function () { btn.textContent = was; }, 1600); };
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
  else { fallbackCopy(text); done(); }
}

function fallbackCopy(text) {
  const t = h('textarea', { style: { position: 'fixed', left: '-9999px' } });
  t.value = text;
  document.body.appendChild(t);
  t.select();
  try { document.execCommand('copy'); } catch (e) { /* nothing more to try */ }
  t.remove();
}

function saveWork() {
  const files = S.files.filter(function (f) { return f.bytes && !(f.st && f.st.problem === 'not-pdf'); });
  const text = CF.workFile(files, S.edits, S.columns, { out: { preset: S.out.preset, period: S.out.period, from: S.out.from, to: S.out.to, iso: S.out.iso } }, S.layouts);
  const d = new Date();
  download('carried-forward-work-' + CF.iso(d.getFullYear(), d.getMonth() + 1, d.getDate()) + '.json', text, 'application/json');
}
