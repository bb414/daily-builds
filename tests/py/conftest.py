"""Shared paths and helpers for the companion's tests."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / 'samples'
AWKWARD = SAMPLES / 'awkward'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HAS_QPDF = shutil.which('qpdf') is not None
HAS_PDFTOPPM = shutil.which('pdftoppm') is not None
try:
    import pypdfium2  # noqa: F401
    HAS_PDFIUM = True
except ImportError:
    HAS_PDFIUM = False


def run_cli(*args, cwd=None, env=None, timeout=180):
    """Run python -m foldhere and return the finished process (text output)."""
    full_env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(ROOT))
    full_env.update(env or {})
    return subprocess.run([sys.executable, '-m', 'foldhere', *map(str, args)], cwd=cwd or ROOT, env=full_env,
                          capture_output=True, text=True, timeout=timeout)


def qpdf_ok(path):
    """True when qpdf --check finds nothing wrong at all (no warnings either)."""
    out = subprocess.run(['qpdf', '--check', str(path)], capture_output=True, text=True)
    return out.returncode == 0 and 'No syntax or stream encoding errors found' in out.stdout, out.stdout + out.stderr


@pytest.fixture
def samples_copy(tmp_path):
    """A scratch folder holding copies of the main samples."""
    folder = tmp_path / 'in'
    folder.mkdir()
    for name in ('brackenford-programme.pdf', 'operations-lecture-slides.pdf', 'window-poster.pdf', 'case-club-card.pdf'):
        shutil.copy(SAMPLES / name, folder / name)
    return folder
