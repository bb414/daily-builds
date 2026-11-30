"""Tests of the command-line tool, run on the sample files in a temporary folder."""

import contextlib
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

import support
from support import M, ROOT, sample_path

from selection_night import cli

SQUAD = sample_path('squad.csv')
CHAT = sample_path('whatsapp-chat.txt')
FORM = sample_path('form-responses.csv')
SEASON = sample_path('season-so-far.csv')
FIXTURES = ['--fixture', '1st XV|2026-12-05|Haddon Moor|away|KO 14:30|meet 11:45|Haddon Moor RFC, Moor Lane|the clubhouse|Black socks.',
            '--fixture', '2nd XV|05/12/2026|Tollmere Vale 2nds|home|14:00|12:45|Corvid Park, pitch 1']


def run_cli(*argv):
    """Runs the tool in this process. Returns (exit code, standard output, standard error)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as e:  # argparse: --help and usage errors
            code = e.code
    return code, out.getvalue(), err.getvalue()


def make_xlsx(path, rows, sheet='Sheet1'):
    """A small real .xlsx (inline strings) for the tests."""
    import zipfile
    from xml.sax.saxutils import escape

    def col(i):
        name = ''
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            name = chr(65 + r) + name
        return name
    data = ''.join('<row r="%d">%s</row>' % (ri + 1, ''.join('<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (col(ci), ri + 1, escape(str(v)))
                                                             for ci, v in enumerate(r) if str(v) != '')) for ri, r in enumerate(rows))
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('xl/workbook.xml', '<workbook xmlns:r="r"><sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>' % sheet)
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', '<worksheet><sheetData>%s</sheetData></worksheet>' % data)
    return path


def read_file(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def read_raw(path):
    """A text file as written, line endings and all."""
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def read_csv(path):
    """A CSV the tool wrote (with its byte order mark) or any other."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.reader(f))


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, text, mode='w'):
        with open(self.path(name), mode, **({} if 'b' in mode else {'encoding': 'utf-8', 'newline': ''})) as f:
            f.write(text)
        return self.path(name)


class PickTests(CliTestCase):
    def test_pick_writes_every_file(self):
        out = self.path('week')
        code, stdout, stderr = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--history', SEASON, '--club', 'Corvid Park RFC', '--out', out, *FIXTURES)
        self.assertEqual((code, stderr), (0, ''))
        self.assertEqual(sorted(os.listdir(out)), ['1st-xv-message.txt', '2nd-xv-message.txt', 'chase.txt', 'matchday.ics', 'team-sheets.csv', 'team-sheets.html'])
        self.assertIn('23 named (15 starting, 8 replacements), 6 front-row trained', stdout)
        self.assertIn('18 named (15 starting, 3 replacements)', stdout)
        self.assertIn('GREEN   Good to go', stdout)
        self.assertIn('YELLOW  Bench not full', stdout)
        self.assertIn('The other legal option is 22 for the 1st XV and 20 for the 2nd XV', stdout.replace('\n    ', ' '))
        self.assertIn('Available but not picked (6)', stdout)
        self.assertIn('46 in, 11 out, 1 maybe, 0 unclear, 2 no reply', stdout)
        with open(os.path.join(out, '1st-xv-message.txt'), encoding='utf-8') as f:
            message = f.read()
        self.assertTrue(message.startswith('*1st XV away at Haddon Moor*\nSat 5 Dec, KO 2:30pm, meet 11:45am at the clubhouse\nHaddon Moor RFC, Moor Lane\n'))
        self.assertIn('Black socks.', message)
        with open(os.path.join(out, '2nd-xv-message.txt'), encoding='utf-8') as f:
            self.assertIn('Travelling reserve: Finn Galloway, Gus Hollins', f.read())
        rows = read_csv(os.path.join(out, 'team-sheets.csv'))
        self.assertEqual(rows[0], ['Date', 'Team', 'Opponent', 'Home or away', 'Number', 'Position', 'Player', 'Role', 'Front row', 'Reply'])
        self.assertEqual(len(rows), 1 + 23 + 18)
        with open(os.path.join(out, 'matchday.ics'), encoding='utf-8', newline='') as f:
            ics = f.read()
        self.assertEqual(ics.count('BEGIN:VEVENT'), 2)
        self.assertIn('\r\nDTSTART;TZID=Europe/London:20261205T114500\r\n', ics)
        with open(os.path.join(out, 'chase.txt'), encoding='utf-8') as f:
            self.assertEqual(f.read(), 'Availability for Sat 5 Dec: please reply in or out.\nStill need to hear from: @Jack, @Connor\nCan you confirm: @Lewis\n')
        with open(os.path.join(out, 'team-sheets.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertEqual(page.count('<section class="sheet">'), 4)
        self.assertIn("Referee's sheet", page)
        self.assertIn('<p class="meta">Away at Haddon Moor', page)
        self.assertIn('<p class="meta">v Tollmere Vale 2nds (home)', page)
        self.assertIn('FR (HK)', page)
        self.assertIn('@page{size:A4', page)

    def test_red_card_exit_code_and_no_fail(self):
        args = ['pick', '--squad', SQUAD, '--replies', CHAT, '--teams', '1st XV:8,2nd XV:8,3rd XV:8', '--date', '2026-12-05']
        code, stdout, _ = run_cli(*args)
        self.assertEqual(code, cli.EXIT_PICK_RED)
        self.assertIn('RED ', stdout)
        self.assertIn('Red cards for', stdout)
        self.assertEqual(run_cli(*args, '--no-fail')[0], 0)

    def test_settings_options(self):
        code, stdout, _ = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--fr-priority', 'most', '--fairness', '100',
                                  '--maybes', 'never', '--date', '2026-12-05', '--format', 'union15')
        self.assertEqual(code, 0)
        self.assertIn('22 named (15 starting, 7 replacements)', stdout)
        self.assertIn('20 named (15 starting, 5 replacements)', stdout)
        code, stdout, _ = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--format', 'sevens', '--teams', '1st VII,2nd VII:3', '--no-fail')
        self.assertIn('12 named (7 starting, 5 replacements)', stdout)
        self.assertIn('Match date:', stdout)

    def test_project_file(self):
        state = support.sample_state()
        state['locks'] = {'kofi-mensah': {'slot': 'out'}}
        project = self.write('week.json', json.dumps(M.make_project(state)))
        out = self.path('from-project')
        code, stdout, _ = run_cli('pick', '--project', project, '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('WhatsApp: Corvid Park RFC Squad', stdout)
        with open(os.path.join(out, '1st-xv-message.txt'), encoding='utf-8') as f:
            self.assertNotIn('Kofi Mensah', f.read())
        self.assertEqual(run_cli('pick', '--project', project, '--squad', SQUAD)[0], cli.EXIT_INPUT)

    def test_input_errors(self):
        empty = self.write('empty.csv', 'Name,Positions\r\n')
        book = self.write('book.xlsx', b'PK\x03\x04rest', 'wb')
        other = self.write('other.json', '{"app": "something else"}')
        cases = [
            (['pick', '--squad', self.path('missing.csv'), '--replies', CHAT], 'Cannot find the squad file'),
            (['pick', '--squad', book, '--replies', CHAT], 'does not look like a .zip file'),
            (['pick', '--squad', empty, '--replies', CHAT], 'No players found'),
            (['pick', '--squad', self.tmp, '--replies', CHAT], 'is a folder'),
            (['pick', '--squad', SQUAD], '--replies'),
            (['pick', '--squad', SQUAD, '--replies', self.path('nope.txt')], 'Cannot find the replies file'),
            (['pick', '--squad', SQUAD, '--replies', CHAT, '--teams', '1st XV:9'], 'at most 8 replacements'),
            (['pick', '--squad', SQUAD, '--replies', CHAT, '--fairness', '140'], '--fairness'),
            (['pick', '--squad', SQUAD, '--replies', CHAT, '--fixture', '4th XV|2026-12-05'], 'is not one of the teams'),
            (['pick', '--squad', SQUAD, '--replies', CHAT, '--fixture', '1st XV|31/02/2026'], 'Could not read the date'),
            (['pick', '--squad', SQUAD, '--replies', CHAT, '--fixture', '1st XV|2026-12-05|X|neutral'], 'home'),
            (['pick', '--squad', SQUAD, '--replies', CHAT, '--fixture', '1st XV||X|home|25:99'], 'kick-off time'),
            (['pick', '--project', other], 'was not saved by Selection night'),
            (['season', '--squad', SQUAD, empty], 'No season record could be read from'),
            (['check', '--squad', SQUAD, '--sheet', SQUAD], 'Number column'),
        ]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, stdout, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)
                self.assertNotIn('Traceback', stderr)

    def test_usage_errors_and_help(self):
        code, _, stderr = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--bogus')
        self.assertEqual(code, cli.EXIT_INPUT)
        self.assertIn('unrecognised arguments', stderr)
        self.assertEqual(run_cli('pick', '--format', 'rugbyleague', '--squad', SQUAD)[0], cli.EXIT_INPUT)
        self.assertEqual(run_cli()[0], cli.EXIT_INPUT)
        for command in ([], ['pick'], ['season'], ['check'], ['merge'], ['chase']):
            code, stdout, _ = run_cli(*command, '--help')
            self.assertEqual(code, 0)
            self.assertIn('usage:', stdout)
        self.assertIn('exit codes', run_cli('--help')[1])


class SeasonTests(CliTestCase):
    def test_season_report_from_records_sheets_and_projects(self):
        week = self.path('week')
        self.assertEqual(run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--out', week, *FIXTURES)[0], 0)
        folder = os.path.join(self.tmp, 'records')
        os.makedirs(folder)
        with open(os.path.join(folder, 'week.json'), 'w', encoding='utf-8') as f:
            f.write(json.dumps(M.make_project(support.sample_state())))
        out = self.path('season')
        code, stdout, stderr = run_cli('season', '--squad', SQUAD, SEASON, os.path.join(week, 'team-sheets.csv'), folder, '--out', out, '--club', 'Corvid Park RFC')
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Season record: 8 weekends, Sat 17 Oct 2026 to Sat 5 Dec 2026', stdout)
        self.assertIn('Players due a game', stdout)
        self.assertIn('Will Dunmore', stdout)
        self.assertEqual(sorted(os.listdir(out)), ['appearances.csv', 'season-record.csv', 'season-report.html'])
        record = read_csv(os.path.join(out, 'season-record.csv'))
        self.assertEqual(record[0], ['Date', 'Team', 'Opponent', 'Home or away', 'Number', 'Player', 'Status'])
        self.assertIn(['2026-12-05', '1st XV', 'Haddon Moor', 'away', '1', 'Tom Hadley', 'Started'], record)
        # The 7 weekends of the sample keep their availability lists after the project's copy replaces them.
        self.assertIn('Available, not picked', [r[6] for r in record if r[0] == '2026-11-28'])
        appearances = read_csv(os.path.join(out, 'appearances.csv'))
        self.assertEqual(len(appearances), 61)
        self.assertEqual(appearances[0][:5], ['Player', 'Usual team', 'Front row', 'Weekends recorded', 'Picked'])
        with open(os.path.join(out, 'season-report.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertIn('<svg', page)
        self.assertIn('Appearances per player', page)
        self.assertIn('Squad depth per weekend', page)
        self.assertIn('Who is due a game', page)
        self.assertIn('@media print', page)

    def test_merge_keeps_availability_when_a_team_sheet_replaces_a_week(self):
        history = [{'date': '2026-11-28', 'team': '1st XV', 'starters': [{'n': 1, 'id': 'a'}], 'bench': [], 'available': ['a', 'b'], 'unavailable': ['c'], 'noReply': []}]
        sheet = [{'date': '2026-11-28', 'team': '1st XV', 'starters': [{'n': 1, 'id': 'b'}], 'bench': [], 'available': [], 'unavailable': [], 'noReply': []},
                 {'date': '2026-10-01', 'team': '2nd XV', 'starters': [], 'bench': [], 'available': [], 'unavailable': [], 'noReply': []}]
        merged = cli.merge_history(history, sheet)
        self.assertEqual([h['date'] for h in merged], ['2026-10-01', '2026-11-28'])
        self.assertEqual(merged[1]['starters'], [{'n': 1, 'id': 'b'}])
        self.assertEqual((merged[1]['available'], merged[1]['unavailable']), (['a', 'b'], ['c']))


class CheckTests(CliTestCase):
    def test_app_sheet_passes(self):
        week = self.path('week')
        run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--out', week, *FIXTURES)
        code, stdout, _ = run_cli('check', '--squad', SQUAD, '--sheet', os.path.join(week, 'team-sheets.csv'), '--replies', CHAT, '--replies', FORM)
        self.assertEqual(code, 0)
        self.assertIn('1st XV: 23 named (15 starting, 8 replacements), 6 front-row trained', stdout)
        self.assertIn('GREEN   Good to go', stdout)
        self.assertIn('No red cards', stdout)

    def test_hand_picked_sheet_with_problems(self):
        names = ['Josh Ellery', 'Rhys Pengelly', 'Kofi Mensah', 'James Okafor', 'Will Ashworth', 'Seb Lowther', 'Harvey Linden', 'Matt Okonjo',
                 'Charlie Vosper', 'Henry Ashcombe', 'Sam Okoro', 'Jonny Akande', 'Max Delaney', 'Archie Lindqvist', 'Toby Marsh',
                 'Tom Hadley', 'Callum Strachan', 'Sione Vake', 'Finn Galloway', 'Bob Nobody']
        text = 'No,Player\r\n' + ''.join('%d,%s\r\n' % (i + 1, n) for i, n in enumerate(names)) + '3,Dan Whitcombe\r\nx,Kieran Doherty\r\n'
        sheet = self.write('hand.csv', text)
        code, stdout, _ = run_cli('check', '--squad', SQUAD, '--sheet', sheet, '--replies', CHAT)
        self.assertEqual(code, cli.EXIT_CHECK_RED)
        for title in ('No contested scrums', 'Front-row replacements', 'Picked but not available', 'Out of position'):
            self.assertIn(title, stdout)
        self.assertIn('"Bob Nobody" is not in the squad list', stdout)
        self.assertIn('already taken', stdout)
        self.assertIn('is not a shirt number', stdout)
        code, stdout, _ = run_cli('check', '--squad', SQUAD, '--sheet', sheet)
        self.assertEqual(code, cli.EXIT_CHECK_RED)
        self.assertIn('Injured player picked: Harvey Linden', stdout)
        self.assertIn('everyone not on the injury list is taken as available', stdout)

    def test_short_sheet_and_untrained_front_row(self):
        sheet = self.write('short.csv', 'Team,Number,Player\r\n2nd XV,1,Euan McAllister\r\n2nd XV,2,Matt Okonjo\r\n2nd XV,16,Ollie Brennan\r\n')
        code, stdout, _ = run_cli('check', '--squad', SQUAD, '--sheet', sheet)
        self.assertEqual(code, cli.EXIT_CHECK_RED)
        self.assertIn('2nd XV: 3 named', stdout)
        self.assertIn('Short of starters', stdout)
        self.assertIn('No contested scrums', stdout)


class MergeAndChaseTests(CliTestCase):
    def test_merge_writes_one_availability_csv(self):
        out = self.path('availability.csv')
        code, stdout, _ = run_cli('merge', '--squad', SQUAD, CHAT, FORM, sample_path('messy', 'team-app-attendance.csv'), sample_path('messy', 'pasted-list.txt'), '--out', out)
        self.assertEqual(code, 0)
        rows = read_csv(out)
        self.assertEqual(rows[0], ['Player', 'Reply', 'Source', 'When', 'Message', 'Conditions', 'Matched by'])
        by_name = {r[0]: r for r in rows[1:]}
        self.assertEqual(by_name['George Tranter'][1:4], ['In', 'WhatsApp chat (whatsapp-chat.txt)', '2026-11-30 22:09'])
        self.assertEqual((by_name['George Tranter'][5], by_name['George Tranter'][6]), ('only the 2nds', 'phone number'))
        self.assertEqual(by_name['Gus Hollins'][5], 'bench only')
        self.assertEqual(by_name['Harvey Linden'][1], 'Out')
        self.assertEqual(by_name['Unknown Person'][6], 'Not matched: no player of that name')
        self.assertIn('Conflicts between sources', stdout)
        self.assertIn('Max Delaney', stdout)
        self.assertIn('Names that could not be matched', stdout)

    def test_merge_to_standard_output(self):
        code, stdout, stderr = run_cli('merge', '--squad', SQUAD, CHAT)
        self.assertEqual(code, 0)
        self.assertTrue(stdout.startswith('Player,Reply,Source,When,Message,Conditions,Matched by\r\n'))
        self.assertIn('Conflicts between sources', stderr)

    def test_chase(self):
        code, stdout, _ = run_cli('chase', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--date', '2026-12-05', '--deadline', 'Thursday 9pm')
        self.assertEqual(code, 0)
        self.assertEqual(stdout, 'Availability for Sat 5 Dec: please reply in or out by Thursday 9pm.\nStill need to hear from: @Jack, @Connor\nCan you confirm: @Lewis\n')


class SpreadsheetAndZipTests(CliTestCase):
    def test_pick_from_workbooks_and_a_zipped_chat(self):
        code, stdout, stderr = run_cli('pick', '--squad', sample_path('squad-register.xlsx'), '--replies', sample_path('messy', 'whatsapp-iphone-export.zip'),
                                       '--replies', sample_path('messy', 'forms-export.xlsx'), '--date', '2026-12-05')
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Squad: 60 players', stdout)
        self.assertIn('Read the sheet "Registrations" of squad-register.xlsx.', stdout)
        self.assertIn('Read _chat.txt from whatsapp-iphone-export.zip.', stdout)
        self.assertIn('WhatsApp chat (whatsapp-iphone-export.zip)  58 replies', stdout)
        self.assertIn('forms-export.xlsx', stdout)

    def test_folder_of_replies(self):
        folder = os.path.join(self.tmp, 'replies')
        os.makedirs(folder)
        for name in ('whatsapp-iphone-export.zip', 'forms-export.xlsx', 'team-app-attendance.csv'):
            with open(sample_path('messy', name), 'rb') as src, open(os.path.join(folder, name), 'wb') as dst:
                dst.write(src.read())
        with open(os.path.join(folder, 'photo.jpg'), 'wb') as f:
            f.write(b'not read')
        code, stdout, _ = run_cli('chase', '--squad', SQUAD, '--replies', folder)
        self.assertEqual(code, 0)
        self.assertTrue(stdout.startswith('Availability: please reply in or out.'))
        code, stdout, _ = run_cli('merge', '--squad', SQUAD, folder, '--out', self.path('a.csv'))
        self.assertIn('Read 72 replies from 3 files', stdout)

    def test_unreadable_formats(self):
        cases = []
        for ext in ('xls', 'numbers', 'ods', 'pdf'):
            cases.append((self.write('squad.' + ext, b'binary', 'wb'), 'this tool reads .xlsx, .csv, .txt, .json and .zip files'))
        import zipfile
        empty_zip = self.path('photos.zip')
        with zipfile.ZipFile(empty_zip, 'w') as z:
            z.writestr('IMG-0001.jpg', 'x')
        cases.append((empty_zip, 'has no chat (.txt) or spreadsheet inside'))
        cases.append((self.write('broken.zip', b'PK\x03\x04 not really', 'wb'), 'does not look like a .zip file'))
        no_sheets = self.path('empty.xlsx')
        with zipfile.ZipFile(no_sheets, 'w') as z:
            z.writestr('xl/workbook.xml', '<workbook><sheets/></workbook>')
        cases.append((no_sheets, 'The workbook has no sheets with data'))
        for path, message in cases:
            with self.subTest(file=os.path.basename(path)):
                code, _, stderr = run_cli('chase', '--squad', SQUAD, '--replies', path)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)

    def test_team_sheet_and_season_record_as_xlsx(self):
        week = self.path('week')
        run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--out', week, *FIXTURES)
        sheet = make_xlsx(self.path('sheet.xlsx'), [['Team selection', '', ''], ['Team', 'No.', 'Player']] + [r[1:2] + r[4:5] + r[6:7] for r in read_csv(os.path.join(week, 'team-sheets.csv'))[1:]])
        code, stdout, _ = run_cli('check', '--squad', SQUAD, '--sheet', sheet, '--replies', CHAT, '--replies', FORM)
        self.assertEqual(code, 0)
        self.assertIn('1st XV: 23 named (15 starting, 8 replacements), 6 front-row trained', stdout)
        record = make_xlsx(self.path('season.xlsx'), read_csv(SEASON))
        code, stdout, _ = run_cli('season', '--squad', SQUAD, record)
        self.assertEqual(code, 0)
        self.assertIn('Season record: 7 weekends', stdout)


class SquadCommandTests(CliTestCase):
    def test_starter_list_from_replies(self):
        out = self.path('starter.csv')
        code, stdout, stderr = run_cli('squad', '--from-replies', CHAT, '--out', out)
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Started a squad list with', stdout)
        self.assertIn('+44 7700 900779', stdout)
        self.assertIn('"In for 2nds"', stdout)
        rows = read_csv(out)
        self.assertEqual(rows[0][:3], ['Name', 'Positions', 'Front row trained'])
        names = [r[0] for r in rows[1:]]
        self.assertIn('Whitty', names)
        self.assertNotIn('+44 7700 900779', names)
        self.assertEqual(len(M.read_squad(read_file(out))['players']), len(names))

    def test_extending_a_squad(self):
        out = self.path('squad-new.csv')
        code, stdout, _ = run_cli('squad', '--squad', SQUAD, '--from-replies', sample_path('messy', 'team-app-attendance.csv'), sample_path('messy', 'pasted-list.txt'), '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('Kept the 60 players in squad.csv and added 1 name from the replies.', stdout)
        self.assertIn('Added: Unknown Person.', stdout)
        self.assertIn('Names that could be more than one player (not added)', stdout)
        self.assertIn('Tom Hadley, Tom Seddon', stdout)
        players = M.read_squad(read_file(out))['players']
        self.assertEqual(len(players), 61)
        self.assertEqual(players[0]['positions'], [{'n': 1, 'rank': 0}, {'n': 3, 'rank': 1}])
        self.assertTrue(players[0]['fr'])

    def test_squad_list_to_standard_output(self):
        code, stdout, stderr = run_cli('squad', '--from-replies', sample_path('messy', 'whatsapp-iphone-export.zip'))
        self.assertEqual(code, 0)
        self.assertTrue(stdout.startswith('Name,Positions,Front row trained,Rating'))
        self.assertIn('Started a squad list', stderr)

    def test_proofreading(self):
        code, stdout, _ = run_cli('squad', '--squad', sample_path('squad-register.xlsx'), '--check')
        self.assertEqual(code, 0)
        self.assertIn('Read 60 players from squad-register.xlsx', stdout)
        self.assertIn('Header row 2', stdout)
        self.assertIn('How each row was read', stdout)
        self.assertRegex(stdout, r'Tom Hadley +LH > TH +trained')
        self.assertIn('Front-row trained: 13', stdout)
        self.assertIn('Jake Summers has no position', stdout)
        code, stdout, _ = run_cli('squad', '--squad', sample_path('messy', 'squad-export-semicolons.csv'), '--check')
        self.assertEqual(code, 0)
        self.assertIn('Worth checking', stdout)

    def test_squad_errors(self):
        for argv, message in ((['squad'], '--from-replies'), (['squad', '--check'], '--check needs the squad list'),
                              (['squad', '--squad', SQUAD, '--check', '--from-replies', CHAT], 'not both')):
            with self.subTest(argv=argv):
                code, _, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)


class ChangeCommandTests(CliTestCase):
    def sent_sheet(self):
        week = self.path('week')
        code = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--out', week, *FIXTURES)[0]
        self.assertEqual(code, 0)
        return os.path.join(week, 'team-sheets.csv')

    def test_drop_out_after_the_team_went_out(self):
        out = self.path('changed')
        code, stdout, stderr = run_cli('change', '--squad', SQUAD, '--sent', self.sent_sheet(), '--replies', CHAT, '--replies', FORM,
                                       '--out-of', 'Tom Hadley:ill', '--out', out)
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Sent: 1st XV (23 named), 2nd XV (18 named)', stdout)
        self.assertIn('Dropped out since: Tom Hadley (ill).', stdout)
        self.assertIn('Out: Tom Hadley (ill)', stdout)
        self.assertIn('1. Callum Strachan, loosehead prop (up from the bench)', stdout)
        self.assertIn('1st XV checks', stdout)
        self.assertEqual(sorted(os.listdir(out)), ['change-message.txt', 'matchday.ics', 'team-sheets.csv', 'team-sheets.html'])
        message = read_file(os.path.join(out, 'change-message.txt'))
        self.assertTrue(message.startswith('*Change to the 1st XV away at Haddon Moor*\nOut: Tom Hadley (ill)\n'))
        rows = read_csv(os.path.join(out, 'team-sheets.csv'))
        self.assertEqual(rows[1][4:7], ['1', 'Loosehead prop', 'Callum Strachan'])

    def test_no_changes(self):
        out = self.path('same')
        code, stdout, _ = run_cli('change', '--squad', SQUAD, '--sent', self.sent_sheet(), '--replies', CHAT, '--replies', FORM, '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('No changes: everyone sent is still available, so the teams stand.', stdout)
        self.assertEqual(read_file(os.path.join(out, 'change-message.txt')), 'No changes to the teams sent.\n')

    def test_sent_sheet_as_xlsx_and_project(self):
        sheet = make_xlsx(self.path('sent.xlsx'), read_csv(self.sent_sheet()))
        code, stdout, _ = run_cli('change', '--squad', SQUAD, '--sent', sheet, '--replies', CHAT, '--replies', FORM, '--out-of', 'Callum Strachan')
        self.assertEqual(code, 0)
        self.assertIn('Out: Callum Strachan (unavailable)', stdout)
        state = support.sample_state()
        state['sent'] = M.snapshot(support.sample_run()['selection'])
        project = self.write('week.json', json.dumps(M.make_project(state)))
        code, stdout, _ = run_cli('change', '--sent', project, '--out-of', 'Sam Okoro:hamstring', '--out-of', 'Tom Hadley')
        self.assertEqual(code, 0)
        self.assertIn('Out: Sam Okoro (hamstring)', stdout)
        self.assertIn('11. Ibrahim Sesay, left wing (from the 2nd XV)', stdout)

    def test_red_card_exit_code(self):
        front_row = ['Tom Hadley', 'Kofi Mensah', 'Rhys Pengelly', 'Callum Strachan', 'Sione Vake', 'Ollie Brennan', 'Dan Whitcombe', 'Marcus Ilori', 'George Tranter']
        args = ['change', '--squad', SQUAD, '--sent', self.sent_sheet(), '--replies', CHAT]
        for name in front_row:
            args += ['--out-of', name]
        code, stdout, _ = run_cli(*args)
        self.assertEqual(code, cli.EXIT_PICK_RED)
        self.assertIn('RED ', stdout)
        self.assertEqual(run_cli(*args, '--no-fail')[0], 0)

    def test_change_errors(self):
        sent = self.sent_sheet()
        bad_sheet = self.write('bad.csv', 'Team,Number,Player\r\n1st XV,1,Bob Nobody\r\n')
        no_sent = self.write('plain.json', json.dumps(M.make_project(support.sample_state())))
        cases = [(['change', '--squad', SQUAD, '--sent', sent, '--replies', CHAT, '--out-of', 'Bob Nobody'], 'is not a player in the squad list'),
                 (['change', '--squad', SQUAD, '--sent', sent, '--replies', CHAT, '--out-of', 'Tom'], 'Tom Hadley, Tom Seddon'),
                 (['change', '--squad', SQUAD, '--sent', bad_sheet, '--replies', CHAT], 'not in the squad list'),
                 (['change', '--squad', SQUAD, '--sent', SQUAD, '--replies', CHAT], 'needs Number and Player columns'),
                 (['change', '--squad', SQUAD, '--sent', sent], '--replies'),
                 (['change', '--sent', no_sent], 'no teams marked as sent'),
                 (['change', '--squad', SQUAD, '--replies', CHAT], 'the following arguments are required: --sent')]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, _, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)


AHEAD_FORM = sample_path('availability-ahead.csv')
FIXTURE_LIST = sample_path('fixtures.csv')


class AheadCommandTests(CliTestCase):
    def test_weeks_ahead_writes_every_file(self):
        out = self.path('ahead')
        code, stdout, stderr = run_cli('ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--fixtures', FIXTURE_LIST, '--history', SEASON,
                                       '--year', '2026', '--club', 'Corvid Park RFC', '--out', out)
        self.assertEqual((code, stderr), (cli.EXIT_PICK_RED, ''))
        self.assertIn('Form: 57 answers about 4 dates; 57 matched to the squad', stdout)
        self.assertIn('Date        In  Maybe  Out  No reply  Expected  Needed  Front row  FR needed  Verdict', stdout)
        self.assertIn('Sat 12 Dec  47      4    6         3        49      43         10         11  TIGHT', stdout)
        self.assertIn('Sat 19 Dec  43      4   10         3        45      43          4         11  SHORT', stdout)
        self.assertIn('1st XV away at Kingsferry; 2nd XV v Elmswold 2nds (home)', stdout)
        self.assertIn('2nd XV: no trained front row, short of starters', stdout)
        self.assertIn('Short: Sat 19 Dec cannot be named legally yet. (exit code 2; add --no-fail to ignore)', stdout)
        self.assertEqual(sorted(os.listdir(out)), ['shout-outs.txt', 'weeks-ahead.csv', 'weeks-ahead.html'])
        rows = read_csv(os.path.join(out, 'weeks-ahead.csv'))
        self.assertEqual(rows[0], ['Player', 'Front row', 'Usual team', 'Sat 12 Dec 2026', 'Sat 19 Dec 2026', 'Sat 9 Jan 2027', 'Sat 16 Jan 2027', 'Note'])
        self.assertEqual(len(rows), 61)  # one row per player
        by_name = {r[0]: r for r in rows[1:]}
        self.assertEqual(by_name['Kofi Mensah'][3:], ['In', 'Out', 'In', 'In', 'Away for Christmas from the 18th'])
        # On the injury list with no return date, but his own "yes" for January counts.
        self.assertEqual(by_name['Harvey Linden'][3:7], ['Out', 'Out', 'In', 'In'])
        self.assertEqual(by_name['Jack Moorcroft'][3:7], ['No reply'] * 4)
        self.assertEqual([r[1] for r in rows[1:14]], ['Yes'] * 13)  # front-row players first
        shouts = read_file(os.path.join(out, 'shout-outs.txt'))
        self.assertEqual(shouts.count('Can anyone else make it?'), 2)
        self.assertTrue(shouts.startswith('*Sat 12 Dec: 1st XV v Brayfield (home), 2nd XV away at Brayfield 2nds*\n'
                                          'We need 1 more front-row player to name every team in full.'))
        page = read_file(os.path.join(out, 'weeks-ahead.html'))
        self.assertIn('<title>Corvid Park RFC weeks ahead</title>', page)
        self.assertEqual(page.count('<article class="week '), 4)
        self.assertIn('Sat 19 Dec is short', page)
        self.assertIn('prefers-color-scheme:dark', page)

    def test_no_fail_fixtures_optional_and_settings(self):
        code, stdout, _ = run_cli('ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--year', '2026', '--no-fail')
        self.assertEqual(code, 0)
        self.assertIn('half of those who have not replied are expected to be available', stdout)
        self.assertNotIn('Kingsferry', stdout)
        self.assertIn('Short: Sat 19 Dec cannot be named legally yet.\n', stdout)
        code, stdout, _ = run_cli('ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--year', '2026', '--teams', '1st XV:8')
        self.assertEqual(code, 0)
        self.assertIn('Teams: 1st XV (8 replacements)', stdout)
        self.assertIn('1st XV: 18 named of 23', stdout)
        self.assertIn('Every team can be named, though Sat 19 Dec needs a smaller bench.', stdout)
        self.assertIn('*Sat 19 Dec*\n  We need 2 more front-row players', stdout)
        code, stdout, _ = run_cli('ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--year', '2026', '--format', 'sevens', '--teams', '7s:5')
        self.assertEqual(code, 0)
        self.assertIn('Date        In  Maybe  Out  No reply  Expected  Needed  Front row  Verdict', stdout)
        self.assertIn('Every team can be named in full on every date.', stdout)
        self.assertNotIn('Shout-outs', stdout)
        # Short of a goalkeeper rather than of players: the shout-out says what is short.
        code, stdout, _ = run_cli('ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--year', '2026', '--format', 'football11', '--teams', 'Firsts:5')
        self.assertEqual(code, cli.EXIT_PICK_RED)
        self.assertNotIn('Front row', stdout)
        self.assertIn('Firsts: no specialist goalkeeper', stdout)
        self.assertIn('*Sat 12 Dec*\n  We are short (Firsts: no specialist goalkeeper). Can anyone help?', stdout)

    def test_every_week_in_full_and_an_xlsx_form(self):
        rows = read_csv(AHEAD_FORM)
        form = make_xlsx(self.path('form.xlsx'), [rows[0][:3]] + [r[:3] for r in rows[1:]] + [['', 'Mystery Player', 'Yes'], ['', 'Tom', 'Maybe']])
        out = self.path('ahead')
        code, stdout, stderr = run_cli('ahead', '--squad', SQUAD, '--form', form, '--teams', '1st XV:8', '--year', '2026', '--out', out)
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('about 1 date;', stdout)
        self.assertIn('Names in the form not matched to the squad list (2)', stdout)
        self.assertIn('- Tom (could be Tom Hadley and Tom Seddon)', stdout)
        self.assertEqual(read_file(os.path.join(out, 'shout-outs.txt')), 'No shout-outs needed: every team can be named in full on every date.\n')

    def test_year_from_the_option(self):
        form = self.write('form.csv', 'Name,Sat 19 Dec,Sat 2 Jan\r\nTom Hadley,Yes,dunno\r\n')
        out = self.path('ahead')
        code, stdout, _ = run_cli('ahead', '--squad', SQUAD, '--form', form, '--year', '2026', '--no-fail', '--out', out)
        self.assertEqual(code, 0)
        self.assertEqual(read_csv(os.path.join(out, 'weeks-ahead.csv'))[0][3:5], ['Sat 19 Dec 2026', 'Sat 2 Jan 2027'])
        self.assertIn('Could not tell what "dunno" means for Tom Hadley on Sat 2 Jan.', stdout)
        self.assertIn('1 answer could not be read; see the form notes.', stdout)

    def test_dates_nearest_to_today(self):
        form = self.write('form.csv', 'Name,Sat 19 Dec,Sat 2 Jan\r\nTom Hadley,Yes,Yes\r\n')
        out = self.path('ahead')
        code, _, _ = run_cli('ahead', '--squad', SQUAD, '--form', form, '--today', '2027-01-01', '--no-fail', '--out', out)
        self.assertEqual(code, 0)
        self.assertEqual(read_csv(os.path.join(out, 'weeks-ahead.csv'))[0][3:5], ['Sat 19 Dec 2026', 'Sat 2 Jan 2027'])
        code, _, stderr = run_cli('ahead', '--squad', SQUAD, '--form', form, '--today', 'soon')
        self.assertEqual(code, cli.EXIT_INPUT)
        self.assertIn('Could not read the date "soon" for --today', stderr)

    def test_ahead_errors(self):
        no_dates = self.write('replies.csv', 'Name,Response\r\nTom Hadley,Yes\r\n')
        no_names = self.write('emails.csv', 'Email,[12 Dec]\r\nx@example.com,Yes\r\n')
        bad_fixtures = self.write('fixtures.csv', 'Venue,KO\r\nCorvid Park,14:30\r\n')
        cases = [(['ahead', '--squad', SQUAD, '--form', no_dates], 'No column in this file names a date'),
                 (['ahead', '--squad', SQUAD, '--form', no_names], 'Could not find a name column in this file.'),
                 (['ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--fixtures', bad_fixtures], 'needs a Date column and an Opponent (or Team) column'),
                 (['ahead', '--squad', SQUAD, '--form', self.path('missing.csv')], 'Cannot find the availability form file'),
                 (['ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--year', '26'], '--year must be a year such as 2026'),
                 (['ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--teams', '1st XV:9'], 'allows at most 8 replacements'),
                 (['ahead', '--squad', SQUAD], 'the following arguments are required: --form')]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, _, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)


class FixturesCommandTests(CliTestCase):
    def test_season_calendar(self):
        ics = self.path('cal', 'season.ics')
        code, stdout, stderr = run_cli('fixtures', '--fixtures', FIXTURE_LIST, '--club', 'Corvid Park', '--out', ics)
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Fixture list: 12 fixtures, Sat 17 Oct 2026 to Sat 16 Jan 2027', stdout)
        self.assertIn('Sat 5 Dec 2026   1st XV away at Haddon Moor           14:30  12:30  League       Haddon Moor RFC, Moor Lane', stdout)
        self.assertIn('Wrote 12 matches to', stdout)
        text = read_raw(ics)
        self.assertEqual(text.count('BEGIN:VEVENT'), 12)
        self.assertIn('SUMMARY:Corvid Park 1st XV v Ashby Quay (home)\r\n', text)
        self.assertIn('DTSTART;TZID=Europe/London:20261017T131500\r\n', text)  # 75 minutes before a home kick-off
        self.assertIn('DTSTART;TZID=Europe/London:20261017T120000\r\n', text)  # 120 before an away one
        self.assertIn('TRIGGER:-PT1440M\r\n', text)
        fl = M.read_fixture_list(read_file(FIXTURE_LIST))['fixtures']
        expected = M.make_ics(M.season_events(fl, {'club': 'Corvid Park', 'meetHome': 75, 'meetAway': 120, 'alarm': 1440}), 'STAMP')
        self.assertEqual([l for l in text.split('\r\n') if not l.startswith('DTSTAMP')], [l for l in expected.split('\r\n') if not l.startswith('DTSTAMP')])

    def test_one_team_and_margins(self):
        ics = self.path('seconds.ics')
        code, stdout, _ = run_cli('fixtures', '--fixtures', FIXTURE_LIST, '--team', '2nd xv', '--meet-home', '60', '--meet-away', '90', '--alarm', '0', '--out', ics)
        self.assertEqual(code, 0)
        self.assertIn('6 fixtures, Sat 17 Oct 2026 to Sat 16 Jan 2027 (2nd XV)', stdout)
        text = read_raw(ics)
        self.assertEqual(text.count('BEGIN:VEVENT'), 6)
        self.assertNotIn('VALARM', text)
        self.assertIn('DTSTART;TZID=Europe/London:20261017T123000\r\n', text)  # away, 90 minutes before 14:00
        self.assertIn('DTSTART;TZID=Europe/London:20261205T130000\r\n', text)  # home, 60 minutes before 14:00
        code, stdout, _ = run_cli('fixtures', '--fixtures', FIXTURE_LIST)
        self.assertEqual(code, 0)
        self.assertIn('Add --out season.ics to write the season calendar.', stdout)

    def test_meet_times_bad_rows_and_xlsx(self):
        book = make_xlsx(self.path('fixtures.xlsx'), [['Match date', 'Opposition', 'Home or away', 'Kick off', 'Meet time'],
                                                      ['12/12/2026', 'Brayfield', 'Home', '2.15pm', '12:30'], ['soon', 'Kingsferry', 'A', '', '']])
        ics = self.path('season.ics')
        code, stdout, _ = run_cli('fixtures', '--fixtures', book, '--out', ics)
        self.assertEqual(code, 0)
        self.assertIn('Match v Brayfield (home)', stdout)
        self.assertIn('Row 3: could not read the date "soon".', stdout)
        self.assertIn('DTSTART;TZID=Europe/London:20261212T123000\r\n', read_raw(ics))  # the meet time in the list

    def test_dates_without_a_year(self):
        listing = self.write('list.csv', 'Date,Team,Opponent,KO\r\nSat 19 Dec,1st XV,Kingsferry,14:00\r\nSat 9 Jan,1st XV,Northcote Park,14:15\r\n')
        code, stdout, _ = run_cli('fixtures', '--fixtures', listing, '--today', '2026-11-30')
        self.assertEqual(code, 0)
        self.assertIn('2 fixtures, Sat 19 Dec 2026 to Sat 9 Jan 2027', stdout)

    def test_fixtures_errors(self):
        no_dates = self.write('list.csv', 'Opponent,KO\r\nBrayfield,14:00\r\n')
        cases = [(['fixtures', '--fixtures', FIXTURE_LIST, '--team', '3rd XV'], 'No fixtures for "3rd XV" in'),
                 (['fixtures', '--fixtures', FIXTURE_LIST, '--team', '3rd XV'], '(teams in the list: 1st XV, 2nd XV)'),
                 (['fixtures', '--fixtures', no_dates], 'needs a Date column'),
                 (['fixtures', '--fixtures', FIXTURE_LIST, '--meet-home', '-5'], '--meet-home must be 0 or more minutes'),
                 (['fixtures', '--fixtures', self.path('nope.csv')], 'Cannot find the fixture list file'),
                 (['fixtures'], 'the following arguments are required: --fixtures')]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, _, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)


REGISTER = sample_path('training-register.csv')


def four_weeks_register():
    """Eight sessions (Tuesdays and Thursdays) up to Thu 3 Dec 2026, with someone who has stopped coming."""
    dates = ['Tue 10 Nov', 'Thu 12 Nov', 'Tue 17 Nov', 'Thu 19 Nov', 'Tue 24 Nov', 'Thu 26 Nov', 'Tue 1 Dec', 'Thu 3 Dec']
    return [['Name'] + dates, ['Tom Hadley', 'Y', 'Y', 'Y', 'Y', 'Y', 'Y', 'Y', 'Y'], ['Kofi Mensah', 'Y', '', '', '', 'Y', '', '', ''],
            ['Rhys Pengelly', '', 'Y', '', '', '', '', '', 'Y'], ['Sam Okoro', 'Y', '', '', 'Y', '', '', '', ''],
            ['Stranger Danger', 'Y', '', '', '', '', '', '', ''], ['Seb Lowther', 'Y', 'Y', 'Y', 'Y', 'maybe', '', '', '']]


class TrainingTests(CliTestCase):
    def test_sample_register(self):
        out = self.path('reports', 'training.csv')
        code, stdout, stderr = run_cli('training', '--squad', SQUAD, '--register', REGISTER, '--date', '2026-12-05', '--out', out)
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Register: 6 sessions, Tue 17 Nov 2026 to Thu 3 Dec 2026 (one column per session)', stdout)
        self.assertIn('Week before Sat 5 Dec 2026: 2 sessions (Tue 1 Dec and Thu 3 Dec); last four weeks: 6 sessions.', stdout)
        self.assertIn('Tom Hadley        1st XV      2 of 2     4 of 6        Thu 3 Dec', stdout)
        self.assertIn('Seb Lowther       1st XV      0 of 2     3 of 6        Tue 24 Nov', stdout)
        self.assertIn('the register has no sessions four weeks back', stdout)
        rows = read_csv(out)
        self.assertEqual(rows[0][:7], ['Player', 'Usual team', 'Trained this week', 'Sessions this week', 'Trained in the last 4 weeks',
                                       'Sessions in the last 4 weeks', 'Last trained'])
        self.assertEqual(rows[1], ['Tom Hadley', '1st XV', '2', '2', '4', '6', '2026-12-03', '2', '1', '1', '0', ''])
        self.assertEqual(len(rows), 61)

    def test_stopped_coming_and_names_not_in_the_squad(self):
        register = self.write('register.csv', M.to_csv(four_weeks_register()))
        out = self.path('training.csv')
        code, stdout, _ = run_cli('training', '--squad', SQUAD, '--register', register, '--date', '2026-12-05', '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('- Sam Okoro (1st XV), last trained Thu 19 Nov', stdout)
        self.assertIn('- Seb Lowther (1st XV), last trained Thu 19 Nov', stdout)
        self.assertNotIn('- Kofi Mensah', stdout)  # missed the third week back
        self.assertNotIn('- Rhys Pengelly', stdout)  # trained this week
        self.assertIn('Names in the register not in the squad list (1)', stdout)
        self.assertIn('- Stranger Danger', stdout)
        self.assertIn('Could not read "maybe" for Seb Lowther on Tue 24 Nov; counted as not there.', stdout)
        flags = {r[0]: r[-1] for r in read_csv(out)[1:]}
        self.assertEqual(sorted(k for k, v in flags.items() if v), ['Sam Okoro', 'Seb Lowther'])

    def test_long_register_as_xlsx(self):
        rows = [['Date', 'Name', 'Present'], ['01/12/2026', 'Tom Hadley', 'Y'], ['03/12/2026', 'Tom Hadley', ''], ['03/12/2026', 'Kofi Mensah', 'no'],
                ['soon', 'Rhys Pengelly', 'Y']]
        code, stdout, _ = run_cli('training', '--squad', SQUAD, '--register', make_xlsx(self.path('register.xlsx'), rows))
        self.assertEqual(code, 0)
        self.assertIn('Register: 2 sessions, Tue 1 Dec 2026 to Thu 3 Dec 2026 (one row per player per session)', stdout)
        self.assertIn('Week before Fri 4 Dec 2026', stdout)
        self.assertIn('Row 5: needs a name and a readable date.', stdout)

    def test_pick_with_training(self):
        base = ['pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, *FIXTURES, '--training', REGISTER]
        code, stdout, _ = run_cli(*base, '--training-policy', 'require')
        self.assertEqual(code, 0)
        self.assertIn('Training: 6 sessions in the register, 2 in the week before the match (Tue 1 Dec, Thu 3 Dec).\n  Training counts: required', stdout)
        self.assertIn('Tom Hadley          Loosehead prop                trained 2 of 2', stdout)
        self.assertIn('no training this week', stdout)
        self.assertIn('YELLOW  Picked without training: Seb Lowther, Sam Okoro and Alfie Reddan have not trained this week', stdout.replace('\n            ', ' '))
        code, stdout, _ = run_cli(*base)
        self.assertEqual(code, 0)
        self.assertIn('shown only; add --training-policy prefer or require to count it', stdout.replace('\n  ', ' '))
        self.assertNotIn('Picked without training', stdout)
        code, stdout, _ = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, *FIXTURES)
        self.assertNotIn('Training:', stdout)
        self.assertNotIn('this week', stdout)

    def test_project_and_change_with_training(self):
        state = support.sample_state(training=True)
        state['settings']['training'] = 'prefer'
        project = self.write('week.json', json.dumps(M.make_project(state)))
        code, stdout, _ = run_cli('pick', '--project', project)
        self.assertEqual(code, 0)
        self.assertIn('preferred: +15 for training this week, -10 without', stdout.replace('\n  ', ' '))
        week = self.path('week')
        self.assertEqual(run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, '--out', week, *FIXTURES)[0], 0)
        code, stdout, _ = run_cli('change', '--squad', SQUAD, '--sent', os.path.join(week, 'team-sheets.csv'), '--replies', CHAT, '--replies', FORM,
                                  '--out-of', 'Tom Hadley', '--training', REGISTER, '--training-policy', 'prefer')
        self.assertEqual(code, 0)
        self.assertIn('Training: 6 sessions in the register', stdout)
        self.assertIn('Out: Tom Hadley', stdout)

    def test_training_errors(self):
        no_names = self.write('emails.csv', 'Email,Tue 1 Dec\r\nx@example.com,Y\r\n')
        no_dates = self.write('names.csv', 'Name,Team\r\nTom Hadley,1st XV\r\n')
        cases = [(['training', '--squad', SQUAD, '--register', no_names], 'A training register needs a Name column.'),
                 (['training', '--squad', SQUAD, '--register', no_dates], 'No column in the register names a date'),
                 (['training', '--squad', SQUAD, '--register', REGISTER, '--date', 'Friday'], 'Could not read the date "Friday" for --date'),
                 (['training', '--squad', SQUAD, '--register', self.path('nope.csv')], 'Cannot find the training register file'),
                 (['pick', '--squad', SQUAD, '--replies', CHAT, '--training', no_dates], 'No column in the register names a date'),
                 (['pick', '--squad', SQUAD, '--replies', CHAT, '--training-policy', 'require'], 'needs a training register: add --training FILE'),
                 (['training', '--squad', SQUAD], 'the following arguments are required: --register')]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, _, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr)


FIRST = ['Tom', 'Kofi', 'Rhys', 'Sam', 'Ed', 'Max', 'Joe', 'Ben', 'Dan', 'Will', 'Jack', 'Harry', 'Ollie', 'Alfie', 'Leo', 'Finn', 'Noah', 'Theo', 'Liam', 'Ryan']
LAST = ['Smith', 'Jones', 'Brown', 'Taylor', 'Wilson', 'Davies', 'Evans', 'Thomas', 'Roberts', 'Walker', 'Wright', 'Hughes', 'Green', 'Hall', 'Wood',
        'Clarke', 'Lewis', 'Jackson', 'Hill', 'Moore']
POSITIONS = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Flanker', 'No. 8', 'Scrum half', 'Fly half', 'Centre', 'Wing', 'Full back']


def big_names(n=2000):
    """n different names: twenty first names by twenty surnames, then double-barrelled ones."""
    return ['%s %s%s' % (FIRST[i % 20], LAST[(i // 20) % 20], '' if i < 400 else '-' + LAST[(i // 400) % 20]) for i in range(n)]


class AuditTests(unittest.TestCase):
    """Every command fed empty files, binary junk, a broken zip, an .xls and a CSV with only headers, and the large inputs."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = cls._tmp.name

        def put(name, data):
            path = os.path.join(tmp, name)
            with open(path, 'wb') as f:
                f.write(data if isinstance(data, bytes) else data.encode('utf-8'))
            return path
        junk = bytes((i * 151 + 7) % 256 for i in range(4000))
        cls.bad = {'empty': put('empty.csv', b''), 'binary junk': put('junk.csv', junk), 'broken zip': put('chat.zip', b'PK\x03\x04' + junk[:200]),
                   'old .xls': put('squad.xls', b'\xd0\xcf\x11\xe0' + junk[:500]), 'headers only': put('headers.csv', 'Name,Positions,Front row trained,Response,Date\r\n')}
        names = big_names()
        cls.names = names
        squad = [['Name', 'Positions', 'Front row trained', 'Rating', 'Usual team']]
        squad += [[n, POSITIONS[i % 11], 'Yes' if i % 11 < 3 else '', str(1 + i % 5), ['1st XV', '2nd XV', '3rd XV'][i % 3]] for i, n in enumerate(names)]
        cls.squad = put('squad2000.csv', M.to_csv(squad))
        words = ['in', 'out', 'maybe', "can't make it", 'in for 2nds', 'running late, in', 'yes please', 'injured sorry', 'only bench']
        chat = ['[01/12/2026, 07:00:00] Coach Bob: Availability for Saturday please, in or out?']
        chat += ['[%02d/12/2026, %02d:%02d:%02d] %s: %s' % (1 + i // 1200, 8 + (i // 100) % 12, i % 60, i % 60, names[(i * 7) % 2000], words[i % 9]) for i in range(5000)]
        cls.chat = put('chat5000.txt', '\n'.join(chat) + '\n')
        season = [['Date', 'Team', 'Number', 'Player', 'Status']]
        for w, d in enumerate(['2026-10-03', '2026-10-10', '2026-10-17', '2026-10-24', '2026-10-31', '2026-11-07']):
            for k in range(69):
                season.append([d, ['1st XV', '2nd XV', '3rd XV'][k // 23], str(1 + k % 23), names[(w * 97 + k * 13) % 2000], 'Started' if k % 23 < 15 else 'Replacement'])
        cls.season = put('season.csv', M.to_csv(season))
        form = [['Timestamp', 'Name', 'Can you play? [12 Dec]', 'Can you play? [19 Dec]', 'Can you play? [9 Jan]']]
        form += [['0%d/12/2026 10:%02d' % (1 + i % 5, i % 60), n, ['Yes', 'No', 'Maybe'][i % 3], ['Yes', 'Yes', 'No'][i % 3], 'Yes'] for i, n in enumerate(names)]
        cls.form = put('form.csv', M.to_csv(form))
        register = [['Name', 'Tue 24 Nov', 'Thu 26 Nov', 'Tue 1 Dec', 'Thu 3 Dec']] + [[n] + ['Y' if (i + k) % 3 else '' for k in range(4)] for i, n in enumerate(names)]
        cls.register = put('register.csv', M.to_csv(register))
        cls.week = os.path.join(tmp, 'week')
        assert run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--date', '2026-12-05', '--out', cls.week)[0] == 0
        cls.sheet = os.path.join(cls.week, 'team-sheets.csv')

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def slots(self):
        sheet = self.sheet
        return {
            'pick --squad': lambda f: ['pick', '--squad', f, '--replies', CHAT],
            'pick --replies': lambda f: ['pick', '--squad', SQUAD, '--replies', f],
            'pick --history': lambda f: ['pick', '--squad', SQUAD, '--replies', CHAT, '--history', f],
            'pick --project': lambda f: ['pick', '--project', f],
            'pick --training': lambda f: ['pick', '--squad', SQUAD, '--replies', CHAT, '--training', f],
            'change --sent': lambda f: ['change', '--squad', SQUAD, '--sent', f, '--replies', CHAT],
            'change --replies': lambda f: ['change', '--squad', SQUAD, '--sent', sheet, '--replies', f],
            'season input': lambda f: ['season', '--squad', SQUAD, f],
            'season --squad': lambda f: ['season', '--squad', f, SEASON],
            'check --sheet': lambda f: ['check', '--squad', SQUAD, '--sheet', f],
            'check --replies': lambda f: ['check', '--squad', SQUAD, '--sheet', sheet, '--replies', f],
            'merge': lambda f: ['merge', '--squad', SQUAD, f],
            'chase': lambda f: ['chase', '--squad', SQUAD, '--replies', f],
            'squad --from-replies': lambda f: ['squad', '--from-replies', f],
            'squad --check': lambda f: ['squad', '--squad', f, '--check'],
            'ahead --form': lambda f: ['ahead', '--squad', SQUAD, '--form', f],
            'ahead --fixtures': lambda f: ['ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--fixtures', f],
            'ahead --history': lambda f: ['ahead', '--squad', SQUAD, '--form', AHEAD_FORM, '--history', f],
            'fixtures': lambda f: ['fixtures', '--fixtures', f],
            'training --register': lambda f: ['training', '--squad', SQUAD, '--register', f],
            'training --squad': lambda f: ['training', '--squad', f, '--register', REGISTER],
        }

    def test_bad_files_in_every_command(self):
        for slot, make in self.slots().items():
            for what, path in self.bad.items():
                with self.subTest(command=slot, file=what):
                    started = time.time()
                    code, stdout, stderr = run_cli(*make(path))  # an uncaught exception would fail the test here
                    self.assertEqual(code, cli.EXIT_INPUT, stdout[-300:] + stderr)
                    self.assertTrue(stderr.startswith('Error: ') and len(stderr.strip().splitlines()) == 1, stderr)
                    self.assertNotIn('Traceback', stdout + stderr)
                    self.assertLess(time.time() - started, 10)

    def test_the_messages_say_what_is_wrong(self):
        expect = {'empty': 'is empty, so there is nothing to read', 'binary junk': 'is not a text file', 'broken zip': 'does not look like a .zip file',
                  'old .xls': 'Save the file as .xlsx or CSV'}
        for what, message in expect.items():
            with self.subTest(file=what):
                self.assertIn(message, run_cli('pick', '--squad', SQUAD, '--replies', self.bad[what])[2])
        headers = self.bad['headers only']
        self.assertIn('No replies could be read from', run_cli('pick', '--squad', SQUAD, '--replies', headers)[2])
        self.assertIn('No players found in', run_cli('pick', '--squad', headers, '--replies', CHAT)[2])
        self.assertIn('No season record could be read from', run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--history', headers)[2])

    def timed(self, *argv):
        started = time.time()
        code, stdout, stderr = run_cli(*argv)
        self.assertLess(time.time() - started, 20, argv)
        self.assertNotIn('Traceback', stdout + stderr)
        return code, stdout, stderr

    def test_large_squad_and_chat(self):
        code, stdout, _ = self.timed('pick', '--squad', self.squad, '--replies', self.chat, '--date', '2026-12-05', '--teams', '1st XV:8,2nd XV:8,3rd XV:5')
        self.assertEqual(code, 0)
        self.assertIn('Squad: 2000 players', stdout)
        self.assertIn('1111 in, 667 out, 222 maybe, 0 unclear, 0 no reply', stdout)
        self.assertEqual(stdout.count('23 named (15 starting, 8 replacements)'), 2)
        code, stdout, stderr = self.timed('merge', '--squad', self.squad, self.chat)
        self.assertEqual(code, 0)
        self.assertEqual(len(list(csv.reader(io.StringIO(stdout)))), 2001)
        self.assertIn('Read 5000 replies from 1 file: 1111 in, 667 out, 222 maybe', stderr)
        code, stdout, _ = self.timed('chase', '--squad', self.squad, '--replies', self.chat)
        self.assertEqual(code, 0)
        self.assertNotIn('Still need to hear from', stdout)
        code, stdout, stderr = self.timed('squad', '--from-replies', self.chat)
        self.assertEqual((code, len(list(csv.reader(io.StringIO(stdout)))) - 1), (0, 2000))
        self.assertIn('Started a squad list with 2000 names from the replies.', stderr)
        code, stdout, _ = self.timed('squad', '--squad', self.squad, '--check')
        self.assertEqual(code, 0)

    def test_large_squad_in_the_other_commands(self):
        code, stdout, _ = self.timed('season', '--squad', self.squad, self.season)
        self.assertEqual(code, 0)
        self.assertIn('Season record: 6 weekends', stdout)
        code, stdout, _ = self.timed('ahead', '--squad', self.squad, '--form', self.form, '--today', '2026-11-30', '--teams', '1st XV:8,2nd XV:8,3rd XV:5')
        self.assertEqual(code, 0)
        self.assertIn('Form: 2000 answers about 3 dates; 2000 matched to the squad', stdout)
        code, stdout, _ = self.timed('training', '--squad', self.squad, '--register', self.register, '--date', '2026-12-05')
        self.assertEqual(code, 0)
        self.assertIn('Register: 4 sessions', stdout)
        code, stdout, _ = self.timed('check', '--squad', self.squad, '--sheet', self.sheet)
        self.assertEqual(code, cli.EXIT_INPUT)  # the sample sheet's players are not in this squad


HARROWGATE = os.path.join(ROOT, 'tests', 'data', 'harrowgate')


def odd_headers_squad():
    """The sample squad with headers the tool does not recognise for positions, front row and team."""
    rows = M.parse_csv(read_file(SQUAD))
    head = rows[0]
    rename = {'Positions': 'Spot', 'Front row trained': 'Can prop', 'Usual team': 'Turns out for'}
    return M.to_csv([[rename.get(h, h) for h in head]] + rows[1:])


class ColumnsAndCsvTests(CliTestCase):
    def test_warning_and_columns_option(self):
        squad = self.write('odd.csv', odd_headers_squad())
        code, stdout, stderr = run_cli('squad', '--squad', squad, '--check')
        self.assertEqual(code, 0)
        warning = stderr.replace('\n  ', ' ')
        self.assertIn('Warning: no positions and no front-row trained players were found in', warning)
        self.assertIn('Columns not used: Spot, Can prop, Turns out for', warning)
        self.assertIn('--columns "positions=Plays,fr=Scrum trained?"', warning)
        code, stdout, stderr = run_cli('squad', '--squad', squad, '--check', '--columns', 'positions=spot, fr=CAN PROP ,team=Turns out for')
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('Spot (positions), Can prop (fr)', stdout.replace('\n  ', ' '))
        self.assertRegex(stdout, r'Tom Hadley +LH > TH +trained')
        out = self.path('week')
        code, stdout, stderr = run_cli('pick', '--squad', squad, '--columns', 'positions=Spot,fr=Can prop,team=Turns out for', '--replies', CHAT, '--replies', FORM,
                                       '--out', out, *FIXTURES)
        self.assertEqual((code, stderr), (0, ''))
        self.assertIn('23 named (15 starting, 8 replacements), 6 front-row trained', stdout)
        expected = run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--replies', FORM, *FIXTURES)[1]
        self.assertEqual(stdout.split('\nWrote ')[0].rstrip('\n'), expected.split('\nNo red cards')[0].rstrip('\n'))  # the same picks
        for argv in (['season', '--squad', squad, SEASON], ['chase', '--squad', squad, '--replies', CHAT], ['training', '--squad', squad, '--register', REGISTER],
                     ['ahead', '--squad', squad, '--form', AHEAD_FORM, '--no-fail']):
            with self.subTest(command=argv[0]):
                self.assertIn('Warning: no positions', run_cli(*argv)[2])
                self.assertEqual(run_cli(*argv, '--columns', 'positions=Spot,fr=Can prop')[2], '')

    def test_columns_errors(self):
        squad = self.write('odd.csv', odd_headers_squad())
        cases = [(['squad', '--squad', squad, '--check', '--columns', 'posn=Spot'], '"posn" in --columns is not a squad field. Use one of: name, first'),
                 (['squad', '--squad', squad, '--check', '--columns', 'positions=Where'], 'Could not find a column headed "Where"'),
                 (['squad', '--squad', squad, '--check', '--columns', 'positions'], 'needs a field and a header'),
                 (['pick', '--columns', 'positions=Spot', '--project', squad], '--columns goes with --squad'),
                 (['squad', '--squad', squad, '--check', '--columns', 'name=Spot,positions=Spot'], 'no column the tool reads as the player')]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, _, stderr = run_cli(*argv)
                self.assertEqual(code, cli.EXIT_INPUT)
                self.assertIn(message, stderr.replace('\n  ', ' '))

    def test_csv_files_carry_a_byte_order_mark(self):
        out = self.path('week')
        self.assertEqual(run_cli('pick', '--squad', SQUAD, '--replies', CHAT, '--out', out, *FIXTURES)[0], 0)
        with open(os.path.join(out, 'team-sheets.csv'), 'rb') as f:
            data = f.read()
        self.assertTrue(data.startswith(b'\xef\xbb\xbf') and not data.startswith(b'\xef\xbb\xbf\xef\xbb\xbf'))
        with open(os.path.join(out, '1st-xv-message.txt'), 'rb') as f:
            self.assertFalse(f.read().startswith(b'\xef\xbb\xbf'))
        merged = self.path('availability.csv')
        self.assertEqual(run_cli('merge', '--squad', SQUAD, CHAT, '--out', merged)[0], 0)
        with open(merged, 'rb') as f:
            self.assertTrue(f.read().startswith(b'\xef\xbb\xbfPlayer,'))
        code, stdout, _ = run_cli('merge', '--squad', SQUAD, CHAT)
        self.assertTrue(stdout.startswith('Player,'))
        # The tool reads its own files back, and squad lists with or without the mark.
        self.assertEqual(run_cli('change', '--squad', SQUAD, '--sent', os.path.join(out, 'team-sheets.csv'), '--replies', CHAT)[0], 0)
        accented = self.write('accents.csv', '\ufeffName,Positions,Front row trained\r\nSe\u00e1n \u00d3 Br\u00edain,Hooker,Yes\r\nTom Hadley,Prop,Yes\r\n')
        code, stdout, _ = run_cli('squad', '--squad', accented, '--check')
        self.assertIn('Se\u00e1n \u00d3 Br\u00edain', stdout)
        self.assertNotIn('\ufeff', stdout)
        written = self.path('squad-out.csv')
        self.assertEqual(run_cli('squad', '--from-replies', CHAT, '--squad', accented, '--out', written)[0], 0)
        self.assertEqual(read_csv(written)[1][0], 'Se\u00e1n \u00d3 Br\u00edain')

    @unittest.skipUnless(os.path.isdir(HARROWGATE), 'the outside audit files are not in tests/data')
    def test_outside_audit_squad_and_chat(self):
        squad = os.path.join(HARROWGATE, 'harrowgate-squad.csv')
        chat = os.path.join(HARROWGATE, 'WhatsApp Chat with Harrowgate Vale Seniors.txt')
        code, stdout, stderr = run_cli('pick', '--squad', squad, '--replies', chat, '--date', '2026-12-05', '--no-fail')
        self.assertEqual(stderr, '')
        self.assertIn('16 named (15 starting, 1 replacement)', stdout)  # Scott Dyer asked for the bench
        self.assertIn('15 named (15 starting, 0 replacements)', stdout)
        self.assertRegex(stdout, r'\n +\d+  Jordan Pike  ')
        self.assertRegex(stdout, r'\n +3  Lewis Carne +Tighthead prop')  # "can only do the 2nds"
        self.assertIn('Named 16 rather than 22 for the 1st XV, so the 2nd XV can start 15 first', stdout.replace('\n    ', ' '))


class ModuleEntryTests(unittest.TestCase):
    def test_python_dash_m(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        proc = subprocess.run([sys.executable, '-m', 'selection_night', 'chase', '--squad', SQUAD, '--replies', CHAT],
                              cwd=ROOT, env=env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.startswith('Availability: please reply in or out.'))
        proc = subprocess.run([sys.executable, '-m', 'selection_night', 'pick', '--squad', 'missing.csv', '--replies', CHAT],
                              cwd=ROOT, env=env, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(proc.returncode, cli.EXIT_INPUT)
        self.assertEqual(proc.stderr.strip(), 'Error: Cannot find the squad file "missing.csv".')


if __name__ == '__main__':
    unittest.main()
