"""Word documents: what the sample letter hides, finding, redacting and
proving (as tests/js/docx.test.js expects)."""

import unittest

from underneath import docx as D
from underneath import js
from underneath import page as G
from underneath import rules as R

from .helpers import read, sample


def letter():
    return D.unzip(read(sample('reference-letter.docx')))


def opts(rules):
    return {'kinds': rules['kinds'], 'words': rules['words'], 'keep': rules['keep']}


class Letter(unittest.TestCase):
    def test_what_the_sample_letter_carries(self):
        inv = D.docx_inventory(letter())
        ids = [i['id'] for i in inv['items']]
        for id_ in ('blackbox', 'changes', 'comments', 'hidden', 'metadata', 'templatepath', 'people', 'thumbnail', 'rsids', 'links'):
            self.assertIn(id_, ids)
        self.assertIn('two late payments', next(i for i in inv['items'] if i['id'] == 'changes')['samples'][0])
        self.assertIn('9 Cobb Lane', next(i for i in inv['items'] if i['id'] == 'blackbox')['samples'][0])
        self.assertEqual(inv['props']['creator'], 'Harriet Lowe')

    def test_commenters_and_editors_are_named_separately(self):
        doc = ('<w:document><w:body><w:p><w:ins w:author="Editor One"><w:r><w:t>new</w:t></w:r></w:ins>'
               '<w:r><w:rPr><w:rPrChange w:author="Formatter"/></w:rPr><w:t>bold</w:t></w:r></w:p></w:body></w:document>')
        comments = ('<w:comments><w:comment w:id="1" w:author="Ada Okafor"><w:p/></w:comment><w:comment w:id="2" w:author="Harriet Lowe"><w:p/></w:comment>'
                    '<w:comment w:id="3" w:author="Ada Okafor"><w:p/></w:comment></w:comments>')
        items = {i['id']: i['detail'] for i in D.docx_inventory([{'name': 'word/document.xml', 'data': doc.encode()},
                                                                 {'name': 'word/comments.xml', 'data': comments.encode()}])['items']}
        self.assertEqual(items['comments'], '3 comments, by Ada Okafor, Harriet Lowe.')
        self.assertTrue(items['changes'].startswith('1 insertion, by Editor One.'), 'commenters and formatting changes are not editors')

    def test_finds_including_words_blacked_out_with_highlighting(self):
        rules = R.default_rules()
        found = D.docx_find_list(letter(), rules, opts(rules))
        got = [f['kind'] + ':' + f['text'] for f in found]
        for want in ('phone:07700 900461', 'email:harriet@larchrow.example', 'dob:14/07/2003', 'covered:9 Cobb Lane, Lewes BN7 2QQ'):
            self.assertIn(want, got)
        self.assertTrue(all(f['key'] == '%s|%d|%d|%d' % (f['part'], f['para'], f['start'], f['end']) for f in found))

    def test_sealing_the_letter(self):
        rules = R.default_rules()
        rules['words'] = ['Harriet Lowe']
        res = D.docx_redact(letter(), rules, opts(rules), set())
        back = D.unzip(D.zip_entries(res['entries']))
        text = D.docx_all_text(back)
        self.assertEqual(G.prove_gone(res['log'], text)['left'], [])
        self.assertNotIn('late payments', text, 'the deleted sentence is gone')
        self.assertNotIn('Mira asked me not to', text, 'the comment is gone')
        self.assertNotIn('DPS 4471902', text, 'hidden text is gone')
        self.assertNotIn('hlowe', text, 'the template path is gone')
        self.assertFalse(any('thumbnail' in e['name'] for e in back), 'the preview picture is gone')
        self.assertEqual(D.docx_inventory(back)['items'], [])
        body = '\n'.join(D.docx_read_parts(back, rules)[0]['paras'])
        self.assertIn('She has always paid in full.', body, 'the insertion is kept')
        self.assertIn('Telephone \u2588\u2588\u2588\u2588\u2588\u2588, email \u2588\u2588\u2588\u2588\u2588\u2588', body)

    def test_unticked_finds_stay_and_labels_replace_blocks(self):
        rules = R.default_rules()
        rules['style']['label'] = True
        entries = letter()
        phone = next(f for f in D.docx_find_list(entries, rules, opts(rules)) if f['kind'] == 'phone')
        res = D.docx_redact(entries, rules, opts(rules), {phone['key']})
        body = '\n'.join(D.docx_read_parts(res['entries'], rules)[0]['paras'])
        self.assertIn('Telephone 07700 900461, email [Email]', body)
        self.assertIn('my mobile is [Phone]', body)

    def test_taking_links_out_blanks_every_link_address(self):
        rules = R.default_rules()
        rules['kinds'] = {'phone': True}
        kept = D.docx_redact(letter(), rules, opts(rules), set())
        self.assertIn('mailto:harriet@larchrow.example', D.docx_all_text(kept['entries']), 'links stay unless asked')
        rules['extras']['links'] = True
        gone = D.docx_redact(letter(), rules, opts(rules), set())
        self.assertNotIn('mailto:', D.docx_all_text(gone['entries']))
        self.assertEqual(gone['counts']['links'], 1)

    def test_properties_keep_their_layout(self):
        xml = '<cp:coreProperties>\n  <cp:revision>9</cp:revision>\n  <dc:title>T</dc:title>\n</cp:coreProperties>'
        out = D.docx_redact([{'name': 'docProps/core.xml', 'data': js.utf8(xml)}], R.default_rules(), {'kinds': {}}, set())
        self.assertEqual(out['entries'][0]['data'].decode(), '<cp:coreProperties>\n  <cp:revision>1</cp:revision>\n  <dc:title></dc:title>\n</cp:coreProperties>')

    def test_keeping_tracked_changes_still_redacts_inside_them(self):
        rules = R.default_rules()
        rules['extras']['changes'] = False
        rules['words'] = ['late payments']
        text = D.docx_all_text(D.docx_redact(letter(), rules, opts(rules), set())['entries'])
        self.assertIn('There were two', text)
        self.assertNotIn('late payments', text)


class Pieces(unittest.TestCase):
    def test_a_word_split_across_runs_is_redacted_as_one(self):
        xml = '<w:document><w:body><w:p><w:r><w:t>Account 3192</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>6604 here</w:t></w:r></w:p></w:body></w:document>'
        res = D.docx_redact([{'name': 'word/document.xml', 'data': js.utf8(xml)}], R.default_rules(), {'kinds': {'account': True}}, set())
        out = res['entries'][0]['data'].decode('utf-8')
        self.assertIn('<w:t xml:space="preserve">Account \u2588\u2588\u2588\u2588\u2588\u2588</w:t>', out)
        self.assertIn('<w:t xml:space="preserve"> here</w:t>', out)

    def test_xml_survives_a_round_trip(self):
        src = '<a x="1 &amp; 2"><b>Tom &amp; Jerry &lt;3</b></a>'
        self.assertEqual(D.xml_join(D.xml_tokens(src)), src)
        self.assertEqual(D.decode_xml('Tom &amp; Jerry &#x41;&#66;'), 'Tom & Jerry AB')
        self.assertEqual(D.attr('<w:t w:val="a &quot;b&quot;">', 'w:val'), 'a "b"')
        self.assertEqual(D.set_attr('<x Target="a" Target="b"/>', 'Target', '#'), '<x Target="#" Target="b"/>')

    def test_damaged_and_locked_word_files_give_plain_messages(self):
        data = bytearray(read(sample('reference-letter.docx')))
        for i in range(len(data) - 22, 0, -1):
            if data[i:i + 4] == b'PK\x01\x02':
                data[i + 8] |= 1
                break
        with self.assertRaisesRegex(D.DocxError, 'password-protected'):
            D.unzip(bytes(data))
        cut = D.unzip(read(sample('reference-letter.docx'))[:2000])
        self.assertTrue(cut.rescued, 'a file cut short is read from the parts that survived')
        self.assertEqual(cut[0]['name'], '[Content_Types].xml')
        with self.assertRaisesRegex(D.DocxError, 'not a complete zip'):
            D.unzip(bytes([1, 2, 3, 4, 5]))

    def test_zip_round_trip(self):
        z = D.zip_entries([{'name': 'a.txt', 'data': 'hello ' * 50}, {'name': 'dir/b.txt', 'data': b'\x01\x02\x03'}, {'name': 'c.bin', 'data': b'x' * 100, 'store': True}])
        back = D.unzip(z)
        self.assertEqual([e['name'] for e in back], ['a.txt', 'dir/b.txt', 'c.bin'])
        self.assertEqual(back[0]['data'], b'hello ' * 50)
        self.assertFalse(getattr(back, 'rescued', False))
        self.assertEqual([e['name'] for e in D.unzip(z[:-30])], ['a.txt', 'dir/b.txt', 'c.bin'])


if __name__ == '__main__':
    unittest.main()
