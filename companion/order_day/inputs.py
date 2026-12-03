"""Finding and reading the files given on the command line.

Everything here is about getting text off the disk the way the browser app gets it
from a dropped file: folders are opened one level deep, text is read as UTF-8 (with a
fallback for files saved by older Windows programs), and each file keeps the name the
model and the plan file know it by.
"""

import datetime
import json
import os
import zipfile

from . import model as M

# Extensions read from a folder. A file named on the command line is read whatever it is called.
TEXT_EXTENSIONS = ('.csv', '.tsv', '.txt')
WORKBOOK_EXTENSIONS = ('.xlsx', '.xlsm')
SPREADSHEET_EXTENSIONS = ('.xls', '.numbers', '.ods')

# Settings the model knows, plus the two the app keeps alongside them.
KNOWN_SETTINGS = set(M.DEFAULTS) | {'overrides', 'extraAdjustments'}


class InputError(Exception):
    """A problem with what was typed or given, explained in plain words (no traceback)."""


# ----- text from bytes ---------------------------------------------------------

def decode_bytes(raw):
    """Turn a file's bytes into text, returning (text, note).

    UTF-8 is tried first. Files that are not valid UTF-8 are usually from Windows
    programs, so they are read as Windows text (cp1252) and the note says so. A
    byte-order mark is dropped, as a browser drops it.
    """
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16', errors='replace'), 'read as UTF-16 (Excel\'s "Unicode text")'
    try:
        text = raw.decode('utf-8')
        note = ''
    except UnicodeDecodeError:
        text = raw.decode('cp1252', errors='replace')
        if M.looks_binary(text):
            # not text at all (control characters throughout): the model explains that when it reads it
            return raw.decode('utf-8', errors='replace'), ''
        note = 'not valid UTF-8, so read as Windows text (cp1252)'
    if text[:1] == '\ufeff':
        text = text[1:]
    return text, note


def read_text_file(path):
    """Read one file from disk as text, returning (text, note). Raises InputError if it cannot be opened."""
    try:
        with open(path, 'rb') as fh:
            raw = fh.read()
    except IsADirectoryError:
        raise InputError(path + ' is a folder, not a file.')
    except PermissionError:
        raise InputError('Not allowed to read ' + path + ' (check its permissions).')
    except OSError as e:
        raise InputError('Could not read ' + path + ': ' + (e.strerror or str(e)) + '.')
    return decode_bytes(raw)


# ----- gathering files from paths -------------------------------------------------

def unique_name(name, taken):
    """The app's rule for a second file with the same name: "sales.csv" becomes "sales (2).csv"."""
    if name not in taken:
        return name
    stem, ext = os.path.splitext(name)
    k = 2
    while stem + ' (' + str(k) + ')' + ext in taken:
        k += 1
    return stem + ' (' + str(k) + ')' + ext


def _is_plan_file(path):
    """Whether a .json file is a plan saved by the app."""
    try:
        text, _ = read_text_file(path)
    except InputError:
        return False
    return 'error' not in M.read_project(text)


def _folder_entries(folder, notes):
    """The files to read from a folder (one level deep), with a note for everything skipped."""
    try:
        names = sorted(os.listdir(folder), key=lambda n: (n.lower(), n))
    except OSError as e:
        raise InputError('Could not open the folder ' + folder + ': ' + (e.strerror or str(e)) + '.')
    picked = []
    for n in names:
        full = os.path.join(folder, n)
        if n.startswith('.'):
            continue  # hidden files such as .DS_Store
        if os.path.isdir(full):
            notes.append('Skipped the folder ' + full + ' (folders inside folders are not opened; '
                         'name it on its own to include it).')
            continue
        ext = os.path.splitext(n)[1].lower()
        if ext in TEXT_EXTENSIONS or ext in WORKBOOK_EXTENSIONS:
            picked.append(full)
        elif ext in SPREADSHEET_EXTENSIONS:
            notes.append('Skipped ' + full + ': it is an older spreadsheet format. Save it as .xlsx or CSV and put '
                         'that in the folder.')
        elif ext == '.json' and _is_plan_file(full):
            notes.append('Skipped ' + full + ': it is a saved plan. To start from it, give it to plan with '
                         '--plan-file.')
        else:
            notes.append('Skipped ' + full + ' (only .csv, .tsv, .txt and .xlsx files are read from a folder).')
    return picked


def expand_paths(paths, notes, exclude=()):
    """Turn files and folders into a list of file paths, in the order given, each once."""
    out = []
    seen = set(os.path.realpath(p) for p in exclude)
    for p in paths:
        if not os.path.exists(p):
            raise InputError('Cannot find ' + p + '. Check the name and the folder you are in.')
        if os.path.isdir(p):
            found = _folder_entries(p, notes)
            if not found:
                notes.append('No .csv, .tsv, .txt or .xlsx files in the folder ' + p + '.')
        else:
            if os.path.splitext(p)[1].lower() in SPREADSHEET_EXTENSIONS:
                notes.append('Skipped ' + p + ': it is an older spreadsheet format. Save it as .xlsx or CSV (File, '
                             'Save as) and give that instead.')
                continue
            found = [p]
        for f in found:
            real = os.path.realpath(f)
            if real in seen:
                continue
            seen.add(real)
            out.append(f)
    return out


def read_workbook(path, names, notes):
    """Each sheet of an Excel workbook with anything in it, as CSV text the model reads."""
    try:
        with open(path, 'rb') as fh:
            book = M.xlsx_sheets(M.read_xlsx_parts(fh.read()))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        notes.append('Could not open ' + path + ' as an Excel workbook (' + str(e) + '). Save it again, or save it '
                     'as CSV. It is left out.')
        return []
    if 'error' in book:
        notes.append(os.path.basename(path) + ': ' + book['error'] + ' It is left out.')
        return []
    out = []
    for sheet, name in zip(book['sheets'], M.sheet_file_names(os.path.basename(path), book['sheets'])):
        name = unique_name(name, names)
        names.add(name)
        out.append({'name': name, 'text': sheet['text'], 'path': path, 'encodingNote': None})
    return out


def gather(paths, notes, exclude=(), taken=None):
    """Read every file the paths point to: a list of {name, text, path, encodingNote}.

    Files that cannot be read are skipped with a note rather than stopping the run;
    a path that does not exist at all stops it, since that is usually a typing slip.
    """
    files = []
    names = set(taken or ())
    for path in expand_paths(paths, notes, exclude):
        if os.path.splitext(path)[1].lower() in WORKBOOK_EXTENSIONS:
            files.extend(read_workbook(path, names, notes))
            continue
        try:
            text, note = read_text_file(path)
        except InputError as e:
            notes.append(str(e) + ' It is left out.')
            continue
        name = unique_name(os.path.basename(path), names)
        names.add(name)
        if note:
            notes.append(name + ': ' + note + '.')
        files.append({'name': name, 'text': text, 'path': path, 'encodingNote': note})
    return files


# ----- reading files the way the model does ---------------------------------------

def today_number():
    """Today's day number, as the app passes it to the model."""
    d = datetime.date.today()
    return M.day_number(d.year, d.month, d.day)


def file_options(files):
    """The model's fileOptions from the app's file records: the kind and columns the person chose."""
    out = {}
    for f in files:
        kind = f.get('kind')
        ignored = bool(f.get('ignored')) or kind == 'ignore'
        out[f['name']] = {'kind': None if kind == 'ignore' else kind or None, 'mapping': f.get('mapping') or None,
                          'ignored': ignored}
    return out


def read_all(files, year_hint, options=None):
    """Read every file with the model's read_file, as run() does, keeping the encoding notes."""
    options = options or {}
    out = []
    for f in files:
        fo = options.get(f['name']) or {}
        r = M.read_file(f['name'], f['text'], {'kind': fo.get('kind'), 'mapping': fo.get('mapping'),
                                               'yearHint': year_hint})
        if fo.get('ignored'):
            r['ignored'] = True
        r['encodingNote'] = f.get('encodingNote') or ''
        out.append(r)
    return out


def usable(read, kind):
    """The files of a kind the model could use: recognised, not left out, with at least one row used."""
    return [f for f in read if f.get('kind') == kind and not f.get('error') and not f.get('ignored')
            and f.get('rowsUsed', 0) > 0]


# ----- plan files and settings --------------------------------------------------

def load_plan_file(path):
    """A plan saved by the browser app: {files, choices, settings, savedAt}."""
    if not os.path.isfile(path):
        raise InputError('Cannot find the plan file ' + path + '.')
    text, _ = read_text_file(path)
    p = M.read_project(text)
    if p.get('error'):
        raise InputError(path + ': ' + p['error'])
    files = []
    for f in p['files']:
        files.append({'name': f['name'], 'text': f['text'], 'kind': f.get('kind') or None,
                      'mapping': f.get('mapping') or None, 'ignored': bool(f.get('ignored')), 'path': None,
                      'encodingNote': ''})
    choices = p['choices'] if isinstance(p['choices'], dict) else {}
    settings = p['settings'] if isinstance(p['settings'], dict) else {}
    return {'files': files, 'choices': choices, 'settings': settings, 'savedAt': p.get('savedAt') or ''}


def add_files(saved, new, notes):
    """Add files from the command line to a saved plan's files. A new file with the same
    name replaces the saved one's text but keeps the kind and columns chosen for it."""
    out = [dict(f) for f in saved]
    at = {f['name']: i for i, f in enumerate(out)}
    for f in new:
        if f['name'] in at:
            old = out[at[f['name']]]
            notes.append(f['name'] + ' replaces the copy saved in the plan file.')
            out[at[f['name']]] = dict(f, kind=old.get('kind'), mapping=old.get('mapping'), ignored=old.get('ignored'))
        else:
            at[f['name']] = len(out)
            out.append(dict(f))
    return out


def _as_level(v, where, notes):
    """A service level as the model wants it (0.95), accepting 95 or "95%" too."""
    if isinstance(v, str):
        v = v.strip().rstrip('%').strip()
        try:
            v = float(v)
        except ValueError:
            raise InputError(where + ' should be a share such as 0.95, not "' + v + '".')
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(where + ' should be a share such as 0.95.')
    if 1 < v < 100:
        notes.append(where + ' read as ' + str(v) + '%.')
        v = v / 100
    if not 0.5 <= v < 1:
        raise InputError(where + ' should be between 0.5 and 0.995 (for example 0.95 for 95%).')
    return v


def load_settings(path, notes):
    """Settings from a JSON file, checked: {"serviceLevel": 0.95, "categoryService": {"Fresh": 0.85}, ...}."""
    if not os.path.isfile(path):
        raise InputError('Cannot find the settings file ' + path + '.')
    text, _ = read_text_file(path)
    try:
        obj = json.loads(text)
    except ValueError as e:
        raise InputError(path + ' is not valid JSON (' + str(e) + ').')
    if not isinstance(obj, dict):
        raise InputError(path + ' should hold one JSON object, such as {"serviceLevel": 0.9}.')
    if obj.get('app') == 'order-day' and 'files' in obj:
        raise InputError(path + ' is a saved plan, not a settings file: give it with --plan-file instead.')
    out = {}
    for k, v in obj.items():
        if k not in KNOWN_SETTINGS:
            notes.append('The setting "' + k + '" in ' + os.path.basename(path) + ' is not one Order day knows, '
                         'so it is ignored.')
            continue
        out[k] = v
    if 'serviceLevel' in out:
        out['serviceLevel'] = _as_level(out['serviceLevel'], 'serviceLevel', notes)
    if 'categoryService' in out:
        cs = out['categoryService']
        if not isinstance(cs, dict):
            raise InputError('categoryService should map categories to levels, such as {"Fresh": 0.85}.')
        out['categoryService'] = {c: _as_level(v, 'categoryService for ' + c, notes) for c, v in cs.items()}
    if 'planDate' in out and out['planDate'] and M.parse_iso_day(str(out['planDate'])) is None:
        raise InputError('planDate in ' + path + ' should be a date written as YYYY-MM-DD.')
    return out


def parse_date_option(text):
    """The --date option: a day number, or InputError with a plain explanation."""
    z = M.parse_iso_day(text or '')
    if z is None:
        raise InputError('The date "' + str(text) + '" is not a real date written as YYYY-MM-DD, '
                         'for example 2026-12-03.')
    return z
