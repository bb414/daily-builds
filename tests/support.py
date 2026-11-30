"""Shared helpers for the tests: the repository root, the sample files and the app's sample project."""

import copy
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from selection_night import model as M  # noqa: E402


def sample_path(*parts):
    return os.path.join(ROOT, 'samples', *parts)


def read_sample(*parts):
    """A sample file exactly as stored (line endings and any BOM kept)."""
    with open(sample_path(*parts), encoding='utf-8', newline='') as f:
        return f.read()


_BLOCK = {}


def sample_block():
    """The SAMPLE object from app/index.html."""
    if 'sample' not in _BLOCK:
        with open(os.path.join(ROOT, 'app', 'index.html'), encoding='utf-8') as f:
            html = f.read()
        block = html[html.index('/* SAMPLE START */'):html.index('/* SAMPLE END */')]
        _BLOCK['sample'] = json.loads(re.search(r'var SAMPLE = (\{.*\});', block, re.S).group(1))
    return copy.deepcopy(_BLOCK['sample'])


def sample_state(history=None, training=False):
    """The app's sample project, built as sampleState() in app/index.html does, from the files in samples/.
    The training register is left out unless asked for, so the older tests see the project they were written for."""
    block = sample_block()
    squad = read_sample('squad.csv')
    if history is None:
        history = M.read_history(read_sample('season-so-far.csv'), M.read_squad(squad)['players'])['history']
    sources = [{'label': s['label'], 'kind': s['kind'], 'filename': s['filename'], 'text': read_sample(s['filename'])} for s in block['sources']]
    return {'club': block['club'], 'settings': M.default_settings(), 'squadText': squad, 'sources': sources,
            'fixtures': block['fixtures'], 'manual': {}, 'matchFixes': {}, 'locks': {}, 'history': history,
            **({'trainingText': read_sample('training-register.csv')} if training else {})}


_RUN = {}


def sample_run():
    """M.run on the sample project (computed once; treat as read-only)."""
    if 'run' not in _RUN:
        _RUN['run'] = M.run(sample_state())
    return _RUN['run']
