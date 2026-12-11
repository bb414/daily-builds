"""Make the two Anki packages in tests/fixtures with Anki itself.

The companion writes the sample deck as an .apkg, real Anki imports it, and
Anki exports the Slovak words again twice: once in the older format the
companion reads (anki-exported-slovak.apkg) and once in the newer format it
explains it cannot read (anki-exported-newer-format.apkg). So the tests read
packages that Anki really produced, and prove the Háček -> Anki -> Háček round
trip keeps every schedule.

Only needed when the fixtures are regenerated (not by the tests):
    pip install anki
    python tools/make_anki_fixtures.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'companion'))

from anki.collection import Collection, DeckIdLimit, ExportAnkiPackageOptions  # noqa: E402
from anki.import_export_pb2 import ImportAnkiPackageOptions, ImportAnkiPackageRequest  # noqa: E402

from hacek import model as M  # noqa: E402
from hacek.anki import write_apkg  # noqa: E402


def main():
    project = M.parse_project((ROOT / 'samples' / 'sample-deck.hacek.json').read_text(encoding='utf-8'))
    work = Path(tempfile.mkdtemp())
    apkg = work / 'hacek.apkg'
    write_apkg(project, str(apkg), project['asAt'])
    col = Collection(str(work / 'collection.anki2'))
    col.import_anki_package(ImportAnkiPackageRequest(package_path=str(apkg), options=ImportAnkiPackageOptions(with_scheduling=True)))
    did = col.decks.id_for_name('Háček::Slovak')
    out = ROOT / 'tests' / 'fixtures'
    for name, legacy in (('anki-exported-slovak.apkg', True), ('anki-exported-newer-format.apkg', False)):
        opts = ExportAnkiPackageOptions(with_scheduling=True, with_deck_configs=False, with_media=False, legacy=legacy)
        n = col.export_anki_package(out_path=str(out / name), options=opts, limit=DeckIdLimit(did))
        print(f'wrote tests/fixtures/{name} ({n} notes)')
    col.close()
    os.remove(apkg)


if __name__ == '__main__':
    main()
