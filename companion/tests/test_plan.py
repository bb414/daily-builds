import unittest

from helpers import REQUEST

from onepdf import give, plan


def page(w=595.28, h=841.89, clear=(100, 60, 100, 60), **more):
    return {'w': w, 'h': h, 'clear': list(clear), 'picture': False, 'blank': False, 'turn': 0, **more}


def file(i, name, pages, text='', **more):
    return {'id': f'f{i}', 'name': name, 'hash': f'h{i}', 'text': text, 'pages': pages, **more}


class Sorting(unittest.TestCase):
    def test_twins_blanks_and_turns(self):
        job = plan.start('One PDF.', [file(1, 'a.pdf', [page(), page(blank=True), page(turn=90, sure=False)]), file(2, 'b.pdf', [page()], hash='h1')])
        self.assertEqual([(p['index'], p['turn']) for p in job['sections'][0]['pages']], [(0, 0), (2, 90)])
        self.assertEqual([a['why'] for a in job['aside']], ['twin', 'blank'])
        self.assertEqual([s['says'] for s in job['said']], ['b.pdf is the same file as a.pdf, so it is set aside.', 'Page 2 of a.pdf is blank, so it is left out.',
                                                            'Page 3 of a.pdf was lying on its side, so it has been turned. Check it is the right way up.'])

    def test_a_single_blank_page_is_kept(self):
        self.assertEqual(len(plan.start('', [file(1, 'a.pdf', [page(blank=True)])])['sections'][0]['pages']), 1)

    def test_order_within_an_item_is_natural(self):
        job = plan.start('Please send your passport and payslips.', [file(i, n, [page()]) for i, n in enumerate(('payslip 10.pdf', 'Payslip 2.pdf', 'passport.jpg'))])
        self.assertEqual([p['file'] for p in job['sections'][1]['pages']], ['f1', 'f0'])

    def test_appendices_in_several_files_stay_apart(self):
        job = plan.start('Start with the cover sheet, then the essay, and then your appendices. Appendices should be lettered.',
                         [file(i, n, [page()]) for i, n in enumerate(('appendix 2 notes.pdf', 'essay.pdf', 'cover sheet.pdf', 'appendix 1 questions.pdf'))])
        self.assertEqual([(s['id'], s['title'], s['item']) for s in job['sections']], [('s1', 'Cover sheet', 0), ('s2', 'Essay', 1), ('s3', 'Appendix 1 questions', 2), ('s4', 'Appendix 2 notes', 2)])
        self.assertEqual([r['mark'] for r in plan.layout(job)['rows']], ['', '', 'A', 'B'])
        job['sections'][2]['plain'] = True
        self.assertEqual([s['title'] for s in plan.labelled(job)], ['Appendix 2 notes'])
        said = {c['quote']: c['says'] for c in plan.checks(job, {'files': [], 'found': {'s3': [3, 3], 's4': [4, 4]}})}
        self.assertEqual((said['Appendices should be lettered'], said['Appendices']), ('Appendix 2 notes is Appendix A.', 'Appendices: pages 3 and 4.'))

    def test_an_appendix_inside_a_longer_file_is_not_lost(self):
        whole = file(1, 'everything.pdf', [page(words=w) for w in ('Curriculum vitae', 'more', 'Appendix A', 'more')])
        job = plan.start('Please send your CV and appendices, at most 3 pages of appendices.', [whole, *(file(i, f'Appendix {n}.pdf', [page(words=f'Appendix {n}')]) for i, n in ((2, 'B'), (3, 'C')))])
        self.assertEqual([(s['title'], len(s['pages'])) for s in job['sections']], [('CV', 2), ('Appendix B', 1), ('Appendix C', 1), ('Appendices', 2)])

    def test_titles(self):
        for name, text, title in (('bankStatement_jan-feb.pdf', '', 'Bank Statement jan-feb'), ('IMG_2041.jpg', '\nMy essay title\n', 'My essay title'), ('scan 12.pdf', '', 'scan 12'), ('.pdf', '', 'Document')):
            self.assertEqual(plan.title_of({'name': name, 'text': text}), title)


class Layout(unittest.TestCase):
    def job(self, ask, *files, **marks):
        job = plan.start(ask, list(files))
        job['marks'].update(marks)
        return job

    def test_letter_page_is_fitted_to_a4_with_room_for_a_number(self):
        lay = plan.layout(self.job('A4, numbered', file(1, 'a.pdf', [page(612, 792, clear=(5, 5, 5, 5))])))
        p = lay['pages'][0]
        self.assertEqual(p['size'], [595.28, 841.89])
        self.assertEqual(p['place'], {'scale': 0.97268, 'x': 0, 'y': 35.76})
        self.assertEqual(p['stamps'], [{'text': '1', 'size': 9.5, 'x': 297.64, 'y': 18, 'align': 'centre'}])

    def test_a_tight_page_is_squeezed(self):
        p = plan.layout(self.job('numbered', file(1, 'a.pdf', [page(clear=(5, 5, 5, 5))])))['pages'][0]
        self.assertTrue(p['squeezed'])
        self.assertLess(p['place']['scale'], 1)
        self.assertEqual(p['place']['y'], 34)

    def test_nothing_to_do_means_no_placing(self):
        self.assertIsNone(plan.layout(self.job('', file(1, 'a.pdf', [page()])))['pages'][0]['place'])

    def test_landscape_stays_landscape(self):
        self.assertEqual(plan.layout(self.job('A4', file(1, 'a.pdf', [page(792, 612)])))['pages'][0]['size'], [841.89, 595.28])

    def test_contents_titles_and_numbers_add_up(self):
        job = self.job('numbered, with a contents page and title sheets', *(file(i, f'doc {i}.pdf', [page(), page()]) for i in range(30)))
        lay = plan.layout(job)
        self.assertEqual([p['kind'] for p in lay['pages'][:4]], ['contents', 'contents', 'title', 'page'])
        self.assertEqual((lay['total'], len(lay['pages'])), (92, 92))
        self.assertEqual(lay['pages'][1]['links'][0]['to'], lay['rows'][26]['page'])
        self.assertEqual(lay['pages'][-1]['stamps'][0]['text'], '92')

    def test_numbering_styles_and_start(self):
        job = self.job('numbered', file(1, 'a.pdf', [page(), page()]))
        job['marks']['numbers'].update(style='page-of', start=5)
        lay = plan.layout(job)
        self.assertEqual(lay['pages'][1]['stamps'][0]['text'], 'Page 6 of 6')
        self.assertEqual(lay['labels'], [{'from': 0, 'style': 'D', 'start': 5}])


class Names(unittest.TestCase):
    who = {'surname': 'Malinová', 'firstname': 'Tereza', 'id': '204417'}

    def name(self, pattern, **more):
        return plan.file_name(pattern, {**self.who, **more}, '2026-12-05', 'Essay')['name']

    def test_patterns(self):
        for pattern, name in (('Surname_Firstname_ApplicationNumber', 'Malinova_Tereza_204417.pdf'), ('SURNAME-CV', 'MALINOVA-CV.pdf'), ('[Initials] <student no> {Date}', 'TM 204417 2026-12-05.pdf'), ('DDMMYY-Full name', '051226-Tereza Malinova.pdf'), ('', 'Essay.pdf'), ('Surname and first name', 'Malinova Tereza.pdf')):
            self.assertEqual(self.name(pattern), name)

    def test_gaps_are_named(self):
        made = plan.file_name('Surname_CandidateNumber', {'surname': 'Ng'}, '2026-12-05')
        self.assertEqual((made['name'], made['missing'][0]['label']), ('Ng_CandidateNumber.pdf', 'Candidate number'))

    def test_awkward_letters(self):
        self.assertEqual(plan.safe_name('Ørsted / Łódź: "Straße"?'), 'Orsted - Lodz- -Strasse--')


class Checks(unittest.TestCase):
    def check(self, ask, files=None, tweak=None, **result):
        job = plan.start(ask, [file(1, 'cv.pdf', [page(), page(), page()])])
        if tweak:
            tweak(job)
        files = files or [{'name': 'x.pdf', 'bytes': 1125000, 'pages': 3, 'sizes': [[595.3, 841.9]] * 2 + [[612, 792]]}]
        return {(c['kind'], c['quote']): (c['state'], c['says']) for c in plan.checks(job, {'files': files, 'missing': [], **result})}

    def test_states_and_words(self):
        found = self.check('One PDF, max 1 MB, A4, at most 2 pages, 300 dpi. Do not include your name.', dpi=180, nameHits=[2])
        self.assertEqual(found['single', 'One PDF'], ('met', 'Everything is in one file of 3 pages.'))
        self.assertEqual(found['size', 'max 1 MB'], ('broken', 'It comes to 1.13 MB, which is 125 KB over their limit.'))
        self.assertEqual(found['paper', 'A4'], ('broken', '1 page is another size. Choose A4 under Numbers to fit them.'))
        self.assertEqual(found['pages', 'at most 2 pages'], ('broken', '3 pages, which is 1 too many.'))
        self.assertEqual(found['dpi', '300 dpi'][0], 'broken')
        self.assertEqual(found['anonymous', 'Do not include your name'], ('broken', 'Your name is on page 2.'))

    def test_files_of_their_own(self):
        two = [{'name': f'{n}.pdf', 'bytes': 10, 'pages': n, 'sizes': []} for n in (2, 3)]
        found = {k[0]: v for k, v in self.check('Separate files, max 2 pages, numbered, with a contents page', two).items()}
        self.assertEqual(found['pages'], ('broken', 'The longest file is 3 pages, which is 1 too many.'))
        self.assertEqual(found['numbers'], ('met', 'Each file is numbered from 1, bottom centre.'))
        self.assertEqual(found['contents'], ('broken', 'Separate files have no contents page. Choose one PDF under Hand in to get it.'))

    def test_what_is_printed(self):
        found = self.check('Number the pages top right. Put your case number on every page. Greyscale.', tweak=lambda job: (job['marks']['numbers'].update(pos='bottom-left'), job['marks']['header'].update(text='Ж12')), lost=['Ж'], grey=True, inColour=True)
        self.assertEqual([(k[0], *v) for k, v in found.items()][:2], [('numbers', 'broken', 'The numbers are bottom left. They asked for top right.'),
                                                                      ('header', 'broken', 'The tool has no typeface for Ж, so this line would print with question marks.')])
        self.assertIn('some typed words or drawings are in colour', found['grey', 'Greyscale'][1])

    def test_items(self):
        found = self.check('Please send your CV (two pages at most), passport and a portfolio if available.')
        self.assertEqual(found['item', 'CV'], ('broken', 'CV is 3 pages and they will take 2.'))
        self.assertEqual(found['item', 'Passport'], ('broken', 'Nothing here for Passport yet.'))
        self.assertEqual([v[0] for k, v in found.items() if 'ortfolio' in k[1]], ['you'])


class Parts(unittest.TestCase):
    def test_cuts_between_documents_where_it_can(self):
        pages = [{'section': s} for s in 'aabbbc']
        self.assertEqual(plan.parts(pages, [40000] * 6, 130000), [{'from': 0, 'to': 2}, {'from': 2, 'to': 5}, {'from': 5, 'to': 6}])

    def test_cuts_inside_a_document_that_is_too_big(self):
        cuts = plan.parts([{'section': 'a'}] * 5, [50000] * 5, 110000)
        self.assertEqual([c['to'] - c['from'] for c in cuts], [2, 2, 1])


class Handing(unittest.TestCase):
    def test_note_and_index(self):
        job = plan.start(REQUEST, [file(1, 'my, cv.pdf', [page(), page(turn=90)], text='Curriculum vitae')], {'fields': {'surname': 'Ng', 'firstname': 'Li'}})
        result = {'files': [{'name': 'Ng.pdf', 'bytes': 5000, 'pages': 2}]}
        note = give.note(job, result, {'s3': [1, 2]})
        self.assertIn('1. CV, pages 1 and 2', note)
        self.assertIn('Still to come: Degree transcript, Degree certificate, English language certificate and References.', note)
        self.assertTrue(note.endswith('Kind regards,\nLi Ng'))
        pages = plan.layout(job)['pages']
        self.assertEqual(give.index(job, [{'name': 'Ng.pdf', 'pages': pages, 'start': 1}]).split('\r\n')[2], '2,CV,"my, cv.pdf",2,90 degrees')
        self.assertEqual(give.index(job, [{'name': f'{n}.pdf', 'pages': pages[:1], 'start': n} for n in (1, 2)]).split('\r\n')[0::2], ['\ufeffSaved in,Page,Document,From file,Page in that file,Turned', '2.pdf,2,CV,"my, cv.pdf",1,', ])


if __name__ == '__main__':
    unittest.main()
