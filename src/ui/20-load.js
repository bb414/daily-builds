// ---------------------------------------------------------------------------
// Bringing files in: the slot, drag and drop anywhere, and the samples

const MAX_BYTES = 1536 * 1024 * 1024;

function b64ToBytes(s) { return CC.base64Decode(s).bytes; }

async function readOne(name, bytes) {
  const kind = CC.sniff(name, bytes);
  if (kind === 'mbox' && bytes.length > 4 * 1024 * 1024) return readBigMbox(name, bytes);
  return CC.readFile(name, bytes);
}

// Large mailboxes are read a slice at a time so the page stays responsive.
async function readBigMbox(name, bytes) {
  const sc = new CC.MboxScanner();
  const step = 8 * 1024 * 1024;
  for (let o = 0; o < bytes.length; o += step) {
    sc.push(bytes.subarray(o, Math.min(bytes.length, o + step)), o);
    progress(o / bytes.length * 0.2, 'Finding the messages in ' + name + '\u2026');
    await pause();
  }
  const ranges = sc.finish();
  const messages = [];
  let t0 = performance.now();
  for (let i = 0; i < ranges.length; i++) {
    const one = CC.mboxMessageBytes(bytes, ranges[i][0], ranges[i][1]);
    const msg = CC.messageFromMime(one.bytes, { format: 'mbox', fromLineDate: one.fromLineDate });
    msg.source = { file: name, index: i, offset: ranges[i][0] };
    if (!one.endedCleanly && !msg.flags.cutShort) { msg.flags.cutShort = true; msg.notes.push({ code: 'cut-short', text: CC.NOTE_TEXT['cut-short'] }); }
    messages.push(msg);
    if (performance.now() - t0 > 30) {
      progress(0.2 + 0.8 * i / ranges.length, 'Opening message ' + (i + 1).toLocaleString('en-GB') + ' of ' + ranges.length.toLocaleString('en-GB') + ' in ' + name);
      await pause();
      t0 = performance.now();
    }
  }
  const tm = messages.some(m => m.threadId) ? 'Google Takeout mailbox' : messages.some(m => m.headers.some(x => x.lname === 'x-mozilla-status')) ? 'Thunderbird mailbox' : 'Mailbox';
  return {
    file: { name, size: bytes.length, kind: 'mbox', label: tm, notes: [], error: null, children: [], count: messages.length,
      deleted: messages.filter(m => m.flags.deleted).length, madeBy: '' },
    messages,
  };
}

function isKeepList(name, bytes) {
  if (!/\.json$/i.test(name) || bytes.length > 5 * 1024 * 1024) return false;
  const head = CC.latin1(bytes, 0, Math.min(200, bytes.length));
  return /"app"\s*:\s*"carbon-copy"/.test(head);
}

async function addFiles(items, opts) {
  opts = opts || {};
  if (!items.length) return;
  const own = !opts.sample;
  if (own && S.sampleMode) {
    // The samples are put away, with any marks and notes made on them; marks kept from an earlier day stay.
    for (const m of S.msgs) if (m._sample && m._key) { S.keep.delete(m._key); delete S.why[m._key]; }
    saveKeep();
    S.files = S.files.filter(f => !f.sample);
    S.msgs = S.msgs.filter(m => !m._sample);
    S.sampleMode = false;
    S.sel = null; S.keepWhich = 'all';
    S.uniq = []; S.dups = new Map();
    S.msgs.forEach(m => { m._key = undefined; });
  }
  const before = S.msgs.length, filesBefore = S.files.length;
  const uniqBefore = S.uniq.length;
  let firstNew = null, errors = 0, skipped = 0;
  const zips = [];
  for (let k = 0; k < items.length; k++) {
    const it = items[k];
    progress(k / items.length, 'Opening ' + it.name + '\u2026');
    await pause();
    let bytes, r = null;
    if (it.bytes) bytes = it.bytes;
    else if (it.file.size > BIG_FILE) {
      // Too big to hold: a mailbox or zip is read from disk a slice at a time.
      try {
        const kind = CC.sniff(it.name, await blobBytes(it.file, 0, Math.min(it.file.size, 65536)));
        if (kind === 'mbox') r = await readBigMboxBlob(it.name, it.file, folderLabel(it.name));
        else if (kind === 'zip') r = await readBigZipBlob(it.name, it.file);
      } catch (e) {
        r = { file: { name: it.name, size: it.file.size, kind: 'unreadable', label: 'Could not be read', error: { code: 'read', text: 'Your browser stopped reading this file part-way (' + (e && e.message) + ').' }, notes: [], children: [], count: 0 }, messages: [] };
      }
    }
    if (!r && !bytes) {
      if (it.file.size > MAX_BYTES) {
        S.files.push({ file: { name: it.name, size: it.file.size, kind: 'big', label: 'Too big to open here', error: { code: 'too-big',
          text: 'This file is ' + CC.humanSize(it.file.size) + ', more than this page can hold at once. The command-line companion reads files of any size a piece at a time: python -m carboncopy archive "' + it.name + '".' }, notes: [], children: [], count: 0 }, messages: [], sample: false });
        errors++;
        continue;
      }
      try { bytes = new Uint8Array(await it.file.arrayBuffer()); } catch (e) {
        S.files.push({ file: { name: it.name, size: it.file.size, kind: 'unreadable', label: 'Could not be read', error: { code: 'read', text: 'Your browser could not read this file from your device.' }, notes: [], children: [], count: 0 }, messages: [], sample: false });
        errors++;
        continue;
      }
    }
    if (!r) {
      if (isKeepList(it.name, bytes)) { applyKeepList(bytes); continue; }
      if (/(^|\/)(Info\.plist|table_of_contents|\.DS_Store)$/i.test(it.name)) continue;
      try { r = await readOne(it.name, bytes); } catch (e) {
        r = { file: { name: it.name, size: bytes.length, kind: 'unknown', label: 'Could not be read', error: { code: 'crash', text: 'Something in this file stopped it being read (' + (e && e.message) + ').' }, notes: [], children: [], count: 0 }, messages: [] };
      }
    }
    // Inside a whole folder, pictures, PDFs and other files that are not mail are left alone, as in a zip.
    if (!opts.sample && it.name.indexOf('/') >= 0 && ['unknown', 'empty', 'pdf', 'image'].indexOf(r.file.kind) >= 0) { skipped++; continue; }
    const folder = /([^/]+)\.mbox\/mbox$/i.exec(it.name);
    if (folder) for (const m of r.messages) if (!m.labels.length) m.labels = [folder[1]];
    const fid = S.files.length;
    if (r.file.kind === 'zip') zips.push(bytes ? { fid, bytes } : { fid, blob: it.file });
    for (const m of r.messages) { m._file = fid; m._sample = !!opts.sample; S.msgs.push(m); }
    S.files.push({ file: r.file, messages: r.messages, sample: !!opts.sample, id: fid });
    if (r.file.error) errors++;
    if (firstNew === null && r.messages.length) firstNew = S.msgs.length - r.messages.length;
  }
  progress(null);
  let checks = [];
  if (zips.length) { try { checks = await checkKeepsakes(zips); } catch (e) { checks = []; } }
  if (opts.sample) S.sampleMode = true;
  S.justLoaded = new Set();
  S.folderOff = null;
  for (let i = before; i < S.msgs.length; i++) S.justLoaded.add(i);
  rebuildIndex();
  if (firstNew !== null) {
    clearFilters();
    // Files already open add only copies: then the first of them is shown where it already was.
    const fresh = S.uniq.find(i => i >= before);
    S.sel = opts.select !== undefined ? opts.select : fresh !== undefined ? fresh : copiesOf(before)[0];
  }
  renderAll();
  const added = S.msgs.length - before;
  const addedDistinct = S.uniq.length - uniqBefore;
  let rowToShow = -1;
  if (checks.length) {
    const wrong = checks.filter(checkFailed).length;
    toast(wrong ? 'This keepsake does not match its fingerprints' : checks[0].noSums ? 'This part cannot be checked on its own' : 'Checked: nothing in it has changed');
    showView('in');
    rowToShow = S.files.length - 1;
  }
  else if (!opts.sample) {
    if (added) toast((addedDistinct ? 'Opened ' + plural(addedDistinct, 'message') + (added > addedDistinct ? ' (' + (added - addedDistinct) + ' more were copies of ones already here)' : '')
      : 'Those messages were already open, so nothing new was added') + (errors ? '; ' + plural(errors, 'file') + ' could not be read (see What came in)' : '') +
      (skipped ? '; ' + plural(skipped, 'other file') + ' in the folder ' + (skipped === 1 ? 'was' : 'were') + ' not mail and left alone' : ''));
    else if (errors) { toast('That file could not be opened as mail. The reason is under its name.'); showView('in'); rowToShow = S.files.findIndex((r, k) => k >= filesBefore && r.file.error); }
    else if (skipped) toast('Nothing in that folder looked like mail: ' + plural(skipped, 'file was', 'files were') + ' left alone.');
  }
  if (firstNew !== null && !opts.sample && !checks.length) showView('read');
  // The answer may be at the foot of a long list, so that file is brought into view.
  const row = $('#view-in [data-fid="' + rowToShow + '"]');
  if (own && rowToShow > 0 && row) row.scrollIntoView({ behavior: 'auto', block: 'center' });
  else if (own) window.scrollTo({ top: 0, behavior: 'auto' });
}

function applyKeepList(bytes) {
  let data;
  try { data = JSON.parse(new TextDecoder().decode(bytes)); } catch (e) { toast('That keep list could not be read.'); return; }
  const keys = new Set(S.msgs.map(m => m._key));
  let found = 0, missing = 0;
  for (const k of data.keep || []) { if (keys.has(k)) { S.keep.add(k); found++; } else missing++; }
  Object.assign(S.why, data.why || {});
  if (data.scheme && CC.SCHEMES.indexOf(data.scheme) >= 0) S.scheme = data.scheme;
  saveKeep();
  toast('Keep list opened: ' + plural(found, 'message') + ' ticked' + (missing ? '; ' + missing + ' are in files not open yet' : ''));
}

function loadSamples(awkward) {
  let list;
  try { list = JSON.parse($('#samples').textContent); } catch (e) { list = []; }
  const items = list.filter(s => s.awkward === !!awkward).map(s => ({ name: s.name, bytes: b64ToBytes(s.data) }));
  return addFiles(items, { sample: true });
}

function wireIntake() {
  const pick = $('#pick');
  pick.addEventListener('change', () => {
    const items = Array.from(pick.files).map(f => ({ name: f.name, file: f }));
    pick.value = '';
    addFiles(items);
  });
  // A whole folder (an Apple Mail or Thunderbird folder): its inside paths are kept, for the folder names.
  const pickFolder = $('#pick-folder');
  pickFolder.addEventListener('change', () => {
    const items = Array.from(pickFolder.files).map(f => ({ name: f.webkitRelativePath || f.name, file: f }));
    pickFolder.value = '';
    addFiles(items);
  });
  const slot = $('#slot');
  let depth = 0;
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0;
  window.addEventListener('dragenter', e => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth++;
    $('#veil').hidden = false;
    slot.classList.add('is-over');
  });
  window.addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener('dragleave', e => {
    if (!hasFiles(e)) return;
    depth = Math.max(0, depth - 1);
    if (!depth) { $('#veil').hidden = true; slot.classList.remove('is-over'); }
  });
  window.addEventListener('drop', async e => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    $('#veil').hidden = true;
    slot.classList.remove('is-over');
    const items = [];
    const entries = Array.from(e.dataTransfer.items || []).map(it => it.webkitGetAsEntry && it.webkitGetAsEntry()).filter(Boolean);
    if (entries.some(en => en.isDirectory)) {
      for (const en of entries) await walkEntry(en, '', items);
    } else {
      for (const f of Array.from(e.dataTransfer.files)) items.push({ name: f.name, file: f });
    }
    addFiles(items);
  });
}

// A dropped folder (an Apple Mail export, a folder of saved messages) is read whole.
function walkEntry(entry, prefix, items) {
  return new Promise(resolve => {
    if (entry.isFile) {
      entry.file(f => { items.push({ name: prefix + f.name, file: f }); resolve(); }, () => resolve());
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      const all = [];
      const more = () => reader.readEntries(async ents => {
        if (!ents.length) {
          for (const en of all) await walkEntry(en, prefix + entry.name + '/', items);
          resolve();
        } else { all.push(...ents); more(); }
      }, () => resolve());
      more();
    } else resolve();
  });
}
