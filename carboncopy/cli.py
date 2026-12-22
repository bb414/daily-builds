"""The command line: python -m carboncopy <command>. Run with --help for the list."""

import argparse
import datetime
import fnmatch
import json
import os
import re
import sys
import time

from . import __version__, archive, core, export, files, folders, headers as hd, sources, threads, verify

# Notes that mean part of a message could not be read; check exits with 1 when any turn up.
PROBLEM_NOTES = {'cut-short', 'no-end-boundary', 'damaged-base64', 'encrypted', 'rights-protected', 'locked-zip',
                 'nested-limit', 'ole-object'}
QUIET_NOTES = {'deleted', 'tnef-opened', 'rtf-body', 'html-from-rtf'}
KINDS = ['documents', 'spreadsheets', 'pictures', 'invitations', 'messages', 'other']
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November',
          'December']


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


def and_list(items):
    items = list(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1] if len(items) > 1 else ''.join(items)


def as_argument(text):
    return text if re.fullmatch(r'[\w@.,/+-]+', text) else '"%s"' % text


class FolderChoice:
    """Which folders to keep: every one but spam, junk and trash unless --all, with --include and
    --leave-out naming more (any case). A message filed in several folders is kept if any of them is,
    as in the browser app's Keep view."""

    def __init__(self, args):
        self.all = args.all
        self.include = {core.squash(f).lower(): core.squash(f) for f in args.include or []}
        self.leave_out = {core.squash(f).lower(): core.squash(f) for f in args.leave_out or []}
        both = sorted(set(self.include) & set(self.leave_out))
        if both:
            raise UsageError('"%s" is given to both --include and --leave-out; choose one.' % self.include[both[0]])

    def off(self, name):
        low = name.lower()
        if low in self.leave_out:
            return True
        return low not in self.include and not self.all and folders.left_out(name)

    def keeps(self, names):
        return any(not self.off(f) for f in names)

    def sort(self, items):
        """Lights into (kept, left out) by their folders."""
        kept, left = [], []
        for x in items:
            (kept if self.keeps(x.folders) else left).append(x)
        return kept, left

    def report(self, left, seen, say=None):
        """Say how many messages were left out and how to keep them (left and seen hold the folder names
        of the messages left out and of every message), and name any folder asked for that is not there."""
        say = say or out
        if left:
            per = {}
            for names in left:
                for f in names:
                    per[f] = per.get(f, 0) + 1
            order = [f['name'] for f in folders.folder_list_from(left)]
            where = and_list('%s (%s)' % (f, '{:,}'.format(per[f])) for f in order)
            them = 'it' if len(left) == 1 else 'them'
            if all(f.lower() in self.leave_out for f in order):
                say('Left out %s filed only in %s, as asked.' % (plural(len(left), 'message'), where))
            else:
                example = as_argument(next(f for f in order if f.lower() not in self.leave_out))
                say('Left out %s filed only in %s. To keep %s too, add --include %s (or another folder\u2019s name), '
                    'or --all.' % (plural(len(left), 'message'), where, them, example))
        known = {f['name'].lower(): f['name'] for f in folders.folder_list_from(seen)}
        names = list(known.values())
        names = names[:20] + ['%d more' % (len(names) - 20)] if len(names) > 20 else names
        for low, given in sorted(self.include.items()) + sorted(self.leave_out.items()):
            if low not in known:
                err('There is no folder called "%s" in what was read. The folders are %s.' % (given, and_list(names) or 'none'))


def folder_table(rows):
    """rows: (folder, messages, where they went)."""
    width = min(40, max([6] + [len(r[0]) for r in rows]))
    out('  %-*s  %8s  %s' % (width, 'Folder', 'Messages', 'Mailbox file'))
    for name, count, where in rows:
        out('  %-*s  %8s  %s' % (width, name if len(name) <= width else name[:width - 1] + '\u2026', '{:,}'.format(count), where))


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
        out('Watching %s for mail files every %s. Press Ctrl+C to stop.' % (folder, 'second' if args.interval == 1 else '%g seconds' % args.interval))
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


def stamp(m):
    lp = files.display_date(m)
    return lp['date'] + ' ' + lp['time'] if lp else 'no date'


def cmd_list(args):
    choice = FolderChoice(args)
    msgs, rows, lines, entries = [], [], [], []

    def take(mf, m):
        if args.threads:
            entries.append(threads.thread_entry(m))  # of every message, so the numbers stay the same whatever is left out
        if not choice.keeps(folders.folder_names(m)):
            return
        if args.json:
            msgs.append(dict(files.summarise(m), file=mf.name))
        if args.csv:
            rows.append(export.csv_row(m))
        if not args.json:
            vis = files.visible_attachments(m)
            who = (m.from_.name or m.from_.address) if m.from_ else '(no sender)'
            line = '%-16s  %-24.24s  %-44.44s  %-8s  %s' % (stamp(m), who, m.subject or '(no subject)',
                                                          plural(len(vis), 'file') if vis else '', mf.name)
            if args.threads:
                lines.append(line)  # shown once the conversations are known
            else:
                out(line)

    lib = library(args.sources, on_message=take)
    listed, left = choice.sort(lib.lights)
    keys = files.group_keys_from([(l.key, l.fp, l.has_id) for l in listed])
    columns, joined = export.CSV_COLUMNS, ''
    if args.threads:
        every, _ = threads.numbered(files.group_keys_from([(l.key, l.fp, l.has_id) for l in lib.lights]), entries,
                                    [l.date_ms for l in lib.lights])
        numbers = [n for n, l in zip(every, lib.lights) if choice.keeps(l.folders)]
        convos = set(numbers)
        for line, n in zip(lines, numbers):
            out('%5d  %s' % (n, line))
        for m, n in zip(msgs, numbers):
            m['conversation'] = n
        for row, n in zip(rows, numbers):
            row.append(n)
        columns = columns + ['Conversation']
        joined = ', in %s numbered from the oldest%s' % (plural(len(convos), 'conversation'), '' if args.json else ' in the first column')
    if args.json:
        write_json(msgs)
    if args.csv:
        archive.write_atomic(os.path.abspath(args.csv), core.utf8_bytes(export.csv_text(rows, columns)))
    summary = '%s in %s (%s different)%s.' % (plural(len(listed), 'message'), plural(len(lib.shown_files()), 'file'),
                                             '{:,}'.format(len(set(keys))), joined)
    if args.csv:
        summary += ' The index is in %s.' % args.csv
    say = err if args.json else out
    say(summary)
    choice.report([l.folders for l in left], [l.folders for l in lib.lights], say)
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
    choice = FolderChoice(args)
    folder = os.path.abspath(args.out)
    try:
        arch = archive.Archive(folder, args.scheme, args.arrange, args.mailboxes)
    except archive.ArchiveError as e:
        raise UsageError(str(e)) from e
    if arch.scheme_changed:
        out('This archive already arranges attachments %s, so it keeps doing that.' % archive.SCHEME_TEXT[arch.scheme].lower())
    if arch.arrange_changed:
        out('This archive already keeps its .eml files %s, so it keeps doing that.' % archive.ARRANGE_TEXT[arch.arrange])
    lib = library(args.sources, exclude=[folder], detail=True, keep=True)
    kept, deleted, repeats = distinct(lib, args.include_deleted, arch.known())
    kept, left = choice.sort(kept)
    out('Read %s: %s.' % (plural(len(lib.shown_files()), 'file'), plural(len(lib.lights), 'message')))
    boxes = None
    if not lib.lights:
        out('No messages were found in what was given, so nothing was added.')
    elif kept:
        added, saved = arch.add(lib, kept, choice.off)
        boxes = arch.save(choice.off)
        out('Added %s and %s to %s.' % (plural(added, 'message'), plural(saved, 'attachment'), folder))
    elif arch.data['messages']:
        out('Nothing new to add: the archive already holds every one of these messages.')
        if arch.data.get('mailboxes') is not None:
            boxes = arch.refresh_mailboxes(choice.off)
    choice.report([l.folders for l in left], [l.folders for l in lib.lights])
    if boxes:
        out('A mailbox file for each folder, to import into Thunderbird or Apple Mail:')
        folder_table([(f, n, p) for f, n, p in boxes])
    if repeats:
        out('%s already in the archive or found more than once, so kept once.' % plural(repeats, 'copy was', 'copies were'))
    if deleted and not args.include_deleted:
        out('%s left out because your mail program had deleted %s; add --include-deleted to keep %s.' % (
            plural(deleted, 'message was', 'messages were'), 'it' if deleted == 1 else 'them', 'it' if deleted == 1 else 'them'))
    if arch.data['messages']:
        out('Open %s to read and search all %s.' % (os.path.join(folder, 'index.html'), plural(len(arch.data['messages']), 'message')))
    if os.path.exists(arch.path):
        gone = arch.write_checksums()
        if gone:
            named = gone[:5] + (['%d more' % (len(gone) - 5)] if len(gone) > 5 else [])
            err('%s fingerprinted before %s no longer in the archive, so %s no longer listed in checksums.sha256: %s.' % (
                plural(len(gone), 'file'), 'is' if len(gone) == 1 else 'are', 'it is' if len(gone) == 1 else 'they are', and_list(named)))
        out('Every file has its fingerprint in checksums.sha256, to show later that nothing has changed.')
    return report_unread(lib)


def cmd_merge(args):
    target = os.path.abspath(args.out)
    if os.path.exists(target):
        raise UsageError('%s already exists. Choose another name, or move the old one out of the way first.' % args.out)
    choice = FolderChoice(args)
    lib = library(args.sources, keep=True)
    kept, deleted, repeats = distinct(lib, args.include_deleted)
    kept, left = choice.sort(kept)
    with WholeFile(target) as fh:
        for light in export.by_date(kept):
            fh.write(export.export_mbox_one(lib.load(light)))
    out('Wrote %s to %s, oldest first.' % (plural(len(kept), 'message'), args.out))
    if repeats:
        out('%s of messages found more than once left out.' % plural(repeats, 'copy', 'copies'))
    if deleted and not args.include_deleted:
        out('%s deleted in your mail program left out; add --include-deleted to keep them.' % plural(deleted, 'message'))
    choice.report([l.folders for l in left], [l.folders for l in lib.lights])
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
    choice = FolderChoice(args)
    lib = library(args.sources, exclude=[os.path.abspath(args.out)], inside=True, keep=True)
    kept, _, _ = distinct(lib, args.include_deleted)
    kept, left = choice.sort(kept)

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
    folder = os.path.abspath(args.out)
    if save_planned(plan, folder, lambda p: lib.load(p['msg']), plural(len(msgs), 'message')) == 0:
        out('No attachments match among the %s read.' % plural(len(lib.lights), 'message'))
    choice.report([l.folders for l in left], [l.folders for l in lib.lights])
    return report_unread(lib)


def cmd_split(args):
    choice = FolderChoice(args)
    folder = os.path.abspath(args.out)
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise UsageError('%s is a file. Give a folder to write the mailbox files into.' % args.out)
    lib = library(args.sources, exclude=[folder], keep=True)
    kept, deleted, repeats = distinct(lib, args.include_deleted)
    listed = folders.folder_list_from(l.folders for l in kept)
    paths = archive.mailbox_paths(f['name'] for f in listed if not choice.off(f['name']))
    full = {f: os.path.join(folder, *p.split('/')) for f, p in paths.items()}
    there = [p for f, p in paths.items() if os.path.exists(full[f])]
    if there:
        named = there[:5] + (['%d more' % (len(there) - 5)] if len(there) > 5 else [])
        err('%s %s already in %s, and split never writes over a mailbox. Choose another folder with --out, or move '
            '%s out of the way.' % (and_list(named), 'is' if len(there) == 1 else 'are', folder, 'it' if len(there) == 1 else 'them'))
        report_unread(lib)
        return 1
    written = 0
    with archive.Mailboxes() as boxes:
        for light in export.by_date(kept):
            names = [f for f in light.folders if f in paths]
            if names:
                data = export.export_mbox_one(lib.load(light))
                for f in names:
                    boxes.write(full[f], data)
                written += 1
    if not listed:
        out('No messages were found in what was given, so no mailbox was written.')
    else:
        folder_table([(f['name'], f['count'], paths.get(f['name'], 'left out')) for f in listed])
        out()
        several = sum(f['count'] for f in listed if f['name'] in paths) > written
        out('Wrote %s holding %s to %s, each oldest first.%s' % (
            plural(len(paths), 'mailbox file'), plural(written, 'message'), folder,
            ' A message filed in several folders is in the mailbox of each.' if several else ''))
    choice.report([l.folders for l in kept if not choice.keeps(l.folders)], [l.folders for l in lib.lights])
    if repeats:
        out('%s of messages found more than once left out.' % plural(repeats, 'copy', 'copies'))
    if deleted and not args.include_deleted:
        out('%s deleted in your mail program left out; add --include-deleted to keep them.' % plural(deleted, 'message'))
    return report_unread(lib)


def cmd_verify(args):
    places, zips = [], []
    for p in args.keepsakes:
        if os.path.isdir(p):
            places.append(p)
        elif os.path.isfile(p):
            with open(p, 'rb') as fh:
                if files.sniff(os.path.basename(p), fh.read(8192)) != 'zip':
                    raise UsageError('%s is neither a folder nor a zip. Give a keepsake\u2019s folder, or the zip the app made '
                                     '(all its parts together if it came in parts).' % p)
            zips.append(p)
        else:
            raise UsageError('There is no file or folder called %s.' % p)
    keepsakes, problems = [], []
    for p in places:
        keepsakes += verify.from_folders(p)
    if zips:
        found, problems = verify.from_zips(zips)
        with_sums = [k for k in found if k.sums is not None]
        if found and not with_sums:
            problems.append('No checksums.sha256 in %s. The app puts it in the last part of a keepsake, so give all the parts '
                            'together.' % and_list(os.path.basename(z) for z in zips))
        keepsakes += with_sums
    for p in problems:
        err(p)
    ok = not problems
    for n, k in enumerate(keepsakes):
        if n:
            out()
        ok = report_check(k, len(zips)) and ok
    if len(keepsakes) > 1:
        good = sum(1 for k in keepsakes if getattr(k, 'passed', False))
        out()
        out('Checked %s: %s unchanged, %s not.' % (plural(len(keepsakes), 'keepsake'), '{:,}'.format(good),
                                                   '{:,}'.format(len(keepsakes) - good)))
    return 0 if ok and keepsakes else 1


def report_check(k, zips):
    """Say how a keepsake compares with its fingerprints. Returns True when every file listed is there unchanged."""
    out(k.name + (' (in %s)' % and_list(k.found_in) if k.found_in != [k.name] else ''))
    k.passed = False
    if k.sums is None:
        out('  There is no checksums.sha256 here (nor in a folder just inside), so there is nothing to check against. '
            'Give the keepsake\u2019s own folder, or the zip the app made.')
        return False
    if k.mixed:
        out('  Two different keepsakes called %s were given together, so it cannot be told which fingerprints belong to which '
            'files. Check them one at a time.' % k.name)
        return False
    res = verify.check(k, PROGRESS)
    if not res['expected']:
        out('  Its checksums.sha256 lists no files, so there is nothing to check against.')
        return False
    k.passed = verify.passed(res)
    if k.passed:
        out('  All %s match the fingerprints in checksums.sha256: nothing has changed.' % plural(res['matched'], 'file'))
    else:
        out('  %s of %s match the fingerprints in checksums.sha256.' % ('{:,}'.format(res['matched']), plural(res['expected'], 'file')))

    def show(title, paths, tail='', note=lambda p: ''):
        if paths:
            out('  %s: %s%s' % (title, plural(len(paths), 'file'), tail))
            for p in paths[:50]:
                out('    ' + p + note(p))
            if len(paths) > 50:
                out('    and %s more' % '{:,}'.format(len(paths) - 50))

    show('Changed since the fingerprints were made', res['changed'],
         note=lambda p: ' (its copies in two parts differ)' if p in res['twice'] else '')
    show('Missing', res['missing'], ' (if the keepsake came in parts, give all the parts together)' if zips == 1 else '')
    show('Could not be read', ['%s: %s' % u for u in res['unreadable']])
    show('Added since, not in the list', res['added'], ' (added files do not fail the check)')
    return k.passed


def save_planned(plan, folder, full_message, from_what):
    """Save each planned attachment (taking its bytes from full_message(p)) and files.csv listing them.
    Returns how many were saved."""
    rows, there = [], 0
    for p in plan:
        data = next(a.data for a in files.visible_attachments(full_message(p)) if files.attachment_sha(a) == p['sha'])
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
            plural(len(rows), 'file'), from_what, folder, ' (%s already there)' % '{:,}'.format(there) if there else ''))
    return len(rows)


# ---------------------------------------------------------------------------
# conversation

def free_path(path):
    """path, or path with (2), (3) ... before its extension when something is already there."""
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path, n = '%s (%d)%s' % (base, n, ext), n + 1
    return path


def cmd_conversation(args):
    if args.out and os.path.exists(args.out):
        raise UsageError('%s already exists. Choose another name, or move the old one out of the way first.' % args.out)
    if args.pick is not None and args.pick < 1:
        raise UsageError('--pick takes the number shown for a conversation, for example --pick 2.')
    if args.subject is not None:
        wanted = threads.normalise_subject(args.subject) or core.squash(args.subject).lower()
        what = 'a subject containing "%s"' % core.squash(args.subject)
    else:
        wanted = core.squash(args.person).lower()
        what = 'messages to or from "%s"' % core.squash(args.person)
    if not wanted:
        raise UsageError('give some text to look for, for example --subject "deposit" or --with landlord@example.com')
    entries, people = [], []

    def take(mf, m):
        entries.append(threads.thread_entry(m))
        people.append(tuple((a.name, a.address) for a in [m.from_] + list(m.to) + list(m.cc) if a))

    lib = library(args.sources, on_message=take, keep=True)
    lights = lib.lights
    _, convos = threads.numbered(files.group_keys_from([(l.key, l.fp, l.has_id) for l in lights]), entries,
                                 [l.date_ms for l in lights])
    if args.subject is not None:
        found = [n for n, v in convos.items() if any(wanted in threads.normalise_subject(lights[i].subject) for i in v)]
    else:
        found = [n for n, v in convos.items() if any(wanted in (name or '').lower() or wanted in (address or '').lower()
                                                      for i in v for name, address in people[i])]
    if args.pick is not None:
        if args.pick not in found:
            raise UsageError('%d is not the number of a conversation with %s. %s' % (
                args.pick, what, 'Choose from %s.' % ', '.join(map(str, found)) if found else 'None has.'))
        found = [args.pick]
    if not found:
        err('No conversation in the %s read has %s.' % (plural(len(lights), 'message'), what))
        report_unread(lib)
        return 1

    def newest(v):
        dated = [i for i in v if lights[i].date_ms is not None]
        return lights[dated[-1] if dated else v[-1]]

    if args.list or len(found) > 1:
        out('%s with %s:' % (plural(len(found), 'conversation'), what))
        out()
        out('  No.  Messages      First             Last              Subject')
        for n in found:
            v = convos[n]
            out('%5d  %-12s  %-16s  %-16s  %s' % (n, plural(len(v), 'message'), stamp(lights[v[0]]), stamp(newest(v)),
                                               threads.conversation_subject(newest(v))))
            out('       with ' + who_took_part([people[i] for i in v]))
        if args.list:
            return report_unread(lib)
        err('')
        err('Several conversations match. Run the command again with --pick and the number of the one to keep, '
            'for example --pick %d.' % found[0])
        report_unread(lib)
        return 1
    return keep_conversation(args, lib, convos[found[0]], newest(convos[found[0]]))


def who_took_part(groups, most=6):
    names, seen = [], set()
    for group in groups:
        for name, address in group:
            key = (address or name).lower()
            if key and key not in seen:
                seen.add(key)
                names.append(name or address)
    if not names:
        return '(no names or addresses)'
    return ', '.join(names[:most]) + (' and %d more' % (len(names) - most) if len(names) > most else '')


def keep_conversation(args, lib, members, newest):
    subject = threads.conversation_subject(newest)
    title = 'Conversation: ' + subject
    today = datetime.date.today()
    path = os.path.abspath(args.out) if args.out else free_path(export.safe_name(title + ' ' + today.isoformat(), 90) + '.html')
    lights = [lib.lights[i] for i in members]
    msgs = [lib.load(l) for l in lights]
    made = '%d %s %d' % (today.day, MONTHS[today.month - 1], today.year)
    # A message on its own keeps what it quotes: there is no other entry for the quoted messages.
    alone = len(msgs) == 1
    archive.write_atomic(path, core.utf8_bytes(export.record_document(msgs, title, made, conversation=not alone)))
    cut = 0 if alone else sum(1 for k, m in enumerate(msgs) if k and threads.quoted_split(m.text or '', m.subject)[1])
    out('Wrote the conversation "%s", %s, to %s.' % (subject, 'a single message, with all it quotes' if alone else
                                                      plural(len(msgs), 'message') + ' oldest first', path))
    out('Open it in a browser to read it, or print it (each message starts on a new page, numbered "Page 1 of ...").')
    if cut:
        out('In %s the earlier messages quoted below the sender\u2019s own words are left out, as each has its own entry.'
            % plural(cut, 'message'))
    deleted = sum(1 for l in lights if l.deleted)
    if deleted:
        out('%s had been deleted in your mail program but %s still in the file, so %s in the record too.' % (
            plural(deleted, 'message'), 'was' if deleted == 1 else 'were', 'it is' if deleted == 1 else 'they are'))
    if args.attachments:
        plan = [p for p in export.plan_attachments(msgs, 'flat') if not p['dupOf']]
        if save_planned(plan, os.path.abspath(args.attachments), lambda p: p['msg'], 'the conversation') == 0:
            out('No files came with these messages, so nothing was saved in %s.' % args.attachments)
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
               '  python -m carboncopy conversation ~/Mail-archive/Messages --subject "deposit" --attachments Deposit\n'
               '  python -m carboncopy split ~/Downloads/takeout.zip --out ~/Mailboxes\n'
               '  python -m carboncopy verify ~/Downloads/"Carbon copy 2026-12-22.zip"\n'
               '  python -m carboncopy check ~/Downloads/*.msg\n\n'
               'Mailboxes of any size are read a piece at a time, including one inside a zip such as a Google Takeout\n'
               'download: a compressed one is unpacked into the temporary folder (set TMPDIR to choose where) and\n'
               'removed afterwards. While a big file is read, a progress line is shown if the output is a terminal.\n\n'
               'Each message is put back in the folders it was filed in: its Gmail labels, or the mailbox file it came\n'
               'from. archive, merge, extract, list and split leave out spam, junk and trash (and deleted items) unless\n'
               'told otherwise with --include FOLDER or --all, and say how many messages they left out.',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--version', action='version', version='Carbon copy companion ' + __version__)
    sub = p.add_subparsers(dest='command', metavar='COMMAND')
    sub.required = True

    def add(name, helptext, description):
        return sub.add_parser(name, help=helptext, description=description)

    def folder_options(c):
        c.add_argument('--include', action='append', metavar='FOLDER',
                       help='also keep this folder (or Gmail label), for example --include Spam; repeat it for more')
        c.add_argument('--leave-out', action='append', metavar='FOLDER',
                       help='leave this folder out too (a message is kept if any of its folders is); repeat it for more')
        c.add_argument('--all', action='store_true', help='keep every folder, spam, junk and trash included')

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
            'message to an archive folder: Messages/<year>/ (or Messages/<folder>/) as .eml files, Attachments/ with '
            'each file saved once, index.csv, index.html to read and search everything in a browser, Read me.txt and, '
            'with --mailboxes, a mailbox file for each folder. Run it again with more files, for example every week, and '
            'only messages not already there are added. Spam, junk and trash are left out unless asked for.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--out', required=True, metavar='DIR', help='the archive folder (made if it is not there)')
    c.add_argument('--scheme', choices=export.SCHEMES, default='by-sender',
                   help='how to arrange the attachments: a folder for each sender (the default), each month or each '
                        'message, or all in one folder')
    c.add_argument('--arrange', choices=['year', 'folder'],
                   help='keep the .eml files in a folder for each year (the default) or in the folders they were filed in; '
                        'an archive keeps the arrangement it was made with')
    c.add_argument('--mailboxes', action='store_true',
                   help='also keep Mailboxes/<folder>.mbox for each folder, to import into Thunderbird or Apple Mail; once '
                        'asked for, they are kept up to date on every run, for the folders that run keeps')
    c.add_argument('--include-deleted', action='store_true',
                   help='also keep messages your mail program had deleted but not yet cleared from the file')
    folder_options(c)
    c.set_defaults(run=cmd_archive)

    c = add('merge', 'combine mailboxes and files into one .mbox, each message once',
            'Writes every distinct message from the sources into one mailbox file (mboxrd), oldest first, ready to import '
            'into Thunderbird or Apple Mail. A message found in several files is written once.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--out', required=True, metavar='FILE.mbox', help='the mailbox file to write (it must not exist yet)')
    c.add_argument('--include-deleted', action='store_true', help='also keep messages your mail program had deleted')
    folder_options(c)
    c.set_defaults(run=cmd_merge)

    c = add('split', 'one mailbox file per folder, from Gmail\u2019s one big file',
            'Writes a mailbox file (mboxrd) for each folder into DIR, each message once per folder and oldest first, ready '
            'to import into Thunderbird or Apple Mail: Inbox.mbox, Sent.mbox, one for each Gmail label (a message with '
            'several labels goes into each), and so on. A Google Takeout download keeps every folder as a label on one '
            '"All mail Including Spam and Trash" file; this puts them back. Spam, junk and trash are left out unless '
            'asked for. An existing mailbox is never written over.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--out', required=True, metavar='DIR', help='the folder to write the mailbox files into')
    c.add_argument('--include-deleted', action='store_true', help='also keep messages your mail program had deleted')
    folder_options(c)
    c.set_defaults(run=cmd_split)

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
    folder_options(c)
    c.set_defaults(run=cmd_extract)

    c = add('list', 'list every message', 'Lists every message in the sources: date, sender, subject, files and where it '
                                          'came from. Spam, junk and trash are left out unless asked for.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    c.add_argument('--csv', metavar='FILE', help='also write the index as a spreadsheet (the same columns as the browser app\u2019s index.csv)')
    c.add_argument('--json', action='store_true', help='print the list as JSON instead')
    c.add_argument('--threads', action='store_true',
                   help='also number the conversations, in the order each began, and show the number with each message '
                        '(as a Conversation column in the spreadsheet)')
    folder_options(c)
    c.set_defaults(run=cmd_list)

    c = add('conversation', 'keep a printable record of a whole exchange of messages',
            'Finds the conversations (a message and the replies to it, and the replies to those) whose subject contains '
            'TEXT, or in which a person took part, and writes one as a page to read, print or keep: each message in turn, '
            'oldest first, showing only what its sender wrote, with the date, the people and each attachment\u2019s '
            'SHA-256. Good for a deposit dispute, a job offer or a sponsorship deal. When several conversations match, '
            'they are listed with a number each; run the command again with --pick and the number.')
    c.add_argument('sources', nargs='+', metavar='SOURCE', help='mail files or folders to read')
    which = c.add_mutually_exclusive_group(required=True)
    which.add_argument('--subject', metavar='TEXT', help='conversations whose subject contains this (Re: and Fwd: are ignored)')
    which.add_argument('--with', dest='person', metavar='ADDRESS_OR_NAME',
                       help='conversations with a message from, to or copied to someone whose address or name contains this')
    c.add_argument('--out', metavar='FILE.html', help='the page to write (it must not exist yet); by default a name made from '
                                                      'the subject and today\u2019s date, in the current folder')
    c.add_argument('--list', action='store_true', help='only list the conversations that match')
    c.add_argument('--pick', type=int, metavar='N', help='the number of the conversation to keep, from the list')
    c.add_argument('--attachments', metavar='DIR', help='also save every file sent in the conversation into this folder, '
                                                        'each once, with files.csv listing them')
    c.set_defaults(run=cmd_conversation)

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

    c = add('verify', 'check a keepsake or archive against its fingerprints',
            'Checks every file of a keepsake against its checksums.sha256: an archive folder made by the archive command, '
            'a keepsake from the browser app unzipped, or the app\u2019s zip itself (give all its parts together if it came '
            'in parts). Every file is read through a piece at a time. Says how many files match and names each one changed, '
            'missing or added since. Exits with 0 when every file listed is there unchanged, 1 when not, and 2 when the '
            'command itself was mistyped. Added files are named but do not fail the check.')
    c.add_argument('keepsakes', nargs='+', metavar='KEEPSAKE', help='a keepsake or archive folder, or a keepsake zip and its parts')
    c.set_defaults(run=cmd_verify)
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
