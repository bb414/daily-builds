"""A fourth applicant, mirroring tests/fourth-applicant.test.js.

An applicant in India (and the same pages for one in Germany), with text copied out of a PDF
prospectus, a German page with an AoE scholarship, a Canadian page with two intakes, a
Singapore page whose second round is for citizens only, a US page whose only deadline is
"the first Friday in February", and a Hong Kong page that lists three programmes in one table.
"""

import datetime
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)

from final_call import model as FC  # noqa: E402

DIR = os.path.join(ROOT, 'tests', 'fixtures', 'fourth-applicant')
ASOF = {'y': 2026, 'm': 12, 'd': 2}


def read(*parts, base=DIR):
    with open(os.path.join(base, *parts), encoding='utf-8', newline='') as fh:
        return fh.read()


PAGES = [{'name': f, 'text': read('pages', f)} for f in sorted(os.listdir(os.path.join(DIR, 'pages')))]


def iso(ms):
    return None if ms is None else datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')


def page(name):
    return FC.read_programme(next(p for p in PAGES if p['name'].startswith(name)), ASOF, {'userZone': 'Asia/Kolkata'})


def profile(name, need_funding=None):
    prof = json.loads(read(name))
    if need_funding is not None:
        prof['needFunding'] = need_funding
    return prof


def bindings(profile_file, need_funding):
    project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': PAGES, 'profile': profile(profile_file, need_funding)})['project']
    return {it['p']['institution'].split(' ')[0]: iso(it['bindingMs']) for it in FC.analyse(project)['items']}


def first(dates, date):
    return next(d for d in dates if d['date'] == date)


class FourthApplicant(unittest.TestCase):
    def test_hand_worked_binding_deadlines_for_an_applicant_in_india(self):
        self.assertEqual(bindings('profile-india.json', True), {
            'Bukit': '2027-01-15T15:59', 'Corrabhal': '2027-02-26T12:00', 'Pemberton': '2027-02-06T04:59',
            'Rideau': '2026-12-16T04:59', 'Tai': '2027-02-28T04:00', 'Hochschule': '2027-01-16T11:59'})
        self.assertEqual(bindings('profile-india.json', False), {
            'Bukit': '2027-01-15T15:59', 'Corrabhal': '2027-02-26T12:00', 'Pemberton': '2027-02-06T04:59',
            'Rideau': '2027-01-16T04:59', 'Tai': '2027-02-28T04:00', 'Hochschule': '2027-03-31T21:59'})

    def test_an_applicant_from_germany_uses_the_eu_dates_in_germany_and_in_the_netherlands(self):
        self.assertEqual(bindings('profile-germany.json', False)['Hochschule'], '2027-07-15T21:59')
        self.assertEqual(bindings('profile-germany.json', True)['Hochschule'], '2027-01-16T11:59')
        dutch = {'name': 'z.html', 'text': read('fixtures', 'third-applicant', 'pages', 'zuiderhaven-msc-urban-water.html', base=os.path.join(ROOT, 'tests'))}
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [dutch], 'profile': profile('profile-germany.json', False)})['project']
        it = FC.analyse(project)['items'][0]
        self.assertEqual(it['deadline']['audience'], 'home')
        self.assertEqual(iso(it['bindingMs']), '2027-05-01T21:59')

    def test_a_scholarship_in_aoe_does_not_set_the_page_zone_and_its_window_closes_on_the_funding_date(self):
        p = page('weserbergland')
        self.assertEqual(p['zone'], 'Europe/Berlin')
        self.assertEqual(first(p['dates'], '2027-07-15')['audience'], 'home', '"Bewerbungsschluss (EU/EWR)"')
        self.assertEqual(first(p['dates'], '2027-07-15')['category'], 'deadline')
        fund = first(p['dates'], '2027-01-15')
        self.assertEqual((fund['category'], fund['zone'], fund['fundingKind']), ('funding', 'AoE', 'application'), '"must be submitted by the same date"')
        self.assertEqual(first(p['dates'], '2026-11-01')['category'], 'other', 'the window opening is not a deadline')
        self.assertEqual(p['prompts'], ['Why renewable energy systems', 'Which of our three specialisations you would choose'])

    def test_two_intakes_the_earliest_deadline_still_open_eastern_with_pm_and_the_first_friday_in_february(self):
        p = page('rideau')
        self.assertEqual(p['zone'], 'America/New_York')
        self.assertTrue(any('More than one intake (September intake, January intake)' in w for w in p['warnings']))
        self.assertEqual(next(d for d in p['dates'] if d['category'] == 'reference')['date'], '2027-02-05', 'the first Friday in February 2027')
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [next(x for x in PAGES if 'rideau' in x['name'])], 'profile': profile('profile-india.json', False)})['project']
        it = FC.analyse(project)['items'][0]
        self.assertIn('more than one intake', it['deadline']['reason'])
        self.assertEqual(iso(it['refDueMs'])[:10], '2027-02-06', "referees are told the page's own date")

    def test_nth_weekdays_in_any_month(self):
        def d(t):
            return [[x['y'], x['m'], x['d']] for x in FC.find_dates(t)]
        self.assertEqual(d('the first Friday in February 2027'), [[2027, 2, 5]])
        self.assertEqual(d('the last Monday of May 2027'), [[2027, 5, 31]])
        self.assertEqual(d('the second Tuesday in March 2027'), [[2027, 3, 9]])

    def test_a_round_for_citizens_only_and_a_dash_between_two_full_dates_is_a_window(self):
        p = page('bukit')
        r2 = first(p['dates'], '2027-03-31')
        self.assertEqual(r2['round']['n'], 2)
        self.assertEqual(r2['audience'], 'home', '"Round 2 is open to Singapore citizens and permanent residents only"')
        self.assertEqual(first(p['dates'], '2027-01-16')['category'], 'open')
        self.assertEqual(p['prompts'], ['Why supply chain analytics', 'What you have done so far', 'What you plan to do after the programme'])

    def test_text_copied_from_a_pdf_lines_joined_words_unhyphenated_the_all_caps_university_named(self):
        p = page('corrabhal')
        self.assertEqual(p['institution'], 'Corrabhal University')
        intl = first(p['dates'], '2027-02-26')
        self.assertEqual((intl['time'], intl['audience']), ('12:00', 'international'))
        self.assertTrue(p['offerFirst'], '"who hold an offer of a place on the programme" across a line break')
        self.assertEqual(p['references']['academic'], 1)
        self.assertEqual(['%s:%s' % (t['audience'], FC.jstr(t['amount'])) for t in p['fees']['tuition']], ['home:11900', 'international:27300'], '\u00a36,000 off is not tuition')
        self.assertEqual(p['prompts'], ['Why you have chosen this programme', 'What you hope to do after graduating'])
        wrapped = ('A very long line of prospectus text that runs on past the margin and\ncontinues here. Another long line that also runs on without stopping at\nthe end of it. '
                   'A third long line that keeps going and going without any\nfull stop. And a fourth long line of text that wraps onto the next one\nhere. Then an equiv-\nalent word.')
        self.assertEqual(len(FC.clean_text(wrapped).split('\n')), 1)
        ordinary = 'Postgraduate virtual open evening: Wednesday 20 January 2027 at six. Book\nMSc Marine Policy'
        self.assertEqual(FC.clean_text(ordinary), ordinary, 'ordinary pages are not joined up')

    def test_an_assistantship_is_funding_a_unicode_minus_is_a_minus_and_the_only_deadline_is_a_weekday_phrase(self):
        p = page('pemberton')
        asst = first(p['dates'], '2027-01-08')
        self.assertEqual((asst['category'], asst['zone']), ('funding', 'America/New_York'))
        self.assertEqual(next(d for d in p['dates'] if d['category'] == 'deadline')['date'], '2027-02-05')
        self.assertEqual(FC.find_zone(FC.clean_text('due 8 January (UTC\u22125)'))['zone'], 'UTC-5')

    def test_a_table_of_several_programmes_keeps_its_own_row_with_rounds_and_clearing_from_the_column_headers(self):
        p = page('tai-lam')
        self.assertEqual(p['title'], 'MA Translation and Interpreting')
        self.assertEqual(p['otherProgrammes'], ['MSc Urban Analytics', 'MSocSc Media and Public Affairs'])
        self.assertTrue(any('This page lists 3 programmes' in w for w in p['warnings']))
        own = [d for d in p['dates'] if d['include']]
        self.assertEqual([[d['date'], d['round'] and d['round']['label']] for d in own], [['2026-11-30', 'Main'], ['2027-02-28', 'Late']])
        self.assertEqual(own[0]['fundingKind'], 'application', '"by the Main Round deadline" carries the scholarship')
        self.assertTrue(all('another programme on this page' in d['note'] for d in p['dates'] if not d['include']))

    def test_a_page_with_no_time_zone_follows_yours_when_yours_changes(self):
        v = {'name': 'a.txt', 'text': read('variants', 'ardencairn-msc-data-journalism.txt')}
        prof = profile('profile-india.json')
        prof['timeZone'] = 'Europe/London'
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [v], 'profile': prof})['project']
        self.assertEqual(iso(FC.analyse(project)['items'][0]['bindingMs']), '2027-02-20T17:00')
        project['profile']['timeZone'] = 'Asia/Kolkata'
        self.assertEqual(iso(FC.analyse(project)['items'][0]['bindingMs']), '2027-02-20T11:30')
        self.assertEqual(project['programmes'][0]['zone'], 'Asia/Kolkata')

    def test_statements_one_leftover_university_is_one_entry_and_no_questions_means_nothing_is_not_asked(self):
        progs = [FC.read_programme(x, ASOF, {'userZone': 'Asia/Kolkata'}) for x in PAGES]
        draft = read('drafts', 'master-statement-shipping.txt')
        corr = next(p for p in progs if 'Corrabhal' in p['institution'])
        fake_bukit = 'I would bring this experience to Bukit Serene, where the analytics focus at Bukit Serene suits me.'
        c = FC.check_draft(draft + '\n\n' + fake_bukit, corr, progs)
        b = [l for l in c['leftovers'] if 'Bukit' in l['name'] or 'Serene' in l['name']]
        self.assertEqual([l['name'] for l in b], ['Bukit Serene'])
        tai = next(p for p in progs if 'Tai Lam' in p['institution'])
        plan = FC.tailor_plan(draft, tai, progs)
        self.assertFalse(any(r['reason'] == 'Not something this programme asks about.' for r in plan['rows']))


if __name__ == '__main__':
    unittest.main()
