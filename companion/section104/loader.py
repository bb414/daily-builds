"""Turn what the user points at into a project in the shape the browser app uses:

    {files: [{name, text}], manual: {...}, person: {...}, plan: {...},
     accounts: {...}, settings: {...}}

PATH can be
  * a folder: every .csv, .txt and Excel file in it (and in its subfolders) is
    read, each worksheet of a workbook as a file of its own;
    a manifest.json like data/sample/manifest.json lists the files instead and
    supplies corrections, the person, the plan and the date to work to; a
    project file saved from the app and a corrections file are used if present;
  * a project file saved from the app (JSON with kind "section-104-project");
  * a manifest.json file;
  * a single CSV, text or Excel file.

Any file that is really a zip (an .xlsx, even one saved with the wrong name) is
converted with model.xlsx_to_csv and its sheets named with model.sheet_file_name,
as the browser app does.

A corrections file is any other .json file holding a "manual" object (openings,
splits, merges, separate, ignore, fx, names), or those keys at the top level,
optionally with "person", "plan", "accounts" and "settings".
"""

import os

from . import model as M
from .jscompat import O, to_o, json_parse

TEXT_EXTENSIONS = ('.csv', '.txt', '.xlsx', '.xlsm', '.xls')
OUTPUT_MARKER = '.section104-output'
SKIP_DIRS = {'__pycache__', 'node_modules'}
MANUAL_KEYS = ('openings', 'splits', 'merges', 'separate', 'ignore', 'fx', 'names')
SECTION_KEYS = ('manual', 'person', 'plan', 'accounts', 'settings')


class InputError(Exception):
    """A problem with what the user pointed us at, explained in plain words."""


class Loaded(object):
    def __init__(self, project, source, path):
        self.project = project
        self.source = source          # 'folder', 'project', 'manifest' or 'file'
        self.path = path
        self.as_of = None             # from a manifest, if it gives one
        self.notes = []               # what was found and used, for the user
        self.unreadable = []          # [(name, reason)]: files that could not be read, as 'name reason.'


def empty_project():
    return O(files=[], manual=O(), person=O(), plan=O(), accounts=O(), settings=O())


def decode_bytes(data):
    """Bytes to text the way a browser reads a file: a UTF-16 byte order mark is
    honoured, otherwise UTF-8. Text that is not valid UTF-8 is read as
    Windows-1252, Excel's usual encoding, so pound signs survive."""
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', errors='replace'), None
    try:
        return data.decode('utf-8'), None
    except UnicodeDecodeError:
        pass
    if b'\x00' in data[:2000] or data[:2] == b'PK':
        return data.decode('utf-8', errors='replace'), None
    return data.decode('cp1252', errors='replace'), 'was not saved as UTF-8, so it was read as Windows-1252 text'


def read_text(path):
    with open(path, 'rb') as fh:
        data = fh.read()
    return decode_bytes(data)


def read_input_file(full, name, loaded):
    """One file from disk as project files: a workbook gives one per sheet.
    Problems are recorded on `loaded`; nothing is raised."""
    try:
        with open(full, 'rb') as fh:
            data = fh.read()
    except OSError as e:
        loaded.unreadable.append((name, 'could not be opened (%s)' % (e.strerror or e)))
        return []
    if M.is_zip(data):
        try:
            sheets = M.xlsx_to_csv(data)
        except Exception as e:  # a damaged or unexpected zip: the app shows the same message
            loaded.unreadable.append((name, 'could not be read (%s). Save it as CSV and try again' % e))
            return []
        if not sheets:
            loaded.notes.append('%s has no sheets with anything in them.' % name)
            return []
        if len(sheets) > 1:
            loaded.notes.append('%s has %d sheets, read as %s.' % (name, len(sheets), ', '.join(M.sheet_file_name(name, s.sheet, len(sheets)) for s in sheets)))
        return [O(name=M.sheet_file_name(name, s.sheet, len(sheets)), text=s.csv) for s in sheets]
    text, note = decode_bytes(data)
    if note:
        loaded.notes.append('%s %s.' % (name, note))
    return [O(name=name, text=text)]


def _read_json(path):
    try:
        text, _ = read_text(path)
    except OSError as e:
        raise InputError('Could not open %s: %s.' % (path, e.strerror or e))
    try:
        return json_parse(M.strip_bom(text)), text
    except ValueError:
        return None, text


def _merge_sections(project, extra, loaded, label):
    """Fold a corrections or project file's sections into the project."""
    used = []
    if any(k in extra for k in MANUAL_KEYS) and 'manual' not in extra:
        extra = O(manual=O((k, extra[k]) for k in MANUAL_KEYS if k in extra))
    for k in SECTION_KEYS:
        v = extra.get(k)
        if isinstance(v, dict):
            base = project.get(k)
            if not isinstance(base, dict):
                base = O()
            base.update(v)
            project[k] = base
            used.append(k)
    if used:
        loaded.notes.append('Used %s from %s.' % (', '.join(used), label))
    return bool(used)


def _is_manifest(o):
    """A list of file names, as in data/sample/manifest.json (and not a project file)."""
    return (isinstance(o, dict) and 'kind' not in o and isinstance(o.get('files'), list) and len(o.get('files')) > 0
            and all(isinstance(f, str) for f in o.get('files')))


def _load_manifest(man, folder, loaded):
    project = loaded.project
    for name in man.files:
        project.files.extend(read_input_file(os.path.join(folder, name), name, loaded))
    for k in SECTION_KEYS:
        if isinstance(man.get(k), dict):
            project[k] = man[k]
    if isinstance(man.get('asOf'), str) and man.asOf:
        loaded.as_of = man.asOf
    loaded.notes.append('Read the %d files listed in manifest.json.' % len(man.files))


def _walk(folder):
    """Every file under the folder, as (relative POSIX path, full path), sorted.
    Hidden files and folders, and folders this tool wrote its output to, are skipped."""
    found = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in SKIP_DIRS
                         and not os.path.exists(os.path.join(root, d, OUTPUT_MARKER)))
        for f in sorted(files):
            if f.startswith('.') or f.startswith('~$'):  # hidden files, and Excel's lock files
                continue
            full = os.path.join(root, f)
            rel = os.path.relpath(full, folder).replace(os.sep, '/')
            found.append((rel, full))
    return found


def load_folder(folder):
    loaded = Loaded(empty_project(), 'folder', folder)
    manifest_path = os.path.join(folder, 'manifest.json')
    if os.path.isfile(manifest_path):
        man, _ = _read_json(manifest_path)
        if _is_manifest(man):
            loaded.source = 'manifest'
            _load_manifest(man, folder, loaded)
            return loaded
        loaded.notes.append('manifest.json is not a list of files, so it was ignored.')
    entries = _walk(folder)
    projects, corrections = [], []
    for rel, full in entries:
        low = rel.lower()
        if low.endswith('.json') and os.path.basename(low) != 'manifest.json':
            o, text = _read_json(full)
            if o is None:
                loaded.notes.append('%s is not valid JSON, so it was ignored.' % rel)
            elif isinstance(o, dict) and o.get('kind') == M.PROJECT_KIND:
                projects.append((rel, text))
            elif isinstance(o, dict) and any(k in o for k in SECTION_KEYS + MANUAL_KEYS):
                corrections.append((rel, o))
            else:
                loaded.notes.append('%s is JSON but neither a project nor corrections, so it was ignored.' % rel)
            continue
        if not low.endswith(TEXT_EXTENSIONS):
            continue
        loaded.project.files.extend(read_input_file(full, rel, loaded))
    names = set(f.name for f in loaded.project.files)
    for rel, text in projects:
        res = M.read_project(text)
        if res.error:
            loaded.notes.append('%s: %s' % (rel, res.error))
            continue
        p = res.project
        added = [f for f in p.files if f.name not in names]
        loaded.project.files.extend(added)
        names.update(f.name for f in added)
        _merge_sections(loaded.project, p, loaded, rel)
        loaded.notes.append('Added %d file%s saved in %s.' % (len(added), '' if len(added) == 1 else 's', rel))
    for rel, o in corrections:
        _merge_sections(loaded.project, o, loaded, rel)
    if not loaded.project.files and not loaded.unreadable:
        raise InputError('There are no .csv, .txt or .xlsx files in %s. Put your broker exports in the folder, or point at a project file saved from the app.' % folder)
    return loaded


def unlisted_price_lists(loaded):
    """With a manifest, only the files it lists are read. Price lists beside it that it
    does not list (such as data/sample/prices-2026-12-04.csv) are returned as project
    files, for planning sales; they play no part in the gains."""
    if loaded.source != 'manifest':
        return []
    folder = loaded.path if os.path.isdir(loaded.path) else os.path.dirname(os.path.abspath(loaded.path))
    listed = set(f.name for f in loaded.project.files)
    found = []
    for name in sorted(os.listdir(folder)):
        full = os.path.join(folder, name)
        if name.startswith('.') or name.startswith('~$') or not name.lower().endswith(TEXT_EXTENSIONS) or not os.path.isfile(full):
            continue
        for f in read_input_file(full, name, Loaded(empty_project(), 'folder', folder)):
            if f.name not in listed and M.read_file(f.name, f.text).kind == 'prices':
                found.append(f)
    return found


def load_path(path):
    """Load a folder, project file, manifest or single CSV. Raises InputError."""
    if not path:
        raise InputError('Give a folder of exports or a project file.')
    if not os.path.exists(path):
        if os.path.islink(path):
            raise InputError('%s is a link to something that is not there.' % path)
        raise InputError('There is no file or folder called %s.' % path)
    if os.path.isdir(path):
        return load_folder(path)
    if path.lower().endswith('.json'):
        o, text = _read_json(path)
        if isinstance(o, dict) and o.get('kind') == M.PROJECT_KIND:
            res = M.read_project(text)
            if res.error:
                raise InputError('%s: %s' % (path, res.error))
            loaded = Loaded(empty_project(), 'project', path)
            loaded.project.update(res.project)
            loaded.notes.append('Read the project file %s (%d files).' % (os.path.basename(path), len(res.project.files)))
            return loaded
        if _is_manifest(o):
            loaded = Loaded(empty_project(), 'manifest', path)
            _load_manifest(o, os.path.dirname(os.path.abspath(path)), loaded)
            return loaded
        if o is None:
            raise InputError('%s is not valid JSON. Point at a folder of exports or a project file saved from the app.' % path)
        raise InputError('%s is JSON but not a Section 104 project file or manifest.' % path)
    loaded = Loaded(empty_project(), 'file', path)
    loaded.project.files.extend(read_input_file(path, os.path.basename(path), loaded))
    return loaded


def apply_person(project, income=None, band_extension=None, losses_before=None):
    """Options from the command line win over the project's own figures."""
    person = project.get('person')
    if not isinstance(person, dict):
        person = O()
    if income is not None:
        person['income'] = income
    if band_extension is not None:
        person['bandExtension'] = band_extension
    if losses_before is not None:
        person['lossesBefore'] = losses_before
    project['person'] = to_o(person)
    return project
