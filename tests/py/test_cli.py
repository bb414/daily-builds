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

import pypdfium2 as pdfium
from pypdf import PdfReader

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
        self.assertIn('No words under boxes, but 1 other thing in the file gives more away.', text)
        code, text = run_cli('check', sample('reference-letter.docx'), sample('banking-app-screenshot.png'), '--json')
        self.assertEqual(code, 1)
        found = json.loads(text)
        self.assertEqual(found[0]['verdict']['text'], 'No words under boxes, but 4 other things in the file give more away.')
        self.assertFalse(found[1]['verdict']['bad'])
        code, text = run_cli('check', sample('awkward', 'payslip-february-locked.pdf'))
        self.assertEqual(code, 2)
        code, text = run_cli('check', sample('awkward', 'payslip-february-locked.pdf'), '--password', 'sample')
        self.assertEqual(code, 0, text)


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
            shutil.copy(sample('awkward', 'not-really-a.pdf'), inbox)
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertEqual(code, 2)


class EntryPoint(unittest.TestCase):
    def test_runs_as_a_module(self):
        run = subprocess.run([sys.executable, '-m', 'underneath', 'redact', '--help'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0)
        self.assertIn('--purpose', run.stdout)
        self.assertIn('--remove-links', run.stdout)
        self.assertNotIn(chr(0x2014), run.stdout, 'no long dashes in the help')


if __name__ == '__main__':
    unittest.main()
