"""Taking things away: .eml, mbox, file names, attachment folders, the CSV
index, the printable record and the one-file HTML archive."""

import json
import re

from . import core, headers as hd
from .core import WS, rx
from .files import attachment_sha, display_date, visible_attachments
from .html import esc_html, frame_doc
from .threads import quoted_split


def is_ascii(s):
    return s.isascii()


def encode_word_utf8(s):
    """RFC 2047 words of at most 45 bytes, never splitting a character."""
    words, cur = [], b''
    for ch in s:
        b = core.utf8_bytes(ch)
        if len(cur) + len(b) > 45:
            words.append(cur)
            cur = b''
        cur += b
    if cur:
        words.append(cur)
    return '\r\n '.join('=?utf-8?B?' + core.base64_encode(w) + '?=' for w in words)


def encode_header_text(s):
    s = one_line(s)
    return s if is_ascii(s) and '=?' not in s else encode_word_utf8(s)


def one_line(s):
    """Line breaks never reach a header: a crafted name must not be able to add one."""
    return re.sub(r'[\r\n]+', ' ', s or '')


def encode_address(a):
    if not a:
        return ''
    raw, address = one_line(a.name), re.sub('[<>]', '', one_line(a.address))
    if not raw:
        return '<' + address + '>' if address else ''
    if not is_ascii(raw):
        name = encode_word_utf8(raw)
    elif address and not re.search(r'[()<>\[\]:;@\\,."]', raw):
        name = raw
    else:
        name = '"' + re.sub(r'(["\\])', r'\\\1', raw) + '"'
    return name + ' <' + address + '>' if address else name


_QP_TOKENS = ['=%02X' % b for b in range(256)]
for _b in list(range(33, 127)) + [32, 9]:
    if _b != 61:
        _QP_TOKENS[_b] = chr(_b)


def qp_encode(text):
    out = []
    for line in re.sub(r'\r\n?', '\n', text).split('\n'):
        toks = [_QP_TOKENS[b] for b in core.utf8_bytes(line)]
        if toks and toks[-1] in (' ', '\t'):
            toks[-1] = '=20' if toks[-1] == ' ' else '=09'
        cur = ''
        for t in toks:
            if len(cur) + len(t) > 75:
                out.append(cur + '=')
                cur = ''
            cur += t
        out.append(cur)
    return '\r\n'.join(out)


def pct5987(s):
    return ''.join(chr(b) if re.match(r'[A-Za-z0-9!#$&+\-.^_`|~]', chr(b)) else '%%%02X' % b for b in core.utf8_bytes(s))


def file_params(name):
    if is_ascii(name) and not re.search(r'["\\\r\n]', name):
        return '; name="' + name + '"', '; filename="' + name + '"'
    return '; name="' + encode_word_utf8(name).replace('\r\n ', ' ') + '"', "; filename*=utf-8''" + pct5987(name)


def export_eml(msg):
    """.eml: the original bytes when there are any; a faithful rebuild otherwise."""
    if msg.raw is not None and msg.format in ('eml', 'mbox', 'emlx'):
        return msg.raw
    seed = core.sha256(core.utf8_bytes((msg.message_id or '') + '|' + msg.subject + '|'
                                       + ('null' if msg.date_ms is None else str(msg.date_ms))))[:24]
    nl = '\r\n'
    h = []
    if msg.from_:
        h.append('From: ' + encode_address(msg.from_))
    if msg.to:
        h.append('To: ' + (',' + nl + ' ').join(map(encode_address, msg.to)))
    if msg.cc:
        h.append('Cc: ' + (',' + nl + ' ').join(map(encode_address, msg.cc)))
    h.append('Subject: ' + encode_header_text(msg.subject))
    if msg.date_ms is not None:
        h.append('Date: ' + hd.rfc2822_date(msg.date_ms, msg.date_offset))
    h.append('Message-ID: ' + (msg.message_id or '<' + seed + '@carbon-copy.invalid>'))
    if msg.in_reply_to:
        h.append('In-Reply-To: ' + msg.in_reply_to)
    if msg.references:
        h.append('References: ' + (nl + ' ').join(msg.references))
    h.append('MIME-Version: 1.0')
    h.append('X-Carbon-Copy-From: ' + {'msg': 'Outlook .msg', 'tnef': 'winmail.dat'}.get(msg.format, msg.format))
    counter = [0]

    def bnd():
        counter[0] += 1
        return '=_cc_' + seed + '_' + str(counter[0] - 1)

    def text_part():
        return ['Content-Type: text/plain; charset=utf-8' + nl + 'Content-Transfer-Encoding: quoted-printable' + nl + nl
                + qp_encode(msg.text or '')]

    def html_part():
        return ['Content-Type: text/html; charset=utf-8' + nl + 'Content-Transfer-Encoding: quoted-printable' + nl + nl
                + qp_encode(msg.html)]

    def multipart(kind, parts, b=None):
        b = b or bnd()
        out = ['Content-Type: multipart/' + kind + '; boundary="' + b + '"' + nl + nl]
        for p in parts:
            out += ['--' + b + nl] + p + [nl]
        return out + ['--' + b + '--' + nl]

    def att_part(a):
        ct, cd = file_params(a.name)
        if a.nested or a.type == 'message/rfc822':
            return ['Content-Type: message/rfc822' + nl + 'Content-Disposition: attachment' + cd + nl + nl, a.data]
        s = 'Content-Type: ' + one_line(a.type or 'application/octet-stream') + ct + nl + 'Content-Transfer-Encoding: base64' + nl
        s += 'Content-Disposition: ' + ('inline' if a.inline else 'attachment') + cd + nl
        if a.cid:
            s += 'Content-ID: <' + a.cid + '>' + nl
        return [s + nl + core.base64_encode(a.data, 76)]

    alt = multipart('alternative', [text_part(), html_part()]) if msg.html else text_part()
    inline = [a for a in msg.attachments if a.cid and ('cid:' + a.cid) in msg.html] if msg.html else []
    files = [a for a in msg.attachments if not any(a is x for x in inline)]
    rel = multipart('related', [alt] + [att_part(a) for a in inline]) if inline else alt
    if files:
        parts = [rel] + [att_part(a) for a in files]
        root = multipart('mixed', parts, bnd())
    else:
        root = rel + [nl]
    chunks = [core.utf8_bytes(nl.join(h) + nl)]
    chunks += [core.utf8_bytes(c) if isinstance(c, str) else bytes(c) for c in root]
    return b''.join(chunks)


def asctime(ms):
    y, mo, d, h, mi, s, _, wd = core.time_parts(core.date_utc(1970, 0, 1) if ms is None else ms)
    return '%s %s %2d %02d:%02d:%02d %d' % (hd.DAY_NAMES[wd], hd.MONTH_NAMES[mo - 1], d, h, mi, s, y)


_NEEDS_QUOTE = re.compile(rb'(?m)^(?=>*From )')
_SENDER_WS = re.compile('[' + WS + ']')


def export_mbox_one(m):
    """One message as mboxrd: its From_ line, the message with ">From " quoting, a blank line."""
    return mbox_entry(export_eml(m), m.from_ and m.from_.address, m.date_ms)


def mbox_entry(eml, sender, date_ms):
    """export_mbox_one from the message's .eml bytes, its sender's address and its date."""
    nl = '\r\n' if eml.find(b'\r\n', 0, min(len(eml), 4096)) >= 0 else '\n'
    sender = _SENDER_WS.sub('', sender or 'MAILER-DAEMON')
    parts = [core.utf8_bytes('From ' + sender + ' ' + asctime(date_ms) + nl), _NEEDS_QUOTE.sub(b'>', eml)]
    if eml and eml[-1] != 10:
        parts.append(nl.encode())
    parts.append(nl.encode())
    return b''.join(parts)


def export_mbox(msgs):
    """mboxrd, which Thunderbird, Apple Mail and most archivers import."""
    return b''.join(export_mbox_one(m) for m in msgs)


RESERVED = rx(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?', re.I)
_EDGES = re.compile(r'\A[.' + WS + ']+|[.' + WS + r']+\Z')
_EXT_END = re.compile(r'(\.[A-Za-z0-9]{1,5})\Z')


def safe_name(s, max_len=100):
    n = re.sub(r'[/\\]+', '-', str(s or ''))
    n = re.sub(r'[:*?"<>|\x00-\x1f\x7f]+', ' ', n)
    n = _EDGES.sub('', core.squash(n))
    if not n:
        n = 'untitled'
    if RESERVED.fullmatch(n):
        n = '_' + n
    if len(n) > max_len:
        m = _EXT_END.search(n)
        ext = m.group(1) if m else ''
        n = re.sub('[.' + WS + r']+\Z', '', n[:len(n) - len(ext)][:max_len - len(ext)]) + ext
    return n


def date_stamp(msg):
    lp = display_date(msg)
    return lp['date'] if lp else 'undated'


def eml_file_name(msg):
    lp = display_date(msg)
    when = lp['date'] + ' ' + lp['time'].replace(':', '', 1) if lp else 'undated'
    who = (msg.from_.name or msg.from_.address) if msg.from_ else 'unknown'
    return safe_name(when + ' ' + safe_name(who, 40) + ' - ' + safe_name(msg.subject or 'No subject', 80), 140) + '.eml'


_SPLIT_EXT = re.compile('(' + core.DOT + r'*?)(\.[A-Za-z0-9]{1,5})?')


def unique_path(path, used):
    p, n = path, 2
    m = _SPLIT_EXT.fullmatch(path)
    while p.lower() in used:
        p = m.group(1) + ' (' + str(n) + ')' + (m.group(2) or '')
        n += 1
    used.add(p.lower())
    return p


SCHEMES = ['by-sender', 'by-month', 'by-message', 'flat']


def by_date(msgs):
    return sorted(msgs, key=lambda m: float('inf') if m.date_ms is None else m.date_ms)


def plan_path(scheme, m, name, date=None):
    date = date or date_stamp(m)
    who = safe_name((m.from_.name or m.from_.address) if m.from_ else 'Unknown sender', 50)
    if scheme == 'by-sender':
        return who + '/' + date + ' ' + name
    if scheme == 'by-month':
        return date[:7] + '/' + date + ' ' + who + ' - ' + name
    if scheme == 'by-message':
        return safe_name(date + ' ' + (m.subject or 'No subject'), 70) + '/' + name
    return date + ' ' + name


def plan_attachments(msgs, scheme, used=None, prefix='', include_inline=False, seen=None):
    """Where each attachment goes. The same file sent twice is saved once.
    Returns [{'path', 'att', 'msg', 'dupOf', 'sha'}] in date order."""
    used = set() if used is None else used
    seen = {} if seen is None else seen
    plan = []
    for m in by_date(msgs):
        date = date_stamp(m)
        found = [a for a in m.attachments if not a.hidden] if include_inline else visible_attachments(m)
        for a in found:
            sha = attachment_sha(a)
            if sha in seen:
                plan.append({'path': seen[sha], 'att': a, 'msg': m, 'dupOf': seen[sha], 'sha': sha})
                continue
            path = unique_path(prefix + plan_path(scheme, m, safe_name(a.name, 100), date), used)
            seen[sha] = path
            plan.append({'path': path, 'att': a, 'msg': m, 'dupOf': None, 'sha': sha})
    return plan


_FORMULA = re.compile(r'[=+\-@\t]')
_NUMBER = re.compile(r'[+-]?[0-9]+([.,:][0-9]+)*')
_EDGE_WS = re.compile(r'\A[' + WS + ']|[' + WS + r']\Z')


def csv_cell(v):
    s = '' if v is None else str(v)
    if _FORMULA.match(s) and not _NUMBER.fullmatch(s):
        s = "'" + s
    if re.search('[",\r\n]', s) or _EDGE_WS.search(s):
        return '"' + s.replace('"', '""') + '"'
    return s


CSV_COLUMNS = ['Date', 'Time', 'Zone', 'From', 'From address', 'To', 'Cc', 'Subject', 'Attachments', 'Attachment names',
               'Folders or labels', 'Source file', 'Message-ID', 'Saved as', 'Notes', 'Your note']


def csv_row(m, saved_as='', note=''):
    lp = display_date(m)
    vis = visible_attachments(m)
    return [lp['date'] if lp else '', lp['time'] if lp else '', lp['zone'] if lp else '',
            m.from_.name if m.from_ else '', m.from_.address if m.from_ else '',
            '; '.join(map(hd.format_address, m.to)), '; '.join(map(hd.format_address, m.cc)),
            m.subject, len(vis), '; '.join(a.name for a in vis), '; '.join(m.labels),
            m.source['file'] if m.source else '', m.message_id, saved_as or '', '; '.join(n.code for n in m.notes), note or '']


def csv_text(rows, columns=CSV_COLUMNS):
    lines = [','.join(map(csv_cell, columns))] + [','.join(map(csv_cell, r)) for r in rows]
    return '\ufeff' + '\r\n'.join(lines) + '\r\n'


def csv_index(rows):
    """rows: [(message, saved as)]"""
    return csv_text(csv_row(m, saved) for m, saved in rows)


def human_size(n):
    if n < 1024:
        return '%d bytes' % n
    if n < 1024 * 1024:
        return core.to_fixed(n / 1024, 1 if n < 10240 else 0) + ' KB'
    if n < 1024 * 1024 * 1024:
        return core.to_fixed(n / 1048576, 1 if n < 10485760 else 0) + ' MB'
    return core.to_fixed(n / 1073741824, 1) + ' GB'


def address_line(lst):
    return ', '.join(map(hd.format_address, lst))


def record_html(msgs, title='Email record', made='', notes=None, conversation=False):
    """A printable record: one message after another, with what was attached and
    each attachment's SHA-256 so a copy can be shown to be unchanged. For a conversation,
    each message shows only what its sender wrote, not the earlier messages quoted below it."""
    rows = []
    for i, m in enumerate(msgs):
        # The oldest message keeps what it quotes: nothing earlier has an entry of its own.
        fresh, quoted = quoted_split(m.text or '', m.subject) if conversation and i > 0 else (m.text or '', '')
        lp = display_date(m)
        vis = visible_attachments(m)
        atts = ('<table class="rec-atts"><tr><th>Attachment</th><th>Size</th><th>SHA-256</th></tr>' + ''.join(
            '<tr><td>' + esc_html(a.name) + '</td><td>' + human_size(a.size) + '</td><td class="mono">' + attachment_sha(a)
            + '</td></tr>' for a in vis) + '</table>') if vis else ''
        rows.append(
            '<section class="rec-msg"><h2><span class="rec-n">' + str(i + 1) + '.</span> ' + esc_html(m.subject or '(no subject)')
            + '</h2><dl><dt>From</dt><dd>' + esc_html(hd.format_address(m.from_)) + '</dd><dt>To</dt><dd>'
            + esc_html(address_line(m.to)) + '</dd>' + ('<dt>Cc</dt><dd>' + esc_html(address_line(m.cc)) + '</dd>' if m.cc else '')
            + '<dt>Date</dt><dd>' + (lp['date'] + ' ' + lp['time'] + ' (' + lp['zone'] + ')' if lp else 'no date') + '</dd>'
            + '<dt>Message-ID</dt><dd class="mono">' + esc_html(m.message_id or 'none') + '</dd>'
            + ('<dt>Why kept</dt><dd>' + esc_html(notes[i]) + '</dd>' if notes and i < len(notes) and notes[i] else '')
            + '</dl><div class="rec-body">' + esc_html(fresh) + '</div>'
            + ('<p class="rec-cut">Earlier messages quoted below this one are left out here; each has its own entry.</p>' if quoted else '')
            + atts + '</section>')
    contents = '<ol class="rec-contents">' + ''.join(
        '<li>' + date_stamp(m) + ' \u00b7 ' + esc_html((m.from_.name or m.from_.address) if m.from_ else '') + ' \u00b7 '
        + esc_html(m.subject or '(no subject)') + '</li>' for m in msgs) + '</ol>'
    return ('<article class="record"><header><h1>' + esc_html(title or 'Email record') + '</h1><p>' + str(len(msgs)) + ' message'
            + ('' if len(msgs) == 1 else 's') + (', made ' + esc_html(made) if made else '') + '.</p>' + contents
            + '</header>' + ''.join(rows) + '</article>')


RECORD_STYLE = (
    '@page{margin:16mm 15mm 18mm;@bottom-right{content:"Page " counter(page) " of " counter(pages);font:8.5pt Helvetica,'
    'Arial,sans-serif;color:#555}}'
    'body{font:11pt/1.45 Helvetica,Arial,sans-serif;color:#1f1b2d;margin:0;padding:24px}.rec-cut{font-size:9pt;color:#555;'
    'font-style:italic}'
    '.record h1{font-size:20pt;margin:0 0 4px}.rec-msg{page-break-before:always;border-top:2px solid #1f1b2d;padding-top:10px}'
    '.rec-msg h2{font-size:13pt}.rec-n{color:#9b2346}dl{display:grid;grid-template-columns:110px 1fr;gap:2px 10px;margin:8px 0}'
    'dt{font-weight:bold}dd{margin:0}'
    '.rec-body{white-space:pre-wrap;border-left:3px solid #e3c7ce;padding-left:10px;margin:10px 0}.mono{font-family:Menlo,'
    'Consolas,monospace;font-size:8.5pt;word-break:break-all}'
    '.rec-atts{border-collapse:collapse;width:100%;font-size:9pt}.rec-atts td,.rec-atts th{border:1px solid #ccc;padding:3px '
    '6px;text-align:left}')


def record_document(msgs, title='Email record', made='', notes=None, conversation=False):
    return ('<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>' + esc_html(title or 'Email record')
            + '</title><style>' + RECORD_STYLE + '</style></head><body>' + record_html(msgs, title, made, notes, conversation)
            + '</body></html>')


def js_json(value):
    """JSON.stringify: no spaces, non-ASCII kept, lone surrogates escaped."""
    s = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return core._SURR.sub(lambda m: '\\u%04x' % ord(m.group()), s)


def script_json(value):
    """JSON that is safe inside a <script> element."""
    return js_json(value).replace('<', '\\u003c').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


_TOKEN_TYPE = re.compile(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+")


def archive_html(msgs, title='Kept mail', made='', paths=None, embed_limit=8 * 1024 * 1024, total_limit=150 * 1024 * 1024):
    """A single HTML file holding the kept messages, searchable, that opens in any browser."""
    paths = paths or {}
    budget = total_limit
    data = []
    for i, m in enumerate(msgs):
        lp = display_date(m)
        atts = []
        for a in visible_attachments(m):
            href = None
            if a.data is not None and a.size <= embed_limit and a.size <= budget:
                # Only a plain type/subtype goes into the link: the page's script puts it in an attribute unescaped.
                href = 'data:' + (a.type if _TOKEN_TYPE.fullmatch(a.type or '') else 'application/octet-stream') + ';base64,' + core.base64_encode(a.data)
                budget -= a.size
            atts.append({'name': a.name, 'size': human_size(a.size), 'href': href, 'path': paths.get(attachment_sha(a), '')})
        data.append({'i': i, 'date': lp['date'] + ' ' + lp['time'] if lp else '', 'from': hd.format_address(m.from_),
                     'to': address_line(m.to), 'cc': address_line(m.cc), 'subject': m.subject or '(no subject)',
                     'labels': m.labels, 'doc': frame_doc(m)[0], 'text': core.js_slice(m.text or '', 0, 2000), 'atts': atts})
    t = esc_html(title or 'Kept mail')
    return ('<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            'initial-scale=1"><title>' + t + '</title><style>' + ARCHIVE_STYLE + '</style></head><body><header><h1>' + t
            + '</h1><p>' + str(len(msgs)) + ' messages kept' + (' on ' + esc_html(made) if made else '')
            + '. Everything is inside this one file; it needs no internet connection.</p>'
            '<input id="q" type="search" placeholder="Search sender, subject or text" aria-label="Search the kept mail"></header>'
            '<main><ol id="list"></ol><section id="read" aria-live="polite"></section></main>'
            '<script type="application/json" id="data">' + script_json(data) + '</script><script>' + ARCHIVE_SCRIPT
            + '</script></body></html>')


ARCHIVE_STYLE = (
    'body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#f3d6dc;color:#231d33}'
    'header{padding:18px 20px;background:#231d33;color:#fbe9ed}header h1{margin:0;font-size:22px}header p{margin:4px 0 10px;'
    'opacity:.85}'
    '#q{width:100%;max-width:520px;padding:10px 12px;font:inherit;border:0;border-radius:4px}'
    'main{display:grid;grid-template-columns:minmax(240px,360px) 1fr;min-height:80vh}#list{list-style:none;margin:0;padding:0;'
    'border-right:1px solid #d7aab5;overflow:auto;max-height:85vh}'
    '#list button{display:block;width:100%;text-align:left;padding:10px 14px;border:0;border-bottom:1px solid #e7bfc8;'
    'background:none;font:inherit;cursor:pointer;color:inherit}'
    '#list button:hover,#list button[aria-current]{background:#fbe9ed}#list small{display:block;color:#6b5c72}'
    '#read{padding:16px 20px}#read h2{margin:0 0 6px}#read dl{display:grid;grid-template-columns:60px 1fr;gap:2px 10px;'
    'margin:0 0 10px}#read dt{font-weight:600}#read dd{margin:0}'
    '#read iframe{width:100%;height:60vh;border:1px solid #d7aab5;background:#fff}#read ul{padding-left:18px}'
    '@media (max-width:700px){main{grid-template-columns:1fr}#list{max-height:40vh;border-right:0}}')

ARCHIVE_SCRIPT = (  # copied literal by literal from src/model/70-export.js, which is authoritative
    '(function(){var d=JSON.parse(document.getElementById("data").textContent);var L=document.getElementById("list"),R=document.getElementById("read"),Q=document.getElementById("q");'
    'function e(s){return String(s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;"}[c]})}'
    'function show(m,b){[].forEach.call(L.querySelectorAll("button"),function(x){x.removeAttribute("aria-current")});if(b)b.setAttribute("aria-current","true");'
    'R.innerHTML="<h2>"+e(m.subject)+"</h2><dl><dt>From</dt><dd>"+e(m.from)+"</dd><dt>To</dt><dd>"+e(m.to)+"</dd>"+(m.cc?"<dt>Cc</dt><dd>"+e(m.cc)+"</dd>":"")+"<dt>Date</dt><dd>"+e(m.date)+"</dd></dl>"+'
    '(m.atts.length?"<ul>"+m.atts.map(function(a){return "<li>"+(a.href?"<a download=\\""+e(a.name)+"\\" href=\\""+e(a.href)+"\\">"+e(a.name)+"</a>":a.path?"<a href=\\""+e(a.path.split("/").map(encodeURIComponent).join("/"))+"\\">"+e(a.name)+"</a> (in the folder next to this page)":e(a.name))+" \\u00B7 "+e(a.size)+"</li>"}).join("")+"</ul>":"");'
    'var f=document.createElement("iframe");f.setAttribute("sandbox","allow-popups allow-popups-to-escape-sandbox");f.setAttribute("title","Message text");f.srcdoc=m.doc;R.appendChild(f)}'
    'function draw(){var q=Q.value.toLowerCase();L.innerHTML="";d.filter(function(m){return !q||(m.from+" "+m.subject+" "+m.text+" "+m.to).toLowerCase().indexOf(q)>=0}).forEach(function(m){'
    'var li=document.createElement("li"),b=document.createElement("button");b.innerHTML="<strong>"+e(m.subject)+"</strong><small>"+e(m.from)+" \\u00B7 "+e(m.date)+"</small>";b.onclick=function(){show(m,b)};li.appendChild(b);L.appendChild(li)})}'
    'Q.oninput=draw;draw();if(d.length)show(d[0],L.querySelector("button"))})();')


# ---------------------------------------------------------------------------
# Fingerprints: every keepsake carries checksums.sha256, in the format "shasum -a 256 -c" and
# "sha256sum -c" read, so anyone can show later that nothing in it has changed.

CHECKSUMS = 'checksums.sha256'
_SUM_LINE = re.compile('([0-9a-fA-F]{64}) [ *](' + core.DOT + r'+)\Z')
_LINE_BREAK = re.compile(r'\r?\n')


def checksum_text(entries):
    """entries: [(path, hash)]. One "hash  path" line each."""
    return '\n'.join(h + '  ' + path for path, h in entries) + '\n'


def parse_checksums(text):
    """[{'hash', 'path'}] from "hash  path" or "hash *path" lines (any case, a BOM allowed); others are passed over."""
    text = text or ''
    if text.startswith('\ufeff'):
        text = text[1:]
    out = []
    for line in _LINE_BREAK.split(text):
        m = _SUM_LINE.match(line)
        if m:
            out.append({'hash': m.group(1).lower(), 'path': m.group(2)})
    return out


def compare_checksums(expected, actual):
    """expected: parse_checksums(); actual: {path: hash} for the files present (paths relative to the keepsake's own
    folder). Returns {'matched', 'changed', 'missing', 'added'}; the checksums file itself is never added."""
    res = {'matched': 0, 'changed': [], 'missing': [], 'added': []}
    listed = set()
    for e in expected:
        listed.add(e['path'])
        if e['path'] not in actual:
            res['missing'].append(e['path'])
        elif actual[e['path']] != e['hash']:
            res['changed'].append(e['path'])
        else:
            res['matched'] += 1
    res['added'] = [p for p in actual if p not in listed and p != CHECKSUMS]
    return res
