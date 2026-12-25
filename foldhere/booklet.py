"""Marks drawn on sheets, and booklets (a port of app/src/model/03-booklet.js)."""

import math
import re

from .pages import typical_size
from .units import (fit_page, half_turn_matrix, js_floor, js_num, js_number, js_or, js_round, known_paper, math_round,
                    mm_to_pt, multiply, name_size, paper_label, plural, pt_to_mm, round_matrix, sheet_size, truthy)


# ------------------------------------------------------------------ marks drawn on sheets
# colours: 'k' black, 'g' grey, 'm' magenta, 'c' cyan

def line(x1, y1, x2, y2, o=None):
    o = o or {}
    return {'t': 'line', 'x1': js_round(x1, 3), 'y1': js_round(y1, 3), 'x2': js_round(x2, 3), 'y2': js_round(y2, 3),
            'w': js_or(o.get('w'), 0.4), 'c': js_or(o.get('c'), 'k'), 'dash': js_or(o.get('dash'), None)}


def text(x, y, size, s, o=None):
    o = o or {}
    return {'t': 'text', 'x': js_round(x, 3), 'y': js_round(y, 3), 's': size, 'text': s, 'a': js_or(o.get('a'), 'left'),
            'c': js_or(o.get('c'), 'k'), 'r': js_or(o.get('r'), 0), 'b': truthy(o.get('b'))}


def rect(x, y, w, h, o=None):
    o = o or {}
    return {'t': 'rect', 'x': js_round(x, 3), 'y': js_round(y, 3), 'w': js_round(w, 3), 'h': js_round(h, 3),
            'lw': js_or(o.get('w'), 0.4), 'c': js_or(o.get('c'), 'g'), 'fill': js_or(o.get('fill'), None)}


def place_item(page_index, page, cell, opts, extra=None):
    fit = fit_page(page, cell, opts)
    item = {'page': page_index, 'm': round_matrix(fit['m']), 'md': round_matrix(fit['md']), 'scale': js_round(fit['scale'], 4),
            'turned': fit['turned'], 'placed': [js_round(v, 3) for v in fit['placed']], 'cell': [js_round(v, 3) for v in cell], 'clip': None}
    item.update(extra or {})
    return item


def blank_item(cell, extra=None):
    item = {'page': -1, 'm': None, 'md': None, 'scale': 0, 'turned': False, 'placed': [js_round(v, 3) for v in cell],
            'cell': [js_round(v, 3) for v in cell], 'clip': None}
    item.update(extra or {})
    return item


def half_turn_side(side, W, H):
    """Turn a whole side of a sheet half way round (for printers that only flip on the long edge)."""
    T = half_turn_matrix(W, H)
    items = []
    for it in side['items']:
        out = dict(it)
        if truthy(it.get('m')):
            out['m'] = round_matrix(multiply(T, it['m']))
            out['md'] = round_matrix(multiply(T, it['md']))
        x, y, w, h = it['placed']
        out['placed'] = [js_round(W - x - w, 3), js_round(H - y - h, 3), w, h]
        cx, cy, cw, ch = it['cell']
        out['cell'] = [js_round(W - cx - cw, 3), js_round(H - cy - ch, 3), cw, ch]
        if truthy(it.get('clip')):
            kx, ky, kw, kh = it['clip']
            out['clip'] = [js_round(W - kx - kw, 3), js_round(H - ky - kh, 3), kw, kh]
        items.append(out)
    marks = []
    for mk in side['marks']:
        if mk['t'] == 'line':
            mk = {**mk, 'x1': js_round(W - mk['x1'], 3), 'y1': js_round(H - mk['y1'], 3), 'x2': js_round(W - mk['x2'], 3), 'y2': js_round(H - mk['y2'], 3)}
        elif mk['t'] == 'rect':
            mk = {**mk, 'x': js_round(W - mk['x'] - mk['w'], 3), 'y': js_round(H - mk['y'] - mk['h'], 3)}
        elif mk['t'] == 'text':
            mk = {**mk, 'x': js_round(W - mk['x'], 3), 'y': js_round(H - mk['y'], 3), 'r': math.fmod(mk['r'] + 180, 360)}
        marks.append(mk)
    side['items'] = items
    side['marks'] = marks
    side['turnedHalf'] = True
    return side


def list_nums(nums):
    """'4, 7 and 9', or for a long list '4, 7, 9, 12, 15, 20 and 19 more', always in page order."""
    nums = sorted(nums)
    if len(nums) > 8:
        return ', '.join(js_num(n) for n in nums[:6]) + ' and ' + js_num(len(nums) - 6) + ' more'
    strs = [js_num(n) for n in nums]
    if len(strs) <= 1:
        return ''.join(strs)
    return ', '.join(strs[:-1]) + ' and ' + strs[-1]


def pct(x):
    return js_num(math_round(x * 100)) + '%'


def no_turn_word(name):
    return re.sub(' portrait| landscape', '', name, count=1)


# ------------------------------------------------------------------ booklets

BOOKLET_DEFAULTS = {
    'paper': 'A4', 'blanks': 'auto', 'rtl': False, 'section': 0, 'cover': 'same', 'marks': True,
    'edge': 4, 'fit': 'fit', 'turn': 'auto', 'creep': False, 'thickness': 0.1, 'longEdgeOnly': False,
}


def booklet_sequence(n, where):
    """The order pages sit in, with blank pages added to reach a multiple of four."""
    N = max(4, math.ceil(n / 4) * 4)
    b = N - n
    blanks = [-1] * b
    every = list(range(n))
    w = where
    if w == 'auto':
        w = 'before-back' if n >= 6 else 'end'
    if b == 0:
        return {'seq': every, 'N': N, 'b': b, 'where': w}
    if w == 'before-back' and n >= 2:
        return {'seq': every[:n - 1] + blanks + [n - 1], 'N': N, 'b': b, 'where': w}
    if w == 'after-cover' and n >= 2:
        return {'seq': [0] + blanks + every[1:], 'N': N, 'b': b, 'where': w}
    return {'seq': every + blanks, 'N': N, 'b': b, 'where': 'end'}


def booklet_sheet_positions(L, j, rtl):
    """Which booklet pages sit on sheet j of a section of L pages (0-based positions)."""
    front = [L - 1 - 2 * j, 2 * j]
    back = [2 * j + 1, L - 2 - 2 * j]
    if truthy(rtl):
        front = [front[1], front[0]]
        back = [back[1], back[0]]
    return {'front': front, 'back': back}


def booklet_plan(pages, settings=None):
    s = {**BOOKLET_DEFAULTS, **(settings or {})}
    if not known_paper(s['paper']):
        s['paper'] = 'A4'
    n = len(pages)
    sheet = sheet_size(s['paper'], True)
    W = sheet['w']
    H = sheet['h']
    e = mm_to_pt(max(0, js_or(js_number(s['edge']), 0)))
    decisions = []
    warnings = []
    bs = booklet_sequence(n, s['blanks'])
    seq, N, b, where = bs['seq'], bs['N'], bs['b'], bs['where']
    total_sheets = N // 4
    section = js_number(s['section'])
    per = max(1, min(js_floor(section), total_sheets)) if section > 0 else total_sheets
    sections = [seq[start:min(N, start + per * 4)] for start in range(0, N, per * 4)]
    left_cell = [e, e, W / 2 - e, H - 2 * e]
    right_cell = [W / 2, e, W / 2 - e, H - 2 * e]
    creep_step = mm_to_pt(js_or(js_number(s['thickness']), 0.1)) if truthy(s['creep']) else 0
    sides = []
    sheet_no = 0
    max_creep = 0
    for k, chunk in enumerate(sections):
        L = len(chunk)
        offset = k * per * 4
        for j in range(math.ceil(L / 4)):
            sheet_no += 1
            pos = booklet_sheet_positions(L, j, s['rtl'])
            shift = creep_step * j
            if shift > max_creep:
                max_creep = shift
            part = ('cover' if j == 0 else 'inside') if (s['cover'] == 'separate' and len(sections) == 1 and total_sheets > 1) else 'all'
            for face in ('front', 'back'):
                items = []
                for lr, p in enumerate(pos[face]):
                    # creep pushes inner pages towards the fold, into their own inner margin, which is
                    # clipped at the fold so nothing reaches the facing page
                    if lr == 0:
                        cell = [left_cell[0] + shift, left_cell[1], left_cell[2], left_cell[3]]
                        half = [0, 0, W / 2, H]
                    else:
                        cell = [right_cell[0] - shift, right_cell[1], right_cell[2], right_cell[3]]
                        half = [W / 2, 0, W / 2, H]
                    src = chunk[p]
                    extra = {'num': offset + p + 1, 'side': 'left' if lr == 0 else 'right'}
                    if src < 0 or pages[src].get('kind') == 'blank':
                        items.append(blank_item(cell, extra))
                        continue
                    # pages sit against the fold, as in any bound book, and never spill onto the other half
                    it = place_item(src, pages[src], cell, {'turn': s['turn'], 'fit': s['fit'], 'align': 'right' if lr == 0 else 'left'}, extra)
                    if s['fit'] == 'actual' or shift > 0:
                        it['clip'] = [js_round(v, 3) for v in half]
                    items.append(it)
                marks = []
                if truthy(s['marks']) and face == 'front':
                    ln = mm_to_pt(4)
                    marks.append(line(W / 2, H - e, W / 2, H - e - ln, {'c': 'g', 'w': 0.5}))
                    marks.append(line(W / 2, e, W / 2, e + ln, {'c': 'g', 'w': 0.5}))
                side = {'sheet': sheet_no, 'section': k + 1, 'face': face, 'part': part, 'items': items, 'marks': marks,
                        'title': 'Sheet ' + js_num(sheet_no) + ', ' + face}
                if face == 'back' and truthy(s['longEdgeOnly']):
                    side = half_turn_side(side, W, H)
                sides.append(side)

    # what was decided
    scales = [it['scale'] for sd in sides for it in sd['items'] if it['page'] >= 0]
    min_scale = min(scales) if scales else 1
    max_scale = max(scales) if scales else 1
    typical = typical_size(pages)
    decisions.append({'code': 'fit', 'text': 'Each ' + no_turn_word(name_size(typical['w'], typical['h'])) + ' page is printed at ' + pct(min_scale) +
                      (' to ' + pct(max_scale) if abs(max_scale - min_scale) > 0.02 else '') + ' to fill half a sheet (' +
                      no_turn_word(name_size(W / 2, H)) + ').'})
    if b > 0:
        where_text = 'before the back cover' if where == 'before-back' else ('inside the front cover' if where == 'after-cover' else 'at the end')
        decisions.append({'code': 'blanks', 'text': plural(n, 'page') + (' makes a ' if n == 1 else ' make a ') + js_num(N) + '-page booklet, so ' +
                          ('a blank page goes ' if b == 1 else js_num(b) + ' blank pages go ') + where_text + '.'})
    else:
        decisions.append({'code': 'blanks', 'text': plural(n, 'page') + ' is a multiple of four, so no blank pages are needed.'})
    turned = sorted(it['page'] + 1 for sd in sides for it in sd['items'] if it['turned'])
    if turned:
        one = len(turned) == 1
        decisions.append({'code': 'turned', 'pages': turned, 'text': ('Page ' + js_num(turned[0]) + ' is' if one else 'Pages ' + list_nums(turned) + ' are') +
                          ' landscape, so ' + ('it is' if one else 'they are') + ' turned a quarter turn to fill ' + ('its' if one else 'their') +
                          ' half of the sheet. Readers turn the booklet to read ' + ('it' if one else 'them') + '.'})
    if max_scale - min_scale > 0.06:
        warnings.append({'level': 'look', 'code': 'mixed-scale', 'text': 'The pages are not all the same size, so they print at different scales (' +
                         pct(min_scale) + ' to ' + pct(max_scale) + '). Text on the smaller-scaled pages will look smaller.'})
    if len(sections) > 1:
        decisions.append({'code': 'sections', 'text': 'Printed in ' + js_num(len(sections)) + ' sections of up to ' + plural(per, 'sheet') +
                          '. Fold each section on its own, stack them in order and bind them along the spine.'})
    if per > 12 and len(sections) == 1:
        warnings.append({'level': 'fix' if per > 20 else 'look', 'code': 'thick', 'text': plural(per, 'sheet') +
                         ' folded together is thick: ordinary 80 gsm paper folds neatly up to about 12 sheets, and a long-arm stapler reaches through about 20.' +
                         ' Printing it in sections of 4 to 8 sheets lets you bind it like a paperback, or print it as two booklets.'})
    if truthy(s['creep']):
        decisions.append({'code': 'creep', 'text': 'Pages on inner sheets move up to ' + js_num(js_round(pt_to_mm(max_creep), 1)) +
                          ' mm towards the fold (into their inner margin), so the outer margins match once the edges are trimmed.'})
    elif per >= 8:
        warnings.append({'level': 'note', 'code': 'creep-hint', 'text': 'With ' + js_num(per) +
                         " sheets folded together, the inner pages stick out a little at the open edge. If you will trim that edge, allow for the paper's thickness (creep)."})
    if any(sd['part'] == 'cover' for sd in sides):
        decisions.append({'code': 'cover', 'text': 'The cover sheet (pages 1, 2, ' + js_num(N - 1) + ' and ' + js_num(N) + ') is saved as its own file so you can print it on card.'})
    if truthy(s['rtl']):
        decisions.append({'code': 'rtl', 'text': 'Laid out to open from the right, for right-to-left reading.'})
    if e == 0:
        warnings.append({'level': 'look', 'code': 'no-edge', 'text': 'Most home printers cannot print the last 3 to 5 mm at the edge of the paper, so anything that close to the edge may be lost.'})

    long_only = truthy(s['longEdgeOnly'])
    flip = 'long' if long_only else 'short'
    many = len(sections) > 1
    steps = [
        'Print at actual size (100%), not "Fit" or "Shrink to page".',
        'Paper: ' + paper_label(s['paper']) + '. The sheets are laid out landscape; most printers turn them for you.',
        'Print on both sides and flip on the ' + flip + ' edge' + (' (the backs are already turned round to suit).' if long_only else '.'),
        'Keep each section together in order. Fold each one in half so its lowest page number is on the outside.' if many
        else 'Keep the sheets in the order they come out, and fold the stack in half so page 1 is on the outside.',
        'Stack the folded sections in order, clamp them, and glue, sew or clip along the spine.' if many
        else ('Staple twice through the fold, about a quarter of the way in from each end. No long-arm stapler? Open an ordinary one flat, push the staples through from the outside into an eraser, then bend the legs flat.'
              if per <= 20 else 'This is too thick to staple through the fold: use a binding clip or sew it, or print it in sections.'),
    ]
    return {
        'job': 'booklet', 'settings': s, 'sheet': {'w': js_round(W, 2), 'h': js_round(H, 2), 'paper': s['paper'], 'landscape': True},
        'flip': flip, 'duplex': True, 'sides': sides, 'decisions': decisions, 'warnings': warnings, 'steps': steps,
        'counts': {'pages': n, 'bookletPages': N, 'blanks': b, 'sheets': total_sheets, 'sections': len(sections), 'sides': len(sides)},
        'headline': plural(n, 'page') + (' folds' if n == 1 else ' fold') + ' into ' + plural(total_sheets, 'sheet') + '.',
        'finished': name_size(W / 2, H),
    }
