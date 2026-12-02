"""Edge cases, mirroring tests/edge.test.js: empty, malformed, very large and oddly formatted inputs.

Timing limits are three times the JavaScript ones, since Python is slower.
"""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)
sys.path.insert(0, HERE)

from final_call import model as FC  # noqa: E402
from test_agreement import BROKEN_PLAN  # noqa: E402
from test_cli import run, setUpModule, tearDownModule  # noqa: E402,F401 (the same check that nothing is written into the repository)

ASOF = {'y': 2026, 'm': 12, 'd': 2}
AS_OF_MS = FC.local_to_utc('Europe/London', 2026, 12, 2, 9, 0)
SLOWER = 3


def read(text, name='x.txt'):
    return FC.read_programme({'name': name, 'text': text}, ASOF, {'userZone': 'Europe/London'})


class Timer:
    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.ms = (time.perf_counter() - self.start) * 1000


class EdgeCases(unittest.TestCase):
    def test_empty_and_whitespace_pages(self):
        for text in ('', '   \n\n\t', None):
            p = read(text)
            self.assertEqual(p['dates'], [])
            self.assertTrue(any('No application deadline' in w for w in p['warnings']))
            self.assertEqual(FC.binding_deadline(p, {}, AS_OF_MS)['kind'], 'none')
        p = FC.read_programme({'name': 'no-text.txt'}, ASOF, {'userZone': 'Europe/London'})
        self.assertEqual(p['dates'], [], 'no text at all (undefined in JavaScript)')

    def test_binary_junk_is_read_without_throwing(self):
        junk = ''.join(chr((i * 7919) % 65536) for i in range(5000))
        self.assertIsInstance(read(junk, 'junk.bin')['dates'], list)

    def test_impossible_dates_ignored_and_odd_ones_flagged(self):
        p = read('MSc Test\nTest University\nApplication deadline: 31 February 2027. Round 2: 30/02/2027. Final deadline: 3/4/2027.')
        self.assertFalse(any(d['date'] in ('2027-02-31', '2027-02-30') for d in p['dates']))
        amb = next((d for d in p['dates'] if d['date'] == '2027-04-03'), None)
        self.assertTrue(amb and amb['ambiguous'], 'day/month order flagged')
        self.assertTrue(any('Read 3 April 2027 as day first' in w for w in p['warnings']))

    def test_page_of_nearly_a_megabyte_with_three_hundred_dates(self):
        lines = ['Round %d: %d March 2027 at 12:00 UK time. ' % (i % 9 + 1, i % 28 + 1) + 'Filler text about the programme and its modules. ' * 60 for i in range(300)]
        big = 'MSc Huge\nHuge University\n' + '\n'.join(lines)
        self.assertGreater(len(big), 850000)
        with Timer() as t:
            p = read(big)
        self.assertLess(t.ms, 2000 * SLOWER, 'took %d ms' % t.ms)
        self.assertGreaterEqual(len(p['dates']), 300)

    def test_five_thousand_row_tracker(self):
        rows = ['University,Programme,Deadline,Status'] + ['Uni %d,MSc %d,%s,%s' % (i, i, 'soon' if i % 10 == 0 else '%d/03/2027' % (i % 28 + 1), 'drafting' if i % 3 else '') for i in range(5000)]
        with Timer() as t:
            r = FC.import_tracker('\n'.join(rows), ASOF, 'Europe/London')
        self.assertLess(t.ms, 3000 * SLOWER)
        self.assertEqual(len(r['programmes']), 5000)
        self.assertEqual(len([x for x in r['problems'] if 'Could not read the deadline' in x['reason']]), 500)

    def test_analysing_two_hundred_programmes(self):
        project = FC.new_project()
        project['asOf'] = '2026-12-02T09:00'
        for i in range(200):
            project['programmes'].append(read('MSc Number %d\nPlace %d University, United Kingdom\nApplication deadline: %d January 2027 at 12:00 UK time. Two references, one academic. Personal statement of up to 800 words.' % (i, i, i % 28 + 1), 'p%d.txt' % i))
        project['referees'] = FC.parse_referees('Dr A, academic\nDr B, academic\nC Boss, line manager')['referees']
        with Timer() as t:
            a = FC.analyse(project)
            ics = FC.to_ics(project, a)
            FC.tracker_csv(project, a)
            FC.referee_letters(a, project['profile'])
        self.assertLess(t.ms, 1500 * SLOWER, 'took %d ms' % t.ms)
        self.assertEqual(len(a['items']), 200)
        self.assertGreater(ics['events'], 200)

    def test_csv_oddities(self):
        self.assertEqual(len(FC.parse_csv('a,b\n"open quote,1\n')), 2)
        self.assertEqual(FC.import_tracker('University,Deadline\n', ASOF, 'Europe/London')['programmes'], [])
        self.assertRegex(FC.import_tracker('just,some,words\n1,2,3', ASOF, 'Europe/London')['problems'][0]['reason'], 'No header row')
        ragged = FC.import_tracker('University,Programme,Deadline\nA Uni\nB Uni,MSc B,15/01/2027,extra,cells', ASOF, 'Europe/London')
        self.assertEqual(len(ragged['programmes']), 2)
        self.assertEqual(ragged['programmes'][1]['dates'][0]['date'], '2027-01-15')

    def test_two_thousand_row_merge_keeps_two_programmes_at_one_university_apart(self):
        rows = ['University,Programme,Deadline'] + ['Uni %d,MSc %d,%d/03/2027' % (i, i, i % 28 + 1) for i in range(2000)]
        rows += ['Same University,MSc Alpha,01/02/2027', 'Same University,MSc Beta,02/02/2027']
        pages = [read('MSc Alpha\nSame University\nApplication deadline: 1 February 2027.', 'a.txt')]
        with Timer() as t:
            r = FC.import_tracker('\n'.join(rows), ASOF, 'Europe/London')
            m = FC.merge_tracker(pages, r['programmes'])
        self.assertLess(t.ms, 3000 * SLOWER, 'took %d ms' % t.ms)
        self.assertEqual(len(m['report']['matched']), 1, 'Alpha matches its page')
        self.assertEqual(len(m['programmes']), 2002, 'Beta is added, not merged into Alpha')

    def test_acronyms_match_their_full_titles(self):
        pages = [read('MSc Applied Artificial Intelligence\nHarbourline University Singapore\nApplication deadline: 31 January 2027.', 'h.txt'),
                 read('MSc Management, Technology and Economics\nLowmont Institute of Technology\nApplication deadline: 16 December 2026.', 'l.txt')]
        r = FC.import_tracker('University,Programme,Deadline\nHarbourline University Singapore,MSc Applied AI,31/01/2027\nLowmont Institute of Technology,MSc MTE,16/12/2026\n', ASOF, 'Europe/London')
        m = FC.merge_tracker(pages, r['programmes'])
        self.assertEqual([x['programme'] for x in m['report']['matched']], [pages[0]['id'], pages[1]['id']])
        self.assertTrue(FC.acronym_of(['ai'], 'MSc Applied Artificial Intelligence'))
        self.assertTrue(FC.acronym_of(['mte'], 'MSc Management, Technology and Economics'))
        self.assertFalse(FC.acronym_of(['ai'], 'MSc AI'), 'the word itself is not an acronym')
        self.assertFalse(FC.acronym_of(['abcdef'], 'A B C D E F'), 'six letters is too long')

    def test_referee_lists(self):
        self.assertEqual(FC.parse_referees('')['referees'], [])
        self.assertEqual(len(FC.parse_referees('Name,Email\n,someone@example.com')['problems']), 1)
        self.assertEqual(FC.parse_referees('Dr X | supervisor | x@example.ac.uk')['referees'][0]['email'], 'x@example.ac.uk')

    def test_empty_plan_and_plan_with_missing_fields(self):
        a = FC.analyse(FC.new_project(), AS_OF_MS)
        self.assertEqual([len(a['items']), a['summary']['first']], [0, None])
        self.assertEqual(FC.to_ics(FC.new_project(), a)['events'], 0)
        self.assertIn('Nothing due', FC.week_digest(FC.new_project(), a, 7))
        thin = FC.load_project(json.dumps({'programmes': [{'id': 'p1', 'title': 'MSc', 'institution': 'X University', 'dates': [{'id': 'd', 'date': '2027-01-10', 'category': 'deadline', 'zone': 'Europe/London'}]}]}))
        at = FC.analyse(thin, AS_OF_MS)
        self.assertEqual(at['items'][0]['deadline']['binding']['d']['date'], '2027-01-10')
        self.assertIn('No time given', at['items'][0]['deadline']['reason'])

    def test_deadlines_on_clock_change_days(self):
        p = read('MSc Clock\nClock University, United Kingdom\nApplication deadline: 28 March 2027 at 01:30 UK time.')
        self.assertEqual(FC.iso_timestamp(FC.date_instant(p['dates'][0])), '2027-03-28T01:30:00.000Z', '01:30 does not exist in London that night: read as GMT')
        q = read('MSc Fall\nFall University, United States\nApplication deadline: November 7, 2027 at 1:30 a.m. ET.')
        self.assertEqual(FC.iso_timestamp(FC.date_instant(q['dates'][0])), '2027-11-07T05:30:00.000Z', 'the first 01:30 (EDT), the safe reading')
        self.assertEqual(FC.iso_timestamp(FC.local_to_utc('America/New_York', 2027, 3, 14, 2, 30)), '2027-03-14T07:30:00.000Z', '02:30 does not exist: read as EST')
        self.assertEqual(FC.iso_timestamp(FC.local_to_utc('Europe/London', 2026, 10, 25, 1, 30)), '2026-10-25T00:30:00.000Z', 'the first 01:30 in London (BST)')

    def test_empty_space_only_and_enormous_drafts(self):
        p = read('MSc S\nS University\nPersonal statement: no more than 500 words.')
        self.assertEqual(FC.check_draft('', p, [p])['words'], 0)
        self.assertEqual(FC.tailor_plan('   ', p, [p])['rows'], [])
        huge = ('word ' * 150 + '\n\n') * 400
        with Timer() as t:
            plan = FC.tailor_plan(huge, p, [p])
        self.assertLess(t.ms, 1500 * SLOWER)
        self.assertEqual(plan['total'], 60000)
        self.assertTrue(plan['after'] <= 500 or plan['trimPct'] > 0)

    def test_names_with_regular_expression_characters(self):
        a = read('MSc A\nA+B (Test) University\nDeadline: 1 March 2027.')
        b = read('MSc B\nC.D* [Inst] University\nDeadline: 2 March 2027.')
        self.assertIsInstance(FC.check_draft('I love A+B (Test) University and C.D* [Inst].', a, [a, b])['leftovers'], list)
        self.assertIsInstance(FC.tailor_plan('one\n\ntwo', a, [a, b])['rows'], list)

    def test_a_hand_edited_plan_with_broken_parts_still_opens_and_works(self):
        p = FC.load_project(json.dumps(BROKEN_PLAN))
        self.assertEqual(len(p['programmes']), 1)
        self.assertEqual(len(p['programmes'][0]['dates']), 1)
        self.assertEqual(p['programmes'][0]['dates'][0]['category'], 'other')
        self.assertEqual(p['profile']['timeZone'], 'Europe/London')
        self.assertEqual(len(p['profile']['busy']), 1)
        a = FC.analyse(p, FC.local_to_utc('Europe/London', 2026, 12, 2, 9, 0))
        self.assertEqual(len(a['items']), 1)
        FC.to_ics(p, a)
        FC.tracker_csv(p, a)
        FC.documents_csv(p, a)
        FC.referee_letters(a, p['profile'])
        FC.week_digest(p, a, 7)

    def test_names_that_clash_with_built_in_object_properties_are_not_treated_as_real_values(self):
        p = FC.load_project(json.dumps({'programmes': [{'title': 'MSc', 'zone': 'constructor', 'dates': [{'date': '2027-01-10', 'category': 'constructor', 'zone': 'toString'}]}],
                                        'profile': {'timeZone': 'constructor', 'degree': {'classification': 'constructor'}}}))
        self.assertEqual(p['programmes'][0]['zone'], 'Europe/London')
        self.assertEqual(p['programmes'][0]['dates'][0]['category'], 'other')
        self.assertEqual(p['programmes'][0]['dates'][0]['zone'], 'Europe/London')
        self.assertIsNone(FC.zone_info('constructor'))


class CommandLineEdges(unittest.TestCase):
    def test_extract_on_a_folder_of_150_pages(self):
        tmp = tempfile.mkdtemp(prefix='final-call-150-')
        try:
            pages = os.path.join(tmp, 'pages')
            os.makedirs(pages)
            for i in range(150):
                with open(os.path.join(pages, 'page-%03d.txt' % i), 'w', encoding='utf-8') as fh:
                    fh.write('MSc Subject %d\nPlace%d University, United Kingdom\nApplication deadline: %d January 2027 at 12:00 UK time.\n'
                             'Two references, one academic. Personal statement of up to 800 words.\n' % (i, i, i % 28 + 1))
            with Timer() as t:
                r = run('extract', pages, '--as-of', '2026-12-02T09:00', '-o', os.path.join(tmp, 'plan.json'))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertLess(t.ms, 60000, 'took %d ms' % t.ms)
            lines = r.stdout.splitlines()
            for i in range(150):
                self.assertEqual(lines.count('  page-%03d.txt' % i), 1)
            self.assertEqual(len([l for l in lines if l.startswith('      Place')]), 150, 'one summary line per page')
            self.assertIn('Read 150 pages', r.stdout)
            with open(os.path.join(tmp, 'plan.json'), encoding='utf-8') as fh:
                self.assertEqual(len(json.load(fh)['project']['programmes']), 150)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
