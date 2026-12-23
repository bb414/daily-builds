// ---------------------------------------------------------------------------
// Enclosures: every file that came with the mail, saved once, in folders

const SCHEME_TEXT = {
  'by-sender': ['In a folder for each sender', 'Priya Nair/2026-12-01 Check-out inventory.pdf'],
  'by-month': ['In a folder for each month', '2026-12/2026-12-01 Priya Nair - Check-out inventory.pdf'],
  'by-message': ['In a folder for each message', '2026-12-01 Check-out inventory and deposit/Check-out inventory.pdf'],
  'flat': ['All in one folder, dated', '2026-12-01 Check-out inventory.pdf'],
};

function allAttachments() {
  const map = new Map();
  for (const i of S.uniq) {
    const m = S.msgs[i];
    for (const a of CC.visibleAttachments(m)) {
      const sha = CC.attachmentSha(a);
      if (!map.has(sha)) map.set(sha, { att: a, msg: m, i, sha, times: 0, kind: kindOf(a) });
      map.get(sha).times++;
    }
  }
  return Array.from(map.values());
}

function treeText(root, paths, limit) {
  limit = limit || 16;
  const tree = {};
  for (const p of paths) {
    let node = tree;
    for (const part of p.split('/')) node = node[part] = node[part] || {};
  }
  const lines = [root + '/'];
  let count = 0, hiddenCount = 0;
  const walk = (node, prefix) => {
    const keys = Object.keys(node).sort((a, b) => a.localeCompare(b, 'en-GB'));
    keys.forEach((k, idx) => {
      const last = idx === keys.length - 1;
      const isDir = Object.keys(node[k]).length > 0;
      if (count >= limit) { hiddenCount += isDir ? 0 : 1; if (isDir) walk(node[k], prefix + (last ? '   ' : '\u2502  ')); return; }
      lines.push(prefix + (last ? '\u2514\u2500 ' : '\u251C\u2500 ') + k + (isDir ? '/' : ''));
      count++;
      if (isDir) walk(node[k], prefix + (last ? '   ' : '\u2502  '));
    });
  };
  walk(tree, '');
  if (hiddenCount) lines.push('   \u2026 and ' + plural(hiddenCount, 'more file'));
  return lines.join('\n');
}

function enclSelection(list) {
  return list.filter(e => !S.enclOff.has(e.sha));
}

function enclVisible(list) {
  const q = S.enclQuery.trim().toLowerCase();
  return list.filter(e => (S.enclKind === 'all' || e.kind === S.enclKind) &&
    (!S.enclSender || (e.msg.from && (e.msg.from.address || e.msg.from.name)) === S.enclSender) &&
    (!q || e.att.name.toLowerCase().indexOf(q) >= 0));
}

// Where one real file would go under a scheme, shown beside its choice.
function schemeExample(e, s) {
  if (!e) return SCHEME_TEXT[s][1];
  const p = CC.planAttachments([e.msg], s).find(x => x.sha === e.sha);
  return p ? p.path : SCHEME_TEXT[s][1];
}

// One line of the ledger: tick it, press its name to look inside, or save it.
function attRow(e, cb, from) {
  const att = e.att;
  const real = () => realAttachment(att, e.msg);
  const reads = att.nested || att.hasNested, looks = !reads && canLook(att);
  const open = async ev => { const t = ev.currentTarget; const a = await real(); if (!a) return; if (reads) { if (a.nested) openNested(a.nested, e.msg); } else lookInside(a, t); };
  return h('li', { class: 'lrow' }, h('label', { class: 'slip-pick' }, cb),
    h('div', { class: 'lrow-what' },
      reads || looks ? h('button', { type: 'button', class: 'lrow-name', title: reads ? 'Read this message' : 'Look inside', onclick: open, text: att.name }) : h('span', { class: 'lrow-name', text: att.name }),
      h('span', { class: 'lrow-from', text: from + (att.fromTnef ? ', was inside winmail.dat' : '') + (e.times > 1 ? ', sent ' + e.times + ' times' : '') })),
    h('span', { class: 'lrow-size mono', text: typeWord(att) + ' ' + CC.humanSize(att.size) }),
    h('button', { type: 'button', class: 'btn btn-line', 'aria-label': 'Save ' + att.name, onclick: async () => { const a = await real(); if (a) saveAtt(a); }, text: 'Save' }));
}

function enclPlan(entries) {
  const msgs = Array.from(new Set(entries.map(e => e.msg)));
  const wanted = new Set(entries.map(e => e.sha));
  return CC.planAttachments(msgs, S.scheme).filter(p => !p.dupOf && wanted.has(p.sha));
}

function renderEnclView() {
  const view = $('#view-encl');
  view.textContent = '';
  const all = allAttachments();
  const main = h('div', { class: 'encl-main' });
  const side = h('aside', { class: 'side-box encl-side', 'aria-label': 'Saving the files' });
  view.append(main, side);
  if (!all.length) {
    main.append(h('p', { class: 'lede', text: S.msgs.length ? 'None of these messages came with files.' : S.files.length ? 'No messages could be read, so there are no files to show. What came in says why.' : 'Nothing open yet. Choose some mail files at the top of the page.' }));
    return;
  }
  const sentTwice = all.filter(e => e.times > 1).length;
  const total = all.reduce((n, e) => n + e.att.size, 0);
  main.append(h('p', { class: 'lede rise' }, h('strong', { text: plural(all.length, 'file') }), ' came with these messages (' + CC.humanSize(total) + ')' +
    (sentTwice ? '; ' + sentTwice + ' of them ' + (sentTwice === 1 ? 'was' : 'were') + ' sent more than once and ' + (sentTwice === 1 ? 'is' : 'are') + ' saved once.' : '.')));
  const filters = h('div', { class: 'encl-filters rise', style: '--i:1' });
  const kinds = {};
  all.forEach(e => { kinds[e.kind] = (kinds[e.kind] || 0) + 1; });
  const chipRow = h('div', { class: 'chips', role: 'group', 'aria-label': 'Kind of file' });
  const kchip = (id, label, n) => h('button', { type: 'button', class: 'chip', 'aria-pressed': S.enclKind === id ? 'true' : 'false',
    onclick: () => { S.enclKind = id; renderEnclView(); } }, label, ' ', h('span', { class: 'n', text: String(n) }));
  chipRow.append(kchip('all', 'All', all.length));
  KIND_ORDER.filter(k => kinds[k]).forEach(k => chipRow.append(kchip(k, k, kinds[k])));
  const senders = {};
  all.forEach(e => { const k = e.msg.from ? (e.msg.from.address || e.msg.from.name) : ''; if (k) senders[k] = senders[k] || { n: 0, label: e.msg.from.name || e.msg.from.address }; if (k) senders[k].n++; });
  const sel = h('select', { id: 'encl-sender', onchange: e => { S.enclSender = e.target.value; renderEnclView(); } },
    h('option', { value: '', text: 'Everyone (' + Object.keys(senders).length + ')' }),
    Object.keys(senders).sort((a, b) => senders[b].n - senders[a].n).map(k => h('option', { value: k, selected: S.enclSender === k ? true : null, text: senders[k].label + ' (' + senders[k].n + ')' })));
  const search = h('input', { type: 'search', id: 'encl-q', placeholder: 'Part of a file name', value: S.enclQuery, autocomplete: 'off' });
  search.addEventListener('input', () => { S.enclQuery = search.value; drawGrid(); });
  filters.append(chipRow, h('div', { class: 'field' }, h('label', { for: 'encl-sender', text: 'From' }), sel),
    h('div', { class: 'field' }, h('label', { for: 'encl-q', text: 'Name' }), search));
  main.append(filters);
  const gridBox = h('div', { class: 'encl-gridbox' });
  main.append(gridBox);

  function drawGrid() {
    gridBox.textContent = '';
    const vis = enclVisible(all);
    const bar = h('p', { class: 'row', style: 'margin:0 0 10px' },
      h('span', { class: 'help', style: 'margin:0', text: vis.length === all.length ? 'Press a name to look inside. Untick any you do not want.' : 'Showing ' + vis.length + ' of ' + all.length + '.' }),
      h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => { vis.forEach(e => S.enclOff.delete(e.sha)); drawGrid(); drawSide(); }, text: 'Tick all shown' }),
      h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => { vis.forEach(e => S.enclOff.add(e.sha)); drawGrid(); drawSide(); }, text: 'Untick all shown' }));
    gridBox.append(bar);
    for (const kind of KIND_ORDER) {
      const group = vis.filter(e => e.kind === kind);
      if (!group.length) continue;
      gridBox.append(h('h3', { class: 'group-title' }, kind, ' ', h('span', { class: 'n', text: String(group.length) })));
      const ul = h('ul', { class: 'ledger' });
      group.sort((a, b) => (b.msg.dateMs || 0) - (a.msg.dateMs || 0));
      for (const e of group) {
        const from = (e.msg.from ? (e.msg.from.name || e.msg.from.address) : 'unknown') + ', ' + fmtDate(e.msg, true);
        const cb = h('input', { type: 'checkbox', 'aria-label': 'Include ' + e.att.name });
        cb.checked = !S.enclOff.has(e.sha);
        cb.addEventListener('change', () => { if (cb.checked) S.enclOff.delete(e.sha); else S.enclOff.add(e.sha); drawSide(); });
        ul.append(attRow(e, cb, from));
      }
      gridBox.append(ul);
    }
    if (!vis.length) gridBox.append(h('p', { class: 'group-title', text: 'No files match. Try fewer letters, or press All.' }));
  }

  let treeOpen = !onPhone(), howOpen = !onPhone();
  function drawSide() {
    side.textContent = '';
    const chosen = enclSelection(all);
    const radios = h('div', { role: 'radiogroup', 'aria-label': 'How to arrange the files' });
    CC.SCHEMES.forEach(s => {
      const input = h('input', { type: 'radio', name: 'scheme', value: s, checked: S.scheme === s ? true : null });
      input.addEventListener('change', () => { S.scheme = s; store.set('scheme', s); drawSide(); });
      radios.append(h('label', { class: 'choice' }, input, h('b', { text: SCHEME_TEXT[s][0] }), h('span', { class: 'mono', text: schemeExample(chosen[0] || all[0], s) })));
    });
    side.append(h('details', { class: 'side-fold', open: howOpen ? true : null, ontoggle: e => { howOpen = e.currentTarget.open; } },
      h('summary', null, h('h2', { class: 'section-title', text: 'Save them in folders' })), radios));
    const plan = enclPlan(chosen);
    side.append(h('details', { class: 'tree-fold', open: treeOpen ? true : null, ontoggle: e => { treeOpen = e.currentTarget.open; } }, h('summary', { text: 'What the zip will hold' }),
      h('pre', { class: 'tree', 'aria-label': 'What the zip will hold', text: treeText('Attachments', plan.map(p => p.path), 12) })));
    const size = plan.reduce((n, p) => n + p.att.size, 0);
    const withList = h('input', { type: 'checkbox', id: 'encl-csv' });
    withList.checked = true;
    side.append(h('label', { class: 'choice' }, withList, h('b', { text: 'Add a list of the files' }), h('span', { text: 'A spreadsheet (CSV) of who sent each one, when, and the message it came with.' })));
    const btn = h('button', { type: 'button', class: 'btn btn-big', disabled: plan.length ? null : true,
      text: plan.length ? 'Save ' + plural(plan.length, 'file') + ' as a zip (' + CC.humanSize(size) + ')' : 'Tick some files first' });
    btn.addEventListener('click', () => saveEnclZip(plan, withList.checked, btn));
    side.append(btn);
  }

  drawGrid();
  drawSide();
}

async function saveEnclZip(plan, withList, btn) {
  btn.disabled = true;
  const zw = new CC.ZipWriter();
  const parts = [];
  let t0 = performance.now();
  for (let k = 0; k < plan.length; k++) {
    const p = plan[k];
    const a = await realAttachment(p.att, p.msg);
    if (!a) continue;
    parts.push(new Blob(await zw.add('Attachments/' + p.path, a.data, p.msg.dateMs)));
    if (performance.now() - t0 > 30) { progress(k / plan.length, 'Packing file ' + (k + 1) + ' of ' + plan.length); await pause(); t0 = performance.now(); }
  }
  if (withList) {
    const rows = [['File', 'Saved as', 'Size (bytes)', 'From', 'From address', 'Date', 'Subject', 'SHA-256']];
    for (const p of plan) {
      const lp = CC.displayDate(p.msg);
      rows.push([p.att.name, p.path, p.att.size, p.msg.from ? p.msg.from.name : '', p.msg.from ? p.msg.from.address : '', lp ? lp.date + ' ' + lp.time : '', p.msg.subject, p.sha]);
    }
    const csv = '\uFEFF' + rows.map(r => r.map(v => { let s = String(v); if (/^[=+\-@\t]/.test(s) && !/^[+-]?\d+([.,:]\d+)*$/.test(s)) s = "'" + s; return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }).join(',')).join('\r\n') + '\r\n';
    parts.push(new Blob(await zw.add('Attachments/files.csv', CC.utf8Bytes(csv), Date.now())));
  }
  parts.push(new Blob(zw.finish()));
  progress(null);
  const name = 'Attachments ' + new Date().toISOString().slice(0, 10) + '.zip';
  const size = download(name, new Blob(parts, { type: 'application/zip' }));
  btn.disabled = false;
  toast('Saved ' + name + ': ' + plural(plan.length, 'file') + ' in folders, ' + CC.humanSize(size) + '.');
}
