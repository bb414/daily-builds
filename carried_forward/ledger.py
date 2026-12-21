"""A running ledger: one CSV that grows as statements arrive. New rows are
added at the end; rows already in it are left alone, so running it again
on the same statements adds nothing.

The ledger uses the plain spreadsheet layout with a final Row ID column. A
row is already there when its Row ID is, with the same date, details, amounts
and balance (a re-downloaded copy of the same file). A payment that also sits
on an overlapping statement already in the ledger, with the same date,
details, amounts, balance and account, is recognised and left out, as the
browser app does when it joins overlapping statements.

watch keeps a small record beside the ledger (LEDGER.watch.json) of the files
it has read, so each pass reads only new or changed ones.
"""

import csv
import json
import os
import re
import time

from .book import export_rows, make_book
from .export import PRESETS, csv_cell, uk_date
from .jscompat import clean_text, js_str, squash, upper
from .sources import find_files, gather, read_sources

HEADER = PRESETS['plain']['header'] + ['Row ID']
SIGNATURE_COLUMNS = ['Date', 'Description', 'Money out', 'Money in', 'Balance', 'Account']
_UK_DATE = re.compile(r'^(\d{2})/(\d{2})/(\d{4})$')


class LedgerError(Exception):
    """The ledger file cannot be used (not one this tool made, or unreadable)."""


def _signature(cells):
    """What identifies a payment across statements: date, details, amounts,
    balance and account."""
    out = []
    for name, value in zip(SIGNATURE_COLUMNS, cells):
        value = value or ''
        if name == 'Date':
            m = _UK_DATE.match(value)
            if m:
                value = '%s-%s-%s' % (m.group(3), m.group(2), m.group(1))
        elif name == 'Description':
            value = squash(upper(value))
        out.append(value)
    return tuple(out)


def read_ledger(path):
    """The rows already in a ledger as (Row ID, signature) pairs, or None when
    the file does not exist yet (or is empty)."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    try:
        with open(path, encoding='utf-8-sig', newline='') as fh:
            rows = list(csv.reader(fh))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise LedgerError('%s could not be read as a CSV file (%s).' % (path, e))
    if not rows:
        return None
    head = rows[0]
    if 'Row ID' not in head:
        raise LedgerError('%s is not a ledger made by this tool: it has no Row ID column. Give a new file name, '
                          'or the ledger you made before.' % path)
    rid_at = head.index('Row ID')
    cols = [head.index(c) if c in head else None for c in SIGNATURE_COLUMNS]
    out = []
    for r in rows[1:]:
        if not r or len(r) <= rid_at:
            continue
        cells = [r[i] if (i is not None and i < len(r)) else '' for i in cols]
        out.append((r[rid_at], _signature(cells)))
    return out


def _cells(r, iso_dates):
    date = (lambda d: d or '') if iso_dates else uk_date
    return [js_str(c) for c in PRESETS['plain']['row'](r, date)]


class LedgerResult:
    def __init__(self):
        self.added = 0
        self.already = 0
        self.overlap = 0
        self.created = False


def add_to_ledger(statements, path, iso_dates=False, edits=None):
    """Appends the statements' new rows to the ledger at path (creating it if
    needed) and says how many were added and skipped. edits are the
    person's corrections from a work file."""
    existing = read_ledger(path)
    res = LedgerResult()
    by_id = {}
    by_sig = {}
    for rid, sig in existing or []:
        by_id.setdefault(rid, set()).add(sig)
        by_sig.setdefault(sig, set()).add(rid.split('-')[0])
    book = make_book(statements, edits)
    lines = []
    for r in export_rows(book):
        cells = _cells(r, iso_dates)
        rid = clean_text(r['id'])
        sig = _signature([clean_text(cells[i]) for i in (0, 2, 3, 4, 5, 6)])
        if sig in by_id.get(rid, ()):
            res.already += 1
            continue
        key = rid.split('-')[0]
        if any(k != key for k in by_sig.get(sig, ())):
            res.overlap += 1
            continue
        lines.append(','.join(csv_cell(c) for c in cells + [r['id']]))
        res.added += 1
    if existing is None:
        res.created = True
        body = '\ufeff' + ','.join(csv_cell(h) for h in HEADER) + '\r\n' + ''.join(l + '\r\n' for l in lines)
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        with open(path, 'wb') as fh:
            fh.write(clean_text(body).encode('utf-8'))
    elif lines:
        with open(path, 'rb') as fh:
            fh.seek(0, os.SEEK_END)
            ends_cleanly = True
            if fh.tell():
                fh.seek(-1, os.SEEK_END)
                ends_cleanly = fh.read(1) in (b'\n', b'\r')
        with open(path, 'ab') as fh:
            fh.write(clean_text(('' if ends_cleanly else '\r\n') + ''.join(l + '\r\n' for l in lines)).encode('utf-8'))
    return res


# ---- watching a folder -------------------------------------------------------------

def state_path(ledger):
    return ledger + '.watch.json'


def _load_state(path):
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        return data.get('files', {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(path, files):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'about': 'Files carried_forward watch has already added to the ledger beside this file.',
                   'files': files}, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _stamp(path):
    s = os.stat(path)
    return [s.st_size, s.st_mtime_ns]


class Watcher:
    """Polls a folder and adds new or changed statements to a ledger. A file is
    read once its size and time have stayed the same for one whole poll (so a
    download still being written is left until it finishes), or straight away
    with settle=False."""

    def __init__(self, folder, ledger, password='', iso_dates=False, say=print, work=None):
        self.folder = folder
        self.work = work
        self.ledger = ledger
        self.password = password
        self.iso_dates = iso_dates
        self.say = say
        self.state_file = state_path(ledger)
        self.done = _load_state(self.state_file)
        self.pending = {}
        self.reported = {}
        self.read_any = False

    def poll(self, settle=True):
        """One pass. Returns (statements read, LedgerResult or None, problems)."""
        files, _ = find_files([self.folder])
        current = {}
        for f in files:
            try:
                current[os.path.relpath(f, self.folder)] = _stamp(f)
            except OSError:
                continue
        due = []
        for rel, stamp in sorted(current.items()):
            if self.done.get(rel) == stamp or self.reported.get(rel) == stamp:
                continue
            if not settle or self.pending.get(rel) == stamp:
                due.append(rel)
            else:
                self.pending[rel] = stamp
        self.done = {k: v for k, v in self.done.items() if k in current}
        if not due:
            return [], None, []
        g = gather([os.path.join(self.folder, rel) for rel in due])
        w = self.work
        sts = read_sources(g.sources, self.password, w.columns if w else None, w.layouts if w else None)
        result = add_to_ledger(sts, self.ledger, self.iso_dates, w.edits if w else None)
        problems = [st for st in sts if st['problem']]
        bad = {os.path.relpath(st['top'], self.folder) for st in problems if st.get('top')}
        for rel in due:
            self.pending.pop(rel, None)
            if rel in bad:
                self.reported[rel] = current[rel]
            else:
                self.done[rel] = current[rel]
        _save_state(self.state_file, self.done)
        return sts, result, problems

    def run(self, every=60.0, once=False):
        while True:
            sts, result, problems = self.poll(settle=not once)
            if result is not None:
                self.read_any = True
                when = time.strftime('%H:%M:%S')
                self.say('%s  read %d statement%s: added %d row%s to %s%s.' % (
                    when, len(sts), '' if len(sts) == 1 else 's', result.added, '' if result.added == 1 else 's',
                    self.ledger, _skipped_words(result)))
                for st in problems:
                    self.say('          %s: %s' % (clean_text(st['fileName']), clean_text(st['message'])))
            if once:
                return 1 if problems else 0
            time.sleep(every)


def _skipped_words(result):
    bits = []
    if result.already:
        bits.append('%d already there' % result.already)
    if result.overlap:
        bits.append('%d also on an overlapping statement already in it' % result.overlap)
    return ' (skipped ' + ', '.join(bits) + ')' if bits else ''

