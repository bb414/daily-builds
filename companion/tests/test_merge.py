"""Merging overlapping till exports into one sales history.

Small exports are built in a temporary folder: two weekly till exports that share a
week (the later one has a refund the earlier one never saw, and spells a shop
differently), and a sheet with no shop column. Nothing may be counted twice, and
merging the history again must give the same file.
"""

import contextlib
import datetime
import io
import os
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
from order_day import history as H  # noqa: E402
from order_day import inputs as I  # noqa: E402
from order_day import model as M  # noqa: E402

PRODUCTS = [('JAM1', 'Strawberry jam 340g'), ('BUN1', 'Iced bun')]
REFUND_DAY = datetime.date(2026, 11, 12)


def units(shop, sku, day):
    """A made-up but fixed number sold: different for every shop, product and day."""
    return 1 + (len(shop) * 3 + len(sku) + day.toordinal() * (2 if sku == 'JAM1' else 5)) % 9


def days(first, last):
    d = first
    while d <= last:
        yield d
        d += datetime.timedelta(days=1)


def till_export(first, last, shops, refund=False):
    """A till export with one row per sale line, UK dates and a sale-or-refund column."""
    lines = ['Date,Store,SKU,Item,Receipt type,Quantity']
    for d in days(first, last):
        for shop, spelling in shops:
            for sku, name in PRODUCTS:
                lines.append(','.join([d.strftime('%d/%m/%Y'), spelling, sku, name, 'Sale', str(units(shop, sku, d))]))
        if refund and d == REFUND_DAY:
            lines.append(','.join([d.strftime('%d/%m/%Y'), 'High Street', 'JAM1', 'Strawberry jam 340g', 'Refund',
                                   '1']))
    return '\r\n'.join(lines) + '\r\n'


def run_cli(*args):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


def table(path):
    """{(date, shop, sku or product): units} from a merged history file."""
    out = {}
    with open(path, encoding='utf-8', newline='') as fh:
        rows = M.parse_csv(fh.read())['rows']
    assert rows[0] == H.HEADER, rows[0]
    for date, shop, sku, name, u in rows[1:]:
        key = (date, shop, sku or name)
        assert key not in out, 'two rows for ' + repr(key)
        out[key] = float(u)
    return out


class MergeTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='order-day-merge-')
        self.a = self.write('till-2-to-15-nov.csv', till_export(
            datetime.date(2026, 11, 2), datetime.date(2026, 11, 15),
            [('High Street', 'High Street'), ('Station', 'Station Rd')]))
        self.b = self.write('till-9-to-22-nov.csv', till_export(
            datetime.date(2026, 11, 9), datetime.date(2026, 11, 22),
            [('High Street', 'High Street'), ('Station', 'Station Road')], refund=True))
        lines = ['Date,Product,Units sold']
        for d in days(datetime.date(2026, 11, 16), datetime.date(2026, 11, 22)):
            lines.append(d.isoformat() + ',Iced bun,' + str(units('Market', 'BUN1', d)))
            lines.append(d.isoformat() + ',Fudge by weight (kg),0.25')
        self.c = self.write('market-hall-sales.csv', '\n'.join(lines) + '\n')
        self.history = os.path.join(self.tmp, 'history.csv')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
        return path

    def merged(self, *paths, **kw):
        read = I.read_all(I.gather(list(paths), []), M.parse_iso_day('2026-12-01'))
        return H.merge(read, **kw), read

    def test_shared_days_come_from_the_later_export_only(self):
        res, _ = self.merged(self.a, self.b)
        text = H.history_csv(res)
        path = self.write('out.csv', text)
        got = table(path)
        expected = {}
        for d in days(datetime.date(2026, 11, 2), datetime.date(2026, 11, 22)):
            for shop, canon in (('High Street', 'High Street'), ('Station', 'Station Rd')):
                for sku, _ in PRODUCTS:
                    expected[(d.isoformat(), canon, sku)] = units(shop, sku, d)
        # the refund that only the later export has is taken off, once
        expected[(REFUND_DAY.isoformat(), 'High Street', 'JAM1')] -= 1
        self.assertEqual(got, expected)
        # the two spellings of the station are one shop
        self.assertEqual(res['shops'], ['High Street', 'Station Rd'])

    def test_it_reports_where_each_shared_day_came_from(self):
        res, _ = self.merged(self.a, self.b)
        self.assertEqual(len(res['overlaps']), 2)
        for g in res['overlaps']:
            self.assertEqual(g['winner'], 'till-9-to-22-nov.csv')
            self.assertEqual(g['others'], ['till-2-to-15-nov.csv'])
            self.assertEqual(len(g['days']), 7)
            self.assertEqual(H.run_text(g['runs']), '9 to 15 Nov')
        high = next(g for g in res['overlaps'] if g['shop'] == 'High Street')
        self.assertEqual(high['otherUnits'][0] - high['winnerUnits'], 1)
        text = '\n'.join(H.describe(res))
        self.assertIn('late refunds or corrections', text)
        a = next(i for i in res['files'] if i['name'] == 'till-2-to-15-nov.csv')
        self.assertEqual((a['taken'], a['replaced']), (14, 14))

    def test_the_order_of_the_files_does_not_matter(self):
        one, _ = self.merged(self.a, self.b, self.c)
        two, _ = self.merged(self.c, self.b, self.a)
        self.assertEqual(H.history_csv(one), H.history_csv(two))

    def test_a_file_without_a_shop_column(self):
        res, read = self.merged(self.a, self.b, self.c)
        named = H.shop_names(read)[1]['market-hall-sales.csv']
        self.assertEqual(named, 'Market hall')  # the model names it after the file
        rows = [r for r in res['rows'] if r['shop'] == named]
        self.assertEqual(len(rows), 14)
        fudge = [r for r in rows if r['name'].startswith('Fudge')]
        self.assertTrue(all(H._units_text(r['qty']) == '0.25' for r in fudge))
        res, _ = self.merged(self.a, self.b, self.c, shop='Market Hall')
        self.assertIn('Market Hall', res['shops'])
        self.assertNotIn('Market hall', res['shops'])
        # --shop matching an existing shop puts the rows against it
        res, _ = self.merged(self.a, self.c, shop='station road')
        self.assertEqual(res['shops'], ['High Street', 'Station Rd'])

    def test_merging_into_the_history_again_changes_nothing(self):
        code, printed, errors = run_cli('merge', self.a, self.b, self.c, '--out', self.history)
        self.assertEqual(code, 0, errors)
        self.assertIn('Wrote', printed)
        with open(self.history, 'rb') as fh:
            first = fh.read()
        # next week: the same later export again, merged into the history
        code, printed, _ = run_cli('merge', self.b, '--out', self.history)
        self.assertEqual(code, 0)
        self.assertIn('already exists, so it is merged in too', printed)
        with open(self.history, 'rb') as fh:
            self.assertEqual(fh.read(), first)
        # and everything at once, with the history named as an input too
        code, _, _ = run_cli('merge', self.history, self.c, self.a, self.b, '--out', self.history)
        self.assertEqual(code, 0)
        with open(self.history, 'rb') as fh:
            self.assertEqual(fh.read(), first)
        # the history reads back as one clean sales file with every day once
        read = I.read_all(I.gather([self.history], []), None)[0]
        self.assertEqual(read['kind'], 'sales')
        self.assertEqual(read['rowsRead'], read['rowsUsed'])
        self.assertEqual(H.double_counted(I.read_all(I.gather([self.history], []), None)), [])

    def test_a_new_week_extends_the_history(self):
        run_cli('merge', self.a, '--out', self.history)
        later = till_export(datetime.date(2026, 11, 9), datetime.date(2026, 11, 29),
                            [('High Street', 'High Street'), ('Station', 'Station Rd')], refund=True)
        week = self.write('till-to-29-nov.csv', later)
        code, printed, _ = run_cli('merge', week, '--out', self.history)
        self.assertEqual(code, 0)
        got = table(self.history)
        self.assertEqual(got[('2026-11-12', 'High Street', 'JAM1')], units('High Street', 'JAM1', REFUND_DAY) - 1)
        self.assertIn(('2026-11-29', 'Station Rd', 'BUN1'), got)
        self.assertIn(('2026-11-02', 'High Street', 'BUN1'), got)
        self.assertIn('from till-to-29-nov.csv, not history.csv', printed)

    def test_fresh_starts_again(self):
        run_cli('merge', self.a, self.b, '--out', self.history)
        code, _, _ = run_cli('merge', self.c, '--out', self.history, '--fresh')
        self.assertEqual(code, 0)
        self.assertEqual(set(k[1] for k in table(self.history)), {'Market hall'})

    def test_double_counting_is_spotted_before_planning(self):
        read = I.read_all(I.gather([self.a, self.b], []), None)
        groups = H.double_counted(read)
        self.assertEqual([(g['shop'], len(g['days'])) for g in groups], [('High Street', 7), ('Station Rd', 7)])

    def test_no_sales_gives_exit_code_2(self):
        products = os.path.join(ROOT, 'data', 'sample', 'products.csv')
        code, _, errors = run_cli('merge', products, '--out', self.history)
        self.assertEqual(code, 2)
        self.assertIn('No sales found', errors)
        self.assertFalse(os.path.exists(self.history))


if __name__ == '__main__':
    unittest.main()
