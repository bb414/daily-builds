"""Reading folders of study files and opening projects.

Two readers live here. read_folder_exact mirrors tests/dump_model.js (a
sorted, recursive walk where only .docx and .zip files stay as bytes) so the
parity check compares like with like. read_study_folder is what the companion
uses for real work: it also opens .zip files of transcripts the way the
browser app does when you drop one in.
"""

import os
import re

from . import model as M
from .jsutil import u16

_RE_BINARY = re.compile(r'\.(docx|zip)\Z')
_RE_ZIP = re.compile(r'\.zip\Z', re.I)
_RE_DOCX = re.compile(r'\.docx\Z', re.I)
_RE_ZIP_SKIP = re.compile(r'(^|/)(__MACOSX|\.)')
_RE_ZIP_KEEP = re.compile(r'\.(vtt|srt|txt|md|markdown|docx|csv|tsv)\Z', re.I)
_RE_CONTROL = re.compile('[\x00-\x08\x0e-\x1f\x7f\ufffd]')


def looks_binary(text):
    """Whether decoded text is really a picture, a PDF or a damaged file:
    more than one character in twenty of the first 4,000 is a control
    character or could not be decoded."""
    head = text[:4000]
    return bool(head) and len(_RE_CONTROL.findall(head)) * 20 > len(head)


def read_folder_exact(folder, second_name=None):
    """The files of a folder exactly as tests/dump_model.js reads them."""
    files = []

    def walk(d):
        for n in sorted(os.listdir(d), key=u16):
            full = os.path.join(d, n)
            if os.path.isdir(full):
                walk(full)
                continue
            with open(full, 'rb') as fh:
                raw = fh.read()
            data = raw if _RE_BINARY.search(n.lower()) else M.decode_bytes(raw)['text']
            f = {'name': n, 'data': data}
            if second_name and n == second_name:
                f['role'] = 'second'
                f['label'] = 'Second coder'
            files.append(f)
    walk(folder)
    return files


def expand_zip(name, raw):
    """The transcripts, codebooks and tables inside a .zip, as the app reads them."""
    out = []
    z = M.read_zip(raw)
    for n in z.names:
        if n.endswith('/') or _RE_ZIP_SKIP.search(n):
            continue
        base = n.split('/')[-1]
        if not _RE_ZIP_KEEP.search(base):
            continue
        b = z.read(n)
        out.append({'name': base, 'data': b if _RE_DOCX.search(base) else M.decode_bytes(b)['text'], 'from': name})
    return out


def read_study_folder(folder, second=None, recursive=False):
    """Every file of a study folder, ready for build_from_files.

    Hidden files are skipped; .zip files are opened and their transcripts and
    tables used; the file named by `second` (a base name or a path) is marked
    as the second coder's. Returns (files, problems) where problems lists
    (file, message) for anything that could not be opened.
    """
    files, problems = [], []
    second_base = os.path.basename(second) if second else None

    def add(f, path):
        if second_base and (f['name'] == second_base or os.path.abspath(path) == os.path.abspath(second)):
            f['role'] = 'second'
            f['label'] = os.path.splitext(f['name'])[0]
        files.append(f)

    def walk(d, depth):
        for n in sorted(os.listdir(d), key=u16):
            if n.startswith('.') or n == '__MACOSX' or n == '__pycache__':
                continue
            full = os.path.join(d, n)
            if os.path.isdir(full):
                if recursive:
                    walk(full, depth + 1)
                continue
            try:
                with open(full, 'rb') as fh:
                    raw = fh.read()
            except OSError as e:
                problems.append((n, e.strerror or str(e)))
                continue
            if _RE_ZIP.search(n):
                try:
                    inside = expand_zip(n, raw)
                except ValueError as e:
                    problems.append((n, str(e)))
                    continue
                if not inside:
                    problems.append((n, 'There are no transcripts, codebooks or tables inside it.'))
                for f in inside:
                    add(f, os.path.join(full, f['name']))
                continue
            data = raw if _RE_DOCX.search(n) else M.decode_bytes(raw)['text']
            if not _RE_DOCX.search(n) and looks_binary(data):
                problems.append((n, 'It is not a text file (it may be a picture, a PDF or a damaged file).'))
                continue
            add({'name': n, 'data': data}, full)
    walk(folder, 0)
    return files, problems


def read_text_file(path):
    with open(path, 'rb') as fh:
        return M.decode_bytes(fh.read())['text']


def open_project(path):
    """Open a saved project (.itw.json) as the app does."""
    return M.from_json(read_text_file(path))


def load_study(path, name=None, second=None, recursive=False):
    """A project from a saved .json file, or built from a folder of files.

    Returns (project, files, problems); files and problems are empty for a
    saved project.
    """
    if os.path.isdir(path):
        files, problems = read_study_folder(path, second=second, recursive=recursive)
        default = os.path.basename(os.path.abspath(path)) or 'Study'
        return M.build_from_files(files, name or default), files, problems
    p = open_project(path)
    if name:
        p['name'] = name
    return p, [], []
