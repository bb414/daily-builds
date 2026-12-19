"""Pages: text with positions, boxes, ink, earlier versions and proof.

A port of the app's app/src/model-page.js. A page is a dict::

    {'text': str, 'boxes': [[x0, y0, x1, y1] or None per character],
     'lines': [{'start', 'end', 'y', 'size'}]}

with boxes in PDF points, origin bottom left (PDF user space). Characters
added between pieces of text (spaces, line ends) have no box.

``build_page_text`` takes text items shaped like pdf.js output (as the app
does) or items whose characters already carry boxes (as the PDF reader in
pdf.py makes them from pdfium), and lays both out the same way.
"""

import bisect
import math
import re

from . import js
from .finders import KIND_BY_ID, char_width, digits_only
from .js import all_matches, is_space

_rx = js.jsre


def build_page_text(items, opts=None, units=False):
    """Turn text items into one string per page with a box for every
    character. Items on one baseline become one line, read left to right;
    lines run top to bottom. A gap wider than 0.12 of the font size becomes
    one space, wider than 2.5 font sizes three spaces (a column break).

    The app counts in UTF-16 units, so a character beyond U+FFFF is two
    places with the same box; ``units=True`` does the same. The PDF reader
    keeps whole characters (one place and one box each), which is what the
    rest of the companion expects."""
    mono = (opts or {}).get('monoFonts') or {}
    prepared = []
    for it in items:
        if not it or not isinstance(it.get('str'), str) or not it['str']:
            continue
        a, b, c, d, e, f = it['transform']
        size = math.hypot(c, d) or math.hypot(a, b) or it.get('height') or 10
        ln = math.hypot(a, b) or 1
        ux, uy = a / ln, b / ln
        width = it['width'] if (it.get('width') or 0) > 0 else js.utf16_len(it['str']) * size * 0.5
        chars = it.get('chars')
        if chars is None:
            cps = list(it['str'])
            ws = [600 if mono.get(it.get('fontName')) else char_width(ch) for ch in cps]
            total = sum(ws) or 1
            off, desc, asc = 0, size * 0.24, size * 0.92
            nx, ny = -uy, ux
            chars = []
            for k, ch in enumerate(cps):
                w0, w1 = off / total * width, (off + ws[k]) / total * width
                off += ws[k]
                px = [e + ux * w0 - nx * desc, e + ux * w1 - nx * desc, e + ux * w1 + nx * asc, e + ux * w0 + nx * asc]
                py = [f + uy * w0 - ny * desc, f + uy * w1 - ny * desc, f + uy * w1 + ny * asc, f + uy * w0 + ny * asc]
                chars.append((ch, [min(px), min(py), max(px), max(py)]))
        prepared.append({'x': e, 'y': f, 'size': size, 'width': width, 'chars': chars, 'str': it['str'], 'rotated': abs(uy) > 0.2})
    # Horizontal text is grouped into lines by baseline; rotated text keeps its own order.
    flat = sorted((p for p in prepared if not p['rotated']), key=lambda p: (-p['y'], p['x']))
    lines = []
    for p in flat:
        line = next((L for L in lines if abs(L['y'] - p['y']) < max(1.5, min(L['size'], p['size']) * 0.45)), None)
        if line:
            line['items'].append(p)
            line['size'] = max(line['size'], p['size'])
        else:
            lines.append({'y': p['y'], 'size': p['size'], 'items': [p]})
    lines.sort(key=lambda L: -L['y'])
    lines += [{'y': p['y'], 'size': p['size'], 'items': [p], 'rotated': True} for p in prepared if p['rotated']]
    text, boxes, info = [], [], []
    length = 0
    for li, L in enumerate(lines):
        if not L.get('rotated'):
            L['items'].sort(key=lambda p: p['x'])
        start, last_end = length, None
        for p in L['items']:
            if last_end is not None:
                gap = p['x'] - last_end
                last = text[-1][-1] if text else ''
                # Two pieces of text that touch, or overlap a little, where the
                # second starts a new word ("Our member" + "Tomasz"): a space was
                # meant, even though the writing program measured the gap wrongly.
                touching = gap > -p['size'] * 0.6 and last in 'abcdefghijklmnopqrstuvwxyz0123456789.,:;)' and last != '' and (
                    'A' <= p['str'][0] <= 'Z' or p['str'][0] in '0123456789(')
                if (gap > p['size'] * 0.12 or touching) and last != ' ' and p['str'][0] != ' ':
                    # A wide gap is a column break: keep it visible as a run of spaces.
                    n = 3 if gap > p['size'] * 2.5 else 1
                    text += [' '] * n
                    boxes += [None] * n
                    length += n
            for ch, box in p['chars']:
                ch = js.to_units(ch) if units else ch
                text.append(ch)
                boxes += [box] * len(ch)
                length += len(ch)
            last_end = p['x'] + p['width']
        info.append({'start': start, 'end': length, 'y': L['y'], 'size': L['size']})
        if li < len(lines) - 1:
            text.append('\n')
            boxes.append(None)
            length += 1
    return {'text': ''.join(text), 'boxes': boxes, 'lines': info}


def union_box(a, b):
    if not a:
        return list(b) if b else None
    if not b:
        return list(a)
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def box_overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def box_area(a):
    return max(0, a[2] - a[0]) * max(0, a[3] - a[1])


def _line_of(page, i):
    lines = page.get('lines')
    if lines is None:
        return 0
    k = bisect.bisect_right([L['start'] for L in lines], i) - 1
    return k if k >= 0 and i < lines[k]['end'] else -1


def boxes_for_range(page, start, end, pad=None):
    """The boxes that cover characters start..end of a page, one per line,
    padded so no edge of a letter shows."""
    pad = 1.2 if pad is None else pad
    out, cur, cur_line = [], None, -1
    for i in range(start, end):
        b = page['boxes'][i] if i < len(page['boxes']) else None
        if not b:
            continue
        li = _line_of(page, i)
        if cur and li == cur_line:
            cur = union_box(cur, b)
        else:
            if cur:
                out.append(cur)
            cur, cur_line = list(b), li
    if cur:
        out.append(cur)
    return [[b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad] for b in out]


def chars_covered(page, rects):
    """Which characters fall under any of the boxes (more than 30% of a
    character's area covered counts)."""
    hit = []
    for b in page['boxes']:
        a = (box_area(b) or 1) if b else 1
        hit.append(bool(b) and any(box_overlap(b, r) > a * 0.3 for r in rects))
    return hit


def kept_runs(page, covered, ink_ok=None):
    """The text left readable once some characters are removed, word by word,
    each with its box and the size of its line, ready to be written back as
    invisible text exactly where it shows on the page."""
    runs, cur = [], None
    text = page['text']
    for i, b in enumerate(page['boxes']):
        ch = text[i]
        if b and not covered[i] and (ink_ok is None or ink_ok[i] is not False) and not is_space(ch):
            h = b[3] - b[1]
            if cur and b[0] >= cur['box'][2] - h * 0.6 and b[0] - cur['box'][2] < h * 0.3:
                cur['text'] += ch
                cur['box'] = union_box(cur['box'], b)
                cur['last'] = i
            else:
                if cur:
                    runs.append(cur)
                cur = {'text': ch, 'box': list(b), 'first': i, 'last': i}
        elif cur:
            runs.append(cur)
            cur = None
    if cur:
        runs.append(cur)

    def size_at(i):
        line = next((L for L in page.get('lines') or [] if L['start'] <= i < L['end']), None)
        return line['size'] if line else None
    return [dict(r, size=size_at(r['first'])) for r in runs]


def template_rect(t, page_w, page_h):
    """A box drawn as fractions of the page (top-left origin), in points."""
    return [t['x'] * page_w, page_h - (t['y'] + t['h']) * page_h, (t['x'] + t['w']) * page_w, page_h - t['y'] * page_h]


def rect_to_template(r, page_w, page_h):
    return {'x': r[0] / page_w, 'y': (page_h - r[3]) / page_h, 'w': (r[2] - r[0]) / page_w, 'h': (r[3] - r[1]) / page_h}


def parse_page_list(spec, count):
    """'all', 'odd', 'even', 'first', 'last' or '1, 3-5, 7-end'."""
    s = js.trim(js.string(spec) if js.truthy(spec) else 'all').lower()
    pages = list(range(1, count + 1))
    if s in ('all', ''):
        return pages
    if s == 'odd':
        return [p for p in pages if p % 2 == 1]
    if s == 'even':
        return [p for p in pages if p % 2 == 0]
    if s == 'first':
        return [1] if count else []
    if s == 'last':
        return [count] if count else []
    out = set()
    for part in filter(None, _rx(r'[,;\s]+').split(s)):
        m = re.match(r'([0-9]+)(?:-([0-9]+|end))?\Z', part)
        if not m:
            continue
        a = int(m.group(1))
        b = (count if m.group(2) == 'end' else int(m.group(2))) if m.group(2) else a
        out.update(range(max(1, a), min(count, b) + 1))
    return sorted(out)


# ------------------------------------------------------------ ink

# What the reader can actually see where each word sits. A sample is the
# brightness of the page picture under a word on a 0..1 scale.
INK = {'darkLum': 0.25, 'lightLum': 0.93, 'solidShare': 0.94, 'flatSpread': 0.06}

INK_WORDS = {
    'covered': 'Still in the file under a dark box',
    'blank': 'In the file but not visible (white or hidden text)',
    'offpage': 'In the file but outside the visible page',
    'tiny': 'In the file in writing too small to see',
}


def classify_ink(st):
    """Visible writing always shows as a mix of light and dark. A patch of
    one flat colour where text should be means the text is covered (dark or
    coloured box) or invisible (white on white, or not drawn at all)."""
    if not st or not st.get('n'):
        return 'unknown'
    if st['spread'] > INK['flatSpread']:
        return 'visible'
    return 'covered' if st['mean'] < 0.85 else 'blank'


def ink_stats(lums):
    n = len(lums)
    if not n:
        return {'n': 0}
    s = 0.0
    dark = light = 0
    for v in lums:  # a plain running sum, as JavaScript adds (Python's sum() compensates)
        s += v
        if v < INK['darkLum']:
            dark += 1
        if v > INK['lightLum']:
            light += 1
    mean = s / n
    v2 = 0.0
    for v in lums:
        v2 += (v - mean) * (v - mean)
    return {'n': n, 'mean': mean, 'spread': math.sqrt(v2 / n), 'darkShare': dark / n, 'lightShare': light / n}


def sample_lums(rgb, width, height, r, stride=3):
    """Brightness samples from the inner part of a rectangle of a rendered
    page (r is x0, y0, x1, y1 in pixels, top-left origin), about 400 of
    them, exactly as the app's sampleLums takes them from its canvas."""
    x0 = max(0, math.floor(r[0] + (r[2] - r[0]) * 0.1))
    x1 = min(width, math.ceil(r[2] - (r[2] - r[0]) * 0.1))
    y0 = max(0, math.floor(r[1] + (r[3] - r[1]) * 0.18))
    y1 = min(height, math.ceil(r[3] - (r[3] - r[1]) * 0.18))
    if x1 <= x0 or y1 <= y0:
        return []
    step = max(1, math.floor(math.sqrt((x1 - x0) * (y1 - y0) / 400)))
    out = []
    for y in range(y0, y1, step):
        row = y * width
        for x in range(x0, x1, step):
            i = (row + x) * stride
            out.append((0.2126 * rgb[i] + 0.7152 * rgb[i + 1] + 0.0722 * rgb[i + 2]) / 255)
    return out


def page_chars(page):
    """Characters of a page with their boxes, for ink checks."""
    return [{'start': i, 'end': i + 1, 'box': b} for i, (ch, b) in enumerate(zip(page['text'], page['boxes'])) if b and not is_space(ch)]


def page_words(page):
    """Words of a page, each with its character range and box."""
    words, cur = [], None
    text, boxes = page['text'], page['boxes']
    for i in range(len(text) + 1):
        b = boxes[i] if i < len(text) else None
        if i < len(text) and b and not is_space(text[i]):
            if cur:
                cur['end'] = i + 1
                cur['box'] = union_box(cur['box'], b)
            else:
                cur = {'start': i, 'end': i + 1, 'box': list(b)}
        elif cur:
            cur['text'] = text[cur['start']:cur['end']]
            words.append(cur)
            cur = None
    return words


def word_classes(page, chars, char_classes):
    """From each character's ink, decide what each word is: covered if most
    of its letters are under a box; blank if every letter of a real word
    shows nothing (single dots and dashes are too small to judge)."""
    by_index = {c['start']: char_classes[k] for k, c in enumerate(chars)}
    out = []
    for w in page_words(page):
        cov = blank = n = alnum = 0
        for i in range(w['start'], w['end']):
            c = by_index.get(i)
            if not c:
                continue
            n += 1
            ch = page['text'][i]
            if ch.isascii() and ch.isalnum():
                alnum += 1
            if c == 'covered':
                cov += 1
            elif c == 'blank':
                blank += 1
        out.append('covered' if n and cov / n >= 0.5 else ('blank' if n and blank == n and alnum >= 2 else 'visible'))
    return out


def ink_findings(page, words, classes, page_box=None):
    """Group words whose ink says covered or blank (or that sit off the page,
    or are too small to read) into readable findings."""
    groups, cur = [], None
    for k, w in enumerate(words):
        cls, b = classes[k], w['box']
        if page_box and (b[2] < page_box[0] or b[0] > page_box[2] or b[3] < page_box[1] or b[1] > page_box[3]):
            cls = 'offpage'
        elif b[3] - b[1] < 2.2 and cls != 'covered':
            cls = 'tiny'
        if cls in ('covered', 'blank', 'offpage', 'tiny'):
            hgt = b[3] - b[1]
            same = (cur and cur['cls'] == cls and abs(cur['box'][1] - b[1]) < hgt and w['start'] - cur['end'] < 6
                    and b[0] - cur['box'][2] < hgt * 2.5 and b[0] >= cur['box'][0])
            if same:
                cur['end'] = w['end']
                cur['box'] = union_box(cur['box'], b)
            else:
                if cur:
                    groups.append(cur)
                cur = {'cls': cls, 'start': w['start'], 'end': w['end'], 'box': list(b)}
        elif cur:
            groups.append(cur)
            cur = None
    if cur:
        groups.append(cur)
    for g in groups:
        g['text'] = js.trim(_rx(r'\s+').sub(' ', page['text'][g['start']:g['end']]))
    return groups


# ------------------------------------------------------------ earlier versions

def pdf_version_ends(data):
    """A PDF edited and saved again often keeps the old version in the same
    file, followed by the changes. Each %%EOF marks the end of one saved
    version. A linearised (fast web view) file has one extra marker near the
    start that is not a version."""
    ends, i = [], data.find(b'%%EOF')
    while i >= 0:
        e = i + 5
        while e < len(data) and data[e] in (0x0d, 0x0a):
            e += 1
        ends.append(e)
        i = data.find(b'%%EOF', i + 1)
    linear = b'/Linearized' in data[:1200]
    if linear and len(ends) > 1:
        ends = ends[1:]
    return {'ends': ends, 'linearised': linear, 'versions': len(ends)}


def rescue_pdf(data):
    """Rescue a PDF that is cut short or has a broken table of contents: keep
    every object that is complete, find the catalogue (or, failing that, the
    pages) and write a fresh table of contents after them. Returns
    {'bytes', 'pages', 'kept', 'rebuiltTree'}, or None when nothing usable
    is left. The bytes are exactly those the app's rescuePdf makes."""
    s = data.decode('latin-1')
    if '%PDF-' not in s[:1024]:
        return None
    objs = {}
    nested, has_stream, has_end = _rx(r'\b\d+\s+\d+\s+obj\b'), _rx(r'\bstream\b'), _rx(r'\bendstream\b')
    for m in all_matches(_rx(r'(\d+)\s+(\d+)\s+obj\b'), s):
        end = s.find('endobj', m.start())
        if end < 0:
            break
        body = s[m.end():end]
        if nested.search(body) or (has_stream.search(body) and not has_end.search(body)):
            continue
        objs[int(m.group(1))] = {'offset': m.start(), 'gen': int(m.group(2)), 'body': body, 'end': end + 6}
    if not objs:
        return None
    root, pages = None, []
    for n, o in objs.items():
        if _rx(r'\/Type\s*\/Catalog\b').search(o['body']):
            root = n
        if _rx(r'\/Type\s*\/Page\b(?!s)').search(o['body']):
            pages.append(n)
    if not pages:
        return None
    cut = max(o['end'] for o in objs.values())
    max_num = max(objs)
    offsets = {n: o['offset'] for n, o in objs.items()}
    # Check the catalogue's page tree still exists; otherwise make a new one.
    root_ok = False
    if root is not None:
        pm = _rx(r'\/Pages\s+(\d+)\s+\d+\s+R').search(objs[root]['body'])
        root_ok = bool(pm and int(pm.group(1)) in objs)
        if root_ok:
            kids = _rx(r'\/Kids\s*\[([^\]]*)\]').search(objs[int(pm.group(1))]['body'])
            refs = [m.group(1) for m in all_matches(_rx(r'(\d+)\s+\d+\s+R'), kids.group(1))] if kids else []
            if any(int(r) not in objs for r in refs):
                root_ok = False
    extra = ''
    if not root_ok:
        pages_num, cat_num = max_num + 1, max_num + 2
        max_num += 2
        pages_obj = '%d 0 obj\n<< /Type /Pages /Kids [%s] /Count %d >>\nendobj\n' % (pages_num, ' '.join('%d 0 R' % n for n in pages), len(pages))
        offsets[pages_num] = cut + 1
        cat_obj = '%d 0 obj\n<< /Type /Catalog /Pages %d 0 R >>\nendobj\n' % (cat_num, pages_num)
        offsets[cat_num] = cut + 1 + len(pages_obj)
        extra = pages_obj + cat_obj
        root = cat_num
    size = max_num + 1
    xref = 'xref\n0 %d\n0000000000 65535 f \n' % size + ''.join(
        '%010d 00000 n \n' % offsets[n] if n in offsets else '0000000000 65535 f \n' for n in range(1, size))
    head = '\n' + extra
    tail = head + xref + 'trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (size, root, cut + len(head))
    return {'bytes': data[:cut] + tail.encode('latin-1'), 'pages': len(pages), 'kept': len(objs), 'rebuiltTree': not root_ok}


def _word_key(w):
    k = _rx(r'[^a-z0-9£@.\-]+').sub('', w.lower())
    return _rx(r'^[.\-]+|[.\-]+$').sub('', k)


def words_dropped(earlier, later):
    """Words in an earlier version that the latest version no longer has, in
    the order they appeared."""
    split = _rx(r'\s+').split
    have = {k for k in map(_word_key, split(later)) if len(k) >= 2}
    seen, out = set(), []
    for w in split(earlier):
        k = _word_key(w)
        if len(k) < 2 or k in have or k in seen:
            continue
        seen.add(k)
        out.append(_rx(r'[,;:]+$').sub('', w, count=1))
    return out


# ------------------------------------------------------------ proof

def squash(s):
    return _rx(r'[\s\u00a0\-–.,()\/]+').sub('', js.string(s).lower())


def spaced(s):
    """Text as a run of whole words with single spaces, for a whole-word search."""
    return ' ' + js.trim(_rx(r'[\s\u00a0\-\u2013.,()\/:;\'"\u2019]+').sub(' ', js.string(s).lower())) + ' '


def number_candidates(text):
    """The numbers in some text, each with its separators taken out. A number
    written in short groups ("3192 6604", "52 41 08") is also tried joined up."""
    toks = [_rx(r'^[^\d]+|[^\d]+$').sub('', t) for t in _rx(r'[\s\u00a0]+').split(js.string(text))]
    toks = [t for t in toks if _rx(r'^\d[\d\-.\/]*$').search(t)]
    group = _rx(r'^\d{2,4}$')
    out = set()
    for i, t in enumerate(toks):
        joined = digits_only(t)
        out.add(joined)
        k = i + 1
        while k < min(len(toks), i + 4) and group.search(toks[k - 1]) and group.search(toks[k]):
            joined += toks[k]
            out.add(joined)
            k += 1
    return out


def prove_gone(removed, finished_text):
    """Search the text read back out of a finished file for everything that
    was meant to go. Words are compared as whole words, ignoring spacing and
    punctuation (so "A Okafor" is not found in "Mira Okafor"); numbers are
    compared as whole numbers, so "40-12-77" is caught as
    "401277" but a card ending is not "found" inside two neighbouring amounts."""
    hay = spaced(finished_text)
    numbers = number_candidates(finished_text)
    results, seen = [], set()
    for r in removed:
        text = r.get('text', js.UNDEFINED)
        key = squash(text)
        if not key or len(key) < 3 or key in seen:
            continue
        seen.add(key)
        d = digits_only(js.string(text))
        if len(d) >= 3 and len(d) >= len(key) * 0.6:
            found = d in numbers
            if not found and len(d) >= 6:
                found = any(len(n) > len(d) and d in n for n in numbers)
            if not found and len(d) < len(key):
                found = spaced(text) in hay
        else:
            found = spaced(text) in hay
        results.append({'text': text, 'kind': r.get('kind'), 'found': found})
    return {'checked': len(results), 'left': [r for r in results if r['found']], 'results': results}


# ------------------------------------------------------------ statement columns

class ColumnFinder:
    """Says which column ('out', 'in' or 'balance') an amount at characters
    s..e sits in, by lining its right-hand edge up with the headings'."""

    def __init__(self, page, columns):
        self.page, self.columns = page, columns

    def __call__(self, s, e):
        if not self.columns:
            return None
        box = None
        for i in range(s, e):
            box = union_box(box, self.page['boxes'][i])
        if not box:
            return None
        best, best_d = None, 1e9
        for c in self.columns:
            d = min(abs(c['right'] - box[2]), abs((c['left'] + c['right']) / 2 - (box[0] + box[2]) / 2))
            if d < best_d:
                best_d, best = d, c
        return best['col'] if best_d < 70 else None


def column_finder(page, fallback=None):
    """Read the column headings of a statement page ("Paid out", "Paid in",
    "Balance"); fall back to the previous page's when this one has none."""
    cols = []
    rx = _rx(r'\b(paid\s+out|money\s+out|withdrawals?|debits?|out|paid\s+in|money\s+in|deposits?|credits?|in|balance)\b', 'gi')
    for L in page.get('lines') or []:
        t = page['text'][L['start']:L['end']]
        if not _rx('balance', 'i').search(t) or not _rx('(out|debit|withdraw)', 'i').search(t) or not _rx(r'\b(date|description|details|transaction)', 'i').search(t):
            continue
        for m in all_matches(rx, t):
            w = m.group(1).lower()
            col = 'balance' if 'balance' in w else ('out' if re.search('out|withdraw|debit', w) else 'in')
            box = None
            for i in range(L['start'] + m.start(), L['start'] + m.end()):
                box = union_box(box, page['boxes'][i])
            if box:
                cols.append({'col': col, 'left': box[0], 'right': box[2]})
        if cols:
            break
    return ColumnFinder(page, cols if len(cols) >= 2 else (fallback or []))


# ------------------------------------------------------------ what a PDF carries besides its pages

MARKUP = ['Text', 'FreeText', 'Popup', 'Highlight', 'Underline', 'StrikeOut', 'Squiggly', 'Ink', 'Square', 'Circle', 'Line',
          'Polygon', 'PolyLine', 'Stamp', 'Caret', 'Sound']
_META_LABEL = {'Author': 'Author', 'Title': 'Title', 'Subject': 'Subject', 'Keywords': 'Keywords', 'Creator': 'Made with', 'Producer': 'Saved with'}


def _s(n, one='', many='s'):
    return one if n == 1 else many


def pdf_inventory_items(facts):
    """What a PDF carries besides its visible words. ``facts`` are gathered by
    whoever reads the file (pdf.js in the browser, pypdf and pdfium here);
    the list returned is the same in both."""
    items = []
    s = js.string

    def add(id_, label, detail, risk, samples, count=None):
        items.append({'id': id_, 'label': label, 'detail': detail, 'risk': risk,
                      'samples': [x for x in samples or [] if js.truthy(x)][:6], 'count': 1 if count is None else count})

    ann = facts.get('annots') or []
    redact = [a for a in ann if a.get('subtype') == 'Redact']
    if redact:
        n = len(redact)
        add('redactmarks', 'Marked for redaction but never applied', '%d area%s marked for redaction in another program, but the redaction was never applied, so everything under %s is still there.'
            % (n, ' was' if n == 1 else 's were', 'it' if n == 1 else 'them'), 'high', ['page ' + s(a.get('page')) for a in redact], n)
    hidden = facts.get('hiddenText') or []
    covered = [h for h in hidden if h.get('cls') == 'covered']
    blank = [h for h in hidden if h.get('cls') != 'covered']
    if covered:
        add('undercover', 'Words under black boxes', 'These words are covered by a box on the page but still in the file. Anyone can copy them out.', 'high', [h.get('text') for h in covered], len(covered))
    if blank:
        add('invisible', 'Words you cannot see', 'Text in the file that does not show on the page: white on white, behind a picture, off the edge or too small to read.', 'high', [h.get('text') for h in blank], len(blank))
    versions = facts.get('versions') or 0
    if versions > 1:
        dropped = facts.get('droppedWords') or []
        add('earlier', 'Earlier versions inside the file', 'This file was edited and saved %s on top of itself, and the earlier version%s still inside it.%s'
            % ('once' if versions == 2 else s(versions - 1) + ' times', ' is' if versions == 2 else 's are',
               ' Words that only the earlier version has:' if dropped else ' The earlier version has the same words.'),
            'high' if dropped else 'low', dropped, versions - 1)
    comments = [a for a in ann if a.get('subtype') in MARKUP and a.get('subtype') != 'Popup']
    if comments:
        n = len(comments)
        authors = list(dict.fromkeys(a.get('author') for a in comments if js.truthy(a.get('author'))))
        add('comments', 'Comments and markup', '%d note%s, highlight%s or drawing%s%s.' % (n, _s(n), _s(n), _s(n), ' by ' + ', '.join(authors) if authors else ''),
            'high' if any(js.truthy(a.get('contents')) for a in comments) else 'medium',
            ['"' + s(a['contents']) + '"' if js.truthy(a.get('contents')) else s(a.get('subtype')) + ' on page ' + s(a.get('page')) for a in comments], n)
    fields = facts.get('forms') or []
    filled = [f for f in fields if f.get('value') is not None and js.trim(s(f['value'])) != '' and s(f['value']) != 'Off']
    if fields:
        n = len(fields)
        add('forms', 'Form fields', '%d fillable field%s%s. Filled-in answers are written onto the page and the form itself is removed, so nothing can be typed over or read back.'
            % (n, _s(n), ', %d filled in' % len(filled) if filled else ''), 'medium' if filled else 'low',
            [(s(f['name']) + ': ' if js.truthy(f.get('name')) else '') + s(f['value']) for f in filled], n)
    files = facts.get('attachments') or []
    if files:
        add('attachments', 'Attached files', 'Files tucked inside the PDF. They do not show on any page but come with it.', 'high', files, len(files))
    info = facts.get('info') or {}
    meta = [_META_LABEL[k] + ': ' + s(info[k]) for k in _META_LABEL if js.truthy(info.get(k))]
    if meta or facts.get('xmp'):
        add('metadata', 'Document properties', 'Details saved with the file, not on the page' + (', including a second copy in XML form' if facts.get('xmp') else '') + '.',
            'medium' if js.truthy(info.get('Author')) or js.truthy(info.get('Title')) else 'low', meta, len(meta) or 1)
    outline = facts.get('outline') or []
    if outline:
        n = len(outline)
        add('bookmarks', 'Bookmarks', '%d bookmark%s. Their titles can name what the pages are about.' % (n, _s(n)), 'low', outline, n)
    if facts.get('js'):
        add('scripts', 'Scripts', 'Code that runs when the file is opened in some readers.', 'medium', [], facts['js'])
    layers = facts.get('hiddenLayers') or []
    if layers:
        add('layers', 'Hidden layers', 'Layers switched off, so they do not show, but they are still in the file.', 'high', layers, len(layers))
    links = [a for a in ann if a.get('subtype') == 'Link' and js.truthy(a.get('url'))]
    if links:
        n = len(links)
        add('links', 'Links', '%d link%s to web addresses. They stay clickable unless they hold something you are taking out.' % (n, _s(n)), 'low', [a['url'] for a in links], n)
    if facts.get('encrypted'):
        add('locked', 'Password', 'The file was locked. The sealed copy is not; add a password again if you need one.', 'low', [], 1)
    return items


def kind_short(kind):
    return (KIND_BY_ID.get(kind) or {'short': kind})['short']
