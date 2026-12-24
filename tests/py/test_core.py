"""pencilled.core: day numbers, text, hashes."""

import unittest

from pencilled import core


class DayNumberTest(unittest.TestCase):
    def test_known_days(self):
        self.assertEqual(core.day_num(1970, 1, 1), 0)
        self.assertEqual(core.day_num(2027, 1, 4), 20822)
        self.assertEqual(core.iso_date(20822), '2027-01-04')
        self.assertEqual(core.weekday(20822), 0)  # a Monday

    def test_round_trip_over_four_centuries(self):
        for dn in range(-150000, 150000, 97):
            p = core.from_day_num(dn)
            self.assertEqual(core.day_num(p.y, p.m, p.d), dn)

    def test_calendar_helpers(self):
        self.assertTrue(core.is_leap(2028))
        self.assertFalse(core.is_leap(2100))
        self.assertEqual(core.days_in_month(2027, 2), 28)
        self.assertIsNone(core.days_in_month(2027, 13))
        self.assertFalse(core.valid_date(2027, 2, 29))
        self.assertEqual(core.iso_date(core.nth_weekday(2027, 3, 6, -1)), '2027-03-28')
        self.assertEqual(core.iso_date(core.monday_of(core.day_num(2027, 1, 10))), '2027-01-04')

    def test_formatting(self):
        d = core.day_num(2027, 1, 4)
        self.assertEqual(core.short_date(d), 'Mon 4 Jan')
        self.assertEqual(core.short_date(d, True), 'Mon 4 Jan 2027')
        self.assertEqual(core.long_date(d), 'Monday 4 January 2027')
        self.assertEqual(core.uk_date(d), '04/01/2027')
        self.assertEqual(core.us_date(d), '01/04/2027')
        self.assertEqual(core.hm(420), '07:00')
        self.assertEqual(core.hm12(0), '12:00 AM')
        self.assertEqual(core.hm12(810), '1:30 PM')
        self.assertEqual([core.hours_text(m) for m in (0, 60, 90, 125, 45, 1, 1439.6)],
                         ['0 hours', '1 hour', '1\u00bd hours', '2h 05m', '45 minutes', '1 minute', '24 hours'])
        self.assertEqual(core.plural(1, 'shift'), '1 shift')
        self.assertEqual(core.plural(2, 'person', 'people'), '2 people')
        ev = {'allDay': False, 'start': 1320, 'end': 360, 'day': 1, 'endDay': 2}
        self.assertEqual(core.time_range(ev), '22:00\u201306:00 (next day)')
        self.assertEqual(core.duration_minutes(ev), 480)


class TextTest(unittest.TestCase):
    def test_tidy_keeps_dashes(self):
        self.assertEqual(core.tidy('  Caf\u00e9 \u2013\u00a0quiz\u2009 '), 'Caf\u00e9 \u2013 quiz')
        self.assertEqual(core.clean('Caf\u00e9 \u2013 quiz'), 'Caf\u00e9 - quiz')

    def test_clean(self):
        self.assertEqual(core.clean('  a\u00a0b\u2009c \u2013 d\n\te  '), 'a b c - d e')
        self.assertEqual(core.clean(None), '')
        self.assertEqual(core.clean(7.5), '7.5')

    def test_hash_matches_the_javascript(self):
        # values printed by the JavaScript model
        self.assertEqual(core.hash_text(''), 'ztntfp0p76ayu')
        self.assertEqual(core.hash_text('hello'), 'm3bicr01xetxn')
        self.assertEqual(core.hash_text('Priya Shah|2027-01-04|0'), 'qn4eag0iwx121')
        self.assertEqual(core.hash_text('Caf\u00e9 \U0001F370'), '1t1qo3c6a3ki6')

    def test_slug(self):
        self.assertEqual(core.slug('  Mei-Lin  T\u00e1n & Co. (2nd XV) '), 'mei-lin-tan-co-2nd-xv')
        self.assertEqual(core.slug('!!!'), 'calendar')
        self.assertEqual(len(core.slug('x' * 100)), 60)
        self.assertEqual(core.slug('x' * 59 + ' y'), 'x' * 59)  # never ends in a hyphen

    def test_decode_text(self):
        self.assertEqual(core.decode_text(b'\xef\xbb\xbfhi'), {'text': 'hi', 'encoding': 'UTF-8 (with byte order mark)'})
        self.assertEqual(core.decode_text('h\u00e9'.encode('utf-16')), {'text': 'h\u00e9', 'encoding': 'UTF-16'})
        self.assertEqual(core.decode_text('Date,Event\n'.encode('utf-16-le'))['encoding'], 'UTF-16')
        self.assertEqual(core.decode_text(b'caf\xe9 \x96 \x80')['text'], 'caf\u00e9 \u2013 \u20ac')
        self.assertEqual(core.decode_text(b'caf\xc3\xa9')['encoding'], 'UTF-8')

    def test_lenient_utf8_like_the_javascript(self):
        self.assertEqual(core.utf8_decode(b'a\xffb'), 'a\ufffdb')
        self.assertEqual(core.utf8_decode(b'\xe0\x80\x80'), '\x00')  # an overlong form, read arithmetically

    def test_base64(self):
        data = bytes(range(256))
        self.assertEqual(core.base64_decode(core.base64_encode(data)), data)
        self.assertEqual(core.base64_decode('aGk=\n'), b'hi')

    def test_names(self):
        self.assertEqual(core.file_ext('Rota.XLSX'), 'xlsx')
        self.assertEqual(core.base_name('a/b\\c.csv'), 'c.csv')
        self.assertEqual(core.stem('dir/rota.final.csv'), 'rota.final')


if __name__ == '__main__':
    unittest.main()
