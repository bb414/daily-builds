"""Tests for the companion's own jobs: folders, Anki packages, merging, reports, coverage and the command line."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'companion'))

from hacek import model as M  # noqa: E402
from hacek.anki import ApkgError, guid_for, read_apkg, write_apkg  # noqa: E402
from hacek.cli import main  # noqa: E402
from hacek.deckops import coverage, import_paths, merge, replay  # noqa: E402
from hacek.report import build_report  # noqa: E402

SAMPLES = ROOT / 'samples'
FIXTURES = ROOT / 'tests' / 'fixtures'
TODAY = '2026-12-11'


def sample_deck():
    return M.parse_project((SAMPLES / 'sample-deck.hacek.json').read_text(encoding='utf-8'))


def quiet(*args, **kwargs):
    return None


class FolderImportTest(unittest.TestCase):
    def test_whole_folder_of_exports(self):
        project = M.empty_project(TODAY)
        with tempfile.TemporaryDirectory() as d:
            for name in ('quizlet-czech-lessons.txt', 'pleco-hsk1.txt', 'slovicka-excel.csv', 'messy-vocab-tracker.csv'):
                (Path(d) / name).write_bytes((SAMPLES / name).read_bytes())
            (Path(d) / 'notes.docx').write_bytes(b'not read')
            reports = import_paths(project, [d], TODAY, log=quiet)
        self.assertEqual([r['name'] for r in reports], ['messy-vocab-tracker.csv', 'pleco-hsk1.txt', 'quizlet-czech-lessons.txt', 'slovicka-excel.csv'])
        self.assertEqual(reports[3]['encoding'], 'Windows-1250 (Central European)')
        langs = {c['lang'] for c in project['cards']}
        self.assertEqual(langs, {'cs', 'sk', 'zh'})
        self.assertTrue(any(c['term'] == 'mäso' and c['lang'] == 'sk' for c in project['cards']))

    def test_missing_path_is_reported(self):
        with self.assertRaises(FileNotFoundError):
            import_paths(M.empty_project(TODAY), ['/no/such/folder'], TODAY, log=quiet)

    def test_saved_deck_in_folder_is_merged(self):
        project = M.empty_project(TODAY)
        lines = []
        import_paths(project, [SAMPLES / 'sample-deck.hacek.json'], TODAY, log=lines.append)
        self.assertEqual(len(project['cards']), 237)
        self.assertIn('merged a saved deck', lines[0])


class ApkgTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'deck.apkg')

    def tearDown(self):
        self.tmp.cleanup()

    def test_package_structure(self):
        project = sample_deck()
        counts = write_apkg(project, self.path, TODAY)
        self.assertEqual(counts['notes'], 237)
        self.assertEqual(counts['cards'], 474)
        self.assertEqual(counts['reviews'], len([e for e in project['log'] if e.get('st') != 'p']))
        with zipfile.ZipFile(self.path) as z:
            self.assertEqual(sorted(z.namelist()), ['collection.anki2', 'media'])
            self.assertEqual(z.read('media'), b'{}')
            data = z.read('collection.anki2')
        db_path = os.path.join(self.tmp.name, 'c.anki2')
        Path(db_path).write_bytes(data)
        db = sqlite3.connect(db_path)
        conf = json.loads(db.execute('SELECT conf FROM col').fetchone()[0])
        self.assertEqual(conf['schedVer'], 2)  # four answer buttons on learning cards, as Háček gives
        decks = json.loads(db.execute('SELECT decks FROM col').fetchone()[0])
        self.assertEqual(sorted(d['name'] for d in decks.values()), ['Default', 'Háček::Czech', 'Háček::Mandarin', 'Háček::Slovak'])
        crt = db.execute('SELECT crt FROM col').fetchone()[0]
        card = next(c for c in project['cards'] if c['term'] == 'dobrý den')
        st = project['states'][card['id']]['recall']
        nid = db.execute('SELECT id FROM notes WHERE guid = ?', (guid_for('hacek:' + card['id']),)).fetchone()[0]
        ctype, due, ivl, data_json = db.execute('SELECT type, due, ivl, data FROM cards WHERE nid = ? AND ord = 0', (nid,)).fetchone()
        self.assertEqual(ctype, 2)
        self.assertEqual(due, M.day_num(st['due']) - crt // 86400)
        self.assertEqual(ivl, st['ivl'])
        self.assertAlmostEqual(json.loads(data_json)['s'], st['s'], places=3)
        db.close()

    def test_round_trip_keeps_every_schedule(self):
        project = sample_deck()
        write_apkg(project, self.path, TODAY)
        fresh = M.empty_project(TODAY)
        import_paths(fresh, [self.path], TODAY, log=quiet)
        by_term = {M.card_key(c): c for c in project['cards']}
        same = 0
        for c in fresh['cards']:
            o = by_term[M.card_key(c)]
            self.assertEqual(c['meaning'], o['meaning'])
            if fresh['states'].get(c['id']) == project['states'].get(o['id']):
                same += 1
        self.assertEqual(same, len(project['cards']))

    def test_reads_a_package_exported_by_anki(self):
        entries, history, info = read_apkg(str(FIXTURES / 'anki-exported-slovak.apkg'))
        self.assertEqual(info['notes'], 31)
        self.assertTrue(all(e['lang'] == 'sk' for e in entries))
        self.assertIn('ďakujem', [e['term'] for e in entries])
        project = M.empty_project(TODAY)
        import_paths(project, [FIXTURES / 'anki-exported-slovak.apkg'], TODAY, log=quiet)
        deck = sample_deck()
        sk = {c['term']: c for c in deck['cards'] if c['lang'] == 'sk'}
        for c in project['cards']:
            self.assertEqual(project['states'].get(c['id']), deck['states'].get(sk[c['term']]['id']), c['term'])

    def test_newer_anki_format_explains_itself(self):
        with self.assertRaises(ApkgError) as ctx:
            read_apkg(str(FIXTURES / 'anki-exported-newer-format.apkg'))
        self.assertIn('Support older Anki versions', str(ctx.exception))

    def test_not_a_package(self):
        bad = os.path.join(self.tmp.name, 'x.apkg')
        with zipfile.ZipFile(bad, 'w') as z:
            z.writestr('readme.txt', 'hello')
        with self.assertRaises(ApkgError):
            read_apkg(bad)

    def test_filter_by_language(self):
        counts = write_apkg(sample_deck(), self.path, TODAY, {'lang': 'zh'})
        self.assertEqual(counts['notes'], 56)


class ReplayAndMergeTest(unittest.TestCase):
    def test_replay_reproduces_states_from_the_log(self):
        deck = sample_deck()
        original = json.loads(json.dumps(deck['states']))
        replay(deck)
        self.assertEqual(deck['states'], original)

    def test_merge_two_devices(self):
        deck = sample_deck()
        days = sorted({e['t'] for e in deck['log']})
        cut = days[len(days) // 2]
        phone, laptop = sample_deck(), sample_deck()
        phone['log'] = [e for e in phone['log'] if e['t'] <= cut]
        laptop['log'] = [e for e in laptop['log'] if e['t'] > cut]
        replay(phone)
        replay(laptop)
        stats = merge(phone, laptop)
        self.assertEqual(stats['cards'], 0)
        self.assertEqual(stats['answers'], len(laptop['log']))
        self.assertEqual(phone['states'], deck['states'])

    def test_merge_adds_new_words_and_is_idempotent(self):
        a = sample_deck()
        b = M.empty_project(TODAY)
        M.import_text(b, 'extra.txt', 'kniha - book\nřeka - river\n', {'today': TODAY})
        stats = merge(a, b)
        self.assertEqual(stats['cards'], 1)  # řeka was already there
        again = merge(a, b)
        self.assertEqual(again, {'cards': 0, 'answers': 0})


class ReportTest(unittest.TestCase):
    def test_report_compares_weeks(self):
        html = build_report(sample_deck(), TODAY, 7)
        self.assertIn('<!doctype html>', html)
        self.assertIn('5 December 2026 to 11 December 2026', html)
        self.assertIn('Accented letters', html)
        self.assertIn('Needed tone', html)
        self.assertNotIn('\u2014', html)

    def test_report_on_an_empty_deck(self):
        html = build_report(M.empty_project(TODAY), TODAY)
        self.assertIn('No Czech or Slovak written answers', html)


class CoverageTest(unittest.TestCase):
    def test_czech_text_matches_endings_loosely(self):
        deck = sample_deck()
        res = coverage(deck, 'Ve středu jedeme vlakem na nádraží. Řeka je krásná a most je starý.', 'cs')
        known = dict(res['known'])
        unknown = dict(res['unknown'])
        self.assertIn('vlakem', known)
        self.assertIn('krásná', known)
        self.assertIn('starý', unknown)

    def test_mandarin_text_uses_longest_known_words(self):
        res = coverage(sample_deck(), '今天天气很好，我想喝茶。', 'zh')
        known = dict(res['known'])
        self.assertIn('今天', known)
        self.assertIn('天气', known)
        self.assertIn('好', dict(res['unknown']))  # only 你好 is in the sample deck


class CommandLineTest(unittest.TestCase):
    def run_cli(self, *argv, stdin=None):
        out = io.StringIO()
        with redirect_stdout(out):
            if stdin is not None:
                with mock.patch('builtins.input', side_effect=stdin):
                    code = main(['--today', TODAY] + list(argv))
            else:
                code = main(['--today', TODAY] + list(argv))
        return code, out.getvalue()

    def test_import_check_export(self):
        with tempfile.TemporaryDirectory() as d:
            deck = os.path.join(d, 'deck.hacek.json')
            code, out = self.run_cli('import', str(SAMPLES / 'quizlet-czech-lessons.txt'), str(SAMPLES / 'slovicka-excel.csv'), '-o', deck)
            self.assertEqual(code, 0)
            self.assertIn('could not be read', out)
            code, out = self.run_cli('check', deck, '--strict')
            self.assertEqual(code, 1)
            self.assertIn('dekuji', out)
            code, out = self.run_cli('check', deck, '--fix')
            self.assertIn('safe fixes', out)
            code, out = self.run_cli('check', deck, '--strict')
            self.assertEqual(code, 0)
            for fmt, name in (('anki', 'a.txt'), ('quizlet', 'q.txt'), ('csv', 'c.csv'), ('ics', 'r.ics'), ('apkg', 'd.apkg')):
                code, out = self.run_cli('export', deck, '--to', fmt, '-o', os.path.join(d, name))
                self.assertTrue(os.path.getsize(os.path.join(d, name)) > 100, fmt)
            with open(os.path.join(d, 'r.ics'), 'rb') as f:
                self.assertIn(b'\r\nEND:VCALENDAR\r\n', f.read())

    def test_terminal_drill_saves_each_answer(self):
        with tempfile.TemporaryDirectory() as d:
            deck = os.path.join(d, 'deck.hacek.json')
            Path(deck).write_text((SAMPLES / 'sample-deck.hacek.json').read_text(encoding='utf-8'), encoding='utf-8')
            before = len(json.loads(Path(deck).read_text(encoding='utf-8'))['log'])
            code, out = self.run_cli('drill', deck, '--limit', '3', stdin=['', '', '', '', '', '', 'q'])
            after = json.loads(Path(deck).read_text(encoding='utf-8'))
            self.assertEqual(len(after['log']), before + 3)
            self.assertIn('Here it is', out)
            self.assertIn('Háček, 11 December 2026', out)

    def test_coverage_writes_a_list_to_fill_in(self):
        with tempfile.TemporaryDirectory() as d:
            text = os.path.join(d, 'clanek.txt')
            Path(text).write_text('Babička peče buchty. Babička má ráda buchty a čaj.', encoding='utf-8')
            out_csv = os.path.join(d, 'new.csv')
            code, out = self.run_cli('coverage', str(SAMPLES / 'sample-deck.hacek.json'), text, '-o', out_csv)
            self.assertIn('babička', out)
            rows = Path(out_csv).read_text(encoding='utf-8').splitlines()
            self.assertEqual(rows[0], 'word,meaning,notes,tags,language')
            project = M.empty_project(TODAY)
            res = M.import_text(project, 'new.csv', Path(out_csv).read_text(encoding='utf-8'), {'today': TODAY})
            self.assertEqual(res['report']['problems'][0]['reason'][:15], 'No meaning give')

    def test_template_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            t = os.path.join(d, 't.csv')
            self.run_cli('template', '-o', t)
            self.assertTrue(Path(t).read_text(encoding='utf-8').startswith('﻿word,pinyin,meaning'))
        code, out = self.run_cli('summary', str(SAMPLES / 'sample-deck.hacek.json'), '--date', '2026-12-10')
        self.assertIn('10 December 2026', out)

    def test_missing_deck_gives_a_clear_message(self):
        with self.assertRaises(SystemExit) as ctx:
            self.run_cli('check', '/no/such/deck.json')
        self.assertIn('No deck at', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
