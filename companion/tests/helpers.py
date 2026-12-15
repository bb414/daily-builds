"""Documents made from scratch for the tests, and the checks every finished PDF has to pass."""
import io
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / 'samples'
sys.path.insert(0, str(ROOT / 'companion'))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from onepdf import build, files, plan  # noqa: E402
from onepdf.build import Builder, Stream  # noqa: E402

REQUEST = (SAMPLES / 'what-they-asked-for.txt').read_text(encoding='utf-8')
A4 = (595.28, 841.89)


def typed(*pages, size=A4, extra=None):
    """A PDF with a list of lines on each page, set in Helvetica. extra(out, pages) may add to it."""
    out, made = Builder(), []
    font = out.add({'/Type': '/Font', '/Subtype': '/Type1', '/BaseFont': '/Helvetica', '/Encoding': '/WinAnsiEncoding'})
    for lines in pages:
        text = ''.join(f'BT /F1 12 Tf 72 {size[1] - 90 - i * 20} Td ({line}) Tj ET\n' for i, line in enumerate(lines))
        made.append({'/Type': '/Page', '/MediaBox': [0, 0, *size], '/Resources': {'/Font': {'/F1': font}}, '/Contents': out.add(Stream({}, text.encode('latin-1')))})
    if extra:
        extra(out, made)
    return files.bound(out, made)


def drawn(content, resources=None, annots=(), **root):
    """A page drawn by hand. Anything else goes into the file's own root, such as AcroForm."""
    out = Builder()
    tree, font = out.add(None, True), out.add({'/Type': '/Font', '/Subtype': '/Type1', '/BaseFont': '/Helvetica'})
    page = {'/Type': '/Page', '/Parent': tree, '/MediaBox': [0, 0, *A4], '/Resources': {'/Font': {'/F1': font}, **(resources or {})}, '/Contents': out.add(Stream({}, content.encode('latin-1')))}
    out.put(tree, {'/Type': '/Pages', '/Kids': [out.add({**page, '/Annots': [out.add({**a, '/AP': {'/N': out.add(a['/AP'])}} if '/AP' in a else a) for a in annots]}, True)], '/Count': 1})
    return out.finish(out.add({'/Type': '/Catalog', '/Pages': tree, **{f'/{k}': v for k, v in root.items()}}, True))


def answer(words, shown=''):
    """A box in a form with something typed into it. shown: the orders that draw what it says in the file."""
    return {'/Type': '/Annot', '/Subtype': '/Widget', '/FT': '/Tx', '/T': b'box', '/V': words.encode(), '/Rect': [60, 100, 200, 120], **({'/AP': Stream({'/Type': '/XObject', '/Subtype': '/Form', '/BBox': [0, 0, 140, 20]}, shown.encode())} if shown else {})}


def writing(w=1240, h=1754, lines=34, ink=20, paper=250):
    """What a scanner sees of a typed page: left edge straight, right edge ragged."""
    im = Image.new('L', (w, h), paper)
    d, f = ImageDraw.Draw(im), ImageFont.truetype(str(ROOT / 'vendor/fonts/HankenGrotesk-text.ttf'), h // 60)
    words, pick = 'the order sheet for all three shops was running late again so we moved one van and a driver from Monday'.split(), random.Random(5)
    for i in range(lines):
        d.text((w * 0.1, h * 0.08 + i * h / 42), ' '.join(pick.choices(words, k=pick.randint(4, 9))), font=f, fill=ink)
    return im


def photo(w=900, h=1200):
    im = Image.effect_noise((w, h), 50).convert('RGB')
    d = ImageDraw.Draw(im)
    for i in range(12):
        d.ellipse((i * w // 14, i * h // 14, i * w // 14 + w // 3, i * h // 14 + h // 5), fill=(220 - i * 12, 60 + i * 9, 30 + i * 17))
    return im


def saved(im, kind, **how):
    b = io.BytesIO()
    im.save(b, kind, **how)
    return b.getvalue()


def scanned(*images, quality=90):
    """A PDF the way a scanner writes one: a picture filling each page."""
    out, pages = Builder(), []
    for im in images:
        ref = out.add(Stream({**files.image_dict(im.width, im.height, len(im.getbands())), '/Filter': '/DCTDecode'}, saved(im, 'JPEG', quality=quality)))
        pages.append(files.sheet(out, ref, im.width, im.height))
    return files.bound(out, pages)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='onepdf-test-'))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def opened(self, name, data, **how):
        rec, doc = files.open_file('f1', name, data, **how)
        self.assertNotIn('problem', rec, rec.get('problem'))
        return rec, doc

    def built(self, ask, *named, tweak=None, only=None, title='Pack'):
        """Build from (name, bytes) pairs. Returns (reader of the finished file, report, job)."""
        pairs = [files.open_file(f'f{i}', *f) for i, f in enumerate(named, 1)]
        job = plan.start(ask, [r for r, _ in pairs])
        if tweak:
            tweak(job)
        data, report = build.build({r['id']: d for r, d in pairs}, job, only, title)
        return self.sound(data), report, job

    def sound(self, data):
        """Every finished file has to open, unlocked, in pypdf and in qpdf."""
        reader = PdfReader(io.BytesIO(data), strict=True)
        self.assertFalse(reader.is_encrypted)
        if shutil.which('qpdf'):
            path = self.dir / 'checked.pdf'
            path.write_bytes(data)
            done = subprocess.run(['qpdf', '--check', str(path)], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return reader
