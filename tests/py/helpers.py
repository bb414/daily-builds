"""Shared bits for the companion's tests: where the samples are, reading one,
and running a command as the command line would, catching what it prints."""

import contextlib
import glob
import io
import os
import re

from carried_forward.check import read_statement
from carried_forward.cli import main
from carried_forward.jscompat import units

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SAMPLES = os.path.join(ROOT, 'samples')
AWKWARD = os.path.join(SAMPLES, 'awkward')

MAIN = sorted(glob.glob(os.path.join(SAMPLES, '*.pdf')))
ODD = sorted(glob.glob(os.path.join(AWKWARD, '*.pdf')))
YEAR = os.path.join(AWKWARD, 'kestrel-vale-2025 (a whole year, 12 pages).pdf')


def sample(name):
    """The path of a sample by the start of its file name."""
    for p in MAIN + ODD:
        if os.path.basename(p).startswith(name):
            return p
    raise LookupError(name)


def password_in_name(path):
    m = re.search(r'password is (\w+)', os.path.basename(path), re.ASCII)
    return m.group(1) if m else ''


_READ = {}


def read(path, password=None):
    """A sample read as a statement (read once per run; the result is shared,
    so tests must not change it)."""
    pw = password_in_name(path) if password is None else password
    key = (path, pw)
    if key not in _READ:
        with open(path, 'rb') as fh:
            data = fh.read()
        _READ[key] = read_statement(data, units(os.path.basename(path)), pw)
    return _READ[key]


class Run:
    def __init__(self, code, out, err):
        self.code = code
        self.out = out
        self.err = err


def run_cli(*args):
    """Runs the command line in this process; returns its exit code and what it
    printed (standard output and standard error)."""
    out = _Out()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main([str(a) for a in args])
        except SystemExit as e:
            code = e.code
    return Run(code, out.getvalue(), err.getvalue())


class _Out(io.StringIO):
    """Stands in for sys.stdout, which the dump writes to as bytes."""

    @property
    def buffer(self):
        return _BytesInto(self)


class _BytesInto:
    def __init__(self, target):
        self.target = target

    def write(self, b):
        self.target.write(b.decode('utf-8'))
        return len(b)

    def flush(self):
        pass
