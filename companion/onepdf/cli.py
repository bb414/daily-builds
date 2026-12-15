"""The command line: make, batch, check, watch and ask. Prints short plain English, and finishes with
0 when everything that can be checked is met, 1 when something is not, 2 when it was asked wrongly.
"""
import argparse
import re
import sys
import time
from pathlib import Path

from . import ask as asking
from . import batch, give, pack, plan, report, verify
from .core import Problem, list_of, plural, size as say_size

MARKS = {'met': 'yes ', 'broken': 'NO  ', 'you': 'look'}


def say(*lines, **how):
    print(*lines, **how, flush=True)


# ---- what was asked ------------------------------------------------------------------------------

def bytes_from(text):
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*([kmg]?)i?b?\s*', text, re.I)
    if not m:
        raise argparse.ArgumentTypeError(f'"{text}" is not a size. Try 2MB or 500KB.')
    return round(float(m[1]) * {'k': 1e3, '': 1, 'm': 1e6, 'g': 1e9}[m[2].lower()])


def request(args, found=()):
    """(the request's words, where they came from, the files that are not the request)."""
    text, source, rest = pack.find_request(list(found))
    if args.ask:
        same = Path(args.ask).read_bytes()
        return pack.read_request(args.ask), args.ask, [f for f in rest if f[1] != same]
    return (args.ask_text, 'what you typed', rest) if args.ask_text else (text, source, rest)


def fields_from(args):
    fields = {}
    for pair in args.set:
        key, eq, value = pair.partition('=')
        if not eq:
            raise Problem('usage', f'--set needs a name and a value, such as --set surname=Novak. It was given "{pair}".')
        pack.set_field(fields, key, value)
    return fields


def passwords_from(args):
    out = {}
    for row in pack.read_rows(args.passwords) if args.passwords else []:
        if len(row) >= 2:
            out[row[0]] = row[1]
    for pair in args.password:                              # NAME=PW for one file, or PW alone for all of them
        name, eq, word = pair.partition('=')
        out[name if eq else ''] = word if eq else pair
    return out


def tweak_from(args):
    """The choices made on the command line, applied on top of what the request asked for."""
    def tweak(job):
        marks, size = job['marks'], job['size']
        if args.whole:
            job['whole'] = True
            plan.sort(job)
        if args.halve:
            halve(job)
        for key in ('contents', 'titles', 'bookmarks', 'paper'):
            if getattr(args, key) is not None:
                marks[key] = getattr(args, key)
        chosen = {k: v for k, v in (('on', args.numbers), ('pos', args.numbers_at), ('style', args.number_style), ('start', args.start)) if v is not None}
        marks['numbers'].update({'on': True, **chosen} if chosen else {})
        if args.labels:                                     # "Exhibit" counts 1, 2, 3 and "Appendix" goes A, B, C, unless told otherwise
            word, _, kind = args.labels.strip().rpartition(' ') if args.labels.strip()[-2:] in (' A', ' 1') else (args.labels.strip(), '', '')
            marks['labels'] = {'on': True, 'word': word, 'kind': kind or ('A' if word[:3].lower() in ('app', 'ann') else '1')}
        if args.header is not None:
            marks['header'].update(on=bool(args.header.strip()), text=args.header)
        if marks['header']['on'] and marks['numbers']['on'] and marks['header']['pos'] == marks['numbers']['pos']:
            marks['header']['pos'] = 'top-left' if marks['numbers']['pos'] == 'top-right' else 'top-right'
        marks['comments'] = 'keep' if args.comments is not False else 'drop'
        size.update({k: v for k, v in (('limit', args.limit), ('mode', 'small' if args.small else None), ('mono', args.bw or None), ('grey', args.grey or None)) if v})
        job['split'] = {'documents': 'sections', None: job['split']}.get(args.split, args.split)
        job['name'] = re.sub(r'\.pdf$', '', args.name, flags=re.I) if args.name else job['name']
    return tweak


def halve(job):
    """Cut every page that looks like two book pages side by side down the middle."""
    for s in job['sections']:
        s['pages'] = [{**p, **({'crop': cut} if cut else {})} for p in s['pages'] for cut in (([0, 0, 0.5, 1], [0.5, 0, 1, 1]) if plan.facts_of(job, p).get('spread') else (None,))]


# ---- make ----------------------------------------------------------------------------------------

def show_checks(checks):
    for c in checks:
        quote = c['quote'] if len(c['quote']) <= 46 else c['quote'][:43] + '...'
        say(f'  {MARKS[c["state"]]}  {quote:<46}  {pack.here(c["says"])}')


def show_pack(made, saved):
    job = made.job
    if job['said']:
        say('\nSorted out for you')
        for s in job['said']:
            say(f'  {pack.here(s["says"])}')
    notes = [(r['name'], n) for r in made.records if not r.get('problem') for n in r['notes']]
    notes += [(r['name'], 'This is a pack made earlier by this tool. Take it out of the folder if it should not go in again.') for r in made.records if r.get('ours')]
    if notes:
        say('\nWorth knowing')
        for name, n in notes:
            say(f'  {name}: {n}')
    if made.problems:
        say('\nCould not be used')
        for r in made.problems:
            say(f'  {r["name"]}: {r["problem"]}{how_to_unlock(r)}')
    if made.checks:
        say('\nWhat they asked, and what they get')
        show_checks(made.checks)
    if pack.about_size(made):
        say(f'\n{pack.about_size(made)}')
    for path, f in zip(saved, made.result.get('files', [])):
        say(f'\nSaved {path}\n{plural(f["pages"], "page")}, {say_size(f["bytes"])}.{" " + made.proof if path == saved[-1] else ""}')


def how_to_unlock(r):
    return f' Add --password "{r["name"]}=the password".' if r['code'] in ('password', 'wrong-password') else ''


def progress(done, of):
    if sys.stderr.isatty() and of > 3:
        print(f'\rShrinking pictures, {done} of {of}', end='\n' if done == of else '', file=sys.stderr, flush=True)


def save_pack(made, out, inputs, args):
    """Write the finished files. out is a .pdf to write, a folder, or None for the current folder."""
    single = out and out.suffix.lower() == '.pdf' and len(made.finals) == 1
    folder, saved = (out.parent if out and out.suffix.lower() == '.pdf' else out or Path('.')), []
    if single:
        wanted, made.finals[0]['name'] = made.finals[0]['name'], out.name
        made.result['files'][0]['name'] = out.name
        for c in made.checks:
            if c['kind'] == 'name' and out.name.lower() != wanted.lower():
                c.update(state='broken', says=f'You chose to call it {out.name}. They asked for {wanted}.')
    paths = [folder / f['name'] for f in made.finals]
    for path in paths:
        if path.resolve() in inputs or not pack.ours(path):
            raise Problem('usage', f'{path} is already there{" and went into this pack" if path.resolve() in inputs else ""}, so it has not been written over. Move it, or choose another place with -o.')
    folder.mkdir(parents=True, exist_ok=True)
    for path, f in zip(paths, made.finals):
        path.write_bytes(f['data'])
        saved.append(path)
    if saved and args.note:
        beside(saved[0])[1].write_text(give.note(made.job, made.result, made.result['found']) + '\n', encoding='utf-8')
    if saved and args.list:
        sets = [{'name': f['name'], 'pages': f['report']['layout'], 'start': made.job['marks']['numbers']['start'] + f.get('from', 0)} for f in made.finals]
        beside(saved[0])[2].write_bytes(give.index(made.job, sets).encode('utf-8'))
    return saved


def earlier_output(args):
    """Where the last run wrote, so that a pack saved inside the folder is not taken for a document."""
    return beside(args.out) if args.out and args.out.suffix.lower() == '.pdf' else []


def beside(path):
    """A finished PDF and the note and list that can go with it."""
    return [path, path.with_name(f'{path.stem} note.txt'), path.with_name(f'{path.stem} list.csv')]


def make_once(args, shelf, skip=()):
    if not args.folder.is_dir():
        raise Problem('usage', f'{args.folder} is not a folder.')
    text, source, found = request(args, pack.gather(args.folder, [*earlier_output(args), *skip], args.deep))
    inside = [] if args.deep else sorted(p.name for p in args.folder.iterdir() if p.is_dir() and not pack.CLUTTER.search(p.name))
    if inside:
        say(f'Left alone: the {"folder" if len(inside) == 1 else "folders"} {list_of(inside)} inside it. Add --deep to use what is in there too.')
    if not found:
        raise Problem('usage', f'There are no files to pack in {args.folder}.')
    say(f'Checking against {source}.' if text else 'No request was found, so everything goes into one PDF. Add --ask FILE or --ask-text "..." to check it against theirs.')
    made = pack.make(found, text, shelf, fields_from(args), tweak_from(args), tell=progress)
    inputs = {p.resolve() for p in args.folder.rglob('*') if p.is_file()} - {p.resolve() for p in (*earlier_output(args), *skip)}
    saved = save_pack(made, args.out, inputs, args)
    show_pack(made, saved)
    if not saved:
        say('\nNothing was saved, because none of these files could be used.')
    return made, saved


def do_make(args):
    made, _ = make_once(args, pack.Shelf(passwords_from(args)))
    return 0 if made.good else 1


# ---- watch ---------------------------------------------------------------------------------------

def snapshot(args, skip):
    """What is in the folder now: every file's size and time, leaving out what this tool wrote."""
    skip, out = {p.resolve() for p in skip}, {}
    for p in [*args.folder.glob('**/*' if args.deep else '*'), *([Path(args.ask)] if args.ask else [])]:
        try:
            if p.is_file() and p.resolve() not in skip and not pack.CLUTTER.search(p.name):
                out[p] = (p.stat().st_size, p.stat().st_mtime_ns)
        except OSError:
            continue                                        # it went away while it was being looked at
    return out


def settled(args, skip):
    """Wait until nothing in the folder is still growing, then say what is there."""
    now = snapshot(args, skip)
    while True:
        time.sleep(args.every)
        later = snapshot(args, skip)
        if later == now:
            return now
        now = later


def do_watch(args):
    if not args.folder.is_dir():
        raise Problem('usage', f'{args.folder} is not a folder.')
    shelf, seen, mine, good = pack.Shelf(passwords_from(args)), None, set(earlier_output(args)), True
    say(f'Watching {args.folder}. Press Ctrl+C to stop.')
    try:
        while True:
            now = settled(args, mine)
            if now != seen:
                say(f'\n{time.strftime("%H:%M:%S")}  {what_changed(seen, now, args)}')
                seen = now
                try:
                    made, saved = make_once(args, shelf, mine)
                    mine.update(*map(beside, saved))
                    shelf.forget_others(made.records)
                    good = made.good
                except Problem as e:
                    say(str(e))
                    good = False
            if args.once:
                return 0 if good else 1
    except KeyboardInterrupt:
        say('\nStopped watching.')
        return 0 if good else 1


def what_changed(before, now, args):
    if before is None:
        asked = Path(args.ask).resolve() if args.ask else None
        n = sum(1 for p in now if p.resolve() != asked and not (p.suffix.lower() in ('.txt', '.md') and pack.reads_like_a_request(p.name, p.read_bytes())))
        return f'Starting with {plural(n, "file") if n else "no files"}.'
    news = [(word, [p for p in paths if p.is_relative_to(args.folder)]) for word, paths in (('new', now.keys() - before.keys()), ('gone', before.keys() - now.keys()), ('changed', [p for p in now if p in before and now[p] != before[p]]))]
    return ', '.join(f'{word}: {", ".join(sorted(p.name for p in paths))}' for word, paths in news if paths) or 'The request has changed.'


# ---- batch ---------------------------------------------------------------------------------------

def do_batch(args):
    parent, out = args.folder, args.out or Path(f'{args.folder.resolve().name} packs')
    if not parent.is_dir():
        raise Problem('usage', f'{parent} is not a folder.')
    loose = [(p.name, p.read_bytes()) for p in sorted(parent.iterdir()) if p.is_file() and not pack.CLUTTER.search(p.name)]
    text, _, _ = request(args, loose)
    if not text:
        raise Problem('usage', f'What did you ask them for? Put the request in a text file in {parent}, or add --ask FILE or --ask-text "...".')
    items, table = asking.read(text)['items'], args.people or next((p for p in sorted(parent.glob('*.csv')) if 'people' in p.name.lower()), None)
    people = batch.read_people(table) if table else []
    everyone = batch.run(parent, out, text, people, pack.Shelf(passwords_from(args)), fields_from(args), tweak_from(args), say)
    head, missing, words = batch.headline(everyone, items), batch.gaps(everyone, items), batch.messages(everyone, text)
    deadline = batch.deadline_in(text)
    (out / 'summary.csv').write_bytes(batch.summary_rows(everyone, items, out).encode('utf-8'))
    (out / 'summary.html').write_text(report.summary(everyone, items, text, head, missing, lambda p: batch.message(p, items, deadline), out), encoding='utf-8')
    (out / 'messages.txt').write_text(words, encoding='utf-8')
    say(f'\n{head}. {missing}'.rstrip())
    for p in everyone:
        if p.note:
            say(f'  {p.name}: {p.note}')
        short = [f'missing {list_of(p.short(items))}'] if p.saved else ['has sent nothing that can be used'] if p.problems else ['has sent nothing yet']
        for line in [*(short if p.short(items) or not p.saved else []), *p.wrong(), *(f'{r["name"]}: {r["problem"]}' for r in p.problems)]:
            say(f'  {p.name}: {line}')
    say(f'\nThe packs, summary.html, summary.csv and messages.txt are in {out}.')
    return 0 if all(p.state(items) == 'complete' for p in everyone) else 1


# ---- check and ask -------------------------------------------------------------------------------

def do_check(args):
    if not args.file.is_file():
        raise Problem('usage', f'{args.file} is not a file.')
    text, _, _ = request(args)
    if not text:
        raise Problem('usage', 'What should it be checked against? Add --ask FILE or --ask-text "...".')
    passwords = passwords_from(args)
    rec, checks, remarks = verify.verify(args.file.name, args.file.read_bytes(), text, fields_from(args), passwords.get(args.file.name, passwords.get('', '')))
    say(f'{args.file.name}: {plural(len(rec["pages"]), "page")}, {say_size(rec["size"])}\n\nWhat they asked, and what this is')
    show_checks(checks)
    for r in remarks:
        say(f'\n{r}')
    broken = sum(1 for c in checks if c['state'] == 'broken')
    say(f'\n{plural(broken, "thing is", "things are")} not as they asked.' if broken else '\nNothing in it goes against what they asked.')
    return 1 if broken else 0


SAID = {
    'single': lambda r: 'One PDF with everything in it.', 'separate': lambda r: 'A separate PDF for each document.', 'size': lambda r: f'No more than {say_size(r["value"])}{" for everything together" if r["per"] == "total" else ""}.',
    'pages': lambda r: f'No more than {plural(r["value"], "page")}{" in each file" if r["per"] == "file" else ""}.', 'paper': lambda r: f'Every page {r["value"]}.', 'contents': lambda r: 'A contents page at the front.', 'bookmarks': lambda r: 'A bookmark for each document.',
    'numbers': lambda r: f'Page numbers{", " + r["corner"].replace("-", " ") if r["corner"] else ""}{", written " + {"of": "1 of 10", "page-of": "Page 1 of 10"}[r["style"]] if r["style"] else ""}.' if r['value'] else 'No page numbers.', 'titles': lambda r: 'A title sheet before each document.',
    'header': lambda r: f'The {r["value"]}{", " + r["given"] + "," if "given" in r else ""} on every page.', 'anonymous': lambda r: 'No name anywhere in it.', 'open': lambda r: 'No password.', 'grey': lambda r: 'No colour.', 'colour': lambda r: 'Colour kept.', 'dpi': lambda r: f'Scans of at least {r["value"]} dpi.',
    'labels': lambda r: f'Each document labelled: {r["value"]["word"]} {r["value"]["kind"]}, {"B" if r["value"]["kind"] == "A" else 2} and so on.', 'order': lambda r: 'In the order they give.',
    'itempages': lambda r: f'No more than {plural(r["value"], "page")} for that one.', 'pdfa': lambda r: 'PDF/A, an archive format this tool does not make.', 'other-format': lambda r: f'Perhaps not a PDF at all: they mention {r["value"]}.', 'name': lambda r: f'A file called {r["value"]}.pdf.', 'yours': lambda r: plan.YOURS[r['value']],
}


def do_ask(args):
    found = asking.read(pack.read_request(args.file))
    if found['items']:
        say('Documents, in this order')
        for i, it in enumerate(found['items'], 1):
            extra = [f'{it["n"]} of them'] * (it['n'] > 1) + [f'{plural(it["max"], "page")} at most{" each" if it["n"] > 1 else ""}'] * bool(it['max']) + ['optional'] * it['optional']
            say(f'  {i}. {it["label"]}{" (" + ", ".join(extra) + ")" if extra else ""}')
    if found['rules']:
        say(f'{chr(10) if found["items"] else ""}Rules')
        for r in found['rules']:
            say(f'  {SAID[r["kind"]](r)}  ("{r["quote"]}")')
    if not found['items'] and not found['rules']:
        say('Nothing in this reads like a request for documents.')
        return 1
    needed = dict.fromkeys(p['label'].lower() for r in found['rules'] if r['kind'] == 'name' for p in plan.name_parts(r['value']) if p.get('field') not in (None, 'date', 'title'))
    if needed:
        say(f'\nFor the file name it will need --set for: {", ".join(needed)}.')
    return 0


# ---- the options ---------------------------------------------------------------------------------

def parser():
    top = argparse.ArgumentParser(prog='onepdf', description='Turn a folder of messy files into the one PDF they asked for, checked line by line against the request.')
    sub = top.add_subparsers(dest='command', required=True, metavar='COMMAND')
    asked = argparse.ArgumentParser(add_help=False)
    g = asked.add_argument_group('what they asked for')
    g.add_argument('--ask', metavar='FILE', help='the request, as a text file, PDF or Word document')
    g.add_argument('--ask-text', metavar='TEXT', help='the request, typed or pasted')
    g.add_argument('--set', action='append', default=[], metavar='NAME=VALUE', help='your details for file names and headers: surname, firstname, initials, id, module')
    g.add_argument('--password', action='append', default=[], metavar='FILE=PW', help='the password of a locked file (or just PW for all of them)')
    g.add_argument('--passwords', metavar='CSV', help='many passwords: a CSV with the file name, then the password')
    changes = argparse.ArgumentParser(add_help=False)
    g, yes_no = changes.add_argument_group('changes to what the request says'), argparse.BooleanOptionalAction
    g.add_argument('--numbers', action=yes_no, help='print page numbers')
    g.add_argument('--numbers-at', metavar='WHERE', choices=[f'{v}-{h}' for v in ('top', 'bottom') for h in ('left', 'centre', 'right')], help='top or bottom, then left, centre or right: bottom-centre')
    g.add_argument('--number-style', choices=['plain', 'of', 'page', 'page-of', 'each'], help='1, 1 of 9, Page 1, Page 1 of 9, or each document on its own')
    g.add_argument('--start', type=int, metavar='N', help='the first page number')
    g.add_argument('--header', metavar='TEXT', help='a line printed on every page, such as a candidate number')
    g.add_argument('--contents', action=yes_no, help='a contents page at the front')
    g.add_argument('--titles', action=yes_no, help='a title sheet before each document')
    g.add_argument('--labels', metavar='WORD', help='print Appendix A, Exhibit 1, Tab 1 and so on where each document opens')
    g.add_argument('--bookmarks', action=yes_no, help='a bookmark for each document')
    g.add_argument('--comments', action=yes_no, help='show comments and highlights left in the files')
    g.add_argument('--paper', choices=['A4', 'Letter', 'keep'], help='fit every page to this size')
    g.add_argument('--limit', type=bytes_from, metavar='SIZE', help='the most the file may be, such as 2MB')
    g.add_argument('--small', action='store_true', help='as small as it can be while staying readable')
    g.add_argument('--grey', action='store_true', help='no colour in pictures')
    g.add_argument('--bw', action='store_true', help='typed scans in pure black and white, which is very small')
    g.add_argument('--split', choices=['one', 'documents', 'parts'], help='one PDF, one for each document, or parts that each fit the limit')
    g.add_argument('--whole', action='store_true', help='do not divide a long file that holds several documents')
    g.add_argument('--halve', action='store_true', help='cut pages that show two book pages side by side down the middle')
    g.add_argument('--name', metavar='PATTERN', help='the file name, such as Surname_Firstname_ID')
    extras = argparse.ArgumentParser(add_help=False)
    extras.add_argument('--deep', action='store_true', help='also use what is in folders inside the folder')
    extras.add_argument('--note', action='store_true', help='also write a covering note')
    extras.add_argument('--list', action='store_true', help='also write a CSV of what is on which page')

    def command(name, run, words, parents, first='folder', help_first='the folder of files'):
        p = sub.add_parser(name, help=words, description=words[0].upper() + words[1:] + '.', parents=parents)
        p.add_argument(first, type=Path, metavar=first.upper(), help=help_first)
        p.set_defaults(run=run)
        return p
    command('make', do_make, 'one folder of files in, one finished PDF out', [asked, changes, extras]).add_argument('-o', '--out', type=Path, help='a .pdf to write, or the folder to save it in')
    p = command('batch', do_batch, 'a folder for each person in, a pack for each person out', [asked, changes], help_first='the folder that holds one folder for each person')
    p.add_argument('-o', '--out', type=Path, help='the folder to save everything in')
    p.add_argument('--people', metavar='CSV', help='who they are: folder or name, surname, first name, id, email')
    command('check', do_check, 'judge a PDF somebody else made against the request', [asked], 'file', 'the PDF')
    p = command('watch', do_watch, 'make the pack again whenever the folder changes', [asked, changes, extras])
    p.add_argument('-o', '--out', type=Path, required=True, help='a .pdf to write, or the folder to save it in')
    p.add_argument('--every', type=float, default=2, metavar='SECONDS', help='how often to look (2)')
    p.add_argument('--once', action='store_true', help='make it once and stop')
    command('ask', do_ask, 'print what is understood from a request', [], 'file', 'the request, as a text file, PDF or Word document')
    return top


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):                 # an old terminal should show a "?" rather than stop
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except Problem as e:
        print(f'onepdf: {e}', file=sys.stderr)
        return 2 if e.code == 'usage' else 1
    except OSError as e:
        print(f'onepdf: {e.filename or "a file"} could not be read or written: {e.strerror or e}.', file=sys.stderr)
        return 2
