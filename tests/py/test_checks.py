"""pencilled.checks: the findings."""

import unittest

from pencilled import checks, core
from tests.py.support import build_samples, build_text


class CalendarRulesTest(unittest.TestCase):
    def test_easter(self):
        self.assertEqual([core.iso_date(checks.easter_sunday(y)) for y in (2024, 2025, 2027, 2038)],
                         ['2024-03-31', '2025-04-20', '2027-03-28', '2038-04-25'])

    def test_bank_holidays_2027(self):
        ew = [(core.iso_date(h['day']), h['name']) for h in checks.bank_holidays(2027, 'england-wales')]
        self.assertEqual(ew, [('2027-01-01', 'New Year\u2019s Day'), ('2027-03-26', 'Good Friday'), ('2027-03-29', 'Easter Monday'),
                              ('2027-05-03', 'Early May bank holiday'), ('2027-05-31', 'Spring bank holiday'),
                              ('2027-08-30', 'Summer bank holiday'), ('2027-12-27', 'Christmas Day (substitute day)'),
                              ('2027-12-28', 'Boxing Day (substitute day)')])
        scot = [core.iso_date(h['day']) for h in checks.bank_holidays(2027, 'scotland')]
        self.assertIn('2027-01-04', scot)  # 2 January falls on a Saturday
        self.assertIn('2027-11-30', scot)
        self.assertEqual(checks.bank_holidays(2027, 'none'), [])
        self.assertIn('2023-05-08', [core.iso_date(h['day']) for h in checks.bank_holidays(2023, 'england-wales')])

    def test_clock_changes(self):
        cc = [(core.iso_date(c['day']), c['atMin'], c['delta']) for c in checks.clock_changes(2027, 'Europe/London')]
        self.assertEqual(cc, [('2027-03-28', 60, 60), ('2027-10-31', 120, -60)])
        self.assertEqual(checks.clock_changes(2027, 'UTC'), [])
        self.assertEqual(checks.clock_changes(2027, 'Asia/Tokyo'), [])

    def test_real_minutes_across_the_change(self):
        ev = {'allDay': False, 'day': core.day_num(2027, 3, 27), 'start': 1320, 'endDay': core.day_num(2027, 3, 28), 'end': 360}
        self.assertEqual(checks.real_minutes(ev, 'Europe/London'), 420)
        self.assertEqual(checks.real_minutes(ev, 'UTC'), 480)


class FindingsTest(unittest.TestCase):
    def test_rota_findings(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        self.assertEqual([(f['level'], f['type']) for f in b['findings']], [('fix', 'unknown-code'), ('check', 'short-rest')])
        rest = b['findings'][1]
        self.assertEqual(rest['title'], 'Priya Shah: 9 hours between shifts')
        self.assertEqual(rest['gap'], 540)
        self.assertTrue(rest['id'].startswith('rest:'))

    def test_clashes_long_shifts_and_weeks(self):
        text = ('Name,Mon 4 Jan 2027,Tue 5 Jan 2027,Wed 6 Jan 2027,Thu 7 Jan 2027,Fri 8 Jan 2027\n'
                'Ann,07:00-21:00,07:00-21:00,07:00-21:00,07:00-21:00,07:00-21:00 & 08:00-10:00\n')
        _, b = build_text('rota.csv', text)
        types = [f['type'] for f in b['findings']]
        for t in ('clash', 'long-shift', 'long-week', 'short-rest'):
            self.assertIn(t, types)
        long_week = [f for f in b['findings'] if f['type'] == 'long-week'][0]
        self.assertEqual(long_week['title'], 'Ann: 72 hours in the week of Mon 4 Jan')  # 5 x 14 hours, and the 2 that clash

    def test_clock_change_and_bank_holiday_notes(self):
        _, b = build_samples('consulting-society-term-card.csv')
        clock = [f for f in b['findings'] if f['type'] == 'clock-change'][0]
        self.assertEqual(clock['title'], 'The clocks go forward on Sun 28 Mar 2027')
        self.assertIn('is really 15 hours', clock['detail'])
        _, b = build_samples('module-timetable.csv')
        self.assertEqual([f['type'] for f in b['findings']], ['bank-holiday'])
        _, b = build_samples('module-timetable.csv', region='none')
        self.assertEqual(b['findings'], [])

    def test_findings_are_ordered_fix_check_note(self):
        _, b = build_samples('awkward/rota-no-dates.csv')
        self.assertEqual([f['level'] for f in b['findings']], ['fix', 'check', 'note'])
        self.assertEqual(b['findings'][0]['detail'].split('. ')[1], 'It has been put in the week starting Mon 28 Dec 2026')


if __name__ == '__main__':
    unittest.main()
