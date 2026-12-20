"""Self-contained HTML pages for reviewing a move: what was read, the doubles
found and what was decided, every change and every problem; and the result of
checking a move afterwards. No external requests, simple inline CSS, and
readable when printed."""

import datetime
from html import escape

from .dates import iso_date
from .readers import FIELD_LABEL

CSS = """
:root { color-scheme: light; }
body { font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: #1d1d1f; background: #fff; margin: 0; }
main { max-width: 1040px; margin: 0 auto; padding: 24px 20px 48px; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 { font-size: 19px; margin: 32px 0 8px; padding-bottom: 4px; border-bottom: 2px solid #1d1d1f; }
h3 { font-size: 16px; margin: 18px 0 6px; }
p.sub, .small { color: #555; font-size: 13px; }
.tally { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; padding: 0; list-style: none; }
.tally li { border: 1px solid #ccc; border-radius: 6px; padding: 6px 10px; }
.tally b { font-size: 18px; display: block; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 12px; }
th, td { text-align: left; vertical-align: top; padding: 5px 8px; border-bottom: 1px solid #ddd; }
th { font-size: 13px; color: #444; border-bottom: 1px solid #999; }
ul { margin: 4px 0 8px; padding-left: 20px; }
.tag { display: inline-block; font-size: 12px; padding: 1px 7px; border-radius: 9px; border: 1px solid #888; margin-right: 4px; }
.error { color: #a1001c; } .warn { color: #8a4b00; } .info { color: #444; }
.tag.certain { border-color: #2d6a2d; color: #2d6a2d; } .tag.likely, .tag.maybe, .tag.shared { border-color: #8a4b00; color: #8a4b00; }
.person { break-inside: avoid; margin: 10px 0; padding: 8px 10px; border-left: 3px solid #bbb; }
.from { text-decoration: line-through; color: #666; }
.none { color: #555; font-style: italic; }
footer { margin-top: 36px; font-size: 12px; color: #555; }
@media print { body { font-size: 11pt; } main { max-width: none; padding: 0; } h2 { break-after: avoid; } tr, .person { break-inside: avoid; } }
"""

LEVEL_WORD = {'error': 'Error', 'warn': 'Warning', 'info': 'Note'}
KIND_WORD = {'certain': 'certain', 'likely': 'likely, worth a look', 'maybe': 'same name only', 'shared': 'shared number only'}


def _e(s):
    return escape('' if s is None else str(s), quote=True)


def _date_words(when):
    return '%d %s %d' % (when.day, when.strftime('%B'), when.year)


def _page(title, body, when):
    return ('<!doctype html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>' + _e(title) + '</title>\n<style>' + CSS + '</style>\n</head>\n<body>\n<main>\n' + body +
            '<footer>Made by Putting you through on ' + _e(_date_words(when)) + '. Everything on this page was worked out on this computer; '
            'nothing was sent anywhere.</footer>\n</main>\n</body>\n</html>\n')


def _plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def _issues_html(issues):
    if not issues:
        return '<span class="none">none</span>'
    return '<ul>' + ''.join('<li class="' + _e(i['level']) + '">' + _e(LEVEL_WORD.get(i['level'], i['level'])) + (': ' + _e(i['where']) if i['where'] else '')
                            + ': ' + _e(i['msg']) + '</li>' for i in issues) + '</ul>'


def _source(src):
    return _e(src['file']) + (' (' + _e(src['where']) + ')' if src.get('where') else '')


def book_report(files, book, decisions=None, title='Contacts report', when=None):
    """files: [{id, name, parent, result, country, label, skip}] as given to build;
    book: what build returned; decisions: the decisions used (empty for the
    recommended ones)."""
    when = when or datetime.date.today()
    decisions = decisions or {}
    s = book['summary']
    cards = {c['id']: c for c in book['cards']}
    out = ['<h1>' + _e(title) + '</h1>\n<p class="sub">A review of the contacts before they are imported anywhere.</p>\n']
    out.append('<ul class="tally">' + ''.join('<li><b>%s</b>%s</li>' % (_e(v), _e(k)) for k, v in [
        ('files', s['files']), ('cards read', s['cards']), ('people', s['people']), ('merged', s['merged']), ('numbers tidied', s['numbersFixed']),
        ('numbers repaired', s['numbersRepaired']), ('numbers lost', s['numbersLost']), ('to check', s['toCheck']), ('problems', s['problems'])]) + '</ul>\n')

    out.append('<h2>Files read</h2>\n<table><thead><tr><th>File</th><th>Read as</th><th>Letters</th><th>Contacts</th><th>Notes</th></tr></thead><tbody>\n')
    for f in files:
        r = f['result']
        name = _e(f['name']) + (' <span class="small">(inside ' + _e(f['parent']) + ')</span>' if f.get('parent') else '')
        extra = []
        if f.get('skip'):
            extra.append('left out of the book')
        if f.get('country') and f['country'] != 'GB':
            extra.append('numbers without a country code taken as ' + f['country'])
        if f.get('label'):
            extra.append('labelled ' + f['label'])
        table = r.get('table')
        mapping = ''
        if table and table.get('mapping'):
            mapping = '<div class="small">Columns: ' + _e('; '.join('%s as %s' % (h or 'Column %d' % (i + 1), FIELD_LABEL.get(m, m))
                                                                      for i, (h, m) in enumerate(zip(table['headers'], table['mapping'])))) + '</div>'
        out.append('<tr><td>' + name + ''.join('<div class="small">' + _e(x) + '</div>' for x in extra) + '</td><td>' + _e(r.get('what') or '') + mapping
                   + '</td><td>' + _e(r.get('encoding') or '') + '</td><td>' + str(len(r.get('contacts') or [])) + '</td><td>' + _issues_html(r.get('issues') or []) + '</td></tr>\n')
    out.append('</tbody></table>\n')

    d = book['doubles']
    out.append('<h2>Doubles</h2>\n')
    if not d['groups'] and not d['apart']:
        out.append('<p class="none">No one was found twice.</p>\n')

    def decision(item_id, recommended, word_merge='merged', word_apart='kept apart'):
        chosen = (decisions.get(item_id) or {}).get('action')
        action = chosen or recommended
        return (word_merge if action == 'merge' else word_apart) + (' (your choice)' if chosen else ' (as recommended)')

    def card_line(cid, out_ids=()):
        c = cards.get(cid)
        if not c:
            return '<li>' + _e(cid) + '</li>'
        left = ' <span class="small">(taken out)</span>' if cid in out_ids else ''
        return '<li>' + _e(c['display']) + ' <span class="small">from ' + _source(c['src']) + '</span>' + left + '</li>'

    if d['groups']:
        out.append('<h3>The same person on more than one card (%d)</h3>\n' % len(d['groups']))
        # The ones that need a person's eye first, then the certain ones.
        for g in sorted(d['groups'], key=lambda g: 0 if g['kind'] == 'likely' else 1):
            outs = (decisions.get(g['id']) or {}).get('out') or []
            out.append('<div class="person"><span class="tag ' + _e(g['kind']) + '">' + _e(KIND_WORD.get(g['kind'], g['kind'])) + '</span> <b>'
                       + _e(decision(g['id'], g['recommended'])) + '</b><ul>' + ''.join(card_line(cid, outs) for cid in g['cards']) + '</ul>'
                       + '<div class="small">Why: ' + _e('; '.join(g['reasons'])) + '</div></div>\n')
    if d['apart']:
        out.append('<h3>Look alike but kept apart unless you say so (%d)</h3>\n' % len(d['apart']))
        for pr in d['apart']:
            out.append('<div class="person"><span class="tag ' + _e(pr['kind']) + '">' + _e(KIND_WORD.get(pr['kind'], pr['kind'])) + '</span> <b>'
                       + _e(decision(pr['id'], pr['recommended'])) + '</b><ul>' + card_line(pr['a']) + card_line(pr['b']) + '</ul>'
                       + '<div class="small">Why: ' + _e('; '.join(pr['reasons'])) + '</div></div>\n')
    if d['notes']:
        out.append('<h3>Shared by many cards, so not used to join them</h3><ul>' + ''.join(
            '<li>The %s %s is on %d cards.</li>' % (_e(n['kind']), _e(n['key']), n['count']) for n in d['notes']) + '</ul>\n')

    out.append('<h2>Changes and problems</h2>\n')
    shown = 0
    for p in book['people']:
        if not (p['changes'] or p['problems'] or p['merged'] or p['omit']):
            continue
        shown += 1
        parts = ['<div class="person"><b>' + _e(p['display']) + '</b> <span class="small">from ' + '; '.join(_source(x) for x in p['sources']) + '</span>']
        if p['omit']:
            parts.append('<div class="warn">Left out of the files.</div>')
        if p['merged']:
            parts.append('<div class="small">%s merged into one.</div>' % _e(_plural(len(p['cardIds']), 'card')))
        if p['changes']:
            parts.append('<ul>' + ''.join('<li>' + _e(c['what'].capitalize()) + ': ' + ('<span class="from">' + _e(c['from']) + '</span> ' if c['from'] else '')
                                          + ('\u2192 ' + _e(c['to']) if c.get('to') else 'removed') + ' <span class="small">(' + _e(c['why']) + ')</span></li>'
                                          for c in p['changes']) + '</ul>')
        if p['problems']:
            parts.append('<ul>' + ''.join('<li class="' + _e(q['level']) + '">' + _e(LEVEL_WORD.get(q['level'], q['level'])) + ': ' + _e(q['msg']) + '</li>'
                                          for q in p['problems']) + '</ul>')
        out.append(''.join(parts) + '</div>\n')
    if not shown:
        out.append('<p class="none">Nothing was changed and nothing needs checking.</p>\n')

    out.append('<h2>Everyone (%d)</h2>\n<table><thead><tr><th>Name</th><th>Numbers</th><th>Emails</th><th>Birthday</th><th>Labels</th></tr></thead><tbody>\n'
               % len([p for p in book['people'] if not p['omit']]))
    for p in book['people']:
        if p['omit']:
            continue
        out.append('<tr><td>' + _e(p['display']) + (' <span class="small">(' + _e(', '.join(p['nick'])) + ')</span>' if p['nick'] else '') + '</td><td>'
                   + '<br>'.join(_e(x['value']) for x in p['phones']) + '</td><td>' + '<br>'.join(_e(e['value']) for e in p['emails']) + '</td><td>'
                   + _e(iso_date(p['bday'])) + '</td><td>' + _e(', '.join(p['cats'])) + '</td></tr>\n')
    out.append('</tbody></table>\n')
    return _page(title, ''.join(out), when)


def check_report(result, before_names, after_names, when=None):
    """The outcome of compare_books as a page."""
    when = when or datetime.date.today()
    out = ['<h1>Checking a move</h1>\n<p class="sub">Before: ' + _e(', '.join(before_names)) + '<br>After: ' + _e(', '.join(after_names)) + '</p>\n']
    out.append('<ul class="tally">' + ''.join('<li><b>%d</b>%s</li>' % (v, _e(k)) for k, v in [
        ('people before', result['before']), ('people after', result['after']), ('matched', result['matched']), ('missing', len(result['missing'])),
        ('arrived without something', len(result['changed'])), ('extra', len(result['extra']))]) + '</ul>\n')
    out.append('<h2>Missing (%d)</h2>\n' % len(result['missing']))
    if result['missing']:
        out.append('<table><thead><tr><th>Name</th><th>Numbers</th><th>Emails</th></tr></thead><tbody>' + ''.join(
            '<tr><td>' + _e(m['display']) + '</td><td>' + '<br>'.join(_e(x) for x in m['phones']) + '</td><td>' + '<br>'.join(_e(x) for x in m['emails'])
            + '</td></tr>' for m in result['missing']) + '</tbody></table>\n')
    else:
        out.append('<p class="none">No one went missing.</p>\n')
    out.append('<h2>Arrived without something (%d)</h2>\n' % len(result['changed']))
    if result['changed']:
        out.append('<ul>' + ''.join('<li><b>' + _e(c['display']) + '</b>: ' + _e('; '.join(c['lost'])) + '</li>' for c in result['changed']) + '</ul>\n')
    else:
        out.append('<p class="none">Everyone who arrived arrived whole.</p>\n')
    out.append('<h2>Extra after the move (%d)</h2>\n' % len(result['extra']))
    if result['extra']:
        out.append('<ul>' + ''.join('<li>' + _e(x['display']) + '</li>' for x in result['extra']) + '</ul>\n')
    else:
        out.append('<p class="none">No one turned up who was not sent.</p>\n')
    return _page('Checking a move', ''.join(out), when)
