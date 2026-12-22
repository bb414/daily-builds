"""The archive folder: messages by year (or by folder), attachments saved once, a CSV index,
a static website of the mail and, if asked, a mailbox file per folder, with a manifest so later
runs add only new messages."""

import datetime
import hashlib
import json
import os
import tempfile
from collections import OrderedDict
from urllib.parse import quote

from . import core, export, files, folders as fo, headers as hd
from .html import esc_html, frame_doc

MANIFEST = 'carboncopy-archive.json'
SCHEME_TEXT = {
    'by-sender': 'In a folder for each sender',
    'by-month': 'In a folder for each month',
    'by-message': 'In a folder for each message',
    'flat': 'All in one folder, dated',
}
ARRANGE_TEXT = {'year': 'in a folder for each year', 'folder': 'in the folders they were filed in'}


UMASK = os.umask(0o22)
os.umask(UMASK)


class ArchiveError(Exception):
    pass


def write_atomic(path, data):
    """Write a file whole or not at all."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.carboncopy-')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
        os.chmod(tmp, 0o666 & ~UMASK)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def same_file(path, data):
    try:
        if os.path.getsize(path) != len(data):
            return False
        with open(path, 'rb') as fh:
            return fh.read() == data
    except OSError:
        return False


class Mailboxes:
    """Mailbox files written side by side as the messages come, each under a temporary name until
    all are complete, with only a few open at once: nothing is held in memory, however big."""

    MOST_OPEN = 32

    def __init__(self):
        self.open, self.started = OrderedDict(), []

    def write(self, path, data):
        fh = self.open.pop(path, None)
        if fh is None:
            if len(self.open) >= self.MOST_OPEN:
                self.open.popitem(last=False)[1].close()
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            fh = open(path + '.part', 'ab' if path in self.started else 'wb')
            if path not in self.started:
                self.started.append(path)
        self.open[path] = fh
        fh.write(data)

    def _close(self):
        while self.open:
            self.open.popitem()[1].close()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        self._close()
        for path in self.started:
            if kind is None:
                os.replace(path + '.part', path)
            elif os.path.exists(path + '.part'):
                os.unlink(path + '.part')


def mailbox_paths(names, prefix='', used=None):
    """{folder: its mailbox file}, as folderPath gives it, made different where two would share a name."""
    used = set() if used is None else used
    return {name: export.unique_path(prefix + fo.folder_path(name) + '.mbox', used) for name in names}


def kept_folder(names, off):
    """Where an .eml file goes when arranged by folder: the first folder not left out, else the first
    (emlPath in src/ui/50-keep.js)."""
    return next((f for f in names if not off(f)), names[0])


def url(path):
    return '/'.join(quote(part) for part in path.split('/'))


def year_of(m):
    lp = files.display_date(m)
    return lp['date'][:4] if lp else 'undated'


class Archive:
    def __init__(self, folder, scheme='by-sender', arrange=None, mailboxes=False):
        self.folder = folder
        self.path = os.path.join(folder, MANIFEST)
        self.data = {'app': 'carbon-copy', 'kind': 'archive', 'version': 1, 'scheme': scheme, 'arrange': arrange or 'year',
                     'mailboxes': {} if mailboxes else None, 'messages': [], 'attachments': {}}
        self.scheme_changed = self.arrange_changed = False
        self.new_folders = set()
        self.written, self.removed = set(), set()  # paths in the archive this run wrote or took away
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding='utf-8') as fh:
                    data = json.load(fh)
            except (OSError, ValueError) as e:
                raise ArchiveError('The archive\u2019s list of contents (%s) could not be read: %s' % (MANIFEST, e)) from e
            if data.get('app') != 'carbon-copy' or data.get('kind') != 'archive':
                raise ArchiveError('%s in %s was not made by Carbon copy\u2019s archive command.' % (MANIFEST, folder))
            self.data = data
            self.scheme_changed = data.get('scheme') != scheme
            data.setdefault('arrange', 'year')
            self.arrange_changed = arrange is not None and arrange != data['arrange']
            if mailboxes and data.get('mailboxes') is None:
                data['mailboxes'] = {}
        elif os.path.isdir(folder) and any(not n.startswith('.') for n in os.listdir(folder)):
            raise ArchiveError('%s already has files in it but is not a Carbon copy archive. Choose an empty folder '
                               'or one made by this command.' % folder)

    def put(self, path, data):
        """Write a file of the archive, given by its path inside it."""
        write_atomic(os.path.join(self.folder, *path.split('/')), data)
        self.written.add(path)

    def write_checksums(self):
        """checksums.sha256: a fingerprint of every file in the archive, by path. A file this run wrote is read again;
        one it left alone keeps the fingerprint it was given when it was written, so a change made to it since
        still shows when the archive is checked. Returns the paths fingerprinted before that are no longer here."""
        before = {}
        try:
            with open(os.path.join(self.folder, export.CHECKSUMS), 'rb') as fh:
                before = {e['path']: e['hash'] for e in export.parse_checksums(core.get_decoder('utf-8')(fh.read()))}
        except OSError:
            pass
        sums = []
        for root, dirs, names in os.walk(self.folder):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            for n in names:
                rel = os.path.relpath(os.path.join(root, n), self.folder).replace(os.sep, '/')
                if n.startswith('.') or rel == export.CHECKSUMS:
                    continue
                if rel in before and rel not in self.written:
                    sums.append((rel, before[rel]))
                else:
                    with open(os.path.join(root, n), 'rb') as fh:
                        h = hashlib.sha256()
                        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
                            h.update(chunk)
                    sums.append((rel, h.hexdigest()))
        sums.sort()
        write_atomic(os.path.join(self.folder, export.CHECKSUMS), core.utf8_bytes(export.checksum_text(sums)))
        here = {p for p, _ in sums}
        return sorted(p for p in before if p not in here and p not in self.removed)

    @property
    def scheme(self):
        return self.data['scheme']

    @property
    def arrange(self):
        return self.data['arrange']

    def known(self):
        return [(m['key'], m['fp'], m['hasId'], m['group']) for m in self.data['messages']]

    def add(self, library, chosen, off=fo.left_out):
        """Write the chosen messages (Lights, distinct and not yet archived); off says which folders are
        left out. Returns (messages added, files saved)."""
        msgs = self.data['messages']
        used_msgs = {m['saved'].lower() for m in msgs}
        seen = {sha: p[len('Attachments/'):] for sha, p in self.data['attachments'].items()}
        used_atts = {p.lower() for p in seen.values()}
        chosen = export.by_date(chosen)
        plan = export.plan_attachments(chosen, self.scheme, used=used_atts, seen=seen)
        by_msg = {}
        for p in plan:
            by_msg.setdefault(id(p['msg']), []).append(p)
        saved_files = 0
        for light in chosen:
            full = library.load(light)
            year = year_of(light)
            where = fo.folder_path(kept_folder(light.folders, off)) if self.arrange == 'folder' else year
            saved = export.unique_path('Messages/' + where + '/' + export.eml_file_name(light), used_msgs)
            page = 'pages/' + saved[len('Messages/'):-len('.eml')] + '.html'
            self.put(saved, export.export_eml(full))
            data_by_sha = {files.attachment_sha(a): a.data for a in files.visible_attachments(full)}
            atts = []
            for p in by_msg.get(id(light), []):
                path = 'Attachments/' + p['path']
                if not p['dupOf']:
                    if not same_file(os.path.join(self.folder, *path.split('/')), data_by_sha[p['sha']]):
                        self.put(path, data_by_sha[p['sha']])
                    self.data['attachments'][p['sha']] = path
                    saved_files += 1
                atts.append({'name': p['att'].name, 'size': p['att'].size, 'path': path})
            lp = files.display_date(light)
            entry = {
                'key': light.key, 'fp': light.fp, 'hasId': light.has_id, 'group': light.group, 'dateMs': light.date_ms,
                'year': year, 'saved': saved, 'page': page, 'row': export.csv_row(light, saved),
                'subject': light.subject or '(no subject)', 'from': hd.format_address(light.from_),
                'fromName': (light.from_.name or light.from_.address) if light.from_ else '',
                'to': export.address_line(light.to), 'cc': export.address_line(light.cc),
                'date': lp['date'] + ' ' + lp['time'] + ' (' + lp['zone'] + ')' if lp else 'no date',
                'labels': light.labels, 'folders': light.folders, 'snippet': light.snippet, 'deleted': light.deleted, 'atts': atts,
                'notes': [n.code for n in light.notes if n.code not in ('tnef-opened', 'rtf-body', 'html-from-rtf')],
            }
            self.put(page, core.utf8_bytes(message_page(full, entry)))
            msgs.append(entry)
            self.new_folders.update(light.folders)
        return len(chosen), saved_files

    def save(self, off=fo.left_out):
        """Write the index, the website, the read-me and the mailboxes (if kept), then the manifest.
        Returns the mailboxes as [(folder, messages, path)] when they are kept, else None."""
        msgs = sorted(self.data['messages'], key=lambda m: float('inf') if m['dateMs'] is None else m['dateMs'])
        self.data['messages'] = msgs
        boxes = self.write_mailboxes(off) if self.data.get('mailboxes') is not None else None
        self.put('index.csv', core.utf8_bytes(export.csv_text(m['row'] for m in msgs)))
        self.put('index.html', core.utf8_bytes(index_page(msgs, self.scheme)))
        self.data['added'] = datetime.date.today().isoformat()
        self.write_readme(boxes is not None)
        self.write_manifest()
        return boxes

    def refresh_mailboxes(self, off=fo.left_out):
        """With nothing new to add, bring the mailboxes up to date with the folders chosen this time."""
        boxes = self.write_mailboxes(off)
        self.write_readme(True)
        self.write_manifest()
        return boxes

    def write_readme(self, mailboxes):
        text = readme(self.data['messages'], self.scheme, self.arrange, mailboxes, self.data.get('added'))
        self.put('Read me.txt', core.utf8_bytes(text))

    def write_manifest(self):
        text = json.dumps(self.data, ensure_ascii=False, indent=1)
        self.put(MANIFEST, core._SURR.sub(lambda m: '\\u%04x' % ord(m.group()), text).encode('utf-8'))

    def write_mailboxes(self, off):
        """Mailboxes/<folder>.mbox for every folder of the archived messages not left out, oldest first,
        made from the .eml files kept here. Only those with new messages (or none yet) are written again."""
        msgs = self.data['messages']
        listed = fo.folder_list_from(entry_folders(m) for m in msgs)
        wanted = [f['name'] for f in listed if not off(f['name'])]
        before = self.data['mailboxes']
        paths = {f: before[f] for f in wanted if f in before}  # a folder keeps its file from run to run
        paths.update(mailbox_paths([f for f in wanted if f not in before], 'Mailboxes/', {p.lower() for p in paths.values()}))
        redo = {f for f in wanted if f in self.new_folders or before.get(f) != paths[f]
                or not os.path.exists(os.path.join(self.folder, *paths[f].split('/')))}
        with Mailboxes() as out:
            for m in msgs:
                names = [f for f in entry_folders(m) if f in redo]
                if names:
                    with open(os.path.join(self.folder, *m['saved'].split('/')), 'rb') as fh:
                        data = export.mbox_entry(fh.read(), m['row'][4], m['dateMs'])
                    for f in names:
                        out.write(os.path.join(self.folder, *paths[f].split('/')), data)
                        self.written.add(paths[f])
        for f, p in before.items():
            if paths.get(f) != p and os.path.exists(os.path.join(self.folder, *p.split('/'))):
                os.unlink(os.path.join(self.folder, *p.split('/')))
                self.removed.add(p)
        self.data['mailboxes'] = {f: paths[f] for f in wanted}
        counts = {f['name']: f['count'] for f in listed}
        return [(f, counts[f], paths[f]) for f in wanted]


PAGE_STYLE = (
    'body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#eef1f4;color:#1c2430}'
    'header{padding:16px 20px 12px;background:#1c2430;color:#f2f5f8}header a{color:#bcd3ff}h1{margin:4px 0 6px;font-size:21px}'
    'dl{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;margin:0 0 8px}dt{font-weight:600}dd{margin:0}'
    'ul{margin:4px 0 8px;padding-left:20px}.note{margin:4px 0;color:#ffd9a8}'
    'iframe{display:block;width:100%;height:72vh;border:0;background:#fff;resize:vertical}'
    'main{max-width:1100px;margin:0 auto;padding:16px 20px}section h2{font-size:18px;margin:18px 0 6px}'
    'ol{list-style:none;margin:0;padding:0;background:#fff;border:1px solid #d6dde5}'
    'li{border-top:1px solid #e3e8ee}li:first-child{border-top:0}li a{display:grid;grid-template-columns:150px minmax(0,220px) 1fr auto;'
    'gap:10px;padding:8px 12px;color:inherit;text-decoration:none}li a:hover{background:#f4f7fb}'
    'li span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.when,.files{color:#5a6675;font-size:13px}'
    '.deleted .subject{text-decoration:line-through}#q{width:100%;max-width:520px;padding:9px 11px;font:inherit;border:0;'
    'border-radius:4px}#count{margin:6px 0 0;opacity:.8}[hidden]{display:none}'
    '@media (max-width:720px){li a{grid-template-columns:1fr}}')


def message_page(msg, entry):
    """One message: who, when, the files (linked to the attachments folder), the .eml, and the body in a sandboxed frame."""
    up = '../' * entry['page'].count('/')
    rows = [('From', entry['from']), ('To', entry['to'])]
    if entry['cc']:
        rows.append(('Cc', entry['cc']))
    rows.append(('Date', entry['date']))
    if entry['labels']:
        rows.append(('Labels', ', '.join(entry['labels'])))
    head = '<dl>' + ''.join('<dt>%s</dt><dd>%s</dd>' % (k, esc_html(v)) for k, v in rows) + '</dl>'
    if entry['atts']:
        head += '<ul>' + ''.join('<li><a href="%s">%s</a> \u00b7 %s</li>' % (
            esc_html(up + url(a['path'])), esc_html(a['name']), export.human_size(a['size'])) for a in entry['atts']) + '</ul>'
    head += '<p><a href="%s">The message as an .eml file</a>, to open in your mail program.</p>' % esc_html(up + url(entry['saved']))
    head += ''.join('<p class="note">%s</p>' % esc_html(core.NOTE_TEXT.get(c, c)) for c in entry['notes'])
    doc = frame_doc(msg)[0]
    return ('<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            'initial-scale=1"><title>' + esc_html(entry['subject']) + '</title><style>' + PAGE_STYLE + '</style></head><body><header><a href="'
            + up + 'index.html">All messages</a><h1>' + esc_html(entry['subject']) + '</h1>' + head + '</header>'
            '<iframe title="Message text" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="'
            + doc.replace('&', '&amp;').replace('"', '&quot;') + '"></iframe></body></html>')


INDEX_SCRIPT = (
    '(function(){var d=JSON.parse(document.getElementById("data").textContent),q=document.getElementById("q"),'
    'c=document.getElementById("count"),items=document.querySelectorAll("li[data-i]"),secs=document.querySelectorAll("section");'
    'function draw(){var w=q.value.toLowerCase().split(/\\s+/).filter(Boolean),n=0;'
    '[].forEach.call(items,function(li){var t=d[+li.getAttribute("data-i")],ok=w.every(function(x){return t.indexOf(x)>=0});'
    'li.hidden=!ok;if(ok)n++});[].forEach.call(secs,function(s){s.hidden=!s.querySelector("li:not([hidden])")});'
    'c.textContent=w.length?n+" of "+items.length+" messages match.":""}q.oninput=draw;draw()})();')


def index_page(msgs, scheme):
    """Every message by year, newest first, with a search over sender, recipients, subject, files, labels and the opening text."""
    years, search = {}, []
    for n, m in enumerate(msgs):
        years.setdefault(m['year'], []).append((n, m))
        search.append(' '.join([m['from'], m['to'], m['cc'], m['subject'], ' '.join(a['name'] for a in m['atts']),
                                ' '.join(m['labels']), m['snippet']]).lower())
    order = sorted((y for y in years if y != 'undated'), reverse=True) + (['undated'] if 'undated' in years else [])
    sections = []
    for y in order:
        items = []
        for n, m in reversed(years[y]):
            files_text = '%d file%s' % (len(m['atts']), '' if len(m['atts']) == 1 else 's') if m['atts'] else ''
            items.append('<li data-i="%d"%s><a href="%s"><span class="when">%s</span><span>%s</span><span class="subject">%s</span>'
                         '<span class="files">%s</span></a></li>' % (
                             n, ' class="deleted"' if m['deleted'] else '', esc_html(url(m['page'])), esc_html(m['date']),
                             esc_html(m['fromName'] or m['from'] or '(no sender)'), esc_html(m['subject']), files_text))
        title = 'No date' if y == 'undated' else y
        sections.append('<section><h2>%s <small>(%d)</small></h2><ol>%s</ol></section>' % (title, len(years[y]), ''.join(items)))
    n = len(msgs)
    return ('<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            'initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; '
            'style-src \'unsafe-inline\'"><title>Mail archive</title><style>' + PAGE_STYLE + '</style></head><body><header>'
            '<h1>Mail archive</h1><p>' + '%d message%s, newest first. Attachments are saved once each, %s.' % (
                n, '' if n == 1 else 's', SCHEME_TEXT.get(scheme, scheme).lower()) + ' Everything here works without an internet '
            'connection.</p><input id="q" type="search" placeholder="Search sender, subject, files or text" '
            'aria-label="Search the archive"><p id="count" aria-live="polite"></p></header><main>' + ''.join(sections)
            + '</main><script type="application/json" id="data">' + export.script_json(search) + '</script><script>'
            + INDEX_SCRIPT + '</script></body></html>')


def entry_folders(entry):
    """The folders of a message in the manifest; for one archived before folders were kept, from its labels."""
    return entry.get('folders') or fo.folder_names_of(entry.get('labels') or [], '', '')


def readme(msgs, scheme, arrange='year', mailboxes=False, added=None):
    lines = [
        'Carbon copy mail archive, last added to on ' + (added or datetime.date.today().isoformat()),
        '',
        '%d message%s.' % (len(msgs), '' if len(msgs) == 1 else 's'),
        '',
        'index.html     Open this in any web browser to read and search every message. It needs no internet connection.',
        'Messages/      One .eml file per message, %s. Double-click one to open it in your mail program.' % ARRANGE_TEXT[arrange],
        'Attachments/   Every attached file, saved once. ' + SCHEME_TEXT.get(scheme, scheme) + '.',
        'pages/         One page per message, opened from index.html.',
        'index.csv      A spreadsheet with a row for every message and where it was saved.',
        'Mailboxes/     One mailbox file per folder. Import them into Thunderbird (ImportExportTools NG) or Apple Mail '
        '(File, Import Mailboxes) and your folders come back.' if mailboxes else None,
        MANIFEST + '  What is in here, so that running the archive again adds only new messages. Leave it in place.',
        export.CHECKSUMS + '  A fingerprint (SHA-256) of every file. To show nothing has changed since, run in this folder:',
        '                  shasum -a 256 -c checksums.sha256 (Mac), sha256sum -c checksums.sha256 (Linux),',
        '                  or on any computer: python -m carboncopy verify followed by this folder\u2019s name.',
        '',
        'Made on this computer with python -m carboncopy archive. Nothing was uploaded.',
    ]
    return '\r\n'.join(line for line in lines if line is not None) + '\r\n'
