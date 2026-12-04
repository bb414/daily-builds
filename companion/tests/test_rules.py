"""The share identification and tax rules, checked against figures worked out by
hand. Each test builds a small trades file in the template layout and runs the
Python model on it."""

import os
import unittest

import support  # noqa: F401  (puts the package on the path)
from section104 import model as M

HEADER = 'Date,Type,Ticker,Quantity,Price,Fees,Ratio'


def trades_file(rows, name='general-account.csv'):
    lines = [HEADER] + [','.join('' if v is None else str(v) for v in r) for r in rows]
    return {'name': name, 'text': '\r\n'.join(lines) + '\r\n'}


def run_rows(rows, income=None, losses_before=None, as_of='2026-12-04'):
    person = {}
    if income is not None:
        person['income'] = income
    if losses_before is not None:
        person['lossesBefore'] = losses_before
    project = {'files': [trades_file(rows)], 'manual': {}, 'person': person, 'plan': {}, 'accounts': {}, 'settings': {}}
    return M.run(project, as_of)


def sale_on(r, date):
    found = [d for d in r.match.disposals if d.date == date]
    assert len(found) == 1, 'expected one sale on %s, found %d' % (date, len(found))
    return found[0]


def matches(d):
    return [(m.rule, m.date, round(m.qty, 8), m.cost) for m in d.matches]


def buy(date, qty, price, fees=0):
    return (date, 'Buy', 'ABC', qty, price, fees, None)


def sell(date, qty, price, fees=0):
    return (date, 'Sell', 'ABC', qty, price, fees, None)


def split(date, ratio):
    return (date, 'Split', 'ABC', None, None, None, ratio)


class MatchingRules(unittest.TestCase):

    def test_same_day_purchase_is_matched_first(self):
        # 100 in the pool at £1. On 2 June 2025 buy 40 at £2 and sell 60 at £3:
        # 40 match the same day's purchase (£80), the other 20 come from the pool (£20).
        r = run_rows([buy('2025-01-10', 100, 1), buy('2025-06-02', 40, 2), sell('2025-06-02', 60, 3)])
        d = sale_on(r, '2025-06-02')
        self.assertEqual(matches(d), [('same-day', '2025-06-02', 40, 80), ('pool', '', 20, 20)])
        self.assertEqual((d.proceeds, d.allowable, d.gain), (180, 100, 80))
        h = r.holdings[0]
        self.assertEqual((h.qty, h.cost), (80, 80))
        self.assertEqual(M.explain_match(d, d.matches[0]), '40 matched with shares bought the same day, costing £80.00.')

    def test_thirty_day_rule_includes_day_30_but_not_day_31(self):
        # Sell 50 on 2 June 2025. A purchase on 2 July (day 30) is matched; one on 3 July (day 31) is not.
        r = run_rows([buy('2025-01-10', 100, 1), sell('2025-06-02', 50, 2), buy('2025-07-02', 20, 1.5), buy('2025-07-03', 10, 1.8)])
        self.assertEqual(M.add_days('2025-06-02', 30), '2025-07-02')
        d = sale_on(r, '2025-06-02')
        self.assertEqual(matches(d), [('30-day', '2025-07-02', 20, 30), ('pool', '', 30, 30)])
        self.assertEqual(d.gain, 40)
        self.assertIn('30 days later, on 2 Jul 2025', M.explain_match(d, d.matches[0]))
        # The day-31 purchase went into the pool: 70 at £1 plus 10 at £1.80.
        h = r.holdings[0]
        self.assertEqual((h.qty, h.cost), (80, 88))

    def test_earlier_sale_has_first_claim_on_a_later_purchase(self):
        # Two sales of 30 (2 and 10 June) and one purchase of 40 on 20 June, within 30 days of both.
        r = run_rows([buy('2025-01-10', 100, 1), sell('2025-06-02', 30, 2), sell('2025-06-10', 30, 2), buy('2025-06-20', 40, 1.5)])
        self.assertEqual(matches(sale_on(r, '2025-06-02')), [('30-day', '2025-06-20', 30, 45)])
        self.assertEqual(matches(sale_on(r, '2025-06-10')), [('30-day', '2025-06-20', 10, 15), ('pool', '', 20, 20)])

    def test_same_day_match_comes_before_an_earlier_sales_30_day_claim(self):
        # Sale A of 50 on 2 June. On 12 June buy 40 and sell 30 (sale B). B takes 30 of the purchase
        # under the same-day rule first; A's 30-day claim gets only the remaining 10.
        r = run_rows([buy('2025-01-10', 100, 1), sell('2025-06-02', 50, 2), buy('2025-06-12', 40, 2), sell('2025-06-12', 30, 2.5)])
        a, b = sale_on(r, '2025-06-02'), sale_on(r, '2025-06-12')
        self.assertEqual(matches(b), [('same-day', '2025-06-12', 30, 60)])
        self.assertEqual(matches(a), [('30-day', '2025-06-12', 10, 20), ('pool', '', 40, 40)])
        self.assertEqual((a.gain, b.gain), (40, 15))

    def test_pool_average_cost_includes_purchase_fees(self):
        # 100 at £2 + £10 fee = £210; 50 at £3 + £5 fee = £155. Pool 150 shares for £365.
        # Sell 60 at £4 with a £7 fee: cost 365 x 60 / 150 = £146, allowable £153, gain £87.
        r = run_rows([buy('2024-05-01', 100, 2, 10), buy('2024-08-01', 50, 3, 5), sell('2025-01-15', 60, 4, 7)])
        d = sale_on(r, '2025-01-15')
        self.assertEqual(matches(d), [('pool', '', 60, 146)])
        self.assertEqual((d.proceeds, d.fees, d.allowable, d.gain), (240, 7, 153, 87))
        self.assertAlmostEqual(d.matches[0].perShare, 365 / 150)
        self.assertEqual(M.explain_match(d, d.matches[0]), '60 taken from the Section 104 pool at its average cost of £2.43 a share: £146.00.')
        h = r.holdings[0]
        self.assertEqual((h.qty, h.cost), (90, 219))

    def test_four_for_one_split_before_a_sale(self):
        # 100 bought for £800, then a 4-for-1 split: 400 shares, still £800. Selling 200 uses half the cost.
        r = run_rows([buy('2024-05-01', 100, 8), split('2024-09-01', '4:1'), sell('2025-01-15', 200, 2.5)])
        d = sale_on(r, '2025-01-15')
        self.assertEqual(matches(d), [('pool', '', 200, 400)])
        self.assertEqual((d.qty, d.proceeds, d.gain), (200, 500, 100))
        self.assertAlmostEqual(d.matches[0].perShare, 2)
        h = r.holdings[0]
        self.assertEqual((h.qty, h.cost), (200, 400))
        events = [e.what for e in r.match.byAsset[h.asset].ledger]
        self.assertEqual(events, ['buy', 'split', 'sell'])

    def test_thirty_day_match_across_a_split(self):
        # Sell 100 on 3 March 2025, a 4-for-1 split on 10 March, then buy 400 (post-split) on 20 March.
        # The 400 new shares are the same as the 100 sold, so the whole sale matches them, shown as 100.
        r = run_rows([buy('2024-01-10', 100, 10), sell('2025-03-03', 100, 12), split('2025-03-10', '4:1'), buy('2025-03-20', 400, 3.2)])
        d = sale_on(r, '2025-03-03')
        self.assertEqual(matches(d), [('30-day', '2025-03-20', 100, 1280)])
        self.assertEqual((d.proceeds, d.gain, d.short), (1200, -80, 0))
        # The original 100 stay in the pool as 400 after the split, at their £1,000 cost.
        h = r.holdings[0]
        self.assertEqual((h.qty, h.cost), (400, 1000))

    def test_sale_with_nothing_to_match_is_excluded_and_flagged(self):
        # Hold 10, sell 25: 10 come from the pool, 15 cannot be matched. Only 10/25 of the
        # proceeds count, and the sale is a blocking problem.
        r = run_rows([buy('2025-01-10', 10, 1), sell('2025-02-10', 25, 2)])
        d = sale_on(r, '2025-02-10')
        self.assertEqual(matches(d), [('pool', '', 10, 10)])
        self.assertEqual((d.short, d.proceeds, d.shortProceeds, d.gain), (15, 20, 30, 10))
        blocks = [p for p in r.problems if p.level == 'block']
        self.assertEqual(len(blocks), 1)
        self.assertIn('sold 15 more than your files show you holding', blocks[0].text)
        self.assertEqual(r.counts.blocks, 1)
        self.assertTrue(r.years['2024-25'].incomplete)
        # A sale of something never bought: nothing counts at all.
        r = run_rows([('2025-02-10', 'Sell', 'XYZ', 5, 3, 0, None)])
        d = r.match.disposals[0]
        self.assertEqual((d.short, d.proceeds, d.gain, d.matches), (5, 0, 0, []))


class TaxRules(unittest.TestCase):
    GAIN_20K = [buy('2025-05-01', 1000, 10), sell('2025-06-01', 1000, 30)]

    def test_tax_with_income_of_34000_in_2025_26(self):
        # Taxable income 34,000 - 12,570 = 21,430, leaving 37,700 - 21,430 = 16,270 of the basic rate band.
        # Gain 20,000 less the 3,000 allowance = 17,000: 16,270 at 18% (2,928.60) + 730 at 24% (175.20) = 3,103.80.
        r = run_rows(self.GAIN_20K, income=34000)
        y = r.years['2025-26']
        self.assertEqual((y.net, y.taxable, y.mustReport), (20000, 17000, True))
        self.assertEqual((y.tax.pa, y.tax.taxableIncome, y.tax.band), (12570, 21430, 16270))
        self.assertEqual([(p.amount, p.rate, p.tax) for p in y.tax.parts], [(16270, 0.18, 2928.6), (730, 0.24, 175.2)])
        self.assertEqual(y.tax.total, 3103.8)

    def test_personal_allowance_tapers_above_100000(self):
        rules = M.RULES['2025-26']
        self.assertEqual(M.personal_allowance(rules, 100000), 12570)
        self.assertEqual(M.personal_allowance(rules, 100001), 12570)   # £1 lost for every whole £2
        self.assertEqual(M.personal_allowance(rules, 100002), 12569)
        self.assertEqual(M.personal_allowance(rules, 110000), 7570)
        self.assertEqual(M.personal_allowance(rules, 125140), 0)
        self.assertEqual(M.personal_allowance(rules, 200000), 0)
        # At 110,000 the taxable income (102,430) is past the band, so all 17,000 is taxed at 24%.
        y = run_rows(self.GAIN_20K, income=110000).years['2025-26']
        self.assertEqual((y.tax.pa, y.tax.band, y.tax.total), (7570, 0, 4080))

    def test_losses_brought_forward_only_bring_gains_down_to_the_allowance(self):
        # Net gain 5,000 with 4,000 of earlier losses: only 2,000 are needed to reach the 3,000 allowance.
        rows = [buy('2025-05-01', 100, 10), sell('2025-06-01', 100, 60)]
        y = run_rows(rows, losses_before=4000).years['2025-26']
        self.assertEqual((y.net, y.bf, y.bfUsed, y.taxable, y.cf), (5000, 4000, 2000, 0, 2000))
        self.assertTrue(y.mustReport)
        self.assertIn('Losses from earlier years cover the rest', y.reasons[0].text)
        # A gain within the allowance uses none of them.
        rows = [buy('2025-05-01', 100, 10), sell('2025-06-01', 100, 30)]
        y = run_rows(rows, losses_before=4000).years['2025-26']
        self.assertEqual((y.net, y.bfUsed, y.cf), (2000, 0, 4000))
        # A loss is added to what is carried forward.
        rows = [buy('2025-05-01', 100, 10), sell('2025-06-01', 100, 5)]
        y = run_rows(rows, losses_before=4000).years['2025-26']
        self.assertEqual((y.net, y.cf), (-500, 4500))

    def brute_force(self, A, B, D, band):
        """Try every way of setting the deduction D against gains before (A) and
        after (B) 30 October 2024, in whole pounds, and keep the lowest tax."""
        D = min(A + B, D)
        best = None
        for dA in range(int(max(0, D - B)), int(min(D, A)) + 1):
            tA, tB = A - dA, B - (D - dA)
            rA = min(band, tA)
            rB = min(band - rA, tB)
            tax = rA * 0.10 + (tA - rA) * 0.20 + rB * 0.18 + (tB - rB) * 0.24
            best = tax if best is None else min(best, tax)
        return best

    def test_2024_25_split_rates_give_the_lowest_tax(self):
        rules = M.RULES['2024-25']
        cases = [(10000, 8000, 5000, 6000), (0, 8000, 3000, 0), (3000, 4000, 9000, 1000), (12000, 500, 3000, 37700), (100, 100, 0, 50),
                 (20000, 20000, 3000, 10000), (5000, 15000, 7000, 2000), (15000, 5000, 7000, 2000), (2500, 2500, 3000, 4000), (40000, 1, 3000, 0)]
        for A, B, D, band in cases:
            with self.subTest(A=A, B=B, deduction=D, band=band):
                got = M.cgt_due(rules, A, B, D, band)
                self.assertAlmostEqual(got.tax, self.brute_force(A, B, D, band), delta=0.02)
                self.assertAlmostEqual(sum(p.amount for p in got.parts), max(0, A + B - D), delta=0.02)

    def test_2024_25_through_a_whole_run(self):
        # 8,000 gain before 30 October 2024 and 8,000 after; income 40,000 leaves 10,270 of the band.
        # Best: all 8,000 earlier gains sit in the band at 10% (800); the 3,000 allowance comes off the
        # later gains, leaving 5,000: 2,270 in the rest of the band at 18% (408.60) and 2,730 at 24% (655.20).
        rows = [buy('2024-05-01', 2000, 1), sell('2024-06-03', 1000, 9), sell('2024-11-04', 1000, 9)]
        y = run_rows(rows, income=40000).years['2024-25']
        self.assertEqual((y.gainsBefore, y.gainsAfter, y.taxable), (8000, 8000, 13000))
        self.assertEqual(y.tax.band, 10270)
        self.assertAlmostEqual(y.tax.total, self.brute_force(8000, 8000, 3000, 10270), delta=0.02)
        self.assertEqual([(p.amount, p.rate) for p in y.tax.parts], [(8000, 0.10), (2270, 0.18), (2730, 0.24)])
        self.assertEqual(y.tax.total, 1863.8)

    def test_proceeds_over_50000_is_a_reason_to_report(self):
        # Sell £61,000 of shares for a gain of £1,000: within the allowance, but over the proceeds limit.
        rows = [buy('2025-05-01', 1000, 60), sell('2025-06-01', 1000, 61)]
        y = run_rows(rows).years['2025-26']
        self.assertFalse(y.mustReport)
        self.assertEqual([r.must for r in y.reasons], ['sa'])
        self.assertEqual(y.reasons[0].text, 'You sold £61,000 in total, over £50,000: if you are registered for Self Assessment, '
                                            'report these disposals even if the gains are small.')
        # With gains over the allowance too, both reasons are firm.
        rows = [buy('2025-05-01', 1000, 50), sell('2025-06-01', 1000, 61)]
        y = run_rows(rows).years['2025-26']
        self.assertTrue(y.mustReport)
        self.assertEqual([r.must for r in y.reasons], [True, True])

    def test_loss_years_have_a_claim_deadline(self):
        rows = [buy('2025-05-01', 100, 10), sell('2025-06-01', 100, 5)]
        r = run_rows(rows)
        y = r.years['2025-26']
        self.assertEqual((y.net, y.cf, y.lossDeadline), (-500, 500, '2030-04-05'))
        self.assertIn('claim it by 5 April 2030', y.reasons[0].text)
        titles = [e.title for e in M.reminders_for(r, '2025-26')]
        self.assertIn('Claim 2025-26 capital losses by 5 Apr 2030', titles)


class Workings(unittest.TestCase):

    def test_each_sales_working_adds_up_to_the_penny(self):
        r = M.run(support.sample_project(), support.AS_OF)
        for d in r.match.disposals:
            with self.subTest(sale=d.n):
                self.assertEqual(d.acqCost, M.r2(sum(m.cost for m in d.matches)))
                self.assertEqual(d.allowable, M.r2(d.acqCost + d.fees))
                self.assertEqual(d.gain, M.r2(d.proceeds - d.allowable))
        y = r.years['2025-26']
        self.assertEqual((y.gains, y.taxable, y.tax.total), (5391.03, 1577.46, 283.94))


class Speed(unittest.TestCase):

    def test_a_large_file_is_worked_out_quickly(self):
        import random
        import time
        rnd, held, rows = random.Random(104), {}, []
        for i in range(2000):
            t = 'T%02d' % rnd.randrange(30)
            d = M.add_days('2016-04-06', i * 3650 // 2000)
            if held.get(t, 0) > 10 and rnd.random() < 0.4:
                q = rnd.randint(1, held[t] // 2)
                held[t] -= q
                rows.append((d, 'Sell', t, q, round(rnd.uniform(1, 200), 2), 1.5, None))
            else:
                q = rnd.randint(1, 50)
                held[t] = held.get(t, 0) + q
                rows.append((d, 'Buy', t, q, round(rnd.uniform(1, 200), 2), 1.5, None))
        t0 = time.time()
        r = M.run({'files': [trades_file(rows)]}, '2026-12-04')
        M.computation_csv(r.match.disposals)
        M.pool_csv(r.match)
        self.assertGreater(len(r.match.disposals), 500)
        self.assertLess(time.time() - t0, 10)


class Checklist(unittest.TestCase):
    """The JavaScript test 'the checklist before copying the figures', in Python."""

    def test_the_checklist_before_copying_the_figures(self):
        r = M.run(support.sample_project(), support.AS_OF)
        rd = M.readiness(r, '2025-26')
        self.assertEqual((rd.blocks, rd.total), (0, 11))
        self.assertTrue(any(x.level == 'warn' and '2 rows could not be read' in x.title for x in rd['items']))
        self.assertTrue(any(x.level == 'ok' and '30 days after every sale' in x.title for x in rd['items']))
        cov = M.coverage(r.reads)
        t212 = [c for c in cov if 'Trading 212' in c.account][0]
        self.assertEqual((len(t212.files), len(t212.gaps)), (2, 0))
        self.assertEqual([c for c in cov if 'Interactive' in c.account][0].to, '2026-11-28')   # the statement period counts
        # An export that stops a week after a sale is flagged; a gap between two exports is found.
        lines = 'Date,Type,Ticker,Quantity,Price,Fees\n2025-01-06,Buy,ABC,100,1\n2025-03-03,Sell,ABC,10,2\n2025-03-10,Buy,ABC,1,2\n'
        one = M.run({'files': [{'name': 'trades.csv', 'text': lines}]}, '2026-12-04')
        items = M.readiness(one, '2024-25')['items']
        self.assertTrue(any(x.level == 'warn' and '30 days after 1 sale' in x.title for x in items))
        # No taxable gain, so no income is needed; with one, the item asks for it and names the year's rates.
        self.assertTrue(any(x.level == 'ok' and x.title == 'No income needed' for x in items))
        taxed = M.run({'files': [{'name': 'trades.csv', 'text': 'Date,Type,Ticker,Quantity,Price\n2025-01-06,Buy,ABC,100,1\n2025-06-02,Sell,ABC,100,80\n'}]},
                      '2026-12-04')
        ask = [x for x in M.readiness(taxed, '2025-26')['items'] if x.title == 'No income given yet']
        self.assertEqual([(x.level, x.text) for x in ask],
                         [('warn', 'Give your income for the year so the gain is split between the 18% and 24% rates.')])
        self.assertEqual(taxed.years['2025-26'].taxable, 4900)
        p = {'files': [{'name': 'trades.csv', 'text': lines}, {'name': 'trades-later.csv', 'text': 'Date,Type,Ticker,Quantity,Price\n2025-09-01,Buy,ABC,1,2\n'}],
             'accounts': {'trades-later.csv': {'label': 'trades'}}}
        two = M.readiness(M.run(p, '2026-12-04'), '2024-25')['items']
        self.assertTrue(any(x.level == 'warn' and '1 gap' in x.title for x in two))
        gap = [x for x in two if '1 gap' in x.title][0]
        self.assertEqual(gap.text, 'trades: nothing between 10 Mar 2025 and 1 Sep 2025. If you traded then, add that export.')

    def test_a_year_that_is_not_there(self):
        r = run_rows([buy('2025-01-10', 10, 1)])
        self.assertEqual(M.readiness(r, '1999-00'), {'items': [], 'ok': 0, 'total': 0})


class Planning(unittest.TestCase):

    def test_monthly_purchases_are_found_and_shares_for_gain_uses_the_pool(self):
        rows = [buy('2026-%02d-15' % m, 10, 2) for m in range(1, 12)]
        r = run_rows(rows, as_of='2026-12-04')
        reg = M.regular_buys(r.ledger.trades, r.holdings[0].asset, r.asOf)
        # The next date is the last one plus the median gap of the recent ones (31 days here).
        self.assertEqual([(g.every, g.label, g.step, g.next[0]) for g in reg], [('month', 'regular purchase', 31, '2026-12-16')])
        h = r.holdings[0]
        self.assertEqual((h.qty, h.cost, h.avg), (110, 220, 2))
        res = M.shares_for_gain(h, 3, 50, 5, 0)
        # Gain per share £1; (50 + 5) / 1 = 55 shares, gain 55 - 5 fee = £50.
        self.assertEqual((res.qty, res.gain, res.proceeds, res.all), (55, 50, 165, False))
        self.assertTrue(M.shares_for_gain(h, 1.5, 50, 0, 0).loss)


class AuditCases(unittest.TestCase):
    """The JavaScript tests for release-day sales, own-layout accounts, the fee note and price lists, in Python."""

    def test_a_sale_on_the_day_of_a_share_plan_release_is_caught_by_the_same_day_rule(self):
        p = support.sample_project()
        p['plan']['sales'][0]['date'] = '2026-12-15'
        r = M.run(p, p['asOf'])
        self.assertAlmostEqual(r.plan.results[0].gain, 0, places=6)
        self.assertTrue(any('on the day of this sale' in w.text and 'from 16 Dec 2026' in w.text for w in r.plan.warnings))
        p['plan']['sales'][0]['date'] = '2026-12-16'
        after = M.run(p, p['asOf'])
        self.assertLess(after.plan.results[0].gain, -100, 'sold the day after the release, the loss stands')

    def test_two_files_in_your_own_layout_are_two_accounts(self):
        a = 'Date,Type,Ticker,Quantity,Price,Account\n2023-01-10,Buy,ABC,10,1,General account\n2023-06-20,Sell,ABC,5,2,General account\n'
        b = 'Date,Type,Ticker,Quantity,Price,Account\n2025-03-15,Buy,ABC,10,1,General account\n2025-05-02,Sell,ABC,5,2,General account\n'
        r = M.run({'files': [{'name': 'old-broker.csv', 'text': a}, {'name': 'new-broker.csv', 'text': b}]}, '2026-12-04')
        self.assertEqual(sorted(c.account for c in M.coverage(r.reads)), ['new-broker', 'old-broker'])
        self.assertTrue(any(x.level == 'warn' and '30 days after 1 sale' in x.title for x in M.readiness(r, '2023-24')['items']))
        isa = M.read_file('mine.csv', 'Date,Type,Ticker,Quantity,Price,Account\n2025-01-02,Buy,ABC,1,1,Stocks and Shares ISA\n')
        self.assertEqual((isa.account.type, isa.account.label, isa.account.source), ('ISA', 'mine ISA', 'the account column'))

    def test_cost_like_columns_that_were_not_used_get_a_note_comments_do_not(self):
        r = M.read_file('log.csv', 'Date,Type,Ticker,Quantity,Price,Comments,Cost basis,Fees & Comm\n2025-01-02,Buy,ABC,1,1,x,1,0.5\n')
        self.assertEqual(r.notes, [])
        self.assertEqual(r.txns[0].gbpFees, 0.5)
        u = M.read_file('log.csv', 'Date,Type,Ticker,Quantity,Price,Platform charge\n2025-01-02,Buy,ABC,1,1,0.5\n')
        self.assertTrue(any('Platform charge' in n for n in u.notes))

    def test_a_price_list_is_recognised_and_used_for_planning(self):
        p = support.sample_project()
        p['files'].append({'name': 'prices-2026-12-04.csv', 'text': support.read_text(os.path.join(support.SAMPLE, 'prices-2026-12-04.csv'))})
        r = M.run(p, p['asOf'])
        pr = [x for x in r.reads if x.kind == 'prices'][0]
        self.assertIsNone(pr.error)
        self.assertEqual(len(pr.prices), 6)
        self.assertEqual(len(r.priceList), 6)
        self.assertEqual(r.counts.blocks, 0)
        # Each holding gets its price from the list, matched by ISIN, ticker or (for the coins) the C: key.
        self.assertEqual({k: (v.price, v.file) for k, v in r.priceList.items() if k in ('C:BTC', 'T:LRKS')},
                         {'C:BTC': (71000, 'prices-2026-12-04.csv'), 'T:LRKS': (63.16, 'prices-2026-12-04.csv')})
        # Prices in pence, from the heading or the value; a row without a price is skipped.
        q = M.read_file('px.csv', 'Ticker,Name,Price (p)\nABC,Alpha,610\nDEF,Delta,\nGB00B0000001,Gamma,7.5\n')
        self.assertEqual((q.kind, q.layout), ('prices', 'prices'))
        self.assertEqual([(x.ticker, x.isin, x.price) for x in q.prices], [('ABC', '', 6.1), ('', 'GB00B0000001', 0.075)])
        self.assertEqual([(x.line, x.reason) for x in q.skipped], [(3, 'no price it could read')])
        self.assertEqual(q.notes, ['A price list: used for planning sales, not for the gains.'])
        self.assertEqual(M.read_file('px.csv', 'Ticker,Price\nABC,610p\nDEF,n/a\n').prices[0].price, 6.1)
        self.assertEqual(M.read_file('px.csv', 'Ticker,Price\nDEF,n/a\n').error, 'No prices could be read.')


if __name__ == '__main__':
    unittest.main()
