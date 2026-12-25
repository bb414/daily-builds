"""What kind of file is this? Sniffing, quick PDF facts, JPEG and PNG headers, photos as
pages and safe text (a port of app/src/model/08-files.js), and the small zip writer
(a port of app/src/model/10-zip.js)."""

import datetime
import re
import struct
import unicodedata
import zlib

from .units import JS_S, js_round, js_string, js_trim, math_round, truthy


def bytes_start_with(b, sig, at=0):
    if not b or len(b) < at + len(sig):
        return False
    return all(b[at + i] == sig[i] for i in range(len(sig)))


def latin1(b, start=0, end=None):
    stop = min(len(b), len(b) if end is None else end)
    start = max(0, start or 0)
    return b[start:stop].decode('latin-1') if stop > start else ''


def index_of_ascii(b, s, start=0):
    return bytes(b).find(s.encode('latin-1'), max(0, start or 0))


def last_index_of_ascii(b, s, start=None):
    first = min(len(b) - len(s) if start is None else start, len(b) - len(s))
    if first < 0:
        return -1
    return bytes(b).rfind(s.encode('latin-1'), 0, first + len(s))


_HTML = re.compile(r'^<!doctype html|^<html|<head|<body')
_JOB = re.compile(r'^\{' + JS_S + '*"')


def sniff(b, name=''):
    """Identify a file from its first bytes, whatever it is called."""
    lower = js_string(name if truthy(name) else '').lower()
    if not b:
        return {'type': 'empty', 'why': 'The file is empty (0 bytes). It may not have finished downloading.'}
    head = latin1(b, 0, min(len(b), 1024))
    if '%PDF-' in head:
        return {'type': 'pdf'}
    # text files may start with a UTF-8 byte order mark
    bom = 3 if bytes_start_with(b, [0xef, 0xbb, 0xbf]) else 0
    if bytes_start_with(b, [0xff, 0xd8, 0xff]):
        return {'type': 'jpeg'}
    if bytes_start_with(b, [0x89, 0x50, 0x4e, 0x47]):
        return {'type': 'png'}
    if bytes_start_with(b, [0x47, 0x49, 0x46, 0x38]):
        return {'type': 'gif'}
    if bytes_start_with(b, [0x52, 0x49, 0x46, 0x46]) and latin1(b, 8, 12) == 'WEBP':
        return {'type': 'webp'}
    if latin1(b, 4, 8) == 'ftyp':
        brand = latin1(b, 8, 12)
        if re.search('heic|heix|mif1|msf1|hevc', brand):
            return {'type': 'heic', 'why': 'This is an iPhone HEIC photo, which browsers cannot open yet. On the iPhone, choose Settings, Camera, Formats, Most Compatible, or share the photo as JPEG first.'}
        if 'avif' in brand:
            return {'type': 'avif'}
        return {'type': 'video', 'why': 'This looks like a video, not a document or a photo.'}
    if bytes_start_with(b, [0x50, 0x4b, 0x03, 0x04]):
        listing = latin1(b, 0, min(len(b), 4000))
        if 'word/' in listing or lower.endswith('.docx'):
            return {'type': 'docx', 'why': 'This is a Word document. In Word or Google Docs, choose File, Save as (or Download) PDF, then bring in the PDF.'}
        if 'ppt/' in listing or lower.endswith('.pptx'):
            return {'type': 'pptx', 'why': 'This is a PowerPoint file. Choose File, Export (or Save as) PDF in PowerPoint, Keynote or Google Slides, then bring in the PDF.'}
        if 'xl/' in listing:
            return {'type': 'xlsx', 'why': 'This is a spreadsheet. Save it as PDF from Excel or Google Sheets first.'}
        return {'type': 'zip', 'why': 'This is a zip. Open it and bring in the PDFs inside.'}
    if bytes_start_with(b, [0xd0, 0xcf, 0x11, 0xe0]):
        return {'type': 'ole', 'why': 'This is an old-style Office file (.doc or .ppt). Save it as PDF from Word or PowerPoint first.'}
    txt = js_trim(latin1(b, bom, min(len(b), 1024)))[:200].lower()
    if _HTML.search(txt):
        return {'type': 'html', 'why': 'This is a web page saved with a .pdf name, which often happens when a download link has expired or needs a sign-in. Open the link again and download the real PDF.'}
    if _JOB.search(txt) and 'fold here' in txt:
        return {'type': 'job'}
    if lower.endswith('.pdf'):
        return {'type': 'not-pdf', 'why': 'This is called a PDF but does not start like one, so it is probably damaged or a different kind of file.'}
    return {'type': 'unknown', 'why': 'This is not a PDF or a photo Fold here can read.'}


def pdf_quick_facts(b):
    """Facts that can be read from a PDF's raw bytes before opening it properly."""
    size = len(b)
    head_at = index_of_ascii(b, '%PDF-', 0)
    version = re.sub(r'[^0-9.]', '', latin1(b, head_at + 5, head_at + 8)) if head_at >= 0 else None
    has_eof = '%%EOF' in latin1(b, max(0, size - 2048), size)
    encrypt_at = last_index_of_ascii(b, '/Encrypt', size - 8)
    encrypted = False
    if encrypt_at >= 0:
        # ignore the word inside a document's text: it must be followed by a reference or a dictionary
        after = latin1(b, encrypt_at + 8, encrypt_at + 40)
        encrypted = bool(re.match(JS_S + r'*([0-9]+' + JS_S + '+[0-9]+' + JS_S + '+R|<<)', after))
    startxref = last_index_of_ascii(b, 'startxref', size - 9)
    xref_ok = False
    if startxref >= 0:
        m = re.search('startxref' + JS_S + '+([0-9]+)', latin1(b, startxref, min(size, startxref + 40)))
        if m:
            at = int(m.group(1))
            there = latin1(b, at, min(size, at + 20))
            xref_ok = at < size and bool(re.match(JS_S + '*xref', there) or re.match(JS_S + '*[0-9]+' + JS_S + '+[0-9]+' + JS_S + '+obj', there))
    return {'size': size, 'headAt': head_at, 'version': version, 'hasEOF': has_eof, 'encrypted': encrypted, 'xrefOk': xref_ok, 'cutShort': not has_eof}


def _getter(b):
    n = len(b)
    return lambda i: b[i] if 0 <= i < n else 0


def jpeg_info(b):
    """JPEG: size, the camera's turning note (EXIF orientation) and resolution."""
    info = {'width': 0, 'height': 0, 'orientation': 1, 'dpi': None, 'progressive': False, 'cmyk': False}
    g = _getter(b)
    i = 2
    while i + 4 <= len(b):
        if b[i] != 0xff:
            i += 1
            continue
        marker = b[i + 1]
        if marker in (0xd8, 0x01) or 0xd0 <= marker <= 0xd7:
            i += 2
            continue
        if marker in (0xd9, 0xda):
            break
        length = (b[i + 2] << 8) | b[i + 3]
        seg = i + 4
        if marker == 0xe0 and latin1(b, seg, seg + 5) == 'JFIF\x00':
            units = g(seg + 7)
            xd = (g(seg + 8) << 8) | g(seg + 9)
            if units == 1 and xd > 0:
                info['dpi'] = xd
            if units == 2 and xd > 0:
                info['dpi'] = math_round(xd * 2.54)
        if marker == 0xe1 and latin1(b, seg, seg + 6) == 'Exif\x00\x00':
            t = seg + 6
            le = g(t) == 0x49

            def u16(o):
                return (g(o) | (g(o + 1) << 8)) if le else ((g(o) << 8) | g(o + 1))

            def u32(o):
                if le:
                    return g(o) | (g(o + 1) << 8) | (g(o + 2) << 16) | (g(o + 3) << 24)
                return (g(o) << 24) | (g(o + 1) << 16) | (g(o + 2) << 8) | g(o + 3)

            ifd = t + u32(t + 4)
            if ifd + 2 <= len(b):
                for k in range(u16(ifd)):
                    e = ifd + 2 + k * 12
                    if e + 12 > len(b):
                        break
                    if u16(e) == 0x0112:
                        info['orientation'] = u16(e + 8) or 1
        if 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc):
            info['height'] = (g(seg + 1) << 8) | g(seg + 2)
            info['width'] = (g(seg + 3) << 8) | g(seg + 4)
            info['cmyk'] = g(seg + 5) == 4
            info['progressive'] = marker == 0xc2
        i = seg + length - 2
    return info


def png_info(b):
    """PNG: size and resolution."""
    info = {'width': 0, 'height': 0, 'dpi': None, 'colorType': 0, 'interlaced': False}
    if len(b) < 33:
        return info
    g = _getter(b)

    def u32(o):
        return (g(o) << 24) | (g(o + 1) << 16) | (g(o + 2) << 8) | g(o + 3)

    info.update({'width': u32(16), 'height': u32(20), 'colorType': b[25], 'interlaced': b[28] == 1})
    i = 8
    while i + 12 <= len(b):
        length = u32(i)
        kind = latin1(b, i + 4, i + 8)
        if kind == 'pHYs' and g(i + 16) == 1:
            ppm = u32(i + 8)
            if ppm > 0:
                info['dpi'] = math_round(ppm * 0.0254)
        if kind in ('IDAT', 'IEND'):
            break
        i += 12 + length
    return info


def orientation_turn(o):
    """EXIF orientation as a clockwise turn (mirrored photos are read as their turn alone)."""
    try:
        return {1: 0, 2: 0, 3: 180, 4: 180, 5: 90, 6: 90, 7: 270, 8: 270}.get(o, 0)
    except TypeError:
        return 0


def image_page(width, height, orientation=1, dpi=None):
    """A photo becomes a page the size it would print at: its own resolution when it says one
    that is believable, otherwise scaled to fit A4 the way round it is."""
    turn = orientation_turn(orientation or 1)
    if dpi and 72 <= dpi <= 1200 and (width / dpi) * 72 <= 1684 and (height / dpi) * 72 <= 1684 and (width / dpi) >= 1.5:
        w = (width / dpi) * 72
        h = (height / dpi) * 72
    else:
        sw = height if turn % 180 else width
        sh = width if turn % 180 else height
        box = [841.89, 595.28] if sw > sh else [595.28, 841.89]
        k = min(box[0] / sw, box[1] / sh)
        w = width * k
        h = height * k
    return {'media': [0, 0, js_round(w, 3), js_round(h, 3)], 'crop': None, 'trim': None, 'rotate': turn,
            'facts': {'imgPx': [height if turn % 180 else width, width if turn % 180 else height], 'imgShare': 1, 'ink': [0, 0, 1, 1], 'blank': False}}


def safe_text(s):
    """Text that only uses characters the built-in PDF fonts can draw."""
    t = unicodedata.normalize('NFD', js_string(s) if truthy(s) else '')
    t = re.sub('[\u0300-\u036f]', '', t)
    t = re.sub('[\u2018\u2019]', "'", t)
    t = re.sub('[\u201c\u201d]', '"', t)
    t = re.sub('[\u2013\u2014]', '-', t)
    # JavaScript counts a character outside the basic plane as two, so it becomes "??"
    return re.sub('[^\x20-\x7e]', lambda m: '??' if ord(m.group(0)) > 0xffff else '?', t)


# ------------------------------------------------------------------ a small zip writer (stored, not compressed)
# PDFs are already compressed, so storing them is quick and loses nothing.

def crc32(data):
    """The standard CRC-32 (zlib computes the same table-driven sum as the browser's code)."""
    return zlib.crc32(bytes(data)) & 0xffffffff


def zip_store(entries, when=None):
    d = when or datetime.datetime(2026, 12, 25, 12, 0, 0)
    dos_time = (d.hour << 11) | (d.minute << 5) | (d.second // 2)
    dos_date = ((d.year - 1980) << 9) | (d.month << 5) | d.day
    chunks = []
    central = []
    offset = 0
    for e in entries:
        name = bytes(ord(ch) if ord(ch) < 128 else 95 for ch in js_string(e['name']))
        data = bytes(e['data'])
        crc = crc32(data)
        local = struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0, 0, dos_time, dos_date, crc, len(data), len(data), len(name), 0) + name
        chunks.extend([local, data])
        central.append(struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 20, 20, 0, 0, dos_time, dos_date, crc, len(data), len(data),
                                   len(name), 0, 0, 0, 0, 0, offset) + name)
        offset += len(local) + len(data)
    cd = b''.join(central)
    end = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(entries), len(entries), len(cd), offset, 0)
    return b''.join(chunks) + cd + end
