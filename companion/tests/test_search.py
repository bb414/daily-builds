"""Searching every transcript with keyword in context and coding the hits,
the coding pack for a colleague, and their project back as the second coder;
with the search, pack, second and agree commands. The expectations follow
tests/test_model_search.js and tests/test_model_pack.js, and the other
values were checked against the browser app's model."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from in_their_words import agree as AG
from in_their_words import cli
from in_their_words import model as M

from .support import SAMPLE

ELLIPSIS = '\u2026'


def search_study():
    p = M.new_project('Search test')
    M.add_transcript(p, 'interview-01.txt', 'Interviewer: How was the budget?\nAlex Moss: The budget was tight. We measured '
                     'nothing before the pilot. The business case came later.\nInterviewer: And funding?\nAlex Moss: '
                     'Funding was one-off money. Alex Moss said we were measuring the wrong thing.')
    M.add_transcript(p, 'interview-02.txt', 'Interviewer: Tell me more.\nBea Hart: Our Business Case was never signed. '
                     'Budgets were frozen.')
    M.merge_codebook(p, M.parse_codebook('Theme,Code\nMoney,Funding\nValue,No baseline')['codebook'])
    return p


def pack_study():
    p = M.new_project('Pack test')
    M.add_transcript(p, 'interview-01.txt', 'Interviewer: Tell me about your role.\nPriya Lund: I work at Kestrelmoor '
                     'Mutual. Our budget was cut. Nobody owned it after the pilot.')
    M.add_transcript(p, 'interview-02.txt', 'Interviewer: And you?\nTom Achebe: The data was a mess. We had no baseline.')
    M.merge_codebook(p, M.parse_codebook('Theme,Code\nMoney,Budget\nOwnership,No owner\nData,Data mess')['codebook'])

    def code(n):
        return next(c['id'] for c in p['codebook']['codes'] if c['name'] == n)
    M.add_coding(p, p['transcripts'][0]['id'], 2, 2, code('Budget'))
    M.add_coding(p, p['transcripts'][0]['id'], 3, 3, code('No owner'))
    M.add_coding(p, p['transcripts'][1]['id'], 1, 1, code('Data mess'))
    return p, code


def where(p, hits):
    return [([t['id'] for t in p['transcripts']].index(h['tid']), h['s']) for h in hits]


class Query(unittest.TestCase):
    def test_words_phrases_endings_and_or(self):
        q = M.parse_query('budget OR "business case" measur* and')
        self.assertEqual([(t['text'], t['seq'], t['prefix']) for t in q],
                         [('budget', ['budget'], False), ('business case', ['busin', 'cas'], False),
                          ('measur', ['measur'], True)])
        self.assertEqual(M.parse_query('  '), [])
        self.assertEqual(M.parse_query(None), [])

    def test_odd_queries(self):
        # An unclosed quote is a word; a star in quotes is dropped but not a
        # prefix; a star after two words is not a prefix; empty quotes are nothing.
        self.assertEqual([(t['text'], t['seq'], t['prefix']) for t in M.parse_query('"business case')],
                         [('"business', ['busin'], False), ('case', ['cas'], False)])
        self.assertEqual([(t['text'], t['prefix']) for t in M.parse_query('"data*" sign-off* "" ** caf\u00e9*')],
                         [('data', False), ('sign-off', False), ('caf\u00e9', True)])
        self.assertEqual(M.parse_query('caf\u00e9*')[0]['seq'], ['caf'])


class Searching(unittest.TestCase):
    def test_endings_interviewer_turns_and_marks(self):
        p = search_study()
        r = M.search(p, 'budget funding')
        self.assertEqual(where(p, r['hits']), [(0, 1), (0, 5), (1, 2)])
        self.assertEqual(r['cases'], 2)
        first = M.transcript_by_id(p, r['hits'][0]['tid'])['sentences'][r['hits'][0]['s']]['text']
        self.assertEqual(first[r['hits'][0]['spans'][0][0]:r['hits'][0]['spans'][0][1]], 'budget')
        self.assertEqual(len(M.search(p, 'budget', {'interviewer': True})['hits']), 3)

    def test_phrases_in_order_any_case_and_prefixes(self):
        p = search_study()
        self.assertEqual(len(M.search(p, '"business case"')['hits']), 2)
        self.assertEqual(len(M.search(p, '"case business"')['hits']), 0)
        m = M.search(p, 'measur*')
        self.assertEqual(len(m['hits']), 2)
        self.assertEqual(m['hits'][0]['terms'], ['measur'])

    def test_keyword_in_context(self):
        p = search_study()
        r = M.search(p, 'measuring')
        self.assertEqual(len(r['hits']), 2)  # measuring also finds measured
        k = M.kwic(p, r['hits'][1], True, 60)
        self.assertEqual(k['pid'], 'P01')
        self.assertEqual([x['hit'] for x in k['parts']], [False, True, False])
        self.assertEqual(k['parts'][1]['text'], 'measuring')
        self.assertEqual(k['parts'][0]['text'], 'P01 said we were ')
        self.assertEqual(M.kwic(p, r['hits'][1], True, 12)['parts'][0]['text'], ELLIPSIS + 'we were ')
        self.assertEqual(M.kwic(p, r['hits'][1], False, 12)['parts'][0]['text'], ELLIPSIS + 'we were ')
        self.assertEqual(M.kwic(p, r['hits'][1], False, 0)['parts'][0]['text'], 'Alex Moss said we were ')
        self.assertEqual(M.kwic(p, r['hits'][1], False, 5)['parts'][2]['text'], ' the' + ELLIPSIS)

    def test_offsets_count_as_the_app_counts(self):
        p = M.new_project('T')
        M.add_transcript(p, 'a.txt', 'Interviewer: Well?\nPat Jones: Honestly \U0001F600 the budget\u2019s gone, the '
                         'BUDGET.\nInterviewer: And?\nPat Jones: Fine.\n')
        r = M.search(p, 'budget')
        self.assertEqual(r['hits'][0]['spans'], [[16, 24], [35, 41]])
        self.assertEqual([x['text'] for x in M.kwic(p, r['hits'][0], False, 60)['parts']],
                         ['Honestly \U0001F600 the ', 'budget\u2019s', ' gone, the ', 'BUDGET', '.'])
        self.assertEqual(M.word_spans('\U0001F600 caf\u00e9 it\u2019s'),
                         [{'start': 3, 'end': 7, 'word': 'caf\u00e9', 'stem': 'caf'},
                          {'start': 8, 'end': 12, 'word': "it's", 'stem': 'it'}])

    def test_coding_the_hits(self):
        p = search_study()
        code = next(c['id'] for c in p['codebook']['codes'] if c['name'] == 'Funding')
        r = M.search(p, 'budget funding')
        self.assertEqual(M.code_hits(p, r['hits'][:1], code), 1)
        self.assertEqual(M.code_hits(p, r['hits'], code), 2)
        self.assertTrue(all(s['origin'] == 'search' for s in p['segments']))
        self.assertEqual([h['codes'] for h in M.search(p, 'budget')['hits']], [[code], [code]])

    def test_the_results_table_and_an_empty_search(self):
        p = search_study()
        csv = M.search_csv(p, 'budget')
        self.assertTrue(csv.startswith('\ufeffParticipant,Time,Sentence,Matched,Codes already on it\r\n'
                                       'P01,,The budget was tight.,budget,\r\n'))
        self.assertNotIn('Alex', csv)
        self.assertEqual(M.search(p, '')['hits'], [])
        self.assertEqual(M.search(p, 'or and'), {'terms': [], 'hits': [], 'cases': 0, 'byCase': {}})

    def test_the_sample(self):
        from .support import sample_project
        p = sample_project()
        r = M.search(p, 'budget funding')
        self.assertEqual((len(r['hits']), r['cases']), (6, 3))
        self.assertEqual(len(M.search(p, 'budget funding', {'interviewer': True})['hits']), 8)
        self.assertEqual([len(M.search(p, q)['hits']) for q in ('"business case"', 'measur*', 'data', 'trust OR "the board"')],
                         [0, 4, 7, 4])


class CodingPack(unittest.TestCase):
    def test_the_anonymised_copy(self):
        p, _ = pack_study()
        p['notes'][p['transcripts'][0]['id'] + '|th-money'] = 'Mentions Priya'
        a = M.anonymised_copy(p)
        self.assertEqual((a['segments'], a['notes'], a['redactions']), ([], {}, []))
        self.assertEqual([len(t['sentences']) for t in a['transcripts']], [len(t['sentences']) for t in p['transcripts']])
        everything = json.dumps(a['transcripts'], ensure_ascii=False)
        for w in ('Priya', 'Lund', 'Kestrelmoor', 'Tom', 'Achebe', 'interview-01.txt'):
            self.assertNotIn(w, everything)
        self.assertEqual([s['label'] for s in a['transcripts'][0]['speakers']], ['Interviewer', 'P01'])
        self.assertEqual(a['pack'], {'from': 'Pack test', 'transcripts': 2})
        self.assertEqual(a['name'], 'Pack test (coding pack)')
        self.assertEqual(p['segments'][0]['code'], a['codebook']['codes'][0]['id'])  # the codebook is copied as is

    def test_the_pack(self):
        p, _ = pack_study()
        z = M.read_zip(M.coding_pack(p))
        self.assertEqual(z.names, ['README.txt', 'starter-project.itw.json', 'codebook.csv', 'coding-template.csv',
                                   'transcripts/P01.txt', 'transcripts/P02.txt'])
        starter = M.from_json(M.decode_bytes(z.read('starter-project.itw.json'))['text'])
        self.assertEqual(starter['pack']['from'], 'Pack test')
        self.assertEqual(len(starter['codebook']['codes']), 3)
        self.assertIn('P01: I work at [organisation].', M.decode_bytes(z.read('transcripts/P01.txt'))['text'])
        self.assertIn('second coder', M.decode_bytes(z.read('README.txt'))['text'])
        self.assertEqual(M.parse_csv(M.decode_bytes(z.read('coding-template.csv'))['text'])[1][:2], ['P01', 'Budget'])
        empty = M.coding_pack_files(M.new_project('Empty'))
        self.assertEqual([n for n, _ in empty], ['README.txt', 'starter-project.itw.json', 'codebook.csv',
                                                 'coding-template.csv'])
        self.assertEqual(M.parse_csv(M.strip_bom(empty[3][1]))[1][:2], ['P01', 'Code name'])

    def test_a_saved_pack_keeps_its_note(self):
        p, _ = pack_study()
        self.assertEqual(M.from_json(M.to_json(M.anonymised_copy(p)))['pack'], {'from': 'Pack test', 'transcripts': 2})
        self.assertNotIn('pack', M.from_json(M.to_json(p)))


class ColleagueProject(unittest.TestCase):
    def test_placed_by_participant_and_sentence(self):
        p, code = pack_study()
        a = M.anonymised_copy(p)
        a['segments'].append({'tid': a['transcripts'][0]['id'], 'from': 2, 'to': 2, 'code': code('Budget'), 'memo': 'cut',
                              'star': False, 'origin': 'me'})
        a['segments'].append({'tid': a['transcripts'][1]['id'], 'from': 2, 'to': 2, 'code': code('Data mess'),
                              'memo': '', 'star': False, 'origin': 'me'})
        M.import_second_project(p, M.to_json(a), 'Colleague')
        self.assertEqual(p['second']['source'], 'project')
        self.assertEqual([(i['ref'], i['from'], i['status'], i['theirCode'], i['memo']) for i in p['second']['items']],
                         [('P01', 2, 'exact', 'Budget', 'cut'), ('P02', 2, 'exact', 'Data mess', '')])
        self.assertTrue(all('Priya' not in i['quote'] and 'Tom' not in i['quote'] for i in p['second']['items']))
        ag = M.agreement(p)
        self.assertEqual(len(ag['transcripts']), 2)
        self.assertTrue(ag['pooled'] is not None and ag['pooled'] < 1)
        self.assertGreaterEqual(len(p['second']['before']['disagreements']), 2)

    def test_missing_or_different_transcripts_are_left_out(self):
        p, code = pack_study()
        a = M.anonymised_copy(p)
        a['transcripts'][1]['sentences'].append({'turn': 1, 'text': 'Extra.'})
        a['transcripts'][0]['pid'] = 'P09'
        a['segments'].append({'tid': a['transcripts'][0]['id'], 'from': 1, 'to': 1, 'code': code('Budget'), 'memo': '',
                              'star': False, 'origin': 'me'})
        M.import_second_project(p, M.to_json(a), 'Colleague')
        self.assertEqual(p['second']['items'], [])
        self.assertEqual([w['reason'] for w in p['second']['warnings']],
                         ['No transcript P09 in your study, so their coding of it is left out',
                          'P02 has 4 sentences in their copy and 3 in yours, so their coding of it is left out'])

    def test_a_file_that_is_not_a_project_is_refused(self):
        p, _ = pack_study()
        with self.assertRaisesRegex(ValueError, 'not saved by In their words'):
            M.import_second_project(p, '{"app":"other"}', 'X')

    def test_agree_reads_a_coded_pack_the_same_way(self):
        p, code = pack_study()
        a = M.anonymised_copy(p)
        a['segments'].append({'tid': a['transcripts'][0]['id'], 'from': 2, 'to': 2, 'code': code('Budget'), 'memo': '',
                              'star': False, 'origin': 'me'})
        a['transcripts'][1]['sentences'].append({'turn': 1, 'text': 'Extra.'})
        coder = AG.coder_from_project(p, 'colleague', M.from_json(M.to_json(a)))
        self.assertEqual(coder['segments'], [{'tid': p['transcripts'][0]['id'], 'from': 2, 'to': 2, 'code': code('Budget')}])
        self.assertEqual(coder['warnings'], ['P02 has 4 sentences in their copy and 3 in yours, so their coding of it '
                                             'is left out'])
        M.import_second_project(p, M.to_json(a), 'Colleague')
        res = AG.agreement_many(p, [AG.own_coder(p, 'me'), coder])
        self.assertEqual(res['pairs'][0]['pooled'], M.agreement(p)['pooled'])


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Commands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='itw-search-')
        cls.project = os.path.join(cls.tmp, 'study.itw.json')
        run('build', SAMPLE, '-o', cls.project, '--recursive', '--second', 'assistant-coding.csv')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def read(self, name):
        with open(self.path(name), encoding='utf-8', newline='') as fh:
            return fh.read()

    def test_search_prints_keyword_in_context(self):
        code, out, _ = run('search', self.project, 'budget funding', '-o', self.path('hits.csv'))
        self.assertEqual(code, 0)
        self.assertIn('\u201cbudget\u201d or \u201cfunding\u201d (participants\u2019 words only): 6 sentences in 3 of 8 '
                      'interviews.', out)
        self.assertIn('\nP01\n  0:41  Saving ten minutes a claim sounds great, but nobody\'s [budget] actually goes down '
                      'by ten minutes.  (already coded: Benefits hard to measure)', out)
        self.assertIn('innovation [fund], so there was no [budget] line', out)
        p = M.from_json(self.read('study.itw.json'))
        self.assertEqual(M.strip_bom(self.read('hits.csv')), M.strip_bom(M.search_csv(p, 'budget funding')))

    def test_search_with_a_list_of_queries_and_coding(self):
        with open(self.path('queries.txt'), 'w', encoding='utf-8') as fh:
            fh.write('budget funding\n\n"business case"\r\nmeasur*\nOR\n')
        code, out, _ = run('search', self.project, '--queries', self.path('queries.txt'), '--quiet', '--interviewer',
                           '-o', self.path('many.csv'), '--code', 'funding cycle', '--save', self.path('coded.itw.json'))
        self.assertEqual(code, 0)
        self.assertIn('\u201cOR\u201d: nothing to search for.', out)
        self.assertIn('All 4 queries together:', out)
        self.assertIn('as \u201cFunding cycle mismatch\u201d, the nearest code to \u201cfunding cycle\u201d', out)
        rows = M.parse_csv(M.strip_bom(self.read('many.csv')))
        self.assertEqual(rows[0], ['Query', 'Participant', 'Time', 'Sentence', 'Matched', 'Codes already on it'])
        self.assertEqual({r[0] for r in rows[1:]}, {'budget funding', 'measur*'})
        before = M.from_json(self.read('study.itw.json'))
        after = M.from_json(self.read('coded.itw.json'))
        added = [s for s in after['segments'] if s['origin'] == 'search']
        self.assertGreater(len(added), 0)
        self.assertGreaterEqual(len(after['segments']), len(before['segments']))
        self.assertEqual(after['settings']['anonymise'], before['settings']['anonymise'])

    def test_search_refuses_a_loose_code_and_an_empty_query(self):
        code, _, err = run('search', self.project, 'trust', '--code', 'Nothing like it at all')
        self.assertEqual(code, 1)
        self.assertIn('too loose to code with', err)
        code, _, err = run('search', self.project)
        self.assertEqual(code, 1)
        self.assertIn('Give a query', err)

    def test_pack_and_second(self):
        code, out, _ = run('pack', self.project, '-o', self.path('pack.zip'))
        self.assertEqual(code, 0)
        self.assertIn('  transcripts/P08.txt', out)
        with open(self.path('pack.zip'), 'rb') as fh:
            z = M.read_zip(fh.read())
        self.assertEqual(len(z.names), 12)
        a = M.from_json(M.decode_bytes(z.read('starter-project.itw.json'))['text'])
        p = M.from_json(self.read('study.itw.json'))
        for t in M.decode_bytes(z.read('transcripts/P01.txt'))['text'], json.dumps(a['transcripts']):
            self.assertNotIn('Priya', t)
        pid = {t['id']: t['pid'] for t in p['transcripts']}
        theirs = {t['pid']: t['id'] for t in a['transcripts']}
        for i, s in enumerate(p['segments']):
            if i % 2:
                a['segments'].append({'tid': theirs[pid[s['tid']]], 'from': s['from'], 'to': s['to'], 'code': s['code'],
                                      'memo': '', 'star': False, 'origin': 'me'})
        with open(self.path('Sam.itw.json'), 'w', encoding='utf-8') as fh:
            fh.write(M.to_json(a))
        code, out, _ = run('second', self.project, self.path('Sam.itw.json'), '--save', self.path('with-sam.itw.json'),
                           '--limit', '3')
        self.assertEqual(code, 0)
        self.assertIn('Second coder Sam, from their project: 24 excerpts placed sentence by sentence.', out)
        self.assertIn('Agreement before any discussion: pooled Cohen\u2019s kappa', out)
        self.assertIn('open disagreements to discuss:', out)
        saved = M.from_json(self.read('with-sam.itw.json'))
        self.assertEqual((saved['second']['name'], saved['second']['source']), ('Sam', 'project'))
        code, out, _ = run('agree', self.path('Sam.itw.json'), self.project, '--project', self.project)
        self.assertEqual(code, 0)
        self.assertIn('Sam: 24 excerpts located (24 word for word', out)
        kappa = M.to_fixed(saved['second']['before']['pooled'], 2)
        self.assertIn('Pooled Cohen\u2019s kappa, A v B: %s' % kappa, out)

    def test_pack_replaces_names_in_participant_details(self):
        p = M.build_from_files([{'name': 'interview 1.txt', 'data': 'Interviewer: Where do you work?\nDana Whitfield: At '
                                 'Harlow Logistics.\nInterviewer: Ok.\nDana Whitfield: Yes.\n'},
                                {'name': 'participants.csv', 'data': 'Participant,Employer,Sector\nP1,Harlow Logistics,'
                                 'Retail\n'}], 'S')
        with open(self.path('employer.itw.json'), 'w', encoding='utf-8') as fh:
            fh.write(M.to_json(p))
        self.assertEqual(M.anonymised_copy(p)['transcripts'][0]['attrs'], {'Employer': '[organisation]',
                                                                           'Sector': 'Retail'})
        code, out, _ = run('pack', self.path('employer.itw.json'), '-o', self.path('employer.zip'))
        self.assertEqual(code, 0)
        with open(self.path('employer.zip'), 'rb') as fh:
            z = M.read_zip(fh.read())
        self.assertNotIn('Harlow', M.decode_bytes(z.read('starter-project.itw.json'))['text'])

    def test_second_from_a_coding_table(self):
        code, out, _ = run('second', self.project, os.path.join(SAMPLE, 'assistant-coding.csv'), '--name', 'Helper')
        self.assertEqual(code, 0)
        self.assertIn('Second coder Helper: 43 quotes, 34 word for word, 2 nearly, 4 paraphrased, 3 not in any transcript',
                      out)
        self.assertIn('pooled Cohen\u2019s kappa 0.54 (moderate', out)
        self.assertIn('39 open disagreements to discuss:', out)
        self.assertIn('Nothing is saved yet', out)


if __name__ == '__main__':
    unittest.main()
