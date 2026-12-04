"""The command line: each subcommand on the sample data and on bad input.

The commands run as `python -m section104` in a child process, the way a user
runs them, with the package found through PYTHONPATH."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import support
from support import M
from section104.loader import load_path

PRICES = ('Ticker,ISIN,Name,Price (GBP)\r\nLRKS,,Larkspur Systems Inc,72.10\r\nMGEI,GB00B4MGEI22,Meridian Global Equity Index Fund Acc,3.42\r\n'
          ',,Harbour Rail,610p\r\nBTC,,Bitcoin,"£71,250.00"\r\nETH,,Ether,1650\r\nKSMI,,Kestrel,$40\r\n')


def cli(*args, cwd=None, pythonpath=True):
    env = dict(os.environ)
    env.pop('SECTION104_DEBUG', None)
    if pythonpath:
        env['PYTHONPATH'] = support.COMPANION
    else:
        env.pop('PYTHONPATH', None)
    return subprocess.run([sys.executable, '-m', 'section104'] + [str(a) for a in args], capture_output=True, text=True,
                          encoding='utf-8', cwd=cwd, env=env, timeout=120)


class CliTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sample_run = M.run(support.sample_project(), support.AS_OF)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='s104-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, text):
        p = self.path(name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
        return p

    def read(self, *parts):
        with open(self.path(*parts), encoding='utf-8', newline='') as fh:
            return fh.read()

    def assertClean(self, res, code):
        """The expected exit status, and no Python traceback for the user."""
        self.assertEqual(res.returncode, code, 'exit status %d, expected %d\nstdout:\n%s\nstderr:\n%s' % (res.returncode, code, res.stdout, res.stderr))
        self.assertNotIn('Traceback', res.stderr + res.stdout)

    def copy_sample_csvs(self, folder):
        """Every CSV in the sample folder, its price list included, without the manifest."""
        os.makedirs(folder, exist_ok=True)
        for n in os.listdir(support.SAMPLE):
            if n.endswith('.csv'):
                shutil.copy(os.path.join(support.SAMPLE, n), folder)

    # ---- report ----

    def test_report_on_the_sample_folder(self):
        res = cli('report', support.SAMPLE, '--out', self.path('out'), cwd=self.tmp)
        self.assertClean(res, 0)
        run = self.sample_run
        expected = ['computation-%s.csv' % y for y in run.yearList] + ['summary-%s.txt' % y for y in run.yearList]
        expected += ['pool-ledger.csv', 'ledger.csv', 'reminders.ics', 'report.html']
        for name in expected:
            self.assertTrue(os.path.isfile(self.path('out', name)), name + ' was not written')
        # The files hold exactly what the model exports.
        self.assertEqual(self.read('out', 'computation-2025-26.csv'), M.computation_csv(run.match.disposals, '2025-26'))
        self.assertEqual(self.read('out', 'pool-ledger.csv'), M.pool_csv(run.match))
        self.assertEqual(self.read('out', 'ledger.csv'), M.ledger_csv(run.ledger, run.match))
        self.assertIn(',Income added to cost,MGEI,GB00B4MGEI22,', self.read('out', 'ledger.csv'))
        self.assertEqual(self.read('out', 'summary-2025-26.txt'), M.summary_text(run, '2025-26'))
        ics = self.read('out', 'reminders.ics')
        self.assertTrue(ics.startswith('BEGIN:VCALENDAR\r\n'))
        starts = [l.split(':')[1] for l in ics.split('\r\n') if l.startswith('DTSTART')]
        self.assertTrue(starts and all(d >= '20261204' for d in starts), starts)
        self.assertIn('Self Assessment deadline (2025-26)', ics)
        page = self.read('out', 'report.html')
        self.assertTrue(page.startswith('<!doctype html>'))
        for y in run.yearList:
            self.assertIn('id="y%s"' % y, page)
        for d in run.match.disposals:
            for m in d.matches:
                self.assertIn(M.explain_match(d, m).replace("'", '&#x27;'), page)
        self.assertNotIn('http://', page)
        self.assertNotIn('https://', page)
        self.assertNotIn('<script', page)
        self.assertNotIn('<link', page)
        self.assertNotIn(chr(0x2014), page)  # no em dash anywhere
        self.assertIn('Holdings now', page)
        self.assertIn('Problems', page)
        self.assertIn('Must report', res.stdout)
        self.assertIn('2025-26       4         £668.01          £628.21     -£39.80', res.stdout)
        self.assertIn("Your broker's own figure: £143.17</strong> (£79.28 more than here)", page)
        self.assertIn('<strong>Before you copy the figures:</strong> 10 of 11 checks clear', page)
        rd = M.readiness(run, '2025-26')
        self.assertIn('<strong>%s.</strong>' % rd['items'][1].title, page)
        self.assertIn('<h2 id="coverage">What your exports cover</h2>', page)
        self.assertIn('gia-main-2025-2026.csv <span class="muted small">(14 Apr 2025 to 16 Nov 2026, 24 trades)</span>', page)
        self.assertIn('Wrote %d files' % len(expected), res.stdout)
        # The model's headline leads both the screen summary (as plain text) and the page.
        head = M.headline(run, False)
        self.assertEqual(res.stdout.split('\n')[0],
                         'For your 2025-26 tax year, 12 sales come to a taxable gain of £1,577.46 and about £283.94 of tax, due by 31 January 2027.')
        self.assertIn('<h1>Capital gains report</h1><p class="headline">' + head + '</p>', page)

    def test_report_from_a_saved_project_file(self):
        project = support.sample_project()
        self.write('my-project.json', M.project_file(M.to_o(project)))
        res = cli('report', self.path('my-project.json'), '--as-of', support.AS_OF, '--out', self.path('out'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertEqual(self.read('out', 'ledger.csv'), M.ledger_csv(self.sample_run.ledger, self.sample_run.match))
        self.assertEqual(self.read('out', 'computation-2025-26.csv'), M.computation_csv(self.sample_run.match.disposals, '2025-26'))

    def test_report_options(self):
        res = cli('report', support.SAMPLE, '--year', '2024-25', '--income', '110,000', '--losses-before', '500', '--out', self.path('out'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('2024-25 (6 April 2024 to 5 April 2025):', res.stdout)
        project = support.sample_project()
        project['person'] = dict(project['person'], income=110000, lossesBefore=500)
        tax = M.run(project, support.AS_OF).years['2025-26'].tax.total
        self.assertIn(M.fmt_money(tax), res.stdout)
        res = cli('report', support.SAMPLE, '--year', '2030-31', '--out', self.path('out2'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('There are no figures for 2030-31', res.stderr)
        res = cli('report', support.SAMPLE, '--year', '2025-27', cwd=self.tmp)
        self.assertClean(res, 2)

    def test_report_runs_from_the_companion_folder_without_pythonpath(self):
        res = cli('report', support.SAMPLE, '--out', self.path('out'), cwd=support.COMPANION, pythonpath=False)
        self.assertClean(res, 0)
        self.assertTrue(os.path.isfile(self.path('out', 'report.html')))

    # ---- check ----

    def test_check_passes_on_the_sample(self):
        res = cli('check', support.SAMPLE, cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('Ready: no blocking problems', res.stdout)
        # The model's checklist for each year with sales, and the current year.
        for y in ['2023-24', '2024-25', '2025-26', '2026-27']:
            rd = M.readiness(self.sample_run, y)
            self.assertIn('%s (%s): %d of %d checks clear' % (y, self.sample_run.years[y].long, rd.ok, rd.total), res.stdout)
        self.assertIn('  [warn]  2 rows could not be read. Check they are not trades', res.stdout)
        self.assertIn('  [ok]    Every file was read. 11 files, 110 trades.', res.stdout)
        # The brokers' own figures differ, which is worth a warning but not a failure.
        self.assertIn("[warn] 2024-25: your brokers' own figures for 2 sales come to £119.32, but with HMRC's matching rules they come to £8.90, £110.42 less.",
                      res.stdout)
        self.assertIn('my-crypto-log.csv line 9: date "sometime in March" could not be read', res.stdout)

    def test_check_fails_on_the_messy_files(self):
        res = cli('check', support.MESSY, cwd=self.tmp)
        self.assertClean(res, 1)
        # A .csv that is really a broken zip is treated as a workbook, as the app does; the real workbook is read sheet by sheet.
        self.assertIn('saved-as-xlsx-by-mistake.csv could not be read (not a complete zip file). Save it as CSV and try again.', res.stdout)
        self.assertIn('broker-download (Transactions).csv line 7: a total or balance line', res.stdout)
        self.assertIn('empty.csv: The file is empty.', res.stdout)
        self.assertIn('  [block] 2 files could not be read. empty.csv: The file is empty.', res.stdout)
        self.assertIn('Not ready to file', res.stdout)

    def test_check_lists_missing_rates_and_shortfalls(self):
        self.write('in/trades.csv', 'Date,Type,Ticker,Quantity,Price,Currency\r\n2025-05-01,Buy,ABC,10,5,USD\r\n2025-06-01,Sell,XYZ,3,2,GBP\r\n')
        res = cli('check', self.path('in'), cwd=self.tmp)
        self.assertClean(res, 1)
        self.assertIn('1 May 2025  buy 10 ABC at 5 USD  (trades.csv line 2): no USD rate', res.stdout)
        self.assertIn('sold 3 more than your files show you holding', res.stdout)

    def test_check_says_how_to_give_income(self):
        # A gain of £10,000 in 2026-27, £7,000 of it taxable, and no income given.
        self.write('in/trades.csv', 'Date,Type,Ticker,Quantity,Price\r\n2025-05-01,Buy,GROW,10000,1\r\n2026-05-01,Sell,GROW,10000,2\r\n')
        hint = 'Here, give it with --income N (for example --income 34000).'
        res = cli('check', self.path('in'), '--as-of', support.AS_OF, cwd=self.tmp)
        self.assertClean(res, 0)
        flat = ' '.join(res.stdout.split())
        self.assertIn('[warn] No income given yet. Give your income for the year so the gain is split between the 18% and 24% rates. ' + hint, flat)
        res = cli('check', self.path('in'), '--as-of', support.AS_OF, '--income', '34000', cwd=self.tmp)
        self.assertClean(res, 0)
        flat = ' '.join(res.stdout.split())
        self.assertIn('[ok] Income given for the tax estimate. The estimate uses your basic rate band for 2026-27.', flat)
        self.assertNotIn('--income', res.stdout)

    def test_check_and_reconcile_fail_when_a_statement_disagrees(self):
        self.write('in/general-trades.csv', 'Date,Type,Ticker,Quantity,Price\r\n2025-05-01,Buy,ABC,10,5\r\n2025-06-01,Buy,DEF,4,2\r\n')
        self.write('in/general-positions-2025-07-01.csv', 'Ticker,Quantity\r\nABC,12\r\n')
        res = cli('check', self.path('in'), cwd=self.tmp)
        self.assertClean(res, 1)
        self.assertIn('ABC: statement 12, your files 10. The statement shows 2 more than your files', res.stdout)
        self.assertIn('1 statement that disagrees', res.stdout)
        res = cli('reconcile', self.path('in'), cwd=self.tmp)
        self.assertClean(res, 1)
        self.assertIn('DISAGREES', res.stdout)
        self.assertIn('Your files show 4 but the statement does not list it.', res.stdout)

    def test_folder_with_corrections_file_and_output_inside_it(self):
        folder = self.path('in')
        self.copy_sample_csvs(folder)
        # Without the opening position from the manifest, the Fenwick Water sale is short.
        res = cli('check', folder, '--as-of', support.AS_OF, cwd=self.tmp)
        self.assertClean(res, 1)
        self.assertIn('Fenwick Water plc, sale', res.stdout)
        with open(os.path.join(support.SAMPLE, 'manifest.json'), encoding='utf-8') as fh:
            man = json.load(fh)
        self.write('in/corrections.json', json.dumps({'manual': man['manual'], 'person': man['person']}))
        res = cli('check', folder, '--as-of', support.AS_OF, cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('Used manual, person from corrections.json', res.stdout)
        # The price list is read as a price list, not as a file that could not be read.
        self.assertIn('[ok]    Every file was read. 12 files, 110 trades.', res.stdout)
        self.assertNotIn('[block]', res.stdout)
        # A report written inside the folder is not read back in as input.
        res = cli('report', folder, '--as-of', support.AS_OF, '--out', os.path.join(folder, 'report'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('Read 12 files', res.stdout)
        res = cli('report', folder, '--as-of', support.AS_OF, '--out', os.path.join(folder, 'report'), cwd=self.tmp)
        self.assertIn('Read 12 files', res.stdout)
        self.assertIn('<td>prices-2026-12-04.csv</td><td>Price list</td>', self.read('in', 'report', 'report.html'))
        # harvest takes its prices from the price list in the folder, unless --prices gives others.
        res = cli('harvest', folder, '--as-of', support.AS_OF, '--out', self.path('h.csv'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('Prices from prices-2026-12-04.csv (give --prices to use others).', res.stdout)
        self.assertEqual(M.parse_csv(self.read('h.csv')).rows[1].cells[:6], ['Larkspur Systems Inc', 'LRKS', '', '353', '67.87', '63.16'])
        self.write('other.csv', 'Ticker,Price\r\nLRKS,70\r\n')
        res = cli('harvest', folder, '--as-of', support.AS_OF, '--prices', self.path('other.csv'), '--out', self.path('h.csv'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('(--prices), not from prices-2026-12-04.csv.', res.stdout)
        self.assertNotIn('Prices from', res.stdout)
        rows = {r.cells[1]: r.cells for r in M.parse_csv(self.read('h.csv')).rows[1:]}
        self.assertEqual((rows['LRKS'][5], rows['HBRL'][5]), ('70.00', ''))

    # ---- harvest ----

    def test_harvest_with_prices(self):
        self.write('prices.csv', PRICES)
        res = cli('harvest', support.SAMPLE, '--prices', self.path('prices.csv'), '--fee', '5', '--pct', '0.1', '--out', self.path('h.csv'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('allowance left £2,582.96', res.stdout)
        self.assertIn('line 7 (KSMI): the price is not in pounds', res.stdout)
        self.assertIn('share-plan release around 15 Dec 2026', res.stdout)
        rows = M.parse_csv(self.read('h.csv')).rows
        self.assertEqual(rows[0].cells[:3], ['Holding', 'Ticker', 'ISIN'])
        held = [h for h in self.sample_run.holdings if h.qty > 1e-9]
        self.assertEqual(len(rows) - 1, len(held))
        by_name = {r.cells[0]: r.cells for r in rows[1:]}
        lrks = by_name['Larkspur Systems Inc']
        self.assertEqual(lrks[14], '2027-01-04')               # safe to buy again from
        self.assertTrue(float(lrks[13]) < float(lrks[9]))      # the release would cut the gain
        self.assertIn('loss', by_name['ETH'][15])
        # With a smaller target, fewer shares.
        res = cli('harvest', support.SAMPLE, '--prices', self.path('prices.csv'), '--target', '100', '--out', self.path('h2.csv'), cwd=self.tmp)
        self.assertClean(res, 0)
        rows = {r.cells[0]: r.cells for r in M.parse_csv(self.read('h2.csv')).rows[1:]}
        h = [x for x in held if x.name == 'Harbour Rail plc'][0]
        expected = M.shares_for_gain(h, 6.10, 100, 0, 0)
        self.assertEqual(rows['Harbour Rail plc'][7], M.num_q(expected.qty))

    def test_harvest_with_the_sample_prices(self):
        # As the main README runs it, from the repository root with relative paths.
        res = cli('harvest', 'data/sample', '--prices', 'data/sample/prices-2026-12-04.csv', '--out', self.path('harvest.csv'), cwd=support.ROOT)
        self.assertClean(res, 0)
        # The prices file sits in the sample folder, but only the files in manifest.json are read as exports.
        self.assertIn('Read the 11 files listed in manifest.json.', res.stdout)
        self.assertEqual(sorted(f.name for f in load_path(support.SAMPLE).project.files), sorted(f['name'] for f in support.sample_project()['files']))
        self.assertIn('allowance left £2,582.96', res.stdout)
        self.assertNotIn('not in pounds', res.stdout)
        rows = {r.cells[1]: r.cells for r in M.parse_csv(self.read('harvest.csv')).rows[1:]}
        self.assertEqual(sorted(rows), ['BTC', 'ETH', 'HBRL', 'KSMI', 'LRKS', 'MGEI'])
        # Larkspur and the fund are below their average cost; a release and a monthly purchase fall within 30 days.
        self.assertEqual(rows['LRKS'][9], '-1661.41')
        self.assertEqual(rows['LRKS'][12], 'share-plan release around 15 Dec 2026')
        self.assertEqual(rows['MGEI'][12], 'regular purchase around 16 Dec 2026')
        self.assertEqual(rows['LRKS'][7], '')
        # Each holding at a gain fits within the allowance on its own: sell all of it, for the price less the pool's cost.
        held = {h.ticker: h for h in self.sample_run.holdings if h.qty > 1e-9}
        for tk, price in (('ETH', 2450), ('BTC', 71000), ('KSMI', 43.61), ('HBRL', 5.35)):
            with self.subTest(holding=tk):
                h = held[tk]
                self.assertEqual(rows[tk][10], 'Yes')
                self.assertEqual(rows[tk][7], M.num_q(h.qty))
                self.assertEqual(rows[tk][8], '%.2f' % M.r2(h.qty * price))
                self.assertEqual(float(rows[tk][9]), M.r2(M.r2(h.qty * price) - h.cost))
        self.assertEqual([rows[tk][9] for tk in ('ETH', 'BTC', 'KSMI', 'HBRL')], ['321.56', '2388.78', '1758.19', '38.36'])
        self.assertNotIn('Prices from', res.stdout)
        # Without --prices, the price list beside the manifest (which does not list it) gives the same prices.
        res = cli('harvest', 'data/sample', '--out', self.path('harvest-2.csv'), cwd=support.ROOT)
        self.assertClean(res, 0)
        self.assertIn('Prices from prices-2026-12-04.csv (give --prices to use others).', res.stdout)
        self.assertEqual(self.read('harvest-2.csv'), self.read('harvest.csv'))

    def test_harvest_bad_prices(self):
        res = cli('harvest', support.SAMPLE, '--prices', self.path('nope.csv'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('Could not open the prices file', res.stderr)
        self.write('bad-prices.csv', 'Something,Else\r\n1,2\r\n')
        res = cli('harvest', support.SAMPLE, '--prices', self.path('bad-prices.csv'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('needs a header row', res.stderr)
        # No --prices and no price list among the files.
        self.write('in/trades.csv', 'Date,Type,Ticker,Quantity,Price\r\n2025-01-06,Buy,ABC,10,1\r\n')
        res = cli('harvest', self.path('in'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn("harvest needs today's prices: give --prices", res.stderr)
        # A price list with no prices for the holdings.
        self.write('in/px.csv', 'Ticker,Price\r\nZZZ,5\r\n')
        res = cli('harvest', self.path('in'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('None of the prices in px.csv are for your holdings. Give the prices with --prices', res.stderr)

    # ---- merge ----

    def test_merge(self):
        # As the main README runs it, from the repository root, into a folder that does not exist yet.
        res = cli('merge', 'data/sample', '--out', self.path('merged', 'ledger.csv'), cwd=support.ROOT)
        self.assertClean(res, 0)
        self.assertEqual(self.read('merged', 'ledger.csv'), M.ledger_csv(self.sample_run.ledger, self.sample_run.match))
        self.assertIn('Removed as duplicates (7):', res.stdout)
        self.assertIn('my-crypto-log.csv line 8', res.stdout)
        self.assertIn('3 trades in tax-free accounts', res.stdout)

    # ---- reconcile ----

    def test_reconcile(self):
        res = cli('reconcile', support.SAMPLE, cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('gia-main-positions-2026-11-30.csv, for Trading 212 general account, as at 30 November 2026: agrees', res.stdout)
        res = cli('reconcile', os.path.join(support.MESSY, 'us-dates-signed-quantities.csv'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('No holdings statement was found', res.stderr)

    # ---- Bad input ----

    def test_missing_empty_and_unreadable_input(self):
        res = cli('report', self.path('no-such-folder'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('There is no file or folder called', res.stderr)
        os.makedirs(self.path('empty'))
        res = cli('check', self.path('empty'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('There are no .csv, .txt or .xlsx files', res.stderr)
        # A file that cannot be opened: a link to a file that is not there.
        os.makedirs(self.path('broken'))
        os.symlink(self.path('missing.csv'), self.path('broken', 'gone.csv'))
        res = cli('check', self.path('broken'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('None of the files could be read: gone.csv could not be opened', res.stderr)
        self.write('broken/trades.csv', 'Date,Type,Ticker,Quantity,Price\r\n2025-05-01,Buy,ABC,10,5\r\n')
        res = cli('check', self.path('broken'), cwd=self.tmp)
        self.assertClean(res, 1)
        self.assertIn('gone.csv could not be opened', res.stdout)
        res = cli('report', self.path('broken', 'gone.csv'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('a link to something that is not there', res.stderr)

    def test_bad_project_files_and_options(self):
        self.write('bad.json', '{not json')
        res = cli('report', self.path('bad.json'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('is not valid JSON', res.stderr)
        self.write('other.json', '{"kind": "something-else", "files": []}')
        res = cli('report', self.path('other.json'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('not a Section 104 project file', res.stderr)
        res = cli('report', support.SAMPLE, '--as-of', '2026-02-30', cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('is not a date', res.stderr)
        res = cli('report', support.SAMPLE, '--income', 'lots', cwd=self.tmp)
        self.assertClean(res, 2)
        res = cli(cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('report', res.stdout)

    def test_a_single_csv_and_a_spreadsheet_saved_as_csv(self):
        res = cli('report', os.path.join(support.MESSY, 'unknown-columns.csv'), '--as-of', support.AS_OF, '--out', self.path('out'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('Read 1 file: 0 trades, 0 sales', res.stdout)
        self.assertIn('1 must be fixed', res.stdout)
        # Prices headed Price (USD) need a rate before they count.
        res = cli('check', os.path.join(support.MESSY, 'us-dates-signed-quantities.csv'), '--as-of', support.AS_OF, cwd=self.tmp)
        self.assertClean(res, 1)
        self.assertIn('6 Jan 2025  buy 20 OSTR at 7.93 USD  (us-dates-signed-quantities.csv line 2): no USD rate', res.stdout)
        res = cli('check', os.path.join(support.MESSY, 'saved-as-xlsx-by-mistake.csv'), cwd=self.tmp)
        self.assertClean(res, 2)
        self.assertIn('could not be read (not a complete zip file). Save it as CSV', res.stderr)
        res = cli('report', os.path.join(support.MESSY, 'broker-download.xlsx'), '--as-of', support.AS_OF, '--out', self.path('xl'), cwd=self.tmp)
        self.assertClean(res, 0)
        self.assertIn('Read 2 files: 3 trades, 1 sales', res.stdout)
        self.assertIn('<td>broker-download (Transactions).csv</td><td class="n">7</td>', self.read('xl', 'report.html'))


if __name__ == '__main__':
    unittest.main()
