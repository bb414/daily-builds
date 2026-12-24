"""pencilled.checks: the findings."""

import unittest

from pencilled import checks, core
from tests.py.support import build_fixture, build_samples, build_text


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

    def test_at_most_forty_of_a_kind(self):
        rows = ['Date,Start,End,Event,Who'] + ['2027-01-25,09:00,17:00,Job %d,Bea' % (i + 1) for i in range(50)]
        _, b = build_text('jobs.csv', '\n'.join(rows) + '\n')
        types = [f['type'] for f in b['findings']]
        self.assertEqual(types.count('clash'), 40)
        more = [f for f in b['findings'] if f['type'] == 'more']
        self.assertEqual(len(more), 1)
        self.assertEqual(more[0]['title'], 'And 1185 more findings like those above')  # 50 x 49 / 2 = 1225 clashes in all
        self.assertEqual((more[0]['level'], len(more[0]['ids'])), ('note', 2000))
        self.assertEqual(types[-1], 'more')

    def test_a_wrong_day_name_in_a_rota_heading_keeps_the_date(self):
        _, b = build_fixture('rota-wrong-day-name.csv')
        f = [f for f in b['findings'] if f['type'] == 'weekday'][0]
        self.assertEqual(f['fixes'], [{'id': 'keep', 'label': 'It is Wed 10 Feb'}])
        self.assertEqual(f['detail'], '10 February 2027 is a Wednesday, not a Tuesday. The columns either side run in order, '
                                      'so the date is most likely right and the shifts stay on it.')
        # in a list, where the day was typed by hand, either could be the typo
        _, b = build_samples('fixtures-2nd-xv-pasted.txt')
        f = [f for f in b['findings'] if f['type'] == 'weekday'][0]
        self.assertEqual(f['fixes'][0]['id'][:5], 'move:')

    def test_rest_check_can_be_turned_off(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx', restHours=0)
        self.assertNotIn('short-rest', [f['type'] for f in b['findings']])
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx', restHours=8)
        self.assertNotIn('short-rest', [f['type'] for f in b['findings']])  # the shortest rest is 9 hours

    def test_unread_times_and_endless_repeats_are_worded_for_what_happened(self):
        issues = [{'type': 'unread', 'sourceId': 's1', 'r': 2, 'c': 1, 'text': 'evening', 'kept': True, 'reason': 'could not read "evening" as a time'},
                  {'type': 'unread', 'sourceId': 's1', 'r': 3, 'c': 1, 'text': '??', 'reason': 'no idea'},
                  {'type': 'capped', 'sourceId': 's1', 'count': 1}, {'type': 'capped', 'sourceId': 's2', 'count': 3}]
        f = checks.run_checks([], issues, {'tz': 'Europe/London', 'ref': core.day_num(2027, 1, 1)})
        self.assertEqual(f[0]['detail'], 'Could not read "evening" as a time. The entry is kept as an all-day one. '
                                         'Change the time in your file and open it again.')
        self.assertTrue(f[1]['detail'].endswith('It is left out. Change it in your file and open it again, or add the event by hand.'))
        self.assertEqual(f[2]['detail'], 'One repeating event never stops, so it is shown from two years ago to three years ahead.')
        self.assertEqual(f[3]['detail'], '3 repeating events never stop, so they are shown from two years ago to three years ahead.')


class MineTest(unittest.TestCase):
    def test_names_in_any_script(self):
        self.assertEqual(checks.name_words(' Dr. Zo\u00eb  Hart-Smith '), 'dr zoe hart smith')
        self.assertTrue(checks.same_name('Zo\u00eb', 'Zoe'))
        self.assertTrue(checks.same_name('Zoe\u0308 Hart', 'zoe'))  # the accent written as a separate mark
        self.assertFalse(checks.same_name('Zo\u00eb', 'Zo'))
        self.assertTrue(checks.same_name('Priya-Shah', 'Priya Shah'))
        self.assertTrue(checks.same_name('\u674e\u660e', '\u674e\u660e'))
        self.assertTrue(checks.same_name('\u0141ukasz Nowak', '\u0142ukasz'))
        self.assertFalse(checks.same_name('\u0141ukasz', 'Lukasz'))  # a letter of its own, not an accent

    def test_entries_added_by_hand_belong_to_whoever_they_were_added_for(self):
        st, b = build_samples('rota-w-c-4-jan-2027.xlsx', me='Priya')
        from pencilled import session
        session.add_event(st, {'calendar': 'Tom Okafor', 'title': 'Dentist', 'day': b['events'][0]['day'], 'start': 600, 'end': 660})
        b = session.build(st)
        self.assertNotIn('my-clash', [f['type'] for f in b['findings']])
        self.assertNotIn('added:1', [e['id'] for e in checks.my_events(b['events'], 'Priya')])

    def test_same_name(self):
        self.assertTrue(checks.same_name('Priya', 'Priya Shah'))
        self.assertTrue(checks.same_name('priya shah', ' Priya  Shah '))
        self.assertTrue(checks.same_name("O'Neil", 'ONeil'))
        self.assertFalse(checks.same_name('Sam', 'Samira'))
        self.assertFalse(checks.same_name('Priya Shah', 'Priya Patel'))
        self.assertFalse(checks.same_name('', ''))
        self.assertFalse(checks.same_name('!!', '??'))

    def test_your_rows_and_your_own_calendars(self):
        _, b = build_samples('awkward/rota-pasted-from-email.txt', 'module-timetable.csv', 'fixtures-2nd-xv-pasted.txt', me='Priya')
        mine = checks.my_events(b['events'], 'Priya')
        self.assertEqual(list(dict.fromkeys(e['calendar'] for e in mine)), ['Priya', 'Module timetable', 'Fenwick Vale RFC 2nd XV'])
        self.assertEqual(checks.my_events(b['events'], ''), [])
        clashes = [f for f in b['findings'] if f['type'] == 'my-clash']
        self.assertEqual([f['title'] for f in clashes], ['Your Mon 11 Jan: two schedules at once', 'Your Tue 12 Jan: two schedules at once',
                                                         'Your Sat 16 Jan: two schedules at once'])
        self.assertEqual(clashes[2]['detail'], 'Shift 07:00\u201315:00 (rota-pasted-from-email.txt) overlaps v Saltdean Vikings (A) '
                                               '14:00\u201316:00 (fixtures-2nd-xv-pasted.txt).')
        self.assertEqual((clashes[0]['level'], clashes[0]['calendar']), ('check', 'Priya'))
        # without a name, nobody's schedules are put side by side
        _, b = build_samples('awkward/rota-pasted-from-email.txt', 'module-timetable.csv', 'fixtures-2nd-xv-pasted.txt')
        self.assertNotIn('my-clash', [f['type'] for f in b['findings']])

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
