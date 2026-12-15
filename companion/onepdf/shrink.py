"""Making it fit. Every picture is tried at seven strengths, then the gentlest mix that gets the whole
file under the limit is chosen: one common strength first, then the spare room is spent on putting
quality back where the most paper will show it. The choosing follows src/model/10-shrink.js exactly;
the pictures themselves are read, resized and written by Pillow.
"""
import struct
import warnings
import zlib
from io import BytesIO

from PIL import Image, ImageChops, ImageFilter
from pypdf.generic import EncodedStreamObject, NameObject

from .core import deep, get, half_up

# dots per inch kept, JPEG quality
LEVELS = [None, (300, 85), (220, 80), (180, 74), (150, 66), (125, 56), (105, 46), (90, 36)]
GENTLE = 2                                                  # the furthest a page marked "keep sharp" goes


def choose(pictures, room):
    """pictures: [{sizes: [bytes at each strength], area, keep}]; room: bytes they may take together."""
    top, best = len(LEVELS) - 1, [cheapest(p['sizes']) for p in pictures]

    def at(i, level):                                       # a fax page has one strength only
        return best[i][min(level, GENTLE if pictures[i].get('keep') else top, len(best[i]) - 1)]

    def total(level):
        return sum(p['sizes'][at(i, level)] for i, p in enumerate(pictures))
    level = 0
    while level < top and total(level) > room:
        level += 1
    pick, used = [at(i, level) for i in range(len(pictures))], total(level)
    if used > room:
        return {'pick': pick, 'level': level, 'fits': False, 'used': used}
    while True:                                             # spend what is left, worst and largest first
        go, gain = -1, 0
        for i, p in enumerate(pictures):
            if not pick[i]:
                continue
            lighter = best[i][pick[i] - 1]
            worth = pick[i] * p['area']
            if lighter != pick[i] and used + p['sizes'][lighter] - p['sizes'][pick[i]] <= room and worth > gain:
                go, gain = i, worth
        if go < 0:
            return {'pick': pick, 'level': level, 'fits': True, 'used': used}
        lighter = best[go][pick[go] - 1]
        used += pictures[go]['sizes'][lighter] - pictures[go]['sizes'][pick[go]]
        pick[go] = lighter


def cheapest(sizes):
    """For each strength, the gentlest one that is no bigger: a stronger setting that saves nothing is never used."""
    out = [0]
    for i in range(1, len(sizes)):
        out.append(i if sizes[i] < sizes[out[i - 1]] * 0.97 else out[i - 1])
    return out


def word(dpi):
    """How a scan at this many dots per inch looks on paper."""
    return 'sharp' if dpi >= 190 else 'clear' if dpi >= 140 else 'readable' if dpi >= 110 else 'soft'


def target(w, h, dpi, level):
    """The size a picture needs at this strength, given the dots per inch it is shown at."""
    k = min(1, LEVELS[level][0] / dpi)
    return (w, h) if k > 0.92 else (max(1, half_up(w * k)), max(1, half_up(h * k)))


# ---- pictures already inside a PDF ---------------------------------------------------------------

MOST_PIXELS = 120_000_000
Image.MAX_IMAGE_PIXELS = MOST_PIXELS // 2                   # Pillow warns at this many and refuses twice as many
warnings.simplefilter('ignore', Image.DecompressionBombWarning)
PICTURE_CODECS = ('/DCTDecode', '/JPXDecode', '/CCITTFaxDecode', '/JBIG2Decode')
SHORT_NAMES = {'/DCT': '/DCTDecode', '/CCF': '/CCITTFaxDecode', '/Fl': '/FlateDecode'}


def colour_space(v):
    """(channels, None) or (1, (base channels, palette bytes)); None for one best left alone."""
    v = deep(v)
    plain = {'/DeviceGray': 1, '/G': 1, '/CalGray': 1, '/DeviceRGB': 3, '/RGB': 3, '/CalRGB': 3, '/DeviceCMYK': 4, '/CMYK': 4}
    if isinstance(v, NameObject):
        return (plain[v], None) if v in plain else None
    if not isinstance(v, list) or not v:
        return None
    if v[0] in ('/CalGray', '/CalRGB'):
        return plain[v[0]], None
    if v[0] == '/ICCBased':
        n = get(v[1], '/N')
        return (n, None) if n in (1, 3, 4) else None
    if v[0] in ('/Indexed', '/I') and len(v) > 3:
        base = colour_space(v[1])
        if base and not base[1] and base[0] != 4:
            return 1, (base[0], v[3].get_data() if hasattr(v[3], 'get_data') else v[3].original_bytes)
    return None


class Picture:
    """One picture from a source file, with everything needed to decode it held directly, so the slow
    work can be shared between threads without touching the file again."""

    def __init__(self, stream):
        self.raw, self.w, self.h = stream._data, int(get(stream, '/Width', 0)), int(get(stream, '/Height', 0))
        self.stencil = bool(get(stream, '/ImageMask'))
        self.bits = 1 if self.stencil else int(get(stream, '/BitsPerComponent', 8))
        names = deep(get(stream, '/Filter', []))
        self.filters = [SHORT_NAMES.get(n, str(n)) for n in (names if isinstance(names, list) else [names])]
        self.codec = self.filters[-1] if self.filters and self.filters[-1] in PICTURE_CODECS else ''
        self.space = (1, None) if self.stencil else colour_space(get(stream, '/ColorSpace'))
        decode = deep(get(stream, '/Decode'))
        self.plain = not decode or all(v == i % 2 for i, v in enumerate(decode))
        self.masked, self.soft = '/Mask' in stream, '/SMask' in stream
        self.held = EncodedStreamObject()
        self.held._data = self.raw
        for k in ('/Filter', '/DecodeParms', '/Width', '/Height'):
            if k in stream:
                self.held[NameObject(k)] = deep(stream[k])

    def open(self, quick=False):
        """The picture in greys or RGB, or None for a kind best left exactly as it is. quick: a
        smaller copy of a photo is enough, and so are kinds that are only looked at, never changed."""
        if self.w < 1 or self.h < 1 or self.w * self.h > MOST_PIXELS or self.codec == '/JBIG2Decode':
            return None
        try:
            if self.codec:
                im = Image.open(BytesIO(self.raw if self.filters == ['/DCTDecode'] else self.held.get_data()))
            elif self.space:
                im = self.unpack()
            else:
                return None
            if quick and self.codec == '/DCTDecode':
                im.draft('L', (960, 960))
                im = im.convert('L')
            if im.mode == 'CMYK':                           # Pillow takes it that the inks are stored upside down
                im = (ImageChops.invert(im) if self.plain else im).convert('RGB')
            elif quick and not self.plain:
                im = ImageChops.invert(im.convert('L'))
            if im.mode not in ('1', 'L', 'P', 'RGB'):
                return None
            im.load()
            return im if im.mode in ('L', 'RGB') else im.convert('RGB' if im.mode == 'P' else 'L')
        except Exception:                                   # a damaged picture is left as it is, not a reason to stop
            return None

    def unpack(self):
        n, palette = self.space
        parms = get(self.held, '/DecodeParms')
        parms = parms[0] if isinstance(parms, list) else parms
        colours = None
        if palette:
            colours = palette[1] if palette[0] == 3 else bytes(v for v in palette[1] for _ in range(3))
        if self.filters == ['/FlateDecode'] and get(parms, '/Predictor', 1) >= 10 and self.bits <= 8:
            def chunk(tag, body):                           # the same bytes a PNG holds, so let Pillow read them as one
                return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body))
            head = struct.pack('>2I5B', self.w, self.h, self.bits, 3 if palette else 2 if n == 3 else 0, 0, 0, 0)
            return Image.open(BytesIO(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', head) + (chunk(b'PLTE', colours[:768]) if palette else b'') + chunk(b'IDAT', self.raw) + chunk(b'IEND', b'')))
        data, bits = self.held.get_data(), self.bits
        if bits == 16:
            data, bits = data[::2], 8
        row = (self.w * n * bits + 7) // 8
        if len(data) < row * self.h // 2 or n == 4 or (n == 3 and bits != 8):
            raise ValueError('not enough picture')
        data = data[:row * self.h].ljust(row * self.h, b'\0')
        mode, raw = ('RGB', 'RGB') if n == 3 else ('P', f'P;{bits}' if bits < 8 else 'P') if palette else ('1', '1') if bits == 1 else ('L', f'L;{bits}' if bits < 8 else 'L')
        im = Image.frombytes(mode, (self.w, self.h), data, 'raw', raw)
        if palette:
            im.putpalette(colours[:768])
        return im


def ladder(pic, dpi, want):
    """Every strength of one picture, [{raw, dict, dpi}], the first being the picture as it is, and
    whether it is free of colour. want: {grey, mono, colour}. A dict of None means "keep the one it has".
    """
    steps, plain = [{'raw': pic.raw, 'dict': None, 'dpi': dpi}], pic.space == (1, None)
    if pic.stencil:
        return steps, plain
    if not pic.codec and pic.bits == 1 and pic.space == (1, None) and pic.plain and not pic.soft:
        im = pic.open()                                     # already black and white: fax coding loses nothing
        if im:
            raw, d = fax(im)
            if len(raw) < len(pic.raw):
                steps[0] = {'raw': raw, 'dict': d, 'dpi': dpi}
        return steps, plain
    inks = pic.space == (4, None)
    if (len(pic.raw) < 5000 and not want['grey']) or pic.masked or not (pic.plain or inks) or pic.codec == '/CCITTFaxDecode' or (pic.codec == '/DCTDecode' and (not pic.space or pic.space[1])):
        return steps, plain
    im = pic.open()
    if not im:
        return steps, plain
    colour = im.mode == 'RGB' and (want['colour'] or has_colour(im)) and not want['grey']
    tinted, im = not is_grey(im), im if colour else im.convert('L')
    if want['mono'] and not colour and not pic.soft and looks_like_text(im):
        k = min(1, 300 / dpi)
        small = im.resize((max(1, half_up(pic.w * k)), max(1, half_up(pic.h * k))), Image.BOX)
        raw, d = fax(threshold(small))
        return [{'raw': raw, 'dict': d, 'dpi': dpi * k}], True

    def step(w, h, quality):
        shown, out = dpi * w / pic.w, BytesIO()
        small = im if (w, h) == im.size else im.resize((w, h), Image.BOX)
        small.save(out, 'JPEG', quality=quality, optimize=True, subsampling=2, dpi=(half_up(shown),) * 2)
        return {'raw': out.getvalue(), 'dict': {**image_dict(w, h, 3 if colour else 1), '/Filter': '/DCTDecode'}, 'dpi': shown}
    if tinted and want['grey']:                             # no colour may stay, even where nothing needs shrinking
        steps[0] = step(pic.w, pic.h, 88)
    return steps + [step(*target(pic.w, pic.h, dpi, level), LEVELS[level][1]) for level in range(1, len(LEVELS))], not colour


def image_dict(w, h, channels, bits=8):
    return {'/Type': '/XObject', '/Subtype': '/Image', '/Width': w, '/Height': h, '/ColorSpace': {1: '/DeviceGray', 3: '/DeviceRGB', 4: '/DeviceCMYK'}[channels], '/BitsPerComponent': bits}


def fax(im):
    """Group 4 fax data for a black and white picture, and the dictionary that goes with it."""
    im = ImageChops.invert(im.convert('L')).convert('1', dither=Image.Dither.NONE)       # ink as ones, which is what fax coding is good at
    w, h = im.size
    out = BytesIO()
    im.save(out, 'TIFF', compression='group4', strip_size=(w + 7) // 8 * h)
    with Image.open(out) as made:
        (at,), (n,) = made.tag_v2[273], made.tag_v2[279]
    return out.getvalue()[at:at + n], {**image_dict(w, h, 1, 1), '/Filter': '/CCITTFaxDecode', '/DecodeParms': {'/K': -1, '/Columns': w, '/Rows': h}}


# ---- looking at pictures -------------------------------------------------------------------------

def is_grey(im):
    """Is every single pixel a pure grey?"""
    r, g, b = im.convert('RGB').split()
    return im.mode == 'L' or not (ImageChops.difference(r, g).getbbox() or ImageChops.difference(g, b).getbbox())


def has_colour(im):
    """Is this really a colour picture, or a black and white page the scanner saved in colour?"""
    if im.mode != 'RGB':
        return False
    data, step = im.tobytes(), max(1, im.width * im.height // 60000) * 3
    spread = [max(p) - min(p) for p in zip(data[::step], data[1::step], data[2::step])]
    return sum(1 for s in spread if s > 34) / len(spread) > 0.0015


def small_grey(im, side=480):
    """Average a picture down to at most `side` pixels on its long edge."""
    k = max(1, max(im.size) / side)
    return im.convert('L').resize((max(1, half_up(im.width / k)), max(1, half_up(im.height / k))), Image.BOX)


def looks_like_text(im):
    """Plain text on paper has few in-between greys; photographs are full of them."""
    hist = small_grey(im, 700).histogram()
    coarse = [sum(hist[i:i + 16]) for i in range(0, 256, 16)]
    peak = max(range(16), key=coarse.__getitem__)
    return peak >= 9 and sum(coarse[peak - 1:peak + 2]) / sum(coarse) > 0.72


def threshold(grey):
    """Black or white by comparing each pixel with the average of its neighbourhood."""
    limit = grey.filter(ImageFilter.BoxBlur(max(8, half_up(grey.width / 60)))).point([max(0, half_up(v * 0.82 - 2)) for v in range(256)])
    black = ImageChops.subtract(limit, grey).point([255] + [0] * 255)
    return ImageChops.lighter(black, black.filter(ImageFilter.RankFilter(3, 1)))     # drop lone specks
