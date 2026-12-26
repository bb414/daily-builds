"""Tests for what the companion learnt in its third round: OpenDocument and Rich Text files, picture sizes for the reader,
saved piles, and email drafts for Send to Kindle.

Run from the repository root:  python -m unittest discover -s tests
"""

import base64
import datetime
import email
import email.policy
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pocket_edition import (apply_meta, bind_books, book_to_text, build_epub, edit_chapters, eml_draft, open_file,  # noqa: E402
                            picture_list, picture_plan, read_pile, restore_book, save_pile)
from pocket_edition import cli, cover  # noqa: E402
from pocket_edition.book import build_toc, make_chapter, split_at_headings  # noqa: E402
from pocket_edition.write import output_name, safe_file_part  # noqa: E402
from pocket_edition.core import sniff_image, write_zip  # noqa: E402
from pocket_edition.markup import el, parse_markup, serialize, tx  # noqa: E402
from test_companion import MADE_FROM_SAMPLES, SAMPLE_FILES, SAMPLES, EpubChecks, run, sample, small_epub, zip_bytes  # noqa: E402

try:
    from PIL import Image
except ImportError:  # Pillow is optional
    Image = None

WHEN = datetime.datetime(2026, 12, 26, 10, 0, 0, tzinfo=datetime.timezone.utc)
ODT_TYPE = 'application/vnd.oasis.opendocument.text'
NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:dc="http://purl.org/dc/elements/1.1/"')


def odt(body, auto='', meta='', extra=()):
    """A small OpenDocument text file."""
    content = ('<?xml version="1.0" encoding="UTF-8"?><office:document-content %s><office:automatic-styles>%s</office:automatic-styles>'
               '<office:body><office:text>%s</office:text></office:body></office:document-content>' % (NS, auto, body))
    entries = [('mimetype', ODT_TYPE, True), ('content.xml', content)]
    if meta:
        entries.append(('meta.xml', '<office:document-meta %s><office:meta>%s</office:meta></office:document-meta>' % (NS, meta)))
    return zip_bytes(entries + list(extra))


def png(w, h, colour=(200, 40, 40)):
    out = io.BytesIO()
    Image.new('RGB', (w, h), colour).save(out, 'PNG')
    return out.getvalue()


def noise(w, h, kind='JPEG', **save):
    out = io.BytesIO()
    Image.frombytes('RGB', (w, h), os.urandom(w * h * 3)).save(out, kind, **save)
    return out.getvalue()


def book_with(pictures, cover_key=None):
    """A one-chapter book holding these pictures ({key: bytes})."""
    b = open_file(b'Pictures\n\nA few words to go with the pictures.\n', 'pictures.txt')[0]
    for key, data in pictures.items():
        kind = sniff_image(data) or {'mime': 'image/bmp', 'width': 0, 'height': 0}
        b.resources[key] = {'mime': kind['mime'], 'bytes': data, 'width': kind['width'], 'height': kind['height']}
        b.chapters[0].nodes.append(el('p', {}, [el('img', {'src': key, 'alt': ''})]))
    b.cover = cover_key
    return b


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def epub_files(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


class OfficeTests(EpubChecks, unittest.TestCase):
    def test_an_open_document_file(self):
        b = open_file(sample('tour-handbook.odt'), 'tour-handbook.odt')[0]
        self.assertEqual(b.meta['title'], 'Spring tour handbook')
        self.assertEqual(b.meta['authors'][0]['name'], 'Tom Okafor')
        self.assertEqual([c.title for c in b.chapters], ['Opening', 'Before we go', 'The three days', 'On the day'])
        self.assertEqual(len(b.resources), 1)
        self.assertIn('Saturday | Match at 14:00', book_to_text(b))
        self.assertIn('odt-notes', [i['code'] for i in b.issues])
        made = build_epub(b, when=WHEN)
        self.assertEqual(made.broken_links, 0)
        self.assertGoodEpub(made.bytes)

    def test_a_rich_text_file(self):
        b = open_file(sample('fudge-recipes.rtf'), 'fudge-recipes.rtf')[0]
        self.assertEqual(b.meta['authors'][0]['name'], 'Jana Dvo\u0159\u00e1kov\u00e1')
        self.assertEqual([c.title for c in b.chapters], ['Opening', 'Vanilla fudge', 'Salted caramel fudge', 'Batch sizes'])
        text = book_to_text(b)
        for part in ('- 400 g caster sugar', 'P\u0159ipraveno dnes', 'Large, 30 cm | 81 pieces'):
            self.assertIn(part, text)
        self.assertEqual(len(b.resources), 1)
        self.assertEqual([i['title'] for i in b.issues if i['code'] == 'rtf-codepage'], ['Read in the Windows-1250 character set'])
        self.assertGoodEpub(build_epub(b, when=WHEN).bytes)

    def test_open_document_styles_notes_and_pictures(self):
        auto = ('<style:style style:name="B" style:family="text"><style:text-properties fo:font-weight="700"/></style:style>'
                '<style:style style:name="I" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>'
                '<style:style style:name="BI" style:family="text" style:parent-style-name="I"/>'
                '<style:style style:name="H" style:family="paragraph" style:display-name="Heading 1"/>'
                '<style:style style:name="Title" style:family="paragraph"/>'
                '<text:list-style style:name="L1"><text:list-level-style-number text:level="1"/></text:list-style>')
        body = ('<text:p text:style-name="Title">The Club Book</text:p>'
                '<text:p text:style-name="H">Rules</text:p><text:p>Be <text:span text:style-name="B">on time</text:span> and '
                '<text:span text:style-name="BI">kind</text:span>.<text:s text:c="2"/>Always.<text:note><text:note-citation>1</text:note-citation>'
                '<text:note-body><text:p>Even in the rain.</text:p></text:note-body></text:note></text:p>'
                '<text:list text:style-name="L1"><text:list-item><text:p>First</text:p></text:list-item><text:list-item><text:p>Second</text:p>'
                '</text:list-item></text:list><text:p>Noted<office:annotation><text:p>a remark</text:p></office:annotation>.</text:p>'
                '<text:tracked-changes><text:changed-region/></text:tracked-changes>'
                '<text:h text:outline-level="1">Kit</text:h><text:p><draw:frame draw:name="Shirt"><draw:image xlink:href="Pictures/shirt.png"/>'
                '</draw:frame></text:p>')
        shirt = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC')
        b = open_file(odt(body, auto, '<dc:creator>Club Secretary</dc:creator>', [('Pictures/shirt.png', shirt)]), 'club.odt')[0]
        self.assertEqual((b.meta['title'], b.meta['authors'][0]['name']), ('The Club Book', 'Club Secretary'))
        self.assertEqual([c.title for c in b.chapters], ['Rules', 'Kit'])
        page = serialize(b.chapters[0].nodes)
        self.assertIn('<strong>on time</strong>', page)
        self.assertIn('<em>kind</em>', page, 'a style with nothing of its own takes its parent\'s')
        self.assertIn('</em>.  Always.', page)
        self.assertIn('<ol><li>First</li><li>Second</li></ol>', page)
        self.assertIn('epub:type="footnote"', page)
        self.assertEqual(list(b.resources), ['Pictures/shirt.png'])
        self.assertIn('alt="Shirt"', serialize(b.chapters[1].nodes))
        codes = [i['code'] for i in b.issues]
        for code in ('odt-notes', 'comments', 'tracked', 'odt-headings'):
            self.assertIn(code, codes)

    def test_rich_text_escapes_groups_and_tables(self):
        rtf = (r"{\rtf1\ansi\ansicpg1252\uc1{\fonttbl{\f0 Times;}}{\*\generator Some app;}"
               r"{\stylesheet{\s1 heading 1;}}{\info{\title Caf\'e9 notes}{\author Ann Writer}}"
               r"\pard\s1 First part\par\pard Plain {\b bold} {\i italic} caf\'e9, \u8364? euro, \u-10179?\u-8704? smile,"
               r" \emdash  and \{braces\}.\par"
               r"\trowd\pard\intbl A1\cell B1\cell\row\pard After.\par"
               r"\pard\s1 Second part\par\pard Noted{\super\chftn}{\footnote\pard{\super\chftn} The note.} here.\par}")
        b = open_file(rtf.encode('latin-1'), 'notes.rtf')[0]
        self.assertEqual((b.meta['title'], b.meta['authors'][0]['name']), ('Caf\u00e9 notes', 'Ann Writer'))
        self.assertEqual([c.title for c in b.chapters], ['First part', 'Second part'])
        page = serialize(b.chapters[0].nodes)
        self.assertIn('<strong>bold</strong>', page)
        self.assertIn('caf\u00e9, \u20ac euro, \U0001f600 smile, \u2014 and {braces}.', page)
        self.assertIn('<table><tr><td>A1</td><td>B1</td></tr></table>', page)
        self.assertNotIn('Some app', book_to_text(b))
        self.assertIn('rtf-notes', [i['code'] for i in b.issues])
        self.assertIn('href="#rtfnote1"', serialize(b.chapters[1].nodes))

    def test_a_negative_binary_length_does_not_hang(self):
        start = time.time()
        b = open_file(b'{\\rtf1\\pard{\\pict\\bin-12 x}Words after it.\\par}', 'bin.rtf')[0]
        self.assertLess(time.time() - start, 5)
        self.assertIn('Words after it.', book_to_text(b))


class ModelChangeTests(unittest.TestCase):
    def test_xhtml_implied_closes_count_as_unclosed(self):
        # the li and p closed by what follows them count in XHTML, where they are faults, and not in a web page, where they are usual
        src = '<body><ul><li>One<li>Two</ul><p>Text<div>block</div></body>'
        self.assertEqual(parse_markup(src, xhtml=True).issues['unclosed'], 3)
        self.assertEqual(parse_markup(src, html=True).issues['unclosed'], 1)

    def test_headings_inside_wrapper_sections_split(self):
        nodes = [el('section', {}, [el('div', {'class': 'body'}, [el('h2', {}, [tx('One')]), el('p', {}, [tx('a')]),
                                                                   el('h2', {}, [tx('Two')]), el('p', {}, [tx('b')])])])]
        self.assertEqual([c.title for c in split_at_headings(make_chapter('Both', nodes))], ['One', 'Two'])
        poem = [el('div', {'class': 'poem'}, [el('h2', {}, [tx('One')]), el('p', {}, [tx('a')]), el('h2', {}, [tx('Two')])])]
        self.assertIsNone(split_at_headings(make_chapter('Poem', poem)))

    def test_plain_formats_check_their_pictures(self):
        b = open_file(sample('ridge-notes.fb2'), 'ridge-notes.fb2')[0]
        self.assertIn('huge-pictures', [i['code'] for i in b.issues])
        self.assertEqual(picture_list(b)[0]['width'], 2600)


class AuditTests(unittest.TestCase):
    """What the fresh-eyes audit of the browser's model changed, mirrored here."""

    def issue(self, b, code):
        return next(i for i in b.issues if i['code'] == code)

    def test_an_epub_names_its_chapters_from_its_own_contents(self):
        cut = open_file(sample('cut-short.epub'), 'cut-short.epub')[0]
        self.assertEqual([c.title for c in cut.chapters[:2]], ['Welcome', 'Booking rooms'])

    def test_problems_put_right_by_an_edit_come_back_when_it_is_undone(self):
        b = open_file(sample('seminar-questions.md'), 'seminar-questions.md')[0]
        apply_meta(b, {'authors': 'Anna van der Berg; Westbrook Debating Union'})
        self.assertEqual([a['sort'] for a in b.meta['authors']], ['Berg, Anna van der', 'Westbrook Debating Union'])
        self.assertIs(self.issue(b, 'no-author')['fixed'], True)
        apply_meta(b, {'authors': ''})
        self.assertIs(self.issue(b, 'no-author')['fixed'], False, 'emptying the author brings the problem back')
        named = open_file(small_epub(title='my_book_FINAL_v2.docx'), 'x.epub')[0]
        self.assertEqual(named.meta['title'], 'My book')
        self.assertIs(self.issue(named, 'title-file-name')['fixed'], True)
        self.assertIn('It is now "My book", made from the file name; pick another below', self.issue(named, 'title-file-name')['detail'])
        apply_meta(named, {'title': ' '})
        self.assertIs(self.issue(named, 'title-file-name')['fixed'], False)
        apply_meta(named, {'title': 'The Real Title'})
        self.assertIs(self.issue(named, 'title-file-name')['fixed'], True)
        again = restore_book(open_file(sample('seminar-questions.md'), 'seminar-questions.md')[0], {'meta': {'authors': [{'name': 'Ann Writer'}]}})
        self.assertIs(self.issue(again, 'no-author')['fixed'], True)

    def test_renaming_a_chapter_renames_its_heading(self):
        b = open_file(sample('kindle-said-no.epub'), 'kindle-said-no.epub')[0]
        words = cli.chapter_words(b.chapters[1])
        self.assertTrue(edit_chapters(b, {'do': 'rename', 'i': 1, 'title': 'The Causeway at dawn'}))
        self.assertIn('THE CAUSEWAY AT DAWN', book_to_text(b))
        edit_chapters(b, {'do': 'rename', 'i': 1, 'title': 'Dawn'})
        self.assertEqual(cli.chapter_words(b.chapters[1]), words - 3, 'the word count is made again')
        wrapped = make_chapter('Old', [el('div', {}, [tx(' '), el('h2', {}, [tx('Old')]), el('p', {}, [tx('Text.')])])])
        b.chapters.append(wrapped)
        edit_chapters(b, {'do': 'rename', 'i': len(b.chapters) - 1, 'title': 'New'})
        self.assertEqual(serialize(wrapped.nodes), '<div> <h2>New</h2><p>Text.</p></div>')
        edit_chapters(b, {'do': 'rename', 'i': len(b.chapters) - 1, 'title': ''})
        self.assertEqual(serialize(wrapped.nodes), '<div> <h2>New</h2><p>Text.</p></div>', 'an empty name leaves the heading alone')
        plain = make_chapter('Old', [tx('Words first. '), el('h2', {}, [tx('Later')])])
        b.chapters.append(plain)
        edit_chapters(b, {'do': 'rename', 'i': len(b.chapters) - 1, 'title': 'New'})
        self.assertIn('<h2>Later</h2>', serialize(plain.nodes), 'only a heading at the very top is renamed')

    def test_a_bound_book_is_by_the_authors_of_its_parts(self):
        parts = [open_file(sample(n), n)[0] for n in ('povidka-cp1250.txt', 'ridge-notes.fb2', 'povidka-cp1250.txt')]
        parts[2].meta['authors'] = [{'name': 'MARIE HOR\u00c1KOV\u00c1', 'sort': 'x'}, {'name': 'Third Person', 'sort': 'Person, Third'}]
        bound = bind_books(parts, {'title': 'Stories'})
        self.assertEqual([a['name'] for a in bound.meta['authors']], ['Marie Hor\u00e1kov\u00e1', 'Zuzana Hrabovsk\u00e1', 'Third Person'])
        given = bind_books(parts[:2], {'title': 'Stories', 'authors': [{'name': 'An Editor', 'sort': 'Editor, An'}]})
        self.assertEqual([a['name'] for a in given.meta['authors']], ['An Editor'])

    def test_a_part_is_not_listed_twice_in_the_contents(self):
        ridge = open_file(sample('ridge-notes.fb2'), 'ridge-notes.fb2')[0]
        self.assertEqual(ridge.chapters[0].title, ridge.meta['title'])
        bound = bind_books([ridge, open_file(sample('povidka-cp1250.txt'), 'povidka-cp1250.txt')[0]], {'title': 'Two'})
        toc = build_toc(bound)
        self.assertEqual([(e['title'], e['level']) for e in toc[:2]], [('Ridge Notes', 1), ('Day one: Up from the valley', 2)])

    def test_short_markdown_notes_stay_one_chapter(self):
        self.assertEqual([c.title for c in open_file(sample('seminar-questions.md'), 'seminar-questions.md')[0].chapters],
                         ['Seminar questions, week 7'])
        long = '\n\n'.join(['# Notes'] + ['## %s\n\n' % t + 'A line of notes about the reading for the week. ' * 60
                                          for t in ('Part one', 'Part two', 'Part three')])
        self.assertEqual([c.title for c in open_file(long.encode(), 'long.md')[0].chapters], ['Notes', 'Part one', 'Part two', 'Part three'])

    def test_new_wording(self):
        txt = open_file(sample('povidka-cp1250.txt'), 'povidka-cp1250.txt')[0]
        self.assertIn('Opened the usual way, every accented letter and curly quote would have come out as junk; it is read correctly '
                      'here, and the e-book stores the letters in the form every reader understands.', self.issue(txt, 'text-encoding')['detail'])
        docx = open_file(sample('lecture-notes.docx'), 'lecture-notes.docx')[0]
        self.assertEqual(self.issue(docx, 'docx-headings')['title'], 'Split into %d chapters at its headings' % len(docx.chapters))
        one = small_epub().replace(b'META-INF/container.xml', b'META-INF\\container.xml')
        self.assertTrue(self.issue(open_file(one, 'x.epub')[0], 'backslashes')['detail'].startswith('1 file inside uses backslashes in its path,'))

    def test_apostrophes_stay_in_file_names(self):
        self.assertEqual(safe_file_part('Don\u2019t Look \u2018Back\u2019: a "tale"?'), "Don't Look 'Back' a tale")
        b = open_file(b"It's Mine\n\nWords of the story, enough of them to read.\n", "its-mine.txt")[0]
        apply_meta(b, {'title': 'The Captain\u2019s Log', 'authors': "Mary O'Brien"})
        self.assertEqual(output_name(b, False), "O'Brien - The Captain's Log.epub")


class PictureTests(unittest.TestCase):
    def test_plans(self):
        big = {'mime': 'image/png', 'width': 2600, 'height': 1700, 'bytes': bytes(400000)}
        r = picture_plan(big, 'reader', False)
        self.assertEqual([r['convert'], r['width'], r['height'], r['mime']], [True, 1600, 1046, 'image/jpeg'])
        self.assertEqual(picture_plan(big, 'small', False)['width'], 1000)
        self.assertFalse(picture_plan(big, 'keep', False)['convert'])
        icon = {'mime': 'image/png', 'width': 200, 'height': 100, 'bytes': bytes(3000)}
        self.assertFalse(picture_plan(icon, 'reader', False)['convert'])
        self.assertTrue(picture_plan(icon, 'grey', False)['grey'])
        self.assertFalse(picture_plan(icon, 'grey', True)['convert'], 'the cover keeps its colour')
        self.assertTrue(picture_plan({'mime': 'image/webp', 'width': 300, 'height': 300, 'bytes': bytes(100)}, 'keep', False)['convert'])
        self.assertFalse(picture_plan({'mime': 'image/svg+xml', 'width': 9000, 'height': 9000, 'bytes': bytes(10)}, 'small', False)['convert'])

    @unittest.skipUnless(Image, 'Pillow is not installed')
    def test_conversions_follow_the_plan(self):
        b = open_file(sample('ridge-notes.fb2'), 'ridge-notes.fb2')[0]
        photo = 'fb2-ridge-photo.png'
        self.assertEqual(cover.pictures_for(b, 'keep')[0], {})
        small = cover.pictures_for(b, 'small')[0][photo]
        self.assertEqual((small['mime'], small['width'], small['height']), ('image/jpeg', 1000, 654))
        grey, _ = cover.pictures_for(b, 'grey')
        self.assertNotIn(b.cover, grey, 'the cover keeps its colour')
        with Image.open(io.BytesIO(grey[photo]['bytes'])) as im:
            self.assertIn(im.mode, ('L', 'LA'))
            self.assertEqual(im.width, 1600)

    @unittest.skipUnless(Image, 'Pillow is not installed')
    def test_a_conversion_is_only_used_when_it_helps(self):
        flat = png(2000, 1000)
        b = book_with({'flat.png': flat, 'grainy.jpg': noise(1200, 1200, quality=15), 'odd.bmp': noise(40, 40, 'BMP')})
        images, stats = cover.pictures_for(b, 'reader')
        # a flat graphic comes out smaller as PNG than as JPEG
        self.assertEqual((images['flat.png']['mime'], images['flat.png']['width']), ('image/png', 1600))
        # re-saving a heavy JPEG at a better quality would only make it bigger, at the same size: it is kept as it is
        self.assertGreater(len(b.resources['grainy.jpg']['bytes']), 160000)
        self.assertNotIn('grainy.jpg', images)
        # a kind readers cannot show is always converted
        self.assertEqual(images['odd.bmp']['mime'], 'image/jpeg')
        self.assertEqual(stats['wanted'], 3)

    @unittest.skipUnless(Image, 'Pillow is not installed')
    def test_grey_pictures_are_grey_and_the_cover_is_not(self):
        b = book_with({'a.png': png(300, 200), 'c.png': png(300, 450, (20, 60, 200))}, cover_key='c.png')
        images, _ = cover.pictures_for(b, 'grey')
        self.assertEqual(list(images), ['a.png'])
        with Image.open(io.BytesIO(images['a.png']['bytes'])) as im:
            r, g, bl = im.convert('RGB').getpixel((10, 10))
        self.assertTrue(r == g == bl)

    def test_without_pillow_pictures_stay_and_a_note_says_so_once(self):
        b = open_file(sample('ridge-notes.fb2'), 'ridge-notes.fb2')[0]
        with mock.patch.object(cover, 'Image', None), mock.patch.object(cli, '_PILLOW_NOTED', []):
            out = io.StringIO()
            with mock.patch('sys.stdout', out):
                first = cli.make_one(b, 'kindle', 'small')
                cli.make_one(b, 'kindle', 'small')
            self.assertEqual(out.getvalue().count('Pillow is not installed'), 1)
        files = epub_files(first.bytes)
        photo = next(v for k, v in files.items() if 'photo' in k)
        self.assertEqual(photo, b.resources['fb2-ridge-photo.png']['bytes'])
        cover.prepare(b, 'reader')
        with mock.patch.object(cover, 'Image', None):
            again = open_file(sample('ridge-notes.fb2'), 'ridge-notes.fb2')[0]
            cover.prepare(again, 'reader')
        big = next(i for i in again.issues if i['code'] == 'huge-pictures')
        self.assertFalse(big['fixed'])
        self.assertIn('once Pillow is installed', big['detail'])


class PileTests(unittest.TestCase):
    def test_a_run_of_renames_records_one(self):
        b = open_file(sample('kindle-said-no.epub'), 'kindle-said-no.epub')[0]
        self.assertTrue(edit_chapters(b, {'do': 'drop', 'i': 0}))
        for typed in ('O', 'On', 'One'):
            edit_chapters(b, {'do': 'rename', 'i': 0, 'title': typed})
        self.assertEqual(b.ops, [{'do': 'drop', 'i': 0}, {'do': 'rename', 'i': 0, 'title': 'One'}])
        self.assertFalse(edit_chapters(b, {'do': 'move', 'i': 0, 'by': -1}))
        self.assertFalse(edit_chapters(b, {'do': 'rename', 'i': 99, 'title': 'Nowhere'}))
        self.assertEqual(len(b.ops), 2, 'edits that did nothing are not recorded')

    def test_a_saved_pile_opens_again_with_every_change(self):
        names = ['kindle-said-no.epub', 'lecture-notes.docx', 'saved-article.html']
        originals = [{'name': n, 'bytes': sample(n)} for n in names]
        books = []
        for i, o in enumerate(originals):
            b = open_file(o['bytes'], o['name'])[0]
            b.source = {'file': i, 'part': 0}
            books.append(b)
        apply_meta(books[0], {'series': 'Island stories', 'seriesIndex': '1', 'authors': 'Hester Quayle'})
        edit_chapters(books[0], {'do': 'drop', 'i': 0})
        edit_chapters(books[0], {'do': 'rename', 'i': 0, 'title': 'O'})
        edit_chapters(books[0], {'do': 'rename', 'i': 0, 'title': 'One'})
        self.assertEqual(len(books[0].ops), 2, 'typing a name is one rename')
        books[1].own_cover = {'bytes': sample('kindle-said-no.epub')[:10], 'mime': 'image/jpeg'}
        bound = bind_books([books[1], books[2]], {'title': 'Week 7'})
        bound.bound_from = [1, 2]
        pile = save_pile(books + [bound], originals, {'device': 'kobo', 'when': WHEN})
        r = read_pile(pile)
        self.assertEqual(r['manifest']['device'], 'kobo')
        self.assertEqual(r['manifest']['saved'], '2026-12-26T10:00:00Z')
        self.assertEqual(len(r['originals']), 3)
        again = []
        for e in r['manifest']['books'][:3]:
            o = r['originals'][e['source']['file']]
            again.append(restore_book(open_file(o['bytes'], o['name'])[e['source']['part']], e, r['covers']))
        self.assertEqual(again[0].meta['series'], 'Island stories')
        self.assertEqual([c.title for c in again[0].chapters], ['One', 'Chapter 2: The Ledger', 'Chapter 3: Weather Coming In'])
        self.assertEqual(len(again[1].own_cover['bytes']), 10)
        self.assertEqual(r['manifest']['books'][3]['bound'], [1, 2])
        with zipfile.ZipFile(io.BytesIO(pile)) as z:
            self.assertEqual(z.namelist(), ['pile.json', 'originals/1-kindle-said-no.epub', 'originals/2-lecture-notes.docx',
                                            'originals/3-saved-article.html', 'covers/2.jpg'])
            self.assertEqual(z.read('originals/2-lecture-notes.docx'), sample('lecture-notes.docx'))
            self.assertTrue(z.read('pile.json').startswith(b'{\n "kind": "pocket-edition-pile",\n "version": 1,'))

    def test_what_is_not_a_pile(self):
        self.assertIsNone(read_pile(sample('kindle-said-no.epub')), 'an ordinary zip is not a pile')
        self.assertIsNone(read_pile(b'\x01\x02\x03'))
        self.assertIsNone(read_pile(write_zip([{'name': 'pile.json', 'data': '{"kind": "something else"}'}])))
        self.assertIsNone(read_pile(write_zip([{'name': 'pile.json', 'data': 'not JSON at all'}])))
        self.assertIsNone(read_pile(write_zip([{'name': 'pile.json', 'data': '[1, 2]'}])))

    def test_the_email_to_a_kindle_is_a_draft(self):
        data = build_epub(open_file(sample('povidka-cp1250.txt'), 'povidka-cp1250.txt')[0], when=WHEN).bytes
        eml = eml_draft({'to': 'reader_1@kindle.com', 'subject': 'Knihy', 'text': 'Two books',
                         'files': [{'name': 'Hor\u00e1kov\u00e1 - Posledn\u00ed vlak.epub', 'bytes': data}], 'when': WHEN})
        self.assertTrue(eml.startswith('X-Unsent: 1\r\nTo: reader_1@kindle.com\r\n'))
        self.assertIn("filename=\"Horakova - Posledni vlak.epub\"; filename*=UTF-8''Hor%C3%A1kov%C3%A1%20-%20Posledn%C3%AD%20vlak.epub", eml)
        self.assertIn('\r\nDate: Sat, 26 Dec 2026 10:00:00 +0000\r\n', eml)
        attached = eml.split('Content-Transfer-Encoding: base64\r\n\r\n')[2].split('--=_')[0]
        self.assertEqual(base64.b64decode(''.join(attached.split())), data)
        self.assertTrue(all(len(line) <= 998 for line in eml.split('\r\n')))
        msg = email.message_from_bytes(eml.encode('ascii'), policy=email.policy.default)
        self.assertEqual(msg['X-Unsent'], '1')
        parts = list(msg.iter_attachments())
        self.assertEqual([p.get_content_type() for p in parts], ['application/epub+zip'])
        self.assertEqual(parts[0].get_content(), data)
        self.assertEqual(msg.get_body(('plain',)).get_content(), 'Two books')
        self.assertIn('Subject: =?UTF-8?B?', eml_draft({'subject': 'P\u0159e\u010dti m\u011b', 'when': WHEN}))


class PileCommandTests(EpubChecks, unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pocket-pile-')
        self.addCleanup(shutil.rmtree, self.tmp)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def put(self, rel, data):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), 'wb') as f:
            f.write(data)
        return self.path(rel)

    def made(self, folder):
        return sorted(os.path.relpath(os.path.join(r, f), folder) for r, _, fs in os.walk(folder) for f in fs if f.endswith('.epub'))

    def opf_and_nav(self, path):
        with zipfile.ZipFile(path) as z:
            return z.read('OEBPS/content.opf').decode(), z.read('OEBPS/nav.xhtml').decode()

    def edited_pile(self):
        """A pile saved by save_pile, as the app saves it: edited details, chapters moved and renamed, and a bound book."""
        names = ['lecture-notes.docx', 'tour-handbook.odt', 'fudge-recipes.rtf', 'seminar-questions.md']
        originals = [{'name': n, 'bytes': sample(n)} for n in names]
        books = []
        for i, o in enumerate(originals):
            b = open_file(o['bytes'], o['name'])[0]
            b.source = {'file': i, 'part': 0}
            cover.prepare(b)
            books.append(b)
        apply_meta(books[0], {'title': 'Pricing, revised', 'authors': 'Dr Jane Lecturer'})
        self.assertTrue(edit_chapters(books[0], {'do': 'move', 'i': 3, 'by': -3}))
        edit_chapters(books[1], {'do': 'rename', 'i': 0, 'title': 'Read this first'})
        bound = bind_books([books[2], books[3]], {'title': 'Kitchen and seminar'})
        cover.prepare(bound)
        bound.bound_from = [2, 3]
        self.chapters = [c.title for c in books[0].chapters]
        return self.put('pile.zip', save_pile(books + [bound], originals, {'device': 'kobo', 'when': WHEN}))

    def test_make_opens_a_saved_pile_with_every_change(self):
        pile = self.edited_pile()
        status, out, _ = run('make', pile, '--out', self.path('out'))
        self.assertEqual(status, 0, out)
        self.assertIn('[pile  ] pile.zip: the pile saved on 2026-12-26, 5 books, opened with your changes. Made for Kobo', out)
        made = self.made(self.path('out'))
        self.assertIn('Lecturer - Pricing, revised.kepub.epub', made)
        self.assertIn('Dvo\u0159\u00e1kov\u00e1 - Kitchen and seminar.kepub.epub', made, 'a bound book is by the authors of its parts')
        self.assertEqual(len(made), 5)
        opf, nav = self.opf_and_nav(self.path('out', 'Lecturer - Pricing, revised.kepub.epub'))
        self.assertIn('<dc:title id="title">Pricing, revised</dc:title>', opf)
        self.assertIn('Dr Jane Lecturer', opf)
        found = [t for t in self.chapters if '>%s<' % t in nav]
        self.assertEqual(found, self.chapters)
        self.assertEqual(sorted(self.chapters, key=lambda t: nav.index('>%s<' % t)), self.chapters, 'the chapters keep their new order')
        nav = self.opf_and_nav(self.path('out', next(m for m in made if 'handbook' in m)))[1]
        self.assertIn('>Read this first<', nav)
        # the reader chosen on the command line wins over the one saved in the pile
        run('make', pile, '--out', self.path('kindle'), '--device', 'kindle')
        self.assertIn('Lecturer - Pricing, revised.epub', self.made(self.path('kindle')))
        self.assertIn('[same  ]', run('make', pile, '--out', self.path('out'))[1])

    def test_check_reads_a_pile_book_by_book(self):
        pile = self.edited_pile()
        status, out, err = run('check', pile)
        self.assertIn('pile.zip: lecture-notes.docx: Word (.docx), "Pricing, revised" by Dr Jane Lecturer', out)
        self.assertIn('pile.zip: Kitchen and seminar.epub', out)
        self.assertIn('5 files', out)
        self.assertIn('[pile  ]', err)

    def test_the_pile_command_saves_what_the_app_opens(self):
        status, out, _ = run('pile', SAMPLES, '--out', self.path('mine.zip'), '--device', 'apple')
        self.assertEqual(status, 0, out)
        with open(self.path('mine.zip'), 'rb') as f:
            r = read_pile(f.read())
        self.assertEqual(r['manifest']['device'], 'apple')
        self.assertEqual([o['name'] for o in r['originals']], SAMPLE_FILES)
        self.assertEqual([o['bytes'] for o in r['originals']], [sample(n) for n in SAMPLE_FILES])
        self.assertEqual(len(r['manifest']['books']), len(SAMPLE_FILES))
        status, out, _ = run('make', self.path('mine.zip'), '--out', self.path('out'))
        self.assertEqual(len(self.made(self.path('out'))), MADE_FROM_SAMPLES)
        # a pile named again keeps its books' changes, and the bound book its parts
        again = self.edited_pile()
        status, out, _ = run('pile', again, self.path('mine.zip'), os.path.join(SAMPLES, 'ridge-notes.fb2'), '--out', self.path('both.zip'))
        self.assertEqual(status, 0, out)
        with open(self.path('both.zip'), 'rb') as f:
            r = read_pile(f.read())
        books = r['manifest']['books']
        self.assertEqual(len(books), 5 + len(SAMPLE_FILES) + 1)
        self.assertEqual(books[0]['meta']['title'], 'Pricing, revised')
        self.assertEqual(books[0]['ops'], [{'do': 'move', 'i': 3, 'by': -3}])
        self.assertEqual(books[4]['bound'], [2, 3])
        self.assertEqual(len(r['originals']), 4 + len(SAMPLE_FILES) + 1)
        self.assertEqual(books[-1]['source'], {'file': len(r['originals']) - 1, 'part': 0})

    def kindle_files(self, n, folder='send'):
        for i in range(n):
            self.put('%s/book%02d.epub' % (folder, i), small_epub('Book %d' % i))
        return self.path(folder)

    def test_kindle_drafts_instead_of_sending(self):
        folder = self.kindle_files(27)
        with mock.patch('smtplib.SMTP') as smtp:
            status, out, _ = run('kindle', folder, '--to', 'me@kindle.com', '--eml', self.path('drafts'))
        self.assertEqual(status, 0, out)
        smtp.assert_not_called()
        self.assertEqual(sorted(os.listdir(self.path('drafts'))), ['to-kindle-1.eml', 'to-kindle-2.eml'])
        self.assertFalse(os.path.exists(os.path.join(folder, cli.SENT_LOG)))
        counts = []
        for k in (1, 2):
            with open(self.path('drafts', 'to-kindle-%d.eml' % k), 'rb') as f:
                raw = f.read()
            self.assertTrue(raw.startswith(b'X-Unsent: 1\r\nTo: me@kindle.com\r\nSubject: Books for my Kindle (%d of 2)\r\n' % k))
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            counts.append(len(list(msg.iter_attachments())))
            text = msg.get_body(('plain',)).get_content()
            self.assertTrue(text.startswith('%s for my Kindle:\r\n- book' % ('25 books' if k == 1 else '2 books')))
        self.assertEqual(counts, [25, 2])
        self.assertIn('Made 2 emails to me@kindle.com', out)
        run('kindle', self.kindle_files(1, 'single'), '--to', 'me@kindle.com', '--sender', 'Me <me@example.org>', '--eml', self.path('one'))
        with open(self.path('one', 'to-kindle.eml'), 'rb') as f:
            self.assertIn(b'\r\nFrom: Me <me@example.org>\r\nSubject: Books for my Kindle\r\n', f.read())
        with self.assertRaises(SystemExit):
            run('kindle', folder, '--to', 'me@kindle.com')

    @unittest.skipUnless(Image, 'Pillow is not installed')
    def test_pictures_on_the_command_line(self):
        ridge = os.path.join(SAMPLES, 'ridge-notes.fb2')
        for preset, width in (('small', 1000), ('keep', 2600)):
            status, out, _ = run('make', ridge, '--out', self.path(preset), '--pictures', preset)
            self.assertEqual(status, 0, out)
            files = epub_files(read(self.path(preset, 'Hrabovsk\u00e1 - Ridge Notes.epub')))
            sizes = sorted(sniff_image(v)['width'] for k, v in files.items() if k.startswith('OEBPS/Images/'))
            self.assertIn(width, sizes)
        self.assertIn('pictures 57 KB down to', run('make', ridge, '--out', self.path('small2'), '--pictures', 'small')[1])
        # the made log keeps each picture setting apart
        self.assertIn('[made  ]', run('make', ridge, '--out', self.path('small'), '--pictures', 'grey')[1])
        self.assertIn('[same  ]', run('make', ridge, '--out', self.path('small'), '--pictures', 'small')[1])
        status, out, _ = run('bind', ridge, os.path.join(SAMPLES, 'tour-handbook.odt'), '--title', 'Pack', '--out', self.path('pack.epub'),
                             '--pictures', 'grey')
        self.assertEqual(status, 0, out)
        self.assertGoodEpub(read(self.path('pack.epub')))


if __name__ == '__main__':
    unittest.main()
