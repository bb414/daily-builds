"""Shared paths and a cached build of the sample study for the tests."""

import copy
import functools
import os

from in_their_words import files as F
from in_their_words import model as M

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SAMPLE = os.path.join(ROOT, 'sample')
TRANSCRIPTS = os.path.join(SAMPLE, 'transcripts')
FIXTURES = os.path.join(HERE, 'fixtures')


@functools.lru_cache(maxsize=None)
def _sample(second):
    return M.build_from_files(F.read_folder_exact(SAMPLE, 'assistant-coding.csv' if second else None), 'Study')


def sample_project(second=True):
    """A fresh copy of the sample study (with the second coder unless asked not to)."""
    return copy.deepcopy(_sample(second))


def read_sample(*parts):
    with open(os.path.join(SAMPLE, *parts), 'rb') as fh:
        return fh.read()


def project_from(transcripts, codebook=None):
    """A small project from {name: text} transcripts and an optional codebook CSV."""
    p = M.new_project('Test study')
    for name, text in transcripts.items():
        M.add_transcript(p, name, text)
    if codebook:
        M.merge_codebook(p, M.parse_codebook(codebook)['codebook'])
    return p
