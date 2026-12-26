"""The command line: python -m pocket_edition <command>. Nothing here goes on the internet except the kindle command's
emails, which go only to the mail server you name."""

import argparse
import csv
import datetime as _dt
import hashlib
import io
import json
import os
import re
import smtplib
import sys
import time
from email.message import EmailMessage

from . import cover as covers
from .api import apply_meta, is_openable, open_file, pile_summary
from .book import FORMAT_NAMES, author_sort, bind_books, chapter_words, new_book, plural, size_text, split_authors
from .pdf import read_pdf_pages
from .report import html_report
from .write import DEVICES, book_to_text, build_epub, mend_report, pile_csv, send_plan

MADE_LOG = '.pocket-edition-made.json'
SENT_LOG = 'pocket-edition-sent.csv'
SENT_COLUMNS = ['File', 'Bytes', 'Fingerprint', 'To', 'Sent at']
DETAIL_COLUMNS = ['File', 'Inside zip', 'Title', 'Authors', 'Series', 'Number', 'Language', 'Publisher', 'Description']


# ---------------------------------------------------------------- small helpers


def say(text='', err=False):
    stream = sys.stderr if err else sys.stdout
    try:
        stream.write(text + '\n')
    except UnicodeEncodeError:
        stream.buffer.write((text + '\n').encode('utf-8', 'replace'))
    stream.flush()


def emit(text):
    """Write text to standard output as UTF-8, whatever the terminal's own encoding."""
    buf = getattr(sys.stdout, 'buffer', None)
    if buf is not None:
        sys.stdout.flush()
        buf.write(text.encode('utf-8'))
        buf.flush()
    else:
        sys.stdout.write(text)


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def gather(paths, skip=None, accept=is_openable):
    """The files to read, as (path, path relative to what was named): folders are walked, hidden files skipped."""
    skip = os.path.realpath(skip) if skip else None
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__MACOSX'
                                 and os.path.realpath(os.path.join(root, d)) != skip)
                for f in sorted(files):
                    if not f.startswith('.') and accept(f):
                        full = os.path.join(root, f)
                        out.append((full, os.path.relpath(full, p)))
        else:
            out.append((p, os.path.basename(p)))
    return out


def read_bytes(path):
    """The bytes of a file, or (None, the reason it could not be read)."""
    try:
        with open(path, 'rb') as f:
            return f.read(), None
    except OSError as e:
        return None, e.strerror or str(e)


def read_books(path, prepare=True, password=None):
    """Every book in a file (a zip can hold several); a file the disk will not give up becomes an unreadable book."""
    data, why = read_bytes(path)
    name = os.path.basename(path)
    if data is None:
        b = new_book(name, 'unknown', 0)
        b.unreadable = 'This file could not be read from the disk (%s).' % why
        return [b], None
    books = open_file(data, name, password=password)
    if prepare:
        for b in books:
            covers.prepare(b)
    return books, data


def shown_name(rel, book):
    return rel + ': ' + book.file_name if book.from_zip else rel


def make_one(book, device):
    """Make a book as the browser does: converted pictures and, with Pillow, a plain cover when it has none."""
    images = covers.pictures_for(book)
    cover = None
    if not book.cover:
        jpeg = covers.draw_cover(book, style=getattr(book, 'cover_style', None))
        if jpeg:
            cover = {'bytes': jpeg, 'mime': 'image/jpeg'}
    return build_epub(book, kepub=device == 'kobo', images=images, cover=cover)


def notes_name(epub_name):
    base = epub_name[:-len('.kepub.epub')] if epub_name.endswith('.kepub.epub') else epub_name[:-len('.epub')]
    return base + ' - what was mended.txt'


def write_file(path, data):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def free_name(folder, name, taken):
    """A file name in folder that nothing else made in this run, or already there, is using."""
    stem, ext = (name[:-11], '.kepub.epub') if name.endswith('.kepub.epub') else os.path.splitext(name)
    k = 1
    candidate = name
    while os.path.join(folder, candidate) in taken:
        k += 1
        candidate = '%s (%d)%s' % (stem, k, ext)
    return candidate


# ---------------------------------------------------------------- summary: what the browser's model makes of each file


REPO_FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'tests', 'fixtures')


def summary_books(path, fixtures=None, password=None):
    """The books in a file as tests/summary.js reads them: a PDF with saved pdf.js output (NAME.items.json) in fixtures is
    read from that, as the browser would read it."""
    name = os.path.basename(path)
    saved = os.path.join(fixtures, re.sub(r'(?i)\.pdf$', '.items.json', name)) if fixtures else None
    if saved and name.lower().endswith('.pdf') and os.path.exists(saved):
        data, _ = read_bytes(path)
        with open(saved, encoding='utf-8') as f:
            d = json.load(f)
        return [read_pdf_pages(d['pages'], name, {'info': d.get('info'), 'size': len(data or b'')})]
    return read_books(path, prepare=False, password=password)[0]


def summarise(path, fixtures=REPO_FIXTURES, password=None):
    """The same shape as tests/summary.js prints."""
    books = summary_books(path, fixtures, password)
    return [{
        'file': b.file_name, 'format': b.format, 'unreadable': bool(b.unreadable), 'locked': bool(b.locked),
        'title': b.meta['title'], 'authors': [[a['name'], a['sort']] for a in b.meta['authors']], 'language': b.meta['language'],
        'series': b.meta['series'] or '', 'seriesIndex': b.meta['seriesIndex'] or '', 'cover': bool(b.cover),
        'chapters': [[c.title, chapter_words(c)] for c in b.chapters],
        'issues': [[i['code'], i['level'], i.get('fixed')] for i in b.issues],
        'pictures': len(b.resources), 'text': '' if b.unreadable else book_to_text(b),
    } for b in books]


def cmd_summary(args):
    out = []
    for f in args.files:
        out.extend(summarise(f, args.fixtures, args.password))
    emit(json.dumps(out, indent=1, ensure_ascii=False) + '\n')
    return 0


# ---------------------------------------------------------------- check


def describe(book):
    """One line: what a book is, what would get it turned away, and what still needs you."""
    if book.unreadable:
        return 'cannot be made: ' + book.unreadable
    what = FORMAT_NAMES.get(book.format) or book.format
    who = ', '.join(a['name'] for a in book.meta['authors'])
    line = '%s, "%s"%s' % (what, book.meta['title'], ' by ' + who if who else '')
    stops = [i['title'] for i in book.issues if i['level'] == 'stop']
    needs = [i['title'] for i in book.issues if i.get('fixed') is False and i['level'] != 'note']
    if stops:
        line += '. Would be turned away: ' + '; '.join(stops)
    if needs:
        line += '. Needs you: ' + '; '.join(needs)
    return line + '.'


def cmd_check(args):
    entries = []
    for path, rel in gather(args.paths):
        books, _ = read_books(path, password=args.password)
        for b in books:
            entries.append((shown_name(rel, b), b))
    turned = 0
    for shown, b in entries:
        stop = not b.unreadable and any(i['level'] == 'stop' for i in b.issues)
        turned += stop
        needs = any(i.get('fixed') is False and i['level'] != 'note' for i in b.issues)
        tag = 'cannot' if b.unreadable else 'mend' if stop else 'needs' if needs else 'ready'
        say('[%-6s] %s: %s' % (tag, shown, describe(b)))
    books = [b for _, b in entries]
    st = pile_summary(books)
    say('%s: %d ready to make, %d would be turned away as they are, %d cannot be made; %s need you.'
        % (plural(st['files'], 'file'), st['ready'], turned, st['cannot'], plural(st['needs'], 'thing')))
    if args.report:
        write_file(args.report, html_report(entries).encode('utf-8'))
        say('Report written to %s.' % args.report)
    if args.csv:
        write_file(args.csv, pile_csv(books, names=[shown for shown, _ in entries]).encode('utf-8'))
        say('Catalogue written to %s.' % args.csv)
    return 1 if turned or st['cannot'] else 0


# ---------------------------------------------------------------- make (and watch)


class MadeLog:
    """What has been made into an output folder, keyed by a fingerprint of each input's bytes."""

    def __init__(self, folder):
        self.path = os.path.join(folder, MADE_LOG)
        self.folder = folder
        try:
            with open(self.path, encoding='utf-8') as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault('made', {})

    def done(self, key, flavour, notes):
        """The books made earlier from these bytes, if they (and their notes, when wanted) are all still there."""
        outs = (self.data['made'].get(key) or {}).get(flavour)
        if not outs or (notes and not outs.get('notes')):
            return None
        wanted = outs['books'] + (outs.get('notes') or [] if notes else [])
        return outs['books'] if all(os.path.exists(os.path.join(self.folder, o)) for o in wanted) else None

    def owned(self, source):
        """Output files earlier runs made from this source path (they may be replaced)."""
        found = set()
        for entry in self.data['made'].values():
            if entry.get('source') == source:
                for flavour in ('epub', 'kepub'):
                    for o in (entry.get(flavour) or {}).get('books', []) + (entry.get(flavour) or {}).get('notes', []):
                        found.add(os.path.join(self.folder, o))
        return found

    def record(self, key, source, flavour, books, notes):
        for k in [k for k, e in self.data['made'].items() if e.get('source') == source and k != key]:
            del self.data['made'][k]
        entry = self.data['made'].setdefault(key, {'source': source})
        entry['source'] = source
        entry[flavour] = {'books': books, 'notes': notes, 'when': now_iso()}

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=1, ensure_ascii=False)


class Maker:
    """Makes e-books into an output folder, keeping sub-folders and skipping inputs already made."""

    def __init__(self, out, device, notes=False, force=False, password=None):
        self.out, self.device, self.notes, self.force, self.password = out, device, notes, force, password
        self.flavour = 'kepub' if device == 'kobo' else 'epub'
        self.log = MadeLog(out)
        self.taken = set()
        self.made = self.skipped = self.failed = 0

    def make_path(self, path, rel):
        data, why = read_bytes(path)
        if data is None:
            say('[cannot] %s: this file could not be read from the disk (%s).' % (rel, why))
            self.failed += 1
            return
        key = fingerprint(data)
        before = None if self.force else self.log.done(key, self.flavour, self.notes)
        if before:
            say('[same  ] %s: already made as %s.' % (rel, ', '.join(before)))
            self.skipped += 1
            return
        books = open_file(data, os.path.basename(path), password=self.password)
        folder = os.path.join(self.out, os.path.dirname(rel))
        source = os.path.abspath(path)
        mine = self.log.owned(source)
        made_books, made_notes = [], []
        for b in books:
            covers.prepare(b)
            shown = shown_name(rel, b)
            if b.unreadable:
                say('[cannot] %s: %s' % (shown, describe(b)))
                self.failed += 1
                continue
            try:
                made = make_one(b, self.device)
            except Exception as e:  # a book that trips the writer is reported, and the rest are still made
                say('[cannot] %s: something went wrong while making it (%s).' % (shown, str(e) or type(e).__name__))
                self.failed += 1
                continue
            taken = self.taken | {p for p in self._existing(folder) if p not in mine}
            name = free_name(folder, made.name, taken)
            target = os.path.join(folder, name)
            write_file(target, made.bytes)
            self.taken.add(target)
            made_books.append(os.path.relpath(target, self.out))
            extra = ''
            if self.notes:
                note = os.path.join(folder, notes_name(name))
                write_file(note, ('\ufeff' + mend_report(b)).encode('utf-8'))
                self.taken.add(note)
                made_notes.append(os.path.relpath(note, self.out))
                extra = ' and its notes'
            mended = sum(1 for i in b.issues if i['level'] != 'note' and i.get('fixed') is not False)
            say('[made  ] %s: %s (%s, %s mended)%s.' % (shown, os.path.relpath(target, self.out), size_text(len(made.bytes)),
                                                       plural(mended, 'fault'), extra))
            self.made += 1
        if made_books:
            self.log.record(key, source, self.flavour, made_books, made_notes)
        self.log.save()

    @staticmethod
    def _existing(folder):
        try:
            return {os.path.join(folder, f) for f in os.listdir(folder)}
        except OSError:
            return set()

    def finish(self):
        say('%s made, %d already made, %d could not be made. Output in %s.' % (plural(self.made, 'book'), self.skipped, self.failed, self.out))
        return 1 if self.failed else 0


def cmd_make(args):
    maker = Maker(args.out, args.device, notes=args.notes, force=args.force, password=args.password)
    for path, rel in gather(args.paths, skip=args.out):
        maker.make_path(path, rel)
    return maker.finish()


def cmd_watch(args):
    if not os.path.isdir(args.inbox):
        say('The inbox %s is not a folder.' % args.inbox, err=True)
        return 2
    maker = Maker(args.out, args.device, notes=args.notes, password=args.password)
    pending, done = {}, {}
    say('Watching %s; e-books go to %s.%s' % (args.inbox, args.out, '' if args.once else ' Press Ctrl+C to stop.'))
    try:
        while True:
            for path, rel in gather([args.inbox], skip=args.out):
                try:
                    stamp = (os.path.getsize(path), os.path.getmtime(path))
                except OSError:
                    continue
                if done.get(path) == stamp:
                    continue
                # a file still being copied in changes between looks; wait until it has settled
                if args.once or pending.get(path) == stamp:
                    maker.make_path(path, rel)
                    done[path] = stamp
                else:
                    pending[path] = stamp
            if args.once:
                break
            time.sleep(max(1.0, args.interval))
    except KeyboardInterrupt:
        say('Stopped watching.')
    return maker.finish() if args.once else 0


# ---------------------------------------------------------------- details: edit titles and authors in a spreadsheet

DETAIL_FIELDS = [('Title', 'title'), ('Authors', 'authors'), ('Series', 'series'), ('Number', 'seriesIndex'), ('Language', 'language'),
                 ('Publisher', 'publisher'), ('Description', 'description')]


def detail_row(b):
    """A book's details as a spreadsheet row (the first cell, its path, is left empty)."""
    m = b.meta
    return ['', b.file_name if b.from_zip else '', m['title'], '; '.join(a['name'] for a in m['authors']), m['series'], m['seriesIndex'],
            m['language'], m['publisher'], m['description']]


def cmd_details(args):
    if args.template:
        rows = [DETAIL_COLUMNS]
        for path, _ in gather(args.paths):
            books, _ = read_books(path, password=args.password)
            for b in books:
                if b.unreadable:
                    say('[skip  ] %s: %s' % (shown_name(path, b), describe(b)), err=True)
                    continue
                rows.append([path] + detail_row(b)[1:])
        buf = io.StringIO()
        csv.writer(buf, lineterminator='\r\n').writerows(rows)
        write_file(args.template, ('\ufeff' + buf.getvalue()).encode('utf-8'))
        say('%s written to %s. Edit it in a spreadsheet, then run: details --apply %s --out FOLDER'
            % (plural(len(rows) - 1, 'row'), args.template, args.template))
        return 0
    if not args.out:
        say('details --apply needs --out FOLDER for the e-books it makes.', err=True)
        return 2
    try:
        with open(args.apply, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
    except OSError as e:
        say('Could not read %s (%s).' % (args.apply, e.strerror), err=True)
        return 2
    missing = [c for c in ('File', 'Title') if rows and c not in rows[0]]
    if missing:
        say('%s has no %s column; make it with details --template.' % (args.apply, ' or '.join(missing)), err=True)
        return 2
    maker = Maker(args.out, args.device, notes=args.notes, force=True, password=args.password)
    by_file = {}
    for r in rows:
        by_file.setdefault(r.get('File') or '', []).append(r)
    for path, file_rows in by_file.items():
        books, _ = read_books(path, password=args.password)
        rel = path if not os.path.isabs(path) and not os.path.normpath(path).startswith('..') else os.path.basename(path)
        folder = os.path.join(args.out, os.path.dirname(rel))
        for r in file_rows:
            inside = (r.get('Inside zip') or '').strip()
            b = next((x for x in books if (x.file_name == inside if inside else True)), None)
            if not b or b.unreadable:
                say('[cannot] %s: %s' % (path + (': ' + inside if inside else ''), describe(b) if b else 'not found in the file.'))
                maker.failed += 1
                continue
            # only what was changed in the spreadsheet is applied, so an author's own filing name survives
            now = dict(zip(DETAIL_COLUMNS[2:], detail_row(b)[2:]))
            edits = {key: r[col] for col, key in DETAIL_FIELDS if col in r and r[col] is not None and r[col] != now[col]}
            if 'title' in edits and not edits['title'].strip():
                del edits['title']
            apply_meta(b, edits)
            made = make_one(b, args.device)
            name = free_name(folder, made.name, maker.taken)
            target = os.path.join(folder, name)
            write_file(target, made.bytes)
            maker.taken.add(target)
            if args.notes:
                write_file(os.path.join(folder, notes_name(name)), ('\ufeff' + mend_report(b)).encode('utf-8'))
            say('[made  ] %s: %s, "%s".' % (shown_name(path, b), os.path.relpath(target, args.out), b.meta['title']))
            maker.made += 1
    return maker.finish()


# ---------------------------------------------------------------- bind


def cmd_bind(args):
    books = []
    for path, rel in gather(args.files):
        found, _ = read_books(path, password=args.password)
        for b in found:
            if b.unreadable:
                say('[skip  ] %s: %s' % (shown_name(rel, b), describe(b)), err=True)
            else:
                books.append(b)
    if not books:
        say('Nothing to bind: none of the files could be read.', err=True)
        return 1
    meta = {'title': args.title}
    if args.author:
        meta['authors'] = [{'name': n, 'sort': author_sort(n)} for n in split_authors(args.author)]
    bound = bind_books(books, meta)
    covers.prepare(bound)
    made = make_one(bound, args.device)
    write_file(args.out, made.bytes)
    say('Bound %s into %s (%s, %s).' % (plural(len(books), 'book'), args.out, plural(made.chapters, 'chapter'), size_text(len(made.bytes))))
    return 0


# ---------------------------------------------------------------- kindle: email books to a Send to Kindle address


def parse_server(text, ssl_on, starttls):
    host, port = text, None
    if text.startswith('['):
        host, _, rest = text[1:].partition(']')
        port = rest[1:] if rest.startswith(':') else None
    elif text.count(':') == 1:
        host, port = text.split(':')
    default = 465 if ssl_on else 587 if starttls else 25
    return host, int(port) if port else default


def read_sent(folder):
    try:
        with open(os.path.join(folder, SENT_LOG), encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def note_sent(folder, rows):
    path = os.path.join(folder, SENT_LOG)
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8', newline='') as f:
        w = csv.writer(f, lineterminator='\r\n')
        if new:
            w.writerow(SENT_COLUMNS)
        w.writerows(rows)


def cmd_kindle(args):
    files = gather(args.files, accept=lambda f: f.lower().endswith('.epub') and not f.lower().endswith('.kepub.epub'))
    outputs, already = [], []
    for path, _ in files:
        data, why = read_bytes(path)
        if data is None:
            say('[cannot] %s: could not be read (%s).' % (path, why), err=True)
            continue
        fp = fingerprint(data)
        folder = os.path.dirname(os.path.abspath(path))
        name = os.path.basename(path)
        if any(r.get('File') == name and r.get('Fingerprint') == fp and (r.get('To') or '').lower() == args.to.lower() for r in read_sent(folder)):
            already.append(path)
            continue
        outputs.append({'name': name, 'size': len(data), 'path': path, 'fingerprint': fp, 'folder': folder})
    plan = send_plan(outputs, 'kindle')
    for p in already:
        say('[sent  ] %s: already sent to %s.' % (p, args.to))
    for k, mail in enumerate(plan['emails']):
        say('Email %d of %d: %s, %s.' % (k + 1, len(plan['emails']), plural(len(mail['files']), 'book'), size_text(mail['bytes'])))
        for o in mail['files']:
            say('    %s (%s)' % (o['path'], size_text(o['size'])))
    for o in plan['web']:
        say('[web   ] %s (%s) is over 50 MB, too big for email: drag it onto the Send to Kindle web page, which takes files up to 200 MB.'
            % (o['path'], size_text(o['size'])))
    for o in plan['tooBig']:
        say('[toobig] %s (%s) is over 200 MB, more than Send to Kindle takes at all. Copy it over with a cable instead.' % (o['path'], size_text(o['size'])))
    if not plan['emails']:
        say('Nothing to email.')
        return 0
    if args.dry_run:
        say('Dry run: nothing was sent.')
        return 0
    password = os.environ.get('POCKET_SMTP_PASSWORD')
    if args.user and not password:
        say('Set the mail password in the POCKET_SMTP_PASSWORD environment variable; it is never taken on the command line.', err=True)
        return 2
    host, port = parse_server(args.smtp, args.ssl, args.starttls)
    try:
        server = smtplib.SMTP_SSL(host, port, timeout=120) if args.ssl else smtplib.SMTP(host, port, timeout=120)
        try:
            if args.starttls:
                server.starttls()
            if args.user:
                server.login(args.user, password)
            for k, mail in enumerate(plan['emails']):
                msg = EmailMessage()
                msg['From'], msg['To'] = args.sender, args.to
                msg['Subject'] = 'Books for your Kindle (%d of %d)' % (k + 1, len(plan['emails']))
                msg.set_content('%s from Pocket edition:\n\n%s\n' % (plural(len(mail['files']), 'book'), '\n'.join(o['name'] for o in mail['files'])))
                for o in mail['files']:
                    with open(o['path'], 'rb') as f:
                        msg.add_attachment(f.read(), maintype='application', subtype='epub+zip', filename=o['name'])
                server.send_message(msg)
                stamp = now_iso()
                for folder in sorted({o['folder'] for o in mail['files']}):
                    note_sent(folder, [[o['name'], o['size'], o['fingerprint'], args.to, stamp] for o in mail['files'] if o['folder'] == folder])
                say('[sent  ] email %d of %d: %s.' % (k + 1, len(plan['emails']), ', '.join(o['name'] for o in mail['files'])))
        finally:
            try:
                server.quit()
            except smtplib.SMTPException:
                pass
    except (smtplib.SMTPException, OSError) as e:
        say('Sending stopped: %s' % e, err=True)
        return 1
    return 0


# ---------------------------------------------------------------- text


def cmd_text(args):
    books, _ = read_books(args.file, prepare=False, password=args.password)
    usable = [b for b in books if not b.unreadable]
    for b in books:
        if b not in usable:
            say('%s: %s' % (b.file_name, describe(b)), err=True)
    if not usable:
        return 1
    text = '\n'.join(book_to_text(b) for b in usable)
    if args.out:
        write_file(args.out, ('\ufeff' + text).encode('utf-8'))
        say('Plain text written to %s.' % args.out)
    else:
        emit(text)
    return 0


# ---------------------------------------------------------------- the parser

ABOUT = ('Make and mend e-books from your own files, as the Pocket edition browser app does, for whole folders at once. '
         'Reads EPUB, Kindle .mobi and .prc, FictionBook, Word .docx, saved web pages, plain text and Markdown.')
COMMANDS = {
    'summary': ('print what is found in each file, as JSON',
                'Print, as JSON, what is found in each file: the same shape as tests/summary.js prints.'),
    'check': ('list the faults in every book in some folders',
              'Read every e-book or document in the files and folders named (folders are searched to the bottom) and say what each '
              'is, what would get it turned away and what needs you. Exit status is 0 when nothing would be turned away and nothing '
              'is unreadable, and 1 otherwise.'),
    'make': ('make mended e-books from files and folders',
             'Make a mended EPUB (or a Kobo .kepub.epub) from every file, keeping sub-folders. Files already made from the same bytes '
             'are skipped (a log is kept in the output folder). Exit status is 1 if anything could not be made.'),
    'details': ('edit titles, authors and series in a spreadsheet',
                "With --template, write a spreadsheet (CSV) of each book's title, authors, series, number, language, publisher and "
                'description. Edit it, then use --apply to make the books with those details. Rows are matched by file path; only '
                "the cells you change are used, and an empty title keeps the book's own."),
    'bind': ('bind several files into one book', 'Bind several files (notes, articles, chapters) into one book with one contents list.'),
    'kindle': ('email EPUBs to a Send to Kindle address',
               'Email EPUBs to your Send to Kindle address, at most 25 files and 50 MB in each email. A log of what was sent is kept '
               'beside the files, so running it again does not send them twice. The mail password is read from the '
               'POCKET_SMTP_PASSWORD environment variable, never from the command line.'),
    'watch': ('make e-books from whatever arrives in a folder',
              'Watch a folder: every new or changed file in it is made into an e-book in the output folder. Press Ctrl+C to stop.'),
    'text': ('the book as plain text', 'Write the book as plain text, to the screen or to a file.'),
}
NOTES_HELP = 'write a "what was mended" text file beside each book'


def parser():
    p = argparse.ArgumentParser(prog='python -m pocket_edition', description=ABOUT)
    sub = p.add_subparsers(dest='command', required=True, metavar='command')
    devices = sorted(DEVICES)

    def command(name, run):
        short, long = COMMANDS[name]
        s = sub.add_parser(name, help=short, description=long)
        s.set_defaults(run=run)
        return s

    def device(s, what='the reader they are for'):
        s.add_argument('--device', choices=devices, default='kindle', help=what + '; default kindle')

    def password(s):
        s.add_argument('--password', help='the password for PDFs locked with one (it is only used to unlock them)')

    s = command('summary', cmd_summary)
    s.add_argument('files', nargs='+', metavar='FILE')
    s.add_argument('--fixtures', metavar='DIR', default=REPO_FIXTURES if os.path.isdir(REPO_FIXTURES) else None,
                   help='read a PDF from the pdf.js output saved beside its name (NAME.items.json) in this folder, as '
                        'tests/summary.js does; default: the repository\'s tests/fixtures, when there is one')
    password(s)

    s = command('check', cmd_check)
    s.add_argument('paths', nargs='+', metavar='PATH')
    s.add_argument('--report', metavar='FILE.html', help='also write a report you can open in a browser')
    s.add_argument('--csv', metavar='FILE.csv', help='also write a catalogue for a spreadsheet')
    password(s)

    s = command('make', cmd_make)
    s.add_argument('paths', nargs='+', metavar='PATH')
    s.add_argument('--out', required=True, metavar='DIR', help='the folder the e-books go in')
    device(s, 'the reader they are for (kobo makes .kepub.epub files)')
    s.add_argument('--notes', action='store_true', help=NOTES_HELP)
    s.add_argument('--force', action='store_true', help='make every book again, even ones already made')
    password(s)

    s = command('details', cmd_details)
    mode = s.add_mutually_exclusive_group(required=True)
    mode.add_argument('--template', metavar='CSV', help='write the spreadsheet for the files and folders named')
    mode.add_argument('--apply', metavar='CSV', help='make the books listed in an edited spreadsheet')
    s.add_argument('paths', nargs='*', metavar='PATH')
    s.add_argument('--out', metavar='DIR', help='with --apply: the folder the e-books go in')
    device(s)
    s.add_argument('--notes', action='store_true', help=NOTES_HELP)
    password(s)

    s = command('bind', cmd_bind)
    s.add_argument('files', nargs='+', metavar='FILE')
    s.add_argument('--title', required=True, help='the title of the bound book')
    s.add_argument('--author', help='its author or editor (several may be given, separated by semicolons)')
    s.add_argument('--out', required=True, metavar='FILE.epub', help='where to write it')
    device(s, "the reader it is for (kobo makes Kobo's own flavour)")
    password(s)

    s = command('kindle', cmd_kindle)
    s.add_argument('files', nargs='+', metavar='FILE', help='EPUB files, or folders of them')
    s.add_argument('--to', required=True, metavar='ADDRESS', help='your Kindle address (it ends in @kindle.com)')
    s.add_argument('--sender', required=True, metavar='ADDRESS', help='an address you have approved in your Amazon account')
    s.add_argument('--smtp', required=True, metavar='HOST[:PORT]', help='your mail server for sending')
    s.add_argument('--user', metavar='NAME', help='the name to log in to the mail server with')
    secure = s.add_mutually_exclusive_group()
    secure.add_argument('--starttls', action='store_true', help='switch to an encrypted connection after connecting (usually port 587)')
    secure.add_argument('--ssl', action='store_true', help='connect encrypted from the start (usually port 465)')
    s.add_argument('--dry-run', action='store_true', help='print the plan and send nothing')

    s = command('watch', cmd_watch)
    s.add_argument('inbox', metavar='INBOX')
    s.add_argument('--out', required=True, metavar='OUTBOX', help='the folder the e-books go in')
    device(s)
    s.add_argument('--interval', type=float, default=10.0, metavar='SECONDS', help='how often to look, in seconds; default 10')
    s.add_argument('--notes', action='store_true', help=NOTES_HELP)
    s.add_argument('--once', action='store_true', help='make what is there now, then stop')
    password(s)

    s = command('text', cmd_text)
    s.add_argument('file', metavar='FILE')
    s.add_argument('--out', metavar='FILE.txt', help='write it to this file instead of the screen')
    password(s)
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.command == 'details' and args.template and not args.paths:
        p.error('details --template needs the files or folders to list')
    if args.command == 'kindle':
        try:
            parse_server(args.smtp, args.ssl, args.starttls)
        except ValueError:
            p.error('--smtp should be a host name, perhaps with :PORT after it')
    return args.run(args)
