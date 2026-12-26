"""What a file is, whatever its name says, and the calls the command line uses (90-api.js)."""

from .book import FORMAT_NAMES, add_issue, author_sort, book_stats, new_book, plural, split_authors
from .compat import WS_CHARS, en_gb, rx, test
from .core import SIG_END, bytes_start_with, decode_as, find_sig, latin1, read_zip
from .epub import read_epub
from .formats import read_docx, read_fb2, read_html, read_markdown, read_mhtml, read_text
from .markup import squash
from .mobi import read_mobi
from .pdf import open_pdf

OPENABLE = r'\.(epub|kepub|mobi|azw3?|prc|pdb|fb2|docx|odt|html?|xhtml|mhtml?|txt|text|md|markdown|pdf|zip|rtf|doc)$'


def is_openable(name):
    return test(OPENABLE, name, 'i')


def _ext(file_name):
    m = rx(r'\.([a-z0-9]+)$').search(str(file_name).lower())
    return m.group(1) if m else ''


def sniff_format(data, file_name):
    """The format the bytes really are: epub, docx, mobi, pdf, fb2, html, mhtml, md, txt, zip and so on."""
    ext = _ext(file_name)
    if not data:
        return 'empty'
    starts_pk = data[:2] == b'PK'
    zip_at_end = (not starts_pk and len(data) > 22 and find_sig(data, max(0, len(data) - 65557), SIG_END) >= 0
                  and ext in ('epub', 'kepub', 'docx', 'zip'))
    if starts_pk or zip_at_end:
        zf = read_zip(data)
        names = [e.name.replace('\\', '/') for e in zf.entries]
        mt = next((e for e in zf.entries if e.name == 'mimetype'), None)
        mt_text = decode_as(mt.read()['data'], 'utf-8').strip(WS_CHARS) if mt else ''
        if ('epub' in mt_text or any(test(r'^META-INF\/container\.xml$', n, 'i') for n in names)
                or (ext in ('epub', 'kepub') and any(test(r'\.opf$', n, 'i') for n in names))):
            return 'epub'
        if 'word/document.xml' in names or any(test(r'^word\/document\d*\.xml$', n) for n in names):
            return 'docx'
        if 'opendocument.text' in mt_text or ('content.xml' in names and ext == 'odt'):
            return 'odt'
        if ext in ('epub', 'kepub'):
            return 'epub'
        return 'zip'
    if len(data) > 68 and latin1(data, 60, 68) in ('BOOKMOBI', 'TEXtREAd'):
        return 'mobi'
    if bytes_start_with(data, '%PDF') or (len(data) > 1024 and '%PDF-' in latin1(data, 0, 1024)):
        return 'pdf'
    if bytes_start_with(data, '{\\rtf'):
        return 'rtf'
    if bytes_start_with(data, b'\xd0\xcf\x11\xe0'):
        return 'ole'
    if bytes_start_with(data, b'\x1f\x8b'):
        return 'gzip'
    head = latin1(data, 0, min(len(data), 3000))
    if test(r'<FictionBook[\s>]', head):
        return 'fb2'
    if test(r'^MIME-Version:', head[:1500], 'im') and test(r'multipart\/related', head, 'i'):
        return 'mhtml'
    if ext in ('md', 'markdown'):
        return 'md'
    if test(r'<(!doctype html|html[\s>]|body[\s>]|head[\s>])', head, 'i'):
        return 'html'
    if ext == 'fb2':
        return 'fb2'
    if ext in ('txt', 'text') or not test(r'[\x00-\x08\x0e-\x1a]', head):
        return 'txt'
    return 'unknown'


FORMAT_HELP = {
    'rtf': 'Rich text files are not read yet. Open it in Word, LibreOffice or TextEdit, save it as .docx, and open that.',
    'ole': ('This is an old-style Word (.doc) file, or a Word file locked with a password. Open it in Word or LibreOffice, '
            'save it as .docx without a password, and open that.'),
    'odt': 'OpenDocument text files are not read yet. In LibreOffice choose File, Save As, Word (.docx), and open that.',
    'gzip': 'This is a compressed (.gz) file. Unpack it first, then open what is inside.',
    'unknown': 'This does not look like a book, document or web page.',
    'empty': 'The file is empty: 0 bytes. The download or copy probably failed.',
}
MISNAMED = {'epub': ['epub', 'kepub'], 'docx': ['docx'], 'mobi': ['mobi', 'azw', 'azw3', 'prc', 'pdb'], 'pdf': ['pdf'], 'fb2': ['fb2'],
            'html': ['html', 'htm', 'xhtml'], 'mhtml': ['mhtml', 'mht'], 'txt': ['txt', 'text', ''], 'md': ['md', 'markdown']}
READERS = {'epub': read_epub, 'docx': read_docx, 'mobi': read_mobi, 'fb2': read_fb2, 'html': read_html, 'mhtml': read_mhtml,
           'md': read_markdown, 'txt': read_text}


def open_file(data, file_name, parent=None, password=None):
    """Read any file into books: a list, since a zip can hold several.

    PDFs are read with pypdf when it is installed (the browser reads them with pdf.js); password unlocks a locked PDF.
    """
    data = bytes(data)
    try:
        fmt = sniff_format(data, file_name)
    except Exception:
        fmt = 'unknown'
    ext = _ext(file_name)
    try:
        if fmt in READERS:
            books = [READERS[fmt](data, file_name)]
        elif fmt == 'pdf':
            books = [open_pdf(data, file_name, password)]
        elif fmt == 'zip':
            books = open_zip(data, file_name, password)
        else:
            b = new_book(file_name, fmt, len(data))
            b.unreadable = FORMAT_HELP.get(fmt) or FORMAT_HELP['unknown']
            books = [b]
        for b in books:
            if fmt in MISNAMED and ext and ext not in MISNAMED[fmt] and not b.from_zip:
                add_issue(b, 'misnamed', 'note', 'Named .%s but really %s' % (ext, FORMAT_NAMES.get(fmt) or fmt), 'It was read as what it really is.')
            if parent:
                b.from_zip = parent
            if not b.unreadable and not b.needs_pdf and not b.chapters:
                b.unreadable = 'No readable text was found inside.'
        return books
    except Exception as e:  # anything at all: the file is reported, never a crash
        b = new_book(file_name, fmt, len(data))
        b.unreadable = ('Something in this file could not be read (%s). If it opens elsewhere, save a fresh copy from there and try that.'
                        % (str(e) or type(e).__name__)[:120])
        return [b]


def open_zip(data, file_name, password=None):
    """Every book, document or page inside a zip."""
    zf = read_zip(data)
    out = []
    for e in zf.entries:
        if e.name.endswith('/') or test(r'(^|\/)(__MACOSX|\.)', e.name) or not is_openable(e.name):
            continue
        r = e.read()
        if not r['data']:
            continue
        for b in open_file(r['data'], e.name.split('/')[-1], parent=file_name, password=password):
            b.from_zip = file_name
            out.append(b)
    if not out:
        b = new_book(file_name, 'zip', len(data))
        b.unreadable = 'Nothing inside this zip is a book, document or web page.'
        return [b]
    return out


def apply_meta(book, edits):
    """Edits from the Title page (or a spreadsheet); every field optional."""
    m = book.meta
    if edits.get('title') is not None:
        m['title'] = squash(edits['title'])
    if edits.get('authors') is not None:
        names = edits['authors'] if isinstance(edits['authors'], list) else split_authors(edits['authors'])
        m['authors'] = [{'name': squash(n), 'sort': author_sort(n)} if isinstance(n, str) else n for n in names if n]
        if m['authors']:
            book.issues = [i for i in book.issues if i['code'] != 'no-author']
    for k in ('language', 'publisher', 'date', 'description', 'series', 'seriesIndex'):
        if edits.get(k) is not None:
            m[k] = squash(edits[k])
    if edits.get('title') is not None:
        for i in book.issues:
            if i['code'] in ('no-title', 'title-file-name') and m['title']:
                i['fixed'] = True
    return book


def headline(book):
    """One line for the top of a report: what happened to this book."""
    if book.unreadable:
        return {'verdict': 'Locked' if book.locked else 'Cannot be made', 'line': book.unreadable}
    stops = [i for i in book.issues if i['level'] == 'stop']
    shows = [i for i in book.issues if i['level'] == 'shows' and i.get('fixed') is not False]
    st = book_stats(book)
    if book.format == 'epub' and stops:
        n = len(stops) + len(shows)
        return {'verdict': '%s mended' % plural(n, 'fault'),
                'line': 'Send to Kindle and Apple Books would have turned this EPUB away. %s mended; it now opens.' % plural(n, 'fault')}
    if book.format == 'epub':
        if shows:
            return {'verdict': '%s mended' % plural(len(shows), 'fault'),
                    'line': 'It opened, but %s. Mended.' % ', '.join(s['title'].lower() for s in shows)}
        return {'verdict': 'Opens cleanly', 'line': 'Nothing was wrong with this one; it is tidied and ready.'}
    source = FORMAT_NAMES.get(book.format) or book.format
    return {'verdict': plural(st['chapters'], 'chapter'),
            'line': '%s turned into an e-book: %s, %s words, about %s of reading.'
                    % (source, plural(st['chapters'], 'chapter'), en_gb(st['words']), plural(st['minutes'], 'minute'))}


def pile_summary(books):
    usable = [b for b in books if not b.unreadable and not b.needs_pdf]
    mended = sum(1 for b in usable for i in b.issues if i['level'] != 'note' and i.get('fixed') is not False)
    needs = sum(1 for b in usable for i in b.issues if i['level'] != 'note' and i.get('fixed') is False)
    return {'files': len(books), 'ready': len(usable), 'mended': mended, 'needs': needs, 'cannot': sum(1 for b in books if b.unreadable)}
