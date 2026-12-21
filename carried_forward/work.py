"""Work files saved by the browser app: the bridge between the two. Set a
bank's columns once in the app, save your work, and the companion reads every
later statement from that bank the same way. A work file holds the statements
themselves (if they were saved with it), the person's edits, columns set for
single files, and the columns remembered for each bank ("layouts").
"""

import json
import os

from .bytesutil import utf8_decode
from .check import nice_date
from .export import read_work_file
from .jscompat import JS_SPACE, jsre, lower, text, trim, units
from .jsjson import stringify
from .sources import Source, kind_by_name

ROLE_NAMES = {'date': 'Date', 'date2': 'Posted date', 'type': 'Type', 'desc': 'Details', 'out': 'Paid out',
              'in': 'Paid in', 'amount': 'Amount', 'balance': 'Balance', 'ignore': 'Leave out'}


class WorkError(Exception):
    """The work file cannot be used."""


class Work:
    """A work file as read: where it is, its JSON as saved, and the parts the
    companion uses."""

    def __init__(self, path, raw, parsed):
        self.path = path
        self.raw = raw
        self.files = parsed['files']
        self.edits = parsed['edits']
        self.columns = parsed['columns'] if isinstance(parsed['columns'], dict) else {}
        self.layouts = parsed['layouts'] if isinstance(parsed['layouts'], dict) else {}


def load_work(path):
    """Reads a work file saved by the browser app (or by this companion)."""
    try:
        with open(path, 'rb') as fh:
            data = fh.read()
    except OSError as e:
        if os.path.isdir(path):
            raise WorkError('%s is a folder; give the work file itself (a .json file saved from the app).' % path)
        words = e.strerror or 'unknown error'
        raise WorkError('%s could not be opened: %s.' % (path, words[:1].lower() + words[1:]))
    txt = text(utf8_decode(data)).lstrip('\ufeff')
    parsed = read_work_file(txt)
    if parsed is None:
        raise WorkError('%s is not a Carried forward work file (save one from the app with "Save your work to reopen '
                        'later").' % path)
    try:
        raw = json.loads(txt)
    except ValueError:
        raw = {}
    return Work(path, raw, parsed)


def work_sources(work):
    """The statements saved inside a work file, as Sources: PDFs, and bank
    downloads (CSV, OFX, QIF), each to be read by its kind."""
    out = []
    for f in work.files:
        name = units(f.get('name') or 'statement.pdf')
        where = '%s: %s' % (work.path, text(name))
        if not f.get('bytes'):
            out.append(Source(name, where, code='work', message='This statement was saved in the work file without '
                                                                 'its contents, so it cannot be read from there.'))
        else:
            kind = 'data' if kind_by_name(text(name), f['bytes']) == 'data' else 'pdf'
            out.append(Source(name, where, data=f['bytes'], top=work.path, kind=kind))
    return out


# ---- remembered layouts ---------------------------------------------------------------

def _points(x):
    return ('%.1f' % x).rstrip('0').rstrip('.') + ' pt'


def describe_columns(columns):
    """A layout's columns in plain English, one line each."""
    lines = []
    for c in columns:
        role = ROLE_NAMES.get(c.get('role'), c.get('role') or 'Leave out')
        x0, x1 = c.get('x0'), c.get('x1')
        if x0 is None and x1 is None:
            where = 'the whole width of the page'
        elif x0 is None:
            where = 'up to ' + _points(x1) + ' from the left'
        elif x1 is None:
            where = 'from ' + _points(x0) + ' to the right edge'
        else:
            where = 'from ' + _points(x0) + ' to ' + _points(x1)
        lines.append('%s: %s' % (role, where))
    return lines


def describe_layouts(work):
    """Every remembered bank and its columns, as lines of text."""
    if not work.layouts:
        return ['No banks\u2019 columns are remembered in %s.' % work.path]
    out = []
    for key, lay in work.layouts.items():
        if not isinstance(lay, dict):
            continue
        who = lay.get('issuer') or key
        saved = lay.get('saved')
        set_on = ''
        if isinstance(saved, str) and _ISO.search(saved):
            set_on = ', set on ' + nice_date(saved)
        out.append('%s (kept as "%s")%s:' % (who, key, set_on))
        cols = lay.get('columns') if isinstance(lay.get('columns'), list) else []
        out.extend('  ' + line for line in describe_columns([c for c in cols if isinstance(c, dict)]))
        if not cols:
            out.append('  (no columns)')
    return out


_NOT_KEY = jsre('[^a-z0-9\\u00c0-\\u024f]+')
_ISO = jsre('^\\d{4}-\\d{2}-\\d{2}')


def _normal(name):
    return trim(_NOT_KEY.sub(' ', lower(units(name or '')).replace('&', ' and ')))


def find_layout(work, bank):
    """The key of the remembered layout a bank name means, or None. The name may
    be the bank's name as shown or the name it is kept under, in any case."""
    want = _normal(bank)
    for key, lay in work.layouts.items():
        names = {_normal(key), lower(key.strip(JS_SPACE))}
        if isinstance(lay, dict) and lay.get('issuer'):
            names.add(_normal(lay['issuer']))
        if want in names:
            return key
    return None


def forget_layout(work, key):
    """Writes the work file back without one bank's remembered columns. Every
    other part of the file is kept as it was."""
    raw = work.raw if isinstance(work.raw, dict) else {}
    layouts = raw.get('layouts') if isinstance(raw.get('layouts'), dict) else {}
    layouts.pop(key, None)
    raw['layouts'] = layouts
    work.layouts.pop(key, None)
    tmp = work.path + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(stringify(raw).encode('utf-8', 'surrogatepass'))
    os.replace(tmp, work.path)
