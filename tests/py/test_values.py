"""Amounts, dates and statement periods: the small things every row is made of."""

import unittest

from carried_forward.values import (date_order, day_number, decimal_style, find_period, from_day_number, money,
                                    parse_amount, parse_date, place_year, valid_date)
from carried_forward.jscompat import js_round, num_str


def amt(text, style='uk'):
    a = parse_amount(text, style)
    return None if a is None else (a['pence'], a['neg'], a['mark'])


class AmountTest(unittest.TestCase):
    def test_plain_and_grouped(self):
        self.assertEqual(amt('12.50'), (1250, False, ''))
        self.assertEqual(amt('1,234.56'), (123456, False, ''))
        self.assertEqual(amt('1234.56'), (123456, False, ''))
        self.assertEqual(amt('  1,234.56  '), (123456, False, ''))

    def test_signs_and_brackets(self):
        self.assertEqual(amt('-12.50'), (1250, True, ''))
        self.assertEqual(amt('12.50-'), (1250, True, ''))
        self.assertEqual(amt('\u221212.50'), (1250, True, ''))
        self.assertEqual(amt('(12.50)'), (1250, True, ''))
        self.assertIsNone(amt('(12.50'))

    def test_currency(self):
        self.assertEqual(amt('\u00a312.50'), (1250, False, ''))
        self.assertEqual(amt('-\u00a312.50'), (1250, True, ''))
        self.assertEqual(amt('GBP 12.50'), (1250, False, ''))
        self.assertEqual(amt('\u20ac3.00'), (300, False, ''))

    def test_marks(self):
        self.assertEqual(amt('12.50 CR'), (1250, False, 'CR'))
        self.assertEqual(amt('12.50cr'), (1250, False, 'CR'))
        self.assertEqual(amt('12.50 DR'), (1250, False, 'DR'))
        self.assertEqual(amt('12.50 D'), (1250, False, 'DR'))
        self.assertEqual(amt('12.50 OD'), (1250, False, 'DR'))
        self.assertEqual(amt('12.50 C'), (1250, False, 'CR'))

    def test_european_style(self):
        self.assertEqual(amt('1.234,56', 'eu'), (123456, False, ''))
        self.assertEqual(amt('1 234,56', 'eu'), (123456, False, ''))
        self.assertIsNone(amt('1,234.56', 'eu'))

    def test_not_amounts(self):
        for t in ('', 'abc', '12', '12.5', '1.234', '01/09/2026', '12.50 XY', '9' * 40 + '.00'):
            with self.subTest(t=t):
                self.assertIsNone(amt(t))

    def test_too_big(self):
        self.assertIsNone(amt('99999999999.00'))
        self.assertEqual(amt('9999999999.99'), (999999999999, False, ''))

    def test_decimal_style(self):
        self.assertEqual(decimal_style(['12.50', '3.00', '1,234.56']), 'uk')
        self.assertEqual(decimal_style(['12,50', '3,00', '1.234,56', '7,77', '8,88']), 'eu')
        self.assertEqual(decimal_style(['12,50', '3,00']), 'uk')
        self.assertEqual(decimal_style(['(12.50)', '\u00a312.50', '12.50 CR', '4.00-', '7,77']), 'uk')

    def test_decimal_style_is_not_fooled_by_dotted_dates(self):
        dates = ['01.09.2026', '05.09.2026', '08.09.2026', '12.09.2026']
        amounts = ['500,00', '430,50', '-699,00', '189,00', '1.250,00']
        self.assertEqual(decimal_style(dates + amounts), 'eu')
        self.assertEqual(decimal_style(dates + ['5.00', '6.50']), 'uk')


class MoneyTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(money(123456), '1,234.56')
        self.assertEqual(money(-5), '-0.05')
        self.assertEqual(money(0), '0.00')
        self.assertEqual(money(123456789, plain=True), '1234567.89')
        self.assertEqual(money(100, plus=True), '+1.00')
        self.assertEqual(money(100000000), '1,000,000.00')

    def test_javascript_rounding(self):
        self.assertEqual(js_round(2.5), 3)
        self.assertEqual(js_round(-2.5), -2)
        self.assertEqual(js_round(0.49999999999999994), 0)
        self.assertEqual(num_str(1e-7), '1e-7')
        self.assertEqual(num_str(442.44507672500004), '442.44507672500004')
        self.assertEqual(num_str(15.0), '15')
        self.assertEqual(num_str(1e21), '1e+21')


class DateTest(unittest.TestCase):
    def d(self, text, order='dmy'):
        r = parse_date(text, order)
        return None if r is None else (r['y'], r['m'], r['d'])

    def test_named_months(self):
        self.assertEqual(self.d('01 Sep'), (None, 9, 1))
        self.assertEqual(self.d('1 Sept 2026'), (2026, 9, 1))
        self.assertEqual(self.d('01-Sep-26'), (2026, 9, 1))
        self.assertEqual(self.d('01SEP26'), (2026, 9, 1))
        self.assertEqual(self.d('1st September 2026'), (2026, 9, 1))
        self.assertEqual(self.d('Sep 01'), (None, 9, 1))
        self.assertEqual(self.d('September 1, 2026'), (2026, 9, 1))
        self.assertEqual(self.d('3 June 99'), (1999, 6, 3))

    def test_numeric(self):
        self.assertEqual(self.d('2026-09-01'), (2026, 9, 1))
        self.assertEqual(self.d('01/09/2026'), (2026, 9, 1))
        self.assertEqual(self.d('1.9.26'), (2026, 9, 1))
        self.assertEqual(self.d('01/09'), (None, 9, 1))
        self.assertEqual(self.d('09/01/2026', 'mdy'), (2026, 9, 1))

    def test_not_dates(self):
        for t in ('', '32/01/2026', '01/13/2026', 'Monday', '12.50', 'x' * 30):
            with self.subTest(t=t):
                self.assertIsNone(self.d(t))

    def test_order(self):
        self.assertEqual(date_order(['13/09/2026', '01/09/2026']), 'dmy')
        self.assertEqual(date_order(['09/13/2026', '09/14/2026']), 'mdy')
        self.assertEqual(date_order(['01/02/2026']), 'dmy')

    def test_day_numbers(self):
        self.assertEqual(day_number('1970-01-01'), 0)
        self.assertEqual(day_number('2026-12-21'), 20808)
        self.assertEqual(from_day_number(20808), '2026-12-21')
        self.assertEqual(from_day_number(day_number('2024-02-29') + 1), '2024-03-01')
        self.assertIsNone(day_number('soon'))

    def test_valid(self):
        self.assertTrue(valid_date(2024, 2, 29))
        self.assertFalse(valid_date(2026, 2, 29))
        self.assertFalse(valid_date(2026, 4, 31))
        self.assertFalse(valid_date(26, 1, 1))

    def test_place_year(self):
        period = {'start': '2025-12-01', 'end': '2026-01-31'}
        self.assertEqual(place_year({'d': 15, 'm': 12, 'y': None}, period, None), 2025)
        self.assertEqual(place_year({'d': 15, 'm': 1, 'y': None}, period, None), 2026)
        self.assertEqual(place_year({'d': 15, 'm': 1, 'y': 2020}, period, None), 2020)
        self.assertEqual(place_year({'d': 20, 'm': 12, 'y': None}, None, '2027-01-05'), 2026)
        self.assertIsNone(place_year({'d': 1, 'm': 1, 'y': None}, None, None))


class PeriodTest(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(find_period('Statement period 1 Sep to 30 September 2026')['start'], '2026-09-01')
        p = find_period('From 01/01/2026 to 30/11/2026')
        self.assertEqual((p['start'], p['end'], p['how']), ('2026-01-01', '2026-11-30', 'range'))
        p = find_period('1 December 2025 to 31 January 2026')
        self.assertEqual((p['start'], p['end']), ('2025-12-01', '2026-01-31'))
        p = find_period('20 Dec to 19 Jan 2027')
        self.assertEqual((p['start'], p['end']), ('2026-12-20', '2027-01-19'))

    def test_statement_date(self):
        p = find_period('Your statement   Statement date 17 November 2026')
        self.assertEqual((p['start'], p['end'], p['how']), (None, '2026-11-17', 'statement date'))

    def test_too_long_or_backwards(self):
        self.assertIsNone(find_period('1 January 2020 to 1 January 2026'))
        self.assertIsNone(find_period('Nothing to see here'))


if __name__ == '__main__':
    unittest.main()
