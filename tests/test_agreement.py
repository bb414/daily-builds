"""The browser app and the companion are written twice and have to decide the same things. This runs the
model inside app/index.html in Node.js and the companion in Python on the same questions, and compares.

    python -m unittest tests/test_agreement.py
"""
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / 'samples'
sys.path[:0] = [str(ROOT / 'companion'), str(ROOT / 'companion' / 'tests')]

from pypdf import PdfReader  # noqa: E402

from helpers import answer, drawn, photo, saved, writing  # noqa: E402
from onepdf import ask, build, files, give, pack, plan, shrink  # noqa: E402

REQUESTS = [
    (SAMPLES / 'what-they-asked-for.txt').read_text(encoding='utf-8'), '', '   \n\n ', 'Hello, see you on Tuesday.', 'One PDF.',
    'Please submit the following documents:\n1. Passport (photo page)\n2. Two recent payslips\n3. Proof of address (max 1 page)\n4) Bank statements for the last 3 months - no more than 10 pages\nAll files must be combined into one PDF under 5MB. Deadline: 14 January 2027.',
    'Upload, as separate PDFs, a CV (max. 2 sides), a personal statement (no more than 1 page of A4) and a writing sample. Each file must not exceed 500 KB. Name files SURNAME_FirstName_CV.pdf',
    'Send us your application by 5pm on Friday 12 December 2026. Attachments per email are limited to 20 MB in total. Please attach: a covering letter, your curriculum vitae and the names of two referees.',
    'The bundle must be a single PDF, paginated consecutively in the bottom right corner, with an index and bookmarks. Each section should have a divider page. The bundle must not exceed 350 pages. Claim number must appear on every page.',
    'Coursework is marked anonymously: do not include your name. Put your candidate number on every page. Page numbers as "Page x of y" top right. Save as [Candidate number]_[Module code].pdf',
    '• degree certificate\n• transcript of records\n• IELTS certificate (if applicable)\n• 2 x references\n• optional: portfolio (10 pages max)\nMax size 10MB each. Greyscale scans at 300 dpi. PDF/A-1b.',
    'Bitte senden Sie… “one combined file” no bigger than 2.5 megabytes – in the following order – passport, visa & share code, then bank statements; US Letter.',
    "We can't accept anything over 4MB. Please send a CV and cover letter (two sides each) in one document, black and white, not in colour.",
    '\U0001f4ce Please scan both sides of your ID card \U0001faaa, your proof of address and a signed and dated consent form \U0001f600 into 1 PDF (max 1.5 MB). Call it “Müller_ID_2026”.',
    'Evidence required: certified copies of your passport, certified translation of your birth certificate, and utility bill dated within the last three months. At least 200 dpi. No passwords please.',
    "please upload the report, terms and conditions, profit and loss account, and the appendices as one pdf; number all pages; don't add a contents page; a4 portrait; max 30 pages or fewer",
    'Word document only, .docx, no more than 1500 words, 4 pages or less.', '(a) application form\n(b) photographs x 2\n(c) birth certificate\n\n(d) tenancy agreement, signed\nin colour',
    "Please include:\n\n  - a copy of your passport\n  - a copy of your most recent payslip\n\n  - three months' bank statements\nand save the file as <surname> <first name> documents.pdf",
    'File name: 12345678_Smith_J.pdf. File size limit: 2MB. Upload limit 10 files. Minimum 300dpi. Number pages at the top centre. Table of contents first.',
    'Submit your essay (3,000 words; max 12 pages), cover sheet, and risk assessment. Student ID in the header of each page.', 'Provide 3 invoices, 2 quotes and the insurance certificate in this order, scanned in colour at 150 dpi, not exceeding 1,5 MB.',
    'Your file should be named using the following format: LASTNAME-Firstname-ApplicationID.pdf', 'It must be called "CV - [Your Name].pdf" and be under 1 MB. Without passwords.',
    'The PDF should contain your transcript, your degree certificate, and your references. Maximum of twenty pages in total. Total of 5 MB.', 'Everything into a single file: \n\npassport, visa, payslips and P60.',
    'Your name must not appear on any page. Pages should be numbered 1 of 10.', 'Documents needed\tPassport; driving licence; proof of identity.\r\nSize: 900 kb\r\nPages must be numbered.',
    'Exhibits should be provided in this order below:\nExhibit list, witness statement, and claim form. Every page must carry your case number.', 'Do not combine your documents into one file.', 'Please send separate files, do not merge them into a single PDF.',
    'Files over 8 MB will be rejected.', 'Anything over 900 KB will not be accepted.', 'File size must be less than 5 MB each, 20 MB in total.', 'Your CV should be no more than 2 pages. Please also include a cover letter.', 'Send your CV and a cover letter in one PDF. Your CV should be no more than 2 pages. The cover letter must fit on one page at most.',
    'Please send your passport, CV and two references, in that order.', 'Upload your CV, cover letter and references as a single PDF of no more than 8 pages.', 'Your application (CV and cover letter) must not exceed 5 pages',
    'The report is marked out of 100 and appendices are excluded. Number the pages of each appendix.', 'Exhibits must be marked.', 'We need: the signed claim form, receipts, and photos of the damage.', 'You will need your passport, a payslip and proof of address.', "You'll need your CV and passport by 4 May.",
    'Please provide your CV (max 2 pages), a cover letter and a portfolio of no more than 10 pages.', 'Upload a PDF of up to 10 pages in total including: CV, cover letter and references.', 'Pages should not be numbered.', 'Colour scans are not accepted.',
    'The closing date is 12 January 2027. Documents: passport, visa.', 'Supporting documents : invoice; receipt; claim form.', 'Please ensure your name does not appear anywhere in the document.', 'Name your file: Surname, First name - Essay.pdf',
    'Include your student number but not your name on every page.', 'Provide your passport, 3 recent payslips, and 6 months of bank statements in that order.', 'Label each appendix A, B, C and number each page.', 'Exhibits must be marked with letters.',
    'Number the tabs. Put a separator sheet before every section.', 'Use A4 paper. 2 sides of A4 max for statement.', 'Send a CV and a report. The report must not exceed 8 pages and the CV should be one page at most.', 'One PDF under 2MB please (not a Word document).',
    'Bundle to be indexed and paginated, hard copies not needed.', 'Word count: 2,000 words. 12 pt font. Limit 10 pages.', 'PLEASE SEND YOUR PASSPORT, YOUR CV AND TWO REFERENCES AS ONE PDF, NO LARGER THAN 3 MB.', 'Scans must be legible, at least 300 dpi and no larger than 10 MB',
    'Please upload in A4 or US letter. 8.5 x 11 is fine.', 'Merge everything into one PDF (max 2 MB) and label it {ref}-{title}', 'We need proof of identity, proof of address and bank statements dated within three months.',
    'Send us your passport, visa and proof of address; then your lease; then two utility bills.', 'An index page first, then bookmarks for each document. The file must be unlocked.', 'Please scan in the front and back of your ID, the signed and dated form, and a photo.',
    'Enclose: your birth certificate; a bank statement; optional photos where available', '1. CV\n2. Cover letter\n3. Research proposal, 4 pages at most\n\nSave it as Surname ID.pdf and send it before 5 May.', 'No page limit, but less than 0.5 GB. Attachments of up to 25 megs per email.',
    'Please save it as PDF and email it to us. One PDF per document. Our job reference is 48213. Put your candidate number on every page, max 4 pages, each signed.', 'Label each exhibit: witness statement, medical report and photos. Call it Flat 12 Claim and upload it by Friday.',
    'Please call it PETRAUSKAS Flat 4. Start with the cover sheet, then your report and lastly your appendices, which should be lettered. Max 1,024 KB.', 'Name the file as your surname and flat number. Anything over 1.5 MB will not be opened.',
    'Coursework: put your candidate number (Z0418) on every page, printed as page 1 of 12. It must reach us by close of play on Friday 18th December.', 'Send one PDF under 2 MB with your payslips, bank statements and passport. Files larger than 5 MB are too big.',
    'Send your CV, report and appendices as separate files of no more than 4 pages each, numbered bottom left, with a contents page and title sheets. Annexes must be labelled.', 'One PDF per document, at most 3 pages per file. Label the appendices. In greyscale. Do not include your name.',
    'Essay of no more than 3,000 words as one PDF, with Appendix A: survey questions and Appendix B: interview transcript. Deadline 3 May.', 'Send a single PDF containing your dissertation, Appendix 1 (ethics approval) and Appendix 2 (raw data).',
    'We need Exhibit 1: the lease, Exhibit 2: rent statements, Exhibit 3: emails, in that order, under 10 MB.', 'Please send one PDF with:\n1. Your report\n2. Appendix A - payslips\n3. Appendix C - bank statement\n4. Photos\nin the same order',
    'Send the following in this order: passport, bank statements, payslips. Your appendices, which should be lettered: Appendix A the budget, Appendix B the interviews.',
    'Hi Remi, email us one PDF (max 1.5MB, anything bigger bounces) containing, in this order:\n\n1) photo page of your passport\n2) last 3 payslips\n3) a bank statement from the last three months\n\nMake sure it isn\u2019t password protected and don\'t lock it.',
    'Begin with the cover sheet, and then the report, and finally the appendices. The appendices must be lettered and the pages numbered x of y, top right. In colour. Your name must not appear anywhere.',
]
NAMES = ['IMG_5521.JPG', 'IMG 10.jpg', 'IMG 2.jpg', 'Malinova_CV_final_v3.pdf', 'Reference - Dr Okafor.pdf', 'reference 2.docx', 'Transcript scan 2026-12-03.pdf', 'passport.png', 'bankStatementJan.pdf', 'bank-statement-feb.pdf', 'Payslip 10.pdf', 'payslip_2.pdf',
         'scan0001.pdf', 'Müller Zeugnis.pdf', 'coverLetterFinal.pdf', 'form.pdf', 'Annex B.pdf', 'utility bill.jpg', '.pdf', 'Ørsted lease.pdf', 'claim "final".pdf', 'everything.pdf', 'IELTS.pdf', 'essay, report.pdf',
         'Appendix 1 budget.pdf', 'appendix_10 plans.pdf', 'appendix 2 interviews.docx', 'Annex C Malinova.pdf', 'cover sheet.pdf', 'Final report.pdf']
WORDS = ['', 'Curriculum vitae\nTereza Malinová\nEducation', 'Transcript of academic record\nUniversity of Fernmoor', 'To whom it may concern\nReference for Tereza', 'Invoice no. 12\nTotal', 'page 2 of 3\nmore of the same', 'Page 1 of 3\nBank statement',
         '3 / 4', 'Dear Sir or Madam\nCover letter', 'Passport\nUnited Kingdom', 'Payslip\nMay', 'Proof of address\nUtility bill', 'nothing in particular', 'Education\nExperience\nSkills\nLanguages', 'Dear Ms Orlova\nI am applying for the post', 'Degree certificate', 'Personal statement', 'Appendix B\nPhotographs', 'By Li Wu, in short', 'linen wuthering', 'MALINOVA, Tereza_2026', 'Wu\nLi', 'Tereza told us what Malinová wrote', 'Jan met Ms Berg', 'Application form for payslips and passport details ' * 8]
PATTERNS = ['', 'Surname_Firstname_ApplicationNumber', '[Surname] [Initials] - {Date}', 'SURNAME_ID', '<your name> CV', 'DDMMYY_docs', 'dd-mm-yyyy title', 'YYYYMMDD Surname', 'lastName-firstName-studentID', '{ref}-{title}', 'Ünal [Ünal] name',
            'a[b', 'Module code_Candidate number_Essay title', 'Surname ID CV', 'First name Surname', 'Case No. 12/B: id', 'Surname and First name', '[Surname], [ID] & [Date]', 'plans and Surname & more']
WHO = [{}, {'surname': 'Malinová', 'firstname': 'Tereza', 'id': '204417'}, {'surname': 'van der Berg', 'firstname': 'Jan Piet'}, {'surname': 'Ng', 'initials': 'A.B.', 'module': 'LAW 101', 'id': ' 12 '}]
CROPS = [None, None, None, [0, 0, 0.5, 1], [0.5, 0, 1, 1], [0.113, 0.08, 0.87, 0.941]]


def some_job(r):
    """One made-up job: a request, files with invented pages, and choices made by hand."""
    def page():
        w, h = r.choice([(595.28, 841.89), (612, 792), (841.89, 595.28), (595.44, 842.04), (1190.55, 841.89), (round(r.uniform(60, 1900), 2), round(r.uniform(60, 1900), 2))])
        p = {'w': w, 'h': h, 'clear': [r.randint(0, 200) for _ in range(4)], 'picture': r.random() < 0.3, 'blank': r.random() < 0.12, 'turn': r.choice([0, 0, 0, 90, 180, 270]), 'scan': r.random() < 0.3, 'words': r.choice(WORDS)}
        return {**p, **({'sure': r.random() < 0.5} if p['turn'] else {}), **({'answers': 'Li Wu'} if r.random() < 0.05 else {}), **({'spread': True} if r.random() < 0.08 else {})}

    def file(i, name):
        pages = [page() for _ in range(r.choice([0, 1, 1, 2, 3, 8]))]
        outline = [{'title': r.choice(['CV', 'Passport', 'References', 'Chapter 1', 'Transcript']), 'page': r.randrange(len(pages))} for _ in range(r.choice([0, 0, 2, 4]))] if pages else []
        return {'id': f'f{i}', 'name': name, 'hash': r.choice([f'h{i}', f'h{i}', f'h{i}', 'same']), 'pages': pages, 'outline': outline, 'picture': r.random() < 0.2, 'text': '\n'.join(p['words'] for p in pages[:2])}

    def yes(odds=0.5):
        return r.random() < odds
    marks = {'numbers': {'on': yes(0.7), 'pos': f'{r.choice(["top", "bottom"])}-{r.choice(["left", "centre", "right"])}', 'style': r.choice(['plain', 'of', 'page', 'page-of', 'each']), 'start': r.choice([1, 1, 5, 120])},
             'header': {'on': yes(), 'text': r.choice(['', ' Case 12/B ', '204417', 'Li Wu, 204417']), 'pos': r.choice(['top-left', 'top-right', 'bottom-right'])}, 'labels': {'on': yes(0.4), 'word': r.choice(['Appendix', 'Exhibit', '']), 'kind': r.choice('A1')},
             'contents': yes(), 'titles': yes(), 'bookmarks': yes(0.8), 'paper': r.choice(['keep', 'A4', 'Letter'])}
    finals = [{'name': f'File {i}.pdf', 'bytes': r.choice([r.randint(1, 3000), r.randint(1000, 12000000), 1125000, 999500, 10050000]), 'pages': r.randint(1, 40), 'sizes': [r.choice([[595.3, 841.9], [842, 595.4], [612, 792], [500, 500]]) for _ in range(3)]} for i in range(r.choice([1, 1, 1, 3]))]
    old = {'marks': {'header': {'on': yes(), 'text': 'old', 'pos': 'top-left'}}, 'fields': {'surname': 'Was'}, 'size': {'mode': 'small', 'keep': [], 'mono': True, 'limit': 77}, 'name': 'Old name'}
    return {'ask': r.choice([*REQUESTS, *REQUESTS[-12:] * 4]) + r.choice(['', '', '', ' Do not include your name.']), 'files': [file(i, n) for i, n in enumerate(r.sample(NAMES, r.randint(0, 9)), 1)], 'typed': r.choice(['Li Wu', 'Tereza Malinová', 'Malinova', 'Wu', 'Jan Berg']),
            'plain': [r.choice([None, None, None, True, False]) for _ in range(12)], 'split': r.choice(['', '', 'one', 'sections']), 'grey': yes(0.3), 'swap': yes(0.15), 'mislaid': r.choice([0, 0, 1]), 'old': old if yes(0.2) else {}, 'fields': r.choice(WHO), 'marks': marks if yes(0.8) else {},
            'crops': [r.choice(CROPS) for _ in range(7)], 'blank': yes(0.1), 'pattern': r.choice(PATTERNS), 'title': r.choice(['', 'Straße & Ørsted: “plan”', '  ..CV.. ']), 'weights': [r.randint(500, 400000) for _ in range(120)], 'limit': r.choice([100000, 500000, 2000000]),
            'result': {'files': finals, 'dpi': r.choice([0, 90, 180, 300]), 'grey': yes(), 'mono': yes(0.3), 'nameHits': r.choice([None, [], [2], [1, 4, 9], ['page 2 of Essay.pdf']]), 'unread': r.choice([0, 1, 3]),
                       'nameOwn': r.choice(['', '', 'the line printed on every page']), 'inColour': yes(), 'lost': r.choice([[], [], ['Ж'], ['2', '/', 'C']])}}


def some_table(r):
    pictures = []
    for _ in range(r.randint(0, 7)):
        sizes = [r.randint(5000, 900000)]
        while len(sizes) < r.choice([8, 8, 8, 1]):
            sizes.append(int(sizes[-1] * r.uniform(0.55, 1.08)))
        pictures.append({'sizes': sizes if len(sizes) == 8 else sizes[:1], 'area': r.uniform(1, 480), 'keep': r.random() < 0.2})
    return {'pictures': pictures, 'room': r.randint(1000, 2500000)}


def decided(q):
    """The companion's answer to one job, shaped like job() in model_runner.js."""
    job = plan.start(q['ask'], q['files'], q['old'])
    job['fields'].update(q['fields'])
    set_marks(job, q['marks'])
    for n, p in enumerate(p for s in job['sections'] for p in s['pages']):
        if q['crops'][n % len(q['crops'])]:
            p['crop'] = q['crops'][n % len(q['crops'])]
    if q['blank'] and job['sections']:
        job['sections'][0]['pages'].insert(0, {'file': None, 'index': 0, 'turn': 0})
    if q['swap']:
        job['sections'].reverse()
    for s, choice in zip(job['sections'], q['plain']):
        s.update({} if choice is None else {'plain': choice})
    job['split'], job['size']['grey'], start, many = q['split'] or job['split'], q['grey'], job['marks']['numbers']['start'], len(q['result']['files'])
    lay, name = plan.layout(job), plan.file_name(job['name'] or q['pattern'], job['fields'], '2026-12-05', q['title'])
    found = dict([(s['id'], [i + 1, i + 1 + i % 3]) for i, s in enumerate(job['sections'])][q['mislaid']:])
    sets = [{'name': f['name'], 'pages': lay['pages'][i::many], 'start': start + i} for i, f in enumerate(q['result']['files'])]
    result, items = {**q['result'], 'missing': name['missing'], 'found': found}, job['items']
    return {'job': {k: v for k, v in job.items() if k != 'files'}, 'lay': lay, 'alone': plan.layout(job, {'section': job['sections'][0]['id']}) if job['sections'] else None, 'name': name, 'pieces': plan.name_parts(q['pattern']),
            'match': ask.match(items, q['files']), 'starts': [ask.starts(f, items) if f['pages'] else [] for f in q['files']], 'divide': [ask.divide(f, items, True) if f['pages'] and items else None for f in q['files']],
            'parts': plan.parts(lay['pages'], q['weights'], q['limit']), 'checks': plan.checks(job, result), 'index': give.index(job, sets), 'note': give.note(job, result, found),
            'labelled': [s['id'] for s in plan.labelled(job)], 'tags': plan.tags_of(job), 'search': pack.search_name(job, q['typed'], [{'name': s['name'], 'report': {'layout': s['pages']}} for s in sets])}


def set_marks(job, marks):
    for k, v in marks.items():
        job['marks'][k] = {**job['marks'][k], **v} if isinstance(v, dict) else v


def shape(path):
    """What can be read back from a finished file: paper, words, links, bookmarks and page labels."""
    reader = PdfReader(path)
    number = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages)}

    def marks(items):
        return [marks(o) if isinstance(o, list) else [o.title, reader.get_destination_page_number(o)] for o in items]
    pages = [{'box': [round(float(v), 1) for v in p.mediabox], 'turn': p.rotation, 'words': re.sub(r'\s', '', p.extract_text()),
              'links': [[[round(float(v), 1) for v in a['/Rect']], number[a['/Dest'][0].idnum]] for a in (x.get_object() for x in p.get('/Annots', [])) if '/Dest' in a]} for p in reader.pages]
    return {'pages': pages, 'bookmarks': marks(reader.outline), 'labels': reader.page_labels}


def differences(ours, theirs, at='', slack=0):
    """Every place two answers part ways, as (where, companion, app)."""
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return [d for k in {**ours, **theirs} for d in differences(ours.get(k, '(nothing)'), theirs.get(k, '(nothing)'), f'{at}.{k}', slack)]
    if isinstance(ours, list) and isinstance(theirs, list) and len(ours) == len(theirs):
        return [d for i, (a, b) in enumerate(zip(ours, theirs)) for d in differences(a, b, f'{at}[{i}]', slack)]
    if isinstance(ours, (int, float)) and isinstance(theirs, (int, float)) and isinstance(ours, bool) == isinstance(theirs, bool) and abs(ours - theirs) <= slack:
        return []
    return [] if ours == theirs and isinstance(ours, bool) == isinstance(theirs, bool) else [(at, ours, theirs)]


class Built(unittest.TestCase):
    def test_the_app_was_built_from_these_sources(self):
        built = re.search(r'/\* MODEL START \*/\n(.*?)\n/\* MODEL END \*/', (ROOT / 'app' / 'index.html').read_text(encoding='utf-8'), re.S)[1]
        source = '\n'.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'src' / 'model').glob('*.js')))
        self.assertTrue(built == source, 'app/index.html is older than src/model. Run: python tools/build_app.py')


@unittest.skipUnless(shutil.which('node'), 'Node.js is not installed, so the app cannot be asked what it would decide')
class Agreement(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix='onepdf-agree-'))
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        r = random.Random(20261215)
        # Word files are left out: LibreOffice lays them out here and the app does it by itself there.
        samples, awkward = ([str(p) for p in sorted(d.iterdir()) if p.is_file() and p.suffix not in ('.docx', '.txt')] for d in (SAMPLES, SAMPLES / 'awkward'))
        everything = {'numbers': {'style': 'each'}, 'labels': {'on': True, 'word': 'Exhibit', 'kind': '1'}, 'contents': True, 'titles': True}
        packs = [{'files': samples, 'ask': REQUESTS[0], 'marks': {}}, {'files': awkward, 'ask': 'One PDF, numbered at the top right.', 'marks': everything}, {'files': samples[::-1], 'ask': '', 'marks': {'numbers': {'on': True, 'start': 7}}}]
        black = {'/ColorSpace': {'/S': ['/Separation', '/Black', '/DeviceGray', {'/FunctionType': 2, '/Domain': [0, 1], '/C0': [1], '/C1': [0], '/N': 1}]}}
        hello = 'BT /F1 12 Tf 60 700 Td (Words typed on the page) Tj ET '
        shot, stale = photo(), {'/Fields': [], '/NeedAppearances': True}
        for name, data in (('footer.pdf', drawn(f'q q 0.5 0 0 0.5 0 0 cm 0 0.3 0 rg 0 0 1190 60 re f {hello}', annots=[answer('Typed in')])), ('ink.pdf', drawn('/S cs 1 scn 50 50 200 200 re f', black)),
                           ('form.pdf', drawn(hello, annots=[answer('New answer', '0 0 140 20 re f')], AcroForm=stale)), ('fax.tif', saved(writing(864, 550).convert('1'), 'TIFF', compression='group4', dpi=(204, 98))),
                           ('photo.jpg', saved(shot, 'JPEG')), ('photo again.jpg', saved(shot, 'JPEG', comment='the same picture')), ('notes.txt', f'Naïve plan Ж\nhttps://example.org/{"long" * 60}'.encode())):
            (cls.dir / name).write_bytes(data)
        packs.append({'files': [str(p) for p in sorted(cls.dir.iterdir())], 'ask': 'One PDF on A4 with a contents page, numbered, no colour.', 'marks': {'header': {'on': True, 'text': 'Case Ж12', 'pos': 'top-left'}}, 'crop': [0, 0, 1, 0.5]})
        # An appendix inside a longer file, next to two that came by themselves.
        long = [('everything.pdf', ['Curriculum vitae', 'more', 'Appendix A', 'more']), ('Appendix B.pdf', ['Appendix B']), ('Appendix C.pdf', ['Appendix C'])]
        sheet = {'w': 595.28, 'h': 841.89, 'clear': [90, 60, 90, 60], 'picture': False, 'blank': False, 'turn': 0, 'scan': False}
        astray = {**some_job(r), 'ask': 'Please send your CV and appendices.', 'old': {}, 'files': [{'id': f'f{i}', 'name': n, 'hash': n, 'outline': [], 'text': '\n'.join(w[:2]), 'pages': [{**sheet, 'words': x} for x in w]} for i, (n, w) in enumerate(long)]}
        cls.questions = {'python': sys.executable, 'requests': REQUESTS, 'jobs': [astray, *(some_job(r) for _ in range(400))], 'tables': [some_table(r) for _ in range(400)],
                         'packs': [{**p, 'fields': WHO[1], 'password': 'sample', 'out': str(cls.dir / f'app {i}.pdf')} for i, p in enumerate(packs)]}
        (cls.dir / 'questions.json').write_text(json.dumps(cls.questions), encoding='utf-8')
        done = subprocess.run(['node', str(ROOT / 'tests' / 'model_runner.js'), str(cls.dir / 'questions.json'), str(cls.dir / 'answers.json')], capture_output=True, text=True, check=False)
        if done.returncode:
            raise AssertionError(f'The app could not answer. If it was built before the latest changes to src/model, build it again.\n{done.stderr[-3000:]}')
        cls.answers = json.loads((cls.dir / 'answers.json').read_text(encoding='utf-8'))

    def same(self, question, ours, theirs, slack=0):
        found = differences(json.loads(json.dumps(ours)), theirs, slack=slack)
        self.assertFalse(found, '\n'.join([f'Asked: {str(question)[:300]}', *(f'  {at}\n    companion: {a}\n    app:       {b}' for at, a, b in found[:6])]))

    def test_requests(self):
        self.assertGreaterEqual(len(set(REQUESTS)), 60)
        for text, theirs in zip(REQUESTS, self.answers['requests']):
            with self.subTest(text[:60]):
                self.same(text, ask.read(text), theirs)

    def test_jobs(self):
        for n, (q, theirs) in enumerate(zip(self.questions['jobs'], self.answers['jobs'])):
            with self.subTest(n):
                self.same(q['ask'], decided(q), theirs)

    def test_the_made_up_jobs_cover_the_ground(self):
        answers, kinds = self.answers['jobs'], set()
        for a in answers:
            kinds |= {s['kind'] for s in a['job']['said']} | {p['kind'] for p in a['lay']['pages']} | {c['kind'] for c in a['checks']} | {'cut' for p in a['lay']['pages'] if 'crop' in p}
        self.assertLessEqual({'split', 'spread', 'spare', 'twin', 'turn', 'contents', 'title', 'blank', 'page', 'cut', 'separate', 'labels', 'itempages', 'numbers', 'header', 'size', 'name', 'item'}, kinds)
        shorts, said = {c['short'] for a in answers for c in a['checks']}, ' '.join(c['says'] for a in answers for c in a['checks'])
        self.assertLessEqual({'cannot print it', 'in your labels', 'some coloured print', 'separate files', 'each file', 'not labelled', 'no colour', 'in order', 'out of order'}, shorts)
        for words in ('The longest file is', 'They asked for top right.', 'No document has been picked', ' is Appendix B', ' before ', 'on page 2 of Essay.pdf'):
            self.assertIn(words, said)
        for what, met in (('the name in a label', lambda a: a['search'].get('nameOwn')), ('the name on a page', lambda a: a['search']['nameHits']), ('letters the request gave', lambda a: [*a['tags'].values()] == ['A', 'C']), ('a document without a label', lambda a: any(not row['mark'] for row in a['lay']['rows'])),
                          ('two documents for one thing they asked for', lambda a: a['job']['items'] and len({s['item'] for s in a['job']['sections']}) < len(a['job']['sections']))):
            self.assertTrue(any(map(met, answers)), what)

    def test_no_page_goes_astray(self):
        for q, a in zip(self.questions['jobs'], self.answers['jobs']):
            kept = {(p['file'], p['index']) for p in [p for s in a['job']['sections'] for p in s['pages']] + a['job']['aside']}
            self.assertLessEqual({(f['id'], i) for f in q['files'] for i in range(len(f['pages']))}, kept, q['ask'])

    def test_choosing_strengths(self):
        for t, theirs in zip(self.questions['tables'], self.answers['tables']):
            self.same(t, shrink.choose(t['pictures'], t['room']), theirs)

    def test_real_files(self):
        for n, (q, theirs) in enumerate(zip(self.questions['packs'], self.answers['packs'])):
            opened = [files.open_file(f'f{i}', Path(f).name, Path(f).read_bytes(), q['password']) for i, f in enumerate(q['files'], 1)]
            for (rec, doc), other in zip(opened, theirs['files']):
                with self.subTest(pack=n, file=rec['name']):
                    self.assertEqual(rec.get('problem'), other.get('problem'))
                    self.assertEqual([re.sub(r'\s', '', p['words']) for p in rec['pages']], [re.sub(r'\s', '', p['words']) for p in other['pages']])
                    ours, others = ([{k: v for k, v in p.items() if k not in ('words', 'ink', 'colour')} for p in x['pages']] for x in (rec, other))
                    self.same(rec['name'], [ours, rec['outline']], [others, other['outline']])
                    self.assertEqual([p['colour'] for p in doc.looks] if doc else [], [p['colour'] for p in other['pages']])
                    self.same(rec['name'], [p.get('ink') for p in rec['pages']], [p.get('ink') for p in other['pages']], slack=0.011)        # pictures are averaged down a little differently
            job = plan.start(q['ask'], [r for r, _ in opened], {'fields': q['fields']})
            set_marks(job, q['marks'])
            if 'crop' in q:
                job['sections'][0]['pages'][0]['crop'] = q['crop']
            data, report = build.build({r['id']: d for r, d in opened}, job)
            (self.dir / f'companion {n}.pdf').write_bytes(data)
            with self.subTest(pack=n):
                self.same(q['ask'], {k: v for k, v in job.items() if k != 'files'}, theirs['job'])
                for k in ('layout', 'found', 'fits', 'lost', 'inColour'):
                    self.same(f'{k} of {q["ask"]}', report[k], theirs[k])
                self.assertEqual(len(report['pictures']), theirs['pictures'])
                self.same(q['ask'], report['sizes'], theirs['sizes'], slack=0.11)
                self.same(q['ask'], shape(self.dir / f'companion {n}.pdf'), shape(q['out']), slack=0.11)


if __name__ == '__main__':
    unittest.main()
