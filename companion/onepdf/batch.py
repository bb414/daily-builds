"""A folder for each person in, a pack for each person out, and a plain account of who is complete,
who is missing what, and what to say to them.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import ask as asking
from . import pack as packing
from . import plan
from .core import Problem, js, list_of, natural, plural, size as say_size
from .give import csv

PERSON = js(r'^(?:full ?name|name|person|applicant|candidate|student|who)(?: name)?$')
TO_THEM = {'empty': 'arrived empty, with nothing in it', 'password': 'is locked with a password, so please send a copy without one', 'wrong-password': 'is locked with a password, so please send a copy without one',
           'locked': 'is locked so that only one program can open it, so please send an ordinary copy', 'damaged': 'is damaged and will not open, so please send it again'}


@dataclass
class Person:
    folder: str
    fields: dict
    email: str = ''
    pack: packing.Pack = None
    saved: list = field(default_factory=list)               # paths of the finished files

    @property
    def name(self):
        return ' '.join(v for v in (self.fields.get('firstname'), self.fields.get('surname')) if v) or self.folder

    @property
    def problems(self):
        return self.pack.problems if self.pack else []

    @property
    def unplaced(self):
        """Files that matched nothing they were asked for."""
        ids = [s['file'] for s in self.pack.job['said'] if s['kind'] == 'spare'] if self.pack else []
        return [r['name'] for r in self.pack.records if r['id'] in ids] if ids else []

    def gap(self, i, item):
        """What has not arrived of one thing: its label, with how many have come when several were
        wanted, or '' when there is nothing to chase."""
        pages = next((s['pages'] for s in self.pack.job['sections'] if s['item'] == i), []) if self.pack else []
        have = max(len({p['file'] for p in pages}), min(len(pages), item['n']))
        if have >= item['n'] or (item['optional'] and not have):
            return ''
        return item['label'] + (f' ({have} of {item["n"]} so far)' if have else f' ({item["n"]} of them)' if item['n'] > 1 else '')

    def short(self, items):
        return [g for g in (self.gap(i, it) for i, it in enumerate(items)) if g]

    def wrong(self):
        """Broken rules, leaving out plain gaps, which are counted as missing."""
        says = {'name': 'Their details are not all known, so the file is named after the folder. Add them to the list of people.'} if self.pack and self.pack.result.get('missing') else {}
        return [says.get(c['kind']) or packing.here(c['says']) for c in self.pack.broken if c['short'] != 'missing'] if self.pack else []

    def look(self):
        return [f'{n} is not like anything on the list. Have a look at it.' for n in self.unplaced] + [packing.here(c['says']) for c in self.pack.checks if c['state'] == 'you' and c['kind'] not in ('yours', 'item')] if self.pack else []

    def state(self, items):
        if not self.saved:
            return 'nothing usable' if self.problems else 'nothing sent'
        return 'missing something' if self.short(items) else 'complete' if self.pack.good else 'needs a fix'


def read_people(path):
    """[{folder, email, fields}] from a CSV with any sensible column names."""
    out, (heads, *rows) = [], packing.read_rows(path) or [[]]
    for row in rows:
        person = {'folder': '', 'email': '', 'fields': {}}
        for head, value in zip(heads, row):
            plain = re.sub(r'[^a-z0-9]+', ' ', head.lower().replace('(s)', 's')).strip()
            known = plan.field_for(plain)
            if not value:
                continue
            if 'folder' in plain or plain in ('directory', 'dir'):
                person['folder'] = value
            elif 'mail' in plain:
                person['email'] = value
            elif PERSON.search(plain):
                person['fields'] = {**{k: v for k, v in packing.split_name(value).items() if k != 'id'}, **person['fields']}
                person['folder'] = person['folder'] or value
            elif known and known[0] not in ('title', 'date', 'name'):
                person['fields'][known[0]] = value
        if person['folder'] or person['fields']:
            out.append(person)
    if not out:
        raise Problem('usage', f'No people could be read from {path}. It needs a heading row, such as: folder, surname, first name, id, email.')
    return out


def bare(text):                                             # "Malinová, Tereza" and "tereza malinova" are the same person
    return frozenset(re.findall('[a-z0-9]+', plan.safe_name(text).lower()))


def belongs(person, folder):
    """Does this row describe this folder? 3 for sure, 2 by full name, 1 by number, 0 no."""
    words, f = bare(folder), person['fields']
    full = bare(f'{f.get("firstname", "")} {f.get("surname", "")}')
    if person['folder'] and bare(person['folder']) == words:
        return 3
    if f.get('firstname') and f.get('surname') and full <= words:
        return 2
    return 1 if f.get('id') and bare(f['id']) <= words else 0


def filled(folder, known):
    """What the list says about somebody, with the gaps filled from the name of their folder."""
    guess, names = packing.split_name(folder), bare(f'{known.get("firstname", "")} {known.get("surname", "")}')
    if names:                                               # "Okoro Ada" with surname Okoro leaves Ada
        rest = ' '.join(w for w in re.findall(r"[^\W\d_][^\W_]*(?:['’-]\w+)*", folder) if not bare(w) <= names)
        guess.update(surname=rest, firstname=rest)
    return {k: v for k, v in {**guess, **known}.items() if v}


def line_up(folders, people):
    """One Person for each folder, and one for everybody on the list who has no folder."""
    pairs = sorted(((belongs(p, f), f, i) for f in folders for i, p in enumerate(people)), key=lambda x: -x[0])
    row_of = {}
    for sure, folder, i in pairs:                           # the surest matches first
        if sure and folder not in row_of and i not in row_of.values():
            row_of[folder] = i
    out = [Person(f, filled(f, people[row_of[f]]['fields']), people[row_of[f]]['email']) if f in row_of else Person(f, packing.split_name(f)) for f in folders]
    for i, p in enumerate(people):
        if i not in row_of.values():
            out.append(Person(p['folder'] or f'{p["fields"].get("firstname", "")} {p["fields"].get("surname", "")}'.strip(), p['fields'], p['email']))
    return out


def run(parent, out, ask_text, people, shelf, fields, tweak, tell):
    """Make every pack and save it. Returns [Person]."""
    folders = sorted((p for p in Path(parent).iterdir() if p.is_dir() and not packing.CLUTTER.search(p.name) and p.resolve() != out.resolve()), key=lambda p: natural(p.name))
    if not folders:
        raise Problem('usage', f'{parent} has no folders in it. It should hold one folder for each person.')
    everyone, used = line_up([p.name for p in folders], people), set()
    out.mkdir(parents=True, exist_ok=True)
    for person in everyone:
        here = Path(parent) / person.folder
        if not here.is_dir():
            continue
        tell(f'{person.name}: ', end='')
        found = packing.gather(here, deep=True)
        _, _, found = packing.find_request(found)              # a copy of the request in their folder is not one of their documents
        person.pack = packing.make(found, ask_text, shelf, {**fields, **person.fields}, tweak, person.folder)
        shelf.forget_others([])
        person.saved = save(person, out, used)
        tell(person.state(person.pack.job['items']))
    return everyone


def save(person, out, used):
    finals, saved = person.pack.finals, []
    if len(finals) > 1:                                     # several files for one person keep together in a folder
        out = out / plan.safe_name(person.folder)
        out.mkdir(exist_ok=True)
        used = set()
    for f in finals:
        if len(finals) == 1 and person.pack.result['missing']:
            f['name'] = f'{plan.safe_name(person.folder)}.pdf'          # better their own name than "Surname_Firstname"
        path = out / packing.unique(f['name'], used)
        if not packing.ours(path):
            raise Problem('usage', f'{path} is already there and this tool did not make it. Choose another folder with -o.')
        path.write_bytes(f['data'])
        f['data'] = b''                                     # a big batch should not all stay in memory
        saved.append(path)
    return saved


def summary_rows(everyone, items, out):
    rows = [['Folder', 'Name', 'Email', 'State', 'Missing', 'Wrong', 'Look at', 'Files that could not be used', 'Saved as', 'Pages', 'Size']]
    for p in everyone:
        files = p.pack.result.get('files', []) if p.pack else []
        rows.append([p.folder, p.name, p.email, p.state(items), '; '.join(p.short(items)), ' '.join(p.wrong()), ' '.join(p.look()), ' '.join(f'{r["name"]}: {r["problem"]}' for r in p.problems),
                     '; '.join(s.relative_to(out).as_posix() for s in p.saved), sum(f['pages'] for f in files) or '', say_size(sum(f['bytes'] for f in files)) if files else ''])
    return csv(rows)


def message(person, items, deadline):
    """What to send somebody whose pack has a gap, or '' when there is nothing to ask for."""
    short, bad = person.short(items), [r for r in person.problems if r['code'] != 'office']
    if not short and not bad:
        return ''
    lines = [f'Dear {person.fields.get("firstname") or person.name},', '']
    start = 'Thank you for sending your documents.' if person.saved else 'Thank you for your files, but we have not been able to use any of them.' if bad else 'We have not received anything from you yet.'
    if short:
        lines += [f'{start} We {"still " if person.saved else ""}need {"this" if len(short) == 1 else "these"}:', '', *(f'  - {s}' for s in short)]
    else:
        lines += [start]
    if bad:
        lines += ['', *(f'Your file "{r["name"]}" {TO_THEM.get(r["code"], "is not a kind of file we can use, so please send it as a PDF")}.' for r in bad)]
    if short and person.unplaced:
        lines += ['', f'We could not tell what {list_of(person.unplaced)} {"is" if len(person.unplaced) == 1 else "are"}. If {"it is" if len(person.unplaced) == 1 else "they are"} something on this list, please tell us which.']
    lines += ['', f'Please send {"it" if len(short) + len(bad) == 1 else "them"}{f" {deadline}" if deadline else " as soon as you can"}.', '', 'Kind regards,']
    return '\n'.join(lines)


def deadline_in(ask_text):
    return next((r['quote'] for r in asking.read(ask_text)['rules'] if r['kind'] == 'yours' and r['value'] == 'deadline'), '')


def messages(everyone, ask_text):
    """Every message that needs sending, ready to copy, with the address above each one."""
    items, deadline, out = asking.read(ask_text)['items'], deadline_in(ask_text), []
    for p in everyone:
        text = message(p, items, deadline)
        if text:
            out.append(f'To: {p.email or f"(no address for {p.name})"}\nSubject: Documents we still need from you\n\n{text}\n')
    return ('\n' + '-' * 60 + '\n\n').join(out) or 'Nobody needs chasing: every pack is complete.\n'


def headline(everyone, items):
    done = sum(1 for p in everyone if p.state(items) == 'complete')
    return f'{"All" if done == len(everyone) else done} {"" if done == len(everyone) else "of "}{plural(len(everyone), "pack")} {"is" if len(everyone) == 1 else "are"} complete'.replace('All 1 pack is', 'The one pack is')


def gaps(everyone, items):
    """One line on what is missing most often: "References from 4 people, Passport from 1"."""
    counts = {it['label']: sum(1 for p in everyone if p.gap(i, it)) for i, it in enumerate(items)}
    worst = sorted((k for k in counts if counts[k]), key=counts.get, reverse=True)
    said = [f'{k} from {plural(counts[k], "person", "people")}' for k in worst]
    return f'Still to come: {list_of(said)}.' if said else ''
