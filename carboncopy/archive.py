"""The archive folder: messages by year, attachments saved once, a CSV index and
a static website of the mail, with a manifest so later runs add only new messages."""

import datetime
import json
import os
import tempfile
from urllib.parse import quote

from . import core, export, files, headers as hd
from .html import esc_html, frame_doc

MANIFEST = 'carboncopy-archive.json'
SCHEME_TEXT = {
    'by-sender': 'In a folder for each sender',
    'by-month': 'In a folder for each month',
    'by-message': 'In a folder for each message',
    'flat': 'All in one folder, dated',
}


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


def url(path):
    return '/'.join(quote(part) for part in path.split('/'))


def year_of(m):
    lp = files.display_date(m)
    return lp['date'][:4] if lp else 'undated'


class Archive:
    def __init__(self, folder, scheme='by-sender'):
        self.folder = folder
        self.path = os.path.join(folder, MANIFEST)
        self.data = {'app': 'carbon-copy', 'kind': 'archive', 'version': 1, 'scheme': scheme, 'messages': [], 'attachments': {}}
        self.scheme_changed = False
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
        elif os.path.isdir(folder) and any(not n.startswith('.') for n in os.listdir(folder)):
            raise ArchiveError('%s already has files in it but is not a Carbon copy archive. Choose an empty folder '
                               'or one made by this command.' % folder)

    @property
    def scheme(self):
        return self.data['scheme']

    def known(self):
        return [(m['key'], m['fp'], m['hasId'], m['group']) for m in self.data['messages']]

    def add(self, library, chosen):
        """Write the chosen messages (Lights, distinct and not yet archived). Returns (messages added, files saved)."""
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
            saved = export.unique_path('Messages/' + year + '/' + export.eml_file_name(light), used_msgs)
            page = 'pages/' + saved[len('Messages/'):-len('.eml')] + '.html'
            write_atomic(os.path.join(self.folder, *saved.split('/')), export.export_eml(full))
            data_by_sha = {files.attachment_sha(a): a.data for a in files.visible_attachments(full)}
            atts = []
            for p in by_msg.get(id(light), []):
                path = 'Attachments/' + p['path']
                if not p['dupOf']:
                    target = os.path.join(self.folder, *path.split('/'))
                    if not same_file(target, data_by_sha[p['sha']]):
                        write_atomic(target, data_by_sha[p['sha']])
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
                'labels': light.labels, 'snippet': light.snippet, 'deleted': light.deleted, 'atts': atts,
                'notes': [n.code for n in light.notes if n.code not in ('tnef-opened', 'rtf-body', 'html-from-rtf')],
            }
            write_atomic(os.path.join(self.folder, *page.split('/')), core.utf8_bytes(message_page(full, entry)))
            msgs.append(entry)
        return len(chosen), saved_files

    def save(self):
        msgs = sorted(self.data['messages'], key=lambda m: float('inf') if m['dateMs'] is None else m['dateMs'])
        self.data['messages'] = msgs
        write_atomic(os.path.join(self.folder, 'index.csv'), core.utf8_bytes(export.csv_text(m['row'] for m in msgs)))
        write_atomic(os.path.join(self.folder, 'index.html'), core.utf8_bytes(index_page(msgs, self.scheme)))
        write_atomic(os.path.join(self.folder, 'Read me.txt'), core.utf8_bytes(readme(msgs, self.scheme)))
        text = json.dumps(self.data, ensure_ascii=False, indent=1)
        write_atomic(self.path, core._SURR.sub(lambda m: '\\u%04x' % ord(m.group()), text).encode('utf-8'))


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


def readme(msgs, scheme):
    today = datetime.date.today().isoformat()
    lines = [
        'Carbon copy mail archive, last added to on ' + today,
        '',
        '%d message%s.' % (len(msgs), '' if len(msgs) == 1 else 's'),
        '',
        'index.html     Open this in any web browser to read and search every message. It needs no internet connection.',
        'Messages/      One .eml file per message, in a folder for each year. Double-click one to open it in your mail program.',
        'Attachments/   Every attached file, saved once. ' + SCHEME_TEXT.get(scheme, scheme) + '.',
        'pages/         One page per message, opened from index.html.',
        'index.csv      A spreadsheet with a row for every message and where it was saved.',
        MANIFEST + '  What is in here, so that running the archive again adds only new messages. Leave it in place.',
        '',
        'Made on this computer with python -m carboncopy archive. Nothing was uploaded.',
    ]
    return '\r\n'.join(lines) + '\r\n'
