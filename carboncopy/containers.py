"""Mailboxes (mbox in its mboxo, mboxrd and Takeout forms), Apple .emlx, zips."""

import io
import re
import zipfile
import zlib

from . import core, mime
from .core import DOT, WS

S_, NS_ = '[' + WS + ']', '[^' + WS + ']'
FROM_LINE = re.compile(
    r'From ' + NS_ + r'+ +(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]* +)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
    r'[a-z]* +[0-9]{1,2} +[0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?(?: +[+-][0-9]{4}| +[A-Z]{2,5})? +[0-9]{4}')
LOOSE_FROM = re.compile(r'From ' + NS_ + '+' + DOT + '*[0-9]{4}' + S_ + r'*\Z')
_CANDIDATE = re.compile(rb'\nFrom ')


class MboxScanner:
    """Finds where each message starts. Fed one buffer, or the chunks of a very
    large file in order, so a 10 GB mailbox never has to sit in memory.

    The rule: a line starting "From " that follows a blank line (or opens the
    file) and matches FROM_LINE starts a message; looser "From ... yyyy" lines
    count only if they outnumber the strict ones."""

    def __init__(self):
        self.starts, self.loose = [], []
        self.prev_blank = True
        self.size = 0
        self.pending = None  # the unfinished last line: [absolute start, first 240 bytes, length]

    def _line(self, start, head, length):
        if self.prev_blank and head[:5] == b'From ':
            text = head[:240].decode('latin-1')
            if FROM_LINE.match(text):
                self.starts.append(start)
            elif LOOSE_FROM.match(text):
                self.loose.append(start)
        self.prev_blank = length == 0 or (length == 1 and head[:1] == b'\r')

    def push(self, chunk, base):
        chunk = bytes(chunk)
        self.size = base + len(chunk)
        first = chunk.find(b'\n')
        if self.pending is None:
            self.pending = [base, b'', 0]
        start, head, length = self.pending
        if first < 0:
            if len(head) < 240:
                head += chunk[:240 - len(head)]
            self.pending = [start, head, length + len(chunk)]
            return
        self._line(start, head + chunk[:max(0, min(first, 240 - len(head)))], length + first)
        last = chunk.rfind(b'\n')
        pos = first + 1
        if last > first:
            # Every complete line after the first: only lines starting "From " need a look.
            body = chunk[first:last + 1]
            for m in _CANDIDATE.finditer(body):
                ls = first + m.start() + 1
                if ls > last:
                    break
                prev_end = ls - 1
                prev_start = chunk.rfind(b'\n', 0, prev_end) + 1
                if ls - 1 == first:
                    blank = self.prev_blank
                else:
                    n = prev_end - prev_start
                    blank = n == 0 or (n == 1 and chunk[prev_start] == 13)
                le = chunk.find(b'\n', ls)
                self.prev_blank = blank
                self._line(base + ls, chunk[ls:min(le, ls + 240)], le - ls)
            prev_start = chunk.rfind(b'\n', 0, last) + 1
            n = last - prev_start
            self.prev_blank = n == 0 or (n == 1 and chunk[prev_start] == 13)
            pos = last + 1
        self.pending = [base + pos, chunk[pos:pos + 240], len(chunk) - pos]

    def finish(self):
        if self.pending and self.pending[2]:
            self._line(*self.pending)
        self.pending = None
        starts = self.starts
        # A mailbox with odd separator lines: fall back to looser ones if they explain the file better.
        if len(self.loose) > len(starts):
            starts = sorted(starts + self.loose)
        return [(s, starts[i + 1] if i + 1 < len(starts) else self.size) for i, s in enumerate(starts)]


_MBOX_HEAD = re.compile(r'From ' + NS_ + '+' + DOT + '*[0-9]{4}' + S_ + r'*\r?\n[!-9;-~]+:')


def looks_like_mbox(data):
    head = core.latin1(data, 0, min(len(data), 300))
    return bool(FROM_LINE.match(head) or _MBOX_HEAD.match(head))


_QUOTED = re.compile(rb'(?m)^>+(?=From )')


def mbox_message_bytes(data, is_last=True):
    """One message from a mailbox range (the bytes from its From_ line to the
    next): strip the From_ line and the blank line that separates it from the
    next, and undo ">From " quoting. Returns (bytes, from_line_date, ended_cleanly)."""
    data = bytes(data)
    nl = data.find(b'\n')
    end = len(data)
    from_line = re.sub(r'\r\Z', '', core.latin1(data, 0, end if nl < 0 else nl))
    s = end if nl < 0 else nl + 1
    e = end
    if e > s and data[e - 1] == 10:
        e -= 1
        if e > s and data[e - 1] == 13:
            e -= 1
    ended_cleanly = (end > 0 and data[end - 1] == 10) if is_last else True
    body = data[s:e]
    if b'From ' in body and _QUOTED.search(body):
        # every run of '>' before "From " at a line start loses one '>'
        body = re.sub(rb'(?m)^>(?=>*From )', b'', body)
    m = re.match('From (' + NS_ + '+) +(' + DOT + r'*)\Z', from_line)
    return body, (m.group(2) if m else ''), ended_cleanly


def read_mbox(data, name):
    sc = MboxScanner()
    sc.push(data, 0)
    out = []
    ranges = sc.finish()
    for i, (r0, r1) in enumerate(ranges):
        out.append(mbox_message(data[r0:r1], r1 == len(data), name, i, r0))
    return out


def mbox_message(chunk, is_last, name, index, offset):
    body, from_date, clean = mbox_message_bytes(chunk, is_last)
    msg = mime.message_from_mime(body, {'format': 'mbox', 'from_line_date': from_date})
    msg.source = {'file': name, 'index': index, 'offset': offset}
    if not clean and not msg.flags.get('cutShort'):
        msg.flags['cutShort'] = True
        mime.add_note(msg, 'cut-short')
    return msg


_PLIST_FLAGS = re.compile(r'<key>flags</key>[' + WS + r']*<integer>([0-9]+)</integer>')


def read_emlx(data, name):
    nl = data.find(b'\n')
    n = core.js_parse_int(core.trim(core.latin1(data, 0, 0 if nl < 0 else nl)))
    start = nl + 1
    end = len(data) if n != n else min(len(data), start + n)
    msg = mime.message_from_mime(data[start:end], {'format': 'emlx'})
    plist, i = [], end
    while i < min(len(data), end + 4096):  # latin1(bytes, end, ...) as the model walks it
        plist.append(core.latin1(data[i:min(len(data), end + 4096, i + 8192)]))
        i += 8192
    m = _PLIST_FLAGS.search(''.join(plist))
    flags = int(m.group(1)) if m else 0
    if m and (flags if flags <= 2 ** 53 else int(float(flags))) % 4 >= 2:
        msg.flags['deleted'] = True
        mime.add_note(msg, 'deleted')
    if re.search(r'\.partial\.emlx\Z', name or '', re.I):
        mime.add_note(msg, 'emlx-partial')
    return msg


# ---------------------------------------------------------------------------
# Zip archives

class ZipEntry:
    __slots__ = ('name', 'method', 'csize', 'usize', 'offset', 'encrypted', 'dir')

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def zip_end_info(tail, tail_start=0):
    """Where a zip's central directory is, read from its last bytes alone (tail starts at
    tail_start in the file), so a 20 GB Takeout zip is never loaded whole. Returns a dict:
    count, cdSize, cdOffset; or zip64At (where to read the ZIP64 record); or error."""
    u16, u32, u64 = core.u16, core.u32, core.u64
    lo = max(0, len(tail) - 65557)
    eocd = tail.rfind(b'PK\x05\x06', lo, len(tail) - 18) if len(tail) >= 22 else -1
    if eocd < 0:
        return {'error': 'no-directory'}
    count, cd_size, cd_offset = u16(tail, eocd + 10), u32(tail, eocd + 12), u32(tail, eocd + 16)
    if count == 0xFFFF or cd_offset == 0xFFFFFFFF:
        loc = eocd - 20
        if loc >= 0 and u32(tail, loc) == 0x07064B50:
            rec = u64(tail, loc + 8)
            r = rec - tail_start
            if r < 0 or r + 56 > len(tail):
                return {'zip64At': rec, 'error': None}
            if u32(tail, r) == 0x06064B50:
                count, cd_size, cd_offset = u64(tail, r + 32), u64(tail, r + 40), u64(tail, r + 48)
    return {'count': count, 'cdSize': cd_size, 'cdOffset': cd_offset, 'error': None}


def zip64_end_info(rec):
    if len(rec) < 56 or core.u32(rec, 0) != 0x06064B50:
        return {'error': 'no-directory'}
    return {'count': core.u64(rec, 32), 'cdSize': core.u64(rec, 40), 'cdOffset': core.u64(rec, 48), 'error': None}


def central_directory(data, at, count):
    """The entries of a central directory starting at `at` in data."""
    u16, u32, u64 = core.u16, core.u32, core.u64
    entries, p, k = [], at, 0
    while k < count and p + 46 <= len(data):
        k += 1
        if u32(data, p) != 0x02014B50:
            break
        flags, method = u16(data, p + 8), u16(data, p + 10)
        csize, usize = u32(data, p + 20), u32(data, p + 24)
        nlen, xlen, clen = u16(data, p + 28), u16(data, p + 30), u16(data, p + 32)
        offset = u32(data, p + 42)
        raw = data[p + 46:p + 46 + nlen]
        # Without the UTF-8 flag, names are in the zip format's own default, IBM code page 437.
        name = core.get_decoder('utf-8')(raw) if (flags & 0x800) or core.is_valid_utf8(raw) else bytes(raw).decode('cp437')
        x = p + 46 + nlen
        xend = x + xlen
        while x + 4 <= xend:
            xid, sz = u16(data, x), u16(data, x + 2)
            if xid == 1:
                q = x + 4
                if usize == 0xFFFFFFFF:
                    usize, q = u64(data, q), q + 8
                if csize == 0xFFFFFFFF:
                    csize, q = u64(data, q), q + 8
                if offset == 0xFFFFFFFF:
                    offset, q = u64(data, q), q + 8
            x += 4 + sz
        entries.append(ZipEntry(name=name, method=method, csize=csize, usize=usize, offset=offset,
                                encrypted=bool(flags & 1), dir=name.endswith('/')))
        p = xend + clen
    return entries


def list_zip(data):
    """(entries, error): the central directory, ZIP64 included."""
    info = zip_end_info(data, 0)
    if info['error'] or 'zip64At' in info:
        return [], 'no-directory'
    return central_directory(data, info['cdOffset'], info['count']), None


def local_data_start(head, offset):
    """Where an entry's data starts, from the 30-byte local header at entry.offset; -1 if there is none."""
    if len(head) < 30 or core.u32(head, 0) != 0x04034B50:
        return -1
    return offset + 30 + core.u16(head, 26) + core.u16(head, 28)


class ZipError(Exception):
    pass


def inflate_raw(data):
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(bytes(data)) + d.flush()
    except zlib.error as e:
        raise ZipError('damaged-zip') from e
    if not d.eof:
        raise ZipError('damaged-zip')
    return out


def zip_entry_data(data, entry):
    if entry.encrypted:
        raise ZipError('locked-zip')
    p = entry.offset
    if core.u32(data, p) != 0x04034B50:
        raise ZipError('damaged-zip')
    start = p + 30 + core.u16(data, p + 26) + core.u16(data, p + 28)
    chunk = data[start:start + entry.csize]
    if entry.method == 0:
        return bytes(chunk)
    if entry.method == 8:
        return inflate_raw(chunk)
    raise ZipError('zip-method')


_STORED = re.compile(r'\.(zip|png|jpe?g|gif|webp|mp[34]|docx|xlsx|pptx|gz)\Z', re.I)


def write_zip(files, deflate=True):
    """files: [(path, bytes, ms or None)]. Already-compressed files are stored as they are."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', allowZip64=True) as z:
        for path, data, ms in files:
            if ms is None:
                ms = core.date_utc(2026, 0, 1)
            y, mo, d, h, mi, s, _, _ = core.time_parts(ms)
            info = zipfile.ZipInfo(path, date_time=(max(1980, y), mo, d, h, mi, s - s % 2))
            small = deflate and len(data) > 64 and not _STORED.search(path)
            info.compress_type = zipfile.ZIP_DEFLATED if small and len(zlib.compress(data)) < len(data) else zipfile.ZIP_STORED
            z.writestr(info, data)
    return buf.getvalue()
