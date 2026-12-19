"""The checking report as one self-contained web page: inline styles, the
page pictures embedded, no outside requests, so it can be emailed or kept."""

import base64
import html

from .page import INK_WORDS

CSS = """
:root { --page: #c5caf0; --ink: #111743; --leak: #d4173c; --mark: #d4ff38; --paper: #ffffff; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
main { max-width: 980px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: clamp(28px, 5vw, 44px); line-height: 1.05; margin: 0 0 8px; letter-spacing: -0.02em; }
.lede { margin: 0 0 28px; max-width: 60ch; }
.lede mark { background: var(--mark); color: var(--ink); padding: 0 4px; }
section { background: var(--paper); border: 2px solid var(--ink); border-radius: 14px; padding: 22px;
  margin: 0 0 22px; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 22px; }
section.bad { border-color: var(--leak); box-shadow: 6px 6px 0 var(--leak); }
section.ok { box-shadow: 6px 6px 0 var(--ink); }
h2 { margin: 0 0 6px; font-size: 20px; overflow-wrap: anywhere; }
.verdict { font-size: 19px; font-weight: 700; margin: 0 0 14px; }
.bad .verdict { color: var(--leak); }
.stamp { display: inline-block; border: 2px solid currentColor; border-radius: 6px; padding: 1px 8px;
  font-size: 12px; font-weight: 800; letter-spacing: 0.08em; margin-bottom: 10px; }
ul { list-style: none; padding: 0; margin: 0; }
li { padding: 10px 0; border-top: 1px solid rgba(17, 23, 67, 0.18); }
li b { display: block; }
.risk-high b::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 50%;
  background: var(--leak); margin-right: 8px; vertical-align: 1px; }
.lt { background: var(--mark); padding: 0 4px; border-radius: 3px; font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 14px; overflow-wrap: anywhere; }
.detail { display: block; font-size: 14px; }
figure { margin: 0; width: 320px; }
figure img { width: 100%; border: 1px solid var(--ink); border-radius: 6px; display: block; }
figcaption { font-size: 13px; margin-top: 6px; }
.problem { color: var(--leak); font-weight: 700; }
footer { font-size: 13px; margin-top: 30px; }
@media (max-width: 720px) { section { grid-template-columns: 1fr; } figure { width: 100%; } }
"""


def _e(s):
    return html.escape(str(s), quote=True)


def _samples(samples):
    if not samples:
        return ''
    return ' ' + ', '.join('<span class="lt">%s</span>' % _e(str(s)[:100]) for s in samples[:4])


RISK_WORDS = {'high': 'risky', 'medium': 'worth a look', 'low': 'minor'}


def risk_label(item):
    """An item's name with how much it matters, as the app shows it."""
    return '%s (%s)' % (item['label'], RISK_WORDS.get(item['risk'], 'minor'))


def file_section(c):
    """One file's verdict, its leaks and the picture of its worst page."""
    if c['state'] != 'ready':
        return '<section class="bad"><div><h2>%s</h2><p class="problem">%s</p></div></section>' % (_e(c['name']), _e(c['problem']))
    rows = []
    for g in c['groups'][:12]:
        rows.append('<li class="risk-high"><b>%s, page %d</b><span class="lt">%s</span></li>'
                    % (_e(INK_WORDS[g['cls']]), g['page'] + 1, _e(g['text'].replace('\n', ' / '))))
    for it in c['items']:
        if it['id'] in ('undercover', 'invisible'):
            continue
        rows.append('<li class="risk-%s"><b>%s</b><span class="detail">%s%s</span></li>'
                    % (_e(it['risk']), _e(risk_label(it)), _e(it['detail']),
                       _samples(it.get('samples'))))
    pic = ''
    if c.get('picture_png'):
        pic = ('<figure><img alt="Page %d of %s with the leaking areas outlined in red" src="data:image/png;base64,%s">'
               '<figcaption>Page %d, leaks outlined in red</figcaption></figure>'
               % (c['picture_page'] + 1, _e(c['name']), base64.b64encode(c['picture_png']).decode('ascii'), c['picture_page'] + 1))
    bad = c['verdict']['bad']
    return ('<section class="%s"><div><span class="stamp">%s</span><h2>%s</h2><p class="verdict">%s</p>%s</div>%s</section>'
            % ('bad' if bad else 'ok', 'LEAKS' if bad else 'NOTHING UNDERNEATH', _e(c['name']), _e(c['verdict']['text']),
               '<ul>%s</ul>' % ''.join(rows) if rows else '', pic))


def html_report(checks):
    bad = sum(1 for c in checks if c['state'] == 'ready' and c['verdict']['bad'])
    unread = sum(1 for c in checks if c['state'] != 'ready')
    summary = ('%d of %d file%s give%s more away than it looks.' % (bad, len(checks), '' if len(checks) == 1 else 's', 's' if bad == 1 else '')
               if bad else 'Nothing found under the boxes or hidden in %s.' % ('this file' if len(checks) == 1 else 'these files'))
    if unread:
        summary += ' %d could not be read.' % unread
    return ('<!doctype html>\n<html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Redaction check</title><style>%s</style></head><body><main>'
            '<h1>What is still underneath</h1><p class="lede">Each file was read the way anyone who receives it could read it: '
            'the words under black boxes, text nobody can see, earlier versions saved inside and everything else it carries. '
            '<mark>%s</mark></p>%s<footer>Made by Nothing underneath. Everything was checked on this computer; nothing was sent anywhere.</footer>'
            '</main></body></html>\n') % (CSS, _e(summary), ''.join(file_section(c) for c in checks))
