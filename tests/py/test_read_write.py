"""Reading the samples (including the awkward ones) and writing print files from them."""

import io
import subprocess

import pypdf
import pytest
from PIL import Image

from conftest import AWKWARD, HAS_PDFIUM, HAS_PDFTOPPM, HAS_QPDF, SAMPLES, qpdf_ok
from foldhere import model as M
from foldhere import read as R
from foldhere.write import mark_ops, text_width, write_plan

SAMPLE_FILES = [SAMPLES / 'brackenford-programme.pdf', SAMPLES / 'operations-lecture-slides.pdf', SAMPLES / 'window-poster.pdf',
                SAMPLES / 'case-club-card.pdf', AWKWARD / 'programme-saved-as-spreads.pdf', AWKWARD / 'handbook-locked.pdf',
                AWKWARD / 'quiz-flyer-with-bleed.pdf', AWKWARD / 'scanned-letter-sideways.pdf', AWKWARD / 'phone-photo-sideways.jpg',
                AWKWARD / 'programme-cut-short.pdf']
_cache = {}


def read(path):
    if path not in _cache:
        _cache[path] = R.read_path(path)
    return _cache[path]


def lay_out(recs, job, settings=None, **write_opts):
    recs = recs if isinstance(recs, list) else [recs]
    listed = M.page_list([r.model() for r in recs])
    pages = M.apply_order(listed['pages'], None)
    plan = M.plan_job(job, pages, settings or {}, {'title': recs[0].name})
    data = write_plan(plan, pages, [r.source() for r in recs], title=recs[0].name, **write_opts)
    return plan, pages, data, listed


def render(data, tmp_path, page=1, dpi=20):
    """The page as a picture, through pdftoppm."""
    pdf = tmp_path / 'render.pdf'
    pdf.write_bytes(data)
    subprocess.run(['pdftoppm', '-r', str(dpi), '-png', '-f', str(page), '-l', str(page), '-singlefile', str(pdf), str(tmp_path / 'render')], check=True)
    return Image.open(tmp_path / 'render.png').convert('RGB')


@pytest.mark.parametrize('job', M.JOBS)
@pytest.mark.parametrize('path', SAMPLE_FILES, ids=[p.name for p in SAMPLE_FILES])
def test_every_job_on_every_sample(path, job, tmp_path):
    rec = read(path)
    assert not rec.rejected, rec.why
    plan, _, data, _ = lay_out(rec, job)
    out = pypdf.PdfReader(io.BytesIO(data))
    assert len(out.pages) == len(plan['sides'])
    for page in out.pages:
        assert (float(page.mediabox.width), float(page.mediabox.height)) == pytest.approx((plan['sheet']['w'], plan['sheet']['h']), abs=0.01)
    assert out.metadata.title == path.name and out.metadata.creator == 'Fold here'
    if HAS_QPDF:
        (tmp_path / 'out.pdf').write_bytes(data)
        ok, text = qpdf_ok(tmp_path / 'out.pdf')
        assert ok, text


def test_programme_facts_are_measured():
    rec = read(SAMPLES / 'brackenford-programme.pdf')
    assert rec.kind == 'pdf' and len(rec.pages) == 14 and rec.notes == []
    facts = rec.pages[1]['facts']
    assert facts['body'] == 10.5 and facts['smallest'] == 10.5 and facts['chars'] > 1000   # the 7 pt running footer is left out
    assert rec.pages[8]['media'] == [0, 0, 841.8898, 595.2756]
    if HAS_PDFIUM:
        assert facts['blank'] is False and 0 < facts['ink'][0] < 0.2 and 0.8 < facts['ink'][3] <= 1
        slides = read(SAMPLES / 'operations-lecture-slides.pdf')
        assert [i + 1 for i, p in enumerate(slides.pages) if p['facts'].get('blank')] == [12]
    scan = read(AWKWARD / 'scanned-letter-sideways.pdf')
    assert scan.pages[0]['rotate'] == 270 and scan.pages[0]['facts']['imgPx'] == [1240, 1754]   # measured as shown
    assert [w['code'] for w in lay_out(scan, 'poster', {'size': 'A1'})[0]['warnings']] == ['low-res', 'sliver']


def test_locked_handbook_is_opened_and_stays_text():
    rec = read(AWKWARD / 'handbook-locked.pdf')
    assert rec.kind == 'pdf' and len(rec.pages) == 8
    assert rec.notes[0]['text'].startswith('This PDF is locked against changes')
    _, _, data, _ = lay_out(rec, 'booklet')
    text = pypdf.PdfReader(io.BytesIO(data)).pages[0].extract_text()
    assert 'Volunteer handbook' in text and not pypdf.PdfReader(io.BytesIO(data)).is_encrypted


def test_spreads_are_cut_back_into_pages():
    rec = read(AWKWARD / 'programme-saved-as-spreads.pdf')
    plan, pages, data, listed = lay_out(rec, 'booklet')
    assert [d['code'] for d in listed['decisions']] == ['spreads-split']
    assert len(pages) == 14 and pages[1]['id'] == '0:1:L' and pages[2]['id'] == '0:1:R'
    assert plan['headline'] == '14 pages fold into 4 sheets.'
    assert len(pypdf.PdfReader(io.BytesIO(data)).pages) == 8


def test_cut_short_file_is_rescued_with_the_plain_note():
    rec = read(AWKWARD / 'programme-cut-short.pdf')
    assert not rec.rejected and len(rec.pages) == 14
    assert rec.notes[-1] == {'bad': True, 'text': 'This file stops part way (it has no proper ending), probably an interrupted download. '
                                                  '14 pages were rescued: check nothing is missing.'}
    plan, _, data, _ = lay_out(rec, 'booklet')
    if HAS_PDFIUM:
        blank = [w for w in plan['warnings'] if w['code'] == 'blank-page'][0]
        assert blank['pages'] == list(range(7, 15))
    assert len(pypdf.PdfReader(io.BytesIO(data)).pages) == 8


def test_hopeless_files_are_refused_in_plain_words(tmp_path):
    html = R.read_path(AWKWARD / 'not-really-a.pdf')
    assert html.rejected and html.why == M.sniff((AWKWARD / 'not-really-a.pdf').read_bytes(), 'x.pdf')['why']
    stub = (SAMPLES / 'window-poster.pdf').read_bytes()[:300]
    cut = R.read_bytes('stub.pdf', stub)
    assert cut.rejected and cut.why == 'This PDF is cut short (it stops part way, probably an interrupted download) and no pages could be rescued. Download it again.'
    empty = R.read_bytes('empty.pdf', b'')
    assert empty.rejected and 'empty' in empty.why
    assert R.read_path(tmp_path / 'missing.pdf').rejected


def test_password_protected_pdf(tmp_path):
    writer = pypdf.PdfWriter(clone_from=str(SAMPLES / 'window-poster.pdf'))
    writer.encrypt('secret', algorithm='AES-128')
    buf = io.BytesIO()
    writer.write(buf)
    locked = R.read_bytes('locked.pdf', buf.getvalue())
    assert locked.rejected and locked.needs_password and '--password' in locked.why
    wrong = R.read_bytes('locked.pdf', buf.getvalue(), password='guess')
    assert wrong.rejected and wrong.why.startswith('That password did not open it.')
    opened = R.read_bytes('locked.pdf', buf.getvalue(), password='secret')
    assert not opened.rejected and len(opened.pages) == 1
    assert len(pypdf.PdfReader(io.BytesIO(lay_out(opened, 'poster')[2])).pages) == 9


@pytest.mark.skipif(not HAS_PDFIUM, reason='pypdfium2 is not installed')
def test_pages_pypdf_cannot_read_are_printed_from_pictures(monkeypatch, tmp_path):
    monkeypatch.setattr(R, '_open_pypdf', lambda data: (None, ValueError('unreadable')))
    rec = R.read_path(SAMPLES / 'case-club-card.pdf')
    assert rec.kind == 'raster' and rec.notes[0]['text'].startswith('This PDF is damaged, so Fold here prints it from pictures')
    assert rec.pages[0]['media'] == [0, 0, 240.945, 155.906] and rec.model()['kind'] == 'image'
    plan, _, data, _ = lay_out(rec, 'cards')
    out = pypdf.PdfReader(io.BytesIO(data))
    image = list(out.pages[0]['/Resources']['/XObject'].values())[0].get_object()
    assert image['/Filter'] == '/DCTDecode' and image['/Width'] == pytest.approx(240.945 * 200 / 72, abs=2)
    if HAS_QPDF:
        (tmp_path / 'raster.pdf').write_bytes(data)
        assert qpdf_ok(tmp_path / 'raster.pdf')[0]


def _photo(orientation):
    """A JPEG stored with its top half red and bottom half blue, with a turning note."""
    im = Image.new('RGB', (400, 300), (0, 0, 255))
    im.paste((255, 0, 0), (0, 0, 400, 150))
    exif = Image.Exif()
    exif[0x0112] = orientation
    buf = io.BytesIO()
    im.save(buf, 'JPEG', exif=exif, quality=95)
    return buf.getvalue()


@pytest.mark.skipif(not HAS_PDFTOPPM, reason='pdftoppm is not installed')
def test_turned_photo_is_printed_the_right_way_up(tmp_path):
    rec = R.read_bytes('turned.jpg', _photo(6))
    assert rec.pages[0]['rotate'] == 90 and rec.notes[0]['text'].startswith('The camera saved this photo on its side')
    settings = {'perSheet': 1, 'sides': 'one', 'frame': False, 'numbers': False, 'header': False, 'orientation': 'portrait', 'margin': 0}
    plan, _, data, _ = lay_out(rec, 'handout', settings)
    x, y, w, h = plan['sides'][0]['items'][0]['placed']
    img = render(data, tmp_path)
    k = img.width / plan['sheet']['w']
    middle = (y + h / 2)
    left = img.getpixel((int((x + w * 0.2) * k), int((plan['sheet']['h'] - middle) * k)))
    right = img.getpixel((int((x + w * 0.8) * k), int((plan['sheet']['h'] - middle) * k)))
    assert right[0] > 200 and right[2] < 80      # the stored top (red) is turned to the right
    assert left[2] > 200 and left[0] < 80


def test_png_with_see_through_parts_is_flattened_onto_white(tmp_path):
    im = Image.new('RGBA', (300, 300), (0, 0, 0, 0))
    im.paste((0, 160, 0, 255), (0, 0, 150, 300))
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    rec = R.read_bytes('logo.png', buf.getvalue())
    assert rec.kind == 'image' and rec.image_type == 'png' and 'small' in rec.notes[0]['text']
    _, _, data, _ = lay_out(rec, 'cards', {'size': 'A6'})
    image = list(pypdf.PdfReader(io.BytesIO(data)).pages[0]['/Resources']['/XObject'].values())[0].get_object()
    assert image['/ColorSpace'] == '/DeviceRGB' and '/SMask' not in image
    pixels = Image.frombytes('RGB', (300, 300), image.get_data())
    assert pixels.getpixel((10, 10)) == (0, 160, 0) and pixels.getpixel((290, 10)) == (255, 255, 255)


def test_gif_is_redrawn_as_png():
    buf = io.BytesIO()
    Image.new('P', (1000, 700), 3).save(buf, 'GIF')
    rec = R.read_bytes('flyer.gif', buf.getvalue())
    assert rec.image_type == 'png' and rec.image_bytes.startswith(b'\x89PNG') and rec.pages[0]['facts']['imgPx'] == [1000, 700]


def test_text_marks_are_centred_and_half_turns_are_applied():
    plan = M.test_sheet_plan('A4', True, 'short')
    mark = plan['sides'][0]['marks'][0]
    width = text_width('1 FRONT', 72, True)
    ops = mark_ops(mark, plan['sheet']['w'], plan['sheet']['h'], False)
    tm = [float(v) for v in ops[4].split()[:6]]
    assert tm[:4] == [1, 0, 0, 1] and tm[4] == pytest.approx(mark['x'] - width / 2, abs=0.01)
    turned = [float(v) for v in mark_ops(mark, plan['sheet']['w'], plan['sheet']['h'], True)[4].split()[:6]]
    assert turned[0] == pytest.approx(-1) and turned[4] == pytest.approx(plan['sheet']['w'] - mark['x'] + width / 2, abs=0.01)
    data = write_plan(plan, [], [], sides=[0, -1], turn_sides=True)
    out = pypdf.PdfReader(io.BytesIO(data))
    assert len(out.pages) == 2 and '1 FRONT' in out.pages[0].extract_text() and out.pages[1].extract_text() == ''
