// ---------------------------------------------------------------------------
// Read: the list of messages, the open message and what came with it

function currentMsg() {
  if (S.nested.length) return S.nested[S.nested.length - 1];
  return S.sel === null || S.sel === undefined || !S.msgs[S.sel] ? null : S.msgs[S.sel];
}

function renderChips() {
  const box = $('#chips');
  box.textContent = '';
  const counts = { all: S.uniq.length, files: 0, kept: 0, deleted: 0 };
  const labels = {};
  for (const i of S.uniq) {
    const m = S.msgs[i];
    if (m._files) counts.files++;
    if (S.keep.has(m._key)) counts.kept++;
    if (m.flags.deleted) counts.deleted++;
    for (const l of m.labels) if (!systemLabel(l)) labels[l] = (labels[l] || 0) + 1;
  }
  const chip = (id, text, n) => h('button', { type: 'button', class: 'chip', 'aria-pressed': S.chip === id ? 'true' : 'false',
    onclick: () => { S.chip = S.chip === id && id !== 'all' ? 'all' : id; S.listLimit = 150; renderChips(); renderList(); } }, text, ' ', h('span', { class: 'n', text: String(n) }));
  box.append(chip('all', 'All', counts.all), chip('files', 'With files', counts.files));
  const multi = Array.from(S.threads ? S.threads.values() : []).filter(l => l.length > 1).length;
  if (multi) {
    box.append(h('button', { type: 'button', class: 'chip', 'aria-pressed': S.grouped ? 'true' : 'false', title: 'Show each conversation once, by its newest message',
      onclick: () => { S.grouped = !S.grouped; S.listLimit = 150; renderChips(); renderList(); } }, 'Conversations', ' ', h('span', { class: 'n', text: String(S.threads.size) })));
  }
  if (counts.kept) box.append(chip('kept', 'Kept', counts.kept));
  if (counts.deleted) box.append(chip('deleted', 'Deleted', counts.deleted));
  // Folders go in one list, spam and trash after the rest.
  const usual = Object.keys(labels).filter(l => !CC.isLeftOut(l)), junk = Object.keys(labels).filter(l => CC.isLeftOut(l));
  usual.sort((a, b) => labels[b] - labels[a]);
  junk.sort();
  const sel = $('#folder-sel');
  sel.textContent = '';
  sel.append(h('option', { value: '', text: 'Any folder' }));
  usual.concat(junk).forEach(l => sel.append(h('option', { value: 'label:' + l, text: l + ' (' + labels[l].toLocaleString('en-GB') + ')' })));
  sel.value = S.chip.startsWith('label:') ? S.chip : '';
  $('#folder-pick').hidden = !usual.length && !junk.length;
  if (S.onlyFile !== null && S.files[S.onlyFile]) {
    box.append(h('button', { type: 'button', class: 'chip', 'aria-pressed': 'true', title: 'Show messages from every file',
      onclick: () => { S.onlyFile = null; renderChips(); renderList(); } }, 'Only ' + S.files[S.onlyFile].file.name.split('/').pop() + ' \u00D7'));
  }
}

function rowMeta(i) {
  const m = S.msgs[i];
  const bits = [];
  if (m._files) bits.push(plural(m._files, 'file'));
  const t = threadOf(i).length;
  if (t > 1) bits.push(t + ' in conversation');
  const c = copiesOf(i).length;
  if (c > 1) bits.push('in ' + c + ' files');
  if (S.keep.has(m._key)) bits.push('kept');
  const folders = CC.folderNames(m);
  const junk = folders.every(CC.isLeftOut) ? 'in ' + folders[0] : '';
  const warn = m.flags.encrypted ? 'encrypted' : m.flags.cutShort ? 'cut short' : m.flags.deleted ? 'deleted' : junk;
  if (!bits.length && !warn) return null;
  return h('span', { class: 'mrow-meta' }, bits.join(' \u00B7 '), warn ? h('span', { class: 'warn', text: (bits.length ? ' \u00B7 ' : '') + warn }) : null);
}

function renderList() {
  const list = filtered();
  const ol = $('#mlist');
  ol.textContent = '';
  const shown = list.slice(0, S.listLimit);
  let k = 0;
  for (const i of shown) {
    const m = S.msgs[i];
    const fresh = S.justLoaded.has(i) && k < 24 && !reduced();
    const row = h('button', {
      type: 'button', class: 'mrow' + (m.flags.deleted ? ' is-deleted' : '') + (fresh ? ' arrive' : ''), 'data-i': i,
      'aria-current': (i === S.sel && !S.nested.length) || (i === S.sel) ? 'true' : null,
      style: fresh ? '--i:' + k : null,
      onclick: () => selectMsg(i),
    },
    h('span', { class: 'mrow-from', text: m.from ? (m.from.name || m.from.address) : '(no sender)' }),
    h('span', { class: 'mrow-date', text: fmtDate(m, true) }),
    h('span', { class: 'mrow-subj', text: m.subject || '(no subject)' }),
    rowMeta(i));
    ol.append(h('li', null, row));
    k++;
  }
  if (list.length > shown.length) {
    ol.append(h('li', { class: 'more-row' }, h('button', { type: 'button', class: 'btn btn-line', onclick: () => { S.listLimit += 300; renderList(); } },
      'Show ' + Math.min(300, list.length - shown.length).toLocaleString('en-GB') + ' more of ' + (list.length - shown.length).toLocaleString('en-GB'))));
  }
  if (!list.length) ol.append(h('li', { class: 'more-row', text: S.uniq.length ? 'Nothing matches. Try fewer words, or press All.' : 'No messages yet.' }));
  const total = S.uniq.length;
  $('#rail-count').textContent = !total ? '' : (list.length === total ? plural(total, 'message') + ', newest first' : list.length.toLocaleString('en-GB') + ' of ' + plural(total, 'message')) +
    (S.sampleMode ? ' \u00B7 sample mail, invented' : '');
  $('#foot-sample').hidden = !S.sampleMode;
  $('#rail-toggle').textContent = plural(list.length, 'message') + (list.length > 1 ? ': choose another' : '');
}

// The opening scene: the sample winmail.dat above the letterbox and the files
// that were inside it below, each showing its own first lines.
function peekLines(att) {
  const text = CC.latin1(att.data, 0, Math.min(att.data.length, 20000));
  if (/\.csv$/i.test(att.name)) return parseCsvRows(text, 5).slice(1).map(r => r[0] + ': ' + r[1]);
  const lines = [];
  text.replace(/\(((?:\\.|[^\\()])*)\) Tj/g, (all, t) => { lines.push(t.replace(/\\(.)/g, '$1')); return all; });
  return lines.slice(1);  // the first line only repeats the file's name
}

function renderScene() {
  document.body.classList.toggle('own', !S.sampleMode);
  const came = $('#came'), outs = $('#outs');
  came.textContent = '';
  outs.textContent = '';
  const m = S.sampleMode ? S.msgs.find(x => x._file === 0 && x.attachments.some(a => a.fromTnef)) : null;
  came.hidden = !m;
  if (!m) return;
  const raw = JSON.parse($('#samples').textContent)[0];
  const bytes = b64ToBytes(raw.data);
  const junk = CC.latin1(bytes, 0, 900).replace(/[^\x21-\x7e\u00a1-\u00ff]+/g, ' ');
  came.append(h('p', { class: 'came-name' }, h('b', { text: raw.name }), ' ' + CC.humanSize(bytes.length)),
    h('p', { class: 'came-say', text: 'All that Gmail would show you' }),
    h('p', { class: 'came-junk', 'aria-hidden': 'true', text: junk }));
  CC.visibleAttachments(m).forEach((a, i) => {
    const b = h('button', { type: 'button', class: 'out', style: '--i:' + i, onclick: () => lookInside(a, b) },
      h('span', { class: 'out-name', text: a.name }),
      h('span', { class: 'out-peek', 'aria-hidden': 'true' }, peekLines(a).map(t => h('span', { text: t }))),
      h('span', { class: 'out-look' }, h('span', { text: 'Look inside' }), h('span', { class: 'mono', text: typeWord(a) + ' ' + CC.humanSize(a.size) })));
    outs.append(h('li', null, b));
  });
}

function selectMsg(i, focusSheet) {
  S.sel = i;
  S.nested = [];
  S.convo = S.grouped && threadOf(i).length > 1 ? S.msgs[i]._thread : null;
  S.justLoaded = new Set();
  $$('#mlist .mrow').forEach(r => r.setAttribute('aria-current', +r.dataset.i === i ? 'true' : 'false'));
  renderSheet(true);
  renderEncl(true);
  const rail = $('.rail');
  if (window.matchMedia('(max-width: 860px)').matches && rail.classList.contains('open')) {
    rail.classList.remove('open');
    $('#rail-toggle').setAttribute('aria-expanded', 'false');
    $('#sheet-wrap').scrollIntoView({ behavior: reduced() ? 'auto' : 'smooth', block: 'start' });
  } else sheetIntoView();
  renderList();
  if (focusSheet) $('#sheet').focus();
}

// A newly opened message starts at its top, not wherever the last one was scrolled to.
function sheetIntoView() {
  const wrap = $('#sheet-wrap');
  if (wrap.getBoundingClientRect().top < 0) wrap.scrollIntoView({ behavior: 'auto', block: 'start' });
}

function addrLine(list) {
  return list.map(a => (a.name || a.address) + (a.name && a.address ? ' <' + a.address + '>' : '')).join(', ');
}

function stampFor(m) {
  if (m.format === 'tnef' || m.attachments.some(a => a.fromTnef)) return 'winmail.dat opened';
  if (m.format === 'msg') return 'Outlook .msg opened';
  if (m.flags.encrypted) return 'Encrypted';
  return '';
}

// A summary from a very large mailbox is read again from its file first.
function shown(after) {
  const base = currentMsg();
  if (!base || !base.light) return base;
  if (fullCache.has(base)) return fullCache.get(base);
  fullOf(base).then(() => { if (currentMsg() === base) after(); }).catch(() => {});
  return undefined;
}

function renderSheet(arrive) {
  const sheet = $('#sheet');
  const wrap = $('#sheet-wrap');
  if (S.convo && !S.nested.length && currentMsg()) { renderConversation(arrive); return; }
  const m = shown(() => { renderSheet(arrive); renderEncl(arrive); });
  if (m === undefined) {
    sheet.textContent = '';
    sheet.append(h('div', { class: 'empty-sheet' }, h('p', { text: 'Reading this message from ' + shortName(currentMsg()._ref.name) + '\u2026' })));
    return;
  }
  sheet.textContent = '';
  sheet.classList.remove('arrive');
  sheet.setAttribute('tabindex', '-1');
  const crumb = $('#crumb');
  if (!m) {
    wrap.classList.remove('has-copies');
    crumb.hidden = true;
    sheet.append(h('div', { class: 'empty-sheet' }, h('h2', { text: S.files.length ? 'Nothing to read in these files' : 'Nothing open yet' }),
      h('p', { text: S.files.length ? 'None of the files you posted held a message that could be read. What came in says why for each one.' : 'Choose a mail file at the top of the page, or drop one anywhere on the page.' }),
      S.files.length ? h('button', { type: 'button', class: 'btn', onclick: () => showView('in'), text: 'See what came in' }) : null));
    return;
  }
  if (S.nested.length) {
    crumb.hidden = false;
    crumb.textContent = '';
    const parent = S.nested.length > 1 ? S.nested[S.nested.length - 2] : S.msgs[S.sel];
    crumb.append('This message was attached to \u201C' + (parent.subject || '(no subject)') + '\u201D. ',
      h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => { S.nested.pop(); renderSheet(true); renderEncl(true); }, text: 'Back to it' }));
  } else crumb.hidden = true;
  const copies = S.nested.length ? [S.sel] : copiesOf(S.sel);
  wrap.classList.toggle('has-copies', copies.length > 1);
  const stamp = stampFor(m);
  const top = h('div', { class: 'sheet-top' + (stamp ? ' has-stamp' : '') });
  if (stamp) top.append(h('span', { class: 'stamp', text: stamp }));
  const dl = h('dl', { class: 'memo' });
  const row = (label, value, cls) => { if (value) dl.append(h('dt', { text: label }), h('dd', { class: cls || null }, value)); };
  if (m.from) row('from', h('span', null, m.from.name || m.from.address, m.from.name && m.from.address ? h('span', { class: 'who-addr', text: ' <' + m.from.address + '>' }) : null));
  else row('from', '(no sender)');
  row('to', addrLine(m.to));
  row('cc', addrLine(m.cc));
  row('bcc', addrLine(m.bcc));
  row('date', fmtDate(m));
  row('re', m.subject || '(no subject)', 're');
  top.append(dl);
  const notes = h('ul', { class: 'sheet-notes' });
  for (const n of m.notes) notes.append(h('li', { class: /encrypted|rights-protected|cut-short/.test(n.code) ? 'stop' : null, text: n.text + (n.extra ? ' (' + n.extra + ')' : '') }));
  if (copies.length > 1) {
    const names = Array.from(new Set(copies.filter(j => j !== S.sel).map(j => S.files[S.msgs[j]._file].file.name.split('/').pop())));
    notes.append(h('li', { text: 'The same message is also in ' + names.join(', ') + '. It is listed and kept once.' }));
  }
  if (m.calendar.length) {
    const ev = m.calendar[0];
    const when = ev.start && ev.start.ms !== null ? new Date(ev.start.ms).toLocaleString('en-GB', LONG_DATE) : ev.start ? ev.start.text : '';
    notes.append(h('li', { text: 'Invitation: ' + (ev.summary || 'an event') + (when ? ', ' + when : '') + (ev.location ? ', ' + ev.location : '') + '. Save invite.ics to add it to your calendar.' }));
  }
  if (notes.childNodes.length) top.append(notes);
  const thread = S.nested.length ? [] : threadOf(S.sel);
  if (thread.length > 1) {
    const first = S.msgs[thread[0]], last = S.msgs[thread[thread.length - 1]];
    top.append(h('p', { class: 'convo-bar' }, h('span', { text: 'Part of a conversation of ' + thread.length + ' messages' +
      (first.dateMs !== null && last.dateMs !== null ? (fmtDate(first, true) === fmtDate(last, true) ? ', all on ' + fmtDate(first, true) : ', ' + fmtDate(first, true) + ' to ' + fmtDate(last, true)) : '') + '.' }),
      h('button', { type: 'button', class: 'btn btn-line', onclick: () => { S.convo = S.msgs[S.sel]._thread; renderSheet(true); renderEncl(true); sheetIntoView(); }, text: 'Read the whole conversation' })));
  }
  sheet.append(top);
  const allow = S.remote.has(m._key || m.messageId);
  const fd = CC.frameDoc(m, { allowRemote: allow });
  if (fd.stats.remote && !allow) {
    top.append(h('p', { class: 'remote-bar' }, h('span', { text: plural(fd.stats.remote, 'picture') + ' from the web ' + (fd.stats.remote === 1 ? 'is' : 'are') + ' held back' +
      (fd.stats.tracking ? ', including ' + plural(fd.stats.tracking, 'tracking pixel') + ' that would tell the sender you opened this' : '') + '.' }),
      h('button', { type: 'button', class: 'btn btn-line', onclick: () => { S.remote.add(m._key || m.messageId); renderSheet(false); }, text: 'Show the pictures' })));
  }
  const frame = h('iframe', { class: 'mailframe', title: 'The message itself', sandbox: 'allow-same-origin allow-popups allow-popups-to-escape-sandbox', referrerpolicy: 'no-referrer' });
  frame.srcdoc = fd.doc;
  frame.addEventListener('load', () => fitFrame(frame));
  sheet.append(frame);
  const foot = h('div', { class: 'sheet-foot' });
  if (!S.nested.length) {
    const kept = S.keep.has(m._key);
    foot.append(h('button', { type: 'button', class: 'btn btn-line keep-toggle', 'aria-pressed': kept ? 'true' : 'false',
      onclick: e => { toggleKeep(m._key); e.currentTarget.setAttribute('aria-pressed', S.keep.has(m._key) ? 'true' : 'false'); e.currentTarget.textContent = S.keep.has(m._key) ? 'Kept \u2713' : 'Keep a copy'; },
      text: kept ? 'Kept \u2713' : 'Keep a copy' }));
  }
  foot.append(h('button', { type: 'button', class: 'btn btn-line', onclick: () => saveEml(m), text: 'Save as .eml' }),
    h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => printRecord([m]), text: 'Print this one' }));
  if (!S.nested.length) {
    const why = h('textarea', { class: 'why', id: 'why', placeholder: 'For example: proof the deposit was agreed in full', 'aria-label': 'Note for the record' });
    why.value = S.why[m._key] || '';
    why.addEventListener('input', () => { if (why.value.trim()) S.why[m._key] = why.value; else delete S.why[m._key]; saveKeep(); });
    foot.append(h('details', { open: S.why[m._key] ? true : null }, h('summary', { text: 'Note for the record (printed with it)' }), why));
  }
  const headers = m.headers && m.headers.length ? m.headers.map(x => x.name + ': ' + x.value).join('\n') : 'This message came from an Outlook file, which keeps its details as properties rather than headers.' + (m.messageClass ? '\nOutlook item type: ' + m.messageClass : '');
  foot.append(h('details', null, h('summary', { text: 'Every header, as sent' }), h('pre', { class: 'raw', text: headers })));
  sheet.append(foot);
  if (arrive && !reduced()) { void sheet.offsetWidth; sheet.classList.add('arrive'); }
}

function fitFrame(frame) {
  try {
    const doc = frame.contentDocument;
    const set = () => { frame.style.height = Math.max(110, Math.min(doc.documentElement.scrollHeight + 4, 20000)) + 'px'; };
    set();
    Array.from(doc.images || []).forEach(img => img.addEventListener('load', set));
    setTimeout(set, 300);
  } catch (e) { frame.style.height = '560px'; }
}

function toggleKeep(key) {
  if (S.keep.has(key)) S.keep.delete(key); else S.keep.add(key);
  saveKeep();
  renderChips();
  renderList();
  updateCounts();
}

function saveEml(m) {
  const data = CC.exportEml(m);
  const name = CC.emlFileName(m);
  download(name, data, 'message/rfc822');
  toast('Saved ' + name + '. It opens in Outlook, Apple Mail, Thunderbird or by double-clicking.');
}

function ringSvg() {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'ring');
  svg.setAttribute('viewBox', '0 0 60 44');
  svg.setAttribute('width', '46');
  svg.setAttribute('height', '34');
  svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', 'M38 6C26 2 7 6 5 20c-2 14 18 21 33 18 15-3 20-14 14-24C48 6 36 3 24 6c-6 2-9 4-11 7');
  svg.style.setProperty('--len', '150');
  svg.append(p);
  return svg;
}

function attSlip(att, m, i, opts) {
  opts = opts || {};
  const kind = kindOf(att);
  const li = h('li', { class: 'slip' + (opts.arrive ? ' arrive' : ''), style: opts.arrive ? '--i:' + i : null });
  li.append(h('div', { class: 'slip-name', text: att.name }),
    h('div', { class: 'slip-meta', text: typeWord(att) + ' \u00B7 ' + CC.humanSize(att.size) + (att.fromTnef && opts.from ? ' \u00B7 was inside winmail.dat' : '') }));
  if (opts.from) li.append(h('div', { class: 'slip-from', text: opts.from }));
  if (att.data && kind === 'Pictures' && att.size < 6 * 1024 * 1024 && /^image\/(png|jpe?g|gif|webp)/.test(att.type)) {
    const url = URL.createObjectURL(new Blob([att.data], { type: att.type }));
    li.append(h('img', { class: 'slip-thumb', src: url, alt: 'Preview of ' + att.name }));
  }
  const acts = h('div', { class: 'slip-acts' });
  const real = async () => realAttachment(att, m);
  acts.append(h('button', { type: 'button', class: 'btn', onclick: async () => { const a = await real(); if (a) saveAtt(a); }, text: 'Save' }));
  if (att.nested || att.hasNested) acts.append(h('button', { type: 'button', class: 'btn btn-line', onclick: async () => { const a = await real(); if (a && a.nested) openNested(a.nested, m); }, text: 'Read it' }));
  else if (canLook(att)) acts.append(h('button', { type: 'button', class: 'btn btn-line', onclick: async e => { const t = e.currentTarget; const a = await real(); if (a) lookInside(a, t); }, text: 'Look inside' }));
  li.append(acts);
  return li;
}

function renderEncl(arrive) {
  const box = $('#encl');
  box.textContent = '';
  if (S.convo && !S.nested.length && currentMsg()) { renderConvoEncl(box); return; }
  const m = shown(() => {});
  if (!m) return;
  const vis = CC.visibleAttachments(m);
  box.classList.toggle('has-tnef', vis.some(a => a.fromTnef));
  const head = h('h2', { class: 'encl-head' }, 'Enclosures ');
  const count = h('span', { class: 'count', text: String(vis.length) });
  head.append(count);
  box.append(head);
  const fromTnef = vis.filter(a => a.fromTnef).length;
  if (fromTnef) {
    const r = ringSvg();
    r.style.left = '-14px'; r.style.top = '-6px';
    count.style.position = 'relative';
    count.style.marginLeft = '0.4em';  // room for the ring, clear of the word
    count.append(r);
    box.append(h('p', { class: 'encl-intro', text: plural(fromTnef, 'file was', 'files were') + ' wrapped inside winmail.dat. Mail programs other than Outlook show only that one unreadable file.' }));
  } else if (vis.length) {
    box.append(h('p', { class: 'encl-intro', text: vis.length === 1 ? 'One file came with this message.' : vis.length + ' files came with this message.' }));
  } else {
    box.append(h('p', { class: 'encl-none', text: m.flags.encrypted ? 'Anything attached is locked inside the encryption.' : 'Nothing was attached to this message.' }));
  }
  const ul = h('ul', { class: 'slips' });
  vis.forEach((a, i) => ul.append(attSlip(a, m, i, { arrive: arrive && !reduced() })));
  box.append(ul);
  const acts = h('div', { class: 'encl-actions' });
  if (vis.length > 1) acts.append(h('button', { type: 'button', class: 'btn', onclick: () => saveMessageZip(m), text: 'Save all ' + vis.length + ' as a zip' }));
  const hiddenOnes = m.attachments.filter(a => a.hidden);
  if (hiddenOnes.length) {
    acts.append(h('details', null, h('summary', { text: 'Also in the message (' + hiddenOnes.length + ')' }),
      h('ul', { class: 'slips' }, hiddenOnes.map((a, i) => attSlip(a, m, i, {})))));
  }
  box.append(acts);
}

function openNested(msg, from) {
  if (from && S.sel !== null && from !== currentMsg() && S.msgs.indexOf(from) >= 0) { S.sel = S.msgs.indexOf(from); S.nested = []; showView('read'); }
  S.nested.push(msg);
  renderSheet(true);
  renderEncl(true);
  $('#sheet-wrap').scrollIntoView({ behavior: reduced() ? 'auto' : 'smooth', block: 'nearest' });
}

function saveAtt(att) {
  download(CC.safeName(att.name, 120), att.data, att.type);
  toast('Saved ' + att.name + ' (' + CC.humanSize(att.size) + ') to your downloads.');
}

async function saveMessageZip(m) {
  const vis = CC.visibleAttachments(m);
  const used = new Set();
  const entries = vis.map(a => ({ path: uniqueIn(CC.safeName(a.name, 120), used), data: a.data, ms: m.dateMs }));
  const chunks = await CC.writeZip(entries);
  const name = CC.safeName((m.subject || 'attachments').slice(0, 60), 70) + ' attachments.zip';
  const size = download(name, chunks, 'application/zip');
  toast('Saved ' + name + ': ' + plural(vis.length, 'file') + ', ' + CC.humanSize(size) + '.');
}

function uniqueIn(name, used) {
  let p = name, n = 2;
  const m = /^(.*?)(\.[A-Za-z0-9]{1,5})?$/.exec(name);
  while (used.has(p.toLowerCase())) p = m[1] + ' (' + (n++) + ')' + (m[2] || '');
  used.add(p.toLowerCase());
  return p;
}

// --- looking inside an attachment without saving it -----------------------

function canLook(att) {
  const k = kindOf(att);
  return k === 'Pictures' || /\.(pdf|txt|csv|tsv|ics|docx|md|json|xml|html?)$/i.test(att.name) || /^text\//.test(att.type) || /pdf/.test(att.type);
}

function parseCsvRows(text, max) {
  const rows = [];
  let row = [], cell = '', q = false;
  const delim = (text.split('\n')[0].match(/;/g) || []).length > (text.split('\n')[0].match(/,/g) || []).length ? ';' : ',';
  for (let i = 0; i < text.length && rows.length < max; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += c; continue; }
    if (c === '"') q = true;
    else if (c === delim) { row.push(cell); cell = ''; }
    else if (c === '\n') { row.push(cell.replace(/\r$/, '')); rows.push(row); row = []; cell = ''; }
    else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

let lookReturn = null;
async function lookInside(att, origin) {
  const look = $('#look'), body = $('#look-body');
  body.textContent = '';
  $('#look-title').textContent = att.name;
  const n = att.name.toLowerCase();
  const url = URL.createObjectURL(new Blob([att.data], { type: att.type || 'application/octet-stream' }));
  if (kindOf(att) === 'Pictures') body.append(h('img', { src: url, alt: att.name }));
  else if (/\.pdf$/.test(n) || /pdf/.test(att.type)) {
    body.append(h('iframe', { src: url, title: att.name }),
      h('p', { class: 'help', text: 'If the PDF does not show here, your browser is keeping it out of this frame: save it and open it instead.' }));
  } else if (/\.docx$/.test(n)) {
    body.append(h('p', { class: 'help', text: 'The words of this Word document, without its layout:' }));
    try {
      const z = CC.listZip(att.data);
      const e = z.entries.find(x => x.name === 'word/document.xml');
      const xml = new TextDecoder().decode(await CC.zipEntryData(att.data, e));
      const paras = xml.split(/<\/w:p>/).map(p => p.replace(/<w:tab\/>/g, '\t').replace(/<[^>]+>/g, '')).map(t => t.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'")).filter(t => t.trim());
      paras.forEach(p => body.append(h('p', { text: p })));
    } catch (e) { body.append(h('p', { text: 'This Word file could not be opened here. Save it and open it in Word, Pages or LibreOffice.' })); }
  } else {
    const text = CC.decodeText(att.data.subarray(0, 400000), '').text;
    if (/\.(csv|tsv)$/.test(n) || /csv/.test(att.type)) {
      const rows = parseCsvRows(text, 200);
      const table = h('table', { class: 'csv-table' });
      rows.forEach((r, k) => table.append(h('tr', null, r.map(c => h(k === 0 ? 'th' : 'td', { text: c })))));
      body.append(table);
    } else body.append(h('pre', { text: text }));
  }
  lookReturn = origin || document.activeElement;
  look.hidden = false;
  $$('body > *').forEach(el => { if (el !== look && el.id !== 'toast') el.inert = true; });
  const box = $('#look-box');
  if (origin && !reduced()) {
    const r = origin.getBoundingClientRect(), b = box.getBoundingClientRect();
    box.style.setProperty('--ox', (r.left + r.width / 2 - b.left) + 'px');
    box.style.setProperty('--oy', (r.top + r.height / 2 - b.top) + 'px');
    look.classList.remove('opening'); void look.offsetWidth; look.classList.add('opening');
  }
  $('#look-close').focus();
  look._url = url;
  look._att = att;
}

function closeLook() {
  const look = $('#look');
  if (look.hidden) return;
  look.hidden = true;
  $$('body > *').forEach(el => { el.inert = false; });
  look.classList.remove('opening');
  if (look._url) setTimeout(() => URL.revokeObjectURL(look._url), 1000);
  $('#look-body').textContent = '';
  look._att = null;
  if (lookReturn && lookReturn.focus) lookReturn.focus();
}

// --- a whole conversation, oldest first, each sheet showing only what is new --

async function renderConversation(arrive) {
  const sheet = $('#sheet');
  const key = S.convo;
  const list = threadOf(S.sel);
  sheet.textContent = '';
  sheet.classList.remove('arrive');
  $('#sheet-wrap').classList.toggle('has-copies', true);
  $('#crumb').hidden = true;
  const newest = list.filter(i => S.msgs[i].dateMs !== null).pop();
  const subject = CC.conversationSubject(S.msgs[newest === undefined ? list[list.length - 1] : newest].subject);
  const head = h('div', { class: 'sheet-top convo-head' },
    h('h2', { class: 'convo-title' }, 'Conversation: ' + subject, ' ', h('span', { class: 'n', text: '(' + list.length + ' messages)' })),
    h('div', { class: 'row' },
      h('button', { type: 'button', class: 'btn btn-line', onclick: () => { S.convo = null; renderSheet(true); renderEncl(false); sheetIntoView(); }, text: 'Back to the single message' }),
      h('button', { type: 'button', class: 'btn btn-line', onclick: () => printRecord(list.map(i => S.msgs[i]), { conversation: true, title: 'Conversation: ' + subject }), text: 'Print the conversation' }),
      h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => saveRecordPage(list.map(i => S.msgs[i]), { conversation: true, title: 'Conversation: ' + subject }), text: 'Save it as a page' }),
      h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => { list.forEach(i => S.keep.add(S.msgs[i]._key)); saveKeep(); renderChips(); renderList(); updateCounts(); toast('Marked all ' + list.length + ' messages to keep.'); }, text: 'Keep all ' + list.length })),
    h('p', { class: 'help', text: 'Each message shows only what its sender added; the earlier messages they quoted are folded away under it.' }));
  sheet.append(head);
  const stack = h('ol', { class: 'convo' });
  sheet.append(stack);
  const fulls = [];
  for (let k = 0; k < list.length && k < 300; k++) {
    fulls.push(S.msgs[list[k]].light ? await fullOf(S.msgs[list[k]]) : S.msgs[list[k]]);
    if (S.convo !== key) return;
  }
  fulls.forEach((m, k) => {
    const split = CC.quotedSplit(m.text || '', m.subject);
    const li = h('li', { class: 'csheet' + (list[k] === S.sel ? ' is-current' : '') + (arrive && !reduced() ? ' rise' : ''), style: arrive && !reduced() ? '--i:' + Math.min(k, 12) : null });
    li.append(h('div', { class: 'csheet-head' },
      h('strong', { text: m.from ? (m.from.name || m.from.address) : '(no sender)' }),
      h('span', { class: 'mono csheet-date', text: fmtDate(m) })));
    if (m.to.length) li.append(h('div', { class: 'csheet-to', text: 'to ' + addrLine(m.to) }));
    li.append(h('div', { class: 'csheet-text', text: split.fresh || '(no text)' }));
    if (split.quoted) li.append(h('details', null, h('summary', { text: 'Quoted from earlier (' + plural(split.quoted.split('\n').length, 'line') + ')' }), h('div', { class: 'csheet-text quoted', text: split.quoted })));
    const vis = CC.visibleAttachments(m);
    if (vis.length) {
      li.append(h('ul', { class: 'csheet-files' }, vis.map(a => h('li', null,
        h('button', { type: 'button', class: 'btn btn-quiet', onclick: () => saveAtt(a), text: a.name }), ' ', h('span', { class: 'mono', text: CC.humanSize(a.size) })))));
    }
    li.append(h('button', { type: 'button', class: 'btn btn-quiet csheet-open', onclick: () => { S.convo = null; selectMsg(list[k]); }, text: 'Open this one on its own' }));
    stack.append(li);
  });
  if (list.length > 300) stack.append(h('li', { class: 'csheet', text: 'The first 300 messages are shown; print or keep to include the rest.' }));
}

// Beside a conversation: every file sent in it, oldest first, each once.
function renderConvoEncl(box) {
  const list = threadOf(S.sel);
  const seen = new Set(), items = [];
  for (const i of list) {
    const m = S.msgs[i];
    for (const a of CC.visibleAttachments(m)) {
      const sha = CC.attachmentSha(a);
      if (!seen.has(sha)) { seen.add(sha); items.push([a, m]); }
    }
  }
  const head = h('h2', { class: 'encl-head' }, 'Enclosures ', h('span', { class: 'count', text: String(items.length) }));
  box.append(head, h('p', { class: items.length ? 'encl-intro' : 'encl-none',
    text: items.length ? 'Every file sent in this conversation, each once, oldest first.' : 'Nothing was attached anywhere in this conversation.' }));
  const ul = h('ul', { class: 'slips' });
  items.forEach(([a, m], k) => ul.append(attSlip(a, m, k, { from: (m.from ? (m.from.name || m.from.address) : 'unknown') + ', ' + fmtDate(m, true) })));
  box.append(ul);
}
