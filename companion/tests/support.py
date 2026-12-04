"""Shared paths and helpers for the companion tests.

Run the tests from the repository root with
    python -m unittest discover -s companion/tests
"""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
SAMPLE = os.path.join(ROOT, 'data', 'sample')
MESSY = os.path.join(ROOT, 'data', 'messy')
BUILD_JS = os.path.join(ROOT, 'tools', 'build.js')
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from section104 import model as M  # noqa: E402
from section104.loader import decode_bytes  # noqa: E402

AS_OF = '2026-12-04'


def read_text(path):
    with open(path, 'rb') as fh:
        return decode_bytes(fh.read())[0]


def sample_project():
    """The sample project, built from data/sample/manifest.json as tools/build.js does."""
    with open(os.path.join(SAMPLE, 'manifest.json'), encoding='utf-8') as fh:
        man = json.load(fh)
    return {'files': [{'name': n, 'text': read_text(os.path.join(SAMPLE, n))} for n in man['files']],
            'manual': man['manual'], 'person': man['person'], 'plan': man['plan'], 'accounts': {}, 'settings': {}, 'asOf': man['asOf']}


def messy_projects():
    """Each file in data/messy on its own as a one-file project."""
    out = []
    for n in sorted(os.listdir(MESSY)):
        out.append((n, {'files': [{'name': n, 'text': read_text(os.path.join(MESSY, n))}], 'asOf': AS_OF}))
    return out


def node_available():
    return shutil.which('node') is not None and os.path.isfile(BUILD_JS)


def run_node(script, payload):
    """Run a Node script with the S104 model loaded as S; it reads `input` and
    must print one JSON value."""
    prelude = ("const b = require(process.argv[1]);\n"
               "const S = new Function('module', b.modelSource() + '\\nreturn S104;')({});\n"
               "const input = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));\n")
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
        json.dump(payload, fh)
        path = fh.name
    try:
        out = subprocess.run(['node', '-e', prelude + script, BUILD_JS, path], capture_output=True, check=True, timeout=300)
    finally:
        os.unlink(path)
    return json.loads(out.stdout.decode('utf-8'))


def normalise(x):
    """JSON as JavaScript would write it: keys whose value is undefined, null,
    NaN or Infinity are dropped from objects, so null and undefined compare equal."""
    if isinstance(x, dict):
        return {k: normalise(v) for k, v in x.items() if v is not None and not (isinstance(v, float) and (v != v or math.isinf(v)))}
    if isinstance(x, list):
        return [normalise(v) for v in x]
    if isinstance(x, float) and (x != x or math.isinf(x)):
        return None
    return x


def differences(a, b, path='', out=None, limit=20):
    """Where two JSON values differ; numbers are equal within 1e-9."""
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append('%s.%s: only in JavaScript (%r)' % (path, k, str(b[k])[:80]))
            elif k not in b:
                out.append('%s.%s: only in Python (%r)' % (path, k, str(a[k])[:80]))
            else:
                differences(a[k], b[k], '%s.%s' % (path, k), out, limit)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append('%s: %d items in Python, %d in JavaScript' % (path, len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            differences(x, y, '%s[%d]' % (path, i), out, limit)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        if abs(a - b) > 1e-9 * max(1.0, abs(a), abs(b)):
            out.append('%s: %r in Python, %r in JavaScript' % (path, a, b))
    elif a != b:
        out.append('%s: %r in Python, %r in JavaScript' % (path, str(a)[:80], str(b)[:80]))
    return out


def as_json(value):
    """A Python model value as plain JSON data, written the way JSON.stringify writes it."""
    return json.loads(M.json_stringify(value))
