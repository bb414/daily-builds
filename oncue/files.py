"""Files in and out: zips, WAV sound and project files."""

import json
import math
import struct
import sys
import zlib
from array import array

from .compat import floor, js_num, js_regex, js_stringify, truthy
from .core import VERSION
from .encodings import ENCODING_LABELS, LANG_NAMES, decode_single, decode_utf8, encode_utf8
from .formats import FORMAT_NAMES


def crc32(data):
    """The zip checksum (the same CRC-32 the browser version computes by table)."""
    return zlib.crc32(bytes(data)) & 0xFFFFFFFF


def make_zip(files):
    """A zip with files stored as they are (subtitles are small), readable by
    Windows, macOS and every unzip tool. files: [{'name': str, 'data': bytes}]."""
    parts, central, offset = [], [], 0
    dos_time, dos_date = 12 << 11, ((2026 - 1980) << 9) | (12 << 5) | 18
    for f in files:
        name, data = encode_utf8(f['name']), bytes(f['data'])
        crc = crc32(data)
        parts += [struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0x0800, 0, dos_time, dos_date, crc, len(data), len(data), len(name), 0), name, data]
        central += [struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 20, 20, 0x0800, 0, dos_time, dos_date, crc, len(data), len(data),
                                len(name), 0, 0, 0, 0, 0, offset), name]
        offset += 30 + len(name) + len(data)
    c_size = sum(len(p) for p in central)
    end = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(files), len(files), c_size, offset, 0)
    return b''.join(parts + central + [end])


_ZIP_FOLDER, _ZIP_MAC, _ZIP_FORK = js_regex(r'\/$'), js_regex(r'^__MACOSX\/'), js_regex(r'(^|\/)\._')


def read_zip(data):
    """List a zip's files. Each entry carries its stored bytes and method (0 for
    stored, 8 for deflated); inflate_entry() unpacks them."""
    b = bytes(data)
    n = len(b)

    def u16(at):
        return struct.unpack_from('<H', b, at)[0]

    def u32(at):
        return struct.unpack_from('<I', b, at)[0]

    eocd = -1
    for i in range(n - 22, max(0, n - 65557) - 1, -1):
        if u32(i) == 0x06054b50:
            eocd = i
            break
    if eocd < 0:
        return {'ok': False, 'why': 'The zip file is damaged: its table of contents is missing (it may be cut short).'}
    count, at, entries = u16(eocd + 10), u32(eocd + 16), []
    for _ in range(count):
        if at + 46 > n or u32(at) != 0x02014b50:
            return {'ok': False, 'why': 'The zip file is damaged part way through its table of contents.'}
        flags, method, csize, usize = u16(at + 8), u16(at + 10), u32(at + 20), u32(at + 24)
        nl, xl, cl, lo = u16(at + 28), u16(at + 30), u16(at + 32), u32(at + 42)
        raw_name = b[at + 46:at + 46 + nl]
        name = decode_utf8(raw_name)
        if name is None:
            name = decode_single(raw_name, 'windows-1252')
        at += 46 + nl + xl + cl
        tested = 'null' if name is None else name
        if _ZIP_FOLDER.search(tested) or _ZIP_MAC.search(tested) or _ZIP_FORK.search(tested):
            continue
        if lo + 30 > n:
            entries.append({'name': name, 'error': 'cut short'})
            continue
        data_at = lo + 30 + u16(lo + 26) + u16(lo + 28)
        entry = {'name': name, 'method': method, 'size': usize, 'encrypted': bool(flags & 1), 'data': b[data_at:data_at + csize]}
        if data_at + csize > n:
            entry['error'] = 'cut short'
        entries.append(entry)
    return {'ok': True, 'entries': entries}


def inflate_entry(entry):
    """A zip entry's bytes, unpacked. Raises ValueError with a plain reason."""
    if entry.get('encrypted'):
        raise ValueError('This file in the zip is password-protected. Unpack it with the password first.')
    if entry.get('error'):
        raise ValueError('The zip is cut short and this file is incomplete.')
    if entry['method'] == 0:
        return entry['data']
    if entry['method'] == 8:
        try:
            return zlib.decompress(entry['data'], -15)
        except zlib.error as e:
            raise ValueError('Could not unpack: ' + str(e)) from None
    raise ValueError('Could not unpack: packed with a method this tool cannot unpack')


def write_wav(pcm, sample_rate):
    """16-bit mono samples as a WAV file."""
    n = len(pcm)
    head = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + n * 2, b'WAVE', b'fmt ', 16, 1, 1, sample_rate, sample_rate * 2,
                       2, 16, b'data', n * 2)
    body = array('h', pcm)
    if sys.byteorder == 'big':
        body.byteswap()
    return head + body.tobytes()


def wav_header(read_at, size):
    """The format of a WAV file and where its samples are. read_at(offset,
    count) gives the file's bytes and size is its length, so this works on a
    file on disk as well as on bytes in memory. None when it is not a WAV."""
    head = read_at(0, 12)
    if size < 12 or head[0:4] != b'RIFF' or head[8:12] != b'WAVE':
        return None
    at, fmt, data = 12, None, None
    while at + 8 <= size:
        h = read_at(at, 34)
        chunk, length = h[0:4], struct.unpack_from('<I', h, 4)[0]
        if chunk == b'fmt ':
            if len(h) < 24:
                raise ValueError('The WAV file stops part way through its header.')
            tag, ch, rate = struct.unpack_from('<HHI', h, 8)
            fmt = {'tag': tag, 'ch': ch, 'rate': rate, 'bits': struct.unpack_from('<H', h, 22)[0]}
            # WAVE_FORMAT_EXTENSIBLE keeps the real format code in its sub-format
            if tag == 0xFFFE and length >= 26 and len(h) >= 34:
                fmt['tag'] = struct.unpack_from('<H', h, 32)[0]
        if chunk == b'data':
            data = {'at': at + 8, 'size': min(length, size - at - 8)}
            break
        at += 8 + length + (length & 1)
    if not fmt or not data:
        return None
    return {'fmt': fmt, 'data': data}


def wav_frames_to_mono(raw, fmt):
    """One block of whole frames of WAV data to mono samples between -1 and 1."""
    ch, bits = fmt['ch'], fmt['bits']
    bps = bits / 8
    frame = bps * ch
    count = floor(len(raw) / frame)
    if fmt['tag'] != 3 and bits == 16:
        values = array('h', raw[:count * ch * 2])
        if sys.byteorder == 'big':
            values.byteswap()
        if ch == 1:
            return [v / 32768 for v in values]
        out = []
        for i in range(0, count * ch, ch):
            s = 0
            for c in range(ch):
                s += values[i + c] / 32768
            out.append(s / ch)
        return out
    if fmt['tag'] == 3:
        def value(o):
            return struct.unpack_from('<f', raw, o)[0]
    elif bits == 24:
        def value(o):
            u = raw[o] | (raw[o + 1] << 8) | (raw[o + 2] << 16)
            return (u - 0x1000000 if u & 0x800000 else u) / 8388608
    elif bits == 32:
        def value(o):
            return struct.unpack_from('<i', raw, o)[0] / 2147483648
    else:
        def value(o):
            # a byte offset part way into a byte reads nothing, as in the browser
            return (raw[int(o)] - 128) / 128 if o == int(o) and o < len(raw) else math.nan
    out = []
    for i in range(count):
        s = 0
        for c in range(ch):
            o = i * frame + c * bps
            s += value(o if bits not in (24, 32) and fmt['tag'] != 3 else int(o))
        out.append(s / ch)
    return out


def read_wav(data):
    """PCM WAV in (8, 16, 24 or 32-bit, or 32-bit float), mono samples out."""
    data = bytes(data)
    head = wav_header(lambda at, n: data[at:at + n], len(data))
    if not head:
        return None
    fmt, chunk = head['fmt'], head['data']
    if not fmt['ch'] or not fmt['bits']:
        raise ValueError('The WAV file says it has no channels or no bits per sample.')
    return {'sampleRate': fmt['rate'], 'samples': wav_frames_to_mono(data[chunk['at']:chunk['at'] + chunk['size']], fmt),
            'channels': fmt['ch'], 'bits': fmt['bits']}


def downsample_to_8k(samples, rate):
    """Bring any sample rate down to 8 kHz by averaging, the rate the speech
    finder works at (and plenty for finding where people talk)."""
    if rate == 8000:
        return samples
    ratio, n_in = rate / 8000, len(samples)
    out = []
    for i in range(floor(n_in / ratio)):
        a = floor(i * ratio)
        b = max(a + 1, floor((i + 1) * ratio))
        s = 0
        for j in range(a, b):
            s += samples[j] if j < n_in else math.nan
        out.append(s / (b - a))
    return out


class Downsampler:
    """downsample_to_8k() for sound that arrives in pieces: the same numbers,
    without holding the whole recording."""

    def __init__(self, rate):
        self.rate, self.ratio = rate, rate / 8000
        self.buffer, self.offset, self.index = [], 0, 0

    def feed(self, samples):
        if self.rate == 8000:
            return list(samples)
        self.buffer.extend(samples)
        out, ratio, offset = [], self.ratio, self.offset
        received = offset + len(self.buffer)
        # only windows that the whole recording is sure to include
        limit = floor(received / ratio)
        while self.index < limit:
            a = floor(self.index * ratio)
            b = max(a + 1, floor((self.index + 1) * ratio))
            if b > received:
                break
            s = 0
            for j in range(a - offset, b - offset):
                s += self.buffer[j]
            out.append(s / (b - a))
            self.index += 1
        keep_from = floor(self.index * ratio) - offset
        if keep_from > 0:
            del self.buffer[:keep_from]
            self.offset += keep_from
        return out

    def finish(self):
        """Samples still owed at the end (none unless rounding left a window open)."""
        if self.rate == 8000:
            return []
        received, out = self.offset + len(self.buffer), []
        while self.index < floor(received / self.ratio):
            a = floor(self.index * self.ratio)
            b = max(a + 1, floor((self.index + 1) * self.ratio))
            s = 0
            for j in range(a, b):
                s += self.buffer[j - self.offset] if j < received else math.nan
            out.append(s / (b - a))
            self.index += 1
        return out


def project_file(state):
    """Every open file with its changes and settings, as JSON text."""
    files = []
    for f in state.get('files') or []:
        entry = {}
        for key in ('name', 'format'):
            if key in f:
                entry[key] = f[key]
        entry['encoding'] = f['encoding']['encoding'] if f.get('encoding') else ''
        entry['lang'] = f['lang']['code'] if f.get('lang') else ''
        if 'original' in f:
            entry['original'] = f['original']
        cues = []
        for c in f['cues']:
            o = {'start': c['start'], 'end': c['end'], 'text': c['text']}
            for key in ('speaker', 'pos', 'style'):
                if c.get(key):
                    o[key] = c[key]
            if c.get('sign'):
                o['sign'] = True
            cues.append(o)
        entry['cues'] = cues
        entry['history'] = f['history'] if truthy(f.get('history')) else []
        entry['meta'] = f['meta'] if truthy(f.get('meta')) else {}
        files.append(entry)
    return js_stringify({'app': 'On cue', 'version': VERSION, 'saved': state.get('saved') or '',
                         'settings': state['settings'] if truthy(state.get('settings')) else {}, 'files': files}, 1)


def _reject_constant(name):
    raise ValueError(name)


def _js_string(v):
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return js_num(v)
    if isinstance(v, list):
        return ','.join('' if x is None else _js_string(x) for x in v)
    return '[object Object]'


def _or_blank(v):
    return v if truthy(v) else ''


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def read_project(text):
    """Reopen a project file. ok is False, with a reason, for anything else."""
    try:
        j = json.loads(text, parse_constant=_reject_constant)
    except ValueError:
        return {'ok': False, 'why': 'This is not an On cue project file (it is not valid JSON).'}
    if not isinstance(j, dict) or j.get('app') != 'On cue' or not isinstance(j.get('files'), list):
        return {'ok': False, 'why': 'This JSON file is not an On cue project.'}
    files = []
    for f in j['files']:
        cues = [{'start': c['start'], 'end': c['end'], 'text': _js_string(c['text']) if truthy(c.get('text')) else '',
                 'speaker': _or_blank(c.get('speaker')), 'pos': _or_blank(c.get('pos')), 'style': _or_blank(c.get('style')),
                 'sign': truthy(c.get('sign'))}
                for c in (f.get('cues') or []) if isinstance(c, dict) and _is_number(c.get('start')) and _is_number(c.get('end'))]
        # keys JavaScript would leave undefined are left out, as JSON.stringify does
        entry = {'ok': True}
        if 'name' in f:
            entry['name'] = f['name']
        if 'format' in f:
            entry['format'] = f['format']
            entry['formatName'] = FORMAT_NAMES.get(f['format']) or f['format']
        enc = {}
        if 'encoding' in f:
            enc = {'encoding': f['encoding'], 'label': ENCODING_LABELS.get(f['encoding']) or f['encoding']}
        entry['encoding'] = dict(enc, confidence='certain', reason='it was saved that way in the project', alternatives=[])
        lang = f.get('lang')
        entry['lang'] = {'code': lang or '', 'name': LANG_NAMES.get(lang) or '', 'sure': True}
        entry.update({'cues': cues, 'original': f['original'] if truthy(f.get('original')) else None,
                      'history': f['history'] if truthy(f.get('history')) else [],
                      'meta': f['meta'] if truthy(f.get('meta')) else {}, 'warnings': []})
        files.append(entry)
    return {'ok': True, 'files': files, 'settings': j['settings'] if truthy(j.get('settings')) else {}}
