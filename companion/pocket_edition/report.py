"""A plain, self-contained HTML report of a checked pile of books."""

import datetime as _dt
import html

from .api import headline, pile_summary
from .book import FORMAT_NAMES, LEVELS, plural, size_text

_STYLE = """
body { font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; color: #1d1d1f; background: #fbfaf7; margin: 0; }
main { max-width: 52rem; margin: 0 auto; padding: 2rem 1.25rem 4rem; }
h1 { font-size: 1.7rem; margin: 0 0 0.3rem; }
.when { color: #5c5c60; margin: 0 0 1.5rem; }
.totals { display: flex; flex-wrap: wrap; gap: 0.6rem; padding: 0; list-style: none; margin: 0 0 2rem; }
.totals li { background: #fff; border: 1px solid #ddd8cc; border-radius: 6px; padding: 0.5rem 0.8rem; }
.totals b { display: block; font-size: 1.4rem; }
article { background: #fff; border: 1px solid #ddd8cc; border-left: 6px solid #3b6e4f; border-radius: 6px; padding: 1rem 1.2rem; margin: 0 0 1rem; }
article.stop { border-left-color: #a33a2b; }
article.cannot { border-left-color: #6b6b70; }
article h2 { font-size: 1.15rem; margin: 0; }
.file { color: #5c5c60; font-size: 0.9rem; margin: 0.1rem 0 0.6rem; word-break: break-all; }
.verdict { margin: 0 0 0.6rem; }
h3 { font-size: 0.8rem; letter-spacing: 0.06em; text-transform: uppercase; color: #5c5c60; margin: 0.9rem 0 0.3rem; }
ul.issues { margin: 0; padding-left: 1.2rem; }
ul.issues li { margin: 0 0 0.4rem; }
.needs { color: #a33a2b; font-weight: 600; }
"""


def _e(s):
    return html.escape(str(s or ''), quote=True)


def html_report(entries, title='Pocket edition: what was found', when=None):
    """entries: (shown path, book) pairs. Returns the whole page as text."""
    books = [b for _, b in entries]
    st = pile_summary(books)
    turned = sum(1 for b in books if not b.unreadable and any(i['level'] == 'stop' for i in b.issues))
    when = when or _dt.datetime.now()
    out = ['<!DOCTYPE html>', '<html lang="en-GB">', '<head>', '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">', '<title>%s</title>' % _e(title),
           '<style>%s</style>' % _STYLE, '</head>', '<body>', '<main>', '<h1>%s</h1>' % _e(title),
           '<p class="when">Checked on %s.</p>' % _e(when.strftime('%d %B %Y at %H:%M')),
           '<ul class="totals">',
           '<li><b>%d</b>%s</li>' % (st['files'], 'file' if st['files'] == 1 else 'files'),
           '<li><b>%d</b>ready to make</li>' % st['ready'],
           '<li><b>%d</b>would be turned away as they are</li>' % turned,
           '<li><b>%d</b>%s mended on the way</li>' % (st['mended'], 'fault' if st['mended'] == 1 else 'faults'),
           '<li><b>%d</b>%s you</li>' % (st['needs'], 'thing needs' if st['needs'] == 1 else 'things need'),
           '<li><b>%d</b>cannot be made</li>' % st['cannot'], '</ul>']
    for shown, b in entries:
        stops = [i for i in b.issues if i['level'] == 'stop']
        kind = 'cannot' if b.unreadable else 'stop' if stops else 'ok'
        head = headline(b)
        out.append('<article class="%s">' % kind)
        out.append('<h2>%s</h2>' % _e(b.meta['title'] or b.file_name))
        authors = ', '.join(a['name'] for a in b.meta['authors'])
        out.append('<p class="file">%s &middot; %s &middot; %s%s</p>' % (_e(shown), _e(FORMAT_NAMES.get(b.format) or b.format), _e(size_text(b.size)),
                                                                         ' &middot; ' + _e(authors) if authors else ''))
        out.append('<p class="verdict"><b>%s.</b> %s</p>' % (_e(head['verdict']), _e(head['line'])))
        if not b.unreadable:
            for level in ('stop', 'shows', 'tidy', 'note'):
                found = [i for i in b.issues if i['level'] == level]
                if not found:
                    continue
                out.append('<h3>%s</h3>' % _e(LEVELS[level]))
                out.append('<ul class="issues">')
                for i in found:
                    needs = ' <span class="needs">Not fixed: needs you.</span>' if i.get('fixed') is False else ''
                    out.append('<li><b>%s.</b> %s%s</li>' % (_e(i['title']), _e(i['detail']), needs))
                out.append('</ul>')
        out.append('</article>')
    if not entries:
        out.append('<p>No books, documents or web pages were found.</p>')
    out.append('<p class="when">%s checked. Made by the Pocket edition companion; nothing was sent anywhere.</p>' % _e(plural(len(entries), 'file')))
    out += ['</main>', '</body>', '</html>', '']
    return '\n'.join(out)
