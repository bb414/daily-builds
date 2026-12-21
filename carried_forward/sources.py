"""Finding statements on disk: single files, folders (searched all the way
down for PDFs, zips and bank downloads: CSV, TSV, OFX, QFX and QIF) and zips
(including zips inside zips, three deep, as the browser app allows). Each
statement is read with the password given, or, as a convenience for the
bundled samples, the one in its name ("... (password is fudge).pdf").

Statements can be read in several worker processes at once; the results are
kept in the order of the files, so the output is the same as from one.
"""

import hashlib
import os
import re
from concurrent.futures import ProcessPoolExecutor

from .book import read_with_layouts
from .bytesutil import latin1, unzip
from .check import blank_statement, file_key, read_statement
from .data import decode_text, read_data
from .export import PRESETS, csv_cell
from .jscompat import jsre, text, truthy, units

NOT_PDF = {
    'picture': 'This is a photo or picture, not a PDF. Photos of statements cannot be read here: download the '
               'statement as a PDF from online banking instead, or ask the bank to email one.',
    'sheet': 'This is a spreadsheet workbook. If it is a download of transactions, save it as CSV from your '
             'spreadsheet program (File, Save as, CSV) and give that instead; it will be joined on to your PDF '
             'statements.',
    'document': 'This is a document, not a PDF statement. If it holds a statement, save or print it as a PDF first.',
    'other': 'This is not a PDF, so it cannot be read as a statement.',
    'zip': 'This zip is inside three other zips, which is as deep as they are opened here. Unzip it on your '
           'computer and give the files inside instead.',
}
EMPTY = 'The file is empty (0 bytes), so there is nothing to read. Download it again.'

_PASSWORD_IN_NAME = re.compile(r'password is (\w+)', re.ASCII)
PASSWORD_GIVEN = 'Opened with the password you gave.'
PASSWORD_IN_NAME = 'Opened with the password in its file name.'


def password_for(name, given):
    """The password to try: the one given, else one written in the file name
    (a convenience for the bundled samples only)."""
    if given:
        return given
    m = _PASSWORD_IN_NAME.search(text(name))
    return m.group(1) if m else ''


_DATA_INSIDE = jsre('OFXHEADER|<OFX>|^\\s*!Type:', 'i')
DATA_EXTENSIONS = ('.csv', '.tsv', '.ofx', '.qfx', '.qif')


def kind_by_name(name, data):
    """What a file is, as the browser app decides it."""
    n = name.lower()
    if len(data) >= 4 and data[:4] == b'PK\x03\x04' and not re.search(r'\.(xlsx|docx|ods|odt|pptx)$', n):
        return 'zip'
    if '%PDF-' in latin1(data, 0, min(len(data), 1024)):
        return 'pdf'
    if re.search(r'\.json$', n) or (data[:1] == b'{' and 'carried-forward' in latin1(data, 0, 40)):
        return 'work'
    if re.search(r'\.(jpe?g|png|heic|heif|webp|gif|tiff?)$', n):
        return 'picture'
    if re.search(r'\.(csv|tsv|ofx|qfx|qif)$', n) or _DATA_INSIDE.search(latin1(data, 0, min(len(data), 400))):
        return 'data'
    if re.search(r'\.(xlsx|xls|ods|numbers)$', n):
        return 'sheet'
    if re.search(r'\.(docx?|odt|pages|rtf|txt)$', n):
        return 'document'
    return 'other'


class Source:
    """One file to read: its name (UTF-16 code units, as the model keeps
    text), where it came from, its bytes, or the problem that stopped it."""

    def __init__(self, name, where, data=None, code=None, message=None, top=None, kind='pdf'):
        self.name = name
        self.where = where
        self.data = data
        self.code = code
        self.message = message
        self.top = top or where
        self.kind = kind


class Gathered:
    def __init__(self):
        self.sources = []
        self.missing = []
        self.skipped = []
        self._seen = {}


def _wanted(path):
    low = path.lower()
    return low.endswith('.pdf') or low.endswith('.zip') or low.endswith(DATA_EXTENSIONS)


def find_files(paths):
    """Files to read from the paths given: folders are searched all the way
    down for PDFs, zips and bank downloads. Returns (files, missing paths)."""
    files = []
    missing = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs.sort()
                for n in sorted(names):
                    if _wanted(n) and not n.startswith('.'):
                        files.append(os.path.join(root, n))
        elif os.path.isfile(p):
            files.append(p)
        else:
            missing.append(p)
    return files, missing


def passed_over(paths):
    """The files in the folders given that a folder search passes over, for
    saying why nothing was found: (spreadsheet workbooks, everything else)."""
    sheets = []
    others = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs.sort()
                for n in sorted(names):
                    if n.startswith('.') or _wanted(n):
                        continue
                    (sheets if re.search(r'\.(xlsx|xls|ods|numbers)$', n.lower()) else others).append(n)
    return sheets, others


def gather(paths, raw=False, leave_out=(), found=False):
    """Reads the paths given into Sources. With raw, files named directly are
    handed to the reader whatever they are (as tests/js/dump.js does); zips
    and folders are still opened. Files in leave_out (such as the ledger being
    written) are passed over, and so are CSV files this tool wrote itself
    when they are found in a folder (found=True treats every path that way)."""
    g = Gathered()
    files, g.missing = find_files(paths)
    named = {os.path.abspath(p) for p in paths if os.path.isfile(p)}
    skip = {os.path.abspath(p) for p in leave_out}
    for f in files:
        full = os.path.abspath(f)
        if full in skip:
            continue
        try:
            with open(f, 'rb') as fh:
                data = fh.read()
        except OSError as e:
            g.sources.append(Source(units(os.path.basename(f)), f, code='unreadable',
                                    message='The file could not be opened: %s.' % (e.strerror or 'unknown error')))
            continue
        _add(g, units(os.path.basename(f)), f, data, 0, raw, f, found or full not in named)
    return g


def _statement_like(name):
    low = text(name).lower()
    return low.endswith('.pdf') or low.endswith(DATA_EXTENSIONS)


def _add(g, name, where, data, depth, raw, top, from_folder=False):
    if not data and not raw:
        g.sources.append(Source(name, where, code='empty', message=EMPTY, top=top))
        return
    kind = kind_by_name(text(name), data)
    named_zip = text(name).lower().endswith('.zip')
    if named_zip and kind != 'zip' and data[:2] == b'PK':
        kind = 'zip'
    if named_zip and kind not in ('zip', 'pdf') and not raw:
        g.sources.append(Source(name, where, code='zip', message='This file is named as a zip but is not one that '
                                'can be opened: it may be damaged, or only part of it downloaded.', top=top))
        return
    if kind == 'zip' and depth < 3:
        entries = unzip(data)
        found = False
        for e in entries:
            short = e['name'].split('/')[-1]
            if not short or short.startswith('.') or e['name'].startswith('__MACOSX'):
                continue
            inside = where + '/' + text(e['name'])
            if e['problem'] == 'locked':
                if _statement_like(short):
                    found = True
                    g.sources.append(Source(short, inside, code='zip-locked',
                                            message='This file is inside a password-locked zip, which cannot be '
                                                    'opened here. Unzip it on your computer and give the file '
                                                    'instead.', top=top))
                continue
            if e['data'] is None:
                if _statement_like(short):
                    found = True
                    g.sources.append(Source(short, inside, code='zip', message='This file inside %s could not be '
                                            'unpacked (%s).' % (text(name), e['problem']), top=top))
                continue
            sub = kind_by_name(text(short), e['data'])
            if sub in ('pdf', 'zip', 'data', 'sheet') or text(short).lower().endswith('.pdf'):
                found = True
                _add(g, short, inside, e['data'], depth + 1, False, top)
        if not found:
            g.sources.append(Source(name, where, code='zip', message='There are no statements (PDFs or bank downloads) '
                                    'in this zip.' if entries else 'This zip has no files in it that could be '
                                    'unpacked.', top=top))
        return
    if kind == 'data':
        if from_folder and _written_here(data):
            g.skipped.append((where, 'a file this tool wrote'))
            return
    elif not raw and kind != 'pdf':
        g.sources.append(Source(name, where, code='not-pdf', message=NOT_PDF.get(kind, NOT_PDF['other']), top=top))
        return
    digest = hashlib.sha256(data).hexdigest()
    if digest in g._seen:
        g.skipped.append((where, 'the same file as ' + g._seen[digest]))
        return
    g._seen[digest] = where
    g.sources.append(Source(name, where, data=data, top=top, kind='data' if kind == 'data' else 'pdf'))


_OUR_OFX = re.compile(r'OFXHEADER:100\r\nDATA:OFXSGML\r\nVERSION:102\r\nSECURITY:NONE\r\n'
                      r'ENCODING:(?:USASCII\r\nCHARSET:1252|UTF-8\r\nCHARSET:NONE)\r\nCOMPRESSION:NONE\r\n'
                      r'OLDFILEUID:NONE\r\nNEWFILEUID:NONE\r\n\r\n<OFX>\r\n'
                      r'<SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>\d{8}120000'
                      r'<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>\r\n')
_FITID = re.compile(r'<FITID>([^<\r\n]*)')
# payment IDs the export makes (CF, eight hex digits and the date), or the row
# IDs earlier versions used
_OUR_ROW_ID = re.compile(r'CF[0-9A-F]{8}(\d{8})?$|[0-9a-f]{6}-')


def _written_here(data):
    """Whether a download is one this tool (or the browser app) wrote: a CSV
    whose first line is one of the export layouts' headings (perhaps with the
    ledger's Row ID), or an OFX in the exact shape the export writes, with its
    payment ids as the transaction ids. (A QIF export cannot be told apart from a
    bank's, so it is read.)"""
    whole = decode_text(data)
    if _OUR_OFX.match(whole):
        ids = _FITID.findall(whole)
        return all(_OUR_ROW_ID.match(i) for i in ids)
    first = whole.lstrip('\ufeff').split('\n')[0].rstrip('\r')
    for p in PRESETS.values():
        if p['header']:
            head = ','.join(csv_cell(h) for h in p['header'])
            if first in (head, head + ',Row ID'):
                return True
    return False


def problem_statement(src):
    """A statement entry for a file that could not be handed to the reader."""
    st = blank_statement(src.name, file_key(src.data or b''))
    st['problem'] = src.code
    st['message'] = src.message
    st['verdict'] = 'problem'
    st['where'] = src.where
    st['top'] = src.top
    return st


def read_one(src, password='', mine=None, layouts=None, on_page=None):
    """Reads one source into a statement dictionary. mine: the columns set
    for this file in the browser app; layouts: each bank's remembered columns;
    on_page(page number, page count) is called before each page is read."""
    if src.data is None:
        return problem_statement(src)
    pw = password_for(src.name, password)
    try:
        if src.kind == 'data':
            st = read_data(src.data, src.name)
        elif truthy(mine):
            st = read_statement(src.data, src.name, pw, mine, on_page=on_page)
        else:
            st = read_with_layouts(src.data, src.name, pw, layouts, on_page=on_page)
    except Exception:
        st = problem_statement(Source(src.name, src.where, data=src.data, code='damaged', top=src.top,
                                      message='Something in this file stopped it being read. It may be damaged.'))
    st['where'] = src.where
    st['top'] = src.top
    return st


def _read_in_worker(job):
    return read_one(*job)


def processes_for(jobs, sources):
    """How many processes to read with: jobs as asked (0 means one for each
    processor), but never more than there are files to read."""
    want = (os.cpu_count() or 1) if not jobs else jobs
    return max(1, min(want, len([s for s in sources if s.data is not None])))


def read_sources(sources, password='', columns=None, layouts=None, jobs=1, progress=None, own_words=True):
    """Reads every source into a statement dictionary, in order. columns
    ({file key: columns}) and layouts ({bank: layout}) come from a work file
    saved by the browser app: columns set for one file are used for it, and
    otherwise a bank's remembered columns, as the app does. jobs: how many
    processes to read in (0 means one for each processor); if they cannot be
    started, reading carries on in this one. progress (see progress.py) is
    told about each file, and each page when reading in this process. With
    own_words, a statement opened with the password in its file name says so
    (the dump leaves the model's note as it is, to match the browser app's)."""
    mines = [(columns or {}).get(file_key(s.data)) if s.data is not None else None for s in sources]
    n = len(sources)
    workers = processes_for(jobs, sources)
    if progress is not None:
        progress.start(n, workers)
    out = _read_in_processes(sources, password, mines, layouts, workers, progress) if workers > 1 else []
    if out is None:
        out = []
        if progress is not None:
            progress.processes = 1
    for i in range(len(out), n):
        if progress is not None:
            progress.file(i + 1, n, sources[i].name)
        out.append(read_one(sources[i], password, mines[i], layouts, progress.page if progress is not None else None))
    if progress is not None:
        progress.finish()
    if own_words and not password:
        for src, st in zip(sources, out):
            if password_for(src.name, '') and st.get('notes'):
                st['notes'] = [PASSWORD_IN_NAME if n == PASSWORD_GIVEN else n for n in st['notes']]
    return out


def _read_in_processes(sources, password, mines, layouts, workers, progress):
    """Reads the sources in worker processes, keeping their order. Returns the
    statements read, or None if the processes could not be started; if they
    stop partway, what was read is returned and the rest is left to the
    caller."""
    try:
        pool = ProcessPoolExecutor(max_workers=workers)
    except (OSError, ValueError, NotImplementedError, ImportError):
        return None
    out = []
    try:
        futures = [pool.submit(_read_in_worker, (src, password, mine, layouts)) for src, mine in zip(sources, mines)]
        for i, f in enumerate(futures):
            if progress is not None:
                progress.file(i + 1, len(sources), sources[i].name)
            out.append(f.result())
    except Exception:
        if not out:
            out = None
    finally:
        pool.shutdown(wait=out is not None and len(out) == len(sources), cancel_futures=True)
    return out
