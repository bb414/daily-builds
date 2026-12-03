"""The backtest: replaying past weeks at several spare-stock levels.

A tiny hand-made history where the right answer is plain: a steady seller that keeps
for a year (more spare stock means fewer empty shelves and nothing wasted) and a
fresh bun that keeps two days (more spare stock means more thrown away). The sample
is replayed too, to check it stays quick, and every run must give the same answer.
"""

import contextlib
import datetime
import io
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
for _p in (ROOT, COMPANION):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from order_day import backtest as B  # noqa: E402
from order_day import cli  # noqa: E402
from order_day import model as M  # noqa: E402

LEVELS = [0.85, 0.9, 0.95, 0.98]
FIRST = datetime.date(2026, 9, 21)
LAST = datetime.date(2026, 11, 29)


def poisson(rng, lam):
    """A Poisson draw (Knuth's method), so the history needs nothing outside the standard library."""
    limit = math.exp(-lam)
    k = 0
    p = 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def tiny_files(seed=5):
    """Ten weeks of sales for one shop: jam about 6 a day (a little lumpy), buns about 12 a day."""
    rng = random.Random(seed)
    lines = ['Date,Shop,SKU,Product,Units sold']
    d = FIRST
    while d <= LAST:
        lines.append(d.isoformat() + ',Corner Shop,JAM1,Steady jam,' + str(poisson(rng, rng.gammavariate(4, 1.5))))
        lines.append(d.isoformat() + ',Corner Shop,BUN1,Fresh bun,' + str(poisson(rng, 12)))
        d += datetime.timedelta(days=1)
    return {
        'sales.csv': '\n'.join(lines) + '\n',
        'products.csv': 'SKU,Product,Category,Supplier,Case size,Cost price,Shelf life (days)\n'
                        'JAM1,Steady jam,Jam,Jam Co,1,1.20,365\n'
                        'BUN1,Fresh bun,Bakery,Bakery,6,0.40,2\n',
        'suppliers.csv': 'Supplier,Order days,Lead time (days),Delivers to\n'
                         'Jam Co,Mon,2,Each shop\n'
                         'Bakery,Mon-Sat,1,Each shop\n',
    }


def tiny_data():
    read = [M.read_file(n, t, {}) for n, t in tiny_files().items()]
    return M.assemble(read)


def by_level(result, cat):
    return {level: t for level, t in B.figures(result, cat)}


def run_cli(*args):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


class TinyHistoryTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.data = tiny_data()
        cls.notes = []
        cls.result = B.run(cls.data, {}, LEVELS, 8, cls.notes)

    def test_it_replays_the_last_eight_weeks(self):
        r = self.result
        self.assertEqual(M.iso_day(r['end']), LAST.isoformat())
        self.assertEqual(r['end'] - r['start'] + 1, 56)
        self.assertEqual(r['categories'], ['Bakery', 'Jam'])
        self.assertEqual(self.notes, [])

    def test_a_steady_long_life_seller_meets_nearly_all_demand_at_95(self):
        jam = by_level(self.result, 'Jam')
        met = {lv: B.met_share(t) for lv, t in jam.items()}
        self.assertGreaterEqual(met[0.95], 0.97)
        self.assertGreater(met[0.95], met[0.85])
        for low, high in zip(LEVELS, LEVELS[1:]):
            self.assertGreaterEqual(met[high], met[low])
            self.assertGreaterEqual(jam[high]['heldUnits'], jam[low]['heldUnits'])
        self.assertTrue(all(t['wasteUnits'] == 0 for t in jam.values()))

    def test_a_two_day_fresh_line_wastes_more_at_higher_levels(self):
        bun = by_level(self.result, 'Bakery')
        self.assertGreater(bun[0.98]['wasteUnits'], bun[0.85]['wasteUnits'])
        self.assertGreater(bun[0.98]['wasteP'], bun[0.85]['wasteP'])
        for low, high in zip(LEVELS, LEVELS[1:]):
            self.assertGreaterEqual(bun[high]['wasteUnits'], bun[low]['wasteUnits'])
        # thrown-away stock is costed at the product's cost price (40p a bun)
        self.assertAlmostEqual(bun[0.98]['wasteP'], bun[0.98]['wasteUnits'] * 40)

    def test_each_level_is_replayed_as_the_settings_file_would_apply_it(self):
        # fresh lines are normally held at 90% at most, but a category's own level wins,
        # so the replay names every category: 98% must hold more buns than 90% does
        self.assertEqual(B.every_category(self.data, 0.98), {'Bakery': 0.98, 'Jam': 0.98})
        bun = by_level(self.result, 'Bakery')
        self.assertGreater(bun[0.98]['heldUnits'], bun[0.90]['heldUnits'])

    def test_every_sale_is_either_made_or_short(self):
        start, end = self.result['start'], self.result['end']
        demand = sum(q for m in self.data['sales'].values() for d, q in m.items() if start <= d <= end and q > 0)
        for _, t in B.figures(self.result):
            self.assertAlmostEqual(t['sold'] + t['short'], demand)

    def test_the_recommendations_follow_the_rule(self):
        recs = {c: (lv, s) for c, lv, s in B.recommendations(self.result, '\u00a3')}
        jam = by_level(self.result, 'Jam')
        lowest = min(lv for lv in LEVELS if B.met_share(jam[lv]) >= B.TARGET)
        self.assertEqual(recs['Jam'][0], lowest)
        self.assertTrue(recs['Jam'][1].startswith('Use ' + B.level_text(lowest) + ': it met'))
        self.assertIn('thr', recs['Bakery'][1])
        self.assertNotIn('\u2014', ' '.join(s for _, s in recs.values()))

    def test_two_runs_give_identical_answers(self):
        again = B.run(tiny_data(), {}, LEVELS, 8, [])
        self.assertEqual(B.table_csv(again), B.table_csv(self.result))
        self.assertEqual(B.recommendations(again, '\u00a3'), B.recommendations(self.result, '\u00a3'))


class CommandTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='order-day-backtest-')
        self.folder = os.path.join(self.tmp, 'files')
        os.makedirs(self.folder)
        for name, text in tiny_files().items():
            with open(os.path.join(self.folder, name), 'w', encoding='utf-8') as fh:
                fh.write(text)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_command_writes_the_table_and_the_settings(self):
        out = os.path.join(self.tmp, 'bt.csv')
        settings = os.path.join(self.tmp, 'settings.json')
        with open(settings, 'w') as fh:
            fh.write('{"signature": "Corner Shop"}')
        code, printed, errors = run_cli('backtest', self.folder, '--levels', '0.85,0.95', '--out', out,
                                        '--save-settings', settings)
        self.assertEqual(code, 0, errors)
        self.assertIn('What would have worked best', printed)
        self.assertIn('Jam: Use', printed)
        with open(out, encoding='utf-8', newline='') as fh:
            rows = M.parse_csv(fh.read())['rows']
        self.assertEqual(rows[0], B.COLUMNS)
        self.assertEqual([r[:2] for r in rows[1:]], [['85%', 'All products'], ['95%', 'All products'],
                                                     ['85%', 'Bakery'], ['95%', 'Bakery'],
                                                     ['85%', 'Jam'], ['95%', 'Jam']])
        with open(settings) as fh:
            saved = json.load(fh)
        self.assertEqual(saved['signature'], 'Corner Shop')
        self.assertEqual(set(saved['categoryService']), {'Bakery', 'Jam'})
        # the saved settings are ones plan accepts
        code, printed, errors = run_cli('plan', self.folder, '--settings', settings, '--out',
                                        os.path.join(self.tmp, 'p'))
        self.assertEqual(code, 2)  # no stock count in these files, so nothing to plan
        self.assertIn('Nothing to plan', errors)
        self.assertNotIn('is not one Order day knows', printed)

    def test_too_little_history(self):
        with open(os.path.join(self.folder, 'sales.csv'), 'w') as fh:
            fh.write('Date,Shop,Product,Units sold\n2026-11-28,Corner Shop,Steady jam,4\n'
                     '2026-11-29,Corner Shop,Steady jam,5\n')
        code, _, errors = run_cli('backtest', self.folder, '--out', os.path.join(self.tmp, 'bt.csv'))
        self.assertEqual(code, 2)
        self.assertIn('Not enough sales history', errors)

    def test_fewer_weeks_than_asked_when_the_history_is_short(self):
        code, printed, _ = run_cli('backtest', self.folder, '--weeks', '20', '--levels', '0.95',
                                   '--out', os.path.join(self.tmp, 'bt.csv'))
        self.assertEqual(code, 0)
        self.assertIn('Only 9 weeks can be replayed', printed)


class SampleTest(unittest.TestCase):

    def test_the_sample_replays_quickly(self):
        tmp = tempfile.mkdtemp(prefix='order-day-backtest-sample-')
        try:
            out = os.path.join(tmp, 'bt.csv')
            started = time.time()
            code, printed, errors = run_cli('backtest', os.path.join(ROOT, 'data', 'sample'), '--weeks', '8',
                                            '--levels', '0.85,0.9,0.95,0.98', '--out', out)
            took = time.time() - started
            self.assertEqual(code, 0, errors)
            self.assertLess(took, 60)
            with open(out, encoding='utf-8', newline='') as fh:
                rows = M.parse_csv(fh.read())['rows']
            self.assertEqual(len(rows), 1 + 4 * 8)  # all products and seven categories, at four levels
            for cat in ('Fresh', 'Fudge', 'Sweets'):
                self.assertIn(cat + ': Use', printed)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
