"""A self-contained HTML report of one or more reviewed decks.

Used by `batch` (every deck in a folder, for example every team's deck in a
case competition) and by `review --format html`. Everything is inline: no
fonts, scripts or images are fetched, and it prints cleanly.
"""

from html import escape

from . import model
from .versions import PRIORITIES, where

VERDICT = {'ready': 'Ready', 'nearly': 'Nearly there', 'not-yet': 'Not yet'}
VERDICT_NOTE = {'action': '', 'label': 'label, not a point', 'question': 'question, not an answer', 'missing': 'no title'}

CSS = """
:root { --ink: #1d2430; --muted: #5b6575; --line: #d9dee6; --soft: #f3f5f8; --accent: #2f5da8;
        --high: #b3261e; --medium: #9a5b00; --low: #3d6b45; }
* { box-sizing: border-box; }
body { margin: 0; background: #ffffff; color: var(--ink);
       font: 15px/1.5 -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
main { max-width: 980px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { font-size: 30px; line-height: 1.2; margin: 0 0 6px; }
h2 { font-size: 22px; margin: 0 0 4px; }
h3 { font-size: 16px; margin: 22px 0 8px; }
.lede, .muted { color: var(--muted); }
table { width: 100%; border-collapse: collapse; margin: 18px 0 8px; font-size: 14px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { background: var(--soft); font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
a { color: var(--accent); }
.badge { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 13px; font-weight: 600; white-space: nowrap; }
.ready { background: #e3f1e5; color: var(--low); }
.nearly { background: #fbefd9; color: var(--medium); }
.not-yet { background: #f8dedc; color: var(--high); }
.over { color: var(--high); font-weight: 600; }
section.deck { border-top: 2px solid var(--ink); margin-top: 40px; padding-top: 18px; }
ol.story { padding-left: 0; list-style: none; margin: 0; }
ol.story li { display: grid; grid-template-columns: 3em 1fr; gap: 8px; padding: 3px 0; }
ol.story .n { color: var(--muted); text-align: right; font-variant-numeric: tabular-nums; }
ol.story .role, ol.story .note { color: var(--muted); font-size: 13px; }
ol.story li.flag .t { text-decoration: underline wavy var(--high); text-underline-offset: 3px; }
ol.story li.flag .note { color: var(--high); }
ul.issues { padding-left: 18px; margin: 0; }
ul.issues li { margin: 0 0 10px; }
.where { font-weight: 600; }
.fix { color: var(--muted); }
.p-high h3 { color: var(--high); } .p-medium h3 { color: var(--medium); } .p-low h3 { color: var(--low); }
.warn { background: var(--soft); padding: 8px 12px; border-left: 3px solid var(--medium); }
@media print {
  body { font-size: 11pt; }
  main { max-width: none; padding: 0; }
  section.deck { break-before: page; border-top: none; }
  li, tr { break-inside: avoid; }
  a { color: inherit; text-decoration: none; }
}
"""


def _time_cell(a):
    t = a['timing']
    if a['settings']['mode'] == 'read':
        return 'Read deck'
    text = '%s of %s' % (model.fmt_time(t['total']), model.fmt_time(t['limit']))
    return '<span class="over">%s</span>' % text if t['total'] > t['limit'] * 1.05 else text


def timing_sentence(a):
    t = a['timing']
    if a['settings']['mode'] == 'read':
        return 'Sent round to read, so the slot is not checked.'
    s = 'About %s for a %s slot' % (model.fmt_duration(t['total']), model.fmt_duration(t['limit']))
    if t['over'] > 0:
        s += ': %s over.' % model.fmt_duration(t['over'])
    else:
        s += ', with %s to spare.' % model.fmt_duration(-t['over'])
    if t['cuts']:
        s += ' Move first: slide%s %s.' % ('' if len(t['cuts']) == 1 else 's', model.list_slides([c['n'] for c in t['cuts']]))
    return s


def _storyline(a):
    items = []
    for x in a['slides']:
        if x['hidden'] and not x['presented']:
            continue
        note = VERDICT_NOTE.get(x['verdict'])
        if note is None:
            note = 'appendix' if x['inAppendix'] else x['role']
            cls, note_cls = '', 'role'
        else:
            cls, note_cls = (' class="flag"' if note else ''), 'note'
        title = escape(x['title']) if x['title'] else '<em>(no title)</em>'
        tail = ' <span class="%s">%s</span>' % (note_cls, escape(note)) if note else ''
        items.append('<li%s><span class="n">%s</span><span><span class="t">%s</span>%s</span></li>' % (cls, x['n'], title, tail))
    return '<ol class="story">%s</ol>' % ''.join(items)


def _issues(a):
    parts = []
    for sev, label in PRIORITIES:
        found = [it for it in a['issues'] if it['severity'] == sev]
        if not found:
            continue
        rows = ''.join('<li><span class="where">%s</span>, %s: %s <span class="fix">Fix: %s</span></li>'
                       % (escape(where(it)), escape(it['label'].lower()), escape(it['message']), escape(it['fix'])) for it in found)
        parts.append('<div class="p-%s"><h3>%s (%d)</h3><ul class="issues">%s</ul></div>' % (sev, label, len(found), rows))
    return ''.join(parts) or '<p class="muted">No issues found.</p>'


def _deck_section(i, entry):
    a = entry['analysis']
    sm = a['summary']
    title = a['deckTitle'] if a['deckTitle'] and a['deckTitle'] != entry['name'] else ''
    warnings = ''.join('<p class="warn">%s</p>' % escape(w['message']) for w in a['warnings'])
    return ('<section class="deck" id="deck-%d"><h2>%s</h2>%s'
            '<p><span class="badge %s">%s</span> %d slides, %d presented. %d of %d content titles make a point. %s</p>%s'
            '<h3>Storyline, title by title</h3>%s%s</section>'
            % (i, escape(entry['name']), '<p class="lede">%s</p>' % escape(title) if title else '',
               sm['verdict'], VERDICT[sm['verdict']], sm['slides'], sm['presented'], sm['actionTitles'], sm['checkedTitles'],
               escape(timing_sentence(a)), warnings, _storyline(a), _issues(a)))


def render(entries, skipped=(), heading='Ghost deck review'):
    """The HTML report: entries are {'name', 'analysis'}; skipped are (name, reason) pairs."""
    rows = []
    for i, e in enumerate(entries, 1):
        sm = e['analysis']['summary']
        rows.append('<tr><td><a href="#deck-%d">%s</a></td><td class="num">%d</td><td class="num">%d of %d</td>'
                    '<td class="num">%d</td><td class="num">%d</td><td class="num">%d</td><td class="num">%s</td>'
                    '<td><span class="badge %s">%s</span></td></tr>'
                    % (i, escape(e['name']), sm['slides'], sm['actionTitles'], sm['checkedTitles'], sm['counts']['high'],
                       sm['counts']['medium'], sm['counts']['low'], _time_cell(e['analysis']), sm['verdict'], VERDICT[sm['verdict']]))
    settings = entries[0]['analysis']['settings'] if entries else model.settings_from({})
    slot = ('read decks (no time slot)' if settings['mode'] == 'read'
            else 'a %s presented slot' % model.fmt_duration(settings['minutes'] * 60))
    lede = '%d deck%s reviewed against %s.' % (len(entries), '' if len(entries) == 1 else 's', slot)
    table = ('<table><thead><tr><th>Deck</th><th class="num">Slides</th><th class="num">Titles that make a point</th>'
             '<th class="num">Fix first</th><th class="num">Fix</th><th class="num">Consider</th>'
             '<th class="num">Time against slot</th><th>Verdict</th></tr></thead><tbody>%s</tbody></table>' % ''.join(rows)) if rows else ''
    skipped_html = ''
    if skipped:
        skipped_html = ('<h3>Not reviewed</h3><ul class="issues">%s</ul>'
                        % ''.join('<li><span class="where">%s</span>: %s</li>' % (escape(n), escape(r)) for n, r in skipped))
    body = ''.join(_deck_section(i, e) for i, e in enumerate(entries, 1))
    return ('<!doctype html>\n<html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>%s</title><style>%s</style></head><body><main><h1>%s</h1><p class="lede">%s</p>%s%s%s</main></body></html>\n'
            % (escape(heading), CSS, escape(heading), lede, table, skipped_html, body))
