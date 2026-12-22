"""Tests of the companion's modules and commands on the samples and hand-made edge cases.

    python3 -m unittest discover -s tests -p "test_*.py"
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import edgecases  # noqa: E402
from carboncopy import (archive, cli, containers, core, export, files, headers as hd, html, mime,  # noqa: E402
                        outlook, sources)

SAMPLES = os.path.join(ROOT, 'samples')
AWK = os.path.join(SAMPLES, 'awkward')


def sample(name):
    with open(os.path.join(SAMPLES, name), 'rb') as fh:
        return fh.read()


def read(name):
    return files.read_file(os.path.basename(name), sample(name))


def slurp(path, encoding=None):
    with open(path, 'rb') as fh:
        data = fh.read()
    return data.decode(encoding) if encoding else data


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, data):
        with open(self.path(name), 'wb') as fh:
            fh.write(data)
        return self.path(name)


class CoreTests(unittest.TestCase):
    def test_base64_keeps_going_past_damage(self):
        self.assertEqual(core.base64_decode(b'QU JD\r\n'), (b'ABC', False, False))
        self.assertEqual(core.base64_decode(b'QUI=QUI='), (b'ABAB', False, False))  # chunks encoded separately
        self.assertEqual(core.base64_decode(b'QU!JD'), (b'ABC', True, False))
        self.assertEqual(core.base64_decode(b'QUJDR'), (b'ABC', False, True))  # cut short mid-character
        self.assertEqual(core.base64_decode('-_8')[0], b'\xfb\xff')

    def test_quoted_printable(self):
        self.assertEqual(core.qp_decode(b'soft = \r\nbreak =\nend=3D=E2=82=AC =ZZ ='), 'soft break end=\u20ac =ZZ '.encode('utf-8'))

    def test_windows_1252_reads_the_bytes_python_cannot(self):
        text, charset, note = core.decode_text(b'\x80\x81\x8d\x8f\x90\x9d', 'ISO-8859-1')
        self.assertEqual((text, charset, note), ('\u20ac\x81\x8d\x8f\x90\x9d', 'windows-1252', None))

    def test_charset_labels_and_fallbacks(self):
        self.assertEqual(core.decode_text(b'caf\xe9', 'latin1')[0], 'caf\u00e9')
        self.assertEqual(core.decode_text(b'\x80', 'gb2312')[0], '\u20ac')
        self.assertEqual(core.decode_text('\u20ac'.encode(), 'x-made-up')[1:], ('utf-8', 'unknown-charset'))
        self.assertEqual(core.decode_text(b'caf\xe9', 'utf-8')[2], 'wrong-charset')
        self.assertEqual(core.decode_text(b'caf\xe9', None)[2], 'no-charset')
        self.assertEqual(core.decode_text(b'+AKM-1 a+-b', 'utf-7')[0], '\u00a31 a+b')
        self.assertEqual(core.decode_text(b'\xef\xbb\xbfhi', 'utf-8')[0], 'hi')
        self.assertIsNone(core.get_decoder('hz-gb-2312'))

    def test_utf16_units_as_javascript_counts_them(self):
        s = 'a\U0001F600b'
        self.assertEqual(core.js_len(s), 4)
        self.assertEqual(core.js_slice(s, 0, 2), 'a\ud83d')
        self.assertEqual(core.utf8_bytes(core.js_slice(s, 0, 2)), b'a\xef\xbf\xbd')
        self.assertEqual(core.trim('\ufeff x\u2028'), 'x')
        self.assertEqual(core.trim('\x1cx'), '\x1cx')  # not white space to JavaScript

    def test_dates_overflow_as_date_utc_does(self):
        self.assertEqual(core.date_utc(2026, 1, 31), core.date_utc(2026, 2, 3))
        self.assertEqual(core.iso_utc(core.date_utc(99, 0, 1)), '1999-01-01T00:00:00Z')
        self.assertEqual(core.iso_utc(core.date_utc(10000, 0, 1, 0, 0, 1) + 5), '+010000-01-01T00:00:01.005Z')
        self.assertEqual(core.to_fixed(1.25, 1), '1.3')
        self.assertEqual(core.to_fixed(0.125, 2), '0.13')
        self.assertEqual(export.human_size(1280), '1.3 KB')


class HeaderTests(unittest.TestCase):
    def test_encoded_words_split_across_a_character(self):
        self.assertEqual(hd.decode_words('=?utf-8?B?Q2Fmw6kg4oI=?= =?UTF-8?B?rA==?= =?iso-8859-1?Q?x=E9_y?='), 'Caf\u00e9 \u20acx\u00e9 y')

    def test_rfc2231_continuations_and_quoting(self):
        value, params = hd.parse_params("attachment; filename*0*=utf-8''%E2%82%AC%20rate; filename*1=\" card.pdf\"; a=\"x\\\"y;z\"")
        self.assertEqual((value, params['filename'], params['a']), ('attachment', '\u20ac rate card.pdf', 'x"y;z'))
        self.assertEqual(hd.parse_params("attachment; filename*=utf-8''\U0001F600.pdf")[1]['filename'], '\U0001F600.pdf')
        self.assertEqual(hd.parse_params('text/plain; __proto__*0=x; charset=utf-8')[1]['charset'], 'utf-8')

    def test_address_lists(self):
        got = hd.parse_address_list('"Smith, J." <j@x.example>, Team: a@x.example, b@x.example (Bea);, undisclosed-recipients:;')
        self.assertEqual([(a.name, a.address) for a in got], [('Smith, J.', 'j@x.example'), ('', 'a@x.example'), ('Bea', 'b@x.example')])

    def test_dates_in_the_forms_mail_programs_write(self):
        self.assertEqual(hd.parse_date('Mon, 2 Jan 06 10:00:00 +0100')[1:], (60, False))
        self.assertEqual(core.iso_utc(hd.parse_date('2 Jan 999 10:00')[0]), '2899-01-02T10:00:00Z')
        self.assertTrue(hd.parse_date('Tue Mar  3 10:11:12 2020')[2])
        self.assertIsNone(hd.parse_date('2026-04-31T10:00:00Z'))  # 31 April does not exist
        self.assertIsNone(hd.parse_date('Tue, 31 Feb 2026 10:00:00 +0000'))
        self.assertIsNone(hd.parse_date('1 Jan 2026 25:00 +0000'))
        ms, off, _ = hd.parse_date('Thu, 12 Nov 2026 10:42:07 -0500 (EST)')
        self.assertEqual(hd.rfc2822_date(ms, off), 'Thu, 12 Nov 2026 10:42:07 -0500')


class EdgeFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        cls.paths = {os.path.basename(p): p for p in edgecases.build(cls.folder)}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def read(self, name):
        with open(self.paths[name], 'rb') as fh:
            return files.read_file(name, fh.read())

    def one(self, name):
        f, msgs = self.read(name)
        self.assertEqual(len(msgs), 1, name)
        return msgs[0]


class MimeTests(EdgeFiles):
    def test_invalid_base64_is_kept_and_noted(self):
        m = self.one('mime-tree.eml')
        self.assertIn('damaged-base64', [n.code for n in m.notes])
        self.assertIn('report.pdf', [a.name for a in m.attachments])

    def test_unknown_charset_is_noted(self):
        m = self.one('cs-unknown.eml')
        self.assertEqual((m.text, [n.code for n in m.notes]), ('Caf\u00e9 \u20ac', ['unknown-charset']))

    def test_missing_end_marker_and_cut_short(self):
        self.assertEqual([n.code for n in read('awkward/no-end-boundary.eml')[1][0].notes], ['no-end-boundary', 'wrong-charset'])
        self.assertTrue(self.one('mime-cut.eml').flags.get('cutShort'))

    def test_attached_message_inline_picture_and_calendar(self):
        m = self.one('mime-tree.eml')
        nested = next(a for a in m.attachments if a.nested is not None)
        self.assertEqual((nested.name, [a.name for a in nested.nested.attachments]), ('Inner.eml', ['inner.pdf']))
        self.assertNotIn('pic2.png', [a.name for a in files.visible_attachments(m)])  # shown in the text instead
        self.assertEqual(m.calendar[0]['summary'], 'Meet, talk')
        self.assertIn('Caf\u00e9 & \U0001F600 \U0001F600 \U0001F600', html.html_to_text(m.html))

    def test_uuencoded_files_in_the_text(self):
        m = self.one('mime-uu-text.eml')
        self.assertEqual([(a.name, a.data) for a in m.attachments], [('notes.txt', b'Line one\nLine two\n'), ('two.bin', b'\x00\x01\x02')])
        self.assertIn('[notes.txt taken out as a file]', m.text)


class OutlookTests(EdgeFiles):
    def test_msg_with_only_an_rtf_body(self):
        m = self.one('msg-rtf-only.msg')
        self.assertEqual([n.code for n in m.notes], ['rtf-body'])
        self.assertTrue(m.text.startswith('Caf\u0439 \u20ac \U0001F600 A\u2014B\u2013C \u2018q\u2019\u0393\u0394\ttab'))  # \\ansicpg1251
        self.assertEqual(core.iso_utc(m.date_ms), '2026-12-04T08:31:02.789Z')

    def test_truncated_msg_never_crashes(self):
        whole = sample('Sponsorship terms 2027.msg')
        for n in (0, 8, 511, 512, 1024, 3000, 6000, 9000, len(whole) - 1):
            f, msgs = files.read_file('cut.msg', whole[:n])
            self.assertTrue(f.error or msgs, n)
        self.assertEqual(read('awkward/damaged.msg')[0].error['code'], 'damaged-msg')

    def test_winmail_dat(self):
        f, (m,) = read('winmail.dat')
        self.assertEqual([a.name for a in files.visible_attachments(m)],
                         ['Check-out inventory 14B.pdf', 'Deposit protection certificate.pdf', 'Meter readings 30 November.csv'])
        self.assertIn('There are no deductions.', m.text)
        self.assertEqual([n.code for n in m.notes], ['rtf-body', 'tnef-opened'])

    def test_forward_holds_the_original_with_its_attachment(self):
        m = read('FW Invoice HR-2026-114.msg')[1][0]
        self.assertIn('html-from-rtf', [n.code for n in m.notes])
        inner = m.attachments[0].nested
        self.assertEqual((inner.from_.address, inner.attachments[0].name), ('accounts@haldenrook.example', 'Invoice HR-2026-114.pdf'))
        again = mime.message_from_mime(m.attachments[0].data)
        self.assertEqual(again.attachments[0].data, inner.attachments[0].data)

    def test_compressed_rtf(self):
        rtf = edgecases.RTF_TEXT
        self.assertEqual(outlook.decompress_rtf(edgecases.W.lzfu_compress(rtf)), rtf)
        self.assertEqual(outlook.decompress_rtf(edgecases.W.mela_wrap(b'{\\rtf1 x}')), b'{\\rtf1 x}')
        self.assertEqual(outlook.rtf_convert(b'{\\rtf1\\ansi Hello \\constructor world}')['text'], 'Hello world')

    def test_outlook_item_kinds(self):
        m = self.one('msg-kinds.msg')
        self.assertEqual([n.code for n in m.notes], ['no-date', 'by-reference', 'ole-object', 'meeting', 'rights-protected'])
        self.assertEqual((m.to[0].address, m.bcc[0].address), ('', 'blind@x.example'))


class HtmlTests(unittest.TestCase):
    def test_sanitiser(self):
        doc, stats = html.sanitise_html('<body onload="x()"><script>bad()</script><a href="javascript:x" target="_self" rel="opener">a</a>'
                                        '<img src="https://t.example/open?u=1" width="1" height="1"><img src="https://x.example/p.png">'
                                        '<p style="background:url(http://x.example/i.png)">t</p></body>')
        for bad in ('script', 'onload', 'javascript', '_self', '"opener"', 'http://x.example'):
            self.assertNotIn(bad, doc)
        self.assertIn('data-cc-remote="tracker"', doc)
        self.assertEqual(stats, {'remote': 3, 'tracking': 1, 'removed': 3})

    def test_html_to_text_and_back(self):
        self.assertEqual(html.html_to_text('<ul><li>One</li></ul><p>&pound;5 &constructor;</p><style>p{}</style>'), '- One\n\n\u00a35 &constructor;')
        self.assertIn('<a href="https://x.example/a"', html.text_to_html('see https://x.example/a.'))


class FileTests(unittest.TestCase):
    def test_what_each_sample_is(self):
        kinds = {'winmail.dat': 'tnef', 'deposit-reminder.eml': 'eml', 'society-inbox.mbox': 'mbox', 'awkward/48213.emlx': 'emlx',
                 'awkward/Outlook backup.pst': 'pst', 'awkward/Receipts export.zip': 'zip', 'awkward/scan.eml': 'pdf',
                 'awkward/damaged.msg': 'msg', 'Sponsorship terms 2027.msg': 'msg'}
        for name, kind in kinds.items():
            self.assertEqual(files.sniff(name, sample(name)), kind, name)
        self.assertEqual(files.read_file('empty.eml', b'')[0].error['code'], 'empty')
        self.assertEqual(read('society-inbox.mbox')[0].label, 'Google Takeout mailbox')

    def test_the_same_message_in_two_files_is_one_group(self):
        a, b = read('winmail.dat')[1], read('society-inbox.mbox')[1]
        keys = files.group_keys(a + b)
        twin = next(i for i, m in enumerate(b) if m.subject == a[0].subject)
        self.assertEqual(keys[0], keys[1 + twin])

    def test_deleted_thunderbird_messages(self):
        f, msgs = read('awkward/old-laptop-thunderbird.mbox')
        self.assertEqual((f.label, f.count, f.deleted), ('Thunderbird mailbox', 8, 2))
        self.assertEqual([m.subject for m in msgs if m.flags.get('deleted')], ['Spam I meant to delete', 'Another one to delete'])
        self.assertTrue(msgs[0].text.endswith('From Monday the kitchen rota starts.'))  # ">From" unquoted


class ExportTests(unittest.TestCase):
    def test_rebuilt_eml_reads_back(self):
        m = read('Sponsorship terms 2027.msg')[1][0]
        again = mime.message_from_mime(export.export_eml(m))
        self.assertEqual((again.subject, again.from_, again.message_id, again.date_ms), (m.subject, m.from_, m.message_id, m.date_ms))
        self.assertEqual(sorted(map(files.attachment_sha, again.attachments)), sorted(map(files.attachment_sha, m.attachments)))

    def test_mbox_round_trip_keeps_from_lines(self):
        msgs = read('awkward/old-laptop-thunderbird.mbox')[1]
        again = containers.read_mbox(export.export_mbox(msgs), 'x.mbox')
        self.assertEqual([m.text for m in again], [m.text for m in msgs])

    def test_names(self):
        self.assertEqual(export.safe_name('CON.txt'), '_CON.txt')
        self.assertEqual(export.safe_name('a/b:c?.pdf'), 'a-b c .pdf')
        self.assertEqual(export.safe_name('x' * 200 + '.pdf', 20), 'x' * 16 + '.pdf')
        self.assertEqual(export.unique_path('A.pdf', {'a.pdf', 'a (2).pdf'}), 'A (3).pdf')

    def test_csv_cells_guard_against_formulas(self):
        self.assertEqual([export.csv_cell(v) for v in ('=1+1', '-1500', 'a,b', ' x', None, 3)], ["'=1+1", '-1500', '"a,b"', '" x"', '', '3'])

    def test_zip_writer_makes_zips_the_reader_and_zipfile_open(self):
        one = sample('deposit-reminder.eml')
        data = containers.write_zip([('a/one.eml', one, None), ('b/pic.png', b'\x89PNG' + bytes(200), 0), ('tiny.txt', b'x', None)])
        self.assertIsNone(zipfile.ZipFile(io.BytesIO(data)).testzip())
        entries, err = containers.list_zip(data)
        self.assertEqual(([e.method for e in entries], err), ([8, 0, 0], None))
        self.assertEqual(containers.zip_entry_data(data, entries[0]), one)
        self.assertEqual(files.read_file('w.zip', data)[0].count, 1)

    def test_each_file_is_planned_once(self):
        msgs = read('society-inbox.mbox')[1] + read('winmail.dat')[1]
        plan = export.plan_attachments(msgs, 'by-month')
        firsts = [p for p in plan if not p['dupOf']]
        self.assertEqual(len({p['sha'] for p in firsts}), len(firsts))
        self.assertIn('2026-12/2026-12-01 Priya Nair - Check-out inventory 14B.pdf', [p['path'] for p in firsts])


class StreamingTests(Temp):
    def test_a_mailbox_bigger_than_the_chunk_is_read_in_pieces(self):
        box = self.write('big.mbox', sample('society-inbox.mbox') * 3)
        saved = sources.CHUNK_SIZE
        sources.CHUNK_SIZE = 4096
        try:
            mf = sources.MailFile(box, 'big.mbox')
            streamed = [files.summarise(m) for _, m in mf.read()]
        finally:
            sources.CHUNK_SIZE = saved
        whole = [files.summarise(m) for m in files.read_file('big.mbox', slurp(box))[1]]
        self.assertEqual(streamed, whole)
        self.assertEqual(mf.result.count, 261)
        self.assertLessEqual(mf.max_read, max([8192] + [r1 - r0 for r0, r1 in mf.ranges]))  # 8 KB to see what it is
        self.assertLess(mf.max_read, os.path.getsize(box) // 10)

    def test_a_message_that_cannot_be_read_does_not_stop_the_rest(self):
        box = self.write('x.mbox', sample('awkward/old-laptop-thunderbird.mbox'))
        real = containers.mbox_message

        def flaky(chunk, *rest):
            if b'Notes from the first meeting' in chunk:
                raise ValueError('test damage')
            return real(chunk, *rest)

        with mock.patch.object(containers, 'mbox_message', flaky):
            lib = sources.Library([sources.Found(box, 'x.mbox', True)])
            self.assertEqual(len(lib.lights), 7)
            self.assertEqual(lib.files[0].problems, ['Message 2 could not be read (test damage).'])
            self.assertEqual([lib.load(l).subject for l in lib.lights], [l.subject for l in lib.lights])
            code, out, _ = run('check', box)
        self.assertEqual(code, 1)
        self.assertIn('Message 2 could not be read', out)

    def test_from_line_in_a_body_is_not_a_separator(self):
        msgs = files.read_file('x.mbox', edgecases.mbox_files()['mbox-crlf.mbox'])[1]
        self.assertEqual(len(msgs), 2)
        self.assertIn('From inside without blank line', msgs[0].text)
        self.assertIn('\nFrom quoted\n>From double', msgs[0].text)


class ZippedMailboxTests(Temp):
    """A Takeout-style ZIP64 zip: its mailboxes are streamed (tiny thresholds here, so a
    small test takes the same path as a 20 GB download) and read exactly as the model reads the zip."""

    def setUp(self):
        super().setUp()
        for name, value in (('CHUNK_SIZE', 4096), ('BIG_ENTRY', 3000)):
            patcher = mock.patch.object(sources, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.entries = edgecases.takeout_entries(SAMPLES)
        self.zip = self.write('takeout.zip', edgecases.zip64(self.entries))
        os.mkdir(self.path('tmp'))
        patcher = mock.patch.object(tempfile, 'tempdir', self.path('tmp'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def bare(self):
        folder = self.path('bare')
        for name, data, _ in self.entries:
            os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
            with open(os.path.join(folder, name), 'wb') as fh:
                fh.write(data)
        return folder

    def test_streamed_zip_reads_as_the_model_reads_it_whole(self):
        mf = sources.MailFile(self.zip, 'takeout.zip')
        streamed = [files.summarise(m) for _, m in mf.read()]
        f, whole = files.read_file('takeout.zip', slurp(self.zip))
        self.assertEqual(streamed, [files.summarise(m) for m in whole])
        self.assertEqual((mf.result.label, mf.result.count, mf.result.deleted, [c.label for c in mf.result.children]),
                         (f.label, f.count, f.deleted, [c.label for c in f.children]))
        self.assertEqual(mf.streamed, ['takeout.zip/Old.mbox/mbox', 'takeout.zip/Takeout/Mail/All mail Including Spam and Trash.mbox'])
        self.assertLess(mf.max_read, len(self.entries[2][1]) // 4)  # no mailbox was read in one go
        self.assertEqual(os.listdir(self.path('tmp')), [])  # unpacked, read and removed

    def test_messages_reread_for_a_second_pass(self):
        with sources.Library([sources.Found(self.zip, 'takeout.zip', True)], keep=True) as lib:
            self.assertEqual([files.summarise(lib.load(l))['key'] for l in lib.lights], [l.key for l in lib.lights])
            self.assertEqual(len(os.listdir(self.path('tmp'))), 1)
            self.assertEqual({l.source['file'] for l in lib.lights if l.labels == ()},
                             {'takeout.zip/' + n for n, _, _ in self.entries})
        self.assertEqual(os.listdir(self.path('tmp')), [])

    def test_bare_or_zipped_the_results_are_the_same(self):
        zipped = json.loads(run('summary', '--json', self.zip)[1])[0]['messages']
        bare = [m for f in json.loads(run('summary', '--json', self.bare())[1]) for m in f['messages']]
        self.assertEqual(zipped, bare)
        run('archive', self.zip, '--out', self.path('from-zip'))
        run('archive', self.bare(), '--out', self.path('from-folder'))

        def index(folder):
            rows = slurp(os.path.join(folder, 'index.csv'), 'utf-8-sig').split('\r\n')
            return [r.rsplit(',', 4)[0].rsplit(',', 1)[0] for r in rows]  # all but Source file and what follows it

        def tree(folder):
            return sorted(os.path.relpath(os.path.join(r, f), folder) for r, _, names in os.walk(folder) for f in names
                          if not f.startswith(('index.', archive.MANIFEST)))

        def groups(folder):
            return [m['group'] for m in json.loads(slurp(os.path.join(folder, archive.MANIFEST), 'utf-8'))['messages']]

        for check in (index, tree, groups):
            self.assertEqual(check(self.path('from-zip')), check(self.path('from-folder')), check.__name__)
        self.assertIn('Old', slurp(os.path.join(self.path('from-zip'), 'index.csv'), 'utf-8-sig'))

    def test_no_room_to_unpack(self):
        with mock.patch.object(sources.shutil, 'disk_usage', return_value=mock.Mock(free=1000)):
            code, out, _ = run('check', self.zip)
        self.assertEqual(code, 1)
        self.assertIn('Trash.mbox needs 216 KB of free space to be unpacked', out)
        self.assertEqual(os.listdir(self.path('tmp')), [])
        self.assertIn('Zip of mail, 9 messages', out)  # the e-mail and the stored folder were still read

    def test_damaged_compressed_mailbox_is_noted_as_the_model_does(self):
        data = bytearray(slurp(self.zip))
        at = data.find(b'All mail Including Spam and Trash.mbox') + 100
        data[at:at + 64] = b'\xff' * 64
        self.write('damaged.zip', bytes(data))
        mf = sources.MailFile(self.path('damaged.zip'), 'damaged.zip')
        streamed = [files.summarise(m) for _, m in mf.read()]
        f, whole = files.read_file('damaged.zip', bytes(data))
        self.assertEqual((streamed, [n.code for n in mf.result.notes]), ([files.summarise(m) for m in whole], ['locked-zip']))

    def test_progress_only_on_a_terminal(self):
        class Terminal(io.StringIO):
            def isatty(self):
                return True

        screen = Terminal()
        mf = sources.MailFile(self.zip, 'takeout.zip', progress=sources.Progress(screen, every=0))
        list(mf.read())
        self.assertIn('Unpacking \u2026out/Mail/All mail Including Spam and Trash.mbox: 216 KB of 216 KB', screen.getvalue())
        self.assertIn('Reading takeout.zip/Old.mbox/mbox: 1 message so far', screen.getvalue())
        self.assertIn('Trash.mbox: 174 messages so far', screen.getvalue())
        self.assertTrue(screen.getvalue().endswith('\r'))  # the line is cleared afterwards
        code, out, err = run('list', self.zip)
        self.assertNotIn('\r', err + out)


class CommandTests(Temp):
    def test_open_saves_files_and_eml_and_can_run_again(self):
        src = self.write('winmail.dat', sample('winmail.dat'))
        code, out, _ = run('open', src)
        self.assertEqual(code, 0)
        self.assertIn('3 files saved', out)
        names = sorted(os.listdir(self.tmp))
        self.assertIn('Check-out inventory 14B.pdf', names)
        self.assertTrue(any(n.endswith('Check-out inventory and deposit, 14B Marlowe Street.eml') for n in names))
        code, out, _ = run('open', src)
        self.assertIn('already there', out)
        self.assertEqual(sorted(os.listdir(self.tmp)), names)

    def test_open_takes_files_not_folders(self):
        self.assertEqual(run('open', self.tmp)[0], 2)
        self.assertEqual(run('open', self.path('missing.dat'))[0], 2)

    def test_archive_then_again_adds_only_new_messages(self):
        out = self.path('archive')
        code, text, _ = run('archive', os.path.join(SAMPLES, 'winmail.dat'), '--out', out)
        self.assertEqual(code, 0)
        self.assertIn('Added 1 message and 3 attachments', text)
        run('archive', SAMPLES, '--out', out)
        manifest = json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))
        total = len(manifest['messages'])
        self.assertEqual(total, 104)  # the winmail.dat message is the Takeout one, so it is not added twice
        code, text, _ = run('archive', SAMPLES, '--out', out)
        self.assertIn('Nothing new to add', text)
        self.assertEqual(len(json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))['messages']), total)
        self.assertEqual(len(os.listdir(os.path.join(out, 'Messages', '2026'))), total - 6)  # six kept from 2020
        run('archive', SAMPLES, '--out', out, '--include-deleted')
        self.assertEqual(len(json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))['messages']), total + 2)

    def test_archive_folder_contents(self):
        out = self.path('a')
        run('archive', AWK, '--out', out, '--scheme', 'by-month')
        self.assertTrue(os.path.exists(os.path.join(out, 'Attachments', '2026-09', '2026-09-03 Paper and Ink Co - Receipt 1.pdf')))
        rows = slurp(os.path.join(out, 'index.csv'), 'utf-8-sig').splitlines()
        self.assertEqual(rows[0].split(',')[:3], ['Date', 'Time', 'Zone'])
        page = [p for p in os.listdir(os.path.join(out, 'pages', '2026')) if 'Paper and Ink Co' in p][0]
        doc = slurp(os.path.join(out, 'pages', '2026', page), 'utf-8')
        self.assertIn('sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="', doc)
        self.assertIn('Content-Security-Policy', doc)
        self.assertIn('href="../../Attachments/2026-09/2026-09-03%20Paper%20and%20Ink%20Co%20-%20Receipt%201.pdf"', doc)
        index = slurp(os.path.join(out, 'index.html'), 'utf-8')
        self.assertIn('<h2>2026 <small>', index)
        self.assertIn('id="data"', index)
        self.assertIn('Read me.txt', os.listdir(out))

    def test_archive_will_not_use_a_folder_of_other_things(self):
        self.write('notes.txt', b'mine')
        code, _, err = run('archive', os.path.join(SAMPLES, 'winmail.dat'), '--out', self.tmp)
        self.assertEqual(code, 2)
        self.assertIn('not a Carbon copy archive', err)

    def test_merge_writes_each_message_once_oldest_first(self):
        target = self.path('all.mbox')
        code, text, _ = run('merge', SAMPLES, '--out', target)
        self.assertIn('Wrote 104 messages', text)
        msgs = files.read_file('all.mbox', slurp(target))[1]
        dates = [m.date_ms for m in msgs if m.date_ms is not None]
        self.assertEqual((len(msgs), dates), (104, sorted(dates)))
        self.assertEqual(run('merge', SAMPLES, '--out', target)[0], 2)

    def test_extract_filters(self):
        out = self.path('x')
        run('extract', SAMPLES, '--out', out, '--kind', 'documents', '--from', 'accounts@', '--since', '2026-04-01', '--name', '*.PDF')
        self.assertEqual(os.listdir(os.path.join(out, 'Accounts, Halden & Rook')), ['2026-12-02 Invoice HR-2026-114.pdf'])
        out = self.path('y')
        code, text, _ = run('extract', SAMPLES, '--out', out, '--kind', 'spreadsheets', '--until', '2026-10-01', '--scheme', 'flat')
        rows = slurp(os.path.join(out, 'files.csv'), 'utf-8-sig').splitlines()
        self.assertEqual(len(rows), 1 + 1)
        self.assertTrue(all(',Spreadsheets,' in r for r in rows[1:]))
        self.assertIn('2026-09-23 Budget week 1.csv', os.listdir(out))
        self.assertEqual(run('extract', SAMPLES, '--out', out, '--kind', 'sheets')[0], 2)
        self.assertEqual(run('extract', SAMPLES, '--out', out, '--since', '1 April')[0], 2)

    def test_list_as_json_and_csv(self):
        csv_path = self.path('index.csv')
        code, out, err = run('list', os.path.join(AWK, 'Receipts export.zip'), '--json', '--csv', csv_path)
        listed = json.loads(out)
        self.assertEqual([m['labels'] for m in listed], [['Receipts']] * 5)
        self.assertIn('5 messages in 1 file', err)
        self.assertEqual(slurp(csv_path, 'utf-8-sig').count('\n'), 6)

    def test_check_exit_codes(self):
        self.assertEqual(run('check', os.path.join(SAMPLES, 'winmail.dat'), os.path.join(SAMPLES, 'society-inbox.mbox'))[0], 0)
        code, out, _ = run('check', os.path.join(AWK, 'cut-short.mbox'))
        self.assertEqual(code, 1)
        self.assertIn('problem   cut-short.mbox: Google Takeout mailbox, 36 messages', out)
        code, out, _ = run('check', os.path.join(AWK, 'damaged.msg'), self.write('empty.eml', b''))
        self.assertEqual(code, 1)
        self.assertIn('not read  empty.eml: This file is empty.', out)
        self.assertEqual(run('check', self.path('nowhere'))[0], 2)
        self.assertEqual(run('check')[0], 2)
        self.assertEqual(run('nonsense')[0], 2)

    def test_watch_once_opens_each_new_file_once(self):
        self.write('winmail.dat', sample('winmail.dat'))
        self.write('notes.txt', b'not mail')
        code, out, _ = run('watch', self.tmp, '--once')
        self.assertIn('Opened 1 mail file', out)
        self.assertIn('Check-out inventory 14B.pdf', os.listdir(self.path('opened', 'winmail.dat')))
        self.assertIn('Opened 0 mail files', run('watch', self.tmp, '--once')[1])
        self.write('winmail.dat', sample('awkward/48213.emlx'))
        run('watch', self.tmp, '--once')
        self.assertTrue(os.path.isdir(self.path('opened', 'winmail.dat (2)')))
        self.assertEqual(run('watch', self.path('nowhere'), '--once')[0], 2)

    def test_summary_names_are_relative_to_the_paths_given(self):
        listed = json.loads(run('summary', '--json', AWK, os.path.join(SAMPLES, 'winmail.dat'))[1])
        names = [f['name'] for f in listed]
        self.assertIn('cut-short.mbox', names)
        self.assertEqual(names[-1], 'winmail.dat')
        self.assertNotIn('scan.eml', names)  # a PDF found in a folder is left alone
        named = json.loads(run('summary', '--json', os.path.join(AWK, 'scan.eml'))[1])
        self.assertEqual(named[0]['error']['code'], 'pdf')


if __name__ == '__main__':
    unittest.main()
