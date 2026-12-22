// ---------------------------------------------------------------------------
// What a file is, reading it, and summing up what came out

const FILE_ERRORS = {
  'pst': 'This is an Outlook data file (.pst or .ost): a whole mailbox in Outlook\u2019s private database format, which this tool does not read. In Outlook, select the messages you want and drag them into a folder on your computer; they are saved as .msg files you can drop here.',
  'olm': 'This is an Outlook for Mac archive (.olm), which this tool does not read. In Outlook for Mac, select the messages and drag them to a folder in Finder; they are saved as .eml files you can drop here.',
  'damaged-msg': 'This Outlook item is damaged',
  'not-msg': 'This is an older Microsoft Office document (Word, Excel or PowerPoint 97 to 2003), not an email.',
  'office': 'This is a Word, Excel or PowerPoint file, not an email.',
  'pdf': 'This is a PDF document, not an email, whatever its name says.',
  'image': 'This is a picture, not an email.',
  'p7m': NOTE_TEXT.encrypted,
  'empty': 'This file is empty.',
  'unknown': 'This does not look like an email file. Carbon copy reads .eml, .msg, winmail.dat, .mbox, .emlx and zips of them.',
  'damaged-zip': 'This zip is damaged or incomplete, so its contents could not be listed.',
  'too-big': 'This file is too big to open in one go here.',
};

function fileError(code, detail) {
  let text = FILE_ERRORS[code] || code;
  if (code === 'damaged-msg') text += (detail ? ': ' + detail : '') + '. Ask the sender to send it again, or to forward the email itself rather than attaching it.';
  return { code, text };
}

function sniff(name, bytes) {
  const lname = (name || '').toLowerCase();
  if (!bytes.length) return 'empty';
  if (startsWithBytes(bytes, CFB_SIG)) return 'msg';
  if (bytes.length >= 4 && u32(bytes, 0) === 0x223E9F78) return 'tnef';
  if (startsWithBytes(bytes, [0x21, 0x42, 0x44, 0x4E])) return 'pst';
  if (startsWithBytes(bytes, [0x50, 0x4B, 0x03, 0x04]) || startsWithBytes(bytes, [0x50, 0x4B, 0x05, 0x06])) return 'zip';
  if (startsWithBytes(bytes, [0x25, 0x50, 0x44, 0x46])) return 'pdf';
  if (startsWithBytes(bytes, [0x89, 0x50, 0x4E, 0x47]) || startsWithBytes(bytes, [0xFF, 0xD8, 0xFF]) || startsWithBytes(bytes, [0x47, 0x49, 0x46, 0x38])) return 'image';
  if (bytes[0] === 0x30 && (bytes[1] === 0x80 || bytes[1] === 0x82 || bytes[1] === 0x83) && /\.p7m$/.test(lname)) return 'p7m';
  const head = latin1(bytes, 0, Math.min(bytes.length, 8192));
  if (/^\s*\d+\s*\r?\n[!-9;-~]+:/.test(head) || /\.emlx$/.test(lname)) return 'emlx';
  if (looksLikeMbox(bytes)) return 'mbox';
  const block = head.split(/\r?\n\r?\n/)[0];
  const known = (block.match(/^(from|to|subject|date|received|message-id|mime-version|content-type|return-path|delivered-to|cc|reply-to|x-mailer|sender):/gim) || []).length;
  if (known >= 2) return 'eml';
  if (/\.(eml|mbox|mbx|msg)$/.test(lname) && known >= 1) return 'eml';
  return 'unknown';
}

const KIND_LABEL = {
  eml: 'Email file', mbox: 'Mailbox', emlx: 'Apple Mail message', msg: 'Outlook message', tnef: 'Outlook winmail.dat',
  zip: 'Zip of mail', pst: 'Outlook data file', pdf: 'PDF', image: 'Picture', p7m: 'Encrypted message', unknown: 'Not mail', empty: 'Empty file',
};

function mailboxLabel(messages) {
  if (messages.some(m => m.threadId || m.labels.length && m.headers.some(h => h.lname === 'x-gmail-labels'))) return 'Google Takeout mailbox';
  if (messages.some(m => m.headers.some(h => h.lname === 'x-mozilla-status'))) return 'Thunderbird mailbox';
  return 'Mailbox';
}

function madeBy(msg) {
  const m = msg.mailer || '';
  if (msg.format === 'msg' || msg.format === 'tnef' || /outlook/i.test(m)) return 'Outlook';
  if (/thunderbird/i.test(m)) return 'Thunderbird';
  if (/apple mail|iphone mail/i.test(m) || msg.format === 'emlx') return 'Apple Mail';
  if (msg.threadId) return 'Gmail';
  return m ? m.split(/[\s(/]/)[0] : '';
}

async function readFile(name, bytes, opts) {
  opts = opts || {};
  const kind = sniff(name, bytes);
  const file = { name, size: bytes.length, kind, label: KIND_LABEL[kind] || kind, notes: [], error: null, children: [], count: 0, deleted: 0 };
  let messages = [];
  try {
    if (kind === 'eml') {
      const msg = messageFromMime(bytes, { format: 'eml' });
      messages = [msg];
      file.label = 'Email file (.eml)';
    } else if (kind === 'mbox') {
      messages = readMbox(bytes, name);
      file.label = mailboxLabel(messages);
    } else if (kind === 'emlx') {
      messages = [readEmlx(bytes, name)];
      file.label = 'Apple Mail message (.emlx)';
    } else if (kind === 'msg') {
      messages = [readMsg(bytes)];
      file.label = 'Outlook message (.msg)';
    } else if (kind === 'tnef') {
      const t = readTnef(bytes);
      const msg = tnefToMessage(t);
      msg.attachments.forEach(a => { a.fromTnef = true; });
      addNote(msg, 'tnef-opened');
      messages = [msg];
      file.label = 'Outlook winmail.dat (TNEF)';
    } else if (kind === 'zip') {
      const z = listZip(bytes);
      if (z.error) file.error = fileError('damaged-zip');
      else if (z.entries.some(e => e.name === '[Content_Types].xml')) file.error = fileError('office');
      else if (z.entries.some(e => /\.olm$/i.test(name) || /^(Accounts|Local)\/.*\.xml$/i.test(e.name)) && !z.entries.some(e => /\.(eml|mbox|msg)$|\/mbox$/i.test(e.name))) file.error = fileError('olm');
      else {
        file.label = 'Zip of mail';
        for (const e of z.entries) {
          if (e.dir || /(^|\/)(__MACOSX|\.DS_Store)/.test(e.name)) continue;
          if (e.encrypted) { file.notes.push(note('locked-zip')); continue; }
          let data;
          try { data = await zipEntryData(bytes, e); } catch (err) { file.notes.push(note('locked-zip')); continue; }
          const inner = await readFile(name + '/' + e.name, data, opts);
          const folder = /([^/]+)\.mbox\/mbox$/i.exec(e.name);
          if (folder) for (const m of inner.messages) if (!m.labels.length) m.labels = [folder[1]];
          // Pictures, PDFs and documents beside the mail (a keepsake's attachments, say) are not mail and not a problem.
          if (['unknown', 'empty', 'pdf', 'image'].indexOf(inner.file.kind) >= 0 || (inner.file.error && /^(office|not-msg)$/.test(inner.file.error.code))) continue;
          file.children.push(inner.file);
          messages = messages.concat(inner.messages);
        }
      }
    } else {
      file.error = fileError(kind === 'p7m' ? 'p7m' : kind);
    }
  } catch (err) {
    if (err instanceof FormatError) file.error = fileError(err.code === 'not-cfb' ? 'unknown' : err.code, err.detail);
    else throw err;
  }
  messages.forEach((m, i) => { if (!m.source) m.source = { file: name, index: i }; else m.source.file = m.source.file || name; });
  file.count = messages.length;
  file.deleted = messages.filter(m => m.flags.deleted).length;
  const makers = {};
  for (const m of messages) { const b = madeBy(m); if (b) makers[b] = (makers[b] || 0) + 1; }
  file.madeBy = Object.keys(makers).sort((a, b) => makers[b] - makers[a])[0] || '';
  return { file, messages };
}

// Attachments a person would call files: not signatures, not pictures already shown in the text.
function visibleAttachments(msg) {
  return msg.attachments.filter(a => !a.hidden && !(a.inline && a.cid && msg.html && msg.html.indexOf('cid:' + a.cid) >= 0));
}

// A summary of a message small enough to hold a hundred thousand of: what the
// list, search, duplicate check and attachment plan need, but no file contents.
function lightCopy(msg, snippet) {
  const vis = visibleAttachments(msg);
  const atts = msg.attachments.filter(a => a.hidden || vis.indexOf(a) >= 0).map(a =>
    Object.assign({}, a, { data: null, nested: null, hasNested: !!a.nested, _sha: attachmentSha(a) }));
  return Object.assign({}, msg, { raw: null, html: '', headers: [], text: (msg.text || '').slice(0, Math.max(500, snippet || 600)), attachments: atts, light: true });
}

function attachmentSha(a) {
  if (!a._sha) a._sha = sha256(a.data);
  return a._sha;
}

function messageKey(msg) {
  if (msg.messageId) return msg.messageId.toLowerCase();
  const basis = [(msg.from && msg.from.address) || '', msg.dateMs === null ? '' : String(msg.dateMs), msg.subject, (msg.text || '').slice(0, 500)].join('|');
  return 'sha:' + sha256(utf8Bytes(basis)).slice(0, 32);
}

function displayDate(msg) {
  if (msg.dateMs === null) return null;
  return localParts(msg.dateMs, msg.dateOffset);
}

function summarise(msg) {
  const lp = displayDate(msg);
  const vis = visibleAttachments(msg);
  return {
    key: messageKey(msg),
    subject: msg.subject,
    from: formatAddress(msg.from),
    fromName: msg.from ? (msg.from.name || msg.from.address) : '',
    fromAddress: msg.from ? msg.from.address : '',
    to: msg.to.map(formatAddress),
    cc: msg.cc.map(formatAddress),
    date: msg.dateMs === null ? null : isoUtc(msg.dateMs),
    localDate: lp ? lp.date + ' ' + lp.time + ' ' + lp.zone : '',
    attachments: vis.map(a => ({ name: a.name, size: a.size, type: a.type, sha256: attachmentSha(a) })),
    labels: msg.labels.slice(),
    notes: msg.notes.map(n => n.code),
    format: msg.format,
    textLength: (msg.text || '').length,
    textSha: sha256(utf8Bytes(msg.text || '')),
  };
}

// The same message found in several files. Messages with a Message-ID group by
// it; one without (a bare winmail.dat, an old export) joins a group with the
// same sender, minute and subject. Returns one group key per message.
function fingerprint(msg) {
  if (msg.dateMs === null || !msg.subject) return '';
  return ((msg.from && msg.from.address) || '').toLowerCase() + '|' + Math.floor(msg.dateMs / 60000) + '|' + msg.subject.replace(/\s+/g, ' ').trim().toLowerCase();
}

function groupKeys(messages) {
  const byPrint = new Map();
  const keys = messages.map(m => messageKey(m));
  messages.forEach((m, i) => {
    const fp = fingerprint(m);
    if (fp && m.messageId && !byPrint.has(fp)) byPrint.set(fp, keys[i]);
  });
  messages.forEach((m, i) => {
    if (m.messageId) return;
    const fp = fingerprint(m);
    if (fp && byPrint.has(fp)) keys[i] = byPrint.get(fp);
    else if (fp) byPrint.set(fp, keys[i]);
  });
  return keys;
}

function findDuplicates(messages) {
  const groups = new Map();
  groupKeys(messages).forEach((k, i) => {
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(i);
  });
  return groups;
}
