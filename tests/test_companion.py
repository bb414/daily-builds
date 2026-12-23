"""The companion's commands, end to end, on the sample files in a temporary folder.

Sending is tested against small mail servers that live inside this file, so
nothing ever leaves the computer.
"""
import base64
import contextlib
import email
import email.policy
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'companion'))

from yournamehere import cli, post, run as model  # noqa: E402
from yournamehere.word import docx_paragraphs  # noqa: E402

try:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject, RectangleObject, TextStringObject
except ImportError:
    PdfReader = None

SAMPLES = ROOT / 'samples'
CUP = str(SAMPLES / 'winter-case-cup-run.json')
SUBS = str(SAMPLES / 'more' / 'rugby-subs-owed.csv')
FROM = 'Fernhill Society <society@fernhill.example>'
needs_pypdf = unittest.skipUnless(PdfReader, 'pypdf is not installed')


class CompanionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        old = os.getcwd()
        os.chdir(self.folder)
        self.addCleanup(os.chdir, old)

    def run_cli(self, *args, code=0):
        """Run a command in this process and return what it printed."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = cli.main([str(a) for a in args])
        text = out.getvalue() + err.getvalue()
        self.assertEqual(got, code, text)
        self.assertNotIn('\u2014', text)
        return text

    def files(self, folder):
        return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob('*') if p.is_file())

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        return path


@needs_pypdf
class Check(CompanionTest):
    def test_says_who_is_in_and_why_not(self):
        text = self.run_cli('check', CUP)
        self.assertIn('42 rows, 40 in, 2 held back', text)
        self.assertIn('The list is comma-separated text, UTF-8 with byte order mark, with its headings in row 1', text)
        self.assertIn('Row 2, Test Test: looks like someone testing the form', text)
        self.assertIn('First name                 from  first word of Full name', text)
        self.assertIn('To check: No email address', text)
        self.run_cli('check', CUP, '--strict', code=1)

    def test_unmatched_field_fails_until_it_is_joined(self):
        self.write('mail.txt', 'Subject: Hello\n\nDear {{Nickname of choice}}')
        args = ['check', '--list', SAMPLES / 'winter-case-cup-signups.csv', '--template', 'mail.txt']
        text = self.run_cli(*args, code=1)
        self.assertIn('NO COLUMN', text)
        self.assertIn('--join "Nickname of choice=COLUMN"', text)
        self.run_cli(*args, '--join', 'nickname of choice=team name')
        self.run_cli(*args, '--text', 'Nickname of choice=friend')
        self.assertIn('no column called Nope', self.run_cli(*args, '--join', 'x=Nope', code=2))

    def test_json(self):
        answer = json.loads(self.run_cli('check', CUP, '--json'))
        self.assertEqual((answer['ok'], answer['counts']['included'], len(answer['people'])), (True, 40, 42))
        self.assertEqual(len(answer['proofread']), 3)


@needs_pypdf
class Make(CompanionTest):
    def test_names_and_layout_match_the_app(self):
        self.run_cli('make', CUP, '--out', 'cup')
        files = self.files('cup')
        self.assertEqual(len(files), 40 + 40 + 2 + 39 + 1)
        for want in ('certificates/Tereza Dvořáková - certificate.pdf', 'results letters/Marcus Adeyemi - results letter.docx', 'Everyone - certificates.pdf',
                     'Everyone - results letters.docx', 'Email drafts/Priya Raman.eml', 'Merge log.csv'):
            self.assertIn(want, files)
        letter = '\n'.join(docx_paragraphs(Path('cup/results letters/Tereza Dvořáková - results letter.docx').read_bytes()))
        self.assertIn('Dear Tereza,', letter)
        self.assertIn('7 December 2026', letter)
        draft = email.message_from_bytes(Path('cup/Email drafts/Tereza Dvořáková.eml').read_bytes(), policy=email.policy.default)
        self.assertEqual((draft['X-Unsent'], draft['Subject']), ('1', 'Your Winter Case Cup certificate, Tereza'))
        self.assertEqual(draft['To'].addresses[0].display_name, 'Tereza Dvořáková')
        self.assertEqual([a.get_filename() for a in draft.iter_attachments()], ['Tereza Dvořáková - certificate.pdf', 'Tereza Dvořáková - results letter.docx'])
        attached = next(draft.iter_attachments()).get_payload(decode=True)
        self.assertEqual(attached, Path('cup/certificates/Tereza Dvořáková - certificate.pdf').read_bytes())
        self.assertIn('already has files in it', self.run_cli('make', CUP, '--out', 'cup', code=2))

    def test_combined_pdf(self):
        self.run_cli('make', CUP, '--out', 'cup', '--only', 'combined', '--text', 'Team name=Žluťoučký kůň, Łódź')
        self.assertEqual(self.files('cup'), ['Everyone - certificates.pdf', 'Everyone - results letters.docx', 'Merge log.csv'])
        path = Path('cup/Everyone - certificates.pdf')
        pdf = PdfReader(path)
        self.assertEqual(len(pdf.pages), 40)
        self.assertEqual(pdf.metadata.title, 'Winter Case Cup run: certificates')
        text = [p.extract_text() for p in pdf.pages]
        self.assertNotIn('certificate.pdf', Path('cup/Merge log.csv').read_text(encoding='utf-8'), 'nobody was given a file of their own')
        self.assertIn('Tereza Dvořáková', text[1])
        self.assertIn('Łukasz Wiśniewski', text[7])
        self.assertIn('Christopher Lam', text[6])
        self.assertIn('WCC26-040', text[39])
        self.assertTrue(all('Žluťoučký kůň, Łódź' in t and 'Certificate of participation' in t for t in text))
        self.assertEqual(path.read_bytes().count(b'/FontFile2'), 2, 'each font belongs in the file once')

    def test_zip_only_and_tidied(self):
        self.run_cli('make', CUP, '--zip', '--only', 'emails', '--tidied', '--from', FROM, '--date', '1/2/2027')
        with zipfile.ZipFile('Winter Case Cup run merged 2027-02-01.zip') as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            self.assertIn('From: Fernhill Society <society@fernhill.example>', z.read('Email drafts/Priya Raman.eml').decode())
        self.assertEqual(sum(n.startswith('Email drafts/') for n in names), 39)
        self.assertEqual(sorted(n for n in names if '/' not in n), ['Merge log.csv', 'Tidied list.csv'])

    def test_a_projects_own_choices_are_kept(self):
        def pack(path):
            return base64.b64encode((SAMPLES / path).read_bytes()).decode()
        spec = json.loads(Path(CUP).read_text(encoding='utf-8'))
        project = {
            'app': 'your-name-here', 'version': 1, 'list': {'name': 'winter-case-cup-signups.csv', 'data': pack('winter-case-cup-signups.csv')},
            'templates': [{'name': 'certificate.pdf', 'kind': 'pdf', 'label': 'award', 'use': True, 'data': pack('certificate.pdf'), 'boxes': spec['templates'][0]['boxes'], 'flatten': True},
                          {'name': 'results-letter.docx', 'kind': 'docx', 'label': 'letter', 'use': False, 'data': pack('results-letter.docx')},
                          {'name': 'mail.txt', 'kind': 'email', 'label': 'mail', 'use': True, 'data': None, 'email': {'subject': 'Hi {{First name}}', 'text': 'Well done {{Name}}', 'to': '', 'cc': '', 'bcc': '', 'replyTo': '', 'html': '<p>{{Name}}</p>'}}],
            'settings': {'date': '2026-12-07', 'layout': 'by-person', 'pattern': '{{Number:00}} {{Document}}'}, 'include': {'1': False}, 'edits': {'4': {'Full name': 'Tereza Nová'}}, 'overrides': {}, 'fonts': []}
        self.write('saved project.json', json.dumps(project))
        self.run_cli('make', 'saved project.json', '--out', 'p')
        files = self.files('p')
        self.assertIn('Tereza Nová/01 award.pdf', files)
        self.assertFalse([f for f in files if 'Priya' in f or 'letter' in f])
        self.assertIn('Tereza Nová', PdfReader('p/Everyone - awards.pdf').pages[0].extract_text())
        self.assertIn(b'text/html', Path('p/Email drafts/Tereza Nová.eml').read_bytes())

    def test_rows_joined_new_since_and_own_files(self):
        self.write('mail.txt', 'Subject: Your bill\n\n{{each}} {{Item}}: {{Amount}}\nTotal {{Total Amount}}')
        for name in ('Jo Harcastle invoice.pdf', 'sandhu_ravi.pdf', 'somebody else.pdf'):
            self.write('invoices/' + name, b'%PDF-1.4 ' + name.encode())
        self.write('terms.txt', 'The terms')
        args = ['--list', SUBS, '--template', 'mail.txt', '--template', SAMPLES / 'more/subs-reminder.docx']
        text = self.run_cli('make', *args, '--group-by', 'player', '--attach-from', 'invoices', '--attach', 'terms.txt', '--out', 'one')
        self.assertIn('2 people matched to a file', text)
        self.assertIn('Not used: somebody else.pdf (fits nobody in this list)', text)
        draft = email.message_from_bytes(Path('one/Email drafts/Jo Harcastle.eml').read_bytes(), policy=email.policy.default)
        self.assertEqual([a.get_filename() for a in draft.iter_attachments()], ['Jo Harcastle - subs reminder.docx', 'Jo Harcastle invoice.pdf', 'terms.txt'])
        body = draft.get_body().get_content()
        self.assertIn('Annual subscription: £65.00', body)
        self.assertIn('Total £193.00', body)
        self.write('later.csv', Path(SUBS).read_text(encoding='utf-8-sig') + 'Huw Merrick,huw@players.example,Socks,£5.00,1/12/2026\n')
        self.run_cli('make', '--list', 'later.csv', *args[2:], '--group-by', 'Player', '--new-since', 'one/Merge log.csv', '--out', 'two')
        self.assertEqual([f for f in self.files('two') if f.startswith('Email')], ['Email drafts/Huw Merrick.eml'])

    def test_nothing_writes_over_anything(self):
        """Two people with one name, two templates with one name, and two emails: the last email is the one that goes."""
        self.write('people.csv', "Name,Email\nAda O'Neill,a@x.example\nAda O'Neill,b@x.example\n")
        for name, words in (('one.txt', 'Subject: First\n\nx'), ('two.txt', 'Subject: Second {{oops\n\nx')):
            self.write(name, words)
        letter = (SAMPLES / 'more/subs-reminder.docx').read_bytes()
        self.write('a/letter.docx', letter)
        self.write('b/letter.docx', letter)
        text = self.run_cli('make', '--list', 'people.csv', '--template', 'a/letter.docx', '--template', 'b/letter.docx', '--template', 'one.txt', '--template', 'two.txt', '--out', 'out',
                            *(x for f in ('Item', 'Due', 'Amount', 'Total Amount') for x in ('--text', f + '=x')))
        self.assertEqual(self.files('out'), ["Email drafts/Ada O'Neill 2.eml", "Email drafts/Ada O'Neill.eml", 'Everyone - letter 2s.docx', 'Everyone - letters.docx', 'Merge log.csv',
                                             "letter 2s/Ada O'Neill - letter 2 2.docx", "letter 2s/Ada O'Neill - letter 2.docx", "letters/Ada O'Neill - letter 2.docx", "letters/Ada O'Neill - letter.docx"])
        self.assertIn('Subject: Second', Path("out/Email drafts/Ada O'Neill.eml").read_text(encoding='utf-8'))
        self.assertIn('email still says {{oops', text)

    def test_labels_and_slides(self):
        self.run_cli('make', '--list', SAMPLES / 'awkward/sponsors-semicolons-windows-1252.csv', '--template', SAMPLES / 'awkward/envelope-labels-14-per-sheet.docx',
                     '--template', SAMPLES / 'more/name-badge.pptx', '--text', 'Team name=Sponsor', '--out', 'out')
        files = self.files('out')
        self.assertIn('envelope labels 14 per sheet - 1 sheet.docx', files)
        self.assertIn('name badges/Étienne Rousseau - name badge.pptx', files)
        with zipfile.ZipFile('out/Everyone - name badges.pptx') as z:
            self.assertEqual(len([n for n in z.namelist() if re.fullmatch(r'ppt/slides/[^/]+\.xml', n)]), 8)

    @unittest.skipUnless(shutil.which('soffice') or shutil.which('libreoffice'), 'LibreOffice is not installed')
    def test_libreoffice_pdfs(self):
        self.write('mail.txt', 'Subject: Your bill\n\nAttached.')
        self.run_cli('make', '--list', SUBS, '--template', SAMPLES / 'more/subs-reminder.docx', '--template', 'mail.txt', '--pdf', '--out', 'out')
        files = self.files('out')
        for want in ('subs reminders/Jo Harcastle - subs reminder.docx', 'subs reminders/Jo Harcastle - subs reminder.pdf', 'Everyone - subs reminders.pdf'):
            self.assertIn(want, files)
        self.assertIn('£193.00', PdfReader('out/subs reminders/Jo Harcastle - subs reminder.pdf').pages[0].extract_text())
        self.assertEqual(len(PdfReader('out/Everyone - subs reminders.pdf').pages), 5)
        draft = email.message_from_bytes(Path('out/Email drafts/Jo Harcastle.eml').read_bytes(), policy=email.policy.default)
        self.assertEqual([a.get_filename() for a in draft.iter_attachments()], ['Jo Harcastle - subs reminder.pdf'])

    def test_no_libreoffice_is_said_plainly(self):
        which = shutil.which
        shutil.which = lambda name: None
        self.addCleanup(setattr, shutil, 'which', which)
        if not Path('/Applications/LibreOffice.app').exists():
            self.assertIn('needs LibreOffice', self.run_cli('make', '--list', SUBS, '--template', SAMPLES / 'more/subs-reminder.docx', '--pdf', code=2))


@needs_pypdf
class Forms(CompanionTest):
    FORM = SAMPLES / 'awkward' / 'certificate-with-form-fields.pdf'

    def make(self, flatten):
        self.write('run.json', json.dumps({'app': 'your-name-here', 'kind': 'run', 'list': 'people.csv', 'templates': [{'file': 'form.pdf', 'label': 'award', 'flatten': flatten}]}))
        self.write('people.csv', 'Full name,Team name,Round reached\nŽofie Łoś,Příliš žluťoučký,Final\nBob Marley,Wailers,Semi-final\n')
        shutil.copy(self.FORM, 'form.pdf')
        self.run_cli('make', 'run.json', '--out', f'out-{flatten}')
        return PdfReader(f'out-{flatten}/awards/Žofie Łoś - award.pdf'), PdfReader(f'out-{flatten}/Everyone - awards.pdf')

    def test_filled_and_flattened(self):
        own, everyone = self.make(True)
        text = own.pages[0].extract_text()
        for want in ('Žofie Łoś', 'Příliš žluťoučký', 'Final'):
            self.assertIn(want, text)
        self.assertFalse(own.get_fields())
        self.assertNotIn('/Annots', own.pages[0])
        self.assertIn('Bob Marley', everyone.pages[1].extract_text())

    def test_kept_fillable(self):
        own, everyone = self.make(False)
        self.assertEqual(own.get_fields()['Full name']['/V'], 'Žofie Łoś')
        looks = [a.get_object()['/AP']['/N'].get_data() for a in own.pages[0]['/Annots']]
        self.assertTrue(all(b'Tf' in look for look in looks))
        self.assertIn('Žofie Łoś', everyone.pages[0].extract_text(), 'the file for printing is always flat')

    def test_choices(self):
        """A drop-down and radio buttons take one of the form's own choices, however it was typed; anything else is warned about."""
        writer = PdfWriter()
        page = writer.add_blank_page(300, 200)

        def widget(y, **more):
            return writer._add_object(DictionaryObject({NameObject('/Subtype'): NameObject('/Widget'), NameObject('/Rect'): ArrayObject(map(FloatObject, (20, y, 120, y + 16))),
                                                        **{NameObject('/' + k): v for k, v in more.items()}}))

        def button(name):
            mark = DecodedStreamObject()
            mark.set_data(b'0 0 9 9 re f')
            mark.update({NameObject('/Subtype'): NameObject('/Form'), NameObject('/BBox'): ArrayObject(map(FloatObject, (0, 0, 9, 9)))})
            return widget({'S': 60, 'M': 90}[name], Parent=group, AS=NameObject('/Off'), AP=DictionaryObject({NameObject('/N'): DictionaryObject({NameObject('/' + name): writer._add_object(mark)})}))
        kit = widget(20, FT=NameObject('/Ch'), Ff=NumberObject(1 << 17), T=TextStringObject('Kit'), Opt=ArrayObject([TextStringObject('Home shirt'), TextStringObject('Away')]), DA=TextStringObject('/Helv 10 Tf 0 g'))
        group = writer._add_object(DictionaryObject({NameObject('/FT'): NameObject('/Btn'), NameObject('/Ff'): NumberObject(1 << 15), NameObject('/T'): TextStringObject('Size')}))
        kids = ArrayObject([button('S'), button('M')])
        group.get_object()[NameObject('/Kids')] = kids
        page[NameObject('/Annots')] = ArrayObject([kit, *kids])
        writer.root_object[NameObject('/AcroForm')] = DictionaryObject({NameObject('/Fields'): ArrayObject([kit, group])})
        writer.write('kit.pdf')
        self.write('people.csv', 'Name,Kit,Size\nAda Low,HOME SHIRT,m\nBob Lee,Third,XXL\n')
        self.write('run.json', json.dumps({'app': 'your-name-here', 'kind': 'run', 'list': 'people.csv', 'templates': [{'file': 'kit.pdf', 'flatten': False}]}))
        text = self.run_cli('check', 'run.json')
        for want in ('“Third” is not one of the choices for Kit', '“XXL” is not one of the choices for Size'):
            self.assertIn(want, text)
        self.run_cli('make', 'run.json', '--out', 'out')
        ada, bob = (PdfReader(f'out/kits/{n} - kit.pdf') for n in ('Ada Low', 'Bob Lee'))
        self.assertEqual([ada.get_fields()[k].get('/V') for k in ('Kit', 'Size')], ['Home shirt', '/M'])
        self.assertEqual([a.get_object().get('/AS') for a in ada.pages[0]['/Annots']][1:], ['/Off', '/M'])
        self.assertFalse([bob.get_fields()[k].get('/V') for k in ('Kit', 'Size') if bob.get_fields()[k].get('/V')])

    def test_turned_page(self):
        """Text on a page turned a quarter must read upright as the page is shown."""
        writer = PdfWriter(clone_from=SAMPLES / 'certificate.pdf')
        writer.pages[0].rotate(90)
        writer.write('turned.pdf')
        self.write('boxes.json', json.dumps([{'x': 50, 'y': 700, 'w': 300, 'h': 40, 'text': '{{Name}}', 'font': 'helvetica', 'size': 20}]))
        self.run_cli('make', '--list', SUBS, '--group-by', 'Player', '--template', 'turned.pdf', '--box', 'boxes.json', '--only', 'combined', '--out', 'out')
        found = {}
        PdfReader('out/Everyone - turneds.pdf').pages[0].extract_text(visitor_text=lambda text, cm, tm, font, size: found.update({text.strip(): tm}))
        a, b, c, d, x, y = found['Jo Harcastle']
        self.assertEqual((round(a), round(b), round(c), round(d), round(y)), (0, 1, -1, 0, 50))
        self.assertLess(x, 841.89 - 700)

    def test_page_that_shows_part_of_a_sheet(self):
        """Boxes are placed on what the page shows, which can start away from the corner of the sheet."""
        writer = PdfWriter(clone_from=SAMPLES / 'certificate.pdf')
        writer.pages[0].cropbox = RectangleObject((40, 30, 800, 560))
        writer.write('cropped.pdf')
        self.write('boxes.json', json.dumps([{'x': 50, 'y': 100, 'w': 300, 'h': 40, 'text': '{{Name}}\u2009\ufffd!', 'font': 'helvetica', 'size': 20}]))
        self.run_cli('make', '--list', SUBS, '--group-by', 'Player', '--template', 'cropped.pdf', '--box', 'boxes.json', '--out', 'out')
        found = {}
        PdfReader('out/croppeds/Jo Harcastle - cropped.pdf').pages[0].extract_text(visitor_text=lambda text, cm, tm, font, size: found.update({text.strip(): tm}))
        self.assertEqual(round(found['Jo Harcastle !'][4]), 90)

    def test_fields_too_short_or_joined_to_nothing(self):
        """Text over a field's limit is warned about; a field no column fills keeps what the form says."""
        writer = PdfWriter(clone_from=self.FORM)
        for a in writer.pages[0]['/Annots']:
            field = a.get_object()
            if field['/T'] == 'Team name':
                field[NameObject('/MaxLen')] = NumberObject(6)
            if field['/T'] == 'Round reached':
                field[NameObject('/V')] = TextStringObject('Already here')
        writer.write('form.pdf')
        self.write('people.csv', 'Full name,Team name,Email\nAda Low,Wailers,a@x.org\n???,Band,b@x.org\n')
        self.write('run.json', json.dumps({'app': 'your-name-here', 'kind': 'run', 'list': 'people.csv', 'templates': [{'file': 'form.pdf', 'label': 'award'}], 'settings': {'layout': 'by-person'}}))
        self.assertIn('“Wailers” is longer than the 6 letters the form allows for Team name', self.run_cli('check', 'run.json'))
        self.run_cli('make', 'run.json', '--out', 'out')
        text = PdfReader('out/Ada Low/Ada Low - award.pdf').pages[0].extract_text()
        self.assertIn('Ada Low', text)
        self.assertIn('Already here', text)
        self.assertNotIn('Wailers', text)
        self.assertTrue([f for f in self.files('out') if f.startswith('Person 2/')])

    def test_locked_pdf(self):
        writer = PdfWriter(clone_from=SAMPLES / 'certificate.pdf')
        writer.encrypt('', 'owner', algorithm='RC4-128')
        writer.write('locked.pdf')
        self.assertIn('locked.pdf is locked', self.run_cli('check', '--list', SUBS, '--template', 'locked.pdf', code=2))


class Errors(CompanionTest):
    def test_a_plain_python_run(self):
        """As people start it, from inside the companion folder."""
        done = subprocess.run([sys.executable, '-m', 'yournamehere', 'check', 'nothing.json'], cwd=ROOT / 'companion', capture_output=True, text=True, encoding='utf-8')
        self.assertEqual((done.returncode, done.stderr), (2, 'Sorry: There is no file called nothing.json.\n'))

    def test_without_pypdf(self):
        code = "import sys; sys.modules['pypdf'] = None; from yournamehere.cli import main; sys.exit(main(sys.argv[1:]))"
        def go(*args):
            return subprocess.run([sys.executable, '-c', code, *map(str, args)], cwd=ROOT / 'companion', capture_output=True, text=True, encoding='utf-8')
        done = go('check', CUP)
        self.assertEqual(done.returncode, 2)
        self.assertIn('pip install pypdf', done.stderr)
        self.assertNotIn('Traceback', done.stderr)
        self.assertEqual(go('check', '--list', SUBS, '--template', SAMPLES / 'more/subs-reminder.docx', '--group-by', 'Player').returncode, 0)

    def test_damaged_files_never_end_in_a_traceback(self):
        """Every kind of input, cut short and scrambled, gives an answer or a sentence."""
        kinds = [SAMPLES / p for p in ('certificate.pdf', 'results-letter.docx', 'more/name-badge.pptx', 'awkward/case-cup-results-with-title-rows.xlsx', 'winter-case-cup-signups.csv')]
        for path in kinds:
            data = path.read_bytes()
            for n, broken in enumerate((b'', data[:5], data[:len(data) // 3], data[:-40], data[:200] + data[260:], bytes(b ^ 0x15 if i % 97 == 0 else b for i, b in enumerate(data)))):
                name = f'broken-{n}{path.suffix}'
                self.write(name, broken)
                is_list = path.suffix in ('.xlsx', '.csv')
                with self.subTest(file=path.name, damage=n):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        code = cli.main(['check', '--list', name if is_list else SUBS, '--template', str(SAMPLES / 'certificate-email.txt') if is_list else name])
                    self.assertIn(code, (0, 1, 2), out.getvalue())

    def test_unsuitable_files(self):
        self.write('old.doc', 'x')
        self.write('notes.zip', 'x')
        self.write('bad.json', '{')
        self.write('other.json', '{"a": 1}')
        for args, want in ((['--list', SUBS, '--template', 'old.doc'], 'save it as .docx'), (['--list', SUBS, '--template', 'notes.zip'], 'cannot be used as a template'),
                           (['--list', SAMPLES / 'results-letter.docx', '--template', CUP], 'is a Word document'), (['bad.json'], 'not valid JSON'), (['other.json'], 'not a run file'),
                           (['--list', SUBS], 'at least one --template'), ([self.folder], 'is a folder')):
            self.assertIn(want, self.run_cli('check', *args, code=2))
        self.assertIn('is not a date', self.run_cli('check', '--list', SUBS, '--template', SAMPLES / 'more/subs-reminder.docx', '--date', 'soon', code=2))

    def test_no_long_dashes_in_the_package(self):
        for path in (ROOT / 'companion').rglob('*'):
            if path.suffix in ('.py', '.txt', '.md'):
                self.assertNotIn('\u2014', path.read_text(encoding='utf-8'), path.name)


# ---------------------------------------------------------------- sending

class FakeServer:
    """A mail server on a spare port of this computer, one connection at a time."""

    def __init__(self):
        self.socket = socket.create_server(('127.0.0.1', 0))
        self.port = self.socket.getsockname()[1]
        self.messages = []
        self.connections = 0
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                connection, _ = self.socket.accept()
            except OSError:
                return
            self.connections += 1
            with connection, connection.makefile('rb') as lines:
                try:
                    self.talk(lines, lambda s: connection.sendall(s.encode() + b'\r\n'))
                except OSError:
                    pass

    def close(self):
        self.socket.close()


class FakeSmtp(FakeServer):
    """hang_up: what to do with the nth message, 'before' it is handed over or 'after' it, without a word."""

    def __init__(self, hang_up=None, refuse=()):
        self.hang_up, self.refuse = dict(hang_up or {}), refuse
        self.seen = 0
        super().__init__()

    def talk(self, lines, say):
        say('220 ready')
        sender, to = None, []
        for line in lines:
            command = line.decode().strip()
            verb = command[:4].upper()
            if verb == 'EHLO':
                say('250-here\r\n250 AUTH PLAIN')
            elif verb == 'AUTH':
                say('235 fine' if base64.b64decode(command.split()[-1]) == b'\0me\0right' else '535 wrong password')
            elif verb == 'MAIL':
                sender, to = command[10:], []
                say('250 ok')
            elif verb == 'RCPT':
                address = command[8:].strip('<>')
                to.append(address)
                say('550 no such person' if address in self.refuse else '250 ok')
            elif verb == 'DATA':
                self.seen += 1
                if self.hang_up.get(self.seen) == 'before':
                    return
                say('354 go on')
                data = b''
                for part in lines:
                    if part == b'.\r\n':
                        break
                    data += part[1:] if part.startswith(b'.') else part
                self.messages.append((sender, to, data))
                if self.hang_up.get(self.seen) == 'after':
                    return
                say('250 taken')
            elif verb == 'QUIT':
                say('221 bye')
                return
            else:
                say('250 ok')


class FakeImap(FakeServer):
    def __init__(self, folders=('(\\HasNoChildren) "/" "INBOX"', '(\\HasNoChildren \\Drafts) "/" "[Mail]/Entw&APw-rfe"')):
        self.folders = folders
        super().__init__()

    def talk(self, lines, say):
        say('* OK ready')
        for line in lines:
            tag, _, command = line.decode().strip().partition(' ')
            verb = command.split(' ')[0].upper()
            if verb == 'CAPABILITY':
                say('* CAPABILITY IMAP4rev1')
            elif verb == 'LIST':
                for f in self.folders:
                    say('* LIST ' + f)
            elif verb == 'APPEND':
                say('+ go on')
                size = int(re.search(r'\{(\d+)\}$', command)[1])
                self.messages.append((command, lines.read(size)))
                lines.readline()
            elif verb == 'LOGOUT':
                say('* BYE')
            say(f'{tag} OK done')
            if verb == 'LOGOUT':
                return


@needs_pypdf
class Sending(CompanionTest):
    """Ten sponsors' worth of names is plenty: a short list, one of whom has no address."""

    def setUp(self):
        super().setUp()
        self.write('people.csv', 'Full name,Email\nŽofie Łoś,zofie@x.example\nBob Marley,bob@x.example\nCy Twombly,cy@x.example\nDee Dee,\nEve Lund,eve@x.example\n')
        self.write('mail.txt', 'Subject: Příliš, {{First name}}\nCc: copy@x.example\nBcc: hidden@x.example\nReply-To: Desk <desk@x.example>\n\nDear {{Name}},\n\n.\n.. Two dots start this line.\n')
        self.write('terms.txt', 'The terms')
        os.environ.pop('YNH_PASSWORD', None)
        self.addCleanup(os.environ.pop, 'YNH_PASSWORD', None)

    def server(self, kind, *args, **more):
        s = kind(*args, **more)
        self.addCleanup(s.close)
        return s

    def send(self, server, *more, code=0):
        return self.run_cli('send', '--list', 'people.csv', '--template', 'mail.txt', '--host', '127.0.0.1', '--port', server.port, '--tls', 'none', '--from', FROM, '--pause', '0', *more, code=code)

    def people(self, server):
        return [to[0] for _, to, _ in server.messages]

    def log(self):
        return [r['Result'] for r in post.SendLog('send log.csv').rows]

    def test_dry_run_sends_nothing(self):
        server = self.server(FakeSmtp)
        text = self.send(server, '--attach', 'terms.txt')
        for want in ('To: Žofie Łoś <zofie@x.example>', 'Subject: Příliš, Žofie', 'Dear Žofie Łoś,', 'Bcc: hidden@x.example', 'Attached: terms.txt', 'dry run: 4 emails shown, nothing sent'):
            self.assertIn(want, text)
        self.assertEqual((server.connections, Path('send log.csv').exists()), (0, False))

    def test_really_send(self):
        server = self.server(FakeSmtp)
        text = self.send(server, '--really-send', '--attach', 'terms.txt')
        self.assertIn('4 emails sent. The log is send log.csv.', text)
        sender, to, data = server.messages[0]
        self.assertEqual((sender, to), ('<society@fernhill.example>', ['zofie@x.example', 'copy@x.example', 'hidden@x.example']))
        msg = email.message_from_bytes(data, policy=email.policy.default)
        self.assertEqual((msg['Subject'], msg['Cc'], msg['Bcc'], msg['X-Unsent'], msg['Reply-To']), ('Příliš, Žofie', 'copy@x.example', None, None, 'Desk <desk@x.example>'))
        self.assertEqual(msg['To'].addresses[0].display_name, 'Žofie Łoś')
        self.assertTrue(msg['Date'].datetime and re.fullmatch(r'<.+@fernhill\.example>', msg['Message-ID']))
        self.assertIn('\n.\n.. Two dots', msg.get_body().get_content().replace('\r\n', '\n'))
        self.assertNotIn(b'hidden', data)
        done = model.read_log('send log.csv', Path('send log.csv').read_bytes())
        self.assertEqual((done['count'], done['emails'][0]), (4, 'zofie@x.example'))
        self.assertIn('nobody left', self.send(server, '--really-send'))
        self.assertEqual(len(server.messages), 4)

    def test_a_saved_draft_says_who_it_is_from(self):
        server = self.server(FakeSmtp)
        self.write('mail.eml', 'From: Ada <ada@fernhill.example>\nTo: old@x.example\nSubject: Hi\n\nDear {{Full name}}\n')
        self.run_cli('send', '--list', 'people.csv', '--template', 'mail.eml', '--host', '127.0.0.1', '--port', server.port, '--tls', 'none', '--limit', '1', '--really-send')
        self.assertEqual([(sender, to) for sender, to, _ in server.messages], [('<ada@fernhill.example>', ['zofie@x.example'])])

    def test_limit_then_carry_on(self):
        server = self.server(FakeSmtp)
        self.send(server, '--really-send', '--limit', '1')
        self.write('people.csv', Path('people.csv').read_text(encoding='utf-8').replace('Žofie Łoś', 'Žofie Łosová'))
        self.assertIn('1 person is already in send log.csv', self.send(server, '--really-send', '--limit', '2'))
        self.assertEqual(self.people(server), ['zofie@x.example', 'bob@x.example', 'cy@x.example'])

    def test_two_letters_to_one_address_are_both_sent_once(self):
        """Two children, one parent's address: neither letter may be lost or repeated."""
        self.write('people.csv', 'Full name,Invoice,Email\nAda Low,1,p@x.example\nBea Low,2,p@x.example\nAda Low,3,p@x.example\n')
        self.write('run.json', json.dumps({'app': 'your-name-here', 'kind': 'run', 'list': 'people.csv', 'templates': [{'file': 'mail.txt'}], 'settings': {'dropDuplicates': False}}))
        server = self.server(FakeSmtp)
        for _ in range(5):
            self.run_cli('send', 'run.json', '--host', '127.0.0.1', '--port', server.port, '--tls', 'none', '--from', FROM, '--pause', '0', '--limit', '1', '--really-send')
        self.assertEqual(len(server.messages), 3)

    def test_hang_up_before_the_message_is_tried_again(self):
        server = self.server(FakeSmtp, {2: 'before'})
        self.send(server, '--really-send')
        self.assertEqual(self.people(server), ['zofie@x.example', 'bob@x.example', 'cy@x.example', 'eve@x.example'])
        self.assertEqual((server.connections, self.log()), (2, ['sent'] * 4))

    def test_hang_up_after_the_message_is_never_sent_twice(self):
        """The server took the message and went away: nobody knows, so nobody gets a second one."""
        server = self.server(FakeSmtp, {2: 'after'})
        text = self.send(server, '--really-send', code=1)
        self.assertIn('Not sure about Bob Marley', text)
        self.assertEqual(self.log(), ['sent', 'unsure', 'sent', 'sent'])
        text = self.send(server, '--really-send')
        self.assertIn('Not known whether Bob Marley <bob@x.example> got theirs', text)
        self.assertEqual(self.people(server), ['zofie@x.example', 'bob@x.example', 'cy@x.example', 'eve@x.example'])

    def test_killed_in_the_middle(self):
        """The computer went off while a message was going out: the log ends in half a row."""
        server = self.server(FakeSmtp)
        self.send(server, '--really-send', '--limit', '1')
        with open('send log.csv', 'a', encoding='utf-8') as f:
            f.write('2026-12-23 09:00:00,Bob Marley,bob@x.example,"Příliš, Bo')
        self.send(server, '--really-send')
        self.assertEqual(self.people(server), ['zofie@x.example', 'cy@x.example', 'eve@x.example'])
        self.assertEqual(self.log(), ['sent', 'unsure', 'sent', 'sent'])
        self.assertEqual(model.read_log('log', Path('send log.csv').read_bytes())['count'], 3)

    def test_refusals(self):
        server = self.server(FakeSmtp, refuse=['bob@x.example'])
        self.assertIn('Failed for Bob Marley <bob@x.example>: 550 no such person', self.send(server, '--really-send', code=1))
        self.assertEqual(self.people(server), ['zofie@x.example', 'cy@x.example', 'eve@x.example'])
        server.refuse = []
        self.send(server, '--really-send')
        self.assertEqual(self.people(server)[-1], 'bob@x.example')

    def test_three_failures_in_a_row_stop_the_run(self):
        server = self.server(FakeSmtp, refuse=['copy@x.example'])
        self.assertIn('Stopped after three failures in a row, with 1 still to go', self.send(server, '--really-send', code=2))
        self.assertEqual((server.messages, self.log()), ([], ['failed'] * 3))

    def test_password(self):
        server = self.server(FakeSmtp)
        os.environ['YNH_PASSWORD'] = 'wrong'
        self.assertIn('did not accept the user name and password (wrong password)', self.send(server, '--really-send', '--user', 'me', code=2))
        self.assertEqual((server.messages, self.log()), ([], []))
        os.environ['YNH_PASSWORD'] = 'right'
        self.send(server, '--really-send', '--user', 'me')
        self.assertEqual(len(server.messages), 4)

    def test_unprotected_server_is_refused_unless_asked_for(self):
        server = self.server(FakeSmtp)
        self.assertIn('does not offer what was asked for', self.send(server, '--really-send', '--tls', 'starttls', code=2))

    def test_proofs_to_yourself(self):
        server = self.server(FakeSmtp)
        self.send(server, '--really-send', '--test-to', 'me@x.example')
        self.assertEqual([to for _, to, _ in server.messages], [['me@x.example']] * 3)
        self.assertFalse(Path('send log.csv').exists())

    def test_nothing_goes_out_with_a_blank_field_or_no_sender(self):
        server = self.server(FakeSmtp)
        self.assertIn('--from', self.run_cli('send', '--list', 'people.csv', '--template', 'mail.txt', '--host', 'x', '--really-send', code=2))
        self.write('mail.txt', 'Subject: Hi\n\n{{Favourite colour}}')
        self.assertIn('blank for everyone', self.send(server, '--really-send', code=2))
        self.assertEqual(server.connections, 0)

    def test_wrong_log(self):
        self.write('mine.csv', 'Colour,Size\nred,1\n')
        self.assertIn('is not a send log', self.send(self.server(FakeSmtp), '--log', 'mine.csv', code=2))

    def drafts(self, server, *more, code=0):
        os.environ['YNH_PASSWORD'] = 'x'
        return self.run_cli('drafts', '--list', 'people.csv', '--template', 'mail.txt', '--host', '127.0.0.1', '--port', server.port, '--tls', 'none', '--from', FROM, '--user', 'me', *more, code=code)

    def test_drafts(self):
        server = self.server(FakeImap)
        self.assertIn('nothing saved', self.drafts(server))
        self.assertEqual(server.connections, 0)
        self.drafts(server, '--really-save', '--limit', '3')
        self.drafts(server, '--really-save')
        self.assertEqual(len(server.messages), 4)
        command, data = server.messages[0]
        self.assertTrue(command.startswith('APPEND "[Mail]/Entw&APw-rfe" (\\Draft) "'), command)
        msg = email.message_from_bytes(data, policy=email.policy.default)
        self.assertEqual((msg['Subject'], msg['Bcc'], msg['X-Unsent']), ('Příliš, Žofie', 'hidden@x.example', None))

    def test_drafts_folder_by_name(self):
        server = self.server(FakeImap, ['() "/" "INBOX"'])
        self.assertIn('Name it with --folder. It has: INBOX', self.drafts(server, '--really-save', code=2))
        self.drafts(server, '--really-save', '--folder', 'Entwürfe & mehr', '--log', 'other.csv')
        self.assertTrue(server.messages[0][0].startswith('APPEND "Entw&APw-rfe &- mehr" '))


@needs_pypdf
class Season(CompanionTest):
    def test_every_list_and_a_summary(self):
        signups = (SAMPLES / 'winter-case-cup-signups.csv').read_text(encoding='utf-8-sig').splitlines(keepends=True)
        self.write('lists/01 October.csv', ''.join(signups[:6]))
        self.write('lists/02 <November>.csv', ''.join(signups[:1] + signups[10:14]))
        self.write('lists/03 empty.csv', '')
        self.write('lists/notes.txt', 'not a list')
        text = self.run_cli('season', 'lists', CUP, '--out', 'season', '--only', 'per-person', 'emails', '--join', 'Team name=team NAME', code=1)
        self.assertIn('01 October.csv: 4 people, 1 held back', text)
        self.assertIn('03 empty.csv: not made. 03 empty.csv is empty.', text)
        files = self.files('season')
        self.assertIn('01 October/certificates/Priya Raman - certificate.pdf', files)
        self.assertIn('02 November/Merge log.csv', files)
        page = Path('season/Season summary.html').read_text(encoding='utf-8')
        for want in ('8 people across 2 lists', 'Test Test', 'looks like someone testing the form', '02 &lt;November&gt;.csv', 'Priya Raman.eml', '03 empty.csv is empty'):
            self.assertIn(want, page)
        self.assertIsNone(re.search(r'(src|href)="(?!#)|url\(|@import|<script', page), 'the page must stand on its own')


if __name__ == '__main__':
    unittest.main()
