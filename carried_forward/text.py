"""Running a page's drawing instructions to find where every letter lands, the
way a PDF viewer would place it, then gathering letters into words and words
into lines. Pictures are noted too, so a scanned page can be recognised.
Positions are in points from the top left of the page as it is shown, after
any page turn.
"""

from functools import cmp_to_key

from .fonts import fallback_font, load_font
from .jscompat import at, hypot, is_num, js_div, js_max, js_min, jsre, num, test, truthy
from .pdf import DELIM, WS, Lexer, PName, POp, PRef, PStr, PStream, PdfDoc, prop


def mul(m, n):
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
            m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]


def apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def fnum(v, dflt):
    """num() as a float, since every JavaScript number is one."""
    v = num(v, dflt)
    return float(v) if type(v) is int else v


def content_obj(lx, t):
    """One operand from a content stream, read with no look-ahead so the
    binary data of inline pictures is never read as tokens."""
    if t != '[' and t != '<<':
        if isinstance(t, POp):
            if t.op == 'true':
                return True
            if t.op == 'false':
                return False
            if t.op == 'null':
                return None
        return t
    root = [] if t == '[' else {}
    stack = [(root, None)]
    while stack:
        container, _ = stack[-1]
        if isinstance(container, list):
            u = lx.next()
            if u is None or u == ']':
                stack.pop()
                continue
            if u == '[' or u == '<<':
                child = [] if u == '[' else {}
                container.append(child)
                stack.append((child, None))
                continue
            container.append(content_obj(lx, u))
        else:
            k = lx.next()
            if k is None or k == '>>':
                stack.pop()
                continue
            if isinstance(k, PName):
                v = lx.next()
                if v == '[' or v == '<<':
                    child = [] if v == '[' else {}
                    container[k.name] = child
                    stack.append((child, None))
                    continue
                container[k.name] = content_obj(lx, v)
    return root


def skip_inline_image(b, pos, end, d):
    """Skips an inline picture's data after ID; returns the position after EI."""
    nb = len(b)

    def byte(i):
        return b[i] if 0 <= i < nb else -1

    if 0 <= byte(pos) < 256 and WS[byte(pos)]:
        pos += 1
    length = num(prop(d, 'L'), num(prop(d, 'Length'), -1))
    if length > 0 and pos + length <= end and float(length).is_integer():
        p = pos + int(length)
        while p < end and WS[b[p]]:
            p += 1
        if byte(p) == 69 and byte(p + 1) == 73:
            return p + 2
    p = pos
    while p + 1 < end:
        if b[p] == 69 and b[p + 1] == 73 and (p == pos or WS[b[p - 1]]) and \
                (p + 2 >= end or WS[b[p + 2]] or DELIM[b[p + 2]]):
            return p + 2
        p += 1
    return end


def page_transform(page):
    """Maps user space to the shown page: points from the top left."""
    x0, y0, x1, y1 = [float(v) for v in page['box']]
    W = x1 - x0
    H = y1 - y0
    rot = page['rotate']
    if rot == 90:
        return H, W, [0, 1, 1, 0, -y0, -x0]
    if rot == 180:
        return W, H, [-1, 0, 0, 1, x1, -y0]
    if rot == 270:
        return H, W, [0, -1, -1, 0, y1, x1]
    return W, H, [1, 0, 0, -1, -x0, y1]


class PlacedGlyph:
    __slots__ = ('c', 'x0', 'x1', 'y', 'size', 'bold', 'hidden')

    def __init__(self, c, x0, x1, y, size, bold, hidden):
        self.c = c
        self.x0 = x0
        self.x1 = x1
        self.y = y
        self.size = size
        self.bold = bold
        self.hidden = hidden


class PageRead:
    """What running one page gives: glyphs, pictures and a few counts."""

    def __init__(self, width, height):
        self.glyphs = []
        self.images = []
        self.width = width
        self.height = height
        self.notes = []
        self.unknown_glyphs = 0
        self.font_file_glyphs = 0
        self.rotated_glyphs = 0
        self.complete = True
        self.forms = 0


class _Ctx:
    __slots__ = ('doc', 'out', 'get_font', 'pm', 'depth', 'budget')


def read_page(doc, page):
    """Runs a page and returns its glyphs and pictures."""
    w, h, pm = page_transform(page)
    out = PageRead(w, h)
    data, complete, missing = doc.page_content(page)
    if not complete or missing:
        out.complete = False
    font_cache = {}

    def get_font(resources, name):
        fonts = doc.r(prop(resources, 'Font')) if truthy(resources) else None
        if not truthy(fonts):
            fonts = {}
        ref = prop(fonts, name)
        key = ref.num if isinstance(ref, PRef) else None
        if key is not None and key in font_cache:
            return font_cache[key]
        try:
            f = load_font(doc, ref) if truthy(ref) else fallback_font()
        except Exception:
            f = fallback_font()
        if key is not None:
            font_cache[key] = f
        return f

    ctx = _Ctx()
    ctx.doc = doc
    ctx.out = out
    ctx.get_font = get_font
    ctx.pm = [float(v) for v in pm]
    ctx.depth = 0
    ctx.budget = 4000000
    _run_content(ctx, data, page['Resources'], [1.0, 0.0, 0.0, 1.0, 0.0, 0.0])
    return out


class _GState:
    __slots__ = ('ctm', 'font', 'fs', 'Tc', 'Tw', 'Th', 'TL', 'Ts', 'Tr')

    def copy(self):
        g = _GState()
        g.ctm = list(self.ctm)
        g.font = self.font
        g.fs = self.fs
        g.Tc = self.Tc
        g.Tw = self.Tw
        g.Th = self.Th
        g.TL = self.TL
        g.Ts = self.Ts
        g.Tr = self.Tr
        return g


def _last(a, k=1):
    return at(a, len(a) - k)


def _run_content(ctx, data, resources, ctm0):
    if ctx.depth > 12:
        return
    lx = Lexer(data)
    b = data
    gs = _GState()
    gs.ctm = list(ctm0)
    gs.font = None
    gs.fs = 0.0
    gs.Tc = 0.0
    gs.Tw = 0.0
    gs.Th = 1.0
    gs.TL = 0.0
    gs.Ts = 0.0
    gs.Tr = 0
    stack = []
    st = {'Tm': [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], 'Tlm': [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]}
    ops = []
    doc = ctx.doc
    out = ctx.out
    pm = ctx.pm

    def show_text(s):
        if gs.font is None or not isinstance(s, PStr):
            return
        glyphs = gs.font.decode(s.bytes)
        fs = gs.fs
        Th = gs.Th
        for g in glyphs:
            Tm = st['Tm']
            M = mul(Tm, gs.ctm)
            tx = ((g.w / 1000) * fs + gs.Tc + (gs.Tw if g.space else 0)) * Th
            trm = mul([fs * Th, 0.0, 0.0, fs, 0.0, gs.Ts], M)
            s0 = apply(pm, trm[4], trm[5])
            e0 = apply(M, tx, gs.Ts)
            e = apply(pm, e0[0], e0[1])
            up = apply(pm, trm[2] + trm[4], trm[3] + trm[5])
            size = hypot(up[0] - s0[0], up[1] - s0[1])
            dx = e[0] - s0[0]
            dy = e[1] - s0[1]
            horizontal = True
            if abs(dx) + abs(dy) > 1e-6:
                if not (dx > 0 and abs(dy) <= 0.15 * abs(dx)):
                    horizontal = False
            else:
                a = apply(pm, trm[0] + trm[4], trm[1] + trm[5])
                ddx = a[0] - s0[0]
                ddy = a[1] - s0[1]
                if not (ddx > 0 and abs(ddy) <= 0.15 * abs(ddx)):
                    horizontal = False
            st['Tm'] = [Tm[0], Tm[1], Tm[2], Tm[3], Tm[4] + tx * Tm[0], Tm[5] + tx * Tm[1]]
            if len(out.glyphs) > 400000:
                continue
            if g.uni is None:
                out.unknown_glyphs += 1
            elif gs.font.from_font_file:
                out.font_file_glyphs += 1
            if not horizontal:
                out.rotated_glyphs += 1
                continue
            if size < 0.5:
                continue
            out.glyphs.append(PlacedGlyph('\ufffd' if g.uni is None else g.uni, s0[0], e[0], s0[1], size,
                                          bool(gs.font.bold or gs.Tr == 2), gs.Tr == 3 or gs.Tr == 7))

    def paint_image(m):
        corners = [apply(pm, *apply(m, x, y)) for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))]
        xs = [p[0] for p in corners]
        ys = [p[1] for p in corners]
        out.images.append((js_min(*xs), js_max(*xs), js_min(*ys), js_max(*ys)))

    while True:
        ctx.budget -= 1
        if ctx.budget < 0:
            out.notes.append('stopped early: too many drawing steps')
            break
        t = lx.next()
        if t is None:
            break
        if not isinstance(t, POp):
            ops.append(content_obj(lx, t))
            if len(ops) > 64:
                ops.pop(0)
            continue
        op = t.op
        a = ops
        ops = []
        if op == 'q':
            stack.append(gs.copy())
            if len(stack) > 256:
                stack.pop(0)
        elif op == 'Q':
            if stack:
                gs = stack.pop()
        elif op == 'cm':
            if len(a) >= 6:
                gs.ctm = mul([fnum(v, 0) for v in a[-6:]], gs.ctm)
        elif op == 'BT':
            st['Tm'] = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            st['Tlm'] = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        elif op == 'Tf':
            if len(a) >= 2 and isinstance(a[-2], PName):
                gs.font = ctx.get_font(resources, a[-2].name)
                gs.fs = fnum(a[-1], 0)
        elif op == 'Tc':
            gs.Tc = fnum(_last(a), 0)
        elif op == 'Tw':
            gs.Tw = fnum(_last(a), 0)
        elif op == 'Tz':
            gs.Th = fnum(_last(a), 100) / 100
        elif op == 'TL':
            gs.TL = fnum(_last(a), 0)
        elif op == 'Ts':
            gs.Ts = fnum(_last(a), 0)
        elif op == 'Tr':
            gs.Tr = num(_last(a), 0)
        elif op == 'Td' or op == 'TD':
            tx = fnum(_last(a, 2), 0)
            ty = fnum(_last(a), 0)
            if op == 'TD':
                gs.TL = -ty
            st['Tlm'] = mul([1.0, 0.0, 0.0, 1.0, tx, ty], st['Tlm'])
            st['Tm'] = list(st['Tlm'])
        elif op == 'Tm':
            if len(a) >= 6:
                st['Tlm'] = [fnum(v, 0) for v in a[-6:]]
                st['Tm'] = list(st['Tlm'])
        elif op == 'T*':
            st['Tlm'] = mul([1.0, 0.0, 0.0, 1.0, 0.0, -gs.TL], st['Tlm'])
            st['Tm'] = list(st['Tlm'])
        elif op == 'Tj':
            show_text(_last(a))
        elif op == "'":
            st['Tlm'] = mul([1.0, 0.0, 0.0, 1.0, 0.0, -gs.TL], st['Tlm'])
            st['Tm'] = list(st['Tlm'])
            show_text(_last(a))
        elif op == '"':
            gs.Tw = fnum(at(a, 0), gs.Tw)
            gs.Tc = fnum(at(a, 1), gs.Tc)
            st['Tlm'] = mul([1.0, 0.0, 0.0, 1.0, 0.0, -gs.TL], st['Tlm'])
            st['Tm'] = list(st['Tlm'])
            show_text(_last(a))
        elif op == 'TJ':
            arr = _last(a)
            if isinstance(arr, list):
                for item in arr:
                    if isinstance(item, PStr):
                        show_text(item)
                    elif is_num(item):
                        tx = -(item / 1000) * gs.fs * gs.Th
                        Tm = st['Tm']
                        st['Tm'] = [Tm[0], Tm[1], Tm[2], Tm[3], Tm[4] + tx * Tm[0], Tm[5] + tx * Tm[1]]
        elif op == 'gs':
            last = _last(a)
            key = None
            if truthy(last):
                key = last.name if isinstance(last, PName) else prop(last, 'name')
            egs = doc.r(prop(resources, 'ExtGState')) if truthy(resources) else None
            if not truthy(egs):
                egs = {}
            eg = doc.r(prop(egs, key) if isinstance(key, str) else None)
            if truthy(eg) and isinstance(prop(eg, 'Font'), list):
                fr = eg['Font']
                try:
                    gs.font = load_font(doc, at(fr, 0))
                    gs.fs = fnum(at(fr, 1), gs.fs)
                except Exception:
                    pass
        elif op == 'Do':
            name = _last(a)
            if not isinstance(name, PName):
                continue
            xs = doc.r(prop(resources, 'XObject')) if truthy(resources) else None
            if not truthy(xs):
                xs = {}
            xo = doc.r(prop(xs, name.name))
            if not isinstance(xo, PStream):
                continue
            sub = prop(xo.dict, 'Subtype')
            sub = sub.name if isinstance(sub, PName) else ''
            if sub == 'Image':
                paint_image(gs.ctm)
            elif sub == 'Form':
                fm = doc.r(prop(xo.dict, 'Matrix'))
                if isinstance(fm, list) and len(fm) == 6:
                    fm = [fnum(doc.r(v), 0) for v in fm]
                else:
                    fm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
                res = doc.r(prop(xo.dict, 'Resources'))
                if not truthy(res):
                    res = resources
                dec = doc.decode_stream(xo)
                out.forms += 1
                ctx.depth += 1
                _run_content(ctx, dec.data, res, mul(fm, gs.ctm))
                ctx.depth -= 1
        elif op == 'BI':
            d = {}
            while True:
                k = lx.next()
                if k is None:
                    break
                if isinstance(k, POp) and k.op == 'ID':
                    break
                if isinstance(k, PName):
                    d[k.name] = content_obj(lx, lx.next())
            lx.pos = skip_inline_image(b, lx.pos, lx.end, d)
            paint_image(gs.ctm)


class Word:
    __slots__ = ('text', 'x0', 'x1', 'y', 'size', 'bold', 'hidden')

    def __init__(self, text_, x0, x1, y, size, bold, hidden):
        self.text = text_
        self.x0 = x0
        self.x1 = x1
        self.y = y
        self.size = size
        self.bold = bold
        self.hidden = hidden


class Line:
    __slots__ = ('y', 'size', 'words', 'text')

    def __init__(self, y, size, words, text_):
        self.y = y
        self.size = size
        self.words = words
        self.text = text_


def _falsy_num(v):
    return v == 0 or v != v


def _by_y_then_x(p, q):
    d = p.y - q.y
    if _falsy_num(d):
        d = p.x0 - q.x0
    return d


def _by_x(p, q):
    return p.x0 - q.x0


def _cmp_number(f):
    """A comparator that, like Array.prototype.sort, only asks whether the
    answer is below zero (NaN counts as zero)."""
    def cmp(p, q):
        v = f(p, q)
        if v != v:
            return 0
        return -1 if v < 0 else (1 if v > 0 else 0)
    return cmp_to_key(cmp)


_SPACE_ONLY = jsre(r'^\s+$')


def build_lines(glyphs):
    """Groups glyphs into lines of words."""
    gl = sorted(glyphs, key=_cmp_number(_by_y_then_x))
    groups = []
    cur = None
    for g in gl:
        tol = max(1, 0.35 * g.size)
        if cur is not None and abs(g.y - cur[0]) <= tol:
            cur[1].append(g)
        else:
            cur = [g.y, [g]]
            groups.append(cur)
    out = []
    xkey = _cmp_number(_by_x)
    for _, members in groups:
        members.sort(key=xkey)
        words = []
        w = None
        prev = None
        for g in members:
            if prev is not None and g.c == prev.c and abs(g.x0 - prev.x0) < 0.15 * g.size \
                    and abs(g.y - prev.y) < 0.15 * g.size:
                continue
            if test(_SPACE_ONLY, g.c) or g.c == '\u00a0':
                w = None
                prev = g
                continue
            gap = g.x0 - prev.x1 if prev is not None else 0
            if w is None or gap > 0.2 * g.size or gap < -0.6 * g.size:
                w = {'chars': [], 'x0': g.x0, 'x1': g.x1, 'ys': 0, 'n': 0, 'size': g.size, 'boldN': 0, 'hiddenN': 0}
                words.append(w)
            w['chars'].append(g.c)
            w['x0'] = js_min(w['x0'], g.x0)
            w['x1'] = js_max(w['x1'], g.x1)
            w['ys'] += g.y
            w['n'] += 1
            w['size'] = js_max(w['size'], g.size)
            if g.bold:
                w['boldN'] += 1
            if g.hidden:
                w['hiddenN'] += 1
            prev = g
        ws = [Word(''.join(x['chars']), x['x0'], x['x1'], x['ys'] / x['n'], x['size'], x['boldN'] * 2 > x['n'],
                   x['hiddenN'] * 2 > x['n']) for x in words]
        if not ws:
            continue
        ysum = 0
        size = 0
        for x in ws:
            ysum += x.y
            size = js_max(size, x.size)
        out.append(Line(ysum / len(ws), size, ws, ' '.join(x.text for x in ws)))
    return out


def read_pdf(data, password='', on_page=None):
    """Opens a PDF and reads every page's lines. Returns a document summary.
    on_page, if given, is called with (page number, page count) before each
    page is read."""
    doc = PdfDoc(data, password)
    pages = doc.pages()
    out = {'pages': [], 'notes': list(doc.notes), 'cutShort': doc.cut_short, 'rebuilt': doc.rebuilt,
           'locked': doc.locked, 'version': doc.version}
    for i, p in enumerate(pages):
        if on_page:
            on_page(i + 1, len(pages))
        try:
            r = read_page(doc, p)
        except Exception:
            r = PageRead(595, 842)
            r.notes = ['could not be read']
            r.complete = False
        lines = build_lines(r.glyphs)
        area = r.width * r.height
        cover = 0
        for (x0, x1, y0, y1) in r.images:
            part = js_div(js_max(0, js_min(x1, r.width) - js_max(x0, 0)) * js_max(0, js_min(y1, r.height) - js_max(y0, 0)),
                          area)
            cover = js_max(cover, part)
        visible = sum(1 for g in r.glyphs if not g.hidden)
        hidden = len(r.glyphs) - visible
        kind = 'text'
        if cover > 0.5 and len(r.glyphs) < 15:
            kind = 'picture'
        elif cover > 0.5 and hidden > visible:
            kind = 'scan-text'
        elif not r.glyphs:
            kind = 'empty' if r.complete else 'missing'
        out['pages'].append({'n': i + 1, 'width': r.width, 'height': r.height, 'rotate': p['rotate'],
                             'lines': lines, 'kind': kind, 'complete': r.complete,
                             'unknownGlyphs': r.unknown_glyphs, 'fontFileGlyphs': r.font_file_glyphs,
                             'glyphs': len(r.glyphs),
                             'rotatedGlyphs': r.rotated_glyphs})
    for n in doc.notes:
        if n not in out['notes']:
            out['notes'].append(n)
    return out
