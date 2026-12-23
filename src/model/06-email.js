// ---------------------------------------------------------------- email templates

function decodeWords(s) {
  // =?charset?B|Q?...?= in headers
  return String(s || '').replace(/=\?([^?]+)\?([BbQq])\?([^?]*)\?=(\s+(?==\?))?/g, (m, cs, how, data) => {
    let bytes;
    if (how.toUpperCase() === 'B') bytes = b64decode(data);
    else bytes = qpDecodeBytes(data.replace(/_/g, ' '));
    return decodeCharset(bytes, cs);
  });
}
function decodeCharset(bytes, charset) {
  const cs = String(charset || 'utf-8').toLowerCase();
  if (/utf-?8|us-ascii|ascii/.test(cs)) return fromUtf8(bytes);
  if (/1252|8859-1$|latin-?1$/.test(cs)) return fromCp1252(bytes);
  try { return new TextDecoder(cs).decode(bytes); } catch (e) { return decodeText(bytes).text; }
}
function qpDecodeBytes(s) {
  const out = [];
  const raw = s.replace(/=\r?\n/g, '');
  for (let i = 0; i < raw.length; i++) {
    if (raw[i] === '=' && /^[0-9A-Fa-f]{2}$/.test(raw.slice(i + 1, i + 3))) { out.push(parseInt(raw.slice(i + 1, i + 3), 16)); i += 2; }
    else {
      const code = raw.charCodeAt(i);
      if (code < 128) out.push(code); else out.push(...utf8(raw[i]));
    }
  }
  return Uint8Array.from(out);
}

function parseHeaders(block) {
  const headers = {};
  const lines = block.replace(/\r\n/g, '\n').replace(/\n[ \t]+/g, ' ').split('\n');
  for (const line of lines) {
    const i = line.indexOf(':');
    if (i > 0) { const k = line.slice(0, i).trim().toLowerCase(); if (!(k in headers)) headers[k] = line.slice(i + 1).trim(); }
  }
  return headers;
}
function headerParam(value, name) {
  const m = new RegExp(`${name}\\*?=("([^"]*)"|[^;\\s]+)`, 'i').exec(value || '');
  return m ? (m[2] !== undefined ? m[2] : m[1]) : '';
}

// A small MIME reader for .eml drafts used as email templates.
function parseMime(raw) {
  const text = raw.replace(/\r\n/g, '\n');
  const split = text.indexOf('\n\n');
  const head = split < 0 ? text : text.slice(0, split);
  const body = split < 0 ? '' : text.slice(split + 2);
  const headers = parseHeaders(head);
  const type = (headers['content-type'] || 'text/plain').toLowerCase();
  const result = { headers, text: '', html: '', files: [] };
  if (type.startsWith('multipart/')) {
    const boundary = headerParam(headers['content-type'], 'boundary');
    if (boundary) {
      const pieces = body.split('--' + boundary);
      for (const piece of pieces.slice(1)) {
        if (piece.startsWith('--')) break;
        const sub = parseMime(piece.replace(/^\n/, ''));
        if (!result.text && sub.text) result.text = sub.text;
        if (!result.html && sub.html) result.html = sub.html;
        result.files.push(...sub.files);
      }
    }
    return result;
  }
  const cte = (headers['content-transfer-encoding'] || '').toLowerCase();
  const charset = headerParam(headers['content-type'], 'charset') || 'utf-8';
  const fileName = decodeWords(headerParam(headers['content-disposition'], 'filename') || headerParam(headers['content-type'], 'name'));
  if (/attachment/i.test(headers['content-disposition'] || '') || (fileName && !type.startsWith('text/'))) { result.files.push(fileName || 'a file'); return result; }
  let bytes;
  if (cte === 'base64') bytes = b64decode(body);
  else if (cte === 'quoted-printable') bytes = qpDecodeBytes(body);
  else bytes = /[^\x00-\x7F]/.test(body) ? utf8(body) : Uint8Array.from(body, (c) => c.charCodeAt(0));
  const decoded = cte === 'base64' || cte === 'quoted-printable' ? decodeCharset(bytes, charset) : (/[^\x00-\x7F]/.test(body) ? body : decodeCharset(bytes, charset));
  if (type.startsWith('text/html')) result.html = decoded;
  else if (type.startsWith('text/')) result.text = decoded;
  return result;
}

function htmlToText(html) {
  return decodeEntities(html.replace(/<(script|style)[\s\S]*?<\/\1>/gi, '').replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(p|div|h[1-6]|li|tr)>/gi, '\n\n').replace(/<[^>]+>/g, '')).replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
}

// Read an email template: typed into the page, a text or Markdown file with
// optional Subject:/To:/Cc: lines at the top, an HTML file, or a saved .eml draft.
function readEmailTemplate(name, data) {
  const ext = fileExt(name);
  if (ext === 'msg' || ext === 'oft') throw userError(`${name} is an Outlook ${ext === 'oft' ? 'template' : 'message'} file, which this page cannot open. Open it in Outlook and copy its subject and text into the email box here.`);
  const text = typeof data === 'string' ? data : decodeText(data).text;
  const tpl = { kind: 'email', name, subject: '', to: '', cc: '', bcc: '', replyTo: '', text: '', html: '', notes: [] };
  if (ext === 'eml' || /^(from|to|subject|mime-version|x-unsent|received|date):/im.test(text.slice(0, 300)) && /\n\r?\n/.test(text) && /^[\w-]+:/.test(text)) {
    const msg = parseMime(text);
    tpl.subject = decodeWords(msg.headers.subject || '');
    tpl.to = decodeWords(msg.headers.to || '');
    tpl.cc = decodeWords(msg.headers.cc || '');
    tpl.bcc = decodeWords(msg.headers.bcc || '');
    tpl.replyTo = decodeWords(msg.headers['reply-to'] || '');
    tpl.fromOverride = decodeWords(msg.headers.from || '');
    if (tpl.to && !new RegExp(TYPED_FIELD.source).test(tpl.to)) {
      tpl.notes.push(`This draft was addressed to ${tpl.to}. Each email goes to the person's own address from the list instead.`);
      tpl.to = '';
    }
    if (msg.files.length) tpl.notes.push(`${msg.files.join(' and ')} was attached to this draft. Attachments are not carried over: add the file again under “The same file for everyone”.`);
    tpl.html = msg.html ? msg.html.replace(/%7B%7B/gi, '{{').replace(/%7D%7D/gi, '}}') : '';
    tpl.text = msg.text || (msg.html ? htmlToText(msg.html) : '');
  } else if (ext === 'html' || ext === 'htm' || /^\s*<(!doctype|html)/i.test(text)) {
    const title = /<title>([\s\S]*?)<\/title>/i.exec(text);
    tpl.subject = title ? decodeEntities(title[1].trim()) : '';
    const body = /<body[^>]*>([\s\S]*)<\/body>/i.exec(text);
    tpl.html = (body ? body[1] : text).trim();
    tpl.text = htmlToText(tpl.html);
  } else {
    const lines = text.replace(/\r\n|\r/g, '\n').split('\n');
    let i = 0;
    while (i < lines.length) {
      const m = /^(subject|to|cc|bcc|reply-to)\s*:\s*(.*)$/i.exec(lines[i]);
      if (!m) break;
      const k = m[1].toLowerCase();
      if (k === 'subject') tpl.subject = m[2].trim();
      else if (k === 'reply-to') tpl.replyTo = m[2].trim();
      else tpl[k] = m[2].trim();
      i++;
    }
    while (i < lines.length && !lines[i].trim() && i > 0) i++;
    tpl.text = lines.slice(i).join('\n').replace(/\s+$/, '') + '\n';
    if (!tpl.subject) tpl.notes.push('There is no "Subject:" line at the top, so the emails have no subject yet. Add one in the box.');
  }
  tpl.fields = scanTextFields([tpl.subject, tpl.to, tpl.cc, tpl.text], null);
  return tpl;
}

// Repeat each line that holds {{each}} for every row a person has.
function eachLines(text, value) {
  if (!value.rows || !EACH.test(text || '')) return text;
  const rows = value.rows();
  return String(text).split('\n').map((line) => (EACH.test(line)
    ? rows.map((row) => fillText(line, (ref) => value(ref, row), null, value.columns).text.replace(/ {2,}/g, ' ').replace(/^( *[-*•]) +/, '$1 ').replace(/^ +(?=\S)/, '')).join('\n') : line)).join('\n');
}

// The same for HTML: the table row, list item or paragraph around {{each}}.
function eachHtml(html, value) {
  if (!value.rows || !EACH.test(html)) return html;
  const rows = value.rows();
  let out = html;
  for (const tag of ['tr', 'li', 'p', 'div']) {
    out = out.replace(new RegExp(`<${tag}\\b[^>]*>(?:(?!<${tag}\\b|</${tag}>)[\\s\\S])*</${tag}>`, 'gi'), (block) => (EACH.test(block)
      ? rows.map((row) => fillText(block, (ref) => value(ref, row), escHtml, value.columns).text).join('') : block));
  }
  return out;
}

function scanTextFields(texts, knownColumns) {
  const add = fieldCollector({});
  for (const t of texts) {
    if (!t) continue;
    TYPED_FIELD.lastIndex = 0;
    let m;
    while ((m = TYPED_FIELD.exec(t))) {
      const syntax = m[1] !== undefined ? 'braces' : m[2] !== undefined ? 'guillemets' : m[3] !== undefined ? 'angle' : 'square';
      const ref = parseTypedField(m[1] || m[2] || m[3] || m[4], syntax);
      if (syntax === 'square' && !(knownColumns && knownColumns.some((c) => matchScore(ref.name, c) >= 0.6))) continue;
      add(ref, contextSnippet(t, m.index, m.index + m[0].length), 'email');
    }
  }
  return add.list;
}

// Fill typed placeholders in a piece of text. escape is applied to values
// (for HTML); knownColumns decides whether [Square brackets] count.
function fillText(str, value, escape, knownColumns) {
  const used = [];
  TYPED_FIELD.lastIndex = 0;
  const out = String(str || '').replace(TYPED_FIELD, (all, a, b, c, d) => {
    const syntax = a !== undefined ? 'braces' : b !== undefined ? 'guillemets' : c !== undefined ? 'angle' : 'square';
    const inner = a || b || c || d;
    const ref = parseTypedField(escape ? decodeEntities(inner) : inner, syntax);
    if (syntax === 'square' && !(knownColumns && knownColumns.some((k) => matchScore(ref.name, k) >= 0.6))) return all;
    const r = value(ref);
    used.push({ ref, empty: r.empty, usedFallback: r.usedFallback });
    return escape ? escape(r.text) : r.text;
  });
  return { text: out, used };
}

function escHtml(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }

function renderEmail(tpl, value, knownColumns) {
  const subject = fillText(tpl.subject, value, null, knownColumns);
  const text = fillText(eachLines(tpl.text, value), value, null, knownColumns);
  const html = tpl.html ? fillText(eachHtml(tpl.html, value), value, escHtml, knownColumns) : null;
  const to = fillText(tpl.to, value, null, knownColumns);
  const cc = fillText(tpl.cc, value, null, knownColumns);
  const bcc = fillText(tpl.bcc, value, null, knownColumns);
  return {
    subject: subject.text.replace(/\s*\n\s*/g, ' ').trim(),
    text: text.text,
    html: html ? html.text : '',
    to: to.text.trim(), cc: cc.text.trim(), bcc: bcc.text.trim(), replyTo: tpl.replyTo || '', from: tpl.fromOverride || '',
    used: subject.used.concat(text.used, to.used, cc.used),
  };
}

// ---------------------------------------------------------------- writing .eml drafts

function isAscii(s) { return /^[\x00-\x7F]*$/.test(s); }

function encodeWord(s) {
  if (isAscii(s)) return s;
  // split on character boundaries so no encoded word exceeds 75 characters
  const out = [];
  let chunk = '';
  for (const ch of Array.from(s)) {
    if (utf8(chunk + ch).length > 42) { out.push(chunk); chunk = ''; }
    chunk += ch;
  }
  if (chunk) out.push(chunk);
  return out.map((c) => `=?UTF-8?B?${b64encode(utf8(c))}?=`).join('\r\n ');
}

function formatAddress(name, address) {
  name = name.slice(0, 200);
  if (!name) return address;
  if (!isAscii(name)) return `${encodeWord(name)} <${address}>`;
  if (/[()<>@,;:\\".[\]]/.test(name)) return `"${name.replace(/(["\\])/g, '\\$1')}" <${address}>`;
  return `${name} <${address}>`;
}

// Split "a@x.com; Name <b@y.com>, c@z.com" into addresses.
function parseAddressList(s) {
  const out = [];
  for (const part of String(s || '').split(/[;,](?=(?:[^"]*"[^"]*")*[^"]*$)/)) {
    const p = part.trim();
    if (!p) continue;
    const m = /^(.*?)<([^<>]+)>$/.exec(p);
    if (m) out.push({ name: m[1].trim().replace(/^"|"$/g, ''), address: cleanEmail(m[2]) });
    else out.push({ name: '', address: cleanEmail(p) });
  }
  return out;
}

function qpEncode(text) {
  const bytes = utf8(text.replace(/\r\n|\r|\n/g, '\n'));
  const lines = [];
  let line = '';
  const flush = (soft) => { lines.push(line + (soft ? '=' : '')); line = ''; };
  for (let i = 0; i < bytes.length; i++) {
    const b = bytes[i];
    if (b === 10) {
      // spaces at the end of a line must be encoded
      line = line.replace(/([ \t])$/, (m) => '=' + m.charCodeAt(0).toString(16).toUpperCase().padStart(2, '0'));
      flush(false);
      continue;
    }
    let piece;
    if ((b >= 33 && b <= 126 && b !== 61) || b === 32 || b === 9) piece = String.fromCharCode(b);
    else piece = '=' + b.toString(16).toUpperCase().padStart(2, '0');
    if (line.length + piece.length > 75) flush(true);
    line += piece;
  }
  line = line.replace(/([ \t])$/, (m) => '=' + m.charCodeAt(0).toString(16).toUpperCase().padStart(2, '0'));
  lines.push(line);
  return lines.join('\r\n');
}

function b64lines(bytes) { return b64encode(bytes).replace(/.{1,76}/g, '$&\r\n').replace(/\r\n$/, ''); }

function mimeType(name) {
  const ext = fileExt(name);
  return {
    pdf: 'application/pdf', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', txt: 'text/plain', csv: 'text/csv',
    ics: 'text/calendar', zip: 'application/zip', html: 'text/html', odt: 'application/vnd.oasis.opendocument.text',
  }[ext] || 'application/octet-stream';
}

function attachmentHeaders(name) {
  const safe = name.replace(/["\\\r\n]/g, '_');
  const n = isAscii(safe) ? safe : encodeWord(safe).replace(/\r\n /g, '');
  return `Content-Type: ${mimeType(name)}; name="${n}"\r\nContent-Disposition: attachment; filename="${n}"\r\nContent-Transfer-Encoding: base64`;
}

// A draft email as an .eml file. X-Unsent tells Outlook to open it as a new
// message ready to send rather than as one already received.
function buildEml(msg, attachments, opts) {
  opts = opts || {};
  attachments = attachments || [];
  const seed = hex8(crc32(utf8((msg.to || '') + '|' + (msg.subject || '') + '|' + attachments.map((a) => a.name).join('|'))));
  const headers = [];
  if (opts.draft !== false) headers.push('X-Unsent: 1');
  if (msg.from) headers.push('From: ' + parseAddressList(msg.from).map((a) => formatAddress(a.name, a.address)).join(', '));
  const toList = parseAddressList(msg.to);
  if (msg.toName && toList.length === 1 && !toList[0].name) toList[0].name = msg.toName;
  if (toList.length) headers.push('To: ' + toList.map((a) => formatAddress(a.name, a.address)).join(',\r\n '));
  if (msg.cc) headers.push('Cc: ' + parseAddressList(msg.cc).map((a) => formatAddress(a.name, a.address)).join(',\r\n '));
  if (msg.bcc) headers.push('Bcc: ' + parseAddressList(msg.bcc).map((a) => formatAddress(a.name, a.address)).join(',\r\n '));
  if (msg.replyTo) headers.push('Reply-To: ' + parseAddressList(msg.replyTo).map((a) => formatAddress(a.name, a.address)).join(', '));
  headers.push('Subject: ' + encodeWord(msg.subject || ''));
  if (opts.date) headers.push('Date: ' + opts.date);
  headers.push('MIME-Version: 1.0');
  const textPart = `Content-Type: text/plain; charset="UTF-8"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n${qpEncode(msg.text || '')}`;
  let bodyPart = textPart;
  if (msg.html) {
    const htmlDoc = /<html[\s>]/i.test(msg.html) ? msg.html : `<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>${msg.html}</body></html>`;
    const b = `=_alt_${seed}`;
    bodyPart = `Content-Type: multipart/alternative; boundary="${b}"\r\n\r\n--${b}\r\n${textPart}\r\n--${b}\r\nContent-Type: text/html; charset="UTF-8"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n${qpEncode(htmlDoc)}\r\n--${b}--`;
  }
  let out;
  if (attachments.length) {
    const b = `=_mix_${seed}`;
    const parts = [bodyPart].concat(attachments.map((a) => `${attachmentHeaders(a.name)}\r\n\r\n${b64lines(a.data)}`));
    out = headers.join('\r\n') + `\r\nContent-Type: multipart/mixed; boundary="${b}"\r\n\r\nThis is a message in MIME format.\r\n` + parts.map((p) => `--${b}\r\n${p}\r\n`).join('') + `--${b}--\r\n`;
  } else {
    out = headers.join('\r\n') + '\r\n' + bodyPart + '\r\n';
  }
  return out;
}
