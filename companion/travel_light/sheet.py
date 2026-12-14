"""A self-contained HTML contact sheet: one card per file, its hidden details and problems,
and the batch summary. Thumbnails are inline JPEG data, the styles are inline, and the page
makes no outside requests, so it can be opened anywhere or attached to an email."""

import base64
import datetime
import html

from . import model as M

CSS = """
:root { --room: #46525d; --room-deep: #36414a; --room-ink: #e6edf2; --room-mute: #b2bec8; --lit: #eaf3f9; --lit-edge: #d2e0e9;
  --film: #141618; --film-2: #202428; --film-mute: #9aa5ad; --ink: #15202a; --ink-2: #33424f; --mute: #56636f;
  --marker: #c41e3a; --warn: #7f5a00; --after: #0f6670; }
* { box-sizing: border-box; }
body { margin: 0; padding: 32px 24px 48px; background: linear-gradient(180deg, var(--room) 0%, var(--room-deep) 100%) fixed;
  background-color: var(--room); color: var(--room-ink); font: 15px/1.45 Barlow, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
header, main, .summary { max-width: 1240px; margin: 0 auto; }
h1 { font-size: 28px; font-weight: 600; margin: 0 0 4px; }
.sub { color: var(--room-mute); margin: 0 0 24px; }
.summary { background: var(--lit); color: var(--ink); border: 1px solid var(--lit-edge); border-radius: 6px; padding: 18px 22px; margin-bottom: 28px; }
.summary h2 { font-size: 17px; margin: 0 0 8px; }
.summary ul { margin: 6px 0 0; padding-left: 20px; }
.summary li { margin: 2px 0; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.chip { background: #fff; border: 1px solid var(--lit-edge); border-radius: 999px; padding: 2px 10px; font-size: 13px; color: var(--ink-2); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 22px; }
.card { background: var(--lit); color: var(--ink); border-radius: 6px; overflow: hidden; border: 1px solid var(--lit-edge);
  box-shadow: 2px 3px 0 rgba(16, 24, 32, 0.25); }
.frame { background: var(--film); padding: 18px 12px; position: relative; }
.frame::before, .frame::after { content: ""; position: absolute; left: 6px; right: 6px; height: 7px;
  background: repeating-linear-gradient(90deg, #3a4046 0 9px, transparent 9px 18px); }
.frame::before { top: 5px; } .frame::after { bottom: 5px; }
.window { height: 200px; display: grid; place-items: center; background: var(--film-2); border-radius: 2px; }
.window img { max-width: 100%; max-height: 200px; display: block; }
.window .none { color: var(--film-mute); font-size: 14px; text-align: center; padding: 0 16px; }
.body { padding: 12px 16px 16px; }
.name { font-weight: 600; font-size: 16px; margin: 0; word-break: break-word; }
.facts { color: var(--mute); font-size: 13px; margin: 2px 0 8px; }
.problem { margin: 6px 0; padding: 6px 10px; border-left: 3px solid var(--warn); background: #fff; font-size: 13px; }
.problem.stop { border-color: var(--marker); }
.problem.decode { border-color: var(--after); }
.clean { color: var(--after); font-size: 14px; margin: 8px 0 0; }
.group { margin-top: 10px; }
.group h3 { font-size: 14px; font-weight: 600; color: var(--ink-2); margin: 0 0 4px; }
dl { margin: 0; display: grid; grid-template-columns: max-content 1fr; gap: 2px 10px; font-size: 13px; }
dt { color: var(--mute); } dd { margin: 0; word-break: break-word; }
footer { max-width: 1240px; margin: 28px auto 0; color: var(--room-mute); font-size: 13px; }
code { font-family: ui-monospace, "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace; font-size: 0.92em; }
@media print { body { background: #fff; color: var(--ink); } .card { break-inside: avoid; box-shadow: none; } .sub, footer { color: var(--mute); } }
"""


def esc(v):
    return html.escape(M.js_str(v), quote=True)


def _summary(batch):
    s = batch
    lines = ['<section class="summary"><h2>%s, %s in all, %s of it hidden details</h2><ul>' % (
        _count(s['files'], 'file'), esc(M.human_bytes(s['bytes'])), esc(M.human_bytes(s['hiddenBytes'])))]
    if s['places']:
        lines.append('<li>%s %s a location, in %s:<ul>' % (_count(s['withLocation'], 'file'), 'carries' if s['withLocation'] == 1 else 'carry',
                                                            _count(len(s['places']), 'place')))
        for i, p in enumerate(s['places']):
            where = ' within %s' % _distance(p['spread']) if p['count'] > 1 else ''
            away = '' if i == 0 else ', %s from the first' % _distance(p['fromFirst'])
            lines.append('<li>%s, %s: %s%s%s (%s)</li>' % (esc(M.js_to_fixed(p['lat'], 5)), esc(M.js_to_fixed(p['lon'], 5)),
                                                          _count(p['count'], 'file'), where, away, esc(', '.join(p['files']))))
        lines.append('</ul></li>')
    else:
        lines.append('<li>No file carries a location.</li>')
    for sr in s['serials']:
        lines.append('<li>Camera serial number %s is in %s: %s</li>' % (esc(sr['serial']), _count(len(sr['files']), 'file'), esc(', '.join(sr['files']))))
    if s['names']:
        lines.append('<li>Names found: %s</li>' % esc(', '.join(s['names'])))
    if s['thumbMismatch']:
        lines.append('<li>%s a hidden preview that may still show what was cropped out.</li>' % _count(s['thumbMismatch'], 'file', 'has', 'have'))
    for g in s.get('lookAlikes') or []:
        lines.append('<li>Near-identical shots: %s. The sharpest is %s.</li>' % (esc(', '.join(g['names'])), esc(g['best'])))
    lines.append('</ul><div class="chips">')
    lines += ['<span class="chip">%s: %d</span>' % (esc(g['short']), s['counts'][g['id']]) for g in M.GROUPS if s['counts'][g['id']]]
    lines.append('</div></section>')
    return '\n'.join(lines)


def _count(n, word, verb_one=None, verb_many=None):
    text = '%d %s' % (n, word if n == 1 else word + 's')
    if verb_one:
        text += ' ' + (verb_one if n == 1 else verb_many)
    return text


def _distance(m):
    return '%d m' % m if m < 1000 else M.js_to_fixed(m / 1000, 1) + ' km'


def _card(rec, preview):
    if preview:
        window = '<img src="data:image/jpeg;base64,%s" alt="%s">' % (base64.b64encode(preview).decode('ascii'), esc(rec['name']))
    else:
        stop = next((p for p in rec['problems'] if p['level'] in ('stop', 'decode')), None)
        window = '<div class="none">%s</div>' % esc(stop.get('short', rec['label']) if stop else 'no preview')
    facts = [rec['label'] or 'file', M.human_bytes(rec['size'])]
    if M.js_truthy(rec['width']) and M.js_truthy(rec['height']):
        facts.append('%s \xd7 %s pixels' % (M.js_str(rec['width']), M.js_str(rec['height'])))
    parts = ['<article class="card"><div class="frame"><div class="window">%s</div></div><div class="body">' % window,
             '<p class="name">%s</p><p class="facts">%s</p>' % (esc(rec['name']), esc(', '.join(facts)))]
    parts += ['<div class="problem %s">%s</div>' % (esc(p['level']), esc(p['text'])) for p in rec['problems']]
    by = M.hidden_by_group(rec)
    for g in M.GROUPS:
        if by.get(g['id']):
            rows = ''.join('<dt>%s</dt><dd>%s</dd>' % (esc(h['label']), esc(h['value'])) for h in by[g['id']])
            parts.append('<section class="group"><h3>%s</h3><dl>%s</dl></section>' % (esc(g['label']), rows))
    if not rec['hidden'] and not any(p['level'] == 'stop' for p in rec['problems']):
        parts.append('<p class="clean">Nothing hidden.</p>')
    parts.append('</div></article>')
    return ''.join(parts)


def render(entries, batch, title='Contact sheet'):
    """entries: [(record, preview JPEG bytes or None)]; batch: model.batch_summary(records)."""
    today = datetime.date.today()
    when = '%d %s %d' % (today.day, M.MONTHS[today.month - 1], today.year)
    return '\n'.join([
        '<!doctype html>',
        '<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>%s</title><style>%s</style></head><body>' % (esc(title), CSS),
        '<header><h1>%s</h1><p class="sub">Made by Travel light on %s. Everything listed here can be removed with '
        '<code>python -m travel_light pack</code> or <code>strip</code>. This sheet shows those details in plain text, '
        'so keep it to yourself.</p></header>' % (esc(title), when),
        _summary(batch),
        '<main class="grid">',
        '\n'.join(_card(rec, preview) for rec, preview in entries),
        '</main>',
        '<footer>Thumbnails show each picture the right way up. The files themselves were not changed.</footer>',
        '</body></html>',
    ])
