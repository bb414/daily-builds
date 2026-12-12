"""Reading files from disk into a project, the way the browser app reads files
dropped on it, plus PDFs (through pdftext), setup files and saved checks."""
import copy
import datetime as _dt
import os

from . import pdftext
from .jscompat import json_parse
from .project import add_shifts, add_slips, build_project, import_file, load_project, match_job, new_job, sniff_file
from .payslips import new_slip, parse_payslip_text
from .rates import FREQ
from .shifts import make_shift

READ_EXTENSIONS = ('.txt', '.csv', '.tsv', '.ics', '.json', '.pdf')


class InputError(Exception):
    """A file named on the command line could not be used at all."""


def decode(data):
    """Bytes to text as the browser does: UTF-8 if it is valid (dropping a byte
    order mark), otherwise Windows-1252."""
    try:
        text = data.decode('utf-8')
        return text[1:] if text.startswith('\ufeff') else text
    except UnicodeDecodeError:
        return ''.join(pdftext.WIN_ANSI[b] for b in data)


def _unreadable_reason(name):
    low = name.lower()
    if low.endswith(('.xlsx', '.xls', '.ods')):
        return 'Save the spreadsheet as CSV (File, Save as, CSV) and use that instead.'
    return 'This kind of file cannot be read. Use payslip text, a PDF, a CSV or an .ics calendar.'


def gather(paths):
    """The files to read, in order: each path as given, folders read through in
    name order (subfolders included). Returns (files, problems, skipped)."""
    files, problems, skipped = [], [], []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith(('.', '__')))
                for name in sorted(names):
                    if name.startswith('.'):
                        continue
                    full = os.path.join(root, name)
                    (files if name.lower().endswith(READ_EXTENSIONS) else skipped).append(full)
        elif os.path.isfile(p):
            if p.lower().endswith(READ_EXTENSIONS):
                files.append(p)
            else:
                problems.append({'path': p, 'reason': _unreadable_reason(p)})
        else:
            problems.append({'path': p, 'reason': 'There is no file or folder with this name.'})
    return files, problems, skipped


def read_file(path):
    """One file as a list of {'name', 'path', 'text'} (a PDF with several payslips
    gives one per page), or raises InputError."""
    name = os.path.basename(path)
    try:
        if name.lower().endswith('.pdf'):
            pages = pdftext.read_pdf(path)
        else:
            with open(path, 'rb') as f:
                data = f.read()
    except OSError as e:
        raise InputError('Could not read this file (' + (e.strerror or 'error') + ').')
    except pdftext.PdfTextError as e:
        raise InputError(str(e))
    if name.lower().endswith('.pdf'):
        dated = [t for t in pages if parse_payslip_text(t)['payDate']]
        if len(pages) > 1 and len(dated) > 1:
            return [{'name': name, 'path': path, 'page': i + 1, 'text': t} for i, t in enumerate(pages) if t.strip()]
        return [{'name': name, 'path': path, 'text': '\n\n'.join(pages)}]
    return [{'name': name, 'path': path, 'text': decode(data)}]


def load_check(path):
    """A saved check (the browser app's JSON), or raises InputError."""
    try:
        with open(path, 'rb') as f:
            text = decode(f.read())
    except OSError as e:
        raise InputError('Could not read ' + path + ' (' + (e.strerror or 'error') + ').')
    lp = load_project(text)
    if lp.get('error'):
        raise InputError(path + ': ' + lp['error'])
    return lp['project']


def setup_like(text):
    """A setup file (person and jobs, as in samples/jordan-setup.json), or None."""
    try:
        data = json_parse(text)
    except ValueError:
        return None
    if isinstance(data, dict) and not isinstance(data.get('payslips'), list) and 'project' not in data \
            and (isinstance(data.get('jobs'), list) or isinstance(data.get('person'), dict)):
        return data
    return None


def load_setup(path):
    try:
        with open(path, 'rb') as f:
            text = decode(f.read())
    except OSError as e:
        raise InputError('Could not read the setup file ' + path + ' (' + (e.strerror or 'error') + ').')
    setup = setup_like(text)
    if setup is None:
        raise InputError(path + ' is not a setup file: it should hold "person" and "jobs", as in'
                         ' samples/jordan-setup.json.')
    return check_setup(setup, path)


def check_setup(setup, name):
    """Refuse a setup whose jobs have a pay frequency the model does not know."""
    for job in setup.get('jobs') or []:
        freq = job.get('freq') if isinstance(job, dict) else None
        if freq is not None and freq not in FREQ:
            raise InputError(name + ': the job "' + str(job.get('name')) + '" has "freq": "' + str(freq)
                             + '"; use one of ' + ', '.join(FREQ) + '.')
    return setup


def merge_into(base, other):
    """Add another check's jobs, payslips and shifts to base. Jobs are matched by
    name; payslips and shifts are de-duplicated as the model does it. Returns what
    was added."""
    out = {'jobs': [], 'payslips': 0, 'payslipDuplicates': 0, 'shifts': 0, 'shiftDuplicates': 0, 'byJob': {}}
    id_map, ids = {}, {j['id'] for j in base['jobs']}
    for job in other['jobs']:
        match = match_job(base['jobs'], job['name'])
        for alias in job.get('aliases') or []:
            match = match or match_job(base['jobs'], alias)
        if match:
            id_map[job['id']] = match['id']
            continue
        added = copy.deepcopy(job)
        if added['id'] in ids:
            added['id'] = new_job({'name': added['name']})['id']
        base['jobs'].append(added)
        ids.add(added['id'])
        id_map[job['id']] = added['id']
        out['jobs'].append(added['name'])
    slip_ids = {s['id'] for s in base['payslips']}
    for target in list(dict.fromkeys(id_map.values())) + [None]:
        mine = [copy.deepcopy(s) for s in other['payslips'] if id_map.get(s.get('jobId')) == target]
        if not mine:
            continue
        res = add_slips(base, mine, target)
        for s in res['added']:
            if s['id'] in slip_ids:
                s['id'] = new_slip()['id']
            slip_ids.add(s['id'])
            name = next((j['name'] for j in base['jobs'] if j['id'] == s['jobId']), '')
            out['byJob'][name] = out['byJob'].get(name, 0) + 1
        out['payslips'] += len(res['added'])
        out['payslipDuplicates'] += len(res['duplicates'])
    shift_ids = {s.get('id') for s in base['shifts']}
    for target in list(dict.fromkeys(id_map.values())) + [None]:
        mine = [copy.deepcopy(s) for s in other['shifts'] if id_map.get(s.get('jobId')) == target]
        if not mine:
            continue
        res = add_shifts(base, mine, target)
        for s in res['added']:
            if s.get('id') in shift_ids:
                s['id'] = make_shift({'date': s.get('date')})['id']
            shift_ids.add(s['id'])
        out['shifts'] += len(res['added'])
        out['shiftDuplicates'] += len(res['duplicates'])
    for k, v in (other.get('marks') or {}).items():
        base['marks'].setdefault(k, v)
    return out


def today():
    return _dt.date.today().isoformat()


def assemble(paths, setup_path=None, as_of=None):
    """Read every file and folder into one project.

    The setup (--setup, or a setup file found among the inputs) gives the person and
    jobs. A saved check among the inputs is the starting point when there is no
    setup; any further saved checks are merged in. Everything else is imported in
    order, as the browser app imports dropped files. Returns a dict with the
    project, a report for each file, the reading errors and the files skipped.
    """
    files, errors, skipped = gather(paths)
    setup = load_setup(setup_path) if setup_path else None
    setup_abs = os.path.abspath(setup_path) if setup_path else None
    reports, loaded, checks = [], [], []
    for path in files:
        if setup_abs and os.path.abspath(path) == setup_abs:
            continue
        try:
            items = read_file(path)
        except InputError as e:
            errors.append({'path': path, 'reason': str(e)})
            reports.append(_problem_report(os.path.basename(path), str(e)))
            continue
        for item in items:
            if sniff_file(item['name'], item['text']) == 'project':
                found_setup = setup_like(item['text'])
                if found_setup is not None:
                    if setup is None:
                        setup = check_setup(found_setup, item['name'])
                        reports.append({'name': item['name'], 'kind': 'setup', 'added': 0, 'problems': []})
                    else:
                        reports.append(_problem_report(item['name'], 'Another setup file: the first one was used.',
                                                       kind='setup'))
                    continue
                lp = load_project(item['text'])
                if lp.get('error'):
                    errors.append({'path': path, 'reason': lp['error']})
                    reports.append(_problem_report(item['name'], lp['error'], kind='project'))
                else:
                    checks.append((item['name'], lp['project']))
                continue
            loaded.append(item)
    if checks and setup is None:
        name, project = checks.pop(0)
        reports.append({'name': name, 'kind': 'project', 'added': len(project['payslips']), 'problems': []})
    else:
        project = build_project(setup, [])['project']
    for name, other in checks:
        res = merge_into(project, other)
        reports.append({'name': name, 'kind': 'project', 'added': res['payslips'], 'duplicates': res['payslipDuplicates'],
                        'problems': []})
    project['settings']['asOf'] = as_of or project['settings'].get('asOf') or today()
    for item in loaded:
        if not item['text'].strip():
            reports.append(_problem_report(item['name'], 'The file is empty.'))
            continue
        chosen = (setup or {}).get('columns') or {}
        rep = import_file(project, {'name': item['name'], 'text': item['text']},
                          {'asOf': project['settings']['asOf'], 'columns': chosen.get(item['name'])})
        if item.get('page'):
            rep['name'] = item['name'] + ' (page ' + str(item['page']) + ')'
        reports.append(rep)
    return {'project': project, 'reports': reports, 'errors': errors, 'skipped': skipped}


def _problem_report(name, reason, kind='unknown'):
    return {'name': name, 'kind': kind, 'added': 0, 'duplicates': 0, 'problems': [{'row': 0, 'reason': reason}]}
