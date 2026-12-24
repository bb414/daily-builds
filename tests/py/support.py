"""Shared bits for the Python tests: where the samples are, the reference day,
and the optional validators (icalendar, recurring_ical_events, openpyxl),
which are used when they are installed and skipped when they are not."""

import datetime
import io
import os
import shutil
import tempfile
import unittest

from pencilled import core, session

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SAMPLES = os.path.join(ROOT, 'samples')
TODAY = core.day_num(2026, 12, 24)
NOW = core.day_num(2027, 1, 1) * 86400000 + 12 * 3600000

try:
    import icalendar
except ImportError:  # pragma: no cover
    icalendar = None
try:
    import recurring_ical_events
except ImportError:  # pragma: no cover
    recurring_ical_events = None
try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


def sample_path(name):
    return os.path.join(SAMPLES, name)


def sample_bytes(name):
    with open(sample_path(name), 'rb') as f:
        return f.read()


def build_samples(*names, previous=None, **settings):
    """A built session for sample files, as the app builds it."""
    st = session.new_state(TODAY)
    st['settings'].update(settings)
    for n in names:
        st['sources'].extend(session.sources_from_file(st, os.path.basename(n), sample_bytes(n)))
    if previous:
        for s in session.sources_from_file(st, os.path.basename(previous), sample_bytes(previous)):
            s['role'] = 'previous'
            st['sources'].append(s)
    return st, session.build(st)


FIXTURES = os.path.join(ROOT, 'tests', 'fixtures')


def build_fixture(name, **settings):
    """A built session for one of the small made-up files in tests/fixtures."""
    with open(os.path.join(FIXTURES, name), 'rb') as f:
        data = f.read()
    st = session.new_state(TODAY)
    st['settings'].update(settings)
    st['sources'].extend(session.sources_from_file(st, name, data))
    return st, session.build(st)


def build_text(name, text, **settings):
    st = session.new_state(TODAY)
    st['settings'].update(settings)
    st['sources'].extend(session.sources_from_file(st, name, text.encode('utf-8')))
    return st, session.build(st)


def parse_ics(text):
    """The calendar as icalendar reads it, or None when icalendar is not installed."""
    if icalendar is None:
        return None
    return icalendar.Calendar.from_ical(text.encode('utf-8') if isinstance(text, str) else text)


def expand(text, start=datetime.date(2026, 1, 1), end=datetime.date(2029, 1, 1)):
    """Occurrences as recurring_ical_events expands them, or None when not installed."""
    if icalendar is None or recurring_ical_events is None:
        return None
    return recurring_ical_events.of(parse_ics(text)).between(start, end)


def read_xlsx_openpyxl(data):
    if openpyxl is None:
        return None
    return openpyxl.load_workbook(io.BytesIO(data))


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pencilled-test-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)
