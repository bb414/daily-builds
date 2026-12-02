"""Five ordinary pages, mirroring tests/plain-pages.test.js.

A UK page with home and international dates in one sentence, a US page with a fellowship
priority date, a Dutch table with EU/EEA and non-EU/EEA columns, an Australian page with two
intakes and an Irish page in Irish time. Hand-worked bindings (UTC) for a UK applicant and one
in India.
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

DIR = os.path.join(ROOT, 'tests', 'fixtures', 'plain-pages')


def read(*parts):
    with open(os.path.join(DIR, *parts), encoding='utf-8', newline='') as fh:
        return fh.read()


def iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')


def run(file, pf, fund):
    profile = json.loads(read(pf))
    profile['needFunding'] = fund
    project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [{'name': file, 'text': read('pages', file)}], 'profile': profile})['project']
    return FC.analyse(project)['items'][0]


WANT = {
    #                                                   UK+F                UK-F                IN+F                IN-F
    'thornbury-msc-environmental-policy.txt': ['2027-07-31T22:59', '2027-07-31T22:59', '2027-03-31T22:59', '2027-03-31T22:59'],
    'calloway-ms-environmental-engineering.html': ['2026-12-16T04:59', '2027-02-02T04:59', '2026-12-16T04:59', '2027-02-02T04:59'],
    'zuiderkwartier-msc-water-management.html': ['2027-02-01T22:59', '2027-03-01T22:59', '2027-02-01T22:59', '2027-03-01T22:59'],
    'brindabella-coast-master-environmental-science.txt': ['2027-05-31T13:59', '2027-05-31T13:59', '2027-05-31T13:59', '2027-05-31T13:59'],
    'kilbrannagh-ma-irish-literature.txt': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
}


class PlainPages(unittest.TestCase):
    def test_hand_worked_deadlines(self):
        for file, want in WANT.items():
            with self.subTest(file=file):
                got = [iso(run(file, pf, f)['bindingMs']) for pf, f in (('profile-uk.json', True), ('profile-uk.json', False), ('profile-india.json', True), ('profile-india.json', False))]
                self.assertEqual(got, want)

    def test_a_table_with_eu_eea_and_non_eu_eea_columns_gives_each_date_its_audience(self):
        p = run('zuiderkwartier-msc-water-management.html', 'profile-uk.json', False)['p']
        self.assertEqual(sorted(d['date'] + ':' + d['audience'] for d in p['dates'] if d['category'] == 'deadline'), ['2027-03-01:international', '2027-05-01:home'])

    def test_checks_that_would_send_someone_to_pay_for_a_test_or_trust_a_conversion_are_check_or_explained(self):
        uk = run('thornbury-msc-environmental-policy.txt', 'profile-uk.json', False)
        eng = next(c for c in uk['checks'] if c['key'] == 'english')
        self.assertEqual(eng['level'], 'meets', 'a home applicant with a UK degree is not told to book IELTS for a UK course')
        ie = run('kilbrannagh-ma-irish-literature.txt', 'profile-india.json', False)
        deg = next(c for c in ie['checks'] if c['key'] == 'degree')
        self.assertEqual(deg['level'], 'check', '68% in India is not simply a 2:1')
        self.assertIn('India', deg['text'])
        uk2 = run('thornbury-msc-environmental-policy.txt', 'profile-uk.json', True)
        self.assertNotIn('Later rounds', uk2['deadline']['reason'], 'the international date is not an earlier round for a home applicant')


if __name__ == '__main__':
    unittest.main()
