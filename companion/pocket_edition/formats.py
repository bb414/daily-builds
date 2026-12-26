"""Plain text, Markdown, saved web pages, web archives, Word and FictionBook (40-formats.js)."""

import json
import re

from .book import (LANG_NAMES, QUOTES, add_issue, author_sort, count_words, find_in, guess_language, has_content, is_shouting,
                   lang_base, looks_like_file_name, make_chapter, new_book, nice_case, nodes_text, plural, proper_nouns, smart_quotes,
                   split_authors, suggest, title_from_file_name)
from .compat import WS_CHARS, js_number, js_str, match, num_str, parse_int, replace, rx, search, test, trim_end
from .core import b64decode, decode_as, decode_unknown, fnv_bytes, hex8, latin1, read_zip, sniff_image, stable_uuid, utf8_encode
from .epub import check_pictures, dir_of, join_path, safe_decode
from .markup import (all_by_name, attr, by_name, el, find, find_all, kid, kids, local, parse_markup, sanitize_nodes, squash, text_of,
                     tx, walk)

# ---------------------------------------------------------------- plain text: any encoding, hard line breaks, chapter headings found

CHAPTER_RE = (r'^(chapter|chap\.|kapitola|kapitel|chapitre|cap[ií]tulo|capitolo|rozdzia[łl]|hoofdstuk|глава|part|část|časť|díl|book|'
              r'kniha|section|prologue|prolog|epilogue|epilog|introduction|úvod|preface|předmluva|afterword|doslov|appendix|příloha)(?![\p{L}])')
SCENE_RE = r'^\s*([*#~•·=_-]\s*){1,7}$'
TEXT_ENCODING_NAMES = {'windows-1250': 'Windows-1250', 'iso-8859-2': 'ISO-8859-2', 'windows-1252': 'Windows-1252', 'windows-1251': 'Windows-1251',
                       'koi8-r': 'KOI8-R', 'utf-16le': 'UTF-16', 'utf-16be': 'UTF-16'}


def text_encoding_note(book, dec):
    if dec['encoding'] != 'utf-8':
        add_issue(book, 'text-encoding', 'note', 'Read as %s' % (TEXT_ENCODING_NAMES.get(dec['encoding']) or dec['encoding']),
                  'The file is %s. Opened the usual way, every accented letter and curly quote would have come out as junk; it is read '
                  'correctly here, and the e-book stores the letters in the form every reader understands.' % dec['why'])


def _is_chapter(s):
    return test(CHAPTER_RE, s, 'iu')


def read_text(data, file_name):
    book = new_book(file_name, 'txt', len(data))
    dec = decode_unknown(data)
    book.encoding = dec['encoding']
    text_encoding_note(book, dec)
    text = replace(r'\r\n?', dec['text'], '\n', 'g')
    text = re.sub(r'^\ufeff', '', text).replace('\f', '\n\n')
    pg_start = search(r'\*{3}\s*START OF (THE|THIS) PROJECT GUTENBERG[^\n]*', text, 'i')
    if pg_start >= 0:
        after = text.find('\n', pg_start)
        pg_end = search(r'\*{3}\s*END OF (THE|THIS) PROJECT GUTENBERG', text, 'i')
        head = text[:pg_start]
        t, a, lang = (match(r'^%s:\s*(.+)$' % k, head, 'm') for k in ('Title', 'Author', 'Language'))
        if t:
            suggest(book, 'title', t.group(1), 'the Project Gutenberg header')
        if a:
            suggest(book, 'authors', a.group(1), 'the Project Gutenberg header')
        if lang:
            code = next((k for k, v in LANG_NAMES.items() if v.lower() == lang.group(1).strip(WS_CHARS).lower()), None)
            if code:
                book.meta['language'] = code
        text = text[after + 1:pg_end if pg_end > 0 else None]
        add_issue(book, 'gutenberg', 'note', 'Project Gutenberg header and licence set aside',
                  'The licence text at the start and end is not part of the book. Project Gutenberg asks that copies without it do not use its name.')
    early = guess_language(text)
    lang0 = early['code'] if early else ''
    proper = proper_nouns(text)
    lines = [trim_end(ln) for ln in text.split('\n')]
    non_blank = [ln for ln in lines if ln.strip(WS_CHARS)]
    blank = len(lines) - len(non_blank)
    lens = sorted(len(ln) for ln in non_blank)
    p90 = lens[int(len(lens) * 0.9)] if int(len(lens) * 0.9) < len(lens) else 0
    median = lens[len(lens) // 2] if lens else 0
    hard_wrapped = 40 <= p90 <= 100 and median >= p90 * 0.55 and blank >= len(non_blank) * 0.05
    indented = (not hard_wrapped and blank < len(non_blank) * 0.05
                and sum(1 for ln in non_blank if test(r'^(\t|\s{2,})\S', ln)) > len(non_blank) * 0.2)
    # blocks of lines
    blocks = []
    if hard_wrapped or (not indented and blank >= len(non_blank) * 0.05):
        cur = []
        for ln in lines:
            if not ln.strip(WS_CHARS):
                if cur:
                    blocks.append(cur)
                cur = []
            else:
                cur.append(ln)
        if cur:
            blocks.append(cur)
    elif indented:
        cur = []
        for ln in lines:
            if not ln.strip(WS_CHARS):
                if cur:
                    blocks.append(cur)
                cur = []
                continue
            if test(r'^(\t|\s{2,})\S', ln) and cur:
                blocks.append(cur)
                cur = []
            cur.append(ln)
        if cur:
            blocks.append(cur)
    else:
        blocks = [[ln] for ln in non_blank]
    joined = 0
    parsed = []
    for b in blocks:
        one = squash(' '.join(b))
        if len(b) == 1 and test(SCENE_RE, one):
            parsed.append({'kind': 'scene'})
            continue
        if (len(b) == 1 and len(one) <= 70 and not test(r'[.,;:]$', one)
                and (_is_chapter(one) or test(r'^[IVXLC]{1,7}\.?$', one) or test(r'^\d{1,3}\.?$', one)
                     or (is_shouting(one) and len(one.split(' ')) <= 9))):
            parsed.append({'kind': 'head', 'text': one})
            continue
        if hard_wrapped and len(b) >= 2 and all(len(ln.strip(WS_CHARS)) < p90 * 0.6 for ln in b):
            parsed.append({'kind': 'verse', 'lines': [ln.strip(WS_CHARS) for ln in b]})
            continue
        if len(b) > 1:
            joined += len(b) - 1
        # a hyphen at the end of a wrapped line joins the halves of one word
        s = replace(r'(\p{Ll})-\n(\p{Ll})', '\n'.join(ln.strip(WS_CHARS) for ln in b), '$1-$2', 'gu').replace('\n', ' ')
        parsed.append({'kind': 'p', 'text': squash(s)})
    # a title and author at the top
    start_at = 0
    p0 = parsed[0] if parsed else None
    if p0 and (p0['kind'] == 'head' or (p0['kind'] == 'p' and len(p0['text']) < 70)) and not _is_chapter(p0.get('text') or ''):
        suggest(book, 'title', nice_case(p0['text'], lang0, proper), 'the first line')
        start_at = 1
        nx = parsed[1] if len(parsed) > 1 else None
        if (nx and nx['kind'] != 'scene' and nx.get('text') and len(nx['text']) < 50
                and test(r"^(by\s+)?(\p{Lu}[\p{L}'.-]+\s?){2,4}$", nx['text'], 'u') and not _is_chapter(nx['text'])):
            suggest(book, 'authors', replace(r'^by\s+', nx['text'], '', 'i'), 'the line under the title')
            start_at = 2
    chapters = []
    cur = None
    for b in parsed[start_at:]:
        if b['kind'] == 'head':
            if cur and has_content(cur.nodes):
                chapters.append(cur)
            h = nice_case(b['text'], lang0, proper)
            cur = make_chapter(h, [el('h2', {}, [tx(h)])])
            continue
        if not cur:
            cur = make_chapter('', [])
        if b['kind'] == 'scene':
            cur.nodes.append(el('hr', {'class': 'scene-break'}))
        elif b['kind'] == 'verse':
            line_nodes = []
            for k, ln in enumerate(b['lines']):
                if k:
                    line_nodes.append(el('br'))
                line_nodes.append(tx(ln))
            cur.nodes.append(el('p', {'class': 'verse'}, line_nodes))
        else:
            cur.nodes.append(el('p', {}, [tx(b['text'])]))
    if cur and has_content(cur.nodes):
        chapters.append(cur)
    book.chapters = chapters
    heads = sum(1 for c in chapters if c.title)
    if heads:
        add_issue(book, 'found-chapters', 'note', 'Found %s' % plural(heads, 'chapter'), 'From headings such as "%s". Each starts on a new '
                  'page and is in the contents.' % next(c for c in chapters if c.title).title)
    if joined > 4:
        add_issue(book, 'joined-lines', 'note', 'Joined %s' % plural(joined, 'broken line'),
                  'The text was saved with a line break every few words, which on a small screen leaves ragged half-empty lines. Lines '
                  'inside a paragraph are joined so the text flows; blank lines still start new paragraphs.')
    finish_plain(book, True)
    return book


# ---------------------------------------------------------------- Markdown

_MD_INLINE = (r'(`+)([^`]+?)\1|!\[([^\]]*)\]\(([^)\s]+)[^)]*\)|\[([^\]]+)\]\(([^)\s]+)[^)]*\)|(\*\*|__)(.+?)\7|(\*|_)(?=\S)(.+?)(?<=\S)\9'
              r'|<(https?:\/\/[^>\s]+)>|  \n')


def md_inline(s):
    """Markdown's inline marks: code first, so its contents are left alone."""
    out = []
    last = 0
    for m in rx(_MD_INLINE, 'g').finditer(s):
        if m.start() > last:
            out.append(tx(s[last:m.start()]))
        if m.group(1):
            out.append(el('code', {}, [tx(m.group(2))]))
        elif m.group(4) is not None:
            out.append(el('img', {'src': m.group(4), 'alt': m.group(3) or ''}, []))
        elif m.group(6):
            out.append(el('a', {'href': m.group(6)}, md_inline(m.group(5))))
        elif m.group(7):
            out.append(el('strong', {}, md_inline(m.group(8))))
        elif m.group(9):
            out.append(el('em', {}, md_inline(m.group(10))))
        elif m.group(11):
            out.append(el('a', {'href': m.group(11)}, [tx(m.group(11))]))
        else:
            out.append(el('br'))
        last = m.end()
    if last < len(s):
        out.append(tx(s[last:]))
    return out


_LIST_ITEM = r'^\s*([-*+]|\d+[.)])\s+'


def read_markdown(data, file_name):
    book = new_book(file_name, 'md', len(data))
    dec = decode_unknown(data)
    text_encoding_note(book, dec)
    text = re.sub(r'^\ufeff', '', replace(r'\r\n?', dec['text'], '\n', 'g'))
    # front matter
    fm = match(r'^---\n([\s\S]*?)\n---\n', text)
    if fm:
        body = fm.group(1)
        t = match(r'''^title:\s*["']?(.+?)["']?\s*$''', body, 'm')
        a = match(r'''^author:\s*["']?(.+?)["']?\s*$''', body, 'm')
        lang = match(r'^lang(uage)?:\s*(\S+)', body, 'm')
        if t:
            suggest(book, 'title', t.group(1), 'the front matter')
        if a:
            suggest(book, 'authors', a.group(1), 'the front matter')
        if lang:
            book.meta['language'] = lang.group(2)
        text = text[fm.end():]
    lines = text.split('\n')
    blocks = []
    i = 0

    def is_blank(ln):
        return not ln or not ln.strip(WS_CHARS)
    while i < len(lines):
        ln = lines[i]
        if is_blank(ln):
            i += 1
            continue
        m = match(r'^(#{1,6})\s+(.*?)\s*#*\s*$', ln)
        if m:
            blocks.append(el('h%d' % len(m.group(1)), {}, md_inline(m.group(2))))
            i += 1
            continue
        if test(r'^(```|~~~)', ln):
            fence = ln[:3]
            body = []
            i += 1
            while i < len(lines) and not lines[i].startswith(fence):
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append(el('pre', {}, [el('code', {}, [tx('\n'.join(body))])]))
            continue
        if test(r'^\s{0,3}([-*_])(\s*\1){2,}\s*$', ln):
            blocks.append(el('hr', {'class': 'scene-break'}))
            i += 1
            continue
        if ln.startswith('>'):
            body = []
            while i < len(lines) and lines[i].startswith('>'):
                body.append(replace(r'^>\s?', lines[i], ''))
                i += 1
            blocks.append(el('blockquote', {}, [el('p', {}, md_inline(' '.join(body)))]))
            continue
        if test(_LIST_ITEM, ln):
            lst = el('ol' if test(r'^\s*\d', ln) else 'ul')
            while i < len(lines) and test(_LIST_ITEM, lines[i]):
                item = replace(_LIST_ITEM, lines[i], '')
                i += 1
                while i < len(lines) and test(r'^\s{2,}\S', lines[i]) and not test(_LIST_ITEM, lines[i]):
                    item += ' ' + lines[i].strip(WS_CHARS)
                    i += 1
                lst.c.append(el('li', {}, md_inline(item)))
            blocks.append(lst)
            continue
        if test(r'^\|.*\|\s*$', ln) and i + 1 < len(lines) and test(r'^\|?\s*:?-+', lines[i + 1]):
            def row(s):
                return [c.strip(WS_CHARS) for c in replace(r'^\||\|$', s.strip(WS_CHARS), '', 'g').split('|')]
            table = el('table')
            table.c.append(el('tr', {}, [el('th', {}, md_inline(c)) for c in row(ln)]))
            i += 2
            while i < len(lines) and lines[i].startswith('|'):
                table.c.append(el('tr', {}, [el('td', {}, md_inline(c)) for c in row(lines[i])]))
                i += 1
            blocks.append(table)
            continue
        # setext headings
        if i + 1 < len(lines) and test(r'^(=+|-+)\s*$', lines[i + 1]) and not is_blank(ln):
            blocks.append(el('h1' if lines[i + 1][0] == '=' else 'h2', {}, md_inline(ln.strip(WS_CHARS))))
            i += 2
            continue
        body = []
        while i < len(lines) and not is_blank(lines[i]) and not test(r'^(#{1,6}\s|```|~~~|>|\s*([-*+]|\d+[.)])\s+)', lines[i]):
            body.append(lines[i])
            i += 1
        if not body:
            body.append(lines[i])
            i += 1
        blocks.append(el('p', {}, md_inline(replace(r' {2}\n', replace(r'([^ ])\n', '\n'.join(body), '$1 ', 'g'), '  \n', 'g'))))
    # pictures in a Markdown file live beside it, which a single file cannot carry
    pics = 0

    def prune(nodes):
        nonlocal pics
        kept_ = []
        for nd in nodes:
            if nd.t == 1 and nd.n == 'img' and not test(r'^data:', nd.a.get('src') or ''):
                pics += 1
                continue
            if nd.c:
                nd.c = prune(nd.c)
            kept_.append(nd)
        return kept_
    kept = prune(blocks)
    if pics:
        add_issue(book, 'md-pictures', 'shows', '%s left behind' % plural(pics, 'picture'),
                  'A Markdown file only names its pictures; the pictures themselves sit next to it. Put the Markdown file and its pictures '
                  'in a zip and open the zip to keep them.')
    # chapters at the top heading level used more than once
    h1s = [nd for nd in kept if nd.n == 'h1']
    # short notes stay one chapter: a page per heading would leave most of each screen empty
    short = count_words(nodes_text(kept)) < 1200
    split_tag = None if short else 'h1' if len(h1s) >= 2 else 'h2' if sum(1 for nd in kept if nd.n == 'h2') >= 2 else None
    if len(h1s) == 1 and split_tag != 'h1':
        suggest(book, 'title', squash(text_of(h1s[0])), 'the first heading')
    chapters = []
    cur = None
    for b in kept:
        if split_tag and b.n == split_tag:
            if cur and has_content(cur.nodes):
                chapters.append(cur)
            cur = make_chapter(squash(text_of(b)), [b])
            continue
        if not cur:
            cur = make_chapter(squash(text_of(b)) if b.n == 'h1' else '', [])
        cur.nodes.append(b)
    if cur and has_content(cur.nodes):
        chapters.append(cur)
    book.chapters = chapters
    finish_plain(book, True)
    return book


def finish_plain(book, quotes):
    """The shared ending for formats that carry no details of their own."""
    meta = book.meta
    text = ' '.join(nodes_text(c.nodes) for c in book.chapters[:8])
    guess = guess_language(text)
    if not meta['language']:
        meta['language'] = guess['code'] if guess else 'en'
    if guess:
        suggest(book, 'language', guess['code'], 'the words in the book')
    if not meta['title']:
        s = book.suggestions['title'][0] if book.suggestions['title'] else None
        suggest(book, 'title', title_from_file_name(book.file_name), 'the file name')
        meta['title'] = (s or (book.suggestions['title'][0] if book.suggestions['title'] else None) or {'value': 'Untitled'})['value']
    if not meta['authors'] and book.suggestions['authors']:
        for a in split_authors(book.suggestions['authors'][0]['value']):
            meta['authors'].append({'name': a, 'sort': author_sort(a)})
    if not meta['authors']:
        add_issue(book, 'no-author', 'shows', 'No author', 'Your library will file this under Unknown. Add the author on the Title page.', fixed=False)
    for i, c in enumerate(book.chapters):
        if not c.title:
            c.title = meta['title'] if i == 0 and len(book.chapters) == 1 else ('Opening' if i == 0 else 'Section %d' % (i + 1))
        if not c.key:
            c.key = 'part%d' % (i + 1)
    if quotes:
        n = sum(smart_quotes(c.nodes, meta['language']) for c in book.chapters)
        if n:
            q = QUOTES.get(lang_base(meta['language'])) or QUOTES['en']
            add_issue(book, 'quotes', 'note', 'Straight quotes turned into %s ones' % (LANG_NAMES.get(lang_base(meta['language'])) or 'English'),
                      '%s changed to %s\u2026%s and apostrophes, as printed books use.' % (plural(n, 'mark'), q[0], q[1]))
    meta['identifier'] = meta['identifier'] or 'urn:uuid:' + stable_uuid(
        (meta['title'] or '') + '|' + '|'.join(a['name'] for a in meta['authors']) + '|' + book.file_name)
    add_issue(book, 'no-cover', 'shows', 'No cover', 'Your library will show a grey placeholder. A plain cover with the title and author '
              'can be made on the Title page.', fixed=False)
    check_pictures(book)


# ---------------------------------------------------------------- saved web pages and web archives

JUNK = [
    (r'(^|[\s_-])(share|sharing|social|sharebar)([\s_-]|$)', 'share buttons'),
    (r'(^|[\s_-])(advert|advertisement|ads?|promo|sponsor(ed)?|dfp|outbrain|taboola)([\s_-]|$)', 'adverts'),
    (r'(^|[\s_-])(cookie|consent|gdpr)([\s_-]|$)', 'a cookie banner'),
    (r'(^|[\s_-])(newsletter|signup|sign-up|subscribe|subscription)([\s_-]|$)', 'a newsletter sign-up'),
    (r'(^|[\s_-])(related|recommended|more-stories|read-more|trending)([\s_-]|$)', 'related links'),
    (r'(^|[\s_-])(comments?|disqus|replies)([\s_-]|$)', 'comments'),
    (r'(^|[\s_-])(sidebar|widget|rail)([\s_-]|$)', 'a sidebar'),
    (r'(^|[\s_-])(menu|navbar|navigation|breadcrumbs?|site-nav)([\s_-]|$)', 'the menu'),
    (r'(^|[\s_-])(popup|modal|paywall|overlay)([\s_-]|$)', 'a pop-up'),
    (r'(^|[\s_-])(site-footer|footer)([\s_-]|$)', 'the page footer'),
    (r'(^|[\s_-])(site-header|masthead)([\s_-]|$)', 'the page header'),
]
JUNK_TAGS = {'nav': 'the menu', 'footer': 'the page footer', 'aside': 'a sidebar', 'form': 'a form'}


def read_html(data, file_name, archive=None):
    book = new_book(file_name, 'mhtml' if archive else 'html', len(data))
    if archive:
        text = archive['html']
    else:
        head = latin1(data, 0, min(len(data), 2048))
        m = rx(r'''<meta[^>]+charset\s*=\s*["']?([\w-]+)''', 'i').search(head)
        cs = m.group(1) if m else None
        dec = decode_unknown(data, cs if cs and not test(r'utf-?8', cs, 'i') else None)
        text_encoding_note(book, dec)
        text = dec['text']
    root = parse_markup(text, html=True).root

    def meta_val(key):
        m = find(root, lambda x: x.n == 'meta' and (x.a.get('property') or x.a.get('name') or '').lower() == key)
        return squash(m.a.get('content')) if m else ''
    meta = book.meta
    html_el = by_name(root, 'html')
    lang = html_el and (html_el.a.get('lang') or html_el.a.get('xml:lang'))
    if lang:
        meta['language'] = lang
    site = meta_val('og:site_name') or meta_val('application-name')
    title = meta_val('og:title') or meta_val('twitter:title') or meta_val('dc.title')
    doc_title = squash(text_of(by_name(root, 'title')))
    if not title and doc_title:
        title = replace(r'\s+[|\u2013\u2014-]\s+[^|\u2013\u2014-]+$', doc_title, '')
    author = meta_val('author') or meta_val('article:author') or meta_val('dc.creator') or replace(r'^by\s+', meta_val('byl'), '', 'i')
    timed = find(root, lambda x: x.n == 'time' and x.a.get('datetime'))
    date = (meta_val('article:published_time') or meta_val('date') or meta_val('dc.date') or (timed.a.get('datetime') if timed else '') or '')
    if date:
        meta['date'] = date[:10]
    if site:
        meta['publisher'] = site
    body = by_name(root, 'body') or root
    total_text = len(squash(text_of(body))) or 1
    removed = {}

    def note(k):
        removed[k] = removed.get(k, 0) + 1

    # take out menus, banners, adverts and comments, but never the article itself
    def prune(node, in_article):
        kept = []
        for k in node.c:
            if k.t != 1:
                kept.append(k)
                continue
            tag = k.n
            if tag in ('script', 'style', 'noscript', 'template'):
                continue
            label = ((k.a.get('class') or '') + ' ' + (k.a.get('id') or '') + ' ' + (k.a.get('role') or '')).strip(WS_CHARS)
            big = len(squash(text_of(k))) > total_text * 0.5
            if not big:
                if tag in JUNK_TAGS and not (tag == 'aside' and in_article and not test(r'related|share|advert', label, 'i')):
                    note(JUNK_TAGS[tag])
                    continue
                if (tag == 'header' and not in_article) or k.a.get('role') == 'banner':
                    note('the page header')
                    continue
                if k.a.get('role') == 'navigation':
                    note('the menu')
                    continue
                junk = next((kind for pattern, kind in JUNK if label and test(pattern, label, 'i')), None)
                if junk:
                    note(junk)
                    continue
                if tag in ('button', 'input', 'select'):
                    continue
            prune(k, in_article or tag == 'article' or tag == 'main')
            kept.append(k)
        node.c = kept
    prune(body, False)
    # the main text: an article, the main region, or whichever block holds the most paragraph text
    articles = all_by_name(body, 'article')
    main = sorted(articles, key=lambda a: -len(text_of(a)))[0] if articles else None
    if not main:
        main = by_name(body, 'main')
    if not main:
        best, best_score = None, 0

        def score(x):
            nonlocal best, best_score
            if x.t != 1:
                return
            s = sum(len(squash(text_of(k))) for k in x.c if k.t == 1 and (k.n in ('p', 'blockquote', 'h2', 'h3', 'h4')))
            if s > best_score:
                best, best_score = x, s
        walk(body, score)
        main = best or body
    # pictures: kept when they are in the saved file, not when they were only on the web site
    remote = {}

    def keep_picture(pic):
        kind = sniff_image(pic)
        if not kind:
            return None
        key = 'web-' + hex8(fnv_bytes(pic)) + '.' + kind['ext']
        book.resources[key] = {'mime': kind['mime'], 'bytes': pic, 'width': kind['width'], 'height': kind['height']}
        return key

    def src(s, _attrs=None):
        if test(r'^data:image\/', s, 'i'):
            m = rx(r'^data:([^;,]+)(;base64)?,(.*)$', 'i').search(s)
            if not m:
                return None
            pic = b64decode(m.group(3)) if m.group(2) else utf8_encode(safe_decode(m.group(3)))
            return keep_picture(pic)
        if archive:
            got = archive['find'](s)
            if got:
                key = keep_picture(got)
                if key:
                    return key
        remote[s] = True
        return None
    nodes = sanitize_nodes(main.c, {'keep_class': False, 'src': src,
                                    'href': lambda h: h if test(r'^(https?:|mailto:)', h, 'i') else h if h.startswith('#') else None})
    # the heading and a byline go at the top if the page did not keep them in the article
    has_h1 = find_in(nodes, lambda x: x.n == 'h1')
    lead = []
    if title and not has_h1:
        lead.append(el('h1', {}, [tx(title)]))
    top = squash(nodes_text(nodes)[:400])
    if author and author not in top:
        lead.append(el('p', {'class': 'byline'}, [tx(', '.join(x for x in ['By ' + author, site, date[:10] if date else ''] if x))]))
    meta['title'] = title or (squash(text_of(has_h1)) if has_h1 else '') or title_from_file_name(file_name)
    if author:
        for a in split_authors(author):
            meta['authors'].append({'name': a, 'sort': author_sort(a)})
    elif site:
        meta['authors'].append({'name': site, 'sort': site})
    book.chapters = [make_chapter(meta['title'], lead + nodes, key='article')]
    if removed:
        found = ['%d %ss' % (v, re.sub(r'^an? ', '', k, count=1)) if v > 1 and not k.endswith('s') and not k.startswith('the ') else k
                 for k, v in removed.items()]
        add_issue(book, 'web-clutter', 'note', 'Kept the article, left out the rest of the page', 'Left out %s.' % ', '.join(found))
    if remote:
        add_issue(book, 'web-pictures', 'shows', '%s stayed on the web site' % plural(len(remote), 'picture'),
                  'The page was saved without them (browsers often save the words only), and Pocket edition never fetches anything from '
                  'the internet. To keep pictures, save the page as "Web page, complete" or a single-file web archive (.mhtml) and open that.')
    finish_plain(book, False)
    return book


def read_mhtml(data, file_name):
    """MHTML: one page and its pictures in a single MIME file."""
    text = latin1(data, 0, len(data))
    bm = rx(r'''boundary="?([^"\r\n;]+)"?''', 'i').search(text)
    parts = []
    if bm:
        for chunk in text.split('--' + bm.group(1)):
            cut = search(r'\r?\n\r?\n', chunk)
            if cut < 0:
                continue
            head = chunk[:cut]
            body_raw = replace(r'^\r?\n\r?\n', chunk[cut:], '')

            def h(name, head=head):
                m = rx('^' + name + r':\s*([^\r\n]+)', 'im').search(head)
                return m.group(1).strip(WS_CHARS) if m else ''
            kind = h('Content-Type').split(';')[0].lower()
            if not kind:
                continue
            enc = h('Content-Transfer-Encoding').lower()
            cm = rx(r'''charset="?([\w-]+)''', 'i').search(h('Content-Type'))
            if enc == 'base64':
                payload = b64decode(body_raw)
            elif enc == 'quoted-printable':
                s = replace(r'=\r?\n', body_raw, '', 'g')
                arr = bytearray()
                k = 0
                while k < len(s):
                    if s[k] == '=' and re.fullmatch(r'[0-9A-Fa-f]{2}', s[k + 1:k + 3]):
                        arr.append(int(s[k + 1:k + 3], 16))
                        k += 3
                    else:
                        arr.append(ord(s[k]) & 255)
                        k += 1
                payload = bytes(arr)
            else:
                payload = bytes(ord(c) & 255 for c in body_raw)
            parts.append({'type': kind, 'location': h('Content-Location'), 'cid': re.sub(r'[<>]', '', h('Content-ID')),
                          'charset': cm.group(1) if cm else None, 'data': payload})
    page = next((p for p in parts if p['type'] == 'text/html'), None)
    if not page:
        b = new_book(file_name, 'mhtml', len(data))
        b.unreadable = 'This web archive has no web page inside it.'
        return b
    html = decode_unknown(page['data'], page['charset'])['text']

    def find_part(s):
        want = re.sub(r'^cid:', '', js_str(s), count=1, flags=re.I)
        tail = '/' + re.sub(r'^\.?/', '', s, count=1)
        p = next((x for x in parts if x is not page and (x['location'] == s or x['cid'] == want
                                                         or (x['location'] and x['location'].endswith(tail)))), None)
        return p['data'] if p else None
    return read_html(data, file_name, {'html': html, 'find': find_part})


# ---------------------------------------------------------------- Word .docx

_PLACEHOLDER_AUTHORS = r'^(owner|user|admin|administrator|microsoft office user|uživatel|windows user|author|unknown|pc)$'


def read_docx(data, file_name, zip_in=None):
    book = new_book(file_name, 'docx', len(data))
    zf = zip_in or read_zip(data)
    files = {}
    for e in zf.entries:
        files[e.name.replace('\\', '/')] = e

    def get_text(p):
        e = files.get(p)
        return decode_as(e.read()['data'], 'utf-8') if e else None

    def get_bytes(p):
        e = files.get(p)
        return e.read()['data'] if e else None
    if any(e.encrypted for e in files.values()) or 'EncryptionInfo' in files:
        book.unreadable = ('This Word file is locked with a password. Open it in Word, remove the password (File, Info, Protect Document) '
                           'and save a copy.')
        return book
    root_rels = parse_markup(get_text('_rels/.rels') or '').root
    main_rel = next(iter(find_all(root_rels, lambda x: local(x.n) == 'relationship' and test(r'officeDocument$', attr(x, 'Type') or ''))), None)
    doc_path = join_path('', (attr(main_rel, 'Target') if main_rel else 'word/document.xml') or 'word/document.xml')
    doc_text = get_text(doc_path)
    if not doc_text:
        book.unreadable = ('This does not look like a Word document inside (no document.xml). If it is an old .doc file, open it in Word '
                           'or LibreOffice and save it as .docx.')
        return book
    wdir = dir_of(doc_path)
    rels = {}
    for r in all_by_name(parse_markup(get_text(wdir + '_rels/' + doc_path.split('/')[-1] + '.rels') or '').root, 'relationship'):
        rels[attr(r, 'Id')] = {'target': attr(r, 'Target'), 'external': attr(r, 'TargetMode') == 'External', 'type': attr(r, 'Type') or ''}
    # styles: which are headings, the title, quotes
    styles = {}
    for s in all_by_name(parse_markup(get_text(wdir + 'styles.xml') or '').root, 'style'):
        ol = by_name(s, 'outlinelvl')
        styles[attr(s, 'w:styleId')] = {'name': (attr(by_name(s, 'name'), 'w:val') or '').lower(),
                                        'outline': parse_int(attr(ol, 'w:val'), 10) if ol else None,
                                        'basedOn': attr(by_name(s, 'basedon'), 'w:val')}

    def style_info(sid):
        s = styles.get(sid)
        depth = 0
        name = s['name'] if s else ''
        outline = None
        while s and depth < 8:
            depth += 1
            if s['outline'] is not None:
                outline = s['outline']
                break
            s = styles.get(s['basedOn'])
        level = outline + 1 if outline is not None and outline < 9 else None
        m = (match(r'^heading\s*(\d)$', name)
             or match(r'^(?:heading|nadpis|berschrift|titre|t[ií]tulo|titolo|kop|nag[lł][oó]wek)\s*(\d)$', js_str(sid or ''), 'i'))
        if not level and m:
            level = int(m.group(1))
        is_title = name == 'title' or test(r'^(title|nzev|n[áa]zev|titel|titre|t[íi]tulo|titolo)$', js_str(sid or ''), 'i')
        is_subtitle = name == 'subtitle' or test(r'^(subtitle|podtitul|untertitel)$', js_str(sid or ''), 'i')
        is_quote = test(r'quote|citace|zitat|citation', name + ' ' + js_str(sid or ''), 'i')
        return {'level': None if is_title else level, 'isTitle': is_title, 'isSubtitle': is_subtitle, 'isQuote': is_quote}
    # numbering: bullets or numbers
    num_fmt, abstract = {}, {}
    num_doc = parse_markup(get_text(wdir + 'numbering.xml') or '').root
    for a in all_by_name(num_doc, 'abstractnum'):
        abstract[attr(a, 'w:abstractNumId')] = {attr(lv, 'w:ilvl'): attr(by_name(lv, 'numfmt'), 'w:val') or 'bullet' for lv in all_by_name(a, 'lvl')}
    for nm in all_by_name(num_doc, 'num'):
        num_fmt[attr(nm, 'w:numId')] = abstract.get(attr(by_name(nm, 'abstractnumid'), 'w:val')) or {}
    # footnotes and endnotes
    note_bodies = {}
    for fname, kind in (('footnotes.xml', 'footnote'), ('endnotes.xml', 'endnote')):
        nd = parse_markup(get_text(wdir + fname) or '').root
        for fn in all_by_name(nd, kind):
            t = attr(fn, 'w:type')
            if t and t != 'normal':
                continue
            note_bodies[kind + js_str(attr(fn, 'w:id'))] = fn
    counts = {'ins': 0, 'del': 0, 'comments': 0, 'metafile': 0, 'images': 0, 'notes': 0}
    state = {'note_no': 0, 'pending': []}

    def image(node):
        blip = find(node, lambda x: local(x.n) == 'blip') or find(node, lambda x: local(x.n) == 'imagedata')
        rid = blip and (attr(blip, 'r:embed') or attr(blip, 'r:id'))
        rel = rels.get(rid) if rid else None
        if not rel or rel['external']:
            return None
        path = join_path(wdir, rel['target'])
        pic = get_bytes(path)
        kind = sniff_image(pic) if pic else None
        if not kind:
            return None
        if test(r'emf|wmf', kind['mime']):
            counts['metafile'] += 1
            return None
        book.resources[path] = {'mime': kind['mime'], 'bytes': pic, 'width': kind['width'], 'height': kind['height']}
        counts['images'] += 1
        doc = find(node, lambda x: local(x.n) == 'docpr') or find(node, lambda x: local(x.n) == 'cnvpr')
        return el('img', {'src': path, 'alt': squash((attr(doc, 'descr') or attr(doc, 'title') or '') if doc else '')})

    def inline_of(p):
        """The runs of a paragraph, merged when they share formatting."""
        out = []
        last = {'key': None, 'text': None, 'at': -1}
        fields = []

        def push(node, fmt):
            if node.t == 3 and last['key'] == fmt['key'] and last['at'] == len(out) - 1 and last['text']:
                last['text'].v += node.v
                return
            n = node
            for flag, tag in (('sup', 'sup'), ('sub', 'sub'), ('s', 's'), ('u', 'u'), ('i', 'em'), ('b', 'strong')):
                if fmt.get(flag):
                    n = el(tag, {}, [n])
            out.append(n)
            if node.t == 3:
                last.update(key=fmt['key'], text=node, at=len(out) - 1)
            else:
                last['key'] = None

        def visit(nodes, link):
            for k in nodes:
                if k.t != 1:
                    continue
                ln = local(k.n)
                if ln == 'r':
                    rpr = kid(k, 'rpr')

                    def on(name, rpr=rpr):
                        x = kid(rpr, name) if rpr else None
                        return bool(x) and not test(r'^(0|false|none)$', attr(x, 'w:val') or '')
                    va = kid(rpr, 'vertalign') if rpr else None
                    fmt = {'b': on('b'), 'i': on('i'), 'u': on('u'), 's': on('strike') or on('dstrike'),
                           'sup': bool(va) and attr(va, 'w:val') == 'superscript', 'sub': bool(va) and attr(va, 'w:val') == 'subscript'}
                    fmt['key'] = json.dumps(fmt) + (link or '')
                    for c in k.c:
                        if c.t != 1:
                            continue
                        cn = local(c.n)
                        if cn == 'fldchar':
                            t = attr(c, 'w:fldCharType')
                            if t == 'begin':
                                fields.append('code')
                            elif t == 'separate' and fields:
                                fields[-1] = 'result'
                            elif t == 'end' and fields:
                                fields.pop()
                        elif 'code' in fields:
                            continue
                        elif cn == 't':
                            push(tx(text_of(c)), fmt)
                        elif cn == 'tab':
                            push(tx(' '), fmt)
                        elif cn == 'nobreakhyphen':
                            push(tx('\u2011'), fmt)
                        elif cn in ('br', 'cr'):
                            if attr(c, 'w:type') != 'page':
                                out.append(el('br'))
                        elif cn == 'sym':
                            ch = parse_int(attr(c, 'w:char') or '', 16)
                            if ch and ch < 0xF000:
                                code = ch & 0xFFFF
                                push(tx('\ufffd' if 0xD800 <= code <= 0xDFFF else chr(code)), fmt)
                        elif cn in ('drawing', 'pict', 'object'):
                            im = image(c)
                            if im:
                                out.append(im)
                        elif cn in ('footnotereference', 'endnotereference'):
                            kind = 'footnote' if cn == 'footnotereference' else 'endnote'
                            body = note_bodies.get(kind + js_str(attr(c, 'w:id')))
                            if not body:
                                continue
                            state['note_no'] += 1
                            counts['notes'] += 1
                            no = state['note_no']
                            nid = 'note%d' % no
                            out.append(el('a', {'epub:type': 'noteref', 'href': '#' + nid, 'id': nid + '-ref', 'class': 'noteref'},
                                          [el('sup', {}, [tx(str(no))])]))
                            paras = [x for x in (inline_of(np) for np in kids(body, 'p')) if x]
                            first = paras.pop(0) if paras else []
                            lead = el('a', {'href': '#' + nid + '-ref', 'class': 'noteback'}, [tx(str(no))])
                            state['pending'].append(el('aside', {'epub:type': 'footnote', 'id': nid, 'class': 'footnote'},
                                                       [el('p', {}, [lead, tx(' ')] + first)] + [el('p', {}, x) for x in paras]))
                        elif cn == 'commentreference':
                            counts['comments'] += 1
                elif ln == 'hyperlink':
                    rel = rels.get(attr(k, 'r:id'))
                    anchor = attr(k, 'w:anchor')
                    href = rel['target'] if rel and rel['external'] else ('#' + re.sub(r'[^A-Za-z0-9_.-]', '_', anchor) if anchor else None)
                    start = len(out)
                    visit(k.c, href or link)
                    if href and test(r'^(https?:|mailto:|#)', href):
                        inner = out[start:]
                        del out[start:]
                        out.append(el('a', {'href': href}, inner))
                elif ln in ('ins', 'moveto'):
                    counts['ins'] += 1
                    visit(k.c, link)
                elif ln in ('del', 'movefrom'):
                    counts['del'] += 1
                elif ln == 'bookmarkstart':
                    nm = attr(k, 'w:name')
                    if nm and not nm.startswith('_GoBack'):
                        out.append(el('span', {'id': re.sub(r'[^A-Za-z0-9_.-]', '_', nm)}))
                elif ln in ('smarttag', 'customxml', 'fldsimple', 'sdtcontent', 'sdt'):
                    visit((kid(k, 'sdtcontent') or k).c if ln == 'sdt' else k.c, link)
                elif ln in ('omath', 'omathpara'):
                    push(tx(squash(text_of(k))), {'key': 'math'})
        visit(p.c, None)
        return out

    doc_root = parse_markup(doc_text).root
    body_el = by_name(doc_root, 'body')
    blocks = []
    title_text = ''
    list_stack = []

    def stack_get(i):
        return list_stack[i] if i is not None and 0 <= i < len(list_stack) else None

    def stack_set(i, v):
        while len(list_stack) <= i:
            list_stack.append(None)
        list_stack[i] = v

    def add_para(p):
        nonlocal title_text
        ppr = kid(p, 'ppr')
        sid = attr(kid(ppr, 'pstyle'), 'w:val') if ppr else None
        info = style_info(sid)
        num_pr = kid(ppr, 'numpr') if ppr else None
        inline = inline_of(p)
        txt = squash(nodes_text(inline))
        if info['isTitle'] and txt:
            if not title_text:
                title_text = txt
            list_stack.clear()
            return
        if num_pr and not info['level']:
            num_id = attr(kid(num_pr, 'numid'), 'w:val')
            lvl = parse_int(attr(kid(num_pr, 'ilvl'), 'w:val') or '0', 10)
            if num_id and num_id != '0':
                fmt = (num_fmt.get(num_id) or {}).get('NaN' if lvl is None else num_str(lvl)) or 'bullet'
                tag = 'ul' if fmt in ('bullet', 'none') else 'ol'
                if lvl is not None:
                    while len(list_stack) > lvl + 1:
                        list_stack.pop()
                cur = stack_get(lvl)
                if not cur or cur['list'].n != tag or (cur['numId'] != num_id and lvl == 0):
                    lst = el(tag)
                    if lvl == 0 or not stack_get(None if lvl is None else lvl - 1):
                        blocks.append(lst)
                        list_stack.clear()
                        list_stack.append({'list': lst, 'numId': num_id})
                    else:
                        parent_items = stack_get(lvl - 1)['list'].c
                        host = parent_items[-1] if parent_items else None
                        if host:
                            host.c.append(lst)
                        else:
                            blocks.append(lst)
                        stack_set(lvl, {'list': lst, 'numId': num_id})
                    cur = stack_get(lvl) or list_stack[0]
                cur['list'].c.append(el('li', {}, inline))
                return
        list_stack.clear()
        if not inline and not txt:
            return
        if info['level']:
            blocks.append(el('h%d' % min(6, info['level']), {}, inline))
        elif info['isSubtitle']:
            blocks.append(el('p', {'class': 'subtitle'}, inline))
        elif info['isQuote']:
            blocks.append(el('blockquote', {}, [el('p', {}, inline)]))
        else:
            jc = attr(kid(ppr, 'jc'), 'w:val') if ppr else None
            blocks.append(el('p', {'class': 'centred'} if jc == 'center' else {'class': 'right'} if jc in ('right', 'end') else {}, inline))

    def add_table(tbl):
        list_stack.clear()
        table = el('table')
        for tr in kids(tbl, 'tr'):
            row = el('tr')
            for tc in kids(tr, 'tc'):
                cell_blocks = [x for x in (inline_of(p) for p in kids(tc, 'p')) if x]
                cell = el('td', {}, cell_blocks[0] if len(cell_blocks) == 1 else [el('p', {}, b) for b in cell_blocks])
                span = attr(by_name(tc, 'gridspan'), 'w:val')
                if span and js_number(span) > 1:
                    cell.a['colspan'] = span
                row.c.append(cell)
            table.c.append(row)
        # a header row: bold first row
        first = table.c[0] if table.c else None
        if first and all(c.c and all(k.t == 1 and k.n == 'strong' for k in c.c) for c in first.c):
            for c in first.c:
                c.n = 'th'
        blocks.append(table)

    def visit_body(nodes):
        for nd in nodes:
            if nd.t != 1:
                continue
            ln = local(nd.n)
            if ln == 'p':
                add_para(nd)
            elif ln == 'tbl':
                add_table(nd)
            elif ln == 'sdt':
                visit_body((kid(nd, 'sdtcontent') or nd).c)
            elif ln in ('customxml', 'ins'):
                visit_body(nd.c)
        if state['pending']:
            blocks.extend(state['pending'])
            state['pending'] = []
    if body_el:
        for nd in body_el.c:
            if nd.t == 1:
                visit_body([nd])
    # chapters at the top heading level used
    levels = [int(b.n[1]) for b in blocks if b.n in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6')]
    top = min(levels) if levels else 0
    chapters = []
    cur, notes = None, []
    for b in blocks:
        if b.n == 'aside':
            notes.append(b)
            continue
        if top and b.n == 'h%d' % top:
            if cur:
                cur.nodes.extend(notes)
                notes = []
                if has_content(cur.nodes):
                    chapters.append(cur)
            cur = make_chapter(squash(text_of(b)), [b])
            continue
        if not cur:
            cur = make_chapter('', [])
        # notes belong right after the block that referred to them, at the end of the chapter
        cur.nodes.append(b)
    if cur:
        cur.nodes.extend(notes)
        if has_content(cur.nodes):
            chapters.append(cur)
    book.chapters = chapters
    # details from the document properties
    core = parse_markup(get_text('docProps/core.xml') or '').root
    core_title = squash(text_of(by_name(core, 'title')))
    creator = squash(text_of(by_name(core, 'creator')))
    clang = squash(text_of(by_name(core, 'language')))
    created = squash(text_of(by_name(core, 'created')))
    if title_text:
        suggest(book, 'title', title_text, 'the Title line in the document')
    if core_title and not looks_like_file_name(core_title):
        suggest(book, 'title', core_title, 'the document properties')
    if chapters and chapters[0].title and not title_text:
        suggest(book, 'title', chapters[0].title, 'the first heading')
    if creator and not test(_PLACEHOLDER_AUTHORS, creator, 'i'):
        suggest(book, 'authors', creator, 'the document properties')
    elif creator:
        add_issue(book, 'placeholder-author', 'note', 'The document says its author is "%s"' % creator,
                  'That is the name of the computer account, not a person, so it is not used.')
    if created:
        book.meta['date'] = created[:10]
    text_guess = guess_language(nodes_text(blocks[:80]))
    if clang and text_guess and lang_base(clang) != text_guess['code']:
        add_issue(book, 'docx-language', 'note', 'Word marked it as %s, but the words are %s'
                  % (LANG_NAMES.get(lang_base(clang)) or clang, LANG_NAMES[text_guess['code']]),
                  'Word marks text with the language of the computer it was typed on. The book uses the language of the words, so the '
                  'right dictionary and hyphenation are used.')
    elif clang:
        book.meta['language'] = clang
    if counts['ins'] or counts['del']:
        add_issue(book, 'tracked', 'note', 'Tracked changes accepted', '%s kept and %s taken out, as if every change had been accepted. '
                  'Check the Word file if some were still being discussed.' % (plural(counts['ins'], 'addition'), plural(counts['del'], 'deletion')))
    if counts['comments']:
        add_issue(book, 'comments', 'note', '%s left out' % plural(counts['comments'], 'comment'), 'Comments in the margin are not part of the text.')
    if counts['metafile']:
        add_issue(book, 'metafile', 'shows', '%s in Windows metafile format' % plural(counts['metafile'], 'drawing'),
                  'No e-reader can show EMF or WMF drawings. In Word, right-click each one, save it as a PNG picture and put that in instead.')
    if counts['notes']:
        add_issue(book, 'docx-notes', 'note', '%s kept' % plural(counts['notes'], 'footnote'),
                  'Each is linked from its number and sits at the end of its chapter; tap the number on a reader to see it.')
    if top:
        czech = styles and test('nadpis', ' '.join('' if k is None else js_str(k) for k in styles), 'i')
        add_issue(book, 'docx-headings', 'note', 'Split into %s at its headings' % plural(len(chapters), 'chapter'),
                  'Paragraphs in the "Heading %d" style%s start chapters; smaller headings stay inside them.'
                  % (top, ' (Nadpis %d in a Czech copy of Word)' % top if czech else ''))
    else:
        add_issue(book, 'docx-no-headings', 'shows', 'No headings in the document',
                  'Without headings the whole document is one chapter. In Word, give chapter titles the Heading 1 style and open it again '
                  'to get chapters and contents.', fixed=False)
    finish_plain(book, True)
    return book


# ---------------------------------------------------------------- FictionBook .fb2

_FB2_INLINE = {'emphasis': 'em', 'strong': 'strong', 'strikethrough': 's', 'sub': 'sub', 'sup': 'sup', 'code': 'code'}


def read_fb2(data, file_name):
    book = new_book(file_name, 'fb2', len(data))
    head = latin1(data, 0, min(200, len(data)))
    m = rx(r'''encoding\s*=\s*["']([^"']+)''', 'i').search(head)
    decl = m.group(1) if m else None
    dec = decode_unknown(data, decl if decl and not test(r'utf-?8', decl, 'i') else None)
    text_encoding_note(book, dec)
    root = parse_markup(dec['text']).root
    fb = by_name(root, 'fictionbook')
    if not fb:
        book.unreadable = 'This file does not contain a FictionBook book.'
        return book
    meta = book.meta
    ti = by_name(by_name(fb, 'description') or fb, 'title-info') or el('x')
    t = squash(text_of(kid(ti, 'book-title')))
    if t:
        meta['title'] = t
    for a in kids(ti, 'author'):
        name = squash(' '.join(text_of(kid(a, k)) for k in ('first-name', 'middle-name', 'last-name'))) or squash(text_of(kid(a, 'nickname')))
        if name:
            meta['authors'].append({'name': name, 'sort': author_sort(name)})
    lang = squash(text_of(kid(ti, 'lang')))
    if lang:
        meta['language'] = lang
    seq = kid(ti, 'sequence')
    if seq:
        meta['series'] = attr(seq, 'name') or ''
        meta['seriesIndex'] = attr(seq, 'number') or ''
    ann = kid(ti, 'annotation')
    if ann:
        meta['description'] = squash(text_of(ann))
    date = squash(text_of(kid(ti, 'date')))
    if date:
        meta['date'] = date
    meta['subjects'] = [x for x in (squash(text_of(g)) for g in kids(ti, 'genre')) if x]
    pi = by_name(fb, 'publish-info')
    if pi:
        p = squash(text_of(kid(pi, 'publisher')))
        if p:
            meta['publisher'] = p
        isbn = squash(text_of(kid(pi, 'isbn')))
        if isbn:
            meta['identifier'] = 'urn:isbn:' + re.sub(r'[^0-9Xx]', '', isbn)
    # pictures
    for b in kids(fb, 'binary'):
        pic = b64decode(text_of(b))
        kind = sniff_image(pic)
        if kind:
            book.resources['fb2-' + js_str(attr(b, 'id'))] = {'mime': kind['mime'], 'bytes': pic, 'width': kind['width'], 'height': kind['height']}

    def img_ref(node):
        h = re.sub(r'^#', '', attr(node, 'l:href') or attr(node, 'xlink:href') or attr(node, 'href') or '', count=1)
        return 'fb2-' + h if book.resources.get('fb2-' + h) else None
    cp = by_name(ti, 'coverpage')
    if cp:
        im = by_name(cp, 'image')
        r = img_ref(im) if im else None
        if r:
            book.cover = r
    bodies = kids(fb, 'body')
    notes_body = next((b for b in bodies if test(r'notes|comments', attr(b, 'name') or '', 'i')), None)
    main_body = next((b for b in bodies if b is not notes_body), None) or (bodies[0] if bodies else None)

    def inline(nodes):
        out = []
        for nd in nodes:
            if nd.t == 3:
                out.append(tx(nd.v))
                continue
            if nd.t != 1:
                continue
            ln = local(nd.n)
            if ln in _FB2_INLINE:
                out.append(el(_FB2_INLINE[ln], {}, inline(nd.c)))
            elif ln == 'a':
                h = attr(nd, 'l:href') or attr(nd, 'xlink:href') or attr(nd, 'href') or ''
                if attr(nd, 'type') == 'note' or (h.startswith('#') and notes_body):
                    label = re.sub(r'[\[\]]', '', squash(text_of(nd))) or '*'
                    out.append(el('a', {'href': '@fb2-notes#' + re.sub(r'[^A-Za-z0-9_.-]', '_', h[1:]), 'epub:type': 'noteref', 'class': 'noteref'},
                                  [el('sup', {}, [tx(label)])]))
                elif test(r'^https?:', h):
                    out.append(el('a', {'href': h}, inline(nd.c)))
                else:
                    out.extend(inline(nd.c))
            elif ln == 'image':
                r = img_ref(nd)
                if r:
                    out.append(el('img', {'src': r, 'alt': ''}))
            else:
                out.extend(inline(nd.c))
        return out

    def with_authors(n, depth):
        k = blocks_of([x for x in n.c if local(x.n or '') != 'text-author'], depth)
        for ta in kids(n, 'text-author'):
            k.append(el('p', {'class': 'attribution'}, inline(ta.c)))
        return k

    def blocks_of(nodes, depth):
        out = []
        for nd in nodes:
            if nd.t != 1:
                continue
            ln = local(nd.n)
            if ln == 'p':
                out.append(el('p', {}, inline(nd.c)))
            elif ln == 'empty-line':
                out.append(el('p', {'class': 'blank'}, [tx('\u00a0')]))
            elif ln == 'subtitle':
                out.append(el('p', {'class': 'subtitle'}, inline(nd.c)))
            elif ln == 'title':
                parts = []
                for i, p in enumerate(kids(nd, 'p')):
                    if i:
                        parts.append(el('br'))
                    parts.extend(inline(p.c))
                out.append(el('h%d' % min(6, depth + 1), {}, parts))
            elif ln == 'epigraph':
                out.append(el('blockquote', {'class': 'epigraph'}, with_authors(nd, depth)))
            elif ln == 'cite':
                out.append(el('blockquote', {}, with_authors(nd, depth)))
            elif ln == 'poem':
                poem = el('div', {'class': 'poem'})
                for k in nd.c:
                    if k.t != 1:
                        continue
                    kn = local(k.n)
                    if kn == 'title':
                        poem.c.append(el('p', {'class': 'poem-title'}, inline((kid(k, 'p') or k).c)))
                    elif kn == 'stanza':
                        lines = []
                        for i, v in enumerate(kids(k, 'v')):
                            if i:
                                lines.append(el('br'))
                            lines.extend(inline(v.c))
                        poem.c.append(el('p', {'class': 'stanza'}, lines))
                    elif kn == 'text-author':
                        poem.c.append(el('p', {'class': 'attribution'}, inline(k.c)))
                out.append(poem)
            elif ln == 'image':
                r = img_ref(nd)
                if r:
                    out.append(el('div', {'class': 'centred'}, [el('img', {'src': r, 'alt': attr(nd, 'alt') or ''})]))
            elif ln == 'table':
                table = el('table')
                for tr in kids(nd, 'tr'):
                    table.c.append(el('tr', {}, [el('th' if local(c.n) == 'th' else 'td', {}, inline(c.c)) for c in tr.c if c.t == 1]))
                out.append(table)
            elif ln == 'section':
                out.extend(blocks_of(nd.c, depth + 1))
        return out

    chapters = []
    if main_body:
        pre = []
        sections = kids(main_body, 'section')
        for nd in main_body.c:
            if nd.t != 1 or local(nd.n) == 'section':
                continue
            if local(nd.n) == 'title' and squash(text_of(nd)).lower() == (meta['title'] or '').lower():
                continue
            pre.extend(blocks_of([nd], 0))
        if has_content(pre):
            chapters.append(make_chapter(meta['title'], pre, key='fb2-front'))
        for i, s in enumerate(sections):
            title = kid(s, 'title')
            name = ': '.join(squash(text_of(p)) for p in kids(title, 'p')) if title else ''
            chapters.append(make_chapter(name, blocks_of(s.c, 1), key='fb2-s%d' % i))
    if notes_body:
        notes = [el('h2', {}, [tx(squash(text_of(kid(notes_body, 'title'))) or 'Notes')])]
        for s in kids(notes_body, 'section'):
            nid = re.sub(r'[^A-Za-z0-9_.-]', '_', attr(s, 'id') or '')
            label = squash(text_of(kid(s, 'title')))
            paras = blocks_of([x for x in s.c if local(x.n or '') != 'title'], 2)
            first = paras[0] if paras else None
            if first and first.n == 'p':
                first.c.insert(0, el('strong', {}, [tx(label + ' ')]))
            notes.append(el('aside', {'epub:type': 'footnote', 'id': nid, 'class': 'footnote'}, paras))
        chapters.append(make_chapter('Notes', notes, key='fb2-notes'))
    book.chapters = [c for c in chapters if has_content(c.nodes)]
    if meta['series']:
        add_issue(book, 'fb2-series', 'note', 'Part of a series: %s%s' % (meta['series'], ', book ' + meta['seriesIndex'] if meta['seriesIndex'] else ''),
                  'Kept in the details so Kobo, Apple Books and calibre list it with the rest of the series.')
    if book.cover:
        add_issue(book, 'fb2-cover', 'note', 'Cover kept', 'FictionBook keeps its cover as coded text inside the file; it is now a picture readers recognise.')
    if notes_body:
        add_issue(book, 'fb2-notes', 'note', 'Notes linked both ways', 'Each note number in the text leads to its note, and the note leads back.')
    had_cover = bool(book.cover)
    finish_plain(book, False)
    if had_cover:
        book.issues = [x for x in book.issues if x['code'] != 'no-cover']
    return book

