"""Opening the work: a run file, a project saved by the app, or a list and templates named on the command line."""
import datetime
import json
from dataclasses import dataclass, field
from pathlib import Path

from .fields import field_key
from .layout import FontShelf
from .lists import PeopleList, file_ext, group_choices, load_list
from .mail import read_email_template
from .run import Plan, Run, check_pdf_fits, match_files, plan_run, read_project, template_label
from .slides import read_pptx_template
from .templates import Template
from .textio import UserError, from_utf8
from .word import read_docx_template

LIST_ENDINGS = ('csv', 'tsv', 'xlsx', 'xlsm', 'ods', 'vcf')
KINDS = {'docx': 'docx', 'dotx': 'docx', 'docm': 'docx', 'dotm': 'docx', 'pptx': 'pptx', 'potx': 'pptx', 'pdf': 'pdf',
         'eml': 'email', 'html': 'email', 'htm': 'email', 'md': 'email', 'msg': 'email', 'oft': 'email', 'txt': 'email', 'text': 'email', '': 'email'}


@dataclass
class Attachments:
    """Files that already exist: one for each person, matched by file name, and the same ones for everybody."""
    own: list = field(default_factory=list)         # (name, bytes)
    shared: list = field(default_factory=list)
    matches: dict = None

    def for_entry(self, entry):
        names = {m['file'] for m in self.matches['byPerson'].get(entry.id, [])} if self.matches else set()
        return [f for f in self.own if f[0] in names] + self.shared


@dataclass
class Job:
    """A run that is ready to make: its name, its plan and its fonts."""
    name: str
    run: Run
    plan: Plan
    fonts: FontShelf
    attachments: Attachments
    notes: list

    def attach(self, own=(), shared=()):
        """Add files to the emails; one with the same name as before takes its place."""
        a = self.attachments
        a.own = [f for f in a.own if f[0] not in dict(own)] + list(own)
        a.shared = [f for f in a.shared if f[0] not in dict(shared)] + list(shared)
        a.matches = match_files([n for n, _ in a.own], self.plan, self.run) if a.own else None


@dataclass
class Source:
    """Everything a run is made from, before it is worked out. Season runs swap the list and keep the rest."""
    name: str
    people_list: PeopleList
    templates: list
    settings: dict
    overrides: dict
    include: dict
    edits: dict
    fonts: FontShelf
    attachments: Attachments = field(default_factory=Attachments)


def read_file(path):
    path = Path(path).expanduser()
    try:
        return path.read_bytes()
    except FileNotFoundError:
        raise UserError(f'There is no file called {path}.') from None
    except IsADirectoryError:
        raise UserError(f'{path} is a folder, not a file.') from None
    except OSError as e:
        raise UserError(f'{path} could not be opened: {e.strerror}.') from None


def read_json(path):
    try:
        return json.loads(from_utf8(read_file(path)))
    except ValueError as e:
        raise UserError(f'{path} is not valid JSON ({e}).') from None


def read_template(name, data, meta):
    """Read one template. meta carries its label, boxes and other choices, as run and project files hold them."""
    ext = file_ext(name)
    kind = meta.get('kind') or KINDS.get(ext)
    if ext == 'doc':
        raise UserError(f'{name} is an older Word document (.doc). Open it in Word or LibreOffice, save it as .docx, and use that.')
    if not kind:
        raise UserError(f'{name} is not a letter, slides, a PDF or an email, so it cannot be used as a template.')
    saved = meta.get('email')
    if kind == 'email' and saved:
        tpl = Template('email', name, subject=saved.get('subject') or '', text=saved.get('text') or '', to=saved.get('to') or '',
                       cc=saved.get('cc') or '', bcc=saved.get('bcc') or '', reply_to=saved.get('replyTo') or '', html=saved.get('html') or '')
    elif kind == 'pdf':
        from .pdf import read_pdf_template      # only PDF templates need pypdf
        tpl = read_pdf_template(name, data, meta.get('boxes'), meta.get('flatten') is not False)
    else:
        tpl = {'docx': read_docx_template, 'pptx': read_pptx_template, 'email': read_email_template}[kind](name, data)
    tpl.label = meta.get('label') or template_label(name)
    tpl.use = meta.get('use') is not False
    return tpl


def _guarded(name, read, *args):
    """Damaged files can fail in many ways; whatever happens, say which file it was."""
    try:
        return read(*args)
    except UserError:
        raise
    except Exception as e:      # a file nobody planned for should not end in a traceback
        raise UserError(f'{name} could not be read: {e}') from e


def _templates(items):
    out = []
    for name, data, meta in items:
        tpl = _guarded(name, read_template, name, data, meta)
        tpl.id = f't{len(out) + 1}'
        out.append(tpl)
    for tpl, (_, _, meta) in zip(out, items):
        chosen = (meta.get('email') or {}).get('attach')        # documents by their place in the file
        if chosen is not None:
            tpl.attach = [out[k].id for k in chosen if 0 <= k < len(out)]
    # a run sends one email: the last one given
    for tpl in [t for t in out if t.kind == 'email' and t.use][:-1]:
        tpl.use = False
    return out


def open_list(path, sheet=None, header_row=None):
    data = read_file(path)
    return _guarded(Path(path).name, load_list, Path(path).name, data, sheet, header_row)


def open_source(run_file=None, list_file=None, template_files=(), box_file=None, need_list=True):
    if run_file:
        if list_file or template_files or box_file:
            raise UserError('Give either a run or project file, or --list and --template, not both.')
        j = read_json(run_file)
        if not isinstance(j, dict) or j.get('app') != 'your-name-here':
            raise UserError(f'{run_file} is not a run file or a project saved by the app.')
        return _from_run_file(Path(run_file), j, need_list) if j.get('kind') == 'run' else _from_project(run_file)
    if not list_file or not template_files:
        raise UserError('Give a run or project file, or a list with --list and at least one --template.')
    items = [(Path(p).name, read_file(p), {}) for p in template_files]
    if box_file:
        _give_boxes(items, read_json(box_file), box_file)
    return Source(template_label(Path(list_file).name), open_list(list_file), _templates(items), {}, {}, {}, {}, FontShelf())


def _give_boxes(items, boxes, box_file):
    """A box file is a list of boxes for the PDF template, or lists of boxes by template file name."""
    pdfs = [i for i in items if file_ext(i[0]) == 'pdf']
    if not pdfs:
        raise UserError('--box places text on a PDF template, and none was given.')
    if isinstance(boxes, list):
        boxes = {pdfs[0][0]: boxes}
    for name, found in boxes.items():
        item = next((i for i in pdfs if i[0] == name), None)
        if not item or not isinstance(found, list):
            raise UserError(f'{box_file} has boxes for {name}, which is not one of the PDF templates.')
        for b in found:
            missing = [k for k in ('x', 'y', 'w', 'h', 'text') if k not in b]
            if missing:
                raise UserError(f"A box in {box_file} has no {' or '.join(missing)}. Each box needs x, y, w, h (in points) and text.")
        item[2]['boxes'] = found


def _from_run_file(path, j, need_list):
    folder = path.parent
    items = []
    for t in j.get('templates') or []:
        if not t.get('file'):
            raise UserError(f'A template in {path} has no "file".')
        items.append((Path(t['file']).name, read_file(folder / t['file']), t))
    if not items:
        raise UserError(f'{path} names no templates.')
    if need_list and not j.get('list'):
        raise UserError(f'{path} names no list.')
    people_list = open_list(folder / j['list'], j.get('sheet'), j.get('headerRow')) if need_list else None
    fonts = FontShelf([(Path(f).name, read_file(folder / f)) for f in j.get('fonts') or []])
    # people write these by hand: any spelling of the field, and just the column's name, will do
    overrides = {field_key(k): v if isinstance(v, dict) else {'column': v} for k, v in (j.get('overrides') or {}).items()}
    return Source(j.get('name') or template_label(path.name), people_list, _templates(items), j.get('settings') or {},
                  overrides, j.get('include') or {}, j.get('edits') or {}, fonts)


def _from_project(path):
    p = read_project(read_file(path))
    if not p['list']:
        raise UserError(f'{path} has no list in it.')
    name, data = p['list']
    return Source(template_label(name), _guarded(name, load_list, name, data, p['sheet'], p['headerRow']),
                  _templates([(t.get('name') or '', t['data'], t) for t in p['templates']]),
                  {**p['settings'], 'date': datetime.date.today().isoformat()},     # not the day it was saved
                  p['overrides'], p['include'], p['edits'], FontShelf(p['fonts']), Attachments(p['own'], p['shared']))


def find_column(name, columns):
    """A column by its name, whatever the capitals."""
    found = name if name in columns else next((c for c in columns if c.lower() == name.lower()), None)
    if not found:
        raise UserError(f"The list has no column called {name}. It has: {', '.join(columns)}.")
    return found


def plan_job(source, settings=None, joins=None):
    """Work the run out. settings and joins from the command line win over the file's own."""
    settings = {**source.settings, **(settings or {})}
    overrides = {**source.overrides, **(joins or {})}
    columns = source.people_list.column_names()
    if settings.get('groupBy'):
        settings['groupBy'] = find_column(settings['groupBy'], columns)
    overrides = {k: {**v, 'column': find_column(v['column'], columns)} if v.get('column') else v for k, v in overrides.items()}
    notes = []

    def work_out():
        run = Run(source.people_list, source.templates, settings, overrides, source.include, source.edits)
        return run, plan_run(run)
    run, plan = work_out()
    if plan.uses_each and 'groupBy' not in settings:
        # a template with {{each}} means one letter for several rows
        choices = sorted(group_choices(source.people_list), key=lambda g: not g['repeats'])
        if choices:
            settings['groupBy'] = choices[0]['column']
            notes.append(f"Rows with the same {choices[0]['column']} share one letter, because a template uses {{{{each}}}}. Use --group-by to choose another column.")
            run, plan = work_out()
    check_pdf_fits(run, plan, source.fonts)
    notes += [f'{name} is a variable font: PDFs will use only its default weight, which can be very thin. The static version of the font (Regular or Bold) is safer.'
              for name, m in source.fonts.custom.items() if m.variable]
    job = Job(source.name, run, plan, source.fonts, Attachments(source.attachments.own, source.attachments.shared), notes)
    job.attach()
    return job
