"""Tables built by hand, line by line, as tests/js/model.test.js builds them:
a payment whose details begin like a balance line, a card's previous balance
printed in the amount column, and long details that run on into a money
column. When node is installed the browser app's model reads the same pages
and must give the same rows."""

import json
import shutil
import subprocess
import unittest

from carried_forward.jscompat import units
from carried_forward.statement import read_table
from carried_forward.text import Line, Word

from .helpers import ROOT

NODE = shutil.which('node')

# each line is [y, [x0, text], [x0, text, True for right-aligned], ...]; words
# are 5 points a letter wide at size 9
CURRENT = [
    [100, [40, 'Date'], [100, 'Details'], [400, 'Paid', True], [404, 'out'], [480, 'Paid', True], [484, 'in'],
     [560, 'Balance', True]],
    [115, [40, '01'], [52, 'Sep'], [100, 'Balance'], [140, 'brought'], [180, 'forward'], [560, '100.00', True]],
    [130, [40, '02'], [52, 'Sep'], [100, 'BROUGHT'], [140, 'FORWARD'], [185, 'FROM'], [210, 'SAVINGS'],
     [500, '50.00', True], [560, '150.00', True]],
    [145, [40, '03'], [52, 'Sep'], [100, 'COUNCIL'], [140, 'TAX'], [160, 'WEXCOMBE'], [205, 'DISTRICT'],
     [250, 'REFERENCE'], [300, 'ONE'], [320, 'TWO'], [340, 'THREE'], [365, 'FOUR'], [440, '20.00', True],
     [560, '130.00', True]],
    [160, [40, '04'], [52, 'Sep'], [100, 'CLOSING'], [150, 'BALANCE'], [560, '130.00', True]],
]
CARD = [
    [100, [40, 'Date'], [100, 'Description'], [560, 'Amount', True]],
    [115, [40, '18/10/26'], [100, 'PREVIOUS'], [150, 'BALANCE'], [560, '412.60', True]],
    [130, [40, '20/10/26'], [100, 'BAKERS'], [560, '85.73', True]],
    [145, [40, '21/10/26'], [100, 'OPENING'], [150, 'BALANCE'], [195, 'TRANSFER'], [560, '10.00', True]],
]
# a suffix mark and a lone pound sign beside the figures stay out of the details
MARKS = [
    [100, [40, 'Date'], [100, 'Details'], [480, 'Amount', True], [560, 'Balance', True]],
    [115, [40, '01/09/26'], [100, 'OPENING'], [150, 'BALANCE'], [560, '50.00', True]],
    [130, [40, '02/09/26'], [100, 'SHOP'], [446, '\u00a3'], [480, '12.00', True], [560, '38.00', True],
     [565, 'CR']],
    [145, [40, '03/09/26'], [100, 'GARDEN'], [150, 'CENTRE'], [200, 'WEXCOMBE'], [250, 'LONG'], [280, 'REFERENCE'],
     [340, 'NUMBER'], [380, 'X1'], [400, 'X2'], [420, 'X3'], [480, '3.00', True], [560, '35.00', True]],
]

FIELDS = ('special', 'desc', 'type', 'date', 'out', 'in', 'amount', 'balance')

JS_TABLE = r"""
const CF = require('./tests/js/load-model.js').load();
const pages = JSON.parse(process.argv[process.argv.length - 1]);
const FIELDS = ['special', 'desc', 'type', 'date', 'out', 'in', 'amount', 'balance'];
const out = pages.map(function (lines) {
  const doc = { pages: [{ n: 1, width: 595, height: 842, kind: 'text', complete: true,
    lines: lines.map(function (l) {
      const y = l[0];
      const words = l.slice(1).map(function (s) {
        const w = s[1].length * 5;
        const x0 = s[2] ? s[0] - w : s[0];
        return { text: s[1], x0: x0, x1: x0 + w, y: y, size: 9 };
      });
      return { y: y, size: 9, words: words, text: words.map(function (w) { return w.text; }).join(' ') };
    }) }] };
  return CF.readTable(doc, {}).rows.map(function (r) {
    const o = {};
    for (const k of FIELDS) o[k] = r[k] === undefined ? null : r[k];
    return o;
  });
});
process.stdout.write(JSON.stringify(out));
"""


def page(lines):
    out = []
    for y, *specs in lines:
        words = []
        for spec in specs:
            x0, t = spec[0], spec[1]
            w = len(t) * 5
            if len(spec) > 2 and spec[2]:
                words.append(Word(units(t), x0 - w, x0, y, 9, False, False))
            else:
                words.append(Word(units(t), x0, x0 + w, y, 9, False, False))
        out.append(Line(y, 9, words, ' '.join(w.text for w in words)))
    return {'pages': [{'n': 1, 'width': 595, 'height': 842, 'kind': 'text', 'complete': True, 'lines': out}]}


def rows_of(lines):
    return [{k: r.get(k) for k in FIELDS} for r in read_table(page(lines))['rows']]


class BalanceLineTest(unittest.TestCase):
    def test_payment_that_begins_like_a_balance_line(self):
        rows = rows_of(CURRENT)
        self.assertEqual([r['special'] for r in rows], ['open', None, None, 'close'])
        self.assertEqual(rows[1]['desc'], ['BROUGHT FORWARD FROM SAVINGS'])
        self.assertEqual(rows[1]['in']['pence'], 5000)

    def test_long_details_run_into_the_paid_out_column(self):
        rows = rows_of(CURRENT)
        self.assertEqual(rows[2]['desc'], ['COUNCIL TAX WEXCOMBE DISTRICT REFERENCE ONE TWO THREE FOUR'])
        self.assertEqual(rows[2]['out']['pence'], 2000)

    def test_card_previous_balance_in_the_amount_column(self):
        rows = rows_of(CARD)
        self.assertEqual([r['special'] for r in rows], ['open', None, None])
        # only an exact balance phrase is a balance line when money moved
        self.assertEqual(rows[2]['desc'], ['OPENING BALANCE TRANSFER'])

    def test_marks_and_currency_signs_stay_out_of_the_details(self):
        rows = rows_of(MARKS)
        self.assertEqual(rows[1]['desc'], ['SHOP'])
        self.assertEqual(rows[2]['desc'], ['GARDEN CENTRE WEXCOMBE LONG REFERENCE NUMBER X1 X2 X3'])

    @unittest.skipIf(NODE is None, 'node is not installed, so the browser app model cannot be run to compare against')
    def test_same_rows_as_the_browser_app(self):
        pages = [CURRENT, CARD, MARKS]
        done = subprocess.run([NODE, '-e', JS_TABLE, '--', json.dumps(pages)], cwd=ROOT, capture_output=True,
                              timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        want = json.loads(done.stdout.decode('utf-8'))
        got = json.loads(json.dumps([rows_of(p) for p in pages]))
        self.assertEqual(want, got)


if __name__ == '__main__':
    unittest.main()
