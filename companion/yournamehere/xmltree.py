"""A small, forgiving XML reader and writer.

Python's own parsers rename prefixes, drop declarations and stop at the first
mistake. Word files must go back exactly as they came, so elements keep their
names and attributes as written and everything unusual (declarations, comments,
CDATA) is kept word for word. Text is a plain str.
"""
import re
import sys

from .jslike import rx, trim

# unclosed tags in a web page table can nest thousands deep
sys.setrecursionlimit(max(sys.getrecursionlimit(), 12000))


class El:
    """An element: name, [attribute, value] pairs, children."""
    __slots__ = ('n', 'a', 'c')

    def __init__(self, name, attrs=None, children=None):
        self.n = name
        self.a = attrs if attrs is not None else []
        self.c = children if children is not None else []


class Raw:
    """Anything kept word for word."""
    __slots__ = ('raw',)

    def __init__(self, raw):
        self.raw = raw


_NAMED = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'"}


def _entity(m):
    e = m.group(1)
    if e in _NAMED:
        return _NAMED[e]
    return chr(int(e[2:], 16) if e[1] == 'x' else int(e[1:]))


def decode_entities(s):
    return re.sub(r'&(#x[0-9a-fA-F]+|#[0-9]+|amp|lt|gt|quot|apos);', _entity, s) if '&' in s else s


def parse_xml(text):
    root = El('#document')
    stack = [root]
    size = len(text)
    i = 1 if text.startswith('\ufeff') else 0
    while i < size:
        lt = text.find('<', i)
        here = stack[-1].c
        if lt < 0:
            here.append(decode_entities(text[i:]))
            break
        if lt > i:
            here.append(decode_entities(text[i:lt]))
        closer = '-->' if text.startswith('<!--', lt) else ']]>' if text.startswith('<![CDATA[', lt) \
            else '>' if text[lt + 1:lt + 2] in ('?', '!') else None
        if closer:
            end = text.find(closer, lt)
            i = size if end < 0 else end + len(closer)
            here.append(Raw(text[lt:i]))
        elif text[lt + 1:lt + 2] == '/':
            end = text.find('>', lt)
            name = trim(text[lt + 2:end])
            # close the matching element (and any left open inside it)
            for k in range(len(stack) - 1, 0, -1):
                if stack[k].n == name:
                    del stack[k:]
                    break
            i = size if end < 0 else end + 1
        else:
            el, i, closed = _start_tag(text, lt + 1)
            here.append(el)
            if not closed:
                stack.append(el)
    return root


def _find(pattern, text, at):
    m = pattern.search(text, at)
    return m.start() if m else len(text)


def _start_tag(text, j):
    """Read a start tag's name and attributes, respecting quotes."""
    size = len(text)
    name_end, attr_end = rx(r'[\s/>]'), rx(r'[\s=/>]')
    value_end, not_space = rx(r'[\s>]'), rx(r'\S')
    k = _find(name_end, text, j)
    el = El(text[j:k])
    j = k
    while True:
        j = _find(not_space, text, j)
        if j >= size:
            return el, j, False
        if text[j] == '>':
            return el, j + 1, False
        if text.startswith('/>', j):
            return el, j + 2, True
        k = _find(attr_end, text, j)
        name = text[j:k]
        k = _find(not_space, text, k)
        value = ''
        if text[k:k + 1] == '=':
            k = _find(not_space, text, k + 1)
            quote = text[k:k + 1]
            if quote and quote in '"\'':
                end = text.find(quote, k + 1)
                end = size if end < 0 else end
                value = decode_entities(text[k + 1:end])
                k = min(end + 1, size)
            else:
                end = _find(value_end, text, k)
                value = decode_entities(text[k:end])
                k = end
        if name:
            el.a.append([name, value])
        elif k == j:
            k += 1
        j = k


def _writable(s):
    """XML 1.0 has no way to write most control characters."""
    return re.sub('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', s)


def _esc_text(s):
    return _writable(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _esc_attr(s):
    return (_writable(s).replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')
            .replace('\n', '&#10;').replace('\r', '&#13;').replace('\t', '&#9;'))


def serialize_xml(node):
    out = []

    def walk(n):
        if isinstance(n, str):
            out.append(_esc_text(n))
        elif isinstance(n, Raw):
            out.append(n.raw)
        elif n.n == '#document':
            for c in n.c:
                walk(c)
        else:
            out.append('<' + n.n)
            for k, v in n.a:
                out.append(f' {k}="{_esc_attr(v)}"')
            if not n.c:
                out.append('/>')
                return
            out.append('>')
            for c in n.c:
                walk(c)
            out.append(f'</{n.n}>')
    walk(node)
    return ''.join(out)


def is_el(n, name=None):
    return isinstance(n, El) and (name is None or n.n == name)


def attr(n, name):
    if n is not None:
        for k, v in n.a:
            if k == name:
                return v
    return None


def set_attr(n, name, value):
    for pair in n.a:
        if pair[0] == name:
            pair[1] = value
            return
    n.a.append([name, value])


def remove_attr(n, name):
    n.a = [p for p in n.a if p[0] != name]


def child(n, name):
    return next((x for x in n.c if is_el(x, name)), None) if n is not None else None


def children(n, name):
    return [x for x in n.c if is_el(x, name)] if n is not None else []


def find_all(n, name, out=None):
    """Every element with this name, depth first, in document order."""
    out = [] if out is None else out
    if n is not None:
        for x in n.c:
            if isinstance(x, El):
                if x.n == name:
                    out.append(x)
                find_all(x, name, out)
    return out


def text_of(n):
    if isinstance(n, str):
        return n
    return ''.join(map(text_of, n.c)) if isinstance(n, El) else ''


def clone(n):
    if isinstance(n, El):
        return El(n.n, [p[:] for p in n.a], [clone(c) for c in n.c])
    return n


def keep(node, wanted):
    """Drop every child, at any depth, that wanted() turns down."""
    node.c = [x for x in node.c if wanted(x)]
    for x in node.c:
        if isinstance(x, El):
            keep(x, wanted)
