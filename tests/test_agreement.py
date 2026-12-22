"""The browser app's model (run in Node.js) and the companion must agree.

Every file in samples/ and samples/awkward/, and every hand-made edge case from
edgecases.py, is read by both. The summaries, the exported .eml bytes, the CSV
index, attachment plans for every scheme, group keys, the merged mailbox, the
frame documents, the printable record and the one-file archive must match
exactly. Skipped only when node is not installed.

KnownModelBugs holds inputs on which the model is wrong (see each docstring).
Those tests expect the correct behaviour, which the companion already has, so
they are marked as expected failures until the model is fixed.
"""

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import edgecases  # noqa: E402
from carboncopy import cli, containers, export, files, html, sources  # noqa: E402

NODE = shutil.which('node')
AGREE = os.path.join(HERE, 'agree.js')


def node(*args):
    run = subprocess.run([NODE, AGREE] + list(args), capture_output=True, cwd=ROOT)
    if run.returncode:
        raise AssertionError('agree.js failed: ' + run.stderr.decode('utf-8', 'replace')[-800:])
    return json.loads(run.stdout.decode('utf-8'))


def python_summary(paths):
    run = subprocess.run([sys.executable, '-m', 'carboncopy', 'summary', '--json'] + list(paths), capture_output=True, cwd=ROOT)
    return json.loads(run.stdout.decode('utf-8'))


def load(paths):
    out = []
    for p in paths:
        with open(p, 'rb') as fh:
            out.append((os.path.basename(p), files.read_file(os.path.basename(p), fh.read())[1]))
    return out


def python_index(paths):
    """What agree.js --index prints, from the companion."""
    msgs = [m for _, ms in load(paths) for m in ms]
    keys = files.group_keys(msgs)
    seen, firsts = set(), []
    for m, k in zip(msgs, keys):
        if k not in seen:
            seen.add(k)
            firsts.append(m)
    kept = export.by_date([m for m in firsts if not m.flags.get('deleted')])
    used, saved = set(), {}
    for m in kept:
        year = files.display_date(m)['date'][:4] if m.date_ms is not None else 'undated'
        saved[id(m)] = export.unique_path('Messages/' + year + '/' + export.eml_file_name(m), used)
    paths_map = {p['sha']: 'Attachments/' + p['path'] for p in export.plan_attachments(kept, 'by-sender') if not p['dupOf']}
    frame = lambda m, o: dict(zip(('doc', 'stats'), html.frame_doc(m, o)))  # noqa: E731
    return {
        'groupKeys': keys,
        'emlNames': [export.eml_file_name(m) for m in msgs],
        'csvAll': export.csv_index([(m, '') for m in msgs]),
        'csvKept': export.csv_index([(m, saved[id(m)]) for m in kept]),
        'plans': {s: [{'path': p['path'], 'dupOf': p['dupOf'], 'sha': p['sha'], 'name': p['att'].name}
                      for p in export.plan_attachments(kept, s)] for s in export.SCHEMES},
        'mbox': base64.b64encode(export.export_mbox(kept)).decode(),
        'frames': [frame(m, {}) for m in msgs],
        'framesPlain': [html.frame_doc(m, {'plain': True})[0] for m in msgs],
        'framesRemote': [frame(m, {'allowRemote': True}) for m in msgs],
        'record': export.record_document(kept, 'Email record', '22 December 2026',
                                         ['Kept for the deposit claim' if i % 3 == 0 else '' for i in range(len(kept))]),
        'archive': export.archive_html(kept, 'Kept mail, 2026-12-22', '22 December 2026', paths_map),
        'archiveSmall': export.archive_html(kept, 'Small', embed_limit=2000, total_limit=6000),
    }


class Agreement:
    """Shared checks; subclasses say which files."""
    paths = []

    def test_summary_json(self):
        js, py = node(*self.paths), python_summary(self.paths)
        self.assertEqual(len(js), len(py))
        for a, b in zip(py, js):
            self.assertEqual({k: a[k] for k in a if k != 'messages'}, {k: b[k] for k in b if k != 'messages'}, a['name'])
            self.assertEqual(len(a['messages']), len(b['messages']), a['name'])
            for i, (x, y) in enumerate(zip(a['messages'], b['messages'])):
                self.assertEqual(x, y, '%s message %d' % (a['name'], i))

    def test_exported_eml_bytes(self):
        js = node('--eml', *self.paths)
        for name, msgs in load(self.paths):
            self.assertEqual(len(msgs), len(js[name]), name)
            for i, m in enumerate(msgs):
                self.assertEqual(export.export_eml(m), base64.b64decode(js[name][i]), '%s message %d' % (name, i))

    def test_index_plans_groups_and_pages(self):
        js, py = node('--index', *self.paths), python_index(self.paths)
        for key in ('groupKeys', 'emlNames', 'csvAll', 'csvKept', 'plans', 'mbox', 'record', 'archive', 'archiveSmall'):
            self.assertEqual(py[key], js[key], key)
        for key in ('frames', 'framesPlain', 'framesRemote'):
            for i, (a, b) in enumerate(zip(py[key], js[key])):
                self.assertEqual(a, b, '%s %d' % (key, i))

    def test_mailbox_scanner_in_chunks(self):
        boxes = [p for p in self.paths if p.endswith('.mbox')]
        for chunk in (1, 13, 512, 65536):
            for f in node('--ranges', str(chunk), *boxes):
                path = next(p for p in boxes if os.path.basename(p) == f['name'])
                with open(path, 'rb') as fh:
                    data = fh.read()
                sc = containers.MboxScanner()
                for o in range(0, len(data), chunk):
                    sc.push(data[o:o + chunk], o)
                self.assertEqual([list(r) for r in sc.finish()], f['ranges'], '%s in %d-byte chunks' % (f['name'], chunk))

    def test_archive_command_index_matches_csv_index(self):
        out = tempfile.mkdtemp()
        try:
            subprocess.run([sys.executable, '-m', 'carboncopy', 'archive'] + self.paths + ['--out', out], capture_output=True, cwd=ROOT)
            with open(os.path.join(out, 'index.csv'), encoding='utf-8', newline='') as fh:
                self.assertEqual(fh.read(), node('--index', *self.paths)['csvKept'])
        finally:
            shutil.rmtree(out)


def sample_paths():
    out = []
    for folder in ('samples', os.path.join('samples', 'awkward')):
        full = os.path.join(ROOT, folder)
        out += [os.path.join(full, n) for n in sorted(os.listdir(full)) if os.path.isfile(os.path.join(full, n))]
    return out


@unittest.skipUnless(NODE, 'node is not installed')
class SamplesAgree(Agreement, unittest.TestCase):
    paths = sample_paths()

    def test_every_sample_is_covered(self):
        names = {os.path.basename(p) for p in self.paths}
        self.assertIn('winmail.dat', names)
        self.assertIn('old-laptop-thunderbird.mbox', names)
        self.assertEqual(len(names), len(self.paths), 'sample names must be unique for the comparison')

    def test_group_keys_over_all_samples(self):
        keys = node('--index', *self.paths)['groupKeys']
        self.assertEqual(files.group_keys([m for _, ms in load(self.paths) for m in ms]), keys)
        self.assertLess(len(set(keys)), len(keys), 'some sample messages appear in more than one file')


@unittest.skipUnless(NODE, 'node is not installed')
class EdgeCasesAgree(Agreement, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        cls.paths = edgecases.build(cls.folder)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)


@unittest.skipUnless(NODE, 'node is not installed')
class StreamedZipAgrees(unittest.TestCase):
    """A Takeout-style ZIP64 zip that the companion reads a piece at a time (tiny thresholds stand in
    for a 20 GB download) gives exactly what the model gives reading the same zip whole."""

    def test_summary_of_a_streamed_zip(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, 'takeout.zip')
            with open(path, 'wb') as fh:
                fh.write(edgecases.zip64(edgecases.takeout_entries(os.path.join(ROOT, 'samples'))))
            out = io.StringIO()
            with mock.patch.object(sources, 'CHUNK_SIZE', 4096), mock.patch.object(sources, 'BIG_ENTRY', 3000), \
                    mock.patch.object(sources.MailFile, '_unpack', autospec=True, side_effect=sources.MailFile._unpack) as unpack, \
                    redirect_stdout(out):
                cli.main(['summary', '--json', path])
            self.assertEqual(unpack.call_count, 1)
            self.assertEqual(json.loads(out.getvalue()), node(path))
        finally:
            shutil.rmtree(folder)


@unittest.skipUnless(NODE, 'node is not installed')
class HostileInput(unittest.TestCase):
    """Crafted mail that once tripped the browser model up (each docstring says how); both versions must now agree."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.folder)

    def write(self, name, data):
        path = os.path.join(self.folder, name)
        with open(path, 'wb') as fh:
            fh.write(data)
        return path

    def html_mail(self, body, extra=''):
        return self.write('m.eml', ('From: a@x.example\r\nSubject: s\r\nMessage-ID: <s@x>\r\nMIME-Version: 1.0\r\n'
                                    'Content-Type: text/html; charset=utf-8\r\n%s\r\n' % extra).encode() + body.encode())

    def agree_on_summary(self, path):
        self.assertEqual(python_summary([path]), node(path))

    def agree_on_index(self, path):
        js, py = node('--index', path), python_index([path])
        self.assertEqual((py['frames'], py['archive']), (js['frames'], js['archive']))

    def test_html_entity_named_like_an_object_property(self):
        """50-html.js decodeEntities: `e in ENTITIES` also finds Object.prototype members, so "&constructor;"
        becomes "function Object() { [native code] }" in the text. The companion leaves it as written."""
        self.agree_on_summary(self.html_mail('<p>a &constructor; b &toString; c</p>'))

    def test_cid_named_like_an_object_property(self):
        """50-html.js sanitiseHtml: opts.cid[...] on a plain object returns Object for "cid:constructor", and
        attrQuote then throws, so the message cannot be shown at all."""
        self.agree_on_index(self.html_mail('<p>x <img src="cid:constructor"></p>'))

    def test_rtf_control_word_named_like_an_object_property(self):
        """40-outlook.js rtfConvert: RTF_CHARS[word] finds Object.prototype members, so \\constructor writes
        the function's source into the text (and throws in HTML mode, losing the whole body)."""
        path = self.write('r.msg', edgecases.msg_file([(edgecases.W.PT_UNICODE, 0x0037, 'RTF'), (edgecases.W.PT_BINARY, 0x1009,
                                                       edgecases.W.lzfu_compress(b'{\\rtf1\\ansi Hello \\constructor world}'))]))
        self.agree_on_summary(path)

    def test_rfc2231_parameter_named___proto__(self):
        """10-headers.js parseParams: `cont[name] = cont[name] || {}` with name "__proto__" writes into
        Object.prototype; the read throws, and every later message in the page fails to parse too."""
        self.agree_on_summary(self.write('p.eml', b'From: a@x.example\r\nSubject: s\r\nContent-Type: text/plain; __proto__*0=x\r\n\r\nhi'))

    def test_inline_message_attachment_in_a_rebuilt_eml(self):
        """70-export.js exportEml: attPart returns an object for message/rfc822 parts, and multipart() joins it
        as text, so a related part holds "[object Object]" instead of the attached message."""
        W = edgecases.W
        tnef = edgecases.struct.pack('<IH', 0x223E9F78, 1) + W.tnef_attr(1, 0x00069003, W.mapi_props([
            (W.PT_BINARY, 0x1013, b'<p><img src="cid:note1"></p>'), (W.PT_UNICODE, 0x0037, 'Inline message')]))
        tnef += W.tnef_attr(2, 0x00069002, b'\0' * 14) + W.tnef_attr(2, 0x0006800F, b'Subject: hi\r\n\r\nx')
        tnef += W.tnef_attr(2, 0x00069005, W.mapi_props([(W.PT_UNICODE, 0x3707, 'note.eml'), (W.PT_UNICODE, 0x3712, 'note1')]))
        path = self.write('inline.dat', tnef)
        self.assertEqual(export.export_eml(load([path])[0][1][0]), base64.b64decode(node('--eml', path)['inline.dat'][0]))

    def test_raw_astral_character_in_an_rfc2231_value(self):
        """10-headers.js pctBytes encodes one UTF-16 unit at a time, so a raw emoji in filename*= becomes
        two U+FFFD characters."""
        self.agree_on_summary(self.write('e.eml', ('From: a@x.example\r\nSubject: s\r\nMIME-Version: 1.0\r\nContent-Type: '
                                                   'multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: application/pdf\r\n'
                                                   "Content-Disposition: attachment; filename*=utf-8''\U0001F600.pdf\r\n\r\n%PDF\r\n--b--\r\n").encode()))

    def test_links_keep_the_forced_target_and_rel(self):
        """50-html.js sanitiseHtml appends target="_blank" and rel="noopener noreferrer" after the link's own
        target and rel; browsers keep the first of two, so rel="opener" survives."""
        self.agree_on_index(self.html_mail('<a href="https://x.example" target="_self" rel="opener">x</a>'))

    def test_archive_attachment_link_cannot_break_out_of_its_attribute(self):
        """70-export.js archiveHtml puts the attachment's type into a data: link that ARCHIVE_SCRIPT writes
        into href="..." unescaped, so a type like application/x"onmouseover="... adds an attribute."""
        self.agree_on_index(self.write('t.eml', b'From: a@x.example\r\nSubject: s\r\nMessage-ID: <t@x>\r\nMIME-Version: 1.0\r\n'
                                                b'Content-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: text/plain\r\n\r\nhi\r\n'
                                                b'--b\r\nContent-Type: application/x"onmouseover="alert(1)\r\nContent-Disposition: attachment; '
                                                b'filename=a.bin\r\nContent-Transfer-Encoding: base64\r\n\r\nAAAA\r\n--b--\r\n'))

    def test_line_breaks_in_names_cannot_add_headers_to_a_rebuilt_eml(self):
        """70-export.js encodeAddress and attPart copy names, addresses and attachment types into headers
        with their line breaks, so a crafted .msg can add a Bcc: (or any) header to the exported .eml."""
        W = edgecases.W
        path = self.write('n.msg', edgecases.msg_file(
            [(W.PT_UNICODE, 0x0037, 'Hello'), (W.PT_UNICODE, 0x0C1A, 'Eve\r\nBcc: victim@x.example'), (W.PT_UNICODE, 0x0C1F, 'eve@x.example')],
            atts=[[(W.PT_UNICODE, 0x3707, 'a.txt'), (W.PT_UNICODE, 0x370E, 'text/plain\r\nX-Injected: yes'), (W.PT_BINARY, 0x3701, b'x')]]))
        self.assertEqual(export.export_eml(load([path])[0][1][0]), base64.b64decode(node('--eml', path)['n.msg'][0]))


if __name__ == '__main__':
    unittest.main()
