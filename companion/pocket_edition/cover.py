"""Plain covers and picture conversion, done as the browser app does them, when Pillow is installed.

Pillow is optional: without it books are made without a drawn cover and pictures are left as they are.
"""

import io

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow is optional
    Image = ImageDraw = ImageFont = None

from .compat import utf16_units

CLOTHS = ['#6d2a33', '#26365a', '#24504a', '#5b4a26', '#4a2f4f', '#4f5d66', '#3b5a2c', '#2b4466', '#6a3247']
GOLD = (0xd8, 0xc6, 0x8e)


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


def draw_cover(book, w=1000, h=1600, style=None):
    """A plain cover with the title and author on cloth, as JPEG bytes; None without Pillow."""
    if Image is None:
        return None
    cloth = CLOTHS[(cover_style(book) if style is None else style) % len(CLOTHS)]
    img = Image.new('RGB', (w, h), cloth)
    # cloth weave and a lit edge from the top left
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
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
        if not ((len(lines) * size * 1.12 > h * 0.5 or any(_width(g, ln, font) > room for ln in lines)) and size > u * 4):
            break
        size *= 0.92
    y = h * 0.16
    for ln in lines:
        g.text((u * 12, y), ln, font=font, fill=GOLD)
        y += size * 1.15
    g.rectangle([u * 12, y + u * 5, u * 28, y + u * 5.8], fill=GOLD)
    if book.meta['series']:
        series = book.meta['series'] + (', ' + book.meta['seriesIndex'] if book.meta['seriesIndex'] else '')
        g.text((u * 12, y + u * 7), series, font=_font(u * 4.2), fill=GOLD)
    who = ', '.join(a['name'] for a in book.meta['authors'])
    if who:
        g.text((u * 12, h - u * 20), who, font=_font(u * 5.6), fill=GOLD)
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=90)
    return out.getvalue()


def convert_image(data, mime, max_side=1600):
    """A picture readers can show, no more than max_side on its long side: dict with bytes, mime, width, height, or None."""
    if Image is None:
        return None
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            scale = min(1, max_side / max(im.width, im.height))
            size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
            keep_png = mime == 'image/png'
            frame = im.convert('RGBA' if keep_png else 'RGB')
            if size != frame.size:
                frame = frame.resize(size, Image.LANCZOS)
            out = io.BytesIO()
            if keep_png:
                frame.save(out, 'PNG', optimize=True)
            else:
                frame.save(out, 'JPEG', quality=86)
            return {'bytes': out.getvalue(), 'mime': 'image/png' if keep_png else 'image/jpeg', 'width': size[0], 'height': size[1]}
    except Exception:
        return None


def prepare(book):
    """What the browser does to a book on its pile before making it: a cover style, and wording for what it will mend."""
    book.cover_style = cover_style(book)
    if have_pillow() and not book.unreadable and not book.cover:
        for i in book.issues:
            if i['code'] == 'no-cover':
                i['fixed'] = True
                i['detail'] = 'Your library would have shown a grey placeholder. A plain cover with the title and author is made for it.'
    if have_pillow():
        for i in book.issues:
            if i['code'] == 'huge-pictures':
                i['fixed'] = True
                i['detail'] += ' They are shrunk when the book is made.'
            if i['code'] == 'odd-pictures':
                i['fixed'] = True
                i['detail'] = i['detail'].replace('when the book is made in a browser that can open them.', 'when the book is made, if they can be opened.', 1)
    return book


def pictures_for(book):
    """Converted copies of the pictures readers cannot show or that are far too big, as the browser makes them."""
    images = {}
    if Image is None:
        return images
    for k, r in book.resources.items():
        odd = r['mime'] not in ('image/jpeg', 'image/png', 'image/gif', 'image/svg+xml')
        huge = r['width'] * r['height'] > 4.2e6 or len(r['bytes']) > 1.5e6
        if odd or (huge and 'svg' not in r['mime']):
            c = convert_image(r['bytes'], r['mime'], 1600)
            if c:
                images[k] = c
    return images
