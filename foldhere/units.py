"""Units, paper sizes and matrices (a port of app/src/model/01-units.js).

Everything is measured in PDF points (1/72 inch). Matrices are PDF style
[a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f.

The first part of this module holds small helpers that make Python behave like the
browser's JavaScript where the two differ: rounding, turning numbers into text, coercing
settings with Number() and deciding what counts as true.
"""

import math
import re
from decimal import Decimal

# ------------------------------------------------------------------ behaving like JavaScript

_JS_SPACE = '\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
JS_S = '[' + re.escape(_JS_SPACE) + ']'
_NUMERIC = re.compile(r'[+-]?(Infinity|(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?)\Z', re.A)
_RADIX = re.compile(r'0([xXoObB])([0-9a-fA-F]+)\Z', re.A)


def js_trim(s):
    """String.prototype.trim: only the characters JavaScript counts as white space."""
    return s.strip(_JS_SPACE)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def truthy(v):
    """JavaScript truthiness: 0, NaN, '', null and false are false; empty lists are true."""
    if v is None or v is False:
        return False
    if is_num(v):
        return v == v and v != 0
    if isinstance(v, str):
        return len(v) > 0
    return True


def js_or(a, b):
    """a || b"""
    return a if truthy(a) else b


def js_number(v):
    """Number(v). Missing values (None) count as null, which is 0."""
    if v is None or v is False:
        return 0
    if v is True:
        return 1
    if is_num(v):
        return v
    if isinstance(v, str):
        s = js_trim(v)
        if not s:
            return 0
        if _NUMERIC.match(s):
            return float(s.replace('Infinity', 'inf'))
        m = _RADIX.match(s)
        if m:
            base = {'x': 16, 'o': 8, 'b': 2}[m.group(1).lower()]
            try:
                return int(m.group(2), base)
            except ValueError:
                return math.nan
        return math.nan
    if isinstance(v, list):
        if not v:
            return 0
        if len(v) == 1:
            return js_number(js_string(v[0]))
    return math.nan


def js_num(x):
    """String(x) for a number, as JavaScript writes it: 7 not 7.0, 1e-7 not 1e-07."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int):
        return str(x)
    if x != x:
        return 'NaN'
    if x in (math.inf, -math.inf):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    sign = '-' if x < 0 else ''
    t = Decimal(repr(abs(x))).as_tuple()
    digits = ''.join(map(str, t.digits)).rstrip('0') or '0'
    exp = t.exponent + (len(t.digits) - len(digits))
    k = len(digits)
    n = exp + k
    if k <= n <= 21:
        body = digits + '0' * (n - k)
    elif 0 < n <= 21:
        body = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        body = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        body = digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e >= 0 else '-') + str(abs(e))
    return sign + body


def js_string(v):
    """String(v) for the values that turn up in plans and job files."""
    if v is None:
        return 'null'
    if isinstance(v, str):
        return v
    if isinstance(v, bool) or is_num(v):
        return js_num(v)
    if isinstance(v, list):
        return ','.join('' if x is None else js_string(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def js_floor(x):
    return math.floor(x) if math.isfinite(x) else x


def math_round(x):
    """Math.round: the nearest whole number, halves rounded up."""
    if not math.isfinite(x):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def js_round(x, places=3):
    """The model's round(): no banker's rounding and no -0."""
    k = math.pow(10, places)
    if not math.isfinite(x * k):
        return x
    r = math.floor(x * k + 0.5) / k
    return 0 if r == 0 else r


def num(v):
    """What JavaScript arithmetic does to a value before using it."""
    return v if is_num(v) else js_number(v)


def js_typeof(v):
    if isinstance(v, bool):
        return 'boolean'
    if is_num(v):
        return 'number'
    if isinstance(v, str):
        return 'string'
    return 'object'


# ------------------------------------------------------------------ units and paper

PT_PER_MM = 72 / 25.4


def mm_to_pt(mm):
    return num(mm) * PT_PER_MM


def pt_to_mm(pt):
    return pt / PT_PER_MM


# Paper the printer is loaded with, portrait way up.
PAPER = {
    'A3': {'w': 841.89, 'h': 1190.55, 'label': 'A3'},
    'A4': {'w': 595.28, 'h': 841.89, 'label': 'A4'},
    'A5': {'w': 419.53, 'h': 595.28, 'label': 'A5'},
    'Letter': {'w': 612, 'h': 792, 'label': 'US Letter'},
    'Legal': {'w': 612, 'h': 1008, 'label': 'US Legal'},
    'Tabloid': {'w': 792, 'h': 1224, 'label': 'Tabloid (11 x 17 in)'},
}
PAPER_ORDER = ['A4', 'A3', 'Letter', 'Legal', 'Tabloid', 'A5']

# Sizes a page might already be, to name what came in.
KNOWN_SIZES = [
    ['A0', 2383.94, 3370.39], ['A1', 1683.78, 2383.94], ['A2', 1190.55, 1683.78],
    ['A3', 841.89, 1190.55], ['A4', 595.28, 841.89], ['A5', 419.53, 595.28],
    ['A6', 297.64, 419.53], ['A7', 209.76, 297.64], ['DL', 280.63, 595.28],
    ['US Letter', 612, 792], ['US Legal', 612, 1008], ['Tabloid', 792, 1224],
    ['half Letter', 396, 612], ['business card', 240.94, 155.91], ['credit card', 242.65, 153.07],
    ['postcard', 419.53, 297.64],
]

# Finished poster sizes (portrait).
POSTER_SIZES = {
    'A3': [841.89, 1190.55], 'A2': [1190.55, 1683.78], 'A1': [1683.78, 2383.94], 'A0': [2383.94, 3370.39],
}

# Card and flyer sizes for cutting out, in millimetres (width, height as usually printed).
CARD_SIZES = {
    'business': {'w': 85, 'h': 55, 'label': 'business card, 85 x 55 mm'},
    'credit': {'w': 85.6, 'h': 54, 'label': 'credit card, 85.6 x 54 mm'},
    'A7': {'w': 74, 'h': 105, 'label': 'A7, 74 x 105 mm'},
    'A6': {'w': 105, 'h': 148, 'label': 'A6, 105 x 148 mm'},
    'A5': {'w': 148, 'h': 210, 'label': 'A5, 148 x 210 mm'},
    'DL': {'w': 99, 'h': 210, 'label': 'DL leaflet, 99 x 210 mm'},
    'ticket': {'w': 148, 'h': 52.5, 'label': 'ticket, 148 x 52.5 mm'},
    'square': {'w': 100, 'h': 100, 'label': 'square, 100 x 100 mm'},
    'postcard': {'w': 148, 'h': 105, 'label': 'postcard, 148 x 105 mm'},
}


def near(a, b, tol):
    return abs(a - b) <= tol


def name_size(w, h):
    """Name a size in words: "A4 portrait", "16:9 slide", or millimetres."""
    tol = 3.5  # about a millimetre and a quarter
    for name, sw, sh in KNOWN_SIZES:
        if near(w, sw, tol) and near(h, sh, tol):
            return name + (' portrait' if sw < sh else '')
        if near(w, sh, tol) and near(h, sw, tol):
            return name + (' landscape' if sw < sh else '')
    ratio = w / h
    # slides are made at screen sizes; a photo of the same shape fitted to A4 is not a slide
    if h > 600:
        return js_num(math_round(pt_to_mm(w))) + ' x ' + js_num(math_round(pt_to_mm(h))) + ' mm'
    if w > h and near(ratio, 16 / 9, 0.012):
        return '16:9 slide'
    if w > h and near(ratio, 16 / 10, 0.012):
        return '16:10 slide'
    if w > h and near(ratio, 4 / 3, 0.012):
        return '4:3 slide'
    return js_num(math_round(pt_to_mm(w))) + ' x ' + js_num(math_round(pt_to_mm(h))) + ' mm'


def plural(n, one, many=None):
    return js_num(n) + ' ' + (one if n == 1 else js_or(many, one + 's'))


def known_paper(paper):
    """PAPER[paper] is set: the plans fall back to A4 for anything else."""
    return isinstance(paper, str) and paper in PAPER


def paper_label(paper):
    if paper not in PAPER:
        raise ValueError('Unknown paper "' + js_string(paper) + '". Choose one of ' + ', '.join(PAPER_ORDER) + '.')
    return PAPER[paper]['label']


def sheet_size(paper, landscape):
    p = PAPER.get(paper) if isinstance(paper, str) else None
    p = p or PAPER['A4']
    return {'w': p['h'], 'h': p['w']} if truthy(landscape) else {'w': p['w'], 'h': p['h']}


# ------------------------------------------------------------------ matrices

IDENTITY = [1, 0, 0, 1, 0, 0]


def multiply(m1, m2):
    """Apply m2 first, then m1."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return [
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    ]


def compose(*ms):
    """compose(A, B, C) applies C first, then B, then A."""
    m = IDENTITY
    for x in ms:
        m = multiply(m, x)
    return m


def translate(x, y):
    return [1, 0, 0, 1, x, y]


def scale_by(s):
    return [s, 0, 0, s, 0, 0]


def apply_to(m, x, y):
    return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]


def round_matrix(m):
    return [js_round(v, 4) for v in m]


def norm_turn(r):
    return ((num(r) % 360) + 360) % 360


def display_matrix(w, h, rotate):
    """The page's own /Rotate turns it clockwise for display. This maps the page's box
    (origin moved to the box's lower left corner, width w, height h) to the page as shown."""
    r = norm_turn(rotate)
    if r == 90:
        return [0, -1, 1, 0, 0, w]
    if r == 180:
        return [-1, 0, 0, -1, w, h]
    if r == 270:
        return [0, 1, -1, 0, h, 0]
    return IDENTITY


def quarter_turn(dw, dh):
    """Turn a shown page a quarter turn anticlockwise: its top ends up on the left."""
    return [0, 1, -1, 0, dh, 0]


def shown_size(page):
    """Width and height of the page as shown."""
    r = norm_turn(js_or(page.get('rotate'), 0))
    if r in (90, 270):
        return {'w': page['h'], 'h': page['w']}
    return {'w': page['w'], 'h': page['h']}


def fit_page(page, cell, opts=None):
    """Fit a shown page into a cell. Returns the matrix from shown-page coordinates to the
    sheet, the matrix from the page's own box, the scale and whether it was turned.
      turn: 'auto' | 'never' | 'always'; fit: 'fit' | 'actual' | 'fill'
      align: 'center' | 'left' | 'right' (horizontal anchoring inside the cell)"""
    opts = opts or {}
    shown = shown_size(page)
    cx, cy, cw, ch = cell
    upright = min(cw / shown['w'], ch / shown['h'])
    sideways = min(cw / shown['h'], ch / shown['w'])
    turned = False
    if opts.get('turn') == 'always':
        turned = True
    elif opts.get('turn') == 'auto' and sideways > upright * 1.15:
        turned = True
    W = shown['h'] if turned else shown['w']
    H = shown['w'] if turned else shown['h']
    if opts.get('fit') == 'actual':
        s = 1
    elif opts.get('fit') == 'fill':
        s = max(cw / W, ch / H)
    else:
        s = min(cw / W, ch / H)
    if truthy(opts.get('maxScale')) and s > opts['maxScale']:
        s = opts['maxScale']
    tx = cx + (cw - s * W) / 2
    if opts.get('align') == 'left':
        tx = cx
    if opts.get('align') == 'right':
        tx = cx + cw - s * W
    ty = cy + (ch - s * H) / 2
    turn = quarter_turn(shown['w'], shown['h']) if turned else IDENTITY
    md = compose(translate(tx, ty), scale_by(s), turn)
    m = multiply(md, display_matrix(page['w'], page['h'], js_or(page.get('rotate'), 0)))
    return {'md': md, 'm': m, 'scale': s, 'turned': turned, 'placed': [tx, ty, s * W, s * H]}


def half_turn_matrix(W, H):
    """Mirror a whole side of a sheet through its centre (a half turn), for printers that
    only flip on the long edge."""
    return [-1, 0, 0, -1, W, H]
