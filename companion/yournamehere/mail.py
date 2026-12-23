"""Email templates, and writing emails as .eml files."""
import re
import zlib
from dataclasses import dataclass

from .fields import SYNTAXES, TYPED_FIELD, has_each, names_a_column, parse_typed_field, typed_fields
from .jslike import head_units, rx, sub, sub1, test, trim
from .lists import clean_email, file_ext
from .templates import FieldCollector, Template, context_snippet
from .textio import UserError, b64decode, b64encode, decode_charset, decode_text, qp_bytes, utf8
from .xmltree import decode_entities


# ---------------------------------------------------------------- reading a template

def decode_words(s):
    """=?charset?B|Q?...?= in headers"""
    def word(m):
        data = b64decode(m[3]) if m[2].upper() == 'B' else qp_bytes(m[3].replace('_', ' '))
        return decode_charset(data, m[1])
    return sub(r'=\?([^?]+)\?([BbQq])\?([^?]*)\?=(\s+(?==\?))?', word, s or '')


def _headers(block):
    out = {}
    for line in re.sub(r'\n[ \t]+', ' ', block.replace('\r\n', '\n')).split('\n'):
        name, colon, value = line.partition(':')
        if colon and name:
            out.setdefault(trim(name).lower(), trim(value))
    return out


def _header_param(value, name):
    m = rx(name + r'\*?=("([^"]*)"|[^;\s]+)', 'i').search(value or '')
    return (m[2] if m[2] is not None else m[1]) if m else ''


def parse_mime(raw):
    """A small MIME reader for .eml drafts used as templates: (headers, text, html, names of attached files)."""
    head, _, body = raw.replace('\r\n', '\n').partition('\n\n')
    headers = _headers(head)
    full_type = headers.get('content-type') or ''
    kind = (full_type or 'text/plain').lower()
    text = html = ''
    files = []
    if kind.startswith('multipart/'):
        boundary = _header_param(full_type, 'boundary')
        for piece in body.split('--' + boundary)[1:] if boundary else []:
            if piece.startswith('--'):
                break
            _, sub_text, sub_html, sub_files = parse_mime(piece.removeprefix('\n'))
            text, html = text or sub_text, html or sub_html
            files += sub_files
        return headers, text, html, files
    placed = headers.get('content-disposition') or ''
    file = decode_words(_header_param(placed, 'filename') or _header_param(full_type, 'name'))
    if 'attachment' in placed.lower() or file and not kind.startswith('text/'):
        return headers, '', '', [file or 'a file']
    how = (headers.get('content-transfer-encoding') or '').lower()
    charset = _header_param(full_type, 'charset') or 'utf-8'
    if how in ('base64', 'quoted-printable'):
        body = decode_charset(b64decode(body) if how == 'base64' else qp_bytes(body), charset)
    elif body.isascii():
        body = decode_charset(body.encode(), charset)
    if kind.startswith('text/html'):
        html = body
    elif kind.startswith('text/'):
        text = body
    return headers, text, html, files


def html_to_text(html):
    s = re.sub(r'(?is)<(script|style).*?</\1>', '', html)
    s = sub(r'<br\s*\/?>', '\n', s, 'i')
    s = re.sub('(?i)</(p|div|h[1-6]|li|tr)>', '\n\n', s)
    s = re.sub(r'[ \t]+', ' ', decode_entities(re.sub('<[^>]+>', '', s)))
    return trim(re.sub(r'\n{3,}', '\n\n', s))


def _looks_like_message(text):
    return (test(r'^(from|to|subject|mime-version|x-unsent|received|date):', text[:300], 'im')
            and re.search(r'\n\r?\n', text) and test(r'^[\w-]+:', text))


def read_email_template(name, data):
    """Read an email template.

    A text or Markdown file with optional Subject:, To: and Cc: lines at the
    top, an HTML file, or a saved .eml draft.
    """
    ext = file_ext(name)
    if ext in ('msg', 'oft'):
        raise UserError(f"{name} is an Outlook {'template' if ext == 'oft' else 'message'} file, which this page cannot open. Open it in Outlook and copy its subject and text into the email box here.")
    text = decode_text(data)[0]
    tpl = Template('email', name)
    if ext == 'eml' or _looks_like_message(text):
        headers, tpl.text, html, files = parse_mime(text)
        tpl.subject, tpl.to, tpl.cc, tpl.bcc, tpl.reply_to, tpl.sender = (
            decode_words(headers.get(h)) for h in ('subject', 'to', 'cc', 'bcc', 'reply-to', 'from'))
        if tpl.to and not test(TYPED_FIELD, tpl.to):
            tpl.notes.append(f"This draft was addressed to {tpl.to}. Each email goes to the person's own address from the list instead.")
            tpl.to = ''
        if files:
            tpl.notes.append(f"{' and '.join(files)} was attached to this draft. Attachments are not carried over: add the file again under “The same file for everyone”.")
        tpl.html = re.sub('(?i)%7D%7D', '}}', re.sub('(?i)%7B%7B', '{{', html))
        tpl.text = tpl.text or (html_to_text(html) if html else '')
    elif ext in ('html', 'htm') or test(r'^\s*<(!doctype|html)', text, 'i'):
        title = re.search('(?is)<title>(.*?)</title>', text)
        tpl.subject = decode_entities(trim(title[1])) if title else ''
        body = re.search('(?is)<body[^>]*>(.*)</body>', text)
        tpl.html = trim(body[1] if body else text)
        tpl.text = html_to_text(tpl.html)
    else:
        lines = re.split('\r\n|\r|\n', text)
        i = 0
        while i < len(lines):
            m = rx(r'^(subject|to|cc|bcc|reply-to)\s*:\s*(.*)$', 'i').search(lines[i])
            if not m:
                break
            setattr(tpl, m[1].lower().replace('-', '_'), trim(m[2]))
            i += 1
        while 0 < i < len(lines) and not trim(lines[i]):
            i += 1
        tpl.text = sub1(r'\s+$', '', '\n'.join(lines[i:])) + '\n'
        if not tpl.subject:
            tpl.notes.append('There is no "Subject:" line at the top, so the emails have no subject yet. Add one in the box.')
    tpl.fields = scan_text_fields([tpl.subject, tpl.to, tpl.cc, tpl.text], None)
    return tpl


def scan_text_fields(texts, known_columns):
    found = FieldCollector()
    for t in filter(None, texts):
        for m, ref in typed_fields(t):
            if ref.syntax != 'square' or names_a_column(ref.name, known_columns or []):
                found.add(ref, context_snippet(t, m.start(), m.end()), 'email')
    return found.list()


# ---------------------------------------------------------------- filling text

def each_lines(text, value):
    """Repeat each line that holds {{each}} for every row a person has."""
    if not has_each(text):
        return text
    out = []
    for line in text.split('\n'):
        if not has_each(line):
            out.append(line)
            continue
        for row in value.rows():
            s = re.sub(' {2,}', ' ', fill_text(line, lambda ref: value(ref, row), None, value.columns))
            out.append(sub1(r'^ +(?=\S)', '', sub1('^( *[-*•]) +', r'\1 ', s)))
        if not value.rows():
            out.append('')
    return '\n'.join(out)


def each_html(html, value):
    """The same for HTML: the table row, list item or paragraph around {{each}}."""
    if not has_each(html):
        return html
    rows = value.rows()

    def repeat(m):
        if not has_each(m.group()):
            return m.group()
        return ''.join(fill_text(m.group(), lambda ref: value(ref, row), esc_html, value.columns) for row in rows)
    for tag in ('tr', 'li', 'p', 'div'):
        html = sub(rf'<{tag}\b[^>]*>(?:(?!<{tag}\b|</{tag}>)[\s\S])*</{tag}>', repeat, html, 'i')
    return html


def fill_text(text, value, escape, known_columns):
    """Fill typed placeholders in a piece of text.

    escape is applied to values (for HTML); known_columns decides whether
    [Square brackets] count.
    """
    def fill(m):
        inner = m[m.lastindex]
        ref = parse_typed_field(decode_entities(inner) if escape else inner, SYNTAXES[m.lastindex - 1])
        if ref.syntax == 'square' and not names_a_column(ref.name, known_columns or []):
            return m.group()
        s = value(ref).text
        return escape(s) if escape else s
    return sub(TYPED_FIELD, fill, text or '')


def esc_html(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


@dataclass
class Message:
    subject: str = ''
    text: str = ''
    html: str = ''
    to: str = ''
    cc: str = ''
    bcc: str = ''
    reply_to: str = ''
    sender: str = ''
    to_name: str = ''


def render_email(tpl, value, known_columns):
    def fill(text):
        return fill_text(text, value, None, known_columns)
    return Message(
        subject=trim(sub(r'\s*\n\s*', ' ', fill(tpl.subject))),
        text=fill(each_lines(tpl.text, value)),
        html=fill_text(each_html(tpl.html, value), value, esc_html, known_columns),
        to=trim(fill(tpl.to)), cc=trim(fill(tpl.cc)), bcc=trim(fill(tpl.bcc)), reply_to=tpl.reply_to, sender=tpl.sender)


# ---------------------------------------------------------------- writing .eml files

@dataclass
class Address:
    name: str
    address: str


def encode_word(s):
    if s.isascii():
        return s
    # split on character boundaries so no encoded word exceeds 75 characters
    out, chunk = [], ''
    for ch in s:
        if len(utf8(chunk + ch)) > 42:
            out.append(chunk)
            chunk = ''
        chunk += ch
    out.append(chunk)
    return '\r\n '.join(f'=?UTF-8?B?{b64encode(utf8(c))}?=' for c in out)


def format_address(a):
    name = head_units(a.name, 200)
    if not name:
        return a.address
    if not name.isascii():
        name = encode_word(name)
    elif re.search(r'[()<>@,;:\\".\[\]]', name):
        name = '"' + re.sub(r'(["\\])', r'\\\1', name) + '"'
    return f'{name} <{a.address}>'


def parse_address_list(s):
    """Split "a@x.com; Name <b@y.com>, c@z.com" into addresses."""
    out = []
    for part in rx(r'[;,](?=(?:[^"]*"[^"]*")*[^"]*$)').split(s or ''):
        p = trim(part)
        if not p:
            continue
        m = rx('^(.*?)<([^<>]+)>$').search(p)
        if m:
            out.append(Address(sub('^"|"$', '', trim(m[1])), clean_email(m[2])))
        else:
            out.append(Address('', clean_email(p)))
    return out


def qp_encode(text):
    lines, line = [], ''

    def finish():
        # spaces at the end of a line must be encoded
        lines.append(line[:-1] + f'={ord(line[-1]):02X}' if line[-1:] in (' ', '\t') else line)

    for b in utf8(re.sub('\r\n|\r|\n', '\n', text)):
        if b == 10:
            finish()
            line = ''
            continue
        piece = chr(b) if (33 <= b <= 126 and b != 61) or b in (32, 9) else f'={b:02X}'
        if len(line) + len(piece) > 75:
            lines.append(line + '=')
            line = ''
        line += piece
    finish()
    return '\r\n'.join(lines)


MIME_TYPES = {
    'pdf': 'application/pdf', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'gif': 'image/gif', 'txt': 'text/plain', 'csv': 'text/csv',
    'ics': 'text/calendar', 'zip': 'application/zip', 'html': 'text/html', 'odt': 'application/vnd.oasis.opendocument.text',
}


def _attachment(name, data):
    safe = re.sub('["\\\\\r\n]', '_', name)
    n = encode_word(safe).replace('\r\n ', '')
    b64 = b64encode(data)
    lines = '\r\n'.join(b64[i:i + 76] for i in range(0, len(b64), 76))
    return (f'Content-Type: {MIME_TYPES.get(file_ext(name), "application/octet-stream")}; name="{n}"\r\n'
            f'Content-Disposition: attachment; filename="{n}"\r\nContent-Transfer-Encoding: base64\r\n\r\n{lines}')


def build_eml(msg, attachments=(), draft=True, extra=()):
    """An email as the text of an .eml file. attachments are (name, bytes) pairs; extra is more header lines.

    X-Unsent, on drafts, tells Outlook to open the file as a new message ready
    to send rather than as one already received.
    """
    seed = f"{zlib.crc32(utf8(msg.to + '|' + msg.subject + '|' + '|'.join(n for n, _ in attachments))):08x}"
    to = parse_address_list(msg.to)
    if msg.to_name and len(to) == 1 and not to[0].name:
        to[0].name = msg.to_name
    headers = ['X-Unsent: 1'] if draft else []

    def add(name, addresses, joiner):
        headers.append(f'{name}: ' + joiner.join(map(format_address, addresses)))
    if msg.sender:
        add('From', parse_address_list(msg.sender), ', ')
    if to:
        add('To', to, ',\r\n ')
    if msg.cc:
        add('Cc', parse_address_list(msg.cc), ',\r\n ')
    if msg.bcc:
        add('Bcc', parse_address_list(msg.bcc), ',\r\n ')
    if msg.reply_to:
        add('Reply-To', parse_address_list(msg.reply_to), ', ')
    headers += ['Subject: ' + encode_word(msg.subject), *extra, 'MIME-Version: 1.0']
    qp = 'charset="UTF-8"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n'
    body = f'Content-Type: text/plain; {qp}{qp_encode(msg.text)}'
    if msg.html:
        page = msg.html if test(r'<html[\s>]', msg.html, 'i') else f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>{msg.html}</body></html>'
        b = f'=_alt_{seed}'
        body = f'Content-Type: multipart/alternative; boundary="{b}"\r\n\r\n--{b}\r\n{body}\r\n--{b}\r\nContent-Type: text/html; {qp}{qp_encode(page)}\r\n--{b}--'
    if not attachments:
        return '\r\n'.join(headers) + '\r\n' + body + '\r\n'
    b = f'=_mix_{seed}'
    parts = [body] + [_attachment(n, data) for n, data in attachments]
    return ('\r\n'.join(headers) + f'\r\nContent-Type: multipart/mixed; boundary="{b}"\r\n\r\nThis is a message in MIME format.\r\n'
            + ''.join(f'--{b}\r\n{p}\r\n' for p in parts) + f'--{b}--\r\n')
