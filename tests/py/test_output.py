"""pencilled.output: .ics, CSV, .xlsx and messages."""

import datetime
import unittest

from pencilled import core, output
from tests.py.support import NOW, build_fixture, build_samples, expand, icalendar, parse_ics, read_xlsx_openpyxl


class ICSTest(unittest.TestCase):
    def test_folding_never_splits_a_character(self):
        line = 'DESCRIPTION:' + '\u00e9' * 40 + '\U0001F370' * 10
        parts = output.fold_line(line).split('\r\n')
        self.assertTrue(all(len(p.encode('utf-8')) <= 75 for p in parts))
        self.assertEqual(''.join(p[1:] if i else p for i, p in enumerate(parts)), line)

    def test_escaping_and_ids(self):
        self.assertEqual(output.ics_escape('a,b;c\\d\ne'), 'a\\,b\\;c\\\\d\\ne')
        self.assertEqual(output.uid_for({'key': 'Priya Shah|2027-01-04|0', 'kind': 'shift'}, ''), 'nwhvfq0caj065@pencilled-in')
        self.assertEqual(output.uid_for({'key': 'uid:abc|2027-01-05', 'kind': 'imported', 'uid': 'abc|2027-01-05'}), 'abc-2027-01-05')

    def test_vtimezone_for_london(self):
        lines = output.vtimezone('Europe/London', 2027)
        self.assertIn('RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU', lines)
        self.assertIn('DTSTART:19701025T020000', lines)
        self.assertEqual(output.vtimezone('UTC', 2027), [])
        self.assertEqual(output.vtimezone('Asia/Tokyo', 2027)[3:5], ['DTSTART:19700101T000000', 'TZOFFSETFROM:+0900'])

    def test_rota_calendar_is_valid_and_complete(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        evs = [e for e in b['events'] if e['calendar'] == 'Priya Shah']
        text = output.to_ics(evs, {'name': 'Priya Shah', 'now': NOW, 'alarm': 60})
        self.assertTrue(text.startswith('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'))
        self.assertTrue(text.endswith('END:VCALENDAR\r\n'))
        self.assertEqual(text, output.to_ics(evs, {'name': 'Priya Shah', 'now': NOW, 'alarm': 60}))
        self.assertIn('DTSTART;TZID=Europe/London:20270104T070000', text)
        self.assertIn('TRIGGER:-PT60M', text)
        if icalendar is None:
            self.skipTest('icalendar is not installed')
        c = parse_ics(text)
        vevents = [x for x in c.walk('VEVENT')]
        self.assertEqual(len(vevents), 5)
        first = vevents[0]
        self.assertEqual(first.decoded('DTSTART'), datetime.datetime(2027, 1, 4, 7, 0, tzinfo=first.decoded('DTSTART').tzinfo))
        self.assertEqual(str(first['SUMMARY']), 'Early shift')
        self.assertEqual(len(first.walk('VALARM')), 1)

    def test_joined_repeats_expand_to_the_same_events(self):
        _, b = build_samples('consulting-society-term-card.csv')
        live = [e for e in b['events'] if e['status'] != 'CANCELLED']
        text = output.to_ics(b['events'], {'name': 'Term', 'now': NOW, 'join': True})
        self.assertIn('RRULE:FREQ=WEEKLY;COUNT=10', text)
        self.assertIn('EXDATE;TZID=Europe/London:20270216T183000', text)
        occurrences = expand(text)
        if occurrences is None:
            self.skipTest('icalendar or recurring_ical_events is not installed')
        self.assertEqual(len(occurrences), len(live))
        got = sorted(o.decoded('DTSTART').strftime('%Y-%m-%d') for o in occurrences)
        self.assertEqual(got, sorted(core.iso_date(e['day']) for e in live))

    def test_utc_and_all_day_events(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        leave = [e for e in b['events'] if e['kind'] == 'leave']
        text = output.to_ics(leave + b['events'][:1], {'tz': 'UTC', 'now': NOW})
        self.assertIn('DTSTART;VALUE=DATE:20270104', text)
        self.assertIn('DTSTART:20270104T070000Z', text)
        self.assertNotIn('VTIMEZONE', text)
        if icalendar is not None:
            self.assertEqual(len(parse_ics(text).walk('VEVENT')), len(leave) + 1)


class SpreadsheetOutputTest(unittest.TestCase):
    def test_csv_quoting(self):
        self.assertEqual(output.to_csv([['a', 'b,c', ' d', 'e"f', None, 3.5]]), 'a,"b,c"," d","e""f",,3.5\r\n')

    def test_google_and_outlook_csv(self):
        _, b = build_samples('fixtures-2nd-xv-pasted.txt')
        g = output.to_google_csv(b['events']).split('\r\n')
        self.assertEqual(g[0], 'Subject,Start Date,Start Time,End Date,End Time,All Day Event,Description,Location,Private')
        self.assertEqual(g[1], 'v Hollingbury Hawks II (H),01/09/2027,2:30 PM,01/09/2027,4:30 PM,False,,,False')
        o = output.to_outlook_csv(b['events'], {'alarm': 30}).split('\r\n')
        self.assertEqual(o[1].split(',')[:9], ['v Hollingbury Hawks II (H)', '09/01/2027', '14:30:00', '09/01/2027', '16:30:00',
                                               'False', 'True', '09/01/2027', '14:00:00'])
        tbc = [r for r in o if 'time TBC' in r][0]
        self.assertIn('True,False,,', tbc)

    def test_xlsx_opens_with_dates_and_times(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        data = output.to_xlsx([output.events_sheet(b['events'], 'Europe/London')])
        self.assertEqual(data[:4], b'PK\x03\x04')
        wb = read_xlsx_openpyxl(data)
        if wb is None:
            self.skipTest('openpyxl is not installed')
        ws = wb['Events']
        self.assertEqual([c.value for c in ws[1]][:3], ['Calendar', 'Date', 'Start'])
        self.assertEqual(ws['A2'].value, 'Aisha Begum')
        self.assertEqual(ws['B2'].value, datetime.datetime(2027, 1, 4))
        priya = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == 'Priya Shah']
        self.assertEqual((priya[0][2], priya[0][5]), (datetime.time(7, 0), 8))
        self.assertEqual(ws.freeze_panes, 'A2')

    def test_event_rows(self):
        _, b = build_samples('awkward/term-card-windows-excel.csv')
        rows = output.event_rows(b['events'], 'Europe/London')
        self.assertEqual(rows[1], ['Term card windows excel', '2027-01-14', 'Thu', '19:30', '21:30', '', '2.00', 'Caf\u00e9 quiz night',
                                   "Students' Union bar", '', 'Confirmed', '\u00a33'])


class RotaTest(unittest.TestCase):
    def test_the_rota_back_out(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        codes = b['per']['s1']['codes']
        evs = [dict(e) for e in b['events']]
        evs[0].update({'start': 480, 'end': 960})  # changed by hand: no longer the early shift
        sheet = output.rota_sheet(evs, {'codes': codes, 'tz': 'Europe/London', 'title': 'Shop rota'})
        rows = sheet['rows']
        self.assertEqual(rows[0], ['Shop rota'])
        self.assertEqual(rows[1], ['Name', 'Mon 4 Jan', 'Tue 5 Jan', 'Wed 6 Jan', 'Thu 7 Jan', 'Fri 8 Jan', 'Sat 9 Jan', 'Sun 10 Jan', 'Hours'])
        self.assertEqual(rows[2], ['Priya Shah', '08:00-16:00', 'E', '', 'M', 'L', 'E', '', 40])
        self.assertEqual(rows[6][:3], ['Aisha Begum', 'Holiday', 'Holiday'])
        self.assertEqual(rows[-3:], [['E = Early, 07:00-15:00'], ['M = Middle, 10:00-18:00'], ['L = Late, 14:00-22:00']])
        self.assertEqual(sheet['types'][-1], 'number')
        self.assertEqual(sheet['grid']['days'][0], b['events'][0]['day'])
        wb = read_xlsx_openpyxl(output.to_xlsx([{k: v for k, v in sheet.items() if k != 'grid'}]))
        if wb is not None:
            self.assertEqual(wb.worksheets[0]['B3'].value, '08:00-16:00')

    def test_at_most_five_weeks_and_nothing_cancelled(self):
        ev = lambda day, **k: dict({'calendar': 'Ann', 'day': day, 'endDay': day, 'start': 540, 'end': 1020, 'allDay': False,
                                    'status': 'CONFIRMED', 'title': 'Shift', 'code': ''}, **k)
        g = output.rota_rows([ev(100), ev(101, status='CANCELLED'), ev(200)], {'tz': 'UTC'})
        self.assertEqual(len(g['days']), 35)
        self.assertEqual(g['rows'][0]['cells'][:2], ['09:00-17:00', ''])
        self.assertEqual(g['rows'][0]['minutes'], 480)
        self.assertEqual(output.rota_rows([], {}), {'header': [], 'rows': [], 'days': []})


class FirstNameTest(unittest.TestCase):
    def test_only_people_are_greeted_by_name(self):
        self.assertEqual(output.first_name('Priya Shah'), 'Priya')
        self.assertEqual(output.first_name('Ann-Marie Cole'), 'Ann-Marie')
        for n in ('Westbourne Choir Committee', 'Person 01', 'Mary Ann Lou Smith', 'Fenwick RFC', 'St Anne Church Group', 'Staff rota'):
            self.assertEqual(output.first_name(n), '', n)
        _, b = build_fixture('calendars-not-people.csv')
        evs = [e for e in b['events'] if e['calendar'] == 'Westbourne Choir Committee']
        self.assertTrue(output.person_message('Westbourne Choir Committee', evs).startswith('Here are the dates for Tue 2 Mar:'))


class MessageTest(unittest.TestCase):
    def test_person_message(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        evs = [e for e in b['events'] if e['calendar'] == 'Sam Wright']
        msg = output.person_message('Sam Wright', evs).split('\n')
        self.assertEqual(msg[0], 'Hi Sam, here are your shifts for Fri 8 Jan to Sun 10 Jan:')
        self.assertEqual(msg[-2], '3 shifts, 19 hours in all.')
        self.assertEqual(output.first_name('2nd XV'), '')
        self.assertEqual(output.first_name('Row 4'), '')
        _, b = build_samples('fixtures-2nd-xv-pasted.txt')
        self.assertTrue(output.person_message('Fenwick Vale RFC 2nd XV', b['events']).startswith('Here are the dates for Sat 9 Jan'))


if __name__ == '__main__':
    unittest.main()
