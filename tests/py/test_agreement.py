"""The companion must plan exactly the sheets the browser app plans.

Runs the browser model in Node over tests/fixtures/cases.json and compares every case:
page order, the decisions made while reading the files, and the whole plan (same keys,
same strings, numbers within 1e-6).
"""

import json
import math
import shutil
import subprocess

import pytest

from conftest import ROOT
from foldhere import model as M

CASES = ROOT / 'tests' / 'fixtures' / 'cases.json'


def _same(a, b, where, problems):
    if len(problems) > 20:
        return
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        if type(a) is not type(b) or a != b:
            problems.append(f'{where}: {a!r} != {b!r}')
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if not (math.isclose(a, b, rel_tol=0, abs_tol=1e-6) or (a != a and b != b)):
            problems.append(f'{where}: {a!r} != {b!r}')
    elif isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            problems.append(f'{where}: keys differ, only in Python {sorted(set(a) - set(b))}, only in JS {sorted(set(b) - set(a))}')
        for k in set(a) & set(b):
            _same(a[k], b[k], f'{where}.{k}', problems)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            problems.append(f'{where}: {len(a)} items != {len(b)} items')
        for i, (x, y) in enumerate(zip(a, b)):
            _same(x, y, f'{where}[{i}]', problems)
    elif a != b:
        problems.append(f'{where}: {a!r} != {b!r}')


def _undefined_dropped(value):
    """JSON.stringify leaves out keys whose value is undefined; the Python port has no such
    values, so this only normalises tuples to lists."""
    return json.loads(json.dumps(value))


@pytest.fixture(scope='module')
def js_plans():
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    out = subprocess.run([node, str(ROOT / 'tests' / 'js' / 'dump-plans.js')], cwd=ROOT, capture_output=True, check=True, timeout=120)
    return {c['name']: c for c in json.loads(out.stdout)}


CASE_LIST = json.loads(CASES.read_text(encoding='utf-8'))


@pytest.mark.parametrize('case', CASE_LIST, ids=[c['name'] for c in CASE_LIST])
def test_plan_agrees(case, js_plans):
    listed = M.page_list(case['files'], case.get('pageOptions') or {})
    ordered = M.apply_order(listed['pages'], case.get('order'), case.get('turns') or {})
    plan = M.plan_job(case['job'], ordered, case['settings'], case.get('meta'))
    mine = {'name': case['name'], 'pageIds': [p['id'] for p in ordered], 'baseDecisions': listed['decisions'], 'plan': _undefined_dropped(plan)}
    problems = []
    _same(mine, js_plans[case['name']], 'case', problems)
    assert not problems, '\n'.join(problems)
