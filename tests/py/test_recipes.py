"""The companion's recipes are the app's recipes, and --recipe uses them."""

import json
import shutil
import subprocess

import pytest

from conftest import ROOT, SAMPLES, run_cli
from foldhere.recipes import RECIPES, apply_recipe, clean_own_recipe


@pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')
def test_recipes_match_the_app():
    code = "const M=require('./tests/js/load-model.js').loadModel(); process.stdout.write(JSON.stringify(M.RECIPES))"
    js = json.loads(subprocess.run(['node', '-e', code], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert js == RECIPES


def test_apply_and_clean():
    assert apply_recipe('lecture-notes')['settings']['lines'] is True
    assert apply_recipe('nothing') is None
    kept = clean_own_recipe({'job': 'booklet', 'name': ' Match   programme ', 'settings': {'cover': 'separate', 'paper': 'B5'}})
    assert kept['name'] == 'Match programme' and kept['settings']['cover'] == 'separate' and kept['settings']['paper'] == 'A4'


def test_cli_recipe_and_list(tmp_path):
    out = run_cli('make', SAMPLES / 'operations-lecture-slides.pdf', '--recipe', 'lecture-notes', '-o', tmp_path / 'notes.pdf')
    assert out.returncode == 0, out.stdout + out.stderr
    assert '20 slides on 4 sheets.' in out.stdout
    listed = run_cli('recipes')
    assert 'raffle' in listed.stdout and 'Lecture slides with room for notes' in listed.stdout
    wrong = run_cli('make', SAMPLES / 'window-poster.pdf', '--recipe', 'raffle', '--job', 'poster', '-o', tmp_path / 'x.pdf')
    assert wrong.returncode != 0 and 'is for cards' in wrong.stdout + wrong.stderr
