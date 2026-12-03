"""Checks the Python port against the browser app's own model.

Each job (some files, settings and choices) runs through `node tools/dump.js`, which
loads the model from the built app/index.html, and through order_day.dump.dump. The
two results must be equal: every decision, every sentence and every exported file.
A second test feeds the parsing and formatting helpers a long list of awkward inputs
and compares them one by one.

Run from the repository root:

    python3 -m unittest discover -s companion/tests -v
"""

import json
import os
import random
import shutil
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
for _p in (ROOT, COMPANION):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from order_day import model as M  # noqa: E402
from order_day.dump import dump  # noqa: E402

NODE = shutil.which('node')
APP = os.path.join(ROOT, 'app', 'index.html')
HAVE_NODE = bool(NODE) and os.path.exists(APP)


# ----- the jobs ---------------------------------------------------------------

def read_text(path):
    """A file's text as the app gets it: UTF-8, line endings untouched, bad bytes replaced."""
    with open(path, 'rb') as fh:
        return fh.read().decode('utf-8', errors='replace')


def data_files(folder, names=None):
    names = names if names is not None else sorted(os.listdir(os.path.join(ROOT, 'data', folder)))
    return [{'name': n, 'text': read_text(os.path.join(ROOT, 'data', folder, n))} for n in names]


MANIFEST = json.loads(read_text(os.path.join(ROOT, 'data', 'sample', 'manifest.json')))
PLAN_DATE = MANIFEST['planDate']
SAMPLE = data_files('sample', MANIFEST['files'])
MESSY = data_files('messy')
TEMPLATES = data_files('templates')
PASTED = next(f for f in MESSY if f['name'] == 'stock-count-pasted-from-phone.txt')
# an item in the pasted stock count that is not on the product list
UNMATCHED_KEY = 'name:' + M.norm_name('mystery jar of buttons')


def sample_job(settings=None, choices=None, files=None, file_options=None, today=PLAN_DATE):
    s = {'planDate': PLAN_DATE}
    s.update(settings or {})
    job = {'files': SAMPLE if files is None else files, 'settings': s, 'today': today}
    if choices:
        job['choices'] = choices
    if file_options:
        job['fileOptions'] = file_options
    return job


def without(*names):
    return [f for f in SAMPLE if f['name'] not in names]


def only(*names):
    return [f for f in SAMPLE if f['name'] in names]


ONE_AT_A_TIME = [
    ('serviceLevel', 0.9), ('roundUpShare', 0.5), ('moves', False), ('budgetP', 150000), ('topUp', False),
    ('sellByMargin', 1), ('recency', 'quick'), ('historyWeeks', 4), ('vanDays', 'Mon-Sat'),
    ('categoryService', {'Fresh': 0.85}), ('detectStockouts', False), ('minMove', 6), ('currency', 'S$'),
    ('signature', 'Sam\nSweet shop'),
    ('extraAdjustments', [{'from': '2026-12-05', 'to': '2026-12-06', 'shop': 'Station', 'target': 'Fudge',
                           'change': '+50%', 'label': 'Fair'}]),
    ('overrides', {'Tollgate Fudge Kitchen|High Street|TF-SC150': 6, 'Fernhill Wholesale|*|FW-MC100': 2}),
]

PARTY = {'name': 'party-orders.csv', 'text': 'Date,Shop,SKU,Product,Units sold\r\n'
         '28/11/2026,High Street,TF-SC150,Salted caramel fudge 150g,60\r\n'
         '26/11/2026,Station,LB-BR001,Chocolate brownie,45\r\n'}

# Small files with every kind of row the readers have to leave out or warn about.
AWKWARD = [
    {'name': 'harbour-till.csv', 'text':
        'Date,Receipt number,Receipt type,Store,SKU,Item,Variant,Quantity,Cancelled at\r\n'
        '30/11/2026,R1,Sale,Harbour,TF-SC150,Salted caramel fudge,150g,2,\r\n'
        ',R1,,Harbour,TF-VA150,Vanilla fudge 150g,Default Title,1,\r\n'
        '01/12/2026,R2,Void,Harbour,TF-SC150,Salted caramel fudge 150g,,1,\r\n'
        '01/12/2026,R3,Sale,Harbour,TF-SC150,Salted caramel fudge 150g,,1,2026-12-01 10:00\r\n'
        '01/12/2026,R4,Refund,Harbour,TF-CC150,Clotted cream fudge 150g,,1,\r\n'
        '02/12/2026,R5,Sale,Harbour,,,,1,\r\n'
        '31/13/2026,R6,Sale,Harbour,TF-SC150,Salted caramel fudge 150g,,1,\r\n'
        '02/12/2026,R7,Sale,Harbour,TF-SC150,Salted caramel fudge 150g,,two,\r\n'
        '02/12/2026,R8,Sale,Harbour,TF-SC150,Salted caramel fudge 150g,,,\r\n'
        '02/12/2026,R9,Sale,Harbour,TF-RR150,Rum and raisin fudge 150g,,-1,\r\n'
        '02/12/2026,R10,Sale,Harbour,TF-SC150,Salted caramel fudge 150g,,3,\r\n'
        '01/12/2026,R11,Sale,Harbour,TF-CO150,Chocolate orange fudge 150g,,4,\r\n'
        '02/12/2026,R12,Sale,Harbour,ZZ-9,Mystery thing,,2,\r\n'
        'Total,,,,,,,9,\r\n'},
    {'name': 'harbour-count.csv', 'text':
        'Shop,SKU,Product,On hand,Best before,On order,Due,Counted\r\n'
        'Harbour,TF-SC150,Salted caramel fudge 150g,-3,soon,some,04/12/2026,29/11/2026\r\n'
        'Harbour,,,4,,,,\r\n'
        'Harbour,TF-VA150,Vanilla fudge 150g,lots,,,,\r\n'
        'Harbour,TF-CC150,Clotted cream fudge 150g,,,,,\r\n'
        'Harbour,TF-RR150,Rum and raisin fudge 150g,5,31/12/2026,12,05/12/2026,29/11/2026\r\n'
        'Harbour,TF-CO150,Chocolate orange fudge 150g,9,20/12/2026,,,29/11/2026\r\n'
        'Grand total,,,15,,,,\r\n'},
    {'name': 'week-sheet.csv', 'text':
        'Item,Mon 30/11/2026,Tue 01/12/2026,Wed 02/12/2026,Thu 03/12/2026,Fri 04/12/2026,31/02/2026\r\n'
        'Fudge gift tin 300g,1,2,abc,,1,3\r\n'
        ',1,1,1,,1,1\r\n'
        'Sum,2,3,1,,2,4\r\n'},
    {'name': 'counts-by-shop.csv', 'text':
        'Product,Harbour,Depot\r\nCola cubes 200g,4,10\r\nPear drops 200g,lots,6\r\n,2,2\r\n'
        'Mint humbugs 200g,3,5\r\nSherbet lemons 200g,1,8\r\nStrawberry bonbons 200g,2,9\r\nTotal,12,40\r\n'},
    {'name': 'odd-products.csv', 'text':
        'SKU,Product,Supplier,Case size,Cost price,Status\r\n'
        'ZZ-1,Odd thing,Tollgate Fudge Kitchen Ltd,a dozen,free,Discontinued\r\n'
        ',,,12,1.00,\r\n'
        'ZZ-1,Odd thing again,Acme Sweets,6,1.00,\r\n'
        'ZZ-2,Other thing,Acme Sweets,0,0.50,run down\r\n'
        'ZZ-3,Third thing,Acme sweets,(6),,\r\n'},
    {'name': 'odd-suppliers.csv', 'text':
        'Supplier,Order days,Lead time,Minimum order,Delivers to\r\n'
        ',Mon,2,10,Each shop\r\n'
        'Acme Sweets,Tue to Thu,1 week,lots,Warehouse\r\n'
        'acme sweets,Mon,1,10,\r\n'},
    {'name': 'odd-calendar.csv', 'text':
        'From,To,Shop,Applies to,Change,Note\r\n'
        'soon,05/12/2026,All,All,+10%,Bad start\r\n'
        '04/12/2026,later,All,All,+10%,Bad end\r\n'
        '04/12/2026,05/12/2026,All,All,a lot,Bad change\r\n'
        '06/12/2026,04/12/2026,Harbour,Chocolate brownie,-20%,Backwards dates\r\n'
        '05/12/2026,,High St,TF-SC150,x2,\r\n'},
    {'name': 'empty.csv', 'text': ''},
    {'name': 'blank-lines.csv', 'text': '\r\n,,\r\n  \r\n'},
]


def suppliers_with_minimums(minimums):
    """The sample supplier list with other minimum orders, e.g. {'120': '5000'} (pounds)."""
    text = next(f for f in SAMPLE if f['name'] == 'suppliers.csv')['text']
    for old, new in minimums.items():
        text = text.replace(',£%s,' % old, ',£%s,' % new)
    return [f if f['name'] != 'suppliers.csv' else {'name': 'suppliers.csv', 'text': text} for f in SAMPLE]


def build_jobs():
    jobs = [('sample', sample_job())]
    for key, value in ONE_AT_A_TIME:
        jobs.append(('setting_' + key, sample_job({key: value})))
    jobs.append(('choice_market_hall_is_a_stockroom', sample_job(choices={'stockrooms': {'Market Hall': True}})))
    jobs.append(('choice_ignore_unmatched_item', sample_job(files=SAMPLE + [PASTED],
                                                            choices={'productMatches': {UNMATCHED_KEY: 'ignore'}})))
    for f in MESSY:
        jobs.append(('messy_' + f['name'], sample_job(files=SAMPLE + [f])))
    jobs.append(('without_products_and_suppliers', sample_job(files=without('products.csv', 'suppliers.csv'))))
    jobs.append(('only_stock_count_and_products', sample_job(files=only('stock-count.csv', 'products.csv'))))
    jobs.append(('plan_date_2026_12_07', sample_job({'planDate': '2026-12-07'})))
    jobs.append(('empty', {'files': [], 'today': '2026-12-03'}))
    # further jobs for paths the ones above do not reach
    jobs += [
        ('extra_party_orders_are_outliers', sample_job(files=SAMPLE + [PARTY])),
        ('extra_sell_by_margin_30', sample_job({'sellByMargin': 30})),
        ('extra_saturday_short_shelf_life', sample_job({'planDate': '2026-12-05', 'sellByMargin': 4},
                                                       today='2026-12-05')),
        ('extra_ignored_file_and_forced_kind', sample_job(file_options={
            'market-hall-sheet.csv': {'ignored': True}, 'adjustments.csv': {'kind': 'sales'}})),
        ('extra_forced_odd_kinds', sample_job(file_options={
            'stock-count.csv': {'kind': 'stock-list'}, 'products.csv': {'kind': 'suppliers'}})),
        ('extra_forced_mapping', sample_job(file_options={'products.csv': {'kind': 'products', 'mapping': {
            '__layout': 'long', 'sku': 0, 'product': '1', 'supplier': 3, 'casesize': 4.0, 'cost': 5}}})),
        ('extra_shop_for_and_aliases', sample_job(choices={'shopFor': {'market-hall-sheet.csv': 'Market Hall'},
                                                           'shopAliases': {'Station Rd': 'Station Road'}})),
        ('extra_no_stockroom', sample_job(choices={'stockrooms': {'Stockroom': False}})),
        ('extra_three_stockrooms', sample_job(choices={'stockrooms': {'Market Hall': True, 'Station': True}})),
        ('extra_odd_overrides', sample_job({'overrides': {
            'Tollgate Fudge Kitchen|High Street|TF-SC150': 0, 'Larkspur Bakehouse|Station|LB-BR001': '3',
            'Nobody|*|X': 2, 'Quarry Lane Sweets|*|QL-SL200': 4, 'Larkspur Bakehouse|Market Hall|LB-GB001': 2.6}})),
        ('extra_steady_high_service', sample_job({'recency': 'steady', 'serviceLevel': 0.99, 'roundUpShare': 0,
                                                  'minMove': 1})),
        ('extra_tiny_budget', sample_job({'budgetP': 5000})),
        ('extra_settings_as_text', sample_job({'budgetP': '150000', 'serviceLevel': '0.9', 'vanDays': 'Sun',
                                               'historyWeeks': 26})),
        ('extra_plan_date_2026_12_20', sample_job({'planDate': '2026-12-20'})),
        ('extra_plan_date_before_last_sale', sample_job({'planDate': '2026-11-20'})),
        ('extra_plan_date_from_sales', sample_job({'planDate': ''}, today=None)),
        ('extra_one_till_file', sample_job(files=only('high-street-till-items.csv'))),
        ('extra_sample_and_all_messy', sample_job(files=SAMPLE + MESSY)),
        ('extra_all_messy_only', sample_job(files=MESSY)),
        ('extra_templates_only', sample_job({'planDate': ''}, files=TEMPLATES)),
        ('extra_awkward_files', sample_job(files=SAMPLE + AWKWARD)),
        ('extra_awkward_files_only', sample_job(files=AWKWARD)),
        ('extra_sold_since_the_count', sample_job(files=SAMPLE + AWKWARD[:2])),
        ('extra_product_matches_to_skus', sample_job(
            files=SAMPLE + [PASTED, AWKWARD[0], next(f for f in MESSY if f['name'].startswith('station'))],
            choices={'productMatches': {UNMATCHED_KEY: 'TF-SC150', 'name:10 gift voucher': 'LB-BR001',
                                        'name:mystery thing': 'TF-GT300'}})),
        ('extra_minimums_out_of_reach', sample_job(files=suppliers_with_minimums(
            {'120': '5000', '250': '5000', '30': '5000', '150': '5000'}))),
        ('extra_minimums_could_skip', sample_job({'topUp': False, 'planDate': '2026-12-08'}, files=suppliers_with_minimums(
            {'120': '400', '250': '2000', '30': '200', '150': '900'}))),
    ]
    # loop 1: a workbook's sheet in place of the CSV, and weekly exports that overlap
    with open(os.path.join(ROOT, 'data', 'messy', 'market-hall-sheet.xlsx'), 'rb') as fh:
        book = M.xlsx_sheets(M.read_xlsx_parts(fh.read()))
    jobs.append(('xlsx_in_place_of_csv', sample_job(files=without('market-hall-sheet.csv') + [
        {'name': 'market-hall-sheet.xlsx', 'text': book['sheets'][0]['text']}])))
    week1 = 'Date,Shop,SKU,Units sold\n2026-11-23,High Street,TF-SC150,5\n2026-11-24,High Street,TF-SC150,6\n'
    week2 = 'Date,Shop,SKU,Units sold\n2026-11-24,High Street,TF-SC150,2\n2026-11-25,High Street,TF-SC150,7\n'
    jobs.append(('overlapping_weeks', sample_job(files=SAMPLE + [{'name': 'week-a.csv', 'text': week1},
                                                                  {'name': 'week-b.csv', 'text': week2}])))
    return jobs


JOBS = build_jobs()


# ----- running both models ----------------------------------------------------

def run_node(job):
    p = subprocess.run([NODE, os.path.join('tools', 'dump.js')], cwd=ROOT, input=json.dumps(job).encode('utf-8'),
                       capture_output=True, timeout=120)
    if p.returncode:
        raise RuntimeError('node tools/dump.js failed:\n' + p.stderr.decode('utf-8', 'replace'))
    return p.stdout.decode('utf-8')


def run_python(job):
    """dump(job), passed through JSON as node's result is (NaN becomes null, 3.0 is 3)."""
    return json.loads(M.js_json_stringify(dump(json.loads(json.dumps(job)))))


_pool = None
_node_results = {}


def node_result(label):
    """node's output for a job, all jobs having been started together in the background."""
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=max(2, os.cpu_count() or 2))
        for name, job in JOBS:
            _node_results[name] = _pool.submit(run_node, job)
    return _node_results[label].result()


def first_difference(a, b, path='result'):
    """Where two JSON values first differ, with the text around it, or None if they are equal."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                return '%s.%s is only in the %s result' % (path, k, 'node' if k not in a else 'Python')
            d = first_difference(a[k], b[k], '%s.%s' % (path, k))
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        for i in range(min(len(a), len(b))):
            d = first_difference(a[i], b[i], '%s[%d]' % (path, i))
            if d:
                return d
        if len(a) != len(b):
            return '%s has %d items in Python and %d in node' % (path, len(a), len(b))
        return None
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))
                                       and not isinstance(a, bool) and not isinstance(b, bool)):
        return '%s: Python %r, node %r' % (path, a, b)
    if a != b:
        if isinstance(a, str):
            i = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
            return '%s differs at character %d:\n  Python: %r\n  node:   %r' % (
                path, i, a[max(0, i - 60):i + 60], b[max(0, i - 60):i + 60])
        return '%s: Python %r, node %r' % (path, a, b)
    return None


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app/index.html')
class AgreementTest(unittest.TestCase):
    """One test per job: the Python dump must equal node's, field for field and file for file."""

    maxDiff = None

    def check_job(self, label):
        node = json.loads(node_result(label))
        py = run_python(dict(JOBS)[label])
        self.assertEqual(set(py), {'canonical', 'hero', 'headline', 'exports'})
        for part in ('canonical', 'hero', 'headline', 'exports'):
            diff = first_difference(py[part], node[part], part)
            if diff:
                self.fail('Job %s: %s' % (label, diff))
        self.assertEqual(py, node)

    def test_ignore_choice_removes_the_unmatched_item(self):
        with_item = json.loads(node_result('messy_stock-count-pasted-from-phone.txt'))
        ignored = json.loads(node_result('choice_ignore_unmatched_item'))
        self.assertIn(UNMATCHED_KEY, [u['key'] for u in with_item['canonical']['unmatched']])
        self.assertNotIn(UNMATCHED_KEY, [u['key'] for u in ignored['canonical']['unmatched']])

    def test_command_line_prints_what_node_prints(self):
        """python -m order_day.dump writes the same bytes as node tools/dump.js."""
        label, job = JOBS[0]
        p = subprocess.run([sys.executable, '-m', 'order_day.dump'], cwd=COMPANION,
                           input=json.dumps(job).encode('utf-8'), capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace'))
        self.assertEqual(p.stdout.decode('utf-8'), node_result(label))


def _add_job_tests():
    for label, _ in JOBS:
        name = 'test_job_' + ''.join(c if c.isalnum() else '_' for c in label.lower())

        def test(self, label=label):
            self.check_job(label)

        test.__doc__ = 'Job: ' + label
        setattr(AgreementTest, name, test)


_add_job_tests()


# ----- the unrounded numbers --------------------------------------------------

# canonical() rounds rates and quantities to 9 places, so it would not notice a
# difference in the last bit. These are the numbers behind every line, unrounded.
NODE_RAW = r"""
const M = require('./tools/bundle').loadFromApp();
let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const out = JSON.parse(input).map((job) => {
    const today = job.today ? M.parseIsoDay(job.today) : null;
    const r = M.run(job.files, { settings: job.settings || {}, choices: job.choices || {},
      fileOptions: job.fileOptions || {}, today: today });
    return { lines: r.lines.map((l) => [l.rate, l.phi, l.onHandAfterMoves, l.moveIn, l.moveOut, l.sendIn,
      l.demand.recent, l.demand.earlier, l.demand.last7, l.ev.muPre, l.ev.muCycle, l.ev.ss, l.ev.floor,
      l.ev.leftAtA2, l.ev.qraw, l.ev.cap, l.ev.urgent, l.ev.spare, l.ev.pShort]),
      moves: r.moves.map((m) => m.qty), sends: r.sends.map((s) => s.qty), summary: r.summary };
  });
  process.stdout.write(JSON.stringify(out));
});
"""

RAW_JOBS = ['sample', 'messy_online-shop-orders-export.csv', 'extra_sell_by_margin_30', 'extra_party_orders_are_outliers',
            'extra_no_stockroom', 'extra_tiny_budget', 'setting_recency']


def python_raw(job):
    today = M.parse_iso_day(job['today']) if M.js_truthy(job.get('today')) else None
    r = M.run(job['files'], settings=job.get('settings') or {}, choices=job.get('choices') or {},
              file_options=job.get('fileOptions') or {}, today=today)
    return {'lines': [[l['rate'], l['phi'], l['onHandAfterMoves'], l['moveIn'], l['moveOut'], l['sendIn'],
                       l['demand']['recent'], l['demand']['earlier'], l['demand']['last7'], l['ev']['muPre'],
                       l['ev']['muCycle'], l['ev']['ss'], l['ev']['floor'], l['ev']['leftAtA2'], l['ev']['qraw'],
                       l['ev']['cap'], l['ev']['urgent'], l['ev']['spare'], l['ev']['pShort']] for l in r['lines']],
            'moves': [m['qty'] for m in r['moves']], 'sends': [s['qty'] for s in r['sends']], 'summary': r['summary']}


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app/index.html')
class RawNumberTest(unittest.TestCase):
    """The forecasts, safety stock and order sizes behind each line are the same to the last bit."""

    def test_unrounded_numbers_are_identical(self):
        jobs = dict(JOBS)
        chosen = [json.loads(json.dumps(jobs[label])) for label in RAW_JOBS]
        p = subprocess.run([NODE, '-e', NODE_RAW], cwd=ROOT, input=json.dumps(chosen).encode('utf-8'),
                           capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace'))
        node = json.loads(p.stdout.decode('utf-8'))
        for label, job, theirs in zip(RAW_JOBS, chosen, node):
            ours = json.loads(M.js_json_stringify(python_raw(job)))
            diff = first_difference(ours, theirs, label)
            if diff:
                self.fail(diff)


# ----- the helpers on awkward inputs ------------------------------------------

NODE_HELPERS = r"""
const M = require('./tools/bundle').loadFromApp();
let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const out = JSON.parse(input).map(([fn, args]) => {
    if (fn === 'String') return String(args[0]);
    if (fn === 'toFixed1') return M.round1(args[0]).toFixed(1);
    if (fn === 'TEMPLATES') return M.TEMPLATES;
    if (fn === 'exp') return Math.exp(args[0]);
    return M[fn].apply(null, args);
  });
  process.stdout.write(JSON.stringify(out));
});
"""

PY_HELPERS = {
    'String': M.js_str, 'toFixed1': lambda x: M.to_fixed1(M.round1(x)), 'TEMPLATES': lambda: M.TEMPLATES,
    'exp': M.js_exp,
    'parseNumber': M.parse_number, 'dateParts': M.date_parts, 'parseDate': M.parse_date,
    'dateOrderFor': M.date_order_for, 'nameTokens': M.name_tokens, 'normName': M.norm_name,
    'similarText': M.similar_text, 'editDistance': M.edit_distance, 'shopKey': M.shop_key,
    'looksLikeStockroom': M.looks_like_stockroom, 'parseCSV': M.parse_csv, 'toCSV': M.to_csv,
    'detectDelimiter': M.detect_delimiter, 'parseOrderDays': M.parse_order_days, 'parseLeadTime': M.parse_lead_time,
    'parseChange': M.parse_change, 'splitPastedLine': M.split_pasted_line, 'fmtUnits': M.fmt_units,
    'money': M.money, 'plainMoney': M.plain_money, 'count': M.count, 'plural': M.plural, 'round1': M.round1,
    'describeMult': M.describe_mult, 'slug': M.slug, 'readFile': M.read_file, 'zFor': M.z_for,
    'normalCdf': M.normal_cdf, 'readProject': M.read_project, 'projectJSON': M.project_json,
    'adjustmentFromForm': M.adjustment_from_form, 'parseIsoDay': M.parse_iso_day, 'longDay': M.long_day,
    'shortDay': M.short_day, 'ukDay': M.uk_day, 'isoDay': M.iso_day, 'weekday': M.weekday, 'toPence': M.to_pence,
}

NUMBERS = [
    '\u00a31,234.50', '1.234,50', '(3)', '-2', '12 x 1', 'x6', '6x', '1 234', '1,234', '1,5', '1,23', '1,2345',
    '1.234.567', '1.5', '.5', '5.', '12 units', 'pack of 12', 'case of 6', 'box of 3', 'three', 'two', 'dozen',
    '\u20ac5', '5-', '\u22123', '\u20134', 'GBP 12', '12 gbp', 'S$3.50', 'US$ 4', '1e5', 'abc', '', '  7  ',
    '(\u22123)', '12,5 kg', '1.234', '1.2.3', '1,2,3.4', '1.2,3,4', '0', '-0', '007', '1 234 567,89', '12x', 'x 12',
    '12 X 3', '\u00a012\u00a0', '\ufeff5', 'nan', 'Infinity', '1/2', '$-5', '-$5', '5 cases', '3 bags', '2kg', '500g',
    '12 x 1.5', '1,000.5', '1.000,5', 'constructor', '1,234,567', '12,345.678', '1.234,567', '(-4)', '--4', '4--',
    '1\u2009234', '12.', '.', ',', '1,', ',5', '9' * 400, '1.5e3', ' (12) ', '12 pcs', '12 each', '12 ea', '1x', 'X 2',
    '3 pieces', '7 items', 'two units', '12\n3', '(1\n2)', 'usd5', '5usd', 'sgd 1,5', 3, 2.5, None, True]
DATES = [
    '03/11/2026', '11/03/2026', '2026-11-03', '2026-11-03T14:22:05Z', '03/11/2026 14:22', '2026-11-03 14:22:05 +0000',
    'Thu 03/11/2026', 'Tuesday 3 November 2026', '3 Nov 2026', '3-Nov-26', '3rd November', 'Nov 3 2026',
    'November 3rd', '46000', '46000.5', '12345', '03/11', '31/02/2026', '3.11.26', '3/11/70', '3/11/69', '2026/1/5',
    'Sept 5', '5 Sept, 2026', '13/13/2026', '', '  ', 'abc', '1 2 3', '03-11-2026 2:30 pm',
    '2026-11-03T14:22:05.123+01:00', 'Mon, 3 Nov 2026', '29/02/2028', '29/02/2027', '1/1/1899', '1/1/2201', '12/25',
    '25/12', 'Thurs. 5/12/26', 'dec 31', '31 dec', 'tuesday', '2026-1-5', '5 May', 'may 5th, 26', '20261103',
    '3 Novembre 2026', 46000, '1 Jan 1970', '2026-11-03 14:22:05.5 utc', '03/11/2026T09:00', '03/11/2026\u00a014:22']
NAME_PAIRS = [
    ('Vanila fudge 150g', 'Vanilla fudge 150g'), ('Fudge, salted caramel 150 g', 'Salted caramel fudge 150g'),
    ('Choc brownie', 'Chocolate brownie'), ('Rhubarb & custard 200g', 'Rhubarb and custard 200g'),
    ('Sparkling Elderflower 330 ml', 'Sparkling elderflower 330ml'),
    ("Millionaire's shortbread", "Millionaire's shortbread slice"), ('Raspberry macarons (6)', 'Raspberry macarons'),
    ('rum n raisin fudge', 'Rum and raisin fudge 150g'), ('Milk choc bar 100g', 'Milk chocolate bar 100g'),
    ('Dark chocolate 70% bar 100g', 'Dark chocolate bar 100g'), ('2.5kg bag of sugar', 'Sugar 2.5 kg'),
    ('Cola 1.5 litres', 'Cola 1.5l'), ('Mints 100 grams', 'Mints 100g'), ('Gift voucher \u00a310', 'Fudge gift tin 300g'),
    ('mystery jar of buttons', 'Chocolate buttons'), ('Pear drops', 'Pear drop'), ('Cola cubes 200g', 'Cola cubes 250g'),
    ('', 'x'), ('the and of', 'with'), ('Hazelnut praline', 'Hazlenut pralines'), ('Brownies', 'Chocolate brownie'),
    ('caramel', 'carmel'), ('Sea-salt caramel', 'Sea salt caramel bar'), ('..5g..', '5g'),
    ('Toffee+apple', 'toffee and apple'), ('ab', 'ba'), ('abcd', 'abdc'), ('candy canes (6)', 'Candy cane 6')]
ORDER_DAYS = ['Mon, Thu', 'Mon/Thu', 'Monday and Thursday', 'Mon-Sat', 'Weekdays', 'Daily', '', 'Fri-Mon',
              'tues to thurs', 'Sat\u2013Sun', 'every day', 'mon tue mon', 'xyz', 'Tu Th', 'sa', 'Wed',
              'Monday to Friday', 'mon - wed, fri', 'sun-sat', 'thu-thu', 'Mon Thu-Sat', 'week days', '7 days', None]
LEAD_TIMES = ['2', '48 hours', 'next day', 'same day', '1 week', '1.5 weeks', '3 days', '', 'two days', '24h',
              '36 hrs', '2.5', '0', 'overnight', '1wk', '10 h', 'within 3 working days', None]
CHANGES = ['+30%', '-20%', 'x1.3', '1.3', 'closed', 'double', 'half', '1.5x', '\u00d72', '*2', '-120%', '+0%', 'abc',
           '', 'Shut for refit', '+ 25 %', '2 x', 'x 2', '150%', '-100%', 'twice as busy', None]
PASTED_LINES = ['salted caramel fudge - 7', 'Vanilla fudge: 11', 'rum n raisin fudge 2', 'Brownies x6',
                'Milk choc bar 100g  14', 'sherbet lemons 9', 'mystery jar of buttons 3', 'pear drops', '12 x Brownies',
                '3 brownies', 'Brownies: 4 units', 'Fudge = 7', 'Toffee x 2.5', 'x6', 'only text', '9',
                'Cola 330ml x 12', 'Coins, 4 bags', 'Fudge \u2013 3 tins', 'Box of 6 x 2', '2.5', '  ',
                'High St count Wed night']
FLOATS = [0, 1, 1.25, 1.35, 2.45, -0.04, -0.05, 0.05, 1e-7, 123456.75, 0.30000000000000004, 2.675,
          10.049999999999999, 0.1, 1.5e-7, 1.23e22, 1e21, 9007199254740993.0, 0.000001, 0.0000012, 5e-324,
          1.7976931348623157e308, -1.5, 0.49999999999999994, -2.5, 2.5, 1234567.891, 100, 1e20,
          123456789012345680000.0, 0.15, 0.25, 0.35, 1.45, -0.25, 3.0, 7.95, 8.05, 0.995, 1.005]
CSV_TEXTS = ['a,b\r\n1,2\r\n', 'a;b;c\n1;2;3\n4;5;6', 'a\tb\n1\t2', 'x|y\n1|2', '"a,b",c\n"q""uote",d',
             '  "a,b"  ,c', 'a"b,c', '"multi\nline",x\r\ny,z', '\ufeffa,b\n1,2', '', '\n\n', 'a,b\r\n\r\n', 'a,"b',
             '"a"b,c', 'one\ntwo;three\nfour', 'a,b\n1,2\n"3,4",5\n', ' a , b \n', 'a;b,c\n1;2,3\n4;5,6',
             '"",""\n', 'a\rb\rc']


def helper_calls():
    c = [['TEMPLATES', []]]
    c += [['parseNumber', [s]] for s in NUMBERS]
    for s in DATES:
        c.append(['dateParts', [s]])
        for order in ('dmy', 'mdy'):
            c += [['parseDate', [s, order, 20790]], ['parseDate', [s, order, None]]]
    c += [['dateOrderFor', [DATES]], ['dateOrderFor', [['01/13/2026', '02/14/2026']]],
          ['dateOrderFor', [['01/02/2026']]]]
    for a, b in NAME_PAIRS:
        c += [['nameTokens', [a]], ['normName', [a]], ['similarText', [a, b]], ['similarText', [b, a]],
              ['editDistance', [a.lower(), b.lower()]]]
    for s in ['High Street', 'Station Rd', 'The Market Hall', "St Mary's & Co", 'Stockroom', 'Back room', "'",
              'Unit 4', 'Central warehouse', 'HQ', 'Store']:
        c += [['shopKey', [s]], ['looksLikeStockroom', [s]]]
    c += [['parseOrderDays', [s]] for s in ORDER_DAYS]
    c += [['parseLeadTime', [s]] for s in LEAD_TIMES]
    c += [['parseChange', [s]] for s in CHANGES]
    c += [['splitPastedLine', [s]] for s in PASTED_LINES]
    for x in FLOATS:
        c += [['String', [x]], ['fmtUnits', [x]], ['toFixed1', [x]], ['count', [x]], ['plural', [x, 'case']],
              ['round1', [x]], ['describeMult', [x]], ['toPence', [x]]]
    for p in [0, 5, 99, 100, 123456, -150, 100000000, 1234567890]:
        c += [['money', [p]], ['money', [p, 'S$']], ['plainMoney', [p]]]
    for s in CSV_TEXTS:
        c += [['detectDelimiter', [s]], ['parseCSV', [s]]]
    c.append(['toCSV', [[['a', 'b,c', ' d', 'e ', 'f"g', 'h\ni', 3, 2.5, None, '']]]])
    c += [['slug', [s]] for s in ['Tollgate Fudge Kitchen', '--Hello--', '', '(No supplier given)', 'Caf\u00e9 & Co']]
    for z in [-1, 0, 20790, 20795, -719468, 146096, 2932896]:
        c += [['isoDay', [z]], ['longDay', [z]], ['shortDay', [z]], ['ukDay', [z]], ['weekday', [z]]]
    c += [['parseIsoDay', [s]] for s in ['2026-12-03', ' 2026-12-03 ', '2026-02-30', '26-12-03', '', None, '2026-12-3']]
    c += [['zFor', [lv]] for lv in [0.5, 0.8, 0.85, 0.875, 0.9, 0.95, 0.97, 0.99, 1]]
    c += [['normalCdf', [x]] for x in [-3, -0.5, 0, 0.3, 1, 2.5]]
    # Math.exp, which V8 and the C library round differently in the last bit now and then
    rng = random.Random(20261203)
    c += [['exp', [x]] for x in [0, 1, -1, 0.5, -0.5, 1e-30, -1e-9, 709.78, -745.1, 710, -746, 0.34657359027997264,
                                 1.0397207708399179]]
    c += [['exp', [-(rng.random() * 4) ** 2 / 2]] for _ in range(3000)]
    c += [['exp', [rng.uniform(-745, 709)]] for _ in range(1000)]
    for f in [{'from': '2026-12-05', 'to': '2026-12-01', 'change': '+10%'}, {'from': '2026-12-05', 'change': 'closed'},
              {'from': 'x', 'change': '+10%'}, {'from': '2026-12-05', 'change': 'meh'}]:
        c.append(['adjustmentFromForm', [f]])
    # every file read as it is found, and as each kind a person can choose
    for f in SAMPLE + MESSY + TEMPLATES + AWKWARD:
        c += [['readFile', [f['name'], f['text'], {'yearHint': 20790}]], ['readFile', [f['name'], f['text'], None]]]
        for kind in ['sales', 'stock', 'products', 'suppliers', 'adjustments', 'stock-list']:
            c.append(['readFile', [f['name'], f['text'], {'kind': kind, 'yearHint': 20790}]])
    state = {'files': [{'name': 'a.csv', 'text': 'x,y\n1,2', 'kind': 'sales', 'mapping': {'date': 0, '__layout': 'long'}},
                       {'name': 'b.csv', 'text': '\u00a3\u2028\x01"', 'ignored': 1, 'mapping': {}}],
             'choices': {'stockrooms': {'Market Hall': True}},
             'settings': {'serviceLevel': 0.9, 'budgetP': None, '10': 1, '2': 2}}
    c.append(['projectJSON', [state]])
    for t in [M.project_json(state), 'not json', '{"app":"other","files":[]}', '{"app":"order-day","files":[],"version":2}',
              '{"app":"order-day","files":[1,{"name":"a","text":"b"},{"name":3}],"version":"1"}', '[]', 'null', '7', 'NaN']:
        c.append(['readProject', [t]])
    return c


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app/index.html')
class HelperAgreementTest(unittest.TestCase):
    """Parsing, matching and formatting helpers give the app's answers on awkward inputs."""

    def test_helpers_agree_on_awkward_inputs(self):
        calls = helper_calls()
        p = subprocess.run([NODE, '-e', NODE_HELPERS], cwd=ROOT, input=json.dumps(calls).encode('utf-8'),
                           capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace'))
        node = json.loads(p.stdout.decode('utf-8'))
        py = json.loads(M.js_json_stringify([PY_HELPERS[fn](*json.loads(json.dumps(args))) for fn, args in calls]))
        problems = []
        for (fn, args), a, b in zip(calls, py, node):
            diff = first_difference(a, b, fn)
            if diff:
                problems.append('%s(%s): %s' % (fn, json.dumps(args)[:100], diff))
        self.assertEqual(problems, [], '\n'.join(problems[:20]))


if __name__ == '__main__':
    unittest.main()


NODE_XLSX = """
const M = require('./tools/bundle').loadFromApp();
let s = ''; process.stdin.on('data', (c) => { s += c; }); process.stdin.on('end', () => {
  const parts = JSON.parse(s);
  const book = M.xlsxSheets(parts);
  process.stdout.write(JSON.stringify({ book: book, names: book.sheets ? M.sheetFileNames('book.xlsx', book.sheets) : null }));
});
"""


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app')
class WorkbookAgreementTest(unittest.TestCase):
    """The .xlsx reader gives the same CSV in both languages, for real and hand-made workbooks."""

    def check(self, parts):
        p = subprocess.run([NODE, '-e', NODE_XLSX], cwd=ROOT, input=json.dumps(parts).encode('utf-8'),
                           capture_output=True, check=True)
        node = json.loads(p.stdout.decode('utf-8'))
        book = M.xlsx_sheets(parts)
        self.assertEqual(node['book'], book)
        if 'sheets' in book:
            self.assertEqual(node['names'], M.sheet_file_names('book.xlsx', book['sheets']))

    def test_the_sample_workbook(self):
        with open(os.path.join(ROOT, 'data', 'messy', 'market-hall-sheet.xlsx'), 'rb') as fh:
            self.check(M.read_xlsx_parts(fh.read()))

    def test_awkward_workbooks(self):
        self.check({})
        self.check({'xl/workbook.xml': '<workbook><sheets><sheet name="A &amp; B" r:id="r1"/></sheets></workbook>',
                    'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="r1" Target="/xl/worksheets/s.xml"/></Relationships>',
                    'xl/sharedStrings.xml': '<sst><si><r><t>Fudge </t></r><r><t xml:space="preserve">tin</t></r></si><si/></sst>',
                    'xl/styles.xml': '<styleSheet><numFmts><numFmt numFmtId="170" formatCode="[$-809]dd/mm/yy"/></numFmts>'
                                     '<cellXfs><xf numFmtId="0"/><xf numFmtId="170"/><xf numFmtId="14"/></cellXfs></styleSheet>',
                    'xl/worksheets/s.xml': '<worksheet><sheetData><row r="2"><c r="B2" t="s"><v>0</v></c><c r="C2" s="1"><v>46359</v></c>'
                                           '<c r="D2" s="2"><v>46360.75</v></c><c r="E2"><v>2.5</v></c><c r="F2" t="e"><v>#N/A</v></c>'
                                           '<c r="A2" t="s"><v>1</v></c></row><row r="4"/></sheetData></worksheet>'})


NODE_DELIVERY = """
const M = require('./tools/bundle').loadFromApp();
let s = ''; process.stdin.on('data', (c) => { s += c; }); process.stdin.on('end', () => {
  const job = JSON.parse(s);
  const r = M.run(job.files, { settings: job.settings });
  const out = [];
  for (const o of r.orders.filter((x) => x.lines.length && !x.placeholder)) {
    const order = M.orderForCheck(r, o);
    const note = M.readFile(job.note.name, job.note.text, { kind: 'delivery' });
    const m = M.matchDelivery(order, note.records);
    const edits = job.edits || {};
    for (const k of Object.keys(edits)) m.received[k] = Object.assign({ units: 0, damaged: 0, priceP: null }, m.received[k] || {}, edits[k]);
    const c = M.checkDelivery(order, m.received, m.extras, { currency: '£' });
    const back = M.orderFromCSV(M.orderCSV(r, o));
    out.push({ order: order, note: { records: note.records, notes: note.notes, problems: note.problems }, matched: m, check: c,
      summary: M.deliverySummary(c, '£'), csv: M.goodsInCSV(c), eml: M.creditEml(c, '£', 'Sam'), back: back });
  }
  process.stdout.write(JSON.stringify(out));
});
"""


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app')
class DeliveryAgreementTest(unittest.TestCase):
    """Checking a delivery gives the same lines, sums and messages in both languages."""

    def check(self, note_text, edits=None):
        job = sample_job()
        job['note'] = {'name': 'note.csv', 'text': note_text}
        job['edits'] = edits or {}
        p = subprocess.run([NODE, '-e', NODE_DELIVERY], cwd=ROOT, input=json.dumps(job).encode('utf-8'),
                           capture_output=True, check=True)
        node = json.loads(p.stdout.decode('utf-8'))
        result = M.run(job['files'], job['settings'])
        mine = []
        for o in [x for x in result['orders'] if x['lines'] and not x.get('placeholder')]:
            order = M.order_for_check(result, o)
            note = M.read_file('note.csv', note_text, {'kind': 'delivery'})
            m = M.match_delivery(order, note['records'])
            for k, e in (edits or {}).items():
                m['received'][k] = {**{'units': 0, 'damaged': 0, 'priceP': None}, **m['received'].get(k, {}), **e}
            c = M.check_delivery(order, m['received'], m['extras'], {'currency': '£'})
            mine.append({'order': order, 'note': {'records': note['records'], 'notes': note['notes'],
                                                  'problems': note['problems']}, 'matched': m, 'check': c,
                         'summary': M.delivery_summary(c, '£'), 'csv': M.goods_in_csv(c),
                         'eml': M.credit_eml(c, '£', 'Sam'), 'back': M.order_from_csv(M.order_csv(result, o))})
        self.assertEqual(json.loads(json.dumps(mine)), node)

    def test_the_sample_note_against_every_order(self):
        self.check(read_text(os.path.join(ROOT, 'data', 'deliveries', 'delivery-note-tollgate.csv')))

    def test_a_note_in_units_with_unit_prices_and_typed_changes(self):
        note = ('Code;Item;Qty delivered;Unit;Price each\nTF-SC150;Salted caramel fudge;30;each;2.05\n'
                'QL-SL200;Sherbet lemons 200g;5;cases;13.80\nLB-BR001;Brownie;12;;0.95\nXX-1;Mystery tin;2;;4\n'
                'Total;;;;\n')
        self.check(note, {'Tollgate Fudge Kitchen|High Street|TF-SC150': {'damaged': 4, 'priceP': 230}})


NODE_OUTPUTS = """
const M = require('./tools/bundle').loadFromApp();
let s = ''; process.stdin.on('data', (c) => { s += c; }); process.stdin.on('end', () => {
  const job = JSON.parse(s);
  const r = M.run(job.files, { settings: job.settings });
  process.stdout.write(JSON.stringify({ parts: M.workbookParts(r), name: M.workbookFileName(r), briefs: M.shopBriefings(r) }));
});
"""


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app')
class OutputsAgreementTest(unittest.TestCase):
    """The workbook's XML and each shop's week are identical in both languages."""

    def check(self, job):
        p = subprocess.run([NODE, '-e', NODE_OUTPUTS], cwd=ROOT, input=json.dumps(job).encode('utf-8'),
                           capture_output=True, check=True)
        node = json.loads(p.stdout.decode('utf-8'))
        r = M.run(job['files'], job['settings'])
        self.assertEqual(M.workbook_parts(r), node['parts'])
        self.assertEqual(M.workbook_file_name(r), node['name'])
        self.assertEqual(M.shop_briefings(r), node['briefs'])

    def test_the_sample(self):
        self.check(sample_job())

    def test_other_currency_and_overrides(self):
        self.check(sample_job({'currency': 'S$', 'overrides': {'Tollgate Fudge Kitchen|High Street|TF-SC150': 0}}))


with open(os.path.join(ROOT, 'tests', 'nasty_inputs.json'), encoding='utf-8') as _fh:
    NASTY = json.load(_fh)['files']


@unittest.skipUnless(HAVE_NODE, 'needs node and the built app')
class NastyAgreementTest(unittest.TestCase):
    """Awkward inputs give the same messages and plans in both languages."""

    def compare(self, job, label):
        node = json.loads(subprocess.run([NODE, os.path.join('tools', 'dump.js')], cwd=ROOT,
                                         input=json.dumps(job).encode('utf-8'), capture_output=True,
                                         check=True).stdout.decode('utf-8'))
        mine = json.loads(json.dumps(dump(job)))
        if mine != node:
            self.fail(label + ': ' + str(first_difference(mine, node)))

    def test_each_file_alone(self):
        for f in NASTY:
            self.compare({'files': [f], 'today': '2026-12-03'}, f['name'])

    def test_all_mixed_with_the_sample(self):
        self.compare(sample_job(files=SAMPLE + NASTY), 'mixed')


class AuditCasesAgreementTest(unittest.TestCase):
    """The cases the fresh-eyes audit raised give the same plans in both languages."""

    def compare(self, files, label):
        job = sample_job(files=files)
        node = json.loads(subprocess.run([NODE, os.path.join('tools', 'dump.js')], cwd=ROOT,
                                         input=json.dumps(job).encode('utf-8'), capture_output=True,
                                         check=True).stdout.decode('utf-8'))
        mine = json.loads(json.dumps(dump(job)))
        if mine != node:
            self.fail(label + ': ' + str(first_difference(mine, node)))

    def swap(self, pattern, fn):
        import re
        return [dict(f, text=fn(f['text'])) if re.search(pattern, f['name']) else f for f in SAMPLE]

    def test_named_stockroom(self):
        self.compare(self.swap('suppliers|stock-count', lambda t: t.replace('Stockroom', 'Back store')), 'named stockroom')

    def test_working_days_and_delivery_days(self):
        self.compare(self.swap('suppliers', lambda t: t.replace('"Tue, Fri",3,', '"Tue, Fri",3 working days,')), 'working days')
        self.compare(self.swap('suppliers', lambda t: t.replace('Delivers to,Notes', 'Delivers to,Notes,Delivery days')
                               .replace('Order by 4pm', 'Order by 4pm,Tue Fri')), 'delivery days')

    def test_slow_seller(self):
        plan_day = M.parse_iso_day(PLAN_DATE)
        sales = 'Date,Shop,Product,Units\n'
        for d in range(plan_day - 56, plan_day):
            sales += M.iso_day(d) + ',Mill Lane,Rose soap,2\n'
            if d % 3 == 0:
                sales += M.iso_day(d) + ',Mill Lane,Lavender soap,1\n'
        files = [{'name': 'sales.csv', 'text': sales},
                 {'name': 'products.csv', 'text': 'Product,Supplier,Case size,Cost price\nLavender soap,Brook Soaps,6,1.20\nRose soap,Brook Soaps,6,1.20\n'},
                 {'name': 'suppliers.csv', 'text': 'Supplier,Order days,Lead time\nBrook Soaps,Mon,7\n'},
                 {'name': 'stock.csv', 'text': 'Location,Product,On hand,Counted\nMill Lane,Lavender soap,1,2026-12-02\nMill Lane,Rose soap,40,2026-12-02\n'}]
        self.compare(files, 'slow seller')


class ExportsOpenTest(unittest.TestCase):
    """Every exported file opens with the standard tools for its format."""

    def test_formats(self):
        import csv
        import email
        import io
        import zipfile
        result = M.run(sample_job()['files'], {'planDate': PLAN_DATE})
        for text in (M.all_orders_csv(result), M.plan_csv(result), M.moves_csv(result), M.expiry_csv(result)):
            rows = list(csv.reader(io.StringIO(text)))
            self.assertGreater(len(rows), 1)
            self.assertEqual(len(set(len(r) for r in rows)), 1, 'every row has the same number of columns')
        for o in [x for x in result['orders'] if x['lines']]:
            msg = email.message_from_string(M.order_eml(result, o))
            self.assertEqual(msg['X-Unsent'], '1')
            self.assertTrue(msg['Subject'].startswith('Order for delivery on'))
            self.assertIn('Hello,', msg.get_payload())
        ics = M.calendar_ics(result)
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in ics.split('\r\n')))
        unfolded = ics.replace('\r\n ', '')
        self.assertEqual(unfolded.count('BEGIN:VEVENT'), unfolded.count('END:VEVENT'))
        for line in unfolded.split('\r\n'):
            if line:
                self.assertRegex(line, r'^[A-Z-]+(;[A-Z-]+=[^:;]+)*:')
        with zipfile.ZipFile(io.BytesIO(M.workbook_bytes(result))) as z:
            self.assertIsNone(z.testzip())
        try:
            import openpyxl
        except ImportError:
            return
        path = os.path.join(os.environ.get('TMPDIR', '/tmp'), 'order-day-check.xlsx')
        with open(path, 'wb') as fh:
            fh.write(M.workbook_bytes(result))
        wb = openpyxl.load_workbook(path, data_only=True)
        self.assertEqual(wb.sheetnames, ['Orders', 'By supplier', 'Moves', 'Working'])
        os.remove(path)
