"""A forgiving parser for XML, XHTML and saved HTML, the tree helpers, and the sanitiser (10-markup.js)."""

import re
from functools import lru_cache

from .compat import WS_CHARS, js_str, match_all, num_str, parse_float, parse_int, rx, test

# ---------------------------------------------------------------- named entities (the ones e-books and saved pages actually use)


def _entities():
    e = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'"}
    a0 = ('nbsp iexcl cent pound curren yen brvbar sect uml copy ordf laquo not shy reg macr deg plusmn sup2 sup3 acute '
          'micro para middot cedil sup1 ordm raquo frac14 frac12 frac34 iquest').split(' ')
    for i, n in enumerate(a0):
        e[n] = chr(0xA0 + i)
    c0 = ('Agrave Aacute Acirc Atilde Auml Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml ETH Ntilde '
          'Ograve Oacute Ocirc Otilde Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN szlig agrave aacute acirc atilde '
          'auml aring aelig ccedil egrave eacute ecirc euml igrave iacute icirc iuml eth ntilde ograve oacute ocirc otilde ouml '
          'divide oslash ugrave uacute ucirc uuml yacute thorn yuml').split(' ')
    for i, n in enumerate(c0):
        e[n] = chr(0xC0 + i)
    more = {
        'OElig': 0x152, 'oelig': 0x153, 'Scaron': 0x160, 'scaron': 0x161, 'Yuml': 0x178, 'fnof': 0x192, 'circ': 0x2C6, 'tilde': 0x2DC,
        'ensp': 0x2002, 'emsp': 0x2003, 'thinsp': 0x2009, 'zwnj': 0x200C, 'zwj': 0x200D, 'lrm': 0x200E, 'rlm': 0x200F,
        'ndash': 0x2013, 'mdash': 0x2014, 'lsquo': 0x2018, 'rsquo': 0x2019, 'sbquo': 0x201A, 'ldquo': 0x201C, 'rdquo': 0x201D,
        'bdquo': 0x201E, 'dagger': 0x2020, 'Dagger': 0x2021, 'bull': 0x2022, 'hellip': 0x2026, 'permil': 0x2030, 'prime': 0x2032,
        'Prime': 0x2033, 'lsaquo': 0x2039, 'rsaquo': 0x203A, 'oline': 0x203E, 'euro': 0x20AC, 'trade': 0x2122, 'larr': 0x2190,
        'uarr': 0x2191, 'rarr': 0x2192, 'darr': 0x2193, 'harr': 0x2194, 'minus': 0x2212, 'infin': 0x221E, 'ne': 0x2260,
        'le': 0x2264, 'ge': 0x2265, 'asymp': 0x2248, 'hearts': 0x2665, 'diams': 0x2666, 'spades': 0x2660, 'clubs': 0x2663,
        'Ccaron': 0x10C, 'ccaron': 0x10D, 'Dcaron': 0x10E, 'dcaron': 0x10F, 'Ecaron': 0x11A, 'ecaron': 0x11B, 'Lacute': 0x139,
        'lacute': 0x13A, 'Lcaron': 0x13D, 'lcaron': 0x13E, 'Ncaron': 0x147, 'ncaron': 0x148, 'Racute': 0x154, 'racute': 0x155,
        'Rcaron': 0x158, 'rcaron': 0x159, 'Tcaron': 0x164, 'tcaron': 0x165, 'Uring': 0x16E, 'uring': 0x16F, 'Zcaron': 0x17D,
        'zcaron': 0x17E, 'Lstrok': 0x141, 'lstrok': 0x142, 'Zdot': 0x17B, 'zdot': 0x17C, 'Sacute': 0x15A, 'sacute': 0x15B,
        'Zacute': 0x179, 'zacute': 0x17A, 'Aogon': 0x104, 'aogon': 0x105, 'Eogon': 0x118, 'eogon': 0x119, 'Cacute': 0x106,
        'cacute': 0x107, 'Nacute': 0x143, 'nacute': 0x144, 'Odblac': 0x150, 'odblac': 0x151, 'Udblac': 0x170, 'udblac': 0x171,
        'alpha': 0x3B1, 'beta': 0x3B2, 'gamma': 0x3B3, 'delta': 0x3B4, 'pi': 0x3C0, 'sigma': 0x3C3, 'mu': 0x3BC, 'Omega': 0x3A9,
        'check': 0x2713, 'star': 0x2606, 'starf': 0x2605, 'half': 0xBD, 'nbhy': 0x2011, 'hyphen': 0x2010, 'numsp': 0x2007,
        'puncsp': 0x2008, 'hairsp': 0x200A,
    }
    for k, v in more.items():
        e[k] = chr(v)
    return e


ENTITIES = _entities()
XML_ENTITIES = {'amp', 'lt', 'gt', 'quot', 'apos'}
WIN1252_C1 = [0x20AC, 0x81, 0x201A, 0x192, 0x201E, 0x2026, 0x2020, 0x2021, 0x2C6, 0x2030, 0x160, 0x2039, 0x152, 0x8D, 0x17D, 0x8F,
              0x90, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014, 0x2DC, 0x2122, 0x161, 0x203A, 0x153, 0x9D, 0x17E, 0x178]
_ENTITY_RE = rx(r'&(#[xX][0-9a-fA-F]+|#\d+|[A-Za-z][A-Za-z0-9]*);?')


def decode_entities(s, stats=None):
    """Character references and named entities to characters; stats counts the names met."""
    if '&' not in s:
        return s

    def one(m):
        body = m.group(1)
        if body[0] == '#':
            cp = int(body[2:], 16) if body[1] in 'xX' else int(body[1:])
            if 0x80 <= cp <= 0x9F:
                cp = WIN1252_C1[cp - 0x80]
                if stats is not None:
                    stats['c1'] = stats.get('c1', 0) + 1
            if not cp or cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                return '\uFFFD'
            return chr(cp)
        if body in ENTITIES:
            if stats is not None and body not in XML_ENTITIES:
                stats['named'][body] = stats['named'].get(body, 0) + 1
            return ENTITIES[body]
        if stats is not None:
            stats['unknown'][body] = stats['unknown'].get(body, 0) + 1
        return m.group(0)
    return _ENTITY_RE.sub(one, s)


# ---------------------------------------------------------------- the tree


class Node:
    """An element (t=1: n name, a attributes, c children) or a run of text (t=3: v)."""
    __slots__ = ('t', 'n', 'a', 'c', 'v')

    def __init__(self, t, n=None, a=None, c=None, v=None):
        self.t, self.n, self.a, self.c, self.v = t, n, a, c, v

    def __repr__(self):
        return '<text %r>' % self.v if self.t == 3 else '<%s %r %d kids>' % (self.n, self.a, len(self.c))


def el(name, attrs=None, kids_=None):
    return Node(1, name, attrs if attrs is not None else {}, kids_ if kids_ is not None else [])


def tx(v):
    return Node(3, v=v)


def clone(node):
    """A deep copy, as JSON.parse(JSON.stringify(node)) makes in the browser."""
    if isinstance(node, list):
        return [clone(k) for k in node]
    if node.t == 3:
        return tx(node.v)
    return Node(node.t, node.n, dict(node.a) if node.a is not None else None,
                [clone(k) for k in node.c] if node.c is not None else None, node.v)


# ---------------------------------------------------------------- a forgiving parser for XML, XHTML and the HTML people actually save

VOID = {'br', 'img', 'hr', 'meta', 'link', 'input', 'col', 'area', 'base', 'wbr', 'source', 'param', 'embed', 'track', 'keygen',
        'basefont', 'frame', 'mbp:pagebreak'}
RAW = {'script', 'style'}
BLOCKS = {'p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'dl', 'table', 'blockquote', 'pre', 'section', 'article',
          'aside', 'header', 'footer', 'nav', 'figure', 'hr', 'address', 'fieldset', 'form', 'main', 'center'}
IMPLIED = {'li': ['li'], 'dt': ['dt', 'dd'], 'dd': ['dt', 'dd'], 'tr': ['tr', 'td', 'th'], 'td': ['td', 'th'], 'th': ['td', 'th'],
           'option': ['option'], 'thead': ['tbody', 'tfoot'], 'tbody': ['thead', 'tbody'], 'tfoot': ['thead', 'tbody']}
_P_CLOSERS = ('table', 'li', 'blockquote', 'div', 'td')
_PREFIX_RE = re.compile(r'[a-z0-9]+:(?=[a-z])')
_END_TAG = rx(r'<\/\s*([A-Za-z_][\w:.-]*)\s*>')
_NAME_END = rx(r'[\s/>]')
_ATTR_END = rx(r'[\s=/>]')
_VALUE_END = rx(r'[\s>]')
_NOT_WS = rx(r'\S')
_CDATA_EDGES = rx(r'^\s*<!\[CDATA\[|\]\]>\s*$')
_TAG_START = set('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_')


@lru_cache(maxsize=4096)
def plain(name):
    """A tag name without its namespace prefix (but mbp: is kept, for Mobipocket page breaks)."""
    low = name.lower()
    m = _PREFIX_RE.match(low)
    if m and m.group(0) != 'mbp:':
        return low[m.end():]
    return low


class Parsed:
    def __init__(self, root, issues, decl):
        self.root, self.issues, self.decl = root, issues, decl


def parse_markup(src, html=False, xhtml=False):
    """Parse anything tag-shaped; returns root, issues (unclosed, strayEnd, voidOpen, named, unknown, c1) and decl."""
    issues = {'unclosed': 0, 'strayEnd': 0, 'voidOpen': 0, 'named': {}, 'unknown': {}, 'c1': 0}
    root = el('#root')
    stack = [root]
    decl = None
    n = len(src)
    i = 0
    text_start = 0

    def skip_ws(j):
        m = _NOT_WS.search(src, j)
        return m.start() if m else n

    def close_to(k):
        issues['unclosed'] += max(0, len(stack) - 1 - k)
        del stack[k:]

    def open_idx(pred):
        for k in range(len(stack) - 1, 0, -1):
            if pred(stack[k]):
                return k
        return -1

    def flush_text(end):
        if end > text_start:
            v = decode_entities(src[text_start:end], issues)
            kids_ = stack[-1].c
            if kids_ and kids_[-1].t == 3:
                kids_[-1].v += v
            else:
                kids_.append(tx(v))

    while i < n:
        lt = src.find('<', i)
        if lt < 0:
            break
        c = src[lt + 1] if lt + 1 < n else ''
        if c == '!':
            flush_text(lt)
            if src.startswith('<!--', lt):
                e = src.find('-->', lt + 4)
                i = n if e < 0 else e + 3
            elif src.startswith('<![CDATA[', lt):
                e = src.find(']]>', lt + 9)
                stack[-1].c.append(tx(src[lt + 9:n if e < 0 else e]))
                i = n if e < 0 else e + 3
            else:
                e = src.find('>', lt)
                i = n if e < 0 else e + 1
            text_start = i
            continue
        if c == '?':
            flush_text(lt)
            e = src.find('?>', lt)
            body = src[lt + 2:n if e < 0 else e]
            if test(r'^xml\s', body, 'i'):
                decl = body
            i = n if e < 0 else e + 2
            text_start = i
            continue
        if c == '/':
            m = _END_TAG.match(src, lt, lt + 200)
            if not m:
                i = lt + 1
                continue
            flush_text(lt)
            name = m.group(1).lower() if html else m.group(1)
            pname = plain(name)
            idx = open_idx(lambda x: x.n == name or (not html and plain(x.n) == pname))
            if idx > 0:
                close_to(idx)
            elif pname not in VOID:
                issues['strayEnd'] += 1
            i = m.end()
            text_start = i
            continue
        if c not in _TAG_START:
            i = lt + 1
            continue
        # start tag
        m = _NAME_END.search(src, lt + 1)
        j = m.start() if m else n
        name = src[lt + 1:j].lower() if html else src[lt + 1:j]
        attrs = {}
        self_close = False
        while True:
            j = skip_ws(j)
            if j >= n:
                break
            ch = src[j]
            if ch == '>':
                j += 1
                break
            if ch == '/' and src[j + 1:j + 2] == '>':
                self_close = True
                j += 2
                break
            if ch in '/"\'=':
                j += 1
                continue
            m = _ATTR_END.search(src, j)
            k = m.start() if m else n
            an = src[j:k].lower() if html else src[j:k]
            j = skip_ws(k)
            val = ''
            if j < n and src[j] == '=':
                j = skip_ws(j + 1)
                q = src[j] if j < n else ''
                if q == '"' or q == "'":
                    e = src.find(q, j + 1)
                    val = src[j + 1:n if e < 0 else e]
                    j = n if e < 0 else e + 1
                else:
                    m = _VALUE_END.search(src, j)
                    e = m.start() if m else n
                    val = src[j:e]
                    j = e
            if an and an not in attrs:
                attrs[an] = decode_entities(val, issues)
        flush_text(lt)
        pn = plain(name)
        if html or xhtml:
            # implied closes, as browsers do; broken XHTML gets the same help
            if pn in BLOCKS:
                p = open_idx(lambda x: plain(x.n) == 'p')
                if p > 0 and open_idx(lambda x: plain(x.n) in _P_CLOSERS) < p:
                    if not html:
                        issues['unclosed'] += 1
                    close_to(p)
            if pn in IMPLIED:
                stop_at = (['ul', 'ol'] if pn == 'li' else ['table'] if pn in ('tr', 'thead', 'tbody', 'tfoot')
                           else ['tr'] if pn in ('td', 'th') else ['dl', 'select'])
                boundary = open_idx(lambda x: plain(x.n) in stop_at)
                same = open_idx(lambda x: plain(x.n) in IMPLIED[pn])
                if same > boundary and same > 0:
                    if not html:
                        issues['unclosed'] += 1
                    close_to(same)
        node = el(name, attrs)
        stack[-1].c.append(node)
        is_void = pn in VOID and (html or xhtml or pn == 'mbp:pagebreak')
        if self_close or is_void:
            if is_void and not self_close and not html:
                # <br></br> is fine in XHTML; a lone <br> is not
                closer = rx(r'\s*</' + re.escape(name) + r'\s*>').match(src, j, j + 60)
                if closer:
                    j = closer.end()
                else:
                    issues['voidOpen'] += 1
        elif pn in RAW and (html or xhtml):
            m = rx(r'</' + re.escape(name) + r'\s*>', 'i').search(src, j)
            body = src[j:m.start() if m else n]
            if body:
                node.c.append(tx(_CDATA_EDGES.sub('', body)))
            j = m.end() if m else n
        else:
            stack.append(node)
        i = j
        text_start = i
    flush_text(n)
    if len(stack) > 1:
        issues['unclosed'] += len(stack) - 1
    return Parsed(root, issues, decl)


# ---------------------------------------------------------------- walking the tree

@lru_cache(maxsize=4096)
def local(name):
    k = name.rfind(':')
    return (name[k + 1:] if k >= 0 else name).lower()


def kids(node, name=None):
    return [k for k in node.c if k.t == 1 and (not name or local(k.n) == name)]


def kid(node, name):
    for k in node.c:
        if k.t == 1 and local(k.n) == name:
            return k
    return None


def walk(node, fn):
    """Call fn on node and everything below it; fn returning False skips that node's children."""
    if fn(node) is False:
        return
    if node.c:
        for k in list(node.c):
            walk(k, fn)


def _elements(node):
    """Every element below node, in document order."""
    stack = list(reversed(node.c or []))
    while stack:
        x = stack.pop()
        if x.t == 1:
            yield x
            if x.c:
                stack.extend(reversed(x.c))


def find_all(node, pred):
    return [x for x in _elements(node) if pred(x)]


def find(node, pred):
    for x in _elements(node):
        if pred(x):
            return x
    return None


def by_name(node, name):
    return find(node, lambda x: local(x.n) == name)


def all_by_name(node, name):
    return find_all(node, lambda x: local(x.n) == name)


def attr(node, name):
    """An attribute by its full name, or by its name without a prefix."""
    if not node or node.a is None:
        return None
    a = node.a
    if name in a:
        return a[name]
    ln = name.lower()
    for k in a:
        if local(k) == ln:
            return a[k]
    return None


def text_of(node):
    if not node:
        return ''
    if node.t == 3:
        return node.v
    if node.t != 1:
        return ''
    nm = local(node.n)
    if nm == 'script' or nm == 'style':
        return ''
    s = ''.join(text_of(k) for k in node.c)
    if nm == 'br':
        s += '\n'
    return s


_SQUASH = rx(r'[\s\u00a0]+')


def squash(s):
    if not s:
        return ''
    return _SQUASH.sub(' ', js_str(s)).strip(WS_CHARS)


# ---------------------------------------------------------------- writing XHTML back out, always well formed


def esc_text(s):
    return js_str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def esc_attr(s):
    return js_str(s).replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')


XHTML_VOID = {'br', 'img', 'hr', 'col', 'meta', 'link', 'wbr', 'source'}
_CONTROL = rx(r'[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]')


def _serialize(node, out):
    if isinstance(node, list):
        for k in node:
            _serialize(k, out)
        return
    if node.t == 3:
        out.append(esc_text(_CONTROL.sub('', node.v)))
        return
    if node.t != 1:
        return
    if node.n == '#root':
        _serialize(node.c, out)
        return
    out.append('<' + node.n)
    for k, v in node.a.items():
        if v is not None:
            out.append(' ' + k + '="' + esc_attr(v) + '"')
    if node.n in XHTML_VOID:
        out.append('/>')
        return
    out.append('>')
    _serialize(node.c, out)
    out.append('</' + node.n + '>')


def serialize(node):
    out = []
    _serialize(node, out)
    return ''.join(out)


# ---------------------------------------------------------------- turning anyone's HTML into the small, safe set of tags a reader needs

KEEP_TAGS = {'p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'ul', 'ol', 'li', 'dl', 'dt', 'dd', 'table', 'thead', 'tbody',
             'tfoot', 'tr', 'td', 'th', 'caption', 'img', 'a', 'em', 'strong', 'i', 'b', 'u', 's', 'sub', 'sup', 'br', 'hr', 'span',
             'figure', 'figcaption', 'pre', 'code', 'small', 'cite', 'q', 'abbr', 'section', 'aside', 'kbd', 'var', 'mark', 'del',
             'ins', 'colgroup', 'col', 'dfn', 'samp', 'bdi', 'bdo', 'ruby', 'rt', 'rp', 'time', 'address', 'nav', 'header', 'footer',
             'article', 'main'}
DROP_TAGS = {'script', 'style', 'noscript', 'iframe', 'object', 'embed', 'form', 'input', 'button', 'select', 'textarea', 'canvas',
             'video', 'audio', 'head', 'meta', 'link', 'title', 'base', 'template', 'map', 'area', 'applet', 'frameset', 'frame',
             'math', 'svg', 'dialog', 'label', 'option', 'datalist', 'output', 'progress', 'meter', 'guide'}
RENAME = {'center': 'div', 'tt': 'code', 'strike': 's', 'listing': 'pre', 'xmp': 'pre', 'plaintext': 'pre', 'acronym': 'abbr',
          'big': 'span', 'main': 'div', 'article': 'div', 'header': 'div', 'footer': 'div', 'nav': 'div', 'address': 'p', 'time': 'span'}
KEEP_EPUB_TYPES = r'^(noteref|footnote|endnote|rearnote|note|footnotes|endnotes|pagebreak|bridgehead|epigraph|toc|landmarks)$'
_UNWRAP = {'font', 'blink', 'marquee', 'nobr', 'body', 'html'}


def sanitize_nodes(nodes, ctx):
    """Keep the tags a reader needs; ctx has src(url, attrs), href(url), keep_class and notes (counts of what went)."""
    out = []
    notes = ctx.get('notes')
    src_fn, href_fn = ctx.get('src'), ctx.get('href')

    def bump(k):
        if notes is not None:
            notes[k] = notes.get(k, 0) + 1

    for node in nodes:
        if node.t == 3:
            out.append(tx(node.v))
            continue
        if node.t != 1:
            continue
        name = node.n.lower()
        if name.startswith('mbp:'):
            if name != 'mbp:pagebreak':
                out.extend(sanitize_nodes(node.c, ctx))
            continue
        if ':' in name and name != 'epub:switch':
            out.extend(sanitize_nodes(node.c, ctx))
            continue
        if name == 'epub:switch':
            d = kid(node, 'default')
            if d:
                out.extend(sanitize_nodes(d.c, ctx))
            continue
        if name == 'svg':
            # the usual cover wrapper: <svg><image xlink:href="..."/></svg>
            im = by_name(node, 'image')
            href = im and (attr(im, 'xlink:href') or attr(im, 'href'))
            s = src_fn(href) if href and src_fn else None
            if s:
                out.append(el('img', {'src': s, 'alt': ''}))
                continue
            bump('drawing')
            continue
        if name in DROP_TAGS:
            if name == 'script':
                bump('script')
            elif name in ('iframe', 'video', 'audio', 'object', 'embed'):
                bump('media')
            elif name in ('form', 'input', 'button'):
                bump('form')
            elif name == 'math':
                bump('formula')
            continue
        if name in RENAME:
            was = name
            name = RENAME[name]
            if was == 'center':
                node.a = dict(node.a or {}, **{'class': ((node.a or {}).get('class') or '') + ' centred'})
        if name in _UNWRAP or (name not in KEEP_TAGS and name != 'image'):
            out.extend(sanitize_nodes(node.c, ctx))
            continue
        if name == 'image':
            name = 'img'
        a = {}
        src = node.a or {}
        id_ = src.get('id') or (src.get('name') if name == 'a' else None)
        if id_:
            fixed = re.sub(r'[^A-Za-z0-9_.-]', '_', js_str(id_))
            a['id'] = fixed if re.match(r'[A-Za-z_]', fixed) else 'x' + fixed
        lang = src.get('lang') or src.get('xml:lang')
        if lang and test(r'^[A-Za-z]{2,3}(-[A-Za-z0-9]+)*$', lang):
            a['xml:lang'] = lang
        if src.get('dir') in ('rtl', 'ltr'):
            a['dir'] = src['dir']
        et = src.get('epub:type')
        if et:
            kept = ' '.join(t for t in rx(r'\s+').split(et) if test(KEEP_EPUB_TYPES, t))
            if kept:
                a['epub:type'] = kept
        cls = []
        if ctx.get('keep_class') and src.get('class'):
            cls = [c for c in rx(r'\s+').split(js_str(src['class'])) if test(r'^[A-Za-z_][\w-]*$', c)]
        if src.get('class') and test(r'\bcentred\b', src['class']):
            cls.append('centred')
        if (src.get('align') or '').lower() == 'center':
            cls.append('centred')
        if (src.get('align') or '').lower() == 'right':
            cls.append('right')
        wrap_em = wrap_strong = False
        style = ''
        if src.get('style'):
            st = js_str(src['style']).lower()
            if test(r'text-align\s*:\s*center', st):
                cls.append('centred')
            if test(r'text-align\s*:\s*right', st):
                cls.append('right')
            if test(r'font-style\s*:\s*italic', st):
                wrap_em = True
            if test(r'font-weight\s*:\s*(bold|[6-9]00)', st):
                wrap_strong = True
            if test(r'font-variant\s*:\s*small-caps', st):
                cls.append('smallcaps')
            if test(r'display\s*:\s*none', st):
                bump('hidden')
                continue
            if ctx.get('keep_class'):
                cleaned = clean_css_declarations(src['style'])
                if cleaned:
                    style = cleaned
        if name == 'img':
            s = src.get('src') or src.get('xlink:href') or src.get('href') or src.get('recindex')
            r = src_fn(s, src) if s and src_fn else None
            if not r:
                bump('missing-picture')
                continue
            a['src'] = r
            a['alt'] = squash(src.get('alt') or '')
        if name == 'a':
            h = src.get('href')
            if not h and src.get('filepos'):
                v = parse_int(src['filepos'], 10)
                h = '#filepos' + ('NaN' if v is None else num_str(v))
            if h:
                r = href_fn(h) if href_fn else h
                if r:
                    a['href'] = r
                elif not id_:
                    out.extend(sanitize_nodes(node.c, ctx))
                    continue
        if name in ('td', 'th'):
            if src.get('colspan') and test(r'^\d+$', src['colspan']):
                a['colspan'] = src['colspan']
            if src.get('rowspan') and test(r'^\d+$', src['rowspan']):
                a['rowspan'] = src['rowspan']
        if name == 'ol' and src.get('start') and test(r'^\d+$', src['start']):
            a['start'] = src['start']
        if name in ('abbr', 'span', 'a') and src.get('title'):
            a['title'] = src['title']
        if cls:
            a['class'] = ' '.join(dict.fromkeys(cls))
        if style:
            a['style'] = style
        bare = not a.get('class') and not a.get('id') and not a.get('style') and not a.get('xml:lang')
        if name == 'span' and bare and not wrap_em and not wrap_strong:
            out.extend(sanitize_nodes(node.c, ctx))
            continue
        inner = [] if name in ('img', 'br', 'hr', 'col') else sanitize_nodes(node.c, ctx)
        if wrap_strong:
            inner = [el('strong', {}, inner)]
        if wrap_em:
            inner = [el('em', {}, inner)]
        if name == 'span' and bare:
            out.extend(inner)
            continue
        out.append(el(name, a, inner))
    return out


# ---------------------------------------------------------------- stylesheets: keep the book's look, take out what fights the reader


def _wide_margin(v):
    return (any(parse_float(x) >= 30 for x in match_all(r'(\d+(\.\d+)?)\s*px', v))
            or (test(r'(\d+(\.\d+)?)\s*(pt)', v) and parse_float(v) >= 24))


CSS_FIGHTS = [
    (r'^font-family$', None, 'forced typefaces'),
    (r'^font-size$', lambda v: test(r'\d\s*(px|pt|pc|cm|mm|in)\b', v), 'fixed text sizes'),
    (r'^line-height$', lambda v: test(r'\d\s*(px|pt|pc|cm|mm|in)\b', v), 'fixed line spacing'),
    (r'^(color|background|background-color|background-image)$', lambda v: not test(r'^(inherit|transparent|none|initial)$', v.strip(WS_CHARS), 'i'),
     'text and background colours that vanish on a black-and-white screen'),
    (r'^position$', lambda v: test(r'absolute|fixed', v), 'pinned positions'),
    (r'^(top|left|right|bottom|z-index)$', None, 'pinned positions'),
    (r'^(width|min-width)$', lambda v: test(r'\d\s*(px|pt|cm|mm|in)\b', v) and parse_float(v) > 300, 'widths wider than a small screen'),
    (r'^(height|min-height)$', lambda v: test(r'\d\s*(px|pt|cm|mm|in)\b', v) and parse_float(v) > 300, 'fixed heights'),
    (r'^margin(-left|-right)?$', _wide_margin, 'wide fixed margins'),
    (r'^padding(-left|-right)?$', lambda v: any(parse_float(x) >= 30 for x in match_all(r'(\d+(\.\d+)?)\s*px', v)), 'wide fixed margins'),
    (r'^-webkit-|^-moz-|^-ms-|^-o-', lambda v: False, ''),
]


def clean_css_declarations(block, removed=None):
    """The declarations of one rule, without the ones that fight the reader (their reasons go in removed)."""
    keep = []
    for decl in js_str(block).split(';'):
        k = decl.find(':')
        if k < 0:
            continue
        prop = decl[:k].strip(WS_CHARS).lower()
        val = decl[k + 1:].strip(WS_CHARS)
        if not prop or not val:
            continue
        if test(r'''url\s*\(\s*['"]?\s*(https?:|\/\/)''', val, 'i'):
            if removed is not None:
                removed['pictures fetched from the internet'] = True
            continue
        low = val.lower()
        fight = next((f for f in CSS_FIGHTS if test(f[0], prop) and (not f[1] or f[1](low))), None)
        if fight and fight[2]:
            if removed is not None:
                removed[fight[2]] = True
            continue
        keep.append(prop + ': ' + val)
    return '; '.join(keep)


def clean_css(css, keep_fonts=False):
    """A stylesheet without what fights the reader: a dict with css, removed (reasons) and fonts."""
    removed = {}
    fonts = []
    src = rx(r'\/\*[\s\S]*?\*\/').sub('', js_str(css or ''))

    def imported(m):
        removed['stylesheets fetched from elsewhere'] = True
        return ''
    src = rx(r'@import[^;]*;', 'i').sub(imported, src)
    src = rx(r'@charset[^;]*;', 'i').sub('', src)
    out = []
    # split into top-level rules, keeping @media and @font-face blocks whole
    i = 0
    n = len(src)
    while i < n:
        opened = src.find('{', i)
        if opened < 0:
            break
        sel = src[i:opened].strip(WS_CHARS)
        depth, j = 1, opened + 1
        while j < n and depth:
            if src[j] == '{':
                depth += 1
            elif src[j] == '}':
                depth -= 1
            j += 1
        body = src[opened + 1:j - 1]
        i = j
        if test(r'^@font-face', sel, 'i'):
            if keep_fonts:
                u = rx(r'''url\s*\(\s*['"]?([^'")]+)''', 'i').search(body)
                if u and not test(r'^(https?:|\/\/)', u.group(1), 'i'):
                    fonts.append(u.group(1))
                    out.append(sel + ' {' + body + '}')
                    continue
            removed['embedded typefaces'] = True
            continue
        if test(r'^@media', sel, 'i'):
            if test(r'amzn-kf8|amzn-mobi|print|screen and \(min-width', sel, 'i'):
                continue
            inner = clean_css(body, keep_fonts)
            for r in inner['removed']:
                removed[r] = True
            if inner['css'].strip(WS_CHARS):
                out.append(sel + ' {\n' + inner['css'] + '}')
            continue
        if sel.startswith('@'):
            continue
        decls = clean_css_declarations(body, removed)
        if decls:
            out.append(sel + ' { ' + decls + '; }')
    return {'css': '\n'.join(out) + ('\n' if out else ''), 'removed': list(removed), 'fonts': fonts}
