"""Showing email HTML safely, and turning HTML into text and back."""

import re

from . import core
from .core import WS, rx, trim

DROP_WITH_CONTENT = {'script', 'iframe', 'object', 'embed', 'applet', 'frame', 'frameset', 'noscript', 'template',
                     'title', 'xml', 'svg', 'math', 'video', 'audio'}
DROP_TAG = {'html', 'head', 'meta', 'link', 'base', 'form', 'input', 'button', 'select', 'option', 'textarea', 'o:p',
            'param', 'source', 'track', 'portal'}
URL_ATTRS = {'href', 'src', 'background', 'poster', 'cite', 'action', 'xlink:href', 'longdesc', 'lowsrc', 'dynsrc',
             'data', 'srcset', 'formaction'}
TRACKER_URL = rx(r'/(open|opened|track|tracking|pixel|beacon|o\.gif|wf/open|e/o)\b|[?&](open|track)=', re.I)


def esc_html(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _char_code(n):
    return chr(core.to_uint16(n))


def decode_for_check(v):
    v = rx(r'&#x([0-9a-f]+);?', re.I).sub(lambda m: _char_code(core.js_parse_int(m.group(1), 16)), v)
    v = re.sub(r'&#([0-9]+);?', lambda m: _char_code(core.js_parse_int(m.group(1))), v)
    v = rx('&colon;', re.I).sub(':', v)
    v = rx('&tab;|&newline;', re.I).sub('', v)
    return re.sub('[' + WS + r'\x00-\x1f]', '', core.fix_surrogates(v)).lower()


_CSS_URL = rx(r'''url\(\s*(['"]?)([^'")]*)\1\s*\)|(['"])\s*((?:https?:)?//[^'"]*)\3'''.replace(r'\s', '[' + WS + ']'), re.I)
_CSS_HEX = re.compile(r'\\([0-9a-fA-F]{1,6})[ \t\r\n\f]?')
_CSS_CHAR = re.compile(r'\\([^\r\n\f0-9a-fA-F])')


def unescape_css(css):
    """CSS escapes (u\\72l, \\68ttp) are undone first, so nothing can be hidden from the checks."""
    def hexchar(m):
        cp = int(m.group(1), 16)
        return chr(cp) if 0 < cp < 0x110000 and not 0xD800 <= cp <= 0xDFFF else '\ufffd'
    return _CSS_CHAR.sub(r'\1', _CSS_HEX.sub(hexchar, css))


def _cid_uri(opts, key):
    return (opts.get('cid') or {}).get(key)


def sanitise_css(css, opts, stats):
    css = rx(r'@import[^;]*;?', re.I).sub('', unescape_css(css))
    css = rx('expression[' + WS + r']*\(', re.I).sub('x(', css)
    css = rx('behavior[' + WS + ']*:', re.I).sub('x:', css)
    css = rx('-moz-binding', re.I).sub('x', css)

    def url(m):
        if m.group(4) is not None:
            stats['remote'] += 1
            return m.group(0) if opts.get('allowRemote') else '""'
        u = trim(m.group(2))
        low = u.lower()
        if low.startswith('data:image/'):
            return m.group(0)
        if low.startswith('cid:'):
            uri = _cid_uri(opts, re.sub('[<>]', '', u[4:]).lower())
            return 'url("' + uri + '")' if uri else 'none'
        if re.match(r'(https?:)?//', low):
            stats['remote'] += 1
            return m.group(0) if opts.get('allowRemote') else 'none'
        return 'none'
    return _CSS_URL.sub(url, css)


_ATTR = re.compile(r'''([^WS"'>/=]+)(?:[WS]*=[WS]*(?:"([^"]*)"|'([^']*)'|([^WS>]+)))?'''.replace('WS', WS))


def parse_attrs(s):
    out = []
    for m in _ATTR.finditer(s):
        v = m.group(2) if m.group(2) is not None else m.group(3) if m.group(3) is not None else m.group(4)
        out.append((m.group(1).lower(), v if v is not None else ''))
    return out


def attr_quote(v):
    return '"' + v.replace('"', '&quot;') + '"'


_TAG = rx(r'<(/?)([a-zA-Z][a-zA-Z0-9:-]*)')
_STYLE_END = rx('</style[' + WS + ']*>', re.I)
_TINY = re.compile(r'[0-3](px)?')


def sanitise_html(html, opts=None):
    """opts: {'cid': {lower-cased content id: data URI}, 'allowRemote': bool}. Returns (html, stats)."""
    opts = opts or {}
    stats = {'remote': 0, 'tracking': 0, 'removed': 0}
    out = []
    n = len(html)
    i = 0
    while i < n:
        lt = html.find('<', i)
        if lt < 0:
            out.append(html[i:])
            break
        out.append(html[i:lt])
        if html.startswith('<!--', lt):
            e = html.find('-->', lt + 4)
            i = n if e < 0 else e + 3
            continue
        if html[lt + 1:lt + 2] in ('!', '?'):
            gt = html.find('>', lt)
            i = n if gt < 0 else gt + 1
            continue
        m = _TAG.match(core.js_slice(html[lt:lt + 160], 0, 80))
        if not m:
            out.append('&lt;')
            i = lt + 1
            continue
        j, q = lt + len(m.group(0)), None
        while j < n:
            ch = html[j]
            if q:
                if ch == q:
                    q = None
            elif ch in '"\'':
                q = ch
            elif ch == '>':
                break
            j += 1
        inside = html[lt + len(m.group(0)):j]
        i = j + 1
        name = m.group(2).lower()
        closing = m.group(1) == '/'
        if name in DROP_WITH_CONTENT:
            if not closing:
                found = rx('</' + re.escape(name) + '[' + WS + ']*>', re.I).search(html, i)
                i = found.end() if found else n
                stats['removed'] += 1
            continue
        if name == 'style':
            if closing:
                continue
            found = _STYLE_END.search(html, i)
            css = html[i:found.start() if found else n]
            i = found.end() if found else n
            out.append('<style>' + sanitise_css(css, opts, stats).replace('</', '<\\/') + '</style>')
            continue
        if name in DROP_TAG:
            continue
        out_name = 'div' if name == 'body' else name
        if closing:
            out.append('</' + out_name + '>')
            continue
        kept, remote, w, h = [], None, '', ''
        for a_name, a_value in parse_attrs(inside):
            if a_name.startswith('on') or a_name in ('srcdoc', 'http-equiv', 'formaction'):
                stats['removed'] += 1
                continue
            if a_name == 'width':
                w = a_value
            if a_name == 'height':
                h = a_value
            if a_name == 'style':
                kept.append(('style', sanitise_css(decode_entities(a_value), opts, stats).replace('&', '&amp;')))
                continue
            if a_name in URL_ATTRS:
                low = decode_for_check(a_value)
                if re.match(r'(javascript|vbscript|livescript):', low):
                    stats['removed'] += 1
                    continue
                if a_name == 'href':
                    if re.match(r'(https?:|mailto:|tel:|#)', low):
                        kept.append(('href', a_value))
                    continue
                if a_name in ('src', 'background', 'poster'):
                    if low.startswith('cid:'):
                        uri = _cid_uri(opts, re.sub('[<>]', '', trim(a_value)[4:]).lower())
                        if uri:
                            kept.append((a_name, uri))
                        continue
                    if low.startswith('data:image/'):
                        kept.append((a_name, a_value))
                        continue
                    if re.match(r'(https?:)?//', low):
                        remote = (a_name, a_value)
                        continue
                continue
            kept.append((a_name, a_value))
        if remote:
            stats['remote'] += 1
            tiny = bool((_TINY.fullmatch(trim(w)) and _TINY.fullmatch(trim(h))) or TRACKER_URL.search(remote[1]))
            if tiny and out_name == 'img':
                stats['tracking'] += 1
            if opts.get('allowRemote') and not tiny:
                kept.append(remote)
            elif out_name == 'img':
                kept.append(('data-cc-remote', 'tracker' if tiny else 'picture'))
        if out_name == 'a':
            # The model appends these after the message's own target and rel, and a browser keeps the first of two.
            kept = [kv for kv in kept if kv[0] not in ('target', 'rel')] + [('target', '_blank'), ('rel', 'noopener noreferrer')]
        if name == 'body':
            kept.append(('class', 'cc-mailbody'))
        self_close = re.search('/[' + WS + r']*\Z', inside)
        out.append('<' + out_name + ''.join(' ' + k + '=' + attr_quote(v) for k, v in kept) + (' /' if self_close else '') + '>')
    return ''.join(out), stats


ENTITIES = {
    'nbsp': ' ', 'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'pound': '\u00a3', 'euro': '\u20ac',
    'copy': '\u00a9', 'reg': '\u00ae', 'trade': '\u2122', 'hellip': '\u2026', 'ndash': '\u2013', 'mdash': '\u2014',
    'lsquo': '\u2018', 'rsquo': '\u2019', 'ldquo': '\u201c', 'rdquo': '\u201d', 'bull': '\u2022', 'middot': '\u00b7',
    'times': '\u00d7', 'deg': '\u00b0', 'eacute': '\u00e9', 'egrave': '\u00e8', 'aacute': '\u00e1', 'agrave': '\u00e0',
    'ccedil': '\u00e7', 'uuml': '\u00fc', 'ouml': '\u00f6', 'auml': '\u00e4', 'szlig': '\u00df', 'iacute': '\u00ed',
    'oacute': '\u00f3', 'uacute': '\u00fa', 'ntilde': '\u00f1', 'zwnj': '', 'zwj': '', 'shy': '', 'lpar': '(', 'rpar': ')', 'colon': ':', 'sol': '/', 'bsol': '\\',
    'semi': ';', 'comma': ',', 'period': '.', 'num': '#', 'excl': '!', 'quest': '?', 'lowbar': '_', 'lsqb': '[', 'rsqb': ']',
}
_ENTITY = rx(r'&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);')


def _entity(m):
    e = m.group(1)
    if e[0] == '#':
        code = core.js_parse_int(e[2:], 16) if e[1] in 'xX' else core.js_parse_int(e[1:])
        return chr(code) if 0 < code < 0x110000 else m.group(0)
    if e in ENTITIES:
        return ENTITIES[e]
    return ENTITIES.get(e.lower(), m.group(0))


def decode_entities(s):
    return core.fix_surrogates(_ENTITY.sub(_entity, s))


_H2T = [
    (re.compile(r'<!--[\s\S]*?-->'), ''),
    (rx(r'<(head|style|script|title|xml)\b[\s\S]*?</\1[' + WS + ']*>', re.I), ''),
    (rx('<br[' + WS + ']*/?>', re.I), '\n'),
    (rx(r'</(p|div|tr|h[1-6]|li|table|blockquote|ul|ol|pre|section|article|header|footer)[' + WS + ']*>', re.I), '\n'),
    (rx(r'<li\b[^>]*>', re.I), '\n- '),
    (rx(r'<(p|div|h[1-6]|table|blockquote|pre)\b[^>]*>', re.I), '\n'),
    (rx(r'<t[dh]\b[^>]*>', re.I), ' '),
    (re.compile('<[^>]+>'), ''),
]


def html_to_text(html):
    """A readable text version of an HTML body, for search, previews and exports."""
    s = html
    for pattern, repl in _H2T:
        s = pattern.sub(repl, s)
    s = re.sub(r'\r\n?', '\n', decode_entities(s).replace('\u00a0', ' '))
    s = '\n'.join(trim(re.sub('[ \t]+', ' ', line)) for line in s.split('\n'))
    return trim(re.sub(r'\n{3,}', '\n\n', s))


_LINK = rx(r'''\bhttps?://[^WS<>"]+[^WS<>".,;:!?)\]'>]'''.replace('WS', WS))


def text_to_html(text):
    """Links are found in the raw text, then everything is escaped, so <https://...> keeps its brackets outside."""
    lines = []
    for line in text.split('\n'):
        out, last = [], 0
        for m in _LINK.finditer(line):
            url = esc_html(m.group(0))
            out.append(esc_html(line[last:m.start()]) + '<a href="' + url.replace('"', '&quot;')
                       + '" target="_blank" rel="noopener noreferrer">' + url + '</a>')
            last = m.end()
        out.append(esc_html(line[last:]))
        linked = ''.join(out)
        lines.append('<span class="cc-quote">' + linked + '</span>' if line.startswith('>') else linked)
    return '<div class="cc-text">' + '\n'.join(lines) + '</div>'


def cid_map(msg):
    out = {}
    for a in msg.attachments:
        if a.cid and a.type.startswith('image/') and a.data is not None and len(a.data) < 8 * 1024 * 1024:
            out[a.cid.lower()] = 'data:' + a.type + ';base64,' + core.base64_encode(a.data)
    return out


FRAME_STYLE = (
    'html{background:#fff}body{margin:0;padding:18px 20px;font:15px/1.55 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,'
    'sans-serif;color:#1f1b2d;word-wrap:break-word;overflow-wrap:anywhere}'
    'img{max-width:100%;height:auto}table{max-width:100%}.cc-text{white-space:pre-wrap;font:inherit}.cc-quote{color:#6a6178}'
    'img[data-cc-remote]{display:inline-block;min-width:18px;min-height:14px;background:repeating-linear-gradient(135deg,'
    '#f1dde2 0 6px,#fff 6px 12px);outline:1px dashed #c9a8b1}'
    'img[data-cc-remote=tracker]{display:none}a{color:#3c3191}')


def frame_csp(allow_remote=False):
    img = 'data: https: http:' if allow_remote else 'data:'
    return "default-src 'none'; img-src " + img + "; style-src 'unsafe-inline'; font-src data:; media-src data:"


def frame_doc(msg, opts=None):
    """The whole document a message is shown in, inside a sandboxed frame. Returns (doc, stats)."""
    opts = opts or {}
    stats = {'remote': 0, 'tracking': 0, 'removed': 0}
    if msg.html and not opts.get('plain'):
        body, stats = sanitise_html(msg.html, {'cid': cid_map(msg), 'allowRemote': bool(opts.get('allowRemote'))})
    else:
        body = text_to_html(msg.text or '')
    doc = ('<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'
           + frame_csp(opts.get('allowRemote')) + '"><meta name="viewport" content="width=device-width,initial-scale=1">'
           '<base target="_blank"><style>' + FRAME_STYLE + '</style></head><body>' + body + '</body></html>')
    return doc, stats
