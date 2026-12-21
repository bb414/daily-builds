"""Rules checked on statements built by hand, each against the browser app's
model when node is installed: summary labels that carry a date and page
carries that are not the closing balance, where a disagreement is and what it
says, totals that do not add up, downloads that carry straight on from a
statement or are joined by hand, the order of accounts, breaks kept apart from
gaps, and payment IDs that come from the payment rather than the file."""

import json
import shutil
import subprocess
import unittest

from carried_forward.book import make_book
from carried_forward.check import mismatch_note, reconcile
from carried_forward.data import read_data
from carried_forward.export import payment_ids, verdict_words
from carried_forward.jsjson import stringify
from carried_forward.jscompat import units
from carried_forward.statement import read_summary

from .helpers import MAIN, ROOT, read
from .test_table import page

NODE = shutil.which('node')

SUMMARY_PAGE = [
    [60, [40, 'Opening'], [85, 'balance'], [125, 'on'], [140, '1'], [148, 'Sept'], [172, '2026'],
     [300, '2,418.36', True]],
    [72, [40, 'Closing'], [85, 'balance'], [125, 'on'], [140, '30'], [153, 'Sept'], [177, '2026'],
     [300, '5,264.37', True]],
    [100, [40, 'Date'], [100, 'Details'], [560, 'Balance', True]],
    [115, [100, 'Balance'], [140, 'carried'], [180, 'forward'], [560, '3,433.14', True]],
]


def fake_statement(rows, summary=None):
    """A statement as model.test.js builds one by hand."""
    all_rows = []
    for i, r in enumerate(rows):
        base = {'id': 'x-1-%d' % i, 'page': 1, 'line': i, 'date': '2026-01-0%d' % (i + 1), 'desc': 'R%d' % i,
                'type': '', 'check': {'status': 'unchecked'}, 'signSure': True}
        base.update(r)
        all_rows.append(base)
    return {'id': 'x', 'fileName': 'x.pdf', 'notes': [], 'account': {'kind': 'current'}, 'summary': summary or {},
            'period': None, 'allRows': all_rows, 'rows': [r for r in all_rows if not r.get('special')]}


STATEMENTS = [
    # the last of three rows is 5.00 out but the balance falls by 10.00
    ([{'special': 'open', 'balance': 10000, 'value': 0}, {'value': -2000, 'balance': 8000, 'desc': 'GROCER'},
      {'value': -500, 'balance': 7000, 'desc': 'BAKER'}], None),
    # no running balance, and a closing balance in the summary the rows do not reach
    ([{'value': -2000, 'balance': 8000}], {'closing': {'amount': {'pence': 9999, 'neg': False, 'mark': ''}}}),
    # three rows that together miss by 12.34, with a long description
    ([{'special': 'open', 'balance': 10000, 'value': 0},
      {'value': -100, 'balance': None, 'desc': 'CARD PAYMENT TO A SHOP WITH A LONG NAME'},
      {'value': -200, 'balance': None, 'desc': 'CAFE'}, {'value': -300, 'balance': 8166, 'desc': 'BUS'}], None),
]

JS_RULES = r"""
const CF = require('./tests/js/load-model.js').load();
const input = JSON.parse(process.argv[process.argv.length - 1]);
const lines = function (spec) {
  return { pages: [{ n: 1, width: 595, height: 842, kind: 'text', complete: true,
    lines: spec.map(function (l) {
      const y = l[0];
      const words = l.slice(1).map(function (s) {
        const w = s[1].length * 5;
        const x0 = s[2] ? s[0] - w : s[0];
        return { text: s[1], x0: x0, x1: x0 + w, y: y, size: 9 };
      });
      return { y: y, size: 9, words: words, text: words.map(function (w) { return w.text; }).join(' ') };
    }) }] };
};
const s = CF.readSummary(lines(input.summary), { start: '2026-09-01', end: '2026-09-30' }, 'uk');
const sts = input.statements.map(function (st) {
  st.rows = st.allRows.filter(function (r) { return !r.special; });
  CF.reconcile(st);
  return { verdict: st.verdict, words: CF.verdictWords(st), mismatches: st.checks.mismatches,
    rows: st.rows.map(function (r) { return r.check; }) };
});
process.stdout.write(JSON.stringify({
  opening: s.opening ? s.opening.amount.pence : null, closing: s.closing ? s.closing.amount.pence : null,
  statements: sts, ids: CF.paymentIds(input.payments)
}));
"""

PAYMENTS = [{'date': '2026-01-01', 'value': -320, 'desc': 'CAFE'}, {'date': '2026-01-01', 'value': -320, 'desc': 'cafe '},
            {'date': None, 'value': 100, 'desc': None}, {'date': '2026-01-02', 'value': 5, 'desc': 'Caf\u00e9 \u00df'}]


def py_rules():
    s = read_summary(page(SUMMARY_PAGE), {'start': '2026-09-01', 'end': '2026-09-30'}, 'uk')
    sts = []
    for rows, summary in STATEMENTS:
        st = fake_statement(rows, summary)
        reconcile(st)
        sts.append({'verdict': st['verdict'], 'words': verdict_words(st), 'mismatches': st['checks']['mismatches'],
                    'rows': [r['check'] for r in st['rows']]})
    return {'opening': s['opening']['amount']['pence'] if s.get('opening') else None,
            'closing': s['closing']['amount']['pence'] if s.get('closing') else None,
            'statements': sts, 'ids': payment_ids(PAYMENTS)}


def csv_download(text, name):
    return read_data(text.encode('utf-8'), units(name))


class RulesTest(unittest.TestCase):
    def test_summary_labels_with_dates_and_page_carries(self):
        got = py_rules()
        self.assertEqual((got['opening'], got['closing']), (241836, 526437))

    def test_where_a_disagreement_is(self):
        first, totals, three = py_rules()['statements']
        self.assertRegex(first['mismatches'][0]['text'], '^At 3 Jan 2026, BAKER: The balance is ')
        # the row keeps the note without the place, which the row itself shows
        self.assertTrue(first['rows'][1]['note'].startswith('The balance is '))
        self.assertRegex(three['mismatches'][0]['text'], '^At 4 Jan 2026, BUS: .* than these 3 rows explain')
        self.assertEqual(mismatch_note(-1234, []), 'The balance moves by 12.34 here with no payment printed to '
                                                   'explain it.')

    def test_totals_that_do_not_add_up(self):
        totals = py_rules()['statements'][1]
        self.assertEqual(totals['verdict'], 'mismatch')
        self.assertEqual(totals['words'], 'The rows do not add up to the statement\u2019s own totals')

    def test_payment_ids(self):
        ids = py_rules()['ids']
        self.assertNotEqual(ids[0], ids[1], 'two identical coffees on one day keep two IDs')
        self.assertEqual(ids[2], ids[2][:10])
        self.assertTrue(ids[3].endswith('20260102'))

    @unittest.skipIf(NODE is None, 'node is not installed, so the browser app model cannot be run to compare against')
    def test_same_as_the_browser_app(self):
        payload = stringify({'summary': SUMMARY_PAGE, 'payments': PAYMENTS,
                             'statements': [fake_statement(rows, summary) for rows, summary in STATEMENTS]})
        done = subprocess.run([NODE, '-e', JS_RULES, '--', payload], cwd=ROOT, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        self.assertEqual(json.loads(done.stdout.decode('utf-8')), json.loads(stringify(py_rules())))


class JoiningTest(unittest.TestCase):
    def test_download_that_carries_straight_on_joins_the_account(self):
        sep = read(MAIN[0])
        october = csv_download('Date,Description,Amount,Balance\n01/10/2026,PITCH RENT,-85.00,3435.64\n'
                               '02/10/2026,CASH,244.40,3680.04\n', 'october.csv')
        book = make_book([sep, october], {'rows': {}, 'added': []})
        self.assertEqual(len(book['accounts']), 1)
        self.assertIn('Joined to Kestrel & Vale 09-01-26 \u20265926: it opens at 3,520.64, the balance '
                      'kestrel-vale-2026-09.pdf closed at.', book['accounts'][0]['statements'][1]['notes'])
        self.assertEqual((book['breaks'], book['gaps']), ([], []))

    def test_download_that_does_not_carry_on_stays_apart_until_chosen(self):
        sep = read(MAIN[0])
        odd = csv_download('Date,Description,Amount,Balance\n01/10/2026,X,-1.00,99.00\n', 'odd.csv')
        apart = make_book([sep, odd], {'rows': {}, 'added': []})
        self.assertEqual(len(apart['accounts']), 2)
        st = apart['statements'][1]
        self.assertTrue(st['unjoined'])
        self.assertIn('so it is kept as an account of its own. If it belongs to one of them, choose that account on '
                      'sheet 2.', st['notes'][-1])
        odd = csv_download('Date,Description,Amount,Balance\n01/10/2026,X,-1.00,99.00\n', 'odd.csv')
        joined = make_book([sep, odd], {'rows': {}, 'added': [], 'joins': {odd['id']: sep['account']['key']}})
        self.assertEqual(len(joined['accounts']), 1)
        self.assertTrue(joined['statements'][1]['notes'][-1].endswith(': you chose it.'))
        # its balance does not carry on, which is a break, not a gap
        self.assertEqual((len(joined['breaks']), joined['gaps']), (1, []))

    def test_a_download_on_its_own_has_no_note_to_choose(self):
        odd = csv_download('Date,Description,Amount,Balance\n01/10/2026,X,-1.00,99.00\n', 'odd.csv')
        st = make_book([odd])['statements'][0]
        self.assertTrue(st['unjoined'])
        self.assertFalse(any('choose that account' in n for n in st['notes']))

    def test_accounts_keep_the_order_they_were_given(self):
        sts = [read(p) for p in MAIN]
        keys = [a['key'] for a in make_book(sts)['accounts']]
        self.assertEqual(keys, ['09-01-26 31415926', 'LARKSPUR card 7392'])
        keys = [a['key'] for a in make_book(sts[::-1])['accounts']]
        self.assertEqual(keys, ['LARKSPUR card 7392', '09-01-26 31415926'])


if __name__ == '__main__':
    unittest.main()
