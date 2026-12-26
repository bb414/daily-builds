"""Tests for the Python companion: the model, the zip rescue, encodings, awkward files and every command.

Run from the repository root:  python -m unittest discover -s tests
"""

import contextlib
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from unittest import mock
from xml.dom import minidom

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))

from pocket_edition import build_epub, open_file, read_pdf_pages, send_plan  # noqa: E402
from pocket_edition import cli, cover, pdf  # noqa: E402
from pocket_edition.cli import REPO_FIXTURES, summary_books  # noqa: E402
from pocket_edition.book import author_sort, count_words, nice_case, smart_quotes, split_authors, title_from_file_name  # noqa: E402
from pocket_edition.core import decode_unknown, inflate_raw, normalise_encoding_name, read_zip, write_zip  # noqa: E402
from pocket_edition.markup import clean_css, el, parse_markup, sanitize_nodes, serialize, tx  # noqa: E402
from pocket_edition.write import CSV_COLUMNS, book_to_text, kobo_spans  # noqa: E402

SAMPLES = os.path.join(ROOT, 'samples')
SAMPLE_FILES = sorted(os.listdir(SAMPLES))
CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
             '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
WORDS = 'The tide came in over the flats and the birds rose all at once, wheeling towards the dunes. '
UNREADABLE_SAMPLES = {'shop-locked.epub', 'scanned-letter.pdf'}
# the samples the companion can make e-books from: every one, less the locked EPUB, the scan, and the two-column PDF without pypdf
MADE_FROM_SAMPLES = len(SAMPLE_FILES) - len(UNREADABLE_SAMPLES) - (0 if pdf.have_pypdf() else 1)


def sample(name):
    with open(os.path.join(SAMPLES, name), 'rb') as f:
        return f.read()


def zip_bytes(entries):
    """A zip of (name, data, stored?) entries, in that order."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w') as z:
        for name, data, *stored in entries:
            info = zipfile.ZipInfo(name, (2026, 1, 2, 3, 4, 6))
            info.compress_type = zipfile.ZIP_STORED if stored and stored[0] else zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return bio.getvalue()


def small_epub(title='Small Book', chapters=3, author='Ann Writer', names=None, head=''):
    """A tidy little EPUB 3, for tests that need one."""
    names = names or ['ch%d.xhtml' % (i + 1) for i in range(chapters)]
    manifest = ''.join('<item id="c%d" href="%s" media-type="application/xhtml+xml"/>' % (i, n) for i, n in enumerate(names))
    spine = ''.join('<itemref idref="c%d"/>' % i for i in range(len(names)))
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata '
           'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">urn:x:%s</dc:identifier><dc:title>%s</dc:title>'
           '<dc:creator>%s</dc:creator><dc:language>en</dc:language></metadata><manifest>%s</manifest><spine>%s</spine></package>'
           % (title, title, author, manifest, spine))
    pages = [('OEBPS/' + n, '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title>%s</head><body><h1>Chapter %d</h1><p>%s</p></body></html>'
              % (head, i + 1, WORDS * 5)) for i, n in enumerate(names)]
    return zip_bytes([('mimetype', 'application/epub+zip', True), ('META-INF/container.xml', CONTAINER), ('OEBPS/content.opf', opf)] + pages)


def locked_pdf(password='secret'):
    """The two-column sample, locked with a password (RC4, which pypdf unlocks without other packages)."""
    import pypdf
    w = pypdf.PdfWriter(clone_from=os.path.join(SAMPLES, 'two-column-article.pdf'))
    w.encrypt(password, algorithm='RC4-128')
    bio = io.BytesIO()
    w.write(bio)
    return bio.getvalue()


def form_pdf():
    """A hand-made PDF with text on the page and more text inside a form drawn on it."""
    font = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'
    form_text = b'BT /F1 10 Tf 1 0 0 1 5 5 Tm (Inside the form, a sentence of its own.) Tj ET'
    page_text = b'BT /F1 12 Tf 1 0 0 1 72 700 Tm (Text on the page, written as an ordinary line.) Tj ET q 1 0 0 1 100 500 cm /X1 Do Q'
    objs = [font, b'<< /Type /XObject /Subtype /Form /BBox [0 0 300 50] /Resources << /Font << /F1 1 0 R >> >> /Length %d >>\nstream\n%s\nendstream'
            % (len(form_text), form_text), b'<< /Length %d >>\nstream\n%s\nendstream' % (len(page_text), page_text),
            b'<< /Type /Page /Parent 5 0 R /MediaBox [0 0 595 842] /Contents 3 0 R /Resources << /Font << /F1 1 0 R >> /XObject << /X1 2 0 R >> >> >>',
            b'<< /Type /Pages /Kids [4 0 R] /Count 1 >>', b'<< /Type /Catalog /Pages 5 0 R >>']
    out, offsets = b'%PDF-1.4\n', []
    for i, o in enumerate(objs):
        offsets.append(len(out))
        out += b'%d 0 obj\n%s\nendobj\n' % (i + 1, o)
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offsets)
    return out + b'trailer\n<< /Size %d /Root 6 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)


def epubcheck_jar():
    """The epubcheck jar, from EPUBCHECK_JAR or the epubcheck package, when java is there to run it."""
    if not shutil.which('java'):
        return None
    jar = os.environ.get('EPUBCHECK_JAR')
    if not jar:
        try:
            import epubcheck
            jar = os.path.join(os.path.dirname(epubcheck.__file__), 'epubcheck.jar')
        except ImportError:
            return None
    return jar if os.path.isfile(jar) else None


def run(*argv, env=None):
    """Run a command; returns (exit status, what it printed, what it complained of)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.dict(os.environ, env or {}):
        status = cli.main([str(a) for a in argv])
    return status, out.getvalue(), err.getvalue()


class EpubChecks:
    """Every EPUB written must be a valid zip, mimetype first and stored, and every XML file well formed."""

    def assertGoodEpub(self, data, kepub=False):
        self.assertEqual(data[30:38], b'mimetype')
        self.assertEqual(data[38:58], b'application/epub+zip')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
            first = z.infolist()[0]
            self.assertEqual((first.filename, first.compress_type), ('mimetype', zipfile.ZIP_STORED))
            names = z.namelist()
            for name in names:
                if name.endswith(('.xhtml', '.opf', '.ncx', '.xml')):
                    minidom.parseString(z.read(name))
            opf = minidom.parseString(z.read('OEBPS/content.opf'))
            for item in opf.getElementsByTagName('item'):
                self.assertIn('OEBPS/' + item.getAttribute('href'), names)
            if kepub:
                self.assertTrue(any(b'koboSpan' in z.read(n) for n in names if n.startswith('OEBPS/Text/ch')))
            return z.namelist()


class SampleTests(EpubChecks, unittest.TestCase):
    def test_every_sample_reads_and_makes_good_epubs(self):
        for name in SAMPLE_FILES:
            with self.subTest(file=name):
                books = summary_books(os.path.join(SAMPLES, name), REPO_FIXTURES)
                self.assertTrue(books)
                for b in books:
                    if name in UNREADABLE_SAMPLES:
                        self.assertTrue(b.unreadable)
                        self.assertEqual(bool(b.locked), name == 'shop-locked.epub')
                        continue
                    self.assertFalse(b.unreadable, b.unreadable)
                    self.assertTrue(b.chapters and b.meta['title'] and b.meta['language'] and b.meta['identifier'])
                    self.assertGoodEpub(build_epub(b).bytes)
                    self.assertGoodEpub(build_epub(b, kepub=True).bytes, kepub=True)

    def test_what_is_found_in_the_samples(self):
        b = open_file(sample('kindle-said-no.epub'), 'kindle-said-no.epub')[0]
        codes = [i['code'] for i in b.issues]
        for code in ('backslashes', 'mimetype', 'media-types', 'entities', 'malformed', 'case', 'no-language'):
            self.assertIn(code, codes)
        self.assertEqual(b.meta['title'], 'Low Tide at Saltmarsh')
        txt = open_file(sample('povidka-cp1250.txt'), 'povidka-cp1250.txt')[0]
        self.assertEqual((txt.encoding, txt.meta['language']), ('windows-1250', 'cs'))
        self.assertEqual([c.title for c in txt.chapters], ['Kapitola 1', 'Kapitola 2', 'Kapitola 3'])
        fb2 = open_file(sample('ridge-notes.fb2'), 'ridge-notes.fb2')[0]
        self.assertEqual((fb2.meta['series'], fb2.meta['seriesIndex']), ('Walking Slovakia', '2'))
        mobi = open_file(sample('old-favourite.mobi'), 'old-favourite.mobi')[0]
        self.assertEqual(mobi.meta['authors'][0]['sort'], 'Pell, Rowan')
        cut = open_file(sample('cut-short.epub'), 'cut-short.epub')[0]
        self.assertEqual(cut.issues[0]['code'], 'cut-short')


class EncodingTests(unittest.TestCase):
    RU = 'Глава первая. Он пошёл домой и сказал, что это было не так. Она не знала, как это всё было.'

    def test_guesses_eight_bit_encodings_from_the_letters(self):
        cases = [('Žluťoučký kůň úpěl ďábelské ódy. Příliš žluťoučký kůň.', 'cp1250', 'windows-1250', 'cs'),
                 (self.RU, 'cp1251', 'windows-1251', 'ru'), (self.RU, 'koi8_r', 'koi8-r', 'ru'),
                 ('Der Bär und die Katze schlafen gemütlich im Häuschen; Grüße!', 'cp1252', 'windows-1252', 'de')]
        for text, codec, want, lang in cases:
            with self.subTest(codec=codec):
                got = decode_unknown(text.encode(codec))
                self.assertEqual((got['encoding'], got['text'], got['lang']), (want, text, lang))

    def test_marks_and_utf16(self):
        self.assertEqual(decode_unknown('\ufeffcafé'.encode('utf-8'))['text'], 'café')
        self.assertEqual(decode_unknown(b'\xff\xfe' + 'ahoj'.encode('utf-16-le'))['encoding'], 'utf-16le')
        bare = decode_unknown('Hello there, plain words'.encode('utf-16-be'))
        self.assertEqual((bare['encoding'], bare['text']), ('utf-16be', 'Hello there, plain words'))
        self.assertEqual(decode_unknown('naïve'.encode('utf-8'))['why'], 'reads cleanly as UTF-8')

    def test_declared_names(self):
        self.assertEqual(normalise_encoding_name('Latin1'), 'windows-1252')
        self.assertEqual(normalise_encoding_name('CP1250'), 'windows-1250')
        self.assertEqual(normalise_encoding_name('x-UTF-16BE'), 'utf-16be')
        self.assertIsNone(normalise_encoding_name('no-such-thing'))
        self.assertEqual(decode_unknown(b'caf\xe9', 'iso-8859-2')['why'], 'the file says it is iso-8859-2')

    def test_windows_1252_keeps_unassigned_bytes(self):
        self.assertEqual(decode_unknown(b'\x81\x93x\x94', 'windows-1252')['text'], '\x81\u201cx\u201d')

    def test_text_files_say_how_they_were_read(self):
        b = open_file('Kapitel 1\n\nDer "Hund" und die Katze schlafen gemütlich im Häuschen; Grüße!\n'.encode('cp1252'), 'hund.txt')[0]
        self.assertEqual(b.issues[0]['title'], 'Read as Windows-1252')
        self.assertIn('\u201eHund\u201c', book_to_text(b))


class ZipTests(EpubChecks, unittest.TestCase):
    def test_rescue_walks_local_headers_when_the_directory_is_gone(self):
        good = small_epub()
        cut = good[:good.rfind(b'PK\x01\x02') - 3]
        z = read_zip(cut)
        self.assertTrue(z.damaged)
        self.assertEqual([e.name for e in z.entries][:3], ['mimetype', 'META-INF/container.xml', 'OEBPS/content.opf'])
        self.assertTrue(all(e.rescued for e in z.entries))
        b = open_file(cut, 'cut.epub')[0]
        self.assertEqual(b.issues[0]['code'], 'cut-short')
        self.assertEqual(len(b.chapters), 3)
        self.assertGoodEpub(build_epub(b).bytes)

    def test_rescue_finds_the_end_of_streamed_entries(self):
        bio = io.BytesIO()
        with zipfile.ZipFile(bio, 'w') as z:
            z.writestr(zipfile.ZipInfo('mimetype'), 'application/epub+zip')
            for name in ('a.txt', 'b.txt'):
                with z.open(zipfile.ZipInfo(name), 'w') as w:  # sizes after the data
                    w.write((name * 400).encode())
        data = bio.getvalue()
        z = read_zip(data[:data.rfind(b'PK\x01\x02')])
        self.assertTrue(z.damaged)
        self.assertEqual(z.entries[2].read()['data'], b'b.txt' * 400)

    def test_cut_short_inflate_keeps_what_was_there(self):
        raw = zlib.compressobj(9, zlib.DEFLATED, -15)
        text = ' '.join(str(i * i) for i in range(3000)).encode()
        packed = raw.compress(text) + raw.flush()
        out, _, complete = inflate_raw(packed[:len(packed) // 2])
        self.assertFalse(complete)
        self.assertTrue(text.startswith(out) and len(out) > 100)

    def test_backslashes_cp437_and_glued_zips(self):
        good = small_epub()
        slashed = good.replace(b'META-INF/container.xml', b'META-INF\\container.xml')
        self.assertIn('backslashes', [i['code'] for i in open_file(slashed, 'x.epub')[0].issues])
        dos_name = zip_bytes([('cafe.txt', 'x')]).replace(b'cafe.txt', b'caf\x82.txt')  # an old Windows zip: CP437, no UTF-8 flag
        self.assertEqual(read_zip(dos_name).entries[0].name, 'caf\u00e9.txt')
        glued = b'#!junk' * 40 + good  # as a self-extracting archive is
        z = read_zip(glued)
        self.assertEqual((z.notes[0]['code'], z.damaged), ('zip-shifted', False))
        self.assertEqual(z.entries[0].read(), {'data': b'application/epub+zip', 'complete': True})

    def test_written_zips(self):
        data = write_zip([{'name': 'mimetype', 'data': 'application/epub+zip', 'store': True}, {'name': 'a/b.txt', 'data': 'x' * 500},
                          {'name': 'ž.txt', 'data': b'\x00\x01'}])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('a/b.txt'), b'x' * 500)
            self.assertEqual(z.getinfo('a/b.txt').compress_type, zipfile.ZIP_DEFLATED)
            self.assertEqual(z.read('ž.txt'), b'\x00\x01')


class AwkwardFileTests(unittest.TestCase):
    def unreadable(self, data, name):
        books = open_file(data, name)
        self.assertEqual(len(books), 1)
        self.assertTrue(books[0].unreadable)
        return books[0].unreadable

    def test_empty_malformed_and_wrong_files_say_why(self):
        self.assertIn('The file is empty', self.unreadable(b'', 'nothing.epub'))
        self.assertIn('does not look like a book', self.unreadable(bytes(range(256)) * 8, 'noise.bin'))
        self.assertIn('not a zip file', self.unreadable(b'PK' + bytes(300), 'broken.epub'))
        self.assertIn('too short', self.unreadable(bytes(60) + b'BOOKMOBI' + bytes(10), 'tiny.mobi'))
        self.assertIn('not a Mobipocket', self.unreadable(bytes(60) + b'BOOKMOBI' + bytes(100), 'fake.mobi'))
        self.assertIn('locked with a password', self.unreadable(zip_bytes([('mimetype', 'application/vnd.oasis.opendocument.text', True),
                                                                          ('META-INF/manifest.xml', '<m><encryption-data/></m>'),
                                                                          ('content.xml', '<x/>')]), 'locked.odt'))
        self.assertIn('content.xml is missing', self.unreadable(zip_bytes([('mimetype', 'application/vnd.oasis.opendocument.text', True)]),
                                                                'empty.odt'))
        self.assertIn('old-style Word', self.unreadable(b'\xd0\xcf\x11\xe0' + bytes(100), 'old.doc'))
        self.assertIn('compressed (.gz)', self.unreadable(b'\x1f\x8b\x08' + bytes(20), 'a.gz'))
        self.assertIn('password', self.unreadable(zip_bytes([('word/document.xml', '<w/>'), ('EncryptionInfo', 'x')]), 'locked.docx'))
        self.assertIn('no document.xml', self.unreadable(zip_bytes([('word/document.xml', '')]), 'empty.docx'))
        self.assertIn('FictionBook', self.unreadable(b'<?xml version="1.0"?><x/>', 'x.fb2'))
        self.assertIn('no web page', self.unreadable(b'MIME-Version: 1.0\r\nContent-Type: multipart/related; boundary="b"\r\n\r\n--b--', 'a.mht'))
        self.assertIn('Nothing inside this zip', self.unreadable(zip_bytes([('a.dat', 'x')]), 'bundle.zip'))
        self.assertIn('No readable text', self.unreadable(b'   \n\n  ', 'blank.txt'))

    def test_wrong_extensions_are_read_as_what_they_are(self):
        b = open_file(small_epub(), 'really-a-book.txt')[0]
        self.assertEqual(b.format, 'epub')
        self.assertEqual(b.issues[-1]['title'], 'Named .txt but really EPUB')
        t = open_file(b'Plain words pretending to be an e-book, with enough of them to read.\n', 'pretend.epub')[0]
        self.assertEqual((t.format, t.issues[-1]['code']), ('txt', 'misnamed'))

    def test_deep_nesting_and_zips_of_books(self):
        deep = b'<html><body>' + b'<div>' * 3000 + b'<p>Deep text.</p>' + b'</div>' * 3000 + b'</body></html>'
        self.assertEqual(book_to_text(open_file(deep, 'deep.html')[0]).split('\n')[-2], 'Deep text.')
        bundle = zip_bytes([('one.txt', 'One\n\nThe first text, with a few words.\n'), ('__MACOSX/._one.txt', 'x'), ('inner/book.epub', small_epub())])
        books = open_file(bundle, 'bundle.zip')
        self.assertEqual([b.format for b in books], ['txt', 'epub'])
        self.assertTrue(all(b.from_zip == 'bundle.zip' for b in books))


class ModelTests(unittest.TestCase):
    def test_names_titles_and_words(self):
        # particles follow the given names, as library catalogues file them
        self.assertEqual(author_sort('Ludwig van Beethoven'), 'Beethoven, Ludwig van')
        self.assertEqual(author_sort('Anna van der Berg'), 'Berg, Anna van der')
        self.assertEqual(author_sort('Martin Luther King Jr.'), 'King, Martin Luther, Jr.')
        self.assertEqual(author_sort('Westbrook Debating Union'), 'Westbrook Debating Union')
        self.assertEqual(split_authors('Ann One; Bob Two and Cy Three & Unknown'), ['Ann One', 'Bob Two', 'Cy Three'])
        self.assertEqual(title_from_file_name('my_great-novel_FINAL_v2.docx'), 'My great novel')
        self.assertEqual(nice_case('THE OLD MAN AND THE SEA'), 'The Old Man and the Sea')
        self.assertEqual(count_words("It's a well-known fact \u2014 isn\u2019t it? 42 times."), 8)

    def test_smart_quotes_by_language(self):
        for lang, want in (('en', '\u201cHi,\u201d it\u2019s'), ('cs', '\u201eHi,\u201c it\u2019s'), ('fr', '\u00abHi,\u00bb it\u2019s')):
            p = el('p', {}, [tx('"Hi," it\'s')])
            smart_quotes([p], lang)
            self.assertEqual(p.c[0].v, want)

    def test_sanitising_and_styles(self):
        root = parse_markup('<p class="x" style="font-style:italic">a<script>bad()</script><span>b</span></p><font>c</font>', html=True).root
        self.assertEqual(serialize(sanitize_nodes(root.c, {})), '<p><em>ab</em></p>c')
        css = clean_css('p { font-family: Arial; text-indent: 1em; color: #333 } @font-face { src: url(a.otf) }')
        self.assertEqual(css['css'], 'p { text-indent: 1em; }\n')
        self.assertEqual(sorted(css['removed']), ['embedded typefaces', 'forced typefaces',
                                                  'text and background colours that vanish on a black-and-white screen'])

    def test_kobo_spans_and_send_plan(self):
        p = el('p', {}, [tx('One. Two! Three')])
        kobo_spans([p])
        self.assertEqual([k.a['id'] for k in p.c], ['kobo.1.1', 'kobo.1.2', 'kobo.1.3'])
        mb = 1048576
        plan = send_plan([{'name': n, 'size': s} for n, s in [('a', 60 * mb), ('b', 300 * mb), ('c', 30 * mb), ('d', 30 * mb)]]
                         + [{'name': 'x%d' % i, 'size': 1000} for i in range(30)], 'kindle')
        self.assertEqual(([o['name'] for o in plan['web']], [o['name'] for o in plan['tooBig']]), (['a'], ['b']))
        self.assertEqual([len(m['files']) for m in plan['emails']], [25, 7])
        self.assertTrue(all(m['bytes'] <= 50 * mb for m in plan['emails']))


class FixedInBothTests(EpubChecks, unittest.TestCase):
    """Faults found in the browser's model while porting it, mended there and here."""

    def test_names_and_headings(self):
        text = 'Nadpis\n\nГлава 1\n\nОн пошёл домой. И она тоже пошла домой и всё было хорошо.\n\nČasť 2\n\nText.\n'.encode()
        self.assertEqual([c.title for c in open_file(text, 'r.txt')[0].chapters], ['Глава 1', 'Časť 2'])
        long_first = b'A first paragraph that runs on for well over seventy characters, so it is never taken for a title.\n'
        self.assertEqual(open_file(long_first, '___.txt')[0].meta['title'], 'Untitled')
        self.assertEqual(author_sort('Nakladatelstv\u00ed Host s.r.o.'), 'Nakladatelstv\u00ed Host s.r.o.')
        self.assertEqual(author_sort('Smith Jr.'), 'Smith Jr.')
        self.assertEqual(title_from_file_name('Smith - My Book.txt'), 'Smith - My Book')

    def test_markdown_line_with_a_line_separator(self):
        b = open_file('# Title\u2028more\n\nSome text here.\n'.encode(), 'odd.md')[0]
        self.assertIn('Title\u2028more', book_to_text(b))

    def test_word_fields_and_odd_tag_names(self):
        w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        runs = ('<w:r><w:t>Index</w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> XE "term" </w:instrText></w:r>'
                '<w:r><w:fldChar w:fldCharType="end"/></w:r><w:r><w:t xml:space="preserve"> words after it</w:t></w:r>')
        doc = zip_bytes([('word/document.xml', '<w:document %s><w:body><w:p>%s</w:p></w:body></w:document>' % (w, runs))])
        self.assertIn('Index words after it', book_to_text(open_file(doc, 'fields.docx')[0]))
        page = b'<html><body><constructor>odd</constructor><p constructor="x">Words here and more.</p></body></html>'
        self.assertFalse(open_file(page, 'odd.html')[0].unreadable)

    def test_kobo_punctuation_styles_and_contents(self):
        p = el('p', {}, [el('em', {}, [tx('Stop')]), tx('. Then he left.')])
        kobo_spans([p])
        self.assertIn('>. </span>', serialize(p))
        para = 'The committee met and agreed that the boat shed would be painted before the spring, whatever the weather. '
        md = ('# One\n\n' + ''.join('## Part %d\n\n%s\n\n' % (k, para * 20) for k in range(3))) * 2
        b = open_file(md.encode(), 'long.md')[0]
        navs = [zipfile.ZipFile(io.BytesIO(build_epub(b).bytes)).read('OEBPS/nav.xhtml') for _ in range(2)]
        self.assertEqual(navs[0], navs[1])
        self.assertIn(b'#sec1-1', navs[0])

    def test_inline_styles_and_glued_zips(self):
        book = small_epub(head='<style>p { text-indent: 2em }</style>')
        self.assertIn('text-indent: 2em', open_file(book, 'styled.epub')[0].styles[0]['clean'])
        glued = open_file(b'#!junk' * 40 + small_epub(), 'glued.epub')[0]
        self.assertEqual((glued.format, len(glued.chapters)), ('epub', 3))


class PdfTests(EpubChecks, unittest.TestCase):
    ARTICLE = os.path.join(SAMPLES, 'two-column-article.pdf')
    RUNNING_HEADS = ('Northfield Small Business Unit', 'Working Paper 14', 'Okafor and Lindqvist \u00b7')

    def assertArticle(self, b):
        self.assertFalse(b.unreadable, b.unreadable)
        self.assertEqual(b.meta['title'], 'Why AI pilots stall in small firms')
        self.assertEqual([a['name'] for a in b.meta['authors']], ['Ruth Okafor', 'Johan Lindqvist'])
        body = book_to_text(b)
        for head in self.RUNNING_HEADS:
            self.assertNotIn(head, body)
        self.assertIn('accountancy', body)
        self.assertNotIn('accoun-', body)
        self.assertGoodEpub(build_epub(b).bytes)

    def test_reflow_from_saved_pdfjs_output(self):
        with open(os.path.join(REPO_FIXTURES, 'two-column-article.items.json'), encoding='utf-8') as f:
            saved = json.load(f)
        b = read_pdf_pages(saved['pages'], 'two-column-article.pdf', {'info': saved['info']})
        self.assertArticle(b)
        self.assertEqual([i['code'] for i in b.issues][:2], ['pdf-junk-title', 'pdf-reflow'])
        self.assertIn('epub:type="noteref"', serialize(b.chapters[0].nodes))
        scan = summary_books(os.path.join(SAMPLES, 'scanned-letter.pdf'), REPO_FIXTURES)[0]
        self.assertIn('text recognition (OCR)', scan.unreadable)

    def test_without_pypdf_pdfs_say_what_to_do(self):
        with mock.patch.object(pdf, 'pypdf', None):
            b = open_file(sample('two-column-article.pdf'), 'two-column-article.pdf')[0]
        self.assertEqual(b.unreadable, pdf.NO_PYPDF)

    @unittest.skipUnless(pdf.have_pypdf(), 'pypdf is not installed')
    def test_with_pypdf(self):
        self.assertArticle(open_file(sample('two-column-article.pdf'), 'two-column-article.pdf')[0])
        scan = open_file(sample('scanned-letter.pdf'), 'scanned-letter.pdf')[0]
        self.assertIn('text recognition (OCR)', scan.unreadable)
        self.assertIn('damaged', open_file(b'%PDF-1.4\n%nothing more', 'broken.pdf')[0].unreadable)
        form = open_file(form_pdf(), 'form.pdf')[0]
        self.assertEqual(book_to_text(form).count('Inside the form'), 1)

    @unittest.skipUnless(pdf.have_pypdf(), 'pypdf is not installed')
    def test_locked_pdfs(self):
        locked = locked_pdf()
        self.assertEqual(open_file(locked, 'locked.pdf')[0].unreadable, pdf.LOCKED)
        self.assertEqual(open_file(locked, 'locked.pdf', password='wrong')[0].unreadable, pdf.WRONG_PASSWORD)
        b = open_file(locked, 'locked.pdf', password='secret')[0]
        self.assertEqual(b.issues[0]['code'], 'pdf-password')
        self.assertArticle(b)
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'locked.pdf'), 'wb') as f:
                f.write(locked)
            self.assertEqual(run('make', os.path.join(tmp, 'locked.pdf'), '--out', os.path.join(tmp, 'out'))[0], 1)
            status, out, _ = run('make', os.path.join(tmp, 'locked.pdf'), '--out', os.path.join(tmp, 'out'), '--password', 'secret')
            self.assertEqual(status, 0)
            self.assertIn('Okafor - Why AI pilots stall in small firms.epub', out)


@unittest.skipUnless(epubcheck_jar(), 'java and an epubcheck jar (EPUBCHECK_JAR, or the epubcheck package) are needed')
class EpubcheckTests(unittest.TestCase):
    def test_every_sample_passes_epubcheck(self):
        tmp = tempfile.mkdtemp(prefix='pocket-epubcheck-')
        self.addCleanup(shutil.rmtree, tmp)
        jobs = []
        for name in SAMPLE_FILES:
            for b in summary_books(os.path.join(SAMPLES, name), REPO_FIXTURES):
                if b.unreadable:
                    continue
                cover.prepare(b)
                # every reader, and for the books with pictures every picture setting as well
                runs = [('kindle', 'reader'), ('kobo', 'reader')] + ([('kindle', p) for p in ('keep', 'small', 'grey')] if b.resources else [])
                for device, pictures in runs:
                    target = os.path.join(tmp, '%s-%s-%s.epub' % (name.replace('.', '-'), device, pictures))  # plain names: java and file names
                    with open(target, 'wb') as f:
                        f.write(cli.make_one(b, device, pictures).bytes)
                    jobs.append(target)

        def check(target):
            subprocess.run(['java', '-XX:TieredStopAtLevel=1', '-XX:+UseSerialGC', '-jar', epubcheck_jar(), target, '--json', target + '.json'],
                           capture_output=True, timeout=600)
            with open(target + '.json', encoding='utf-8') as f:
                found = json.load(f)
            return os.path.basename(target), [(m['severity'], m['ID'], m['message']) for m in found['messages']]
        with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as pool:
            for name, messages in pool.map(check, jobs):
                with self.subTest(epub=name):
                    self.assertEqual(messages, [])


class CommandTests(EpubChecks, unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pocket-test-')
        self.addCleanup(shutil.rmtree, self.tmp)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def put(self, rel, data):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode('utf-8'))
        return self.path(rel)

    def library(self):
        for name in SAMPLE_FILES:
            self.put('in/' + name, sample(name))
        self.put('in/sub/deeper/notes.md', '# Notes\n\nSome "quoted" words.\n')
        self.put('in/sub/empty.txt', b'')
        self.put('in/.hidden.txt', 'never read')
        return self.path('in')

    def made_files(self, folder):
        return sorted(os.path.relpath(os.path.join(r, f), folder) for r, _, fs in os.walk(folder) for f in fs)

    def test_summary(self):
        status, out, _ = run('summary', os.path.join(SAMPLES, 'ridge-notes.fb2'), os.path.join(SAMPLES, 'shop-locked.epub'))
        self.assertEqual(status, 0)
        found = json.loads(out)
        self.assertEqual(list(found[0]), ['file', 'format', 'unreadable', 'locked', 'title', 'authors', 'language', 'series', 'seriesIndex',
                                          'cover', 'chapters', 'issues', 'pictures', 'text'])
        self.assertEqual(found[0]['authors'], [['Zuzana Hrabovská', 'Hrabovská, Zuzana']])
        self.assertEqual((found[1]['locked'], found[1]['text']), (True, ''))

    def test_check_folders_report_and_catalogue(self):
        status, out, _ = run('check', self.library(), '--report', self.path('r.html'), '--csv', self.path('c.csv'))
        self.assertEqual(status, 1)
        lines = out.splitlines()
        self.assertEqual(len(lines), len(SAMPLE_FILES) + 2 + 3)  # one a file, a total, and a line each for the report and catalogue
        self.assertIn('[mend  ] kindle-said-no.epub: EPUB, "Low Tide at Saltmarsh" by Hester Quayle. Would be turned away:', out)
        self.assertIn('[cannot] sub/empty.txt: cannot be made: The file is empty', out)
        self.assertNotIn('hidden', out)
        with open(self.path('r.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertTrue(page.startswith('<!DOCTYPE html>') and 'Low Tide at Saltmarsh' in page and '<script' not in page)
        with open(self.path('c.csv'), encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], CSV_COLUMNS)
        self.assertEqual(len(rows), len(SAMPLE_FILES) + 3)
        self.assertIn('sub/deeper/notes.md', [r[0] for r in rows])
        clean = run('check', os.path.join(SAMPLES, 'old-favourite.mobi'), os.path.join(SAMPLES, 'ridge-notes.fb2'))
        self.assertEqual(clean[0], 0)

    def test_make_keeps_folders_writes_notes_and_skips_what_is_made(self):
        src = self.library()
        status, out, _ = run('make', src, '--out', self.path('out'), '--notes')
        self.assertEqual(status, 1)  # the locked book and the empty file cannot be made
        made = self.made_files(self.path('out'))
        self.assertIn('sub/deeper/Notes.epub', made)
        self.assertIn('sub/deeper/Notes - what was mended.txt', made)
        self.assertIn('.pocket-edition-made.json', made)
        epubs = [m for m in made if m.endswith('.epub')]
        self.assertEqual(len(epubs), MADE_FROM_SAMPLES + 1)
        for m in epubs:
            with open(self.path('out', m), 'rb') as f:
                self.assertGoodEpub(f.read())
        with open(self.path('out', 'Quayle - Low Tide at Saltmarsh - what was mended.txt'), encoding='utf-8-sig') as f:
            self.assertIn('WOULD BE TURNED AWAY', f.read())
        again = run('make', src, '--out', self.path('out'), '--notes')[1]
        self.assertEqual(again.count('[same  ]'), MADE_FROM_SAMPLES + 1)
        self.assertIn('0 books made, %d already made' % (MADE_FROM_SAMPLES + 1), again)
        self.put('in/sub/deeper/notes.md', '# Notes\n\nChanged words.\n')
        self.assertIn('[made  ] sub/deeper/notes.md', run('make', src, '--out', self.path('out'))[1])
        self.assertIn('%d books made' % (MADE_FROM_SAMPLES + 1), run('make', src, '--out', self.path('out'), '--force')[1])
        self.assertEqual(self.made_files(self.path('out')), made)

    def test_make_for_kobo(self):
        run('make', os.path.join(SAMPLES, 'seminar-questions.md'), '--out', self.path('kobo'), '--device', 'kobo')
        with open(self.path('kobo', 'Seminar questions, week 7.kepub.epub'), 'rb') as f:
            self.assertGoodEpub(f.read(), kepub=True)

    def test_covers_with_and_without_pillow(self):
        b = open_file(sample('seminar-questions.md'), 'seminar-questions.md')[0]
        if cover.have_pillow():
            names = self.assertGoodEpub(cli.make_one(b, 'kindle').bytes)
            self.assertIn('OEBPS/Images/cover.jpg', names)
        with mock.patch.object(cover, 'Image', None):
            names = self.assertGoodEpub(cli.make_one(b, 'kindle').bytes)
            self.assertNotIn('OEBPS/Images/cover.jpg', names)
            self.assertIsNone(cover.draw_cover(b))

    def test_details_template_and_apply(self):
        src = self.library()
        status, _, _ = run('details', '--template', self.path('d.csv'), src)
        self.assertEqual(status, 0)
        with open(self.path('d.csv'), encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), MADE_FROM_SAMPLES + 1)
        for r in rows:
            if r['File'].endswith('lecture-notes.docx'):
                r.update({'Authors': 'Dr Jane Lecturer', 'Series': 'Economics notes', 'Number': '7', 'Title': ''})
        rows = [r for r in rows if r['File'].endswith(('lecture-notes.docx', 'kindle-said-no.epub'))]
        with open(self.path('e.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        status, out, _ = run('details', '--apply', self.path('e.csv'), '--out', self.path('made'))
        self.assertEqual(status, 0)
        made = [m for m in self.made_files(self.path('made')) if m.endswith('.epub')]
        self.assertEqual(len(made), 2)
        for m in made:
            with open(self.path('made', m), 'rb') as f:
                self.assertGoodEpub(f.read())
        target = next(m for m in made if 'Lecturer' in m)
        with zipfile.ZipFile(self.path('made', target)) as z:
            opf = z.read('OEBPS/content.opf').decode()
        self.assertIn('<dc:creator id="creator1">Dr Jane Lecturer</dc:creator>', opf)
        self.assertIn('<meta name="calibre:series_index" content="7"/>', opf)
        self.assertIn('<dc:title id="title">Pricing under uncertainty</dc:title>', opf)
        self.assertEqual(run('details', '--apply', self.path('e.csv'))[0], 2)

    def test_bind(self):
        files = [os.path.join(SAMPLES, n) for n in ('ridge-notes.fb2', 'seminar-questions.md', 'shop-locked.epub')]
        status, out, err = run('bind', *files, '--title', 'Week 7 pack', '--author', 'Course Team', '--out', self.path('pack.epub'))
        self.assertEqual(status, 0)
        self.assertIn('Bound 2 books', out)
        self.assertIn('shop-locked.epub', err)
        with open(self.path('pack.epub'), 'rb') as f:
            data = f.read()
        self.assertGoodEpub(data)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            nav = z.read('OEBPS/nav.xhtml').decode()
            opf = z.read('OEBPS/content.opf').decode()
        self.assertIn('>Ridge Notes</a><ol>', nav)
        self.assertIn('Seminar questions, week 7', nav)
        self.assertIn('Course Team', opf)

    def kindle_files(self, n=3):
        for i in range(n):
            self.put('send/book%02d.epub' % i, small_epub('Book %d' % i))
        self.put('send/other.kepub.epub', small_epub())
        return self.path('send')

    def test_kindle_dry_run_sends_nothing(self):
        folder = self.kindle_files(30)
        with mock.patch('smtplib.SMTP') as smtp:
            status, out, _ = run('kindle', folder, '--to', 'me@kindle.com', '--sender', 'me@example.org', '--smtp', 'mail.example.org', '--dry-run')
        self.assertEqual(status, 0)
        smtp.assert_not_called()
        self.assertIn('Email 1 of 2: 25 books', out)
        self.assertIn('Email 2 of 2: 5 books', out)
        self.assertNotIn('kepub', out)
        self.assertFalse(os.path.exists(os.path.join(folder, cli.SENT_LOG)))

    def test_kindle_sends_in_batches_and_remembers(self):
        folder = self.kindle_files(27)
        args = ['kindle', folder, '--to', 'me@kindle.com', '--sender', 'me@example.org', '--smtp', 'mail.example.org:2525', '--starttls', '--user', 'me']
        self.assertEqual(run(*args)[0], 2)  # no password in the environment
        with mock.patch('smtplib.SMTP') as smtp:
            status, out, _ = run(*args, env={'POCKET_SMTP_PASSWORD': 'secret'})
        self.assertEqual(status, 0)
        smtp.assert_called_once_with('mail.example.org', 2525, timeout=120)
        server = smtp.return_value
        server.starttls.assert_called_once_with()
        server.login.assert_called_once_with('me', 'secret')
        sent = [c.args[0] for c in server.send_message.call_args_list]
        self.assertEqual([len(list(m.iter_attachments())) for m in sent], [25, 2])
        self.assertEqual((sent[0]['To'], sent[0]['From']), ('me@kindle.com', 'me@example.org'))
        self.assertEqual(next(sent[1].iter_attachments()).get_content_type(), 'application/epub+zip')
        with open(os.path.join(folder, cli.SENT_LOG), encoding='utf-8', newline='') as f:
            self.assertEqual(len(list(csv.DictReader(f))), 27)
        with mock.patch('smtplib.SMTP') as smtp:
            status, out, _ = run(*args, env={'POCKET_SMTP_PASSWORD': 'secret'})
        self.assertIn('Nothing to email.', out)
        smtp.assert_not_called()

    def test_kindle_reports_a_failed_server(self):
        folder = self.kindle_files(1)
        with mock.patch('smtplib.SMTP', side_effect=OSError('connection refused')):
            status, _, err = run('kindle', folder, '--to', 'a@kindle.com', '--sender', 'b@c.d', '--smtp', 'nowhere.invalid')
        self.assertEqual(status, 1)
        self.assertIn('connection refused', err)

    def test_watch_once(self):
        self.put('inbox/a.txt', 'A Title\n\nSome words in a text file for the inbox.\n')
        self.put('inbox/deeper/b.md', '# B\n\nMore words.\n')
        status, out, _ = run('watch', self.path('inbox'), '--out', self.path('outbox'), '--once')
        self.assertEqual(status, 0)
        made = [m for m in self.made_files(self.path('outbox')) if m.endswith('.epub')]
        self.assertEqual(made, ['A Title.epub', 'deeper/B.epub'])
        for m in made:
            with open(self.path('outbox', m), 'rb') as f:
                self.assertGoodEpub(f.read())
        self.assertIn('2 already made', run('watch', self.path('inbox'), '--out', self.path('outbox'), '--once')[1])
        self.assertEqual(run('watch', self.path('nowhere'), '--out', self.path('outbox'), '--once')[0], 2)

    def test_text(self):
        status, out, _ = run('text', os.path.join(SAMPLES, 'povidka-cp1250.txt'))
        self.assertEqual(status, 0)
        self.assertTrue(out.startswith('Poslední vlak do Lipové\nMarie Horáková\n\nKAPITOLA 1\n'))
        run('text', os.path.join(SAMPLES, 'ridge-notes.fb2'), '--out', self.path('ridge.txt'))
        with open(self.path('ridge.txt'), 'rb') as f:
            self.assertTrue(f.read().startswith('\ufeffRidge Notes\nZuzana Hrabovská'.encode('utf-8')))
        status, _, err = run('text', os.path.join(SAMPLES, 'shop-locked.epub'))
        self.assertEqual(status, 1)
        self.assertIn('locked with copy protection', err)

    def test_no_em_dash_anywhere(self):
        for folder in (os.path.join(ROOT, 'companion'), os.path.join(ROOT, 'tests')):
            for root, _, files in os.walk(folder):
                for name in files:
                    if name.endswith(('.py', '.txt')):
                        with open(os.path.join(root, name), encoding='utf-8') as f:
                            self.assertNotIn('\u2014', f.read(), name)


if __name__ == '__main__':
    unittest.main()
