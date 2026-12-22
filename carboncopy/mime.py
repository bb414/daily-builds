"""MIME: the structure of .eml files and of each message in a mailbox."""

import re

from . import core, headers as hd
from . import html as html_mod, outlook
from .core import BOL, EOL, WS, rx, trim

MAX_DEPTH = 24


class Part:
    __slots__ = ('src', 'headers', 'ctype', 'params', 'disposition', 'dparams', 'cte', 'body_start', 'body_end',
                 'children', 'message', 'no_end', 'depth', 'too_deep', 'broken_multipart', '_decoded')

    def __init__(self, **kw):
        self.children = self.message = self._decoded = None
        self.no_end = self.too_deep = self.broken_multipart = False
        for k, v in kw.items():
            setattr(self, k, v)


class Message:
    """One message, in the shape the browser model gives it."""

    def __init__(self, fmt):
        self.format, self.kind, self.subject = fmt, 'email', ''
        self.from_ = self.sender = None
        self.to, self.cc, self.bcc, self.reply_to = [], [], [], []
        self.date_ms, self.date_offset, self.date_raw = None, 0, ''
        self.message_id, self.in_reply_to, self.references = '', '', []
        self.mailer, self.labels, self.thread_id = '', [], ''
        self.text, self.html, self.body_from = '', '', 'text'
        self.attachments, self.calendar, self.notes = [], [], []
        self.flags, self.headers = {}, []
        self.raw = self.source = None
        self.message_class = ''

    def __repr__(self):
        return '<Message %r>' % self.subject


class Attachment:
    def __init__(self, name, type_, data, cid='', inline=False, hidden=False, from_tnef=False, nested=None):
        self.name, self.type, self.data, self.size = name, type_, bytes(data), len(data)
        self.cid, self.inline, self.hidden, self.from_tnef, self.nested = cid, inline, hidden, from_tnef, nested
        self._sha = None

    def __repr__(self):
        return '<Attachment %r %s>' % (self.name, self.type)


def make_attachment(name, type_, data, **extra):
    return Attachment(name, type_, data, **extra)


def add_note(msg, code, extra=''):
    if not any(n.code == code for n in msg.notes):
        msg.notes.append(core.Note(code, extra))


def parse_entity(src, start, end, depth, default_type=None):
    he, body_start = hd.find_header_end(src, start, end)
    headers = hd.parse_header_text(hd.header_text(src[start:he]))
    ctype, params = hd.parse_params(hd.header_get(headers, 'content-type') or default_type or 'text/plain')
    if not ctype or '/' not in ctype:
        ctype = default_type or 'text/plain'
    disp, dparams = hd.parse_params(hd.header_get(headers, 'content-disposition') or '')
    part = Part(src=src, headers=headers, ctype=ctype, params=params, disposition=disp, dparams=dparams,
                cte=trim((hd.header_get(headers, 'content-transfer-encoding') or '').lower()),
                body_start=body_start, body_end=end, depth=depth)
    if ctype.startswith('multipart/'):
        if depth >= MAX_DEPTH:
            part.too_deep = True
            return part
        b = params.get('boundary')
        split = split_multipart(src, body_start, end, b) if b else None
        if split:
            part.no_end = split[1]
            child_default = 'message/rfc822' if ctype == 'multipart/digest' else 'text/plain'
            part.children = [parse_entity(src, r0, r1, depth + 1, child_default) for r0, r1 in split[0]]
        else:
            part.ctype = 'text/plain'
            part.broken_multipart = True
    elif ctype in ('message/rfc822', 'message/global'):
        if depth >= MAX_DEPTH:
            part.too_deep = True
            return part
        inner = decode_part_bytes(part)['bytes']
        part.message = parse_entity(inner, 0, len(inner), depth + 1)
    return part


def _at(b, i):
    return b[i] if 0 <= i < len(b) else -1


def split_multipart(src, start, end, boundary):
    """([(start, end) of each part], no_end) or None when the boundary never appears."""
    delim = core.latin1_bytes('--' + boundary)
    ranges, pos, part_start, no_end, found = [], start, -1, True, False
    while pos < end:
        i = src.find(delim, max(0, pos), end)
        if i < 0:
            break
        at_line_start = i == start or _at(src, i - 1) == 10
        j = i + len(delim)
        is_close = _at(src, j) == 45 and _at(src, j + 1) == 45
        if is_close:
            j += 2
        k = j
        while k < end and _at(src, k) in (32, 9):
            k += 1
        line_ends = k >= end or _at(src, k) in (13, 10)
        if not at_line_start or not line_ends:
            pos = i + 1
            continue
        found = True
        if part_start >= 0:
            e = i
            if e > part_start and _at(src, e - 1) == 10:
                e -= 1
            if e > part_start and _at(src, e - 1) == 13:
                e -= 1
            ranges.append((part_start, max(part_start, e)))
        if _at(src, k) == 13:
            k += 1
        if _at(src, k) == 10:
            k += 1
        if is_close:
            no_end, part_start = False, -1
            break
        part_start = pos = k
    if not found:
        return None
    if 0 <= part_start <= end:
        ranges.append((part_start, end))
    return ranges, no_end


_UU_BEGIN = re.compile(r'begin [0-7]{3,4} ')


def decode_part_bytes(part):
    if part._decoded is not None:
        return part._decoded
    raw = part.src[part.body_start:part.body_end]
    if part.cte == 'base64':
        data, damaged, leftover = core.base64_decode(raw)
        res = {'bytes': data, 'damaged': damaged, 'leftover': leftover}
    elif part.cte == 'quoted-printable':
        res = {'bytes': core.qp_decode(raw)}
    elif part.cte in ('x-uuencode', 'uuencode', 'x-uue'):
        lines = re.split(r'\r?\n', core.latin1(raw))
        b = next((n for n, l in enumerate(lines) if _UU_BEGIN.match(l)), -1)
        res = {'bytes': core.uu_decode_lines(lines[b + 1:])}
    else:
        res = {'bytes': bytes(raw)}
    part._decoded = res
    return res


_BREAKS = re.compile(r'[\r\n\t]+')
_CRLF = re.compile(r'\r\n?')
_BLANKS = re.compile(r'\n{3,}')


def part_filename(part):
    return trim(_BREAKS.sub(' ', part.dparams.get('filename') or part.params.get('name') or ''))


TYPE_EXT = {
    'application/pdf': '.pdf', 'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif', 'image/webp': '.webp',
    'text/plain': '.txt', 'text/html': '.html', 'text/csv': '.csv', 'text/calendar': '.ics', 'application/ics': '.ics',
    'message/rfc822': '.eml', 'application/zip': '.zip', 'application/msword': '.doc', 'application/vnd.ms-excel': '.xls',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': '.pptx',
    'audio/mpeg': '.mp3', 'video/mp4': '.mp4', 'application/ms-tnef': '.dat',
}
EXT_TYPE = {}
for _t, _e in TYPE_EXT.items():
    EXT_TYPE.setdefault(_e, _t)
EXT_TYPE['.jpeg'] = 'image/jpeg'
EXT_TYPE['.dat'] = 'application/octet-stream'
_EXT = rx(r'\.[A-Za-z0-9]{1,5}\Z')


def ext_for(type_):
    return TYPE_EXT.get(type_, '.bin')


def type_for_name(name, fallback=None):
    m = _EXT.search(name or '')
    return (m and EXT_TYPE.get(m.group().lower())) or fallback or 'application/octet-stream'


_ID = re.compile('<[^<>' + WS + ']+>')
_NOT_ID = re.compile('[<>' + WS + ']')


def clean_id(v):
    if not v:
        return ''
    m = _ID.search(v)
    return m.group() if m else '<' + _NOT_ID.sub('', trim(v)) + '>'


def fill_from_headers(msg, headers, ctx=None):
    get = lambda n: hd.header_get(headers, n)  # noqa: E731
    msg.headers = headers
    msg.subject = core.squash(hd.decode_words(get('subject') or ''))
    msg.from_ = (hd.parse_address_list(get('from')) or [None])[0] or (hd.parse_address_list(get('sender')) or [None])[0]
    msg.to = hd.parse_address_list(', '.join(hd.header_all(headers, 'to')))
    msg.cc = hd.parse_address_list(', '.join(hd.header_all(headers, 'cc')))
    msg.bcc = hd.parse_address_list(', '.join(hd.header_all(headers, 'bcc')))
    msg.reply_to = hd.parse_address_list(get('reply-to'))
    msg.date_raw = get('date') or ''
    d = hd.parse_date(msg.date_raw)
    if not d:
        rec = get('received')
        if rec and ';' in rec:
            d = hd.parse_date(rec[rec.rfind(';') + 1:])
    if not d and ctx and ctx.get('from_line_date'):
        fd = hd.parse_date(ctx['from_line_date'])
        if fd and fd[0] != 0:  # export_mbox writes 1 January 1970 for a message with no date
            d = fd
    if d:
        msg.date_ms, msg.date_offset = d[0], d[1]
        if d[2] and msg.date_raw:
            add_note(msg, 'date-guessed')
    else:
        add_note(msg, 'no-date')
    mid = get('message-id')
    msg.message_id = clean_id(mid) if mid else ''
    msg.in_reply_to = clean_id(get('in-reply-to')) if get('in-reply-to') else ''
    msg.references = _ID.findall(get('references') or '')
    msg.mailer = trim(get('x-mailer') or get('user-agent') or '')
    labels = get('x-gmail-labels')
    if labels:
        msg.labels = split_labels(labels)
    msg.thread_id = trim(get('x-gm-thrid') or '')
    moz = get('x-mozilla-status')
    if moz and core.to_int32(core.js_parse_int(moz, 16)) & 0x0008:
        msg.flags['deleted'] = True
        add_note(msg, 'deleted')


def split_labels(s):
    out, cur, q = [], [], False
    for ch in s:
        if ch == '"':
            q = not q
            continue
        if ch == ',' and not q:
            if trim(''.join(cur)):
                out.append(trim(''.join(cur)))
            cur = []
            continue
        cur.append(ch)
    if trim(''.join(cur)):
        out.append(trim(''.join(cur)))
    return out


def is_body_part(part):
    return part.disposition != 'attachment' and not part_filename(part)


def message_from_mime(data, ctx=None):
    ctx = ctx or {}
    data = bytes(data)
    root = parse_entity(data, 0, len(data), ctx.get('depth') or 0)
    msg = Message(ctx.get('format') or 'eml')
    msg.raw = data
    fill_from_headers(msg, root.headers, ctx)
    plains, htmls = [], []
    collect_parts(msg, root, plains, htmls, ctx)
    finish_bodies(msg, plains, htmls)
    return msg


_UU = re.compile(BOL + r'begin [0-7]{3,4} ([^\n]+)\n([\s\S]*?)' + BOL + r'end[ \t]*' + EOL)
_TRAILING = re.compile(r'[ \t]+' + EOL)


def tidy_text(text):
    """.replace(/[ \\t]+$/gm, '').replace(/\\n{3,}/g, '\\n\\n').trim()"""
    return trim(_BLANKS.sub('\n\n', _TRAILING.sub('', text)))


def finish_bodies(msg, plains, htmls):
    text = _CRLF.sub('\n', '\n\n'.join(plains))
    while 'begin ' in text:  # old-style uuencoded files inside the text
        m = _UU.search(text)
        if not m:
            break
        name = trim(m.group(1))
        msg.attachments.append(make_attachment(name, type_for_name(name), core.uu_decode_lines(m.group(2).split('\n'))))
        text = text[:m.start()] + '[' + name + ' taken out as a file]' + text[m.end():]
        add_note(msg, 'uuencoded')
    msg.text = tidy_text(text)
    msg.html = '\n'.join(htmls)
    if msg.html and not msg.text:
        msg.text = html_mod.html_to_text(msg.html)
        msg.body_from = 'html'


def same_bytes(a, b):
    return a is not None and b is not None and a == b


_P7M = rx(r'smime\.p7m\Z', re.I)
_WINMAIL = rx(r'winmail\.dat\Z', re.I)
_CID_STRIP = re.compile('[<>' + WS + ']')


def collect_parts(msg, part, plains, htmls, ctx):
    t = part.ctype
    if part.too_deep:
        add_note(msg, 'nested-limit')
        return
    if part.children is not None:
        if part.no_end:
            last = part.children[-1] if part.children else None
            d = last is not None and last.children is None and decode_part_bytes(last)
            if (last is None or (d and (d.get('leftover') or (last.cte == 'base64' and len(d['bytes']) == 0)))
                    or last.body_start >= last.body_end):
                add_note(msg, 'cut-short')
                msg.flags['cutShort'] = True
            else:
                add_note(msg, 'no-end-boundary')
        if t == 'multipart/signed':
            msg.flags['signed'] = True
            add_note(msg, 'signed')
            if part.children:
                collect_parts(msg, part.children[0], plains, htmls, ctx)
            for c in part.children[1:]:
                msg.attachments.append(make_attachment(part_filename(c) or 'signature.p7s', c.ctype,
                                                       decode_part_bytes(c)['bytes'], hidden=True))
            return
        if t == 'multipart/encrypted':
            msg.flags['encrypted'] = True
            add_note(msg, 'encrypted')
            return
        for c in part.children:
            collect_parts(msg, c, plains, htmls, ctx)
        return
    if part.message is not None:
        inner_bytes = part.message.src
        nested = message_from_mime(inner_bytes, {'depth': part.depth + 1, 'format': 'eml'})
        name = part_filename(part) or ((nested.subject or 'Attached message') + '.eml')
        msg.attachments.append(make_attachment(name, 'message/rfc822', inner_bytes, nested=nested))
        return
    dec = decode_part_bytes(part)
    if dec.get('damaged'):
        add_note(msg, 'damaged-base64')
    if part.broken_multipart:
        add_note(msg, 'no-end-boundary')
    fname = part_filename(part)
    if t in ('application/pkcs7-mime', 'application/x-pkcs7-mime'):
        st = (part.params.get('smime-type') or '').lower()
        if st in ('enveloped-data', 'authenveloped-data') or _P7M.search(fname):
            msg.flags['encrypted'] = True
            add_note(msg, 'encrypted')
        msg.attachments.append(make_attachment(fname or 'smime.p7m', t, dec['bytes'], hidden=True))
        return
    if t in ('application/ms-tnef', 'application/vnd.ms-tnef') or _WINMAIL.match(fname):
        tnef = outlook.read_tnef(dec['bytes'])
        msg.attachments.append(make_attachment(fname or 'winmail.dat', 'application/ms-tnef', dec['bytes'], hidden=not tnef['error']))
        if not tnef['error']:
            add_note(msg, 'tnef-opened')
            for a in tnef['attachments']:
                a.from_tnef = True
                msg.attachments.append(a)
            trivial = core.js_len(core.squash(''.join(plains))) < 80 and not htmls
            if trivial and (tnef['text'] or tnef['html']):
                plains.clear()
                if tnef['html']:
                    htmls.append(tnef['html'])
                if tnef['text']:
                    plains.append(tnef['text'])
                for n in tnef['notes']:
                    add_note(msg, n.code)
        return
    if t in ('text/calendar', 'application/ics'):
        events = parse_ics(core.decode_text(dec['bytes'], part.params.get('charset') or 'utf-8')[0])
        if events and not msg.calendar:
            msg.calendar = events
        if any(same_bytes(a.data, dec['bytes']) for a in msg.attachments):
            return
        msg.attachments.append(make_attachment(fname or 'invite.ics', 'text/calendar', dec['bytes']))
        return
    if t in ('text/plain', 'text/html', 'message/delivery-status', 'message/disposition-notification') and is_body_part(part):
        text, _, note = core.decode_text(dec['bytes'], part.params.get('charset'))
        if note:
            add_note(msg, note)
        (htmls if t == 'text/html' else plains).append(text)
        return
    cid = _CID_STRIP.sub('', hd.header_get(part.headers, 'content-id') or '')
    name = fname or (cid.split('@')[0] if cid else 'attachment-%d' % (len(msg.attachments) + 1))
    if not _EXT.search(name):
        name += ext_for(t)
    type_ = type_for_name(name, t) if t == 'application/octet-stream' else t
    msg.attachments.append(make_attachment(name, type_, dec['bytes'], cid=cid, inline=bool(cid) and part.disposition != 'attachment'))


# Calendar invitations: just enough of iCalendar to say what and when.

def parse_ics(text):
    lines = re.sub(r'\n[ \t]', '', re.sub(r'\r\n?', '\n', text)).split('\n')
    events, cur, method = [], None, ''
    for line in lines:
        colon = line.find(':')
        if colon < 0:
            continue
        left, value = line[:colon], line[colon + 1:]
        name, *param_bits = left.split(';')
        key = name.upper()
        if key == 'METHOD':
            method = trim(value)
        if key == 'BEGIN' and trim(value).upper() == 'VEVENT':
            cur = {'summary': '', 'location': '', 'start': None, 'end': None, 'organizer': '', 'method': method}
        elif key == 'END' and trim(value).upper() == 'VEVENT' and cur:
            events.append(cur)
            cur = None
        elif cur:
            unesc = re.sub(r'\\([,;\\])', r'\1', re.sub(r'\\n', '\n', value, flags=re.I | re.A))
            if key == 'SUMMARY':
                cur['summary'] = unesc
            elif key == 'LOCATION':
                cur['location'] = unesc
            elif key == 'ORGANIZER':
                cn = next((p for p in param_bits if re.match('CN=', p, re.I | re.A)), '')
                cur['organizer'] = re.sub('^CN=', '', cn, flags=re.I | re.A).replace('"', '') or re.sub('^mailto:', '', value, flags=re.I | re.A)
            elif key in ('DTSTART', 'DTEND'):
                tz = re.sub('^TZID=', '', next((p for p in param_bits if re.match('TZID=', p, re.I | re.A)), ''), flags=re.I | re.A)
                cur['start' if key == 'DTSTART' else 'end'] = ics_time(trim(value), tz)
    return events


def ics_time(v, tzid):
    m = re.fullmatch(r'([0-9]{4})([0-9]{2})([0-9]{2})(?:T([0-9]{2})([0-9]{2})([0-9]{2})?(Z)?)?', v)
    if not m:
        return {'text': v, 'ms': None, 'allDay': False, 'tzid': tzid}
    g = m.groups()
    ms = core.date_utc(int(g[0]), int(g[1]) - 1, int(g[2]), int(g[3] or 0), int(g[4] or 0), int(g[5] or 0))
    return {'text': v, 'ms': ms if g[6] else None, 'local': None if g[6] else ms, 'allDay': not g[3], 'tzid': tzid}
