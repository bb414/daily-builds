"""Writers for the file formats the sample mail is made in.

These exist only to build realistic test files: Outlook .msg items (a
compound file), winmail.dat (TNEF) with compressed RTF bodies, small PDFs,
PNGs and Word files to attach, and zip archives. Everything is written from
the published Microsoft and ISO specifications with the standard library,
so the samples can be rebuilt anywhere with `python samples/make_samples.py`.
"""

import base64
import binascii
import datetime as dt
import struct
import zlib
import zipfile
import io

# ---------------------------------------------------------------------------
# Compressed RTF (MS-OXRTFCP)

RTF_PREBUF = (
    b"{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman "
    b"\\fswiss \\fmodern \\fscript \\fdecor MS Sans SerifSymbolArialTimes New "
    b"RomanCourier{\\colortbl\\red0\\green0\\blue0\r\n\\par "
    b"\\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx"
)
assert len(RTF_PREBUF) == 207

_CRC_TABLE = []
for _n in range(256):
    _c = _n
    for _ in range(8):
        _c = (0xEDB88320 ^ (_c >> 1)) if (_c & 1) else (_c >> 1)
    _CRC_TABLE.append(_c)


def rtf_crc(data):
    """The CRC the compressed RTF header carries (no pre or post inversion)."""
    crc = 0
    for b in data:
        crc = _CRC_TABLE[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc


def lzfu_compress(raw):
    """Compress RTF the way Outlook does, with real back-references."""
    hist = bytearray(RTF_PREBUF)
    out = bytearray()
    i, n = 0, len(raw)
    done = False
    while not done:
        ctrl = 0
        chunk = bytearray()
        for bit in range(8):
            if i >= n:
                pos = len(hist) % 4096
                ctrl |= 1 << bit
                chunk += bytes([(pos >> 4) & 0xFF, (pos & 0xF) << 4])
                done = True
                break
            best_len, best_off = 0, 0
            window_start = max(0, len(hist) - 4095)
            for length in range(min(17, n - i), 1, -1):
                idx = hist.rfind(raw[i:i + length], window_start, len(hist))
                if idx >= 0:
                    best_len, best_off = length, idx % 4096
                    break
            if best_len >= 2:
                ctrl |= 1 << bit
                v = (best_off << 4) | (best_len - 2)
                chunk += bytes([(v >> 8) & 0xFF, v & 0xFF])
                hist += raw[i:i + best_len]
                i += best_len
            else:
                chunk.append(raw[i])
                hist.append(raw[i])
                i += 1
        out.append(ctrl)
        out += chunk
    data = bytes(out)
    return struct.pack("<IIII", len(data) + 12, len(raw), 0x75465A4C, rtf_crc(data)) + data


def mela_wrap(raw):
    """The uncompressed form of the same container ("MELA")."""
    return struct.pack("<IIII", len(raw) + 12, len(raw), 0x414C454D, 0) + raw


# ---------------------------------------------------------------------------
# Compound File Binary (MS-CFB), version 3 with 512-byte sectors

NOSTREAM = 0xFFFFFFFF
ENDOFCHAIN = 0xFFFFFFFE
FATSECT = 0xFFFFFFFD
FREESECT = 0xFFFFFFFF


def cfb_build(tree):
    """Build a compound file from a nested dict: name -> bytes (stream) or dict (storage)."""
    entries = []

    def add(name, typ, data=None):
        entries.append({"name": name, "type": typ, "data": data, "kids": [],
                        "left": NOSTREAM, "right": NOSTREAM, "child": NOSTREAM,
                        "start": 0, "size": 0})
        return len(entries) - 1

    root = add("Root Entry", 5)

    def walk(parent, d):
        for name, val in d.items():
            if isinstance(val, dict):
                idx = add(name, 1)
                entries[parent]["kids"].append(idx)
                walk(idx, val)
            else:
                idx = add(name, 2, bytes(val))
                entries[parent]["kids"].append(idx)

    walk(root, tree)

    def key(i):
        name = entries[i]["name"]
        return (len(name), name.upper())

    def balance(idxs):
        if not idxs:
            return NOSTREAM
        idxs = sorted(idxs, key=key)
        mid = len(idxs) // 2
        node = idxs[mid]
        entries[node]["left"] = balance(idxs[:mid])
        entries[node]["right"] = balance(idxs[mid + 1:])
        return node

    for e in entries:
        if e["kids"]:
            e["child"] = balance(e["kids"])

    mini = bytearray()
    minifat = []
    big = []
    for e in entries:
        if e["type"] != 2:
            continue
        d = e["data"]
        if len(d) == 0:
            e["start"], e["size"] = ENDOFCHAIN, 0
        elif len(d) < 4096:
            start = len(mini) // 64
            nsec = (len(d) + 63) // 64
            for k in range(nsec):
                minifat.append(start + k + 1 if k < nsec - 1 else ENDOFCHAIN)
            mini += d + b"\0" * (nsec * 64 - len(d))
            e["start"], e["size"] = start, len(d)
        else:
            big.append(e)

    sectors = []
    fat = []

    def alloc(data):
        n = (len(data) + 511) // 512
        if n == 0:
            return ENDOFCHAIN
        start = len(sectors)
        for k in range(n):
            sectors.append(bytes(data[k * 512:(k + 1) * 512]).ljust(512, b"\0"))
            fat.append(start + k + 1 if k < n - 1 else ENDOFCHAIN)
        return start

    for e in big:
        e["start"], e["size"] = alloc(e["data"]), len(e["data"])
    entries[0]["start"] = alloc(bytes(mini)) if mini else ENDOFCHAIN
    entries[0]["size"] = len(mini)

    if minifat:
        mf = b"".join(struct.pack("<I", v) for v in minifat)
        mf += struct.pack("<I", FREESECT) * ((-len(minifat)) % 128)
        minifat_start, n_minifat = alloc(mf), len(mf) // 512
    else:
        minifat_start, n_minifat = ENDOFCHAIN, 0

    def dir_entry(e):
        if e is None:
            return (b"\0" * 64 + struct.pack("<HBB", 0, 0, 0)
                    + struct.pack("<III", NOSTREAM, NOSTREAM, NOSTREAM)
                    + b"\0" * 16 + b"\0" * 4 + b"\0" * 16 + struct.pack("<IQ", 0, 0))
        name = e["name"].encode("utf-16-le") + b"\0\0"
        return (name.ljust(64, b"\0") + struct.pack("<HBB", len(name), e["type"], 1)
                + struct.pack("<III", e["left"], e["right"], e["child"])
                + b"\0" * 16 + b"\0" * 4 + b"\0" * 16
                + struct.pack("<IQ", e["start"] if e["type"] != 1 else 0,
                              e["size"] if e["type"] != 1 else 0))

    dir_list = [dir_entry(e) for e in entries]
    while len(dir_list) % 4:
        dir_list.append(dir_entry(None))
    dir_start = alloc(b"".join(dir_list))

    n_data = len(sectors)
    nfat = 1
    while nfat * 128 < n_data + nfat:
        nfat += 1
    assert nfat <= 109, "sample too large for a header-only DIFAT"
    fat_sectors = list(range(len(sectors), len(sectors) + nfat))
    fat += [FATSECT] * nfat
    fat += [FREESECT] * (nfat * 128 - len(fat))
    fat_bytes = b"".join(struct.pack("<I", v) for v in fat)
    for k in range(nfat):
        sectors.append(fat_bytes[k * 512:(k + 1) * 512])

    header = bytearray(512)
    header[0:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<HHHHH", header, 0x18, 0x003E, 0x0003, 0xFFFE, 9, 6)
    struct.pack_into("<I", header, 0x2C, nfat)
    struct.pack_into("<I", header, 0x30, dir_start)
    struct.pack_into("<I", header, 0x38, 4096)
    struct.pack_into("<II", header, 0x3C, minifat_start, n_minifat)
    struct.pack_into("<II", header, 0x44, ENDOFCHAIN, 0)
    for k in range(109):
        struct.pack_into("<I", header, 0x4C + 4 * k, fat_sectors[k] if k < nfat else FREESECT)
    return bytes(header) + b"".join(sectors)


# ---------------------------------------------------------------------------
# Outlook item (.msg, MS-OXMSG)

PT_SHORT, PT_LONG, PT_BOOLEAN, PT_SYSTIME = 0x0002, 0x0003, 0x000B, 0x0040
PT_STRING8, PT_UNICODE, PT_BINARY, PT_OBJECT = 0x001E, 0x001F, 0x0102, 0x000D


def filetime(when):
    epoch = dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc)
    return int((when - epoch).total_seconds() * 10_000_000)


def _fixed(t, v):
    if t == PT_LONG:
        return struct.pack("<iI", v, 0)
    if t == PT_SHORT:
        return struct.pack("<hHI", v, 0, 0)
    if t == PT_BOOLEAN:
        return struct.pack("<II", 1 if v else 0, 0)
    if t == PT_SYSTIME:
        return struct.pack("<Q", filetime(v))
    raise ValueError(t)


def msg_storage(props, kind, codepage="cp1252", recipients=(), attachments=()):
    """One property storage: kind is 'top', 'embedded', 'recip' or 'attach'."""
    header = {
        "top": struct.pack("<8sIIII8s", b"", len(recipients), len(attachments),
                           len(recipients), len(attachments), b""),
        "embedded": struct.pack("<8sIIII", b"", len(recipients), len(attachments),
                                len(recipients), len(attachments)),
        "recip": b"\0" * 8,
        "attach": b"\0" * 8,
    }[kind]
    out = bytearray(header)
    tree = {}
    for t, pid, v in props:
        tag = (pid << 16) | t
        if t in (PT_SHORT, PT_LONG, PT_BOOLEAN, PT_SYSTIME):
            out += struct.pack("<II", tag, 6) + _fixed(t, v)
            continue
        if t == PT_OBJECT:
            tree["__substg1.0_%04X%04X" % (pid, t)] = v
            out += struct.pack("<IIII", tag, 6, 0xFFFFFFFF, 1)
            continue
        if t == PT_UNICODE:
            data = v.encode("utf-16-le")
            size = len(data) + 2
        elif t == PT_STRING8:
            data = v.encode(codepage)
            size = len(data) + 1
        else:
            data = bytes(v)
            size = len(data)
        tree["__substg1.0_%04X%04X" % (pid, t)] = data
        out += struct.pack("<IIII", tag, 6, size, 0)
    tree["__properties_version1.0"] = bytes(out)
    for i, r in enumerate(recipients):
        tree["__recip_version1.0_#%08X" % i] = msg_storage(r, "recip", codepage)
    for i, a in enumerate(attachments):
        a_props, embedded = a if isinstance(a, tuple) else (a, None)
        st = msg_storage(a_props, "attach", codepage)
        if embedded is not None:
            st["__substg1.0_3701000D"] = embedded
        tree["__attach_version1.0_#%08X" % i] = st
    if kind == "top":
        tree["__nameid_version1.0"] = {
            "__substg1.0_00020102": b"",
            "__substg1.0_00030102": b"",
            "__substg1.0_00040102": b"",
        }
    return tree


# ---------------------------------------------------------------------------
# TNEF (winmail.dat, MS-OXTNEF)

def tnef_attr(level, attr_id, data):
    data = bytes(data)
    return struct.pack("<BII", level, attr_id, len(data)) + data + struct.pack("<H", sum(data) & 0xFFFF)


def tnef_date(when):
    return struct.pack("<7H", when.year, when.month, when.day, when.hour, when.minute,
                       when.second, (when.weekday() + 1) % 7)


def _pad4(b):
    return b + b"\0" * ((-len(b)) % 4)


def mapi_props(props):
    out = struct.pack("<I", len(props))
    for t, pid, v in props:
        out += struct.pack("<HH", t, pid)
        if t == PT_LONG:
            out += struct.pack("<i", v)
        elif t == PT_BOOLEAN:
            out += struct.pack("<I", 1 if v else 0)
        elif t == PT_SYSTIME:
            out += struct.pack("<Q", filetime(v))
        elif t in (PT_STRING8, PT_UNICODE, PT_BINARY, PT_OBJECT):
            if t == PT_UNICODE:
                data = v.encode("utf-16-le") + b"\0\0"
            elif t == PT_STRING8:
                data = v.encode("cp1252") + b"\0"
            else:
                data = bytes(v)
            out += struct.pack("<II", 1, len(data)) + _pad4(data)
        else:
            raise ValueError(t)
    return out


def tnef_build(subject, sender, when, rtf, attachments, key=0x0B21):
    """attachments: list of (long_name, short_name, mime, data)."""
    out = struct.pack("<IH", 0x223E9F78, key)
    out += tnef_attr(1, 0x00089006, struct.pack("<I", 0x00010000))
    out += tnef_attr(1, 0x00069007, struct.pack("<II", 1252, 0))
    out += tnef_attr(1, 0x00078008, b"IPM.Microsoft Mail.Note\0")
    out += tnef_attr(1, 0x00018004, subject.encode("cp1252") + b"\0")
    out += tnef_attr(1, 0x00038005, tnef_date(when))
    out += tnef_attr(1, 0x00038006, tnef_date(when))
    out += tnef_attr(1, 0x00068007, b"\x20\0")
    props = [
        (PT_UNICODE, 0x001A, "IPM.Note"),
        (PT_UNICODE, 0x0037, subject),
        (PT_UNICODE, 0x0C1A, sender[0]),
        (PT_UNICODE, 0x0C1F, sender[1]),
        (PT_UNICODE, 0x0C1E, "SMTP"),
        (PT_SYSTIME, 0x0039, when),
        (PT_LONG, 0x3FDE, 1252),
        (PT_BINARY, 0x1009, lzfu_compress(rtf)),
    ]
    out += tnef_attr(1, 0x00069003, mapi_props(props))
    for long_name, short_name, mime, data in attachments:
        out += tnef_attr(2, 0x00069002, struct.pack("<HIhhI", 1, 0xFFFFFFFF, -1, -1, 0))
        out += tnef_attr(2, 0x00018010, short_name.encode("cp1252") + b"\0")
        out += tnef_attr(2, 0x00038013, tnef_date(when))
        out += tnef_attr(2, 0x0006800F, data)
        out += tnef_attr(2, 0x00069005, mapi_props([
            (PT_UNICODE, 0x3707, long_name),
            (PT_UNICODE, 0x3704, short_name),
            (PT_UNICODE, 0x370E, mime),
            (PT_LONG, 0x3705, 1),
            (PT_LONG, 0x0E20, len(data)),
        ]))
    return out


# ---------------------------------------------------------------------------
# Small documents to attach

def make_pdf(title, lines):
    """A one-page PDF in Helvetica with a title and a few lines of text."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    ops = ["BT", "/F1 16 Tf", "56 780 Td", "20 TL", "(%s) Tj" % esc(title), "/F1 11 Tf", "16 TL", "T*", "T*"]
    for line in lines:
        ops.append("(%s) Tj T*" % esc(line))
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        ("<< /Title (%s) /Producer (Carbon copy sample generator) >>" % esc(title)).encode("latin-1"),
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def make_png(width, height, painter):
    """painter(x, y) -> (r, g, b)."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw += bytes(painter(x, y))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def make_docx(title, paragraphs):
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = "".join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % esc(p) for p in [title] + paragraphs)
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>',
        "word/document.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        + body + '</w:body></w:document>',
    }
    return make_zip([(name, text.encode("utf-8")) for name, text in files.items()])


def make_zip(entries, deflate=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED) as z:
        for name, data in entries:
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED
            z.writestr(info, data)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# MIME helpers

def b64_lines(data, width=76):
    s = base64.b64encode(data).decode("ascii")
    return "\r\n".join(s[i:i + width] for i in range(0, len(s), width)) or ""


def qp(data):
    return binascii.b2a_qp(data, istext=True).decode("ascii")


def enc_word(text, charset="utf-8", mode="B"):
    raw = text.encode(charset)
    if mode == "B":
        return "=?%s?B?%s?=" % (charset, base64.b64encode(raw).decode("ascii"))
    out = []
    for b in raw:
        c = chr(b)
        if c == " ":
            out.append("_")
        elif c.isalnum() and b < 128:
            out.append(c)
        else:
            out.append("=%02X" % b)
    return "=?%s?Q?%s?=" % (charset, "".join(out))


def uuencode(name, data):
    lines = ["begin 644 %s" % name]
    for i in range(0, len(data), 45):
        lines.append(binascii.b2a_uu(data[i:i + 45], backtick=True).decode("ascii").rstrip("\n"))
    lines += ["`", "end"]
    return "\n".join(lines)
