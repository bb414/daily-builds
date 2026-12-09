"""REFI-QDA Project exchange (.qdpx) so the coding moves into NVivo,
ATLAS.ti or MAXQDA.

A .qdpx file is a zip holding project.qde (XML in the urn:QDA-XML:project:1.0
namespace) and one plain-text file per transcript under sources/. Each
transcript is written as speaker-labelled lines built from its turns, and
every coded excerpt becomes a PlainTextSelection whose start and end
positions (counting Unicode code points from zero, end exclusive) pick out
its sentences in that text. An excerpt that runs across two speakers' turns
becomes one selection per turn, so no selection takes in a speaker label.

Identifiers (GUIDs) are derived with uuid5 from the project name and each
item's id, so exporting the same project twice gives identical files.
"""

import io
import uuid
import xml.etree.ElementTree as ET
import zipfile

from . import model as M

NS = 'urn:QDA-XML:project:1.0'
HEX = {'yellow': '#F6EA4B', 'pink': '#FF82B8', 'blue': '#73CDFF', 'green': '#72E3A3', 'violet': '#BCA4FF',
       'lime': '#CFEE59', 'aqua': '#63E5DB', 'rose': '#FFA3A3'}


def guid_maker(p):
    base = uuid.uuid5(uuid.NAMESPACE_URL, 'in-their-words:' + p['name'])
    return lambda kind, key: str(uuid.uuid5(base, kind + ':' + str(key)))


def source_text(p, t, anon):
    """The transcript as plain text, and each sentence's (start, end) in it."""
    parts, spans, pos = [], {}, 0
    for i, turn in enumerate(t['turns']):
        if i:
            parts.append('\n\n')
            pos += 2
        prefix = M.speaker_name(p, t, turn['speaker'], anon) + ': '
        parts.append(prefix)
        pos += len(prefix)
        for j, k in enumerate(range(turn['s0'], turn['s0'] + turn['n'])):
            if j:
                parts.append(' ')
                pos += 1
            s = t['sentences'][k]['text']
            s = M.redact(p, s) if anon else s
            spans[k] = (pos, pos + len(s))
            parts.append(s)
            pos += len(s)
    return ''.join(parts) + '\n', spans


def selections(t, seg):
    """The pieces of one excerpt, one per speaker turn: [(turn, from, to)]."""
    out = []
    for k in range(seg['from'], seg['to'] + 1):
        if not 0 <= k < len(t['sentences']):
            continue
        turn = t['sentences'][k]['turn']
        if out and out[-1][0] == turn:
            out[-1][2] = k
        else:
            out.append([turn, k, k])
    return [tuple(x) for x in out]


def _el(parent, tag, **attrs):
    return ET.SubElement(parent, '{%s}%s' % (NS, tag), {k: str(v) for k, v in attrs.items()})


def build_qde(p, anon, user='Researcher', when='2026-01-01T00:00:00Z'):
    """(project.qde XML bytes, [(path, text)] source files)."""
    g = guid_maker(p)
    ET.register_namespace('', NS)
    user_guid = g('user', user)
    root = ET.Element('{%s}Project' % NS, {'name': p['name'], 'origin': 'In their words', 'creationDateTime': when,
                                           'creatingUserGUID': user_guid})
    _el(_el(root, 'Users'), 'User', guid=user_guid, name=user)
    codes_el = _el(_el(root, 'CodeBook'), 'Codes')
    code_guid = {}
    for th in p['codebook']['themes']:
        colour = HEX.get(th.get('colour'), '#F6EA4B')
        tel = _el(codes_el, 'Code', guid=g('theme', th['id']), name=th['name'], isCodable='true', color=colour)
        for c in p['codebook']['codes']:
            if c.get('theme') != th['id']:
                continue
            code_guid[c['id']] = g('code', c['id'])
            cel = _el(tel, 'Code', guid=code_guid[c['id']], name=c['name'], isCodable='true', color=colour)
            if c.get('definition'):
                _el(cel, 'Description').text = c['definition']
    sources_el = _el(root, 'Sources')
    files = []
    for t in p['transcripts']:
        sg = g('source', t['id'])
        text, spans = source_text(p, t, anon)
        files.append(('sources/' + sg + '.txt', text))
        src = _el(sources_el, 'TextSource', guid=sg, name=t['pid'] if anon else t['name'],
                  plainTextPath='internal://' + sg + '.txt', creatingUser=user_guid, creationDateTime=when)
        for si, seg in enumerate(s for s in p['segments'] if s['tid'] == t['id']):
            if seg['code'] not in code_guid:
                continue
            for pi, (turn, a, b) in enumerate(selections(t, seg)):
                start, end = spans[a][0], spans[b][1]
                key = '%s:%d:%d:%s:%d' % (t['id'], seg['from'], seg['to'], seg['code'], pi)
                sel = _el(src, 'PlainTextSelection', guid=g('selection', key), name=text[start:end][:60],
                          startPosition=start, endPosition=end, creatingUser=user_guid, creationDateTime=when)
                coding = _el(sel, 'Coding', guid=g('coding', key), creatingUser=user_guid, creationDateTime=when)
                _el(coding, 'CodeRef', targetGUID=code_guid[seg['code']])
    xml = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    return xml, files


def qdpx_bytes(p, anon=None, user='Researcher', when='2026-01-01T00:00:00Z'):
    """The .qdpx file. anon defaults to the project's own anonymise setting."""
    if anon is None:
        anon = bool(p['settings'].get('anonymise'))
    xml, files = build_qde(p, anon, user, when)
    stamp = tuple(int(x) for x in when[:10].split('-')) + tuple(int(x) for x in when[11:19].split(':'))
    if stamp[0] < 1980:
        stamp = (1980, 1, 1, 0, 0, 0)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, data in [('project.qde', xml)] + [(n, d.encode('utf-8')) for n, d in files]:
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()
