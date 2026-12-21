"""The bridge with the browser app: columns remembered for each bank, work files
(saved by the app, read here), --work on the commands, and the layouts
command. Also the guessed columns that are tried the other way round when the
balances disagree (the Quayside samples)."""

import json
import os
import shutil
import tempfile
import unittest

from carried_forward.book import issuer_key, read_with_layouts
from carried_forward.check import file_key
from carried_forward.export import read_work_file, verdict_words, work_file
from carried_forward.jscompat import units

from .helpers import read, run_cli, sample

SWAPPED = {'out': 'in', 'in': 'out'}


def kestrel_columns():
    return read(sample('kestrel-vale-2026-09'))['layout'][0]['columns']


def swapped_columns():
    return [dict(c, role=SWAPPED.get(c['role'], c['role'])) for c in kestrel_columns()]


def file_bytes(name):
    with open(sample(name), 'rb') as fh:
        return fh.read()


class GuessedColumnsTest(unittest.TestCase):
    def test_quayside_money_in_is_left_of_money_out(self):
        for name in ('quayside-2026-10', 'quayside-2026-11'):
            with self.subTest(name=name):
                st = read(sample(name))
                self.assertEqual(st['verdict'], 'agrees')
                self.assertEqual([p['how'] for p in st['layout']], ['guessed'])
                roles = [c['role'] for c in st['layout'][0]['columns']]
                self.assertLess(roles.index('in'), roles.index('out'))
                self.assertEqual(st['notes'][-1], 'This statement has no headings this tool knows, so its columns '
                                                  'were worked out from how the figures line up. Money in is printed '
                                                  'to the left of money out here; the balances confirm it.')
                self.assertEqual(st['checks']['bad'] + st['checks']['fixed'], 0)


class LayoutTest(unittest.TestCase):
    def test_issuer_keys(self):
        self.assertEqual(issuer_key(read(sample('kestrel-vale-2026-09'))), 'kestrel and vale')
        self.assertEqual(issuer_key(read(sample('banka-lipova'))), 'banka lipov\u00e1')
        self.assertEqual(issuer_key({'account': {'issuer': '', 'key': 'ABC 123'}}), 'abc 123')
        self.assertEqual(issuer_key({}), '')

    def test_a_layout_for_the_bank_is_used_and_noted(self):
        layouts = {'kestrel and vale': {'issuer': 'Kestrel & Vale', 'columns': kestrel_columns(), 'saved': '2026-12-21'}}
        st = read_with_layouts(file_bytes('kestrel-vale-2026-11'), units('kestrel-vale-2026-11.pdf'), '', layouts)
        self.assertEqual(st['layoutFrom'], 'kestrel and vale')
        self.assertEqual(st['notes'][0], 'Read with the columns you set for Kestrel & Vale on 21 Dec 2026.')
        self.assertEqual(st['verdict'], 'agrees')
        self.assertEqual({p['how'] for p in st['layout']}, {'yours'})

    def test_a_worse_layout_still_applies_as_chosen(self):
        layouts = {'kestrel and vale': {'issuer': 'Kestrel & Vale', 'columns': swapped_columns()}}
        st = read_with_layouts(file_bytes('kestrel-vale-2026-09'), units('kestrel-vale-2026-09.pdf'), '', layouts)
        self.assertEqual(st['layoutFrom'], 'kestrel and vale')
        self.assertEqual(st['notes'][0], 'Read with the columns you set for Kestrel & Vale.')
        self.assertEqual(st['verdict'], 'mismatch')

    def test_a_layout_that_leaves_nothing_readable_is_not_used(self):
        layouts = {'kestrel and vale': {'issuer': 'Kestrel & Vale',
                                        'columns': [dict(c, role='ignore') for c in kestrel_columns()]}}
        st = read_with_layouts(file_bytes('kestrel-vale-2026-09'), units('kestrel-vale-2026-09.pdf'), '', layouts)
        self.assertNotIn('layoutFrom', st)
        self.assertEqual(st['verdict'], 'agrees')

    def test_other_banks_and_locked_files_are_left_alone(self):
        layouts = {'kestrel and vale': {'columns': swapped_columns()}}
        st = read_with_layouts(file_bytes('larkspur'), units('larkspur-card-2026-11.pdf'), '', layouts)
        self.assertNotIn('layoutFrom', st)
        st = read_with_layouts(file_bytes('northgate'), units('saver.pdf'), '', {'': {'columns': swapped_columns()}})
        self.assertEqual(st['problem'], 'password')

    def test_verdict_words_say_what_was_checked(self):
        self.assertEqual(verdict_words(read(sample('kestrel-vale-2026-09'))), 'Every balance agrees (24 rows)')
        self.assertEqual(verdict_words(read(sample('larkspur'))), 'Agrees with its own totals (19 rows)')


class WorkFileTest(unittest.TestCase):
    def test_round_trip_with_layouts(self):
        layouts = {'kestrel and vale': {'issuer': 'Kestrel & Vale', 'columns': swapped_columns(), 'saved': '2026-12-21'}}
        data = file_bytes('kestrel-vale-2026-10')
        txt = work_file([{'name': 'oct.pdf', 'key': file_key(data), 'bytes': data}], {'rows': {}, 'added': []},
                        {'abc123': {'all': kestrel_columns()}}, {'out': {'preset': 'xero'}}, layouts)
        self.assertEqual(list(json.loads(txt)), ['app', 'version', 'files', 'edits', 'columns', 'layouts', 'settings'])
        back = read_work_file(txt)
        self.assertEqual(back['layouts'], json.loads(json.dumps(layouts)))
        self.assertEqual(back['files'][0]['bytes'], data)
        self.assertEqual(back['columns']['abc123']['all'][0]['x0'], None)
        self.assertEqual(back['settings'], {'out': {'preset': 'xero'}})
        self.assertEqual(read_work_file('{"app": "carried-forward"}')['layouts'], {})


class WorkCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-work-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def save(self, name, txt):
        p = os.path.join(self.tmp, name)
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(txt)
        return p

    def test_check_with_a_layout_that_swaps_the_columns(self):
        work = self.save('work.json', work_file([], None, None, None, {
            'kestrel and vale': {'issuer': 'Kestrel & Vale', 'columns': swapped_columns(), 'saved': '2026-12-21'}}))
        self.assertEqual(run_cli('check', sample('kestrel-vale-2026-09')).code, 0)
        r = run_cli('check', sample('kestrel-vale-2026-09'), '--work', work)
        self.assertEqual(r.code, 1, r.out + r.err)
        self.assertIn('Note: Read with the columns you set for Kestrel & Vale on 21 Dec 2026.', r.out)
        self.assertIn('with the balance', r.out)

    def test_check_and_convert_with_an_edit_that_removes_a_row(self):
        st = read(sample('kestrel-vale-2026-09'))
        gone = st['rows'][3]
        work = self.save('work.json', work_file([], {'rows': {gone['id']: {'deleted': True}}, 'added': []}))
        r = run_cli('check', sample('kestrel-vale-2026-09'), '--work', work)
        self.assertEqual(r.code, 1, r.out + r.err)
        self.assertIn('1 row disagrees with the balance', r.out)
        self.assertIn('Total paid out: the statement says 3,278.89 but the rows add up to 3,230.72', r.out)
        out = os.path.join(self.tmp, 'rows.csv')
        r = run_cli('convert', sample('kestrel-vale-2026-09'), '--work', work, '-o', out)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('Wrote 23 rows', r.out)
        # the closing words count the statement as well as its rows
        self.assertIn('1 row disagrees with the bank\u2019s balance; it is marked in the Check column. 1 statement '
                      'needs a look: rows or totals that disagree, or part of a statement missing. Run check to see '
                      'why.', r.out)
        with open(out, encoding='utf-8-sig') as fh:
            self.assertNotIn(gone['desc'] + ',48.17', fh.read())

    def test_downloads_saved_in_a_work_file_are_read_as_downloads(self):
        pdf = file_bytes('kestrel-vale-2026-09')
        csv = b'Date,Description,Amount,Balance\n01/10/2026,PITCH RENT,-85.00,99.00\n02/10/2026,CASH,1.00,100.00\n'
        files = [{'name': 'kestrel-vale-2026-09.pdf', 'key': file_key(pdf), 'bytes': pdf},
                 {'name': 'october.csv', 'key': file_key(csv), 'bytes': csv}]
        r = run_cli('check', '--work', self.save('work.json', work_file(files)), '--quiet')
        self.assertNotIn('This is not a PDF', r.out)
        self.assertIn('october.csv\n  Bank download (current account), 1 Oct 2026 to 2 Oct 2026\n  Every balance agrees '
                      '(2 rows)', r.out)
        self.assertIn('choose that account on sheet 2.', r.out)
        self.assertEqual(r.code, 0, r.out)
        # joined by hand in the app: it joins the account, and its opening does
        # not carry on from September's closing, which is a break to look at
        joins = {'rows': {}, 'added': [], 'joins': {file_key(csv): '09-01-26 31415926'}}
        work = self.save('joined.json', work_file(files, joins))
        r = run_cli('check', '--work', work, '--quiet')
        self.assertEqual(r.code, 1, r.out)
        self.assertIn('Note: Joined to Kestrel & Vale 09-01-26 \u20265926: you chose it.', r.out)
        self.assertIn('Does not carry over: Kestrel & Vale 09-01-26 \u20265926: kestrel-vale-2026-09.pdf ends at '
                      '3,520.64 but october.csv starts at 184.00', r.out)
        self.assertNotIn('Gap:', r.out)
        self.assertIn('Not everything agrees: 1 balance did not carry over.', r.out)
        page = os.path.join(self.tmp, 'report.html')
        r = run_cli('report', '--work', work, '-o', page, '--quiet')
        with open(page, encoding='utf-8') as fh:
            html = fh.read()
        self.assertIn('1 balance did not carry over between statements', html)
        self.assertIn('<b class="">0</b>statements to look at', html)
        self.assertNotIn('Missing months', html)

    def test_card_shortfall_names_no_row(self):
        st = read(sample('larkspur-card-2026-11'))
        gone = next(r for r in st['rows'] if r['value'] < 0)
        work = self.save('work.json', work_file([], {'rows': {gone['id']: {'deleted': True}}, 'added': []}))
        r = run_cli('check', sample('larkspur-card-2026-11'), '--work', work, '--quiet')
        self.assertEqual(r.code, 1, r.out)
        self.assertIn('  The rows do not add up to the statement\u2019s own totals\n  - The new balance owes 85.73 more '
                      'than these payments explain: a purchase of 85.73 may be missing from the list, or one '
                      'misread.\n', r.out)
        self.assertNotIn('Page 1:', r.out)
        out = os.path.join(self.tmp, 'rows.csv')
        r = run_cli('convert', sample('larkspur-card-2026-11'), '--work', work, '-o', out, '--quiet')
        self.assertIn('1 statement needs a look', r.out)
        self.assertNotIn('disagree with the bank', r.out)
        with open(out, encoding='utf-8-sig') as fh:
            self.assertTrue(all(line.endswith(',statement totals differ') for line in fh.read().splitlines()[1:]))
        page = os.path.join(self.tmp, 'report.html')
        run_cli('report', sample('larkspur-card-2026-11'), '--work', work, '-o', page, '--quiet')
        with open(page, encoding='utf-8') as fh:
            html = fh.read()
        self.assertIn('<li>The new balance owes 85.73 more', html)
        self.assertIn('the statement totals differ', html)
        self.assertNotIn('disagrees with the balance</span>', html)

    def test_statements_saved_in_the_work_file(self):
        data = file_bytes('kestrel-vale-2026-10')
        work = self.save('work.json', work_file([{'name': 'october.pdf', 'key': file_key(data), 'bytes': data}]))
        r = run_cli('check', '--work', work)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('october.pdf', r.out)
        empty = self.save('empty.json', work_file([]))
        r = run_cli('check', '--work', empty)
        self.assertEqual(r.code, 2)
        self.assertIn('holds no statements', r.err)

    def test_columns_set_for_one_file_beat_the_layout(self):
        data = file_bytes('kestrel-vale-2026-09')
        work = self.save('work.json', work_file([], None, {file_key(data): {'all': kestrel_columns()}}, None, {
            'kestrel and vale': {'issuer': 'Kestrel & Vale', 'columns': swapped_columns()}}))
        r = run_cli('check', sample('kestrel-vale-2026-09'), sample('kestrel-vale-2026-10'), '--work', work)
        self.assertEqual(r.code, 1)
        first, second = r.out.split('kestrel-vale-2026-10.pdf\n')
        self.assertIn('Every balance agrees (24 rows)', first)
        self.assertIn('Read with the columns you set for Kestrel & Vale.', second)

    def test_ledger_split_report_and_watch_take_the_work_file(self):
        gone = read(sample('kestrel-vale-2026-09'))['rows'][0]
        work = self.save('work.json', work_file([], {'rows': {gone['id']: {'deleted': True}}, 'added': []}))
        led = os.path.join(self.tmp, 'ledger.csv')
        r = run_cli('ledger', sample('kestrel-vale-2026-09'), '--into', led, '--work', work)
        self.assertIn('added 23 rows', r.out)
        r = run_cli('split', sample('kestrel-vale-2026-09'), '--by', 'month', '-o', os.path.join(self.tmp, 'm'),
                    '--work', work)
        self.assertIn('Wrote 23 rows', r.out)
        page = os.path.join(self.tmp, 'r.html')
        self.assertEqual(run_cli('report', sample('kestrel-vale-2026-09'), '-o', page, '--work', work).code, 0)
        inbox = os.path.join(self.tmp, 'inbox')
        os.makedirs(inbox)
        shutil.copy(sample('kestrel-vale-2026-09'), inbox)
        r = run_cli('watch', inbox, '--into', os.path.join(self.tmp, 'w.csv'), '--once', '--work', work)
        self.assertIn('added 23 rows', r.out)

    def test_not_a_work_file(self):
        bad = self.save('bad.json', '{"hello": 1}')
        r = run_cli('check', sample('kestrel-vale-2026-09'), '--work', bad)
        self.assertEqual(r.code, 2)
        self.assertIn('is not a Carried forward work file', r.err)
        self.assertEqual(run_cli('layouts', os.path.join(self.tmp, 'missing.json')).code, 2)

    def test_layouts_command_lists_and_forgets(self):
        work = self.save('work.json', work_file([], None, None, {'out': {'preset': 'plain'}}, {
            'kestrel and vale': {'issuer': 'Kestrel & Vale', 'columns': swapped_columns(), 'saved': '2026-12-21'},
            'thistle mutual': {'issuer': 'Thistle Mutual', 'columns': kestrel_columns()}}))
        r = run_cli('layouts', work)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('Kestrel & Vale (kept as "kestrel and vale"), set on 21 Dec 2026:', r.out)
        self.assertIn('  Paid in: from 389.7 pt to 442.4 pt', r.out)
        self.assertIn('  Date: up to 91.5 pt from the left', r.out)
        self.assertIn('  Balance: from 503.6 pt to the right edge', r.out)
        self.assertIn('Thistle Mutual', r.out)
        r = run_cli('layouts', work, '--forget', 'KESTREL & VALE')
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('Forgot the columns for Kestrel & Vale', r.out)
        with open(work, encoding='utf-8') as fh:
            saved = json.load(fh)
        self.assertEqual(list(saved['layouts']), ['thistle mutual'])
        self.assertEqual(saved['settings'], {'out': {'preset': 'plain'}})
        self.assertNotIn('Kestrel', run_cli('layouts', work).out)
        r = run_cli('layouts', work, '--forget', 'Nobody Bank')
        self.assertEqual(r.code, 2)
        self.assertIn('The banks there are: Thistle Mutual.', r.err)
        run_cli('layouts', work, '--forget', 'thistle mutual')
        self.assertIn('No banks\u2019 columns are remembered', run_cli('layouts', work).out)


if __name__ == '__main__':
    unittest.main()
