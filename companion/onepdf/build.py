"""Writing the finished PDF: copy what is needed out of the originals, merge anything that appears
twice, stamp the pages, save it compactly and shrink the pictures until it fits.

pypdf reads the originals. The writing follows src/model/05-pdf-write.js and 12-engine.js, because the
pack has to come out with the same pages, places, links and bookmarks whichever of the two made it.
Inside this file a PDF value is a plain Python one: a str starting with "/" is a name, bytes are a
string, and Ref points at another object.
"""
import hashlib
import math
import os
import re
import zlib
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from pypdf import PdfReader
from pypdf.generic import ArrayObject, BooleanObject, ByteStringObject, DictionaryObject, FloatObject, IndirectObject, NameObject, NumberObject, StreamObject, TextStringObject

from . import plan, shrink
from .core import Problem, get, half_up, rounded, solid
from .typeface import faces

PRODUCER = b'One PDF, please'
Ref = namedtuple('Ref', 'num')


class Stream:
    def __init__(self, d, raw):
        self.dict, self.raw = d, raw


# ---- matrices ------------------------------------------------------------------------------------

SAME = [1, 0, 0, 1, 0, 0]


def mul(m, n):                                              # m first, then n
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]


def boxed(m, b):
    """The upright box around a box that has been through a matrix."""
    xs, ys = zip(*((m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x in (b[0], b[2]) for y in (b[1], b[3])))
    return [min(xs), min(ys), max(xs), max(ys)]


# ---- writing objects -----------------------------------------------------------------------------

def number(n):
    if isinstance(n, int) or n == int(n):
        return str(int(n))
    s = f'{n:.{10 if abs(n) < 0.01 else 5}f}'.rstrip('0').rstrip('.')
    return '0' if s == '-0' else s


def name(s):
    return '/' + re.sub(r'[^!-~]|[()<>\[\]{}/%#]', lambda m: f'#{ord(m[0]) & 255:02x}', s[1:])


def string(b):
    if re.fullmatch(rb'[\x20-\x7e\n]*', b):
        return '(' + re.sub(r'[\\()]', r'\\\g<0>', b.decode()) + ')'
    return f'<{b.hex()}>'


def text_string(s):
    """Text for people to read, such as a title: plain when it can be, UTF-16 when it cannot."""
    return s.encode() if re.fullmatch('[\x20-\x7e]*', s) else b'\xfe\xff' + s.encode('utf-16-be', 'replace')


def written(v, refs):
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, str):
        return name(v)
    if isinstance(v, (int, float)):
        return number(v)
    if isinstance(v, bytes):
        return string(v)
    if isinstance(v, Ref):
        n = refs(v.num)
        return f'{n} 0 R' if n else 'null'
    if isinstance(v, dict):
        return '<<' + ''.join(f'{name(k)} {written(x, refs)}' for k, x in v.items() if x is not None) + '>>'
    return f'[{" ".join(written(x, refs) for x in v)}]'


# Things that only make sense inside the original file, or that carry private editing data.
SKIP = {'/Parent', '/StructParent', '/StructParents', '/PieceInfo', '/LastModified', '/Thumb', '/Metadata', '/OPI', '/IRT', '/Popup', '/Prev', '/Next'}


class Builder:
    def __init__(self):
        self.objs, self.own, self.memo, self.twin = [], set(), {}, None

    def add(self, v, own=False):
        self.objs.append(v)
        if own:                                             # pages and bookmarks are never merged
            self.own.add(len(self.objs))
        return Ref(len(self.objs))

    def put(self, ref, v):
        self.objs[ref.num - 1] = v

    @staticmethod
    def packed(data, d=None):
        raw, d = zlib.compress(data, 9), dict(d or {})
        return Stream({**d, '/Filter': '/FlateDecode'}, raw) if len(raw) < len(data) else Stream(d, data)

    def take(self, doc, v):
        """Copy a value out of a source document. Links back to pages are cut (pages are copied on
        purpose, one at a time), otherwise one page would drag its whole document along."""
        memo, queue = self.memo.setdefault(id(doc), {}), []

        def copy(x, top=False):
            if isinstance(x, IndirectObject):
                if x.idnum in memo:
                    return memo[x.idnum]
                target = solid(x)
                if target is None or (isinstance(target, DictionaryObject) and get(target, '/Type') in ('/Page', '/Pages', '/Catalog')):
                    return None
                memo[x.idnum] = ref = self.add(None)
                queue.append((ref, target))
                return ref
            if isinstance(x, NameObject):
                return str(x)
            if isinstance(x, (TextStringObject, ByteStringObject)):
                return bytes(x.original_bytes)
            if isinstance(x, BooleanObject):
                return bool(x.value)
            if isinstance(x, NumberObject):
                return int(x)
            if isinstance(x, FloatObject):
                return float(x)
            if isinstance(x, StreamObject):
                made = Stream({k: copy(y) for k, y in x.items() if k not in SKIP and k != '/Length'}, x._data)
                return made if top else self.add(made)      # a stream cannot sit inside another value
            if isinstance(x, dict):
                return {str(k): copy(y) for k, y in x.items() if k not in SKIP}
            return [copy(y) for y in x] if isinstance(x, ArrayObject) else None
        out = copy(v, True)
        while queue:
            ref, target = queue.pop()
            self.put(ref, copy(target, True))
        return out

    def merge_twins(self):
        """Objects that say exactly the same thing become one: the same font in six files, the same
        letterhead on forty pages."""
        rep = list(range(len(self.objs) + 1))

        def find(n):
            while rep[n] != n:
                n = rep[n]
            return n
        for _ in range(6):
            seen, changed = {}, False
            for n, v in enumerate(self.objs, 1):
                if rep[n] != n or n in self.own or not isinstance(v, (Stream, dict, list)) or (isinstance(v, dict) and v.get('/Type') == '/OCG'):      # two layers with one name stay two
                    continue
                key = (v.raw, written(v.dict, find)) if isinstance(v, Stream) else written(v, find)
                if seen.setdefault(key, n) != n:
                    rep[n], changed = seen[key], True
            if not changed:
                break
        self.twin = find

    def finish(self, root, info=None):
        """The whole file as bytes, in the compact form every reader since 2003 understands."""
        find, order, numbers = self.twin or (lambda n: n), [], {}
        stack = [r.num for r in (info, root) if r]

        def visit(v):
            if isinstance(v, Ref):
                if find(v.num) not in numbers and self.objs[find(v.num) - 1] is not None:
                    stack.append(find(v.num))
            elif isinstance(v, (list, dict, Stream)):
                for x in v if isinstance(v, list) else (v.dict if isinstance(v, Stream) else v).values():
                    visit(x)
        while stack:
            n = find(stack.pop())
            if n not in numbers:
                numbers[n] = len(numbers) + 1
                order.append(n)
                visit(self.objs[n - 1])

        def refs(n):
            return numbers.get(find(n), 0)
        out, rows, loose = BytesIO(), [(0, 0, 65535)] + [None] * len(order), []
        out.write(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')

        def put(num, d, raw):
            rows[num] = (1, out.tell(), 0)
            out.write(f'{num} 0 obj\n{written({**d, "/Length": len(raw)}, refs)}\nstream\n'.encode('latin-1') + raw + b'\nendstream\nendobj\n')
        for n in order:
            v = self.objs[n - 1]
            if isinstance(v, Stream):
                put(numbers[n], v.dict, v.raw)
            else:
                loose.append((numbers[n], written(v, refs)))
        for i in range(0, len(loose), 150):                 # small objects travel together, packed
            head, body = '', ''
            for k, (num, text) in enumerate(loose[i:i + 150]):
                head += f'{num} {len(body)} '
                body += text + '\n'
                rows[num] = (2, len(rows), k)
            rows.append(None)
            put(len(rows) - 1, {'/Type': '/ObjStm', '/N': len(loose[i:i + 150]), '/First': len(head), '/Filter': '/FlateDecode'}, zlib.compress((head + body).encode('latin-1'), 9))
        start = out.tell()
        rows.append((1, start, 0))
        table = b''.join(a.to_bytes(1, 'big') + b.to_bytes(4, 'big') + c.to_bytes(2, 'big') for a, b, c in rows)
        mark = hashlib.md5(out.getvalue(), usedforsecurity=False).digest()
        put(len(rows) - 1, {'/Type': '/XRef', '/Size': len(rows), '/W': [1, 4, 2], '/Root': root, '/Info': info, '/ID': [mark, mark], '/Filter': '/FlateDecode'}, zlib.compress(table, 9))
        out.write(f'startxref\n{start}\n%%EOF\n'.encode())
        return out.getvalue()


# ---- putting pages together ----------------------------------------------------------------------

def turn_matrix(box, turn):
    """From the page's own box to an upright box at the origin."""
    w, h = box[2] - box[0], box[3] - box[1]
    m = {90: [0, -1, 1, 0, 0, w], 180: [-1, 0, 0, -1, w, h], 270: [0, 1, -1, 0, h, 0]}.get(turn, SAME)
    return mul([1, 0, 0, 1, -box[0], -box[1]], m)


def crop_box(src, crop):
    """A cut is given as fractions of the page as it is read, from the top left; pages think otherwise."""
    a, b, c, d, e, f = turn_matrix(src['box'], src['rotate'])
    w, h = boxed([a, b, c, d, e, f], src['box'])[2:]
    k = a * d - b * c
    return boxed([d / k, -b / k, -c / k, a / k, (c * f - d * e) / k, (b * e - a * f) / k], [crop[0] * w, (1 - crop[3]) * h, crop[2] * w, (1 - crop[1]) * h])


def inherited(annot, key):
    """A form field's own value, or the one it shares with the rest of its group."""
    for _ in range(8):
        if get(annot, key) is not None:
            return get(annot, key)
        annot = get(annot, '/Parent')
    return None


def numbers_in(v, least):
    """A list of plain numbers, or an empty list when the file does not hold one."""
    v = [solid(x) for x in v] if isinstance(v, ArrayObject) else []
    return [float(x) for x in v] if len(v) >= least and all(isinstance(x, (int, float)) for x in v) else []


def appearance(annot):
    """Where an annotation's drawing lands on the page (PDF 32000-1, 12.5.5)."""
    ap = get(annot, '/AP')
    ref = ap.raw_get('/N') if isinstance(ap, DictionaryObject) and '/N' in ap else None
    n = solid(ref)
    if isinstance(n, DictionaryObject) and not isinstance(n, StreamObject):
        state = get(annot, '/AS')
        ref = n.raw_get(state) if state in n else None
        n = solid(ref)
    r = numbers_in(get(annot, '/Rect'), 4)
    if not isinstance(n, StreamObject) or not r:
        return None
    r, bb = boxed(SAME, r), numbers_in(get(n, '/BBox'), 4)
    if not bb:
        return None
    b = boxed(numbers_in(get(n, '/Matrix'), 6) or SAME, bb)
    sx, sy = (r[2] - r[0]) / ((b[2] - b[0]) or 1), (r[3] - r[1]) / ((b[3] - b[1]) or 1)
    return ref, [sx, 0, 0, sy, r[0] - b[0] * sx, r[1] - b[1] * sy]


HIDDEN = 2 | 32                                             # the "hidden" and "no view" flags of an annotation


def assemble(docs, pages, title='', outline=(), labels=(), comments='keep'):
    """Build the finished file. `pages` comes from plan.layout; `docs` maps file ids to opened files."""
    out, fonts = Builder(), faces()
    refs, tree, used = [out.add(None, True) for _ in pages], out.add(None, True), {}
    where, font_refs, font_maps, used_docs = {}, {f: out.add(None) for f in fonts}, [], {}
    for i, p in enumerate(pages):                           # which output page shows this source page
        if p['kind'] == 'page':
            where.setdefault((p['file'], p['index']), i)

    def mat(m):
        return ' '.join(map(number, m))

    def stamp_text(stamps):
        s = []
        for t in stamps:
            if 'rule' in t:
                s.append(f'q {number(t.get("weight", 0.6))} w {number(0.1 if t.get("ink") else 0.65)} G {number(t["x"])} {number(t["y"])} m {number(t["x"] + t["rule"])} {number(t["y"])} l S Q\n')
                continue
            face, size, lines = 'bold' if t.get('bold') else 'text', t['size'], [t['text']]
            f = used.setdefault(face, fonts[face])
            if 'wrap' in t:
                lines = f.wrap(t['text'], size, t['wrap'])[:8]
            elif 'room' in t:
                lines = [f.fit(t['text'], size, t['room'])]
            for k, line in enumerate(lines):
                x = t['x'] - f.width(line, size) * {'right': 1, 'centre': 0.5}.get(t['align'], 0)
                s.append(f'BT 0.1 g /OPP{face} {number(size)} Tf {number(x)} {number(t["y"] - k * size * 1.2)} Td {f.hex(line)} Tj ET\n')
        return ''.join(s).encode()

    def field_text(an):
        """Some programs fill in a form without drawing the answer, leaving that to whoever opens it."""
        v, r = inherited(an, '/V'), numbers_in(get(an, '/Rect'), 4)
        if inherited(an, '/FT') not in ('/Tx', '/Ch') or not isinstance(v, (TextStringObject, ByteStringObject)) or not str(v).strip() or not r:
            return ''
        left, low, _, top = boxed(SAME, r)
        h, out = top - low, ''
        size, f = max(6, min(11, h * 0.62 / (1 if h < 30 else 2))), used.setdefault('text', fonts['text'])
        for i, line in enumerate(re.split(r'\r\n?|\n', str(v))[:40]):
            y = low + (h - size) / 2 + size * 0.18 if h < 30 else top - size * 1.2 * (i + 1)
            out += f'q BT 0.1 g /OPPtext {number(size)} Tf {number(left + 2)} {number(y)} Td {f.hex(line)} Tj ET Q\n'
        return out

    def font_res():
        font_maps.append({f'/OPP{f}': r for f, r in font_refs.items()})
        return font_maps[-1]

    def link(rect, target):
        return {'/Type': '/Annot', '/Subtype': '/Link', '/Rect': [rounded(v, 2) for v in rect], '/Border': [0, 0, 0], '/Dest': [refs[target], '/XYZ', None, None, None]}

    for i, p in enumerate(pages):
        d, annots = {'/Type': '/Page', '/Parent': tree}, []
        if p['kind'] != 'page':
            d.update({'/MediaBox': [0, 0, *p['size']], '/Resources': {'/Font': font_res()}, '/Contents': out.add(out.packed(stamp_text(p['stamps'])), True)})
            annots = [link(x['rect'], x['to']) for x in p.get('links', ())]
        else:
            doc = docs[p['file']]
            src = doc.pages[p['index']]
            turn, links, drawn, after, typed = (src['rotate'] + p['turn']) % 360, [], {}, '', ''
            used_docs[id(doc)] = doc
            stale = getattr(get(get(doc.root, '/AcroForm'), '/NeedAppearances'), 'value', False)    # its drawings may be out of date
            for an in doc.annotations(src):
                kind = get(an, '/Subtype', '')
                if kind == '/Popup' or int(get(an, '/F', 0)) & HIDDEN:
                    continue
                if kind == '/Link':
                    links.append(an)
                    continue
                fresh = field_text(an) if kind == '/Widget' and stale else ''
                ap = appearance(an) if not fresh and (kind == '/Widget' or comments != 'drop') else None
                if ap:                                      # form fields and comments become part of the page
                    drawn[f'/OPPa{len(drawn)}'] = out.take(doc, ap[0])
                    after += f'q {mat(ap[1])} cm /OPPa{len(drawn) - 1} Do Q\n'
                elif kind == '/Widget':
                    typed += fresh or field_text(an)
            after, box = after + typed, crop_box(src, p['crop']) if p.get('crop') else src['box']
            streams = doc.content_streams(src)
            resources = out.take(doc, src['resources']) or {}
            group = {'/Group': out.take(doc, src['obj'].raw_get('/Group'))} if '/Group' in src['obj'] else {}
            m = SAME
            if p['place']:
                at, scale = p['place'], p['place']['scale'] * src['unit']
                m = mul(turn_matrix(box, turn), [scale, 0, 0, scale, at['x'], at['y']])
                form = {'/Type': '/XObject', '/Subtype': '/Form', '/BBox': [rounded(v, 4) for v in box], '/Resources': resources, **group}
                if len(streams) == 1:                       # the original bytes, untouched
                    copy = out.take(doc, solid(streams[0]))
                    body = Stream({**form, **{k: v for k, v in copy.dict.items() if k in ('/Filter', '/DecodeParms')}}, copy.raw)
                else:
                    body = out.packed(b''.join(solid(s).get_data() + b'\n' for s in streams), form)
                clip = f'{mat([box[0], box[1], box[2] - box[0], box[3] - box[1]])} re W n ' if p.get('crop') else ''
                content = f'q {mat(m)} cm {clip}/OPPpage Do {after}Q\n'.encode() + stamp_text(p['stamps'])
                d.update({'/MediaBox': [0, 0, *p['size']], '/Resources': {'/XObject': {**drawn, '/OPPpage': out.add(body)}, '/Font': font_res()}, '/Contents': out.add(out.packed(content), True)})
            else:
                d['/MediaBox'] = [rounded(v, 4) for v in box]
                d.update({k: v for k, v in (('/Rotate', turn), ('/UserUnit', src['unit'] if src['unit'] != 1 else 0)) if v})
                contents = [out.take(doc, s) for s in streams]
                contents = [out.add(c) if isinstance(c, Stream) else c for c in contents]
                if after:
                    had = {k: (out.objs[v.num - 1] if isinstance(v, Ref) else v) or {} for k, v in resources.items() if k in ('/XObject', '/Font')}
                    resources = {**resources, '/XObject': {**had.get('/XObject', {}), **drawn}}
                    if typed:
                        resources['/Font'] = font_res()
                        resources['/Font'].update(had.get('/Font', {}))
                    ends = 'Q\n' * (1 + doc.looks[p['index']]['unclosed'])
                    contents = [out.add(Stream({}, b'q\n')), *contents, out.add(out.packed(f'\n{ends}{after}'.encode()))]
                d.update({'/Resources': resources, **({'/Contents': contents[0] if len(contents) == 1 else contents} if contents else {}), **group})
            for an in links:
                rect, act = numbers_in(get(an, '/Rect'), 4), get(an, '/A')
                uri = get(act, '/URI') if get(act, '/S') == '/URI' else None
                if not rect:
                    continue
                if isinstance(uri, (TextStringObject, ByteStringObject)):
                    annots.append({'/Type': '/Annot', '/Subtype': '/Link', '/Rect': [rounded(v, 2) for v in boxed(m, rect)], '/Border': [0, 0, 0], '/A': {'/S': '/URI', '/URI': bytes(uri.original_bytes)}})
                    continue
                to = where.get((p['file'], doc.dest_index(get(an, '/Dest') or (get(act, '/D') if get(act, '/S') == '/GoTo' else None))))
                if to is not None:                          # a link to a page that is not in the pack is dropped
                    annots.append(link(boxed(m, rect), to))
        if annots:
            d['/Annots'] = annots
        out.put(refs[i], d)
    for face, ref in font_refs.items():
        if face in used:
            out.put(ref, out.objs[fonts[face].embed(out).num - 1])
        else:
            for m in font_maps:
                del m[f'/OPP{face}']
    out.put(tree, {'/Type': '/Pages', '/Kids': refs, '/Count': len(refs)})

    root = {'/Type': '/Catalog', '/Pages': tree}
    layers, off = [], []
    for doc in used_docs.values():                          # layers that were switched off stay switched off
        oc, memo = get(doc.root, '/OCProperties'), out.memo.get(id(doc), {})

        def mine(d, key):
            return [memo[r.idnum] for r in get(d, key, []) if isinstance(r, IndirectObject) and r.idnum in memo]
        if isinstance(oc, DictionaryObject):
            d, every = get(oc, '/D'), mine(oc, '/OCGs')
            on = mine(d, '/ON')
            layers += every
            off += [r for r in every if r not in on] if get(d, '/BaseState') == '/OFF' else mine(d, '/OFF')
    if layers:
        root['/OCProperties'] = {'/OCGs': layers, '/D': {'/Order': [], '/OFF': off}}

    def kept(file_id, items):                               # bookmarks already in a source file
        return [{'title': o['title'], 'page': where.get((file_id, o['page']), -1), 'kids': kept(file_id, o['kids'])} for o in items]

    def write(items, parent):
        items = [o for o in items if o['page'] >= 0]
        mine = [out.add(None, True) for _ in items]
        for k, (o, ref) in enumerate(zip(items, mine)):
            d, kids = {'/Title': text_string(o['title']), '/Parent': parent, '/Dest': [refs[o['page']], '/XYZ', None, None, None]}, write(o['kids'], ref)
            d.update({'/Prev': mine[k - 1]} if k else {})
            d.update({'/Next': mine[k + 1]} if k < len(mine) - 1 else {})
            d.update({'/First': kids[0], '/Last': kids[-1], '/Count': -len(kids)} if kids else {})
            out.put(ref, d)
        return mine
    if outline:
        top = out.add(None, True)
        mine = write([{'title': s['title'], 'page': s['page'], 'kids': [o for f in s['files'] for o in kept(f, docs[f].outline())]} for s in outline], top)
        if mine:
            out.put(top, {'/Type': '/Outlines', '/First': mine[0], '/Last': mine[-1], '/Count': len(mine)})
            root.update({'/Outlines': top, **({'/PageMode': '/UseOutlines'} if len(mine) > 1 else {})})
    if labels:
        root['/PageLabels'] = {'/Nums': [x for v in labels for x in (v['from'], {'/S': '/' + v['style'], '/St': v['start']})]}
    root['/ViewerPreferences'] = {'/DisplayDocTitle': True}
    return out, out.add(root, True), out.add({'/Title': text_string(title), '/Producer': PRODUCER}), list({**fonts['text'].lost, **fonts['bold'].lost})


# ---- building to a size --------------------------------------------------------------------------

def build(docs, job, only=None, title='', tell=None):
    """Build one PDF from a job. only: {'section': id}, or a ready-made layout. Returns (bytes, report).

    tell(done, of) is called while pictures are being shrunk.
    """
    lay = only if only and 'pages' in only else plan.layout(job, only)
    wants = job['size']
    out, root, info, lost = assemble(docs, lay['pages'], title, lay['outline'], lay['labels'], job['marks']['comments'])
    out.merge_twins()
    pics = shown_pictures(docs, lay['pages'], out)
    before = sum(len(p['pic'].raw) for p in pics)
    data = out.finish(root, info)
    whole, limit, small = len(data), wants.get('limit') or 0, wants['mode'] == 'small'
    want = {k: bool(wants.get(k)) for k in ('grey', 'mono', 'colour')}
    picked, steps, fits, level, colour_left = [0] * len(pics), None, not limit or whole <= limit, 0, 0
    if pics and (small or want['grey'] or want['mono'] or (wants['mode'] == 'limit' and not fits)):
        steps, greys = zip(*ladders(pics, want, tell))
        colour_left = greys.count(False)
        inputs = [{'sizes': [len(s['raw']) for s in st], 'area': p['area'], 'keep': bool(p['sections'] & set(wants['keep']))} for p, st in zip(pics, steps)]
        total = limit if wants['mode'] == 'limit' else 0
        for _ in range(4):
            if small:
                level = 5
                picked = [shrink.cheapest(p['sizes'])[min(shrink.GENTLE if p['keep'] else level, len(p['sizes']) - 1)] for p in inputs]
            elif total:
                c = shrink.choose(inputs, total - (whole - before) - half_up(total * 0.004))
                picked, level, fits = c['pick'], c['level'], c['fits']
            for p, st, k in zip(pics, steps, picked):
                better = lighter(out, p, st[k])
                for ref in p['refs']:
                    out.put(ref, better)
            out.merge_twins()
            data = out.finish(root, info)
            if not total or len(data) <= limit or not fits:
                break
            total -= len(data) - limit + 2000
        fits = not limit or len(data) <= limit
    return data, reported(data, lay, job, pics, steps, picked, {'fits': fits, 'level': level, 'colourLeft': colour_left, 'lost': lost,
                                                                  'inColour': any(p['kind'] == 'page' and docs[p['file']].looks[p['index']]['colour'] for p in lay['pages'])})


def shown_pictures(docs, pages, out):
    """Which pictures does the pack show, how big, and on whose pages?"""
    pics = {}
    for i, p in enumerate(pages):
        if p['kind'] != 'page':
            continue
        doc, k = docs[p['file']], (p['place']['scale'] or 1e-5) if p['place'] else 1       # a page a mile wide ends up this small
        for im in doc.looks[p['index']]['images']:
            ref = out.memo.get(id(doc), {}).get(im['num'])
            if not ref:
                continue
            # The same picture in two files counts once.
            e = pics.setdefault(out.twin(ref.num), {'doc': doc, 'num': im['num'], 'refs': set(), 'pic': doc.picture(im), 'stream': im['stream'], 'dpi': math.inf, 'area': 0, 'sections': set(), 'pages': []})
            e['dpi'], e['area'] = min(e['dpi'], im['dpi'] / k), max(e['area'], im['w'] * im['h'] * k * k / 1000)
            e['refs'].add(ref)
            e['sections'].add(p['section'])
            e['pages'].append(i)
    return list(pics.values())


def ladders(pics, want, tell):
    """Every strength of every picture, worked out side by side and remembered for the next build."""
    def climb(p):
        key = (p['num'], half_up(p['dpi']), *want.values())
        if key not in p['doc'].ladders:
            p['doc'].ladders[key] = shrink.ladder(p['pic'], p['dpi'], want)
        return p['doc'].ladders[key]
    steps = []
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as pool:
        for st in pool.map(climb, pics):
            steps.append(st)
            if tell:
                tell(len(steps), len(pics))
    return steps


def lighter(out, p, step):
    """The stream for one picture at the chosen strength."""
    doc, src = p['doc'], p['stream']
    if step['dict'] is None:
        return Stream(out.take(doc, src).dict, step['raw'])
    d, space = {**step['dict'], **{k: out.take(doc, src.raw_get(k)) for k in ('/OC', '/Interpolate', '/Intent') if k in src}}, src.raw_get('/ColorSpace') if '/ColorSpace' in src else None
    if p['pic'].soft:
        d['/SMask'] = out.take(doc, src.raw_get('/SMask'))
    if d['/ColorSpace'] == '/DeviceRGB' and p['pic'].codec == '/DCTDecode' and p['pic'].space == (3, None) and isinstance(space, IndirectObject):
        d['/ColorSpace'] = out.take(doc, space)             # keep the scanner's own idea of its colours
    return Stream(d, step['raw'])


def reported(data, lay, job, pics, steps, picked, report):
    """Read the finished file back: what is reported is what is really in it."""
    check = PdfReader(BytesIO(data))
    if check.is_encrypted or len(check.pages) != len(lay['pages']):
        raise Problem('failed', f'The finished file should have {len(lay["pages"])} pages and has {len(check.pages)}, so it has not been saved.')
    sizes, weights, shown, first = [], [0.0] * len(lay['pages']), [], job['marks']['numbers']['start']
    for page in check.pages:
        w, h = (rounded(float(v) * page.user_unit, 1) for v in (page.mediabox.width, page.mediabox.height))
        sizes.append([h, w] if page.rotation % 180 else [w, h])
    for i, p in enumerate(pics):
        step = steps[i][picked[i]] if steps else None
        for k in p['pages']:
            weights[k] += len(step['raw'] if step else p['pic'].raw) / len(p['pages'])
        shown.append({'dpi': half_up(step['dpi'] if step else p['dpi']), 'level': picked[i], 'cover': p['area']})
    rest, found = max(0, len(data) - sum(weights)) / max(1, len(weights)), {}
    for s in job['sections']:
        mine = [i for i, p in enumerate(lay['pages']) if p['section'] == s['id'] and p['kind'] != 'title']
        if mine and lay['rows']:
            found[s['id']] = [first + mine[0], first + mine[-1]]
    scans = [p['dpi'] for p in shown if p['cover'] > 120]
    return {**report, 'bytes': len(data), 'pages': len(sizes), 'sizes': sizes, 'weights': [half_up(w + rest) for w in weights], 'pictures': shown, 'dpi': min(scans, default=0), 'found': found,
            'layout': [{k: p[k] for k in ('kind', 'section', 'file', 'index', 'turn', 'crop') if k in p} for p in lay['pages']]}
