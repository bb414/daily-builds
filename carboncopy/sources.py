"""Finding mail files on disk and reading them, a mailbox at a time.

A .mbox file is always read from disk in chunks: MboxScanner finds where each
message starts, then each message is read by its byte range, so a mailbox far
larger than memory can be listed, checked, archived or merged. Other files are
small enough to read whole, as the browser app does.
"""

import os
import re

from . import containers, core, files
from .files import FileResult

CHUNK_SIZE = 8 * 1024 * 1024
JUNK_NAMES = {'Info.plist', 'table_of_contents', '.DS_Store', 'Thumbs.db', 'desktop.ini'}
NOT_MAIL = {'unknown', 'empty', 'pdf', 'image'}
_FOLDER = re.compile(r'([^/]+)\.mbox/mbox\Z', re.I)


class Found:
    """A file to read: where it is, the name to show for it, and whether it was named outright."""

    def __init__(self, path, name, explicit):
        self.path, self.name, self.explicit = path, name, explicit


def find(paths, exclude=()):
    """Every file under the paths given, in a steady order. Raises FileNotFoundError for a missing path."""
    skip = {os.path.realpath(p) for p in exclude}
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append(Found(p, os.path.basename(p), True))
        elif os.path.isdir(p):
            if os.path.realpath(p) in skip:
                continue
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__MACOSX'
                                 and os.path.realpath(os.path.join(root, d)) not in skip)
                for n in sorted(names):
                    if n.startswith('.') or n in JUNK_NAMES:
                        continue
                    full = os.path.join(root, n)
                    out.append(Found(full, os.path.relpath(full, p).replace(os.sep, '/'), False))
        else:
            raise FileNotFoundError(p)
    return out


class MailFile:
    """One file on disk. read() gives (index, message) pairs; afterwards .result says
    what the file was. load(index) reads that message again, for a second pass."""

    _cache = []  # a few recently read small files: [(path, messages)]

    def __init__(self, path, name, explicit=True):
        self.path, self.name, self.explicit = path, name, explicit
        self.result = self.kind = None
        self.ranges = None
        self.size = 0
        self.problems = []  # plain-English sentences about messages that could not be read
        self.max_read = 0

    def _read(self, fh, n):
        self.max_read = max(self.max_read, n)
        return fh.read(n)

    def read(self):
        try:
            self.size = os.path.getsize(self.path)
            with open(self.path, 'rb') as fh:
                head = self._read(fh, 8192)
            kind = self.kind = files.sniff(self.name, head)
        except OSError as e:
            self.result = _unreadable(self.name, 'read', 'This file could not be read from your computer (%s).' % (e.strerror or e))
            return
        if kind == 'mbox':
            yield from self._read_mbox()
            return
        try:
            with open(self.path, 'rb') as fh:
                data = self._read(fh, self.size + 1)
            self.result, messages = files.read_file(self.name, data)
        except OSError as e:
            self.result = _unreadable(self.name, 'read', 'This file could not be read from your computer (%s).' % (e.strerror or e))
            return
        except Exception as e:  # noqa: BLE001  a file the model cannot cope with must not stop the rest
            self.result = _unreadable(self.name, 'crash', 'Something in this file stopped it being read (%s).' % e)
            return
        yield from enumerate(self._remember(messages))

    def _read_mbox(self):
        sc = containers.MboxScanner()
        with open(self.path, 'rb') as fh:
            base = 0
            while True:
                chunk = self._read(fh, CHUNK_SIZE)
                if not chunk:
                    break
                sc.push(chunk, base)
                base += len(chunk)
        self.ranges = sc.finish()
        f = FileResult(self.name, self.size, 'mbox')
        takeout = thunderbird = False
        made = {}
        with open(self.path, 'rb') as fh:
            for i in range(len(self.ranges)):
                try:
                    m = self._mbox_message(fh, i)
                except Exception as e:  # noqa: BLE001
                    self.problems.append('Message %d could not be read (%s).' % (i + 1, e))
                    continue
                f.count += 1
                f.deleted += bool(m.flags.get('deleted'))
                takeout = takeout or files.is_takeout(m)
                thunderbird = thunderbird or files.is_thunderbird(m)
                b = files.made_by(m)
                if b:
                    made[b] = made.get(b, 0) + 1
                yield i, self._label(m)
        f.label = 'Google Takeout mailbox' if takeout else 'Thunderbird mailbox' if thunderbird else 'Mailbox'
        f.made_by = max(made, key=lambda k: made[k]) if made else ''
        self.result = f

    def _mbox_message(self, fh, i):
        r0, r1 = self.ranges[i]
        fh.seek(r0)
        return containers.mbox_message(self._read(fh, r1 - r0), r1 == self.size, self.name, i, r0)

    def _label(self, m):
        folder = _FOLDER.search(self.name)
        if folder and not m.labels:
            m.labels = [folder.group(1)]
        return m

    def _remember(self, messages):
        messages = [self._label(m) for m in messages]
        MailFile._cache = [c for c in MailFile._cache if c[0] != self.path][-3:] + [(self.path, messages)]
        return messages

    def load(self, index):
        """Message number index, read again from disk."""
        if self.ranges is not None:
            with open(self.path, 'rb') as fh:
                return self._label(self._mbox_message(fh, index))
        for path, messages in MailFile._cache:
            if path == self.path:
                return messages[index]
        with open(self.path, 'rb') as fh:
            _, messages = files.read_file(self.name, fh.read())
        return self._remember(messages)[index]

    @property
    def is_mail(self):
        """False for files a folder walk should pass over quietly: not mail, or an Office zip."""
        r = self.result
        return not (r.kind in NOT_MAIL or (r.error and r.error['code'] == 'office'))


def _unreadable(name, code, text):
    f = FileResult(name, 0, 'unknown')
    f.label = 'Could not be read'
    f.error = {'code': code, 'text': text}
    return f


class LightAttachment:
    """What is needed of an attachment once its bytes have gone: enough to plan, filter and list it."""
    __slots__ = ('name', 'type', 'size', 'nested', '_sha')
    hidden = inline = False
    cid = ''
    data = None

    def __init__(self, a):
        self.name, self.type, self.size, self.nested = a.name, a.type, a.size, bool(a.nested)
        self._sha = files.attachment_sha(a)


class Light:
    """A message without its bodies and attachment bytes, standing in for it in plans,
    file names and the CSV index; where says how to read it again. Kept small, as a
    mailbox can hold a million of them: recipients, labels, notes and the opening
    text are kept only with detail (for the archive's index)."""
    __slots__ = ('where', 'key', 'fp', 'has_id', 'subject', 'from_', 'date_ms', 'date_offset', 'message_id', 'deleted',
                 'attachments', 'source', 'to', 'cc', 'labels', 'notes', 'snippet', 'group')
    html = ''
    _shared = {}

    def __init__(self, msg, where, source, detail=False):
        share = Light._shared.setdefault
        self.where, self.source = where, source
        self.key, self.fp, self.has_id = files.message_key(msg), files.fingerprint(msg), bool(msg.message_id)
        self.subject, self.message_id, self.date_ms, self.date_offset = msg.subject, msg.message_id, msg.date_ms, msg.date_offset
        self.from_ = share(('from', msg.from_.name, msg.from_.address), msg.from_) if msg.from_ else None
        self.deleted = bool(msg.flags.get('deleted'))
        self.attachments = tuple(LightAttachment(a) for a in files.visible_attachments(msg))
        self.to = self.cc = self.labels = self.notes = ()
        self.snippet, self.group = '', None
        if detail:
            self.to, self.cc = tuple(msg.to), tuple(msg.cc)
            self.labels = tuple(share(('label', l), l) for l in msg.labels)
            self.notes = tuple(share(('note', n.code), n) for n in msg.notes)
            self.snippet = core.js_slice(core.squash(msg.text or ''), 0, 300)


class Library:
    """Everything read from the sources, lightly: the files, and a Light per message."""

    def __init__(self, found, on_file=None, on_message=None, lights=True, inside=False, detail=False):
        self.files, self.lights = [], []
        self.detail = detail
        for n, item in enumerate(found):
            mf = MailFile(item.path, item.name, item.explicit)
            source = {'file': item.name}  # one for the whole file: the index and CSV need only its name
            for i, m in mf.read():
                if lights:
                    self.lights.append(Light(m, (n, i), m.source if (m.source or {}).get('file') != item.name else source, detail))
                    if inside:
                        self._inside(m, (n, i), source)
                if on_message:
                    on_message(mf, m)
            self.files.append(mf)
            if on_file:
                on_file(mf)
        Light._shared = {}

    def _inside(self, msg, where, source, depth=0):
        """Messages attached to messages (a forwarded invoice, say), each as a message in its own right."""
        for k, a in enumerate(files.visible_attachments(msg)):
            if a.nested is not None and depth < 24:
                self.lights.append(Light(a.nested, where + (k,), source, self.detail))
                self._inside(a.nested, where + (k,), source, depth + 1)

    def load(self, light):
        n, i = light.where[:2]
        m = self.files[n].load(i)
        for k in light.where[2:]:
            m = files.visible_attachments(m)[k].nested
        return m

    def shown_files(self):
        """Files to report on: everything named outright, and mail found in folders."""
        return [f for f in self.files if f.explicit or f.is_mail]


def first_of_groups(lights, known=()):
    """The first copy of each distinct message, skipping any whose group is among the
    known entries [(key, fingerprint, has id, group key)] from an earlier run."""
    known = list(known)
    keys = files.group_keys_from([(k, fp, has_id) for k, fp, has_id, _ in known]
                                 + [(l.key, l.fp, l.has_id) for l in lights])
    taken = set(keys[:len(known)]) | {g for _, _, _, g in known}
    out = []
    for light, k in zip(lights, keys[len(known):]):
        light.group = k
        if k not in taken:
            taken.add(k)
            out.append(light)
    return out
