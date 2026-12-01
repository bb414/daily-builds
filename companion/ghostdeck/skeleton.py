"""Turn an outline or ghost-deck CSV into a ghost deck: a .pptx whose title
boxes already hold the storyline, ready for the team to fill in.
"""

import re

from .pptx_writer import build_pptx

# Characters XML 1.0 does not allow, which PowerPoint refuses to open
_NOT_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')
OPENING = 'Opening'


def _clean(text):
    return _NOT_XML.sub('', text)


def _content_slide(sl):
    """One outline slide as a pptx_writer slide: title, bullets, table, notes and source line."""
    bullets = [(p['level'], _clean(p['text'])) for p in sl['paras'] if p['kind'] != 'source']
    bullets += [(0, 'Chart: ' + _clean(c['title'])) for c in sl['charts'] if c['type'] == 'planned']
    spec = {'layout': 'content', 'title': _clean(sl['title']), 'bullets': bullets}
    tables = [t['rows'] for t in sl['tables'] if t['rows']]
    if tables:
        spec['table'] = [[_clean(c) for c in row] for row in tables[0]]
        bullets += [(0, ' | '.join(_clean(c) for c in row)) for rows in tables[1:] for row in rows]
    if sl['notes']:
        spec['notes'] = _clean(sl['notes'])
    sources = [_clean(p['text']) for p in sl['paras'] if p['kind'] == 'source']
    if sources:
        spec['source'] = '; '.join(sources)
    return spec


def ghost_deck_spec(deck):
    """The pptx_writer deck for an outline deck read by model.read_any."""
    slides, groups = [], []
    if deck['title']:
        slides.append({'layout': 'title', 'title': _clean(deck['title'])})
    current = None
    for sl in deck['slides']:
        name = sl['section']
        if name and name != current:
            slides.append({'layout': 'section', 'title': _clean(name)})
            groups.append({'name': _clean(name), 'slides': [len(slides)]})
        current = name or current
        slides.append(_content_slide(sl))
        if groups:
            groups[-1]['slides'].append(len(slides))
    spec = {'title': _clean(deck['title']), 'slides': slides}
    if deck['sectionSource'] != 'none' and groups:
        first = groups[0]['slides'][0]
        if first > 1:
            groups.insert(0, {'name': OPENING, 'slides': list(range(1, first))})
        spec['sections'] = groups
    return spec


def write_skeleton(deck, path):
    """Write the ghost deck for an outline deck to path."""
    return build_pptx(ghost_deck_spec(deck), path)
