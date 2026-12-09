"""Parity between the browser app's model (JavaScript) and the Python companion.

For each folder, `node tests/dump_model.js FOLDER` and
`python -m in_their_words dump FOLDER` must print JSON that is equal after
parsing: numbers within 1e-9 (1 and 1.0 are equal), dictionary key order
ignored, list order and strings exact. Projects saved by one side must open in
the other, and the Word documents must hold the same XML.

Run from the repository root: python3 -m unittest tests.test_parity
The tests are skipped when Node.js is not installed.
"""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, 'companion')
FIXTURES = os.path.join(COMPANION, 'tests', 'fixtures')
NODE = shutil.which('node')

CASES = [
    ('sample', 'sample', 'assistant-coding.csv'),
    ('messy-one', os.path.join(FIXTURES, 'messy-one'), 'second.csv'),
    ('messy-one without a named second coder', os.path.join(FIXTURES, 'messy-one'), None),
    ('messy-two', os.path.join(FIXTURES, 'messy-two'), None),
    ('messy-three', os.path.join(FIXTURES, 'messy-three'), 'second.csv'),
    ('messy-four', os.path.join(FIXTURES, 'messy-four'), None),
]

INTEROP_JS = r"""
const fs = require('fs');
const path = require('path');
const root = process.argv[1];
const ITW = require(path.join(root, 'tests', 'load_model.js'));
const D = require(path.join(root, 'tests', 'dump_model.js'));
const [mode, a, b, c] = process.argv.slice(2);
if (mode === 'open') {
  process.stdout.write(JSON.stringify(D.summary(ITW.fromJson(fs.readFileSync(a, 'utf8')))));
} else if (mode === 'save-guided') {
  const p = ITW.buildFromFiles(D.readFolder(a, null), 'Study');
  JSON.parse(c).forEach(([pid, qid, turn]) => { ITW.setGuideMatch(p, p.transcripts.find((t) => t.pid === pid).id, qid, turn); });
  fs.writeFileSync(b, ITW.toJson(p));
  process.stdout.write(JSON.stringify(D.summary(ITW.fromJson(ITW.toJson(p)))));
} else if (mode === 'pack') {
  const z = ITW.readZip(ITW.codingPack(ITW.buildFromFiles(D.readFolder(a, null), 'Study')));
  const out = {};
  z.names.forEach((n) => { out[n] = ITW.decodeBytes(z.read(n)).text; });
  process.stdout.write(JSON.stringify({ names: z.names, files: out }));
} else if (mode === 'second') {
  const p = ITW.buildFromFiles(D.readFolder(a, null), 'Study');
  const text = ITW.decodeBytes(new Uint8Array(fs.readFileSync(b))).text;
  if (/\.json$/.test(b)) ITW.importSecondProject(p, text, 'Colleague'); else ITW.importSecondCoder(p, text, 'Colleague');
  process.stdout.write(JSON.stringify(D.summary(p)));
} else if (mode === 'save') {
  const p = ITW.buildFromFiles(D.readFolder(a, b || null), 'Study');
  fs.writeFileSync(c, ITW.toJson(p));
  process.stdout.write(JSON.stringify(D.summary(ITW.fromJson(ITW.toJson(p)))));
} else {
  const p = ITW.buildFromFiles(D.readFolder(a, b || null), 'Study');
  const out = {};
  [['findings', ITW.findingsBlocks(p), p.name + ': findings'], ['codebook', ITW.codebookBlocks(p), 'Codebook']].forEach((x) => {
    const z = ITW.readZip(ITW.buildDocx(x[1], x[2]));
    out[x[0]] = {};
    z.names.forEach((n) => { out[x[0]][n] = ITW.decodeBytes(z.read(n)).text; });
  });
  process.stdout.write(JSON.stringify(out));
}
"""

PY_HELPER = r"""
import json, sys
from in_their_words import model as M, dump, docx as D, files as F
mode, a = sys.argv[1], sys.argv[2]
if mode == 'open':
    p = M.from_json(open(a, encoding='utf-8').read())
    sys.stdout.buffer.write(dump.to_js_json(dump.summary(p)).encode('utf-8'))
elif mode == 'save-guided':
    p = M.build_from_files(F.read_folder_exact(a, None), 'Study')
    for pid, qid, turn in json.loads(sys.argv[4]):
        M.set_guide_match(p, next(t['id'] for t in p['transcripts'] if t['pid'] == pid), qid, turn)
    open(sys.argv[3], 'w', encoding='utf-8').write(M.to_json(p))
elif mode == 'pack':
    z = M.read_zip(M.coding_pack(M.build_from_files(F.read_folder_exact(a, None), 'Study')))
    out = {n: M.decode_bytes(z.read(n))['text'] for n in z.names}
    sys.stdout.buffer.write(json.dumps({'names': z.names, 'files': out}).encode('utf-8'))
elif mode == 'second':
    p = M.build_from_files(F.read_folder_exact(a, None), 'Study')
    text = F.read_text_file(sys.argv[3])
    if sys.argv[3].endswith('.json'):
        M.import_second_project(p, text, 'Colleague')
    else:
        M.import_second_coder(p, text, 'Colleague')
    sys.stdout.buffer.write(dump.to_js_json(dump.summary(p)).encode('utf-8'))
elif mode == 'save':
    p = M.build_from_files(F.read_folder_exact(a, sys.argv[3] or None), 'Study')
    open(sys.argv[4], 'w', encoding='utf-8').write(M.to_json(p))
else:
    p = M.build_from_files(F.read_folder_exact(a, sys.argv[3] or None), 'Study')
    out = {'findings': dict(D.docx_parts(D.findings_blocks(p), p['name'] + ': findings')),
           'codebook': dict(D.docx_parts(D.codebook_blocks(p), 'Codebook'))}
    sys.stdout.buffer.write(json.dumps(out).encode('utf-8'))
"""


def differences(a, b, path='$', out=None, limit=20):
    """Where two parsed JSON values differ (numbers within 1e-9)."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, bool) or isinstance(b, bool):
        if a is not b:
            out.append('%s: %r != %r' % (path, a, b))
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if not math.isclose(a, b, rel_tol=0, abs_tol=1e-9):
            out.append('%s: %r != %r' % (path, a, b))
    elif type(a) is not type(b):
        out.append('%s: %s != %s' % (path, type(a).__name__, type(b).__name__))
    elif isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append('%s.%s: only in %s' % (path, k, 'node' if k in a else 'python'))
            else:
                differences(a[k], b[k], path + '.' + k, out, limit)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append('%s: %d items != %d items' % (path, len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            differences(x, y, '%s[%d]' % (path, i), out, limit)
    elif a != b:
        out.append('%s: %r != %r' % (path, a if len(str(a)) < 160 else str(a)[:160] + '...',
                                     b if len(str(b)) < 160 else str(b)[:160] + '...'))
    return out


def run(cmd, env=None):
    res = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True)
    if res.returncode:
        raise AssertionError('%s failed:\n%s' % (' '.join(cmd[:3]), res.stderr.decode('utf-8', 'replace')))
    return json.loads(res.stdout.decode('utf-8'))


def py_env():
    env = dict(os.environ)
    env['PYTHONPATH'] = COMPANION + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    return env


@unittest.skipIf(NODE is None, 'Node.js is not installed, so the JavaScript model cannot be run')
class Parity(unittest.TestCase):
    def assertSame(self, js, py, what):
        diffs = differences(js, py)
        self.assertEqual(diffs, [], '%s: the JavaScript and Python results differ:\n  ' % what + '\n  '.join(diffs))

    def test_dump_summaries_agree(self):
        for label, folder, second in CASES:
            with self.subTest(folder=label):
                extra = ['--second', second] if second else []
                js = run([NODE, os.path.join('tests', 'dump_model.js'), folder] + extra)
                py = run([sys.executable, '-m', 'in_their_words', 'dump', folder] + extra, py_env())
                self.assertGreater(len(js['transcripts']), 0)
                self.assertSame(js, py, label)

    def test_a_project_saved_by_the_companion_opens_in_the_app(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'py.itw.json')
            subprocess.run([sys.executable, '-c', PY_HELPER, 'save', 'sample', 'assistant-coding.csv', path], cwd=ROOT,
                           env=py_env(), check=True)
            js = run([NODE, '-e', INTEROP_JS, ROOT, 'open', path])
            py = run([sys.executable, '-c', PY_HELPER, 'open', path], py_env())
            self.assertSame(js, py, 'companion project opened by the app')

    def test_a_project_saved_by_the_app_opens_in_the_companion(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'js.itw.json')
            js = run([NODE, '-e', INTEROP_JS, ROOT, 'save', os.path.join(FIXTURES, 'messy-one'), 'second.csv', path])
            py = run([sys.executable, '-c', PY_HELPER, 'open', path], py_env())
            self.assertSame(js, py, 'app project opened by the companion')

    def test_matches_set_by_hand_survive_saving_on_either_side(self):
        # Not asked, a turn chosen by hand, a question that is not in the
        # guide, and a match set and then cleared again.
        matches = json.dumps([['P01', 'q1', -1], ['P01', 'q99', 3], ['P03', 'q4', 10], ['P03', 'q2', 4],
                              ['P02', 'q3', 5], ['P02', 'q3', None]])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'py.itw.json')
            subprocess.run([sys.executable, '-c', PY_HELPER, 'save-guided', 'sample', path, matches], cwd=ROOT,
                           env=py_env(), check=True)
            js = run([NODE, '-e', INTEROP_JS, ROOT, 'open', path])
            py = run([sys.executable, '-c', PY_HELPER, 'open', path], py_env())
            self.assertSame(js, py, 'guide matches set by the companion')
            self.assertEqual([q['asked'] for q in py['guideCoverage']['questions']], [7, 8, 6, 7, 3, 6, 3, 1, 4])
            p03 = next(c for c in py['guideCoverage']['cases'] if c['pid'] == 'P03')
            self.assertEqual((p03['matches']['q4']['turn'], p03['matches']['q4'].get('set')), (10, True))
            path = os.path.join(d, 'js.itw.json')
            js = run([NODE, '-e', INTEROP_JS, ROOT, 'save-guided', 'sample', path, matches])
            py = run([sys.executable, '-c', PY_HELPER, 'open', path], py_env())
            self.assertSame(js, py, 'guide matches set by the app')

    def test_the_coding_pack_holds_the_same_files(self):
        js = run([NODE, '-e', INTEROP_JS, ROOT, 'pack', 'sample'])
        py = run([sys.executable, '-c', PY_HELPER, 'pack', 'sample'], py_env())
        for side in (js, py):  # the time the starter project was saved
            starter = json.loads(side['files']['starter-project.itw.json'])
            self.assertTrue(starter.pop('saved').endswith('Z'))
            side['files']['starter-project.itw.json'] = starter
        self.assertEqual(len(js['names']), 12)
        self.assertSame(js, py, 'coding pack')

    def test_a_colleague_s_project_or_table_as_second_coder(self):
        sys.path.insert(0, COMPANION)
        try:
            from in_their_words import model as M
            from in_their_words import files as F
        finally:
            sys.path.pop(0)
        p = M.build_from_files(F.read_folder_exact(os.path.join(ROOT, 'sample'), None), 'Study')
        a = M.anonymised_copy(p)
        pid = {t['id']: t['pid'] for t in p['transcripts']}
        theirs = {t['pid']: t['id'] for t in a['transcripts']}
        for i, s in enumerate(p['segments']):
            if i % 3 != 1:  # leave some out and move others, so there is something to disagree about
                a['segments'].append({'tid': theirs[pid[s['tid']]], 'from': s['from'], 'to': s['to'] + (i % 2),
                                      'code': s['code'], 'memo': 'memo %d' % i if i % 5 == 0 else '', 'star': False,
                                      'origin': 'me'})
        a['transcripts'][6]['pid'] = 'P09'  # not in the study
        a['transcripts'][7]['sentences'].append({'turn': 0, 'text': 'Extra.'})  # does not line up
        a['codebook']['codes'][0]['name'] = 'Benefits we could not measure'  # renamed by the colleague
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'colleague.itw.json')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(M.to_json(a))
            for theirs_file in (path, os.path.join(ROOT, 'sample', 'assistant-coding.csv')):
                js = run([NODE, '-e', INTEROP_JS, ROOT, 'second', 'sample', theirs_file])
                py = run([sys.executable, '-c', PY_HELPER, 'second', 'sample', theirs_file], py_env())
                self.assertSame(js, py, 'second coder from ' + os.path.basename(theirs_file))
            self.assertEqual(len(py['second']['items']) > 0, True)

    def test_word_documents_hold_the_same_xml(self):
        js = run([NODE, '-e', INTEROP_JS, ROOT, 'docx', 'sample', 'assistant-coding.csv'])
        py = run([sys.executable, '-c', PY_HELPER, 'docx', 'sample', 'assistant-coding.csv'], py_env())
        self.assertSame(js, py, 'Word document parts')


class Comparison(unittest.TestCase):
    """The comparison itself, so a broken check cannot pass silently."""

    def test_differences(self):
        self.assertEqual(differences({'a': 1, 'b': [1.0, 'x']}, {'b': [1, 'x'], 'a': 1.0000000000001}), [])
        self.assertEqual(len(differences({'a': True}, {'a': 1})), 1)
        self.assertEqual(len(differences({'a': [1, 2]}, {'a': [2, 1]})), 2)
        self.assertEqual(len(differences({'s': '\ufeffa\r\n'}, {'s': 'a\n'})), 1)
        self.assertEqual(len(differences({'a': 1}, {})), 1)


if __name__ == '__main__':
    unittest.main()
