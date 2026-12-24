"""pencilled.ics: calendar files in, repeats and time zones."""

import unittest

from pencilled import core, ics
from pencilled.jscompat import JSError
from tests.py.support import TODAY, sample_bytes


def cal(*lines):
    return '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0'] + list(lines) + ['END:VCALENDAR']) + '\r\n'


class ReadingTest(unittest.TestCase):
    def test_unfold_and_unescape(self):
        lines = ics.unfold_ics('A:one\r\n two\r\nB:x\\, y\\nz\r\n')
        self.assertEqual(lines[:2], ['A:onetwo', 'B:x\\, y\\nz'])
        self.assertEqual(ics.unescape_text('x\\, y\\nz\\;'), 'x, y\nz;')

    def test_property_lines(self):
        p = ics.parse_prop_line('DTSTART;TZID="(UTC+01:00) Amsterdam, Berlin":20270122T100000')
        self.assertEqual((p['name'], p['params'], p['value']), ('DTSTART', {'TZID': '(UTC+01:00) Amsterdam, Berlin'}, '20270122T100000'))
        p = ics.parse_prop_line('item1.SUMMARY;QUOTED-PRINTABLE:x')
        self.assertEqual((p['name'], p['params']['ENCODING']), ('SUMMARY', 'QUOTED-PRINTABLE'))
        self.assertIsNone(ics.parse_prop_line('no colon here'))

    def test_quoted_printable_over_several_lines(self):
        self.assertEqual(ics.unfold_ics('SUMMARY;ENCODING=QUOTED-PRINTABLE:one =\r\ntwo =\r\nthree\r\nX:y')[:2],
                         ['SUMMARY;ENCODING=QUOTED-PRINTABLE:one two three', 'X:y'])

    def test_quoted_printable(self):
        self.assertEqual(ics.decode_qp('Dentist =E2=80=93 check-up', 'UTF-8'), 'Dentist \u2013 check-up')
        self.assertEqual(ics.decode_qp('Caf=E9', 'ISO-8859-1'), 'Caf\u00e9')

    def test_not_a_calendar(self):
        with self.assertRaisesRegex(JSError, 'no BEGIN:VCALENDAR'):
            ics.parse_ics('hello')

    def test_zone_names_with_a_prefix_and_in_three_parts(self):
        self.assertEqual(ics.resolve_zone_name('America/Argentina/Buenos_Aires'), 'America/Argentina/Buenos_Aires')
        self.assertEqual(ics.resolve_zone_name('/mozilla.org/20070129_1/Europe/London'), 'Europe/London')
        self.assertEqual(ics.resolve_zone_name('Custom/Europe/Paris'), 'Europe/Paris')
        self.assertEqual(ics.resolve_zone_name('/mozilla.org/20070129_1/America/Argentina/Buenos_Aires'), 'America/Argentina/Buenos_Aires')
        self.assertEqual(ics.resolve_zone_name('/softwarestudio.org/Olson_20011030_5/America/Indiana/Knox'), 'America/Indiana/Knox')
        # a zone defined in the file is used only when it really is one
        self.assertEqual(ics.resolve_zone_name('Shop Time', {'Shop Time': []}), 'vtz:Shop Time')
        self.assertIsNone(ics.resolve_zone_name('Shop Time', {'Shop Time': {'not': 'a zone'}}))
        self.assertIsNone(ics.resolve_zone_name('constructor', {}))

    def test_dates_durations_and_zones(self):
        self.assertEqual(ics.parse_ics_date('20270104T070000Z'), {'day': 20822, 'min': 420, 'utc': True})
        self.assertEqual(ics.parse_ics_date('20270104'), {'day': 20822, 'min': None, 'utc': False})
        self.assertIsNone(ics.parse_ics_date('20270230'))
        self.assertEqual(ics.parse_ics_duration('PT1H30M'), 90)
        self.assertEqual(ics.parse_ics_duration('-P1W'), -10080)
        self.assertEqual(ics.resolve_zone_name('GMT Standard Time'), 'Europe/London')
        self.assertEqual(ics.resolve_zone_name('europe/london'), 'Europe/London')
        self.assertEqual(ics.resolve_zone_name('us/eastern'), 'us/eastern')  # a link: Intl answers with another name, so it is kept
        self.assertIsNone(ics.resolve_zone_name('constructor'))
        self.assertEqual(ics.resolve_zone_name('/mozilla.org/20050126_1/Europe/Paris'), 'Europe/Paris')
        self.assertEqual(ics.resolve_zone_name('(UTC+01:00) Brussels, Copenhagen, Madrid, Paris'), 'Europe/Paris')
        self.assertEqual(ics.resolve_zone_name('Mine', {'Mine': []}), 'vtz:Mine')
        self.assertIsNone(ics.resolve_zone_name('Olympus Mons Time'))


class RepeatTest(unittest.TestCase):
    def days(self, rule, start, until=None):
        return [core.iso_date(d) for d in ics.expand_rule(ics.parse_rrule(rule), start, until, 2000)['days']]

    def test_common_rules(self):
        start = core.day_num(2027, 1, 12)
        self.assertEqual(self.days('FREQ=MONTHLY;BYDAY=2TU;COUNT=3', start), ['2027-01-12', '2027-02-09', '2027-03-09'])
        self.assertEqual(self.days('FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4', start), ['2027-01-12', '2027-01-14', '2027-01-19', '2027-01-21'])
        self.assertEqual(self.days('FREQ=DAILY;INTERVAL=3;UNTIL=20270120', start), ['2027-01-12', '2027-01-15', '2027-01-18'])
        self.assertEqual(self.days('FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3', core.day_num(2027, 1, 31)), ['2027-01-31', '2027-02-28', '2027-03-31'])
        # a date that does not exist in a year is skipped, as RFC 5545 says
        self.assertEqual(self.days('FREQ=YEARLY;COUNT=2', core.day_num(2028, 2, 29)), ['2028-02-29', '2032-02-29'])
        last = self.days('FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=3', core.day_num(2027, 1, 29))
        self.assertEqual(last, ['2027-01-29', '2027-02-26', '2027-03-31'])

    def test_endless_rules_stop(self):
        ex = ics.expand_rule(ics.parse_rrule('FREQ=DAILY'), TODAY, None, 50)
        self.assertEqual((len(ex['days']), ex['capped']), (50, True))
        ex = ics.expand_rule(ics.parse_rrule('FREQ=WEEKLY'), TODAY, TODAY + 70, 2000)
        self.assertEqual((len(ex['days']), ex['capped']), (11, True))  # an endless rule that reaches the window
        self.assertFalse(ics.expand_rule(ics.parse_rrule('FREQ=WEEKLY;COUNT=3'), TODAY, TODAY + 7, 2000)['capped'])

    def test_old_rules_still_reach_this_year(self):
        start = core.day_num(2020, 1, 1)
        ex = ics.expand_rule(ics.parse_rrule('FREQ=DAILY;INTERVAL=3'), start, TODAY + 9, 2000, TODAY)
        self.assertEqual(ex['days'][0] - TODAY, (start - TODAY) % 3)
        self.assertEqual(ics.expand_rule(ics.parse_rrule('FREQ=WEEKLY;COUNT=10'), start, None, 2000, TODAY)['days'], [])

    def test_rule_numbers_must_be_whole(self):
        self.assertEqual(ics.parse_rrule('FREQ=WEEKLY;INTERVAL=1.5;COUNT=x;BYMONTHDAY=1,2.5,-3'),
                         {'FREQ': 'WEEKLY', 'BYMONTHDAY': [1, -3], 'INTERVAL': 1})
        self.assertEqual(ics.parse_vcs_rule('MP1 2- FR #3')['BYDAY'], [{'n': -2, 'wd': 4}])

    def test_vcalendar_rules(self):
        self.assertEqual(ics.parse_vcs_rule('W1 TU #4'), {'INTERVAL': 1, 'FREQ': 'WEEKLY', 'COUNT': 4, 'BYDAY': [{'n': 0, 'wd': 1}]})
        self.assertEqual(ics.parse_vcs_rule('MD1 15 #5')['BYMONTHDAY'], [15])


class EventsTest(unittest.TestCase):
    def test_the_outlook_export(self):
        r = ics.ics_to_events(core.decode_text(sample_bytes('outlook-calendar-export.ics'))['text'], {'tz': 'Europe/London', 'ref': TODAY}, 's1')
        evs = r['events']
        checkins = [e for e in evs if 'weekly check-in' in e['title']]
        self.assertEqual(len(checkins), 11)  # twelve weeks, less the one taken out with EXDATE
        moved = [e for e in checkins if e.get('moved')][0]
        self.assertEqual((core.iso_date(moved['day']), moved['start'], moved['location']), ('2027-01-28', 900, 'Coombe Cycles, Station Road'))
        self.assertEqual(r['calendarNames'], ['Work calendar'])
        off = [e for e in evs if e['title'] == 'Out of office'][0]
        self.assertEqual((off['allDay'], off['endDay'] - off['day'], off['transp']), (True, 2, 'TRANSPARENT'))
        self.assertEqual(len([e for e in evs if e['status'] == 'CANCELLED']), 1)

    def test_vcalendar_and_utc_times(self):
        r = ics.ics_to_events(core.decode_text(sample_bytes('awkward/old-phone-export.vcs'))['text'], {'tz': 'Europe/London', 'ref': TODAY}, 's1')
        self.assertEqual([e['title'] for e in r['events']], ['Dentist \u2013 check-up'] + ['Five-a-side'] * 4)
        self.assertEqual(r['events'][1]['location'], 'Goldstone Sports Centre, court 3')

    def test_cancelled_occurrence_and_unknown_zone(self):
        text = cal('BEGIN:VEVENT', 'UID:u1', 'SUMMARY:Stand-up', 'DTSTART;TZID=Europe/London:20270104T093000', 'DURATION:PT15M',
                   'RRULE:FREQ=WEEKLY;COUNT=3', 'END:VEVENT',
                   'BEGIN:VEVENT', 'UID:u1', 'RECURRENCE-ID;TZID=Europe/London:20270111T093000', 'STATUS:CANCELLED',
                   'DTSTART;TZID=Europe/London:20270111T093000', 'END:VEVENT',
                   'BEGIN:VEVENT', 'UID:u2', 'SUMMARY:Far away', 'DTSTART;TZID=Nowhere:20270105T100000', 'END:VEVENT')
        r = ics.ics_to_events(text, {'tz': 'Europe/London', 'ref': TODAY}, 's1')
        self.assertEqual([core.iso_date(e['day']) for e in r['events'] if e['title'] == 'Stand-up'], ['2027-01-04', '2027-01-18'])
        self.assertEqual(r['issues'], [{'type': 'unknown-zone', 'text': 'Nowhere'}])

    def test_times_follow_the_chosen_zone(self):
        text = cal('BEGIN:VEVENT', 'UID:u', 'SUMMARY:Call', 'DTSTART:20270701T150000Z', 'DTEND:20270701T160000Z', 'END:VEVENT')
        london = ics.ics_to_events(text, {'tz': 'Europe/London'}, 's')['events'][0]
        tokyo = ics.ics_to_events(text, {'tz': 'Asia/Tokyo'}, 's')['events'][0]
        self.assertEqual((london['start'], tokyo['start'], tokyo['day'] - london['day']), (960, 0, 1))


if __name__ == '__main__':
    unittest.main()
