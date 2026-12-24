"""pencilled.extract: events out of grids, lists, timetables and lines."""

import unittest

from pencilled import core, extract
from tests.py.support import TODAY, build_fixture, build_samples, build_text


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

    def test_29_february_without_a_year_goes_to_the_nearest_leap_year(self):
        st, b = build_text('nights.txt', 'Club nights\n12 Jan Quiz 8pm\n29/02 Leap night 7pm\n')
        self.assertEqual([core.iso_date(e['day']) for e in b['events']], ['2027-01-12', '2028-02-29'])
        self.assertEqual(b['events'][1]['key'], 'Club nights|2028-02-29|leap night')

    def test_extract_lines_directly(self):
        r = extract.extract_lines(['Sat 6 Feb 2027 v Hove (H) 1pm', 'Bring boots.'], {'ref': TODAY}, 'x')
        self.assertEqual(r['events'][0]['notes'], 'Bring boots.')
        # the calendar name is in the key, so two files never share IDs
        self.assertEqual(r['events'][0]['key'], 'Fixtures|v|hove|H')
        named = extract.extract_lines(['Sat 6 Feb 2027 v Hove (H) 1pm'], {'ref': TODAY, 'calendarName': 'Hockey', 'homeVenue': 'The Rec'}, 'x')
        self.assertEqual((named['events'][0]['key'], named['events'][0]['location']), ('Hockey|v|hove|H', 'The Rec'))

    def test_the_title_line_is_marked(self):
        r = extract.extract_lines(['Hockey firsts: spring', 'Sat 6 Feb 2027 v Hove (H) 1pm'], {'ref': TODAY}, 'x')
        self.assertEqual(r['cells'][0], {'role': 'title'})
        self.assertEqual(r['events'][0]['calendar'], 'Hockey firsts')
        self.assertEqual(r['events'][0]['key'], 'Hockey firsts|v|hove|H')

    def test_venues_after_the_home_or_away_mark(self):
        _, b = build_fixture('netball-venues.txt')
        got = [(e['title'], e['location'], e['notes'], core.hm(e['start'])) for e in b['events']]
        self.assertEqual(got[0], ('v Lewes Larks (H)', 'Riverside Leisure Centre', '', '19:30'))
        self.assertEqual(got[1][1], 'Withdean Sports Hall, Court 2')
        # a bare "meet 7.30" before an 8.15pm start is the evening; "meet 19:00" is as written
        self.assertEqual(got[2], ('v Crawley Comets (A)', 'Hampden Park', 'Meet 19:30', '20:15'))
        self.assertEqual(got[4][2], 'Meet 13:00')
        self.assertEqual(got[6][2], 'Meet 19:00')
        # more than eight words after the mark is not a place, and no opponent means no venue
        self.assertEqual(got[5][1], '')
        self.assertEqual(got[7][:2], ('Training at the club', ''))

    def test_a_title_line_under_a_name_you_chose(self):
        r = extract.extract_lines(['Hockey firsts: spring', 'Sat 6 Feb 2027 v Hove (H) 1pm'], {'ref': TODAY, 'calendarName': 'Ladies firsts'}, 'x')
        self.assertEqual(r['cells'][0], {'role': 'title'})
        self.assertEqual(r['events'][0]['calendar'], 'Ladies firsts')

    def test_lines_with_no_dates(self):
        r = extract.extract_lines(['Team notes', 'Bring water.'], {'ref': TODAY, 'sourceName': 'notes.txt'}, 'x')
        self.assertEqual((r['events'], r['issues']), ([], [{'type': 'no-dates', 'text': 'notes.txt'}]))
        self.assertEqual(extract.extract_lines(['Team notes'], {'ref': TODAY}, 'x')['issues'], [{'type': 'no-dates', 'text': 'Team notes'}])
        self.assertEqual(extract.extract_lines(['', '  '], {'ref': TODAY}, 'x')['issues'], [])
        _, b = build_text('team-notes.txt', 'Team notes\nBring water.\nKit is in the shed, ask Jo for the key.\n')
        self.assertEqual([f['title'] for f in b['findings']], ['No dates in team-notes.txt'])

    def test_a_time_that_cannot_be_read_keeps_the_entry(self):
        _, b = build_text('quiz.csv', 'Date,Event,Time\n12/01/2027,Quiz,evening\n')
        self.assertTrue(b['events'][0]['allDay'])
        f = [f for f in b['findings'] if f['type'] == 'unread'][0]
        self.assertIn('The entry is kept as an all-day one.', f['detail'])

    def test_lists_from_two_files_never_share_ids(self):
        text = 'Date,Event,Time\n12/01/2027,Quiz,19:00\n19/01/2027,Quiz,19:00\n'
        _, a = build_text('quiz.csv', text)
        _, b = build_text('social.csv', text)
        self.assertEqual((a['events'][0]['key'], b['events'][0]['key']), ('Quiz|2027-01-12|quiz', 'Social|2027-01-12|quiz'))

    def test_a_title_from_elsewhere_in_the_document(self):
        from pencilled import layout, sheets
        rows = [[sheets.text_cell(x) for x in r] for r in [['Date', 'Time', 'Who'], ['Sat 13 March 2027', '9-1', 'Ali']]]
        an = layout.analyse_table({'rows': rows}, {'ref': TODAY})
        r = extract.extract_list(rows, an, {'ref': TODAY, 'titleFallback': 'Stewards'}, 'x')
        self.assertEqual((r['events'][0]['title'], r['events'][0]['calendar']), ('Stewards', 'Ali'))

    def test_matched_text_is_cut_where_it_was_found(self):
        r = extract.extract_lines(['Hockey', 'Sat 6 Feb 2027 v hove h 2pm'], {'ref': TODAY}, 'x')
        self.assertEqual((r['events'][0]['title'], r['events'][0]['homeaway']), ('v hove (H)', 'H'))

    def test_all_day_events_end_the_next_day(self):
        ev = extract.make_event({'id': 'x', 'key': 'k', 'day': 10, 'allDay': True, 'title': 'Away \u2013 day'})
        self.assertEqual((ev['endDay'], ev['title']), (11, 'Away \u2013 day'))


if __name__ == '__main__':
    unittest.main()
