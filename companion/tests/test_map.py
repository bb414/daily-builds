"""The thematic map: a fixed layout drawn as SVG exactly as the app draws it,
the map command and the map in the report. Expected values were checked
against the browser app's model."""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from in_their_words import cli
from in_their_words import model as M
from in_their_words import report as R

from .support import SAMPLE, sample_project

SVG = '{http://www.w3.org/2000/svg}'


def one_theme():
    p = M.new_project('One theme')
    M.add_transcript(p, 'interview 1.txt', 'Interviewer: What happened?\nPat Jones: The budget ran out. Nobody owned it. '
                     'The data was poor.\nInterviewer: And then?\nPat Jones: It stopped.\n')
    M.merge_codebook(p, M.parse_codebook('Theme,Code\nMoney,Budget\nMoney,Owner\nMoney,Unused\n')['codebook'])
    t = p['transcripts'][0]
    M.add_coding(p, t['id'], 1, 1, p['codebook']['codes'][0]['id'])
    M.add_coding(p, t['id'], 2, 2, p['codebook']['codes'][1]['id'])
    return p


class Layout(unittest.TestCase):
    def test_the_sample(self):
        m = M.thematic_map(sample_project(), {'data': True})
        self.assertEqual((m['width'], m['height'], len(m['themes']), len(m['codes']), len(m['links'])),
                         (1200, 780, 6, 15, 4))
        self.assertEqual([(t['x'], t['y']) for t in m['themes']],
                         [(720, 299.1), (770, 416), (720, 532.9), (483, 535.7), (430, 416), (483, 296.3)])
        self.assertEqual(len(M.thematic_map(sample_project(), {'data': True, 'minTurns': 1})['links']), 8)

    def test_the_same_coding_draws_the_same_map(self):
        p = sample_project()
        svg = M.thematic_map(p)
        self.assertEqual(M.thematic_map(p), svg)
        self.assertEqual(M.thematic_map(M.from_json(M.to_json(p))), svg)
        self.assertEqual(M.thematic_map(sample_project()), svg)

    def test_every_used_code_is_placed_once(self):
        p = sample_project()
        used = {s['code'] for s in p['segments']}
        m = M.thematic_map(p, {'data': True})
        self.assertEqual(sorted(c['id'] for c in m['codes']), sorted(used))
        self.assertEqual(sorted(c['id'] for th in m['themes'] for c in th['codes']), sorted(used))
        for c in m['codes']:
            self.assertEqual(c['side'], 'start' if c['x'] >= 600 else 'end')
            self.assertTrue(0 < c['x'] < 1200 and 0 < c['y'] < 780)

    def test_one_theme_sits_in_the_middle(self):
        p = one_theme()
        m = M.thematic_map(p, {'data': True})
        self.assertEqual((m['themes'][0]['x'], m['themes'][0]['y']), (600, 416))
        self.assertEqual([c['name'] for c in m['codes']], ['Budget', 'Owner'])  # the unused code is left out
        self.assertEqual([(c['x'], c['y'], c['r']) for c in m['codes']], [(900, 269.2, 15), (900, 562.8, 15)])
        self.assertIn('<text x="600" y="412.5" text-anchor="middle" fill="#0f1d38" font-size="16" font-weight="700">'
                      'Money</text>', M.thematic_map(p))

    def test_an_empty_study(self):
        p = M.new_project('Empty')
        self.assertEqual(M.thematic_map(p, {'data': True}),
                         {'width': 1200, 'height': 780, 'themes': [], 'codes': [], 'links': []})
        svg = M.thematic_map(p)
        self.assertEqual(svg.split('\n')[1:4], ['<title>Empty: thematic map</title>',
                                                '<rect width="1200" height="780" fill="#1e3a6f"/>',
                                                '<text x="24" y="36" fill="#eef3fc" font-size="20" font-weight="700">'
                                                'Empty</text>'])
        self.assertTrue(svg.endswith('in 2 or more answers.</text>\n</svg>'))
        ET.fromstring(svg)

    def test_names_are_escaped(self):
        p = M.new_project('A & B <study> "pilot"')
        M.add_transcript(p, 'interview 1.txt', 'Interviewer: Why?\nPat Jones: It cost too much.\nInterviewer: Ok.\n'
                         'Pat Jones: Yes.\n')
        M.merge_codebook(p, M.parse_codebook('Theme,Code\n"Risk & <sign-off>","Legal ""no"" & delay"\n')['codebook'])
        M.add_coding(p, p['transcripts'][0]['id'], 1, 1, p['codebook']['codes'][0]['id'])
        svg = M.thematic_map(p)
        root = ET.fromstring(svg)
        self.assertEqual(root.find(SVG + 'title').text, 'A & B <study> "pilot": thematic map')
        texts = [t.text for t in root.iter(SVG + 'text')]
        self.assertIn('Risk &', texts)
        self.assertIn('<sign-off>', texts)
        self.assertIn('Legal "no" & delay (1)', texts)
        for raw in ('Risk &amp;</text>', '&lt;sign-off&gt;</text>', 'Legal &quot;no&quot; &amp; delay (1)</text>',
                    '<title>A &amp; B &lt;study&gt; &quot;pilot&quot;: thematic map</title>'):
            self.assertIn(raw, svg)
        self.assertNotIn('<sign-off>', svg)

    def test_wrap_words(self):
        self.assertEqual(M.wrap_words('Supercalifragilisticexpialidocious and more', 16),
                         ['Supercalifragilisticexpialidocious', 'and more'])
        self.assertEqual(M.wrap_words(' lead  trail ', 16), ['lead trail '])
        self.assertEqual(M.wrap_words('', 16), [])
        self.assertEqual(M.wrap_words('People and trust at work today', 16), ['People and trust', 'at work today'])
        self.assertEqual(M.wrap_words('a b', 1), ['a', 'b'])

    def test_a_colour_the_app_does_not_know(self):
        p = one_theme()
        p['codebook']['themes'][0]['colour'] = 'mauve'
        svg = M.thematic_map(p)
        self.assertNotIn('undefined', svg)
        self.assertEqual(svg.count('fill="#f6ea4b"'), 3)  # the app falls back to yellow

    def test_a_theme_with_no_name(self):
        p = one_theme()
        p['codebook']['themes'][0]['name'] = ''
        svg = M.thematic_map(p)
        self.assertIn('font-weight="700">Untitled theme</text>', svg)
        self.assertNotIn('Infinity', svg)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Command(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='itw-map-')
        cls.project = os.path.join(cls.tmp, 'study.itw.json')
        run('build', SAMPLE, '-o', cls.project, '--recursive', '--second', 'assistant-coding.csv')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def read(self, name):
        with open(os.path.join(self.tmp, name), encoding='utf-8', newline='') as fh:
            return fh.read()

    def test_map(self):
        code, out, _ = run('map', self.project, '-o', os.path.join(self.tmp, 'map.svg'))
        self.assertEqual(code, 0)
        self.assertIn('6 themes, 15 codes and 4 links between codes that come up together in 2 or more answers.', out)
        self.assertEqual(self.read('map.svg'), M.thematic_map(M.from_json(self.read('study.itw.json'))))
        code, out, _ = run('map', self.project, '-o', os.path.join(self.tmp, 'map1.svg'), '--min-turns', '1')
        self.assertIn('8 links', out)
        self.assertIn('come up together in 1 or more answers.</text>', self.read('map1.svg'))

    def test_the_report_draws_the_map_in_the_themes_section(self):
        page = R.build_report(M.from_json(self.read('study.itw.json')))
        start = page.index('<section class="panel" id="themes"')
        section = page[start:page.index('</section>', start)]
        self.assertIn('<figure class="map"><svg role="img" viewBox="0 0 1200 780"', section)
        self.assertNotIn('http://', page)
        self.assertEqual(section.count('<circle '), 30)


if __name__ == '__main__':
    unittest.main()
