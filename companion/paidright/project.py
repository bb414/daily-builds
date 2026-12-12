"""A project: the person, their jobs, payslips and shifts. Reading files into it,
and saving and loading it as the same JSON the browser app uses."""
import random

from .csvio import NL_SPLIT, find_header, parse_csv
from .dates import add_days, days_between, nice_date
from .jscompat import S, jor, js_join, js_json, js_string, js_trim, jsre, json_parse, test, truthy
from .money import clean, lc
from .payslips import COLS, find_labels, finish_slip, header_key, import_payslip_csv, item_amount, new_slip, \
    parse_payslip_text, slip_gross
from .shifts import SHIFT_COLS, bump_shift_seq, import_shifts_csv, parse_ics, parse_rota_text
from .rates import FREQ
from .taxcode import parse_tax_code

_COMPANY_WORDS = jsre(r'\b(ltd|limited|plc|llp|the|t\/a|trading as)\b')
_NOT_ALNUM = jsre(r'[^a-z0-9 ]')
_WS_RUN = jsre(r'\s+')


def norm_name(s):
    return js_trim(_WS_RUN.sub(' ', _NOT_ALNUM.sub(' ', _COMPANY_WORDS.sub('', lc(s)))))


_DIGITS = jsre(r'\d+')


def name_score(a, b):
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return 0
    if a == b:
        return 1
    if ' '.join(_DIGITS.findall(a)) != ' '.join(_DIGITS.findall(b)):
        return 0
    if b in a or a in b:
        return 0.9
    wa, wb = a.split(' '), b.split(' ')
    common = len([w for w in wa if len(w) > 2 and w in wb])
    return common / max(len(wa), len(wb))


def match_job(jobs, name):
    best, bs = None, 0
    for j in jobs or []:
        alias_best = 0
        for a in j.get('aliases') or []:
            alias_best = max(alias_best, name_score(a, name))
        sc = max(name_score(j.get('name'), name), alias_best)
        if sc > bs:
            bs, best = sc, j
    return best if bs >= 0.5 else None


_job_seq = 0
_RANDOM = random.Random()


def new_job(o=None):
    global _job_seq
    _job_seq += 1
    o = o or {}
    suffix = ''.join(_RANDOM.choice('0123456789abcdefghijklmnopqrstuvwxyz') for _ in range(4))
    freq = o.get('freq') if o.get('freq') in FREQ else 'monthly'
    return {
        'id': o.get('id') or 'j' + S(_job_seq) + '-' + suffix, 'name': o.get('name') or 'Job ' + S(_job_seq),
        'aliases': jor(o.get('aliases'), []),
        'freq': freq, 'code': o.get('code') or '1257L', 'niLetter': o.get('niLetter') or 'A',
        'plan': o.get('plan') or 'none', 'pgl': truthy(o.get('pgl')),
        'pension': jor(o.get('pension'), {'status': 'none', 'basis': 'qualifying', 'eePct': 5, 'method': 'net'}),
        'rate': o.get('rate'), 'apprentice': o.get('apprentice') or False, 'holiday': o.get('holiday') or 'unknown',
        'payLag': (0 if freq == 'monthly' else 5) if o.get('payLag') is None else o['payLag'],
        'monthBasis': o.get('monthBasis') or 'calendar',
        'started': o.get('started') or None, 'left': o.get('left') or None, 'leaveYearStart': o.get('leaveYearStart') or '01-01', 'expectedPay': o.get('expectedPay'),
        'stopped': truthy(o.get('stopped')), 'deductionKinds': jor(o.get('deductionKinds'), {}),
    }


def guess_freq(slips):
    words = [s['freq'] for s in slips if s.get('freq')]
    if words:
        return words[0]
    dates = sorted(s['payDate'] for s in slips if s.get('payDate'))
    if len(dates) >= 2:
        gaps = sorted(days_between(dates[i - 1], dates[i]) for i in range(1, len(dates)))
        g = gaps[len(gaps) // 2]
        if g <= 8:
            return 'weekly'
        if g <= 16:
            return 'fortnightly'
        if g <= 28 and all(x % 7 == 0 for x in gaps):
            return 'fourweekly'
        return 'monthly'
    if any(s.get('periodWord') == 'week' for s in slips):
        return 'weekly'
    return 'monthly'


def assign_slips(project, slips, job_id=None):
    """Put payslips into jobs, creating jobs from employer names where needed."""
    created = []
    for s in slips:
        if job_id:
            s['jobId'] = job_id
            continue
        j = match_job(project['jobs'], s['employer']) if s.get('employer') else None
        if not j and not s.get('employer') and len(project['jobs']) == 1:
            j = project['jobs'][0]
        if not j:
            j = new_job({'name': s.get('employer') or 'Job ' + S(len(project['jobs']) + 1)})
            project['jobs'].append(j)
            created.append(j)
        s['jobId'] = j['id']
    for j in created:
        mine = sorted([s for s in slips if s['jobId'] == j['id']], key=lambda s: s.get('payDate') or '')
        j['freq'] = guess_freq(mine)
        j['payLag'] = 0 if j['freq'] == 'monthly' else 5
        last = mine[-1] if mine else None
        with_code = [s for s in mine if s.get('code') and parse_tax_code(s['code'])['valid']]
        j['code'] = parse_tax_code(with_code[-1]['code'])['canonical'] if with_code else ''
        ends = [s for s in mine if s.get('periodEnd') and s.get('payDate')]
        if ends:
            e0 = ends[-1]
            if j['freq'] == 'monthly':
                d_end = int(e0['periodEnd'][8:10])
                if add_days(e0['periodEnd'], 1)[8:10] != '01':
                    j['monthBasis'] = 'cutoff:' + S(d_end)
            else:
                j['payLag'] = max(0, days_between(e0['periodEnd'], e0['payDate']))
        if last and last.get('niLetter'):
            j['niLetter'] = last['niLetter']
        basic = []
        for s in mine:
            b = next((i for i in s['items'] if i.get('type') == 'basic' and truthy(i.get('rate'))), None)
            if b and truthy(b['rate']):
                basic.append(b['rate'])
        if basic:
            j['rate'] = basic[-1]
        if any(truthy(item_amount(s, 'pension')) for s in mine):
            j['pension'] = {'status': 'enrolled', 'basis': 'qualifying', 'eePct': 5, 'method': 'net'}
        if any(truthy(item_amount(s, 'sl')) for s in mine):
            j['plan'] = 'plan2'
        if mine:
            j['started'] = mine[0]['payDate']
    project['payslips'] = project['payslips'] + slips
    return created


def slip_key(s):
    return js_join([s.get('jobId'), s.get('payDate'), slip_gross(s), s['totals'].get('net'), item_amount(s, 'tax')], '|')


def add_slips(project, slips, job_id=None):
    """Add payslips to a project: put each in a job, skip exact duplicates."""
    fresh, dups = [], []
    before = list(project['payslips'])
    project['payslips'] = []
    created = assign_slips(project, slips, job_id)
    seen = {}
    for s in before:
        seen[slip_key(s)] = s
    for s in project['payslips']:
        k = slip_key(s)
        if k in seen:
            dups.append({'slip': s, 'of': seen[k]})
        else:
            seen[k] = s
            fresh.append(s)
    project['payslips'] = before + fresh
    for j in created:
        if not any(s['jobId'] == j['id'] for s in project['payslips']):
            project['jobs'] = [x for x in project['jobs'] if x is not j]
    touched = {s['jobId'] for s in fresh}
    for j in project['jobs']:
        if j['id'] not in touched or any(j is c for c in created):
            continue
        coded = sorted([s for s in project['payslips'] if s.get('jobId') == j['id'] and s.get('payDate') and s.get('code')
                        and parse_tax_code(s['code'])['valid']], key=lambda s: s['payDate'])
        if coded:
            j['code'] = parse_tax_code(coded[-1]['code'])['canonical']
    return {'added': fresh, 'duplicates': dups, 'createdJobs': created}


def assign_shifts(project, shifts, job_id=None):
    """Assign shifts to jobs by employer name, or to the only job."""
    for s in shifts:
        if job_id:
            s['jobId'] = job_id
            continue
        j = match_job(project['jobs'], s['employer']) if s.get('employer') else None
        if not j and len(project['jobs']) == 1:
            j = project['jobs'][0]
        s['jobId'] = j['id'] if j else None
    project['shifts'] = project['shifts'] + shifts
    return len([s for s in shifts if not s.get('jobId')])


def _shift_key(s):
    return js_join([s.get('jobId'), s.get('date'), s.get('start'), s.get('end'), s.get('hours')], '|')


def add_shifts(project, shifts, job_id=None):
    before = list(project['shifts'])
    project['shifts'] = []
    unassigned = assign_shifts(project, shifts, job_id)
    seen, fresh, dups = set(), [], []
    for s in before:
        seen.add(_shift_key(s))
    for s in project['shifts']:
        k = _shift_key(s)
        if k in seen:
            dups.append(s)
        else:
            seen.add(k)
            fresh.append(s)
    project['shifts'] = before + fresh
    return {'added': fresh, 'duplicates': dups, 'unassigned': unassigned}


_EXTENSION = jsre(r'\.[a-z0-9]+$', 'i')
_SEPARATORS = jsre(r'[_\-.]+')
_FILE_WORDS = jsre(r'\b(payslips?|pay\s*slips?|export(ed)?|history|timesheets?|rota|shifts?|calendar|my|by|hand'
                   r'|download|report|\d{1,4})\b', 'gi')
_WORD_START = jsre(r'\b[a-z]')


def name_from_file(name):
    """A readable employer guess from a file name: 'northgate-payslips-export.csv' -> 'Northgate'."""
    base = _SEPARATORS.sub(' ', _EXTENSION.sub('', js_string(name) if name else '', count=1))
    base = js_trim(_WS_RUN.sub(' ', _FILE_WORDS.sub(' ', base)))
    return _WORD_START.sub(lambda m: m.group(0).upper(), base) if base else None


_ICS_NAME = jsre(r'\.ics$')
_VCALENDAR = jsre(r'BEGIN:VCALENDAR')
_JSON_NAME = jsre(r'\.json$')
_JSON_START = jsre(r'^\s*\{')
_TABLE_NAME = jsre(r'\.(csv|tsv)$')
_TXT_NAME = jsre(r'\.txt$')
_DELIMS = jsre(r'[,;\t]')
_PAY_KEYS = jsre(r'^(gross|tax|ni|net|taxable|pension|sl|basic|code)$')
_SHIFT_KEYS = jsre(r'^(start|end|breakMins|breakHours)$')
_ROTA_LIKE = jsre(r'\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?\s*(?:-|–|to)\s*\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?', 'i')
_BOM = jsre('^\ufeff')


def sniff_file(name, text):
    """What kind of file is this? 'calendar', 'project', 'shifts', 'payslips',
    'unknown-table', 'rota' or 'payslip-text'."""
    n = lc(name)
    t = _BOM.sub('', js_string(text) if text else '', count=1)
    if test(_ICS_NAME, n) or test(_VCALENDAR, t):
        return 'calendar'
    if test(_JSON_NAME, n) or test(_JSON_START, t):
        return 'project'

    def any_key(c):
        return bool(header_key(c, COLS)) or bool(header_key(c, SHIFT_COLS))
    first_line = NL_SPLIT.split(t)[0]
    if test(_TABLE_NAME, n) or (test(_TXT_NAME, n) and test(_DELIMS, first_line) and len(parse_csv(t)['rows']) > 2
                                and find_header(parse_csv(t)['rows'], any_key, 3) >= 0):
        rows = parse_csv(t)['rows']
        hp = find_header(rows, lambda c: bool(header_key(c, COLS)), 2)
        hs = find_header(rows, lambda c: bool(header_key(c, SHIFT_COLS)), 2)
        score_p = 0 if hp < 0 else len([c for c in rows[hp] if test(_PAY_KEYS, header_key(c, COLS) or '')])
        score_s = 0 if hs < 0 else len([c for c in rows[hs] if test(_SHIFT_KEYS, header_key(c, SHIFT_COLS) or '')])
        if score_s >= 2 and score_s >= score_p:
            return 'shifts'
        if score_p >= 1:
            return 'payslips'
        if score_s >= 1:
            return 'shifts'
        return 'unknown-table'
    lines = [l for l in NL_SPLIT.split(t) if clean(l)]
    rota_like = len([l for l in lines if test(_ROTA_LIKE, l)])
    label_lines = len([l for l in lines if find_labels(l)])
    if rota_like >= 1 and rota_like >= label_lines and (rota_like >= 2 or label_lines == 0):
        return 'rota'
    return 'payslip-text'


def import_file(project, file, opts=None):
    """Read one file ({'name', 'text'}) into the project. Returns a report of what happened."""
    opts = opts or {}
    kind = opts.get('kind') or sniff_file(file['name'], file['text'])
    rep = {'name': file['name'], 'kind': kind, 'added': 0, 'duplicates': 0, 'problems': [], 'jobs': [], 'warnings': []}
    guess = name_from_file(file['name'])
    job_id = opts.get('jobId') or None
    if kind == 'payslip-text':
        slip = parse_payslip_text(file['text'], file['name'])
        if not slip['employer'] and guess:
            slip['employer'] = guess
        r1 = add_slips(project, [slip], job_id)
        rep['added'], rep['duplicates'], rep['jobs'] = len(r1['added']), len(r1['duplicates']), r1['createdJobs']
        rep['warnings'] = list(slip['warnings'])
        rep['slips'] = r1['added']
        if r1['duplicates']:
            rep['problems'].append({'row': 0, 'reason': 'Already loaded (same job, pay date and amounts): skipped.'})
    elif kind in ('payslips', 'unknown-table'):
        if kind == 'unknown-table':
            kind = rep['kind'] = 'payslips'
        res = import_payslip_csv(file['text'], name=file['name'], employer=opts.get('employer') or None,
                                 columns=opts.get('columns'), fallback=guess)
        rep['needsMapping'] = bool(res.get('needsMapping'))
        rep['headerRow'] = res.get('headerRow')
        rep['unused'] = res.get('unused') or []
        r2 = add_slips(project, res['slips'], job_id)
        rep['added'], rep['duplicates'], rep['jobs'] = len(r2['added']), len(r2['duplicates']), r2['createdJobs']
        rep['problems'] = list(res['problems'])
        rep['columns'] = res['columns']
        rep['slips'] = r2['added']
        for d in r2['duplicates']:
            src = d['slip'].get('source') or {}
            rep['problems'].append({'row': src.get('row') or 0,
                                    'reason': 'Duplicate of the payslip paid on ' + nice_date(d['slip']['payDate'])
                                    + ': skipped.'})
    elif kind in ('shifts', 'calendar', 'rota'):
        if kind == 'shifts':
            sr = import_shifts_csv(file['text'], name=file['name'], employer=opts.get('employer') or None,
                                   columns=opts.get('columns'))
        elif kind == 'calendar':
            sr = parse_ics(file['text'], name=file['name'], keywords=opts.get('keywords') or [])
        else:
            sr = parse_rota_text(file['text'], as_of=opts.get('asOf'), employer=opts.get('employer') or None)
        if not job_id and guess and any(not s.get('employer') for s in sr['shifts']):
            for s in sr['shifts']:
                if not s.get('employer'):
                    s['employer'] = guess
        r3 = add_shifts(project, sr['shifts'], job_id)
        rep['added'], rep['duplicates'] = len(r3['added']), len(r3['duplicates'])
        rep['problems'] = list(sr['problems'])
        rep['unassigned'] = r3['unassigned']
        rep['skipped'] = sr.get('skipped') or 0
        if sr.get('columns') is not None:
            rep['columns'] = sr['columns']
            rep['needsMapping'] = bool(sr.get('needsMapping'))
            rep['headerRow'] = sr.get('headerRow')
        if r3['duplicates']:
            count = len(r3['duplicates'])
            rep['problems'].append({'row': 0, 'reason': S(count) + ' shift' + (' was' if count == 1 else 's were')
                                    + ' already loaded: skipped.'})
    elif kind == 'project':
        lp = load_project(file['text'])
        if lp.get('error'):
            rep['problems'].append({'row': 0, 'reason': lp['error']})
        else:
            rep['project'] = lp['project']
    else:
        rep['problems'].append({'row': 0, 'reason': 'This file does not look like payslips, shifts or a calendar. Paid right'
                                ' reads payslip text, CSV or TSV tables, .ics calendars and saved projects.'})
    return rep


def empty_project():
    return {'version': 1, 'kind': 'paid-right',
            'person': {'name': '', 'dob': None, 'region': 'rUK', 'studying': False, 'loanPlan': 'none', 'otherIncome': 0,
                       'allowance': None, 'earlier': []},
            'jobs': [], 'payslips': [], 'shifts': [], 'settings': {'asOf': None}, 'marks': {}}


def build_project(setup, files):
    """Build a project from a setup (person and jobs) and a list of files."""
    p = empty_project()
    if setup is not None:
        p['person'].update(setup.get('person') or {})
        p['jobs'] = [new_job(j) for j in (setup.get('jobs') or [])]
        p['settings'].update(setup.get('settings') or {})
    chosen = (setup or {}).get('columns') or {}
    reports = [import_file(p, f, {'asOf': p['settings'].get('asOf'), 'columns': chosen.get(f['name'])}) for f in files]
    return {'project': p, 'reports': reports}


def latest_date(project):
    d = None
    for s in project['payslips']:
        if s.get('payDate') and (not d or s['payDate'] > d):
            d = s['payDate']
    for s in project['shifts']:
        if s.get('date') and (not d or s['date'] > d):
            d = s['date']
    return d


def job_by_id(project, job_id):
    for j in project['jobs']:
        if j['id'] == job_id:
            return j
    return None


def save_project(project):
    """Saved projects are plain JSON, laid out exactly as the browser app writes them."""
    settings = project.get('settings')
    saved_at = (settings.get('asOf') if settings else None) or None
    return js_json({'kind': 'paid-right', 'version': 1, 'savedAt': saved_at, 'project': project}, 1)


def load_project(text):
    try:
        data = json_parse(_BOM.sub('', js_string(text), count=1))
    except ValueError:
        return {'error': 'This file is not a Paid right project (it is not valid JSON).'}
    p = data['project'] if isinstance(data, dict) and truthy(data.get('project')) else data
    if isinstance(p, dict) and isinstance(p.get('jobs'), list) and not truthy(p.get('payslips')):
        p = dict(p, payslips=[], shifts=p['shifts'] if truthy(p.get('shifts')) else [])
    if not isinstance(p, dict) or not isinstance(p.get('jobs'), list) or not isinstance(p.get('payslips'), list):
        return {'error': 'This file is not a Paid right project (no jobs or payslips in it).'}
    base = empty_project()
    if isinstance(p.get('person'), dict):
        base['person'].update(p['person'])
    jobs = []
    for j in p['jobs']:
        nj = new_job({'name': j.get('name')})
        nj.update(j)
        jobs.append(nj)
    base['jobs'] = jobs
    slips = []
    for s in p['payslips']:
        n = new_slip()
        n.update(s)
        n['totals'] = {'gross': None, 'deductions': None, 'net': None, 'taxable': None, 'niable': None}
        n['totals'].update(s.get('totals') or {})
        n['ytd'] = jor(s.get('ytd'), {})
        n['items'] = jor(s.get('items'), [])
        n['read'] = jor(s.get('read'), [])
        n['warnings'] = jor(s.get('warnings'), [])
        slips.append(finish_slip(n))
    base['payslips'] = slips
    base['shifts'] = list(p.get('shifts') or [])
    bump_shift_seq(s.get('id') for s in base['shifts'] if isinstance(s, dict))
    if isinstance(p.get('settings'), dict):
        base['settings'].update(p['settings'])
    base['marks'] = jor(p.get('marks'), {})
    return {'project': base}
