"""The command-line tool, command by command, in temporary folders."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time

from pencilled import changes, cli, core, session
from tests.py.support import ROOT, TempDirTestCase, icalendar, parse_ics, sample_bytes, sample_path

TODAY = '2026-12-24'


def run(*argv):
    """(exit status, printed text, error text) for one command."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv), out=out)
        except SystemExit as e:  # argparse refusing the arguments
            code = e.code
    return code, out.getvalue(), err.getvalue()


def read(path):
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


class ModuleTest(TempDirTestCase):
    def test_python_dash_m(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        p = subprocess.run([sys.executable, '-m', 'pencilled', '--help'], cwd=ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0)
        for word in ('read', 'split', 'batch', 'publish', 'hours', 'check', 'watch', 'rota'):
            self.assertIn(word, p.stdout)
        p = subprocess.run([sys.executable, '-m', 'pencilled', 'check', sample_path('awkward/rota-no-dates.csv'), '--today', TODAY],
                           cwd=ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 2)  # "which week is this rota for?" is a fix

    def test_output_into_a_closed_pipe_is_quiet(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        files = [sample_path('outlook-calendar-export.ics'), sample_path('module-timetable.csv'), sample_path('rota-w-c-4-jan-2027.xlsx')]
        for argv, status in ((['read', '--json'], 0), (['read'], 0), (['check'], 2)):
            # as "... | head" does: the reader goes away before the output is all written
            p = subprocess.Popen([sys.executable, '-m', 'pencilled'] + argv + files + ['--today', TODAY], cwd=ROOT, env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p.stdout.close()
            err = p.stderr.read().decode('utf-8', 'replace')
            p.stderr.close()
            self.assertEqual(p.wait(), status, argv)
            self.assertEqual(err, '', argv)

    def test_a_file_that_is_not_there_is_named(self):
        # the README's examples name your own files; run as they stand, they say so and point at a sample
        for command in (['read'], ['check'], ['split', '--out', self.path('out')], ['hours'], ['rota', '--out', self.path('r.xlsx')]):
            code, _, err = run(*(command[:1] + ['rota.xlsx'] + command[1:] + ['--today', TODAY]))
            self.assertEqual(code, 2, command)
            self.assertIn('There is no file called "rota.xlsx" in %s.' % os.getcwd(), err)
            self.assertIn('samples', err)
        code, _, err = run('read', os.path.join(ROOT, 'samples'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('it is a folder, not a file', err)
        # one file missing among others: the rest is done, and the status says something was wrong
        code, out, _ = run('split', sample_path('module-timetable.csv'), self.path('nope.csv'), '--out', self.path('o'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('skipped %s: there is no such file in' % self.path('nope.csv'), out)
        self.assertTrue(os.path.isfile(self.path('o', 'module-timetable.ics')))
        code, out, _ = run('read', sample_path('module-timetable.csv'), self.path('nope.csv'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('could not be opened: there is no such file in', out)

    def test_bad_arguments(self):
        self.assertEqual(run('read', sample_path('module-timetable.csv'), '--today', '24/12/2026')[0], 2)
        code, _, err = run('read', sample_path('module-timetable.csv'), '--tz', 'Mars/Olympus')
        self.assertEqual(code, 2)
        self.assertIn('Unknown time zone', err)
        self.assertEqual(run()[0], 2)


class ReadTest(TempDirTestCase):
    def test_read_shows_layout_calendars_and_findings(self):
        code, out, _ = run('read', sample_path('rota-w-c-4-jan-2027.xlsx'), sample_path('awkward/not-a-schedule.csv'), '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertIn('read as a rota with people down the side and days across: 44 events', out)
        self.assertIn('Priya Shah', out)
        self.assertIn('5 shifts, 40 hours', out)
        self.assertIn('fix    Code \u201cST\u201d has no times', out)
        self.assertIn('No dates in not-a-schedule.csv', out)

    def test_read_with_me_says_whose_schedules_are_yours(self):
        files = [sample_path('awkward/rota-pasted-from-email.txt'), sample_path('module-timetable.csv'), sample_path('fixtures-2nd-xv-pasted.txt')]
        code, out, _ = run('read', *files, '--me', 'Priya', '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertIn('Yours (--me Priya): Priya, Module timetable, Fenwick Vale RFC 2nd XV.', out)
        self.assertIn('check  Your Mon 11 Jan: two schedules at once', out)
        self.assertIn('(rota-pasted-from-email.txt) overlaps BMN204 Marketing Analytics: Lecture', out)
        _, out, _ = run('read', *files, '--today', TODAY)
        self.assertNotIn('two schedules at once', out)
        self.assertNotIn('Yours', out)
        _, out, _ = run('read', sample_path('rota-w-c-4-jan-2027.xlsx'), '--me', 'Nobody', '--today', TODAY)
        self.assertIn('Yours (--me Nobody): nothing.', out)

    def test_read_a_word_document(self):
        code, out, _ = run('read', sample_path('open-day-volunteers.docx'), '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertIn('tables in a Word document, read as one event per row: 10 events', out)
        self.assertIn('Hana', out)

    def test_read_as_json(self):
        code, out, _ = run('read', sample_path('fixtures-2nd-xv-pasted.txt'), '--json', '--today', TODAY)
        data = json.loads(out)
        self.assertEqual(len(data['events']), 12)
        self.assertEqual(data['calendars'][0]['name'], 'Fenwick Vale RFC 2nd XV')


class SplitTest(TempDirTestCase):
    def test_one_file_per_person(self):
        code, out, _ = run('split', sample_path('rota-w-c-4-jan-2027.xlsx'), '--out', self.path('out'), '--today', TODAY)
        self.assertEqual(code, 0)
        names = sorted(os.listdir(self.path('out')))
        self.assertIn('priya-shah.ics', names)
        self.assertIn('everyone.ics', names)
        self.assertIn('messages.txt', names)
        self.assertEqual(len([n for n in names if n.endswith('.ics')]), 10)
        self.assertEqual(len(re.findall(r'^wrote ', out, re.M)), 11)
        messages = read(self.path('out', 'messages.txt'))
        self.assertIn('Hi Priya, here are your shifts for Mon 4 Jan to Sat 9 Jan:', messages)
        priya = read(self.path('out', 'priya-shah.ics'))
        self.assertIn('TRIGGER:-PT60M', priya)
        self.assertIn('DTSTAMP:20261224T120000Z', priya)
        everyone = read(self.path('out', 'everyone.ics'))
        self.assertIn('SUMMARY:Priya Shah: Early shift', everyone)
        if icalendar is not None:
            for n in names:
                if n.endswith('.ics'):
                    parse_ics(read(self.path('out', n)))
            self.assertEqual(len(parse_ics(everyone).walk('VEVENT')), 44)

    def test_options(self):
        code, _, _ = run('split', sample_path('consulting-society-term-card.csv'), '--out', self.path('o'), '--today', TODAY,
                         '--alarm', 'none', '--join-repeats', '--prefix', 'Society: ', '--tz', 'UTC')
        self.assertEqual(code, 0)
        text = read(self.path('o', 'consulting-society-term-card.ics'))
        self.assertNotIn('VALARM', text)
        self.assertIn('RRULE:FREQ=WEEKLY;COUNT=10', text)
        self.assertIn('SUMMARY:Society: Case practice', text)
        self.assertIn('DTSTART:20270112T183000Z', text)
        self.assertNotIn('VTIMEZONE', text)

    def test_a_word_document(self):
        code, out, _ = run('split', sample_path('open-day-volunteers.docx'), '--out', self.path('vol'), '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(self.path('vol'))),
                         ['everyone.ics', 'freya.ics', 'hana.ics', 'marcus.ics', 'messages.txt', 'olu.ics', 'priya.ics'])
        hana = read(self.path('vol', 'hana.ics'))
        self.assertIn('SUMMARY:Open day volunteers', hana)  # the document's first line names entries with no title
        self.assertIn('LOCATION:Stall A\\, main hall', hana)
        if icalendar is not None:
            self.assertEqual(len(parse_ics(hana).walk('VEVENT')), 2)

    def test_same_input_same_bytes(self):
        run('split', sample_path('module-timetable.csv'), '--out', self.path('a'), '--today', TODAY)
        run('split', sample_path('module-timetable.csv'), '--out', self.path('b'), '--today', TODAY)
        for n in os.listdir(self.path('a')):
            self.assertEqual(read(self.path('a', n)), read(self.path('b', n)), n)


class BatchTest(TempDirTestCase):
    def setUp(self):
        TempDirTestCase.setUp(self)
        os.makedirs(self.path('term'))
        for n in ('rota-w-c-4-jan-2027-draft.xlsx', 'rota-w-c-4-jan-2027.xlsx', 'fixtures-2nd-xv-pasted.txt'):
            shutil.copy(sample_path(n), self.path('term', n))
        with open(self.path('term', 'rota-w-c-11-jan-2027.csv'), 'w', encoding='utf-8') as f:
            f.write('Rota w/c 11/01/27\nName,Mon,Tue,Wed,Thu,Fri\nPriya Shah,7-3,7-3,off,2-10,2-10\nTom Okafor,2-10,2-10,7-3,off,off\n')
        with open(self.path('term', 'notes.pdf'), 'wb') as f:
            f.write(b'%PDF-1.4 not a schedule')

    def test_merged_per_person_with_a_report(self):
        code, out, _ = run('batch', self.path('term'), '--out', self.path('out'), '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertEqual(out.split('\n')[1:5], ['  fixtures-2nd-xv-pasted.txt', '  rota-w-c-4-jan-2027-draft.xlsx',
                                                '  rota-w-c-4-jan-2027.xlsx', '  rota-w-c-11-jan-2027.csv'])
        self.assertIn('41 events replaced by a later file.', out)
        priya = read(self.path('out', 'priya-shah.ics'))
        self.assertEqual(priya.count('BEGIN:VEVENT'), 9)  # five in the first week, four in the second
        report = read(self.path('out', 'report.html'))
        self.assertTrue(report.startswith('<!DOCTYPE html>'))
        self.assertIn('Week commencing Mon 11 Jan 2027', report)
        self.assertIn('Priya Shah', report)
        self.assertIn('Findings', report)
        self.assertNotIn('http://', report.replace('http://www.w3.org', ''))
        self.assertNotIn('<script', report)
        if icalendar is not None:
            parse_ics(priya)

    def test_replace_covered_drops_shifts_a_revision_removed(self):
        with open(self.path('term', 'zz-revised.csv'), 'w', encoding='utf-8') as f:
            f.write('Rota w/c 11/01/27\nName,Mon,Tue,Wed,Thu,Fri\nPriya Shah,7-3,off,off,off,off\nTom Okafor,off,off,off,off,off\n')
        run('batch', self.path('term'), '--out', self.path('plain'), '--today', TODAY)
        run('batch', self.path('term'), '--out', self.path('covered'), '--today', TODAY, '--replace-covered')
        self.assertEqual(read(self.path('plain', 'priya-shah.ics')).count('BEGIN:VEVENT'), 9)
        # the revision covers Monday to Friday of the second week: Priya keeps only her Monday there,
        # and Tom, who is not in it, keeps only his first week
        self.assertEqual(read(self.path('covered', 'priya-shah.ics')).count('BEGIN:VEVENT'), 6)
        self.assertEqual(read(self.path('covered', 'tom-okafor.ics')).count('BEGIN:VEVENT'), 6)
        self.assertEqual(read(self.path('plain', 'tom-okafor.ics')).count('BEGIN:VEVENT'), 9)
        self.assertEqual(read(self.path('covered', 'fenwick-vale-rfc-2nd-xv.ics')).count('BEGIN:VEVENT'), 12)

    def test_order_by_time_changed(self):
        os.utime(self.path('term', 'rota-w-c-4-jan-2027.xlsx'), (1, 1))
        _, out, _ = run('batch', self.path('term'), '--out', self.path('out'), '--today', TODAY, '--order', 'mtime')
        self.assertEqual(out.split('\n')[1], '  rota-w-c-4-jan-2027.xlsx')

    def test_missing_folder(self):
        self.assertEqual(run('batch', self.path('nope'), '--out', self.path('out'))[0], 2)


class PublishTest(TempDirTestCase):
    def publish(self, name, today):
        return run('publish', sample_path(name), '--feed', self.path('feed'), '--today', today)

    def keyed(self, fn):
        text = read(self.path('feed', fn))
        out = {}
        for block in text.split('BEGIN:VEVENT')[1:]:
            key = re.search(r'X-PENCILLED-KEY:([^\r]+)', block).group(1)
            out[key] = (int(re.search(r'SEQUENCE:(\d+)', block).group(1)), re.search(r'STATUS:(\w+)', block).group(1),
                        re.search(r'UID:([^\r]+)', block).group(1))
        return out

    def test_a_living_feed(self):
        code, out, _ = self.publish('rota-w-c-4-jan-2027-draft.xlsx', '2026-12-24')
        self.assertEqual(code, 0)
        self.assertIn('Priya Shah: 5 new, 0 changed, 0 cancelled, 0 unchanged', out)
        first = self.keyed('callum-reid.ics')
        # the final version: one shift changed, one added
        _, out, _ = self.publish('rota-w-c-4-jan-2027.xlsx', '2026-12-28')
        self.assertIn('Callum Reid: 1 new, 1 changed, 0 cancelled, 4 unchanged', out)
        second = self.keyed('callum-reid.ics')
        self.assertEqual(second['Callum Reid|2027-01-09|0'][0], first['Callum Reid|2027-01-09|0'][0] + 1)
        self.assertEqual(second['Callum Reid|2027-01-09|0'][2], first['Callum Reid|2027-01-09|0'][2])  # same UID: no duplicate
        self.assertEqual(second['Callum Reid|2027-01-05|0'], first['Callum Reid|2027-01-05|0'])
        changes_txt = read(self.path('feed', 'changes.txt'))
        self.assertIn('Hi Callum, 2 changes to your calendar:', changes_txt)
        # people who subscribe have nothing attached: their calendar updates by itself
        self.assertNotIn('attached', changes_txt)
        self.assertIn('Your subscribed calendar updates by itself, so there is nothing to open or import.', changes_txt)
        # the same again: nothing moves
        _, out, _ = self.publish('rota-w-c-4-jan-2027.xlsx', '2026-12-29')
        self.assertEqual(self.keyed('callum-reid.ics'), second)
        self.assertEqual(read(self.path('feed', 'changes.txt')), 'No changes since the last run.\n')
        # back to the draft: the added shift is cancelled, with a higher sequence
        _, out, _ = self.publish('rota-w-c-4-jan-2027-draft.xlsx', '2026-12-30')
        third = self.keyed('callum-reid.ics')
        self.assertEqual(third['Callum Reid|2027-01-09|1'][:2], (1, 'CANCELLED'))
        self.assertIn('cancelled: 16:00\u201320:00 Shift', read(self.path('feed', 'changes.txt')))
        state = json.loads(read(self.path('feed', 'feed-state.json')))
        ent = state['calendars']['Callum Reid']['events']['Callum Reid|2027-01-09|1']
        self.assertEqual((ent['state'], ent['seq'], ent['cancelledOn']), ('cancelled', 1, '2026-12-30'))
        if icalendar is not None:
            vevents = parse_ics(read(self.path('feed', 'callum-reid.ics'))).walk('VEVENT')
            self.assertEqual(len(vevents), 6)  # the draft's five, and the cancellation
        # 30 days after the date the cancellation is dropped
        _, out, _ = self.publish('rota-w-c-4-jan-2027-draft.xlsx', '2027-02-10')
        self.assertIn('1 old cancellation dropped', out)
        self.assertNotIn('Callum Reid|2027-01-09|1', self.keyed('callum-reid.ics'))

    def test_a_file_that_cannot_be_read_publishes_nothing(self):
        self.publish('rota-w-c-4-jan-2027.xlsx', '2026-12-24')
        before = {n: read(self.path('feed', n)) for n in os.listdir(self.path('feed'))}
        # a typing slip in the file name must not cancel everybody's shifts
        code, _, err = run('publish', sample_path('rota-w-c-4-jan-2027.xlsx'), self.path('rota-w-c-11-jan.xlsx'), '--feed', self.path('feed'),
                           '--today', '2026-12-25')
        self.assertEqual(code, 2)
        self.assertIn('Nothing was published', err)
        self.assertIn('rota-w-c-11-jan.xlsx could not be read (there is no such file in', err)
        self.assertEqual({n: read(self.path('feed', n)) for n in os.listdir(self.path('feed'))}, before)
        code, _, err = run('publish', self.path('nowhere.xlsx'), '--feed', self.path('feed2'), '--today', '2026-12-25')
        self.assertEqual(code, 2)
        self.assertIn('There is no file called "nowhere.xlsx"', err)
        self.assertFalse(os.path.exists(self.path('feed2')))

    def test_a_person_who_leaves_keeps_a_file_of_cancellations(self):
        self.publish('rota-w-c-4-jan-2027.xlsx', '2026-12-24')
        code, _, _ = run('publish', sample_path('awkward/rota-no-dates.csv'), '--feed', self.path('feed'), '--today', '2026-12-25')
        self.assertEqual(code, 0)
        aisha = self.keyed('aisha-begum.ics')
        self.assertTrue(aisha and all(v[1] == 'CANCELLED' and v[0] == 1 for v in aisha.values()))
        self.assertIn('priya.ics', os.listdir(self.path('feed')))


class HoursTest(TempDirTestCase):
    def test_table_csv_and_page(self):
        code, out, _ = run('hours', sample_path('outlook-calendar-export.ics'), '--by', 'category', '--period', 'month',
                           '--rule', 'Coombe=Coombe Cycles', '--csv', self.path('h.csv'), '--html', self.path('h.html'), '--today', TODAY)
        self.assertEqual(code, 0)
        lines = out.split('\n')
        self.assertEqual(lines[0].split(), ['Group', 'Jan', '2027', 'Feb', '2027', 'Mar', '2027', 'Total', 'Events'])
        self.assertIn('27.25', out)
        csv = read(self.path('h.csv'))
        self.assertEqual(csv.split('\r\n')[0], 'Group,Jan 2027,Feb 2027,Mar 2027,Total hours,Events')
        st = session.new_state(core.day_num(2026, 12, 24))
        st['sources'] += session.sources_from_file(st, 'outlook-calendar-export.ics', sample_bytes('outlook-calendar-export.ics'))
        b = session.build(st)
        want = changes.hours_csv(changes.hours_summary(b['events'], {'by': 'category', 'period': 'month',
                                                                     'rules': [{'match': 'Coombe', 'group': 'Coombe Cycles'}]}))
        self.assertEqual(csv, want)
        page = read(self.path('h.html'))
        self.assertIn('<table>', page)
        self.assertNotIn('<script', page)
        self.assertIn('Fernside Caf\u00e9', page)

    def test_a_missing_file_is_an_error(self):
        code, out, _ = run('hours', sample_path('module-timetable.csv'), self.path('nope.csv'), '--period', 'total', '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('skipped %s: there is no such file in %s' % (self.path('nope.csv'), self.path('').rstrip(os.sep)), out)
        self.assertIn('Module timetable', out)  # the hours of the files that could be read are still shown

    def test_dates_and_all_day(self):
        code, out, _ = run('hours', sample_path('rota-w-c-4-jan-2027.xlsx'), '--from', '2027-01-06', '--to', '2027-01-07',
                           '--period', 'total', '--all-day-hours', '7.5', '--count-leave', '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertIn('Aisha Begum', out)  # her two days of leave count, at 7.5 hours each
        self.assertRegex(out, r'Aisha Begum\s+15\.00\s+15\.00\s+2')


class CheckTest(TempDirTestCase):
    def test_exit_status(self):
        self.assertEqual(run('check', sample_path('awkward/old-phone-export.vcs'), '--today', TODAY)[0], 0)
        self.assertEqual(run('check', sample_path('awkward/rota-pasted-from-email.txt'), '--today', TODAY)[0], 1)
        self.assertEqual(run('check', sample_path('rota-w-c-4-jan-2027.xlsx'), '--today', TODAY)[0], 2)
        self.assertEqual(run('check', sample_path('module-timetable.csv'), '--today', TODAY)[0], 0)
        self.assertEqual(run('check', sample_path('module-timetable.csv'), '--today', TODAY, '--strict')[0], 1)
        self.assertEqual(run('check', self.path('missing.csv'), '--today', TODAY)[0], 2)
        with open(self.path('scan.pdf'), 'wb') as f:
            f.write(b'%PDF-1.7')
        code, out, _ = run('check', self.path('scan.pdf'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('This is a PDF', out)

    def test_files_that_cannot_be_read_are_not_called_clean(self):
        code, out, _ = run('check', sample_path('awkward/old-phone-export.vcs'), self.path('nope.csv'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('could not read nope.csv: there is no such file in', out)
        self.assertIn('Nothing to fix or check in the files that could be read.', out)
        self.assertNotIn('Nothing to fix or check.\n', out)
        with open(self.path('scan.pdf'), 'wb') as f:
            f.write(b'%PDF-1.7')
        code, out, _ = run('check', self.path('scan.pdf'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('Nothing was checked: none of the files could be read.', out)
        code, out, err = run('check', self.path('rota.xlsx'), self.path('timetable.csv'), '--today', TODAY)
        self.assertEqual((code, out), (2, ''))
        self.assertIn('None of the files could be opened:\n  %s: there is no such file in' % self.path('rota.xlsx'), err)

    def test_me_finds_your_schedules_at_once(self):
        files = [sample_path('module-timetable.csv'), sample_path('fixtures-2nd-xv-pasted.txt')]
        # the timetable and the fixtures are each a calendar of their own, so both are yours, but they never meet
        code, out, _ = run('check', *files, '--me', 'Priya', '--today', TODAY)
        self.assertNotIn('two schedules at once', out)
        rota = self.path('rota.csv')
        with open(rota, 'w', encoding='utf-8') as f:
            f.write('Rota w/c 11/01/27\nName,Mon,Tue,Wed\nPriya Shah,9-5,off,off\nTom Okafor,off,9-5,off\n')
        code, out, _ = run('check', sample_path('module-timetable.csv'), rota, '--me', 'Priya', '--today', TODAY)
        self.assertEqual(code, 1)
        self.assertEqual(out.count('two schedules at once'), 1)
        self.assertIn('Shift 09:00\u201317:00 (rota.csv) overlaps BMN204 Marketing Analytics: Lecture 10:00\u201311:00 (module-timetable.csv).',
                      ' '.join(out.split()))
        # Tom's day is not Priya's business
        code, out, _ = run('check', sample_path('module-timetable.csv'), rota, '--me', 'Tom', '--today', TODAY)
        self.assertNotIn('Your Mon 11 Jan', out)


class RotaTest(TempDirTestCase):
    def test_xlsx_and_csv(self):
        code, out, _ = run('rota', sample_path('rota-w-c-4-jan-2027.xlsx'), '--out', self.path('rota.xlsx'), '--csv', self.path('rota.csv'),
                           '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertIn('wrote %s (9 people, Mon 4 Jan to Sun 10 Jan 2027, from rota-w-c-4-jan-2027.xlsx)' % self.path('rota.xlsx'), out)
        lines = read(self.path('rota.csv')).split('\r\n')
        self.assertEqual(lines[0], 'Bramblewick Sweets: staff rota (checked Thu 24 Dec 2026)')
        self.assertEqual(lines[1], 'Name,Mon 4 Jan,Tue 5 Jan,Wed 6 Jan,Thu 7 Jan,Fri 8 Jan,Sat 9 Jan,Sun 10 Jan,Hours')
        self.assertEqual(lines[2], 'Priya Shah,E,E,,M,L,E,,40')
        self.assertIn('Callum Reid,,M,L,L,,"07:00-11:00, 16:00-20:00",M,40', lines)
        self.assertIn('Aisha Begum,Holiday,Holiday,Holiday,Holiday,Holiday,,,0', lines)
        self.assertIn('"E = Early, 07:00-15:00"', lines)
        with open(self.path('rota.xlsx'), 'rb') as f:
            data = f.read()
        self.assertEqual(data[:2], b'PK')
        from tests.py.support import read_xlsx_openpyxl
        wb = read_xlsx_openpyxl(data)
        if wb is not None:
            ws = wb.worksheets[0]
            self.assertEqual(ws.title, 'Rota')
            self.assertEqual(ws['A3'].value, 'Priya Shah')
            self.assertEqual(ws['I3'].value, 40)

    def test_title_and_days(self):
        code, _, _ = run('rota', sample_path('rota-w-c-4-jan-2027.xlsx'), '--csv', self.path('r.csv'), '--title', '',
                         '--from', '2027-01-08', '--to', '2027-01-09', '--today', TODAY)
        self.assertEqual(code, 0)
        lines = read(self.path('r.csv')).split('\r\n')
        self.assertEqual(lines[0], 'Name,Fri 8 Jan,Sat 9 Jan,Hours')
        self.assertEqual(lines[1], 'Priya Shah,L,E,16')

    def test_needs_a_rota_and_somewhere_to_write(self):
        code, _, err = run('rota', sample_path('rota-w-c-4-jan-2027.xlsx'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('Say where to write the rota', err)
        code, _, err = run('rota', sample_path('module-timetable.csv'), '--out', self.path('x.xlsx'), '--today', TODAY)
        self.assertEqual(code, 2)
        self.assertIn('None of these files is a rota', err)
        self.assertFalse(os.path.exists(self.path('x.xlsx')))


class WatchTest(TempDirTestCase):
    def test_once_then_only_what_changed(self):
        os.makedirs(self.path('in'))
        shutil.copy(sample_path('awkward/rota-no-dates.csv'), self.path('in', 'rota.csv'))
        shutil.copy(sample_path('fixtures-2nd-xv-pasted.txt'), self.path('in', 'fixtures.txt'))
        code, out, _ = run('watch', self.path('in'), '--out', self.path('out'), '--once', '--today', TODAY)
        self.assertEqual(code, 0)
        self.assertIn('fixtures.txt (new): 12 events', out)
        self.assertIn('rota.csv (new): 15 events', out)
        self.assertIn('priya.ics', os.listdir(self.path('out', 'rota')))
        self.assertEqual(run('watch', self.path('in'), '--out', self.path('out'), '--once', '--today', TODAY)[1],
                         'Nothing new in %s.\n' % self.path('in'))
        time.sleep(0.01)
        with open(self.path('in', 'rota.csv'), 'w', encoding='utf-8') as f:
            f.write('Name,Mon 4 Jan 2027,Tue 5 Jan 2027,Wed 6 Jan 2027\nAlice,7-3,7-3,off\n')
        os.remove(self.path('in', 'fixtures.txt'))
        _, out, _ = run('watch', self.path('in'), '--out', self.path('out'), '--once', '--today', TODAY)
        self.assertIn('rota.csv (changed): 2 events', out)
        self.assertIn('fixtures.txt was removed', out)
        self.assertEqual(sorted(os.listdir(self.path('out', 'rota'))), ['alice.ics', 'everyone.ics', 'messages.txt'])
