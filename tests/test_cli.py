"""Tests of the command-line tool, run on the sample files in a temporary folder."""

import contextlib
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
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


def read_csv(path):
    with open(path, encoding='utf-8', newline='') as f:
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
            (['season', '--squad', SQUAD, empty], 'No season record found'),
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
