"""Word documents (.docx): what they hide, finding, cleaning and redacting.

An exact port of the zip and XML parts of the app's app/src/model-files.js
and of the whole of app/src/model-docx.js. A Word file is a zip of XML
parts; each part is kept as a list of tags and text so that nothing but the
redacted words and the cleaned extras changes, and given the same input and
rules every part comes out byte for byte the same as the app makes it.

All text here is in UTF-16 units (see js.to_units), as in the app, so that
positions and keys agree even for documents with emoji in them.
"""

import functools
import struct
import urllib.parse
import zlib

from . import js
from .finders import KIND_BY_ID, find_all
from .js import all_matches, from_utf8, trim, utf8

_rx = functools.lru_cache(maxsize=512)(js.jsre)


class DocxError(Exception):
    """A Word file that cannot be opened, with the reason in plain English."""


# ------------------------------------------------------------ zip

def _u16(b, o):
    return int.from_bytes(b[o:o + 2].ljust(2, b'\0'), 'little') if o >= 0 else 0


def _u32(b, o):
    return int.from_bytes(b[o:o + 4].ljust(4, b'\0'), 'little') if o >= 0 else 0


class Rescued(list):
    """The parts read from a zip that was cut short."""
    rescued = True


def _inflate(raw):
    d = zlib.decompressobj(-15)
    body = d.decompress(raw) + d.flush()
    if not d.eof:
        raise zlib.error('incomplete')
    return body


def unzip_rescue(data):
    """When a zip's table of contents is missing (the file was cut short),
    read the parts one after another from the start and keep every complete
    one. Returns a Rescued list."""
    b, p, entries = data, 0, Rescued()
    while p + 30 <= len(b) and _u32(b, p) == 0x04034b50:
        flags, method, csize = _u16(b, p + 6), _u16(b, p + 8), _u32(b, p + 18)
        nlen, elen = _u16(b, p + 26), _u16(b, p + 28)
        name = from_utf8(b[p + 30:p + 30 + nlen])
        start = p + 30 + nlen + elen
        if flags & 1:
            raise DocxError('This document is password-protected. Open it, remove the password and save a copy.')
        if flags & 8 or start + csize > len(b):
            break
        raw = bytes(b[start:start + csize])
        try:
            entries.append({'name': name, 'data': raw if method == 0 else _inflate(raw)})
        except zlib.error:
            break
        p = start + csize
    if not entries:
        raise DocxError('The file is not a complete zip and nothing in it could be rescued.')
    return entries


def unzip(data):
    """The parts of a zip as [{'name', 'data'}], in the order of its table
    of contents, or rescued from the start when the table is missing. Raises
    DocxError with the app's wording when it cannot."""
    b = data
    eocd = -1
    for i in range(len(b) - 22, max(0, len(b) - 65557) - 1, -1):
        if _u32(b, i) == 0x06054b50:
            eocd = i
            break
    if eocd < 0:
        if _u32(b, 0) == 0x04034b50:
            return unzip_rescue(b)
        raise DocxError('The file is not a complete zip: its table of contents is missing (it may be cut short).')
    count, p = _u16(b, eocd + 10), _u32(b, eocd + 16)
    if p == 0xffffffff or count == 0xffff:
        raise DocxError('This file uses the large zip format, which is not supported.')
    entries = []
    for _ in range(count):
        if _u32(b, p) != 0x02014b50:
            raise DocxError('The zip table of contents is damaged.')
        flags, method, csize = _u16(b, p + 8), _u16(b, p + 10), _u32(b, p + 20)
        nlen, elen, clen, local = _u16(b, p + 28), _u16(b, p + 30), _u16(b, p + 32), _u32(b, p + 42)
        name = from_utf8(b[p + 46:p + 46 + nlen])
        p += 46 + nlen + elen + clen
        if flags & 1:
            raise DocxError('This document is password-protected. Open it, remove the password (File, Info, Protect Document) and save a copy.')
        if _u32(b, local) != 0x04034b50:
            raise DocxError('A part of the zip ("%s") is damaged.' % name)
        start = local + 30 + _u16(b, local + 26) + _u16(b, local + 28)
        raw = b[start:start + csize]
        if len(raw) < csize:
            raise DocxError('The file is cut short: "%s" is incomplete.' % name)
        if method == 0:
            body = bytes(raw)
        elif method == 8:
            try:
                body = _inflate(raw)
            except zlib.error:
                raise DocxError('A part of the zip ("%s") is damaged.' % name) from None
        else:
            raise DocxError('"%s" uses a compression this tool cannot unpack.' % name)
        entries.append({'name': name, 'data': body})
    return entries


_DOS_DATE = (2026 - 1980) << 9 | 1 << 5 | 1


def zip_entries(entries):
    """Write a zip the way the app does: fixed date, UTF-8 names, each part
    deflated when that makes it smaller (and stored when 'store' is set)."""
    parts, central, offset = [], [], 0
    for e in entries:
        name = utf8(e['name'])
        data = e['data'] if isinstance(e['data'], (bytes, bytearray)) else utf8(js.string(e['data']))
        crc = zlib.crc32(data)
        method, body = 0, data
        if not e.get('store') and len(data) > 64:
            c = zlib.compressobj(-1, zlib.DEFLATED, -15)
            d = c.compress(data) + c.flush()
            if len(d) < len(data):
                method, body = 8, d
        lh = struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0x0800, method, 0, _DOS_DATE, crc, len(body), len(data), len(name), 0) + name
        ch = struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 20, 20, 0x0800, method, 0, _DOS_DATE, crc, len(body), len(data),
                         len(name), 0, 0, 0, 0, 0, offset) + name
        parts += [lh, body]
        central.append(ch)
        offset += len(lh) + len(body)
    cdir = b''.join(central)
    end = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(entries), len(entries), len(cdir), offset, 0)
    return b''.join(parts) + cdir + end


# ------------------------------------------------------------ XML as a list of tags and text

_TOKEN = _rx(r'<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>|<[^>]+>|[^<]+')
_TAG_NAME = _rx(r'^<\/?([^\s/>]+)')


def xml_tokens(xml):
    toks = []
    for m in all_matches(_TOKEN, xml):
        t = m.group(0)
        if t[0] == '<' and t[1:2] not in ('!', '?'):
            nm = _TAG_NAME.search(t)
            toks.append({'t': t, 'tag': nm.group(1) if nm else '', 'close': t[1:2] == '/', 'self': t.endswith('/>')})
        else:
            toks.append({'t': t, 'text': True})
    return toks


def xml_join(toks):
    return ''.join(x['t'] for x in toks)


_ENTITY = _rx(r'&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos);', 'gi')
_NAMED = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'"}


def decode_xml(s):
    def one(m):
        e = m.group(1)
        if e[0] == '#':
            return js.to_units(chr(int(e[2:], 16) if e[1] in 'xX' else int(e[1:])))
        return _NAMED[e.lower()]
    return _ENTITY.sub(one, s)


def encode_xml(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def encode_attr(s):
    return encode_xml(s).replace('"', '&quot;')


def _attr_rx(name):
    return _rx(r'(\s' + name.replace(':', '\\:').replace('.', '\\.') + r'=")([^"]*)(")')


def attr(tag, name):
    m = _attr_rx(name).search(tag)
    return decode_xml(m.group(2)) if m else None


def set_attr(tag, name, value):
    return _attr_rx(name).sub(lambda m: m.group(1) + encode_attr(value) + m.group(3), tag, count=1)


def element_end(toks, i):
    """The end of the element opened at token i (nested tags of the same name matched)."""
    if toks[i].get('self'):
        return i
    name, depth = toks[i]['tag'], 0
    for k in range(i, len(toks)):
        x = toks[k]
        if x.get('text') or x['tag'] != name or x['self']:
            continue
        if x['close']:
            depth -= 1
            if depth == 0:
                return k
        else:
            depth += 1
    return len(toks) - 1


def drop_elements(toks, test):
    """Remove whole elements (with everything inside) whose tag matches."""
    out, removed, i = [], 0, 0
    while i < len(toks):
        x = toks[i]
        if not x.get('text') and not x['close'] and test(x['tag'], x):
            i = element_end(toks, i) + 1
            removed += 1
            continue
        out.append(x)
        i += 1
    return out, removed


def unwrap_elements(toks, test):
    """Remove only the opening and closing tags, keeping what is inside."""
    out, n = [], 0
    for x in toks:
        if not x.get('text') and test(x['tag'], x):
            if not x['close']:
                n += 1
            continue
        out.append(x)
    return out, n


# ------------------------------------------------------------ Word

PARA_TAGS = ('w:p', 'a:p')
TEXT_TAGS = {'w:t': 't', 'a:t': 't', 'w:delText': 'del', 'w:instrText': 'instr', 'c:v': 't'}
BODY_PART = _rx(r'^word\/(document|header\d*|footer\d*|footnotes|endnotes|comments|glossary\/document)\.xml$')
CHART_PART = _rx(r'^word\/(charts\/chart\d*|diagrams\/data\d*)\.xml$')
PROP_PARTS = ('docProps/core.xml', 'docProps/app.xml', 'docProps/custom.xml')


def _is_on(tag):
    v = attr(tag, 'w:val')
    return v is None or not _rx('^(0|false|off|none)$', 'i').search(v)


def docx_paragraphs(toks):
    """The paragraphs of one XML part, remembering for every piece of text
    which tag it came from and whether it is deleted, hidden, blacked out or
    white."""
    paras, stack = [], []
    run, in_ppr, in_rpr, del_depth, text_kind = {}, 0, 0, 0, None
    for i, x in enumerate(toks):
        if x.get('text'):
            if not text_kind:
                continue
            seg = {'tok': i, 'text': decode_xml(x['t']), 'kind': text_kind, 'del': del_depth > 0 or text_kind == 'del',
                   'hidden': bool(run.get('hidden')), 'black': bool(run.get('black')), 'white': bool(run.get('white'))}
            if stack:
                stack[-1]['segs'].append(seg)
            else:
                paras.append({'segs': [seg], 'solo': True})
            continue
        tag, close, self_ = x['tag'], x['close'], x['self']
        if tag in PARA_TAGS:
            if self_:
                continue
            if close:
                if stack:
                    paras.append(stack.pop())
            else:
                stack.append({'segs': []})
            continue
        if tag == 'w:r' and not close and not self_:
            run = {}
            continue
        if tag == 'w:pPr' and not self_:
            in_ppr += -1 if close else 1
            continue
        if tag == 'w:rPr' and not self_ and not in_ppr:
            in_rpr += -1 if close else 1
            continue
        if in_rpr > 0 and not in_ppr and not close:
            if tag in ('w:vanish', 'w:specVanish'):
                if _is_on(x['t']):
                    run['hidden'] = True
            elif tag == 'w:highlight':
                if _rx('^(black|darkGray|darkBlue)$', 'i').search(attr(x['t'], 'w:val') or ''):
                    run['black'] = True
            elif tag == 'w:shd':
                if _rx('^(000000|0d0d0d|1a1a1a|black|202020|262626)$').search((attr(x['t'], 'w:fill') or '').lower()):
                    run['black'] = True
            elif tag == 'w:color':
                if _rx('^(ffffff|fefefe|fdfdfd)$', 'i').search(attr(x['t'], 'w:val') or ''):
                    run['white'] = True
        if tag in ('w:del', 'w:moveFrom') and not self_:
            del_depth += -1 if close else 1
            continue
        if tag in TEXT_TAGS:
            if not self_:
                text_kind = None if close else TEXT_TAGS[tag]
            continue
        if not close and not in_ppr and stack:
            if tag == 'w:tab':
                stack[-1]['segs'].append({'tok': -1, 'text': '\t', 'kind': 'brk'})
            elif tag in ('w:br', 'w:cr'):
                stack[-1]['segs'].append({'tok': -1, 'text': '\n', 'kind': 'brk'})
    while stack:
        paras.append(stack.pop())
    return paras


def para_string(para, drop_deleted=False, drop_hidden=False):
    """The string a paragraph will read as once cleaning is done, with a map
    from each character back to the piece of text it came from."""
    text, cmap = [], []
    for si, s in enumerate(para['segs']):
        if s['kind'] == 'instr':
            continue
        if s['kind'] != 'brk' and ((drop_deleted and s['del']) or (drop_hidden and s['hidden'])):
            continue
        for k, ch in enumerate(s['text']):
            text.append(ch)
            cmap.append(None if s['kind'] == 'brk' else (si, k))
    return {'text': ''.join(text), 'map': cmap}


def block_for(find, rules):
    if rules and js.truthy((rules.get('style') or {}).get('label')):
        return '[' + ((KIND_BY_ID.get(find['kind']) or {}).get('short') or 'removed') + ']'
    return '\u2588' * 6


def merge_finds(finds):
    out = []
    for f in sorted(finds, key=lambda f: f['start']):
        if out and f['start'] <= out[-1]['end']:
            out[-1]['end'] = max(out[-1]['end'], f['end'])
            out[-1]['parts'].append(f)
        else:
            out.append({'start': f['start'], 'end': f['end'], 'kind': f['kind'], 'parts': [f]})
    return out


def apply_to_paragraph(toks, para, ps, finds, rules):
    """Replace each found stretch of a paragraph with one block, removing the
    characters from every run it spans (Word often splits a word across runs)."""
    edits = {}
    for f in merge_finds(finds):
        hits = [ps['map'][c] for c in range(f['start'], f['end']) if ps['map'][c]]
        if not hits:
            continue
        first_seg, by_seg = hits[0][0], {}
        for si, k in hits:
            by_seg.setdefault(si, []).append(k)
        for si, ks in by_seg.items():
            edits.setdefault(si, []).append({'from': min(ks), 'to': max(ks) + 1, 'insert': block_for(f, rules) if si == first_seg else ''})
    for si, changes in edits.items():
        seg = para['segs'][si]
        t = seg['text']
        for e in sorted(changes, key=lambda e: -e['from']):
            t = t[:e['from']] + e['insert'] + t[e['to']:]
        seg['text'] = t
        toks[seg['tok']] = {'t': encode_xml(t), 'text': True}
        opening = toks[seg['tok'] - 1] if seg['tok'] > 0 else None
        if opening and not opening.get('text') and opening['tag'] == 'w:t' and 'xml:space=' not in opening['t']:
            toks[seg['tok'] - 1] = dict(opening, t='<w:t xml:space="preserve"' + opening['t'][4:] if opening['t'].startswith('<w:t') else opening['t'])
    return len(edits)


CHANGE_DROP = _rx(r'^w:(del|moveFrom|rPrChange|pPrChange|sectPrChange|tblPrChange|tblGridChange|trPrChange|tcPrChange|numberingChange|'
                  r'moveFromRangeStart|moveFromRangeEnd|moveToRangeStart|moveToRangeEnd|customXmlDelRangeStart|customXmlDelRangeEnd|'
                  r'customXmlInsRangeStart|customXmlInsRangeEnd)$')


def accept_changes(toks):
    toks, removed = drop_elements(toks, lambda tag, x: bool(CHANGE_DROP.search(tag)))
    toks, kept = unwrap_elements(toks, lambda tag, x: tag in ('w:ins', 'w:moveTo'))
    return toks, removed, kept


def drop_comment_marks(toks):
    return drop_elements(toks, lambda tag, x: bool(_rx('^w:(commentRangeStart|commentRangeEnd|commentReference)$').search(tag)) or tag == 'w15:commentEx')


def drop_hidden_runs(toks):
    out, removed, i = [], 0, 0
    while i < len(toks):
        x = toks[i]
        if not x.get('text') and x['tag'] == 'w:r' and not x['close'] and not x['self']:
            end = element_end(toks, i)
            hidden = in_pr = False
            for k in range(i + 1, end):
                y = toks[k]
                if y.get('text'):
                    continue
                if y['tag'] == 'w:rPr':
                    if not y['self']:
                        in_pr = not y['close']
                    continue
                if in_pr and y['tag'] in ('w:vanish', 'w:specVanish') and _is_on(y['t']):
                    hidden = True
                    break
            if hidden:
                removed += 1
                i = end + 1
                continue
        out.append(x)
        i += 1
    return out, removed


def strip_rsids(xml):
    return _rx(r'\sw:rsid\w*="[^"]*"').sub('', xml)


def root_only(xml):
    """The part emptied: its prolog and an empty root element."""
    toks = xml_tokens(xml)
    first = next((i for i, x in enumerate(toks) if not x.get('text') and not x['close'] and x['tag'] and not x['t'].startswith('<?')), -1)
    if first < 0 or toks[first]['self']:
        return xml
    return xml_join(toks[:first]) + toks[first]['t'] + '</' + toks[first]['tag'] + '>'


def text_nodes(xml):
    toks = xml_tokens(xml)
    return [decode_xml(x['t']) for i, x in enumerate(toks)
            if x.get('text') and i > 0 and not toks[i - 1].get('text') and not toks[i - 1]['close'] and trim(x['t'])]


def prop_values(xml):
    out = {}
    toks = xml_tokens(xml)
    for i, x in enumerate(toks):
        if x.get('text') and i > 0:
            o = toks[i - 1]
            if not o.get('text') and not o['close'] and trim(x['t']):
                out[_rx(r'^\w+:').sub('', o['tag'], count=1)] = trim(decode_xml(x['t']))
    return out


def part_text(entry):
    return from_utf8(entry['data'])


def _plural(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else 's')


def docx_inventory(entries):
    """Everything a Word document carries besides its visible words.
    Returns {'items', 'props'}."""
    m = {e['name']: e for e in entries}
    items = []

    def add(id_, label, detail, risk, samples=None, count=None):
        items.append({'id': id_, 'label': label, 'detail': detail, 'risk': risk,
                      'samples': [s for s in samples or [] if js.truthy(s)][:6], 'count': 1 if count is None else count})

    authors, commenters = {}, {}
    ins = dele = comments = 0
    del_text, comment_text, hidden, black, white, alt, links = [], [], [], [], [], [], []
    for e in entries:
        if not BODY_PART.search(e['name']) and not CHART_PART.search(e['name']):
            continue
        toks = xml_tokens(part_text(e))
        for x in toks:
            if x.get('text') or x['close']:
                continue
            if x['tag'] in ('w:ins', 'w:del') and not x['self']:
                if x['tag'] == 'w:ins':
                    ins += 1
                else:
                    dele += 1
                a = attr(x['t'], 'w:author')
                if a:
                    authors[a] = True
            if x['tag'] in ('wp:docPr', 'pic:cNvPr'):
                d = attr(x['t'], 'descr') or attr(x['t'], 'title')
                if d:
                    alt.append(d)
        if _rx(r'comments\.xml$').search(e['name']):
            for x in toks:
                if not x.get('text') and not x['close'] and x['tag'] == 'w:comment':
                    comments += 1
                    a = attr(x['t'], 'w:author')
                    if a:
                        commenters[a] = True
            comment_text += [t for t in (''.join(s['text'] for s in p['segs'] if s['kind'] == 't') for p in docx_paragraphs(toks)) if t]
            continue
        for p in docx_paragraphs(toks):
            segs = p['segs']
            d = ''.join(s['text'] for s in segs if s.get('del') and s['kind'] != 'brk')
            if trim(d):
                del_text.append(trim(d))
            h = ''.join(s['text'] for s in segs if s.get('hidden') and not s.get('del') and s['kind'] == 't')
            if trim(h):
                hidden.append(trim(h))
            b = ''.join(s['text'] for s in segs if s.get('black') and not s.get('del') and not s.get('hidden') and s['kind'] == 't')
            if _rx(r'^\[[^\]]*\]$').sub('', _rx(r'[\u2588\s]+').sub('', b), count=1):
                black.append(trim(b))
            w = ''.join(s['text'] for s in segs if s.get('white') and not s.get('black') and not s.get('del') and s['kind'] == 't')
            if trim(w):
                white.append(trim(w))
    rels = _rx(r'^word\/_rels\/.*\.rels$')
    for e in entries:
        if not rels.search(e['name']):
            continue
        for x in xml_tokens(part_text(e)):
            if (not x.get('text') and x['tag'] == 'Relationship' and _rx('External').search(attr(x['t'], 'TargetMode') or '')
                    and _rx('hyperlink').search(attr(x['t'], 'Type') or '') and attr(x['t'], 'Target') != '#'):
                links.append(attr(x['t'], 'Target'))
    if black:
        add('blackbox', 'Words blacked out with highlighting', 'Someone coloured these words black to hide them. The words are still in the file: anyone can copy them or change the colour back.', 'high', black, len(black))
    if dele or ins:
        who = (', by ' + ', '.join(authors)) if authors else ''
        detail = (_plural(dele, 'deletion') if dele else '') + (' and ' if dele and ins else '') + (_plural(ins, 'insertion') if ins else '') + who
        add('changes', 'Tracked changes', detail + '. Deleted words are still in the file and show again with one click.', 'high' if del_text else 'medium', del_text, dele + ins)
    if comments:
        add('comments', 'Comments', _plural(comments, 'comment') + (', by ' + ', '.join(commenters) if commenters else '') + '.', 'high', comment_text, comments)
    if hidden:
        add('hidden', 'Hidden text', 'Text formatted as hidden. Word does not show or print it, but it is in the file.', 'high', hidden, len(hidden))
    if white:
        add('white', 'White text', 'Text coloured white, invisible on a white page but still in the file.', 'medium', white, len(white))
    core, app, custom = m.get('docProps/core.xml'), m.get('docProps/app.xml'), m.get('docProps/custom.xml')
    props = dict(prop_values(part_text(core)) if core else {})
    props.update(prop_values(part_text(app)) if app else {})
    labels = {'creator': 'Author', 'lastModifiedBy': 'Last saved by', 'Company': 'Company', 'Manager': 'Manager', 'title': 'Title',
              'subject': 'Subject', 'keywords': 'Keywords', 'description': 'Comments field', 'category': 'Category', 'lastPrinted': 'Last printed'}
    who = [labels[k] + ': ' + props[k] for k in labels if props.get(k)]
    if who:
        add('metadata', 'Document properties', 'Names and notes saved in File, Info, not on the page.',
            'medium' if _rx('creator|lastModifiedBy|Company').search(' '.join(props)) else 'low', who, len(who))
    if props.get('Template') and not _rx(r'^Normal\.dot', 'i').search(props['Template']):
        add('template', 'Template name', 'The template this was made from: ' + props['Template'] + '.', 'low', [props['Template']])
    if custom:
        v = text_nodes(part_text(custom))
        if v:
            add('custom', 'Custom properties', 'Extra fields saved by another program or a company template.', 'medium', v, len(v))
    settings = m.get('word/settings.xml')
    if settings:
        sx = part_text(settings)
        rs = sum(1 for _ in all_matches(_rx(r'<w:rsid\b'), sx))
        if rs:
            add('rsids', 'Editing session codes', '%d codes that record each editing session. They can link this file to others edited in the same sessions.' % rs, 'low', [], rs)
        if _rx(r'<w:docVar\b').search(sx):
            add('docvars', 'Document variables', 'Values stored by macros or add-ins.', 'medium', [g.group(0)[8:-1] for g in all_matches(_rx(r'w:name="[^"]*"'), sx)])
        srels = m.get('word/_rels/settings.xml.rels')
        if srels and 'attachedTemplate' in part_text(srels):
            t = _rx(r'Target="([^"]*)"').search(part_text(srels))
            where = decode_xml(t.group(1)) if t else ''
            add('templatepath', 'Template location', 'Where the template was on the computer that made this, often including a user name: ' + where, 'medium', [where] if t else [])
    people = m.get('word/people.xml')
    if people:
        ps = [decode_xml(g.group(0)[12:-1]) for g in all_matches(_rx(r'w15:author="[^"]*"'), part_text(people))]
        if ps:
            add('people', 'List of authors', 'Everyone who made tracked changes or comments.', 'medium', ps, len(ps))
    thumb = next((e for e in entries if _rx(r'^docProps\/thumbnail\.', 'i').search(e['name'])), None)
    if thumb:
        add('thumbnail', 'Preview picture', 'A small picture of the first page as it was when last saved. It can show words you have since removed.', 'medium', [thumb['name']])
    emb = [e['name'][len('word/embeddings/'):] for e in entries if e['name'].startswith('word/embeddings/')]
    if emb:
        add('embedded', 'Files inside the document', 'Spreadsheets or other files embedded in it (often behind a chart). They can hold far more than the chart shows. Nothing underneath cannot clean these: in Word, paste the chart as a picture instead.', 'high', emb, len(emb))
    if links:
        add('links', 'Link addresses', 'Where links go. The address can contain names or email addresses even when the link text does not.', 'low', links, len(links))
    if alt:
        add('alttext', 'Picture descriptions', 'Alternative text saved with pictures.', 'low', alt, len(alt))
    media = [e['name'][len('word/media/'):] for e in entries if e['name'].startswith('word/media/')]
    if media:
        add('pictures', 'Pictures', _plural(len(media), 'picture') + '. Words inside pictures cannot be found or removed here; cut the picture or redact it separately.', 'low', media, len(media))
    return {'items': items, 'props': props}


def _extras(rules):
    return (rules or {}).get('extras') or {}


def docx_prepared(entries, rules):
    """Clean each body part the way sealing will (accept changes, drop
    comment marks and hidden text, as chosen) and read its paragraphs.
    Finding, reading and sealing all use this, so a find's place is the
    same in all three."""
    ex = _extras(rules)
    on = lambda k: js.truthy(ex.get(k))  # noqa: E731
    parts = []
    for e in entries:
        if not BODY_PART.search(e['name']) and not CHART_PART.search(e['name']):
            continue
        if _rx(r'comments\.xml$').search(e['name']) and on('comments'):
            continue
        toks = xml_tokens(part_text(e))
        counts = {'changes': 0, 'hidden': 0}
        if on('changes'):
            toks, removed, kept = accept_changes(toks)
            counts['changes'] = removed + kept
        if on('comments'):
            toks = drop_comment_marks(toks)[0]
        if on('hidden'):
            toks, counts['hidden'] = drop_hidden_runs(toks)
        paras = [{'p': p, 'ps': para_string(p, on('changes'), on('hidden'))} for p in docx_paragraphs(toks)]
        if _rx(r'document\.xml$').search(e['name']):
            label = 'Body'
        else:
            label = _rx(r'(\d+)$').sub(r' \1', _rx(r'\.xml$').sub('', _rx(r'^word\/').sub('', e['name'], count=1), count=1), count=1)
            label = label[:1].upper() + label[1:]
        parts.append({'name': e['name'], 'label': label, 'toks': toks, 'paras': paras, 'counts': counts})
    parts.sort(key=lambda p: 0 if p['label'] == 'Body' else 1)
    return parts


def docx_para_finds(p, ps, find_opts):
    """Finds in one paragraph: the finders' results plus any words someone
    tried to hide by colouring them black."""
    finds = find_all(ps['text'], find_opts)
    s = -1
    for c in range(len(ps['text']) + 1):
        mp = ps['map'][c] if c < len(ps['text']) else None
        black = bool(mp and p['segs'][mp[0]].get('black'))
        if black and s < 0:
            s = c
        if not black and s >= 0:
            t = ps['text'][s:c]
            if trim(t):
                finds.append({'kind': 'covered', 'start': s, 'end': c, 'text': t, 'why': 'Blacked out with highlighting, but the words were still there'})
            s = -1
    return finds


def docx_find_list(entries, rules, find_opts):
    out = []
    for part in docx_prepared(entries, rules):
        for pi, x in enumerate(part['paras']):
            for f in docx_para_finds(x['p'], x['ps'], find_opts):
                out.append(dict(f, part=part['name'], partLabel=part['label'], para=pi,
                                key='%s|%d|%d|%d' % (part['name'], pi, f['start'], f['end'])))
    return out


def docx_read_parts(entries, rules):
    return [{'name': p['name'], 'label': p['label'], 'paras': [x['ps']['text'] for x in p['paras']]} for p in docx_prepared(entries, rules)]


def _find_in_attr(value, opts):
    return len(find_all(value, opts)) > 0


def decode_uri_component_safe(s):
    """decodeURIComponent, or the text unchanged when it is not valid."""
    if _rx('%(?![0-9A-Fa-f]{2})').search(s):
        return s
    try:
        return js.to_units(urllib.parse.unquote_to_bytes(js.from_units(s)).decode('utf-8'))
    except (UnicodeError, ValueError):
        return s


def docx_redact(entries, rules, find_opts, skip=None):
    """Make the cleaned and redacted document. ``find_opts`` is what find_all
    takes; ``skip`` holds finds the person unticked, keyed
    "part|paragraph|start|end". Returns {'entries', 'log', 'counts'}."""
    ex = _extras(rules)
    on = lambda k: js.truthy(ex.get(k))  # noqa: E731
    log, out = [], []
    counts = {'changes': 0, 'comments': 0, 'hidden': 0, 'properties': 0, 'links': 0, 'removedParts': []}
    remove_thumb = None
    prepared = {p['name']: p for p in docx_prepared(entries, rules)}
    for p in prepared.values():
        counts['changes'] += p['counts']['changes']
        counts['hidden'] += p['counts']['hidden']
    for e in entries:
        name, data = e['name'], e['data']
        is_comments = _rx(r'^word\/comments(Extended|Ids|Extensible)?\.xml$').search(name)
        if _rx(r'^docProps\/thumbnail\.', 'i').search(name) and on('metadata'):
            remove_thumb = name
            counts['removedParts'].append(name)
            continue
        if is_comments and on('comments'):
            out.append({'name': name, 'data': utf8(root_only(part_text(e)))})
            counts['comments'] += 1
            continue
        if name == 'word/people.xml' and (on('comments') or on('changes')):
            out.append({'name': name, 'data': utf8(root_only(part_text(e)))})
            continue
        if BODY_PART.search(name) or CHART_PART.search(name):
            part = prepared.get(name)
            if not part:
                out.append({'name': name, 'data': data})
                continue
            toks = part['toks']
            for pi, x in enumerate(part['paras']):
                p, ps = x['p'], x['ps']
                finds = [f for f in docx_para_finds(p, ps, find_opts) if not (skip and '%s|%d|%d|%d' % (name, pi, f['start'], f['end']) in skip)]
                if finds:
                    apply_to_paragraph(toks, p, ps, finds, rules)
                    log += [{'where': '%s paragraph %d' % (part['label'], pi + 1), 'kind': f['kind'], 'why': f['why'], 'text': f['text']} for f in finds]
                for sg in p['segs']:
                    if sg['kind'] != 'instr':
                        continue
                    fi = find_all(sg['text'], find_opts)
                    if not fi:
                        continue
                    t = sg['text']
                    for f in sorted(fi, key=lambda f: -f['start']):
                        t = t[:f['start']] + '#' + t[f['end']:]
                    toks[sg['tok']] = {'t': encode_xml(t), 'text': True}
            toks = [_clean_attrs(x, find_opts) for x in toks]
            xml = xml_join(toks)
            if on('metadata'):
                xml = strip_rsids(xml)
            data = utf8(xml)
        elif _rx(r'^word\/_rels\/.*\.rels$').search(name):
            toks = xml_tokens(part_text(e))
            if name == 'word/_rels/settings.xml.rels' and on('metadata'):
                toks = drop_elements(toks, lambda tag, x: tag == 'Relationship' and 'attachedTemplate' in (attr(x['t'], 'Type') or ''))[0]
            new = []
            for x in toks:
                if not x.get('text') and x['tag'] == 'Relationship' and 'External' in (attr(x['t'], 'TargetMode') or ''):
                    tgt = attr(x['t'], 'Target') or ''
                    if on('links') and 'hyperlink' in (attr(x['t'], 'Type') or '') and tgt != '#':
                        # Taking links out: every web or mail address goes.
                        counts['links'] += 1
                        x = dict(x, t=set_attr(x['t'], 'Target', '#'))
                    elif _find_in_attr(decode_uri_component_safe(_rx('^mailto:', 'i').sub('', tgt, count=1)), find_opts):
                        counts['links'] += 1
                        log.append({'where': 'link address', 'kind': 'url', 'why': 'A link address held a detail being removed', 'text': tgt})
                        x = dict(x, t=set_attr(x['t'], 'Target', '#'))
                new.append(x)
            data = utf8(xml_join(new))
        elif name == 'word/settings.xml' and on('metadata'):
            toks = drop_elements(xml_tokens(part_text(e)), lambda tag, x: tag in ('w:rsids', 'w:attachedTemplate', 'w:docVars'))[0]
            data = utf8(strip_rsids(xml_join(toks)))
        elif name in PROP_PARTS:
            data = utf8(clean_props_part(part_text(e), ex, find_opts, rules))
            if on('metadata'):
                counts['properties'] += 1
        out.append({'name': name, 'data': data})
    if remove_thumb:
        for e in out:
            if e['name'] == '_rels/.rels':
                e['data'] = utf8(xml_join(drop_elements(xml_tokens(part_text(e)), lambda tag, x: tag == 'Relationship' and 'thumbnail' in (attr(x['t'], 'Type') or ''))[0]))
            if e['name'] == '[Content_Types].xml':
                e['data'] = utf8(xml_join(drop_elements(xml_tokens(part_text(e)), lambda tag, x: tag == 'Override' and (attr(x['t'], 'PartName') or '')[1:] == remove_thumb)[0]))
    return {'entries': out, 'log': log, 'counts': counts}


def _clean_attrs(x, find_opts):
    """Picture descriptions and comment authors that hold a detail being
    removed are replaced."""
    if x.get('text') or x['close'] or x['tag'] not in ('wp:docPr', 'pic:cNvPr', 'w:comment'):
        return x
    t = x['t']
    for a in ('descr', 'title', 'w:author', 'w:initials'):
        v = attr(t, a)
        if v and _find_in_attr(v, find_opts):
            t = set_attr(t, a, 'Picture' if a in ('descr', 'title') else '')
    return x if t == x['t'] else dict(x, t=t)


_BLANK_PROPS = _rx(r'^(dc:creator|cp:lastModifiedBy|dc:title|dc:subject|dc:description|cp:keywords|cp:category|cp:contentStatus|Company|Manager|HyperlinkBase)$')


def clean_props_part(xml, ex, find_opts, rules):
    """Document properties (docProps/core.xml, app.xml, custom.xml), shared by
    Word and Excel: names and notes blanked and the revision count, editing
    time and template name reset when asked, otherwise redacted like text."""
    if js.truthy(ex.get('metadata')):
        t2 = drop_elements(xml_tokens(xml), lambda tag, x: tag in ('cp:lastPrinted', 'property'))[0]

        def inside(i, test):
            if not t2[i].get('text') or i == 0:
                return False
            prev = t2[i - 1]
            return not prev.get('text') and not prev['close'] and test(prev['tag'])

        t2 = [{'t': '', 'text': True} if inside(i, lambda g: bool(_BLANK_PROPS.search(g))) else x for i, x in enumerate(t2)]
        for tag, value in (('cp:revision', '1'), ('TotalTime', '0'), ('Template', 'Normal.dotm')):
            t2 = [{'t': value, 'text': True} if inside(i, lambda g: g == tag) else x for i, x in enumerate(t2)]
        return xml_join(t2)
    out = []
    for x in xml_tokens(xml):
        if x.get('text'):
            v = decode_xml(x['t'])
            fi = find_all(v, find_opts)
            if fi:
                for f in sorted(fi, key=lambda f: -f['start']):
                    v = v[:f['start']] + block_for(f, rules) + v[f['end']:]
                x = {'t': encode_xml(v), 'text': True}
        out.append(x)
    return xml_join(out)


def docx_all_text(entries):
    """Every scrap of text a Word file holds, visible or not: used to prove
    that what was removed has gone and to check documents from someone else."""
    bits = []
    for e in entries:
        if not _rx(r'\.(xml|rels)$').search(e['name']):
            continue
        xml = part_text(e)
        bits += text_nodes(xml)
        for x in xml_tokens(xml):
            if x.get('text') or x['close']:
                continue
            for a in ('Target', 'descr', 'title', 'w:author', 'w:initials', 'w15:author', 'w:val'):
                v = attr(x['t'], a)
                if v and (a != 'w:val' or x['tag'] == 'w:docVar'):
                    bits.append(v)
    return '\n'.join(bits)
