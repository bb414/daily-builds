"""What a file is, reading it, and summing up what came out."""

import math
import re
from collections import Counter

from . import containers, core, headers as hd, mime, outlook
from .core import WS, rx

FILE_ERRORS = {
    'pst': 'This is an Outlook data file (.pst or .ost): a whole mailbox in Outlook\u2019s private database format, which this '
           'tool does not read. In Outlook, select the messages you want and drag them into a folder on your computer; they '
           'are saved as .msg files you can drop here.',
    'olm': 'This is an Outlook for Mac archive (.olm), which this tool does not read. In Outlook for Mac, select the messages '
           'and drag them to a folder in Finder; they are saved as .eml files you can drop here.',
    'damaged-msg': 'This Outlook item is damaged',
    'not-msg': 'This is an older Microsoft Office document (Word, Excel or PowerPoint 97 to 2003), not an email.',
    'office': 'This is a Word, Excel or PowerPoint file, not an email.',
    'pdf': 'This is a PDF document, not an email, whatever its name says.',
    'image': 'This is a picture, not an email.',
    'p7m': core.NOTE_TEXT['encrypted'],
    'empty': 'This file is empty.',
    'unknown': 'This does not look like an email file. Carbon copy reads .eml, .msg, winmail.dat, .mbox, .emlx and zips of them.',
    'damaged-zip': 'This zip is damaged or incomplete, so its contents could not be listed.',
    'too-big': 'This file is too big to open in one go here.',
}


def file_error(code, detail=''):
    text = FILE_ERRORS.get(code, code)
    if code == 'damaged-msg':
        text += (': ' + detail if detail else '') + '. Ask the sender to send it again, or to forward the email itself rather than attaching it.'
    return {'code': code, 'text': text}


_EMLX_HEAD = re.compile('[' + WS + ']*[0-9]+[' + WS + r']*\r?\n[!-9;-~]+:')
_KNOWN = rx(core.BOL + '(from|to|subject|date|received|message-id|mime-version|content-type|return-path|delivered-to|'
            'cc|reply-to|x-mailer|sender):', re.I)


def sniff(name, data):
    """What a file is from its first bytes and its name: eml, mbox, emlx, msg, tnef, zip, pst, pdf, image, p7m, empty or unknown."""
    lname = (name or '').lower()
    if not len(data):
        return 'empty'
    if core.starts_with(data, outlook.CFB_SIG):
        return 'msg'
    if len(data) >= 4 and core.u32(data, 0) == 0x223E9F78:
        return 'tnef'
    if core.starts_with(data, b'!BDN'):
        return 'pst'
    if core.starts_with(data, b'PK\x03\x04') or core.starts_with(data, b'PK\x05\x06'):
        return 'zip'
    if core.starts_with(data, b'%PDF'):
        return 'pdf'
    if core.starts_with(data, b'\x89PNG') or core.starts_with(data, b'\xff\xd8\xff') or core.starts_with(data, b'GIF8'):
        return 'image'
    if data[0] == 0x30 and len(data) > 1 and data[1] in (0x80, 0x82, 0x83) and lname.endswith('.p7m'):
        return 'p7m'
    head = core.latin1(data, 0, min(len(data), 8192))
    if _EMLX_HEAD.match(head) or lname.endswith('.emlx'):
        return 'emlx'
    if containers.looks_like_mbox(data):
        return 'mbox'
    block = re.split(r'\r?\n\r?\n', head)[0]
    known = len(_KNOWN.findall(block))
    if known >= 2:
        return 'eml'
    if re.search(r'\.(eml|mbox|mbx|msg)\Z', lname) and known >= 1:
        return 'eml'
    return 'unknown'


KIND_LABEL = {
    'eml': 'Email file', 'mbox': 'Mailbox', 'emlx': 'Apple Mail message', 'msg': 'Outlook message', 'tnef': 'Outlook winmail.dat',
    'zip': 'Zip of mail', 'pst': 'Outlook data file', 'pdf': 'PDF', 'image': 'Picture', 'p7m': 'Encrypted message',
    'unknown': 'Not mail', 'empty': 'Empty file',
}


def is_takeout(m):
    return bool(m.thread_id or (m.labels and any(h.lname == 'x-gmail-labels' for h in m.headers)))


def is_thunderbird(m):
    return any(h.lname == 'x-mozilla-status' for h in m.headers)


def mailbox_label(messages):
    if any(is_takeout(m) for m in messages):
        return 'Google Takeout mailbox'
    if any(is_thunderbird(m) for m in messages):
        return 'Thunderbird mailbox'
    return 'Mailbox'


def made_by(msg):
    m = msg.mailer or ''
    if msg.format in ('msg', 'tnef') or re.search('outlook', m, re.I | re.A):
        return 'Outlook'
    if re.search('thunderbird', m, re.I | re.A):
        return 'Thunderbird'
    if re.search('apple mail|iphone mail', m, re.I | re.A) or msg.format == 'emlx':
        return 'Apple Mail'
    if msg.thread_id:
        return 'Gmail'
    return re.split('[' + WS + '(/]', m)[0] if m else ''


class FileResult:
    """What one file turned out to be. children holds the files found inside a zip."""

    def __init__(self, name, size, kind):
        self.name, self.size, self.kind = name, size, kind
        self.label = KIND_LABEL.get(kind, kind)
        self.notes, self.error, self.children = [], None, []
        self.count = self.deleted = 0
        self.made_by = ''


_OLM_PARTS = rx(r'(Accounts|Local)/' + core.DOT + r'*\.xml\Z', re.I)
_MAIL_PARTS = rx(r'\.(eml|mbox|msg)\Z|/mbox\Z', re.I)
_JUNK = re.compile(r'(^|/)(__MACOSX|\.DS_Store)')
_MBOX_FOLDER = rx(r'([^/]+)\.mbox/mbox\Z', re.I)


def read_file(name, data):
    """Read one file held in memory. Returns (FileResult, messages)."""
    data = bytes(data)
    kind = sniff(name, data)
    f = FileResult(name, len(data), kind)
    messages = []
    try:
        if kind == 'eml':
            messages = [mime.message_from_mime(data, {'format': 'eml'})]
            f.label = 'Email file (.eml)'
        elif kind == 'mbox':
            messages = containers.read_mbox(data, name)
            f.label = mailbox_label(messages)
        elif kind == 'emlx':
            messages = [containers.read_emlx(data, name)]
            f.label = 'Apple Mail message (.emlx)'
        elif kind == 'msg':
            messages = [outlook.read_msg(data)]
            f.label = 'Outlook message (.msg)'
        elif kind == 'tnef':
            msg = outlook.tnef_to_message(outlook.read_tnef(data))
            for a in msg.attachments:
                a.from_tnef = True
            mime.add_note(msg, 'tnef-opened')
            messages = [msg]
            f.label = 'Outlook winmail.dat (TNEF)'
        elif kind == 'zip':
            messages = _read_zip(f, name, data)
        else:
            f.error = file_error(kind)
    except outlook.FormatError as e:
        f.error = file_error('unknown' if e.code == 'not-cfb' else e.code, e.detail)
    finish_file(f, messages, name)
    return f, messages


def zip_entries_to_read(f, name, entries, err):
    """The model's decision about a zip from its directory: sets f.error, or labels it and
    returns the entries to read, in order. Shared by the in-memory and on-disk readers."""
    if err:
        f.error = file_error('damaged-zip')
    elif any(e.name == '[Content_Types].xml' for e in entries):
        f.error = file_error('office')
    elif (any(re.search(r'\.olm\Z', name, re.I | re.A) or _OLM_PARTS.match(e.name) for e in entries)
          and not any(_MAIL_PARTS.search(e.name) for e in entries)):
        f.error = file_error('olm')
    else:
        f.label = 'Zip of mail'
        return [e for e in entries if not (e.dir or _JUNK.search(e.name))]
    return []


def zip_folder(entry_name):
    """An Apple Mail export zipped as Folder.mbox/mbox: the folder's name, kept as a label."""
    m = _MBOX_FOLDER.search(entry_name)
    return m.group(1) if m else None


def label_with(messages, folder):
    if folder:
        for m in messages:
            if not m.labels:
                m.labels = [folder]
    return messages


def zip_inner(f, entry, inner, messages):
    """What one entry adds to the zip: its file (unless it was not mail at all) and its messages."""
    label_with(messages, zip_folder(entry.name))
    # Pictures, PDFs and documents beside the mail (a keepsake's attachments, say) are not mail and not a problem.
    if inner.kind in ('unknown', 'empty', 'pdf', 'image') or (inner.error and inner.error['code'] in ('office', 'not-msg')):
        return []
    f.children.append(inner)
    return messages


def _read_zip(f, name, data):
    entries, err = containers.list_zip(data)
    messages = []
    for e in zip_entries_to_read(f, name, entries, err):
        if e.encrypted:
            f.notes.append(core.Note('locked-zip'))
            continue
        try:
            inner_data = containers.zip_entry_data(data, e)
        except containers.ZipError:
            f.notes.append(core.Note('locked-zip'))
            continue
        messages += zip_inner(f, e, *read_file(name + '/' + e.name, inner_data))
    return messages


def finish_file(f, messages, name):
    for i, m in enumerate(messages):
        if not m.source:
            m.source = {'file': name, 'index': i}
        else:
            m.source['file'] = m.source.get('file') or name
    f.count = len(messages)
    f.deleted = sum(1 for m in messages if m.flags.get('deleted'))
    makers = Counter(b for b in map(made_by, messages) if b)
    f.made_by = makers.most_common(1)[0][0] if makers else ''


def visible_attachments(msg):
    """Attachments a person would call files: not signatures, not pictures already shown in the text."""
    return [a for a in msg.attachments
            if not a.hidden and not (a.inline and a.cid and msg.html and ('cid:' + a.cid) in msg.html)]


def attachment_sha(a):
    if a._sha is None:
        a._sha = core.sha256(a.data)
    return a._sha


def message_key(msg):
    if msg.message_id:
        return msg.message_id.lower()
    basis = '|'.join([(msg.from_ and msg.from_.address) or '', '' if msg.date_ms is None else str(msg.date_ms),
                      msg.subject, core.js_slice(msg.text or '', 0, 500)])
    return 'sha:' + core.sha256(core.utf8_bytes(basis))[:32]


def display_date(msg):
    return None if msg.date_ms is None else hd.local_parts(msg.date_ms, msg.date_offset)


def summarise(msg):
    lp = display_date(msg)
    return {
        'key': message_key(msg),
        'subject': msg.subject,
        'from': hd.format_address(msg.from_),
        'fromName': (msg.from_.name or msg.from_.address) if msg.from_ else '',
        'fromAddress': msg.from_.address if msg.from_ else '',
        'to': [hd.format_address(a) for a in msg.to],
        'cc': [hd.format_address(a) for a in msg.cc],
        'date': None if msg.date_ms is None else core.iso_utc(msg.date_ms),
        'localDate': lp['date'] + ' ' + lp['time'] + ' ' + lp['zone'] if lp else '',
        'attachments': [{'name': a.name, 'size': a.size, 'type': a.type, 'sha256': attachment_sha(a)}
                        for a in visible_attachments(msg)],
        'labels': list(msg.labels),
        'notes': [n.code for n in msg.notes],
        'format': msg.format,
        'textLength': core.js_len(msg.text or ''),
        'textSha': core.sha256(core.utf8_bytes(msg.text or '')),
    }


def fingerprint(msg):
    """Sender, minute and subject, for finding a copy that has no Message-ID."""
    if msg.date_ms is None or not msg.subject:
        return ''
    return (((msg.from_ and msg.from_.address) or '').lower() + '|' + str(math.floor(msg.date_ms / 60000)) + '|'
            + core.squash(msg.subject).lower())


def group_keys_from(entries):
    """entries: [(message key, fingerprint, has a Message-ID)]. One group key each."""
    by_print = {}
    keys = [e[0] for e in entries]
    for k, fp, has_id in entries:
        if fp and has_id and fp not in by_print:
            by_print[fp] = k
    for i, (k, fp, has_id) in enumerate(entries):
        if has_id:
            continue
        if fp and fp in by_print:
            keys[i] = by_print[fp]
        elif fp:
            by_print[fp] = keys[i]
    return keys


def group_keys(messages):
    """The same message found in several files. Messages with a Message-ID group
    by it; one without joins a group with the same sender, minute and subject."""
    return group_keys_from([(message_key(m), fingerprint(m), bool(m.message_id)) for m in messages])


def find_duplicates(messages):
    groups = {}
    for i, k in enumerate(group_keys(messages)):
        groups.setdefault(k, []).append(i)
    return groups
