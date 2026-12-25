"""Recipes: starting points for jobs that come round again (app/src/model/12-recipes.js)."""

from .checks import DEFAULTS, JOBS, read_job_file

RECIPES = [
    {'id': 'programme', 'job': 'booklet', 'name': 'A5 programme or booklet from A4 pages', 'settings': {}},
    {'id': 'a4-booklet-on-a3', 'job': 'booklet', 'name': 'A4 booklet on A3 paper, text at full size', 'settings': {'paper': 'A3'}},
    {'id': 'cover-on-card', 'job': 'booklet', 'name': 'Booklet with the cover printed on card', 'settings': {'cover': 'separate'}},
    {'id': 'paperback', 'job': 'booklet', 'name': 'Thick booklet in sections, glued or sewn', 'settings': {'section': 5, 'creep': True}},
    {'id': 'right-to-left', 'job': 'booklet', 'name': 'Booklet that opens from the right', 'settings': {'rtl': True}},
    {'id': 'lecture-notes', 'job': 'handout', 'name': 'Lecture slides with room for notes', 'settings': {'perSheet': 3, 'lines': True}},
    {'id': 'revision', 'job': 'handout', 'name': 'Revision sheets, six to a side', 'settings': {'perSheet': 6}},
    {'id': 'two-up', 'job': 'handout', 'name': 'Two to a side, large', 'settings': {'perSheet': 2}},
    {'id': 'contact-sheet', 'job': 'handout', 'name': 'Contact sheet, 16 to a side, one side', 'settings': {'perSheet': 16, 'sides': 'one'}},
    {'id': 'window-a2', 'job': 'poster', 'name': 'Window poster, A2 from A4 sheets', 'settings': {'size': 'A2'}},
    {'id': 'noticeboard-a3', 'job': 'poster', 'name': 'Noticeboard poster, A3 from A4 sheets', 'settings': {'size': 'A3'}},
    {'id': 'a1-on-a3', 'job': 'poster', 'name': 'A1 poster on A3 paper, fewer joins', 'settings': {'size': 'A1', 'paper': 'A3'}},
    {'id': 'business-cards', 'job': 'cards', 'name': 'Business or membership cards, 10 to a sheet', 'settings': {'size': 'business'}},
    {'id': 'raffle', 'job': 'cards', 'name': 'Raffle tickets with stubs, numbered 1 to 200',
     'settings': {'size': 'ticket', 'backs': 'none', 'numbered': True, 'numberCount': 200, 'numberAt': 'both-ends', 'cutStack': True}},
    {'id': 'a6-flyers', 'job': 'cards', 'name': 'A6 flyers, four to a sheet', 'settings': {'size': 'A6'}},
    {'id': 'postcards', 'job': 'cards', 'name': 'Postcards with backs, four to a sheet', 'settings': {'size': 'postcard', 'backs': 'pairs'}},
]


def recipes_for(job):
    return [r for r in RECIPES if r['job'] == job]


def apply_recipe(recipe_id):
    """The settings a recipe gives: the usual ones with the recipe's on top (None if unknown)."""
    r = next((x for x in RECIPES if x['id'] == recipe_id), None)
    if r is None:
        return None
    return {'job': r['job'], 'name': r['name'], 'settings': {**DEFAULTS[r['job']], **r['settings']}}


def clean_own_recipe(obj):
    """A recipe someone kept: only settings this version knows, checked like a job file."""
    if not isinstance(obj, dict) or obj.get('job') not in JOBS:
        return None
    name = ' '.join(str(obj.get('name') or '').split())[:60]
    if not name:
        return None
    read = read_job_file({'app': 'Fold here', 'kind': 'print job', 'version': 1, 'job': obj['job'],
                          'settings': {obj['job']: obj.get('settings') if isinstance(obj.get('settings'), dict) else {}}})
    return {'name': name, 'job': obj['job'], 'settings': read['settings'][obj['job']]}
