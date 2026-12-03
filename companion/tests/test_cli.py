"""The command-line companion run end to end on the sample and messy files.

Each command is run as `python -m order_day` would run it (through cli.main), into a
temporary folder, and what it writes is checked against the model's own exports.

Run from the repository root:

    python3 -m unittest discover -s companion/tests
"""

import contextlib
import io
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
for _p in (ROOT, COMPANION):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from order_day import cli  # noqa: E402
from order_day import inputs as I  # noqa: E402
from order_day import model as M  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'sample')
MESSY = os.path.join(ROOT, 'data', 'messy')
TEMPLATES = os.path.join(ROOT, 'data', 'templates')
DATE = '2026-12-03'


def run_cli(*args):
    """Run a command; returns (exit code, what it printed, what it printed as errors)."""
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


def read(path):
    with open(path, encoding='utf-8', newline='') as fh:
        return fh.read()


def model_result(paths, date=DATE):
    """The model's own plan for the same files, read the same way the command reads them."""
    files = I.gather(paths, [])
    return M.run([{'name': f['name'], 'text': f['text']} for f in files], settings={'planDate': date},
                 choices={}, file_options=I.file_options(files), today=I.today_number())


class PlanSampleTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='order-day-cli-')
        cls.out = os.path.join(cls.tmp, 'plan')
        cls.code, cls.printed, cls.errors = run_cli('plan', SAMPLE, '--date', DATE, '--out', cls.out)
        cls.result = model_result([SAMPLE])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_it_works(self):
        self.assertEqual(self.code, 0, self.errors)
        self.assertEqual(self.errors, '')

    def test_every_file_is_written(self):
        for name in ('report.html', 'all-orders.csv', 'working.csv', 'moves.csv', 'pick-list.txt',
                     'out-of-date-watch.csv', 'order-days.ics', 'plan.json'):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        orders = [o for o in self.result['orders'] if o['lines']]
        self.assertEqual(len(orders), 4)
        for o in orders:
            folder = os.path.join(self.out, M.slug(o['name']))
            self.assertEqual(read(os.path.join(folder, M.order_file_name(self.result, o, 'csv'))),
                             M.order_csv(self.result, o))
            self.assertEqual(read(os.path.join(folder, M.order_file_name(self.result, o, 'eml'))),
                             M.order_eml(self.result, o))
            checklist = 'delivery-checklist-' + M.slug(o['name']) + '-' + M.iso_day(o['sched']['delivery']) + '.txt'
            self.assertEqual(read(os.path.join(folder, checklist)), M.receiving_text(self.result, o))

    def test_exports_are_the_models_own(self):
        r = self.result
        self.assertEqual(read(os.path.join(self.out, 'all-orders.csv')), M.all_orders_csv(r))
        self.assertEqual(read(os.path.join(self.out, 'working.csv')), M.plan_csv(r))
        self.assertEqual(read(os.path.join(self.out, 'moves.csv')), M.moves_csv(r))
        self.assertEqual(read(os.path.join(self.out, 'pick-list.txt')), M.moves_text(r))
        self.assertEqual(read(os.path.join(self.out, 'out-of-date-watch.csv')), M.expiry_csv(r))
        self.assertEqual(read(os.path.join(self.out, 'order-days.ics')), M.calendar_ics(r))

    def test_plan_json_reopens_in_the_app(self):
        p = M.read_project(read(os.path.join(self.out, 'plan.json')))
        self.assertNotIn('error', p)
        names = sorted(f['name'] for f in p['files'])
        self.assertEqual(names, sorted(n for n in os.listdir(SAMPLE) if n.endswith('.csv')))
        self.assertEqual(p['settings'].get('planDate'), DATE)
        again = M.run([{'name': f['name'], 'text': f['text']} for f in p['files']], settings=p['settings'],
                      choices=p['choices'], today=I.today_number())
        self.assertEqual(M.all_orders_csv(again), M.all_orders_csv(self.result))

    def test_report_is_self_contained_and_has_every_order(self):
        page = read(os.path.join(self.out, 'report.html'))
        self.assertTrue(page.startswith('<!doctype html>'))
        for o in self.result['orders']:
            if o['lines']:
                self.assertIn('>' + o['name'] + '<', page)
        self.assertNotIn('http', page)
        for request in ('<script', '<link', '<img', 'src=', '@import', 'url('):
            self.assertNotIn(request, page)
        self.assertIn('@media print', page)
        self.assertIn('break-before: page', page)
        self.assertIn(M.headline(self.result), page)
        self.assertNotIn('\u2014', page)

    def test_the_summary_says_what_was_read_and_ordered(self):
        text = self.printed
        self.assertIn('Order day: plan for Thursday 3 December 2026', text)
        self.assertIn('high-street-till-items.csv', text)
        self.assertIn('3,796 rows read, all used', text)
        self.assertIn('Put against Market Hall', text)
        for name in ('Tollgate Fudge Kitchen', 'Fernhill Wholesale', 'Larkspur Bakehouse', 'Quarry Lane Sweets'):
            self.assertIn(name, text)
        self.assertIn(M.money(self.result['summary']['totalP']), text)
        self.assertIn('send today', text)
        self.assertIn('Written to ' + self.out, text)
        self.assertNotIn('\u2014', text)

    def test_a_second_run_clears_orders_no_longer_needed(self):
        stale = os.path.join(self.out, 'old-supplier')
        os.makedirs(stale, exist_ok=True)
        with open(os.path.join(stale, 'order-old-supplier-2026-11-30.csv'), 'w') as fh:
            fh.write('x')
        keep = os.path.join(self.out, 'my-notes')
        os.makedirs(keep, exist_ok=True)
        with open(os.path.join(keep, 'notes.txt'), 'w') as fh:
            fh.write('mine')
        code, _, _ = run_cli('plan', SAMPLE, '--date', DATE, '--out', self.out)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(stale))
        self.assertTrue(os.path.exists(os.path.join(keep, 'notes.txt')))


class PlanMixedTest(unittest.TestCase):
    """The sample and the messy files in one folder, as someone might drop them."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='order-day-mixed-')
        cls.folder = os.path.join(cls.tmp, 'files')
        os.makedirs(cls.folder)
        for src in (SAMPLE, MESSY):
            for n in os.listdir(src):
                shutil.copy(os.path.join(src, n), cls.folder)
        cls.out = os.path.join(cls.tmp, 'plan')
        cls.code, cls.printed, cls.errors = run_cli('plan', cls.folder, '--date', DATE, '--out', cls.out)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_it_plans_and_matches_the_model(self):
        self.assertEqual(self.code, 0, self.errors)
        r = model_result([self.folder])
        self.assertEqual(read(os.path.join(self.out, 'all-orders.csv')), M.all_orders_csv(r))
        page = read(os.path.join(self.out, 'report.html'))
        for o in r['orders']:
            if o['lines']:
                self.assertIn(o['name'], page)
        self.assertNotIn('http', page)

    def test_it_skips_files_it_cannot_read_and_counts_overlapping_days_once(self):
        self.assertIn('Skipped', self.printed)
        self.assertIn('not-a-spreadsheet.bin', self.printed)
        self.assertIn('counted once, from', self.printed)
        self.assertIn('counted once, from', read(os.path.join(self.out, 'report.html')))


class ProblemsTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='order-day-problems-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_usable_sales_or_stock_gives_exit_code_2(self):
        out = os.path.join(self.tmp, 'none')
        code, _, errors = run_cli('plan', os.path.join(TEMPLATES, 'template-products.csv'),
                                  os.path.join(TEMPLATES, 'template-suppliers.csv'), '--out', out)
        self.assertEqual(code, 2)
        self.assertIn('Nothing to plan', errors)
        self.assertFalse(os.path.exists(out))
        code, _, errors = run_cli('plan', os.path.join(MESSY, 'not-a-spreadsheet.bin'), '--out', out)
        self.assertEqual(code, 2)
        self.assertNotIn('Traceback', errors)
        code, _, errors = run_cli('plan', os.path.join(SAMPLE, 'stock-count.csv'), '--out', out)
        self.assertEqual(code, 2)
        self.assertIn('usable sales', errors)

    def test_friendly_errors_without_tracebacks(self):
        def flat(*args):
            # messages are wrapped to the terminal width, so compare them as one line
            c, out, err = run_cli(*args)
            return c, out, ' '.join(err.split())
        code, _, errors = flat('plan', os.path.join(self.tmp, 'missing.csv'))
        self.assertEqual(code, 1)
        self.assertIn('Cannot find', errors)
        code, _, errors = flat('plan', SAMPLE, '--date', '2026-02-30')
        self.assertEqual(code, 1)
        self.assertIn('not a real date', errors)
        code, _, errors = flat('backtest', SAMPLE, '--levels', '0.9,lots')
        self.assertEqual(code, 1)
        code, _, errors = flat('plan', SAMPLE, '--plan-file', os.path.join(SAMPLE, 'products.csv'))
        self.assertEqual(code, 1)
        self.assertIn('not an Order day plan file', errors)
        code, _, errors = flat('nonsense')
        self.assertEqual(code, 1)
        for e in (errors,):
            self.assertNotIn('Traceback', e)

    def test_files_that_are_not_utf8_are_read_as_windows_text(self):
        text, note = I.decode_bytes('Product,On hand\r\nCaf\u00e9 cr\u00e8me \u00a32 bar,4\r\n'.encode('cp1252'))
        self.assertEqual(text.splitlines()[1], 'Caf\u00e9 cr\u00e8me \u00a32 bar,4')
        self.assertIn('cp1252', note)
        text, note = I.decode_bytes('\ufeffDate,Units\r\n'.encode('utf-8'))
        self.assertEqual((text, note), ('Date,Units\r\n', ''))
        text, note = I.decode_bytes('Date\tUnits\r\n'.encode('utf-16'))
        self.assertEqual(text, 'Date\tUnits\r\n')
        path = os.path.join(self.tmp, 'old-till.csv')
        with open(path, 'wb') as fh:
            fh.write('Date,Shop,Product,Units sold\r\n01/12/2026,Caf\u00e9,Cr\u00e8me egg,3\r\n'.encode('cp1252'))
        code, printed, _ = run_cli('check', path)
        self.assertIn('cp1252', printed)
        self.assertIn('Caf\u00e9', printed)
        self.assertEqual(code, 2)  # sales but no stock count

    def test_folders_skip_other_files_with_a_note(self):
        folder = os.path.join(self.tmp, 'drop')
        os.makedirs(os.path.join(folder, 'older'))
        shutil.copy(os.path.join(SAMPLE, 'products.csv'), folder)
        shutil.copy(os.path.join(SAMPLE, 'manifest.json'), folder)
        with open(os.path.join(folder, 'products.xlsx'), 'wb') as fh:
            fh.write(b'PK')
        notes = []
        files = I.gather([folder], notes)
        self.assertEqual([f['name'] for f in files], ['products.csv'])
        joined = ' '.join(notes)
        self.assertIn('older', joined)
        self.assertIn('manifest.json', joined)
        self.assertIn('as an Excel workbook', joined)


class PlanFileTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='order-day-planfile-')
        first = os.path.join(self.tmp, 'first')
        code, _, errors = run_cli('plan', SAMPLE, '--date', DATE, '--out', first)
        self.assertEqual(code, 0, errors)
        self.saved = os.path.join(first, 'plan.json')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_saved_plan_gives_the_same_orders(self):
        again = os.path.join(self.tmp, 'again')
        code, _, _ = run_cli('plan', '--plan-file', self.saved, '--out', again)
        self.assertEqual(code, 0)
        self.assertEqual(read(os.path.join(again, 'all-orders.csv')),
                         read(os.path.join(self.tmp, 'first', 'all-orders.csv')))

    def test_a_file_with_the_same_name_replaces_the_saved_one(self):
        folder = os.path.join(self.tmp, 'new')
        os.makedirs(folder)
        shutil.copy(os.path.join(MESSY, 'stock-wide-one-column-per-shop.csv'), os.path.join(folder, 'stock-count.csv'))
        extra = os.path.join(folder, 'notes-products.csv')
        shutil.copy(os.path.join(MESSY, 'products-other-columns.csv'), extra)
        out = os.path.join(self.tmp, 'out')
        code, printed, _ = run_cli('plan', '--plan-file', self.saved, os.path.join(folder, 'stock-count.csv'), extra,
                                   '--date', DATE, '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('replaces the copy saved in the plan file', printed)
        p = M.read_project(read(os.path.join(out, 'plan.json')))
        by_name = {f['name']: f['text'] for f in p['files']}
        self.assertEqual(len(by_name), 8)
        self.assertEqual(by_name['stock-count.csv'], read(os.path.join(folder, 'stock-count.csv')))
        self.assertIn('notes-products.csv', by_name)

    def test_settings_file_changes_the_plan(self):
        settings = os.path.join(self.tmp, 'settings.json')
        with open(settings, 'w') as fh:
            fh.write('{"serviceLevel": "80%", "categoryService": {"Fresh": 0.85}, "colour": "blue"}')
        out = os.path.join(self.tmp, 'lower')
        code, printed, _ = run_cli('plan', SAMPLE, '--date', DATE, '--settings', settings, '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('"colour"', printed)
        p = M.read_project(read(os.path.join(out, 'plan.json')))
        self.assertEqual(p['settings']['serviceLevel'], 0.8)
        self.assertEqual(p['settings']['categoryService'], {'Fresh': 0.85})
        self.assertNotIn('colour', p['settings'])


class WeeklyAndCheckTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='order-day-weekly-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_weekly_builds_the_history_and_plans_as_plan_does(self):
        folder = os.path.join(self.tmp, 'orders')
        os.makedirs(folder)
        for n in os.listdir(SAMPLE):
            shutil.copy(os.path.join(SAMPLE, n), folder)
        out = os.path.join(self.tmp, 'out')
        code, printed, errors = run_cli('weekly', folder, '--out', out)
        self.assertEqual(code, 0, errors)
        history = os.path.join(folder, 'history.csv')
        self.assertTrue(os.path.isfile(history))
        self.assertIn('Sales history', printed)
        self.assertIn('Four orders worth', printed)
        # planning from the merged history gives exactly the orders the original exports give
        self.assertEqual(read(os.path.join(out, 'all-orders.csv')), M.all_orders_csv(model_result([SAMPLE])))
        first = read(history)
        code, _, _ = run_cli('weekly', folder, '--out', out)
        self.assertEqual(code, 0)
        self.assertEqual(read(history), first)
        p = M.read_project(read(os.path.join(out, 'plan.json')))
        self.assertEqual(sorted(f['name'] for f in p['files']),
                         ['adjustments.csv', 'history.csv', 'products.csv', 'stock-count.csv', 'suppliers.csv'])

    def test_weekly_with_no_folder_is_a_friendly_error(self):
        code, _, errors = run_cli('weekly', os.path.join(self.tmp, 'nowhere'))
        self.assertEqual(code, 1)
        self.assertIn('is not a folder', errors)

    def test_check_reports_what_it_understood(self):
        code, printed, _ = run_cli('check', MESSY)
        self.assertEqual(code, 0)
        self.assertIn('separated by semicolons, headings on row 4', printed)
        self.assertIn('Could not read the quantity "two"', printed)
        self.assertIn('Stock count, one column per shop', printed)
        self.assertIn('Stock count, a pasted list', printed)
        self.assertIn('"Vanila fudge 150g" taken as Vanilla fudge 150g', printed)
        self.assertIn('"mystery jar of buttons"', printed)
        self.assertIn('Station Rd: in the sales', printed)
        self.assertIn('Not used: This does not look like a text or CSV file', run_cli(
            'check', os.path.join(MESSY, 'not-a-spreadsheet.bin'))[1])
        self.assertNotIn('\u2014', printed)

    def test_help_has_an_example_for_every_command(self):
        for command in ('plan', 'weekly', 'merge', 'backtest', 'check'):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                with self.assertRaises(SystemExit):
                    cli.build_parser().parse_args([command, '--help'])
            self.assertIn('Example:', out.getvalue())
            self.assertIn('python -m order_day ' + command, out.getvalue())


class SourceTest(unittest.TestCase):

    def test_no_em_dashes_in_the_companion(self):
        for folder in (os.path.join(COMPANION, 'order_day'), HERE):
            for n in os.listdir(folder):
                if n.endswith('.py'):
                    with open(os.path.join(folder, n), encoding='utf-8') as fh:
                        self.assertNotIn('\u2014', fh.read(), n)

    def test_no_external_addresses_in_the_report_template(self):
        with open(os.path.join(COMPANION, 'order_day', 'report.py'), encoding='utf-8') as fh:
            self.assertIsNone(re.search(r'https?:', fh.read()))


if __name__ == '__main__':
    unittest.main()


class GoodsInTest(unittest.TestCase):
    """goods-in checks a delivery against the order saved with a plan, or against an order CSV."""

    def test_from_a_plan_file_and_from_an_order_csv(self):
        tmp = tempfile.mkdtemp(prefix='order-day-goods-')
        code, printed, _ = run_cli('plan', SAMPLE, '--date', '2026-12-03', '--out', os.path.join(tmp, 'plan'))
        self.assertEqual(code, 0)
        note = os.path.join(ROOT, 'data', 'deliveries', 'delivery-note-tollgate.csv')
        code, printed, _ = run_cli('goods-in', '--plan', os.path.join(tmp, 'plan', 'plan.json'), '--supplier', 'tollgate',
                                    '--delivery', note, '--out', tmp, '--signature', 'Sam')
        self.assertEqual(code, 0, printed)
        flat = ' '.join(printed.split())
        self.assertIn('ask for a credit of \u00a358.80', flat)
        self.assertIn('Not delivered.', flat)
        self.assertIn('received 1 case.', flat)
        eml = read(os.path.join(tmp, 'delivery-tollgate-fudge-kitchen-2026-12-05.eml'))
        self.assertTrue(eml.startswith('To: orders@tollgate-fudge.example'))
        self.assertIn('Sam', eml)
        record = read(os.path.join(tmp, 'goods-in-tollgate-fudge-kitchen-2026-12-05.csv'))
        self.assertIn('missing', record)
        order_csv = [os.path.join(dp, f) for dp, _, fs in os.walk(os.path.join(tmp, 'plan')) for f in fs
                     if f.startswith('order-tollgate') and f.endswith('.csv')][0]
        code, printed2, _ = run_cli('goods-in', '--order', order_csv, '--delivery', note, '--out', os.path.join(tmp, 'b'))
        self.assertEqual(code, 0, printed2)
        self.assertIn('ask for a credit of \u00a358.80', ' '.join(printed2.split()))

    def test_problems_are_explained(self):
        tmp = tempfile.mkdtemp(prefix='order-day-goods-')
        code, printed, errors = run_cli('goods-in', '--delivery', os.path.join(ROOT, 'data', 'deliveries', 'delivery-note-tollgate.csv'))
        self.assertEqual(code, 1)
        self.assertIn('Say which order to check', printed + errors)
        code, _, _ = run_cli('plan', SAMPLE, '--date', '2026-12-03', '--out', os.path.join(tmp, 'plan'))
        code, printed, errors = run_cli('goods-in', '--plan', os.path.join(tmp, 'plan', 'plan.json'), '--delivery',
                                         os.path.join(ROOT, 'data', 'deliveries', 'delivery-note-tollgate.csv'))
        self.assertEqual(code, 1)
        self.assertIn('say which with --supplier', printed + errors)


class WorkbookAndBriefingsTest(unittest.TestCase):
    """plan also writes the order workbook and each shop's week."""

    def test_the_workbook_and_the_weeks(self):
        import zipfile
        tmp = tempfile.mkdtemp(prefix='order-day-book-')
        code, printed, _ = run_cli('plan', SAMPLE, '--date', '2026-12-03', '--out', tmp)
        self.assertEqual(code, 0, printed)
        book = os.path.join(tmp, 'orders-2026-12-03.xlsx')
        with zipfile.ZipFile(book) as z:
            self.assertIsNone(z.testzip())
            parts = {n: z.read(n).decode('utf-8') for n in z.namelist()}
        result = model_result([SAMPLE])
        self.assertEqual(parts, M.workbook_parts(result))
        sheets = M.xlsx_sheets(parts)['sheets']
        self.assertEqual([s['sheet'] for s in sheets], ['Orders', 'By supplier', 'Moves', 'Working'])
        for b in M.shop_briefings(result):
            self.assertEqual(read(os.path.join(tmp, 'week-' + M.slug(b['shop']) + '.txt')), b['text'])
        self.assertIn("Each shop's week", read(os.path.join(tmp, 'report.html')))
