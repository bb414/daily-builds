"""Tests for the Ghost deck command line (python3 -m ghostdeck, run from companion/).

Uses only the standard library; the checks that open decks in python-pptx are
skipped when it is not installed.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, 'companion')
SAMPLES = os.path.join(ROOT, 'samples')
sys.path.insert(0, COMPANION)

from ghostdeck import dump, model, versions  # noqa: E402
from ghostdeck.skeleton import ghost_deck_spec  # noqa: E402

try:
    import pptx
except ImportError:
    pptx = None

V1 = os.path.join(SAMPLES, 'case-deck-v1.pptx')
V2 = os.path.join(SAMPLES, 'case-deck-v2.pptx')
OUTLINE = os.path.join(SAMPLES, 'messy-outline.md')
GHOST_CSV = os.path.join(SAMPLES, 'messy-ghost-deck.csv')


def run(*args):
    """Run the command line from companion/ and return the finished process."""
    return subprocess.run([sys.executable, '-m', 'ghostdeck'] + list(args), cwd=COMPANION,
                          capture_output=True, text=True, encoding='utf-8')


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def load(path):
    return model.read_any(read(path), os.path.basename(path))


def parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


class CliTestCase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def ok(self, *args):
        res = run(*args)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stderr, '')
        return res.stdout

    def fails(self, *args, status=2):
        res = run(*args)
        self.assertEqual(res.returncode, status, res.stdout + res.stderr)
        self.assertNotIn('Traceback', res.stderr)
        return res


class ReviewTest(CliTestCase):
    def test_text_report(self):
        out = self.ok('review', V1)
        self.assertIn('Ghost deck review: case-deck-v1.pptx', out)
        self.assertIn('Not yet:', out)
        self.assertIn('Issues: 4 fix first, 9 fix, 16 consider.', out)
        self.assertRegex(out, r'\n x +4  Market overview  <- label, not a point\n')
        self.assertLess(out.index('Fix first (4)'), out.index('Fix (9)'))
        self.assertLess(out.index('Fix (9)'), out.index('Consider (16)'))
        self.assertIn('\nTiming\n', out)

    def test_markdown_csv_json_and_html(self):
        analysis = model.analyse(load(V2), {})
        md = self.ok('review', V2, '--format', 'md')
        self.assertTrue(md.startswith(model.storyline_markdown(analysis, {}).rstrip('\n')))
        self.assertIn('\n## Issues\n\n- **', md)
        self.assertEqual(self.ok('review', V2, '--format', 'csv'), model.issues_csv(analysis, {}).replace('\r\n', '\n'))
        self.assertEqual(json.loads(self.ok('review', V2, '--format', 'json')), json.loads(json.dumps(dump.dump(V2, {}))))
        self.assertTrue(self.ok('review', V2, '--format', 'html').startswith('<!doctype html>'))

    def test_output_file_and_settings(self):
        target = self.path('issues.csv')
        self.ok('review', GHOST_CSV, '--format', 'csv', '--mode', 'read', '-o', target)
        self.assertEqual(read(target).decode('utf-8'), model.issues_csv(model.analyse(load(GHOST_CSV), {'mode': 'read'}), {}))
        out = self.ok('review', GHOST_CSV, '--minutes', '5', '--speakers', 'Ava, Ben,Cara')
        self.assertIn('for a 5 min slot', out)
        self.assertIn('Ava: slides 1, 2', out)
        self.assertIn('Sent round to read', self.ok('review', GHOST_CSV, '--mode', 'read'))
        hidden = json.loads(self.ok('review', V1, '--format', 'json', '--include-hidden', '--appendix-from', 'none'))
        self.assertEqual(hidden['summary']['presented'], 21)
        self.assertEqual(hidden['summary']['appendix'], 0)


class BatchTest(CliTestCase):
    def make_folder(self):
        folder = self.path('decks')
        os.mkdir(folder)
        for name in os.listdir(SAMPLES):
            if name.endswith(('.pptx', '.odp', '.md', '.csv')):
                shutil.copy(os.path.join(SAMPLES, name), folder)
        with open(os.path.join(folder, 'scanned.txt'), 'wb') as f:
            f.write(b'\x00\x01\x02 not text')
        with open(os.path.join(folder, '~$case-deck-v1.pptx'), 'wb') as f:
            f.write(b'lock')
        with open(os.path.join(folder, 'notes.docx'), 'wb') as f:
            f.write(b'ignored: not a deck type')
        return folder

    def test_report_and_csv(self):
        folder = self.make_folder()
        report_path, csv_path = self.path('report.html'), self.path('all.csv')
        out = self.ok('batch', folder, '-o', report_path, '--csv', csv_path)
        self.assertIn('7 reviewed, 1 skipped', out)
        html = read(report_path).decode('utf-8')
        for name in ('case-deck-v1.pptx', 'case-deck-v2.pptx', 'canva-export.pptx', 'messy-outline.md', 'messy-ghost-deck.csv', 'impress-deck.odp'):
            self.assertIn(name, html)
            self.assertIn(name, out)
        self.assertIn('scanned.txt', html)
        self.assertIn('This file type cannot be read', html)
        self.assertNotIn('~$', html)
        self.assertNotIn('notes.docx', html)
        self.assertNotIn('http://', html)
        self.assertNotIn('https://', html)
        self.assertIn('<style>', html)
        rows = read(csv_path).decode('utf-8').split('\r\n')
        self.assertTrue(rows[0].startswith('Deck,Slide,Priority,Area,Check,Issue'))
        total = sum(len(model.analyse(load(os.path.join(folder, n)), {})['issues'])
                    for n in os.listdir(folder) if n.endswith(('.pptx', '.odp', '.md', '.csv')) and not n.startswith('~$'))
        self.assertEqual(len([r for r in rows[1:] if r]), total)
        self.assertTrue(any(r.startswith('case-deck-v1.pptx,') for r in rows))

    def test_outputs_inside_the_folder_are_not_reviewed(self):
        folder = self.make_folder()
        csv_path = os.path.join(folder, 'all-issues.csv')
        self.ok('batch', folder, '-o', os.path.join(folder, 'report.html'), '--csv', csv_path)
        out = self.ok('batch', folder, '-o', os.path.join(folder, 'report.html'), '--csv', csv_path)
        self.assertIn('(7 reviewed, 1 skipped)', out)
        self.assertNotIn('all-issues.csv ', out)

    def test_the_brief_file_is_not_reviewed(self):
        folder = self.make_folder()
        brief = os.path.join(folder, 'brief.txt')
        shutil.copy(os.path.join(SAMPLES, 'case-brief.txt'), brief)
        without = self.ok('batch', folder, '-o', self.path('report.html'))
        self.assertIn('brief.txt', without)
        out = self.ok('batch', folder, '-o', self.path('report.html'), '--brief', brief)
        self.assertNotIn('brief.txt', out)
        self.assertEqual(len(out.splitlines()), len(without.splitlines()) - 1)

    def test_empty_and_missing_folders(self):
        empty = self.path('empty')
        os.mkdir(empty)
        self.assertIn('no decks found', self.fails('batch', empty, '-o', self.path('r.html')).stderr)
        self.assertIn('no such folder', self.fails('batch', self.path('nowhere')).stderr)


class VersionsTest(CliTestCase):
    def test_v1_to_v2(self):
        out = self.ok('versions', V1, V2)
        self.assertTrue(out.startswith('case-deck-v1.pptx -> case-deck-v2.pptx'))
        self.assertIn('Issues: 29 -> 4', out)
        retitled = out[out.index('Retitled'):out.index('Removed')]
        self.assertIn('"Subscriptions could pay back in 14 months" -> "Each bike pays back in 18 months"', retitled)
        gone = out[out.index('Retitled'):out.index('Added')]
        self.assertIn('"Market overview"', gone)
        fixed = out[out.index('Issues fixed'):out.index('New issues')]
        self.assertIn('Issues fixed (29)', fixed)
        self.assertIn('"Market overview" names a topic', fixed)
        self.assertIn('Still open (0)', out)

    def test_three_versions_to_markdown(self):
        target = self.path('changes.md')
        self.ok('versions', V1, V2, V2, '-o', target)
        md = read(target).decode('utf-8')
        self.assertTrue(md.startswith('# Deck versions compared\n'))
        self.assertIn('## case-deck-v2.pptx to case-deck-v2.pptx', md)
        self.assertIn('### Still open (4)', md)
        self.assertIn('Overall: 29 issues in case-deck-v1.pptx, 4 in case-deck-v2.pptx.', md)

    def test_matching_keeps_order(self):
        old = [{'n': i + 1, 'title': t} for i, t in enumerate(['Agenda', 'Costs rose sharply', 'Market', 'Thank you'])]
        new = [{'n': i + 1, 'title': t} for i, t in enumerate(['Agenda', 'Summary', 'Market', 'Costs rose sharply last year', 'Thank you'])]
        pairs = [(o['n'], w['n']) for o, w in versions.match_slides(old, new)]
        self.assertEqual(pairs, [(1, 1), (3, 3), (4, 5)])

    def test_needs_two_decks(self):
        self.fails('versions', V1)


class GateTest(CliTestCase):
    def test_pass_and_block(self):
        self.assertTrue(self.ok('gate', V2).startswith('PASS case-deck-v2.pptx: 0 fix first, 2 fix, 2 consider.'))
        res = self.fails('gate', V1, status=1)
        self.assertIn('BLOCKED case-deck-v1.pptx: 4 fix-first issues (at most 0 allowed)', res.stdout)
        self.assertIn('The answer comes late', res.stdout)
        self.assertEqual(self.fails('gate', V2, '--max-medium', '1', status=1).returncode, 1)
        self.ok('gate', V2, '--max-medium', '2')
        self.ok('gate', V1, '--max-high', '4')
        self.fails('gate', V1, '--max-high', '3', status=1)
        self.assertTrue(self.ok('gate', V1, '--max-high', '3', '--minutes', '15').startswith('PASS'))
        one = self.path('one.md')
        with open(one, 'w', encoding='utf-8') as f:
            f.write('# Deck\n## Costs rose 18% while income stayed flat\n- Room hire TBC\n')
        self.assertIn(': 1 fix-first issue (at most 0 allowed).', self.fails('gate', one, status=1).stdout)


class SkeletonTest(CliTestCase):
    def check(self, source):
        target = self.path('ghost.pptx')
        self.assertIn('Wrote', self.ok('skeleton', source, '-o', target))
        outline = load(source)
        back = model.read_pptx(read(target), 'ghost.pptx')
        content = [s for s in back['slides'] if s['layout'] == 'Title and Content']
        self.assertEqual([s['title'] for s in content], [s['title'] for s in outline['slides']])
        self.assertEqual([s['notes'] for s in content], [s['notes'] for s in outline['slides']])
        self.assertEqual([[(p['text'], p['level']) for p in s['paras'] if p['kind'] != 'source'] for s in content],
                         [[(p['text'], p['level']) for p in s['paras'] if p['kind'] != 'source'] for s in outline['slides']])
        self.assertEqual([[p['text'] for p in s['paras'] if p['kind'] == 'source'] for s in content],
                         [['; '.join(p['text'] for p in s['paras'] if p['kind'] == 'source')] if any(p['kind'] == 'source' for p in s['paras']) else []
                          for s in outline['slides']])
        headers = [s['title'] for s in back['slides'] if s['layout'] == 'Section Header']
        self.assertEqual(headers, list(dict.fromkeys(s['section'] for s in outline['slides'] if s['section'])))
        if outline['title']:
            self.assertEqual(back['slides'][0]['title'], outline['title'])
            self.assertTrue(back['slides'][0]['ctrTitle'])
        self.assertEqual(back['sectionSource'], 'pptx')
        if pptx is not None:
            deck = pptx.Presentation(target)
            titles = [s.shapes.title.text for s in deck.slides if s.slide_layout.name == 'Title and Content']
            self.assertEqual(titles, [s['title'] for s in outline['slides']])
            notes = [s.notes_slide.notes_text_frame.text if s.has_notes_slide else '' for s in deck.slides
                     if s.slide_layout.name == 'Title and Content']
            self.assertEqual(notes, [s['notes'] for s in outline['slides']])
        return back

    def test_from_markdown_outline(self):
        back = self.check(OUTLINE)
        self.assertEqual(back['slides'][0]['title'], 'Consulting society: autumn term review')
        sponsorship = next(s for s in back['slides'] if s['title'] == 'Sponsorship')
        self.assertEqual(sponsorship['tables'][0]['rows'][1], ['Partner firm A', '£1,500', 'Paid'])

    def test_from_ghost_csv(self):
        back = self.check(GHOST_CSV)
        self.assertEqual([s['section'] for s in back['slides']][:4], ['Opening', 'Opening', 'Money', 'Money'])

    def test_sections_cover_every_slide(self):
        spec = ghost_deck_spec(load(OUTLINE))
        covered = [n for sec in spec['sections'] for n in sec['slides']]
        self.assertEqual(covered, list(range(1, len(spec['slides']) + 1)))
        self.assertEqual(spec['sections'][0]['name'], 'Opening')

    def test_refuses_a_deck(self):
        self.assertIn('not a deck', self.fails('skeleton', V1, '-o', self.path('x.pptx')).stderr)


class RetitleTest(CliTestCase):
    def test_retitle(self):
        titles = self.path('titles.csv')
        with open(titles, 'w', encoding='utf-8', newline='') as f:
            f.write('SLIDE,New Title\r\n4,The UK e-bike market will be worth £420m by 2027\r\n'
                    '11,Competitors are national brands with no theft cover & no app\r\n3,Market\r\n40,Nothing here\r\nx,Bad\r\n')
        target = self.path('new.pptx')
        out = self.ok('retitle', V1, titles, '-o', target)
        self.assertIn('Changed the title on slides 4, 11.', out)
        self.assertIn('Slide 3: already has that title.', out)
        self.assertIn('No slide 40 in case-deck-v1.pptx.', out)
        self.assertIn('Row 6: "x" is not a slide number', out)
        before, after = parts(read(V1)), parts(read(target))
        self.assertEqual(list(before), list(after))
        self.assertEqual([n for n in before if before[n] != after[n]], ['ppt/slides/slide4.xml', 'ppt/slides/slide11.xml'])
        back = {s['n']: s['title'] for s in model.read_pptx(read(target), 'new.pptx')['slides']}
        old = {s['n']: s['title'] for s in load(V1)['slides']}
        self.assertEqual(back[4], 'The UK e-bike market will be worth £420m by 2027')
        self.assertEqual(back[11], 'Competitors are national brands with no theft cover & no app')
        self.assertEqual({n: t for n, t in back.items() if n not in (4, 11)}, {n: t for n, t in old.items() if n not in (4, 11)})
        if pptx is not None:
            deck = pptx.Presentation(target)
            self.assertEqual(deck.slides[3].shapes.title.text, back[4])

    def test_title_column_and_errors(self):
        titles = self.path('titles.csv')
        with open(titles, 'w', encoding='utf-8') as f:
            f.write('Slide;Title\n2;Footfall peaks at lunchtime, between 11am and 2pm\n')
        target = self.path('canva.pptx')
        self.assertIn('Changed the title on slide 2.', self.ok('retitle', os.path.join(SAMPLES, 'canva-export.pptx'), titles, '-o', target))
        self.assertIn('needs a "Slide" column', self.fails('retitle', V1, OUTLINE, '-o', target).stderr)
        self.assertIn('needs a .pptx deck', self.fails('retitle', OUTLINE, titles, '-o', target).stderr)


class TemplateAndErrorsTest(CliTestCase):
    def test_template(self):
        self.assertEqual(self.ok('template'), '\ufeff' + model.template_csv().replace('\r\n', '\n'))
        target = self.path('ghost-deck.csv')
        self.ok('template', '-o', target)
        self.assertEqual(read(target), b'\xef\xbb\xbf' + model.template_csv().encode('utf-8'))
        deck = load(target)
        self.assertEqual((deck['kind'], len(deck['slides'])), ('csv', 5))

    def test_one_line_errors(self):
        broken = self.path('broken.pptx')
        with open(broken, 'wb') as f:
            f.write(b'%PDF-1.7 exported deck')
        cases = [
            (('review', self.path('missing.pptx')), 'no such file'),
            (('review', self.tmp), 'is a folder, not a file'),
            (('review', broken), 'This is a PDF.'),
            (('review', broken, '--format', 'json'), 'This is a PDF.'),
            (('gate', broken), 'This is a PDF.'),
            (('versions', V1, broken), 'This is a PDF.'),
            (('skeleton', self.path('missing.md'), '-o', self.path('x.pptx')), 'no such file'),
            (('retitle', V1, self.path('missing.csv'), '-o', self.path('x.pptx')), 'no such file'),
            (('template', '-o', os.path.join(self.tmp, 'no', 'such', 'dir.csv')), 'cannot be written'),
        ]
        for args, message in cases:
            with self.subTest(args=args[0]):
                res = self.fails(*args)
                lines = res.stderr.strip().split('\n')
                self.assertEqual(len(lines), 1, res.stderr)
                self.assertTrue(lines[0].startswith('ghostdeck: error: '), lines[0])
                self.assertIn(message, lines[0])


class RehearsalsCommandTest(unittest.TestCase):
    """Timed runs saved by the browser app, merged from several presenters' reviews."""

    def test_rehearsals_from_two_reviews(self):
        import tempfile
        from ghostdeck import model
        tmp = tempfile.mkdtemp()
        data = open(os.path.join(ROOT, 'samples', 'case-deck-v1.pptx'), 'rb').read()
        deck = model.read_pptx(data, 'case-deck-v1.pptx')
        rows = model.analyse(deck)['timing']['rows']
        def run(day, factor, stop=None):
            return {'at': '2026-12-0%dT18:00:00Z' % day, 'slides': [{'n': r['n'], 'secs': round(r['secs'] * factor)} for r in rows if stop is None or r['n'] < stop]}
        new_titles = {'4': 'The UK market will be worth £420m by 2027'}
        for name, runs in (('ava.json', [run(1, 0.9), run(2, 1.0, 14)]), ('ben.json', [run(3, 1.1)])):
            with open(os.path.join(tmp, name), 'w', encoding='utf-8') as f:
                f.write(model.project_file({'deck': deck, 'rehearsals': runs, 'newTitles': new_titles}))
        csv_path = os.path.join(tmp, 'runs.csv')
        res = subprocess.run([sys.executable, '-m', 'ghostdeck', 'rehearsals', os.path.join(tmp, 'ava.json'), os.path.join(tmp, 'ben.json'), '--csv', csv_path],
                             cwd=os.path.join(ROOT, 'companion'), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('Run 2', res.stdout)
        self.assertIn('(stopped early)', res.stdout)
        self.assertIn('Your last run took', res.stdout)
        self.assertIn('The UK market will be worth £420m by 2027', res.stdout)
        self.assertNotIn('Market overview', res.stdout)
        with open(csv_path, encoding='utf-8') as f:
            runs_csv = f.read()
        self.assertTrue(runs_csv.startswith('Slide,Title,Planned seconds,Run 1 seconds,Run 2 seconds,Run 3 seconds'))
        self.assertIn('\n4,The UK market will be worth £420m by 2027,', runs_csv)
        none = subprocess.run([sys.executable, '-m', 'ghostdeck', 'rehearsals', os.path.join(ROOT, 'samples', 'case-deck-v1.pptx')],
                              cwd=os.path.join(ROOT, 'companion'), capture_output=True, text=True)
        self.assertEqual(none.returncode, 2)
        self.assertIn('not a Ghost deck review', none.stderr)



class AnnotateCommandTest(unittest.TestCase):
    """The review written into a copy of the deck as comments."""

    def test_annotate_with_a_saved_review(self):
        from ghostdeck import model
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        src = os.path.join(ROOT, 'samples', 'case-deck-v1.pptx')
        deck = model.read_pptx(open(src, 'rb').read(), 'case-deck-v1.pptx')
        a = model.analyse(deck)
        review = os.path.join(tmp, 'review.json')
        with open(review, 'w', encoding='utf-8') as f:
            f.write(model.project_file({'deck': deck, 'marks': {a['issues'][0]['id']: {'status': 'fine'}}, 'newTitles': {'4': 'The UK market will be worth \u00a3420m by 2027'}}))
        out = os.path.join(tmp, 'reviewed.pptx')
        res = subprocess.run([sys.executable, '-m', 'ghostdeck', 'annotate', src, '-o', out, '--review', review],
                             cwd=os.path.join(ROOT, 'companion'), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('new titles on slides 4', res.stdout)
        data = open(out, 'rb').read()
        comments = model.read_comments(data)
        plan = model.comment_plan(deck, a, {a['issues'][0]['id']: {'status': 'fine'}})
        self.assertEqual(len(comments), sum(len(p['texts']) for p in plan))
        self.assertEqual(model.read_pptx(data, 'x')['slides'][3]['title'], 'The UK market will be worth \u00a3420m by 2027')
        try:
            import pptx
            self.assertEqual(len(pptx.Presentation(out).slides), 21)
        except ImportError:
            pass
        soffice = shutil.which('soffice') or shutil.which('libreoffice')
        if soffice:
            subprocess.run([soffice, '--headless', '--convert-to', 'odp', '--outdir', tmp, out], capture_output=True, timeout=180, env=dict(os.environ, HOME=tmp))
            odp = os.path.join(tmp, 'reviewed.odp')
            if os.path.exists(odp):
                with zipfile.ZipFile(odp) as z:
                    content = z.read('content.xml').decode('utf-8')
                import re
                self.assertEqual(len(re.findall(r'<\w+:annotation[ >]', content)), len(comments))
        bad = subprocess.run([sys.executable, '-m', 'ghostdeck', 'annotate', os.path.join(ROOT, 'samples', 'messy-outline.md'), '-o', out],
                             cwd=os.path.join(ROOT, 'companion'), capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)


if __name__ == '__main__':
    unittest.main()
