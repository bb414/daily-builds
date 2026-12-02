"""Pages written to trip the newer rules into a late answer, mirroring tests/over-eager.test.js.

Lists without bullets that are not PDF text, interview and offer windows, a fee-status table, a
modules table, "every second Tuesday", a scholarship named on a round's line, a Norwegian page,
"advise all applicants", late applications that will not be considered. Each line is a
hand-worked binding deadline (UTC) for a UK applicant and an applicant in India, with and
without funding.
"""

import datetime
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)

from final_call import model as FC  # noqa: E402

DIR = os.path.join(ROOT, 'tests', 'fixtures', 'over-eager')
ASOF = {'y': 2026, 'm': 12, 'd': 2}


def read(f, base=DIR):
    with open(os.path.join(base, f), encoding='utf-8', newline='') as fh:
        return fh.read()


def iso(ms):
    return None if ms is None else datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')


def binds(file):
    page = {'name': os.path.basename(file), 'text': read(file)}
    out = []
    for pf, fund in (('profile-uk.json', True), ('profile-uk.json', False), ('profile-india.json', True), ('profile-india.json', False)):
        profile = json.loads(read(pf))
        profile['needFunding'] = fund
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [page], 'profile': profile})['project']
        out.append(iso(FC.analyse(project)['items'][0]['bindingMs']))
    return out


WANT = {
    #                                                    UK+F                UK-F                IN+F                IN-F
    'pages/amberley-cross-ma-heritage-management.txt': ['2027-01-15T17:00', '2027-07-31T16:00', '2027-01-15T17:00', '2027-03-31T16:00'],
    'pages/glenmoray-msc-coastal-engineering.txt': ['2027-01-08T12:00', '2027-06-30T11:00', '2027-01-08T12:00', '2027-02-26T12:00'],
    'pages/kestrel-ford-msc-marine-robotics.html': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
    'pages/larchmont-mph-public-health.txt': ['2027-03-16T03:59', '2027-03-16T03:59', '2027-03-16T03:59', '2027-03-16T03:59'],
    'pages/penhallow-msc-ocean-engineering.html': ['2027-07-31T22:59', '2027-07-31T22:59', '2027-03-31T22:59', '2027-03-31T22:59'],
    'pages/saint-vale-msc-data-science.md': ['2027-01-15T12:00', '2027-03-31T11:00', '2027-01-15T12:00', '2027-03-31T11:00'],
    'pages/tanjong-merah-msc-urban-mobility.html': ['2027-01-15T09:00', '2027-03-31T15:59', '2027-01-15T09:00', '2027-03-31T15:59'],
    'pages/tromsdal-msc-arctic-shipping.txt': ['2027-01-15T22:59', '2027-01-15T22:59', '2027-01-15T22:59', '2027-01-15T22:59'],
    'variants/kestrel-ford-interviews-only.txt': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
    'variants/penhallow-with-modules-table.html': ['2027-06-30T22:59', '2027-06-30T22:59', '2027-06-30T22:59', '2027-06-30T22:59'],
    'variants/riverholme-closing-date-late.txt': ['2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00'],
    'variants/riverholme-late-not-considered.txt': ['2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00'],
    'variants/saint-vale-start-wording.md': ['2027-01-15T12:00', '2027-03-31T11:00', '2027-01-15T12:00', '2027-03-31T11:00'],
    'variants/westmere-msc-hydrology.txt': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
}


def r(f, zone='Asia/Kolkata'):
    return FC.read_programme({'name': os.path.basename(f), 'text': read(f)}, ASOF, {'userZone': zone} if zone else {})


class OverEager(unittest.TestCase):
    def test_hand_worked_deadlines(self):
        for file, want in WANT.items():
            with self.subTest(file=file):
                self.assertEqual(binds(file), want)

    def test_the_rules_that_were_too_eager_stay_in_their_lane(self):
        glen = FC.clean_text(read('pages/glenmoray-msc-coastal-engineering.txt'))
        self.assertGreater(len(glen.split('\n')), 10, 'a list without bullets is not joined up like PDF text')
        kes = r('pages/kestrel-ford-msc-marine-robotics.html')
        self.assertTrue(all(d['category'] == 'interview' for d in kes['dates'] if re.match(r'2027-03-0[37]', d['date'])))
        self.assertTrue(all(d['category'] == 'decision' for d in kes['dates'] if re.match(r'2027-04-(01|30)', d['date'])))
        pen = r('pages/penhallow-msc-ocean-engineering.html')
        self.assertEqual(pen['title'], 'MSc Ocean Engineering')
        self.assertNotIn('otherProgrammes', pen, 'one programme by fee status is not two programmes')
        mods = r('variants/penhallow-with-modules-table.html')
        self.assertEqual(mods['title'], 'MSc Ocean Engineering')
        self.assertFalse(any(d['include'] and d['date'] == '2028-05-14' for d in mods['dates']), 'an assessment date is not an application date')
        self.assertEqual(FC.find_dates('sessions run every second Tuesday in March 2027'), [])
        tan = r('pages/tanjong-merah-msc-urban-mobility.html')
        self.assertEqual(tan['zone'], 'Asia/Singapore')
        self.assertFalse(any(d['include'] and d['date'] == '2026-12-09' for d in tan['dates']), 'an information session is not a deadline')
        self.assertEqual(r('pages/tromsdal-msc-arctic-shipping.txt')['country'], 'Norway')
        sv = r('pages/saint-vale-msc-data-science.md')
        self.assertFalse(any('More than one intake' in w for w in sv['warnings']), 'Autumn 2027 entry and September 2027 entry are one intake')
        self.assertEqual(next(d for d in sv['dates'] if d['date'] == '2027-01-15')['audience'], 'all', '"open to all applicants" is not international-only')

    def test_their_time_is_the_binding_dates_own_zone_and_a_leftover_saint_vale_is_still_caught(self):
        fourth = os.path.join(ROOT, 'tests', 'fixtures', 'fourth-applicant')
        page = {'name': 'w.html', 'text': read(os.path.join('pages', 'weserbergland-msc-renewable-energy.html'), base=fourth)}
        profile = json.loads(read('profile-india.json', base=fourth))
        project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [page], 'profile': profile})['project']
        a = FC.analyse(project)
        self.assertEqual(a['items'][0]['bindingZone'], 'AoE')
        self.assertIn('23:59 AoE', FC.tracker_csv(project, a))
        progs = [r(f, None) for f in ('pages/saint-vale-msc-data-science.md', 'pages/glenmoray-msc-coastal-engineering.txt')]
        glen = next(p for p in progs if 'Glenmoray' in p['institution'])
        c = FC.check_draft(read('drafts/glenmoray-personal-statement.txt'), glen, progs)
        self.assertEqual([l['name'] for l in c['leftovers']], ['Saint Vale'])


if __name__ == '__main__':
    unittest.main()
