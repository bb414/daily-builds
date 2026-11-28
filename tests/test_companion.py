"""The Python companion's command line: every command run on the sample data in a temporary folder, its files opened and checked."""

import contextlib
import csv
import io
import os
import shutil
import tempfile
import unittest

import helpers as h
from proofofvalue import cli, jobs

m = h.m


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(args))
    return code, out.getvalue()


class CompanionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.project = os.path.join(self.tmp, 'project.json')
        shutil.copy(os.path.join(h.DATA, 'sample-project.json'), self.project)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def read(self, *parts):
        """A written file's text. Every CSV must start with a byte order mark (so spreadsheets read it as UTF-8),
        which is checked and then dropped so the rest compares with the model's text."""
        with open(os.path.join(self.tmp, *parts), encoding='utf-8', newline='') as fh:
            text = fh.read()
        if parts[-1].endswith('.csv'):
            self.assertTrue(text.startswith('\ufeff'), parts[-1] + ' should start with a byte order mark')
            text = text[1:]
        return text

    def test_merge_a_folder_of_department_exports(self):
        out = os.path.join(self.tmp, 'merged')
        code, text = run('--today', '2026-11-28', 'merge', os.path.join(h.DATA, 'exports'), '--org', 'Kettlewick Bakehouse', '--merge', '-o', out)
        self.assertEqual(code, 0)
        p = m.read_project(self.read('merged', 'project.json'))['project']
        self.assertEqual(len(p['ideas']), 25, '29 ideas from three files, four near-duplicates merged across files')
        self.assertEqual(sum(len(x['mergedFrom']) for x in p['ideas']), 4)
        self.assertIn('Near-duplicates merged', text)
        rows = list(csv.reader(io.StringIO(self.read('merged', 'register.csv'))))
        self.assertEqual(len(rows), 26)
        self.assertIn('"loads" could not be read', self.read('merged', 'merge-report.txt'))

    def test_merge_without_merging_lists_the_pairs(self):
        res = jobs.merge_folder(os.path.join(h.DATA, 'exports'))
        self.assertEqual(len(res['duplicates']), 4)
        self.assertEqual(res['merged'], [])
        self.assertIn('Possible near-duplicates', jobs.merge_report(res))

    def test_read_files_into_a_project(self):
        out = os.path.join(self.tmp, 'new.json')
        code, text = run('--today', '2026-11-28', 'read', os.path.join(h.DATA, 'marrowby-workshop.tsv'), '-o', out)
        self.assertEqual(code, 0)
        self.assertEqual(len(m.read_project(self.read('new.json'))['project']['ideas']), 9)

    def test_score_and_plan(self):
        code, text = run('score', self.project, '-o', os.path.join(self.tmp, 'scored.csv'))
        self.assertIn("1. I01   Tomorrow's order", text)
        an = m.analyse(m.read_project(self.read('project.json'))['project'])
        self.assertEqual(self.read('scored.csv'), m.scored_csv(an))
        code, text = run('--today', '2026-11-28', 'plan', self.project, '-o', os.path.join(self.tmp, 'plan'))
        self.assertIn('3 pilots for Spring 2027', text)
        self.assertTrue(self.read('plan', 'charters.md').startswith('# Pilot charter: Staff handbook questions'))
        self.assertIn('extra sales a site a day', self.read('plan', 'charters.md'))
        self.assertTrue(self.read('plan', 'pilot-reviews.ics').startswith('BEGIN:VCALENDAR\r\n'))
        rows = list(csv.reader(io.StringIO(self.read('plan', 'portfolio.csv'))))
        self.assertEqual(sum(1 for r in rows[1:] if r[3] == 'yes'), 3)

    def test_due_exits_three_when_a_review_is_overdue(self):
        code, text = run('--today', '2026-11-28', 'due', self.project, '--days', '30')
        self.assertEqual(code, 3)
        self.assertIn('19 days overdue', text)
        code, text = run('--today', '2026-11-01', 'due', self.project, '--days', '5')
        self.assertEqual(code, 0)
        self.assertIn('No pilot reviews due', text)

    def test_judge_and_log_a_decision(self):
        code, text = run('--today', '2026-11-28', 'judge', self.project, '--pilot', 'I19')
        self.assertIn('EXTEND', text)
        with self.assertRaises(SystemExit) as ctx:
            run('--today', '2026-11-28', 'judge', self.project, '--pilot', 'I19', '--decide', 'scale')
        self.assertIn('goes against the agreed rule', str(ctx.exception))
        code, text = run('--today', '2026-11-28', 'judge', self.project, '--pilot', 'I19', '--decide', 'extend', '--by', 'Grace Okafor')
        p = m.read_project(self.read('project.json'))['project']
        self.assertEqual(p['decisions'][-1]['verdict'], 'extend')
        self.assertEqual(m.find_pilot(p, 'I19')['review'], '2026-12-07')

    def test_judge_with_new_evidence_files(self):
        code, text = run('--today', '2026-11-28', 'judge', self.project, '--pilot', 'I19', '--timelog', os.path.join(h.DATA, 'pilot-order-timelog.csv'),
                         '-o', os.path.join(self.tmp, 'other.json'))
        self.assertIn('I19 Draft replies', text)
        p = m.read_project(self.read('other.json'))['project']
        self.assertEqual(m.find_pilot(p, 'I19')['evidence']['timelog']['name'], 'pilot-order-timelog.csv')

    def test_reading_or_judging_never_changes_the_project_unless_asked(self):
        with open(self.project, 'rb') as fh:
            original = fh.read()
        code, text = run('--today', '2026-11-28', 'changes', self.project, '--read', os.path.join(h.DATA, 'kettlewick-ideas-november.csv'))
        self.assertIn('Not saved: add --save', text)
        code, text = run('--today', '2026-11-28', 'judge', self.project, '--pilot', 'I19', '--timelog', os.path.join(h.DATA, 'pilot-replies-timelog.csv'))
        self.assertIn('Not saved: add --save', text)
        with open(self.project, 'rb') as fh:
            self.assertEqual(fh.read(), original, 'the project file is untouched')
        code, text = run('--today', '2026-11-28', 'judge', self.project, '--pilot', 'I19', '--timelog', os.path.join(h.DATA, 'pilot-replies-timelog.csv'), '--save')
        self.assertIn('Wrote ' + self.project, text)

    def test_plan_warns_about_two_pilots_that_look_alike(self):
        out = os.path.join(self.tmp, 'coop.json')
        run('--today', '2027-01-20', 'read', os.path.join(h.ROOT, 'tests', 'fixtures', 'coop-ideas.csv'), '-o', out)
        code, text = run('--today', '2027-01-20', 'plan', out, '--start', '2027-03-01', '-o', os.path.join(self.tmp, 'coop-plan'))
        self.assertIn('I01 and I09 look like the same idea', text)

    def test_changes_reads_next_quarter_on_top(self):
        code, text = run('--today', '2026-11-28', 'changes', self.project)
        self.assertIn('What changed since Fri 14 Aug 2026', text)
        self.assertIn('4 new ideas', text)
        self.assertIn('19 days overdue', text)
        later = os.path.join(self.tmp, 'later.csv')
        with open(later, 'w', encoding='utf-8') as fh:
            fh.write('Idea,Team,Times a month,Minutes each\nLabel printer queue,Production,90,6\n')
        code, text = run('--today', '2026-12-01', 'changes', self.project, '--read', os.path.join(h.DATA, 'kettlewick-ideas-november.csv'), later, '--save')
        self.assertIn('0 new ideas added, 26 already in the project', text)
        self.assertIn('1 new idea added', text)
        self.assertIn('5 new ideas since 14 Aug 2026', text)
        p = m.read_project(self.read('project.json'))['project']
        self.assertEqual(p['snapshot']['date'], '2026-12-01')
        code, text = run('--today', '2026-12-02', 'changes', self.project)
        self.assertIn('Nothing has changed since the save on 1 Dec 2026', text)

    def test_workshop_combines_a_folder_of_sheets(self):
        project = os.path.join(self.tmp, 'marrowby.json')
        base = m.new_project()
        m.add_ideas(base, m.read_ideas(h.sample_text('marrowby-workshop.tsv'), 'm.tsv'), '2026-11-21')
        with open(project, 'w', encoding='utf-8') as fh:
            fh.write(m.project_json(base, m.from_iso('2026-11-21')))
        code, text = run('--today', '2026-11-28', 'workshop', os.path.join(h.DATA, 'marrowby-estimates'), '--project', project, '-o', self.tmp,
                         '--sheet', os.path.join(self.tmp, 'sheet.csv'))
        self.assertIn('Combined 23 estimates from 4 people for 6 ideas; 1 disagreement to talk through.', text)
        self.assertIn('mei.csv: 6 estimates, 2 entries could not be used', text)
        p = m.read_project(self.read('project-with-estimates.json'))['project']
        self.assertEqual(m.find_idea(p, 'I01')['minutes'], [20, 40, 100])
        rows = list(csv.reader(io.StringIO(self.read('combined-estimates.csv'))))
        self.assertEqual(rows[0][0], 'Idea ID')
        self.assertEqual(self.read('sheet.csv').count('\r\n'), 10)

    def test_report_is_one_self_contained_page(self):
        out = os.path.join(self.tmp, 'report.html')
        run('--today', '2026-11-28', 'report', self.project, '-o', out)
        page = self.read('report.html')
        self.assertTrue(page.startswith('<!doctype html>'))
        for text in ('What changed since 14 Aug 2026', 'Reviews due', 'Pilots and their evidence', 'The plan for Spring 2027', 'Every idea, ranked', 'Decision log', '<svg'):
            self.assertIn(text, page)
        self.assertNotIn('http://', page.replace('http://www.w3.org/2000/svg', ''))
        self.assertNotIn('https://', page)

    def test_sensitivity(self):
        res = jobs.sensitivity(m.read_project(self.read('project.json'))['project'], limit=5)
        self.assertEqual([r['id'] for r in res['ideas']][:3], ['I14', 'I17', 'I05'])
        for r in res['ideas']:
            for c in r['cells']:
                if c['flipsAt'] is not None:
                    self.assertNotEqual(c['flipsAt'], 100)
        self.assertEqual([p['verdict'] for p in res['pilots']], ['scale', 'extend'])
        code, text = run('sensitivity', self.project, '--limit', '4', '-o', os.path.join(self.tmp, 'sens.csv'))
        self.assertIn('Which single estimate would change the plan', text)
        rows = list(csv.reader(io.StringIO(self.read('sens.csv'))))
        self.assertEqual(rows[0][0], 'ID')

    def test_sensitivity_flip_point_really_flips(self):
        p = m.read_project(self.read('project.json'))['project']
        res = jobs.sensitivity(p, limit=4)
        for r in res['ideas']:
            c = r['closest']
            if c is None:
                continue
            flipped = jobs._scaled(p, r['id'], c['driver'], c['flipsAt'])
            self.assertNotEqual(jobs.in_plan(flipped, r['id']), r['inPlan'])

    def test_logs_folder(self):
        folder = os.path.join(self.tmp, 'logs')
        shutil.copytree(os.path.join(h.DATA, 'timelogs'), folder)
        with open(os.path.join(folder, 'notes.csv'), 'w', encoding='utf-8') as fh:
            fh.write('a,b\n1,2\n')
        rows = jobs.logs_folder(folder, m.read_project(self.read('project.json'))['project'])
        by = {r['file']: r for r in rows}
        self.assertEqual(by['I01-order-timelog.csv']['verdict'], 'scale')
        self.assertEqual(by['I19-replies-timelog.csv']['verdict'], 'extend')
        self.assertIn('no agreed pilot matches', by['notes.csv']['error'])
        code, text = run('logs', folder, '--project', self.project, '-o', os.path.join(self.tmp, 'logs.csv'))
        self.assertEqual(len(list(csv.reader(io.StringIO(self.read('logs.csv'))))), 4)

    def test_utf16_and_byte_order_marks_are_read_as_the_browser_reads_them(self):
        text = 'Idea\tCost of a mistake (\u00a3)\nCaf\u00e9 orders\t\u00a320\n'
        for name, raw in (('utf16le.txt', b'\xff\xfe' + text.encode('utf-16-le')), ('utf16be.txt', b'\xfe\xff' + text.encode('utf-16-be')),
                          ('bom.csv', b'\xef\xbb\xbf' + text.encode('utf-8'))):
            path = os.path.join(self.tmp, name)
            with open(path, 'wb') as fh:
                fh.write(raw)
            self.assertEqual(jobs.read_text(path), text, name)
        # Bytes Windows-1252 leaves undefined stand for themselves, as in a browser.
        self.assertEqual(jobs.decode_bytes(b'a\x81\xa3'), 'a\x81\u00a3')

    def test_old_spreadsheet_encoding_is_read(self):
        path = os.path.join(self.tmp, 'old.csv')
        with open(path, 'wb') as fh:
            fh.write('Idea,Cost of a mistake (\u00a3)\nCaf\u00e9 orders,\u00a320\n'.encode('cp1252'))
        text = jobs.read_text(path)
        r = m.read_ideas(text, 'old.csv')
        self.assertEqual(r['ideas'][0]['title'], 'Caf\u00e9 orders')
        self.assertEqual(r['ideas'][0]['errCost'], [None, 2000, None])


if __name__ == '__main__':
    unittest.main()
