"""The command line: python -m carboncopy <command>. Run with --help for the list."""

import argparse
import datetime
import fnmatch
import json
import os
import re
import sys
import time

from . import __version__, archive, core, export, files, headers as hd, sources

# Notes that mean part of a message could not be read; check exits with 1 when any turn up.
PROBLEM_NOTES = {'cut-short', 'no-end-boundary', 'damaged-base64', 'encrypted', 'rights-protected', 'locked-zip',
                 'nested-limit', 'ole-object'}
QUIET_NOTES = {'deleted', 'tnef-opened', 'rtf-body', 'html-from-rtf'}
KINDS = ['documents', 'spreadsheets', 'pictures', 'invitations', 'messages', 'other']


class UsageError(Exception):
    pass


def plural(n, one, many=None):
    return '{:,} {}'.format(n, one if n == 1 else (many or one + 's'))


PROGRESS = sources.QUIET  # replaced in main() by a line on stderr, when stderr is a terminal
OPENED = []  # libraries to close (removing anything unpacked) when the command ends


def out(text=''):
    PROGRESS.clear()
    print(text)


def err(text):
    PROGRESS.clear()
    print(text, file=sys.stderr)


def library(paths, exclude=(), **options):
    """Read the sources, with progress for big files, closed (and tidied up) when the command ends."""
    lib = sources.Library(gather(paths, exclude), progress=PROGRESS, **options)
    OPENED.append(lib)
    return lib


def write_json(value):
    text = core._SURR.sub(lambda m: '\\u%04x' % ord(m.group()), json.dumps(value, ensure_ascii=False, indent=1)) + '\n'
    buffer = getattr(sys.stdout, 'buffer', None)
    if buffer is None:
        sys.stdout.write(text)
        return
    sys.stdout.flush()
    buffer.write(text.encode('utf-8'))
    buffer.flush()


def gather(paths, exclude=()):
    try:
        return sources.find(paths, exclude)
    except FileNotFoundError as e:
        raise UsageError('There is no file or folder called %s.' % e.args[0]) from e


def when(m):
    lp = files.display_date(m)
    return lp['date'] + ' ' + lp['time'] + ' (' + lp['zone'] + ')' if lp else 'no date'


def kind_of(att):
    """The browser app's sorting of attachments into kinds."""
    n, t = att.name.lower(), (att.type or '').lower()
    if att.nested or t == 'message/rfc822' or re.search(r'\.(eml|msg)\Z', n):
        return 'messages'
    if t.startswith('image/') or re.search(r'\.(png|jpe?g|gif|webp|heic|bmp|tiff?)\Z', n):
        return 'pictures'
    if re.search('calendar|ics', t) or n.endswith('.ics'):
        return 'invitations'
    if re.search(r'\.(csv|xlsx?|ods|numbers|tsv)\Z', n) or re.search('spreadsheet|excel|csv', t):
        return 'spreadsheets'
    if re.search(r'\.(pdf|docx?|odt|rtf|txt|pages|pptx?|odp|md)\Z', n) or re.search('pdf|word|text/plain|presentation', t):
        return 'documents'
    return 'other'


def save_file(folder, name, data):
    """Save data as folder/name without overwriting anything different. Returns (path, already there)."""
    os.makedirs(folder, exist_ok=True)
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.exists(path):
        if archive.same_file(path, data):
            return path, True
        path = os.path.join(folder, '%s (%d)%s' % (base, n, ext))
        n += 1
    archive.write_atomic(path, data)
    return path, False


# ---------------------------------------------------------------------------
# open and watch

def open_message(m, folder, write_eml):
    """Save one message's files (and those inside attached messages) and, unless it came as an .eml, the message."""
    lines, seen = [], set()

    def save_atts(msg, inside):
        for a in files.visible_attachments(msg):
            sha = files.attachment_sha(a)
            if sha in seen:
                continue
            seen.add(sha)
            path, there = save_file(folder, export.safe_name(a.name, 100), a.data)
            where = ' (inside the attached message "%s")' % inside if inside else ''
            lines.append('    %s, %s%s%s' % (os.path.basename(path), export.human_size(a.size), where, ', already there' if there else ''))
            if a.nested is not None and len(lines) < 500:
                save_atts(a.nested, a.nested.subject or a.name)

    save_atts(m, '')
    out('  ' + (m.subject or '(no subject)'))
    out('  From %s, %s' % (hd.format_address(m.from_) or 'an unknown sender', when(m)))
    if lines:
        out('  %s saved in %s:' % (plural(len(lines), 'file'), folder))
        for line in lines:
            out(line)
    else:
        out('  No files came with this message.')
    if write_eml:
        path, there = save_file(folder, export.eml_file_name(m), export.export_eml(m))
        out('  The message is saved as %s%s, which any mail program opens.' % (os.path.basename(path), ' (already there)' if there else ''))
    for n in m.notes:
        if n.code not in ('rtf-body', 'html-from-rtf'):
            out('  Note: ' + n.text + (' (' + n.extra + ')' if n.extra else ''))


def open_file(item, folder, per_file_folder):
    """What open and watch do for one file. Returns True when the file could be read."""
    mf = sources.MailFile(item.path, item.name, progress=PROGRESS)
    try:
        return _open_file(mf, folder, per_file_folder)
    finally:
        mf.close()


def _open_file(mf, folder, per_file_folder):
    count = 0
    for _, m in mf.read():
        if count == 0:
            out(mf.name + (': ' + mf.result.label if mf.result else ''))
        count += 1
        target = folder
        if count > 1:
            out()
        if mf.kind in ('mbox', 'zip'):
            target = os.path.join(folder, '' if per_file_folder else export.safe_name(mf.name) + ' contents',
                                  export.eml_file_name(m)[:-4])
        open_message(m, target, mf.kind != 'eml')
    r = mf.result
    if r.error:
        out('%s could not be opened. %s' % (mf.name, r.error['text']))
        return False
    if count == 0:
        out('%s: %s, with no messages inside.' % (mf.name, r.label))
    elif mf.kind in ('mbox', 'zip'):
        proper = r.label.split()[0] in ('Google', 'Thunderbird', 'Outlook', 'Apple')
        out('  That was a %s holding %s.' % (r.label if proper else r.label[0].lower() + r.label[1:], plural(count, 'message')))
    for n in r.notes:
        out('  Note: ' + n.text)
    for p in mf.problems:
        out('  ' + p)
    return not mf.problems


def cmd_open(args):
    folders = [p for p in args.files if os.path.isdir(p)]
    if folders:
        raise UsageError('%s is a folder. open works on files; to read a whole folder, use archive, extract or list.' % folders[0])
    found = gather(args.files)
    ok = True
    for k, item in enumerate(found):
        if k:
            out()
        folder = args.out or os.path.dirname(os.path.abspath(item.path))
        ok = open_file(item, folder, False) and ok
    return 0 if ok else 1


def cmd_watch(args):
    folder = args.folder
    if not os.path.isdir(folder):
        raise UsageError('There is no folder called %s.' % folder)
    opened = os.path.join(folder, 'opened')
    state_path = os.path.join(opened, '.carboncopy-watch.json')
    try:
        with open(state_path, encoding='utf-8') as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        state = {}
    waiting, done, left = {}, 0, 0
    if not args.once:
        out('Watching %s for mail files every %g seconds. Press Ctrl+C to stop.' % (folder, args.interval))
    try:
        while True:
            for entry in sorted(os.scandir(folder), key=lambda e: e.name):
                if not entry.is_file() or entry.name.startswith('.') or entry.name in sources.JUNK_NAMES:
                    continue
                try:
                    st = entry.stat()
                    sig = [st.st_size, st.st_mtime_ns]
                    if state.get(entry.name) == sig:
                        continue
                    if not args.once and waiting.get(entry.name) != sig:
                        waiting[entry.name] = sig  # wait one round in case it is still being copied in
                        continue
                    with open(entry.path, 'rb') as fh:
                        kind = files.sniff(entry.name, fh.read(8192))
                except OSError:
                    continue  # gone again, or not ready to be read: look next time
                if kind in sources.NOT_MAIL:
                    left += 1
                else:
                    target, n = os.path.join(opened, entry.name), 2
                    while os.path.exists(target):
                        target = os.path.join(opened, '%s (%d)' % (entry.name, n))
                        n += 1
                    open_file(sources.Found(entry.path, entry.name, True), target, True)
                    out()
                    done += 1
                state[entry.name] = sig
                archive.write_atomic(state_path, json.dumps(state, indent=1).encode('utf-8'))
            if args.once:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        out('Stopped watching.')
    if args.once:
        out('Opened %s into %s%s.' % (plural(done, 'mail file'), opened, '; left %s alone' % plural(left, 'other file') if left else ''))
    return 0


# ---------------------------------------------------------------------------
# reading many files: check, list, summary

def note_lines(mf, notes, count):
    lines = []
    for n in mf.result.notes:
        lines.append(n.text)
    if mf.result.deleted:
        lines.append('%s deleted in your mail program but still in the file.' % plural(mf.result.deleted, 'message was', 'messages were'))
    for code, k in notes.items():
        if code not in QUIET_NOTES:
            lines.append(('%s: ' % plural(k, 'message') if count > 1 else '') + core.NOTE_TEXT.get(code, code))
    return lines + mf.problems


def cmd_check(args):
    notes = {}

    def count_notes(mf, m):
        mine = notes.setdefault(id(mf), {})
        for n in m.notes:
            mine[n.code] = mine.get(n.code, 0) + 1

    lib = library(args.sources, lights=False, on_message=count_notes)
    shown = lib.shown_files()
    tally = {'ok': 0, 'problem': 0, 'not read': 0}
    for mf in shown:
        r, mine = mf.result, notes.get(id(mf), {})
        if r.error:
            status, head = 'not read', r.error['text']
        else:
            bad = mf.problems or any(c in PROBLEM_NOTES for c in mine) or any(n.code in PROBLEM_NOTES for n in r.notes)
            status = 'problem' if bad else 'ok'
            head = '%s, %s%s.' % (r.label, plural(r.count, 'message'), ', from ' + r.made_by if r.made_by and r.kind not in ('msg', 'tnef') else '')
        tally[status] += 1
        out('%-9s %s: %s' % (status, mf.name, head))
        if not r.error:
            for line in note_lines(mf, mine, r.count):
                out(' ' * 10 + line)
    skipped = len(lib.files) - len(shown)
    out()
    out('%s checked: %s read cleanly, %s with problems, %s could not be read%s.' % (
        plural(len(shown), 'file'), '{:,}'.format(tally['ok']), '{:,}'.format(tally['problem']), '{:,}'.format(tally['not read']),
        '; %s in the folders %s not mail and left alone' % (plural(skipped, 'other file'), 'was' if skipped == 1 else 'were') if skipped else ''))
    return 0 if tally['ok'] == len(shown) else 1


def cmd_list(args):
    msgs, rows = [], []

    def take(mf, m):
        if args.json:
            msgs.append(dict(files.summarise(m), file=mf.name))
        if args.csv:
            rows.append(export.csv_row(m))
        if not args.json:
            vis = files.visible_attachments(m)
            lp = files.display_date(m)
            who = (m.from_.name or m.from_.address) if m.from_ else '(no sender)'
            out('%-16s  %-24.24s  %-44.44s  %-8s  %s' % (lp['date'] + ' ' + lp['time'] if lp else 'no date', who,
                                                       m.subject or '(no subject)', plural(len(vis), 'file') if vis else '', mf.name))

    lib = library(args.sources, on_message=take)
    if args.json:
        write_json(msgs)
    if args.csv:
        archive.write_atomic(os.path.abspath(args.csv), core.utf8_bytes(export.csv_text(rows)))
    distinct = len(set(files.group_keys_from([(l.key, l.fp, l.has_id) for l in lib.lights])))
    summary = '%s in %s (%s different).' % (plural(len(lib.lights), 'message'), plural(len(lib.shown_files()), 'file'), '{:,}'.format(distinct))
    if args.csv:
        summary += ' The index is in %s.' % args.csv
    if args.json:
        err(summary)
    else:
        out(summary)
    return report_unread(lib)


def report_unread(lib):
    bad = [mf for mf in lib.shown_files() if mf.result.error or mf.problems]
    for mf in bad:
        for problem in [mf.result.error['text']] if mf.result.error else mf.problems:
            err('Could not read %s: %s' % (mf.name, problem) if mf.result.error else '%s: %s' % (mf.name, problem))
    return 1 if bad else 0


def cmd_summary(args):
    per_file = {}
    lib = library(args.sources, lights=False,
                          on_message=lambda mf, m: per_file.setdefault(id(mf), []).append(files.summarise(m)))
    result = []
    for mf in lib.shown_files():
        r = mf.result
        result.append({'name': r.name, 'kind': r.kind, 'label': r.label, 'error': r.error, 'notes': [n.code for n in r.notes],
                       'count': r.count, 'deleted': r.deleted, 'messages': per_file.get(id(mf), [])})
    if args.json:
        write_json(result)
        return 0
    for f in result:
        out('%s: %s' % (f['name'], f['error']['text'] if f['error'] else '%s, %s' % (f['label'], plural(f['count'], 'message'))))
        for m in f['messages']:
            out('  %s  %s  %s%s' % (m['localDate'] or 'no date', m['fromName'] or '(no sender)', m['subject'] or '(no subject)',
                                    ' [%s]' % plural(len(m['attachments']), 'file') if m['attachments'] else ''))
    return 0


# ---------------------------------------------------------------------------
# keeping: archive, merge, extract

def distinct(lib, include_deleted, known=()):
    firsts = sources.first_of_groups(lib.lights, known)
    deleted = [l for l in firsts if l.deleted]
    kept = firsts if include_deleted else [l for l in firsts if not l.deleted]
    return kept, len(deleted), len(lib.lights) - len(firsts)


def cmd_archive(args):
    folder = os.path.abspath(args.out)
    try:
        arch = archive.Archive(folder, args.scheme)
    except archive.ArchiveError as e:
        raise UsageError(str(e)) from e
    if arch.scheme_changed:
        out('This archive already arranges attachments %s, so it keeps doing that.' % archive.SCHEME_TEXT[arch.scheme].lower())
    lib = library(args.sources, exclude=[folder], detail=True, keep=True)
    kept, deleted, repeats = distinct(lib, args.include_deleted, arch.known())
    out('Read %s: %s.' % (plural(len(lib.shown_files()), 'file'), plural(len(lib.lights), 'message')))
    if not lib.lights:
        out('No messages were found in what was given, so nothing was added.')
    elif kept:
        added, saved = arch.add(lib, kept)
        arch.save()
        out('Added %s and %s to %s.' % (plural(added, 'message'), plural(saved, 'attachment'), folder))
    elif arch.data['messages']:
        out('Nothing new to add: the archive already holds every one of these messages.')
    if repeats:
        out('%s already in the archive or found more than once, so kept once.' % plural(repeats, 'copy was', 'copies were'))
    if deleted and not args.include_deleted:
        out('%s left out because your mail program had deleted %s; add --include-deleted to keep %s.' % (
            plural(deleted, 'message was', 'messages were'), 'it' if deleted == 1 else 'them', 'it' if deleted == 1 else 'them'))
    if arch.data['messages']:
        out('Open %s to read and search all %s.' % (os.path.join(folder, 'index.html'), plural(len(arch.data['messages']), 'message')))
    return report_unread(lib)


def cmd_merge(args):
    target = os.path.abspath(args.out)
    if os.path.exists(target):
        raise UsageError('%s already exists. Choose another name, or move the old one out of the way first.' % args.out)
    lib = library(args.sources, keep=True)
    kept, deleted, repeats = distinct(lib, args.include_deleted)
    with WholeFile(target) as fh:
        for light in export.by_date(kept):
            fh.write(export.export_mbox_one(lib.load(light)))
    out('Wrote %s to %s, oldest first.' % (plural(len(kept), 'message'), args.out))
    if repeats:
        out('%s of messages found more than once left out.' % plural(repeats, 'copy', 'copies'))
    if deleted and not args.include_deleted:
        out('%s deleted in your mail program left out; add --include-deleted to keep them.' % plural(deleted, 'message'))
    return report_unread(lib)


class WholeFile:
    """A file written under a temporary name and put in place only when complete."""

    def __init__(self, path):
        self.path, self.tmp = path, path + '.part'

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        self.fh = open(self.tmp, 'wb')
        return self.fh

    def __exit__(self, kind, value, tb):
        self.fh.close()
        if kind is None:
            os.replace(self.tmp, self.path)
        else:
            os.unlink(self.tmp)


EXTRACT_COLUMNS = ['Saved as', 'Name', 'Kind', 'Size', 'SHA-256', 'Date', 'From', 'From address', 'Subject', 'Source file', 'Message-ID']


def cmd_extract(args):
    kinds = {k.strip() for group in (args.kind or []) for k in group.split(',') if k.strip()}
    unknown = kinds - set(KINDS)
    if unknown:
        raise UsageError('%s is not a kind of file this knows. Use %s.' % (', '.join(sorted(unknown)), ', '.join(KINDS)))
    who = (args.sender or '').lower()
    lib = library(args.sources, exclude=[os.path.abspath(args.out)], inside=True, keep=True)
    kept, _, _ = distinct(lib, args.include_deleted)

    def message_ok(m):
        lp = files.display_date(m)
        if (args.since or args.until) and not lp:
            return False
        if args.since and lp['date'] < args.since.isoformat() or args.until and lp['date'] > args.until.isoformat():
            return False
        return not who or (m.from_ and (who in m.from_.name.lower() or who in m.from_.address.lower()))

    def att_ok(a):
        return (not kinds or kind_of(a) in kinds) and (not args.name or fnmatch.fnmatch(a.name.lower(), args.name.lower()))

    msgs = [m for m in kept if message_ok(m)]
    wanted = {a._sha for m in msgs for a in m.attachments if att_ok(a)}
    msgs = [m for m in msgs if any(a._sha in wanted for a in m.attachments)]
    plan = [p for p in export.plan_attachments(msgs, args.scheme) if not p['dupOf'] and p['sha'] in wanted]
    rows, there = [], 0
    folder = os.path.abspath(args.out)
    for p in plan:
        full = lib.load(p['msg'])
        data = next(a.data for a in files.visible_attachments(full) if files.attachment_sha(a) == p['sha'])
        sub, name = os.path.split(p['path'])
        path, same = save_file(os.path.join(folder, sub), name, data)
        there += same
        m, a, lp = p['msg'], p['att'], files.display_date(p['msg'])
        rows.append([os.path.relpath(path, folder).replace(os.sep, '/'), a.name, kind_of(a).capitalize(), a.size, p['sha'],
                     lp['date'] if lp else '', m.from_.name if m.from_ else '', m.from_.address if m.from_ else '', m.subject,
                     m.source['file'] if m.source else '', m.message_id])
    if rows:
        archive.write_atomic(os.path.join(folder, 'files.csv'), core.utf8_bytes(export.csv_text(rows, EXTRACT_COLUMNS)))
        out('Saved %s from %s in %s%s, with a list in files.csv.' % (
            plural(len(rows), 'file'), plural(len(msgs), 'message'), folder, ' (%s already there)' % '{:,}'.format(there) if there else ''))
    else:
        out('No attachments match among the %s read.' % plural(len(lib.lights), 'message'))
    return report_unread(lib)


# ---------------------------------------------------------------------------

def iso_date(text):
    try:
        if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', text):
            raise ValueError(text)
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError('write dates as YYYY-MM-DD, for example 2026-04-01 (not %r)' % text) from None


def positive(text):
    try:
        v = float(text)
    except ValueError:
        v = 0
    if v <= 0:
        raise argparse.ArgumentTypeError('give the number of seconds between looks, for example 30')
    return v


def build_parser():
    p = argparse.ArgumentParser(
        prog='python -m carboncopy',
        description='Carbon copy opens email files that mail programs will not: winmail.dat, Outlook .msg, .eml, Apple '
                    '.emlx, whole .mbox mailboxes (Google Takeout, Thunderbird) and zips of them. It gets the attachments '
                    'out and keeps copies. Everything happens on this computer; nothing is uploaded.',
        epilog='Examples:\n  python -m carboncopy open ~/Downloads/winmail.dat\n'
               '  python -m carboncopy archive "Takeout/Mail" --out ~/Mail-archive\n'
               '  python -m carboncopy extract ~/Mail-archive/Messages --kind documents --from accounts@ --since 2026-04-01 --out Invoices\n'
               '  python -m carboncopy check ~/Downloads/*.msg\n\n'
               'Mailboxes of any size are read a piece at a time, including one inside a zip such as a Google Takeout\n'
               'download: a compressed one is unpacked into the temporary folder (set TMPDIR to choose where) and\n'
               'removed afterwards. While a big file is read, a progress line is shown if the output is a terminal.',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--version', action='version', version='Carbon copy companion ' + __version__)
    sub = p.add_subparsers(dest='command', metavar='COMMAND')
    sub.required = True

    def add(name, helptext, description):
        return sub.add_parser(name, help=helptext, description=description)

    c = add('open', 'save the attachments and a readable .eml from each mail file',
            'Opens each mail file (winmail.dat, .msg, .eml, .emlx, .mbox or a zip of them), saves its attachments and a '
            'converted .eml next to it, and says in plain words what was inside. Nothing is overwritten: a file already '
            'there with the same contents is left alone, and a different one gets a new name.')
    c.add_argument('files', nargs='+', metavar='FILE', help='mail files to open')
    c.add_argument('--out', metavar='DIR', help='save into this folder instead of next to each file')
    c.set_defaults(run=cmd_open)

    c = add('archive', 'keep mail in a folder with an index and a website to read it',
            'Reads files and whole folders (mailboxes of any size, bare or inside a zip such as a Google Takeout '
            'download, are read a piece at a time) and adds every distinct '
            'message to an archive folder: Messages/<year>/ as .eml files, Attachments/ with each file saved once, '
            'index.csv, index.html to read and search everything in a browser, and Read me.txt. Run it again with more '
            'files, for example every week, and only messages not already there are added.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--out', required=True, metavar='DIR', help='the archive folder (made if it is not there)')
    c.add_argument('--scheme', choices=export.SCHEMES, default='by-sender',
                   help='how to arrange the attachments: a folder for each sender (the default), each month or each '
                        'message, or all in one folder')
    c.add_argument('--include-deleted', action='store_true',
                   help='also keep messages your mail program had deleted but not yet cleared from the file')
    c.set_defaults(run=cmd_archive)

    c = add('merge', 'combine mailboxes and files into one .mbox, each message once',
            'Writes every distinct message from the sources into one mailbox file (mboxrd), oldest first, ready to import '
            'into Thunderbird or Apple Mail. A message found in several files is written once.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--out', required=True, metavar='FILE.mbox', help='the mailbox file to write (it must not exist yet)')
    c.add_argument('--include-deleted', action='store_true', help='also keep messages your mail program had deleted')
    c.set_defaults(run=cmd_merge)

    c = add('extract', 'pull out just the attachments you want, each once',
            'Saves the attachments that match every rule given, each distinct file once, arranged as with archive, plus '
            'files.csv listing them. Messages attached to messages (a forwarded invoice, say) are looked in too, with '
            'their own sender and date. For example every PDF invoice from accounts@ since April: --kind documents '
            '--from accounts@ --since 2026-04-01 --name "*.pdf".')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--out', required=True, metavar='DIR', help='the folder to save the files in')
    c.add_argument('--kind', action='append', metavar='KIND',
                   help='only this kind of file: %s (repeat it, or separate kinds with commas)' % ', '.join(KINDS))
    c.add_argument('--from', dest='sender', metavar='TEXT', help='only from senders whose name or address contains this')
    c.add_argument('--since', type=iso_date, metavar='YYYY-MM-DD', help='only messages sent on or after this day')
    c.add_argument('--until', type=iso_date, metavar='YYYY-MM-DD', help='only messages sent on or before this day')
    c.add_argument('--name', metavar='GLOB', help='only files whose name matches, for example "*.pdf" or "Invoice*"')
    c.add_argument('--scheme', choices=export.SCHEMES, default='by-sender', help='how to arrange the files (as for archive)')
    c.add_argument('--include-deleted', action='store_true', help='also look in messages your mail program had deleted')
    c.set_defaults(run=cmd_extract)

    c = add('list', 'list every message', 'Lists every message in the sources: date, sender, subject, files and where it came from.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--csv', metavar='FILE', help='also write the index as a spreadsheet (the same columns as the browser app\u2019s index.csv)')
    c.add_argument('--json', action='store_true', help='print the list as JSON instead')
    c.set_defaults(run=cmd_list)

    c = add('check', 'say what each file is and whether it read cleanly (for scripts too)',
            'Reports, for each file, what it is, how many messages it holds, any deleted ones, and every problem found. '
            'Exits with 0 when everything read cleanly, 1 when something could not be read or was cut short, encrypted '
            'or damaged, and 2 when the command itself was mistyped.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to check')
    c.set_defaults(run=cmd_check)

    c = add('watch', 'open every mail file that turns up in a folder',
            'Looks in a folder every few seconds and opens each new mail file that appears, saving what was inside into '
            'DIR/opened/<file name>/. Stop it with Ctrl+C.')
    c.add_argument('folder', metavar='DIR', help='the folder to watch, for example your Downloads folder')
    c.add_argument('--interval', type=positive, default=10, metavar='SECONDS', help='how often to look (default 10)')
    c.add_argument('--once', action='store_true', help='open what is there now and stop')
    c.set_defaults(run=cmd_watch)

    c = add('summary', 'what each file holds, message by message (JSON for scripts with --json)',
            'Prints what each file is and a summary of every message in it. With --json the result is a list with one '
            'object per file, in the form the browser app\u2019s model produces, so the two can be compared.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--json', action='store_true', help='print JSON')
    c.set_defaults(run=cmd_summary)
    return p


def main(argv=None):
    try:
        sys.stdout.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass
    global PROGRESS
    parser = build_parser()
    args = parser.parse_args(argv)
    PROGRESS = sources.Progress()
    try:
        return args.run(args)
    except UsageError as e:
        err('carboncopy %s: %s' % (args.command, e))
        return 2
    except BrokenPipeError:
        return 0
    finally:
        PROGRESS.clear()
        while OPENED:
            OPENED.pop().close()
