"""Reconciliation: each row checked against the balance printed beside it, a
row read the wrong way round turned back, a missing payment spotted, and card
statements checked against their totals. The statements are built by hand so
each rule is tested on its own."""

import unittest

from carried_forward.check import blank_statement, settle_statement
from carried_forward.values import parse_amount


def money_of(text):
    return parse_amount(text) if text else None


def row(line, day, desc, out=None, inn=None, amount=None, balance=None, month=9, year=None):
    return {'page': 1, 'y': 100 + line * 10, 'line': line, 'date': {'d': day, 'm': month, 'y': year},
            'dateText': '%02d/%02d' % (day, month), 'dateShown': True, 'posted': None, 'type': '', 'desc': [desc],
            'out': money_of(out), 'in': money_of(inn), 'amount': money_of(amount), 'balance': money_of(balance)}


def opening(line, day, balance, month=9):
    return {'special': 'open', 'page': 1, 'y': 100 + line * 10, 'line': line, 'balance': money_of(balance),
            'text': 'BALANCE BROUGHT FORWARD', 'date': {'d': day, 'm': month, 'y': None}}


def summary(**figures):
    return {k: {'amount': parse_amount(v), 'label': k, 'page': 1} for k, v in figures.items()}


def statement(raw, kind='current', figures=None, period=('2026-09-01', '2026-09-30'), sid='abc123', name='test.pdf',
              key='00-00-00 12345678'):
    st = blank_statement(name, sid)
    st['account'] = {'kind': kind, 'key': key, 'label': '00-00-00 \u20265678', 'issuer': 'Test Bank'}
    st['period'] = {'start': period[0], 'end': period[1], 'how': 'range'} if period else None
    st['summary'] = figures or {}
    return settle_statement(st, raw)


class ReconcileTest(unittest.TestCase):
    def test_everything_agrees(self):
        st = statement([opening(0, 1, '100.00'),
                        row(1, 2, 'SHOP', out='20.00', balance='80.00'),
                        row(2, 3, 'WAGES', inn='50.00', balance='130.00')],
                       figures=summary(opening='100.00', closing='130.00', **{'in': '50.00', 'out': '20.00'}))
        self.assertEqual(st['verdict'], 'agrees')
        self.assertEqual([r['value'] for r in st['rows']], [-2000, 5000])
        self.assertEqual([r['check']['status'] for r in st['rows']], ['ok', 'ok'])
        self.assertEqual([(t['key'], t['ok']) for t in st['checks']['totals']],
                         [('in', True), ('out', True), ('closing', True)])
        self.assertEqual((st['checks']['opening'], st['checks']['closing']), (10000, 13000))

    def test_unmarked_amount_takes_its_direction_from_the_balance(self):
        st = statement([opening(0, 1, '100.00'),
                        row(1, 2, 'CARD PAYMENT', amount='20.00', balance='80.00'),
                        row(2, 3, 'REFUND', amount='5.00', balance='85.00')])
        self.assertEqual(st['convention'], 'balance')
        self.assertEqual(st['verdict'], 'agrees')
        first, second = st['rows']
        self.assertFalse(first['signSure'])
        self.assertEqual((first['value'], first['check']['status']), (-2000, 'ok'))
        self.assertEqual(first['check']['note'], 'The statement does not mark this as in or out; the balance went '
                                                 'down, so it is money out.')
        self.assertTrue(first['flipped'])
        self.assertEqual((second['value'], second['check']['status']), (500, 'ok'))
        self.assertEqual((st['checks']['ok'], st['checks']['fixed']), (2, 0))

    def test_sign_read_the_wrong_way_round_is_turned(self):
        st = statement([opening(0, 1, '100.00'),
                        row(1, 2, 'CARD PAYMENT', inn='20.00', balance='80.00'),
                        row(2, 3, 'REFUND', inn='5.00', balance='85.00')])
        self.assertEqual(st['verdict'], 'fixed')
        first, second = st['rows']
        self.assertTrue(first['signSure'])
        self.assertEqual((first['value'], first['check']['status']), (-2000, 'fixed'))
        self.assertEqual(first['check']['note'],
                         'Read as money in, but the balance went down by this much, so it is money out.')
        self.assertEqual((second['value'], second['check']['status']), (500, 'ok'))
        self.assertEqual((st['checks']['ok'], st['checks']['fixed']), (1, 1))

    def test_a_missing_payment_is_a_mismatch(self):
        st = statement([opening(0, 1, '100.00'),
                        row(1, 2, 'SHOP', out='10.00', balance='89.00'),
                        row(2, 3, 'CAFE', out='2.00', balance='87.00')])
        self.assertEqual(st['verdict'], 'mismatch')
        bad, good = st['rows']
        self.assertEqual(bad['check']['status'], 'mismatch')
        self.assertEqual(bad['check']['diff'], -100)
        self.assertEqual(bad['check']['note'], 'The balance is 1.00 lower than this row explains. A row may be '
                                               'missing above it, or the amount misread.')
        self.assertEqual(good['check']['status'], 'ok')
        self.assertEqual(st['checks']['bad'], 1)
        self.assertEqual(len(st['checks']['mismatches']), 1)

    def test_rows_with_no_balance_are_checked_together(self):
        st = statement([opening(0, 1, '100.00'),
                        row(1, 2, 'A', out='10.00'),
                        row(2, 2, 'B', out='5.00'),
                        row(3, 2, 'C', out='1.00', balance='80.00')])
        self.assertEqual(st['verdict'], 'mismatch')
        self.assertTrue(all(r['check']['status'] == 'mismatch' for r in st['rows']))
        self.assertIn('than these 3 rows explain', st['rows'][0]['check']['note'])

    def test_overdrawn_balances(self):
        st = statement([opening(0, 1, '10.00'),
                        row(1, 2, 'RENT', out='50.00', balance='40.00 D'),
                        row(2, 3, 'WAGES', inn='100.00', balance='60.00')])
        self.assertEqual(st['verdict'], 'agrees')
        self.assertEqual([r['balance'] for r in st['rows']], [-4000, 6000])

    def test_card_checked_against_closing_and_totals(self):
        st = statement([row(1, 2, 'PAYMENT RECEIVED', amount='100.00 CR'),
                        row(2, 3, 'SHOP', amount='30.00'),
                        row(3, 4, 'CAFE', amount='12.00')], kind='card',
                       figures=summary(opening='100.00', closing='42.00', **{'in': '100.00 CR', 'out': '42.00'}))
        self.assertEqual(st['convention'], 'card')
        self.assertEqual([r['value'] for r in st['rows']], [10000, -3000, -1200])
        self.assertEqual(st['verdict'], 'agrees')
        # a card's rows with no running balance are checked together against the new balance
        self.assertEqual([r['check'].get('how') for r in st['rows']], ['totals'] * 3)

    def test_card_with_totals_only(self):
        st = statement([row(1, 2, 'SHOP', amount='30.00'), row(2, 3, 'CAFE', amount='12.00')], kind='card',
                       figures=summary(out='42.00'))
        self.assertEqual(st['verdict'], 'agrees')
        self.assertEqual([r['check'] for r in st['rows']], [{'status': 'ok', 'how': 'totals'}] * 2)

    def test_nothing_to_check_against(self):
        st = statement([row(1, 2, 'SHOP', out='30.00'), row(2, 3, 'CAFE', out='12.00')])
        self.assertEqual(st['verdict'], 'unchecked')
        self.assertEqual([r['check']['status'] for r in st['rows']], ['totals', 'totals'])

    def test_years_and_carried_dates(self):
        raw = [opening(0, 30, '100.00', month=12), row(1, 31, 'A', out='1.00', balance='99.00', month=12),
               row(2, 2, 'B', out='1.00', balance='98.00', month=1)]
        raw[2]['dateShown'] = False
        st = statement(raw, period=('2025-12-30', '2026-01-05'))
        self.assertEqual([r['date'] for r in st['rows']], ['2025-12-31', '2026-01-02'])
        self.assertIn('Dates are printed without a year, so years come from the statement period (30 Dec 2025 to '
                      '5 Jan 2026).', st['notes'])
        self.assertIn('The bank prints each date once a day, so the date was carried down to the 1 payment under '
                      'it.', st['notes'])


if __name__ == '__main__':
    unittest.main()
