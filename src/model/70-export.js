// ---------------------------------------------------------------------------
// Taking things away: .eml, mbox, file names, attachment folders, the CSV
// index, the printable record and the one-file HTML archive.

function isAscii(s) { return /^[\x00-\x7F]*$/.test(s); }

// RFC 2047 words of at most 45 bytes, never splitting a character.
function encodeWordUtf8(s) {
  const words = [];
  let cur = [];
  for (const ch of s) {
    const b = Array.from(utf8Bytes(ch));
    if (cur.length + b.length > 45) { words.push(cur); cur = []; }
    cur = cur.concat(b);
  }
  if (cur.length) words.push(cur);
  return words.map(w => '=?utf-8?B?' + base64Encode(new Uint8Array(w)) + '?=').join('\r\n ');
}

function encodeHeaderText(s) {
  s = (s || '').replace(/[\r\n]+/g, ' ');
  return isAscii(s) && s.indexOf('=?') < 0 ? s : encodeWordUtf8(s);
}

// Line breaks never reach a header: a crafted name must not be able to add one.
function oneLine(s) { return (s || '').replace(/[\r\n]+/g, ' '); }

function encodeAddress(a) {
  if (!a) return '';
  const raw = oneLine(a.name), address = oneLine(a.address).replace(/[<>]/g, '');
  if (!raw) return address ? '<' + address + '>' : '';
  let name;
  if (!isAscii(raw)) name = encodeWordUtf8(raw);
  else if (address && !/[()<>\[\]:;@\\,."]/.test(raw)) name = raw;
  else name = '"' + raw.replace(/(["\\])/g, '\\$1') + '"';
  return address ? name + ' <' + address + '>' : name;
}

function qpEncode(text) {
  const lines = text.replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  for (const line of lines) {
    const toks = [];
    for (const b of utf8Bytes(line)) {
      if ((b >= 33 && b <= 126 && b !== 61) || b === 32 || b === 9) toks.push(String.fromCharCode(b));
      else toks.push('=' + b.toString(16).toUpperCase().padStart(2, '0'));
    }
    if (toks.length && (toks[toks.length - 1] === ' ' || toks[toks.length - 1] === '\t')) {
      toks[toks.length - 1] = toks[toks.length - 1] === ' ' ? '=20' : '=09';
    }
    let cur = '';
    for (const t of toks) {
      if (cur.length + t.length > 75) { out.push(cur + '='); cur = ''; }
      cur += t;
    }
    out.push(cur);
  }
  return out.join('\r\n');
}

function pct5987(s) {
  let out = '';
  for (const b of utf8Bytes(s)) {
    const c = String.fromCharCode(b);
    out += /[A-Za-z0-9!#$&+\-.^_`|~]/.test(c) ? c : '%' + b.toString(16).toUpperCase().padStart(2, '0');
  }
  return out;
}

function fileParams(name) {
  if (isAscii(name) && !/["\\\r\n]/.test(name)) return { ct: '; name="' + name + '"', cd: '; filename="' + name + '"' };
  return { ct: '; name="' + encodeWordUtf8(name).replace(/\r\n /g, ' ') + '"', cd: "; filename*=utf-8''" + pct5987(name) };
}

// .eml: the original bytes when there are any; a faithful rebuild otherwise.
function exportEml(msg) {
  if (msg.raw && (msg.format === 'eml' || msg.format === 'mbox' || msg.format === 'emlx')) return msg.raw;
  const seed = sha256(utf8Bytes((msg.messageId || '') + '|' + msg.subject + '|' + msg.dateMs)).slice(0, 24);
  const nl = '\r\n';
  const h = [];
  if (msg.from) h.push('From: ' + encodeAddress(msg.from));
  if (msg.to.length) h.push('To: ' + msg.to.map(encodeAddress).join(',' + nl + ' '));
  if (msg.cc.length) h.push('Cc: ' + msg.cc.map(encodeAddress).join(',' + nl + ' '));
  h.push('Subject: ' + encodeHeaderText(msg.subject));
  if (msg.dateMs !== null) h.push('Date: ' + rfc2822Date(msg.dateMs, msg.dateOffset));
  h.push('Message-ID: ' + (msg.messageId || '<' + seed + '@carbon-copy.invalid>'));
  if (msg.inReplyTo) h.push('In-Reply-To: ' + msg.inReplyTo);
  if (msg.references.length) h.push('References: ' + msg.references.join(nl + ' '));
  h.push('MIME-Version: 1.0');
  h.push('X-Carbon-Copy-From: ' + (msg.format === 'msg' ? 'Outlook .msg' : msg.format === 'tnef' ? 'winmail.dat' : msg.format));
  let counter = 0;
  const bnd = () => '=_cc_' + seed + '_' + (counter++);
  const textPart = () => ['Content-Type: text/plain; charset=utf-8' + nl + 'Content-Transfer-Encoding: quoted-printable' + nl + nl + qpEncode(msg.text || '')];
  const htmlPart = () => ['Content-Type: text/html; charset=utf-8' + nl + 'Content-Transfer-Encoding: quoted-printable' + nl + nl + qpEncode(msg.html)];
  // Every part is a list of chunks: strings, or bytes for an attached message kept as it is.
  const multipart = (type, parts) => {
    const b = bnd();
    let out = ['Content-Type: multipart/' + type + '; boundary="' + b + '"' + nl + nl];
    for (const p of parts) out = out.concat(['--' + b + nl], p, [nl]);
    return out.concat(['--' + b + '--' + nl]);
  };
  const attPart = a => {
    const fp = fileParams(a.name);
    if (a.nested || a.type === 'message/rfc822') {
      return ['Content-Type: message/rfc822' + nl + 'Content-Disposition: attachment' + fp.cd + nl + nl, a.data];
    }
    let s = 'Content-Type: ' + oneLine(a.type || 'application/octet-stream') + fp.ct + nl + 'Content-Transfer-Encoding: base64' + nl;
    s += 'Content-Disposition: ' + (a.inline ? 'inline' : 'attachment') + fp.cd + nl;
    if (a.cid) s += 'Content-ID: <' + a.cid + '>' + nl;
    return [s + nl + base64Encode(a.data, 76)];
  };
  const alt = msg.html ? multipart('alternative', [textPart(), htmlPart()]) : textPart();
  const inline = msg.html ? msg.attachments.filter(a => a.cid && msg.html.indexOf('cid:' + a.cid) >= 0) : [];
  const files = msg.attachments.filter(a => inline.indexOf(a) < 0);
  const rel = inline.length ? multipart('related', [alt].concat(inline.map(attPart))) : alt;
  const root = files.length ? multipart('mixed', [rel].concat(files.map(attPart))) : rel.concat([nl]);
  const parts = [utf8Bytes(h.join(nl) + nl)];
  for (const c of root) parts.push(typeof c === 'string' ? utf8Bytes(c) : c);
  return concat(parts);
}

function asctime(ms) {
  const t = new Date(ms === null ? Date.UTC(1970, 0, 1) : ms);
  return DAY_NAMES[t.getUTCDay()] + ' ' + MONTH_NAMES[t.getUTCMonth()] + ' ' + String(t.getUTCDate()).padStart(2, ' ') + ' ' +
    pad2(t.getUTCHours()) + ':' + pad2(t.getUTCMinutes()) + ':' + pad2(t.getUTCSeconds()) + ' ' + t.getUTCFullYear();
}

// mboxrd, which Thunderbird, Apple Mail and most archivers import.
function exportMbox(msgs) {
  const parts = [];
  for (const m of msgs) {
    const eml = exportEml(m);
    const crlf = indexOfBytes(eml, [13, 10], 0, Math.min(eml.length, 4096)) >= 0;
    const nl = crlf ? '\r\n' : '\n';
    const sender = ((m.from && m.from.address) || 'MAILER-DAEMON').replace(/\s/g, '');
    parts.push(utf8Bytes('From ' + sender + ' ' + asctime(m.dateMs) + nl));
    let ls = 0;
    const chunks = [];
    while (ls < eml.length) {
      let k = ls;
      while (eml[k] === 62) k++;
      if (eml[k] === 70 && eml[k + 1] === 114 && eml[k + 2] === 111 && eml[k + 3] === 109 && eml[k + 4] === 32) chunks.push(new Uint8Array([62]));
      const nlAt = eml.indexOf(10, ls);
      const e = nlAt < 0 ? eml.length : nlAt + 1;
      chunks.push(eml.subarray(ls, e));
      ls = e;
    }
    parts.push(concat(chunks));
    if (eml.length && eml[eml.length - 1] !== 10) parts.push(utf8Bytes(nl));
    parts.push(utf8Bytes(nl));
  }
  return concat(parts);
}

const RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$/i;

function safeName(s, max) {
  max = max || 100;
  let n = String(s || '').replace(/[\/\\]+/g, '-').replace(/[:*?"<>|\x00-\x1f\x7f]+/g, ' ').replace(/\s+/g, ' ').trim();
  n = n.replace(/^[.\s]+|[.\s]+$/g, '');
  if (!n) n = 'untitled';
  if (RESERVED.test(n)) n = '_' + n;
  if (Array.from(n).length > max) {
    const m = /(\.[A-Za-z0-9]{1,5})$/.exec(n);
    const ext = m ? m[1] : '';
    n = Array.from(n.slice(0, n.length - ext.length)).slice(0, max - ext.length).join('').replace(/[.\s]+$/, '') + ext;
  }
  return n;
}

function dateStamp(msg) {
  const lp = displayDate(msg);
  return lp ? lp.date : 'undated';
}

function emlFileName(msg) {
  const lp = displayDate(msg);
  const when = lp ? lp.date + ' ' + lp.time.replace(':', '') : 'undated';
  const who = msg.from ? (msg.from.name || msg.from.address) : 'unknown';
  return safeName(when + ' ' + safeName(who, 40) + ' - ' + safeName(msg.subject || 'No subject', 80), 140) + '.eml';
}

function uniquePath(path, used) {
  let p = path, n = 2;
  const m = /^(.*?)(\.[A-Za-z0-9]{1,5})?$/.exec(path);
  while (used.has(p.toLowerCase())) { p = m[1] + ' (' + n + ')' + (m[2] || ''); n++; }
  used.add(p.toLowerCase());
  return p;
}

const SCHEMES = ['by-sender', 'by-month', 'by-message', 'flat'];

// Where each attachment goes in a zip. The same file sent twice is saved once.
function planAttachments(msgs, scheme, opts) {
  opts = opts || {};
  const used = opts.used || new Set();
  const seen = {};
  const plan = [];
  const ordered = msgs.slice().sort((a, b) => (a.dateMs === null ? Infinity : a.dateMs) - (b.dateMs === null ? Infinity : b.dateMs));
  for (const m of ordered) {
    const date = dateStamp(m);
    const who = safeName(m.from ? (m.from.name || m.from.address) : 'Unknown sender', 50);
    const list = opts.includeInline ? m.attachments.filter(a => !a.hidden) : visibleAttachments(m);
    for (const a of list) {
      const sha = attachmentSha(a);
      if (seen[sha]) { plan.push({ path: seen[sha], att: a, msg: m, dupOf: seen[sha], sha }); continue; }
      const name = safeName(a.name, 100);
      let path;
      if (scheme === 'by-sender') path = who + '/' + date + ' ' + name;
      else if (scheme === 'by-month') path = date.slice(0, 7) + '/' + date + ' ' + who + ' - ' + name;
      else if (scheme === 'by-message') path = safeName(date + ' ' + (m.subject || 'No subject'), 70) + '/' + name;
      else path = date + ' ' + name;
      path = uniquePath((opts.prefix || '') + path, used);
      seen[sha] = path;
      plan.push({ path, att: a, msg: m, dupOf: null, sha });
    }
  }
  return plan;
}

function csvCell(v) {
  let s = v === null || v === undefined ? '' : String(v);
  if (/^[=+\-@\t]/.test(s) && !/^[+-]?\d+([.,:]\d+)*$/.test(s)) s = "'" + s;
  return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

const CSV_COLUMNS = ['Date', 'Time', 'Zone', 'From', 'From address', 'To', 'Cc', 'Subject', 'Attachments', 'Attachment names',
  'Folders or labels', 'Source file', 'Message-ID', 'Saved as', 'Notes', 'Your note'];

// rows: [{msg, savedAs, note}]: note is the user's own note for the record
function csvIndex(rows) {
  const lines = [CSV_COLUMNS.map(csvCell).join(',')];
  for (const r of rows) {
    const m = r.msg;
    const lp = displayDate(m);
    const vis = visibleAttachments(m);
    lines.push([
      lp ? lp.date : '', lp ? lp.time : '', lp ? lp.zone : '',
      m.from ? m.from.name : '', m.from ? m.from.address : '',
      m.to.map(formatAddress).join('; '), m.cc.map(formatAddress).join('; '),
      m.subject, vis.length, vis.map(a => a.name).join('; '), m.labels.join('; '),
      m.source ? m.source.file : '', m.messageId, r.savedAs || '', m.notes.map(n => n.code).join('; '), r.note || '',
    ].map(csvCell).join(','));
  }
  return '\uFEFF' + lines.join('\r\n') + '\r\n';
}

function humanSize(n) {
  if (n < 1024) return n + ' bytes';
  if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
  if (n < 1024 * 1024 * 1024) return (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + ' MB';
  return (n / 1073741824).toFixed(1) + ' GB';
}

function addressLine(list) { return list.map(formatAddress).join(', '); }

// A printable record: one message after another, with what was attached and
// each attachment's SHA-256 so a copy can be shown to be unchanged.
function recordHtml(msgs, opts) {
  opts = opts || {};
  const title = opts.title || 'Email record';
  // The oldest message keeps what it quotes: nothing earlier has an entry of its own.
  const rows = msgs.map((m, i) => {
    const split = opts.conversation && i > 0 ? quotedSplit(m.text || '', m.subject) : { fresh: m.text || '', quoted: '' };
    const lp = displayDate(m);
    const vis = visibleAttachments(m);
    const atts = vis.length ? '<table class="rec-atts"><tr><th>Attachment</th><th>Size</th><th>SHA-256</th></tr>' +
      vis.map(a => '<tr><td>' + escHtml(a.name) + '</td><td>' + humanSize(a.size) + '</td><td class="mono">' + attachmentSha(a) + '</td></tr>').join('') + '</table>' : '';
    return '<section class="rec-msg"><h2><span class="rec-n">' + (i + 1) + '.</span> ' + escHtml(m.subject || '(no subject)') + '</h2>' +
      '<dl><dt>From</dt><dd>' + escHtml(formatAddress(m.from)) + '</dd><dt>To</dt><dd>' + escHtml(addressLine(m.to)) + '</dd>' +
      (m.cc.length ? '<dt>Cc</dt><dd>' + escHtml(addressLine(m.cc)) + '</dd>' : '') +
      '<dt>Date</dt><dd>' + (lp ? lp.date + ' ' + lp.time + ' (' + lp.zone + ')' : 'no date') + '</dd>' +
      '<dt>Message-ID</dt><dd class="mono">' + escHtml(m.messageId || 'none') + '</dd>' +
      (opts.notes && opts.notes[i] ? '<dt>Why kept</dt><dd>' + escHtml(opts.notes[i]) + '</dd>' : '') + '</dl>' +
      '<div class="rec-body">' + escHtml(split.fresh) + '</div>' +
      (split.quoted ? '<p class="rec-cut">Earlier messages quoted below this one are left out here; each has its own entry.</p>' : '') + atts + '</section>';
  }).join('');
  const contents = '<ol class="rec-contents">' + msgs.map(m => {
    const lp = displayDate(m);
    return '<li>' + (lp ? lp.date : 'undated') + ' \u00B7 ' + escHtml(m.from ? (m.from.name || m.from.address) : '') + ' \u00B7 ' + escHtml(m.subject || '(no subject)') + '</li>';
  }).join('') + '</ol>';
  return '<article class="record"><header><h1>' + escHtml(title) + '</h1><p>' + msgs.length + ' message' + (msgs.length === 1 ? '' : 's') +
    (opts.made ? ', made ' + escHtml(opts.made) : '') + '.</p>' + contents + '</header>' + rows + '</article>';
}

const RECORD_STYLE = '@page{margin:16mm 15mm 18mm;@bottom-right{content:"Page " counter(page) " of " counter(pages);font:8.5pt Helvetica,Arial,sans-serif;color:#555}}' +
  'body{font:11pt/1.45 Helvetica,Arial,sans-serif;color:#1f1b2d;margin:0;padding:24px}.rec-cut{font-size:9pt;color:#555;font-style:italic}' +
  '.record h1{font-size:20pt;margin:0 0 4px}.rec-msg{page-break-before:always;border-top:2px solid #1f1b2d;padding-top:10px}' +
  '.rec-msg h2{font-size:13pt}.rec-n{color:#9b2346}dl{display:grid;grid-template-columns:110px 1fr;gap:2px 10px;margin:8px 0}dt{font-weight:bold}dd{margin:0}' +
  '.rec-body{white-space:pre-wrap;border-left:3px solid #e3c7ce;padding-left:10px;margin:10px 0}.mono{font-family:Menlo,Consolas,monospace;font-size:8.5pt;word-break:break-all}' +
  '.rec-atts{border-collapse:collapse;width:100%;font-size:9pt}.rec-atts td,.rec-atts th{border:1px solid #ccc;padding:3px 6px;text-align:left}';

function recordDocument(msgs, opts) {
  return '<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>' + escHtml((opts && opts.title) || 'Email record') +
    '</title><style>' + RECORD_STYLE + '</style></head><body>' + recordHtml(msgs, opts) + '</body></html>';
}

// One message's entry in the one-file archive. state.budget is how much more
// attachment data may still be embedded; the rest is linked to its saved copy.
function archiveRow(m, i, opts, state) {
  const cap = opts.embedLimit === undefined ? 8 * 1024 * 1024 : opts.embedLimit;
  const paths = opts.paths || {};
  const lp = displayDate(m);
  const fd = frameDoc(m, {});
  const atts = visibleAttachments(m).map(a => {
    let href = null;
    if (a.data && a.size <= cap && a.size <= state.budget) {
      // Only a plain type/subtype goes into the link, so a crafted type cannot add to the page.
      const type = /^[A-Za-z0-9!#$&^_.+-]+\/[A-Za-z0-9!#$&^_.+-]+$/.test(a.type || '') ? a.type : 'application/octet-stream';
      href = 'data:' + type + ';base64,' + base64Encode(a.data);
      state.budget -= a.size;
    }
    return { name: a.name, size: humanSize(a.size), href, path: paths[attachmentSha(a)] || '' };
  });
  return {
    i, date: lp ? lp.date + ' ' + lp.time : '', from: formatAddress(m.from), to: addressLine(m.to), cc: addressLine(m.cc),
    subject: m.subject || '(no subject)', labels: m.labels, doc: fd.doc, text: (m.text || '').slice(0, 2000), atts,
  };
}

function archiveDocument(rows, opts) {
  const json = JSON.stringify(rows).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
  const title = escHtml(opts.title || 'Kept mail');
  return '<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>' + title + '</title><style>' + ARCHIVE_STYLE + '</style></head><body><header><h1>' + title + '</h1><p>' + rows.length +
    ' messages kept' + (opts.made ? ' on ' + escHtml(opts.made) : '') + '. Everything is inside this one file; it needs no internet connection.</p>' +
    '<input id="q" type="search" placeholder="Search sender, subject or text" aria-label="Search the kept mail"></header>' +
    '<main><ol id="list"></ol><section id="read" aria-live="polite"></section></main>' +
    '<script type="application/json" id="data">' + json + '<\/script><script>' + ARCHIVE_SCRIPT + '<\/script></body></html>';
}

// A single HTML file holding the kept messages, searchable, that opens in any browser.
function archiveHtml(msgs, opts) {
  opts = opts || {};
  const state = { budget: opts.totalLimit === undefined ? 150 * 1024 * 1024 : opts.totalLimit };
  return archiveDocument(msgs.map((m, i) => archiveRow(m, i, opts, state)), opts);
}

const ARCHIVE_STYLE = 'body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#f3d6dc;color:#231d33}' +
  'header{padding:18px 20px;background:#231d33;color:#fbe9ed}header h1{margin:0;font-size:22px}header p{margin:4px 0 10px;opacity:.85}' +
  '#q{width:100%;max-width:520px;padding:10px 12px;font:inherit;border:0;border-radius:4px}' +
  'main{display:grid;grid-template-columns:minmax(240px,360px) 1fr;min-height:80vh}#list{list-style:none;margin:0;padding:0;border-right:1px solid #d7aab5;overflow:auto;max-height:85vh}' +
  '#list button{display:block;width:100%;text-align:left;padding:10px 14px;border:0;border-bottom:1px solid #e7bfc8;background:none;font:inherit;cursor:pointer;color:inherit}' +
  '#list button:hover,#list button[aria-current]{background:#fbe9ed}#list small{display:block;color:#6b5c72}' +
  '#read{padding:16px 20px}#read h2{margin:0 0 6px}#read dl{display:grid;grid-template-columns:60px 1fr;gap:2px 10px;margin:0 0 10px}#read dt{font-weight:600}#read dd{margin:0}' +
  '#read iframe{width:100%;height:60vh;border:1px solid #d7aab5;background:#fff}#read ul{padding-left:18px}' +
  '@media (max-width:700px){main{grid-template-columns:1fr}#list{max-height:40vh;border-right:0}}';

const ARCHIVE_SCRIPT = '(function(){var d=JSON.parse(document.getElementById("data").textContent);var L=document.getElementById("list"),R=document.getElementById("read"),Q=document.getElementById("q");' +
  'function e(s){return String(s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;"}[c]})}' +
  'function show(m,b){[].forEach.call(L.querySelectorAll("button"),function(x){x.removeAttribute("aria-current")});if(b)b.setAttribute("aria-current","true");' +
  'R.innerHTML="<h2>"+e(m.subject)+"</h2><dl><dt>From</dt><dd>"+e(m.from)+"</dd><dt>To</dt><dd>"+e(m.to)+"</dd>"+(m.cc?"<dt>Cc</dt><dd>"+e(m.cc)+"</dd>":"")+"<dt>Date</dt><dd>"+e(m.date)+"</dd></dl>"+' +
  '(m.atts.length?"<ul>"+m.atts.map(function(a){return "<li>"+(a.href?"<a download=\\""+e(a.name)+"\\" href=\\""+e(a.href)+"\\">"+e(a.name)+"</a>":a.path?"<a href=\\""+e(a.path.split("/").map(encodeURIComponent).join("/"))+"\\">"+e(a.name)+"</a> (in the folder next to this page)":e(a.name))+" \\u00B7 "+e(a.size)+"</li>"}).join("")+"</ul>":"");' +
  'var f=document.createElement("iframe");f.setAttribute("sandbox","allow-popups allow-popups-to-escape-sandbox");f.setAttribute("title","Message text");f.srcdoc=m.doc;R.appendChild(f)}' +
  'function draw(){var q=Q.value.toLowerCase();L.innerHTML="";d.filter(function(m){return !q||(m.from+" "+m.subject+" "+m.text+" "+m.to).toLowerCase().indexOf(q)>=0}).forEach(function(m){' +
  'var li=document.createElement("li"),b=document.createElement("button");b.innerHTML="<strong>"+e(m.subject)+"</strong><small>"+e(m.from)+" \\u00B7 "+e(m.date)+"</small>";b.onclick=function(){show(m,b)};li.appendChild(b);L.appendChild(li)})}' +
  'Q.oninput=draw;draw();if(d.length)show(d[0],L.querySelector("button"))})();';

// ---------------------------------------------------------------------------
// Fingerprints: every keepsake carries checksums.sha256, in the format
// "shasum -a 256 -c" and "sha256sum -c" read, so anyone can show later that
// nothing in it has changed.

const CHECKSUMS = 'checksums.sha256';

function checksumText(list) {
  return list.map(([path, hash]) => hash + '  ' + path).join('\n') + '\n';
}

function parseChecksums(text) {
  const out = [];
  for (const line of (text || '').replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const m = /^([0-9a-fA-F]{64}) [ *](.+)$/.exec(line);
    if (m) out.push({ hash: m[1].toLowerCase(), path: m[2] });
  }
  return out;
}

// expected: [{hash, path}]; actual: Map of path -> hash for the files present
// (paths relative to the keepsake's own folder, as in the checksums file).
function compareChecksums(expected, actual) {
  const res = { matched: 0, changed: [], missing: [], added: [] };
  const listed = new Set();
  for (const e of expected) {
    listed.add(e.path);
    if (!actual.has(e.path)) res.missing.push(e.path);
    else if (actual.get(e.path) !== e.hash) res.changed.push(e.path);
    else res.matched++;
  }
  for (const p of actual.keys()) if (!listed.has(p) && p !== CHECKSUMS) res.added.push(p);
  return res;
}
