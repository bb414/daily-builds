"""pencilled.layout: telling what kind of schedule a table is."""

import unittest

from pencilled import core, layout, session, sheets
from tests.py.support import TODAY, sample_bytes


def first_table(name):
    st = session.new_state(TODAY)
    src = session.sources_from_file(st, name.split('/')[-1], sample_bytes(name))[0]
    return src['tables'][0]


class LayoutTest(unittest.TestCase):
    def test_each_sample_is_recognised(self):
        want = {'rota-w-c-4-jan-2027.xlsx': 'grid-people', 'consulting-society-term-card.csv': 'list',
                'module-timetable.csv': 'list', 'awkward/rota-pasted-from-email.txt': 'grid-dates',
                'awkward/timetable-grid.ods': 'timetable', 'awkward/rota-no-dates.csv': 'grid-people',
                'awkward/fixtures-saved-web-page.html': 'list'}
        for name, layout_ in want.items():
            an = layout.analyse_table(first_table(name), {'ref': TODAY})
            self.assertEqual(an['layout'], layout_, name)
        an = layout.analyse_table(first_table('awkward/not-a-schedule.csv'), {'ref': TODAY})
        self.assertEqual(an['layout'], 'none')

    def test_the_key_to_the_codes(self):
        rows = [[sheets.text_cell('E = Early 07:00-15:00'), sheets.text_cell('L: Late, 14:00-22:00 (we close at 10)')],
                [sheets.text_cell('M'), sheets.text_cell('Middle'), sheets.text_cell('10-6')]]
        codes = layout.find_codes(rows)
        self.assertEqual({k: (v['start'], v['end'], v['label']) for k, v in codes.items()},
                         {'E': (420, 900, 'Early'), 'L': (840, 1320, 'Late'), 'M': (600, 1080, 'Middle')})

    def test_a_key_spread_over_cells_is_only_a_short_row(self):
        tc = sheets.text_cell
        # "E | 07:00-15:00" and "L | Late | 14:00-22:00" are keys; a row of shifts with the same look is not
        rows = [[tc('E'), tc('07:00-15:00')], [tc('L'), tc('Late'), tc('14:00-22:00')],
                [tc('QUIZ'), tc('19:00-21:00'), tc('Bar')], [tc('X'), tc('off'), tc('9-5')],
                [tc('Ann'), tc('E'), tc('9-5'), tc('9-5')]]
        codes = layout.find_codes(rows)
        self.assertEqual(sorted(codes), ['E', 'L'])
        self.assertEqual((codes['L']['label'], codes['L']['start']), ('Late', 840))

    def test_a_second_part_after_the_first_is_the_evening(self):
        times = lambda t: [(s['start'], s['end']) for s in layout.read_shift_cell(t, {})['shifts']]
        self.assertEqual(times('9-5 and 6-8'), [(540, 1020), (1080, 1200)])
        # written with minutes, am or pm, or a leading nought, the second part is as written
        self.assertEqual(times('9-5, 06:00-08:00'), [(540, 1020), (360, 480)])
        self.assertEqual(times('9-5, 6am-8am'), [(540, 1020), (360, 480)])
        # a part already in the afternoon is never moved on twelve hours
        self.assertEqual(times('10-14, 13-15'), [(600, 840), (780, 900)])

    def test_cells_with_en_dashes(self):
        self.assertEqual(layout.cell_looks(sheets.text_cell('9\u20135'), 'dmy'), 'range')
        self.assertEqual(layout.cell_looks(sheets.text_cell('1\u20135, 7\u201310'), 'dmy'), 'weeks')

    def test_shift_cells(self):
        codes = {'E': {'start': 420, 'end': 900, 'label': 'Early'}, 'L': {'start': 840, 'end': 1320, 'label': 'Late'}}
        self.assertEqual(layout.read_shift_cell('off', codes), {'status': 'off'})
        self.assertEqual(layout.read_shift_cell('A/L', codes), {'status': 'leave', 'leave': 'Holiday'})
        self.assertEqual([s['code'] for s in layout.read_shift_cell('E/L', codes)['shifts']], ['E', 'L'])
        split = layout.read_shift_cell('7-11, 5-10', codes)
        self.assertEqual([(s['start'], s['end']) for s in split['shifts']], [(420, 660), (1020, 1320)])
        noted = layout.read_shift_cell('9-5 Dover', codes)
        self.assertEqual((noted['shifts'][0]['end'], noted['note']), (1020, 'Dover'))
        self.assertEqual(layout.read_shift_cell('Z', codes)['code'], 'Z')
        self.assertEqual(layout.read_shift_cell('TBC', codes)['status'], 'unread')
        self.assertEqual(layout.read_shift_cell('', codes), {'status': 'blank'})

    def test_headings_and_cells(self):
        self.assertEqual(layout.role_for_heading('Date / Time'), 'datetime')
        self.assertEqual(layout.role_for_heading('KO'), 'start')
        self.assertEqual(layout.role_for_heading('Venue:'), 'location')
        self.assertEqual(layout.role_for_heading('Opposition'), 'opponent')
        self.assertIsNone(layout.role_for_heading('Price'))
        tc = sheets.text_cell
        self.assertEqual([layout.cell_looks(tc(s), 'dmy') for s in ('Sat 9 Jan', '9-5', '19:30', 'H', 'TBC', 'Mon', 'Lecture')],
                         ['date', 'range', 'time', 'homeaway', 'tbc', 'weekday', 'text'])

    def test_header_dates_and_settling(self):
        hdrs = [{'c': i + 1, 'h': layout.header_date(sheets.text_cell(t), 'dmy'), 'text': t} for i, t in enumerate(['Mon', 'Tue', 'Wed'])]
        out = layout.settle_header_dates(hdrs, {'weekStartDay': None, 'ref': TODAY, 'fallbackWeek': core.monday_of(TODAY + 7)})
        self.assertTrue(out['needWeek'])
        self.assertEqual([core.iso_date(c['day']) for c in out['cols']], ['2026-12-28', '2026-12-29', '2026-12-30'])
        self.assertIsNone(layout.header_date(sheets.text_cell('9-5'), 'dmy'))


if __name__ == '__main__':
    unittest.main()
