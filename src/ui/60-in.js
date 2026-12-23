// ---------------------------------------------------------------------------
// What came in: every file, what it turned out to be, and what could not be read

const AWKWARD_HINTS = {
  'old-laptop-thunderbird.mbox': 'an old Thunderbird mailbox with deleted messages still inside, a uuencoded attachment, a damaged one and text with no character set',
  'cut-short.mbox': 'a Takeout mailbox whose download stopped part-way',
  'no-end-boundary.eml': 'a message missing its closing marker, labelled UTF-8 but written in Western European',
  'Receipts export.zip': 'an Apple Mail export, zipped',
  '48213.emlx': 'a single message from Apple Mail\u2019s own folders',
  'secure-message.eml': 'an encrypted message',
  'scan.eml': 'a PDF someone renamed to .eml',
  'Outlook backup.pst': 'an Outlook data file',
  'damaged.msg': 'an Outlook item cut short in transit',
};

function fileState(f) {
  if (f.error) return ['no', 'Could not be read'];
  if (f.check && checkFailed(f.check)) return ['no', 'Keepsake has changed'];
  if (!f.count) return ['no', 'No messages inside'];
  return [f.notes.length ? 'part' : 'ok', plural(f.count, 'message')];
}

function renderInView() {
  const view = $('#view-in');
  view.textContent = '';
  if (!S.files.length) {
    view.append(h('p', { class: 'lede', text: 'Nothing has come in yet. Choose some mail files at the top of the page.' }));
    return;
  }
  const totalDistinct = S.uniq.length, totalAll = S.msgs.length;
  const bad = S.files.filter(f => f.file.error).length;
  const lede = h('p', { class: 'lede rise' },
    h('strong', { text: plural(S.files.length, 'file') }), ' came in, holding ' + plural(totalAll, 'message') +
    (totalAll !== totalDistinct ? ' (' + plural(totalDistinct, 'different one') + ': ' + (totalAll - totalDistinct) + ' turned up in more than one file and ' + (totalAll - totalDistinct === 1 ? 'is' : 'are') + ' kept once)' : '') +
    (bad ? '. ' + plural(bad, 'file') + ' could not be read; the reason is under ' + (bad === 1 ? 'it' : 'each') + '.' : '.'));
  view.append(lede);
  const table = h('table', { class: 'files rise', style: '--i:1' });
  table.append(h('thead', null, h('tr', null, ['File', 'What it is', 'Messages', 'Size', ''].map(t => h('th', { scope: 'col', text: t })))));
  const tb = h('tbody');
  S.files.forEach((rec, fid) => {
    const f = rec.file;
    const [state, stateText] = fileState(f);
    const nameCell = h('td', null, h('div', { class: 'fname' }, h('span', { class: 'state-dot ' + state, role: 'img', 'aria-label': stateText, text: state === 'ok' ? '\u2713' : state === 'part' ? '!' : '\u00D7' }), f.name.split('/').pop()),
      f.name.indexOf('/') >= 0 ? h('div', { class: 'help', style: 'margin:0', text: 'inside ' + f.name.split('/').slice(0, -1).join('/') }) : null);
    if (f.error) nameCell.append(h('p', { class: 'why-not bad', text: f.error.text }));
    if (f.check) {
      const failed = checkFailed(f.check);
      nameCell.append(h('p', { class: 'why-not ' + (f.check.noSums ? '' : failed ? 'bad' : 'good') }, failed ? h('strong', { text: 'Keepsake check: ' }) : 'Keepsake check: ', checkSummary(f.check)));
    }
    const extra = [];
    for (const n of f.notes) extra.push(n.text);
    if (f.deleted) extra.push(plural(f.deleted, 'message was', 'messages were') + ' deleted in your mail program but still in the file; they are listed with a line through them and left out of the keepsake unless you ask.');
    const noteCodes = {};
    rec.messages.forEach(m => m.notes.forEach(n => { if (n.code !== 'deleted' && n.code !== 'tnef-opened' && n.code !== 'rtf-body' && n.code !== 'html-from-rtf') noteCodes[n.code] = (noteCodes[n.code] || 0) + 1; }));
    for (const c in noteCodes) extra.push((rec.messages.length > 1 ? plural(noteCodes[c], 'message') + ': ' : '') + CC.NOTE_TEXT[c]);
    extra.forEach(t => nameCell.append(h('p', { class: 'why-not', text: t })));
    const inside = Array.from(new Set((f.children || []).map(c => c.label.replace(/ \(.*\)$/, ''))));
    const what = h('td', null, f.label + (inside.length ? ' (inside: ' + inside.join(', ') + ')' : '') +
      (f.madeBy && f.kind !== 'msg' && f.kind !== 'tnef' ? ', from ' + f.madeBy : ''));
    const actions = h('td', { class: 'acts' });
    if (f.count) actions.append(h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => readOnly(fid), text: 'Read only these' }));
    if (!S.sampleMode && S.files.length > 1) actions.append(h('button', { type: 'button', class: 'btn btn-quiet', 'aria-label': 'Take out ' + f.name.split('/').pop(), onclick: () => takeOut(fid), text: 'Take out' }));
    tb.append(h('tr', { 'data-fid': fid }, nameCell, what, h('td', { class: 'num', 'data-label': 'Messages', text: f.error ? '0' : String(f.count) }), h('td', { class: 'num', 'data-label': 'Size', text: CC.humanSize(f.size || 0) }), actions));
  });
  table.append(tb);
  view.append(table);
  const box = h('div', { class: 'awkward-box rise', style: '--i:2;margin-top:24px' });
  const haveAwk = S.files.some(f => f.sample && AWKWARD_HINTS[f.file.name]);
  if (S.sampleMode && !haveAwk) {
    box.append(h('h2', { class: 'section-title', text: 'See it cope with awkward files' }),
      h('p', { text: 'Nine more invented files show what happens with the mail people actually have lying around:' }),
      h('ul', { class: 'awkward-list' }, Object.keys(AWKWARD_HINTS).map(k => h('li', null, h('span', { class: 'mono', text: k }), ', ' + AWKWARD_HINTS[k]))),
      h('button', { type: 'button', class: 'btn', onclick: async () => { await loadSamples(true); showView('in'); }, text: 'Add the awkward samples' }));
  } else if (!S.sampleMode) {
    box.append(h('h2', { class: 'section-title', text: 'Your files only' }),
      h('p', { text: 'The sample mail was put away when you opened your own files. Your files stay in this page until you close it.' }),
      h('button', { type: 'button', class: 'btn btn-line', onclick: () => startOver(true), text: 'Close these and show the samples again' }));
  } else {
    box.append(h('h2', { class: 'section-title', text: 'All the samples are in' }),
      h('p', { text: 'Post your own mail through the slot to put the samples away and start on yours.' }));
  }
  view.append(box);
}

function readOnly(fid) {
  clearFilters();
  S.onlyFile = fid;
  const first = filtered()[0];
  if (first !== undefined) S.sel = first;
  renderChips(); renderList(); showView('read'); toViewTop();
}

// One file opened by mistake goes, and the rest stay. Marks and notes are kept, as they are for another day.
function takeOut(fid) {
  const name = S.files[fid].file.name.split('/').pop();
  const reading = S.msgs[S.sel];
  S.files.splice(fid, 1);
  S.msgs = S.msgs.filter(m => m._file !== fid);
  for (const m of S.msgs) if (m._file > fid) m._file--;
  S.files.forEach((r, i) => { r.id = i; });
  S.folderOff = null;
  S.justLoaded = new Set();
  clearFilters();
  rebuildIndex();
  const at = S.msgs.indexOf(reading);
  S.sel = at >= 0 ? copiesOf(at)[0] : S.uniq.length ? S.uniq[0] : null;
  renderAll();
  $('#tab-in').focus({ preventScroll: true });
  toast('Took out ' + name + '. The file itself is untouched.');
}

function startOver(samples) {
  S.files = []; S.msgs = []; S.uniq = []; S.dups = new Map(); S.sel = null; S.nested = [];
  S.sampleMode = false; S.enclOff = new Set(); S.folderOff = null;
  clearFilters();
  if (samples) loadSamples(false).then(() => { selectOpening(); showView('read'); });
  else renderAll();
}
