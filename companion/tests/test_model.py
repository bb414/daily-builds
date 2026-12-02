"""Unit tests of the Python model, mirroring the key cases in tests/model.test.js."""

import base64 as b64
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)
sys.path.insert(0, HERE)

from final_call import model as FC  # noqa: E402
from test_agreement import sample_inputs  # noqa: E402

ASOF = {'y': 2026, 'm': 12, 'd': 2}
LONDON_ASOF = FC.local_to_utc('Europe/London', 2026, 12, 2, 9, 0)


def utc(y, mon0, d, h=0, mi=0):
    return FC.date_utc(y, mon0, d, h, mi)


def read_file(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8', newline='') as fh:
        return fh.read()


def read(name, text):
    return FC.read_programme({'name': name, 'text': text}, ASOF, {'userZone': 'Europe/London'})


def sample_page(name):
    return read(name, read_file('data', 'sample', 'pages', name))


def deadline(p, date):
    return next((d for d in p['dates'] if d['date'] == date), None)


_BUILT = {}


def built():
    """The sample worked through once (tests that change it take a fresh copy)."""
    if 'b' not in _BUILT:
        _BUILT['b'] = FC.build_project(sample_inputs())
    return FC.clone(_BUILT['b'])


class TimeZones(unittest.TestCase):
    def test_uk_clocks_change_at_0100_utc(self):
        self.assertEqual(FC.offset_at('Europe/London', utc(2027, 2, 28, 0, 59)), 0)
        self.assertEqual(FC.offset_at('Europe/London', utc(2027, 2, 28, 1, 0)), 60)
        self.assertEqual(FC.offset_at('Europe/London', utc(2026, 9, 25, 0, 59)), 60)
        self.assertEqual(FC.offset_at('Europe/London', utc(2026, 9, 25, 1, 0)), 0)

    def test_us_eastern_second_sunday_march_first_sunday_november(self):
        self.assertEqual(FC.offset_at('America/New_York', utc(2027, 2, 14, 6, 59)), -300)
        self.assertEqual(FC.offset_at('America/New_York', utc(2027, 2, 14, 7, 0)), -240)
        self.assertEqual(FC.offset_at('America/New_York', utc(2027, 10, 7, 5, 59)), -240)
        self.assertEqual(FC.offset_at('America/New_York', utc(2027, 10, 7, 6, 0)), -300)

    def test_southern_hemisphere_summer_time_spans_new_year(self):
        self.assertEqual(FC.offset_at('Australia/Sydney', utc(2027, 0, 15)), 660)
        self.assertEqual(FC.offset_at('Australia/Sydney', utc(2027, 6, 15)), 600)
        self.assertEqual(FC.offset_at('Pacific/Auckland', utc(2027, 0, 15)), 780)
        self.assertEqual(FC.offset_at('Pacific/Auckland', utc(2027, 6, 15)), 720)

    def test_singapore_1700_is_0900_in_london_in_december(self):
        l = FC.utc_to_local('Europe/London', FC.local_to_utc('Asia/Singapore', 2026, 12, 9, 17, 0))
        self.assertEqual([l['d'], l['h'], l['mi'], l['abbr']], [9, 9, 0, 'GMT'])

    def test_us_eastern_late_evening_is_next_morning_in_london(self):
        l = FC.utc_to_local('Europe/London', FC.local_to_utc('America/New_York', 2027, 1, 5, 23, 59))
        self.assertEqual([l['m'], l['d'], l['h'], l['mi']], [1, 6, 4, 59])

    def test_anywhere_on_earth_and_fixed_offsets(self):
        self.assertEqual(FC.iso_timestamp(FC.local_to_utc('AoE', 2027, 3, 1, 23, 59)), '2027-03-02T11:59:00.000Z')
        self.assertEqual(FC.offset_at('UTC+8', 0), 480)
        self.assertEqual(FC.offset_at('UTC-5:30', 0), -330)


class DatesTimesZones(unittest.TestCase):
    def test_dates_in_many_written_forms(self):
        def f(s, o=None):
            return [[d['y'], d['m'], d['d']] for d in FC.find_dates(s, o)]
        self.assertEqual(f('Apply by 15 January 2027.'), [[2027, 1, 15]])
        self.assertEqual(f('Deadline: January 5, 2027'), [[2027, 1, 5]])
        self.assertEqual(f('closes on the 3rd of March 2027'), [[2027, 3, 3]])
        self.assertEqual(f('2027-02-14'), [[2027, 2, 14]])
        self.assertEqual(f('15/01/2027'), [[2027, 1, 15]])
        self.assertEqual(f('15.01.2027'), [[2027, 1, 15]])
        self.assertEqual(f('03/25/2027'), [[2027, 3, 25]])
        self.assertEqual(f('03/01/2027', {'usDates': True}), [[2027, 3, 1]])
        self.assertEqual(f('1-15 December 2026'), [[2026, 12, 1], [2026, 12, 15]])
        self.assertEqual(f('you may apply in May'), [])
        self.assertEqual(f('IELTS 6.5 and 7.0 overall'), [])

    def test_times_next_to_dates(self):
        def t(s):
            r = FC.find_time(s)
            return [r['h'], r['mi']] if r else None
        self.assertEqual(t('at 12 noon'), [12, 0])
        self.assertEqual(t('11:59 pm'), [23, 59])
        self.assertEqual(t('5.00 pm (Singapore time)'), [17, 0])
        self.assertEqual(t('at 11:59 p.m. ET'), [23, 59])
        self.assertEqual(t('17h00'), [17, 0])
        self.assertEqual(t('by midnight'), [23, 59])
        self.assertEqual(t('12 a.m.'), [0, 0])
        self.assertIsNone(t('a GPA of 3.30/4'))

    def test_time_zones_named_in_prose(self):
        def z(s):
            return (FC.find_zone(s) or {}).get('zone')
        self.assertEqual(z('12:00 noon UK time'), 'Europe/London')
        self.assertEqual(z('23:59 CET'), 'Europe/Paris')
        self.assertEqual(z('(Singapore time, GMT+8)'), 'Asia/Singapore')
        self.assertEqual(z('11:59 p.m. ET'), 'America/New_York')
        self.assertEqual(z('23:59 AoE'), 'AoE')
        self.assertEqual(z('GMT+8'), 'UTC+8')
        self.assertEqual(z('Swiss time'), 'Europe/Zurich')
        self.assertIsNone(z('no zone here'))


class SamplePages(unittest.TestCase):
    def test_aldermoor_rounds_with_one_time_below_the_table(self):
        p = sample_page('aldermoor-msc-ai-for-business.html')
        self.assertEqual(p['title'], 'MSc Artificial Intelligence for Business')
        self.assertEqual(p['institution'], 'Aldermoor University')
        self.assertEqual(p['url'], 'https://www.aldermoor.example.ac.uk/study/msc-ai-business')
        r1 = deadline(p, '2026-12-10')
        self.assertEqual([r1['category'], r1['round']['label'], r1['time'], r1['zone']], ['deadline', 'Round 1', '12:00', 'Europe/London'])
        self.assertIs(deadline(p, '2027-01-28')['funding'], True, 'round 2 keeps the scholarship')
        self.assertIs(deadline(p, '2027-03-25')['funding'], False)
        self.assertEqual([p['references']['count'], p['references']['academic'], p['references']['method']], [2, 1, 'portal'])
        self.assertEqual(p['documents']['statement']['limit']['max'], 1000)
        self.assertEqual(len(p['prompts']), 3)
        self.assertEqual(p['academic']['minClass'], '2:1')
        self.assertEqual(p['english']['tests']['IELTS']['overall'], 7)
        self.assertEqual(p['english']['tests']['IELTS']['components']['writing'], 6.5)
        self.assertTrue(p['english']['waiver']['ukOnly'])
        self.assertIs(p['fees']['none'], True)

    def test_rhinemark_window_scholarship_and_character_limit(self):
        p = sample_page('rhinemark-msc-digital-transformation.txt')
        self.assertEqual(deadline(p, '2026-10-01')['category'], 'open')
        self.assertEqual(deadline(p, '2027-01-15')['category'], 'deadline')
        s = deadline(p, '2026-12-15')
        self.assertEqual([s['category'], s['fundingKind'], s['zone']], ['funding', 'application', 'Europe/Paris'])
        lim = p['documents']['statement']['limit']
        self.assertEqual([lim['min'], lim['max'], lim['unit'], lim['spaces']], [None, 4000, 'characters', True])
        self.assertEqual(p['documents']['gmat']['status'], 'optional')
        self.assertEqual(p['documents']['gre']['status'], 'optional')
        self.assertEqual(p['documents']['transcript']['notes'], ['certified copies', 'translation if not in English'])
        self.assertEqual([p['references']['academic'], p['references']['professional']], [1, 1])
        self.assertEqual(p['fees']['application'], {'amount': 80, 'currency': 'EUR'})
        self.assertEqual(p['academic']['gpa'], 3)

    def test_strathlinn_rolling_split_dates_and_offer_first_scholarship(self):
        p = sample_page('strathlinn-msc-business-analytics.html')
        self.assertIs(p['rolling'], True)
        self.assertEqual(deadline(p, '2027-06-30')['audience'], 'international')
        self.assertEqual(deadline(p, '2027-07-31')['audience'], 'home')
        self.assertEqual(deadline(p, '2027-02-05')['fundingKind'], 'separate')
        self.assertEqual(p['offerFirst']['weeks'], 4)
        self.assertEqual(p['references']['count'], 1)

    def test_lowmont_open_and_close_in_one_sentence(self):
        p = sample_page('lowmont-msc-management-technology.txt')
        self.assertEqual(p['title'], 'MSc Management, Technology and Economics')
        self.assertEqual(deadline(p, '2026-11-01')['category'], 'open')
        self.assertEqual(deadline(p, '2026-12-16')['time'], '23:59')
        self.assertEqual(deadline(p, '2026-12-22')['category'], 'reference')
        self.assertEqual(p['academic']['minClass'], 'First')
        self.assertEqual(p['documents']['gre']['status'], 'optional')
        self.assertTrue(p['english']['waiver']['englishMajority'])

    def test_harbourline_scholarship_round_before_the_course_deadline(self):
        p = sample_page('harbourline-msc-applied-ai.html')
        s = deadline(p, '2026-12-09')
        self.assertEqual([s['category'], s['fundingKind'], s['time'], s['zone']], ['funding', 'application', '17:00', 'Asia/Singapore'])
        self.assertEqual([p['references']['due']['kind'], p['references']['due']['days']], ['offset', 14])
        self.assertEqual([p['english']['validity']['years'], p['english']['validity']['from']], [2, 'application'])
        self.assertEqual(p['fees']['application'], {'amount': 50, 'currency': 'SGD'})
        self.assertEqual([p['start']['y'], p['start']['m']], [2027, 8])

    def test_halvorsen_us_dates_priority_round_deposit_and_decision(self):
        p = sample_page('halvorsen-ms-technology-management.txt')
        pri = deadline(p, '2027-01-05')
        self.assertEqual([pri['round']['label'], pri['funding']], ['Priority', True])
        self.assertEqual(deadline(p, '2027-03-15')['category'], 'decision')
        self.assertEqual(deadline(p, '2027-04-15')['category'], 'deposit')
        self.assertEqual(p['documents']['gre']['status'], 'not required')
        self.assertEqual(p['documents']['gmat']['status'], 'not required')
        self.assertEqual(p['references']['count'], 3)
        self.assertEqual(p['prompts'], ['Your professional goals', 'Why Halvorsen is the right fit'])
        self.assertEqual(p['fees']['deposit']['amount'], 500)

    def test_wealdbridge_markdown_no_references_separate_bursary(self):
        p = sample_page('wealdbridge-ma-ai-policy.md')
        self.assertEqual(p['title'], 'MA AI Policy and Governance')
        self.assertEqual(p['institution'], 'Wealdbridge University')
        self.assertIs(p['references']['none'], True)
        self.assertEqual(p['documents']['writing']['limit']['max'], 3000)
        self.assertEqual(deadline(p, '2027-03-12')['fundingKind'], 'separate')
        self.assertEqual(p['english']['tests']['IELTS']['components']['writing'], 7)
        self.assertEqual(p['english']['tests']['IELTS']['components']['reading'], 6.5)

    def test_messy_page_pasted_from_a_browser(self):
        p = read('pasted.txt', read_file('data', 'messy', 'page-pasted-from-browser.txt'))
        self.assertEqual([p['institution'], p['zone']], ['Eastreach University', 'Europe/Dublin'])
        first = deadline(p, '2027-01-15')
        self.assertEqual([first['category'], first['time']], ['deadline', '17:00'])
        self.assertEqual(p['references']['method'], 'upload')
        lim = p['documents']['statement']['limit']
        self.assertEqual([lim['min'], lim['max']], [600, 900])


class BindingDeadline(unittest.TestCase):
    def test_needing_funding_moves_the_date_to_the_scholarship_round(self):
        p = sample_page('harbourline-msc-applied-ai.html')
        with_funding = FC.binding_deadline(p, {'needFunding': True, 'homeCountry': 'Czechia'}, LONDON_ASOF)
        self.assertEqual([with_funding['binding']['d']['date'], with_funding['kind']], ['2026-12-09', 'funding'])
        self.assertEqual(FC.binding_deadline(p, {'needFunding': False, 'homeCountry': 'Czechia'}, LONDON_ASOF)['binding']['d']['date'], '2027-01-31')

    def test_aiming_early_or_last_safe(self):
        p = sample_page('aldermoor-msc-ai-for-business.html')
        bd = FC.binding_deadline
        self.assertEqual(bd(p, {'needFunding': True, 'aim': 'last-safe'}, LONDON_ASOF)['binding']['d']['date'], '2027-01-28')
        self.assertEqual(bd(p, {'needFunding': True, 'aim': 'earliest'}, LONDON_ASOF)['binding']['d']['date'], '2026-12-10')
        self.assertEqual(bd(p, {'needFunding': False, 'aim': 'last-safe'}, LONDON_ASOF)['binding']['d']['date'], '2027-03-25')
        later = FC.local_to_utc('Europe/London', 2026, 12, 11, 9, 0)
        self.assertEqual(bd(p, {'needFunding': False, 'aim': 'earliest'}, later)['binding']['d']['date'], '2027-01-28')

    def test_offer_first_scholarship_pulls_the_application_forward(self):
        p = sample_page('strathlinn-msc-business-analytics.html')
        r = FC.binding_deadline(p, {'needFunding': True, 'homeCountry': 'Czechia'}, LONDON_ASOF)
        self.assertEqual(r['binding']['d']['date'], '2027-01-08')
        self.assertTrue(r['binding']['d']['derived'])
        self.assertEqual(FC.binding_deadline(p, {'needFunding': False, 'homeCountry': 'Czechia'}, LONDON_ASOF)['binding']['d']['date'], '2027-06-30')
        self.assertEqual(FC.binding_deadline(p, {'needFunding': False, 'homeCountry': 'United Kingdom'}, LONDON_ASOF)['binding']['d']['date'], '2027-07-31')

    def test_closed_rolling_and_missing(self):
        closed = read('x.txt', 'MSc Old\nOld University\nApplication deadline: 1 October 2026.')
        self.assertEqual(FC.binding_deadline(closed, {}, LONDON_ASOF)['kind'], 'closed')
        rolling = read('y.txt', 'MSc Rolling\nRoll University\nWe review applications on a rolling basis.')
        r = FC.binding_deadline(rolling, {'rollingDays': 28}, LONDON_ASOF)
        self.assertEqual([r['kind'], r['binding']['d']['date']], ['rolling', '2026-12-30'])
        none = read('z.txt', 'MSc Nothing\nNone University\nA lovely course.')
        self.assertEqual(FC.binding_deadline(none, {}, LONDON_ASOF)['kind'], 'none')
        self.assertTrue(any('No application deadline' in w for w in none['warnings']))


class AnalysedSample(unittest.TestCase):
    def setUp(self):
        self.project = built()['project']
        self.a = FC.analyse(self.project)

    def item(self, s):
        return next(it for it in self.a['items'] if s in it['p']['institution'])

    def check(self, s, key):
        return next(c for c in self.item(s)['checks'] if c['key'] == key)

    def test_requirement_checks(self):
        self.assertEqual(self.check('Harbourline', 'english')['level'], 'short')
        self.assertRegex(self.check('Harbourline', 'english')['text'], 'more than two years old')
        self.assertEqual(self.check('Lowmont', 'english')['level'], 'meets')
        self.assertEqual(self.check('Aldermoor', 'english')['level'], 'check', 'exemption is for completed degrees')
        self.assertEqual(self.check('Lowmont', 'degree')['level'], 'short')
        self.assertEqual(self.check('Strathlinn', 'degree')['level'], 'meets')
        self.assertEqual(self.check('Harbourline', 'tracker')['level'], 'check')
        self.assertEqual(self.check('Aldermoor', 'tracker')['level'], 'info')

    def test_one_letter_per_referee_in_their_own_zone(self):
        letters = FC.referee_letters(self.a, self.project['profile'])
        self.assertEqual(len(letters), 3)
        hana = next(l for l in letters if 'Hana' in l['body'])
        self.assertRegex(hana['body'], '^Dear Hana,')
        self.assertIn('23:59 CET there', hana['body'])
        self.assertIn('Tuesday 15 December 2026, 23:59 your time', hana['body'], 'Prague is on CET too')
        raman = next(l for l in letters if 'Dr Raman' in l['body'])
        self.assertIn('next day or two', raman['body'])
        self.assertNotRegex(raman['body'], 'arrive by .*November')

    def test_draft_checks(self):
        h = self.item('Harbourline')['drafts'][0]['check']
        self.assertEqual([h['limitState'], h['over'], [x['name'] for x in h['leftovers']], h['placeholders'], h['mentionsOwn']], ['over', 59, ['Aldermoor'], ['[programme name]'], False])
        r = self.item('Rhinemark')['drafts'][0]['check']
        self.assertEqual([r['limitState'], r['measure']], ['over', 4043])
        al = self.item('Aldermoor')['drafts'][0]['check']
        self.assertEqual([al['limitState'], al['leftovers']], ['fits', []])

    def test_the_headline(self):
        s = self.a['summary']
        self.assertEqual([s['count'], s['submitted'], s['offers'], s['waiting'], s['requests'], s['portalEmails']], [7, 2, 1, 1, 3, 11], 'Wealdbridge sent and Strathlinn already holding an offer')
        f = s['first']
        self.assertEqual([f['institution'], f['yourDay'], f['yourTime'], f['theirTime'], f['daysBeforeCourse']], ['Harbourline University Singapore', 'Wednesday 9 December 2026', '09:00', '17:00', 53])

    def test_calendar_file(self):
        ics = FC.to_ics(self.project, self.a)
        text = ics['text']
        self.assertTrue(text.startswith('BEGIN:VCALENDAR\r\n') and text.endswith('END:VCALENDAR\r\n'))
        for line in text.split('\r\n'):
            self.assertLessEqual(len(FC.from_js(line).encode('utf-8')), 75, line)
        self.assertEqual(text.count('BEGIN:VEVENT'), ics['events'])
        self.assertIn('DTEND:20261209T090000Z', text)
        self.assertNotIn('\n', text.replace('\r\n', ''))

    def test_tracker_csv_earliest_first_and_formula_safe(self):
        rows = FC.parse_csv(FC.tracker_csv(self.project, self.a))
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[1][0], 'Harbourline University Singapore')
        self.project['programmes'][0]['notes'] = '=HYPERLINK("x")'
        again = FC.parse_csv(FC.tracker_csv(self.project, FC.analyse(self.project)))
        self.assertTrue(any('\'=HYPERLINK("x")' in r for r in again))

    def test_plan_file_round_trip(self):
        again = FC.load_project(FC.serialise(self.project))
        self.assertEqual(FC.analyse(again)['summary'], self.a['summary'])
        with self.assertRaisesRegex(ValueError, 'not a Final call plan'):
            FC.load_project('not json')
        with self.assertRaisesRegex(ValueError, 'no programmes'):
            FC.load_project('{"hello": 1}')


class Referees(unittest.TestCase):
    def test_balanced_and_missing_professional_reported(self):
        refs = [{'id': 'a', 'name': 'Dr A', 'kind': 'academic'}, {'id': 'b', 'name': 'Dr B', 'kind': 'academic'}]

        def mk(pid, count, academic, professional, ms):
            return {'p': {'id': pid, 'references': {'count': count, 'academic': academic, 'professional': professional}}, 'bindingMs': ms}
        plan = FC.plan_referees([mk('p1', 2, 1, 1, 1), mk('p2', 1, 1, 0, 2), mk('p3', 1, 0, 0, 3)], refs, {})
        self.assertEqual([plan['assign']['p1'], plan['assign']['p2'], plan['assign']['p3']], [['a', 'b'], ['a'], ['b']])
        self.assertRegex(' '.join(plan['shortfall']['p1']), 'professional')

    def test_salutations(self):
        self.assertEqual(FC.salutation('Prof. Tom Ellery'), 'Professor Ellery')
        self.assertEqual(FC.salutation('Dr Priya Raman'), 'Dr Raman')

    def test_referee_lists_as_csv_or_plain_lines(self):
        csv = FC.parse_referees(read_file('data', 'sample', 'referees.csv'))
        self.assertEqual([r['kind'] for r in csv['referees']], ['academic', 'academic', 'professional'])
        self.assertEqual([csv['referees'][2]['timeZone'], csv['referees'][0]['leadDays']], ['Europe/Prague', 28])
        lines = FC.parse_referees('Dr Jane Example - dissertation supervisor - jane@example.ac.uk\nSam Boss; line manager at my internship')
        self.assertEqual(len(lines['referees']), 2)
        self.assertEqual([lines['referees'][0]['email'], lines['referees'][0]['kind'], lines['referees'][1]['kind']], ['jane@example.ac.uk', 'academic', 'professional'])


class Statements(unittest.TestCase):
    def test_word_and_character_counts(self):
        self.assertEqual(FC.count_words('  Hello, world - and well-being.  '), 4)
        self.assertEqual(FC.count_chars('ab c', True), 4)
        self.assertEqual(FC.count_chars('ab c', False), 3)
        self.assertEqual(FC.count_chars('ab \U0001F393', True), 5, 'an emoji counts as two, as in JavaScript')

    def test_limits_written_in_different_ways(self):
        def l(s):
            return [[x['min'], x['max'], x['unit'], x['spaces']] for x in FC.find_limits(s)]
        self.assertEqual(l('no more than 1,000 words'), [[None, 1000, 'words', None]])
        self.assertEqual(l('max. 4,000 characters including spaces'), [[None, 4000, 'characters', True]])
        self.assertEqual(l('3000 characters (excluding spaces)'), [[None, 3000, 'characters', False]])
        self.assertEqual(l('between 500 and 800 words'), [[500, 800, 'words', None]])
        self.assertEqual(l('two pages maximum'), [[None, 2, 'pages', None]])
        self.assertEqual(FC.words_equivalent({'max': 4000, 'unit': 'characters', 'spaces': True}), 645)


class CsvAndTrackers(unittest.TestCase):
    def test_quotes_commas_bom_semicolons_and_line_breaks(self):
        rows = FC.parse_csv('\ufeffa,b,c\n"x, y","say ""hi""","line\nbreak"\n\n1,2,3')
        self.assertEqual(rows[0], ['a', 'b', 'c'])
        self.assertEqual(rows[1], ['x, y', 'say "hi"', 'line\nbreak'])
        self.assertEqual([rows[1].line, rows[3].line], [2, 5])
        self.assertEqual(FC.parse_csv('a;b\n1;2')[1], ['1', '2'])
        self.assertEqual(FC.parse_csv('a\tb\n1\t2')[1], ['1', '2'])

    def test_messy_excel_tracker(self):
        r = FC.import_tracker(read_file('data', 'messy', 'tracker-excel-semicolons.csv'), ASOF, 'Europe/London')
        self.assertEqual([r['mapping'][k] for k in ('institution', 'title', 'deadline', 'status')], ['University', 'Programme name', 'Closing date', 'Where I am'])
        self.assertEqual(len(r['programmes']), 6, 'the row with only a programme name is kept')
        ald = next(p for p in r['programmes'] if 'Aldermoor' in p['institution'])
        self.assertEqual([ald['dates'][0]['date'], ald['dates'][0]['time'], ald['status']], ['2026-12-10', '12:00', 'drafting'])
        rh = next(p for p in r['programmes'] if 'Rhinemark' in p['institution'])
        self.assertEqual([rh['dates'][0]['zone'], rh['fees']['application']], ['Europe/Paris', {'amount': 80, 'currency': 'EUR'}])
        lm = next(p for p in r['programmes'] if 'Lowmont' in p['institution'])
        self.assertEqual([lm['dates'][0]['date'], lm['status']], ['2026-12-16', 'drafting'])
        reasons = '\n'.join(x['reason'] for x in r['problems'])
        for bit in ('next spring', 'No university or programme name', '03/01/2027'):
            self.assertIn(bit, reasons)
        self.assertEqual([FC.status_from_text('not started'), FC.status_from_text('Submitted 28/11'), FC.status_from_text('Offer!')], ['not-started', 'submitted', 'offer'])

    def test_sample_tracker_merges_and_keeps_statuses(self):
        b = built()
        self.assertEqual([b['report']['tracker']['matched'], b['report']['tracker']['added']], [7, 0])

        def st(s):
            return next(p for p in b['project']['programmes'] if s in p['institution'])['status']
        self.assertEqual([st('Wealdbridge'), st('Rhinemark'), st('Lowmont')], ['submitted', 'not-started', 'drafting'])


class FileFormats(unittest.TestCase):
    """Loop 1: pages saved as a single file, Word drafts and exam calendars."""

    def test_mhtml_page_is_read_like_the_web_page(self):
        text = read_file('data', 'messy', 'eastreach-saved-as-single-file.mhtml')
        self.assertTrue(FC.looks_like_mhtml(text))
        p = read('eastreach-saved-as-single-file.mhtml', text)
        self.assertEqual([p['source']['kind'], p['title'], p['institution'], p['url']], ['mhtml', 'MSc Data Science and Society', 'Eastreach University', 'https://www.eastreach.example.ie/pg/data-science'])
        self.assertEqual([[d['date'], d['time'], d['zone']] for d in p['dates'] if d['category'] == 'deadline'], [['2027-01-15', '17:00', 'Europe/Dublin'], ['2027-03-15', '17:00', 'Europe/Dublin']])
        self.assertEqual(p['fees']['application'], {'amount': 35, 'currency': 'EUR'})

    def test_utf8_decoding_replaces_broken_bytes(self):
        bad = chr(0xfffd)
        self.assertEqual(FC.utf8_decode([0x43, 0x61, 0x66, 0xc3, 0xa9]), 'Caf' + chr(0xe9))
        self.assertEqual(FC.utf8_decode([0x41, 0xff, 0x42]), 'A' + bad + 'B')
        self.assertEqual(FC.utf8_decode([0xe2, 0x82]), bad + bad)
        self.assertEqual(FC.utf8_decode([0xf0, 0x9f, 0x8e, 0x93]), chr(0xd83c) + chr(0xdf93), 'a surrogate pair, as in a JavaScript string')
        self.assertEqual(FC.from_js(FC.utf8_decode([0xf0, 0x9f, 0x8e, 0x93])), chr(0x1f393))

    def test_word_document_xml_becomes_paragraphs(self):
        xml = ('<w:document><w:body><w:p><w:r><w:t>Dear</w:t></w:r><w:r><w:t xml:space="preserve"> committee,</w:t></w:r></w:p><w:p><w:r><w:t>Line&amp;two</w:t>'
               '<w:tab/><w:t>tabbed</w:t></w:r><w:del><w:r><w:delText>gone</w:delText></w:r></w:del></w:p></w:body></w:document>')
        self.assertEqual(FC.docx_xml_to_text(xml), 'Dear committee,\nLine&two\ttabbed\n')

    def test_exam_calendar_becomes_busy_periods_ignoring_holidays(self):
        b = FC.busy_from_ics(read_file('data', 'sample', 'exam-timetable.ics'))
        self.assertEqual([b['events'], b['examsOnly']], [5, True])
        self.assertEqual(b['periods'], [{'from': '2027-01-12', 'to': '2027-01-14', 'label': 'Exams (2)'}, {'from': '2027-01-19', 'to': '2027-01-21', 'label': 'Exams (2)'}])
        all_day = FC.busy_from_ics('BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20270301\nDTEND;VALUE=DATE:20270303\nSUMMARY:Field trip\nEND:VEVENT\nEND:VCALENDAR')
        self.assertEqual(all_day['periods'], [{'from': '2027-03-01', 'to': '2027-03-02', 'label': 'Field trip'}])
        self.assertEqual(FC.busy_from_ics('not a calendar')['periods'], [])

    def test_calendar_times_in_utc_are_read_in_your_own_time_zone(self):
        ics = 'BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20270114T233000Z\nDTEND:20270115T013000Z\nSUMMARY:Online exam\nEND:VEVENT\nEND:VCALENDAR'
        self.assertEqual(FC.busy_from_ics(ics, 'Asia/Singapore')['periods'], [{'from': '2027-01-15', 'to': '2027-01-15', 'label': 'Online exam'}])
        self.assertEqual(FC.busy_from_ics(ics, 'Europe/London')['periods'], [{'from': '2027-01-14', 'to': '2027-01-15', 'label': 'Online exam'}])
        self.assertEqual(FC.busy_from_ics(ics)['periods'], FC.busy_from_ics(ics, 'Europe/London')['periods'], 'no zone: the UTC day as written')


class Rereading(unittest.TestCase):
    """Loop 2: re-reading a page that has changed."""

    def test_lists_what_moved_and_keeps_your_decisions(self):
        a = sample_page('aldermoor-msc-ai-for-business.html')
        b = read('aldermoor-msc-ai-for-business-resaved.html', read_file('data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html'))
        self.assertTrue(FC.same_programme(a, b))
        a['status'], a['notes'] = 'drafting', 'ask about round 1'
        a['dates'].append({'id': 'mine', 'date': '2027-01-20', 'time': '09:00', 'zone': 'Europe/London', 'category': 'interview', 'snippet': 'Added by you', 'include': True, 'audience': 'all'})
        r = FC.apply_reread(a, b, '2026-12-20')
        self.assertEqual([c['kind'] for c in r['changes']], ['moved', 'statement', 'references'])
        self.assertRegex(r['changes'][0]['text'], 'Round 2 deadline moved from Thu 28 Jan 2027 12:00 GMT to Thu 4 Feb 2027 12:00 GMT')
        self.assertEqual([r['programme']['id'], r['programme']['status'], r['programme']['notes']], [a['id'], 'drafting', 'ask about round 1'])
        self.assertTrue(any(d['id'] == 'mine' for d in r['programme']['dates']), 'dates you added are kept')
        self.assertEqual(len(r['programme']['history'][0]['changes']), 3)
        self.assertEqual(FC.compare_programs(a, a), [])
        self.assertFalse(FC.same_programme(a, sample_page('lowmont-msc-management-technology.txt')))

    def test_history_keeps_the_last_ten_entries(self):
        a = sample_page('aldermoor-msc-ai-for-business.html')
        b = read('aldermoor-msc-ai-for-business-resaved.html', read_file('data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html'))
        a['history'] = [{'day': '2026-11-%02d' % i, 'changes': ['x']} for i in range(1, 11)]
        h = FC.apply_reread(a, b, '2026-12-20')['programme']['history']
        self.assertEqual([len(h), h[0]['day'], h[-1]['day']], [10, '2026-11-02', '2026-12-20'])
        self.assertEqual(FC.apply_reread(a, a, '2026-12-20')['programme']['history'], a['history'], 'no changes, no new entry')


class Arrivals(unittest.TestCase):
    """Loop 3: after you apply."""

    def test_when_to_hear_the_offer_its_reply_by_date_and_the_real_cost(self):
        project = built()['project']
        a = FC.analyse(project)
        st = next(it for it in a['items'] if 'Strathlinn' in it['p']['institution'])
        self.assertEqual([st['p']['status'], st['p']['submittedOn'], st['p']['offer']], ['offer', '2026-10-12', {'replyBy': '2027-01-15', 'conditions': '2:1'}])
        self.assertEqual(st['arrival']['conditionsState'], 'on track')
        self.assertEqual(st['arrival']['net'], {'amount': 27450, 'currency': 'GBP', 'mixed': False}, 'international fee, because fees are paid as international')
        self.assertTrue(any(t['kind'] == 'reply' and t['day'] == '2027-01-13' for t in st['tasks']))
        self.assertIn('You hold the offer it needs', next(t for t in st['tasks'] if t['kind'] == 'funding')['detail'])
        we = next(it for it in a['items'] if 'Wealdbridge' in it['p']['institution'])
        self.assertEqual(we['p']['submittedOn'], '2026-11-28')
        self.assertEqual([we['arrival']['expected']['day'], we['arrival']['expected']['basis'], we['arrival']['chase']], ['2027-01-23', 'assumed', False])
        # six weeks after the expected date with no news, it suggests asking
        project['asOf'] = '2027-02-10T09:00'
        later = next(it for it in FC.analyse(project)['items'] if 'Wealdbridge' in it['p']['institution'])
        self.assertTrue(later['arrival']['chase'])
        self.assertTrue(any(t['kind'] == 'decision-chase' for t in later['tasks']))
        mail = FC.decision_chase_email(later['p'], later['arrival'], project['profile'])
        self.assertIn('I applied for the MA AI Policy and Governance on Saturday 28 November 2026', mail['body'])

    def test_scholarship_in_another_currency_is_not_taken_off(self):
        project = built()['project']
        p = next(x for x in project['programmes'] if 'Strathlinn' in x['institution'])
        p['offer']['scholarship'] = {'amount': 3000, 'currency': 'GBP'}

        def strathlinn():
            return next(it for it in FC.analyse(project)['items'] if it['p']['id'] == p['id'])
        self.assertEqual(strathlinn()['arrival']['net'], {'amount': 24450, 'currency': 'GBP', 'mixed': False})
        p['offer']['scholarship'] = {'amount': 3000, 'currency': 'EUR'}
        self.assertIs(strathlinn()['arrival']['net']['mixed'], True)
        self.assertEqual(len(FC.compare_offers(FC.analyse(project))), 1)

    def test_tracker_rows_give_sent_dates_and_offer_details(self):
        r = FC.import_tracker('University,Programme,Status,Notes\nA Uni,MSc A,"Offer received 1 Dec, unconditional","scholarship of GBP 2,000; reply by 20 January"\n'
                              'B Uni,MSc B,Submitted 28/11,\n', ASOF, 'Europe/London')
        a, b = r['programmes']
        self.assertEqual(a['offer'], {'replyBy': '2027-01-20', 'received': '2026-12-01', 'conditions': ''})
        self.assertEqual([b['status'], b['submittedOn']], ['submitted', '2026-11-28'])
        self.assertEqual(FC.past_date('20/12', ASOF), '2025-12-20', 'a sent date cannot be in the future')
        self.assertEqual(FC.future_date('15/01', ASOF), '2027-01-15')


class PlanningTheCut(unittest.TestCase):
    """Loop 4: from a master statement to each programme's limit."""

    def test_master_statement_to_harbourlines_500_words(self):
        project = built()['project']
        h = next(p for p in project['programmes'] if 'Harbourline' in p['institution'])
        t = FC.tailor_plan(project['drafts'][0]['text'], h, project['programmes'])
        self.assertEqual([t['unit'], t['total'], t['target'], t['trimPct']], ['words', 784, 500, 0])
        self.assertLessEqual(t['after'], 500)
        self.assertEqual(t['rows'][3]['role'], 'rewrite', 'the why-Aldermoor paragraph answers why this programme but names Aldermoor')
        self.assertEqual(t['rows'][4]['role'], 'keep', 'the problems paragraph answers a Harbourline question')
        self.assertTrue(all(t['rows'][i]['role'] in ('cut', 'trim') for i in t['cuts']))
        self.assertEqual(FC.count_words(t['shortened']), t['after'])
        self.assertEqual(t['missing'], [])
        r = next(p for p in project['programmes'] if 'Rhinemark' in p['institution'])
        tr = FC.tailor_plan(project['drafts'][0]['text'], r, project['programmes'])
        self.assertEqual(tr['unit'], 'characters')
        self.assertLessEqual(tr['after'], 4000)
        self.assertEqual(FC.count_chars(tr['shortened'].strip(), True), tr['after'])
        self.assertEqual(FC.paragraphs_of('one\ntwo'), ['one', 'two'])
        self.assertEqual(FC.paragraphs_of('one\n\ntwo\nmore'), ['one', 'two\nmore'])

    def test_cuts_no_longer_needed_are_put_back(self):
        project = built()['project']
        h = next(p for p in project['programmes'] if 'Harbourline' in p['institution'])
        t = FC.tailor_plan(read_file('data', 'sample', 'drafts', 'harbourline-statement-of-purpose.txt'), h, project['programmes'])
        self.assertEqual([t['cuts'], t['after'], t['trimPct']], [[5], 486, 0], 'only paragraph 6 goes; the greedy pass had cut more than needed')
        self.assertEqual(FC.count_words(t['shortened']), 486)

    def test_topics_score_phrases_double(self):
        self.assertEqual(FC.topics_in_text('After graduating I hope to join a firm.'), ['career'], 'two phrases and two words')
        self.assertEqual(FC.topics_in_text('My career.'), [], 'one word is not enough')
        self.assertIn('\u2019s questions', FC.tailor_plan('A one.\n\nB two.\n\nC three.', {'id': 'x', 'topics': ['career'], 'documents': {}}, [])['rows'][1]['reason'])


class JavaScriptParity(unittest.TestCase):
    """The helpers that make Python behave like the browser's JavaScript."""

    def test_hash_is_fnv1a_over_utf16_units(self):
        self.assertEqual(FC.hash(''), '811c9dc5')
        self.assertEqual(FC.hash('a'), 'e40c292c')
        self.assertEqual(FC.hash('\U0001F393'), FC.hash('\ud83c\udf93'), 'an astral character hashes as its surrogate pair')

    def test_numbers_print_like_javascript(self):
        self.assertEqual([FC.jstr(7.0), FC.jstr(6.5), FC.jstr(1e-7), FC.jstr(1e21), FC.jstr(0.1 + 0.2)], ['7', '6.5', '1e-7', '1e+21', '0.30000000000000004'])
        self.assertEqual([FC.js_fixed(1.005, 2), FC.js_fixed(0.125, 2), FC.js_fixed(3.0, 1)], ['1.00', '0.13', '3.0'])
        self.assertEqual([FC.locale_num(1234567), FC.locale_num(1234.5678)], ['1,234,567', '1,234.568'])
        self.assertEqual([FC.js_round(2.5), FC.js_round(-2.5)], [3, -2])
        self.assertEqual([FC.parse_float('  1.5e3x'), FC.parse_int(' 12ab'), FC.num('')], [1500, 12, 0])

    def test_regex_translation_keeps_javascript_meaning(self):
        self.assertTrue(FC.test(FC.jre(r'\bcaf'), 'caf\u00e9'))
        self.assertFalse(FC.test(FC.jre(r'\d'), '\u0663'), 'Arabic-Indic digits are not \\d in JavaScript')
        self.assertTrue(FC.test(FC.jre(r'^a\sb$'), 'a\u00a0b'))
        self.assertFalse(FC.test(FC.jre(r'a$'), 'a\n'), "'$' does not match before a final newline")

    def test_money_and_email_headers(self):
        self.assertEqual([FC.fmt_money(80, 'EUR'), FC.fmt_money(80.5, 'GBP'), FC.fmt_money(150, 'CHF')], ['\u20ac80', '\u00a380.50', 'CHF 150'])
        self.assertEqual(FC.base64(FC.utf8_bytes('Nov\u00e1k')), b64.b64encode('Nov\u00e1k'.encode('utf-8')).decode('ascii'))
        eml = FC.to_eml({'name': 'Hana Nov\u00e1kov\u00e1', 'email': 'h@example.com'}, 'Reference request', 'Dear Hana,\nThanks')
        self.assertRegex(eml, r'^To: "=\?UTF-8\?B\?[A-Za-z0-9+/=]+\?=" <h@example.com>\r\n')
        self.assertTrue(eml.endswith('\r\n\r\nDear Hana,\r\nThanks\r\n'))

    def test_serialise_writes_integers_and_real_characters(self):
        text = FC.serialise({'programmes': [], 'x': 7.0, 'name': 'Gr\u00fc\u00df \U0001F393'}, now_ms=0)
        data = json.loads(text)
        self.assertEqual([data['savedAt'], data['project']['x']], ['1970-01-01T00:00:00.000Z', 7])
        self.assertIn('"x": 7,\n', text)
        self.assertIn('Gr\u00fc\u00df \U0001F393', text)


if __name__ == '__main__':
    unittest.main()
