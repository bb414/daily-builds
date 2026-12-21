"""Several statements together: put in order per account, each closing balance
checked against the next opening, months with no statement shown as gaps,
payments on two overlapping statements kept once, and a person's edits
applied with every check run again."""

import unittest

from carried_forward.book import apply_edits, export_rows, make_book, period_choices

from .helpers import MAIN, read
from .test_check import opening, row, statement


def month(sid, name, m, start_balance, rows, period=None, key='00-00-00 12345678'):
    raw = [opening(0, 1, start_balance, month=m)] + rows
    for r in rows:
        r['date']['m'] = m
    last = '30' if m in (4, 6, 9, 11) else '31'
    return statement(raw, period=period or ('2026-%02d-01' % m, '2026-%02d-%s' % (m, last)), sid=sid, name=name,
                     key=key)


class ChainTest(unittest.TestCase):
    def test_closing_carries_to_next_opening(self):
        sep = month('aaaaaa', 'sep.pdf', 9, '100.00', [row(1, 5, 'SHOP', out='10.00', balance='90.00')])
        octo = month('bbbbbb', 'oct.pdf', 10, '90.00', [row(1, 5, 'WAGES', inn='5.00', balance='95.00')])
        book = make_book([octo, sep])
        a = book['accounts'][0]
        self.assertEqual([s['fileName'] for s in a['statements']], ['sep.pdf', 'oct.pdf'])
        link = a['chain'][0]
        self.assertEqual((link['ok'], link['diff'], link['gapDays']), (True, 0, 0))
        self.assertEqual(book['gaps'], [])
        self.assertEqual(book['counts'], {'statements': 2, 'rows': 2, 'ok': 2, 'bad': 0, 'fixed': 0, 'unchecked': 0,
                                          'dups': 0, 'statementsToLook': 0})

    def test_a_missing_month_and_a_balance_that_does_not_carry(self):
        sep = month('aaaaaa', 'sep.pdf', 9, '100.00', [row(1, 5, 'SHOP', out='10.00', balance='90.00')])
        nov = month('cccccc', 'nov.pdf', 11, '70.00', [row(1, 5, 'SHOP', out='10.00', balance='60.00')])
        book = make_book([sep, nov])
        link = book['accounts'][0]['chain'][0]
        self.assertEqual(link['gap'], {'start': '2026-10-01', 'end': '2026-10-31'})
        self.assertEqual(link['gapDays'], 31)
        self.assertEqual((link['ok'], link['diff']), (False, -2000))
        # the missing month is a gap; the balance that does not carry is a break
        self.assertEqual(len(book['gaps']), 1)
        self.assertEqual(book['gaps'][0]['account'], '00-00-00 12345678')
        self.assertEqual([b['diff'] for b in book['breaks']], [-2000])
        book = make_book([sep, month('dddddd', 'oct.pdf', 10, '80.00', [row(1, 5, 'SHOP', out='10.00',
                                                                             balance='70.00')])])
        self.assertEqual((book['gaps'], len(book['breaks'])), ([], 1))

    def test_overlapping_statements_keep_a_payment_once(self):
        first = month('aaaaaa', 'a.pdf', 9, '100.00', [row(1, 10, 'SHOP', out='10.00', balance='90.00'),
                                                       row(2, 20, 'CAFE', out='5.00', balance='85.00')],
                      period=('2026-09-01', '2026-09-20'))
        second = month('bbbbbb', 'b.pdf', 9, '90.00', [row(1, 20, 'CAFE', out='5.00', balance='85.00'),
                                                       row(2, 25, 'BAKER', out='3.00', balance='82.00')],
                       period=('2026-09-15', '2026-09-30'))
        second['rows'][0]['desc'] = 'cafe'
        book = make_book([first, second])
        a = book['accounts'][0]
        self.assertEqual([r['dup'] for r in a['rows']], [False, False, True, False])
        self.assertEqual(a['rows'][2]['dupOf'], 'a.pdf')
        self.assertEqual(a['chain'][0]['overlapDays'], 6)
        self.assertEqual(book['counts']['dups'], 1)
        rows = export_rows(book)
        self.assertEqual([r['desc'] for r in rows], ['SHOP', 'CAFE', 'BAKER'])
        self.assertEqual(len(export_rows(book, keep_duplicates=True)), 4)

    def test_accounts_kept_apart_and_problems_listed(self):
        a = month('aaaaaa', 'a.pdf', 9, '100.00', [row(1, 5, 'SHOP', out='10.00', balance='90.00')])
        b = month('bbbbbb', 'b.pdf', 9, '50.00', [row(1, 5, 'SHOP', out='1.00', balance='49.00'),
                                                  row(2, 6, 'SHOP', out='1.00', balance='48.00')], key='other')
        broken = {'id': 'dddddd', 'fileName': 'broken.pdf', 'problem': 'damaged', 'message': 'Damaged.',
                  'verdict': 'problem', 'notes': [], 'rows': []}
        book = make_book([a, b, broken])
        # accounts stay in the order their statements were given
        self.assertEqual([x['key'] for x in book['accounts']], ['00-00-00 12345678', 'other'])
        self.assertEqual([x['key'] for x in make_book([b, a])['accounts']], ['other', '00-00-00 12345678'])
        self.assertEqual(book['problems'], [broken])
        self.assertEqual(len(export_rows(book, ['other'])), 2)
        self.assertEqual(len(export_rows(book, None, '2026-09-06')), 1)


class EditTest(unittest.TestCase):
    def test_edits_are_applied_and_checked_again(self):
        st = month('aaaaaa', 'a.pdf', 9, '100.00', [row(1, 5, 'SHOP', out='10.00', balance='89.00'),
                                                    row(2, 6, 'CAFE', out='4.00', balance='85.00')])
        self.assertEqual(st['verdict'], 'mismatch')
        first = st['rows'][0]['id']
        fixed = apply_edits(st, {'rows': {first: {'value': -1100}}, 'added': []})
        self.assertEqual(fixed['verdict'], 'agrees')
        self.assertEqual(fixed['editCount'], 1)
        self.assertEqual(st['verdict'], 'mismatch')
        added = apply_edits(st, {'rows': {}, 'added': [{'id': 'new-1', 'statement': 'aaaaaa', 'after': None,
                                                        'date': '2026-09-05', 'desc': 'FEE', 'value': -100,
                                                        'balance': None}]})
        self.assertEqual(added['verdict'], 'agrees')
        self.assertEqual([r['desc'] for r in added['rows']], ['FEE', 'SHOP', 'CAFE'])
        self.assertTrue(added['rows'][0]['added'])
        gone = apply_edits(st, {'rows': {first: {'deleted': True}}, 'added': []})
        self.assertEqual(len(gone['rows']), 1)


class SampleBookTest(unittest.TestCase):
    def test_main_samples(self):
        book = make_book([read(p) for p in MAIN])
        self.assertEqual([a['key'] for a in book['accounts']], ['09-01-26 31415926', 'LARKSPUR card 7392'])
        self.assertEqual([l['ok'] for l in book['accounts'][0]['chain']], [True, True])
        self.assertEqual(book['counts']['rows'], 101)
        self.assertEqual([c['id'] for c in period_choices(book)], ['all', 'tax2026', 'cal2026'])
        rows = export_rows(book)
        self.assertEqual(rows[0]['account'], '09-01-26 31415926')
        dates = [r['date'] for r in rows if r['account'] == rows[0]['account']]
        self.assertEqual(dates, sorted(dates))


if __name__ == '__main__':
    unittest.main()
