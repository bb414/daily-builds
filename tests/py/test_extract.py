"""pencilled.extract: events out of grids, lists, timetables and lines."""

import unittest

from pencilled import core, extract
from tests.py.support import TODAY, build_samples, build_text


class MakeEventTest(unittest.TestCase):
    def test_defaults_and_next_day_ends(self):
        ev = extract.make_event({'id': 'x:0', 'key': 'k', 'calendar': ' Sam ', 'day': 100, 'start': 1320, 'end': 1800})
        self.assertEqual((ev['calendar'], ev['title'], ev['endDay'], ev['end'], ev['allDay']), ('Sam', 'Untitled', 101, 360, False))
        self.assertNotIn('alarm', ev)  # undefined in the JS, so left out of the JSON
        self.assertTrue(extract.make_event({'day': 5})['allDay'])

    def test_people_and_keys(self):
        self.assertEqual(extract.split_people('Sam & Alex, Priya and Jo / Kim'), ['Sam', 'Alex', 'Priya', 'Jo', 'Kim'])
        self.assertEqual(extract.norm_key('Caf\u00e9: Quiz Night!'), 'cafe quiz night')


class ExtractTest(unittest.TestCase):
    def test_rota_grid(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        priya = [e for e in b['events'] if e['calendar'] == 'Priya Shah']
        self.assertEqual([(core.iso_date(e['day']), e['title']) for e in priya][:2], [('2027-01-04', 'Early shift'), ('2027-01-05', 'Early shift')])
        self.assertEqual(priya[0]['key'], 'Priya Shah|2027-01-04|0')
        self.assertEqual({e['kind'] for e in b['events']}, {'shift', 'leave'})

    def test_rota_with_days_down_the_side(self):
        _, b = build_samples('awkward/rota-pasted-from-email.txt')
        tom = [e for e in b['events'] if e['calendar'] == 'Tom']
        self.assertEqual((core.iso_date(tom[0]['day']), tom[0]['start'], tom[0]['end']), ('2027-01-11', 840, 1320))
        self.assertEqual(tom[0]['src']['r'], 3)  # cells are mapped back to the original rows and columns

    def test_list_with_weekday_typo(self):
        _, b = build_samples('consulting-society-term-card.csv')
        types = [f['type'] for f in b['findings']]
        self.assertIn('weekday', types)
        marathon = [e for e in b['events'] if e['title'].startswith('24-hour')][0]
        self.assertEqual((marathon['start'], marathon['end'], marathon['endDay'] - marathon['day']), (1080, 600, 1))
        self.assertEqual(marathon['notes'], 'Lead: Olu \u00b7 Overnight, sleeping bags welcome')

    def test_weekly_timetable_rows(self):
        _, b = build_samples('module-timetable.csv')
        law = [e for e in b['events'] if e['title'] == 'LAW215 Company Law: Workshop']
        self.assertEqual([e['week'] for e in law], [2, 4, 8, 10])
        self.assertEqual(core.iso_date(law[0]['day']), '2027-01-20')

    def test_timetable_grid(self):
        _, b = build_samples('awkward/timetable-grid.ods')
        self.assertTrue(all(e['kind'] == 'class' for e in b['events']))
        self.assertTrue(any(e['location'] for e in b['events']))

    def test_fixture_lines(self):
        _, b = build_samples('fixtures-2nd-xv-pasted.txt')
        first = b['events'][0]
        self.assertEqual((first['title'], first['homeaway'], first['start'], first['guessedEnd']), ('v Hollingbury Hawks II (H)', 'H', 870, True))
        vikings = b['events'][1]
        self.assertEqual((vikings['location'], vikings['notes']), ('Longhill Fields', 'Meet 12:45'))
        self.assertNotIn('No fixture', [e['title'] for e in b['events']])

    def test_29_february_without_a_year_fails_as_the_app_does(self):
        st, b = build_text('nights.txt', 'Club nights\n12 Jan Quiz 8pm\n29/02 Leap night 7pm\n')
        self.assertEqual(b['events'], [])
        self.assertEqual(b['findings'][0]['detail'].split('.')[0], "Cannot read properties of null (reading 'y')")

    def test_extract_lines_directly(self):
        r = extract.extract_lines(['Sat 6 Feb 2027 v Hove (H) 1pm', 'Bring boots.'], {'ref': TODAY}, 'x')
        self.assertEqual(r['events'][0]['notes'], 'Bring boots.')
        self.assertEqual(r['events'][0]['key'], 'Fixtures|v|hove|H')


if __name__ == '__main__':
    unittest.main()
