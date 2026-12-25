"""Sniffing files, quick PDF facts, JPEG and PNG headers, safe text and the zip writer."""

import io
import struct
import zipfile
import zlib

import pytest
from PIL import Image

from conftest import AWKWARD, SAMPLES
from foldhere import model as M


@pytest.mark.parametrize('name, kind', [
    ('programme-saved-as-spreads.pdf', 'pdf'), ('handbook-locked.pdf', 'pdf'), ('quiz-flyer-with-bleed.pdf', 'pdf'),
    ('scanned-letter-sideways.pdf', 'pdf'), ('phone-photo-sideways.jpg', 'jpeg'), ('programme-cut-short.pdf', 'pdf'),
    ('not-really-a.pdf', 'html'),
])
def test_sniff_every_awkward_sample(name, kind):
    found = M.sniff((AWKWARD / name).read_bytes(), name)
    assert found['type'] == kind
    if kind == 'html':
        assert found['why'].startswith('This is a web page saved with a .pdf name')


def _png(size=(40, 30), dpi=None, mode='RGB'):
    buf = io.BytesIO()
    Image.new(mode, size, 'white').save(buf, 'PNG', **({'dpi': dpi} if dpi else {}))
    return buf.getvalue()


@pytest.mark.parametrize('data, name, kind', [
    (b'', 'x.pdf', 'empty'),
    (b'\x89PNG\r\n\x1a\n' + b'\0' * 40, 'a.png', 'png'),
    (b'GIF89a' + b'\0' * 20, 'a.gif', 'gif'),
    (b'RIFF\0\0\0\0WEBPVP8 ', 'a.webp', 'webp'),
    (b'\0\0\0\x18ftypheic\0\0', 'a.heic', 'heic'),
    (b'\0\0\0\x18ftypavif\0\0', 'a.avif', 'avif'),
    (b'\0\0\0\x18ftypmp42\0\0', 'a.mp4', 'video'),
    (b'PK\x03\x04....word/document.xml', 'letter.zip', 'docx'),
    (b'PK\x03\x04....ppt/slides/', 'deck.bin', 'pptx'),
    (b'PK\x03\x04....xl/workbook', 'sheet', 'xlsx'),
    (b'PK\x03\x04....other', 'bundle', 'zip'),
    (b'\xd0\xcf\x11\xe0\xa1\xb1', 'old.doc', 'ole'),
    (b'  \n{ "app": "Fold here", "kind": "print job" }', 'job.json', 'job'),
    (b'garbage', 'report.pdf', 'not-pdf'),
    (b'garbage', 'report.txt', 'unknown'),
    (b'junk before %PDF-1.7\n', 'odd.bin', 'pdf'),
    (b'\xef\xbb\xbf<!DOCTYPE html><title>Sign in</title>' + b' ' * 300 + b'<body>', 'expired.pdf', 'html'),
    (b'\xef\xbb\xbf{"app": "Fold here"}', 'job.json', 'job'),
])
def test_sniff_other_kinds(data, name, kind):
    assert M.sniff(data, name)['type'] == kind


def test_quick_facts():
    whole = M.pdf_quick_facts((SAMPLES / 'brackenford-programme.pdf').read_bytes())
    assert whole['hasEOF'] and whole['xrefOk'] and not whole['encrypted'] and whole['version'] == '1.4'
    cut = M.pdf_quick_facts((AWKWARD / 'programme-cut-short.pdf').read_bytes())
    assert cut['cutShort'] and not cut['xrefOk']
    assert M.pdf_quick_facts((AWKWARD / 'handbook-locked.pdf').read_bytes())['encrypted']
    # the word on its own, in a document's text, is not encryption
    assert not M.pdf_quick_facts(b'%PDF-1.4\n(see /Encrypt here)\n%%EOF')['encrypted']


def test_jpeg_info_reads_the_turning_note():
    info = M.jpeg_info((AWKWARD / 'phone-photo-sideways.jpg').read_bytes())
    assert (info['width'], info['height'], info['orientation'], info['dpi']) == (1200, 1600, 6, 72)
    assert not info['cmyk'] and not info['progressive']
    page = M.image_page(info['width'], info['height'], info['orientation'], info['dpi'])
    assert page['rotate'] == 90 and page['facts']['imgPx'] == [1600, 1200] and page['media'] == [0, 0, 1200, 1600]


def test_jpeg_info_big_endian_exif_and_dots_per_cm():
    exif = b'Exif\0\0' + b'MM\0\x2a\0\0\0\x08' + struct.pack('>H', 1) + struct.pack('>HHIHH', 0x0112, 3, 1, 8, 0) + b'\0\0\0\0'
    jfif = b'JFIF\0\x01\x01\x02' + struct.pack('>HH', 118, 118) + b'\0\0'
    sof = b'\x08' + struct.pack('>HH', 300, 400) + b'\x03'
    data = (b'\xff\xd8' + b'\xff\xe0' + struct.pack('>H', len(jfif) + 2) + jfif + b'\xff\xe1' + struct.pack('>H', len(exif) + 2) + exif +
            b'\xff\xc2' + struct.pack('>H', len(sof) + 2) + sof + b'\xff\xd9')
    info = M.jpeg_info(data)
    assert info == {'width': 400, 'height': 300, 'orientation': 8, 'dpi': 300, 'progressive': True, 'cmyk': False}


def test_png_info():
    info = M.png_info(_png((640, 480), dpi=(300, 300)))
    assert (info['width'], info['height'], info['dpi'], info['colorType']) == (640, 480, 300, 2)
    assert M.png_info(b'\x89PNG')['width'] == 0


def test_image_pages_use_a_believable_resolution_or_fit_a4():
    assert M.image_page(3000, 2000, 1, 300)['media'] == [0, 0, 720, 480]
    fitted = M.image_page(4000, 3000, 1, 72)        # 72 dpi would make it 1.4 m wide
    assert fitted['media'] == [0, 0, M.js_round(4000 * (595.28 / 3000), 3), 595.28]
    assert M.orientation_turn(3) == 180 and M.orientation_turn(9) == 0


def test_safe_text():
    assert M.safe_text('Caf\u00e9 \u2018quotes\u2019 \u201cdouble\u201d \u2013 \u2014 \u00a3') == 'Cafe \'quotes\' "double" - - ?'
    assert M.safe_text('\U0001f600') == '??' and M.safe_text(None) == '' and M.safe_text(0) == ''


def test_zip_store_is_a_valid_zip():
    entries = [{'name': 'one-booklet-A4.pdf', 'data': b'%PDF-1.4 one'}, {'name': 'caf\u00e9.pdf', 'data': b'two' * 1000}]
    data = M.zip_store(entries)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        assert z.namelist() == ['one-booklet-A4.pdf', 'caf_.pdf']
        assert z.read('caf_.pdf') == b'two' * 1000
        assert z.getinfo('one-booklet-A4.pdf').date_time == (2026, 12, 25, 12, 0, 0)
    assert M.crc32(b'123456789') == 0xcbf43926 == zlib.crc32(b'123456789')
