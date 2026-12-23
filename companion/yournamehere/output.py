"""Making the files: each person's, everyone's in one, email drafts and the merge log."""
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .jslike import test
from .mail import build_eml
from .run import (combined_office_file, email_for, file_safe, leftovers, match_files, merge_log_csv, office_file_for,
                  tidied_list_csv, unique_name)
from .slides import pptx_paragraphs
from .textio import UserError, utf8
from .word import docx_paragraphs

KIND = {'pdf': 'PDF', 'docx': 'Word file', 'pptx': 'PowerPoint deck'}


def plural(n, one, many=None):
    return f'{n} {one if n == 1 else many or one + "s"}'


def plural_label(tpl, n):
    return tpl.label if n == 1 or test('s$', tpl.label, 'i') else tpl.label + 's'


@dataclass(eq=False)
class PersonalFile:
    template: str
    name: str
    data: bytes


@dataclass
class Attachments:
    """Files that already exist: one for each person, matched by file name, and the same ones for everybody."""
    own: list = field(default_factory=list)         # (name, bytes)
    shared: list = field(default_factory=list)
    matches: dict = None

    def match(self, job):
        self.matches = match_files([n for n, _ in self.own], job.plan, job.run) if self.own else None

    def for_entry(self, entry):
        names = {m['file'] for m in self.matches['byPerson'].get(entry.id, [])} if self.matches else set()
        return [f for f in self.own if f[0] in names] + self.shared


# ---------------------------------------------------------------- LibreOffice

def office_to_pdf(files):
    """Turn Word and PowerPoint files, given as (ending, bytes), into PDFs with LibreOffice."""
    if not files:
        return []
    program = shutil.which('soffice') or shutil.which('libreoffice') or next(
        (p for p in ('/Applications/LibreOffice.app/Contents/MacOS/soffice', r'C:\Program Files\LibreOffice\program\soffice.exe')
         if Path(p).is_file()), None)
    if not program:
        raise UserError('--pdf needs LibreOffice to turn Word and PowerPoint files into PDFs, and it is not installed. Get it from libreoffice.org, or leave --pdf out.')
    with tempfile.TemporaryDirectory(prefix='your-name-here-') as tmp:
        folder = Path(tmp)
        (folder / 'pdf').mkdir()
        paths = []
        for i, (ext, data) in enumerate(files):
            paths.append(folder / f'{i:05}.{ext}')
            paths[-1].write_bytes(data)
        # a profile of its own, so a LibreOffice window that is already open does not get in the way
        command = [program, f"-env:UserInstallation={(folder / 'profile').as_uri()}", '--headless', '--convert-to', 'pdf',
                   '--outdir', str(folder / 'pdf')]
        for at in range(0, len(paths), 50):
            batch = paths[at:at + 50]
            try:
                subprocess.run(command + list(map(str, batch)), capture_output=True, timeout=120 + 20 * len(batch), check=False)
            except subprocess.TimeoutExpired:
                raise UserError('LibreOffice took too long to turn the files into PDFs. Try again with fewer people, or leave --pdf out.') from None
            except OSError as e:
                raise UserError(f'LibreOffice would not start: {e.strerror}.') from None
        out = [folder / 'pdf' / f'{p.stem}.pdf' for p in paths]
        missing = sum(1 for p in out if not p.is_file())
        if missing:
            raise UserError(f"LibreOffice could not turn {plural(missing, 'file')} into a PDF. Open one of the Word files in it to see why, or leave --pdf out.")
        return [p.read_bytes() for p in out]


# ---------------------------------------------------------------- the files

@dataclass
class Made:
    files: list = field(default_factory=list)       # (path inside the output, bytes)
    people: dict = field(default_factory=dict)      # entry id: {files, email}
    problems: list = field(default_factory=list)
    lines: list = field(default_factory=list)       # what was made, for people to read
    _taken: set = field(default_factory=set)

    def add(self, path, data):
        folder, slash, name = path.rpartition('/')
        base, _, ext = name.rpartition('.')
        k = 2
        while path.lower() in self._taken:
            path = f'{folder}{slash}{base} {k}.{ext}'
            k += 1
        self._taken.add(path.lower())
        self.files.append((path, data))


class Maker:
    def __init__(self, job, to_pdf=False):
        self.job, self.to_pdf = job, to_pdf
        self.problems = []
        self._pdf_makers = {}

    def pdf_maker(self, tpl):
        if tpl.id not in self._pdf_makers:
            from .pdf import PdfMaker       # only PDF templates need pypdf
            self._pdf_makers[tpl.id] = PdfMaker(self.job.run, self.job.plan, tpl, self.job.fonts)
            self._pdf_makers[tpl.id].problems = self.problems
        return self._pdf_makers[tpl.id]

    def personal_files(self, templates, entries):
        """Every person's own files: {entry id: [PersonalFile]}. With to_pdf, Word and slide files are followed by their PDF."""
        out = {e.id: [] for e in entries}
        for e in entries:
            for t in templates:
                name = next(f['name'] for f in e.files if f['template'] == t.id)
                if t.kind == 'pdf':
                    data = self.pdf_maker(t).for_person(e)
                else:
                    data, notes = office_file_for(self.job.run, self.job.plan, t, e)
                    left = leftovers((pptx_paragraphs if t.kind == 'pptx' else docx_paragraphs)(data))
                    if left:
                        self.problems.append(f"{e.person.label}'s {t.label} still says {', '.join(left)}.")
                    self.problems += [n for n in notes if n not in self.problems]
                out[e.id].append(PersonalFile(t.id, name, data))
        if self.to_pdf:
            office = [(files, f) for files in out.values() for f in files if not f.name.endswith('.pdf')]
            for (files, f), data in zip(office, office_to_pdf([(f.name.rpartition('.')[2], f.data) for _, f in office])):
                files.insert(files.index(f) + 1, PersonalFile(f.template, f.name.rpartition('.')[0] + '.pdf', data))
        return out

    def attached(self, files, email):
        """The files that go with a person's email: the templates chosen for it, as PDFs when they were turned into PDFs."""
        wanted = [f for f in files if email.attach is None or f.template in email.attach]
        as_pdf = {f.template for f in wanted if f.name.endswith('.pdf')}
        return [(f.name, f.data) for f in wanted if f.name.endswith('.pdf') or f.template not in as_pdf]


def make_files(job, want=('per-person', 'combined', 'emails'), to_pdf=False, attachments=None, tidied=False):
    """Everything the app puts in its zip, with the same names and folders."""
    run, plan = job.run, job.plan
    inc, documents, email = plan.included(), plan.documents(), plan.email_template()
    single = [t for t in documents if not t.has_next]
    attachments = attachments or Attachments()
    made, maker = Made(), Maker(job, to_pdf)
    personal = maker.personal_files(single, inc) if 'per-person' in want or 'emails' in want and email else {e.id: [] for e in inc}
    by_person = run.settings['layout'] == 'by-person'
    for e in inc:
        made.people[e.id] = {'files': [f.name for f in personal[e.id]]}
        if 'per-person' in want:
            for f in personal[e.id]:
                tpl = next(t for t in single if t.id == f.template)
                folder = file_safe(e.person.label) or f'Person {e.number}' if by_person else file_safe(plural_label(tpl, 2)) or 'Files'
                made.add(f'{folder}/{f.name}', f.data)
    if 'per-person' in want:
        made.lines += [f'{len(inc)} {plural_label(t, len(inc))} ({KIND[t.kind].replace(" file", "")}), one per person' for t in single]
    if 'combined' in want:
        _combined(job, maker, made)
    if 'emails' in want and email:
        used = set()
        for e in inc:
            if not e.email['ok']:
                continue
            files = maker.attached(personal[e.id], email) + attachments.for_entry(e)
            name = unique_name(file_safe(e.person.label) or f'Email {e.number}', 'eml', used)
            made.add('Email drafts/' + name, utf8(build_eml(email_for(run, plan, e), files)))
            made.people[e.id]['email'] = name
        made.lines.append(f"{plural(len(used), 'email draft')}, attachments included")
    made.add('Merge log.csv', utf8(merge_log_csv(plan, made.people)))
    if tidied:
        made.add('Tidied list.csv', utf8(tidied_list_csv(run, plan)))
    made.problems = maker.problems
    return made


def _combined(job, maker, made):
    inc = job.plan.included()
    office = []
    for t in job.plan.documents():
        title = f'Everyone - {file_safe(plural_label(t, 2))}'
        if t.kind == 'pdf':
            made.add(title + '.pdf', maker.pdf_maker(t).for_everyone(inc, f'{job.name}: {plural_label(t, 2)}'))
        else:
            data, sheets = combined_office_file(job.run, job.plan, t)
            if sheets is not None:
                title = f"{file_safe(t.label)} - {plural(sheets, 'sheet')}"
            made.add(f'{title}.{t.kind}', data)
            office.append((title, t.kind, data))
        made.lines.append(f"{t.label}: {plural(sheets, 'sheet')} of labels" if t.has_next
                          else f'one {KIND[t.kind]} with all {len(inc)} {plural_label(t, len(inc))}')
    if maker.to_pdf:
        for (title, _, _), data in zip(office, office_to_pdf([(kind, data) for _, kind, data in office])):
            made.add(title + '.pdf', data)


def write_folder(made, folder, overwrite=False):
    folder = Path(folder).expanduser()
    if folder.is_file():
        raise UserError(f'{folder} is a file, not a folder.')
    if folder.is_dir() and any(folder.iterdir()) and not overwrite:
        raise UserError(f'The folder {folder} already has files in it. Choose another with --out, or add --overwrite to write into it.')
    try:
        for path, data in made.files:
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(data)
    except OSError as e:
        raise UserError(f'{folder} could not be written to: {e.strerror}.') from None
    return folder
