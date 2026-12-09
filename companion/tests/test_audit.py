"""The audit round: the app's fixes mirrored (checked against the browser
app's model), every command given bad or large input, every file the
companion writes opened again, and the help text."""

import contextlib
import csv
import io
import json
import os
import random
import re
import shutil
import tempfile
import time
import unittest
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

from in_their_words import cli
from in_their_words import model as M
from in_their_words.jsutil import js_ci_pattern

from .support import SAMPLE, project_from

COMMANDS = ['build', 'anonymise', 'agree', 'report', 'export', 'qdpx', 'guide', 'search', 'map', 'pack', 'second',
            'suggest', 'dump']


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def cues(lines):
    return 'WEBVTT\n\n' + '\n'.join('00:00:0%d.000 --> 00:00:0%d.900\n%s\n' % (i, i, l) for i, l in enumerate(lines))


class MirroredFixes(unittest.TestCase):
    def test_caption_prefixes_that_are_not_names(self):
        p = M.new_project('T')
        t = M.add_transcript(p, 'interview 1.vtt', cues(['Priya: We started small.', 'Bottom line: it failed.',
                                                         'One more point: the data.', 'Sam Ellery: Why?',
                                                         'Note: check this.', 'Okay so: fine.']))
        self.assertEqual([(M.speaker_of(t, u['speaker'])['label'], u['text']) for u in t['turns']],
                         [('Priya', 'We started small. Bottom line: it failed. One more point: the data.'),
                          ('Sam Ellery', 'Why? Note: check this. Okay so: fine.')])
        self.assertTrue(M.looks_like_name('Sam Ellery'))
        self.assertFalse(M.looks_like_name('Bottom line'))
        self.assertFalse(M.looks_like_name('Anne Marie Jo Fry'))

    def test_more_codebook_headings(self):
        names = lambda text: [c['name'] for c in M.parse_codebook(text)['codebook']['codes']]
        self.assertEqual(names('Theme,Tags\nMoney,Cost\nPeople,Trust\n'), ['Cost', 'Trust'])
        self.assertEqual(names('Theme,Sub themes\nMoney,Cost\n'), ['Cost'])

    def test_a_hit_inside_a_name_becomes_the_whole_replacement(self):
        p = M.new_project('T')
        M.add_transcript(p, 'interview-01.txt', 'Interviewer: How was it?\nAlex Moss: The budget was tight. Alex Moss '
                         'said we were measuring the wrong thing. Ask Moss or alex.\nInterviewer: And?\nAlex Moss: Fine.')
        sent = p['transcripts'][0]['sentences'][2]['text']
        moved = lambda spans: M.redact_spans(p, sent, spans)['spans']
        self.assertEqual(M.redact_spans(p, sent, [])['text'], 'P01 said we were measuring the wrong thing.')
        self.assertEqual([moved(s) for s in ([[0, 4]], [[5, 9]], [[2, 7]], [[0, 9], [10, 14]], [[15, 17]], [[9, 9]])],
                         [[[0, 3]], [[0, 3]], [[0, 3]], [[0, 3], [4, 8]], [[9, 11]], [[3, 3]]])
        parts = lambda q: [[(x['text'], x['hit']) for x in M.kwic(p, h, True, 60)['parts']] for h in M.search(p, q)['hits']]
        self.assertEqual(parts('moss'), [[('', False), ('P01', True), (' said we were measuring the wrong thing.', False)],
                                         [('Ask ', False), ('Moss', True), (' or alex.', False)]])  # an everyday word, unticked
        self.assertEqual(parts('"moss said"'), [[('', False), ('P01 said', True),
                                                 (' we were measuring the wrong thing.', False)]])

    def test_names_as_written_and_phrases_in_any_case(self):
        p = project_from({'a.txt': 'Q: Hi?\nJo Fry: Hello.\nlee wong: Hi.\nQ: Ok?\nJo Fry: Yes.\nlee wong: Fine.\n'})
        self.assertEqual(M.redact(p, 'LEE WONG, Jo and JO FRY'), 'P01-2, P01-1 and P01-1')
        q = M.new_project('T')
        M.add_transcript(q, 'interview-01.txt', 'Interviewer: How was it?\nAlex Moss: The budget was tight. The '
                         'BUDGET and the Budget.\nInterviewer: And?\nAlex Moss: Fine.')
        self.assertEqual(M.add_redaction(q, 'THE BUDGET', '[money]')['count'], 3)
        self.assertEqual(M.redact(q, 'The budget and the Budget and THE BUDGET.'), '[money] and [money] and [money].')
        self.assertEqual(M.red_key({'text': 'Jo', 'kind': 'speaker'}), '=Jo')
        self.assertEqual(M.red_key({'text': 'A@B.org', 'kind': 'email'}), '~a@b.org')
        self.assertEqual(M.ci_pattern('Zo\u00eb-1 \u00df'), '[zZ][oO][\u00eb\u00cb]\\-1\\ \u00df')

    def test_case_as_the_app_compares_it(self):
        # Long s and the Kelvin sign do not count as s and k, but the three Greek sigmas are one letter.
        self.assertEqual(js_ci_pattern('sk'), '[Ss][Kk]')
        self.assertEqual(js_ci_pattern('\u03c3'), '[\u03a3\u03c2\u03c3]')
        self.assertEqual(M.count_occurrences('Sk \u017fk SK sk', 'sk', True), 3)

    def test_pack_details_are_anonymised(self):
        p = M.build_from_files([{'name': 'interview 1.txt', 'data': 'Interviewer: Where do you work?\nDana Whitfield: At '
                                 'Harlow Logistics.\nInterviewer: Ok.\nDana Whitfield: Yes.\n'},
                                {'name': 'participants.csv', 'data': 'Participant,Employer,Manager\nP1,Harlow Logistics,'
                                 'Dana\n'}], 'S')
        self.assertEqual(M.anonymised_copy(p)['transcripts'][0]['attrs'], {'Employer': '[organisation]',
                                                                           'Manager': 'P01'})

    def test_identifiers_are_found_once_after_the_transcripts(self):
        p = M.build_from_files([
            {'name': 'interview 1.txt', 'data': 'Interviewer: Hi?\nJo Fry: Hello, I work at Harlow Logistics.\n'
                                                'Interviewer: Ok.\nJo Fry: Yes.\n'},
            {'name': 'interview 2.txt', 'data': 'Interviewer: Hi?\nLee Wong: I joined Brook & Vale. Jo Fry was there.\n'
                                                'Interviewer: Ok.\nLee Wong: Fine.\n'},
            {'name': 'codes.csv', 'data': 'Theme,Code\nMoney,Cost\n'}], 'S')
        self.assertEqual([(r['text'], r['kind']) for r in p['redactions']],
                         [('Jo Fry', 'speaker'), ('Jo', 'speaker'), ('Fry', 'speaker'), ('Lee Wong', 'speaker'),
                          ('Lee', 'speaker'), ('Wong', 'speaker'), ('Harlow Logistics', 'organisation'),
                          ('Brook & Vale', 'organisation')])
        q = M.new_project('T')
        M.add_transcript(q, 'a.txt', 'Interviewer: Hi?\nJo Fry: Hello.\n', {'defer': True})
        self.assertEqual(q['redactions'], [])
        M.refresh_identifiers(q)
        self.assertEqual([r['text'] for r in q['redactions']], ['Jo Fry', 'Jo', 'Fry'])

    def test_a_guide_file_with_no_questions_keeps_the_guide(self):
        p = M.build_from_files([{'name': 'interview 1.txt', 'data': 'Interviewer: What went wrong?\nJo Fry: Hello.\n'},
                                {'name': 'guide.txt', 'data': '1. What went wrong?\n'},
                                {'name': 'questions.txt', 'data': 'Just a heading\n'}], 'S')
        self.assertEqual(([q['text'] for q in p['guide']], p['guideMap']), (['What went wrong?'], {}))
        tid = p['transcripts'][0]['id']
        M.set_guide_match(p, tid, 'q1', 0)
        M.remove_transcript(p, tid)
        self.assertEqual(p['guideMap'], {})

    def test_before_discussion(self):
        p = project_from({'interview 1.txt': 'Q: Why?\nA: The budget had gone. Nobody owned it.\n'},
                         'Theme,Code\nMoney,Budget\n')
        self.assertIsNone(M.before_of(p))
        M.add_coding(p, p['transcripts'][0]['id'], 1, 1, p['codebook']['codes'][0]['id'])
        M.import_second_coder(p, 'Transcript,Code,Quote\nP1,Budget,The budget had gone.\n')
        p['second']['before']['transcripts'] = []
        self.assertEqual(M.before_of(p)['transcripts'], [p['transcripts'][0]['id']])


class BadInput(unittest.TestCase):
    """Every command finishes with one clear line and a non-zero exit code."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='itw-audit-')
        rng = random.Random(1)

        def path(*parts):
            return os.path.join(cls.tmp, *parts)
        os.makedirs(path('empty-folder'))
        open(path('empty.itw.json'), 'w').close()
        with open(path('other.json'), 'w') as fh:
            json.dump({'a': 1}, fh)
        with open(path('newer.itw.json'), 'w') as fh:
            json.dump({'app': 'in-their-words', 'version': 99}, fh)
        with open(path('binary.txt'), 'wb') as fh:
            fh.write(bytes(rng.randrange(256) for _ in range(3000)))
        os.makedirs(path('binary-folder'))
        shutil.copy(path('binary.txt'), path('binary-folder', 'interview 1.txt'))
        os.makedirs(path('damaged-docx'))
        with open(path('damaged-docx', 'interview 2.docx'), 'wb') as fh:
            fh.write(b'PK\x03\x04' + bytes(rng.randrange(256) for _ in range(500)))
        os.makedirs(path('zip-no-transcripts'))
        with zipfile.ZipFile(path('zip-no-transcripts', 'bundle.zip'), 'w') as z:
            z.writestr('photo.png', b'\x89PNG\r\n\x1a\n' + bytes(100))
        cls.inputs = {name: path(name) for name in ('empty-folder', 'empty.itw.json', 'other.json', 'newer.itw.json',
                                                     'binary.txt', 'binary-folder', 'damaged-docx',
                                                     'zip-no-transcripts')}
        cls.inputs['missing'] = path('missing', 'x.itw.json')
        cls.out = path('out')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def argv(self, command, src):
        o = os.path.join(self.out, command)
        return {'build': ['build', src, '-o', o + '.itw.json'], 'anonymise': ['anonymise', src, '-o', o],
                'agree': ['agree', src, src, '--project', src], 'report': ['report', src, '-o', o + '.html'],
                'export': ['export', src, '--to', o], 'qdpx': ['qdpx', src, '-o', o + '.qdpx'], 'guide': ['guide', src],
                'search': ['search', src, 'budget'], 'map': ['map', src, '-o', o + '.svg'],
                'pack': ['pack', src, '-o', o + '.zip'], 'second': ['second', src, src],
                'suggest': ['suggest', src], 'dump': ['dump', src]}[command]

    def test_every_command_fails_cleanly(self):
        for name, src in self.inputs.items():
            for command in COMMANDS:
                if command == 'dump' and os.path.isdir(src):
                    continue  # the parity summary of a folder, as the app's model reads it
                with self.subTest(input=name, command=command):
                    code, out, err = run(*self.argv(command, src))
                    self.assertNotEqual(code, 0)
                    self.assertNotIn('Traceback', out + err)
                    self.assertNotIn('Errno', err)
                    self.assertEqual(len(err.strip().splitlines()), 1, err)
                    self.assertTrue(err.startswith('Could not finish: '), err)
                    self.assertFalse(os.path.exists(os.path.join(self.out, command + '.itw.json')))

    def test_the_messages_say_what_is_wrong(self):
        expect = {
            ('empty-folder', 'build'): 'There are no files to read in',
            ('empty-folder', 'report'): 'There are no transcripts to report on.',
            ('binary-folder', 'build'): 'could be read as a transcript, codebook or interview guide',
            ('zip-no-transcripts', 'build'): 'could be read as a transcript, codebook or interview guide',
            ('missing', 'map'): 'There is nothing at',
            ('empty.itw.json', 'report'): 'empty.itw.json: This is not a project file (it is not valid JSON).',
            ('other.json', 'search'): 'other.json: This JSON file was not saved by In their words.',
            ('newer.itw.json', 'pack'): 'newer.itw.json: This project was saved by a newer version of In their words.',
            ('binary.txt', 'export'): 'binary.txt is not a saved project (.itw.json) or a folder of study files.',
            ('empty-folder', 'agree'): 'empty-folder is a folder: give a coding table (.csv) or a saved project',
            ('empty.itw.json', 'dump'): 'empty.itw.json is not a folder.',
        }
        for (name, command), message in expect.items():
            with self.subTest(input=name, command=command):
                self.assertIn(message, run(*self.argv(command, self.inputs[name]))[2])
        code, out, _ = run('build', self.inputs['binary-folder'], '-o', os.path.join(self.out, 'b.itw.json'))
        self.assertIn('Could not read it: It is not a text file (it may be a picture, a PDF or a damaged file).', out)
        code, out, _ = run('build', self.inputs['damaged-docx'], '-o', os.path.join(self.out, 'b.itw.json'))
        self.assertIn('Could not read it: This does not look like a zip or Word file.', out)
        code, out, _ = run('build', self.inputs['zip-no-transcripts'], '-o', os.path.join(self.out, 'b.itw.json'))
        self.assertIn('Could not open it: There are no transcripts, codebooks or tables inside it.', out)

    def test_a_large_transcript(self):
        rng = random.Random(2)
        words = 'budget pilot owner data trust staff measure the and of it was we to in'.split()
        folder = os.path.join(self.tmp, 'large')
        os.makedirs(folder, exist_ok=True)
        lines = []
        for i in range(12000):
            lines.append(('Interviewer: ' if i % 2 == 0 else 'Priya Lund: ')
                         + ' '.join(rng.choice(words) for _ in range(rng.randint(5, 30))) + '.')
        with open(os.path.join(folder, 'interview 1.txt'), 'w') as fh:
            fh.write('\n'.join(lines))
        project = os.path.join(self.out, 'large.itw.json')
        start = time.time()
        self.assertEqual(run('build', folder, '-o', project)[0], 0)
        for argv in (['search', project, 'budget OR "the data"', '--quiet'], ['report', project, '-o', project + '.html'],
                     ['map', project, '-o', project + '.svg'], ['pack', project, '-o', project + '.zip']):
            self.assertEqual(run(*argv)[0], 0, argv)
        self.assertLess(time.time() - start, 120)


class _Balance(HTMLParser):
    VOID = {'meta', 'br', 'hr', 'img', 'input', 'link', 'col', 'rect', 'circle', 'line', 'path'}

    def __init__(self):
        super().__init__()
        self.stack, self.errors = [], []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in ('src', 'href') and v and not v.startswith('#'):
                self.errors.append('%s=%s' % (k, v))
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append('</%s>' % tag)
        else:
            self.stack.pop()


class WrittenFiles(unittest.TestCase):
    """Every file the commands write opens again."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='itw-files-')
        d = cls.tmp
        proj = os.path.join(d, 'study.itw.json')
        run('build', SAMPLE, '-o', proj, '--recursive', '--second', 'assistant-coding.csv')
        for argv in (['anonymise', proj, '-o', os.path.join(d, 'anon')], ['report', proj, '-o', os.path.join(d, 'r.html')],
                     ['export', proj, '--to', os.path.join(d, 'export')], ['qdpx', proj, '-o', os.path.join(d, 's.qdpx')],
                     ['guide', proj, '-o', os.path.join(d, 'g.csv'), '--html', os.path.join(d, 'g.html')],
                     ['search', proj, 'budget OR "the data" measur*', '--quiet', '-o', os.path.join(d, 's.csv')],
                     ['map', proj, '-o', os.path.join(d, 'm.svg')], ['pack', proj, '-o', os.path.join(d, 'p.zip')],
                     ['suggest', proj, '-o', os.path.join(d, 'sg.csv')],
                     ['agree', proj, os.path.join(SAMPLE, 'assistant-coding.csv'), '--project', proj, '--csv',
                      os.path.join(d, 'a.csv')]):
            assert run(*argv)[0] == 0, argv

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def files(self, *ends):
        return [os.path.join(r, n) for r, _, ns in os.walk(self.tmp) for n in ns if n.endswith(ends)]

    def test_csv_rows_have_the_same_number_of_columns(self):
        found = self.files('.csv')
        self.assertGreaterEqual(len(found), 9)
        for f in found:
            with open(f, encoding='utf-8-sig', newline='') as fh:
                text = fh.read()
            rows = list(csv.reader(io.StringIO(text, newline='')))
            self.assertEqual(len({len(r) for r in rows}), 1, f)
            self.assertEqual(M.parse_csv(text), rows, f)

    def test_zips_test_clean_and_their_xml_parses(self):
        found = self.files('.docx', '.zip', '.qdpx')
        self.assertGreaterEqual(len(found), 5)
        for f in found:
            with zipfile.ZipFile(f) as z:
                self.assertIsNone(z.testzip(), f)
                for n in z.namelist():
                    if n.endswith(('.xml', '.rels', '.qde')):
                        ET.fromstring(z.read(n))
                    elif n.endswith('.json'):
                        M.from_json(z.read(n).decode('utf-8'))

    def test_html_is_balanced_with_no_requests_and_svg_parses(self):
        for f in self.files('.html'):
            with open(f, encoding='utf-8') as fh:
                page = fh.read()
            b = _Balance()
            b.feed(page)
            b.close()
            self.assertEqual((b.stack, b.errors), ([], []), f)
            for banned in ('http://', 'https://', '<script', '@import', 'url('):
                self.assertNotIn(banned, page, f)
        for f in self.files('.svg'):
            ET.parse(f)
        for f in self.files('.itw.json'):
            with open(f, encoding='utf-8') as fh:
                M.from_json(fh.read())


class Help(unittest.TestCase):
    def test_every_command_is_listed_and_every_option_explained(self):
        code, out, _ = None, io.StringIO(), None
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(['--help'])
        for command in COMMANDS:  # however this Python's argparse lays the list out
            self.assertRegex(out.getvalue(), r'(?m)^\s+' + command + r'(\s|$)')
        parser = cli.make_parser()
        subs = next(a for a in parser._actions if a.dest == 'command').choices
        self.assertEqual(sorted(subs), sorted(COMMANDS))
        for name, sp in subs.items():
            self.assertTrue(sp.description and sp.description.endswith('.'), name)
            for action in sp._actions:
                self.assertTrue(action.help, '%s %s' % (name, action.dest))
            for word in ('anonymize', 'color', 'organize', 'analyze', 'center', 'license '):
                self.assertNotIn(word, sp.format_help().lower(), name)


if __name__ == '__main__':
    unittest.main()
