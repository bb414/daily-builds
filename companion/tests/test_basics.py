"""Direct tests of the parsing and formatting helpers, with the answers written out.

These need no node: the expected values are what the app's model gives, and day
numbers are checked against Python's own calendar.
"""

import datetime
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
for _p in (ROOT, COMPANION):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from order_day import model as M  # noqa: E402

EPOCH = datetime.date(1970, 1, 1)


def day(y, m, d):
    """The day number of a date, worked out by Python's calendar rather than the model's."""
    return (datetime.date(y, m, d) - EPOCH).days


class DayNumberTest(unittest.TestCase):

    def test_day_numbers_match_the_calendar(self):
        for d in [datetime.date(1900, 3, 1), datetime.date(1969, 12, 31), datetime.date(2000, 2, 29),
                  datetime.date(2026, 12, 3), datetime.date(2200, 12, 31)]:
            z = (d - EPOCH).days
            self.assertEqual(M.day_number(d.year, d.month, d.day), z)
            self.assertEqual(M.civil(z), {'y': d.year, 'm': d.month, 'd': d.day})
            self.assertEqual(M.weekday(z), (d.weekday() + 1) % 7)  # 0 = Sunday

    def test_writing_days(self):
        z = day(2026, 12, 3)
        self.assertEqual(M.iso_day(z), '2026-12-03')
        self.assertEqual(M.uk_day(z), '03/12/2026')
        self.assertEqual(M.long_day(z), 'Thursday 3 December 2026')
        self.assertEqual(M.short_day(z), 'Thu 3 Dec')
        self.assertEqual(M.parse_iso_day(' 2026-12-03 '), z)
        self.assertIsNone(M.parse_iso_day('2026-02-30'))
        self.assertIsNone(M.parse_iso_day(''))


class DateTest(unittest.TestCase):

    def test_uk_dates_read_day_first(self):
        self.assertEqual(M.parse_date('03/11/2026', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('3.11.26', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('Thu 03/12/2026', 'dmy'), day(2026, 12, 3))
        order = M.date_order_for(['03/11/2026', '04/11/2026'])
        self.assertEqual(order['order'], 'dmy')
        self.assertEqual(order['note'], 'Dates like 03/11/2026 read day first (UK order): 3 November.')
        self.assertEqual(M.date_order_for(['25/11/2026', '03/11/2026'])['note'], '')

    def test_us_dates_read_month_first(self):
        order = M.date_order_for(['11/03/2026', '11/23/2026'])
        self.assertEqual(order['order'], 'mdy')
        self.assertEqual(M.parse_date('11/23/2026', 'mdy'), day(2026, 11, 23))
        self.assertEqual(M.parse_date('11/03/2026', 'mdy'), day(2026, 11, 3))

    def test_iso_dates_and_times(self):
        self.assertEqual(M.parse_date('2026-11-03', 'mdy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('2026-11-03T14:22:05Z', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('2026-11-03 14:22:05 +0000', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('03/11/2026 14:22', 'dmy'), day(2026, 11, 3))

    def test_month_names(self):
        self.assertEqual(M.parse_date('3 Nov 2026', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('3-Nov-26', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('Tuesday 3 November 2026', 'dmy'), day(2026, 11, 3))
        self.assertEqual(M.parse_date('November 3rd, 2026', 'mdy'), day(2026, 11, 3))

    def test_excel_serial_numbers(self):
        excel_epoch = datetime.date(1899, 12, 30)
        for serial in (30000, 46000, 46359):
            expected = (excel_epoch + datetime.timedelta(days=serial) - EPOCH).days
            self.assertEqual(M.parse_date(str(serial), 'dmy'), expected)
        self.assertEqual(M.parse_date('46000.75', 'dmy'), M.parse_date('46000', 'dmy'))
        self.assertIsNone(M.parse_date('12345', 'dmy'))  # too early to be a sales date

    def test_dates_without_a_year_use_the_hint(self):
        hint = day(2026, 12, 3)
        self.assertEqual(M.parse_date('30/11', 'dmy', hint), day(2026, 11, 30))
        self.assertEqual(M.parse_date('25/12', 'dmy', hint), day(2025, 12, 25))  # on or before the hint
        self.assertIsNone(M.parse_date('30/11', 'dmy'))

    def test_impossible_dates(self):
        self.assertIsNone(M.parse_date('31/02/2026', 'dmy'))
        self.assertIsNone(M.parse_date('32/11/2026', 'dmy'))
        self.assertEqual(M.parse_date('29/02/2028', 'dmy'), day(2028, 2, 29))
        self.assertIsNone(M.parse_date('not a date', 'dmy'))


class NumberTest(unittest.TestCase):

    def test_numbers_as_people_write_them(self):
        cases = {
            '£1,234.50': 1234.5, '1.234,50': 1234.5, '(3)': -3, '-2': -2, '12 x 1': 12, 'x6': 6, '6x': 6,
            '1 234': 1234, '1,234': 1234, '1,5': 1.5, '1.234.567': 1234567, 'pack of 12': 12, '12 units': 12,
            '−3': -3, '5-': -5, 'GBP 12': 12, 'S$3.50': 3.5, '.5': 0.5, '  7  ': 7, '€5': 5,
        }
        for text, expected in cases.items():
            self.assertEqual(M.parse_number(text), expected, text)

    def test_text_that_is_not_a_number(self):
        for text in ['three', 'abc', '', '1.2.3', '1/2', None]:
            self.assertIsNone(M.parse_number(text), text)
        self.assertEqual(M.word_number('Three'), 3)  # flagged with a hint, never guessed

    def test_math_round_sends_halves_up(self):
        self.assertEqual(M.js_round(2.5), 3)
        self.assertEqual(M.js_round(-2.5), -2)
        self.assertEqual(M.js_round(0.49999999999999994), 0)
        self.assertEqual(M.fmt_units(2.25), '2.3')  # Python's round() would give 2.2
        self.assertEqual(M.fmt_units(3.0), '3')
        self.assertEqual(M.fmt_units(1.04), '1')
        self.assertEqual(M.to_pence(1.005), 100)  # 1.005 is just below 1.005 in binary, as in the app

    def test_numbers_written_as_javascript_writes_them(self):
        self.assertEqual(M.js_str(3.0), '3')
        self.assertEqual(M.js_str(0.1 + 0.2), '0.30000000000000004')
        self.assertEqual(M.js_str(1e-7), '1e-7')
        self.assertEqual(M.js_str(0.000001), '0.000001')
        self.assertEqual(M.js_str(1e21), '1e+21')
        self.assertEqual(M.count(3796), '3,796')
        self.assertEqual(M.plural(1, 'case'), '1 case')
        self.assertEqual(M.plural(1234, 'case'), '1,234 cases')

    def test_money(self):
        self.assertEqual(M.money(123456), '£1,234.56')
        self.assertEqual(M.money(-150, 'S$'), '-S$1.50')
        self.assertEqual(M.plain_money(5), '0.05')
        self.assertEqual(M.plain_money(None), '')


class NameTest(unittest.TestCase):

    def test_a_typo_still_matches(self):
        self.assertEqual(M.similar_text('Vanila fudge 150g', 'Vanilla fudge 150g'), 0.92)
        self.assertEqual(M.similar_text('Vanilla fudge 150g', 'vanilla FUDGE 150 g'), 1)

    def test_words_in_any_order_and_short_forms(self):
        self.assertEqual(M.norm_name('Fudge, salted caramel 150 g'), M.norm_name('Salted caramel fudge 150g'))
        self.assertEqual(M.similar_text('Choc brownie', 'Chocolate brownie'), 1)
        self.assertEqual(M.similar_text('Rhubarb & custard 200g', 'Rhubarb and custard 200g'), 1)

    def test_different_sizes_never_match(self):
        self.assertEqual(M.similar_text('Cola cubes 200g', 'Cola cubes 250g'), 0)

    def test_shop_names(self):
        self.assertEqual(M.shop_key('Station Rd'), 'station')
        self.assertTrue(M.looks_like_stockroom('Central warehouse'))
        self.assertFalse(M.looks_like_stockroom('High Street'))


class OrderDayTest(unittest.TestCase):

    def test_ranges_and_lists(self):
        self.assertEqual(M.parse_order_days('Mon-Sat'), {'days': [1, 2, 3, 4, 5, 6], 'assumed': False})
        self.assertEqual(M.parse_order_days('Mon, Thu'), {'days': [1, 4], 'assumed': False})
        self.assertEqual(M.parse_order_days('Monday and Thursday'), {'days': [1, 4], 'assumed': False})
        self.assertEqual(M.parse_order_days('Fri-Mon'), {'days': [0, 1, 5, 6], 'assumed': False})

    def test_words(self):
        self.assertEqual(M.parse_order_days('Weekdays'), {'days': [1, 2, 3, 4, 5], 'assumed': False})
        self.assertEqual(M.parse_order_days('Daily'), {'days': [0, 1, 2, 3, 4, 5, 6], 'assumed': False})
        self.assertEqual(M.parse_order_days(''), {'days': [0, 1, 2, 3, 4, 5, 6], 'assumed': True})

    def test_lead_times_and_changes(self):
        self.assertEqual(M.parse_lead_time('48 hours'), {'days': 2, 'assumed': False})
        self.assertEqual(M.parse_lead_time('next day'), {'days': 1, 'assumed': False, 'working': False})
        self.assertEqual(M.parse_lead_time('1 week'), {'days': 7, 'assumed': False})
        self.assertEqual(M.parse_change('+30%'), 1.3)
        self.assertEqual(M.parse_change('-20%'), 0.8)
        self.assertEqual(M.parse_change('closed'), 0)
        self.assertEqual(M.describe_mult(1.3), '+30%')


class CsvTest(unittest.TestCase):

    def test_quotes_delimiters_and_line_endings(self):
        parsed = M.parse_csv('﻿a;b\r\n"x;y";" q ""z"" "\r\n')
        self.assertEqual(parsed['delimiter'], ';')
        self.assertEqual(parsed['rows'], [['a', 'b'], ['x;y', 'q "z"']])
        self.assertEqual(M.to_csv([['a', 'b,c', ' d', 'e"f', 3, 2.5, None]]), 'a,"b,c"," d","e""f",3,2.5,\r\n')

    def test_a_binary_file_is_refused(self):
        out = M.read_file('photo.jpg', '�\x00\x01' * 50)
        self.assertEqual(out['error'], 'This does not look like a text or CSV file. Save it from your spreadsheet '
                                       'as CSV (comma separated) and try again.')


if __name__ == '__main__':
    unittest.main()
