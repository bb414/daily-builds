"""The typeface used for page numbers, headers, contents pages and title sheets. It is put inside the
finished PDF, cut down to the letters used, so accents such as the one in "Eliška" survive.
Follows src/model/04-font.js.
"""
import struct
import unicodedata
from pathlib import Path

from .core import SPACES, half_up, js, trim

FOLDER = Path(__file__).resolve().parents[2] / 'vendor' / 'fonts'
CMAP = ('/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'
        '/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n{}\nendcmap\n'
        'CMapName currentdict /CMap defineresource pop\nend\nend')


class TypeFace:
    def __init__(self, data, name):
        self.data, self.name, self.used, self.lost, self.lost_count = data, name, {0: 0}, {}, 0
        self.tables = {tag.decode(): (off, length) for tag, _, off, length in (struct.unpack_from('>4sIII', data, 12 + i * 16) for i in range(self.u16(4)))}
        head, hhea = self.tables['head'][0], self.tables['hhea'][0]
        self.em = self.u16(head + 18)
        self.box = struct.unpack_from('>4h', data, head + 36)
        self.long_loca = self.u16(head + 50) == 1
        self.ascent, self.descent = struct.unpack_from('>2h', data, hhea + 4)
        self.metrics = self.u16(hhea + 34)
        self.glyphs = self.u16(self.tables['maxp'][0] + 4)
        self.map = self.read_cmap()

    def u16(self, at):
        return struct.unpack_from('>H', self.data, at)[0]

    def read_cmap(self):                                    # letter -> glyph, from the format 4 table
        top, out = self.tables['cmap'][0], {}
        for i in range(self.u16(top + 2)):
            s = top + struct.unpack_from('>I', self.data, top + 8 + i * 8)[0]
            if self.u16(s) != 4:
                continue
            segs = self.u16(s + 6) // 2
            for k in range(segs):
                end, start = self.u16(s + 14 + k * 2), self.u16(s + 16 + segs * 2 + k * 2)
                delta, at = self.u16(s + 16 + segs * 4 + k * 2), s + 16 + segs * 6 + k * 2
                skip = self.u16(at)
                for c in range(start, min(end + 1, 0xffff)):
                    g = self.u16(at + skip + (c - start) * 2) if skip else c
                    if (g or not skip) and (g + delta) & 0xffff:
                        out[c] = (g + delta) & 0xffff
            break
        return out

    def advance(self, g):
        return self.u16(self.tables['hmtx'][0] + min(g, self.metrics - 1) * 4)

    def clean(self, text):                                  # letters this face cannot draw become "?"
        out = ''
        for c in unicodedata.normalize('NFC', text):
            if c in '\xa0\u2009\u202f':
                c = ' '
            elif ord(c) not in self.map:
                if trim(c):
                    self.lost[c] = True
                    self.lost_count += 1
                c = '?'
            out += c
        return out

    def width(self, text, size):
        return sum(self.advance(self.map[ord(c)]) for c in self.clean(text)) * size / self.em

    def fit(self, text, size, room):                        # shorten with an ellipsis until it fits
        if self.width(text, size) <= room:
            return text
        while len(text) > 1 and self.width(f'{text.rstrip(SPACES)}…', size) > room:
            text = text[:-1]
        return f'{text.rstrip(SPACES)}…'

    def chop(self, word, size, room):                       # a web address longer than the line has to break somewhere
        out, part, wide = [], '', 0
        for c in unicodedata.normalize('NFC', word):
            step = self.advance(self.map[ord(self.clean(c))])
            if part and (wide + step) * size / self.em > room:
                out.append(part)
                part, wide = '', 0
            part, wide = part + c, wide + step
        return [*out, part]

    def wrap(self, text, size, room):
        lines, line = [], ''
        for word in (part for w in filter(None, js(r'\s+').split(text)) for part in self.chop(w, size, room)):
            longer = f'{line} {word}' if line else word
            if line and self.width(longer, size) > room:
                lines.append(line)
                line = word
            else:
                line = longer
        return lines + [line] if line else lines

    def hex(self, text):
        out = []
        for c in self.clean(text):
            g = self.map[ord(c)]
            self.used[g] = ord(c)
            out.append(f'{g:04x}')
        return f'<{"".join(out)}>'

    def subset(self):
        """Keep the glyph numbers but empty every outline that is not used."""
        glyf, loca = self.tables['glyf'][0], self.tables['loca'][0]

        def at(g):
            return struct.unpack_from('>I', self.data, loca + g * 4)[0] if self.long_loca else self.u16(loca + g * 2) * 2
        keep, queue = set(self.used), list(self.used)
        while queue:                                        # accented letters are built from parts
            g = queue.pop()
            p, more = glyf + at(g), True
            if at(g + 1) == at(g) or self.u16(p) < 0x8000:
                continue
            p += 10
            while more:
                flags, part = struct.unpack_from('>2H', self.data, p)
                if part not in keep:
                    keep.add(part)
                    queue.append(part)
                p += 4 + (4 if flags & 1 else 2) + (2 if flags & 8 else 4 if flags & 0x40 else 8 if flags & 0x80 else 0)
                more = flags & 0x20
        outlines, places = bytearray(), []
        for g in range(self.glyphs):
            places.append(len(outlines))
            if g in keep:
                outlines += self.data[glyf + at(g):glyf + at(g + 1)]
                outlines += bytes(-len(outlines) % 4)
        places.append(len(outlines))

        def table(tag):
            off, length = self.tables[tag]
            return self.data[off:off + length]
        head = bytearray(table('head'))
        struct.pack_into('>h', head, 50, 1)
        want = {'cmap': table('cmap'), 'glyf': bytes(outlines), 'head': bytes(head), 'hhea': table('hhea'), 'hmtx': table('hmtx'), 'loca': struct.pack(f'>{len(places)}I', *places), 'maxp': table('maxp')}
        directory, body, off = struct.pack('>I4H', 0x10000, len(want), 64, 2, len(want) * 16 - 64), b'', 12 + len(want) * 16
        for tag, d in want.items():
            padded = d + bytes(-len(d) % 4)
            directory += struct.pack('>4s3I', tag.encode(), sum(struct.unpack(f'>{len(padded) // 4}I', padded)) & 0xffffffff, off + len(body), len(d))
            body += padded
        return directory + body

    def embed(self, out):
        """Write the font into a PDF being built and return a reference to it."""
        k, used, name = 1000 / self.em, sorted(self.used.items()), '/OPPFAC+' + self.name
        desc = out.add({'/Type': '/FontDescriptor', '/FontName': name, '/Flags': 32, '/FontBBox': [half_up(b * k) for b in self.box], '/ItalicAngle': 0,
                        '/Ascent': half_up(self.ascent * k), '/Descent': half_up(self.descent * k), '/CapHeight': 700, '/StemV': 90, '/FontFile2': out.add(out.packed(self.subset()))})
        cid = out.add({'/Type': '/Font', '/Subtype': '/CIDFontType2', '/BaseFont': name, '/CIDSystemInfo': {'/Registry': b'Adobe', '/Ordering': b'Identity', '/Supplement': 0},
                       '/FontDescriptor': desc, '/DW': 500, '/W': [v for g, _ in used for v in (g, [half_up(self.advance(g) * k)])], '/CIDToGIDMap': '/Identity'})
        rows = [f'<{g:04x}> <{c:04x}>' for g, c in used if g]
        blocks = [rows[i:i + 100] for i in range(0, len(rows), 100)]
        cmap = CMAP.format('\n'.join(f'{len(b)} beginbfchar\n{chr(10).join(b)}\nendbfchar' for b in blocks))
        return out.add({'/Type': '/Font', '/Subtype': '/Type0', '/BaseFont': name, '/Encoding': '/Identity-H', '/DescendantFonts': [cid], '/ToUnicode': out.add(out.packed(cmap.encode()))})


def faces():
    """A fresh pair, because each one remembers which letters it has used."""
    return {'text': TypeFace((FOLDER / 'HankenGrotesk-text.ttf').read_bytes(), 'HankenGrotesk-Medium'), 'bold': TypeFace((FOLDER / 'HankenGrotesk-bold.ttf').read_bytes(), 'HankenGrotesk-Bold')}
