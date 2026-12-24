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
        self.assertEqual(self.sources('x.docx', docx)[0]['error'], 'This Word document has no tables or text with dates in it.')

    def test_zips_of_schedules(self):
        z = zipfiles.write_zip([{'name': 'a/term.csv', 'data': sample_bytes('consulting-society-term-card.csv')},
                                {'name': '__MACOSX/a/._term.csv', 'data': 'junk'}, {'name': 'notes.pdf', 'data': '%PDF'}])
        srcs = self.sources('term.zip', z)
        self.assertEqual([(s['name'], s['fromZip']) for s in srcs], [('term.csv', 'term.zip')])

    def test_word_documents(self):
        s = self.sources('open-day-volunteers.docx', sample_bytes('open-day-volunteers.docx'))[0]
        self.assertEqual((s['kind'], s['how'], len(s['tables'])), ('sheet', 'tables in a Word document', 1))
        self.assertEqual(s['docLines'][0], 'Open day volunteers: Consulting Society stall')
        body = ('<w:p><w:r><w:t>Hockey fixtures</w:t></w:r></w:p><w:p><w:r><w:t>Sat 6 Feb 2027 v Hove (H) 1pm</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Captain</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
        doc = zipfiles.write_zip([{'name': 'word/document.xml', 'data': '<w:document><w:body>' + body + '</w:body></w:document>'}])
        s = self.sources('hockey.docx', doc)[0]
        self.assertEqual((s['kind'], s['how'], s['lines']), ('lines', 'lines of a Word document', ['Hockey fixtures', 'Sat 6 Feb 2027 v Hove (H) 1pm']))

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

    def test_a_word_list_names_its_entries_from_its_first_line(self):
        _, b = build_samples('open-day-volunteers.docx')
        self.assertEqual({e['title'] for e in b['events']}, {'Open day volunteers'})
        self.assertEqual(len(b['events']), 10)

    def test_changes_by_hand(self):
        st, b = build_samples('rota-w-c-4-jan-2027.xlsx', 'fixtures-2nd-xv-pasted.txt')
        day = b['events'][0]['day']
        new_id = session.add_event(st, {'calendar': 'Priya Shah', 'title': 'Training', 'day': day + 2, 'start': 600, 'end': 720, 'kind': 'shift'})
        self.assertEqual(new_id, 'added:1')
        self.assertEqual(session.add_event(st, {'calendar': 'Tom Okafor', 'title': 'Night cover', 'day': day + 3, 'start': 1320, 'end': 360}), 'added:2')
        b = session.build(st)
        added = {e['id']: e for e in b['events'] if e['src']['sourceId'] == 'added'}
        self.assertEqual((added['added:1']['key'], added['added:1']['byHand'], added['added:1']['end']), ('added|1', True, 720))
        self.assertEqual(added['added:2']['endDay'], day + 4)  # through the night
        # an entry from a file: the time changed by hand, so it is timed and settled from now on
        tbc = [e for e in b['events'] if e.get('tentative')][0]
        session.edit_event(st, b, tbc['id'], {'start': 870})
        session.edit_event(st, b, 's1:0', {'start': 480, 'end': 960, 'location': 'Till 2'})
        session.edit_event(st, b, 's1:1', {'allDay': True})
        session.edit_event(st, b, 'added:1', {'start': 660, 'byHand': False})
        session.edit_event(st, b, 'nobody:1', {'start': 1})
        self.assertEqual(st['overrides']['s1#' + b['events'][0]['key']], {'start': 480, 'end': 960, 'location': 'Till 2', 'byHand': True})
        self.assertEqual(st['added'][0]['start'], 660)
        b = session.build(st)
        ev = {e['id']: e for e in b['events']}
        self.assertEqual((ev['s1:0']['start'], ev['s1:0']['end'], ev['s1:0']['location'], ev['s1:0']['byHand']), (480, 960, 'Till 2', True))
        self.assertEqual((ev['s1:1']['allDay'], ev['s1:1']['start'], ev['s1:1']['endDay'] - ev['s1:1']['day']), (True, None, 1))
        self.assertEqual((ev[tbc['id']]['start'], ev[tbc['id']]['end'], ev[tbc['id']]['allDay'], ev[tbc['id']]['tentative']), (870, 930, False, False))
        self.assertEqual(ev['added:1']['start'], 660)
        # back as the file has it, and an added entry taken out again
        session.revert_event(st, b, 's1:0')
        session.remove_added(st, 'added:2')
        b = session.build(st)
        ev = {e['id']: e for e in b['events']}
        self.assertEqual((ev['s1:0']['start'], ev['s1:0'].get('byHand')), (420, None))
        self.assertNotIn('added:2', ev)
        # what was added is kept in the project file, with its number
        st2 = session.from_project(session.to_project(st), TODAY)
        self.assertEqual(st2['added'], st['added'])
        # numbers are never used twice, so a fix made to a removed entry cannot land on a new one
        self.assertEqual(st2['addedNext'], 3)
        self.assertEqual(session.add_event(st2, {'calendar': 'X', 'title': 'Y', 'day': day}), 'added:3')
        self.assertIn('"added": [', session.to_project(st))

    def test_left_out_entries_can_all_be_put_back(self):
        st, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        session.edit_event(st, b, 's1:3', {'drop': True})
        session.edit_event(st, b, 's1:12', {'drop': True})
        b = session.build(st)
        note = [f for f in b['findings'] if f['type'] == 'left-out'][0]
        self.assertEqual((note['level'], note['title'], note['fixes']),
                         ('note', '2 entries left out by you', [{'id': 'restore-dropped', 'label': 'Put them all back'}]))
        self.assertEqual(len(b['events']), 42)
        session.edit_event(st, b, 's1:0', {'start': 480})
        session.apply_fix(st, b, note, 'restore-dropped')
        self.assertEqual(list(st['overrides'].values()), [{'start': 480, 'byHand': True}])  # changes that are not leaving out stay
        b = session.build(st)
        self.assertEqual(len(b['events']), 44)
        self.assertNotIn('left-out', [f['type'] for f in b['findings']])

    def test_a_removed_entry_number_is_not_used_again(self):
        st, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        day = b['events'][0]['day']
        self.assertEqual(session.add_event(st, {'calendar': 'Priya Shah', 'title': 'Dentist', 'day': day, 'start': 480, 'end': 540}), 'added:1')
        b = session.build(st)
        clash = [f for f in b['findings'] if f['type'] == 'clash'][0]
        session.apply_fix(st, b, clash, clash['fixes'][0]['id'])  # leave the dentist out
        session.remove_added(st, 'added:1')
        self.assertEqual(session.add_event(st, {'calendar': 'Tom Okafor', 'title': 'Lunch', 'day': day, 'start': 720, 'end': 780}), 'added:2')
        b = session.build(st)
        self.assertIn('added:2', [e['id'] for e in b['events']])

    def test_settings_have_a_name_for_you(self):
        self.assertEqual(session.default_settings(TODAY)['me'], '')
        self.assertEqual(session.new_state(TODAY)['added'], [])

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
