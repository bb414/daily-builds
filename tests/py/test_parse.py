"""pencilled.parse: the dates and times people write."""

import unittest

from pencilled import core, parse


class TimeTest(unittest.TestCase):
    def test_single_times(self):
        self.assertEqual(parse.parse_time('7pm')['min'], 1140)
        self.assertEqual(parse.parse_time('KO 2.30pm'), {'min': 870, 'half': 'pm', 'exact': True})
        self.assertEqual(parse.parse_time('1930')['min'], 1170)
        self.assertEqual(parse.parse_time('noon')['min'], 720)
        self.assertTrue(parse.parse_time('midnight')['midnight'])
        self.assertEqual(parse.parse_time('07:00')['exact'], True)
        self.assertEqual(parse.parse_time('7')['exact'], False)
        self.assertIsNone(parse.parse_time('25:00'))
        self.assertIsNone(parse.parse_time('13pm'))
        self.assertEqual(parse.parse_time('1230pm')['min'], 750)
        self.assertEqual(parse.parse_time('1015am')['min'], 615)

    def test_ranges(self):
        self.assertEqual(parse.parse_time_range('7-3'), {'start': 420, 'end': 900, 'openEnd': False, 'notes': ['finish read as 15:00']})
        self.assertEqual(parse.parse_time_range('2-10')['start'], 840)
        self.assertEqual(parse.parse_time_range('9-5pm'), {'start': 540, 'end': 1020, 'openEnd': False, 'notes': []})
        self.assertEqual(parse.parse_time_range('10 till late'), {'start': 600, 'end': None, 'openEnd': True, 'notes': ['no finish time given']})
        overnight = parse.parse_time_range('22:00-06:00')
        self.assertEqual((overnight['end'], overnight['notes']), (1800, ['finishes the next day']))
        self.assertIsNone(parse.parse_time_range('Dover'))
        self.assertEqual(parse.parse_time_range('11am-1')['end'], 780)
        self.assertEqual(parse.parse_time_range('12-12'), {'start': 720, 'end': 1440, 'openEnd': False, 'notes': ['finish read as midnight']})
        self.assertEqual(parse.parse_time_range('midnight-8am')['end'], 480)

    def test_tbc_and_durations(self):
        for s in ('TBC', 't.b.c.', 'to be confirmed', '??', '-'):
            self.assertTrue(parse.is_tbc(s), s)
        self.assertFalse(parse.is_tbc('tbc soon'))
        self.assertEqual([parse.parse_duration(s) for s in ('90 mins', '1h30', '1.5 hours', '2 hrs', '45m', '1:15', 'soon')],
                         [90, 90, 90, 120, 45, 75, None])


class DateTest(unittest.TestCase):
    def test_written_dates(self):
        self.assertEqual(parse.parse_date('Saturday the 9th of January, 2027'),
                         {'y': 2027, 'm': 1, 'd': 9, 'wd': 5, 'numeric': False, 'rest': ''})
        self.assertEqual(parse.parse_date('04/01', 'mdy')['m'], 4)
        self.assertEqual(parse.parse_date('04/01')['m'], 1)
        self.assertEqual(parse.parse_date('13/01', 'mdy')['m'], 1)  # a 13th month cannot be, so it swaps
        self.assertEqual(parse.parse_date('2027-01-04T09:30')['rest'], '09:30')
        self.assertTrue(parse.parse_date('31/02/2027')['invalid'])
        self.assertEqual(parse.parse_date('Mon'), {'wd': 0, 'weekdayOnly': True, 'dayOfMonth': None})
        self.assertEqual(parse.parse_date('4 jan 19:30')['rest'], '19:30')
        self.assertIsNone(parse.parse_date('next week'))

    def test_order_vote(self):
        self.assertEqual(parse.vote_order(['13/01/2027', '04/01']), {'order': 'dmy', 'sure': True})
        self.assertEqual(parse.vote_order(['01/13/2027']), {'order': 'mdy', 'sure': True})
        self.assertEqual(parse.vote_order(['04/01']), {'order': 'dmy', 'sure': False})
        self.assertEqual(parse.vote_order(['7.30pm', '13.01', '9-15']), {'order': 'dmy', 'sure': False})  # not whole dates

    def test_years_left_off(self):
        ref = core.day_num(2026, 12, 24)
        self.assertEqual(parse.resolve_year(1, 9, None, {'ref': ref})['y'], 2027)
        self.assertEqual(parse.resolve_year(12, 1, None, {'ref': ref})['y'], 2026)
        # the weekday picks the year only between years that both fit
        self.assertEqual(parse.resolve_year(1, 9, 5, {'ref': ref}), {'y': 2027, 'byWeekday': False})
        self.assertEqual(parse.resolve_year(2, 29, None, {'ref': ref}), {'y': 2028, 'byWeekday': False})  # the nearest leap year

    def test_weeks(self):
        self.assertEqual(parse.parse_weeks('wk 1-3, 7 & 9'), [1, 2, 3, 7, 9])
        self.assertEqual(parse.parse_weeks('1-5 7-11'), [1, 2, 3, 4, 5, 7, 8, 9, 10, 11])
        self.assertEqual(parse.parse_weeks('odd', 6), [1, 3, 5])
        self.assertEqual(parse.parse_weeks('all', 3), [1, 2, 3])
        self.assertIsNone(parse.parse_weeks('weeks 5-1'))
        self.assertEqual(parse.parse_weeks('w1-3'), [1, 2, 3])
        self.assertEqual(parse.parse_weeks('all weeks', 3), [1, 2, 3])

    def test_context_lines(self):
        ctx = parse.find_context(['Rota for w/c 11/01/27 - shout if you can\'t do yours!'])
        self.assertEqual((ctx['weekStart']['d'], ctx['weekStart']['m'], ctx['weekStart']['y']), (11, 1, 2027))
        ctx = parse.find_context(['Spring term 2027 timetable: Week 1 begins Monday 11 January 2027'])
        self.assertEqual(ctx['termStart']['d'], 11)
        self.assertEqual(ctx['year'], 2027)
        self.assertEqual(parse.find_context(['the 2026/27 season'])['season'], {'from': 2026, 'to': 2027})
        self.assertNotIn('season', parse.find_context(['season 2026/29']))


if __name__ == '__main__':
    unittest.main()
