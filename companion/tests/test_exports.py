"""Exports (CSV, Markdown, Word, zip) and saving and opening projects."""

import io
import json
import unittest
import zipfile
from datetime import datetime, timezone

from in_their_words import docx as D
from in_their_words import model as M

from .support import sample_project


def rows_of(csv_text):
    return M.parse_csv(csv_text)


class Csvs(unittest.TestCase):
    def setUp(self):
        self.p = sample_project()

    def check(self, text, header, n=None):
        self.assertTrue(text.startswith('\ufeff'))
        self.assertTrue(text.endswith('\r\n'))
        rows = rows_of(text)
        self.assertEqual(rows[0], header)
        if n is not None:
            self.assertEqual(len(rows) - 1, n)
        return rows

    def test_coded_excerpts(self):
        rows = self.check(M.segments_csv(self.p), ['Participant', 'Transcript', 'Speaker', 'Time', 'Theme', 'Code', 'Excerpt',
                                                   'Memo', 'Starred', 'How coded'], len(self.p['segments']))
        self.assertEqual(rows[1][:4], ['P01', 'P01', 'P01', '0:41'])  # anonymised: no file names
        self.p['settings']['anonymise'] = False
        self.assertEqual(rows_of(M.segments_csv(self.p))[1][1:3], ['interview-01-priya-lund.vtt', 'Priya Lund'])

    def test_codebook(self):
        rows = self.check(M.codebook_csv(self.p), ['Theme', 'Code', 'Definition', 'Include when', 'Exclude when', 'Keywords',
                                                   'Colour', 'Excerpts', 'Participants'], 15)
        self.assertEqual(rows[1][6], 'yellow')

    def test_framework_matrix(self):
        themes = [t['name'] for t in self.p['codebook']['themes']]
        header = ['Participant', 'Role', 'Sector', 'Organisation size', 'Pilot outcome', 'Interview date'] + [
            t + part for t in themes for part in (' (excerpts)', ' (summary)')]
        rows = self.check(M.matrix_csv(self.p), header, 8)
        self.assertEqual(rows[1][0], 'P01')
        self.assertEqual(sum(int(x) for r in rows[1:] for x in r[6::2]), len(self.p['segments']))

    def test_agreement_and_quote_check(self):
        rows = self.check(M.agreement_csv(self.p), ['Code', 'Theme', 'Cohen kappa', 'Agreement', 'Strength', 'Both coded',
                                                    'Only you', 'Only second coder', 'Neither'], 16)
        self.assertEqual(rows[-1][:5], ['All codes (pooled before discussion)', '', '0.54', '97.3%', 'moderate'])
        rows = self.check(M.quote_check_csv(self.p), ['Line', 'Their reference', 'Their code', 'Your code', 'Quote', 'Found',
                                                      'Similarity', 'In transcript', 'Closest passage'], 43)
        self.assertEqual(rows[1][5:8], ['Word for word', '100%', 'P01'])
        empty = M.new_project('Nothing')
        self.assertEqual(rows_of(M.agreement_csv(empty)), [rows_of(M.agreement_csv(self.p))[0]])

    def test_findings_markdown(self):
        md = M.findings_markdown(self.p)
        self.assertTrue(md.startswith('# Study: findings draft\n\n## Method\n\n8 interview transcripts'))
        self.assertIn('## Value nobody could show\n\n_Raised by 7 of 8 participants (12 excerpts)._', md)
        self.assertIn('> \u201c', md)


class Word(unittest.TestCase):
    def test_findings_docx_opens_and_holds_the_headings(self):
        p = sample_project()
        data = D.build_docx(D.findings_blocks(p), p['name'] + ': findings')
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertIsNone(z.testzip())
        self.assertEqual(z.namelist(), ['[Content_Types].xml', '_rels/.rels', 'word/document.xml',
                                        'word/_rels/document.xml.rels', 'word/styles.xml', 'docProps/core.xml'])
        doc = z.read('word/document.xml').decode('utf-8')
        for heading in ['Study: findings draft', 'Method', 'Value nobody could show']:
            self.assertIn('<w:t xml:space="preserve">' + heading + '</w:t>', doc)
        self.assertIn('<w:pStyle w:val="Quote"/>', doc)
        styles = z.read('word/styles.xml').decode('utf-8')
        for sid in ('Title', 'Heading1', 'Heading2', 'Quote'):
            self.assertIn('w:styleId="%s"' % sid, styles)
        self.assertIn('<dc:title>Study: findings</dc:title>', z.read('docProps/core.xml').decode('utf-8'))
        self.assertIn('Value nobody could show', M.docx_text(data))  # the model can read its own documents

    def test_codebook_docx_has_one_table_per_theme(self):
        p = sample_project()
        doc = zipfile.ZipFile(io.BytesIO(D.build_docx(D.codebook_blocks(p), 'cb'))).read('word/document.xml').decode()
        self.assertEqual(doc.count('<w:tbl>'), 6)
        self.assertIn('<w:t xml:space="preserve">Benefits hard to measure</w:t>', doc)

    def test_text_is_escaped(self):
        xml = D.run_xml('A & B <c> "d"', {'b': True, 'i': True, 'colour': '555555', 'size': 18})
        self.assertEqual(xml, '<w:r><w:rPr><w:b/><w:i/><w:color w:val="555555"/><w:sz w:val="18"/></w:rPr><w:t xml:space='
                              '"preserve">A &amp; B &lt;c&gt; &quot;d&quot;</w:t></w:r>')


class Zips(unittest.TestCase):
    def test_transcripts_zip_names_and_contents(self):
        p = sample_project()
        z = zipfile.ZipFile(io.BytesIO(M.transcripts_zip(p, True)))
        self.assertEqual(z.namelist(), ['P0%d.txt' % i for i in range(1, 9)])
        text = z.read('P05.txt').decode('utf-8')
        self.assertTrue(text.startswith('\ufeffP05 transcript\r\n'))
        self.assertNotIn('Aisha', text)
        real = zipfile.ZipFile(io.BytesIO(M.transcripts_zip(p, False))).namelist()
        self.assertIn('Hannah Weir interview (otter).txt', real)

    def test_reading_a_zip_written_by_the_model(self):
        z = M.read_zip(M.make_zip([('a/b.txt', 'hello'), ('c.bin', b'\x00\x01')]))
        self.assertEqual(z.names, ['a/b.txt', 'c.bin'])
        self.assertEqual(z.read('a/b.txt'), b'hello')
        self.assertIsNone(z.read('missing'))


class Projects(unittest.TestCase):
    def test_save_then_open_gives_the_same_project(self):
        p = sample_project()
        text = M.to_json(p, datetime(2026, 12, 9, 10, 30, 5, tzinfo=timezone.utc))
        o = json.loads(text)
        self.assertEqual((o['app'], o['version'], o['saved']), ('in-their-words', 1, '2026-12-09T10:30:05Z'))
        self.assertTrue(text.startswith('{\n "app": "in-their-words",'))
        q = M.from_json(text)
        self.assertEqual(q['segments'], p['segments'])
        self.assertEqual(q['codebook'], p['codebook'])
        self.assertEqual(M.agreement(q)['pooled'], M.agreement(p)['pooled'])
        self.assertEqual(M.segments_csv(q), M.segments_csv(p))

    def test_opening_drops_bad_segments_and_fills_gaps(self):
        p = sample_project(False)
        o = json.loads(M.to_json(p))
        o['segments'].append({'tid': 't99', 'from': 0, 'to': 0, 'code': o['codebook']['codes'][0]['id']})
        o['segments'].append({'tid': 't1', 'from': 0, 'to': 9999, 'code': o['codebook']['codes'][0]['id']})
        del o['transcripts'][0]['attrs']
        del o['codebook']['codes'][0]['keywords']
        q = M.from_json('\ufeff' + json.dumps(o))
        self.assertEqual(len(q['segments']), len(p['segments']))
        self.assertEqual(q['transcripts'][0]['attrs'], {})
        self.assertEqual(q['codebook']['codes'][0]['keywords'], [])

    def test_files_that_are_not_projects(self):
        self.assertRaisesRegex(ValueError, 'not valid JSON', M.from_json, '{nope')
        self.assertRaisesRegex(ValueError, 'not saved by In their words', M.from_json, '{"app": "other"}')
        self.assertRaisesRegex(ValueError, 'newer version', M.from_json, '{"app": "in-their-words", "version": 2}')


if __name__ == '__main__':
    unittest.main()
