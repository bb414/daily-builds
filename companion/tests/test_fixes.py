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
  out[item.label] = { run: r, ledger: S.ledgerCSV(r.ledger, r.match), pool: S.poolCSV(r.match), computation: S.computationCSV(r.match.disposals),
    headline: S.headline(r, false),
    summaries: Object.fromEntries(r.yearList.map(function (y) { return [y, S.summaryText(r, y)]; })),
    readiness: Object.fromEntries(r.yearList.map(function (y) { return [y, S.readiness(r, y)]; })) };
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
            py[label] = {'run': support.as_json(r), 'ledger': M.ledger_csv(r.ledger, r.match), 'pool': M.pool_csv(r.match),
                         'computation': M.computation_csv(r.match.disposals), 'headline': M.headline(r, False),
                         'summaries': {y: M.summary_text(r, y) for y in r.yearList},
                         'readiness': {y: support.as_json(M.readiness(r, y)) for y in r.yearList}}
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
            'fix-headline-no-income': 'For your 2025-26 tax year, 2 sales come to a taxable gain of <strong>£17,000.00</strong>, to report <span class="due">by 31 January 2027</span>.',
            # Two sales of 500 at £15 make £5,000: over the allowance, but £2,000 of the £4,000 earlier losses cover the rest.
            'fix-headline-losses': 'For your 2025-26 tax year, 2 sales must be reported ' + due + ', though losses from earlier years leave <strong>no tax</strong> to pay.',
            # 10,000 bought at £1 and sold at £2 in May 2026: £10,000, less the £3,000 allowance; no income given.
            'fix-plan-regular': 'For your 2026-27 tax year, 1 sale comes to a taxable gain of <strong>£7,000.00</strong>, to report <span class="due">by 31 January 2028</span>.',
            'fix-mapping': 'For your 2025-26 tax year, 2 sales make a net loss of <strong>£652.11</strong> to claim and carry forward.',
            'fix-t212': 'Load your broker exports and every sale is matched the way HMRC matches them, ready for your Self Assessment return.',
        }
        for label, text in sorted(expected.items()):
            for side, res in self.each(label):
                with self.subTest(model=side, project=label):
                    self.assertEqual(res['headline'], text)

    def income_entries(self, res):
        return [(e['date'], e['cost']) for k in res['run']['match']['byAsset'] for e in res['run']['match']['byAsset'][k]['ledger'] if e['what'] == 'income']

    def test_accumulation_income_from_files(self):
        for side, res in self.each('fix-income-file'):
            with self.subTest(model=side):
                # 2.5p a unit on 1,000 units on 10 April 2025 is £25; the trades file adds £12.50 on 2 May;
                # on 1 December 2023 no units were held yet, so nothing is added; the Income class row is not income added to cost.
                self.assertEqual(sorted(self.income_entries(res)), [('2023-12-01', 0), ('2025-04-10', 25), ('2025-05-02', 12.5)])
                self.assertEqual(len(res['run']['ledger']['duplicates']), 1)      # the same distribution in two files
                d = res['run']['match']['disposals'][0]
                self.assertEqual((d['allowable'], d['gain']), (1037.5, 162.5))    # £1,000 + £25 + £12.50 against £1,200
                self.assertEqual(res['run']['years']['2025-26']['accIncome'], 37.5)
                # The duplicate kept is the copy, as its file name sorts first.
                self.assertIn('2025-04-10,Income added to cost,,GB00B0000009,Accumulator Fund Acc,,,25.00,,,,fund-distributions-copy.csv line 2\r\n', res['ledger'])
                self.assertNotIn('2023-12-01,Income added', res['ledger'])
                r = self.read(res, 'fund-distributions.csv')
                self.assertEqual((r['layout'], r['cash'], len(r['txns'])), ('income', 1, 2))

    def test_accumulation_income_typed_in(self):
        for label, gain in [('fix-income-manual-total', 175), ('fix-income-manual-per-unit', 169)]:
            for side, res in self.each(label):
                with self.subTest(model=side, project=label):
                    # 1,000 bought at £1 and sold at £1.20: £200, less £25 typed as a total, or 3.1p a unit on 1,000 units (£31).
                    self.assertEqual(res['run']['match']['disposals'][0]['gain'], gain)
        for side, res in self.each('fix-income-manual-per-unit'):
            with self.subTest(model=side):
                self.assertIn('Fund income 2 needs a holding, a date and an amount.', [p['text'] for p in res['run']['problems']])
        for side, res in self.each('fix-income-manual-total'):
            with self.subTest(model=side):
                # Income in 2024-25, a year with no sales, still has a year to show in.
                self.assertEqual(res['run']['years']['2024-25']['accIncome'], 25)

    def test_share_exchanges(self):
        for side, res in self.each('fix-exchange'):
            with self.subTest(model=side):
                # 100 OLD for £200 became 50 NEW; selling 30 NEW takes 30/50 of £200 = £120 against £45.
                d = res['run']['match']['disposals'][0]
                self.assertEqual((d['asset'], d['short'], d['allowable'], d['gain']), ('T:NEW', 0, 120, -75))
                self.assertIn('OLD became NEW on 6 Jan 2025: one pool, as you entered.', [x['text'] for x in res['run']['ledger']['decisions']])
                problems = [p['text'] for p in res['run']['problems']]
                self.assertIn('Share exchange 2 needs the old holding, a date and a ratio.', problems)
                self.assertIn('LATE has trades on or before the exchange date, which the ratio would scale too. Check the exchange.', problems)
                ex = [e for e in res['run']['match']['byAsset']['T:NEW']['ledger'] if e['what'] == 'exchange'][0]
                self.assertEqual(ex['note'], 'OLD exchanged for NEW, 0.5 new for each old. The pool keeps its cost and now holds 50.')
                # A change of name at 1 for 1 is not written to the ledger; the 0.5 exchange is.
                self.assertIn('2025-01-06,Split,NEW,,NEW,,,,,0.5:1,,Corrections line 1\r\n', res['ledger'])
                self.assertNotIn(',Split,RNW,', res['ledger'])
                self.assertEqual((self.holding(res, 'T:RNW')['qty'], self.holding(res, 'T:RNW')['cost']), (10, 50))
                self.assertEqual(self.holding(res, 'T:LATE')['qty'], 30)    # the earlier LATE purchase was scaled too, as warned

    def test_brokers_own_figures(self):
        expected = {
            # Trading 212's Result of £40 leaves out the £2.50 stamp duty on 100 bought for £500: 40 of them cost £201, so £39 here.
            'I:GB00BHRBR106': (39, 40, ['£1.00 comes from dealing costs and stamp duty counted as allowable costs.']),
            # IBKR's $198 at the sale day's 1.35 is £146.67; here the purchase is £800.80 at 1.25 and the sale £888.89 less £0.74.
            'T:OSTR': (87.35, 146.67, ["£59.32 comes from each purchase turned into pounds at its own day's rate, where a broker often uses one rate; "
                                       'dealing costs and stamp duty counted as allowable costs.']),
            # A Realised P/L column in dollars: $300 at 1.35 is £222.22; here $1,000 at 1.25 and $1,300 at 1.35 make £162.96.
            'T:XYZ': (162.96, 222.22, ["£59.26 comes from each purchase turned into pounds at its own day's rate, where a broker often uses one rate."]),
            # A Realised P/L (£) column: 20 of the 50 sold are matched with the purchase 19 days later at £2.50 (£50) and 30 come from
            # the pool at £2.05 (£61.50), against £102.50 from the pool alone; the £5 fees on each side make up the rest.
            'T:ABC': (33.5, 47.5, ['The same-day and 30-day rules move £9.00 off this sale: a broker matches every sale with its average cost.',
                                   '£5.00 comes from dealing costs and stamp duty counted as allowable costs.']),
            # EUR 6 at the one rate typed in, 1.2, is £5: the same as here.
            'T:EURX': (5, 5, ["The same as your broker's figure, give or take rounding."]),
            # CHF 5 with no franc rate: no broker figure for the sale.
            'T:CHFX': (5, None, None),
        }
        for side, res in self.each('fix-broker'):
            with self.subTest(model=side):
                got = {d['asset']: (d['gain'], d.get('broker'), (d.get('brokerWhy') or {}).get('reasons')) for d in res['run']['match']['disposals']}
                self.assertEqual(got, expected)
                self.assertEqual(res['run']['years']['2025-26']['brokerCheck'], {'sales': 5, 'broker': 461.39, 'ours': 327.81, 'diff': -133.58})
                lines = res['computation'].split('\r\n')
                self.assertTrue(lines[0].endswith(",Accounts,Broker's own figure (GBP)"))
                self.assertTrue(lines[1].endswith(',pl-dollars,') and lines[2].endswith(',pl-dollars,5.00'), lines[1:3])

    def test_a_constructor_heading_is_not_a_known_column(self):
        for side, res in self.each('fix-constructor'):
            with self.subTest(model=side):
                self.assertTrue(self.read(res, 'constructor.csv')['error'].startswith('No header row found'))
        self.assertEqual(M.name_tokens('Constructor Group plc'), ['constructor', 'group'])

    def test_own_layout_files_are_named_after_the_file(self):
        acct = lambda label, typ, src: {'label': label, 'type': typ, 'source': src, 'taxFree': typ != 'GIA'}
        expected = {
            # Every row says Main dealing ('dealing' is a general account) or Family pension (a pension), and the file names say
            # nothing: the column sets the type, and each file is an account named after the file.
            'export_from_2025-01-01_to_2025-12-31.csv': acct('export_from_2025-01-01_to_2025-12-31', 'GIA', 'the account column'),
            'family.csv': acct('family SIPP', 'SIPP', 'the account column'),
            # Two different accounts in the column, or no account column.
            'two-accounts.csv': acct('two-accounts', 'GIA', 'assumed'),
            'rules-then-pool.csv': acct('rules-then-pool', 'GIA', 'assumed'),
        }
        for side, res in self.each('fix-own-accounts'):
            with self.subTest(model=side):
                self.assertEqual({r['name']: r['account'] for r in res['run']['reads']}, expected)
                first = self.read(res, 'export_from_2025-01-01_to_2025-12-31.csv')
                # The period in the file name is wider than the dates in it (6 Jan to 2 Jun 2025).
                self.assertEqual(first['span'], {'from': '2025-01-01', 'to': '2025-12-31'})
                self.assertEqual(self.read(res, 'rules-then-pool.csv')['span'], {'from': '2025-01-06', 'to': '2025-08-01'})
                # Platform charge looks like a cost and was not read; Cost basis and Comments are not costs.
                self.assertEqual(first['notes'], ['The column "Platform charge" looks like costs but was not used: if it holds fees, choose the columns yourself.'])
                self.assertEqual(self.read(res, 'two-accounts.csv')['notes'], [])
                # 'Fees comm' is read as fees: £5 on 100 bought at £1 is £1.05 a share in the pool.
                self.assertEqual(self.holding(res, 'T:ABC')['cost'], 52.5)
                # 'Commissions and fees' and 'Stamp duty (SDRT)' are both fees, and add up.
                self.assertEqual([self.trade(res, 'two-accounts.csv', n)['gbpFees'] for n in (2, 3)], [1.25, 1.3])

    def test_broker_reason_after_an_earlier_matched_sale(self):
        # DEF: 100 bought at £1. 50 sold at £2 on 3 Mar 2025 are matched with 50 bought at £3 a week later (a loss of £50, where the
        # broker's average cost of £1 gives a gain of £50). The 50 sold on 1 Aug 2025 then come from the pool of 100 at £1 (a gain of
        # £50), where the broker's pool of 50 at £1 and 50 at £3 (£2 each) gives nothing.
        for side, res in self.each('fix-own-accounts'):
            with self.subTest(model=side):
                got = [(d['date'], d['gain'], d['broker'], d['brokerWhy']['reasons']) for d in res['run']['match']['disposals'] if d['asset'] == 'T:DEF']
                self.assertEqual(got, [
                    ('2025-03-03', -50, 50, ['The same-day and 30-day rules move £100.00 off this sale: a broker matches every sale with its average cost.']),
                    ('2025-08-01', 50, 0, ['An earlier sale of this holding was matched under the same-day or 30-day rules, which left a different pool '
                                           'behind: that moves £50.00 onto this sale.'])])

    def test_summary_wording(self):
        for side, res in self.each('fix-own-accounts'):
            with self.subTest(model=side):
                before, after = res['summaries']['2024-25'], res['summaries']['2025-26']
                self.assertIn('  1. 3 Mar 2025  ABC  sold 50 for £100.00  gain £47.50', before)
                self.assertIn('  2. 3 Mar 2025  DEF  sold 50 for £100.00  loss £50.00', before)
                # 0.5 bitcoin for £10,000 is £20,000 each, not a share.
                self.assertIn('0.1 taken from the Section 104 pool at its average cost of £20,000.00 each: £2,000.00.', after)
                self.assertIn('50 taken from the Section 104 pool at its average cost of £1.00 a share: £50.00.', after)

    def test_income_is_asked_for_only_with_a_taxable_gain(self):
        income = lambda res, y: [(x['level'], x['title'], x['text']) for x in res['readiness'][y]['items'] if 'ncome' in x['title']]
        for side, res in self.each('fix-plan-regular'):
            with self.subTest(model=side):
                self.assertEqual(income(res, '2026-27'), [('warn', 'No income given yet', 'Give your income for the year so the gain is split between the 18% and 24% rates.')])
        for side, res in self.each('fix-own-accounts'):
            with self.subTest(model=side):
                # A net loss of £2.50, then net gains of £1,050 inside the allowance.
                for y in ('2024-25', '2025-26'):
                    self.assertEqual(income(res, y), [('ok', 'No income needed', 'There is no taxable gain, so there is no tax to estimate.')])

    def test_a_regular_purchase_after_a_planned_sale(self):
        # FUND is bought on the 16th from June to November 2026: gaps of 30 and 31 days, so every 31 days, the next around 17 December,
        # within 30 days of the sale planned for 8 December, and on the day of the one planned for 17 December.
        head = ('Your regular purchase of FUND comes round every month (last on 16 Nov 2026), so the next one, around 17 Dec 2026, falls %s. '
                'The sale would be matched with those new shares instead of the pool. Pause it until %s, or make it in an ISA instead.')
        for side, res in self.each('fix-plan-regular'):
            with self.subTest(model=side):
                self.assertEqual([(w['plan'], w['kind'], w['date'], w['text']) for w in res['run']['plan']['warnings']], [
                    (0, 'regular', '2026-12-17', head % ('inside the 30 days after this sale', '8 Jan 2027')),
                    (1, 'regular', '2026-12-17', head % ('on the day of this sale', '17 Jan 2027'))])
                # The expected 100 at 90p on 17 December go to the sale that day (same day comes before 30 days): a gain of nothing.
                # The sale on 8 December is left with the pool at £1, a loss of £10.
                self.assertEqual([(x['date'], x['gain'], [m['rule'] for m in x['matches']]) for x in res['run']['plan']['results']],
                                 [('2026-12-08', -10, ['pool']), ('2026-12-17', 0, ['same-day'])])
        # A share-plan release cannot be paused: the sample's planned Larkspur sale is told to sell after it instead.
        r = M.run(support.sample_project(), support.AS_OF)
        release = [w.text for w in r.plan.warnings if w.kind == 'regular']
        self.assertEqual(len(release), 1)
        self.assertTrue(release[0].endswith('You cannot move a share-plan release, so sell after it, from 16 Dec 2026: shares received before a sale '
                                            'go into the pool, while shares received the same day or in the 30 days after are matched with it.'), release[0])

    def test_price_lists(self):
        # ABC is 610p in the first list and £6.50 in the later one; Gamma by its ISIN at 75p; Delta by its name at 250p;
        # the coin at £71,000. ZZZ is not held, and QQQ has no price.
        expected = {'T:ABC': {'price': 6.5, 'file': 'prices-later.csv'}, 'I:GB00B0000001': {'price': 0.75, 'file': 'prices.csv'},
                    'T:DEF': {'price': 2.5, 'file': 'prices.csv'}, 'C:BTC': {'price': 71000, 'file': 'prices-later.csv'}}
        for side, res in self.each('fix-price-list'):
            with self.subTest(model=side):
                self.assertEqual(res['run']['priceList'], expected)
                first = self.read(res, 'prices.csv')
                self.assertEqual((first['kind'], first['layoutLabel'], first.get('error')), ('prices', 'Price list', None))
                self.assertEqual([(x['ticker'], x['isin'], x['name'], x['price']) for x in first['prices']],
                                 [('ABC', '', '', 6.1), ('', 'GB00B0000001', '', 0.75), ('', '', 'Delta Mining', 2.5), ('ZZZ', '', '', 1)])
                self.assertEqual([(x['line'], x['reason']) for x in first['skipped']], [(6, 'no price it could read')])
                self.assertEqual(res['run']['counts']['blocks'], 0)

    def test_a_planned_sale_on_the_release_day(self):
        # The sample's 30 Larkspur shares sold on 15 December, the day of the next release, are matched with the released shares
        # at the planned price: no loss. Sold on the 16th, the release goes into the pool first and the loss stands.
        for side, res in self.each('fix-release-day'):
            with self.subTest(model=side):
                r = res['run']['plan']
                self.assertEqual([m['rule'] for m in r['results'][0]['matches']], ['same-day'])
                self.assertAlmostEqual(r['results'][0]['gain'], 0, places=6)
                text = [w['text'] for w in r['warnings'] if w['kind'] == 'regular'][0]
                self.assertIn('around 15 Dec 2026, falls on the day of this sale.', text)
                self.assertIn('You cannot move a share-plan release, so sell after it, from 16 Dec 2026:', text)
        for side, res in self.each('fix-release-next-day'):
            with self.subTest(model=side):
                r = res['run']['plan']
                self.assertLess(r['results'][0]['gain'], -100)
                self.assertEqual([w for w in r['warnings'] if w['kind'] == 'regular'], [])


if __name__ == '__main__':
    unittest.main()
