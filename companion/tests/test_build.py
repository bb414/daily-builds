import unittest

from helpers import Case, answer, drawn, photo, saved, scanned, typed, writing

from onepdf import build, files, plan
from onepdf.build import Stream

NS = [None, None, None]


def where(reader):
    """The output page of every bookmark, nested the way the bookmarks are."""
    def walk(items):
        return [walk(o) if isinstance(o, list) else (o.title, reader.get_destination_page_number(o)) for o in items]
    return walk(reader.outline)


def links(reader, n):
    """[(target page or address, rect)] for the links on one page."""
    out = []
    for a in (x.get_object() for x in reader.pages[n].get('/Annots', [])):
        to = a['/A']['/URI'] if '/A' in a else next(i for i, p in enumerate(reader.pages) if p.indirect_reference == a['/Dest'].get_object()[0])
        out.append((to, [round(float(v)) for v in a['/Rect']]))
    return out


def last_line(page):
    return page.extract_text().strip().split('\n')[-1].strip()


class Pages(Case):
    def test_untouched_pages_are_copied_as_they_are(self):
        reader, report, _ = self.built('', ('a.pdf', typed(['One'], ['Two'])), ('b.pdf', typed(['Three'], size=(612, 792))))
        self.assertEqual([p.extract_text() for p in reader.pages], ['One', 'Two', 'Three'])
        self.assertEqual(report['sizes'], [[595.3, 841.9], [595.3, 841.9], [612, 792]])
        self.assertNotIn('/XObject', reader.pages[0]['/Resources'])
        self.assertEqual((reader.metadata.title, reader.metadata.producer), ('Pack', 'One PDF, please'))

    def test_stamps_survive_with_their_accents(self):
        reader, _, _ = self.built('numbered', ('a.pdf', typed(['Body'])), tweak=lambda job: job['marks']['header'].update(on=True, text='Malinová ě 204417'), title='Žádost')
        words = reader.pages[0].extract_text()
        self.assertIn('Malinová ě 204417', words)
        self.assertTrue(words.startswith('Body'))
        self.assertEqual(reader.metadata.title, 'Žádost')
        fonts = reader.pages[0]['/Resources']['/Font']
        self.assertEqual([(k, f.get_object()['/Subtype'], f.get_object()['/Encoding']) for k, f in fonts.items()], [('/OPPtext', '/Type0', '/Identity-H')])

    def test_stamps_go_where_they_should(self):
        for pos, (x, y) in (('bottom-centre', (297.64, 18)), ('top-right', (559.28, 816.89)), ('bottom-left', (36, 18))):
            reader, _, _ = self.built('numbered', ('a.pdf', typed(['Body'])), tweak=lambda job, pos=pos: job['marks']['numbers'].update(pos=pos))
            seen = []
            reader.pages[0].extract_text(visitor_text=lambda t, cm, tm, f, s, seen=seen: seen.append(tm[4:]) if t.strip() == '1' else None)
            self.assertAlmostEqual(seen[0][1], y, places=1)
            self.assertAlmostEqual(seen[0][0], x, delta=6)

    def test_turned_and_cropped_pages_land_upright(self):
        def awkward(out, pages):
            pages[0].update({'/Rotate': 90})
            pages[1].update({'/CropBox': [50, 400, 350, 820]})
        reader, report, _ = self.built('A4, numbered', ('a.pdf', typed(['Turned'], ['Cropped'], extra=awkward)))
        self.assertEqual(report['sizes'], [[841.9, 595.3], [595.3, 841.9]])
        self.assertEqual([p.rotation for p in reader.pages], [0, 0])
        self.assertTrue(reader.pages[0].get_contents().get_data().startswith(b'q 0 -1 1 0 0 595.28 cm /OPPpage Do'))
        self.assertEqual([float(v) for v in reader.pages[1]['/Resources']['/XObject']['/OPPpage']['/BBox']], [50, 400, 350, 820])

    def test_contents_page_links_labels_and_bookmarks(self):
        def chapters(out, pages):
            pages[0]['/Annots'] = [{'/Type': '/Annot', '/Subtype': '/Link', '/Rect': [72, 700, 200, 720], '/A': {'/S': '/URI', '/URI': b'https://example.org/'}}]
        reader, report, _ = self.built('A contents page, title sheets and page numbers please', ('First thing.pdf', typed(['One'], ['Two'], extra=chapters)), ('Second thing.pdf', typed(['Three'])),
                                       tweak=lambda job: job['marks']['numbers'].update(start=5))
        self.assertEqual([p['kind'] for p in report['layout']], ['contents', 'title', 'page', 'page', 'title', 'page'])
        self.assertIn('First thing', reader.pages[0].extract_text())
        self.assertEqual([to for to, _ in links(reader, 0)], [1, 4])
        self.assertEqual(links(reader, 2), [('https://example.org/', [72, 700, 200, 720])])
        self.assertEqual(where(reader), [('Contents', 0), ('First thing', 1), ('Second thing', 4)])
        self.assertEqual(reader.page_labels, ['5', '6', '7', '8', '9', '10'])
        self.assertEqual([last_line(p) for p in reader.pages][2:4], ['7', '8'])
        self.assertEqual(report['found'], {'s1': [7, 8], 's2': [10, 10]})

    def test_bookmarks_and_links_inside_a_file_still_point_the_right_way(self):
        _, doc = self.opened('a.pdf', typed(['One'], ['Two'], ['Three']))
        pages = [{'kind': 'page', 'section': 's1', 'file': 'f1', 'index': i, 'turn': 0, 'place': None, 'stamps': []} for i in range(3)]
        out, root, info, _ = build.assemble({'f1': doc}, pages, outline=[{'title': t, 'page': i, 'files': []} for i, t in enumerate(('A', 'B', 'C'))])
        out.put(build.Ref(1), {**out.objs[0], '/Annots': [{'/Type': '/Annot', '/Subtype': '/Link', '/Rect': [10, 10, 50, 50], '/Dest': [build.Ref(3), '/XYZ', *NS]}]})
        reader, _, _ = self.built('', ('cover.pdf', typed(['Cover'])), ('marked.pdf', out.finish(root, info)))
        self.assertEqual(where(reader), [('Cover', 0), ('Marked', 1), [('A', 1), ('B', 2), ('C', 3)]])
        self.assertEqual(links(reader, 1), [(3, [10, 10, 50, 50])])

    def test_filled_in_boxes_and_comments_become_part_of_the_page(self):
        def marked(out, pages):
            look = out.add(Stream({'/Type': '/XObject', '/Subtype': '/Form', '/BBox': [0, 0, 100, 20], '/Resources': pages[0]['/Resources']}, b'BT /F1 12 Tf 2 5 Td (Filled in) Tj ET'))
            note = out.add(Stream({'/Type': '/XObject', '/Subtype': '/Form', '/BBox': [0, 0, 100, 20], '/Resources': pages[0]['/Resources']}, b'BT /F1 12 Tf 2 5 Td (A comment) Tj ET'))
            pages[0]['/Annots'] = [{'/Type': '/Annot', '/Subtype': s, '/Rect': [72, y, 172, y + 20], '/AP': {'/N': ap}, '/F': f} for s, y, ap, f in (('/Widget', 600, look, 4), ('/FreeText', 500, note, 4), ('/Widget', 400, look, 2))]
        for ask, comments, words in (('', 'keep', ['A form', 'Filled in', 'A comment']), ('numbered', 'drop', ['A form', 'Filled in', '1'])):
            reader, _, _ = self.built(ask, ('form.pdf', typed(['A form'], extra=marked)), tweak=lambda job, c=comments: job['marks'].update(comments=c))
            self.assertEqual([w.strip() for w in reader.pages[0].extract_text().split('\n') if w.strip()], words)
            self.assertNotIn('/Annots', reader.pages[0])

    def test_answers_nobody_drew_are_drawn(self):
        def fields(out, pages):
            group = out.add({'/FT': '/Tx', '/T': b'who', '/V': b'Tereza'})
            pages[0]['/Annots'] = [{'/Type': '/Annot', '/Subtype': '/Widget', '/Rect': [72, 600, 300, 620], '/Parent': group},
                                   {'/Type': '/Annot', '/Subtype': '/Widget', '/FT': '/Tx', '/V': b'two\nlines', '/Rect': [72, 500, 300, 590]}]
        for ask in ('', 'numbered'):
            reader, _, _ = self.built(ask, ('form.pdf', typed(['A form'], extra=fields)))
            self.assertEqual([w.strip() for w in reader.pages[0].extract_text().split('\n') if w.strip()][:4], ['A form', 'Tereza', 'two', 'lines'])

    def test_answers_newer_than_their_drawings_are_drawn_again(self):
        for stale, words in ((True, 'New'), (False, '')):
            page = drawn('', annots=[answer('New', '0 0 9 9 re f')], AcroForm={'/Fields': [], '/NeedAppearances': stale})
            self.assertEqual(self.built('', ('form.pdf', page))[0].pages[0].extract_text().strip(), words)

    def test_a_page_that_forgets_to_tidy_up_does_not_move_what_is_added(self):
        reader, _, _ = self.built('', ('a.pdf', drawn('q q 0.5 0 0 0.5 0 0 cm BT /F1 12 Tf 60 700 Td (Words) Tj ET', annots=[answer('Typed')])))
        seen = []
        reader.pages[0].extract_text(visitor_text=lambda t, cm, tm, f, s: seen.append((t.strip(), build.mul(tm, cm)[4:])))
        self.assertEqual([[round(v) for v in at] for t, at in seen if t == 'Typed'], [[62, 106]])

    def test_the_part_cut_away_is_not_drawn(self):
        reader, _, _ = self.built('numbered', ('a.pdf', typed(['Top'])), tweak=lambda job: job['sections'][0]['pages'][0].update(crop=[0, 0, 1, 0.5]))
        self.assertIn(b'cm 0 420.945 595.28 420.945 re W n /OPPpage Do', reader.pages[0].get_contents().get_data())

    def test_cut_pages(self):
        def turned(out, pages):
            pages[1]['/Rotate'] = 90
        halves = ([0, 0, 1, 0.5], [0, 0.5, 1, 1])

        def cut(job):
            job['sections'][0]['pages'] = [{**p, 'crop': c} for p in job['sections'][0]['pages'] for c in halves]
        for ask, boxes in (('', [[0, 420.95, 595.28, 841.89], [0, 0, 595.28, 420.945], [0, 0, 297.64, 841.89], [297.64, 0, 595.28, 841.89]]), ('numbered', None)):
            reader, report, _ = self.built(ask, ('a.pdf', typed(['Top'], ['Side'], extra=turned)), tweak=cut)
            self.assertEqual([[round(v) for v in size] for size in report['sizes']], [[595, 421]] * 2 + [[842, 298]] * 2)
            for page, box in zip(reader.pages, boxes or []):
                for a, b in zip(page.mediabox, box):
                    self.assertAlmostEqual(float(a), b, places=2)

    def test_labels_and_each_numbered_on_its_own(self):
        reader, _, _ = self.built('Label each exhibit and number the pages, with a contents page', ('one.pdf', typed(['One'], ['Two'])), ('two.pdf', typed(['Three'])), tweak=lambda job: job['marks']['numbers'].update(style='each'))
        words = [p.extract_text() for p in reader.pages]
        self.assertIn('Exhibit 1', words[1])
        self.assertNotIn('Exhibit', words[2])
        self.assertEqual([last_line(p) for p in reader.pages][2], '12')
        self.assertEqual([o.title for o in reader.outline], ['Contents', 'Exhibit 1: One', 'Exhibit 2: Two'])

    def test_the_same_thing_twice_is_stored_once(self):
        letterhead = scanned(photo())
        once, twice = (len(self.packed(*[(f'{i}.pdf', letterhead + b'\n%' + str(i).encode()) for i in range(n)])) for n in (1, 2))
        self.assertLess(twice - once, 1500)

    def packed(self, *named):
        pairs = [files.open_file(f'f{i}', *f) for i, f in enumerate(named, 1)]
        return build.build({r['id']: d for r, d in pairs}, plan.start('', [r for r, _ in pairs]))[0]

    def test_a_page_used_twice(self):
        reader, _, _ = self.built('', ('a.pdf', typed(['One'], ['Two'])), tweak=lambda job: job['sections'][0]['pages'].append({'file': 'f1', 'index': 0, 'turn': 180}))
        self.assertEqual([(p.extract_text(), p.rotation) for p in reader.pages], [('One', 0), ('Two', 0), ('One', 180)])


class Shrinking(Case):
    def test_it_fits_under_the_limit(self):
        files_in = [(f'{i}.pdf', scanned(photo(1600, 2200), writing(1600, 2200))) for i in range(2)]
        self.assertGreater(sum(len(d) for _, d in files_in), 2000000)
        for limit in (900000, 400000):
            job = plan.start(f'One PDF, A4, no larger than {limit // 1000} KB', [])
            reader, report, _ = self.built(job['ask'], *files_in)
            self.assertTrue(report['fits'])
            self.assertLessEqual(report['bytes'], limit)
            self.assertGreater(report['bytes'], limit * 0.5)
            self.assertEqual(len(reader.pages), 4)
            self.assertLess(report['dpi'], 190)

    def test_the_same_picture_in_two_files_is_squeezed_once(self):
        shot = photo(1600, 2200)
        reader, report, _ = self.built('One PDF under 300 KB', ('a.jpg', saved(shot, 'JPEG')), ('b.jpg', saved(shot, 'JPEG', comment='again')))
        self.assertEqual((len(reader.pages), len(report['pictures']), report['fits']), (2, 1, True))

    def test_when_it_cannot_fit_it_says_so(self):
        _, report, _ = self.built('max 20 KB', ('a.pdf', scanned(photo())))
        self.assertFalse(report['fits'])
        self.assertEqual(report['level'], 7)

    def test_no_colour_means_none(self):
        reader, report, _ = self.built('One PDF in greyscale', ('a.jpg', saved(photo(), 'JPEG')), ('b.png', saved(photo(), 'PNG')))
        for p in reader.pages:
            self.assertEqual([im.image.mode for im in p.images], ['L'])

    def test_black_and_white(self):
        page = writing(1654, 2339)
        reader, report, _ = self.built('', ('a.pdf', scanned(page, quality=85)), tweak=lambda job: job['size'].update(mono=True))
        shown = next(iter(reader.pages[0]['/Resources']['/XObject'].values())).get_object()
        self.assertEqual((shown['/Filter'], shown['/BitsPerComponent']), ('/CCITTFaxDecode', 1))
        self.assertLess(report['bytes'], 60000)
        was, now = (sum(1 for v in im.convert('L').resize((165, 234)).tobytes() if v < 200) for im in (page, reader.pages[0].images[0].image))
        self.assertAlmostEqual(was, now, delta=was * 0.25)                     # black on white, not the other way round

    def test_a_fax_page_and_a_photo_together(self):
        fax = saved(writing(1728, 2444).point(lambda v: 255 if v > 128 else 0).convert('1'), 'TIFF', compression='group4', dpi=(204, 204))
        _, report, _ = self.built('One PDF, max 250 KB', ('fax.tif', fax), ('photo.jpg', saved(photo(1600, 2200), 'JPEG', quality=92)))
        self.assertTrue(report['fits'])
        self.assertEqual([p['level'] > 0 for p in report['pictures']], [False, True])

    def test_pages_kept_sharp(self):
        pages = [(f'{i}.pdf', scanned(photo(1600, 2200), quality=90 + i)) for i in range(2)]
        _, report, _ = self.built('max 700 KB', *pages, tweak=lambda job: job['size'].update(keep=['s1']))
        self.assertLessEqual(report['pictures'][0]['level'], 2)
        self.assertGreater(report['pictures'][1]['level'], 2)


if __name__ == '__main__':
    unittest.main()
