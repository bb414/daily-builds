"""Parity: the Python package must give exactly what the JavaScript model gives.

Runs `node tests/js/dump.js`, which prints, for every sample (and a set of
made-up inputs), the events, findings, calendars, every .ics, the CSVs,
the hours, the person messages, the changes and the .xlsx bytes, followed by
a few thousand generated inputs pushed through the small readers (times,
dates, shift cells, repeat rules, time-zone offsets, wall times either side
of every clock change, zone-name spellings, bank holidays, names against
names, first names for messages). The same inputs go through the Python package here and the two
are compared field by field; a failure names the first place they differ.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import unittest

from tests.py.parity_dump import ROOT, first_difference, run_case, run_units

NODE = shutil.which('node')


def app_is_current():
    """Whether the model inside app/index.html is the one tools/build_app.py makes from src/model."""
    spec = importlib.util.spec_from_file_location('build_app', os.path.join(ROOT, 'tools', 'build_app.py'))
    build_app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_app)
    with open(os.path.join(ROOT, 'app', 'index.html'), encoding='utf-8') as f:
        html = f.read()
    a, b = html.find('/* MODEL START */'), html.find('/* MODEL END */')
    return a >= 0 and b >= 0 and html[a:b + len('/* MODEL END */')] == build_app.model_js()


@unittest.skipUnless(NODE, 'node is not installed, so the JavaScript side of the parity check cannot run')
class ParityTest(unittest.TestCase):
    dump = None

    @classmethod
    def setUpClass(cls):
        cls.app_current = app_is_current()
        proc = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'js', 'dump.js')], cwd=ROOT, capture_output=True, timeout=600)
        if proc.returncode != 0:
            raise RuntimeError('node tests/js/dump.js failed:\n' + proc.stderr.decode('utf-8', 'replace'))
        cls.dump = json.loads(proc.stdout.decode('utf-8'))

    def test_app_is_built_from_the_sources(self):
        # dump.js loads the model from app/index.html, as the shipped page does; it must match src/model
        self.assertTrue(self.app_current, 'app/index.html is out of date with src/model: run python3 tools/build_app.py')

    def test_every_case_matches(self):
        self.assertGreater(len(self.dump['cases']), 20)
        for c in self.dump['cases']:
            with self.subTest(case=c['name']):
                py = run_case(c, self.dump['today'], self.dump['now'])
                diff = first_difference(c['out'], py)
                if diff:
                    self.fail('Case %r differs at %s' % (c['name'], diff))

    def test_small_readers_match_on_generated_inputs(self):
        u = self.dump['units']
        py = run_units(u)
        for section in ('results', 'nums', 'rules', 'zones', 'clocks', 'around', 'zoneNames', 'holidays', 'names', 'firsts'):
            self.assertEqual(len(u[section]), len(py[section]), section)
            for i, (a, b) in enumerate(zip(u[section], py[section])):
                diff = first_difference(a, b, '%s[%d]' % (section, i))
                if diff:
                    shown = u['strings'][i] if section == 'results' else (u['numbers'][i] if section == 'nums' else '')
                    self.fail('Unit check differs for input %r at %s' % (shown, diff))

    def test_every_sample_is_covered(self):
        names = {c['name'] for c in self.dump['cases']}
        for d in ('samples', os.path.join('samples', 'awkward')):
            for f in sorted(os.listdir(os.path.join(ROOT, d))):
                if f == 'make_samples.py' or not os.path.isfile(os.path.join(ROOT, d, f)):
                    continue
                self.assertIn(d.replace(os.sep, '/') + '/' + f, names)


if __name__ == '__main__':
    unittest.main()
