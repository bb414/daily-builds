"""Tests of the command line: info, convert, board, check, backup, report and
watch. Everything happens in temporary folders; the phone databases are small
synthetic ones built here with sqlite3.

Run from the repository root:
    python3 -m unittest discover -s tests -p 'test_*.py' -v
"""

import argparse
import base64
import datetime
import hashlib
import io
import json
import os
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import putting_you_through as P  # noqa: E402
from putting_you_through import cli, phonedb  # noqa: E402
from putting_you_through.report import book_report  # noqa: E402

SAMPLES = os.path.join(ROOT, 'samples')
MAIN = ['old-android-contacts.vcf', 'outlook-contacts.csv', 'rugby-squad-2026.xlsx', 'google-contacts.csv']
NODE = shutil.which('node')


def sample(name):
    with open(os.path.join(SAMPLES, name), 'rb') as fh:
        return fh.read()


class CliCase(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.realpath(self._tmp.name)
        self._cwd = os.getcwd()
        os.chdir(self.dir)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = cli.main([str(a) for a in argv], out, err)
        return code, out.getvalue(), err.getvalue()

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def copy_samples(self, names, *where):
        folder = self.path(*where)
        os.makedirs(folder, exist_ok=True)
        for n in names:
            shutil.copyfile(os.path.join(SAMPLES, n), os.path.join(folder, os.path.basename(n)))
        return folder

    def read(self, *parts):
        with open(self.path(*parts), 'rb') as fh:
            return fh.read()

    def expected_export(self, names, opts):
        """What the model writes for these sample files (all taken as GB)."""
        files = [{'id': 'f%d' % (i + 1), 'name': os.path.basename(n), 'result': P.read_file(os.path.basename(n), sample(n)), 'country': 'GB'}
                 for i, n in enumerate(names)]
        book = P.build(files)
        return P.export_people(book['people'], opts)


# ------------------------------------------------------------------- info

class TestInfo(CliCase):

    def test_each_file_its_letters_contacts_and_issues(self):
        code, out, err = self.run_cli('info', os.path.join(SAMPLES, 'awkward', 'takeout.zip'), os.path.join(SAMPLES, 'rugby-squad-2026.xlsx'),
                                      os.path.join(SAMPLES, 'awkward', 'excel-semicolons.csv'))
        self.assertEqual((code, err), (0, ''))
        self.assertIn('My Contacts.vcf (inside ' + os.path.join(SAMPLES, 'awkward', 'takeout.zip') + ')\n  Read as: vCard 2.1\n', out)
        self.assertIn('Letters: windows-1250 (Central European letters (as Czech, Slovak or Polish Windows save))', out)
        self.assertIn('Contacts: 28', out)
        self.assertIn('Note: the headings are on row 3; the rows above (Saltmarsh Wanderers RFC: 2nd XV squad 2026/27) were taken as a title', out)
        self.assertIn('Columns: Surname as Last name; First name as First name; Mobile as Mobile; E-mail as Email; Notes as Notes', out)

    def test_unreadable_file_gives_status_1(self):
        code, out, _ = self.run_cli('info', os.path.join(SAMPLES, 'awkward', 'empty.csv'))
        self.assertEqual(code, 1)
        self.assertIn('Error: the file is empty', out)

    def test_issue_with_a_place(self):
        code, out, _ = self.run_cli('info', os.path.join(SAMPLES, 'awkward', 'cut-short.vcf'))
        self.assertEqual(code, 0)
        self.assertIn('Warning (line 27): the file stops part way through its last card', out)

    def test_nothing_there(self):
        code, _, err = self.run_cli('info', self.path('no-such-file.vcf'))
        self.assertEqual(code, 1)
        self.assertIn('There is no file or folder at', err)


# ---------------------------------------------------------------- convert

class TestConvert(CliCase):

    def test_folders_are_read_recursively_and_others_skipped(self):
        self.copy_samples(MAIN[:2], 'in')
        self.copy_samples(MAIN[2:], 'in', 'deeper', 'still')
        with open(self.path('in', 'deeper', 'letter.docx'), 'wb') as fh:
            fh.write(b'PK\x03\x04')
        with open(self.path('in', 'contacts-board.json'), 'w') as fh:
            fh.write('{}')
        with open(self.path('in', '.hidden.vcf'), 'w') as fh:
            fh.write('BEGIN:VCARD\nFN:Hidden\nTEL:07700 900999\nEND:VCARD\n')
        os.makedirs(self.path('in', 'put-through'))
        shutil.copyfile(os.path.join(SAMPLES, 'template.csv'), self.path('in', 'put-through', 'old.csv'))
        code, out, err = self.run_cli('convert', self.path('in'), '--to', 'google', '--country', 'GB')
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Skipped ' + self.path('in', 'deeper', 'letter.docx') + ': not a contact export.', out)
        self.assertIn('Skipped ' + self.path('in', 'contacts-board.json') + ': a JSON file is not a contact export', out)
        self.assertIn('Read 4 files:', out)
        self.assertNotIn('Hidden', out)
        # Sorted folder order: the two files at the top, then the deeper ones.
        want = self.expected_export(MAIN[:2] + MAIN[2:], {'dest': 'google'})['files'][0]
        self.assertEqual(self.read('contacts-for-google.csv'), want['data'])
        self.assertIn('Wrote ' + self.path('contacts-for-google.csv') + ': 168 contacts for Google Contacts CSV', out)

    def test_never_overwrites_without_force(self):
        src = os.path.join(SAMPLES, 'google-contacts.csv')
        self.assertEqual(self.run_cli('convert', src, '--to', 'iphone')[0], 0)
        code, out, _ = self.run_cli('convert', src, '--to', 'iphone')
        self.assertEqual(code, 0)
        self.assertIn('contacts-for-iphone.vcf already exists, so this was written to ' + self.path('contacts-for-iphone-2.vcf') + ' instead', out)
        self.run_cli('convert', src, '--to', 'iphone')
        self.assertTrue(os.path.exists(self.path('contacts-for-iphone-3.vcf')))
        with open(self.path('contacts-for-iphone.vcf'), 'wb') as fh:
            fh.write(b'old')
        code, out, _ = self.run_cli('convert', src, '--to', 'iphone', '--force')
        self.assertNotIn('already exists', out)
        self.assertNotEqual(self.read('contacts-for-iphone.vcf'), b'old')
        self.assertFalse(os.path.exists(self.path('contacts-for-iphone-4.vcf')))

    def test_options_reach_the_export(self):
        src = os.path.join(SAMPLES, 'outlook-contacts.csv')
        code, _, _ = self.run_cli('convert', src, '--to', 'outlook', '--out', self.path('out', 'o.csv'), '--country', 'GB', '--label', ' Moved 2026 ',
                                  '--phones', 'national', '--no-notes', '--no-work', '--no-birthdays', '--no-addresses', '--no-photos')
        self.assertEqual(code, 0)
        opts = {'dest': 'outlook', 'phoneStyle': 'national', 'extraLabel': 'Moved 2026',
                'include': {'notes': False, 'work': False, 'birthdays': False, 'addresses': False, 'photos': False}}
        self.assertEqual(self.read('out', 'o.csv'), self.expected_export(['outlook-contacts.csv'], opts)['files'][0]['data'])
        self.assertIn(b'Moved 2026', self.read('out', 'o.csv'))

    def test_split_each_writes_a_zip_and_out_can_be_a_folder(self):
        os.makedirs(self.path('here'))
        code, out, _ = self.run_cli('convert', os.path.join(SAMPLES, 'awkward', 'cut-short.vcf'), '--to', 'vcard4', '--split', 'each', '--out', self.path('here'))
        self.assertEqual(code, 0)
        z = P.unzip(self.read('here', 'contacts.zip'))
        self.assertEqual(sorted(e['name'] for e in z.entries), ['Ava Young.vcf', 'Dad.vcf', 'Kai Barnes.vcf', 'Nadia Fisher.vcf', 'Tamsin Greaves.vcf'])
        self.assertTrue(all(e['method'] == 0 for e in z.entries))
        self.assertIn('a zip of 5 files', out)

    def test_split_by_number_and_spreadsheet(self):
        code, _, _ = self.run_cli('convert', os.path.join(SAMPLES, 'google-contacts.csv'), '--to', 'android', '--split', '30')
        self.assertEqual(code, 0)
        self.assertEqual([e['name'] for e in P.unzip(self.read('contacts-for-android.zip')).entries],
                         ['contacts-for-android-1.vcf', 'contacts-for-android-2.vcf', 'contacts-for-android-3.vcf'])
        code, _, _ = self.run_cli('convert', os.path.join(SAMPLES, 'rugby-squad-2026.xlsx'), '--to', 'sheet')
        rows = P.read_xlsx(self.read('contacts.xlsx'))[0]['rows']
        self.assertEqual(rows[0][:3], ['Name', 'First name', 'Last name'])
        self.assertEqual(len(rows), 29)

    def test_country_is_switched_as_the_app_does_unless_given(self):
        folder = self.copy_samples(['awkward/excel-semicolons.csv'], 'cz')
        code, out, _ = self.run_cli('convert', folder, '--to', 'csv')
        self.assertIn('numbers without a country code taken as', out)
        code, out, _ = self.run_cli('convert', folder, '--to', 'csv', '--country', 'CZ')
        self.assertIn('numbers without a country code taken as Czechia', out)
        self.assertIn('+420 603 555 214', self.read('contacts-2.csv').decode('utf-8'))

    def test_nothing_to_write(self):
        code, _, err = self.run_cli('convert', os.path.join(SAMPLES, 'awkward', 'empty.csv'), '--to', 'iphone')
        self.assertEqual(code, 1)
        self.assertIn('No contacts were found, so nothing was written.', err)
        self.assertEqual(os.listdir(self.dir), [])

    def test_bad_options(self):
        self.assertEqual(self.run_cli('convert', 'x.vcf', '--to', 'fax-machine')[0], 2)
        self.assertEqual(self.run_cli('convert', 'x.vcf', '--to', 'iphone', '--split', 'several')[0], 2)
        self.assertEqual(self.run_cli('convert', 'x.vcf', '--to', 'iphone', '--country', 'XX')[0], 2)

    def test_runs_as_a_module(self):
        proc = subprocess.run([sys.executable, '-m', 'putting_you_through', '--help'], cwd=ROOT, capture_output=True)
        self.assertEqual(proc.returncode, 0)
        for command in ['info', 'convert', 'board', 'check', 'backup', 'report', 'watch']:
            self.assertIn(command.encode(), proc.stdout)


# ------------------------------------------------------------------ board

APP_BOARD_JS = r"""
'use strict';
// What the app's openBoard, rebuild, chosenPeople and exportOpts do with a board.
const { M } = require(process.argv[1]);
const b = JSON.parse(M.utf8Decode(new Uint8Array(require('fs').readFileSync(process.argv[2]))));
const S = { files: [], dest: 'iphone', who: 'all', include: { photos: true, notes: true, birthdays: true, addresses: true, work: true, nicknames: true, labels: true, websites: true },
  phoneStyle: 'international', split: 'one', extraLabel: '' };
let nextId = 1;
b.files.forEach((sf) => {
  const bytesF = M.b64Decode(sf.b64) || new Uint8Array(0);
  let r;
  try { r = M.readFile(sf.name, bytesF, sf.settings || {}); } catch (e) { r = { name: sf.name, size: bytesF.length, contacts: [], issues: [], failed: true }; }
  S.files.push({ id: 'f' + (nextId++), name: sf.name, result: r, country: sf.country || 'GB', label: sf.label || '', skip: !!sf.skip });
});
const decisions = b.decisions || {}, choices = b.choices || {}, edits = b.edits || {};
if (b.put) ['dest', 'who', 'include', 'phoneStyle', 'split', 'extraLabel'].forEach((k) => { if (b.put[k] !== undefined) S[k] = b.put[k]; });
if (process.argv[3]) S.dest = process.argv[3];
const book = M.build(S.files.map((f) => ({ id: f.id, name: f.name, result: f.result, country: f.country, label: f.label, skip: f.skip })), { decisions, choices, edits });
function fileOf(id) { for (let i = 0; i < S.files.length; i++) if (S.files[i].id === id) return S.files[i]; return null; }
const people = book.people.filter((p) => {
  if (p.omit) return false;
  if (S.who === 'all') return true;
  if (S.who.indexOf('label:') === 0) return p.cats.indexOf(S.who.slice(6)) >= 0;
  if (S.who.indexOf('file:') === 0) { const name = (fileOf(S.who.slice(5)) || {}).name; return p.sources.some((s) => s.file === name); }
  return true;
});
const split = S.split === 'one' || S.split === 'each' ? S.split : parseInt(S.split, 10);
const out = M.exportPeople(people, { dest: S.dest, include: S.include, phoneStyle: S.phoneStyle, home: (S.files[0] && S.files[0].country) || 'GB', extraLabel: S.extraLabel.trim(), split });
process.stdout.write(JSON.stringify({ count: out.count, files: out.files.map((f) => [f.name, Buffer.from(f.data).toString('base64')]) }));
"""


class TestBoard(CliCase):

    def make_board(self, put, zipped=True):
        """A board as the app's saveBoard writes it: the files as the app holds
        them (a zip opened into the files inside), decisions, choices, edits."""
        names = MAIN + (['awkward/takeout.zip'] if zipped else [])
        stored = []
        for n in names:
            r = P.read_file(os.path.basename(n), sample(n))
            for x in (r['inner'] if r.get('inner') else [r]):
                stored.append({'name': x['name'], 'parent': os.path.basename(n) if r.get('inner') else '',
                               'b64': base64.b64encode(x.get('bytes') or sample(n)).decode('ascii'), 'country': 'GB', 'label': '', 'skip': False, 'settings': {}})
        stored[3]['country'] = 'CZ'
        stored[2]['label'] = 'Rugby'
        stored[2]['settings'] = {'headerRow': 2}
        files = [{'id': 'f%d' % (i + 1), 'name': s['name'], 'result': P.read_file(s['name'], base64.b64decode(s['b64']), s['settings']),
                  'country': s['country'], 'label': s['label']} for i, s in enumerate(stored)]
        first = P.build(files)
        g = first['doubles']['groups']
        merged = [p for p in first['people'] if p['merged']]
        singles = [p for p in first['people'] if not p['merged']]
        board = {'app': 'putting-you-through', 'version': 1, 'saved': '2026-12-19T10:00:00.000Z', 'files': stored,
                 'decisions': {g[0]['id']: {'action': 'apart'}, g[1]['id']: {'action': 'merge', 'out': [g[1]['cards'][0]]}},
                 'choices': {merged[2]['id']: {'name': 1, 'org': 0, 'bday': 1}},
                 'edits': {singles[0]['id']: {'omit': True}, singles[3]['id']: {'given': 'Zed', 'family': 'Zulu'}},
                 'put': put}
        with open(self.path('contacts-board.json'), 'w', encoding='utf-8') as fh:
            json.dump(board, fh)
        return board

    def written(self, path):
        data = self.read(path)
        if path.endswith('.zip'):
            z = P.unzip(data)
            return [[e['name'], z.read(e)] for e in z.entries]
        return [[os.path.basename(path), data]]

    def app_would_write(self, dest=None):
        proc = subprocess.run([NODE, '-e', APP_BOARD_JS, os.path.join(ROOT, 'tests', 'load_model.js'), self.path('contacts-board.json')]
                              + ([dest] if dest else []), capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode('utf-8', 'replace'))
        out = json.loads(proc.stdout)
        return out['count'], [[n, base64.b64decode(b)] for n, b in out['files']]

    def test_board_writes_what_its_settings_say(self):
        self.make_board({'dest': 'outlook', 'who': 'label:Rugby', 'include': {'notes': False}, 'phoneStyle': 'national', 'split': 'one', 'extraLabel': ' Moved '})
        code, out, err = self.run_cli('board', 'contacts-board.json')
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Opened the board saved 2026-12-19: 5 files.', out)
        self.assertIn('Writing only label:Rugby (', out)
        _, book_out, _ = cli.board_export(cli.open_board(self.read('contacts-board.json')))
        self.assertEqual(self.written('contacts-for-outlook.csv'), [[f['name'], f['data']] for f in book_out['files']])
        rows = P.parse_csv(self.read('contacts-for-outlook.csv').decode('utf-8-sig'), ',')
        cats, notes = rows[0].index('Categories'), rows[0].index('Notes')
        self.assertTrue(len(rows) > 2)
        self.assertTrue(all('Rugby' in r[cats].split(';') and r[cats].split(';')[-1] == 'Moved' for r in rows[1:]))
        self.assertTrue(all(r[notes] == '' for r in rows[1:]))
        self.assertIn('07700 ', rows[1][rows[0].index('Mobile Phone')])

    def test_who_by_file_and_other_destination(self):
        self.make_board({'dest': 'iphone', 'who': 'file:f5', 'split': 'one'})
        code, out, _ = self.run_cli('board', 'contacts-board.json', '--to', 'google', '--out', self.path('mine.csv'))
        self.assertEqual(code, 0)
        rows = P.parse_csv(self.read('mine.csv').decode('utf-8'), ',')
        self.assertEqual(len(rows), 1 + 5)   # the five people in the zip's vCard
        self.assertIn('Writing only file:f5 (5 contacts)', out)

    def test_not_a_board(self):
        with open(self.path('other.json'), 'w') as fh:
            json.dump({'app': 'something else', 'files': []}, fh)
        code, _, err = self.run_cli('board', 'other.json')
        self.assertEqual(code, 1)
        self.assertIn('not a board saved by Putting you through', err)

    @unittest.skipUnless(NODE, 'Node.js is not installed, so the app cannot be run to compare against')
    def test_same_bytes_as_the_app_for_one_file(self):
        self.make_board({'dest': 'outlook', 'who': 'label:Rugby', 'include': {'notes': False, 'work': False}, 'phoneStyle': 'national',
                         'split': 'one', 'extraLabel': ' Moved '})
        self.assertEqual(self.run_cli('board', 'contacts-board.json')[0], 0)
        count, files = self.app_would_write()
        self.assertGreater(count, 0)
        self.assertEqual(self.written('contacts-for-outlook.csv'), files)

    @unittest.skipUnless(NODE, 'Node.js is not installed, so the app cannot be run to compare against')
    def test_same_files_as_the_app_when_split(self):
        for put, dest, name in [({'dest': 'iphone', 'who': 'all', 'split': '100', 'phoneStyle': 'e164'}, None, 'contacts-for-iphone.zip'),
                                ({'dest': 'iphone', 'who': 'file:f2', 'split': 'each', 'extraLabel': 'From Outlook'}, 'oldphone', 'contacts-for-old-phone.zip'),
                                ({'dest': 'sheet', 'who': 'all', 'include': {'photos': False}}, 'vcard4', 'contacts.vcf')]:
            with self.subTest(put=put, dest=dest):
                self.make_board(put)
                self.assertEqual(self.run_cli('board', 'contacts-board.json', *(['--to', dest] if dest else []), '--force')[0], 0)
                self.assertEqual(self.written(name), self.app_would_write(dest)[1])


# ------------------------------------------------------------------ check

class TestCheck(CliCase):

    def export_to(self, names, dest, leave_out=(), drop_birthday=()):
        files = [{'id': 'f%d' % (i + 1), 'name': n, 'result': P.read_file(n, sample(n)), 'country': 'GB'} for i, n in enumerate(names)]
        people = P.build(files)['people']
        people = [dict(p, bday=None) if p['display'] in drop_birthday else p for p in people if p['display'] not in leave_out]
        f = P.export_people(people, {'dest': dest})['files'][0]
        with open(self.path(f['name']), 'wb') as fh:
            fh.write(f['data'])
        return self.path(f['name'])

    def test_someone_missing_gives_status_1_and_a_report(self):
        after = self.export_to(MAIN, 'iphone', leave_out=['Robert Hartley'], drop_birthday=['Ava Young'])
        code, out, _ = self.run_cli('check', *[os.path.join(SAMPLES, n) for n in MAIN], '--after', after, '--report', self.path('check.html'))
        self.assertEqual(code, 1)
        self.assertIn('Missing (', out)
        self.assertIn('  Robert Hartley: +44 7700 900548', out)
        self.assertIn('  Ava Young: the birthday', out)
        html = self.read('check.html').decode('utf-8')
        self.assertTrue('<td>Robert Hartley</td>' in html)
        self.assertIn('Wrote the report to ' + self.path('check.html') + '.', out)

    def test_nobody_missing_gives_status_0(self):
        after = self.export_to(['outlook-contacts.csv'], 'google')
        code, out, _ = self.run_cli('check', os.path.join(SAMPLES, 'outlook-contacts.csv'), '--after', after)
        self.assertEqual(code, 0)
        self.assertIn('Before: 80 people. After: 80 people. Matched: 80.', out)
        self.assertIn('Missing (0):\n  no one', out)

    def test_after_is_required(self):
        self.assertEqual(self.run_cli('check', os.path.join(SAMPLES, 'outlook-contacts.csv'))[0], 2)


# ----------------------------------------------------------------- backup

def apple_seconds(y, m, d):
    return str((datetime.date(y, m, d) - datetime.date(2001, 1, 1)).days * 86400)


def make_address_book(path, minimal=False):
    db = sqlite3.connect(path)
    if minimal:
        db.executescript("CREATE TABLE ABPerson (ROWID INTEGER PRIMARY KEY AUTOINCREMENT, First TEXT, Last TEXT);"
                         "INSERT INTO ABPerson (First, Last) VALUES ('Ann', 'Lee');")
        db.commit()
        db.close()
        return
    db.executescript('''
        CREATE TABLE ABPerson (ROWID INTEGER PRIMARY KEY AUTOINCREMENT, First TEXT, Last TEXT, Middle TEXT, Prefix TEXT, Suffix TEXT, Nickname TEXT,
                               Organization TEXT, Department TEXT, JobTitle TEXT, Note TEXT, Birthday TEXT, Kind INTEGER);
        CREATE TABLE ABMultiValue (UID INTEGER PRIMARY KEY, record_id INTEGER, property INTEGER, identifier INTEGER, label INTEGER, value TEXT, guid TEXT);
        CREATE TABLE ABMultiValueLabel (value TEXT, UNIQUE(value));
        CREATE TABLE ABMultiValueEntry (parent_id INTEGER, key INTEGER, value TEXT);
        CREATE TABLE ABMultiValueEntryKey (value TEXT, UNIQUE(value));
    ''')
    for v in ['_$!<Mobile>!$_', '_$!<Work>!$_', 'Allotment shed', '_$!<Home>!$_']:
        db.execute('INSERT INTO ABMultiValueLabel (value) VALUES (?)', (v,))
    for v in ['Street', 'City', 'State', 'ZIP', 'Country']:
        db.execute('INSERT INTO ABMultiValueEntryKey (value) VALUES (?)', (v,))
    db.execute('INSERT INTO ABPerson (First, Last, Nickname, Organization, Department, JobTitle, Note, Birthday) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
               ('Morag', 'Fairbairn', 'Mo', 'Copperbeech Surveyors', 'Valuations', 'Senior Surveyor', 'Plot 14, by the gate.', apple_seconds(1604, 7, 22)))
    db.execute('INSERT INTO ABPerson (First, Last, Birthday) VALUES (?, ?, ?)', ('ROBERT', 'HARTLEY', float(apple_seconds(1960, 3, 2)) + 43200))
    db.execute('INSERT INTO ABPerson (Organization, Kind) VALUES (?, ?)', ('Harbourline Ltd', 1))
    db.execute('INSERT INTO ABPerson (First) VALUES (NULL)')
    db.executemany('INSERT INTO ABMultiValue (record_id, property, label, value) VALUES (?, ?, ?, ?)', [
        (1, 3, 1, '07700 900917'), (1, 3, 3, '01632 960481'), (1, 4, 2, 'morag.f@example.org'), (1, 5, 4, None), (1, 22, None, 'https://example.org/morag'),
        (2, 3, 1, '+44 7700 900548'), (3, 3, 2, '0151 496 0091')])
    db.executemany('INSERT INTO ABMultiValueEntry (parent_id, key, value) VALUES (?, ?, ?)',
                   [(4, 1, '12 Ferry Row'), (4, 2, 'Lewes'), (4, 4, 'BN7 2XX'), (4, 5, 'United Kingdom')])
    db.commit()
    db.close()


def make_iphone_backup(folder, encrypted=False):
    os.makedirs(folder)
    with open(os.path.join(folder, 'Manifest.plist'), 'wb') as fh:
        plistlib.dump({'IsEncrypted': encrypted, 'Version': '10.0'}, fh)
    if encrypted:
        with open(os.path.join(folder, 'Manifest.db'), 'wb') as fh:
            fh.write(bytes(range(256)) * 16)
        return
    file_id = hashlib.sha1(b'HomeDomain-Library/AddressBook/AddressBook.sqlitedb').hexdigest()
    os.makedirs(os.path.join(folder, file_id[:2]))
    make_address_book(os.path.join(folder, file_id[:2], file_id))
    m = sqlite3.connect(os.path.join(folder, 'Manifest.db'))
    m.execute('CREATE TABLE Files (fileID TEXT PRIMARY KEY, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB)')
    m.execute("INSERT INTO Files VALUES (?, 'HomeDomain', 'Library/AddressBook/AddressBook.sqlitedb', 1, NULL)", (file_id,))
    m.execute("INSERT INTO Files VALUES ('ab12', 'HomeDomain', 'Library/SMS/sms.db', 1, NULL)")
    m.commit()
    m.close()


def make_contacts2(path):
    db = sqlite3.connect(path)
    db.executescript('''
        CREATE TABLE raw_contacts (_id INTEGER PRIMARY KEY, account_type TEXT, deleted INTEGER NOT NULL DEFAULT 0, display_name TEXT);
        CREATE TABLE mimetypes (_id INTEGER PRIMARY KEY, mimetype TEXT);
        CREATE TABLE data (_id INTEGER PRIMARY KEY, raw_contact_id INTEGER, mimetype_id INTEGER, is_primary INTEGER DEFAULT 0,
                           data1 TEXT, data2 TEXT, data3 TEXT, data4 TEXT, data5 TEXT, data6 TEXT, data7 TEXT, data8 TEXT, data9 TEXT, data10 TEXT,
                           data11 TEXT, data12 TEXT, data13 TEXT, data14 TEXT, data15 TEXT);
    ''')
    kinds = ['name', 'phone_v2', 'email_v2', 'organization', 'postal-address_v2', 'note', 'nickname', 'contact_event', 'group_membership']
    for i, k in enumerate(kinds, 1):
        db.execute('INSERT INTO mimetypes VALUES (?, ?)', (i, 'vnd.android.cursor.item/' + k))
    db.executemany('INSERT INTO raw_contacts (_id, deleted) VALUES (?, ?)', [(1, 0), (2, 1), (3, 0), (4, 0)])
    rows = [
        (1, 1, ['Ji\u0159\u00ed Nov\u00e1k', 'Ji\u0159\u00ed', 'Nov\u00e1k']),
        (1, 2, ['603 099 617', '2']), (1, 2, ['541 123 456', '0', 'Chata']), (1, 3, ['jiri@example.cz', '2']),
        (1, 4, ['Kav\u00e1rna U L\u00edpy', '1', '', 'Barista']), (1, 5, ['Hlavn\u00ed 1, 602 00 Brno', '1']),
        (1, 6, ['Met in Brno']), (1, 7, ['Jirka']), (1, 8, ['1980-04-01', '3']), (1, 9, ['5']),
        (2, 1, ['Gone Person', 'Gone', 'Person']), (2, 2, ['777 000 111', '2']),
        (3, 1, ['Babi\u010dka']), (3, 2, ['+420 241 700 130', '1']), (3, 8, ['--12-24', '3']),
        (4, 9, ['3']),
    ]
    for raw_id, mime, values in rows:
        cols = ['raw_contact_id', 'mimetype_id'] + ['data%d' % (i + 1) for i in range(len(values))]
        db.execute('INSERT INTO data (%s) VALUES (%s)' % (', '.join(cols), ', '.join('?' * len(cols))), [raw_id, mime] + values)
    db.commit()
    db.close()


class TestBackup(CliCase):

    def test_iphone_backup_folder(self):
        make_iphone_backup(self.path('Backup', '00008030-001A'))
        code, out, err = self.run_cli('backup', self.path('Backup', '00008030-001A'))
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Read 3 contacts from iPhone address book (AddressBook.sqlitedb).', out)
        self.assertIn('Note: 1 empty card was left out', out)
        text = self.read('contacts-for-android.vcf').decode('utf-8')
        self.assertTrue(text.startswith('BEGIN:VCARD\r\nVERSION:3.0\r\n'))
        for line in ['N:Fairbairn;Morag;;;', 'NICKNAME:Mo', 'ORG:Copperbeech Surveyors;Valuations', 'TITLE:Senior Surveyor',
                     'TEL;TYPE=CELL,PREF:+44 7700 900917', 'item1.TEL;TYPE=VOICE:+44 1632 960481', 'item1.X-ABLabel:Allotment shed',
                     'EMAIL;TYPE=INTERNET,WORK:morag.f@example.org', 'ADR;TYPE=HOME:;;12 Ferry Row;Lewes;;BN7 2XX;United Kingdom',
                     'URL:https://example.org/morag', 'BDAY:--07-22', 'NOTE:Plot 14\\, by the gate.', 'FN:Robert Hartley', 'BDAY:1960-03-02',
                     'FN:Harbourline Ltd', 'X-ABShowAs:COMPANY']:
            self.assertIn(line + '\r\n', text)

    def test_loose_address_book_and_a_folder_holding_one(self):
        os.makedirs(self.path('copied'))
        make_address_book(self.path('copied', 'AddressBook.sqlitedb'))
        res = phonedb.read_backup(self.path('copied', 'AddressBook.sqlitedb'))
        self.assertEqual(len(res['contacts']), 3)
        self.assertEqual(set(res['contacts'][0]), set(P.blank_contact()))
        self.assertEqual(phonedb.read_backup(self.path('copied'))['what'], res['what'])
        code, _, _ = self.run_cli('backup', self.path('copied'), '--to', 'google', '--out', self.path('g.csv'))
        self.assertEqual(code, 0)
        self.assertIn('Morag,,Fairbairn', self.read('g.csv').decode('utf-8'))

    def test_columns_are_read_defensively(self):
        make_address_book(self.path('min.sqlitedb'), minimal=True)
        res = phonedb.read_backup(self.path('min.sqlitedb'))
        self.assertEqual([(c['n']['given'], c['n']['family']) for c in res['contacts']], [('Ann', 'Lee')])

    def test_android_contacts2(self):
        make_contacts2(self.path('contacts2.db'))
        code, out, err = self.run_cli('backup', self.path('contacts2.db'), '--country', 'CZ', '--to', 'vcard4')
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Read 2 contacts from Android contacts database (contacts2.db).', out)
        self.assertIn('Note: 1 deleted contact was left out', out)
        self.assertIn('Note: 1 empty contact was left out', out)
        text = self.read('contacts.vcf').decode('utf-8')
        for line in ['N:Nov\u00e1k;Ji\u0159\u00ed;;;', 'NICKNAME:Jirka', 'ORG:Kav\u00e1rna U L\u00edpy', 'TITLE:Barista', 'TEL;TYPE=cell;PREF=1:+420 603 099 617',
                     'item1.TEL;TYPE=voice:+420 541 123 456', 'item1.X-ABLabel:Chata', 'EMAIL;TYPE=work:jiri@example.cz',
                     'ADR;TYPE=home:;;Hlavn\u00ed 1\\, 602 00 Brno;;;;', 'BDAY:19800401', 'NOTE:Met in Brno', 'FN:Babi\u010dka', 'BDAY:--1224']:
            self.assertIn(line + '\r\n', text)
        self.assertNotIn('Gone', text)

    def test_encrypted_backup(self):
        make_iphone_backup(self.path('locked'), encrypted=True)
        code, _, err = self.run_cli('backup', self.path('locked'))
        self.assertEqual(code, 1)
        self.assertIn('This iPhone backup is encrypted, so its contacts cannot be read.', err)
        self.assertIn('untick "Encrypt local backup"', err)
        # Without the plist, a Manifest.db that is not a database says the same.
        os.remove(self.path('locked', 'Manifest.plist'))
        code, _, err = self.run_cli('backup', self.path('locked'))
        self.assertIn('is encrypted', err)

    def test_not_a_phone_database(self):
        db = sqlite3.connect(self.path('other.db'))
        db.execute('CREATE TABLE things (x)')
        db.commit()
        db.close()
        code, _, err = self.run_cli('backup', self.path('other.db'))
        self.assertEqual(code, 1)
        self.assertIn('not a phone address book', err)
        with open(self.path('text.db'), 'w') as fh:
            fh.write('hello')
        self.assertIn('is not a database this can read', self.run_cli('backup', self.path('text.db'))[2])
        self.assertIn('is not an iPhone backup', self.run_cli('backup', self.dir)[2])

    def test_the_backup_is_left_untouched(self):
        make_iphone_backup(self.path('b'))
        before = {os.path.join(t, n): os.stat(os.path.join(t, n)).st_mtime_ns for t, _, ns in os.walk(self.path('b')) for n in ns}
        self.run_cli('backup', self.path('b'))
        after = {os.path.join(t, n): os.stat(os.path.join(t, n)).st_mtime_ns for t, _, ns in os.walk(self.path('b')) for n in ns}
        self.assertEqual(before, after)


# ----------------------------------------------------------------- report

class TestReport(CliCase):

    def test_one_page_with_files_doubles_changes_and_problems(self):
        folder = self.copy_samples(MAIN + ['awkward/empty.csv'], 'in')
        with open(os.path.join(folder, 'odd.csv'), 'w', encoding='utf-8') as fh:
            fh.write('Name,Mobile\n<b>Bold</b> & Co,07700 900123\n')
        code, out, err = self.run_cli('report', folder, '--out', self.path('report.html'), '--country', 'GB')
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Wrote the report to ' + self.path('report.html') + ': 6 files,', out)
        html = self.read('report.html').decode('utf-8')
        self.assertTrue(html.startswith('<!doctype html>'))
        for absent in ['<script', '<link', 'src=', 'url(', '@import']:
            self.assertTrue(absent not in html, 'in the report: ' + absent)
        self.assertIn('@media print', html)
        for present in ['Files read', 'rugby-squad-2026.xlsx', 'Error: the file is empty', 'The same person on more than one card',
                        'merged (as recommended)', 'kept apart (as recommended)', 'Changes and problems',
                        'the 0 at the start had gone (spreadsheets drop it)', 'Excel turned 7.7009E+09 into a rounded number',
                        '&lt;b&gt;Bold&lt;/b&gt; &amp; Co', 'Everyone (']:
            self.assertTrue(present in html, 'not in the report: ' + present)
        self.assertTrue('<b>Bold</b>' not in html and '\u2014' not in html)

    def test_report_is_not_overwritten(self):
        src = os.path.join(SAMPLES, 'google-contacts.csv')
        self.run_cli('report', src, '--out', 'r.html')
        code, out, _ = self.run_cli('report', src, '--out', 'r.html')
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.path('r-2.html')))

    def test_decisions_from_a_board_are_shown(self):
        files = [{'id': 'f1', 'name': 'g.csv', 'result': P.read_file('g.csv', sample('google-contacts.csv')), 'country': 'GB', 'label': '', 'parent': ''}]
        book = P.build(files)
        pair = book['doubles']['apart'][0]
        book = P.build(files, {'decisions': {pair['id']: {'action': 'merge'}}})
        html = book_report(files, book, {pair['id']: {'action': 'merge'}}, when=datetime.date(2026, 12, 20))
        self.assertTrue('merged (your choice)' in html)
        self.assertTrue('Made by Putting you through on 20 December 2026.' in html)


# ------------------------------------------------------------------ watch

class TestWatch(CliCase):

    def drop(self, sample_name, as_name=None, age=60):
        target = self.path('drop', as_name or os.path.basename(sample_name))
        os.makedirs(self.path('drop'), exist_ok=True)
        shutil.copyfile(os.path.join(SAMPLES, sample_name), target)
        t = time.time() - age
        os.utime(target, (t, t))
        return target

    def test_one_look_puts_new_files_through(self):
        self.drop('awkward/iphone-export.vcf')
        self.drop('awkward/takeout.zip')
        self.drop('awkward/empty.csv')
        with open(self.path('drop', 'notes.docx'), 'wb') as fh:
            fh.write(b'x')
        lines = []
        state = {}
        done = cli.watch_once(self.path('drop'), 'android', state, say=lines.append)
        self.assertEqual([os.path.basename(t) for _, t in done], ['iphone-export-vcf-for-android.vcf', 'takeout-zip-for-android.vcf'])
        self.assertEqual(lines, ['Could not put empty.csv through: the file is empty.',
                                 'Put iphone-export.vcf through: 2 cards became 2 people, written to '
                                 + os.path.join('put-through', 'iphone-export-vcf-for-android.vcf') + '.',
                                 'Put takeout.zip through: 5 cards became 5 people, written to '
                                 + os.path.join('put-through', 'takeout-zip-for-android.vcf') + '.'])
        files = [{'id': 'f1', 'name': 'iphone-export.vcf', 'result': P.read_file('iphone-export.vcf', sample('awkward/iphone-export.vcf')), 'country': 'GB'}]
        want = P.export_people(P.build(files)['people'], {'dest': 'android'})['files'][0]['data']
        self.assertEqual(self.read('drop', 'put-through', 'iphone-export-vcf-for-android.vcf'), want)
        # Nothing new: nothing done, and nothing said again about the empty file.
        lines.clear()
        self.assertEqual(cli.watch_once(self.path('drop'), 'android', state, say=lines.append), [])
        self.assertEqual(lines, [])

    def test_a_file_still_being_written_waits_for_the_next_look(self):
        self.drop('awkward/cut-short.vcf', age=0)
        state = {}
        self.assertEqual(cli.watch_once(self.path('drop'), 'iphone', state, say=lambda s: None), [])
        done = cli.watch_once(self.path('drop'), 'iphone', state, say=lambda s: None)
        self.assertEqual([os.path.basename(t) for _, t in done], ['cut-short-vcf-for-iphone.vcf'])

    def test_a_changed_file_is_put_through_again(self):
        src = self.drop('awkward/cut-short.vcf')
        state = {}
        cli.watch_once(self.path('drop'), 'iphone', state, say=lambda s: None)
        shutil.copyfile(os.path.join(SAMPLES, 'awkward', 'iphone-export.vcf'), src)
        t = time.time() - 30
        os.utime(src, (t, t))
        done = cli.watch_once(self.path('drop'), 'iphone', state, say=lambda s: None)
        self.assertEqual(len(done), 1)
        self.assertIn(b'Morag', self.read('drop', 'put-through', 'cut-short-vcf-for-iphone.vcf'))

    def test_a_new_watch_skips_what_an_earlier_one_did(self):
        self.drop('awkward/cut-short.vcf')
        cli.watch_once(self.path('drop'), 'iphone', {}, say=lambda s: None)
        self.assertEqual(cli.watch_once(self.path('drop'), 'iphone', {}, say=lambda s: None), [])

    def test_the_loop_stops_on_ctrl_c(self):
        self.drop('awkward/cut-short.vcf')
        lines = []

        def sleep(seconds):
            raise KeyboardInterrupt

        args = argparse.Namespace(folder=self.path('drop'), to='vcard4', interval=1, country=None)
        self.assertEqual(cli.cmd_watch(args, lines.append, sleep=sleep), 0)
        self.assertEqual(lines[-1], 'Stopped watching.')
        self.assertTrue(os.path.exists(self.path('drop', 'put-through', 'cut-short-vcf-for-vcard4.vcf')))
        self.assertEqual(self.run_cli('watch', self.path('nowhere'))[0], 1)


if __name__ == '__main__':
    unittest.main()
