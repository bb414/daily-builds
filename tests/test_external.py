"""Exports opened by the programs they are for: Anki itself and an iCalendar parser.

These need packages outside the standard library, so they are skipped unless installed:
    pip install anki icalendar
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'companion'))
from hacek import model as M  # noqa: E402
from hacek.anki import write_apkg  # noqa: E402

try:
    from anki.collection import Collection
    from anki.import_export_pb2 import ImportAnkiPackageOptions, ImportAnkiPackageRequest, ImportCsvRequest
    ANKI = None
except ImportError:
    ANKI = 'Anki is not installed (pip install anki)'
try:
    from icalendar import Calendar
    ICAL = None
except ImportError:
    ICAL = 'icalendar is not installed (pip install icalendar)'

TODAY = '2026-12-11'


def deck():
    return M.parse_project((ROOT / 'samples' / 'sample-deck.hacek.json').read_text(encoding='utf-8'))


@unittest.skipIf(ANKI, ANKI)
class AnkiOpensOurFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.col = Collection(os.path.join(self.tmp.name, 'collection.anki2'))

    def tearDown(self):
        self.col.close()
        self.tmp.cleanup()

    def test_package_keeps_schedule_and_memory(self):
        project = deck()
        path = os.path.join(self.tmp.name, 'd.apkg')
        write_apkg(project, path, TODAY)
        self.col.import_anki_package(ImportAnkiPackageRequest(package_path=path, options=ImportAnkiPackageOptions(with_scheduling=True)))
        self.assertEqual((self.col.note_count(), self.col.card_count()), (237, 474))
        card = next(c for c in project['cards'] if c['term'] == 'dobrý den')
        st = project['states'][card['id']]['recall']
        nid = self.col.find_notes('"Front:dobrý den"')[0]
        anki_card = next(c for c in self.col.get_note(nid).cards() if c.ord == 0)
        self.assertAlmostEqual(anki_card.memory_state.stability, st['s'], places=2)
        self.assertEqual(anki_card.ivl, st['ivl'])
        eases = dict(((t, e), n) for t, e, n in self.col.db.all('select type, ease, count() from revlog group by type, ease'))
        ours = {}
        for e in project['log']:
            if e.get('st') == 'p':
                continue
            k = ({'n': 0, 'l': 0, 'r': 1, 'x': 2}[e['st']], e['g'])
            ours[k] = ours.get(k, 0) + 1
        self.assertEqual(eases, ours)

    def test_browser_text_export_imports_with_its_columns(self):
        out = subprocess.run(['node', '-e', "const H=require(process.argv[1]);const fs=require('fs');process.stdout.write(H.toAnki(H.parseProject(fs.readFileSync(process.argv[2],'utf8'))))",
                              str(ROOT / 'app' / 'src' / 'model.js'), str(ROOT / 'samples' / 'sample-deck.hacek.json')], capture_output=True, text=True, encoding='utf-8')
        if out.returncode != 0:
            self.skipTest('node is not available')
        path = os.path.join(self.tmp.name, 'a.txt')
        Path(path).write_text(out.stdout, encoding='utf-8')
        meta = self.col.get_csv_metadata(path=path, delimiter=None)
        self.assertTrue(meta.is_html)
        self.assertEqual((meta.deck_column, meta.tags_column), (3, 4))
        self.col.import_csv(ImportCsvRequest(path=path, metadata=meta))
        self.assertEqual(self.col.note_count(), 237)
        names = sorted(n.name for n in self.col.decks.all_names_and_ids())
        self.assertIn('Háček::Slovak', names)


@unittest.skipIf(ICAL, ICAL)
class CalendarParsesTest(unittest.TestCase):
    def test_reminders_and_plan(self):
        project = deck()
        for text in (M.to_ics(project, TODAY, {'time': '23:50'})['text'], M.plan_ics(M.plan_for_date(project, TODAY, {'target': '2027-01-31'}), {'time': '07:15'})):
            cal = Calendar.from_ical(text.encode('utf-8'))
            events = list(cal.walk('VEVENT'))
            self.assertGreater(len(events), 10)
            for ev in events:
                self.assertLess(ev['DTSTART'].dt, ev['DTEND'].dt)
                self.assertTrue(str(ev['SUMMARY']).startswith('Háček: '))


if __name__ == '__main__':
    unittest.main()
