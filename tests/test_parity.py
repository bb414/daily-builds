"""The Python companion must give identical results to the browser app's model.

tests/parity_dump.js runs the JavaScript model (loaded from app/index.html) on
the same files and prints a digest; this test builds the same digest with the
Python port and compares the two, field by field and then as JSON text. The
digest covers what each reader made of the files, every check line with its
working, hours, each tax year, the to-do list and messages, every CSV and
calendar file, and the saved check. Skipped when Node.js is not installed.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))

import paidright as M  # noqa: E402
from paidright.jscompat import js_json  # noqa: E402

NODE = shutil.which('node')
DUMP = os.path.join(ROOT, 'tests', 'parity_dump.js')


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def sample_files():
    files = []
    for sub in ('payslips', 'shifts'):
        folder = os.path.join(ROOT, 'samples', sub)
        for name in sorted(os.listdir(folder)):
            files.append({'name': name, 'text': read(os.path.join('samples', sub, name))})
    return files


def default_cases():
    return [
        {'name': 'sample', 'setup': json.loads(read('samples/jordan-setup.json')), 'files': sample_files(), 'raw': True},
        {'name': 'messy', 'setup': None,
         'files': [{'name': 'northgate-payslips-by-hand.csv', 'text': read('samples/messy/northgate-payslips-by-hand.csv')}]},
    ]


def _cmp_key(v):
    return '' if v is None else v


def pick(o, keys):
    return {k: o.get(k) for k in keys}


def no_ids(o, drop):
    return {k: v for k, v in o.items() if k not in drop}


def saved_with_placeholders(project):
    text = M.save_project(project)
    swaps = [(j['id'], 'J%d' % i) for i, j in enumerate(project['jobs'])]
    swaps += [(s['id'], 'S%d' % i) for i, s in enumerate(project['payslips'])]
    swaps += [(s['id'], 'H%d' % i) for i, s in enumerate(project['shifts'])]
    swaps.sort(key=lambda sw: -len(sw[0]))
    for old, new in swaps:
        text = text.replace(json.dumps(old, ensure_ascii=False), json.dumps(new))
    return text


def digest(c):
    """The Python twin of digest() in tests/parity_dump.js."""
    reports = []
    if c.get('load') is not None:
        lp = M.load_project(c['load'])
        if lp.get('error'):
            return {'name': c['name'], 'error': lp['error']}
        project = lp['project']
        for f in c.get('add') or []:
            reports.append(M.import_file(project, f, {'asOf': project['settings'].get('asOf')}))
    else:
        built = M.build_project(c.get('setup'), c.get('files') or [])
        project, reports = built['project'], built['reports']
    an = M.analyse(project)

    def job_name(i):
        j = M.job_by_id(project, i)
        return j['name'] if j else None
    slips = sorted(project['payslips'], key=lambda s: (_cmp_key(job_name(s.get('jobId'))), _cmp_key(s.get('payDate'))))
    shifts = sorted(project['shifts'], key=lambda s: (_cmp_key(job_name(s.get('jobId'))), _cmp_key(s.get('date')),
                                                      s.get('start') or 0))
    out = {
        'name': c['name'],
        'reports': [{'name': r['name'], 'kind': r['kind'], 'added': r['added'], 'duplicates': r['duplicates'],
                     'problems': r['problems'], 'warnings': r.get('warnings') or [], 'skipped': r.get('skipped'),
                     'unassigned': r.get('unassigned'), 'jobs': [j['name'] for j in r.get('jobs') or []]} for r in reports],
        'person': project['person'],
        'jobs': [no_ids(j, ['id']) for j in project['jobs']],
        'payslips': [],
        'shifts': [dict({'job': job_name(s.get('jobId'))}, **no_ids(s, ['id', 'jobId'])) for s in shifts],
        'hours': [{'job': jr['job']['name'], 'totals': jr['hours']['totals'], 'holiday': jr['hours']['holiday'],
                   'notYetPaid': [s['date'] for s in jr['hours']['notYetPaid']],
                   'outside': [s['date'] for s in jr['hours']['outside']],
                   'rows': [dict(no_ids(r, ['slipId', 'shifts']), shiftCount=len(r['shifts'])) for r in jr['hours']['rows']]}
                  for jr in an['jobs']],
        'years': [],
        'asOf': an['asOf'], 'currentYear': an['currentYear'], 'counts': an['counts'], 'headline': an['headline'],
        'unassignedShifts': an['unassignedShifts'],
        'actions': [{'who': a['who'], 'title': a['title'], 'owed': a['owed'], 'priority': a['priority'],
                     'job': job_name(a['jobId']) if a.get('jobId') else None,
                     'items': [pick(it, ['kind', 'text', 'amount', 'chosen', 'optional', 'short', 'evidence'])
                               for it in a['items']],
                     'message': a['message'], 'short': a.get('short')} for a in an['actions']],
        'eml': [M.make_eml(a['message'], 'payroll@example.invalid') for a in an['actions'] if a['message']],
        'ledgerCSV': M.ledger_csv(project, an),
        'checksCSV': M.checks_csv(project, an),
        'shiftsCSV': M.shifts_csv(project),
        'next': [{k: v for k, v in n.items() if k != 'jobId'} for n in an['next']],
        'reminders': M.reminders(project, an),
        'ics': M.make_ics(M.reminders(project, an)),
        'saved': saved_with_placeholders(project),
    }
    for s in slips:
        chk = an['slips'].get(s['id'])
        check = None
        if chk:
            check = pick(chk, ['overall', 'yearKey', 'period', 'freq', 'age', 'nmw', 'gross', 'taxable', 'code'])
            check.update({'notes': chk.get('notes') or [], 'lines': chk['lines']})
        out['payslips'].append({'job': job_name(s.get('jobId')), 'slip': no_ids(s, ['id', 'jobId']), 'check': check})
    for yk in an['years']:
        y = an['years'][yk]
        row = pick(y, ['yearKey', 'label', 'region', 'asOf', 'totals', 'other', 'allowance', 'liabilityNow',
                       'liabilityYear', 'overNow', 'overYear'])
        row['findings'] = [pick(f, ['kind', 'verdict', 'text']) for f in y['findings']]
        row['split'] = [pick(s, ['name', 'allowance', 'code', 'projTaxable']) for s in y['split']] if y['split'] else None
        row['jobs'] = [{'name': j['job']['name'], 'slips': j['slips'], 'last': j['last']['payDate'], 'totals': j['totals'],
                        'code': j['code'].get('canonical'), 'perPeriod': j['perPeriod'], 'avg': j['avg'],
                        'future': j['future'], 'nextPay': j['nextPay'], 'projTaxable': j['projTaxable'],
                        'projTax': j['projTax'], 'notes': j['notes']} for j in y['jobs']]
        out['years'].append(row)
    if c.get('raw'):
        out['savedRaw'] = M.save_project(project)
    return out


def node_digests(cases=None):
    """Run tests/parity_dump.js (on the given cases, or its own default ones)."""
    args = [NODE, DUMP]
    tmp = None
    if cases is not None:
        tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'cases': cases}, tmp)
        tmp.close()
        args.append(tmp.name)
    try:
        res = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', cwd=ROOT, timeout=120)
    finally:
        if tmp:
            os.unlink(tmp.name)
    if res.returncode != 0:
        raise AssertionError('parity_dump.js failed: ' + res.stderr)
    return json.loads(res.stdout)['cases']


SCOTTISH = """ACME CARE LTD
Payslip
Tax Code   NI Letter   Pay Date   Tax Period
S1257L   A   28/05/2026   Month 2
Basic Salary        2,500.00
PAYE Tax            278.91
National Insurance  116.16
Total Gross Pay     2,500.00
Net Pay             2,104.93
Taxable Pay To Date 5,000.00
Tax Paid To Date    557.82
"""

K_CODE = """Harbour Logistics
Pay date: 30/06/2026
Tax code: K475 M1
NI letter: A
Pay frequency: Monthly
Basic pay   12.00   1,100.00
Overtime 10 x 18.00   180.00
PAYE   370.06
NI 18.56
Pension 25.12
Net pay   866.26
"""

REFUND = """Riverside Books
Pay Date 26/06/2026
Tax Code 1257L
Tax Period Month 3
Hours worked 40 12.71 508.40
Tax refund 25.00
Employee NI 0.00
Gross pay 508.40
Net pay 533.40
"""

NO_DATE = """Corner Shop
Tax code 1257L
Basic pay 30 hours 381.30
Tax 0.00
Net pay 381.30
"""

WEEKLY_YTD = """Seaview Hotel
Payslip  Pay Statement
Pay Date: 03/04/2027   Tax Week: 52   Pay Frequency: Weekly
Tax Code: 1257L W1   NI Category: M
Description        Units    Rate     This Period   Year to Date
Basic Hours        30.00    12.71    381.30        14,500.00
Holiday Pay                          46.02         1,200.00
PAYE Tax                             30.20         1,080.00
National Insurance                   14.83         700.00
Student Loan Plan 2                  0.00          0.00
Staff Uniform                        15.00
Total Gross Pay                      427.32        15,700.00
Net Pay                              367.29
"""

LONG_CSV = """Employer,Pay date,Tax code,Element,Hours,Rate,Amount
Seaview Hotel,2026-05-08,1257L,Basic pay,20,12.71,254.20
Seaview Hotel,2026-05-08,1257L,Overtime,4,19.07,76.28
Seaview Hotel,2026-05-08,1257L,PAYE tax,,,66.00
Seaview Hotel,2026-05-08,1257L,Employee NI,,,6.95
Seaview Hotel,2026-05-08,1257L,Net pay,,,257.53
Seaview Hotel,2026-05-08,1257L,Mystery thing,,,-10.00
Seaview Hotel,2026-05-15,1257L,Basic pay,18,12.71,228.78
Seaview Hotel,2026-05-15,1257L,Tax refund,,,12.00
Seaview Hotel,2026-05-15,1257L,Gross pay YTD,,,1000.00
Seaview Hotel,2026-05-15,1257L,Net pay,,,240.78
Seaview Hotel,2026-05-15,1257L,Staff meals,,,4.50
"""

ROTA = """Fri 20 Nov 18:00-00:30 (30 min break) Seaview Hotel
Sat 21 Nov 6pm - 1am, 30 min break
Sun 22 Nov 12:00-18:00 break 30
Mon 23 Nov late shift
14/11/2026 9am to 5pm
"""

ICS_UTC = """BEGIN:VCALENDAR\r
VERSION:2.0\r
BEGIN:VEVENT\r
DTSTART:20260715T160000Z\r
DTEND:20260715T220000Z\r
SUMMARY:Shift at Seaview Hotel\r
DESCRIPTION:30 min unpaid break\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART:20261201T090000Z\r
DTEND:20261201T170000Z\r
SUMMARY:Work: Seaview\r
 Hotel\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART:20261202T090000Z\r
DTEND;VALUE=DATE:20261203\r
SUMMARY:Rota shift\r
STATUS:CANCELLED\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20261204\r
SUMMARY:Shift all day\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART:20261205T230000Z\r
DTEND:20261206T070000Z\r
SUMMARY:Night shift\r
LOCATION:Seaview Hotel\r
END:VEVENT\r
END:VCALENDAR\r
"""


MANY_YEARS_CSV = """Employer,Pay date,Period,Tax code,NI letter,Hours,Rate,Basic pay,Overtime,Holiday pay,Salary sacrifice,Gross pay,Tax,NI,Student loan,Postgraduate loan,Pension,Other deductions,Other deduction description,Expenses,Net pay
Old Mill Bakery,15/05/2024,Week 6,1100L,M,60,6.40,384.00,20.00,46.35,15.36,435.00,0.00,0.00,0.00,0.00,,5.00,Uniform,12.00,442.00
Old Mill Bakery,29/05/2024,Week 8,1100L,M,64,6.40,409.60,,49.44,16.38,442.66,0.00,0.00,,,,,,,442.66
Kestrel Garage,26/02/2026,Week 47,D0,A,,,1400.00,,,,1400.00,560.00,28.16,10.00,,,,,,801.84
Kestrel Garage,26/03/2026,Week 51,D0,A,,,1400.00,,,,1400.00,560.00,28.16,,,,,,,811.84
City Library,30/04/2026,Month 1,NT,A,,,500.00,,,,500.00,0.00,0.00,,,,,,,500.00
City Library,29/05/2026,Month 2,NT,A,,,500.00,,,,500.00,12.00,0.00,,,,,,,488.00
City Library,28/04/2023,Month 1,NT,A,,,500.00,,,,500.00,0.00,0.00,,,,,,,500.00
Old Mill Bakery,05/04/2027,Week 53,1100L,M,30,8.00,240.00,,28.97,9.60,259.37,0.00,0.00,,,,,,,259.37
Old Mill Bakery,20/11/2026,Week 33,1100L,M,40,8.00,320.00,24.00,38.62,12.80,369.82,0.00,0.00,,3.00,,4.50,Breakage,,362.32
"""

MILL_SHIFTS = """Date,Clock in,Clock out,Break (hrs),Location
09/11/2026,09:00,17:30,0.5,Old Mill Bakery
10/11/2026,2026-11-10 08:00,2026-11-10 16:00,0.5,Old Mill Bakery
12/11/2026,07:30am,4pm,0.5,Old Mill Bakery
14/11/2026,10:00,18:00,0.5,Old Mill Bakery
15/11/2026,10:00,18:00,0.5,Old Mill Bakery
17/11/2026,10:00,18:00,0.5,Old Mill Bakery
Total,,,,
"""


def edge_cases():
    """Unusual inputs, each fed to both models."""
    many = {'person': {'name': 'Priya Example', 'dob': '2009-08-01', 'loanPlan': 'plan4', 'pgl': True,
                       'otherIncome': 150000, 'allowance': 12570},
            'jobs': [{'id': 'mill', 'name': 'Old Mill Bakery', 'freq': 'fortnightly', 'code': '1100L', 'payLag': 3,
                      'apprentice': 'first-year', 'holiday': 'rolled-up', 'rate': 800,
                      'pension': {'status': 'enrolled', 'basis': 'full', 'eePct': 4, 'method': 'sacrifice'},
                      'deductionKinds': {'uniform': 'personal'}},
                     {'id': 'garage', 'name': 'Kestrel Garage', 'freq': 'fourweekly', 'code': 'D0', 'stopped': True},
                     {'id': 'lib', 'name': 'City Library', 'freq': 'monthly', 'code': 'NT', 'monthBasis': 'previous',
                      'expectedPay': 50000, 'left': '2027-01-31'}],
            'settings': {'asOf': '2026-12-12', 'exclude': {'mill:holiday:': True}, 'include': {'lib:optin:': True}}}
    studying = {'person': {'name': 'Sam Example', 'dob': '2008-09-01', 'region': 'S', 'studying': True,
                           'loanPlan': 'plan1',
                           'earlier': [{'yearKey': '2026-27', 'name': 'Summer cafe (P45)', 'pay': 180000, 'tax': 6400}]},
                'jobs': [{'id': 'care', 'name': 'Acme Care Ltd', 'freq': 'monthly', 'code': 'S1257L',
                          'pension': {'status': 'enrolled', 'basis': 'qualifying', 'eePct': 5, 'method': 'ras'}},
                         {'id': 'hotel', 'name': 'Seaview Hotel', 'freq': 'weekly', 'code': '1257L', 'holiday': 'rolled-up',
                          'rate': 1300, 'deductionKinds': {'staff uniform': 'work'}}],
                'settings': {'asOf': '2026-12-12'}}
    return [
        {'name': 'empty file', 'setup': None, 'files': [{'name': 'empty.txt', 'text': ''}]},
        {'name': 'header only', 'setup': None, 'files': [{'name': 'payslips.csv', 'text': 'Pay date,Gross,Tax,NI,Net pay\r\n'}]},
        {'name': 'no pay date', 'setup': None, 'files': [{'name': 'corner.txt', 'text': NO_DATE}]},
        {'name': 'scottish', 'setup': {'person': {'region': 'S'}}, 'files': [{'name': 'acme.txt', 'text': SCOTTISH}]},
        {'name': 'k code', 'setup': None, 'files': [{'name': 'harbour.txt', 'text': K_CODE}]},
        {'name': 'refund', 'setup': None, 'files': [{'name': 'riverside.txt', 'text': REFUND}]},
        {'name': 'mixed', 'setup': studying,
         'files': [{'name': 'acme.txt', 'text': SCOTTISH}, {'name': 'seaview-week52.txt', 'text': WEEKLY_YTD},
                   {'name': 'seaview-lines.csv', 'text': LONG_CSV}, {'name': 'rota.txt', 'text': ROTA},
                   {'name': 'calendar.ics', 'text': ICS_UTC}, {'name': 'harbour.txt', 'text': K_CODE},
                   {'name': 'riverside.txt', 'text': REFUND}, {'name': 'notes.json', 'text': '{"hello": 1}'},
                   {'name': 'odd.csv', 'text': 'Colour,Size\r\nred,9\r\n'},
                   {'name': 'kept.csv', 'text': 'When,Paid,Kept\r\n28/11/2026,120.00,96.00\r\n'}]},
        {'name': 'many years', 'setup': many,
         'files': [{'name': 'history.csv', 'text': MANY_YEARS_CSV}, {'name': 'mill-clock.csv', 'text': MILL_SHIFTS}]},
        {'name': 'templates', 'setup': None,
         'files': [{'name': n, 'text': read('samples/templates/' + n)} for n in sorted(os.listdir(os.path.join(ROOT, 'samples', 'templates')))]},
    ]


def first_difference(a, b, where='digest'):
    """Where two digests first differ, as a readable path."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a.keys()) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                return where + '.' + str(k) + ' is missing on one side'
            d = first_difference(a[k], b[k], where + '.' + str(k))
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_difference(x, y, '%s[%d]' % (where, i))
            if d:
                return d
        return None if len(a) == len(b) else '%s has %d items in JavaScript, %d in Python' % (where, len(a), len(b))
    if a != b or type(a) is bool and type(b) is not bool:
        return '%s: JavaScript %r, Python %r' % (where, a, b)
    return None


@unittest.skipIf(NODE is None, 'Node.js is not installed, so the JavaScript model cannot be run')
class ParityTest(unittest.TestCase):
    maxDiff = None

    def assertSameDigest(self, js, py):
        self.assertIsNone(first_difference(js, py))
        # The same JSON text as well: keys in the same order, numbers printed the same way.
        self.assertEqual(js_json(js), js_json(py))

    def test_sample_and_messy_spreadsheet(self):
        js_cases = node_digests()
        py_cases = [digest(c) for c in default_cases()]
        self.assertEqual([c['name'] for c in js_cases], ['sample', 'messy'])
        for js, py in zip(js_cases, py_cases):
            with self.subTest(case=js['name']):
                raw_js, raw_py = js.pop('savedRaw', None), py.pop('savedRaw', None)
                self.assertEqual(raw_js is None, raw_py is None)
                self.assertSameDigest(js, py)
        # The sample really does exercise the interesting paths.
        sample = py_cases[0]
        self.assertEqual(len(sample['payslips']), 22)
        self.assertTrue(any(a['who'] == 'hmrc' for a in sample['actions']))
        self.assertTrue(any(r['verdict'] == 'differs' for h in sample['hours'] for r in h['rows']))

    def test_edge_cases(self):
        cases = edge_cases()
        for js, py in zip(node_digests(cases), [digest(c) for c in cases]):
            with self.subTest(case=js['name']):
                self.assertSameDigest(js, py)

    def test_check_saved_by_the_browser_opens_in_python(self):
        js = node_digests()[0]
        case = {'name': 'reopened', 'load': js['savedRaw']}
        py = digest(case)
        again = node_digests([case])[0]
        self.assertSameDigest(again, py)
        self.assertEqual(py['saved'], js['saved'])

    def test_check_saved_by_python_opens_in_the_browser(self):
        py_sample = digest(default_cases()[0])
        extra = [{'name': 'calendar.ics', 'text': ICS_UTC}, {'name': 'harbour.txt', 'text': K_CODE}]
        case = {'name': 'python saved', 'load': py_sample['savedRaw'], 'add': extra}
        js = node_digests([case])[0]
        py = digest(case)
        self.assertSameDigest(js, py)
        self.assertEqual(js['reports'][1]['added'], 1)


if __name__ == '__main__':
    unittest.main()
