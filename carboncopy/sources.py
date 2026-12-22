"""Finding mail files on disk and reading them a piece at a time.

A .mbox file is read from disk in chunks: MboxScanner finds where each message
starts, then each message is read by its byte range, so a mailbox far larger
than memory can be listed, checked, archived or merged. A zip is read from its
central directory: small entries are read whole, as the browser app does, and a
big mailbox inside it (a Google Takeout download, say) is streamed in the same
way, straight from the zip if it was stored, or unpacked a chunk at a time into
a temporary file (in TMPDIR) if it was compressed. Other files are small enough
to read whole.
"""

import bisect
import io
import os
import re
import shutil
import sys
import tempfile
import time
import weakref
import zlib

from . import containers, core, files, folders as folders_
from .files import FileResult

CHUNK_SIZE = 8 * 1024 * 1024
BIG_ENTRY = 64 * 1024 * 1024  # zip entries at least this size are streamed rather than read whole
JUNK_NAMES = {'Info.plist', 'table_of_contents', '.DS_Store', 'Thumbs.db', 'desktop.ini'}
NOT_MAIL = {'unknown', 'empty', 'pdf', 'image'}
_FOLDER = re.compile(r'([^/]+)\.mbox/mbox\Z', re.I)
_TAIL = 65557 + 20 + 56  # the end of a zip: its end record, the ZIP64 locator and the ZIP64 record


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


class Progress:
    """A line on stderr, rewritten every few seconds, for files that take a while.
    Silent when stderr is not a terminal (a script, a log, a pipe)."""

    def __init__(self, stream=None, every=3.0):
        self.stream = sys.stderr if stream is None else stream
        self.on = bool(getattr(self.stream, 'isatty', None) and self.stream.isatty())
        self.every, self.last, self.width = every, time.monotonic(), 0

    def update(self, text):
        """text is a function, so nothing is worked out unless the line is due."""
        if not self.on or time.monotonic() - self.last < self.every:
            return
        self.last = time.monotonic()
        line = text()[:100]
        self.stream.write('\r' + line.ljust(self.width))
        self.stream.flush()
        self.width = len(line)

    def clear(self):
        if self.on and self.width:
            self.stream.write('\r' + ' ' * self.width + '\r')
            self.stream.flush()
            self.width = 0


QUIET = Progress(stream=io.StringIO())  # the default: no progress at all


class Window:
    """A stretch of a file on disk: a whole file, a stored entry inside a zip, or an unpacked one."""
    __slots__ = ('path', 'base', 'size')

    def __init__(self, path, base, size):
        self.path, self.base, self.size = path, base, size

    def read(self, fh, start, end):
        start, end = max(0, min(start, self.size)), max(0, min(end, self.size))
        fh.seek(self.base + start)
        return fh.read(end - start)


class Part:
    """Where a run of a file's messages comes from, so any of them can be read again."""
    __slots__ = ('first', 'kind', 'name', 'window', 'ranges', 'entry', 'folder', 'count')

    def __init__(self, first, kind, name, window=None, ranges=None, entry=None, folder=None, count=0):
        self.first, self.kind, self.name, self.window, self.ranges = first, kind, name, window, ranges
        self.entry, self.folder, self.count = entry, folder, count


class MailFile:
    """One file on disk. read() gives (index, message) pairs; afterwards .result says
    what the file was. load(index) reads that message again, for a second pass (with
    keep=True, so that anything unpacked from a zip is kept until close())."""

    _cache = []  # a few recently read small files and zip entries: [(key, messages)]

    def __init__(self, path, name, explicit=True, progress=None, keep=False):
        self.path, self.name, self.explicit = path, name, explicit
        self.progress, self.keep = progress or QUIET, keep
        self.result = self.kind = self.ranges = None
        self.size = self.max_read = 0
        self.problems = []  # plain-English sentences about what could not be read
        self.parts, self.streamed = [], []  # streamed: the names of mailboxes read a piece at a time
        self._next = 0
        self._tmp = None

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
        whole = Window(self.path, 0, self.size)
        try:
            if kind == 'mbox':
                self.result = yield from self._mailbox(whole, self.name, _folder_of(self.name))
                self.ranges = self.parts[0].ranges
                return
            if kind == 'zip':
                self.result = yield from self._zip(whole, self.name)
                return
            with open(self.path, 'rb') as fh:
                data = self._read(fh, self.size + 1)
            self.result, messages = files.read_file(self.name, data)
        except OSError as e:
            self.result = _unreadable(self.name, 'read', 'This file could not be read from your computer (%s).' % (e.strerror or e))
            return
        except Exception as e:  # noqa: BLE001  a file the model cannot cope with must not stop the rest
            self.result = _unreadable(self.name, 'crash', 'Something in this file stopped it being read (%s).' % e)
            return
        messages = files.label_with(messages, _folder_of(self.name))
        yield from self._keep_part('file', self.name, messages)

    def _keep_part(self, kind, name, messages, entry=None):
        part = Part(self._next, kind, name, entry=entry, count=len(messages))
        self.parts.append(part)
        self._next += len(messages)
        _remember(self._key(part), messages)
        for k, m in enumerate(messages):
            yield part.first + k, m

    # --- mailboxes, bare or in a zip ---------------------------------------

    def _scan(self, window, name):
        sc = containers.MboxScanner()
        with open(window.path, 'rb') as fh:
            fh.seek(window.base)
            done = 0
            while done < window.size:
                chunk = self._read(fh, min(CHUNK_SIZE, window.size - done))
                if not chunk:
                    break
                sc.push(chunk, done)
                done += len(chunk)
                self.progress.update(lambda: 'Looking through %s: %s of %s' % (_short(name), _size(done), _size(window.size)))
        return sc

    def _mailbox(self, window, name, folder, scanner=None):
        """Every message of a mailbox, a piece at a time. Returns its FileResult."""
        ranges = (scanner or self._scan(window, name)).finish()
        part = Part(self._next, 'mbox', name, window, ranges, folder=folder, count=len(ranges))
        self.parts.append(part)
        self._next += len(ranges)
        self.streamed.append(name)
        f = FileResult(name, window.size, 'mbox')
        takeout = thunderbird = False
        made = {}
        with open(window.path, 'rb') as fh:
            for i in range(len(ranges)):
                try:
                    m = self._mbox_message(fh, part, i)
                except Exception as e:  # noqa: BLE001
                    self.problems.append('Message %d%s could not be read (%s).' % (i + 1, '' if name == self.name else ' of ' + name, e))
                    continue
                f.count += 1
                f.deleted += bool(m.flags.get('deleted'))
                takeout = takeout or files.is_takeout(m)
                thunderbird = thunderbird or files.is_thunderbird(m)
                b = files.made_by(m)
                if b:
                    made[b] = made.get(b, 0) + 1
                self.progress.update(lambda: 'Reading %s: %s so far' % (_short(name), _messages(f.count)))
                yield part.first + i, m
        f.label = 'Google Takeout mailbox' if takeout else 'Thunderbird mailbox' if thunderbird else 'Mailbox'
        f.made_by = max(made, key=lambda k: made[k]) if made else ''
        self.progress.clear()
        return f

    def _mbox_message(self, fh, part, i):
        r0, r1 = part.ranges[i]
        m = containers.mbox_message(self._read_window(fh, part.window, r0, r1), r1 == part.window.size, part.name, i, r0)
        return files.label_with([m], part.folder)[0]

    def _read_window(self, fh, window, start, end):
        data = window.read(fh, start, end)
        self.max_read = max(self.max_read, len(data))
        return data

    # --- zips, from their directory -----------------------------------------

    def _zip(self, window, name):
        """The model's reading of a zip, without loading it: its directory, then each entry."""
        f = FileResult(name, window.size, 'zip')
        made = {}

        def tally(m):
            f.count += 1
            f.deleted += bool(m.flags.get('deleted'))
            b = files.made_by(m)
            if b:
                made[b] = made.get(b, 0) + 1

        with open(window.path, 'rb') as fh:
            entries, err = self._directory(fh, window)
            wanted = files.zip_entries_to_read(f, name, entries, err)
        for e in wanted:
            inner_name = name + '/' + e.name
            if e.encrypted:
                f.notes.append(core.Note('locked-zip'))
                continue
            if max(e.csize, e.usize) >= BIG_ENTRY:
                yield from _through(self._big_entry(f, window, e, inner_name), tally)
                continue
            try:
                with open(window.path, 'rb') as fh:
                    data = self._entry_data(fh, window, e)
            except containers.ZipError:
                f.notes.append(core.Note('locked-zip'))
                continue
            messages = files.zip_inner(f, e, *files.read_file(inner_name, data))
            yield from _through(self._keep_part('entry', inner_name, messages, (window, e)), tally)
        f.made_by = max(made, key=lambda k: made[k]) if made else ''
        return f

    def _directory(self, fh, window):
        """(entries, error), as list_zip gives them, from the end of the file and its directory alone."""
        tail_start = max(0, window.size - _TAIL)
        info = containers.zip_end_info(self._read_window(fh, window, tail_start, window.size), tail_start)
        if not info['error'] and 'zip64At' in info:
            info = containers.zip64_end_info(self._read_window(fh, window, info['zip64At'], info['zip64At'] + 56))
        if info['error']:
            return [], 'no-directory'
        # The directory, plus a little past its stated size, since reading the whole file would not stop there.
        at = info['cdOffset']
        cd = self._read_window(fh, window, at, at + min(info['cdSize'], 256 * 1024 * 1024) + _TAIL)
        entries = containers.central_directory(cd, 0, info['count'])
        return entries, None

    def _entry_data(self, fh, window, e):
        """zip_entry_data, reading only the entry."""
        head = self._read_window(fh, window, e.offset, e.offset + 30)
        if core.u32(head, 0) != 0x04034B50:
            raise containers.ZipError('damaged-zip')
        start = e.offset + 30 + core.u16(head, 26) + core.u16(head, 28)
        chunk = self._read_window(fh, window, start, start + e.csize)
        if e.method == 0:
            return chunk
        if e.method == 8:
            return containers.inflate_raw(chunk)
        raise containers.ZipError('zip-method')

    def _big_entry(self, f, window, e, inner_name):
        """A big entry: a mailbox is streamed (and a zip read from its directory); anything else is read whole."""
        with open(window.path, 'rb') as fh:
            start = containers.local_data_start(self._read_window(fh, window, e.offset, e.offset + 30), e.offset)
        if start < 0 or e.method not in (0, 8):
            f.notes.append(core.Note('locked-zip'))
            return
        scanner = None
        if e.method == 0:
            inner = Window(window.path, window.base + start, max(0, min(e.csize, window.size - start)))
        else:
            unpacked = self._unpack(window, start, e, inner_name)
            if unpacked is None:
                f.notes.append(core.Note('locked-zip'))
                return
            if unpacked is False:
                return
            inner, scanner = unpacked
        with open(inner.path, 'rb') as fh:
            kind = files.sniff(inner_name, self._read_window(fh, inner, 0, 8192))
        if kind == 'mbox':
            child = yield from self._mailbox(inner, inner_name, files.zip_folder(e.name), scanner)
            files.zip_inner(f, e, child, [])
        elif kind == 'zip':
            child = yield from self._zip(inner, inner_name)
            files.zip_inner(f, e, child, [])
        else:
            with open(inner.path, 'rb') as fh:
                data = self._read_window(fh, inner, 0, inner.size)
            messages = files.zip_inner(f, e, *files.read_file(inner_name, data))
            yield from self._keep_part('whole', inner_name, messages, (inner, e))
        if not self.keep and inner.path != window.path:
            os.unlink(inner.path)
            self._tidy()

    def _unpack(self, window, start, e, inner_name):
        """Inflate a compressed entry into a temporary file a chunk at a time, looking for
        message boundaries on the way. Returns (Window, scanner), None if the data is
        damaged, or False if there is no room for it."""
        if self._tmp is None:
            self._tmp = tempfile.mkdtemp(prefix='carboncopy-')
            weakref.finalize(self, shutil.rmtree, self._tmp, True)
        free = shutil.disk_usage(self._tmp).free
        if e.usize > free:
            self.problems.append('%s needs %s of free space to be unpacked, but the temporary folder (%s) has %s. Set TMPDIR '
                                 'to a folder on a bigger disk and try again.' % (inner_name, _size(e.usize), self._tmp, _size(free)))
            self._tidy()
            return False
        fd, path = tempfile.mkstemp(dir=self._tmp, suffix='.part')
        d, sc, left = zlib.decompressobj(-15), containers.MboxScanner(), min(e.csize, window.size - start)
        written = 0
        try:
            with open(window.path, 'rb') as src, os.fdopen(fd, 'wb') as out:
                src.seek(window.base + start)

                def emit(piece):
                    nonlocal written
                    if piece:
                        sc.push(piece, written)
                        out.write(piece)
                        written += len(piece)

                while not d.eof:
                    if d.unconsumed_tail:
                        data = d.unconsumed_tail
                    else:
                        data = self._read(src, min(CHUNK_SIZE, left)) if left > 0 else b''
                        if not data:
                            break
                        left -= len(data)
                    emit(d.decompress(data, CHUNK_SIZE))  # never more than a chunk at a time
                    self.progress.update(lambda: 'Unpacking %s: %s of %s' % (_short(inner_name), _size(written), _size(e.usize)))
                if not d.eof:
                    emit(d.flush())
            ok = d.eof
        except zlib.error:
            ok = False
        self.progress.clear()
        if not ok:
            os.unlink(path)
            self._tidy()
            return None
        return Window(path, 0, written), sc

    # --- a second look ----------------------------------------------------------

    def _key(self, part):
        return (self.path, part.name, part.first)

    def load(self, index):
        """Message number index, read again from disk."""
        part = self.parts[bisect.bisect_right([p.first for p in self.parts], index) - 1]
        if part.kind == 'mbox':
            with open(part.window.path, 'rb') as fh:
                return self._mbox_message(fh, part, index - part.first)
        for key, messages in MailFile._cache:
            if key == self._key(part):
                return messages[index - part.first]
        if part.kind == 'file':
            with open(self.path, 'rb') as fh:
                messages = files.read_file(self.name, fh.read())[1]
            messages = files.label_with(messages, _folder_of(self.name))
        else:
            window, e = part.entry
            with open(window.path, 'rb') as fh:  # an entry, or (whole) a big one where it was unpacked
                data = self._entry_data(fh, window, e) if part.kind == 'entry' else self._read_window(fh, window, 0, window.size)
            messages = files.label_with(files.read_file(part.name, data)[1], files.zip_folder(e.name))
        _remember(self._key(part), messages)
        return messages[index - part.first]

    def _tidy(self):
        """Remove the temporary folder once nothing is left in it."""
        try:
            os.rmdir(self._tmp)
            self._tmp = None
        except OSError:
            pass

    def close(self):
        """Remove anything unpacked into the temporary folder."""
        if self._tmp:
            shutil.rmtree(self._tmp, True)
            self._tmp = None

    @property
    def is_mail(self):
        """False for files a folder walk should pass over quietly: not mail, or an Office document (as zip_inner
        passes over them inside a zip)."""
        r = self.result
        return not (r.kind in NOT_MAIL or (r.error and r.error['code'] in ('office', 'not-msg')))


def _through(gen, seen):
    """yield from gen, showing each message to seen on the way; returns what gen returns."""
    while True:
        try:
            item = next(gen)
        except StopIteration as stop:
            return stop.value
        seen(item[1])
        yield item


def _remember(key, messages):
    MailFile._cache = [c for c in MailFile._cache if c[0] != key][-3:] + [(key, messages)]


def _folder_of(name):
    m = _FOLDER.search(name)
    return m.group(1) if m else None


def _messages(n):
    return '{:,} message{}'.format(n, '' if n == 1 else 's')


def _short(name):
    return name if len(name) <= 48 else '\u2026' + name[-47:]


def _size(n):
    from .export import human_size
    return human_size(n)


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
                 'attachments', 'source', 'to', 'cc', 'labels', 'notes', 'snippet', 'group', 'folders')
    html = ''
    _shared = {}

    def __init__(self, msg, where, source, detail=False, folders=None):
        share = Light._shared.setdefault
        self.where, self.source = where, source
        # the folders it was filed in; a message attached to another goes with that one
        names = tuple(folders_.folder_names(msg)) if folders is None else folders
        self.folders = share(('folders',) + names, names)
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
    """Everything read from the sources, lightly: the files, and a Light per message.
    Use it in a with block, so that anything unpacked from a zip is removed afterwards;
    keep=True holds on to it until then, for commands that read messages a second time."""

    def __init__(self, found, on_file=None, on_message=None, lights=True, inside=False, detail=False, keep=False, progress=None):
        self.files, self.lights = [], []
        self.detail = detail
        sources = {}  # one source record per file name: the index and CSV need only the name
        try:
            for n, item in enumerate(found):
                mf = MailFile(item.path, item.name, item.explicit, progress, keep)
                self.files.append(mf)
                for i, m in mf.read():
                    if lights:
                        name = (m.source or {}).get('file') or item.name
                        source = sources.setdefault(name, {'file': name})
                        self.lights.append(Light(m, (n, i), source, detail))
                        if inside:
                            self._inside(m, (n, i), source, self.lights[-1].folders)
                    if on_message:
                        on_message(mf, m)
                if on_file:
                    on_file(mf)
        except BaseException:
            self.close()
            raise
        finally:
            Light._shared = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        for mf in self.files:
            mf.close()

    def _inside(self, msg, where, source, folders, depth=0):
        """Messages attached to messages (a forwarded invoice, say), each as a message in its own right,
        filed where the message they came with was."""
        for k, a in enumerate(files.visible_attachments(msg)):
            if a.nested is not None and depth < 24:
                self.lights.append(Light(a.nested, where + (k,), source, self.detail, folders))
                self._inside(a.nested, where + (k,), source, folders, depth + 1)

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
