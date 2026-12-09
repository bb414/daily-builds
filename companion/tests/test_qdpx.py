"""The REFI-QDA exchange file: structure, positions and repeatability."""

import io
import unittest
import xml.etree.ElementTree as ET
import zipfile

from in_their_words import model as M
from in_their_words import qdpx as Q

from .support import sample_project

NS = {'q': 'urn:QDA-XML:project:1.0'}


def open_qdpx(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return z, ET.fromstring(z.read('project.qde'))


class Qdpx(unittest.TestCase):
    def setUp(self):
        self.p = sample_project()
        tid = self.p['transcripts'][0]['id']
        # An excerpt running across the interviewer's turn and the next answer.
        M.add_coding(self.p, tid, 0, 3, self.p['codebook']['codes'][0]['id'], 'me')

    def expected_pieces(self, t, anon):
        out = []
        for seg in (s for s in self.p['segments'] if s['tid'] == t['id']):
            for _, a, b in Q.selections(t, seg):
                txt = ' '.join(t['sentences'][k]['text'] for k in range(a, b + 1))
                if anon:
                    txt = ' '.join(M.redact(self.p, t['sentences'][k]['text']) for k in range(a, b + 1))
                out.append((seg['code'], txt))
        return out

    def check(self, anon):
        z, root = open_qdpx(Q.qdpx_bytes(self.p, anon=anon, user='Ana', when='2026-12-09T10:00:00Z'))
        self.assertEqual(root.tag, '{urn:QDA-XML:project:1.0}Project')
        self.assertEqual((root.get('name'), root.get('origin'), root.get('creationDateTime')),
                         ('Study', 'In their words', '2026-12-09T10:00:00Z'))
        user = root.find('q:Users/q:User', NS)
        self.assertEqual(user.get('name'), 'Ana')
        code_name = {}
        for theme_el in root.findall('q:CodeBook/q:Codes/q:Code', NS):
            self.assertEqual(theme_el.get('isCodable'), 'true')
            self.assertRegex(theme_el.get('color'), '^#[0-9A-F]{6}$')
            for c in theme_el.findall('q:Code', NS):
                code_name[c.get('guid')] = c.get('name')
                self.assertTrue(c.find('q:Description', NS).text)
        self.assertEqual(sorted(code_name.values()), sorted(c['name'] for c in self.p['codebook']['codes']))
        by_name = {c['name']: c['id'] for c in self.p['codebook']['codes']}
        sources = root.findall('q:Sources/q:TextSource', NS)
        self.assertEqual(len(sources), len(self.p['transcripts']))
        total = 0
        for src, t in zip(sources, self.p['transcripts']):
            path = src.get('plainTextPath')
            self.assertEqual(path, 'internal://' + src.get('guid') + '.txt')
            text = z.read('sources/' + src.get('guid') + '.txt').decode('utf-8')
            got = []
            for sel in src.findall('q:PlainTextSelection', NS):
                a, b = int(sel.get('startPosition')), int(sel.get('endPosition'))
                ref = sel.find('q:Coding/q:CodeRef', NS).get('targetGUID')
                got.append((by_name[code_name[ref]], text[a:b]))
                self.assertEqual(sel.get('creatingUser'), user.get('guid'))
            self.assertEqual(got, self.expected_pieces(t, anon))
            total += len(got)
        return total, text

    def test_every_selection_picks_out_its_excerpt(self):
        total, _ = self.check(False)
        self.assertGreater(total, len(self.p['segments']))  # the excerpt across two turns became two selections

    def test_anonymised_sources(self):
        _, text = self.check(True)
        self.assertNotIn('Rob', text.split(': ', 1)[0])
        self.assertTrue(text.startswith('Interviewer: '))

    def test_pieces_joined_give_the_segment_text(self):
        t = self.p['transcripts'][0]
        text, spans = Q.source_text(self.p, t, False)
        for seg in (s for s in self.p['segments'] if s['tid'] == t['id']):
            pieces = [text[spans[a][0]:spans[b][1]] for _, a, b in Q.selections(t, seg)]
            self.assertEqual(' '.join(pieces), M.segment_text(self.p, seg))

    def test_positions_count_code_points(self):
        p = M.new_project('Emoji')
        M.add_transcript(p, 'a.txt', 'Q: Good?\nA: Yes \U0001f44d. Very good.\n')
        M.add_coding(p, p['transcripts'][0]['id'], 2, 2, M.add_code(p, 'Praise')['id'])
        z, root = open_qdpx(Q.qdpx_bytes(p, anon=False))
        sel = root.find('.//q:PlainTextSelection', NS)
        text = z.read('sources/' + root.find('.//q:TextSource', NS).get('guid') + '.txt').decode('utf-8')
        self.assertEqual(text[int(sel.get('startPosition')):int(sel.get('endPosition'))], 'Very good.')

    def test_exports_are_repeatable(self):
        a = Q.qdpx_bytes(self.p, when='2026-12-09T10:00:00Z')
        b = Q.qdpx_bytes(M.from_json(M.to_json(self.p)), when='2026-12-09T10:00:00Z')
        self.assertEqual(a, b)
        guids = [e.get('guid') for e in open_qdpx(a)[1].iter() if e.get('guid')]
        self.assertEqual(len(guids), len(set(guids)))


if __name__ == '__main__':
    unittest.main()
