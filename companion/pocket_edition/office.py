"""OpenDocument text and Rich Text Format files (42-office.js)."""

import re

from .book import add_issue, has_content, looks_like_file_name, make_chapter, new_book, nodes_text, plural, suggest
from .compat import js_number, num_str, parse_int, replace, rx, test, trim
from .core import READER_IMAGES, decode_as, latin1, normalise_encoding_name, read_zip, sniff_image
from .formats import finish_plain
from .markup import attr, by_name, el, find, find_all, kid, kids, local, parse_markup, squash, text_of, tx
from .pdf import PLACEHOLDER_PEOPLE


def _heading_name(lvl):
    """'h' + Math.min(6, lvl), written as the browser writes the number."""
    if isinstance(lvl, float) and lvl != lvl:
        return 'hNaN'
    return 'h' + num_str(min(6, lvl))


def _whole_text(s):
    """Text as the browser holds it once written out: surrogate pairs joined, a lone half shown as a replacement mark."""
    if not any('\ud800' <= ch <= '\udfff' for ch in s):
        return s
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'replace')


# ---------------------------------------------------------------- OpenDocument text (.odt): LibreOffice, Google Docs downloads, Pages exports

def _has(node, name):
    return node is not None and attr(node, name) is not None


def read_odt(data, file_name, zip_in=None):
    book = new_book(file_name, 'odt', len(data))
    zf = zip_in or read_zip(data)
    files = {}
    for e in zf.entries:
        files[e.name.replace('\\', '/')] = e

    def get_text(p):
        e = files.get(p)
        return decode_as(e.read()['data'], 'utf-8') if e else None
    if 'META-INF/manifest.xml' in files and test('encryption-data', get_text('META-INF/manifest.xml') or ''):
        book.unreadable = ('This OpenDocument file is locked with a password. Open it in LibreOffice, use File, Save As, untick '
                           '"Save with password", and open the new copy.')
        return book
    content = get_text('content.xml')
    if not content:
        book.unreadable = 'There is no text inside this OpenDocument file (content.xml is missing).'
        return book
    doc = parse_markup(content).root
    # styles: which paragraph styles are headings or the title, which text styles are bold or italic
    style_info = {}

    def read_styles(root):
        for s in find_all(root, lambda x: local(x.n) == 'style' and x.n.startswith('style:')):
            name = attr(s, 'style:name')
            tp = kid(s, 'text-properties')
            pp = kid(s, 'paragraph-properties')
            style_info[name] = {
                'parent': attr(s, 'style:parent-style-name'), 'display': (attr(s, 'style:display-name') or name or '').lower(),
                # a property the style does not set is None, so the parent style's value shows through
                'bold': test(r'bold|[6-9]00', attr(tp, 'fo:font-weight')) if _has(tp, 'fo:font-weight') else None,
                'italic': test(r'italic|oblique', attr(tp, 'fo:font-style')) if _has(tp, 'fo:font-style') else None,
                'under': attr(tp, 'style:text-underline-style') != 'none' if _has(tp, 'style:text-underline-style') else None,
                'sup': test(r'^super', attr(tp, 'style:text-position')) if _has(tp, 'style:text-position') else None,
                'sub': test(r'^sub', attr(tp, 'style:text-position')) if _has(tp, 'style:text-position') else None,
                'centre': attr(pp, 'fo:text-align') == 'center' if _has(pp, 'fo:text-align') else None, 'level': attr(s, 'style:default-outline-level'),
            }
    read_styles(parse_markup(get_text('styles.xml') or '').root)
    read_styles(doc)

    def resolve(name, key):
        s = style_info.get(name)
        d = 0
        while s and d < 10:
            d += 1
            if s[key] is not None:
                return s[key]
            s = style_info.get(s['parent'])
        return None

    def style_name(name):
        s = style_info.get(name)
        d = 0
        names = []
        while s and d < 10:
            d += 1
            names.append(s['display'])
            s = style_info.get(s['parent'])
        return ' '.join(names)
    list_kinds = {}
    for ls in find_all(doc, lambda x: local(x.n) == 'list-style'):
        list_kinds[attr(ls, 'style:name')] = 'ol' if kid(ls, 'list-level-style-number') else 'ul'
    counts = {'notes': 0, 'comments': 0, 'changes': 0, 'images': 0}
    pending = []

    def inline(nodes):
        out = []
        for n in nodes:
            if n.t == 3:
                out.append(tx(replace(r'\s+', n.v, ' ', 'g')))
                continue
            if n.t != 1:
                continue
            ln = local(n.n)
            if ln == 's':
                k = max(1, min(20, parse_int(attr(n, 'text:c') or '1') or 1))
                out.append(tx(' ' * k))
                continue
            if ln == 'tab':
                out.append(tx(' '))
                continue
            if ln == 'line-break':
                out.append(el('br'))
                continue
            if ln == 'span':
                st = attr(n, 'text:style-name')
                inner = inline(n.c)
                if resolve(st, 'sup'):
                    inner = [el('sup', {}, inner)]
                elif resolve(st, 'sub'):
                    inner = [el('sub', {}, inner)]
                if resolve(st, 'under'):
                    inner = [el('u', {}, inner)]
                if resolve(st, 'italic'):
                    inner = [el('em', {}, inner)]
                if resolve(st, 'bold'):
                    inner = [el('strong', {}, inner)]
                out.extend(inner)
                continue
            if ln == 'a':
                h = attr(n, 'xlink:href') or ''
                out.append(el('a', {'href': h}, inline(n.c)) if test(r'^(https?:|mailto:|#)', h) else el('span', {}, inline(n.c)))
                continue
            if ln == 'note':
                counts['notes'] += 1
                nid = 'note%d' % counts['notes']
                cite = squash(text_of(kid(n, 'note-citation'))) or str(counts['notes'])
                out.append(el('a', {'epub:type': 'noteref', 'href': '#' + nid, 'id': nid + '-ref', 'class': 'noteref'}, [el('sup', {}, [tx(cite)])]))
                paras = [inline(p.c) for p in kids(kid(n, 'note-body') or el('x'), 'p')]
                first = paras.pop(0) if paras else []
                pending.append(el('aside', {'epub:type': 'footnote', 'id': nid, 'class': 'footnote'},
                                  [el('p', {}, [el('a', {'href': '#' + nid + '-ref', 'class': 'noteback'}, [tx(cite)]), tx(' ')] + first)]
                                  + [el('p', {}, p) for p in paras]))
                continue
            if ln == 'annotation':
                counts['comments'] += 1
                continue
            if ln == 'frame':
                im = by_name(n, 'image')
                src = attr(im, 'xlink:href') if im else None
                pic = files[src].read()['data'] if src and src in files else None
                kind = sniff_image(pic) if pic is not None else None
                if kind and not test(r'emf|wmf', kind['mime']):
                    book.resources[src] = {'mime': kind['mime'], 'bytes': pic, 'width': kind['width'], 'height': kind['height']}
                    counts['images'] += 1
                    out.append(el('img', {'src': src, 'alt': squash(text_of(kid(n, 'desc')) or attr(n, 'draw:name') or '')}))
                continue
            if ln in ('change', 'change-start', 'change-end', 'bookmark', 'bookmark-start', 'bookmark-end', 'soft-page-break', 'sequence-decls'):
                continue
            out.extend(inline(n.c))
        return out
    blocks = []
    title_text = ['']

    def block(nodes, list_depth):
        for n in nodes:
            if n.t != 1:
                continue
            ln = local(n.n)
            if ln == 'h':
                lvl = min(6, parse_int(attr(n, 'text:outline-level') or '1') or 1)
                blocks.append(el('h' + num_str(lvl), {}, inline(n.c)))
            elif ln == 'p':
                st = attr(n, 'text:style-name')
                sname = style_name(st)
                inner = inline(n.c)
                if test(r'(^|\s)title(\s|$)', sname) and not title_text[0]:
                    title_text[0] = squash(nodes_text(inner))
                    continue
                m = rx(r'heading (\d)').search(sname)
                lvl = resolve(st, 'level') or (m.group(1) if m else None)
                if lvl:
                    blocks.append(el(_heading_name(js_number(lvl)), {}, inner))
                    continue
                if not has_content(inner):
                    continue
                if test('subtitle', sname):
                    blocks.append(el('p', {'class': 'subtitle'}, inner))
                elif test('quot', sname):
                    blocks.append(el('blockquote', {}, [el('p', {}, inner)]))
                else:
                    blocks.append(el('p', {'class': 'centred'} if resolve(st, 'centre') else {}, inner))
            elif ln == 'list':
                lst = el(list_kinds.get(attr(n, 'text:style-name')) or 'ul')
                for item in kids(n, 'list-item'):
                    li = el('li')
                    for k in item.c:
                        if k.t != 1:
                            continue
                        if local(k.n) in ('p', 'h'):
                            li.c.extend(inline(k.c))
                        elif local(k.n) == 'list':
                            save = len(blocks)
                            block([k], (list_depth or 0) + 1)
                            sub = blocks[save:]
                            del blocks[save:]
                            li.c.extend(sub)
                    lst.c.append(li)
                blocks.append(lst)
            elif ln == 'table':
                table = el('table')
                for row in find_all(n, lambda x: local(x.n) == 'table-row'):
                    cells = []
                    for c in kids(row, 'table-cell'):
                        span = attr(c, 'table:number-columns-spanned')
                        inner = []
                        for i, p in enumerate(kids(c, 'p')):
                            inner.extend(([el('br')] if i else []) + inline(p.c))
                        cells.append(el('td', {'colspan': span} if span else {}, inner))
                    table.c.append(el('tr', {}, cells))
                blocks.append(table)
            elif ln in ('section', 'index-body', 'table-of-content'):
                if ln == 'section':
                    block(n.c, list_depth)
            elif ln == 'tracked-changes':
                counts['changes'] += len(kids(n, 'changed-region'))
            if pending:
                blocks.extend(pending)
                del pending[:]
    text_el = find(doc, lambda x: local(x.n) == 'text' and x.n.startswith('office:'))
    if text_el:
        block(text_el.c, 0)
    # chapters at the top heading level used
    levels = [int(b.n[1]) for b in blocks if test(r'^h[1-6]$', b.n)]
    top = min(levels) if levels else 0
    chapters = []
    cur = None
    notes = []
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
        cur.nodes.append(b)
    if cur:
        cur.nodes.extend(notes)
        if has_content(cur.nodes):
            chapters.append(cur)
    book.chapters = chapters
    meta = parse_markup(get_text('meta.xml') or '').root
    mt = squash(text_of(by_name(meta, 'title')))
    creator = squash(text_of(by_name(meta, 'creator')) or text_of(by_name(meta, 'initial-creator')))
    lang = squash(text_of(by_name(meta, 'language')))
    title_text = title_text[0]
    if title_text:
        suggest(book, 'title', title_text, 'the Title line in the document')
    if mt and not looks_like_file_name(mt):
        suggest(book, 'title', mt, 'the document properties')
    if chapters and chapters[0].title and not title_text:
        suggest(book, 'title', chapters[0].title, 'the first heading')
    if creator and not test(PLACEHOLDER_PEOPLE, creator, 'i'):
        suggest(book, 'authors', creator, 'the document properties')
    if lang:
        book.meta['language'] = lang
    if counts['notes']:
        add_issue(book, 'odt-notes', 'note', '%s kept' % plural(counts['notes'], 'footnote'), 'Each is linked from its number and sits at the end of its chapter.')
    if counts['comments']:
        add_issue(book, 'comments', 'note', '%s left out' % plural(counts['comments'], 'comment'), 'Comments in the margin are not part of the text.')
    if counts['changes']:
        add_issue(book, 'tracked', 'note', 'Tracked changes', '%s recorded in the file; the text is taken as it now reads. Check the original if '
                  'some were still being discussed.' % plural(counts['changes'], 'tracked change'))
    if top:
        add_issue(book, 'odt-headings', 'note', 'Found %s from headings' % plural(sum(1 for c in chapters if c.title), 'chapter'),
                  'Paragraphs in the Heading %d style start chapters; smaller headings stay inside them.' % top)
    else:
        add_issue(book, 'docx-no-headings', 'shows', 'No headings in the document', 'Without headings the whole document is one chapter. Give '
                  'chapter titles the Heading 1 style and open it again to get chapters and contents.', fixed=False)
    finish_plain(book, True)
    return book


# ---------------------------------------------------------------- Rich Text Format (.rtf): TextEdit, WordPad and older Word files

RTF_SYMBOLS = {'emdash': '\u2014', 'endash': '\u2013', 'lquote': '\u2018', 'rquote': '\u2019', 'ldblquote': '\u201c', 'rdblquote': '\u201d',
               'bullet': '\u2022', 'tab': ' ', 'line': '\n'}
RTF_SKIP = {'fonttbl', 'colortbl', 'stylesheet', 'info', 'header', 'headerl', 'headerr', 'headerf', 'footer', 'footerl', 'footerr', 'footerf',
            'object', 'themedata', 'colorschememapping', 'datastore', 'latentstyles', 'listtable', 'listoverridetable', 'rsidtbl', 'generator',
            'xmlnstbl', 'mmathPr', 'fldinst', 'listtext', 'pntext', 'pntxta', 'pntxtb', 'filetbl', 'revtbl', 'userprops', 'docvar',
            'bkmkstart', 'bkmkend', 'annotation', 'atnid', 'atnauthor', 'atrfstart', 'atrfend', 'nonshppict', 'shpinst', 'xe', 'tc', 'falt',
            'panose', 'blipuid', 'pgdsctbl', 'protusertbl', 'wgrffmtfilter', 'expandedcolortbl'}
_RTF_CONTROL = re.compile(r"\\([a-zA-Z]+)(-?[0-9]+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])", re.S)
_HEX_OR_SPACE = rx(r'[0-9a-fA-F\s]')
_PLAIN_STOP = re.compile(r'[\\{}\r\n]')


def _new_para():
    return {'style': None, 'level': None, 'centre': False, 'list': None, 'intbl': False}


def read_rtf(data, file_name):
    book = new_book(file_name, 'rtf', len(data))
    src = latin1(data, 0, len(data))
    if not src.startswith('{\\rtf'):
        book.unreadable = 'This is not a Rich Text file inside.'
        return book
    cpm = rx(r'\\ansicpg(\d+)').search(src)
    codepage = (normalise_encoding_name('windows-' + cpm.group(1)) or 'windows-1252') if cpm else 'windows-1252'
    # the style sheet: which numbered styles are headings
    heading_styles = {}
    ss = src.find('{\\stylesheet')
    if ss >= 0:
        depth = 0
        k = ss
        while k < len(src):
            if src[k] == '{':
                depth += 1
            elif src[k] == '}':
                depth -= 1
                if depth == 0:
                    break
            k += 1
        for m in re.finditer(r'\{([^{}]*)\}', src[ss + 1:k]):
            num = rx(r'\\s(\d+)(?![a-z\d])', 'i').search(m.group(1))
            if not num:
                continue
            name = trim(replace(r';\s*$', replace(r'\\[a-z]+-?\d* ?', m.group(1), '', 'gi'), '')).lower()
            h = rx(r'^heading (\d)').search(name) or rx(r'^(nadpis|berschrift|titre) (\d)').search(name)
            if h:
                heading_styles[int(num.group(1))] = int(h.group(2) if h.lastindex == 2 else h.group(1))
            elif name == 'title':
                heading_styles[int(num.group(1))] = 0
    title = ''
    author = ''
    ti = rx(r'\{\\title\s+([^}]*)\}').search(src)
    au = rx(r'\{\\author\s+([^}]*)\}').search(src)
    # state
    stack = []
    st = {'skip': False, 'b': False, 'i': False, 'u': False, 'sup': False, 'sub': False, 'uc': 1, 'dest': ''}
    paras = []
    runs = []
    para = _new_para()
    row = None
    table = None
    cell = []
    byte_buf = []
    refs = 0
    table_entry = None
    pict = None
    notes = []
    note_depth = -1
    note_runs = None
    note_para = None

    def add_text(t):
        if not t:
            return
        target = note_runs if note_runs is not None else runs
        last = target[-1] if target else None
        fmt = ('b' if st['b'] else '') + ('i' if st['i'] else '') + ('u' if st['u'] else '') + ('^' if st['sup'] else '') + ('_' if st['sub'] else '')
        if last and last.get('fmt') == fmt and not last.get('img') and not last.get('ref'):
            last['text'] += t
        else:
            target.append({'text': t, 'fmt': fmt})

    def flush_bytes():
        if byte_buf:
            add_text(decode_as(bytes(byte_buf), codepage))
            del byte_buf[:]

    def run_nodes(lst):
        out = []
        for r in lst:
            if r.get('img'):
                out.append(el('img', {'src': r['img'], 'alt': ''}))
                continue
            if r.get('ref'):
                out.append(el('a', {'epub:type': 'noteref', 'href': '#rtfnote%d' % r['ref'], 'id': 'rtfnote%d-ref' % r['ref'], 'class': 'noteref'},
                              [el('sup', {}, [tx(str(r['ref']))])]))
                continue
            nodes = []
            for k, p in enumerate(_whole_text(r['text']).split('\n')):
                if k:
                    nodes.append(el('br'))
                if p:
                    nodes.append(tx(p))
            fmt = r['fmt']
            if '^' in fmt:
                nodes = [el('sup', {}, nodes)]
            if '_' in fmt:
                nodes = [el('sub', {}, nodes)]
            if 'u' in fmt:
                nodes = [el('u', {}, nodes)]
            if 'i' in fmt:
                nodes = [el('em', {}, nodes)]
            if 'b' in fmt:
                nodes = [el('strong', {}, nodes)]
            out.extend(nodes)
        return out

    def end_para():
        nonlocal runs
        flush_bytes()
        if note_runs is not None:
            # a paragraph break inside a footnote stays inside the note
            if note_runs:
                add_text('\n')
            return
        nodes = run_nodes(runs)
        runs = []
        if para['intbl']:
            cell.append(nodes)
            return
        if not has_content(nodes):
            return
        paras.append({'nodes': nodes, 'level': para['level'], 'centre': para['centre'], 'list': para['list']})
    i = 0
    n = len(src)
    group_depth = 0
    while i < n:
        c = src[i]
        if c == '{':
            flush_bytes()
            stack.append(dict(st))
            group_depth += 1
            i += 1
            continue
        if c == '}':
            flush_bytes()
            if pict and group_depth == pict['depth']:
                pic = bytes(int(x, 16) for x in re.findall(r'[0-9a-fA-F]{2}', pict['hex']))
                kind = sniff_image(pic)
                if kind and kind['mime'] in READER_IMAGES:
                    key = 'rtf-picture-%d.%s' % (len(book.resources) + 1, kind['ext'])
                    book.resources[key] = {'mime': kind['mime'], 'bytes': pic, 'width': kind['width'], 'height': kind['height']}
                    (note_runs if note_runs is not None else runs).append({'img': key})
                pict = None
            if note_runs is not None and group_depth == note_depth:
                notes.append(run_nodes(note_runs))
                note_runs = None
                note_depth = -1
                para = note_para or para
            st = stack.pop() if stack else st
            group_depth -= 1
            i += 1
            continue
        if c == '\\':
            start = i
            m = _RTF_CONTROL.match(src, i, min(n, i + 40))
            if not m:
                i += 1
                continue
            i += len(m.group(0))
            if m.group(3):
                if not st['skip']:
                    byte_buf.append(int(m.group(3), 16))
                continue
            if m.group(4):
                sym = m.group(4)
                if sym == '*':
                    st['star'] = True
                    continue
                if st['skip']:
                    continue
                flush_bytes()
                if sym == '~':
                    add_text('\u00a0')
                elif sym == '_':
                    add_text('\u2011')
                elif sym == '-':
                    pass  # soft hyphen
                elif sym in ('{', '}', '\\'):
                    add_text(sym)
                elif sym in ('\n', '\r'):
                    end_para()
                continue
            word = m.group(1)
            arg = None if m.group(2) is None else int(m.group(2))
            if word in RTF_SKIP or (st.get('star') and word not in ('footnote', 'shppict', 'pict')):
                st['skip'] = True
                st['star'] = False
                continue
            st['star'] = False
            if word == 'pict':
                if not st['skip']:
                    pict = {'hex': '', 'depth': group_depth}
                    st['inPict'] = True
                continue
            if st.get('inPict'):
                if word == 'bin':
                    # a negative length would step back and read the same words for ever
                    i += max(0, arg or 0)
                continue
            if st['skip']:
                continue
            flush_bytes()
            if word == 'footnote':
                note_runs = []
                note_depth = group_depth
                note_para = para
                continue
            if word == 'chftn':
                if note_runs is None:
                    refs += 1
                    runs.append({'ref': refs})
                continue
            if word == 'u':
                cp = arg if arg is not None else 0
                add_text(chr(cp % 65536))
                skip = st['uc']
                while skip > 0 and i < n:
                    if src[i] == '\\' and src[i + 1:i + 2] == "'":
                        i += 4
                    elif src[i] in ('\\', '{', '}'):
                        break
                    else:
                        i += 1
                    skip -= 1
                continue
            if word == 'uc':
                st['uc'] = arg or 0
                continue
            if word in ('par', 'sect'):
                end_para()
                continue
            if word == 'pard':
                if note_runs is None:
                    para = _new_para()
                continue
            if word == 'plain':
                st['b'] = st['i'] = st['u'] = st['sup'] = st['sub'] = False
                continue
            if word == 'b':
                st['b'] = arg != 0
                continue
            if word == 'i':
                st['i'] = arg != 0
                continue
            if word == 'ul':
                st['u'] = arg != 0
                continue
            if word == 'ulnone':
                st['u'] = False
                continue
            if word == 'super':
                st['sup'] = True
                continue
            if word == 'sub':
                st['sub'] = True
                continue
            if word == 'nosupersub':
                st['sup'] = st['sub'] = False
                continue
            if word == 's':
                para['style'] = arg
                if arg in heading_styles:
                    para['level'] = heading_styles[arg]
                continue
            if word == 'outlinelevel':
                para['level'] = (arg or 0) + 1
                continue
            if word == 'qc':
                para['centre'] = True
                continue
            if word in ('ls', 'ilvl'):
                para['list'] = para['list'] or 'ul'
                continue
            if word == 'intbl':
                para['intbl'] = True
                continue
            if word == 'cell':
                end_para()
                if not row:
                    row = []
                row.append(cell)
                cell = []
                continue
            if word == 'row':
                if not table_entry or (paras[-1] if paras else None) is not table_entry:
                    table = el('table')
                    table_entry = {'table': table}
                    paras.append(table_entry)
                tds = []
                for cl in row or []:
                    inner = []
                    for k, p in enumerate(cl):
                        inner.extend(([el('br')] if k else []) + p)
                    tds.append(el('td', {}, inner))
                table.c.append(el('tr', {}, tds))
                row = None
                continue
            if word == 'page':
                end_para()
                continue
            if word in RTF_SYMBOLS:
                add_text(RTF_SYMBOLS[word])
            continue
        if c in ('\r', '\n'):
            i += 1
            continue
        if pict and not st['skip']:
            k = i
            while k < n and _HEX_OR_SPACE.match(src[k]):
                k += 1
            pict['hex'] += src[i:k]
            i = max(k, i + 1)
            continue
        if st['skip']:
            i += 1
            continue
        # plain text up to the next control character
        m = _PLAIN_STOP.search(src, i)
        k = m.start() if m else n
        byte_buf.extend(ord(ch) & 255 for ch in src[i:k])
        i = k
    end_para()

    def info_text(s):
        s = re.sub(r"\\'([0-9a-fA-F]{2})", lambda mm: chr(int(mm.group(1), 16)), s)
        s = replace(r'\\[a-z]+-?\d* ?', s, '', 'gi')
        return squash(decode_as(bytes(ord(ch) & 255 for ch in s), codepage))
    if ti:
        title = info_text(ti.group(1))
    if au:
        author = info_text(au.group(1))
    # blocks, lists and chapters
    blocks = []
    lst = None
    for p in paras:
        if p.get('table'):
            lst = None
            blocks.append(p['table'])
            continue
        if p['list']:
            first = p['nodes'][0] if p['nodes'] else None
            if first and first.t == 3:
                first.v = replace(r'^[\u2022\u00b7*\-]\s*', first.v, '')
            if not lst:
                lst = el('ul')
                blocks.append(lst)
            lst.c.append(el('li', {}, p['nodes']))
            continue
        lst = None
        if p['level'] is not None and p['level'] == 0:
            if not title:
                title = squash(nodes_text(p['nodes']))
            continue
        if p['level']:
            blocks.append(el(_heading_name(p['level']), {}, p['nodes']))
        else:
            blocks.append(el('p', {'class': 'centred'} if p['centre'] else {}, p['nodes']))
    if notes:
        blocks.append(el('h2', {}, [tx('Notes')]))
        for k, nd in enumerate(notes):
            blocks.append(el('aside', {'epub:type': 'footnote', 'id': 'rtfnote%d' % (k + 1), 'class': 'footnote'},
                             [el('p', {}, [el('a', {'href': '#rtfnote%d-ref' % (k + 1), 'class': 'noteback'}, [tx(str(k + 1))]), tx(' ')] + nd)]))
        add_issue(book, 'rtf-notes', 'note', '%s gathered at the end' % plural(len(notes), 'footnote'),
                  'Rich Text keeps footnotes inside the text; they are collected under Notes at the end.')
    levels = [int(b.n[1]) for b in blocks if test(r'^h[1-6]$', b.n)]
    top = min(levels) if levels else 0
    chapters = []
    cur = None
    for b in blocks:
        if top and b.n == 'h%d' % top:
            if cur and has_content(cur.nodes):
                chapters.append(cur)
            cur = make_chapter(squash(text_of(b)), [b])
            continue
        if not cur:
            cur = make_chapter('', [])
        cur.nodes.append(b)
    if cur and has_content(cur.nodes):
        chapters.append(cur)
    book.chapters = chapters
    if title:
        suggest(book, 'title', title, 'the document details')
    if author and not test(PLACEHOLDER_PEOPLE, author, 'i'):
        suggest(book, 'authors', author, 'the document details')
    if codepage != 'windows-1252':
        add_issue(book, 'rtf-codepage', 'note', 'Read in the %s character set' % codepage.replace('windows-', 'Windows-', 1),
                  'The file says which character set its accented letters use, and they are read that way.')
    if book.resources:
        add_issue(book, 'rtf-pictures', 'note', '%s kept' % plural(len(book.resources), 'picture'), 'Pictures stored inside the Rich Text file are carried over.')
    if not top:
        add_issue(book, 'docx-no-headings', 'shows', 'No headings in the document', 'Without headings the whole document is one chapter. Give '
                  'chapter titles a Heading style in your word processor and save it again to get chapters and contents.', fixed=False)
    finish_plain(book, True)
    return book
