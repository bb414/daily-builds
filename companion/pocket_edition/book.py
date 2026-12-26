"""The book every format is read into, and what is done to it on the way (20-book.js)."""

from .compat import WS_CHARS, is_letter, is_letter_or_number, js_round, match_all, replace, rx, split, test, to_fixed
from .core import utf8_encode
from .markup import clone, el, find, serialize, squash, text_of, walk

LEVELS = {
    'stop': 'Would be turned away',
    'shows': 'Shows wrong',
    'tidy': 'Fights your reader',
    'note': 'Done on the way in',
}
FORMAT_NAMES = {
    'epub': 'EPUB', 'mobi': 'Mobipocket (.mobi)', 'azw3': 'Kindle AZW3', 'prc': 'Mobipocket (.prc)', 'pdb': 'Palm text (.pdb)',
    'fb2': 'FictionBook (.fb2)', 'docx': 'Word (.docx)', 'odt': 'OpenDocument text (.odt)', 'html': 'Web page',
    'mhtml': 'Web archive (.mhtml)', 'txt': 'Plain text', 'md': 'Markdown', 'pdf': 'PDF', 'rtf': 'Rich text (.rtf)', 'zip': 'Zip',
}


class Book:
    """A book read from any format: its details, chapters, pictures and the faults found."""

    def __init__(self, file_name, fmt, size=0):
        self.file_name, self.format, self.size = file_name, fmt, size or 0
        self.meta = {'title': '', 'authors': [], 'language': '', 'publisher': '', 'date': '', 'description': '', 'series': '',
                     'seriesIndex': '', 'identifier': '', 'subjects': [], 'rights': ''}
        self.suggestions = {'title': [], 'authors': [], 'language': []}
        self.chapters, self.resources, self.styles = [], {}, []
        self.cover, self.toc = None, None
        self.issues = []
        self.locked = self.unreadable = None
        self.fixed_layout = self.rtl = self.keep_look = False
        self.encoding = None
        self.needs_pdf = False
        self.from_zip = None
        self.epub_version = None
        self.bound = None
        # what the pile knows about it: edits to replay, where it came from, how its cover is made
        self.ops = None
        self.source = self.bound_from = None
        self.cover_style = None
        self.make_cover = False
        self.shrink = None
        self.own_cover = None
        self.password = None
        self.from_pile = None
        self.bound_parts = None

    def __repr__(self):
        return '<Book %s %r>' % (self.format, self.meta['title'] or self.file_name)


class Chapter:
    """A chapter: its title, its nodes, and where it came from."""

    def __init__(self, title, nodes, **extra):
        self.title = squash(title) or ''
        self.nodes = nodes if nodes is not None else []
        self.key = self.href = self.part = None
        self.part_start = self.continued = False
        self.part_index = self.chapter_in_part = None
        self.words_cache = None
        for k, v in extra.items():
            setattr(self, k, v)


def new_book(file_name, fmt, size=0):
    return Book(file_name, fmt, size)


def make_chapter(title, nodes=None, **extra):
    return Chapter(title, nodes, **extra)


def add_issue(book, code, level, title, detail='', **extra):
    """Note a fault (or a thing done); the same code twice only counts it again."""
    for x in book.issues:
        if x['code'] == code:
            x['count'] = x.get('count', 1) + 1
            return x
    issue = {'code': code, 'level': level, 'title': title, 'detail': detail or '', 'fixed': None if level == 'note' else True, 'count': 1}
    issue.update(extra)
    book.issues.append(issue)
    return issue


def suggest(book, field, value, source):
    value = squash(value)
    if not value:
        return
    found = book.suggestions[field]
    if not any(s['value'].lower() == value.lower() for s in found):
        found.append({'value': value, 'from': source})


def plural(n, one, many=None):
    return '%s %s' % (n, one if n == 1 else (many or one + 's'))


def are(n):
    return 'is' if n == 1 else 'are'


def were(n):
    return 'was' if n == 1 else 'were'


def size_text(n):
    if n < 1024:
        return '%d bytes' % n
    if n < 1048576:
        return '%d KB' % js_round(n / 1024)
    return to_fixed(n / 1048576, 1) + ' MB'


# ---------------------------------------------------------------- language

LANG_NAMES = {'en': 'English', 'cs': 'Czech', 'sk': 'Slovak', 'de': 'German', 'fr': 'French', 'es': 'Spanish', 'it': 'Italian',
              'pl': 'Polish', 'nl': 'Dutch', 'pt': 'Portuguese', 'hu': 'Hungarian', 'ru': 'Russian', 'uk': 'Ukrainian', 'sv': 'Swedish',
              'da': 'Danish', 'ro': 'Romanian', 'hr': 'Croatian', 'zh': 'Chinese', 'ja': 'Japanese'}
STOPWORDS = {
    'en': 'the of and to in is that it was for on with as he she you they at be this have from but not by had his her are we which were',
    'cs': 'se na je že to jsem ale jak tak byl jako už jen pro které když po co si mi jsou není něco také protože by bylo jsme',
    'sk': 'sa na je že to som ale ako tak bol už len pre ktoré keď po čo si mi sú nie niečo tiež pretože by bolo sme aj',
    'de': 'der die und das ist nicht zu den von mit sich des auf für im dem ein eine er sie es auch als wird',
    'fr': 'le la les de des et est un une que qui dans pour pas sur au ce il elle ne se du en plus',
    'es': 'el la los las de que y en un una es por con para no se del lo al su como más pero',
    'it': 'il la le di che e un una per non con del della in è si sono al lo gli anche',
    'pl': 'i w się na nie z że to do jest jak ale co tak po od jego za dla już',
    'nl': 'de het een en van is dat in op te zijn niet met voor er die aan ook',
    'pt': 'o a os as de que e do da em um uma para com não se por mais na no',
    'hu': 'a az és hogy nem egy is van meg de csak már mint el ki',
    'ru': 'и в не на что с он я как это по но она они его так все было',
}
STOPSETS = {k: set(v.split(' ')) for k, v in STOPWORDS.items()}


def guess_language(text):
    """The language the words look like: {'code', 'share'} or None."""
    words = match_all(r'[\p{L}]+', str(text or '').lower()[:40000])
    if len(words) < 8:
        return None
    score = {}
    for w in words:
        for k, s in STOPSETS.items():
            if w in s:
                score[k] = score.get(k, 0) + 1
    ranked = sorted(score.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < 3:
        return None
    return {'code': ranked[0][0], 'share': ranked[0][1] / len(words)}


def lang_base(code):
    return split(r'[-_]', str(code or '').lower())[0]


# ---------------------------------------------------------------- typography: straight quotes to the quotes each language uses

QUOTES = {
    'en': ['\u201c', '\u201d', '\u2018', '\u2019'], 'nl': ['\u201c', '\u201d', '\u2018', '\u2019'], 'cs': ['\u201e', '\u201c', '\u201a', '\u2018'],
    'sk': ['\u201e', '\u201c', '\u201a', '\u2018'], 'de': ['\u201e', '\u201c', '\u201a', '\u2018'], 'pl': ['\u201e', '\u201d', '\u201a', '\u2019'],
    'hu': ['\u201e', '\u201d', '\u201a', '\u2019'], 'ro': ['\u201e', '\u201d', '\u201a', '\u2019'], 'hr': ['\u201e', '\u201c', '\u201a', '\u2018'],
    'fr': ['\u00ab', '\u00bb', '\u2039', '\u203a'], 'es': ['\u00ab', '\u00bb', '\u201c', '\u201d'], 'it': ['\u00ab', '\u00bb', '\u201c', '\u201d'],
    'pt': ['\u00ab', '\u00bb', '\u201c', '\u201d'], 'ru': ['\u00ab', '\u00bb', '\u201e', '\u201c'], 'uk': ['\u00ab', '\u00bb', '\u201e', '\u201c'],
    'sv': ['\u201d', '\u201d', '\u2019', '\u2019'], 'da': ['\u00bb', '\u00ab', '\u203a', '\u2039'],
}
BLOCKISH = {'p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'td', 'th', 'dt', 'dd', 'figcaption', 'caption', 'blockquote', 'div', 'pre'}
_OPEN_BEFORE = set(WS_CHARS) | set('([{\u2014\u2013\u00a0/-')
_CLOSE_AFTER = set(WS_CHARS) | set('.,;:!?)')
_SINGLE_OPEN_BEFORE = set(WS_CHARS) | set('([{\u2014\u2013\u00a0"\u201c\u201e\u00ab')


def smart_quotes(nodes, lang):
    """Straight quotes to the language's own; returns how many marks changed."""
    q = QUOTES.get(lang_base(lang)) or QUOTES['en']
    changed = 0

    def do_block(block):
        nonlocal changed
        texts = []

        def collect(nd):
            for k in nd.c:
                if k.t == 3:
                    texts.append(k)
                elif k.t == 1 and k.n not in BLOCKISH and k.n != 'code' and k.n != 'pre':
                    collect(k)
        collect(block)
        if not texts:
            return
        whole = ''.join(t.v for t in texts)
        if '"' not in whole and "'" not in whole:
            return
        out = []
        open_double = False
        last = len(whole) - 1
        for i, ch in enumerate(whole):
            prev = whole[i - 1] if i else ' '
            nxt = whole[i + 1] if i < last else ' '
            if ch == '"':
                opening = prev in _OPEN_BEFORE or i == 0
                use = q[0] if opening and not (open_double and nxt in _CLOSE_AFTER) else q[1]
                open_double = use == q[0]
                out.append(use)
                changed += 1
            elif ch == "'":
                if is_letter_or_number(prev) and is_letter(nxt):
                    out.append('\u2019')
                elif prev in _SINGLE_OPEN_BEFORE or i == 0:
                    out.append(q[2])
                else:
                    out.append('\u2019' if q[3] == '\u2018' else q[3])
                changed += 1
            else:
                out.append(ch)
        result = ''.join(out)
        p = 0
        for t in texts:
            ln = len(t.v)
            t.v = result[p:p + ln]
            p += ln

    def visit(lst):
        for nd in lst:
            if nd.t != 1:
                continue
            if nd.n in ('pre', 'code'):
                continue
            has_block_kids = any(k.t == 1 and k.n in BLOCKISH for k in nd.c)
            if nd.n in BLOCKISH and not has_block_kids:
                do_block(nd)
            else:
                visit(nd.c)
    visit(nodes)
    return changed


# ---------------------------------------------------------------- titles and names

SMALL_WORDS = set('a an and as at but by for from in into nor of on or over the to up with via'.split(' '))


def is_shouting(s):
    letters = rx(r'[^\p{L}]').sub('', s)
    return len(letters) > 3 and letters == letters.upper() and letters != letters.lower()


def proper_nouns(text):
    """Words the text writes with a capital in the middle of a sentence and never in lower case."""
    caps, low = {}, set()
    for m in rx(r'([.!?\u2026"\u201c\u201e\u00bb]\s*|^\s*)?(\p{L}[\p{L}\'\u2019-]*)').finditer(str(text or '')[:60000]):
        w = m.group(2)
        key = w.lower()
        if w[0] != w[0].lower() and w[1:] == w[1:].lower():
            if m.group(1) is None:
                caps[key] = True
        elif w == key:
            low.add(key)
    return {k for k in caps if k not in low}


def nice_case(s, lang=None, proper=None):
    """A title written in capitals, put into ordinary title or sentence case."""
    s = squash(s)
    if not is_shouting(s):
        return s
    lower = s.lower()

    def cap(w):
        return w[:1].upper() + w[1:]
    words = lower.split(' ')
    if lang_base(lang) and lang_base(lang) != 'en':
        return ' '.join(cap(w) if i == 0 or (proper and rx(r"[^\p{L}'\u2019-]").sub('', w) in proper) else w for i, w in enumerate(words))
    return ' '.join(w if i and w in SMALL_WORDS else cap(w) for i, w in enumerate(words))


def looks_like_file_name(t):
    t = str(t or '').strip(WS_CHARS)
    if not t:
        return True
    return (test(r'_|\.(docx?|epub|pdf|txt|html?|mobi|azw3?|fb2|rtf|odt)$', t, 'i')
            or test(r'\b(final|draft|copy|v\d+|version \d+)\b', t, 'i')
            or test(r'^(untitled|document\d*|microsoft word|book\d*|new document|unknown)$', t, 'i'))


def title_from_file_name(name):
    t = replace(r'\.fb2$', replace(r'\.[A-Za-z0-9]{1,5}$', str(name or ''), ''), '', 'i')
    t = replace(r'[_]+', t, ' ', 'g')
    t = replace(r'\s*[-(]?\b(final|draft|copy|v\d+)\b\)?', t, '', 'gi')
    t = replace(r'(\S)-(?=\S)', t, '$1 ', 'g')
    t = squash(t)
    if not t:
        return ''
    return t[0].upper() + t[1:]


ORG_WORDS = (r'\b(society|union|club|ltd|limited|plc|university|college|press|council|committee|association|team|group|department|'
             r'school|trust|inc|llc|gmbh)\b|\bs\.\s?r\.\s?o\.')
PARTICLES = {'van', 'von', 'de', 'der', 'den', 'da', 'di', 'du', 'la', 'le', 'del', 'della', 'ter', 'ten', 'af', 'al', 'bin', 'ibn'}


def author_sort(name):
    """'Surname, Given names', as libraries file authors; organisations stay as they are."""
    name = squash(name)
    if not name or test(ORG_WORDS, name, 'i') or ',' in name:
        return name
    parts = name.split(' ')
    if len(parts) < 2:
        return name
    suffix = ''
    if test(r'^(jr\.?|sr\.?|ii|iii|iv|phd|obe|mbe)$', parts[-1], 'i'):
        suffix = ', ' + parts.pop()
    if len(parts) < 2:
        return name
    # the surname is the last word; particles such as van der or de follow the given names, as library catalogues file them
    surname = parts[-1]
    k = len(parts) - 1
    while k > 1 and parts[k - 1].lower() in PARTICLES:
        k -= 1
    return surname + ', ' + ' '.join(parts[:k] + parts[k:-1]) + suffix


def split_authors(s):
    found = split(r'\s*(?:;|&|\band\b|\ba\b(?=\s+[A-ZČŠŽŘ]))\s*', str(s or ''))
    return [x for x in (squash(p) for p in found) if x and not test(r'^(unknown|anonymous|neznámý|author)$', x, 'i')]


# ---------------------------------------------------------------- chapters


def find_in(nodes, pred):
    for nd in nodes:
        if nd.t != 1:
            continue
        if pred(nd):
            return nd
        f = find(nd, pred)
        if f:
            return f
    return None


def chapter_title_from(nodes):
    h = find_in(nodes, lambda x: x.n in ('h1', 'h2', 'h3', 'h4'))
    if h:
        return squash(replace(r'\s*\n\s*', text_of(h).strip(WS_CHARS), ': ', 'g'))
    return ''


def nodes_text(nodes):
    return ' '.join(text_of(nd) for nd in nodes)


_WORDS = r"[\p{L}\p{N}]+(?:['\u2019-][\p{L}\p{N}]+)*"


def count_words(s):
    return sum(1 for _ in rx(_WORDS).finditer(str(s)))


def chapter_words(ch):
    if ch.words_cache is None:
        ch.words_cache = count_words(nodes_text(ch.nodes))
    return ch.words_cache


def has_content(nodes):
    for nd in nodes:
        if nd.t == 3 and nd.v.strip(WS_CHARS):
            return True
        if nd.t == 1 and (nd.n in ('img', 'hr', 'table') or has_content(nd.c)):
            return True
    return False


def serialized_size(ch):
    return len(utf8_encode(serialize(ch.nodes)))


def book_stats(book):
    words = images = 0
    for ch in book.chapters:
        words += chapter_words(ch)
        for nd in ch.nodes:
            def count(x):
                nonlocal images
                if x.t == 1 and x.n == 'img':
                    images += 1
            walk(nd, count)
    return {'words': words, 'chapters': len(book.chapters), 'images': images, 'minutes': max(1, js_round(words / 230))}


def top_level(nodes):
    """The nodes inside wrapper divs and sections, so headings inside them can start new chapters."""
    top = nodes
    for _ in range(4):
        els = [n for n in top if n.t == 1]
        if not els or not all(n.n in ('div', 'section') and not test('poem|stanza|epigraph', n.a.get('class') or '') for n in els):
            break
        if any(n.t == 3 and n.v.strip(WS_CHARS) for n in top):
            break
        top = [k for n in els for k in n.c]
    return top


def split_at_headings(ch):
    """A chapter cut at its h1 and h2 headings, or None when it has fewer than two parts."""
    parts, cur = [], []
    for nd in top_level(ch.nodes):
        if nd.t == 1 and nd.n in ('h1', 'h2') and any(x.t == 1 for x in cur):
            parts.append(cur)
            cur = []
        cur.append(nd)
    if cur:
        parts.append(cur)
    if len(parts) < 2:
        return None
    return [make_chapter(chapter_title_from(p) or (ch.title + ' (' + str(i + 1) + ')' if i else ch.title), p) for i, p in enumerate(parts)]


def split_by_size(ch, max_bytes):
    """A chapter cut into files small enough for older readers: at headings, or between paragraphs."""
    if serialized_size(ch) <= max_bytes:
        return [ch]
    via = split_at_headings(ch)
    if via and all(serialized_size(c) <= max_bytes for c in via):
        return via
    first = ch.nodes[0] if len(ch.nodes) == 1 else None
    top = first.c if first is not None and first.t == 1 and first.n == 'div' and len(first.c) > 4 else ch.nodes
    parts, cur, size = [], [], 0
    for nd in top:
        s = len(utf8_encode(serialize(nd)))
        if cur and size + s > max_bytes * 0.9:
            parts.append(cur)
            cur, size = [], 0
        cur.append(nd)
        size += s
    if cur:
        parts.append(cur)
    return [make_chapter(ch.title + ' (continued)' if i else ch.title, p, continued=i > 0) for i, p in enumerate(parts)]


# ---------------------------------------------------------------- editing the reading order


def move_chapter(book, i, by):
    j = i + by
    if j < 0 or j >= len(book.chapters):
        return False
    c = book.chapters.pop(i)
    book.chapters.insert(j, c)
    book.toc = None
    return True


def drop_chapter(book, i):
    c = book.chapters.pop(i)
    book.toc = None
    return c


def merge_with_next(book, i):
    if i + 1 >= len(book.chapters):
        return False
    a, b = book.chapters[i], book.chapters[i + 1]
    a.nodes = a.nodes + b.nodes
    a.words_cache = None
    del book.chapters[i + 1]
    book.toc = None
    return True


def split_chapter(book, i):
    parts = split_at_headings(book.chapters[i])
    if not parts:
        return False
    book.chapters[i:i + 1] = parts
    book.toc = None
    return True


def bind_books(books, meta=None):
    """Several books, or reading-list pieces, bound into one volume."""
    meta = meta or {}
    out = new_book((meta['title'] if meta.get('title') else 'Reading pack') + '.epub', 'bound', 0)
    out.meta.update({'title': 'Reading pack', 'authors': [], 'language': ''})
    out.meta.update(meta)
    langs = {}
    for bi, b in enumerate(books):
        prefix = 'b%d-' % (bi + 1)

        def remap(href, b=b, prefix=prefix):
            return prefix + href if href and href in b.resources else href
        for href, r in b.resources.items():
            out.resources[prefix + href] = r
        for ci, ch in enumerate(b.chapters):
            nodes = clone(ch.nodes)
            for nd in nodes:
                def retarget(x):
                    if x.t == 1 and x.n == 'img' and x.a.get('src'):
                        x.a['src'] = remap(x.a['src'])
                walk(nd, retarget)
            key_part = ch.key if ch.key else ci
            c = make_chapter(ch.title, nodes, part=b.meta['title'] or b.file_name, part_index=bi, chapter_in_part=ci,
                             key=prefix + str(key_part))
            if ci == 0 and len(b.chapters) > 1:
                c.part_start = True
            if len(b.chapters) == 1:
                c.part = None
                c.title = b.meta['title'] or ch.title

            # ids and links get the book's prefix so two books' "chapter1" anchors never collide
            def prefixed(x, prefix=prefix):
                if x.t != 1:
                    return
                if x.a.get('id'):
                    x.a['id'] = prefix + x.a['id']
                if x.n == 'a' and x.a.get('href'):
                    h = x.a['href']
                    if h.startswith('#'):
                        x.a['href'] = '#' + prefix + h[1:]
                    elif h.startswith('@'):
                        k = h.find('#')
                        x.a['href'] = '@' + prefix + (h[1:] if k < 0 else h[1:k] + '#' + prefix + h[k + 1:])
            walk(el('#', {}, c.nodes), prefixed)
            out.chapters.append(c)
        out.styles.extend(b.styles)
        lb = lang_base(b.meta['language'])
        if lb:
            langs[lb] = langs.get(lb, 0) + book_stats(b)['words']
        if not out.cover and b.cover and bi == 0:
            out.cover = prefix + b.cover
    if not out.meta['authors']:
        # a bound book is by the authors of its parts, each once
        seen = set()
        for b in books:
            for a in b.meta['authors']:
                if a['name'].lower() not in seen:
                    seen.add(a['name'].lower())
                    out.meta['authors'].append({'name': a['name'], 'sort': a['sort']})
    ranked = sorted(langs.items(), key=lambda kv: -kv[1])
    if not out.meta['language'] and ranked:
        out.meta['language'] = ranked[0][0]
    out.bound = [b.file_name for b in books]
    add_issue(out, 'bound', 'note', 'Bound %s into one book' % plural(len(books), 'file'),
              '; '.join(b.meta['title'] or b.file_name for b in books))
    return out


# ---------------------------------------------------------------- contents


def ensure_id(node, want):
    if not node.a.get('id'):
        node.a['id'] = want
    return node.a['id']


def build_toc(book):
    """The contents: chapters, the parts of a bound book, and the subheadings of long chapters."""
    if book.toc:
        return book.toc
    toc = []
    last_part = None
    for i, ch in enumerate(book.chapters):
        if ch.part and ch.part != last_part and ch.part_start:
            toc.append({'title': ch.part, 'ch': i, 'anchor': None, 'level': 1, 'part': True})
            last_part = ch.part
        if ch.continued:
            continue
        # a chapter that starts a part under the same name is not listed again under it
        if ch.part and ch.part_start and squash(ch.title).lower() == squash(ch.part).lower():
            continue
        toc.append({'title': ch.title or 'Section %d' % (i + 1), 'ch': i, 'anchor': None, 'level': 2 if ch.part else 1})
        # a long chapter with several subheadings gets them listed too
        subs = []
        for nd in ch.nodes:
            walk(nd, lambda x: subs.append(x) if x.t == 1 and x.n in ('h2', 'h3') else None)
        if len(subs) >= 2 and chapter_words(ch) > 600:
            for k, h in enumerate(subs):
                toc.append({'title': squash(text_of(h)), 'ch': i, 'anchor': ensure_id(h, 'sec%d-%d' % (i + 1, k + 1)),
                            'level': 3 if ch.part else 2})
    return toc

