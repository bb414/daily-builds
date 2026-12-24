"""pencilled.changes: changes since last time, update files and hours."""

import unittest

from pencilled import changes, core, session
from tests.py.support import NOW, build_samples, icalendar, parse_ics


class DiffTest(unittest.TestCase):
    def setUp(self):
        self.st, self.built = build_samples('rota-w-c-4-jan-2027.xlsx', previous='rota-w-c-4-jan-2027-draft.xlsx')
        self.prev = session.previous_events(self.st)
        self.diff = changes.diff_events(self.prev['events'], self.built['events'])

    def test_counts(self):
        self.assertEqual(self.diff['counts'], {'added': 3, 'removed': 0, 'changed': 4, 'same': 37, 'people': 6})
        tom = self.diff['calendars']['Tom Okafor']['changed'][0]
        # a shift's title comes from its code, so the new code is not news in itself: the times say it
        self.assertEqual(tom['what'], ['time'])

    def test_messages(self):
        msg = changes.change_message('Tom Okafor', self.diff['calendars']['Tom Okafor'])
        self.assertEqual(msg.split('\n')[:2], ['Hi Tom, one change to your calendar:',
                                               'Wed 6 Jan  Middle shift: now 10:00\u201318:00 (was 14:00\u201322:00)'])
        self.assertEqual(changes.change_message('Priya Shah', self.diff['calendars']['Priya Shah']), '')

    def test_uid_override(self):
        from pencilled import output
        ev = dict(self.built['events'][0])
        text = output.to_ics([ev], {'now': NOW, 'uidOverride': {ev['id']: 'kept-' + 'x' * 90 + '@example.invalid'}})
        self.assertIn('UID:kept-' + 'x' * 66, text)  # a long UID is folded, and still the one asked for
        self.assertNotIn(output.uid_for(ev), text)

    def test_update_file_moves_rather_than_copies(self):
        cal = self.diff['calendars']['Callum Reid']
        text = changes.update_ics(cal, {'tz': 'Europe/London', 'now': NOW, 'alarm': None, 'series': '', 'name': 'Callum Reid'})
        self.assertEqual(text.count('BEGIN:VEVENT'), 2)
        self.assertIn('SEQUENCE:1', text)  # the changed shift
        self.assertIn('SEQUENCE:0', text)  # the new one
        if icalendar is not None:
            self.assertEqual(len(parse_ics(text).walk('VEVENT')), 2)

    def test_removed_events_are_cancelled(self):
        back = changes.diff_events(self.built['events'], self.prev['events'])
        cal = back['calendars']['Sam Wright']
        self.assertEqual(len(cal['removed']), 1)
        text = changes.update_ics(cal, {'tz': 'Europe/London', 'now': NOW, 'series': ''})
        self.assertIn('STATUS:CANCELLED', text)
        self.assertIn('SEQUENCE:1', text)
        self.assertIn('cancelled: 16:00\u201321:00 Shift', changes.change_message('Sam Wright', cal))


class HoursTest(unittest.TestCase):
    def test_by_category_and_month(self):
        _, b = build_samples('outlook-calendar-export.ics')
        s = changes.hours_summary(b['events'], {'by': 'category', 'period': 'month'})
        self.assertEqual([p['label'] for p in s['periods']], ['Jan 2027', 'Feb 2027', 'Mar 2027'])
        self.assertEqual([(r['group'], r['total']) for r in s['rows']], [('Fernside Caf\u00e9', 660), ('Internal', 525), ('Coombe Cycles', 450)])
        self.assertEqual(s['skippedAllDay'], 1)
        csv = changes.hours_csv(s).split('\r\n')
        self.assertEqual(csv[-2], 'Total,11.75,13.50,2.00,27.25,24')

    def test_rules_and_dates(self):
        _, b = build_samples('outlook-calendar-export.ics')
        s = changes.hours_summary(b['events'], {'by': 'title', 'period': 'total', 'rules': [{'match': 'coombe', 'group': 'Coombe'}],
                                                'from': core.day_num(2027, 2, 1), 'to': core.day_num(2027, 2, 28)})
        groups = {r['group']: r['total'] for r in s['rows']}
        self.assertEqual(groups['Coombe'], 180)  # three half-hour check-ins and a 90-minute review in February
        self.assertNotIn('Coombe Cycles: weekly check-in', groups)
        self.assertEqual(s['periods'], [{'key': 0, 'label': 'Total'}])

    def test_titles_tidied(self):
        self.assertEqual(changes.norm_title('RE: FW: Proposal review (moved)'), 'Proposal review')
        self.assertEqual(changes.norm_title(''), '(no title)')

    def test_timesheet(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        rows = changes.timesheet_rows(b['events'], {'tz': 'Europe/London'})
        self.assertEqual(rows[0], ['Date', 'Day', 'Start', 'End', 'Hours', 'Group', 'Title', 'Calendar', 'Location'])
        self.assertEqual(rows[1][:5], ['2027-01-04', 'Mon', '07:00', '15:00', '8.00'])


if __name__ == '__main__':
    unittest.main()
