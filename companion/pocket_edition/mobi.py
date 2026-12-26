"""Old Kindle and Palm books: .mobi, .prc, .pdb (45-mobi.js)."""

from .book import add_issue, author_sort, chapter_title_from, count_words, find_in, has_content, make_chapter, new_book, nodes_text, split_authors
from .compat import num_str, parse_int, rx, split, test
from .core import decode_as, latin1, sniff_image, u16be, u32be
from .epub import is_cover_only
from .formats import finish_plain, read_text
from .markup import el, find_all, parse_markup, sanitize_nodes, squash, text_of


def palmdoc_decompress(src):
    """PalmDOC's simple LZ77 compression."""
    src = bytes(src)
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        i += 1
        if c == 0 or 9 <= c <= 0x7F:
            out.append(c)
        elif 1 <= c <= 8:
            out += src[i:i + c]
            i = min(n, i + c)
        elif c >= 0xC0:
            out += bytes((0x20, c ^ 0x80))
        else:
            if i >= n:
                break
            m = ((c << 8) | src[i]) & 0x3FFF
            i += 1
            dist, length = m >> 3, (m & 7) + 3
            if not dist or dist > len(out):
                continue
            for _ in range(length):
                out.append(out[-dist])
    return bytes(out)


def trim_trailing(data, flags):
    """Take off the bytes Mobipocket hangs off the end of each text record."""
    end = len(data)
    f = flags >> 1
    while f:
        if f & 1:
            num = 0
            for k in range(max(0, end - 4), end):
                v = data[k]
                if v & 0x80:
                    num = 0
                num = ((num << 7) | (v & 0x7F)) & 0xFFFFFFFF
            end -= min(num, end)
        f >>= 1
    if flags & 1 and end > 0:
        end -= (data[end - 1] & 3) + 1
    return data[:max(0, end)]


MOBI_LOCALES = {9: 'en', 5: 'cs', 0x1b: 'sk', 7: 'de', 0xc: 'fr', 0xa: 'es', 0x10: 'it', 0x15: 'pl', 0x13: 'nl', 0x16: 'pt', 0x19: 'ru',
                0xe: 'hu', 0x1d: 'sv', 6: 'da'}


def _js_last_index_of(s, sub, frm):
    """String.prototype.lastIndexOf(sub, frm)."""
    frm = max(0, min(frm, len(s)))
    return s.rfind(sub, 0, frm + len(sub))


def read_mobi(data, file_name):
    b = bytes(data)
    m = rx(r'\.(\w+)$').search(file_name)
    ext = m.group(1) if m else 'mobi'
    fmt = 'azw3' if test('azw3', ext, 'i') else 'prc' if test('prc', ext, 'i') else 'pdb' if test('pdb', ext, 'i') else 'mobi'
    book = new_book(file_name, fmt, len(b))
    if len(b) < 86:
        book.unreadable = 'The file is too short to be a book.'
        return book
    kind = latin1(b, 60, 68)
    num_recs = u16be(b, 76)
    offs = [u32be(b, 78 + 8 * i) for i in range(num_recs)]

    def rec(i):
        if i >= num_recs or i < 0:
            return b''
        return b[offs[i]:offs[i + 1] if i + 1 < num_recs else len(b)]
    r0 = rec(0)
    compression, text_length, text_records, encryption = u16be(r0, 0), u32be(r0, 4), u16be(r0, 8), u16be(r0, 12)
    if kind == 'TEXtREAd':
        parts = [palmdoc_decompress(rec(i)) if compression == 2 else rec(i) for i in range(1, text_records + 1)]
        whole = b''.join(parts)
        tb = read_text(whole[:text_length] if text_length else whole, rx(r'\.\w+$').sub('.txt', file_name, count=1))
        tb.format, tb.file_name, tb.size = 'pdb', file_name, len(b)
        add_issue(tb, 'palmdoc', 'note', 'A Palm e-text',
                  'An early e-book format: plain text without chapters or styling. Chapters were found from the headings.')
        return tb
    if kind != 'BOOKMOBI' or latin1(r0, 16, 20) != 'MOBI':
        book.unreadable = 'This is not a Mobipocket or Kindle book inside, whatever its name says.'
        return book
    header_len, encoding, version = u32be(r0, 20), u32be(r0, 28), u32be(r0, 36)
    first_image = u32be(r0, 108)
    charset = 'utf-8' if encoding == 65001 else 'windows-1252'
    exth = {}
    if u32be(r0, 128) & 0x40:
        p = 16 + header_len
        if latin1(r0, p, p + 4) == 'EXTH':
            count = u32be(r0, p + 8)
            q = p + 12
            k = 0
            while k < count and q + 8 <= len(r0):
                t, ln = u32be(r0, q), u32be(r0, q + 4)
                if ln < 8:
                    break
                exth.setdefault(t, []).append(r0[q + 8:q + ln])
                q += ln
                k += 1

    def ex(t):
        return rx(r'\0+$').sub('', decode_as(exth[t][0], charset)) if t in exth else ''

    def ex_num(t):
        return u32be(exth[t][0], 0) if t in exth and len(exth[t][0]) >= 4 else None
    if encryption != 0 or (208 in exth and encryption):
        book.locked = 'Amazon'
        book.unreadable = ('This book is locked with Amazon\u2019s copy protection (DRM). Only a Kindle or the Kindle app registered to the '
                           'account that bought it can open it. Pocket edition does not remove locks.')
        add_issue(book, 'locked', 'stop', 'Locked by the shop that sold it', book.unreadable, fixed=False)
        return book
    if compression == 17480:
        book.unreadable = ('This file uses the Huffman compression Amazon keeps for its own dictionaries and magazines, which nothing '
                           'outside Amazon\u2019s software reads. Send it to your Kindle as it is.')
        return book
    full_name = decode_as(r0[u32be(r0, 84):u32be(r0, 84) + u32be(r0, 88)], charset)
    kf8_boundary = ex_num(121)
    if version >= 8 and not (kf8_boundary and kf8_boundary != 0xFFFFFFFF):
        book.unreadable = ('This is a newer Kindle book (AZW3, also called KF8) with no copy of the text in the older format inside, and '
                           'Pocket edition only reads the older one. The free program calibre converts AZW3 files to EPUB; open that here to '
                           'mend and send it.')
        return book
    extra_flags = u16be(r0, 0xF2) if header_len >= 0xE4 else 0
    parts = []
    for i in range(1, text_records + 1):
        raw = trim_trailing(rec(i), extra_flags)
        parts.append(palmdoc_decompress(raw) if compression == 2 else raw)
    text = b''.join(parts)
    if text_length and len(text) > text_length:
        text = text[:text_length]
    # put a target at every byte position a link points to
    s = text.decode('latin-1')
    targets = {int(t) for t in (x.group(1) for x in rx(r'''filepos\s*=\s*['"]?0*(\d+)''', 'gi').finditer(s))}
    for target in sorted((t for t in targets if t <= len(s)), reverse=True):
        pos = target
        lt, gt = _js_last_index_of(s, '<', pos), _js_last_index_of(s, '>', pos - 1)
        if lt > gt:
            pos = lt
        # a target on a page break belongs to the page after it
        pb = rx(r'\s*<mbp:pagebreak\s*\/?>', 'i').match(s, pos, pos + 40)
        if pb:
            pos = pb.end()
        s = s[:pos] + '<a id="filepos' + str(target) + '"></a>' + s[pos:]
    html = decode_as(s.encode('latin-1'), charset)
    image_keys = {}

    def image_key(n):
        if n in image_keys:
            return image_keys[n]
        pic = rec(first_image + n - 1)
        kind_ = sniff_image(pic)
        key = 'mobi-image-%04d.%s' % (n, kind_['ext']) if kind_ else None
        if key:
            book.resources[key] = {'mime': kind_['mime'], 'bytes': pic, 'width': kind_['width'], 'height': kind_['height']}
        image_keys[n] = key
        return key
    # metadata
    meta = book.meta
    meta['title'] = ex(503) or squash(full_name)
    for t in exth.get(100, []):
        for name in split_authors(squash(decode_as(t, charset))):
            meta['authors'].append({'name': name, 'sort': author_sort(name)})
    meta['publisher'] = ex(101)
    meta['description'] = squash(text_of(parse_markup(ex(103), html=True).root))
    if ex(104):
        meta['identifier'] = 'urn:isbn:' + rx(r'[^\dXx]').sub('', ex(104))
    if ex(105):
        meta['subjects'] = [x for x in split(r';\s*', ex(105)) if x]
    meta['date'] = ex(106)[:10]
    meta['language'] = ex(524) or MOBI_LOCALES.get(u32be(r0, 92) & 0xFF) or ''
    cover_idx = ex_num(201)
    if cover_idx is not None and cover_idx != 0xFFFFFFFF:
        book.cover = image_key(cover_idx + 1)
    # split at page breaks, as the Kindle did
    body = rx(r'<\/body>[\s\S]*$', 'i').sub('', rx(r'^[\s\S]*?<body[^>]*>', 'i').sub('', html, count=1), count=1)
    segments = split(r'<mbp:pagebreak\s*\/?>', body, 'i')
    toc_links = []
    carry = []

    def src(s_, a=None):
        n = parse_int((a and (a.get('recindex') or a.get('hirecindex') or a.get('lorecindex'))) or s_, 10)
        return image_key(n) if n else None
    ctx = {'keep_class': False, 'src': src, 'href': lambda h: h if test(r'^(https?:|mailto:)', h, 'i') else h if h.startswith('#') else None}
    for i, seg in enumerate(segments):
        root = parse_markup(seg, html=True).root
        for a in find_all(root, lambda x: x.n == 'a' and x.a.get('filepos')):
            v = parse_int(a.a['filepos'], 10)
            toc_links.append({'text': squash(text_of(a)), 'target': 'filepos' + ('NaN' if v is None else num_str(v))})
        nodes = sanitize_nodes(root.c, ctx)
        if not has_content(nodes):
            # an empty page that only carries link targets: keep the targets with the next page
            carry.extend(el('a', {'id': x.a['id']}) for x in find_all(el('#', {}, nodes), lambda x: x.a is not None and x.a.get('id')))
            continue
        if carry:
            nodes[0:0] = carry
            carry = []
        title = chapter_title_from(nodes)
        prev = book.chapters[-1] if book.chapters else None
        if not title and prev and count_words(nodes_text(nodes)) < 25 and not find_in(nodes, lambda x: x.n == 'img'):
            prev.nodes.extend(nodes)
            prev.words_cache = None
            continue
        book.chapters.append(make_chapter(title, nodes, key='mobi%d' % i))
    # titles for chapters without a heading, from the book's own contents page
    for link in toc_links:
        ch = next((c for c in book.chapters if find_in(c.nodes, lambda x: x.a is not None and x.a.get('id') == link['target'])), None)
        if ch and not ch.title and link['text']:
            ch.title = link['text']
    # the opening page that only shows the cover
    if book.cover and book.chapters and is_cover_only(book.chapters[0], book.cover):
        book.chapters.pop(0)
    add_issue(book, 'mobi-old', 'note', 'An old Kindle format',
              'Send to Kindle\u2019s list of accepted files no longer includes .mobi, and Kobo, Apple Books and most other readers never '
              'opened it. The text, pictures, links and details are carried over into an EPUB.')
    if 121 in exth:
        add_issue(book, 'mobi-joint', 'note', 'Two copies of the book inside',
                  'Newer Kindle files carry an old and a new copy of the text. The old copy was read; it holds the same words.')
    had_cover = bool(book.cover)
    finish_plain(book, False)
    if had_cover:
        book.issues = [x for x in book.issues if x['code'] != 'no-cover']
    return book
