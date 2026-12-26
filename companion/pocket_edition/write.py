"""Making the EPUB, and the other things to take away (50-write.js)."""

import datetime as _dt
import re
import unicodedata

from .book import (BLOCKISH, FORMAT_NAMES, LANG_NAMES, LEVELS, author_sort, book_stats, build_toc, lang_base, make_chapter, plural,
                   size_text, split_by_size)
from .compat import WS_CHARS, en_gb, js_str, match_all, rx
from .core import READER_IMAGES, stable_uuid, write_zip
from .markup import clone, el, esc_attr, esc_text, serialize, squash, tx, walk

BASE_CSS = """/* Pocket edition: a light stylesheet that leaves type, size and margins to your reader */
body { margin: 0; padding: 0; widows: 2; orphans: 2; }
p { margin: 0; text-indent: 1.2em; }
h1 + p, h2 + p, h3 + p, h4 + p, h5 + p, h6 + p, hr + p, blockquote + p, table + p, ul + p, ol + p, figure + p, div + p, aside + p, .byline + p, .subtitle + p { text-indent: 0; }
h1, h2, h3, h4, h5, h6 { margin: 1.5em 0 0.7em; line-height: 1.25; page-break-after: avoid; break-after: avoid; -webkit-hyphens: none; hyphens: none; }
h1 { font-size: 1.6em; } h2 { font-size: 1.35em; } h3 { font-size: 1.15em; } h4, h5, h6 { font-size: 1em; }
.centred { text-align: center; text-indent: 0; }
.right { text-align: right; text-indent: 0; }
hr { border: 0; border-top: 1px solid; width: 25%; margin: 1.2em auto; }
blockquote { margin: 1em 1.5em; }
blockquote p, li p, td p { text-indent: 0; }
.epigraph { font-style: italic; }
.attribution { text-align: right; font-style: normal; text-indent: 0; }
.poem { margin: 1em 0 1em 1.5em; }
.stanza, .verse, .poem-title { text-indent: 0; margin: 0 0 1em; }
.poem-title { font-weight: bold; }
.byline, .subtitle { text-indent: 0; font-style: italic; margin: 0 0 1em; }
.blank { text-indent: 0; }
img { max-width: 100%; height: auto; }
figure { margin: 1em 0; text-align: center; }
figcaption { font-size: 0.9em; font-style: italic; }
table { border-collapse: collapse; margin: 1em 0; }
td, th { border: 1px solid; padding: 0.2em 0.4em; vertical-align: top; text-indent: 0; }
ul, ol { margin: 0.8em 0 0.8em 1.5em; padding: 0; }
li { margin: 0.2em 0; }
pre { white-space: pre-wrap; font-size: 0.85em; }
aside.footnote { font-size: 0.9em; margin: 0.6em 0; }
aside.footnote p { text-indent: 0; }
a.noteref { text-decoration: none; }
sup { line-height: 0; }
.smallcaps { font-variant: small-caps; }
.cover { margin: 0; padding: 0; text-align: center; text-indent: 0; }
.cover img { height: 100%; max-width: 100%; }
.title-page { text-align: center; text-indent: 0; margin-top: 30%; }
"""


def safe_file_part(s, max_len=80):
    t = unicodedata.normalize('NFC', js_str(s or '')).replace('\u2018', "'").replace('\u2019', "'")
    t = squash(rx(r'''[\\/:*?"<>|#%&{}$!@+=`^~[\]]+''').sub(' ', t))
    return re.sub(r'[ .]+\Z', '', t[:max_len or 80])


def output_name(book, kepub=False):
    """The file name a made book gets: 'Surname - Title.epub'."""
    a = book.meta['authors'][0] if book.meta['authors'] else None
    who = (a.get('sort') or a['name']).split(',')[0] if a else ''
    base = safe_file_part((who + ' - ' if who else '') + (book.meta['title'] or 'Book'), 90) or 'Book'
    return base + ('.kepub.epub' if kepub else '.epub')


def iso_now(when=None):
    d = when or _dt.datetime.now(_dt.timezone.utc)
    if d.tzinfo is None:
        d = d.astimezone()
    return d.astimezone(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


_SENTENCES = r'''[^.!?\u2026]*[.!?\u2026]+["'\u201d\u2019\u00bb\u201c)]*\s*|[^.!?\u2026]+$'''
_KOBO_BLOCKS = BLOCKISH | {'ul', 'ol', 'table', 'tr', 'tbody', 'thead', 'section', 'aside', 'figure'}


def kobo_spans(nodes):
    """Kobo's own flavour: every sentence wrapped so its reader can keep your place and show page counts."""
    para = 0

    def wrap_block(block):
        nonlocal para
        para += 1
        seg = 0

        def visit(lst):
            nonlocal seg
            out = []
            for n in lst:
                if n.t == 3:
                    if not n.v.strip(WS_CHARS):
                        out.append(n)
                        continue
                    for p in match_all(_SENTENCES, n.v) or [n.v]:
                        seg += 1
                        out.append(el('span', {'class': 'koboSpan', 'id': 'kobo.%d.%d' % (para, seg)}, [tx(p)]))
                elif n.t == 1 and n.n == 'img':
                    seg += 1
                    out.append(el('span', {'class': 'koboSpan', 'id': 'kobo.%d.%d' % (para, seg)}, [n]))
                elif n.t == 1:
                    n.c = visit(n.c)
                    out.append(n)
                else:
                    out.append(n)
            return out
        block.c = visit(block.c)

    def walk_blocks(lst):
        for n in lst:
            if n.t != 1:
                continue
            if any(k.t == 1 and k.n in _KOBO_BLOCKS for k in n.c):
                walk_blocks(n.c)
            elif n.n in BLOCKISH or n.n in ('figure', 'aside'):
                wrap_block(n)
    walk_blocks(nodes)
    return nodes


def xhtml_page(title, lang, body_nodes, css, kepub=False, body_class=None, epub_type=None):
    links = ''.join('<link rel="stylesheet" type="text/css" href="%s"/>' % c for c in css)
    body = serialize(body_nodes)
    if kepub:
        body = '<div id="book-columns"><div id="book-inner">' + body + '</div></div>'
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="%s" lang="%s">\n<head>\n<meta charset="utf-8"/>\n<title>%s</title>\n%s\n'
            '</head>\n<body%s%s>\n%s\n</body>\n</html>\n'
            % (esc_attr(lang), esc_attr(lang), esc_text(title), links, ' class="' + body_class + '"' if body_class else '',
               ' epub:type="' + epub_type + '"' if epub_type else '', body))


class Made:
    """A made EPUB: its bytes, file name and a few counts."""

    def __init__(self, data, name, chapters, images, broken_links, dropped_images, kepub):
        self.bytes, self.name, self.chapters, self.images = data, name, chapters, images
        self.broken_links, self.dropped_images, self.kepub = broken_links, dropped_images, kepub


def _image_ext(mime):
    return 'jpg' if mime == 'image/jpeg' else 'svg' if mime == 'image/svg+xml' else mime.split('/')[1]


def build_epub(book, kepub=False, when=None, cover=None, images=None, max_chapter_bytes=None):
    """A clean EPUB 3 (with an NCX for older readers) from a book; cover and images may replace the book's own pictures."""
    when = when or _dt.datetime.now(_dt.timezone.utc)
    images_in = images or {}
    lang = book.meta['language'] or 'en'
    max_bytes = max_chapter_bytes or 260000
    toc_entries = build_toc(book)
    # chapters, split if too large for older readers
    chapters = []
    for ch in book.chapters:
        copy = make_chapter(ch.title, clone(ch.nodes), key=ch.key, part=ch.part, part_start=ch.part_start, continued=ch.continued)
        for part in split_by_size(copy, max_bytes):
            part.key, part.part = ch.key, ch.part
            chapters.append(part)
    # pictures
    images_out = {}
    used_names = set()
    img_no = 0

    def image_for(key):
        nonlocal img_no
        if key in images_out:
            return images_out[key]
        r = images_in.get(key) or book.resources.get(key)
        if not r or r['mime'] not in READER_IMAGES:
            images_out[key] = None
            return None
        ext = _image_ext(r['mime'])
        base = safe_file_part(re.sub(r'\.[^.]+\Z', '', js_str(key).split('/')[-1]), 40)
        base = rx(r'\s+').sub('-', base).lower() or 'image'
        base = re.sub(r'[^a-z0-9._-]', '', base) or 'image'
        name = base + '.' + ext
        while name in used_names:
            img_no += 1
            name = '%s-%d.%s' % (base, img_no, ext)
        used_names.add(name)
        info = {'href': 'Images/' + name, 'mime': r['mime'], 'bytes': r['bytes'], 'id': 'img%d' % (len(images_out) + 1)}
        images_out[key] = info
        return info
    # cover
    cover_info = None
    if cover and cover.get('bytes'):
        cover_info = {'href': 'Images/cover.' + ('png' if cover['mime'] == 'image/png' else 'jpg'), 'mime': cover['mime'],
                      'bytes': cover['bytes'], 'id': 'cover-image'}
    elif book.cover:
        r = images_in.get(book.cover) or book.resources.get(book.cover)
        if r and r['mime'] in READER_IMAGES and r['mime'] != 'image/svg+xml':
            cover_info = {'href': 'Images/cover.' + ('jpg' if r['mime'] == 'image/jpeg' else r['mime'].split('/')[1]), 'mime': r['mime'],
                          'bytes': r['bytes'], 'id': 'cover-image'}
    if cover_info:
        used_names.add(cover_info['href'].split('/')[-1])
    # file names and where every id lives
    file_of = ['Text/ch%03d.xhtml' % (i + 1) for i in range(len(chapters))]
    id_home, key_home = {}, {}
    for i, c in enumerate(chapters):
        key_home.setdefault(c.key, i)
        seen = set()

        def note_id(x, i=i, seen=seen):
            if x.t != 1 or not x.a.get('id'):
                return
            if x.a['id'] in seen:
                x.a['id'] = x.a['id'] + '-' + str(i)
            seen.add(x.a['id'])
            id_home.setdefault(x.a['id'], []).append(i)
        for n in c.nodes:
            walk(n, note_id)
    counts = {'broken': 0, 'dropped': 0}

    def resolve_href(h, i):
        if re.match(r'(?i)(https?:|mailto:)', h):
            return h
        key, frag = None, ''
        if h.startswith('@'):
            k = h.find('#')
            key, frag = (h[1:], '') if k < 0 else (h[1:k], h[k + 1:])
        elif h.startswith('#'):
            frag = h[1:]
        else:
            return None
        if frag and frag in id_home:
            homes = id_home[frag]
            if i in homes and not key:
                pick = i
            elif key is not None:
                pick = next((x for x in homes if chapters[x].key == key), homes[0])
            else:
                pick = homes[0]
            return ('' if pick == i else file_of[pick].replace('Text/', '', 1)) + '#' + frag
        if key is not None and key in key_home:
            return file_of[key_home[key]].replace('Text/', '', 1)
        return None
    css = ['../Styles/pocket.css']
    book_css = '\n'.join(s.get('clean') or '' for s in book.styles).strip(WS_CHARS) if book.keep_look else ''
    if book_css:
        css.append('../Styles/book.css')
    chapter_files = []
    for i, c in enumerate(chapters):
        root = el('#', {}, c.nodes)

        # links and pictures pointed at their new homes
        def retarget(x, i=i):
            if x.t != 1:
                return
            kept = []
            for k in x.c:
                if k.t == 1:
                    if k.n == 'img':
                        im = image_for(k.a.get('src'))
                        if not im:
                            counts['dropped'] += 1
                            continue
                        k.a['src'] = '../' + im['href']
                        k.a.setdefault('alt', '')
                    if k.n == 'a' and 'href' in k.a:
                        r = resolve_href(k.a['href'], i)
                        if r is None:
                            counts['broken'] += 1
                            del k.a['href']
                        else:
                            k.a['href'] = r
                kept.append(k)
            x.c = kept
        walk(root, retarget)
        if kepub:
            kobo_spans(root.c)
        wrapped = [el('section', {'epub:type': 'part' if c.part_start else 'chapter', 'class': 'chapter'}, root.c)]
        chapter_files.append({'name': file_of[i], 'data': xhtml_page(c.title or book.meta['title'], lang, wrapped, css, kepub=kepub)})
    cover_page = None
    if cover_info:
        cover_page = {'name': 'Text/cover.xhtml', 'data': xhtml_page('Cover', lang, [el('div', {'class': 'cover'}, [
            el('img', {'src': '../' + cover_info['href'], 'alt': book.meta['title'] or 'Cover'})])], css, epub_type='cover')}
    # contents: chapter entries, mapped to the split files
    src_index = {}
    for i, ch in enumerate(book.chapters):
        src_index[i] = next((k for k, c in enumerate(chapters) if c.key == ch.key and not c.continued), -1)
    toc = []
    for e in toc_entries:
        target = src_index.get(e['ch'])
        if target is None or target < 0:
            target = 0
        anchored = e.get('anchor') and e['anchor'] in id_home
        if anchored:
            homes = id_home[e['anchor']]
            target = next((h for h in homes if chapters[h].key == chapters[target].key), homes[0])
        toc.append({'title': e['title'] or 'Section', 'href': file_of[target] + ('#' + e['anchor'] if anchored else ''), 'level': max(1, e.get('level') or 1)})
    if not toc and chapters:
        toc = [{'title': book.meta['title'] or 'Start', 'href': file_of[0], 'level': 1}]
    # nest the contents properly for nav and NCX
    nested = []
    stack = [{'level': 0, 'kids': nested}]
    for e in toc:
        while len(stack) > 1 and stack[-1]['level'] >= e['level']:
            stack.pop()
        node = {'title': e['title'], 'href': e['href'], 'kids': []}
        stack[-1]['kids'].append(node)
        stack.append({'level': e['level'], 'kids': node['kids']})

    def nav_list(lst):
        return '<ol>' + ''.join('<li><a href="%s">%s</a>%s</li>' % (esc_attr(n['href']), esc_text(n['title']), nav_list(n['kids']) if n['kids'] else '')
                                for n in lst) + '</ol>'
    landmarks = ('<nav epub:type="landmarks" hidden=""><ol>%s<li><a epub:type="toc" href="nav.xhtml">Contents</a></li>%s</ol></nav>'
                 % ('<li><a epub:type="cover" href="Text/cover.xhtml">Cover</a></li>' if cover_info else '',
                    '<li><a epub:type="bodymatter" href="%s">Start</a></li>' % file_of[0] if chapters else ''))
    nav = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
           'xml:lang="%s" lang="%s">\n<head><meta charset="utf-8"/><title>Contents</title>'
           '<link rel="stylesheet" type="text/css" href="Styles/pocket.css"/></head>\n'
           '<body>\n<nav epub:type="toc" id="toc"><h1>Contents</h1>%s</nav>\n%s\n</body>\n</html>\n'
           % (esc_attr(lang), esc_attr(lang), nav_list(nested), landmarks))
    # entries that lead to the same place share a play order, as the NCX rules require
    play = 0
    np_id = 0
    order_of = {}

    def ncx_points(lst, depth):
        nonlocal play, np_id
        out = []
        for n in lst:
            np_id += 1
            me = np_id
            if n['href'] not in order_of:
                play += 1
                order_of[n['href']] = play
            inner = '\n' + ncx_points(n['kids'], depth + 1) + '\n' + '  ' * depth if n['kids'] else ''
            out.append('%s<navPoint id="np%d" playOrder="%d"><navLabel><text>%s</text></navLabel><content src="%s"/>%s</navPoint>'
                       % ('  ' * depth, me, order_of[n['href']], esc_text(n['title']), esc_attr(n['href']), inner))
        return '\n'.join(out)

    def depth_of(lst):
        return max([1 + depth_of(n['kids']) for n in lst] or [0])
    meta = book.meta
    uid = meta['identifier'] or 'urn:uuid:' + stable_uuid(js_str(meta['title']) + '|' + book.file_name)
    points = ncx_points(nested, 1)
    ncx = ('<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="%s">\n'
           '<head><meta name="dtb:uid" content="%s"/><meta name="dtb:depth" content="%d"/><meta name="dtb:totalPageCount" content="0"/>'
           '<meta name="dtb:maxPageNumber" content="0"/></head>\n<docTitle><text>%s</text></docTitle>\n<navMap>\n%s\n</navMap>\n</ncx>\n'
           % (esc_attr(lang), esc_attr(uid), max(1, depth_of(nested)), esc_text(meta['title'] or 'Book'), points))
    # the package
    md = ['<dc:identifier id="bookid">%s</dc:identifier>' % esc_text(uid), '<dc:title id="title">%s</dc:title>' % esc_text(meta['title'] or 'Untitled')]
    for i, a in enumerate(meta['authors']):
        md.append('<dc:creator id="creator%d">%s</dc:creator>' % (i + 1, esc_text(a['name'])))
        md.append('<meta refines="#creator%d" property="role" scheme="marc:relators">aut</meta>' % (i + 1))
        md.append('<meta refines="#creator%d" property="file-as">%s</meta>' % (i + 1, esc_text(a.get('sort') or author_sort(a['name']))))
    md.append('<dc:language>%s</dc:language>' % esc_text(lang))
    if meta['publisher']:
        md.append('<dc:publisher>%s</dc:publisher>' % esc_text(meta['publisher']))
    if meta['date'] and re.fullmatch(r'\d{4}(-\d{2}(-\d{2})?)?', meta['date'], re.ASCII):
        md.append('<dc:date>%s</dc:date>' % esc_text(meta['date']))
    if meta['description']:
        md.append('<dc:description>%s</dc:description>' % esc_text(meta['description']))
    for s in meta.get('subjects') or []:
        md.append('<dc:subject>%s</dc:subject>' % esc_text(s))
    if meta['rights']:
        md.append('<dc:rights>%s</dc:rights>' % esc_text(meta['rights']))
    md.append('<meta property="dcterms:modified">%s</meta>' % iso_now(when))
    if meta['series']:
        md.append('<meta property="belongs-to-collection" id="series">%s</meta>' % esc_text(meta['series']))
        md.append('<meta refines="#series" property="collection-type">series</meta>')
        if meta['seriesIndex']:
            md.append('<meta refines="#series" property="group-position">%s</meta>' % esc_text(meta['seriesIndex']))
        md.append('<meta name="calibre:series" content="%s"/>' % esc_attr(meta['series']))
        if meta['seriesIndex']:
            md.append('<meta name="calibre:series_index" content="%s"/>' % esc_attr(meta['seriesIndex']))
    if cover_info:
        md.append('<meta name="cover" content="cover-image"/>')
    if book.fixed_layout:
        md.append('<meta property="rendition:layout">pre-paginated</meta>')
    man = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
           '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
           '<item id="css" href="Styles/pocket.css" media-type="text/css"/>']
    if book_css:
        man.append('<item id="css2" href="Styles/book.css" media-type="text/css"/>')
    if cover_info:
        man.append('<item id="cover-image" href="%s" media-type="%s" properties="cover-image"/>' % (cover_info['href'], cover_info['mime']))
        man.append('<item id="cover" href="Text/cover.xhtml" media-type="application/xhtml+xml"/>')
    for i, f in enumerate(chapter_files):
        man.append('<item id="ch%d" href="%s" media-type="application/xhtml+xml"/>' % (i + 1, f['name']))
    made_images = [im for im in images_out.values() if im]
    for im in made_images:
        man.append('<item id="%s" href="%s" media-type="%s"/>' % (im['id'], im['href'], im['mime']))
    spine = ((['<itemref idref="cover" linear="yes"/>'] if cover_info else []) + ['<itemref idref="ch%d"/>' % (i + 1) for i in range(len(chapter_files))]
             + ['<itemref idref="nav" linear="no"/>'])
    guide = '<guide>%s<reference type="toc" title="Contents" href="nav.xhtml"/>%s</guide>' % (
        '<reference type="cover" title="Cover" href="Text/cover.xhtml"/>' if cover_info else '',
        '<reference type="text" title="Start" href="%s"/>' % chapter_files[0]['name'] if chapter_files else '')
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="%s"%s>\n'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">\n%s\n</metadata>\n<manifest>\n%s\n</manifest>\n'
           '<spine toc="ncx"%s>\n%s\n</spine>\n%s\n</package>\n'
           % (esc_attr(lang), ' prefix="rendition: http://www.idpf.org/vocab/rendition/#"' if book.fixed_layout else '', '\n'.join(md), '\n'.join(man),
              ' page-progression-direction="rtl"' if book.rtl else '', '\n'.join(spine), guide))
    container = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>\n</container>\n')
    files = [{'name': 'mimetype', 'data': 'application/epub+zip', 'store': True},
             {'name': 'META-INF/container.xml', 'data': container},
             {'name': 'OEBPS/content.opf', 'data': opf},
             {'name': 'OEBPS/nav.xhtml', 'data': nav},
             {'name': 'OEBPS/toc.ncx', 'data': ncx},
             {'name': 'OEBPS/Styles/pocket.css', 'data': BASE_CSS}]
    if book_css:
        files.append({'name': 'OEBPS/Styles/book.css', 'data': book_css + '\n'})
    if cover_page:
        files.append({'name': 'OEBPS/' + cover_page['name'], 'data': cover_page['data']})
    if cover_info:
        files.append({'name': 'OEBPS/' + cover_info['href'], 'data': cover_info['bytes'], 'store': True})
    for f in chapter_files:
        files.append({'name': 'OEBPS/' + f['name'], 'data': f['data']})
    for im in made_images:
        files.append({'name': 'OEBPS/' + im['href'], 'data': im['bytes'], 'store': im['mime'] != 'image/svg+xml'})
    data = write_zip(files, when)
    return Made(data, output_name(book, kepub), len(chapters), len(made_images) + (1 if cover_info else 0), counts['broken'], counts['dropped'], kepub)


# ---------------------------------------------------------------- other things to take away

_TEXT_BLOCKS = BLOCKISH | {'ul', 'ol', 'table', 'tr', 'section', 'aside', 'figure'}


def book_to_text(book):
    """The book as plain text: title, author, then each chapter's paragraphs."""
    lines = [book.meta['title'] or 'Untitled']
    if book.meta['authors']:
        lines.append(', '.join(a['name'] for a in book.meta['authors']))
    lines.append('')

    def block(n, out):
        if n.t == 3:
            out.append(n.v)
            return
        if n.t != 1:
            return
        if n.n == 'br':
            out.append('\n')
            return
        if n.n == 'img':
            if n.a.get('alt'):
                out.append('[Picture: ' + n.a['alt'] + ']')
            return
        for k in n.c:
            block(k, out)
    for ch in book.chapters:
        lines.append('')
        paras = []

        def visit(lst):
            for n in lst:
                if n.t != 1:
                    if n.t == 3 and n.v.strip(WS_CHARS):
                        paras.append(n.v.strip(WS_CHARS))
                    continue
                has_block = any(k.t == 1 and k.n in _TEXT_BLOCKS for k in n.c)
                if n.n == 'hr':
                    paras.append('* * *')
                    continue
                if n.n == 'li':
                    o = []
                    block(n, o)
                    paras.append('- ' + squash(''.join(o)))
                    continue
                if n.n == 'tr':
                    cells = []
                    for c in n.c:
                        if c.t == 1:
                            o = []
                            block(c, o)
                            cells.append(squash(''.join(o)))
                    paras.append(' | '.join(cells))
                    continue
                if has_block or n.n in ('ul', 'ol', 'table', 'tbody', 'thead'):
                    visit(n.c)
                    continue
                o = []
                block(n, o)
                t = rx(r' *\n *').sub('\n', rx(r'[ \t\u00a0]+').sub(' ', ''.join(o))).strip(WS_CHARS)
                if not t:
                    continue
                paras.append(t.upper() if n.n in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6') else t)
        visit(ch.nodes)
        lines.append('\n\n'.join(paras))
    return rx(r'\n{3,}').sub('\n\n', '\n'.join(lines)) + '\n'


def mend_report(book):
    """A plain record of what was found and done, for keeping with the book."""
    out = [book.meta['title'] or book.file_name,
           'From: %s (%s, %s)' % (book.file_name, FORMAT_NAMES.get(book.format) or book.format, size_text(book.size))]
    if book.unreadable:
        out += ['', 'Could not be made into an e-book: ' + book.unreadable]
        return '\n'.join(out) + '\n'
    st = book_stats(book)
    out.append('Author: %s' % (', '.join(a['name'] for a in book.meta['authors']) or 'not given'))
    out.append('Language: %s' % (LANG_NAMES.get(lang_base(book.meta['language'])) or book.meta['language']))
    out.append('%s, %s words, about %s to read' % (plural(st['chapters'], 'chapter'), en_gb(st['words']), plural(st['minutes'], 'minute')))
    for level in ('stop', 'shows', 'tidy', 'note'):
        found = [i for i in book.issues if i['level'] == level]
        if not found:
            continue
        out += ['', LEVELS[level].upper()]
        for i in found:
            out.append('- %s%s. %s' % (i['title'], ' (not fixed: needs you)' if i.get('fixed') is False else '', i['detail']))
    return '\n'.join(out) + '\n'


def csv_cell(v):
    s = '' if v is None else js_str(v)
    return '"' + s.replace('"', '""') + '"' if re.search(r'[",\n\r]', s) else s


CSV_COLUMNS = ['File', 'Format', 'Title', 'Author', 'Author sort', 'Series', 'Number', 'Language', 'Words', 'Chapters', 'Would be turned away',
               'Shows wrong', 'Fights your reader', 'Still needs you', 'Status', 'Made as']


def pile_csv(books, names=None):
    """A list of the pile for a spreadsheet (UTF-8 with a byte-order mark, as Excel likes); names may replace the File column."""
    rows = [CSV_COLUMNS]
    for k, b in enumerate(books):
        st = {'words': '', 'chapters': ''} if b.unreadable else book_stats(b)

        def n(lv, b=b):
            return sum(1 for i in b.issues if i['level'] == lv)
        m = b.meta
        rows.append([names[k] if names else b.file_name, FORMAT_NAMES.get(b.format) or b.format, m['title'],
                     '; '.join(a['name'] for a in m['authors']),
                     '; '.join('' if a.get('sort') is None else js_str(a['sort']) for a in m['authors']),
                     m['series'], m['seriesIndex'], m['language'],
                     st['words'], st['chapters'], n('stop'), n('shows'), n('tidy'),
                     sum(1 for i in b.issues if i.get('fixed') is False and i['level'] != 'note'),
                     'cannot be made: ' + b.unreadable if b.unreadable else 'ready', '' if b.unreadable else output_name(b)])
    return '\ufeff' + '\r\n'.join(','.join(csv_cell(c) for c in r) for r in rows) + '\r\n'


# ---------------------------------------------------------------- getting books onto a device

DEVICES = {
    'kindle': {'name': 'Kindle', 'how': 'Send to Kindle', 'ext': '.epub', 'emailFiles': 25, 'emailBytes': 50 * 1048576, 'webBytes': 200 * 1048576,
               'steps': ['Email the files to your Kindle address (it ends in @kindle.com) from an address you have approved, '
                         'or drag them onto the Send to Kindle web page.',
                         'Each email can carry 25 files and 50 MB in all; the web page takes files up to 200 MB.',
                         'They appear in your library a few minutes later, converted by Amazon for your Kindle.']},
    'kobo': {'name': 'Kobo', 'how': 'a USB cable', 'ext': '.kepub.epub', 'kepub': True,
             'steps': ['Plug the Kobo into your computer with its cable and tap Connect on its screen.',
                       'Copy the .kepub.epub files onto the Kobo drive (any folder).',
                       'Eject the drive. The Kobo files the books and shows reading time and page counts for them.']},
    'apple': {'name': 'Apple Books', 'how': 'the Books app', 'ext': '.epub',
              'steps': ['On a Mac, double-click the EPUB or drag it into Books.',
                        'On an iPhone or iPad, open the file from Files or an email and choose Books.',
                        'Books syncs it to your other Apple devices if iCloud for Books is on.']},
    'other': {'name': 'Another e-reader or app', 'how': 'a cable or the app\u2019s own import', 'ext': '.epub',
              'steps': ['PocketBook, Tolino, Boox, Google Play Books and most reading apps take EPUB.',
                        'Copy it over with a cable, or use the app\u2019s Add or Import button.']},
}


def send_plan(outputs, device):
    """How to get made books onto a device; for a Kindle, which email carries which files (outputs: dicts with name and size)."""
    d = DEVICES.get(device) or DEVICES['other']
    plan = {'device': d['name'], 'steps': d['steps'], 'emails': [], 'web': [], 'tooBig': []}
    if device != 'kindle':
        return plan
    for o in sorted(outputs, key=lambda o: -o['size']):
        if o['size'] > d['webBytes']:
            plan['tooBig'].append(o)
            continue
        if o['size'] > d['emailBytes']:
            plan['web'].append(o)
            continue
        mail = next((m for m in plan['emails'] if len(m['files']) < d['emailFiles'] and m['bytes'] + o['size'] <= d['emailBytes']), None)
        if not mail:
            mail = {'files': [], 'bytes': 0}
            plan['emails'].append(mail)
        mail['files'].append(o)
        mail['bytes'] += o['size']
    return plan
