"""Plain covers and pictures sized for the reader, done as the browser app does them, when Pillow is installed.

Pillow is optional: without it books are made without a drawn cover and pictures are left as they are.
"""

import io

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ImportError:  # Pillow is optional
    Image = ImageDraw = ImageFont = ImageOps = None

from .compat import utf16_units
from .core import READER_IMAGES
from .pictures import picture_plan

CLOTHS = ['#6d2a33', '#26365a', '#24504a', '#5b4a26', '#4a2f4f', '#4f5d66', '#3b5a2c', '#2b4466', '#6a3247']
GOLD = (0xd8, 0xc6, 0x8e)
PICTURE_CHOICES = ['keep', 'reader', 'small', 'grey']
HUGE_WORDING = 'Pictures under Take away shrinks them to reader size when the book is made.'
SHRUNK_TO = {'reader': 'reader size', 'small': 'the smallest size', 'grey': 'reader size, in shades of grey'}


def have_pillow():
    return Image is not None


def hash_str(s):
    """The page's own small string hash, used to pick a cloth colour that stays the same."""
    x = 0
    for c in utf16_units(s):
        x = (x * 31 + c) & 0xFFFFFFFF
    return x


def cover_style(book):
    return hash_str(book.meta['title'] or book.file_name) % len(CLOTHS)


def _font(px):
    try:
        return ImageFont.load_default(size=max(1, int(px)))
    except TypeError:  # Pillow before 10.1 has only a small bitmap font
        return ImageFont.load_default()


def _width(draw, text, font):
    left, _, right, _ = draw.textbbox((0, 0), text, font=font)
    return right - left


def draw_cover(book, w=1000, h=1600, style=None, for_file=True):
    """A plain cover with the title and author on cloth, as JPEG bytes; None without Pillow.

    The weave of the cloth is only drawn for the screen: in the file it would triple the size of the picture.
    """
    if Image is None:
        return None
    style = cover_style(book) if style is None else style
    cloth = CLOTHS[int(style) % len(CLOTHS)] if isinstance(style, (int, float)) and style == style else CLOTHS[0]
    img = Image.new('RGB', (w, h), cloth)
    # cloth weave and a lit edge from the top left
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    if not for_file:
        weave = ImageDraw.Draw(layer)
        for x in range(0, w, 3):
            weave.line([(x, 0), (x, h)], fill=(255, 255, 255, 13))
    small = Image.new('RGBA', (16, 16))
    for y in range(16):
        for x in range(16):
            t = (x + y) / 30
            small.putpixel((x, y), (255, 255, 255, int(31 * (1 - 2 * t))) if t < 0.5 else (0, 0, 0, int(18 * (2 * t - 1))))
    layer = Image.alpha_composite(layer, small.resize((w, h), Image.BILINEAR))
    img = Image.alpha_composite(img.convert('RGBA'), layer).convert('RGB')
    g = ImageDraw.Draw(img)
    u = w / 100
    g.rectangle([u * 6, u * 6, w - u * 6, h - u * 6], outline=GOLD, width=max(1, int(u * 0.5)))
    # the title, as large as fits
    title = book.meta['title'] or 'Untitled'
    room = w - u * 24
    size = u * 13

    def wrap(px):
        font = _font(px)
        lines, cur = [], ''
        for word in title.split():
            t = cur + ' ' + word if cur else word
            if _width(g, t, font) > room and cur:
                lines.append(cur)
                cur = word
            else:
                cur = t
        if cur:
            lines.append(cur)
        return lines, font
    while True:
        lines, font = wrap(size)
        size *= 0.92
        if not ((len(lines) * size * 1.12 > h * 0.5 or any(_width(g, ln, font) > room for ln in lines)) and size > u * 4):
            break
    y = h * 0.16
    for ln in lines:
        g.text((u * 12, y), ln, font=font, fill=GOLD)
        y += size * 1.15
    g.rectangle([u * 12, y + u * 3, u * 28, y + u * 3.8], fill=GOLD)
    if book.meta['series']:
        series = book.meta['series'] + (', ' + book.meta['seriesIndex'] if book.meta['seriesIndex'] else '')
        g.text((u * 12, y + u * 7), series, font=_font(u * 4.2), fill=GOLD)
    who = ', '.join(a['name'] for a in book.meta['authors'])
    if who:
        g.text((u * 12, h - u * 20), who, font=_font(u * 5.6), fill=GOLD)
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=85)
    return out.getvalue()


def convert_picture(data, mime, plan):
    """A picture made to a plan from picture_plan: a dict with bytes, mime, width and height, or None if it cannot be opened."""
    if Image is None:
        return None
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            upright = ImageOps.exif_transpose(im)
            w, h = plan.get('width') or im.width, plan.get('height') or im.height
            if upright.size != im.size:
                # a phone photo stored on its side: the plan's sides change places with the picture's
                w, h = h, w
            size = (max(1, int(w)), max(1, int(h)))
            frame = upright.convert('RGBA')
            if frame.size != size:
                frame = frame.resize(size, Image.LANCZOS)
            jpeg = plan['mime'] == 'image/jpeg'
            if jpeg:
                # JPEG has no see-through parts: they go white, as on paper
                page = Image.new('RGBA', size, (255, 255, 255, 255))
                page.alpha_composite(frame)
                frame = page.convert('RGB')
            if plan.get('grey'):
                frame = frame.convert('L' if jpeg else 'LA')
            out = io.BytesIO()
            if jpeg:
                frame.save(out, 'JPEG', quality=int(round(plan['quality'] * 100)), optimize=True)
            else:
                frame.save(out, 'PNG', optimize=True)
            return {'bytes': out.getvalue(), 'mime': plan['mime'], 'width': size[0], 'height': size[1]}
    except Exception:
        return None


def picture_for(book, key, preset):
    """The converted copy of one picture to use in the made book, or None to keep the picture as it is."""
    r = book.resources[key]
    plan = picture_plan(r, preset, key == book.cover)
    if not plan['convert'] or Image is None:
        return None
    c = convert_picture(r['bytes'], r['mime'], plan)
    # flat graphics often come out smaller as PNG than as JPEG: try both and keep the smaller
    if r['mime'] == 'image/png' and plan['mime'] == 'image/jpeg':
        alt = convert_picture(r['bytes'], r['mime'], dict(plan, mime='image/png'))
        if alt and (not c or len(alt['bytes']) < len(c['bytes'])):
            c = alt
    # a conversion is used when the reader needs it, when it is smaller, or when it is a much smaller picture for not many more bytes
    smaller = plan['width'] and r['width'] and plan['width'] < r['width']
    if c and r['mime'] in READER_IMAGES and len(c['bytes']) >= len(r['bytes']) and not (smaller and len(c['bytes']) < len(r['bytes']) * 1.5):
        c = None
    return c


def pictures_for(book, preset='reader'):
    """Converted copies of the pictures that need it for this preset, as the browser makes them.

    Returns (images, stats): stats has the bytes of the pictures before and after, and how many pictures the preset
    would have converted (they are left as they are without Pillow).
    """
    images = {}
    stats = {'before': 0, 'after': 0, 'wanted': 0}
    for k, r in book.resources.items():
        if k == book.cover and (book.own_cover or (book.make_cover and have_pillow())):
            continue
        if picture_plan(r, preset, k == book.cover)['convert']:
            stats['wanted'] += 1
        c = picture_for(book, k, preset)
        stats['before'] += len(r['bytes'])
        stats['after'] += len(c['bytes']) if c else len(r['bytes'])
        if c:
            images[k] = c
    return images, stats


def prepare(book, pictures='reader'):
    """What the browser does to a book on its pile before making it: a cover style, and wording for what it will mend."""
    book.cover_style = cover_style(book)
    book.shrink = True
    if not book.unreadable and not book.cover:
        book.make_cover = True
        if have_pillow():
            for i in book.issues:
                if i['code'] == 'no-cover':
                    i['fixed'] = True
                    i['detail'] = 'Your library would have shown a grey placeholder. A plain cover with the title and author is made for it.'
    for i in book.issues:
        if i['code'] == 'huge-pictures':
            i['fixed'] = pictures != 'keep' and have_pillow()
            one = len(i.get('list') or []) == 1
            if i['fixed']:
                then = '%s shrunk to %s when the book is made.' % ('It is' if one else 'They are', SHRUNK_TO.get(pictures, 'reader size'))
            elif have_pillow():
                then = 'Make the book with --pictures reader to shrink %s to reader size.' % ('it' if one else 'them')
            else:
                then = '%s be shrunk to reader size when the book is made once Pillow is installed (pip install Pillow).' % ('It can' if one else 'They can')
            i['detail'] = i['detail'].replace(HUGE_WORDING, then, 1)
        if i['code'] == 'odd-pictures' and have_pillow():
            i['fixed'] = True
            i['detail'] = i['detail'].replace('when the book is made in a browser that can open them.', 'when the book is made, if they can be opened.', 1)
    return book
