"""pencilled.session: files to sources to events, fixes and project files."""

import unittest

from pencilled import session, zipfiles
from tests.py.support import TODAY, build_samples, sample_bytes


class SourcesTest(unittest.TestCase):
    def sources(self, name, data):
        return session.sources_from_file(session.new_state(TODAY), name, data)

    def test_kinds(self):
        self.assertEqual(self.sources('r.xlsx', sample_bytes('rota-w-c-4-jan-2027.xlsx'))[0]['how'], 'Excel workbook')
        self.assertEqual(self.sources('t.ods', sample_bytes('awkward/timetable-grid.ods'))[0]['how'], 'OpenDocument spreadsheet')
        self.assertEqual(self.sources('c.ics', sample_bytes('outlook-calendar-export.ics'))[0]['kind'], 'ics')
        self.assertEqual(self.sources('o.vcs', sample_bytes('awkward/old-phone-export.vcs'))[0]['how'], 'vCalendar 1.0 file')
        self.assertEqual(self.sources('f.html', sample_bytes('awkward/fixtures-saved-web-page.html'))[0]['how'], 'tables in a web page')
        self.assertEqual(self.sources('p.txt', b'Sat 9 Jan v Hawks\nSat 16 Jan v Vikings\n')[0]['kind'], 'lines')

    def test_problems_come_back_as_errors(self):
        cases = {b'': 'The file is empty.', b'%PDF-1.7': 'This is a PDF.', b'\xd0\xcf\x11\xe0rest': 'This is an old Excel .xls file',
                 b'PK\x03\x04junk': 'This zip file is cut short', b'\n \n': 'There is nothing in this file.'}
        for data, start in cases.items():
            s = self.sources('x.csv', data)[0]
            self.assertEqual(s['kind'], 'error')
            self.assertTrue(s['error'].startswith(start), s['error'])
        docx = zipfiles.write_zip([{'name': 'word/document.xml', 'data': '<w:document/>'}])
        self.assertTrue(self.sources('x.docx', docx)[0]['error'].startswith('This is a Word document'))

    def test_zips_of_schedules(self):
        z = zipfiles.write_zip([{'name': 'a/term.csv', 'data': sample_bytes('consulting-society-term-card.csv')},
                                {'name': '__MACOSX/a/._term.csv', 'data': 'junk'}, {'name': 'notes.pdf', 'data': '%PDF'}])
        srcs = self.sources('term.zip', z)
        self.assertEqual([(s['name'], s['fromZip']) for s in srcs], [('term.csv', 'term.zip')])

    def test_calendar_names_from_file_names(self):
        self.assertEqual(session.calendar_name_for({'name': 'rota_final-v2 (3).csv'}), 'Rota')
        self.assertEqual(session.calendar_name_for({'name': 'draft.csv'}), 'Calendar')
        self.assertEqual(session.calendar_name_for({'name': 'Copy of term card.csv'}), 'Term card')


class BuildTest(unittest.TestCase):
    def test_build_and_summary(self):
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        self.assertEqual(len(b['events']), 44)
        priya = b['calendars'][0]
        self.assertEqual((priya['name'], priya['count'], priya['shifts'], priya['minutes']), ('Priya Shah', 5, 5, 2400))
        self.assertEqual(b['per']['s1']['layout'], 'grid-people')

    def test_fixes(self):
        st, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        code = [f for f in b['findings'] if f['type'] == 'unknown-code'][0]
        session.apply_fix(st, b, code, 'code-off')
        rest = [f for f in b['findings'] if f['type'] == 'short-rest'][0]
        session.apply_fix(st, b, rest, 'keep')
        b2 = session.build(st)
        self.assertEqual(b2['findings'], [])
        self.assertEqual(st['sources'][0]['opts']['codes'], {'ST': {'off': True}})

    def test_moving_and_dropping(self):
        st, b = build_samples('fixtures-2nd-xv-pasted.txt')
        wd = [f for f in b['findings'] if f['type'] == 'weekday'][0]
        session.apply_fix(st, b, wd, wd['fixes'][0]['id'])
        tbc = [f for f in b['findings'] if f['type'] == 'tbc'][0]
        session.apply_fix(st, b, tbc, 'drop-all')
        b2 = session.build(st)
        self.assertEqual(len(b2['events']), len(b['events']) - 1)
        moved = [e for e in b2['events'] if e.get('fixed')]
        self.assertEqual(moved[0]['title'], 'v Hollingbury Hawks II (A)')
        self.assertNotIn('weekday', [f['type'] for f in b2['findings']])  # the moved day is settled

    def test_calendar_summary_uses_the_real_last_day(self):
        ev = lambda **k: dict({'calendar': 'X', 'status': 'CONFIRMED', 'kind': 'event', 'title': 't', 'allDay': True}, **k)
        cals = session.summarise_calendars([ev(day=12, endDay=13), ev(day=10, endDay=15), ev(day=20, endDay=21, status='CANCELLED')], 'UTC')
        self.assertEqual((cals[0]['first'], cals[0]['last'], cals[0]['count']), (10, 14, 2))

    def test_project_round_trip(self):
        st, b = build_samples('rota-w-c-4-jan-2027.xlsx', 'fixtures-2nd-xv-pasted.txt')
        st['dismissed']['x'] = True
        text = session.to_project(st)
        st2 = session.from_project(text, TODAY)
        b2 = session.build(st2)
        self.assertEqual([e['key'] for e in b2['events']], [e['key'] for e in b['events']])
        self.assertEqual(st2['nextId'], 3)
        with self.assertRaises(Exception):
            session.from_project('{"app": "something else"}')

    def test_snapshot_for_next_time(self):
        st, b = build_samples('awkward/rota-no-dates.csv')
        snap = session.snapshot(b['events'])
        self.assertEqual(snap[0]['id'], 'sent:' + b['events'][0]['id'])
        st['sent'] = {'label': 'Monday', 'events': snap}
        prev = session.previous_events(st)
        self.assertEqual(prev['name'], 'what you saved on Monday')
        self.assertEqual(prev['events'][0]['status'], 'CONFIRMED')


if __name__ == '__main__':
    unittest.main()
