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
from carried_forward.export import export_name, payment_ids, safe_name, to_csv, verdict_words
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


NAMES = ['Banka L\u00edpov\u00e1 \u2013 \u00fa\u010det 12/3', '\u65e5\u672c\u9280\u884c', 'Caf\u00e9 & Co',
         'Cafe\u0301 decomposed', '\u0411\u0430\u043d\u043a \u2116 5', '\u00bd \u00b2 \u2163', 'A\ud800B', '',
         'x' * 90 + ' \u00e9', 'tab\there   (brackets) [x] {y}', 'emoji \ud83d\ude00 here']

EXPORT_ROWS = [
    {'id': 'a-1-1', 'date': '2026-11-03', 'type': 'DEB', 'desc': 'CARD PAYMENT TO TESCO STORES 2041',
     'descLines': ['CARD PAYMENT TO TESCO STORES 2041', 'ON 01 NOV'], 'value': -1250, 'balance': None,
     'accountLabel': 'card ending 7392', 'fileName': 'nov.pdf', 'page': 1, 'check': {'status': 'ok', 'how': 'totals'}},
    {'id': 'a-1-2', 'date': '2026-11-04', 'type': '', 'desc': 'Direct debit ', 'descLines': ['Direct debit '],
     'value': -500, 'balance': None, 'accountLabel': 'card ending 7392', 'fileName': 'nov.pdf', 'page': 1,
     'check': {'status': 'totals', 'how': 'totals'}},
    {'id': 'a-1-3', 'date': '2026-11-05', 'type': 'FPI', 'desc': 'Faster payment from J SMITH',
     'descLines': ['Faster payment from J SMITH'], 'value': 2000, 'balance': None, 'accountLabel': 'x',
     'fileName': 'nov.pdf', 'page': 1, 'check': {'status': 'ok'}},
]

JS_EXPORT_RULES = r"""
const CF = require('./tests/js/load-model.js').load();
const input = JSON.parse(process.argv[process.argv.length - 1]);
const book = function (issuer, label) {
  return { accounts: [{ key: 'k', issuer: issuer, label: label, rows: [{ date: '2026-11-03' }, { date: '2026-12-01' }] }] };
};
process.stdout.write(JSON.stringify({
  names: input.names.map(function (n) { return CF.safeName(n); }),
  csv: ['plain', 'xero', 'ynab'].map(function (p) { return CF.toCsv(input.rows, p, { bom: false }); }),
  files: [CF.exportName(book('Larkspur Card', 'card ending 7392'), null, null, null, 'ofx'),
    CF.exportName(book('LARKSPUR', 'card ending 7392'), null, null, null, 'ofx'),
    CF.exportName(book('Cardiff Savings', 'card ending 1'), null, null, null, 'csv')]
}));
"""


def py_export_rules():
    def book(issuer, label):
        return {'accounts': [{'key': 'k', 'issuer': issuer, 'label': label,
                              'rows': [{'date': '2026-11-03'}, {'date': '2026-12-01'}]}]}
    return {'names': [safe_name(n) for n in NAMES],
            'csv': [to_csv(EXPORT_ROWS, p, bom=False) for p in ('plain', 'xero', 'ynab')],
            'files': [export_name(book('Larkspur Card', 'card ending 7392'), None, None, None, 'ofx'),
                      export_name(book('LARKSPUR', 'card ending 7392'), None, None, None, 'ofx'),
                      export_name(book('Cardiff Savings', 'card ending 1'), None, None, None, 'csv')]}


class ExportRulesTest(unittest.TestCase):
    def test_file_names_keep_letters_of_any_language(self):
        names = py_export_rules()['names']
        self.assertEqual(names[0], 'banka-l\u00edpov\u00e1-\u00fa\u010det-12-3')
        self.assertEqual(names[1], '\u65e5\u672c\u9280\u884c')
        self.assertEqual(names[3], 'caf\u00e9-decomposed')
        self.assertEqual(names[7], 'statements')
        self.assertEqual(len(names[8]), 80)

    def test_card_said_once_in_a_file_name(self):
        files = py_export_rules()['files']
        self.assertEqual(files[0], 'larkspur-card-ending-7392-nov-2026-to-dec-2026.ofx')
        self.assertEqual(files[1], 'larkspur-card-ending-7392-nov-2026-to-dec-2026.ofx')
        # "Cardiff" is not the word card
        self.assertEqual(files[2], 'cardiff-savings-card-ending-1-nov-2026-to-dec-2026.csv')

    def test_payment_type_words_leave_the_payee(self):
        plain, xero, ynab = py_export_rules()['csv']
        self.assertIn('-12.50,TO TESCO STORES 2041,CARD PAYMENT ON 01 NOV,DEB', xero)
        # nothing is left of a payee that is only the type words, so it stays
        self.assertIn(',"Direct debit ",,', xero)
        self.assertIn(',J SMITH,Faster payment from,,20.00', ynab)
        self.assertIn(',agrees with statement totals', plain)
        self.assertIn(',statement totals differ', plain)

    @unittest.skipIf(NODE is None, 'node is not installed, so the browser app model cannot be run to compare against')
    def test_same_as_the_browser_app(self):
        payload = stringify({'names': NAMES, 'rows': EXPORT_ROWS})
        done = subprocess.run([NODE, '-e', JS_EXPORT_RULES, '--', payload], cwd=ROOT, capture_output=True,
                              timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        self.assertEqual(json.loads(done.stdout.decode('utf-8')), json.loads(stringify(py_export_rules())))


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


OCTOBER = 'Date,Description,Amount,Balance\n01/10/2026,PITCH RENT,-85.00,3435.64\n31/10/2026,FEE,-6.50,3429.14\n'
NOVEMBER = 'Date;Description;Amount;Balance\n02.11.2026;CAF\u00c9 ROS\u00c9;-3,20;3425,94\n'

JS_BOOK_RULES = r"""
const fs = require('fs');
const CF = require('./tests/js/load-model.js').load();
const input = JSON.parse(process.argv[process.argv.length - 1]);
const read = function (f) { return CF.readStatement(new Uint8Array(fs.readFileSync(f)), f.split('/').pop(), {}); };
const sep = read(input.sep);
const dl = function (text, name) { return CF.readData(CF.utf8Encode(text), name); };
// given out of order, as a folder might list them
const book = CF.makeBook([dl(input.nov, 'nov.csv'), sep, dl(input.oct, 'oct.csv')], { rows: {}, added: [] });
const card = read(input.card);
const missing = card.rows.find(function (r) { return r.value < 0; });
const b2 = CF.makeBook([card], { rows: { [missing.id]: { deleted: true } }, added: [] });
const st = b2.statements[0];
process.stdout.write(JSON.stringify({
  accounts: book.accounts.map(function (a) { return [a.key, a.statements.map(function (s) { return s.fileName; })]; }),
  chain: book.accounts[0].chain.map(function (l) { return [l.ok === undefined ? null : l.ok, !!l.quiet, l.gapDays]; }),
  gaps: book.gaps.length, notes: book.statements.map(function (s) { return s.notes; }),
  card: [st.verdict, st.checks.bad, st.checks.mismatches, st.rows.map(function (r) { return r.check; }),
    CF.verdictWords(st), b2.counts]
}));
"""


def py_book_rules():
    sep = read(MAIN[0])
    book = make_book([csv_download(NOVEMBER, 'nov.csv'), sep, csv_download(OCTOBER, 'oct.csv')],
                     {'rows': {}, 'added': []})
    card = read(MAIN[3])
    missing = next(r for r in card['rows'] if r['value'] < 0)
    b2 = make_book([card], {'rows': {missing['id']: {'deleted': True}}, 'added': []})
    st = b2['statements'][0]
    return {'accounts': [[a['key'], [s['fileName'] for s in a['statements']]] for a in book['accounts']],
            'chain': [[link.get('ok'), bool(link.get('quiet')), link.get('gapDays')]
                      for link in book['accounts'][0]['chain']],
            'gaps': len(book['gaps']), 'notes': [s['notes'] for s in book['statements']],
            'card': [st['verdict'], st['checks']['bad'], st['checks']['mismatches'], [r['check'] for r in st['rows']],
                     verdict_words(st), b2['counts']]}


class BookRulesTest(unittest.TestCase):
    def test_downloads_join_one_after_another(self):
        got = py_book_rules()
        self.assertEqual(got['accounts'], [['09-01-26 31415926', ['kestrel-vale-2026-09.pdf', 'oct.csv', 'nov.csv']]])
        self.assertTrue(got['notes'][0][-1].endswith('it opens at 3,429.14, the balance oct.csv closed at.'))

    def test_a_gap_the_balance_carries_across_is_quiet(self):
        got = py_book_rules()
        self.assertEqual(got['chain'][1], [True, True, 1])
        self.assertEqual(got['gaps'], 0)

    def test_card_shortfall_blames_no_row(self):
        verdict, bad, mismatches, checks, words, counts = py_book_rules()['card']
        self.assertEqual((verdict, bad), ('mismatch', 0))
        self.assertEqual(mismatches[0]['rows'], [])
        self.assertRegex(mismatches[0]['text'], '^The new balance owes [0-9.,]+ more than these payments explain: a '
                                                'purchase of [0-9.,]+ may be missing from the list, or one misread.$')
        self.assertTrue(all(c == {'status': 'totals', 'how': 'totals'} for c in checks))
        self.assertEqual(counts['statementsToLook'], 1)

    def test_card_that_adds_up_is_checked_by_its_totals(self):
        card = read(MAIN[3])
        self.assertEqual(card['verdict'], 'agrees')
        self.assertTrue(all(r['check'] == {'status': 'ok', 'against': r['check']['against'], 'how': 'totals'}
                            for r in card['rows']))
        self.assertEqual(card['checks']['ok'], len(card['rows']))

    @unittest.skipIf(NODE is None, 'node is not installed, so the browser app model cannot be run to compare against')
    def test_same_as_the_browser_app(self):
        payload = stringify({'sep': MAIN[0], 'card': MAIN[3], 'oct': OCTOBER, 'nov': NOVEMBER})
        done = subprocess.run([NODE, '-e', JS_BOOK_RULES, '--', payload], cwd=ROOT, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        self.assertEqual(json.loads(done.stdout.decode('utf-8')), json.loads(stringify(py_book_rules())))


if __name__ == '__main__':
    unittest.main()
