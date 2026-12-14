"""Synthetic camera RAW files, laid out the way cameras lay them out, for the tests.

Real RAW files are large and carry makers' copyrighted data, so these are built here:
the same containers and the same places for the JPEG preview, with made-up pixels.
"""

import io
import struct


def jpeg(size, colour=(80, 140, 200), quality=85):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, colour)
    d = ImageDraw.Draw(im)
    w, h = size
    d.rectangle([w // 4, h // 4, w // 2, h // 2], fill=(230, 200, 60))
    d.line([0, h - 1, w - 1, 0], fill=(20, 20, 20), width=max(1, w // 100))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def lossless_jpeg(width, height, n=4000):
    """Looks like a camera's lossless-JPEG RAW strip: SOF3, which browsers cannot open."""
    sof = b"\xff\xc3" + struct.pack(">HBHHB", 11, 14, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + sof + bytes((i * 37) % 251 for i in range(n)) + b"\xff\xd9"


class Tiff:
    """A minimal little-endian TIFF writer that can lay out several directories."""

    def __init__(self, magic=42):
        self.magic = magic
        self.dirs = []      # list of lists of (tag, type, values or bytes)
        self.blobs = []     # (key, bytes)

    def ifd(self, entries):
        self.dirs.append(entries)
        return len(self.dirs) - 1

    def build(self, chain=(0,)):
        size = {1: 1, 2: 1, 3: 2, 4: 4, 7: 1, 13: 4}
        pos = 8
        at_dir, at_val, at_blob = {}, {}, {}
        for i, entries in enumerate(self.dirs):
            at_dir[i] = pos
            pos += 2 + 12 * len(entries) + 4
            for k, (tag, typ, val) in enumerate(entries):
                n = len(val) if isinstance(val, (bytes, list)) else 1
                if typ == 2:
                    n = len(val) + 1
                if size[typ] * n > 4 and not callable(val):
                    at_val[(i, k)] = pos
                    pos += size[typ] * n + (size[typ] * n) % 2
        for key, data in self.blobs:
            at_blob[key] = pos
            pos += len(data) + len(data) % 2
        out = bytearray(pos)
        out[0:8] = b"II" + struct.pack("<HI", self.magic, 8)

        def resolve(v):
            if isinstance(v, tuple) and v[0] == "dir":
                return at_dir[v[1]]
            if isinstance(v, tuple) and v[0] == "blob":
                return at_blob[v[1]]
            return v

        for i, entries in enumerate(self.dirs):
            o = at_dir[i]
            struct.pack_into("<H", out, o, len(entries))
            for k, (tag, typ, val) in enumerate(sorted(entries, key=lambda e: e[0])):
                kk = entries.index((tag, typ, val))
                if typ == 2:
                    raw = val.encode("ascii") + b"\x00"
                elif typ in (1, 7):
                    raw = bytes(val)
                else:
                    vals = [resolve(v) for v in (val if isinstance(val, list) else [val])]
                    fmt = {3: "<H", 4: "<I", 13: "<I"}[typ]
                    raw = b"".join(struct.pack(fmt, v) for v in vals)
                count = len(raw) // size[typ]
                e = o + 2 + 12 * k
                struct.pack_into("<HHI", out, e, tag, typ, count)
                if len(raw) <= 4:
                    out[e + 8:e + 8 + len(raw)] = raw
                else:
                    struct.pack_into("<I", out, e + 8, at_val[(i, kk)])
                    out[at_val[(i, kk)]:at_val[(i, kk)] + len(raw)] = raw
            nxt = at_dir[chain[chain.index(i) + 1]] if i in chain and chain.index(i) + 1 < len(chain) else 0
            struct.pack_into("<I", out, o + 2 + 12 * len(entries), nxt)
        for key, data in self.blobs:
            out[at_blob[key]:at_blob[key] + len(data)] = data
        return bytes(out)


def dng_with_preview(orientation=6):
    """Like a DNG or NEF: a small thumbnail in IFD0, and in its SubIFDs a 1600 x 1200
    JPEG preview and the RAW data itself (a bigger lossless JPEG that must be skipped)."""
    t = Tiff()
    preview = jpeg((1600, 1200))
    raw = lossless_jpeg(6000, 4000)
    thumb = jpeg((160, 120))
    t.blobs = [("preview", preview), ("raw", raw), ("thumb", thumb)]
    t.ifd([
        (0x00FE, 4, 1), (0x010F, 2, "Korvo"), (0x0110, 2, "Korvo Z6"), (0x0112, 3, orientation),
        (0x0201, 4, ("blob", "thumb")), (0x0202, 4, len(thumb)),
        (0x014A, 13, [("dir", 1), ("dir", 2)]), (0xA431, 2, "3041187"),
    ])
    t.ifd([(0x00FE, 4, 1), (0x0103, 3, 7), (0x0111, 4, ("blob", "preview")), (0x0117, 4, len(preview))])
    t.ifd([(0x00FE, 4, 0), (0x0103, 3, 7), (0x0111, 4, ("blob", "raw")), (0x0117, 4, len(raw))])
    return t.build()


def rw2_with_jpg_from_raw():
    """Like a Panasonic RW2: magic 0x55, the JPEG stored whole in tag 0x002E of IFD0."""
    t = Tiff(magic=0x55)
    big = jpeg((1200, 800), colour=(60, 120, 60))
    t.ifd([(0x002E, 7, big), (0x010F, 2, "Pana"), (0x0110, 2, "PX-1")])
    return t.build()


def cr3_with_prvw():
    """Like a Canon CR3: ISO boxes, the preview JPEG in a box marked PRVW."""
    pv = jpeg((1620, 1080), colour=(150, 90, 60))
    ftyp = struct.pack(">I", 24) + b"ftypcrx " + struct.pack(">I", 1) + b"crx isom"
    prvw = b"PRVW" + bytes(8) + struct.pack(">HH", 1620, 1080) + struct.pack(">I", len(pv)) + pv
    uuid = struct.pack(">I", 8 + 16 + len(prvw)) + b"uuid" + bytes(16) + prvw
    return ftyp + uuid + struct.pack(">I", 16) + b"mdat" + bytes(8)


def raw_without_preview():
    """A RAW file whose only image is the lossless RAW data: nothing a browser can show."""
    t = Tiff()
    raw = lossless_jpeg(4000, 3000)
    t.blobs = [("raw", raw)]
    t.ifd([(0x010F, 2, "Old"), (0x0103, 3, 7), (0x0111, 4, ("blob", "raw")), (0x0117, 4, len(raw))])
    return t.build()


ALL = {
    "DSC_0101.DNG": dng_with_preview,
    "P1000042.RW2": rw2_with_jpg_from_raw,
    "IMG_0007.CR3": cr3_with_prvw,
    "DSC_0001.NEF": raw_without_preview,
}
