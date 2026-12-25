"""Handouts, several pages to a side (a port of app/src/model/04-handout.js)."""

import math

from .booklet import blank_item, line, pct, place_item, plural, rect, text
from .pages import typical_size
from .units import js_number, js_num, js_or, js_round, known_paper, mm_to_pt, name_size, paper_label, sheet_size, truthy

HANDOUT_DEFAULTS = {
    'paper': 'A4', 'perSheet': 6, 'lines': False, 'order': 'across', 'orientation': 'auto', 'frame': True,
    'numbers': True, 'header': True, 'gap': 6, 'margin': 10, 'sides': 'both', 'rtl': False, 'turn': 'never',
}
HANDOUT_COUNTS = [1, 2, 3, 4, 6, 8, 9, 12, 16]
LINES_COUNTS = [1, 2, 3, 4]


def grids_for(k):
    return [[r, k // r] for r in range(1, k + 1) if k % r == 0]


def handout_cells(W, H, rows, cols, s):
    """Work out the area each page gets for a sheet, grid and options."""
    m = mm_to_pt(s['margin'])
    gap = mm_to_pt(s['gap'])
    header_h = mm_to_pt(7) if truthy(s['header']) else 0
    num_h = mm_to_pt(4.5) if truthy(s['numbers']) else 0
    x0 = m
    y0 = m
    aw = W - 2 * m
    ah = H - 2 * m - header_h
    cw = (aw - (cols - 1) * gap) / cols
    ch = (ah - (rows - 1) * gap) / rows
    cells = []
    for r in range(rows):
        for c in range(cols):
            x = x0 + c * (cw + gap)
            y = y0 + ah - (r + 1) * ch - r * gap
            page_cell = [x, y + num_h, cw, ch - num_h]
            lines_box = None
            if truthy(s['lines']):
                pw = cw * 0.52
                page_cell = [x, y + num_h, pw, ch - num_h]
                lines_box = [x + pw + gap, y, cw - pw - gap, ch]
            cells.append({'r': r, 'c': c, 'cell': [x, y, cw, ch], 'pageCell': page_cell, 'linesBox': lines_box})
    return cells


def handout_layout(pages, s):
    typical = typical_size(pages)
    k = min(4, s['perSheet']) if truthy(s['lines']) else s['perSheet']
    if s['orientation'] == 'portrait':
        orientations = [False]
    elif s['orientation'] == 'landscape':
        orientations = [True]
    else:
        orientations = [False, True]
    best = None
    for landscape in orientations:
        size = sheet_size(s['paper'], landscape)
        W, H = size['w'], size['h']
        grids = [[k, 1]] if truthy(s['lines']) else grids_for(k)
        for rows, cols in grids:
            cells = handout_cells(W, H, rows, cols, s)
            pc = cells[0]['pageCell']
            scale = min(pc[2] / typical['w'], pc[3] / typical['h'])
            # portrait is the usual way for handouts, so landscape has to be clearly bigger to win
            bar = best['scale'] * 1.03 if best and landscape and not best['landscape'] else (best['scale'] if best else 0)
            if not best or scale > bar + 1e-6:
                best = {'landscape': landscape, 'rows': rows, 'cols': cols, 'W': W, 'H': H, 'scale': scale, 'cells': cells, 'k': k}
    return best


def handout_plan(pages, settings=None, meta=None):
    s = {**HANDOUT_DEFAULTS, **(settings or {})}
    if not known_paper(s['paper']):
        s['paper'] = 'A4'
    count = js_number(s['perSheet'])
    s['perSheet'] = HANDOUT_COUNTS[HANDOUT_COUNTS.index(count)] if count in HANDOUT_COUNTS else 6
    decisions = []
    warnings = []
    if truthy(s['lines']) and s['perSheet'] > 4:
        decisions.append({'code': 'lines-limit', 'text': 'Note lines fit beside at most four pages, so this is laid out four to a side.'})
    lay = handout_layout(pages, s)
    W, H, rows, cols, k, landscape = lay['W'], lay['H'], lay['rows'], lay['cols'], lay['k'], lay['landscape']
    n = len(pages)
    sides_count = max(1, math.ceil(n / k))
    both = s['sides'] == 'both'
    title = js_or(meta.get('title') if isinstance(meta, dict) else None, '')
    sides = []
    for sd in range(sides_count):
        sheet_no = sd // 2 + 1 if both else sd + 1
        face = ('front' if sd % 2 == 0 else 'back') if both else 'front'
        items = []
        marks = []
        for i in range(k):
            idx = sd * k + i
            if idx >= n:
                break
            if s['order'] == 'down':
                c = i // rows
                r = i % rows
            else:
                r = i // cols
                c = i % cols
            if truthy(s['rtl']):
                c = cols - 1 - c
            info = lay['cells'][r * cols + c]
            page = pages[idx]
            if page.get('kind') == 'blank':
                items.append(blank_item(info['pageCell'], {'num': idx + 1}))
                continue
            it = place_item(idx, page, info['pageCell'], {'turn': s['turn'], 'fit': 'fit'}, {'num': idx + 1})
            items.append(it)
            px, py, pw, ph = it['placed']
            if truthy(s['frame']):
                marks.append(rect(px, py, pw, ph, {'c': 'g', 'w': 0.5}))
            if truthy(s['numbers']):
                marks.append(text(px + pw / 2, py - mm_to_pt(3.4), 7.5, js_num(idx + 1), {'a': 'center', 'c': 'g'}))
            if truthy(s['lines']) and info['linesBox']:
                lx, ly, lw, lh = info['linesBox']
                step = mm_to_pt(7.5)
                y = ly + lh - step
                while y > ly + step * 0.4:
                    marks.append(line(lx, y, lx + lw, y, {'c': 'g', 'w': 0.4}))
                    y -= step
        if truthy(s['header']):
            hy = H - mm_to_pt(s['margin']) - mm_to_pt(4)
            if truthy(title):
                marks.append(text(mm_to_pt(s['margin']), hy, 8, title, {'c': 'g'}))
            marks.append(text(W - mm_to_pt(s['margin']), hy, 8, 'side ' + js_num(sd + 1) + ' of ' + js_num(sides_count), {'a': 'right', 'c': 'g'}))
        sides.append({'sheet': sheet_no, 'section': 1, 'face': face, 'part': 'all', 'items': items, 'marks': marks,
                      'title': 'Sheet ' + js_num(sheet_no) + (', ' + face if both else '')})
    sheets = math.ceil(sides_count / 2) if both else sides_count
    typical = typical_size(pages)
    label = paper_label(s['paper'])
    way = 'landscape' if landscape else 'portrait'
    decisions.append({'code': 'grid', 'text': js_num(k) + (' page' if k == 1 else ' pages') + ' to a side, ' + js_num(rows) + (' row' if rows == 1 else ' rows') +
                      ' of ' + js_num(cols) + ', on ' + way + ' ' + label + ' (the way round that prints them biggest, at ' + pct(lay['scale']) + ').'})
    if truthy(s['lines']):
        decisions.append({'code': 'lines', 'text': 'Each page has ruled lines beside it for notes.'})
    if both and sides_count % 2 == 1 and sides_count > 1:
        decisions.append({'code': 'odd-sides', 'text': 'The back of the last sheet is left blank.'})
    flip = ('short' if landscape else 'long') if both else None
    steps = [
        'Print at actual size (100%), not "Fit".',
        'Paper: ' + label + ', ' + way + '.',
        'Print on both sides and flip on the ' + flip + ' edge, so the backs read like a book.' if both else 'Print on one side only.',
        'Staple or hole-punch the top left corner' + (', and leave room to write.' if truthy(s['lines']) else '.'),
    ]
    return {
        'job': 'handout', 'settings': s, 'sheet': {'w': js_round(W, 2), 'h': js_round(H, 2), 'paper': s['paper'], 'landscape': landscape},
        'flip': flip, 'duplex': both, 'sides': sides, 'decisions': decisions, 'warnings': warnings, 'steps': steps,
        'counts': {'pages': n, 'perSide': k, 'sides': sides_count, 'sheets': sheets, 'saved': n - sheets if n > sheets else 0, 'rows': rows, 'cols': cols},
        'headline': plural(n, 'slide' if typical['w'] > typical['h'] * 1.25 else 'page') + ' on ' + plural(sheets, 'sheet') + '.',
        'finished': name_size(W, H),
    }
