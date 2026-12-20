"""The command line for Putting you through.

    python3 -m putting_you_through info FILE...
    python3 -m putting_you_through convert FILE_OR_FOLDER... --to iphone
    python3 -m putting_you_through board contacts-board.json
    python3 -m putting_you_through check BEFORE... --after AFTER...
    python3 -m putting_you_through backup PATH
    python3 -m putting_you_through report FILE_OR_FOLDER... --out report.html
    python3 -m putting_you_through watch FOLDER --to android

It gives the same results as the browser app, because it runs the same model
(ported line for line). Standard library only; nothing is sent anywhere.
"""

import argparse
import contextlib
import datetime
import decimal
import json
import os
import sys
import time

from .book import build, compare_books, preflight, read_back
from .jsc import parse_int, test
from .phonedb import BackupError, read_backup
from .phones import COUNTRIES, BY_ID, parse_phone, split_phones
from .readers import FIELD_LABEL, read_file
from .report import book_report, check_report
from .textio import b64_decode, utf8_decode, zip_store
from .writers import CONTACT_FORMATS, DEST, DESTINATIONS, export_people

CONTACT_EXTENSIONS = ('vcf', 'vcard', 'csv', 'tsv', 'txt', 'xlsx', 'ldif', 'ldi', 'zip')
# Read even though they are not address books, so the person is told what to do instead.
EXPLAINED_EXTENSIONS = ('xls', 'ods', 'numbers', 'pdf')
SKIPPED_FOLDERS = ('put-through', '__MACOSX')
OUTPUT_FOLDER = 'put-through'
LEVEL_WORD = {'error': 'Error', 'warn': 'Warning', 'info': 'Note'}
INCLUDE_KEYS = ('photos', 'notes', 'birthdays', 'addresses', 'work')


class CliError(Exception):
    """Something the person needs to put right, with the message as written for them."""


# ---------------------------------------------------------------- helpers

def plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def to_fixed(x, places):
    """Number.prototype.toFixed: exact value, halves rounded up."""
    q = decimal.Decimal(1).scaleb(-places)
    return str(decimal.Decimal(x).quantize(q, rounding=decimal.ROUND_HALF_UP))


def bytes_label(n):
    """The app's bytesLabel."""
    if n < 1024:
        return '%d bytes' % n
    if n < 1048576:
        return to_fixed(n / 1024, 1 if n < 10240 else 0) + ' KB'
    return to_fixed(n / 1048576, 1) + ' MB'


def free_path(path, force=False):
    """The path itself, or with -2, -3 ... added before the extension when a
    file is already there. Returns (path, renamed)."""
    if force or not os.path.exists(path):
        return path, False
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists('%s-%d%s' % (base, n, ext)):
        n += 1
    return '%s-%d%s' % (base, n, ext), True


def write_new(path, data, force, say):
    """Writes bytes without overwriting anything unless forced; says where."""
    target, renamed = free_path(path, force)
    folder = os.path.dirname(os.path.abspath(target))
    os.makedirs(folder, exist_ok=True)
    with open(target, 'wb') as fh:
        fh.write(data)
    if renamed:
        say('%s already exists, so this was written to %s instead (use --force to replace it).' % (path, target))
    return target


def suggest_country(f):
    """The app's suggestCountry: which country the numbers written without +44
    or 00 in a file are from, when it is clearly not the file's own."""
    nums = []
    for c in f['result'].get('contacts') or []:
        for p in c['phones']:
            for v in split_phones(p['value']):
                if not test(r'^\s*(\+|00)', v):
                    nums.append(v)
    if len(nums) < 2:
        return None

    def ok(cid):
        return len([v for v in nums if parse_phone(v, cid)['status'] == 'ok']) / len(nums)

    here = ok(f['country'] or 'GB')
    if here >= 0.6:
        return None
    best = None
    for c in COUNTRIES:
        s = ok(c['id'])
        if s >= 0.6 and (not best or s > best['share']):
            best = {'id': c['id'], 'name': c['name'], 'share': s}
    if best:
        best['auto'] = here < 0.2 and best['share'] >= 0.8
    return best


# ---------------------------------------------------------- reading files

def collect(paths, say):
    """The files to read: each FILE as given, and inside each FOLDER (and its
    folders) every contact export. Returns [(path, shown name)]."""
    found = []
    for path in paths:
        if os.path.isfile(path):
            found.append(path)
        elif os.path.isdir(path):
            for top, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in SKIPPED_FOLDERS and not d.lower().endswith('.numbers'))
                for name in sorted(files):
                    full = os.path.join(top, name)
                    if name.startswith('.'):
                        continue
                    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
                    if ext in CONTACT_EXTENSIONS or ext in EXPLAINED_EXTENSIONS:
                        found.append(full)
                    elif ext == 'json':
                        say('Skipped %s: a JSON file is not a contact export (if it is a board saved by the app, use the board command).' % full)
                    else:
                        say('Skipped %s: not a contact export.' % full)
        else:
            raise CliError('There is no file or folder at %s.' % path)
    return found


def _read_one(name, data, settings=None):
    try:
        return read_file(name, data, settings or {})
    except Exception as e:  # noqa: BLE001 - as the app does, any failure is reported, not raised
        return {'name': name, 'size': len(data), 'what': '', 'encoding': '', 'contacts': [], 'table': None, 'inner': None, 'failed': True,
                'issues': [{'level': 'error', 'where': '', 'msg': 'it could not be read (%s)' % e}]}


def load_files(paths, say, country=None, label=''):
    """Reads files the way the app's addFiles does: zips are opened into the
    files inside them, and each file gets an id f1, f2 ... When no country is
    given, a file whose numbers clearly belong to another country is switched
    to it, as the app does."""
    files = []
    for path in collect(paths, say):
        with open(path, 'rb') as fh:
            data = fh.read()
        name = os.path.basename(path)
        r = _read_one(name, data)
        parts = [(ir['name'], ir.get('bytes', b''), ir, name) for ir in r['inner']] if r.get('inner') else [(name, data, r, '')]
        for inner_name, inner_data, result, parent in parts:
            f = {'id': 'f%d' % (len(files) + 1), 'name': inner_name, 'path': path, 'bytes': inner_data, 'result': result, 'parent': parent,
                 'country': country or 'GB', 'label': label, 'skip': False, 'settings': {}}
            if not country:
                guess = suggest_country(f)
                if guess and guess['auto']:
                    f['country'] = guess['id']
            files.append(f)
    return files


def book_of(files, state=None):
    return build([{'id': f['id'], 'name': f['name'], 'result': f['result'], 'country': f['country'], 'label': f['label'], 'skip': f['skip']}
                  for f in files], state or {})


def describe_files(files, say, indent='  '):
    for f in files:
        r = f['result']
        shown = f['name'] + (' (inside %s)' % f['parent'] if f['parent'] else '')
        if r.get('failed'):
            msgs = [i['msg'] for i in r['issues'] if i['level'] == 'error'] or ['it could not be read']
            say('%s%s: could not be read: %s' % (indent, shown, msgs[0]))
            continue
        extra = '' if f['country'] == 'GB' else ', numbers without a country code taken as %s' % BY_ID.get(f['country'], {}).get('name', f['country'])
        say('%s%s: %s, %s%s' % (indent, shown, r['what'], plural(len(r['contacts']), 'contact'), extra))


# --------------------------------------------------------------- commands

def cmd_info(args, say):
    files = load_files(args.paths, say, country='GB')
    if not files:
        say('No contact files found.')
        return 1
    failed = 0
    for f in files:
        r = f['result']
        say(f['path'] if not f['parent'] else '%s (inside %s)' % (f['name'], f['path']))
        if r.get('failed'):
            failed += 1
        say('  Read as: %s' % (r.get('what') or 'nothing it could read'))
        if r.get('encoding'):
            say('  Letters: %s (%s)' % (r['encoding'], r.get('encodingWhy') or ''))
        if r.get('sheets'):
            say('  Sheet: %s (the workbook has %s)' % (r['sheets'][r.get('sheet', 0)], plural(len(r['sheets']), 'sheet')))
        table = r.get('table')
        if table:
            if table['headerRow'] >= 0:
                say('  Headings: row %d' % (table['headerRow'] + 1))
            if table.get('mapping'):
                say('  Columns: ' + '; '.join('%s as %s' % (h or 'Column %d' % (i + 1), FIELD_LABEL.get(m, m))
                                             for i, (h, m) in enumerate(zip(table['headers'], table['mapping']))))
        say('  Contacts: %d' % len(r.get('contacts') or []))
        if r['issues']:
            say('  Issues:')
            for i in r['issues']:
                say('    %s%s: %s' % (LEVEL_WORD.get(i['level'], i['level']), (' (%s)' % i['where']) if i['where'] else '', i['msg']))
        else:
            say('  Issues: none')
        say('')
    return 1 if failed else 0


def _include(args):
    return {k: not getattr(args, 'no_' + k) for k in INCLUDE_KEYS}


def _reminder(args):
    r = getattr(args, 'reminder', 'before')
    return '' if r == 'none' else r


def _split(value):
    if value in ('one', 'each'):
        return value
    n = parse_int(value)
    if n is None or n < 1 or str(n) != value.strip():
        raise argparse.ArgumentTypeError('give one, each or a number of contacts a file, such as 100')
    return n


def _country(value):
    v = value.strip().upper()
    if v not in BY_ID:
        raise argparse.ArgumentTypeError('unknown country %s; use one of %s' % (value, ', '.join(sorted(BY_ID))))
    return v


def write_export(out, dest_id, default_dir, out_path, force, say, when=None, sent=None, home='GB'):
    """Writes what export_people returned: one file as it is, several as a zip
    (named and dated as the app's own download). Returns the path written."""
    d = DEST[dest_id]
    if not out['files']:
        raise CliError('Nothing to write.')
    if len(out['files']) == 1:
        name, data = out['files'][0]['name'], out['files'][0]['data']
    else:
        name = d['file'].rsplit('.', 1)[0] + '.zip'
        data = zip_store([{'name': f['name'], 'data': f['data']} for f in out['files']], when or datetime.datetime.now(datetime.timezone.utc))
    if out_path:
        path = os.path.join(out_path, name) if os.path.isdir(out_path) else out_path
    else:
        path = os.path.join(default_dir, name)
    target = write_new(path, data, force, say)
    what = ', a zip of %s' % plural(len(out['files']), 'file') if len(out['files']) > 1 else ''
    if d['format'] not in CONTACT_FORMATS:
        held = plural(out['count'], 'birthday') if d['format'] == 'ics' else plural(out['count'], 'email address', 'email addresses')
        say('Wrote %s: %s (%s)%s.' % (target, held, bytes_label(len(data)), '; ' + ', '.join(out['notes']) + ' are not in it' if out['notes'] else ''))
        return target
    say('Wrote %s: %s for %s%s (%s).' % (target, plural(out['count'], 'contact'), d['label'], what, bytes_label(len(data))))
    if out['notes']:
        say('  %s this format cannot hold %s left out: %s%s' % (plural(len(out['notes']), 'detail'), 'was' if len(out['notes']) == 1 else 'were',
                                                                 '; '.join(out['notes'][:3]), '...' if len(out['notes']) > 3 else ''))
    if sent is not None and d['format'] in CONTACT_FORMATS:
        say_read_back(read_back(out['files'], sent, home), target, say)
    return target


def say_preflight(people, dest_id, say):
    """The app's 'Before you save' checks, as lines of text."""
    items = preflight(people, {'dest': dest_id})
    if items:
        say('Before you import:')
        for it in items:
            say('  %s %s' % ('!' if it['level'] == 'warn' else '-', it['msg']))


def say_read_back(rb, target, say):
    """Says what reading the saved file back found, as the app does."""
    name = os.path.basename(target)
    if not rb['missing'] and not rb['changed']:
        say('Read back from %s: all %s, every number and email in place.' % (name, plural(rb['matched'], 'person', 'people')))
        return
    say('Read back from %s: %d of %d found.' % (name, rb['matched'], rb['before']))
    for m in rb['missing']:
        say('  missing: %s' % m['display'])
    for c in rb['changed']:
        say('  %s arrived without %s' % (c['display'], ', '.join(c['lost'])))


def _book_summary(book, say):
    s = book['summary']
    say('Made %s from %s: %s merged (%s folded in), %s tidied, %s to check.'
        % (plural(s['people'], 'person', 'people'), plural(s['cards'], 'card'), s['merged'], plural(s['folded'], 'card'),
           plural(s['numbersFixed'], 'number'), s['toCheck']))
    if s['numbersLost']:
        say('  %s lost its last digits to Excel and needs typing in again (see the report).' % plural(s['numbersLost'], 'number'))


def cmd_convert(args, say):
    files = load_files(args.paths, say, args.country)
    if not files:
        raise CliError('No contact files were found in what you gave.')
    say('Read %s:' % plural(len(files), 'file'))
    describe_files(files, say)
    book = book_of(files)
    if not book['cards']:
        raise CliError('No contacts were found, so nothing was written.')
    _book_summary(book, say)
    opts = {'dest': args.to, 'include': _include(args), 'phoneStyle': args.phones, 'home': files[0]['country'] or 'GB', 'reminder': _reminder(args),
            'extraLabel': (args.label or '').strip(), 'split': args.split}
    say_preflight(book['people'], args.to, say)
    out = export_people(book['people'], opts)
    write_export(out, args.to, os.getcwd(), args.out, args.force, say, sent=[p for p in book['people'] if not p['omit']], home=opts['home'])
    return 0


# ------------------------------------------------------------------ board

def open_board(data):
    """The app's openBoard: the files, decisions and put options of a saved board."""
    try:
        b = json.loads(utf8_decode(data))
    except ValueError:
        b = None
    if not isinstance(b, dict) or b.get('app') != 'putting-you-through' or not isinstance(b.get('files'), list):
        raise CliError('This is not a board saved by Putting you through (it should be the contacts-board.json the app saves).')
    files = []
    for sf in b['files']:
        sf = sf or {}
        raw = sf.get('b64')
        bytes_f = (b64_decode(raw) if isinstance(raw, str) else None) or b''
        name = str(sf.get('name') or '')
        settings = sf.get('settings') or {}
        result = _read_one(name, bytes_f, settings)
        files.append({'id': 'f%d' % (len(files) + 1), 'name': name, 'path': name, 'bytes': bytes_f, 'result': result, 'parent': sf.get('parent') or '',
                      'country': sf.get('country') or 'GB', 'label': sf.get('label') or '', 'skip': bool(sf.get('skip')), 'settings': settings})
    put = {'dest': 'iphone', 'who': 'all', 'include': {'photos': True, 'notes': True, 'birthdays': True, 'addresses': True, 'work': True,
                                                       'nicknames': True, 'labels': True, 'websites': True},
           'phoneStyle': 'international', 'split': 'one', 'extraLabel': ''}
    for k in put:
        if isinstance(b.get('put'), dict) and b['put'].get(k) is not None:
            put[k] = b['put'][k]
    return {'files': files, 'decisions': b.get('decisions') or {}, 'choices': b.get('choices') or {}, 'edits': b.get('edits') or {}, 'put': put,
            'saved': str(b.get('saved') or '')[:10]}


def chosen_people(book, files, who):
    """The app's chosenPeople: everyone not left out, or those with a label, or
    those that came from one file."""
    def file_name(fid):
        for f in files:
            if f['id'] == fid:
                return f['name']
        return None

    out = []
    for p in book['people']:
        if p['omit']:
            continue
        if who == 'all':
            out.append(p)
        elif who.startswith('label:'):
            if who[6:] in p['cats']:
                out.append(p)
        elif who.startswith('file:'):
            name = file_name(who[5:])
            if any(s['file'] == name for s in p['sources']):
                out.append(p)
        else:
            out.append(p)
    return out


def board_export(board, dest=None):
    """What the app writes for a board: (export_people result, destination id)."""
    put = board['put']
    dest = dest or put['dest']
    book = book_of(board['files'], {'decisions': board['decisions'], 'choices': board['choices'], 'edits': board['edits']})
    split = put['split'] if put['split'] in ('one', 'each') else parse_int(put['split'])
    files = board['files']
    opts = {'dest': dest, 'include': put['include'], 'phoneStyle': put['phoneStyle'], 'home': (files[0]['country'] if files else '') or 'GB',
            'extraLabel': str(put['extraLabel']).strip(), 'split': split}
    people = chosen_people(book, files, str(put['who']))
    return book, export_people(people, opts), (dest if dest in DEST else 'iphone')


def cmd_board(args, say):
    with open(args.board, 'rb') as fh:
        board = open_board(fh.read())
    say('Opened the board saved %s: %s.' % (board['saved'] or 'some time ago', plural(len(board['files']), 'file')))
    describe_files(board['files'], say)
    book, out, dest = board_export(board, args.to)
    _book_summary(book, say)
    who = str(board['put']['who'])
    if who != 'all':
        say('Writing only %s (%s).' % (who, plural(out['count'], 'contact')))
    write_export(out, dest, os.getcwd(), args.out, args.force, say)
    return 0


# ------------------------------------------------------------------ check

def cmd_check(args, say):
    before_files = load_files(args.paths, say, args.country)
    after_files = load_files(args.after, say, args.country)
    if not before_files or not after_files:
        raise CliError('Give the files from before the move and, after --after, the export taken from where they went.')
    before = [p for p in book_of(before_files)['people'] if not p['omit']]
    after = book_of(after_files)['people']
    result = compare_books(before, after)
    say('Before: %s. After: %s. Matched: %d.' % (plural(result['before'], 'person', 'people'), plural(result['after'], 'person', 'people'), result['matched']))
    say('')
    say('Missing (%d):' % len(result['missing']))
    for m in result['missing']:
        say('  %s%s' % (m['display'], (': ' + ', '.join(m['phones'] + m['emails'])) if m['phones'] or m['emails'] else ''))
    if not result['missing']:
        say('  no one')
    say('Arrived without something (%d):' % len(result['changed']))
    for c in result['changed']:
        say('  %s: %s' % (c['display'], '; '.join(c['lost'])))
    if not result['changed']:
        say('  no one')
    say('Extra after the move (%d):' % len(result['extra']))
    for x in result['extra']:
        say('  %s' % x['display'])
    if not result['extra']:
        say('  no one')
    if args.report:
        html = check_report(result, [f['name'] for f in before_files], [f['name'] for f in after_files])
        target = write_new(args.report, html.encode('utf-8'), args.force, say)
        say('Wrote the report to %s.' % target)
    return 1 if result['missing'] else 0


# ----------------------------------------------------------------- backup

def cmd_backup(args, say):
    try:
        result = read_backup(args.path)
    except BackupError as e:
        raise CliError(str(e))
    f = {'id': 'f1', 'name': result['name'], 'path': args.path, 'bytes': b'', 'result': result, 'parent': '', 'country': args.country or 'GB',
         'label': '', 'skip': False, 'settings': {}}
    if not args.country:
        guess = suggest_country(f)
        if guess and guess['auto']:
            f['country'] = guess['id']
    say('Read %s from %s.' % (plural(len(result['contacts']), 'contact'), result['what']))
    for i in result['issues']:
        say('  %s: %s' % (LEVEL_WORD.get(i['level'], i['level']), i['msg']))
    if not result['contacts']:
        return 1
    book = book_of([f])
    _book_summary(book, say)
    opts = {'dest': args.to, 'include': _include(args), 'phoneStyle': args.phones, 'home': f['country'], 'reminder': _reminder(args), 'extraLabel': (args.label or '').strip(),
            'split': args.split}
    write_export(export_people(book['people'], opts), args.to, os.getcwd(), args.out, args.force, say,
                 sent=[p for p in book['people'] if not p['omit']], home=opts['home'])
    return 0


# ----------------------------------------------------------------- report

def cmd_report(args, say):
    files = load_files(args.paths, say, args.country)
    if not files:
        raise CliError('No contact files were found in what you gave.')
    book = book_of(files)
    html = book_report(files, book)
    target = write_new(args.out, html.encode('utf-8'), args.force, say)
    s = book['summary']
    say('Wrote the report to %s: %s, %s, %s to check, %s.' % (target, plural(len(files), 'file'), plural(s['people'], 'person', 'people'),
                                                              s['toCheck'], plural(s['problems'], 'problem')))
    return 0


# ------------------------------------------------------------------ watch

def output_name(source_name, dest_id):
    """put-through/<name>-<ext>-for-<dest>.<its extension>."""
    stem, _, ext = source_name.rpartition('.')
    if not stem:
        stem, ext = source_name, ''
    out_ext = DEST[dest_id]['file'].rsplit('.', 1)[-1]
    return '%s%s-for-%s.%s' % (stem, '-' + ext.lower() if ext else '', dest_id, out_ext)


def watch_once(folder, dest='iphone', state=None, country=None, say=print, settle=2.0, now=None):
    """One look at the folder: every contact export that is new or changed, and
    has stopped growing, is put through on its own into the put-through folder.
    state carries what was seen between looks. Returns [(source, output)]."""
    state = {} if state is None else state
    now = time.time() if now is None else now
    done = []
    out_dir = os.path.join(folder, OUTPUT_FOLDER)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
        if name.startswith('.') or not os.path.isfile(path) or ext not in CONTACT_EXTENSIONS:
            continue
        st = os.stat(path)
        sig = (st.st_size, st.st_mtime_ns)
        prev = state.get(path)
        if prev in (('done', sig), ('failed', sig)):
            continue
        if prev != ('seen', sig) and now - st.st_mtime < settle:
            state[path] = ('seen', sig)     # still being written, perhaps: look again next time
            continue
        target = os.path.join(out_dir, output_name(name, dest))
        if prev is None and os.path.exists(target) and os.stat(target).st_mtime >= st.st_mtime:
            state[path] = ('done', sig)     # put through by an earlier watch
            continue
        files = []
        with open(path, 'rb') as fh:
            data = fh.read()
        r = _read_one(name, data)
        for inner in (r['inner'] if r.get('inner') else [r]):
            f = {'id': 'f%d' % (len(files) + 1), 'name': inner['name'], 'result': inner, 'country': country or 'GB', 'label': '', 'skip': False}
            if not country:
                guess = suggest_country(f)
                if guess and guess['auto']:
                    f['country'] = guess['id']
            files.append(f)
        book = book_of(files)
        if not book['cards']:
            errors = [i['msg'] for f in files for i in f['result']['issues'] if i['level'] == 'error'] or ['no contacts were found in it']
            say('Could not put %s through: %s.' % (name, errors[0]))
            state[path] = ('failed', sig)
            continue
        out = export_people(book['people'], {'dest': dest, 'home': files[0]['country']})
        os.makedirs(out_dir, exist_ok=True)
        f0 = out['files'][0]
        with open(target, 'wb') as fh:
            fh.write(f0['data'])
        s = book['summary']
        say('Put %s through: %s became %s, written to %s.' % (name, plural(s['cards'], 'card'), plural(s['people'], 'person', 'people'),
                                                              os.path.join(OUTPUT_FOLDER, os.path.basename(target))))
        state[path] = ('done', sig)
        done.append((path, target))
    return done


def cmd_watch(args, say, sleep=time.sleep):
    if not os.path.isdir(args.folder):
        raise CliError('There is no folder at %s.' % args.folder)
    say('Watching %s for contact exports. Each is put through for %s into %s. Press Ctrl+C to stop.'
        % (args.folder, DEST[args.to]['label'], os.path.join(args.folder, OUTPUT_FOLDER)))
    state = {}
    try:
        while True:
            watch_once(args.folder, args.to, state, args.country, say)
            sleep(args.interval)
    except KeyboardInterrupt:
        say('Stopped watching.')
    return 0


# ----------------------------------------------------------------- parser

DEST_HELP = '; '.join('%s (%s)' % (d['id'], d['label']) for d in DESTINATIONS)


def _add_export_options(p, dest_required):
    p.add_argument('--to', choices=[d['id'] for d in DESTINATIONS], required=dest_required, default=None if dest_required else 'android',
                   metavar='DEST', help='where the contacts are going: ' + DEST_HELP)
    p.add_argument('--out', metavar='PATH', help='the file (or folder) to write; the default is the usual name in the current folder')
    p.add_argument('--country', type=_country, metavar='CODE',
                   help='the country numbers written without +44 or 00 are from, such as GB or CZ (by default GB, and a file whose numbers '
                        'clearly belong elsewhere is switched, as the app does)')
    p.add_argument('--label', metavar='TEXT', default='', help='add this label to everyone written out, to find the batch again in Google or Outlook')
    p.add_argument('--split', type=_split, default='one', metavar='one|each|N',
                   help='vCards only: one file, one file a person, or files of N people (several files are written as a zip)')
    p.add_argument('--phones', choices=['international', 'national', 'e164'], default='international',
                   help='how numbers are written: +44 7700 900461 (international, the default), 07700 900461 (national) or +447700900461 (e164)')
    for k, what in [('photos', 'photos'), ('notes', 'notes'), ('birthdays', 'birthdays and anniversaries'), ('addresses', 'addresses'),
                    ('work', 'work details (company, job title, work numbers and emails)')]:
        p.add_argument('--no-' + k, action='store_true', help='leave out ' + what)
    p.add_argument('--reminder', choices=['none', 'day', 'before'], default='before',
                   help='birthdays only: a reminder at 9am on the day, 9am the day before (the default) or none')
    p.add_argument('--force', action='store_true', help='replace a file that is already there (otherwise -2, -3 ... is added to the name)')


def make_parser():
    parser = argparse.ArgumentParser(
        prog='python3 -m putting_you_through',
        description='Putting you through: read contact exports (vCard, Google and Outlook CSV, spreadsheets, Thunderbird, phone backups), '
                    'tidy names and numbers, find the same person written twice, and write the address book out for a phone, '
                    'Outlook, Google or a spreadsheet. The same model as the browser app; nothing is sent anywhere.',
        epilog='Run a command with --help for its options.')
    sub = parser.add_subparsers(dest='command', metavar='COMMAND')
    sub.required = True

    p = sub.add_parser('info', help='say what each file is and what was found in it',
                       description='For each file (and each file inside a zip): what it was read as, how its letters are written and why, '
                                   'how many contacts it holds and every issue. Exits with 1 if a file could not be read.')
    p.add_argument('paths', nargs='+', metavar='FILE', help='contact files or folders')

    p = sub.add_parser('convert', help='read files and folders and write one address book out',
                       description='Reads files and whole folders (and the folders inside them), builds one address book with the '
                                   'recommended decisions about doubles, and writes it out. Files that are not contact exports are skipped '
                                   'with a note. Nothing is overwritten unless you say --force.')
    p.add_argument('paths', nargs='+', metavar='FILE_OR_FOLDER')
    _add_export_options(p, True)

    p = sub.add_parser('board', help='write out a board saved by the app, exactly as the app would',
                       description='Opens a board saved by the app (contacts-board.json) with its files, decisions, choices, edits and '
                                   'export settings, and writes what the app would write for it, including who goes.')
    p.add_argument('board', metavar='BOARD.json')
    p.add_argument('--to', choices=[d['id'] for d in DESTINATIONS], metavar='DEST', help='write for here instead of where the board says: ' + DEST_HELP)
    p.add_argument('--out', metavar='PATH', help='the file (or folder) to write')
    p.add_argument('--force', action='store_true', help='replace a file that is already there')

    p = sub.add_parser('check', help='after a move, see who went missing on the way',
                       description='Compares the contacts from before a move with an export taken from where they went. Prints who is '
                                   'missing, who arrived without a detail and who is extra. Exits with 1 when anyone is missing, so it can '
                                   'run in a script.')
    p.add_argument('paths', nargs='+', metavar='BEFORE', help='the files or folders you started from')
    p.add_argument('--after', nargs='+', required=True, metavar='AFTER', help='an export taken from where they went')
    p.add_argument('--country', type=_country, metavar='CODE', help='the country of numbers written without a country code')
    p.add_argument('--report', metavar='report.html', help='also write the result as a page')
    p.add_argument('--force', action='store_true', help='replace a report that is already there')

    p = sub.add_parser('backup', help='read contacts out of an iPhone backup or an Android contacts2.db',
                       description='Reads contacts straight out of an unencrypted iPhone or iPad backup folder made by Finder or iTunes, a '
                                   'loose AddressBook.sqlitedb, or an Android contacts2.db, and writes them out (vCard 3.0 unless you say '
                                   'otherwise with --to). The backup itself is never changed.')
    p.add_argument('path', metavar='PATH')
    _add_export_options(p, False)

    p = sub.add_parser('report', help='write one page to review a big move before importing it',
                       description='Writes one self-contained page (no outside links; prints well) with the files read and their issues, the '
                                   'doubles found and what was decided, every change and every problem.')
    p.add_argument('paths', nargs='+', metavar='FILE_OR_FOLDER')
    p.add_argument('--out', required=True, metavar='report.html')
    p.add_argument('--country', type=_country, metavar='CODE', help='the country of numbers written without a country code')
    p.add_argument('--force', action='store_true', help='replace a report that is already there')

    p = sub.add_parser('watch', help='put through every contact export dropped into a folder',
                       description='Looks at a folder every few seconds. Each new or changed contact export is put through on its own into a '
                                   'put-through folder beside it (where earlier results for the same file are replaced). Stop with Ctrl+C.')
    p.add_argument('folder', metavar='FOLDER')
    p.add_argument('--to', choices=[d['id'] for d in DESTINATIONS], default='iphone', metavar='DEST', help='where they are going: ' + DEST_HELP)
    p.add_argument('--interval', type=float, default=5, metavar='SECONDS', help='how often to look (default 5)')
    p.add_argument('--country', type=_country, metavar='CODE', help='the country of numbers written without a country code')
    return parser


COMMANDS = {'info': cmd_info, 'convert': cmd_convert, 'board': cmd_board, 'check': cmd_check, 'backup': cmd_backup, 'report': cmd_report,
            'watch': cmd_watch}


def main(argv=None, stdout=None, stderr=None):
    """Runs a command. Returns the exit status: 0 done, 1 something missing or
    unreadable (or nothing to write), 2 a mistake in how it was called."""
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    for stream in (stdout, stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(errors='replace')
            except (ValueError, OSError):
                pass

    def say(text=''):
        stdout.write(text + '\n')

    parser = make_parser()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            args = parser.parse_args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    try:
        return COMMANDS[args.command](args, say)
    except CliError as e:
        stderr.write(str(e) + '\n')
        return 1
    except OSError as e:
        stderr.write('Could not read or write %s: %s\n' % (e.filename or 'a file', e.strerror or e))
        return 1
