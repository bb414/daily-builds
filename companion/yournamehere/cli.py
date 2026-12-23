"""The commands: check, make, send, drafts and season."""
import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from .fields import field_key, has_source
from .job import open_source, plan_job, read_file
from .output import Maker, make_files, plural, write_folder
from .post import Imap, SendLog, Smtp, check_sender, outgoing, post_all
from .run import file_safe, read_log
from .season import run_season
from .textio import UserError, write_zip
from .values import parse_date


# ---------------------------------------------------------------- shared by the commands

def _pair(text, what):
    left, sign, right = text.partition('=')
    if not sign or not left.strip():
        raise UserError(f'{what} needs an equals sign in the middle, not {text}.')
    return field_key(left), right.strip()


def _settings(args):
    """The settings and joins given on the command line."""
    settings, joins = {}, {}
    if args.date:
        d = parse_date(args.date)
        if not d:
            raise UserError(f'{args.date} is not a date. Write it as 2026-12-23 or 23/12/2026.')
        settings['date'] = f'{d.y}-{d.m:02}-{d.d:02}'
    if args.sender:
        settings['emailFrom'] = args.sender
    if getattr(args, 'group_by', None):
        settings['groupBy'] = args.group_by
    if getattr(args, 'new_since', None):
        settings['skip'] = read_log(Path(args.new_since).name, read_file(args.new_since))
    for text in args.join:
        key, column = _pair(text, '--join')
        joins[key] = {'column': column}
    for text in args.text:
        key, words = _pair(text, '--text')
        joins[key] = {'fixed': words}
    return settings, joins


def _open_job(args):
    job = plan_job(open_source(args.run, args.list, args.template, args.box), *_settings(args))
    for n in job.notes:
        print(n, file=sys.stderr)
    return job


def _attach(args, job):
    """Add the files given on the command line to those a project brought with it, and say who each one is for."""
    own = []
    if args.attach_from:
        folder = Path(args.attach_from).expanduser()
        if not folder.is_dir():
            raise UserError(f'{folder} is not a folder.')
        own = [(p.name, read_file(p)) for p in sorted(folder.iterdir()) if p.is_file() and not p.name.startswith('.')]
    job.attach(own, [(Path(p).name, read_file(p)) for p in args.attach])
    found = job.attachments.matches
    if found:
        print(f"{plural(len(found['byPerson']), 'person', 'people')} matched to a file of their own.")
        for m in found['unmatched']:
            print(f"  Not used: {m['file']} ({m['why']})")
        for i in found['without']:
            print(f"  No file for {_entry(job, i).person.label}")


def _entry(job, entry_id):
    return next(e for e in job.plan.people if e.id == entry_id)


HINTS = {'each-ungrouped': ' With this program: --group-by COLUMN.', 'unmatched': ' With this program: --join "{field}=COLUMN".'}


def _issue_text(issue):
    hint = HINTS.get(issue['code'], '') if issue['level'] != 'info' else ''
    return issue['text'] + hint.format(field=issue.get('field'))


def _print_problems(job):
    for i in job.plan.issues:
        if i['level'] != 'info':
            print(f"{'To fix' if i['level'] == 'error' else 'To check'}: {_issue_text(i)}")


# ---------------------------------------------------------------- check

def _source_of(m, field_optional):
    """Where a field's value comes from, in words."""
    if m.get('fixed') is not None:
        return f"always “{m['fixed']}”"
    if not has_source(m):
        return 'nothing: left blank' if field_optional else 'NO COLUMN'
    column = m.get('column') or m.get('orColumn')
    if not column and not m.get('derive'):
        return f"“{m['blank']}”"
    return f"{column} ({m['how']})" if column else m['how'] if m['how'] != 'chosen' else f"{m['derive']} (chosen)"


def check(args):
    job = _open_job(args)
    plan, c = job.plan, job.plan.counts
    warnings = c['warnings'] + sum(1 for i in plan.issues if i['level'] == 'warn')
    code = 1 if c['errors'] or args.strict and warnings else 0
    if args.json:
        print(json.dumps({
            'name': job.name, 'ok': code == 0, 'counts': c, 'issues': plan.issues,
            'fields': [{**plan.mapping[f.key], 'field': f.name, 'optional': f.optional, 'count': f.count} for f in plan.fields],
            'people': [{'row': e.person.n, 'name': e.person.label, 'included': e.included, 'reason': e.reason, 'values': e.values,
                        'files': [f['name'] for f in e.files], 'email': e.email, 'issues': e.issues} for e in plan.people],
            'proofread': [{**p, 'name': _entry(job, p['id']).person.label} for p in plan.proof]}, ensure_ascii=False, indent=1))
        return code
    people = job.run.list
    print(f"{job.name}: {plural(c['rows'], 'row')}, {c['included']} in, {c['held']} held back")
    print(f"The list is {people.format}{', ' + people.encoding if people.encoding else ''}, "
          f"with {f'its headings in row {people.header_row}' if people.header_row else 'no headings'} of {people.sheet}\n")
    print('Fields')
    width = max((len(f.name) for f in plan.fields), default=0)
    for f in plan.fields:
        print(f'  {f.name:<{width}}  from  {_source_of(plan.mapping[f.key], f.optional)}')
    if c['held']:
        print('\nHeld back')
        for e in plan.people:
            if not e.included:
                print(f'  Row {e.person.n}, {e.person.label}: {e.reason}')
    print('\nIn the run')
    for e in plan.included():
        to = f" <{e.email['to']}>" if e.email and e.email['ok'] else ''
        print(f'  {e.number}. {e.person.label}{to}')
        for i in e.issues:
            print(f"      {'To check' if i['level'] == 'warn' else 'Note'}: {i['text']}")
    if plan.proof:
        print('\nLook at these first')
        for p in plan.proof:
            print(f"  {_entry(job, p['id']).person.label}: {p['why']}")
    if plan.issues:
        print('\nAbout the run')
        for i in plan.issues:
            print(f"  {dict(error='To fix', warn='To check', info='Note')[i['level']]}: {_issue_text(i)}")
    if c['errors']:
        print(f"\n{plural(c['errors'], 'thing')} to fix before this is ready.")
    elif warnings:
        print(f"\nReady, with {plural(warnings, 'thing')} to check.")
    else:
        print('\nReady.')
    return code


# ---------------------------------------------------------------- make

def make(args):
    job = _open_job(args)
    if not job.plan.included():
        raise UserError('Nobody is in this run, so there is nothing to make. The check command says who was held back and why.')
    _print_problems(job)
    _attach(args, job)
    made = make_files(job, args.only or ('per-person', 'combined', 'emails'), args.pdf, args.tidied)
    name = f"{file_safe(job.name)} merged {job.run.settings['date']}"
    if args.zip:
        path = Path(args.out or name).expanduser()
        path = path if path.suffix.lower() == '.zip' else path.with_name(path.name + '.zip')
        if path.exists() and not args.overwrite:
            raise UserError(f'{path} is already there. Choose another name with --out, or add --overwrite to replace it.')
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(write_zip([(n, data, not n.endswith(('.eml', '.csv'))) for n, data in made.files]))
        except OSError as e:
            raise UserError(f'{path} could not be written: {e.strerror}.') from None
    else:
        path = write_folder(made, args.out or name, args.overwrite)
    for line in made.lines:
        print(f'Made {line}')
    for p in made.problems:
        print(f'Check before sending: {p}')
    print(f"{plural(len(made.files), 'file')} in {path}")
    return 0


# ---------------------------------------------------------------- send and drafts

def _password(args):
    if not args.user:
        return ''
    if os.environ.get('YNH_PASSWORD'):
        return os.environ['YNH_PASSWORD']
    if not sys.stdin.isatty():
        raise UserError('Put the password in the environment variable YNH_PASSWORD; there is nobody here to type it.')
    return getpass.getpass(f'Password for {args.user} on {args.host}: ')


def _show(out, sender):
    """Print an email as it would go out."""
    m = out.message
    lines = [('From', sender or '(give --from)'), ('To', f'{m.to_name or out.name} <{out.to}>'), ('Cc', m.cc), ('Bcc', m.bcc),
             ('Reply to', m.reply_to), ('Subject', m.subject or '(none)')]
    print('-' * 60)
    for name, value in lines:
        if value:
            print(f'{name}: {value}')
    for name, data in out.attachments:
        print(f'Attached: {name} ({max(1, round(len(data) / 1024))} KB)')
    print(f'\n{m.text.rstrip()}\n')


def _post(args, make_carrier, really, noun, done_words):
    """send and drafts share everything but the kind of server they talk to."""
    job = _open_job(args)
    plan = job.plan
    if not plan.email_template():
        raise UserError('There is no email template in this run, so there is nothing to send.')
    test_to = getattr(args, 'test_to', None)
    entries = [e for e in plan.included() if e.email['ok']]
    if test_to:
        address = check_sender(test_to)
        first = [_entry(job, p['id']) for p in plan.proof]
        entries = ([e for e in first if e in entries] + [e for e in entries if e not in first])[:3]
    if not entries:
        raise UserError('Nobody in this run has a working email address, so there is nothing to send.')
    _print_problems(job)
    if really and plan.counts['errors']:
        raise UserError('Nothing was sent, because a field would be blank for everyone. Put that right first.')
    _attach(args, job)
    maker = Maker(job, args.pdf)
    items = outgoing(job, maker, entries)
    for p in maker.problems:
        print(f'Check before sending: {p}')
    log = None
    if test_to:
        for o in items:
            o.message.to, o.message.to_name, o.message.cc, o.message.bcc = address, o.name, '', ''
    else:
        log = SendLog(args.log)
        already = log.already(items)
        if already:
            print(f"{plural(len(already), 'person is', 'people are')} already in {args.log} and will not be written to again.")
        for o in items:
            if already.get(o.entry.id) == 'unsure':
                print(f'  Not known whether {o.name} <{o.to}> got theirs last time; see the log.')
        items = [o for o in items if o.entry.id not in already]
    if args.limit is not None:
        items = items[:max(0, args.limit)]
    if not items:
        print('There is nobody left to write to.')
        return 0
    sender = items[0].message.sender
    if not really:
        for o in items:
            _show(o, sender)
        print('-' * 60)
        print(f"This was a dry run: {plural(len(items), noun)} shown, nothing {done_words[0]}. Add {done_words[1]} to do it.")
        return 0
    from_address = check_sender(sender)
    if not args.host:
        raise UserError('Name the mail server with --host, for example --host mail.example.org.')
    if args.tls == 'none' and args.user:
        print('With --tls none the password and the emails travel unprotected. Only do this on a network you trust.')
    carrier = make_carrier(from_address, _password(args))
    if log:
        with log:
            good, bad = post_all(items, carrier, log, args.pause, print)
    else:
        good, bad = post_all(items, carrier, None, args.pause, print)
    where = f' The log is {args.log}.' if log else ''
    print(f"{plural(good, noun)} {done_words[0]}" + (f', {bad} not.' if bad else '.') + where)
    return 1 if bad else 0


def send(args):
    return _post(args, lambda sender, password: Smtp(args.host, args.port, args.tls, args.user, password, sender=sender),
                 args.really_send, 'email', ('sent', '--really-send'))


def drafts(args):
    if args.really_save and not args.user:
        raise UserError('Say whose mailbox the drafts go in with --user.')
    return _post(args, lambda sender, password: Imap(args.host, args.port, args.tls, args.user, password, folder=args.folder),
                 args.really_save, 'draft', ('saved', '--really-save'))


# ---------------------------------------------------------------- season

def season(args):
    source = open_source(args.run, need_list=False)
    settings, joins = _settings(args)
    out = args.out or f'{file_safe(source.name)} season'
    outcomes, report = run_season(args.lists, source, out, (settings, joins), args.only or ('per-person', 'combined', 'emails'),
                                  args.pdf, args.overwrite, print)
    print(f'The summary is {report}')
    return 1 if any(o.error for o in outcomes) else 0


# ---------------------------------------------------------------- the command line

def _parser():
    p = argparse.ArgumentParser(prog='yournamehere', description='Mail merge on your own computer: one letter, certificate or email, and a list of people.')
    commands = p.add_subparsers(dest='command', required=True, metavar='COMMAND')

    choices = argparse.ArgumentParser(add_help=False)
    choices.add_argument('--date', help='the date letters carry (today unless the run says otherwise)')
    choices.add_argument('--from', dest='sender', metavar='ADDRESS', help='who the emails are from')
    choices.add_argument('--join', action='append', default=[], metavar='FIELD=COLUMN', help='fill a field from this column (repeatable)')
    choices.add_argument('--text', action='append', default=[], metavar='FIELD=WORDS', help='fill a field with the same words for everyone (repeatable)')

    source = argparse.ArgumentParser(add_help=False, parents=[choices])
    source.add_argument('run', nargs='?', help='a run file, or a project saved by the app')
    source.add_argument('--list', metavar='FILE', help='the list of people, instead of a run file')
    source.add_argument('--template', action='append', default=[], metavar='FILE', help='a Word, PowerPoint, PDF or email template (repeatable)')
    source.add_argument('--box', metavar='FILE', help='a JSON file saying where text goes on a PDF template')
    source.add_argument('--group-by', metavar='COLUMN', help='one letter for all the rows with the same value here')
    source.add_argument('--new-since', metavar='LOG.csv', help='leave out everyone a merge log or send log already covers')

    files = argparse.ArgumentParser(add_help=False)
    files.add_argument('--pdf', action='store_true', help='also turn Word and PowerPoint files into PDFs (needs LibreOffice)')

    attach = argparse.ArgumentParser(add_help=False, parents=[files])
    attach.add_argument('--attach-from', metavar='FOLDER', help="attach each person's own file from a folder, matched by its name")
    attach.add_argument('--attach', action='append', default=[], metavar='FILE', help='attach this file to every email (repeatable)')

    where = argparse.ArgumentParser(add_help=False)
    where.add_argument('--out', metavar='FOLDER', help='where to put the files')
    where.add_argument('--overwrite', action='store_true', help='write into a folder that already has files in it')
    where.add_argument('--only', nargs='+', choices=['per-person', 'combined', 'emails'], help='make just these')

    server = argparse.ArgumentParser(add_help=False)
    server.add_argument('--host', help='the mail server')
    server.add_argument('--port', type=int)
    server.add_argument('--user', help='the user name; the password comes from YNH_PASSWORD or is asked for')
    server.add_argument('--limit', type=int, metavar='N', help='stop after this many')

    c = commands.add_parser('check', parents=[source], help='say who is in, what fills each field and what would go wrong')
    c.add_argument('--strict', action='store_true', help='fail on warnings too')
    c.add_argument('--json', action='store_true', help='print everything as JSON')
    c.set_defaults(go=check)

    c = commands.add_parser('make', parents=[source, attach, where], help='write the files')
    c.add_argument('--zip', action='store_true', help='write one zip instead of a folder')
    c.add_argument('--tidied', action='store_true', help='also write the tidied list')
    c.set_defaults(go=make)

    c = commands.add_parser('send', parents=[source, attach, server], help='send the emails (a dry run unless --really-send)')
    c.add_argument('--really-send', action='store_true', help='send them for real')
    c.add_argument('--test-to', metavar='ADDRESS', help='send the first three proofs to yourself instead')
    c.add_argument('--pause', type=float, default=2, metavar='SECONDS', help='wait between emails (default 2)')
    c.add_argument('--tls', choices=['starttls', 'ssl', 'none'], default='starttls')
    c.add_argument('--log', default='send log.csv', metavar='FILE', help='where to keep track (default "send log.csv")')
    c.set_defaults(go=send)

    c = commands.add_parser('drafts', parents=[source, attach, server], help='put the emails in your Drafts folder (a dry run unless --really-save)')
    c.add_argument('--really-save', action='store_true', help='save them for real')
    c.add_argument('--folder', help='the folder to use, if the server does not say which one holds drafts')
    c.add_argument('--tls', choices=['ssl', 'starttls', 'none'], default='ssl')
    c.add_argument('--log', default='drafts log.csv', metavar='FILE', help='where to keep track (default "drafts log.csv")')
    c.set_defaults(go=drafts, pause=0)

    c = commands.add_parser('season', parents=[choices, files, where], help='make every list in a folder with one run file')
    c.add_argument('lists', help='the folder of lists')
    c.add_argument('run', help='the run file; its own list is not used')
    c.set_defaults(go=season)
    return p


def main(argv=None):
    args = _parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')        # a console that cannot show ł should not stop the run
    try:
        return args.go(args)
    except UserError as e:
        print(f'Sorry: {e}', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('\nStopped. Whatever is finished is kept; the same command picks up where it left off when it uses a log.', file=sys.stderr)
        return 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
