"""pencilled.zones: offsets as Intl reports them, and the fallback rules."""

import contextlib
import io
import unittest

from pencilled import checks, core, output, zones
from tests.py.support import build_samples

MS_DAY = 86400000


class ZoneNamesTest(unittest.TestCase):
    def test_names_as_intl_accepts_them(self):
        for name in ('Europe/London', 'europe/london', 'UTC', 'GMT', 'Etc/GMT+5', '+01:00', '-0500', '+01', '\u221201:00'):
            self.assertTrue(zones.zone_ok(name), name)
        for name in ('', None, 'Factory', 'localtime', 'GMT Standard Time', '+1', '+24:00', 'Nowhere/Atlantis'):
            self.assertFalse(zones.zone_ok(name), name)

    def test_offsets(self):
        summer = core.day_num(2027, 7, 1) * MS_DAY
        self.assertEqual(zones.offset_at(summer, 'Europe/London'), 60)
        self.assertEqual(zones.offset_at(summer, 'Asia/Kathmandu'), 345)
        self.assertEqual(zones.offset_at(summer, '-0800'), -480)
        self.assertEqual(zones.offset_at(summer, 'Nowhere/Atlantis'), 0)  # an unknown zone reads as UTC

    def test_wall_clock_round_trips_and_gaps(self):
        spring = core.day_num(2027, 3, 28)
        self.assertEqual(zones.wall_status(spring, 90, 'Europe/London'), 'missing')
        self.assertEqual(zones.wall_status(core.day_num(2027, 10, 31), 90, 'Europe/London'), 'twice')
        self.assertEqual(zones.wall_status(spring, 180, 'Europe/London'), 'ok')
        ms = zones.wall_to_utc(spring, 180, 'Europe/London')
        self.assertEqual(zones.utc_to_wall(ms, 'Europe/London'), {'day': spring, 'min': 180})
        autumn = core.day_num(2027, 10, 31)
        # 01:30 happens twice: the first one, still in summer time, is 00:30 UTC
        self.assertEqual(zones.wall_to_utc(autumn, 90, 'Europe/London'), autumn * MS_DAY + 30 * 60000)

    def test_proper_names(self):
        self.assertEqual(zones.proper_name('europe/london'), 'Europe/London')
        self.assertEqual(zones.proper_name('GB'), 'GB')
        self.assertEqual(zones.proper_name('gb'), 'gb')
        self.assertEqual(zones.proper_name('+0100'), '+0100')


class FallbackTest(unittest.TestCase):
    """Without any time-zone data the EU rules and UTC still work, with one warning."""

    def setUp(self):
        zones._reset_for_tests(tzdata=False)
        checks._clock_changes.cache_clear()

    def tearDown(self):
        zones._reset_for_tests(None)
        checks._clock_changes.cache_clear()

    def test_warning_once_and_same_answers(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(zones.zone_ok('Europe/London'))
            self.assertTrue(zones.zone_ok('Europe/Paris'))
            self.assertTrue(zones.zone_ok('UTC'))
            self.assertFalse(zones.zone_ok('America/New_York'))
        self.assertEqual(err.getvalue().count('\n'), 1)
        self.assertIn('no time-zone data', err.getvalue())
        cc = [(core.iso_date(c['day']), c['atMin'], c['delta']) for c in checks.clock_changes(2027, 'Europe/London')]
        self.assertEqual(cc, [('2027-03-28', 60, 60), ('2027-10-31', 120, -60)])
        self.assertEqual([c['atMin'] for c in checks.clock_changes(2027, 'Europe/Berlin')], [120, 180])
        self.assertEqual(zones.offset_at(core.day_num(2027, 7, 1) * MS_DAY, 'Europe/Helsinki'), 180)

    def test_files_are_the_same_as_with_the_data(self):
        with contextlib.redirect_stderr(io.StringIO()):
            _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
            without = output.to_ics(b['events'], {'name': 'All'})
        zones._reset_for_tests(None)
        checks._clock_changes.cache_clear()
        _, b = build_samples('rota-w-c-4-jan-2027.xlsx')
        self.assertEqual(without, output.to_ics(b['events'], {'name': 'All'}))


if __name__ == '__main__':
    unittest.main()
