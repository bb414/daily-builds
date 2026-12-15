"""From a folder of files to a finished pack: gather what is there, find the request, open everything,
plan, build and check. The steps after opening follow src/ui/2-state.js, so both make the same files.
"""
import csv
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path

from pypdf import PdfReader

from . import ask as asking
from . import build, files, plan
from .core import Problem, natural, plural, size as say_size
from .shrink import word

EMPTY_ASK = 'One PDF.'
# The app's sentences point at its own pages; here they point at the options that do the same.
HERE = [(re.compile(a), b) for a, b in (
    (r'Choose (\w+) under Numbers to fit them\.', r'Add --paper \1 to fit them.'), (r'There is no contents page\. Switch it on under Numbers\.', 'There is no contents page. Add --contents.'),
    (r'Type your (.+) under Numbers and it goes on every page\.', r'Add --header "your \1" and it goes on every page.'), (r'Type your name under Hand in', 'Give the name with --set surname=... --set firstname=...'),
    (r'You can cut it down the middle under Pages\.', 'Add --halve to cut it down the middle.'), (r'Labels are switched off under Numbers\.', 'Labels are switched off.'),
    (r'Choose one PDF under Hand in to get (\w+)\.', r'Use --split one to get \1.'), (r' Pick them under Numbers\.', ''), (r'made grey\. Switch that off under Size\.', 'made grey. Leave out --grey.'),
    (r'Choose greys under Size\.', 'Add --grey to take it out.'), (r'Switch that off under Size\.', 'Leave out --bw.'), (r'Raise it under Size, or scan it again\.', 'Scan it again, or allow a bigger file.'),
    (r'Fill in (.+) under Hand in\.', r'Fill in \1 with --set, for example --set surname=Novak.'))]
CLUTTER = re.compile(r'(?:^|/)(?:\.|~\$|__MACOSX|Thumbs\.db$|desktop\.ini$)', re.I)


def here(text):
    for pattern, better in HERE:
        text = pattern.sub(better, text)
    return text


@dataclass
class Pack:
    """One finished job: the plan, the PDFs, and how they measure up."""
    job: dict
    records: list
    finals: list = field(default_factory=list)              # [{name, data, report}]
    result: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)
    proof: str = ''

    @property
    def problems(self):
        return [r for r in self.records if r.get('problem')]

    @property
    def broken(self):
        return [c for c in self.checks if c['state'] == 'broken']

    @property
    def good(self):
        """Everything that can be checked is met. With no list of documents to go by, a file that
        could not be used is a gap too."""
        return bool(self.finals) and not self.broken and (bool(self.job['items']) or not self.problems)


class Shelf:
    """Opens files and remembers them, so a watched folder only opens again what has changed."""

    def __init__(self, passwords=None):
        self.passwords, self.kept, self.serial = {k.lower(): v for k, v in (passwords or {}).items()}, {}, 0

    def open(self, name, data):
        password = next((self.passwords[k] for k in (name.lower(), name.rsplit('/', 1)[-1].lower(), '') if k in self.passwords), '')
        key = (name, data, password)
        if key not in self.kept:
            self.serial += 1
            self.kept[key] = files.open_file(f'f{self.serial}', name, data, password)
        return self.kept[key]

    def forget_others(self, records):
        """Let go of files that are no longer in use."""
        ids = {r['id'] for r in records}
        self.kept = {k: v for k, v in self.kept.items() if v[0]['id'] in ids}


# ---- gathering -----------------------------------------------------------------------------------

def gather(folder, leave_out=(), deep=False):
    """[(name, bytes)] for every file in a folder, with zips opened up, in a sensible order."""
    leave_out, found = {Path(p).resolve() for p in leave_out}, []
    for path in sorted(Path(folder).glob('**/*' if deep else '*'), key=lambda p: natural(p.relative_to(folder).as_posix())):
        name = path.relative_to(folder).as_posix()
        if CLUTTER.search(name) or not path.is_file() or path.resolve() in leave_out:
            continue
        try:
            found += opened_up(name, path.read_bytes())
        except OSError:
            found.append((name, b''))                       # listed as empty, which is what a file still syncing is
    return found


def opened_up(name, data):
    if files.kind_of(data, name)['kind'] != 'zip':
        return [(name, data)]
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            inside = [i for i in z.infolist() if not i.is_dir() and not CLUTTER.search(i.filename) and i.file_size < 1e9]
            return [(i.filename.rsplit('/', 1)[-1], z.read(i)) for i in inside]
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
        return [(name, data)]                               # locked or damaged: kept whole, and explained when it is opened


def reads_like_a_request(name, data):
    if not re.search(r'\.(?:txt|md)$', name, re.I) or len(data) >= 20000:
        return False
    text = files.as_text(data)
    return bool(text) and sum(1 for r in asking.read(text)['rules'] if r['kind'] != 'yours') >= 2


def find_request(found):
    """Take the request out of a pile of files, if one of them is it. Returns (text, its name, other files)."""
    at = next((i for i, f in enumerate(found) if reads_like_a_request(*f)), None)
    return ('', '', found) if at is None else (files.as_text(found[at][1]).strip(), found[at][0], found[:at] + found[at + 1:])


def read_request(path):
    """The words of a request kept in a text file, an email, a PDF or a Word document."""
    data = Path(path).read_bytes()
    text = files.as_text(data) if files.kind_of(data, str(path))['kind'] == 'text' else None
    if text is None:
        rec, _ = files.open_file('ask', Path(path).name, data)
        text = '\n'.join(p['words'] for p in rec['pages'])
        if not text.strip():
            raise Problem('usage', f'No words could be read in {path}. {rec.get("problem") or "It looks like a scan. Type out what they asked for with --ask-text."}')
    return text.strip()


def read_rows(path):
    """The rows of a CSV, whichever separator and encoding the spreadsheet used."""
    text = files.as_text(Path(path).read_bytes()) or ''
    rows = csv.reader(StringIO(text), delimiter=max(',;\t', key=text.split('\n', 1)[0].count))
    return [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]


# ---- names ---------------------------------------------------------------------------------------

def split_name(text):
    """'Surname, First', 'First Surname' or 'Surname_First', with any long number taken to be their reference."""
    out, number = {}, re.search(r'(?<![^\W_])[A-Z]{0,3}\d{4,}(?![^\W_])', text)
    if number:
        out['id'], text = number[0], text.replace(number[0], ' ')
    text = re.sub(r'\([^)]*\)', ' ', text)
    runs = [' '.join(p.split()).strip(' -') for p in re.split('[,_]', text)]
    runs = [p for p in runs if p]
    if len(runs) > 1 and (',' in text or ' ' not in runs[0]):
        out['surname'], out['firstname'] = runs[:2]
    elif runs:                                              # "Ada Okoro_assignsubmission_file" is Ada Okoro
        *first, out['surname'] = runs[0].split()
        out['firstname'] = ' '.join(first)
    return {k: v for k, v in out.items() if v}


def set_field(fields, key, value):
    """Fill in a field by any name people use for it: "first name", "Candidate number", "surname"."""
    known = plan.field_for(key)
    if not known:
        raise Problem('usage', f'"{key}" is not something that can be filled in. Try surname, firstname, initials, id, module or title.')
    fields.update({k: v for k, v in split_name(value).items() if k != 'id'} if known[0] == 'name' else {known[0]: value.strip()})


def names(typed):
    """A test for whether some words hold this name. Whole words only, side by side when they are short, so
    "Li Wu" is found and "linen wuthering" is not."""
    def flat(s):
        return ' ' + ' '.join(re.findall(r'[^\W_]+', plan.safe_name(s).lower())) + ' '
    parts = flat(typed).split()
    sides = [flat(' '.join(p)) for p in (parts, parts[::-1])]

    def found(text):
        words = flat(text)
        return any(s in words for s in sides) or (len(parts) > 1 and all(len(p) > 3 and f' {p} ' in words for p in parts))
    return found


def words_on(facts):
    """Everything that can be read on a page, with what has been typed into its form."""
    return f'{facts["words"]}\n{facts.get("answers", "")}'


# ---- making --------------------------------------------------------------------------------------

def make(found, ask_text, shelf, fields=None, tweak=None, title='', tell=None):
    """Open, sort, build and check one pack. tweak(job) applies the choices made on the command line."""
    opened = [shelf.open(*f) for f in found]
    records, docs = [r for r, _ in opened], {r['id']: d for r, d in opened}
    job = plan.start(ask_text or EMPTY_ASK, records, {'fields': fields or {}})
    if job['marks']['header']['on']:                        # "candidate number on every page": the number is already known
        job['marks']['header']['text'] = job['fields'].get('id') or job['marks']['header']['text']
    if tweak:
        tweak(job)
    pack = Pack(job, records)
    if any(s['pages'] for s in job['sections']):
        name = plan.file_name(job['name'], job['fields'], date.today().isoformat(), title)
        pack.finals = build_files(job, docs, name, tell)
        measure(pack, name)
        pack.proof = prove_words(pack)
    return pack


def build_files(job, docs, name, tell):
    anonymous = any(r['kind'] == 'anonymous' for r in job['rules'])
    title, marks = '' if anonymous else name['name'].removesuffix('.pdf').replace('_', ' '), job['marks']['numbers']
    filled = [s for s in job['sections'] if s['pages']]
    if job['split'] == 'sections':
        used, finals = set(), []
        for s in filled:
            data, report = build.build(docs, job, {'section': s['id']}, s['title'], tell)
            finals.append({'name': unique(name_for(job, s, name), used), 'data': data, 'report': report})
        return finals
    if job['split'] == 'parts' and job['size']['limit']:
        whole = {**job, 'size': {**job['size'], 'limit': 0, 'mode': 'leave' if job['size']['mode'] == 'limit' else job['size']['mode']}}
        report, lay = build.build(docs, whole, None, title, tell)[1], plan.layout(job)
        cuts, finals = plan.parts(report['layout'], report['weights'], job['size']['limit']), []
        for i, (a, b) in enumerate(((c['from'], c['to']) for c in cuts), 1):
            pages = [{**p, 'links': [{**x, 'to': x['to'] - a} for x in p.get('links', ()) if a <= x['to'] < b]} for p in lay['pages'][a:b]]
            part = {'pages': pages, 'rows': [], 'labels': [{'from': 0, 'style': 'D', 'start': marks['start'] + a}], 'outline': [{**o, 'page': o['page'] - a} for o in lay['outline'] if a <= o['page'] < b]}
            data, made = build.build(docs, job, part, f'Part {i} of {len(cuts)}', tell)
            finals.append({'name': name['name'].replace('.pdf', f' part {i} of {len(cuts)}.pdf') if len(cuts) > 1 else name['name'], 'data': data, 'report': {**made, 'found': report['found']}, 'from': a})
        return finals
    data, report = build.build(docs, job, None, title, tell)
    return [{'name': name['name'], 'data': data, 'report': report}]


def name_for(job, section, name):
    """The name of one document's own file when each is saved separately."""
    if any(p.get('field') == 'title' for p in plan.name_parts(job['name'])):
        return plan.file_name(job['name'], job['fields'], date.today().isoformat(), section['title'])['name']
    own = plan.safe_name(section['title'])
    if job['name'] and not name['missing']:
        return f'{name["name"].removesuffix(".pdf")}_{own.replace(" ", "_" if "_" in name["name"] else " ")}.pdf'
    return f'{own}.pdf'


def unique(name, used):
    out, k = name, 2
    while out.lower() in used:
        out, k = name.removesuffix('.pdf') + f' {k}.pdf', k + 1
    used.add(out.lower())
    return out


def search_name(job, typed, finals):
    """Work that is marked blind: which pages still carry the name, how many are pictures that cannot be
    read, and whether the name is in something this tool adds."""
    if not typed or not any(r['kind'] == 'anonymous' for r in job['rules']):
        return {'nameHits': None, 'unread': 0}
    named, marks = names(typed), job['marks']
    facts = [(f'page {n} of {f["name"]}' if len(finals) > 1 else n + marks['numbers']['start'] - 1, plan.facts_of(job, p))
             for f in finals for n, p in enumerate(f['report']['layout'], 1) if p['kind'] == 'page']
    titled = next((s['title'] for s in job['sections'] if s['pages'] and named(s['title'])), '') if marks['bookmarks'] or marks['contents'] or marks['titles'] else ''
    own = 'the line printed on every page' if marks['header']['on'] and named(marks['header']['text']) else f'the document name "{titled}"' if titled else ''
    return {'nameHits': [n for n, f in facts if named(words_on(f))], 'unread': sum(1 for _, f in facts if f['scan'] or f['picture']), 'nameOwn': own}


def measure(pack, name):
    """Set what came out against what was asked."""
    job, reports = pack.job, [f['report'] for f in pack.finals]
    dpis = [r['dpi'] for r in reports if r['dpi']]
    pack.result = {
        'files': [{'name': f['name'], 'bytes': len(f['data']), 'pages': f['report']['pages'], 'sizes': f['report']['sizes']} for f in pack.finals],
        'found': {k: v for r in reports for k, v in r['found'].items()}, 'missing': [m for m in name['missing'] if job['split'] != 'sections' or m['field'] != 'title'], 'dpi': min(dpis, default=0),
        'lost': list(dict.fromkeys(c for r in reports for c in r['lost'])), 'inColour': any(r['inColour'] for r in reports),
        'grey': job['size']['grey'] and not any(r['colourLeft'] for r in reports), 'mono': job['size']['mono'], **search_name(job, plan.full_name(job['fields']), pack.finals),
    }
    pack.checks = plan.checks(job, pack.result)
    limit, biggest = job['size']['limit'], max(len(f['data']) for f in pack.finals)
    if limit and not any(r['kind'] == 'size' for r in job['rules']):         # a limit given on the command line is held to as well
        pack.checks.append({'kind': 'size', 'quote': 'your own limit', 'state': 'met' if biggest <= limit else 'broken', 'short': say_size(biggest), 'says': f'It comes to {say_size(biggest)}. The limit is {say_size(limit)}.'})


def prove_words(pack):
    """Open the finished files again and make sure no typed word went missing on the way."""
    def flat(s):
        return re.sub(r'\s+', '', s)
    checked = lost = 0
    for f in pack.finals:
        pages = PdfReader(BytesIO(f['data'])).pages
        for page, p in zip(pages, f['report']['layout']):
            words = flat(plan.facts_of(pack.job, p)['words']) if p['kind'] == 'page' else ''
            if words:
                checked += 1
                lost += words[:4000] not in flat(page.extract_text())
    total = sum(f['report']['pages'] for f in pack.finals)
    if lost:
        return f'Opened again after saving: the words on {plural(lost, "page")} read differently from the original, so look at {"it" if lost == 1 else "them"} before you send it.'
    return f'Opened again after saving: {"its one page is" if total == 1 else f"all {total} pages are"} there' + (f', and the words on {plural(checked, "typed page")} match the originals.' if checked else '.')


def ours(path):
    """May this path be written to? Only when nothing is there, or a pack this tool made earlier."""
    if not path.exists():
        return True
    try:
        return (PdfReader(path).metadata or {}).get('/Producer') == build.PRODUCER.decode()
    except Exception:                                       # whatever it is, it is not one of ours
        return False


def about_size(pack):
    """What had to be done to the pictures, and what to try when the pack is still too big."""
    said, pictures = [], [p for f in pack.finals for p in f['report']['pictures']]
    changed, limit = [p['dpi'] for p in pictures if p['level']], say_size(pack.job['size']['limit'])
    if changed:
        said.append(f'{plural(len(changed), "picture was", "pictures were")} made smaller. The coarsest is now {min(changed)} dpi, which is {word(min(changed))} on paper.')
    if any(c['kind'] == 'size' for c in pack.broken):
        bw = '' if pack.job['size']['mono'] or not pictures else '--bw to store typed scans in black and white, or '
        said.append(f'Try {bw}--split parts to save several PDFs, each under {limit}.')
    return ' '.join(said)
