"""The commands as someone would run them: what they print, what they write
and their exit codes (0 clean, 1 something found again or leaking, 2 a file
that could not be read)."""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import pypdfium2 as pdfium
from pypdf import PdfReader

from underneath import cli
from underneath import pdf as P

from .helpers import ROOT, make_pdf, read, run_cli, sample, text_op


class Redact(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_statement_is_sealed_proved_and_recorded(self):
        out = os.path.join(self.tmp, 'out')
        code, text = run_cli('redact', sample('statement-march.pdf'), '--out', out)
        self.assertEqual(code, 0, text)
        self.assertIn('NOTHING UNDERNEATH', text)
        self.assertIn('2 pages rebuilt, 0 kept exactly', text)
        sealed = os.path.join(out, 'statement-march redacted.pdf')
        self.assertIsNone(PdfReader(sealed).metadata)
        with open(os.path.join(out, 'redaction record.csv'), encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], ['File', 'Page or part', 'What', 'Why', 'Characters removed'])
        self.assertIn(['statement-march.pdf', 'page 1', 'Account number', 'Labelled as an account number', '8'], rows)
        self.assertNotIn('31926604', json.dumps(rows))

    def test_folders_are_searched_and_pictures_skipped(self):
        folder = os.path.join(self.tmp, 'to send')
        os.makedirs(os.path.join(folder, 'letters'))
        os.makedirs(os.path.join(folder, 'sealed'))
        shutil.copy(sample('payslip-march.pdf'), folder)
        shutil.copy(sample('reference-letter.docx'), os.path.join(folder, 'letters'))
        shutil.copy(sample('banking-app-screenshot.png'), folder)
        shutil.copy(sample('statement-march.pdf'), os.path.join(folder, 'sealed', 'old copy.pdf'))
        record = os.path.join(self.tmp, 'record.csv')
        code, text = run_cli('redact', folder, '--word', 'Harriet Lowe', '--record', record, '--with-text')
        self.assertEqual(code, 0, text)
        self.assertIn('Skipped: Pictures have no words to search', text)
        self.assertTrue(os.path.exists(os.path.join(folder, 'sealed', 'payslip-march redacted.pdf')))
        self.assertTrue(os.path.exists(os.path.join(folder, 'letters', 'sealed', 'reference-letter redacted.docx')))
        self.assertNotIn('old copy', text, 'sealed folders are left alone')
        with open(record, encoding='utf-8-sig') as f:
            self.assertIn('Harriet Lowe', f.read(), 'asked for the removed words in the record')

    def test_files_that_cannot_be_read_give_exit_code_2(self):
        doc = os.path.join(self.tmp, 'old letter.doc')
        with open(doc, 'wb') as f:
            f.write(b'\xd0\xcf\x11\xe0' + b'\0' * 60)
        for path, words in ((sample('awkward', 'not-really-a.pdf'), 'does not start like a PDF'),
                            (sample('awkward', 'payslip-february-locked.pdf'), 'locked with a password'),
                            (doc, 'old-style Word, Excel or Outlook file'),
                            (os.path.join(self.tmp, 'missing.pdf'), 'no such file')):
            with self.subTest(path=os.path.basename(path)):
                code, text = run_cli('redact', path, '--out', os.path.join(self.tmp, 'out'))
                self.assertEqual(code, 2, text)
                self.assertIn(words, text)
                self.assertNotIn('Traceback', text)

    def test_files_cut_short_are_rescued_and_a_note_is_written(self):
        out, note = os.path.join(self.tmp, 'out'), os.path.join(self.tmp, 'note.txt')
        letter = os.path.join(self.tmp, 'letter.docx')
        with open(letter, 'wb') as f:
            f.write(read(sample('reference-letter.docx'))[:6000])
        code, text = run_cli('redact', sample('awkward', 'statement-cut-short.pdf'), letter, '--out', out, '--note', note)
        self.assertEqual(code, 0, text)
        self.assertIn('Its table of contents was rebuilt and 1 page was rescued; anything after the damage is lost', text)
        self.assertIn('This file was cut short. It was read from the parts that survived', text)
        self.assertIn('A note to send with them:', text)
        with open(note, encoding='utf-8') as f:
            self.assertTrue(f.read().startswith('Attached are statement-cut-short redacted.pdf and letter redacted.docx. Before sending, I took out '))
        code, text = run_cli('check', sample('awkward', 'statement-cut-short.pdf'))
        self.assertIn('This file was cut short or damaged; 1 page was rescued and checked.', text)
        broken = os.path.join(self.tmp, 'broken.pdf')
        with open(broken, 'wb') as f:
            f.write(b'%PDF-1.4\nnothing whole here')
        code, text = run_cli('redact', broken, '--out', out)
        self.assertEqual(code, 2)
        self.assertIn('its structure is damaged or it is cut short. Nothing in it could be rescued.', text)

    def test_locked_payslip_with_its_password(self):
        out = os.path.join(self.tmp, 'out')
        code, text = run_cli('redact', sample('awkward', 'payslip-february-locked.pdf'), '--password', 'sample', '--out', out, '--purpose', 'official')
        self.assertEqual(code, 0, text)
        self.assertIn('1 page rebuilt', text)
        self.assertFalse(PdfReader(os.path.join(out, 'payslip-february-locked redacted.pdf')).is_encrypted)
        code, text = run_cli('redact', sample('awkward', 'payslip-february-locked.pdf'), '--password', 'nope', '--out', out)
        self.assertEqual(code, 2)
        self.assertIn('That password did not open it', text)

    def test_a_detail_found_again_gives_exit_code_1(self):
        # The covered name is taken out on page 1, but page 2 still prints it
        # (names stay readable for a landlord), so the proof finds it again.
        code, text = run_cli('redact', sample('statement-february-blacked-out.pdf'), '--out', os.path.join(self.tmp, 'out'))
        self.assertEqual(code, 1, text)
        self.assertIn('STILL READABLE', text)
        self.assertIn('"Ms Mira Okafor"', text)

    def test_rules_file_with_a_box_on_every_page(self):
        rules = os.path.join(self.tmp, 'rules.json')
        with open(rules, 'w', encoding='utf-8') as f:
            json.dump({'tool': 'nothing-underneath', 'purpose': 'official', 'words': ['Quiet words'],
                       'templates': [{'x': 0, 'y': 0, 'w': 1, 'h': 0.1, 'pages': 'all'}]}, f)
        data = make_pdf([{'content': text_op(40, 800, 'Header with Quiet words') + text_op(40, 400, 'Body text')}, {'content': text_op(40, 400, 'Plain page')}])
        path = os.path.join(self.tmp, 'two pages.pdf')
        with open(path, 'wb') as f:
            f.write(data)
        code, text = run_cli('redact', path, '--rules', rules, '--out', os.path.join(self.tmp, 'out'), '--labels', '--png', '--dpi', '150')
        self.assertEqual(code, 0, text)
        self.assertIn('2 pages rebuilt', text, 'the box on every page rebuilds both')
        self.assertIn('Box on the page (2)', text)
        back = P.read_back(read(os.path.join(self.tmp, 'out', 'two pages redacted.pdf')))
        self.assertNotIn('Quiet', back)
        self.assertIn('Body text', back)

    def test_a_two_column_page_passes_its_own_check(self):
        # Words are written back one at a time, so the right-hand column's
        # invisible text sits on its own words, not spread across the gap
        # (which the check would rightly report as text nobody can see).
        left = ['Account holder: Jo Bloggs', 'Address: 4 Mill Lane', 'Town: Lewes', 'Member since 2019']
        right = ['Sort code: 12-34-56', 'Account number: 31926604', 'Branch: High Street', 'Statement date 3 March']
        ops = b''.join(text_op(40, 700 - 18 * k, a, 11) + text_op(330, 700 - 18 * k, b, 11) for k, (a, b) in enumerate(zip(left, right)))
        path = os.path.join(self.tmp, 'two columns.pdf')
        with open(path, 'wb') as f:
            f.write(make_pdf([{'content': ops}]))
        code, text = run_cli('redact', path, '--out', os.path.join(self.tmp, 'out'))
        self.assertEqual(code, 0, text)
        sealed = os.path.join(self.tmp, 'out', 'two columns redacted.pdf')
        code, text = run_cli('check', sealed)
        self.assertEqual(code, 0, text)
        self.assertIn('Nothing found under the boxes, and nothing hidden in the file.', text)
        back = P.read_back(read(sealed))
        self.assertIn('Branch: High Street', back)
        self.assertNotIn('31926604', back)
        self.assertIn('Address: 4 Mill Lane', PdfReader(sealed).pages[0].extract_text(), 'simpler readers see the spaces too')


class Check(unittest.TestCase):
    def test_someone_elses_blacked_out_statement(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, 'report.html')
            code, text = run_cli('check', sample('statement-february-blacked-out.pdf'), '--html', report)
            self.assertEqual(code, 1, text)
            self.assertIn('4 black boxes on this file hide words that are still there.', text)
            for words in ('Ms Mira Okafor / Flat 3 / 27 Larch Row / Hove / BN3 9ZX', '52-41-08', '31926604', 'GB11 FENM 5241 0831 9266 04', '"Payday", "advance", "Swiftcash"'):
                self.assertIn(words, text)
            with open(report, encoding='utf-8') as f:
                page = f.read()
            self.assertIn('data:image/png;base64,', page)
            self.assertIn('#d4173c', page)
            self.assertNotIn('src="http', page)
            self.assertNotIn('<link', page)

    def test_json_and_other_kinds_of_file(self):
        clean = make_pdf([{'content': text_op(40, 700, 'Nothing hidden here')}])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'clean.pdf')
            with open(path, 'wb') as f:
                f.write(clean)
            code, text = run_cli('check', path)
            self.assertEqual(code, 0, text)
            self.assertIn('Nothing found under the boxes, and nothing hidden in the file.', text)
        code, text = run_cli('check', sample('statement-march.pdf'))
        self.assertIn('No words under boxes, but 1 risky thing in the file gives more away.', text)
        self.assertIn('- Comments and markup (risky): ', text)
        self.assertIn('- Document properties (worth a look): ', text)
        code, text = run_cli('check', sample('reference-letter.docx'), sample('banking-app-screenshot.png'), '--json')
        self.assertEqual(code, 1)
        found = json.loads(text)
        self.assertEqual(found[0]['verdict']['text'], '4 risky things in this file give away more than it shows.')
        self.assertFalse(found[1]['verdict']['bad'])
        code, text = run_cli('check', sample('awkward', 'payslip-february-locked.pdf'))
        self.assertEqual(code, 2)
        code, text = run_cli('check', sample('awkward', 'payslip-february-locked.pdf'), '--password', 'sample')
        self.assertEqual(code, 0, text)


    def test_verdicts_in_the_apps_words(self):
        risky, minor = {'risk': 'high'}, {'risk': 'low'}
        word = lambda items, leaks: cli.verdict_line({'kind': 'docx', 'groups': [], 'items': items, 'leaks': leaks})
        self.assertEqual(word([risky], 1)['text'], '1 risky thing in this file gives away more than it shows.')
        self.assertEqual(word([minor], 0), {'bad': False, 'text': 'Nothing risky hidden in this file; the minor details it carries are listed below.'})
        self.assertEqual(word([], 0)['text'], 'Nothing hidden in this file.')
        book = cli.verdict_line({'kind': 'xlsx', 'groups': [], 'items': [risky, risky], 'leaks': 2})
        self.assertEqual(book['text'], '2 risky things in this file give away more than it shows.')
        pdf = lambda items, leaks: cli.verdict_line({'kind': 'pdf', 'groups': [], 'items': items, 'leaks': leaks})['text']
        self.assertEqual(pdf([minor, {'risk': 'medium'}], 0), 'Nothing under the boxes and nothing risky hidden; the minor details it carries are listed below.')
        self.assertEqual(pdf([], 0), 'Nothing found under the boxes, and nothing hidden in the file.')
        self.assertEqual(pdf([risky, risky, risky], 3), 'No words under boxes, but 3 risky things in the file give more away.')
        self.assertEqual([cli.risk_label({'label': 'Comments', 'risk': r}) for r in ('high', 'medium', 'low')],
                         ['Comments (risky)', 'Comments (worth a look)', 'Comments (minor)'])


class FindEarlierWatch(unittest.TestCase):
    def test_find_lists_what_would_go(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'finds.csv')
            code, text = run_cli('find', sample('payslip-march.pdf'), sample('reference-letter.docx'), '--csv', out)
            self.assertEqual(code, 0, text)
            with open(out, encoding='utf-8-sig', newline='') as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0], ['File', 'Page or part', 'What', 'Why', 'Text'])
            self.assertIn(['payslip-march.pdf', 'page 1', 'NI number', 'In the National Insurance number format', 'PX 52 71 06 A'], rows)
            self.assertIn(['reference-letter.docx', 'Body paragraph 7', 'Under a box', 'Blacked out with highlighting, but the words were still there',
                           '9 Cobb Lane, Lewes BN7 2QQ'], rows)
        code, text = run_cli('find', sample('statement-march.pdf'), '--purpose', 'anonymise')
        self.assertEqual(code, 0)
        self.assertIn('Postcode', text)
        self.assertIn('things would be taken out', text)

    def test_earlier_versions_are_saved_with_what_they_say(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, text = run_cli('earlier', sample('statement-february-blacked-out.pdf'), '--out', tmp)
            self.assertEqual(code, 1, text)
            self.assertIn('Words only this version has: Payday advance Swiftcash', text)
            saved = os.path.join(tmp, 'statement-february-blacked-out version 1 of 2.pdf')
            doc = pdfium.PdfDocument(saved)
            self.assertIn('Payday advance Swiftcash', P.document_text(doc))
            doc.close()
            code, text = run_cli('earlier', sample('statement-march.pdf'), '--out', tmp)
            self.assertEqual(code, 0)
            self.assertIn('nothing earlier', text)

    def test_earlier_takes_several_files_and_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, text = run_cli('earlier', sample('statement-march.pdf'), sample('statement-february-blacked-out.pdf'), '--out', tmp)
            self.assertEqual(code, 1, text)
            self.assertIn('statement-march.pdf: only one version is saved in this file; there is nothing earlier.', text)
            self.assertIn('statement-february-blacked-out.pdf holds 1 earlier version saved before the latest.', text)
            missing = os.path.join(tmp, 'no such.pdf')
            code, text = run_cli('earlier', missing, sample('reference-letter.docx'), sample('statement-march.pdf'))
            self.assertEqual(code, 2, 'one unreadable file gives 2, and the rest are still looked at')
            self.assertIn('there is no such file or folder', text)
            self.assertIn('reference-letter.docx: Only PDFs keep earlier versions', text)
            self.assertIn('statement-march.pdf: only one version', text)
            folder = os.path.join(tmp, 'statements')
            os.makedirs(folder)
            shutil.copy(sample('statement-february-blacked-out.pdf'), folder)
            shutil.copy(sample('reference-letter.docx'), folder)
            code, text = run_cli('earlier', folder)
            self.assertEqual(code, 1, text)
            self.assertNotIn('reference-letter', text, 'only PDFs are taken from folders')
            self.assertTrue(os.path.exists(os.path.join(folder, 'statement-february-blacked-out version 1 of 2.pdf')))
            code, text = run_cli('earlier', folder)
            self.assertNotIn('version 1 of 2 holds', text, 'copies saved before are not unpacked again')
            self.assertEqual(text.count(' holds '), 1)

    def test_watch_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox, out = os.path.join(tmp, 'to send'), os.path.join(tmp, 'sent')
            os.makedirs(inbox)
            shutil.copy(sample('payslip-march.pdf'), inbox)
            shutil.copy(sample('reference-letter.docx'), inbox)
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertEqual(code, 0, text)
            lines = [ln for ln in text.splitlines() if 'sealed as' in ln]
            self.assertEqual(len(lines), 2)
            self.assertTrue(all(ln.endswith('nothing underneath.') for ln in lines))
            self.assertEqual(sorted(os.listdir(out)), ['payslip-march redacted.pdf', 'redaction record.csv', 'reference-letter redacted.docx'])
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertNotIn('sealed as', text, 'nothing new or changed the second time')
            self.assertEqual(text.splitlines()[-1], 'Nothing new or changed in %s.' % inbox, 'a quiet look says so in one line')
            shutil.copy(sample('awkward', 'not-really-a.pdf'), inbox)
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertEqual(code, 2)
            self.assertNotIn('Nothing new', text)

    def test_watch_puts_a_copy_that_failed_its_proof_aside(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox, out = os.path.join(tmp, 'to send'), os.path.join(tmp, 'sent')
            os.makedirs(inbox)
            # The name is taken out where it was blacked out on page 1, but
            # page 2 still prints it, so the proof finds it again.
            shutil.copy(sample('statement-february-blacked-out.pdf'), inbox)
            shutil.copy(sample('payslip-march.pdf'), inbox)
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertEqual(code, 1, text)
            aside = os.path.join(out, 'needs a look', 'statement-february-blacked-out redacted.pdf')
            self.assertIn('statement-february-blacked-out.pdf: NOT SAFE TO SEND. After sealing, 1 detail could still be read: "Ms Mira Okafor". '
                          'The copy was put in %s, away from the sealed copies; do not send it.' % aside, text)
            self.assertTrue(os.path.exists(aside))
            self.assertEqual(sorted(os.listdir(out)), ['needs a look', 'payslip-march redacted.pdf', 'redaction record.csv'],
                             'nothing that failed its proof sits beside the good copies')
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertEqual(code, 0, 'the copy put aside is not made again until the file changes')
            self.assertIn('Nothing new or changed', text)

    def test_watching_says_once_when_the_folder_goes_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox, out = os.path.join(tmp, 'to send'), os.path.join(tmp, 'sent')
            os.makedirs(inbox)
            shutil.copy(sample('payslip-march.pdf'), inbox)
            # Four looks: the file is seen, then sealed once it has stopped
            # changing, then two quiet looks, then Ctrl+C.
            with mock.patch('underneath.cli.time.sleep', side_effect=[None, None, None, KeyboardInterrupt]):
                code, text = run_cli('watch', inbox, '--out', out)
            self.assertEqual(code, 0, text)
            lines = text.splitlines()
            self.assertEqual(sum('sealed as' in ln for ln in lines), 1)
            self.assertEqual(lines.count('Nothing new or changed in %s.' % inbox), 1, 'said once per quiet spell, not every few seconds')
            self.assertEqual(lines[-1], 'Stopped watching.')


class EntryPoint(unittest.TestCase):
    def test_runs_as_a_module(self):
        run = subprocess.run([sys.executable, '-m', 'underneath', 'redact', '--help'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0)
        self.assertIn('--purpose', run.stdout)
        self.assertIn('--remove-links', run.stdout)
        self.assertNotIn(chr(0x2014), run.stdout, 'no long dashes in the help')


if __name__ == '__main__':
    unittest.main()
