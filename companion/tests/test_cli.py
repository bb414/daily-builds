"""Every command of the command line, run on the sample into a temporary folder."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from in_their_words import cli
from in_their_words import model as M

from .support import FIXTURES, ROOT, SAMPLE


def read(path, encoding='utf-8'):
    with open(path, encoding=encoding, newline='') as fh:
        return fh.read()


def read_bytes(path):
    with open(path, 'rb') as fh:
        return fh.read()


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Cli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='itw-')
        cls.project = os.path.join(cls.tmp, 'study.itw.json')
        cls.build = run('build', SAMPLE, '-o', cls.project, '--second', 'assistant-coding.csv', '--recursive',
                        '--name', 'Pilots study')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def test_build(self):
        code, out, _ = self.build
        self.assertEqual(code, 0)
        self.assertIn('Read 13 files from', out)
        self.assertIn('Transcript (P05), read as Typed transcript with speaker labels: 14 turns, 312 words.', out)
        self.assertIn('Read \u201cInt\u201d as the same person as \u201cInterviewer\u201d.', out)
        self.assertIn('Skipped line 36 (a note from the recording tool, not speech): END OF RECORDING', out)
        self.assertIn('Matched only loosely, so check them: Lack of ownership post-pilot', out)
        self.assertIn('Second coder: 43 quotes, 34 word for word, 2 nearly, 4 paraphrased, 3 not in any transcript.', out)
        p = M.from_json(read(self.project))
        self.assertEqual((p['name'], len(p['transcripts']), len(p['segments'])), ('Pilots study', 8, 49))
        self.assertEqual(p['second']['name'], 'assistant-coding')

    def test_build_without_sub_folders_says_so(self):
        code, out, _ = run('build', SAMPLE, '-o', self.path('flat.itw.json'))
        self.assertEqual(code, 0)
        self.assertIn('Left out the sub-folder transcripts; add --recursive to read it too.', out)

    def test_build_reads_zips_of_transcripts(self):
        folder = self.path('zipped')
        os.makedirs(folder)
        with zipfile.ZipFile(os.path.join(folder, 'batch.zip'), 'w') as z:
            z.write(os.path.join(SAMPLE, 'transcripts', 'interview-06-wexcombe.srt'), 'batch/interview-06-wexcombe.srt')
            z.write(os.path.join(SAMPLE, 'transcripts', 'Interview 4 Marcus Feld - Transcript.docx'),
                    'batch/Interview 4 Marcus Feld - Transcript.docx')
            z.writestr('__MACOSX/._junk.txt', 'junk')
        with open(os.path.join(folder, 'broken.zip'), 'wb') as fh:
            fh.write(b'not a zip')
        code, out, _ = run('build', folder, '-o', self.path('zipped.itw.json'))
        self.assertEqual(code, 0)
        self.assertIn('Transcript (P06), read as SubRip captions (.srt)', out)
        self.assertIn('Transcript (P04), read as Word document', out)
        self.assertIn('Could not open it: This does not look like a zip or Word file', out)

    def test_build_a_messy_folder(self):
        code, out, _ = run('build', os.path.join(FIXTURES, 'messy-one'), '-o', self.path('messy.itw.json'),
                           '--second', 'second.csv', '--recursive')
        self.assertEqual(code, 0)
        self.assertIn('Codes with no match in the codebook: Totally unrelated thing.', out)
        self.assertIn('Participant details: 5 participants matched.', out)  # "Unknown" no longer matches a placeholder
        self.assertIn('No speaker labels found', out)
        self.assertIn('extra interview.txt', out)  # read from inside bundle.zip

    def test_build_reports_header_lines_footers_and_replaced_coders(self):
        code, out, _ = run('build', os.path.join(FIXTURES, 'messy-three'), '-o', self.path('three.itw.json'),
                           '--second', 'second.csv')
        self.assertEqual(code, 0)
        self.assertIn('Skipped line 1 (says who is who; not speech): Interviewer: Sam Ellery', out)
        self.assertIn('(a note from the recording tool, not speech): Meeting ended after 12 minutes', out)
        self.assertIn('Read as a second coder (0 quotes), then replaced by second.csv.', out)
        self.assertIn('Agreement before any discussion: pooled kappa 0.69 (substantial), 4 disagreements.', out)

    def test_build_errors(self):
        code, _, err = run('build', self.path('nowhere'), '-o', self.path('x.json'))
        self.assertEqual(code, 1)
        self.assertIn('is not a folder', err)

    def test_anonymise(self):
        outdir = self.path('anon')
        code, out, _ = run('anonymise', self.project, '-o', outdir)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(outdir)), ['P0%d.txt' % i for i in range(1, 9)])
        key_path = self.path('anon-pseudonym-key.csv')  # beside the folder, not in it
        self.assertIn('Wrote the pseudonym key to %s, outside that folder.' % key_path, out)
        text = read(os.path.join(outdir, 'P01.txt'), 'utf-8-sig')
        self.assertTrue(text.startswith('P01 transcript'))
        self.assertNotIn('Priya', text)
        key = M.parse_csv(read(key_path))
        self.assertEqual(key[0], ['Real name', 'Pseudonym', 'File'])
        self.assertIn(['Priya Lund', 'P01', 'P01.txt'], key)
        self.assertIn(['Sam Ellery', 'Interviewer', 'P01.txt'], key)
        self.assertNotIn('Interviewer', [r[0] for r in key])  # role words are not names
        self.assertIn('Warning: Keep the pseudonym key apart from the anonymised transcripts', out)

    def test_anonymise_a_folder_with_the_key_elsewhere(self):
        key = self.path('safe', 'key.csv')
        code, out, _ = run('anonymise', SAMPLE, '-o', self.path('anon2'), '--key', key)
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(key))
        self.assertEqual(sorted(os.listdir(self.path('anon2')))[-1], 'P08.txt')
        self.assertFalse(os.path.exists(self.path('anon2-pseudonym-key.csv')))

    def test_agree(self):
        csv = self.path('agree.csv')
        code, out, _ = run('agree', self.project, os.path.join(SAMPLE, 'assistant-coding.csv'),
                           os.path.join(SAMPLE, 'my-coding.csv'), '--project', self.project, '--csv', csv)
        self.assertEqual(code, 0)
        self.assertIn('Agreement on 138 participant sentences in 8 transcripts coded by every coder:', out)
        self.assertIn('Pooled Cohen\u2019s kappa, A v B: 0.54 (moderate on the Landis and Koch scale).', out)
        self.assertRegex(out, 'Krippendorff\u2019s alpha across all 3 coders: 0\\.\\d\\d\\.')
        rows = M.parse_csv(read(csv))
        self.assertEqual(rows[-1][:5], ['All codes (pooled)', '', '0.54', '1.00', '0.54'])

    def test_agree_needs_two_codings(self):
        code, _, err = run('agree', os.path.join(SAMPLE, 'my-coding.csv'), '--project', self.project)
        self.assertEqual(code, 1)
        self.assertIn('at least two codings', err)

    def test_report(self):
        html = self.path('report.html')
        code, out, _ = run('report', self.project, '-o', html)
        self.assertEqual(code, 0)
        page = read(html)
        self.assertTrue(page.startswith('<!DOCTYPE html>'))
        for banned in ('<script', '<link', '@import', 'url(', 'http://', 'https://', chr(0x2014)):
            self.assertNotIn(banned, page)
        for want in ('<meta name="viewport"', '@media print', '#1e3a6f', '#172f5b', '#eef3fc', '<svg', 'Theme strength',
                     'Framework matrix', 'Codebook', 'Saturation', 'Interview checks', 'Quote check and agreement',
                     'Guest, Namey and Chen (2020)', 'Landis and', '#f6ea4b', '#ff82b8'):
            self.assertIn(want, page)
        self.assertNotIn('Priya', page)
        code, out, _ = run('report', self.project, '-o', self.path('real.html'), '--real-names')
        self.assertIn('Priya', read(self.path('real.html')))
        self.assertIn('keep it within the research team', out)

    def test_export(self):
        outdir = self.path('export')
        code, out, _ = run('export', self.project, '--to', outdir)
        self.assertEqual(code, 0)
        names = ['pilots-study-findings.docx', 'pilots-study-findings.md', 'pilots-study-codebook.docx',
                 'pilots-study-thematic-map.svg', 'pilots-study-framework-matrix.csv', 'pilots-study-coded-excerpts.csv',
                 'pilots-study-question-by-question.csv', 'pilots-study-transcripts-anonymised.zip',
                 'pilots-study-report.html', 'pilots-study.itw.json', 'pilots-study-codebook.csv',
                 'pilots-study-agreement.csv', 'pilots-study-quote-check.csv']
        self.assertEqual(out.split('\n')[1:14], ['  ' + n for n in names])  # in the app's order
        self.assertEqual(sorted(os.listdir(outdir)), sorted(names))
        for n in ('pilots-study-findings.docx', 'pilots-study-codebook.docx', 'pilots-study-transcripts-anonymised.zip'):
            with zipfile.ZipFile(os.path.join(outdir, n)) as z:
                self.assertIsNone(z.testzip())
        raw = read_bytes(os.path.join(outdir, 'pilots-study-coded-excerpts.csv'))
        self.assertTrue(raw.startswith(b'\xef\xbb\xbfParticipant,Transcript,'))
        self.assertIn(b'\r\n', raw)
        self.assertNotIn('Priya', read(os.path.join(outdir, 'pilots-study-report.html')))
        saved = M.from_json(read(os.path.join(outdir, 'pilots-study.itw.json')))
        self.assertEqual(len(saved['segments']), 49)
        code, _, _ = run('export', self.project, '--to', self.path('export-real'), '--real-names')
        self.assertIn('pilots-study-transcripts.zip', os.listdir(self.path('export-real')))
        self.assertTrue(M.from_json(read(self.path('export-real', 'pilots-study.itw.json')))['settings']['anonymise'])

    def test_qdpx(self):
        a, b = self.path('a.qdpx'), self.path('b.qdpx')
        self.assertEqual(run('qdpx', self.project, '-o', a, '--user', 'Ana')[0], 0)
        run('qdpx', self.project, '-o', b, '--user', 'Ana')
        self.assertEqual(read_bytes(a), read_bytes(b))
        saved = json.loads(read(self.project))['saved']
        with zipfile.ZipFile(a) as z:
            self.assertEqual(len([n for n in z.namelist() if n.startswith('sources/')]), 8)
            self.assertIn('creationDateTime="%s"' % saved, z.read('project.qde').decode('utf-8'))

    def test_suggest(self):
        csv = self.path('suggestions.csv')
        code, out, _ = run('suggest', self.project, '-o', csv)
        self.assertEqual(code, 0)
        rows = M.parse_csv(read(csv))
        self.assertEqual(rows[0], ['Participant', 'Time', 'Sentence', 'Suggested code', 'Theme', 'Matched terms'])
        self.assertEqual(len(rows) - 1, len(M.suggestions(M.from_json(read(self.project)))))
        code, out, _ = run('suggest', self.project, '--limit', '2')
        self.assertIn('-> Benefits hard to measure (saving)', out)
        self.assertIn('Use -o suggestions.csv to keep them all.', out)

    def test_dump_prints_the_parity_summary(self):
        env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, 'companion'))
        res = subprocess.run([sys.executable, '-m', 'in_their_words', 'dump', 'sample', '--second', 'assistant-coding.csv'],
                             cwd=ROOT, env=env, capture_output=True, check=True)
        out = json.loads(res.stdout.decode('utf-8'))
        self.assertEqual(list(out)[:4], ['transcripts', 'redactions', 'codebook', 'segments'])
        self.assertEqual(out['agreement']['pooled'], 0.5373)
        self.assertEqual(out['second']['before'], {'pooled': 0.5373, 'pooledLabel': 'moderate', 'units': 138,
                                                   'disagreements': 39})
        self.assertTrue(re.match(r'\ufeffParticipant,', out['files']['segments.csv']))

    def test_hide_names_the_detector_missed(self):
        code, out, _ = run('report', self.project, '-o', self.path('hidden.html'), '--hide', 'claims', '--hide',
                           'contact centre=[team]', '--hide', 'a=b=')
        self.assertEqual(code, 0)
        self.assertIn('Also hiding: claims (as [redacted]); contact centre (as [team]); a=b (as [redacted]).', out)
        page = read(self.path('hidden.html'))
        self.assertNotIn('contact centre', page.lower())
        self.assertIn('[team]', page)
        self.assertEqual(cli.parse_hide('Jo Fry'), ('Jo Fry', None))
        self.assertEqual(cli.parse_hide('Jo Fry=[colleague]'), ('Jo Fry', '[colleague]'))
        self.assertEqual(cli.parse_hide('www.example.org/?a=b='), ('www.example.org/?a=b', None))
        code, out, _ = run('anonymise', self.project, '-o', self.path('anon3'), '--hide', 'Head of Operations=[role]')
        self.assertNotIn('Head of Operations', read(self.path('anon3', 'P01.txt'), 'utf-8-sig'))
        code, out, _ = run('pack', self.project, '-o', self.path('hidden-pack.zip'), '--hide', 'claims')
        with zipfile.ZipFile(self.path('hidden-pack.zip')) as z:
            self.assertNotIn(' claims', z.read('transcripts/P01.txt').decode('utf-8-sig'))
        code, out, _ = run('report', self.project, '-o', self.path('real2.html'), '--real-names', '--hide', 'claims')
        self.assertIn('Real names are shown in this output, so nothing is hidden', out)
        self.assertFalse(M.from_json(read(self.project))['redactions'][-1].get('custom'))  # the project is unchanged

    def test_file_slug(self):
        self.assertEqual(cli.file_slug('Pilots study'), 'pilots-study')
        self.assertEqual(cli.file_slug('  AI pilots (invented) 2026!'), 'ai-pilots-2026')
        self.assertEqual(cli.file_slug('***'), 'study')
        self.assertEqual(cli.file_slug(''), 'study')

    def test_help_and_version(self):
        with self.assertRaises(SystemExit):
            run('--version')
        code, out, err = run('suggest', self.path('missing.json'))
        self.assertEqual(code, 1)
        self.assertIn('There is nothing at', err)


if __name__ == '__main__':
    unittest.main()
