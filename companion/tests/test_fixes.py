"""Each fix made to the model, checked with figures worked out by hand.

Every check runs on the Python port and, when Node is installed, on the
JavaScript model too, so both sides of the agreement are tied to the same
expected answers. The projects are in edge_projects.fix_projects()."""

import unittest

import support
from support import M
import edge_projects

NODE_SCRIPT = r"""
const out = {};
input.forEach(function (item) {
  const r = S.run(item.project, { asOf: item.asOf });
  out[item.label] = { run: r, ledger: S.ledgerCSV(r.ledger), pool: S.poolCSV(r.match), computation: S.computationCSV(r.match.disposals),
    headline: S.headline(r, false) };
});
process.stdout.write(JSON.stringify(out));
"""


class FixesTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        projects = edge_projects.fix_projects()
        py = {}
        for label, p in projects:
            r = M.run(p, support.AS_OF)
            py[label] = {'run': support.as_json(r), 'ledger': M.ledger_csv(r.ledger), 'pool': M.pool_csv(r.match),
                         'computation': M.computation_csv(r.match.disposals), 'headline': M.headline(r, False)}
        cls.sides = [('Python', py)]
        if support.node_available():
            js = support.run_node(NODE_SCRIPT, [{'label': l, 'project': p, 'asOf': support.AS_OF} for l, p in projects])
            cls.sides.append(('JavaScript', js))

    def each(self, label):
        """(side, result) for every model available; result['run'] is the run as JSON."""
        return [(side, results[label]) for side, results in self.sides]

    @staticmethod
    def read(res, name):
        return [r for r in res['run']['reads'] if r['name'] == name][0]

    @staticmethod
    def holding(res, asset):
        return [h for h in res['run']['holdings'] if h['asset'] == asset][0]

    @staticmethod
    def trade(res, file, line):
        return [t for t in res['run']['ledger']['trades'] if t['file'] == file and t['line'] == line][0]

    def test_a_lone_carriage_return_ends_a_row(self):
        for side, res in self.each('fix-cr-line-ends'):
            with self.subTest(model=side):
                self.assertEqual([(t['line'], t['kind']) for t in self.read(res, 'mac.csv')['txns']], [(2, 'buy'), (3, 'sell')])
                # Inside quotes a lone CR is part of the cell but still counts as a line.
                self.assertEqual([t['line'] for t in self.read(res, 'mac-quoted.csv')['txns']], [2, 4])
                sale = res['run']['match']['disposals'][0]
                self.assertEqual((sale['date'], sale['proceeds'], sale['gain']), ('2025-02-05', 10, 2.5))

    def test_hmrc_monthly_rates_and_currencies_in_the_next_column(self):
        for side, res in self.each('fix-hmrc-rates'):
            with self.subTest(model=side):
                rates = self.read(res, 'hmrc-monthly-rates.csv')
                self.assertEqual((rates['kind'], rates['rateCount'], rates['currencies']), ('rates', 6, ['USD', 'EUR']))
                # $131.03 on 10 February 2025 at HMRC's February rate of 1.3103 is £100.
                t = self.trade(res, 'usd.csv', 2)
                self.assertEqual((t['ccy'], t['gbpGross'], t['fxUsed']), ('USD', 100, 1.3103))
                # Price, ,Fee, : the currency of each sits in the unnamed column after it (USD, then GBP).
                t = self.trade(res, 'ccy-after.csv', 2)
                self.assertEqual((t['ccy'], t['gbpGross'], t['gbpFees']), ('USD', 100, 1))
                self.assertEqual(self.holding(res, 'T:XYZ')['cost'], 101)
                # Price (USD) in a heading: the September sale has no rate, so it blocks.
                self.assertEqual(res['run']['counts']['blocks'], 1)

    def test_a_column_mapping_reads_a_layout_it_does_not_know(self):
        for side, res in self.each('fix-mapping'):
            with self.subTest(model=side):
                r = self.read(res, 'unknown-columns.csv')
                self.assertEqual((r['layout'], len(r['txns']), r.get('error')), ('generic', 2, None))
                sale = [d for d in res['run']['match']['disposals'] if d['asset'] == 'T:HBRL'][0]
                # Bought 10 at £4.10, sold 10 at £4.40.
                self.assertEqual((sale['date'], sale['proceeds'], sale['allowable'], sale['gain']), ('2025-05-09', 44, 41, 3))
                # The European export names each value's currency in the column after it.
                t = self.trade(res, 'european.csv', 2)
                self.assertEqual((t['ccy'], t['gbpGross'], t['gbpFees']), ('USD', M.r2(40 * 87.02 / 1.3096), 2))

    def test_trading_212_price_and_old_total_columns(self):
        for side, res in self.each('fix-t212'):
            with self.subTest(model=side):
                old = self.read(res, 't212-old.csv')
                self.assertEqual(old['skipped'], [])
                self.assertEqual([(t['qty'], t['gbpGross']) for t in old['txns']], [(300, 1361.39)])
                # No total: 10 at 250p is £25; 5 at $20 at 1.25 dollars to the pound is £80.
                self.assertEqual([(t['ccy'], t['gbpGross']) for t in self.read(res, 't212-price-only.csv')['txns']], [('GBP', 25), ('USD', 80)])
                # A split's two lines make one split, on the line of its "Stock split open" row: 26 shares became 104.
                split = self.read(res, 't212-split.csv')['txns'][0]
                self.assertEqual((split['kind'], split['ratio'], split['line'], split['note']), ('split', 4, 3, 'Stock split: 26 shares became 104'))
                self.assertIn(',4:1,Trading 212 general account,t212-split.csv line 3\r\n', res['ledger'])

    def test_split_and_purchase_on_the_same_day(self):
        for side, res in self.each('fix-split-day'):
            with self.subTest(model=side):
                # 100 doubled to 200, plus 10 bought that day: 210, as the statement says.
                rows = res['run']['reconcile'][0]['rows']
                self.assertEqual([(x['name'], x['statement'], x['files'], x['ok']) for x in rows], [('ABC', 210, 210, True), ('USDF', 10, 10, True)])
                h = self.holding(res, 'T:ABC')
                self.assertEqual((h['qty'], h['cost']), (210, 105))
                lines = res['ledger'].split('\r\n')
                self.assertTrue(lines[2].startswith('2024-06-03,Split,') and lines[3].startswith('2024-06-03,Buy,'), lines[2:4])

    def test_fees_in_pounds_and_in_the_trade_currency_are_both_kept(self):
        for side, res in self.each('fix-split-day'):
            with self.subTest(model=side):
                # $1,000 at 1.27 is £787.40; fees are £2 plus $5 / 1.27 = £5.94.
                t = self.trade(res, 'split-day.csv', 5)
                self.assertEqual((t['gbpGross'], t['gbpFees'], t['feesGbp'], t['fees']), (787.4, 5.94, 2, 5))
                self.assertEqual(self.holding(res, 'T:USDF')['cost'], 793.34)

    def test_duplicates_are_dropped_only_within_one_source(self):
        expected = {'fix-dup-same-account': (1, 10), 'fix-dup-two-accounts': (0, 20), 'fix-dup-hand-log': (1, 10), 'fix-dup-keep': (0, 20)}
        for label, (dups, qty) in sorted(expected.items()):
            for side, res in self.each(label):
                with self.subTest(model=side):
                    self.assertEqual((label, len(res['run']['ledger']['duplicates']), self.holding(res, 'I:GB00BHRBR106')['qty']), (label, dups, qty))

    def test_numbers_in_the_csv_files(self):
        for side, res in self.each('fix-split-day'):
            with self.subTest(model=side):
                self.assertIn(',100,1,100.00,0.00,', res['ledger'])
                self.assertIn(',10,78.74,787.40,5.94,', res['ledger'])
        for side, res in self.each('fix-mapping'):
            with self.subTest(model=side):
                self.assertTrue(res['computation'].split('\r\n')[1].startswith('1,'))
                self.assertIn(',Sold,-10,-10,', res['pool'])
                self.assertNotIn("'-", res['pool'])
        # Text that a spreadsheet would run as a formula is still guarded.
        self.assertEqual([M.csv_cell(v, True) for v in ['-12.5', '-7', '=1+1', '-x', '+44 20', '@sum']], ['-12.5', '-7', "'=1+1", "'-x", "'+44 20", "'@sum"])

    def test_headline_sentence(self):
        due = '<span class="due">due by 31 January 2027</span>'
        expected = {
            # 1,000 bought at £10; two sales of 500 at £30 make £20,000, less the £3,000 allowance; no income given.
            'fix-headline-no-income': 'For your 2025-26 tax year, 2 sales come to a taxable gain of <strong>£17,000.00</strong>, to report ' + due + '.',
            # Two sales of 500 at £15 make £5,000: over the allowance, but £2,000 of the £4,000 earlier losses cover the rest.
            'fix-headline-losses': 'For your 2025-26 tax year, 2 sales must be reported ' + due + ', though losses from earlier years leave <strong>no tax</strong> to pay.',
            'fix-mapping': 'For your 2025-26 tax year, 2 sales make a net loss of <strong>£652.11</strong> to claim and carry forward.',
            'fix-t212': 'Load your broker exports and every sale is matched the way HMRC matches them, ready for your Self Assessment return.',
        }
        for label, text in sorted(expected.items()):
            for side, res in self.each(label):
                with self.subTest(model=side, project=label):
                    self.assertEqual(res['headline'], text)

    def test_a_constructor_heading_is_not_a_known_column(self):
        for side, res in self.each('fix-constructor'):
            with self.subTest(model=side):
                self.assertTrue(self.read(res, 'constructor.csv')['error'].startswith('No header row found'))
        self.assertEqual(M.name_tokens('Constructor Group plc'), ['constructor', 'group'])


if __name__ == '__main__':
    unittest.main()
