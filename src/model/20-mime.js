// ---------------------------------------------------------------------------
// MIME: the structure of .eml files and of each message in a mailbox

const MAX_DEPTH = 24;

function parseEntity(src, start, end, depth, defaultType) {
  const he = findHeaderEnd(src, start, end);
  const headers = parseHeaderText(headerTextFromBytes(src.subarray(start, he.headerEnd)));
  const ct = parseParams(headerGet(headers, 'content-type') || defaultType || 'text/plain');
  let ctype = ct.value;
  if (!ctype || ctype.indexOf('/') < 0) ctype = defaultType || 'text/plain';
  const cd = parseParams(headerGet(headers, 'content-disposition') || '');
  const part = {
    src, headers, ctype, params: ct.params, disposition: cd.value, dparams: cd.params,
    cte: (headerGet(headers, 'content-transfer-encoding') || '').toLowerCase().trim(),
    bodyStart: he.bodyStart, bodyEnd: end, children: null, message: null, noEnd: false, depth,
  };
  if (ctype.startsWith('multipart/')) {
    if (depth >= MAX_DEPTH) { part.tooDeep = true; return part; }
    const b = ct.params.boundary;
    const split = b ? splitMultipart(src, he.bodyStart, end, b) : null;
    if (split) {
      part.noEnd = split.noEnd;
      const childDefault = ctype === 'multipart/digest' ? 'message/rfc822' : 'text/plain';
      part.children = split.ranges.map(r => parseEntity(src, r[0], r[1], depth + 1, childDefault));
    } else {
      part.ctype = 'text/plain';
      part.brokenMultipart = true;
    }
  } else if (ctype === 'message/rfc822' || ctype === 'message/global') {
    if (depth >= MAX_DEPTH) { part.tooDeep = true; return part; }
    const inner = decodePartBytes(part).bytes;
    part.message = parseEntity(inner, 0, inner.length, depth + 1);
  }
  return part;
}

function splitMultipart(src, start, end, boundary) {
  const delim = latin1Bytes('--' + boundary);
  const ranges = [];
  let pos = start, partStart = -1, noEnd = true, found = false;
  while (pos < end) {
    const i = indexOfBytes(src, delim, pos, end);
    if (i < 0) break;
    const atLineStart = i === start || src[i - 1] === 10;
    let j = i + delim.length;
    const isClose = src[j] === 45 && src[j + 1] === 45;
    if (isClose) j += 2;
    let k = j;
    while (k < end && (src[k] === 32 || src[k] === 9)) k++;
    const lineEnds = k >= end || src[k] === 13 || src[k] === 10;
    if (!atLineStart || !lineEnds) { pos = i + 1; continue; }
    found = true;
    if (partStart >= 0) {
      let e = i;
      if (e > partStart && src[e - 1] === 10) e--;
      if (e > partStart && src[e - 1] === 13) e--;
      ranges.push([partStart, Math.max(partStart, e)]);
    }
    if (src[k] === 13) k++;
    if (src[k] === 10) k++;
    if (isClose) { noEnd = false; partStart = -1; break; }
    partStart = k;
    pos = k;
  }
  if (!found) return null;
  if (partStart >= 0 && partStart <= end) ranges.push([partStart, end]);
  return { ranges, noEnd };
}

function decodePartBytes(part) {
  if (part._decoded) return part._decoded;
  const raw = part.src.subarray(part.bodyStart, part.bodyEnd);
  let res;
  if (part.cte === 'base64') {
    const d = base64Decode(raw);
    res = { bytes: d.bytes, damaged: d.damaged, leftover: d.leftover };
  } else if (part.cte === 'quoted-printable') {
    res = { bytes: qpDecode(raw) };
  } else if (part.cte === 'x-uuencode' || part.cte === 'uuencode' || part.cte === 'x-uue') {
    const lines = latin1(raw).split(/\r?\n/);
    const b = lines.findIndex(l => /^begin [0-7]{3,4} /.test(l));
    res = { bytes: uuDecodeLines(lines.slice(b + 1)) };
  } else {
    res = { bytes: raw };
  }
  part._decoded = res;
  return res;
}

function partFilename(part) {
  return (part.dparams.filename || part.params.name || '').replace(/[\r\n\t]+/g, ' ').trim();
}

const TYPE_EXT = {
  'application/pdf': '.pdf', 'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif', 'image/webp': '.webp',
  'text/plain': '.txt', 'text/html': '.html', 'text/csv': '.csv', 'text/calendar': '.ics', 'application/ics': '.ics',
  'message/rfc822': '.eml', 'application/zip': '.zip', 'application/msword': '.doc', 'application/vnd.ms-excel': '.xls',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': '.pptx',
  'audio/mpeg': '.mp3', 'video/mp4': '.mp4', 'application/ms-tnef': '.dat',
};

function extFor(type) { return TYPE_EXT[type] || '.bin'; }

const EXT_TYPE = {};
for (const t in TYPE_EXT) if (!EXT_TYPE[TYPE_EXT[t]]) EXT_TYPE[TYPE_EXT[t]] = t;
EXT_TYPE['.jpeg'] = 'image/jpeg';
EXT_TYPE['.dat'] = 'application/octet-stream';

function typeForName(name, fallback) {
  const m = /\.[A-Za-z0-9]{1,5}$/.exec(name || '');
  return (m && EXT_TYPE[m[0].toLowerCase()]) || fallback || 'application/octet-stream';
}

function newMessage(format) {
  return {
    format, kind: 'email', subject: '', from: null, sender: null, to: [], cc: [], bcc: [], replyTo: [],
    dateMs: null, dateOffset: 0, dateRaw: '', messageId: '', inReplyTo: '', references: [],
    mailer: '', labels: [], threadId: '', text: '', html: '', bodyFrom: 'text',
    attachments: [], calendar: [], notes: [], flags: {}, headers: [], raw: null, source: null,
  };
}

function addNote(msg, code, extra) {
  if (!msg.notes.some(n => n.code === code)) msg.notes.push(note(code, extra));
}

function cleanId(v) {
  if (!v) return '';
  const m = /<[^<>\s]+>/.exec(v);
  return (m ? m[0] : '<' + v.trim().replace(/[<>\s]/g, '') + '>');
}

function fillFromHeaders(msg, headers, ctx) {
  msg.headers = headers;
  msg.subject = decodeWords(headerGet(headers, 'subject') || '').replace(/\s+/g, ' ').trim();
  msg.from = parseAddressList(headerGet(headers, 'from'))[0] || parseAddressList(headerGet(headers, 'sender'))[0] || null;
  msg.to = parseAddressList(headerAll(headers, 'to').join(', '));
  msg.cc = parseAddressList(headerAll(headers, 'cc').join(', '));
  msg.bcc = parseAddressList(headerAll(headers, 'bcc').join(', '));
  msg.replyTo = parseAddressList(headerGet(headers, 'reply-to'));
  msg.dateRaw = headerGet(headers, 'date') || '';
  let d = parseDate(msg.dateRaw);
  if (!d) {
    const rec = headerGet(headers, 'received');
    if (rec && rec.lastIndexOf(';') >= 0) d = parseDate(rec.slice(rec.lastIndexOf(';') + 1));
  }
  if (!d && ctx && ctx.fromLineDate) {
    const fd = parseDate(ctx.fromLineDate);
    if (fd && fd.ms !== 0) d = fd; // exportMbox writes 1 January 1970 for a message with no date
  }
  if (d) {
    msg.dateMs = d.ms; msg.dateOffset = d.offset;
    if (d.guessed && msg.dateRaw) addNote(msg, 'date-guessed');
  } else addNote(msg, 'no-date');
  const mid = headerGet(headers, 'message-id');
  msg.messageId = mid ? cleanId(mid) : '';
  msg.inReplyTo = headerGet(headers, 'in-reply-to') ? cleanId(headerGet(headers, 'in-reply-to')) : '';
  msg.references = (headerGet(headers, 'references') || '').match(/<[^<>\s]+>/g) || [];
  msg.mailer = (headerGet(headers, 'x-mailer') || headerGet(headers, 'user-agent') || '').trim();
  const labels = headerGet(headers, 'x-gmail-labels');
  if (labels) msg.labels = splitLabels(labels);
  msg.threadId = (headerGet(headers, 'x-gm-thrid') || '').trim();
  const moz = headerGet(headers, 'x-mozilla-status');
  if (moz && (parseInt(moz, 16) & 0x0008)) { msg.flags.deleted = true; addNote(msg, 'deleted'); }
}

function splitLabels(s) {
  const out = [];
  let cur = '', q = false;
  for (const ch of s) {
    if (ch === '"') { q = !q; continue; }
    if (ch === ',' && !q) { if (cur.trim()) out.push(cur.trim()); cur = ''; continue; }
    cur += ch;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

function isBodyPart(part) {
  if (part.disposition === 'attachment') return false;
  if (partFilename(part)) return false;
  return true;
}

function messageFromMime(bytes, ctx) {
  ctx = ctx || {};
  const root = parseEntity(bytes, 0, bytes.length, ctx.depth || 0);
  const msg = newMessage(ctx.format || 'eml');
  msg.raw = bytes;
  fillFromHeaders(msg, root.headers, ctx);
  const plains = [], htmls = [];
  collectParts(msg, root, plains, htmls, ctx);
  finishBodies(msg, plains, htmls);
  return msg;
}

function finishBodies(msg, plains, htmls) {
  let text = plains.join('\n\n').replace(/\r\n?/g, '\n');
  // old-style uuencoded files inside the text
  const uu = /^begin [0-7]{3,4} ([^\n]+)\n([\s\S]*?)^end[ \t]*$/m;
  let m;
  while ((m = uu.exec(text))) {
    const data = uuDecodeLines(m[2].split('\n'));
    msg.attachments.push(makeAttachment(m[1].trim(), typeForName(m[1].trim()), data));
    text = text.slice(0, m.index) + '[' + m[1].trim() + ' taken out as a file]' + text.slice(m.index + m[0].length);
    addNote(msg, 'uuencoded');
  }
  msg.text = text.replace(/[ \t]+$/gm, '').replace(/\n{3,}/g, '\n\n').trim();
  msg.html = htmls.join('\n');
  if (msg.html && !msg.text) { msg.text = htmlToText(msg.html); msg.bodyFrom = 'html'; }
}

function sameBytes(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

function makeAttachment(name, type, data, extra) {
  return Object.assign({ name, type, size: data.length, data, cid: '', inline: false, hidden: false, fromTnef: false, nested: null }, extra || {});
}

function collectParts(msg, part, plains, htmls, ctx) {
  const t = part.ctype;
  if (part.tooDeep) { addNote(msg, 'nested-limit'); return; }
  if (part.children) {
    if (part.noEnd) {
      const last = part.children[part.children.length - 1];
      const d = last && !last.children && decodePartBytes(last);
      if (!last || (d && (d.leftover || (last.cte === 'base64' && d.bytes.length === 0))) || last.bodyStart >= last.bodyEnd) {
        addNote(msg, 'cut-short'); msg.flags.cutShort = true;
      } else addNote(msg, 'no-end-boundary');
    }
    if (t === 'multipart/signed') {
      msg.flags.signed = true; addNote(msg, 'signed');
      if (part.children[0]) collectParts(msg, part.children[0], plains, htmls, ctx);
      for (const c of part.children.slice(1)) {
        const d = decodePartBytes(c).bytes;
        msg.attachments.push(makeAttachment(partFilename(c) || 'signature.p7s', c.ctype, d, { hidden: true }));
      }
      return;
    }
    if (t === 'multipart/encrypted') { msg.flags.encrypted = true; addNote(msg, 'encrypted'); return; }
    for (const c of part.children) collectParts(msg, c, plains, htmls, ctx);
    return;
  }
  if (part.message) {
    const inner = part.message;
    const innerBytes = inner.src;
    const nestedMsg = messageFromMime(innerBytes, { depth: part.depth + 1, format: 'eml' });
    const name = partFilename(part) || ((nestedMsg.subject || 'Attached message') + '.eml');
    msg.attachments.push(makeAttachment(name, 'message/rfc822', innerBytes, { nested: nestedMsg }));
    return;
  }
  const dec = decodePartBytes(part);
  if (dec.damaged) addNote(msg, 'damaged-base64');
  if (part.brokenMultipart) addNote(msg, 'no-end-boundary');
  const fname = partFilename(part);
  if (t === 'application/pkcs7-mime' || t === 'application/x-pkcs7-mime') {
    const st = (part.params['smime-type'] || '').toLowerCase();
    if (st === 'enveloped-data' || st === 'authenveloped-data' || /smime\.p7m$/i.test(fname)) {
      msg.flags.encrypted = true; addNote(msg, 'encrypted');
    }
    msg.attachments.push(makeAttachment(fname || 'smime.p7m', t, dec.bytes, { hidden: true }));
    return;
  }
  if (t === 'application/ms-tnef' || t === 'application/vnd.ms-tnef' || /^winmail\.dat$/i.test(fname)) {
    const tnef = readTnef(dec.bytes);
    msg.attachments.push(makeAttachment(fname || 'winmail.dat', 'application/ms-tnef', dec.bytes, { hidden: !tnef.error }));
    if (!tnef.error) {
      addNote(msg, 'tnef-opened');
      for (const a of tnef.attachments) { a.fromTnef = true; msg.attachments.push(a); }
      const trivial = plains.join('').replace(/\s+/g, ' ').trim().length < 80 && !htmls.length;
      if (trivial && (tnef.text || tnef.html)) {
        plains.length = 0;
        if (tnef.html) htmls.push(tnef.html);
        if (tnef.text) plains.push(tnef.text);
        for (const n of tnef.notes) addNote(msg, n.code);
      }
    }
    return;
  }
  if (t === 'text/calendar' || t === 'application/ics') {
    const ics = decodeText(dec.bytes, part.params.charset || 'utf-8').text;
    const events = parseIcs(ics);
    if (events.length && !msg.calendar.length) msg.calendar = events;
    if (msg.attachments.some(a => sameBytes(a.data, dec.bytes))) return;
    msg.attachments.push(makeAttachment(fname || 'invite.ics', 'text/calendar', dec.bytes));
    return;
  }
  if ((t === 'text/plain' || t === 'text/html' || t === 'message/delivery-status' || t === 'message/disposition-notification') && isBodyPart(part)) {
    const d = decodeText(dec.bytes, part.params.charset);
    if (d.note) addNote(msg, d.note);
    if (t === 'text/html') htmls.push(d.text); else plains.push(d.text);
    return;
  }
  const cid = (headerGet(part.headers, 'content-id') || '').replace(/[<>\s]/g, '');
  let name = fname;
  if (!name) name = (cid ? cid.split('@')[0] : 'attachment-' + (msg.attachments.length + 1));
  if (!/\.[A-Za-z0-9]{1,5}$/.test(name)) name += extFor(t);
  const type = t === 'application/octet-stream' ? typeForName(name, t) : t;
  msg.attachments.push(makeAttachment(name, type, dec.bytes, {
    cid, inline: !!cid && part.disposition !== 'attachment',
  }));
}

// Calendar invitations: just enough of iCalendar to say what and when.
function parseIcs(text) {
  const lines = text.replace(/\r\n?/g, '\n').replace(/\n[ \t]/g, '').split('\n');
  const events = [];
  let cur = null, method = '';
  for (const line of lines) {
    const colon = line.indexOf(':');
    if (colon < 0) continue;
    const left = line.slice(0, colon), value = line.slice(colon + 1);
    const [name, ...paramBits] = left.split(';');
    const key = name.toUpperCase();
    if (key === 'METHOD') method = value.trim();
    if (key === 'BEGIN' && value.trim().toUpperCase() === 'VEVENT') cur = { summary: '', location: '', start: null, end: null, organizer: '', method };
    else if (key === 'END' && value.trim().toUpperCase() === 'VEVENT' && cur) { events.push(cur); cur = null; }
    else if (cur) {
      const unesc = value.replace(/\\n/gi, '\n').replace(/\\([,;\\])/g, '$1');
      if (key === 'SUMMARY') cur.summary = unesc;
      else if (key === 'LOCATION') cur.location = unesc;
      else if (key === 'ORGANIZER') cur.organizer = (paramBits.find(p => /^CN=/i.test(p)) || '').replace(/^CN=/i, '').replace(/"/g, '') || value.replace(/^mailto:/i, '');
      else if (key === 'DTSTART' || key === 'DTEND') {
        const tzid = (paramBits.find(p => /^TZID=/i.test(p)) || '').replace(/^TZID=/i, '');
        cur[key === 'DTSTART' ? 'start' : 'end'] = icsTime(value.trim(), tzid);
      }
    }
  }
  return events;
}

function icsTime(v, tzid) {
  const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$/.exec(v);
  if (!m) return { text: v, ms: null, allDay: false, tzid };
  const allDay = !m[4];
  const ms = Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  return { text: v, ms: m[7] ? ms : null, local: m[7] ? null : ms, allDay, tzid };
}
