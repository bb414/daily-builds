"""PDFs: the words read off each page, put back into flowing paragraphs (48-pdf.js).

read_pdf_pages takes, for every page, {width, height, items: [{str, x, y, w, size, bold, italic}], pictures}, where x and
y are the start and baseline of each piece of text in PDF units (y counts up from the bottom). The browser gets these
from pdf.js; open_pdf gets them with pypdf, when it is installed.
"""

import io
import logging
import math

from .book import (add_issue, count_words, find_in, has_content, looks_like_file_name, make_chapter, new_book, nodes_text, plural,
                   suggest)
from .compat import WS_CHARS, js_round, match, replace, rx, split, test
from .formats import finish_plain
from .markup import el, squash, text_of, tx

LIGATURES = {'\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi', '\ufb04': 'ffl', '\ufb05': 'st', '\ufb06': 'st'}
SUPERSCRIPT_DIGITS = {'\u00b9': '1', '\u00b2': '2', '\u00b3': '3', '\u2070': '0', '\u2074': '4', '\u2075': '5', '\u2076': '6',
                      '\u2077': '7', '\u2078': '8', '\u2079': '9'}
PLACEHOLDER_PEOPLE = r'^(user|owner|admin|administrator|author|unknown|microsoft office user|pc|windows user)$'
_SUPERSCRIPTS = '\u00b9\u00b2\u00b3\u2070\u2074-\u2079'


def median(arr):
    if not arr:
        return 0
    s = sorted(arr)
    return s[len(s) // 2]


def percentile(arr, p):
    if not arr:
        return 0
    s = sorted(arr)
    return s[min(len(s) - 1, int(math.floor(len(s) * p)))]


def clean_pdf_text(s):
    return ''.join(LIGATURES.get(c, c) for c in str(s or '')).replace('\u0000', '')


def _half(size):
    """A size rounded to the nearest half point."""
    return js_round(size * 2) / 2


class Line:
    """One printed line: its pieces of text, where it sits, and its text in segments (raised note numbers apart)."""

    def __init__(self, top, size, page, col):
        self.items, self.top, self.size, self.page, self.col = [], top, size, page, col
        self.x0 = self.x1 = 0
        self.bold = self.italic = False
        self.segs, self.text = [], ''
        self.H = self.W = 0


class Block:
    """A paragraph or heading put together from lines."""

    def __init__(self, head, line):
        self.head, self.lines, self.size, self.bold, self.italic = head, [], line.size, line.bold, line.italic
        self.page, self.top, self.segs = line.page, line.top, []


def find_gutter(items, width, height):
    """The columns on a page: one gutter found from where no text sits."""
    bins = [0.0] * (int(math.ceil(width / 2)) + 2)
    chars = 0
    for it in items:
        if it['top'] < height * 0.09 or it['top'] > height * 0.91 or it['w'] > width * 0.6:
            continue
        a, b = max(0, int(math.floor(it['x'] / 2))), min(len(bins) - 1, int(math.ceil((it['x'] + it['w']) / 2)))
        for k in range(a, b + 1):
            bins[k] += 1
        chars += len(it['str'])
    peak = max(bins) if bins else 0
    if peak < 8:
        return None
    limit = max(1, peak * 0.03)
    lo, hi = int(math.floor(width * 0.28 / 2)), int(math.ceil(width * 0.72 / 2))
    best, run_start = None, -1
    for k in range(lo, hi + 2):
        empty = k <= hi and bins[k] <= limit
        if empty and run_start < 0:
            run_start = k
        if not empty and run_start >= 0:
            ln = k - run_start
            if not best or ln > best['len']:
                best = {'len': ln, 'a': run_start * 2, 'b': k * 2}
            run_start = -1
    if not best or best['len'] * 2 < 8:
        return None
    # both sides must carry real text
    left = right = 0
    for it in items:
        if it['top'] < height * 0.09 or it['top'] > height * 0.91:
            continue
        if it['x'] + it['w'] <= best['a'] + 2:
            left += len(it['str'])
        elif it['x'] >= best['b'] - 2:
            right += len(it['str'])
    if left < chars * 0.2 or right < chars * 0.2:
        return None
    return {'a': best['a'], 'b': best['b']}


def lines_of_page(pg, page_no):
    """The lines of a page, in reading order."""
    H, W = pg.get('height') or 842, pg.get('width') or 595
    items = []
    for raw in pg.get('items') or []:
        s = clean_pdf_text(raw.get('str'))
        if not s.strip(WS_CHARS):
            continue
        size = abs(raw.get('size') or 0) or 10
        items.append({'str': s, 'x': raw['x'], 'w': max(raw.get('w') or 0, 0.1), 'top': H - raw['y'], 'size': size,
                      'bold': bool(raw.get('bold')), 'italic': bool(raw.get('italic'))})
    gutter = find_gutter(items, W, H)
    for it in items:
        if not gutter:
            it['col'] = 0
        elif it['top'] < H * 0.09 or it['top'] > H * 0.92 or (it['x'] < gutter['a'] - 2 and it['x'] + it['w'] > gutter['b'] + 2):
            it['col'] = -1
        else:
            it['col'] = 0 if it['x'] + it['w'] / 2 < (gutter['a'] + gutter['b']) / 2 else 1
    lines = []
    for g in ([-1, 0, 1] if gutter else [0]):
        glines = []
        for it in sorted((it for it in items if it['col'] == g), key=lambda it: (it['top'], it['x'])):
            # items sharing a baseline make a line; a smaller, raised item (a note number) joins the line it sits on
            line = None
            for k in range(len(glines) - 1, max(-1, len(glines) - 4), -1):
                L = glines[k]
                if (abs(L.top - it['top']) <= 0.5 * max(L.size, it['size'], 4)
                        or (it['size'] < L.size * 0.8 and it['top'] < L.top and L.top - it['top'] < L.size * 0.75)):
                    line = L
                    break
            if not line:
                line = Line(it['top'], it['size'], page_no, g)
                glines.append(line)
            line.items.append(it)
            if it['size'] >= line.size * 0.8:
                if it['size'] > line.size:
                    line.size = it['size']
                line.top = max(line.top, it['top'])
        for L in glines:
            L.items.sort(key=lambda x: x['x'])
            main = [x for x in L.items if x['size'] >= L.size * 0.8]
            if main:
                L.size = max(x['size'] for x in main)
            L.x0 = min(x['x'] for x in L.items)
            L.x1 = max(x['x'] + x['w'] for x in L.items)
            L.bold = bool(main) and all(x['bold'] for x in main)
            L.italic = bool(main) and all(x['italic'] for x in main)
            # the text, in segments so raised note numbers stay apart
            prev = None
            for it in L.items:
                sup = it['size'] < L.size * 0.8 and it['top'] < L.top - L.size * 0.15
                s = it['str']
                if prev:
                    gap = it['x'] - (prev['x'] + prev['w'])
                    if not sup and gap > L.size * 0.12 and not test(r'\s$', prev['str']) and not test(r'^\s', s):
                        s = ' ' + s
                if L.segs and L.segs[-1]['sup'] == sup:
                    L.segs[-1]['text'] += s
                else:
                    L.segs.append({'text': s, 'sup': sup})
                prev = it
            for sg in L.segs:
                sg['text'] = rx(r'\s+').sub(' ', sg['text'])
            L.text = ''.join(sg['text'] for sg in L.segs).strip(WS_CHARS)
            lines.append(L)
    # reading order: what spans the page above the columns, then each column, then what spans below
    if gutter:
        # the columns start where the right-hand one does; anything higher (a title, an abstract) is read first
        right = [ln for ln in lines if ln.col == 1]
        zone_top = min(ln.top for ln in right) - max(ln.size for ln in right) * 0.5 if right else 0

        def by_top(seq):
            return sorted(seq, key=lambda ln: ln.top)
        head = by_top(ln for ln in lines if ln.top < H * 0.09)
        foot = by_top(ln for ln in lines if ln.top > H * 0.92 and not any(ln is h for h in head))
        rest = [ln for ln in lines if not any(ln is h for h in head) and not any(ln is f for f in foot)]
        above = by_top(ln for ln in rest if ln.top < zone_top)
        in_zone = [ln for ln in rest if ln.top >= zone_top]
        order = (head + above + by_top(ln for ln in in_zone if ln.col == 0) + by_top(ln for ln in in_zone if ln.col == 1)
                 + by_top(ln for ln in in_zone if ln.col == -1) + foot)
    else:
        order = sorted(lines, key=lambda ln: ln.top)
    return {'lines': order, 'gutter': gutter, 'width': W, 'height': H}


def join_line_text(a, b, real_hyphens=None):
    """Join the end of one printed line to the start of the next: {'text', 'hyphen'}."""
    m = rx(r'(\p{L}+)-\s*$').search(a)
    if m and test(r'^\s*\p{Ll}', b):
        nm = rx(r'^\s*(\p{L}+)').search(b)
        nxt = nm.group(1) if nm else ''
        if real_hyphens and (m.group(1) + '-' + nxt).lower() in real_hyphens:
            return {'text': a.rstrip(WS_CHARS) + b.lstrip(WS_CHARS), 'hyphen': False}
        return {'text': replace(r'-\s*$', a, '') + b.lstrip(WS_CHARS), 'hyphen': True}
    if test(r'\u00ad\s*$', a):
        return {'text': replace(r'\u00ad\s*$', a, '') + b.lstrip(WS_CHARS), 'hyphen': True}
    return {'text': a.rstrip(WS_CHARS) + ' ' + b.lstrip(WS_CHARS), 'hyphen': False}


def read_pdf_pages(pages, file_name, opts=None):
    """A book from the text on a PDF's pages: columns, running heads, hyphens, headings and footnotes sorted out.

    opts may carry info ({title, author, subject, lang}), outline ([{title, level, page}]) and size (in bytes).
    """
    opts = opts or {}
    book = new_book(file_name, 'pdf', opts.get('size') or 0)
    info = opts.get('info') or {}
    laid = [lines_of_page(pg, i) for i, pg in enumerate(pages)]
    text_pages = sum(1 for p in laid if p['lines'])
    if not text_pages:
        if pages:
            book.unreadable = ('This PDF is %s with no words inside, as scans and phone photos are. Pocket edition cannot read words off '
                               'a picture. Run it through text recognition (OCR) first: many scanner apps, Adobe Scan, or "Make searchable" '
                               'in a PDF tool do this, and then open the new PDF here.'
                               % ('a picture of a page' if len(pages) == 1 else 'pictures of pages'))
        else:
            book.unreadable = 'This PDF has no pages.'
        return book
    all_lines = []
    for p in laid:
        for ln in p['lines']:
            ln.H, ln.W = p['height'], p['width']
            all_lines.append(ln)

    # running heads and page numbers: lines near the top or bottom that repeat from page to page
    def edge(ln):
        return ln.top < ln.H * 0.09 or ln.top > ln.H * 0.92

    def key_of(ln):
        return rx(r'\s+').sub(' ', rx(r'\d+').sub('#', ln.text.lower())).strip(WS_CHARS)
    seen = {}
    for ln in all_lines:
        if edge(ln):
            seen.setdefault(key_of(ln), set()).add(ln.page)
    heads = numbers = 0
    kept = []
    for ln in all_lines:
        if edge(ln):
            k = key_of(ln)
            if test(r'^(page\s*)?(#|(?=[ivxlcdm])m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3}))(\s*(of|\/)\s*#)?$', k, 'i') or test(r'^[-\u2013\s]*#[-\u2013\s]*$', k):
                numbers += 1
                continue
            if len(seen[k]) >= max(2, math.ceil(text_pages * 0.4)):
                heads += 1
                continue
        kept.append(ln)
    # the size most of the text is set in
    if not kept:
        book.unreadable = 'Every line in this PDF is a page number or a heading repeated on each page; there is no text to make a book from.'
        return book
    size_chars = {}
    for ln in kept:
        s = _half(ln.size)
        size_chars[s] = size_chars.get(s, 0) + len(ln.text)
    body = sorted(size_chars.items(), key=lambda kv: -kv[1])[0][0]
    # footnotes: small lines at the foot of a column, after the last full-size line
    notes = []
    note_lines = set()
    by_col = {}
    for ln in kept:
        by_col.setdefault('%d:%d' % (ln.page, ln.col), []).append(ln)
    for lst in by_col.values():
        last_body = -1
        for i, ln in enumerate(lst):
            if ln.size >= body * 0.9:
                last_body = i
        cur = None
        for ln in lst[last_body + 1:]:
            if ln.size > body * 0.88 or ln.top < ln.H * 0.55:
                cur = None
                continue
            first = ln.segs[0] if ln.segs else None
            found = None
            if first and first['sup'] and test(r'^\s*\d+\s*$', first['text']):
                found = (first['text'].strip(WS_CHARS), ''.join(s['text'] for s in ln.segs[1:]))
            else:
                m = match(r'^([' + _SUPERSCRIPTS + r']+|\d{1,3}[.)]?|\*)\s+(.*)$', ln.text)
                if m:
                    found = (m.group(1), m.group(2))
            if found:
                num = replace(r'[.)]$', ''.join(SUPERSCRIPT_DIGITS.get(c, c) for c in found[0]), '')
                cur = {'num': num, 'text': found[1].strip(WS_CHARS), 'page': ln.page}
                notes.append(cur)
                note_lines.add(id(ln))
            elif cur:
                cur['text'] = join_line_text(cur['text'], ln.text, None)['text']
                note_lines.add(id(ln))

    def is_note(ln):
        return id(ln) in note_lines
    flow_lines = [ln for ln in kept if not is_note(ln)]
    # the margins of each column, to tell a short last line or an indent
    geo = {}
    for k, lst in by_col.items():
        body_lines = [ln for ln in lst if abs(ln.size - body) < 0.6 and not is_note(ln)]
        if not body_lines:
            continue
        counts = {}
        for x in (js_round(ln.x0) for ln in body_lines):
            counts[x] = counts.get(x, 0) + 1
        left = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        geo[k] = {'left': left, 'right': percentile([ln.x1 for ln in body_lines], 0.85)}
    gaps = []
    for a, b in zip(flow_lines, flow_lines[1:]):
        if a.page == b.page and a.col == b.col and abs(a.size - body) < 0.6 and abs(b.size - body) < 0.6:
            g = b.top - a.top
            if 0 < g < body * 3:
                gaps.append(g)
    leading = median(gaps) or body * 1.25
    # hyphenated words that really have a hyphen, seen whole on a line somewhere
    real_hyphens = set()
    for ln in flow_lines:
        for m in rx(r'(\p{L}+)-(\p{L}+)').finditer(ln.text):
            real_hyphens.add((m.group(1) + '-' + m.group(2)).lower())
    stats = {'hyphens': 0, 'carried': 0}

    # headings by size: the larger, the higher
    def is_heading_line(ln):
        return ln.size >= body * 1.12 or (ln.bold and len(ln.text) < 90 and not test(r'[.,;]$', ln.text))
    blocks = []
    cur = prev = None
    for ln in flow_lines:
        head = is_heading_line(ln)
        fresh = not cur
        if cur:
            g = geo.get('%d:%d' % (ln.page, ln.col)) or {'left': ln.x0, 'right': ln.x1}
            pg = geo.get('%d:%d' % (prev.page, prev.col)) or {'left': prev.x0, 'right': prev.x1}
            same_place = ln.page == prev.page and ln.col == prev.col
            ends_sentence = test(r'[.!?:\u201d"\u2019)]$', prev.text)
            prev_short = prev.x1 < pg['right'] - prev.size * 2.5
            indented = ln.size * 0.6 < ln.x0 - g['left'] < ln.size * 6
            if head != cur.head or abs(ln.size - prev.size) > 0.6 or (ln.bold != prev.bold and not head):
                fresh = True
            elif head:
                fresh = not same_place or ln.top - prev.top > ln.size * 1.8
            elif same_place:
                fresh = ln.top - prev.top > leading * 1.35 or indented or (prev_short and ends_sentence)
            else:
                fresh = indented or (prev_short and ends_sentence) or (ends_sentence and ln.x0 - g['left'] > 2)
                if not fresh:
                    stats['carried'] += 1
        if fresh:
            cur = Block(head, ln)
            blocks.append(cur)
        cur.lines.append(ln)
        if len(cur.lines) == 1:
            cur.segs = [{'text': s['text'].lstrip(WS_CHARS) if s['text'].strip(WS_CHARS) else s['text'], 'sup': s['sup']} for s in ln.segs]
        else:
            last = cur.segs[-1]
            joined = join_line_text(last['text'], ln.segs[0]['text'] if ln.segs else '', real_hyphens)
            if joined['hyphen']:
                stats['hyphens'] += 1
            last['text'] = joined['text']
            cur.segs.extend({'text': s['text'], 'sup': s['sup']} for s in ln.segs[1:])
            cur.italic = cur.italic and ln.italic
        prev = ln
    # the title and byline at the top of the first page
    first_page = [b for b in blocks if b.page == 0 and b.top < (laid[0]['height'] or 842) * 0.45]
    biggest = sorted(first_page, key=lambda b: -b.size)[0] if first_page else None
    title_block = byline_block = None
    if biggest and biggest.size >= body * 1.4:
        title_block = biggest
        suggest(book, 'title', squash(''.join(s['text'] for s in biggest.segs)), 'the largest words on the first page')
        at = next(i for i, b in enumerate(blocks) if b is biggest)
        after = blocks[at + 1] if at + 1 < len(blocks) else None
        t = squash(''.join(s['text'] for s in after.segs)) if after else ''
        if (after and after.page == 0 and len(t) < 120 and not test(r'[.:]$', t)
                and test(r"^(by\s+)?(\p{Lu}[\p{L}'.-]*\s?){2,}((,|and|&)\s*(\p{Lu}[\p{L}'.-]*\s?){2,})*$", t, 'u')):
            byline_block = after
            names = replace(r'\s*,\s*', replace(r'\s+and\s+', replace(r'^by\s+', t, '', 'i'), '; ', 'g'), '; ', 'g')
            suggest(book, 'authors', names, 'the line under the title')
    head_sizes = sorted({_half(b.size) for b in blocks if b.head and b is not title_block}, reverse=True)

    def level_of(b):
        s = _half(b.size)
        r = head_sizes.index(s) if s in head_sizes else -1
        return min(4, 2 + max(0, r))
    # notes, linked from their numbers
    note_ids = {}
    for i, n in enumerate(notes):
        note_ids['%d:%s' % (n['page'], n['num'])] = 'pdfnote%d' % (i + 1)

    def note_ref(num, nid):
        if nid:
            return el('a', {'epub:type': 'noteref', 'href': '#' + nid, 'class': 'noteref', 'id': nid + '-ref'}, [el('sup', {}, [tx(num)])])
        return el('sup', {}, [tx(num)])

    def seg_nodes(b):
        out = []
        for s in b.segs:
            if not s['text']:
                continue
            if s['sup']:
                num = s['text'].strip(WS_CHARS)
                out.append(note_ref(num, note_ids.get('%d:%s' % (b.page, num)) or note_ids.get('%d:%s' % (b.page + 1, num))))
            else:
                # superscript digits typed as characters, linked when a note has that number
                for k, p in enumerate(split('([' + _SUPERSCRIPTS + ']+)', s['text'])):
                    if not p:
                        continue
                    if k % 2:
                        num = ''.join(SUPERSCRIPT_DIGITS[c] for c in p)
                        out.append(note_ref(num, note_ids.get('%d:%s' % (b.page, num))))
                    else:
                        out.append(tx(p))
        if out and out[0].t == 3:
            out[0].v = out[0].v.lstrip(WS_CHARS)
        if out and out[-1].t == 3:
            out[-1].v = out[-1].v.rstrip(WS_CHARS)
        return out
    nodes, page_of_node = [], []
    for b in blocks:
        if b is title_block:
            n = el('h1', {}, seg_nodes(b))
        elif b is byline_block:
            n = el('p', {'class': 'byline'}, seg_nodes(b))
        elif b.head:
            n = el('h%d' % level_of(b), {}, seg_nodes(b))
        else:
            inner = seg_nodes(b)
            n = el('p', {}, [el('em', {}, inner)] if b.italic and len(b.lines) > 1 else inner)
        nodes.append(n)
        page_of_node.append(b.page)
    # chapters: by the PDF's bookmarks if it has them, else by its headings when it is long
    words = count_words(nodes_text(nodes))
    outline = sorted((o for o in opts.get('outline') or [] if o.get('level') == 1 and (o.get('page') or 0) >= 0 and o.get('page') is not None),
                     key=lambda o: o['page'])
    chapters = []
    if len(outline) >= 2:
        start = 0
        cuts = []
        for o in outline:
            idx = next((i for i, p in enumerate(page_of_node) if p >= o['page']), -1)
            cuts.append({'idx': len(nodes) if idx < 0 else idx, 'title': o.get('title')})
        if cuts[0]['idx'] > 0:
            first_title = book.suggestions['title'][0]['value'] if book.suggestions['title'] else ''
            chapters.append(make_chapter(first_title, nodes[:cuts[0]['idx']]))
        for i, c in enumerate(cuts):
            end = cuts[i + 1]['idx'] if i + 1 < len(cuts) else len(nodes)
            if end > c['idx']:
                chapters.append(make_chapter(c['title'], nodes[max(c['idx'], start):end]))
            start = end
        add_issue(book, 'pdf-bookmarks', 'note', 'Chapters from the PDF\u2019s %s' % plural(len(outline), 'bookmark'),
                  'Each top-level bookmark starts a chapter and becomes an entry in the contents.')
    elif words > 9000:
        top = 'h2' if head_sizes else None
        part = None
        for n in nodes:
            if top and n.n == top and part and count_words(nodes_text(part.nodes)) > 300:
                chapters.append(part)
                part = None
            if not part:
                part = make_chapter(squash(text_of(n)) if n.n == top else '', [])
            part.nodes.append(n)
        if part:
            chapters.append(part)
    else:
        chapters = [make_chapter('', nodes)]
    # the notes go at the end of the chapter that refers to them
    for n in notes:
        nid = note_ids['%d:%s' % (n['page'], n['num'])]
        holder = next((c for c in chapters if find_in(c.nodes, lambda x: x.a is not None and x.a.get('id') == nid + '-ref')), None) or chapters[-1]
        holder.nodes.append(el('aside', {'epub:type': 'footnote', 'id': nid, 'class': 'footnote'},
                               [el('p', {}, [el('a', {'href': '#' + nid + '-ref', 'class': 'noteback'}, [tx(n['num'])]), tx(' ' + n['text'])])]))
    book.chapters = [c for c in chapters if has_content(c.nodes)]
    # details
    info_title = squash(info.get('title') or '')
    if info_title and not looks_like_file_name(info_title) and not test(r'^microsoft (word|powerpoint)', info_title, 'i'):
        suggest(book, 'title', info_title, 'the PDF\u2019s own details')
    elif info_title:
        add_issue(book, 'pdf-junk-title', 'note', 'The PDF calls itself "%s"' % info_title,
                  'That is the name of the file it was made from, not a title, so it is not used.')
    info_author = squash(info.get('author') or '')
    if info_author and not test(PLACEHOLDER_PEOPLE, info_author, 'i'):
        suggest(book, 'authors', info_author, 'the PDF\u2019s own details')
    if info.get('lang'):
        book.meta['language'] = info['lang']
    if info.get('subject'):
        book.meta['description'] = squash(info['subject'])
    # what was done
    with_cols = sum(1 for p in laid if p['gutter'])
    parts = ['Read the words off %s and put them back together as %s that reflow to any screen and text size.'
             % (plural(text_pages, 'page'), plural(sum(1 for b in blocks if not b.head), 'paragraph'))]
    if with_cols:
        parts.append('%s %s set in two columns; each column is read in turn, as you would read it.'
                     % (plural(with_cols, 'page'), 'was' if with_cols == 1 else 'were'))
    add_issue(book, 'pdf-reflow', 'note', 'A PDF made to flow', ' '.join(parts))
    if heads or numbers:
        which = (plural(heads, 'running head') if heads else '') + (' and ' if heads and numbers else '') + (plural(numbers, 'page number') if numbers else '')
        add_issue(book, 'pdf-heads', 'note', 'Running heads and page numbers taken out',
                  '%s that repeat at the top or foot of every page (%s) would otherwise land in the middle of sentences.'
                  % (plural(heads + numbers, 'line'), which))
    if stats['hyphens']:
        add_issue(book, 'pdf-hyphens', 'note', '%s split at line ends made whole' % plural(stats['hyphens'], 'word'),
                  'Words broken with a hyphen to fit a printed line are joined again; real hyphens, like those in words written with one '
                  'elsewhere in the text, are kept.')
    if stats['carried']:
        add_issue(book, 'pdf-carried', 'note', '%s carried across columns and pages joined' % plural(stats['carried'], 'paragraph'),
                  'A paragraph that ran on to the next column or page is one paragraph again rather than two halves.')
    if notes:
        add_issue(book, 'pdf-notes', 'note', '%s moved to the end of the chapter' % plural(len(notes), 'footnote'),
                  'Each is linked from its number in the text and links back.')
    pics = sum(p.get('pictures') or 0 for p in pages)
    if pics:
        add_issue(book, 'pdf-pictures', 'shows', '%s not carried over' % plural(pics, 'picture'),
                  'Pictures, charts and diagrams stay in the PDF; only the words come across. Keep the PDF for them.', fixed=False)
    blank = len(pages) - text_pages
    if blank:
        add_issue(book, 'pdf-blank', 'shows', '%s with no words' % plural(blank, 'page'),
                  '%s (a scan or a full-page image), so nothing could be read from %s.'
                  % ('It is a picture of a page' if blank == 1 else 'They are pictures of pages', 'it' if blank == 1 else 'them'), fixed=False)
    finish_plain(book, False)
    return book


# ---------------------------------------------------------------- reading the pieces of text off a PDF with pypdf (optional)

try:
    import pypdf
except ImportError:  # pypdf is optional
    pypdf = None

NO_PYPDF = ('Reading PDFs here needs the pypdf package (pip install pypdf). Without it, open this PDF in the Pocket edition browser '
            'app, which reads PDFs itself.')
LOCKED = ('This PDF is locked with a password. Give the password with --password to open it; it is only used here, to unlock the '
          'file, and the e-book made from it has no password.')
WRONG_PASSWORD = 'That password did not open it. Try again with the password you were given for this PDF.'
PASSWORD_NOTE = {'code': 'pdf-password', 'level': 'note', 'title': 'Opened with its password', 'fixed': None, 'count': 1,
                 'detail': 'The password was used here to unlock the file and was not kept. The e-book made from it has no password.'}
IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def have_pypdf():
    return pypdf is not None


def _mult(m, n):
    """The product of two PDF matrices [a b c d e f]."""
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]


class _Widths:
    """Glyph widths of a font, in thousandths of the font size."""

    def __init__(self, font_dict):
        self.table, self.default = {}, 500
        if font_dict is None:
            return
        try:  # pypdf's own font metrics know the fourteen standard fonts too
            from pypdf.generic._font import Font
            widths = Font.from_font_resource(font_dict).character_widths
            self.table = {k: v for k, v in widths.items() if k != 'default'}
            self.default = widths.get('default') or self.default
            return
        except Exception:  # an older pypdf: the font's own table, where it has one
            pass
        try:
            first = int(font_dict.get('/FirstChar', 0))
            for k, w in enumerate(font_dict['/Widths'].get_object()):
                self.table[chr(first + k)] = float(w)
        except Exception:
            pass

    def of(self, text):
        return sum(self.table.get(c, self.default) for c in text)


class _PageReader:
    """Follows pypdf through a page's content, collecting the pieces of text as pdf.js reports them to the browser."""

    def __init__(self, page):
        self.items, self.pictures = [], 0
        self.spacing = {'Tc': 0.0, 'Tw': 0.0, 'Tz': 100.0, 'Ts': 0.0}
        self.saved, self.shown, self.widths = [], None, {}
        # forms drawn on the page: their resources, where they sit, and the text seen inside them
        try:
            resources = page['/Resources'].get_object()
        except (KeyError, TypeError, AttributeError):
            resources = {}
        self.forms = [{'resources': resources, 'matrix': IDENTITY, 'items': []}]

    def xobject(self, name):
        try:
            return self.forms[-1]['resources']['/XObject'][name].get_object()
        except (KeyError, TypeError, AttributeError):
            return None

    def before(self, op, operands, cm, tm):
        # pypdf does not report spacing, so it is followed here, as the text is shown
        sp = self.spacing
        if op in (b'Tc', b'Tw', b'Tz', b'Ts') and operands:
            sp[op.decode()] = float(operands[0])
        elif op == b'"' and len(operands) >= 3:
            sp['Tw'], sp['Tc'] = float(operands[0]), float(operands[1])
        elif op == b'q':
            self.saved.append(dict(sp))
        elif op == b'Q' and self.saved:
            self.spacing = self.saved.pop()
        elif op in (b'Tj', b'TJ', b"'", b'"'):
            self.shown = dict(sp)
        elif op == b'INLINE IMAGE':
            self.pictures += 1
        elif op == b'Do' and operands:
            x = self.xobject(operands[0])
            kind = x.get('/Subtype') if x is not None else None
            if kind == '/Image':
                self.pictures += 1
            form_matrix = [float(v) for v in x.get('/Matrix', IDENTITY)] if kind == '/Form' else IDENTITY
            inner = x.get('/Resources') if kind == '/Form' else None
            self.forms.append({'resources': inner.get_object() if inner is not None else self.forms[-1]['resources'],
                               'matrix': _mult(_mult(form_matrix, [float(v) for v in cm]), self.forms[-1]['matrix']), 'items': []})

    def after(self, op, operands, cm, tm):
        if op == b'Do' and len(self.forms) > 1:
            done = self.forms.pop()['items']
            # pypdf also reports a form's whole text again, at the place it was drawn: that copy is left out
            if len(done) > 1 and _compact(done[-1]['str']) == _compact(''.join(i['str'] for i in done[:-1])):
                done.pop()
            self.forms[-1]['items'].extend(done)

    def text(self, text, cm, tm, font_dict, font_size):
        if not text or not text.strip(WS_CHARS) or not font_size:
            return
        m = _mult(_mult([float(v) for v in tm], [float(v) for v in cm]), self.forms[-1]['matrix'])
        # text turned on its side is left alone, as the browser does
        if abs(m[1]) > abs(m[0]) * 0.2:
            return
        sp = self.shown or self.spacing
        key = id(font_dict)
        if key not in self.widths:
            self.widths[key] = _Widths(font_dict)
        scale_x, scale_y = math.hypot(m[0], m[1]), math.hypot(m[2], m[3])
        advance = (self.widths[key].of(text) / 1000 * font_size + sp['Tc'] * len(text) + sp['Tw'] * text.count(' ')) * sp['Tz'] / 100
        name = str(font_dict.get('/BaseFont', '')) if font_dict else ''
        self.forms[-1]['items'].append({
            'str': text.replace('\n', ' '), 'x': m[4], 'y': m[5] + sp['Ts'] * scale_y, 'w': advance * scale_x, 'size': font_size * scale_y,
            'bold': test(r'bold|black|heavy|semibold|demi', name, 'i'), 'italic': test(r'italic|oblique', name, 'i')})


def _compact(s):
    return rx(r'\s+').sub('', s)


def pdf_pages(reader):
    """Every page as the browser hands it to read_pdf_pages: its size, its pieces of text and how many pictures it has."""
    pages = []
    for page in reader.pages:
        box = page.cropbox
        width, height = float(box.width), float(box.height)
        if (page.get('/Rotate') or 0) % 180:
            width, height = height, width
        pr = _PageReader(page)
        page.extract_text(visitor_operand_before=pr.before, visitor_operand_after=pr.after, visitor_text=pr.text)
        pages.append({'width': width, 'height': height, 'items': pr.forms[0]['items'], 'pictures': pr.pictures})
    return pages


def pdf_details(reader):
    """The document's own details (title, author, subject, language) and its top-level bookmarks."""
    info, outline = {}, []
    try:
        meta = reader.metadata or {}
        info = {'title': meta.get('/Title'), 'author': meta.get('/Author'), 'subject': meta.get('/Subject')}
        lang = reader.trailer['/Root'].get('/Lang')
        if lang:
            info['lang'] = str(lang)
    except Exception:  # damaged details are simply left out, as the browser does
        pass
    try:
        for entry in reader.outline or []:
            if not isinstance(entry, list):
                page = reader.get_destination_page_number(entry)
                if page is not None and page >= 0:
                    outline.append({'title': str(entry.title), 'level': 1, 'page': page})
    except Exception:  # bookmarks are optional
        pass
    return info, outline


def open_pdf(data, file_name, password=None):
    """A book from a PDF read with pypdf; unreadable, saying why, without pypdf or the right password."""
    def fail(msg):
        b = new_book(file_name, 'pdf', len(data))
        b.unreadable = msg
        return b
    if pypdf is None:
        return fail(NO_PYPDF)
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    used_password = False
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        # many PDFs are locked only against printing or copying, and open without a password
        if reader.is_encrypted and not reader.decrypt(''):
            if not password:
                return fail(LOCKED)
            if not reader.decrypt(password):
                return fail(WRONG_PASSWORD)
            used_password = True
        pages = pdf_pages(reader)
        info, outline = pdf_details(reader)
    except Exception as e:  # pypdf's own errors, a missing decryption library, and damage of every kind
        why = str(e) or type(e).__name__
        if 'cryptography' in why or 'AES' in why:
            return fail('Unlocking this PDF needs the cryptography package as well as pypdf (pip install cryptography).')
        return fail('This PDF is damaged and the reader could not open it (%s). If it opens in another program, print it to a new PDF '
                    'from there and open that.' % why[:80])
    book = read_pdf_pages(pages, file_name, {'info': info, 'outline': outline, 'size': len(data)})
    if used_password and not book.unreadable:
        book.issues.insert(0, dict(PASSWORD_NOTE))
        # only that it had one is kept, so a saved pile can say the password is needed again
        book.password = True
    return book
