"""The companion must read every sample exactly as the browser app does: the
same rows, dates, pence, balances, checks, verdicts, notes and exports. This
runs the app's own model (node tests/js/dump.js for PDFs, and a small script
here for bank downloads, which dump.js does not read) and compares its JSON
with the companion's, character for character."""

import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from carried_forward.book import export_rows, ledger_for, make_book
from carried_forward.data import read_data
from carried_forward.dump import dump, dump_statement
from carried_forward.bytesutil import unzip, utf8_encode
from carried_forward.export import to_csv, to_ofx, to_xlsx, verdict_words
from carried_forward.jscompat import units
from carried_forward.jsjson import stringify

from .datafiles import write_all
from .helpers import AWKWARD, MAIN, ODD, ROOT, YEAR, read

NODE = shutil.which('node')
DOWNLOADS = sorted(os.path.join(AWKWARD, n) for n in os.listdir(AWKWARD)
                   if re.search(r'\.(csv|tsv|ofx|qfx|qif)$', n, re.I))

# Reads bank downloads (and, for --book, PDFs and downloads together) with the
# browser app's model, printing them in dump.js's statement shape plus the
# parts a download adds.
JS_DOWNLOADS = r"""
const fs = require('fs'), path = require('path');
const { load } = require(path.join(process.cwd(), 'tests', 'js', 'load-model.js'));
const CF = load();
const src = fs.readFileSync(path.join(process.cwd(), 'tests', 'js', 'dump.js'), 'utf8');
const a = src.indexOf('function dumpStatement'), b = src.indexOf('function main');
if (a < 0 || b < a) throw new Error('dumpStatement not found in tests/js/dump.js');
const dumpStatement = eval('(' + src.slice(a, b) + ')');
const args = process.argv.slice(1).filter(a => a !== '--');
const book = args[0] === '--book';
const files = book ? args.slice(1) : args;
const isData = (n) => /\.(csv|tsv|ofx|qfx|qif)$/i.test(n);
const sts = files.map((f) => {
  const bytes = new Uint8Array(fs.readFileSync(f)), n = path.basename(f);
  const m = /password is (\w+)/.exec(n);
  return isData(n) ? CF.readData(bytes, n) : CF.readStatement(bytes, n, { password: m ? m[1] : '' });
});
let out;
if (!book) {
  out = sts.map((st) => Object.assign(dumpStatement(st), { source: st.source || null, currency: st.currency || null,
    descLines: (st.rows || []).map((r) => r.descLines), endBalance: st.endBalance === undefined ? null : st.endBalance }));
} else {
  const bk = CF.makeBook(sts, { rows: {}, added: [] });
  const rows = CF.exportRows(bk, {});
  const orNull = (v) => (v === undefined ? null : v);
  out = { counts: bk.counts, accounts: bk.accounts.map((ac) => ({ key: ac.key, issuer: ac.issuer || null,
    label: ac.label || null, kind: ac.kind || null, files: ac.statements.map((s) => s.fileName),
    notes: ac.statements.map((s) => s.notes), verdicts: ac.statements.map(CF.verdictWords),
    chain: ac.chain.map((l) => [orNull(l.ok), l.gap || null, orNull(l.diff), !!l.atEndOfEarlier, l.overlapDays || null,
      orNull(l.closing), orNull(l.opening)]),
    dups: ac.rows.filter((r) => r.dup).map((r) => [r.id, r.dupOf]) })),
    rows: rows.length, csv: CF.toCsv(rows, 'plain'),
    ofx: bk.accounts.map((ac) => CF.toOfx(rows.filter((r) => r.account === ac.key), ac.statements[0].account,
      '2026-12-21')),
    ledger: bk.accounts.map((ac) => [CF.ledgerFor(ac, null), CF.ledgerFor(ac, '2026-11-30'),
      CF.toOfx(rows.filter((r) => r.account === ac.key), ac.statements[0].account, '2026-12-21',
        CF.ledgerFor(ac, null))]) };
}
process.stdout.write(JSON.stringify(out, null, 1) + '\n');
"""


def run_node(args):
    done = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=300)
    if done.returncode != 0:
        raise AssertionError('node failed: ' + done.stderr.decode('utf-8', 'replace'))
    return done.stdout.decode('utf-8')


def js_dump(files, book=False):
    return run_node([NODE, os.path.join('tests', 'js', 'dump.js')] + (['--book'] if book else []) + files)


def py_dump(files, book=False):
    return dump([read(f) for f in files], book)


# Exports of rows with awkward text: lone surrogates, characters XML does not
# allow, formula starts, non-ASCII details; and the wording for one row. The
# rows arrive as JSON with lone surrogates escaped, which JSON.parse keeps.
JS_AWKWARD = r"""
const CF = require('./tests/js/load-model.js').load();
const rows = JSON.parse(process.argv[process.argv.length - 1]);
const one = { rows: [rows[0]], verdict: 'agrees', checks: { fixed: 0, bad: 0 }, problem: null };
const zip = CF.unzip(CF.toXlsx(rows, null)).map(function (e) { return [e.name, Array.from(e.data || [])]; });
process.stdout.write(JSON.stringify({
  ofx: [CF.toOfx(rows, { kind: 'current' }, '2026-12-21'), CF.toOfx([rows[0]], { kind: 'card' }, '2026-12-21')],
  csv: ['plain', 'signed', 'xero', 'ynab'].map(function (p) { return CF.toCsv(rows, p, { bom: false }); }),
  words: [CF.verdictWords(one), CF.verdictWords(Object.assign({}, one, { verdict: 'unchecked' })),
    CF.verdictWords(Object.assign({}, one, { verdict: 'fixed', checks: { fixed: 1 } }))],
  xlsx: zip,
  utf8: Array.from(CF.utf8Encode(rows[1].desc))
}));
"""

AWKWARD_ROWS = [
    {'id': 'abc123-1-5', 'date': '2026-09-03', 'type': '+DD', 'desc': 'PLAIN SHOP', 'descLines': ['PLAIN SHOP'],
     'value': -4817, 'balance': 327345, 'accountLabel': '=SUM(A1)', 'fileName': '@sep.pdf', 'page': 1,
     'check': {'status': 'ok'}, 'account': 'k', 'statement': 'abc123', 'kind': 'current', 'issuer': 'I'},
    {'id': 'abc123-1-6', 'date': '2026-09-04', 'type': '', 'desc': 'A\x01B \ud800 \ufffe <&> -1 \ud83d\ude00 \udc00',
     'descLines': ['A\x01B \ud800 \ufffe <&> -1', 'Mzda z\u00e1\u0159\u00ed \ud83d\ude00 \udc00'], 'value': 100,
     'balance': None, 'accountLabel': None, 'fileName': 'sep.pdf', 'page': 2, 'check': {'status': 'totals'},
     'account': 'k', 'statement': 'abc123', 'kind': 'current', 'issuer': 'I'},
]


def py_awkward(rows):
    one = {'rows': [rows[0]], 'verdict': 'agrees', 'checks': {'fixed': 0, 'bad': 0}, 'problem': None}
    zip_entries = [[e['name'], list(e['data'] or b'')] for e in unzip(to_xlsx(rows, None))]
    return stringify({
        'ofx': [to_ofx(rows, {'kind': 'current'}, '2026-12-21'), to_ofx([rows[0]], {'kind': 'card'}, '2026-12-21')],
        'csv': [to_csv(rows, p, bom=False) for p in ('plain', 'signed', 'xero', 'ynab')],
        'words': [verdict_words(one), verdict_words(dict(one, verdict='unchecked')),
                  verdict_words(dict(one, verdict='fixed', checks={'fixed': 1}))],
        'xlsx': zip_entries,
        'utf8': list(utf8_encode(rows[1]['desc'])),
    })


def js_downloads(files, book=False):
    return run_node([NODE, '-e', JS_DOWNLOADS, '--'] + (['--book'] if book else []) + files)


def _read_any(f):
    if re.search(r'\.(csv|tsv|ofx|qfx|qif)$', f, re.I):
        with open(f, 'rb') as fh:
            return read_data(fh.read(), units(os.path.basename(f)))
    return read(f)


def py_downloads(files, book=False):
    sts = [_read_any(f) for f in files]
    if not book:
        out = []
        for st in sts:
            d = dump_statement(st)
            d.update(source=st.get('source'), currency=st.get('currency'),
                     descLines=[r['descLines'] for r in st.get('rows') or []], endBalance=st.get('endBalance'))
            out.append(d)
        return stringify(out, 1) + '\n'
    bk = make_book(sts, {'rows': {}, 'added': []})
    rows = export_rows(bk)
    out = {'counts': bk['counts'], 'accounts': [{
        'key': a['key'], 'issuer': a['issuer'] or None, 'label': a['label'] or None, 'kind': a['kind'] or None,
        'files': [s['fileName'] for s in a['statements']], 'notes': [s['notes'] for s in a['statements']],
        'verdicts': [verdict_words(s) for s in a['statements']],
        'chain': [[l.get('ok'), l.get('gap') or None, l.get('diff'), bool(l.get('atEndOfEarlier')),
                   l.get('overlapDays') or None, l.get('closing'), l.get('opening')] for l in a['chain']],
        'dups': [[r['id'], r['dupOf']] for r in a['rows'] if r.get('dup')]} for a in bk['accounts']],
        'rows': len(rows), 'csv': to_csv(rows, 'plain'),
        'ofx': [to_ofx([r for r in rows if r['account'] == a['key']], a['statements'][0]['account'], '2026-12-21')
                for a in bk['accounts']],
        'ledger': [[ledger_for(a, None), ledger_for(a, '2026-11-30'),
                    to_ofx([r for r in rows if r['account'] == a['key']], a['statements'][0]['account'], '2026-12-21',
                           ledger_for(a, None))] for a in bk['accounts']]}
    return stringify(out, 1) + '\n'


@unittest.skipIf(NODE is None, 'node is not installed, so the browser app model cannot be run to compare against')
class AgreementTest(unittest.TestCase):
    maxDiff = None

    def same(self, want, got, what):
        if got != want:
            diff = '\n'.join(list(difflib.unified_diff(want.splitlines(), got.splitlines(), 'browser app', 'companion',
                                                       lineterm='', n=2))[:80])
            self.fail('The companion reads %s differently from the browser app:\n%s' % (what, diff))

    def test_each_sample(self):
        for f in MAIN + ODD:
            with self.subTest(sample=os.path.basename(f)):
                self.same(js_dump([f]), py_dump([f]), os.path.basename(f))

    def test_year_long_sample(self):
        want = json.loads(js_dump([YEAR]))['statements'][0]
        got = json.loads(py_dump([YEAR]))['statements'][0]
        for st in (want, got):
            self.assertEqual((st['verdict'], len(st['rows']), st['problem']), ('agrees', 332, None))
        self.assertEqual(want, got)

    def test_book_of_main_samples(self):
        self.same(js_dump(MAIN, True), py_dump(MAIN, True), 'the book of the main samples')

    def test_bank_downloads(self):
        self.same(js_downloads(DOWNLOADS), py_downloads(DOWNLOADS), 'the bank download samples')

    def test_made_up_downloads(self):
        tmp = tempfile.mkdtemp(prefix='cf-agree-')
        try:
            files = write_all(tmp)
            self.same(js_downloads(files), py_downloads(files), 'the made-up downloads')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_book_of_statements_and_downloads(self):
        files = MAIN + DOWNLOADS
        self.same(js_downloads(files, True), py_downloads(files, True), 'the main samples with the downloads')

    def test_book_of_every_sample(self):
        # the year-long 2025 statement joins Kestrel & Vale's run with a gap to July 2026
        files = MAIN + ODD + DOWNLOADS
        self.same(js_downloads(files, True), py_downloads(files, True), 'every sample together')

    def test_awkward_text_in_exports(self):
        want = run_node([NODE, '-e', JS_AWKWARD, '--', stringify(AWKWARD_ROWS)])
        got = py_awkward(AWKWARD_ROWS)
        self.same(want, got, 'rows with awkward text')
        words = json.loads(got)['words']
        self.assertEqual(words, ['Every balance agrees (1 row)', 'No balances or totals to check against (1 row)',
                                 'Agrees after 1 sign corrected (1 row)'])

    def test_samples_were_found(self):
        self.assertEqual(len(MAIN), 4)
        self.assertEqual(len(ODD), 12)
        self.assertIn(YEAR, ODD)
        self.assertEqual([os.path.basename(f) for f in DOWNLOADS],
                         ['kestrel-vale-export-2026-11-16-to-12-18.csv', 'larkspur-card-recent.ofx'])


if __name__ == '__main__':
    unittest.main()
