"""Reading exports and saved reviews from disk, and writing results back.

Shared by every command. Files are read the way the app reads a dropped
file, so the same export gives the same deals here and in the browser.
"""

import json
import os
import re
from datetime import datetime

from . import model as wm

EXPORT_EXTENSIONS = ('.csv', '.tsv', '.xlsx', '.xlsm')


class UsageError(Exception):
    """A problem with the command line or the files given, reported without a traceback."""


def export_names(folder):
    """The CSV, TSV and XLSX files in a folder, by name, leaving out hidden and Excel lock files."""
    return sorted(n for n in os.listdir(folder)
                  if n.lower().endswith(EXPORT_EXTENSIONS) and not n.startswith(('.', '~$')))


def expand_paths(paths):
    """Files as given; folders become the CSV, TSV and XLSX files inside them, by name."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            names = export_names(p)
            if not names:
                raise UsageError('%s has no CSV, TSV or XLSX files in it.' % p)
            out.extend(os.path.join(p, n) for n in names)
        elif os.path.isfile(p):
            out.append(p)
        else:
            raise UsageError('%s: no such file or folder.' % p)
    return out


def saved_on(path):
    """The local date the file was last saved, as the app takes it from the browser."""
    return datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d')


def load_file(path, problems):
    """One file on disk as the app's file entries (an .xlsx gives one per sheet)."""
    name = os.path.basename(path)
    lower = name.lower()
    with open(path, 'rb') as f:
        data = f.read()
    saved = saved_on(path)
    if lower.endswith(('.xlsx', '.xlsm')):
        try:
            sheets = wm.read_xlsx(data)
        except ValueError as e:
            problems.append('%s: %s' % (name, e))
            return []
        if not sheets:
            problems.append(name + ' has no sheets with anything in them.')
            return []
        stem = re.sub(r'\.xlsx?m?\Z', '', name, flags=re.IGNORECASE)
        return [{'name': stem + ' (' + s['name'] + ').xlsx' if len(sheets) > 1 else name, 'rows': s['rows'],
                 'lastModified': saved, 'source': name} for s in sheets]
    if lower.endswith('.xls'):
        problems.append(name + ' is an old .xls file. Open it in Excel or Sheets and save it as .xlsx or CSV.')
        return []
    text = wm.decode_text(data)
    if not wm.js_trim(text):
        problems.append(name + ' is empty.')
        return []
    return [{'name': name, 'text': text, 'lastModified': saved, 'source': name}]


def load_paths(paths, problems):
    """Every export in the files and folders given, as file entries."""
    files = []
    for path in expand_paths(paths):
        files.extend(load_file(path, problems))
    return files


def parse_dates(pairs):
    """--date FILE=YYYY-MM-DD options as {base name: date}, like the date boxes in the app."""
    dates = {}
    for p in pairs:
        name, sep, day = p.rpartition('=')
        if not sep or not name.strip():
            raise UsageError('--date needs a file name and a date, such as deals.csv=2026-12-07, not %r.' % p)
        dates[os.path.basename(name.strip())] = iso_arg(day.strip(), '--date')
    return dates


def apply_dates(files, dates):
    """Sets the date each named export was taken; returns the names given that matched no file."""
    used = set()
    for f in files:
        for key in (f.get('source'), f.get('name')):
            if key in dates:
                f['date'] = dates[key]
                used.add(key)
                break
    return sorted(set(dates) - used)


def iso_arg(value, flag):
    """A YYYY-MM-DD date from the command line, or a UsageError."""
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value or '') or not wm.valid_iso(value):
        raise UsageError('%s needs a date written YYYY-MM-DD, not %r.' % (flag, value))
    return value


def parse_rates(pairs):
    """--rate USD=0.79 options as {'USD': 0.79}."""
    rates = {}
    for p in pairs:
        m = re.fullmatch(r'\s*([A-Za-z]{3})\s*=\s*([0-9]*\.?[0-9]+)\s*', p)
        if not m or float(m.group(2)) <= 0:
            raise UsageError('--rate needs a currency and a positive rate, such as USD=0.79, not %r.' % p)
        rates[m.group(1).upper()] = float(m.group(2))
    return rates


def _refuse_constant(name):
    raise ValueError('%s is not JSON' % name)


def read_agreed(text):
    """What a review agreed, from a project saved by the app or an agreed-changes file.

    Returns {'agreed': {...}, 'date': 'YYYY-MM-DD' or None}, or None when the
    text is neither.
    """
    try:
        p = json.loads(text, parse_constant=_refuse_constant)
    except ValueError:
        return None
    if not isinstance(p, dict) or p.get('app') != 'what-moved' or p.get('kind') == 'stage-rates':
        return None
    if not isinstance(p.get('agreed'), dict):
        return None
    saved = p.get('saved') if isinstance(p.get('saved'), str) else ''
    date = wm.valid_iso(p.get('reviewDate')) or wm.valid_iso(p.get('on')) or wm.valid_iso(saved[:10])
    return {'agreed': p['agreed'], 'date': date}


def load_agreed(path):
    """The `agreed` dict of a saved review, or a UsageError saying why it is not one."""
    if not os.path.isfile(path):
        raise UsageError('%s: no such file.' % path)
    with open(path, 'rb') as f:
        text = wm.decode_text(f.read())
    found = read_agreed(text)
    if found is None:
        try:
            wm.read_project(text)
            message = 'This file has nothing agreed in it.'
        except ValueError as e:
            message = str(e)
        raise UsageError('%s: %s' % (os.path.basename(path), message))
    return found['agreed']


def write_text(path, text, bom=False):
    """Writes UTF-8, with a byte order mark when Excel is the likely reader."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, 'wb') as f:
        f.write(wm.utf8_bytes(('\ufeff' if bom else '') + text))
