"""The command line, run as `python3 -m final_call ...` on the sample data in a temporary folder."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
SAMPLE = os.path.join(ROOT, 'data', 'sample')
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)
sys.path.insert(0, HERE)

from final_call import cli  # noqa: E402
from final_call import model as FC  # noqa: E402
from test_agreement import read, sample_inputs  # noqa: E402

AS_OF = json.loads(read('data', 'sample', 'manifest.json'))['asOf']


def run(*args: str):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    env.pop('FINAL_CALL_DEBUG', None)
    return subprocess.run([sys.executable, '-m', 'final_call'] + list(args), cwd=COMPANION, capture_output=True, text=True, encoding='utf-8', env=env)


def make_docx(path: str, paragraphs) -> None:
    """A minimal Word document, built the way Word stores one (word/document.xml)."""
    ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    body = ''.join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % p.replace('&', '&amp;').replace('<', '&lt;') for p in paragraphs)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('word/document.xml', '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (ns, body))


class SampleFlow(unittest.TestCase):
    """extract, then every command on the plan it wrote."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='final-call-test-')
        cls.plan = os.path.join(cls.tmp, 'plan.json')
        cls.extract = run('extract', os.path.join(SAMPLE, 'pages'), '--tracker', os.path.join(SAMPLE, 'my-tracker.csv'), '--referees', os.path.join(SAMPLE, 'referees.csv'),
                          '--profile', os.path.join(SAMPLE, 'profile.json'), '--drafts', os.path.join(SAMPLE, 'drafts'), '--as-of', AS_OF, '-o', cls.plan)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def test_extract_reports_each_file_and_the_tracker(self):
        r = self.extract
        self.assertEqual(r.returncode, 0, r.stderr)
        for bit in ('Read 7 pages', 'Aldermoor University: MSc Artificial Intelligence for Business, 3 dates found', 'Tracker', '7 rows matched a page',
                    'University from "Uni"', 'line 2: "01/03/2027" could be day/month', 'Referees', 'Hana Nov\u00e1kov\u00e1, professional',
                    'harbourline-statement-of-purpose.txt: for Harbourline University Singapore (matched by file name)', 'Wrote '):
            self.assertIn(bit, r.stdout)

    def test_extract_builds_the_plan_exactly_as_build_project_does(self):
        inputs = sample_inputs()
        inputs['pages'] = sorted(inputs['pages'], key=lambda p: p['name'])
        inputs['done'] = []
        expected = FC.build_project(inputs)['project']
        with open(self.plan, encoding='utf-8') as fh:
            text = fh.read()
        strip = lambda t: re.sub(r'"savedAt": "[^"]+"', '', t)  # noqa: E731
        self.assertEqual(strip(text), strip(FC.serialise(expected)))
        self.assertEqual(json.loads(text)['project']['asOf'], AS_OF)

    def test_board(self):
        r = run('board', self.plan)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('DEPARTURES   London, Wed 2 Dec 2026 09:00 GMT (fixed date)', r.stdout)
        rows = [l for l in r.stdout.splitlines() if re.match(r'(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d', l)]
        self.assertEqual(len(rows), 7)
        self.assertTrue(rows[0].startswith('Wed 9 Dec 09:00 GMT') and '17:00 SGT' in rows[0] and 'Harbourline' in rows[0])
        self.assertIn('Tue 5 Jan 23:59 EST', r.stdout, 'their day is shown when it differs from yours')
        self.assertIn('Submitted', r.stdout)
        later = run('board', self.plan, '--as-of', '2027-01-07')
        self.assertIn('Thu 7 Jan 2027 09:00 GMT', later.stdout)
        self.assertIn('Closed', later.stdout)

    def test_digest(self):
        project = FC.load_project(read_text(self.plan))
        expected = FC.week_digest(project, FC.analyse(project), 7)
        r = run('digest', self.plan)
        self.assertEqual((r.returncode, r.stdout), (0, expected))
        self.assertIn('OVERDUE Tue 17 Nov 2026  Register referees in the portal (Rhinemark', r.stdout)
        out = self.path('digest.txt')
        r = run('digest', self.plan, '--days', '30', '--out', out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreater(len(read_text(out).splitlines()), len(expected.splitlines()))

    def test_export(self):
        folder = self.path('exports')
        r = run('export', self.plan, '--out', folder)
        self.assertEqual(r.returncode, 0, r.stderr)
        project = FC.load_project(read_text(self.plan))
        a = FC.analyse(project)
        with open(os.path.join(folder, 'applications.ics'), 'rb') as fh:
            self.assertEqual(fh.read().decode('utf-8'), FC.to_ics(project, a)['text'], 'CRLF line ends kept')
        with open(os.path.join(folder, 'applications-tracker.csv'), 'rb') as fh:
            self.assertTrue(fh.read().startswith(b'\xef\xbb\xbfInstitution,Programme'))
        for name in ('applications-to-do.csv', 'applications-documents.csv', 'checklist.md'):
            self.assertTrue(os.path.isfile(os.path.join(folder, name)), name)
        emls = sorted(os.listdir(os.path.join(folder, 'referees')))
        self.assertEqual(len([e for e in emls if e.startswith('reference-request-')]), 3)
        self.assertEqual(len([e for e in emls if e.startswith('reference-reminder-')]), a['summary']['portalEmails'])
        self.assertIn('reference-request-hana-novakova.eml', emls)
        self.assertIn('reference-reminder-hana-novakova-2026-12-08-rhinemark.eml', emls)
        eml = read_text(os.path.join(folder, 'referees', 'reference-request-hana-novakova.eml'))
        self.assertIn('Subject: Reference request: 2 applications, first due Tue 15 Dec', eml)
        self.assertIn('X-Unsent: 1', eml)

    def test_check_drafts_including_a_docx(self):
        folder = self.path('drafts')
        shutil.copytree(os.path.join(SAMPLE, 'drafts'), folder)
        words = read('data', 'sample', 'drafts', 'harbourline-statement-of-purpose.txt').split('\n\n')
        make_docx(os.path.join(folder, 'harbourline-sop.docx'), words)
        with open(os.path.join(folder, 'untitled-draft.md'), 'w', encoding='utf-8') as fh:
            fh.write('I want to join Rhinemark because its change management focus fits my career goals. TODO: finish.')
        with open(os.path.join(folder, 'brochure.pdf'), 'wb') as fh:
            fh.write(b'%PDF-1.4\n')
        report = self.path('drafts-report.md')
        r = run('check-drafts', self.plan, folder, '--out', report)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('skipped brochure.pdf: it is a PDF', r.stdout)
        docx = r.stdout.split('harbourline-sop.docx', 1)[1].split('\n\n', 1)[0]
        for bit in ('matched by file name', 'Harbourline University Singapore', '559 words; the limit is up to 500 words. 59 words over: cut it.',
                    'Aldermoor (1 time, from Aldermoor University)', '[programme name]', 'Names Harbourline: no.'):
            self.assertIn(bit, docx)
        self.assertIn('4,043 characters with spaces; the limit is up to 4,000 characters with spaces. 43 characters over', r.stdout)
        self.assertIn('Length: 784 words; the limit is up to 1,000 words. It fits.', r.stdout)
        untitled = r.stdout.split('untitled-draft.md', 1)[1]
        self.assertIn('matched by the university it names', untitled)
        self.assertIn('Placeholders left: TODO', untitled)
        md = read_text(report)
        self.assertTrue(md.startswith('# Draft check'))
        self.assertIn('## harbourline-sop.docx', md)
        self.assertIn('### Harbourline University Singapore: MSc Applied Artificial Intelligence', md)

    def test_recheck(self):
        pages = self.path('pages-again')
        shutil.copytree(os.path.join(SAMPLE, 'pages'), pages)
        r = run('recheck', self.plan, pages)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'No changes: 7 pages match the plan.'))
        page = os.path.join(pages, 'aldermoor-msc-ai-for-business.html')
        text = read_text(page).replace('28 January 2027', '4 February 2027')
        with open(page, 'w', encoding='utf-8') as fh:
            fh.write(text)
        page = os.path.join(pages, 'harbourline-msc-applied-ai.html')
        text = read_text(page).replace('up to 500 words', 'up to 650 words').replace('S$50', 'S$75')
        with open(page, 'w', encoding='utf-8') as fh:
            fh.write(text)
        r = run('recheck', self.plan, pages)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('Round 2 deadline moved from Thu 28 Jan 2027 12:00 GMT to Thu 4 Feb 2027 12:00 GMT.', r.stdout)
        self.assertIn('Statement limit changed from up to 500 words to up to 650 words.', r.stdout)
        self.assertIn('Application fee changed from S$50 to S$75.', r.stdout)
        self.assertNotIn('Rhinemark', r.stdout)

    def test_extract_with_an_exam_calendar_and_a_single_file_page(self):
        pages = self.path('mixed-pages')
        os.makedirs(pages)
        for name in ('aldermoor-msc-ai-for-business.html', 'harbourline-msc-applied-ai.html'):
            shutil.copy(os.path.join(SAMPLE, 'pages', name), pages)
        shutil.copy(os.path.join(ROOT, 'data', 'messy', 'eastreach-saved-as-single-file.mhtml'), pages)
        profile = json.loads(read('data', 'sample', 'profile.json'))
        profile['busy'] = [{'from': '2027-01-10', 'to': '2027-01-16', 'label': 'Already there'}]
        with open(self.path('profile-busy.json'), 'w', encoding='utf-8') as fh:
            json.dump(profile, fh)
        plan = self.path('mixed.json')
        r = run('extract', pages, '--profile', self.path('profile-busy.json'), '--exams', os.path.join(SAMPLE, 'exam-timetable.ics'), '--as-of', AS_OF, '-o', plan)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('eastreach-saved-as-single-file.mhtml\n      Eastreach University: MSc Data Science and Society, 2 dates found', r.stdout)
        self.assertIn('saved as a single file (.mhtml) from https://www.eastreach.example.ie/pg/data-science', r.stdout)
        self.assertIn('Exam calendar', r.stdout)
        self.assertIn('added busy period: Tue 19 Jan 2027 to Thu 21 Jan 2027 (Exams (2))', r.stdout)
        self.assertNotIn('added busy period: Tue 12 Jan', r.stdout, 'a period already covered by one in your details is skipped')
        project = json.loads(read_text(plan))['project']
        self.assertEqual([b['label'] for b in project['profile']['busy']], ['Already there', 'Exams (2)'])
        r = run('extract', pages, '--profile', os.path.join(SAMPLE, 'profile.json'), '--exams', os.path.join(SAMPLE, 'exam-timetable.ics'), '--as-of', AS_OF, '-o', self.path('covered.json'))
        self.assertIn('Its busy periods are already covered by those in your details.', r.stdout, 'the sample already has January exams, 11 to 22 January')
        self.assertEqual(json.loads(read_text(self.path('covered.json')))['project']['profile']['busy'], json.loads(read('data', 'sample', 'profile.json'))['busy'])
        east = next(p for p in project['programmes'] if p['institution'] == 'Eastreach University')
        self.assertEqual([east['source']['kind'], east['url']], ['mhtml', 'https://www.eastreach.example.ie/pg/data-science'])
        bad = self.path('timetable.ics')
        with open(bad, 'wb') as fh:
            fh.write(b'%PDF-1.4\n')
        r = run('extract', pages, '--exams', bad, '-o', self.path('x.json'))
        self.assertEqual(r.returncode, 1)
        self.assertIn('is a PDF, not a calendar', r.stderr)

    def test_check_drafts_reads_a_word_document_like_the_browser(self):
        folder = self.path('word-drafts')
        os.makedirs(folder)
        docx = os.path.join(ROOT, 'data', 'messy', 'strathlinn-personal-statement.docx')
        shutil.copy(docx, folder)
        with zipfile.ZipFile(docx) as z:
            expected = FC.docx_xml_to_text(z.read('word/document.xml').decode('utf-8'))
        with open(docx, 'rb') as fh:
            self.assertEqual(cli.docx_text(fh.read()), expected)
        r = run('check-drafts', self.plan, folder, '--out', self.path('word-report.md'))
        self.assertEqual(r.returncode, 0, r.stderr)
        words = FC.count_words(expected)
        for bit in ('strathlinn-personal-statement.docx', 'matched by file name', 'Strathlinn University: MSc Business Analytics',
                    'about %s pages (%d words at 500 a page); the limit is up to 2 pages.' % (FC.jstr(-(-words * 10 // 500) / 10), words), 'Names Strathlinn: yes.'):
            self.assertIn(bit, r.stdout)

    def test_recheck_apply_saves_the_reread_and_keeps_your_decisions(self):
        plan = self.path('apply.json')
        shutil.copy(self.plan, plan)
        pages = self.path('pages-resaved')
        shutil.copytree(os.path.join(SAMPLE, 'pages'), pages)
        shutil.copy(os.path.join(ROOT, 'data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html'), os.path.join(pages, 'aldermoor-msc-ai-for-business.html'))
        before = json.loads(read_text(plan))['project']
        r = run('recheck', plan, pages)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(json.loads(read_text(plan))['project'], before, 'without --apply the plan is not touched')
        r = run('recheck', plan, pages, '--apply', '--as-of', '2026-12-20')
        self.assertEqual(r.returncode, 2, r.stderr)
        for bit in ('Round 2 deadline moved from Thu 28 Jan 2027 12:00 GMT to Thu 4 Feb 2027 12:00 GMT.', 'Statement limit changed from up to 1,000 words to up to 800 words.',
                    'References changed from 2 (1 academic), portal to 2 (2 academic), portal.', 'Saved the updated plan to ' + plan):
            self.assertIn(bit, r.stdout)
        after = json.loads(read_text(plan))['project']
        old = next(p for p in before['programmes'] if p['institution'] == 'Aldermoor University')
        new = next(p for p in after['programmes'] if p['institution'] == 'Aldermoor University')
        self.assertEqual([new['id'], new['status'], new['notes'], new['trackerDeadline']], [old['id'], old['status'], old['notes'], old['trackerDeadline']])
        self.assertEqual(new['history'], [{'day': '2026-12-20', 'changes': [
            'Round 2 deadline moved from Thu 28 Jan 2027 12:00 GMT to Thu 4 Feb 2027 12:00 GMT.', 'Statement limit changed from up to 1,000 words to up to 800 words.',
            'References changed from 2 (1 academic), portal to 2 (2 academic), portal.']}])
        self.assertIn('2027-02-04', [d['date'] for d in new['dates']])
        self.assertEqual([p for p in after['programmes'] if p['id'] != old['id']], [p for p in before['programmes'] if p['id'] != old['id']])
        expected = FC.apply_reread(FC.load_project(json.dumps({'programmes': [old]}))['programmes'][0],
                                   FC.read_programme({'name': 'aldermoor-msc-ai-for-business.html', 'text': read('data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html')},
                                                     FC.utc_to_local('Europe/London', FC.as_of_ms_of(dict(before, asOf='2026-12-20'))), {'userZone': 'Europe/London'}), '2026-12-20')['programme']
        self.assertEqual(new, FC.jsonable(expected))
        r = run('recheck', plan, pages)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'No changes: 7 pages match the plan.'))

    def test_arrivals_board_and_offers_side_by_side(self):
        r = run('arrivals', self.plan)
        self.assertEqual(r.returncode, 0, r.stderr)
        for bit in ('ARRIVALS   London, Wed 2 Dec 2026 09:00 GMT (fixed date)', '1 offer and 1 application waiting to hear. Reply to Strathlinn by Fri 15 Jan.',
                    'Reply by Fri 15 Jan (44 days left)', 'Hear by Sat 23 Jan (assumed 8 weeks)', 'Sent Sat 28 Nov; waiting', 'YOUR OFFERS SIDE BY SIDE', 'home fees in Czechia'):
            self.assertIn(bit, r.stdout)
        rows = r.stdout.split('WHAT IT SAYS', 1)[1]
        self.assertLess(rows.index('Strathlinn'), rows.index('Wealdbridge'), 'the reply-by date comes before the expected decision')
        self.assertRegex(r.stdout, r'You would pay\s+\u00a327,450')
        self.assertRegex(r.stdout, r'Conditions\s+2:1: on track')
        self.assertNotIn('LATE DECISIONS', r.stdout)
        later = run('arrivals', self.plan, '--as-of', '2027-02-10T09:00')
        self.assertEqual(later.returncode, 0, later.stderr)
        for bit in ('1 decision is late: ask for an update.', 'No news two weeks after it was due', 'LATE DECISIONS', 'Subject: Application update: MA AI Policy and Governance, Jordan Pell',
                    'I applied for the MA AI Policy and Governance on Saturday 28 November 2026.', 'Reply by Fri 15 Jan (passed)'):
            self.assertIn(bit, later.stdout)

    def test_export_writes_an_email_per_late_decision(self):
        folder = self.path('exports-late')
        r = run('export', self.plan, '--out', folder, '--as-of', '2027-02-10T09:00')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('decisions/decision-chase-wealdbridge.eml (ask Wealdbridge University for an update on the decision)', r.stdout.replace(os.sep, '/'))
        self.assertEqual(os.listdir(os.path.join(folder, 'decisions')), ['decision-chase-wealdbridge.eml'])
        project = FC.load_project(read_text(self.plan))
        project['asOf'] = '2027-02-10T09:00'
        it = next(x for x in FC.analyse(project)['items'] if x['p']['institution'] == 'Wealdbridge University')
        mail = FC.decision_chase_email(it['p'], it['arrival'], project['profile'])
        self.assertEqual(read_text(os.path.join(folder, 'decisions', 'decision-chase-wealdbridge.eml')), FC.to_eml(None, mail['subject'], mail['body']))
        self.assertFalse(os.path.exists(os.path.join(self.path('exports'), 'decisions')), 'no late decisions at the plan date')

    def test_digest_includes_the_reply_by_task(self):
        r = run('digest', self.plan, '--as-of', '2027-01-10')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Wed 13 Jan 2027  Reply to the offer (Strathlinn University): Accept, decline or ask for more time before Fri 15 Jan 2027, 23:59 GMT.', r.stdout)

    def test_check_drafts_plans_the_cut_and_writes_shortened_versions(self):
        folder, cut = self.path('master-drafts'), self.path('cut')
        os.makedirs(folder)
        shutil.copy(os.path.join(SAMPLE, 'drafts', 'aldermoor-personal-statement.txt'), os.path.join(folder, 'harbourline-master.txt'))
        shutil.copy(os.path.join(SAMPLE, 'drafts', 'aldermoor-personal-statement.txt'), os.path.join(folder, 'aldermoor-master.txt'))
        r = run('check-drafts', self.plan, folder, '--out', self.path('cut-report.md'), '--cut-to', cut)
        self.assertEqual(r.returncode, 0, r.stderr)
        harbour = r.stdout.split('harbourline-master.txt', 1)[1]
        project = FC.load_project(read_text(self.plan))
        h = next(p for p in project['programmes'] if p['institution'] == 'Harbourline University Singapore')
        t = FC.tailor_plan(read('data', 'sample', 'drafts', 'aldermoor-personal-statement.txt'), h, project['programmes'])
        for bit in ('Plan the cut to 500 words: Cut paragraphs %s to reach %d words.' % (cli._and_list([i + 1 for i in t['cuts']]), t['after']),
                    '1. Rewrite: Opening: sets out why you are applying. But it is written about Aldermoor: rewrite it for Harbourline. (87)',
                    '5. Keep: Answers: problems or research interests. (95)'):
            self.assertIn(bit, harbour)
        self.assertNotIn('Plan the cut', r.stdout.split('aldermoor-master.txt', 1)[1].split('harbourline-master.txt', 1)[0], 'no plan when the draft fits')
        self.assertEqual(sorted(os.listdir(cut)), ['aldermoor-master-for-aldermoor.txt', 'harbourline-master-for-harbourline.txt'])
        self.assertEqual(read_text(os.path.join(cut, 'harbourline-master-for-harbourline.txt')), t['shortened'])
        self.assertEqual(FC.count_words(t['shortened']), t['after'])
        self.assertIn('harbourline-master-for-harbourline.txt: %d words, paragraphs' % t['after'], r.stdout)
        self.assertIn('aldermoor-master-for-aldermoor.txt: 784 words, nothing cut.', r.stdout)
        self.assertIn('Plan the cut to 500 words', read_text(self.path('cut-report.md')))

    def test_report(self):
        out = self.path('report.html')
        r = run('report', self.plan, '-o', out)
        self.assertEqual(r.returncode, 0, r.stderr)
        page = read_text(out)
        self.assertTrue(page.startswith('<!doctype html>'))
        self.assertIn('<html lang="en-GB">', page)
        for bit in ('<h2>Departures</h2>', '<h2>Checks per programme</h2>', '<h2>Referee emails</h2>', '<h2>To do</h2>', 'Dear Hana,', 'Harbourline University Singapore', '17:00 SGT'):
            self.assertIn(bit, page)
        self.assertNotRegex(page, r'<script|<link|<img|src=|href=|@import|url\(', 'nothing runs and nothing is fetched')
        self.assertNotIn('\u2014', page)


class BadInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='final-call-bad-')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fails(self, args, message):
        r = run(*args)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(message, r.stdout + r.stderr)
        self.assertNotIn('Traceback', r.stdout + r.stderr)
        return r

    def test_missing_folder(self):
        self.fails(['extract', os.path.join(self.tmp, 'nowhere'), '-o', os.path.join(self.tmp, 'p.json')], 'No folder at')

    def test_empty_folder(self):
        empty = os.path.join(self.tmp, 'empty')
        os.makedirs(empty)
        self.fails(['extract', empty, '-o', os.path.join(self.tmp, 'p.json')], 'No programme pages to read')
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'p.json')))

    def test_folder_with_only_a_pdf(self):
        folder = os.path.join(self.tmp, 'pdf')
        os.makedirs(folder)
        with open(os.path.join(folder, 'prospectus.pdf'), 'wb') as fh:
            fh.write(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
        shutil.copy(os.path.join(ROOT, 'data', 'messy', 'not-a-page.bin'), os.path.join(folder, 'page.txt'))
        r = self.fails(['extract', folder, '-o', os.path.join(self.tmp, 'p.json')], 'No programme pages to read')
        self.assertIn('skipped prospectus.pdf: it is a PDF', r.stdout)
        self.assertIn('skipped page.txt: the name ends in .txt but it is a zip archive', r.stdout)

    def test_invalid_plan_files(self):
        bad = os.path.join(self.tmp, 'bad.json')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('this is not json')
        self.fails(['board', bad], 'not a Final call plan file')
        other = os.path.join(self.tmp, 'other.json')
        with open(other, 'w', encoding='utf-8') as fh:
            fh.write('{"hello": 1}')
        for cmd in (['board', other], ['digest', other], ['export', other, '--out', self.tmp], ['report', other, '-o', os.path.join(self.tmp, 'r.html')]):
            self.fails(cmd, 'no programmes in it')
        self.fails(['board', os.path.join(self.tmp, 'missing.json')], 'No plan file at')
        odd = os.path.join(self.tmp, 'odd.json')
        with open(odd, 'w', encoding='utf-8') as fh:
            fh.write('{"programmes": [{}, null, 5]}')
        r = run('board', odd, '--as-of', '2026-12-02T09:00')
        self.assertEqual(r.returncode, 0, 'a bare programme is repaired, not refused: ' + r.stderr)
        self.assertIn('No date', r.stdout)
        self.assertIn('  Programme  ', r.stdout)
        self.assertNotIn(', Programme', r.stdout)

    def test_bad_options(self):
        self.fails(['board', 'plan.json', '--as-of', '2026-02-30'], 'use a date such as 2026-12-02')
        self.fails(['digest', 'plan.json', '--days', 'soon'], 'whole number of days')
        self.fails(['nonsense'], 'invalid choice')
        self.fails([], 'required')

    def test_help(self):
        r = run('--help')
        self.assertEqual(r.returncode, 0)
        self.assertIn('cd companion && python3 -m final_call', r.stdout)
        for cmd in ('extract', 'board', 'arrivals', 'digest', 'export', 'check-drafts', 'recheck', 'report'):
            self.assertIn(cmd, r.stdout)
            self.assertEqual(run(cmd, '--help').returncode, 0)


def read_text(path: str) -> str:
    with open(path, encoding='utf-8', newline='') as fh:
        return fh.read()


if __name__ == '__main__':
    unittest.main()
