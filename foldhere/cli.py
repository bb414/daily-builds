"""The command line: python -m foldhere make | plan | check | batch | watch | print | test-sheet.

Every message is meant for the person at the keyboard: plain words, no stack traces.
"""

import argparse
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pypdf

from .recipes import apply_recipe, recipes_for
from . import __version__
from . import model as M
from .poster import PlanError
from .read import OFFICE_EXTENSIONS, PICTURE_EXTENSIONS, ReadError, read_path
from .units import CARD_SIZES, PAPER, PAPER_ORDER, POSTER_SIZES
from .write import WriteError, write_plan

JOB_WORDS = {'booklet': 'booklet', 'handout': 'handout', 'handouts': 'handout', 'poster': 'poster', 'cards': 'cards', 'card': 'cards'}
WATCH_FOLDERS = {'booklet': 'booklet', 'handouts': 'handout', 'poster': 'poster', 'cards': 'cards'}
LEVEL_MARK = {'fix': 'Fix', 'look': 'Look', 'note': 'Note'}
PARTIAL = ('.part', '.crdownload', '.tmp', '.download', '.partial')


class UserError(Exception):
    """Something the person can put right; printed without a stack trace."""

    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ settings from flags

ON = {'action': 'store_true', 'default': None}
MM = {'type': float, 'metavar': 'MM'}
SAME = object()  # the setting takes the flag's own value

# (group, flag, argparse options, help, 'jobs:setting' it sets (None for page options), value)
LAYOUT_FLAGS = [
    ('every layout', '--paper', {'choices': PAPER_ORDER}, 'paper in the printer (default A4)', 'booklet handout poster cards:paper', SAME),
    ('every layout', '--edge', MM, 'blank margin the printer needs at the paper edge', 'booklet poster cards:edge', SAME),
    ('every layout', '--no-marks', ON, 'leave out fold, cut and trim marks', 'booklet poster cards:marks', False),
    ('every layout', '--split', {'choices': ['auto', 'yes', 'no']}, 'cut pages saved as spreads back into single pages', None, SAME),
    ('every layout', '--no-trim', ON, 'print the whole page, ignoring a trim box (bleed)', None, SAME),
    ('every layout', '--drop-blank', ON, 'leave out pages that look blank', None, SAME),
    ('booklets', '--blanks', {'choices': ['auto', 'end', 'before-back', 'after-cover']}, 'where blank pages go', 'booklet:blanks', SAME),
    ('booklets', '--rtl', ON, 'open from the right (also handouts)', 'booklet handout:rtl', SAME),
    ('booklets', '--sections', {'type': int, 'metavar': 'SHEETS'}, 'fold in sections of this many sheets, for a thick booklet', 'booklet:section', SAME),
    ('booklets', '--cover-separate', ON, 'save the cover sheet as its own file (to print on card)', 'booklet:cover', 'separate'),
    ('booklets', '--fit', {'choices': ['fit', 'actual']}, 'scale pages to fit, or print them at actual size', 'booklet:fit', SAME),
    ('booklets', '--turn', {'choices': ['auto', 'never', 'always']}, 'turn landscape pages a quarter turn (also handouts)', 'booklet handout:turn', SAME),
    ('booklets', '--creep', ON, 'allow for paper thickness (inner pages move towards the fold)', 'booklet:creep', SAME),
    ('booklets', '--thickness', MM, 'paper thickness for --creep (default 0.1)', 'booklet:thickness', SAME),
    ('booklets', '--long-edge-only', ON, 'for printers that only flip on the long edge', 'booklet:longEdgeOnly', SAME),
    ('handouts', '--per-sheet', {'type': int, 'choices': M.HANDOUT_COUNTS, 'metavar': 'N'}, 'pages to a side: ' + ', '.join(map(str, M.HANDOUT_COUNTS)), 'handout:perSheet', SAME),
    ('handouts', '--lines', ON, 'ruled lines beside each page for notes (up to 4 to a side)', 'handout:lines', SAME),
    ('handouts', '--order', {'choices': ['across', 'down']}, 'fill rows first (across) or columns first (down)', 'handout:order', SAME),
    ('handouts', '--orientation', {'choices': ['auto', 'portrait', 'landscape']}, 'way round for the sheets (also posters)', 'handout poster:orientation', SAME),
    ('handouts', '--no-frame', ON, 'no frame round each page', 'handout:frame', False),
    ('handouts', '--no-numbers', ON, 'no page numbers under each page', 'handout:numbers', False),
    ('handouts', '--no-header', ON, 'no title line at the top of each side', 'handout:header', False),
    ('handouts', '--gap', MM, 'space between pages or cards', 'handout cards:gap', SAME),
    ('handouts', '--margin', MM, 'margin round each side', 'handout:margin', SAME),
    ('handouts', '--one-side', ON, 'print on one side only', 'handout:sides', 'one'),
    ('posters', '--page', {'type': int, 'metavar': 'N'}, 'which page to enlarge (1 is the first)', 'poster:page', lambda v: v - 1),
    ('posters', '--size', {'choices': list(POSTER_SIZES)}, 'finished poster size (default A2)', 'poster:size', SAME),
    ('posters', '--width-mm', MM, 'finished poster width, or card width with --height-mm', 'poster cards:widthMm', SAME),
    ('posters', '--overlap', MM, 'overlap to glue between sheets (default 10)', 'poster:overlap', SAME),
    ('posters', '--no-labels', ON, 'no sheet labels', 'poster:labels', False),
    ('posters', '--no-key', ON, 'no key sheet', 'poster:key', False),
    ('cards', '--card-size', {'choices': ['auto', 'page'] + list(CARD_SIZES)}, 'card size (auto uses the page size when it is small)', 'cards:size', SAME),
    ('cards', '--height-mm', MM, 'card height, with --width-mm', 'cards:heightMm', SAME),
    ('cards', '--backs', {'choices': ['auto', 'pairs', 'none']}, 'pairs: every second page is the back of the card before it', 'cards:backs', SAME),
    ('cards', '--mode', {'choices': ['auto', 'repeat', 'sequence']}, 'repeat one card to fill the sheet, or print them in order', 'cards:mode', SAME),
    ('cards', '--copies', {'type': int, 'metavar': 'N'}, 'copies of each card', 'cards:copies', SAME),
    ('cards', '--cut-stack', ON, 'cut-and-stack order', 'cards:cutStack', SAME),
    ('tickets', '--numbered', ON, 'number each card, for raffle and event tickets', 'cards:numbered', SAME),
    ('tickets', '--number-count', {'type': int, 'metavar': 'N'}, 'how many tickets (default: fill whole sheets)', 'cards:numberCount', SAME),
    ('tickets', '--number-from', {'type': int, 'metavar': 'N'}, 'first number (default 1)', 'cards:numberFrom', SAME),
    ('tickets', '--number-at', {'choices': ['bottom-right', 'bottom-left', 'top-right', 'top-left', 'both-ends']}, 'where the number goes (both-ends: ticket and stub)', 'cards:numberAt', SAME),
    ('tickets', '--number-prefix', {'metavar': 'TEXT'}, 'text before the number (default "No. ")', 'cards:numberPrefix', SAME),
    ('tickets', '--number-digits', {'type': int, 'metavar': 'N'}, 'pad numbers with zeros to this many digits (default 3)', 'cards:numberDigits', SAME),
    ('tickets', '--number-size', {'type': float, 'metavar': 'PT'}, 'size of the number in points (default 11)', 'cards:numberSize', SAME),
    ('tickets', '--no-number-panel', ON, 'no white panel behind the number', 'cards:numberPanel', False),
]


def add_layout_flags(p):
    p.add_argument('--job', choices=sorted(JOB_WORDS), metavar='JOB', help='what to make: booklet, handout, poster or cards')
    p.add_argument('--job-file', metavar='SAVED.foldhere.json', help='settings saved from the app (its page order is used when the files match)')
    p.add_argument('--password', help='password for a locked PDF (only used on this computer)')
    p.add_argument('--recipe', metavar='NAME', help='start from a recipe (python -m foldhere recipes lists them); flags change it further')
    groups = {}
    for group, flag, options, text, _, _ in LAYOUT_FLAGS:
        if group not in groups:
            groups[group] = p.add_argument_group(group)
        groups[group].add_argument(flag, help=text, **options)


def add_output_flags(p):
    p.add_argument('-o', '--output', metavar='OUT', help='file (.pdf or .zip) or folder for the result')
    p.add_argument('--manual-duplex', action='store_true', default=None, help='no two-sided printing: make a fronts file and a backs file')
    p.add_argument('--reverse-backs', action='store_true', default=None, help='with --manual-duplex: backs in reverse order (face-up printers)')
    p.add_argument('--turn-backs', action='store_true', default=None, help='with --manual-duplex: turn the backs round')


def settings_from_flags(args, job, base):
    """The job's settings with the flags given on the command line laid over them."""
    settings = dict(base)
    ignored = []
    for _, flag, _, _, spec, value in LAYOUT_FLAGS:
        given = getattr(args, flag[2:].replace('-', '_'), None)
        if given is None or spec is None:
            continue
        jobs, key = spec.split(':')
        if job not in jobs.split():
            ignored.append(flag)
            continue
        settings[key] = given if value is SAME else (value(given) if callable(value) else value)
    return settings, ignored


# ------------------------------------------------------------------ files in, plan out

class Job:
    """Everything worked out for one run: the files, pages, plan and printing choices."""

    def __init__(self):
        self.records = []
        self.good = []
        self.notes = []
        self.pages = []
        self.base_decisions = []
        self.plan = None
        self.options = {}
        self.printing = {'manual': False, 'reverseBacks': False, 'turnBacks': False}

    def title(self):
        if not self.good:
            return ''
        first = self.good[0].name
        return first if len(self.good) == 1 else first + ' and ' + str(len(self.good) - 1) + ' more'


def load_job_file(path):
    try:
        obj = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise UserError(str(path) + ' was not found.')
    except (OSError, ValueError):
        raise UserError(Path(path).name + ' is not a job file Fold here can read.')
    saved = M.read_job_file(obj)
    if not saved['ok']:
        raise UserError(Path(path).name + ': ' + saved['problems'][0])
    saved['leftOut'] = obj.get('leftOut') if isinstance(obj, dict) and isinstance(obj.get('leftOut'), list) else []
    return saved


def split_job_files(paths, job_file):
    """A saved job given among the files is used as the job file, as the app does."""
    docs = []
    for p in paths:
        if str(p).lower().endswith('.json') and not job_file:
            job_file = p
        else:
            docs.append(p)
    return docs, job_file


def prepare(paths, args, job=None, saved=None, workdir=None, need_job=True):
    """Read the files, list and order the pages and plan the job."""
    run = Job()
    if saved is None and getattr(args, 'job_file', None):
        saved = load_job_file(args.job_file)
    recipe = None
    if getattr(args, 'recipe', None):
        recipe = apply_recipe(args.recipe)
        if recipe is None:
            raise UserError('There is no recipe called "' + args.recipe + '". python -m foldhere recipes lists them.')
    job = JOB_WORDS.get(job or getattr(args, 'job', None) or '') or (recipe['job'] if recipe else None) or (saved['job'] if saved else None)
    if recipe and recipe['job'] != job:
        raise UserError('The recipe "' + args.recipe + '" is for ' + M.JOB_NAMES[recipe['job']].lower() + ', not ' + M.JOB_NAMES[job].lower() + '.')
    if not job:
        if need_job:
            raise UserError('Choose a layout with --job booklet, handout, poster or cards, or give a saved job with --job-file.')
        job = 'booklet'
    if saved:
        run.notes.extend('Job file: ' + p for p in saved['problems'])
        printing = saved['printing'] if isinstance(saved['printing'], dict) else {}
        run.printing.update({k: bool(v) for k, v in printing.items() if k in run.printing})
    for flag, key in (('manual_duplex', 'manual'), ('reverse_backs', 'reverseBacks'), ('turn_backs', 'turnBacks')):
        if getattr(args, flag, None):
            run.printing[key] = True
    for path in paths:
        if not Path(path).is_file():
            raise UserError(str(path) + ' was not found.' if not Path(path).exists() else str(path) + ' is a folder, not a file.')
        rec = read_path(path, getattr(args, 'password', None), workdir=workdir)
        run.records.append(rec)
        if not rec.rejected:
            run.good.append(rec)
    options = {'split': 'auto', 'useTrim': True, 'dropBlank': False}
    options.update(saved['pageOptions'] if saved and isinstance(saved['pageOptions'], dict) else {})
    if getattr(args, 'split', None):
        options['split'] = args.split
    if getattr(args, 'no_trim', None):
        options['useTrim'] = False
    if getattr(args, 'drop_blank', None):
        options['dropBlank'] = True
    run.options = options
    listed = M.page_list([r.model() for r in run.good], options)
    run.base_decisions = listed['decisions']
    order = turns = None
    left_out = []
    if saved:
        same = len(saved['files']) == len(run.good) and all(
            isinstance(f, dict) and f.get('name') == r.name and f.get('pages') == len(r.pages) for f, r in zip(saved['files'], run.good))
        if same:
            order, turns, left_out = saved['order'], saved['turns'], saved['leftOut']
        elif saved['order'] is not None:
            names = ', '.join(str(f.get('name')) for f in saved['files'] if isinstance(f, dict)) or 'other files'
            run.notes.append('The page order in the job file is for ' + names + ', so only its settings are used.')
    run.pages = M.arrange(listed['pages'], order, turns if isinstance(turns, dict) else {}, left_out)
    base = recipe['settings'] if recipe else (saved['settings'][job] if saved else {})
    if recipe:
        run.notes.append('Recipe: ' + recipe['name'] + '.')
    settings, ignored = settings_from_flags(args, job, base)
    if ignored:
        run.notes.append(', '.join(ignored) + (' does' if len(ignored) == 1 else ' do') + ' not apply to ' + M.JOB_NAMES[job].lower() + ', so ' +
                         ('it was' if len(ignored) == 1 else 'they were') + ' ignored.')
    if any(p['kind'] != 'blank' for p in run.pages):
        run.plan = M.plan_job(job, run.pages, settings, {'title': run.title()})
    return run


def make_outputs(run, out=None, default_dir='.', unique=False):
    """Write the print file (or its parts) and return the paths written."""
    plan = run.plan
    manual = run.printing['manual'] and plan['duplex']
    parts = M.output_parts(plan, {'manual': manual, 'reverseBacks': run.printing['reverseBacks'], 'turnBacks': run.printing['turnBacks']})
    sources = [r.source() for r in run.good]
    base = run.good[0].name
    title = run.title() + ' (' + M.JOB_NAMES[plan['job']].lower() + ')'
    made = []
    for part in parts:
        data = write_plan(plan, run.pages, sources, sides=part['sides'], turn_sides=part['turnBacks'], title=title)
        # open it again to prove it reads and has every side
        if len(pypdf.PdfReader(io.BytesIO(data)).pages) != len(part['sides']):
            raise WriteError('The print file came out with the wrong number of pages.')
        made.append((M.output_name(base, plan, '' if part['key'] == 'all' else part['key']), part['key'], data))
    return save_outputs(made, out, default_dir, unique)


def save_outputs(made, out, default_dir, unique=False):
    """Save (name, part key, bytes) triples: into a folder, as one named PDF (parts get the
    part added to the name), or together in a zip. unique keeps earlier files with the same
    name (batch and watch), adding " (2)" and so on."""
    target = Path(out) if out else Path(default_dir)
    if out and target.suffix.lower() == '.zip':
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(M.zip_store([{'name': n, 'data': d} for n, _, d in made]))
        return [target]
    if out and target.suffix.lower() == '.pdf':
        target.parent.mkdir(parents=True, exist_ok=True)
        paths = [target] if len(made) == 1 else [target.with_name(target.stem + '-' + k + '.pdf') for _, k, _ in made]
    else:
        target.mkdir(parents=True, exist_ok=True)
        paths = [target / n for n, _, _ in made]
    if unique:
        paths = [_unique(p) for p in paths]
    for path, (_, _, data) in zip(paths, made):
        path.write_bytes(data)
    return paths


# ------------------------------------------------------------------ telling the person

def say(text='', indent=0):
    print(' ' * indent + text)


def print_files(run):
    for rec in run.records:
        if rec.rejected:
            say('Could not use ' + rec.name + ': ' + rec.why.strip())
            continue
        own = M.page_list([rec.model()], run.options)['pages']
        say('Read ' + rec.name + ': ' + M.describe_pages(own) + (' (as pictures of its pages)' if rec.kind == 'raster' else ''))
        for n in rec.notes:
            say(('Problem: ' if n['bad'] else 'Note: ') + n['text'], 2)
    for d in run.base_decisions:
        say('Note: ' + d['text'], 2)
    for n in run.notes:
        say('Note: ' + n, 2)


def print_plan(run):
    plan = run.plan
    manual = run.printing['manual'] and plan['duplex']
    say()
    say(M.JOB_NAMES[plan['job']] + ': ' + plan['headline'])
    if plan['decisions']:
        say('What was decided:')
        for d in plan['decisions']:
            say('- ' + d['text'], 2)
    if plan['warnings']:
        say('Worth checking:')
        for w in plan['warnings']:
            say(LEVEL_MARK.get(w['level'], 'Note') + ': ' + w['text'], 2)
    say('In the print dialog:')
    say('Scale: actual size (100%), not "Fit to page"', 2)
    say('Paper: ' + PAPER[plan['sheet']['paper']]['label'] + ', ' + ('landscape' if plan['sheet']['landscape'] else 'portrait') + ' (or Auto)', 2)
    say('Two-sided: ' + (('off: print the fronts, then the backs' if manual else 'on, flip on the ' + plan['flip'] + ' edge') if plan['duplex'] else 'off (one side)'), 2)
    steps = (M.manual_steps(plan, run.printing) if manual else []) + [t for t in plan['steps'] if not (manual and 'both sides' in t)]
    say('Then:')
    for i, t in enumerate(steps, 1):
        say(str(i) + '. ' + t, 2)


def jsonable(v):
    """The plan with whole numbers written as JavaScript would write them (7, not 7.0)."""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v


# ------------------------------------------------------------------ the commands

def prepare_files(args, need_job=True):
    """prepare() for the FILE arguments of make, plan and check (a .json among them is the job file)."""
    paths, args.job_file = split_job_files(args.files, args.job_file)
    with tempfile.TemporaryDirectory(prefix='foldhere-') as tmp:
        return prepare(paths, args, workdir=tmp, need_job=need_job)


def make_each(paths, args):
    """--each: every file laid out on its own with the same settings, a print file each."""
    out = Path(args.output) if args.output else Path('.')
    if out.suffix.lower() == '.pdf':
        raise UserError('With --each, -o names a folder or a .zip (one print file is made for each file).')
    made_all = []
    sheets = 0
    for path in paths:
        with tempfile.TemporaryDirectory(prefix='foldhere-') as tmp:
            run = prepare([path], args, workdir=tmp)
        print_files(run)
        if not run.plan:
            continue
        say(run.plan['headline'], 2)
        plan = run.plan
        manual = run.printing['manual'] and plan['duplex']
        parts = M.output_parts(plan, {'manual': manual, 'reverseBacks': run.printing['reverseBacks'], 'turnBacks': run.printing['turnBacks']})
        sources = [r.source() for r in run.good]
        for part in parts:
            data = write_plan(plan, run.pages, sources, sides=part['sides'], turn_sides=part['turnBacks'], title=run.title())
            if len(pypdf.PdfReader(io.BytesIO(data)).pages) != len(part['sides']):
                raise WriteError('The print file came out with the wrong number of pages.')
            made_all.append((M.output_name(run.good[0].name, plan, '' if part['key'] == 'all' else part['key']), part['key'], data))
        sheets += plan['counts']['paperSheets']
    if not made_all:
        raise UserError('None of those files could be used, so there is nothing to lay out.', 1)
    saved = save_outputs(made_all, str(out) if args.output else None, '.', unique=True)
    say()
    for p in saved:
        say('Saved ' + str(p))
    say('Checked: every print file opens with all its printed sides (' + M.plural(sheets, 'sheet') + ' of paper in all).')
    return 0


def cmd_recipes(args):
    for job in M.JOBS:
        say(M.JOB_NAMES[job] + ':')
        for r in recipes_for(job):
            say(r['id'].ljust(18) + r['name'], 2)
    say()
    say('Use one with --recipe NAME, for example: python -m foldhere make tickets.pdf --recipe raffle --number-count 300')
    return 0


def cmd_make(args):
    if getattr(args, 'each', False):
        paths, args.job_file = split_job_files(args.files, args.job_file)
        if len(paths) > 1:
            return make_each(paths, args)
    run = prepare_files(args)
    print_files(run)
    if not run.plan:
        raise UserError('None of those files could be used, so there is nothing to lay out.', 1)
    saved = make_outputs(run, args.output)
    print_plan(run)
    sides = len(run.plan['sides'])
    say()
    for p in saved:
        say('Saved ' + str(p))
    say('Checked: ' + ('it opens' if len(saved) == 1 else 'they open') + ' with every printed side in place (' +
        M.plural(sides, 'printed side') + ' on ' + M.plural(run.plan['counts']['paperSheets'], 'sheet') + ' of paper).')
    return 0


def cmd_plan(args):
    run = prepare_files(args, need_job=False)
    if not run.plan:
        print_files(run)
        raise UserError('None of those files could be used, so there is nothing to plan.', 1)
    if args.json:
        print(json.dumps(jsonable(run.plan), indent=1, ensure_ascii=False))
    else:
        print_files(run)
        print_plan(run)
    return 0


def cmd_check(args):
    run = prepare_files(args, need_job=False)
    print_files(run)
    unreadable = any(r.rejected for r in run.records)
    fixes = []
    if run.plan:
        plan = run.plan
        say()
        say('Checked as ' + {'booklet': 'a booklet', 'handout': 'handouts', 'poster': 'a poster', 'cards': 'cards'}[plan['job']] + ': ' + plan['headline'])
        for w in plan['warnings']:
            say(LEVEL_MARK.get(w['level'], 'Note') + ': ' + w['text'], 2)
        if not plan['warnings']:
            say('Nothing to put right.', 2)
        fixes = [w for w in plan['warnings'] if w['level'] == 'fix']
    if unreadable:
        return 2
    return 1 if fixes else 0


def batch_files(folder, skip=None):
    kinds = ('.pdf',) + PICTURE_EXTENSIONS + OFFICE_EXTENSIONS
    found = []
    for path in sorted(Path(folder).rglob('*')):
        rel = path.relative_to(folder)
        if any(part.startswith('.') for part in rel.parts) or not path.is_file():
            continue
        if skip is not None and (path == skip or skip in path.parents):
            continue
        if path.suffix.lower() in kinds:
            found.append(path)
    return found


def lay_out_one(path, args, saved, job, out_dir, workdir):
    """Lay out one file for batch and watch; returns what the report needs."""
    result = {'name': path.name, 'path': path, 'outputs': [], 'error': None, 'headline': '', 'warnings': [], 'decisions': [], 'notes': []}
    try:
        run = prepare([path], args, job=job, saved=saved, workdir=workdir)
        rec = run.records[0]
        result['notes'] = [n['text'] for n in rec.notes] + [d['text'] for d in run.base_decisions] + run.notes
        if rec.rejected:
            result['error'] = rec.why.strip()
            return result
        if not run.plan:
            result['error'] = 'There were no pages to lay out.'
            return result
        result.update(headline=M.JOB_NAMES[run.plan['job']] + ': ' + run.plan['headline'], warnings=run.plan['warnings'], decisions=run.plan['decisions'])
        result['outputs'] = make_outputs(run, None, out_dir, unique=True)
    except (UserError, PlanError, WriteError, ReadError) as err:
        result['error'] = str(err)
    return result


def cmd_batch(args):
    folder = Path(args.folder)
    if not folder.is_dir():
        raise UserError(str(folder) + ' is not a folder.')
    out_dir = Path(args.output)
    saved = load_job_file(args.job_file) if args.job_file else None
    job = JOB_WORDS.get(args.job or '') or (saved['job'] if saved else None)
    if not job:
        raise UserError('Choose a layout with --job booklet, handout, poster or cards, or give a saved job with --job-file.')
    files = batch_files(folder, out_dir.resolve() if out_dir.resolve().is_relative_to(folder.resolve()) else None)
    if not files:
        raise UserError('No PDFs, pictures or office files were found in ' + str(folder) + '.')
    results = []
    with tempfile.TemporaryDirectory(prefix='foldhere-') as tmp:
        for path in files:
            rel_dir = path.parent.relative_to(folder)
            result = lay_out_one(path, args, saved, job, out_dir / rel_dir, tmp)
            result['rel'] = str(path.relative_to(folder))
            results.append(result)
            if result['error']:
                say('Could not lay out ' + result['rel'] + ': ' + result['error'])
            else:
                say(result['rel'] + ' -> ' + ', '.join(str(p) for p in result['outputs']) + ' (' + result['headline'] + ')')
    from .report import batch_report
    report = Path(args.report) if args.report else out_dir / 'fold-here-report.html'
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(batch_report(results, job, folder), encoding='utf-8')
    done = sum(1 for r in results if not r['error'])
    say()
    say(str(done) + ' of ' + M.plural(len(results), 'file') + ' laid out. Report: ' + str(report))
    return 0 if done == len(results) else 1


def _unique(path):
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(path.stem + ' (' + str(n) + ')' + path.suffix)
        if not candidate.exists():
            return candidate
        n += 1


def watch_once(root, args, waiting):
    done = root / 'done'
    originals = done / 'originals'
    handled = 0
    with tempfile.TemporaryDirectory(prefix='foldhere-') as tmp:
        for sub, job in WATCH_FOLDERS.items():
            folder = root / sub
            job_json = folder / 'job.json'
            saved = None
            for path in sorted(folder.iterdir()):
                if not path.is_file() or path.name.startswith('.') or path.name == 'job.json' or path.suffix.lower() in PARTIAL:
                    continue
                if waiting is not None:
                    # wait until a file has stopped growing, so a copy in progress is not read half-way
                    st = path.stat()
                    if waiting.get(path) != (st.st_size, st.st_mtime):
                        waiting[path] = (st.st_size, st.st_mtime)
                        continue
                    waiting.pop(path, None)
                if saved is None and job_json.exists():
                    try:
                        saved = load_job_file(job_json)
                    except UserError as err:
                        say(sub + '/job.json was not used: ' + str(err))
                        saved = False
                result = lay_out_one(path, args, saved or None, job, done, tmp)
                moved = _unique(originals / path.name)
                shutil.move(str(path), str(moved))
                handled += 1
                if result['error']:
                    problem = _unique(done / (path.stem + '-could-not-be-laid-out.txt'))
                    problem.write_text(path.name + ' could not be laid out.\n\n' + result['error'] + '\n', encoding='utf-8')
                    say(sub + '/' + path.name + ': could not be laid out (' + result['error'] + ')')
                else:
                    say(sub + '/' + path.name + ' -> ' + ', '.join(p.name for p in result['outputs']) + ' (' + result['headline'] + ')')
    return handled


def cmd_watch(args):
    root = Path(args.folder)
    for sub in list(WATCH_FOLDERS) + ['done', 'done/originals']:
        (root / sub).mkdir(parents=True, exist_ok=True)
    if args.once:
        handled = watch_once(root, args, None)
        say('Laid out ' + M.plural(handled, 'file') + '.' if handled else 'Nothing waiting in ' + str(root) + '.')
        return 0
    say('Watching ' + str(root) + ': drop files into booklet/, handouts/, poster/ or cards/ (a job.json saved from the app sets that folder\'s settings).')
    say('Results go to done/, originals to done/originals/. Press Ctrl+C to stop.')
    waiting = {}
    try:
        while True:
            watch_once(root, args, waiting)
            time.sleep(max(0.5, args.interval))
    except KeyboardInterrupt:
        say('Stopped watching.')
    return 0


CUPS_MEDIA = [('A4', 595.28, 841.89), ('A3', 841.89, 1190.55), ('A5', 419.53, 595.28), ('Letter', 612, 792), ('Legal', 612, 1008), ('Tabloid', 792, 1224)]
SIDES = {'short': 'two-sided-short-edge', 'long': 'two-sided-long-edge', 'none': 'one-sided'}


def media_for(w, h):
    for name, mw, mh in CUPS_MEDIA:
        if (abs(w - mw) <= 3 and abs(h - mh) <= 3) or (abs(w - mh) <= 3 and abs(h - mw) <= 3):
            return name
    return 'Custom.%dx%dmm' % (round(min(w, h) / M.PT_PER_MM), round(max(w, h) / M.PT_PER_MM))


def lp_command(pdf, printer, flip, copies, media):
    """The CUPS command that prints at actual size, on the right paper, flipping the right way."""
    return ['lp'] + (['-d', printer] if printer else []) + ['-n', str(copies), '-o', 'sides=' + SIDES[flip], '-o', 'print-scaling=none',
                                                            '-o', 'fit-to-page=false', '-o', 'media=' + media, str(pdf)]


def cmd_print(args):
    pdf = Path(args.pdf)
    if not pdf.is_file():
        raise UserError(str(pdf) + ' was not found.')
    if args.copies < 1:
        raise UserError('--copies must be 1 or more.')
    try:
        box = pypdf.PdfReader(str(pdf)).pages[0].mediabox
    except Exception:
        raise UserError(pdf.name + ' could not be opened as a PDF.', 1)
    media = media_for(float(box.width), float(box.height))
    cmd = lp_command(pdf, args.printer, args.flip, args.copies, media)
    say('Print command: ' + shlex.join(cmd))
    if args.dry_run:
        return 0
    if not shutil.which('lp'):
        edge = {'short': 'two-sided, flipping on the short edge', 'long': 'two-sided, flipping on the long edge', 'none': 'on one side only'}[args.flip]
        say('The lp print command (CUPS) is not available here, so print it by hand:')
        say('1. Open ' + pdf.name + ' in a PDF viewer and choose Print.', 2)
        say('2. Set the scale to "Actual size" (100%), not "Fit to page".', 2)
        say('3. Choose ' + media.replace('Custom.', '') + ' paper and print ' + edge + '.', 2)
        return 1
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode:
        say('The printer did not take it: ' + (done.stderr.strip() or 'lp gave no reason') + '.')
        return 1
    say(done.stdout.strip() or 'Sent to the printer.')
    return 0


def cmd_test_sheet(args):
    plan = M.test_sheet_plan(args.paper, not args.portrait, args.flip, args.long_edge_only)
    data = write_plan(plan, [], [], title='Two-sided test sheet')
    out = Path(args.output or 'test-sheet-' + args.paper + ('-portrait' if args.portrait else '-landscape') + '.pdf')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    say('Saved ' + str(out) + ': print it on both sides, flipping on the ' + args.flip + ' edge, at actual size.')
    say('If the arrows on the backs point the same way as on the fronts, that flip setting is right for your printer.', 2)
    return 0


# ------------------------------------------------------------------ putting it together

def build_parser():
    parser = argparse.ArgumentParser(prog='python -m foldhere', description='Fold here: lay out your own PDFs and photos for a home printer.')
    parser.add_argument('--version', action='version', version='Fold here ' + __version__)
    sub = parser.add_subparsers(dest='command', metavar='command')
    sub.required = True

    p = sub.add_parser('make', help='make the print file')
    p.add_argument('files', nargs='+', metavar='FILE')
    p.add_argument('--each', action='store_true', help='lay out each file on its own with the same settings (a print file each; -o names a folder or a .zip)')
    add_layout_flags(p)
    add_output_flags(p)
    p.set_defaults(func=cmd_make)

    p = sub.add_parser('plan', help='show the plan without making the print file')
    p.add_argument('files', nargs='+', metavar='FILE')
    p.add_argument('--json', action='store_true', help='print the plan as JSON')
    add_layout_flags(p)
    add_output_flags(p)
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser('check', help='say what was found, checked as a booklet unless --job says otherwise (exit 1 if something must be put right, 2 if a file cannot be read)')
    p.add_argument('files', nargs='+', metavar='FILE')
    add_layout_flags(p)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser('batch', help='lay out every file in a folder the same way, with a report')
    p.add_argument('folder', metavar='FOLDER')
    add_layout_flags(p)
    p.add_argument('-o', '--output', metavar='OUTDIR', required=True, help='folder for the print files')
    p.add_argument('--report', metavar='REPORT.html', help='where to save the report (default OUTDIR/fold-here-report.html)')
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser('watch', help='a hot folder: files dropped into booklet/, handouts/, poster/ or cards/ are laid out')
    p.add_argument('folder', metavar='FOLDER')
    p.add_argument('--interval', type=float, default=5, help='seconds between looks (default 5)')
    p.add_argument('--once', action='store_true', help='lay out what is there now, then stop')
    p.add_argument('--password', help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser('print', help='send a print file to a printer with lp, at actual size')
    p.add_argument('pdf', metavar='PDF')
    p.add_argument('--printer', help='printer name (default: the usual printer)')
    p.add_argument('--flip', choices=list(SIDES), required=True, help='two-sided flip edge, or none for one side')
    p.add_argument('--copies', type=int, default=1)
    p.add_argument('--dry-run', action='store_true', help='show the command without printing')
    p.set_defaults(func=cmd_print)

    p = sub.add_parser('recipes', help='list the recipes: starting points for jobs that come round again')
    p.set_defaults(func=cmd_recipes)

    p = sub.add_parser('test-sheet', help='a two-sheet test that shows which edge your printer flips on')
    p.add_argument('--paper', choices=PAPER_ORDER, default='A4')
    p.add_argument('--portrait', action='store_true', help='portrait sheets (default landscape)')
    p.add_argument('--flip', choices=['short', 'long'], default='short')
    p.add_argument('--long-edge-only', action='store_true', help='backs turned round, for printers that only flip on the long edge')
    p.add_argument('-o', '--output', metavar='OUT.pdf')
    p.set_defaults(func=cmd_test_sheet)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UserError as err:
        print('fold here: ' + str(err), file=sys.stderr)
        return err.code
    except (PlanError, WriteError, ReadError, ValueError) as err:
        print('fold here: ' + str(err), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception as err:  # never show a stack trace to the person printing
        if os.environ.get('FOLDHERE_DEBUG'):
            raise
        print('fold here: something went wrong (' + (str(err) or type(err).__name__) + '). Set FOLDHERE_DEBUG=1 to see the details.', file=sys.stderr)
        return 1
