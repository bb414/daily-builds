"""The Python companion and the browser app's model must agree on every sample file.

tests/summary.js loads the model from app/index.html (built from src/ by tools/build_app.py) and prints what it makes of
a file; python -m pocket_edition summary prints the same shape. PDFs are read, on both sides, from the pdf.js output saved
in tests/fixtures. Run from the repository root:

    python -m unittest discover -s tests
"""

import base64
import datetime
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))

from pocket_edition import build_epub, headline, mend_report, pile_csv, read_pdf_pages  # noqa: E402
from pocket_edition.cli import REPO_FIXTURES, summarise, summary_books  # noqa: E402
from pocket_edition.core import read_zip  # noqa: E402
from pocket_edition.markup import serialize  # noqa: E402

NODE = shutil.which('node')
SAMPLES = sorted(glob.glob(os.path.join(ROOT, 'samples', '*')))
WHEN = datetime.datetime(2026, 12, 26, 10, 0, 0, tzinfo=datetime.timezone.utc)

# everything the model makes of a file (opened as tests/summary.js opens it) or of PDF page data: wording, reports and
# the files of the made EPUB and kepub, with a fixed date
DEEP_JS = r"""
const fs = require('fs'), path = require('path');
const M = require(path.join(process.argv[1], 'load_model.js'));
const when = new Date(Date.UTC(2026, 11, 26, 10, 0, 0));
const files = (o) => M.readZip(o.bytes).entries.map((e) => [e.name, Buffer.from(e.read().data).toString('base64')]);
function open(job) {
  if (job.pages) return [M.readPdfPages(job.pages, job.name, { info: job.info, outline: job.outline, size: 1000 })];
  const bytes = new Uint8Array(fs.readFileSync(job.file)), name = path.basename(job.file);
  const fixture = path.join(process.argv[1], 'fixtures', name.replace(/\.pdf$/i, '.items.json'));
  if (/\.pdf$/i.test(name) && fs.existsSync(fixture)) {
    const d = JSON.parse(fs.readFileSync(fixture, 'utf8'));
    return [M.readPdfPages(d.pages, name, { info: d.info, size: bytes.length })];
  }
  return M.openFile(bytes, name);
}
const out = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).map((job) => open(job).map((b) => {
  const o = { meta: Object.assign({}, b.meta, { uidMismatch: undefined }), suggestions: b.suggestions,
    issues: b.issues.map((i) => [i.code, i.level, i.title, i.detail, i.fixed === undefined ? null : i.fixed, i.count]),
    chapters: b.chapters.map((c) => [c.title, M.serialize(c.nodes)]), cover: b.cover || null, toc: b.toc,
    headline: M.headline(b), report: M.mendReport(b), csv: M.pileCsv([b]) };
  if (!b.unreadable) { o.epub = files(M.buildEpub(b, { when })); o.kepub = files(M.buildEpub(b, { when, kepub: true })); }
  return o;
}));
process.stdout.write(JSON.stringify(out));
"""


def deep_python(job):
    if 'pages' in job:
        books = [read_pdf_pages(job['pages'], job['name'], {'info': job.get('info'), 'outline': job.get('outline'), 'size': 1000})]
    else:
        books = summary_books(job['file'], REPO_FIXTURES)
    out = []
    for b in books:
        meta = {k: v for k, v in b.meta.items() if k != 'uidMismatch'}
        o = {'meta': meta, 'suggestions': b.suggestions,
             'issues': [[i['code'], i['level'], i['title'], i['detail'], i.get('fixed'), i.get('count')] for i in b.issues],
             'chapters': [[c.title, serialize(c.nodes)] for c in b.chapters], 'cover': b.cover, 'toc': b.toc,
             'headline': headline(b), 'report': mend_report(b), 'csv': pile_csv([b])}
        if not b.unreadable:
            for key, kepub in (('epub', False), ('kepub', True)):
                made = build_epub(b, kepub=kepub, when=WHEN)
                o[key] = [[e.name, base64.b64encode(e.read()['data']).decode('ascii')] for e in read_zip(made.bytes).entries]
        out.append(o)
    return json.loads(json.dumps(out))


def node_json(args):
    done = subprocess.run([NODE] + args, cwd=ROOT, capture_output=True, check=True)
    return done.stdout.decode('utf-8')


def item(s, x, y, size=10, w=None, bold=False, italic=False):
    return {'str': s, 'x': x, 'y': y, 'w': len(s) * size * 0.5 if w is None else w, 'size': size, 'bold': bold, 'italic': italic}


def column_page(n, columns=1, notes=True):
    """Made-up pdf.js page data: running head, page number, title, headings, hyphens, a short line, footnotes."""
    words = 'the committee met on tuesday and agreed that the boat shed would be painted before spring'.split()
    items = [item('A Study of Things', 56, 806, 8, italic=True), item('Page %d' % (n + 1), 280, 40, 9)]
    if n == 0:
        items += [item('A Very Big Title Here', 56, 760, 20, bold=True), item('Ann Writer and Bob Smith', 56, 736, 11)]
    for col in range(columns):
        x0, width, y = 56 + col * 254, 480 if columns == 1 else 230, 700
        for para in range(5):
            if para == 2:
                items.append(item('%d.%d Section heading' % (n + 1, col), x0, y, 13, bold=True))
                y -= 20
            for ln in range(5):
                text = ' '.join(words[(para * 5 + ln + k) % len(words)] for k in range(8 if columns == 1 else 4))
                text = {(1, 1): text + ' organi-', (1, 2): 'sation ' + text, (3, 4): 'short end.'}.get((para, ln), text)
                items.append(item(text, x0 + (14 if ln == 0 else 0), y, 10, w=width if ln < 4 else width / 2, italic=para == 3))
                if notes and (para, ln) == (0, 2):
                    items.append(item(str(col + 1), x0 + width + 1, y + 3, 6))
                y -= 12.5
            y -= 6
        if notes:
            items += [item(str(col + 1), x0, 90, 6), item('The note says something useful about the pilot', x0 + 5, 88, 8),
                      item('and carries on here.', x0, 78, 8)]
    return {'width': 595, 'height': 842, 'items': items, 'pictures': n % 2}


PDF_JOBS = [
    {'name': 'one-column.pdf', 'pages': [column_page(n) for n in range(3)],
     'info': {'title': 'Microsoft Word - draft_v2.docx', 'author': 'user', 'subject': 'A  subject', 'lang': 'en-GB'},
     'outline': [{'title': 'Part one', 'level': 1, 'page': 0}, {'title': 'Part two', 'level': 1, 'page': 2}]},
    {'name': 'two-columns.pdf', 'pages': [column_page(n, columns=2) for n in range(4)], 'info': {'title': 'Proper Title', 'author': 'Jane Author'}},
    {'name': 'long.pdf', 'pages': [column_page(n, columns=2, notes=False) for n in range(70)], 'info': {}},
    {'name': 'mostly-pictures.pdf', 'pages': [{'width': 595, 'height': 842, 'items': [], 'pictures': 1}, column_page(1)], 'info': {}},
    {'name': 'empty.pdf', 'pages': [], 'info': {}},
]


@unittest.skipUnless(NODE, 'node is not installed, so the browser model cannot be run')
class AgreementTests(unittest.TestCase):
    def deep_agreement(self, jobs):
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump(jobs, f)
        self.addCleanup(os.unlink, f.name)
        js_all = json.loads(node_json(['-e', DEEP_JS, os.path.join(ROOT, 'tests'), f.name]))
        for job, js in zip(jobs, js_all):
            with self.subTest(file=os.path.basename(job.get('file') or job.get('name'))):
                py = deep_python(job)
                self.assertEqual(len(py), len(js))
                for a, b in zip(py, js):
                    for key in b:
                        if key in ('epub', 'kepub'):
                            self.assertEqual([n for n, _ in a[key]], [n for n, _ in b[key]], key + ': file list')
                            for (name, x), (_, y) in zip(a[key], b[key]):
                                self.assertEqual(base64.b64decode(x), base64.b64decode(y), '%s: %s differs' % (key, name))
                        else:
                            self.assertEqual(a.get(key), b[key], key)

    def test_there_are_samples(self):
        self.assertGreaterEqual(len(SAMPLES), 13)
        for kind in ('.pdf', '.odt', '.rtf'):
            self.assertTrue(any(s.endswith(kind) for s in SAMPLES), kind)

    def test_app_is_built_from_the_current_model(self):
        with open(os.path.join(ROOT, 'app', 'index.html'), encoding='utf-8') as f:
            page = f.read()
        block = page[page.index('/* MODEL START */'):page.index('/* MODEL END */')]
        for part in sorted(glob.glob(os.path.join(ROOT, 'src', 'model', '*.js'))):
            with open(part, encoding='utf-8') as f:
                self.assertIn(f.read(), block, '%s has changed since app/index.html was built: run python tools/build_app.py' % part)

    def test_summaries_agree(self):
        for path in SAMPLES:
            with self.subTest(file=os.path.basename(path)):
                js = json.loads(node_json(['tests/summary.js', path]))
                self.assertEqual(summarise(path), js)

    def test_summary_command_prints_the_same_bytes(self):
        js = node_json(['tests/summary.js'] + SAMPLES)
        env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, 'companion'))
        py = subprocess.run([sys.executable, '-m', 'pocket_edition', 'summary'] + SAMPLES, cwd=ROOT, env=env,
                            capture_output=True, check=True).stdout.decode('utf-8')
        self.assertEqual(py, js)

    def test_wording_reports_and_made_books_agree(self):
        self.deep_agreement([{'file': path} for path in SAMPLES])

    def test_pdf_reflow_agrees(self):
        self.deep_agreement(PDF_JOBS)


if __name__ == '__main__':
    unittest.main()
