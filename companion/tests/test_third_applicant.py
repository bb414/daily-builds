"""A third applicant, mirroring tests/third-applicant.test.js.

A Dutch page laid out as a definition list, a New Zealand page with two intakes, an Irish
FAQ page that says "IST", a UK page saved from the browser with its menus, and a US page
with a priority round that carries fellowships. A UK applicant, so international everywhere
but the UK.
"""

import datetime
import json
import math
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

DIR = os.path.join(ROOT, 'tests', 'fixtures', 'third-applicant')
ASOF = {'y': 2026, 'm': 12, 'd': 2}


def read(*parts):
    with open(os.path.join(DIR, *parts), encoding='utf-8', newline='') as fh:
        return fh.read()


PAGES = [{'name': f, 'text': read('pages', f)} for f in sorted(os.listdir(os.path.join(DIR, 'pages')))]
_BUILT = {}


def build(need_funding):
    if need_funding not in _BUILT:
        profile = json.loads(read('profile.json'))
        profile['needFunding'] = need_funding
        built = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': PAGES, 'tracker': read('tracker.csv'), 'referees': read('referees.csv'), 'profile': profile})
        _BUILT[need_funding] = (built['project'], built['report'], FC.analyse(built['project']))
    return _BUILT[need_funding]


def iso(ms):
    return None if ms is None else datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')


def item(a, name):
    return next(it for it in a['items'] if name in it['p']['institution'])


def page(name):
    return FC.read_programme(next(p for p in PAGES if p['name'].startswith(name)), ASOF, {'userZone': 'Europe/London'})


def docx_text(path):
    with zipfile.ZipFile(path) as z:
        return FC.docx_xml_to_text(z.read('word/document.xml').decode('utf-8'))


class ThirdApplicant(unittest.TestCase):
    def test_hand_worked_binding_deadlines_with_and_without_funding(self):
        want = {
            'Brindlewood': ['2027-02-02T05:59', '2027-02-02T05:59'],
            'K\u014dwhai': ['2026-12-10T04:00', '2026-12-10T04:00'],  # two intakes: the earliest still open
            'Lough Carrig': ['2026-12-18T23:59', '2027-01-29T17:00'],
            'Saltmarsh': ['2027-02-12T12:00', '2027-07-31T11:00'],
            'Zuiderhaven': ['2027-01-10T22:59', '2027-01-15T22:59'],
        }
        for fund, col in ((True, 0), (False, 1)):
            a = build(fund)[2]
            for name, times in want.items():
                self.assertEqual(iso(item(a, name)['bindingMs']), times[col], name + (' with' if fund else ' without') + ' funding')

    def test_a_definition_list_keeps_each_label_with_its_date_so_the_audience_is_not_lost(self):
        p = page('zuiderhaven')
        self.assertEqual(p['country'], 'Netherlands', 'a sentence listing degree countries is not where the university is')
        self.assertEqual(p['zone'], 'Europe/Amsterdam')
        by = {d['date']: d for d in p['dates']}
        self.assertEqual(by['2027-01-15']['audience'], 'international', '"non-EU/EEA students" is not "EU/EEA students"')
        self.assertEqual(by['2027-05-01']['audience'], 'home')
        self.assertEqual((by['2027-01-10']['category'], by['2027-01-10']['fundingKind']), ('funding', 'application'))
        self.assertEqual([p['start']['y'], p['start']['m'], p['start']['d']], [2027, 8, 30])
        self.assertFalse(any('day first' in w for w in p['warnings']), 'one clearly day-first date settles the order for the page')
        self.assertEqual(p['references']['method'], 'upload', '"Upload the letters yourself" follows the reference line')

    def test_two_intakes_no_phantom_range_domestic_dates_kept_apart_and_a_warning(self):
        p = page('kowhai')
        self.assertFalse(any(d['date'] == '2027-06-01' for d in p['dates']), '"Trimester 1 and 15 June" is not a range')
        self.assertEqual([d['date'] for d in p['dates'] if d['audience'] == 'home'], ['2027-01-31', '2027-06-15'])
        self.assertTrue(any('More than one intake (Trimester 1, Trimester 2)' in w for w in p['warnings']))
        self.assertEqual([p['start']['y'], p['start']['m']], [2027, 2])
        self.assertEqual(p['zone'], 'Pacific/Auckland')

    def test_ist_on_an_irish_page_is_irish_time_a_late_window_never_binds_and_an_faq_answer_counts(self):
        p = page('lough-carrig')
        late = next(d for d in p['dates'] if d['date'] == '2027-06-30')
        self.assertEqual(late['zone'], 'Europe/Dublin')
        self.assertEqual(late['round']['label'], 'Late')
        self.assertEqual((p['references']['count'], p['references']['academic']), (2, 1), '"Q: How many references do I need? A: Two."')
        self.assertEqual(p['prompts'], ['Why you want to work in climate finance', 'What you have done so far'], 'FAQ questions are not statement prompts')
        self.assertEqual(p['decisionWeeks'], 4)
        it = item(build(False)[2], 'Lough Carrig')
        self.assertTrue(all(not (x['d'].get('round') and x['d']['round']['label'] == 'Late') for x in it['deadline']['alternatives']))

    def test_a_page_saved_with_its_menus_the_real_title_university_uk_time_and_the_studentship(self):
        p = page('saltmarsh')
        self.assertEqual((p['title'], p['institution']), ('MSc Marine and Coastal Policy', 'Saltmarsh Abbey University'))
        self.assertEqual(p['zone'], 'Europe/London', 'an open evening in GMT does not pin summer deadlines to GMT')
        self.assertEqual([[d['date'], d['fundingKind']] for d in p['dates'] if d['category'] == 'funding'], [['2027-02-12', 'application'], ['2027-02-26', 'separate']])
        self.assertEqual([t['amount'] for t in p['fees']['tuition']], [11750, 24900], 'the stipend is not tuition')
        self.assertEqual(next(d for d in p['dates'] if d['date'] == '2027-07-31')['audience'], 'all', '"for all applicants"')
        self.assertFalse(any(d['date'] == '2026-11-27' and d['include'] for d in p['dates']), 'a news item is not a deadline')

    def test_lower_case_central_time_a_us_state_a_closure_notice_and_a_passed_fellowship_round(self):
        p = page('brindlewood')
        self.assertEqual((p['zone'], p['country']), ('America/Chicago', 'United States'))
        self.assertIs(p['rolling'], False, '"as space allows" after the deadline is not rolling admissions')
        self.assertTrue(all(not (d['date'] == '2026-11-27' and d['include']) for d in p['dates']), 'a Thanksgiving closure is not a deadline')
        prio = next(d for d in p['dates'] if d.get('round') and d['round']['label'] == 'Priority')
        self.assertTrue(prio['funding'], 'fellowships named in the next sentence still ride on the priority deadline')
        self.assertFalse(any(q.startswith('Questions') for q in p['prompts']))
        lim = p['documents']['statement']['limit']
        self.assertEqual(lim['text'], 'two pages, double-spaced')
        self.assertEqual(FC.words_equivalent(lim), 500, 'two double-spaced pages hold about 500 words')
        it = item(build(True)[2], 'Brindlewood')
        self.assertIs(it['deadline'].get('fundingPassed'), True)
        self.assertIn('for a place only', it['deadline']['reason'])

    def test_a_priority_round_still_ahead_binds_when_funding_matters(self):
        v = {'name': 'brindlewood-priority-dec15.html', 'text': read('variants', 'brindlewood-priority-dec15.html')}
        profile = json.loads(read('profile.json'))
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [v], 'profile': profile})['project']
        self.assertEqual(iso(FC.analyse(project)['items'][0]['bindingMs']), '2026-12-16T05:59')
        profile['needFunding'] = False
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [v], 'profile': profile})['project']
        self.assertEqual(iso(FC.analyse(project)['items'][0]['bindingMs']), '2027-02-02T05:59')

    def test_time_zones_in_a_tracker_column_names_iana_ids_cities_and_countries(self):
        csv = 'University,Programme,Deadline,Time,Time zone\n' + '\n'.join([
            'A Uni,MSc A,15/01/2027,17:00,US Central', 'B Uni,MSc B,15/01/2027,17:00,Asia/Tokyo', 'C Uni,MSc C,15/01/2027,17:00,Singapore',
            'D Uni,MSc D,15/01/2027,17:00,NZ time', 'E Uni,MSc E,15/01/2027,17:00,Pacific time', 'F Uni,MSc F,15/01/2027,17:00,Irish time',
            'G Uni,MSc G,15/01/2027,17:00,Eastern', 'H Uni,MSc H,15/01/2027,17:00,Mars time'])
        r = FC.import_tracker(csv, ASOF, 'Europe/London')
        self.assertEqual([p['zone'] for p in r['programmes']], ['America/Chicago', 'Asia/Tokyo', 'Asia/Singapore', 'Pacific/Auckland', 'America/Los_Angeles', 'Europe/Dublin',
                                                                'America/New_York', 'Europe/London'])
        self.assertTrue(any('Mars time' in p['reason'] for p in r['problems']), 'an unknown zone is reported, not silently London')
        report = build(True)[1]
        self.assertEqual((report['tracker']['matched'], report['tracker']['added']), (5, 1))

    def test_twelve_midnight_is_the_end_of_the_day_not_noon(self):
        t = FC.find_time('12:00 midnight CET')
        self.assertEqual([t['h'], t['mi']], [23, 59])
        self.assertEqual([FC.find_time('12 noon')['h'], FC.find_time('12:00 noon')['h']], [12, 12])

    def test_statements_a_small_overage_is_trimmed_pages_are_double_spaced_and_coast_is_not_a_leftover_name(self):
        progs = build(True)[0]['programmes']
        lough = next(p for p in progs if 'Lough' in p['institution'])
        ls = read('drafts', 'lough-carrig-personal-statement.md')
        plan = FC.tailor_plan(ls, lough, progs)
        self.assertTrue(plan['total'] > plan['target'] and plan['total'] - plan['target'] < 100)
        self.assertEqual(plan['cuts'], [], 'forty-odd characters over is a trim, not a lost paragraph')
        self.assertTrue(0 < plan['trimPct'] <= 3)
        self.assertEqual(plan['missing'], FC.check_draft(ls, lough, progs)['missingTopics'], 'the plan and the check agree on what is missing')
        brind = next(p for p in progs if 'Brindlewood' in p['institution'])
        bs = read('drafts', 'brindlewood-statement-of-purpose.txt')
        bc = FC.check_draft(bs, brind, progs)
        self.assertEqual(bc['measure'], math.ceil(FC.count_words(bs) / 250 * 10) / 10)
        salt = next(p for p in progs if 'Saltmarsh' in p['institution'])
        st = docx_text(os.path.join(DIR, 'drafts', 'saltmarsh-personal-statement.docx'))
        self.assertEqual(FC.guess_draft_programmes('saltmarsh-personal-statement.docx', st, progs), [salt['id']])
        self.assertEqual(FC.check_draft(st, salt, progs)['leftovers'], [], '"Solway coast" is not "Kowhai Coast University"')
        self.assertEqual([l['name'] for l in bc['leftovers']], ['Zuiderhaven'], 'a real leftover still is flagged')

    def test_tuition_audiences_written_after_the_amount_and_audience_headings(self):
        def r(text):
            return FC.read_programme({'name': 'x.txt', 'text': text}, ASOF, {})

        def fees(t):
            return ['%s:%s' % (x['audience'], FC.jstr(x['amount'])) for x in r('MSc Fee Test\nFee University, Leeds, United Kingdom\n' + t)['fees']['tuition']]
        self.assertEqual(fees('Tuition fees 2027/28: \u00a313,950 for home students, \u00a329,400 for international students.'), ['home:13950', 'international:29400'])
        self.assertEqual(fees('Tuition fees: GBP 13,950 (home), GBP 29,400 (overseas).'), ['home:13950', 'international:29400'])
        self.assertEqual(fees('Tuition 2027/28: Home \u00a311,750; International \u00a324,900.'), ['home:11750', 'international:24900'])
        self.assertEqual([d['audience'] for d in r('MSc Test\nTest University home\nApplication deadline: 15 January 2027.')['dates']], ['all'], 'a logo link is not an audience')
        q = r('MSc Test\nTest University, Leeds, UK\n\nInternational applicants\nApply by 15 January 2027.\n\nHome applicants\nApply by 30 June 2027.')
        self.assertEqual([d['date'] + ':' + d['audience'] for d in q['dates']], ['2027-01-15:international', '2027-06-30:home'])


    def test_awards_in_the_plural_are_not_tuition_either(self):
        p = FC.read_programme({'name': 'x.txt', 'text': 'MSc Fee Test\nFee University, Leeds, United Kingdom\nFees and funding: tuition \u00a39,500 for home students. Ten scholarships of \u00a35,000 for EU students and bursaries worth up to \u00a32,000 are available.'}, ASOF, {})
        self.assertEqual([x['amount'] for x in p['fees']['tuition']], [9500])


if __name__ == '__main__':
    unittest.main()
