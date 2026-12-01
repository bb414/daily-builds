"""The canonical review summary that tests/parity_dump.js prints for the JavaScript.

`review --format json` prints it too. A DeckError is reported as
{code, message}; any other failure as {code: 'crash'}, because Python and
JavaScript word those differently.
"""

import os

from . import model


def _failure(e):
    if isinstance(e, model.DeckError):
        return {'code': e.code, 'message': e.message}
    return {'code': 'crash', 'message': ''}


def _attempt(fn):
    try:
        return fn()
    except Exception as e:  # mirrors the try/catch in parity_dump.js
        return {'error': _failure(e)}


def dump_bytes(data, name, settings=None):
    """Read, review and summarise one deck given as bytes."""
    try:
        deck = model.read_any(data, name)
    except Exception as e:
        return {'error': _failure(e)}
    out = {'deck': {k: deck[k] for k in ('kind', 'name', 'title', 'sectionSource', 'warnings')}}
    try:
        a = model.analyse(deck, settings or {})
    except Exception as e:
        out['error'] = _failure(e)
        return out
    slide_keys = ('n', 'title', 'titleSource', 'role', 'verdict', 'verdictWhy', 'hidden', 'inAppendix', 'presented', 'section',
                  'words', 'notesWords', 'tables', 'charts', 'images', 'sources', 'backed')
    issue_keys = ('id', 'check', 'area', 'label', 'severity', 'slide', 'slides', 'message', 'fix')
    t = a['timing']
    out.update({
        'slides': [{k: s[k] for k in slide_keys} for s in a['slides']],
        'sections': a['sections'],
        'issues': [dict({k: it[k] for k in issue_keys}, detail=it.get('detail')) for it in a['issues']],
        'timing': {
            'rows': [{k: r.get(k) for k in ('n', 'secs', 'start', 'speaker', 'fromNotes')} for r in t['rows']],
            'total': t['total'], 'limit': t['limit'], 'over': t['over'], 'cuts': t['cuts'], 'speakers': t['speakers'],
            'speakersFromDeck': t['speakersFromDeck'],
        },
        'storyline': {'readAcross': a['storyline']['readAcross'], 'flow': a['storyline']['flow']},
        'summary': a['summary'],
        'figures': a['figures'],
        'brief': a['brief'],
        'issuesCsv': _attempt(lambda: model.issues_csv(a, {})),
        'storylineMarkdown': _attempt(lambda: model.storyline_markdown(a, {})),
        'execSummary': _attempt(lambda: model.exec_summary(a, {})),
        'runSheetCsv': _attempt(lambda: model.run_sheet_csv(a)),
        'titleHelp': [{'n': s['n'], 'help': model.title_help(deck, s['n'])} for s in deck['slides']],
    })
    return out


def dump(path, settings=None):
    """Read, review and summarise the deck at path."""
    with open(path, 'rb') as f:
        data = f.read()
    return dump_bytes(data, os.path.basename(path), settings)
