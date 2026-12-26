"""Reading an EPUB, noting everything a reader would choke on (30-epub.js)."""

import re

from .book import (LANG_NAMES, add_issue, are, author_sort, chapter_title_from, chapter_words, count_words,
                   find_in, guess_language, has_content, lang_base, looks_like_file_name, make_chapter, new_book, nice_case,
                   nodes_text, plural, serialized_size, suggest, title_from_file_name, were)
from .compat import WS_CHARS, js_str, num_str, parse_float, rx, test, truthy
from .core import READER_IMAGES, decode_as, decode_unknown, latin1, read_zip, sniff_image, stable_uuid
from .markup import (all_by_name, attr, by_name, clean_css, el, find_all, kid, kids, local, parse_markup, sanitize_nodes, squash,
                     text_of, walk)

# ---------------------------------------------------------------- paths inside a book

_BAD_PERCENT = re.compile(r'%(?![0-9A-Fa-f]{2})')
_PERCENT_RUN = re.compile(r'(?:%[0-9A-Fa-f]{2})+')


def safe_decode(s):
    """decodeURIComponent, keeping the text as it was when it is not valid."""
    s = js_str(s)
    if '%' not in s:
        return s
    if _BAD_PERCENT.search(s):
        return s
    try:
        return _PERCENT_RUN.sub(lambda m: bytes.fromhex(m.group(0).replace('%', '')).decode('utf-8'), s)
    except UnicodeDecodeError:
        return s


def dir_of(p):
    k = p.rfind('/')
    return '' if k < 0 else p[:k + 1]


def join_path(base, rel):
    """A path inside the book, from a link relative to base; None for links to elsewhere."""
    rel = safe_decode(js_str(rel or '').split('#')[0].split('?')[0]).replace('\\', '/')
    if test(r'^[a-z][a-z0-9+.-]*:', rel, 'i'):
        return None
    parts = (rel[1:] if rel.startswith('/') else base + rel).split('/')
    out = []
    for p in parts:
        if p == '..':
            if out:
                out.pop()
        elif p != '.' and p != '':
            out.append(p)
    return '/'.join(out)


def fragment_of(href):
    h = js_str(href)
    k = h.find('#')
    return '' if k < 0 else safe_decode(h[k + 1:])


FONT_OBFUSCATION = {'http://www.idpf.org/2008/embedding', 'http://ns.adobe.com/pdf/enc#RC'}


# ---------------------------------------------------------------- reading an EPUB


def read_epub(data, file_name, zip_in=None):
    book = new_book(file_name, 'epub', len(data))
    book.keep_look = True
    zf = zip_in or read_zip(data)
    if not zf.entries:
        book.unreadable = 'There is nothing inside that can be read: it is not a zip file, which every EPUB is underneath.'
        return book
    # a map of every file inside, by its tidied path, and a case-blind one for books made on Windows
    files, lower = {}, {}
    backslashes = dupes = 0
    lost = []
    for e in zf.entries:
        name = e.name
        if '\\' in name:
            backslashes += 1
            name = name.replace('\\', '/')
        name = re.sub(r'^/+', '', name)
        if name.endswith('/'):
            continue
        if name in files:
            dupes += 1
            continue
        files[name] = e
        lower[name.lower()] = name

    def read(path):
        e = files.get(path)
        if not e:
            return None
        r = e.read()
        if not r['complete']:
            lost.append(path)
        return r['data'] if r['complete'] or len(r['data']) else None

    case_fixes = []

    def resolve(path):
        if path is None:
            return None
        if path in files:
            return path
        alt = lower.get(path.lower())
        if alt:
            case_fixes.append(path)
            return alt
        return None

    if zf.damaged:
        add_issue(book, 'cut-short', 'stop', 'The file stops part way through',
                  'The download or copy was interrupted before the end, so the list of contents a zip keeps at its end is missing. '
                  'Everything that survived was read from the front of the file.')
    if backslashes:
        add_issue(book, 'backslashes', 'stop', 'Folder names written the Windows way',
                  '%s inside %s, which readers on phones, Macs and Kindles cannot follow. Rewritten with forward slashes.'
                  % (plural(backslashes, 'file'), 'uses backslashes in its path' if backslashes == 1 else 'use backslashes in their paths'))
    if dupes:
        add_issue(book, 'duplicates', 'stop', 'The same file twice', '%s %s twice inside the zip. The first copy of each was kept.'
                  % (plural(dupes, 'file'), 'appears' if dupes == 1 else 'appear'))
    # the mimetype file
    first = zf.entries[0]
    mt = files.get('mimetype')
    if not mt:
        add_issue(book, 'mimetype', 'stop', 'The label that says "this is an EPUB" is missing',
                  'Every EPUB starts with a small file called mimetype. Without it, Apple Books, Kobo and Send to Kindle refuse the book. '
                  'A new one is written first.')
    else:
        txt = decode_as(mt.read()['data'], 'utf-8').strip(WS_CHARS)
        why = []
        if first is not mt and first.name != 'mimetype':
            why.append('it is not the first file in the zip')
        if mt.method != 0:
            why.append('it is compressed')
        if txt != 'application/epub+zip':
            why.append('it says "%s" instead of application/epub+zip' % txt[:40])
        if why:
            add_issue(book, 'mimetype', 'stop', 'The "this is an EPUB" label is in the wrong place',
                      'The mimetype file has to come first and be stored uncompressed, so a reader can recognise the book from its '
                      'first bytes. Here %s. It is rewritten properly.' % ' and '.join(why))
    # locked books: DRM is not ours to remove
    enc_xml = read('META-INF/encryption.xml')
    dropped_fonts = {}
    if 'META-INF/rights.xml' in files or 'META-INF/sinf.xml' in files or 'rights.xml' in files:
        book.locked = 'Apple Books' if 'META-INF/sinf.xml' in files else 'Adobe Digital Editions (the lock most shops and libraries use)'
    if enc_xml:
        enc = parse_markup(decode_as(enc_xml, 'utf-8')).root
        for ed in all_by_name(enc, 'encrypteddata'):
            alg = attr(by_name(ed, 'encryptionmethod'), 'Algorithm') or ''
            ref = attr(by_name(ed, 'cipherreference'), 'URI') or ''
            if alg in FONT_OBFUSCATION:
                dropped_fonts[safe_decode(ref)] = True
            elif not book.locked:
                book.locked = 'Adobe Digital Editions' if test(r'adobe|adept', decode_as(enc_xml, 'utf-8'), 'i') else 'the shop that sold it'
    if book.locked:
        book.unreadable = ('This book is locked with copy protection (DRM) by %s. Its words are scrambled and only the shop\'s or '
                           'library\'s own app can unscramble them. Pocket edition does not remove locks: read it in that app, or ask '
                           'the seller for a DRM-free copy.' % book.locked)
        add_issue(book, 'locked', 'stop', 'Locked by the shop that sold it', book.unreadable, fixed=False)
        return book
    # container.xml points at the package file
    opf_path = None
    container_bytes = read('META-INF/container.xml')
    if container_bytes:
        c = parse_markup(decode_as(container_bytes, 'utf-8')).root
        rf = by_name(c, 'rootfile')
        opf_path = resolve(join_path('', attr(rf, 'full-path') or '')) if rf else None
    if not opf_path:
        found = next((nm for nm in files if test(r'\.opf$', nm, 'i')), None)
        if found:
            opf_path = found
            add_issue(book, 'container', 'stop', 'The pointer to the book\u2019s contents list is missing or wrong',
                      'META-INF/container.xml %s. The contents list was found at %s and a correct pointer is written.'
                      % ('points at a file that is not there' if container_bytes else 'is missing', found))
    if not opf_path:
        # no package at all: read whatever chapters are there, in name order
        return rescue_loose(book, files, read, zf)
    opf_dir = dir_of(opf_path)
    opf_bytes = read(opf_path)
    opf_text = decode_unknown(opf_bytes or b'')['text']
    opf = parse_markup(opf_text).root
    pkg = by_name(opf, 'package') or opf
    version = attr(pkg, 'version') or '2.0'
    book.epub_version = version
    meta_el = by_name(pkg, 'metadata') or el('metadata')
    read_opf_metadata(book, meta_el, pkg)
    # manifest
    manifest = {}
    wrong_types, missing = [], []
    for it in all_by_name(by_name(pkg, 'manifest') or el('m'), 'item'):
        iid = attr(it, 'id')
        href = attr(it, 'href') or ''
        path = join_path(opf_dir, href)
        real = resolve(path)
        item = {'id': iid, 'href': href, 'path': real or path, 'exists': bool(real), 'type': (attr(it, 'media-type') or '').lower(),
                'props': attr(it, 'properties') or ''}
        if not real and path:
            missing.append(item)
        manifest[iid] = item
    # pictures, checked against what they really are
    used_images = set()

    def add_image(path):
        if book.resources.get(path):
            return path
        d = read(path)
        if not d:
            return None
        kind = sniff_image(d)
        if not kind:
            return None
        book.resources[path] = {'mime': kind['mime'], 'bytes': d, 'width': kind['width'], 'height': kind['height']}
        return path

    for item in manifest.values():
        if not item['exists']:
            continue
        is_img = test(r'^image\/', item['type']) or test(r'\.(jpe?g|png|gif|webp|svg|bmp|tiff?)$', item['path'], 'i')
        if is_img and 'svg' not in item['type']:
            got = add_image(item['path'])
            if got and book.resources[got]['mime'] != item['type']:
                wrong_types.append('%s is labelled %s but is really %s' % (item['href'], item['type'] or 'nothing', book.resources[got]['mime']))
        if test(r'\.x?html?$', item['path'], 'i') and item['type'] != 'application/xhtml+xml':
            wrong_types.append('%s is labelled %s instead of application/xhtml+xml' % (item['href'], item['type'] or 'nothing'))
    if wrong_types:
        add_issue(book, 'media-types', 'stop', 'Files labelled as the wrong kind',
                  'Apple Books and Kobo go by the label, so a picture labelled as the wrong type does not show and a chapter labelled '
                  'text/html can stop the book opening. %s. Every label is now written from what the file really is.' % '; '.join(wrong_types),
                  list=wrong_types)
    # the cover
    cover_path, cover_how = None, ''
    cover_meta = next(iter(find_all(meta_el, lambda x: local(x.n) == 'meta' and attr(x, 'name') == 'cover')), None)
    if cover_meta:
        content = attr(cover_meta, 'content')
        it = manifest.get(content) or next((m for m in manifest.values() if m['href'] == content), None)
        if it and it['exists']:
            cover_path, cover_how = add_image(it['path']), 'declared'
    if not cover_path:
        it = next((m for m in manifest.values() if test(r'\bcover-image\b', m['props'])), None)
        if it and it['exists']:
            cover_path, cover_how = add_image(it['path']), 'declared'
    guide_cover = next(iter(find_all(pkg, lambda x: local(x.n) == 'reference' and test('cover', attr(x, 'type') or '', 'i'))), None)
    if not cover_path:
        it = next((m for m in manifest.values() if m['exists'] and test(r'^image\/', m['type'] or 'image/')
                   and test('cover', js_str(m['id']) + ' ' + m['href'], 'i') and book.resources.get(m['path'])), None)
        if it:
            cover_path, cover_how = it['path'], 'found'
    # the reading order
    spine_el = by_name(pkg, 'spine') or el('spine')
    if (attr(spine_el, 'page-progression-direction') or '') == 'rtl':
        book.rtl = True
    spine, spine_missing = [], []
    for ir in all_by_name(spine_el, 'itemref'):
        it = manifest.get(attr(ir, 'idref'))
        if not it:
            spine_missing.append(js_str(attr(ir, 'idref')) + ' (not in the list of files)')
            continue
        if not it['exists']:
            spine_missing.append(it['href'])
            continue
        spine.append(it)
    if not spine:
        # some broken books have chapters but no reading order: take the listed pages in order
        for it in manifest.values():
            if it['exists'] and test(r'\.x?html?$', it['path'], 'i') and not test(r'\bnav\b', it['props']):
                spine.append(it)
        if spine:
            add_issue(book, 'no-spine', 'stop', 'No reading order',
                      'The book never says which page comes after which. Its pages were put in the order they are listed.')
    if spine_missing:
        add_issue(book, 'missing-chapter', 'shows', '%s listed but not in the file' % plural(len(spine_missing), 'page'),
                  'The reading order names %s, which is not inside the EPUB. Send to Kindle and Kobo stop on a missing page; it has been '
                  'left out of the reading order so the rest of the book opens. Whatever was on it is lost, so check the original if it '
                  'mattered.' % ', '.join(spine_missing), fixed=True, list=spine_missing)
    other_missing = [m for m in missing if not any(m is s for s in spine) and m['href'] not in spine_missing
                     and test(r'^image|css', m['type'] or 'image')]
    # chapters
    stats = {'named': {}, 'unknown': {}, 'unclosed': 0, 'voidOpen': 0, 'strayEnd': 0, 'encodings': {}, 'notes': {}, 'cssRemoved': {}, 'dropped': 0}
    chapter_paths = {s['path'] for s in spine}
    css_paths = []
    missing_pics = {}
    for it in spine:
        raw = read(it['path'])
        if not raw:
            continue
        head = latin1(raw, 0, min(len(raw), 300))
        m = rx(r'''encoding\s*=\s*["']([^"']+)''', 'i').search(head) or rx(r'''charset\s*=\s*["']?([\w-]+)''', 'i').search(head)
        declared = m.group(1) if m else None
        dec = decode_unknown(raw, declared if declared and not test(r'utf-?8', declared, 'i') else None)
        if dec['encoding'] != 'utf-8':
            stats['encodings'][dec['encoding']] = True
        parsed = parse_markup(dec['text'], xhtml=True)
        for k, v in parsed.issues['named'].items():
            stats['named'][k] = stats['named'].get(k, 0) + v
        for k, v in parsed.issues['unknown'].items():
            stats['unknown'][k] = stats['unknown'].get(k, 0) + v
        for k in ('unclosed', 'voidOpen', 'strayEnd'):
            stats[k] += parsed.issues[k]
        root = parsed.root
        ch_dir = dir_of(it['path'])
        for lk in find_all(root, lambda x: local(x.n) == 'link' and test('stylesheet', attr(x, 'rel') or '', 'i')):
            p = resolve(join_path(ch_dir, attr(lk, 'href')))
            if p and p not in css_paths:
                css_paths.append(p)
        for st in find_all(root, lambda x: local(x.n) == 'style'):
            book.styles.append({'from': it['href'], 'css': ''.join(k.v if k.t == 3 else '' for k in st.c)})
        body = by_name(root, 'body') or root

        def src(s, _attrs=None, ch_dir=ch_dir):
            p = resolve(join_path(ch_dir, s))
            if not p:
                missing_pics[join_path(ch_dir, s) if not test(r'^(https?:|data:)', s, 'i') else s] = True
                return None
            got = add_image(p)
            if got:
                used_images.add(got)
            return got

        def href(h, ch_dir=ch_dir):
            if test(r'^(https?:|mailto:)', h, 'i'):
                return h
            if test(r'^[a-z]+:', h, 'i'):
                return None
            if h.startswith('#'):
                return h
            p = resolve(join_path(ch_dir, h))
            if not p or p not in chapter_paths:
                return None
            frag = fragment_of(h)
            return '@' + p + ('#' + frag if frag else '')

        nodes = sanitize_nodes(body.c, {'keep_class': True, 'notes': stats['notes'], 'src': src, 'href': href})
        title = chapter_title_from(nodes) or squash(text_of(by_name(root, 'title')))
        if not has_content(nodes):
            stats['dropped'] += 1
            continue
        book.chapters.append(make_chapter(title, nodes, key=it['path'], href=it['href']))
    # stylesheets
    for p in css_paths:
        d = read(p)
        if not d:
            continue
        book.styles.append({'from': p, 'css': decode_unknown(d)['text']})
    for s in book.styles:
        c = clean_css(s['css'])
        s['clean'] = c['css']
        for r in c['removed']:
            stats['cssRemoved'][r] = True
    _page_issues(book, stats, other_missing, missing_pics, case_fixes, lost, dropped_fonts)
    # cover: a page that only shows the cover picture is replaced by a proper cover page later
    if cover_path:
        if cover_how == 'found':
            add_issue(book, 'cover-undeclared', 'shows', 'The cover is not marked as the cover',
                      'The picture %s is clearly the cover, but the book never says so, so Kindles and Kobos show a grey placeholder in '
                      'your library. It is now declared in both the old and new ways.' % cover_path.split('/')[-1])
        ci = next((i for i, ch in enumerate(book.chapters) if i < 2 and is_cover_only(ch, cover_path)), -1)
        if ci >= 0:
            del book.chapters[ci]
    elif guide_cover:
        # a cover page with an image that was not listed: use its first picture
        it = resolve(join_path(opf_dir, attr(guide_cover, 'href')))
        if it:
            first_ch = next((ch for ch in book.chapters if ch.key == it), None)
            img = first_ch and find_in(first_ch.nodes, lambda x: x.n == 'img')
            if img:
                cover_path = img.a.get('src')
                book.chapters = [ch for ch in book.chapters if ch is not first_ch]
    book.cover = cover_path
    if not cover_path:
        add_issue(book, 'no-cover', 'shows', 'No cover', 'Your library will show a grey placeholder. A plain cover with the title and '
                  'author can be made on the Title page.', fixed=False)
    # the fixed-layout case
    if find_all(meta_el, lambda x: local(x.n) == 'meta' and attr(x, 'property') == 'rendition:layout' and 'pre-paginated' in text_of(x)):
        book.fixed_layout = True
        add_issue(book, 'fixed-layout', 'note', 'A fixed-layout book',
                  'Every page is laid out like a picture (comics, children\u2019s books, cookbooks). Its text cannot reflow to your text '
                  'size on any device; it is kept as it was designed.')
    # contents
    read_epub_toc(book, pkg, manifest, read, resolve, opf_dir)
    read_epub_finish(book, opf_text)
    return book


def _page_issues(book, stats, other_missing, missing_pics, case_fixes, lost, dropped_fonts):
    """The faults found inside the pages, in the order the browser lists them."""
    if stats['named']:
        found = ', '.join('&%s; \u00d7%d' % (k, v) for k, v in stats['named'].items())
        add_issue(book, 'entities', 'stop', 'Web-page codes that EPUB readers do not know',
                  'The pages use names such as &nbsp; and &rsquo; for characters. Browsers know them, but an EPUB page is strict XML: '
                  'Apple Books shows an error page and Send to Kindle can refuse the book. Found %s. Each is now the character itself.' % found)
    bad = stats['unclosed'] + stats['voidOpen'] + stats['strayEnd']
    if bad > 0:
        parts = []
        if stats['voidOpen']:
            parts.append('%s written the web-page way' % plural(stats['voidOpen'], 'line break or picture', 'line breaks or pictures'))
        if stats['unclosed']:
            parts.append('%d left open' % stats['unclosed'])
        if stats['strayEnd']:
            parts.append(plural(stats['strayEnd'], 'stray closing tag'))
        add_issue(book, 'malformed', 'stop', 'Pages with tags left open',
                  '%s %s not closed properly (%s). Strict readers stop at the first one. Every page is rebuilt as well-formed XHTML.'
                  % (plural(bad, 'tag'), 'was' if bad == 1 else 'were', ', '.join(parts)))
    if stats['unknown']:
        add_issue(book, 'unknown-entities', 'note', 'Codes nobody knows', '%s are not real character names, so they are kept as plain text.'
                  % ', '.join('&' + k + ';' for k in stats['unknown']))
    if stats['encodings']:
        add_issue(book, 'encoding', 'stop', 'Pages not saved as UTF-8', 'Some pages were saved as %s. EPUB requires UTF-8, and readers '
                  'that assume it show accented letters as junk. Converted to UTF-8.' % ', '.join(stats['encodings']))
    if stats['cssRemoved']:
        add_issue(book, 'css', 'tidy', 'Styles that override your reader\u2019s settings',
                  'The book\u2019s stylesheet sets %s, which stop your own text size, font and margins from working. Those rules are taken '
                  'out; italics, centred lines, indents and the rest of the look are kept.' % ', '.join(stats['cssRemoved']))
    notes = stats['notes']
    if notes.get('script'):
        add_issue(book, 'scripts', 'tidy', 'Scripts inside the pages', '%s taken out. E-readers do not run them and some refuse a book '
                  'that has them.' % plural(notes['script'], 'script'))
    for m in other_missing:
        if test(r'^image', m['type']):
            missing_pics[m['path']] = True
    if missing_pics:
        n = len(missing_pics)
        add_issue(book, 'missing-pictures', 'shows', 'Pictures that are not in the file',
                  '%s %s named in the pages but missing from the EPUB, so readers show an empty box or a broken-picture icon. They are '
                  'taken out of the pages.' % (plural(n, 'picture'), are(n)))
    if notes.get('media'):
        add_issue(book, 'media', 'tidy', 'Video, sound or embedded pages', '%s taken out: e-ink readers cannot play them.' % plural(notes['media'], 'item'))
    if notes.get('hidden'):
        add_issue(book, 'hidden-text', 'note', 'Hidden text', '%s of text set to be invisible %s left out.'
                  % (plural(notes['hidden'], 'block'), were(notes['hidden'])))
    if stats['dropped']:
        add_issue(book, 'blank-pages', 'note', 'Blank pages', '%s with nothing on %s left out.'
                  % (plural(stats['dropped'], 'page'), 'it was' if stats['dropped'] == 1 else 'them were'))
    if case_fixes:
        add_issue(book, 'case', 'stop', 'File names that differ only in capital letters',
                  'The book asks for %s, but the file is spelt with different capitals. Windows does not mind; phones, Macs and Kindles '
                  'cannot find it. The names now match.' % ', '.join(list(dict.fromkeys(case_fixes))[:4]))
    if lost:
        once = list(dict.fromkeys(lost))
        kept = [p for p in once if any(c.key == p for c in book.chapters)]
        gone = [p for p in once if p not in kept]
        parts = ['%s %s cut off part way; the part that survived is kept and the rest is lost.' % (', '.join(kept), were(len(kept))) if kept else '',
                 'Nothing of %s could be read.' % ', '.join(gone) if gone else '']
        add_issue(book, 'rescued', 'stop', 'Some pages only partly survived', ' '.join(p for p in parts if p))
    if dropped_fonts:
        n = len(dropped_fonts)
        add_issue(book, 'obfuscated-fonts', 'note', 'Scrambled typefaces', '%s %s scrambled for copy protection and are left out; your '
                  'reader\u2019s own fonts are used.' % (plural(n, 'embedded typeface'), were(n)))


def is_cover_only(ch, cover_path):
    imgs = []
    for nd in ch.nodes:
        walk(nd, lambda x: imgs.append(x) if x.t == 1 and x.n == 'img' else None)
    return len(imgs) == 1 and imgs[0].a.get('src') == cover_path and count_words(nodes_text(ch.nodes)) < 8


def rescue_loose(book, files, read, zf):
    """No package file: the pages that are there, in name order."""
    pages = sorted(nm for nm in files if test(r'\.x?html?$', nm, 'i'))
    for p in pages:
        dec = decode_unknown(read(p) or b'')
        body = by_name(parse_markup(dec['text'], xhtml=True).root, 'body')
        if not body:
            continue
        nodes = sanitize_nodes(body.c, {'keep_class': False, 'src': lambda *a: None,
                                        'href': lambda h: h if test(r'^https?:', h) else None})
        if has_content(nodes):
            book.chapters.append(make_chapter(chapter_title_from(nodes), nodes, key=p))
    if not book.chapters:
        book.unreadable = 'This file is too damaged to rescue: it has no list of contents and no pages that could be read. If you downloaded it, download it again; if someone sent it, ask them for a fresh copy.'
        return book
    add_issue(book, 'no-package', 'stop', 'No contents list at all',
              'The book\u2019s package file is missing, so nothing says what is in it or in what order. %s were found and put in name order.'
              % plural(len(book.chapters), 'page'))
    read_epub_finish(book, '')
    return book


def read_opf_metadata(book, meta_el, pkg):
    def dc(name):
        return find_all(meta_el, lambda x: local(x.n) == name)
    refines = {}
    for m in find_all(meta_el, lambda x: local(x.n) == 'meta' and attr(x, 'refines')):
        rid = re.sub(r'^#', '', js_str(attr(m, 'refines')))
        refines.setdefault(rid, []).append({'prop': attr(m, 'property'), 'value': squash(text_of(m))})

    def ref(elx, prop):
        rid = attr(elx, 'id')
        r = refines.get(rid) if rid else None
        hit = next((x for x in r if x['prop'] == prop), None) if r else None
        return hit['value'] if hit else None
    meta = book.meta
    titles = dc('title')
    main = next((t for t in titles if ref(t, 'title-type') == 'main'), None) or (titles[0] if titles else None)
    meta['title'] = squash(text_of(main)) if main else ''
    for c in dc('creator'):
        role = attr(c, 'opf:role') or attr(c, 'role') or ref(c, 'role')
        if role and not test(r'^aut$', role, 'i'):
            continue
        name = squash(text_of(c))
        if not name or test(r'^(unknown|anonymous)$', name, 'i'):
            continue
        meta['authors'].append({'name': name, 'sort': attr(c, 'opf:file-as') or attr(c, 'file-as') or ref(c, 'file-as') or author_sort(name)})
    langs = dc('language')
    meta['language'] = squash(text_of(langs[0])) if langs else ''
    uid = attr(pkg, 'unique-identifier')
    ids = dc('identifier')
    id_el = next((x for x in ids if attr(x, 'id') == uid), None) or (ids[0] if ids else None)
    meta['identifier'] = squash(text_of(id_el)) if id_el else ''
    meta['uidMismatch'] = bool(uid and ids and not any(attr(x, 'id') == uid for x in ids))
    for field in ('publisher', 'date', 'description', 'rights'):
        found = dc(field)
        if not found:
            continue
        if field == 'date':
            meta['date'] = squash(text_of(found[0]))[:10]
        elif field == 'description':
            meta['description'] = squash(text_of(parse_markup(text_of(found[0]), html=True).root))
        else:
            meta[field] = squash(text_of(found[0]))
    meta['subjects'] = [x for x in (squash(text_of(s)) for s in dc('subject')) if x]
    for m in find_all(meta_el, lambda x: local(x.n) == 'meta'):
        name, prop = attr(m, 'name'), attr(m, 'property')
        if name == 'calibre:series':
            meta['series'] = attr(m, 'content') or ''
        if name == 'calibre:series_index':
            f = parse_float(attr(m, 'content'))
            meta['seriesIndex'] = re.sub(r'\.0$', '', num_str(f) if truthy(f) else '')
        if prop == 'belongs-to-collection' and not meta['series']:
            meta['series'] = squash(text_of(m))
            pos = next((x for x in refines.get(attr(m, 'id'), []) if x['prop'] == 'group-position'), None)
            if pos:
                meta['seriesIndex'] = pos['value']


def read_epub_toc(book, pkg, manifest, read, resolve, opf_dir):
    """The book's own contents (nav page or NCX), matched to the chapters that were read."""
    by_key = {}
    for i, ch in enumerate(book.chapters):
        by_key.setdefault(ch.key, i)
    entries = []
    broken = 0

    def add(label, href, base, level):
        nonlocal broken
        p = resolve(join_path(base, href))
        i = by_key.get(p) if p is not None else None
        if i is None:
            broken += 1
            return
        frag = fragment_of(href)
        anchor = None
        if frag:
            hit = find_in(book.chapters[i].nodes, lambda x: x.a is not None and x.a.get('id') == frag)
            if hit:
                anchor = frag
            else:
                broken += 1
        entries.append({'title': squash(label) or book.chapters[i].title, 'ch': i, 'anchor': anchor, 'level': level})

    nav_item = next((m for m in manifest.values() if test(r'\bnav\b', m['props']) and m['exists']), None)
    source = ''
    if nav_item:
        doc = parse_markup(decode_unknown(read(nav_item['path']) or b'')['text'], xhtml=True).root
        nav = next((nd for nd in find_all(doc, lambda x: local(x.n) == 'nav')
                    if 'toc' in (attr(nd, 'epub:type') or attr(nd, 'type') or 'toc')), None)
        if nav:
            ol = by_name(nav, 'ol')

            def visit(lst, level):
                for li in kids(lst, 'li'):
                    a = kid(li, 'a') or by_name(li, 'a')
                    if a and attr(a, 'href'):
                        add(text_of(a), attr(a, 'href'), dir_of(nav_item['path']), level)
                    sub = kid(li, 'ol')
                    if sub:
                        visit(sub, level + 1)
            if ol:
                visit(ol, 1)
                source = 'nav'
        # the nav page is not a chapter
        ni = next((i for i, c in enumerate(book.chapters) if c.key == nav_item['path']), -1)
        if ni >= 0 and source:
            del book.chapters[ni]
            return read_epub_toc(book, pkg, manifest, read, resolve, opf_dir)
    if not entries:
        spine_el = by_name(pkg, 'spine')
        ncx_id = attr(spine_el, 'toc') if spine_el else None
        ncx_item = (manifest.get(ncx_id) if ncx_id else None) or next((m for m in manifest.values() if m['type'] == 'application/x-dtbncx+xml'), None)
        if ncx_item and ncx_item['exists']:
            doc = parse_markup(decode_unknown(read(ncx_item['path']) or b'')['text']).root
            nav_map = by_name(doc, 'navmap')

            def visit_points(node, level):
                for np in kids(node, 'navpoint'):
                    lab = by_name(np, 'text')
                    con = kid(np, 'content')
                    if con:
                        add(text_of(lab), attr(con, 'src'), dir_of(ncx_item['path']), level)
                    visit_points(np, level + 1)
            if nav_map:
                visit_points(nav_map, 1)
                source = 'ncx'
    if entries:
        book.toc = entries
        # chapter titles from the contents when a page has no heading of its own
        for e in entries:
            if e['level'] == 1 and not e['anchor'] and e['title']:
                book.chapters[e['ch']].title = e['title']
        if broken:
            add_issue(book, 'toc-broken', 'shows', 'Contents entries that lead nowhere',
                      '%s in the contents %s at pages or places that do not exist, so tapping them does nothing or shows an error. They '
                      'now go to the start of the nearest chapter or are taken out.'
                      % (plural(broken, 'entry', 'entries'), 'points' if broken == 1 else 'point'))
        if source == 'ncx' and book.epub_version and book.epub_version.startswith('3'):
            add_issue(book, 'no-nav', 'note', 'Only the old kind of contents',
                      'An EPUB 3 should have a contents page as well as the older NCX file. Both are written.')
    else:
        book.toc = None
        add_issue(book, 'no-contents', 'shows', 'No contents', 'The book has no table of contents, so the Go to menu on a reader is empty and '
                  'you cannot jump to a chapter. One is made from the chapter headings.')


def read_epub_finish(book, opf_text):
    """Language, title, author, identifier and size checks shared by every EPUB."""
    text = ' '.join(nodes_text(c.nodes) for c in book.chapters[:6])
    guess = guess_language(text)
    meta = book.meta
    lang = meta['language']
    if not lang or not test(r'^[a-z]{2,3}(-[A-Za-z0-9]{1,8})*$', lang, 'i') or test(r'^(und|mul|xx)$', lang, 'i'):
        named = next((k for k, v in LANG_NAMES.items() if v.lower() == js_str(lang).lower()), None)
        meta['language'] = named or (guess['code'] if guess else 'en')
        tail = ('The words are %s, so it is set to %s.' % (LANG_NAMES[guess['code']], meta['language']) if guess
                else 'It is set to %s; change it on the Title page if that is wrong.' % meta['language'])
        add_issue(book, 'no-language', 'stop', 'The language is written as "%s"' % lang if lang else 'No language given',
                  'Send to Kindle needs to know the language to choose a dictionary and hyphenation, and some readers refuse a book '
                  'without one. ' + tail)
    elif guess and lang_base(lang) != guess['code'] and guess['share'] > 0.08:
        add_issue(book, 'language-mismatch', 'shows', 'Marked as %s but written in %s' % (LANG_NAMES.get(lang_base(lang)) or lang, LANG_NAMES[guess['code']]),
                  'Your reader will use the wrong dictionary and hyphenation. Change the language on the Title page if the text is right.', fixed=False)
    if guess:
        suggest(book, 'language', guess['code'], 'the words in the book')
    # the title
    t = meta['title']
    first_h1 = None
    for c in book.chapters[:3]:
        hit = find_in(c.nodes, lambda x, c=c: (x.a is not None and test(r'\btitle\b', x.a.get('class') or '')) or (x.n == 'h1' and chapter_words(c) < 60))
        if hit:
            first_h1 = hit
            break
    if first_h1:
        v = squash(text_of(first_h1))
        if v and len(v) < 120 and not test(r'^(chapter|part|contents|kapitola)\b', v, 'i'):
            suggest(book, 'title', nice_case(v, meta['language']), 'the title page')
    if t and not looks_like_file_name(t):
        suggest(book, 'title', t, 'the book\u2019s own details')
    from_name = title_from_file_name(t or book.file_name)
    if not t or looks_like_file_name(t):
        best = book.suggestions['title'][0] if book.suggestions['title'] else None
        if from_name:
            suggest(book, 'title', from_name, 'its file-name style title' if t else 'the file name')
        meta['title'] = best['value'] if best else from_name
        source = best['from'] if best else 'the file name'
        tail = ('It is now "%s", made from %s; pick another below or type the real one on the Title page.' % (meta['title'], source)
                if meta['title'] else 'Type the real one on the Title page.')
        add_issue(book, 'title-file-name' if t else 'no-title', 'shows', 'The title is "%s"' % t if t else 'No title',
                  'That is what your library would show. ' + tail, fixed=bool(meta['title']))
    if not meta['authors']:
        add_issue(book, 'no-author', 'shows', 'No author', 'Your library will file this under Unknown. Add the author on the Title page.', fixed=False)
    if not meta['identifier'] or meta.get('uidMismatch'):
        meta['identifier'] = 'urn:uuid:' + stable_uuid((meta['title'] or '') + '|' + '|'.join(a['name'] for a in meta['authors']) + '|' + book.file_name)
        add_issue(book, 'no-identifier', 'stop' if meta.get('uidMismatch') else 'note', 'No book number',
                  'Every EPUB needs an identifier so readers can tell books apart and keep your place. A steady one is made from the title '
                  'and author, so making the book again gives the same number.')
    # very large chapter files slow older readers down or make them give up
    big = [c for c in book.chapters if serialized_size(c) > 260000]
    if big:
        add_issue(book, 'big-chapters', 'tidy', 'Chapters too long for older readers',
                  '%s %s over 260 KB of text in one file. Older Kobo, Sony and Adobe-based readers turn pages slowly or refuse files that '
                  'size. They are split at headings or between paragraphs.' % (plural(len(big), 'chapter'), are(len(big))))
    check_pictures(book)


def check_pictures(book):
    """Drop pictures nothing uses; note the ones readers cannot show or that are far too big."""
    used = set()
    for ch in book.chapters:
        for nd in ch.nodes:
            walk(nd, lambda x: used.add(x.a.get('src')) if x.t == 1 and x.n == 'img' else None)
    if book.cover:
        used.add(book.cover)
    for k in [k for k in book.resources if k not in used]:
        del book.resources[k]
    odd, huge = [], []
    for k, r in book.resources.items():
        if r['mime'] not in READER_IMAGES:
            odd.append(k.split('/')[-1] + ' (' + r['mime'].replace('image/', '', 1).upper() + ')')
        elif r['width'] * r['height'] > 4.2e6 or len(r['bytes']) > 1.5e6:
            huge.append(k.split('/')[-1])
    if odd:
        add_issue(book, 'odd-pictures', 'shows', 'Pictures in a format readers cannot show',
                  '%s. Most e-readers only show JPEG, PNG and GIF. They are converted to JPEG or PNG when the book is made in a browser '
                  'that can open them.' % ', '.join(odd), list=odd, fixed=False)
    if huge:
        add_issue(book, 'huge-pictures', 'tidy', 'Pictures far bigger than the screen',
                  '%s (%s%s) %s much larger than any e-reader screen, which makes the file big and page turns slow. Pictures under '
                  'Take away shrinks them to reader size when the book is made.'
                  % (plural(len(huge), 'picture'), ', '.join(huge[:3]), '\u2026' if len(huge) > 3 else '', are(len(huge))), list=huge, fixed=False)
