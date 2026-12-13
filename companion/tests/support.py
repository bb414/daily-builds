"""Shared helpers for the companion's tests: paths, a sample kit, running the
command line, rendering pages with pdftoppm and calling the JavaScript model."""
import contextlib
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
SAMPLES = os.path.join(ROOT, "samples")
DUMP_MODEL = os.path.join(ROOT, "tests", "dump_model.js")
sys.path.insert(0, COMPANION)
logging.getLogger("pypdf").setLevel(logging.CRITICAL)

from dottedline.cli import main  # noqa: E402
from dottedline.kit import load_kit  # noqa: E402

WHEN = datetime(2026, 12, 13, 10, 4)
INK = (31, 47, 158)


def sample(name):
    return os.path.join(SAMPLES, name)


def sample_bytes(name):
    with open(sample(name), "rb") as f:
        return f.read()


def sample_kit():
    return load_kit(sample("sample-kit.json"))[0]


class TempDir:
    """A temporary folder for a test, removed afterwards."""

    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix="dottedline-test-")
        return self.path

    def __exit__(self, *exc):
        shutil.rmtree(self.path, ignore_errors=True)


def run_cli(*args):
    """Run the command line in this process: (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main([str(a) for a in args])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


def have(tool):
    return shutil.which(tool) is not None


def render(pdf_path, page, dpi=72):
    """A page rendered by pdftoppm as an RGB Pillow image: its visible box, turned as a reader sees it."""
    with TempDir() as d:
        prefix = os.path.join(d, "page")
        subprocess.run(["pdftoppm", "-cropbox", "-r", str(dpi), "-f", str(page), "-l", str(page), "-png",
                        pdf_path, prefix], check=True, capture_output=True)
        name = [f for f in os.listdir(d) if f.endswith(".png")][0]
        with Image.open(os.path.join(d, name)) as img:
            return img.convert("RGB")


def ink_pixels(img, box, dpi=72):
    """How many clearly blue (ink-coloured) pixels lie in a display box."""
    k = dpi / 72
    x0, y0 = int(box["x"] * k), int(box["y"] * k)
    x1, y1 = int((box["x"] + box["w"]) * k) + 1, int((box["y"] + box["h"]) * k) + 1
    count = 0
    for y in range(max(0, y0), min(img.height, y1)):
        for x in range(max(0, x0), min(img.width, x1)):
            r, g, b = img.getpixel((x, y))
            if b - r > 40 and b - g > 30 and (r + g + b) / 3 < 200:
                count += 1
    return count


def run_model(calls):
    """Call the JavaScript model through tests/dump_model.js: one result per call."""
    with TempDir() as d:
        req = os.path.join(d, "request.json")
        with open(req, "w", encoding="utf-8") as f:
            json.dump(calls, f)
        proc = subprocess.run(["node", DUMP_MODEL, req], capture_output=True, text=True, timeout=300)
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    return json.loads(proc.stdout)
