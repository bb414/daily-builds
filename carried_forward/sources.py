"""Finding statements on disk: single files, folders (searched all the way
down for PDFs and zips) and zips (including zips inside zips, three deep, as
the browser app allows). Each statement is read with the password given, or,
as a convenience for the bundled samples, the one in its name ("... (password
is fudge).pdf").
"""

import hashlib
import os
import re

from .bytesutil import latin1, unzip
from .book import read_with_layouts
from .check import blank_statement, file_key, read_statement
from .jscompat import text, truthy, units

NOT_PDF = {
    'picture': 'This is a photo or picture, not a PDF. Photos of statements cannot be read here: download the '
               'statement as a PDF from online banking instead, or ask the bank to email one.',
    'data': 'This is already a spreadsheet or money-app file, so there is nothing to turn into rows. Open it in your '
            'spreadsheet or import it straight into your app.',
    'document': 'This is a document, not a PDF statement. If it holds a statement, save or print it as a PDF first.',
    'other': 'This is not a PDF, so it cannot be read as a statement.',
}
EMPTY = 'The file is empty (0 bytes), so there is nothing to read. Download it again.'

_PASSWORD_IN_NAME = re.compile(r'password is (\w+)', re.ASCII)


def password_for(name, given):
    """The password to try: the one given, else one written in the file name
    (a convenience for the bundled samples only)."""
    if given:
        return given
    m = _PASSWORD_IN_NAME.search(text(name))
    return m.group(1) if m else ''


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
    if re.search(r'\.(csv|tsv|ofx|qfx|qif|xlsx|xls|ods)$', n):
        return 'data'
    if re.search(r'\.(docx?|odt|pages|rtf|txt)$', n):
        return 'document'
    return 'other'


class Source:
    """One file to read: its name (UTF-16 code units, as the model keeps
    text), where it came from, its bytes, or the problem that stopped it."""

    def __init__(self, name, where, data=None, code=None, message=None, top=None):
        self.name = name
        self.where = where
        self.data = data
        self.code = code
        self.message = message
        self.top = top or where


class Gathered:
    def __init__(self):
        self.sources = []
        self.missing = []
        self.skipped = []
        self._seen = {}


def _wanted(path):
    low = path.lower()
    return low.endswith('.pdf') or low.endswith('.zip')


def find_files(paths):
    """Files to read from the paths given: folders are searched all the way
    down for .pdf and .zip files. Returns (files, missing paths)."""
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


def gather(paths, raw=False):
    """Reads the paths given into Sources. With raw, files named directly are
    handed to the reader whatever they are (as tests/js/dump.js does); zips
    and folders are still opened."""
    g = Gathered()
    files, g.missing = find_files(paths)
    for f in files:
        try:
            with open(f, 'rb') as fh:
                data = fh.read()
        except OSError as e:
            g.sources.append(Source(units(os.path.basename(f)), f, code='unreadable',
                                    message='The file could not be opened: %s.' % (e.strerror or 'unknown error')))
            continue
        _add(g, units(os.path.basename(f)), f, data, 0, raw, f)
    return g


def _add(g, name, where, data, depth, raw, top):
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
                if short.lower().endswith('.pdf'):
                    found = True
                    g.sources.append(Source(short, inside, code='zip-locked',
                                            message='This file is inside a password-locked zip, which cannot be '
                                                    'opened here. Unzip it on your computer and give the PDF '
                                                    'instead.', top=top))
                continue
            if e['data'] is None:
                if short.lower().endswith('.pdf'):
                    found = True
                    g.sources.append(Source(short, inside, code='zip', message='This file inside %s could not be '
                                            'unpacked (%s).' % (text(name), e['problem']), top=top))
                continue
            sub = kind_by_name(text(short), e['data'])
            if sub in ('pdf', 'zip') or short.lower().endswith('.pdf'):
                found = True
                _add(g, short, inside, e['data'], depth + 1, False, top)
        if not found:
            g.sources.append(Source(name, where, code='zip', message='There are no PDF statements in this zip.'
                                    if entries else 'This zip has no files in it that could be unpacked.', top=top))
        return
    if not raw:
        if kind != 'pdf':
            g.sources.append(Source(name, where, code='not-pdf', message=NOT_PDF.get(kind, NOT_PDF['other']),
                                    top=top))
            return
    digest = hashlib.sha256(data).hexdigest()
    if digest in g._seen:
        g.skipped.append((where, g._seen[digest]))
        return
    g._seen[digest] = where
    g.sources.append(Source(name, where, data=data, top=top))


def problem_statement(src):
    """A statement entry for a file that could not be handed to the reader."""
    st = blank_statement(src.name, file_key(src.data or b''))
    st['problem'] = src.code
    st['message'] = src.message
    st['verdict'] = 'problem'
    st['where'] = src.where
    st['top'] = src.top
    return st


def read_sources(sources, password='', columns=None, layouts=None):
    """Reads every source into a statement dictionary, in order. columns
    ({file key: columns}) and layouts ({bank: layout}) come from a work file
    saved by the browser app: columns set for one file are used for it, and
    otherwise a bank's remembered columns, as the app does."""
    out = []
    for src in sources:
        if src.data is None:
            out.append(problem_statement(src))
            continue
        pw = password_for(src.name, password)
        mine = (columns or {}).get(file_key(src.data))
        try:
            if truthy(mine):
                st = read_statement(src.data, src.name, pw, mine)
            else:
                st = read_with_layouts(src.data, src.name, pw, layouts)
        except Exception:
            st = problem_statement(Source(src.name, src.where, data=src.data, code='damaged', top=src.top,
                                          message='Something in this file stopped it being read. It may be damaged.'))
        st['where'] = src.where
        st['top'] = src.top
        out.append(st)
    return out
