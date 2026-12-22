"""Tests of the companion's modules and commands on the samples and hand-made edge cases.

    python3 -m unittest discover -s tests -p "test_*.py"
"""

import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import edgecases  # noqa: E402
from carboncopy import (archive, cli, containers, core, export, files, folders, headers as hd, html,  # noqa: E402
                        mime, outlook, sources, threads, verify)

SAMPLES = os.path.join(ROOT, 'samples')
AWK = os.path.join(SAMPLES, 'awkward')
APP = os.path.join(ROOT, 'app', 'index.html')

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def sample(name):
    with open(os.path.join(SAMPLES, name), 'rb') as fh:
        return fh.read()


def read(name):
    return files.read_file(os.path.basename(name), sample(name))


def kept_by_default(path):
    """What archive, merge and split keep from a folder unless told otherwise, worked out the plain way: the first
    copy of each distinct message, not deleted, and not filed only in spam, junk or trash. Returns (kept, deleted)."""
    msgs = []
    for item in sources.find([path]):
        msgs += files.read_file(item.name, slurp(item.path))[1]
    firsts, seen = [], set()
    for m, k in zip(msgs, files.group_keys(msgs)):
        if k not in seen:
            seen.add(k)
            firsts.append(m)
    firsts = [m for m in firsts if not all(folders.left_out(f) for f in folders.folder_names(m))]
    return [m for m in firsts if not m.flags.get('deleted')], [m for m in firsts if m.flags.get('deleted')]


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
        self.assertEqual(mf.result.count, 3 * len(read('society-inbox.mbox')[1]))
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
        self.big = next(data for name, data, _ in self.entries if name.endswith('Trash.mbox'))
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

    def test_split_of_a_streamed_takeout_is_the_split_of_its_files(self):
        self.assertEqual(run('split', self.zip, '--out', self.path('zipped'))[0], 0)
        self.assertEqual(run('split', self.bare(), '--out', self.path('folder'))[0], 0)
        names = sorted(os.listdir(self.path('zipped')))
        self.assertIn('Old.mbox', names)  # the Apple Mail folder in the zip
        self.assertIn('Committee.mbox', names)  # a Gmail label
        self.assertEqual(names, sorted(os.listdir(self.path('folder'))))
        for n in names:
            self.assertEqual(slurp(self.path('zipped', n)), slurp(self.path('folder', n)), n)
        self.assertEqual(os.listdir(self.path('tmp')), [])

    def test_no_room_to_unpack(self):
        with mock.patch.object(sources.shutil, 'disk_usage', return_value=mock.Mock(free=1000)):
            code, out, _ = run('check', self.zip)
        self.assertEqual(code, 1)
        self.assertIn('Trash.mbox needs %s of free space to be unpacked' % export.human_size(len(self.big)), out)
        self.assertEqual(os.listdir(self.path('tmp')), [])
        rest = sum(len(files.read_file(name, data)[1]) for name, data, _ in self.entries if data is not self.big)
        self.assertIn('Zip of mail, %d messages' % rest, out)  # the e-mail and the stored folder were still read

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
        size = export.human_size(len(self.big))
        self.assertIn('Unpacking \u2026out/Mail/All mail Including Spam and Trash.mbox: %s of %s' % (size, size), screen.getvalue())
        self.assertIn('Reading takeout.zip/Old.mbox/mbox: 1 message so far', screen.getvalue())
        self.assertIn('Trash.mbox: %d messages so far' % len(files.read_file('x.mbox', self.big)[1]), screen.getvalue())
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
        kept, deleted = kept_by_default(SAMPLES)
        self.assertEqual(total, len(kept))  # the winmail.dat message is the Takeout one, so it is not added twice
        code, text, _ = run('archive', SAMPLES, '--out', out)
        self.assertIn('Nothing new to add', text)
        self.assertEqual(len(json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))['messages']), total)
        in_2026 = sum(1 for m in kept if files.display_date(m)['date'].startswith('2026'))
        self.assertEqual(len(os.listdir(os.path.join(out, 'Messages', '2026'))), in_2026)
        self.assertLess(in_2026, total, 'some were kept from 2020')
        run('archive', SAMPLES, '--out', out, '--include-deleted')
        self.assertEqual(len(json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))['messages']), total + len(deleted))
        self.assertTrue(deleted)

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
        total = len(kept_by_default(SAMPLES)[0])
        self.assertIn('Wrote %d messages' % total, text)
        msgs = files.read_file('all.mbox', slurp(target))[1]
        dates = [m.date_ms for m in msgs if m.date_ms is not None]
        self.assertEqual((len(msgs), dates), (total, sorted(dates)))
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
        self.assertIn('problem   cut-short.mbox: Google Takeout mailbox, %d messages' % len(read('awkward/cut-short.mbox')[1]), out)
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


class ThreadTests(unittest.TestCase):
    """Conversations in the hand-made mailbox of edgecases.thread_files() (its docstring lists the cases)."""

    @classmethod
    def setUpClass(cls):
        cls.msgs = files.read_file('threads.mbox', edgecases.thread_files()['threads.mbox'])[1]

    def partition(self, msgs):
        groups = {}
        for m, k in zip(msgs, threads.thread_keys(msgs)):
            groups.setdefault(k, []).append(m.subject)
        return sorted(sorted(g) for g in groups.values())

    def test_normalised_subjects(self):
        n = threads.normalise_subject
        self.assertEqual(n(' RE: Fwd:  AW: Deposit  for 14B '), 'deposit for 14b')
        self.assertEqual(n('Re[3]: [Society] Odp: Agenda'), 'agenda')
        self.assertEqual(n('Re: [' + 'x' * 41 + '] Agenda'), '[' + 'x' * 41 + '] agenda')
        self.assertEqual(n('Re:Invent'), 'invent')
        self.assertEqual(n(None), '')

    def test_replies_gmail_threads_and_copies_join(self):
        subjects = [m.subject for m in self.msgs]
        groups = self.partition(self.msgs)
        deposit = next(g for g in groups if 'Inventory photos' in g)
        self.assertEqual(len(deposit), 6, 'by In-Reply-To in another case, References, a shared person, a forward and a copy')
        self.assertIn(['Deposit for 14 Marlowe Street', 'Re: deposit for 14 marlowe street'], groups, 'strangers stay apart')
        self.assertIn(['Job offer', 'Start date'], groups)
        self.assertIn(['hi'], groups)
        self.assertIn(['Re: hi'], groups, 'subjects under four characters join nothing')
        self.assertIn(['Re[2]: Odp: Sponsor deal', 'Sponsor deal'], groups)
        self.assertEqual(len(subjects), 20)
        self.assertEqual(len(groups), 9)

    def test_the_order_of_messages_does_not_change_the_conversations(self):
        self.assertEqual(self.partition(self.msgs[::-1]), self.partition(self.msgs))

    def test_conversations_oldest_first_and_numbered(self):
        convos = threads.conversations(self.msgs)
        for members in convos.values():
            dates = [self.msgs[i].date_ms for i in members]
            self.assertEqual(dates, sorted(dates))
        keys = files.group_keys(self.msgs)
        entries = [threads.thread_entry(m) for m in self.msgs]
        numbers, numbered = threads.numbered(keys, entries, [m.date_ms for m in self.msgs])
        self.assertEqual(numbers[0], numbers[-1], 'a copy has its first\u2019s number')
        self.assertEqual(len(numbered), 9, 'the copy is counted once, so "hi" and "Re: hi" are 4 and 5 of 9')
        self.assertEqual(sorted(i for v in numbered.values() for i in v), list(range(19)))
        firsts = [self.msgs[v[0]].date_ms for _, v in sorted(numbered.items())]
        self.assertEqual(firsts, sorted(firsts))

    def test_quoted_split(self):
        q = threads.quoted_split
        self.assertEqual(q('Fine.\n\nOn Tue, 15 Dec 2026 at 09:12, Ana <a@x.example>\nwrote:\n> Hi'),
                         ('Fine.', 'On Tue, 15 Dec 2026 at 09:12, Ana <a@x.example>\nwrote:\n> Hi'))
        self.assertEqual(q('Yes \U0001F600\n\n-----Original Message-----\nFrom: A')[0], 'Yes \U0001F600')
        self.assertEqual(q('> all\n> quote'), ('> all\n> quote', ''))
        self.assertEqual(q(None), ('', ''))

    def test_record_of_a_conversation_leaves_out_what_was_quoted(self):
        reply = next(m for m in self.msgs if m.subject.startswith('RE: RE:'))
        whole = export.record_document([reply], 'Email record')
        # The oldest message keeps what it quotes (nothing earlier has an entry); later ones lose it.
        conversation = export.record_document([reply, reply], 'Conversation: Deposit', conversation=True)
        self.assertIn('&gt; We will deduct the cleaning.', whole)
        self.assertEqual(conversation.count('&gt; We will deduct the cleaning.'), 1)
        self.assertNotIn('rec-cut"', whole)
        self.assertIn('<p class="rec-cut">Earlier messages quoted below this one are left out here', conversation)
        self.assertTrue(export.RECORD_STYLE.startswith('@page{'))
        self.assertIn('counter(pages)', conversation)


class ConversationCommandTests(Temp):
    def setUp(self):
        super().setUp()
        self.box = self.write('threads.mbox', edgecases.thread_files()['threads.mbox'])
        here = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, here)

    def pages(self):
        return sorted(n for n in os.listdir(self.tmp) if n.endswith('.html'))

    def test_several_matches_are_listed_and_nothing_is_written(self):
        code, out, err = run('conversation', self.box, '--subject', 'Re: DEPOSIT')
        self.assertEqual(code, 1)
        self.assertIn('2 conversations with a subject containing "Re: DEPOSIT"', out)
        self.assertRegex(out, r'\n +1  5 messages +2026-12-01 09:00  2026-12-15 09:12  Inventory photos\n +with Tenant, Lettings, Me\n')
        self.assertRegex(out, r'\n +2  2 messages .* deposit for 14 marlowe street\n +with Stranger, Other\n')
        self.assertIn('Run the command again with --pick', err)
        self.assertEqual(self.pages(), [])
        code, listed, _ = run('conversation', self.box, '--subject', 'Re: DEPOSIT', '--list')
        self.assertEqual((code, listed), (0, out))

    def test_picked_conversation_is_written_and_never_overwritten(self):
        today = datetime.date.today().isoformat()
        for _ in range(2):
            code, out, _ = run('conversation', self.box, '--subject', 'deposit', '--pick', '1')
            self.assertEqual(code, 0)
        self.assertEqual(self.pages(), ['Conversation Inventory photos %s (2).html' % today, 'Conversation Inventory photos %s.html' % today])
        page = slurp(self.pages()[1], 'utf-8')
        self.assertIn('<title>Conversation: Inventory photos</title>', page)
        self.assertEqual(page.count('<section class="rec-msg">'), 5)
        self.assertEqual(page.count('<p class="rec-cut">'), 3)
        self.assertLess(page.index('Please return my deposit'), page.index('For your records.'))
        self.assertIn('5 messages oldest first', out)

    def test_by_person_and_to_a_named_page(self):
        code, out, _ = run('conversation', self.box, '--with', 'DEALS@brand', '--out', 'sponsor.html')
        self.assertEqual(code, 0)
        page = slurp('sponsor.html', 'utf-8')
        self.assertIn('<h1>Conversation: Sponsor deal</h1>', page)
        self.assertLess(page.index('Our terms are attached.'), page.index('Agreed. \U0001F600'))
        self.assertEqual(run('conversation', self.box, '--with', 'Brand', '--out', 'sponsor.html')[0], 2, 'never overwritten')
        self.assertEqual(slurp('sponsor.html', 'utf-8'), page)

    def test_mistakes_and_nothing_found(self):
        self.assertEqual(run('conversation', self.box)[0], 2)
        self.assertEqual(run('conversation', self.box, '--subject', 'x', '--with', 'y')[0], 2)
        self.assertEqual(run('conversation', self.box, '--subject', ' \t ')[0], 2)
        code, _, err = run('conversation', self.box, '--subject', 'deposit', '--pick', '3')
        self.assertEqual(code, 2)
        self.assertIn('Choose from 1, 2.', err)
        code, _, err = run('conversation', self.box, '--with', 'nobody@nowhere')
        self.assertEqual(code, 1)
        self.assertIn('No conversation in the 20 messages read has messages to or from "nobody@nowhere".', err)
        self.assertEqual(self.pages(), [])

    def test_a_message_on_its_own_keeps_what_it_quotes(self):
        box = self.write('one.eml', edgecases.note('Ana <ana@x.example>', 'Ben <ben@x.example>', 'Re: Offer letter', None,
                                                   'Accepted.\n\nOn Monday, Ben wrote:\n> Here is the offer.\n> Salary attached.'))
        code, out, _ = run('conversation', box, '--subject', 'offer', '--out', 'offer.html')
        self.assertEqual(code, 0)
        self.assertIn('a single message, with all it quotes', out)
        page = slurp('offer.html', 'utf-8')
        self.assertIn('&gt; Here is the offer.', page)
        self.assertNotIn('<p class="rec-cut">', page)

    def test_deleted_messages_are_kept_in_the_record_and_said_so(self):
        code, out, _ = run('conversation', os.path.join(AWK, 'old-laptop-thunderbird.mbox'), '--subject', 'meant to delete')
        self.assertEqual(code, 0)
        self.assertIn('1 message had been deleted in your mail program but was still in the file, so it is in the record too.', out)
        self.assertEqual(len(self.pages()), 1)

    def test_attachments_are_saved_once_with_a_list(self):
        sources_ = [os.path.join(SAMPLES, 'Sponsorship terms 2027.msg'), os.path.join(SAMPLES, 'society-inbox.mbox')]
        code, out, _ = run('conversation', *sources_, '--subject', 'draft for your committee', '--out', 'rec.html', '--attachments', 'Files')
        self.assertEqual(code, 0)
        page = slurp('rec.html', 'utf-8')
        self.assertEqual(page.count('<section class="rec-msg">'), 3, 'the message in both files counts once')
        saved = sorted(os.listdir('Files'))
        self.assertEqual(len(saved), 2)
        self.assertIn('files.csv', saved)
        listing = slurp(os.path.join('Files', 'files.csv'), 'utf-8-sig').splitlines()
        self.assertEqual(len(listing), 2)
        sha = listing[1].split(',')[4]
        self.assertIn(sha, page, 'the record and the list give the same SHA-256')
        self.assertEqual(sha, core.sha256(slurp(os.path.join('Files', listing[1].split(',')[0]))))
        run('conversation', *sources_, '--subject', 'draft for your committee', '--out', 'again.html', '--attachments', 'Files')
        self.assertEqual(sorted(os.listdir('Files')), saved, 'nothing doubled when run again')


class ListThreadsTests(Temp):
    def test_conversation_column(self):
        box = os.path.join(SAMPLES, 'society-inbox.mbox')
        plain, threaded = self.path('plain.csv'), self.path('threaded.csv')
        code, out, _ = run('list', box, '--csv', plain, '--all')
        self.assertEqual(code, 0)
        code, tout, _ = run('list', box, '--csv', threaded, '--threads', '--all')
        self.assertEqual(code, 0)
        rows = [r.split(',') for r in slurp(plain, 'utf-8-sig').splitlines()]
        trows = [r.split(',') for r in slurp(threaded, 'utf-8-sig').splitlines()]
        self.assertEqual(rows[0], export.CSV_COLUMNS)
        self.assertEqual(trows[0], export.CSV_COLUMNS + ['Conversation'])
        self.assertEqual([r[:-1] for r in trows[1:]], rows[1:])
        numbers = [int(r[-1]) for r in trows[1:]]
        self.assertEqual(set(numbers), set(range(1, max(numbers) + 1)))
        self.assertLess(max(numbers), len(numbers), 'replies share their conversation\u2019s number')
        self.assertEqual(numbers[0], 1)
        lines = tout.splitlines()
        self.assertEqual([int(l.split()[0]) for l in lines[:-1]], numbers)
        self.assertEqual([l[7:] for l in lines[:-1]], out.splitlines()[:-1], 'the same table with the number in front')
        self.assertIn('in %d conversations numbered from the oldest in the first column.' % max(numbers), lines[-1])
        listed = json.loads(run('list', box, '--json', '--threads', '--all')[1])
        self.assertEqual([m['conversation'] for m in listed], numbers)
        self.assertNotIn('conversation', json.loads(run('list', box, '--json')[1])[0])
        without_junk = json.loads(run('list', box, '--json', '--threads')[1])
        self.assertLess(len(without_junk), len(listed))
        same = {m['key']: m['conversation'] for m in listed}
        self.assertEqual([m['conversation'] for m in without_junk], [same[m['key']] for m in without_junk],
                         'a conversation keeps its number when spam and trash are left out')

    def test_numbers_match_the_conversation_command(self):
        box = os.path.join(SAMPLES, 'society-inbox.mbox')
        listed = json.loads(run('list', box, '--json', '--threads')[1])
        agenda = {m['conversation'] for m in listed if 'committee meeting' in m['subject']}
        out = run('conversation', box, '--subject', 'committee meeting', '--list')[1]
        self.assertEqual({int(l.split()[0]) for l in out.splitlines() if 'messages' in l or ' message ' in l}, agenda)


class FolderTests(Temp):
    def test_folders_of_the_samples(self):
        box = read('society-inbox.mbox')[1]
        self.assertEqual(folders.folder_names(next(m for m in box if m.subject.startswith('Sponsorship terms'))), ['Sponsors', 'Inbox'])
        self.assertEqual(folders.folder_names(next(m for m in box if 'flyers' in m.subject)), ['Spam'])
        self.assertEqual(folders.folder_names(read('awkward/old-laptop-thunderbird.mbox')[1][0]), ['old-laptop-thunderbird'])
        self.assertEqual(folders.folder_names(read('winmail.dat')[1][0]), ['Loose messages'])
        listed = folders.folder_list(box)
        self.assertEqual([f['name'] for f in listed[:2]], ['Inbox', 'Sent'])
        self.assertEqual([(f['name'], f['count']) for f in listed if f['leftOut']], [('Spam', 2), ('Trash', 1)])
        self.assertEqual(folders.folder_path('Clubs/Rugby: 1st XV'), 'Clubs/Rugby 1st XV')
        self.assertEqual(folders.folder_path('../CON'), 'untitled/_CON')

    def test_a_message_attached_to_another_is_filed_with_it(self):
        inner = edgecases.note('Tom <tom@x.example>', 'Ana <ana@x.example>', 'Invoice', None, 'Attached.', '<in@x.example>')
        body, ctype = edgecases.multipart('mixed', [edgecases.part([('Content-Type', 'text/plain')], b'See the attached.'),
                                                     edgecases.part([('Content-Type', 'message/rfc822')], inner)])
        outer = edgecases.note('Ana <ana@x.example>', 'Ben <ben@x.example>', 'Fwd: Invoice', None, '', '<out@x.example>',
                               [('X-Gmail-Labels', 'Spam')]).replace(b'text/plain; charset=utf-8', ctype.encode())
        box = self.write('fwd.mbox', edgecases.mbox([outer[:outer.index(b'\r\n\r\n') + 4] + body]))
        lib = sources.Library(sources.find([box]), inside=True)
        self.assertEqual([(l.subject, l.folders) for l in lib.lights], [('Fwd: Invoice', ('Spam',)), ('Invoice', ('Spam',))])


class SplitTests(Temp):
    def setUp(self):
        super().setUp()
        self.box = os.path.join(SAMPLES, 'society-inbox.mbox')
        self.kept = [m for m in kept_by_default(self.box)[0]]

    def mailboxes(self, folder):
        found = {}
        for root, _, names in os.walk(folder):
            for n in names:
                found[os.path.relpath(os.path.join(root, n), folder).replace(os.sep, '/')] = files.read_file(n, slurp(os.path.join(root, n)))[1]
        return found

    def test_a_mailbox_for_each_folder(self):
        code, out, err = run('split', self.box, '--out', self.path('boxes'))
        self.assertEqual(code, 0, err)
        boxes = self.mailboxes(self.path('boxes'))
        listed = folders.folder_list(self.kept)
        self.assertEqual(sorted(boxes), sorted(folders.folder_path(f['name']) + '.mbox' for f in listed if not f['leftOut']))
        for f in listed:
            if not f['leftOut']:
                msgs = boxes[f['name'] + '.mbox']
                self.assertEqual(len(msgs), f['count'], f['name'])
                dates = [m.date_ms for m in msgs]
                self.assertEqual(dates, sorted(dates), 'oldest first')
                self.assertEqual({m.message_id for m in msgs}, {m.message_id for m in self.kept if f['name'] in folders.folder_names(m)})
        both = next(m for m in self.kept if len(folders.folder_names(m)) > 1)
        for f in folders.folder_names(both):
            self.assertIn(both.message_id, [m.message_id for m in boxes[f + '.mbox']], 'in the mailbox of each of its folders')
        self.assertRegex(out, r'\n  Spam +2  left out\n  Trash +1  left out\n')
        self.assertIn('Left out 3 messages filed only in Spam (2) and Trash (1).', out)
        self.assertIn('Wrote %d mailbox files holding %d messages' % (len(boxes), len(self.kept)), out)
        self.assertEqual(slurp(self.path('boxes', 'Sent.mbox')), export.export_mbox(export.by_date(
            [m for m in self.kept if 'Sent' in folders.folder_names(m)])), 'mboxrd, as exportMbox writes it')

    def test_never_writes_over_a_mailbox(self):
        run('split', self.box, '--out', self.path('boxes'))
        before = {n: slurp(self.path('boxes', n)) for n in os.listdir(self.path('boxes'))}
        code, _, err = run('split', self.box, '--out', self.path('boxes'), '--include', 'spam')
        self.assertEqual(code, 1)
        self.assertIn('already in', err)
        self.assertIn('never writes over a mailbox', err)
        self.assertEqual({n: slurp(self.path('boxes', n)) for n in os.listdir(self.path('boxes'))}, before, 'nothing written, not even Spam')

    def test_include_leave_out_and_all(self):
        code, out, err = run('split', self.box, '--out', self.path('a'), '--include', 'SPAM', '--leave-out', 'Sponsors', '--include', 'Nope')
        self.assertEqual(code, 0)
        self.assertIn('Spam.mbox', os.listdir(self.path('a')))
        self.assertNotIn('Sponsors.mbox', os.listdir(self.path('a')))
        self.assertNotIn('Trash.mbox', os.listdir(self.path('a')))
        self.assertIn('There is no folder called "Nope" in what was read. The folders are Inbox, Sent,', err)
        run('split', self.box, '--out', self.path('b'), '--all')
        self.assertTrue({'Spam.mbox', 'Trash.mbox', 'Sponsors.mbox'} <= set(os.listdir(self.path('b'))))
        self.assertEqual(run('split', self.box, '--out', self.path('c'), '--include', 'Spam', '--leave-out', 'spam')[0], 2)
        self.assertEqual(run('split', self.box, '--out', self.write('f.txt', b'x'))[0], 2)

    def test_folders_that_make_the_same_file_name(self):
        box = self.write('labels.mbox', edgecases.folder_files()['labels.mbox'])
        with mock.patch.object(archive.Mailboxes, 'MOST_OPEN', 2):  # files closed and opened again as the messages come
            code, out, _ = run('split', box, '--out', self.path('boxes'), '--all')
        self.assertEqual(code, 0)
        boxes = self.mailboxes(self.path('boxes'))
        self.assertIn('Work Old.mbox', boxes)
        self.assertIn('Work Old (2).mbox', boxes)
        self.assertIn('INBOX (2).mbox', boxes)
        self.assertIn('_CON/_aux.mbox', boxes)
        self.assertIn('untitled.mbox', boxes)
        self.assertEqual(sum(len(v) for v in boxes.values()),
                         sum(len(folders.folder_names(m)) for m in files.read_file('labels.mbox', slurp(box))[1]))
        self.assertEqual([n for n in os.listdir(self.path('boxes')) if n.endswith('.part')], [])


class ArchiveFolderTests(Temp):
    def test_arranged_by_folder_with_mailboxes_kept_up_to_date(self):
        out = self.path('arch')
        box = os.path.join(SAMPLES, 'society-inbox.mbox')
        code, text, _ = run('archive', box, '--out', out, '--arrange', 'folder', '--mailboxes')
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(os.path.join(out, 'Messages'))), ['Committee', 'Events', 'Inbox', 'Sent', 'Sponsors'])
        sponsor = [n for n in os.listdir(os.path.join(out, 'Messages', 'Sponsors')) if 'Sponsorship terms' in n]
        self.assertTrue(sponsor, 'filed in Sponsors first, then Inbox')
        page = slurp(os.path.join(out, 'pages', 'Sponsors', sponsor[0][:-4] + '.html'), 'utf-8')
        self.assertIn('href="../../Messages/Sponsors/', page)
        self.assertIn('Left out 3 messages filed only in Spam (2) and Trash (1).', text)
        self.assertRegex(text, r'\n  Inbox +\d+  Mailboxes/Inbox\.mbox\n')
        boxes = sorted(os.listdir(os.path.join(out, 'Mailboxes')))
        self.assertEqual(boxes, ['Committee.mbox', 'Events.mbox', 'Inbox.mbox', 'Sent.mbox', 'Sponsors.mbox'])
        self.assertIn('Mailboxes/', slurp(os.path.join(out, 'Read me.txt'), 'utf-8'))
        self.assertIn('in the folders they were filed in', slurp(os.path.join(out, 'Read me.txt'), 'utf-8'))
        stamps = {n: os.stat(os.path.join(out, 'Mailboxes', n)).st_mtime_ns for n in boxes}

        # A later run: new messages go where the archive was set up to put them, and only the mailboxes they change are
        # written again; a folder now included gets its own.
        os.utime(os.path.join(out, 'Mailboxes', 'Sent.mbox'), ns=(1, 1))
        code, text, _ = run('archive', box, os.path.join(AWK, 'old-laptop-thunderbird.mbox'), '--out', out, '--arrange', 'year',
                            '--include', 'Spam')
        self.assertIn('already keeps its .eml files in the folders they were filed in', text)
        self.assertIn('Added 8 messages', text)  # 6 from the old laptop and the 2 in Spam
        self.assertTrue(os.path.isdir(os.path.join(out, 'Messages', 'old-laptop-thunderbird')))
        boxes = sorted(os.listdir(os.path.join(out, 'Mailboxes')))
        self.assertEqual(boxes, ['Committee.mbox', 'Events.mbox', 'Inbox.mbox', 'Sent.mbox', 'Spam.mbox', 'Sponsors.mbox',
                                 'old-laptop-thunderbird.mbox'])
        self.assertEqual(os.stat(os.path.join(out, 'Mailboxes', 'Sent.mbox')).st_mtime_ns, 1, 'Sent had nothing new')
        self.assertEqual(len(files.read_file('s.mbox', slurp(os.path.join(out, 'Mailboxes', 'Spam.mbox')))[1]), 2)
        manifest = json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))
        self.assertEqual(slurp(os.path.join(out, 'index.csv'), 'utf-8'), export.csv_text(m['row'] for m in manifest['messages']))
        self.assertTrue(all(m['saved'].startswith('Messages/' + folders.folder_path(m['folders'][0]) + '/') for m in manifest['messages']))

        # Nothing new, and Spam no longer asked for: its mailbox goes, its messages stay
        code, text, _ = run('archive', box, '--out', out)
        self.assertIn('Nothing new to add', text)
        self.assertNotIn('Spam.mbox', os.listdir(os.path.join(out, 'Mailboxes')))
        self.assertEqual(len(json.loads(slurp(os.path.join(out, archive.MANIFEST), 'utf-8'))['messages']), len(manifest['messages']))

    def test_mailboxes_from_the_eml_files_match_the_messages(self):
        out = self.path('arch')
        run('archive', os.path.join(SAMPLES, 'society-inbox.mbox'), '--out', out, '--mailboxes')
        kept = kept_by_default(os.path.join(SAMPLES, 'society-inbox.mbox'))[0]
        self.assertEqual(slurp(os.path.join(out, 'Mailboxes', 'Inbox.mbox')),
                         export.export_mbox(export.by_date([m for m in kept if 'Inbox' in folders.folder_names(m)])))


class FolderDefaultsTests(Temp):
    def test_list_merge_and_extract_leave_out_spam_and_trash(self):
        box = os.path.join(SAMPLES, 'society-inbox.mbox')
        everything = len(read('society-inbox.mbox')[1])
        code, out, _ = run('list', box)
        self.assertIn('%d messages in 1 file' % (everything - 3), out)
        self.assertIn('Left out 3 messages filed only in Spam (2) and Trash (1). To keep them too, add --include Spam', out)
        self.assertIn('%d messages in 1 file' % everything, run('list', box, '--all')[1])
        self.assertIn('%d messages in 1 file' % (everything - 1), run('list', box, '--include', 'spam')[1])
        code, out, err = run('list', box, '--json', '--leave-out', 'Inbox', '--leave-out', 'Committee')
        self.assertTrue(all(set(m['labels']) - {'Inbox', 'Committee'} for m in json.loads(out)))
        self.assertIn('filed only in Inbox', err)
        self.assertIn('Wrote %d messages' % (everything - 3), run('merge', box, '--out', self.path('m.mbox'))[1])
        self.assertIn('Wrote %d messages' % everything, run('merge', box, '--out', self.path('all.mbox'), '--all')[1])
        code, out, _ = run('extract', box, '--out', self.path('x'), '--kind', 'documents')
        self.assertIn('Left out 3 messages', out)


def decomposed(name):
    return unicodedata.normalize('NFD', name)


def check_with_shasum(folder):
    """What `shasum -a 256 -c checksums.sha256` says of a folder (or sha256sum, or the same check done here when
    neither is installed): (exit code, output)."""
    for tool in (['shasum', '-a', '256', '-c'], ['sha256sum', '-c']):
        if shutil.which(tool[0]):
            run_ = subprocess.run(tool + [export.CHECKSUMS], cwd=folder, capture_output=True)
            return run_.returncode, run_.stdout.decode('utf-8', 'replace') + run_.stderr.decode('utf-8', 'replace')
    bad = []
    for e in export.parse_checksums(slurp(os.path.join(folder, export.CHECKSUMS), 'utf-8')):
        path = os.path.join(folder, *e['path'].split('/'))
        if not os.path.exists(path) or hashlib.sha256(slurp(path)).hexdigest() != e['hash']:
            bad.append(e['path'] + ': FAILED')
    return (1 if bad else 0), '\n'.join(bad)


def every_file(folder):
    return sorted(os.path.relpath(os.path.join(r, n), folder).replace(os.sep, '/') for r, _, names in os.walk(folder) for n in names)


class ArchiveChecksumTests(Temp):
    def test_every_file_has_its_fingerprint_and_shasum_agrees(self):
        out = self.path('arch')
        run('archive', os.path.join(SAMPLES, 'winmail.dat'), '--out', out)
        code, text, _ = run('archive', os.path.join(SAMPLES, 'society-inbox.mbox'), '--out', out, '--mailboxes')
        self.assertEqual(code, 0)
        self.assertIn('Every file has its fingerprint in checksums.sha256', text)
        listed = export.parse_checksums(slurp(os.path.join(out, export.CHECKSUMS), 'utf-8'))
        paths = [e['path'] for e in listed]
        self.assertEqual(paths, sorted(paths))
        self.assertEqual(paths, [p for p in every_file(out) if p != export.CHECKSUMS])
        self.assertIn('Mailboxes/Inbox.mbox', paths)
        self.assertIn(archive.MANIFEST, paths)
        for e in listed:
            self.assertEqual(hashlib.sha256(slurp(os.path.join(out, *e['path'].split('/')))).hexdigest(), e['hash'], e['path'])
        code, said = check_with_shasum(out)
        self.assertEqual(code, 0, said)
        readme = slurp(os.path.join(out, 'Read me.txt'), 'utf-8')
        self.assertIn('shasum -a 256 -c checksums.sha256', readme)
        self.assertIn('python -m carboncopy verify', readme)
        code, said, _ = run('verify', out)
        self.assertEqual(code, 0)
        self.assertIn('All %d files match the fingerprints in checksums.sha256: nothing has changed.' % len(listed), said)

    def test_a_later_run_does_not_hide_a_change(self):
        out = self.path('arch')
        box = os.path.join(SAMPLES, 'society-inbox.mbox')
        run('archive', box, '--out', out)
        eml = sorted(p for p in every_file(out) if p.endswith('.eml'))[3]
        with open(os.path.join(out, *eml.split('/')), 'ab') as fh:
            fh.write(b'\r\nA line added later.\r\n')
        os.remove(os.path.join(out, 'index.html'))
        self.write(os.path.join('arch', 'my notes.txt'), b'mine')
        code, said, _ = run('verify', out)
        self.assertEqual(code, 1)
        self.assertRegex(said, r'Changed since the fingerprints were made: 1 file\n    %s\n' % re.escape(eml))
        self.assertRegex(said, r'Missing: 1 file\n    index.html\n')
        self.assertRegex(said, r'Added since, not in the list: 1 file \(added files do not fail the check\)\n    my notes.txt\n')
        # Running the archive again (nothing new) keeps the fingerprint the .eml was written with, so the change still
        # shows; the file that went is said to have gone.
        code, said, err = run('archive', box, '--out', out)
        self.assertIn('Nothing new to add', said)
        self.assertIn('1 file fingerprinted before is no longer in the archive, so it is no longer listed in checksums.sha256: index.html.', err)
        code, said, _ = run('verify', out)
        self.assertEqual(code, 1)
        self.assertIn(eml, said)
        self.assertNotIn('Missing', said)
        self.assertNotEqual(check_with_shasum(out)[0], 0)
        # New messages rewrite the index and the read-me, and add their own fingerprints.
        run('archive', box, os.path.join(SAMPLES, 'deposit-reminder.eml'), '--out', out)
        listed = {e['path'] for e in export.parse_checksums(slurp(os.path.join(out, export.CHECKSUMS), 'utf-8'))}
        self.assertEqual(listed, set(every_file(out)) - {export.CHECKSUMS})
        self.assertEqual(run('verify', out)[1].count('\n    '), 1, 'only the .eml changed by hand is reported')


class VerifyTests(Temp):
    def keepsake(self):
        """A keepsake folder as the app makes one: files under "Carbon copy <date>/", fingerprinted."""
        root = self.path('Carbon copy 2026-12-22')
        files_ = {'Read me.txt': b'Read me.', 'index.csv': b'Date\r\n', 'Attachments/P\u0159\u00edlohy/\u00da\u010det \u010d. 5.pdf': b'%PDF-1.4',
                  'Messages/2026/2026-12-01 0900 A - B.eml': b'From: a@x.example\r\n\r\nhi\r\n' * 50}
        for rel, data in files_.items():
            os.makedirs(os.path.dirname(os.path.join(root, *rel.split('/'))), exist_ok=True)
            with open(os.path.join(root, *rel.split('/')), 'wb') as fh:
                fh.write(data)
        sums = export.checksum_text(sorted((rel, hashlib.sha256(d).hexdigest()) for rel, d in files_.items()))
        with open(os.path.join(root, export.CHECKSUMS), 'wb') as fh:
            fh.write(sums.encode())
        return root, files_

    def test_a_zip64_keepsake_read_a_piece_at_a_time(self):
        root, files_ = self.keepsake()
        entries = [('Carbon copy 2026-12-22/' + rel, slurp(os.path.join(root, *rel.split('/'))), zipfile.ZIP_DEFLATED if k % 2 else zipfile.ZIP_STORED)
                   for k, rel in enumerate(every_file(root))]
        z = self.write('keepsake.zip', edgecases.zip64(entries))
        biggest = []
        real = hashlib.sha256

        class Spy:
            def __init__(self):
                self.h = real()

            def update(self, b):
                biggest.append(len(b))
                self.h.update(b)

            def hexdigest(self):
                return self.h.hexdigest()

        with mock.patch.object(verify, 'CHUNK', 64), mock.patch.object(verify.hashlib, 'sha256', Spy):
            code, said, _ = run('verify', z)
        self.assertEqual(code, 0, said)
        self.assertIn('Carbon copy 2026-12-22 (in keepsake.zip)\n  All 4 files match', said)
        self.assertLessEqual(max(biggest), 64)
        self.assertEqual(run('verify', root)[0], 0)
        self.assertEqual(run('verify', self.tmp)[0], 0, 'the folder it was unzipped into')
        code, said, _ = run('verify', root, z)
        self.assertEqual((code, said.splitlines()[-1]), (0, 'Checked 2 keepsakes: 2 unchanged, 0 not.'))
        # A Mac disk that keeps names decomposed: the same files, listed in the other Unicode form
        nfd = self.write('nfd.zip', edgecases.zip64([(decomposed(n), d, m) for n, d, m in entries]))
        self.assertEqual(run('verify', nfd)[0], 0)

    def test_mistakes_and_nothing_to_check(self):
        self.assertEqual(run('verify')[0], 2)
        self.assertEqual(run('verify', self.path('nowhere'))[0], 2)
        self.assertEqual(run('verify', self.write('notes.txt', b'not a zip'))[0], 2)
        code, said, _ = run('verify', self.tmp)
        self.assertEqual(code, 1)
        self.assertIn('There is no checksums.sha256 here', said)
        z = self.write('plain.zip', containers.write_zip([('a.txt', b'x', None)]))
        code, _, err = run('verify', z)
        self.assertEqual(code, 1)
        self.assertIn('No checksums.sha256 in plain.zip', err)


@unittest.skipIf(sync_playwright is None, 'Playwright for Python is not installed')
class AppKeepsakeTests(Temp):
    """A keepsake zip made by the browser app itself, with a mailbox for each folder (entries written as a stream)."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        cls.zip = os.path.join(cls.folder, 'Carbon copy keepsake.zip')
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                try:
                    ctx = browser.new_context(accept_downloads=True, reduced_motion='reduce', timezone_id='Europe/London')
                    page = ctx.new_page()
                    page.goto('file://' + APP)
                    page.wait_for_selector('#sheet .memo')
                    page.click('#tab-keep')
                    page.get_by_text('A mailbox file for each folder').click()
                    with page.expect_download() as dl:
                        page.get_by_role('button', name=re.compile('Make the zip')).click()
                    shutil.copyfile(dl.value.path(), cls.zip)
                finally:
                    browser.close()
        except Exception as e:  # pragma: no cover
            shutil.rmtree(cls.folder)
            raise unittest.SkipTest('Chromium is not available: %s' % e)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def names(self):
        with zipfile.ZipFile(self.zip) as z:
            return [i for i in z.infolist()]

    def test_the_app_keepsake_checks_out(self):
        infos = self.names()
        self.assertTrue(any(i.filename.endswith('.mbox') and i.compress_type == zipfile.ZIP_STORED for i in infos))
        code, said, _ = run('verify', self.zip)
        self.assertEqual(code, 0, said)
        self.assertIn('All %d files match the fingerprints in checksums.sha256: nothing has changed.' % (len(infos) - 1), said)
        with zipfile.ZipFile(self.zip) as z:
            z.extractall(self.path('unzipped'))
        root = os.path.join(self.path('unzipped'), infos[0].filename.split('/')[0])
        self.assertEqual(run('verify', self.path('unzipped'))[0], 0)
        self.assertEqual(check_with_shasum(root)[0], 0)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_read_back_as_the_app_reads_it(self):
        """Posted back in, a keepsake's pictures, PDFs and spreadsheets are passed over quietly, in the app and here."""
        js = subprocess.run(['node', os.path.join(HERE, 'agree.js'), self.zip], capture_output=True, cwd=ROOT)
        self.assertEqual(json.loads(run('summary', '--json', self.zip)[1]), json.loads(js.stdout.decode('utf-8')))
        code, said, _ = run('check', self.zip)
        self.assertEqual(code, 0, said)
        self.assertNotIn('not an email', said)

    def test_one_changed_entry_is_named(self):
        changed = self.path('changed.zip')
        with zipfile.ZipFile(self.zip) as src, zipfile.ZipFile(changed, 'w') as out:
            for info in src.infolist():
                data = src.read(info)
                if info.filename.endswith('Meter readings 30 November.csv'):
                    data = data.replace(b'18422', b'18423')
                    target = info.filename.split('/', 1)[1]
                out.writestr(info, data)
        code, said, _ = run('verify', changed)
        self.assertEqual(code, 1)
        self.assertRegex(said, r'Changed since the fingerprints were made: 1 file\n    %s\n' % re.escape(target))

    def test_a_keepsake_in_parts(self):
        """Split as the app splits a big keepsake: each part a whole zip, every entry under the same folder, the
        fingerprints in the last part only."""
        infos = self.names()
        half = len(infos) // 2
        parts = []
        with zipfile.ZipFile(self.zip) as src:
            for k, chosen in enumerate((infos[:half], infos[half:])):
                parts.append(self.path('Carbon copy part %d of 2.zip' % (k + 1)))
                with zipfile.ZipFile(parts[-1], 'w') as out:
                    for info in chosen:
                        out.writestr(info, src.read(info))
        code, said, _ = run('verify', *parts)
        self.assertEqual(code, 0, said)
        self.assertIn('(in Carbon copy part 1 of 2.zip and Carbon copy part 2 of 2.zip)', said)
        code, _, err = run('verify', parts[0])
        self.assertEqual(code, 1)
        self.assertIn('give all the parts together', err)
        code, said, _ = run('verify', parts[1])
        self.assertEqual(code, 1)
        self.assertIn('Missing: %d files (if the keepsake came in parts, give all the parts together)' % half, said)


if __name__ == '__main__':
    unittest.main()
