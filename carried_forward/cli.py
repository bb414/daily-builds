"""The command line: python3 -m carried_forward COMMAND ...

    convert  turn statements into a spreadsheet, a workbook or a money-app file
    check    say whether each statement agrees with its own balances and totals
    ledger   add new rows to a running ledger CSV, skipping ones already there
    watch    keep a ledger up to date from a folder of downloads
    split    write one file per tax year, month or calendar year
    report   write a printable HTML check report
    layouts  list (or forget) the banks' columns remembered in a work file
    dump     print what was read as JSON, in the shape of tests/js/dump.js

Statements may be given as files, folders (searched all the way down for
.pdf and .zip files and for bank downloads: .csv, .tsv, .ofx, .qfx and .qif)
or zips. A download is joined on to the PDF statements of the same account,
so older PDFs and a recent download make one continuous run of rows.
--work FILE uses a work file saved by the browser app: the columns set there
for each bank (and for single files) and the corrections made there, and its
statements if no others are given.

convert and split write the spreadsheet layouts (plain and signed) and the
workbook with every account in one file; the import layouts (xero,
quickbooks, freeagent and ynab), OFX and QIF are written one file per
account, as accounts and money apps import one bank account at a time.

--jobs N reads the statements in N processes at once (0: one for each
processor), with the same output as one. Progress (the file being read when
there are more than three, the page when a file has more than ten, and how
long reading took) goes to standard error only; --quiet turns it off.

Exit codes: 0 when all went well; 1 when check finds a statement that
disagrees, is incomplete or could not be read, when ledger or watch meets a
file that could not be read, or when there was nothing to write or it could
not be written (convert, split and report still write what they can, and list
the files they could not read); 2 when the command itself was wrong.
"""

import argparse
import datetime
import os
import re
import sys

from . import __version__
from .book import export_rows, ledger_for, make_book
from .check import nice_date
from .dump import dump
from .export import export_name, safe_name, to_csv, to_ofx, to_qif, to_xlsx, verdict_words
from .jscompat import clean_text
from .ledger import LedgerError, Watcher, add_to_ledger, folder_not_ledger
from .progress import Progress
from .report import build_report, joins_up
from .sources import Gathered, gather, passed_over, read_sources
from .values import money, valid_date
from .work import WorkError, describe_layouts, find_layout, forget_layout, load_work, work_sources

FORMATS = ['plain', 'signed', 'xero', 'quickbooks', 'freeagent', 'ynab', 'xlsx', 'ofx', 'qif']
# accounts and money apps import one bank account at a time: one file each
ONE_PER_ACCOUNT = ('xero', 'quickbooks', 'freeagent', 'ynab', 'ofx', 'qif')
GOOD = ('agrees', 'fixed')
KIND_WORDS = {'current': 'current account', 'savings': 'savings account', 'card': 'credit card'}

WORK_HELP = ('a work file saved by the browser app ("Save your work to reopen later"): the columns set there for each '
             'bank and for single files are used, and the corrections made there are applied')
PASSWORD_HELP = ('password for locked statements (used for every file). As a convenience for the bundled samples '
                 'only, a file whose name contains "password is X" is tried with X.')


class UsageError(Exception):
    """The command was given something it cannot use."""


class WriteError(Exception):
    """A file or folder could not be written; says why in plain words."""

    def __init__(self, path, err):
        super().__init__('Could not write %s: %s.' % (path, why_not_written(path, err)))


def why_not_written(path, err):
    """Why writing path failed, in plain words: a file in the way of a folder,
    no permission, or what the system said."""
    p = path
    while True:
        parent = os.path.dirname(p)
        if not parent or parent == p:
            break
        p = parent
        if os.path.exists(p):
            if not os.path.isdir(p):
                return '%s is a file, not a folder' % p
            break
    if os.path.isdir(path):
        return 'it is a folder'
    if isinstance(err, FileExistsError):
        return 'it is a file, not a folder'
    if isinstance(err, PermissionError):
        return 'permission was refused'
    words = err.strerror or str(err)
    return words[:1].lower() + words[1:]


def say(s=''):
    print(clean_text(s))


# ---- shared steps ----------------------------------------------------------------------

def open_work(args):
    """The work file given with --work, or None."""
    path = getattr(args, 'work', None)
    if not path:
        return None
    try:
        return load_work(path)
    except WorkError as e:
        raise UsageError(str(e))


def progress_for(args):
    """The progress reporter for this command (one per run)."""
    if getattr(args, 'progress', None) is None:
        args.progress = Progress(quiet=getattr(args, 'quiet', False))
    return args.progress


def load(paths, password, raw=False, work=None, leave_out=(), args=None):
    """Finds and reads the statements: from the paths given or, with none, from
    the work file. Returns (what was gathered, the statements in order). args
    gives --jobs and --quiet, when the command has them."""
    if not paths and work is not None:
        g = Gathered()
        g.sources = work_sources(work)
        if not g.sources:
            raise UsageError('%s holds no statements; give the statements’ files or folders as well.' % work.path)
    else:
        if not paths:
            raise UsageError('Give the statements to read: files, folders or zips (or --work with a work file that '
                             'holds them).')
        g = gather(paths, raw, leave_out)
        if g.missing:
            raise UsageError('No such file or folder: ' + ', '.join(g.missing))
        if not g.sources:
            sheets, others = passed_over(paths)
            raise UsageError('No statements (PDFs or bank downloads) or zips were found in ' + ', '.join(paths) + '.'
                             + (' Spreadsheet workbooks are not read (%s): save them as CSV first.' % _some(sheets)
                                if sheets else '')
                             + (' Other files there were passed over (%s).' % _some(others) if others else '')
                             + (' Left out: %s.' % _some(['%s (%s)' % (os.path.basename(w), why)
                                                          for w, why in g.skipped]) if g.skipped else ''))
    columns = work.columns if work is not None else None
    layouts = work.layouts if work is not None else None
    jobs = getattr(args, 'jobs', 1)
    progress = progress_for(args) if args is not None else None
    return g, read_sources(g.sources, password, columns, layouts, jobs, progress, own_words=not raw)


def _some(names):
    """Up to three names, and how many more."""
    return ', '.join(names[:3] + (['and %d more' % (len(names) - 3)] if len(names) > 3 else []))


def edits_of(work):
    return work.edits if work is not None else None


def settled(sts, book):
    """The statements in the order given, each as the book holds it (with the
    person's corrections from the work file applied and checked again)."""
    good = iter(book['statements'])
    return [st if st['problem'] else next(good) for st in sts]


def describe_account(st):
    acc = st.get('account') or {}
    who = (acc.get('issuer') or 'Account') + (' ' + acc['label'] if acc.get('label') else '')
    kind = KIND_WORDS.get(acc.get('kind'))
    return who + (' (' + kind + ')' if kind else '')


def describe_period(p):
    if not p:
        return 'no dates found'
    if p.get('start') and p.get('end'):
        return nice_date(p['start']) + ' to ' + nice_date(p['end'])
    return 'up to ' + nice_date(p.get('end'))


def problem_words(st):
    """Why a statement was not read, with a pointer to the browser app where
    the remedy (setting columns by hand) can only be done there."""
    words = st['message']
    if st['problem'] == 'no-table' and words.endswith('page map.'):
        words += ' Do that in the browser app, save your work there, and give the work file here with --work.'
    return words


def summary_line(st):
    """One line for a statement: what it is and whether it agrees."""
    name = st['fileName']
    if st['problem']:
        return '%s: not read. %s' % (name, problem_words(st))
    return '%s: %s, %s. %s.' % (name, describe_account(st), describe_period(st['period']), verdict_words(st))


def report_skipped(g):
    for where, why in g.skipped:
        say('%s: skipped, %s.' % (where, why))


def parse_dates(args):
    date_from, date_to = args.date_from, args.date_to
    for label, v in (('--from', date_from), ('--to', date_to)):
        if v is not None:
            m = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', v)
            if not m or not valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3))):
                raise UsageError('%s needs a date written as YYYY-MM-DD, such as 2026-04-06 (got %s).' % (label, v))
    if args.tax_year is not None:
        if date_from or date_to:
            raise UsageError('Give either --tax-year or --from/--to, not both.')
        y = args.tax_year
        date_from, date_to = '%d-04-06' % y, '%d-04-05' % (y + 1)
    if date_from and date_to and date_from > date_to:
        raise UsageError('--from (%s) is after --to (%s).' % (date_from, date_to))
    return date_from, date_to


def format_for(args, out):
    if args.format:
        return args.format
    ext = os.path.splitext(out or '')[1].lower()
    return {'.xlsx': 'xlsx', '.ofx': 'ofx', '.qif': 'qif'}.get(ext, 'plain')


def make_folder(path):
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        raise WriteError(path, e)


def write_bytes(path, data):
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, 'wb') as fh:
            fh.write(data)
    except OSError as e:
        raise WriteError(path, e)


def encode_text(s):
    return clean_text(s).encode('utf-8')


def make_files(book, rows, fmt, keys, date_from, date_to, iso_dates, name_for=None):
    """The files for one export: [(name, bytes, rows in it)]. name_for(ext,
    keys) gives a file name; by default the browser app's names are used."""
    def name(ext, ks):
        if name_for:
            return name_for(ext, ks)
        return export_name(book, ks, date_from, date_to, ext)

    if fmt == 'xlsx':
        return [(name('xlsx', keys), to_xlsx(rows, book), len(rows))]
    if fmt in ONE_PER_ACCOUNT:
        files = []
        for a in book['accounts']:
            if keys is not None and a['key'] not in keys:
                continue
            mine = [r for r in rows if r['account'] == a['key']]
            if not mine:
                continue
            acct = a['statements'][0]['account']
            if fmt == 'ofx':
                txt = to_ofx(mine, acct, datetime.date.today().isoformat(), ledger_for(a, date_to))
                file_name = name('ofx', [a['key']])
            elif fmt == 'qif':
                txt = to_qif(mine, acct)
                file_name = name('qif', [a['key']])
            else:
                txt = to_csv(mine, fmt)
                file_name = name('csv', [a['key']])
                if not name_for:
                    file_name = file_name[:-4] + '-' + fmt + '.csv'
            files.append((file_name, encode_text(txt), len(mine)))
        return files
    base = name('csv', keys)
    if fmt != 'plain' and not name_for:
        base = base[:-4] + '-' + fmt + '.csv'
    return [(base, encode_text(to_csv(rows, fmt, iso_dates=iso_dates)), len(rows))]


# ---- commands --------------------------------------------------------------------------

def cmd_convert(args):
    fmt = format_for(args, args.out)
    date_from, date_to = parse_dates(args)
    work = open_work(args)
    g, sts = load(args.paths, args.password, work=work, args=args)
    report_skipped(g)
    book = make_book(sts, edits_of(work))
    for st in settled(sts, book):
        say(summary_line(st))
    rows = export_rows(book, None, date_from, date_to)
    if not rows:
        say('No rows to write%s.' % (' between those dates' if (date_from or date_to) else ''))
        return 1
    files = make_files(book, rows, fmt, None, date_from, date_to, args.iso_dates)
    out = args.out
    written = []
    if len(files) > 1 or os.path.isdir(out):
        if os.path.exists(out) and not os.path.isdir(out):
            raise UsageError('%s is a file, but these %d files need a folder: give a folder with -o.' % (out, len(files)))
        if not os.path.exists(out) and os.path.splitext(out)[1]:
            raise UsageError('%s looks like a file name, but there are %d accounts and %s gives one file for each '
                             '(accounts and money apps import one account at a time): give a folder with -o instead.'
                             % (out, len(files), fmt))
        make_folder(out)
        for name, data, n in files:
            path = os.path.join(out, clean_text(name))
            write_bytes(path, data)
            written.append((path, n))
    else:
        write_bytes(out, files[0][1])
        written.append((out, files[0][2]))
    n_acc = len({r['account'] for r in rows})
    n_st = len({r['statement'] for r in rows})
    for path, n in written:
        say('Wrote %d row%s to %s.' % (n, '' if n == 1 else 's', path))
    say('Total: %d row%s from %d statement%s (%d account%s), %s.' % (
        len(rows), '' if len(rows) == 1 else 's', n_st, '' if n_st == 1 else 's', n_acc, '' if n_acc == 1 else 's',
        _dates_of(rows)))
    _warn(rows, book)
    if book['problems']:
        n = len(book['problems'])
        say('%d file%s could not be read (listed above).' % (n, '' if n == 1 else 's'))
    return 0


def _dates_of(rows):
    ds = sorted(r['date'] for r in rows if r['date'])
    if not ds:
        return 'no dates'
    return nice_date(ds[0]) + ' to ' + nice_date(ds[-1])


def _warn(rows, book):
    """After writing: the rows that disagree with the bank's balance, and the
    statements that need a look (rows or their own totals that disagree, or
    part of the statement missing), counted apart."""
    bad = len([r for r in rows if r['check']['status'] == 'mismatch'])
    look = book['counts']['statementsToLook']
    words = []
    if bad:
        words.append('%d row%s disagree%s with the bank\u2019s balance; %s marked in the Check column.' % (
            bad, '' if bad == 1 else 's', 's' if bad == 1 else '', 'it is' if bad == 1 else 'they are'))
    if look:
        words.append('%d statement%s need%s a look: rows or totals that disagree, or part of a statement missing.' % (
            look, '' if look == 1 else 's', 's' if look == 1 else ''))
    if words:
        say(' '.join(words) + ' Run check to see why.')


def statement_problems(st, card, carried=False):
    """The problems with one statement, as sentences."""
    out = []
    if st['problem']:
        return [st['message']]
    checks = st.get('checks') or {}
    for m in checks.get('mismatches') or []:
        # a card's payments checked together against its new balance name no
        # row, so no page is given either
        out.append(m['text'] if m.get('rows') == [] else 'Page %s: %s' % (m['page'], m['text']))
    for t in checks.get('totals') or []:
        if not t['ok']:
            out.append('%s: the statement says %s but the rows add up to %s (a difference of %s).' % (
                t['label'], _figure(t['printed'], t['key'], card), _figure(t['worked'], t['key'], card),
                money(abs(t['printed'] - t['worked']))))
    missing = checks.get('missing')
    if missing:
        bits = []
        if missing.get('in'):
            bits.append(money(missing['in']) + ' paid in')
        if missing.get('out'):
            bits.append(money(missing['out']) + ' paid out')
        if bits:
            out.append('Part of the statement is not in this file: about ' + ' and '.join(bits)
                       + (' are' if len(bits) > 1 else ' is') + ' missing.')
    if st['verdict'] == 'unchecked' and st.get('source'):
        out.append('This download has no running balance, so its payments could not be checked one by one'
                   + ('; its balances join up with the account’s statements, so it counts as agreeing.'
                      if carried else '.'))
    elif st['verdict'] == 'unchecked':
        out.append('Nothing to check the rows against: no balances or totals were found on it.')
    for r in st['rows']:
        if r['check']['status'] == 'fixed':
            out.append('Sign corrected on %s, %s %s: %s' % (nice_date(r['date']), r['desc'], money(abs(r['value'])),
                                                           r['check']['note']))
    return out


def _figure(p, key, card):
    if key == 'closing':
        if card:
            return money(-p) + ' owed' if p <= 0 else money(p) + ' in credit'
        return money(abs(p)) + (' overdrawn' if p < 0 else '')
    return money(p)


def _days(gap):
    """A stretch of days in words: one date, or the first to the last."""
    if gap['start'] == gap['end']:
        return nice_date(gap['start'])
    return nice_date(gap['start']) + ' to ' + nice_date(gap['end'])


def chain_problems(book):
    """Breaks (a closing balance that is not the next opening, which needs a
    look), gaps (no statement for a stretch of days) and quiet gaps (no
    statement, but the balance carries straight across, so nothing moved and
    there is nothing to look at) between statements of the same account."""
    out = []
    for a in book['accounts']:
        who = (a['issuer'] or 'Account') + (' ' + a['label'] if a['label'] else '')
        for link in a['chain']:
            if link.get('ok') is False:
                out.append(('break', '%s: %s ends at %s but %s starts at %s (a difference of %s).' % (
                    who, link['fromName'], money(link['closing']), link['toName'], money(link['opening']),
                    money(abs(link['diff'])))))
            if link.get('gap') and link.get('quiet'):
                out.append(('quiet', '%s: no statement for %s, but the balance carries straight across, so nothing '
                                     'moved then (between %s and %s).' % (who, _days(link['gap']), link['fromName'],
                                                                          link['toName'])))
            elif link.get('gap'):
                out.append(('gap', '%s: no statement for %s, between %s and %s.' % (
                    who, _days(link['gap']), link['fromName'], link['toName'])))
    return out


def cmd_check(args):
    work = open_work(args)
    g, sts = load(args.paths, args.password, work=work, args=args)
    book = make_book(sts, edits_of(work))
    if args.json:
        sys.stdout.buffer.write(dump(sts).encode('utf-8'))
        sys.stdout.flush()
    sts = settled(sts, book)
    if not args.json:
        report_skipped(g)
        cards = {st['id']: st['account'].get('kind') == 'card' for st in sts if st.get('account')}
        for st in sts:
            say(st['fileName'])
            if st['problem']:
                say('  Not read: ' + problem_words(st))
            else:
                say('  %s, %s' % (describe_account(st), describe_period(st['period'])))
                say('  ' + verdict_words(st))
                for p in statement_problems(st, cards.get(st['id']), joins_up(st, book)):
                    say('  - ' + p)
                for n in st['notes']:
                    say('  Note: ' + n)
            say()
    links = chain_problems(book)
    if not args.json:
        for kind, line in links:
            say({'gap': 'Gap: ', 'quiet': 'Note: ', 'break': 'Does not carry over: '}[kind] + line)
        if links:
            say()
    carried = [st for st in sts if joins_up(st, book)]
    worry = [st for st in sts if st['verdict'] not in GOOD and st not in carried]
    breaks = [line for kind, line in links if kind == 'break']
    if not args.json:
        if not worry and not breaks:
            carried_words = (' (%d download%s no running balance of %s own, but join%s up with the statements '
                             'around %s)' % (len(carried), ' has' if len(carried) == 1 else 's have',
                                             'its' if len(carried) == 1 else 'their', 's' if len(carried) == 1 else '',
                                             'it' if len(carried) == 1 else 'them')) if carried else ''
            say(('The statement agrees' if len(sts) == 1 else 'All %d statements agree' % len(sts))
                + carried_words + '.')
        else:
            bits = []
            if worry:
                bits.append('%d of %d statement%s need%s a look' % (len(worry), len(sts), '' if len(sts) == 1 else 's',
                                                                    's' if len(worry) == 1 else ''))
            if breaks:
                bits.append('%d balance%s did not carry over' % (len(breaks), '' if len(breaks) == 1 else 's'))
            say('Not everything agrees: ' + '; '.join(bits) + '.')
    return 0 if not worry and not breaks else 1


def cmd_ledger(args):
    if os.path.isdir(args.into):
        raise UsageError(folder_not_ledger(args.into))
    work = open_work(args)
    g, sts = load(args.paths, args.password, work=work, leave_out=[args.into], args=args)
    report_skipped(g)
    for st in settled(sts, make_book(sts, edits_of(work))):
        say(summary_line(st))
    try:
        res = add_to_ledger(sts, args.into, args.iso_dates, edits_of(work))
    except LedgerError as e:
        raise UsageError(str(e))
    except OSError as e:
        raise WriteError(args.into, e)
    skipped = res.already + res.overlap
    why = []
    if res.already:
        why.append('%d already there' % res.already)
    if res.overlap:
        why.append('%d also on an overlapping statement already in it' % res.overlap)
    say('%s %s: added %d row%s, skipped %d%s.' % (
        'Started' if res.created else 'Updated', args.into, res.added, '' if res.added == 1 else 's', skipped,
        ' (' + ', '.join(why) + ')' if why else ''))
    return 1 if any(st['problem'] for st in sts) else 0


def cmd_watch(args):
    if not os.path.isdir(args.folder):
        raise UsageError('%s is not a folder.' % args.folder)
    if args.every <= 0:
        raise UsageError('--every needs a number of seconds above 0.')
    if os.path.isdir(args.into):
        raise UsageError(folder_not_ledger(args.into))
    w = Watcher(args.folder, args.into, args.password, args.iso_dates, say, open_work(args))
    if not args.once:
        say('Watching %s every %s seconds; new statements go into %s. Press Ctrl+C to stop.' % (
            args.folder, ('%g' % args.every), args.into))
    try:
        code = w.run(args.every, args.once)
    except LedgerError as e:
        raise UsageError(str(e))
    except OSError as e:
        raise WriteError(args.into, e)
    except KeyboardInterrupt:
        say('Stopped watching.')
        return 0
    if args.once and not w.read_any:
        say('Nothing new in %s.' % args.folder)
    return code


def _period_key(date, by):
    if by == 'month':
        return date[:7]
    if by == 'calendar-year':
        return date[:4]
    y = int(date[:4])
    return str(y if date >= '%d-04-06' % y else y - 1)


def _period_bounds(key, by):
    if by == 'month':
        y, m = int(key[:4]), int(key[5:7])
        last = (datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)).day
        return key + '-01', '%s-%02d' % (key, last), key
    if by == 'calendar-year':
        return key + '-01-01', key + '-12-31', key
    y = int(key)
    return '%d-04-06' % y, '%d-04-05' % (y + 1), 'tax year %d-%s' % (y, str(y + 1)[2:])


def cmd_split(args):
    if os.path.exists(args.out) and not os.path.isdir(args.out):
        raise UsageError('%s is a file, but split writes several files: give a folder with -o.' % args.out)
    fmt = args.format or 'plain'
    work = open_work(args)
    g, sts = load(args.paths, args.password, work=work, args=args)
    report_skipped(g)
    book = make_book(sts, edits_of(work))
    for st in settled(sts, book):
        say(summary_line(st))
    every = export_rows(book)
    keys = sorted({_period_key(r['date'], args.by) for r in every if r['date']})
    if not keys:
        say('No dated rows to split.')
        return 1
    make_folder(args.out)
    total = 0
    for key in keys:
        date_from, date_to, label = _period_bounds(key, args.by)
        rows = export_rows(book, None, date_from, date_to)
        if not rows:
            continue

        def name_for(ext, ks, label=label):
            accs = [a for a in book['accounts'] if ks is None or a['key'] in ks]
            if len(accs) == 1:
                who = (accs[0]['issuer'] or 'account') + (' ' + accs[0]['label'].replace('\u2026', '')
                                                          if accs[0]['label'] else '')
            else:
                who = '%d accounts' % len(accs)
            suffix = '' if ext != 'csv' or fmt == 'plain' else ' ' + fmt
            return safe_name(who + ' ' + label + suffix) + '.' + ext

        present = sorted({r['account'] for r in rows})
        for name, data, n in make_files(book, rows, fmt, present, date_from, date_to, args.iso_dates, name_for):
            path = os.path.join(args.out, clean_text(name))
            write_bytes(path, data)
            total += 1
            say('Wrote %d row%s to %s.' % (n, '' if n == 1 else 's', path))
    say('Total: %d file%s in %s.' % (total, '' if total == 1 else 's', args.out))
    _warn(every, book)
    return 0


def cmd_report(args):
    work = open_work(args)
    g, sts = load(args.paths, args.password, work=work, args=args)
    report_skipped(g)
    book = make_book(sts, edits_of(work))
    page = build_report(book, sources=[s.where for s in g.sources])
    out = args.out
    if os.path.isdir(out):
        out = os.path.join(out, 'statement-check-report.html')
    write_bytes(out, encode_text(page))
    for st in settled(sts, book):
        say(summary_line(st))
    say('Wrote the check report for %d statement%s to %s.' % (len(sts), '' if len(sts) == 1 else 's', out))
    return 0


def cmd_layouts(args):
    work = open_work(args)
    if args.forget is None:
        for line in describe_layouts(work):
            say(line)
        return 0
    key = find_layout(work, args.forget)
    if key is None:
        known = [(lay.get('issuer') if isinstance(lay, dict) else None) or k for k, lay in work.layouts.items()]
        raise UsageError('No columns are remembered for "%s" in %s.%s' % (
            args.forget, work.path, (' The banks there are: ' + ', '.join(known) + '.') if known else ''))
    lay = work.layouts.get(key)
    who = (lay.get('issuer') if isinstance(lay, dict) else None) or key
    try:
        forget_layout(work, key)
    except OSError as e:
        raise WriteError(work.path, e)
    say('Forgot the columns for %s; %s was saved without them.' % (who, work.path))
    return 0


def cmd_dump(args):
    g, sts = load(args.paths, args.password, raw=True, args=args)
    sys.stdout.buffer.write(dump(sts, args.book).encode('utf-8'))
    sys.stdout.flush()
    return 0


# ---- the parser -------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog='python3 -m carried_forward',
        description='Turn PDF bank and credit-card statements (and bank downloads) into checked spreadsheet rows, on '
                    'this computer. Every '
                    'row is checked against the balance the bank printed beside it, and every statement against '
                    'its own totals.',
        epilog='Statements may be files, folders (searched all the way down for .pdf and .zip files and for bank '
               'downloads: .csv, .tsv, .ofx, .qfx and .qif) or zips. Exit codes: 0 all well; 1 when check finds a '
               'statement that disagrees, is incomplete or could not be read, when ledger or watch meets a file '
               'that could not be read, or when nothing could be written; 2 the command was wrong.')
    p.add_argument('--version', action='version', version='%(prog)s ' + __version__)
    sub = p.add_subparsers(dest='command', metavar='COMMAND')

    def common(sp, work=True):
        if work:
            sp.add_argument('paths', nargs='*', metavar='PATH', help='statement PDFs, bank downloads (CSV, TSV, OFX, '
                            'QFX or QIF), folders or zips (may be left out with --work when the work file holds the '
                            'statements)')
            sp.add_argument('--work', metavar='FILE', help=WORK_HELP)
        else:
            sp.add_argument('paths', nargs='+', metavar='PATH', help='statement PDFs, bank downloads (CSV, TSV, '
                            'OFX, QFX or QIF), folders or zips')
        sp.add_argument('--password', default='', help=PASSWORD_HELP)
        sp.add_argument('--jobs', type=job_count, default=1, metavar='N', help='read the statements in N processes '
                        'at once (default 1; 0 means one for each processor); the output is the same')
        sp.add_argument('--quiet', action='store_true', help='print no progress (which file and page is being read, '
                        'and how long it took) on standard error')

    c = sub.add_parser('convert', help='turn statements into a spreadsheet, workbook or money-app file',
                       description='Turn statements into one file: a CSV in one of several layouts, an Excel workbook '
                                   '(xlsx), or OFX or QIF for money apps. Accounts and money apps import one bank '
                                   'account at a time, so with several accounts the import layouts (xero, quickbooks, '
                                   'freeagent and ynab) and OFX and QIF give one file per account, and -o must then '
                                   'be a folder. The plain and signed spreadsheet layouts and the workbook keep every '
                                   'account in one file.')
    common(c)
    c.add_argument('-o', '--out', required=True, metavar='OUT', help='the file to write (or a folder to write into)')
    c.add_argument('--format', choices=FORMATS, help='plain (the default, or worked out from the -o extension), '
                   'signed, xero, quickbooks, freeagent, ynab, xlsx, ofx or qif')
    c.add_argument('--from', dest='date_from', metavar='YYYY-MM-DD', help='leave out rows before this date')
    c.add_argument('--to', dest='date_to', metavar='YYYY-MM-DD', help='leave out rows after this date')
    c.add_argument('--tax-year', type=int, metavar='YEAR', help='only the UK tax year starting 6 April YEAR '
                   '(2026 means 6 Apr 2026 to 5 Apr 2027)')
    c.add_argument('--iso-dates', action='store_true', help='write dates as 2026-09-30 (plain and signed layouts)')
    c.set_defaults(func=cmd_convert)

    k = sub.add_parser('check', help='say whether each statement agrees with its own balances',
                       description='Read each statement and say, in plain words, whether every row agrees with the '
                                   'balances and totals the bank printed, and whether each statement carries on from '
                                   'the one before. Exits 0 when everything agrees, 1 when anything disagrees, is '
                                   'incomplete, has nothing to check against or could not be read. A download with '
                                   'no running balance of its own counts as agreeing when its balances join up with '
                                   'the statements around it.')
    common(k)
    k.add_argument('--json', action='store_true', help='print the dump (as the dump command does) instead')
    k.set_defaults(func=cmd_check)

    l = sub.add_parser('ledger', help='add new rows to a running ledger CSV',
                       description='Add the rows of these statements to a ledger CSV, creating it if needed. Rows '
                                   'already in it (by their Row ID) and payments already there from an overlapping '
                                   'statement are skipped, so running it twice adds nothing the second time.')
    common(l)
    l.add_argument('--into', required=True, metavar='LEDGER.csv', help='the ledger file')
    l.add_argument('--iso-dates', action='store_true', help='write dates as 2026-09-30')
    l.set_defaults(func=cmd_ledger)

    w = sub.add_parser('watch', help='keep a ledger up to date from a folder',
                       description='Look in a folder (and the folders inside it) for new or changed statements and add '
                                   'their rows to a ledger. A file is read once it has stopped changing, so a download '
                                   'still in progress is left until it finishes. What has been read is remembered in '
                                   'LEDGER.csv.watch.json, beside the ledger.')
    w.add_argument('folder', metavar='FOLDER')
    w.add_argument('--into', required=True, metavar='LEDGER.csv', help='the ledger file')
    w.add_argument('--every', type=float, default=60.0, metavar='SECONDS', help='how often to look (default 60)')
    w.add_argument('--once', action='store_true', help='look once, read what is new straight away, and stop '
                   '(for scheduled jobs and tests)')
    w.add_argument('--password', default='', help=PASSWORD_HELP)
    w.add_argument('--work', metavar='FILE', help=WORK_HELP)
    w.add_argument('--iso-dates', action='store_true', help='write dates as 2026-09-30')
    w.set_defaults(func=cmd_watch)

    s = sub.add_parser('split', help='one file per tax year, month or calendar year',
                       description='Write one file for each UK tax year (6 April to 5 April), month or calendar year '
                                   'that the rows fall in.')
    common(s)
    s.add_argument('--by', required=True, choices=['tax-year', 'month', 'calendar-year'])
    s.add_argument('-o', '--out', required=True, metavar='DIR', help='the folder to write into')
    s.add_argument('--format', choices=FORMATS, help='the layout, as for convert (default plain)')
    s.add_argument('--iso-dates', action='store_true', help='write dates as 2026-09-30 (plain and signed layouts)')
    s.set_defaults(func=cmd_split)

    r = sub.add_parser('report', help='a printable HTML check report',
                       description='Write one HTML page, with nothing loaded from elsewhere, showing for each account '
                                   'and statement the period, the balances, how each statement joins the next, the '
                                   'totals checks, the notes and every row with its check mark.')
    common(r)
    r.add_argument('-o', '--out', required=True, metavar='report.html', help='the page to write')
    r.set_defaults(func=cmd_report)

    y = sub.add_parser('layouts', help='list or forget the columns remembered for each bank',
                       description='List the banks whose columns were set in the browser app and saved in a work file, '
                                   'with each column and where it sits (in points from the left of the page), or '
                                   'forget one bank’s columns and save the work file without them.')
    y.add_argument('work', metavar='WORKFILE', help='a work file saved by the browser app')
    y.add_argument('--forget', metavar='BANK', help='the bank to forget, by its name as listed')
    y.set_defaults(func=cmd_layouts)

    d = sub.add_parser('dump', help='print what was read as JSON',
                       description='Print what was read as JSON, in exactly the shape tests/js/dump.js prints for the '
                                   'browser app, so the two can be compared.')
    common(d, work=False)
    d.add_argument('--book', action='store_true', help='also put the statements together and add every export')
    d.set_defaults(func=cmd_dump)
    return p


def job_count(s):
    """--jobs: a whole number, 0 or more."""
    try:
        n = int(s)
    except ValueError:
        n = -1
    if n < 0:
        raise argparse.ArgumentTypeError('give a whole number of processes, or 0 for one for each processor')
    return n


TIMED = ('convert', 'check')


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(errors='replace')
        except (ValueError, OSError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        parser.print_help()
        return 2
    try:
        code = args.func(args)
        if args.command in TIMED and getattr(args, 'progress', None) is not None:
            args.progress.took()
        return code
    except UsageError as e:
        sys.stderr.write('%s: %s\n' % (parser.prog, clean_text(str(e))))
        return 2
    except WriteError as e:
        sys.stderr.write('%s: %s\n' % (parser.prog, clean_text(str(e))))
        return 1
    except OSError as e:
        # anything else the system refused: say so plainly, never a traceback
        where = ' (%s)' % e.filename if e.filename else ''
        sys.stderr.write('%s: a file could not be read or written%s: %s.\n' % (
            parser.prog, where, clean_text(why_not_written(e.filename or '', e))))
        return 1
    except KeyboardInterrupt:
        sys.stderr.write('Stopped.\n')
        return 130
    except BrokenPipeError:
        return 0
