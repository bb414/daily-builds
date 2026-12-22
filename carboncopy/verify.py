"""Checking a keepsake against its fingerprints (checksums.sha256): an archive folder made by the
archive command, a keepsake from the browser app unzipped, or the app's zip itself, in one part or
several given together. Every file is read a piece at a time, so its size does not matter."""

import hashlib
import os
import unicodedata
import zlib

from . import containers, core, export

CHUNK = 1024 * 1024
_TAIL = 65557 + 20 + 56  # the end of a zip: its end record, the ZIP64 locator and the ZIP64 record
UNREADABLE = 'unreadable'


def quiet(path):
    """Files a computer adds by itself (.DS_Store, Finder's __MACOSX copies): not reported as added."""
    return any(part.startswith('.') or part == '__MACOSX' or part in ('Thumbs.db', 'desktop.ini') for part in path.split('/'))


class Keepsake:
    """One keepsake: what to call it, what it was found in, its checksums file's text (or None) and its files,
    {path relative to the keepsake's own folder: [ways to read it]} (a path can turn up in two zip parts)."""

    def __init__(self, name, found_in):
        self.name, self.found_in = name, found_in
        self.sums, self.files, self.sizes = None, {}, {}
        self.mixed = False  # two different checksums files: two keepsakes of the same name given together

    def add(self, path, reader, size):
        path = same_name(path)
        self.files.setdefault(path, []).append(reader)
        self.sizes[path] = size


def same_name(path):
    """A path in one Unicode form, so that a name a Mac disk keeps decomposed ("e" and an accent) is the one listed."""
    return unicodedata.normalize('NFC', path)


# ---------------------------------------------------------------------------
# reading a piece at a time

def file_chunks(path):
    with open(path, 'rb') as fh:
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                return
            yield chunk


def zip_directory(path):
    """A zip's entries, read from its end and its directory alone. Returns (entries, error)."""
    size = os.path.getsize(path)
    with open(path, 'rb') as fh:
        tail_start = max(0, size - _TAIL)
        fh.seek(tail_start)
        info = containers.zip_end_info(fh.read(), tail_start)
        if not info['error'] and 'zip64At' in info:
            fh.seek(info['zip64At'])
            info = containers.zip64_end_info(fh.read(56))
        if info['error']:
            return [], 'This is not a zip that can be read: its list of contents is missing.'
        fh.seek(info['cdOffset'])
        cd = fh.read(info['cdSize'])
    return containers.central_directory(cd, 0, info['count']), None


def entry_chunks(path, e):
    """An entry's contents, uncompressed a piece at a time. Raises ValueError if it cannot be read."""
    if e.encrypted:
        raise ValueError('it is locked with a password')
    if e.method not in (0, 8):
        raise ValueError('it is packed in a way this cannot unpack')
    with open(path, 'rb') as fh:
        fh.seek(e.offset)
        start = containers.local_data_start(fh.read(30), e.offset)
        if start < 0:
            raise ValueError('the zip is damaged there')
        fh.seek(start)
        left = e.csize
        unzip = zlib.decompressobj(-15) if e.method == 8 else None
        while left > 0:
            chunk = fh.read(min(CHUNK, left))
            if not chunk:
                raise ValueError('the zip ends part-way through it')
            left -= len(chunk)
            if unzip is None:
                yield chunk
                continue
            try:
                while chunk:  # never more than CHUNK unpacked at once, however well it was packed
                    out = unzip.decompress(chunk, CHUNK)
                    chunk = unzip.unconsumed_tail
                    if out:
                        yield out
            except zlib.error:
                raise ValueError('the zip is damaged there') from None
        if unzip is not None:
            rest = unzip.flush()
            if rest:
                yield rest


def sha256_of(chunks, on_bytes=None):
    h = hashlib.sha256()
    for chunk in chunks:
        h.update(chunk)
        if on_bytes:
            on_bytes(len(chunk))
    return h.hexdigest()


# ---------------------------------------------------------------------------
# finding keepsakes

def from_folder(folder, name):
    k = Keepsake(name, [name])
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for n in sorted(names):
            full = os.path.join(root, n)
            rel = os.path.relpath(full, folder).replace(os.sep, '/')
            if rel == export.CHECKSUMS:
                with open(full, 'rb') as fh:
                    k.sums = fh.read()
            else:
                try:
                    size = os.path.getsize(full)
                except OSError:  # a link to nothing: it shows as unreadable if it is listed
                    size = 0
                k.add(rel, (lambda p=full: file_chunks(p)), size)
    return k


def from_folders(path):
    """A folder holding checksums.sha256 is one keepsake; otherwise each folder just inside it that holds one is."""
    path = os.path.normpath(path)
    if os.path.isfile(os.path.join(path, export.CHECKSUMS)):
        return [from_folder(path, path)]
    inside = sorted(d for d in os.listdir(path) if os.path.isfile(os.path.join(path, d, export.CHECKSUMS)))
    if inside:
        return [from_folder(os.path.join(path, d), os.path.join(path, d)) for d in inside]
    return [Keepsake(path, [path])]


def from_zips(paths):
    """Zips given together, perhaps the parts of one keepsake: entries grouped by the folder they are in, as the
    app groups them. Returns (keepsakes, problems)."""
    groups, problems = {}, []
    for path in paths:
        label = os.path.basename(path)
        entries, error = zip_directory(path)
        if error:
            problems.append('%s: %s' % (label, error))
            continue
        for e in entries:
            if e.dir:
                continue
            slash = e.name.find('/')
            root = e.name[:slash + 1] if slash > 0 else ''
            if root == '__MACOSX/':
                continue
            k = groups.get(root)
            if k is None:
                k = groups[root] = Keepsake(root[:-1] if root else label, [])
            if label not in k.found_in:
                k.found_in.append(label)
            rel = e.name[len(root):]
            if rel == export.CHECKSUMS:
                try:
                    sums = b''.join(entry_chunks(path, e))
                except ValueError as why:
                    problems.append('%s: its checksums.sha256 could not be read: %s.' % (label, why))
                    continue
                k.mixed = k.mixed or (k.sums is not None and k.sums != sums)
                k.sums = sums
            else:
                k.add(rel, (lambda p=path, e=e: entry_chunks(p, e)), e.usize)
    return list(groups.values()), problems


# ---------------------------------------------------------------------------
# checking

def check(k, progress=None):
    """Compare a keepsake's files with its fingerprints. Returns compare_checksums' result with 'expected',
    'unreadable' ([(path, why)]) and 'twice' (paths found in two parts with different contents)."""
    expected = [dict(e, path=same_name(e['path'])) for e in export.parse_checksums(core.get_decoder('utf-8')(k.sums))]
    listed = {e['path'] for e in expected}
    total = sum(k.sizes[p] for p in k.files if p in listed) or 1
    done = [0]
    actual, unreadable, twice = {}, [], []

    def seen(n):
        done[0] += n
        if progress:
            progress.update(lambda: 'Checking %s: %s of %s' % (k.name, export.human_size(done[0]), export.human_size(total)))

    for path, readers in k.files.items():
        if path not in listed:
            if not quiet(path):
                actual[path] = ''  # reported as added; its contents do not matter
            continue
        hashes = set()
        for read in readers:
            try:
                hashes.add(sha256_of(read(), seen))
            except (OSError, ValueError) as e:
                unreadable.append((path, str(e)))
                hashes.add(UNREADABLE)
        if len(hashes) > 1 and UNREADABLE not in hashes:
            twice.append(path)
        actual[path] = hashes.pop() if len(hashes) == 1 else UNREADABLE
    res = export.compare_checksums(expected, actual)
    unread = {p for p, _ in unreadable}
    res['changed'] = [p for p in res['changed'] if p not in unread]
    res.update(expected=len(expected), unreadable=unreadable, twice=twice)
    return res


def passed(res):
    return bool(res['expected']) and not (res['changed'] or res['missing'] or res['unreadable'])
