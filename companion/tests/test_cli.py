import contextlib
import csv
import io
import shutil
import threading
import time
import unittest
import unittest.mock
import zipfile

from helpers import REQUEST, SAMPLES, Case, photo, saved, scanned, typed, writing
from PIL import Image
from pypdf import PdfReader

from onepdf import cli, pack

WHO = ['--set', 'surname=Malinová', '--set', 'first name=Tereza', '--set', 'id=204417']


class Commands(Case):
    def run_it(self, *args):
        """(exit code, everything printed)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main([str(a) for a in args])
            except SystemExit as e:
                code = e.code
        return code, out.getvalue() + err.getvalue()

    def folder(self, name, **files):
        path = self.dir / name
        path.mkdir(parents=True, exist_ok=True)
        for key, data in files.items():
            (path / key.replace('__', '.')).write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    def applicant(self, name, *leave_out):
        """The sample applicant, without the Word file so that LibreOffice is not needed."""
        path = self.folder(name, letter__pdf=typed(['Reference for Tereza Malinova', 'She is good at this.']))
        for f in SAMPLES.iterdir():
            if f.is_file() and f.suffix != '.docx' and f.name not in leave_out:
                shutil.copy(f, path)
        return path


class Make(Commands):
    def test_the_sample_folder(self):
        code, said = self.run_it('make', self.applicant('in'), '-o', self.dir / 'out', '--note', '--list', *WHO)
        self.assertEqual(code, 0, said)
        data = (self.dir / 'out' / 'Malinova_Tereza_204417.pdf').read_bytes()
        reader = self.sound(data)
        self.assertLessEqual(len(data), 1000000)
        self.assertEqual(len(reader.pages), 8)
        self.assertEqual([p.extract_text().strip().split('\n')[-1].strip() for p in reader.pages], list('12345678'))
        self.assertEqual({(round(float(p.mediabox.width)), round(float(p.mediabox.height))) for p in reader.pages}, {(595, 842), (842, 595)})
        self.assertEqual([o.title for o in reader.outline], ['Degree transcript', 'Degree certificate', 'CV', 'English language certificate', 'References'])
        for words in ('Page 2 of Transcript scan 2026-12-03.pdf is blank', 'Degree certificate: page 3.', 'all 8 pages are there'):
            self.assertIn(words, said)
        self.assertIn('1. Degree transcript, pages 1 and 2', (self.dir / 'out' / 'Malinova_Tereza_204417 note.txt').read_text(encoding='utf-8'))
        self.assertIn('IMG_5521.JPG', (self.dir / 'out' / 'Malinova_Tereza_204417 list.csv').read_text(encoding='utf-8'))

    def test_something_missing(self):
        code, said = self.run_it('make', self.applicant('in', 'Malinova_CV_final_v3.pdf', 'IMG_5521.JPG'), '-o', self.dir / 'mine.pdf', *WHO)
        self.assertEqual(code, 1)
        for words in ('Nothing here for CV yet.', 'You chose to call it mine.pdf. They asked for Malinova_Tereza_204417.pdf.'):
            self.assertIn(words, said)

    def test_awkward_files_are_explained_and_the_rest_goes_in(self):
        path = self.folder('in', cut__pdf=(SAMPLES / 'awkward' / 'Receipts download cut short.pdf').read_bytes(), empty__pdf=b'', clip__mp4=b'\0\0\0\x18ftypisom', broken__docx=b'PK\x03\x04', fine__pdf=typed(['Fine']))
        shutil.copy(SAMPLES / 'awkward' / 'Locked reference (password is sample).pdf', path / 'locked.pdf')
        code, said = self.run_it('make', path, '-o', self.dir / 'a.pdf')
        self.assertEqual(code, 1)
        for words in ('empty.pdf: This file is empty', 'clip.mp4: This is a video', 'broken.docx: This zip or Office file is damaged', 'Add --password "locked.pdf=the password"', 'cut.pdf: This file was damaged'):
            self.assertIn(words, said)
        self.assertEqual(len(PdfReader(self.dir / 'a.pdf').pages), 4)
        code, said = self.run_it('make', path, '-o', self.dir / 'a.pdf', '--password', 'locked.pdf=sample')
        self.assertIn('locked.pdf: Unlocked with the password you gave.', said)
        self.assertEqual(len(PdfReader(self.dir / 'a.pdf').pages), 5)

    def test_choices_on_the_command_line_win(self):
        path = self.folder('in', one__pdf=typed(['One'], size=(612, 792)), two__pdf=typed(['Two']))
        code, said = self.run_it('make', path, '--ask-text', 'One PDF with page numbers', '-o', self.dir / 'a.pdf', '--no-numbers', '--header', 'Case 12', '--contents', '--titles', '--no-bookmarks', '--paper', 'A4')
        self.assertEqual(code, 1)
        self.assertIn('switched the other way', said)
        reader = PdfReader(self.dir / 'a.pdf')
        self.assertEqual((len(reader.pages), reader.outline), (5, []))
        self.assertTrue(all('Case 12' in p.extract_text() for p in reader.pages))

    def test_a_pdf_for_each_document(self):
        path = self.folder('in', cv__pdf=typed(['CV']), passport__pdf=typed(['Passport']))
        code, said = self.run_it('make', path, '--ask-text', 'Upload your CV and passport as separate PDFs named Surname_Title.pdf', '--set', 'surname=Ng', '-o', self.dir / 'out')
        self.assertEqual(code, 0, said)
        self.assertEqual(sorted(p.name for p in (self.dir / 'out').iterdir()), ['Ng_CV.pdf', 'Ng_Passport.pdf'])

    def test_parts_that_each_fit(self):
        path = self.folder('in', **{f's{i}__pdf': scanned(photo(900 + i, 1200)) for i in range(4)})
        code, said = self.run_it('make', path, '--ask-text', 'No more than 800 KB per file. Number the pages and add a contents page.', '--split', 'parts', '--list', '-o', self.dir / 'out')
        self.assertEqual(code, 0, said)
        made = sorted((self.dir / 'out').glob('*.pdf'))
        with open(next((self.dir / 'out').glob('*.csv')), encoding='utf-8-sig', newline='') as f:
            self.assertEqual([(r['Saved in'] in {p.name for p in made}, r['Page']) for r in csv.DictReader(f)], [(True, str(n)) for n in range(1, 6)])
        self.assertGreater(len(made), 1)
        self.assertTrue(all(p.stat().st_size <= 800000 for p in made))
        self.assertEqual(sum(len(PdfReader(p).pages) for p in made), 5)

    def test_work_marked_blind(self):
        ask = ['--ask-text', 'One PDF, max 5 MB. Do not include your name.', '-o', self.dir / 'a.pdf', '--set', 'surname=Wu', '--set', 'firstname=Li']
        for words, title, code, says in ((['Essay', 'linen wuthering'], 'essay', 0, 'Your name is not on any page'), (['Essay', 'by Wu, Li'], 'essay', 1, 'Your name is on page 1.'), (['Essay'], 'Li Wu essay', 1, 'Your name is in the document name "Li Wu essay"')):
            shutil.rmtree(self.dir / 'in', ignore_errors=True)
            found, said = self.run_it('make', self.folder('in', **{f'{title}__pdf': typed(words)}), *ask)
            self.assertEqual((found, says in said), (code, True), said)
            self.assertFalse(PdfReader(self.dir / 'a.pdf').metadata.title)

    def test_one_long_file_is_divided(self):
        path = self.folder('in', everything__pdf=typed(['Curriculum vitae', 'Jan Novak'], ['More'], ['Passport', 'Jan Novak']))
        args = ['make', path, '--ask-text', 'Please upload your passport and CV as one PDF.', '-o', self.dir / 'a.pdf']
        code, said = self.run_it(*args)
        self.assertEqual(code, 0, said)
        self.assertIn('everything.pdf holds several documents, so it has been divided: pages 1 and 2 as CV and page 3 as Passport.', said)
        self.assertEqual([p.extract_text().split('\n')[0] for p in PdfReader(self.dir / 'a.pdf').pages], ['Passport', 'Curriculum vitae', 'More'])
        self.assertEqual(self.run_it(*args, '--whole')[0], 1)

    def test_labels_and_halves(self):
        sheet = Image.new('L', (2480, 1754), 250)
        for x in (0, 1240):
            sheet.paste(writing(), (x, 0))
        path = self.folder('in', book__pdf=scanned(sheet), other__pdf=typed(['Other']))
        code, said = self.run_it('make', path, '--halve', '--labels', 'Exhibit A', '-o', self.dir / 'a.pdf')
        self.assertEqual(code, 0, said)
        pages = PdfReader(self.dir / 'a.pdf').pages
        self.assertEqual([round(float(p.mediabox.width)) for p in pages], [421, 421, 595])
        self.assertEqual(['Exhibit A' in pages[0].extract_text(), 'Exhibit B' in pages[2].extract_text()], [True, True])

    def test_a_limit_of_your_own(self):
        path = self.folder('in', a__pdf=scanned(photo(1200, 1600)))
        for limit, code in (('300KB', 0), ('5KB', 1)):
            found, said = self.run_it('make', path, '--limit', limit, '-o', self.dir / 'a.pdf')
            self.assertEqual(found, code, said)
        self.assertIn('--split parts', said)

    def test_passwords_from_a_spreadsheet(self):
        path = self.folder('in')
        shutil.copy(SAMPLES / 'awkward' / 'Locked reference (password is sample).pdf', path / 'locked.pdf')
        (self.dir / 'pw.csv').write_text('locked.pdf;sample\n', encoding='utf-8')
        self.assertEqual(self.run_it('make', path, '--passwords', self.dir / 'pw.csv', '-o', self.dir / 'a.pdf')[0], 0)

    def test_zips_are_opened_up(self):
        path, b = self.folder('in'), io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('docs/one.pdf', typed(['One']))
            z.writestr('__MACOSX/docs/._one.pdf', b'junk')
            z.writestr('two.txt', 'Two')
        (path / 'all.zip').write_bytes(b.getvalue())
        self.assertEqual(self.run_it('make', path, '-o', self.dir / 'a.pdf')[0], 0)
        self.assertEqual([p.extract_text().strip() for p in PdfReader(self.dir / 'a.pdf').pages], ['One', 'Two'])

    def test_nothing_of_yours_is_written_over(self):
        path = self.folder('in', mine__pdf=typed(['Mine']))
        before = (path / 'mine.pdf').read_bytes()
        code, said = self.run_it('make', path, '-o', path / 'mine.pdf')
        self.assertEqual((code, (path / 'mine.pdf').read_bytes()), (2, before))
        for _ in range(2):                                  # a pack saved in the folder is not packed again
            self.assertEqual(self.run_it('make', path, '-o', path / 'pack.pdf', '--note')[0], 0)
        self.assertEqual(len(PdfReader(path / 'pack.pdf').pages), 1)

    def test_asked_wrongly(self):
        path = self.folder('in', a__pdf=typed(['a']))
        for args in (['make', self.dir / 'nowhere'], ['make', self.folder('bare')], ['make', path, '--set', 'shoe size=9'], ['make', path, '--limit', 'lots'], ['make', path, '--ask', self.dir / 'no.txt'], ['check', path / 'a.pdf'], ['batch', path], []):
            self.assertEqual(self.run_it(*args)[0], 2, args)


class Check(Commands):
    def judge(self, data, ask, *more, name='file.pdf'):
        (self.dir / name).write_bytes(data)
        return self.run_it('check', self.dir / name, '--ask-text', ask, *more)

    def test_a_pack_of_our_own(self):
        self.run_it('make', self.applicant('in'), '-o', self.dir, *WHO)
        code, said = self.run_it('check', self.dir / 'Malinova_Tereza_204417.pdf', '--ask', SAMPLES / 'what-they-asked-for.txt', *WHO)
        self.assertEqual(code, 0, said)
        for words in ('Numbered 1 to 8, bottom centre.', 'CV: seems to start on page 4.', 'It is called Malinova_Tereza_204417.pdf.', 'seem to run in the order they gave', 'Nothing in it goes against'):
            self.assertIn(words, said)
        _, said = self.judge(typed(['Curriculum vitae'], ['Passport']), 'Send these in this order: passport, CV.')
        self.assertIn('Check the documents run in the order', said)

    def test_what_is_wrong_is_found(self):
        code, said = self.judge(typed(['Jan Novak'], ['Two'], size=(612, 792)), 'A4, numbered, at most 1 page, with bookmarks and a contents page. Do not include your name. Call it Surname_CV.pdf.', '--set', 'surname=Novak', '--set', 'firstname=Jan')
        self.assertEqual(code, 1)
        for words in ('Pages 1 and 2 are another size.', 'No run of page numbers', '2 pages, which is 1 too many.', 'no bookmarks', 'No contents page', 'The name is on page 1.', 'They asked for Novak_CV.pdf.'):
            self.assertIn(words, said)

    def test_numbers_in_the_wrong_corner(self):
        def at(y):
            return typed(*([f'Body {i}', *[' '] * y, str(i)] for i in range(1, 4)))
        self.assertIn('They asked for the top right.', self.judge(at(33), 'Number the pages at the top right')[1])
        self.assertEqual(self.judge(at(33), 'Number the pages at the bottom left')[0], 0)

    def test_numbers_sharing_a_line_with_something_else(self):
        data = typed(*([f'Body {i}', *[' '] * 33, f'Case 12/B    Page {i} of 3'] for i in range(1, 4)))
        self.assertIn('Numbered 1 to 3, bottom.', self.judge(data, 'Number the pages')[1])
        self.assertEqual(self.judge(typed(*([f'Body {i}', 'Case 12/B'] for i in range(1, 4))), 'Number the pages')[0], 1)

    def test_scans_are_left_for_a_person(self):
        code, said = self.judge(scanned(writing()), 'Please number every page. Send your passport and CV.')
        self.assertEqual(code, 0)
        self.assertIn('numbers there cannot be read', said)

    def test_colour_and_sharpness(self):
        code, said = self.judge(scanned(writing(), photo()), 'greyscale, 300 dpi')
        self.assertEqual(code, 1)
        self.assertIn('There is colour in the pictures on page 2.', said)
        self.assertIn('At least one scan is only 109 dpi.', said)

    def test_locked(self):
        data = (SAMPLES / 'awkward' / 'Locked reference (password is sample).pdf').read_bytes()
        self.assertIn('needs a password', self.judge(data, 'No passwords')[1])
        self.assertEqual(self.judge(data, 'No passwords', '--password', 'sample')[0], 1)
        self.assertEqual(self.judge(data, 'One PDF', '--password', 'sample')[0], 0)


class Batch(Commands):
    def test_a_folder_each(self):
        parent = self.dir / 'people'
        self.applicant('people/Malinová, Tereza')
        self.folder('people/Jan Novak', cv__pdf=typed(['Curriculum vitae']), scan__jpg=saved(photo(300, 400), 'JPEG'), transcript__pdf=b'')
        (parent / 'request.txt').write_text(REQUEST + ' Send them by 14 January 2027.', encoding='utf-8')
        (parent / 'people.csv').write_bytes('Last name;First name(s);Application no.;E-mail\nMalinová;Tereza;204417;t@example.org\nNovák;Jan;9;jan@example.org\nOkoro;Ada;10;ada@example.org\n'.encode('cp1250'))
        code, said = self.run_it('batch', parent, '-o', self.dir / 'packs', '--people', parent / 'people.csv')
        self.assertEqual(code, 1)
        self.assertIn('1 of 3 packs are complete.', said)
        with open(self.dir / 'packs' / 'summary.csv', encoding='utf-8-sig', newline='') as f:
            rows = {r['Folder']: r for r in csv.DictReader(f)}
        self.assertEqual({k: r['State'] for k, r in rows.items()}, {'Malinová, Tereza': 'complete', 'Jan Novak': 'missing something', 'Ada Okoro': 'nothing sent'})
        self.assertEqual(rows['Jan Novak']['Missing'], 'Degree transcript; Degree certificate; English language certificate; References (2 of them)')
        self.assertEqual(rows['Malinová, Tereza']['Saved as'], 'Malinova_Tereza_204417.pdf')
        messages = (self.dir / 'packs' / 'messages.txt').read_text(encoding='utf-8')
        for words in ('To: jan@example.org', 'Dear Jan,', '"transcript.pdf" arrived empty', 'We could not tell what scan.jpg is.', 'Please send them by 14 January 2027.', 'Dear Ada,', 'We have not received anything from you yet.'):
            self.assertIn(words, messages)
        self.assertNotIn('t@example.org', messages)
        page = (self.dir / 'packs' / 'summary.html').read_text(encoding='utf-8')
        self.assertIn('href="Malinova_Tereza_204417.pdf"', page)
        self.assertNotIn('http', page.replace('http-equiv', ''))

    def test_folder_names_are_enough(self):
        for name, data in (('Novak, Jan', 'CV one'), ('Ada Okoro', 'CV two')):
            self.folder(f'people/{name}', cv__pdf=typed([data]))
        code, said = self.run_it('batch', self.dir / 'people', '--ask-text', 'Send your CV as one PDF called Surname_Firstname.pdf', '-o', self.dir / 'packs')
        self.assertEqual(code, 0, said)
        self.assertEqual(sorted(p.name for p in (self.dir / 'packs').glob('*.pdf')), ['Novak_Jan.pdf', 'Okoro_Ada.pdf'])
        self.assertIn('All 2 packs are complete', said)
        self.assertIn('Nobody needs chasing', (self.dir / 'packs' / 'messages.txt').read_text(encoding='utf-8'))

    def test_folders_and_the_list_do_not_quite_agree(self):
        for name in ('tom', 'Ada Okoro', 'sam', 'misc'):
            self.folder(f'people/{name}', cv__pdf=typed([f'Curriculum vitae {name}']))
        (self.dir / 'people' / 'people.csv').write_text('Name,Email\n"White, Tom",tom@example.org\n"Okoro, Ada",ada@example.org\n"Black, Sam",sb@example.org\n"Grey, Sam",sg@example.org\n', encoding='utf-8')
        code, said = self.run_it('batch', self.dir / 'people', '--ask-text', 'Send your CV as one PDF.', '-o', self.dir / 'packs')
        self.assertEqual(code, 1)
        self.assertIn('2 of 4 packs are complete. Not counted, because nobody in the list matches: misc and sam.', said)               # two Sams, so "sam" could be either and is not guessed
        for name in ('sam', 'misc'):
            self.assertIn(f'{name}: This folder matches nobody in the list of people.', said)
        for name in ('Sam Black', 'Sam Grey'):
            self.assertIn(f'{name}: In the list of people, but there is no folder for them.', said)
        messages = (self.dir / 'packs' / 'messages.txt').read_text(encoding='utf-8')
        self.assertTrue(messages.startswith('Before you send these: nobody in the list of people matches misc and sam, and there is no folder for Sam Black and Sam Grey.'))
        self.assertNotIn('tom@example.org', messages)
        self.assertIn('matches nobody in the list', (self.dir / 'packs' / 'summary.csv').read_text(encoding='utf-8'))

    def test_reading_names(self):
        for text, want in (('Malinová, Tereza', ('Malinová', 'Tereza')), ('Ada Grace Okoro', ('Okoro', 'Ada Grace')), ('Ng_Li_204417', ('Ng', 'Li')), ('Li Ng_204417_assignsubmission_file_', ('Ng', 'Li')), ('Novak', ('Novak', None))):
            found = pack.split_name(text)
            self.assertEqual((found.get('surname'), found.get('firstname')), want)
        self.assertEqual(pack.split_name('Ng_Li_204417')['id'], '204417')


class Watch(Commands):
    def test_once(self):
        code, said = self.run_it('watch', self.folder('in', a__pdf=typed(['One'])), '-o', self.dir / 'a.pdf', '--once', '--every', '0.05')
        self.assertEqual(code, 0, said)
        self.assertIn('Starting with 1 file.', said)
        (self.folder('bare') / 'request.txt').write_text(REQUEST, encoding='utf-8')
        for asked in ([], ['--ask', self.dir / 'bare' / 'request.txt']):
            code, said = self.run_it('watch', self.dir / 'bare', *asked, '-o', self.dir / 'b.pdf', '--once', '--every', '0.05')
            self.assertEqual((code, 'Starting with no files.' in said), (1, True), said)
        self.assertEqual(len(PdfReader(self.dir / 'a.pdf').pages), 1)

    def test_it_makes_the_pack_again_when_the_folder_changes(self):
        path = self.folder('in', a__pdf=typed(['One']))
        args = cli.parser().parse_args(['watch', str(path), '-o', str(path / 'pack.pdf'), '--every', '0.05'])
        stop = threading.Event()

        def wait(seconds):
            if stop.is_set():
                raise KeyboardInterrupt
            time.sleep(seconds / 2)

        def pages():
            for _ in range(200):
                time.sleep(0.05)
                with contextlib.suppress(Exception):
                    yield len(PdfReader(path / 'pack.pdf').pages)
        with contextlib.redirect_stdout(io.StringIO()) as out, unittest.mock.patch.object(cli, 'time', unittest.mock.Mock(sleep=wait, strftime=time.strftime)):
            watcher = threading.Thread(target=cli.do_watch, args=(args,))
            watcher.start()
            seen = [next((n for n in pages() if n == 1), 0)]
            (path / 'b.pdf').write_bytes(typed(['Two'], ['Three']))
            seen.append(next((n for n in pages() if n == 3), 0))
            (path / 'a.pdf').unlink()
            seen.append(next((n for n in pages() if n == 2), 0))
            stop.set()
            watcher.join(10)
        self.assertEqual(seen, [1, 3, 2])
        self.assertIn('new: b.pdf', out.getvalue())
        self.assertIn('gone: a.pdf', out.getvalue())


class Ask(Commands):
    def test_what_was_understood(self):
        code, said = self.run_it('ask', SAMPLES / 'what-they-asked-for.txt')
        self.assertEqual(code, 0)
        for words in ('3. CV (2 pages at most)', '5. References (2 of them)', 'No more than 1 MB.', 'surname, first name, application number'):
            self.assertIn(words, said)

    def test_a_request_kept_in_a_pdf(self):
        (self.dir / 'ask.pdf').write_bytes(typed(['Please send your passport and two payslips', 'as a single PDF under 2 MB.']))
        self.assertIn('2. Payslips (2 of them)', self.run_it('ask', self.dir / 'ask.pdf')[1])

    def test_nothing_in_it(self):
        self.assertEqual(self.run_it('ask', self.folder('x', a__txt='See you on Tuesday.') / 'a.txt')[0], 1)


if __name__ == '__main__':
    unittest.main()
