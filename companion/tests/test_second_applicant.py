"""A second, independent applicant, mirroring tests/second-applicant.test.js.

Three invented programme pages in other layouts (a tab-separated rounds table, a Markdown
page, an HTML table by applicant type), a tracker with its own column names and a UK
applicant rather than an international one.
"""

import datetime
import json
import os
import sys
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)

from final_call import model as FC  # noqa: E402

DIR = os.path.join(ROOT, 'tests', 'fixtures', 'second-applicant')


def read(*parts):
    with open(os.path.join(DIR, *parts), encoding='utf-8', newline='') as fh:
        return fh.read()


PAGES = [{'name': f, 'text': read('pages', f)} for f in sorted(os.listdir(os.path.join(DIR, 'pages')))]
_BUILT = {}


def build(need_funding):
    if need_funding not in _BUILT:
        profile = json.loads(read('profile.json'))
        profile['needFunding'] = need_funding
        built = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': PAGES, 'tracker': read('applications.csv'), 'referees': read('referees.csv'), 'profile': profile})
        _BUILT[need_funding] = (built['project'], built['report'], FC.analyse(built['project']))
    return _BUILT[need_funding]


def iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')


def item(a, name):
    return next(it for it in a['items'] if it['p']['institution'].startswith(name))


def check(it, key):
    return next(c for c in it['checks'] if c['key'] == key)


def docx_text(path):
    with zipfile.ZipFile(path) as z:
        return FC.docx_xml_to_text(z.read('word/document.xml').decode('utf-8'))


class SecondApplicant(unittest.TestCase):
    def test_every_page_is_read_under_its_own_university_and_time_zone(self):
        a = build(True)[2]
        self.assertEqual(sorted([it['p']['institution'], it['p']['zone']] for it in a['items']), [
            ['Brackenridge University', 'Europe/London'],
            ['Coldwater Bay University', 'America/Los_Angeles'],
            ['Pennock University', 'Europe/London'],
            ['Tavistrand University', 'Australia/Sydney'],
        ])

    def test_a_scholarship_tied_to_a_priority_round_binds_to_that_round_in_melbourne_time(self):
        t = item(build(True)[2], 'Tavistrand')
        rounds = [[d['date'], d['time'], d['round'] and d['round']['label']] for d in t['p']['dates'] if d['category'] == 'deadline']
        self.assertEqual(rounds, [['2027-01-08', '17:00', 'Priority'], ['2027-03-31', '17:00', 'Main'], ['2027-05-28', '17:00', 'Final']])
        self.assertEqual(iso(t['bindingMs']), '2027-01-08T06:00', '5pm AEDT is 6am in London')
        self.assertRegex(t['deadline']['short'], '(?i)priority')
        self.assertFalse(any(d['date'] == '2027-04-04' and d['category'] == 'deadline' for d in t['p']['dates']), '"until 4 April 2027" is a clock change')
        self.assertTrue(any(d['date'] == '2027-02-05' and d['category'] == 'decision' for d in t['p']['dates']))

    def test_without_funding_the_final_round_binds_and_the_clocks_have_changed(self):
        t = item(build(False)[2], 'Tavistrand')
        self.assertEqual(iso(t['bindingMs']), '2027-05-28T07:00', '5pm AEST is 8am BST')
        self.assertTrue(any(c['key'] == 'tracker' and c['level'] == 'info' for c in t['checks']), 'the tracker date is still a live round')

    def test_a_table_split_by_applicant_type_gives_each_row_its_own_audience(self):
        c = item(build(False)[2], 'Coldwater')
        self.assertEqual([[d['date'], d['time'], d['audience']] for d in c['p']['dates'] if d['category'] == 'deadline'],
                         [['2027-01-20', '23:59', 'international'], ['2027-03-01', '23:59', 'home']])
        self.assertEqual(iso(c['bindingMs']), '2027-01-21T07:59', 'a UK applicant is international in Canada')

    def test_an_award_that_needs_a_complete_application_earlier_binds_when_funding_matters(self):
        c = item(build(True)[2], 'Coldwater')
        self.assertTrue(any(d['date'] == '2026-12-15' and d['category'] == 'funding' for d in c['p']['dates']))
        self.assertEqual(iso(c['bindingMs']), '2026-12-16T07:59')
        tracker = check(c, 'tracker')
        self.assertIn('20 Jan 2027', tracker['text'])
        self.assertIn('15 Dec 2026', tracker['text'])

    def test_canadian_dollars_three_letters_with_two_academic_and_a_letter_grade_minimum(self):
        c = item(build(True)[2], 'Coldwater')
        self.assertEqual(c['p']['fees']['application'], {'amount': 132.25, 'currency': 'CAD'})
        self.assertEqual(c['p']['fees']['tuition'], [{'audience': 'international', 'amount': 11250, 'currency': 'CAD'}])
        self.assertEqual(c['refNeed'], {'count': 3, 'academic': 2, 'professional': 0, 'unknown': False})
        self.assertEqual(c['p']['academic']['grade'], 'B+')
        self.assertEqual(c['p']['academic']['percent'], 76)
        deg = check(c, 'degree')
        self.assertEqual(deg['level'], 'check', "grades on another country's scale are never called a pass or a fail")
        self.assertIn('B+ average (76%)', deg['text'])
        self.assertIn('2:1 (67%)', deg['text'])
        limit = c['p']['documents']['statement']['limit']
        self.assertEqual((limit['max'], limit['unit']), (2500, 'characters'))

    def test_markdown_tables_overseas_and_home_rows_an_offer_first_scholarship_and_tuition_by_fee_status(self):
        fund = item(build(True)[2], 'Pennock')
        self.assertEqual([[d['date'], d['time'], d['audience']] for d in fund['p']['dates'] if d['category'] == 'deadline'],
                         [['2027-03-31', '12:00', 'international'], ['2027-06-30', '12:00', 'home']])
        self.assertTrue(any(d['date'] == '2027-09-27' and d['category'] == 'start' for d in fund['p']['dates']))
        self.assertTrue(fund['p']['rolling'], 'rolling admissions noticed')
        self.assertTrue(fund['p']['offerFirst'], 'the scholarship needs an offer first')
        self.assertEqual(iso(fund['bindingMs']), '2027-01-01T23:59', 'six weeks for a decision before 12 February')
        self.assertIs(fund['p']['fees']['none'], True)
        self.assertEqual([[t['audience'], t['amount'], t['currency']] for t in fund['p']['fees']['tuition']], [['home', 13950, 'GBP'], ['international', 29400, 'GBP']])
        self.assertEqual((fund['refNeed']['count'], fund['refNeed']['academic']), (1, 1))
        self.assertEqual(iso(item(build(False)[2], 'Pennock')['bindingMs']), '2027-06-30T11:00', 'a home applicant gets the home date, noon BST')

    def test_an_entry_requirement_given_as_a_uk_equivalent_is_compared_directly(self):
        t = item(build(True)[2], 'Tavistrand')
        self.assertEqual(check(t, 'degree')['level'], 'meets')
        self.assertEqual(t['p']['academic']['minClass'], '2:1')
        eng = check(t, 'english')
        self.assertEqual(eng['level'], 'check')
        self.assertIn('still in progress', eng['text'])

    def test_a_tracker_with_its_own_column_names_is_mapped_matched_and_merged(self):
        project, report, _ = build(True)
        tr = report['tracker']
        self.assertEqual((tr['mapping']['status'], tr['mapping']['institution'], tr['mapping']['deadline']), ("Where I'm at", 'School', 'Closing'))
        self.assertEqual((tr['matched'], tr['added']), (3, 1))
        self.assertTrue(any('10/02/2027' in p['reason'] and 'day/month' in p['reason'] for p in tr['problems']))
        self.assertEqual({p['institution'].split(' ')[0]: p['status'] for p in project['programmes']},
                         {'Coldwater': 'not-started', 'Pennock': 'drafting', 'Tavistrand': 'drafting', 'Brackenridge': 'not-started'})
        brack = next(p for p in project['programmes'] if 'Brackenridge' in p['institution'])
        self.assertTrue(any('time zone' in w for w in brack['warnings']), 'a tracker-only row says what is missing')

    def test_each_referee_is_planned_where_they_are_needed(self):
        a = build(True)[2]
        self.assertEqual(len(item(a, 'Coldwater')['refIds']), 3, 'all three, two of them academic')
        self.assertEqual(len(item(a, 'Pennock')['refIds']), 1)
        self.assertGreaterEqual(len({r for it in a['items'] for r in it['refIds']}), 2)

    def test_drafts_find_their_programme_by_file_name_or_by_the_university_they_name(self):
        progs = build(True)[0]['programmes']
        cold = next(p for p in progs if 'Coldwater' in p['institution'])
        tav = next(p for p in progs if 'Tavistrand' in p['institution'])
        soi = read('drafts', 'coldwater-statement-of-intent.txt')
        self.assertEqual(FC.guess_draft_programmes('coldwater-statement-of-intent.txt', soi, progs), [cold['id']])
        self.assertEqual(FC.guess_draft_programmes('my statement.txt', soi, progs), [cold['id']], 'by the name used in the text')
        text = docx_text(os.path.join(DIR, 'drafts', 'tavistrand-personal-statement.docx'))
        self.assertGreater(FC.count_words(text), 300)
        self.assertEqual(FC.guess_draft_programmes('tavistrand-personal-statement.docx', text, progs), [tav['id']])

    def test_a_cut_plan_keeps_the_greeting_and_title_out_of_the_opening_and_counts_characters_with_spaces(self):
        progs = build(True)[0]['programmes']
        cold = next(p for p in progs if 'Coldwater' in p['institution'])
        plan = FC.tailor_plan(read('drafts', 'coldwater-statement-of-intent.txt'), cold, progs)
        self.assertEqual((plan['unit'], plan['target']), ('characters', 2500))
        self.assertEqual((plan['rows'][0]['role'], plan['rows'][0]['reason']), ('frame', 'Greeting.'))
        self.assertEqual(plan['rows'][1]['role'], 'frame')
        self.assertEqual(plan['rows'][2]['role'], 'keep', 'the first real paragraph is the opening')
        self.assertTrue(plan['rows'][2]['reason'].startswith('Opening'))
        if plan['total'] > plan['target']:
            self.assertTrue(plan['after'] <= plan['target'] or plan['trimPct'] > 0)
        self.assertFalse(any(plan['rows'][i]['role'] == 'frame' for i in plan['cuts']), 'frames are never cut')

    def test_the_referee_letter_for_this_applicant_names_the_right_programmes_and_dates(self):
        project, _, a = build(True)
        letters = [l for l in FC.referee_letters(a, project['profile']) if l['subject']]
        self.assertEqual(len(letters), 3)
        self.assertIn('Coldwater Bay', next(l for l in letters if 'Treloar' in l['body'])['body'])
        self.assertNotRegex('\n'.join(l['subject'] + l['body'] for l in letters), 'undefined|NaN|null')

    def test_the_subject_of_a_programme_title_for_matching_drafts(self):
        self.assertEqual(FC.subject_of('Master of Science in Environmental Economics'), 'Environmental Economics')
        self.assertEqual(FC.subject_of('Master of Data Science'), 'Data Science')
        self.assertEqual(FC.subject_of('MSc Behavioural Science'), 'Behavioural Science')
        self.assertEqual(FC.subject_of('MPhil in Development Studies (full time)'), 'Development Studies')
        self.assertEqual(FC.subject_of('MSc'), '')
        self.assertEqual(FC.subject_of("Master's in Public Policy"), 'Public Policy')
        self.assertEqual(FC.subject_of('Master of Public Health'), 'Public Health')
        self.assertEqual(FC.subject_of('Master of Business Administration (MBA)'), 'Business Administration')
        self.assertEqual(FC.subject_of('M.Sc. Physics'), 'Physics')
        self.assertEqual(FC.subject_of('Master of Science'), '')

    def test_a_two_column_list_of_facts_is_not_read_as_a_table_with_a_header(self):
        text = '# MSc Test Studies\nKelda University, Leeds, United Kingdom\n\n| References | Two academic references |\n| Deadline | 15 January 2027 |\n| Decision | by 1 March 2027 |\n'
        p = FC.read_programme({'name': 'kv.md', 'text': text}, {'y': 2026, 'm': 12, 'd': 2}, {'userZone': 'Europe/London'})
        self.assertEqual([[d['date'], d['category']] for d in p['dates']], [['2027-01-15', 'deadline'], ['2027-03-01', 'decision']])
        self.assertEqual(p['references']['count'], 2)


if __name__ == '__main__':
    unittest.main()
