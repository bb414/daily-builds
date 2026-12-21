"""Progress for long runs, written to standard error only, so a dump or a CSV
sent down a pipe stays clean: which file is being read when there are more
than three, and which page when a file has more than ten. On a terminal the
page count is updated in place; elsewhere each page is a line of its own.
"""

import sys
import time

from .jscompat import clean_text

MANY_FILES = 3
MANY_PAGES = 10


class Progress:
    """Told about each file and page as statements are read (see
    sources.read_sources); says nothing when quiet. stream is where to
    write, standard error (as it is at the time) if not given."""

    def __init__(self, quiet=False, stream=None):
        self.quiet = quiet
        self.stream = stream
        self.started = time.monotonic()
        self.seconds = 0.0
        self.files = 0
        self.processes = 1
        self._waiting = None
        self._in_place = False

    def _out(self):
        return self.stream if self.stream is not None else sys.stderr

    def _line(self, s):
        self._end_in_place()
        out = self._out()
        out.write(clean_text(s) + '\n')
        out.flush()

    def _end_in_place(self):
        if self._in_place:
            self._out().write('\n')
            self._in_place = False

    def start(self, files, processes=1):
        self.started = time.monotonic()
        self.files = files
        self.processes = processes

    def file(self, i, n, name):
        """File i of n (counting from 1) is about to be read."""
        if self.quiet:
            return
        line = 'reading %d of %d: %s' % (i, n, name)
        if n > MANY_FILES:
            self._line(line)
            self._waiting = None
        else:
            self._end_in_place()
            self._waiting = line

    def page(self, p, count):
        """Page p of count of the file being read is about to be read."""
        if self.quiet or count <= MANY_PAGES:
            return
        if self._waiting:
            self._line(self._waiting)
            self._waiting = None
        words = '  page %d of %d' % (p, count)
        out = self._out()
        if _is_terminal(out):
            out.write('\r' + words)
            out.flush()
            self._in_place = True
        else:
            self._line(words)

    def finish(self):
        """Reading is over."""
        self.seconds = time.monotonic() - self.started
        self._waiting = None
        if not self.quiet:
            self._end_in_place()

    def took(self):
        """Says how long reading took."""
        if self.quiet:
            return
        self._line('Read %d file%s in %.1f seconds%s.' % (
            self.files, '' if self.files == 1 else 's', self.seconds,
            ' using %d processes' % self.processes if self.processes > 1 else ''))


def _is_terminal(stream):
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False
