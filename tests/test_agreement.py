"""The browser app's model (run in Node.js) and the companion must agree.

Every file in samples/ and samples/awkward/, and every hand-made edge case from
edgecases.py, is read by both. The summaries, the exported .eml bytes, the CSV
index, attachment plans for every scheme, group keys, the merged mailbox, the
frame documents, the printable record, the one-file archive, the conversations
and their records must match exactly. Skipped only when node is not installed.

HostileInput holds crafted mail that once tripped the model up. KnownModelBugs
holds inputs on which both versions are still wrong (see each docstring): those
tests expect the correct behaviour and are expected failures until the model is
fixed and the companion follows it.
"""

import base64
import hashlib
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
from carboncopy import archive, cli, containers, export, files, folders, html, sources, threads  # noqa: E402

NODE = shutil.which('node')
AGREE = os.path.join(HERE, 'agree.js')


def node(*args):
    run = subprocess.run([NODE, AGREE] + list(args), capture_output=True, cwd=ROOT)
    if run.returncode:
        raise AssertionError('agree.js failed: ' + run.stderr.decode('utf-8', 'replace')[-800:])
    return json.loads(run.stdout.decode('utf-8'))


def node_strings(texts=(), subjects=()):
    """quotedSplit of each text and normaliseSubject of each subject, from the model."""
    run = subprocess.run([NODE, AGREE, '--strings'], input=json.dumps({'texts': list(texts), 'subjects': list(subjects)}).encode(),
                         capture_output=True, cwd=ROOT)
    if run.returncode:
        raise AssertionError('agree.js failed: ' + run.stderr.decode('utf-8', 'replace')[-800:])
    return json.loads(run.stdout.decode('utf-8'))


def python_strings(texts=(), subjects=()):
    return {'splits': [list(threads.quoted_split(*t) if isinstance(t, list) else threads.quoted_split(t)) for t in texts], 'subjects': [threads.normalise_subject(s) for s in subjects]}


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
    off = {f['name'] for f in folders.folder_list(firsts) if f['leftOut']}
    kept = export.by_date([m for m in firsts if not m.flags.get('deleted') and any(f not in off for f in folders.folder_names(m))])
    used, saved, used_f, by_folder = set(), {}, set(), {}
    for m in kept:
        year = files.display_date(m)['date'][:4] if m.date_ms is not None else 'undated'
        saved[id(m)] = export.unique_path('Messages/' + year + '/' + export.eml_file_name(m), used)
        where = folders.folder_path(archive.kept_folder(folders.folder_names(m), off.__contains__))
        by_folder[id(m)] = export.unique_path('Messages/' + where + '/' + export.eml_file_name(m), used_f)
    mailboxes = [{'name': f['name'], 'path': 'Mailboxes/' + folders.folder_path(f['name']) + '.mbox', 'mbox': base64.b64encode(
        export.export_mbox([m for m in kept if f['name'] in folders.folder_names(m)])).decode()}
        for f in folders.folder_list(kept) if f['name'] not in off]
    paths_map = {p['sha']: 'Attachments/' + p['path'] for p in export.plan_attachments(kept, 'by-sender') if not p['dupOf']}
    frame = lambda m, o: dict(zip(('doc', 'stats'), html.frame_doc(m, o)))  # noqa: E731
    return {
        'groupKeys': keys,
        'emlNames': [export.eml_file_name(m) for m in msgs],
        'csvAll': export.csv_index([(m, '') for m in msgs]),
        'csvKept': export.csv_index([(m, saved[id(m)]) for m in kept]),
        'csvKeptByFolder': export.csv_index([(m, by_folder[id(m)]) for m in kept]),
        'mailboxes': mailboxes,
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


def python_threads(paths):
    """What agree.js --threads prints, from the companion."""
    loaded = load(paths)
    msgs = [m for _, ms in loaded for m in ms]
    convos = threads.conversations(msgs)
    return {
        'together': threads.thread_keys(msgs),
        'each': {name: threads.thread_keys(ms) for name, ms in loaded},
        'subjects': [threads.normalise_subject(m.subject) for m in msgs],
        'splits': [list(threads.quoted_split(m.text or '')) for m in msgs],
        'conversations': [[k, v] for k, v in convos.items()],
        'records': [{'key': k, 'doc': export.record_document([msgs[i] for i in v], 'Conversation: ' + threads.conversation_subject(msgs[v[-1]]),
                                                            '22 December 2026', conversation=True)} for k, v in convos.items() if len(v) > 1],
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
        for key in ('groupKeys', 'emlNames', 'csvAll', 'csvKept', 'csvKeptByFolder', 'mailboxes', 'plans', 'mbox', 'record',
                    'archive', 'archiveSmall'):
            self.assertEqual(py[key], js[key], key)
        for key in ('frames', 'framesPlain', 'framesRemote'):
            for i, (a, b) in enumerate(zip(py[key], js[key])):
                self.assertEqual(a, b, '%s %d' % (key, i))

    def test_conversations_and_their_records(self):
        js, py = node('--threads', *self.paths), python_threads(self.paths)
        self.assertTrue(any(len(v) > 1 for _, v in js['conversations']), 'some conversations have more than one message')
        for key in ('together', 'each', 'subjects', 'conversations'):
            self.assertEqual(py[key], js[key], key)
        for i, (a, b) in enumerate(zip(py['splits'], js['splits'])):
            self.assertEqual(a, b, 'quotedSplit of message %d' % i)
        self.assertEqual(len(py['splits']), len(js['splits']))
        self.assertEqual([r['key'] for r in py['records']], [r['key'] for r in js['records']])
        for a, b in zip(py['records'], js['records']):
            self.assertEqual(a['doc'], b['doc'], a['key'])

    def test_folders(self):
        js = node('--folders', *self.paths)
        loaded = load(self.paths)
        self.assertEqual({name: [folders.folder_names(m) for m in ms] for name, ms in loaded}, js['names'])
        self.assertEqual({name: folders.folder_list(ms) for name, ms in loaded}, js['each'])
        together = folders.folder_list([m for _, ms in loaded for m in ms])
        self.assertEqual(together, js['together'])
        self.assertEqual([folders.folder_path(f['name']) for f in together], js['paths'])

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
        """By year and by folder (emlPath in src/ui/50-keep.js), with the mailbox for each folder the app writes."""
        out = tempfile.mkdtemp()
        try:
            js = node('--index', *self.paths)
            for arrange, key in (('year', 'csvKept'), ('folder', 'csvKeptByFolder')):
                folder = os.path.join(out, arrange)
                subprocess.run([sys.executable, '-m', 'carboncopy', 'archive'] + self.paths + ['--out', folder, '--arrange', arrange,
                                                                                               '--mailboxes'], capture_output=True, cwd=ROOT)
                with open(os.path.join(folder, 'index.csv'), encoding='utf-8', newline='') as fh:
                    self.assertEqual(fh.read(), js[key], arrange)
            # Each folder's mailbox holds what the app writes. Where two folders make the same file name (Inbox and
            # INBOX, Work:Old and Work Old), the app writes two zip entries with one name; the companion numbers the second.
            with open(os.path.join(out, 'year', archive.MANIFEST), encoding='utf-8') as fh:
                written = json.load(fh)['mailboxes']
            self.assertEqual(sorted(written), sorted(b['name'] for b in js['mailboxes']))
            clashes = {b['path'].lower() for b in js['mailboxes'] if [c['path'].lower() for c in js['mailboxes']].count(b['path'].lower()) > 1}
            for b in js['mailboxes']:
                with open(os.path.join(out, 'year', *written[b['name']].split('/')), 'rb') as fh:
                    self.assertEqual(fh.read(), base64.b64decode(b['mbox']), b['name'])
                if b['path'].lower() not in clashes:
                    self.assertEqual(written[b['name']], b['path'])
            self.assertEqual(len({p.lower() for p in written.values()}), len(written))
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


GMAIL_FORWARD = ('For your records.\n\n---------- Forwarded message ---------\nFrom: Tom Ashdown <tom@x.example>\nDate: Tue, 15 Dec 2026 '
                 'at 09:12\nSubject: Invoice\nTo: Ana <ana@x.example>\n\nThe invoice is attached.')
OUTLOOK_FORWARD = ('Please deal with this.\n\n________________________________\nFrom: Tom Ashdown <tom@x.example>\nSent: 15 December 2026 '
                   '09:12\nTo: Ana\nSubject: FW: Invoice\n\nThe invoice is attached.')

QUOTED = [
    # Gmail, the "On ... wrote:" line wrapped over two lines, and on one
    'Sounds good.\n\nOn Tue, 15 Dec 2026 at 09:12, Ana Novak <ana@x.example>\nwrote:\n> Shall we meet?\n',
    'Yes.\r\n\r\nOn Tue, 15 Dec 2026, Ana wrote:\r\n> Hi\r\n',
    'Yes.\n\nOn Tue, 15 Dec 2026, Ana wrote: \t\n> Hi',
    'Yes.\n\nOn Tue, 15 Dec 2026, Ana Wrote:\n> capital W is not a quote line',
    'Ja.\n\nOn 15.12.2026 Ana schrieb:\n> Hallo',
    'Oui.\n\nOn 15 d\u00e9c. 2026, Ana a \u00e9crit :\n> Bonjour',
    'Oui.\n\nLe 15 d\u00e9c. 2026, Ana a \u00e9crit :\n> only the English "On" opens the line',
    'One\n\nOn a\nsecond\nthird line wrote:\n> three lines is too many',
    # Outlook From:/Sent: blocks, with and without the line of underscores
    'Agreed.\n\nFrom: Ana Novak <ana@x.example>\nSent: 15 December 2026 09:12\nTo: Ben\nSubject: Offer\n\nHello',
    'Agreed.\n\n________________________________\nFrom: Ana\nSent: Tuesday\nTo: Ben',
    'Agreed.\n\n_________\nFrom: nine underscores and no Sent line',
    'Souhlas\u00edm.\n\nOd: Ana Nov\u00e1kov\u00e1 <ana@x.cz>\nOdesl\u00e1no: 15. prosince 2026 9:12\nKomu: Ben',
    'Danke.\n\nVon: Ana\nGesendet: Dienstag',
    # "-----Original Message-----" and its translations, in any case
    'See below.\n\n-----Original Message-----\nFrom: Ana',
    'See below.\n\n----- original message ----- \t\nFrom: Ana',
    'See below.\n\n--\u00a0ORIGINAL MESSAGE\u00a0--\nFrom: Ana',
    'Viz n\u00ed\u017ee.\n\n-------- P\u016fvodn\u00ed zpr\u00e1va --------\nOd: Ana',
    'Viz n\u00ed\u017ee.\n\n-------- P\u016eVODN\u00cd ZPR\u00c1VA --------\nOd: Ana',
    'Pozri ni\u017e\u0161ie.\n\n----- P\u00f4vodn\u00e1 spr\u00e1va -----\nOd: Ana',
    'Siehe unten.\n\n-----URSPR\u00dcNGLICHE NACHRICHT-----\nVon: Ana',
    'Voir ci-dessous.\n\n-------- Message d\'origine --------\nDe: Ana',
    'Ver abajo.\n\n-----Mensaje original-----\nDe: Ana',
    'Not a quote.\n\n- Original Message -\nFrom: Ana',
    # Czech "Dne ... napsal(a):", on one line and wrapped
    'D\u011bkuji.\n\nDne \u00fat 15. 12. 2026 v 9:12 Ana Nov\u00e1kov\u00e1 <ana@x.cz> napsal(a):\n> Dobr\u00fd den',
    'D\u011bkuji.\n\nDne 15.12.2026 9:12 Ana\nnapsala:\n> Dobr\u00fd den',
    'D\u011bkuji.\n\nDne 15.12.2026 9:12 Jan napsal :\n> Dobr\u00fd den',
    # ">" quoting: two quoted lines in a row, not one
    'I agree.\n\n> You said\n> this',
    'I agree.\n> only one quoted line\nand more of mine',
    'I agree.\r\n> one\r\n> two',
    # forwarded messages (see KnownModelBugs) and one the model leaves whole
    GMAIL_FORWARD, OUTLOOK_FORWARD,
    'FYI\n\nBegin forwarded message:\n\nFrom: Tom <tom@x.example>\nSubject: Invoice\nDate: 15 December 2026\n\nAttached.',
    # all quote, or nothing of the sender's own before the quote
    '> earlier\n> text',
    'On Tue, Ana wrote:\n> x',
    ' \t\n\u3000\nOn Tue, Ana wrote:\n> x',
    '',
    # the earliest quote wins; whitespace JavaScript knows (and \x85, which it does not) is trimmed
    'Mine.\n\n> a\n> b\n\nOn Tue, Ana wrote:\n> c',
    'Mine.\ufeff\u2003\n\n> a\n> b',
    'Mine.\x85\n\n> a\n> b',
    # other line breaks, and lengths counted in UTF-16 units as JavaScript counts them
    'ok\u2028On Tue, Ana wrote:\u2028> x',
    'ok\rOn Tue, Ana wrote:\r> x',
    '\U0001F600 ok\n\nOn Tue, Ana wrote:\n> x \U0001F600',
    'ok\n\nOn ' + '\U0001F600' * 99 + ' wrote:\n> 199 units fit',
    'ok\n\nOn ' + '\U0001F600' * 100 + ' wrote:\n> 201 units do not',
    'ok\n\nOn ' + 'x' * 200 + '\n' + '\U0001F600' * 100 + 'wrote:\n> exactly 200 on each line',
    'ok\n\nOn ' + 'x' * 201 + ' wrote:\n> too long',
    'ok \ud83d\n\n> a lone surrogate\n> before the quote',
]

SUBJECTS = [
    '', 'Re:', 'Re: Fwd: RE: Deposit', 'Re[2]: Re[10]: Offer', 'AW: WG: Angebot', 'Odp: Ynt: Antw: SV: VS: RIF: TR: ENC: RES: R: x',
    '[Society] Re: [Society] Agenda', 'Re: [a] Re: [b] Re: [c] Re: [d] Re: [e] Re: [f] x', '  re :  RE:x', 'Re:Re:Re:x',
    '\u3000Re:\u3000x', 'Re:\x1cx', 'Fw: Re[x]: y', '[] x', '[x]', '[' + 'a' * 40 + '] kept off', '[' + 'a' * 41 + '] kept on',
    '[' + '\U0001F600' * 20 + '] forty units', '[' + '\U0001F600' * 20 + 'a] forty-one units', 'Re: \U0001F600',
    'R\u00c9SUM\u00c9', '\u0130stanbul', '\u03a3\u0391\u03a3', '\u017fv: long s is not s', 'Re:Invent recap', 'Re\t:\tTabs  and\n\nlines',
]


def node_checksums(**given):
    run = subprocess.run([NODE, AGREE, '--checksums'], input=json.dumps(given).encode(), capture_output=True, cwd=ROOT)
    if run.returncode:
        raise AssertionError('agree.js failed: ' + run.stderr.decode('utf-8', 'replace')[-800:])
    return json.loads(run.stdout.decode('utf-8'))


H = [hashlib.sha256(bytes([k])).hexdigest() for k in range(6)]
SUM_TEXTS = [
    H[0] + '  index.csv\n' + H[1] + '  Messages/2026/2026-12-01 Priya Nair - Deposit.eml\n',
    H[0] + '  a.txt\r\n' + H[1] + ' *b.txt\r\n',
    '\ufeff' + H[2].upper() + '  Attachments/P\u0159\u00edlohy/\u00da\u010det \u010d. 5.pdf\n',
    H[3] + '   three spaces, so the name starts with one\n' + H[3] + '  trailing spaces  \n',
    H[4] + ' one space only\n' + H[4] + '\ttab\n ' + H[4] + '  leading space\n',
    H[5][:63] + '  short\n' + H[5] + 'a  long\n' + 'SHA256 (bsd.txt) = ' + H[5] + '\n# a comment\n\n',
    H[0] + '  smile \U0001F600.txt\n' + H[1] + '  line\u2028separator\n' + H[2] + '  carriage\rreturn\n',
    H[0] + '  ends with two\r\r\n\ufeff' + H[1] + '  second line starts with a BOM\n',
    '', '\ufeff', '\n\n', H[0] + '  no final line break',
]
SUM_LISTS = [[['a b/\u00e7a va.txt', H[0]], ['x', H[1]]], [], [['only', H[2]]]]
SUM_COMPARES = [
    {'text': H[0] + '  same\n' + H[1] + '  changed\n' + H[2] + '  missing\n',
     'actual': [['same', H[0]], ['changed', H[3]], ['added', H[4]], ['checksums.sha256', H[5]], ['sub/checksums.sha256', H[5]]]},
    {'text': H[0].upper() + '  upper\n' + H[0] + '  twice\n' + H[0] + '  twice\n', 'actual': [['upper', H[0]], ['twice', H[0]]]},
    {'text': '', 'actual': [['a', H[0]]]},
    {'text': H[1] + '  a\n', 'actual': []},
]


@unittest.skipUnless(NODE, 'node is not installed')
class ChecksumsAgree(unittest.TestCase):
    """checksums.sha256: written, read back in its many spellings, and compared with what is there."""

    def test_checksums(self):
        js = node_checksums(texts=SUM_TEXTS, lists=SUM_LISTS, compares=SUM_COMPARES)
        for text, a, b in zip(SUM_TEXTS, js['parsed'], [export.parse_checksums(t) for t in SUM_TEXTS]):
            self.assertEqual(b, a, repr(text[:90]))
        self.assertEqual([export.checksum_text(x) for x in SUM_LISTS], js['written'])
        self.assertEqual([export.compare_checksums(export.parse_checksums(c['text']), dict(c['actual'])) for c in SUM_COMPARES],
                         js['compared'])
        self.assertEqual([len(p) for p in js['parsed']], [2, 2, 1, 2, 0, 0, 1, 0, 0, 0, 0, 1])
        self.assertEqual(js['compared'][0], {'matched': 1, 'changed': ['changed'], 'missing': ['missing'], 'added': ['added', 'sub/checksums.sha256']})


@unittest.skipUnless(NODE, 'node is not installed')
class ConversationsAgree(unittest.TestCase):
    """Hand-made quoting and subjects, and the limit on how many messages one subject may join."""

    def test_quoted_split(self):
        js, py = node_strings(texts=QUOTED)['splits'], python_strings(texts=QUOTED)['splits']
        for text, a, b in zip(QUOTED, py, js):
            self.assertEqual(a, b, repr(text[:60]))
        self.assertEqual(len(py), len(js))
        cut = sum(1 for _, q in js if q)
        self.assertGreater(cut, 25, 'most of the hand-made cases are split')
        self.assertLess(cut, len(QUOTED) - 10, 'and some are left whole')

    def test_normalised_subjects(self):
        self.assertEqual(python_strings(subjects=SUBJECTS)['subjects'], node_strings(subjects=SUBJECTS)['subjects'])

    def test_one_subject_joins_at_most_400_messages(self):
        """Every message is a reply sharing a person with every other; 400 make one conversation, 401 make 401.
        Unrelated mail makes up the rest of each mailbox, so the shared people are not taken for its owner."""
        folder = tempfile.mkdtemp()
        try:
            paths = []
            for n in (400, 401):
                paths.append(os.path.join(folder, 'news-%d.mbox' % n))
                news = [edgecases.note('Club <club@x.example>', 'Me <me@x.example>', 'Re: Weekly news', None, 'News %d' % i,
                                       '<n%d@x.example>' % i) for i in range(n)]
                other = [edgecases.note('Sender %d <s%d@y.example>' % (i, i), 'Reader %d <r%d@y.example>' % (i, i), 'Topic number %d' % i,
                                        None, 'Other %d' % i, '<o%d@y.example>' % i) for i in range(n + 1)]
                with open(paths[-1], 'wb') as fh:
                    fh.write(edgecases.mbox(news + other))
            js = node('--threads', *paths)
            self.assertEqual(python_threads(paths)['each'], js['each'])
            self.assertEqual(len(set(js['each']['news-400.mbox'][:400])), 1)
            self.assertEqual(len(set(js['each']['news-401.mbox'][:401])), 401)
            self.assertEqual(threads.thread_keys([m for _, ms in load(paths) for m in ms]), js['together'])
        finally:
            shutil.rmtree(folder)


@unittest.skipUnless(NODE, 'node is not installed')
class QuotesThatOnceWentWrong(unittest.TestCase):
    """Forwards and Czech attributions that the first version of quotedSplit cut in the wrong place."""

    def test_forwarded_messages_are_left_whole(self):
        """A forwarded message's own "From:" and "Date:" (Gmail) or underscores and "From:" (Outlook) look like
        quoted history; a forward is kept whole, found by Gmail's marker line or, for Outlook, the FW: subject."""
        whole = [[GMAIL_FORWARD, ''], [OUTLOOK_FORWARD, '']]
        texts = [GMAIL_FORWARD, [OUTLOOK_FORWARD, 'FW: Invoice']]
        self.assertEqual(node_strings(texts=texts)['splits'], whole)
        self.assertEqual(python_strings(texts=texts)['splits'], whole)
        cut = node_strings(texts=[[OUTLOOK_FORWARD, 'RE: Invoice']])['splits'][0]
        self.assertEqual(cut[0], 'Please deal with this.')

    def test_plain_napsal_opens_a_quote(self):
        """Gmail's Czech attribution ends "napsal:", with no "(a)"."""
        text = 'D\u00edky.\n\nDne \u00fat 15. 12. 2026 v 9:12 u\u017eivatel Ana <ana@x.cz> napsal:\n> Dobr\u00fd den\n> jak se m\u00e1te'
        right = [['D\u00edky.', text[text.index('Dne'):]]]
        self.assertEqual(node_strings(texts=[text])['splits'], right)
        self.assertEqual(python_strings(texts=[text])['splits'], right)


if __name__ == '__main__':
    unittest.main()
