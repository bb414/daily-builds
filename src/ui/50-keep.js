// ---------------------------------------------------------------------------
// Keep: a zip that will still open in twenty years, a printed record, a keep list

const OUTPUTS = [
  ['archive', 'One file to read everything', 'Mail archive.html: every message and attachment in a single page that opens in any browser, searchable, with no internet needed.'],
  ['eml', 'Each message as an .eml file', 'The standard email file. Double-click to open in Outlook, Apple Mail or Thunderbird, or drag back into a mailbox.'],
  ['attachments', 'The attachments, in folders', 'Every file sent with the mail, saved once even if it was sent several times.'],
  ['csv', 'A spreadsheet of every message', 'index.csv: date, sender, recipients, subject, attachments and where each one was saved. Opens in Excel, Numbers or Sheets.'],
  ['mbox', 'A mailbox file for each folder', 'Mailboxes/Inbox.mbox, Sent.mbox and so on. Import them into Thunderbird (with ImportExportTools NG) or Apple Mail (File, Import Mailboxes) and your folders come back.'],
];

function todayStamp() {
  const d = new Date();
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}

function keepIndices() {
  let idx;
  if (S.keepWhich === 'kept') idx = S.uniq.filter(i => S.keep.has(S.msgs[i]._key));
  else if (S.keepWhich === 'threads') {
    const want = new Set(S.uniq.filter(i => S.keep.has(S.msgs[i]._key)).map(i => S.msgs[i]._thread));
    idx = S.uniq.filter(i => want.has(S.msgs[i]._thread));
  }
  else if (S.keepWhich === 'shown') idx = filtered();
  else idx = S.uniq.slice();
  if (!S.outputs.deleted) idx = idx.filter(i => !S.msgs[i].flags.deleted);
  // Messages marked to keep are kept whatever folder they are in (evidence can sit in Spam).
  const off = folderOff();
  if (off.size && (S.keepWhich === 'all' || S.keepWhich === 'shown')) idx = idx.filter(i => CC.folderNames(S.msgs[i]).some(f => !off.has(f)));
  return idx.slice().sort((a, b) => (S.msgs[a].dateMs === null ? Infinity : S.msgs[a].dateMs) - (S.msgs[b].dateMs === null ? Infinity : S.msgs[b].dateMs));
}

// Folders left out of the keepsake: spam, junk and trash unless asked for.
function folderOff() {
  if (!S.folderOff) S.folderOff = new Set(CC.folderList(S.uniq.map(i => S.msgs[i])).filter(f => f.leftOut).map(f => f.name));
  return S.folderOff;
}

function emlPath(m) {
  if (S.emlBy === 'folder') return 'Messages/' + CC.folderPath(CC.folderNames(m).find(f => !folderOff().has(f)) || CC.folderNames(m)[0]);
  return 'Messages/' + (m.dateMs === null ? 'undated' : CC.displayDate(m).date.slice(0, 4));
}

function keepSummary(msgs) {
  const root = 'Carbon copy ' + todayStamp();
  const lines = [];
  const plan = S.outputs.attachments ? CC.planAttachments(msgs, S.scheme).filter(p => !p.dupOf) : [];
  const years = new Set(msgs.map(m => m.dateMs === null ? 'undated' : CC.displayDate(m).date.slice(0, 4)));
  if (S.outputs.archive) lines.push(['Mail archive.html', 'open this to read everything']);
  if (S.outputs.csv) lines.push(['index.csv', 'a row for every message']);
  const filterFolders = S.keepWhich === 'all' || S.keepWhich === 'shown';
  const folders = CC.folderList(msgs).filter(f => !filterFolders || !folderOff().has(f.name));
  if (S.outputs.mbox) lines.push(['Mailboxes/', plural(folders.length, 'mailbox file') + ', one for each folder']);
  if (S.outputs.eml) lines.push(['Messages/', plural(msgs.length, '.eml file') + ' in ' + (S.emlBy === 'folder' ? plural(folders.length, 'folder') : plural(years.size, 'year folder'))]);
  if (S.outputs.attachments) lines.push(['Attachments/', plural(plan.length, 'file') + ', ' + SCHEME_TEXT[S.scheme][0].toLowerCase()]);
  lines.push(['checksums.sha256', 'a fingerprint of every file']);
  lines.push(['Read me.txt', 'what is in here and how to open it']);
  const width = Math.max.apply(null, lines.map(l => l[0].length)) + 3;
  const text = [root + '/'].concat(lines.map((l, k) => (k === lines.length - 1 ? '\u2514\u2500 ' : '\u251C\u2500 ') + l[0].padEnd(width) + l[1])).join('\n');
  const attBytes = plan.reduce((n, p) => n + p.att.size, 0);
  const emlBytes = msgs.reduce((n, m) => n + (m.raw ? m.raw.length : 4096), 0);
  // Zipped: mail text squeezes to about a third; attachments are mostly squeezed already.
  const estimate = emlBytes * (0.35 * (S.outputs.eml ? 1 : 0) + (S.outputs.mbox ? 0.35 : 0) + (S.outputs.archive ? 0.3 : 0)) +
    attBytes * ((S.outputs.attachments ? 1 : 0) + (S.outputs.archive ? 1.05 : 0)) + msgs.length * 300;
  return { root, text, lines, plan, estimate, folders };
}

const keepOpen = { which: false, what: false };
function renderKeepView() {
  const view = $('#view-keep');
  view.textContent = '';
  // On a phone the two sets of choices fold away under the keepsake; the usual ones are already made.
  const phone = onPhone();
  const col = (id, i, title) => h('details', { class: 'keep-col side-fold rise', style: '--i:' + i, open: !phone || keepOpen[id] ? true : null, ontoggle: e => { if (phone) keepOpen[id] = e.currentTarget.open; } },
    h('summary', null, h('h2', { class: 'section-title', text: title })));
  const colA = col('which', 0, 'Which messages'), colB = col('what', 1, 'What goes in the zip'), side = h('aside', { class: 'keep-side side-box rise', style: '--i:2' });
  view.append(side, colA, colB);
  if (!S.uniq.length) {
    view.textContent = '';
    view.append(h('p', { class: 'lede keep-none', text: S.files.length ? 'No messages could be read, so there is nothing to keep. What came in says why.' : 'Nothing open yet, so nothing to keep. Choose some mail files at the top of the page.' }));
    return;
  }
  const keptCount = S.uniq.filter(i => S.keep.has(S.msgs[i]._key)).length;
  const shownCount = filtered().length;
  const deletedCount = S.uniq.filter(i => S.msgs[i].flags.deleted).length;
  const which = [['all', 'Everything', S.uniq.length - (S.outputs.deleted ? 0 : deletedCount)],
    ['kept', 'Only the ones marked \u201CKeep a copy\u201D', keptCount],
    ['threads', 'The whole conversations of the marked ones', (() => { const w = new Set(S.uniq.filter(i => S.keep.has(S.msgs[i]._key)).map(i => S.msgs[i]._thread)); return S.uniq.filter(i => w.has(S.msgs[i]._thread)).length; })()],
    ['shown', 'Only what Read is showing now', shownCount]];
  const rg = h('div', { role: 'radiogroup', 'aria-label': 'Which messages to keep' });
  which.forEach(([id, label, n]) => {
    const input = h('input', { type: 'radio', name: 'keepwhich', value: id, checked: S.keepWhich === id ? true : null, disabled: n ? null : true });
    input.addEventListener('change', () => { S.keepWhich = id; renderKeepView(); });
    const hint = id === 'kept' ? (n ? 'Marked while reading.' : 'Open a message in Read and press Keep a copy to mark it.') :
      id === 'threads' ? 'Every reply and earlier message that goes with them, for a full record.' :
      id === 'shown' ? (S.query || S.chip !== 'all' || S.onlyFile !== null ? 'Your search or filter in Read.' : 'Search or filter in Read to narrow this.') : 'Every distinct message in every file, each once.';
    rg.append(h('label', { class: 'choice' }, input, h('b', null, label + ' ', h('span', { class: 'n', text: '(' + n.toLocaleString('en-GB') + ')' })), h('span', { text: hint })));
  });
  colA.append(rg);
  if (deletedCount) {
    const cb = h('input', { type: 'checkbox' });
    cb.checked = !!S.outputs.deleted;
    cb.addEventListener('change', () => { S.outputs.deleted = cb.checked; store.set('outputs', S.outputs); renderKeepView(); });
    colA.append(h('label', { class: 'choice' }, cb, h('b', { text: 'Include ' + plural(deletedCount, 'deleted message') }), h('span', { text: 'Your mail program had deleted these but not yet cleared them from the file.' })));
  }
  const noted = Object.keys(S.why).filter(k => S.dups.has(k)).length;
  colA.append(h('p', { class: 'help', text: noted ? plural(noted, 'message has', 'messages have') + ' a note for the record, printed with it.' : 'You can add a note for the record to any message under it in Read.' }));
  const folders = CC.folderList(S.uniq.map(i => S.msgs[i]));
  if (folders.length > 1) {
    const off = folderOff();
    colA.append(h('h3', { class: 'keep-sub', text: 'From these folders' }));
    const box = h('div', { class: 'folders', role: 'group', 'aria-label': 'Folders to keep' });
    const shownFolders = S.allFolders ? folders : folders.slice(0, 10);
    for (const f of shownFolders) {
      const cb = h('input', { type: 'checkbox' });
      cb.checked = !off.has(f.name);
      cb.addEventListener('change', () => { if (cb.checked) off.delete(f.name); else off.add(f.name); renderKeepView(); });
      box.append(h('label', { class: 'folder' + (f.leftOut ? ' is-junk' : '') }, cb, h('span', { text: f.name }), h('span', { class: 'n', text: f.count.toLocaleString('en-GB') })));
    }
    colA.append(box);
    if (folders.length > 10) colA.append(h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => { S.allFolders = !S.allFolders; renderKeepView(); }, text: S.allFolders ? 'Show fewer folders' : 'Show all ' + folders.length + ' folders' }));
    const junk = folders.filter(f => f.leftOut && off.has(f.name));
    const names = junk.map(f => f.name);
    const named = names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1] : names[0];
    colA.append(h('p', { class: 'help', text: (junk.length ? named + (junk.length === 1 ? ' is' : ' are') + ' left out unless you tick ' + (junk.length === 1 ? 'it' : 'them') +
      ', as spam and deleted mail usually are; a message you marked to keep is kept wherever it is. ' : '') + 'A message filed in several folders is kept once.' }));
  }

  OUTPUTS.forEach(([id, label, hint]) => {
    const cb = h('input', { type: 'checkbox' });
    cb.checked = !!S.outputs[id];
    cb.addEventListener('change', () => { S.outputs[id] = cb.checked; store.set('outputs', S.outputs); renderKeepView(); });
    colB.append(h('label', { class: 'choice' }, cb, h('b', { text: label }), h('span', { text: hint })));
  });
  if (S.outputs.attachments) {
    const sel = h('select', { id: 'keep-scheme', onchange: e => { S.scheme = e.target.value; store.set('scheme', S.scheme); renderKeepView(); } },
      CC.SCHEMES.map(s => h('option', { value: s, selected: S.scheme === s ? true : null, text: SCHEME_TEXT[s][0] })));
    colB.append(h('div', { class: 'field', style: 'margin:6px 12px 0 42px' }, h('label', { for: 'keep-scheme', text: 'Arrange the attachments' }), sel));
  }
  if (S.outputs.eml) {
    const by = h('select', { id: 'keep-emlby', onchange: e => { S.emlBy = e.target.value; store.set('emlBy', S.emlBy); renderKeepView(); } },
      h('option', { value: 'year', selected: S.emlBy !== 'folder' ? true : null, text: 'In a folder for each year' }),
      h('option', { value: 'folder', selected: S.emlBy === 'folder' ? true : null, text: 'In the folders they were filed in' }));
    colB.append(h('div', { class: 'field', style: 'margin:10px 12px 0 42px' }, h('label', { for: 'keep-emlby', text: 'Arrange the .eml files' }), by));
  }

  const msgs = keepIndices().map(i => S.msgs[i]);
  const sum = keepSummary(msgs);
  side.append(h('h2', { class: 'section-title', text: 'Your keepsake' }));
  side.append(h('div', { class: 'tree tree-list', role: 'group', 'aria-label': 'What the zip will hold' },
    h('div', { class: 'tree-root', text: sum.root + '/' }),
    h('ul', null, sum.lines.map(([name, what]) => h('li', null, h('span', { class: 'tree-name', text: name }), h('span', { class: 'tree-what', text: what }))))));
  const any = msgs.length && (S.outputs.archive || S.outputs.eml || S.outputs.attachments || S.outputs.csv || S.outputs.mbox);
  const btn = h('button', { type: 'button', class: 'btn btn-big', disabled: any ? null : true,
    text: any ? 'Make the zip of ' + plural(msgs.length, 'message') : 'Choose something to keep' });
  btn.addEventListener('click', () => makeKeepsake(msgs, sum, btn));
  side.append(btn, h('p', { class: 'help', text: 'About ' + CC.humanSize(Math.round(sum.estimate)) + '. Made here on this device.' }));
  side.append(h('div', { id: 'done-box' }));
  side.append(h('details', { class: 'fold' }, h('summary', { text: 'Print a record instead' }), h('div', { class: 'row' },
    h('button', { type: 'button', class: 'btn btn-line', disabled: msgs.length ? null : true, onclick: () => printRecord(msgs), text: 'Print a record' }),
    h('button', { type: 'button', class: 'btn btn-quiet', disabled: msgs.length ? null : true, onclick: () => saveRecordPage(msgs), text: 'Save the record as a page' })),
    h('p', { class: 'help', text: 'The record lists each message with its sender, date, text and a fingerprint (SHA-256) of every attachment, so you can show later that a copy is unchanged.' })));
  side.append(h('details', { class: 'fold' }, h('summary', { text: 'Carry on another day' }), h('div', { class: 'row' },
    h('button', { type: 'button', class: 'btn btn-quiet', onclick: saveKeepList, text: 'Save the keep list' }),
    h('label', { class: 'btn btn-quiet', for: 'pick', text: 'Open a keep list' })),
    h('p', { class: 'help', text: 'The keep list remembers which messages you marked and your notes, so you can finish another day with the same files.' })));
}

function readmeText(msgs, sum, archives) {
  return [
    'Carbon copy keepsake, made ' + todayStamp(),
    '',
    plural(msgs.length, 'message') + ', oldest first.',
    '',
    S.outputs.archive ? (archives && archives.length > 1 ? 'Mail archive YYYY.html  One page per year. Open one in any web browser to read that year\u2019s messages; attachments open from the folder.' : 'Mail archive.html  Open this in any web browser to read every message. It needs no internet connection.') : '',
    S.outputs.eml ? 'Messages/          One .eml file per message. Double-click one to open it in your mail program.' : '',
    S.outputs.attachments ? 'Attachments/       Every attached file, saved once. ' + SCHEME_TEXT[S.scheme][0] + '.' : '',
    S.outputs.csv ? 'index.csv          A spreadsheet with a row for every message and where it was saved.' : '',
    S.outputs.mbox ? 'Mailboxes/         One mailbox file per folder. Import them into Thunderbird (ImportExportTools NG) or Apple Mail (File, Import Mailboxes).' : '',
    'checksums.sha256   A fingerprint of every file. To show nothing has changed, post the zip back into Carbon copy,',
    '                   on any computer, or in this folder run: shasum -a 256 -c checksums.sha256 (Mac) or sha256sum -c checksums.sha256 (Linux).',
    '',
    'Made on this device. Nothing was uploaded.',
  ].filter((l, k, a) => l || (a[k - 1] && a[k - 1] !== '')).join('\r\n') + '\r\n';
}

const PART_LIMIT = 1800 * 1024 * 1024;

async function makeKeepsake(msgs, sum, btn) {
  btn.disabled = true;
  const root = sum.root;
  const big = msgs.some(m => m.light) || msgs.length > 4000;
  const made = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
  const used = new Set(), savedAs = new Map(), paths = {}, planBy = new Map();
  for (const p of sum.plan) {
    paths[p.sha] = 'Attachments/' + p.path;
    if (!planBy.has(p.msg)) planBy.set(p.msg, []);
    planBy.get(p.msg).push(p);
  }
  // Written as it goes, a file at a time, into parts of under 2 GB.
  let zw = new CC.ZipWriter(), parts = [];
  const sums = [];
  const zips = [], archives = [];
  const add = async (path, data, ms) => {
    if (zw.size > PART_LIMIT) { parts.push(new Blob(zw.finish())); zips.push(new Blob(parts, { type: 'application/zip' })); zw = new CC.ZipWriter(); parts = []; }
    parts.push(new Blob(await zw.add(root + '/' + path, data, ms)));
    sums.push([path, CC.sha256(data)]);
  };
  const state = { budget: big ? 0 : 150 * 1024 * 1024 };
  let rows = [], rowsYear = null;
  const flushArchive = async () => {
    if (!rows.length) return;
    const name = big ? 'Mail archive ' + rowsYear + '.html' : 'Mail archive.html';
    await add(name, CC.utf8Bytes(CC.archiveDocument(rows, { title: 'Kept mail' + (big ? ', ' + rowsYear : '') + ', ' + todayStamp(), made })), Date.now());
    archives.push(name);
    rows = [];
  };
  let t0 = performance.now();
  for (let k = 0; k < msgs.length; k++) {
    const light = msgs[k];
    const m = await loadFull(light);
    const year = m.dateMs === null ? 'undated' : CC.displayDate(m).date.slice(0, 4);
    if (S.outputs.eml) {
      const path = uniqueIn(emlPath(m) + '/' + CC.emlFileName(m), used);
      await add(path, CC.exportEml(m), m.dateMs);
      savedAs.set(light, path);
    }
    if (S.outputs.attachments) {
      for (const p of planBy.get(light) || []) {
        const a = m.attachments.find(x => CC.attachmentSha(x) === p.sha);
        if (a) await add('Attachments/' + p.path, a.data, m.dateMs);
      }
    }
    if (S.outputs.archive) {
      if (big && rowsYear !== null && year !== rowsYear) await flushArchive();
      rowsYear = year;
      rows.push(CC.archiveRow(m, rows.length, { paths, embedLimit: big ? 0 : undefined }, state));
    }
    if (performance.now() - t0 > 30) { progress(k / msgs.length, 'Keeping message ' + (k + 1).toLocaleString('en-GB') + ' of ' + msgs.length.toLocaleString('en-GB')); await pause(); t0 = performance.now(); }
  }
  if (S.outputs.archive) await flushArchive();
  if (S.outputs.csv) await add('index.csv', CC.utf8Bytes(CC.csvIndex(msgs.map(m => ({ msg: m, savedAs: savedAs.get(m) || '', note: S.why[m._key] || '' })))), Date.now());
  if (S.outputs.mbox) {
    // One mailbox file per folder, written as a stream so a huge one never sits in memory.
    const boxNames = new Set();
    const newPart = () => { parts.push(new Blob(zw.finish())); zips.push(new Blob(parts, { type: 'application/zip' })); zw = new CC.ZipWriter(); parts = []; };
    for (const f of sum.folders) {
      const inFolder = msgs.filter(m => CC.folderNames(m).indexOf(f.name) >= 0);
      if (!inFolder.length) continue;
      const base = uniqueIn('Mailboxes/' + CC.folderPath(f.name) + '.mbox', boxNames);
      let piece = 1, data = [], hash = new CC.Sha256(), path = base;
      if (zw.size > PART_LIMIT) newPart();
      zw.start(root + '/' + base, Date.now());
      for (let k = 0; k < inFolder.length; k++) {
        // A folder too big for one part goes on in the next as "Inbox (continued 2).mbox".
        if (zw.size > PART_LIMIT && data.length) {
          parts.push(new Blob(zw.end()), new Blob(data)); data = [];
          sums.push([path, hash.digest()]); hash = new CC.Sha256();
          newPart();
          path = base.replace(/\.mbox$/, ' (continued ' + (++piece) + ').mbox');
          zw.start(root + '/' + path, Date.now());
        }
        const chunk = zw.more(CC.exportMbox([await loadFull(inFolder[k])]));
        hash.update(chunk);
        data.push(chunk);
        if (performance.now() - t0 > 30) { progress(k / inFolder.length, 'Writing the ' + f.name + ' mailbox: ' + (k + 1) + ' of ' + inFolder.length); await pause(); t0 = performance.now(); }
      }
      parts.push(new Blob(zw.end()), new Blob(data));
      sums.push([path, hash.digest()]);
    }
  }
  await add('Read me.txt', CC.utf8Bytes(readmeText(msgs, sum, archives)), Date.now());
  parts.push(new Blob(await zw.add(root + '/' + CC.CHECKSUMS, CC.utf8Bytes(CC.checksumText(sums)), Date.now())));
  parts.push(new Blob(zw.finish()));
  zips.push(new Blob(parts, { type: 'application/zip' }));
  progress(null);
  let size = 0;
  const names = zips.map((z, i) => root + (zips.length > 1 ? ' part ' + (i + 1) + ' of ' + zips.length : '') + '.zip');
  zips.forEach((z, i) => { size += download(names[i], z); });
  btn.disabled = false;
  const done = $('#done-box');
  done.textContent = '';
  const stamp = h('span', { class: 'kept-stamp' + (reduced() ? '' : ' press'), 'aria-hidden': 'true', text: 'KEPT' });
  done.append(h('div', { class: 'done' }, stamp,
    h('h3', null, 'Saved ', zips.length > 1 ? zips.length + ' zips' : names[0].replace(/ [^ ]+$/, ' '), zips.length > 1 ? null : h('span', { class: 'nowrap', text: names[0].split(' ').pop() })),
    h('p', { text: plural(msgs.length, 'message') + (S.outputs.attachments ? ' and ' + plural(sum.plan.length, 'attachment') : '') + ', ' + CC.humanSize(size) + ', in your downloads' +
      (zips.length > 1 ? ', split so no part is over 2 GB. Unzip them all into the same place.' : '.') }),
    h('p', { text: archives.length ? 'Unzip it and open ' + (archives.length > 1 ? 'the Mail archive page for any year' : archives[0]) + ' to read everything in any browser. Copy the folder somewhere it will be backed up.' : 'Unzip it and copy the folder somewhere it will be backed up.' }),
    h('p', { class: 'help', text: 'To prove later that nothing in it has changed, post the zip back through the slot: Carbon copy checks every file against its fingerprint.' })));
  done.scrollIntoView({ behavior: reduced() ? 'auto' : 'smooth', block: 'nearest' });
  toast('Saved ' + (zips.length > 1 ? zips.length + ' zips' : names[0]) + ' (' + CC.humanSize(size) + ').');
}

async function fullsForRecord(msgs) {
  if (msgs.length > 500) { toast('A printed record can hold up to 500 messages. Narrow the list in Read first.'); return null; }
  const out = [];
  for (let k = 0; k < msgs.length; k++) {
    out.push(await loadFull(msgs[k]));
    if (k % 20 === 0) { progress(k / msgs.length, 'Reading message ' + (k + 1) + ' of ' + msgs.length); await pause(); }
  }
  progress(null);
  return out;
}

async function printRecord(list, opts) {
  opts = opts || {};
  const msgs = await fullsForRecord(list);
  if (!msgs) return;
  const area = $('#print-area');
  const notes = msgs.map(m => S.why[m._key] || '');
  area.innerHTML = CC.recordHtml(msgs, { title: opts.title || (msgs.length === 1 ? (msgs[0].subject || 'Email record') : 'Email record'), conversation: !!opts.conversation,
    made: new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }), notes });
  const style = document.createElement('style');
  style.textContent = '@media print{' + PRINT_STYLE + '}';
  area.prepend(style);
  try { window.print(); } catch (e) { saveRecordPage(list); }
}

const PRINT_STYLE = '@page{margin:16mm 15mm 18mm;@bottom-right{content:"Page " counter(page) " of " counter(pages);font:8.5pt Helvetica,Arial,sans-serif;color:#555}}.rec-cut{font-size:9pt;color:#555;font-style:italic}' +
  '.record{font:11pt/1.45 Helvetica,Arial,sans-serif;color:#000}.record h1{font-size:20pt;margin:0 0 4px}.rec-msg{page-break-before:always;border-top:2px solid #000;padding-top:10px}' +
  '.rec-msg h2{font-size:13pt}dl{display:grid;grid-template-columns:110px 1fr;gap:2px 10px;margin:8px 0}dt{font-weight:bold}dd{margin:0}' +
  '.rec-body{white-space:pre-wrap;border-left:3px solid #999;padding-left:10px;margin:10px 0}.mono{font-family:Menlo,Consolas,monospace;font-size:8.5pt;word-break:break-all}' +
  '.rec-atts{border-collapse:collapse;width:100%;font-size:9pt}.rec-atts td,.rec-atts th{border:1px solid #999;padding:3px 6px;text-align:left}';

async function saveRecordPage(list, opts) {
  opts = opts || {};
  const msgs = await fullsForRecord(list);
  if (!msgs) return;
  const notes = msgs.map(m => S.why[m._key] || '');
  const html = CC.recordDocument(msgs, { title: opts.title || 'Email record', conversation: !!opts.conversation, made: new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }), notes });
  const name = CC.safeName((opts.conversation ? opts.title : 'Email record') + ' ' + todayStamp(), 90) + '.html';
  download(name, CC.utf8Bytes(html), 'text/html');
  toast('Saved ' + name + '. Open it and print it, or keep it as it is.');
}

function saveKeepList() {
  const data = { app: 'carbon-copy', version: 1, saved: new Date().toISOString(), keep: Array.from(S.keep), why: S.why, scheme: S.scheme,
    files: S.files.map(f => f.file.name) };
  download('carbon-copy keep list ' + todayStamp() + '.json', CC.utf8Bytes(JSON.stringify(data, null, 1)), 'application/json');
  toast('Saved the keep list: ' + plural(S.keep.size, 'message') + ' marked. Post it through the slot with the same mail files to carry on.');
}
