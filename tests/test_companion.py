"""Tests for the Python companion (companion/travel_light) on the sample files.

Run from the repository root:  python -m unittest discover -s tests -p "test_*.py"
"""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPANION = ROOT / 'companion'
SAMPLES = ROOT / 'samples'
sys.path.insert(0, str(COMPANION))
sys.path.insert(0, str(ROOT / 'tests'))

from travel_light import model as M  # noqa: E402

try:
    from PIL import Image, ImageFile, ImageOps
    from travel_light import images as I
except ImportError:  # pragma: no cover
    Image = None

needs_pillow = unittest.skipIf(Image is None, 'Pillow is not installed')
SCALE = 0.4  # tools/make_samples.py keeps the sample at 40% of the width and height


def sample(name):
    return (SAMPLES / name).read_bytes()


def record(name):
    return M.analyse_file(sample(name), name)


def hidden(rec, key):
    return next((h for h in rec['hidden'] if h['key'] == key), None)


# The iPhone photo among the samples is packed only where the optional pillow-heif is
# installed; without it the other twelve are, and the companion says why.
HEIF = Image is not None and I.HEIF
PHOTOS = 13 if HEIF else 12
PACKABLE = r'13 files, 9\.53' if HEIF else r'12 files, 9\.51'


class JavaScriptRules(unittest.TestCase):
    """The small rules that make Python answer exactly as the browser does."""

    def test_rounding(self):
        self.assertEqual([M.js_round(x) for x in (2.5, -2.5, 0.49999999999999994, -0.5, 1.5)], [3, -2, 0, 0, 2])
        self.assertEqual([M.js_to_fixed(x, d) for x, d in ((1.125, 2), (0.5, 0), (2.5, 0), (1.005, 2), (-0.0001, 2), (999.999, 0))],
                         ['1.13', '1', '3', '1.00', '-0.00', '1000'])

    def test_numbers_as_text(self):
        self.assertEqual([M.js_str(x) for x in (41.0, 2.5, 1e-7, 0.000001, 1e21, 123456789012.5, -0.0, [1, None, 2.5])],
                         ['41', '2.5', '1e-7', '0.000001', '1e+21', '123456789012.5', '0', '1,,2.5'])
        self.assertEqual([M.human_bytes(n) for n in (999, 1125000, 999999, 1050, 9999999)], ['999 bytes', '1.13 MB', '1000 KB', '1.1 KB', '10.00 MB'])

    def test_text(self):
        self.assertEqual(M.js_trim('\ufeff\xa0 x \u3000'), 'x')
        self.assertEqual(M.utf8(b'\xe2\x82A\xf0\x9f\x98\x80\xc0'), '\ufffd\ufffdA\U0001F600\ufffd')
        self.assertEqual(M.js_len('a\U0001F600'), 3)
        self.assertEqual(M.safe_name('con'), 'con-photo')
        self.assertEqual(M.plain_date('2026:11:28 14:51:33'), '28 November 2026 at 14:51')


class ModelOnSamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {p.name: M.analyse_file(p.read_bytes(), p.name) for p in sorted(SAMPLES.iterdir())}
        cls.batch = M.batch_summary(list(cls.records.values()))

    def test_every_sample_is_read(self):
        self.assertEqual(len(self.records), 14)
        kinds = {n: r['kind'] for n, r in self.records.items()}
        self.assertEqual(kinds['IMG_4188.HEIC'], 'heic')
        self.assertEqual(kinds['received_8817.webp'], 'webp')
        self.assertEqual(kinds['celebration.gif'], 'gif')

    def test_sideways_phone_photo(self):
        r = self.records['IMG_4128.JPG']
        self.assertEqual(r['orientation'], 6)
        self.assertEqual((r['width'], r['height']), (1210, 1613))
        self.assertEqual((r['storedWidth'], r['storedHeight']), (1613, 1210))
        self.assertIn('on its side (turned left)', r['notes'][0])

    def test_camera_serial_shared(self):
        self.assertEqual(self.batch['serials'], [{'serial': '3041187', 'files': ['DSC_0082.JPG', 'DSC_0090-edit.jpg']}])
        self.assertEqual(hidden(self.records['DSC_0082.JPG'], 'body-serial')['value'], '3041187')

    def test_cropped_edit_keeps_its_uncropped_preview(self):
        r = self.records['DSC_0090-edit.jpg']
        self.assertTrue(r['thumbMismatch'])
        self.assertIn('thumb', [p['code'] for p in r['problems']])
        self.assertIn('different shape', hidden(r, 'thumbnail')['value'])
        self.assertNotIn('thumbMismatch', self.records['IMG_4128.JPG'])

    def test_motion_photo_has_a_video_clip(self):
        r = self.records['IMG_4131.JPG']
        self.assertEqual(r['trailing']['kind'], 'video')
        self.assertEqual(hidden(r, 'trailing')['label'], 'Video clip after the picture')
        clip = M.fake_mp4(M.js_round(1900000 * SCALE * SCALE), 4131)
        self.assertTrue(sample('IMG_4131.JPG').endswith(clip), 'the clip is the seeded fake MP4, byte for byte')

    def test_pdf_named_jpg(self):
        r = self.records['team-sheet.jpg']
        self.assertEqual(r['kind'], 'pdf')
        self.assertEqual([(p['level'], p['code']) for p in r['problems']], [('stop', 'not-image')])
        self.assertEqual(M.strip_bytes(sample('team-sheet.jpg'), r)['bytes'], None)

    def test_truncated_jpeg(self):
        r = self.records['IMG_4190.JPG']
        self.assertIn(('warn', 'truncated'), [(p['level'], p['code']) for p in r['problems']])
        out = M.strip_bytes(sample('IMG_4190.JPG'), r)
        self.assertTrue(out['bytes'].endswith(b'\xff\xd9'))
        self.assertIn('cut short', out['notes'][0])

    def test_heic_and_animation(self):
        r = self.records['IMG_4188.HEIC']
        self.assertEqual([p['code'] for p in r['problems']], ['heic'])
        self.assertEqual(hidden(r, 'camera')['value'], 'Arden 15')
        g = self.records['celebration.gif']
        self.assertEqual((g['animated'], g['frames']), (True, 3))
        self.assertEqual(hidden(g, 'file-comment')['value'], "Made with GifMaker 2.3 on Sam's laptop")

    def test_places(self):
        places = self.batch['places']
        self.assertEqual([p['count'] for p in places], [6, 1, 1])
        self.assertEqual(self.batch['withLocation'], 8)
        self.assertEqual(places[1]['files'], ['IMG_4152.JPG'])
        self.assertTrue(2000 < places[1]['fromFirst'] < 3000)

    def test_settings_round_trip(self):
        s = {'preset': 'web', 'custom': {'quality': 0.7, 'longEdge': 1200}, 'policy': {'when': True}, 'naming': {'pattern': '{date} {n}', 'lower': True}}
        back = M.settings_from_json(M.settings_to_json(s))
        self.assertTrue(back['ok'])
        self.assertEqual(back['settings']['custom'], {'longEdge': 1200, 'quality': 0.7})
        self.assertEqual(back['settings']['policy'], dict(M.DEFAULT_POLICY, when=True))
        self.assertFalse(M.settings_from_json('{"app": "other"}')['ok'])


def unassemble(name, data, recipe):
    """The browser's encoded picture inside a sample, with the invented details taken out,
    plus the embedded preview: what finish_sample started from."""
    if recipe['kind'] == 'jpeg':
        j = M.parse_jpeg(data)
        jfif = j['segments'][0]
        added = [s for s in j['segments'][1:] if s['type'] in ('exif', 'xmp')]
        rest = data[added[-1]['end']:] if added else data[jfif['end']:]
        if recipe.get('motionVideo'):
            rest = rest[:-len(M.fake_mp4(recipe['motionVideo'], 4131))]
        thumb = M.analyse_file(data, name)['exif']['thumbnail']
        return data[:jfif['end']] + rest, data[thumb['offset']:thumb['offset'] + thumb['length']] if thumb else None
    if recipe['kind'] == 'png':
        p = M.parse_png(data)
        added = [c for c in p['chunks'] if c['type'] in ('tEXt', 'iTXt', 'tIME', 'eXIf')]
        return data[:added[0]['offset']] + data[added[-1]['end'] + 4:], None
    w = M.parse_webp(data)
    chunks = [[c['type'], data[c['start']:c['end']]] for c in w['chunks'] if c['type'] not in ('EXIF', 'XMP ')]
    chunks[0][1] = bytes([chunks[0][1][0] & ~0x0C]) + chunks[0][1][1:]
    return M._riff(chunks), None


class SamplesRebuild(unittest.TestCase):
    """finish_sample turns the browser's pixels into each sample file, byte for byte, as the
    JavaScript did: this exercises build_tiff, the maker-note generator, XMP and the assemblers."""

    def test_samples_are_rebuilt_exactly(self):
        checked = []
        for recipe in M.sample_recipes():
            if recipe['kind'] == 'embedded' or recipe.get('truncate'):
                continue
            if recipe.get('motionVideo'):
                recipe['motionVideo'] = M.js_round(recipe['motionVideo'] * SCALE * SCALE)
            data = sample(recipe['name'])
            encoded, thumb = unassemble(recipe['name'], data, recipe)
            self.assertEqual(M.finish_sample(recipe, encoded, thumb), data, recipe['name'])
            checked.append(recipe['name'])
        self.assertEqual(len(checked), 10)

    def test_minimal_pdf_is_the_team_sheet(self):
        self.assertEqual(M.minimal_pdf(), sample('team-sheet.jpg'))


@needs_pillow
class StripKeepsPixels(unittest.TestCase):
    def pixels(self, data):
        im = Image.open(io.BytesIO(data))
        im.load()
        return ImageOps.exif_transpose(im).convert('RGBA')

    def test_same_pixels_and_orientation(self):
        for p in sorted(SAMPLES.iterdir()):
            data = p.read_bytes()
            rec = M.analyse_file(data, p.name)
            if not rec['canStrip'] or p.name == 'IMG_4190.JPG':
                continue
            out = M.strip_bytes(data, rec)['bytes']
            before, after = self.pixels(data), self.pixels(out)
            self.assertEqual(before.size, after.size, p.name)
            self.assertEqual(before.tobytes(), after.tobytes(), p.name)
            check = M.verify_output(out, p.name)
            self.assertTrue(check['ok'], (p.name, check['left']))
            self.assertEqual(check['orientation'], rec['orientation'], p.name)
            self.assertLess(len(out), len(data), p.name)
        turned = M.strip_bytes(sample('IMG_4128.JPG'))['bytes']
        self.assertEqual(Image.open(io.BytesIO(turned)).getexif().get(0x0112), 6)

    def test_kept_groups_stay(self):
        data = sample('IMG_4127.JPG')
        out = M.strip_bytes(data, None, {'where': True, 'when': True})['bytes']
        rec = M.analyse_file(out, 'x.jpg')
        self.assertEqual(rec['location'], {'lat': 50.84117, 'lon': -0.14561})
        self.assertEqual({h['group'] for h in rec['hidden']}, {'where', 'when'})

    def test_truncated_copy_opens(self):
        out = M.strip_bytes(sample('IMG_4190.JPG'))['bytes']
        previous = ImageFile.LOAD_TRUNCATED_IMAGES
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        try:
            self.assertEqual(Image.open(io.BytesIO(out)).size, (806, 605))
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = previous


@needs_pillow
class Pipeline(unittest.TestCase):
    def pack(self, name, preset='email', policy=None, custom=None):
        data = sample(name)
        rec = M.analyse_file(data, name)
        out = I.pack_picture(data, rec, M.resolve_preset(preset, custom), policy or {})
        if out['status'] == 'done':
            self.assertTrue(out['verify']['ok'], (name, out['verify']['left']))
        return out

    def opened(self, out):
        return Image.open(io.BytesIO(out['bytes']))

    def test_turned_for_good(self):
        out = self.pack('IMG_4128.JPG')
        im = self.opened(out)
        self.assertEqual((out['format'], im.size), ('jpeg', (1210, 1613)))
        self.assertIn(im.getexif().get(0x0112), (None, 1))

    def test_presets(self):
        self.assertEqual((self.pack('DSC_0082.JPG')['width'], self.pack('DSC_0082.JPG')['height']), (2048, 1365))
        social = self.pack('IMG_4128.JPG', 'social')
        self.assertEqual(self.opened(social).size, (1080, 1350))
        self.assertTrue(social['crop'])
        portal = self.pack('DSC_0082.JPG', 'portal', custom={'limitMB': 0.4})
        self.assertLessEqual(portal['size'], M.limit_to_bytes(0.4))
        self.assertTrue(portal['fits'])
        web = self.pack('IMG_4127.JPG', 'web')
        self.assertEqual(self.opened(web).format, 'WEBP')

    def test_flat_and_transparent_pictures(self):
        shot = self.pack('Screenshot 2026-11-29 at 09.14.22.png')
        self.assertEqual(shot['format'], 'png')
        logo = self.pack('bake-club-logo.png', 'portal')
        self.assertIn(logo['format'], ('webp', 'png'))
        self.assertEqual(self.opened(logo).mode, 'RGBA')
        self.assertEqual(self.pack('bake-club-logo.png', 'email', custom={'format': 'jpeg'})['format'], 'png')

    def test_jpeg_gets_a_white_background(self):
        # Fewer than 0.1% see-through pixels does not count as transparency, so JPEG is chosen.
        im = Image.new('RGBA', (200, 200), (30, 90, 160, 255))
        im.paste((0, 0, 0, 0), (0, 0, 5, 5))
        self.assertFalse(I.picture_facts(im, {'kind': 'png'})['hasAlpha'])
        out = Image.open(io.BytesIO(I.encode(im, 'jpeg', 0.95)))
        self.assertGreater(min(out.getpixel((1, 1))), 240)

    def test_keep_choices_are_written_back(self):
        out = self.pack('IMG_4127.JPG', policy={'where': True, 'device': True, 'when': True})
        rec = M.analyse_file(out['bytes'], 'x.jpg')
        self.assertEqual(rec['location'], {'lat': 50.84117, 'lon': -0.14561})
        self.assertEqual(hidden(rec, 'camera')['value'], 'Halden P8')
        self.assertIsNotNone(hidden(rec, 'gps-date'))
        self.assertIsNone(hidden(rec, 'thumbnail'))
        # Keeping the location alone does not keep the satellite's date and time.
        where = M.analyse_file(self.pack('IMG_4127.JPG', policy={'where': True})['bytes'], 'x.jpg')
        self.assertEqual(where['location'], {'lat': 50.84117, 'lon': -0.14561})
        self.assertEqual([h for h in where['hidden'] if h['group'] == 'when'], [])

    def test_shapes_are_framed_on_the_detail(self):
        # Busy detail on the right of a wide picture: a square cut should move right.
        from PIL import ImageDraw
        im = Image.new('RGB', (400, 200), (120, 120, 120))
        d = ImageDraw.Draw(im)
        for x in range(300, 400, 20):
            for y in range(0, 200, 20):
                d.rectangle([x, y, x + 9, y + 9], fill=(255, 255, 255))
        f = I.detail_focus(im, [1, 1])
        self.assertGreater(f['x'], 0.6)
        self.assertEqual(f['y'], 0.5)
        flat = I.detail_focus(Image.new('RGB', (400, 200), (90, 90, 90)), [1, 1])
        self.assertEqual(flat, {'x': 0.5, 'y': 0.5})
        out = self.pack('IMG_4127.JPG', 'email', custom={'aspect': [1, 1]})
        self.assertEqual(self.opened(out).size, (1210, 1210))

    def test_camera_raw_from_its_preview(self):
        import rawfiles
        dng = rawfiles.dng_with_preview()
        rec = M.analyse_file(dng, 'DSC_0101.DNG')
        out = I.pack_picture(dng, rec, M.resolve_preset('email'), {})
        self.assertEqual(out['status'], 'done')
        self.assertEqual((out['format'], self.opened(out).size), ('jpeg', (1200, 1600)))
        self.assertTrue(out['verify']['ok'])
        none = rawfiles.raw_without_preview()
        self.assertEqual(I.pack_picture(none, M.analyse_file(none, 'DSC_0001.NEF'), M.resolve_preset('email'), {})['status'], 'skip')
        cr3 = rawfiles.cr3_with_prvw()
        self.assertEqual(I.pack_picture(cr3, M.analyse_file(cr3, 'IMG_0007.CR3'), M.resolve_preset('email'), {})['width'], 1620)
        self.assertEqual(I.pack_picture(dng, rec, M.resolve_preset('original'), {})['status'], 'cannot')

    def test_awkward_files(self):
        repaired = self.pack('IMG_4190.JPG')
        self.assertEqual(repaired['status'], 'done')
        self.assertEqual(repaired['notes'], [I.REPAIRED])
        self.assertEqual(self.pack('team-sheet.jpg')['status'], 'skip')
        gif = self.pack('celebration.gif')
        self.assertTrue(gif['lossless'])
        self.assertEqual(getattr(self.opened(gif), 'n_frames', 1), 3)
        self.assertEqual(self.pack('IMG_4188.HEIC', 'original')['status'], 'cannot')

    @unittest.skipUnless(Image is not None and I.HEIF, 'pillow-heif is not installed')
    def test_heic_is_converted(self):
        out = self.pack('IMG_4188.HEIC', 'web')
        self.assertEqual((out['status'], self.opened(out).size), ('done', (1024, 768)))


@needs_pillow
class CommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def run_cli(self, *args, cwd=COMPANION, env=None):
        return subprocess.run([sys.executable, '-m', 'travel_light'] + [str(a) for a in args], cwd=cwd, env=env,
                              capture_output=True, text=True, encoding='utf-8', timeout=300)

    def ok(self, *args, status=0):
        run = self.run_cli(*args)
        self.assertEqual(run.returncode, status, run.stdout + run.stderr)
        return run.stdout

    def test_help_from_the_repository_root(self):
        env = dict(os.environ, PYTHONPATH=str(COMPANION))
        run = self.run_cli('--help', cwd=ROOT, env=env)
        self.assertEqual(run.returncode, 0)
        for command in ('inspect', 'pack', 'strip', 'check', 'watch', 'sheet'):
            self.assertIn(command, run.stdout)
            self.assertEqual(self.run_cli(command, '--help').returncode, 0)

    def test_inspect(self):
        text = self.ok('inspect', SAMPLES)
        self.assertIn('Across 14 files', text)
        self.assertIn('Near-identical shots: IMG_4127.JPG, IMG_4129.JPG; the sharpest is IMG_4127.JPG', text)
        self.assertIn('Camera serial 3041187 is in 2 files: DSC_0082.JPG, DSC_0090-edit.jpg', text)
        self.assertIn('2.4 km from the first', text)
        data = json.loads(self.ok('inspect', SAMPLES, '--json'))
        self.assertEqual(len(data['files']), 14)
        self.assertEqual(data['batch']['serials'][0]['serial'], '3041187')
        self.ok('inspect', SAMPLES / 'IMG_4127.JPG', SAMPLES / 'celebration.gif', '--csv', self.tmp / 'details.csv')
        raw = (self.tmp / 'details.csv').read_bytes().decode('utf-8')
        self.assertTrue(raw.startswith('\ufeffFile,Group,Detail,Value,Why\r\n'))
        rows = list(csv.reader(io.StringIO(raw[1:])))
        self.assertEqual(len(rows), 1 + 10 + 1)

    def test_pack_folder_and_zip(self):
        out, zpath = self.tmp / 'packed', self.tmp / 'photos.zip'
        text = self.ok('pack', SAMPLES, '--out', out, '--zip', zpath)
        self.assertRegex(text, PACKABLE + r' MB -> [0-9.]+ MB; nothing you removed is left')
        self.assertIn('team-sheet.jpg (a PDF, not a photo)', text)
        packed = sorted(p.name for p in out.iterdir() if not p.name.endswith('.csv'))
        self.assertEqual(len(packed), PHOTOS)
        self.assertEqual('IMG_4188.jpg' in packed, HEIF)
        self.assertEqual('install it with pip install pillow-heif' in text, not HEIF)
        self.assertIn('received_8817.jpg', packed)
        for name in packed:
            self.assertTrue(M.verify_output((out / name).read_bytes(), name)['ok'], name)
        with zipfile.ZipFile(zpath) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(sorted(z.namelist()), packed)
            self.assertEqual(z.read('IMG_4127.jpg'), (out / 'IMG_4127.jpg').read_bytes())
        record = next(out.glob('travel-light-record-*.csv')).read_text(encoding='utf-8')
        rows = list(csv.reader(io.StringIO(record[1:])))
        self.assertEqual(rows[0], M.REPORT_HEAD)
        self.assertEqual(len(rows), 15)
        self.assertIn(['team-sheet.jpg', '', 'PDF document', '595', '', '', '', '', 'not packed'], [r[:9] for r in rows])

    def test_pack_options(self):
        tree = self.tmp / 'in'
        (tree / 'stall').mkdir(parents=True)
        for name in ('IMG_4127.JPG', 'IMG_4128.JPG'):
            shutil.copy(SAMPLES / name, tree / 'stall' / name)
        shutil.copy(SAMPLES / 'DSC_0082.JPG', tree / 'match.jpg')
        out = self.tmp / 'out'
        args = ('pack', tree, '--out', out, '--keep-folders', '--pattern', '{date} {n} {camera}', '--lower', '--hyphens',
                '--preset', 'portal', '--long-edge', '800', '--quality', '70', '--keep', 'when')
        self.ok(*args)
        made = sorted(p.relative_to(out).as_posix() for p in out.rglob('*.jpg'))
        self.assertEqual(made, ['2026-11-28-01-korvo-z6.jpg', 'stall/2026-11-28-01-halden-p8.jpg', 'stall/2026-11-28-02-halden-p8.jpg'])
        rec = M.analyse_file((out / made[0]).read_bytes(), made[0])
        self.assertEqual((rec['width'], rec['quality']), (800, 70))
        self.assertEqual({h['group'] for h in rec['hidden']}, {'when'})
        again = self.ok(*args, '--skip-existing')
        self.assertEqual(again.count('already in the output folder'), 3)
        self.assertEqual(self.run_cli('pack', SAMPLES).returncode, 2)
        self.assertEqual(self.run_cli('pack', SAMPLES, '--out', out, '--keep', 'pictures').returncode, 2)
        self.assertEqual(self.run_cli('pack', SAMPLES, '--out', out, '--quality', '0').returncode, 2)
        self.ok('pack', SAMPLES, '--out', self.tmp / 'fit', '--total-mb', '1.2')
        self.assertLessEqual(sum(p.stat().st_size for p in (self.tmp / 'fit').iterdir() if p.suffix != '.csv'), 1.2e6)
        self.assertIn('Squeezed a little more', (self.tmp / 'fit' / next(p.name for p in (self.tmp / 'fit').iterdir() if p.suffix == '.csv')).read_text(encoding='utf-8-sig'))
        self.ok('pack', SAMPLES, '--zip', self.tmp / 'mail.zip', '--split-mb', '2')
        parts = sorted(self.tmp.glob('mail-part-*-of-*.zip'))
        self.assertGreaterEqual(len(parts), 3)
        names = []
        for part in parts:
            self.assertLessEqual(part.stat().st_size, 2e6)
            with zipfile.ZipFile(part) as z:
                self.assertIsNone(z.testzip())
                names += z.namelist()
        self.assertEqual(len(names), PHOTOS)
        self.assertEqual(self.run_cli('pack', SAMPLES, '--out', out, '--split-mb', '2').returncode, 2)
        square = self.tmp / 'square'
        self.ok('pack', SAMPLES / 'IMG_4152.JPG', '--out', square, '--aspect', '1:1', '--focus', '0.2,0.5')
        with Image.open(square / 'IMG_4152.jpg') as im:
            self.assertEqual(im.size, (1210, 1210))
        empty = self.tmp / 'nothing-here'
        empty.mkdir()
        self.assertEqual(self.run_cli('check', empty).returncode, 2)
        self.assertEqual(self.run_cli('pack', SAMPLES, '--out', out, '--focus', '1.5,0').returncode, 2)

    def test_strip_matches_the_app(self):
        out = self.tmp / 'clean'
        text = self.ok('strip', SAMPLES, '--out', out)
        self.assertIn('IMG_4188.HEIC (it needs converting rather than cleaning; use pack)', text)
        for p in sorted(SAMPLES.iterdir()):
            data = p.read_bytes()
            expected = M.strip_bytes(data, M.analyse_file(data, p.name), {k: False for k in M.DEFAULT_POLICY})['bytes']
            target = out / p.name
            if expected is None:
                self.assertFalse(target.exists(), p.name)
            else:
                self.assertEqual(target.read_bytes(), expected, p.name)

    def test_check(self):
        text = self.ok('check', SAMPLES, status=1)
        self.assertIn('12 of 13 pictures carry hidden details that are not allowed', text)
        self.assertIn('python -m travel_light strip', text)
        self.assertIn('--keep device,when', text)
        clean = self.tmp / 'clean'
        self.ok('strip', SAMPLES, '--out', clean)
        self.assertIn('nothing hidden beyond what is allowed', self.ok('check', clean))
        self.ok('check', SAMPLES / 'IMG_4127.JPG', '--allow', 'where,pictures,device,when')
        self.ok('check', SAMPLES / 'IMG_4127.JPG', '--allow', 'where', status=1)
        self.assertEqual(self.run_cli('check', SAMPLES, '--allow', 'where,nonsense').returncode, 2)
        self.assertEqual(self.run_cli('check', self.tmp / 'missing').returncode, 2)

    def test_watch_once(self):
        inbox, outbox = self.tmp / 'to send', self.tmp / 'sent'
        inbox.mkdir()
        shutil.copy(SAMPLES / 'IMG_4127.JPG', inbox)
        shutil.copy(SAMPLES / 'team-sheet.jpg', inbox)
        watch = ('watch', inbox, '--out', outbox, '--once', '--settle', '0')
        self.assertIn('1 picture packed this time', self.ok(*watch))
        self.assertEqual(sorted(p.name for p in outbox.glob('*.jpg')), ['IMG_4127.jpg'])
        self.assertIn('0 pictures packed this time', self.ok(*watch))
        shutil.copy(SAMPLES / 'IMG_4128.JPG', inbox)
        self.assertIn('IMG_4128.JPG -> IMG_4128.jpg', self.ok(*watch))
        shutil.copy(SAMPLES / 'IMG_4152.JPG', inbox)
        self.assertIn('1 file still being written', self.ok('watch', inbox, '--out', outbox, '--once', '--settle', '600'))
        record = (outbox / 'travel-light-record.csv').read_text(encoding='utf-8')
        self.assertEqual(len(list(csv.reader(io.StringIO(record[1:])))), 4)

    def test_sheet(self):
        page = self.tmp / 'report.html'
        self.ok('sheet', SAMPLES, '--out', page, '--title', 'Saturday')
        html = page.read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'https?://', html))
        self.assertEqual(html.count('data:image/jpeg;base64,'), PHOTOS)
        self.assertIn('3041187', html)
        self.assertNotIn('@font-face', html)
        self.assertIn('font: 15px/1.45 Barlow, system-ui', html)


if __name__ == '__main__':
    unittest.main()
