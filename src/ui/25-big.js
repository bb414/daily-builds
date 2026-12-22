// ---------------------------------------------------------------------------
// Very large mailboxes. A Google Takeout download or an old Thunderbird
// mailbox can be many gigabytes: it is read from disk a slice at a time, only
// a short summary of each message is kept in memory, and a message is read
// again from the file whenever it is opened or saved.

// (Tests make these small through window.CC_TUNE to exercise the same path on small files.)
const TUNE = (typeof window !== 'undefined' && window.CC_TUNE) || {};
const BIG_FILE = TUNE.big || 256 * 1024 * 1024;
const SLICE = TUNE.slice || 16 * 1024 * 1024;
const fullCache = new Map();

async function blobBytes(blob, start, end) {
  return new Uint8Array(await blob.slice(start, end).arrayBuffer());
}

function shortName(name) { return name.split('/').pop(); }

function folderLabel(name) {
  const m = /([^/]+)\.mbox\/mbox$/i.exec(name);
  return m ? m[1] : '';
}

async function readBigMboxBlob(name, blob, label, share) {
  share = share || [0, 1];
  const span = share[1] - share[0];
  const sc = new CC.MboxScanner();
  for (let o = 0; o < blob.size; o += SLICE) {
    sc.push(await blobBytes(blob, o, Math.min(blob.size, o + SLICE)), o);
    progress(share[0] + span * 0.25 * o / blob.size, 'Finding the messages in ' + shortName(name) + ': ' + CC.humanSize(o) + ' of ' + CC.humanSize(blob.size));
  }
  const ranges = sc.finish();
  const messages = [];
  let gmail = false, moz = false;
  let i = 0;
  while (i < ranges.length) {
    const winStart = ranges[i][0];
    let j = i;
    while (j < ranges.length && ranges[j][1] - winStart <= SLICE) j++;
    if (j === i) j = i + 1;
    const buf = await blobBytes(blob, winStart, ranges[j - 1][1]);
    for (let k = i; k < j; k++) {
      const one = CC.mboxMessageBytes(buf, ranges[k][0] - winStart, ranges[k][1] - winStart);
      let full;
      try { full = CC.messageFromMime(one.bytes, { format: 'mbox', fromLineDate: one.fromLineDate }); } catch (e) { continue; }
      if (k === ranges.length - 1 && blob.size && buf[buf.length - 1] !== 10 && !full.flags.cutShort) {
        full.flags.cutShort = true;
        full.notes.push({ code: 'cut-short', text: CC.NOTE_TEXT['cut-short'], extra: '' });
      }
      if (full.threadId) gmail = true;
      if (full.headers.some(x => x.lname === 'x-mozilla-status')) moz = true;
      const light = CC.lightCopy(full, 600);
      light.source = { file: name, index: k, offset: ranges[k][0] };
      light._ref = { blob, start: ranges[k][0], end: ranges[k][1], name };
      if (label && !light.labels.length) light.labels = [label];
      messages.push(light);
    }
    progress(share[0] + span * (0.25 + 0.75 * j / ranges.length), 'Reading message ' + j.toLocaleString('en-GB') + ' of ' + ranges.length.toLocaleString('en-GB') + ' in ' + shortName(name));
    await pause();
    i = j;
  }
  return {
    file: { name, size: blob.size, kind: 'mbox', label: gmail ? 'Google Takeout mailbox' : moz ? 'Thunderbird mailbox' : 'Mailbox', notes: [], error: null,
      children: [], count: messages.length, deleted: messages.filter(m => m.flags.deleted).length, madeBy: gmail ? 'Gmail' : moz ? 'Thunderbird' : '', big: true },
    messages,
  };
}

// A zip too big to load: read its directory from the end of the file, then
// unpack each mail file inside, streaming the large ones into a Blob that
// the browser keeps on disk.
async function readBigZipBlob(name, blob) {
  const base = { name, size: blob.size, kind: 'zip', label: 'Zip of mail', notes: [], error: null, children: [], count: 0, deleted: 0, madeBy: '', big: true };
  const tailStart = Math.max(0, blob.size - 131072);
  let info = CC.zipEndInfo(await blobBytes(blob, tailStart, blob.size), tailStart);
  if (info.zip64At !== undefined) info = CC.zip64EndInfo(await blobBytes(blob, info.zip64At, info.zip64At + 56));
  if (info.error) return { file: Object.assign(base, { error: { code: 'damaged-zip', text: CC.FILE_ERRORS['damaged-zip'] } }), messages: [] };
  const entries = CC.centralDirectory(await blobBytes(blob, info.cdOffset, info.cdOffset + info.cdSize), 0, info.count);
  if (entries.some(e => e.name === '[Content_Types].xml')) return { file: Object.assign(base, { error: { code: 'office', text: CC.FILE_ERRORS.office } }), messages: [] };
  const wanted = entries.filter(e => !e.dir && !/(^|\/)(__MACOSX|\.DS_Store|Info\.plist|table_of_contents)/.test(e.name) &&
    (/\.(mbox|mbx|eml|emlx|msg|dat|zip)$/i.test(e.name) || /\/mbox$/i.test(e.name)));
  let messages = [];
  const total = wanted.reduce((n, e) => n + e.usize, 0) || 1;
  let done = 0;
  for (const e of wanted) {
    const full = name + '/' + e.name;
    const share = [done / total, (done + e.usize) / total];
    done += e.usize;
    if (e.encrypted) { base.notes.push({ code: 'locked-zip', text: CC.NOTE_TEXT['locked-zip'], extra: e.name }); continue; }
    const start = CC.localDataStart(await blobBytes(blob, e.offset, e.offset + 30), e.offset);
    if (start < 0 || (e.method !== 0 && e.method !== 8)) { base.notes.push({ code: 'locked-zip', text: CC.NOTE_TEXT['locked-zip'], extra: e.name }); continue; }
    const packed = blob.slice(start, start + e.csize);
    let inner;
    try {
      if (e.method === 0) inner = packed;
      else {
        const reader = packed.stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
        const parts = [];
        let pending = [], pendingSize = 0, got = 0;
        for (;;) {
          const r = await reader.read();
          if (r.done) break;
          pending.push(r.value); pendingSize += r.value.length; got += r.value.length;
          if (pendingSize >= SLICE) { parts.push(new Blob(pending)); pending = []; pendingSize = 0; }
          progress(0.5 * (share[0] + (share[1] - share[0]) * got / (e.usize || 1)), 'Unpacking ' + shortName(e.name) + ': ' + CC.humanSize(got) + ' of ' + CC.humanSize(e.usize));
        }
        if (pending.length) parts.push(new Blob(pending));
        inner = new Blob(parts);
      }
    } catch (err) { base.notes.push({ code: 'locked-zip', text: 'Part of this zip is damaged, so ' + e.name + ' could not be unpacked.', extra: '' }); continue; }
    const head = await blobBytes(inner, 0, Math.min(inner.size, 65536));
    const kind = CC.sniff(e.name, head);
    let r;
    if (kind === 'mbox' && inner.size > 4 * 1024 * 1024) r = await readBigMboxBlob(full, inner, folderLabel(e.name), [0.5, 1]);
    else if (kind === 'zip' && inner.size > BIG_FILE) r = await readBigZipBlob(full, inner);
    else {
      r = await CC.readFile(full, new Uint8Array(await inner.arrayBuffer()));
      const label = folderLabel(e.name);
      if (label) for (const m of r.messages) if (!m.labels.length) m.labels = [label];
    }
    if (r.file.kind === 'unknown' || r.file.kind === 'empty') continue;
    base.children.push(r.file);
    messages = messages.concat(r.messages);
  }
  base.count = messages.length;
  base.deleted = messages.filter(m => m.flags.deleted).length;
  return { file: base, messages };
}

// The whole message behind a summary, read again from the file.
async function loadFull(m) {
  if (!m.light) return m;
  const bytes = await blobBytes(m._ref.blob, m._ref.start, m._ref.end);
  const one = CC.mboxMessageBytes(bytes, 0, bytes.length);
  const full = CC.messageFromMime(one.bytes, { format: 'mbox', fromLineDate: one.fromLineDate });
  Object.assign(full, { _key: m._key, _file: m._file, _sample: m._sample, _files: m._files, _search: m._search, source: m.source });
  if (!full.labels.length) full.labels = m.labels;
  if (m.flags.cutShort && !full.flags.cutShort) { full.flags.cutShort = true; full.notes.push({ code: 'cut-short', text: CC.NOTE_TEXT['cut-short'], extra: '' }); }
  return full;
}

async function fullOf(m) {
  if (!m.light) return m;
  if (fullCache.has(m)) { const f = fullCache.get(m); fullCache.delete(m); fullCache.set(m, f); return f; }
  const full = await loadFull(m);
  fullCache.set(m, full);
  if (fullCache.size > 12) fullCache.delete(fullCache.keys().next().value);
  return full;
}

// The real attachment (with its bytes) behind a summary's attachment.
async function realAttachment(att, msg) {
  if (att.data) return att;
  const full = await fullOf(msg);
  return full.attachments.find(a => CC.attachmentSha(a) === att._sha) || null;
}
