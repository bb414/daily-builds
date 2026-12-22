"""Outlook's own formats: compound files (.msg), TNEF (winmail.dat) and RTF."""

import math
import re

from . import core, headers as hd, mime
from . import html as html_mod
from .core import WS, rx, u16, u32, i32, u64

CFB_SIG = bytes([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1])
ENDCHAIN, FREESEC = 0xFFFFFFFE, 0xFFFFFFFF


class FormatError(Exception):
    def __init__(self, code, detail=''):
        super().__init__(code)
        self.code, self.detail = code, detail or ''


class Node:
    __slots__ = ('name', 'type', 'children', '_read', '_cache')

    def __init__(self, name, type_, read=None):
        self.name, self.type, self.children, self._read, self._cache = name, type_, {}, read, None

    @property
    def has_data(self):
        return self._read is not None

    def data(self):
        if self._cache is None:
            self._cache = self._read()
        return self._cache


def read_cfb(data):
    """A compound file's tree of storages and streams. Returns (root, damaged())."""
    if not core.starts_with(data, CFB_SIG):
        raise FormatError('not-cfb')
    if len(data) < 512:
        raise FormatError('damaged-msg', 'the file is shorter than its own header')
    shift = u16(data, 0x1E)
    if shift not in (9, 12):
        raise FormatError('damaged-msg', 'the sector size is not one Outlook uses')
    ss = 1 << shift
    per = ss // 4
    n_fat, dir_start, cutoff = u32(data, 0x2C), u32(data, 0x30), u32(data, 0x38) or 4096
    mini_fat_start, difat_start = u32(data, 0x3C), u32(data, 0x44)
    sector_count = (len(data) - ss) // ss + (1 if (len(data) - ss) % ss else 0)
    damaged = [False]

    def sector(s):
        off = (s + 1) * ss
        if s >= sector_count or off >= len(data):
            damaged[0] = True
            return None
        return data[off:off + ss]

    fat_sectors = []
    for k in range(109):
        if len(fat_sectors) >= n_fat:
            break
        v = u32(data, 0x4C + 4 * k)
        if v == FREESEC:
            break
        fat_sectors.append(v)
    ds, guard = difat_start, 0
    while ds not in (ENDCHAIN, FREESEC) and len(fat_sectors) < n_fat and guard < 100000:
        guard += 1
        d = sector(ds)
        if d is None:
            break
        for k in range(per - 1):
            if len(fat_sectors) >= n_fat:
                break
            fat_sectors.append(u32(d, 4 * k))
        ds = u32(d, ss - 4)
    fat = [FREESEC] * (len(fat_sectors) * per)
    for k, fs in enumerate(fat_sectors):
        d = sector(fs)
        if d is None:
            continue
        for j in range(min(per, len(d) // 4)):
            fat[k * per + j] = u32(d, 4 * j)

    def read_chain(start, size, table, fetch):
        parts, s, n, got = [], start, 0, 0
        limit = len(table) + 1
        while s not in (ENDCHAIN, FREESEC) and n < limit and got < size:
            n += 1
            d = fetch(s)
            if d is None:
                damaged[0] = True
                break
            parts.append(d)
            got += len(d)
            if s >= len(table):
                damaged[0] = True
                break
            s = table[s]
        whole = b''.join(parts)
        return whole if size == math.inf else whole[:size]

    directory = read_chain(dir_start, math.inf, fat, sector)
    if len(directory) < 128:
        raise FormatError('damaged-msg', 'its list of contents is missing, usually because the file was cut short')
    entries = []
    for o in range(0, len(directory) - 127, 128):
        name_len = u16(directory, o + 0x40)
        entries.append({
            'name': core.utf16le(directory[o:o + max(0, min(64, name_len) - 2)]), 'type': directory[o + 0x42],
            'left': u32(directory, o + 0x44), 'right': u32(directory, o + 0x48), 'child': u32(directory, o + 0x4C),
            'start': u32(directory, o + 0x74), 'size': u32(directory, o + 0x78)})
    if not entries or entries[0]['type'] != 5:
        raise FormatError('damaged-msg', 'its root entry is missing')
    root = entries[0]
    mini_stream = b'' if root['start'] == ENDCHAIN else read_chain(root['start'], root['size'], fat, sector)
    mf = b'' if mini_fat_start == ENDCHAIN else read_chain(mini_fat_start, math.inf, fat, sector)
    mini_fat = [u32(mf, 4 * k) for k in range(len(mf) // 4)]

    def mini_sector(s):
        off = s * 64
        if off >= len(mini_stream):
            damaged[0] = True
            return None
        return mini_stream[off:off + 64]

    def stream_data(e):
        if e['size'] == 0 or e['start'] == ENDCHAIN:
            return b''
        if e['size'] < cutoff:
            return read_chain(e['start'], e['size'], mini_fat, mini_sector)
        return read_chain(e['start'], e['size'], fat, sector)

    seen = {0}

    def build(idx):
        e = entries[idx]
        node = Node(e['name'], e['type'], (lambda: stream_data(e)) if e['type'] == 2 else None)
        if e['type'] not in (1, 5):
            return node
        # In-order walk of the red-black tree of children (left, self, right), without recursion.
        stack, cid = [], e['child']
        while True:
            while cid != FREESEC and cid < len(entries) and cid not in seen:
                seen.add(cid)
                stack.append(cid)
                cid = entries[cid]['left']
            if not stack:
                break
            cid = stack.pop()
            c = entries[cid]
            if c['type'] in (1, 2):
                node.children[c['name'].upper()] = build(cid)
            cid = c['right']
        return node

    return build(0), (lambda: damaged[0])


# --- MAPI properties -------------------------------------------------------

PT_SHORT, PT_LONG, PT_FLOAT, PT_DOUBLE, PT_CURRENCY, PT_APPTIME = 0x2, 0x3, 0x4, 0x5, 0x6, 0x7
PT_ERROR, PT_BOOLEAN, PT_OBJECT, PT_I8, PT_STRING8, PT_UNICODE = 0xA, 0xB, 0xD, 0x14, 0x1E, 0x1F
PT_SYSTIME, PT_CLSID, PT_BINARY = 0x40, 0x48, 0x102


class Prop:
    __slots__ = ('type', 'value', 'raw', 'storage')

    def __init__(self, type_, value=None, raw=None, storage=None):
        self.type, self.value, self.raw, self.storage = type_, value, raw, storage


def filetime_ms(lo, hi):
    v = float(hi) * 4294967296.0 + float(lo)
    if not v:
        return None
    return core.js_round(v / 10000 - 11644473600000)


_SUBSTG = re.compile(r'__SUBSTG1\.0_([0-9A-F]{4})([0-9A-F]{4})')


def msg_props(storage, kind):
    props = {}
    ps = storage.children.get('__PROPERTIES_VERSION1.0')
    header_len = 32 if kind == 'top' else 24 if kind == 'embedded' else 8
    if ps is not None and ps.has_data:
        d = ps.data()
        for o in range(header_len, len(d) - 15, 16):
            tag = u32(d, o)
            t, pid = tag & 0xFFFF, tag >> 16
            if t in (PT_LONG, PT_ERROR):
                props[pid] = Prop(t, i32(d, o + 8))
            elif t == PT_SHORT:
                props[pid] = Prop(t, u16(d, o + 8))
            elif t == PT_BOOLEAN:
                props[pid] = Prop(t, bool(u16(d, o + 8)))
            elif t == PT_SYSTIME:
                props[pid] = Prop(t, filetime_ms(u32(d, o + 8), u32(d, o + 12)))
            elif t == PT_I8:
                props[pid] = Prop(t, u64(d, o + 8))
    for key in core.js_keys(storage.children):
        m = _SUBSTG.fullmatch(key)
        if not m:
            continue
        pid, t = int(m.group(1), 16), int(m.group(2), 16)
        node = storage.children[key]
        if t == PT_OBJECT:
            props[pid] = Prop(t, storage=node if node.type == 1 else None, raw=node.data() if node.has_data else None)
            continue
        if not node.has_data:
            continue
        if pid in props and props[pid].type == PT_UNICODE and t == PT_STRING8:
            continue
        props[pid] = Prop(t, raw=node.data())
    return props


def prop_string(props, pid, cp):
    p = props.get(pid)
    if p is None or p.raw is None:
        return ''
    if p.type == PT_UNICODE:
        return core.utf16le(p.raw)
    if p.type == PT_STRING8:
        return core.decode_codepage(p.raw, cp)
    return ''


def prop_value(props, pid):
    p = props.get(pid)
    return p.value if p is not None else None


def prop_bytes(props, pid):
    p = props.get(pid)
    return p.raw if p is not None and p.raw is not None else None


def is_exchange_dn(a):
    return bool(re.match('/o=', a or '', re.I))


def _num(v, n):
    """JS strict equality between a property value and a number."""
    return not isinstance(v, bool) and v == n


_CID_STRIP = re.compile('[<>' + WS + ']')


def message_from_msg_storage(storage, kind, ctx=None):
    from . import export
    ctx = ctx or {'depth': 0}
    props = msg_props(storage, kind)
    cp = prop_value(props, 0x3FFD) or prop_value(props, 0x3FDE) or ctx.get('codepage') or 1252
    S = lambda pid: prop_string(props, pid, cp)  # noqa: E731
    msg = mime.Message('msg')
    cls = S(0x001A) or 'IPM.Note'
    msg.message_class = cls
    transport = S(0x007D)
    if transport and re.search('\n?[A-Za-z-]+:', transport):
        mime.fill_from_headers(msg, hd.parse_header_text(transport), {})
        msg.notes = [n for n in msg.notes if n.code != 'no-date']
    if not msg.subject:
        msg.subject = core.squash(S(0x0037))
    if not msg.from_:
        name = S(0x0C1A) or S(0x0042)
        address = S(0x5D01) or S(0x5D02)
        if not address and (S(0x0C1E) or 'SMTP').upper() == 'SMTP':
            address = S(0x0C1F)
        if not address and (S(0x0064) or '').upper() == 'SMTP':
            address = S(0x0065)
        if is_exchange_dn(address):
            address = ''
        if name or address:
            msg.from_ = hd.Address('' if name == address else name, address)
    recips = []
    for key in core.js_sorted(storage.children):
        if not key.startswith('__RECIP_VERSION1.0_#'):
            continue
        rp = msg_props(storage.children[key], 'recip')
        R = lambda pid: prop_string(rp, pid, cp)  # noqa: E731
        address = R(0x39FE) or R(0x3003)
        if is_exchange_dn(address):
            address = R(0x39FE)
        name = R(0x3001)
        recips.append((prop_value(rp, 0x0C15) or 1, hd.Address('' if name == address else name, address)))
    if not msg.to and not msg.cc:
        msg.to = [a for t, a in recips if _num(t, 1)]
        msg.cc = [a for t, a in recips if _num(t, 2)]
        if not recips:
            split = lambda s: [hd.Address(core.trim(n), '') for n in s.split(';') if core.trim(n)]  # noqa: E731
            msg.to, msg.cc = split(S(0x0E04)), split(S(0x0E03))
    if not msg.bcc:
        msg.bcc = [a for t, a in recips if _num(t, 3)]
    if msg.date_ms is None:
        t = prop_value(props, 0x0039) or prop_value(props, 0x0E06) or prop_value(props, 0x3007)
        if t:
            msg.date_ms, msg.date_offset = t, 0
            msg.notes = [n for n in msg.notes if n.code != 'no-date']
        else:
            mime.add_note(msg, 'no-date')
    if not msg.message_id and S(0x1035):
        msg.message_id = mime.clean_id(S(0x1035))
    # Bodies
    text, html = S(0x1000), ''
    hp = props.get(0x1013)
    if hp is not None and hp.raw is not None:
        html = core.utf16le(hp.raw) if hp.type == PT_UNICODE else core.decode_codepage(hp.raw, prop_value(props, 0x3FDE) or cp)
    rtf_raw = prop_bytes(props, 0x1009)
    if rtf_raw is not None and (not html or not text):
        try:
            conv = rtf_convert(decompress_rtf(rtf_raw))
            if conv['mode'] == 'html' and not html:
                html = conv['html']
                mime.add_note(msg, 'html-from-rtf')
            elif not text and not html:
                text = conv['text']
                mime.add_note(msg, 'rtf-body')
        except Exception:  # as in the model, any failure leaves the plain text standing
            pass
    msg.text = mime.tidy_text(re.sub(r'\r\n?', '\n', text or ''))
    msg.html = html
    if not msg.text and html:
        msg.text = html_mod.html_to_text(html)
        msg.body_from = 'html'
    # Attachments
    n = 0
    for key in core.js_sorted(storage.children):
        if not key.startswith('__ATTACH_VERSION1.0_#'):
            continue
        n += 1
        ap = msg_props(storage.children[key], 'attach')
        A = lambda pid: prop_string(ap, pid, cp)  # noqa: E731
        method = prop_value(ap, 0x3705) or 1
        name = A(0x3707) or A(0x3704) or A(0x3001)
        cid = _CID_STRIP.sub('', A(0x3712))
        hidden = bool(prop_value(ap, 0x7FFE))
        if _num(method, 5):
            obj = ap.get(0x3701)
            if obj is not None and obj.storage is not None:
                if ctx['depth'] >= mime.MAX_DEPTH:
                    mime.add_note(msg, 'nested-limit')
                    continue
                nested = message_from_msg_storage(obj.storage, 'embedded', {'codepage': cp, 'depth': ctx['depth'] + 1})
                nm = re.sub(r'\.msg\Z', '', name or nested.subject or 'Attached message', flags=re.I)
                mime_name = nm if re.search(r'\.eml\Z', nm, re.I) else nm + '.eml'
                msg.attachments.append(mime.make_attachment(mime_name, 'message/rfc822', export.export_eml(nested), nested=nested))
            continue
        if _num(method, 6):
            mime.add_note(msg, 'ole-object')
            continue
        if any(_num(method, x) for x in (2, 3, 4, 7)):
            mime.add_note(msg, 'by-reference', A(0x370D) or A(0x3708))
            continue
        data = prop_bytes(ap, 0x3701)
        if not name:
            name = cid.split('@')[0] if cid else 'attachment-%d' % n
        type_ = (A(0x370E) or mime.type_for_name(name)).lower()
        msg.attachments.append(mime.make_attachment(name, type_, data if data is not None else b'', cid=cid,
                                                    inline=bool(cid) and (hidden or ('cid:' + cid) in html)))
    # Message classes that are not plain notes
    if rx(r'IPM\.Schedule\.Meeting|IPM\.Appointment', re.I).match(cls):
        msg.kind = 'meeting'
        mime.add_note(msg, 'meeting')
    elif rx(r'IPM\.(Contact|Task|StickyNote|Activity|DistList)', re.I).match(cls):
        msg.kind = 'item'
        mime.add_note(msg, 'not-a-message')
    if re.search('rpmsg', cls, re.I | re.A) or any(re.search(r'\.rpmsg\Z', a.name, re.I | re.A) for a in msg.attachments):
        mime.add_note(msg, 'rights-protected')
    if rx(r'IPM\.Note\.SMIME', re.I).match(cls):
        p7 = next((a for a in msg.attachments if re.search(r'smime\.p7m\Z', a.name, re.I | re.A)
                   or re.search('multipart/signed', a.type, re.I | re.A)), None)
        if re.search('MultipartSigned', cls, re.I | re.A) and p7:
            inner = mime.message_from_mime(p7.data, {'format': 'msg'})
            msg.text, msg.html, msg.attachments = inner.text, inner.html, inner.attachments
            msg.flags['signed'] = True
            mime.add_note(msg, 'signed')
        else:
            msg.flags['encrypted'] = True
            mime.add_note(msg, 'encrypted')
    return msg


def read_msg(data):
    root, damaged = read_cfb(data)
    if '__PROPERTIES_VERSION1.0' not in root.children:
        raise FormatError('not-msg')
    msg = message_from_msg_storage(root, 'top', {'depth': 0})
    if damaged():
        mime.add_note(msg, 'cut-short')
    return msg


# --- TNEF -----------------------------------------------------------------

_FIXED = {0x2: 4, 0x3: 4, 0x4: 4, 0xA: 4, 0xB: 4, 0x5: 8, 0x6: 8, 0x7: 8, 0x14: 8, 0x40: 8, 0x48: 16}


def mapi_props_from_bytes(d, cp):
    props = {}
    if len(d) < 4:
        return props
    count, p, k = u32(d, 0), 4, 0
    while k < count and p + 4 <= len(d):
        k += 1
        t, pid = u16(d, p), u16(d, p + 2)
        p += 4
        if pid >= 0x8000:
            p += 16
            kind = u32(d, p)
            p += 4
            if kind == 0:
                p += 4
            else:
                nl = u32(d, p)
                p += 4 + nl + (4 - nl % 4) % 4
        multi, base = (t & 0x1000) != 0, t & 0x0FFF
        if base in _FIXED:
            cnt = u32(d, p) if multi else 1
            if multi:
                p += 4
            first = p
            p += _FIXED[base] * cnt
            if base == PT_LONG:
                props[pid] = Prop(base, i32(d, first))
            elif base in (PT_BOOLEAN, PT_SHORT):
                props[pid] = Prop(base, bool(u16(d, first)) if base == PT_BOOLEAN else u16(d, first))
            elif base == PT_SYSTIME:
                props[pid] = Prop(base, filetime_ms(u32(d, first), u32(d, first + 4)))
            continue
        if base in (PT_STRING8, PT_UNICODE, PT_BINARY, PT_OBJECT):
            cnt = u32(d, p)
            p += 4
            j = 0
            while j < cnt and p + 4 <= len(d):
                ln = u32(d, p)
                p += 4
                raw = d[p:p + ln]
                p += ln + (4 - ln % 4) % 4
                if j == 0:
                    props[pid] = Prop(base, raw=raw)
                j += 1
            continue
        break  # a type we cannot size: stop rather than misread the rest
    return props


def tnef_string(data, cp):
    return core.decode_codepage(bytes(data).rstrip(b'\0'), cp)


def read_tnef(data, depth=0):
    """winmail.dat: returns a dict with attachments, text, html, subject, from, dateMs, notes, error."""
    data = bytes(data)
    out = {'attachments': [], 'text': '', 'html': '', 'subject': '', 'from': None, 'dateMs': None, 'notes': [],
           'error': None, 'messageClass': '', 'messageId': '', 'cutShort': False}
    if len(data) < 6 or u32(data, 0) != 0x223E9F78:
        out['error'] = 'not-tnef'
        return out
    p, cp, cur, raw_props, atts = 6, 1252, None, [], []
    while p + 9 <= len(data):
        level, aid, ln = data[p], u32(data, p + 1), u32(data, p + 5)
        chunk = data[p + 9:p + 9 + ln]
        if p + 9 + ln > len(data):
            out['cutShort'] = True
        p += 9 + ln + 2
        if aid == 0x00069007 and len(chunk) >= 4:
            cp = u32(chunk, 0) or 1252
        elif aid == 0x00078008:
            out['messageClass'] = tnef_string(chunk, cp)
        elif aid == 0x00018004:
            out['subject'] = tnef_string(chunk, cp)
        elif aid == 0x00038005 and len(chunk) >= 12:
            out['dateMs'] = core.date_utc(u16(chunk, 0), u16(chunk, 2) - 1, u16(chunk, 4), u16(chunk, 6), u16(chunk, 8), u16(chunk, 10))
        elif aid == 0x0002800C:
            out['text'] = tnef_string(chunk, cp)
        elif aid == 0x00069003:
            raw_props.append(chunk)
        elif aid == 0x00069002 and level == 2:
            cur = {'title': '', 'data': None, 'props': {}}
            atts.append(cur)
        elif aid == 0x00018010 and cur:
            cur['title'] = tnef_string(chunk, cp)
        elif aid == 0x0006800F and cur:
            cur['data'] = chunk
        elif aid == 0x00069005 and cur:
            cur['props'] = mapi_props_from_bytes(chunk, cp)
    props = {}
    for r in raw_props:
        props.update(mapi_props_from_bytes(r, cp))
    S = lambda pid: prop_string(props, pid, cp)  # noqa: E731
    if S(0x0037):
        out['subject'] = S(0x0037)
    fname, faddr = S(0x0C1A) or S(0x0042), S(0x5D01) or S(0x0C1F) or S(0x0065)
    if fname or faddr:
        out['from'] = hd.Address(fname, '' if is_exchange_dn(faddr) else faddr)
    if prop_value(props, 0x0039):
        out['dateMs'] = prop_value(props, 0x0039)
    out['messageId'] = mime.clean_id(S(0x1035)) if S(0x1035) else ''
    if S(0x1000):
        out['text'] = S(0x1000)
    hp = props.get(0x1013)
    if hp is not None and hp.raw is not None:
        out['html'] = core.utf16le(hp.raw) if hp.type == PT_UNICODE else core.decode_codepage(hp.raw, prop_value(props, 0x3FDE) or cp)
    rtf_raw = prop_bytes(props, 0x1009)
    if rtf_raw is not None and not out['html']:
        try:
            conv = rtf_convert(decompress_rtf(rtf_raw))
            if conv['mode'] == 'html':
                out['html'] = conv['html']
                out['notes'].append(core.Note('html-from-rtf'))
            elif conv['text']:
                out['text'] = conv['text']
                out['notes'].append(core.Note('rtf-body'))
        except Exception:  # keep the attBody text
            pass
    out['text'] = core.trim(re.sub(r'\r\n?', '\n', out['text']))
    if not out['text'] and out['html']:
        out['text'] = html_mod.html_to_text(out['html'])
    out['attachments'] = [_tnef_attachment(a, i, cp, depth) for i, a in enumerate(atts)]
    return out


def _tnef_attachment(a, i, cp, depth):
    from . import export
    A = lambda pid: prop_string(a['props'], pid, cp)  # noqa: E731
    name = A(0x3707) or a['title'] or A(0x3704) or 'attachment-%d' % (i + 1)
    obj = a['props'].get(0x3701)
    if obj is not None and obj.type == PT_OBJECT and obj.raw is not None and len(obj.raw) > 16 and depth < mime.MAX_DEPTH:
        nested = tnef_to_message(read_tnef(obj.raw[16:], depth + 1))
        return mime.make_attachment((name or nested.subject or 'Attached message') + '.eml', 'message/rfc822',
                                    export.export_eml(nested), nested=nested)
    data = a['data'] if a['data'] is not None else prop_bytes(a['props'], 0x3701)
    type_ = (A(0x370E) or mime.type_for_name(name)).lower()
    return mime.make_attachment(name, type_, data if data is not None else b'', cid=_CID_STRIP.sub('', A(0x3712)))


def tnef_to_message(t):
    msg = mime.Message('tnef')
    msg.subject, msg.from_, msg.date_ms = t['subject'], t['from'], t['dateMs']
    if t['dateMs'] is None:
        mime.add_note(msg, 'no-date')
    msg.message_id = t['messageId']
    msg.text, msg.html = t['text'], t['html']
    if not t['text'] and t['html']:
        msg.body_from = 'html'
    msg.attachments = t['attachments']
    for n in t['notes']:
        mime.add_note(msg, n.code)
    if t.get('cutShort'):
        msg.flags['cutShort'] = True
        mime.add_note(msg, 'cut-short')
    msg.message_class = t['messageClass']
    return msg


# --- Compressed RTF (MS-OXRTFCP) and RTF to text or HTML --------------------

RTF_PREBUF = (b'{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman \\fswiss \\fmodern \\fscript \\fdecor '
              b'MS Sans SerifSymbolArialTimes New RomanCourier{\\colortbl\\red0\\green0\\blue0\r\n\\par '
              b'\\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx')


def decompress_rtf(data):
    data = bytes(data)
    if len(data) < 16:
        raise FormatError('rtf-short')
    comp_size, raw_size, kind = u32(data, 0), u32(data, 4), u32(data, 8)
    if kind == 0x414C454D:
        return data[16:16 + raw_size]
    if kind != 0x75465A4C:
        raise FormatError('rtf-unknown')
    dic = bytearray(4096)
    dic[:len(RTF_PREBUF)] = RTF_PREBUF
    wp = len(RTF_PREBUF)
    out = bytearray()
    end = min(len(data), comp_size + 4)
    i = 16
    while i < end:
        ctrl = data[i]
        i += 1
        bit = 0
        while bit < 8 and i < end:
            if ctrl & (1 << bit):
                if i + 1 >= end:
                    return bytes(out[:min(len(out), raw_size or len(out))])
                v = data[i] << 8 | data[i + 1]
                i += 2
                off, ln = v >> 4, (v & 15) + 2
                if off == wp:
                    return bytes(out[:min(len(out), raw_size or len(out))])
                for k in range(ln):
                    b = dic[(off + k) & 4095]
                    out.append(b)
                    dic[wp] = b
                    wp = (wp + 1) & 4095
            else:
                b = data[i]
                i += 1
                out.append(b)
                dic[wp] = b
                wp = (wp + 1) & 4095
            bit += 1
    return bytes(out[:min(len(out), raw_size or len(out))])


RTF_SKIP = {'fonttbl', 'colortbl', 'stylesheet', 'info', 'pict', 'object', 'header', 'footer', 'headerl', 'headerr',
            'headerf', 'footerl', 'footerr', 'footerf', 'listtable', 'listoverridetable', 'rsidtbl', 'generator', 'xmlnstbl',
            'themedata', 'colorschememapping', 'latentstyles', 'datastore', 'revtbl', 'filetbl', 'fldinst', 'mmathPr',
            'pgdsctbl', 'operator', 'author', 'title', 'company', 'nonshppict', 'shppict', 'blipuid', 'userprops', 'docvar',
            'wgrffmtfilter', 'mhtmltag'}
RTF_CHARS = {'emdash': '\u2014', 'endash': '\u2013', 'lquote': '\u2018', 'rquote': '\u2019', 'ldblquote': '\u201c',
             'rdblquote': '\u201d', 'bullet': '\u2022', 'emspace': ' ', 'enspace': ' '}
_PLAIN_RUN = re.compile(r'[^\\{}\r\n]+')
_LETTERS = re.compile('[a-zA-Z]+')


def rtf_convert(data):
    """Turn RTF into text, or unwrap the HTML Outlook keeps inside RTF (MS-OXRTFEX)."""
    s = core.latin1(data)
    head = s[:4000]
    mode = 'html' if re.search(r'\\fromhtml1?', head) else 'text' if re.search(r'\\fromtext', head) else 'rtf'
    cpm = re.search(r'\\ansicpg([0-9]+)', head)
    cp = int(cpm.group(1)) if cpm else 1252
    st = {'skip': False, 'tag': False, 'htmlrtf': False, 'uc': 1, 'star': False}
    stack, out, pending = [], [], bytearray()
    uc_skip = 0

    def visible():
        if st['skip']:
            return False
        return (st['tag'] or not st['htmlrtf']) if mode == 'html' else (not st['htmlrtf']) if mode == 'text' else True

    def flush():
        if not pending:
            return
        text = core.decode_codepage(bytes(pending), cp)
        pending.clear()
        out.append(html_mod.esc_html(text) if mode == 'html' and not st['tag'] else text)

    def emit(text):
        if visible():
            flush()
            out.append(html_mod.esc_html(text) if mode == 'html' and not st['tag'] else text)

    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == '{':
            flush()
            stack.append(st)
            st = dict(st, star=False)
            i += 1
            continue
        if c == '}':
            flush()
            st = stack.pop() if stack else st
            uc_skip = 0
            i += 1
            continue
        if c in '\r\n':
            i += 1
            continue
        if c != '\\':
            run = _PLAIN_RUN.match(s, i).group()
            i += len(run)
            if uc_skip > 0:
                k = min(uc_skip, len(run))
                uc_skip -= k
                run = run[k:]
            if run and visible():
                pending += run.encode('latin-1')
            continue
        nx = s[i + 1:i + 2]
        if not nx:
            break
        if nx == "'":
            b = core.js_parse_int(s[i + 2:i + 4], 16)
            i += 4
            if uc_skip > 0:
                uc_skip -= 1
                continue
            if b == b and visible():
                pending.append(b & 0xFF)
            continue
        if nx == '*':
            st['star'] = True
            i += 2
            continue
        if nx in '\\{}':
            if uc_skip > 0:
                uc_skip -= 1
            else:
                emit(nx)
            i += 2
            continue
        if nx in '~_-\r\n' or not nx.isascii() or not nx.isalpha():
            if nx == '~':
                emit('\u00a0')
            elif nx == '_':
                emit('-')
            elif nx in '\r\n':
                emit('\n')
            i += 2
            continue
        word = _LETTERS.match(s, i + 1).group()
        j = i + 1 + len(word)
        k = j
        if s[k:k + 1] == '-' or s[k:k + 1].isdigit() and s[k:k + 1].isascii():
            k += 1
            while k < n and '0' <= s[k] <= '9':
                k += 1
        param = core.js_parse_int(s[j:k]) if k > j else None
        if s[k:k + 1] == ' ':
            k += 1
        i = k
        if st['star']:
            st['star'] = False
            if word == 'htmltag' and mode == 'html':
                flush()
                st['tag'] = True
                continue
            flush()
            st['skip'] = True
            continue
        if word in RTF_SKIP:
            flush()
            st['skip'] = True
            continue
        if word in ('par', 'line', 'row'):
            emit('\n')
        elif word in ('tab', 'cell'):
            emit('\t')
        elif word == 'u':
            code = 0 if param is None else param + 65536 if param < 0 else param
            emit(chr(core.to_uint16(code)))
            uc_skip = st['uc']
        elif word == 'uc':
            st['uc'] = 1 if param is None else param
        elif word == 'htmlrtf':
            flush()
            st['htmlrtf'] = param != 0
        elif word == 'bin':
            i += max(0, param if param is not None and param == param else 0)
        elif word in RTF_CHARS:
            emit(RTF_CHARS[word])
    flush()
    result = core.fix_surrogates(''.join(out))
    if mode == 'html':
        return {'mode': mode, 'html': result, 'text': ''}
    return {'mode': mode, 'html': '', 'text': mime.tidy_text(re.sub(r'\r\n?', '\n', result))}
