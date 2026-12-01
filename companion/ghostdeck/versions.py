"""Compare successive versions of the same deck: slides added, removed and
retitled, and issues fixed, new and still open.

Slides are paired in order: two slides can pair when their normalised titles
are identical, or the Jaccard index of the content words of their titles (or,
for slides with some body text, of their bodies) is at least 0.5,
and the pairing that keeps the slide order with the most similarity wins
(identical titles count double). An issue on a slide is the same issue when
it sits on the paired slide (even if that slide was retitled) and its check
and detail match; issues about the whole deck are compared by id. This is
compareVersions() in src/model.js.
"""

from . import model

PRIORITIES = (('high', 'Fix first'), ('medium', 'Fix'), ('low', 'Consider'))


def _similarity(a, b):
    """2 for the same title, else the better of the title and body overlap (Jaccard) if at least 0.5, else None."""
    ta, tb = model.norm(a['title']).lower(), model.norm(b['title']).lower()
    if ta and ta == tb:
        return 2.0
    j = model.jaccard(model.content_stems(a['title']), model.content_stems(b['title']))
    ba = model.content_stems(' '.join(p['text'] for p in a.get('body') or []))
    bb = model.content_stems(' '.join(p['text'] for p in b.get('body') or []))
    if len(model.uniq(ba)) >= 4 and len(model.uniq(bb)) >= 4:
        j = max(j, model.jaccard(ba, bb))
    return j if j >= 0.5 else None


def match_slides(old, new):
    """Pairs (old slide, new slide), in order, from the best order-keeping alignment."""
    n, m = len(old), len(new)
    sim = [[_similarity(o, w) for w in new] for o in old]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            score = max(best[i + 1][j], best[i][j + 1])
            if sim[i][j] is not None:
                score = max(score, sim[i][j] + best[i + 1][j + 1])
            best[i][j] = score
    pairs, i, j = [], 0, 0
    while i < n and j < m:
        if sim[i][j] is not None and best[i][j] == sim[i][j] + best[i + 1][j + 1]:
            pairs.append((old[i], new[j]))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs


def compare(before, after):
    """What changed between two reviews (each {'name', 'analysis'})."""
    old, new = before['analysis']['slides'], after['analysis']['slides']
    pairs = match_slides(old, new)
    moved = {o['n']: w['n'] for o, w in pairs}
    new_matched = set(moved.values())
    old_sigs = {_signature(it, moved) for it in before['analysis']['issues']}
    new_sigs = {_signature(it, None) for it in after['analysis']['issues']}
    return {
        'before': before, 'after': after,
        'retitled': [(o, w) for o, w in pairs if o['title'] != w['title']],
        'removed': [o for o in old if o['n'] not in moved],
        'added': [w for w in new if w['n'] not in new_matched],
        'fixed': [it for it in before['analysis']['issues'] if _signature(it, moved) not in new_sigs],
        'new': [it for it in after['analysis']['issues'] if _signature(it, None) not in old_sigs],
        'open': [it for it in after['analysis']['issues'] if _signature(it, None) in old_sigs],
    }


def _signature(issue, moved):
    """What makes two issues the same: the check, the (paired) slide and the detail; the id for deck-wide issues.

    moved maps an old slide number to its paired new one; None means the issue is already in the new deck.
    """
    if not issue['slide']:
        return issue['id']
    rest = '|'.join(issue['id'].split('|')[2:])
    n = issue['slide'] if moved is None else moved.get(issue['slide'], 'gone%s' % issue['slide'])
    return '%s|@%s|%s' % (issue['check'], n, rest)


def where(issue):
    """Where an issue sits: "Slide 4", "Slides 4, 7" or "Whole deck"."""
    if issue['slide']:
        return 'Slide %s' % issue['slide']
    if issue['slides']:
        return ('Slide ' if len(issue['slides']) == 1 else 'Slides ') + model.list_slides(issue['slides'])
    return 'Whole deck'


def _title(t):
    return '"%s"' % t if t else '(no title)'


def _counts(a):
    c = a['summary']['counts']
    return ', '.join('%s %s' % (c[k], label.lower()) for k, label in PRIORITIES)


def _headline(d):
    a, b = d['before']['analysis'], d['after']['analysis']
    sa, sb = a['summary'], b['summary']
    return [
        'Issues: %d -> %d (%s before; %s now)' % (len(a['issues']), len(b['issues']), _counts(a), _counts(b)),
        'Content titles that make a point: %d of %d -> %d of %d' % (sa['actionTitles'], sa['checkedTitles'], sb['actionTitles'], sb['checkedTitles']),
        'Slides: %d -> %d' % (sa['slides'], sb['slides']),
    ]


def _slide_lines(d):
    """(heading, lines) for the slide changes."""
    return [
        ('Retitled', ['%s -> %s: %s -> %s' % (o['n'], w['n'], _title(o['title']), _title(w['title'])) for o, w in d['retitled']]),
        ('Removed, or rewritten beyond recognition', ['%s: %s' % (o['n'], _title(o['title'])) for o in d['removed']]),
        ('Added, or rewritten beyond recognition', ['%s: %s' % (w['n'], _title(w['title'])) for w in d['added']]),
    ]


def _issue_lines(d):
    def line(it):
        return '%s, %s: %s' % (where(it), it['label'], it['message'])
    return [
        ('Issues fixed', [line(it) for it in d['fixed']]),
        ('New issues', [line(it) for it in d['new']]),
        ('Still open', [line(it) for it in d['open']]),
    ]


def render_text(diffs):
    """A plain-text report of one or more comparisons."""
    out = []
    for d in diffs:
        out += ['%s -> %s' % (d['before']['name'], d['after']['name'])]
        out += ['  ' + s for s in _headline(d)]
        for heading, lines in _slide_lines(d) + _issue_lines(d):
            out += ['', '  %s (%d)' % (heading, len(lines))]
            out += ['    - ' + s for s in lines] or ['    none']
        out.append('')
    if len(diffs) > 1:
        first, last = diffs[0]['before'], diffs[-1]['after']
        out.append('Overall: %d issues in %s, %d in %s.' % (len(first['analysis']['issues']), first['name'],
                                                           len(last['analysis']['issues']), last['name']))
    return '\n'.join(out).rstrip('\n') + '\n'


def render_markdown(diffs):
    """The same report as Markdown."""
    out = ['# Deck versions compared', '']
    for d in diffs:
        out += ['## %s to %s' % (d['before']['name'], d['after']['name']), '']
        out += ['- ' + s for s in _headline(d)]
        for heading, lines in _slide_lines(d) + _issue_lines(d):
            out += ['', '### %s (%d)' % (heading, len(lines)), '']
            out += ['- ' + s for s in lines] or ['None.']
        out.append('')
    if len(diffs) > 1:
        first, last = diffs[0]['before'], diffs[-1]['after']
        out.append('Overall: %d issues in %s, %d in %s.' % (len(first['analysis']['issues']), first['name'],
                                                           len(last['analysis']['issues']), last['name']))
    return '\n'.join(out).rstrip('\n') + '\n'
