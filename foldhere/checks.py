"""Checks that apply to every job, the parts to print, the test sheet and job files
(a port of app/src/model/07-checks.js)."""

import re

import math

from .booklet import BOOKLET_DEFAULTS, booklet_plan, half_turn_side, line, list_nums, rect, text
from .cards import CARD_DEFAULTS, NUMBER_PLACES, cards_plan
from .handout import HANDOUT_DEFAULTS, handout_plan
from .poster import POSTER_DEFAULTS, poster_plan
from .units import PAPER, js_num, js_number, js_or, js_round, js_string, js_typeof, known_paper, sheet_size, truthy

JOBS = ['booklet', 'handout', 'poster', 'cards']
JOB_NAMES = {'booklet': 'Booklet', 'handout': 'Handouts', 'poster': 'Poster', 'cards': 'Cards'}
DEFAULTS = {'booklet': BOOKLET_DEFAULTS, 'handout': HANDOUT_DEFAULTS, 'poster': POSTER_DEFAULTS, 'cards': CARD_DEFAULTS}


def text_checks(pages, plan):
    warnings = []
    worst_body = None
    worst_small = None
    bodies = {}
    seen = set()
    for side in plan['sides']:
        for it in side['items']:
            if it['page'] < 0 or truthy(it.get('key')) or it['page'] in seen:
                continue
            seen.add(it['page'])
            f = js_or(pages[it['page']].get('facts'), {})
            body = js_number(f.get('body'))
            if body > 0:
                # the usual main text size counts, not one odd page such as a cover
                e = bodies.setdefault(body, {'count': 0, 'printed': math.inf, 'size': body, 'page': 0, 'scale': 0})
                e['count'] += 1
                printed = body * it['scale']
                if printed < e['printed'] or (printed == e['printed'] and it['page'] + 1 < e['page']):
                    e.update(printed=printed, page=it['page'] + 1, scale=it['scale'])
            small = js_number(f.get('smallest'))
            if small > 0:
                printed = small * it['scale']
                if not worst_small or printed < worst_small['printed']:
                    worst_small = {'printed': printed, 'size': small, 'page': it['page'] + 1, 'scale': it['scale']}
    for e in bodies.values():
        if not worst_body or e['count'] > worst_body['count'] or (e['count'] == worst_body['count'] and e['size'] < worst_body['size']):
            worst_body = e
    if plan['job'] == 'handout':
        fix_hint = ' Fewer pages to a side, or A3 paper, would make it bigger.'
    elif plan['job'] == 'booklet':
        fix_hint = ' A3 paper makes an A4 booklet with the text at full size.'
    else:
        fix_hint = ''
    if worst_body:
        p = js_num(js_round(worst_body['printed'], 1))
        size = js_num(js_round(worst_body['size'], 1))
        page = js_num(worst_body['page'])
        if worst_body['printed'] < 6:
            warnings.append({'level': 'fix', 'code': 'text-tiny', 'pages': [worst_body['page']], 'text': 'The main text (' + size + ' pt on page ' + page +
                             ') prints at about ' + p + ' pt, too small to read comfortably.' + fix_hint})
        elif worst_body['printed'] < 8:
            warnings.append({'level': 'look', 'code': 'text-small', 'pages': [worst_body['page']], 'text': 'The main text (' + size + ' pt on page ' + page +
                             ') prints at about ' + p + ' pt: readable, but small.' + fix_hint})
        elif plan['job'] != 'poster':
            warnings.append({'level': 'note', 'code': 'text-ok', 'pages': [worst_body['page']], 'text': 'The main text (' + size + ' pt) prints at about ' + p +
                             ' pt, a comfortable size to read.'})
    if worst_small and worst_small['printed'] < 4.5 and (not worst_body or worst_small['size'] < worst_body['size'] - 0.5):
        warnings.append({'level': 'look', 'code': 'text-footnote', 'pages': [worst_small['page']], 'text': 'The smallest text (' + js_num(js_round(worst_small['size'], 1)) +
                         ' pt on page ' + js_num(worst_small['page']) + ', such as footnotes or small print) prints at about ' +
                         js_num(js_round(worst_small['printed'], 1)) + ' pt and may be hard to read.'})
    return warnings


def blank_checks(pages, plan):
    if plan['job'] == 'poster':
        return []
    blank = [i + 1 for i, p in enumerate(pages) if p.get('kind') != 'blank' and truthy(p.get('facts')) and truthy(p['facts'].get('blank'))]
    if not blank:
        return []
    one = len(blank) == 1
    return [{'level': 'look', 'code': 'blank-page', 'pages': blank, 'text': ('Page ' + js_num(blank[0]) + ' looks blank.' if one else 'Pages ' + list_nums(blank) + ' look blank.') +
             ' If that is on purpose, leave ' + ('it' if one else 'them') + '; if not, take ' + ('it' if one else 'them') + ' out in the page strip.'}]


def plan_each(files, job, settings=None, page_options=None):
    """Each file laid out on its own with the same settings (planEach in the app)."""
    from .pages import page_list
    pages = page_list(files, page_options or {})['pages']
    out = []
    for f, file in enumerate(files or []):
        own = [p for p in pages if p['file'] == f]
        if not own:
            continue
        plan = plan_job(job, own, settings, {'title': file['name']})
        if plan:
            out.append({'file': f, 'name': file['name'], 'pages': own, 'plan': plan})
    return out


def plan_job(job, pages, settings=None, meta=None):
    """Make the plan for a job and add the checks that apply to every job."""
    if not pages:
        return None
    if job == 'handout':
        plan = handout_plan(pages, settings, meta)
    elif job == 'poster':
        plan = poster_plan(pages, settings)
    elif job == 'cards':
        plan = cards_plan(pages, settings)
    else:
        plan = booklet_plan(pages, settings)
    order = {'fix': 0, 'look': 1, 'note': 2}
    plan['warnings'] = sorted(plan['warnings'] + text_checks(pages, plan) + blank_checks(pages, plan), key=lambda w: order[w['level']])
    plan['counts']['paperSheets'] = len(set(s['sheet'] for s in plan['sides']))
    return plan


def output_parts(plan, opts=None):
    """Sides in the order they are printed, for the main file or for the parts saved separately."""
    opts = opts or {}
    every = list(range(len(plan['sides'])))
    parts = []
    if any(s['part'] == 'cover' for s in plan['sides']):
        groups = [{'key': 'cover', 'label': 'cover', 'sides': [i for i in every if plan['sides'][i]['part'] == 'cover']},
                  {'key': 'inside', 'label': 'inside pages', 'sides': [i for i in every if plan['sides'][i]['part'] != 'cover']}]
    else:
        groups = [{'key': 'all', 'label': '', 'sides': every}]
    for g in groups:
        if truthy(opts.get('manual')) and truthy(plan['duplex']):
            fronts = [i for i in g['sides'] if plan['sides'][i]['face'] == 'front']
            # a front with no back still needs an empty back so the stack stays in step
            back_by_sheet = {}
            for i in g['sides']:
                if plan['sides'][i]['face'] == 'back':
                    back_by_sheet[plan['sides'][i]['sheet']] = i
            backs = [back_by_sheet.get(plan['sides'][i]['sheet'], -1) for i in fronts]
            if truthy(opts.get('reverseBacks')):
                backs = backs[::-1]
            lead = g['label'] + ', ' if g['label'] else ''
            parts.append({'key': g['key'] + '-fronts', 'label': lead + 'fronts first', 'sides': fronts, 'turnBacks': False})
            parts.append({'key': g['key'] + '-backs', 'label': lead + 'then the backs', 'sides': backs, 'turnBacks': truthy(opts.get('turnBacks'))})
        else:
            parts.append({'key': g['key'], 'label': g['label'], 'sides': g['sides'], 'turnBacks': False})
    return parts


def manual_steps(plan, opts=None):
    opts = opts or {}
    return [
        'Print at actual size (100%): the "fronts" file first, on one side.',
        'Take the printed stack as it comes out, keep it in order, and put it back in the paper tray to print on the other side.' +
        ' The test sheet shows which way up and which way round it goes for your printer.',
        'Print the "backs" file.' + (' Its sheets are in reverse order to suit a printer that stacks pages face up.' if truthy(opts.get('reverseBacks')) else ''),
    ]


def test_sheet_plan(paper=None, landscape=False, flip=None, long_edge_only=False):
    """A two-sheet test that shows which edge the printer flips on and which way to feed paper back in."""
    if not known_paper(paper):
        paper = 'A4'
    sz = sheet_size(paper, truthy(landscape))
    W, H = sz['w'], sz['h']
    sides = []

    def arrow(cx, top, c):
        return [line(cx, top, cx, top - 70, {'w': 3, 'c': c}), line(cx, top, cx - 18, top - 22, {'w': 3, 'c': c}),
                line(cx, top, cx + 18, top - 22, {'w': 3, 'c': c})]

    for sheet in (1, 2):
        for face in ('front', 'back'):
            c = 'k' if face == 'front' else 'm'
            marks = [
                text(W / 2, H / 2 + 10, 72, js_num(sheet) + ' ' + face.upper(), {'a': 'center', 'c': c, 'b': True}),
                text(W / 2, H / 2 - 30, 12, 'The arrows point to the top of the sheet.' if face == 'front'
                     else 'If these arrows point the same way as the front, the flip setting is right.', {'a': 'center', 'c': 'g'}),
            ]
            marks.extend(arrow(W / 2, H - 40, c))
            marks.append(text(W / 2, H - 130, 11, 'this edge is the top', {'a': 'center', 'c': 'g'}))
            marks.append(text(40, 40, 9, 'Fold here test sheet, ' + PAPER[paper]['label'] + (' landscape' if truthy(landscape) else ' portrait') +
                              (', flip on the ' + js_string(flip) + ' edge' if truthy(flip) else ''), {'c': 'g'}))
            marks.append(rect(20, 20, W - 40, H - 40, {'c': 'g', 'w': 0.5}))
            side = {'sheet': sheet, 'section': 1, 'face': face, 'part': 'test', 'items': [], 'marks': marks, 'title': 'Test sheet ' + js_num(sheet) + ', ' + face}
            if face == 'back' and truthy(long_edge_only):
                side = half_turn_side(side, W, H)
            sides.append(side)
    return {'job': 'test', 'settings': {}, 'sheet': {'w': js_round(W, 2), 'h': js_round(H, 2), 'paper': paper, 'landscape': truthy(landscape)},
            'flip': flip, 'duplex': True, 'sides': sides, 'decisions': [], 'warnings': [], 'steps': [], 'counts': {'sheets': 2}, 'headline': 'Test sheet'}


# ------------------------------------------------------------------ saving and reopening a job

def job_file(job, settings_by_job, pages, files, extra=None):
    extra = extra or {}
    return {
        'app': 'Fold here', 'kind': 'print job', 'version': 1, 'job': job,
        'settings': settings_by_job,
        'files': [{'name': f.get('name'), 'pages': len(f['pages']) if f.get('pages') else 0, 'bytes': js_or(f.get('bytes'), 0)} for f in (files or [])],
        'order': [p['id'] for p in pages] if pages is not None else None,
        'turns': js_or(extra.get('turns'), {}),
        'pageOptions': js_or(extra.get('pageOptions'), {}),
        'printing': js_or(extra.get('printing'), {}),
    }


def _describe(obj, key):
    if not isinstance(obj, dict) or key not in obj:
        return 'undefined'
    return js_string(obj[key])


def read_job_file(obj):
    problems = []
    if not isinstance(obj, (dict, list)):
        return {'ok': False, 'problems': ['This is not a Fold here job file.']}
    get = obj.get if isinstance(obj, dict) else (lambda k, d=None: d)
    if get('app') != 'Fold here' or get('kind') != 'print job':
        return {'ok': False, 'problems': ['This file was not saved by Fold here.']}
    if js_number(get('version')) > 1:
        problems.append('This job was saved by a newer version; anything it does not know is left at the usual setting.')
    job = get('job') if isinstance(get('job'), str) and get('job') in JOBS else 'booklet'
    if job != get('job'):
        problems.append('The job type "' + _describe(obj, 'job') + '" is unknown, so it opens as a booklet.')
    settings = {}
    saved = get('settings')
    for j in JOBS:
        given = saved.get(j) if isinstance(saved, dict) else None
        given = given if isinstance(given, dict) else {}
        clean = {}
        for k in DEFAULTS[j]:
            if k not in given:
                continue
            if k == 'numberAt' and given[k] not in NUMBER_PLACES:
                problems.append('The number position "' + js_string(given[k]) + '" was not understood, so numbers go at the bottom right.')
            elif k == 'paper' and not known_paper(given[k]):
                problems.append('The paper size "' + js_string(given[k]) + '" is not one Fold here knows, so ' + JOB_NAMES[j].lower() + ' use A4.')
            elif js_typeof(given[k]) == js_typeof(DEFAULTS[j][k]):
                clean[k] = given[k]
            else:
                problems.append('The setting "' + k + '" for ' + JOB_NAMES[j].lower() + ' was not understood and is left as usual.')
        settings[j] = {**DEFAULTS[j], **clean}
    return {'ok': True, 'job': job, 'settings': settings, 'files': js_or(get('files'), []),
            'order': get('order') if isinstance(get('order'), list) else None, 'turns': js_or(get('turns'), {}),
            'pageOptions': js_or(get('pageOptions'), {}), 'printing': js_or(get('printing'), {}), 'problems': problems}


def output_name(base, plan=None, suffix=''):
    """A sensible file name for the result: "programme-booklet-A4.pdf"."""
    stem = js_string(js_or(base, 'pages'))
    stem = re.sub(r'\.[a-z0-9]{1,5}\Z', '', stem, flags=re.I | re.A)
    stem = re.sub(r'[^A-Za-z0-9 ._-]+', ' ', stem).strip(' ')
    stem = re.sub(r'\s+', '-', stem)[:60] or 'pages'
    job = plan['job'] if plan else 'booklet'
    if job == 'handout':
        what = js_num(plan['counts']['perSide']) + '-up' if plan and plan.get('counts') else 'handout'
    else:
        what = {'booklet': 'booklet', 'poster': 'poster', 'cards': 'cards', 'test': 'test-sheet'}.get(job, 'undefined')
    return stem + '-' + what + '-' + (plan['sheet']['paper'] if plan else 'A4') + ('-' + suffix if truthy(suffix) else '') + '.pdf'
