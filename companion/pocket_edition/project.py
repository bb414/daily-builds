"""Edits recorded, so a saved pile opens again exactly as it was left, and an email to a Kindle as a draft (60-project.js)."""

import datetime as _dt
import json
import unicodedata
from urllib.parse import quote

from .api import apply_meta
from .book import author_sort, drop_chapter, merge_with_next, move_chapter, split_chapter, top_level
from .compat import WS_CHARS, rx, test
from .core import b64encode, decode_as, fnv, hex8, read_zip, utf8_encode, write_zip
from .markup import squash, tx
from .write import iso_now, safe_file_part


def _index(book, i):
    """True when i names one of the book's chapters (a saved pile from elsewhere may hold anything)."""
    return isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(book.chapters)


def edit_chapters(book, op):
    """One edit to the reading order or a chapter's name, recorded on the book so a saved pile can do it again."""
    ok = False
    do, i = op.get('do'), op.get('i')
    if do == 'move':
        by = op.get('by')
        ok = _index(book, i) and isinstance(by, int) and move_chapter(book, i, by)
    elif do == 'merge':
        ok = _index(book, i) and merge_with_next(book, i)
    elif do == 'split':
        ok = _index(book, i) and split_chapter(book, i)
    elif do == 'drop':
        ok = len(book.chapters) > 1 and _index(book, i) and bool(drop_chapter(book, i))
    elif do == 'rename':
        if _index(book, i):
            c = book.chapters[i]
            c.title = squash(op.get('title'))
            # the heading at the top of the chapter says the same as the contents
            first = next((n for n in top_level(c.nodes) if n.t == 1 or (n.t == 3 and n.v.strip(WS_CHARS))), None)
            if first is not None and first.t == 1 and test(r'^h[1-4]$', first.n) and c.title:
                first.c = [tx(c.title)]
            c.words_cache = None
            book.toc = None
            ok = True
    if ok:
        if book.ops is None:
            book.ops = []
        last = book.ops[-1] if book.ops else None
        # typing a chapter name records one rename, not one per key
        if do == 'rename' and last and last.get('do') == 'rename' and last.get('i') == i:
            last['title'] = op.get('title')
        else:
            book.ops.append(dict(op))
    return bool(ok)


PILE_KIND = 'pocket-edition-pile'
META_KEYS = ['title', 'authors', 'language', 'publisher', 'date', 'description', 'series', 'seriesIndex']
PILE_NOTE = 'Open this file in Pocket edition to carry on where you left off. The originals are inside, unchanged.'


def save_pile(books, originals, extras=None):
    """The pile as one zip the browser app opens again: pile.json, the originals unchanged, and covers chosen by hand.

    books: the pile, each with book.source = {'file', 'part'} naming its original (bound books carry book.bound_from, the
    places of their parts in books); originals: [{'name', 'bytes'}]; extras: {'device', 'when'}.
    """
    extras = extras or {}
    files = []
    entries = []
    for i, b in enumerate(books):
        e = {'meta': {}, 'ops': b.ops or []}
        if b.cover_style is not None:
            e['coverStyle'] = b.cover_style
        e.update({'makeCover': bool(b.make_cover), 'shrink': b.shrink is not False, 'keepLook': bool(b.keep_look)})
        for k in META_KEYS:
            e['meta'][k] = [{'name': a['name'], 'sort': a['sort']} for a in b.meta['authors']] if k == 'authors' else b.meta.get(k)
        if b.bound:
            e['bound'] = b.bound_from or []
        else:
            e['source'] = b.source or None
        if b.own_cover:
            path = 'covers/%d.%s' % (i + 1, 'png' if b.own_cover['mime'] == 'image/png' else 'jpg')
            files.append({'name': path, 'data': b.own_cover['bytes'], 'store': True})
            e['ownCover'] = {'path': path, 'mime': b.own_cover['mime']}
        entries.append(e)
    listed = [{'name': o['name'], 'path': 'originals/%d-%s' % (i + 1, rx(r'\s+').sub('-', safe_file_part(o['name'], 60)) or 'file')}
              for i, o in enumerate(originals)]
    manifest = {'kind': PILE_KIND, 'version': 1, 'saved': iso_now(extras.get('when')), 'device': extras.get('device') or 'kindle',
                'files': listed, 'books': entries, 'note': PILE_NOTE}
    zip_files = [{'name': 'pile.json', 'data': json.dumps(manifest, indent=1, ensure_ascii=False)}]
    for i, o in enumerate(originals):
        zip_files.append({'name': listed[i]['path'], 'data': o['bytes'], 'store': True})
    return write_zip(zip_files + files, extras.get('when'))


def _no_constants(name):
    raise ValueError('not JSON: ' + name)


def read_pile(data):
    """None, or {'manifest', 'originals': [{'name', 'bytes'}], 'covers': {path: bytes}} for a pile saved by the app."""
    if not (len(data) >= 2 and data[0] == 0x50 and data[1] == 0x4B):
        return None
    try:
        zf = read_zip(data)
    except Exception:
        return None
    pj = next((e for e in zf.entries if e.name == 'pile.json'), None)
    if not pj:
        return None
    try:
        manifest = json.loads(decode_as(pj.read()['data'], 'utf-8'), parse_constant=_no_constants)
    except Exception:
        return None
    if not isinstance(manifest, dict) or manifest.get('kind') != PILE_KIND:
        return None
    by_name = {}
    for e in zf.entries:
        by_name[e.name] = e

    def entry(path):
        return by_name.get(path) if isinstance(path, str) else None
    originals = []
    for f in manifest.get('files') or []:
        f = f if isinstance(f, dict) else {}
        e = entry(f.get('path'))
        originals.append({'name': f.get('name'), 'bytes': e.read()['data'] if e else b''})
    covers = {}
    for b in manifest.get('books') or []:
        own = b.get('ownCover') if isinstance(b, dict) else None
        if isinstance(own, dict) and entry(own.get('path')):
            covers[own['path']] = entry(own['path']).read()['data']
    return {'manifest': manifest, 'originals': originals, 'covers': covers}


def restore_book(book, entry, covers=None):
    """Put a saved book's choices back onto a freshly opened copy."""
    if not book or book.unreadable or not entry:
        return book
    m = entry.get('meta') or {}
    # a null saved by the browser is an empty field there
    edits = {k: ('' if m[k] is None else m[k]) for k in META_KEYS if k in m and k != 'authors'}
    apply_meta(book, edits)
    if isinstance(m.get('authors'), list):
        book.meta['authors'] = [{'name': squash(a['name']), 'sort': squash(a.get('sort') or author_sort(a['name']))}
                                for a in m['authors'] if isinstance(a, dict) and a.get('name')]
        for i in book.issues:
            if i['code'] == 'no-author':
                i['fixed'] = len(book.meta['authors']) > 0
    for op in entry.get('ops') or []:
        if isinstance(op, dict):
            edit_chapters(book, op)
    if 'coverStyle' in entry:
        book.cover_style = entry['coverStyle']
    book.make_cover = bool(entry.get('makeCover')) or not book.cover
    book.shrink = entry.get('shrink') is not False
    own = entry.get('ownCover')
    if isinstance(own, dict) and covers and covers.get(own.get('path')) is not None:
        book.own_cover = {'bytes': covers[own['path']], 'mime': own.get('mime')}
        book.make_cover = False
    for i in book.issues:
        if test(r'^(no-title|title-file-name|no-language|language-mismatch)$', i['code']):
            i['fixed'] = True
    return book


# ---------------------------------------------------------------- an email to your Kindle, ready to send from your own mail program

_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def encode_header(s):
    return s if test(r'^[\x20-\x7e]*$', s) else '=?UTF-8?B?' + b64encode(utf8_encode(s)) + '?='


def wrap76(s):
    return rx(r'.{1,76}').sub(lambda m: m.group(0) + '\r\n', s)


def utc_string(when):
    """Date.prototype.toUTCString: 'Sat, 26 Dec 2026 10:00:00 GMT'."""
    u = (when if when.tzinfo else when.astimezone()).astimezone(_dt.timezone.utc)
    return '%s, %02d %s %04d %02d:%02d:%02d GMT' % (_DAYS[u.weekday()], u.day, _MONTHS[u.month - 1], u.year, u.hour, u.minute, u.second)


def _ascii_name(name):
    s = rx(r'[\u0300-\u036f]').sub('', unicodedata.normalize('NFD', name))
    # the browser counts a character beyond the first 65,536 as two
    s = ''.join(ch if 0x20 <= ord(ch) <= 0x7e else '__' if ord(ch) > 0xFFFF else '_' for ch in s)
    return s.replace('"', "'")


def eml_draft(opts):
    """An email (.eml) with the books attached, marked as a draft (X-Unsent: 1) so mail programs open it ready to send.

    opts: {'to', 'from', 'subject', 'text', 'files': [{'name', 'bytes', 'mime'}], 'when'}.
    """
    when = opts.get('when') or _dt.datetime.now(_dt.timezone.utc)
    files = opts.get('files') or []
    boundary = '=_pocket_edition_' + hex8(fnv('|'.join(f['name'] for f in files) + iso_now(when)))
    lines = ['X-Unsent: 1', 'To: ' + (opts.get('to') or '')]
    if opts.get('from'):
        lines.append('From: ' + opts['from'])
    lines.append('Subject: ' + encode_header(opts.get('subject') or 'Books for my Kindle'))
    lines.append('Date: ' + utc_string(when).replace('GMT', '+0000', 1))
    lines += ['MIME-Version: 1.0', 'Content-Type: multipart/mixed; boundary="%s"' % boundary, '', 'This is a message with attachments.',
              '--' + boundary, 'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: base64', '']
    out = '\r\n'.join(lines) + '\r\n' + wrap76(b64encode(utf8_encode(opts.get('text') or '')))
    for f in files:
        ascii_name = _ascii_name(f['name'])
        star = quote(f['name'], safe='!~')
        out += ('--' + boundary + '\r\n'
                + 'Content-Type: %s; name="%s"\r\n' % (f.get('mime') or 'application/epub+zip', ascii_name)
                + 'Content-Disposition: attachment; filename="%s"; filename*=UTF-8\'\'%s\r\n' % (ascii_name, star)
                + 'Content-Transfer-Encoding: base64\r\n\r\n'
                + wrap76(b64encode(f['bytes'])))
    out += '--' + boundary + '--\r\n'
    return out
