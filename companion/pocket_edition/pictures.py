"""Pictures: how big they need to be for the screen they are going to (55-pictures.js)."""

import math

from .compat import js_round, num_str
from .core import READER_IMAGES

PICTURE_PRESETS = {
    'keep': {'label': 'As they are', 'note': 'Only pictures a reader cannot show are converted.', 'max': math.inf, 'quality': 0.9},
    'reader': {'label': 'Reader size', 'note': 'No side longer than 1,600 pixels, which is more than a six- or seven-inch screen shows.',
               'max': 1600, 'quality': 0.82},
    'small': {'label': 'Smallest', 'note': 'No side longer than 1,000 pixels, for email limits and phones short of space.', 'max': 1000,
              'quality': 0.7},
    'grey': {'label': 'Black and white', 'note': 'Reader size, in shades of grey: most e-ink screens show no colour anyway. The cover '
             'keeps its colour for your library.', 'max': 1600, 'quality': 0.8, 'grey': True},
}


def _size(v):
    """A picture's width or height as a number, 0 when it is missing or not a number."""
    return v if isinstance(v, (int, float)) and v == v and v else 0


def picture_plan(r, preset_name, is_cover):
    """What should happen to one picture: nothing, or a new size, kind and quality."""
    p = (PICTURE_PRESETS.get(preset_name) if isinstance(preset_name, str) else None) or PICTURE_PRESETS['reader']
    w, hgt = _size(r.get('width')), _size(r.get('height'))
    long = max(w, hgt)
    odd = r['mime'] not in READER_IMAGES
    if r['mime'] == 'image/svg+xml':
        return {'convert': False, 'why': 'a drawing that scales by itself'}
    if r['mime'] == 'image/gif' and not odd and long <= p['max']:
        return {'convert': False, 'why': 'kept as it is'}
    scale = p['max'] / long if long > p['max'] else 1
    grey = bool(p.get('grey')) and not is_cover
    heavy = len(r['bytes']) > 160000
    convert = odd or scale < 1 or grey or (preset_name != 'keep' and heavy)
    if not convert:
        return {'convert': False, 'why': 'already small enough' if long else 'kept as it is'}
    # small flat graphics stay PNG; photos and anything large become JPEG
    mime = 'image/png' if r['mime'] == 'image/png' and len(r['bytes']) < 300000 and not grey and scale == 1 else 'image/jpeg'
    why = ('a kind readers cannot show' if odd else 'larger than any reader screen (%s \u00d7 %s)' % (num_str(w), num_str(hgt)) if scale < 1
           else 'shown in grey on e-ink' if grey else 'heavier than it needs to be')
    return {'convert': True, 'width': max(1, js_round(w * scale)), 'height': max(1, js_round(hgt * scale)), 'mime': mime,
            'quality': p['quality'], 'grey': grey, 'why': why}


def picture_list(book):
    """Every picture in a book, the largest first."""
    out = [{'key': key, 'mime': r['mime'], 'width': r['width'], 'height': r['height'], 'size': len(r['bytes']), 'cover': key == book.cover}
           for key, r in book.resources.items()]
    return sorted(out, key=lambda x: -x['size'])
